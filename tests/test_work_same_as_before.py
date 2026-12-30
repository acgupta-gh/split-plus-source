"""The new working screen (app.work) gives exactly the book and the files today's screens give (28 Dec 2026).

One made-up book, one list of ordinary corrections. They are made once through today's slots (Backend,
partView, Review) and once through app.work; after every one of them the two books are compared: chapters,
parts, places, certainty, what is left out, ticks, page fixes, questions, the open-book record. Then the
exported files, page by page (names, print, picture, turn, bookmarks) and what is remembered of the book.
What differs on purpose is said where it is allowed (`STEPS`, `record`).

The second half is a long random walk through app.work alone: nothing is lost, doubled or left hanging."""
import copy
import hashlib
import json
import os
import random
import shutil
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402

from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.library import Library, corrections  # noqa: E402
from splitplus.library.openbooks import text_of  # noqa: E402
from splitplus.models import (BookMode, BookPlan, Certainty, FixKind, PageFix, Section, SectionKind,  # noqa: E402
                              SubKind, SubSection, Suggestion)
from splitplus.quality.book import NeedsYou, QualityReport  # noqa: E402
from splitplus.ui.partrows import rows_of  # noqa: E402
from splitplus.ui import chapterticks, turnedparts  # noqa: E402
from splitplus.ui.keepopen import KEPT  # noqa: E402
from tests.test_redo import _settled  # noqa: E402
from tests.test_still_works_files import book_state, gap, make_pdf  # noqa: E402
from tests.test_ui_wiring import (_each_region_once, _plan_bands, make_backend, own_appdata, qapp,  # noqa: E402,F401
                                  wait_until)

PAGES = 40
CHECK, SURE = Certainty.CHECK, Certainty.SURE


# ------------------------------------------------------------------- the made-up book

def _part(page, y, kind, name, sure=True):
    return SubSection(page, y, kind, name, SURE if sure else CHECK, "" if sure else "Split+ is not sure a new part starts here.",
                      short=name)


def the_plan(path):
    """Front pages 1-2, then nine chapters of four pages (3-6, 7-10 ... 35-38), then two pages at the back."""
    names = ["Sets", "Relations", "Functions", "Algebra", "Geometry", "Vectors", "Statistics", "Probability", "Limits"]
    doubt = {"Functions": "Only a heading printed on the page says so.", "Geometry": "Page 18 before it may be the start.",
             "Probability": "Only the contents list points here."}
    secs = [Section(1, 2, SectionKind.FRONT_MATTER, "Front pages")]
    for i, n in enumerate(names):
        a = 3 + 4 * i
        secs.append(Section(a, a + 3, title=n, number=str(i + 1), source="contents", why=doubt.get(n, ""),
                            certainty=CHECK if n in doubt else SURE))
    secs.append(Section(39, 40, SectionKind.APPENDIX, "Tables"))
    for title, parts in {
            "Sets": [_part(4, 0.0, SubKind.OBJECTIVE, "MCQs"), _part(5, gap(5), SubKind.EXERCISES, "Exercises")],
            "Relations": [_part(8, gap(3), SubKind.OBJECTIVE, "MCQs", False), _part(9, gap(6), SubKind.ANSWERS, "Answers", False)],
            "Algebra": [_part(16, 0.0, SubKind.EXERCISES, "Exercises"), _part(16, gap(5), SubKind.ANSWERS, "Answers")],
            "Vectors": [_part(24, gap(4), SubKind.OBJECTIVE, "MCQs"), _part(25, 0.0, SubKind.EXERCISES, "Exercises"),
                        _part(26, gap(7), SubKind.ANSWERS, "Answers")],
            "Statistics": [_part(29, 0.0, SubKind.OBJECTIVE, "MCQs")]}.items():
        next(s for s in secs if s.title == title).subsections = parts
    return BookPlan(str(path), fingerprint(path), PAGES, sections=secs,
                    suggestions=[Suggestion(29, "Averages", why="A heading ('AVERAGES') is printed at the top."),
                                 Suggestion(37, "Slopes", why="A heading ('SLOPES') is printed at the top."),
                                 Suggestion(None, "Series", why="The contents list names it (printed page 31), but it could "
                                                                "not be matched to a page of this PDF.")])


def the_checks(path, progress=None, cancel=None):
    return QualityReport(str(path), PAGES, needs_you=[
        NeedsYou(12, "Page is sideways; it probably needs a quarter turn.", PageFix(12, FixKind.ROTATE, 90, "sideways")),
        NeedsYou(16, "Page is tilted about 6 degrees."),
        NeedsYou(21, "Page is sideways, but which way to turn it is not clear."),
        NeedsYou(32, "Very faint page: blank, or too light to read.")],
        fixes=[PageFix(34, FixKind.ROTATE, 180, "upside down")])


@pytest.fixture
def desk(make_backend, tmp_path):  # noqa: F811
    """desk(Route, "a") = Split+ opened in a folder of its own with the book in it; every desk has a copy of
    the very same PDF. Finder, part search and page checks are stand-ins that answer at once."""
    first = make_pdf(tmp_path / "Book.pdf", "Book", PAGES)
    opened = []

    def start(route, where, plan=the_plan, checks=the_checks):
        folder = tmp_path / where
        folder.mkdir()
        pdf = shutil.copy2(first, folder / "Book.pdf")
        guesses = []

        def chapters(path, *a, **k):
            made = plan(path)
            guesses[:] = [x for s in made.sections for x in s.subsections]
            return made

        def parts(path, p, *a, **k):              # finds the same guesses again wherever their chapter is now
            p = copy.deepcopy(p)
            for s in p.sections:
                s.subsections = [x for x in s.subsections if x.by_hand] + [
                    copy.copy(x) for x in guesses
                    if (s.start_page, s.start_y) <= (x.start_page, x.start_y) < (s.end_page, s.end_y)]
            return p
        b = make_backend(analyzer=chapters, part_finder=parts,
                         inspector=checks, settings_path=folder / "settings.json", library=Library.open(folder / "library.json"))
        b._corrections_dir = folder / "corrections"
        b.setOpenAfterExport(False)
        b.setSubsectionFiles(True)
        b.settings.compression = "off"                            # (quicker; the files hold the same)
        b.said, b.asked, b.done = [], [], []
        b.message.connect(b.said.append)
        b.askExisting.connect(lambda text, missing: b.asked.append((text, missing)))
        b.confirmExport.connect(lambda text: b.asked.append((text, 0)))
        b.exportFinished.connect(lambda text, ok: b.done.append((text, ok)))
        (e,) = b.add_paths([pdf])
        assert wait_until(lambda: e.has_plan and e.parts_done and e.quality_done, 30), (e.state, e.error)
        _settled(b, e)
        opened.append(route(b, e, folder))
        return opened[-1]
    return start


# ------------------------------------------------------------------- the two routes

class Desk:
    """One route to the same corrections. Each word below is one thing he wants done; `did` keeps how many
    Undo steps each took, since that is the one thing the routes may differ in."""
    def __init__(self, b, e, folder):
        self.b, self.e, self.folder, self.did = b, e, folder, []
    def undo_steps(self):
        return len(self.b._undo.get(self.e.uid, []))
    def do(self, what, *args):
        n = self.undo_steps()
        getattr(self, what)(*args)
        _settled(self.b, self.e)
        self.did.append(self.undo_steps() - n)
        return self.did[-1]
    def si(self, title):
        return next(i for i, s in enumerate(self.e.plan.sections) if s.title == title)
    def sec(self, title):
        return self.e.plan.sections[self.si(title)]
    def k(self, title, name):
        return next(k for k, x in enumerate(self.sec(title).subsections) if (x.short or x.title) == name)
    def undo(self, times):
        for _ in range(times):
            self._undo()
            _settled(self.b, self.e)
    def redo(self, times):
        for _ in range(times):
            self._redo()
            _settled(self.b, self.e)


class Old(Desk):
    """Today's screens: the chapter list and its panel (Backend), a part's panel (partView), Review (partsEditor)."""

    def need(self, kind, page, title=""):
        return next(r["needIndex"] for r in self.b._needs.rows if r["kind"] == kind and r["page"] == page and title in r["title"])
    def answer(self, kind, page, yes):
        self.b.answerNeed(self.need(kind, page), yes)
    def start_by_keys(self, title, by):
        """Left / Right on the chapter, then Looks right."""
        self.b.selectSection(self.si(title))
        for _ in range(abs(by)):
            self.b.nudgeStart(1 if by > 0 else -1)
        self.b.markLooksRight()
    def start_typed(self, title, page):
        self.b.selectSection(self.si(title))
        self.b.moveStartTo(page)
        self.b.markLooksRight()
    def rename(self, title, new):
        s = self.sec(title)
        self.b.selectSection(self.si(title))
        self.b.renameSection(new, s.number or "")
    def renumber(self, title, number):
        self.b.selectSection(self.si(title))
        self.b.renameSection(title, number)
    def join_before(self, title):
        self.b.selectSection(self.si(title))
        self.b.mergeWithPrevious()
    def join_next(self, title):
        self.b.selectSection(self.si(title))
        self.b.mergeWithNext()
    def split(self, title, page, new, number):
        """All pages: "A chapter starts here" on that page; then its name, and Looks right."""
        i = self.si(title)
        self.b.pickPage(page, False, False)
        self.b.chapterStart.toggle()
        self.b.selectSection(i + 1)
        self.b.renameSection(new, number)
        self.b.markLooksRight()
    def leave_out(self, title):
        self.b.selectSection(self.si(title))
        self.b.toggleIncluded()
    def whole(self, title):
        self.b.selectSection(self.si(title))
        self.b.toggleWhole()
    def right(self, title):
        self.b.selectSection(self.si(title))
        self.b.markLooksRight()
    def turn(self, title, degrees):
        self.b.selectPage(self.sec(title).start_page)
        self.b.turnPage(degrees)
    def turn_asked(self, page, degrees):
        self.b.turnNeed(self.need("page", page), degrees)
    def page_out(self, title):
        self.b.selectPage(self.sec(title).start_page)
        self.b.leaveOutPage()
    def new_part(self, title, page, y, n):
        ed = self.b.partsVm
        ed.openFor(self.si(title))
        ed.place(page, y)
        ed.pickName(n)
        ed.close()
    def name_part(self, title, name, new):
        self.b.partView.select(self.si(title), self.k(title, name))
        self.b.partView.rename(new)
    def _line(self, title, name, do):
        ed = self.b.partsVm
        ed.openPart(self.si(title), self.k(title, name))
        do(ed)
        ed.close()
    def nudge_part(self, title, name, by):
        self._line(title, name, lambda ed: [ed.nudgeLine(1 if by > 0 else -1) for _ in range(abs(by))])
    def drag_part(self, title, name, page, y):
        self._line(title, name, lambda ed: ed.move(self.k(title, name), page, y))
    def drop_part(self, title, name):
        self._line(title, name, lambda ed: ed.remove())
    def part_out(self, title, name):
        self.b.partView.select(self.si(title), self.k(title, name))
        self.b.partView.toggleLeftOut()
    def part_right(self, title, name):
        self.b.partView.select(self.si(title), self.k(title, name))
    def _undo(self):
        self.b.undoEdit()
    def _redo(self):
        self.b.redoEdit()


class New(Desk):
    """The new working screen, by what its keys and clicks call."""

    def __init__(self, b, e, folder):
        super().__init__(b, e, folder)
        b.preview = True
        b.workVm.shown = True
    @property
    def w(self):
        return self.b.workVm
    def open(self, title, tail=None):
        rows = [r for r in self.w.rows.rows if not r["head"] and r["key"] and r["title"] == title
                and (tail is None or r["tail"] == tail)]
        assert rows, (title, [(r["key"], r["title"], r["tail"]) for r in self.w.rows.rows])
        self.w.open(rows[0]["key"])
        return self.w.front
    def chapter(self, title):
        """The chapter itself, not a question about one of its parts or pages."""
        f = self.open(title)
        assert f["kind"] == "sec" and f["boxes"]["name"] == title, f
        return f
    def part(self, title, name):
        self.chapter(title)
        parts = self.w.front["parts"]
        self.w.open(next(p["key"] for p in parts if p["name"] == name))
        f = self.w.front
        assert f["kind"] == "part" and f["boxes"]["name"] == name, f
        return f
    def answer(self, kind, page, yes):
        want = {"section": "sec", "suggestion": "missing", "part": "part", "page": "page"}[kind]
        for r in self.w.rows.rows:                 # (as he does: he presses the question in the list)
            if r["head"] or r["group"] != "need" or not r["key"]:
                continue
            self.w.open(r["key"])
            f = self.w.front
            if f["kind"] == want and f["page"] == page and f["yes" if yes else "no"]:
                (self.w.yes if yes else self.w.no)()
                return
        raise AssertionError((kind, page, [(r["key"], r["title"]) for r in self.w.rows.rows]))
    def start_by_keys(self, title, by):
        self.chapter(title)
        for _ in range(abs(by)):
            self.w.step(1 if by > 0 else -1)
        self.w.yes()
    def start_typed(self, title, page):
        self.chapter(title)
        self.w.typePage(str(page))
        self.w.yes()
    def rename(self, title, new):
        self.chapter(title)
        self.w.rename(new)
    def renumber(self, title, number):
        self.chapter(title)
        self.w.renumber(number)
    def join_before(self, title):
        self.chapter(title)
        self.w.no()
    def join_next(self, title):
        self.chapter(title)
        self.w.joinNext()
    def split(self, title, page, new, number):
        self.chapter(title)
        self.w.newChapter()
        assert self.w.front["kind"] == "new" and self.w.front["what"] == "chapter", self.w.front
        self.w.goPage(page)
        self.w.yes()
        assert self.w.front["kind"] == "sec" and self.w.front["page"] == page, self.w.front
        self.w.rename(new)
        self.w.renumber(number)
    def leave_out(self, title):
        self.chapter(title)
        self.w.leaveOut()
    def whole(self, title):
        self.chapter(title)
        self.w.keepWhole()
    def right(self, title):
        self.chapter(title)
        self.w.yes()
    def turn(self, title, degrees):
        self.chapter(title)
        self.w.turn(degrees)
    def turn_asked(self, page, degrees):
        self.open(f"Page {page}")
        self.w.extra("right" if degrees == 90 else "left")
    def page_out(self, title):
        self.chapter(title)
        self.w.leavePage()
    def new_part(self, title, page, y, n):
        self.chapter(title)
        self.w.newPart()
        assert self.w.front["kind"] == "new" and self.w.front["what"] == "part", self.w.front
        self.w.goPlace(page, y)
        self.w.nameKey(n)
    def name_part(self, title, name, new):
        self.part(title, name)
        self.w.rename(new)
    def nudge_part(self, title, name, by):
        self.part(title, name)
        for _ in range(abs(by)):
            self.w.lineStep(1 if by > 0 else -1)
        self.w.yes()
    def drag_part(self, title, name, page, y):
        self.part(title, name)
        self.w.goPlace(page, y)
        self.w.yes()
    def drop_part(self, title, name):
        self.part(title, name)
        self.w.no()
    def part_out(self, title, name):
        self.part(title, name)
        self.w.leaveOut()
    def part_right(self, title, name):
        self.part(title, name)
        self.w.yes()
    def _undo(self):
        self.w.undo()
    def _redo(self):
        self.w.redo()


# An ordinary session: (what, about what). Which of them take fewer Undo steps the new way: STEPS below.
SESSION = [
    ("answer", ("section", 11, True)),                           # Functions: yes, it starts here
    ("answer", ("part", 8, True)),                               # Relations: yes, a new part
    ("answer", ("part", 9, False)),                              # ... and no, the same part
    ("start_by_keys", ("Geometry", -2)),
    ("start_typed", ("Vectors", 24)),
    ("rename", ("Sets", "Sets and their kinds")),
    ("renumber", ("Statistics", "17")),
    ("answer", ("section", 31, False)),                          # Probability: no, it is Statistics still
    ("answer", ("suggestion", 29, True)),                        # Averages: a chapter the finder missed
    ("answer", ("suggestion", 37, False)),
    ("answer", ("page", 12, True)),
    ("answer", ("page", 32, False)),
    ("turn_asked", (21, 90)),
    ("turn", ("Geometry", 180)),
    ("page_out", ("Limits",)),
    ("split", ("Functions", 13, "Graphs", "33")),
    ("join_next", ("Functions",)),
    ("split", ("Limits", 37, "Derivatives", "10")),
    ("join_before", ("Tables",)),
    ("leave_out", ("Algebra",)),
    ("leave_out", ("Algebra",)),                                 # ... and put back
    ("leave_out", ("Derivatives",)),
    ("new_part", ("Functions", 13, gap(4), 2)),
    ("name_part", ("Vectors", "Exercises", "Sums to do")),
    ("nudge_part", ("Vectors", "Answers", 2)),
    ("drag_part", ("Sets and their kinds", "Exercises", 6, gap(2))),
    ("drop_part", ("Algebra", "Answers")),
    ("part_out", ("Algebra", "Exercises")),
    ("part_right", ("Sets and their kinds", "MCQs")),
    ("whole", ("Relations",)),
    ("right", ("Algebra",)),
    ("right", ("Relations",)),
]


# ------------------------------------------------------------------- the comparison

def _plain(o):
    return json.loads(json.dumps(o, default=str))


COUNTERS = {"edits", "exported_edits", "exported_key", "went_back", "exported_to"}   # the state's number, the desk's folder


def ticks(b, e):
    """The ticks as he sees them."""
    return {"chapters": [s.title for s in e.plan.sections if chapterticks.looked(e, s)],
            "parts": [f"{r['title']}: {p['name'] or p['n']}" for r in b._sections.rows for p in r["subsections"]
                      if p["cuts"] and p["place"] in e.parts_seen]}


def record(e):
    """What is kept of the open book for next time (keepopen), the desk's own path and the state's number out.
    The ticks of places nothing begins at any more are compared apart (`ticks`)."""
    got = json.loads(text_of({k: getattr(e, k) for k in KEPT if k not in COUNTERS}).replace(json.dumps(e.plan.pdf_path)[1:-1], "@PDF@"))
    kept = {k: v for k, v in got["~d"]}
    begins = {chapterticks.place(s) for s in e.plan.sections}
    kept["chapters_seen"] = sorted(p for p in kept["chapters_seen"] if p in begins)
    parts = {chapterticks.part_place(x.start_page, x.start_y) for s in e.plan.sections for x in s.subsections} | begins
    kept["parts_seen"] = sorted(p for p in kept["parts_seen"] if p in parts)
    return kept


def book(d):
    return _plain({"book": book_state(d.b, d.e), "ticks": ticks(d.b, d.e), "record": record(d.e),
                   "questions": [(r["kind"], r["page"], r["title"], r["why"]) for r in d.b._needs.rows]})


def differences(a, b, at=""):
    """Every place two such books (or two folders of files) differ, as "path: this | that"."""
    if type(a) is not type(b):
        return [f"{at}: {a!r} | {b!r}"]
    if isinstance(a, dict):
        out = [f"{at}/{k}: only in the {'first' if k in a else 'second'}" for k in sorted(set(a) ^ set(b), key=str)]
        return out + [x for k in a if k in b for x in differences(a[k], b[k], f"{at}/{k}")]
    if isinstance(a, list):
        out = [f"{at}: {len(a)} | {len(b)} ({a!r} | {b!r})"[:300]] if len(a) != len(b) else []
        return out + [x for i, (p, q) in enumerate(zip(a, b)) for x in differences(p, q, f"{at}[{i}]")]
    return [] if a == b else [f"{at}: {a!r} | {b!r}"]


def files(d, parts):
    """Export, and every page of every file: its print, its picture, its turn and size; the bookmarks."""
    d.b.settings.output_dir = str(d.folder / f"export {len(d.b.done)}")
    n, asked = len(d.b.done), len(d.b.asked)
    d.b.exportAs(parts)
    if len(d.b.asked) > asked:                                    # questions are still open: exported all the same
        d.b.exportNow()
    assert wait_until(lambda: len(d.b.done) > n, 30) and d.b.done[-1][1], (d.b.done[n:], d.b.said[-2:], d.b.asked[asked:])
    out = {}
    for p in sorted(x for x in Path(d.e.exported_to).rglob("*.pdf") if "Index" not in x.name):
        with pymupdf.open(p) as doc:
            out[p.relative_to(d.e.exported_to).as_posix()] = {
                "bookmarks": doc.get_toc(),
                "pages": [{"print": pg.get_text("text").split(), "turn": pg.rotation, "size": [round(x, 1) for x in pg.rect],
                           "picture": hashlib.sha256(pg.get_pixmap(dpi=40, colorspace=pymupdf.csGRAY).samples).hexdigest()[:16]}
                          for pg in doc]}
    return _plain(out)


def remembered(d):
    """What the exports wrote down for the next time this book is opened."""
    return _plain([{k: v for k, v in s.items() if k != "when"}
                   for s in corrections.load(d.e.plan.fingerprint, base=d.b._corrections_dir)["sessions"]])


def remembered_files(d):
    """Both kinds of export, and what is remembered of the book afterwards."""
    return {"chapters": files(d, False), "with parts": files(d, True), "remembered": remembered(d)}


def run(d, what, args):
    """One line of the session, and that it did something."""
    was, said = book(d), len(d.b.said)
    d.do(what, *args)
    assert book(d) != was, (type(d).__name__, what, args, "changed nothing", d.b.said[said:])


# ------------------------------------------------------------------- the comparison can fail

def test_today_against_today_is_the_same_and_each_planted_fault_is_seen(desk):
    """The measuring stick itself: no difference between two desks that did the same, and one start a page
    off, one lost tick, one part line at another height are each named, in the book and in the files."""
    a, b = desk(Old, "a"), desk(Old, "b")
    assert differences(book(a), book(b)) == []
    for what, args in SESSION:
        run(a, what, args)
        run(b, what, args)
        assert differences(book(a), book(b)) == [], (what, args)
    one, two = remembered_files(a), remembered_files(b)
    assert differences(one, two) == []
    assert len(one["chapters"]) > 7 and len(one["with parts"]) > len(one["chapters"]) + 5 and one["remembered"]

    b.b.selectSection(b.si("Algebra"))
    b.b.nudgeStart(1)                                             # a start one page off
    got = differences(book(a), book(b))
    assert any("start_page: 15 | 16" in x for x in got), got
    got = differences(files(a, False), files(b, False))
    assert any("Algebra" in x and "/pages: 2 | 1" in x for x in got), got
    b.undo(1)
    assert differences(book(a), book(b)) == []

    tick = chapterticks.place(b.sec("Algebra"))                   # a tick lost
    b.e.chapters_seen.remove(tick)
    got = differences(book(a), book(b))
    assert got and all("chapters" in x for x in got) and any(x.startswith("/ticks") for x in got), got
    b.e.chapters_seen.append(tick)
    b.b._refresh_plan()
    assert differences(book(a), book(b)) == []

    line = next(x for x in b.sec("Vectors").subsections if x.short == "Answers")
    line.start_y = gap(10)                                        # a part line at another height
    b.b._refresh_plan()
    got = differences(book(a), book(b))
    assert any("start_y" in x for x in got), got
    got = differences(files(a, True), files(b, True))
    assert any("Answers" in x and "/print" in x for x in got) and any("/picture" in x for x in got), got


# ------------------------------------------------------------------- today's screens against the new one

# Undo steps an action takes where today's way and the new way differ, on purpose: a move is a draft
# until Enter, so it is one step however many presses made it; a new part has its name in the same step.
STEPS = {"start_by_keys": 1, "nudge_part": 1, "new_part": 1}


@pytest.fixture
def no_errors(monkeypatch):
    """An error inside something Qt called is only printed: collected here, and none may be left."""
    got = []
    monkeypatch.setattr(sys, "excepthook", lambda kind, err, tb: got.append(f"{kind.__name__}: {err}"))
    yield got
    assert got == []


def test_the_same_corrections_give_the_same_book_and_the_same_files(desk, no_errors):
    old, new = desk(Old, "old"), desk(New, "new")
    first = book(old)
    assert differences(first, book(new)) == []
    for i, (what, args) in enumerate(SESSION):
        before = book_state(new.b, new.e)
        run(old, what, args)
        run(new, what, args)
        assert no_errors == [], (what, args)
        assert differences(book(old), book(new)) == [], (what, args, old.b.said[-2:], new.b.said[-2:])
        assert new.did[-1] <= max(1, old.did[-1]) or what == "split", (what, args, old.did[-1], new.did[-1])
        if what in STEPS:
            assert new.did[-1] == STEPS[what] and old.did[-1] >= 1, (what, args)
        for d in (old, new):                                      # Undo and Redo in between, each its own steps
            d.undo(d.did[-1])
        assert book_state(new.b, new.e) == before, (what, args)
        assert differences(book(old), book(new)) == [], ("Undo", what, args)
        for d in (old, new):
            d.redo(d.did[-1])
        assert differences(book(old), book(new)) == [], ("Redo", what, args)
    last = book(new)
    one, two = remembered_files(old), remembered_files(new)
    assert differences(one, two) == []
    assert len(two["chapters"]) > 7 and len(two["with parts"]) > len(two["chapters"]) + 5
    old.b.setSubsectionFiles(True)
    new.b.setSubsectionFiles(True)
    for d in (old, new):
        d.undo(sum(d.did))
        assert d.b.undoText == ""
        assert differences(first["book"], book(d)["book"]) == []
    for d in (old, new):
        d.redo(sum(d.did))
        assert d.b.redoText == ""
        assert differences(last["book"], book(d)["book"]) == []


# ------------------------------------------------------------------- a long walk with no plan in it

def random_plan(rnd, papers=False):
    """Chapters of all lengths, some beginning part-way down a page, some in doubt; parts in white gaps."""
    def make(path):
        secs, page, y = [Section(1, 2, SectionKind.FRONT_MATTER, "Front pages")], 3, 0.0
        while page <= PAGES:
            end = min(PAGES, page + rnd.randint(1, 7))
            end_y = 1.0 if end == PAGES or papers or rnd.random() < 0.7 else gap(rnd.randint(2, 9))
            n = len(secs)
            s = Section(page, end, title=f"Chapter {n}", number=str(n), source="contents", start_y=y, end_y=end_y)
            if rnd.random() < 0.4:
                s.certainty, s.why = CHECK, "Only the contents list points here."
            if papers:
                s.kind = SectionKind.SAMPLE_PAPER if n % 2 else SectionKind.MARKING_SCHEME
                s.title = f"Paper {(n + 1) // 2}" if n % 2 else f"Scheme {n // 2}"
            else:
                spots = [(p, g) for p in range(page, end + 1) for g in (0.0, gap(2), gap(5), gap(8))
                         if (page, y + 0.05) < (p, g) and (p, g + 0.05) < (end, end_y)]
                s.subsections = [_part(*at, rnd.choice(list(SubKind)), f"Part {k}", rnd.random() < 0.6)
                                 for k, at in enumerate(sorted(rnd.sample(spots, min(len(spots), rnd.randint(0, 3)))))]
            secs.append(s)
            page, y = (end + 1, 0.0) if end_y == 1.0 else (end, end_y)
        if papers:
            if len(secs) % 2 == 0:                                # the last paper has no scheme: it is alone
                secs[-1].paired_with = None
            for i in range(1, len(secs) - 1, 2):
                secs[i].paired_with, secs[i + 1].paired_with = i + 1, i
        return BookPlan(str(path), fingerprint(path), PAGES, BookMode.SAMPLE_PAPERS if papers else BookMode.TEXTBOOK, secs,
                        suggestions=[] if papers else [Suggestion(rnd.randint(3, PAGES), "Maybe", why="A heading is there."),
                                                       Suggestion(None, "Nowhere", why="Its page was not found.")])
    return make


FRONT = {"kind", "key", "what", "sign", "left", "heading", "why", "yes", "yesKey", "no", "noKey", "extra", "page", "y",
         "turn", "draft", "line", "lineMoves", "lineText", "pageText", "pageNote", "hint", "before", "near", "marks",
         "leftOut", "boxes", "names", "partsHead", "parts", "canAddPart", "partsNote"}


def _an_action(d, rnd):
    """One thing he might do on the screen as it stands, sensible or not. (what, call)"""
    w = d.w
    f, look = w.front, w.look
    keys = [r["key"] for r in w.rows.rows if r["key"] and not r["head"]] + [p["key"] for p in f["parts"]] \
        + ([c["key"] for c in look["cards"]] if f["kind"] == "look" else []) \
        + ([c["key"] for c in w.partsLook["cards"]] if f["kind"] == "parts" else [])
    key, by, page = rnd.choice(keys or [""]), rnd.choice((-1, 1)), rnd.randint(1, PAGES)
    near, card, word = max(1, min(PAGES, f["page"] + rnd.randint(-2, 2))), rnd.randint(0, 2), rnd.choice(("Sums", "MCQs", "", "??"))
    menu = [m["id"] for m in w.menu(key, near, rnd.random()) if m["id"]] if rnd.random() < 0.15 and key else []
    if menu:
        choice = rnd.choice(menu)
        return f"menu {choice}", lambda: w.menuDo(choice)
    acts = [("open", 3, lambda: w.open(key)), ("yes", 8, w.yes), ("no", 3, w.no), ("escape", 1, w.escape),
            ("openNeed", 1, w.openNeed), ("openLook", 1, w.openLook), ("goPage", 3, lambda: w.goPage(near)),
            ("goPlace", 4, lambda: w.goPlace(near, rnd.random())), ("step", 4, lambda: w.step(by)),
            ("lineStep", 2, lambda: w.lineStep(by)),
            ("typePage", 1, lambda: w.typePage(rnd.choice((str(near), str(page), "0", "999", "x", "")))),
            ("rename", 2, lambda: w.rename(word)), ("renumber", 1, lambda: w.renumber(rnd.choice(("4", "", "x", "2000")))),
            ("nameKey", 3, lambda: w.nameKey(rnd.randint(1, 9))), ("cardFocus", 1, lambda: w.cardFocus(card)),
            ("cardStep", 1, lambda: w.cardStep(by)), ("cardOpen", 1, lambda: w.cardOpen(card)),
            ("cardRename", 1, lambda: w.cardRename(card, word)), ("cardNumber", 1, lambda: w.cardNumber(card, "8")),
            ("cardPage", 1, lambda: w.cardPage(card, str(near))), ("cardNudge", 1, lambda: w.cardNudge(card, by)),
            ("lookBack", 1, w.lookBack), ("walk", 2, lambda: w.walk(by)), ("walkPart", 2, lambda: w.walkPart(by)),
            ("nextQuestion", 1, w.nextQuestion), ("newPart", 3, w.newPart), ("newChapter", 2, w.newChapter),
            ("joinNext", 1, w.joinNext), ("leaveOut", 2, w.leaveOut), ("keepWhole", 1, w.keepWhole),
            ("notLooked", 1, w.notLooked), ("turn", 1, lambda: w.turn(rnd.choice((90, -90, 180)))),
            ("leavePage", 1, w.leavePage), ("undo", 3, w.undo), ("redo", 2, w.redo),
            ("showPage", 1, lambda: w.showPage(page)), ("openParts", 1, w.openParts), ("cutFound", 1, w.cutFound),
            ("skipParts", 0.5, w.skipParts)]
    acts += [(f"extra {x['id']}", 2, lambda i=x["id"]: w.extra(i)) for x in f["extra"] if not x["id"].startswith("export")]
    if f["kind"] == "end":                                        # (there it is the blue button: it exports)
        acts = [a for a in acts if a[0] != "yes"]
    if w.canThrowAway:
        acts.append(("throwAway", 0.2, w.throwAway))
    what, _n, call = rnd.choices(acts, [a[1] for a in acts])[0]
    return what, call


def _stands_well(d, trail):
    """Whatever he did: the plan is whole, and what the screen shows is there."""
    b, e, w = d.b, d.e, d.w
    f = w.front
    assert not e.plan.check(), trail
    _each_region_once(_plan_bands(e.plan))
    assert set(f) >= FRONT, FRONT - set(f)
    assert w.needCount == len(b._needs.rows), trail
    starts = {(s.start_page, round(s.start_y, 3)): s for s in e.plan.sections}
    at = (f["page"], round(f["y"], 3))
    if f["kind"] == "end":
        assert (w.needCount, w.lookCount) == (0, 0), trail
        return
    if f["kind"] == "look":
        cards = w.look["cards"]
        assert 1 <= len(cards) <= 3 and 0 <= w.look["focus"] < len(cards), trail
        for c in cards:
            s = starts.get((c["page"], round(c["y"], 3)))
            assert s is not None and s.title == c["title"], (c, trail)
        return
    if f["kind"] == "parts":                                      # (30 Dec 2026: the parts of a chapter side by side)
        x = w.partsLook
        s = next(s for s in e.plan.sections if s is w.at.sec)
        rows = rows_of(s, e.whole_file, b._whole_pages(e))
        assert [(c["page"], c["y"], c["title"]) for c in x["cards"]] == [(r["page"], r["fromY"], r["title"]) for r in rows], trail
        assert 0 <= x["focus"] < max(1, len(rows)) and len({c["key"] for c in x["cards"]}) == len(rows), trail
        return
    assert f["kind"] in ("sec", "part", "page", "missing", "problem", "new"), (f["kind"], trail)
    assert f["kind"] == "problem" or f["kind"] == "missing" or 1 <= f["page"] <= PAGES, (f, trail)
    if f["kind"] == "sec" and not f["draft"]:
        assert at in starts and starts[at].title == f["boxes"]["name"], (f, trail)
    if f["kind"] == "part":
        assert [p["on"] for p in f["parts"]].count(True) == 1, (f, trail)
        if not f["draft"]:
            places = set(starts) | {(x.start_page, round(x.start_y, 3)) for s in e.plan.sections for x in s.subsections}
            assert at in places, (f, trail)
    on = [r["key"] for r in w.rows.rows if r["on"]]
    assert len(on) <= 1 and len({r["key"] for r in w.rows.rows if r["key"]}) == len([r for r in w.rows.rows if r["key"]]), trail


@pytest.mark.parametrize("seed, papers", [(1, False), (2, False), (3, False), (4, True), (5, False), (6, False)])
def test_a_long_walk_loses_nothing_and_undo_and_redo_go_all_the_way(desk, no_errors, monkeypatch, seed, papers):
    # A turned page's guesses are looked for again on the page itself, in Undo's copies too (nobody's change).
    # These books' guesses stand on no printed heading: they would go, and Undo could not bring them back.
    monkeypatch.setattr(turnedparts, "stale_pages", lambda *_a: [])
    rnd = random.Random(seed)
    d = desk(New, "walk", plan=random_plan(rnd, papers))
    b, e, w = d.b, d.e, d.w
    first, did, changed = book_state(b, e), [], 0
    w.openNeed()
    for n in range(200):
        was = book_state(b, e)
        what, call = _an_action(d, rnd)
        did.append(f"{n} {w.front['kind']}{'*' if w.front['draft'] else ''} {what}")
        call()
        assert no_errors == [], did[-6:]
        _settled(b, e)
        now = book_state(b, e)
        changed += now != was
        if w.front["draft"] and what in ("goPage", "goPlace", "step", "lineStep", "typePage"):
            assert now == was, ("a draft changed the book", did[-6:])
        _stands_well(d, did[-6:])
    assert changed > 25, did
    while b.redoText:
        w.redo()
        _settled(b, e)
    last = book_state(b, e)
    steps = d.undo_steps()
    for _ in range(steps):
        w.undo()
        if w.front["draft"]:
            w.escape()
        _settled(b, e)
        _stands_well(d, "Undo")
    while b.undoText:                                             # (an Undo that only dropped a draft)
        n = d.undo_steps()
        w.undo()
        _settled(b, e)
        assert d.undo_steps() < n
    assert differences(_plain(first), _plain(book_state(b, e))) == []
    for _ in range(steps):
        w.redo()
        _settled(b, e)
        _stands_well(d, "Redo")
    assert b.redoText == "" and differences(_plain(last), _plain(book_state(b, e))) == []
