"""app.workPages (ui/workpages.py): what All pages and Bad pages show in the new screens, and what a press there does.

Every edit must be one of today's: exactly one Undo step, the same after Undo and Redo, on the page he sees and on
no other, and nothing at all while the book is exported, or when the list changed behind his back. A real Backend
and a made-up book of three chapters of four pages; nothing on the screen, nothing of his is read."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import copy  # noqa: E402
import types  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QUrl  # noqa: E402

from splitplus.models import Certainty, FixKind, PageFix, SubKind, SubSection  # noqa: E402
from splitplus.pageedits import Source  # noqa: E402
from splitplus.quality.book import NeedsYou, RescanItem  # noqa: E402
from splitplus.ui import workrows  # noqa: E402
from splitplus.ui.books import BookEntry  # noqa: E402
from splitplus.ui.pagesteps import LEFT_OUT_BY_YOU, TURNED_BY_YOU  # noqa: E402
from splitplus.ui.workpages import GONE, ONE_ONLY, OTHER_BOOK, PagesWork  # noqa: E402
from tests.test_page_fix_ui import _rescan  # noqa: E402
from tests.test_ui_wiring import TITLES, _sure_book, make_backend, own_appdata, qapp, wait_until  # noqa: E402,F401

ITEMS = [RescanItem(3, "3", "Text cut off at the bottom", "scan", (3,)),
         RescanItem(5, "", "Chapter's first page is missing", "missing", (5,), before=5),
         RescanItem(7, "8", "Pages out of order", "order", (6, 7), (7, 6)),
         RescanItem(11, "11", "Page scanned twice", "copy", (10, 11))]


# what stage 4's joining puts into workvm.py (WIRING4.md); used here until it is there
def _open_page(self, page):
    if self._ready():
        self._drop()
        s = workrows.holder(self.e.plan, page)
        self._show(workrows.of_section(s))


def _place_new(self, what, page, y):
    if self._ready():
        self._new_here(what == "part", page, y)


class Desk:
    def __init__(self, b, e):
        self.b, self.e = b, e
        self.vm = getattr(b, "workPagesVm", None) or PagesWork(b)
        for name, fn in (("openPage", _open_page), ("placeNew", _place_new)):
            if not hasattr(b.workVm, name):
                setattr(b.workVm, name, types.MethodType(fn, b.workVm))
        self.said, self.shown, self.files, self.orders, self.told = [], [], [], [], 0
        b.message.connect(self.said.append)
        self.vm.reveal.connect(self.shown.append)
        self.vm.pickFile.connect(lambda what, arg: self.files.append((what, arg)))
        self.vm.askOrder.connect(self.orders.append)
        self.vm.told.connect(self._told)

    def _told(self):
        self.told += 1

    def picked(self):
        return self.b.pickedPages

    def cell(self, page):
        return self.vm.cells.rows[page - 1]

    def keys(self):
        return [r["key"] for r in self.vm.bad.rows if not r["head"]]

    def row(self, key):
        return next(r for r in self.vm.bad.rows if r["key"] == key)

    def steps(self):
        return len(self.b._undo.get(self.e.uid, []))

    def book(self):
        """All an edit of a page can touch."""
        p = self.e.plan
        return ([copy.deepcopy(vars(s)) for s in p.sections], sorted((f.page, f.kind.value, f.rotate_degrees, f.applied, f.reason) for f in p.fixes),
                p.page_edits.to_dict(), [(g.title, g.page) for g in p.suggestions], [(d.page, d.why) for d in self.e.page_doubts])

    def texts(self, menu):
        return [m["text"] for m in menu]


_read = {}


def _book(b, path, titles=TITLES):
    """A book as read by Split+ itself: really read once for all these tests, then copied (4 s a test saved)."""
    if tuple(titles) not in _read:
        e = _sure_book(b, path, titles)
        assert wait_until(lambda: e.parts_done and not e.parts_running)
        _read[tuple(titles)] = copy.deepcopy(e.plan), copy.deepcopy(e.report)
        return e
    plan, report = copy.deepcopy(_read[tuple(titles)])
    e = BookEntry(path.stem, plan, quality_done=True, parts_done=True, report=report)
    b._entries.append(e)
    b._refresh_books()
    if b._book < 0:
        b.selectBook(0)
    return e


@pytest.fixture
def desk(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path / "book.pdf")
    e.report.rescan = list(ITEMS)
    e.report.fixes = []
    e.plan.fixes = [PageFix(2, FixKind.ROTATE, 180, "Upside down", True), PageFix(8, FixKind.CLEAN, 0, "Dark edge", True)]
    b._refresh_plan()
    return Desk(b, e)


def edit(d, fn, *said):
    """One edit: exactly one Undo step; Undo gives the book back, Redo the edit. The place stays as it was."""
    before, n, place = d.book(), d.steps(), (d.vm.panel, d.vm.front["page"], d.vm.at)
    fn()
    after = d.book()
    assert after != before, "nothing was changed"
    assert d.steps() == n + 1
    assert (d.vm.panel, d.vm.front["page"], d.vm.at) == place
    assert d.b.currentPage == d.vm.front["page"]
    d.b.undoEdit()
    assert d.book() == before
    d.b.redoEdit()
    assert d.book() == after
    assert (d.vm.panel, d.vm.front["page"], d.vm.at) == place
    return after


# ---- what the grid shows -----------------------------------------------------------------------------------------
def test_the_grid_shows_what_begins_and_what_was_done(desk):
    d, plan = desk, desk.e.plan
    plan.sections[1].start_y = plan.sections[0].end_y = 0.4            # Algebra begins part-way down page 5
    plan.sections[0].end_page = 5
    plan.sections[2].subsections = [SubSection(10, 0.3, SubKind.OBJECTIVE, "MCQs", Certainty.SURE, short="MCQs"),
                                    SubSection(12, 0.0, SubKind.ANSWERS, "Answers", Certainty.CHECK, short="Answers")]
    plan.fixes += [PageFix(4, FixKind.DROP_BLANK, 0, LEFT_OUT_BY_YOU, True), PageFix(6, FixKind.ROTATE, 90, TURNED_BY_YOU, True)]
    plan.page_edits.add_order((8, 7))
    plan.page_edits.replaced[3] = Source("scan.pdf", 1)
    plan.page_edits.inserted[11] = [Source("scan.pdf", 1), Source("scan.pdf", 2)]
    plan.page_edits.tilt[12] = 2.0
    plan.unread = [9]
    d.e.page_doubts = [NeedsYou(10, "Page is sideways, but it is not clear which way to turn it.")]
    d.b._refresh_plan()
    d.vm.show("pages")
    rows = d.vm.cells.rows
    assert [r["page"] for r in rows] == list(range(1, 13))
    assert (d.cell(1)["tag"], d.cell(1)["tagKind"], d.cell(1)["tagY"]) == ("1  Sets and Functions", "chapter", 0.0)
    assert (d.cell(5)["tag"], d.cell(5)["tagKind"], d.cell(5)["tagY"]) == ("2  Algebra Basics", "chapter", 0.4)
    assert "part-way down" in d.cell(5)["tip"]
    assert (d.cell(10)["tag"], d.cell(10)["tagKind"], d.cell(10)["tagY"]) == ("MCQs", "part", 0.3)
    assert d.cell(12)["tag"] == "Answers"
    assert [d.cell(p)["word"] for p in (2, 3, 4, 6, 7, 8, 11, 12)] == [
        "turned", "rescan", "left out", "turned", "moved", "moved", "+2 after", "straight"]
    assert d.cell(4)["leftOut"] and not d.cell(5)["leftOut"]
    assert (d.cell(9)["sign"], d.cell(10)["sign"], d.cell(1)["sign"]) == ("unread", "check", "")
    assert d.cell(10)["word"] == "sideways?"
    assert "turned 90° by you" in d.cell(6)["tip"] and "could not be read" in d.cell(9)["tip"]


def test_two_starts_on_one_page_are_both_said(desk):
    d, secs = desk, desk.e.plan.sections
    secs[1].end_page, secs[1].end_y = 5, 0.5                            # a chapter of half a page
    secs[2].start_page, secs[2].start_y = 5, 0.5
    d.b._refresh_plan()
    d.vm.show("pages")
    assert d.cell(5)["tag"] == "2  Algebra Basics  +1" and d.cell(9)["tag"] == ""
    assert "Coordinate Geometry" in d.cell(5)["tip"]


def test_upside_down_is_not_called_sideways(desk):
    d = desk
    d.e.page_doubts = [NeedsYou(7, "Page may be upside down.", PageFix(7, FixKind.ROTATE, 180, ""))]
    d.b._refresh_plan()
    d.vm.show("pages")
    assert d.cell(7)["word"] == "turn it?" and d.b.markedCount == 1
    d.vm.pickMarked()
    assert d.picked() == [7] and d.vm.front["page"] == 7 and d.shown[-1] == 7


# ---- picking -------------------------------------------------------------------------------------------------------
def test_picking_with_the_mouse_and_the_keys(desk):
    d, vm = desk, desk.vm
    d.b.selectPage(6)
    vm.show("pages")
    assert d.picked() == [6] and d.shown == [6] and vm.sayText == "Page 6"
    vm.pick(3, False, False)
    vm.pick(5, True, False)
    assert d.picked() == [3, 4, 5] and vm.sayText == "3 pages picked"
    vm.pick(9, False, True)
    assert d.picked() == [3, 4, 5, 9] and [r["page"] for r in vm.cells.rows if r["picked"]] == [3, 4, 5, 9]
    assert [r["page"] for r in vm.cells.rows if r["cur"]] == [9]
    vm.step(1, False)
    assert d.picked() == [10] and d.shown[-1] == 10
    vm.step(1, True)
    vm.step(100, True)                                                  # the last page is the last page
    assert d.picked() == [10, 11, 12]
    vm.step(-100, False)
    assert d.picked() == [1]
    vm.space()
    assert d.picked() == [] and vm.sayText == "Page 1"
    vm.space()
    assert d.picked() == [1]
    vm.pickAll()
    assert len(d.picked()) == 12
    assert vm.escape() is True and d.picked() == [1]                    # Esc: first back to one page
    assert vm.escape() is False and d.picked() == [1] and vm.panel == "pages"
    assert vm.jump(8) and d.picked() == [8] and not vm.jump(13) and d.picked() == [8]
    assert d.steps() == 0


def test_shift_with_nothing_picked_runs_from_the_page_in_front(desk):
    d = desk
    d.b.selectPage(4)
    d.vm.show("pages")
    d.b.pickNoPages()
    assert d.b._anchor == 0
    d.vm.step(2, True)
    assert d.picked() == [4, 5, 6]


def test_several_picked_stay_picked_when_it_opens_again(desk):
    d = desk
    d.vm.show("pages")
    d.vm.pick(3, False, False)
    d.vm.pick(5, True, False)
    d.vm.show("")
    d.b.selectPage(8)
    d.vm.show("pages")
    assert d.picked() == [3, 4, 5] and d.shown[-1] == 8


def test_nothing_is_told_or_built_while_closed(desk):
    d = desk
    d.b.turnPage(90)
    d.b.selectPage(4)
    d.b.turnPage(90)
    assert d.told == 0 and d.vm.cells.rows == [] and d.vm.bad.rows == []
    d.vm.show("pages")
    n = d.told
    d.b._refresh_plan()                                                 # nothing that shows is different
    assert d.told == n


# ---- the edits of All pages ------------------------------------------------------------------------------------------
def test_every_edit_of_the_grid_is_one_undo_step(desk):
    d, vm = desk, desk.vm
    vm.show("pages")
    vm.pick(3, False, False)
    vm.pick(4, True, False)
    edit(d, lambda: vm.turn(90))
    assert d.b.pageTurns == {"2": 180, "3": 90, "4": 90}
    edit(d, vm.leaveOrKeep)
    assert d.cell(3)["leftOut"] and vm.outText == "Keep them"
    vm.pick(6, False, False)
    edit(d, lambda: vm.move(1))
    assert d.e.plan.page_edits.sequence(12)[4:8] == [5, 7, 6, 8]
    vm.pick(3, False, False)
    edit(d, vm.leaveOrKeep)
    assert not d.cell(3)["leftOut"] and vm.outText == "Leave out"
    edit(d, vm.start)
    assert [s.start_page for s in d.e.plan.sections] == [1, 3, 5, 9] and d.cell(3)["tagKind"] == "chapter"
    edit(d, vm.start)                                                   # pressed again: not a start
    assert [s.start_page for s in d.e.plan.sections] == [1, 5, 9]


def test_leave_out_or_keep_with_a_mixed_pick(desk):
    d, vm = desk, desk.vm
    d.e.plan.fixes.append(PageFix(3, FixKind.DROP_BLANK, 0, "Blank page", True))
    d.b._refresh_plan()
    vm.show("pages")
    vm.pick(3, False, False)
    vm.pick(5, True, False)
    assert vm.outText == "Leave out"
    vm.leaveOrKeep()                                                    # one of the three is in the files: all go out
    assert [p for p in range(1, 13) if d.cell(p)["leftOut"]] == [3, 4, 5]
    vm.leaveOrKeep()                                                    # all out: all come back
    assert [p for p in range(1, 13) if d.cell(p)["leftOut"]] == []
    assert d.steps() == 2


def test_an_edit_lands_on_the_page_he_sees(desk):
    """The working screen behind may pick its own chapter's page after every change: never the next edit's page."""
    d, vm = desk, desk.vm
    vm.show("pages")
    vm.pick(7, False, False)
    d.b._page = 1                                                       # knocked, as a screen behind can do it
    vm.move(-1)
    assert d.e.plan.page_edits.sequence(12)[4:7] == [5, 7, 6]
    vm.space()                                                          # none picked: the page in front is meant
    assert d.picked() == []
    d.b._page = 1
    vm.turn(90)
    assert d.b.pageTurns == {"2": 180, "7": 90}


def test_the_screen_behind_does_not_take_the_page_away(desk):
    d, vm = desk, desk.vm
    d.b.preview = True
    d.b.workVm.shown = True
    vm.show("pages")
    vm.pick(7, False, False)
    vm.turn(90)
    vm.move(-1)
    vm.straighten()
    assert d.b.pageTurns == {"2": 180, "7": 90} and d.b.currentPage == 7
    assert d.e.plan.page_edits.sequence(12)[4:7] == [5, 7, 6] and vm.front["page"] == 7


def test_what_is_for_one_page_is_refused_for_several(desk):
    d, vm = desk, desk.vm
    asked = []
    d.b.straightenAsked.connect(lambda *a: asked.append(a))
    vm.show("pages")
    vm.pick(2, False, False)
    vm.pick(4, True, False)
    before = d.book()
    for what in (lambda: vm.move(1), vm.straighten, vm.part, vm.start):
        n = len(d.said)
        what()
        assert len(d.said) == n + 1, "said once, and only once"
    assert d.book() == before and d.steps() == 0 and asked == [] and d.picked() == [2, 3, 4]
    vm.pick(4, False, False)
    vm.straighten()
    assert asked[-1][0] == 4


def test_nothing_changes_while_exporting_and_it_is_said_once(desk, tmp_path):
    d, vm = desk, desk.vm
    vm.show("pages")
    before = d.book()
    d.b._export_uid = d.e.uid
    try:
        for what in (lambda: vm.turn(90), vm.leaveOrKeep, vm.start, lambda: vm.move(1), vm.straighten):
            n = len(d.said)
            what()
            assert len(d.said) == n + 1 and "exported" in d.said[-1]
        vm.show("bad")
        for key in d.keys():
            n = len(d.said)
            vm.rowDo(key)
            assert len(d.said) == n + 1 and "exported" in d.said[-1], key
        for what in ("pg:replace", "pg:insert", "pg:right", "pg:out"):
            vm.menu(4, "bad")
            n = len(d.said)
            vm.menuDo(what)
            assert len(d.said) == n + 1, what
    finally:
        d.b._export_uid = 0
    assert d.book() == before and d.steps() == 0 and d.files == [] and d.orders == []


# ---- Bad pages --------------------------------------------------------------------------------------------------------
def test_the_three_lists(desk):
    d, vm = desk, desk.vm
    d.e.plan.fixes += [PageFix(6, FixKind.ROTATE, 90, TURNED_BY_YOU, True), PageFix(12, FixKind.DROP_BLANK, 0, LEFT_OUT_BY_YOU, True)]
    d.e.plan.unread = [3]
    d.b._refresh_plan()
    vm.show("bad")
    assert [(r["list"], r["text"]) for r in vm.bad.rows if r["head"]] == [
        (1, "Better to scan again (4)"), (2, "Fixed by Split+ (2)"), (3, "Changed by you (2)")]
    assert (vm.againCount, vm.fixedCount, vm.mineCount) == (4, 2, 2)
    assert [d.row(f"again:{i}")["button"] for i in range(4)] == ["Use a rescan", "Put the pages in", "Put in order", "Leave the copy out"]
    assert [d.row(f"again:{i}")["st"] for i in range(4)] == ["unread", "check", "check", "check"]
    assert d.row("again:0")["sub"] == "printed page 3" and d.row("again:1")["sub"] == ""
    fix = d.row("fix:2:rotate:0")
    assert (fix["st"], fix["button"], fix["back"], fix["done"]) == ("seen", "", "Take back", True)
    assert vm.at == "again:0" and d.row("again:0")["on"] and vm.front["head"] == "Page 3" and vm.front["where"] == "in chapter 1"
    vm.rowStep(1)
    assert vm.front["head"] == "Something is missing before page 5" and vm.front["where"] == "" and d.b.currentPage == 5
    vm.showList(3)
    assert vm.at == "fix:6:rotate:0" and vm.front["page"] == 6
    assert vm.nextList(1) is False and vm.nextList(-1) and vm.at == "fix:2:rotate:0"
    vm.rowStep(100)
    assert vm.at == "fix:12:drop_blank:0" and vm.front["leftOut"] and vm.outText == "Keep it"
    assert vm.checksNote == ""
    vm.rowBack(vm.at)
    assert not vm.front["leftOut"] and vm.front["button"] == "Do it again" and d.row(vm.at)["st"] == "new"


def test_the_checks_running_or_not_finished_is_said(desk):
    d, vm = desk, desk.vm
    d.e.quality_running = True
    vm.show("pages")
    assert vm.checksNote.startswith("Page checks are still running")
    d.e.quality_running, d.e.quality_done = False, False
    vm.show("bad")
    assert vm.checksNote.startswith("The page checks did not finish")


def test_a_rescan_for_a_page(desk, tmp_path):
    d, vm = desk, desk.vm
    vm.show("bad")
    vm.rowDo("again:0")
    assert d.files == [("row", 0)] and d.steps() == 0
    edit(d, lambda: vm.filePicked("row", 0, QUrl.fromLocalFile(str(_rescan(tmp_path)))))
    row = d.row("again:0")
    assert row["done"] and row["st"] == "seen" and row["back"] == "Take back" and row["button"] == "" and "rescan.pdf" in row["text"]
    assert vm.front["hasRescan"]
    edit(d, lambda: vm.rowBack("again:0"))
    assert not d.row("again:0")["done"] and d.e.plan.page_edits.empty


def test_missing_pages_put_in(desk, tmp_path):
    d, vm = desk, desk.vm
    vm.show("bad")
    vm.rowDo("again:1")
    assert d.files == [("row", 1)]
    vm.rowAt("again:1")
    edit(d, lambda: vm.filePicked("row", 1, QUrl.fromLocalFile(str(_rescan(tmp_path, pages=2)))))
    assert len(d.e.plan.page_edits.before[5]) == 2
    edit(d, lambda: vm.rowDo("again:1"))                                # done: its one button is "Take back"
    assert d.e.plan.page_edits.empty


def test_missing_pages_with_no_known_place_have_no_button(desk):
    d, vm = desk, desk.vm
    d.e.report.rescan = [RescanItem(4, "", "Printed pages 5-6 are missing", "missing", (4,))]
    d.b._refresh_plan()
    vm.show("bad")
    assert d.row("again:0")["button"] == "" and "All pages" in d.row("again:0")["sub"]
    vm.rowDo("again:0")
    assert d.files == [] and "All pages" in d.said[-1]


def test_pages_put_in_order_after_a_look(desk):
    d, vm = desk, desk.vm
    vm.show("bad")
    vm.rowDo("again:2")
    assert d.orders == [2] and d.steps() == 0
    got = vm.orderOf(2)
    assert [(x["page"], x["moved"]) for x in got] == [(7, True), (6, True)] and set(got[0]) == {"page", "printed", "moved"}
    edit(d, lambda: vm.orderYes(2))
    assert d.e.plan.page_edits.orders == [(7, 6)] and d.row("again:2")["done"]
    edit(d, lambda: vm.rowBack("again:2"))
    assert d.e.plan.page_edits.empty


def test_an_order_across_two_chapters_opens_no_box(desk):
    d, vm = desk, desk.vm
    d.e.report.rescan = [RescanItem(4, "5", "Pages out of order", "order", (4, 5), (5, 4))]
    d.b._refresh_plan()
    vm.show("bad")
    vm.rowDo("again:0")
    assert d.orders == [] and "only inside its own chapter" in d.said[-1] and len(d.said) == 1 and d.steps() == 0


def test_the_copy_left_out(desk):
    d, vm = desk, desk.vm
    vm.show("bad")
    vm.rowAt("again:3")
    edit(d, lambda: vm.rowDo("again:3"))
    assert d.row("again:3")["done"] and [f.page for f in d.e.plan.fixes if f.kind == FixKind.DROP_BLANK] == [11]
    edit(d, lambda: vm.rowBack("again:3"))
    assert not d.row("again:3")["done"]


def test_a_fix_taken_back_and_made_again(desk):
    d, vm = desk, desk.vm
    vm.show("bad")
    vm.rowAt("fix:2:rotate:0")
    edit(d, lambda: vm.rowBack("fix:2:rotate:0"))
    row = d.row("fix:2:rotate:0")
    assert d.b.pageTurns == {} and (row["st"], row["button"], row["back"]) == ("new", "Fix it again", "")
    n = d.steps()
    vm.rowBack("fix:2:rotate:0")                                        # Del held a little long: not made again by it
    assert d.steps() == n and d.b.pageTurns == {}
    edit(d, lambda: vm.rowDo("fix:2:rotate:0"))
    assert d.b.pageTurns == {"2": 180}


def test_buttons_under_the_page_act_on_it_alone(desk):
    d, vm = desk, desk.vm
    vm.show("pages")
    vm.pickAll()                                                        # picked in the grid, then Bad pages opened
    vm.show("bad")
    vm.rowAt("fix:8:clean:0")
    edit(d, lambda: vm.turn(90))
    assert d.b.pageTurns == {"2": 180, "8": 90}
    edit(d, vm.leaveOrKeep)
    assert [f.page for f in d.e.plan.fixes if f.kind == FixKind.DROP_BLANK] == [8]
    assert vm.mineCount == 2 and vm.at == "fix:8:clean:0"
    d.b.pickAllPages()                                                  # picked by anything else meanwhile: not seen here
    vm.turn(90)
    assert d.b.pageTurns == {"2": 180, "8": 180}


# ---- the list changes behind his back -----------------------------------------------------------------------------------
def test_a_row_that_went_does_nothing(desk):
    d, vm = desk, desk.vm
    vm.show("bad")
    before = d.book()
    vm.rowDo("again:9")
    assert d.said[-1] == GONE
    d.e.plan.fixes[:] = [f for f in d.e.plan.fixes if f.page != 2]     # gone, and nothing was told yet
    d.b._fixes  # (the rows shown are still the old ones)
    before = d.book()
    vm.rowBack("fix:2:rotate:0")
    assert d.said[-1] == GONE and d.book() == before and d.steps() == 0


def test_a_row_that_now_means_another_page_does_nothing(desk):
    """The checks answered again and row 3 is another page's: his press was for the one he saw."""
    d, vm = desk, desk.vm
    vm.show("bad")
    before = d.book()
    d.e.report.rescan = [ITEMS[0], ITEMS[1], ITEMS[2], RescanItem(4, "4", "Page scanned twice", "copy", (3, 4))]
    vm.rowDo("again:3")
    assert d.said[-1] == GONE and d.book() == before and d.steps() == 0


def test_an_order_changed_while_the_box_was_open(desk):
    d, vm = desk, desk.vm
    vm.show("bad")
    vm.rowDo("again:2")
    d.e.report.rescan[2] = RescanItem(3, "", "Pages out of order", "order", (2, 3), (3, 2))
    vm.orderYes(2)
    assert d.said[-1] == GONE and d.e.plan.page_edits.empty and d.steps() == 0


def test_a_scan_picked_for_another_book_is_not_used(desk, tmp_path):
    d, vm = desk, desk.vm
    scan = QUrl.fromLocalFile(str(_rescan(tmp_path)))
    vm.show("pages")
    vm.menu(3, "pages")
    vm.menuDo("pg:replace")
    assert d.files == [("replace", 3)]
    other = _book(d.b, tmp_path / "other.pdf", ["Light", "Sound", "Heat"])
    d.b.selectBook(1)
    assert d.b._entry() is other
    vm.filePicked("replace", 3, scan)
    assert d.said[-1] == OTHER_BOOK
    assert other.plan.page_edits.empty and d.e.plan.page_edits.empty
    d.b.selectBook(0)
    vm.show("bad")
    vm.rowDo("again:2")                                                 # the same for the box with the order
    other.report.rescan = list(ITEMS)
    d.b.selectBook(1)
    vm.orderYes(2)
    assert d.said[-1] == GONE and other.plan.page_edits.empty
    d.b.selectBook(0)
    vm.rowDo("again:0")
    d.e.report.rescan[0] = RescanItem(9, "9", "Blurred", "scan", (9,))
    vm.filePicked("row", 0, scan)
    assert d.said[-1] == GONE and d.e.plan.page_edits.empty


def test_another_book_with_a_place_open(desk, tmp_path):
    d, vm = desk, desk.vm
    vm.show("pages")
    vm.pick(3, False, False)
    vm.pick(4, True, False)
    other = _book(d.b, tmp_path / "other.pdf", ["Light", "Sound"])
    d.b.selectBook(1)
    assert [r["page"] for r in vm.cells.rows] == list(range(1, 9)) and d.picked() == []
    assert vm.front["page"] == 1 and vm.cells.rows[0]["tag"] == "1  Light" and vm.sayText.startswith("Page 1")
    before = d.book()
    vm.turn(90)
    assert d.book() == before and [f.page for f in other.plan.fixes if f.reason == TURNED_BY_YOU] == [1]
    d.b.selectBook(-1)
    assert vm.cells.rows == [] and vm.sayText == "" and vm.front["page"] == 0
    vm.show("bad")
    assert vm.bad.rows == [] and vm.at == ""
    vm.turn(90)
    vm.leaveOrKeep()
    vm.step(1, False)
    vm.openChapter()


# ---- menus ---------------------------------------------------------------------------------------------------------------
def test_the_menu_of_one_page_and_of_three(desk):
    d, vm = desk, desk.vm
    vm.show("pages")
    one = vm.menu(6, "pages")
    assert d.picked() == [6], "a page that is not picked is picked first"
    assert d.texts(one) == [
        "A new chapter begins here", "A part begins here", "", "Turn right", "Turn left", "Turn upside down", "Leave the page out", "",
        "Straighten by hand", "Use a rescan instead", "Put a rescanned page in after it", "Move earlier", "Move later", "",
        "Show it with its chapter", "Enlarge", "Open its chapter", "", "Pick all pages", "Pick the ones that look sideways", "Pick only this one", "", "Undo", "Redo"]
    off = [m["text"] for m in one if m["text"] and not m["on"]]
    assert off == ["Pick the ones that look sideways", "Pick only this one", "Undo", "Redo"]
    vm.pick(8, True, False)
    many = vm.menu(7, "pages")
    assert d.picked() == [6, 7, 8] and vm.front["page"] == 7
    assert "Turn right (3 pages)" in d.texts(many) and "Leave out (3 pages)" in d.texts(many)
    grey = [m for m in many if m["keys"] == ONE_ONLY]
    assert len(grey) == 10 and not any(m["on"] for m in grey)
    vm.menuDo("pg:over")
    assert d.b.pageTurns == {"2": 180, "6": 180, "7": 180, "8": 180} and d.steps() == 1
    beside = vm.menu(0, "pages")
    assert d.texts(beside)[:2] == ["Pick all pages", "Pick the ones that look sideways"] and "Undo turn 3 pages upside down" in d.texts(beside)
    vm.menuDo("pg:undo")
    assert d.b.pageTurns == {"2": 180}
    vm.menu(7, "pages")
    vm.menuDo("pg:one")
    assert d.picked() == [7]
    assert "Not a chapter start" in d.texts(vm.menu(5, "pages"))


def test_a_menu_elsewhere_is_about_its_own_page(desk):
    """Pages still picked in All pages have no part in it."""
    d, vm = desk, desk.vm
    vm.show("pages")
    vm.pick(9, False, False)
    vm.pick(12, True, False)
    vm.show("")
    got = vm.menu(4, "page")
    assert "Show in all pages" in d.texts(got) and "Pick all pages" not in d.texts(got) and ONE_ONLY not in [m["keys"] for m in got]
    assert got[0]["on"]
    for what, seen in (("pg:right", lambda: d.b.pageTurns == {"2": 180, "4": 90}),
                       ("pg:out", lambda: [f.page for f in d.e.plan.fixes if f.kind == FixKind.DROP_BLANK] == [4]),
                       ("pg:earlier", lambda: d.e.plan.page_edits.sequence(12)[2:4] == [4, 3])):
        n = d.steps()
        vm.menu(4, "page")
        vm.menuDo(what)
        assert seen() and d.steps() == n + 1 and d.picked() == [9, 10, 11, 12], what
    vm.menu(4, "page")
    vm.menuDo("pg:out")
    n = d.steps()
    vm.menu(4, "page")
    vm.menuDo("pg:start")
    assert [s.start_page for s in d.e.plan.sections] in ([1, 5, 9],), "page 4 was moved: no chapter can begin there, and he is told"
    assert d.steps() == n and "another order" in d.said[-1]
    vm.menu(3, "nowhere")
    vm.menuDo("pg:replace")
    assert d.files == [("replace", 3)]


def test_in_the_working_screen_the_new_start_is_its_own(desk):
    d, vm, work = desk, desk.vm, desk.b.workVm
    d.b.preview = True
    work.shown = True
    vm.menu(3, "page")
    vm.menuDo("pg:start")
    assert [s.start_page for s in d.e.plan.sections] == [1, 3, 5, 9] and d.steps() == 1
    vm.menu(7, "page")
    vm.menuDo("pg:right")
    assert d.b.pageTurns == {"2": 180, "7": 90} and d.said[-1] == "Page 7 is turned. Ctrl+Z puts it back."
    vm.menu(7, "page")
    vm.menuDo("pg:undo")
    assert d.b.pageTurns == {"2": 180}


def test_a_rows_menu_is_about_that_row(desk):
    d, vm = desk, desk.vm
    vm.show("bad")
    assert vm.at == "again:0"
    got = vm.rowMenu("fix:8:clean:0")
    assert d.texts(got)[:2] == ["Take back", ""] and vm.at == "again:0"
    vm.menuDo("pg:back")
    assert not d.row("fix:8:clean:0")["done"] and d.row("fix:2:rotate:0")["done"] and vm.at == "fix:8:clean:0"
    got = vm.rowMenu("again:3")
    assert d.texts(got)[0] == "Leave the copy out"
    vm.menuDo("pg:left")
    assert d.b.pageTurns == {"2": 180, "11": 270} and vm.front["page"] == 11
    assert vm.rowMenu("again:77") == [] and vm.menu(99, "pages") == []
    vm.menuDo("pg:left")
    assert d.steps() == 2


def test_the_rescan_comes_off_where_there_is_one(desk, tmp_path):
    d, vm = desk, desk.vm
    vm.show("pages")
    vm.menu(6, "pages")
    vm.menuDo("pg:insert")
    vm.filePicked("insert", 6, QUrl.fromLocalFile(str(_rescan(tmp_path))))
    assert list(d.e.plan.page_edits.inserted) == [6] and d.cell(6)["word"] == "+1 after"
    assert "Take the rescan off" not in d.texts(vm.menu(7, "pages")) and "Take the rescan off" in d.texts(vm.menu(6, "pages"))
    edit(d, lambda: vm.menuDo("pg:off"))
    assert d.e.plan.page_edits.empty


# ---- out of here ----------------------------------------------------------------------------------------------------------
def test_open_its_chapter_and_a_part_begins_here(desk):
    d, vm, work = desk, desk.vm, desk.b.workVm
    d.b.preview = True
    work.shown = True
    vm.show("pages")
    vm.pick(7, False, False)
    vm.openChapter()
    assert vm.panel == "" and work.front["page"] == 5
    d.b.selectPage(7)
    vm.show("pages")
    vm.part()
    assert work.front["kind"] == "new" and work.front["what"] == "part" and work.front["page"] == 7 and d.steps() == 0


def test_a_long_book_is_picked_through_quickly(desk):
    """5000 pages: a held arrow must not fall behind."""
    import time
    d, vm = desk, desk.vm
    d.e.plan.page_count = 5000
    d.e.plan.sections[-1].end_page = 5000
    d.b._refresh_plan()
    vm.show("pages")
    since = time.perf_counter()
    for _ in range(20):
        vm.step(1, False)
    each = (time.perf_counter() - since) / 20
    assert vm.front["page"] == d.picked()[0] and each < 0.25, f"{each * 1000:.0f} ms a press"
    print(f"{each * 1000:.0f} ms a press")
