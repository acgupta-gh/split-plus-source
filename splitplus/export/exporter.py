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
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Collection, Iterable

import pymupdf

from .. import appinfo
from ..fingerprint import fingerprint
from ..log import get_logger
from ..models import BookPlan, FixKind, Section, SectionKind, SubSection, at_top, top_line
from ..pagecopy import CannotRead, cannot_read, read_failed, system_fault
from ..pageedits import PageEdits, open_source
from . import asbook, compress, index, naming, pages, picked, safewrite, textlayer
from .options import (PAPERS_FOLDER, PRESETS, SCHEMES_FOLDER, UNNAMED_FOLDER, Compression, ExportOptions,
                      MidPage, PaperLayout, PartLayout, Preset)

log = get_logger("splitplus.export")

MANIFEST_NAME = "split_manifest.json"
LEFT = "left_behind"             # in it: older files a Replace could not take away (_left_behind)
RECORD_BUSY = ("What the last export wrote into this folder cannot be read just now: another program is using its "
               "record (split_manifest.json), or it is only online. Try again in a moment, or export with Keep both.")
INDEX_SUFFIX = "Index"          # "<book> - Index.pdf" / ".csv"
OCR_THREADS = 8
CAP_MARGIN = 0.94  # pack to 94% of the cap; the saved size is then checked
PART_FOLDER_MAX = 40   # by part: a long name of his own is cut to this for its folder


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
    moved_pages: list[int] = field(default_factory=list)       # his moves (2.10): book pages not in book order
    replaced_pages: list[list] = field(default_factory=list)   # [book page, "file, page"]: from his rescan
    inserted_pages: list[list] = field(default_factory=list)   # [after book page, "file, page"]
    straightened_pages: list[list] = field(default_factory=list)  # [book page, degrees]: his hand tilt
    recipe: str = ""              # what it was made from (_recipe): "Only the missing files" checks it
    part_kind: str = ""           # a part file: its standard kind ("MCQs", partnames.key_of); "" = unnamed
    of_chapter: str = ""          # a part file: its chapter's own file, as `name` without ".pdf"
    same_as: str = ""             # "Both": the same part's file in its chapter's folder, written the same way

    def to_dict(self) -> dict[str, Any]:
        # only when there are any: a book with none of his page fixes keeps the manifest it had
        extra = {k: v for k, v in (("moved_pages", self.moved_pages), ("replaced_pages", self.replaced_pages),
                                   ("inserted_pages", self.inserted_pages),
                                   ("straightened_pages", self.straightened_pages),
                                   ("recipe", self.recipe), ("part_kind", self.part_kind),
                                   ("of_chapter", self.of_chapter), ("same_as", self.same_as)) if v}
        return {
            "name": self.name, "kind": self.kind, "title": self.title, "part": self.part,
            "book_part": self.book_part, "number": self.number, "number_text": self.number_text,
            "source_pages": self.source_ranges, "page_count": self.page_count,
            "size_bytes": self.size_bytes, "sha256": self.sha256,
            "rotated_pages": self.rotated_pages, "cleaned_pages": self.cleaned_pages,
            "dropped_pages": self.dropped_pages, "cut_pages": self.cut_pages,
            "bookmarks": self.bookmarks, "searchable_pages": self.searchable_pages,
            **extra,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any], book_dir: Path) -> "ExportedFile":
        """A file an earlier export listed in its record (to_dict)."""
        def listed(key: str) -> list:
            return list(d.get(key) or [])
        return cls(path=book_dir / d["name"], name=d["name"], kind=str(d["kind"]), title=str(d.get("title") or ""),
                   part=d.get("part"), source_ranges=[[int(a), int(b)] for a, b in listed("source_pages")],
                   page_count=int(d.get("page_count") or 0), size_bytes=int(d.get("size_bytes") or 0),
                   sha256=str(d.get("sha256") or ""), rotated_pages=listed("rotated_pages"),
                   cleaned_pages=listed("cleaned_pages"), dropped_pages=listed("dropped_pages"),
                   cut_pages=listed("cut_pages"), bookmarks=listed("bookmarks"),
                   searchable_pages=listed("searchable_pages"), book_part=str(d.get("book_part") or ""),
                   number=d.get("number"), number_text=str(d.get("number_text") or ""),
                   moved_pages=listed("moved_pages"), replaced_pages=listed("replaced_pages"),
                   inserted_pages=listed("inserted_pages"), straightened_pages=listed("straightened_pages"),
                   recipe=str(d.get("recipe") or ""), part_kind=str(d.get("part_kind") or ""),
                   of_chapter=str(d.get("of_chapter") or ""), same_as=str(d.get("same_as") or ""))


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
    kept: int = 0                                       # the last export's files still there beside the new ones
    left_out: int = 0                                   # parts he left out: they got no file of their own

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
    edits: PageEdits | None = None   # his moved pages (2.10): whole pages of one part, put in his order
    recipe: str = ""                 # what it is made from (_set_recipes)
    rows: list | None = None         # a part file's pages when his move crosses a part line (2.10 review #5)
    left_out: bool = False           # a part he left out: planned like the others (names, moves), never written
    part_kind: str = ""              # a part's kind, and the chapter it is cut from: only recorded (library/gather)
    chapter: "_Job | None" = field(default=None, repr=False, compare=False)
    # "One file" (27 Dec 2026): the parts of one kind this file is made of, in the book's order, each
    # planned like a file of its own (left out or not, his moves); segments = those not left out
    pieces: "list[_Job]" = field(default_factory=list)
    part_name: str = ""              # the part's name as his list has it: its folder, by part
    # "Both" (28 Dec 2026): this file is the same as that one, in the folder of its part. What is planned
    # for that one (his moves, the pages) holds for this one: only names and folder are its own
    twin: "_Job | None" = field(default=None, repr=False, compare=False)
    # "Only the parts I pick" (export/picked.py): planned like the others, not written; and a file made of
    # parts that stand in the list themselves
    unsaved: bool = False
    gathers: bool = False

    @property
    def sections(self) -> list[Section]:
        return [g.section for g in self.segments]

    def pages(self) -> list[tuple[int, float, float, int]]:
        """(page, y0, y1, segment index) for every page this file holds, in order: the
        book's order, with his moves applied (`_check_page_edits` made sure each move's
        pages are whole pages of one part of one file, or the export was refused)."""
        if self.twin is not None:
            return self.twin.pages()
        if self.pieces:
            return self._joined()
        out = self._book_pages()
        if self.edits is None or not self.edits.orders:
            return out
        whole = [i for i, (p, a, b, _s) in enumerate(out) if a <= 1e-4 and b >= 1 - 1e-4]
        seq = self.edits.arrange([out[i][0] for i in whole])
        by_page = {out[i][0]: out[i] for i in whole}
        for i, p in zip(whole, seq):
            out[i] = by_page[p]
        return out

    def _joined(self) -> list[tuple[int, float, float, int]]:
        """The pages of several parts in one file: exactly what their own files would hold, one after
        the other. A page two of them share with nothing between them is one page again."""
        out: list[tuple[int, float, float, int]] = []
        for si, piece in enumerate(x for x in self.pieces if not x.left_out):
            for p, a, b, _s in piece.pages():
                if out and out[-1][0] == p:
                    _p, la, lb, ls = out[-1]
                    if abs(lb - a) <= 1e-4:              # the second begins where the first ends
                        out[-1] = (p, la, b, ls)
                        continue
                    if a <= la + 1e-4 and b >= lb - 1e-4:     # shared pages are not cut: whole in both
                        out[-1] = (p, a, b, ls)
                        continue
                out.append((p, a, b, si))
        return out

    def _book_pages(self) -> list[tuple[int, float, float, int]]:
        """(page, y0, y1, segment index) for every source page, in order.

        Without cutting (mid_page "overlap"), a page that ends one part and
        starts the next would come out whole twice in a combined paper + scheme
        file; it is kept once, under the later part, so that part's bookmark
        still lands on the page where it begins (review LOW, 6 Dec 2026).
        """
        if self.rows is not None:
            return list(self.rows)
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
    for p, a in plan.page_edits.tilt.items():     # his hand straightening (2.10)
        if a and 1 <= p <= plan.page_count:
            out.setdefault(p, pages.PageFixes()).tilt = float(a)
    return out


def _set_recipes(plan: BookPlan, jobs: list[_Job]) -> None:
    """Give each file a short mark of everything its pages are made from: which pages, where they
    are cut, and the fixes, moves and rescans on them. A file in the folder with another mark was
    made before his latest changes (review, 19 Dec 2026: "Only the missing files" wrote chapter 2
    from its new page and left chapter 1 ending at its old one, so two pages were in no file)."""
    fixes, ed = _fix_map(plan), plan.page_edits
    for j in jobs:
        segs = [[g.p0, round(g.y0, 3), g.p1, round(g.y1, 3)] for g in j.segments]
        mine = {p for g in j.segments for p in range(g.p0, g.p1 + 1)}
        fx = [[p, f.rotate, bool(f.drop), bool(f.clean), round(f.tilt or 0.0, 2)]
              for p, f in sorted(fixes.items()) if p in mine]
        moved = [list(o) for o in ed.orders if mine & set(o)]
        other = [[k, p, [s.to_dict() for s in ss]] for k, d in
                 (("r", {p: [s] for p, s in ed.replaced.items()}), ("i", ed.inserted), ("b", ed.before))
                 for p, ss in sorted(d.items()) if p in mine and ss]
        j.recipe = hashlib.sha256(json.dumps([segs, fx, moved, other]).encode("utf-8")).hexdigest()[:16]


def _part(s: Section) -> str:
    """The book Part a section belongs to; read this way so the export works
    with plans made before Section had a 'part' field."""
    return str(getattr(s, "part", "") or "").strip()


def is_back(s: Section) -> bool:
    """Back material the book gives no chapter number, and he none either (backmatter.is_after, less appendices)."""
    return s.back and s.kind == SectionKind.CHAPTER and naming.parse_number(s.number) is None


def _numbers(plan: BookPlan) -> dict[int, int]:
    """Section index -> number used in its file name. Unnumbered sections are
    counted within their book Part, so each Part starts again at 1. Back material (Section.back) is
    counted as an appendix, after those the book itself calls one ("Appendix I" stays 1)."""
    order = sorted(range(len(plan.sections)), key=lambda i: plan.sections[i].start_page)
    seq: dict[tuple[str, SectionKind], int] = {}
    nums: dict[int, int] = {}
    for i in order:
        s = plan.sections[i]
        if is_back(s):
            continue
        key = (_part(s), s.kind)
        seq[key] = seq.get(key, 0) + 1
        n = naming.parse_number(s.number)
        nums[i] = n if n is not None else seq[key]
    for i in order:
        if is_back(plan.sections[i]):
            key = (_part(plan.sections[i]), SectionKind.APPENDIX)
            nums[i] = seq[key] = seq.get(key, 0) + 1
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
                       "(Review, F9). Nothing was written.")
    if all(part_left_out(s, x[4]) for x in parts):
        raise _Refused("Every part of this chapter file is left out: put one back in the export first. "
                       "Nothing was written.")
    raw = naming.parse_number(s.number)
    pattern = whole_file_part_pattern(o.part_pattern, raw is not None)
    crop = MidPage(o.mid_page) == MidPage.CROP
    title = s.title or book
    jobs = _sub_jobs(s, _seg(s, crop, ""), book_dir, "", pattern, book, raw or 0, title, crop,
                     pfolder=book_dir, only_hand=True)
    _unique_stems(jobs, reserved=set(), book_dir=book_dir)
    return jobs


def _plan_jobs(plan: BookPlan, o: ExportOptions, book: str, book_dir: Path) -> list[_Job]:
    """The files this export writes."""
    return [j for j in _all_jobs(plan, o, book, book_dir) if not j.left_out and not j.unsaved]


def _all_jobs(plan: BookPlan, o: ExportOptions, book: str, book_dir: Path) -> list[_Job]:
    """The same with the parts he left out, marked, and those he did not pick (export/picked.py)."""
    if o.picked:
        return picked.jobs(plan, o, book, book_dir)
    return _book_jobs(plan, o, book, book_dir)


def _book_jobs(plan: BookPlan, o: ExportOptions, book: str, book_dir: Path) -> list[_Job]:
    """Every file of the book. The parts he left out are marked: the names of the parts beside them, and
    where his moved pages land, are worked out as if they were written."""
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
    how = PartLayout(o.part_layout)
    kind_folders: dict[tuple[str, str], str] = {}        # by part: one folder for "Drill" and "DRILL"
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
        part_pattern = o.part_pattern
        if is_back(s):                          # never "Ch-08" in a book of seven chapters
            pattern, part_pattern = naming.as_appendix(pattern), naming.as_appendix(part_pattern)
        pattern = naming.with_part(pattern, label)
        stem = naming.fit_stem(folder, pattern, book, num, title)
        segs = [_seg(x, crop, _part_label(x)) for x in group]
        own = _Job(kind, title or stem, folder, stem, segs, part, num, str(s.number or "").strip())
        jobs.append(own)
        if s.kind == SectionKind.CHAPTER and (o.subsection_files or (o.drawn_parts and any(x.by_hand for x in s.subsections))):
            # "Parts as files": every part line cuts (the chapter's own rule); off, only the
            # lines he drew make files
            subs = _sub_jobs(s, segs[0], folder, pattern, naming.with_part(part_pattern, label),
                             book, num, title or stem, crop, part,
                             pfolder=folder if how == PartLayout.PART else None,
                             only_hand=None if o.subsection_files else True,
                             rescans=plan.page_edits.replaced)
            if how != PartLayout.CHAPTER:
                subs = _by_part(subs, how, folder, pattern, book, num, title or stem, kind_folders)
            for j in subs:
                j.chapter = own
            jobs.extend(subs)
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
    subs = [] if s.whole else sorted(s.subsections, key=lambda x: (x.start_page, x.start_y))
    return _Seg(s, s.start_page, y0, s.end_page, y1, label, subs)


def rescanned_guesses(s: Section, rescans: Collection[int]) -> list[SubSection]:
    """The guesses that would cut this chapter part-way down a page he replaced by a rescan. Each
    was measured on the book's page, and a rescan is saved whole: its part begins with that page
    (chapter_parts), and he is told (review of 2.14, point 14)."""
    if s.whole or s.kind != SectionKind.CHAPTER or getattr(s, "hand_only", False):
        return []
    return [x for x in s.subsections if not x.by_hand and getattr(x, "cut", True) and x.start_page in rescans
            and 1e-6 < x.start_y < 1 - 1e-6 and (s.start_page, s.start_y) < (x.start_page, x.start_y)
            < (s.end_page, s.end_y)]


def chapter_parts(s: Section, only_hand: bool | None = None, rescans: Collection[int] = (),
                  ) -> list[tuple[int, float, int, float, SubSection | None]]:
    """The parts a chapter is cut into, in order: (p0, y0, p1, y1, its sub-section).

    Which lines cut (18 Dec 2026, his pick: guesses KEEP cutting when he touches one):
    every part line, the finder's guesses included, except a guess whose kind he set
    to "do not cut" in the parts plan (cut False: a bookmark only). A line of his
    (by_hand) always cuts. only_hand True = only his lines (a chapter file split later;
    "Parts as files" off, where only the lines he drew make files); None = the
    chapter's own rule: only his lines when an export record from before 2.13 said so
    (Section.hand_only), so an old book reopens the same.

    Every bit of the chapter is in exactly one part: the stretch before the first
    sub-section (when the first does not begin where the chapter does) is a part
    of its own. A sub-section at the chapter's very top ("Theory"; within a hair
    of its start: models.top_line), a guess or not, cutting or not, IS that first
    part, which begins exactly where the chapter does; with none there it
    has no sub-section (None) and so no name. A sub-section that begins at the
    very foot of a page begins at the top of the next. Parts with nothing in them
    are left out. Fewer than two parts = the chapter is one piece.

    rescans: the pages he replaced by a rescan, which is saved whole. A guess part-way down
    one begins with that page (the last one there, when there are several), unless a line of
    his begins there: his wins. A line of HIS part-way down one is left: the export refuses it."""
    def at(page: int, y: float) -> tuple[int, float]:
        return (page + 1, 0.0) if y >= 1.0 - 1e-6 else (page, max(0.0, y))

    start, end = at(s.start_page, s.start_y), (s.end_page, s.end_y)
    if s.whole:                # "Keep whole, no parts": nothing cuts it, his own lines included
        return [(start[0], start[1], end[0], end[1], None)]
    if only_hand is None:
        only_hand = bool(getattr(s, "hand_only", False))
    subs = sorted(s.subsections, key=lambda x: (x.start_page, x.start_y))
    top = top_line(s)
    marks: list[tuple[tuple[int, float], SubSection | None]] = []
    for sub in subs:
        if at_top(s, sub):
            continue
        if not sub.by_hand and (only_hand or not getattr(sub, "cut", True)):
            continue
        a = at(sub.start_page, sub.start_y)
        if not sub.by_hand and a[0] in rescans and start <= a < end and a[1] > 0.0:
            a = max(start, (a[0], 0.0))
            if any(m == a and x is not None and x.by_hand for m, x in marks):
                continue
        if a == start and top is not None and top.by_hand:
            continue
        if start <= a < end:
            marks.append((a, sub))
    if not marks or marks[0][0] > start:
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


def part_left_out(s: Section, sub: SubSection | None) -> bool:
    """Did he leave out this part (one of chapter_parts; None = a first part no line names)?"""
    return bool(sub.left_out if sub is not None else s.first_left_out)


def part_rows(s: Section, only_hand: bool | None = None, ed: PageEdits | None = None, crop: bool = True,
              ) -> list[tuple[SubSection | None, list[tuple[int, float, float]]]]:
    """Which pages each part file of the chapter holds, (page, from, to), the pages he moved and those
    he replaced by a rescan counted where they really land; [] = one piece. The same steps as the
    export (_sub_jobs, _parts_follow_moves), without names, folders or the PDF: the screen asks this
    after every change (ui/partsout)."""
    parts = chapter_parts(s, only_hand=only_hand, rescans=ed.replaced if ed is not None and crop else ())
    if s.kind != SectionKind.CHAPTER or len(parts) < 2:
        return []
    jobs = [_Job("subsection", "", Path(), "", [_Seg(s, p0, y0, p1, y1)]) for p0, y0, p1, y1, _sub in parts]
    if ed is not None and ed.orders:
        _parts_follow_moves(jobs, ed)
    return [(part[4], [(p, a, b) for p, a, b, _seg in j._book_pages()]) for part, j in zip(parts, jobs)]


def part_folder_pattern(chapter_pattern: str) -> str:
    """The folder of a chapter's part files is named like the chapter without the
    book's name ("Ch-02 - Ledger"), as he asked."""
    return chapter_pattern.replace("{book} - ", "").replace("{book}", "").strip(" -") or "{title}"


def _part_folder(folder: Path, pattern: str, book: str, num: int, title: str) -> Path:
    return folder / naming.fit_folder(folder, part_folder_pattern(pattern), book, num, title)


def _sub_jobs(s: Section, whole: _Seg, folder: Path, chapter_pattern: str, part_pattern: str,
              book: str, num: int, title: str, crop: bool, part: str = "",
              pfolder: Path | None = None, only_hand: bool | None = None,
              rescans: Collection[int] = ()) -> list[_Job]:
    """One extra file per part of a chapter, in a folder named like the chapter
    (or in pfolder when given: a chapter file split later)."""
    from ..subsections import partnames
    parts = chapter_parts(s, only_hand=only_hand, rescans=rescans if crop else ())
    if len(parts) < 2:
        return []
    out: list[_Job] = []
    if pfolder is None:
        pfolder = _part_folder(folder, chapter_pattern, book, num, title)
    for n, group in enumerate(partnames.file_groups(s, [x[4] for x in parts]), start=1):
        sub = parts[group[0]][4]
        name = naming.clean(sub.label) if sub is not None and (sub.short or sub.title) else ""
        lit = name.replace("{", "(").replace("}", ")")
        pat = part_pattern.replace("{pnum}", str(n)).replace("{part}", lit)
        if not name and not naming.clean(pat.replace("{title}", title)):
            pat = f"Part {n}"            # names made of the part's name alone, and it has none
        stem = naming.fit_stem(pfolder, pat, book, num, title)
        jobs = []
        for p0, y0, p1, y1, sub in (parts[k] for k in group):
            if not crop:
                y0, y1 = 0.0, 1.0
            shown = (sub.title or sub.label) if sub is not None and (sub.short or sub.title) else f"Part {n}"
            mark = [SubSection(p0, y0, sub.kind, sub.title, sub.certainty, sub.why, sub.short)] \
                if sub is not None and sub.title else []
            seg = _Seg(s, p0, y0, p1, y1, shown, mark)
            jobs.append(_Job("subsection", f"{title} - {shown}", pfolder, stem, [seg], part, num,
                             str(s.number or "").strip(), left_out=part_left_out(s, sub),
                             part_kind=partnames.key_of(sub) if name else "", part_name=name))
        out.append(jobs[0] if len(jobs) == 1 else _one_file(jobs, [parts[k][4] for k in group]))
    return out


def _by_part(subs: list[_Job], how: PartLayout, folder: Path, chapter_pattern: str, book: str, num: int,
             title: str, folders: dict[tuple[str, str], str]) -> list[_Job]:
    """A chapter's part files, in a folder for each part, named after the chapter as its own folder
    would be ("MCQs\\Ch-04 - Goodwill"); a kind that comes twice gives "... (2)" (_unique_stems).
    Both: these, after the ones in the chapter's folder."""
    out: list[_Job] = []
    base = part_folder_pattern(chapter_pattern)
    for n, j in enumerate(subs, start=1):
        said = j.part_name[:PART_FOLDER_MAX].rstrip(" .-") or UNNAMED_FOLDER
        key = os.path.normcase(str(folder)), naming.safe_name(said, "Part").casefold()
        if key not in folders:
            folders[key] = naming.fit_folder(folder, said.replace("{", "(").replace("}", ")"), "", 0, "")
        at = folder / folders[key]
        stem = naming.fit_stem(at, base if j.part_name else f"{base} (part {n})", book, num, title)
        out.append(replace(j, folder=at, stem=stem, twin=j if how == PartLayout.BOTH else None))
    return [*subs, *out] if how == PartLayout.BOTH else out


def _one_file(pieces: list[_Job], subs: list[SubSection]) -> _Job:
    """Several parts of one kind as one file, named as the first of them. A bookmark for each: its
    printed heading where they differ, numbered where several say the same."""
    from ..subsections import partnames
    first = pieces[0]
    marks = [(partnames.said(x) if len({partnames.said(y) for y in subs}) > 1 else "") or j.segments[0].label
             for j, x in zip(pieces, subs)]
    for k, (j, text) in enumerate(zip(pieces, marks)):
        j.segments[0].label = f"{text} ({marks[:k + 1].count(text)})" if marks.count(text) > 1 else text
    kept = [j for j in pieces if not j.left_out]
    return replace(first, segments=[j.segments[0] for j in kept or pieces], left_out=not kept, pieces=pieces)


def _each_part(jobs: Iterable[_Job]) -> list[_Job]:
    """The files, with those of "One file" taken apart into the parts they are made of. Each part
    once: its second file ("Both") goes by the first, and one PDF for each kind by the parts it is made of."""
    return [x for j in jobs if j.twin is None and not j.gathers for x in (j.pieces or [j])]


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


def _mark_name(s: Section, sub: SubSection) -> str:
    """A part's bookmark; a line with no name is called as its file is ("Part 2")."""
    from ..subsections import partnames
    if (sub.title or sub.short).strip():
        return sub.title if sub.title.strip() else sub.short
    parts = [x[4] for x in chapter_parts(s)]
    n = next((k for k, g in enumerate(partnames.file_groups(s, parts), start=1) if any(parts[i] is sub for i in g)), 0)
    return f"Part {n}" if n else "Part"


def _outline(job: _Job, items: list[pages.PageItem], doc: pymupdf.Document) -> list[list]:
    """Bookmarks for one saved file: its sub-sections; a combined paper +
    marking scheme file gets one entry per part (sub-sections below them)."""
    if job.pieces:
        return _outline_joined(job, items, doc)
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
                    toc.append([level, _mark_name(seg.section, sub), idx[0] + 1])
                continue
            # where its own first page is in the file (his moves may put a later page before
            # it: 2.10 review #9); else the first page after it, as before
            hit = next((j for j in idx if items[j].page == sub.start_page and not items[j].inserted), None)
            if hit is None:
                hit = next((j for j in idx if items[j].page >= sub.start_page), None)
            if hit is None:
                continue
            it, pg = items[hit], doc[hit]
            entry: list = [level, _mark_name(seg.section, sub), hit + 1]
            if it.page == sub.start_page and sub.start_y > it.y0 and pg.rotation == 0:
                y = (sub.start_y - it.y0) / max(1e-6, it.y1 - it.y0) * pg.rect.height
                entry.append({"kind": pymupdf.LINK_GOTO, "to": pymupdf.Point(0, max(0.0, y - 4)),
                              "zoom": 0})
            toc.append(entry)
    return toc


def _outline_joined(job: _Job, items: list[pages.PageItem], doc: pymupdf.Document) -> list[list]:
    """The bookmarks of a "One file" file: one for each part in it, where it begins."""
    toc: list[list] = []
    for si, seg in enumerate(job.segments):
        hit = next((k for k, it in enumerate(items) if it.page == seg.p0 and not it.inserted
                    and it.y0 - 1e-4 <= seg.y0 < it.y1), None)
        if hit is None:                      # its first page is left out, or (a size limit) in the file before
            hit = next((k for k, it in enumerate(items) if it.seg == si), None)
        if hit is None:
            continue
        it, pg = items[hit], doc[hit]
        entry: list = [1, seg.label, hit + 1]
        if it.page == seg.p0 and seg.y0 > it.y0 + 1e-4 and pg.rotation == 0:
            y = (seg.y0 - it.y0) / max(1e-6, it.y1 - it.y0) * pg.rect.height
            entry.append({"kind": pymupdf.LINK_GOTO, "to": pymupdf.Point(0, max(0.0, y - 4)), "zoom": 0})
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
        self.futures = {p: self.ex.submit(self._work, p, *((rt, 0.0) if isinstance(rt, int) else rt))
                        for p, rt in sorted(todo.items())}

    def _work(self, p: int, rot: int, tilt: float = 0.0) -> list[textlayer.Word]:
        d = getattr(self._local, "doc", None)
        if d is None:
            d = self._local.doc = pymupdf.open(self._source)
            with self._lock:
                self._docs.append(d)
        t0 = time.perf_counter()
        try:
            out = textlayer.ocr_words(d[p - 1], rot, tilt=tilt)
        finally:
            if read_failed(d):                    # it saw white paper: no words, and nothing said
                raise cannot_read(self._source)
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
            except CannotRead:
                raise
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
                 total_pages: int, seen: os.stat_result, fp: str):
        self.seen, self.fp = seen, fp      # the book's size, time and fingerprint before it was opened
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
        self.of_job: dict[int, list[ExportedFile]] = {}     # which files a job made (its twin is copied from them)
        self.warnings: list[str] = []
        self.current = ""  # name of the file being written, for messages
        self.written: list[Path] = []      # never replaced by a later file of the same run
        self.ocr: _OcrPool | None = None
        self.asbook = asbook.AsBook(source)
        self.unlike: list[int] = []        # book pages that look different in their file
        self.ocr_failed = ""               # Windows OCR not there: said once, not tried again
        self.uncopyable: set[tuple] = set()    # (document, page, turn, cut) that cannot be copied; looked for only once a file failed
        self.lost_text: set = set()        # pages whose picture has no text behind it
        self.damaged: dict[str, set] = {}  # what became of the damaged pages (pages.PICTURE...) -> which
        self.index_paths: list[Path] = []
        self.book = ""                     # the book's display name, as used in the file names
        self.removed: list[Path] = []      # old files a Replace took away (not written again)
        self.kept: list[ExportedFile] = []  # the last export's files that stay in the folder, still listed
        self.left: list[dict] = []         # older files to take away (_left_behind): in the record only
        self.sources: dict[str, Any] = {}  # his rescan files (2.10), opened once, read only

    def listed(self) -> list[ExportedFile]:
        """What the record and the index say: this run's files, and the ones left from before."""
        if not self.kept:
            return self.files
        return sorted([*self.files, *self.kept],       # in the book's order, a chapter before its parts
                      key=lambda x: (x.source_ranges[0][0] if x.source_ranges else 0, x.kind == "subsection", x.name))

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
        """One file made in the folder, not yet under its name. When that fails and a damaged page is
        why, its stand-in is put into `items` and the file is made again."""
        before = set(self.temps)
        try:
            return self._save_once(items, folder, title, job)
        except _Cancelled:
            raise
        except Exception as e:
            if system_fault(e) or not self._stand_ins(items, title):
                raise                         # no page is to blame
            log.warning("a file is made again without its damaged pages", extra={"file": title}, exc_info=True)
        for t in self.temps - before:
            safewrite.remove_quietly(t)
        self.temps &= before
        return self._save_once(items, folder, title, job)

    def _stand_ins(self, items: list[pages.PageItem], title: str) -> bool:
        """Every page of the file that cannot be copied gets its stand-in. False: there is none.

        A page is called damaged only when it cannot be copied out of the PDF opened afresh either,
        and the whole PDF could be read from the disk just before and just after. A book whose drive
        is gone fails page by page too: its good old files would be replaced by pages saying "damaged"."""
        def key(it: pages.PageItem) -> tuple:
            return id(it.doc), it.doc_page if it.doc is not None else it.page, it.rotate, it.y0, it.y1

        ks = [k for k, it in enumerate(items) if it.image is None]
        bad = [k for k in ks if key(items[k]) in self.uncopyable]
        rest = [k for k in ks if k not in set(bad)]

        def able(doc: pymupdf.Document, some: list[int]) -> bool:
            self._check_cancel()
            self._tick(f"{title}: looking for a damaged page")
            return pages.can_copy(doc, [items[k] for k in some])

        self._read_whole()
        # by halves; all of them failed together already, unless some are known to be damaged
        look = [rest] if bad or len(rest) < 2 else [rest[:len(rest) // 2], rest[len(rest) // 2:]]
        new: list[int] = []
        while look:
            some = look.pop(0)
            if not some or able(self.src, some):
                continue
            if len(some) == 1:
                new += some
            else:
                look[0:0] = [some[:len(some) // 2], some[len(some) // 2:]]
        if new:
            with pymupdf.open(self.source) as fresh:      # (his rescans are in memory: no disk can fail them)
                for k in new[:10] + new[10:][-10:]:       # a book of nothing but damaged pages: 20 of them will do
                    # twice: out of a PDF just opened the library may copy a damaged page the first
                    # time, with most of it missing and nothing said
                    if able(fresh, [k]) and able(fresh, [k]):
                        return False          # it can be copied: something else went wrong for a while
            self._read_whole()
        for k in sorted(bad + new):
            self._check_cancel()
            it = items[k]
            self.uncopyable.add(key(it))
            items[k] = pages.stand_in(self.src, it, self.spec)
            self._note_damaged(items[k], items[k].damaged)
            if items[k].damaged == pages.PICTURE and not items[k].words:
                self.lost_text.add(it.source_name or it.page)
        return bool(bad or new)

    def _read_whole(self) -> None:
        """Raises when the book cannot be read from the disk to its end."""
        try:
            with open(self.source, "rb") as f:
                while f.read(1 << 24):
                    self._check_cancel()
        except OSError as e:
            raise CannotRead(f"{cannot_read(self.source)} ({_why(e)})") from e

    def _check_book(self) -> None:
        """Before a finished file goes under its name (over a good old one, in a Replace): could the
        book be read all the time, and is it still the same file? What was made from a book whose
        disk failed, or which another program cut short, has white pages where it had print."""
        if read_failed(self.src):
            raise cannot_read(self.source)
        for again in (True, True, False):
            try:
                now = self.source.stat()
                same = (now.st_size, now.st_mtime_ns) == (self.seen.st_size, self.seen.st_mtime_ns)
                if not same and (now.st_size != self.seen.st_size or fingerprint(self.source) != self.fp):
                    raise CannotRead(f"'{self.source.name}' was changed by another program while it was being exported")
                self.seen = now               # only its date changed
                return
            except CannotRead:
                raise
            except OSError as e:
                if not again:
                    raise CannotRead(f"{cannot_read(self.source)} ({_why(e)})") from e
                time.sleep(0.3)

    def _note_damaged(self, it: pages.PageItem, how: str) -> None:
        self.damaged.setdefault(how, set()).add(it.source_name or it.page)

    def _prepare(self, doc: pymupdf.Document, no: int, p: int, fx: pages.PageFixes, cleaner,
                 y0: float = 0.0, y1: float = 1.0, source_name: str = "") -> pages.PageItem:
        """pages.prepare; a damaged page that cannot be drawn, so not cleaned or straightened either,
        is copied as it is. no: the page in doc; p: the book page it stands for."""
        try:
            it = pages.prepare(doc, no, fx, self.spec, cleaner, self.cap > 0, y0, y1)
        except (pages.CleanerError, _Cancelled):
            raise
        except Exception as e:
            if system_fault(e) or pages.can_draw(doc, no):
                raise                         # not the page's fault
            log.warning("a damaged page is copied as it is", extra={"page": no}, exc_info=True)
            it = pages.PageItem(page=p, rotate=fx.rotate % 360, y0=y0, y1=y1, base_bytes=pages.PAGE_OVERHEAD,
                                source_name=source_name, damaged=pages.AS_IS)
            self._note_damaged(it, it.damaged)
        read_failed(doc)                          # asked now, while the library's words about it are there
        return it

    def _say_damaged(self) -> None:
        """The damaged pages, named in the result."""
        out = {how: set(which) for how, which in self.damaged.items()}
        out[pages.AS_IS] = out.get(pages.AS_IS, set()) - out.get(pages.PICTURE, set()) - out.get(pages.NOTICE, set())
        no_text = "" if not self.lost_text else " (text in a picture cannot be searched or copied)"
        for how, one, many in (
                (pages.PICTURE, "it could not be copied, so a picture of it is in its place" + no_text,
                 "they could not be copied, so pictures of them are in their place" + no_text),
                (pages.NOTICE, "it could not be copied or drawn, so a page saying so is in its place",
                 "they could not be copied or drawn, so pages saying so are in their place"),
                (pages.AS_IS, "it was copied as it is, not cleaned or straightened",
                 "they were copied as they are, not cleaned or straightened")):
            which = out.get(how)
            if not which:
                continue
            log.warning("damaged pages", extra={"what": how, "pages": [str(x) for x in which][:50]})
            nos, names = sorted(x for x in which if isinstance(x, int)), sorted(x for x in which if isinstance(x, str))
            more = "" if len(nos) <= 8 else f" and {len(nos) - 8} more"
            if nos:
                text = _pp(nos[:8]) + more
                self.warnings.append(f"{text[0].upper()}{text[1:]} {'is' if len(nos) == 1 else 'are'} damaged in the PDF: "
                                     f"{one if len(nos) == 1 else many}.")
            if names:
                more = "" if len(names) <= 8 else f"; and {len(names) - 8} more"
                self.warnings.append(f"Damaged in the pages you replaced or added: {'; '.join(names[:8])}{more}. "
                                     f"{(one if len(names) == 1 else many).capitalize()}.")

    def _save_once(self, items: list[pages.PageItem], folder: Path, title: str,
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
                self._look_at(items, tmp.read_bytes())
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
        self._look_at(items, got.data if got.data is not None else plain)
        return tmp, size, sha, marks

    def _look_at(self, items: list[pages.PageItem], data: bytes) -> None:
        """Do the pages of the finished file look as they do in the book (asbook.py)? A page that
        does not is said in the result; the file is written all the same."""
        copied = [(k, it.page, it.rotate) for k, it in enumerate(items)
                  if it.image is None and it.doc is None and not it.cut]
        try:
            self.unlike += self.asbook.differ(data, copied, self._check_cancel)
        except _Cancelled:
            raise
        except Exception:  # noqa: BLE001  a check only: the file is written
            log.exception("pages not compared with the book")

    def _shrink_step(self, title: str, k: int, n: int) -> None:
        self._check_cancel()
        if self.progress and k % 10 == 0:
            self.progress(min(0.99, self.done / self.total), f"{title}: checking page {k + 1} of {n}")

    def _foreign(self, src, p: int, si: int, drop: bool, dropped: list[int],
                 inserted: bool = False, turn: int = 0) -> pages.PageItem | None:
        """A page of his rescan file, standing for book page p (or following it)."""
        if drop:
            dropped.append(p)
            return None
        doc = self.sources[src.path]
        # his hand straightening of the page is of the picture that stands for it: the rescan
        # (an inserted page is a page of its own: the tilt of the page it follows is not its)
        tilt = 0.0 if inserted else float(self.plan.page_edits.tilt.get(p, 0.0) or 0.0)
        # his turn of the rescan in All pages is a turn of the page (review #1): the page's old
        # turns were taken off when he replaced it, so what is left there is his turn of the rescan
        it = self._prepare(doc, src.page, p, pages.PageFixes(rotate=(src.rotate + turn) % 360, tilt=tilt), None,
                           source_name=src.name)
        it.turned = (src.rotate + turn) % 360
        it.doc, it.doc_page, it.page, it.seg, it.inserted = doc, src.page, p, si, inserted
        it.source_name = src.name
        it.words = self._rescan_words(doc, src.page, it.turned, tilt)
        return it

    def _rescan_words(self, doc: pymupdf.Document, no: int, rotate: int, tilt: float) -> list[textlayer.Word] | None:
        """Searchable text for a page of his rescan file, as the book's own scanned
        pages get it (2.11, review #12: a rescanned page went out with no words).
        Read here, one page at a time: a book has a few rescanned pages at most."""
        if not self.o.searchable_text or self.ocr_failed:
            return None
        if not (tilt or textlayer.needs_text(doc, no)):
            return None
        self._check_cancel()
        try:
            return textlayer.ocr_words(doc[no - 1], rotate, tilt=tilt) or None
        except Exception as e:  # noqa: BLE001  the page is still right without its hidden text
            from ..ocr import OcrUnavailable
            if isinstance(e, OcrUnavailable):
                self.ocr_failed = str(e)
                self.warnings.append(f"Searchable text was not added: {e}")
            else:
                log.warning("ocr of a rescanned page failed", exc_info=True)
            return None

    def copy_job(self, job: _Job) -> bool:
        """ "Both": the file is the same as its twin's, written a moment ago, so its bytes are written
        again. False = one of them does not read back as it was written: nothing is copied then."""
        made = self.of_job.get(id(job.twin))
        if made is None:                     # not written in this run ("Only the missing files")
            return False
        self.current = job.stem + ".pdf"
        try:
            data = [f.path.read_bytes() for f in made]
        except OSError:
            log.warning("a part file could not be read back; made again", exc_info=True, extra={"file": job.stem})
            return False
        if any(hashlib.sha256(d).hexdigest() != f.sha256 for d, f in zip(data, made)):
            log.warning("a part file is not as it was written; made again", extra={"file": job.stem})
            return False
        self._check_cancel()
        if made:
            job.folder.mkdir(parents=True, exist_ok=True)
        for d, f in zip(data, made):
            self.current = (f"{job.stem} - Part {f.part}" if f.part else job.stem) + ".pdf"
            final = safewrite.atomic_write_bytes(job.folder / self.current, d, self.o.overwrite, self.protect())
            self.written.append(final)
            self.files.append(replace(f, path=final, name=final.relative_to(self.book_dir).as_posix(),
                                      same_as=self._same_as(job)))
            log.info("file copied", extra={"file": self.files[-1].name, "bytes": f.size_bytes})
        self.done += len(job.pages())
        self._tick(job.stem)
        return True

    def _same_as(self, job: _Job) -> str:
        return (job.twin.folder / job.twin.stem).relative_to(self.book_dir).as_posix() if job.twin is not None else ""

    def write_job(self, job: _Job) -> None:
        made = self.of_job.setdefault(id(job), [])
        self.current = job.stem + ".pdf"
        items: list[pages.PageItem] = []
        dropped: list[int] = []
        ed = self.plan.page_edits
        for p, y0, y1, si in job.pages():
            self._check_cancel()
            fx = self.fixes.get(p) or pages.PageFixes()
            if y0 <= 1e-4:                # a chapter's own missing first page goes before its page
                for extra in ed.before.get(p, ()):
                    items.append(self._foreign(extra, p, si, False, dropped, inserted=True))
            src = ed.replaced.get(p)
            if src is not None:
                # his rescan stands in for the page: its own turn, and the book page's
                # leave-out (his turns and the page checks' fixes were of the old picture)
                items.append(self._foreign(src, p, si, fx.drop, dropped, turn=int(fx.rotate or 0)))
            elif fx.drop:
                dropped.append(p)
            else:
                it = self._prepare(self.src, p, p, fx, self.cleaner, y0, y1)
                it.seg = si
                if self.ocr is not None:
                    it.words = self.ocr.words(p, self._check_cancel)
                items.append(it)
            if y1 >= 1 - 1e-4:            # a missing page goes after the page it follows, in that file
                for extra in ed.inserted.get(p, ()):
                    items.append(self._foreign(extra, p, si, False, dropped, inserted=True))
            self.done += 1
            self._tick(f"{job.stem}: page {p}")
        items = [it for it in items if it is not None]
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

        self._check_book()
        many = len(saved) > 1
        for n, (tmp, size, sha, group, marks) in enumerate(saved, start=1):
            stem = f"{job.stem} - Part {n}" if many else job.stem
            self.current = stem + ".pdf"
            final = safewrite.finalize(tmp, job.folder / self.current, self.o.overwrite, self.protect())
            self.temps.discard(tmp)
            self.written.append(final)
            src_pages = [it.page for it in group if not it.inserted] or [group[0].page]
            lo, hi = min(src_pages), max(src_pages)
            book_order = sorted(src_pages)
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
                rotated_pages=[it.page for it in group if (it.doc is None and self.fixes.get(it.page)
                                                           and self.fixes[it.page].rotate)
                               or (it.doc is not None and not it.inserted and getattr(it, "turned", 0))],
                cleaned_pages=[it.page for it in group if it.cleaned],
                dropped_pages=[p for p in dropped if lo <= p <= hi] if many else dropped,
                cut_pages=[[it.page, round(it.y0, 4), round(it.y1, 4)] for it in group if it.cut],
                bookmarks=marks,
                searchable_pages=[it.page for it in group if it.words],
                book_part=job.part,
                number=job.number,
                number_text=job.number_text,
                moved_pages=[p for p, q in zip(src_pages, book_order) if p != q],
                replaced_pages=[[it.page, it.source_name] for it in group if it.doc is not None and not it.inserted],
                inserted_pages=[[it.page, it.source_name] for it in group if it.inserted],
                straightened_pages=[[it.page, round(it.tilt, 2)] for it in group if it.tilt],
                recipe=job.recipe,
                part_kind=job.part_kind,
                of_chapter=(job.chapter.folder / job.chapter.stem).relative_to(self.book_dir).as_posix()
                if job.chapter is not None else "",
                same_as=self._same_as(job),
            )
            self.files.append(f)
            made.append(f)
            log.info("file written", extra={"file": f.name, "pages": f.page_count,
                                            "bytes": f.size_bytes, "kind": f.kind})

    def cleanup(self) -> None:
        if self.ocr is not None:
            self.ocr.close()
        for d in self.sources.values():
            try:
                d.close()
            except Exception:  # noqa: BLE001  read only: nothing to lose
                pass
        self.sources.clear()
        self.asbook.close()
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
        "files": [f.to_dict() for f in run.listed()],
        "index_files": [p.relative_to(run.book_dir).as_posix() for p in run.index_paths],
        "warnings": run.warnings,
    }
    if run.left:
        payload[LEFT] = run.left
    data = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    return safewrite.atomic_write_bytes(run.book_dir / MANIFEST_NAME, data, o.overwrite, run.protect())


def _write_index(run: _Run, book: str, o: ExportOptions) -> None:
    pdf, csv = index.build(book, run.source.name, run.plan.page_count, run.listed())
    stem = naming.safe_name(f"{book} - {INDEX_SUFFIX}")
    for data, ext in ((pdf, ".pdf"), (csv, ".csv")):
        run.current = stem + ext
        path = safewrite.atomic_write_bytes(run.book_dir / (stem + ext), data, o.overwrite, run.protect())
        run.written.append(path)
        run.index_paths.append(path)


def _pp(pages: Any) -> str:
    ps = sorted(pages)
    return f"page {ps[0]}" if len(ps) == 1 else f"pages {', '.join(map(str, ps))}"


def _parts_follow_moves(jobs: list[_Job], ed: PageEdits) -> set[tuple]:
    """A move inside one chapter that crosses a part line (2.10 review #5: the misplaced page
    often carries the next part's heading). Saved as part files, each part begins where its
    own first page lands in his order: pages before it go to the part before. The parts'
    files are made from the chapter's pages put in his order and cut at those places. A page two
    parts share stays where it is, cut or whole in both: a move that holds it is refused. A move
    that crosses the chapter, or puts a part's first page before the part above's, is left
    alone (the check refuses it, with the reason). Returns the moves it placed."""
    done: set[tuple] = set()
    groups: list[list[_Job]] = []
    for job in _each_part(jobs):
        sec = job.segments[0].section if job.kind == "subsection" and len(job.segments) == 1 else None
        if sec is not None and groups and groups[-1][0].segments[0].section is sec:
            groups[-1].append(job)
        elif sec is not None:
            groups.append([job])
    for group in groups:
        if len(group) < 2:
            continue
        group.sort(key=lambda j: (j.segments[0].p0, j.segments[0].y0))    # ("One file" puts a kind together)
        own = [j._book_pages() for j in group]
        where = {r[0]: k for k, rows in enumerate(own) for r in rows}
        # every move inside this chapter's parts: one that crosses a part line, or that puts a
        # page before the page its part begins on (that page then belongs to the part above)
        crossing = [o for o in ed.orders if all(p in where for p in o)]
        if not crossing:
            continue
        rows = [(p, a, b, k) for k, rr in enumerate(own) for (p, a, b, _s) in rr]
        shared = {p for p in where if sum(r[0] == p for r in rows) > 1}       # whole in both, it stands here twice
        whole = [i for i, (p, a, b, _k) in enumerate(rows) if a <= 1e-4 and b >= 1 - 1e-4 and p not in shared]
        moved = set().union(*crossing)
        if any(i not in whole for i, r in enumerate(rows) if r[0] in moved):
            continue                     # a cut or shared page in the move: refused by the check
        seq = ed.arrange([rows[i][0] for i in whole])
        by_page = {rows[i][0]: rows[i] for i in whole}
        for i, p in zip(whole, seq):
            rows[i] = by_page[p]
        starts = [0]
        for k, rr in enumerate(own[1:], start=1):       # (its own copy of a shared page, not the part above's)
            starts.append(next(i for i, r in enumerate(rows) if r[3] == k and r[:3] == rr[0][:3]))
        if any(b <= a for a, b in zip(starts, starts[1:])):
            continue                     # a part's first page went before the part above's
        for k, job in enumerate(group):
            end = starts[k + 1] if k + 1 < len(starts) else len(rows)
            job.rows = [(p, a, b, 0) for (p, a, b, _k) in rows[starts[k]:end]]
        done.update(tuple(o) for o in crossing)
    return done


NOTHING_WRITTEN = " Nothing was written."


def _place_page_edits(plan: BookPlan, jobs: list[_Job], o: ExportOptions) -> None:
    """Put his moves into the files, or refuse. A move acts inside one file: every file
    that holds any of its pages must hold all of them, as whole pages of one part (a
    chapter start or part line moved in between since makes it refused, with the reason)."""
    ed = plan.page_edits
    if o.whole_file:
        raise _Refused("Moved, replaced or inserted pages cannot be used when a chapter file is split; "
                       "make those fixes when splitting the book.")
    single = _each_part(jobs)                # each part of a "One file" file as if it had its own
    for job in single:
        job.edits = ed
    placed = _parts_follow_moves(jobs, ed)
    for job in single:
        rows = job._book_pages()
        for order in ed.orders:
            if tuple(order) in placed and job.rows is not None:
                continue                 # put in its parts' files by _parts_follow_moves
            held = [r for r in rows if r[0] in order]
            if not held:
                continue
            whole = [r for r in held if r[1] <= 1e-4 and r[2] >= 1 - 1e-4]
            if len(held) != len(order) or len(whole) != len(held) or len({r[3] for r in held}) > 1:
                raise _Refused(f"Your move of {_pp(order)} no longer fits: those pages are not all whole "
                               f"pages of one {'part' if job.kind == 'subsection' else 'chapter'} in "
                               f"'{job.title}' now. Undo the move, or put the start or part line back. "
                               "Nothing was written.")
        for p in ed.replaced:
            if any(r[0] == p and (r[1] > 1e-4 or r[2] < 1 - 1e-4) for r in rows):
                raise _Refused(f"Page {p} is replaced by your rescan, but a chapter or part line cuts it "
                               "part-way down. Take the rescan off, or move the line to the page's top. "
                               "Nothing was written.")


def page_edits_refused(plan: BookPlan, o: ExportOptions, book_dir: Path) -> str:
    """Why this export would refuse his moved or replaced pages as the plan stands now, "" when it
    would not: the screen asks after every change, so he hears it when it happens and not first at
    the export (26 Dec 2026). The export's own steps, nothing read or written."""
    if plan.page_edits.empty:
        return ""
    try:
        jobs = _all_jobs(plan, o, book_dir.name, book_dir)
    except (_Refused, naming.PathTooLong):
        return ""                            # for another reason, not about his pages
    try:
        _place_page_edits(plan, jobs, o)
    except _Refused as e:
        return str(e).removesuffix(NOTHING_WRITTEN)
    return ""


def _check_page_edits(plan: BookPlan, jobs: list[_Job], o: ExportOptions) -> dict[str, Any]:
    """His moved, replaced and inserted pages (2.10), checked before anything is written;
    returns his rescan files, opened read only."""
    ed = plan.page_edits
    if ed.empty:
        return {}
    _place_page_edits(plan, jobs, o)
    sources: dict[str, Any] = {}
    wanted = [(p, s) for p, s in ed.replaced.items()] + ed.added()
    try:
        for p, s in wanted:
            if s.path not in sources:
                if not Path(s.path).is_file():
                    raise _Refused(f"The rescan for page {p}, '{Path(s.path).name}', is not there any more "
                                   f"({Path(s.path).parent}). Nothing was written.")
                try:
                    sources[s.path] = open_source(s.path)
                except Exception as e:  # noqa: BLE001  any reason: say which file
                    raise _Refused(f"The rescan for page {p}, '{Path(s.path).name}', could not be read ({e}). "
                                   "Nothing was written.")
            if not 1 <= s.page <= sources[s.path].page_count:
                raise _Refused(f"The rescan for page {p} is page {s.page} of '{Path(s.path).name}', which has "
                               f"{sources[s.path].page_count} page(s). Nothing was written.")
    except _Refused:
        for d in sources.values():
            d.close()
        raise
    return sources


def _check_hand_cuts(src: pymupdf.Document, plan: BookPlan, fixes: dict[int, pages.PageFixes],
                     cleaner: pages.Cleaner | None = None, only: set[int] | None = None) -> None:
    """(only = the chapters looked at, by id: those of the parts he picked.) Every part line he drew must sit in a white gap of its page AS IT WILL BE EXPORTED
    (the turn in force applied), measured with no reach: the line must already be in a gap.
    A page turned after its line was drawn has its print somewhere else, and a cut there
    would put the top of a printed line in one file and its bottom in the next.
    A page the export cleans is measured on the cleaned picture (straightening moves its
    lines), as the parts editor measures it; its cut is then settled in that picture."""
    from ..subsections import cutline
    for s in plan.sections:
        if only is not None and id(s) not in only:
            continue
        if not s.included or s.kind != SectionKind.CHAPTER or not any(x.by_hand for x in s.subsections):
            continue
        for n, (p0, y0, _p1, _y1, sub) in enumerate(chapter_parts(s, only_hand=True)):
            if n == 0 or sub is None or not sub.by_hand or not 1e-6 < y0 < 1 - 1e-6:
                continue        # the chapter's own start, or a page break: nothing is cut
            fx = fixes.get(p0)
            if fx is not None and fx.drop:
                continue
            clean = pages.picture_step(fx.tilt if fx else 0.0, cleaner if (fx is not None and fx.clean) else None)
            try:
                gaps = cutline.page_gaps(src[p0 - 1], fx.rotate if fx else 0, clean=clean)
            except Exception:
                if pages.can_draw(src, p0):
                    raise
                continue        # a damaged page that cannot be drawn: no print to cut through
            y, _why = cutline.snap(gaps, y0, reach=0.0)
            if y is None:
                name = s.title or (f"Chapter {s.number}" if s.number else "a chapter")
                raise _Refused(f"The part line on page {p0} of “{name}” cuts through printed text on the "
                               "page as it will be exported (was the page turned after the line was drawn?). "
                               "Move it to a white gap in Review (F9). Nothing was written.")


def _old_manifest(book_dir: Path) -> dict:
    """The last export's split_manifest.json in book_dir; {} when there is none or it is damaged.
    Raises held.Busy when it is there and cannot be read just now (another program holds it, or it
    is only online): that is not "no record" (audit 2.16: Replace then lost its guards, and another
    PDF's files could be written over)."""
    from ..library import held               # (library imports this module)
    try:
        data = json.loads(held.read_text(book_dir / MANIFEST_NAME))
    except (FileNotFoundError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _dicts(x: Any) -> list[dict]:
    return [f for f in x if isinstance(f, dict)] if isinstance(x, list) else []


def _old_record(book_dir: Path) -> list[dict]:
    """The files the last export into book_dir listed (its split_manifest.json); [] when there
    is none or it is damaged (then nothing is ever removed). Among them, marked LEFT, the older
    ones a Replace could not take away. Raises held.Busy (_old_manifest)."""
    data = _old_manifest(book_dir)
    return _dicts(data.get("files")) + [{**f, LEFT: True} for f in _dicts(data.get(LEFT))]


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


def _of_unticked(plan: BookPlan, f: dict, whole: bool = False) -> bool:
    """Does this old file hold a chapter (or a part) he left out of this export? Yes when it has a
    page that only chapters left out hold, or when more of it lies in them than in the ticked ones: a
    part wholly on the page two chapters share belongs to one of them (review, 19 Dec 2026).
    whole: a chapter file split later, where only his lines cut."""
    cut: dict[int, list[tuple[float, float]]] = {}       # (several stretches of a page: "One file")
    for c in f.get("cut_pages") or []:
        try:
            cut.setdefault(int(c[0]), []).append((float(c[1]), float(c[2])))
        except (IndexError, TypeError, ValueError):
            pass
    pages = {p for r in _page_ranges(f) for p in r}

    def left(areas: list[tuple[int, float, int, float, bool]], a_page: bool = True) -> bool:
        """a_page: one page that only they hold is enough; False = most of the file must lie in them."""
        out = ticked = 0.0
        for p in pages:
            held = cut.get(p, [(0.0, 1.0)])
            here = [0.0, 0.0]
            for p0, ya, p1, yb, included in areas:
                if p0 <= p <= p1:
                    y0 = ya if p == p0 else 0.0
                    y1 = yb if p == p1 else 1.0
                    here[included] += sum(max(0.0, min(b, y1) - max(a, y0)) for a, b in held)
            if a_page and here[0] > 1e-3 and not any(inc and p0 <= p <= p1 for p0, _a, p1, _b, inc in areas):
                return True
            out, ticked = out + here[0], ticked + here[1]
        return out > 1e-3 and (out >= ticked if a_page else out > ticked + 1e-3)

    if left([(s.start_page, s.start_y, s.end_page, s.end_y, bool(s.included)) for s in plan.sections]):
        return True
    if f.get("kind") != "subsection":        # a chapter's own file holds its left-out parts too
        return False
    # the same for a part he left out: its file from an earlier export stays (24 Dec 2026), when MOST
    # of that file lies in parts left out (one page was enough: "MCQs", pages 6-7, stayed beside its
    # new name "Quiz", page 6, once page 7 was left out). A chapter in one piece counts whole
    areas, any_out = [], False
    for s in plan.sections:
        parts = part_rows(s, True if whole else None, plan.page_edits)
        any_out = any_out or any(part_left_out(s, sub) for sub, _rows in parts)
        areas += [(p, ya, p, yb, bool(s.included and not part_left_out(s, sub))) for sub, rows in parts
                  for p, ya, yb in rows] or [(s.start_page, s.start_y, s.end_page, s.end_y, bool(s.included))]
    return any_out and left(areas, a_page=False)


def _recorded_path(base: Path, f: dict) -> Path | None:
    """Where a file the old record lists is: inside the book folder, or None (never outside it)."""
    name = f.get("name")
    if f.get("kind") not in _OWN_KINDS or not isinstance(name, str) or not name.strip():
        return None
    rel = Path(name)
    if rel.is_absolute() or rel.drive or ".." in rel.parts:
        return None
    path = (base / rel).resolve()
    return path if base in path.parents else None


def _as_it_wrote(path: Path, f: dict, check_hash: bool = True) -> bool:
    """Still there, and still the file that export wrote (he has not changed it since)?"""
    return path.is_file() and path.stat().st_size == f.get("size_bytes") \
        and (not check_hash or _sha256(path) == f.get("sha256"))


def _stem_key(path: Path, piece: bool = False) -> str:
    """A file's place without its ending, as Windows compares names; a piece the size limit cut
    ("X - Part 2") has the place of the whole ("X")."""
    stem = str(path.with_suffix(""))
    return os.path.normcase(re.sub(r" - Part \d+$", "", stem) if piece else stem)


def _written_over(jobs: list[_Job], book_dir: Path, old: list[dict]) -> list[tuple[Path, dict]]:
    """The files of the last export's record that these jobs write over, each with its entry."""
    base = book_dir.resolve()
    mine = {_stem_key((Path(j.folder) / f"{j.stem}.pdf").resolve()) for j in jobs}
    out = []
    for f in old:
        path = _recorded_path(base, f)
        if path is not None and _stem_key(path, bool(f.get("part"))) in mine:
            out.append((path, f))
    return out


def changed_by_him(jobs: list[_Job], book_dir: Path) -> list[Path]:
    """The files a Replace would write over that he changed since they were exported (his notes in
    a chapter). Told by size at once; the whole file is read only when it was saved again since
    the record was written."""
    out = []
    try:
        recorded = (book_dir / MANIFEST_NAME).stat().st_mtime
    except OSError:
        return []
    for path, f in _written_over(jobs, book_dir, _old_record(book_dir)):
        try:
            if path.is_file() and not _as_it_wrote(path, f, check_hash=path.stat().st_mtime > recorded):
                out.append(path)
        except OSError:                 # held by another program: the export itself says so
            continue
    return out


def _mark_being_replaced(jobs: list[_Job], book_dir: Path, old: list[dict]) -> bytes | None:
    """Before a Replace writes its first file, the folder's record says that the files it is about
    to write over are of no known plan. If the export then stops where nothing more can be written
    (the disk is full, the power goes), "Only the missing files" cannot take a new file for an
    old one and leave pages in no file (review of 2.14.2). Returns the record as it was."""
    over = {id(f) for _, f in _written_over(jobs, book_dir, old)}
    if not over:
        return None
    path = book_dir / MANIFEST_NAME
    was = path.read_bytes()
    data = _old_manifest(book_dir)
    now = [{k: v for k, v in f.items() if k != "recipe"} if id(f) in over else f for f in old]
    data["files"] = [f for f in now if not f.get(LEFT)]
    if data.get(LEFT):
        data[LEFT] = [{k: v for k, v in f.items() if k != LEFT} for f in now if f.get(LEFT)]
    safewrite.atomic_write_bytes(path, json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8"), True)
    return was


def _record_stopped(run: _Run, status: ExportStatus, fp: str, o: ExportOptions, old: list[dict],
                    was: bytes | None) -> Path | None:
    """The export stopped half-way: the record says which files are new and which are the last
    export's. Never raises: the reason it stopped is what he must read."""
    if o.picked:                     # (picked parts have no record)
        return None
    try:
        if run.files:                # a first export too: "Only the missing files" can then go on from it
            run.kept = _still_there(run, old, [])            # nothing was taken away
            run.left = _left_behind(run, old, [])
            return _write_manifest(run, status, fp, o)
        if was is not None:                                  # nothing written: as it was
            safewrite.atomic_write_bytes(run.book_dir / MANIFEST_NAME, was, True)
    except Exception:  # noqa: BLE001
        log.exception("record not written after the export stopped", extra={"book": run.source.name})
    return None


def missing_jobs(jobs: list[_Job], book_dir: Path, plan: BookPlan, o: ExportOptions,
                 check_hash: bool = True) -> tuple[list[_Job], str]:
    """(the files of this export that are not in the folder, why they cannot be written alone or "").

    Missing: he deleted them, or they were never written. A chapter the size limit cut into
    "- Part 1", "- Part 2" is there when all of its recorded files are. They can be written alone
    only when every file that stays was made from the plan as it is now, no file of an earlier plan
    would stay beside them (a chapter renamed since would be there twice), and no piece that would
    be written over was changed by him since (review, 19 Dec 2026)."""
    base, old = book_dir.resolve(), _old_record(book_dir)
    pieces: dict[str, list[tuple[Path, dict]]] = {}
    recorded: dict[str, dict] = {}
    for f in old:
        path = _recorded_path(base, f)
        if path is None:
            continue
        recorded[os.path.normcase(str(path))] = f
        if f.get("part"):
            stem = re.sub(r" - Part \d+$", "", str(path.with_suffix("")))
            pieces.setdefault(os.path.normcase(stem), []).append((path, f))
    out, why = [], ""
    for j in jobs:
        at = (Path(j.folder) / f"{j.stem}.pdf").resolve()
        cut = pieces.get(os.path.normcase(str(at.with_suffix(""))), [])
        if at.is_file():
            made_from = [recorded.get(os.path.normcase(str(at)), {}).get("recipe")]
        elif cut and all(p.is_file() for p, _ in cut):
            made_from = [f.get("recipe") for _, f in cut]
        else:
            out.append(j)
            if any(p.is_file() and not _as_it_wrote(p, f, check_hash) for p, f in cut):
                why = why or f"you changed a piece of '{j.stem}' that would be written over"
            continue
        if any(r != j.recipe for r in made_from):
            why = why or f"'{at.name}' there was made before your latest changes, or by an older Split+"
    if out and not why:
        mine = {os.path.normcase(str((Path(j.folder) / f"{j.stem}.pdf").resolve())) for j in jobs}
        mine |= {os.path.normcase(str(p)) for m in list(mine) for p, _ in pieces.get(m[:-len(".pdf")], [])}
        parts = o.subsection_files or any(j.kind == "subsection" for j in jobs)
        for changed in (False, True):
            for p in old_files_to_remove(book_dir, old, mine, parts, o.whole_file, False, plan, changed):
                why = why or f"'{p.name}' there is not a file of this book as it is now"
    return out, why


def old_files_to_remove(book_dir: Path, old: list[dict], keep: set[str], parts: bool, whole: bool,
                        check_hash: bool = True, plan: BookPlan | None = None, changed: bool = False) -> list[Path]:
    """The files the PREVIOUS export listed that a Replace export takes away because it does not
    write them again (a chapter renamed, joined or split; a part line moved or removed; a size
    limit changed), so the folder holds this export only (audit 2.9 F2). Only a file that:
    the old record lists, of a kind an export writes, inside the book folder, not in keep
    (normcased paths: what this export writes, the source), still the size (and, with
    check_hash, the sha256) that export wrote: never the source, never anything else, never a
    file he changed since. Part files only when parts were asked for: "Export chapters" keeps
    the parts an earlier export made (audit 2.9 F1). The files of chapters he left unticked
    stay (`plan`; 19 Dec 2026, his pick): exporting one chapter again must not take the others
    away. `changed`: the ones he changed since instead, which stay but are out of date."""
    out: list[Path] = []
    base = book_dir.resolve()
    for f in old:
        path = _recorded_path(base, f)
        if path is None:
            continue
        if f["kind"] == "subsection" and (not parts or (len(Path(f["name"]).parts) < 2 and not whole)):
            continue
        if plan is not None and _of_unticked(plan, f, whole):
            continue
        if os.path.normcase(str(path)) in keep or not path.is_file() or _as_it_wrote(path, f, check_hash) == changed:
            continue        # changed since that export (his own notes on it?): not Split+'s any more
        out.append(path)
    return out


def _page_ranges(f: dict) -> list[range]:
    try:
        return [range(int(a), int(b) + 1) for a, b in f.get("source_pages") or []]
    except (TypeError, ValueError):
        return []


def _still_there(run: _Run, old: list[dict], gone: list[Path]) -> list[ExportedFile]:
    """The old export's files that stay beside the new ones: not written again, not going, not
    out of date. They stay in the record, so the folder is still known for what it holds; one he
    changed himself too, with the old size and hash, so no later Replace takes it for Split+'s own
    (review, 19 Dec 2026: a chapter he had marked up dropped out of the index)."""
    base = run.book_dir.resolve()
    skip = {os.path.normcase(str(p.resolve())) for p in (*run.written, *gone)}
    out: list[ExportedFile] = []
    for f in old:
        path = _recorded_path(base, f)
        if path is None or f.get(LEFT) or os.path.normcase(str(path)) in skip:
            continue
        try:
            if path.is_file():
                out.append(ExportedFile.from_dict(f, base))
        except (OSError, KeyError, TypeError, ValueError):
            log.warning("old file not listed again", extra={"file": path.name})
    return out


def _left_behind(run: _Run, old: list[dict], gone: list[Path]) -> list[dict]:
    """The record's list of older files that do not belong here any more: the ones this Replace is
    about to take away, and the ones an earlier Replace could not. One that is open in a PDF reader
    stays; it was forgotten for good (audit 2.16), now the next Replace takes it away."""
    base = run.book_dir.resolve()
    new = {os.path.normcase(str(p.resolve())) for p in run.written}
    going = {os.path.normcase(str(p)) for p in gone}
    out: list[dict] = []
    for f in old:
        path = _recorded_path(base, f)
        key = os.path.normcase(str(path))
        if path is not None and key not in new and (key in going or (f.get(LEFT) and path.is_file())):
            out.append({k: v for k, v in f.items() if k != LEFT})
    return out


def _going(run: _Run, old: list[dict], whole: bool, parts: bool, changed: bool = False) -> list[Path]:
    """The old export's files this Replace will take away (changed: those it would, had he not
    changed them since); none when that cannot be told."""
    try:
        keep = {os.path.normcase(str(p.resolve())) for p in (*run.written, run.source)}
        return old_files_to_remove(run.book_dir, old, keep, parts, whole, plan=run.plan, changed=changed)
    except Exception:  # noqa: BLE001  the files themselves are written
        log.exception("old files not checked")
        return []


def _prune_old_files(run: _Run, gone: list[Path]) -> list[Path]:
    """Replace: after the new files and record are in place, the old export's files this one did
    not write again go (_going). A folder left empty goes too. Never fails the export: a file
    that cannot be removed is left where it is, said, and still in the record (_left_behind)."""
    removed: list[Path] = []
    stay: list[Path] = []
    try:
        base = run.book_dir.resolve()
        for path in gone:
            try:
                os.remove(path)
            except OSError:
                log.warning("old file not removed", exc_info=True, extra={"file": path.name})
                if path.exists():
                    stay.append(path)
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
    if stay:
        one = len(stay) == 1
        run.warnings.append(f"'{stay[0].name}'" + ("" if one else f" and {len(stay) - 1} more")
                            + f" from the last export could not be taken away: {'is it' if one else 'are they'} "
                            f"open in another program? Close {'it' if one else 'them'}; the next Replace takes "
                            f"{'it' if one else 'them'} away.")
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
    from ..library.held import Busy          # (library imports this module)
    t0 = time.perf_counter()
    o = options or ExportOptions()
    source, out_dir = Path(source_pdf), Path(out_dir)
    src: pymupdf.Document | None = None
    run: _Run | None = None
    left_out = 0

    def finish(status: ExportStatus, message: str, manifest: Path | None = None) -> ExportResult:
        return ExportResult(status, message, run.book_dir if run else None, run.files if run else [],
                            manifest, run.warnings if run else [], round(time.perf_counter() - t0, 3),
                            list(run.index_paths) if run else [], list(run.removed) if run else [],
                            len(run.kept) if run else 0, left_out)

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
            seen = source.stat()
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
            jobs = _all_jobs(plan, o, book, book_dir)
            if not jobs:
                raise _Refused("Nothing to export: no sections are ticked for export.")
            _set_recipes(plan, jobs)
            sources = _check_page_edits(plan, jobs, o)
            left_out = 0 if o.picked else sum(1 for j in _each_part(jobs) if j.left_out)
            jobs = [j for j in jobs if not j.left_out and not j.unsaved]
            if MidPage(o.mid_page) == MidPage.CROP and (o.whole_file or o.subsection_files or o.drawn_parts or o.picked):
                _check_hand_cuts(src, plan, fixes, cleaner, {id(s) for j in jobs if j.kind == "subsection" for s in j.sections} if o.picked else None)
            if o.overwrite and other_book_in(book_dir, fp):
                raise _Refused(f"{book_dir} holds the files of another PDF. Nothing was written: "
                               "export with Keep both, or choose another folder.")
            if o.only_missing:
                if not o.overwrite:          # the record and index of the folder must be written again
                    raise _Refused("Only the missing files can be written into the folder of the last export only.")
                jobs, why = missing_jobs(jobs, book_dir, plan, o)
                if not jobs:
                    raise _Refused("No file is missing: every file of this export is in its folder.")
                if why:
                    raise _Refused(f"The missing files cannot be written alone: {why}. Nothing was written: "
                                   "use Replace or Keep both.")
            old_files = _old_record(book_dir) if o.overwrite else []
            if o.overwrite:
                # a file it would write over that another program holds open: refused before
                # anything is written, never a folder half new and half old (audit 2.9 F9)
                targets = [Path(j.folder) / f"{j.stem}.pdf" for j in jobs]
                stems = {os.path.normcase(str((Path(j.folder) / j.stem).resolve())) for j in jobs}
                for f in old_files:             # ... and the pieces a size limit cut it into
                    at = _recorded_path(book_dir.resolve(), f) if f.get("part") else None
                    if at and os.path.normcase(re.sub(r" - Part \d+$", "", str(at.with_suffix("")))) in stems:
                        targets.append(at)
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
        except Busy:
            raise _Refused(f"{RECORD_BUSY} Nothing was written.")

        run = _Run(src, source, book_dir, plan, o, fixes, cleaner, progress, cancel, total_pages, seen, fp)
        run.book = book
        run.sources = sources
        was: bytes | None = None            # the folder's record before a Replace began
        log.info("export started", extra={"book": source.name, "files": len(jobs),
                                          "pages": len(exported), "preset": Preset(o.preset).value})
        try:
            if o.searchable_text:
                # a page he straightened by hand goes out as a picture: it is read again, straightened,
                # even when it had a text layer (else it would lose its hidden text)
                todo = {p: ((fixes[p].rotate, fixes[p].tilt) if p in fixes else (0, 0.0)) for p in exported
                        if not (p in fixes and fixes[p].drop)
                        and ((p in fixes and fixes[p].tilt) or textlayer.needs_text(src, p))}
                if todo:
                    run.ocr = _OcrPool(source, todo)
            book_dir.mkdir(parents=True, exist_ok=True)
            base = book_dir.resolve()             # what a crashed export left half-written
            try:
                recorded = [_recorded_path(base, f) for f in _old_record(book_dir)]
            except Busy:
                recorded = []                     # only where to look for them
            left = sum(safewrite.sweep(d) for d in {base, *(Path(j.folder).resolve() for j in jobs),
                                                    *(at.parent for at in recorded if at is not None)})
            if left:
                log.info("unfinished files of a stopped export removed", extra={"count": left})
            if old_files and not o.only_missing:
                run.current = MANIFEST_NAME
                was = _mark_being_replaced(jobs, book_dir, old_files)
            for job in jobs:
                try:
                    if job.twin is None or not run.copy_job(job):
                        run.write_job(job)
                except (_Cancelled, CannotRead):
                    raise
                except Exception as e:
                    if read_failed(src):          # whatever went wrong, that is why
                        raise cannot_read(source) from e
                    raise
            if run.ocr is not None:
                if run.ocr.failed and not run.ocr_failed:     # a rescanned page may have said it already
                    run.warnings.append(f"Searchable text was not added: {run.ocr.failed}")
                log.info("searchable text", extra={"pages": len(run.ocr.futures),
                                                   "ocr_seconds": round(run.ocr.seconds, 1)})
            tops = {g.p0 for j in jobs if j.kind == "subsection" for g in j.segments if g.y0 <= 1e-6}
            if (o.subsection_files or o.picked) and MidPage(o.mid_page) == MidPage.CROP and not o.whole_file:
                for s in plan.sections:
                    parts = chapter_parts(s, rescans=plan.page_edits.replaced)
                    begins = [x[4] for x in parts if not part_left_out(s, x[4])] if len(parts) > 1 else []
                    for x in rescanned_guesses(s, plan.page_edits.replaced) if s.included else ():
                        if not any(x is sub for sub in begins) or (o.picked and x.start_page not in tops):
                            continue         # the page went to the part after it, or its part is left out
                        run.warnings.append(f"“{x.label}” begins at the top of page {x.start_page}: "
                                            "that page is your rescan, which is saved whole.")
            if run.unlike:
                ps = sorted(set(run.unlike))
                log.warning("pages look different from the book", extra={"pages": ps[:50], "count": len(ps)})
                run.warnings.append(f"Some pages do not look quite as they do in the book ({_pp(ps[:8])}"
                                    f"{' ...' if len(ps) > 8 else ''}): check their colours, buttons and notes.")
            run._say_damaged()
            gone: list[Path] = []
            if old_files:
                stale: list[Path] = []
                if not o.only_missing:
                    parts = o.subsection_files or any(j.kind == "subsection" for j in jobs)
                    gone = _going(run, old_files, o.whole_file, parts)
                    stale = _going(run, old_files, o.whole_file, parts, changed=True)
                run.kept = _still_there(run, old_files, gone + stale)
                run.left = _left_behind(run, old_files, gone)
            if o.index_file and run.files and not o.whole_file and not o.picked:
                _write_index(run, book, o)
            run.current = MANIFEST_NAME
            manifest = None if o.picked else _write_manifest(run, ExportStatus.DONE, fp, o)
            if gone:
                _prune_old_files(run, gone)
        except _Cancelled:
            run.cleanup()
            manifest = _record_stopped(run, ExportStatus.CANCELLED, fp, o, old_files, was)
            log.info("export cancelled", extra={"book": source.name, "files_kept": len(run.files)})
            return finish(ExportStatus.CANCELLED,
                          f"Export cancelled. {len(run.files)} finished file(s) kept; "
                          "the file in progress was removed.", manifest)
        except CannotRead as e:
            run.cleanup()
            log.error("export stopped: the book cannot be read", exc_info=True,
                      extra={"book": source.name, "file": run.current})
            _record_stopped(run, ExportStatus.FAILED, fp, o, old_files, was)
            return finish(ExportStatus.FAILED,
                          f"The export stopped: {e}. {len(run.files)} finished file(s) "
                          "kept; nothing half-written was left behind.")
        except OSError as e:
            run.cleanup()
            log.error("export failed writing a file", exc_info=True,
                      extra={"book": source.name, "file": run.current})
            _record_stopped(run, ExportStatus.FAILED, fp, o, old_files, was)
            return finish(ExportStatus.FAILED,
                          f"Could not write '{run.current}': {_why(e)}. {len(run.files)} finished file(s) "
                          "kept; nothing half-written was left behind.")
        except pages.CleanerError as e:
            run.cleanup()
            log.error("cleaner returned a bad image", extra={"book": source.name, "file": run.current})
            _record_stopped(run, ExportStatus.FAILED, fp, o, old_files, was)
            return finish(ExportStatus.FAILED, f"Could not write '{run.current}': {e}.")
        except Exception as e:
            run.cleanup()
            log.exception("export failed", extra={"book": source.name, "file": run.current})
            _record_stopped(run, ExportStatus.FAILED, fp, o, old_files, was)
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
        if left_out:
            msg += f" {left_out} part{'' if left_out == 1 else 's'} left out."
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
