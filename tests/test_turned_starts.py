"""A chapter that begins part-way down a page turned after the part search read it (16 Dec 2026).

The fault (found 11 Dec, fixed 16 Dec): the part search measures where a chapter that
begins on the page its previous chapter ends on really starts (finder.refine_start). A page
turned later (by him, Undo, or the page checks, which finish after the part search) kept
that cut, measured on the print as it was before the turn: the chapter file began, and the
one before it ended, in the wrong place. Same class as the guessed part lines (2.7.1,
test_turned_parts.py).

Made-up book: chapter 1 on pages 1-4, chapter 2 from part-way down page 4 (six lines of
chapter 1 above its heading) to page 7, chapter 3 on pages 8-10. Off-screen; nothing on his screen.
"""
import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402,F401

from splitplus.models import (BookPlan, Certainty, FixKind, PageFix, Section, SectionKind,  # noqa: E402
                              SubKind, SubSection)
from splitplus.subsections import find_subsections  # noqa: E402
from splitplus.ui import turnedparts as tp  # noqa: E402
from tests.test_parts import _ink_free  # noqa: E402
from tests.test_ui_wiring import _export, make_backend, own_appdata, qapp, ready, wait_until  # noqa: E402,F401

TITLES = ["Sets and Functions", "Trigonometric Ratios", "Coordinate Geometry"]
LAST_OF_1 = "the last line of chapter one"


def make_book(path, stored: int = 0):
    """stored: page 4 is kept in the file turned by that much (scanned sideways / upside down)."""
    doc = pymupdf.open()
    for p in range(1, 11):
        pg = doc.new_page(width=420, height=595)
        if p in (1, 8):
            pg.insert_text((50, 90), f"CHAPTER {1 if p == 1 else 3}", fontsize=14)
            pg.insert_text((50, 125), TITLES[0 if p == 1 else 2], fontsize=22)
            for i in range(16):
                pg.insert_text((50, 170 + i * 20), f"Chapter one text, line {i + 1} of page 1.", fontsize=10)
        elif p == 4:
            for i in range(6):
                text = LAST_OF_1 if i == 5 else f"Chapter one text, line {i + 1} of page 4."
                pg.insert_text((50, 80 + i * 20), text, fontsize=10)
            pg.insert_text((50, 262), "CHAPTER 2", fontsize=14)
            pg.insert_text((50, 297), TITLES[1], fontsize=22)
            for i in range(11):
                pg.insert_text((50, 340 + i * 20), f"Chapter two text, line {i + 1} of page 4.", fontsize=10)
        else:
            c = "one" if p < 4 else "two" if p < 8 else "three"
            for i in range(22):
                pg.insert_text((50, 80 + i * 20), f"Chapter {c} text, line {i + 1} of page {p}.", fontsize=10)
        pg.insert_text((200, 575), str(p), fontsize=9)
        if p == 4 and stored:
            pg.set_rotation(stored)
    doc.set_toc([[1, TITLES[0], 1], [1, TITLES[1], 4], [1, TITLES[2], 8]])   # for the app's chapter finder
    doc.save(path)
    return path


def _plan(path) -> BookPlan:
    plan = BookPlan(str(path), "x", 10, sections=[
        Section(1, 3, SectionKind.CHAPTER, TITLES[0], "1", Certainty.SURE),
        Section(4, 7, SectionKind.CHAPTER, TITLES[1], "2", Certainty.SURE),
        Section(8, 10, SectionKind.CHAPTER, TITLES[2], "3", Certainty.SURE)])
    return find_subsections(str(path), plan)


def _turn(plan: BookPlan, page: int, deg: int) -> None:
    plan.fixes.append(PageFix(page, FixKind.ROTATE, deg, "Turned by you", True))


def _again(plan: BookPlan, measured=None) -> list:
    pages = tp.stale_pages(plan, measured or {})
    got, failed = tp.read_pages(plan.pdf_path, pages, tp.turns_of(plan))
    moves = tp.remeasure_starts(plan, got, failed)
    tp.merge(plan, got, failed)
    return moves


def _starts_right(plan: BookPlan, path, turn: int) -> float:
    """Chapter 2 begins part-way down page 4 in white space between the two chapters'
    print, on the page as exported; chapter 1 ends there; the plan holds together."""
    a, b = plan.sections[:2]
    assert b.start_page == 4 and 0.05 < b.start_y < 0.95
    assert (a.end_page, a.end_y) == (4, b.start_y)
    with pymupdf.open(path) as d:
        assert _ink_free(d[3], turn, b.start_y)
    assert not plan.check(), plan.check()
    return b.start_y


def test_upright_the_finder_cuts_above_the_heading(tmp_path):
    path = make_book(tmp_path / "b.pdf")
    plan = _plan(path)
    y = _starts_right(plan, path, 0)
    assert 0.30 < y < 0.42                       # below chapter one's last line (180 pt of 595), above "CHAPTER 2" (262)


def test_a_page_stored_upside_down_turned_upright_is_measured_again(tmp_path):
    """Scanned upside down; the turn comes after the part search (his, or the page checks')."""
    path = make_book(tmp_path / "b.pdf", stored=180)
    plan = _plan(path)
    before = plan.sections[1].start_y
    _turn(plan, 4, 180)
    assert 4 in tp.stale_pages(plan, {})
    moves = _again(plan)
    assert [m.page for m in moves] == [4] and abs(moves[0].old - before) < 1e-9
    y = _starts_right(plan, path, 180)
    assert 0.30 < y < 0.42 and abs(y - before) > 0.05   # (the old cut would sit elsewhere)


def test_a_sideways_page_turned_upright_gets_its_part_way_start(tmp_path):
    path = make_book(tmp_path / "b.pdf", stored=90)
    plan = _plan(path)
    assert plan.sections[1].start_y == 0.0       # sideways: the heading is not read; it starts with the page
    _turn(plan, 4, 270)
    (m,) = _again(plan)
    assert m.old == 0.0 and not m.lost
    y = _starts_right(plan, path, 270)
    assert 0.30 < y < 0.42
    assert plan.sections[1].certainty == Certainty.SURE


def test_an_upright_page_turned_sideways_starts_with_the_page_and_asks(tmp_path):
    path = make_book(tmp_path / "b.pdf")
    plan = _plan(path)
    _turn(plan, 4, 90)
    (m,) = _again(plan)
    a, b = plan.sections[:2]
    assert m.lost and b.start_y == 0.0 and (a.end_page, a.end_y) == (3, 1.0)   # nothing cut through print
    assert b.certainty == Certainty.CHECK and "not found on the page as it now is" in b.why
    assert "part-way down page 4" not in b.why   # the old measurement's words go with it
    assert not plan.check()


def test_turned_back_the_start_comes_back(tmp_path):
    path = make_book(tmp_path / "b.pdf")
    plan = _plan(path)
    y0 = plan.sections[1].start_y
    _turn(plan, 4, 90)
    _again(plan)
    plan.fixes[-1].applied = False               # undone: upright again
    (m,) = _again(plan, {4: 90})
    assert abs(plan.sections[1].start_y - y0) < 1e-6 and not m.lost


def test_the_parts_follow_the_new_start(tmp_path):
    """The chapter's opening part moves with it; a guess of chapter 1 on page 4 below the
    new end, and one of chapter 2 above the new start, go."""
    path = make_book(tmp_path / "b.pdf", stored=180)
    plan = _plan(path)
    a, b = plan.sections[:2]
    old = b.start_y
    b.subsections = [SubSection(4, old, SubKind.THEORY, "Theory", Certainty.SURE, "", "Theory"),
                     SubSection(6, 0.5, SubKind.OBJECTIVE, "MCQs", Certainty.SURE, "", "MCQs")]
    a.subsections = [SubSection(1, 0.0, SubKind.THEORY, "Theory", Certainty.SURE, "", "Theory"),
                     SubSection(4, max(0.06, old - 0.02), SubKind.EXERCISES, "Exercises", Certainty.SURE, "", "Ex")]
    _turn(plan, 4, 180)
    tp.remeasure_starts(plan, *tp.read_pages(path, [4], {4: 180}))
    y = b.start_y
    assert b.subsections[0].start_y == y                     # the opening part begins with the chapter
    assert all((x.start_page, x.start_y) < (4, y) for x in a.subsections)
    assert all((x.start_page, x.start_y) >= (4, y) for x in b.subsections)
    assert not plan.check()


def test_his_own_line_on_that_page_keeps_the_start_and_asks(tmp_path):
    path = make_book(tmp_path / "b.pdf")
    plan = _plan(path)
    b = plan.sections[1]
    y0 = b.start_y
    b.subsections.append(SubSection(4, 0.8, SubKind.EXERCISES, "Exercises", Certainty.SURE, "placed by you",
                                    by_hand=True))
    _turn(plan, 4, 90)
    assert _again(plan) == []
    assert b.start_y == y0 and b.certainty == Certainty.CHECK and "part line of yours" in b.why


def test_undo_copies_get_the_new_start(tmp_path):
    """An edit made before the page checks turned the page: Ctrl+Z of it must not bring back
    the cut measured before the turn (the turn stays)."""
    path = make_book(tmp_path / "b.pdf", stored=180)
    plan = _plan(path)
    saved = copy.deepcopy(plan.sections)                  # Undo's copy, taken before the turn
    other = copy.deepcopy(plan.sections)
    other[1].start_page, other[0].end_page = 5, 4         # a copy where chapter 2 was moved: untouched
    other[1].start_y, other[0].end_y = 0.0, 1.0
    _turn(plan, 4, 180)
    moves = _again(plan)
    tp.apply_moves(saved, moves)
    tp.apply_moves(other, moves)
    assert saved[1].start_y == plan.sections[1].start_y and saved[0].end_y == plan.sections[0].end_y
    assert other[1].start_page == 5 and other[1].start_y == 0.0


def test_a_section_that_is_not_a_chapter_is_measured_too(tmp_path):
    """Not only chapters: the start page of any section right after another is read again
    (here an appendix after a left-out front section: page 4 is in no chapter)."""
    path = make_book(tmp_path / "b.pdf", stored=90)
    plan = _plan(path)
    plan.sections[0].kind, plan.sections[0].included = SectionKind.FRONT_MATTER, False
    plan.sections[1].kind = SectionKind.APPENDIX
    assert plan.sections[1].start_y == 0.0
    _turn(plan, 4, 270)
    assert 4 in tp.stale_pages(plan, {})
    (m,) = _again(plan)
    assert 0.30 < plan.sections[1].start_y < 0.42 and not plan.check()


def test_a_start_moved_down_leaves_no_guess_above_it(tmp_path):
    """Turned upside down, the heading sits lower: a guess of the chapter above its new
    start would lie outside it (the plan would not hold together)."""
    path = make_book(tmp_path / "b.pdf")
    plan = _plan(path)
    b = plan.sections[1]
    old = b.start_y
    b.subsections = [SubSection(4, old, SubKind.THEORY, "Theory", Certainty.SURE, "", "Theory"),
                     SubSection(4, old + 0.06, SubKind.OBJECTIVE, "MCQs", Certainty.SURE, "", "MCQs")]
    _turn(plan, 4, 180)
    (m,) = tp.remeasure_starts(plan, *tp.read_pages(path, [4], {4: 180}))
    assert m.new > old + 0.06
    assert all((x.start_page, x.start_y) >= (4, b.start_y) for x in b.subsections)
    assert not plan.check(), plan.check()


# ------------------------------------------------------------------ in the app

def _book(b, path):
    (e,) = b.add_paths([path])
    assert wait_until(lambda: ready(b, e) and e.parts_done and not e.turns_checking, 90), e.state
    return e


def _sure(b, e):
    for s in e.plan.sections:
        s.certainty = Certainty.SURE
        for x in s.subsections:
            x.certainty = Certainty.SURE
    e.page_doubts = []
    e.plan.suggestions = []
    b._refresh_plan()


def _first_and_last_lines(folder):
    out = {}
    for f in sorted(folder.glob("*Ch-0*.pdf")):
        with pymupdf.open(f) as d:
            out[f.name] = (d[0].get_text().strip().splitlines()[0],
                           d[-1].get_text().strip().splitlines())
    return out


def test_the_exported_files_split_where_the_heading_is_after_the_turn(make_backend, tmp_path):  # noqa: F811
    """The fault as he would meet it: a page scanned upside down, turned upright after the
    part search; chapter 2's file must open with its heading, chapter 1's end with its own
    last line, nothing of either in the other."""
    b = make_backend()
    path = make_book(tmp_path / "a.pdf", stored=180)
    e = _book(b, path)
    assert [s.title for s in e.plan.sections] == TITLES, [s.title for s in e.plan.sections]
    turned = tp.turns_of(e.plan).get(4, 0)        # the page checks may have turned it already
    if turned != 180:
        b._page = 4
        b.turnPage((180 - turned) % 360)
    assert wait_until(lambda: not e.turns_checking and e.guess_turns.get(4) == 180, 60)
    _sure(b, e)
    _export(b)
    files = _first_and_last_lines(tmp_path / "a")
    one, two = sorted(files)[:2]
    assert files[two][0] == "CHAPTER 2", files
    assert files[one][1][-2:] == [LAST_OF_1, "4"] or LAST_OF_1 in files[one][1], files
    assert not any("CHAPTER 2" in ln or "Chapter two" in ln for ln in files[one][1]), files


def test_in_the_app_undo_of_the_turn_brings_the_start_back(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, make_book(tmp_path / "a.pdf"))
    ch2 = lambda: next(s for s in e.plan.sections if s.title == TITLES[1])  # noqa: E731
    y0 = ch2().start_y
    assert y0 > 0.0, [(s.title, s.start_page, s.start_y) for s in e.plan.sections]
    said = []
    b.message.connect(said.append)
    b._page = 4
    b.turnPage(90)                                # he turns it sideways
    assert wait_until(lambda: not e.turns_checking and e.guess_turns.get(4) == 90, 60)
    assert ch2().start_y == 0.0 and ch2().certainty == Certainty.CHECK
    assert any("not found on it now" in t for t in said), said
    b.undoEdit()                                  # Ctrl+Z: upright again
    assert wait_until(lambda: not e.turns_checking and 4 not in e.guess_turns, 60)
    assert abs(ch2().start_y - y0) < 1e-6


def test_in_the_app_undo_of_an_earlier_edit_keeps_the_new_start(make_backend, tmp_path):  # noqa: F811
    """He renames a chapter; then the page checks turn page 4 (no Undo step of their own);
    Ctrl+Z of the rename must not bring back the cut measured before the turn."""
    b = make_backend()
    e = _book(b, make_book(tmp_path / "a.pdf"))
    i3 = next(i for i, s in enumerate(e.plan.sections) if s.title == TITLES[2])
    b.selectSection(i3)
    b.renameSection("Coordinate Geometry Basics", "3")
    e.plan.fixes.append(PageFix(4, FixKind.ROTATE, 90, "Turned for you", True))   # as the page checks do
    b._refresh_plan()
    assert wait_until(lambda: not e.turns_checking and e.guess_turns.get(4) == 90, 60)
    ch2 = lambda: next(s for s in e.plan.sections if s.title == TITLES[1])  # noqa: E731
    assert ch2().start_y == 0.0
    b.undoEdit()                                  # Ctrl+Z of the rename; the turn stays
    assert any(s.title == TITLES[2] for s in e.plan.sections)
    assert ch2().start_y == 0.0 and not e.plan.check(), [(s.title, s.start_y) for s in e.plan.sections]
