"""The finder's guessed part lines on a page turned after the part search read it (11 Dec 2026).

The fault (listed after the 2.5 audit): his own part lines were measured again when a page
was turned, the finder's guesses were not. On a turned page a guess sat where the print was
before the turn; with "Parts as files" on and no line of his, that guess cut the file there.
A sideways page also hid a part heading that shows once it is turned upright.

Made-up book: two chapters of four pages; page 3 holds a "MULTIPLE CHOICE QUESTIONS"
heading part-way down. Off-screen; nothing on his screen.
"""
import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402

from splitplus.models import (BookPlan, Certainty, FixKind, PageFix, Section, SectionKind,  # noqa: E402
                              SubKind, SubSection)
from splitplus.subsections import find_subsections  # noqa: E402
from splitplus.ui import turnedparts as tp  # noqa: E402
from tests.test_parts import _ink_free  # noqa: E402
from tests.test_ui_wiring import _export, make_backend, own_appdata, qapp, ready, wait_until  # noqa: E402,F401

TITLES = ["Sets and Functions", "Trigonometric Ratios"]
MCQ = "MULTIPLE CHOICE QUESTIONS"


def make_book(path, sideways: int = 0):
    """Page 3: six lines of worked examples, the MCQ heading at 240 pt of 595, then questions.
    sideways: page 3 is stored turned by that much (a page scanned sideways)."""
    doc = pymupdf.open()
    for c, title in enumerate(TITLES, 1):
        for k in range(4):
            pg = doc.new_page(width=420, height=595)
            y = 80
            if k == 0:
                pg.insert_text((50, 90), f"CHAPTER {c}", fontsize=14)
                pg.insert_text((50, 125), title, fontsize=22)
                y = 170
            if c == 1 and k == 2:
                for i in range(6):
                    pg.insert_text((50, 80 + i * 20), f"{title}: worked example line {i + 1}.", fontsize=10)
                pg.insert_text((50, 240), MCQ, fontsize=16)
                for i in range(14):
                    pg.insert_text((50, 270 + i * 20), f"Q{i + 1}. Pick the right answer for item {i + 1}.",
                                   fontsize=10)
            else:
                for i in range(18):
                    pg.insert_text((50, y + i * 20), f"{title}: worked example line {i + 1} of page {k + 1}.",
                                   fontsize=10)
            pg.insert_text((200, 570), str(doc.page_count), fontsize=9)
            if c == 1 and k == 2 and sideways:
                pg.set_rotation(sideways)
    doc.save(path)
    return path


def _plan(path) -> BookPlan:
    plan = BookPlan(str(path), "x", 8, sections=[
        Section(1, 4, SectionKind.CHAPTER, TITLES[0], "1", Certainty.SURE),
        Section(5, 8, SectionKind.CHAPTER, TITLES[1], "2", Certainty.SURE)])
    return find_subsections(str(path), plan)


def _turn(plan: BookPlan, page: int, deg: int) -> None:
    plan.fixes.append(PageFix(page, FixKind.ROTATE, deg, "Turned by you", True))


def _again(plan: BookPlan, measured=None) -> list[int]:
    pages = tp.stale_pages(plan, measured or {})
    got, failed = tp.read_pages(plan.pdf_path, pages, tp.turns_of(plan))
    return tp.merge(plan, got, failed)


def _on(plan: BookPlan, page: int) -> list[SubSection]:
    return [x for x in plan.sections[0].subsections if x.start_page == page]


def _mcq_cut_ok(path, plan, turn) -> float:
    """The guess on page 3 sits in white space just above the heading, on the page as exported."""
    (g,) = _on(plan, 3)
    assert g.title == "Multiple Choice Questions" and not g.by_hand
    with pymupdf.open(path) as d:
        assert _ink_free(d[2], turn, g.start_y)
    return g.start_y


def test_a_sideways_page_turned_upright_gets_its_part_guess(tmp_path):
    path = make_book(tmp_path / "b.pdf", sideways=90)
    plan = _plan(path)
    assert not _on(plan, 3)                       # sideways, the heading is not read
    _turn(plan, 3, 270)                           # he turns it upright
    assert tp.stale_pages(plan, {}) == [3]
    assert _again(plan) == [3]
    y = _mcq_cut_ok(path, plan, 270)
    assert 0.30 < y < 0.40                        # above the heading (240 pt of 595 = 0.40), below the examples
    # the chapter's opening part comes with its first guess, as the finder does it
    assert plan.sections[0].subsections[0].start_page == 1 and plan.sections[0].subsections[0].start_y == 0.0


def test_an_upright_page_turned_sideways_loses_its_old_guess(tmp_path):
    path = make_book(tmp_path / "b.pdf")
    plan = _plan(path)
    (g,) = _on(plan, 3)
    assert 0.30 < g.start_y < 0.40
    _turn(plan, 3, 90)
    assert _again(plan) == [3]
    assert not _on(plan, 3)                       # the old place would cut through sideways print


def test_upside_down_the_guess_follows_the_heading(tmp_path):
    path = make_book(tmp_path / "b.pdf")
    plan = _plan(path)
    _turn(plan, 3, 180)
    assert _again(plan) == [3]
    y = _mcq_cut_ok(path, plan, 180)
    assert y > 0.5                                # the heading is now in the lower half


def test_his_lines_and_other_pages_stay(tmp_path):
    path = make_book(tmp_path / "b.pdf", sideways=90)
    plan = _plan(path)
    s = plan.sections[0]
    mine = SubSection(3, 0.8, SubKind.EXERCISES, "Exercises", Certainty.SURE, "placed by you", by_hand=True)
    other = SubSection(2, 0.5, SubKind.REVISION, "Revision", Certainty.SURE, "he said it looks right")
    s.subsections = sorted(s.subsections + [mine, other], key=lambda x: (x.start_page, x.start_y))
    before_other = copy.deepcopy(other)
    _turn(plan, 3, 270)
    _again(plan)
    assert any(x is mine and x.start_y == 0.8 for x in s.subsections)       # his line: untouched here
    assert any(x is other and x.__dict__ == before_other.__dict__ for x in s.subsections)
    assert [x.title for x in _on(plan, 3)] == ["Multiple Choice Questions", "Exercises"]


def test_nothing_to_do_when_the_turn_is_what_was_read(tmp_path):
    path = make_book(tmp_path / "b.pdf")
    plan = _plan(path)
    _turn(plan, 3, 90)
    assert tp.stale_pages(plan, {3: 90}) == []
    plan.fixes[-1].applied = False                # Fixed for you's undo: back to no turn
    assert tp.stale_pages(plan, {3: 90}) == [3]
    _turn(plan, 7, 180)                           # a page in no chapter would not count; this one does
    plan.fixes.append(PageFix(7, FixKind.DROP_BLANK, 0, "blank", True))
    assert tp.stale_pages(plan, {3: 90}) == [3]   # a left-out page is not read again


def test_a_page_that_cannot_be_read_again_loses_its_guesses(tmp_path):
    path = make_book(tmp_path / "b.pdf")
    plan = _plan(path)
    _turn(plan, 3, 180)
    assert tp.merge(plan, {}, {3}) == [3]
    assert not _on(plan, 3)


# ------------------------------------------------------------------ in the app

def _book(b, path):
    (e,) = b.add_paths([path])
    assert wait_until(lambda: ready(b, e) and e.parts_done and not e.turns_checking, 90), e.state
    for s in e.plan.sections:
        s.certainty = Certainty.SURE
    e.page_doubts = []
    b._refresh_plan()
    return e


def _p3(e):
    return [x for s in e.plan.sections for x in s.subsections if x.start_page == 3]


def test_the_app_finds_it_again_after_his_turn_and_after_undo(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, make_book(tmp_path / "a.pdf"))
    (g,) = _p3(e)
    y0 = g.start_y
    b._page = 3
    b.turnPage(90)                                # he turns it sideways
    assert wait_until(lambda: not e.turns_checking and e.guess_turns.get(3) == 90)
    assert not _p3(e)
    b.undoEdit()                                  # Ctrl+Z: upright again, and its guess back
    assert wait_until(lambda: not e.turns_checking and 3 not in e.guess_turns)
    assert [round(x.start_y, 4) for x in _p3(e)] == [round(y0, 4)]


def test_parts_as_files_cut_at_the_heading_of_a_page_turned_upright(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    b.setSubsectionFiles(True)
    e = _book(b, make_book(tmp_path / "a.pdf", sideways=90))
    # the page checks may turn the sideways page themselves; else he does
    turned = tp.turns_of(e.plan).get(3, 0)
    if turned != 270:
        b._page = 3
        b.turnPage((270 - turned) % 360)
    assert wait_until(lambda: not e.turns_checking and e.guess_turns.get(3) == 270)
    assert [x.title for x in _p3(e)] == ["Multiple Choice Questions"]
    for s in e.plan.sections:
        for x in s.subsections:
            x.certainty = Certainty.SURE       # (a doubtful part is asked about first; not this test)
    b._refresh_plan()
    _export(b)
    folder = next((tmp_path / "a").glob("Ch-01*"))
    files = sorted(folder.glob("*.pdf"))
    assert len(files) == 2 and "Part 2" in files[1].name, [f.name for f in files]
    mcq = files[1]                               # (part 2; part files are named by the short name)
    with pymupdf.open(mcq) as d:
        first = d[0].get_text().strip().splitlines()[0]
    assert first == MCQ, first                  # the part file opens with its heading, nothing above it


def test_export_warns_while_turned_pages_are_read_again(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, make_book(tmp_path / "a.pdf"))
    asked = []
    b.confirmExport.connect(asked.append)
    e.turns_checking = True
    b.requestExport()
    assert asked and "pages just turned" in asked[0]
    e.turns_checking = False
