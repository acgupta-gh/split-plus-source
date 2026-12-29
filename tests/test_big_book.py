"""Faults found by working through a 638-page book in the new screens, start to export (29 Dec 2026).

1. Turning a page while standing at a part on it: the part goes (its heading cannot be read that way), and the
   screen jumped to the chapter's first page. A second R then turned THAT page, on the working screen and in the table.
2. Ctrl+Z in the name box of a chapter just made left the cursor in the box, by then another chapter's:
   the next key of the screen was typed into that chapter's name.
3. Undo of a change made in All pages went to the place of an older change that had been undone.
4. A notice lay over the entries of a menu.
5. The window stood still for seconds after a book was added: the thread that reads gave way too seldom."""
import copy
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402

from splitplus.models import BookPlan, FixKind, Section  # noqa: E402
from splitplus.ui import turnedparts  # noqa: E402
from tests.test_redo import _settled  # noqa: E402
from tests.test_still_works_files import make_pdf  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp, wait_until  # noqa: E402,F401
from tests.test_work_same_as_before import desk  # noqa: E402,F401
from tests.test_work_window import B, CTRL, K, Window, problems  # noqa: E402,F401

PAGE = 24            # "Vectors" (pages 23 to 26): its part "MCQs" begins part-way down this page


class Route:
    def __init__(self, b, e, folder):
        self.b, self.e, self.w, self.t = b, e, b.work, b.workTable
        self.w.shown = True

    def part(self):
        return next((x for s in self.e.plan.sections for x in s.subsections if x.start_page == PAGE), None)

    def turned(self):
        out = {}
        for f in self.e.plan.fixes:
            if f.kind == FixKind.ROTATE and f.applied and f.page != 34:       # (34: the page checks' own)
                out[f.page] = (out.get(f.page, 0) + f.rotate_degrees) % 360
        return {p: d for p, d in out.items() if d}

    def settle(self):
        _settled(self.b, self.e)
        assert wait_until(lambda: not self.e.turns_checking, 20)


@pytest.fixture
def book(desk, monkeypatch):  # noqa: F811
    """The made-up book; the part heading on PAGE can be read only while the page is upright."""
    kept = []

    def merge(plan, pages, failed=frozenset()):
        if PAGE not in set(pages) | set(failed):
            return []
        s = next(s for s in plan.sections if s.start_page <= PAGE <= s.end_page)
        there = [x for x in s.subsections if x.start_page == PAGE and not x.by_hand]
        if turnedparts.turns_of(plan).get(PAGE) and there:
            kept[:] = there
            s.subsections = [x for x in s.subsections if x not in there]
            return [PAGE]
        if not turnedparts.turns_of(plan).get(PAGE) and not there and kept:
            s.subsections = sorted([*s.subsections, copy.copy(kept[0])], key=lambda x: (x.start_page, x.start_y))
            return [PAGE]
        return []
    monkeypatch.setattr(turnedparts, "merge", merge)
    return desk(Route, "a")


# ------------------------------------------------------------------- 1: the turned page stays in front

def test_a_page_turned_at_a_part_stays_in_front_and_is_the_one_turned_next(book):
    d, w = book, book.w
    x = d.part()
    w.openPlace("part", PAGE, x.start_y)
    assert (w.front["kind"], w.front["page"]) == ("part", PAGE)
    w.turn(90)
    d.settle()
    assert d.part() is None and d.turned() == {PAGE: 90}
    assert (w.front["kind"], w.front["page"]) == ("page", PAGE)
    assert f"Page {PAGE}" in w.front["heading"] and "MCQs" in w.front["why"] and w.front["left"] == ""
    w.turn(90)                                               # R again: the same page
    d.settle()
    assert d.turned() == {PAGE: 180} and w.front["page"] == PAGE
    w.turn(90)
    w.turn(90)                                               # upright again: its part is back, and in front
    d.settle()
    assert d.turned() == {} and d.part() is not None
    assert (w.front["kind"], w.front["page"]) == ("part", PAGE)


def test_undo_of_that_turn_brings_him_back_to_the_part(book):
    d, w = book, book.w
    w.openPlace("part", PAGE, d.part().start_y)
    w.turn(90)
    d.settle()
    w.undo()
    d.settle()
    assert d.turned() == {} and (w.front["kind"], w.front["page"]) == ("part", PAGE)
    w.redo()
    d.settle()
    assert d.turned() == {PAGE: 90} and (w.front["kind"], w.front["page"]) == ("page", PAGE)


@pytest.mark.parametrize("way", ["yes", "escape", "walk", "goPage"])
def test_from_the_turned_page_he_goes_on(book, way):
    d, w = book, book.w
    w.openPlace("part", PAGE, d.part().start_y)
    w.turn(90)
    d.settle()
    w.no()                                                   # nothing is asked: Delete does nothing
    w.leaveOut(), w.leaveOut()                               # L is about this page, out and back
    assert w.front["page"] == PAGE and d.turned() == {PAGE: 90}
    steps = len(d.b._undo[d.e.uid])
    {"yes": w.yes, "escape": w.escape, "walk": lambda: w.walk(1), "goPage": lambda: w.goPage(23)}[way]()
    assert (w.front["kind"], w.front["page"]) == ("sec", 27 if way == "walk" else 23)
    assert len(d.b._undo[d.e.uid]) == steps                  # (going on changes nothing)


def test_a_part_he_takes_out_himself_is_not_said_to_be_unreadable(book):
    d, w = book, book.w
    w.openPlace("part", PAGE, d.part().start_y)
    w.no()                                                   # "Not a part, join it"
    d.settle()
    assert d.part() is None and w.front["kind"] != "page" and d.turned() == {}


def test_the_table_turns_the_same_page_again_too(book):
    d, t = book, book.t
    t.shown = True
    t.openAt("part", PAGE, d.part().start_y)
    assert (t.now.kind, t.now.page) == ("part", PAGE)
    t.turn(90)
    d.settle()
    assert t.page["page"] == PAGE and not t.page["line"] and "MCQs" in t.page["hint"]
    assert not any(n["canPress"] for n in t.page["near"])
    t.turn(90)
    d.settle()
    assert d.turned() == {PAGE: 180} and t.page["page"] == PAGE
    before = [(s.start_page, s.end_page) for s in d.e.plan.sections]
    t.draftPage(PAGE)                                        # a press on that page is no move of the chapter
    assert t.draft is None and [(s.start_page, s.end_page) for s in d.e.plan.sections] == before
    t.undo()
    t.undo()
    d.settle()
    assert d.turned() == {} and (t.now.kind, t.now.page, t.page["page"]) == ("part", PAGE, PAGE)


def test_another_row_of_the_table_shows_its_own_page(book):
    d, t = book, book.t
    t.shown = True
    t.openAt("part", PAGE, d.part().start_y)
    t.turn(90)
    d.settle()
    t.walk(1)
    assert t.now.page == 27 and t.page["page"] == 27
    t.walk(-1)
    assert t.now.page == 23 and t.page["page"] == 23
    t.turn(90)
    d.settle()
    assert d.turned() == {PAGE: 90, 23: 90}


# ------------------------------------------------------------------- 3: Undo goes to the change it undoes

@pytest.mark.parametrize("where", ["w", "t"])
def test_undo_of_a_change_made_elsewhere_does_not_go_to_an_older_one(book, where):
    d = book
    v = getattr(d, where)
    v.shown = True
    at = (lambda: (v.front["kind"], v.front["page"])) if where == "w" else (lambda: (v.now.kind, v.now.page))
    (v.openPlace if where == "w" else v.openAt)("part", 29, 0.0)
    v.turn(90)
    v.undo()                                                 # an older change, here, taken back
    d.settle()
    d.b.selectSection(4)
    d.b.renameSection("Another name", "")                     # and a new one made in another place
    v.undo()
    d.settle()
    assert d.e.plan.sections[4].title != "Another name"
    assert at() == ("sec", d.e.plan.sections[4].start_page)


# ------------------------------------------------------------------- 5: the reading thread gives way often

@pytest.mark.parametrize("fails", [False, True])
def test_the_reading_gives_way_to_the_window_while_chapters_are_found_and_only_then(make_backend, tmp_path, fails):  # noqa: F811
    usual, seen = sys.getswitchinterval(), []

    def finder(path, options, progress, cancel):
        seen.append(sys.getswitchinterval())
        if fails:
            raise RuntimeError("made to fail")
        return BookPlan(path, "", 12, sections=[Section(1, 12, title="ABC", number="1")])
    b = make_backend(analyzer=finder, inspector=None, part_finder=lambda path, plan, *_a: seen.append(sys.getswitchinterval()) or plan)
    (e,) = b.add_paths([make_pdf(tmp_path / "ABC.pdf")])
    assert wait_until(lambda: e.error or e.parts_done, 20)
    assert seen[0] <= 0.001 and sys.getswitchinterval() == usual
    assert seen[1:] == ([] if fails else [usual])


def test_two_books_read_at_once_the_usual_turn_comes_back_after_the_last():
    from splitplus.ui.giveway import giving_way
    usual = sys.getswitchinterval()
    with giving_way():
        with giving_way():
            pass
        assert sys.getswitchinterval() <= 0.001
    assert sys.getswitchinterval() == usual


# ------------------------------------------------------------------- 2 and 4: in the window

@pytest.fixture(scope="module")
def window(tmp_path_factory, problems):  # noqa: F811
    env = pytest.MonkeyPatch()
    tmp = tmp_path_factory.mktemp("big")
    env.setenv("LOCALAPPDATA", str(tmp / "appdata"))
    w = Window(tmp)
    yield w
    w.shut()
    env.undo()


def _names(w):
    return [s.title for s in w.e.plan.sections]


@pytest.mark.parametrize("box", [K.Key_F2, "new"])
def test_after_undo_in_a_name_box_the_keys_are_the_screens_again(window, box):
    w = window
    w.add()
    w.b.work.openPlace("chapter", 7, 0.0)
    if box == "new":
        w.key(K.Key_C)                                       # a new chapter begins on the next page: its name is asked
        w.fresh_enter()
        w.key(K.Key_Return)
    else:
        w.b.selectSection(1)
        w.b.renameSection("Renamed", "2")
        w.key(box)
    assert w.win.activeFocusItem().objectName() == "workName"
    w.key(K.Key_Z, CTRL)
    names = _names(w)
    assert w.win.activeFocusItem().objectName() == "workView"
    w.key(K.Key_G)                                           # All pages, not a letter in a name
    assert w.get("workView").property("panel") == "pages"
    w.key(K.Key_G)
    assert _names(w) == names and "Renamed" not in names


def test_undo_in_a_box_of_the_table_gives_the_keys_back(window):
    w = window
    w.add()
    w.b.selectSection(1)
    w.b.renameSection("Renamed", "2")
    w.key(K.Key_Tab)
    w.key(K.Key_F2)
    assert w.win.activeFocusItem().objectName() == "workCell_name"
    w.key(K.Key_Z, CTRL)
    names = _names(w)
    w.key(K.Key_G)
    assert w.get("workView").property("panel") == "pages" and _names(w) == names and "Renamed" not in names
    w.key(K.Key_G)


def test_a_notice_waits_while_a_menu_is_open(window):
    w = window
    w.add()
    w.b.message.emit("Something was done. Ctrl+Z undoes it.")
    note, menu = w.get("workNotice"), w.get("workMenu")
    assert note.isVisible()
    w.key(K.Key_Menu)
    assert wait_until(lambda: menu.property("visible"), 5) and not note.isVisible()
    w.key(K.Key_Escape)
    assert wait_until(lambda: not menu.property("visible") and note.isVisible(), 5)      # it was not lost
    w.said.clear()
