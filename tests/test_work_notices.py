"""The notices of the new screens (29 Dec 2026): what Split+ wants to say about a book stands under one button, the
most important first; reading one changes nothing, and each button does what the old notice bar's did."""
import copy
from types import SimpleNamespace

import pytest
from PySide6.QtTest import QTest

from splitplus.models import ListedChapter
from tests.test_notice_bar import _add_join, _add_learned
from tests.test_ui_wiring import wait_until
from tests.test_work_home_window import up
from tests.test_work_places import panel, steps
from tests.test_work_window import K, _front, _plan, problems, r, real_window  # noqa: F401


@pytest.fixture
def n(r):  # noqa: F811
    """The contents page lists a chapter 2 that is not in the plan: "the chapters do not add up"."""
    p = r.e.plan
    starts = [s.start_page for s in p.sections]
    p.listed = [ListedChapter(str(i), s.title, f"{i}.1 - {i}.9", s.start_page, s.page_count) for i, s in enumerate(p.sections, 1)]
    p.listed[1].page = None
    del p.sections[1]
    p.sections[0].end_page = starts[2] - 1
    for s, no in zip(p.sections, (1, 3)):
        s.number = str(no)
    r.b._refresh_plan()
    QTest.qWait(80)
    assert r.b.mismatchText
    yield r
    r.e.join, r.b._join_suggest = None, []


def names(w):
    """The entries of the notices' menu, opened by the button."""
    w.click(w.drawn("workNotices"))
    menu = w.get("workBarMenu")
    assert menu.property("visible")
    out = [x["id"].split(":")[1] for x in menu.property("lines").toVariant() if x["id"]]
    w.key(K.Key_Escape)
    return out


def read(w, which):
    w.click(w.drawn("workNotices"))
    w.click(w.drawn("workEntry_notice:" + which, w.get("workBarMenu").property("contentItem")))
    QTest.qWait(40)
    box = w.get("workNoticeBox")
    assert box.property("visible")
    QTest.qWait(320)                                           # (Enter just after it opened is no answer)
    return box


def press(w, name):
    w.click(w.drawn(name, w.get("workNoticeBox").property("contentItem")))
    QTest.qWait(60)


def test_the_most_important_comes_first_and_every_one_is_reached(n):
    place = n.drawn("workLarge").mapToScene(n.drawn("workLarge").boundingRect().topLeft()) if n.shows("workLarge") else None
    assert names(n) == ["mismatch"]
    _add_join(n.b)
    _add_learned(n.b, n.e)
    n.e.join = SimpleNamespace(parts=["a_P1.pdf", "a_P2.pdf"])
    n.e.plan.sections[-1].end_page = n.e.plan.page_count + 5
    n.b._refresh_plan()
    QTest.qWait(60)
    assert names(n) == ["problem", "mismatch", "join", "learned", "parts"]
    button = n.drawn("workNotices")
    assert button.property("text") == "Notices 5"
    end = button.mapToScene(button.boundingRect().bottomRight())
    assert end.x() <= n.win.width() and end.y() <= 44            # it lies in the bar: nothing under it moves
    if place is not None:
        assert n.drawn("workLarge").mapToScene(n.drawn("workLarge").boundingRect().topLeft()) == place


def test_reading_them_changes_nothing_and_enter_closes(n):
    _add_join(n.b)
    _add_learned(n.b, n.e)
    plan, front = _plan(n), _front(n)["key"]
    for which in ("mismatch", "join", "learned"):
        box = read(n, which)
        assert box.property("text")
        n.key(K.Key_Escape)
        n.gone()
    assert _plan(n) == plan and steps(n) == 0 and _front(n)["key"] == front and n.has_keys()
    assert [x for x in names(n)] == ["mismatch", "join", "learned"]


def test_undo_learned_and_not_parts_do_what_they_did(n):
    n.e.plan.listed = []
    _add_learned(n.b, n.e)
    n.e.engine_plan = (copy.deepcopy(n.e.plan.sections), [])
    n.e.plan.sections[0].title = "Changed by learning"
    read(n, "learned")
    n.key(K.Key_Return)                                        # Enter only closes: it never undoes his fixes
    n.gone()
    assert n.e.plan.sections[0].title == "Changed by learning"
    read(n, "learned")
    press(n, "workAskSecond")
    assert n.e.plan.sections[0].title != "Changed by learning"
    n.gone()
    _add_join(n.b)
    read(n, "join")
    press(n, "workAskSecond")
    assert n.b.joinSuggestion == "" and not n.shows("workNotices")


def test_the_chapters_do_not_add_up_leads_to_typing_the_starts(n):
    read(n, "mismatch")
    n.key(K.Key_Return)
    QTest.qWait(80)
    assert n.b.chapterTable.isOpen
    n.key(K.Key_Escape)
    n.gone()
    assert wait_until(lambda: n.has_keys(), 5) and panel(n) == ""


def test_no_notice_no_button(n):
    n.e.plan.listed = []
    n.b._refresh_plan()
    QTest.qWait(60)
    assert n.b.mismatchText == "" and not n.shows("workNotices") and not up(n, "workNoticeBox")
