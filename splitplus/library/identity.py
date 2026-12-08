"""Who a book is: cheap identity, a content signature, and the cloud-only test.

- fingerprint: size + SHA-256 of the first 4 MB (splitplus.fingerprint), the
  same identity a BookPlan carries. Equal fingerprints are confirmed with a
  whole-file hash before anything is called "byte-identical".
- signature: page count + a 32x32 brightness grid of three INNER pages (30%,
  50%, 70% through the book, never the cover, because volumes of one series
  share a cover) + a digest of those pages' text where they have text. Two
  files "look like the same book" only when the page counts are equal AND
  every sampled page is close AND no sampled page has different text.
- cloud-only: OneDrive placeholders carry RECALL_ON_DATA_ACCESS / OFFLINE /
  RECALL_ON_OPEN. Opening one starts a download (lesson 7), so they are never
  read; the attribute comes from the directory listing or a plain stat.
"""
from __future__ import annotations

import hashlib
import os
import statistics
import threading
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from .. import fingerprint as fp
from ..log import get_logger

log = get_logger(__name__)

FILE_ATTRIBUTE_OFFLINE = 0x1000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000
CLOUD_FLAGS = FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS

GRID = 32                 # cells per side of the brightness grid
RENDER_LONG_SIDE = 256    # pixels; tiny, so a page renders in a few ms
SAMPLE_AT = (0.3, 0.5, 0.7)
NEAR_BITS = int(GRID * GRID * 0.12)   # max differing cells for "same page"
# Measured on his 12E SP books (6 Dec 2026): a re-saved copy (JPEG vs JPEG2000)
# differs by 0-27 cells per page; different books, or neighbouring pages of one
# book, by 166-614.
NEAR_SHARE = 0.3          # ...and at most this share of the inked cells
FLAT = "flat"
FLAT_SPREAD = 12          # grey levels between the 1st and 99th percentile cell
MIN_INFORMATIVE = 2       # sampled pages with content that must match
_MIN_TEXT = 20


# ---------------------------------------------------------------- cloud-only

def file_attributes(path: str | Path, st: os.stat_result | None = None) -> int:
    """Windows file attributes, read without opening the file. Tests replace
    this to fake a cloud-only file."""
    if st is None:
        st = os.stat(path, follow_symlinks=False)
    return int(getattr(st, "st_file_attributes", 0) or 0)


def is_cloud_only(path: str | Path, st: os.stat_result | None = None) -> bool:
    try:
        return bool(file_attributes(path, st) & CLOUD_FLAGS)
    except OSError:
        return False


# ---------------------------------------------------------------- signature

@dataclass
class Signature:
    pages: int
    sample: list[int] = field(default_factory=list)   # 1-based pages sampled
    hashes: list[str] = field(default_factory=list)   # hex, GRID*GRID bits each
    texts: list[str] = field(default_factory=list)    # text digest or ""

    def to_dict(self) -> dict:
        return {"pages": self.pages, "sample": self.sample, "hashes": self.hashes, "texts": self.texts}

    @classmethod
    def from_dict(cls, d: dict | None) -> "Signature | None":
        if not d or "pages" not in d:
            return None
        try:
            return cls(int(d["pages"]), [int(x) for x in d.get("sample", [])],
                       [str(x) for x in d.get("hashes", [])], [str(x) for x in d.get("texts", [])])
        except (TypeError, ValueError):
            return None


def sample_pages(page_count: int) -> list[int]:
    if page_count <= len(SAMPLE_AT):
        return list(range(1, page_count + 1))
    out: list[int] = []
    for f in SAMPLE_AT:
        p = min(page_count, max(2, round(page_count * f)))
        if p not in out:
            out.append(p)
    return out


def _grid_hash(page: pymupdf.Page) -> str:
    r = page.rect
    zoom = RENDER_LONG_SIDE / max(r.width, r.height, 1)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY, alpha=False)
    w, h, stride, s = pix.width, pix.height, pix.stride, pix.samples
    xs = [w * i // GRID for i in range(GRID + 1)]
    ys = [h * i // GRID for i in range(GRID + 1)]
    cells: list[float] = []
    for gy in range(GRID):
        y0, y1 = ys[gy], max(ys[gy + 1], ys[gy] + 1)
        rows = range(min(y0, h - 1), min(y1, h))
        for gx in range(GRID):
            x0, x1 = xs[gx], max(xs[gx + 1], xs[gx] + 1)
            x1 = min(x1, w)
            total = 0
            for y in rows:
                o = y * stride
                total += sum(s[o + x0:o + x1])
            cells.append(total / max(1, (x1 - x0) * len(rows)))
    ordered = sorted(cells)
    spread = ordered[int(len(ordered) * 0.99)] - ordered[int(len(ordered) * 0.01)]
    if spread < FLAT_SPREAD:
        return FLAT          # a blank page: its grid is only paper noise
    # 1 = a cell darker than the page's mean (ink). Not the median: on a
    # mostly white page the median IS white, and every page hashed to zero.
    mean = statistics.fmean(cells)
    bits = 0
    for v in cells:
        bits = (bits << 1) | (1 if v < mean else 0)
    return f"{bits:0{GRID * GRID // 4}x}"


def _text_digest(page: pymupdf.Page) -> str:
    t = " ".join(page.get_text("text").split())
    if len(t) < _MIN_TEXT:
        return ""
    return hashlib.sha1(t.encode("utf-8", "replace")).hexdigest()[:16]


def compute_signature(doc: pymupdf.Document) -> Signature:
    n = doc.page_count
    sig = Signature(n, sample_pages(n))
    for p in sig.sample:
        page = doc[p - 1]
        sig.hashes.append(_grid_hash(page))
        sig.texts.append(_text_digest(page))
    return sig


def distance(a: str, b: str) -> int:
    """Cells that differ; a blank page is as far as possible from anything."""
    if a == b:
        return 0
    if FLAT in (a, b):
        return GRID * GRID
    return (int(a, 16) ^ int(b, 16)).bit_count()


def page_match(a: str, b: str) -> bool:
    """Same page: few differing cells, absolutely AND relative to the ink
    (two sparse pages with no ink in common differ by few cells)."""
    if FLAT in (a, b):
        return False
    x, y = int(a, 16), int(b, 16)
    diff, ink = (x ^ y).bit_count(), (x | y).bit_count()
    return diff <= NEAR_BITS and diff <= NEAR_SHARE * max(ink, 1)


def same_content(a: Signature | None, b: Signature | None) -> bool:
    """True only if the two look like the same book (never on a guess)."""
    if a is None or b is None or a.pages != b.pages or a.pages == 0:
        return False
    if a.sample != b.sample or len(a.hashes) != len(a.sample) or len(b.hashes) != len(b.sample):
        return False
    informative = 0
    for i in range(len(a.sample)):
        ta = a.texts[i] if i < len(a.texts) else ""
        tb = b.texts[i] if i < len(b.texts) else ""
        if ta and tb and ta != tb:
            return False
        ha, hb = a.hashes[i], b.hashes[i]
        if ha == FLAT and hb == FLAT:
            continue                      # two blank pages prove nothing
        if not page_match(ha, hb):
            return False
        informative += 1
    return informative >= min(MIN_INFORMATIVE, len(a.sample))


# ---------------------------------------------------------------- identity

@dataclass
class BookIdentity:
    path: str
    size: int
    mtime_ns: int
    fingerprint: str = ""
    page_count: int | None = None
    error: str = ""                  # plain words; "" when the file opened fine
    _signature: Signature | None = None
    _sha256: str = ""
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def ok(self) -> bool:
        return not self.error

    def signature(self) -> Signature | None:
        if not self.ok:
            return None
        with self._lock:
            if self._signature is None:
                try:
                    with pymupdf.open(self.path) as doc:
                        self._signature = compute_signature(doc)
                except Exception as e:  # a damaged page must not stop a scan
                    log.warning("signature failed", extra={"path": self.path, "error": repr(e)})
                    return None
            return self._signature

    def sha256(self) -> str:
        with self._lock:
            if not self._sha256:
                self._sha256 = fp.sha256_file(self.path)
            return self._sha256


_cache: dict[tuple, BookIdentity] = {}
_cache_lock = threading.Lock()
_CACHE_MAX = 4000


def norm(path: str | Path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def identify(path: str | Path, st: os.stat_result | None = None) -> BookIdentity:
    """Fingerprint and page count (cached while the file is unchanged).
    Do not call on a cloud-only file: it would start a download."""
    p = norm(path)
    st = st or os.stat(p)
    key = (p, st.st_size, st.st_mtime_ns)
    with _cache_lock:
        hit = _cache.get(key)
    if hit:
        return hit
    ident = BookIdentity(str(Path(path)), st.st_size, st.st_mtime_ns)
    try:
        ident.fingerprint = fp.fingerprint(p)
    except OSError as e:
        ident.error = f"could not read the file ({e.strerror or e})"
    if ident.ok:
        try:
            with pymupdf.open(p) as doc:
                ident.page_count = doc.page_count
        except Exception as e:
            ident.error = "could not open it as a PDF"
            log.warning("pdf open failed", extra={"path": p, "error": repr(e)})
    with _cache_lock:
        if len(_cache) >= _CACHE_MAX:
            _cache.clear()
        _cache[key] = ident
    return ident


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()
