"""Windows OCR wrapper: real recognition on text rendered by PyMuPDF.

Skipped as a whole when Windows OCR (or pywinrt, or an English/profile
language pack) is not available on the machine running the tests.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pymupdf
import pytest

from splitplus import ocr

try:
    ocr.engine_language()
except ocr.OcrUnavailable as ex:  # pragma: no cover - depends on the PC
    pytest.skip(f"Windows OCR unavailable: {ex}", allow_module_level=True)

HEADING = "CHAPTER 7 Partnership Accounts"
BODY = [
    "A partnership is the relation between persons who have agreed",
    "to share the profits of a business carried on by all of them.",
    "The partners must keep proper books of account at all times.",
]


@pytest.fixture(scope="module")
def page_pdf(tmp_path_factory):
    path = tmp_path_factory.mktemp("ocr") / "page.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)  # A4 points
    page.insert_text((60, 70), HEADING, fontsize=24, fontname="helv")
    y = 105
    for line in BODY:
        page.insert_text((60, y), line, fontsize=10, fontname="helv")
        y += 16
    doc.save(path)
    doc.close()
    return path


def _render(path, dpi=150) -> np.ndarray:
    with pymupdf.open(path) as doc:
        pix = doc[0].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY,
                                clip=pymupdf.Rect(0, 0, 595, 180))
        return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, : pix.width].copy()


def _norm(s: str) -> str:
    return " ".join(s.lower().split())


def test_reads_heading_and_body(page_pdf):
    res = ocr.ocr_image(_render(page_pdf))
    text = _norm(res.text)
    for w in ("chapter", "7", "partnership", "accounts", "profits", "business"):
        assert w in text.split() or w in text, (w, res.text)
    assert res.language
    assert res.words and all(wd.w > 0 and wd.h > 0 for wd in res.words)


def test_heading_line_is_taller_than_body(page_pdf):
    res = ocr.ocr_image(_render(page_pdf))
    head = next(ln for ln in res.lines if "partnership" in ln.text.lower()
                and "chapter" in ln.text.lower())
    body = [ln for ln in res.lines if ln is not head]
    assert body
    assert head.height > 1.6 * max(ln.height for ln in body), (head.height, [b.height for b in body])
    # heading sits above the body, boxes are in image pixels
    assert head.y < min(b.y for b in body)
    assert 0 <= head.x < res.width and head.y + head.h <= res.height


def test_bgr_input_same_text(page_pdf):
    gray = _render(page_pdf)
    bgr = np.repeat(gray[:, :, None], 3, axis=2)
    assert _norm(ocr.ocr_image(bgr).text) == _norm(ocr.ocr_image(gray).text)


def test_upside_down_gives_little_or_garbage(page_pdf):
    """Documented behaviour: Windows OCR does NOT auto-rotate. A page scanned
    upside down returns few or nonsense words, so the heading is not found.
    Callers that may meet rotated scans must detect orientation themselves."""
    upside = np.rot90(_render(page_pdf), 2).copy()
    text = _norm(ocr.ocr_image(upside).text)
    assert "partnership" not in text and "chapter" not in text


def test_empty_image_gives_empty_result():
    blank = np.full((200, 600), 255, np.uint8)
    res = ocr.ocr_image(blank)
    assert not res and res.lines == () and res.text == ""
    assert (res.width, res.height) == (600, 200)


def test_zero_size_image():
    res = ocr.ocr_image(np.zeros((0, 10), np.uint8))
    assert not res


def test_rejects_non_uint8():
    with pytest.raises(ValueError):
        ocr.ocr_image(np.zeros((10, 10), np.float32))


def test_page_strip(page_pdf):
    with pymupdf.open(page_pdf) as doc:
        res = ocr.ocr_page_strip(doc[0], top_fraction=0.15, dpi=150)
    assert res.dpi == 150.0
    assert res.height == pytest.approx(842 * 0.15 * 150 / 72, abs=2)
    assert "partnership" in _norm(res.text)


def test_oversized_image_is_shrunk_and_boxes_scaled_back(page_pdf):
    limit = ocr.max_image_dimension()
    strip = _render(page_pdf)
    tall = np.full((limit + 2000, strip.shape[1]), 255, np.uint8)
    tall[: strip.shape[0]] = strip
    res = ocr.ocr_image(tall)
    assert (res.width, res.height) == (strip.shape[1], limit + 2000)
    head = next(ln for ln in res.lines if "partnership" in ln.text.lower())
    ref = next(ln for ln in ocr.ocr_image(strip).lines if "partnership" in ln.text.lower())
    assert head.y == pytest.approx(ref.y, abs=6)


def test_parallel_worker_threads_agree(page_pdf):
    img = _render(page_pdf)
    expected = _norm(ocr.ocr_image(img).text)
    with ThreadPoolExecutor(4) as ex:
        texts = list(ex.map(lambda _: _norm(ocr.ocr_image(img).text), range(8)))
    assert all(t == expected for t in texts)


def test_unknown_language_is_plain_error():
    with pytest.raises(ocr.OcrUnavailable, match="language pack"):
        ocr.ocr_image(np.full((50, 50), 255, np.uint8), lang="xx-XX")
