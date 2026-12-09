"""Turning pages (2.4 stage 1): what the screen shows is what the export writes.

His report (9 Dec 2026): a page he turned came out wrong. Cause found: the
page pictures on the main screen ignored every turn, so a turn looked like
nothing happened (he pressed again: turns add up), and a page the app had
already turned still looked sideways (his turn went on top of it).

1. The export grid: 4 angles x (text page, scanned page, page with its own
   /Rotate, page cut part-way down) x two presets: each exported page must
   look like the screen's picture of it turned that way (the same renderer
   the window uses, image://pages ... ?rot=N).
2. The window: every page picture shows the turns in force, the app's and his.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import numpy as np  # noqa: E402
import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6.QtCore import QObject, QSize  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.export import ExportOptions, export_book  # noqa: E402
from splitplus.export.options import Preset  # noqa: E402
from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.models import BookPlan, FixKind, PageFix, Section  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from splitplus.ui.models import PageProvider  # noqa: E402
from tests.test_ui_wiring import _sure_book, make_backend, own_appdata, qapp  # noqa: E402,F401

SIDE = 48


def _draw(page: pymupdf.Page) -> None:
    """Content that looks different every way round: a block top-left, a bar down the right."""
    r = page.rect
    page.draw_rect(pymupdf.Rect(30, 30, 30 + r.width * 0.35, 30 + r.height * 0.18), color=(0, 0, 0), fill=(0, 0, 0))
    page.draw_rect(pymupdf.Rect(r.width - 60, r.height * 0.35, r.width - 35, r.height - 40),
                   color=(0, 0, 0), fill=(0.3, 0.3, 0.3))
    for i in range(6):
        page.insert_text((40, r.height * 0.3 + i * 22), f"Line {i + 1} of the worked example", fontsize=12)


def _book(path):
    """p1 text, p2 picture-only scan, p3 text with its own /Rotate 90, p4 text (cut half-way), p5 text."""
    doc = pymupdf.open()
    for _ in range(5):
        _draw(doc.new_page(width=420, height=595))
    # p2: replace with a picture of itself (a scan, no text layer)
    pix = doc[1].get_pixmap(dpi=100)
    doc.delete_page(1)
    p = doc.new_page(1, width=420, height=595)
    p.insert_image(p.rect, pixmap=pix)
    doc[2].set_rotation(90)
    doc.save(str(path))
    doc.close()
    return path


def _preview(provider, page: int, rot: int) -> np.ndarray:
    img = provider.requestImage(f"1/{page}" + (f"?rot={rot}" if rot else ""), QSize(), QSize(0, 400))
    img = img.convertToFormat(img.Format.Format_Grayscale8)
    a = np.frombuffer(img.constBits(), dtype=np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width()]
    return a.copy()


def _shot(page: pymupdf.Page) -> np.ndarray:
    pix = page.get_pixmap(dpi=60, colorspace=pymupdf.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy()


def _small(a: np.ndarray) -> np.ndarray:
    return np.asarray(Image.fromarray(a).resize((SIDE, SIDE), Image.BILINEAR), dtype=np.float32)


def _band(a: np.ndarray, y0: float, y1: float) -> np.ndarray:
    h = a.shape[0]
    return a[int(round(y0 * h)):int(round(y1 * h))]


def _closest_turn(out: np.ndarray, provider, page: int, band=(0.0, 1.0)) -> int:
    """Which way round of the screen's picture the exported page looks like."""
    o = _small(out)
    err = {r: float(np.mean((o - _small(_band(_preview(provider, page, r), *band))) ** 2)) for r in (0, 90, 180, 270)}
    return min(err, key=err.get)


@pytest.mark.parametrize("preset", [Preset.HIGH_CRISP, Preset.LOSSLESS])
@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_exported_page_looks_like_the_turned_picture(qapp, tmp_path, angle, preset):  # noqa: F811
    src = _book(tmp_path / "book.pdf")
    plan = BookPlan(str(src), fingerprint(src), 5, sections=[
        Section(1, 1, title="Text", number="1"),
        Section(2, 2, title="Scan", number="2"),
        Section(3, 3, title="Own rotate", number="3"),
        Section(4, 4, title="Cut top", number="4", end_y=0.5),
        Section(4, 5, title="Cut bottom", number="5", start_y=0.5),
    ])
    if angle:
        plan.fixes = [PageFix(p, FixKind.ROTATE, angle, "test", True) for p in (1, 2, 3, 4)]
    res = export_book(plan, src, tmp_path / "out",
                      ExportOptions(preset=preset, index_file=False, bookmarks=False))
    assert res.ok, res.message

    class _NoBooks:
        def entry_by_uid(self, uid):
            return None
    prov = PageProvider(_NoBooks())
    prov._paths[1] = str(src)
    files = {f.title: f for f in res.files}
    for title, page in (("Text", 1), ("Scan", 2), ("Own rotate", 3)):
        with pymupdf.open(files[title].path) as d:
            assert _closest_turn(_shot(d[0]), prov, page) == angle, (title, angle, preset)
    for title, band in (("Cut top", (0.0, 0.5)), ("Cut bottom", (0.5, 1.0))):
        with pymupdf.open(files[title].path) as d:
            assert _closest_turn(_shot(d[0]), prov, 4, band) == angle, (title, angle, preset)
    for title in ("Text", "Scan", "Own rotate", "Cut top"):
        assert files[title].rotated_pages == ([] if not angle else [files[title].source_ranges[0][0]])


def test_every_page_picture_shows_the_turns_in_force(qapp, make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        e = _sure_book(b, tmp_path / "book.pdf")
        # the app turned page 1 by itself (a sideways scan it was sure of)
        e.plan.fixes.append(PageFix(1, FixKind.ROTATE, 90, "Turned a quarter turn clockwise", True))
        b._refresh_plan()
        b.selectSection(0)
        QTest.qWait(100)
        pic = win.findChild(QObject, "startPageFieldPicture")
        assert b.pageTurns == {"1": 90}
        assert pic.property("page") == 1 and pic.property("turn") == 90     # he sees it turned already
        b.selectPage(1)
        b.turnPage(90)                                  # one more quarter: upside down, and he SEES that
        QTest.qWait(50)
        assert b.pageTurns == {"1": 180} and pic.property("turn") == 180
        b.turnPage(180)                                 # back to as scanned
        QTest.qWait(50)
        assert b.pageTurns == {} and pic.property("turn") == 0
        b.turnPage(270)                                 # turn left
        QTest.qWait(50)
        assert b.pageTurns == {"1": 270} and pic.property("turn") == 270
        fix = next(f for f in e.plan.fixes if f.page == 1)
        b.undoFix(e.plan.fixes.index(fix))              # undone under Fixed for you
        QTest.qWait(50)
        assert b.pageTurns == {} and pic.property("turn") == 0
    finally:
        engine.deleteLater()
