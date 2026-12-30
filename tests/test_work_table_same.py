"""The whole-book table (app.workTable) and All parts (app.workKinds) give exactly the book and the files
today's screens give (28 Dec 2026).

One made-up book, one list of corrections. They are made once through today's screens (the chapter list,
a part's panel, Review, the Parts plan) and once through the new objects; after every one of them the two books
are compared, with Undo and Redo in between, then every page of every exported file and what is remembered of
the book. Today's chapter table does its rows in one go and takes the possible starts off, so with that one the
chapters, the parts and the files are compared (`outline`), not the words about them.

The last part is a long random walk of edits through the new objects alone: nothing is lost, doubled or left
hanging, every edit is one Undo step, and Undo goes back to the very first book."""
import random

import pytest

from splitplus.models import SectionKind, SubKind
from splitplus.subsections import partnames
from splitplus.ui import chapterticks, turnedparts
from splitplus.ui.partrows import rows_of
from tests.test_redo import _settled
from tests.test_still_works_files import book_state, gap
from tests.test_ui_wiring import _each_region_once, _plan_bands, make_backend, own_appdata, qapp  # noqa: F401
from tests.test_work_same_as_before import (PAGES, Desk, Old, _part, book, desk, differences, files, no_errors,  # noqa: F401
                                            random_plan, remembered_files, the_plan)

BOXES = ("number", "name", "start", "end")


def our_plan(path):
    """The made-up book of test_work_same_as_before, with a kind that comes twice in a chapter: once under one
    heading (Vectors) and once under two (Statistics)."""
    p = the_plan(path)
    at = {s.title: s for s in p.sections}
    at["Vectors"].subsections.insert(2, _part(26, gap(3), SubKind.OBJECTIVE, "MCQs"))
    more = [_part(29, gap(5), SubKind.CASE_STUDY, "Case-Based"), _part(30, gap(4), SubKind.CASE_STUDY, "Case-Based")]
    more[0].printed, more[1].printed = "CASE STUDY BASED QUESTIONS", "COMPETENCY BASED QUESTIONS"
    at["Statistics"].subsections += more
    return p


# ------------------------------------------------------------------- the two routes

class Today(Old):
    """Today's screens: Old has the chapter list and Review; here a part's panel and the Parts plan too."""

    def end(self, title, page):
        self.b.selectSection(self.si(title))
        self.b.moveEndTo(page)

    def not_looked(self, title):
        self.b.selectSection(self.si(title))
        self.b.markNotLooked()

    def start_part(self, title, name, page):
        self.b.partView.select(self.si(title), self.k(title, name))
        self.b.partView.moveStartTo(page)

    def end_part(self, title, name, page):
        self.b.partView.select(self.si(title), self.k(title, name))
        self.b.partView.moveEndTo(page)

    def name_key(self, title, name, n):
        self._line(title, name, lambda ed: ed.pickName(n))

    def _line(self, title, name, do):
        """In Review: opened at the part he has in front in the list, which ticks it as looked at."""
        self.b.partView.select(self.si(title), self.k(title, name))
        super()._line(title, name, do)

    def nudge_part(self, title, name, by):
        super().nudge_part(title, name, by)
        self.b.partView.select(self.si(title), self.k(title, name))        # (back in the list: ticked where it is now)

    def drag_part(self, title, name, page, y):
        super().drag_part(title, name, page, y)
        self.b.partView.select(self.si(title), self.k(title, name))

    # -- the Parts plan: open, one row changed, Done
    def _kind(self, name, change, nth=0):
        p = self.b.partsPlanVm
        p.open()
        change(p, [j for j, r in enumerate(p.rows.rows) if r["name"] == name][nth])
        p.done()
        assert not p.isOpen

    def kind_name(self, name, new, nth=0):
        self._kind(name, lambda p, j: p.setName(j, new), nth)

    def kind_saved(self, name, on, nth=0):
        self._kind(name, lambda p, j: p.setOut(j, not on), nth)

    def kind_one(self, name, on):
        self._kind(name, lambda p, j: p.setOne(j, on))

    def kind_cut(self, name, on):
        self._kind(name, lambda p, j: p.setCut(j, on))

    def kind_align(self, name):
        self._kind(name, lambda p, j: p.setUseHere(j, True))

    def kind_whole(self, title, on):
        p = self.b.partsPlanVm
        p.open()
        p.setWhole([r["title"] for r in p.wholeRows.rows].index(title), on)
        p.done()


class Table(Desk):
    """The new objects, by what their boxes, keys and buttons call. One of the two is shown at a time, as in
    the window; what the single view does (placing something new) is done with both put away."""

    def __init__(self, b, e, folder):
        super().__init__(b, e, folder)
        from splitplus.ui.workkinds import WorkKinds
        from splitplus.ui.worktable import WorkTable
        self.t, self.kinds = WorkTable(b), WorkKinds(b)
        self.left, self.new = [], []
        self.t.leaving.connect(lambda *at: self.left.append(at))
        self.t.newOne.connect(self.new.append)
        self.t.shown = True

    def shutdown(self):
        self.t.shutdown()
        self.kinds.shutdown()

    # -- finding rows as he does: by what they say
    @property
    def rows(self):
        return self.t.rows.rows

    def row(self, title, part=None):
        i = next((i for i, r in enumerate(self.rows) if r["kind"] in ("chapter", "front") and r["name"] == title), None)
        assert i is not None, (title, [(r["kind"], r["name"]) for r in self.rows])
        if part is None:
            return self.rows[i]
        if not self.rows[i]["isOpen"]:
            self.t.toggleOpen(self.rows[i]["key"])
        for r in self.rows[i + 1:]:
            if r["kind"] in ("chapter", "front", "head"):
                break
            if r["kind"] == "part" and r["name"] == part:
                return r
        raise AssertionError((title, part, [(r["kind"], r["name"]) for r in self.rows[i:i + 9]]))

    def mark(self, title, part=None):
        key = self.row(title, part)["key"]
        self.t.setMark(key)
        assert self.t.mark["key"] == key and [r["key"] for r in self.rows if r["marked"]] == [key], self.t.mark
        return key

    def cell(self, title, box, text, part=None):
        key = self.mark(title, part)
        why = self.t.keep(key, box, text)
        assert why == "" and not self.t.refused["why"], (title, part, box, text, why, self.t.refused)

    # -- the same words
    def answer(self, kind, page, yes):
        want = {"section": "chapter", "suggestion": "missing", "part": "part", "page": "page"}[kind]
        if kind == "part" and not self.t.head["allOpen"]:
            self.t.toggleAllOpen()
        found = [r for r in self.rows if r["kind"] == want and (r["starts"] == str(page) or f"|{page}|" in r["key"])
                 and (kind not in ("section", "part") or r["st"] == "check")]
        assert len(found) == 1, (kind, page, [(r["key"], r["st"]) for r in self.rows])
        self.t.setMark(found[0]["key"])
        (self.t.yes if yes else self.t.no)()

    def start_by_keys(self, title, by):
        self.mark(title)
        for _ in range(abs(by)):
            self.t.draftStep(1 if by > 0 else -1)
        assert self.t.mark["draft"]
        self.t.yes()

    def start_typed(self, title, page):
        self.cell(title, "start", str(page))

    def end(self, title, page):
        self.cell(title, "end", f" p. {page} ")

    def rename(self, title, new):
        self.cell(title, "name", new)

    def renumber(self, title, number):
        self.cell(title, "number", number)

    def join_before(self, title):
        self.mark(title)
        self.t.no()

    def join_next(self, title):
        self.mark(title)
        self.t.joinNext()

    def _in_the_single_view(self, title, do, back):
        """Something new is placed there with the page large: the table is put away meanwhile."""
        self.t.shown = False
        do(Today(self.b, self.e, self.folder))
        self.t.shown = True
        self.t.openAt(*back)

    def split(self, title, page, new, number):
        self.mark(title)
        self.t.newChapter()
        assert self.new == ["chapter"] and self.left and self.left[-1][0] == "chapter", (self.new, self.left)
        self.new.clear()

        def do(d):
            i = d.si(title)
            d.b.selectSection(i)
            d.b.splitSectionAt(page)
            d.b.selectSection(i + 1)
            d.b.markLooksRight()
        self._in_the_single_view(title, do, ("chapter", page, 0.0))
        key = self.t.mark["key"]
        assert self.t.mark["start"] == str(page), self.t.mark
        assert self.t.keep(key, "name", new) == "" and self.t.keep(self.t.mark["key"], "number", number) == ""

    def new_part(self, title, page, y, n):
        self._in_the_single_view(title, lambda d: d.new_part(title, page, y, n), ("part", page, y))

    def leave_out(self, title):
        self.mark(title)
        self.t.leaveOut()

    def whole(self, title):
        self.mark(title)
        self.t.keepWhole()

    def right(self, title):
        self.mark(title)
        self.t.yes()

    def not_looked(self, title):
        self.mark(title)
        self.t.notLooked()

    def turn(self, title, degrees):
        self.mark(title)
        self.t.turn(degrees)

    def turn_asked(self, page, degrees):
        self.t.setMark(next(r["key"] for r in self.rows if r["kind"] == "page" and f"|{page}|" in r["key"]))
        self.t.turn(degrees)

    def name_part(self, title, name, new):
        self.cell(title, "name", new, name)

    def name_key(self, title, name, n):
        self.mark(title, name)
        self.t.nameKey(n)

    def start_part(self, title, name, page):
        if self.row(title, name)["starts"] != str(page):
            return self.cell(title, "start", str(page), name)
        self.mark(title, name)                                    # it begins part-way down that page: its box says so
        self.t.draftPage(page)                                    # already (Tab goes through it), so the page's top is
        self.t.yes()                                              # a move with the arrows

    def end_part(self, title, name, page):
        self.cell(title, "end", str(page), name)

    def nudge_part(self, title, name, by):
        self.mark(title, name)
        for _ in range(abs(by)):
            self.t.lineStep(1 if by > 0 else -1)
        self.t.yes()

    def drag_part(self, title, name, page, y):
        self.mark(title, name)
        for _ in range(9):                                        # white gap by white gap to that page, then dragged there
            if self.t.page["page"] != page:
                self.t.lineStep(1 if page > self.t.page["page"] else -1)
        self.t.draftPlace(y)
        self.t.yes()

    def drop_part(self, title, name):
        self.mark(title, name)
        self.t.no()

    def part_out(self, title, name):
        self.mark(title, name)
        self.t.leaveOut()

    def part_right(self, title, name):
        self.mark(title, name)
        self.t.yes()

    # -- All parts
    def _kind(self, name, do, nth=0):
        self.t.shown = False
        self.kinds.shown = True
        got = [r["key"] for r in self.kinds.rows.rows if r["name"] == name]
        assert len(got) > nth, (name, [r["name"] for r in self.kinds.rows.rows])
        self.kinds.setMark(got[nth])
        do(self.kinds, got[nth])
        self.kinds.shown = False
        self.t.shown = True

    def _kind_row(self, key):
        return next(r for r in self.kinds.rows.rows if r["key"] == key)

    def kind_name(self, name, new, nth=0):
        def do(k, key):
            assert k.rename(key, new) == ""
        self._kind(name, do, nth)

    def kind_saved(self, name, on, nth=0):
        def do(k, key):
            k.toggleSaved(key)
            assert self._kind_row(key)["saved"] == ("Yes" if on else "Left out"), self._kind_row(key)
        self._kind(name, do, nth)

    def kind_one(self, name, on):
        self._kind(name, lambda k, key: k.toggleOne(key))

    def kind_cut(self, name, on):
        self._kind(name, lambda k, key: k.toggleCut(key))

    def kind_align(self, name):
        self._kind(name, lambda k, key: k.align(key))

    def kind_whole(self, title, on):
        self.t.shown = False
        self.kinds.shown = True
        self.kinds.setWhole(next(w["index"] for w in self.kinds.wholes if w["title"] == title), on)
        self.kinds.shown = False
        self.t.shown = True

    def _undo(self):
        self.t.undo()

    def _redo(self):
        self.t.redo()


@pytest.fixture
def table(desk):                                                  # noqa: F811
    """table("a") = a desk worked through the new objects; they are shut down before their Backend is."""
    made = []

    def start(where, plan=our_plan):
        made.append(desk(Table, where, plan))
        return made[-1]
    yield start
    for d in made:
        d.shutdown()


# An ordinary session over the whole book: every cell, every key, every button of All parts.
SESSION = [
    ("answer", ("section", 11, True)),                           # Functions: yes, it starts here
    ("answer", ("part", 8, True)),                               # Relations: yes, a part
    ("answer", ("part", 9, False)),                              # ... and no, the same part
    ("start_typed", ("Geometry", 18)),                           # in doubt: the typed page answers it too
    ("start_by_keys", ("Vectors", 1)),
    ("end", ("Sets", 5)),
    ("rename", ("Sets", "Sets and their kinds")),
    ("renumber", ("Statistics", "17")),
    ("renumber", ("Limits", "")),
    ("answer", ("section", 31, False)),                          # Probability: no, it is Statistics still
    ("answer", ("suggestion", 29, True)),                        # Averages: a chapter the finder missed
    ("answer", ("suggestion", 37, False)),
    ("answer", ("page", 12, True)),
    ("answer", ("page", 32, False)),
    ("turn_asked", (21, 90)),
    ("turn", ("Geometry", 180)),
    ("split", ("Limits", 37, "Derivatives", "10")),
    ("join_before", ("Tables",)),
    ("leave_out", ("Algebra",)),
    ("leave_out", ("Algebra",)),                                 # ... and put back
    ("leave_out", ("Derivatives",)),
    ("start_part", ("Sets and their kinds", "Exercises", 5)),    # from part-way down to the page's top
    ("end_part", ("Averages", "Case-Based", 31)),
    ("name_part", ("Vectors", "Exercises", "Sums to do")),
    ("name_key", ("Algebra", "Answers", 6)),
    ("nudge_part", ("Vectors", "Answers", -2)),
    ("drag_part", ("Vectors", "Sums to do", 24, gap(9))),
    ("new_part", ("Functions", 13, gap(4), 2)),
    ("drop_part", ("Functions", "MCQs")),                        # his own line
    ("part_out", ("Vectors", "Answers")),
    ("part_right", ("Vectors", "MCQs")),
    ("whole", ("Relations",)),
    ("right", ("Relations",)),
    ("not_looked", ("Relations",)),
    ("kind_name", ("MCQs", "Quick questions")),
    ("kind_saved", ("Exercises", False)),
    ("kind_saved", ("Exercises", True)),
    ("kind_saved", ("Quick questions", False)),
    ("kind_one", ("Quick questions", True)),
    ("kind_saved", ("Quick questions", True)),
    ("kind_name", ("Case-Based", "Cases", 0)),                   # one of the two headings: the other keeps its name
    ("kind_cut", ("Cases", False)),
    ("kind_align", ("Exercises",)),
    ("kind_whole", ("Averages", True)),
    ("join_next", ("Functions",)),
    ("right", ("Limits",)),
]
# Undo steps where today's way takes more than the new way's one, or neither takes any.
TICKS_ONLY = {"right", "not_looked", "part_right"}


def do(d, what, args):
    """One line of the session, and that it did something."""
    was, said, n = book(d), len(d.b.said), d.undo_steps()
    getattr(d, what)(*args)
    _settled(d.b, d.e)
    d.did.append(d.undo_steps() - n)
    assert book(d) != was, (type(d).__name__, what, args, "changed nothing", d.b.said[said:])


# ------------------------------------------------------------------- the comparison can fail

def test_today_against_today_is_the_same_and_the_session_does_something_every_time(desk):  # noqa: F811
    a, b = desk(Today, "a", our_plan), desk(Today, "b", our_plan)
    for what, args in SESSION:
        do(a, what, args)
        do(b, what, args)
    assert differences(book(a), book(b)) == []


# ------------------------------------------------------------------- today's screens against the new ones

def test_the_same_corrections_give_the_same_book_undo_states_and_files(desk, table, no_errors):  # noqa: F811
    old, new = desk(Today, "old", our_plan), table("new")
    first = book(old)
    assert differences(first, book(new)) == []
    for what, args in SESSION:
        before = book(new)
        do(old, what, args)
        do(new, what, args)
        assert no_errors == [], (what, args)
        assert differences(book(old), book(new)) == [], (what, args, old.b.said[-2:], new.b.said[-2:])
        if what not in ("split", "new_part"):                     # (a new one's name is a second step in both)
            assert new.did[-1] == (0 if old.did[-1] == 0 and what in TICKS_ONLY else 1), (what, args, old.did[-1], new.did[-1])
        for d in (old, new):                                      # Undo and Redo in between, each its own steps
            d.undo(d.did[-1])
        if new.did[-1]:
            assert differences(before["book"], book(new)["book"]) == [], ("Undo", what, args)
        # A part he only opened is ticked by today's list and stays so after Undo; the table ticks with the change.
        ticks = [book(d)["ticks"]["parts"] for d in (old, new)]
        assert set(ticks[1]) <= set(ticks[0]), ("Undo", what, args, ticks)
        assert differences(no_part_ticks(old), no_part_ticks(new)) == [], ("Undo", what, args)
        for d in (old, new):
            d.redo(d.did[-1])
        assert differences(book(old), book(new)) == [], ("Redo", what, args)
    last = book(new)
    one, two = remembered_files(old), remembered_files(new)
    assert differences(one, two) == []
    assert len(two["chapters"]) > 7 and len(two["with parts"]) > len(two["chapters"]) + 5
    _planted_faults_are_seen(old, new)
    old.b.setSubsectionFiles(True)
    new.b.setSubsectionFiles(True)
    assert differences(last["book"], book(new)["book"]) == []
    for d in (old, new):
        d.undo(sum(d.did))
        assert d.b.undoText == "" and differences(first["book"], book(d)["book"]) == []
        d.redo(sum(d.did))
        assert differences(last["book"], book(d)["book"]) == []


def no_part_ticks(d):
    got = book(d)
    got["ticks"].pop("parts")
    got["record"].pop("parts_seen")
    return got


def _planted_faults_are_seen(old, new):
    """One cell a page off, one letter in a name, one kind saved or not, one tick, one Undo step too many:
    each is named by the comparison above, in the book and, where it goes there, in the files."""
    assert differences(book(old), book(new)) == []

    def seen(plant, *words, files_too=(), parts=True):
        n = new.undo_steps()
        plant()
        _settled(new.b, new.e)
        assert new.undo_steps() == n + 1
        got = differences(book(old), book(new))
        assert any(all(w in x for w in words) for x in got), got
        if files_too:
            got = differences(files(old, parts), files(new, parts))
            assert any(all(w in x for w in files_too) for x in got), got
        new.undo(1)
        assert differences(book(old), book(new)) == []
    seen(lambda: new.cell("Geometry", "start", "19"), "start_page: 18 | 19", files_too=("Geometry", "/pages: "), parts=False)
    seen(lambda: new.cell("Geometry", "name", "Geometri"), "title: 'Geometry' | 'Geometri'")
    seen(lambda: new.kind_saved("Exercises", False), "left_out: False | True", files_too=("Exercises", "only in the first"))
    new.e.chapters_seen.remove(chapterticks.place(new.sec("Limits")))        # a tick lost
    got = differences(book(old), book(new))
    assert got and any(x.startswith("/ticks") for x in got), got
    chapterticks.tick(new.e, new.sec("Limits"))


# ------------------------------------------------------------------- today's chapter table

def looked_at(e):
    return sorted(e.chapters_seen), sorted(e.parts_seen)


def outline(d):
    """The chapters and their parts, without the words about them: today's chapter table writes its own
    ("worked out", nothing typed is ticked, the possible starts are gone)."""
    return [{"kind": s.kind.value, "name": s.title, "number": s.number, "from": (s.start_page, round(s.start_y, 4)),
             "to": (s.end_page, round(s.end_y, 4)), "saved": s.included, "whole": s.whole, "one file": sorted(s.one_file or ()) if s.kind == SectionKind.CHAPTER else "",
             "parts": [{"at": (x.start_page, round(x.start_y, 4)), "name": partnames.name_of(x), "kind": x.kind.value,
                        "cut": x.cut, "his": x.by_hand, "left out": x.left_out} for x in s.subsections]}
            for s in d.e.plan.sections]


def test_todays_chapter_table_and_the_new_one_give_the_same_chapters_and_files(desk, table, no_errors):  # noqa: F811
    """Starts, names, numbers, a row more and a row less: one press of "Use these pages" against cells."""
    old, new = desk(Today, "old", our_plan), table("new")
    for d in (old, new):                                          # what was there before goes along
        do(d, "leave_out", ("Algebra",))
        do(d, "kind_one", ("MCQs", True))
        do(d, "name_part", ("Vectors", "Exercises", "Sums to do"))
        do(d, "whole", ("Sets",))
    t = old.b.chapterTableVm if hasattr(old.b, "chapterTableVm") else old.b.chapterTable
    t.open()

    def at(name):
        return next(r["index"] for r in t.rows.rows if r["name"] == name)
    t.setPage(at("Sets"), "4")
    t.setPage(at("Algebra"), "14")
    t.setPage(at("Geometry"), "18")
    t.setPage(at("Vectors"), "24")
    t.setName(at("Relations"), "Relations and maps")
    t.setNumber(at("Limits"), "12")
    t.removeRow(at("Probability"))
    i = at("Limits")
    t.addRow(i)
    t.setPage(i + 1, "37")
    t.setName(i + 1, "Derivatives")
    t.setNumber(i + 1, "13")
    assert t.canUse and t.use()
    _settled(old.b, old.e)

    n = new.undo_steps()
    for what, args in [("start_typed", ("Sets", 4)), ("start_typed", ("Algebra", 14)), ("start_typed", ("Geometry", 18)),
                       ("start_typed", ("Vectors", 24)), ("rename", ("Relations", "Relations and maps")),
                       ("renumber", ("Limits", "12")), ("join_before", ("Probability",)),
                       ("split", ("Limits", 37, "Derivatives", "13"))]:
        do(new, what, args)
    assert differences(outline(old), outline(new)) == []
    one, two = ({"chapters": files(d, False), "with parts": files(d, True)} for d in (old, new))
    assert differences(one, two) == [] and len(two["with parts"]) > len(two["chapters"]) + 3
    old.undo(1)
    new.undo(new.undo_steps() - n)
    assert differences(book(old)["book"], book(new)["book"]) == []

    do(new, "start_typed", ("Geometry", 17))                      # ... and a page off is seen here too
    assert any("from" in x and "[17," in x or "17" in x for x in differences(outline(old), outline(new)))


# ------------------------------------------------------------------- what is refused

def test_what_today_refuses_the_table_refuses_and_nothing_is_changed(desk, table, no_errors):  # noqa: F811
    old, new = desk(Today, "old", our_plan), table("new")
    b = old.b

    def start(title, page):
        return lambda: (b.selectSection(old.si(title)), b.moveStartTo(page))

    def end(title, page):
        return lambda: (b.selectSection(old.si(title)), b.moveEndTo(page))

    def part(title, name, what, *args):
        return lambda: (b.partView.select(old.si(title), old.k(title, name)), getattr(b.partView, what)(*args))
    tries = [("Geometry", None, "start", "15", start("Geometry", 15)),            # where the one before begins
             ("Geometry", None, "start", "23", start("Geometry", 23)),            # after its own end
             ("Geometry", None, "end", "18", end("Geometry", 18)),
             ("Geometry", None, "end", "26", end("Geometry", 26)),                # it would take the next one whole
             ("Tables", None, "end", "39", end("Tables", 39)),                    # the last page in no file
             ("Sets", None, "name", "??", lambda: (b.selectSection(old.si("Sets")), b.renameSection("??", "1"))),
             ("Sets", None, "number", "2000", lambda: (b.selectSection(old.si("Sets")), b.renameSection("Sets", "2000"))),
             ("Algebra", "Answers", "start", "15", part("Algebra", "Answers", "moveStartTo", 15)),
             ("Algebra", "Exercises", "end", "18", part("Algebra", "Exercises", "moveEndTo", 18)),
             ("Vectors", "Exercises", "start", "24", part("Vectors", "Exercises", "moveStartTo", 24))]
    first = book_state(new.b, new.e)
    for title, name, box, text, today in tries:
        said = len(b.said)
        today()
        key, n, seen = new.mark(title, name), new.undo_steps(), looked_at(new.e)
        why = new.t.keep(key, box, text)
        assert why and why in b.said[said:], (title, box, text, why, b.said[said:])
        got = new.t.refused
        assert (got["key"], got["box"], got["text"], got["why"]) == (key, box, text, why), got
        assert new.t.mark["key"] == key and new.undo_steps() == n and looked_at(new.e) == seen, (title, box, text)
        assert book_state(new.b, new.e) == first, (title, box, text)
        new.t.drop(key, box)
        assert not new.t.refused["why"]
    for text in ("", "x", "0", "41", "-3", "12.5"):              # never a page: a reason, and nothing changed
        key = new.mark("Geometry")
        assert new.t.keep(key, "start", text), text
        assert book_state(new.b, new.e) == first and new.undo_steps() == 0, text


# ------------------------------------------------------------------- a long walk with no plan in it


def _an_action(d, rnd):
    """One thing he might do in the table or in All parts, sensible or not: (what, call)."""
    t, k = d.t, d.kinds
    keys = [r["key"] for r in d.rows if r["kind"] != "head"]     # (a head line has no boxes; its switch is "saveAfter")
    key = rnd.choice(keys) if rnd.random() < 0.9 else rnd.choice(("", "c|3|0.9", "p|99|0.0", d.stale))
    d.stale = rnd.choice(keys)
    row = next((r for r in d.rows if r["key"] == key), None)
    by, box = rnd.choice((-1, 1)), rnd.choice(BOXES)
    if box in ("start", "end") and row is not None:
        now = row["starts" if box == "start" else "ends"]
        text = str(int(now) + rnd.choice((-2, -1, -1, 0, 1, 1, 2))) if now.isdigit() else str(rnd.randint(1, PAGES))
    else:
        text = rnd.choice(("4", "", "17", "x")) if box == "number" else rnd.choice(("Sums", "MCQs", "Answers", "", "??", "A name"))
    if rnd.random() < 0.08:
        text = rnd.choice(("0", "999", "x", "", "p. 12"))
    if rnd.random() < 0.22:
        d.t.shown = False
        k.shown = True
        kinds = [r["key"] for r in k.rows.rows] or [""]
        kk = rnd.choice(kinds)
        name = rnd.choice(("Sums", "MCQs", "Part 1", "Exercises", ""))
        whole = rnd.choice(k.wholes)["index"] if k.wholes else -1
        what, _n, call = rnd.choices(*zip(*[((w, n, c), n) for w, n, c in (
            ("kind name", 3, lambda: k.rename(kk, name)), ("kind saved", 3, lambda: k.toggleSaved(kk)),
            ("kind one", 2, lambda: k.toggleOne(kk)), ("kind cut", 2, lambda: k.toggleCut(kk)),
            ("kind align", 1, lambda: k.align(kk)), ("kind whole", 1, lambda: k.setWhole(whole, rnd.random() < 0.5)),
            ("kind undo", 1, k.undo), ("kind redo", 1, k.redo))]))[0]
        return what, call, kk
    if rnd.random() < 0.12:
        ids = [m["id"] for m in t.menu(key) if m["id"] and m["on"]]
        if ids:
            choice = rnd.choice(ids)
            return f"menu {choice}", lambda: t.menuDo(choice), key
    acts = [("keep " + box, 14, lambda: t.keep(key, box, text)), ("setMark", 5, lambda: t.setMark(key)), ("step", 2, lambda: t.step(by)),
            ("first", 0.3, t.first), ("last", 0.3, t.last), ("walk", 1, lambda: t.walk(by)), ("nextQuestion", 1, t.nextQuestion),
            ("toggleOpen", 2, lambda: t.toggleOpen(rnd.choice(("", key)))), ("toggleAllOpen", 0.5, t.toggleAllOpen),
            ("nextBox", 1, lambda: t.nextBox(key, box, by)), ("boxInRow", 1, lambda: t.boxInRow(by, box)),
            ("yes", 6, t.yes), ("no", 1.5, t.no), ("escape", 1, t.escape), ("draftStep", 5, lambda: t.draftStep(by)),
            ("draftPage", 2, lambda: t.draftPage(max(1, min(PAGES, (t.page["page"] or 1) + rnd.randint(-2, 2))))),
            ("draftPlace", 4, lambda: t.draftPlace(rnd.random())), ("lineStep", 3, lambda: t.lineStep(by)),
            ("nameKey", 3, lambda: t.nameKey(rnd.randint(1, 9))), ("joinNext", 0.7, t.joinNext), ("leaveOut", 2, t.leaveOut),
            ("keepWhole", 1, t.keepWhole), ("notLooked", 1, t.notLooked), ("turn", 1, lambda: t.turn(rnd.choice((90, -90, 180)))),
            ("undo", 2, t.undo), ("redo", 1.5, t.redo), ("saveAfter", 0.7, t.saveAfter),
            ("showPage", 1, lambda: t.showPage(rnd.randint(1, PAGES))),
            ("new chapter", 1.5, lambda: _split(d, rnd))]        # (what the single view does: chapters come as well as go)
    what, _n, call = rnd.choices(acts, [a[1] for a in acts])[0]
    return what, call, key


def _split(d, rnd):
    long = [i for i, s in enumerate(d.e.plan.sections) if s.end_page > s.start_page]
    if long:
        s = d.e.plan.sections[i := rnd.choice(long)]
        d.b.selectSection(i)
        d.b.splitSectionAt(rnd.randint(s.start_page + 1, s.end_page))


DRAFTS = {"draftStep", "draftPage", "draftPlace", "lineStep"}
LOOKS = DRAFTS | {"setMark", "step", "first", "last", "walk", "nextQuestion", "toggleOpen", "toggleAllOpen", "nextBox", "boxInRow",
                  "escape", "showPage"}


def _stands_well(d, trail):
    """Whatever he did: the plan is whole, and the table says what the plan says."""
    e, t, rows = d.e, d.t, d.rows
    assert not e.plan.check(), (e.plan.check(), trail)
    _each_region_once(_plan_bands(e.plan))
    assert len({r["key"] for r in rows}) == len(rows) == t.count, trail
    marked = [i for i, r in enumerate(rows) if r["marked"]]
    assert marked == ([t.at] if t.at >= 0 else []) and (t.at >= 0) == bool(rows), (marked, t.at, trail)
    assert t.mark["key"] == rows[t.at]["key"], (t.mark, trail)
    own = [r for r in rows if r["kind"] in ("chapter", "front")]
    secs = e.plan.sections
    front = d.b.settings.include_front_matter                     # (the front pages go out by a setting for all books)
    assert [(r["name"], r["out"]) for r in own] == \
        [(s.title, not s.included or s.kind == SectionKind.FRONT_MATTER and not front) for s in secs], trail
    off = own.index(rows[t.at]) if t.mark["draft"] and rows[t.at] in own else -1     # its own draft is shown there
    for i, (r, s) in enumerate(zip(own, secs)):
        if off < 0 or i not in (off - 1, off):
            assert (r["starts"], r["ends"], r["pages"]) == (str(s.start_page), str(s.end_page), str(s.end_page - s.start_page + 1)), (r, trail)
        if not r["isOpen"]:
            continue
        at = rows.index(r) + 1
        under = []
        while at < len(rows) and rows[at]["level"] == 1:
            under += [rows[at]] if rows[at]["kind"] == "part" else []
            at += 1
        said = [p for p in rows_of(s, e.whole_file, d.b._whole_pages(e))]
        assert [p["name"] or p["title"] for p in said] == [x["name"] or p["title"] for x, p in zip(under, said)], (r["name"], trail)
        assert len(under) == len(said), (r["name"], [x["name"] for x in under], said, trail)


@pytest.mark.parametrize("seed, papers, edits", [(5, False, 200), (6, True, 50)])
def test_a_long_walk_loses_nothing_and_undo_and_redo_go_all_the_way(table, no_errors, monkeypatch, seed, papers,  # noqa: F811
                                                                             edits):
    # A turned page's guesses are read from the page again, in Undo's copies too (nobody's change); these pages are blank.
    monkeypatch.setattr(turnedparts, "stale_pages", lambda *_a: [])
    rnd = random.Random(seed)
    d = table("walk", random_plan(rnd, papers))
    b, e, t = d.b, d.e, d.t
    d.stale, trail, changed, kinds = "", [], 0, set()
    first = now = book_state(b, e)
    t.openAt("chapter", 1, 0.0)
    states, by_what = {0: first}, {}                              # the book at each depth of the Undo list, and what made it
    for n in range(edits * 10):
        if changed >= edits:
            break
        was, steps, seen = now, d.undo_steps(), looked_at(e)
        what, call, key = _an_action(d, rnd)
        trail.append(f"{n} {what} {key}{' draft' if t.mark['draft'] else ''}")
        got = call()
        d.kinds.shown = False
        t.shown = True
        if b.chapterTable.isOpen:
            b.chapterTable.close()
        assert no_errors == [], trail[-6:]
        _settled(b, e)
        now, by = book_state(b, e), d.undo_steps() - steps
        assert abs(by) <= 1, (by, trail[-6:])
        if what in LOOKS:
            assert now == was and by == 0 and looked_at(e) == seen, ("looking changed the book", trail[-6:])
        if what.startswith("keep") and got:
            assert now == was and by == 0 and looked_at(e) == seen, ("refused, and changed all the same", got, trail[-6:])
            assert t.refused["why"] == got or key not in {r["key"] for r in d.rows}, (got, t.refused, trail[-6:])
        if by:
            changed += 1
            kinds.add(what.split()[0] if not what.startswith(("keep", "kind", "menu")) else what)
            back = by < 0 or "redo" in what
            assert not back or differences(states[steps + by], now) == [], ("not the book it was", trail[-6:])
            states[steps + by] = now
            if not back:
                by_what[steps + 1] = trail[-3:]
        else:
            assert now == was, ("changed with no Undo step", trail[-6:], differences(was, now))
        _stands_well(d, trail[-6:])
    assert changed >= edits, (changed, sorted(kinds))
    assert papers or len(kinds) > 15, sorted(kinds)
    t.escape()
    while b.redoText:
        t.redo()
        _settled(b, e)
    last, steps = book_state(b, e), d.undo_steps()
    assert steps < b.UNDO_DEPTH
    for i in range(steps):
        t.undo()
        _settled(b, e)
        assert differences(states[steps - i - 1], book_state(b, e)) == [], ("Undo of", by_what[steps - i])
        if i % 4 == 0:
            _stands_well(d, f"Undo {i}")
    assert b.undoText == "" and differences(first, book_state(b, e)) == []
    for i in range(steps):
        t.redo()
        _settled(b, e)
        if i % 4 == 0:
            _stands_well(d, f"Redo {i}")
    assert b.redoText == "" and differences(last, book_state(b, e)) == []
