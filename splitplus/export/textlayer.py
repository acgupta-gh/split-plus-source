"""Searchable text for scanned pages: Windows OCR words written as invisible
text exactly over the printed words, so Ctrl+F and copy work while the page
looks the same.

Why not PyMuPDF's insert_text per word: measured on a 327-page picture-only book, that added 88 KB a
page (a full text block per word) and TextWriter embedded a 33 KB font. Here
each page gets ONE small content stream (about 25 bytes a word before
compression) using the standard Helvetica font, which PDF readers have built
in, so no font is embedded.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pymupdf

OCR_DPI = 200
FONT_NAME = "helv"            # resource name; PyMuPDF maps it to Helvetica, WinAnsi
_helv = pymupdf.Font("helv")
_MAP = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-",
                      "—": "-", "−": "-", "₹": "Rs", "•": "-", "ﬁ": "fi",
                      "ﬂ": "fl"})


@dataclass(frozen=True)
class Word:
    """A word as fractions (0-1) of the upright page."""
    text: str
    x0: float
    y0: float
    x1: float
    y1: float


def needs_text(doc: pymupdf.Document, page_no: int) -> bool:
    """A scanned picture page with no text layer of its own. (A damaged page that cannot be asked: no.)"""
    try:
        page = doc[page_no - 1]
        if page.get_text("text").strip():
            return False
        area = abs(page.rect)
        return any(abs(pymupdf.Rect(i["bbox"]) & page.rect) >= 0.5 * area for i in page.get_image_info())
    except Exception:  # noqa: BLE001
        return False


def ocr_words(page: pymupdf.Page, rotate: int = 0, dpi: int = OCR_DPI, tilt: float = 0.0) -> list[Word]:
    """Windows OCR of the page as it will be shown (after a rotate fix, and his hand
    straightening `tilt`, degrees anticlockwise: the words then sit where the straightened
    picture shows them)."""
    from .. import ocr

    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, : pix.width]
    if rotate % 360:
        img = np.rot90(img, k=-(rotate % 360) // 90)
    img = np.ascontiguousarray(img)
    if tilt:
        from ..quality.clean import turn_by
        img = turn_by(img, tilt)
    H, W = img.shape
    res = ocr.ocr_image(img)
    out = []
    for w in res.words:
        if w.text.strip():
            out.append(Word(w.text, w.x / W, w.y / H, (w.x + w.w) / W, (w.y + w.h) / H))
    return out


def _clean(text: str) -> str:
    text = text.translate(_MAP)
    return "".join(c for c in text if 32 <= ord(c) < 127 or 160 <= ord(c) < 256)


def _pdf_string(text: str) -> bytes:
    raw = text.encode("latin-1", "replace")
    return b"(" + raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def add_invisible_text(page: pymupdf.Page, words: list[Word], y0: float = 0.0, y1: float = 1.0) -> int:
    """Write words as invisible text on page. The page shows the band y0..y1
    of the upright source page (0..1 = all of it). Returns words written."""
    R = page.rect                                    # as shown
    span = max(1e-6, y1 - y0)
    # shown coordinates -> PDF user space (unrotated, y upwards)
    # (PyMuPDF 1.28's transformation_matrix drops the CropBox offset on a
    # rotated page, so it is read with the rotation briefly set to 0)
    rot = page.rotation
    if rot:
        page.set_rotation(0)
        to_pdf = ~page.transformation_matrix
        page.set_rotation(rot)
    else:
        to_pdf = ~page.transformation_matrix
    T = page.derotation_matrix * to_pdf

    def lin(x: float, y: float) -> tuple[float, float]:
        return x * T.a + y * T.c, x * T.b + y * T.d

    ops: list[bytes] = []
    for w in words:
        if w.y1 <= y0 or w.y0 >= y1:
            continue
        txt = _clean(w.text)
        if not txt.strip():
            continue
        x = R.x0 + w.x0 * R.width
        top = R.y0 + (w.y0 - y0) / span * R.height
        h = (w.y1 - w.y0) / span * R.height
        bw = (w.x1 - w.x0) * R.width
        if h <= 0.5 or bw <= 0.5:
            continue
        fs = h
        natural = _helv.text_length(txt, fs)
        sx = min(5.0, max(0.2, bw / natural)) if natural > 0 else 1.0
        a, b = lin(fs * sx, 0)
        c, d = lin(0, -fs)
        o = pymupdf.Point(x, top + 0.8 * h) * T
        ops.append(b"%.3f %.3f %.3f %.3f %.2f %.2f Tm " % (a, b, c, d, o.x, o.y) + _pdf_string(txt) + b" Tj\n")
    if not ops:
        return 0
    page.insert_font(fontname=FONT_NAME)          # Helvetica, not embedded; reused per document
    if not page.is_wrapped:
        page.wrap_contents()                      # the page's own drawing cannot shift our text
    doc = page.parent
    stream = b"q BT 3 Tr /" + FONT_NAME.encode() + b" 1 Tf\n" + b"".join(ops) + b"ET Q\n"
    x = doc.get_new_xref()
    doc.update_object(x, "<<>>")
    doc.update_stream(x, stream, compress=True)
    conts = page.get_contents() + [x]
    doc.xref_set_key(page.xref, "Contents", "[" + " ".join(f"{c} 0 R" for c in conts) + "]")
    return len(ops)
