"""After an export in the new screens (28 Dec 2026): WorkDone.qml (finished, and every ready book), WorkAgain.qml
(files are already in the folder), WorkFiles.qml (the names) and WorkBarLine.qml.

Tried with a stand-in for app.exportCheck that holds the agreed names (docs/redesign/plans/PLAN3.md, 2a) and
writes down what it is asked for. The one that matters most: Replace, which writes over his files, is
never reached by a key or by the second press of a double press.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest
from PySide6.QtCore import Property, QEvent, QObject, QPoint, QPointF, Qt, QtMsgType, QUrl, Signal, Slot, qInstallMessageHandler
from PySide6.QtGui import QKeyEvent
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from splitplus.ui.app import create_app
from splitplus.ui.listmodel import DictListModel
from tests.test_export_check import book as a_book, desk, there  # noqa: F401
from tests.test_ui_wiring import own_appdata, qapp, wait_until  # noqa: F401

QML = Path(__file__).parent.parent / "splitplus" / "ui" / "qml"
FILE_KEYS = ["name", "folder", "inset", "now", "path"]
BOOK_KEYS = ["uid", "name", "count", "where", "why", "ok", "notes"]
FOLDER = "D:\\Books\\12A_WB_TB_ABC_2025-26"
LONG = "Accounting for Partnership Firms with a very long name that goes on and on and does not end where anybody hoped, volume 2"
KINDS = ["Theory", "MCQs", "Assertion-Reason", "Case-Based", "Exercises"]


# ---------------------------------------------------------------- the stand-in
def file(name, inset=False, folder=False, now=False):
    return dict(name=name, folder=folder, inset=inset, now=now, path=FOLDER)


def names(chapters=16, now=-1):
    rows = []
    for n in range(1, chapters + 1):
        stem = f"12A_WB_TB_ABC_2025-26 - Ch-{n:02d} - {LONG if n == 3 else 'Admission of a Partner'}"
        rows.append(file(stem + ".pdf"))
        rows.append(file(stem, folder=True))
        rows += [file(f"{stem} - {k}.pdf", inset=True) for k in KINDS]
    if now >= 0:
        rows[now]["now"] = True
    return rows


def book(uid, name, count="101 files", where=FOLDER, why="", ok=True, notes=()):
    return dict(uid=uid, name=name, count=count, where=where, why=why, ok=ok, notes=list(notes))


def line(key, sign, strong="", text="", button="", page=0):
    return dict(key=key, sign=sign, strong=strong, text=text, button=button, page=page)


LINES = [line("unread", "unread", "Page 247 could not be read.", "It is saved as it is in the book, in chapter 13. Scan it again if "
              "you need the words.", "Show it", 247), line("questions", "check", "", "8 questions left open", "Answer them"),
         line("starts", "new", "", "16 starts not looked at", "Look at them"),
         line("notsaved", "page", "", "Not saved: front pages 1 to 12"),
         line("sample", "seen", "", "Sample pages were compared with the book: all the same")]
AGAIN = dict(on=True, folder=FOLDER, keepName="12A_WB_TB_ABC_2025-26 (2)", over=97, overNames=[f["name"] for f in names(2) if not f["folder"]],
             changed=0, changedNames=[], gone=0, goneNames=[], missing=0, missingNames=[], why="")
NEXT = "Sample Papers 12 PQR 2026"


def main(text="", keys="Enter", on=True, why=""):
    return dict(text=text, keys=keys, on=on, why=why)


def finished(**more):
    return {**dict(
        stage="done", head=dict(title="101 files written", sub="16 chapters and 85 parts of Accountancy 12 ABC 2025-26", notes=[]),
        where=dict(path=FOLDER, note="", chosen=False, reachable=True), lines=LINES, main=main(NEXT), next=dict(uid=2, name=NEXT)), **more}


def failed(**more):
    return finished(**{**dict(
        head=dict(title="Export did not finish", sub="Accountancy 12 ABC 2025-26",
                  notes=["The line of the part “MCQs” in chapter 4 lies on print. Move it to a white gap, then export again.",
                         "17 files were written before it stopped. They stay in the folder."]),
        main=main("Try again"), next=dict(uid=0, name=""), lines=LINES[1:3]), **more})


def ready(**more):
    return {**dict(stage="all", head=dict(title="3 books are ready", sub="", notes=[]), main=main("Export 3 books"), lines=[],
                   next=dict(uid=0, name=""), where={}), **more}


READY = [book(1, "Accountancy 12 ABC 2025-26"), book(2, "Business Studies 12 DEF " + LONG, "24 files", "D:\\Books\\a\\very\\long\\folder\\" + "x" * 90),
         book(3, "Economics 11 JKL 2026", "9 files"), book(4, NEXT, "", "", "It still has 2 questions.", ok=False),
         book(5, "Maths 10 MNO", "", "", "It is already split. Export it by itself, to say what happens to the files there.", ok=False)]
WRITTEN = [book(1, "Accountancy 12 ABC 2025-26", notes=["Page 40 is damaged: it is saved as a picture.", "3 parts left out."]), book(2, "Economics 11 JKL 2026", "9 files"),
           book(3, "Maths 10 MNO", "", "", "The disk is full. 4 files were written before it stopped.", ok=False)]


class Check(QObject):
    told = Signal()
    moved = Signal()
    asked = Signal()

    def __init__(self):
        super().__init__()
        self.d = finished()
        self.calls: list[tuple] = []
        self.does: dict = {}
        self._takes = True
        self._progress = dict(f=.4, text="Book 2 of 3: Economics 11 JKL 2026", tip="Economics - Ch-02.pdf", stopping=False)
        self._again = dict(AGAIN)
        self.file_model = DictListModel(FILE_KEYS, self)
        self.file_model.set_rows(names())
        self.book_model = DictListModel(BOOK_KEYS, self)
        self.book_model.set_rows(READY)

    def show(self, d, books=None, files=None):
        self.d = d
        if books is not None:
            self.book_model.set_rows(books)
        if files is not None:
            self.file_model.set_rows(files)
        self.told.emit()

    def ask(self, **more):
        self._again = {**AGAIN, **more}
        self.told.emit()
        self.asked.emit()

    def step(self, **more):
        self._progress = {**self._progress, **more}
        self.moved.emit()

    stage = Property(str, lambda s: s.d["stage"], notify=told)
    takes = Property(bool, lambda s: s._takes, notify=told)
    head = Property("QVariantMap", lambda s: s.d["head"], notify=told)
    where = Property("QVariantMap", lambda s: s.d["where"], notify=told)
    lines = Property("QVariantList", lambda s: s.d["lines"], notify=told)
    main = Property("QVariantMap", lambda s: s.d["main"], notify=told)
    next = Property("QVariantMap", lambda s: s.d["next"], notify=told)
    progress = Property("QVariantMap", lambda s: s._progress, notify=moved)
    again = Property("QVariantMap", lambda s: s._again, notify=told)
    files = Property(QObject, lambda s: s.file_model, constant=True)
    books = Property(QObject, lambda s: s.book_model, constant=True)

    def _did(self, *what):
        self.calls.append(what)
        if what[0] in self.does:
            self.does[what[0]](*what[1:])

    @Slot()
    def go(self): self._did("go")
    @Slot()
    def stop(self): self._did("stop")
    @Slot()
    def close(self): self._did("close")
    @Slot(str)
    def answer(self, what): self._did("answer", what)
    @Slot(str)
    def line(self, key): self._did("line", key)
    @Slot(str)
    def openFolder(self, path): self._did("openFolder", path)
    @Slot(str)
    def menuDo(self, what): self._did("menuDo", what)


class App(QObject):
    message = Signal(str)

    def __init__(self, check):
        super().__init__()
        self._c = check

    exportCheck = Property(QObject, lambda s: s._c, constant=True)


SCREEN = b"""import QtQuick
import QtQuick.Window
Window {
    id: win
    visible: true; width: 1266; height: 689; color: Press.bg
    property var asked: []
    property var menus: []
    property bool dark: false
    property alias arrivedAt: done.arrivedAt
    property alias openedAt: again.openedAt
    onDarkChanged: Theme.dark = dark
    FocusScope {
        anchors.fill: parent; focus: true
        Keys.onPressed: e => e.accepted = done.handle(e, !!(e.modifiers & Qt.ControlModifier), !!(e.modifiers & Qt.ShiftModifier), !!(e.modifiers & Qt.AltModifier))
        WorkDone { id: done; y: 44; width: parent.width; height: parent.height - 44
            onAsk: (what) => win.asked = win.asked.concat([what])
            onMenuAsked: (where, row, item, x, y) => win.menus = win.menus.concat([[where, row]]) }
    }
    WorkAgain { id: again }
    function follow(n) { find(done, "workFiles").follow(n) }
    function find(item, name) {
        for (const c of item.children) { if (c.objectName === name) return c; const d = find(c, name); if (d) return d }
        return null
    }
}"""

WARNED: list[str] = []


@pytest.fixture(scope="module")
def engine():
    create_app()
    e = QQmlApplicationEngine()
    yield e


class Screen:
    def __init__(self, engine, check=None):
        self.check = check or Check()
        self.app = App(self.check)
        self.said: list[str] = []
        self.app.message.connect(self.said.append)
        engine.rootContext().setContextProperty("app", self.app)
        c = QQmlComponent(engine)
        c.setData(SCREEN, QUrl.fromLocalFile(str(QML / "Tried.qml")))
        self.win = c.create()
        assert self.win is not None, c.errorString()
        self._keep = c
        self.win.requestActivate()
        QTest.qWaitForWindowExposed(self.win, 3000)
        self.wait()

    def wait(self, ms=30):
        QTest.qWait(ms)

    def js(self, name):
        v = self.win.property(name)
        return v.toVariant() if hasattr(v, "toVariant") else v

    def items(self, seen=True):
        todo = [self.win.contentItem()]
        while todo:
            it = todo.pop(0)
            if seen and not it.isVisible():
                continue
            yield it
            todo += it.childItems()

    def find(self, name):
        return next((i for i in self.items() if i.objectName() == name), None)

    def place(self, name):
        it = self.find(name)
        assert it is not None, name
        return it.mapToScene(QPointF(it.width() / 2, it.height() / 2)).toPoint()

    def press(self, name, button=Qt.MouseButton.LeftButton):
        QTest.mouseClick(self.win, button, Qt.KeyboardModifier.NoModifier, self.place(name))
        self.wait()

    def key(self, k, mod=Qt.KeyboardModifier.NoModifier, held=False):
        if held:
            for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                QApplication.sendEvent(self.win, QKeyEvent(kind, k, mod, "", True, 1))
        else:
            QTest.keyClick(self.win, k, mod)
        self.wait()

    def settle(self):                        # as if he had been here for a while
        self.win.setProperty("arrivedAt", 0)
        self.win.setProperty("openedAt", 0)

    def just(self, what):
        """As if it had come up this moment, however slow the PC is; and it had noted the time by itself."""
        assert abs(time.time() * 1000 - self.win.property(what)) < 20000, "the time was not noted"
        self.win.setProperty(what, time.time() * 1000 + 60000)

    def words(self):
        return "\n".join(str(i.property("text")) for i in self.items() if i.property("text") and i.width() > 0)

    def show(self, d, **more):
        self.check.show(d, **more)
        self.wait(60)
        self.settle()


@pytest.fixture()
def s(engine):
    WARNED.clear()
    before = qInstallMessageHandler(lambda kind, _c, text: WARNED.append(text) if kind in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg) else None)
    one = Screen(engine)
    one.settle()
    yield one
    one.win.close()
    one.win.deleteLater()
    QTest.qWait(10)
    qInstallMessageHandler(before)
    bad = [w for w in WARNED if ".qml" in w]
    assert not bad, bad


Enter, Esc = Qt.Key.Key_Return, Qt.Key.Key_Escape


# ---------------------------------------------------------------- these files are already in the folder
def test_enter_keeps_both_and_a_held_or_early_enter_does_nothing(s):
    s.check.ask()
    s.wait()
    s.just("openedAt")
    s.key(Enter)
    s.key(Enter, held=True)
    assert s.check.calls == [] and s.find("workAgainKeep")
    s.settle()
    s.key(Enter, held=True)
    assert s.check.calls == []
    s.key(Enter)
    assert s.check.calls == [("answer", "keep")] and not s.find("workAgainKeep")


def test_no_key_reaches_replace(s):
    s.check.ask(missing=4, missingNames=["a.pdf"])
    s.wait()
    s.settle()
    for k in (Qt.Key.Key_Space, Qt.Key.Key_R, Qt.Key.Key_Delete, Qt.Key.Key_Y, Qt.Key.Key_Right, Qt.Key.Key_Left):
        for mod in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.AltModifier):
            s.key(k, mod)
    assert s.check.calls == []
    for _ in range(8):                       # wherever Tab takes him, Space and Enter never replace
        s.key(Qt.Key.Key_Tab)
        s.key(Qt.Key.Key_Space)
    s.key(Enter)
    assert s.check.calls == [("answer", "keep")]


def test_replace_needs_a_press_that_began_on_it_after_the_box_was_there(s):
    s.check.ask()
    s.wait()
    s.just("openedAt")
    s.press("workAgainReplace")
    at = s.place("workAgainReplace")
    QTest.mouseDClick(s.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at)
    s.wait()
    assert s.check.calls == [] and s.find("workAgainReplace")
    # held down since before: the press counts, not when it is let go
    QTest.mousePress(s.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at)
    s.settle()
    QTest.mouseRelease(s.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at)
    s.wait()
    assert s.check.calls == []
    s.press("workAgainReplace")
    assert s.check.calls == [("answer", "replace")]


def test_a_double_press_on_what_opens_the_box_never_answers_it(s):
    """The second press of the pair lands wherever the box has put its buttons."""
    s.check.ask(missing=4)
    s.wait()
    s.just("openedAt")
    for name in ("workAgainReplace", "workAgainMissing", "workAgainKeep"):
        s.press(name)
    assert s.check.calls == []
    QTest.mouseClick(s.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(5, 400))   # beside it
    s.wait()
    assert s.check.calls == [] and s.find("workAgainKeep")


@pytest.mark.parametrize("how", ["key", "button"])
def test_cancel_answers_cancel_once(s, how):
    s.check.ask()
    s.wait()
    s.settle()
    s.key(Esc) if how == "key" else s.press("workAgainCancel")
    assert s.check.calls == [("answer", "cancel")] and not s.find("workAgainKeep")
    s.check.ask()                            # and it can be asked again
    s.wait()
    s.settle()
    s.key(Enter)
    assert s.check.calls == [("answer", "cancel"), ("answer", "keep")]


def test_only_the_missing_files(s):
    s.check.ask(missing=4, missingNames=["a.pdf", "b.pdf", "c.pdf", "d.pdf"])
    s.wait()
    s.settle()
    assert "4 files are not there" in s.words() and "Only the missing 4 files" in s.words()
    s.press("workAgainMissing")
    assert s.check.calls == [("answer", "missing")]
    s.check.ask(missing=1, missingNames=["a.pdf"], why="the files there were made from an older plan")
    s.wait()
    assert "Not possible: the files there were made from an older plan." in s.words() and s.find("workAgainMissing") is None
    s.key(Esc)
    s.check.ask()
    s.wait()
    assert "missing" not in s.words()


def test_what_replace_does_is_said_before_he_presses_it(s):
    s.check.ask(over=1, overNames=["a.pdf"], changed=2, changedNames=["mine.pdf", "notes.pdf"], gone=6, goneNames=[f"old {n}.pdf" for n in range(6)])
    s.wait()
    w = s.words()
    assert "1 file is written over." in w and "You changed 2 files there since the last export." in w and "Replace loses those changes:" in w
    assert "mine.pdf" in w and "6 old files of the last export are removed" in w and "old 3.pdf" in w and "old 4.pdf" not in w and "and 2 more" in w
    s.key(Esc)
    s.check.ask(over=-1, overNames=[])       # the list could not be made: said in general, never "none"
    s.wait()
    assert "Files with the same names are written over" in s.words() and "No file is written over" not in s.words()
    s.key(Esc)
    s.check.ask()
    s.wait()
    assert "You changed" not in s.words() and "removed" not in s.words()


def test_the_box_stays_shut_in_the_old_screens_and_shuts_when_nothing_is_asked_any_more(s):
    s.check._takes = False
    s.check.ask()
    s.wait()
    assert s.find("workAgainKeep") is None
    s.check._takes = True
    s.check.ask()
    s.wait()
    s.check._again = {**AGAIN, "on": False}
    s.check.told.emit()
    s.wait()
    assert s.find("workAgainKeep") is None and s.check.calls == []


@pytest.mark.parametrize("size", [(1266, 689), (1100, 640), (1100, 480)])
def test_a_long_box_scrolls_and_its_buttons_stay(s, size):
    s.win.resize(*size)
    s.check.ask(folder="D:\\" + "Books of the year\\" * 12, keepName=LONG, changed=9, changedNames=[LONG + ".pdf"] * 9, gone=30, goneNames=[LONG] * 30,
                missing=120, missingNames=[LONG] * 120)
    s.wait(60)
    flick = s.find("workAgainText")
    assert flick.property("contentHeight") > flick.height()
    for n in ("Cancel", "Missing", "Replace", "Keep"):
        b = s.find("workAgain" + n)
        p = b.mapToScene(QPointF(0, 0))
        assert p.x() >= 0 and p.x() + b.width() <= size[0] and p.y() + b.height() <= size[1]
        assert p.y() >= flick.mapToScene(QPointF(0, flick.height())).y()
    s.key(Qt.Key.Key_End)
    assert abs(flick.property("contentY") - (flick.property("contentHeight") - flick.height())) < 1
    s.key(Qt.Key.Key_PageUp)
    assert flick.property("contentY") < flick.property("contentHeight") - flick.height()
    s.key(Qt.Key.Key_Home)
    assert flick.property("contentY") == 0
    s.key(Qt.Key.Key_Down)
    assert flick.property("contentY") > 0


# ---------------------------------------------------------------- finished
def test_finished_leads_on_to_the_next_book(s):
    assert "101 files written" in s.words() and "Next in your list" in s.words() and NEXT in s.words()
    s.key(Enter, held=True)
    assert s.check.calls == []
    s.key(Enter)
    s.press("workDoneMain")
    assert s.check.calls == [("go",), ("go",)]
    s.press("workDoneSecond")
    s.key(Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier)
    assert s.js("asked") == ["addBooks", "addBooks"]
    s.key(Esc)
    assert s.check.calls[-1] == ("close",)


def test_an_enter_or_a_press_meant_for_the_screen_before_is_not_an_answer(s):
    s.check.show(ready(), books=READY)
    s.wait()
    s.just("arrivedAt")
    s.key(Enter)
    s.press("workDoneMain")
    assert s.check.calls == []
    s.check.show({**ready(), "stage": "allWriting"})      # Stop now lies where the button was
    s.wait()
    s.just("arrivedAt")
    s.press("workDoneStop")
    assert s.check.calls == []
    s.check.show(finished())
    s.wait()
    s.just("arrivedAt")
    s.key(Enter)
    s.press("workDoneMain")
    s.press("workDoneSecond")
    assert s.check.calls == [] and s.js("asked") == []


def test_no_other_book_left(s):
    s.show(finished(main=main("Add another book"), next=dict(uid=0, name="")))
    assert "Next in your list" not in s.words() and s.find("workDoneSecond") is None
    s.key(Enter)
    s.press("workDoneMain")
    assert s.js("asked") == ["addBooks", "addBooks"] and s.check.calls == []


def test_an_export_that_did_not_finish(s):
    s.show(failed())
    w = s.words()
    assert "lies on print" in w and "17 files were written before it stopped" in w and "Next in your list" not in w
    assert s.find("workDoneOther") is None
    s.press("workDoneSecond")
    s.press("workDoneMain")
    assert s.check.calls == [("close",), ("go",)] and s.js("asked") == []
    s.show(failed(where=dict(path="E:\\Gone", reachable=False)))
    s.press("workDoneOther")
    assert s.js("asked") == ["chooseFolder"]
    s.check.calls.clear()
    s.key(Qt.Key.Key_O)                      # a folder that is not there is not opened
    s.press("workDoneOpen")
    assert s.check.calls == []


def test_open_the_folder_and_the_lines(s):
    s.key(Qt.Key.Key_O)
    s.press("workDoneOpen")
    assert s.check.calls == [("openFolder", FOLDER)] * 2
    s.press("workLineButton_unread")
    s.press("workLineButton_questions")
    assert s.check.calls[2:] == [("line", "unread"), ("line", "questions")]


def test_a_button_that_cannot_act_says_why(s):
    s.show(finished(main=main("Try again", on=False, why="An export is running."), next=dict(uid=0, name="")))
    assert s.find("workDoneWhy") and "An export is running." in s.words()
    s.key(Enter)
    s.press("workDoneMain")
    assert s.said == ["An export is running."] and s.check.calls == []


def test_the_path_is_cut_in_the_middle_and_whole_when_he_marks_it(s):
    path = "D:\\" + "Books of the year\\" * 12 + "12A"
    s.show(finished(where=dict(path=path, reachable=True)))
    box = s.find("workDonePath")
    assert "…" in box.property("text") and box.property("text").endswith("12A")
    s.press("workDonePath")
    assert box.property("text") == path
    s.key(Enter)                             # and Enter is still the button's
    assert s.check.calls == [("go",)]


# ---------------------------------------------------------------- the names
def test_the_names_scroll_by_key_and_keep_their_place_when_a_line_changes(s):
    files = s.find("workFiles")
    assert files.property("count") == len(names())
    s.key(Qt.Key.Key_End)
    assert files.property("contentY") > 1000
    s.key(Qt.Key.Key_Home)
    assert files.property("contentY") == files.property("originY")
    s.key(Qt.Key.Key_PageDown)
    s.key(Qt.Key.Key_Down)
    y = files.property("contentY")
    assert y > files.height() - 60
    s.check.show(finished(), files=names(now=3))
    s.wait()
    assert files.property("contentY") == y


def test_follow_keeps_the_file_being_written_in_sight_but_not_against_him(s):
    files = s.find("workFiles")

    def seen(row):
        y = row * 26 + files.property("originY") - files.property("contentY")
        return -1 <= y <= files.height() - 25
    for row in (0, 12, 40, 80):
        s.win.follow(row)
        s.wait()
        assert seen(row), row
    s.key(Qt.Key.Key_Home)                   # he goes to read the first ones
    s.win.follow(81)
    s.win.follow(82)
    s.wait()
    assert seen(0) and not seen(82)
    s.key(Qt.Key.Key_End)
    s.win.follow(110)
    s.wait()
    assert seen(110)
    s.win.follow(9999)
    s.win.follow(-1)
    s.wait()
    assert seen(110)


def test_300_names_are_not_300_items(s):
    s.show(finished(), files=names(60))
    rows = [i for i in s.items(seen=False) if i.objectName().startswith("workFile_")]
    assert s.find("workFiles").property("count") == 420 and 15 < len(rows) < 60


# ---------------------------------------------------------------- every book that is ready
def test_the_ready_books_are_shown_first(s):
    s.show(ready(), books=READY)
    w = s.words()
    assert "3 books are ready" in w and "Left out" in w and "It still has 2 questions." in w and "24 files" in w
    assert s.find("workBook_0") and s.find("workBook_3") is None and s.find("workSaid_3") and s.find("workSaid_0") is None
    s.press("workSaidOpen_3")
    assert s.check.calls == [("menuDo", "book:4")]
    s.check.calls.clear()
    s.key(Enter)
    s.key(Esc)
    assert s.check.calls == [("go",), ("close",)]


def test_no_book_is_ready(s):
    s.show(ready(head=dict(title="No book is ready", sub="", notes=[]), main=main("")), books=READY[3:])
    assert s.find("workDoneMain") is None
    s.key(Enter)
    s.press("workDoneSecond")
    assert s.check.calls == [("close",)]


def test_while_the_books_are_written_only_the_button_stops_it(s):
    s.show({**ready(), "stage": "allWriting"}, books=READY)
    assert "Book 2 of 3: Economics 11 JKL 2026" in s.words() and s.find("workDoneMain") is None
    s.key(Enter)
    s.key(Qt.Key.Key_Space)
    assert s.check.calls == []
    s.key(Esc)
    assert s.check.calls == [("close",)]     # only goes back: the writing goes on
    bar = s.find("workBarFill")
    assert abs(bar.width() / bar.parentItem().width() - .4) < .01
    s.press("workDoneStop")
    assert s.check.calls[-1] == ("stop",)
    s.check.step(stopping=True)
    s.wait()
    s.press("workDoneStop")
    assert "Stopping…" in s.words() and s.check.calls.count(("stop",)) == 1


def test_after_the_run_the_failed_ones_come_first(s):
    s.show(ready(stage="allDone", head=dict(title="2 books written", sub="", notes=[]), main=main(NEXT), next=dict(uid=9, name=NEXT)), books=WRITTEN)
    bad, good = s.find("workSaid_2"), s.find("workSaid_0")
    assert bad.mapToScene(QPointF(0, 0)).y() < good.mapToScene(QPointF(0, 0)).y() and s.find("workSaid_1") is None
    assert "The disk is full" in s.words() and "3 parts left out." in s.words() and "Next in your list" in s.words()
    s.press("workBookOpen_0")
    assert s.check.calls == [("openFolder", FOLDER)]
    s.show({**s.check.d}, books=[WRITTEN[1]])
    assert "Nothing." in s.words()


# ---------------------------------------------------------------- everywhere
def test_right_click_and_the_menu_key(s):
    right = Qt.MouseButton.RightButton
    s.press("workFile_2", right)
    s.press("workDoneWhere", right)
    s.press("workLineRow_questions", right)
    s.press("workDoneTitle", right)
    s.key(Qt.Key.Key_Menu)
    s.show(ready(), books=READY)
    s.press("workBook_1", right)
    s.press("workSaid_4", right)
    s.key(Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
    assert [tuple(m) for m in s.js("menus")] == [("files", 2), ("where", -1), ("line", 1), ("", -1), ("where", -1), ("book", 1), ("book", 4), ("", -1)]


@pytest.mark.parametrize("size", [(1266, 689), (1100, 640)])
@pytest.mark.parametrize("which", ["done", "failed", "all", "allWriting", "allDone"])
def test_everything_fits(s, size, which):
    s.win.resize(*size)
    many = [line(f"w{n}", "unread", "", f"Page {n} is damaged: it is saved as a picture of the page. " + LONG) for n in range(12)]
    long = dict(title=LONG, sub="16 chapters and 85 parts of " + LONG, notes=["They went to a new folder, because " + LONG] * 3)
    d = {"done": finished(head=long, lines=many, main=main(LONG), next=dict(uid=2, name=LONG)), "failed": failed(head=long),
         "all": ready(), "allWriting": {**ready(), "stage": "allWriting"},
         "allDone": ready(stage="allDone", main=main(LONG), next=dict(uid=2, name=LONG))}[which]
    s.show(d, books=(WRITTEN if which == "allDone" else READY) * 6)
    for i in s.items():
        name, p = i.objectName(), i.mapToScene(QPointF(0, 0))
        font = i.property("font")
        if font is not None and i.property("text") and hasattr(font, "pixelSize"):
            assert font.pixelSize() >= 13, i.property("text")
        if name in ("workDoneMain", "workDoneSecond", "workDoneStop", "workDoneOpen", "workDoneTitle"):
            assert p.x() >= 0 and p.y() >= 44 and p.x() + i.width() <= size[0] and p.y() + i.height() <= size[1], name
    assert s.find("workDoneMain" if which != "allWriting" else "workDoneStop")
    if which == "done":
        assert s.find("workFiles").height() >= 4 * 26
        known, main_button = s.find("workDoneLines"), s.find("workDoneMain")
        assert known.height() > 100
        assert known.mapToScene(QPointF(0, known.height())).y() < main_button.mapToScene(QPointF(0, 0)).y()


def test_the_real_object_has_every_name_these_screens_read():
    from splitplus.ui.exportvm import ExportCheck
    mo = ExportCheck.staticMetaObject
    props = {mo.property(i).name() for i in range(mo.propertyCount())}
    assert {"stage", "takes", "head", "where", "lines", "main", "next", "progress", "again", "files", "books"} <= props
    slots = {bytes(mo.method(i).methodSignature()).decode() for i in range(mo.methodCount())}
    assert {"go()", "stop()", "close()", "answer(QString)", "line(QString)", "openFolder(QString)", "menuDo(QString)", "told()", "moved()", "asked()"} <= slots


# ---------------------------------------------------------------- with the real object, real PDFs and real files
def test_a_real_export_its_question_and_every_answer(desk, engine):  # noqa: F811
    first, second = desk.add("ABC 2026", a_book()), desk.add("DEF 2026", a_book())
    desk.b.selectBook(desk.b._entries.index(first))
    s, x = Screen(engine, desk.x), desk.x
    try:
        x.open("chapters")
        desk.write()
        s.wait(60)
        s.settle()
        folder = Path(x.where["path"])
        made = there(folder)
        assert x.stage == "done" and len(made) > 1 and f"{len(made)} files written" in s.words() and "Next in your list" in s.words()
        assert "DEF 2026" in s.find("workDoneMain").property("text")
        s.key(Qt.Key.Key_O)
        assert [Path(p) for p in desk.opened] == [folder]

        # his own note in one file, another one gone: the question says both, before anything is touched
        mine, gone = folder / made[0], folder / made[1]
        mine.write_bytes(mine.read_bytes() + b"% mine")
        gone.unlink()
        noted, others = mine.read_bytes(), {p: p.stat().st_mtime_ns for p in folder.rglob("*.pdf")}
        x.open("chapters")
        x.go()
        s.wait(60)
        w = s.words()
        assert "You changed 1 file there since the last export." in w and mine.name in w and "1 file is not there." in w
        s.settle()
        s.key(Esc)
        assert x.stage == "check" and {p: p.stat().st_mtime_ns for p in folder.rglob("*.pdf")} == others

        def answer(how):
            x.go()
            s.wait(60)
            s.settle()
            how()
            assert wait_until(lambda: x.stage == "done", 90), (x.stage, desk.b.said)
            s.wait(60)
            s.settle()
        answer(lambda: s.press("workAgainMissing"))
        assert there(folder) == made and mine.read_bytes() == noted and "1 file written" in s.words()
        x.open("chapters")
        answer(lambda: s.key(Enter))         # keeps both: the folder of before is as it was
        beside = Path(x.where["path"])
        assert beside != folder and there(beside) == made and mine.read_bytes() == noted
        x.open("chapters")
        answer(lambda: s.press("workAgainReplace"))
        assert Path(x.where["path"]) == folder and there(folder) == made and mine.read_bytes() != noted

        s.key(Enter)                         # and on to the next book
        assert desk.b._entry() is second and x.stage == ""
        x.openAll()                          # the first is written already: "Open it" stands beside it, and opens that one
        s.wait(60)
        row = next(i for i, r in enumerate(x.books.rows) if r["uid"] == first.uid)
        assert "1 book is ready" in s.words() and not x.books.rows[row]["ok"]
        s.press(f"workSaidOpen_{row}")
        assert desk.b._entry() is first and x.stage == ""
    finally:
        s.win.close()
        s.win.deleteLater()
        QTest.qWait(10)
