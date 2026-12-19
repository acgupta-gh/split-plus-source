"""2.10 (d): "Straighten by hand…" for a page tilted too much for Split+ to straighten by itself.

He sets the angle in a dialog (the page turned live, a grid to judge by); the tilt is kept in
his page edits (PageEdits.tilt, degrees anticlockwise), applied ONLY in the exported files
(the page goes out as a picture, turned about its middle, the corners paper-coloured), saved
with the export record and put back when the book is opened again. Straighten / No tilt are
one Ctrl+Z step each; Cancel and Esc change nothing. A made-up book; off-screen throughout.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import hashlib  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pymupdf  # noqa: E402
import pytest  # noqa: E402

from splitplus.export import MANIFEST_NAME, ExportOptions, Preset, export_book  # noqa: E402
from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.library import corrections, learned  # noqa: E402
from splitplus.models import BookPlan, Certainty, Section, SectionKind  # noqa: E402
from splitplus.pageedits import PageEdits, Source  # noqa: E402
from splitplus.quality import measure as M  # noqa: E402
from splitplus.quality.book import NeedsYou  # noqa: E402
from splitplus.quality.clean import turn_by  # noqa: E402
from splitplus.ui import pagefix  # noqa: E402
from tests.test_ui_wiring import _export, _sure_book, make_backend, own_appdata, qapp  # noqa: E402,F401

TILT = 7.0                      # the made-up scan is printed turned this far anticlockwise
TOO_TILTED = "Page is tilted about 7 degrees - too much to straighten safely."


def _lines_picture(w: int = 850, h: int = 1100) -> np.ndarray:
    """A white page with level lines of 'print' (bars of dark blocks, like words)."""
    img = np.full((h, w), 250, np.uint8)
    rng = np.random.default_rng(7)
    for y in range(160, h - 160, 34):
        x = 140
        while x < w - 180:
            ww = int(rng.integers(30, 90))
            cv2.rectangle(img, (x, y), (min(x + ww, w - 140), y + 12), 20, -1)
            x += ww + 14
    return img


def _skew(img: np.ndarray) -> float:
    """The angle to turn the picture anticlockwise to make its lines level (quality.measure)."""
    gray = M.to_gray(img)
    small = cv2.resize(gray, (850, int(850 * gray.shape[0] / gray.shape[1])), interpolation=cv2.INTER_AREA)
    angle, _best, _base = M.line_sweep((small < 128).astype(np.uint8), max_deg=12.0)
    return angle


def make_tilted_book(path: Path, pages: int = 4) -> Path:
    """Page 2 is a scan printed TILT degrees anticlockwise; the others are level scans."""
    doc = pymupdf.open()
    level = _lines_picture()
    for k in range(1, pages + 1):
        img = turn_by(level, TILT) if k == 2 else level
        ok, png = cv2.imencode(".png", img)
        assert ok
        p = doc.new_page(width=612, height=792)
        p.insert_image(p.rect, stream=png.tobytes())
    doc.save(str(path))
    doc.close()
    return path


def _plan(pdf: Path, edits: PageEdits | None = None, pages: int = 4) -> BookPlan:
    plan = BookPlan(str(pdf), fingerprint(pdf), pages, sections=[
        Section(1, 2, SectionKind.CHAPTER, "One", "1"), Section(3, pages, SectionKind.CHAPTER, "Two", "2")])
    if edits is not None:
        plan.page_edits = edits
    return plan


def _page_picture(pdf: Path, i: int) -> np.ndarray:
    with pymupdf.open(str(pdf)) as d:
        pix = d[i].get_pixmap(dpi=100, colorspace=pymupdf.csGRAY, alpha=False)
        return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, : pix.width].copy()


# ------------------------------------------------------------------ the record

def test_the_tilt_is_kept_in_the_record_and_read_back_with_care():
    ed = PageEdits(tilt={2: -7.0, 5: 3.25})
    assert not ed.empty and PageEdits().to_dict().get("tilt") is None     # an empty record has no key
    d = ed.to_dict()
    assert d["tilt"] == {"2": -7.0, "5": 3.25}
    assert PageEdits.from_dict(json.loads(json.dumps(d)), 10).tilt == {2: -7.0, 5: 3.25}
    bad = {"tilt": {"2": "x", "3": 90, "4": float("nan"), "11": 2.0, "0": 2.0, "6": 0, "7": -44.999, "y": 1}}
    assert PageEdits.from_dict(bad, 10).tilt == {7: -45.0}                 # 44.999 rounds to the 45 limit
    assert PageEdits.from_dict({"tilt": [1, 2]}, 10).tilt == {}
    cp = ed.copy()
    cp.tilt[2] = 1.0
    assert ed.tilt[2] == -7.0                                              # a copy is its own


def test_a_tilt_for_a_rescan_that_is_gone_goes_with_it(tmp_path):
    ed = PageEdits(replaced={3: Source(str(tmp_path / "gone.png"), 1)}, tilt={3: 4.0, 5: 2.0})
    out = ed.without_missing_files()
    assert out.replaced == {} and out.tilt == {5: 2.0}


def test_turn_by_turns_anticlockwise_and_fills_with_paper():
    level = _lines_picture()
    assert abs(_skew(level)) < 0.3
    tilted = turn_by(level, TILT)
    assert tilted.shape == level.shape and tilted.dtype == np.uint8
    assert abs(_skew(tilted) + TILT) < 0.6               # to level it, turn it back: -7
    assert tilted[0, 0] >= 240 and tilted[-1, -1] >= 240  # corners are paper, not black
    assert abs(_skew(turn_by(tilted, -TILT))) < 0.6
    colour = np.dstack([level] * 3)
    assert turn_by(colour, 3.0).shape == colour.shape
    assert turn_by(level, 0) is level


# ------------------------------------------------------------------ the export

def _export_book(tmp_path, plan, pdf, **kw):
    kw.setdefault("preset", Preset.LOSSLESS.value)
    return export_book(plan, pdf, tmp_path / "out", ExportOptions(**kw))


def test_a_page_straightened_by_hand_comes_out_level_and_the_book_is_untouched(tmp_path):
    pdf = make_tilted_book(tmp_path / "Book.pdf")
    before = hashlib.sha256(pdf.read_bytes()).hexdigest()
    assert abs(_skew(_page_picture(pdf, 1)) + TILT) < 0.6
    res = _export_book(tmp_path, _plan(pdf, PageEdits(tilt={2: -TILT})), pdf)
    assert res.status.value == "done", res.message
    assert hashlib.sha256(pdf.read_bytes()).hexdigest() == before
    one = next(f for f in res.files if f.title == "One")
    got = _page_picture(one.path, 1)
    assert abs(_skew(got)) < 0.6, _skew(got)             # its lines run level now
    assert got[2, 2] >= 230 and got[-3, -3] >= 230       # the uncovered corners are paper
    assert abs(_skew(_page_picture(one.path, 0))) < 0.6  # page 1 as it was
    man = json.loads((res.out_dir / MANIFEST_NAME).read_text(encoding="utf-8"))
    files = {f["title"]: f for f in man["files"]}
    assert files["One"]["straightened_pages"] == [[2, -TILT]]
    assert "straightened_pages" not in files["Two"]      # a file with none keeps the manifest it had


def test_with_no_hand_tilt_the_page_stays_as_scanned_and_the_manifest_has_no_new_key(tmp_path):
    pdf = make_tilted_book(tmp_path / "Book.pdf")
    res = _export_book(tmp_path, _plan(pdf), pdf)
    one = next(f for f in res.files if f.title == "One")
    assert abs(_skew(_page_picture(one.path, 1)) + TILT) < 0.6
    raw = (res.out_dir / MANIFEST_NAME).read_text(encoding="utf-8")
    assert "straightened_pages" not in raw


def test_a_text_page_straightened_becomes_a_picture(tmp_path):
    doc = pymupdf.open()
    for k in range(2):
        doc.new_page(width=400, height=600).insert_text((60, 100), f"TEXTPAGE {k + 1}", fontsize=24)
    pdf = tmp_path / "Text.pdf"
    doc.save(str(pdf))
    doc.close()
    plan = BookPlan(str(pdf), fingerprint(pdf), 2, sections=[Section(1, 2, SectionKind.CHAPTER, "One", "1")])
    plan.page_edits = PageEdits(tilt={2: 3.0})
    res = _export_book(tmp_path, plan, pdf)
    with pymupdf.open(str(res.files[0].path)) as out:
        assert "TEXTPAGE 1" in out[0].get_text()             # untouched page: copied
        assert out[1].get_text().strip() == "" and out[1].get_images()   # straightened: a picture


def test_a_rescan_standing_for_the_page_is_straightened_not_an_inserted_one(tmp_path):
    pdf = make_tilted_book(tmp_path / "Book.pdf")
    ok, png = cv2.imencode(".png", turn_by(_lines_picture(), TILT))
    scan = tmp_path / "rescan.png"
    scan.write_bytes(png.tobytes())
    ed = PageEdits(replaced={1: Source(str(scan), 1)}, inserted={1: [Source(str(scan), 1)]}, tilt={1: -TILT})
    res = _export_book(tmp_path, _plan(pdf, ed), pdf)
    one = next(f for f in res.files if f.title == "One")
    assert abs(_skew(_page_picture(one.path, 0))) < 0.6            # the rescan, straightened
    assert abs(_skew(_page_picture(one.path, 1)) + TILT) < 0.6     # the inserted page: as it is
    man = json.loads((res.out_dir / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert {f["title"]: f for f in man["files"]}["One"]["straightened_pages"] == [[1, -TILT]]


def test_a_part_line_on_a_tilted_page_is_settled_into_white(tmp_path):
    """The line is placed on the page as measured; straightened, the export settles the cut
    into a white row of the straightened picture: no line of print is cut in two."""
    from splitplus.export.pages import PageFixes, prepare
    from splitplus.export.options import PRESETS
    pdf = make_tilted_book(tmp_path / "Book.pdf")
    y = 540 / 1100                                       # through a line of print near the middle
    with pymupdf.open(str(pdf)) as d:
        it = prepare(d, 2, PageFixes(tilt=-TILT), PRESETS[Preset.LOSSLESS], None, False, 0.0, y)
        rest = prepare(d, 2, PageFixes(tilt=-TILT), PRESETS[Preset.LOSSLESS], None, False, y, 1.0)
    img = cv2.imdecode(np.frombuffer(it.image, np.uint8), cv2.IMREAD_GRAYSCALE)
    assert it.tilt == -TILT and abs(it.y1 - y) < 0.03 and it.y1 != y
    assert rest.y0 == it.y1                               # both parts meet at the same row
    assert (img[-2:] < 128).sum() == 0                    # the cut row is white


# ------------------------------------------------------------------ the screen's model

def _tilted_doubt(b, e, page=3):
    e.page_doubts = [NeedsYou(page, TOO_TILTED)]
    b._refresh_plan()


def test_straighten_is_one_undo_step_and_answers_only_the_tilt_question(make_backend, tmp_path):  # noqa: F811
    from splitplus.models import FixKind, PageFix
    from splitplus.ui.models import TURNED_BY_YOU
    b = make_backend()
    e = _sure_book(b, tmp_path / "book.pdf")
    e.plan.fixes.append(PageFix(3, FixKind.ROTATE, 90, TURNED_BY_YOU, True))
    _tilted_doubt(b, e)
    said = []
    b.message.connect(said.append)
    asked = []
    b.straightenAsked.connect(lambda p, a, note: asked.append((p, a, note)))
    assert b.straightenOpen(3) == 0.0 and asked[-1][0] == 3 and b.currentPage == 3
    assert "searchable text" in asked[-1][2]               # a text page: the dialog says what happens
    b.straightenPage(3, -6.4)
    assert e.plan.page_edits.tilt == {3: -6.4} and b.pageTilts == {"3": -6.4}
    assert e.page_doubts == [] and b.pageTurns == {"3": 90}   # the question goes, the turn stays
    assert said[-1] == ("Page 3 will be straightened by -6.4° in the exported files. The book PDF is "
                        "not changed. Ctrl+Z undoes it.")
    assert pagefix.marks(e.plan)[3] == ("mine", "Straightened by you")
    assert b.straightenOpen(3) == -6.4                     # opened again: his own angle
    b.straightenPage(3, 2.0)                                # changed: a second step
    b.straightenPage(3, 0)                                  # No tilt: a third
    assert e.plan.page_edits.tilt == {}
    b.undoEdit()
    assert e.plan.page_edits.tilt == {3: 2.0}
    b.undoEdit()
    assert e.plan.page_edits.tilt == {3: -6.4}
    b.undoEdit()
    assert e.plan.page_edits.tilt == {} and [d.why for d in e.page_doubts] == [TOO_TILTED]
    assert b.pageTurns == {"3": 90} and b.undoText == ""


def test_no_tilt_answers_the_question_and_nothing_twice_is_no_step(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "book.pdf")
    _tilted_doubt(b, e, 2)
    b.straightenPage(2, 0)                                  # "leave it as scanned": the question is answered
    assert e.page_doubts == [] and e.plan.page_edits.empty and b.undoText.startswith("Undo leave page 2")
    b.straightenPage(2, 0)                                  # nothing to change: no Undo step
    assert len(b._undo[e.uid]) == 1
    b.straightenPage(2, 99)                                 # beyond the slider: refused
    assert e.plan.page_edits.empty
    b.undoEdit()
    assert len(e.page_doubts) == 1


def test_the_measured_tilt_is_where_the_dialog_starts(make_backend, tmp_path):  # noqa: F811
    from splitplus.quality.page import PageMetrics
    b = make_backend()
    e = _sure_book(b, tmp_path / "book.pdf")
    m = PageMetrics(page=4) if "page" in PageMetrics.__dataclass_fields__ else PageMetrics(4)
    m.skew_deg = 7.26
    e.report.pages = [m]
    assert b.straightenOpen(4) == 7.3
    m.skew_deg = 30.0                                      # beyond the slider: its end
    assert b.straightenOpen(4) == 15.0


def test_his_straightening_comes_back_when_the_book_is_opened_again(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))

    def plan():
        secs = [Section(1, 10, SectionKind.CHAPTER, "Motion", "1", certainty=Certainty.SURE)]
        return BookPlan(pdf_path="C:/books/b.pdf", fingerprint="1:b", page_count=10, sections=secs)
    p = plan()
    starts = corrections.starts_of(p.sections)
    corrections.record(p.fingerprint, "Book", 10, starts, starts, base=tmp_path,
                       page_edits=PageEdits(tilt={4: -6.5}).to_dict())
    got = learned.apply_learned(plan(), "Book", base=tmp_path)
    assert got.page_edits.tilt == {4: -6.5}
    assert any("straightened by hand" in c for c in got.changes)


def test_the_export_from_the_window_keeps_it_in_the_record(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "book.pdf")
    src = tmp_path / "book.pdf"
    before = hashlib.sha256(src.read_bytes()).hexdigest()
    b.straightenPage(2, 4.5)
    _export(b)
    assert hashlib.sha256(src.read_bytes()).hexdigest() == before
    man = json.loads((tmp_path / "book" / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert [f["straightened_pages"] for f in man["files"] if "straightened_pages" in f] == [[[2, 4.5]]]
    rec = corrections.load(e.plan.fingerprint)
    assert rec["sessions"][-1]["page_edits"]["tilt"] == {"2": 4.5}


def test_the_page_picture_shows_the_straightening(make_backend, tmp_path, qapp):  # noqa: F811
    from PySide6.QtCore import QSize
    from splitplus.ui.models import PageProvider
    b = make_backend()
    pdf = make_tilted_book(tmp_path / "scan.pdf", pages=4)
    (e,) = b.add_paths([pdf])
    from tests.test_ui_wiring import ready, wait_until
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    prov = PageProvider(b)

    def arr(q):
        from PySide6.QtGui import QImage
        g = q.convertToFormat(QImage.Format.Format_Grayscale8)
        return np.frombuffer(g.constBits(), np.uint8, count=g.bytesPerLine() * g.height()).reshape(
            g.height(), g.bytesPerLine())[:, : g.width()].copy()
    plain = arr(prov.requestImage(f"{e.uid}/2", QSize(), QSize(0, 1100)))
    fixed = arr(prov.requestImage(f"{e.uid}/2?tilt={-TILT}", QSize(), QSize(0, 1100)))
    assert abs(_skew(plain) + TILT) < 0.8 and abs(_skew(fixed)) < 0.8


# ------------------------------------------------------------------ the window

def _walk(item):
    yield item
    for c in item.childItems():
        yield from _walk(c)


def test_the_dialog_in_the_window(qapp, make_backend, tmp_path):  # noqa: F811
    """EVERY SCREEN: (1) a Cancel button and Esc; (2) Cancel / Esc change nothing; (3)
    Straighten and No tilt are one Ctrl+Z step each; (4) All pages' right-click menu and the
    tilted page's Needs you card and menu offer it; (5) nothing is overwritten (the book PDF
    is never written to), so nothing needs asking."""
    from PySide6.QtCore import QObject, Qt, QtMsgType, qInstallMessageHandler
    from PySide6.QtTest import QTest
    from splitplus.ui.app import create_engine
    problems = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)

    qInstallMessageHandler(handler)
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        e = _sure_book(b, tmp_path / "book.pdf")
        _tilted_doubt(b, e, 3)
        dlg = win.findChild(QObject, "straightenDialog")
        assert dlg is not None and not dlg.property("visible")
        # (4) All pages: the menu has it
        win.setProperty("view", 6)
        QTest.qWait(300)
        item = win.findChild(QObject, "gridMenuStraighten")
        assert item is not None and item.property("text") == "Straighten by hand…"
        b.selectPage(3)
        item.triggered.emit()
        QTest.qWait(300)
        assert dlg.property("visible") and dlg.property("page") == 3
        # (1)(2) Esc closes it with nothing changed
        QTest.keyClick(win, Qt.Key.Key_Escape)
        QTest.qWait(400)
        assert not dlg.property("visible") and e.plan.page_edits.empty and b.undoText == ""
        assert len(e.page_doubts) == 1
        # (1)(2) the Cancel button, after moving the angle: nothing changed
        b.straightenOpen(3)
        QTest.qWait(300)
        dlg.setProperty("angle", -5.5)
        found = {it.objectName(): it for it in _walk(dlg.property("contentItem").parentItem().parentItem())
                 if it.objectName()}
        found["straightenCancel"].clicked.emit()
        QTest.qWait(400)
        assert not dlg.property("visible") and e.plan.page_edits.empty and b.undoText == ""
        # (3) Straighten: one Ctrl+Z step
        b.straightenOpen(3)
        QTest.qWait(300)
        found["straightenLeft"].clicked.emit()
        found["straightenLeft"].clicked.emit()
        assert abs(dlg.property("angle") - 0.2) < 1e-6          # anticlockwise = to the left
        assert found["straightenBox"].property("text") == "-0.2" and found["straightenSlider"].property("value") < 0
        for _ in range(5):
            found["straightenRight"].clicked.emit()
        assert abs(dlg.property("angle") + 0.3) < 1e-6          # ... and right turns it right
        assert found["straightenBox"].property("text") == "0.3" and found["straightenSlider"].property("value") > 0
        slider = found["straightenSlider"]                      # dragged to the right: the page follows
        slider.forceActiveFocus()
        for _ in range(3):
            QTest.keyClick(win, Qt.Key.Key_Right)
        assert dlg.property("angle") < -0.3
        dlg.setProperty("angle", -5.5)
        found["straightenApply"].clicked.emit()
        QTest.qWait(400)
        assert not dlg.property("visible") and e.plan.page_edits.tilt == {3: -5.5} and e.page_doubts == []
        b.straightenOpen(3)
        QTest.qWait(300)
        assert abs(dlg.property("angle") + 5.5) < 1e-6          # opens at his own angle
        found["straightenNone"].clicked.emit()
        QTest.qWait(400)
        assert e.plan.page_edits.empty
        QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        QTest.qWait(100)
        assert e.plan.page_edits.tilt == {3: -5.5}
        QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        QTest.qWait(100)
        assert e.plan.page_edits.empty and len(e.page_doubts) == 1
        # (4) Needs you: the tilted page's card and its right-click menu
        win.setProperty("view", 1)
        QTest.qWait(400)
        area = win.findChild(QObject, "needsPanel")
        card = next((it for it in _walk(area) if it.objectName() == "needStraighten"), None)
        assert card is not None and card.property("visible")
        assert card.property("text") == "Straighten by hand…"
        assert win.findChild(QObject, "needMenuStraighten") is not None
        card.clicked.emit()
        QTest.qWait(300)
        assert dlg.property("visible") and dlg.property("page") == 3
        QTest.keyClick(win, Qt.Key.Key_Escape)
        QTest.qWait(400)
        assert not dlg.property("visible") and e.plan.page_edits.empty
    finally:
        # the page pictures are made on Qt's picture thread, in Python: let a picture still
        # being made finish before the window goes, or the two wait for each other for ever
        dlg = win.findChild(QObject, "straightenDialog")
        if dlg is not None:
            dlg.close()
        QTest.qWait(800)
        qInstallMessageHandler(None)
        engine.deleteLater()
    assert [p for p in problems if "qml" in p.lower()] == [], problems


def test_searchable_text_is_read_from_the_straightened_picture(tmp_path, monkeypatch):
    """With Searchable text on, a straightened page is read as it will be shown (straightened)."""
    from types import SimpleNamespace
    from splitplus import ocr
    from splitplus.export import textlayer
    seen = []

    def fake(img):
        seen.append(img.copy())
        return SimpleNamespace(words=[SimpleNamespace(text="WORD", x=10, y=10, w=40, h=12)])
    monkeypatch.setattr(ocr, "ocr_image", fake)
    pdf = make_tilted_book(tmp_path / "Book.pdf")
    with pymupdf.open(str(pdf)) as d:
        words = textlayer.ocr_words(d[1], 0, tilt=-TILT)
        textlayer.ocr_words(d[1], 0)
    assert words and abs(_skew(seen[0])) < 0.8 and abs(_skew(seen[1]) + TILT) < 0.8


def test_the_parts_editor_measures_a_straightened_page_straightened(tmp_path):
    """A part line is drawn on the page as it will be exported: a page he straightened is
    measured straightened (its gaps are the white rows between level lines)."""
    import threading
    from types import SimpleNamespace
    from splitplus.subsections import cutline
    from splitplus.ui.partsvm import PartsEditor
    pdf = make_tilted_book(tmp_path / "Book.pdf")
    plan = SimpleNamespace(pdf_path=str(pdf), fixes=[], page_edits=PageEdits(tilt={2: -TILT}))
    entry = SimpleNamespace(has_plan=True, plan=plan)
    ed = PartsEditor.__new__(PartsEditor)
    ed._b = SimpleNamespace(_entry=lambda: entry, _turn_map=lambda: {})
    ed._lock, ed._gaps = threading.Lock(), {}
    with pymupdf.open(str(pdf)) as d:
        raw = cutline.page_gaps(d[1])
    got = ed.gaps(2)
    assert len(got.gaps) > len(raw.gaps) + 10            # level lines: a white gap between each
