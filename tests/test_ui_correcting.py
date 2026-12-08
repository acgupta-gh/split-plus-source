"""Correcting a plan (his report of 8 Dec 2026: "very confusing"): rename a
chapter (name and number), type the page a chapter starts or ends on, join a
chapter to the one before, and undo any of it. Backend only: no window."""
from __future__ import annotations

import pytest

from splitplus.ui.app import create_app
from splitplus.ui.mock import build_mock_books, build_mock_library
from splitplus.ui.models import Backend


@pytest.fixture(scope="module")
def qapp():
    return create_app(["test"])


@pytest.fixture
def b(qapp):
    backend = Backend(build_mock_books(), demo=True, library=build_mock_library(), check_updates=False)
    backend.said = []
    backend.message.connect(backend.said.append)
    backend.selectBook(0)
    backend.selectSection(3)
    yield backend
    backend.shutdown()


def secs(b):
    return b._entry().plan.sections


def test_rename_sets_name_and_number_and_undo_puts_them_back(b):
    s = secs(b)[3]
    old_title, old_number = s.title, s.number
    b.renameSection("  Journal   Entries ", "8")
    assert (s.title, s.number) == ("Journal Entries", "8")
    assert b.sectionTitle == "Journal Entries" and b.sectionNumber == "8"
    assert b._sections.rows[3]["title"] == "Journal Entries"
    assert "Renamed" in b.said[-1] and b.undoText.startswith("Undo renaming")
    b.undoEdit()
    s = secs(b)[3]
    assert (s.title, s.number) == (old_title, old_number) and b.undoText == ""


def test_a_name_with_no_letters_or_a_bad_number_is_refused(b):
    s = secs(b)[3]
    before = (s.title, s.number)
    b.renameSection("  ", "")
    b.renameSection("Journal", "8a")
    assert (s.title, s.number) == before and b.undoText == ""
    assert len(b.said) == 2


def test_a_typed_start_page_moves_the_one_before_with_it(b):
    s, prev = secs(b)[3], secs(b)[2]
    start, prev_end = s.start_page, prev.end_page
    b.moveStartTo(start - 2)
    assert s.start_page == start - 2 and prev.end_page == start - 3
    assert b._entry().plan.check() == []
    assert f"now starts on page {start - 2}" in b.said[-1] and f"ends on page {start - 3}" in b.said[-1]
    b.undoEdit()
    s, prev = secs(b)[3], secs(b)[2]
    assert (s.start_page, prev.end_page) == (start, prev_end)


def test_a_start_typed_at_or_before_the_one_before_is_refused_with_the_way_out(b):
    s, prev = secs(b)[3], secs(b)[2]
    before = (s.start_page, prev.start_page, prev.end_page)
    b.moveStartTo(prev.start_page)
    assert (s.start_page, prev.start_page, prev.end_page) == before
    assert "Join with the one before" in b.said[-1] and b.undoText == ""


def test_a_typed_end_page_moves_the_one_after_with_it(b):
    s, nxt = secs(b)[3], secs(b)[4]
    end = s.end_page
    b.moveEndTo(end + 1)
    assert s.end_page == end + 1 and nxt.start_page == end + 2
    assert b._entry().plan.check() == []
    assert f"now ends on page {end + 1}" in b.said[-1]
    b.moveEndTo(nxt.end_page)                     # would swallow the next one: refused
    assert s.end_page == end + 1 and "Join with next" in b.said[-1]


def test_join_with_the_one_before_and_undo(b):
    n = len(secs(b))
    prev, s = secs(b)[2], secs(b)[3]
    keep_title, end = prev.title, s.end_page
    assert b.canJoinBefore
    b.mergeWithPrevious()
    assert len(secs(b)) == n - 1
    joined = secs(b)[2]
    assert joined.title == keep_title and joined.end_page == end and b.selectedSection == 2
    assert "one file" in b.said[-1]
    b.undoEdit()
    assert len(secs(b)) == n and secs(b)[3].title == s.title and b.selectedSection == 3


def test_the_first_section_has_nothing_before_it_to_join(b):
    b.selectSection(0)
    n = len(secs(b))
    assert not b.canJoinBefore
    b.mergeWithPrevious()
    assert len(secs(b)) == n and "nothing before it" in b.said[-1]


def test_undo_steps_back_one_edit_at_a_time(b):
    s = secs(b)[3]
    title, start = s.title, s.start_page
    b.renameSection("First name", s.number or "")
    b.moveStartTo(start - 1)
    b.undoEdit()                                  # the move goes, the name stays
    s = secs(b)[3]
    assert s.start_page == start and s.title == "First name"
    b.undoEdit()
    assert secs(b)[3].title == title
