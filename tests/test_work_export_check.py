"""The export check's own pieces (28 Dec 2026): WorkExport, WorkLines, WorkPick, WorkSegments.

They are tried here with a stand-in for app.exportCheck that holds the agreed names (PLAN3 2a) and
writes down what it is asked for: every key and press, every state, both window sizes, light and
dark. The words and the numbers are app.exportCheck's: test_export_check.py; the whole window:
test_export_window.py.
"""
from __future__ import annotations

import copy
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest
from PySide6.QtCore import Property, QObject, QPoint, QPointF, Qt, QtMsgType, QUrl, Signal, Slot, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
from PySide6.QtTest import QTest

from splitplus.ui.app import create_app
from splitplus.ui.listmodel import DictListModel

QML = Path(__file__).parent.parent / "splitplus" / "ui" / "qml"
BOOK = "12A_WB_TB_ABC_2025-26"
LONG = "Financial Statements of a Company with a very long name that goes on & on <without> any end in sight at all"


def line(key, sign, strong="", text="", button="", tip=""):
    return dict(key=key, sign=sign, strong=strong, text=text, button=button, page=0, tip=tip)


LINES = [line("questions", "check", "8 questions still open", button="Answer them"),
         line("starts", "new", "11 starts not looked at", button="Look at them"),
         line("unread", "unread", "Page 247 could not be read.", "It is saved as it is in the book, in chapter 13.", "Show it"),
         line("rescan", "check", "", "2 pages better scanned again: 88, 150", "Show them"),
         line("notsaved", "page", "", "Not saved: front pages 1 to 12", "All pages", tip="Not saved: front pages 1 to 12; page 40")]
CLEAR = [line("questions", "seen", "", "No questions are open"), line("starts", "seen", "", "All 16 starts looked at"),
         line("unread", "seen", "", "Every page could be read")]
CARDS = [dict(id="both", text="Chapters and parts", tail="16 chapters and 85 parts", count="101 files", on=True, can=True),
         dict(id="chapters", text="Chapters only", tail="parts stay as bookmarks inside", count="16 files", on=False, can=True)]
LAYOUTS = [dict(id="chapter", text="A folder for each chapter", on=True), dict(id="part", text="A folder for each part", on=False),
           dict(id="both", text="Both", on=False)]


def names(chapters=16, title="Partnership"):
    out = []
    for n in range(1, chapters + 1):
        stem = f"{BOOK} - Ch-{n:02} - {title}"
        out.append(dict(name=stem + ".pdf", folder=False, inset=False, now=False, path=""))
        out.append(dict(name=stem, folder=True, inset=False, now=False, path=""))
        out += [dict(name=f"{stem} - {p}.pdf", folder=False, inset=True, now=False, path="") for p in ("Theory", "MCQs")]
    return out


def state(**more):
    s = dict(stage="check", head=dict(title="Not everything is checked yet", sub="Accountancy 12 ABC 2025-26", notes=[]),
             choices=CARDS, layouts=LAYOUTS, where=dict(path=f"D:\\Books\\{BOOK}", note="", chosen=False, reachable=True),
             foot="Quality: same as the book. Bookmarks: on.", lines=LINES,
             main=dict(text="Export 101 files", keys="Enter", on=True, why=""),
             progress=dict(f=0.0, text="", tip="", stopping=False, row=-1))
    s.update(more)
    return copy.deepcopy(s)


PAPERS = dict(choices=[dict(id="papers", text="Papers and marking schemes", tail="8 papers, 8 marking schemes", count="16 files",
                            on=True, can=True)], layouts=[])
NO_PARTS = dict(choices=[dict(CARDS[0], tail="no parts were found in this book", count="", on=False, can=False),
                         dict(CARDS[1], on=True)], layouts=[])
WRITING = dict(stage="writing", progress=dict(f=.4, text="Writing file 40 of 101", tip=f"{BOOK} - Ch-07 - Ratio.pdf", stopping=False, row=26))
BLOCKED = dict(main=dict(text="Export", keys="Enter", on=False, why="Every chapter is left out."),
               lines=[line("block", "unread", "This book cannot be exported yet.", "Every chapter is left out.", "All chapters"), *LINES])
FULL = dict(                                 # everything at its longest
    head=dict(title="Not everything is checked yet", sub=LONG + " " + LONG, notes=[]),
    choices=[dict(CARDS[0], tail="16 chapters and 85 parts, 12 left out, each part in two folders", count="1,234 files"), CARDS[1]],
    where=dict(path="D:\\" + "\\".join(["A folder with quite a long name"] * 7) + "\\" + BOOK, chosen=True, reachable=True,
               note="That folder holds another book, so these go to a new folder beside it."),
    foot="Quality: same as the book. Bookmarks: on. Index file: on. A file over 25 MB is written in pieces.",
    lines=[line("block", "unread", "This book cannot be exported yet.", LONG, "Answer them"),
           line("running", "wait", "", "Page checks are still running (62%). Their fixes would be left out."),
           line("failed", "check", "", "The page checks did not finish, so bad pages may be unmarked. “Find chapters again” (F5) tries once more."),
           *LINES[:2], line("unread", "unread", "9 pages could not be read: 12, 15, 40, 41, 42, 99, 120, 247 and 1 more.",
                            "They are saved as they are in the book.", "Show the first"),
           LINES[3], line("notsaved", "page", "", f"Not saved: front pages 1 to 12; “{LONG}”; the part “Answers” of chapter 3; "
                                                  "page 40; blank pages 4, 12", "All pages")])


class Check(QObject):
    told = Signal()
    moved = Signal()
    asked = Signal()
    goPlace = Signal(str)

    def __init__(self):
        super().__init__()
        self._files = DictListModel(["name", "folder", "inset", "now", "path"], self)
        self.calls: list[tuple] = []
        self.s = state()
        self.after = None                    # what the app would do on a call

    def set(self, files=None, **more):
        self.s = state(**more)
        self._files.set_rows(names() if files is None else files)
        self.told.emit()
        self.moved.emit()

    stage = Property(str, lambda s: s.s["stage"], notify=told)
    head = Property("QVariantMap", lambda s: s.s["head"], notify=told)
    choices = Property("QVariantList", lambda s: s.s["choices"], notify=told)
    layouts = Property("QVariantList", lambda s: s.s["layouts"], notify=told)
    where = Property("QVariantMap", lambda s: s.s["where"], notify=told)
    files = Property(QObject, lambda s: s._files, constant=True)
    foot = Property(str, lambda s: s.s["foot"], notify=told)
    lines = Property("QVariantList", lambda s: s.s["lines"], notify=told)
    main = Property("QVariantMap", lambda s: s.s["main"], notify=told)
    progress = Property("QVariantMap", lambda s: s.s["progress"], notify=moved)

    def _did(self, *what):
        self.calls.append(what)
        if self.after:
            self.after(*what)

    @Slot()
    def go(self): self._did("go")
    @Slot()
    def stop(self): self._did("stop")
    @Slot()
    def close(self): self._did("close")
    @Slot(str)
    def pick(self, i): self._did("pick", i)
    @Slot(str)
    def layout(self, i): self._did("layout", i)
    @Slot(str)
    def line(self, key): self._did("line", key)
    @Slot()
    def besideBook(self): self._did("besideBook")


class App(QObject):
    def __init__(self, check):
        super().__init__()
        self._c, self.said = check, []

    exportCheck = Property(QObject, lambda s: s._c, constant=True)

    @Slot(str)
    def message(self, text): self.said.append(text)


# WorkView in small: the bar's height left free, the keys asked for as it asks for them
SCREEN = b"""import QtQuick
import QtQuick.Window
Window {
    id: win
    visible: true; width: 1266; height: 689; color: Press.bg
    property var asked: []
    property string menu: ""
    property bool dark: false
    property bool keysOn: true
    property int passed: 0
    onDarkChanged: Theme.dark = dark
    FocusScope {
        objectName: "workView"; anchors.fill: parent; focus: true
        Keys.onPressed: e => { if ([Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt].indexOf(e.key) >= 0) return; if (!screen.handle(e, !!(e.modifiers & Qt.ControlModifier), !!(e.modifiers & Qt.ShiftModifier), !!(e.modifiers & Qt.AltModifier))) win.passed++; e.accepted = true }
        WorkExport { id: screen; y: 44; width: parent.width; height: parent.height - 44; keysOn: win.keysOn
            onAsk: what => { win.asked = win.asked.concat([what]) }
            onMenuAsked: (where, row, item, x, y) => { win.menu = [where, row, Math.round(item.mapToItem(null, x, y).x), Math.round(item.mapToItem(null, x, y).y)].join("|") } }
        WorkSegments { id: alone; objectName: "alone"; visible: false; width: 200; tab: true; options: ["Ask me", "Keep both", "Replace, with long words"]; at: 1
            property string got: ""; onPicked: id => { got += id; at = parseInt(id) } }
    }
}"""


def walk(item):
    yield item
    for c in item.childItems():
        yield from walk(c)


def shown(item):
    while item is not None:
        if not item.isVisible():
            return False
        item = item.parentItem()
    return True


def box_of(item):
    p = item.mapToScene(QPointF(0, 0))
    return p.x(), p.y(), p.x() + item.width(), p.y() + item.height()


class Screen:
    def __init__(self, engine, win, app, check, problems):
        self.engine, self.win, self.app, self.check, self.problems = engine, win, app, check, problems

    def fresh(self, size=(1266, 689), dark=False, files=None, wait=80, **more):
        self.win.resize(*size)
        self.win.setProperty("dark", dark)
        self.win.setProperty("keysOn", True)
        self.check.after = None
        self.check.set(files, **more)
        QTest.qWait(wait)
        self.item("workExportNames").setProperty("contentY", 0)
        self.long_ago()
        self.check.calls.clear()
        self.app.said.clear()
        self.win.setProperty("asked", [])
        self.win.setProperty("menu", "")
        self.win.setProperty("passed", 0)
        return self

    def long_ago(self):                      # past the guards against a press meant for another screen
        self.item("workExport").setProperty("arrivedAt", 0)
        self.item("workExport").setProperty("writingAt", 0)

    def item(self, name, need=True):
        found = [i for i in walk(self.win.contentItem()) if i.objectName() == name and shown(i)]
        assert found or not need, f"{name} is not shown"
        return found[0] if found else None

    def click(self, item, button=Qt.MouseButton.LeftButton, at=None, wait=40):
        item = self.item(item) if isinstance(item, str) else item
        x, y = at or (item.width() / 2, item.height() / 2)
        p = item.mapToScene(QPointF(x, y))
        QTest.mouseClick(self.win, button, Qt.KeyboardModifier.NoModifier, QPoint(int(p.x()), int(p.y())))
        QTest.qWait(wait)

    def key(self, k, mod=Qt.KeyboardModifier.NoModifier, wait=30):
        QTest.keyClick(self.win, k, mod)
        QTest.qWait(wait)

    def words(self, item):
        item = self.item(item) if isinstance(item, str) else item
        return [i.property("text") for i in walk(item) if shown(i) and i.property("text")]

    @property
    def calls(self):
        return self.check.calls

    def asked(self):
        v = self.win.property("asked")
        return v.toVariant() if hasattr(v, "toVariant") else v

    def menu(self):
        parts = self.win.property("menu").split("|")
        return (parts[0], int(parts[1]), int(parts[2]), int(parts[3]))


@pytest.fixture(scope="module")
def made():
    problems: list[str] = []
    bad = (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg)
    before = qInstallMessageHandler(lambda t, c, m: problems.append(m) if t in bad else None)
    create_app(["test"])
    check = Check()
    app = App(check)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("app", app)
    comp = QQmlComponent(engine)
    comp.setData(SCREEN, QUrl.fromLocalFile(str(QML / "x.qml")))
    win = comp.create()
    assert win is not None, comp.errorString()
    QTest.qWait(100)
    yield Screen(engine, win, app, check, problems)
    win.close()
    win.deleteLater()
    QTest.qWait(50)
    engine.deleteLater()
    QTest.qWait(50)
    qInstallMessageHandler(before)
    del app


@pytest.fixture
def s(made):
    made.problems.clear()
    yield made.fresh()
    QTest.qWait(30)
    assert [p for p in made.problems if "qml" in p.lower()] == []


ENTER, ESC = Qt.Key.Key_Return, Qt.Key.Key_Escape
CTRL, SHIFT = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier
RIGHT = Qt.MouseButton.RightButton
SIZES = [(1266, 689), (1100, 640)]


def held(s, k):
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent
    QGuiApplication.sendEvent(s.win, QKeyEvent(QEvent.Type.KeyPress, k, Qt.KeyboardModifier.NoModifier, "", True))
    QTest.qWait(20)


# ---------------------------------------------------------------- the keys
@pytest.mark.parametrize("press", [(ENTER,), (Qt.Key.Key_Enter,), (Qt.Key.Key_E, CTRL)])
def test_one_press_exports_once(s, press):
    s.check.after = lambda *w: s.check.set(**WRITING)
    s.key(*press)
    s.key(*press)
    held(s, press[0])
    assert s.calls == [("go",)]


def test_a_held_enter_exports_nothing(s):
    held(s, ENTER)
    assert s.calls == []


def test_enter_meant_for_the_screen_before_exports_nothing(s):
    screen = s.item("workExport")

    def stopped():                           # the writing was stopped
        s.check.set(**WRITING)
        s.check.set()

    def box_closed():
        s.win.setProperty("keysOn", False)
        s.key(ENTER)                         # the box has the keys, not this screen
        s.win.setProperty("keysOn", True)

    def came_back():
        screen.setProperty("visible", False)
        screen.setProperty("visible", True)

    for arrive in (stopped, box_closed, came_back):
        s.long_ago()
        arrive()
        s.key(ENTER)
        assert s.calls == [], arrive
    QTest.qWait(400)
    s.key(ENTER)
    assert s.calls == [("go",)]


def test_escape_goes_back_also_while_writing_and_nothing_stops_it(s):
    s.key(ESC)
    assert s.calls == [("close",)]
    s.fresh(**WRITING)
    s.key(ESC)
    for k in (ENTER, Qt.Key.Key_Space, Qt.Key.Key_Tab, Qt.Key.Key_S, Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_Up, Qt.Key.Key_Down,
              Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Delete):
        s.key(k, wait=5)
    assert s.calls == [("close",)]


def test_the_cards_by_key(s):
    s.key(Qt.Key.Key_2)
    s.key(Qt.Key.Key_1)                      # already picked: nothing to change
    s.key(Qt.Key.Key_Down)
    s.key(Qt.Key.Key_Up)
    assert s.calls == [("pick", "chapters"), ("pick", "chapters")]
    s.fresh(**NO_PARTS)
    s.key(Qt.Key.Key_1)
    s.key(Qt.Key.Key_Up)                     # the card that is off is not picked by any way
    s.click("workPick_both")
    assert s.calls == []
    s.fresh(**PAPERS)
    s.key(Qt.Key.Key_2)
    s.key(Qt.Key.Key_Down)
    assert s.calls == []


def test_the_folders_by_key(s):
    s.key(Qt.Key.Key_Left)
    s.key(Qt.Key.Key_Right)
    assert s.calls == [("layout", "part")]
    s.fresh(layouts=[])
    s.key(Qt.Key.Key_Right)
    assert s.calls == []


def test_the_names_scroll_by_key_also_while_writing(s):
    for more in ({}, WRITING):
        s.fresh(**more)
        files = s.item("workExportNames")
        s.key(Qt.Key.Key_PageDown)
        one = files.property("contentY")
        s.key(Qt.Key.Key_End)
        end = files.property("contentY")
        assert 0 < one < end and abs(end + files.height() - files.property("contentHeight")) < 2
        s.key(Qt.Key.Key_PageUp)
        assert files.property("contentY") < end
        s.key(Qt.Key.Key_Home)
        assert files.property("contentY") == 0


def test_the_menu_key_and_keys_that_are_not_ours(s):
    s.key(Qt.Key.Key_Menu)
    assert s.menu()[:2] == ("where", -1)
    for k, mod in ((Qt.Key.Key_Z, CTRL), (Qt.Key.Key_Y, CTRL), (Qt.Key.Key_F12, Qt.KeyboardModifier.NoModifier),
                   (Qt.Key.Key_F1, Qt.KeyboardModifier.NoModifier), (Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)):
        s.key(k, mod)
    assert s.win.property("passed") == 5 and s.calls == []


# ---------------------------------------------------------------- the presses
def test_every_button(s):
    s.click("workPick_chapters")
    s.click("workSegment_both")
    s.click("workSegment_chapter")           # picked already
    for l in LINES:
        s.click("workLineButton_" + l["key"])
    s.click("workExportMain")
    s.click("workExportBack")
    s.click("workAnotherFolder")
    s.click("workOutputSettings")
    assert s.calls == [("pick", "chapters"), ("layout", "both"), *[("line", l["key"]) for l in LINES], ("go",), ("close",)]
    assert s.asked() == ["chooseFolder", "output"]
    assert s.item("workBesideBook", need=False) is None
    s.fresh(where=dict(path="E:\\Out", note="", chosen=True, reachable=True))
    s.click("workBesideBook")
    assert s.calls == [("besideBook",)]


def test_a_press_that_changes_the_lines_does_no_harm(s):
    s.check.after = lambda *w: s.check.set(lines=LINES[1:], choices=CARDS[::-1], layouts=LAYOUTS[:2])
    s.click("workLineButton_questions")
    s.click("workPick_chapters")
    s.click("workSegment_part")
    assert len(s.calls) == 3


def test_blocked_is_grey_and_says_why(s):
    s.fresh(**BLOCKED)
    main = s.item("workExportMain")
    assert not main.property("enabled")
    s.key(ENTER)
    s.click(main)
    assert s.calls == [] and s.app.said == ["Every chapter is left out."] * 2
    s.click("workLineButton_block")
    assert s.calls == [("line", "block")]


def test_writing(s):
    s.fresh(**WRITING)
    assert s.item("workExportMain", need=False) is None
    assert s.item("workExportDoing").property("text") == "Writing file 40 of 101"
    for name in ("workPick_chapters", "workSegment_part", "workAnotherFolder", "workOutputSettings"):
        s.click(name)
    assert s.calls == [] and s.asked() == []
    s.click("workExportStop")
    assert s.calls == [("stop",)]
    s.check.s["progress"].update(stopping=True)
    s.check.moved.emit()
    QTest.qWait(30)
    assert s.item("workExportDoing").property("text") == "Stopping…"
    s.click("workExportStop")
    assert s.calls == [("stop",)]
    s.click("workExportBack")
    assert s.calls == [("stop",), ("close",)]


def test_the_second_half_of_a_double_click_on_export_does_not_stop_it(s):
    s.fresh(**WRITING)
    stop = s.item("workExportStop").mapToScene(QPointF(20, 20)).toPoint()
    s.fresh()
    left, top, right, bottom = box_of(s.item("workExportMain"))
    assert left < stop.x() < right and top < stop.y() < bottom       # they do share the place
    s.check.after = lambda *w: s.check.set(**WRITING) if w == ("go",) else None
    QTest.mouseClick(s.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, stop)
    QTest.qWait(30)
    QTest.mouseClick(s.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, stop)
    QTest.qWait(30)
    assert s.calls == [("go",)]


def test_the_file_being_written_stays_in_sight(s):
    s.fresh(**WRITING)
    files = s.item("workExportNames")
    for row in (26, 40, 63):
        s.check.s["progress"].update(row=row)
        s.check.moved.emit()
        QTest.qWait(20)
        y = files.property("contentY")
        assert y <= row * 26 and (row + 1) * 26 <= y + files.height() + 1


def test_back_to_checking_stays_in_its_place_while_writing(s):
    at = box_of(s.item("workExportBack"))
    s.fresh(**WRITING)
    assert box_of(s.item("workExportBack")) == at


# ---------------------------------------------------------------- the menus
def test_right_click_menus(s):
    s.click("workFile_2", RIGHT, at=(60, 10))
    assert s.menu()[:2] == ("files", 2)
    s.click("workLineRow_unread", RIGHT, at=(100, 10))
    where, row, x, y = s.menu()
    left, top, *_ = box_of(s.item("workLineRow_unread"))
    assert (where, row) == ("line", 2) and abs(x - left - 100) <= 1 and abs(y - top - 10) <= 1
    s.click("workWhere", RIGHT, at=(400, 10))
    assert s.menu()[:2] == ("where", -1)
    s.click("workWherePath", RIGHT, at=(40, 8))
    assert s.menu()[:2] == ("where", -1)
    for place in ((10, 5), (700, 60)):
        s.win.setProperty("menu", "")
        s.click("workExport", RIGHT, at=place)
        assert s.menu()[:2] == ("", -1)
    s.click("workExportRight", RIGHT, at=(200, 420))
    assert s.menu()[:2] == ("", -1) and s.calls == []


# ---------------------------------------------------------------- the words
def test_the_words_come_as_they_are(s):
    s.fresh(files=names(2, LONG), lines=[line("block", "unread", "a < b & c", "“" + LONG + "”")])
    w = next(i for i in walk(s.item("workLineRow_block")) if i.objectName() == "workLineWords")
    assert w.property("text") == "<b>a &lt; b &amp; c</b> “" + LONG.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;") + "”"
    assert w.property("lineCount") > 1 and not w.property("truncated")
    assert any(LONG in t for t in s.words("workExportNames"))


def test_a_sign_for_each_kind_and_quiet_when_done(s):
    from PySide6.QtGui import QColor
    s.fresh(lines=[*CLEAR, line("running", "wait", "", "The parts are still being found.")])
    row = s.item("workLineRow_starts")
    sign = next(i for i in walk(row) if i.property("st") == "seen")
    words = next(i for i in walk(row) if i.objectName() == "workLineWords")
    assert shown(sign) and words.property("color") == QColor("#455357")
    assert s.item("workLineButton_starts", need=False) is None
    assert any(i.property("name") == "history" and shown(i) for i in walk(s.item("workLineRow_running")))
    s.fresh()
    for key, st in (("questions", "check"), ("starts", "new"), ("unread", "unread")):
        assert any(i.property("st") == st and shown(i) for i in walk(s.item("workLineRow_" + key)))


def test_a_long_path_is_cut_in_the_middle_and_copied_whole(s):
    s.fresh(**FULL)
    path, whole = s.item("workWherePath"), FULL["where"]["path"]
    text = path.property("text")
    assert "…" in text and text.startswith("D:\\") and text.endswith(BOOK[-8:]) and text != whole
    assert box_of(path)[2] <= box_of(s.item("workBesideBook"))[0]
    clip = QGuiApplication.clipboard()
    clip.setText("mine")
    s.key(Qt.Key.Key_C, CTRL)                # nothing marked: not ours
    assert clip.text() == "mine" and s.win.property("passed") == 1
    p = path.mapToScene(QPointF(40, 8)).toPoint()
    QTest.mouseDClick(s.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
    QTest.qWait(30)
    assert path.property("selectedText")
    assert s.win.activeFocusItem().objectName() == "workView"       # Enter still means Export
    path.selectAll()
    s.key(Qt.Key.Key_C, CTRL)
    assert clip.text() == whole
    path.deselect()


def test_a_folder_that_is_not_there_says_so(s):
    s.fresh(where=dict(path="X:\\Gone", note="", chosen=True, reachable=False))
    assert s.item("workWhereNote").property("text") == "The folder cannot be reached: X:\\Gone"
    s.fresh(where=dict(path="X:\\Gone", note="The app's own words.", chosen=True, reachable=False))
    assert s.item("workWhereNote").property("text") == "The app's own words."


# ---------------------------------------------------------------- it fits, everywhere
STATES = {"plain": {}, "papers": PAPERS, "noparts": NO_PARTS, "writing": WRITING, "blocked": BLOCKED, "full": FULL,
          "clear": dict(lines=CLEAR), "empty": dict(lines=[], choices=[], layouts=[], foot="")}


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("name", STATES)
def test_nothing_is_cut_off_or_overlaps(s, size, name):
    s.fresh(size, files=[] if name == "empty" else names(60, LONG if name == "full" else "Partnership"), **STATES[name])
    w, h = size
    root = s.item("workExport")
    side = s.item("workExportRight")
    assert side.width() == (400 if w < 1180 else 480)
    for i in walk(root):
        size_ = i.property("font").pixelSize() if i.property("font") is not None and i.property("text") else 13
        assert size_ >= 13, i.property("text")
    for n in ("workExportMain", "workExportBack", "workExportStop"):
        i = s.item(n, need=False)
        if i:
            a, b, c, d = box_of(i)
            assert w - side.width() <= a and c <= w and d <= h and i.height() >= (32 if n.endswith("Stop") else 44)
    left = s.item("workExportLeft")
    s.item("workExportNames")
    assert s.item("workExportNames").height() >= 103
    # all on the left can be reached: what does not fit is reached by scrolling the whole side
    left.setProperty("contentY", max(0, left.property("contentHeight") - left.height()))
    QTest.qWait(10)
    assert box_of(s.item("workOutputSettings"))[3] <= h
    assert box_of(s.item("workOutputSettings"))[2] <= w - side.width()
    left.setProperty("contentY", 0)
    # the lines never lie over the buttons, and the last one can be reached
    flick = s.item("workLinesFlick")
    assert box_of(flick)[3] <= box_of(s.item("workExportBack"))[1] - 46
    s.key(Qt.Key.Key_PageDown, SHIFT)
    s.key(Qt.Key.Key_PageDown, SHIFT)
    s.key(Qt.Key.Key_PageDown, SHIFT)
    rows = [i for i in walk(flick) if i.objectName().startswith("workLineRow_")]
    if rows:
        assert box_of(rows[-1])[3] <= box_of(flick)[3] + 1
        for a, b in zip(rows, rows[1:]):
            assert box_of(a)[3] <= box_of(b)[1] + 1
    cards = [i for i in walk(root) if i.objectName().startswith("workPick_")]
    for card in cards:
        texts = [i for i in card.childItems() if i.property("text")]
        for t in texts:
            assert t.property("implicitHeight") <= card.height()
        for a in texts:
            for b in texts:
                assert a is b or a.x() >= b.x() + b.width() or b.x() >= a.x() + a.width()


def test_the_usual_book_needs_no_scrolling_of_the_whole_side(s):
    for size in SIZES:
        s.fresh(size)
        left = s.item("workExportLeft")
        assert left.property("contentHeight") <= left.height()


def test_the_real_object_has_every_name_used_here():
    """A slot that is not there is only a line in the log, and the button does nothing."""
    import re
    from splitplus.ui.exportvm import ExportCheck
    meta = ExportCheck.staticMetaObject
    names_ = {meta.property(i).name() for i in range(meta.propertyCount())}
    names_ |= {bytes(meta.method(i).name()).decode() for i in range(meta.methodCount())}
    text = (QML / "WorkExport.qml").read_text("utf-8")
    used = set(re.findall(r"\b(?:root\.)?check\.(\w+)", text))
    assert {"go", "stop", "close", "pick", "layout", "line", "besideBook", "files", "lines", "choices"} <= used
    assert used <= names_, used - names_


# ---------------------------------------------------------------- the segments alone, as Settings uses them
def test_segments_with_plain_words_and_the_keys(s):
    seg = next(i for i in walk(s.win.contentItem()) if i.objectName() == "alone")
    seg.setProperty("visible", True)
    try:
        QTest.qWait(30)
        assert seg.height() > 60             # 200 px: they wrap, nothing is cut
        seg.forceActiveFocus()
        for k in (Qt.Key.Key_Right, Qt.Key.Key_Right, Qt.Key.Key_Left, Qt.Key.Key_Left, Qt.Key.Key_Left):
            s.key(k)
        assert seg.property("got") == "210" and s.calls == []
    finally:
        s.item("workView").forceActiveFocus()
        seg.setProperty("visible", False)


# ---------------------------------------------------------------- with the real app.exportCheck: keys in, files on the disk
def test_from_the_keys_to_the_files(made, tmp_path):
    from tests import test_export_check as real
    desk = real.Desk(tmp_path).start()
    made.problems.clear()
    app = App(desk.x)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("app", app)
    comp = QQmlComponent(engine)
    comp.setData(SCREEN, QUrl.fromLocalFile(str(QML / "x.qml")))
    try:
        desk.add("Book", real.book())
        desk.x.open("")
        win = comp.create()
        assert win is not None, comp.errorString()
        s = Screen(engine, win, app, None, made.problems)
        win.requestActivate()
        QTest.qWait(450)
        s.item("workView").forceActiveFocus()
        QTest.qWait(30)
        assert s.item("workExportMain").property("text") == "Export 11 files"          # 4 chapters, and 4 + 3 parts
        s.key(Qt.Key.Key_Right)              # a folder for each part
        assert s.item("workSegment_part").property("on")
        s.key(Qt.Key.Key_2)                  # chapters only: the folders for the parts are not asked
        assert s.item("workExportMain").property("text") == "Export 4 files" and not s.item("workSegment_part", need=False)
        s.key(Qt.Key.Key_1)
        names_ = desk.listed()
        if os.environ.get("SPLITPLUS_SHOTS"):
            win.grabWindow().save(str(Path(os.environ["SPLITPLUS_SHOTS"]) / "real.png"))
        s.key(ENTER)
        assert desk.x.stage in ("writing", "done"), (desk.x.stage, desk.b.said)
        assert real.wait_until(lambda: desk.x.stage == "done", 90), desk.x.progress
        assert real.there(desk.x.where["path"]) == names_ and len(names_) == 11
        assert [p for p in made.problems if "qml" in p.lower()] == []
        win.close()
        win.deleteLater()
        QTest.qWait(50)
    finally:
        engine.deleteLater()
        QTest.qWait(50)
        desk.b.shutdown()


# ---------------------------------------------------------------- pictures, only when asked for (SPLITPLUS_SHOTS=folder)
@pytest.mark.skipif(not os.environ.get("SPLITPLUS_SHOTS"), reason="pictures are made only when asked for")
def test_pictures(s):
    out = Path(os.environ["SPLITPLUS_SHOTS"])
    for name, more in STATES.items():
        for w, h in SIZES:
            for dark in (False, True):
                s.fresh((w, h), dark=dark, files=names(16, LONG if name == "full" else "Partnership"), wait=150, **more)
                s.win.grabWindow().save(str(out / f"{name}-{w}{'-dark' if dark else ''}.png"))
