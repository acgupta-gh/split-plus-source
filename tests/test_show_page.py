"""A page opened only to be read (30 Dec 2026): page 7, the contents list, could not be opened in the new screens."""
from __future__ import annotations

import pytest

from tests.test_still_works_files import book_state
from tests.test_ui_wiring import make_backend, own_appdata, qapp      # noqa: F401
from tests.test_work_same_as_before import desk      # noqa: F401
from tests.test_work_vm import d      # noqa: F401  (the fixture)


def test_a_small_page_of_the_front_pages_opens_large(d):
    w = d.w
    d.open("Front pages")
    before = book_state(d.b, d.e)
    w.goPage(2)
    f = w.front
    assert (f["shown"], f["page"], f["heading"], f["yes"]) == (True, 2, "Page 2", "Go back")
    assert not f["line"] and not f["draft"] and any(x["cur"] and x["page"] == 2 for x in f["near"])
    w.step(1)
    assert w.front["page"] == 3 and w.front["shown"]
    w.step(-1)
    w.yes()
    assert w.front["heading"] == "Front pages" and book_state(d.b, d.e) == before


@pytest.mark.parametrize("leave", ["yes", "escape"])
def test_from_a_chapter_the_menu_shows_a_page_and_enter_comes_back(d, leave):
    w = d.w
    s = next(s for s in d.e.plan.sections if s.number and s.end_page > s.start_page + 2)
    w.openPlace("chapter", s.start_page, s.start_y)
    key, page, before = w.front["key"], s.start_page + 2, book_state(d.b, d.e)
    assert "large" in [x["id"] for x in w.menu("page", page, 0.3)]
    w.menuDo("large")
    assert w.front["shown"] and w.front["page"] == page and book_state(d.b, d.e) == before
    w.showPage(page + 1)                                             # another one from there: still back to the chapter
    getattr(w, leave)()
    assert w.front["key"] == key and book_state(d.b, d.e) == before
    assert "large" not in [x["id"] for x in w.menu("page", s.start_page, 0.3)]      # (it is large already)


def test_a_page_shown_can_be_turned_and_left_out_and_undone(d):
    w = d.w
    d.open("Front pages")
    w.goPage(2)
    before = book_state(d.b, d.e)
    w.turn(90)
    assert w.front["shown"] and w.front["page"] == 2 and d.b.pageTurns.get("2") == 90
    w.leavePage()
    assert w.front["leftOut"] and w.front["page"] == 2
    w.undo()
    w.undo()
    assert book_state(d.b, d.e) == before


def test_opened_from_all_pages_a_front_page_is_shown_and_a_chapter_page_opens_its_chapter(d):
    w = d.w
    w.openPage(2)
    assert w.front["shown"] and w.front["page"] == 2
    s = next(s for s in d.e.plan.sections if s.number and s.end_page > s.start_page)
    w.openPage(s.start_page + 1)
    assert not w.front["shown"] and w.front["page"] == s.start_page


def test_pages_outside_the_book_and_a_new_one_being_placed_are_left_alone(d):
    w = d.w
    d.open("Front pages")
    for page in (0, d.e.plan.page_count + 1):
        w.showPage(page)
        assert not w.front["shown"]
    s = next(s for s in d.e.plan.sections if s.number and s.end_page > s.start_page)
    w.openPlace("chapter", s.start_page, s.start_y)
    w.newChapter()
    w.showPage(2)
    assert w.front["kind"] == "new"
