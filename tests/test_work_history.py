"""The place "History" of the new screens (WorkHistory.qml), over the app's own history object.

The window here stands in for WorkView: it hands the keys to the piece first, writes down what the
piece did not want, and takes the keys back when a box or a menu has closed. Every split is made up
and lives in tmp_path; nothing is opened (stand-ins write down what would have been)."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QObject, QPoint, QPointF, Qt, QtMsgType, QUrl, qInstallMessageHandler  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.library import Library  # noqa: E402
from splitplus.library.history import SplitRecord  # noqa: E402
from splitplus.ui.app import QML_DIR  # noqa: E402
from splitplus.ui.libraryvm import History  # noqa: E402
from tests.test_history_inside import ABC, DEF, NOTES, OLD, settled, shelf, write_record  # noqa: E402,F401
from tests.test_ui_wiring import make_backend, make_book, own_appdata, qapp, ready, wait_until  # noqa: E402,F401

K, NONE, CTRL, SHIFT = Qt.Key, Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier
ALT, RIGHT = Qt.KeyboardModifier.AltModifier, Qt.MouseButton.RightButton
SOURCE = b"""import QtQuick
import QtQuick.Window
Window { id: w; objectName: "win"; visible: true; color: Press.bg; width: 1266; height: 645
    property var told: []
    property var passed: []
    property bool dark: app.darkLook
    onDarkChanged: Theme.dark = dark
    FocusScope { id: view; objectName: "workView"; anchors.fill: parent; focus: true
        Keys.onPressed: (ev) => {
            const c = !!(ev.modifiers & Qt.ControlModifier), s = !!(ev.modifiers & Qt.ShiftModifier), a = !!(ev.modifiers & Qt.AltModifier)
            if (!piece.handle(ev, c, s, a)) w.passed = [...w.passed, ev.key]
            ev.accepted = true
        }
        WorkHistory { id: piece; anchors.fill: parent
            onBack: w.told = [...w.told, "back"]
            onAsk: (what) => { w.told = [...w.told, "ask " + what] }
            onSplitChapterFile: (f) => { w.told = [...w.told, "cut " + f] }
        }
    }
    onActiveFocusItemChanged: Qt.callLater(function() {
        if (piece.busy) return
        for (let p = w.activeFocusItem; p; p = p.parent) if (p === view) return
        piece.forceActiveFocus()
    })
}"""


def every(item):
    for c in item.childItems():
        if c.isVisible():
            yield c
            yield from every(c)


class Screen:
    def __init__(self, engine, win, b):
        self.engine, self.win, self.b, self.vm = engine, win, b, b.historyVm
        self.item = win.findChild(QObject, "workHistory")
        self.list = win.findChild(QObject, "workHistoryList")

    def all(self, name, inside=None):
        return [c for c in every(inside or self.item) if c.objectName() == name]

    def one(self, name, inside=None):
        got = self.all(name, inside)
        assert len(got) == 1, (name, len(got))
        return got[0]

    def rows(self):
        got = self.all("workHistoryRow")
        return sorted(got, key=lambda r: r.y())

    def row(self, title):
        return next(r for r in self.rows() if r.property("title") == title)

    def words(self, name, inside=None):
        return self.one(name, inside).property("text")

    def front(self):
        return next((r.property("title") for r in self.rows() if r.property("inFront")), None)

    def click(self, item, fx=0.5, fy=0.5, button=Qt.MouseButton.LeftButton, times=1):
        p = item.mapToScene(QPointF(fx * item.width(), fy * item.height()))
        at = QPoint(round(p.x()), round(p.y()))
        if times == 2:
            QTest.mouseDClick(self.win, button, NONE, at)
        else:
            QTest.mouseClick(self.win, button, NONE, at)
        QTest.qWait(60)

    def key(self, *keys, mods=NONE):
        for k in keys:
            QTest.keyClick(self.win, k, mods)
            QTest.qWait(30)

    def told(self):
        got = self.win.property("told")
        got = got.toVariant() if hasattr(got, "toVariant") else got
        self.win.setProperty("told", [])
        return list(got)

    def passed(self):
        got = self.win.property("passed")
        got = got.toVariant() if hasattr(got, "toVariant") else got
        self.win.setProperty("passed", [])
        return [k for k in map(K, got) if k not in (K.Key_Control, K.Key_Shift, K.Key_Alt)]

    def menu(self):
        """The entries of the menu that is open: words -> (id, on)."""
        m = self.win.findChild(QObject, "workHistoryMenu")
        assert wait_until(lambda: m.property("opened"), 5)
        lines = m.property("lines")
        lines = lines.toVariant() if hasattr(lines, "toVariant") else lines
        return m, {x["text"]: x for x in lines if x.get("text")}

    def pick(self, id):  # noqa: A002
        m, _ = self.menu()
        e = next(e for e in every(self.win.contentItem()) if e.objectName() == f"workEntry_{id}")
        self.click(e)
        assert wait_until(lambda: not m.property("visible"), 5)
        QTest.qWait(40)

    def box(self):
        return self.win.findChild(QObject, "workHistoryAsk")

    def answer(self, name):
        assert wait_until(lambda: self.box().property("opened"), 5)
        button = next(e for e in every(self.win.contentItem()) if e.objectName() == name)
        self.click(button)


@pytest.fixture
def screens(qapp):  # noqa: F811
    problems, made = [], []

    def heard(kind, _context, text):
        if kind not in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg):
            problems.append(text)
    qInstallMessageHandler(heard)

    def make(b, size=(1266, 645)):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("app", b)
        c = QQmlComponent(engine)
        c.setData(SOURCE, QUrl.fromLocalFile(str(QML_DIR / "try.qml")))
        win = c.create()
        assert win is not None, c.errorString()
        win.resize(*size)
        QTest.qWait(150)
        made.append((engine, c, win))
        return Screen(engine, win, b)
    yield make
    for engine, _c, win in made:
        win.close()
        win.deleteLater()
        QTest.qWait(30)
        engine.deleteLater()
    QTest.qWait(30)
    qInstallMessageHandler(None)
    assert problems == []


def many(tmp_path, n, name="Book {i:03d}"):
    lib = Library.open(tmp_path / "library.json")
    for i in range(1, n + 1):
        folder = tmp_path / "out" / f"b{i}"
        if i % 2:
            folder.mkdir(parents=True)
        lib.records.append(SplitRecord(f"fp:{i}", str(tmp_path / (name.format(i=i) + ".pdf")), str(folder),
                                       f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}T10:00:00", i))
    lib.save()
    return lib


def add(lib, b, name, day="2026-12-20"):
    """Another book is finished meanwhile: its split comes first, every other number moves by one."""
    lib.records.append(SplitRecord(f"fp:{name}", f"C:/x/{name}.pdf", "C:/x/out", f"{day}T10:00:00", 2))
    b.historyVm.refresh()


def sources(lib):
    return [Path(r.source_path).stem for r in lib.records]


TITLE = {}                                       # file name -> the title the list shows


@pytest.fixture
def screen(screens, shelf):  # noqa: F811
    b, vm, lib, out = shelf
    s = screens(b)
    s.lib, s.out = lib, out
    TITLE.update({r["name"]: r["title"] for r in vm._rows})
    return s


# ------------------------------------------------------------------ what it says

def test_the_roles_are_the_ones_the_screen_reads_by_number():
    assert History._KEYS == ["index", "name", "title", "group", "dateText", "filesText", "folder", "exists", "lines", "more"]


def test_words_rows_and_the_first_in_front(screen):
    s = screen
    assert s.words("workHistorySaid") == "4 splits on this PC, newest first"
    assert [r.property("name") for r in s.rows()] == [NOTES, OLD, DEF, ABC]
    assert s.front() == TITLE[NOTES]
    first = s.rows()[0]
    assert s.words("workHistoryFolder", first) == str(s.out / NOTES)
    assert "3 files" in s.words("workHistoryFacts", first) and "Other books" not in s.words("workHistoryFacts", first)
    assert s.words("workHistoryOpenFolder", first) == "Folder gone" and not s.one("workHistoryOpenFolder", first).isEnabled()
    assert s.words("workHistoryOpenFolder", s.rows()[1]) == "Open the folder"
    # one filled button: the one Enter presses
    assert [r.property("title") for r in s.rows() if s.one("workHistoryOpen", r).property("look") == "main"] == [s.front()]
    assert s.words("workHistoryBack") == "Back"           # no book is open
    s.click(s.one("workHistoryByName"))
    assert s.vm.sortByName and s.words("workHistorySaid") == "4 splits on this PC, by name"
    assert s.one("workHistoryByName").property("on") and not s.one("workHistoryNewest").property("on")
    assert s.front() == s.rows()[0].property("title")
    s.click(s.one("workHistoryNewest"))
    assert not s.vm.sortByName
    assert s.told() == [] and s.b.said == []


def test_an_empty_history(screens, make_backend, tmp_path):  # noqa: F811
    b = make_backend(library=Library.open(tmp_path / "library.json"))
    s = screens(b)
    assert s.words("workHistoryNoneTitle") == "No books split yet"
    assert s.words("workHistoryNoneText") == "Each book you export is listed here, so the same book added again is recognised."
    assert s.words("workHistorySaid") == "Books split on this PC"
    assert s.all("workHistorySearch") == s.all("workHistoryNoneClear") == s.all("workHistoryRow") == []
    s.key(K.Key_Return, K.Key_Down, K.Key_Menu, K.Key_PageDown, K.Key_End, K.Key_Right)
    assert s.told() == s.passed() == [] and not s.item.property("busy")
    s.key(K.Key_Escape)
    assert s.told() == ["back"]
    add(b.library(), b, "First")                          # the first book is done while he looks at it
    QTest.qWait(50)
    assert s.front() == "First" and s.words("workHistorySaid") == "1 split on this PC, newest first"


# ------------------------------------------------------------------ opening a book again

def test_a_press_picks_and_a_double_press_or_the_button_or_enter_opens(screen):
    s = screen
    path = s.lib.records[1].source_path                             # where the record says the book lies
    Path(path).parent.mkdir()
    make_book(Path(path))
    row = s.row(TITLE[DEF])
    s.click(s.one("workHistoryPress", row), 0.3)
    assert s.front() == TITLE[DEF] and s.b.listed_paths() == [] and s.told() == [] and s.b.said == []
    s.click(s.one("workHistoryPress", row), 0.3, times=2)
    assert s.told() == ["back"] and [os.path.normcase(p) for p in s.b.listed_paths()] == [os.path.normcase(path)]
    s.click(s.one("workHistoryOpen", row))
    assert s.told() == ["back"] and len(s.b.listed_paths()) == 1        # in the list already: only shown
    s.key(K.Key_Return)
    assert s.told() == ["back"] and s.passed() == []
    assert s.words("workHistoryBack") == "Back to the book"
    # its PDF has gone: the app says so, and he stays here
    s.key(K.Key_Down)
    assert s.front() == TITLE[ABC]
    s.key(K.Key_Enter)
    assert s.told() == [] and "no longer at" in s.b.said[-1]
    s.click(s.one("workHistoryPress", s.row(TITLE[OLD])), 0.3, times=2)
    assert s.told() == [] and OLD in s.b.said[-1]
    (e,) = s.b._entries
    assert wait_until(lambda: ready(s.b, e))


def test_a_held_enter_opens_once(screen):
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtGui import QKeyEvent
    for _ in range(3):
        QCoreApplication.sendEvent(screen.win, QKeyEvent(QEvent.Type.KeyPress, K.Key_Return, NONE, "\r", True))
        QCoreApplication.sendEvent(screen.win, QKeyEvent(QEvent.Type.KeyPress, K.Key_Escape, NONE, "", True))
    assert screen.b.said == [] and screen.told() == []


# ------------------------------------------------------------------ the search

def type_in(s, text):
    for c in text:
        QTest.keyClick(s.win, c)
    settled(s.vm)
    QTest.qWait(80)


def test_search_a_line_and_back_out(screen):
    s, out = screen, screen.out
    (out / ABC / "Ch-04 - Ledger" / "MCQs.pdf").unlink()
    write_record(out / DEF, [(n, f"Goodwill and other things with a very long name indeed, number {n}", ["MCQs"])
                             for n in range(1, 9)])
    s.key(K.Key_F, mods=CTRL)
    box = s.one("workHistorySearch")
    assert box.property("activeFocus")
    assert box.property("placeholderText") == "Find a book, chapter, part, class or folder"
    type_in(s, "mcqs")
    assert s.vm.filterText == "mcqs" and s.words("workHistorySaid") == "2 of 4 splits"
    assert s.words("workHistoryInside") == "1 book could not be searched inside"
    assert len(s.all("workHistoryLine")) == 7 and s.words("workHistoryLinesMore") == "and 3 more"
    assert len(s.all("workHistoryGone")) == 1 and s.front() == s.rows()[0].property("title")
    # letters are letters: nothing went to the app; typing on in the middle stays where it is
    assert s.passed() == [] and box.property("activeFocus")
    s.key(K.Key_Backspace)
    s.key(K.Key_Backspace, K.Key_Backspace, K.Key_Backspace)
    type_in(s, "mqs")
    s.key(K.Key_Left, K.Key_Left)
    type_in(s, "c")
    assert box.property("text") == s.vm.filterText == "mcqs" and box.property("cursorPosition") == 2

    lines = sorted(s.all("workHistoryLine"), key=lambda x: x.mapToScene(QPointF(0, 0)).y())
    good, dead = lines[5], lines[6]
    path = str(out / ABC / "Ch-01 - Goodwill" / "MCQs.pdf")
    s.click(good)
    assert s.b.revealed == [path] and not box.property("activeFocus") and s.front() == TITLE[ABC]
    QTest.qWait(500)
    s.click(good, times=2)
    assert s.b.revealed == [path] * 2                     # Explorer opens once
    s.click(dead)
    s.click(dead, times=2)
    s.click(s.one("workHistoryLinesMore"), times=2)
    assert s.b.revealed == [path] * 2 and s.b.said == [] and s.b.listed_paths() == [] and s.told() == []

    s.click(good, 0.2, button=RIGHT)
    _, entries = s.menu()
    assert list(entries) == ["Open the file", "Show in folder"] and all(e["on"] for e in entries.values())
    assert s.item.property("busy")
    s.pick("file")
    assert s.b.opened_folders == [path] and not s.item.property("busy")
    s.click(good, 0.2, button=RIGHT)
    s.pick("show")
    assert s.b.revealed == [path] * 3
    s.click(dead, 0.2, button=RIGHT)
    m, entries = s.menu()
    assert [e["on"] for e in entries.values()] == [False, False]
    s.key(K.Key_Escape)
    assert wait_until(lambda: not m.property("visible"), 5)

    # Esc: first the search, then the place
    s.key(K.Key_Escape)
    assert s.vm.filterText == "" and s.told() == [] and s.vm.shownCount == 4 and s.all("workHistoryLine") == []
    s.key(K.Key_Escape)
    assert s.told() == ["back"] and s.passed() == []


def test_esc_in_the_box_clears_it_and_gives_the_keys_back(screen):
    s = screen
    s.click(s.one("workHistorySearch"))
    type_in(s, "ledger")
    box = s.one("workHistorySearch")
    s.key(K.Key_Escape)
    assert s.vm.filterText == box.property("text") == "" and not box.property("activeFocus") and s.told() == []
    s.key(K.Key_F, mods=CTRL)
    type_in(s, "ledger")
    s.click(s.one("workHistoryClear"))
    assert s.vm.filterText == box.property("text") == ""
    s.key(K.Key_F, mods=CTRL)
    type_in(s, "ledger")
    s.key(K.Key_Return)                                   # Enter in the box: to what was found, nothing opens
    assert not box.property("activeFocus") and s.b.said == [] and s.vm.filterText == "ledger"
    s.key(K.Key_Return)
    assert "no longer at" in s.b.said[-1]


def test_nothing_found(screen):
    s = screen
    s.key(K.Key_F, mods=CTRL)
    type_in(s, "nothing like this")
    assert s.words("workHistoryNoneTitle") == "No splits match “nothing like this”"
    assert s.words("workHistoryNoneText") == "Try fewer words, or part of the book's, chapter's or part's name."
    assert s.words("workHistoryNoneInside") == "1 book could not be searched inside"
    assert s.all("workHistoryRow") == [] and s.item.property("front") == -1
    s.key(K.Key_Down, K.Key_Return, K.Key_Menu)
    assert s.told() == s.b.said == []
    s.click(s.one("workHistoryNoneClear"))
    assert s.vm.filterText == "" and len(s.rows()) == 4 and s.front() == TITLE[NOTES]


def test_looking_is_never_called_no_match(screen, monkeypatch):
    import threading
    s, gate = screen, threading.Event()
    real = s.vm._insides.look
    monkeypatch.setattr(s.vm._insides, "look", lambda *a: (gate.wait(20), real(*a))[1])
    s.vm.setFilter("zzz")
    QTest.qWait(50)
    try:
        assert s.words("workHistoryNoneTitle") == "Looking inside the books…"
        assert s.words("workHistoryNoneText") == "Their chapters and parts are being read."
        assert s.all("workHistoryNoneInside") == []
    finally:
        gate.set()
    settled(s.vm)
    assert s.words("workHistoryNoneTitle") == "No splits match “zzz”"


def test_the_found_lines_by_keyboard(screen):
    s = screen
    s.vm.setFilter("theory")
    settled(s.vm)
    QTest.qWait(50)
    assert len(s.rows()) == 2
    top = s.rows()[0]
    n = len(s.all("workHistoryLine", top))
    assert n >= 1
    s.key(K.Key_Right)
    assert s.item.property("line") == 0
    # the word Enter stands on what Enter does now
    assert s.words("workHistoryLineDoes") == "Show in folder  Enter"
    assert {b.property("look") for b in s.all("workHistoryOpen")} == {""}
    s.key(K.Key_Return)
    assert len(s.b.revealed) == 1 and s.told() == []
    s.key(K.Key_Menu)
    assert "Show in folder" in s.menu()[1]
    s.key(K.Key_Escape)
    s.key(K.Key_Up)
    assert s.item.property("line") == -1 and s.front() == top.property("title")
    s.key(K.Key_Right)
    s.key(*[K.Key_Down] * n)                              # past the last line: the next book
    assert s.item.property("line") == -1 and s.front() != top.property("title")
    s.key(K.Key_Right, K.Key_Left)
    assert s.item.property("line") == -1


# ------------------------------------------------------------------ the menu and the question

def test_the_row_menu_calls_what_it_says(screen):
    s = screen
    row = s.row(TITLE[OLD])
    s.click(s.one("workHistoryPress", row), 0.3, button=RIGHT)
    m, entries = s.menu()
    assert list(entries) == ["Open again", "Open the folder", "Cut a chapter file of it…", "Take it off the history…"]
    assert entries["Open again"]["keys"] == "Enter" and s.front() == TITLE[OLD] and s.told() == s.b.said == []
    s.pick("folder")
    assert s.b.opened_folders == [str(s.out / OLD)]
    s.click(s.one("workHistoryMore", row))
    s.pick("cut")
    assert s.told() == ["cut " + QUrl.fromLocalFile(str(s.out / OLD)).toString()]
    s.key(K.Key_Menu)
    s.pick("open")
    assert OLD in s.b.said[-1] and "no longer at" in s.b.said[-1]
    s.key(K.Key_F10, mods=SHIFT)
    s.menu()
    s.key(K.Key_Escape)
    s.key(K.Key_Down)                                     # the keys are back on the list
    assert s.front() == TITLE[DEF]
    s.click(s.one("workHistoryOpenFolder", s.row(TITLE[DEF])))
    assert s.b.opened_folders[-1] == str(s.out / DEF)
    # its folder has gone: said, and the picker opens where he last was (an empty address)
    s.click(s.one("workHistoryPress", s.row(TITLE[NOTES])), 0.3, button=RIGHT)
    s.pick("cut")
    assert s.told() == ["cut "] and "no longer there" in s.b.said[-1]


def test_taking_a_split_off_asks_and_enter_and_esc_keep_it(screen):
    s = screen
    for out_of_it in (K.Key_Escape, K.Key_Return, "button"):
        s.click(s.one("workHistoryMore", s.row(TITLE[DEF])))
        s.pick("off")
        assert wait_until(lambda: s.box().property("opened"), 5) and s.item.property("busy")
        QTest.qWait(320)
        s.answer("workAskMain") if out_of_it == "button" else s.key(out_of_it)
        assert not s.box().property("visible") and len(s.lib.records) == 4 and s.b.said == []
    assert s.box().property("heading") == "Take this off the history?"
    assert s.box().property("text") == (
        f"“{TITLE[DEF]}” will be taken off this list. Its chapter files and the book stay where they are; nothing on "
        "disk is deleted.\n\nIf this was its only split, Split+ will no longer recognise the book as already split.")
    s.click(s.one("workHistoryMore", s.row(TITLE[DEF])))
    s.pick("off")
    s.answer("workAskSecond")
    assert sources(s.lib) == [ABC, OLD, NOTES] and (s.out / DEF).is_dir()
    assert s.front() == TITLE[ABC]                        # the next one, not back to the top
    s.key(K.Key_Up)
    assert s.front() == TITLE[OLD]


def test_a_book_finished_while_the_question_is_open_never_takes_another_split_off(screen):
    s = screen
    s.click(s.one("workHistoryMore", s.row(TITLE[DEF])))
    s.pick("off")
    add(s.lib, s.b, "Finished meanwhile")
    assert s.front() == TITLE[DEF]
    s.answer("workAskSecond")
    assert sources(s.lib) == [ABC, OLD, NOTES, "Finished meanwhile"]
    # and with the menu open
    s.click(s.one("workHistoryMore", s.row(TITLE[OLD])))
    s.menu()
    add(s.lib, s.b, "And another", "2026-12-21")
    s.pick("folder")
    assert s.b.opened_folders == [str(s.out / OLD)]


def test_the_split_asked_about_has_gone_nothing_else_is_taken_off(screen):
    s = screen
    s.click(s.one("workHistoryMore", s.row(TITLE[DEF])))
    s.pick("off")
    s.lib.records[:] = [r for r in s.lib.records if DEF not in r.source_path]
    s.vm.refresh()
    before = sources(s.lib)
    s.answer("workAskSecond")
    assert sources(s.lib) == before and "nothing was taken off" in s.b.said[-1]


def test_two_splits_that_look_the_same_each_goes_by_itself(screen):
    s = screen
    one = s.lib.records[2]
    twin = SplitRecord("fp:twin", one.source_path, one.output_folder, "2026-12-03T18:00:00", one.files)
    s.lib.records.append(twin)
    s.vm.refresh()
    QTest.qWait(50)
    same = [r for r in s.rows() if r.property("title") == TITLE[OLD]]
    assert len(same) == 2
    s.click(s.one("workHistoryMore", same[1]))            # the older of the two
    s.pick("off")
    add(s.lib, s.b, "Finished meanwhile")
    s.answer("workAskSecond")
    assert twin in s.lib.records and one not in s.lib.records


# ------------------------------------------------------------------ the keys

def test_which_keys_go_to_the_app_and_which_go_back_to_the_book_first(screen):
    s = screen
    for k in (K.Key_C, K.Key_P, K.Key_J, K.Key_R, K.Key_L, K.Key_U, K.Key_N, K.Key_Space, K.Key_Delete, K.Key_5):
        s.key(k)
    s.key(K.Key_R, K.Key_U, K.Key_J, K.Key_P, K.Key_Up, K.Key_Down, K.Key_Left, K.Key_Right, K.Key_Return, mods=CTRL)
    assert s.passed() == [] and s.told() == [] and s.b.said == []      # nothing of the book changes unseen
    s.key(K.Key_G, K.Key_W, K.Key_B, K.Key_Tab)           # the places whose keys stand on the bar
    QTest.keyClick(s.win, "?")
    assert s.passed() == [] and s.told() == ["ask allPages", "ask allParts", "ask badPages", "ask table", "ask keys"]
    s.key(K.Key_F1, K.Key_F12)
    assert s.passed() == [K.Key_F1, K.Key_F12] and s.told() == []
    s.key(K.Key_O, K.Key_2, K.Key_5, K.Key_6, K.Key_7, mods=CTRL)
    s.key(K.Key_O, K.Key_J, K.Key_P, K.Key_L, mods=CTRL | SHIFT)
    s.key(K.Key_Up, mods=ALT)
    assert len(s.passed()) == 10 and s.told() == []
    for k, mods in ((K.Key_Z, CTRL), (K.Key_Y, CTRL), (K.Key_E, CTRL), (K.Key_W, CTRL), (K.Key_T, CTRL), (K.Key_3, CTRL),
                    (K.Key_F2, NONE), (K.Key_F5, NONE), (K.Key_F8, NONE), (K.Key_F9, NONE)):
        s.key(k, mods=mods)
        assert (s.told(), s.passed()) == (["back"], [k]), k
    s.key(K.Key_4, mods=CTRL)
    assert (s.told(), s.passed()) == (["back"], [])       # Ctrl+4 again leaves
    # in the box: Ctrl+Z is about his typing, never about the book
    s.key(K.Key_F, mods=CTRL)
    s.key(K.Key_Z, K.Key_Z, K.Key_Y, mods=CTRL)
    assert (s.told(), s.passed()) == ([], [])
    s.key(K.Key_E, mods=CTRL)
    assert (s.told(), s.passed()) == (["back"], [K.Key_E])


def test_300_splits_keys_and_his_place_in_the_list(screens, make_backend, tmp_path):  # noqa: F811
    lib = many(tmp_path, 300)
    b = make_backend(library=lib)
    b.historyVm.refresh()
    s = screens(b)

    def seen():
        row = next(r for r in s.rows() if r.property("inFront"))
        y = row.mapToItem(s.list, QPointF(0, 0)).y()
        assert -1 <= y and y + row.height() <= s.list.height() + 1
        return y
    assert len(s.rows()) < 40                             # only what is on the screen is made
    s.key(*[K.Key_Down] * 9)
    assert s.item.property("frontAt") == 9
    seen()
    s.key(K.Key_PageDown)
    assert s.item.property("frontAt") > 13
    seen()
    s.key(K.Key_End)
    assert s.item.property("frontAt") == 299
    seen()
    s.key(K.Key_Down)
    assert s.item.property("frontAt") == 299
    s.key(K.Key_PageUp, K.Key_Up, K.Key_Down, K.Key_Down)
    before, title = seen(), s.front()
    add(lib, b, "Finished meanwhile", "2027-01-01")
    QTest.qWait(60)
    assert s.front() == title and abs(seen() - before) <= 2      # the list did not move under his eyes
    # the same when he has scrolled away from the row in front
    s.list.setProperty("contentY", s.list.property("contentY") - 3000)
    QTest.qWait(50)
    top = {r.property("title"): r.mapToItem(s.list, QPointF(0, 0)).y() for r in s.rows()}
    assert title not in top
    add(lib, b, "Another one", "2027-01-02")
    QTest.qWait(60)
    now = {r.property("title"): r.mapToItem(s.list, QPointF(0, 0)).y() for r in s.rows()}
    shown = [t for t, y in top.items() if 0 <= y < 500]
    assert len(shown) > 3 and all(abs(now[t] - top[t]) <= 2 for t in shown)
    s.key(K.Key_Home)
    assert s.front() == "Another one"
    # coming back to the place: the first again
    s.key(K.Key_End)
    s.item.setProperty("visible", False)
    s.item.setProperty("visible", True)
    QTest.qWait(50)
    assert s.item.property("frontAt") == 0 and seen() >= 0


# ------------------------------------------------------------------ nothing cut off

@pytest.mark.parametrize("size", [(1266, 645), (1100, 596), (848, 596)])
@pytest.mark.parametrize("dark", [False, True])
def test_long_names_and_paths_stay_inside(screens, make_backend, tmp_path, size, dark):  # noqa: F811
    lib = Library.open(tmp_path / "library.json")
    long = "Accounting for Partnership Firms and Companies, the Whole Volume " + "x" * 20
    lib.records.append(SplitRecord("fp:1", f"C:/{long}.pdf", "C:/" + "/".join(["a long folder name"] * 11), "2026-12-01T10:00:00", 1234))
    lib.records.append(SplitRecord("fp:2", "C:/12A_WB_TB_ABC_2025-26_3.pdf", "", "2026-12-02T10:00:00", 1))
    b = make_backend(library=lib)
    b.setDarkLook(dark)
    b.historyVm.refresh()
    s = screens(b, size)
    try:
        for item in every(s.item):
            words = item.property("text")
            if not words or item.width() <= 0:
                continue
            left, right = item.mapToItem(s.item, QPointF(0, 0)).x(), item.mapToItem(s.item, QPointF(item.width(), 0)).x()
            assert left >= 0 and right <= size[0] + 0.5, words
            font = item.property("font")
            assert font is None or font.pixelSize() >= 13, words
            if not item.property("truncated") and item.metaObject().className().startswith("QQuickText"):
                assert item.property("contentWidth") <= item.width() + 1.5, words
        for r in s.rows():
            words, first = s.one("workHistoryTitle", r), s.one("workHistoryOpen", r)
            assert words.mapToItem(s.item, QPointF(words.width(), 0)).x() <= first.mapToItem(s.item, QPointF(0, 0)).x()
        search, said = s.one("workHistorySearch"), s.one("workHistorySaid")
        assert said.mapToItem(s.item, QPointF(said.width(), 0)).x() <= search.mapToItem(s.item, QPointF(0, 0)).x()
        assert search.width() >= 200
        paper = s.win.grabWindow().pixelColor(4, size[1] - 4)
        assert (paper.lightness() < 60) is dark
        if os.environ.get("SPLITPLUS_SHOTS"):
            s.win.grabWindow().save(str(Path(os.environ["SPLITPLUS_SHOTS"]) / f"long_{size[0]}_{dark}.png"))
    finally:
        b.setDarkLook(False)
