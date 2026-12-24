"""What he decided about a book comes back when he adds it again after an export (24 Dec 2026):
the pages he left out and the page fixes he undid, the questions he answered, and his work on a
chapter file. An answer counts for the same question only. Off-screen, made-up books."""
import copy
import json
import os
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from pathlib import Path  # noqa: E402

import pymupdf  # noqa: E402
import pytest  # noqa: E402

from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.library import corrections, learned  # noqa: E402
from splitplus.models import (BookPlan, Certainty, FixKind, PageFix, Section, SectionKind, SubKind,  # noqa: E402
                              SubSection, Suggestion)
from splitplus.quality.book import NeedsYou, QualityReport  # noqa: E402
from splitplus.subsections import finder  # noqa: E402
from splitplus.ui.books import BookState  # noqa: E402
from splitplus.ui.models import LEFT_OUT_BY_YOU  # noqa: E402
from tests.test_redo import whole  # noqa: E402
from tests.test_ui_wiring import _export, make_backend, make_book, own_appdata, qapp, wait_until  # noqa: E402,F401

TITLES = ["Ledger", "Journal", "Trial Balance"]          # 4 pages each: 1-4, 5-8, 9-12
NO_NUMBER = "its number was not read"
FAINT = "Very faint page: it may be blank, or the print may be too light to read."
TILTED = "Page is tilted about 9 degrees - too much to straighten safely."
CUT = finder.part_way_text(5, 0.2, True)


class Doubts:
    """What this 'engine' finds and asks; a test changes it between two openings of the book."""

    def __init__(self):
        self.start, self.part, self.cut = NO_NUMBER, "heading read faintly", True
        self.pages = [(3, FAINT), (12, TILTED)]
        self.fixes = [(6, FixKind.ROTATE, 90), (11, FixKind.DROP_BLANK, 0)]
        self.suggestions = [Suggestion(7, "Worked Examples", "chapter", "listed on p. 7", "contents"),
                            Suggestion(None, "Lost Chapter", "chapter", "page not found", "contents")]

    def analyse(self, path, profile=None, progress=None, cancel=None):
        with pymupdf.open(path) as d:
            n = d.page_count
        secs = [Section(1 + 4 * i, 4 + 4 * i, SectionKind.CHAPTER, t, str(i + 1), Certainty.SURE, "", "contents")
                for i, t in enumerate(TITLES)]
        secs[1].certainty, secs[1].why = Certainty.CHECK, self.start
        return BookPlan(str(path), fingerprint(path), n, sections=secs, suggestions=list(self.suggestions))

    def parts(self, path, plan, progress=None, cancel=None):
        plan = copy.deepcopy(plan)                # what was asked about stays as it was, as with the real finder
        for prev, s in zip(plan.sections, plan.sections[1:]):
            if self.cut and s.start_page == 5 and s.start_y == 0.0 and prev.end_page == 4:
                s.start_y, prev.end_page, prev.end_y = 0.2, 5, 0.2
                finder.mark_start(s, CUT, True)
        s = next((x for x in plan.sections if x.start_page <= 10 <= x.end_page), None)
        if s is not None:
            s.subsections = [x for x in s.subsections if x.by_hand] + [
                SubSection(10, 0.0, SubKind.OBJECTIVE, "Multiple Choice Questions", Certainty.CHECK, self.part, "MCQs")]
        return plan

    def inspect(self, path, progress=None, cancel=None):
        return QualityReport(str(path), 12, fixes=[PageFix(p, k, d, "found by the checks") for p, k, d in self.fixes],
                             needs_you=[NeedsYou(p, w) for p, w in self.pages])


@pytest.fixture
def opened(make_backend, tmp_path):  # noqa: F811
    """opened() = Split+ started afresh and the same book added: (backend, book, what it said)."""
    found = Doubts()
    pdf = make_book(tmp_path / "book.pdf", TITLES)

    def go(path=pdf, calm=True):
        b = make_backend(analyzer=found.analyse, part_finder=found.parts, inspector=found.inspect)
        b.setOpenAfterExport(False)
        b.setIfSplit(2)                                            # replace, without asking
        said = []
        b.message.connect(said.append)
        (e,) = b.add_paths([path])
        assert wait_until(lambda: e.state in (BookState.HELD, BookState.READY)), e.state
        if e.state == BookState.HELD:
            b.addAnyway()                                          # "Seen this book before"
        assert not calm or wait_until(lambda: _calm(e), 30), (e.state, e.error)
        return b, e, said
    go.found, go.pdf = found, pdf
    return go


def _calm(e) -> bool:
    return e.has_plan and e.parts_done and not e.parts_running and not e.quality_running and not e.turns_checking


def _answer_everything(b, e):
    b.selectSection(1)
    b.markLooksRight()
    b.partLooksRight(2, next(k for k, x in enumerate(e.plan.sections[2].subsections) if x.start_page == 10))
    while e.page_doubts:
        b.dismissPageDoubt(0)
    while e.plan.suggestions:
        b.dismissSuggestion(0)
    assert _asked(e) == []


def _asked(e) -> list:
    """Every question open now, in words."""
    return ([f"start {s.start_page}: {s.why}" for s in e.plan.sections if s.certainty == Certainty.CHECK]
            + [f"part {x.start_page}: {x.why}" for s in e.plan.sections for x in s.subsections
               if x.certainty == Certainty.CHECK]
            + [f"page {d.page}: {d.why}" for d in e.page_doubts] + [f"maybe {g.title}" for g in e.plan.suggestions])


EVERYTHING = [f"start 5: {NO_NUMBER}; {CUT}", "part 10: heading read faintly", f"page 3: {FAINT}", f"page 12: {TILTED}",
              "maybe Worked Examples", "maybe Lost Chapter"]


def _pages_in(folder: Path) -> list[int]:
    """The book pages in the files of an export, by the number printed at each page's foot."""
    out = []
    for f in sorted(folder.glob("*.pdf")):
        if f.stem.endswith(" - Index"):
            continue
        with pymupdf.open(f) as d:
            for pg in d:
                foot = [w[4] for w in pg.get_text("words") if w[4].isdigit() and w[1] > 0.9 * pg.rect.height]
                out += [int(x) for x in foot]
    return sorted(out)


def _fix(e, page, kind):
    return next((f for f in e.plan.fixes if (f.page, f.kind) == (page, kind)), None)


def _state(e, page, kind):
    f = _fix(e, page, kind)
    return None if f is None else (f.applied, f.reason)


def _last(e, b) -> dict:
    return corrections.load(e.plan.fingerprint, b._corrections_dir)["sessions"][-1]


# ------------------------------------------------------------------ 1. pages and page fixes

def _leave_out_and_undo(opened):
    b, e, _ = opened()
    assert _state(e, 11, FixKind.DROP_BLANK) == (True, "found by the checks")
    b.selectPage(2)
    b.leaveOutPage()
    b.undoFix(e.plan.fixes.index(_fix(e, 11, FixKind.DROP_BLANK)))      # page 11 is not blank: kept
    b.undoFix(e.plan.fixes.index(_fix(e, 6, FixKind.ROTATE)))           # and page 6 is upright
    assert wait_until(lambda: _calm(e), 30)
    _answer_everything(b, e)
    _export(b)
    return b, e


def test_left_out_pages_and_undone_fixes_come_back_and_the_second_export_holds_the_same_pages(opened, tmp_path):
    b, e = _leave_out_and_undo(opened)
    first = _pages_in(tmp_path / "book")
    assert 2 not in first and 11 in first and set(first) == set(range(1, 13)) - {2}
    assert _last(e, b)["left_out_pages"] == [2]
    assert [(u["page"], u["kind"]) for u in _last(e, b)["undone_fixes"]] == [(6, "rotate"), (11, "drop_blank")]

    b, e, said = opened()
    assert _state(e, 2, FixKind.DROP_BLANK) == (True, LEFT_OUT_BY_YOU)
    assert _state(e, 11, FixKind.DROP_BLANK) == (False, "found by the checks")     # listed, not in force
    assert _state(e, 6, FixKind.ROTATE) == (False, "found by the checks")
    assert len([f for f in e.plan.fixes if f.page in (2, 6, 11)]) == 3
    assert any("1 page you left out stays out" in m and "2 page fixes you undid stay undone" in m for m in said), said
    assert "1 page you left out stays out" in b.learnedText
    _export(b)                                                     # nothing touched, nothing asked
    assert _pages_in(tmp_path / "book") == first
    b, e, _ = opened()                                             # ... and a third time
    assert _state(e, 2, FixKind.DROP_BLANK) == (True, LEFT_OUT_BY_YOU) and not _fix(e, 11, FixKind.DROP_BLANK).applied
    b.undoFix(e.plan.fixes.index(_fix(e, 11, FixKind.DROP_BLANK)))  # switched on again from the list
    b.selectPage(2)
    b.keepPage()
    _export(b)
    assert set(_pages_in(tmp_path / "book")) == set(range(1, 13)) - {11}
    b, e, _ = opened()
    assert _fix(e, 2, FixKind.DROP_BLANK) is None and _fix(e, 11, FixKind.DROP_BLANK).applied


def test_a_question_about_a_page_whose_fix_he_undid_is_still_asked(opened):
    _leave_out_and_undo(opened)
    opened.found.pages.append((6, FAINT))                          # not asked last time
    b, e, _ = opened()
    assert _asked(e) == [f"page 6: {FAINT}"]


def test_undo_learned_takes_all_of_it_back_as_one_step(opened):
    _leave_out_and_undo(opened)
    b, e, _ = opened()
    assert _asked(e) == []
    was = whole(b, e)
    n = len(b._undo.get(e.uid, []))
    b.undoLearned()
    assert len(b._undo[e.uid]) == n + 1
    assert wait_until(lambda: _calm(e), 30)
    assert _fix(e, 2, FixKind.DROP_BLANK) is None                  # as Split+ found it: the checks' fixes in force
    assert _state(e, 11, FixKind.DROP_BLANK) == (True, "found by the checks")
    assert _state(e, 6, FixKind.ROTATE) == (True, "found by the checks")
    assert sorted(_asked(e)) == sorted(EVERYTHING)
    assert b.learnedText == ""
    after = whole(b, e)
    b.undoEdit()
    assert wait_until(lambda: _calm(e), 30)
    assert whole(b, e) == was
    b.redoEdit()
    assert wait_until(lambda: _calm(e), 30)
    assert whole(b, e) == after
    _export_anyway(b)                                              # what is exported now is what counts next time
    last = _last(e, b)
    assert "left_out_pages" not in last and "undone_fixes" not in last and "answers" not in last


def test_undo_learned_with_page_edits_of_his_is_one_step_too(opened):
    b, e, _ = opened()
    b.selectPage(10)
    b.movePageBy(1)
    b.selectPage(2)
    b.leaveOutPage()
    b.undoFix(e.plan.fixes.index(_fix(e, 11, FixKind.DROP_BLANK)))
    _answer_everything(b, e)
    _export(b)
    b, e, _ = opened()
    assert not e.plan.page_edits.empty
    was = whole(b, e)
    b.undoLearned()
    assert wait_until(lambda: _calm(e), 30)
    after = whole(b, e)
    assert e.plan.page_edits.empty and _fix(e, 2, FixKind.DROP_BLANK) is None
    assert _fix(e, 11, FixKind.DROP_BLANK).applied and sorted(_asked(e)) == sorted(EVERYTHING)
    b.undoEdit()
    assert wait_until(lambda: _calm(e), 30)
    assert whole(b, e) == was
    b.redoEdit()
    assert wait_until(lambda: _calm(e), 30)
    assert whole(b, e) == after


def test_undo_learned_while_the_page_checks_still_run(opened):
    _leave_out_and_undo(opened)
    go, inspect = threading.Event(), opened.found.inspect

    def slow(*a):
        assert go.wait(30)
        return inspect(*a)
    opened.found.inspect = slow
    b, e, _ = opened(calm=False)
    assert wait_until(lambda: e.has_plan and e.parts_done, 30) and e.quality_running
    assert _state(e, 2, FixKind.DROP_BLANK) == (True, LEFT_OUT_BY_YOU)
    b.undoLearned()
    assert e.plan.fixes == []
    go.set()
    assert wait_until(lambda: _calm(e), 30)
    assert _fix(e, 6, FixKind.ROTATE).applied and _fix(e, 11, FixKind.DROP_BLANK).applied
    assert sorted(_asked(e)) == sorted(EVERYTHING)
    b.undoEdit()
    assert wait_until(lambda: _calm(e), 30)
    assert _state(e, 2, FixKind.DROP_BLANK) == (True, LEFT_OUT_BY_YOU)
    assert not _fix(e, 6, FixKind.ROTATE).applied and not _fix(e, 11, FixKind.DROP_BLANK).applied
    assert len(e.plan.fixes) == 3


def _export_anyway(b):
    """Export with questions open: he says yes to "Export all the same"."""
    done = []
    b.exportFinished.connect(lambda text, ok: done.append((text, ok)))
    b.exportNow()
    assert wait_until(lambda: done) and done[-1][1], done


# ------------------------------------------------------------------ 3. questions he answered

def test_every_kind_of_answered_question_is_not_asked_again(opened):
    b, e, _ = opened()
    assert sorted(_asked(e)) == sorted(EVERYTHING)
    _answer_everything(b, e)
    _export(b)
    got = _last(e, b)["answers"]
    assert got["starts"] == [{"page": 5, "y": 0.2, "title": "Journal", "why": f"{NO_NUMBER}; {CUT}"}]
    assert [(x["page"], x["key"], x["why"]) for x in got["parts"]] == [(10, "MCQs", "heading read faintly")]
    assert got["pages"] == [{"page": 3, "why": FAINT}, {"page": 12, "why": TILTED}]
    assert [(x["page"], x["title"]) for x in got["suggestions"]] == [(7, "Worked Examples"), (None, "Lost Chapter")]

    b, e, said = opened()
    assert _asked(e) == [] and b.needsCount == 0
    assert e.plan.sections[1].source == learned.SOURCE             # marked, never silent
    assert any("6 questions you answered before are not asked again" in m for m in said), said
    _export(b)
    assert _last(e, b)["answers"] == got                           # and kept by the next export
    b, e, _ = opened()
    assert _asked(e) == []


def test_yes_to_a_possible_start_that_was_one_already_is_not_asked_again(opened):
    opened.found.suggestions = [Suggestion(9, "Trial Balance", "chapter", "listed on p. 9", "contents")]
    b, e, _ = opened()
    b.acceptSuggestion(0)
    _answer_everything(b, e)
    _export(b)
    b, e, _ = opened()
    assert _asked(e) == []


def test_one_answer_for_a_whole_group_counts_for_each(opened):
    b, e, _ = opened()
    b.setSubsectionFiles(True)
    for group in list(b._cards):
        if b._cards[group].rows and group != "problem":
            b.answerGroup(group)
    assert _asked(e) == []
    _export(b)
    b, e, _ = opened()
    assert _asked(e) == []


def test_a_part_he_answered_and_found_again_keeps_the_answer(opened):
    b, e, _ = opened()
    _answer_everything(b, e)
    b._look_for_parts(e)                                           # as after the chapter table
    assert wait_until(lambda: _calm(e), 30) and _asked(e) == []
    _export(b)
    assert len(_last(e, b)["answers"]["parts"]) == 1


def test_a_doubt_raised_again_when_a_page_is_turned_is_not_asked_again(opened, monkeypatch):
    """The page checks turn the part's page after the part search: it is read again."""
    from splitplus.ui import turnedparts
    opened.found.fixes, runs = [], []

    def read_again(plan, pages, failed=frozenset()):
        x = next(x for x in plan.sections[2].subsections if x.start_page == 10)
        x.certainty, x.why, x.answered = Certainty.CHECK, "heading read faintly", ""
        runs.append(1)
        return []
    monkeypatch.setattr(turnedparts, "merge", read_again)
    b, e, _ = opened()
    _answer_everything(b, e)
    _export(b)
    opened.found.fixes = [(10, FixKind.ROTATE, 180)]
    b, e, _ = opened()
    assert runs and _asked(e) == []


@pytest.mark.parametrize("change, asked", [
    (lambda f: setattr(f, "start", "two titles were read here"), [f"start 5: two titles were read here; {CUT}"]),
    (lambda f: setattr(f, "part", "it may be an answer key"), ["part 10: it may be an answer key"]),
    (lambda f: f.pages.append((3, TILTED)), [f"page 3: {TILTED}"]),
    (lambda f: f.pages.append((4, FAINT)), [f"page 4: {FAINT}"]),
    (lambda f: f.suggestions.append(Suggestion(7, "Worked Examples", "chapter", "bold heading on p. 7", "heading")),
     ["maybe Worked Examples"]),
])
def test_another_doubt_on_the_same_page_is_still_asked(opened, change, asked):
    b, e, _ = opened()
    _answer_everything(b, e)
    _export(b)
    change(opened.found)
    b, e, _ = opened()
    assert _asked(e) == asked


def test_a_doubt_the_part_search_adds_later_is_asked_when_he_never_saw_it(opened):
    opened.found.cut = False
    b, e, _ = opened()
    _answer_everything(b, e)
    _export(b)
    opened.found.cut = True
    b, e, _ = opened()
    assert len(_asked(e)) == 1 and _asked(e)[0].endswith(CUT)


def test_a_start_nobody_answered_stays_in_doubt(opened):
    b, e, _ = opened()
    b.selectPage(2)
    b.leaveOutPage()
    _export_anyway(b)                                              # exported with the questions open
    b, e, _ = opened()
    assert _state(e, 2, FixKind.DROP_BLANK) == (True, LEFT_OUT_BY_YOU)
    assert sorted(_asked(e)) == sorted(EVERYTHING)


def test_an_answer_he_took_back_is_no_answer(opened):
    b, e, _ = opened()
    _answer_everything(b, e)
    for _ in range(6):
        b.undoEdit()
    assert sorted(_asked(e)) == sorted(EVERYTHING)
    _export_anyway(b)
    assert "answers" not in _last(e, b)


def test_a_record_without_the_new_keys_works_as_before(opened):
    _leave_out_and_undo(opened)
    b, e, _ = opened()
    p = corrections._path(e.plan.fingerprint, b._corrections_dir)
    rec = json.loads(p.read_text(encoding="utf-8"))
    for k in ("left_out_pages", "undone_fixes", "answers"):
        del rec["sessions"][-1][k]
    p.write_text(json.dumps(rec), encoding="utf-8")
    b, e, said = opened()
    assert _fix(e, 2, FixKind.DROP_BLANK) is None and _fix(e, 11, FixKind.DROP_BLANK).applied
    assert sorted(_asked(e)) == sorted(EVERYTHING) and not any("you answered" in m for m in said)


def test_damaged_keys_never_cost_the_plan(opened):
    _leave_out_and_undo(opened)
    b, e, _ = opened()
    p = corrections._path(e.plan.fingerprint, b._corrections_dir)
    rec = json.loads(p.read_text(encoding="utf-8"))
    rec["sessions"][-1].update(left_out_pages=["x", 99, 2], undone_fixes=[{"page": 5}, 7, {"page": 6, "kind": "?"}],
                               answers={"starts": [{"page": 5}, 3], "parts": [{"page": 10}], "pages": 4})
    p.write_text(json.dumps(rec), encoding="utf-8")
    b, e, _ = opened()
    assert _state(e, 2, FixKind.DROP_BLANK) == (True, LEFT_OUT_BY_YOU)
    assert [s.start_page for s in e.plan.sections] == [1, 5, 9]
    assert sorted(_asked(e)) == sorted(EVERYTHING)


def test_a_publisher_rule_carries_no_answers_and_no_pages(tmp_path):
    engine = [corrections.Start(1), *(corrections.Start(p) for p in (10, 20, 30))]
    his = [corrections.Start(1), *(corrections.Start(p - 1) for p in (10, 20, 30))]
    corrections.record("1:a", "11A_WB_TB_ABC_2025", 40, engine, his, base=tmp_path, left_out_pages=[2],
                       undone_fixes=[{"page": 3, "kind": "rotate", "degrees": 90, "reason": "x"}],
                       answers={"starts": [{"page": p, "title": "", "why": "odd"} for p in (9, 10, 19, 20)]})
    secs = [Section(1, 9, title="A"), Section(10, 19, title="B", certainty=Certainty.CHECK, why="odd"),
            Section(20, 40, title="C", certainty=Certainty.CHECK, why="odd")]
    plan = BookPlan("11A_WB_TB_ABC_2024.pdf", "1:b", 40, sections=secs)
    got = learned.apply_learned(plan, "11A_WB_TB_ABC_2024", base=tmp_path)
    assert got.origin == "publisher" and got.changes
    assert not (got.left_out or got.undone or got.answers or got.notes)
    assert [s.certainty for s in plan.sections[1:]] == [Certainty.CHECK] * 2


def test_the_answers_are_kept_with_a_book_left_open(make_backend, opened, tmp_path):  # noqa: F811
    """Closed between answering and exporting: the export still records them."""
    def start():
        b = make_backend(analyzer=opened.found.analyse, part_finder=opened.found.parts,
                         inspector=opened.found.inspect, open_books_dir=tmp_path / "open")
        b.setOpenAfterExport(False)
        return b
    b = start()
    b.bring_back_books()
    (e,) = b.add_paths([opened.pdf])
    assert wait_until(lambda: _calm(e), 30)
    _answer_everything(b, e)
    b.shutdown()
    b = start()
    b.bring_back_books()
    assert wait_until(lambda: b._entries and _calm(b._entries[0]))
    e = b._entries[0]
    _export(b)
    assert {k: len(v) for k, v in _last(e, b)["answers"].items()} == {
        "starts": 1, "parts": 1, "pages": 2, "suggestions": 2}


# ------------------------------------------------------------------ 4. chapter files

def _chapter_file(make_backend, tmp_path, name="Loose chapter.pdf"):  # noqa: F811
    pdf = tmp_path / name
    if not pdf.exists():
        make_book(pdf, ["Ledger"], per=6, toc=False)

    def finder_(path, plan, progress=None, cancel=None):
        plan = copy.deepcopy(plan)
        plan.sections[0].subsections = [x for x in plan.sections[0].subsections if x.by_hand] + [
            SubSection(5, 0.0, SubKind.EXERCISES, "Exercises", Certainty.CHECK, "read faintly", "Exercises")]
        return plan

    def go():
        b = make_backend(part_finder=finder_)
        b.setOpenAfterExport(False)
        b.setIfSplit(2)
        said = []
        b.message.connect(said.append)
        b.addChapterFiles([str(pdf)])
        e = b._entries[-1]
        assert wait_until(lambda: e.has_plan and e.parts_done and not e.turns_checking), e.error
        assert e.whole_file
        return b, e, said
    return go


def _work_on(b, e):
    b.partsVm.place(3, 0.0)
    b.partsVm.rename("My own MCQs")
    b.partsVm.close()
    b.selectBook(b._entries.index(e))
    b.selectSection(0)
    b.renameSection("Ledger and Cash Book", "7")
    k = next(k for k, x in enumerate(e.plan.sections[0].subsections) if x.start_page == 5)
    b.partLooksRight(0, k)
    b.selectPage(6)
    b.leaveOutPage()
    b.selectPage(4)
    b.turnPage(180)
    assert wait_until(lambda: not e.turns_checking)
    _export(b)


def _lines(e):
    return [(x.start_page, partname(x)) for x in e.plan.sections[0].subsections if x.by_hand]


def partname(x):
    return x.short or x.title


def test_his_work_on_a_chapter_file_comes_back(make_backend, tmp_path):  # noqa: F811
    go = _chapter_file(make_backend, tmp_path)
    b, e, _ = go()
    _work_on(b, e)
    lines, out = _lines(e), tmp_path / "Loose chapter"
    assert (3, "My own MCQs") in lines
    names, pages = sorted(p.name for p in out.glob("*.pdf")), _pages_in(out)
    assert _last(e, b)["chapter_file"] is True and pages == [1, 2, 3, 4, 5]

    b, e, said = go()
    s = e.plan.sections[0]
    assert _lines(e) == lines and (s.title, s.number) == ("Ledger and Cash Book", "7")
    assert (s.start_page, s.end_page, len(e.plan.sections)) == (1, 6, 1)
    assert _state(e, 6, FixKind.DROP_BLANK) == (True, LEFT_OUT_BY_YOU) and b._turn_map() == {"4": 180}
    assert _asked(e) == [] and any("learned" in m and "stays out" in m for m in said), said
    _export(b)
    assert sorted(p.name for p in out.glob("*.pdf")) == names and _pages_in(out) == pages

    b, e, _ = go()
    b.selectBook(b._entries.index(e))
    b.undoLearned()
    assert wait_until(lambda: e.parts_done and not e.parts_running and not e.turns_checking)
    s = e.plan.sections[0]
    assert _lines(e) == [] and s.title == "Loose chapter" and s.keep_whole is False and not b._turn_map()
    assert _fix(e, 6, FixKind.DROP_BLANK) is None and _asked(e) == ["part 5: read faintly"]
    b.undoEdit()
    assert _lines(e) == lines and _state(e, 6, FixKind.DROP_BLANK) == (True, LEFT_OUT_BY_YOU)


def test_chapter_files_are_no_books_for_the_report_and_the_rules(make_backend, tmp_path, capsys):  # noqa: F811
    from tools import corrections_report
    go = _chapter_file(make_backend, tmp_path, "11A_WB_TB_ABC_2025.pdf")
    b, e, _ = go()
    _work_on(b, e)
    base, fp = b._corrections_dir, e.plan.fingerprint
    raw = corrections.load(fp, base)
    assert raw["sessions"][-1]["chapter_file"] is True and raw["engine_starts"] == {}
    assert corrections.all_records(base) == [] and corrections.summary([raw])["books"] == 0
    assert learned._last_session(raw) is None and learned._last_session(raw, chapter_file=True)
    assert corrections_report.main(["--dir", str(corrections.folder(base))]) == 0
    out = capsys.readouterr().out
    assert out.startswith("0 books exported") and "ABC" not in out

    # a chapter file whose record looks like shifted starts makes no rule for the publisher's books
    S = corrections.Start
    a, z = [S(1), S(10), S(20), S(30)], [S(1), S(9), S(19), S(29)]
    corrections.record("1:c", "11A_WB_TB_ABC_2024", 40, a, z, base=base, chapter_file=True)
    rec = corrections.load("1:c", base)
    rec["engine_starts"] = {rec["sessions"][-1]["app_version"]: [{"page": s.page, "kind": "chapter"} for s in a]}
    assert learned.shift_rules([rec], ("ABC", "TB")) == []
    del rec["sessions"][-1]["chapter_file"]
    assert learned.shift_rules([rec], ("ABC", "TB"))               # (the same record of a book does)


def test_a_file_known_as_a_book_and_as_a_chapter_file_keeps_both(tmp_path):
    S = corrections.Start
    line = [{"page": 5, "y": 0.0, "kind": "objective", "title": "MCQs", "short": "MCQs"}]
    corrections.record("1:a", "Notes", 20, [S(1), S(10)], [S(1), S(11)], base=tmp_path)
    for _ in range(corrections.KEEP_SESSIONS + 5):
        corrections.record("1:a", "Notes", 20, [S(1, title="Notes")], [S(1, title="Notes")], base=tmp_path,
                           chapter_file=True, hand_parts=line)

    def plan(*starts):
        ends = [*(p - 1 for p in starts[1:]), 20]
        return BookPlan("Notes.pdf", "1:a", 20, sections=[Section(p, q, title="Notes") for p, q in zip(starts, ends)])
    book, chapter = plan(1, 10), plan(1)
    got = learned.apply_learned(book, "Notes", base=tmp_path)
    assert [s.start_page for s in book.sections] == [1, 11] and got.origin == "book"
    assert not any(s.subsections for s in book.sections)
    learned.apply_learned(chapter, "Notes", base=tmp_path, chapter_file=True)
    assert [s.start_page for s in chapter.sections] == [1]
    assert [(x.start_page, x.by_hand) for x in chapter.sections[0].subsections] == [(5, True)]
    (rec,) = corrections.all_records(tmp_path)
    assert len(rec["sessions"]) == 1 and [s["page"] for s in next(iter(rec["engine_starts"].values()))] == [1, 10]

@pytest.mark.parametrize("how", ["does not fit", "breaks"])
def test_left_out_pages_stay_out_when_his_chapters_cannot_be_put_back(opened, tmp_path, monkeypatch, how):
    b, e = _leave_out_and_undo(opened)
    out = [f.page for f in e.plan.fixes if f.reason == LEFT_OUT_BY_YOU and f.applied]
    assert out == [2]
    if how == "breaks":
        def broken(*a, **k):
            raise RuntimeError("made up")
        monkeypatch.setattr(learned, "apply_same_book", broken)
    else:
        monkeypatch.setattr(BookPlan, "check", lambda self: ["made up"])
    b2, e2, said = opened()
    assert [f.page for f in e2.plan.fixes if f.reason == LEFT_OUT_BY_YOU and f.applied] == out
    assert any("do not fit" in m and "left out" in m for m in said), said


def test_split_pluss_own_turn_is_not_counted_as_his_after_reopening(opened):
    b, e, _ = opened()
    assert any(f.page == 6 and f.kind == FixKind.ROTATE and f.applied for f in e.plan.fixes)     # the checks turned it
    _export_anyway(b)
    assert _last(e, b)["turned_by_you"] == []
    b2, e2, _ = opened()
    _export_anyway(b2)
    assert _last(e2, b2)["turned_by_you"] == [] and _last(e2, b2)["turns"] == {"6": 90}
