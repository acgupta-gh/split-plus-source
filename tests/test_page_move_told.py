"""A move of pages that a later edit breaks is said when the edit happens, not first at the
export (26 Dec 2026). Off-screen; the made-up book of test_part_left_out."""
from __future__ import annotations

import pytest

from splitplus.export import ExportOptions, export_book
from tests.test_part_left_out import book, told  # noqa: F401
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: F401


def swap(b, page):
    b.selectPage(page)
    b.movePageBy(1)
    told(b)
    b.said.clear()


def test_moving_a_start_into_moved_pages_is_said_at_once(book):  # noqa: F811
    b, e = book
    for s in e.plan.sections:
        s.subsections = []
    b._refresh_plan()
    b.selectSection(1)
    swap(b, 6)                                              # pages 6 and 7 change places in chapter 2
    assert b.exportWhyNot == ""
    b.moveStartTo(7)
    text = told(b)
    assert "move of pages 6, 7 no longer fits" in text and "Nothing was written" not in text, b.said
    assert "no longer fits" in b.exportWhyNot and not b.exportEnabled
    b.said.clear()
    b.renameSection("Two again", "2")                            # another edit: not said a second time
    assert "no longer fits" not in told(b)
    b.moveStartTo(6)                                        # put back: it fits again
    told(b)
    assert b.exportWhyNot == "" and b.exportEnabled


def test_undo_makes_it_fit_again(book):  # noqa: F811
    b, e = book
    for s in e.plan.sections:
        s.subsections = []
    b._refresh_plan()
    b.selectSection(1)
    swap(b, 6)
    b.moveStartTo(7)
    assert "no longer fits" in told(b)
    b.undoEdit()
    told(b)
    assert b.exportWhyNot == ""


def test_what_the_screen_says_is_what_the_export_does(book, tmp_path):  # noqa: F811
    """Every start of chapter 2, with pages 6-7 swapped: refused by both or by neither."""
    b, e = book
    for s in e.plan.sections:
        s.subsections = []
    b._refresh_plan()
    b.selectSection(1)
    swap(b, 6)
    seen = set()
    for page in (2, 3, 4, 5, 6, 7, 8):
        b.moveStartTo(page)
        told(b)
        assert e.plan.sections[1].start_page == page
        r = export_book(e.plan, e.plan.pdf_path, tmp_path / f"x{page}", ExportOptions())
        assert r.ok == (b.exportWhyNot == ""), (page, r.message, b.exportWhyNot)
        seen.add(r.ok)
    assert seen == {True, False}


def test_a_move_only_the_parts_refuse_leaves_export_chapters_open(book, tmp_path):  # noqa: F811
    """Page 2 opens the MCQs: put before page 1, the part files cannot be made, the chapters can."""
    b, e = book
    b.selectSection(0)
    b.selectPage(1)
    b.movePageBy(1)
    text = told(b)
    assert "no longer fits" in text and "chapters + parts cannot be exported" in text, b.said
    assert b.exportEnabled and b.exportWhyNot == ""
    alone = export_book(e.plan, e.plan.pdf_path, tmp_path / "x", ExportOptions(drawn_parts=False))
    parts = export_book(e.plan, e.plan.pdf_path, tmp_path / "y", ExportOptions(subsection_files=True))
    assert alone.ok and not parts.ok and "no longer fits" in parts.message, (alone.message, parts.message)


def test_a_book_without_page_moves_is_not_looked_at(book, monkeypatch):  # noqa: F811
    from splitplus.ui import backend_edits as models
    if not hasattr(models, "page_edits_refused"):
        pytest.fail("not built yet")
    monkeypatch.setattr(models, "page_edits_refused", lambda *a: pytest.fail("asked for nothing"))
    b, _e = book
    b._refresh_plan()
