"""2.5 everyday workflows (docs/PLAN-2.5.md): back, cancel, undo, right-click.

Group A (can lose work): removing a book with edits not exported asks first; Review has
Undo / Previous / Next buttons and Undo inside Review shows the doubt it brought back.
Window tests run off-screen; named to run AFTER test_ui_smoke.py (its fixture sets the
Qt Quick style and Qt warns if any QML was loaded before it)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QMetaObject, QObject, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import Certainty  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from splitplus.ui.models import book_short  # noqa: E402
from tests.test_book_menu import FAST, _index, _two_books  # noqa: E402
from tests.test_ui_wiring import (_doubtful_book, make_backend, own_appdata, qapp,  # noqa: E402,F401
                                  ready, wait_until)


def _click(item):
    assert item is not None and item.property("visible") and item.property("enabled")
    QMetaObject.invokeMethod(item, "clicked")
    QTest.qWait(80)


# ---- A1: Remove asks when his edits would be lost --------------------------------------

def test_remove_without_edits_goes_at_once(make_backend, tmp_path):
    b = make_backend(inspector=FAST)
    e1, e2 = _two_books(b, tmp_path)
    asked = []
    b.removeAsked.connect(lambda uid, text: asked.append(uid))
    b.askRemoveBook(_index(b, e2))
    assert asked == [] and b._entries == [e1]


def test_remove_with_edits_asks_and_keeps_until_he_says(make_backend, tmp_path):
    b = make_backend(inspector=FAST)
    e1, e2 = _two_books(b, tmp_path)
    asked = []
    b.removeAsked.connect(lambda uid, text: asked.append((uid, text)))
    e2.edits = e2.exported_edits + 3                  # three changes not exported
    b.selectBook(_index(b, e2))
    b.removeSelectedBook()                            # Ctrl+W / ribbon / plan button
    assert b._entries == [e1, e2], "nothing removed before he answers"
    assert asked and asked[0][0] == e2.uid and "3 changes" in asked[0][1] and book_short(e2.name) in asked[0][1]
    b.removeBook(_index(b, e1))                       # the list moves while the question is open
    b.confirmRemoveBook(e2.uid)                       # Remove: found by uid, not by old index
    assert b._entries == []


def test_exported_edits_do_not_ask(make_backend, tmp_path):
    b = make_backend(inspector=FAST)
    e1, e2 = _two_books(b, tmp_path)
    e2.edits = e2.exported_edits = 5                  # all exported: nothing to lose
    asked = []
    b.removeAsked.connect(lambda uid, text: asked.append(uid))
    b.askRemoveBook(_index(b, e2))
    assert asked == [] and b._entries == [e1]


def test_ctrl_w_opens_the_question_and_esc_keeps_the_book(qapp, make_backend, tmp_path):
    b = make_backend(inspector=FAST)
    engine, _ = create_engine(qapp, backend=b)
    try:
        win = engine.rootObjects()[0]
        e1, e2 = _two_books(b, tmp_path)
        e2.edits = e2.exported_edits + 1
        b.selectBook(_index(b, e2))
        QTest.qWait(150)
        dlg = win.findChild(QObject, "removeDialog")
        QTest.keyClick(win, Qt.Key_W, Qt.ControlModifier)
        QTest.qWait(200)
        assert dlg.property("visible") and "1 change " in dlg.property("text")
        QTest.keyClick(win, Qt.Key_Escape)             # Esc = Keep it
        QTest.qWait(200)
        assert not dlg.property("visible") and e2 in b._entries
        QTest.keyClick(win, Qt.Key_W, Qt.ControlModifier)
        QTest.qWait(200)
        QMetaObject.invokeMethod(dlg, "accept")        # Remove
        QTest.qWait(150)
        assert b._entries == [e1]
    finally:
        engine.deleteLater()


# ---- A2: Review buttons; Undo inside Review -----------------------------------------

def test_undo_in_review_shows_the_doubt_it_brought_back(make_backend, tmp_path):
    b = make_backend()
    e = _doubtful_book(b, tmp_path / "book.pdf")
    second = e.plan.sections[1].start_page
    ed = b.partsVm
    b.startReview()
    ed.enter()                                        # chapter 2 is right: on to chapter 3
    assert e.plan.sections[1].certainty == Certainty.SURE and ed.chapterIndex == 2
    b.undoEdit()                                      # Ctrl+Z / the Undo button
    assert e.plan.sections[1].certainty == Certainty.CHECK and ed.isOpen
    assert ed.questionKind == "section" and ed.questionPage == second, "Review shows the doubt that came back"
    assert ed.chapterIndex == 1 and b.needsCount == 3


def test_review_buttons_in_the_window(qapp, make_backend, tmp_path):
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    try:
        win = engine.rootObjects()[0]
        e = _doubtful_book(b, tmp_path / "book.pdf")
        ed = b.partsVm
        ed.openFor(0)
        QTest.qWait(150)
        undo = win.findChild(QObject, "partsUndo")
        prev = win.findChild(QObject, "reviewPrevious")
        nxt = win.findChild(QObject, "reviewNext")
        assert not undo.property("enabled"), "nothing to undo yet: greyed"
        assert not prev.property("enabled") and nxt.property("text") == "Next chapter \u2193"
        _click(nxt)
        assert ed.chapterIndex == 1 and prev.property("enabled")
        _click(nxt)
        assert ed.chapterIndex == 2 and nxt.property("text") == "Finish"
        _click(prev)
        assert ed.chapterIndex == 1
        QTest.keyClick(win, Qt.Key_Return)             # chapter 2 is right
        QTest.qWait(80)
        assert e.plan.sections[1].certainty == Certainty.SURE and undo.property("enabled")
        assert ed.chapterIndex == 1                    # opened on a chapter: it stays there
        QTest.keyClick(win, Qt.Key_Z, Qt.ControlModifier)   # Ctrl+Z works inside Review
        QTest.qWait(80)
        assert e.plan.sections[1].certainty == Certainty.CHECK and ed.isOpen
        QTest.keyClick(win, Qt.Key_Return)
        QTest.qWait(80)
        _click(undo)                                   # the button does the same
        assert e.plan.sections[1].certainty == Certainty.CHECK and ed.chapterIndex == 1
    finally:
        engine.deleteLater()


# ---- B: Split into parts (the parts editor) --------------------------------------------
from splitplus.models import SubKind, SubSection  # noqa: E402
from tests.test_parts_editor import _at, _find, _open  # noqa: E402
from tests.test_ui_wiring import _sure_book  # noqa: E402


def _turn(b, page):
    return b._turn_map().get(str(page), 0)


def _more(win, editor):
    """Open the Review screen's More menu (its entries are the old buttons, same names)."""
    QMetaObject.invokeMethod(_find(editor, "reviewMore"), "click")
    QTest.qWait(250)


def _guesses(b, e):
    s = e.plan.sections[0]
    s.subsections = [SubSection(2, 0.5, SubKind.OBJECTIVE, "MCQs", Certainty.CHECK, "read from a heading"),
                     SubSection(4, 0.0, SubKind.EXERCISES, "Exercises", Certainty.SURE)]
    b._refresh_plan()
    return s


def test_cancel_with_nothing_changed_just_closes(make_backend, tmp_path):
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    ed = _open(b, e)
    asked = []
    ed.askFirst.connect(lambda kind, text: asked.append(kind))
    ed.place(2, 0.3)
    b.undoEdit()                                      # undone: nothing of his is changed now
    assert ed.changeCount == 0
    ed.cancel()
    assert asked == [] and not ed.isOpen


def test_cancel_throws_away_lines_and_turns_as_one_undo_step(make_backend, tmp_path):
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    ed = _open(b, e)
    asked = []
    ed.askFirst.connect(lambda kind, text: asked.append((kind, text)))
    ed.place(2, 0.3)
    ed.pickName(3)                                    # the same line, named: still one line changed
    ed.turnPage(3, 90)
    assert _turn(b, 3) == 90 and ed.changeCount == 2
    ed.cancel()
    assert asked and asked[0][0] == "cancel" and "2 changes" in asked[0][1] and ed.isOpen
    ed.throwAway()
    assert e.plan.sections[0].subsections == [] and _turn(b, 3) == 0 and not ed.isOpen
    assert b.undoText == "Undo throwing away your changes in Review"
    b.undoEdit()                                      # ONE step brings all of it back
    assert [(x.start_page, x.title) for x in e.plan.sections[0].subsections] == [(2, "MCQs")]
    assert _turn(b, 3) == 90


def test_turning_a_page_in_the_editor_is_one_undo_step(make_backend, tmp_path):
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    ed = _open(b, e)
    ed.turnPage(2, 270)
    assert _turn(b, 2) == 270 and b.undoText == "Undo turn page 2 left"
    ed.turnPage(9, 90)                                # another chapter's page: not from here
    assert _turn(b, 9) == 0
    b.undoEdit()
    assert _turn(b, 2) == 0 and ed.isOpen


def test_keep_all_guesses_is_one_step(make_backend, tmp_path):
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    s = _guesses(b, e)
    ed = _open(b, e)
    assert ed.guessCount == 2
    ed.keepAll()
    assert all(x.by_hand for x in s.subsections) and ed.guessCount == 0
    b.undoEdit()
    assert not any(x.by_hand for x in e.plan.sections[0].subsections)


def test_no_parts_asks_when_his_lines_would_go(make_backend, tmp_path):
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    _guesses(b, e)
    ed = _open(b, e)
    asked = []
    ed.askFirst.connect(lambda kind, text: asked.append(kind))
    ed.noParts(False)                                 # only guesses: no question
    assert asked == [] and e.plan.sections[0].subsections == []
    b.undoEdit()
    ed.place(3, 0.3)                                  # one of his
    ed.noParts(False)
    assert asked == ["noParts"] and len(e.plan.sections[0].subsections) == 3
    ed.noParts(True)
    assert e.plan.sections[0].subsections == [] and ed.isOpen
    b.undoEdit()
    assert len(e.plan.sections[0].subsections) == 3


def test_editor_cancel_menus_and_turn_key_in_the_window(qapp, make_backend, tmp_path):
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        e = _sure_book(b, tmp_path / "a.pdf")
        win.setProperty("width", 1266)
        win.setProperty("height", 689)
        b.selectSection(0)
        QTest.qWait(200)
        ed = b.partsVm
        ed.openFor(0)
        assert wait_until(lambda: win.findChild(QObject, "reviewView") is not None
                          and win.findChild(QObject, "reviewView").property("visible"), timeout=10)
        editor = win.findChild(QObject, "reviewView")
        QTest.qWait(300)
        _click(_find(editor, "partsCancel"))          # nothing changed: closes
        assert not ed.isOpen
        ed.openFor(0)
        QTest.qWait(300)
        click = _find(editor, "partsClick1")
        QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _at(click, 0.5, 0.45))
        QTest.qWait(150)
        assert len(e.plan.sections[0].subsections) == 1
        ask = win.findChild(QObject, "partsAskDialog")
        _click(_find(editor, "partsCancel"))
        QTest.qWait(150)
        assert ask.property("visible") and ed.isOpen
        QMetaObject.invokeMethod(ask, "reject")       # Keep editing
        assert wait_until(lambda: not ask.property("visible"), timeout=5)
        assert ed.isOpen and len(e.plan.sections[0].subsections) == 1
        # right-click on a page opens its menu; "A part begins here" places a line there
        menu = win.findChild(QObject, "partsPageMenu")
        click = _find(editor, "partsClick1")          # the pages are made anew after each change
        QTest.mouseClick(win, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, _at(click, 0.5, 0.7))
        QTest.qWait(200)
        assert menu.property("visible") and menu.property("page") == 1
        QMetaObject.invokeMethod(win.findChild(QObject, "partsMenuPlace"), "triggered")
        QTest.qWait(150)
        assert len(e.plan.sections[0].subsections) == 2
        # right-click on a line: picked first, then Remove acts on it
        line = _find(editor, "editorLine_1_0") or _find(editor, "editorLine_1_1")
        assert line is not None
        QTest.mouseClick(win, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, _at(line, 0.6, 0.5))
        QTest.qWait(200)
        assert win.findChild(QObject, "partsLineMenu").property("visible") and ed.selectedKey >= 0
        QMetaObject.invokeMethod(win.findChild(QObject, "partsMenuRemove"), "triggered")
        QTest.qWait(150)
        assert len(e.plan.sections[0].subsections) == 1
        # Ctrl+R turns the page under the pointer
        QTest.mouseMove(win, _at(_find(editor, "partsClick1"), 0.5, 0.3))
        QTest.qWait(100)
        QTest.keyClick(win, Qt.Key.Key_R, Qt.KeyboardModifier.ControlModifier)
        QTest.qWait(150)
        assert _turn(b, 1) == 90
        # Cancel -> Throw them away: back to how it was when opened (no lines, page 1 not turned)
        _click(_find(editor, "partsCancel"))
        QTest.qWait(150)
        assert ask.property("visible")
        QMetaObject.invokeMethod(ask, "accept")
        QTest.qWait(200)
        assert not ed.isOpen and e.plan.sections[0].subsections == [] and _turn(b, 1) == 0
        # "No parts" button: offered once there is a line
        ed.openFor(0)
        QTest.qWait(200)
        _more(win, editor)
        assert not win.findChild(QObject, "partsNoParts").property("visible")
        QTest.keyClick(win, Qt.Key.Key_Escape)
        QTest.qWait(150)
        _guesses(b, e)
        QTest.qWait(100)
        _more(win, editor)
        assert win.findChild(QObject, "partsNoParts").property("visible")
        QMetaObject.invokeMethod(win.findChild(QObject, "partsNoParts"), "click")
        QTest.qWait(150)
        assert ed.isOpen and e.plan.sections[0].subsections == []
    finally:
        engine.deleteLater()


# ---- C: smaller gaps -----------------------------------------------------------------
import hashlib  # noqa: E402
import threading  # noqa: E402
from pathlib import Path  # noqa: E402

from splitplus.library import joinparts  # noqa: E402
from splitplus.models import FixKind  # noqa: E402
from tests.test_join_ui import _parts  # noqa: E402
from tests.test_ui_wiring import _export  # noqa: E402


def _left_out(e, page):
    return any(f.page == page and f.kind == FixKind.DROP_BLANK and f.applied for f in e.plan.fixes)


def test_leave_page_out_is_its_own_undo_step(make_backend, tmp_path):
    """Before 2.5, Ctrl+Z after "Leave page out" undid his edit BEFORE it and left the page out."""
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    b.selectSection(1)
    b.renameSection("Renamed", "2")                   # an earlier edit of his
    b.selectPage(2)
    b.leaveOutPage()
    assert _left_out(e, 2) and b.undoText == "Undo leave page 2 out"
    b.undoEdit()
    assert not _left_out(e, 2) and e.plan.sections[1].title == "Renamed", "only the leave-out was undone"
    b.selectPage(2)
    b.leaveOutPage()
    b.keepPage()
    assert not _left_out(e, 2) and b.undoText == "Undo keep page 2"
    b.undoEdit()
    assert _left_out(e, 2)


def test_all_pages_leaves_the_picked_pages_out_in_one_step(make_backend, tmp_path):
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    b.pickPage(3, False, False)
    b.pickPage(5, False, True)
    b.leaveOutPicked(True)
    assert _left_out(e, 3) and _left_out(e, 5) and b.undoText == "Undo leave 2 pages out"
    b.undoEdit()
    assert not _left_out(e, 3) and not _left_out(e, 5)


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def test_join_stop_saves_nothing_and_never_touches_the_parts(make_backend, tmp_path, monkeypatch):
    b = make_backend()
    folder, p1, p2 = _parts(tmp_path)
    before = {p: _sha(p) for p in (p1, p2)}
    vm = b.joinVm
    started, gate, ran = threading.Event(), threading.Event(), []
    real = joinparts.join_parts

    def held(*a, **k):                                # waits so Stop lands while it joins
        ran.append(True)
        started.set()
        gate.wait(10)
        return real(*a, **k)

    monkeypatch.setattr(joinparts, "join_parts", held)
    said, done = [], []
    b.message.connect(said.append)
    vm.finished.connect(done.append)
    vm.open_paths([str(p1), str(p2)])
    assert wait_until(lambda: not vm.busy)
    vm.joinOnly()
    assert wait_until(started.is_set) and vm.canStop
    vm.stop()
    assert not vm.canStop
    gate.set()
    assert wait_until(lambda: done, timeout=30)
    assert ran, "the stand-in join ran"
    assert said[-1].startswith("Join stopped") and done == [False]
    assert sorted(x.name for x in folder.iterdir()) == sorted([p1.name, p2.name]), "nothing saved"
    assert {p: _sha(p) for p in (p1, p2)} == before
    assert not list(Path(b.joined_dir()).rglob("*.pdf")), "the half-made working copy is gone"
    assert not vm.busy


def test_replace_lists_what_it_overwrites_first(make_backend, tmp_path):
    b = make_backend()
    _sure_book(b, tmp_path / "book.pdf")
    asked = []
    b.replaceAsked.connect(asked.append)
    started = []
    b.exportChanged.connect(lambda: started.append(b.exporting))
    _export(b)
    started.clear()
    b.askReplace()
    assert asked and "overwritten" in asked[0] and "Ch-01" in asked[0] and "• " in asked[0]
    assert not any(started), "nothing written before he says Replace"


def test_replace_with_nothing_to_overwrite_goes_straight_on(make_backend, tmp_path):
    b = make_backend()
    _sure_book(b, tmp_path / "book.pdf")
    asked, finished = [], []
    b.replaceAsked.connect(asked.append)
    b.exportFinished.connect(lambda text, ok: finished.append(ok))
    b.askReplace()                                   # no folder yet: nothing would be overwritten
    assert wait_until(lambda: finished, timeout=60) and asked == []


def test_touched_screens_load_without_warnings(qapp, make_backend, tmp_path):
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    problems = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)

    qInstallMessageHandler(handler)
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    try:
        win = engine.rootObjects()[0]
        _sure_book(b, tmp_path / "a.pdf")
        for v in (0, 1, 3, 4, 5, 6):                 # chapters, needs, rescan, history, by chapter, all pages
            win.setProperty("view", v)
            QTest.qWait(250)
        assert win.findChild(QObject, "planUndo") is not None
        assert win.findChild(QObject, "gridMenuLeaveOut") is not None
        assert win.findChild(QObject, "rescanMenu") is not None
        assert win.findChild(QObject, "chaptersRowMenu") is not None
        assert win.findChild(QObject, "historyRowMenu") is not None
    finally:
        engine.deleteLater()
        qInstallMessageHandler(None)
    assert [p for p in problems if "qml" in p.lower() or "QML" in p] == []
