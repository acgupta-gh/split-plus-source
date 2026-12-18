"""Review's "More" menu (his pick D, 17 Dec): the rarer actions moved off the screen into one menu.
Nothing was removed: every moved action is still there, with its key, and every key works as before.
Off-screen, nothing on his screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QMetaObject, QObject, Qt  # noqa: E402
from PySide6.QtQuick import QQuickItem  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tests.test_menus import _find  # noqa: E402
from tests.test_review_screen import _state, window  # noqa: E402,F401
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: E402,F401

# what moved into More (old button names kept on the menu entries)
MOVED = ("needTurnRight", "needTurnLeft", "needTurn180", "reviewMoreEarlier", "reviewMoreLater", "reviewNextQuestion",
         "partsKeepGuess", "partsRemoveLine", "partsKeepAll", "partsNoParts", "partNamesEdit")


def _open_more(win, view):
    QMetaObject.invokeMethod(_find(view, "reviewMore"), "click")
    QTest.qWait(200)
    return win.findChild(QObject, "reviewMoreMenu")


def _entry(win, name):
    it = win.findChild(QObject, name)
    assert it is not None, name
    return it


def _use(win, view, name):
    """Open More, press one entry."""
    _open_more(win, view)
    QMetaObject.invokeMethod(_entry(win, name), "click")
    QTest.qWait(200)


def _is_button(o):
    mo = o.metaObject()
    while mo is not None:
        if mo.className() == "QQuickAbstractButton":
            return True
        mo = mo.superClass()
    return False


def _visible_buttons(view):
    out = []

    def walk(it):
        for c in it.childItems():
            # his names are one picker (partName1-9), not separate actions
            if c.isVisible() and c.width() > 0 and _is_button(c) and not c.objectName().startswith("partName"):
                out.append(c.objectName() or c.property("text"))
            walk(c)
    walk(view)
    return out


# ---- (1) the ways out stay in sight, and the screen is short of buttons -----------------

def test_done_cancel_esc_stay_and_there_are_at_most_ten_buttons(window):
    win, b, e, view = window
    ed = b.partsVm
    ed.openFor(0)
    QTest.qWait(250)
    ed.place(e.plan.sections[0].start_page + 1, 0.4)             # a line picked: the most there is
    QTest.qWait(150)
    shown = _visible_buttons(view)
    assert len(shown) <= 10, shown       # was 13; Starts a page earlier / later stay in sight (used per chapter)
    for name in ("partsUndo", "reviewMore", "partsCancel", "partsDone", "reviewNext", "reviewEarlier", "reviewLater"):
        assert _find(view, name).isVisible(), name
    # a question is open here as well: Yes / No are among the buttons counted
    assert ed.questionCount and _find(view, "reviewAccept").isVisible() and _find(view, "reviewReject").isVisible()
    QTest.keyClick(win, Qt.Key.Key_Escape)
    QTest.qWait(100)
    assert not ed.isOpen                                          # Esc = Done
    ed.openFor(0)
    QTest.qWait(150)
    QMetaObject.invokeMethod(_find(view, "partsDone"), "click")
    QTest.qWait(100)
    assert not ed.isOpen


# ---- (2) Cancel puts the whole book back, as before, after More's actions ----------------

def test_cancel_after_more_actions_puts_the_book_back(window):
    win, b, e, view = window
    ed = b.partsVm
    before = _state(e)
    asked = []
    ed.askFirst.connect(lambda kind, text: asked.append(kind))
    ed.openFor(1)
    QTest.qWait(250)
    _use(win, view, "reviewMoreLater")
    _use(win, view, "needTurnRight")
    ed.stepChapter(-1)
    QTest.qWait(150)
    _use(win, view, "partsKeepAll")
    assert _state(e) != before
    QMetaObject.invokeMethod(_find(view, "partsCancel"), "click")     # asks first (5)
    QTest.qWait(150)
    assert asked == ["cancel"] and ed.isOpen
    ed.throwAway()
    assert not ed.isOpen and _state(e) == before


# ---- (3) each moved action is one Undo step ----------------------------------------------

def test_each_more_action_is_one_undo_step(window):
    win, b, e, view = window
    ed = b.partsVm
    ed.openFor(1)                                                  # chapter 2: it can start earlier
    QTest.qWait(250)
    for name in ("reviewMoreEarlier", "reviewMoreLater", "needTurnRight", "needTurnLeft", "needTurn180"):
        before = _state(e)
        _use(win, view, name)
        assert _state(e) != before, name
        b.undoEdit()
        QTest.qWait(100)
        assert _state(e) == before, name + " is not one Undo step"
    ed.stepChapter(-1)                                            # chapter 1 has a guessed part line
    QTest.qWait(150)
    ed.select(0)
    for name in ("partsKeepGuess", "partsRemoveLine", "partsKeepAll"):
        before = _state(e)
        ed.select(0) if name != "partsKeepAll" else None
        QTest.qWait(80)
        _use(win, view, name)
        assert _state(e) != before, name
        b.undoEdit()
        QTest.qWait(100)
        assert _state(e) == before, name + " is not one Undo step"


# ---- (4) the menu and the right-click menus offer every moved action --------------------

def test_more_and_the_right_click_menus_offer_every_moved_action(window):
    win, b, e, view = window
    ed = b.partsVm
    ed.openFor(0)
    QTest.qWait(250)
    menu = _open_more(win, view)
    assert menu.property("visible")
    for name in MOVED:
        _entry(win, name)                                          # every old button has its entry
    keys = {}
    for name in ("needTurnRight", "needTurnLeft", "needTurn180", "reviewMoreEarlier", "reviewMoreLater", "partsRemoveLine"):
        keys[name] = _entry(win, name).property("keys")
    assert keys == {"needTurnRight": "Ctrl+R", "needTurnLeft": "Ctrl+Shift+R", "needTurn180": "Ctrl+U",
                    "reviewMoreEarlier": "Left", "reviewMoreLater": "Right", "partsRemoveLine": "Del"}
    assert _entry(win, "reviewNextQuestion").property("keys") == "F8"
    # the right-click menus carry the ones that have a place on a page, a line or a chapter
    for name in ("partsMenuTurnRight", "partsMenuTurnLeft", "partsMenuTurn180", "partsMenuRemove", "partsMenuKeep",
                 "reviewMenuEarlier"):
        _entry(win, name)
    # "Names and file names" opens his list, as the old button did
    QMetaObject.invokeMethod(_entry(win, "partNamesEdit"), "click")
    QTest.qWait(300)
    assert win.findChild(QObject, "partNamesPopup").property("visible")
    QMetaObject.invokeMethod(win.findChild(QObject, "partNamesPopup"), "close")


# ---- (5) the actions that asked before still ask ----------------------------------------

def test_no_parts_with_his_lines_still_asks(window):
    win, b, e, view = window
    ed = b.partsVm
    asked = []
    ed.askFirst.connect(lambda kind, text: asked.append(kind))
    ed.openFor(0)
    QTest.qWait(250)
    ed.place(e.plan.sections[0].start_page + 1, 0.4)               # a line of HIS
    QTest.qWait(100)
    n = len(e.plan.sections[0].subsections)
    assert n >= 1
    _use(win, view, "partsNoParts")
    assert asked == ["noParts"] and len(e.plan.sections[0].subsections) == n
    QMetaObject.invokeMethod(win.findChild(QObject, "partsAskDialog"), "accept")
    QTest.qWait(200)
    assert e.plan.sections[0].subsections == []


def test_keys_still_work_without_the_buttons(window):
    win, b, e, view = window
    ed = b.partsVm
    ed.openFor(1)
    QTest.qWait(250)
    start = ed.firstPage
    QTest.keyClick(win, Qt.Key.Key_Right)
    QTest.qWait(150)
    assert ed.firstPage == start + 1
    QTest.keyClick(win, Qt.Key.Key_Left)
    QTest.qWait(150)
    assert ed.firstPage == start
    QTest.keyClick(win, Qt.Key.Key_F8)                              # next question (no crash, stays open)
    QTest.qWait(100)
    assert ed.isOpen


def test_his_names_are_one_click_each(window):
    """The 9 names stay buttons (one click, keys 1-9), two to a row, all inside the window."""
    win, b, e, view = window
    ed = b.partsVm
    ed.openFor(0)
    QTest.qWait(250)
    ed.place(e.plan.sections[0].start_page + 1, 0.4)
    QTest.qWait(150)
    chips = [_find(view, f"partName{n}") for n in range(1, 10)]
    assert all(c is not None and c.isVisible() for c in chips)
    assert chips[0].property("x") == chips[1].property("x") and chips[0].property("y") < chips[1].property("y")  # one to a row: whole names
    QMetaObject.invokeMethod(chips[2], "click")
    QTest.qWait(150)
    assert ed.selectedName == ed.names[2]
    for c in chips:                                       # a long name stays inside its button
        lab = c.property("contentItem")
        assert lab.property("width") <= c.property("width"), c.property("text")
    bottom = max(c.mapToScene(c.boundingRect().bottomLeft()).y() for c in chips)
    assert bottom < win.property("height")
    shot = os.environ.get("SPLITPLUS_SHOT")
    if shot:
        win.grabWindow().save(shot)
