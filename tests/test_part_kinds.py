"""Two parts of one kind told apart, and one kind left out of every chapter (audit 2.16, 22 and 23,
his picks of 26 Dec 2026).

(1) "Competency Based Questions" and "Case Study Based Multiple Choice Questions" are both the kind
"Case-Based": the printed heading shows which is which, and the Parts plan has a row for each;
(2) one tick in the Parts plan, or one entry of the right-click menu, leaves a kind of part out of
the export in every chapter, as one Undo step. The five screen checks are at the end.
Off-screen; nothing on his screen."""
import copy

import pytest
from PySide6.QtCore import QObject, Qt
from PySide6.QtTest import QTest

from splitplus.export.exporter import chapter_parts
from splitplus.library import corrections, learned
from splitplus.models import Certainty, SubKind, SubSection
from splitplus.subsections import partnames
from splitplus.subsections.headings import match_heading
from splitplus.ui import partsout
from splitplus.ui.models import _keep_hand_parts
from splitplus.ui.partrows import rows_of
from tests.test_menus import _click, _press
from tests.test_parts_plan import (_book_state, _dialog, _fresh, _item, _plan, _record, _rows, _sub_files,  # noqa: F401
                                   demo, window)
from tests.test_ui_wiring import qapp  # noqa: F401

COMP, STUDY = "COMPETENCY BASED QUESTIONS", "CASE STUDY BASED MULTIPLE CHOICE QUESTIONS"


def _case(page, y, text, by_hand=False, printed=True):
    return SubSection(page, y, SubKind.CASE_STUDY, "Case Based Questions", Certainty.SURE,
                      f"heading '{text}' on page {page}" if text else "", "Case-Based", by_hand=by_hand,
                      printed=text if printed else "")


def _two_kinds(plan, which=(1, 2, 4), printed=True):
    """These chapters get two parts of the kind Case-Based, under different headings."""
    for i in which:
        s = plan.sections[i]
        s.subsections += [_case(s.start_page + 14, 0.0, COMP, printed=printed),
                          _case(s.start_page + 15, 0.0, STUDY, printed=printed)]
        s.subsections.sort(key=lambda x: (x.start_page, x.start_y))


def _marks(plan):
    return [[x.left_out for x in s.subsections] + [s.first_left_out] for s in plan.sections]


def _out(plan, name):
    """(parts of this name left out, parts of this name with a file)."""
    files = [(s, x) for s in partnames.chapters_of(plan.sections) for x in partsout.files_of(s)
             if x is not None and partnames.name_of(x) == name]
    return sum(1 for _s, x in files if x.left_out), len(files)


def _index(pp, key):
    return [r["key"] for r in pp.rows.rows].index(key)


# ---------------------------------------------------------------- (1) the printed heading

def test_the_wording_is_the_books_heading_whatever_the_ocr_made_of_it():
    a, b = _case(5, 0, "COMPETENCY BASED QUESTIONS"), _case(9, 0, "Competancy Based Questions")
    assert partnames.wording_of(a) == partnames.wording_of(b) != ""
    assert partnames.said(b) == "Competency Based Questions"
    assert partnames.said(_case(5, 0, STUDY)) == "Case Study Based Multiple Choice Questions"
    assert match_heading("CASE STUDIES").wording == "CASESTUDIES"
    assert partnames.said(SubSection(5, title="Ledger", by_hand=True)) == ""


def test_a_book_kept_open_since_before_reads_it_from_the_reason():
    x = _case(218, 0.7, COMP, printed=False)
    assert partnames.said(x) == "Competency Based Questions"
    x.why, x.answered = "", f"heading read as '{STUDY}' on page 222; check that a new part starts here"
    assert partnames.said(x) == "Case Study Based Multiple Choice Questions"


def test_the_chapter_list_says_the_heading_only_where_two_parts_have_one_name(demo):
    plan = _plan(demo)
    _two_kinds(plan, (1,))
    rows = rows_of(plan.sections[1])
    said = {r["page"]: r["said"] for r in rows if r["said"]}
    s = plan.sections[1]
    assert said == {s.start_page + 14: "Competency Based Questions",
                    s.start_page + 15: "Case Study Based Multiple Choice Questions"}
    s.subsections[-3].title = s.subsections[-3].short = "Competency"      # named apart: nothing more to say
    assert not any(r["said"] for r in rows_of(s))
    assert not any(r["said"] for r in rows_of(plan.sections[2]))


def test_review_and_the_right_panel_say_it_too(demo):
    b, plan = demo, _plan(demo)
    _two_kinds(plan, (1,))
    ed = b.partsVm
    ed.openFor(1)
    assert [r["said"] for r in ed.parts.rows if r["said"]] == ["Competency Based Questions",
                                                               "Case Study Based Multiple Choice Questions"]
    ed.close()
    k = next(k for k, x in enumerate(plan.sections[1].subsections) if x.printed == COMP)
    b.partView.select(1, k)
    assert b.partView.printed == "Competency Based Questions"
    b.partView.select(1, 0)
    assert b.partView.printed == ""                       # "Theory" says it already


# ---------------------------------------------------------------- (1) a row for each

def test_the_plan_has_a_row_for_each_heading_and_names_them_apart(demo):
    b, plan = demo, _plan(demo)
    _two_kinds(plan)
    only = plan.sections[5]                               # one Case-Based part here, in other words
    only.subsections.append(_case(only.start_page + 14, 0.0, "CASE STUDIES"))
    only.subsections.sort(key=lambda x: (x.start_page, x.start_y))
    before = _book_state(plan)
    pp = b.partsPlanVm
    pp.open()
    rows = [r for r in pp.rows.rows if r["key"].startswith("Case-Based")]
    assert [(r["name"], r["printed"], r["found"]) for r in rows] == [
        ("Case-Based", "", "in 1 chapter"),
        ("Case-Based", "in the book: “Case Study Based Multiple Choice Questions”", "in 3 chapters"),
        ("Case-Based", "in the book: “Competency Based Questions”", "in 3 chapters")]
    assert all(not r["printed"] for r in pp.rows.rows if not r["key"].startswith("Case-Based"))
    assert pp.summary.startswith("6 kinds of part")       # still ONE kind
    pp.setName(_index(pp, rows[2]["key"]), "Competency Based")
    pp.done()
    for i in (1, 2, 4):
        got = {x.printed: (partnames.name_of(x), partnames.key_of(x)) for x in plan.sections[i].subsections if x.printed}
        assert got == {COMP: ("Competency Based", "Case-Based"), STUDY: ("Case-Based", "Case-Based")}
    assert partnames.name_of(next(x for x in only.subsections if x.printed)) == "Case-Based"
    pp.open()                                             # opened again: the same rows
    assert [r["key"] for r in pp.rows.rows if r["key"].startswith("Case-Based")] == [r["key"] for r in rows]
    pp.close()
    b.undoEdit()
    assert _book_state(plan) == before


def test_headings_that_never_meet_in_a_chapter_stay_one_row(demo):
    plan = _plan(demo)
    for i, text in ((1, COMP), (2, STUDY)):
        s = plan.sections[i]
        s.subsections.append(_case(s.end_page, 0.0, text))
    assert partnames.alike(plan.sections) == {}
    demo.partsPlanVm.open()
    assert [r["found"] for r in demo.partsPlanVm.rows.rows if r["key"] == "Case-Based"] == ["in 2 chapters"]


@pytest.mark.parametrize("his", [False, True])
def test_each_heading_keeps_its_name_when_the_book_is_opened_again(demo, tmp_path, his):
    b, plan = demo, _plan(demo)
    _two_kinds(plan)
    pp = b.partsPlanVm
    pp.open()
    pp.setName(_index(pp, "Case-Based|COMPETENCYBASEDQUESTIONS"), "Competency Based")
    pp.setCut(_index(pp, "Case-Based|CASESTUDYBASEDMULTIPLECHOICEQUESTIONS"), False)
    pp.done()
    if his:                                               # one of them is a line of his by now
        x = next(x for x in plan.sections[1].subsections if x.printed == COMP)
        x.by_hand = True
    rec = _record(tmp_path, plan, corrections.parts_of(plan.sections))
    new, found = _fresh(plan)
    for s in found:                                       # as the finder has them: no names of his
        for x in s.subsections:
            if x.printed:
                x.title, x.short, x.group, x.cut, x.by_hand = "Case Based Questions", "Case-Based", "", True, False
    learned.apply_same_book(new, rec)
    _keep_hand_parts(new.sections, found, new.parts_rules)
    for i in (1, 2, 4):
        got = {x.printed: (partnames.name_of(x), x.cut) for x in found[i].subsections if x.printed}
        assert got == {COMP: ("Competency Based", True), STUDY: ("Case-Based", False)}, i
    assert set(partnames.alike(found)["Case-Based"]) == {"COMPETENCYBASEDQUESTIONS",
                                                         "CASESTUDYBASEDMULTIPLECHOICEQUESTIONS"}


def test_what_the_record_put_back_counts_kinds_not_headings(demo, tmp_path):
    plan = _plan(demo)
    _two_kinds(plan)
    pp = demo.partsPlanVm
    pp.open()
    for r in list(pp.rows.rows):
        if r["key"].startswith("Case-Based|"):
            pp.setName(_index(pp, r["key"]), "Case " + r["key"][-9:].title())
    pp.done()
    rec = _record(tmp_path, plan, corrections.parts_of(plan.sections))
    new, _found = _fresh(plan)
    assert any("your parts plan put back (1 kind of part)" in t for t in learned.apply_same_book(new, rec))


# ---------------------------------------------------------------- (2) one kind left out everywhere

def test_one_tick_leaves_a_kind_out_of_every_chapter_in_one_undo_step(demo):
    b, plan = demo, _plan(demo)
    files, before, marks = [len(_sub_files(plan, i)) for i in range(len(plan.sections))], _book_state(plan), _marks(plan)
    pp = b.partsPlanVm
    pp.open()
    j = _index(pp, "Answers")
    assert pp.rows.rows[j]["out"] == 0 and pp.rows.rows[j]["canLeave"]
    pp.setOut(j, True)
    assert _marks(plan) == marks and pp.dirty              # nothing before Done
    steps = len(b._undo.get(b._entry().uid) or [])
    pp.done()
    n, of = _out(plan, "Answers")
    assert n == of > 5 and _out(plan, "MCQs")[0] == 0
    assert _book_state(plan) == before                     # no part moved, named or cut otherwise
    now = [len(_sub_files(plan, i)) for i in range(len(plan.sections))]
    assert now == [f - 1 if f else 0 for f in files]       # the exporter writes one file less in each
    assert f"“Answers” is left out of the export ({of} parts)" in b.said[-1] and "Ctrl+Z" in b.said[-1]
    assert len(b._undo[b._entry().uid]) == steps + 1
    pp.open()
    assert pp.rows.rows[_index(pp, "Answers")]["out"] == 2
    pp.close()
    b.undoEdit()
    assert _marks(plan) == marks
    b.redoEdit()
    assert _out(plan, "Answers") == (of, of)


def test_left_out_in_some_chapters_is_half_ticked_and_done_leaves_it_so(demo):
    b, plan = demo, _plan(demo)
    plan.sections[1].subsections[4].left_out = True        # Answers of one chapter
    pp = b.partsPlanVm
    pp.open()
    j, of = _index(pp, "Answers"), _out(plan, "Answers")[1]
    assert pp.rows.rows[j]["out"] == 1 and pp.rows.rows[j]["outText"] == f"left out in 1 of {of}"
    pp.setName(j, "Key")                                   # another change of that row
    pp.done()
    assert _out(plan, "Key") == (1, of)
    pp.open()
    pp.setOut(j, True)
    pp.reset(j)
    assert pp.rows.rows[j]["out"] == 1 and not pp.dirty
    pp.setOut(j, True)
    pp.setOut(j, False)                                    # back in the export everywhere
    pp.done()
    assert _out(plan, "Key") == (0, of) and "is back in the export (1 part)" in b.said[-1]


def test_a_line_of_his_is_left_out_with_its_kind(demo):
    plan = _plan(demo)
    x = plan.sections[1].subsections[4]
    x.by_hand = True
    pp = demo.partsPlanVm
    pp.open()
    pp.setOut(_index(pp, "Answers"), True)
    pp.done()
    assert x.left_out and x.by_hand and len(set(_out(plan, "Answers"))) == 1


def test_only_what_has_a_file_can_be_left_out(demo):
    b, plan = demo, _plan(demo)
    pp = b.partsPlanVm
    pp.open()
    j = _index(pp, "Answers")
    pp.setCut(j, False)
    assert not pp.rows.rows[j]["canLeave"]
    pp.setCut(j, True)
    assert pp.rows.rows[j]["canLeave"]
    pp.setOut(j, True)
    pp.setCut(j, False)                                    # both chosen: a bookmark has no file
    pp.done()
    assert _out(plan, "Answers") == (0, 0) and not any(x.left_out for s in plan.sections for x in s.subsections)
    assert "no file of its own in any chapter" in b.said[-1]
    pp.open()                                              # cut again AND left out, in one Done
    j = _index(pp, "Answers")
    assert not pp.rows.rows[j]["canLeave"]
    pp.setCut(j, True)
    pp.setOut(j, True)
    pp.done()
    n, of = _out(plan, "Answers")
    assert n == of > 5


def test_what_an_uncut_kind_does_to_a_part_left_out_before_is_told(demo):
    """Short Answer left out; then MCQs... the part after it is no longer cut, so its pages would go
    with the left-out one. The careful rule (partsout.settle) still holds beside the new tick."""
    b, plan = demo, _plan(demo)
    s = plan.sections[1]
    s.subsections[3].left_out = True                       # Short Answer of one chapter
    b.left_out_as_is(b._entry())
    b._refresh_plan()
    pp = b.partsPlanVm
    pp.open()
    pp.setCut(_index(pp, "Answers"), False)                # its pages now belong to Short Answer
    pp.setOut(_index(pp, "MCQs"), True)
    pp.done()
    assert not s.subsections[3].left_out                   # so that part is exported again
    n, of = _out(plan, "MCQs")
    assert n == of > 5
    said = b.said[-1]
    assert "“MCQs” is left out" in said and "exported" in said.replace("left out of the export", ""), said


@pytest.mark.parametrize("way", ["plan", "menu"])
def test_a_part_left_out_before_does_not_undo_the_new_ones(demo, way):
    """With a part left out already, the careful rule (partsout.settle) puts back marks nobody made:
    these he made himself."""
    b, plan = demo, _plan(demo)
    plan.sections[1].subsections[3].left_out = True        # Short Answer of one chapter, for a while now
    b.left_out_as_is(b._entry())
    b._refresh_plan()
    if way == "plan":
        b.partsPlanVm.open()
        b.partsPlanVm.setOut(_index(b.partsPlanVm, "MCQs"), True)
        b.partsPlanVm.done()
    else:
        b.partView.leaveOutNamed("MCQs", True)
    n, of = _out(plan, "MCQs")
    assert n == of > 5 and plan.sections[1].subsections[3].left_out and _out(plan, "Short Answer")[0] == 1


def test_each_heading_can_be_left_out_alone(demo):
    plan = _plan(demo)
    _two_kinds(plan)
    pp = demo.partsPlanVm
    pp.open()
    pp.setOut(_index(pp, "Case-Based|COMPETENCYBASEDQUESTIONS"), True)
    pp.done()
    left = [x.printed for s in plan.sections for x in s.subsections if x.left_out]
    assert left == [COMP] * 3


def test_no_page_leaves_a_chapters_own_file(demo):
    """Leaving a kind out takes part files away, nothing else: every other part holds the same pages."""
    plan = _plan(demo)
    shape = lambda: [[(p[:4], p[4] and partnames.name_of(p[4])) for p in chapter_parts(s)] for s in plan.sections]  # noqa: E731
    was = shape()
    demo.partView.leaveOutNamed("Answers", True)
    assert shape() == was and all(s.included for s in plan.sections if s.kind.value == "chapter")


def test_the_menus_way_goes_by_the_name_he_sees_and_is_one_undo_step(demo):
    b, plan = demo, _plan(demo)
    pv, marks = b.partView, _marks(plan)
    of = _out(plan, "Answers")[1]
    assert pv.countNamed("Answers", False) == of and pv.countNamed("Answers", True) == 0
    steps = len(b._undo.get(b._entry().uid) or [])
    pv.leaveOutNamed("Answers", True)
    assert _out(plan, "Answers") == (of, of) and pv.countNamed("Answers", True) == of
    assert len(b._undo[b._entry().uid]) == steps + 1 and f"left out in {of} chapter parts" in b.said[-1]
    pv.leaveOutNamed("Answers", True)                      # nothing left to do: no empty Undo step
    assert len(b._undo[b._entry().uid]) == steps + 1
    pv.leaveOutNamed("Answers", False)
    assert _out(plan, "Answers") == (0, of)
    b.undoEdit()
    b.undoEdit()
    assert _marks(plan) == marks


def test_nothing_is_left_out_while_the_book_is_being_exported(demo, monkeypatch):
    b, marks = demo, _marks(_plan(demo))
    monkeypatch.setattr(b, "_exporting_now", lambda e: True)
    b.partView.leaveOutNamed("Answers", True)
    assert _marks(_plan(demo)) == marks


# ---------------------------------------------------------------- the window (EVERY SCREEN)

def test_the_tick_box_the_menu_cancel_and_done(window):
    win, b = window
    plan = b._entry().plan
    _two_kinds(plan)
    marks = _marks(plan)
    b.partsPlanVm.open()
    QTest.qWait(300)
    j = next(j for j, r in enumerate(b.partsPlanVm.rows.rows) if r["key"] == "MCQs")
    box = _item(win, f"partsPlanOut{j}")
    _click(win, box, Qt.MouseButton.LeftButton)
    QTest.qWait(50)
    assert b.partsPlanVm.rows.rows[j]["out"] == 2 and b.partsPlanVm.dirty
    _click(win, box, Qt.MouseButton.LeftButton)
    QTest.qWait(50)
    assert b.partsPlanVm.rows.rows[j]["out"] == 0 and not b.partsPlanVm.dirty
    menu = win.findChild(QObject, "partsPlanMenu")         # (4) right-click offers it
    _click(win, _item(win, f"partsPlanFound{j}"))
    QTest.qWait(200)
    entry = win.findChild(QObject, "partsPlanMenuOut")
    assert menu.property("visible") and entry.property("text") == "Leave out of the export in every chapter"
    _press(entry)
    QTest.qWait(200)
    assert box.property("checkState") == Qt.CheckState.Checked or int(box.property("checkState").value) == 2
    QTest.keyClick(win, Qt.Key.Key_Escape)                 # (5) asks before throwing it away
    QTest.qWait(250)
    ask = win.findChild(QObject, "partsPlanAsk")
    assert ask.property("visible") and _marks(plan) == marks
    b.partsPlanVm.cancel(True)                             # (2) Cancel: as it was
    ask.close()
    QTest.qWait(300)
    assert not _dialog(win).property("visible") and _marks(plan) == marks


def test_the_printed_heading_stands_under_the_name(window):
    win, b = window
    _two_kinds(b._entry().plan)
    b.partsPlanVm.open()
    QTest.qWait(300)
    rows = b.partsPlanVm.rows.rows
    j = next(j for j, r in enumerate(rows) if r["key"] == "Case-Based|COMPETENCYBASEDQUESTIONS")
    label = _item(win, f"partsPlanPrinted{j}")
    assert label.property("visible") and "Competency Based Questions" in label.property("text")
    assert not _item(win, "partsPlanPrinted0").property("visible")
    b.partsPlanVm.close()
    QTest.qWait(200)


def test_the_parts_menu_offers_every_chapter_at_once(window):
    win, b = window
    plan = b._entry().plan
    of = _out(plan, "Answers")[1]
    b.partView.setOpen(1, True)
    QTest.qWait(200)
    entry = win.findChild(QObject, "partMenuLeaveAll")
    row = next(x for x in _all(win.contentItem(), "partLine_4") if x.isVisible())
    _click(win, row)
    QTest.qWait(200)
    assert entry.property("visible") and entry.property("text") == f"Leave out every “Answers” ({of} parts)"
    _press(entry)
    QTest.qWait(200)
    assert _out(plan, "Answers") == (of, of)
    win.findChild(QObject, "toast").close()                # the notice lies over the lowest rows for a while
    QTest.qWait(300)
    row = next(x for x in _all(win.contentItem(), "partLine_4") if x.isVisible())
    _click(win, row)
    QTest.qWait(200)
    assert entry.property("text") == f"Put every “Answers” back ({of} parts)"
    win.findChild(QObject, "partMenu").close()
    QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    QTest.qWait(200)
    assert _out(plan, "Answers") == (0, of)


def _all(item, name):
    out = [item] if item.objectName() == name else []
    for c in item.childItems():
        out += _all(c, name)
    return out
