"""By chapter in the new screens (WorkByChapter.qml), stage 5 of the redesign.

First with a stand-in for app.byChapter that writes down what it is asked for: every word, key, menu
entry, refusal and size. Then with the real one on made-up split books, beside the old place in
Main.qml: the same presses give the same files. Off-screen; nothing on the user's screen.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf
import pytest
from PySide6.QtCore import Property, QCoreApplication, QObject, QPoint, QPointF, Qt, QtMsgType, QUrl, Signal, Slot, qInstallMessageHandler
from PySide6.QtGui import QWheelEvent
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
from PySide6.QtTest import QTest

from splitplus.library import Library
from splitplus.library.history import SplitRecord
from splitplus.ui.app import create_app
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.models import Backend
from tests.test_chapters import fake_book, make_pdf
from tests.test_ui_wiring import wait_until

QML = Path(__file__).parent.parent / "splitplus" / "ui" / "qml"
K, M = Qt.Key, Qt.KeyboardModifier
LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
SIZES = [(1266, 689), (1100, 640)]
ABC, PQR = "12A_WB_TB_ABC_2025-26_3", "12A_WB_QB_PQR_2"
LONG = "Accounting for Partnership Firms and the Valuation of Goodwill in All Its Forms"


# ---------------------------------------------------------------- the stand-in
def book(i, title="ABC 2025-26 · Vol 3", note="", warn=False, checked=False, enabled=True):
    return dict(index=i, title=title, group="12 Accountancy", detail="26 Dec 2026 · 9 chapters", note=note, warn=warn,
                checked=checked, enabled=enabled)


def member(label="ABC 2025-26 · Ch 2 · Goodwill", reason="title is 91% like Goodwill", on=True, gap="", full=ABC + " - Ch 2 - Goodwill"):
    return dict(label=label, full=full, reason=reason, confirmed=False, on=on, gap=gap)


def match(i, name="Goodwill", kind="sure", state="Sure match", place=0, members=2, checked=True, join=False, kind_text="", have=0):
    ms = members if isinstance(members, list) else [member() for _ in range(members)]
    return dict(index=i, name=name, place=place, kind=kind, stateText=state, members=ms, checked=checked, canJoin=join,
                bookCount=sum(m["on"] for m in ms), kindText=kind_text, kindCount=have)


class Chapters(QObject):
    """app.byChapter with the names of chaptersvm.ChapterFolders; `calls` = what was asked."""
    changed = Signal()
    gatherChanged = Signal()
    askRoot = Signal()
    finished = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.books_model = DictListModel(list(book(0)), self)
        self.groups_model = DictListModel(list(match(0)), self)
        self.calls: list[tuple] = []
        self.v: dict = {}
        self.fresh()

    def fresh(self):
        self.v = dict(subject="12A", job="", progress=0.0, text="", status="", root="", stale=False, note="", choices=["Whole chapters", "MCQs"],
                      gather=0, saved=0)
        self.books_model.set_rows([])
        self.groups_model.set_rows([])
        self.tell()

    def tell(self, books=None, groups=None, **v):
        self.v.update(v)
        if books is not None:
            self.books_model.set_rows(books)
        if groups is not None:
            self.groups_model.set_rows(groups)
        self.changed.emit()
        self.gatherChanged.emit()

    books = Property(QObject, lambda s: s.books_model, constant=True)
    groups = Property(QObject, lambda s: s.groups_model, constant=True)
    bookCount = Property(int, lambda s: len(s.books_model.rows), notify=changed)
    chosenCount = Property(int, lambda s: sum(r["checked"] for r in s.books_model.rows), notify=changed)
    groupCount = Property(int, lambda s: len(s.groups_model.rows), notify=changed)
    tickedCount = Property(int, lambda s: sum(r["checked"] for r in s.groups_model.rows), notify=changed)
    savedCount = Property(int, lambda s: s.v["saved"], notify=changed)
    subject = Property(str, lambda s: s.v["subject"], notify=changed)
    job = Property(str, lambda s: s.v["job"], notify=changed)
    busyNow = Property(bool, lambda s: bool(s.v["job"]), notify=changed)
    progress = Property(float, lambda s: s.v["progress"], notify=changed)
    text = Property(str, lambda s: s.v["text"], notify=changed)
    status = Property(str, lambda s: s.v["status"], notify=changed)
    root = Property(str, lambda s: s.v["root"], notify=changed)
    stale = Property(bool, lambda s: s.v["stale"], notify=changed)
    subjectNote = Property(str, lambda s: s.v["note"], notify=changed)
    gatherChoices = Property("QStringList", lambda s: s.v["choices"], notify=gatherChanged)
    gatherIndex = Property(int, lambda s: s.v["gather"], notify=gatherChanged)
    gatherKind = Property(str, lambda s: s.v["choices"][s.v["gather"]] if s.v["gather"] else "", notify=gatherChanged)

    @Slot()
    def refresh(self): self.calls.append(("refresh",))
    @Slot()
    def match(self): self.calls.append(("match",))
    @Slot()
    def saveTicked(self): self.calls.append(("saveTicked",))
    @Slot()
    def copyFolders(self): self.calls.append(("copyFolders",))
    @Slot()
    def joinAll(self): self.calls.append(("joinAll",))
    @Slot()
    def cancel(self): self.calls.append(("cancel",))
    @Slot(int)
    def joinOne(self, i): self.calls.append(("joinOne", i))
    @Slot(int)
    def setGather(self, i): self.calls.append(("setGather", i))
    @Slot(int)
    def toggleBook(self, i): self.calls.append(("toggleBook", i))
    @Slot(int)
    def toggleGroup(self, i): self.calls.append(("toggleGroup", i))
    @Slot(bool)
    def tickAll(self, on): self.calls.append(("tickAll", on))
    @Slot(int, int)
    def toggleMember(self, i, j): self.calls.append(("toggleMember", i, j))
    @Slot(int, int, int)
    def moveMember(self, i, j, t): self.calls.append(("moveMember", i, j, t))
    @Slot(str)
    def openFolder(self, f): self.calls.append(("openFolder", f))
    @Slot(str)
    def setSubject(self, t):
        self.calls.append(("setSubject", t))
        self.tell(subject=" ".join(t.split()))
    @Slot(int, str)
    def renameGroup(self, i, t): self.calls.append(("renameGroup", i, t))


class App(QObject):
    message = Signal(str)
    hasBookChanged = Signal()

    def __init__(self, vm):
        super().__init__()
        self._vm, self._book = vm, True

    byChapter = Property(QObject, lambda s: s._vm, constant=True)
    hasBook = Property(bool, lambda s: s._book, notify=hasBookChanged)


# As WorkView holds a place: the keys come to the screen, which passes them on; `under` = what came
# through to the working screen's own keys.
SCREEN = b"""import QtQuick
import QtQuick.Window
Window {
    id: win
    visible: true; width: 1266; height: 689; color: Press.bg
    property var asked: []
    property var under: []
    property int backs: 0
    property bool dark: false
    onDarkChanged: Theme.dark = dark
    FocusScope {
        objectName: "workView"; anchors.fill: parent; focus: true
        Keys.onPressed: e => {
            if (e.key === Qt.Key_Control || e.key === Qt.Key_Shift || e.key === Qt.Key_Alt) return
            const c = !!(e.modifiers & Qt.ControlModifier), s = !!(e.modifiers & Qt.ShiftModifier), a = !!(e.modifiers & Qt.AltModifier)
            if (!place.handle(e, c, s, a)) win.under = win.under.concat([(c ? "Ctrl+" : "") + (s ? "Shift+" : "") + (a ? "Alt+" : "") + e.key])
            e.accepted = true
        }
        WorkByChapter { id: place; y: 44; width: parent.width; height: parent.height - 44; keysOn: visible && !busy
            onBack: win.backs++
            onAsk: what => win.asked = win.asked.concat([what]) }
    }
    function show_(on) { place.visible = on }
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


def js(v):
    return v.toVariant() if hasattr(v, "toVariant") else v


class Place:
    """The place in a window of its own, over a stand-in or a real Backend."""

    def __init__(self, app):
        self.app, self.vm = app, app.byChapter
        self.said: list[str] = []
        app.message.connect(self.said.append)
        self.engine = QQmlApplicationEngine()
        self.engine.rootContext().setContextProperty("app", app)
        self.comp = QQmlComponent(self.engine)
        self.comp.setData(SCREEN, QUrl.fromLocalFile(str(QML / "x.qml")))
        self.win = self.comp.create()
        assert self.win is not None, self.comp.errorString()
        QTest.qWait(100)

    def end(self):
        self.win.close()
        self.win.deleteLater()
        QTest.qWait(30)
        self.engine.deleteLater()
        QTest.qWait(30)

    # ---- finding and using what is shown
    def item(self, name, need=True):
        found = [i for i in walk(self.win.contentItem()) if i.objectName() == name and shown(i)]
        assert found or not need, f"{name} is not shown"
        return found[0] if found else None

    def text(self, name):
        return " | ".join(str(i.property("text")) for i in walk(self.item(name)) if i.property("text") and shown(i))

    def click(self, item, button=LEFT, at=None, double=False, mod=M.NoModifier, wait=40):
        item = self.item(item) if isinstance(item, str) else item
        x, y = at or (item.width() / 2, item.height() / 2)
        p = item.mapToScene(QPointF(x, y))
        QTest.mouseClick(self.win, button, mod, QPoint(int(p.x()), int(p.y())))
        if double:
            QTest.mouseDClick(self.win, button, mod, QPoint(int(p.x()), int(p.y())))
        QTest.qWait(wait)

    def key(self, k, mod=M.NoModifier, n=1):
        for _ in range(n):
            QTest.keyClick(self.win, k, mod)
        QTest.qWait(40)

    def type(self, text):
        for c in text:
            QTest.keyClick(self.win, c)
        QTest.qWait(30)

    def under(self):
        v = [str(x) for x in js(self.win.property("under"))]
        self.win.setProperty("under", [])
        return v

    @property
    def focus(self):
        return self.win.activeFocusItem().objectName()

    @property
    def place(self):
        return self.item("workByChapter")

    def ready(self):
        """Past the guard against the second press of a double press."""
        self.place.setProperty("turnedAt", 0)

    # ---- menus and boxes
    def menu(self):
        m = self.win.findChild(QObject, "bycMenu")
        return m

    def entries(self):
        m = self.menu()
        assert wait_until(lambda: m.property("opened"), 5)
        return [(js(l).get("id", ""), js(l).get("text", ""), js(l).get("keys", ""), js(l).get("on", True)) for l in js(m.property("lines"))]

    def choose(self, entry):
        m = self.menu()
        assert wait_until(lambda: m.property("opened"), 5)
        it = next(i for i in walk(m.property("contentItem")) if i.objectName() == "workEntry_" + entry)
        self.click(it)
        QTest.qWait(40)

    def box(self, name):
        return self.win.findChild(QObject, name)

    def answer(self, box, which):
        b = self.box(box)
        assert wait_until(lambda: b.property("opened"), 5)
        it = next(i for i in walk(b.property("contentItem")) if i.objectName() == which)
        self.click(it)


@pytest.fixture(scope="module")
def made():
    problems: list[str] = []
    bad = (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg)
    before = qInstallMessageHandler(lambda t, c, m: problems.append(m) if t in bad else None)
    create_app(["test"])
    vm = Chapters()
    app = App(vm)
    p = Place(app)
    p.problems = problems
    yield p
    p.end()
    qInstallMessageHandler(before)


@pytest.fixture
def s(made):
    p = made
    p.win.show_(True)
    p.win.resize(1266, 689)
    p.win.setProperty("dark", False)
    p.vm.fresh()
    p.vm.tell(books=[book(0, checked=True), book(1, "DEF Question Bank", checked=True), book(2, "GHI", "Could not be read", True, enabled=False)],
              groups=[match(0, "Accounting for Partnership Firms", place=1, kind="saved", state="Saved", checked=False, join=True),
                      match(1, "Goodwill"), match(2, "Admission of a Partner", "check", "Only one book", members=1, checked=False)])
    QTest.qWait(60)
    p.key(K.Key_Tab)                          # wherever the test before stood
    p.click("bycBack")
    p.place.setProperty("inBooks", True)
    p.place.setProperty("bookAt", 0)
    p.place.setProperty("matchAt", 0)
    p.place.setProperty("chipAt", -1)
    p.ready()
    p.win.setProperty("backs", 0)
    p.win.setProperty("asked", [])
    p.under()
    p.vm.calls.clear()
    p.said.clear()
    p.problems.clear()
    yield p
    QTest.qWait(30)
    assert [m for m in p.problems if "qml" in m.lower() or "binding loop" in m.lower()] == []


# ---------------------------------------------------------------- the words
def test_the_books_and_their_notes(s):
    assert s.text("bycBooksTitle") == "Split books" and s.text("bycTicked") == " · 2 ticked"
    assert s.text("bycBook_0") == "ABC 2025-26 · Vol 3 | 12 Accountancy · 26 Dec 2026 · 9 chapters"
    assert s.text("bycBook_2").endswith("Could not be read")
    assert s.item("bycNoBooks", need=False) is None
    s.vm.tell(books=[])
    QTest.qWait(40)
    assert s.item("bycNoBooks").property("text") == \
        "Books you split are listed here. Split a few books of one class first, then tick them."


def test_the_line_under_the_head_says_what_is_in_the_way(s):
    hint = s.item("bycHint")
    s.vm.tell(status="3 chapters: 1 saved before.")
    assert hint.property("text") == "3 chapters: 1 saved before." and not hint.property("warn")
    s.vm.tell(stale=True)
    assert hint.property("text") == "The books or subject changed: press Match again." and hint.property("warn")
    s.vm.tell(note="These books are from 11A and 12A.")
    assert hint.property("text") == "These books are from 11A and 12A."
    s.vm.tell(subject="")
    assert hint.property("text") == "Type a subject first (for example 11A): chapters are matched within one subject."
    assert not s.item("bycMatch").isEnabled()


def test_nothing_matched_yet(s):
    s.vm.tell(groups=[])
    QTest.qWait(40)
    assert s.text("bycEmpty").startswith("No chapters matched yet | Tick split books of one class on the left and press Match the chapters.")
    assert s.item("bycCopy", need=False) is None and s.item("bycSave", need=False) is None
    assert s.item("bycMatch").property("text") == "Match the chapters"
    assert s.item("bycWhere").property("text") == "You choose where chapter folders go the first time."
    assert s.item("bycRoot").property("text") == "Choose…"


def test_a_row_says_its_state_its_place_and_its_books(s):
    texts = s.text("bycMatch_0").split(" | ")
    assert "01" in texts and "Saved" in texts and "One PDF" in texts
    assert "ABC 2025-26 · Ch 2 · Goodwill" in texts and "title is 91% like Goodwill" in texts
    signs = {i: [c for c in walk(s.item(f"bycState_{i}")) if c.property("st") == "check" and shown(c)] for i in range(3)}
    assert [len(signs[i]) for i in range(3)] == [0, 0, 1]         # what is right stays quiet
    assert s.item("bycOne_1", need=False) is None
    s.vm.tell(gather=1, groups=[match(0, members=[member(), member(gap="no MCQs file"), member(on=False, gap="no MCQs file")],
                                      kind_text="MCQs in 1 of 2 books", have=1)])
    QTest.qWait(40)
    assert s.text("bycKind_0") == "MCQs in 1 of 2 books"
    assert "no MCQs file" in s.text("bycChip_0_1") and "title is" in s.text("bycChip_0_2")
    assert s.item("bycGather").property("text") == "MCQs"


def test_one_filled_button_and_it_is_the_next_step(s):
    def mains():
        return [i.objectName() for i in walk(s.place) if i.property("look") == "main" and shown(i)]
    assert mains() == ["bycCopy"] and s.item("bycCopy").property("keys") == ""
    s.vm.tell(stale=True)
    assert mains() == ["bycMatch"] and s.item("bycMatch").property("text") == "Match again"
    s.vm.tell(stale=False, groups=[])
    assert mains() == ["bycMatch"] and s.item("bycMatch").property("keys") == "Enter"


# ---------------------------------------------------------------- presses
def test_each_button_asks_for_its_own_job(s):
    for name, call in (("bycMatch", ("match",)), ("bycSave", ("saveTicked",)), ("bycTickAll", ("tickAll", False)),
                       ("bycJoinAll", ("joinAll",)), ("bycCopy", ("copyFolders",)), ("bycOne_0", ("joinOne", 0)),
                       ("bycTick_1", ("toggleGroup", 1)), ("bycChip_1_1", ("toggleMember", 1, 1)),
                       ("bycBook_1", ("toggleBook", 1))):
        s.vm.calls.clear()
        s.click(name)
        assert s.vm.calls == [call], name
    s.click("bycAddFolder")
    s.click("bycRoot")
    assert js(s.win.property("asked")) == ["splitFolder", "chapterRoot"]
    s.click("bycBack")
    assert s.win.property("backs") == 1


def test_a_press_on_a_row_only_puts_it_in_front(s):
    s.click("bycMatch_1", at=(300, 6), double=True)
    assert s.vm.calls == [] and s.place.property("matchAt") == 1 and not s.place.property("inBooks")


def test_the_drop_down_gives_its_choice(s):
    s.vm.tell(gather=1)
    s.click("bycGather")
    assert s.entries() == [("g0", "Whole chapters", "", True), ("g1", "MCQs", "now", True)]
    s.choose("g0")
    assert s.vm.calls == [("setGather", 0)]


# ---------------------------------------------------------------- nothing is copied by accident
@pytest.mark.parametrize("name", ["bycCopy", "bycJoinAll", "bycOne_0"])
def test_a_double_press_starts_one_job_and_does_not_stop_it(s, name):
    def start():
        s.vm.tell(job="copying", text="Copying…", progress=.1)
    b = s.item(name)
    p = b.mapToScene(QPointF(b.width() / 2, b.height() / 2))
    at = QPoint(int(p.x()), int(p.y()))
    QTest.mouseClick(s.win, LEFT, M.NoModifier, at)
    start()                                                        # as the app does at once
    QTest.qWait(1)
    QTest.mouseDClick(s.win, LEFT, M.NoModifier, at)
    s.click("bycStop")                                             # wherever it stands: too soon to be meant
    assert len(s.vm.calls) == 1 and ("cancel",) not in s.vm.calls
    s.ready()
    s.click("bycStop")
    assert s.vm.calls[1:] == [("cancel",)]
    s.vm.tell(job="")                                              # and the press after a job's end is not the next job
    QTest.mouseDClick(s.win, LEFT, M.NoModifier, at)
    s.click("bycCopy")
    s.click("bycJoinAll")
    s.click("bycOne_0")
    assert len(s.vm.calls) == 2
    s.ready()
    s.click("bycCopy")
    assert s.vm.calls[2:] == [("copyFolders",)]


def test_enter_never_copies_or_joins(s):
    writes = {"copyFolders", "joinAll", "joinOne"}
    s.vm.tell(saved=2)
    for front in ("bycBook_0", "bycChip_0_1", "bycTick_0"):
        s.click(front)
        s.key(K.Key_Return, n=2)
        s.key(K.Key_Enter)
        s.key(K.Key_Return, M.ControlModifier)
        s.key(K.Key_Return, M.ShiftModifier)
    s.click("bycCopy")                                             # the buttons do not take the keys
    s.vm.calls.clear()
    s.key(K.Key_Return, n=3)
    s.key(K.Key_Space)
    s.click("bycName_0")
    s.type("X")
    s.key(K.Key_Return, n=2)
    s.click("bycSubject")
    s.key(K.Key_Return)
    assert not writes & {c[0] for c in s.vm.calls} and ("match",) in s.vm.calls
    s.vm.finished.emit("2 chapter PDFs made.", "C:/x")             # nor in the box that says it is done
    QTest.qWait(400)
    s.key(K.Key_Return, n=2)
    assert not writes & {c[0] for c in s.vm.calls} and ("openFolder", "C:/x") not in s.vm.calls


def test_enter_matches_only_while_match_is_the_main_button(s):
    s.key(K.Key_Return)
    assert s.vm.calls == []
    s.vm.tell(stale=True)
    s.key(K.Key_Return)
    assert s.vm.calls == [("match",)]


# ---------------------------------------------------------------- the boxes
def test_subject_enter_matches_and_esc_puts_back(s):
    s.click("bycSubject")
    s.key(K.Key_A, M.ControlModifier)
    s.type("11 b")
    s.key(K.Key_Escape)
    assert s.item("bycSubject").property("text") == "12A" and s.vm.calls == [] and s.win.property("backs") == 0
    s.click("bycSubject")
    s.key(K.Key_A, M.ControlModifier)
    s.type("11B")
    assert s.vm.calls == []
    s.key(K.Key_Return)
    assert s.vm.calls == [("setSubject", "11B"), ("match",)]


def test_an_emptied_subject_is_never_matched_unseen(s):
    s.click("bycSubject")
    s.key(K.Key_A, M.ControlModifier)
    s.key(K.Key_Delete)
    assert "Type a subject first" in s.item("bycHint").property("text") and not s.item("bycMatch").isEnabled()
    s.key(K.Key_Return)
    assert ("match",) not in s.vm.calls


def test_a_name_is_kept_on_its_own_chapter(s):
    s.click("bycName_1")
    s.key(K.Key_A, M.ControlModifier)
    s.type("Nature of Goodwill")
    s.click("bycTick_2")                                           # goes elsewhere: kept, then the press
    assert s.vm.calls == [("renameGroup", 1, "Nature of Goodwill"), ("toggleGroup", 2)]
    s.vm.calls.clear()
    s.click("bycName_0")
    s.key(K.Key_A, M.ControlModifier)
    s.key(K.Key_Delete)
    s.key(K.Key_Return)
    assert s.vm.calls == [] and s.said == ["A chapter needs a name: “Accounting for Partnership Firms” stays."]
    assert s.item("bycName_0").property("text") == "Accounting for Partnership Firms"


def test_leaving_the_place_keeps_a_half_typed_name(s):
    s.click("bycName_1")
    s.key(K.Key_A, M.ControlModifier)
    s.type("Kept")
    s.win.show_(False)
    QTest.qWait(40)
    assert ("renameGroup", 1, "Kept") in s.vm.calls


# ---------------------------------------------------------------- a match he changed is not lost unasked
def test_match_again_asks_before_changes_are_lost(s):
    s.vm.tell(groups=[match(0, "Goodwill", "check", "Changed, not saved"), match(1, "Ledger")])
    QTest.qWait(40)
    s.click("bycMatch")
    box = s.box("bycAgain")
    assert box.property("visible") and s.vm.calls == [] and s.place.property("busy")
    assert box.property("text").startswith("1 chapter you changed is not saved.")
    QTest.qWait(350)
    s.key(K.Key_Return)                                            # Enter keeps
    assert not box.property("visible") and s.vm.calls == []
    s.click("bycMatch")
    s.key(K.Key_Escape)
    assert not box.property("visible") and s.vm.calls == [] and s.win.property("backs") == 0
    s.click("bycMatch")
    s.answer("bycAgain", "workAskSecond")
    assert s.vm.calls == [("match",)]


# ---------------------------------------------------------------- the menus
def test_the_row_menu_and_each_of_its_entries(s):
    row = "bycMatch_0"
    s.click(row, RIGHT, at=(300, 6))
    assert [e[:3] for e in s.entries()] == [
        ("rename", "Rename this chapter", "F2"), ("tick", "Tick: save this match", "Space"), ("one", "One PDF of this chapter", ""),
        ("", "", ""), ("whole", "For the whole list…", "")]
    s.choose("tick")
    s.click(row, RIGHT, at=(300, 6))
    s.choose("one")
    assert s.vm.calls == [("toggleGroup", 0), ("joinOne", 0)]
    s.click("bycMore_0")
    s.choose("rename")
    assert s.focus == "bycName_0" and s.item("bycName_0").property("selectedText") == "Accounting for Partnership Firms"
    s.key(K.Key_Escape)
    s.vm.tell(gather=1)
    s.click(row, RIGHT, at=(300, 6))
    assert ("one", "One PDF of this chapter’s MCQs") in [e[:2] for e in s.entries()]
    s.key(K.Key_Escape)
    assert s.win.property("backs") == 0                            # Esc closed the menu, not the place


def test_a_books_chip_has_its_own_entries(s):
    s.click("bycChip_1_1", RIGHT)
    assert [e[:2] for e in s.entries()][-5:] == [("", ""), ("member", "Untick: not this chapter"), ("move", "Move to another chapter…"),
                                                 ("", ""), ("whole", "For the whole list…")]
    s.choose("member")
    assert s.vm.calls == [("toggleMember", 1, 1)]


@pytest.mark.parametrize("way", ["pick", "own", "esc", "outside"])
def test_move_to_another_chapter_closes_on_a_pick_esc_or_a_press_outside(s, way):
    chip = s.item("bycChip_1_1")
    s.click(chip, at=(chip.width() - 12, 14))                      # its "…"
    s.choose("move")
    assert [e[:2] for e in s.entries()] == [("own", "A chapter of its own"), ("", ""), ("to:0", "Accounting for Partnership Firms"),
                                            ("to:2", "Admission of a Partner")]
    if way == "pick":
        s.choose("to:2")
    elif way == "own":
        s.choose("own")
    elif way == "esc":
        s.key(K.Key_Escape)
    else:
        s.click("bycFoot", at=(4, 4))
    assert wait_until(lambda: not s.menu().property("visible"), 3)
    assert s.vm.calls == {"pick": [("moveMember", 1, 1, 2)], "own": [("moveMember", 1, 1, -1)]}.get(way, [])
    s.key(K.Key_Down)                                              # and the keys are back
    assert s.place.property("matchAt") == 2


def test_the_whole_list_menu_by_mouse_and_by_keys(s):
    s.click("bycFoot", RIGHT, at=(4, 4))
    ids = [e[0] for e in s.entries() if e[0]]
    assert ids == ["match", "gather", "folder", "read", "all", "save", "copy", "join", "root"]
    s.key(K.Key_Escape)
    for entry, call in (("match", ("match",)), ("read", ("refresh",)), ("all", ("tickAll", False)), ("save", ("saveTicked",)),
                        ("copy", ("copyFolders",)), ("join", ("joinAll",))):
        s.vm.calls.clear()
        s.key(K.Key_Menu)
        s.choose("whole")
        s.choose(entry)
        assert s.vm.calls == [call], entry
    for entry in ("folder", "root"):
        s.key(K.Key_F10, M.ShiftModifier)
        s.choose("whole")
        s.choose(entry)
    assert js(s.win.property("asked")) == ["splitFolder", "chapterRoot"]
    s.key(K.Key_Menu)
    s.choose("whole")
    s.choose("gather")
    assert [e[0] for e in s.entries()] == ["g0", "g1"]
    s.key(K.Key_Escape)


# ---------------------------------------------------------------- the keys
def test_the_rows_by_keys(s):
    pl = s.place
    s.key(K.Key_Down)
    s.key(K.Key_Space)
    assert s.vm.calls == [("toggleBook", 1)]
    s.key(K.Key_Right)
    s.key(K.Key_Down)
    s.key(K.Key_Space)
    s.key(K.Key_Right, n=2)
    s.key(K.Key_Space)
    s.key(K.Key_Right)                                             # there is no third book
    assert s.vm.calls[1:] == [("toggleGroup", 1), ("toggleMember", 1, 1)] and pl.property("chipAt") == 1
    s.key(K.Key_Left, n=3)
    assert pl.property("inBooks")
    s.key(K.Key_Tab)
    assert not pl.property("inBooks") and pl.property("matchAt") == 1
    s.key(K.Key_End)
    assert pl.property("matchAt") == 2
    s.key(K.Key_Home)
    s.key(K.Key_F2)
    assert s.focus == "bycName_0"
    s.key(K.Key_Escape)
    s.vm.calls.clear()
    s.key(K.Key_A, M.ControlModifier)
    s.key(K.Key_S, M.ControlModifier)
    s.key(K.Key_F5)
    assert s.vm.calls == [("tickAll", False), ("saveTicked",), ("refresh",)]
    s.key(K.Key_Escape)
    assert s.win.property("backs") == 1


def test_no_key_changes_the_book_he_does_not_see(s):
    s.under()
    for k in (K.Key_C, K.Key_P, K.Key_L, K.Key_J, K.Key_N, K.Key_R, K.Key_U, K.Key_G, K.Key_W, K.Key_B, K.Key_1, K.Key_Delete):
        s.key(k)
    for k in (K.Key_R, K.Key_U, K.Key_J, K.Key_P, K.Key_Up, K.Key_Down, K.Key_Left, K.Key_Right, K.Key_Return):
        s.key(k, M.ControlModifier)
    assert s.under() == [] and s.vm.calls == [] and s.win.property("backs") == 0
    s.key(K.Key_Z, M.ControlModifier)                              # first back to the book, then the book's own Undo
    assert s.win.property("backs") == 1 and s.under() == [f"Ctrl+{int(K.Key_Z)}"]
    s.key(K.Key_E, M.ControlModifier)
    assert s.win.property("backs") == 2 and len(s.under()) == 1
    for k, m in ((K.Key_F1, M.NoModifier), (K.Key_O, M.ControlModifier), (K.Key_4, M.ControlModifier), (K.Key_Up, M.AltModifier)):
        s.key(k, m)
    assert len(s.under()) == 4 and s.win.property("backs") == 2


def test_undo_in_a_box_is_the_boxs_own(s):
    s.click("bycName_1")
    s.key(K.Key_Z, M.ControlModifier)
    assert s.under() == [] and s.win.property("backs") == 0 and s.focus == "bycName_1"


# ---------------------------------------------------------------- while it runs, and the result
def test_running_says_what_it_does_and_the_rest_waits(s):
    s.vm.tell(job="joining", text="Goodwill (2 of 9)", progress=.4)
    QTest.qWait(300)
    assert s.text("bycJob") == "Goodwill (2 of 9)" and s.place.property("grey")
    bar = s.item("bycProgress")
    assert abs(bar.width() / bar.parentItem().width() - .4) < .01
    assert s.item("bycCopy", need=False) is None
    for name in ("bycMatch", "bycGather", "bycSubject", "bycAddFolder", "bycOne_0", "bycName_1", "bycTick_1"):
        assert not s.item(name).property("enabled"), name
    s.key(K.Key_Escape)                                            # leaving never stops it
    assert s.win.property("backs") == 1 and ("cancel",) not in s.vm.calls
    s.vm.tell(job="matching", text="Matching chapters by title…", progress=0.0)
    assert s.item("bycStop", need=False) is None


def test_the_lists_still_scroll_while_it_runs(s):
    s.vm.tell(groups=[match(i, f"Chapter {i}") for i in range(20)], job="copying", text="Copying…")
    QTest.qWait(300)
    f = s.item("bycMatches")
    p = f.mapToScene(QPointF(200, 200))
    for _ in range(3):
        ev = QWheelEvent(p, p, QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton, M.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        ev.setTimestamp(int(time.perf_counter() * 1000))           # without it a Flickable takes it for no movement
        QCoreApplication.sendEvent(s.win, ev)
        QTest.qWait(20)
    QTest.qWait(300)
    assert f.property("contentY") > 0


def test_the_result_comes_over_whatever_is_in_front(s):
    s.win.show_(False)
    QTest.qWait(40)
    s.vm.finished.emit("MCQs: 3 file(s) copied.\n\n" + "\n".join(f"Skipped {i}." for i in range(60)), "C:/Chapters/12A")
    box = s.box("bycResult")
    assert wait_until(lambda: box.property("opened"), 3)
    assert box.property("heading") == "By chapter" and box.property("text") == "MCQs: 3 file(s) copied."
    assert box.property("notes").startswith("Skipped 0.") and box.property("height") < 640
    notes = s.box("bycNotes")
    s.key(K.Key_PageDown)
    assert notes.property("contentY") > 100
    s.key(K.Key_End)
    assert abs(notes.property("contentY") - (notes.property("contentHeight") - notes.height())) < 2
    s.answer("bycResult", "workAskSecond")
    assert ("openFolder", "C:/Chapters/12A") in s.vm.calls and not box.property("visible")
    s.vm.finished.emit("Cancelled. 0 chapter PDFs made.", "")
    assert wait_until(lambda: box.property("opened"), 3)
    assert box.property("second") == "" and box.property("notes") == ""
    s.key(K.Key_Escape)
    assert not box.property("visible")
    s.win.show_(True)


# ---------------------------------------------------------------- the list stays where he is
def test_each_opening_reads_the_books_again_once(s):
    s.win.show_(False)
    s.vm.calls.clear()
    s.win.show_(True)
    QTest.qWait(40)
    assert s.vm.calls == [("refresh",)]


def test_a_change_never_moves_the_list_and_he_stays_on_his_chapter(s):
    many = [match(i, f"Chapter {i}", members=5) for i in range(30)]
    s.vm.tell(groups=many)
    QTest.qWait(80)
    s.key(K.Key_Tab)
    s.key(K.Key_Down, n=14)
    f = s.item("bycMatches")
    y, row = f.property("contentY"), s.item("bycMatch_14")
    assert y > 0
    more = [*many[:15], match(15, "A chapter of its own", "check", "Changed, not saved", members=1), *many[15:]]
    s.vm.tell(groups=more)                                         # one more row: the model starts afresh
    QTest.qWait(80)
    assert f.property("contentY") == y and s.item("bycMatch_14") is row and s.place.property("matchAt") == 14
    s.vm.tell(groups=[match(0, "Chapter 14"), *[m for m in more if m["name"] != "Chapter 14"]])      # saved: another order
    QTest.qWait(80)
    assert s.place.property("matchAt") == 0


def test_rows_near_the_view_only_and_nothing_jumps(s):
    s.vm.tell(groups=[match(i, f"Chapter {i}", members=12) for i in range(40)])
    QTest.qWait(80)
    rows = [s.item(f"bycMatch_{i}") for i in range(40)]
    assert rows[0].property("made") and not rows[39].property("made")
    s.key(K.Key_Tab)
    s.key(K.Key_End)
    f = s.item("bycMatches")

    def on_screen(r):
        return r.y() - f.property("contentY")
    assert 0 <= on_screen(rows[39]) < f.height()
    before = on_screen(rows[39])
    for i in range(38, 25, -1):                                    # rows above are made as he goes up
        at = on_screen(rows[i + 1])
        f.setProperty("contentY", rows[i].y())
        assert on_screen(rows[i + 1]) > at - 1 and abs(on_screen(rows[i])) < 1
    assert before >= 0


# ---------------------------------------------------------------- sizes
def box_of(item):
    p = item.mapToScene(QPointF(0, 0))
    return p.x(), p.y(), p.x() + item.width(), p.y() + item.height()


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("size", SIZES)
def test_nothing_is_cut_off(s, size, dark):
    s.win.resize(*size)
    s.win.setProperty("dark", dark)
    s.vm.tell(root="D:/Books/someone/" + "A very long folder name/" * 9, status="40 chapters. " * 14, choices=["Whole chapters", "Assertion-Reason"], gather=1,
              groups=[match(0, LONG + " " + LONG, "check", "Changed, not saved", 12, join=True, kind_text="Assertion-Reason in 1 of 2 books",
                            members=[member(LONG + " · " + LONG, "no close match in the other books"), member()])] + [match(i) for i in range(1, 9)])
    QTest.qWait(120)
    bad = []
    for i in walk(s.place):
        kind = i.metaObject().className()
        if not shown(i) or i.width() <= 0 or not i.property("text"):
            continue
        l, t, r, b = box_of(i)
        if l < -.5 or r > size[0] + .5:
            bad.append((i.property("text"), "sideways", l, r))
        if "Text" in kind or "Words" in kind:
            if i.property("font").pixelSize() < 13:
                bad.append((i.property("text"), "small"))
    assert bad == []
    foot = [s.item(n) for n in ("bycTickAll", "bycSave", "bycJoinAll", "bycCopy")]
    for a, b in zip(foot, foot[1:]):
        assert box_of(a)[2] <= box_of(b)[0]
    assert box_of(s.item("bycWhere"))[3] <= box_of(foot[0])[1] and box_of(foot[-1])[3] <= size[1]
    assert not s.item("bycWhere").property("truncated") and not s.item("bycHint").property("truncated")
    assert box_of(s.item("bycMatches"))[3] <= box_of(s.item("bycFoot"))[1] + 1
    assert box_of(s.item("bycMatch"))[2] <= size[0]
    name = s.item("bycName_0")
    assert name.property("cut") and any(i.property("truncated") for i in walk(name) if i is not name)
    s.click(name)
    assert not name.property("cut")
    s.key(K.Key_Escape)


# ---------------------------------------------------------------- the real thing, old place against new
KEPT: list = []          # Python taking an old window's objects away while the next one is made ended the process
ACC, GOOD = "Accounting for Partnership Firms", "Goodwill"


ONE = rb"(?:<[0-9A-Fa-f]*>|\((?:\\.|[^\\()])*\))"                 # the number, written <41C2...> or, about 1 file in 80, as (text)
DRAWN = re.compile(rb"/ID ?\[" + ONE + rb" ?" + ONE + rb"\]", re.S)


def files_in(root):
    """Every file with its bytes, but for the number a new PDF draws at random."""
    return {p.relative_to(root).as_posix(): DRAWN.sub(b"", p.read_bytes()) for p in sorted(root.rglob("*")) if p.is_file()}


def rows_of(vm):
    return [(r["name"], r["place"], r["stateText"], r["checked"], r["canJoin"], [(m["label"], m["reason"], m["on"]) for m in r["members"]])
            for r in vm._groups_model.rows]


def told(vm):
    """Everything he sees after each step, to be compared: the rows, the status line, the result's words."""
    out = []
    vm.finished.connect(lambda text, folder: out.append((text, Path(folder).name)))
    return out


def in_the_old_place(tmp):
    """The same work through Main.qml's own By chapter, by the helpers of the older test."""
    from tests import test_still_works_screens as old
    w = old.Window(tmp)
    try:
        w.win.resize(1266, 689)
        for o in w.win.findChildren(QObject):
            if old._is_a(o, "QQuickMenu"):
                o.setProperty("enter", None)
                o.setProperty("exit", None)
        w.go(old.BY_CHAPTER)
        c = old.ByChapter(w, "12D")
        said, seen = told(c.vm), [rows_of(c.vm)]
        c.menu(GOOD, "chaptersMenuMember", line=1)
        c.menu("Change in", "chaptersMenuMove", line=0)
        move = next(o for o in w.win.findChildren(QObject) if old._is_a(o, "QQuickMenu")
                    and any(x.property("text") == "A chapter of its own" for x in o.findChildren(QObject)))
        assert wait_until(lambda: move.property("opened"), 5)
        old.QMetaObject.invokeMethod(w.entry(move, "Admission of a Partner"), "click")
        old.QMetaObject.invokeMethod(move, "close")
        assert wait_until(lambda: not move.property("visible"), 5)
        QTest.qWait(80)
        c.menu("Admission", "chaptersMenuRename")
        w.win.activeFocusItem().setProperty("text", "Reconstitution")
        w.key(K.Key_Return)
        seen.append(rows_of(c.vm))
        c.save_and_root()
        seen.append(rows_of(c.vm))
        c.menu("Reconstitution", "chaptersMenuOnePdf")
        c.said_so()
        for button in ("chaptersCopy", "chaptersJoinAll", "chaptersCopy"):
            c.make(button)
        return seen, said, files_in(c.out)
    finally:
        w.b.shutdown()
        w.win.close()
        KEPT.append(w)
        QTest.qWait(30)


@pytest.fixture
def real(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    create_app(["test"])
    made = []

    def make(tmp):
        lib = Library.open(tmp / "library.json")
        for i, (name, last) in enumerate(((ABC, "Change in Profit Sharing Ratio"), (PQR, "Admission of a Partner"))):
            f = fake_book(tmp / "books", name, [(1, ACC), (2, GOOD), (3, last)], fp="1:" + name, source=f"{name}.pdf")
            lib.records.append(SplitRecord("1:" + name, str(tmp / "books" / f"{name}.pdf"), str(f), f"2026-12-0{i + 1}T10:00:00", 3))
        b = Backend(settings_path=tmp / "settings.json", check_updates=False, library=lib, folder_opener=lambda f: None,
                    chapter_maps_path=tmp / "maps.json")
        p = Place(b)
        made.append((p, b))
        return p
    yield make
    for p, b in made:
        b.shutdown()
        p.win.close()
        KEPT.append((p, b))


def idle(p):
    assert wait_until(lambda: not p.vm.busyNow, 30)
    QTest.qWait(120)
    p.ready()


def subject_of(p, text):
    p.click("bycSubject")
    p.key(K.Key_A, M.ControlModifier)
    p.type(text)
    p.key(K.Key_Return)
    idle(p)


def row_of(p, name):
    return next(i for i, r in enumerate(p.vm._groups_model.rows) if r["name"].startswith(name))


def close_result(p):
    idle(p)
    p.answer("bycResult", "workAskMain")
    assert wait_until(lambda: not p.box("bycResult").property("visible"), 3)


def test_the_new_place_makes_what_the_old_one_makes(real, tmp_path):
    (tmp_path / "new").mkdir()
    (tmp_path / "old").mkdir()
    p = real(tmp_path / "new")
    out = tmp_path / "new" / "chapters 12D"
    out.mkdir()
    idle(p)
    said, seen, asked = told(p.vm), [], []

    def pick():                                                    # the window's folder picker
        asked.append(1)
        p.vm.setRoot(str(out))
    p.vm.askRoot.connect(pick)
    p.click("bycBook_0")
    p.click("bycBook_1")
    subject_of(p, "12D")                                           # Enter matches
    seen.append(rows_of(p.vm))
    p.click(f"bycChip_{row_of(p, GOOD)}_1", at=(60, 14))
    p.click(f"bycChip_{row_of(p, 'Change in')}_0", RIGHT, at=(60, 14))
    p.choose("move")
    p.choose(f"to:{row_of(p, 'Admission')}")
    i = row_of(p, "Admission")
    p.click(f"bycMatch_{i}", at=(300, 6))
    p.key(K.Key_F2)
    p.type("Reconstitution")
    p.key(K.Key_Return)
    seen.append(rows_of(p.vm))
    assert not any(out.iterdir())                                  # nothing is written before Save and a button
    p.key(K.Key_S, M.ControlModifier)
    idle(p)
    seen.append(rows_of(p.vm))
    p.click(f"bycOne_{row_of(p, 'Reconstitution')}")
    close_result(p)
    for button in ("bycCopy", "bycJoinAll", "bycCopy"):
        p.click(button)
        close_result(p)
    assert asked == [1] and p.vm.root == str(out)
    files = files_in(out)

    old_seen, old_said, old_files = in_the_old_place(tmp_path / "old")
    assert seen == old_seen and said == old_said
    assert sorted(files) == sorted(old_files)
    assert len(files) == 7 and [n for n in files if files[n] != old_files[n]] == []
    # what is remembered: the same but for the moment it was saved
    assert remembered(tmp_path / "new") == remembered(tmp_path / "old")

    # and the comparison can see a difference
    one = next(out.rglob("*Reconstitution - All books.pdf"))
    with pymupdf.open(one) as d:
        d[0].insert_text((30, 90), "planted")
        d.saveIncr()
    assert files_in(out) != old_files


def pages_in(root):
    out = {}
    for f in root.rglob("*.pdf"):
        with pymupdf.open(f) as d:
            out[f.relative_to(root).as_posix()] = [p.get_text(clip=pymupdf.INFINITE_RECT()).strip() for p in d]      # (a long line runs off the page)
    return out


def matched(p, tmp_path, subject):
    out = tmp_path / "chapters"
    out.mkdir(exist_ok=True)
    idle(p)
    p.vm.askRoot.connect(lambda: p.vm.setRoot(str(out)))
    p.click("bycBook_0")
    p.click("bycBook_1")
    subject_of(p, subject)
    p.key(K.Key_S, M.ControlModifier)
    idle(p)
    return out


def test_the_files_it_makes_and_a_second_run_makes_none(real, tmp_path):
    p = real(tmp_path)
    out = matched(p, tmp_path, "12B")

    def make(button):
        p.click(button)
        close_result(p)
    assert [(r["name"], len(r["members"])) for r in p.vm._groups_model.rows] == [
        (ACC, 2), (GOOD, 2), ("Admission of a Partner", 1), ("Change in Profit Sharing Ratio", 1)]
    make("bycCopy")
    words = {n: {b: [f"{b} {n} 1 p{k}" for k in (1, 2)] for b in (ABC, PQR)} for n in (ACC, GOOD)}
    copies = {f"12B/0{k} {n}/{b} - Ch 0{k} - {n}.pdf": words[n][b] for k, n in ((1, ACC), (2, GOOD)) for b in (ABC, PQR)}
    assert pages_in(out) == copies
    make("bycJoinAll")
    joined = {f"12B/0{k} {n}/0{k} {n} - All books.pdf": words[n][PQR] + words[n][ABC] for k, n in ((1, ACC), (2, GOOD))}
    assert pages_in(out) == copies | joined
    with pymupdf.open(out / f"12B/01 {ACC}/01 {ACC} - All books.pdf") as d:
        assert [t for lvl, t, _ in d.get_toc() if lvl == 1] == [f"{PQR} - Ch 1 - {ACC}", f"{ABC} - Ch 1 - {ACC}"]
    times = {f: f.stat().st_mtime_ns for f in out.rglob("*.pdf") if "All books" not in f.name}
    make("bycCopy")
    make("bycJoinAll")
    assert pages_in(out) == copies | joined and {f: f.stat().st_mtime_ns for f in times} == times      # not even written again


def test_it_never_writes_over_a_file_it_did_not_make(real, tmp_path):
    folder = tmp_path / "chapters" / "12C" / f"02 {GOOD}"
    mine = [folder / f"{ABC} - Ch 02 - {GOOD}.pdf", folder / f"02 {GOOD} - All books.pdf"]
    for f in mine:
        make_pdf(f, 1, "my own page")
    before = [f.read_bytes() for f in mine]
    p = real(tmp_path)
    matched(p, tmp_path, "12C")
    for _ in range(2):
        for button in ("bycCopy", "bycJoinAll"):
            p.click(button)
            close_result(p)
        assert [f.read_bytes() for f in mine] == before
        assert sorted(f.name for f in folder.iterdir()) == sorted(
            [f.name for f in mine] + [f"{ABC} - Ch 02 - {GOOD} (2).pdf", f"{PQR} - Ch 02 - {GOOD}.pdf", f"02 {GOOD} - All books (2).pdf"])


def remembered(tmp):
    """What the app wrote down, its random chapter numbers said by the chapter's name."""
    text = (tmp / "maps.json").read_text(encoding="utf-8")
    for c in json.loads(text)["subjects"][0]["chapters"]:
        text = text.replace(c["id"], "id of " + c["name"])
    assert "Reconstitution" in text
    return json.loads(re.sub(r"\d{4}-\d\d-\d\dT[\d:.+]+", "then", text.replace(tmp.name, "")))


def test_a_refusal_is_said_in_the_apps_own_words(real, tmp_path):
    p = real(tmp_path)
    idle(p)
    p.click("bycBook_0")
    p.click("bycBook_1")
    subject_of(p, "12A")
    p.click("bycCopy")
    assert p.said == ["No saved chapters yet: tick the right ones and press Save ticked."]
    p.click("bycTickAll")
    p.click("bycSave")
    assert p.said[-1] == "Tick the chapters to save first."
    i, j = row_of(p, ACC), row_of(p, GOOD)
    p.click(f"bycChip_{i}_0", RIGHT)
    p.choose("move")
    p.choose(f"to:{j}")
    assert "already has a chapter from" in p.said[-1] and "Untick that one first." in p.said[-1]
    p.click("bycBook_1")                                           # another choice of books: stale
    assert p.item("bycMatch").property("look") == "main"
    p.click("bycCopy")
    assert p.said[-1].startswith("The books or the subject changed")


def test_a_name_typed_and_a_press_on_match_asks_first(real, tmp_path):
    """The box keeps its words as Match is pressed: that change counts, and is not matched away."""
    p = real(tmp_path)
    idle(p)
    p.click("bycBook_0")
    p.click("bycBook_1")
    subject_of(p, "12A")
    i = row_of(p, GOOD)
    p.click(f"bycName_{i}")
    p.key(K.Key_A, M.ControlModifier)
    p.type("Valuation")
    p.click("bycMatch")
    QTest.qWait(60)
    assert p.box("bycAgain").property("visible") and rows_of(p.vm)[i][0] == "Valuation"
    p.key(K.Key_Escape)
    assert rows_of(p.vm)[i][0] == "Valuation"
