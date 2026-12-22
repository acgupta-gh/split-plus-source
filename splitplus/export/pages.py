"""One page at a time: copy it untouched, or re-save it as a picture.

A page is COPIED (PyMuPDF insert_pdf, no re-render, rotation set losslessly)
unless it must be re-saved:
- it has an applied CLEAN fix (the cleaner works on pixels), or
- he straightened it by hand (a tilt: the picture is turned in its pixels), or
- the preset re-saves scans (dpi > 0) AND the page is a scanned picture page
  (no selectable text, one picture covering at least half of it).
Pages with real text or drawings are never turned into pictures by a preset.
A preset re-save that would come out no smaller than the original page is
dropped and the page is copied instead (old bilevel scans are already tiny).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

import cv2
import numpy as np
import pymupdf

from ..log import get_logger
from ..pagecopy import copy_pages
from . import textlayer
from .options import PresetSpec

log = get_logger("splitplus.export")

Cleaner = Callable[[np.ndarray], np.ndarray]
PAGE_OVERHEAD = 1500  # bytes a page costs in a PDF besides its pictures and text


class CleanerError(Exception):
    pass


@dataclass
class PageFixes:
    rotate: int = 0       # clockwise degrees, 0/90/180/270
    drop: bool = False
    clean: bool = False
    tilt: float = 0.0     # his hand straightening: degrees anticlockwise (PageEdits.tilt)


@dataclass
class PageItem:
    """One page ready to go into an output file."""

    page: int                          # 1-based source page
    rotate: int = 0
    cleaned: bool = False
    tilt: float = 0.0                  # straightened by hand by this many degrees (in the picture)
    image: bytes | None = None         # re-saved picture; None = copy the page
    width: float = 0.0                 # size of the new page when image is set
    height: float = 0.0
    base_bytes: int = 0                # size estimate: page's own streams
    shared: dict[int, int] = field(default_factory=dict)  # xref -> bytes (pictures that pages may share)
    y0: float = 0.0                    # part of the (upright) page kept: 0-1 from the top
    y1: float = 1.0
    words: list | None = None          # OCR words for searchable text (textlayer.Word)
    seg: int = 0                       # which part of the output file the page belongs to
    # a page from his rescan file (2.10): `page` stays the book page it stands for (or follows,
    # when inserted); the picture is page `doc_page` of `doc`
    doc: Any = None
    doc_page: int = 0
    inserted: bool = False
    turned: int = 0                    # a rescan's whole turn (his), for the record
    source_name: str = ""              # "rescan.pdf, page 2" for the record

    @property
    def cut(self) -> bool:
        return self.y0 > 0.0 or self.y1 < 1.0


def _stream_len(doc: pymupdf.Document, xref: int) -> int:
    try:
        kind, val = doc.xref_get_key(xref, "Length")
        if kind == "int":
            return int(val)
    except Exception:
        pass
    try:
        return len(doc.xref_stream_raw(xref) or b"")
    except Exception:
        return 0


def page_resources(doc: pymupdf.Document, page: pymupdf.Page) -> tuple[int, dict[int, int]]:
    """(bytes of the page's own content, {picture/form xref: bytes})."""
    base = PAGE_OVERHEAD
    for x in page.get_contents():
        base += _stream_len(doc, x)
    shared: dict[int, int] = {}
    for img in page.get_images(full=True):
        shared[int(img[0])] = _stream_len(doc, int(img[0]))
    for xo in page.get_xobjects():
        shared.setdefault(int(xo[0]), _stream_len(doc, int(xo[0])))
    return base, shared


def is_scanned(page: pymupdf.Page) -> bool:
    if page.get_text("text").strip():
        return False
    area = abs(page.rect)
    if area <= 0:
        return False
    for info in page.get_image_info():
        if abs(pymupdf.Rect(info["bbox"]) & page.rect) >= 0.5 * area:
            return True
    return False


def source_dpi(page: pymupdf.Page) -> int | None:
    best = 0.0
    for info in page.get_image_info():
        bbox = pymupdf.Rect(info["bbox"])
        if bbox.width > 1 and info.get("width"):
            best = max(best, info["width"] / (bbox.width / 72.0))
    return int(round(best)) if best >= 72 else None


def render(page: pymupdf.Page, dpi: int, rotate: int, gray: bool) -> np.ndarray:
    """The page as shown (its own rotation applied), then turned `rotate`
    degrees clockwise. RGB (H, W, 3) or grey (H, W), uint8."""
    zoom = dpi / 72.0
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False,
                          colorspace=pymupdf.csGRAY if gray else pymupdf.csRGB)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    if pix.n == 1:
        img = img[:, :, 0]
    if rotate % 360:
        img = np.rot90(img, k=-(rotate % 360) // 90)
    return np.ascontiguousarray(img)


def encode(img: np.ndarray, spec: PresetSpec, png: bool) -> bytes:
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY if spec.grayscale else cv2.COLOR_RGB2BGR)
    if png:
        ok, buf = cv2.imencode(".png", img)
    else:
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), int(spec.quality)])
    if not ok:
        raise RuntimeError("the picture could not be encoded")
    return buf.tobytes()


def _check_cleaned(out: Any, page_no: int) -> np.ndarray:
    if not isinstance(out, np.ndarray) or out.dtype != np.uint8 or not (
            out.ndim == 2 or (out.ndim == 3 and out.shape[2] == 3)) or out.size == 0:
        raise CleanerError(
            f"page {page_no}: the cleaning step returned something that is not a picture "
            "(expected an RGB or grey uint8 image)")
    return np.ascontiguousarray(out)


def picture_step(tilt: float, cleaner: Cleaner | None) -> Cleaner | None:
    """What the export does to the picture of a page after its quarter turn: his hand
    straightening, then the cleaner (None = the page is not re-made as a picture by them).
    The part-line checks measure a page's gaps on the picture this makes."""
    if not tilt:
        return cleaner
    from ..quality.clean import turn_by

    def step(img: np.ndarray) -> np.ndarray:
        img = turn_by(img, tilt)
        return cleaner(img) if cleaner is not None else img
    return step


def prepare(doc: pymupdf.Document, page_no: int, fx: PageFixes, spec: PresetSpec,
            cleaner: Cleaner | None, want_estimate: bool, y0: float = 0.0, y1: float = 1.0) -> PageItem:
    """y0 / y1: keep only that band of the upright page (a part-page cut).
    A re-saved picture is cut in its pixels; a copied page gets a CropBox."""
    page = doc[page_no - 1]
    rot = fx.rotate % 360
    item = PageItem(page=page_no, rotate=rot, y0=y0, y1=y1)
    resave = fx.clean or bool(fx.tilt) or (spec.dpi > 0 and is_scanned(page))
    if resave:
        src_dpi = source_dpi(page)
        if spec.dpi > 0:
            dpi = min(spec.dpi, src_dpi) if src_dpi else spec.dpi
        else:  # lossless preset, page re-saved only because it is cleaned or straightened
            dpi = max(150, min(300, src_dpi)) if src_dpi else 200
        img = render(page, dpi, rot, gray=spec.grayscale and not fx.clean)
        if fx.tilt:      # his straightening first: the cleaner's own deskew then finds ~0 and leaves it
            from ..quality.clean import turn_by
            img = turn_by(img, fx.tilt)
        if fx.clean:
            assert cleaner is not None  # checked before anything is written
            img = _check_cleaned(cleaner(img), page_no)
        if item.cut and (fx.clean or fx.tilt):
            # the line was placed on the page as measured; cleaning straightened it, so the
            # cut goes to the white row of THIS picture (the same for both parts of the page)
            from ..subsections.cutline import settle_cut
            y0, y1 = settle_cut(img, y0), settle_cut(img, y1)
            item.y0, item.y1 = y0, y1
            if y1 <= y0:   # two of his lines fell into one white gap of the straightened page
                raise ValueError(f"page {page_no}: two part lines on this page meet once it is straightened; "
                                 "move one of them (Review, F9)")
        if item.cut:
            h = img.shape[0]
            a, b = int(round(y0 * h)), max(int(round(y0 * h)) + 1, int(round(y1 * h)))
            img = np.ascontiguousarray(img[a:b])
        data = encode(img, spec, png=(spec.dpi == 0))
        keep = True
        if not (fx.clean or fx.tilt):     # a fixed page is kept as fixed, whatever its size
            base, shared = page_resources(doc, page)
            keep = len(data) < base - PAGE_OVERHEAD + sum(shared.values())
        if keep:
            w, h = page.rect.width, page.rect.height
            if rot in (90, 270):
                w, h = h, w
            h *= (y1 - y0)
            item.image, item.width, item.height = data, w, h
            item.cleaned = fx.clean
            item.tilt = float(fx.tilt or 0.0)
            item.rotate = 0  # turned in the picture itself
            item.base_bytes = len(data) + PAGE_OVERHEAD
            return item
    if want_estimate:
        item.base_bytes, item.shared = page_resources(doc, page)
    return item


def pack(items: list[PageItem], budget: float, scale: float = 1.0) -> list[list[PageItem]]:
    """Split pages, in order, into groups whose estimated size fits budget.
    Pictures shared between pages are counted once per group."""
    groups: list[list[PageItem]] = []
    cur: list[PageItem] = []
    cur_bytes = 0.0
    seen: set[int] = set()
    for it in items:
        cost = (it.base_bytes + sum(v for k, v in it.shared.items() if k not in seen)) * scale
        if cur and cur_bytes + cost > budget:
            groups.append(cur)
            cur, cur_bytes, seen = [], 0.0, set()
            cost = (it.base_bytes + sum(it.shared.values())) * scale
        cur.append(it)
        cur_bytes += cost
        seen.update(it.shared)
    if cur:
        groups.append(cur)
    return groups


def estimate(items: list[PageItem]) -> float:
    seen: set[int] = set()
    total = 0.0
    for it in items:
        total += it.base_bytes + sum(v for k, v in it.shared.items() if k not in seen)
        seen.update(it.shared)
    return total


def build(doc: pymupdf.Document, items: list[PageItem]) -> pymupdf.Document:
    """A new PDF from the items: runs of copied pages in one copy_pages call."""
    out = pymupdf.open()

    def where(it: PageItem) -> tuple[Any, int]:      # the document and 1-based page the picture is
        return (it.doc, it.doc_page) if it.doc is not None else (doc, it.page)

    i = 0
    while i < len(items):
        it = items[i]
        if it.image is None:
            d, first = where(it)
            j = i
            while (j + 1 < len(items) and items[j + 1].image is None
                   and where(items[j + 1])[0] is d and where(items[j + 1])[1] == where(items[j])[1] + 1):
                j += 1
            copy_pages(out, d, first - 1, where(items[j])[1] - 1)
            base = len(out) - (j - i + 1)
            for k in range(i, j + 1):
                p = out[base + (k - i)]
                if items[k].rotate:
                    p.set_rotation((p.rotation + items[k].rotate) % 360)
                if items[k].words:
                    textlayer.add_invisible_text(p, items[k].words)
                if items[k].cut:
                    crop_page(p, items[k].y0, items[k].y1)
            i = j + 1
        else:
            p = out.new_page(width=it.width, height=it.height)
            p.insert_image(p.rect, stream=it.image)
            if it.words:  # the picture already holds only the kept band
                textlayer.add_invisible_text(p, it.words, it.y0, it.y1)
            i += 1
    return out


def _outside(full: pymupdf.Rect, keep: pymupdf.Rect) -> list[pymupdf.Rect]:
    rs = [pymupdf.Rect(full.x0, full.y0, full.x1, keep.y0), pymupdf.Rect(full.x0, keep.y1, full.x1, full.y1),
          pymupdf.Rect(full.x0, keep.y0, keep.x0, keep.y1), pymupdf.Rect(keep.x1, keep.y0, full.x1, keep.y1)]
    return [r for r in rs if r.width > 0.5 and r.height > 0.5]


def _mark_for_removal(page: pymupdf.Page, strips: list[pymupdf.Rect]) -> None:
    """page.add_redact_annot for each strip, without its naming: for every new mark it reads the
    names of all the marks before it, which took a third of an export's time on a book whose
    chapters are cut into parts (11,700 marks). The marks never reach a file: the caller applies
    them at once. If this way into the library is ever closed, the slow way is used."""
    turned = page.rotation
    if turned:
        page.set_rotation(0)
    done = 0
    try:
        m = pymupdf.mupdf
        pdf_page = pymupdf._as_pdf_page(page)
        for r in strips:
            mark = m.pdf_create_annot(pdf_page, m.PDF_ANNOT_REDACT)
            m.pdf_set_annot_rect(mark, m.fz_make_rect(r.x0, r.y0, r.x1, r.y1))
            m.pdf_update_annot(mark)
            done += 1
    except Exception:
        log.warning("quick marks not possible; the library's own are used", exc_info=True)
        for r in strips[done:]:
            page.add_redact_annot(r)
    finally:
        if turned:
            page.set_rotation(turned)


def _within(media: pymupdf.Rect, box: pymupdf.Rect) -> pymupdf.Rect:
    """box, pulled in by a hair where the library would say "CropBox not in MediaBox". Scanners
    write pages from -0.01 to 761.04: the sum rounds to just outside the page, and one such page
    stopped the whole export (found 19 Dec 2026; a third of two books' pages)."""
    hair = 0.002
    x0, y0, x1, y1 = box
    if x0 < media.x0:
        x0 = media.x0
    if x1 > media.x1:
        x1 = media.x1
    if media.y1 - y0 > media.y1:
        y0 = 0.0
    if media.y1 - y1 < media.y0:
        y1 = media.y1 - media.y0 - hair
    return pymupdf.Rect(x0, y0, x1, y1)


def crop_page(page: pymupdf.Page, y0: float, y1: float) -> None:
    """Keep only the band y0..y1 (fractions of the page as shown upright).

    The page is not re-drawn: its CropBox is narrowed, so text and pictures stay
    exactly as they were, and text outside the band is removed (so a search in
    this file never finds the other file's part). Pictures are left whole
    under the CropBox.
    """
    R = page.rect                         # as shown, rotation applied
    shown = pymupdf.Rect(R.x0, R.y0 + y0 * R.height, R.x1, R.y0 + y1 * R.height)
    keep = shown * page.derotation_matrix  # unrotated page coordinates
    keep.normalize()
    full = R * page.derotation_matrix
    full.normalize()
    try:
        # Remove only words whose MIDDLE lies outside the kept band, each through
        # a thin strip along its own middle: a redaction removes every character
        # its rectangle touches, and big outside rectangles also took the line
        # whose box merely touched the cut, from BOTH files (review, 6 Dec 2026).
        outside = _outside(full, keep)
        strips = []
        if outside:
            for w in page.get_text("words", clip=full):
                wr = pymupdf.Rect(w[:4]) * page.rotation_matrix * page.derotation_matrix
                c = pymupdf.Point((wr.x0 + wr.x1) / 2, (wr.y0 + wr.y1) / 2)
                if not keep.contains(c):
                    if wr.width >= wr.height:        # horizontal word: thin horizontal strip
                        strips.append(pymupdf.Rect(wr.x0, c.y - 0.25, wr.x1, c.y + 0.25))
                    else:                             # vertical (sideways) word
                        strips.append(pymupdf.Rect(c.x - 0.25, wr.y0, c.x + 0.25, wr.y1))
        if strips:
            _mark_for_removal(page, strips)
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                                  graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                                  text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    except Exception:  # the cut still holds through the CropBox
        log.warning("text outside a part-page cut could not be removed", exc_info=True)
    cb = page.cropbox
    box = pymupdf.Rect(keep.x0 + cb.x0, keep.y0 + cb.y0, keep.x1 + cb.x0, keep.y1 + cb.y0) & cb
    page.set_cropbox(_within(page.mediabox, box))
