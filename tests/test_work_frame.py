"""The frame of the simple version (31 Dec 2026): the bar with Chapters, Parts, Pages, Export and what is left in
each, the line of views under it, the start page with the four jobs, the menu. The real window, off-screen."""
import pytest
from PySide6.QtCore import QMetaObject, QObject
from PySide6.QtTest import QTest

from splitplus.models import Certainty
from splitplus.quality.book import RescanItem
from splitplus.subsections import partnames
from splitplus.ui import workrows as rows_
from tests.test_ui_wiring import TITLES, make_book, wait_until
from tests.test_work_home_window import e, home, up  # noqa: F401
from tests.test_work_library_window import act
from tests.test_work_parts_window import finder
from tests.test_work_rest import PICKERS
from tests.test_work_places import panel, steps, view
from tests.test_work_window import CTRL, K, SHIFT, _front, _plan, problems, r, real_window  # noqa: F401
from tests.test_work_window_review import opened

SIZES = [(1266, 689), (1100, 640)]


def bar(w):
    return w.get("workBar")


def left_in(w, place):
    """The number on a place of the bar; "" = a tick or nothing."""
    o = next((c for c in _under(bar(w)) if c.objectName() == "workLeftIn_" + place), None)
    return "" if o is None or not o.isVisible() else o.property("text") or next((c.property("text") for c in _under(o) if c.property("text")), "")


def _under(o):
    for c in o.childItems():
        yield c
        yield from _under(c)


@pytest.fixture
def p(e):  # noqa: F811
    """A book with parts, saved as files: there is something left in Chapters and in Parts."""
    e.b._find_parts = finder
    e.b.setSubsectionFiles(True)
    e.add()
    assert wait_until(lambda: e.b._entry().parts_done and not e.b._entry().parts_running, 30)
    QTest.qWait(60)
    return e


# ---------------------------------------------------------------- the places and what is left in them

def test_each_place_says_what_is_left_and_leads_to_it(p):
    todo = p.b.property("work").property("places")
    assert todo["chapters"] > 0 and todo["parts"] > 0 and todo["pages"] == 0
    assert left_in(p, "chapters") == str(todo["chapters"]) and left_in(p, "parts") == str(todo["parts"]) and left_in(p, "pages") == ""
    assert p.shows("workDone_pages") and not p.shows("workDone_chapters")
    p.click(p.drawn("workNoun_parts"))
    assert panel(p) == "allparts" and view(p).property("place") == "parts"
    p.click(p.drawn("workPartsOne"))
    assert panel(p) == "" and _front(p)["kind"] == "parts" and view(p).property("place") == "parts"
    p.click(p.drawn("workNoun_chapters"))
    assert panel(p) == "" and view(p).property("place") == "chapters" and _front(p)["kind"] in ("look", "sec")
    p.click(p.drawn("workNoun_pages"))
    assert panel(p) == "pages" and view(p).property("place") == "pages"
    p.click(p.drawn("workExport", bar(p)))
    assert panel(p) == "export" and view(p).property("place") == "export"
    p.click(p.drawn("workNoun_chapters"))
    assert panel(p) == "" and view(p).property("place") == "chapters" and steps(p) == 0


def test_the_words_at_the_right_are_the_number_in_words(p):
    todo = p.b.property("work").property("places")
    n, m = todo["chapters"], todo["parts"]
    assert p.drawn("workStripLeft").property("text") == todo["chaptersText"] == f"{n} start{'' if n == 1 else 's'} to look at"
    p.key(K.Key_W)
    assert p.drawn("workStripLeft").property("text") == todo["partsText"] == f"{m} chapter{'' if m == 1 else 's'} to look at"
    p.key(K.Key_Escape)
    for _ in range(12):
        if view(p).property("place") != "chapters":
            break
        p.fresh_enter()
        p.key(K.Key_Return)
    assert view(p).property("place") == "parts" and _front(p)["kind"] == "parts"
    assert p.shows("workDone_chapters") and left_in(p, "chapters") == ""


def test_parts_that_are_not_checked_have_no_number_and_no_tick(r):  # noqa: F811
    """"Parts as files" off: nobody asked for that check, so nothing says it is done."""
    opened(r, TITLES[0])
    if r.b.subsectionFiles:
        r.b.setSubsectionFiles(False)
        QTest.qWait(40)
    assert r.b.property("work").property("places")["parts"] == -1
    assert left_in(r, "parts") == "" and not r.shows("workDone_parts") and r.shows("workNoun_parts")


def test_a_page_he_turned_or_only_looks_at_is_no_question_about_pages(p):
    """A page kept in front after a turn is a "page" too: the next Enter must go on in the chapters."""
    vm = p.b.workVm
    first = p.b._entry().plan.sections[1]
    vm.showPage(first.start_page + 1)
    QTest.qWait(30)
    assert _front(p)["place"] == "chapters", _front(p)["kind"]
    vm.turn(90)
    QTest.qWait(60)
    assert view(p).property("place") != "pages"
    p.fresh_enter()
    p.key(K.Key_Return)
    assert view(p).property("place") == "chapters"


def test_questions_left_counts_this_place_only(p):
    vm, plan = p.b.workVm, p.b._entry().plan
    for x in plan.sections[1:3]:
        x.certainty, x.why = Certainty.CHECK, "Not sure."
    y = next(y for y in plan.sections[0].subsections if y.start_page > 1)
    y.certainty, y.why = Certainty.CHECK, "Not sure."
    p.b._refresh_plan()
    p.b.stateChanged.emit()
    QTest.qWait(40)
    assert [rows_.place_at(rows_.order(q)) for q in vm.asked] == ["chapters", "chapters", "parts"]
    vm.nextQuestion()
    assert _front(p)["left"].startswith("2 ") and _front(p)["place"] == "chapters"
    vm.openPlaceOf("parts")
    assert _front(p)["kind"] == "part" and _front(p)["left"] == "the last one here"
    assert p.b.property("work").property("places")["chaptersText"].startswith("2 questions")


def test_he_comes_back_to_the_chapter_he_was_at_not_to_the_next_one_left(r):  # noqa: F811
    opened(r, TITLES[2])
    key = _front(r)["key"]
    r.key(K.Key_Tab)
    r.click(r.drawn("workOneByOne"))
    assert panel(r) == "" and _front(r)["key"] == key
    r.b.workVm.openPlaceOf("chapters")
    assert _front(r)["key"] == key


def test_bad_pages_are_seen_from_everywhere_and_are_never_called_done(p):
    assert p.shows("workDone_pages")
    p.b._entry().report.rescan = [RescanItem(3, "3", "Text cut off", "scan", (3,)), RescanItem(5, "5", "Blurred", "scan", (5,))]
    p.b._refresh_plan()
    p.b.stateChanged.emit()
    QTest.qWait(60)
    assert not p.shows("workDone_pages") and left_in(p, "pages") == "2"
    p.click(p.drawn("workNoun_pages"))
    assert p.drawn("workStripLeft").property("text") == "2 pages worth scanning again"
    p.click(p.drawn("workBad"))
    assert panel(p) == "bad"


# ---------------------------------------------------------------- the line of views

@pytest.mark.parametrize("size", SIZES)
def test_the_views_of_each_place_and_the_one_he_is_in(p, size):
    p.win.resize(*size)
    QTest.qWait(40)
    p.b._entry().report.rescan = [RescanItem(3, "3", "Text cut off at the bottom", "scan", (3,))]
    p.b._refresh_plan()
    p.b.stateChanged.emit()
    QTest.qWait(60)
    there = {"chapters": ["workOneByOne", "workBarTable"], "parts": ["workAllParts", "workPartsOne"], "pages": ["workAllPages", "workBad"]}
    for place, names in there.items():
        p.click(p.drawn("workNoun_" + place))
        QTest.qWait(30)
        for n in names:
            assert p.shows(n), (place, n)
        for n in [x for k, v in there.items() if k != place for x in v]:
            assert not p.shows(n), (place, n)
        for n in names:
            p.click(p.drawn(n))
            QTest.qWait(40)
            assert [x for x in names if p.drawn(x).property("on") is True] == [n], (place, n)
            assert view(p).property("place") == place, n
        ends = p.drawn(names[-1])
        assert ends.mapToItem(p.win.contentItem(), ends.width(), 0).x() < p.drawn("workStripLeft").mapToItem(p.win.contentItem(), 0, 0).x()
    assert steps(p) == 0


def test_the_line_has_the_way_back_out_of_the_settings_and_no_place_is_lit_in_history(p):
    act(p, "output")
    assert panel(p) == "settings" and view(p).property("place") == "export"
    p.click(p.drawn("workStripBack"))
    assert panel(p) == ""
    for what in ("history", "byChapter"):                 # they have a way back of their own, and are no place of the book
        act(p, what)
        assert view(p).property("place") == "" and not p.shows("workStrip"), what
        p.click(p.drawn("workNoun_chapters"))
        assert panel(p) == "" and view(p).property("place") == "chapters", what


# ---------------------------------------------------------------- the start page

def test_the_start_page_and_back_to_the_book(p):
    was, plan = _front(p)["key"], _plan(p)
    p.click(p.drawn("workStartPage"))
    QTest.qWait(40)
    assert p.shows("workHome") and p.shows("workDrop") and not p.shows("workNoun_chapters") and not p.shows("workStrip")
    for k in (K.Key_Delete, K.Key_L, K.Key_J, K.Key_C, K.Key_Right, K.Key_F5, K.Key_E, K.Key_Tab, K.Key_W, K.Key_G):       # nothing reaches the book he does not see
        p.key(k)
    p.key(K.Key_W, CTRL)
    p.key(K.Key_E, CTRL)
    assert _plan(p) == plan and steps(p) == 0 and len(p.b._entries) == 1 and p.shows("workHome") and panel(p) == ""
    p.key(K.Key_Escape)
    QTest.qWait(40)
    assert not p.shows("workHome") and _front(p)["key"] == was and p.has_keys()
    p.click(p.drawn("workStartPage"))
    QTest.qWait(40)
    p.click(next(c for c in _under(p.drawn("workLeft")) if c.objectName().startswith("workLeft_") and c.isVisible()))
    QTest.qWait(40)
    assert not p.shows("workHome") and _front(p)["key"] == was


def test_ctrl_1_leads_back_from_the_start_page_and_ctrl_z_does_not_reach_the_book(p):
    p.b.workVm.leaveOut()
    plan, n = _plan(p), steps(p)
    assert n == 1
    p.click(p.drawn("workStartPage"))
    QTest.qWait(40)
    p.key(K.Key_Z, CTRL)
    assert _plan(p) == plan and steps(p) == n                 # he does not see what it would undo
    p.key(K.Key_1, CTRL)
    QTest.qWait(40)
    assert not p.shows("workHome")
    p.key(K.Key_Z, CTRL)
    assert _plan(p) != plan


def test_a_book_added_from_the_start_page_leaves_it(p, tmp_path):
    p.click(p.drawn("workStartPage"))
    QTest.qWait(40)
    p.b.add_paths([str(make_book(tmp_path / "Second.pdf", ["One", "Two"], 4))])
    assert wait_until(lambda: len(p.b._entries) == 2, 20)
    QTest.qWait(80)
    assert p.b.workHome.property("state") != "start"


@pytest.mark.parametrize("size", SIZES)
def test_the_four_jobs_fit_and_open_what_they_say(e, size):  # noqa: F811
    e.win.resize(*size)
    QTest.qWait(60)
    assert home(e) == "empty"
    place = e.drawn("workHome")
    cards = [e.drawn("workJob_" + n) for n in ("splitChapterFile", "joinParts", "byChapter")]
    assert len({round(c.height()) for c in cards}) == 1
    for c in [*cards, e.drawn("workJob_joinSets"), e.drawn("workDrop")]:
        at = c.mapRectToItem(place, c.boundingRect())
        assert at.top() >= 0 and at.bottom() <= place.height() and at.right() <= place.width(), c.objectName()
    e.click(e.drawn("workJob_byChapter"))
    QTest.qWait(60)
    assert panel(e) == "bychapter"
    e.key(K.Key_Escape)
    assert panel(e) == "" and e.shows("workHome")
    for name in ("joinParts", "joinSets", "splitChapterFile"):       # each asks for its files or folder first
        e.click(e.drawn("workJob_" + name))
        QTest.qWait(60)
        asks = [o for o in e.win.findChildren(QObject) if o.metaObject().indexOfProperty("currentFolder") >= 0 and o.property("visible")]
        assert {o.property("title") for o in asks} == {PICKERS[name]}, name
        for o in asks:
            QMetaObject.invokeMethod(o, "close")
        assert wait_until(lambda: not any(o.property("visible") for o in asks), 5)


# ---------------------------------------------------------------- "Rename ... in every chapter", and Z

def test_rename_in_every_chapter_opens_that_column_with_its_name_open(p):
    vm, plan = p.b.workVm, _plan(p)
    s = p.b._entry().plan.sections[0]
    x = next(x for x in s.subsections if partnames.name_of(x) == "MCQs")
    vm.openPlace("part", x.start_page, x.start_y)
    QTest.qWait(40)
    assert _front(p)["kind"] == "part" and "every" in [m["id"] for m in vm.menu(_front(p)["key"], 0, 0.0)]
    vm.menuDo("every")
    QTest.qWait(80)
    t = p.b.partsTableVm
    assert panel(p) == "allparts" and not p.b.partsPlanVm.isOpen
    assert t.property("markR") == -1 and t.property("markC") >= 0 and t.property("side")["name"] == "MCQs"
    box = p.drawn("workPartsName")
    assert box.property("activeFocus") and _plan(p) == plan
    p.key(K.Key_Escape)
    p.key(K.Key_Escape)
    assert panel(p) == "" and _plan(p) == plan


def test_z_enlarges_the_part_marked_in_the_table(p):
    p.key(K.Key_W)
    t = p.b.partsTableVm
    r0 = next(i for i, x in enumerate(t.property("rows")) if any(c["st"] in ("ok", "check") for c in x["cells"]))
    t.press(r0, next(c for c, x in enumerate(t.property("rows")[r0]["cells"]) if x["st"] in ("ok", "check")))
    page = t.property("side")["page"]
    p.key(K.Key_Z)
    QTest.qWait(80)
    assert up(p, "workZoom") and p.get("workZoom").property("page") == page
    p.key(K.Key_Escape)
    QTest.qWait(80)
    assert not up(p, "workZoom") and panel(p) == "allparts"
