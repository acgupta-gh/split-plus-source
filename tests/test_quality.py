"""Page quality: generated pages with known faults, checked end to end.

Pages are built inside tmp_path with PyMuPDF and OpenCV: a text page is
rendered to a picture, then turned / darkened / tilted / bordered and put
into a picture-only PDF, the way a scanner would deliver it.
"""
import threading

import cv2
import numpy as np
import pymupdf
import pytest

from splitplus.models import FixKind
from splitplus.quality import clean_page, inspect_book
from splitplus.quality import measure as M
from splitplus.quality.page import analyse_image

A4 = pymupdf.paper_rect("a4")
DPI = 150

SENTENCES = [
    "The trial balance is prepared to check the arithmetical accuracy of the ledger accounts.",
    "Depreciation is the gradual and permanent decrease in the value of a fixed asset.",
    "A bank reconciliation statement explains the difference between the two balances.",
    "Goods sold on credit to the firm of Kapoor and Brothers were debited to their account.",
    "The journal is the book of original entry in which transactions are first recorded.",
    "Outstanding expenses are shown on the liabilities side of the balance sheet.",
    "Find the profit or loss on the sale of the old machinery at the end of the year.",
    "Which of the following items would be shown in the trading account of a business?",
]


def _text(n_lines: int = 40) -> str:
    return " ".join(SENTENCES[i % len(SENTENCES)] for i in range(n_lines // 2 + 6))


def text_picture(lines: int = 40, page_number: bool = True) -> np.ndarray:
    """A gray picture of an upright A4 text page at 150 dpi."""
    doc = pymupdf.open()
    page = doc.new_page(width=A4.width, height=A4.height)
    page.insert_textbox(pymupdf.Rect(60, 70, A4.width - 60, A4.height - 80), _text(lines),
                        fontsize=11, fontname="tiro", lineheight=1.25)
    if page_number:
        page.insert_text((A4.width / 2 - 6, A4.height - 40), "17", fontsize=10, fontname="tiro")
    pix = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).copy()


def blank_picture() -> np.ndarray:
    h, w = int(A4.height / 72 * DPI), int(A4.width / 72 * DPI)
    return np.full((h, w), 250, np.uint8)


def number_only_picture() -> np.ndarray:
    img = blank_picture()
    h, w = img.shape
    cv2.putText(img, "24", (w // 2 - 15, h - 60), cv2.FONT_HERSHEY_SIMPLEX, 0.8, 20, 2)
    return img


def heading_only_picture() -> np.ndarray:
    img = blank_picture()
    h, w = img.shape
    cv2.putText(img, "Chapter 5", (w // 2 - 120, h // 2), cv2.FONT_HERSHEY_TRIPLEX, 1.6, 10, 2)
    return img


def tilt(img: np.ndarray, deg: float) -> np.ndarray:
    h, w = img.shape[:2]
    mat = cv2.getRotationMatrix2D((w / 2, h / 2), -deg, 1.0)   # clockwise tilt by deg
    return cv2.warpAffine(img, mat, (w, h), borderValue=255)


def darken(img: np.ndarray) -> np.ndarray:
    """Grey paper and grey ink: a poor photocopy."""
    return (img.astype(np.float32) * 0.45 + 85).astype(np.uint8)


def black_border(img: np.ndarray) -> np.ndarray:
    """Scanner lid showing along the left and top edges; the sheet sat a
    little crooked, so the black wedges from thick to thin."""
    out = img.copy()
    h, w = out.shape[:2]
    for y in range(h):
        out[y, : int(50 - 25 * y / h)] = 15
    for x in range(w):
        out[: int(34 - 16 * x / w), x] = 15
    return out


def spread_picture() -> np.ndarray:
    a = text_picture()
    gap = np.full((a.shape[0], 60), 255, np.uint8)
    return np.hstack([a, gap, a])


def picture_pdf(path, pictures) -> str:
    doc = pymupdf.open()
    for img in pictures:
        h, w = img.shape[:2]
        page = doc.new_page(width=w / DPI * 72, height=h / DPI * 72)
        ok, png = cv2.imencode(".png", img)
        page.insert_image(page.rect, stream=png.tobytes())
    doc.save(str(path))
    return str(path)


@pytest.fixture(scope="module")
def upright():
    return text_picture()


# ------------------------------------------------------------- measurements

@pytest.mark.parametrize("code,fix", [
    (None, 0),
    (cv2.ROTATE_90_COUNTERCLOCKWISE, 90),   # picture turned anticlockwise -> turn it clockwise
    (cv2.ROTATE_180, 180),
    (cv2.ROTATE_90_CLOCKWISE, 270),
])
def test_orientation_of_turned_text_page(upright, code, fix):
    img = upright if code is None else cv2.rotate(upright, code)
    m = analyse_image(img, DPI)
    assert m.image_rotation == fix
    assert m.image_rotation_conf >= 0.6


def test_skew_is_measured(upright):
    m = analyse_image(tilt(upright, 2.0), DPI)
    assert abs(abs(m.skew_deg) - 2.0) <= 0.3
    assert m.image_rotation == 0


def test_blank_and_page_number_only_and_heading():
    b = analyse_image(blank_picture(), DPI)
    assert b.clusters == 0 and b.ink == 0
    n = analyse_image(number_only_picture(), DPI)
    assert n.small_mark_only
    h = analyse_image(heading_only_picture(), DPI)
    assert not h.small_mark_only and h.clusters >= 1


def test_dark_border_found_and_header_bar_ignored(upright):
    m = analyse_image(black_border(upright), DPI)
    assert m.border > 0.01 and "left" in m.border_sides
    # a printed dark header band with white words in it is NOT a scanner border
    bar = upright.copy()
    bar[:90, :] = 30
    cv2.putText(bar, "UNIT 1: NATIONAL INCOME", (200, 65), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 255, 4)
    assert analyse_image(bar, DPI).border == 0
    # nor is a plain, perfectly even dark band printed along the foot of the page
    band = upright.copy()
    band[-70:, :] = 25
    assert analyse_image(band, DPI).border == 0


def test_spread_detected():
    assert analyse_image(spread_picture(), DPI).spread


# ------------------------------------------------------------- clean_page

def test_clean_page_keeps_shape_and_type_and_lifts_contrast(upright):
    dark = darken(upright)
    for img in (dark, cv2.cvtColor(dark, cv2.COLOR_GRAY2BGR)):
        out = clean_page(img)
        assert out.shape == img.shape and out.dtype == np.uint8
        g_in, g_out = M.to_gray(img), M.to_gray(out)
        span_in = np.percentile(g_in, 95) - np.percentile(g_in, 1)
        span_out = np.percentile(g_out, 95) - np.percentile(g_out, 1)
        assert span_out > span_in * 1.5


def test_clean_page_straightens_and_whitens_border(upright):
    out = clean_page(tilt(upright, 2.0))
    m = analyse_image(out, DPI)
    assert abs(m.skew_deg) <= 0.3
    out = clean_page(black_border(upright))
    assert out.shape == upright.shape
    assert out[:, :40].mean() > 200 and out[:25, :].mean() > 200
    # the text itself is untouched
    assert abs(float(out[300:1500, 200:1000].mean()) - float(upright[300:1500, 200:1000].mean())) < 3


def test_clean_page_does_not_crop_or_harm_a_clean_page(upright):
    out = clean_page(upright)
    assert out.shape == upright.shape
    assert np.abs(out.astype(int) - upright.astype(int)).mean() < 2


# ------------------------------------------------------------- whole book

@pytest.fixture(scope="module")
def book(tmp_path_factory, upright):
    pics = [
        upright,                                        # 1 fine
        cv2.rotate(upright, cv2.ROTATE_180),            # 2 upside down
        cv2.rotate(upright, cv2.ROTATE_90_CLOCKWISE),   # 3 sideways
        blank_picture(),                                # 4 blank
        number_only_picture(),                          # 5 page number only
        heading_only_picture(),                         # 6 one heading: keep
        tilt(upright, 2.0),                             # 7 tilted
        darken(upright),                                # 8 grey photocopy
        black_border(upright),                          # 9 scanner edge
        upright, upright, upright, upright, upright,    # 10-14 fine
    ]
    return picture_pdf(tmp_path_factory.mktemp("q") / "book.pdf", pics)


def _fixes(report):
    return {(f.page, f.kind): f for f in report.fixes}


def test_inspect_book_end_to_end(book):
    seen = []
    # audit=False: this book is built from copies of one page, which the scan
    # audit rightly calls duplicates (tests/test_quality_audit.py covers it)
    r = inspect_book(book, progress=lambda d, t: seen.append((d, t)), workers=2, audit=False)
    assert not r.cancelled and r.page_count == 14 and len(r.pages) == 14
    assert seen and seen[-1] == (14, 14)
    f = _fixes(r)
    assert f[(2, FixKind.ROTATE)].rotate_degrees == 180
    assert f[(3, FixKind.ROTATE)].rotate_degrees == 270
    assert (4, FixKind.DROP_BLANK) in f and (5, FixKind.DROP_BLANK) in f
    assert (6, FixKind.DROP_BLANK) not in f
    assert (7, FixKind.CLEAN) in f and "tilted" in f[(7, FixKind.CLEAN)].reason
    assert (8, FixKind.CLEAN) in f and (9, FixKind.CLEAN) in f
    for p in (1, 10, 11, 12, 13, 14):
        assert not any(k[0] == p for k in f), f"page {p} should be left alone"
    assert r.needs_you == []
    assert r.fixes_by_kind() == {"rotate": 2, "drop_blank": 2, "clean": 3}
    # in-process path gives the same decisions
    r1 = inspect_book(book, workers=1, audit=False)
    assert [(x.page, x.kind, x.rotate_degrees) for x in r1.fixes] == [(x.page, x.kind, x.rotate_degrees) for x in r.fixes]


def test_cancel_is_a_normal_outcome(book):
    stop = threading.Event()
    r = inspect_book(book, progress=lambda d, t: stop.set(), cancel=stop, workers=2)
    assert r.cancelled and len(r.pages) < 14
    r0 = inspect_book(book, cancel=lambda: True, workers=1)
    assert r0.cancelled and r0.pages == [] and r0.fixes == []


def test_orientation_hint_is_asked_and_can_overrule(tmp_path, upright):
    path = picture_pdf(tmp_path / "h.pdf", [cv2.rotate(upright, cv2.ROTATE_180), upright])
    asked = []

    def hint(img):
        asked.append(img.shape)
        return (0, 0.95)      # "OCR says it reads fine as it is"

    r = inspect_book(path, workers=1, orientation_hint=hint)
    assert len(asked) == 1                      # only the doubtful/changed page
    assert not any(f.kind == FixKind.ROTATE for f in r.fixes)
    r = inspect_book(path, workers=1, orientation_hint=lambda img: None)
    assert any(f.kind == FixKind.ROTATE and f.page == 1 for f in r.fixes)


def test_text_layer_pages(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_textbox(pymupdf.Rect(60, 70, 530, 780), _text(), fontsize=11, fontname="tiro")
    p = doc.new_page()      # digital page printed upside down
    p.insert_textbox(pymupdf.Rect(60, 70, 530, 780), _text(), fontsize=11, fontname="tiro", rotate=180)
    p = doc.new_page()
    p.insert_text((180, 420), "This page is intentionally left blank", fontsize=12)
    path = tmp_path / "t.pdf"
    doc.save(str(path))
    r = inspect_book(path, workers=1, audit=False)   # pages 1-2 share their text
    f = _fixes(r)
    assert (1, FixKind.ROTATE) not in f
    assert f[(2, FixKind.ROTATE)].rotate_degrees == 180 and "own text" in f[(2, FixKind.ROTATE)].reason
    assert (3, FixKind.DROP_BLANK) in f
    assert not any(k[1] == FixKind.CLEAN for k in f)     # never repaint real text pages
    assert r.needs_you == []


def test_report_is_plain_json(book):
    import json
    r = inspect_book(book, workers=1)
    d = json.loads(json.dumps(r.to_dict()))
    assert d["fixes"][0]["kind"] in ("rotate", "drop_blank", "clean")


def test_no_workers_falls_back_to_this_process(book, monkeypatch):
    from splitplus.quality import book as B

    def boom(*a, **k):
        raise OSError("no processes allowed here")

    monkeypatch.setattr(B, "ProcessPoolExecutor", boom)
    r = inspect_book(book, workers=3)
    assert not r.cancelled and len(r.pages) == 14
    assert (2, FixKind.ROTATE) in _fixes(r)
