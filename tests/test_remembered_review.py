"""The nine faults the review of "remembered on reopening" found (24 Dec 2026): what comes back must
be what he decided, no less and no more, and nothing about remembering may stop an export.
Off-screen, made-up books (the fixtures of test_remembered)."""
import json
import os
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtCore import QUrl  # noqa: E402

from splitplus.library import corrections, learned  # noqa: E402
from splitplus.models import BookPlan, Certainty, FixKind, Section, SectionKind  # noqa: E402
from splitplus.ui.books import BookState  # noqa: E402
from splitplus.ui.models import LEFT_OUT_BY_YOU  # noqa: E402
from tests.test_redo import whole  # noqa: E402
from tests.test_remembered import (CUT, EVERYTHING, FAINT, NO_NUMBER, TILTED, _answer_everything, _asked,  # noqa: E402,F401
                                   _calm, _export_anyway, _fix, _last, _leave_out_and_undo, _pages_in, _state, opened)
from tests.test_ui_wiring import _export, make_backend, make_book, own_appdata, qapp, wait_until  # noqa: E402,F401

DROP, TURN = FixKind.DROP_BLANK, FixKind.ROTATE
CHECKS = "found by the checks"


def _settle(e):
    assert wait_until(lambda: _calm(e), 12), (e.state, e.error)


def _hold_checks(opened, monkeypatch):
    """The page checks wait until the returned gate is set."""
    gate, inspect = threading.Event(), opened.found.inspect

    def slow(*a):
        gate.wait(60)
        return inspect(*a)
    monkeypatch.setattr(opened.found, "inspect", slow)
    return gate


def _reading(opened):
    """The book opened, its page checks still running."""
    b, e, said = opened(calm=False)
    assert wait_until(lambda: e.has_plan and e.parts_done and not e.parts_running, 30) and e.quality_running
    return b, e, said


def _rescan(b, tmp_path, page):
    scan = tmp_path / "rescan.pdf"
    if not scan.exists():
        make_book(scan, ["One page"], per=1, toc=False)
    b.selectPage(page)
    b.replaceCurrentPage(QUrl.fromLocalFile(str(scan)))


def _damage(b, e, **keys):
    p = corrections._path(e.plan.fingerprint, b._corrections_dir)
    rec = json.loads(p.read_text(encoding="utf-8"))
    rec["sessions"][-1].update(keys)
    p.write_text(json.dumps(rec), encoding="utf-8")


# ---- 1: Split+'s own turn, put back, answers no question

def test_a_question_open_at_the_export_is_asked_again_on_a_page_splitplus_turned(opened):
    opened.found.pages.append((6, FAINT))
    b, e, _ = opened()
    assert f"page 6: {FAINT}" in _asked(e)
    _export_anyway(b)
    for _ in range(2):                                   # (and the time after that)
        b, e, _ = opened()
        assert f"page 6: {FAINT}" in _asked(e) and _fix(e, 6, TURN).applied
        _export_anyway(b)
    b, e, _ = opened()
    b.dismissPageDoubt([d.page for d in e.page_doubts].index(6))
    _export_anyway(b)
    b, e, _ = opened()
    assert f"page 6: {FAINT}" not in _asked(e)           # his answer, though the turn is Split+'s


def test_a_page_he_turned_himself_is_still_answered(opened):
    opened.found.pages.append((7, FAINT))
    b, e, _ = opened()
    b.selectPage(7)
    b.turnPage(180)
    _settle(e)
    _export_anyway(b)
    b, e, _ = opened()
    assert not any(q.startswith("page 7") for q in _asked(e))


# ---- 2: Undo learned with a rescan or a straightening put back

def test_undo_learned_gives_the_book_page_its_own_fixes_and_questions_back(opened, tmp_path):
    b, e, _ = opened()
    for page in (3, 6, 11):
        _rescan(b, tmp_path, page)
    b.straightenPage(12, -3.0)
    _settle(e)
    assert set(e.plan.page_edits.replaced) == {3, 6, 11}
    _export_anyway(b)
    b, e, _ = opened()
    assert set(e.plan.page_edits.replaced) == {3, 6, 11} and e.plan.page_edits.tilt == {12: -3.0}
    assert _fix(e, 6, TURN) is None and not any(q.startswith("page") for q in _asked(e))
    b.selectPage(6)
    b.turnPage(90)                                       # of the rescan: not the book page's
    _settle(e)
    was = whole(b, e)
    b.undoLearned()
    _settle(e)
    assert e.plan.page_edits.empty
    assert _state(e, 6, TURN) == (True, CHECKS) and _fix(e, 6, TURN).rotate_degrees == 90
    assert _state(e, 11, DROP) == (True, CHECKS) and len(e.plan.fixes) == 2
    assert sorted(_asked(e)) == sorted(EVERYTHING)
    after = whole(b, e)
    b.undoEdit()
    _settle(e)
    assert whole(b, e) == was
    b.redoEdit()
    _settle(e)
    assert whole(b, e) == after
    _export_anyway(b)
    assert 11 not in _pages_in(tmp_path / "book")


# ---- 3: his own leaving out is his, also where the checks had done it

def test_a_page_he_kept_and_then_left_out_stays_out_while_the_checks_run(opened, tmp_path, monkeypatch):
    b, e, _ = opened()
    b.selectPage(11)
    b.keepPage()
    b.leaveOutPage()
    assert _state(e, 11, DROP) == (True, LEFT_OUT_BY_YOU) and b._fix_label(_fix(e, 11, DROP)) == "Left out page 11"
    b.undoEdit()
    assert _state(e, 11, DROP) == (False, CHECKS)        # Undo: kept, and the checks' fix again
    b.undoEdit()
    assert _state(e, 11, DROP) == (True, CHECKS)
    b.redoEdit()
    b.redoEdit()
    assert _state(e, 11, DROP) == (True, LEFT_OUT_BY_YOU)
    _export_anyway(b)
    assert _last(e, b)["left_out_pages"] == [11]
    gate = _hold_checks(opened, monkeypatch)
    b, e, _ = _reading(opened)
    _export_anyway(b)
    assert 11 not in _pages_in(tmp_path / "book")
    gate.set()
    _settle(e)
    assert [_state(e, 11, DROP)] == [(True, LEFT_OUT_BY_YOU)] and len([f for f in e.plan.fixes if f.page == 11]) == 1


def test_a_page_left_out_while_the_checks_run_goes_back_to_what_they_say(opened, monkeypatch):
    gate = _hold_checks(opened, monkeypatch)
    b, e, _ = _reading(opened)
    b.selectPage(11)
    b.leaveOutPage()
    gate.set()
    _settle(e)
    assert _state(e, 11, DROP) == (True, LEFT_OUT_BY_YOU)
    b.undoEdit()
    assert _state(e, 11, DROP) == (True, CHECKS)


# ---- 4: a new name, number, kind or tick is no answer to a doubt

@pytest.mark.parametrize("change", ["name", "number", "kind", "tick"])
def test_a_doubtful_start_he_only_renamed_or_ticked_off_is_still_asked_about(opened, change):
    opened.found.start = first = "the heading is read faintly"
    b, e, _ = opened()
    b.selectSection(1)
    if change == "name":
        b.renameSection("Journal Proper", "2")
    elif change == "number":
        b.renameSection("Journal", "12")
    elif change == "kind":
        e.plan.sections[1].kind = SectionKind.APPENDIX
        b._refresh_plan()
    else:
        b.toggleIncluded()
    assert _asked(e)[0] == f"start 5: {first}; {CUT}"
    was = (e.plan.sections[1].title, e.plan.sections[1].number, e.plan.sections[1].kind, e.plan.sections[1].included)
    _export_anyway(b)
    b, e, _ = opened()
    s = e.plan.sections[1]
    assert (s.title, s.number, s.kind, s.included) == was and s.source == learned.SOURCE
    assert _asked(e)[0] == f"start 5: {first}; {CUT}"
    b.selectSection(1)
    b.markLooksRight()
    _export_anyway(b)
    b, e, _ = opened()
    assert e.plan.sections[1].certainty == Certainty.SURE and e.plan.sections[1].title == was[0]


def test_a_start_he_moved_or_added_comes_back_sure(opened):
    opened.found.cut = False
    b, e, _ = opened()
    b.selectSection(1)
    b.nudgeStart(1)
    b.selectSection(2)
    b.splitSectionAt(11)
    _export_anyway(b)
    b, e, _ = opened()
    assert [(s.start_page, s.certainty) for s in e.plan.sections[1:]] == [(p, Certainty.SURE) for p in (6, 9, 11)]


# ---- 5: his answers are not lost by Undo learned and its Undo

def test_undo_learned_and_its_undo_keep_his_answers(opened):
    b, e, _ = opened()
    _answer_everything(b, e)
    _export(b)
    got = _last(e, b)["answers"]
    b, e, _ = opened()
    b.undoLearned()
    b.undoEdit()
    _settle(e)
    assert _asked(e) == []
    _export_anyway(b)
    assert {k: len(v) for k, v in _last(e, b)["answers"].items()} == {k: len(v) for k, v in got.items()}
    b.undoLearned()                                      # (nothing to take back any more: no harm)
    b.redoEdit()
    _settle(e)
    assert sorted(_asked(e)) == sorted(EVERYTHING)
    _export_anyway(b)
    assert "answers" not in _last(e, b)                  # taken back: they are no answers
    b, e, _ = opened()
    assert sorted(_asked(e)) == sorted(EVERYTHING)


def test_a_question_only_undo_learned_asked_is_no_answer_of_his(opened, monkeypatch):
    gate = _hold_checks(opened, monkeypatch)
    b, e, _ = _reading(opened)
    b.selectPage(3)
    b.leaveOutPage()                                     # before the checks asked about it
    gate.set()
    _settle(e)
    _export_anyway(b)
    b, e, _ = opened()
    assert "answers" not in _last(e, b)
    b.undoLearned()
    _settle(e)
    assert f"page 3: {FAINT}" in _asked(e)
    b.undoEdit()
    _settle(e)
    assert _fix(e, 3, DROP).applied and f"page 3: {FAINT}" not in _asked(e)
    _export_anyway(b)
    assert "answers" not in _last(e, b)


def test_his_answers_are_kept_when_the_window_closes_after_undo_learned_and_back(make_backend, opened, tmp_path):  # noqa: F811
    b, e, _ = opened()
    _answer_everything(b, e)
    _export(b)
    got = _last(e, b)["answers"]
    base = b._corrections_dir

    def start():
        b = make_backend(analyzer=opened.found.analyse, part_finder=opened.found.parts, inspector=opened.found.inspect,
                         open_books_dir=tmp_path / "open")
        b._corrections_dir = base
        b.setOpenAfterExport(False)
        b.setIfSplit(2)
        b.bring_back_books()
        return b
    b = start()
    (e,) = b.add_paths([opened.pdf])
    assert wait_until(lambda: e.state in (BookState.HELD, BookState.READY))
    if e.state == BookState.HELD:
        b.addAnyway()
    _settle(e)
    b.undoLearned()
    b.undoEdit()
    _settle(e)
    b.shutdown()
    b = start()
    assert wait_until(lambda: b._entries and _calm(b._entries[0]))
    e = b._entries[0]
    assert _asked(e) == []
    _export_anyway(b)
    assert {k: len(v) for k, v in _last(e, b)["answers"].items()} == {k: len(v) for k, v in got.items()}


# ---- 6: questions that come after Undo learned belong in its Undo step

@pytest.mark.parametrize("undone_first", [False, True])
def test_questions_that_come_after_undo_learned_go_with_its_undo(opened, monkeypatch, undone_first):
    b, e, _ = opened()
    b.selectPage(3)
    b.leaveOutPage()
    _answer_everything(b, e)
    _export(b)
    gate = _hold_checks(opened, monkeypatch)
    b, e, _ = _reading(opened)
    b.undoLearned()
    if undone_first:
        b.undoEdit()
    gate.set()
    _settle(e)
    if undone_first:
        assert _state(e, 3, DROP) == (True, LEFT_OUT_BY_YOU) and _asked(e) == []
        b.redoEdit()
        _settle(e)
    assert _fix(e, 3, DROP) is None and sorted(_asked(e)) == sorted(EVERYTHING)
    assert _state(e, 6, TURN) == (True, CHECKS) and _state(e, 11, DROP) == (True, CHECKS)
    for _ in range(2):
        b.undoEdit()
        _settle(e)
        assert _state(e, 3, DROP) == (True, LEFT_OUT_BY_YOU) and _asked(e) == []
        assert sorted((f.page, f.kind) for f in e.plan.fixes) == [(3, DROP), (6, TURN), (11, DROP)]
        b.redoEdit()
        _settle(e)
        assert _fix(e, 3, DROP) is None and sorted(_asked(e)) == sorted(EVERYTHING)


# ---- 7: nothing about the record may stop an export

@pytest.mark.parametrize("bad", [[{"page": [3], "why": FAINT}], [{"page": {"a": 1}}], 4, [None, "x"], [{"page": True, "why": 3}]])
def test_a_damaged_answer_neither_stops_the_export_nor_the_rest(opened, tmp_path, bad):
    _leave_out_and_undo(opened)
    b, e, _ = opened()
    good = _last(e, b)["answers"]
    _damage(b, e, answers={**good, "pages": bad, "suggestions": [{"page": [1], "title": {}}, *good["suggestions"]],
                           "starts": [{"page": [5]}, *good["starts"]], "parts": [{"page": 10, "y": "x"}, *good["parts"]]})
    b, e, _ = opened()
    assert sorted(_asked(e)) == sorted([f"page 3: {FAINT}", f"page 12: {TILTED}"])
    assert _state(e, 2, DROP) == (True, LEFT_OUT_BY_YOU)
    _export_anyway(b)
    assert 2 not in _pages_in(tmp_path / "book") and _last(e, b)["left_out_pages"] == [2]


@pytest.mark.parametrize("what", ["answers_of", "undone_of", "left_out_of", "hand_parts_of", "parts_of", "record"])
def test_a_fault_in_the_record_never_stops_the_files(opened, tmp_path, monkeypatch, what):
    b, e, _ = opened()

    def broken(*a, **k):
        raise RuntimeError("made up")
    monkeypatch.setattr(corrections, what, broken)
    _export_anyway(b)
    assert {p for p in _pages_in(tmp_path / "book") if p <= 12} == set(range(1, 13)) - {11}


# ---- 8: leaving out and keeping decides nothing

def test_a_page_left_out_and_kept_before_the_checks_is_still_asked_about(opened, monkeypatch):
    gate = _hold_checks(opened, monkeypatch)
    b, e, _ = _reading(opened)
    b.selectPage(3)
    b.leaveOutPage()
    b.keepPage()
    _export_anyway(b)
    gate.set()
    _settle(e)
    assert f"page 3: {FAINT}" in _asked(e)               # he was never asked, and the page is in the files
    b.undoEdit()
    assert f"page 3: {FAINT}" not in _asked(e) and _fix(e, 3, DROP).applied
    b.undoEdit()
    assert f"page 3: {FAINT}" in _asked(e) and _fix(e, 3, DROP) is None
    b, e, _ = opened()
    assert f"page 3: {FAINT}" in _asked(e)


# ---- 9: two starts on one page

@pytest.mark.parametrize("said", [0, 1])
def test_an_answer_about_one_of_two_same_named_starts_on_a_page_is_for_that_one(said):
    def two():
        return [Section(5, 5, SectionKind.CHAPTER, "Exercises", "", Certainty.CHECK, NO_NUMBER, start_y=0.0, end_y=0.5),
                Section(5, 8, SectionKind.CHAPTER, "Exercises", "", Certainty.CHECK, NO_NUMBER, start_y=0.5)]
    secs = two()
    learned.answer(secs[said])
    answers = json.loads(json.dumps(corrections.answers_of(secs)))
    again = two()
    assert learned.settle(again, answers) == 1
    assert [s.certainty == Certainty.SURE for s in again] == [said == 0, said == 1]


# ---- the notice when his chapters do not fit

def test_the_notice_says_his_turns_and_page_order_were_not_put_back(opened, monkeypatch):
    b, e, _ = opened()
    b.selectPage(2)
    b.leaveOutPage()
    _export_anyway(b)
    real = BookPlan.check
    monkeypatch.setattr(BookPlan, "check", lambda self: ["made up"])
    b2, e2, said = opened()
    assert any("do not fit" in m for m in said) and not any("turned" in m or "order" in m for m in said), said
    monkeypatch.setattr(BookPlan, "check", real)
    b, e, _ = opened()
    b.selectPage(7)
    b.turnPage(180)
    b.selectPage(10)
    b.movePageBy(1)
    _settle(e)
    _export_anyway(b)
    monkeypatch.setattr(BookPlan, "check", lambda self: ["made up"])
    b, e, said = opened()
    (text,) = [m for m in said if "do not fit" in m]
    assert "the page you turned" in text and "page order" in text and "not put back" in text
    assert _state(e, 2, DROP) == (True, LEFT_OUT_BY_YOU) and _fix(e, 7, TURN) is None and e.plan.page_edits.empty


# ---- the whole of it, round after round

def _effect(e):
    return {"fixes": sorted((f.page, f.kind.value, f.rotate_degrees, f.applied) for f in e.plan.fixes),
            "edits": e.plan.page_edits.to_dict(), "asked": sorted(_asked(e)),
            "starts": [(s.start_page, round(s.start_y, 3), s.title, s.number, s.kind.value, s.included, s.certainty.value)
                       for s in e.plan.sections],
            "parts": [(x.start_page, x.short or x.title, x.by_hand, x.certainty.value)
                      for s in e.plan.sections for x in s.subsections]}


def test_two_rounds_of_export_and_reopen_change_nothing(opened, tmp_path):
    opened.found.pages += [(6, FAINT), (4, FAINT), (8, TILTED)]
    b, e, _ = opened()
    b.selectPage(2)
    b.leaveOutPage()
    b.selectPage(7)
    b.turnPage(180)
    b.undoFix(e.plan.fixes.index(_fix(e, 11, DROP)))
    b.straightenPage(8, 2.0)
    b.selectPage(10)
    b.movePageBy(1)
    b.selectSection(1)
    b.renameSection("Journal Proper", "2")               # its question stays open
    b.dismissPageDoubt([d.page for d in e.page_doubts].index(3))
    b.dismissSuggestion(0)
    _settle(e)
    was = _effect(e)
    assert len(was["asked"]) == 6, was["asked"]          # the start, the part, pages 4, 6 and 12, one possible start
    _export_anyway(b)
    pages = _pages_in(tmp_path / "book")
    for _ in range(2):
        b, e, _ = opened()
        assert _effect(e) == was
        _export_anyway(b)
        assert _pages_in(tmp_path / "book") == pages and 2 not in pages and 11 in pages


def test_undo_learned_while_the_parts_are_looked_for(opened, monkeypatch):
    """The part search answers after Undo learned (and after its Undo): each copy of the plan gets
    the doubts it should have, his answers where they are in force and nowhere else."""
    _leave_out_and_undo(opened)
    gate, parts = threading.Event(), opened.found.parts

    def slow(*a, **k):
        gate.wait(60)
        return parts(*a, **k)
    for back_first in (False, True):
        gate.clear()
        monkeypatch.setattr(opened.found, "parts", slow)
        b, e, _ = opened(calm=False)
        assert wait_until(lambda: e.has_plan and not e.quality_running, 30) and e.parts_running
        b.undoLearned()
        if back_first:
            b.undoEdit()
        gate.set()
        _settle(e)
        for k in range(4):
            if (k % 2 == 0) == back_first:
                assert _asked(e) == [] and _state(e, 2, DROP) == (True, LEFT_OUT_BY_YOU)
                b.redoEdit()
            else:
                assert sorted(_asked(e)) == sorted(EVERYTHING) and _fix(e, 2, DROP) is None
                b.undoEdit()
            _settle(e)


def test_undo_learned_and_back_while_the_parts_are_looked_for_again(opened, monkeypatch):
    """The parts were found and his answers in force; Undo learned looks for them once more."""
    _leave_out_and_undo(opened)
    b, e, _ = opened()
    gate, parts = threading.Event(), opened.found.parts

    def slow(*a, **k):
        gate.wait(60)
        return parts(*a, **k)
    monkeypatch.setattr(b, "_find_parts", slow)
    b.undoLearned()
    b.undoEdit()
    gate.set()
    _settle(e)
    for _ in range(2):
        assert _asked(e) == []
        b.redoEdit()
        _settle(e)
        assert sorted(_asked(e)) == sorted(EVERYTHING)
        b.undoEdit()
        _settle(e)


def test_a_joined_book_remembers_too(make_backend, tmp_path):  # noqa: F811
    from tests.test_remembered import Doubts
    found = Doubts()
    parts = [make_book(tmp_path / "Sums_P1.pdf", ["Ledger"], per=6, toc=False),
             make_book(tmp_path / "Sums_P2.pdf", ["Journal"], per=6, toc=False)]

    def go():
        b = make_backend(analyzer=found.analyse, part_finder=found.parts, inspector=found.inspect)
        b.setOpenAfterExport(False)
        b.setIfSplit(2)
        b.joinVm.open([QUrl.fromLocalFile(str(p)) for p in parts])
        assert wait_until(lambda: b.joinVm.canJoin and not b.joinVm.busy, 30), b.joinVm.problem
        b.joinVm.joinAndSplit()
        assert wait_until(lambda: b._entries and b._entries[-1].state in (BookState.HELD, BookState.READY), 30)
        e = b._entries[-1]
        if e.state == BookState.HELD:
            b.addAnyway()
        _settle(e)
        assert e.join is not None and e.plan.page_count == 12
        return b, e
    b, e = go()
    b.selectPage(2)
    b.leaveOutPage()
    b.undoFix(e.plan.fixes.index(_fix(e, 11, DROP)))
    _answer_everything(b, e)
    was = _effect(e)
    _export(b)
    assert _last(e, b)["left_out_pages"] == [2]
    b, e = go()
    assert _effect(e) == was
    b.undoLearned()
    _settle(e)
    assert sorted(_asked(e)) == sorted(EVERYTHING) and _fix(e, 2, DROP) is None and _fix(e, 11, DROP).applied
