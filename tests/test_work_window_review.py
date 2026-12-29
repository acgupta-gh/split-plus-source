"""The window's half of what the independent look found on 29 Dec 2026: the old screens beside the new one.
Real app.work, off-screen, a made-up book (the window of test_work_window)."""
import pytest
from PySide6.QtCore import QMetaObject, Qt
from PySide6.QtTest import QTest

from tests.test_ui_wiring import TITLES, make_book, ready, wait_until
from tests.test_work_window import CTRL, K, SHIFT, _front, _plan, problems, r, real_window  # noqa: F401


def opened(r, title):  # noqa: F811
    s = next(s for s in r.e.plan.sections if s.title == title)
    w = r.b.property("work")
    key = next(k for k, at in w._refs.items() if at.sec is s and at.kind in ("sec", "end"))
    w.open(key)
    QTest.qWait(30)
    r.fresh_enter()
    assert _front(r)["page"] == s.start_page
    return s


def old(r):  # noqa: F811
    r.key(K.Key_F12)
    assert r.win.property("workOn") is False


def test_chapters_found_while_he_is_elsewhere_do_not_bring_the_new_screen_up(r):  # noqa: F811
    r.win.setProperty("view", 4)
    while r.b._entries:
        r.b.removeBook(0)
    (r.e,) = r.b.add_paths([r.book])
    assert wait_until(lambda: ready(r.b, r.e) and r.e.quality_done and not r.e.parts_running)
    QTest.qWait(60)
    assert r.win.property("workOn") is False and r.win.property("view") == 4
    plan = _plan(r)
    r.key(K.Key_J)
    r.key(K.Key_L)
    assert _plan(r) == plan
    r.key(K.Key_F12)                                      # asked for: there it is
    r.key(K.Key_F12) if not r.win.property("workOn") else None
    assert r.win.property("workOn") is True and r.has_keys()


def test_going_to_chapters_brings_the_waiting_new_screen_up(r):  # noqa: F811
    r.win.setProperty("newScreen", False)
    r.win.setProperty("view", 4)
    r.win.setProperty("newScreen", True)
    QTest.qWait(30)
    assert r.win.property("workOn") is False
    r.win.setProperty("view", 0)
    QTest.qWait(30)
    assert r.win.property("workOn") is True


def test_review_over_the_new_screen_keeps_its_own_chapter(r):  # noqa: F811
    out = []
    for new in (False, True):
        r.add()
        if not new:
            old(r)
        rv = r.b.partsVm
        rv.openFor(2)
        QTest.qWait(40)
        name = rv.sectionTitle
        rv.renameChapter("Another name", "9")
        QTest.qWait(40)
        r.b.undoEdit()
        QTest.qWait(40)
        out.append((name, rv.sectionTitle, r.b._section().title))
        rv.cancel()
        rv.throwAway()
        r.gone()
    assert out[0] == out[1] and out[1][0] == out[1][1] == out[1][2]


def test_ctrl_shift_arrow_moves_the_end_as_in_the_old_screens(r):  # noqa: F811
    s = opened(r, TITLES[1])
    a, z = s.start_page, s.end_page
    r.key(K.Key_Left, CTRL | SHIFT)
    now = {s.title: (s.start_page, s.end_page) for s in r.e.plan.sections}
    assert now[TITLES[1]] == (a, z - 1) and now[TITLES[2]][0] == z and not _front(r)["draft"]
    r.key(K.Key_Right, CTRL | SHIFT)
    now = {s.title: (s.start_page, s.end_page) for s in r.e.plan.sections}
    assert now[TITLES[1]] == (a, z) and now[TITLES[2]][0] == z + 1


@pytest.mark.parametrize("field", ["titleField"])
def test_a_name_half_typed_in_the_old_panel_is_kept_on_f12(r, field):  # noqa: F811
    old(r)
    r.b.selectSection(1)
    QTest.qWait(40)
    r.key(K.Key_F2)
    box = r.win.activeFocusItem()
    assert box is not None and box.property("text") == TITLES[1]
    box.setProperty("text", "Half typed")
    r.key(K.Key_F12)
    QTest.qWait(40)
    assert r.win.property("workOn") is True and r.e.plan.sections[1].title == "Half typed"


def test_closing_with_a_move_not_kept_asks_once(r):  # noqa: F811
    s = opened(r, TITLES[1])
    page = s.start_page
    r.key(K.Key_Left)
    assert _front(r)["draft"]
    r.win.close()
    QTest.qWait(60)
    box = r.get("workMoveBox")
    assert r.win.isVisible() and box.property("visible")
    r.key(K.Key_Escape)                                   # do not close: the move is still there
    r.gone()
    assert _front(r)["draft"] and _front(r)["page"] == page - 1
    r.b.property("work").escape()
    assert r.e.plan.sections[1].start_page == page


def test_the_old_keys_act_on_the_chapter_in_front_after_a_part_was(r):  # noqa: F811
    w = r.b.property("work")
    s = opened(r, TITLES[1])
    rows = _front(r)["parts"]
    if not rows:
        pytest.skip("the made-up book has no parts here")
    w.open(rows[0]["key"])
    w.nameKey(3)
    opened(r, TITLES[1])
    assert r.b.partRowsVm.selected is False
    old(r)
    page = s.start_page
    r.key(K.Key_Right, CTRL)
    assert next(x for x in r.e.plan.sections if x.title == TITLES[1]).start_page == page + 1


# ---------------------------------------------------------------- answers: never unseen, never two at once

def questions(r):  # noqa: F811
    return r.b.property("work").property("needCount")


def in_doubt(r, *titles):  # noqa: F811
    from splitplus.models import Certainty
    for s in r.e.plan.sections:
        if s.title in titles:
            s.certainty, s.why = Certainty.CHECK, "The heading is not clear."
    r.b._refresh_plan()
    r.b.property("work").refresh()
    r.b.property("work").openNeed()
    QTest.qWait(40)
    r.fresh_enter()


def typed(r, name, text):  # noqa: F811
    box = r.drawn(name)
    box.forceActiveFocus()
    box.setProperty("text", text)
    return box


def test_two_presses_waiting_in_line_answer_one_question(r, monkeypatch):  # noqa: F811
    import time
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtGui import QKeyEvent
    in_doubt(r, TITLES[0], TITLES[1], TITLES[2])
    n = questions(r)
    w, yes = r.b.property("work"), r.b.renameSection
    real = w._go_on
    monkeypatch.setattr(w, "_go_on", lambda *a: (time.sleep(0.45), real(*a))[1])      # a large book: the answer takes long
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) * 2:
        QCoreApplication.postEvent(r.win, QKeyEvent(kind, K.Key_Return, Qt.KeyboardModifier.NoModifier))
    QTest.qWait(1200)
    assert questions(r) == n - 1


def test_a_refused_page_number_is_no_answer(r):  # noqa: F811
    in_doubt(r, TITLES[1])
    n, plan = questions(r), _plan(r)
    box = typed(r, "workStart", "999")
    r.get("workSide").setProperty("answered", 0)
    r.click(r.drawn("workYes"))
    assert questions(r) == n and _plan(r) == plan and "from 1 to" in r.said[-1]
    box = typed(r, "workStart", "999")
    r.key(K.Key_Return)
    assert box.property("activeFocus") and box.property("text") == "999"     # still his to put right
    r.fresh_enter()
    r.key(K.Key_Return)
    assert questions(r) == n and _plan(r) == plan


def test_a_typed_page_is_shown_before_the_button_accepts_it(r):  # noqa: F811
    in_doubt(r, TITLES[1])
    n, plan, page = questions(r), _plan(r), _front(r)["page"]
    typed(r, "workStart", str(page + 1))
    r.get("workSide").setProperty("answered", 0)
    r.click(r.drawn("workYes"))
    assert _front(r)["draft"] and _front(r)["page"] == page + 1 and questions(r) == n and _plan(r) == plan
    r.fresh_enter()
    r.key(K.Key_Return)
    assert questions(r) == n - 1 and r.e.plan.sections[1].start_page == page + 1


def test_nothing_is_answered_while_the_page_is_not_drawn(r, monkeypatch):  # noqa: F811
    import threading
    from splitplus.ui.models import PageProvider
    draw, gate = PageProvider._render, threading.Event()

    def slow(self, *a):                                   # a heavy scan: its pictures take their time
        gate.wait(20)
        return draw(self, *a)
    view = r.get("workView")
    monkeypatch.setattr(PageProvider, "_render", slow)
    monkeypatch.setattr(type(r), "fresh_enter", lambda *_: None)
    r.add()                                               # (the book again: nothing of it is drawn yet)
    in_doubt(r, TITLES[1])
    n = questions(r)
    QTest.qWait(30)
    assert view.property("drawn") is False, r.pictures()
    assert "Drawing" in r.drawn("workYes").property("text")
    view.setProperty("answeredAt", 0)
    r.key(K.Key_Return)
    assert questions(r) == n
    gate.set()
    monkeypatch.undo()
    r.fresh_enter()
    r.key(K.Key_Return)
    assert questions(r) == n - 1


def test_three_side_by_side_typed_page_and_untouched_box(r):  # noqa: F811
    w = r.b.property("work")
    w.openLook()
    QTest.qWait(40)
    r.fresh_enter()
    assert _front(r)["kind"] == "look"
    typed(r, "workCardPage_1", "99")
    r.get("workAll").setProperty("last", 0)
    r.click(r.drawn("workAll"))
    assert _front(r)["kind"] == "look" and not any(r.b.property("work").look["said"].startswith(x) for x in ("3 of", "2 of"))
    page = w.look["cards"][1]["page"]
    w.cardNudge(1, 1)
    QTest.qWait(40)
    assert w.look["cards"][1]["page"] == page + 1
    r.drawn("workCardName_1").forceActiveFocus()
    r.key(K.Key_Z, CTRL)
    assert w.look["cards"][1]["page"] == page


def test_a_press_goes_through_the_notice_to_the_page(r):  # noqa: F811
    from PySide6.QtCore import QPoint, QPointF
    opened(r, TITLES[1])
    r.b.property("work").newPart()
    QTest.qWait(40)
    r.fresh_enter()
    r.b.message.emit("A notice that lies over the foot of the page, long enough to be wide enough to cover it")
    QTest.qWait(60)
    toast, paper = r.drawn("workNotice"), r.drawn("workPaper")
    assert toast.property("visible")
    assert r.get("toast").property("visible") is False
    y = toast.property("y") + toast.property("height") / 2
    top = paper.mapToScene(QPointF(0, 0))
    assert top.y() < y < top.y() + paper.height()
    x = top.x() + paper.width() / 2
    assert toast.property("x") < x < toast.property("x") + toast.property("width")
    before = (_front(r)["page"], _front(r)["y"])
    said = len(r.said)
    QTest.mouseClick(r.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(x), int(y)))
    QTest.qWait(60)
    assert (_front(r)["page"], _front(r)["y"]) != before or len(r.said) > said


def test_the_export_question_counts_what_the_list_counts(r):  # noqa: F811
    from splitplus.models import Suggestion
    if True:
        for s in r.e.plan.sections:
            s.certainty = type(s.certainty).SURE
        r.e.page_doubts.clear()
        r.e.plan.suggestions = [Suggestion(3, "Averages", why="Named in the contents."), Suggestion(None, "Series")]
        r.b._refresh_plan()
        r.b.property("work").refresh()
        n = r.b.property("work").not_found()
        assert n == 2
        r.key(K.Key_E, CTRL)
        line = next(x for x in r.b.exportCheck.lines if x["key"] == "questions")
        assert str(questions(r)) in line["strong"] + line["text"]


def test_held_undo_takes_back_one_step(r):  # noqa: F811
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QCoreApplication, QEvent
    r.b.selectSection(1)
    for name in ("One", "Two", "Three"):
        r.b.renameSection(name, "2")
    n = len(r.b._undo[r.e.uid])
    r.key(K.Key_Z, CTRL)
    for _ in range(5):
        QCoreApplication.sendEvent(r.win, QKeyEvent(QEvent.Type.KeyPress, K.Key_Z, CTRL, "", True))
    assert len(r.b._undo[r.e.uid]) == n - 1


def test_a_page_question_has_the_pages_own_menu(r):  # noqa: F811
    w = r.b.property("work")
    from splitplus.quality import NeedsYou
    r.e.page_doubts.append(NeedsYou(9, "Very faint page: blank, or too light to read."))
    r.b._refresh_plan()
    w.refresh()
    opened(r, TITLES[1])
    at = next(x for x in w.asked if x.kind == "page")
    key = next(k for k, x in w._refs.items() if x.kind == "page")
    ids = [x["id"] for x in w.menu(key, 0, 0.0)]
    assert {"open", "pg:right", "pg:out", "pg:start"} <= set(ids) and "here" not in ids
    w.menuDo("open")
    assert w.front["kind"] == "page" and w.front["page"] == at.page
    ids = [x["id"] for x in w.menu(w.front["key"], 0, 0.0)]
    assert "open" not in ids and "pg:right" in ids
