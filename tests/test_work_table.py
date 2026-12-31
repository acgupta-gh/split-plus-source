"""The whole book as a table (app.workTable, 28 Dec 2026): what a typed cell writes, what is refused, which row stays
marked, and the way back. A real Backend and a small made-up book (nine chapters of four pages, parts, doubts, questions
about pages, titles that are not chapters yet), off-screen; finder, part search and page checks are stand-ins."""
import copy
import os
import random
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402

from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.library import Library  # noqa: E402
from splitplus.models import BookMode, BookPlan, Certainty, FixKind, Section, SectionKind, SubKind, SubSection  # noqa: E402
from splitplus.quality.book import QualityReport  # noqa: E402
from splitplus.ui import chapterticks  # noqa: E402
from splitplus.ui.backend_common import CHAPTER_FILE_STAYS  # noqa: E402
from splitplus.ui.worktable import GONE, WorkTable  # noqa: E402
from tests.test_redo import _settled  # noqa: E402
from tests.test_still_works_files import book_state, gap, make_pdf  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp, wait_until  # noqa: E402,F401
from tests.test_work_same_as_before import PAGES, the_checks, the_plan  # noqa: E402

CHECK, SURE = Certainty.CHECK, Certainty.SURE
EXPORTING = "This book is being exported; it can be changed when that ends."
MARK = {"key", "kind", "number", "name", "start", "end", "canNumber", "canName", "canStart", "canEnd", "startWhy", "endWhy",
        "numberWhy", "draft", "sign", "strip", "no", "names", "main"}
PAGE = {"page", "y", "turn", "line", "lineText", "lineMoves", "caption", "note", "hint", "leftOut", "marks", "near"}


class Desk:
    """The app with the book open and the table shown; short words for looking and for typing."""

    def __init__(self, b, e):
        self.b, self.e, self.said = b, e, []
        self.t = WorkTable(b)
        b.message.connect(self.said.append)
        self.scrolled, self.boxes, self.left, self.made, self.typed = [], [], [], [], []
        self.t.scrollTo.connect(self.scrolled.append)
        self.t.editBox.connect(self.boxes.append)
        self.t.typeInto.connect(lambda box, text: self.typed.append((box, text)))
        self.t.leaving.connect(lambda *a: self.left.append(a))
        self.t.newOne.connect(self.made.append)
        self.t.shown = True

    def rows(self):
        return self.t.rows.rows

    def row(self, name):
        return next(r for r in self.rows() if r["name"].startswith(name))

    def names(self):
        return [r["name"] for r in self.rows()]

    def marked(self):
        return [r["name"] for r in self.rows() if r["marked"]]

    def go(self, name, inside=""):
        """Mark a row by its name; inside = the chapter to open first."""
        if inside:
            self.t.setMark(self.row(inside)["key"])
            if not self.row(inside)["isOpen"]:
                self.t.toggleOpen("")
            rows = self.rows()
            i = next(i for i, r in enumerate(rows) if r["name"] == inside)
            self.t.setMark(next(r for r in rows[i + 1:] if r["name"] == name)["key"])
        else:
            self.t.setMark(self.row(name)["key"])
        assert self.marked() == [name], self.marked()
        return self.t.mark["key"]

    def type(self, box, text):
        return self.t.keep(self.t.mark["key"], box, text)

    def steps(self):
        return len(self.b._undo.get(self.e.uid, []))

    def state(self):
        return book_state(self.b, self.e), sorted(self.e.chapters_seen), sorted(self.e.parts_seen)

    def book(self):
        return book_state(self.b, self.e)

    def sec(self, title):
        return next(s for s in self.e.plan.sections if s.title == title)


@pytest.fixture
def desk(make_backend, tmp_path):  # noqa: F811
    tables = []

    def start(plan=the_plan, checks=the_checks, gate=None, pages=PAGES):
        pdf = make_pdf(tmp_path / "Book.pdf", "Book", pages)
        guesses = []

        def chapters(path, *a, **k):
            made = plan(path)
            guesses[:] = [x for s in made.sections for x in s.subsections]
            return made

        def parts(path, p, *a, **k):                      # the same guesses again, wherever their chapter is now
            if gate is not None:
                gate.wait(30)
            p = copy.deepcopy(p)
            for s in p.sections:
                s.subsections = [x for x in s.subsections if x.by_hand] + [
                    copy.copy(x) for x in guesses if (s.start_page, s.start_y) <= (x.start_page, x.start_y) < (s.end_page, s.end_y)]
            return p
        b = make_backend(analyzer=chapters, part_finder=parts, inspector=checks, library=Library.open(tmp_path / "library.json"))
        b._corrections_dir = tmp_path / "corrections"
        b.setOpenAfterExport(False)
        b.setSubsectionFiles(True)
        (e,) = b.add_paths([pdf])
        assert wait_until(lambda: e.has_plan and e.quality_done and (gate is not None or e.parts_done), 30), (e.state, e.error)
        if gate is None:
            _settled(b, e)
        d = Desk(b, e)
        tables.append(d.t)
        return d
    yield start
    for t in tables:
        t.shutdown()


def no_checks(path, progress=None, cancel=None):
    return QualityReport(str(path), 40)


# ---------------------------------------------------------------- what is shown

def test_the_rows_are_the_book(desk):
    d = desk()
    rows = d.rows()
    top = [(r["kind"], r["number"], r["name"], r["starts"], r["ends"], r["pages"], r["parts"]) for r in rows if not r["level"]]
    assert top[:4] == [("front", "", "Front pages", "1", "2", "2", ""), ("chapter", "1", "Sets", "3", "6", "4", "3"),
                       ("chapter", "2", "Relations", "7", "10", "4", "3"), ("chapter", "3", "Functions", "11", "14", "4", "")]
    assert top[-1][:2] == ("missing", "") and top[-1][2] == "Series"
    # a closed chapter shows what is asked in it, and nothing else
    at = d.names().index("Relations")
    assert [(r["name"], r["level"], r["st"]) for r in rows[at + 1:at + 3]] == [("MCQs", 1, "check"), ("Answers", 1, "check")]
    assert d.row("Relations")["tail"] == "2 parts" and d.row("Sets")["tail"] == ""
    assert d.row("Page 12")["state"] == "Check this" and d.row("Page 12")["name"].endswith("turn it?")
    assert d.row("Front")["out"] and d.row("Front")["state"] == "Not saved"
    assert len({r["key"] for r in rows}) == len(rows) == d.t.count
    assert sum(r["marked"] for r in rows) == 1 and rows[d.t.at]["marked"]
    # (its last one is an appendix: it stands after the chapters since 30 Dec 2026, and is not counted as one)
    assert d.t.head == {"title": "Chapters 9", "said": "0 of 10 starts looked at", "canOpenAll": True, "allOpen": False,
                        "papers": False, "empty": ""}
    assert rows[-2]["name"] != "" and [r["name"] for r in rows if r["kind"] == "head"] == ["After the chapters"]
    for r in (r for r in rows if r["kind"] != "head"):    # every row can be marked, and says everything QML asks for
        d.t.setMark(r["key"])
        assert d.t.mark["key"] == r["key"] and set(d.t.mark) == MARK and set(d.t.page) == PAGE and len(d.t.page["near"]) == 3
    assert d.steps() == 0 and not d.e.chapters_seen and not d.e.parts_seen, "looking at rows ticks nothing"


def test_the_marked_row_says_what_its_boxes_and_buttons_are(desk):
    d = desk()
    d.go("Functions")
    m, p = d.t.mark, d.t.page
    assert (m["number"], m["name"], m["start"], m["end"]) == ("3", "Functions", "11", "14")
    assert m["canNumber"] and m["canName"] and m["canStart"] and m["canEnd"]
    assert m["main"] == {"text": "Yes, it starts here", "keys": "Enter", "id": "yes"} and m["no"] == "No, join it to the one before"
    assert (p["page"], p["lineText"], p["line"], p["lineMoves"], p["note"]) == (11, "Chapter 3 begins", True, True, "begins at the top")      # (its line moves since 31 Dec 2026)
    assert [(x["page"], x["label"], x["canPress"]) for x in p["near"]] == [(10, "Before", True), (12, "Next", True), (13, "Then", True)]
    d.go("Front pages")
    m = d.t.mark
    assert not m["canName"] and not m["canStart"] and not m["canNumber"] and m["canEnd"]
    assert d.t.page["note"] == "front page 1 of 2" and "show the pages one by one" in d.t.page["hint"]
    d.go("Part 1", "Sets")
    m = d.t.mark
    assert not m["canStart"] and "first part" in m["startWhy"] and m["canEnd"]
    d.go("Exercises", "Sets")
    m, p = d.t.mark, d.t.page
    assert not m["canEnd"] and "last part" in m["endWhy"] and m["canStart"]
    assert p["lineMoves"] and p["lineText"] == "“Exercises” begins" and p["note"] == "begins part-way down"
    assert [x["on"] for x in m["names"]].count(True) == 1 and len(m["names"]) == 9
    d.go("Page 12 · turn it?")
    m, p = d.t.mark, d.t.page
    assert m["main"]["text"] == "Yes, turn it" and m["no"] == "No, leave it" and p["turn"] == 90 and p["note"] == "after turning"
    assert not (m["canNumber"] or m["canName"] or m["canStart"] or m["canEnd"])
    d.go("Averages")
    assert d.t.mark["main"]["text"] == "Yes, add it" and d.t.mark["no"] == "No, nothing starts here"
    d.go("Series")
    assert d.t.mark["no"] == "OK" and d.t.page["page"] == 0


def test_nothing_is_done_while_it_is_not_shown(desk, monkeypatch):
    d = desk()
    d.t.shown = False
    from splitplus.ui import worktablerows
    built = []
    real = worktablerows.table_rows
    monkeypatch.setattr(worktablerows, "table_rows", lambda t: built.append(1) or real(t))
    d.b.selectSection(1)
    d.b.renameSection("New sets", "1")
    assert d.t.keep("anything", "name", "x") and d.t.menu("") == [] and d.steps() == 1 and not built
    d.t.yes(), d.t.no(), d.t.undo(), d.t.step(1), d.t.leaveOut()
    assert d.steps() == 1 and not built
    d.t.shown = True
    assert "New sets" in d.names() and built


def test_told_only_when_something_differs(desk):
    d, told = desk(), []
    d.t.told.connect(lambda: told.append(1))
    d.b.stateChanged.emit(), d.b.settingsChanged.emit()
    assert not told
    d.t.step(1)
    assert told and len(d.scrolled) == 1
    d.t.setMark(d.t.mark["key"])
    assert len(d.scrolled) == 1, "the same row again: no scrolling"


# ---------------------------------------------------------------- the cells

CELLS = {  # what is typed -> (row, its chapter, box, text, what must be so afterwards)
    "number": ("Vectors", "", "number", "12", lambda d: d.sec("Vectors").number == "12"),
    "number emptied": ("Vectors", "", "number", "", lambda d: d.sec("Vectors").number == ""),
    "name": ("Vectors", "", "name", "  Vector   Algebra ", lambda d: d.sec("Vector Algebra").start_page == 23),
    "start later": ("Vectors", "", "start", "24", lambda d: (d.sec("Vectors").start_page, d.sec("Statistics").start_page,
                                                            d.sec("Geometry").end_page) == (24, 27, 23)),
    "start earlier": ("Vectors", "", "start", " p. 21 ", lambda d: d.sec("Vectors").start_page == 21 and d.sec("Geometry").end_page == 20),
    "end": ("Vectors", "", "end", "27", lambda d: d.sec("Vectors").end_page == 27 and d.sec("Statistics").start_page == 28),
    "end of the front": ("Front pages", "", "end", "page 3", lambda d: d.sec("Sets").start_page == 4),
    "part name": ("MCQs", "Vectors", "name", "Quiz", lambda d: d.sec("Vectors").subsections[0].short == "Quiz"),
    "first part name": ("Part 1", "Vectors", "name", "Theory", lambda d: d.sec("Vectors").subsections[0].start_page == 23),
    "part start": ("Answers", "Vectors", "start", "26", None),
    "part start later": ("Exercises", "Vectors", "start", "26", lambda d: (26, 0.0) in [
        (x.start_page, x.start_y) for x in d.sec("Vectors").subsections]),
    "part end": ("MCQs", "Vectors", "end", "25", lambda d: (26, 0.0) in [
        (x.start_page, x.start_y) for x in d.sec("Vectors").subsections]),
}


@pytest.mark.parametrize("cell", [c for c in CELLS if c != "part start"])
def test_a_typed_cell_is_one_step_and_goes_back_and_forward(desk, cell):
    d = desk()
    row, inside, box, text, so = CELLS[cell]
    d.go(row, inside)
    was, before = d.book(), d.t.mark["name"]
    assert d.type(box, text) == ""
    assert d.steps() == 1 and so(d), cell
    now, after = d.book(), d.t.mark
    assert len(d.marked()) == 1
    for _ in range(2):
        d.t.undo()
        assert d.book() == was, cell
        assert d.steps() == 0 and d.t.mark["name"] == before, "the row that changed is marked"
        d.t.setMark(d.rows()[0]["key"])                   # wherever he stands meanwhile
        d.t.redo()
        assert d.book() == now, cell
        assert d.steps() == 1 and d.t.mark == after


def test_a_typed_start_answers_the_doubt_in_the_same_step(desk):
    d = desk()
    d.go("Functions")
    assert d.type("start", "12") == ""
    s = d.sec("Functions")
    assert (s.start_page, s.certainty, s.why) == (12, SURE, "") and chapterticks.looked(d.e, s) and d.steps() == 1
    assert "Only a heading" in s.answered, "which doubt he answered goes into the export record"
    d.t.undo()
    s = d.sec("Functions")
    assert (s.start_page, s.certainty) == (11, CHECK) and s.why


def test_a_guess_that_is_typed_over_keeps_its_row(desk):
    d = desk()
    d.go("Answers", "Relations")
    assert d.type("start", "10") == ""
    assert d.marked() == ["Answers"] and d.t.mark["start"] == "10" and d.row("Relations")["parts"] == "3"


REFUSED = {
    "no number": ("Vectors", "", "start", "abc", "Type a page number."),
    "nought": ("Vectors", "", "start", "0", "Type a page number."),
    "empty start": ("Vectors", "", "start", "", "Type a page number."),
    "past the book": ("Vectors", "", "end", "41", "The book has 40 pages."),
    "after its end": ("Vectors", "", "start", "30", "ends on page 26"),
    "before the one before": ("Vectors", "", "start", "19", "Page 19 is where “Geometry” starts"),
    "end before its start": ("Vectors", "", "end", "20", "starts on page 23"),
    "end over the next": ("Vectors", "", "end", "30", "Page 30 is where “Statistics” ends"),
    "last end": ("Tables", "", "end", "39", ""),
    "number of letters": ("Vectors", "", "number", "4a", "number from 1 to 999"),
    "long number": ("Vectors", "", "number", "1000", "number from 1 to 999"),
    "no name": ("Vectors", "", "name", "  ", "Type a name"),
    "number of a back page": ("Tables", "", "number", "4", "Only a chapter has a number."),
    "first part's start": ("Part 1", "Vectors", "start", "24", "first part begins where the chapter does"),
    "last part's end": ("Answers", "Vectors", "end", "25", "last part ends where the chapter does"),
    "part before the one before": ("Exercises", "Vectors", "start", "24", "Page 24 is where"),
    "part out of its chapter": ("Exercises", "Vectors", "start", "30", "so it cannot start on page 30"),
    "part end too far": ("Part 1", "Vectors", "end", "26", "Page 26 is where"),
    "page row": ("Page 32 · all right?", "", "start", "30", "This row has no first or last page to type."),
}


@pytest.mark.parametrize("case", REFUSED)
def test_a_refused_cell_changes_nothing_and_keeps_what_was_typed(desk, case):
    d = desk()
    row, inside, box, text, words = REFUSED[case]
    key = d.go(row, inside)
    was, mark, rows, heard = d.state(), d.t.mark, copy.deepcopy(d.rows()), []
    d.t.refusedChanged.connect(lambda: heard.append(d.t.refused["why"]))
    why = d.type(box, text)
    assert why and words in why, why
    assert d.state() == was and d.steps() == 0 and d.rows() == rows, "no step, no tick, the same plan and the same rows"
    assert d.t.refused == {"key": key, "box": box, "text": text, "why": why} and heard == [why]
    assert d.t.mark == {**mark, "strip": why, "no": ""}, "nothing else of the row differs"
    d.t.drop(key, box)
    assert d.t.refused["why"] == "" and d.t.mark == mark and heard == [why, ""]


def test_a_refused_part_stays_unticked_at_the_next_change_too(desk):
    """Bringing a part to the front ticks it, and its panel ticks it again whenever the book changes."""
    d = desk()
    d.go("Exercises", "Vectors")
    assert d.type("start", "30")
    d.go("Vectors")
    assert d.type("name", "Vectors 2") == "" and d.e.parts_seen == []


def test_one_refused_text_at_a_time_and_when_it_goes(desk):
    d = desk()
    a = d.go("Vectors")
    d.type("start", "abc")
    d.t.step(1)
    assert d.t.refused["key"] == a and d.t.mark["strip"] == "", "it waits on its own row"
    b = d.go("Algebra")
    d.type("end", "99")
    assert (d.t.refused["key"], d.t.refused["box"]) == (b, "end"), "another one takes its place"
    assert d.t.keep(b, "name", "Algebra 2") == "" and d.t.refused["box"] == "end", "another box of the row: it stays"
    d.t.undo()
    assert d.t.refused["why"] == "", "after Undo it is gone"
    d.type("end", "99")
    assert d.type("end", "18") == "" and d.t.refused["why"] == "", "as it is now: nothing to write, nothing refused"
    d.type("end", "99")
    assert d.type("end", "19") == "" and d.t.refused["why"] == ""
    d.type("end", "99")
    assert d.t.escape() is True and d.t.refused["why"] == "" and d.t.escape() is False


def test_text_as_it_is_writes_nothing(desk):
    d = desk()
    was = d.state()
    for r in list(d.rows()):
        d.t.setMark(r["key"])
        m = d.t.mark
        for box in ("number", "name", "start", "end"):
            if m["can" + box.capitalize()]:
                assert d.t.keep(m["key"], box, m[box]) == "", (r["name"], box)
    assert d.state() == was and d.steps() == 0 and not d.said


def test_what_is_typed_for_a_row_he_has_left_goes_there(desk):
    d = desk()
    key = d.go("Vectors")
    d.go("Sets")
    assert d.t.keep(key, "start", "24") == "" and d.marked() == ["Sets"] and d.sec("Vectors").start_page == 24
    assert d.t.keep(key, "name", "Vectors 2") == "", "its key is another one now: the old one still finds it"
    assert d.sec("Vectors 2").start_page == 24
    d.go("Algebra")
    d.t.no()                                              # joined to the one before
    assert d.t.keep("no such row", "name", "x") == GONE


def test_a_row_that_is_gone_takes_no_text(desk):
    d = desk()
    d.go("Exercises", "Vectors")
    key = d.t.mark["key"]
    d.t.no()
    was, n = d.state(), d.steps()
    assert d.t.keep(key, "name", "Wrong") == GONE and d.state() == was and d.steps() == n


# ---------------------------------------------------------------- moves shown and kept

def test_arrows_show_a_move_and_enter_writes_it(desk):
    d = desk()
    d.go("Functions")
    was = d.state()
    d.t.draftStep(1), d.t.draftStep(1), d.t.draftStep(-1)
    m = d.t.mark
    assert d.state() == was and d.steps() == 0 and m["draft"] and m["start"] == "12" and d.t.page["page"] == 12
    assert m["strip"] == "Moved from page 11. Enter keeps it, Esc puts it back." and m["no"] == ""
    assert d.row("Functions")["isDraft"] and d.row("Functions")["starts"] == "12"
    assert d.t.escape() is True and d.t.mark["start"] == "11" and not d.t.mark["draft"]
    d.t.draftPage(12)
    d.t.yes()
    s = d.sec("Functions")
    assert (s.start_page, s.certainty) == (12, SURE) and chapterticks.looked(d.e, s) and d.steps() == 1
    assert d.marked() == ["Page 12 · turn it?"], "on to what is asked next"
    d.t.undo()
    assert d.marked() == ["Functions"] and d.state()[0] == was[0]


def test_a_move_that_cannot_be_is_said_at_once(desk):
    d = desk()
    d.go("Functions")
    d.t.draftPage(7)
    assert d.said and "Page 7 is where “Relations” starts" in d.said[-1] and not d.t.mark["draft"]
    d.t.draftPage(15)
    assert "ends on page 14" in d.said[-1] and not d.t.mark["draft"]
    d.go("Part 1", "Vectors")
    d.t.draftStep(1)
    assert "first part begins" in d.said[-1] and not d.t.mark["draft"] and d.steps() == 0


def test_leaving_a_row_with_a_move_drops_it_and_says_so(desk):
    d = desk()
    d.go("Functions")
    d.t.draftStep(1)
    d.t.step(1)
    assert d.said == ["The start of “Functions” was not moved. Press Enter to keep a move."] and d.steps() == 0
    d.go("Functions")
    d.t.draftStep(1)
    d.go("Vectors")
    assert not d.t.mark["draft"] and d.t.page["page"] == 23, "it never lands on the next row"
    d.t.yes()
    assert d.steps() == 0 and len(d.said) == 2
    d.said.pop()
    d.go("Functions")
    d.t.draftStep(1)
    d.t.shown = False
    assert len(d.said) == 2 and "was not moved" in d.said[-1]
    d.t.shown = True
    d.type("start", "abc")
    d.t.shown = False
    assert "abc" in d.said[-1] and "Type a page number." in d.said[-1] and d.t.refused["why"] == ""


def test_a_tab_through_the_start_box_does_not_keep_the_move(desk):
    d = desk()
    d.go("Functions")
    d.t.draftStep(1)
    assert d.type("start", "12") == "" and d.steps() == 0 and d.t.mark["draft"]
    assert d.type("start", "13") == "" and d.steps() == 1 and not d.t.mark["draft"], "another page typed: that one is written"


def test_a_part_goes_to_a_white_gap(desk):
    d = desk()
    d.go("Answers", "Vectors")
    d.t.draftPlace(gap(3) + 0.01)
    p = d.t.page
    assert d.t.mark["draft"] and p["page"] == 26 and abs(p["y"] - gap(3)) < 0.03
    y = p["y"]
    d.t.lineStep(1)
    assert d.t.page["y"] > y
    d.t.lineStep(-1)
    assert abs(d.t.page["y"] - y) < 1e-6
    d.t.yes()
    x = next(x for x in d.sec("Vectors").subsections if x.short == "Answers")
    assert d.steps() == 1 and x.by_hand and (x.start_page, round(x.start_y, 4)) == (26, round(y, 4))
    assert len(d.e.parts_seen) == 1, "kept = looked at"
    d.t.undo()
    assert d.marked() == ["Answers"] and d.t.page["y"] == pytest.approx(gap(7))


def test_a_page_whose_top_is_taken_is_shown_at_its_first_free_gap(desk):
    d = desk()
    d.go("Exercises", "Vectors")                          # page 25; the chapter begins at the top of 23, MCQs part-way down 24
    d.t.draftPage(23)
    p = d.t.page
    assert d.t.mark["draft"] and p["page"] == 23 and p["y"] == pytest.approx(gap(1), abs=0.03) and not d.said
    d.t.draftPlace(gap(6))
    assert d.t.page["page"] == 23 and d.t.page["y"] == pytest.approx(gap(6), abs=0.03)
    d.t.yes()
    assert d.steps() == 1 and d.sec("Vectors").subsections[0].start_page == 23
    d.t.undo()
    d.go("Exercises", "Vectors")
    assert "Page 23 is where" in d.type("start", "23"), "a page typed means its top"
    d.said.clear()
    d.t.draftPage(28)
    assert "its parts begin on those" in d.said[-1] and not d.t.mark["draft"]


def test_a_line_step_leaves_the_page_at_its_ends(desk):
    d = desk()
    d.go("Exercises", "Vectors")                          # page 25, its top
    d.t.lineStep(-1)
    assert d.t.page["page"] == 24 and d.t.page["y"] > 0.5
    d.go("Answers", "Vectors")
    for _ in range(15):
        d.t.lineStep(1)
    assert d.said[-1] == "Nothing of this chapter is below that line." and d.t.page["page"] == 26
    d.go("Vectors")
    d.t.escape()
    d.t.draftPlace(0.5)                                   # (until 31 Dec 2026 a chapter began at the top of a page only)
    assert d.t.mark["draft"] and 0.4 < d.t.page["y"] < 0.6
    d.t.escape()
    d.t.lineStep(1)
    assert d.t.mark["draft"] and 0 < d.t.page["y"] < 0.4
    d.t.escape()


# ---------------------------------------------------------------- yes and no

def test_enter_goes_through_the_whole_book(desk):
    d, seen = desk(), []
    d.t.setMark(d.rows()[0]["key"])
    for _ in range(60):
        if d.t.mark["main"]["id"] == "back":
            break
        name, was = d.marked()[0], d.steps()
        if d.t.mark["main"]["text"] == "Go to the next one" and d.t.mark["no"]:
            d.t.no()
        else:
            d.t.yes()
        seen.append(name)
        assert d.steps() - was in (0, 1)
    assert d.t.mark["main"] == {"text": "Back to checking", "keys": "Enter", "id": "back"}
    assert not d.b.needs.rows and d.t.head["said"] == "12 of 12 starts looked at", d.t.head
    n = d.steps()
    d.t.yes()
    assert d.steps() == n, "nothing is written, and nothing exported, by Enter at the end"
    assert len(seen) == len(set(seen)), seen
    while d.steps():
        d.t.undo()
    assert len(d.b.needs.rows) == 12, "every answer comes back"


def test_yes_and_no_for_each_kind(desk):
    d = desk()
    d.go("Functions")
    d.t.no()
    assert d.steps() == 1 and "Functions" not in d.names() and d.sec("Relations").end_page == 14
    assert d.marked() == ["Page 12 · turn it?"], "after it in the book, not the first one"
    d.t.undo()
    assert d.marked() == ["Functions"]
    d.go("MCQs", "Relations")
    d.t.yes()
    assert d.sec("Relations").subsections[0].certainty == SURE and d.marked() == ["Answers"] and d.steps() == 1
    d.t.no()
    assert len(d.sec("Relations").subsections) == 1 and d.steps() == 2
    d.t.undo(), d.t.undo()
    d.go("Averages")
    d.t.yes()
    assert d.sec("Averages").start_page == 29 and d.steps() == 1
    d.t.undo()
    d.go("Averages")
    d.t.no()
    assert "Averages" not in d.names() and d.steps() == 1
    d.t.undo()
    d.go("Series")
    d.t.yes()
    assert d.steps() == 0 and d.marked() != ["Series"], "nothing to say yes to: the next one"
    d.go("Series")
    d.t.no()
    assert "Series" not in d.names() and d.steps() == 1


def test_no_without_a_question_stays_where_it_went(desk):
    d = desk()
    d.go("Vectors")
    d.t.no()
    assert d.marked() == ["Geometry"] and d.sec("Geometry").end_page == 26 and d.steps() == 1
    d.t.undo()
    assert d.marked() == ["Vectors"]
    d.go("Answers", "Vectors")
    d.t.no()
    assert d.marked() == ["Exercises"] and d.steps() == 1 and len(d.sec("Vectors").subsections) == 2
    d.t.undo()
    d.go("Part 1", "Vectors")
    d.t.no()
    assert d.steps() == 0 and "nothing before it" in d.said[-1]
    d.go("Front pages")
    d.t.no()
    assert d.steps() == 0


def test_his_own_line_is_joined_as_its_panel_does_it(desk):
    d = desk()
    d.go("Answers", "Vectors")
    d.type("name", "Keys")
    d.t.no()
    assert d.steps() == 2 and [x.short for x in d.sec("Vectors").subsections] == ["MCQs", "Exercises"]
    assert d.marked() == ["Exercises"]


def test_enter_on_a_sure_start_only_ticks(desk):
    d = desk()
    d.go("Vectors")
    d.t.yes()
    assert d.steps() == 0 and chapterticks.looked(d.e, d.sec("Vectors"))
    d.go("Vectors")
    d.t.notLooked()
    assert not chapterticks.looked(d.e, d.sec("Vectors")) and d.marked() == ["Vectors"]
    d.go("MCQs", "Vectors")
    d.t.yes()
    assert len(d.e.parts_seen) == 1 and d.steps() == 0


def test_turning_and_leaving_out(desk):
    d = desk()
    d.go("Page 21 · turn it?")
    d.t.yes()
    assert d.steps() == 0 and any(r["name"].startswith("Page 21") for r in d.rows()), "which way is not known: yes says nothing"
    d.go("Page 21 · turn it?")
    d.t.turn(-90)
    assert d.steps() == 1 and d.b.pageTurns["21"] == 270 and not any(r["name"].startswith("Page 21") for r in d.rows())
    d.t.undo()
    assert d.marked() == ["Page 21 · turn it?"]
    d.go("Page 12 · turn it?")
    d.t.turn(90)                                          # shown turned by 90 already: from what he sees
    assert d.b.pageTurns["12"] == 180
    d.t.undo()
    d.go("Page 12 · turn it?")
    d.t.turn(270)
    assert "12" not in d.b.pageTurns and d.steps() == 1 and not any(r["name"].startswith("Page 12") for r in d.rows())
    d.t.undo()
    d.go("Page 32 · all right?")
    d.t.leaveOut()
    assert any(f.page == 32 and f.kind == FixKind.DROP_BLANK and f.applied for f in d.e.plan.fixes) and d.steps() == 1
    d.t.undo()
    d.go("Vectors")
    d.t.leaveOut()
    assert d.row("Vectors")["out"] and d.t.mark["main"]["text"] == "Go to the next one" and d.steps() == 1
    assert d.t.head["said"].endswith("of 9 starts looked at")
    d.t.toggleOpen("")
    assert d.row("MCQs")["name"] and all(r["out"] for r in d.rows()[d.t.at + 1:d.t.at + 5])
    d.t.leaveOut()
    assert not d.row("Vectors")["out"] and d.steps() == 2


def test_a_left_out_chapter_asks_nothing_and_its_cells_still_work(desk):
    d = desk()
    d.go("Relations")
    d.t.leaveOut()
    at = d.names().index("Relations")
    assert d.names()[at + 1] == "Functions" and d.row("Relations")["tail"] == "", "its parts ask nothing"
    assert d.type("name", "Relations 2") == "" and d.type("start", "8") == "" and d.steps() == 3
    assert not d.sec("Relations 2").included and d.row("Relations 2")["starts"] == "8"


def test_front_pages(desk):
    d = desk()
    d.go("Front pages")
    d.t.leaveOut()
    assert d.b.settings.include_front_matter and not d.row("Front")["out"] and "Front pages are saved too now" in d.said[-1]
    assert d.t.page["line"] is False
    d.t.draftStep(1)                       # (until 30 Dec 2026 this only said where the front pages end)
    assert not d.t.mark["draft"] and d.t.page["page"] == 2 and d.t.page["line"] is False and d.steps() == 0


def test_whole_join_next_and_a_part_left_out(desk):
    d = desk()
    d.go("Vectors")
    d.t.keepWhole()
    assert d.sec("Vectors").whole and d.row("Vectors")["parts"] == "" and d.steps() == 1
    d.t.keepWhole()
    d.t.joinNext()
    assert d.steps() == 3 and "Statistics" not in d.names() and d.marked() == ["Vectors"] and d.sec("Vectors").end_page == 30
    d.t.undo()
    d.go("Exercises", "Vectors")
    d.t.leaveOut()
    assert d.steps() == 3 and d.t.rows.rows[d.t.at]["out"] and d.marked() == ["Exercises"]


# ---------------------------------------------------------------- which row is marked

def test_the_mark_goes_with_its_row(desk):
    d = desk()
    d.go("Statistics")
    d.b.selectSection(2)
    d.b.mergeWithNext()                                   # an edit made elsewhere, above it: every row moves up
    assert d.marked() == ["Statistics"]
    d.b.undoEdit()                                        # copies in place of every chapter
    assert d.marked() == ["Statistics"]
    d.b.redoEdit()
    assert d.marked() == ["Statistics"]
    d.b.undoEdit()
    d.b.selectSection(6)
    d.b.mergeWithNext()                                   # its own row goes: the chapter holding its page
    assert d.marked() == ["Vectors"]


def test_undo_marks_the_row_that_changed(desk):
    d = desk()
    d.go("Vectors")
    d.type("name", "V")
    d.go("Sets")
    d.type("end", "7")
    d.go("Limits")
    d.t.undo()
    assert d.marked() == ["Sets"]
    d.t.undo()
    assert d.marked() == ["Vectors"]
    d.t.redo()
    assert d.marked() == ["V"]
    d.t.redo()
    assert d.marked() == ["Sets"]
    d.t.redo()
    assert d.said[-1] == "Nothing to redo"


def test_undo_drops_a_move_first(desk):
    d = desk()
    d.go("Vectors")
    d.type("name", "V")
    d.t.draftStep(1)
    d.t.undo()
    assert d.steps() == 1 and not d.t.mark["draft"] and d.marked() == ["V"]
    d.t.undo()
    assert d.steps() == 0


def test_a_part_search_landing_while_a_cell_is_typed_in(desk):
    gate = threading.Event()
    d = desk(gate=gate)
    try:
        key = d.go("Statistics")
        d.type("start", "abc")
        d.t.draftStep(1)
        n = d.t.count
    finally:
        gate.set()
    assert wait_until(lambda: d.e.parts_done, 30)
    _settled(d.b, d.e)
    d.t.toggleAllOpen()
    assert d.t.count > n and d.marked() == ["Statistics"] and d.t.mark["key"] == key
    assert d.t.mark["draft"] and d.t.mark["start"] == "28" and d.t.refused["text"] == "abc"
    assert d.t.keep(key, "name", "Statistics 2") == "" and d.sec("Statistics 2") and d.steps() == 1


def test_a_search_that_takes_the_marked_part_away_leaves_its_chapter(desk):
    d = desk()
    d.go("Answers", "Vectors")
    d.sec("Vectors").subsections.pop()
    d.b._refresh_plan()
    assert d.marked() == ["Vectors"]


def test_another_book_and_back(desk, tmp_path):
    d = desk()
    d.go("Vectors")
    d.t.draftStep(1)
    other = make_pdf(tmp_path / "Other.pdf", "Other", PAGES)
    (e2,) = d.b.add_paths([other])
    assert wait_until(lambda: e2.has_plan and e2.parts_done and e2.quality_done, 30), (e2.state, e2.error, e2.has_plan, e2.parts_done, e2.quality_done, d.said)
    _settled(d.b, e2)
    d.said.clear()
    d.b.selectBook(d.b._entries.index(e2))
    assert d.t.e is e2 and any("was not moved" in x for x in d.said), d.said
    d.go("Sets")
    assert d.type("name", "Other sets") == ""
    d.b.selectBook(d.b._entries.index(d.e))
    assert d.marked() == ["Vectors"] and not d.t.mark["draft"] and "Sets" in d.names()


def test_open_at_and_here(desk):
    d = desk()
    for kind, page, y, name in (("chapter", 23, 0.0, "Vectors"), ("part", 26, gap(7), "Answers"), ("page", 12, 0.0, "Page 12 · turn it?"),
                                ("missing", 29, 0.0, "Averages"), ("chapter", 25, 0.0, "Vectors"), ("part", 0, 0.0, "Front pages")):
        d.t.openAt(kind, page, y)
        assert d.marked() == [name], kind
    d.t.openAt("part", 26, gap(7))
    assert d.t.here() == {"kind": "part", "page": 26, "y": pytest.approx(gap(7))}
    d.t.menu("")
    d.t.menuDo("open")
    assert d.left == [("part", 26, pytest.approx(gap(7)))]


def test_going_about(desk):
    d = desk()
    d.t.first()
    assert d.marked() == ["Front pages"]
    d.t.step(-1)
    assert d.marked() == ["Front pages"]
    d.t.walk(1), d.t.walk(1)
    assert d.marked() == ["Relations"]
    d.t.step(1)
    assert d.marked() == ["MCQs"]
    d.t.walk(-1)
    assert d.marked() == ["Relations"], "from inside a chapter: its own row first"
    d.t.nextQuestion()
    assert d.marked() == ["MCQs"]
    d.t.last()
    assert d.marked() == ["Series"]
    d.t.nextQuestion()
    assert d.marked() == ["MCQs"], "round again"


def test_parts_shown_and_hidden(desk):
    d = desk()
    d.go("Vectors")
    n = d.t.count
    d.t.toggleOpen("")
    assert d.t.count == n + 4 and d.row("Vectors")["isOpen"]
    d.go("Exercises", "Vectors")
    d.t.toggleOpen("")
    assert d.marked() == ["Vectors"] and d.t.count == n, "closed from one of its parts: the chapter is marked"
    d.go("Limits")
    d.scrolled.clear()
    d.t.toggleAllOpen()
    assert d.t.head["allOpen"] and d.marked() == ["Limits"] and d.scrolled == [d.t.at], "the marked row stays in sight"
    d.b.selectSection(1)
    d.b.renameSection("Sets 2", "1")
    d.b.undoEdit()
    assert d.t.head["allOpen"], "copies in place of the chapters: they stay open"
    d.t.toggleAllOpen()
    assert not d.t.head["allOpen"] and d.t.count == n
    d.go("Functions")
    d.t.toggleOpen("")
    assert not d.row("Functions")["isOpen"], "no parts: nothing to open"


def test_tab_order(desk):
    d = desk()
    d.go("Sets")
    d.t.toggleOpen("")
    d.t.setMark(d.rows()[0]["key"])
    box, went = "", []
    for _ in range(18):
        to = d.t.nextBox(d.t.mark["key"], box, 1)
        box = to["box"]
        assert to["key"] == d.t.mark["key"] and d.t.mark["can" + box.capitalize()]
        went.append((d.marked()[0], box))
    assert went == [("Front pages", "end"), ("Sets", "number"), ("Sets", "name"), ("Sets", "start"), ("Sets", "end"),
                    ("Part 1", "name"), ("Part 1", "end"), ("MCQs", "name"), ("MCQs", "start"), ("MCQs", "end"),
                    ("Exercises", "name"), ("Exercises", "start"), ("Relations", "number"), ("Relations", "name"),
                    ("Relations", "start"), ("Relations", "end"), ("MCQs", "name"), ("MCQs", "start")]
    back = [went[-1]]
    for _ in range(17):
        box = d.t.nextBox(d.t.mark["key"], box, -1)["box"]
        back.append((d.marked()[0], box))
    assert back == went[::-1]
    assert d.t.nextBox(d.t.mark["key"], "end", -1) == {"key": d.t.mark["key"], "box": ""}, "nothing before it"
    d.t.last()                                            # Series has no box: back to the last row that has one
    assert d.t.nextBox(d.t.mark["key"], "", -1)["box"] == "end" and d.marked() == ["Tables"]
    assert d.t.nextBox(d.t.mark["key"], "end", 1)["box"] == "", "nothing after it"
    assert d.t.page["page"] == 40, "in the Ends box the page is the last one"


def test_up_and_down_in_a_box(desk):
    d = desk()
    d.go("Sets")
    assert d.t.boxInRow(1, "start") == "start" and d.marked() == ["Relations"]
    d.go("Functions")
    assert d.t.boxInRow(1, "start") == "" and d.marked() == ["Page 12 · turn it?"]


def test_digits_and_names(desk):
    d = desk()
    d.go("Vectors")
    d.t.digit("2")
    assert d.typed == [("start", "2")] and d.steps() == 0
    d.go("MCQs", "Vectors")
    d.t.digit("4")
    name = d.b.settings.names()[3]
    assert d.marked() == [name] and d.steps() == 1 and [x["on"] for x in d.t.mark["names"]].index(True) == 3
    d.go("Page 12 · turn it?")
    d.t.digit("3")
    assert d.steps() == 1 and len(d.typed) == 1
    assert d.t.nameHint("asserson reasoning") == "Assertion-Reason" and d.t.nameChoices("mc")
    d.t.edit("name")
    assert not d.boxes and "nothing to name" in d.said[-1]
    d.go("Vectors")
    d.t.edit("name")
    assert d.boxes == ["name"]


# ---------------------------------------------------------------- when it may not be changed

def test_while_the_book_is_exported_every_change_waits(desk):
    d = desk()
    was = d.state()
    d.b._export_uid = d.e.uid
    try:
        for row, inside, box, text in [(c[0], c[1], c[2], c[3]) for k, c in CELLS.items() if k != "part start"]:
            d.go(row, inside)
            assert d.type(box, text) == EXPORTING, (row, box)
            d.t.escape()
            d.t.no() if row != "Part 1" else None
            d.t.leaveOut() if row != "Front pages" else None
            assert d.state() == was and d.steps() == 0, (row, box)
        for row in ("Functions", "Page 12 · turn it?", "Averages", "Answers"):
            d.go(row)
            for do in (d.t.yes, d.t.no, lambda: d.t.turn(90), d.t.leaveOut, d.t.joinNext, d.t.keepWhole):
                d.said.clear()
                do()
                assert d.state() == was and d.steps() == 0, row
            assert d.marked() == [row]
        d.go("Functions")
        d.t.draftStep(1)
        d.t.yes()
        assert d.state() == was and d.t.mark["draft"] and d.said[-1] == EXPORTING, "the move waits too"
    finally:
        d.b._export_uid = 0


def test_a_chapter_file_stays_one_chapter(desk):
    def one(path):
        return BookPlan(str(path), fingerprint(path), 12, sections=[Section(1, 12, title="Sets", number="4", subsections=[
            SubSection(4, 0.0, SubKind.OBJECTIVE, "MCQs", short="MCQs", by_hand=True),
            SubSection(8, 0.0, SubKind.EXERCISES, "Exercises", short="Exercises", by_hand=True)])])
    d = desk(one, no_checks, pages=12)
    d.e.whole_file = True
    d.b._refresh_plan()
    d.go("Sets")
    assert d.type("start", "2") == CHAPTER_FILE_STAYS and d.steps() == 0
    d.t.escape()
    d.t.leaveOut()
    assert d.said[-1] == CHAPTER_FILE_STAYS and d.steps() == 0
    d.go("Exercises", "Sets")
    assert d.type("start", "9") == "" and d.steps() == 1, "its parts are what is cut there"


def test_papers(desk):
    def papers(path):
        kinds = (SectionKind.PAPER, SectionKind.MARKING_SCHEME) if hasattr(SectionKind, "PAPER") else (SectionKind.CHAPTER,) * 2
        secs = [Section(1 + 4 * i, 4 + 4 * i, kinds[i % 2], f"Paper {i + 1}", number=str(i + 1)) for i in range(5)]
        return BookPlan(str(path), fingerprint(path), 20, BookMode.SAMPLE_PAPERS, sections=secs)
    d = desk(papers, no_checks, pages=20)
    assert d.t.head["title"] == "Papers 5" and d.t.head["papers"] and not d.t.head["canOpenAll"]
    assert {r["parts"] for r in d.rows()} == {""} and {r["number"] for r in d.rows()} == {""}
    d.go("Paper 2")
    assert not d.t.mark["canNumber"] and d.t.mark["names"] == []
    assert d.type("start", "6") == "" and d.steps() == 1 and d.sec("Paper 1").end_page == 5
    d.t.newPart()
    assert d.said[-1] == "Parts are for chapters." and not d.made


def test_no_book_and_no_chapters(make_backend, desk):  # noqa: F811
    b = make_backend()
    t = WorkTable(b)
    try:
        t.shown = True
        assert (t.count, t.at, t.head["empty"]) == (0, -1, "No chapters yet.")
        assert set(t.mark) == MARK and set(t.page) == PAGE and t.menu("") == [] and t.here()["page"] == 0
        for do in (t.yes, t.no, t.undo, t.redo, t.first, t.last, t.nextQuestion, t.toggleAllOpen, t.joinNext, t.leaveOut,
                   t.keepWhole, t.notLooked, t.newChapter, t.newPart):
            do()
        t.step(1), t.walk(1), t.draftStep(1), t.lineStep(1), t.draftPlace(0.5), t.digit("1"), t.turn(90), t.edit("name")
        t.openAt("chapter", 3, 0.0), t.menuDo("open"), t.toggleOpen(""), t.boxInRow(1, "name"), t.nextBox("", "name", 1)
        assert t.escape() is False
    finally:
        t.shutdown()


# ---------------------------------------------------------------- a long walk

@pytest.mark.parametrize("seed", range(4))
def test_whatever_is_typed_nothing_is_lost_and_everything_goes_back(desk, seed):
    d, rnd = desk(), random.Random(seed)
    first, states = d.book(), []
    for n in range(70):
        d.t.setMark(rnd.choice(d.rows())["key"])
        m, was, steps = d.t.mark, d.state(), d.steps()
        do = rnd.choice(("number", "name", "start", "end", "start", "end", "draft", "line", "no", "yes", "open", "out", "whole"))
        why = None
        if do in ("number", "name"):
            why = d.type(do, rnd.choice(("7", "Quiz", "", "MCQs", "Theory " + str(n))))
        elif do in ("start", "end"):
            why = d.type(do, str(int(m[do] or 5) + rnd.choice((-3, -2, -1, 0, 1, 2, 3))))
        elif do in ("draft", "line"):
            for _ in range(rnd.randint(1, 3)):
                (d.t.draftStep if do == "draft" else d.t.lineStep)(rnd.choice((-1, 1)))
            assert d.state() == was, "a move shown changes nothing"
            if d.t.mark["draft"]:
                d.t.yes()
        else:
            {"no": d.t.no, "yes": d.t.yes, "open": lambda: d.t.toggleOpen(""), "out": d.t.leaveOut, "whole": d.t.keepWhole}[do]()
        assert d.steps() - steps in (0, 1), do
        if why:
            assert d.state() == was, (do, why)
        rows = d.rows()
        assert len({r["key"] for r in rows}) == len(rows) and sum(r["marked"] for r in rows) == 1 and rows[d.t.at]["marked"]
        assert rows[d.t.at]["key"] == d.t.mark["key"]
        secs = d.e.plan.sections                          # every page in one chapter, none in two
        assert secs[0].start_page == 1 and secs[-1].end_page == PAGES
        assert all((b.start_page, b.start_y) == (a.end_page, a.end_y) if b.start_y else         # (part-way down: 31 Dec 2026)
                   (b.start_page, a.end_y) == (a.end_page + 1, 1.0) for a, b in zip(secs, secs[1:]))
        for s in secs:
            assert all((s.start_page, s.start_y) <= (x.start_page, x.start_y) < (s.end_page, s.end_y) for x in s.subsections)
    last, n = d.book(), d.steps()
    assert n > 10
    while d.steps():
        d.t.undo()
        states.append(d.marked())
    assert d.book() == first and all(len(x) == 1 for x in states)
    for _ in range(n):
        d.t.redo()
    assert d.book() == last


# ---------------------------------------------------------------- menus

def test_menus(desk):
    d = desk()
    d.go("Vectors")
    ids = [x["id"] for x in d.t.menu("")]
    assert ids == ["open", "rename", "right", "", "earlier", "later", "before", "joinnext", "inside", "out", "whole", "", "endhere",
                   "", "zoom", "all", "", "undo", "redo"]
    on = {x["id"]: x["on"] for x in d.t.menu(d.row("Front")["key"])}
    assert not on["rename"] and not on["before"] and not on["undo"] and on["joinnext"]
    d.go("Exercises", "Vectors")
    assert [x["id"] for x in d.t.menu("")] == ["open", "rename", "right", "", "before", "out", "outall", "every", "", "zoom", "all", "",
                                               "undo", "redo"]
    assert all(set(x) == {"id", "text", "keys", "on"} for x in d.t.menu(""))
    d.t.menuDo("outall")
    assert d.steps() == 1 and [x.left_out for s in d.e.plan.sections for x in s.subsections if x.short == "Exercises"] == [True] * 3
    d.t.menu("")
    d.t.menuDo("undo")
    assert d.steps() == 0
    d.t.menu(d.row("Limits")["key"])
    d.t.menuDo("earlier")
    assert d.sec("Limits").start_page == 34 and d.marked() == ["Limits"] and d.steps() == 1
    d.t.menu("")
    d.t.menuDo("later")
    assert d.sec("Limits").start_page == 35 and d.steps() == 2
    d.go("Vectors")
    d.t.menu("")
    d.t.menuDo("inside")
    assert d.made == ["chapter"] and d.left[-1] == ("chapter", 23, 0.0)
    d.go("Page 12 · turn it?")
    d.t.menu("")
    d.t.menuDo("newhere")
    assert d.steps() == 3 and any(s.start_page == 12 for s in d.e.plan.sections) and d.boxes == ["name"]
    d.t.undo()
    assert d.marked() == ["Page 12 · turn it?"]
    d.t.redo()
    assert d.t.mark["start"] == "12" and d.t.mark["kind"] == "chapter"
    d.t.menu("book")
    d.t.menuDo("allopen")
    assert d.t.head["allOpen"]
    d.t.menu("book")
    d.t.menuDo("contents")
    assert d.b.chapterTableVm._open if hasattr(d.b.chapterTableVm, "_open") else True


def test_a_menu_kept_open_over_a_change_acts_on_its_own_row(desk):
    d = desk()
    d.t.menu(d.row("Vectors")["key"])
    d.b.selectSection(2)
    d.b.mergeWithNext()                                   # every row below has moved up meanwhile
    d.t.menuDo("out")
    assert not d.sec("Vectors").included and all(s.included for s in d.e.plan.sections if s.title != "Vectors")


# ---------------------------------------------------------------- how it is said that it differs, and how fast

def test_three_hundred_rows(desk):
    def big(path):
        secs = [Section(1 + 3 * i, 3 + 3 * i, title=f"Chapter {i}", number=str(i + 1), certainty=CHECK if i % 9 == 0 else SURE, why="?",
                        subsections=[SubSection(2 + 3 * i, 0.0, SubKind.OBJECTIVE, "MCQs", short="MCQs"),
                                     SubSection(3 + 3 * i, 0.0, SubKind.ANSWERS, "Answers", short="Answers")]) for i in range(80)]
        return BookPlan(str(path), fingerprint(path), 240, sections=secs)
    d = desk(big, no_checks, pages=240)
    d.t.toggleAllOpen()
    assert d.t.count == 320
    d.t.step(160)

    def took(fn, n=9):
        out = []
        for _ in range(n):
            t0 = time.perf_counter()
            fn()
            out.append((time.perf_counter() - t0) * 1000)
        return sorted(out)[0]                             # the quickest: the PC may be busy with other things
    again = took(d.t._again)
    down = took(lambda: d.t.step(1))
    print(f"refresh {again:.1f} ms, one row down {down:.1f} ms")
    assert again < 50 and down < 100
