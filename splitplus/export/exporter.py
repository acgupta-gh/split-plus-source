"""export_book: turn a checked BookPlan into one PDF per chapter / paper.

Runs on a worker thread: no globals, no prints. progress(fraction, text) is
called as pages are processed; cancel() is polled between pages. Cancelling
is a normal outcome (status CANCELLED), never an exception. Every problem the
plan or the options have is found BEFORE the first byte is written.
"""
from __future__ import annotations

import errno
import hashlib
import io
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable

import pymupdf

from .. import appinfo
from ..fingerprint import fingerprint
from ..log import get_logger
from ..models import BookPlan, FixKind, Section, SectionKind, SubSection
from . import compress, index, naming, pages, safewrite, textlayer
from .options import (PAPERS_FOLDER, PRESETS, SCHEMES_FOLDER, Compression, ExportOptions,
                      MidPage, PaperLayout, Preset)

log = get_logger("splitplus.export")

MANIFEST_NAME = "split_manifest.json"
INDEX_SUFFIX = "Index"          # "<book> - Index.pdf" / ".csv"
OCR_THREADS = 8
CAP_MARGIN = 0.94  # pack to 94% of the cap; the saved size is then checked
TOP_SAME = 0.004   # a part this close to the chapter's own start is at its top (partsvm.SAME)


class ExportStatus(str, Enum):
    DONE = "done"
    CANCELLED = "cancelled"
    FAILED = "failed"


@dataclass
class ExportedFile:
    path: Path
    name: str                     # relative to the book folder, '/' separated
    kind: str
    title: str
    part: int | None
    source_ranges: list[list[int]]
    page_count: int
    size_bytes: int
    sha256: str
    rotated_pages: list[int] = field(default_factory=list)
    cleaned_pages: list[int] = field(default_factory=list)
    dropped_pages: list[int] = field(default_factory=list)
    cut_pages: list[list[float]] = field(default_factory=list)   # [page, y0, y1]: only that band kept
    bookmarks: list[str] = field(default_factory=list)
    searchable_pages: list[int] = field(default_factory=list)    # pages given OCR text
    book_part: str = ""           # the book's Part it belongs to ("Part B: ..."); "" when the book has none
    number: int | None = None     # the number used in the file name ("Ch-05" -> 5)
    number_text: str = ""         # the section's number as the plan had it ("5", "V"); "" when unnumbered

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name, "kind": self.kind, "title": self.title, "part": self.part,
            "book_part": self.book_part, "number": self.number, "number_text": self.number_text,
            "source_pages": self.source_ranges, "page_count": self.page_count,
            "size_bytes": self.size_bytes, "sha256": self.sha256,
            "rotated_pages": self.rotated_pages, "cleaned_pages": self.cleaned_pages,
            "dropped_pages": self.dropped_pages, "cut_pages": self.cut_pages,
            "bookmarks": self.bookmarks, "searchable_pages": self.searchable_pages,
        }


@dataclass
class ExportResult:
    status: ExportStatus
    message: str
    out_dir: Path | None = None
    files: list[ExportedFile] = field(default_factory=list)
    manifest_path: Path | None = None
    warnings: list[str] = field(default_factory=list)
    seconds: float = 0.0
    index_paths: list[Path] = field(default_factory=list)
    removed: list[Path] = field(default_factory=list)   # old files a Replace took away

    @property
    def ok(self) -> bool:
        return self.status == ExportStatus.DONE

    @property
    def cancelled(self) -> bool:
        return self.status == ExportStatus.CANCELLED


class _Refused(Exception):
    """A problem found before anything was written."""


class _Cancelled(Exception):
    pass


@dataclass
class _Seg:
    """One stretch of source pages in an output file, (p0, y0) to (p1, y1)."""
    section: Section
    p0: int
    y0: float
    p1: int
    y1: float
    label: str = ""                       # its bookmark when a file has several stretches
    subs: list[SubSection] = field(default_factory=list)


@dataclass
class _Job:
    kind: str
    title: str
    folder: Path
    stem: str
    segments: list[_Seg]
    part: str = ""                # the book Part's title, "" when none
    number: int | None = None     # recorded in the manifest (chapter folders read it)
    number_text: str = ""

    @property
    def sections(self) -> list[Section]:
        return [g.section for g in self.segments]

    def pages(self) -> list[tuple[int, float, float, int]]:
        """(page, y0, y1, segment index) for every source page, in order.

        Without cutting (mid_page "overlap"), a page that ends one part and
        starts the next would come out whole twice in a combined paper + scheme
        file; it is kept once, under the later part, so that part's bookmark
        still lands on the page where it begins (review LOW, 6 Dec 2026).
        """
        out: list[tuple[int, float, float, int]] = []
        for si, g in enumerate(self.segments):
            for p in range(g.p0, g.p1 + 1):
                a = g.y0 if p == g.p0 else 0.0
                b = g.y1 if p == g.p1 else 1.0
                if b - a <= 1e-4:
                    continue
                whole = a <= 1e-4 and b >= 1 - 1e-4
                if whole and out:
                    lp, la, lb, ls = out[-1]
                    if lp == p and ls != si and la <= 1e-4 and lb >= 1 - 1e-4:
                        if sum(1 for x in out if x[3] == ls) > 1:
                            out[-1] = (p, a, b, si)   # the shared page once, where the later part begins
                        continue
                out.append((p, a, b, si))
        return out


# --------------------------------------------------------------- planning

def _fix_map(plan: BookPlan) -> dict[int, pages.PageFixes]:
    out: dict[int, pages.PageFixes] = {}
    for f in plan.fixes:
        if not f.applied:
            continue
        if not 1 <= f.page <= plan.page_count:
            raise _Refused(f"a page fix points at page {f.page}, outside 1-{plan.page_count}")
        fx = out.setdefault(f.page, pages.PageFixes())
        if f.kind == FixKind.ROTATE:
            if f.rotate_degrees % 90:
                raise _Refused(f"page {f.page}: rotation of {f.rotate_degrees} degrees is not a quarter turn")
            fx.rotate = (fx.rotate + f.rotate_degrees) % 360
        elif f.kind == FixKind.DROP_BLANK:
            fx.drop = True
        elif f.kind == FixKind.CLEAN:
            fx.clean = True
    return out


def _part(s: Section) -> str:
    """The book Part a section belongs to; read this way so the export works
    with plans made before Section had a 'part' field."""
    return str(getattr(s, "part", "") or "").strip()


def _numbers(plan: BookPlan) -> dict[int, int]:
    """Section index -> number used in its file name. Unnumbered sections are
    counted within their book Part, so each Part starts again at 1."""
    order = sorted(range(len(plan.sections)), key=lambda i: plan.sections[i].start_page)
    seq: dict[tuple[str, SectionKind], int] = {}
    nums: dict[int, int] = {}
    for i in order:
        s = plan.sections[i]
        key = (_part(s), s.kind)
        seq[key] = seq.get(key, 0) + 1
        n = naming.parse_number(s.number)
        nums[i] = n if n is not None else seq[key]
    # a marking scheme without its own number takes its paper's
    for i in order:
        s = plan.sections[i]
        if s.kind == SectionKind.MARKING_SCHEME and naming.parse_number(s.number) is None \
                and s.paired_with is not None:
            nums[i] = nums[s.paired_with]
    return nums


def whole_file_part_pattern(pattern: str, numbered: bool) -> str:
    """The part-name pattern for a chapter file split later: {book} is then the file's own
    name, which already says the chapter ("DEF - Ch-02 - Ledger"), so "{book} - Ch-{num}"
    becomes "{book}"; with no chapter number known, {num} drops out ("{num}.{pnum} {part}"
    -> "{pnum} {part}")."""
    p = pattern.replace("{book} - Ch-{num}", "{book}")
    if not numbered:
        p = p.replace("{num}.", "").replace("{num} - ", "").replace("{num}", "")
    p = p.strip(" -.")
    return p if ("{pnum}" in p or "{part}" in p) else "{book} - Part {pnum} - {part}"


def _whole_file_jobs(plan: BookPlan, o: ExportOptions, book: str, book_dir: Path) -> list[_Job]:
    """A chapter file split later: one file per part HE drew (never the finder's guesses),
    straight into book_dir. Refused when there is nothing to split."""
    secs = [s for s in plan.sections if s.included]
    if len(secs) != 1 or secs[0].kind != SectionKind.CHAPTER \
            or (secs[0].start_page, secs[0].end_page) != (1, plan.page_count):
        raise _Refused("A chapter file is split as one chapter covering the whole file; this plan is not that.")
    s = secs[0]
    parts = chapter_parts(s, only_hand=True)
    if len(parts) < 2:
        raise _Refused("There is nothing to write yet: draw a line where each part begins "
                       "(Split into parts…, Ctrl+P). Nothing was written.")
    raw = naming.parse_number(s.number)
    pattern = whole_file_part_pattern(o.part_pattern, raw is not None)
    crop = MidPage(o.mid_page) == MidPage.CROP
    title = s.title or book
    jobs = _sub_jobs(s, _seg(s, crop, ""), book_dir, "", pattern, book, raw or 0, title, crop,
                     pfolder=book_dir, only_hand=True)
    _unique_stems(jobs, reserved=set(), book_dir=book_dir)
    return jobs


def _plan_jobs(plan: BookPlan, o: ExportOptions, book: str, book_dir: Path) -> list[_Job]:
    if o.whole_file:
        return _whole_file_jobs(plan, o, book, book_dir)
    secs = plan.sections
    for i, s in enumerate(secs):
        if s.paired_with is None:
            continue
        if not 0 <= s.paired_with < len(secs) or s.paired_with == i:
            raise _Refused(f"section {i + 1} ('{s.title}') is paired with a section that does not exist")
        kinds = {s.kind, secs[s.paired_with].kind}
        if kinds != {SectionKind.SAMPLE_PAPER, SectionKind.MARKING_SCHEME}:
            raise _Refused(f"section {i + 1} ('{s.title}') is paired with a section that is not "
                           "its paper / marking scheme")
    nums = _numbers(plan)
    layout = PaperLayout(o.paper_layout)
    crop = MidPage(o.mid_page) == MidPage.CROP
    chosen = [i for i in sorted(range(len(secs)), key=lambda i: secs[i].start_page)
              if secs[i].included and (secs[i].kind != SectionKind.FRONT_MATTER or o.include_front_matter)]
    used_in_combined: set[int] = set()
    if layout == PaperLayout.COMBINED:
        for i in chosen:
            s = secs[i]
            if s.kind == SectionKind.SAMPLE_PAPER and s.paired_with in chosen:
                used_in_combined.add(s.paired_with)

    # A book with Parts (approved 6 Dec 2026): "<book> - Part B - Ch-03 - Title",
    # and with part_folders each Part's files in its own subfolder. A book
    # without Parts keeps exactly the names it always had.
    has_parts = any(_part(s) for s in secs)
    jobs: list[_Job] = []
    for i in chosen:
        if i in used_in_combined:
            continue
        s, num = secs[i], nums[i]
        part = _part(s) if has_parts else ""
        label = naming.part_label(part) if part else ""
        base = book_dir
        if o.part_folders and label and s.kind != SectionKind.FRONT_MATTER:
            base = book_dir / naming.safe_name(label, "Part")
        folder = base
        group = [s]
        if s.kind == SectionKind.FRONT_MATTER:
            kind, pattern, num = "front_matter", "{book} - 00 - {title}", 0
            title = s.title or "Front Matter"
        elif s.kind == SectionKind.APPENDIX:
            kind, pattern, title = "appendix", "{book} - Appendix {num} - {title}", s.title
        elif s.kind == SectionKind.SAMPLE_PAPER:
            title = s.title
            if layout == PaperLayout.COMBINED and s.paired_with in used_in_combined:
                kind, pattern = "paper_with_scheme", o.combined_pattern
                group = [s, secs[s.paired_with]]
            else:
                kind, pattern = "sample_paper", o.paper_pattern
                if layout == PaperLayout.SUBFOLDERS:
                    folder = base / PAPERS_FOLDER
        elif s.kind == SectionKind.MARKING_SCHEME:
            kind, pattern, title = "marking_scheme", o.scheme_pattern, s.title
            if layout == PaperLayout.SUBFOLDERS:
                folder = base / SCHEMES_FOLDER
        else:
            kind, pattern, title = "chapter", o.chapter_pattern, s.title
        pattern = naming.with_part(pattern, label)
        stem = naming.fit_stem(folder, pattern, book, num, title)
        segs = [_seg(x, crop, _part_label(x)) for x in group]
        jobs.append(_Job(kind, title or stem, folder, stem, segs, part, num, str(s.number or "").strip()))
        if s.kind == SectionKind.CHAPTER and (o.subsection_files or (o.drawn_parts and any(x.by_hand for x in s.subsections))):
            jobs.extend(_sub_jobs(s, segs[0], folder, pattern, naming.with_part(o.part_pattern, label),
                                  book, num, title or stem, crop, part))
    _unique_stems(jobs, reserved={naming.safe_name(f"{book} - {INDEX_SUFFIX}").lower()}, book_dir=book_dir)
    return jobs


def _part_label(s: Section) -> str:
    if s.kind == SectionKind.MARKING_SCHEME:
        return s.title or "Marking Scheme"
    if s.kind == SectionKind.SAMPLE_PAPER:
        return s.title or (f"Paper {s.number}" if s.number else "Question Paper")
    return s.title or s.number or "Part"


def _seg(s: Section, crop: bool, label: str) -> _Seg:
    y0, y1 = (s.start_y, s.end_y) if crop else (0.0, 1.0)
    subs = sorted(s.subsections, key=lambda x: (x.start_page, x.start_y))
    return _Seg(s, s.start_page, y0, s.end_page, y1, label, subs)


def chapter_parts(s: Section, only_hand: bool | None = None) -> list[tuple[int, float, int, float, SubSection | None]]:
    """The parts a chapter is cut into, in order: (p0, y0, p1, y1, its sub-section).

    Once he has placed or kept a part in the parts editor (by_hand), only his lines
    cut the chapter: the finder's other guesses stay bookmarks ("nothing is cut
    unless accepted"). only_hand None = decide that way; True / False = force it.

    Every bit of the chapter is in exactly one part: the stretch before the first
    sub-section (when the first does not begin where the chapter does) is a part
    of its own. It takes the name of the sub-section at the chapter's very top
    ("Theory"), a guess or not, as the parts editor shows it; with none there it
    has no sub-section (None) and so no name. A sub-section that begins at the
    very foot of a page begins at the top of the next. Parts with nothing in them
    are left out. Fewer than two parts = the chapter is one piece."""
    def at(page: int, y: float) -> tuple[int, float]:
        return (page + 1, 0.0) if y >= 1.0 - 1e-6 else (page, max(0.0, y))

    start, end = at(s.start_page, s.start_y), (s.end_page, s.end_y)
    if only_hand is None:
        only_hand = any(x.by_hand for x in s.subsections)
    subs = sorted(s.subsections, key=lambda x: (x.start_page, x.start_y))
    marks: list[tuple[tuple[int, float], SubSection | None]] = []
    for sub in subs:
        if only_hand and not sub.by_hand:
            continue
        a = at(sub.start_page, sub.start_y)
        if start <= a < end:
            marks.append((a, sub))
    if not marks or marks[0][0] > start:
        # the chapter's first part: named by the sub-section at its top (as the editor's
        # _sub_at_top), even a finder's guess, which never cuts but names the part it opens
        top = next((x for x in subs if x.start_page == s.start_page
                    and abs(x.start_y - s.start_y) < TOP_SAME), None)
        marks.insert(0, (start, top))
    out: list[tuple[int, float, int, float, SubSection | None]] = []
    for k, (a, sub) in enumerate(marks):
        if k + 1 < len(marks):
            b = marks[k + 1][0]
            p1, y1 = (b[0] - 1, 1.0) if b[1] <= 0.0 else b
        else:
            p1, y1 = end
        if (p1, y1) <= a or (p1 < a[0]):
            continue
        out.append((a[0], a[1], p1, y1, sub))
    return out


def part_folder_pattern(chapter_pattern: str) -> str:
    """The folder of a chapter's part files is named like the chapter without the
    book's name ("Ch-02 - Ledger"), as he asked."""
    return chapter_pattern.replace("{book} - ", "").replace("{book}", "").strip(" -") or "{title}"


def _part_folder(folder: Path, pattern: str, book: str, num: int, title: str) -> Path:
    return folder / naming.fit_stem(folder, part_folder_pattern(pattern), book, num, title)


def _sub_jobs(s: Section, whole: _Seg, folder: Path, chapter_pattern: str, part_pattern: str,
              book: str, num: int, title: str, crop: bool, part: str = "",
              pfolder: Path | None = None, only_hand: bool | None = None) -> list[_Job]:
    """One extra file per part of a chapter, in a folder named like the chapter
    (or in pfolder when given: a chapter file split later)."""
    parts = chapter_parts(s, only_hand=only_hand)
    if len(parts) < 2:
        return []
    out: list[_Job] = []
    if pfolder is None:
        pfolder = _part_folder(folder, chapter_pattern, book, num, title)
    for n, (p0, y0, p1, y1, sub) in enumerate(parts, start=1):
        name = naming.clean(sub.label) if sub is not None and (sub.short or sub.title) else ""
        lit = name.replace("{", "(").replace("}", ")")
        pat = part_pattern.replace("{pnum}", str(n)).replace("{part}", lit)
        stem = naming.fit_stem(pfolder, pat, book, num, title)
        if not crop:
            y0, y1 = 0.0, 1.0
        shown = (sub.title or sub.label) if sub is not None and (sub.short or sub.title) else f"Part {n}"
        mark = [SubSection(p0, y0, sub.kind, sub.title, sub.certainty, sub.why, sub.short)] \
            if sub is not None and sub.title else []
        seg = _Seg(s, p0, y0, p1, y1, shown, mark)
        out.append(_Job("subsection", f"{title} - {shown}", pfolder, stem, [seg], part, num,
                        str(s.number or "").strip()))
    return out


def _unique_stems(jobs: list[_Job], reserved: set[str], book_dir: Path) -> None:
    """Two files of one run never share a name (two papers both numbered 1,
    two chapters with the same number and title...): later ones get ' (2)'.
    Names are compared as Windows does, ignoring case."""
    used: set[tuple[str, str]] = {(os.path.normcase(str(book_dir)), r) for r in reserved}
    for j in jobs:
        key_dir = os.path.normcase(str(j.folder))
        stem, n = j.stem, 1
        while (key_dir, stem.lower()) in used:
            n += 1
            stem = f"{j.stem} ({n})"
        used.add((key_dir, stem.lower()))
        j.stem = stem


def _ranges(nums: list[int]) -> list[list[int]]:
    out: list[list[int]] = []
    for n in nums:
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return out


def _why(e: OSError) -> str:
    if e.errno == errno.ENOSPC or getattr(e, "winerror", None) in (39, 112):
        return "the disk is full"
    if isinstance(e, PermissionError):
        return "permission denied (is the file open in another program, or the folder read-only?)"
    return e.strerror or str(e)


class _Sink:
    """The open temp file without a .name, so PyMuPDF writes through this
    handle instead of reopening the file by name (which Windows refuses)."""

    def __init__(self, f):
        self._f = f

    def write(self, data):
        return self._f.write(data)

    def seek(self, offset, whence=0):
        return self._f.seek(offset, whence)

    def tell(self):
        return self._f.tell()

    def truncate(self, size=None):
        return self._f.truncate(size)


def _save_pdf(doc: pymupdf.Document, f) -> None:
    """Write the PDF into the open temp file f (tests replace this to fail)."""
    doc.save(f, garbage=3, deflate=True)


def _outline(job: _Job, items: list[pages.PageItem], doc: pymupdf.Document) -> list[list]:
    """Bookmarks for one saved file: its sub-sections; a combined paper +
    marking scheme file gets one entry per part (sub-sections below them)."""
    toc: list[list] = []
    multi = len(job.segments) > 1
    for si, seg in enumerate(job.segments):
        idx = [k for k, it in enumerate(items) if it.seg == si]
        if not idx:
            continue
        level = 1
        if multi:
            toc.append([1, seg.label, idx[0] + 1])
            level = 2
        if not seg.subs:
            if not multi:
                toc.append([1, job.title, 1])
            continue
        first = (items[idx[0]].page, items[idx[0]].y0)
        for k, sub in enumerate(seg.subs):
            nxt = seg.subs[k + 1] if k + 1 < len(seg.subs) else None
            at = (sub.start_page, sub.start_y)
            if at < first:   # began in an earlier part of a size-capped file
                if nxt is None or (nxt.start_page, nxt.start_y) > first:
                    toc.append([level, sub.title, idx[0] + 1])
                continue
            hit = next((j for j in idx if items[j].page >= sub.start_page), None)
            if hit is None:
                continue
            it, pg = items[hit], doc[hit]
            entry: list = [level, sub.title, hit + 1]
            if it.page == sub.start_page and sub.start_y > it.y0 and pg.rotation == 0:
                y = (sub.start_y - it.y0) / max(1e-6, it.y1 - it.y0) * pg.rect.height
                entry.append({"kind": pymupdf.LINK_GOTO, "to": pymupdf.Point(0, max(0.0, y - 4)),
                              "zoom": 0})
            toc.append(entry)
    return toc


class _OcrPool:
    """Windows OCR of the scanned pages for searchable text, on 8 threads,
    started before the files are written so it runs ahead of them."""

    def __init__(self, source: Path, todo: dict[int, int], threads: int = OCR_THREADS):
        self._local = threading.local()
        self._docs: list[pymupdf.Document] = []
        self._lock = threading.Lock()
        self._source = str(source)
        self.failed: str | None = None
        self.seconds = 0.0
        self.ex = ThreadPoolExecutor(max_workers=max(1, min(threads, os.cpu_count() or 4)),
                                     thread_name_prefix="export-ocr")
        self.futures = {p: self.ex.submit(self._work, p, rot) for p, rot in sorted(todo.items())}

    def _work(self, p: int, rot: int) -> list[textlayer.Word]:
        d = getattr(self._local, "doc", None)
        if d is None:
            d = self._local.doc = pymupdf.open(self._source)
            with self._lock:
                self._docs.append(d)
        t0 = time.perf_counter()
        out = textlayer.ocr_words(d[p - 1], rot)
        with self._lock:
            self.seconds += time.perf_counter() - t0
        return out

    def words(self, p: int, check_cancel) -> list[textlayer.Word] | None:
        fut = self.futures.get(p)
        if fut is None or self.failed:
            return None
        while True:
            check_cancel()
            try:
                return fut.result(timeout=0.2)
            except FuturesTimeout:
                continue
            except Exception as e:
                from ..ocr import OcrUnavailable
                if isinstance(e, OcrUnavailable):
                    self.failed = str(e)
                else:
                    log.warning("ocr for searchable text failed", exc_info=True, extra={"page": p})
                return None

    def close(self) -> None:
        self.ex.shutdown(wait=True, cancel_futures=True)
        docs, self._docs = self._docs, []
        for d in docs:
            d.close()


# --------------------------------------------------------------- the run

class _Run:
    def __init__(self, src: pymupdf.Document, source: Path, book_dir: Path, plan: BookPlan,
                 o: ExportOptions, fixes: dict[int, pages.PageFixes], cleaner, progress, cancel,
                 total_pages: int):
        self.src, self.source, self.book_dir, self.plan, self.o = src, source, book_dir, plan, o
        self.spec = PRESETS[Preset(o.preset)]
        self.compression = Compression(o.compression)
        self.fixes, self.cleaner = fixes, cleaner
        self.progress, self.cancel = progress, cancel
        self.cap = int(o.max_mb * 1024 * 1024) if o.max_mb else 0
        self.total = max(1, total_pages)
        self.done = 0
        self.temps: set[Path] = set()
        self.files: list[ExportedFile] = []
        self.warnings: list[str] = []
        self.current = ""  # name of the file being written, for messages
        self.written: list[Path] = []      # never replaced by a later file of the same run
        self.ocr: _OcrPool | None = None
        self.index_paths: list[Path] = []
        self.book = ""                     # the book's display name, as used in the file names
        self.removed: list[Path] = []      # old files a Replace took away (not written again)

    def protect(self) -> tuple[Path, ...]:
        return (self.source, *self.written)

    def _tick(self, text: str) -> None:
        if self.progress:
            self.progress(min(0.99, self.done / self.total), text)

    def _check_cancel(self) -> None:
        if self.cancel and self.cancel():
            raise _Cancelled()

    def _save_group(self, items: list[pages.PageItem], folder: Path, title: str,
                    job: _Job | None = None) -> tuple[Path, int, str, list[str]]:
        doc = pages.build(self.src, items)
        tmp = safewrite.temp_path_in(folder)
        self.temps.add(tmp)
        marks: list[str] = []
        try:
            doc.set_metadata({"title": title, "creator": f"{appinfo.APP_NAME} {appinfo.VERSION}",
                              "producer": f"{appinfo.APP_NAME} {appinfo.VERSION}"})
            if job is not None and self.o.bookmarks:
                toc = _outline(job, items, doc)
                if toc:
                    doc.set_toc(toc)
                    marks = [e[1] for e in toc]
            if self.compression is Compression.OFF:
                with open(tmp, "w+b") as f:
                    _save_pdf(doc, _Sink(f))
                    size, sha = safewrite.flush_and_hash(f)
                return tmp, size, sha, marks
            buf = io.BytesIO()
            _save_pdf(doc, buf)
        finally:
            doc.close()
        plain = buf.getvalue()
        del buf
        try:
            got = compress.shrink(plain, self.compression, lambda k, n: self._shrink_step(title, k, n))
        except _Cancelled:
            raise
        except Exception as e:  # noqa: BLE001  making it smaller is a bonus: the plain file is right
            log.exception("compression failed; the file is saved without it", extra={"file": title})
            got = compress.Outcome(None, f"compression failed ({type(e).__name__})")
        if got.data is None:
            log.info("file saved without compression", extra={"file": title, "why": got.reason})
        else:
            log.info("file made smaller", extra={"file": title, "before": len(plain), "after": len(got.data),
                                                 "resaved": got.pictures_resaved, "kept": got.pages_kept})
        with open(tmp, "w+b") as f:   # the uncompressed file when the smaller one was not the same
            f.write(got.data if got.data is not None else plain)
            size, sha = safewrite.flush_and_hash(f)
        return tmp, size, sha, marks

    def _shrink_step(self, title: str, k: int, n: int) -> None:
        self._check_cancel()
        if self.progress and k % 10 == 0:
            self.progress(min(0.99, self.done / self.total), f"{title}: checking page {k + 1} of {n}")

    def write_job(self, job: _Job) -> None:
        self.current = job.stem + ".pdf"
        items: list[pages.PageItem] = []
        dropped: list[int] = []
        for p, y0, y1, si in job.pages():
            self._check_cancel()
            fx = self.fixes.get(p) or pages.PageFixes()
            if fx.drop:
                dropped.append(p)
            else:
                it = pages.prepare(self.src, p, fx, self.spec, self.cleaner, self.cap > 0, y0, y1)
                it.seg = si
                if self.ocr is not None:
                    it.words = self.ocr.words(p, self._check_cancel)
                items.append(it)
            self.done += 1
            self._tick(f"{job.stem}: page {p}")
        if not items:
            self.warnings.append(f"'{job.title}' has no pages left after leaving out blank pages; not written")
            return
        job.folder.mkdir(parents=True, exist_ok=True)

        queue = pages.pack(items, self.cap * CAP_MARGIN) if self.cap else [items]
        saved: list[tuple[Path, int, str, list[pages.PageItem], list[str]]] = []
        while queue:
            self._check_cancel()
            group = queue.pop(0)
            tmp, size, sha, marks = self._save_group(group, job.folder, job.title, job)
            if self.cap and size > self.cap and len(group) > 1:
                self.temps.discard(tmp)
                safewrite.remove_quietly(tmp)
                scale = size / max(1.0, pages.estimate(group)) * 1.05
                sub = pages.pack(group, self.cap * CAP_MARGIN, scale)
                if len(sub) < 2:
                    mid = len(group) // 2
                    sub = [group[:mid], group[mid:]]
                queue[0:0] = sub
                continue
            if self.cap and size > self.cap:
                self.warnings.append(f"'{job.title}': page {group[0].page} alone is "
                                     f"{size / 1048576:.1f} MB, bigger than the {self.o.max_mb} MB cap")
            saved.append((tmp, size, sha, group, marks))

        many = len(saved) > 1
        for n, (tmp, size, sha, group, marks) in enumerate(saved, start=1):
            stem = f"{job.stem} - Part {n}" if many else job.stem
            self.current = stem + ".pdf"
            final = safewrite.finalize(tmp, job.folder / self.current, self.o.overwrite, self.protect())
            self.temps.discard(tmp)
            self.written.append(final)
            src_pages = [it.page for it in group]
            lo, hi = src_pages[0], src_pages[-1]
            f = ExportedFile(
                path=final,
                name=final.relative_to(self.book_dir).as_posix(),
                kind=job.kind,
                title=f"{job.title} (Part {n})" if many else job.title,
                part=n if many else None,
                source_ranges=_ranges(src_pages),
                page_count=len(group),
                size_bytes=size,
                sha256=sha,
                rotated_pages=[it.page for it in group if self.fixes.get(it.page) and self.fixes[it.page].rotate],
                cleaned_pages=[it.page for it in group if it.cleaned],
                dropped_pages=[p for p in dropped if lo <= p <= hi] if many else dropped,
                cut_pages=[[it.page, round(it.y0, 4), round(it.y1, 4)] for it in group if it.cut],
                bookmarks=marks,
                searchable_pages=[it.page for it in group if it.words],
                book_part=job.part,
                number=job.number,
                number_text=job.number_text,
            )
            self.files.append(f)
            log.info("file written", extra={"file": f.name, "pages": f.page_count,
                                            "bytes": f.size_bytes, "kind": f.kind})

    def cleanup(self) -> None:
        if self.ocr is not None:
            self.ocr.close()
        for t in list(self.temps):
            safewrite.remove_quietly(t)
            self.temps.discard(t)


def _write_manifest(run: _Run, status: ExportStatus, fp: str, o: ExportOptions) -> Path:
    payload = {
        "app": appinfo.APP_NAME,
        "version": appinfo.VERSION,
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "status": status.value,
        "book": run.book,
        "source": {"name": run.source.name, "fingerprint": fp, "pages": run.plan.page_count},
        "options": o.to_dict(),
        "files": [f.to_dict() for f in run.files],
        "index_files": [p.relative_to(run.book_dir).as_posix() for p in run.index_paths],
        "warnings": run.warnings,
    }
    data = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    return safewrite.atomic_write_bytes(run.book_dir / MANIFEST_NAME, data, o.overwrite, run.protect())


def _write_index(run: _Run, book: str, o: ExportOptions) -> None:
    pdf, csv = index.build(book, run.source.name, run.plan.page_count, run.files)
    stem = naming.safe_name(f"{book} - {INDEX_SUFFIX}")
    for data, ext in ((pdf, ".pdf"), (csv, ".csv")):
        run.current = stem + ext
        path = safewrite.atomic_write_bytes(run.book_dir / (stem + ext), data, o.overwrite, run.protect())
        run.written.append(path)
        run.index_paths.append(path)


def _check_hand_cuts(src: pymupdf.Document, plan: BookPlan, fixes: dict[int, pages.PageFixes],
                     cleaner: pages.Cleaner | None = None) -> None:
    """Every part line he drew must sit in a white gap of its page AS IT WILL BE EXPORTED
    (the turn in force applied), measured with no reach: the line must already be in a gap.
    A page turned after its line was drawn has its print somewhere else, and a cut there
    would put the top of a printed line in one file and its bottom in the next.
    A page the export cleans is measured on the cleaned picture (straightening moves its
    lines), as the parts editor measures it; its cut is then settled in that picture."""
    from ..subsections import cutline
    for s in plan.sections:
        if not s.included or s.kind != SectionKind.CHAPTER or not any(x.by_hand for x in s.subsections):
            continue
        for n, (p0, y0, _p1, _y1, sub) in enumerate(chapter_parts(s, only_hand=True)):
            if n == 0 or sub is None or not sub.by_hand or not 1e-6 < y0 < 1 - 1e-6:
                continue        # the chapter's own start, or a page break: nothing is cut
            fx = fixes.get(p0)
            if fx is not None and fx.drop:
                continue
            clean = cleaner if (fx is not None and fx.clean) else None
            y, _why = cutline.snap(cutline.page_gaps(src[p0 - 1], fx.rotate if fx else 0, clean=clean),
                                   y0, reach=0.0)
            if y is None:
                name = s.title or (f"Chapter {s.number}" if s.number else "a chapter")
                raise _Refused(f"The part line on page {p0} of “{name}” cuts through printed text on the "
                               "page as it will be exported (was the page turned after the line was drawn?). "
                               "Move it to a white gap in Split into parts… (Ctrl+P). Nothing was written.")


def _old_manifest(book_dir: Path) -> dict:
    """The last export's split_manifest.json in book_dir; {} when there is none or it cannot be read."""
    try:
        data = json.loads((book_dir / MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _old_record(book_dir: Path) -> list[dict]:
    """The files the last export into book_dir listed (its split_manifest.json); [] when there
    is none or it cannot be read (then nothing is ever removed)."""
    files = _old_manifest(book_dir).get("files")
    return [f for f in files if isinstance(f, dict)] if isinstance(files, list) else []


def other_book_in(book_dir: Path, fingerprint: str) -> bool:
    """True when book_dir holds the export of ANOTHER PDF (its record names a different file):
    a Replace there would write over, and clear away, that book's files (audit 2.9 F3)."""
    src = _old_manifest(book_dir).get("source")
    fp = src.get("fingerprint") if isinstance(src, dict) else None
    return isinstance(fp, str) and bool(fp) and fp != fingerprint


def _is_same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _can_replace(path: Path) -> bool:
    """False when another program holds the file so that it cannot be written over (a PDF viewer
    showing it). Asks Windows for delete access, which is what replacing it needs, and lets go at
    once: the file is not changed. Elsewhere, or when it cannot be asked, True."""
    if os.name != "nt":
        return True
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.restype = wintypes.HANDLE
        k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        delete, share_all, open_existing = 0x00010000, 0x7, 3
        h = k32.CreateFileW(str(path), delete, share_all, None, open_existing, 0x80, None)
        if h in (None, wintypes.HANDLE(-1).value):
            return ctypes.get_last_error() not in (32, 33)      # in use by another program, locked
        k32.CloseHandle(h)
        return True
    except Exception:  # noqa: BLE001  the check is a courtesy: the write itself still reports
        return True


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# the kinds of file an export writes (and so a later Replace may take away again)
_OWN_KINDS = {"chapter", "sample_paper", "marking_scheme", "paper_with_scheme", "appendix", "front_matter",
              "subsection"}


def old_files_to_remove(book_dir: Path, old: list[dict], keep: set[str], parts: bool, whole: bool,
                        check_hash: bool = True) -> list[Path]:
    """The files the PREVIOUS export listed that a Replace export takes away because it does not
    write them again (a chapter renamed, joined or split; a part line moved or removed; a size
    limit changed), so the folder holds this export only (audit 2.9 F2). Only a file that:
    the old record lists, of a kind an export writes, inside the book folder, not in keep
    (normcased paths: what this export writes, the source), still the size (and, with
    check_hash, the sha256) that export wrote: never the source, never anything else, never a
    file he changed since. Part files only when this export writes parts itself: "Export
    chapters" keeps the parts an earlier export made (audit 2.9 F1)."""
    out: list[Path] = []
    base = book_dir.resolve()
    for f in old:
        name, kind = f.get("name"), f.get("kind")
        if kind not in _OWN_KINDS or not isinstance(name, str) or not name.strip():
            continue
        if kind == "subsection" and not parts:
            continue
        rel = Path(name)
        if rel.is_absolute() or rel.drive or ".." in rel.parts or \
                (kind == "subsection" and len(rel.parts) < 2 and not whole):
            continue
        path = (base / rel).resolve()
        if base not in path.parents or os.path.normcase(str(path)) in keep or not path.is_file():
            continue
        if path.stat().st_size != f.get("size_bytes") or (check_hash and _sha256(path) != f.get("sha256")):
            continue        # changed since that export (his own notes on it?): not Split+'s any more
        out.append(path)
    return out


def _prune_old_files(run: _Run, old: list[dict], whole: bool, parts: bool) -> list[Path]:
    """Replace: after the new files and record are in place, the old export's files this one did
    not write again go (old_files_to_remove). A folder left empty goes too. Never fails the
    export: a file that cannot be removed is left where it is."""
    removed: list[Path] = []
    try:
        base = run.book_dir.resolve()
        keep = {os.path.normcase(str(p.resolve())) for p in (*run.written, run.source)}
        for path in old_files_to_remove(run.book_dir, old, keep, parts, whole):
            try:
                os.remove(path)
            except OSError:
                log.warning("old file not removed", exc_info=True, extra={"file": path.name})
                continue
            removed.append(path)
        for d in sorted({p.parent for p in removed}, key=lambda p: len(p.parts), reverse=True):
            if d != base:
                try:
                    d.rmdir()               # only when empty
                except OSError:
                    pass
    except Exception:  # noqa: BLE001  the export itself is done and recorded
        log.exception("old files not checked")
    if removed:
        log.info("old files removed", extra={"count": len(removed)})
    run.removed = removed
    return removed


def export_book(plan: BookPlan, source_pdf: Path, out_dir: Path, options: ExportOptions | None = None,
                progress: Callable[[float, str], None] | None = None,
                cancel: Callable[[], bool] | None = None,
                cleaner: pages.Cleaner | None = None) -> ExportResult:
    """Write the plan's included sections as PDFs under out_dir.

    cleaner(image) -> image is the engine's page-cleaning step. It receives the
    page upright (any rotate fix already applied) as an RGB uint8 numpy array
    (H, W, 3) and returns an RGB (H, W, 3) or grey (H, W) uint8 array.
    """
    t0 = time.perf_counter()
    o = options or ExportOptions()
    source, out_dir = Path(source_pdf), Path(out_dir)
    src: pymupdf.Document | None = None
    run: _Run | None = None

    def finish(status: ExportStatus, message: str, manifest: Path | None = None) -> ExportResult:
        return ExportResult(status, message, run.book_dir if run else None, run.files if run else [],
                            manifest, run.warnings if run else [], round(time.perf_counter() - t0, 3),
                            list(run.index_paths) if run else [], list(run.removed) if run else [])

    try:
        # ---- every check happens before anything is written
        try:
            problems = o.problems()
            if problems:
                raise _Refused("Export settings: " + "; ".join(problems) + ".")
            problems = plan.check()
            if problems:
                raise _Refused("The chapter plan has problems: " + "; ".join(problems) + ".")
            if not source.is_file():
                raise _Refused(f"The book '{source.name}' was not found.")
            fp = fingerprint(source)
            if fp != plan.fingerprint:
                raise _Refused(f"'{source.name}' is not the file this plan was made for (it has changed "
                               "or is a different book). Analyse it again before exporting.")
            try:
                src = pymupdf.open(source)  # read only; never saved
            except Exception as e:
                raise _Refused(f"'{source.name}' could not be opened as a PDF: {e}")
            if src.needs_pass:
                raise _Refused(f"'{source.name}' is password-protected.")
            if src.page_count != plan.page_count:
                raise _Refused(f"'{source.name}' has {src.page_count} pages but the plan expects "
                               f"{plan.page_count}.")
            fixes = _fix_map(plan)
            book = naming.safe_name(o.book_name or source.stem, "Book")
            book_dir = out_dir / book if o.book_subfolder else out_dir
            if o.whole_file and os.path.normcase(os.path.abspath(book_dir)) == \
                    os.path.normcase(os.path.abspath(source.parent)):
                # its parts go to a folder of their own: the record of the export the file
                # came from (split_manifest.json beside it) must never be touched
                raise _Refused(f"The parts of '{source.name}' must go to a new folder, not the one it is in.")
            jobs = _plan_jobs(plan, o, book, book_dir)
            if not jobs:
                raise _Refused("Nothing to export: no sections are ticked for export.")
            if MidPage(o.mid_page) == MidPage.CROP and (o.whole_file or o.subsection_files or o.drawn_parts):
                _check_hand_cuts(src, plan, fixes, cleaner)
            if o.overwrite and other_book_in(book_dir, fp):
                raise _Refused(f"{book_dir} holds the files of another PDF. Nothing was written: "
                               "export with Keep both, or choose another folder.")
            old_files = _old_record(book_dir) if o.overwrite else []
            if o.overwrite:
                # a file it would write over that another program holds open: refused before
                # anything is written, never a folder half new and half old (audit 2.9 F9)
                targets = [Path(j.folder) / f"{j.stem}.pdf" for j in jobs]
                if o.index_file and not o.whole_file:
                    stem = naming.safe_name(f"{book} - {INDEX_SUFFIX}")
                    targets += [book_dir / (stem + ".pdf"), book_dir / (stem + ".csv")]
                # the book itself is never a target: the exporter gives that name " (2)" instead
                held = [t for t in targets if t.is_file() and not _is_same_file(t, source)
                        and not _can_replace(t)]
                if held:
                    raise _Refused(f"'{held[0].name}'" + (f" and {len(held) - 1} more" if len(held) > 1 else "")
                                   + " cannot be replaced: it is open in another program. Close it and "
                                   "export again. Nothing was written.")
            exported = sorted({p for j in jobs for p, *_ in j.pages()})
            total_pages = sum(1 for j in jobs for _ in j.pages())
            to_clean = [p for p in exported if p in fixes and fixes[p].clean and not fixes[p].drop]
            if to_clean and cleaner is None:
                shown = ", ".join(map(str, to_clean[:8])) + (" ..." if len(to_clean) > 8 else "")
                raise _Refused(f"{len(to_clean)} page(s) are marked to be cleaned (pages {shown}) but no "
                               "cleaning step was supplied. Nothing was written.")
        except naming.PathTooLong as e:
            raise _Refused(str(e)[0].upper() + str(e)[1:] + ".")

        run = _Run(src, source, book_dir, plan, o, fixes, cleaner, progress, cancel, total_pages)
        run.book = book
        log.info("export started", extra={"book": source.name, "files": len(jobs),
                                          "pages": len(exported), "preset": Preset(o.preset).value})
        try:
            if o.searchable_text:
                todo = {p: (fixes[p].rotate if p in fixes else 0) for p in exported
                        if not (p in fixes and fixes[p].drop) and textlayer.needs_text(src[p - 1])}
                if todo:
                    run.ocr = _OcrPool(source, todo)
            book_dir.mkdir(parents=True, exist_ok=True)
            for job in jobs:
                run.write_job(job)
            if run.ocr is not None:
                if run.ocr.failed:
                    run.warnings.append(f"Searchable text was not added: {run.ocr.failed}")
                log.info("searchable text", extra={"pages": len(run.ocr.futures),
                                                   "ocr_seconds": round(run.ocr.seconds, 1)})
            if o.index_file and run.files and not o.whole_file:
                _write_index(run, book, o)
            run.current = MANIFEST_NAME
            manifest = _write_manifest(run, ExportStatus.DONE, fp, o)
            if old_files:
                _prune_old_files(run, old_files, o.whole_file, any(j.kind == "subsection" for j in jobs))
        except _Cancelled:
            run.cleanup()
            manifest = None
            if run.files:
                try:
                    manifest = _write_manifest(run, ExportStatus.CANCELLED, fp, o)
                except Exception:
                    log.exception("manifest not written after cancel")
            log.info("export cancelled", extra={"book": source.name, "files_kept": len(run.files)})
            return finish(ExportStatus.CANCELLED,
                          f"Export cancelled. {len(run.files)} finished file(s) kept; "
                          "the file in progress was removed.", manifest)
        except OSError as e:
            run.cleanup()
            log.error("export failed writing a file", exc_info=True,
                      extra={"book": source.name, "file": run.current})
            return finish(ExportStatus.FAILED,
                          f"Could not write '{run.current}': {_why(e)}. {len(run.files)} finished file(s) "
                          "kept; nothing half-written was left behind.")
        except pages.CleanerError as e:
            run.cleanup()
            log.error("cleaner returned a bad image", extra={"book": source.name, "file": run.current})
            return finish(ExportStatus.FAILED, f"Could not write '{run.current}': {e}.")
        except Exception as e:
            run.cleanup()
            log.exception("export failed", extra={"book": source.name, "file": run.current})
            return finish(ExportStatus.FAILED,
                          f"Unexpected problem while writing '{run.current}': {e}. "
                          f"{len(run.files)} finished file(s) kept; nothing half-written was left behind.")
        if progress:
            progress(1.0, "Done")
        log.info("export done", extra={"book": source.name, "files": len(run.files),
                                       "seconds": round(time.perf_counter() - t0, 2)})
        msg = f"{len(run.files)} file(s) written."
        if run.removed:
            msg += f" {len(run.removed)} old file(s) from the last export removed."
        return finish(ExportStatus.DONE, msg, manifest)
    except _Refused as e:
        log.warning("export refused", extra={"book": source.name, "why": str(e)})
        return finish(ExportStatus.FAILED, str(e))
    except Exception as e:  # while checking: nothing has been written
        log.exception("export check failed", extra={"book": source.name})
        return finish(ExportStatus.FAILED, f"Could not check '{source.name}' before exporting: {e}. "
                                           "Nothing was written.")
    finally:
        if run:
            run.cleanup()
        if src is not None:
            src.close()
