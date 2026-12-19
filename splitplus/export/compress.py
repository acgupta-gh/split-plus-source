"""Making an exported file smaller without changing what it shows (2.4, his dialogs 9 Dec 2026).

Two choices besides Off:

- IDENTICAL ("Smaller (identical)"): only the way the file is STORED is tidied:
  unused and repeated objects removed (also pictures a page lists but never
  draws), streams packed, objects grouped into object streams, page drawing
  instructions rewritten in standard form. Every page must render to the
  very same pixels (at VERIFY_DPI) and give the very same text.
- LOOKS_IDENTICAL ("Much smaller (looks identical)"): first, on picture pages
  only (a picture covering at least half the page and no VISIBLE text: an
  invisible OCR text layer is allowed and stays exactly as it was), each
  8-bit grey or colour picture is saved again as a JPEG at JPEG_QUALITY, kept
  only if that makes it under REENCODE_MAX_RATIO of its old size, and only if
  the page then still looks the same (render at CHECK_DPI before and after;
  whole-page and worst-block differences under the limits below) and no small
  mark of ink has faded (render at INK_DPI: a decimal point must survive). A
  page that fails keeps its own picture. Black-and-white scans (1-bit, CCITT, JBIG2) are
  left alone: they are small already. Then the IDENTICAL tidy goes on top.

Every result is checked once more against the file as it would have been
written without compression: same page count, sizes, turns, bookmarks and
text on every page; unchanged pages pixel-identical; re-saved pictures within
the look limits. If anything differs, or the gain is under MIN_GAIN, the
caller writes the uncompressed file instead (Outcome.data is None). This
module never writes a file itself.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import cv2
import numpy as np
import pymupdf

from ..log import get_logger
from . import standin
from .options import Compression

log = get_logger("splitplus.export")

# clean: each page's drawing instructions rewritten in a standard form and its resource list cut
# to what the page really draws. Some books give EVERY page the whole book's picture list (one
# measured colour scan book: 153 pictures listed per page, 1 drawn), so a chapter file carried
# every picture of the book: a 30-page chapter 51.9 MB plain, 9.9 MB tidied with clean.
TIDY = dict(garbage=4, clean=True, deflate=True, deflate_images=True, deflate_fonts=True, use_objstms=1)
VERIFY_DPI = 100           # every page of the result, against the uncompressed file
CHECK_DPI = 150            # a page whose picture was re-saved, before and after
JPEG_QUALITY = 92
REENCODE_MAX_RATIO = 0.80  # a re-saved picture must be under 80% of its old size
MIN_GAIN = 0.01            # a file less than 1% smaller is kept as it was (and not checked)
# Look limits, on 0-255 levels (per pixel: the largest of the colour channels),
# rendered at CHECK_DPI. Measured 9 Dec 2026 on real scans re-saved at JPEG 92:
# a colour scan stored as JPEG 100: whole page 0.50-0.79, worst 12x12 block
# 5.7-5.9 (file 0.52 of its size: passes); a grainy colour scan stored as JPEG
# 100 (ICC): 1.3-1.9 / 8.5-9.1 (kept as it was). One printed character missing
# moves a 12x12 block (2 mm at 150 dpi) by tens of levels.
PAGE_MAD_MAX = 1.5
BLOCK = 12
BLOCK_MAD_MAX = 8.0
# No ink may vanish (review 9 Dec 2026: a lost 2x2 px dot at 150 dpi moved the
# worst block only to 7.08, so a decimal point could go unnoticed). Rendered at
# INK_DPI a printed decimal point in small type (about 0.3 mm) is 2-3 px. Ink =
# a pixel at least INK_DEPTH levels darker (its darkest colour channel) than
# the paper around it (the lightest level within INK_PAPER px: ~1.1 mm, wider
# than a dot or a stroke); marks of INK_MIN_PX or more connected pixels count.
# Darkness after is read allowing a 1 px shift (the darkest level within 1 px).
# A mark is lost when its darkest pixel is no longer INK_KEEP as dark (a dot
# gone), or when INK_MIN_PX of its dark pixels (INK_CORE deep or more) are not
# (a dot touching a digit). Pale edge pixels alone never count: JPEG moves them.
INK_DPI = 200
INK_DEPTH = 48
INK_CORE = 96
INK_PAPER = 9
INK_MIN_PX = 2
INK_KEEP = 0.5
_BILEVEL_FILTERS = {"CCITTFaxDecode", "JBIG2Decode"}
_COLOURSPACES = {"DeviceGray", "DeviceRGB", "ICCBased"}
# the standard JPEG luminance table (any order: only its sum is used)
_STD_LUMA = (16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57,
             69, 56, 14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64,
             81, 104, 113, 92, 49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99)

Step = Callable[[int, int], None]   # (pages done, pages in the file): progress + cancel


@dataclass
class Outcome:
    data: bytes | None          # the smaller file; None = write the uncompressed one
    reason: str                 # one line for the log
    pictures_resaved: int = 0   # picture pages whose picture was saved again (and kept)
    pages_kept: int = 0         # picture pages that failed the look check: own picture kept
    not_smaller: int = 0        # picture pages where a re-save would not have been much smaller


# ---------------------------------------------------------------- checks

def _render(page: pymupdf.Page, dpi: int) -> pymupdf.Pixmap:
    return page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)


def _array(pix: pymupdf.Pixmap) -> np.ndarray:
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, : pix.width * pix.n]
    return a.reshape(pix.height, pix.width, pix.n)


def difference(a: pymupdf.Pixmap, b: pymupdf.Pixmap) -> tuple[float, float]:
    """(whole-page mean, worst BLOCK x BLOCK block mean) of the per-pixel
    largest channel difference; (inf, inf) when the sizes differ."""
    if (a.width, a.height, a.n) != (b.width, b.height, b.n):
        return float("inf"), float("inf")
    d = _per_pixel(cv2.absdiff(_array(a), _array(b)), cv2.max)
    h, w = d.shape
    hb, wb = h - h % BLOCK, w - w % BLOCK
    if hb and wb:   # exact block means (an integer-factor area resize averages each block)
        blocks = cv2.resize(d[:hb, :wb].astype(np.float32), (wb // BLOCK, hb // BLOCK),
                            interpolation=cv2.INTER_AREA)
        worst = float(blocks.max())
    else:
        worst = float(d.max())
    return float(cv2.mean(d)[0]), worst


def _per_pixel(a: np.ndarray, pick) -> np.ndarray:
    """One channel: per pixel the largest (pick=cv2.max) or smallest (cv2.min) of
    the colour channels (OpenCV: numpy's reduce over the last axis is ~10x slower)."""
    if a.shape[2] == 1:
        return np.ascontiguousarray(a[:, :, 0])
    ch = cv2.split(np.ascontiguousarray(a))
    out = ch[0]
    for c in ch[1:]:
        out = pick(out, c)
    return out


def looks_same(a: pymupdf.Pixmap, b: pymupdf.Pixmap) -> bool:
    mean, worst = difference(a, b)
    return mean <= PAGE_MAD_MAX and worst <= BLOCK_MAD_MAX


def _darkest_channel(pix: pymupdf.Pixmap) -> np.ndarray:
    return _per_pixel(_array(pix), cv2.min)


def ink_lost(a: pymupdf.Pixmap, b: pymupdf.Pixmap) -> int:
    """How many marks of ink in `a` (INK_MIN_PX or more connected pixels, see
    INK_DEPTH) are no longer (nearly as) dark in `b`; 0 = no ink vanished.
    Pictures of different sizes count as 1."""
    if (a.width, a.height, a.n) != (b.width, b.height, b.n):
        return 1
    va, vb = _darkest_channel(a), _darkest_channel(b)
    paper = cv2.dilate(va, np.ones((INK_PAPER, INK_PAPER), np.uint8))
    depth_a = cv2.subtract(paper, va)                      # how much darker than the paper
    ink = (depth_a >= INK_DEPTH).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    if n <= 1:
        return 0
    depth_b = cv2.subtract(paper, cv2.erode(vb, np.ones((3, 3), np.uint8)))   # 1 px shift allowed
    keep = int(round(INK_KEEP * 100))
    faded = (ink > 0) & (depth_b.astype(np.uint16) * 100 < depth_a.astype(np.uint16) * keep)
    if not faded.any():
        return 0
    lost = 0
    for m in np.unique(labels[faded]):
        if stats[m, cv2.CC_STAT_AREA] < INK_MIN_PX:
            continue
        x, y, w, h = (int(v) for v in stats[m, :4])
        sel = labels[y:y + h, x:x + w] == m
        da, db = depth_a[y:y + h, x:x + w][sel], depth_b[y:y + h, x:x + w][sel]
        gone = int(db.max()) * 100 < int(da.max()) * keep        # the whole mark faded (a dot)
        # or a dark part of it faded (a dot touching a digit); pale edge pixels alone never count
        core = int(np.count_nonzero((da >= INK_CORE) & (db.astype(np.uint16) * 100 < da.astype(np.uint16) * keep)))
        if gone or core >= INK_MIN_PX:
            lost += 1
    return lost


Look = tuple[pymupdf.Pixmap, pymupdf.Pixmap]   # a page at CHECK_DPI and at INK_DPI


def _look(page: pymupdf.Page) -> Look:
    return _render(page, CHECK_DPI), _render(page, INK_DPI)


def _same_look(a: Look, b: Look) -> str | None:
    """None when b looks like a (look limits at CHECK_DPI, and no ink lost at
    INK_DPI); else why not, in a few words."""
    if not looks_same(a[0], b[0]):
        return "looks different"
    lost = ink_lost(a[1], b[1])
    if lost:
        return f"{lost} small mark(s) of ink faded"
    return None


def is_picture_page(page: pymupdf.Page) -> bool:
    """A picture covers at least half of the page and no text on it is
    visible (no text at all, or only an invisible OCR layer)."""
    area = abs(page.rect)
    if area <= 0:
        return False
    if not any(abs(pymupdf.Rect(i["bbox"]) & page.rect) >= 0.5 * area for i in page.get_image_info()):
        return False
    return all(s.get("type") == 3 or s.get("opacity", 1) == 0 for s in page.get_texttrace())


def _meta(doc: pymupdf.Document) -> dict:
    m = doc.metadata or {}
    return {k: m.get(k) for k in ("title", "author", "subject", "keywords", "creator", "producer")}


def _toc(doc: pymupdf.Document) -> list:
    """Bookmarks with where they point, without object numbers (the tidy renumbers objects)."""
    out = []
    for e in doc.get_toc(simple=False):
        dest = {k: v for k, v in (e[3] if len(e) > 3 and isinstance(e[3], dict) else {}).items()
                if k != "xref"}
        out.append((e[0], e[1], e[2], sorted((k, str(v)) for k, v in dest.items())))
    return out


def verify(before: pymupdf.Document, after: pymupdf.Document, resaved: set[int],
           step: Step | None = None, light: tuple[pymupdf.Document, pymupdf.Document] | None = None) -> str | None:
    """None when `after` shows and reads exactly as `before` (pages in
    `resaved`: within the look limits); else what differs, in a few words.
    light: the same two files with stand-ins for the pictures they share (standin.py): a page
    that is the same there is the same; any other is drawn with its real pictures."""
    if before.page_count != after.page_count:
        return f"{after.page_count} pages instead of {before.page_count}"
    if _toc(before) != _toc(after):
        return "the bookmarks differ"
    if _meta(before) != _meta(after):
        return "the file's title or details differ"
    n = before.page_count
    for i in range(n):
        if step:
            step(i, n)
        a, b = before[i], after[i]
        if a.rect != b.rect or a.rotation != b.rotation or a.cropbox != b.cropbox:
            return f"page {i + 1} changed size or turn"
        if a.get_text("text") != b.get_text("text"):
            return f"page {i + 1} text differs"
        if i in resaved:      # the same tests, at the same resolutions, as when it was re-saved
            why = _same_look(_look(a), _look(b))
            if why:
                return f"page {i + 1} {why}"
        elif light and _render(light[0][i], VERIFY_DPI).samples == _render(light[1][i], VERIFY_DPI).samples:
            continue
        elif _render(a, VERIFY_DPI).samples != _render(b, VERIFY_DPI).samples:
            return f"page {i + 1} pixels differ"
    return None


# ---------------------------------------------------------------- pictures

def jpeg_quality(raw: bytes) -> int:
    """Estimated quality (1-100) of a JPEG from its first quantisation table;
    100 when it cannot be read (then a re-save is simply tried)."""
    i = 2
    while i + 4 <= len(raw) and raw[i] == 0xFF:
        marker = raw[i + 1]
        seg = int.from_bytes(raw[i + 2:i + 4], "big")
        if marker == 0xDB and i + 5 + 64 <= len(raw):
            pq = raw[i + 4] >> 4
            if pq == 0:
                table = list(raw[i + 5:i + 5 + 64])
            else:
                table = [int.from_bytes(raw[i + 5 + 2 * k:i + 7 + 2 * k], "big") for k in range(64)]
            total = sum(table)
            best, gap = 100, None
            for q in range(1, 101):
                s = 5000 / q if q < 50 else 200 - 2 * q
                std = sum(min(255, max(1, int((v * s + 50) / 100))) for v in _STD_LUMA)
                if gap is None or abs(std - total) < gap:
                    best, gap = q, abs(std - total)
            return best
        if marker in (0xDA, 0xD9):   # image data begins: no table found
            break
        i += 2 + seg
    return 100


def _encode(arr: np.ndarray) -> bytes:
    params = [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY, int(cv2.IMWRITE_JPEG_OPTIMIZE), 1]
    if arr.ndim == 3:
        arr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        if hasattr(cv2, "IMWRITE_JPEG_SAMPLING_FACTOR_444"):   # colour edges stay sharp
            params += [int(cv2.IMWRITE_JPEG_SAMPLING_FACTOR), int(cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444)]
    ok, buf = cv2.imencode(".jpg", arr, params)
    if not ok:
        raise RuntimeError("the picture could not be encoded")
    return buf.tobytes()


def _resave(doc: pymupdf.Document, xref: int) -> tuple[bytes, bool] | None:
    """(the picture as a high-quality JPEG, grey?), or None when that would not
    be much smaller or the picture is not a plain 8-bit grey/colour image."""
    raw = doc.xref_stream_raw(xref) or b""
    filt = doc.xref_get_key(xref, "Filter")[1]
    if "DCTDecode" in filt and jpeg_quality(raw) <= JPEG_QUALITY:
        return None                      # already a JPEG at this quality or lower: cannot gain
    try:
        pix = pymupdf.Pixmap(doc, xref)
    except Exception:
        return None
    if pix.alpha or pix.n not in (1, 3) or pix.colorspace is None:
        return None
    arr = _array(pix)
    grey = pix.n == 1
    data = _encode(np.ascontiguousarray(arr[:, :, 0]) if grey else np.ascontiguousarray(arr))
    return (data, grey) if len(data) < REENCODE_MAX_RATIO * len(raw) else None


def put_jpeg(doc: pymupdf.Document, xref: int, data: bytes, grey: bool) -> None:
    """Replace the picture object `xref` by a JPEG of the same size in pixels.
    An ICC colour space is kept (its profile decides how the colours look)."""
    icc = "ICCBased" in doc.xref_get_key(xref, "ColorSpace")[1] or _icc_ref(doc, xref)
    doc.update_stream(xref, data, compress=0)   # drops /Filter: set it again below
    doc.xref_set_key(xref, "Filter", "/DCTDecode")
    for key in ("DecodeParms", "Decode"):
        doc.xref_set_key(xref, key, "null")
    if not icc:
        doc.xref_set_key(xref, "ColorSpace", "/DeviceGray" if grey else "/DeviceRGB")
    doc.xref_set_key(xref, "BitsPerComponent", "8")


def _icc_ref(doc: pymupdf.Document, xref: int) -> bool:
    """True when the picture's /ColorSpace is a reference to an ICCBased array."""
    kind, val = doc.xref_get_key(xref, "ColorSpace")
    if kind != "xref":
        return False
    try:
        return "ICCBased" in doc.xref_object(int(val.split()[0]))
    except (ValueError, IndexError):
        return False


def _drawn(page: pymupdf.Page) -> set[int]:
    """The pictures the page really draws (its resource list may name many more)."""
    return {int(i["xref"]) for i in page.get_image_info(xrefs=True) if i.get("xref")}


def _candidates(doc: pymupdf.Document, page: pymupdf.Page, drawn: set[int],
                uses: dict[int, int]) -> list[int]:
    out: list[int] = []
    for xref, smask, _w, _h, bpc, cs, _alt, _name, filt, ref in page.get_images(full=True):
        if xref not in drawn or xref in out:
            continue
        if ref or smask or bpc != 8 or uses.get(xref, 0) != 1 or filt in _BILEVEL_FILTERS:
            continue
        if cs not in _COLOURSPACES:
            continue
        if doc.xref_get_key(xref, "Mask")[0] != "null" or doc.xref_get_key(xref, "ImageMask")[1] == "true":
            continue
        out.append(xref)
    return out


def _resave_pictures(doc: pymupdf.Document, step: Step | None, out: Outcome) -> set[int]:
    """Re-save the pictures of picture pages in place; returns the pages changed.
    `doc` must already be tidied (see shrink): finding what a page draws reads
    every picture its resource list names, and an untidied page may name them all."""
    drawn = [_drawn(page) for page in doc]
    uses: dict[int, int] = {}             # pages drawing each picture: a shared one is left alone
    for xrefs in drawn:
        for xref in xrefs:
            uses[xref] = uses.get(xref, 0) + 1
    changed: set[int] = set()
    n = doc.page_count
    for i in range(n):
        if step:
            step(i, n)
        page = doc[i]
        if not is_picture_page(page):
            continue
        new = []
        for xref in _candidates(doc, page, drawn[i], uses):
            got = _resave(doc, xref)
            if got is not None:
                new.append((xref, *got))
        if not new:
            out.not_smaller += 1
            continue
        before = _look(page)
        backups = []
        for xref, data, grey in new:
            bak = doc.get_new_xref()         # unreferenced: dropped when the file is tidied
            doc.update_object(bak, "<<>>")
            doc.xref_copy(xref, bak)         # the picture as it was, to put back
            backups.append((xref, bak))
            put_jpeg(doc, xref, data, grey)
        page = doc.reload_page(page)
        why = _same_look(before, _look(page))
        if why is None:
            changed.add(i)
            out.pictures_resaved += 1
        else:
            for xref, bak in backups:
                doc.xref_copy(bak, xref)
            out.pages_kept += 1
            log.info("picture kept as it was", extra={"page": i + 1, "why": why})
    return changed


# ---------------------------------------------------------------- the step

def _tidy(doc: pymupdf.Document) -> bytes:
    """The lossless tidy (tests replace this to force a difference)."""
    return doc.tobytes(**TIDY)


def shrink(plain: bytes, mode: Compression, step: Step | None = None) -> Outcome:
    """The smaller file for `plain` (an exported PDF as bytes), checked; or an
    Outcome with data None and the reason, when the plain file should be written."""
    mode = Compression(mode)
    if mode is Compression.OFF:
        return Outcome(None, "compression is off")
    out = Outcome(None, "")
    resaved: set[int] = set()
    with pymupdf.open(stream=plain, filetype="pdf") as work:
        small = _tidy(work)
    if mode is Compression.LOOKS_IDENTICAL:
        # on the tidied file: each page then names only the pictures it draws (a page naming
        # the whole book's 153 pictures made finding its one picture read all 153: ~4 s a page)
        with pymupdf.open(stream=small, filetype="pdf") as work:
            resaved = _resave_pictures(work, step, out)
            if resaved:
                small = _tidy(work)
    if len(small) > len(plain) * (1 - MIN_GAIN):
        out.reason = f"less than {MIN_GAIN:.0%} smaller ({len(plain)} -> {len(small)} bytes)"
        out.pictures_resaved = 0
        return out
    with pymupdf.open(stream=plain, filetype="pdf") as before, \
            pymupdf.open(stream=small, filetype="pdf") as after, \
            pymupdf.open(stream=plain, filetype="pdf") as light_before, \
            pymupdf.open(stream=small, filetype="pdf") as light_after:
        light = None
        try:
            if standin.stand_in(light_before, light_after):
                light = (light_before, light_after)
        except Exception:  # noqa: BLE001  only a quicker way to the same answer
            log.warning("no stand-ins for this file's pictures; every page is drawn in full", exc_info=True)
        why = verify(before, after, resaved, step, light)
    if why:
        out.reason = f"the smaller file was not the same: {why}"
        out.pictures_resaved = 0
        return out
    out.data = small
    out.reason = f"{len(plain)} -> {len(small)} bytes"
    return out
