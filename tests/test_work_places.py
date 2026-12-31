"""The places over the new working screen, joined to it (29 Dec 2026): how each opens, that its keys never reach
the screen under it, and the way back. Real app, off-screen, a made-up book (the window of test_work_window)."""
import os

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest

from tests.test_ui_wiring import TITLES, wait_until
from tests.test_work_window import ALT, B, CTRL, K, NONE, SHIFT, _front, _plan, problems, r, real_window, walk  # noqa: F401
from tests.test_work_window_review import opened


def view(r):  # noqa: F811
    return r.get("workView")


def panel(r):  # noqa: F811
    return view(r).property("panel")


def shot(r, name):  # noqa: F811
    """A picture of the window to look at, when SPLITPLUS_SHOTS names a folder."""
    if os.environ.get("SPLITPLUS_SHOTS"):
        QTest.qWait(400)
        r.win.grabWindow().save(os.path.join(os.environ["SPLITPLUS_SHOTS"], name + ".png"))


def steps(r):  # noqa: F811
    return len(r.b._undo.get(r.e.uid, []))


# ---------------------------------------------------------------- the table

def test_the_table_opens_on_what_is_in_front_and_closing_it_finds_the_screen_as_it_was(r):  # noqa: F811
    s = opened(r, TITLES[1])
    r.key(K.Key_Tab)
    shot(r, "table")
    assert panel(r) == "table" and r.b.workTable.here()["page"] == s.start_page and r.b.workTable.shown
    assert not r.shows("workList") and not r.shows("workLarge")
    r.key(K.Key_Down)
    r.key(K.Key_PageDown)
    assert _front(r)["page"] == s.start_page              # the screen under it has not moved
    r.key(K.Key_Tab)
    assert panel(r) == "" and not r.b.workTable.shown and _front(r)["page"] == s.start_page and r.has_keys()
    r.fresh_enter()
    before = _front(r)["page"]
    r.key(K.Key_Right)
    assert _front(r)["draft"] and _front(r)["page"] == before + 1
    r.key(K.Key_Escape)


def test_a_change_in_the_table_is_one_step_and_the_bars_undo_takes_it_back(r):  # noqa: F811
    opened(r, TITLES[1])
    was, n = _plan(r), steps(r)
    r.key(K.Key_Tab)
    r.key(K.Key_L)                                        # not saved
    assert steps(r) == n + 1 and _plan(r) != was and panel(r) == "table"
    r.click(r.drawn("workUndo"))
    assert _plan(r) == was and panel(r) == "table"
    r.key(K.Key_Y, CTRL)
    assert _plan(r) != was
    r.key(K.Key_Z, CTRL)
    assert _plan(r) == was


@pytest.mark.parametrize("leave", ["F12", "Table", "All parts"])
def test_a_name_half_typed_in_the_table_is_kept_when_he_leaves(r, leave):  # noqa: F811
    s = opened(r, TITLES[1])
    n = steps(r)
    r.key(K.Key_Tab)
    r.key(K.Key_F2)
    for k in (K.Key_J, K.Key_L):                          # letters: into the box, never onto the book
        r.key(k)
    if leave == "F12":
        r.key(K.Key_F12)
    else:
        r.click(r.drawn({"Table": "workOneByOne", "All parts": "workNoun_parts"}[leave]))
    QTest.qWait(30)
    now = next(x for x in r.e.plan.sections if x.start_page == s.start_page)
    assert now.title.lower() == "jl" and steps(r) == n + 1, (now.title, r.said)
    assert r.b.workTable.shown is False
    if leave == "F12":
        r.key(K.Key_F12)
        assert panel(r) == "table" and r.b.workTable.shown


def test_a_row_opens_with_its_pages_and_a_new_one_is_placed_on_the_working_screen(r):  # noqa: F811
    opened(r, TITLES[0])
    r.key(K.Key_Tab)
    r.key(K.Key_PageDown)
    page = r.b.workTable.here()["page"]
    r.b.workTable.leaving.emit("chapter", page, 0.0)
    QTest.qWait(30)
    assert panel(r) == "" and _front(r)["page"] == page
    r.key(K.Key_Tab)
    r.key(K.Key_C)
    assert panel(r) == "" and _front(r)["kind"] == "new"
    r.key(K.Key_Tab)                                      # one thing at a time
    assert panel(r) == "" and _front(r)["kind"] == "new" and "Place the new one first" in r.said[-1]
    r.key(K.Key_Escape)
    assert _front(r)["kind"] != "new"


def test_no_key_of_the_table_reaches_the_screen_under_it(r):  # noqa: F811
    opened(r, TITLES[1])
    r.key(K.Key_Tab)
    front = _front(r)["key"]
    for key in (K.Key_Up, K.Key_Down, K.Key_Home, K.Key_End, K.Key_PageUp, K.Key_Space, K.Key_X):
        r.key(key)
        assert _front(r)["key"] == front and panel(r) == "table"
    r.b.workTable.first()
    row = r.b.workTable.here()
    r.key(K.Key_Down, ALT)                                # another book: there is none, nothing moves
    assert r.b.workTable.here() == row


def test_the_menu_of_a_row_answers_to_the_table(r):  # noqa: F811
    opened(r, TITLES[1])
    r.key(K.Key_Tab)
    r.key(K.Key_Menu)
    menu = r.get("workMenu")
    assert menu.property("visible") and view(r).property("busy")
    r.key(K.Key_Escape)
    assert not menu.property("visible") and panel(r) == "table"
    r.key(K.Key_Menu)
    entry = r.drawn("workEntry_rename", menu.property("contentItem"))
    r.click(entry)
    QTest.qWait(40)
    at = r.win.activeFocusItem()
    assert at is not None and at.property("isTextBox") and r.b.workTable.shown      # its box has the keys
    r.key(K.Key_Escape)


def test_a_waiting_book_does_not_take_the_screen_while_a_place_is_open(r):  # noqa: F811
    r.e.added_at = r.b._at_work()
    assert r.b._screen_free(r.e) is True
    for key in (K.Key_Tab, K.Key_W):
        r.key(key)
        r.e.added_at = r.b._at_work()
        assert r.b._screen_free(r.e) is False
        r.key(K.Key_Escape)
        r.e.added_at = r.b._at_work()
        assert r.b._screen_free(r.e) is True


def test_closing_the_window_with_a_move_in_the_table_asks_first(r):  # noqa: F811
    opened(r, TITLES[1])
    r.key(K.Key_Tab)
    was = _plan(r)
    r.key(K.Key_Right)
    assert r.b.workTable.mark["draft"]
    r.win.close()
    QTest.qWait(300)
    box = r.get("workMoveBox")
    assert box.property("visible") and r.win.isVisible() and TITLES[1] in box.property("heading")
    r.key(K.Key_Escape)
    r.gone()
    assert r.win.isVisible() and _plan(r) == was


# ---------------------------------------------------------------- All parts

def act_kinds(w):
    """The list of each kind with all its pages: the table of all parts leads to it."""
    w.key(K.Key_W)
    w.b.partsTable.going.emit("kindPages")
    QTest.qWait(30)


def test_all_parts_from_the_table_goes_back_to_the_table_and_the_list_beside_it_leads_out(r):  # noqa: F811
    opened(r, TITLES[1])
    r.key(K.Key_W)                       # (since 31 Dec 2026 W opens the table of all parts, on his yes)
    shot(r, "allparts")
    assert panel(r) == "allparts" and not r.shows("workLarge")
    r.key(K.Key_Tab)
    assert panel(r) == "table"
    r.key(K.Key_W)
    r.key(K.Key_Escape)
    assert panel(r) == "table"
    r.key(K.Key_Escape)
    assert panel(r) == "" and r.has_keys()
    act_kinds(r)
    assert panel(r) == "kinds" and r.shows("workList") and not r.shows("workLarge")
    row = next(c for c in walk(r.get("workList")) if c.property("r") and c.isVisible() and (c.property("r").toVariant()
               if hasattr(c.property("r"), "toVariant") else c.property("r")).get("title") == TITLES[2])
    r.click(row)
    assert panel(r) == "" and _front(r)["page"] == next(s for s in r.e.plan.sections if s.title == TITLES[2]).start_page


def test_a_page_in_all_parts_opens_that_part(r):  # noqa: F811
    opened(r, TITLES[1])
    act_kinds(r)
    k = r.b.workKinds
    assert k.count > 0
    while all(x["top"] for x in k.starts):
        r.key(K.Key_Down)
    x = next(x for x in k.starts if not x["top"])
    k.opening.emit("part", x["page"], x["y"])
    QTest.qWait(30)
    assert panel(r) == "" and _front(r)["kind"] == "part" and (_front(r)["page"], round(_front(r)["y"], 3)) == (x["page"], round(x["y"], 3))


def test_the_notice_stands_clear_of_the_table_at_both_sizes(r):  # noqa: F811
    for size in ((1266, 689), (1100, 640)):
        r.win.resize(*size)
        view(r).property("panel") or r.key(K.Key_Tab)
        QTest.qWait(60)
        r.b.message.emit("A short notice.")
        QTest.qWait(30)
        note = r.drawn("workNotice")
        left = r.get("workTable").property("leftW")
        assert note.x() >= left and note.x() + note.width() <= size[0]
        shot(r, f"table_{size[0]}")
    r.win.resize(1266, 689)


def test_f8_leads_out_of_a_place_to_the_next_question_and_undo_works_there(r):  # noqa: F811
    r.key(K.Key_W)
    r.key(K.Key_F8)
    assert panel(r) == ""
    was, n = _plan(r), steps(r)
    for place in ("allparts", "kinds"):
        r.key(K.Key_W) if place == "allparts" else act_kinds(r)
        r.key(K.Key_L)
        assert steps(r) == n + 1
        r.key(K.Key_Z, CTRL)
        assert _plan(r) == was and panel(r) == place
        r.key(K.Key_Escape)
