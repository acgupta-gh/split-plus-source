"""The screens of "parts as rows of the chapter list" (24 Dec 2026): part rows under a
chapter, the part's own page panel with the neighbour's share greyed, the menu, the keys,
and Show all / Hide all. The logic is app.partView (ui/partrows.py).
Off-screen; nothing on his screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtCore import QMetaObject, QObject, Qt, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import Certainty, SubKind, SubSection  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from tests.test_menus import _click, _find, _opened, _press, _rows  # noqa: E402
from tests.test_ui_wiring import _sure_book, make_backend, own_appdata, qapp, wait_until  # noqa: E402,F401

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
THREE = ["Sets and Functions", "Algebra Basics", "Coordinate Geometry"]
MANY = [f"Chapter title number {n}" for n in range(1, 7)]      # for scrolling


def _sub(page, y, kind, title, sure=True):
    return SubSection(page, y, kind, title, Certainty.SURE if sure else Certainty.CHECK,
                      "" if sure else "read from a heading", title)


def _give_parts(s):
    """Theory (page 1), MCQs (from part-way down page 2 to part-way down the same page),
    Answers (from there to the end). MCQs is a doubt."""
    a = s.start_page
    s.subsections = [_sub(a, 0.0, SubKind.THEORY, "Theory"),
                     _sub(a + 1, 0.3, SubKind.OBJECTIVE, "MCQs", sure=False),
                     _sub(a + 1, 0.7, SubKind.ANSWERS, "Answers")]


class Screen:
    def __init__(self, qapp, b, tmp_path, titles=THREE, chapters=(0, 1)):
        self.b = b
        self.e = _sure_book(b, tmp_path / "a.pdf", titles)        # before the window: much quicker
        assert wait_until(lambda: not self.e.parts_running)
        self.engine, _ = create_engine(qapp, backend=b)
        self.win = self.engine.rootObjects()[0]
        self.win.setProperty("width", 1266)
        self.win.setProperty("height", 689)
        for i, s in enumerate(self.e.plan.sections):
            s.subsections = []
            if i in chapters:
                _give_parts(s)
        b._refresh_plan()
        b.selectSection(0)
        b.setPagePanelOpen(True)
        QTest.qWait(150)

    def get(self, name):
        return self.win.findChild(QObject, name)

    def row(self, i=0):
        return _rows(self.get("planList"), "sectionRow_")[f"sectionRow_{i}"]

    def open(self, i=0):
        self.b.partRowsVm.setOpen(i, True)
        self.settle(i)

    def settle(self, i=0):
        """The part rows are made a moment after opening and then laid out: wait for both."""
        for _ in range(100):
            QTest.qWait(50)
            first, second = self.part(0, i), self.part(1, i)
            if first is not None and second is not None and second.property("y") > first.property("y"):
                break
        QTest.qWait(100)

    def part(self, k, i=0):
        return _find(self.row(i), f"partLine_{k}")

    def click_part(self, k, i=0):
        _click(self.win, self.part(k, i), LEFT)
        assert self.b.partRowsVm.selectedKey == k

    def key(self, k, mod=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(self.win, k, mod)
        QTest.qWait(80)

    def places(self, i=0):
        return [(x.start_page, round(x.start_y, 2)) for x in self.e.plan.sections[i].subsections]

    def button(self, field, text):
        """A button of the PageEdge that holds `field`."""
        edge = self.get(field).parentItem().parentItem()
        stack = [edge]
        while stack:
            item = stack.pop()
            if item.property("text") == text and item.metaObject().indexOfSignal("clicked()") >= 0:
                return item
            stack += item.childItems()
        raise AssertionError(text)


@pytest.fixture
def screen(qapp, make_backend, tmp_path):  # noqa: F811
    problems: list[str] = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)

    qInstallMessageHandler(handler)
    made = []

    def make(**kw):
        s = Screen(qapp, make_backend(), tmp_path, **kw)
        made.append(s)
        return s
    try:
        yield make
        assert problems == [], problems
    finally:
        qInstallMessageHandler(None)
        for s in made:
            s.engine.deleteLater()


def test_a_click_on_a_part_shows_it_in_the_panel(screen):
    s = screen()
    b = s.b
    assert s.part(1) is None and s.get("partsBar").property("visible")
    s.open(0)
    assert [s.part(k) is not None for k in (0, 1, 2)] == [True, True, True]
    assert s.part(0).property("height") == 40
    assert _find(s.part(1), "partRowTitle").property("text") == "2  MCQs"
    assert _find(s.part(1), "partRowBadge").property("visible")
    assert not _find(s.part(1), "partRowTick").property("visible")
    s.click_part(1)
    assert b.partRowsVm.selected and b.partRowsVm.selectedKey == 1 and b.selectedSection == 0
    assert s.get("partDetail").property("visible") and not s.get("sectionDetail").property("visible")
    assert s.part(1).property("inFront") and not s.part(0).property("inFront")
    assert _find(s.part(1), "partRowTick").property("visible")
    assert s.get("partsSeen").property("text") == "1 of 6 parts looked at"
    assert s.get("partHeading").property("text").startswith("Part 2 of 3")
    assert s.get("partTitleField").property("text") == "MCQs"
    assert s.get("partStartField").property("text") == "2" and s.get("partEndField").property("text") == "2"
    # the chapter's own line brings the chapter back
    _click(s.win, s.row(0), LEFT, at=(120, 30))
    assert not b.partRowsVm.selected and s.get("sectionDetail").property("visible")
    assert not s.get("partDetail").property("visible")


def test_the_neighbours_share_of_a_page_is_greyed(screen):
    s = screen()
    s.open(0)

    def veil(name):
        v = s.get("partDetail").findChild(QObject, name)
        if v is None:
            stack = [s.get("partDetail")]
            while stack and v is None:
                item = stack.pop()
                v = item if item.objectName() == name else None
                stack += item.childItems()
        return v

    def line_at(v):
        return (_find(v, "cutLine").property("y") + 1) / v.property("height")

    s.click_part(1)                       # begins and ends part-way down page 2: both pictures show both
    QTest.qWait(200)
    start, start2, end, end2 = (veil(n) for n in ("partStartFieldVeil", "partStartFieldVeil2",
                                                  "partEndFieldVeil", "partEndFieldVeil2"))
    assert all(v.property("visible") for v in (start, start2, end, end2))
    assert line_at(start) == pytest.approx(0.3, abs=0.01) and line_at(start2) == pytest.approx(0.7, abs=0.01)
    assert line_at(end) == pytest.approx(0.7, abs=0.01) and line_at(end2) == pytest.approx(0.3, abs=0.01)
    assert start.property("words") == "belongs to Theory" and end.property("words") == "belongs to Answers"
    s.click_part(0)
    QTest.qWait(120)
    assert not veil("partStartFieldVeil").property("visible")      # page 1 whole
    assert not veil("partStartFieldVeil2").property("visible")


def test_edges_of_the_chapter_cannot_be_moved_from_a_part(screen):
    s = screen()
    s.open(0)
    s.click_part(0)
    start, end = s.get("partStartField"), s.get("partEndField")
    assert not start.property("enabled") and end.property("enabled")
    assert not s.button("partStartField", "1 page later").property("enabled")
    assert s.get("partStartFieldNote").property("text") == "Begins with the chapter"
    s.click_part(2)
    assert start.property("enabled") and not end.property("enabled")
    assert not s.button("partEndField", "1 page earlier").property("enabled")
    assert s.get("partEndFieldNote").property("text") == "Ends with the chapter"
    s.b.partRowsVm.setAllOpen(False)


def test_the_panels_buttons_act_and_one_undo_takes_each_back(screen):
    s = screen()
    b = s.b
    s.open(0)
    was = s.places()
    s.click_part(1)
    QTest.qWait(150)
    _press(s.get("partStartFieldWhole"))
    assert s.places()[1] == (2, 0.0) and b.partRowsVm.selected
    s.key(Qt.Key.Key_Z, CTRL)
    assert s.places() == was
    _press(s.button("partEndField", "1 page later"))              # Answers then begins on page 4
    assert s.places()[2] == (4, 0.0)
    s.key(Qt.Key.Key_Z, CTRL)
    assert s.places() == was
    assert s.get("partDoubt").property("visible")
    _press(s.get("partDetail").findChild(QObject, "partLooksRight"))
    assert s.e.plan.sections[0].subsections[1].certainty == Certainty.SURE
    assert not s.get("partDoubt").property("visible")
    s.key(Qt.Key.Key_Z, CTRL)
    assert s.e.plan.sections[0].subsections[1].certainty == Certainty.CHECK
    _press(s.get("partDetail").findChild(QObject, "partJoinBefore"))
    assert [x.title for x in s.e.plan.sections[0].subsections] == ["Theory", "Answers"]
    assert b.partRowsVm.name == "Theory"
    s.key(Qt.Key.Key_Z, CTRL)
    assert [x.title for x in s.e.plan.sections[0].subsections] == ["Theory", "MCQs", "Answers"]


def test_the_name_box_saves_on_enter_and_on_leaving(screen):
    s = screen()
    s.open(0)
    s.click_part(1)
    box = s.get("partTitleField")
    s.key(Qt.Key.Key_F2)
    assert box.property("activeFocus")
    box.setProperty("text", "My own questions")
    s.key(Qt.Key.Key_Return)
    assert s.e.plan.sections[0].subsections[1].title == "My own questions" and not box.property("activeFocus")
    s.key(Qt.Key.Key_F2)
    box.setProperty("text", "thrown away")
    s.key(Qt.Key.Key_Escape)
    assert box.property("text") == "My own questions"
    s.key(Qt.Key.Key_F2)
    box.setProperty("text", "Kept on leaving")
    s.click_part(2)                                              # another part: the typed name is saved first
    assert s.e.plan.sections[0].subsections[1].title == "Kept on leaving"
    assert s.b.partRowsVm.name == "Answers" and box.property("text") == "Answers"


def test_show_all_hide_all_and_open_rows_survive_scrolling(screen):
    s = screen(titles=MANY)
    b = s.b
    button = s.get("showAllParts")
    assert button.property("text") == "Show all parts"
    _press(button)
    assert button.property("text") == "Hide all parts"
    assert s.part(0, 0) is not None and s.part(0, 1) is not None
    lst = s.get("planList")
    QMetaObject.invokeMethod(lst, "positionViewAtEnd")
    QTest.qWait(150)
    assert "sectionRow_1" not in _rows(lst, "sectionRow_")        # scrolled away and unmade (row 0 is kept by the list)
    QMetaObject.invokeMethod(lst, "positionViewAtBeginning")
    QTest.qWait(150)
    assert s.row(1).property("open") and s.part(0, 1) is not None
    _press(button)
    assert button.property("text") == "Show all parts" and s.part(0, 0) is None
    assert not b.partRowsVm.openChapters


def test_keys_act_on_the_part_in_front_else_on_the_chapter(screen):
    s = screen()
    b = s.b
    s.open(0)
    s.click_part(2)
    first = s.e.plan.sections[0].start_page
    s.key(Qt.Key.Key_Right, CTRL)
    assert s.places()[2] == (3, 0.0) and s.e.plan.sections[0].start_page == first
    s.key(Qt.Key.Key_Z, CTRL)
    s.click_part(1)
    s.key(Qt.Key.Key_Return, CTRL)
    assert s.e.plan.sections[0].subsections[1].certainty == Certainty.SURE
    s.key(Qt.Key.Key_J, CTRL)                                    # the part after goes into it
    assert [x.title for x in s.e.plan.sections[0].subsections] == ["Theory", "MCQs"] and len(s.e.plan.sections) == 3
    s.key(Qt.Key.Key_Z, CTRL)
    # plain arrows walk chapters and the parts shown
    s.click_part(1)
    s.key(Qt.Key.Key_Down)
    assert b.partRowsVm.selectedKey == 2
    s.key(Qt.Key.Key_Down)
    assert not b.partRowsVm.selected and b.selectedSection == 1
    s.key(Qt.Key.Key_Up)
    assert b.partRowsVm.selectedKey == 2 and b.selectedSection == 0
    s.key(Qt.Key.Key_Left)                                       # close: the chapter is in front again
    assert not b.partRowsVm.selected and not s.row(0).property("open")
    s.key(Qt.Key.Key_Right)
    assert s.row(0).property("open")
    # no part in front: Ctrl+arrows move the chapter
    b.selectSection(1)
    QTest.qWait(80)
    start = s.e.plan.sections[1].start_page
    s.key(Qt.Key.Key_Right, CTRL)
    assert s.e.plan.sections[1].start_page == start + 1


def test_the_ribbons_join_and_f2_go_to_the_part_in_front(screen):
    s = screen()
    b = s.b
    s.open(0)
    s.click_part(1)
    join = s.get("ribbonJoin")
    assert join.property("enabled")
    join.clicked.emit()
    assert [x.title for x in s.e.plan.sections[0].subsections] == ["Theory", "MCQs"] and len(s.e.plan.sections) == 3
    assert not join.property("enabled")                          # the last part has none after it
    s.key(Qt.Key.Key_Z, CTRL)
    s.click_part(1)
    b.setPagePanelOpen(False)
    QTest.qWait(80)
    s.key(Qt.Key.Key_F2)
    assert s.get("partTitleField").property("activeFocus") and b.pagePanelOpen
    s.key(Qt.Key.Key_Escape)
    b.selectSection(1)                                           # a chapter in front: the chapters join
    QTest.qWait(80)
    join.clicked.emit()
    assert len(s.e.plan.sections) == 2


def test_arrows_stay_in_a_box_and_in_a_menu(screen):
    s = screen()
    b = s.b
    s.open(0)
    s.click_part(1)
    s.key(Qt.Key.Key_F2)
    for k in (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Right):
        s.key(k)
        assert b.partRowsVm.selectedKey == 1 and b.selectedSection == 0 and s.row(0).property("open")
    for _ in range(3):                    # the first closes the list of names, then the box is left
        if s.win.property("typing"):
            s.key(Qt.Key.Key_Escape)
            print("ESC", s.win.property("typing"), s.get("partTitleFieldList").property("visible"))
            QTest.qWait(250)
    assert not s.win.property("typing")
    b.selectSection(1)
    QTest.qWait(80)
    s.key(Qt.Key.Key_Menu)
    assert _opened(s.get("chapterMenu"))
    s.key(Qt.Key.Key_Down)
    s.key(Qt.Key.Key_Down)
    assert b.selectedSection == 1
    s.key(Qt.Key.Key_Escape)


def test_the_parts_own_menu(screen):
    s = screen()
    b = s.b
    s.open(0)
    menu = s.get("partMenu")
    _click(s.win, s.part(0))
    assert _opened(menu) and not s.get("partMenuJoinBefore").property("enabled")
    s.key(Qt.Key.Key_Escape)
    QTest.qWait(200)
    _click(s.win, s.part(2))
    _press(s.get("partMenuShow"))
    assert b.partRowsVm.selectedKey == 2
    _click(s.win, s.part(2))                                     # the part in front stays in front
    assert b.partRowsVm.selectedKey == 2
    s.key(Qt.Key.Key_Escape)
    QTest.qWait(200)
    s.key(Qt.Key.Key_Menu)                                       # the Menu key: the part's own menu
    assert _opened(menu) and menu.property("k") == 2 and not _opened(s.get("chapterMenu"))
    s.key(Qt.Key.Key_Escape)
    QTest.qWait(200)
    _click(s.win, s.part(1))
    _press(s.get("partMenuJoinBefore"))
    assert [x.title for x in s.e.plan.sections[0].subsections] == ["Theory", "Answers"]
    b.undoEdit()
    QTest.qWait(100)
    _click(s.win, s.part(1))
    _press(s.get("partMenuEdit"))
    assert b.partsVm.isOpen and b.partsVm.selectedKey == 1
    b.partsVm.close()
    QTest.qWait(200)
