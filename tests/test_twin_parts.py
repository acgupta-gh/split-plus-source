"""A guess that is the same part as a line of his is not a second part (19 Dec 2026).

He reopened a book he had split: his own lines came back, the part search found the same
headings again a little lower or higher on the page, and Review listed each part twice, once
as "Part 2 MCQs" and once as "Guess MCQs". In a chapter where guesses cut, the twin cut too:
a part file holding one heading line. The places below are the ones read in that book."""
import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402

from splitplus.export.exporter import chapter_parts  # noqa: E402
from splitplus.library import learned  # noqa: E402
from splitplus.models import Certainty, Section, SectionKind, SubKind, SubSection  # noqa: E402
from splitplus.subsections import partnames  # noqa: E402
from splitplus.ui.models import _keep_hand_parts  # noqa: E402
from tests.test_parts_plan import _book_state, _guess, _plan, demo  # noqa: E402,F401
from tests.test_ui_wiring import qapp  # noqa: E402,F401

HIS = [(91, 0.06925, "MCQs"), (101, 0.76233, "Assertion-Reason"), (106, 0.79748, "Missing Value"),
       (108, 0.19255, "Case-Based")]
FOUND = [(9, 0.0, "Theory"), (91, 0.1116, "MCQs"), (106, 0.7977, "Missing Value"), (108, 0.1831, "Case-Based"),
         (109, 0.5236, "Exercises"), (127, 0.0, "Test")]


def _sub(page, y, name, by_hand=False):
    x = SubSection(page, y, SubKind.THEORY, "", Certainty.SURE, "", "", by_hand=by_hand)
    partnames.set_name(x, name)
    x.group = ""
    return x


def _chapter(subs, **kw):
    return Section(9, 128, SectionKind.CHAPTER, "Fundamentals", "1", subsections=subs, **kw)


def _names(s):
    return [x.short if x else "" for *_p, x in chapter_parts(s)]


def _reopened(hand_only):
    """His lines from the export record, then the part search's answer."""
    cur = _chapter([])
    learned._put_back_parts([cur], [{"page": p, "y": y, "kind": "objective", "title": n, "short": n}
                                    for p, y, n in HIS], hand_only=hand_only)
    found = _chapter([_sub(*f) for f in FOUND])
    _keep_hand_parts([cur], [found])
    return found


def test_a_reopened_book_has_each_part_once_and_no_strip_files():
    s = _reopened(hand_only=False)
    assert _names(s) == ["Theory", "MCQs", "Assertion-Reason", "Missing Value", "Case-Based", "Exercises", "Test"]
    assert [(x.start_page, x.start_y) for x in s.subsections if x.by_hand] == [(p, y) for p, y, _n in HIS]


def test_an_old_record_lists_only_the_headings_he_has_no_line_for():
    s = _reopened(hand_only=True)
    assert _names(s) == ["Theory", "MCQs", "Assertion-Reason", "Missing Value", "Case-Based"]      # same files
    assert [x.short for x in partnames.guesses(s)] == ["Theory", "Exercises", "Test"]


@pytest.mark.parametrize("his, found, stays", [
    ((50, 0.30, "MCQs"), (50, 0.36, "MCQs"), False),
    ((50, 0.36, "MCQs"), (50, 0.30, "MCQs"), False),
    ((50, 0.97, "MCQs"), (51, 0.02, "MCQs"), False),          # his at the foot, the heading on the next page
    ((50, 0.30, "MCQs"), (50, 0.45, "MCQs"), True),           # well below: another part
    ((50, 0.30, "MCQs"), (51, 0.30, "MCQs"), True),
    ((50, 0.30, "Exercises"), (50, 0.36, "Short Answer"), True),   # a heading of its own under his
    ((50, 0.30, "Exercises"), (50, 0.31, "Short Answer"), False),  # the same line of print
    ((50, 0.30, ""), (50, 0.36, "MCQs"), True),
])
def test_what_is_the_same_part(his, found, stays):
    s = _chapter([_sub(*his, by_hand=True), _sub(*found)])
    partnames.give_way(s)
    assert bool(partnames.guesses(s)) is stays
    assert sum(x.by_hand for x in s.subsections) == 1


def test_a_line_of_his_between_them_means_two_parts():
    s = _chapter([_sub(50, 0.30, "MCQs", True), _sub(50, 0.33, "Answers", True), _sub(50, 0.37, "MCQs")])
    partnames.give_way(s)
    assert len(partnames.guesses(s)) == 1


def test_the_chapters_top_part_and_chapters_without_his_lines_are_left_alone():
    s = _chapter([_sub(9, 0.0, "Theory"), _sub(9, 0.01, "Revision", True)])
    partnames.give_way(s)
    assert [x.short for x in s.subsections] == ["Theory", "Revision"]
    t = _chapter([_sub(50, 0.300, "MCQs"), _sub(50, 0.305, "MCQs")])      # the finder's own answer: not ours to judge
    partnames.give_way(t)
    assert len(t.subsections) == 2


def test_a_part_he_then_deletes_does_not_come_back_from_its_twin(demo):  # noqa: F811
    b = demo
    plan = _plan(b)
    s = plan.sections[1]
    g = s.subsections[_guess(s, "MCQs")]
    found = copy.deepcopy(plan.sections)
    his = copy.copy(g)
    his.by_hand, his.start_y = True, g.start_y + 0.04 if g.start_y < 0.5 else g.start_y - 0.04
    s.subsections.append(his)
    s.subsections.sort(key=lambda x: (x.start_page, x.start_y))
    b._refresh_plan()
    s = plan.sections[1]
    assert [x.by_hand for x in s.subsections if x.short == "MCQs"] == [True]
    ed = b.partsVm
    ed.openFor(1)
    ed.select(_guess(s, "MCQs"))
    ed.remove()
    _keep_hand_parts(_plan(b).sections, found)
    assert "MCQs" not in [x.short for x in found[1].subsections]


def test_a_guess_he_moved_far_is_not_found_again_at_its_old_place(demo):  # noqa: F811
    b = demo
    plan = _plan(b)
    s = plan.sections[1]
    found = copy.deepcopy(plan.sections)
    k = _guess(s, "MCQs")
    old = (s.subsections[k].start_page, s.subsections[k].start_y)
    ed = b.partsVm
    ed._where = lambda page, y: ((page, y), "")       # every place is white space
    ed.openFor(1)
    ed.move(k, old[0], 0.5 if old[1] < 0.3 else 0.05)
    assert b._entry() and _guess(_plan(b).sections[1], "MCQs") >= 0
    before = _book_state(_plan(b))
    _keep_hand_parts(_plan(b).sections, found)
    assert len([x for x in found[1].subsections if x.short == "MCQs"]) == 1
    b.undoEdit()
    assert not _plan(b).sections[1].dropped_parts and _book_state(_plan(b)) != before


def test_a_line_placed_on_a_guess_takes_its_name(demo):  # noqa: F811
    b = demo
    plan = _plan(b)
    s = plan.sections[1]
    g = s.subsections[_guess(s, "MCQs")]
    at = (g.start_page, g.start_y + 0.01)
    n = len(s.subsections)
    ed = b.partsVm
    ed._where = lambda page, y: ((page, y), "")
    ed.openFor(1)
    ed.place(*at)
    s = _plan(b).sections[1]
    assert len(s.subsections) == n
    mine = [x for x in s.subsections if x.by_hand]
    assert [(x.start_page, round(x.start_y, 4), x.short) for x in mine] == [(at[0], round(at[1], 4), "MCQs")]
    b.undoEdit()
    assert not [x for x in _plan(b).sections[1].subsections if x.by_hand]


def test_a_kept_book_that_already_has_twins_is_put_right_when_shown(demo):  # noqa: F811
    b = demo
    s = _plan(b).sections[1]
    twin = copy.copy(s.subsections[_guess(s, "Answers")])
    twin.by_hand, twin.start_y = True, twin.start_y + 0.01
    s.subsections.append(twin)
    assert len(chapter_parts(s)) == 6
    b._refresh_plan()
    b.partsVm.openFor(1)
    assert len([r for r in b.partsVm.parts.rows if r["name"] == "Answers"]) == 1
    assert len(chapter_parts(_plan(b).sections[1])) == 5


def test_a_line_set_to_do_not_cut_keeps_its_bookmark_when_found_again():
    s = _chapter([_sub(91, 0.06925, "MCQs", True), _sub(91, 0.1116, "MCQs"), _sub(101, 0.5, "Answers", True)],
                 dropped_parts=[[120, 0.3]])
    partnames.give_way(s)
    assert s.dropped_parts == [[120, 0.3], [91, 0.1116]]
    partnames.let_go(s, s.subsections[0])          # the parts plan's "do not cut" on his line
    assert s.dropped_parts == [[120, 0.3]]
