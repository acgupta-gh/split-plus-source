"""The faults a fresh review found in "parts as rows of the chapter list" (24 Dec 2026). Each
could put pages in another file than the list shows, or change a part he was not looking at."""
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from splitplus.models import Certainty, SectionKind, SubKind, SubSection  # noqa: E402
from splitplus.pageedits import Source  # noqa: E402
from tests.test_ui_wiring import _export, _sure_book, make_backend, own_appdata, qapp  # noqa: E402,F401
from tests.test_ui_wiring import wait_until  # noqa: E402


def _sub(page, y, kind, name, **kw):
    return SubSection(page, y, kind, name, Certainty.SURE, "", name, **kw)


def _parts(s, *more):
    """Three guesses of the finder at page tops, 2 pages in: MCQs, Exercises, Answers."""
    p = s.start_page
    s.subsections = [_sub(p + 1, 0.0, SubKind.OBJECTIVE, "MCQs"), _sub(p + 2, 0.0, SubKind.EXERCISES, "Exercises"),
                     _sub(p + 3, 0.0, SubKind.ANSWERS, "Answers"), *more]


@pytest.fixture
def book(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    assert wait_until(lambda: not e.parts_running)
    b.settings.subsection_files = False
    for s in e.plan.sections[:2]:
        _parts(s)
    b._refresh_plan()
    b.said = []
    b.message.connect(b.said.append)
    return b, e


def _k(b, e, si, name):
    return next(k for k, x in enumerate(e.plan.sections[si].subsections) if x.short == name)


def _rows(b, si):
    return [(r["title"], r["page"], r["toPage"], r["cuts"]) for r in b._sections.rows[si]["subsections"]]


def test_ctrl_e_writes_the_part_files_the_list_shows(book):
    b, e = book
    pv = b.partView
    pv.select(0, _k(b, e, 0, "Exercises"))
    pv.rename("Practicals")                       # one part is his now, the others are guesses
    shown = sum(1 for si in range(len(e.plan.sections)) for r in _rows(b, si) if r[3])
    assert shown == 8
    assert b._part_files_to_write(e) == shown
    _export(b)
    folder = Path(e.exported_to)
    parts = [p for p in folder.rglob("*.pdf") if p.parent != folder]
    assert len(parts) == shown and not b.settings.subsection_files      # and his setting is left alone


def test_undo_never_puts_another_chapters_part_in_front(book):
    b, e = book
    b.selectSection(1)
    b.renameSection("Changed", "2")               # the edit Undo will go back to (chapter 2)
    pv = b.partView
    pv.select(0, _k(b, e, 0, "MCQs"))
    b.undoEdit()
    assert not pv.selected or (b._sel == 0 and pv.title == "MCQs")
    before = [(x.start_page, x.start_y, x.short) for x in e.plan.sections[1].subsections]
    pv.nudgeStart(1)
    assert [(x.start_page, x.start_y, x.short) for x in e.plan.sections[1].subsections] == before


def test_undo_never_puts_a_bookmark_in_front_for_the_part(book):
    b, e = book
    s = e.plan.sections[0]
    s.subsections = [_sub(2, 0.5, SubKind.CASE_STUDY, "Case-Based", cut=False), _sub(3, 0.0, SubKind.EXERCISES, "Exercises")]
    b._refresh_plan()
    pv = b.partView
    pv.select(0, _k(b, e, 0, "Exercises"))
    pv.nudgeStart(-1)                             # hops over the bookmark: the rows change order
    assert pv.startPage == 2 and pv.title == "Exercises"
    b.undoEdit()
    assert pv.title == "Exercises" and pv.startPage == 3 and pv.makesFile


@pytest.mark.parametrize("gap, y, by_hand", [(0.31, 0.31, True), (0.5, 0.5, True), (None, 0.31, False)])
def test_naming_a_guess_on_print_never_stops_the_export(book, monkeypatch, gap, y, by_hand):
    b, e = book
    e.plan.sections[0].subsections = [_sub(2, 0.31, SubKind.OBJECTIVE, "MCQs")]
    b._refresh_plan()
    monkeypatch.setattr(b.partsVm, "gap_for", lambda sub: gap)
    pv = b.partView
    pv.select(0, 0)
    pv.rename("Quiz")
    (x,) = e.plan.sections[0].subsections
    assert (x.short, x.start_y, x.by_hand) == ("Quiz", y, by_hand)
    assert (gap is None) == any("on print" in t for t in b.said)
    b.undoEdit()
    (x,) = e.plan.sections[0].subsections
    assert (x.short, x.start_y, x.by_hand) == ("MCQs", 0.31, False)


def test_gap_for_measures_the_page(book, monkeypatch):
    from splitplus.subsections import cutline
    b, _e = book
    g = cutline.Gaps([(0.2, 0.3), (0.5, 0.52)], 0.1, 0.9, 1000)
    monkeypatch.setattr(b.partsVm, "gaps", lambda page: g)
    at = lambda y: b.partsVm.gap_for(_sub(2, y, SubKind.OBJECTIVE, "MCQs"))  # noqa: E731
    assert at(0.22) == 0.22 and at(0.505) == 0.505          # in white already: not moved
    assert at(0.31) == pytest.approx(0.25)                  # on print: the gap beside it
    monkeypatch.setattr(b.partsVm, "gaps", lambda page: cutline.Gaps([], 0.1, 0.9, 1000))
    assert at(0.5) is None


def test_naming_a_bookmark_does_not_make_it_a_file(book):
    b, e = book
    s = e.plan.sections[0]
    s.subsections[1].cut = False
    b._refresh_plan()
    files = [r for r in _rows(b, 0) if r[3]]
    pv = b.partView
    pv.select(0, 1)
    assert not pv.makesFile
    pv.rename("Practicals")
    assert [r for r in _rows(b, 0) if r[3]] == files and pv.title == "Practicals" and not pv.makesFile
    pv.moveStartTo(pv.startPage)                  # nothing moves: still a bookmark
    assert not pv.makesFile


def test_a_moved_bookmark_says_it_is_a_part_now(book):
    b, e = book
    s = e.plan.sections[0]
    s.subsections = [_sub(2, 0.5, SubKind.CASE_STUDY, "Case-Based", cut=False)]
    b._refresh_plan()
    pv = b.partView
    pv.select(0, 0)
    pv.moveStartTo(3)
    assert pv.makesFile and "part of its own" in b.said[-1]


def test_a_chapter_from_the_front_pages_gets_its_parts_looked_for(book, monkeypatch):
    b, e = book
    front = e.plan.sections[0]
    front.kind, front.subsections = SectionKind.FRONT_MATTER, []
    b._refresh_plan()
    looked = []
    monkeypatch.setattr(b, "_look_for_parts", looked.append)
    b.selectSection(0)
    b.splitSectionAt(front.start_page + 1)
    assert looked == [e]
    b.selectSection(2)
    b.splitSectionAt(e.plan.sections[2].start_page + 1)     # an ordinary split has its parts already
    assert looked == [e]


def test_a_bookmark_at_the_top_of_a_page_does_not_block_the_edge(book):
    b, e = book
    s = e.plan.sections[0]
    s.subsections[0].cut = False                  # a bookmark at the top of page 2
    s.subsections[2].short = s.subsections[2].title = ""
    b._refresh_plan()
    pv = b.partView
    pv.select(0, 1)
    pv.moveStartTo(2)
    assert pv.startPage == 2 and pv.title == "Exercises"
    assert [x.start_page for x in e.plan.sections[0].subsections] == [2, 4]
    b.undoEdit()
    assert [x.start_page for x in e.plan.sections[0].subsections] == [2, 3, 4]
    pv.select(0, 1)
    pv.moveStartTo(4)                             # but a part that is a file does
    assert pv.startPage == 3


@pytest.mark.parametrize("how", ["join", "move"])
def test_two_guesses_on_a_rescanned_page_go_together(book, how):
    b, e = book
    s = e.plan.sections[0]
    s.subsections = [_sub(2, 0.3, SubKind.OBJECTIVE, "MCQs"), _sub(2, 0.6, SubKind.EXERCISES, "Exercises")]
    e.plan.page_edits.replaced[2] = Source("x.pdf", 1)
    b._refresh_plan()
    pv = b.partView
    assert [r[:2] for r in _rows(b, 0) if r[3]] == [("Part 1", 1), ("Exercises", 2)]
    pv.select(0, 1)
    pv.joinBefore() if how == "join" else pv.moveStartTo(3)
    files = [r[:3] for r in _rows(b, 0) if r[3]]
    assert files == ([] if how == "join" else [("Part 1", 1, 2), ("Exercises", 3, 4)])
    b.undoEdit()
    assert [r[:2] for r in _rows(b, 0) if r[3]] == [("Part 1", 1), ("Exercises", 2)]


def test_the_warning_of_a_join_is_not_covered_by_the_next_message(book):
    b, e = book
    front, ch = e.plan.sections[0], e.plan.sections[1]
    front.kind, front.subsections = SectionKind.FRONT_MATTER, []
    ch.certainty, ch.why = Certainty.CHECK, "check it"
    b._refresh_plan()
    assert len(b._needs.rows) == 1
    b.selectNeed(0)
    b.reviewReject()
    assert "not saved" in b.said[-1] and "No questions are left" in b.said[-1]
    b._review_next()
    assert "not saved" not in b.said[-1]          # said once


def test_doubtful_parts_are_asked_about_once_they_will_be_cut(book):
    b, e = book
    e.plan.sections[1].subsections[0].certainty = Certainty.CHECK
    b._refresh_plan()
    assert e.part_doubts() == 0                   # no parts chosen: nothing is cut, nothing is asked
    b.partView.select(0, _k(b, e, 0, "Exercises"))
    b.partView.rename("Practicals")
    assert e.part_doubts() == 1                   # Ctrl+E cuts there now, so it is a question first
