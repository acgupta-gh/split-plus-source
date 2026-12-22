"""The chapter table: type the page each chapter starts on (2.9). Off-screen."""
import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtCore import QObject, Qt, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import (BookPlan, Certainty, ListedChapter, Section, SectionKind, SubKind,  # noqa: E402
                              SubSection)
from splitplus.ui.app import create_engine  # noqa: E402
from splitplus.ui.chaptertable import Row, fill, problems, rows_of, sections_from  # noqa: E402
from tests.test_menus import _click, _find, _opened, _press  # noqa: E402
from tests.test_ui_wiring import _sure_book, make_backend, own_appdata, qapp, tiles, wait_until  # noqa: E402,F401

LEFT = Qt.MouseButton.LeftButton


def _sec(a, b, number="", title="", kind=SectionKind.CHAPTER, **kw):
    return Section(a, b, kind, title, number=number, certainty=kw.pop("certainty", Certainty.SURE), **kw)


def _listed():
    return [ListedChapter("1", "One thing", "1.1 - 1.10", 3, 10), ListedChapter("2", "Two things", "2.1 - 2.10", None, 10),
            ListedChapter("3", "Three things", "3.1 - 3.8", 23, 8)]


# ---------------------------------------------------------------- the rows

def test_the_table_opens_with_what_is_known():
    plan = BookPlan("x.pdf", "fp", 30)
    plan.listed = _listed()
    plan.sections = [_sec(1, 2, kind=SectionKind.FRONT_MATTER), _sec(3, 22, "1", "One thing"),
                     _sec(23, 30, "3", "Three things", certainty=Certainty.CHECK)]
    rows = rows_of(plan)
    assert [(r.number, r.text, r.guess) for r in rows] == [("1", "3", False), ("2", "", False), ("3", "23", True)]
    plan.listed = []                                   # no contents list: the plan's own chapters
    assert [(r.number, r.text) for r in rows_of(plan)] == [("1", "3"), ("3", "23")]


def test_the_table_keeps_the_names_the_screen_shows():
    """2.9 on a real book: the contents page read 'PriceDeterminationandSimpleApplications',
    "Multi'disciplinary" and 'Chapter 6' (for 'Cost'); the table took those over the plan's
    names and "Use these pages" wrote them into the files' names."""
    plan = BookPlan("x.pdf", "fp", 40)
    plan.listed = [ListedChapter("1", "Chapter 6", "", 3, 10),
                   ListedChapter("2", "PriceDeterminationandSimpleApplications", "", 13, 10),
                   ListedChapter("3", "Multi'disciplinary Questions", "", 23, 8),
                   ListedChapter("4", "Not in the plan", "", 33, 8)]
    plan.sections = [_sec(1, 2, kind=SectionKind.FRONT_MATTER), _sec(3, 12, "1", "Cost"),
                     _sec(13, 22, "2", "Price Determination and Simple Applications"),
                     _sec(23, 32, "3", "Multi-disciplinary Questions"), _sec(33, 40, "4", "")]
    rows = rows_of(plan)
    assert [r.title for r in rows] == ["Cost", "Price Determination and Simple Applications",
                                       "Multi-disciplinary Questions", "Not in the plan"]
    out = sections_from(rows, plan.sections, 40)
    assert [s.title for s in out[1:]] == ["Cost", "Price Determination and Simple Applications",
                                          "Multi-disciplinary Questions", "Not in the plan"]


def test_a_number_he_corrected_is_not_put_back_by_the_table():
    """Review of 2.14.2, point 4: he typed 5 where the contents page (and Split+) read 3; opening the
    table and pressing "Use these pages" made it 3 again. A number Split+ gave is still the list's."""
    plan = BookPlan("x.pdf", "fp", 30)
    plan.listed = _listed()
    found = [_sec(1, 2, kind=SectionKind.FRONT_MATTER), _sec(3, 12, "l", "One thing"),
             _sec(13, 22, "2", "Two things"), _sec(23, 30, "3", "Three things")]
    plan.listed[1].page = 13
    plan.sections = copy.deepcopy(found)
    plan.sections[3].number = "5"                       # his correction
    plan.sections[2].number = ""                        # and one he cleared
    rows = rows_of(plan, found)
    assert [r.number for r in rows] == ["1", "", "5"]   # "l" was Split+'s misreading: the list's 1
    assert [s.number for s in sections_from(rows, plan.sections, 30)[1:]] == ["1", "", "5"]
    # ... also when he had moved that chapter's start, three pages from where the list puts it
    plan.sections[2].end_page, plan.sections[3].start_page = 25, 26
    rows = rows_of(plan, found)
    assert [(r.number, r.text) for r in rows] == [("1", "3"), ("", "13"), ("5", "26")]


def test_a_left_out_chapter_given_another_page_stays_left_out():
    """Point 4: its row kept the name but the chapter was made new, so its tick came back."""
    plan = BookPlan("x.pdf", "fp", 30)
    plan.sections = [_sec(1, 2, kind=SectionKind.FRONT_MATTER), _sec(3, 12, "1", "One thing"),
                     _sec(13, 22, "2", "Two things", included=False, part="Part B", keep_whole=True),
                     _sec(23, 30, "", "Project work", kind=SectionKind.APPENDIX)]
    rows = rows_of(plan)
    rows[1].text, rows[2].text = "15", "24"
    out = sections_from(rows, plan.sections, 30)
    assert [(s.start_page, s.included, s.kind) for s in out[1:]] == [
        (3, True, SectionKind.CHAPTER), (15, False, SectionKind.CHAPTER), (24, True, SectionKind.APPENDIX)]
    assert out[2].part == "Part B" and out[2].keep_whole is True
    # a row he adds is a new chapter: nothing of the others goes with it
    rows.insert(2, Row("", "New", text="20"))
    assert [s.included for s in sections_from(rows, plan.sections, 30)[1:]] == [True, False, True, True]


def test_each_row_says_what_does_not_add_up():
    rows = [Row("1", "a", "", 10, "3"), Row("2", "b", "", 10, "3"), Row("3", "c", "", 8, "x"), Row("4", "d", "", 8, "99"),
            Row("5", "e", "", 8, "")]
    got = problems(rows, 30)
    assert [must for _, must in got] == [False, True, True, True, False]
    assert "after the row above" in got[1][0] and "1 to 30" in got[3][0]
    short = problems([Row("1", "a", "", 10, "3"), Row("2", "b", "", 10, "7")], 30)
    assert short[0] == ("4 pages here; the contents page says 10.", False)        # said, never refused


def test_the_empty_rows_are_worked_out_from_the_lengths():
    rows = [Row("1", "", "", 10, ""), Row("2", "", "", 10, "13"), Row("3", "", "", 8, ""), Row("4", "", "", 5, "")]
    assert fill(rows, 30) == 2                                      # the last would be past the end of the book
    assert [(r.text, r.guess) for r in rows] == [("3", True), ("13", False), ("23", True), ("", False)]
    rows = [Row("1", "", "", 10, "3"), Row("2", "", "", 10, ""), Row("3", "", "", 8, "9")]
    assert fill(rows, 30) == 0 and rows[1].text == ""               # 13 is past his page 9: left to him


def test_the_plan_is_what_the_table_says():
    a = _sec(3, 12, "1", "One thing", part="Part A")
    b = _sec(13, 22, "", "Wrong piece", part="Part A")
    c = _sec(23, 30, "3", "Three", start_y=0.4)
    b.end_page, b.end_y = 23, 0.4
    hand = SubSection(15, 0.0, SubKind.THEORY, "Theory", Certainty.SURE, "", "Theory")
    b.subsections = [hand]
    old = [_sec(1, 2, kind=SectionKind.FRONT_MATTER, title="Cover"), a, b, c]
    keep = copy.deepcopy(old)
    out = sections_from([Row("1", "One thing", "", None, "3"), Row("2", "Two", "", None, "14", True),
                         Row("3", "Three", "", None, "23"), Row("9", "Not cut", "", None, "")], old, 30)
    assert [(s.start_page, s.start_y, s.end_page, s.end_y, s.number) for s in out] == [
        (1, 0.0, 2, 1.0, ""), (3, 0.0, 13, 1.0, "1"), (14, 0.0, 23, 0.4, "2"), (23, 0.4, 30, 1.0, "3")]
    assert out[0].title == "Cover" and out[1].part == out[2].part == "Part A"
    assert out[2].certainty == Certainty.CHECK and out[1].certainty == Certainty.SURE      # a guess stays one to check
    assert [x.start_page for x in out[2].subsections] == [15] and not out[1].subsections
    assert old == keep                                              # the old plan is untouched (Undo holds it)


# ---------------------------------------------------------------- in the window

@pytest.fixture
def opened(qapp, make_backend, tmp_path):  # noqa: F811
    bad = []
    qInstallMessageHandler(lambda t, c, m: bad.append(m) if t != QtMsgType.QtDebugMsg and "qml" in m.lower() else None)
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    win.resize(1266, 689)
    e = _sure_book(b, tmp_path / "a.pdf")
    assert wait_until(lambda: not e.parts_running)
    n = [s.start_page for s in e.plan.sections]
    e.plan.listed = [ListedChapter(str(i), s.title, f"{i}.1 - {i}.9", s.start_page, s.page_count)
                     for i, s in enumerate(e.plan.sections, 1)]
    e.plan.listed[1].page = None
    del e.plan.sections[1]                              # chapter 2 is missing from the plan, and not placed
    e.plan.sections[0].end_page = n[2] - 1
    for s, no in zip(e.plan.sections, (1, 3)):
        s.number = str(no)
    b._refresh_plan()
    QTest.qWait(100)
    yield win, b, e, n
    qInstallMessageHandler(None)
    engine.deleteLater()
    assert bad == []


def _dialog(win):
    d = win.findChild(QObject, "chapterTableDialog")
    assert d is not None
    return d


def _item(win, name):
    it = _find(_dialog(win).property("contentItem"), name) or _find(_dialog(win).property("footer"), name)
    assert it is not None, name
    return it


def _state(e):
    return [(s.start_page, s.end_page, s.number, s.title) for s in e.plan.sections]


def _type(win, i, text):
    box = _item(win, f"chapterTablePage{i}")
    box.setProperty("text", text)
    box.textEdited.emit()
    QTest.qWait(40)


def test_the_bar_offers_the_table_and_the_table_mends_the_plan(opened):
    win, b, e, n = opened
    assert "2" in b.mismatchText and _find(win.contentItem(), "mismatchBar").isVisible()
    before = _state(e)
    _press(_find(win.contentItem(), "mismatchTableButton"))
    t = b.chapterTable
    assert t.isOpen and _opened(_dialog(win)) and not win.property("keysOn")
    assert _item(win, "chapterTablePage0").property("text") == str(n[0])
    _type(win, 1, "9999")
    assert not _item(win, "chapterTableUse").property("enabled") and "red" in t.problem
    _type(win, 1, str(n[1]))
    _press(_item(win, "chapterTableUse"))
    assert not t.isOpen and wait_until(lambda: not _opened(_dialog(win)))
    assert [s.start_page for s in e.plan.sections] == n and tiles(e.plan) and b.mismatchText == ""
    assert wait_until(lambda: not e.parts_running)
    b.undoEdit()                                         # ONE step puts it all back
    assert _state(e) == before


def test_cancel_and_esc_change_nothing_and_ask_once_something_is_typed(opened):
    win, b, e, n = opened
    before, edits = _state(e), e.edits
    b.chapterTable.open()
    QTest.qWait(150)
    QTest.keyClick(win, Qt.Key.Key_Escape)
    assert wait_until(lambda: not b.chapterTable.isOpen)  # nothing typed: no question
    b.chapterTable.open()
    QTest.qWait(150)
    _type(win, 1, str(n[1]))
    _press(_item(win, "chapterTableCancel"))
    ask = _dialog(win).findChild(QObject, "chapterTableDrop")
    assert _opened(ask) and b.chapterTable.isOpen
    ask.reject()
    QTest.qWait(250)
    assert b.chapterTable.isOpen and _item(win, "chapterTablePage1").property("text") == str(n[1])
    _press(_item(win, "chapterTableCancel"))
    ask.accept()
    assert wait_until(lambda: not b.chapterTable.isOpen)
    assert _state(e) == before and e.edits == edits


def test_right_click_fill_and_rows(opened):
    win, b, e, n = opened
    t = b.chapterTable
    t.open()
    QTest.qWait(200)
    row = _item(win, "chapterTableNote2")
    _click(win, row)
    menu = _dialog(win).findChild(QObject, "chapterTableMenu")
    assert _opened(menu) and menu.property("row") == 2
    _press(menu.findChild(QObject, "chapterTableMenuClear"))
    assert t._rows[2].text == ""
    QTest.qWait(150)
    _press(_item(win, "chapterTableFill"))
    assert [r.text for r in t._rows[1:3]] == [str(n[1]), str(n[2])] and t._rows[1].guess
    count = len(t._rows)
    _press(_item(win, "chapterTableAdd"))
    assert len(t._rows) == count + 1
    _press(_item(win, "chapterTableRemove"))
    assert len(t._rows) == count
    before = t._rows[1].page
    t.select(1)
    _press(_item(win, "chapterTableLater"))
    assert t._rows[1].page == before + 1 and t.shownPage == before + 1


def test_a_plan_changed_meanwhile_is_not_overwritten(opened):
    win, b, e, n = opened
    b.chapterTable.open()
    b.chapterTable.setPage(1, str(n[1]))
    b.selectSection(0)
    b.renameSection("Another name", "1")
    before = _state(e)
    assert b.chapterTable.use() is False and _state(e) == before and not b.chapterTable.isOpen


def test_rows_he_left_empty_do_not_bring_the_warning_back(opened):
    win, b, e, n = opened
    b.chapterTable.open()
    b.chapterTable.nudge(0, 1)
    assert b.chapterTable.use()
    assert [s.number for s in e.plan.sections] == ["", "1", "3"] and b.mismatchText == ""      # his word


def test_in_the_app_the_table_keeps_his_number(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    e.plan.listed = [ListedChapter(str(i + 1), s.title, "", s.start_page, s.page_count)
                     for i, s in enumerate(e.plan.sections)]
    b.selectSection(1)
    b.renameSection(e.plan.sections[1].title, "12")
    table = b.chapterTable
    table.open()
    assert table.use()
    assert e.plan.sections[1].number == "12"
