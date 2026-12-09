"""A part line on a page the export straightens (2.4, his pick 9 Dec 2026).

Cleaning straightens a tilted scan, which moves its printed lines. The parts editor
therefore measures the white gaps of a cleaned page on the cleaned picture, and the
export puts every cut on such a page in a white row of the picture it has just made.
Without either, a line placed between two tilted lines of text cuts through one of
them once the page is straight: half a line in each part file.
"""
from __future__ import annotations

from types import SimpleNamespace

import cv2
import numpy as np
import pymupdf
import pytest

from splitplus.export import ExportOptions, Preset, export_book
from splitplus.fingerprint import fingerprint
from splitplus.models import BookPlan, FixKind, PageFix, Section, SectionKind, SubKind, SubSection
from splitplus.subsections import cutline
from splitplus.subsections.pagelines import render_gray
from splitplus.ui.models import rgb_cleaner
from splitplus.ui.partsvm import PartsEditor
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: F401,E402

TILTED = 2                    # the tilted page (1-based)
PAGES = 4
W, H = 1240, 1754             # A4 at 150 dpi


def _text_page(tilt: float) -> np.ndarray:
    img = np.full((H, W, 3), 255, np.uint8)
    # the text block sits off the page's middle (a wide binding margin): straightening
    # turns the page about its middle, so the block's lines move up or down as well
    for i in range(22):
        y = 170 + i * 54
        cv2.putText(img, f"Line {i + 1:02d} words", (900, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.05, (0, 0, 0), 2, cv2.LINE_AA)
    if tilt:
        m = cv2.getRotationMatrix2D((W / 2, H / 2), tilt, 1.0)
        img = cv2.warpAffine(img, m, (W, H), flags=cv2.INTER_LINEAR, borderValue=(255, 255, 255))
    return img


@pytest.fixture(scope="module")
def book(tmp_path_factory):
    path = tmp_path_factory.mktemp("deskew") / "Tilted.pdf"
    doc = pymupdf.open()
    for k in range(1, PAGES + 1):
        img = _text_page(3.0 if k == TILTED else 0.0)
        ok, png = cv2.imencode(".png", img)
        assert ok
        page = doc.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=png.tobytes())
    doc.save(path)
    doc.close()
    return path


def _cleaned(book) -> np.ndarray:
    with pymupdf.open(book) as d:
        pix = d[TILTED - 1].get_pixmap(dpi=100, alpha=False)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)
    return cv2.cvtColor(np.asarray(rgb_cleaner(np.ascontiguousarray(img))), cv2.COLOR_RGB2GRAY)


def test_cleaning_really_straightens_the_test_page(book):
    """The premise (else the tests below prove nothing): gaps measured on the page as
    scanned put lines on print once the page is straightened."""
    with pymupdf.open(book) as d:
        raw = cutline.page_gaps(d[TILTED - 1])
        clean = cutline.page_gaps(d[TILTED - 1], clean=rgb_cleaner)
    assert len(clean.gaps) >= 15, clean.gaps
    dark = (_cleaned(book) < 140).sum(axis=1)
    on_print = [g for g in raw.gaps if dark[int((g[0] + g[1]) / 2 * len(dark))] > 0]
    assert len(on_print) >= len(raw.gaps) // 2, (raw.gaps, on_print)


def test_the_gaps_of_a_cleaned_page_are_white_on_the_cleaned_picture(book):
    img = _cleaned(book)
    dark = (img < 140).sum(axis=1)
    with pymupdf.open(book) as d:
        g = cutline.page_gaps(d[TILTED - 1], clean=rgb_cleaner)
    for a, b in g.gaps:
        r = int((a + b) / 2 * len(dark))
        assert dark[r] == 0, f"gap {a:.3f}-{b:.3f}: row {r} has {dark[r]} dark pixels"


def _editor(book, fixes):
    entry = SimpleNamespace(has_plan=True, plan=SimpleNamespace(pdf_path=str(book), fixes=fixes))
    ed = PartsEditor.__new__(PartsEditor)
    ed._b = SimpleNamespace(_entry=lambda: entry, _turn_map=lambda: {})
    import threading
    ed._lock, ed._gaps = threading.Lock(), {}
    return ed


def test_the_editor_measures_a_cleaned_page_on_the_cleaned_picture(book):
    with pymupdf.open(book) as d:
        want = cutline.page_gaps(d[TILTED - 1], clean=rgb_cleaner)
        raw = cutline.page_gaps(d[TILTED - 1])
    ed = _editor(book, [PageFix(TILTED, FixKind.CLEAN, reason="tilted")])
    assert ed.gaps(TILTED).gaps == want.gaps
    # an undone clean is not a clean: the page goes out as scanned, measured as scanned
    ed = _editor(book, [PageFix(TILTED, FixKind.CLEAN, applied=False)])
    assert ed.gaps(TILTED).gaps == raw.gaps


def _plan(book, y):
    sub = SubSection(TILTED, y, SubKind.EXERCISES, "Exercise", short="Exercise", by_hand=True)
    plan = BookPlan(str(book), fingerprint(book), PAGES, sections=[
        Section(1, PAGES, SectionKind.CHAPTER, "Motion", "1", subsections=[sub])])
    plan.fixes = [PageFix(TILTED, FixKind.CLEAN, reason="tilted")]
    return plan


def _seam(book, tmp_path, y, preset):
    r = export_book(_plan(book, y), book, tmp_path / "o", ExportOptions(preset=preset), cleaner=rgb_cleaner)
    assert r.ok, r.message
    parts = [f for f in r.files if f.kind == "subsection"]
    assert len(parts) == 2, [f.name for f in r.files]
    bd = tmp_path / "o" / "Tilted"
    with pymupdf.open(bd / parts[0].name) as a, pymupdf.open(bd / parts[1].name) as b, \
            pymupdf.open(book) as src:
        pa, pb = a[a.page_count - 1], b[0]
        assert pa.rect.height + pb.rect.height == pytest.approx(src[TILTED - 1].rect.height, abs=1.5)
        ia, ib = render_gray(pa, 100), render_gray(pb, 100)
    return int((ia[-2:] < 140).sum()), int((ib[:2] < 140).sum())


@pytest.mark.parametrize("preset", [Preset.LOSSLESS, Preset.HIGH_CRISP])
def test_a_line_from_the_editor_cuts_a_cleaned_page_in_white(book, tmp_path, preset):
    with pymupdf.open(book) as d:
        y, _ = cutline.snap(cutline.page_gaps(d[TILTED - 1], clean=rgb_cleaner), 0.5)
    assert y is not None and 0 < y < 1
    assert _seam(book, tmp_path, y, preset) == (0, 0)


def _printed_row(book) -> float:
    img = _cleaned(book)
    dark = (img < 140).sum(axis=1)
    rows = np.nonzero(dark > 20)[0]
    return int(rows[np.argmin(np.abs(rows - len(dark) // 2))]) / len(dark)   # a printed row near the middle


def test_a_line_on_print_of_the_cleaned_page_is_refused(book, tmp_path):
    """Measured on the cleaned picture, as the editor measures it: a line on print there is
    refused (nothing written), as on any other page."""
    r = export_book(_plan(book, _printed_row(book)), book, tmp_path / "o", ExportOptions(), cleaner=rgb_cleaner)
    assert not r.ok and "cuts through printed text" in r.message
    assert not (tmp_path / "o" / "Tilted").exists() or not any((tmp_path / "o" / "Tilted").rglob("*.pdf"))


def test_the_export_settles_a_cut_in_the_picture_it_has_made(book):
    """The picture the export makes (its own resolution) can differ a little from the
    editor's measure: a cut that lands on print there goes to the nearest white row, the
    same row for the part above and the part below."""
    from splitplus.export import PRESETS, pages
    y = _printed_row(book)
    fx = pages.PageFixes(clean=True)
    with pymupdf.open(book) as d:
        top = pages.prepare(d, TILTED, fx, PRESETS[Preset.LOSSLESS], rgb_cleaner, False, 0.0, y)
        bottom = pages.prepare(d, TILTED, fx, PRESETS[Preset.LOSSLESS], rgb_cleaner, False, y, 1.0)
    assert top.y1 == bottom.y0 != y
    for it, rows in ((top, slice(-2, None)), (bottom, slice(0, 2))):
        img = cv2.imdecode(np.frombuffer(it.image, np.uint8), cv2.IMREAD_GRAYSCALE)
        assert int((img[rows] < 140).sum()) == 0


def test_settle_cut_keeps_white_rows_and_the_ends():
    img = np.full((1000, 800), 255, np.uint8)
    img[400:430, 100:700] = 0                                   # one printed line
    img[200:230, 100:700] = 0
    img[600:630, 100:700] = 0
    assert cutline.settle_cut(img, 0.3) == 0.3                  # white: kept as it is
    assert cutline.settle_cut(img, 0.0) == 0.0 and cutline.settle_cut(img, 1.0) == 1.0
    moved = cutline.settle_cut(img, 0.405)                      # on the line: to a gap beside it
    assert not 0.40 <= moved <= 0.43
    assert abs(moved - 0.405) <= cutline.REACH + 0.09


def test_the_page_picture_of_a_cleaned_page_is_straightened(book):
    """The parts editor shows a cleaned page as the export makes it (straightened): the
    picture's white rows are where the editor measures its gaps."""
    from PySide6.QtCore import QSize
    from splitplus.ui.models import PageProvider
    entry = SimpleNamespace(plan=SimpleNamespace(pdf_path=str(book)))
    prov = PageProvider(SimpleNamespace(entry_by_uid=lambda uid: entry))

    def white_rows(img_id):
        q = prov.requestImage(img_id, QSize(), QSize(0, 1170)).convertToFormat(
            __import__("PySide6.QtGui", fromlist=["QImage"]).QImage.Format.Format_Grayscale8)
        a = np.frombuffer(q.constBits(), np.uint8, count=q.bytesPerLine() * q.height()).reshape(q.height(), -1)
        a = a[:, : q.width()]
        body = a[int(0.15 * len(a)): int(0.8 * len(a)), int(0.05 * a.shape[1]): int(0.95 * a.shape[1])]
        return int(((body < 140).sum(axis=1) == 0).sum()), len(body)
    raw, n = white_rows(f"1/{TILTED}")
    clean, _ = white_rows(f"1/{TILTED}?clean=1")
    assert clean > raw + 0.08 * n, (raw, clean, n)        # straight lines leave wide white rows
    turned = prov.requestImage(f"1/{TILTED}?rot=90&clean=1", QSize(), QSize(0, 600))
    assert turned.width() > turned.height()               # turned first, then cleaned, as the export


def test_the_parts_editor_asks_for_the_cleaned_picture(qapp, make_backend, tmp_path):  # noqa: F811
    from PySide6.QtCore import QObject
    from PySide6.QtTest import QTest
    from splitplus.ui.app import create_engine
    from tests.test_ui_wiring import _sure_book
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    e = _sure_book(b, tmp_path / "a.pdf")
    p = e.plan.sections[0].start_page
    fix = PageFix(p, FixKind.CLEAN, reason="tilted")
    e.plan.fixes.append(fix)
    b._refresh_plan()
    b.selectSection(0)
    b.partsVm.openFor(0)
    QTest.qWait(400)

    def find(item, name):
        for c in item.childItems():
            if c.objectName() == name:
                return c
            hit = find(c, name)
            if hit is not None:
                return hit
        return None

    def source():
        item = find(win.contentItem(), f"partsPage{p}")
        img = find(item, "pagePictureImage") if item is not None else None
        return img.property("source").toString() if img is not None else None
    assert source() is not None and source().endswith("?clean=1"), source()
    fix.applied = False                                   # undone: shown as scanned again
    b._refresh_plan()
    QTest.qWait(100)
    assert source() is not None and "clean" not in source(), source()
