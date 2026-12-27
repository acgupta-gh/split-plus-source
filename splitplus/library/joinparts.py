"""Join a book scanned in parts (``..._P1.pdf``, ``..._P2.pdf``) into one PDF.

The rest of the app then treats the joined file as one book. His part files are
only ever READ: the joined book is written under a temporary name in the
destination folder and renamed into place, so a half file never appears under
a real name.

The joined file must be byte-identical for the same inputs, because the app
uses its fingerprint (size + sha256 of the first 4 MB) as the book's identity
for remembered corrections. So the metadata is fixed (no dates), the trailer
gets no random /ID (``no_new_id=True``) and the save options are fixed.
``tests/test_joinparts.py`` joins twice and compares the bytes.

Seams: a page is sometimes scanned at the end of one part AND at the start of
the next. ``check_seams`` reports only strong repeats (same text layer, or the
same picture to within a strict tolerance) so the screen can offer to leave
one out.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

import pymupdf

from splitplus import appinfo
from splitplus.export import safewrite
from splitplus.fingerprint import FINGERPRINT_BYTES
from splitplus.log import get_logger
from splitplus.pagecopy import CannotRead, copy_pages

log = get_logger(__name__)

FOLDER = "joined"

Progress = Callable[[float, str], None] | None
Cancel = Callable[[], bool] | None


class JoinError(Exception):
    """A join refused or stopped; the message is plain English for him."""


# ---------------------------------------------------------------- names

# "<base><sep><P|Part|Vol|Volume>[.][sep]<n>" at the END of the stem. A
# separator (space, _ or -) is required before the keyword, so "TOP2" or
# "PQR_SP2" are not parts. A bare trailing "_2" never matches: in his
# library those are different books or editions, not parts.
_PART_RE = re.compile(
    r"(?:(?P<base>.*)[ _\-])?(?:volume|vol|part|p)\.?[ _\-]?(?P<n>\d{1,3})",
    re.IGNORECASE,
)


def _stem(path) -> str:
    return Path(str(path)).stem


def part_number(path) -> tuple[str, int] | None:
    """(base stem, part number) when the stem ends with a part suffix."""
    m = _PART_RE.fullmatch(_stem(path))
    if not m:
        return None
    base = (m.group("base") or "").rstrip(" _-")
    return base, int(m.group("n"))


def _natural_key(name: str) -> list:
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.casefold())
            for t in re.split(r"(\d+)", name) if t != ""]


def _folder_key(path) -> str:
    return os.path.normcase(os.path.dirname(os.path.abspath(str(path))))


def suggest_groups(paths) -> list[list[str]]:
    """Groups of 2+ parts of one book: same folder, same base, distinct part
    numbers, ordered by part number. A group with two files claiming the same
    part number is ambiguous and is not suggested."""
    buckets: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for p in paths:
        pn = part_number(p)
        if pn is None:
            continue
        base, n = pn
        buckets.setdefault((_folder_key(p), base.casefold()), []).append((n, str(p)))
    groups = []
    for key in sorted(buckets):
        items = buckets[key]
        nums = [n for n, _ in items]
        if len(items) < 2 or len(set(nums)) != len(nums):
            continue
        items.sort(key=lambda t: (t[0], _natural_key(Path(t[1]).name)))
        groups.append([p for _, p in items])
    return groups


def order_parts(paths) -> list[str]:
    """By part number when every path has one, else natural filename order."""
    paths = [str(p) for p in paths]
    nums = [part_number(p) for p in paths]
    if paths and all(n is not None for n in nums):
        return [p for _, p in sorted(zip(nums, paths),
                                     key=lambda t: (t[0][1], _natural_key(Path(t[1]).name)))]
    return sorted(paths, key=lambda p: _natural_key(Path(p).name))


def joined_name(paths) -> str:
    paths = [str(p) for p in paths]
    if not paths:
        return "Joined book"
    nums = [part_number(p) for p in paths]
    if all(n is not None for n in nums):
        bases = {n[0].casefold() for n in nums}
        if len(bases) == 1 and nums[0][0]:
            return nums[0][0]
    stems = [_stem(p) for p in paths]
    prefix = os.path.commonprefix(stems).rstrip(" _-")
    if len(prefix) >= 4:
        return prefix
    return f"{stems[0]} (joined)"


# ---------------------------------------------------------------- opening

def _name(path) -> str:
    return Path(str(path)).name


def _open_part(path) -> pymupdf.Document:
    """Open one part read-only, or refuse in plain English."""
    p = Path(str(path))
    if not p.is_file():
        raise JoinError(f"'{p.name}' was not found.")
    try:
        doc = pymupdf.open(str(p))
    except Exception as e:  # noqa: BLE001 - any open failure means "not a PDF"
        raise JoinError(f"'{p.name}' is not a PDF or is damaged.") from e
    if not doc.is_pdf:
        doc.close()
        raise JoinError(f"'{p.name}' is not a PDF.")
    if doc.needs_pass:
        doc.close()
        raise JoinError(f"'{p.name}' is password-protected.")
    if doc.page_count == 0:
        doc.close()
        raise JoinError(f"'{p.name}' has no pages.")
    return doc


def _same_file(a, b) -> bool:
    try:
        if os.path.exists(a) and os.path.exists(b):
            return os.path.samefile(a, b)
    except OSError:
        pass
    return os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b)))


# ---------------------------------------------------------------- seams

TEXT_MIN_CHARS = 60      # a text layer this long is trusted as the page's identity
THUMB_WIDTH = 120        # px, grayscale render for the picture comparison
ASPECT_TOL = 0.03        # both pages' height/width within 3%
# Picture thresholds, on 0-255 grey levels at 120 px wide, measured on the
# pages of tests/test_joinparts.py (whole page / worst 12x12 block):
#   same raster                         0.00 / 0.00   -> repeat
#   same raster re-saved as JPEG q70    0.44 / 1.94   -> repeat
#   same layout, ONE line different     0.16 / 8.06   -> not (block catches it)
#   same layout, other body text        2.15 / 10.04  -> not
# So the page mean must stay under 1.0 AND every block under 4.0: about 2x
# from the JPEG case on one side and from the one-line change on the other.
# A page physically scanned twice (shifted, other exposure) will usually not
# match: only strong repeats are reported, by design.
MAD_MAX = 1.0            # mean absolute difference over the page
BLOCK_MAD_MAX = 4.0      # mean absolute difference in the worst 12x12 block
BLOCK = 12
INK_LEVEL = 230          # a pixel darker than this counts as ink
INK_MIN = 0.01           # a page with < 1% ink is blank-ish: never a repeat


@dataclass
class SeamRepeat:
    part: int          # 0-based index of the LATER part
    prev_page: int     # 1-based page in the previous part
    page: int          # 1-based page in this part
    how: str           # "same text" or "same picture"

    def text(self, names: list[str]) -> str:
        # names (the parts' file names) is accepted so the screen can pass what
        # it shows; the sentence uses "Part N" because the names are long and
        # usually differ only in the suffix.
        return (f"Part {self.part + 1}, page {self.page} is the same as "
                f"Part {self.part}, page {self.prev_page} (scanned twice)")


def _norm_text(page: pymupdf.Page) -> str:
    return " ".join(page.get_text("text").split()).casefold()


def _thumb(page: pymupdf.Page):
    """Grayscale render ~120 px wide as a numpy array, or None for an empty page."""
    import numpy as np
    w = page.rect.width or 1.0
    zoom = THUMB_WIDTH / w
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY,
                          alpha=False)
    a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)
    return a[:, :pix.width].astype(np.int16)


def _aspect(page: pymupdf.Page) -> float:
    r = page.rect
    return (r.height / r.width) if r.width else 0.0


def _pictures_match(a_page, b_page, cache: dict, ka, kb) -> bool:
    import numpy as np
    ra, rb = _aspect(a_page), _aspect(b_page)
    if not ra or not rb or abs(ra - rb) / max(ra, rb) > ASPECT_TOL:
        return False
    if ka not in cache:
        cache[ka] = _thumb(a_page)
    if kb not in cache:
        cache[kb] = _thumb(b_page)
    a, b = cache[ka], cache[kb]
    h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
    if h < BLOCK or w < BLOCK:
        return False
    a, b = a[:h, :w], b[:h, :w]
    # Blank pages (or blank sides) are alike without being the same page.
    if min(float((a < INK_LEVEL).mean()), float((b < INK_LEVEL).mean())) < INK_MIN:
        return False
    d = np.abs(a - b)
    if float(d.mean()) > MAD_MAX:
        return False
    hb, wb = h // BLOCK * BLOCK, w // BLOCK * BLOCK
    blocks = d[:hb, :wb].reshape(hb // BLOCK, BLOCK, wb // BLOCK, BLOCK).mean(axis=(1, 3))
    return float(blocks.max()) <= BLOCK_MAD_MAX


def _compare(prev_doc, i_prev, cur_doc, i_cur, k, cache) -> str | None:
    a, b = prev_doc[i_prev], cur_doc[i_cur]
    ta, tb = _norm_text(a), _norm_text(b)
    na, nb = len(ta.replace(" ", "")), len(tb.replace(" ", ""))
    if na >= TEXT_MIN_CHARS and nb >= TEXT_MIN_CHARS:
        # Both pages carry real text: the text decides. Different text on two
        # similar-looking pages is never called a repeat.
        return "same text" if ta == tb else None
    if _pictures_match(a, b, cache, (k - 1, i_prev), (k, i_cur)):
        return "same picture"
    return None


def check_seams(paths, cancel: Cancel = None) -> list[SeamRepeat]:
    """At each boundary compare the last 2 pages of the previous part with the
    first 2 pages of the next; report at most one strong repeat per boundary."""
    paths = [str(p) for p in paths]
    out: list[SeamRepeat] = []
    docs: list[pymupdf.Document] = []
    try:
        for p in paths:
            docs.append(_open_part(p))
        for k in range(1, len(docs)):
            prev, cur = docs[k - 1], docs[k]
            last = prev.page_count - 1
            # Most likely first: last page repeated as the next part's page 1.
            pairs = [(last, 0), (last - 1, 0), (last, 1), (last - 1, 1)]
            cache: dict = {}
            for ip, ic in pairs:
                if ip < 0 or ic >= cur.page_count:
                    continue
                if cancel is not None and cancel():
                    raise JoinError("Stopped")
                how = _compare(prev, ip, cur, ic, k, cache)
                if how:
                    out.append(SeamRepeat(part=k, prev_page=ip + 1, page=ic + 1, how=how))
                    break
    finally:
        for d in docs:
            d.close()
    return out


# ---------------------------------------------------------------- the joined book

@dataclass
class JoinedBook:
    path: Path
    parts: list[str]
    page_counts: list[int]
    dropped: list[tuple[int, int]] = field(default_factory=list)

    def _kept(self) -> list[tuple[int, int]]:
        drop = set(self.dropped)
        return [(i + 1, p) for i, n in enumerate(self.page_counts)
                for p in range(1, n + 1) if (i, p) not in drop]

    @property
    def total_pages(self) -> int:
        drop = {(i, p) for i, p in self.dropped
                if 0 <= i < len(self.page_counts) and 1 <= p <= self.page_counts[i]}
        return sum(self.page_counts) - len(drop)

    def where(self, page: int) -> tuple[int, int]:
        """Joined 1-based page -> (part 1-based, page in that part 1-based)."""
        if page < 1:
            raise ValueError(f"page {page} is not in the joined book")
        drop = set(self.dropped)
        left = page
        for i, n in enumerate(self.page_counts):
            kept = [p for p in range(1, n + 1) if (i, p) not in drop]
            if left <= len(kept):
                return i + 1, kept[left - 1]
            left -= len(kept)
        raise ValueError(f"page {page} is not in the joined book")

    def label(self, page: int) -> str:
        part, p = self.where(page)
        return f"Part {part}, page {p}"

    def to_dict(self) -> dict:
        return {"path": str(self.path), "parts": list(self.parts),
                "page_counts": list(self.page_counts),
                "dropped": [list(t) for t in self.dropped]}

    @classmethod
    def from_dict(cls, d: dict) -> "JoinedBook":
        return cls(path=Path(d["path"]), parts=[str(p) for p in d["parts"]],
                   page_counts=[int(n) for n in d["page_counts"]],
                   dropped=[(int(a), int(b)) for a, b in d.get("dropped", [])])


def _runs(pages: list[int]) -> list[tuple[int, int]]:
    """Sorted 0-based page numbers -> contiguous (first, last) runs."""
    runs: list[tuple[int, int]] = []
    for p in pages:
        if runs and p == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], p)
        else:
            runs.append((p, p))
    return runs


def join_parts(paths, out_path, drop=(), progress: Progress = None,
               cancel: Cancel = None) -> JoinedBook:
    """Join the parts, in the order given, into out_path (temp file + rename)."""
    paths = [str(p) for p in paths]
    out_path = Path(out_path)
    if len(paths) < 2:
        raise JoinError("Choose at least two parts to join.")
    for i in range(len(paths)):
        for j in range(i + 1, len(paths)):
            if _same_file(paths[i], paths[j]):
                raise JoinError(f"'{_name(paths[j])}' is chosen twice.")
    for p in paths:
        if _same_file(p, out_path):
            raise JoinError(f"The joined book cannot be written over '{_name(p)}'.")

    def say(f: float, text: str) -> None:
        if progress is not None:
            progress(max(0.0, min(1.0, f)), text)

    def stopped() -> bool:
        return cancel is not None and bool(cancel())

    docs: list[pymupdf.Document] = []
    out = None
    tmp: Path | None = None
    try:
        for p in paths:
            docs.append(_open_part(p))
        counts = [d.page_count for d in docs]

        dropped: set[tuple[int, int]] = set()
        for item in drop:
            i, pg = int(item[0]), int(item[1])
            if not (0 <= i < len(docs)) or not (1 <= pg <= counts[i]):
                raise JoinError(f"Page {pg} of part {i + 1} does not exist.")
            dropped.add((i, pg))
        for i, n in enumerate(counts):
            if all((i, pg) in dropped for pg in range(1, n + 1)):
                raise JoinError(f"Every page of '{_name(paths[i])}' would be left out.")

        out = pymupdf.open()
        toc: list[list] = []
        joined = 0
        n_parts = len(docs)
        for i, src in enumerate(docs):
            if stopped():
                raise JoinError("Stopped")
            say(0.9 * i / n_parts, f"Joining part {i + 1} of {n_parts}")
            keep = [pg - 1 for pg in range(1, counts[i] + 1) if (i, pg) not in dropped]
            new_page = {}          # 1-based page in the part -> 1-based joined page
            for idx, pg0 in enumerate(keep):
                new_page[pg0 + 1] = joined + idx + 1
            for a, b in _runs(keep):
                if stopped():
                    raise JoinError("Stopped")
                copy_pages(out, src, a, b)
            toc.append([1, f"Part {i + 1}", joined + 1])
            prev_level = 1
            for entry in src.get_toc(simple=True):
                lvl, title, pg = int(entry[0]), str(entry[1]), int(entry[2])
                if pg not in new_page:       # points at a dropped page (or nowhere)
                    continue
                level = min(lvl + 1, prev_level + 1)
                toc.append([level, title, new_page[pg]])
                prev_level = level
            joined += len(keep)

        if stopped():
            raise JoinError("Stopped")
        say(0.9, "Saving the joined book")
        out.set_toc(toc)
        out.set_metadata({
            "title": joined_name(paths), "author": "", "subject": "", "keywords": "",
            "creator": "Split+", "producer": "Split+",
            "creationDate": "", "modDate": "", "trapped": "",
        })
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = safewrite.temp_path_in(out_path.parent)
        # Fixed options and no new /ID: the same parts give the same bytes.
        out.save(str(tmp), garbage=3, deflate=True, no_new_id=True)
        out.close()
        out = None
        if stopped():
            raise JoinError("Stopped")
        os.replace(tmp, out_path)
        tmp = None
        say(1.0, "Joined")
        book = JoinedBook(path=out_path, parts=paths, page_counts=counts,
                          dropped=sorted(dropped))
        log.info("parts joined", extra={"parts": len(paths), "pages": book.total_pages,
                                        "dropped": len(dropped)})
        return book
    except CannotRead as e:
        raise JoinError(f"{e}. Nothing was written.") from e
    finally:
        if out is not None:
            out.close()
        for d in docs:
            d.close()
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                log.warning("could not remove a temp file", extra={"file": str(tmp)})


def joined_already(paths, out_path, drop=()) -> JoinedBook:
    """The JoinedBook for a working copy made earlier from the same parts and drops (its
    name is keyed on them, so its bytes are the same): nothing is written. Used when that
    copy is open for a book in the list, where Windows refuses to replace it (audit F4)."""
    paths = [str(p) for p in paths]
    counts = []
    for p in paths:
        d = _open_part(p)
        try:
            counts.append(d.page_count)
        finally:
            d.close()
    dropped = sorted((int(a), int(b)) for a, b in drop)
    return JoinedBook(path=Path(out_path), parts=paths, page_counts=counts, dropped=dropped)


def in_use(out_path, keep) -> bool:
    """True when out_path exists and is one of the working copies in keep."""
    out = Path(out_path)
    if not out.is_file():
        return False
    mine = os.path.normcase(os.path.abspath(str(out)))
    return any(os.path.normcase(os.path.abspath(str(k))) == mine for k in keep)


# ---------------------------------------------------------------- cache

def cache_dir(base=None) -> Path:
    return Path(base) if base is not None else appinfo.data_dir() / FOLDER


def _head_hash(path) -> tuple[int, str]:
    p = Path(str(path))
    h = hashlib.sha256()
    with open(p, "rb") as f:
        h.update(f.read(FINGERPRINT_BYTES))
    return p.stat().st_size, h.hexdigest()


def cache_path_for(paths, drop=(), base=None) -> Path:
    """<cache_dir>/<16-hex key>/<joined name>.pdf; the key depends only on the
    parts' contents (size + sha256 of the first 4 MB, in order) and the drops."""
    h = hashlib.sha256()
    for p in paths:
        size, digest = _head_hash(p)
        h.update(f"part:{size}:{digest}\n".encode())
    for i, pg in sorted((int(a), int(b)) for a, b in drop):
        h.update(f"drop:{i}:{pg}\n".encode())
    return cache_dir(base) / h.hexdigest()[:16] / f"{joined_name(paths)}.pdf"


def _is_link(p: Path) -> bool:
    try:
        return p.is_symlink() or (hasattr(os.path, "isjunction") and os.path.isjunction(p))
    except OSError:
        return True


def clear_cache(base=None, keep=(), older_than: float | None = None) -> int:
    """Delete cache subfolders except those holding a path in keep. Returns how
    many were removed. Links/junctions and loose files are left alone; a file
    in use stays (its folder is then not counted). older_than (a time.time()):
    a folder written after it is kept - a clean-up queued behind other
    work must never take a join made after it was queued (review, 7 Dec 2026)."""
    root = cache_dir(base)
    if not root.is_dir():
        return 0
    keep_dirs = set()
    for k in keep:
        try:
            kp = Path(os.path.abspath(str(k)))
        except (TypeError, ValueError):
            continue
        for parent in [kp, *kp.parents]:
            keep_dirs.add(os.path.normcase(str(parent)))
    removed = 0
    for child in sorted(root.iterdir()):
        if _is_link(child) or not child.is_dir():
            continue
        if os.path.normcase(os.path.abspath(str(child))) in keep_dirs:
            continue
        if older_than is not None and _newest_write(child) > older_than:
            continue
        shutil.rmtree(child, ignore_errors=True)
        if not child.exists():
            removed += 1
    return removed


def _newest_write(folder: Path) -> float:
    """The latest modification time of the folder or anything directly in it."""
    newest = 0.0
    try:
        newest = folder.stat().st_mtime
        for f in folder.iterdir():
            try:
                newest = max(newest, f.stat().st_mtime)
            except OSError:
                newest = float("inf")       # cannot tell: keep it
    except OSError:
        return float("inf")
    return newest


def save_joined(joined_pdf, dest_folder, name=None) -> Path:
    """Copy the joined book to dest_folder, never over an existing file
    ("<stem> (2).pdf", "(3)"... instead)."""
    src = Path(joined_pdf)
    dest = Path(dest_folder)
    dest.mkdir(parents=True, exist_ok=True)
    fname = Path(name).name if name else src.name     # a name, never a path elsewhere
    if not fname.lower().endswith(".pdf"):
        fname += ".pdf"
    stem = fname[:-4]
    tmp = safewrite.temp_path_in(dest)
    try:
        shutil.copyfile(src, tmp)
        with open(tmp, "rb+") as f:
            os.fsync(f.fileno())
        n = 1
        while True:
            cand = dest / (fname if n == 1 else f"{stem} ({n}).pdf")
            n += 1
            if cand.exists():
                continue
            try:
                if os.name == "nt":
                    os.rename(tmp, cand)      # Windows: fails if cand appeared meanwhile
                else:
                    os.link(tmp, cand)        # never replaces
                    tmp.unlink()
            except FileExistsError:
                continue
            tmp = None
            return cand
    finally:
        if tmp is not None:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
