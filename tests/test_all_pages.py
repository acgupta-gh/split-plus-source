"""2.4 stage 2: "All pages", the grid where he spots sideways pages, picks several and
turns them together (click / Shift / Ctrl, buttons, keys, right-click), each turn one
Undo step that puts back exactly those pages. Off-screen; nothing on his screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from types import SimpleNamespace  # noqa: E402

from PySide6.QtCore import QObject, Qt, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import FixKind, PageFix  # noqa: E402
from splitplus.quality.book import NeedsYou  # noqa: E402
from splitplus.quality.page import PageMetrics  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from splitplus.ui.models import TURNED_BY_YOU  # noqa: E402
from tests.test_ui_wiring import _sure_book, make_backend, own_appdata, qapp  # noqa: E402,F401

APP_TURN = "Turned a quarter turn clockwise"


def _picked(b):
    return list(b.pickedPages)


def test_click_shift_and_ctrl_pick_pages(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    _sure_book(b, tmp_path / "a.pdf")
    b.pickPage(3, False, False)
    assert _picked(b) == [3] and b.currentPage == 3
    b.pickPage(6, True, False)                       # Shift: the run from the last click
    assert _picked(b) == [3, 4, 5, 6]
    b.pickPage(9, False, True)                       # Ctrl: add one
    assert _picked(b) == [3, 4, 5, 6, 9]
    b.pickPage(4, False, True)                       # Ctrl on a picked page: take it out
    assert _picked(b) == [3, 5, 6, 9]
    b.pickPage(1, True, True)                        # Ctrl+Shift: add the run from page 4
    assert _picked(b) == [1, 2, 3, 4, 5, 6, 9]
    b.pickPage(8, False, False)                      # a plain click: only that page
    assert _picked(b) == [8]
    rows = b.allPages.rows
    assert len(rows) == 12 and [r["page"] for r in rows if r["picked"]] == [8]
    b.pickAllPages()
    assert b.pickedCount == 12
    b.pickNoPages()
    assert b.pickedCount == 0
    b.pickPage(2, False, False)
    _sure_book(b, tmp_path / "b.pdf", ["Light", "Sound", "Heat"])
    b.selectBook(1)                                  # another book: nothing of the last one stays picked
    assert b.pickedCount == 0


def test_turning_picked_pages_is_one_undo_step_for_those_pages_only(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    e.plan.fixes.append(PageFix(3, FixKind.ROTATE, 90, APP_TURN, True))        # the app turned page 3
    e.page_doubts = [NeedsYou(5, "Page is sideways, but it is not clear which way to turn it.")]
    b._refresh_plan()
    b.pickPage(2, False, False)
    b.pickPage(3, False, True)
    b.pickPage(5, False, True)
    b.turnPicked(90)
    assert b.pageTurns == {"2": 90, "3": 180, "5": 90}
    assert e.page_doubts == []                       # he decided page 5: its question is answered
    assert b.undoText == "Undo turn 3 pages right"
    # the page checks finish meanwhile and add a turn of their own: Undo must not take it away
    e.plan.fixes.append(PageFix(8, FixKind.ROTATE, 180, APP_TURN, True))
    b._refresh_plan()
    b.undoEdit()
    assert b.pageTurns == {"3": 90, "8": 180}
    p3 = next(f for f in e.plan.fixes if f.page == 3 and f.kind == FixKind.ROTATE)
    assert p3.reason == APP_TURN and p3.applied     # the app's own turn, as it was
    assert [d.page for d in e.page_doubts] == [5]     # the question comes back
    assert not any(f.page == 2 for f in e.plan.fixes)


def test_one_page_turn_and_nothing_picked(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    _sure_book(b, tmp_path / "a.pdf")
    b.selectPage(4)
    b.turnPicked(270)                                # nothing picked: the page in view
    assert b.pageTurns == {"4": 270}
    b.turnPage(90)                                   # back as scanned (turns add up)
    assert b.pageTurns == {}
    b.undoEdit()
    assert b.pageTurns == {"4": 270}
    b.undoEdit()
    assert b.pageTurns == {}
    assert b.undoText == ""


def test_marks_show_pages_worth_a_glance(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    pages = [PageMetrics(page=p, width_pt=420, height_pt=595) for p in range(1, 13)]
    pages[1].image_rotation, pages[1].image_rotation_conf = 90, 0.25      # p2: sideways, unsure
    pages[2].image_rotation, pages[2].image_rotation_conf = 180, 0.30     # p3: upside down, unsure
    pages[3].image_rotation, pages[3].image_rotation_conf = 270, 0.10     # p4: noise: no mark
    pages[5].width_pt, pages[5].height_pt = 842, 595                      # p6: a wide page
    pages[9].extra["sideways_axis_conf"] = 0.9                            # p10: lines run up the page
    e.report = SimpleNamespace(pages=pages)
    e.quality_done = True
    e.page_doubts = [NeedsYou(7, "Page is sideways; it probably needs a quarter turn clockwise, but please check.",
                              suggested=PageFix(7, FixKind.ROTATE, 90, APP_TURN, False))]
    e.plan.fixes.append(PageFix(8, FixKind.ROTATE, 90, APP_TURN, True))
    e.plan.fixes.append(PageFix(9, FixKind.ROTATE, 180, TURNED_BY_YOU, True))
    b._refresh_plan()
    marks = {r["page"]: (r["mark"], r["markText"]) for r in b.allPages.rows if r["mark"]}
    assert marks == {2: ("maybe", "Sideways? Turn right"), 3: ("maybe", "Upside down?"), 6: ("wide", "Wide page"),
                     7: ("doubt", "Turn right? Question"), 8: ("auto", "Turned 90° for you"),
                     9: ("mine", "Turned 180° by you"), 10: ("maybe", "Sideways?")}
    assert b.markedCount == 4          # a wide page is right as it is: not picked (review, 9 Dec)
    b.pickMarkedPages()
    assert _picked(b) == [2, 3, 7, 10]
    rows = {r["page"]: r for r in b.allPages.rows}
    assert rows[8]["turn"] == 90 and rows[9]["turn"] == 180 and rows[1]["start"] == "Sets and Functions"


def test_grid_place_keys_and_ribbon_turn_the_picked_pages(qapp, make_backend, tmp_path):  # noqa: F811
    problems: list[str] = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)

    qInstallMessageHandler(handler)
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        _sure_book(b, tmp_path / "a.pdf")
        QTest.keyClick(win, Qt.Key.Key_2, Qt.KeyboardModifier.ControlModifier)   # All pages (2.10: Ctrl+2)
        QTest.qWait(200)
        assert win.property("view") == 6
        grid = win.findChild(QObject, "pageGrid")
        assert grid is not None and grid.property("count") == 12
        assert win.findChild(QObject, "allPagesView").property("visible")      # view 6 IS this place
        # delegates are found through the grid's own items (findChild does not reach them)
        tiles = {c.objectName(): c for c in grid.property("contentItem").childItems()}
        tile = tiles.get("pageTile_2")
        assert tile is not None, (grid.property("width"), grid.property("cellWidth"), sorted(tiles)[:5])
        b.pickPage(2, False, False)
        b.pickPage(4, True, False)
        QTest.keyClick(win, Qt.Key.Key_R, Qt.KeyboardModifier.ControlModifier)       # Ctrl+R: the picked pages
        QTest.qWait(50)
        assert b.pageTurns == {"2": 90, "3": 90, "4": 90}
        assert tile.property("turn") == 90                                      # the tile shows it turned
        QTest.keyClick(win, Qt.Key.Key_U, Qt.KeyboardModifier.ControlModifier)       # Ctrl+U: upside down
        QTest.qWait(50)
        assert b.pageTurns == {"2": 270, "3": 270, "4": 270}
        QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        QTest.qWait(50)
        assert b.pageTurns == {}
        right = win.findChild(QObject, "ribbonTurnRight")
        right.clicked.emit()                                                    # the ribbon button too
        assert b.pageTurns == {"2": 90, "3": 90, "4": 90}
        b.undoEdit()
        # elsewhere (Chapters) Ctrl+R turns the page in view, not pages picked out of sight
        QTest.keyClick(win, Qt.Key.Key_1, Qt.KeyboardModifier.ControlModifier)
        b.selectPage(9)
        QTest.keyClick(win, Qt.Key.Key_R, Qt.KeyboardModifier.ControlModifier)
        QTest.qWait(50)
        assert b.pageTurns == {"9": 90}
        assert problems == [], problems
    finally:
        qInstallMessageHandler(None)
        engine.deleteLater()
