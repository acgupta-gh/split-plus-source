"""Keep whole, no parts (19 Dec 2026, his pick): a chapter is one file, no part search cuts it, and
it is remembered for that book. An appendix, Project Work and the like start that way by their
title. Its part lines stay, unused, so allowing parts again brings them back.
Off-screen; nothing on his screen."""
import copy

import pytest
from PySide6.QtCore import QMetaObject, QObject
from PySide6.QtTest import QTest

from splitplus.export.exporter import _plan_jobs, chapter_parts
from splitplus.export.options import ExportOptions
from splitplus.library import corrections, learned
from splitplus.models import Certainty, Section, SectionKind, SubKind, SubSection
from splitplus.subsections import partnames
from splitplus.ui.models import _keep_hand_parts
from tests.test_menus import _find
from tests.test_parts_plan import _dialog, _fresh, _plan, _record, _sub_files, demo, window  # noqa: F401
from tests.test_ui_wiring import qapp  # noqa: F401


def _ch(title, by_hand=False, kind=SectionKind.CHAPTER):
    return Section(1, 9, kind, title, subsections=[
        SubSection(4, 0.0, SubKind.EXERCISES, "Exercises", Certainty.SURE, "", "Exercises", by_hand=by_hand)])


@pytest.mark.parametrize("title,whole", [
    ("Appendix I", True), ("APPENDICES", True), ("Project Work", True), ("Project  Work (Part A)", True),
    ("Glossary", True), ("Index", True), ("Last Minute Revision", True), ("Log Tables", True),
    ("Answers to Selected Questions", True),
    ("Past Examination Questions", False), ("Important Questions", False), ("Sample Paper 3", False),
    ("Appendicular Skeleton", False), ("Index Numbers", False), ("Theory of Demand", False),
    ("Projectile Motion", False), ("References to Context", False), ("", False)])
def test_back_sections_start_whole_and_chapters_do_not(title, whole):
    s = _ch(title)
    assert s.whole is whole
    assert len(chapter_parts(s)) == (1 if whole else 2)


def test_his_choice_and_his_own_line_win_over_the_title():
    s = _ch("Project Work", by_hand=True)            # he drew a line there: he wants parts
    assert not s.whole and len(chapter_parts(s)) == 2
    s.keep_whole = True
    assert s.whole and len(chapter_parts(s)) == 1    # his tick wins over any line
    s = _ch("Appendix")
    s.keep_whole = False
    assert not s.whole


def test_a_whole_chapter_makes_one_file_with_no_part_bookmarks_or_questions(demo):  # noqa: F811
    plan = _plan(demo)
    s = plan.sections[1]
    assert len(_sub_files(plan, 1)) > 1
    s.subsections[1].certainty = Certainty.CHECK
    assert any(i == 1 for i, _x in plan.doubtful_subsections())
    demo.selectSection(1)
    demo.toggleWhole()
    assert s.whole and _sub_files(plan, 1) == []
    assert not any(i == 1 for i, _x in plan.doubtful_subsections())
    jobs = _plan_jobs(plan, ExportOptions(subsection_files=True), "Book", __import__("pathlib").Path("C:/nowhere"))
    job = next(j for j in jobs if j.title == s.title)
    assert job.segments and all(seg.subs == [] for seg in job.segments)        # no part bookmarks either
    demo.undoEdit()                                   # one Undo step; the lines were never lost
    assert not _plan(demo).sections[1].whole and len(_sub_files(_plan(demo), 1)) > 1


def test_a_later_part_search_cannot_cut_it(demo):  # noqa: F811
    plan = _plan(demo)
    plan.sections[1].keep_whole = True
    found = copy.deepcopy(plan.sections)
    for s in found:
        s.keep_whole = None
    _keep_hand_parts(plan.sections, found, plan.parts_rules)
    assert found[1].whole and len(chapter_parts(found[1])) == 1 and len(chapter_parts(found[2])) > 1


def test_it_is_remembered_for_the_book(demo, tmp_path):  # noqa: F811
    plan = _plan(demo)
    plan.sections[1].keep_whole = True
    plan.sections[2].keep_whole = False
    rec = _record(tmp_path, plan, corrections.parts_of(plan.sections))
    new, _found = _fresh(plan)
    for s in new.sections:
        s.keep_whole = None
    learned.apply_same_book(new, rec)
    assert [new.sections[i].keep_whole for i in (1, 2, 3)] == [True, False, None]


def test_it_goes_with_the_pages_on_split_and_join(demo):  # noqa: F811
    b = demo
    _plan(b).sections[1].keep_whole = True
    b.selectSection(1)
    b.splitSectionAt(26)
    assert _plan(b).sections[1].whole and _plan(b).sections[2].whole
    b.undoEdit()
    big, small = Section(1, 30, title="One"), Section(31, 32, title="Two", keep_whole=True)
    snap = partnames.snapshot([big, small])
    joined = Section(1, 32, title="One")
    partnames.carry_over(snap, [joined])
    assert not joined.whole                           # most of its pages came from "One"


def test_in_review_placing_a_line_lets_parts_in_again(demo):  # noqa: F811
    ed = demo.partsVm
    ed.openFor(1)
    n = ed.lineCount
    asked = []
    ed.askFirst.connect(lambda k, t: asked.append(k))
    ed.toggleWhole()
    s = _plan(demo).sections[1]
    assert s.whole and ed.keptWhole and ed.lineCount == n and asked == []     # nothing is lost, nothing to ask
    assert len(ed.parts.rows) == 1 and all(ln["guess"] for p in ed.pages.rows for ln in p["lines"])
    assert ed.changeCount >= 1                         # Cancel puts it back, and asks
    ed.place(s.start_page + 1, 0.4)
    assert not _plan(demo).sections[1].whole
    demo.undoEdit()
    assert _plan(demo).sections[1].whole
    ed.close()


def test_the_parts_plan_ticks_several_chapters_at_once_as_one_undo_step(demo):  # noqa: F811
    pp = demo.partsPlanVm
    pp.open()
    rows = pp.wholeRows.rows
    js = [j for j, r in enumerate(rows) if not r["whole"]][:2]
    for j in js:
        pp.setWhole(j, True)
    assert pp.dirty
    asked = []
    pp.askFirst.connect(lambda k, t: asked.append(t))
    pp.cancel()
    assert asked and "2 chapters" in asked[0]
    before = sum(s.whole for s in _plan(demo).sections)
    pp.done()
    assert sum(s.whole for s in _plan(demo).sections) == before + 2 and not pp.isOpen
    pp.open()
    assert "kept whole" in pp.wholeText and all(pp.wholeRows.rows[j]["whole"] for j in js)
    pp.close()
    demo.undoEdit()
    assert sum(s.whole for s in _plan(demo).sections) == before


def test_the_chapter_menu_and_the_tick_list_in_the_window(window):  # noqa: F811
    win, b = window
    entry = win.findChild(QObject, "chapterMenuWhole")
    assert entry.property("text") == "Keep whole, no parts" and entry.property("enabled")
    QMetaObject.invokeMethod(entry, "click")
    QTest.qWait(150)
    assert b.sectionWhole and entry.property("text") == "Allow parts in this chapter"
    assert "kept whole" in next(str(r) for r in b.sections.rows if _plan(b).sections[1].title in str(r))
    b.partsPlanVm.open()
    QTest.qWait(250)
    QMetaObject.invokeMethod(_find(_dialog(win).property("contentItem"), "partsPlanWhole"), "click")
    QTest.qWait(250)
    pop = win.findChild(QObject, "wholePopup")
    assert pop.property("visible")
    assert pop.property("y") >= 0 and pop.property("height") < 689
    QMetaObject.invokeMethod(_find(pop.property("contentItem"), "wholeClose"), "click")
    QTest.qWait(250)
    assert not pop.property("visible") and _dialog(win).property("visible")
    b.partsPlanVm.cancel()
