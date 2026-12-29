"""The first screen of the new look (stage 4 of the redesign, 28 Dec 2026): WorkHome.qml, WorkFolder.qml and
WorkBooks.qml with the real Backend and the real app.workHome, off-screen, on made-up books.

The window here is only a frame: a strip where the bar will be, the keys given to the screen first as WorkView
does it, and a note of everything the pieces ask for. SPLITPLUS_HOME_SHOTS=<folder> keeps a picture of each state."""
from __future__ import annotations

import os
import threading
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtCore import Property, QEvent, QObject, QPoint, QPointF, Qt, QtMsgType, QUrl, Slot, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QGuiApplication, QKeyEvent  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.library import Library  # noqa: E402
from splitplus.models import BookPlan, Section  # noqa: E402
from splitplus.ui.app import create_app  # noqa: E402
from splitplus.ui.models import Backend, PageProvider  # noqa: E402
from splitplus.ui.workhome import HomeScreen  # noqa: E402
from tests.test_still_works_files import make_pdf  # noqa: E402
from tests.test_ui_wiring import wait_until  # noqa: E402

# (another folder: a copy with a line broken on purpose, to see a test go red)
QML = Path(os.environ.get("SPLITPLUS_HOME_QML") or Path(__file__).parent.parent / "splitplus" / "ui" / "qml")
SHOTS = os.environ.get("SPLITPLUS_HOME_SHOTS", "")
K, M, B = Qt.Key, Qt.KeyboardModifier, Qt.MouseButton
NONE, CTRL, SHIFT, ALT = M.NoModifier, M.ControlModifier, M.ShiftModifier, M.AltModifier
LONG = "The Made Up Book of Accounts for Class Twelve with Many Solved Examples and Sample Papers and Answers Part One of Two ABC"
TOP = 44          # the bar's height

FRAME = b"""
import QtQuick
import QtQuick.Window
import QtQuick.Controls
Window {
    id: win
    width: 1266; height: 689; visible: true; color: Press.bg
    property alias books: books
    Binding { target: Theme; property: "dark"; value: app.darkLook }
    FocusScope {
        id: view
        objectName: "workView"
        anchors.fill: parent
        focus: true
        Keys.onPressed: (ev) => {
            const did = home.handle(ev, !!(ev.modifiers & Qt.ControlModifier), !!(ev.modifiers & Qt.ShiftModifier), !!(ev.modifiers & Qt.AltModifier))
            if (!did) rec.note("passed:" + ev.key)
            ev.accepted = true
        }
        Rectangle { width: parent.width; height: 44; color: Press.panel
            WorkButton { id: button; objectName: "bookButton"; x: 8; y: 6; look: "quiet"; iconName: "book"; text: "Books"; onClicked: books.openUnder(button) } }
        WorkHome {
            id: home
            anchors { fill: parent; topMargin: 44 }
            keysOn: true
            onAsk: (what) => rec.note("ask:" + what)
            onBack: rec.note("back")
            onMenuAsked: (key, item, x, y) => rec.note("menu:" + key)
        }
    }
    WorkBooks {
        id: books
        Component.onCompleted: take(rec.lines)
        onPicked: (id) => rec.note("picked:" + id)
        onRowDone: (id) => { rec.note("row:" + id); app.workHome.bookMenuDo(id) }
        onTakeOff: (i) => app.askRemoveBook(i)
    }
    Connections {
        target: app
        function onRemoveAsked(uid, text) { books.askRemove(uid, text) }
        function onReanalyseAsked(uid, text) { books.askAgain(uid, text) }
    }
}
"""


def line(what, text, keys="", on=True):
    return {"id": what, "text": text, "keys": keys, "on": on}


LINES = [line("book:0", "a name the bar still puts here"), {"id": ""},
         line("addBooks", "Add books", "Ctrl+O"), line("addFolder", "Add a folder of books", "Ctrl+Shift+O"), {"id": ""},
         line("findAgain", "Find the chapters again", "F5"), line("showFolder", "Show the book's PDF"),
         line("removeBook", "Take this book off the list", "Ctrl+W"), {"id": ""},
         line("exportAll", "Export every book that is ready (2)"),
         line("removeExported", "Take every exported book off the list", "", False), {"id": ""},
         line("throwAway", "Throw away everything I changed")]


class Rec(QObject):
    def __init__(self):
        super().__init__()
        self.notes: list[str] = []

    lines = Property("QVariantList", lambda s: LINES, constant=True)

    @Slot(str)
    def note(self, what):
        self.notes.append(what)

    def took(self):
        out, self.notes = self.notes, []
        return out


class HomeBackend(Backend):
    """The Backend with app.workHome, also before models.py makes it itself."""
    def _home(self):
        if not hasattr(self, "workHomeVm"):
            self.workHomeVm = HomeScreen(self)
        return self.workHomeVm
    workHome = Property(QObject, _home, constant=True)


class Finder:
    """The chapter finder of these tests: a book named in `hold` stands at 40 % until `go` is set."""
    def __init__(self):
        self.go, self.hold, self.broken = threading.Event(), set(), {}

    def __call__(self, path, profile=None, progress=None, cancel=None):
        name = os.path.basename(path)
        if name in self.broken:
            raise RuntimeError(self.broken[name])
        p = BookPlan(str(path), fingerprint(path), 12)
        if name in self.hold:
            progress(0.4, "Reading the headings of the pages")
            while not self.go.wait(0.02):
                if cancel():
                    p.cancelled = True
                    return p
        p.sections = [Section(1 + 4 * i, 4 + 4 * i, title=t, number=str(i + 1)) for i, t in enumerate(("Sets", "Algebra", "Limits"))]
        return p


def walk(item):
    for c in item.childItems():
        yield c
        yield from walk(c)


class Window:
    def __init__(self, tmp):
        self.tmp, self.finder, self.opened, self.said = tmp, Finder(), [], []
        self.b = HomeBackend(settings_path=tmp / "settings.json", check_updates=False, library=Library.open(tmp / "library.json"),
                             folder_opener=self.opened.append, chapter_maps_path=tmp / "maps.json", analyzer=self.finder,
                             part_finder=lambda path, p, *a, **k: p, inspector=lambda *a, **k: None)
        self.b.setOpenAfterExport(False)
        self.b.reveal_file = self.opened.append
        self.b.message.connect(self.said.append)
        self.h = self.b.property("workHome")
        create_app(["test"])
        self.engine, self.rec = QQmlApplicationEngine(), Rec()
        self.b.provider = PageProvider(self.b)
        self.engine.addImageProvider("pages", self.b.provider)
        self.engine.rootContext().setContextProperty("app", self.b)
        self.engine.rootContext().setContextProperty("rec", self.rec)
        c = QQmlComponent(self.engine)
        c.setData(FRAME, QUrl.fromLocalFile(str(QML / "Frame.qml")))
        self.win = c.create()
        assert self.win is not None, c.errorString()
        self.keep = c
        self.win.requestActivate()
        QTest.qWait(60)

    def size(self, w=1266, h=689, dark=False):
        self.win.resize(w, h)
        self.b.setDarkLook(dark)
        QTest.qWait(80)

    def pdf(self, name, text=None, sub=""):
        folder = self.tmp / sub if sub else self.tmp
        folder.mkdir(exist_ok=True)
        return make_pdf(folder / f"{name}.pdf", text or name)

    def is_(self, state):
        assert wait_until(lambda: self.h.state == state, 30), (self.h.state, self.said)
        QTest.qWait(60)

    def settled(self):
        """The screen has stood long enough for Enter to be meant for it."""
        QTest.qWait(400)

    def all(self):
        return walk(self.win.contentItem())

    def shows(self, name):
        return any(c.objectName() == name and c.isVisible() for c in self.all())

    def at(self, name):
        for c in self.all():
            if c.objectName() == name and c.isVisible():
                return c
        raise AssertionError(f"{name} is not on the screen: {sorted({c.objectName() for c in self.all() if c.objectName()})}")

    def key(self, key, mod=NONE):
        QTest.keyClick(self.win, key, mod)
        QTest.qWait(30)

    def click(self, name, button=B.LeftButton):
        i = self.at(name)
        p = i.mapToScene(QPointF(i.width() / 2, i.height() / 2))
        QTest.mouseMove(self.win, QPoint(int(p.x()), int(p.y())))
        QTest.mouseClick(self.win, button, NONE, QPoint(int(p.x()), int(p.y())))
        QTest.qWait(60)

    def text(self, name):
        return self.at(name).property("text")

    def shot(self, name):
        if SHOTS:
            for w, h, dark in ((1266, 689, False), (1100, 640, True)):
                self.size(w, h, dark)
                QTest.qWait(250)
                self.whole(f"{name} {w}")
                self.win.grabWindow().save(os.path.join(SHOTS, f"{name}-{w}.png"))
        else:
            for w, h in ((1266, 689), (1100, 640)):
                self.size(w, h)
                self.whole(f"{name} {w}")
        self.size()

    def whole(self, what):
        """Every button and word on the screen is inside the window, and no two buttons lie on each other."""
        W, H = self.win.width(), self.win.height()
        buttons = []
        for c in self.all():
            if not c.isVisible() or c.width() <= 0:
                continue
            cls, p = c.metaObject().className(), c.mapToScene(QPointF(0, 0))
            if c.objectName() == "workHomeWhyText":
                continue                             # it scrolls inside its own box
            if cls.startswith("WorkButton") or c.objectName().startswith("workHome") and c.property("text"):
                assert p.x() >= -1 and p.y() >= -1 and p.x() + c.width() <= W + 1 and p.y() + c.height() <= H + 1, (what, c.objectName(), p, c.width(), c.height())
            if cls.startswith("WorkButton"):
                buttons.append((c.objectName(), p.x(), p.y(), p.x() + c.width(), p.y() + c.height()))
        for i, a in enumerate(buttons):
            for b in buttons[i + 1:]:
                assert a[3] <= b[1] or b[3] <= a[1] or a[4] <= b[2] or b[4] <= a[2], (what, a, b)

    def held(self, name="Seen", folder=True):
        """A book that was split before."""
        path = self.pdf(name)
        out = self.tmp / "split before"
        out.mkdir(exist_ok=True)
        (out / "x.pdf").write_bytes(b"%PDF")
        self.b.library().record_split(path, out, 1)
        self.b.historyVm.refresh()
        (e,) = self.b.add_paths([path])
        return e, out

    def shut(self):
        self.finder.go.set()
        self.h.shutdown()
        self.b.shutdown()
        self.win.close()
        self.engine.deleteLater()


@pytest.fixture
def w(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    said: list[str] = []
    qInstallMessageHandler(lambda mode, ctx, msg: said.append(msg) if mode != QtMsgType.QtDebugMsg else None)
    x = Window(tmp_path)
    yield x
    x.shut()
    qInstallMessageHandler(None)
    assert [m for m in said if "qml" in m.lower() or "Binding" in m] == []


# ------------------------------------------------------------------- no book

def test_no_book_the_drop_place_the_buttons_and_the_keys(w):
    w.is_("empty")
    assert w.text("workDropWords") == "Drop a book here" and not w.shows("workLeft")
    w.shot("empty")
    w.settled()
    w.rec.took()
    w.click("workDrop")
    w.click("workHomeDo_add")
    w.click("workHomeDo_addFolder")
    w.key(K.Key_Return)
    assert w.rec.took() == ["ask:addBooks", "ask:addBooks", "ask:addFolder", "ask:addBooks"]
    w.key(K.Key_Escape)
    assert w.rec.took() == ["back"]


def test_only_the_keys_that_mean_something_here_go_on_to_the_window(w):
    w.is_("empty")
    for key, mod in ((K.Key_F1, NONE), (K.Key_F5, NONE), (K.Key_F5, SHIFT), (K.Key_O, CTRL), (K.Key_O, CTRL | SHIFT),
                     (K.Key_W, CTRL), (K.Key_4, CTRL), (K.Key_L, CTRL | SHIFT), (K.Key_Up, ALT), (K.Key_Down, ALT)):
        w.rec.took()
        w.key(key, mod)
        assert w.rec.took() == [f"passed:{int(key)}"], (key, mod)
    for key, mod in ((K.Key_G, NONE), (K.Key_B, NONE), (K.Key_Delete, NONE), (K.Key_Z, CTRL), (K.Key_T, CTRL), (K.Key_2, CTRL),
                     (K.Key_F2, NONE), (K.Key_F8, NONE), (K.Key_Space, NONE), (K.Key_R, CTRL)):
        w.key(key, mod)
        assert w.rec.took() == [], (key, "acts on chapters that are not on the screen")
    QTest.keyClick(w.win, "?")
    assert w.rec.took() == ["ask:keys"]


# ------------------------------------------------------------------- a book waits, is read

def test_a_book_being_read_shows_its_share_its_words_and_its_first_page(w):
    w.finder.hold = {f"{LONG}.pdf"}
    w.b.add_paths([w.pdf(LONG), w.pdf("Second")])
    w.is_("finding")
    assert wait_until(lambda: w.b.property("progress") == 0.4)
    QTest.qWait(300)
    assert w.text("workHomeTitle") == "Finding the chapters" and w.text("workHomeShare") == "40 %"
    assert w.text("workHomeStage") == "Reading the headings of the pages"
    assert "never changed" in w.text("workHomeText") and w.text("workHomePages") == "12 pages"
    assert w.at("workHomeName").property("lineCount") <= 2 and w.text("workHomeName").startswith("The Made Up Book")
    assert wait_until(lambda: w.at("workHomePage").property("ready"), 10)
    paper = w.at("workHomePage").property("paper")
    assert paper.height() > 430, "the page is the largest thing on the screen"
    bar = w.at("workHomeBar")
    assert abs(bar.width() / bar.parentItem().width() - 0.4) < 0.02
    w.shot("finding")
    w.click("workHome", B.RightButton)
    assert w.rec.took() == ["menu:book:0"]
    w.b.selectBook(1)
    w.is_("waiting")
    assert w.text("workHomeTitle") == "Waiting for its turn" and "is being read first" in w.text("workHomeText")
    assert not w.shows("workHomeBar")
    w.shot("waiting")


def test_esc_stops_and_the_stopped_book_can_be_read_again_or_taken_off(w):
    w.finder.hold = {"A.pdf"}
    w.b.add_paths([w.pdf("A")])
    w.is_("finding")
    w.settled()
    w.key(K.Key_Escape)
    w.is_("stopped")
    assert w.text("workHomeHead") == "Stopped before the chapters were found" and w.text("workHomeBook") == "A"
    w.shot("stopped")
    w.key(K.Key_Menu)
    assert w.rec.took() == ["menu:book:0"]
    w.settled()
    w.key(K.Key_Return)
    w.is_("finding")
    w.settled()
    w.key(K.Key_Escape)
    w.is_("stopped")
    w.settled()
    w.click("workHomeDo_remove")
    w.is_("empty")


def test_enter_pressed_for_the_screen_before_does_nothing(w):
    """Shown red with the 350 ms rule of app.workHome taken out: a book that has just failed is read again unasked."""
    w.finder.broken = {"A.pdf": "x"}
    w.b.add_paths([w.pdf("A")])
    assert wait_until(lambda: w.h.state == "failed", 30)
    QTest.keyClick(w.win, K.Key_Return)
    assert w.h.state == "failed"


def test_a_key_held_down_answers_nothing(w):
    """Shown red with `held` taken out of handle(): the second of two books would be taken as answered too."""
    w.held("Seen")
    w.is_("held")
    w.settled()
    for key in (K.Key_Return, K.Key_Escape):
        QGuiApplication.sendEvent(w.win, QKeyEvent(QEvent.Type.KeyPress, key, NONE, "", True))
        QTest.qWait(30)
    assert w.h.state == "held" and w.rec.took() == []


# ------------------------------------------------------------------- failed, held

def test_a_long_reason_is_whole_and_scrolls(w):
    w.finder.broken = {f"{LONG}.pdf": "The reason goes on. " * 150}
    w.b.add_paths([w.pdf(LONG)])
    w.is_("failed")
    why = w.at("workHomeWhy")
    assert "The reason goes on." in w.text("workHomeWhyText")
    assert why.property("interactive") and why.property("contentHeight") > why.height()
    w.shot("failed")
    assert w.shows("workHomeDo_again") and w.shows("workHomeDo_remove")


def test_a_book_seen_before_waits_for_his_answer(w):
    e, out = w.held()
    w.is_("held")
    assert w.text("workHomeHead") == "Seen this book before" and "Nothing has been done" in w.text("workHomeCardNote")
    w.shot("held")
    w.click("workHomeDo_earlier")
    assert [os.path.normcase(p) for p in w.opened] == [os.path.normcase(str(out))]
    w.settled()
    w.key(K.Key_Return)
    assert wait_until(lambda: e.has_plan, 30), "Add anyway"
    w.held("Again")
    w.b.selectBook(1)
    w.is_("held")
    w.click("workHomeDo_skip")
    assert len(w.b._entries) == 1


# ------------------------------------------------------------------- where he left off

def some_books(w, n=3):
    entries = w.b.add_paths([w.pdf(f"Book {i}") for i in range(n)])
    assert wait_until(lambda: all(e.has_plan and not e.running for e in entries), 30)
    return entries


def test_where_he_left_off_by_mouse_and_by_keys(w):
    w.held("Old one")
    w.b.removeBook(0)
    some_books(w)
    out = w.tmp / "split before"
    w.b.selectBook(-1)
    w.is_("none")
    keys = [r["key"] for r in w.h.left.rows]
    assert len(keys) == 4 and keys[-1].startswith("split:")
    assert w.text("workDropWords") == "Pick a book on the right, or add another."
    w.shot("none")
    w.click(f"workLeftFolder_{keys[-1]}")
    assert [os.path.normcase(p) for p in w.opened] == [os.path.normcase(str(out))]
    w.click("workHistory")
    assert w.rec.took() == ["ask:history"]
    w.key(K.Key_Down)
    w.key(K.Key_Down)
    w.key(K.Key_Up)
    assert w.at("workHome").property("mark") == keys[0]
    w.key(K.Key_Escape)
    assert w.at("workHome").property("mark") == "" and w.rec.took() == []
    w.key(K.Key_Down)
    w.key(K.Key_Down)
    w.key(K.Key_Menu)
    menu = w.win.findChild(QObject, "workHomeMenu")
    assert menu.property("visible")
    w.key(K.Key_Escape)
    w.key(K.Key_Return)
    assert w.h.state == "" and w.b.property("selectedBook") == 1
    w.b.selectBook(-1)
    w.is_("none")
    w.click(f"workLeft_{keys[2]}")
    assert w.b.property("selectedBook") == 2


def test_a_folder_that_has_gone_says_so(w):
    _, out = w.held("Old one")
    w.b.removeBook(0)
    (out / "x.pdf").unlink()
    out.rmdir()
    w.b.historyVm.refresh()
    some_books(w, 1)
    w.b.selectBook(-1)
    w.is_("none")
    key = w.h.left.rows[-1]["key"]
    w.said.clear()
    w.click(f"workLeftFolder_{key}")
    assert w.opened == [] and len(w.said) == 1 and "no longer there" in w.said[0]


# ------------------------------------------------------------------- a folder of books

def look_through(w, n=4, sub="books", state="done"):
    for i in range(n):
        w.pdf(f"Book {i}", sub=sub)
    (w.tmp / sub).mkdir(exist_ok=True)
    w.b.folderScanVm.start(QUrl.fromLocalFile(str(w.tmp / sub)))
    w.is_("folder")
    assert wait_until(lambda: w.b.folderScanVm.state == state, 30)
    QTest.qWait(80)


def test_the_books_of_a_folder_are_ticked_and_added(w):
    look_through(w)
    scan = w.b.folderScanVm
    assert w.text("workFolderHead").startswith("4 books in ") and w.text("workFolderAdd") == "Add 4 books"
    w.shot("folder")
    w.click("workFolderRow_1")
    assert scan.chosenCount == 3 and w.text("workFolderAdd") == "Add 3 books"
    w.key(K.Key_Down)
    w.key(K.Key_Space)
    assert scan.chosenCount == 2 and not scan.model.rows[2]["checked"]
    w.click("workFolderAll")
    assert scan.chosenCount == 0 and w.text("workFolderAll") == "Tick all" and not w.at("workFolderAdd").isEnabled()
    w.settled()
    w.key(K.Key_Return)
    assert w.h.state == "folder" and not w.b._entries, "nothing ticked: nothing is added"
    w.key(K.Key_A, CTRL)
    assert scan.chosenCount == 4
    w.click("workFolderRow_3", B.RightButton)
    menu = w.win.findChild(QObject, "workHomeMenu")
    assert menu.property("visible") and scan.chosenCount == 4, "a right-click ticks nothing"
    w.key(K.Key_Escape)
    assert not menu.property("visible") and w.h.state == "folder"
    w.key(K.Key_Return)
    assert len(w.b._entries) == 4 and scan.state == ""


def test_the_folder_list_lets_no_key_through_to_the_book_beneath_it(w):
    """Shown red by letting F5 and Ctrl+W through: they would act on a book he cannot see."""
    some_books(w, 1)
    look_through(w, 2)
    w.rec.took()
    for key, mod in ((K.Key_F5, NONE), (K.Key_W, CTRL), (K.Key_E, CTRL), (K.Key_Up, ALT), (K.Key_Down, ALT), (K.Key_Delete, NONE)):
        w.key(key, mod)
    assert w.rec.took() == [] and w.h.state == "folder" and len(w.b._entries) == 1
    w.key(K.Key_Escape)
    assert w.h.state == "" and w.b.property("selectedBook") == 0 and len(w.b._entries) == 1


def test_books_that_cannot_be_used_are_grey_with_the_reason_and_a_long_list_scrolls(w):
    (w.tmp / "books").mkdir()
    (w.tmp / "books" / "Broken.pdf").write_bytes(b"this is no PDF at all")
    w.pdf(LONG, sub="books")
    look_through(w, 14)
    rows = w.b.folderScanVm.model.rows
    bad = next(r for r in rows if r["name"].startswith("Broken"))
    assert not bad["enabled"] and bad["note"]
    n = w.b.folderScanVm.chosenCount
    lst = w.at("workFolderList")
    w.key(K.Key_End)
    assert lst.property("contentY") > 0
    w.key(K.Key_Home)
    for _ in range(bad["index"]):
        w.key(K.Key_Down)
    w.key(K.Key_Space)
    assert w.b.folderScanVm.chosenCount == n
    w.shot("folder-long")
    assert w.shows("workFolderAdd")


def test_an_empty_folder_and_a_look_that_is_stopped(w):
    look_through(w, 0, "nothing")
    assert w.text("workFolderHead") == "No PDF books in this folder"
    w.shot("folder-none")
    w.settled()
    w.key(K.Key_Return)
    w.click("workFolderPick")
    assert w.rec.took() == ["ask:addFolder", "ask:addFolder"]
    w.click("workFolderCancel")
    w.is_("empty")
    scan = w.b.folderScanVm
    scan._state, scan._folder, scan._progress, scan._text = "scanning", r"D:\Books\Class 12", 0.3, "Counting the pages of ABC.pdf"
    scan.changed.emit()
    w.is_("folder")
    assert w.text("workFolderHead") == "Looking through the folder" and w.text("workFolderText") == "Counting the pages of ABC.pdf"
    w.shot("folder-looking")
    w.key(K.Key_Escape)
    w.is_("empty")


# ------------------------------------------------------------------- the book list

def open_list(w):
    w.click("bookButton")
    assert w.win.findChild(QObject, "workBooks").property("visible")
    w.rec.took()
    QTest.qWait(320)


def list_is_open(w):
    return w.win.findChild(QObject, "workBooks").property("visible")


def test_the_book_list_by_mouse_and_by_keys(w):
    some_books(w)
    w.b.selectBook(1)
    open_list(w)
    w.shot("books")
    if not list_is_open(w):
        open_list(w)
    box = w.win.findChild(QObject, "workBooks")
    assert box.property("at") == 1 and w.text("workBookSays_1") == "open now" and w.text("workBookSays_0") != "open now"
    assert not any(c.objectName() == "workBooksEntry_book:0" for c in w.all()), "the bar's own line for a book is not shown twice"
    w.key(K.Key_Down)
    w.key(K.Key_Return)
    assert w.rec.took() == ["picked:book:2"] and not list_is_open(w)
    assert w.win.activeFocusItem().objectName() == "workView", "the keys come back"
    open_list(w)
    w.click("workBookRow_0")
    assert w.rec.took() == ["picked:book:0"]
    open_list(w)
    w.key(K.Key_End)
    w.key(K.Key_Return)
    assert w.rec.took() == ["picked:throwAway"]
    open_list(w)
    w.click("workBooksEntry_addFolder")
    assert w.rec.took() == ["picked:addFolder"]
    open_list(w)
    w.click("workBooksEntry_removeExported")
    assert w.rec.took() == [] and list_is_open(w), "a grey line does nothing"
    w.key(K.Key_Escape)
    assert not list_is_open(w) and w.rec.took() == []
    open_list(w)
    QTest.mouseClick(w.win, B.LeftButton, NONE, QPoint(1200, 650))
    QTest.qWait(40)
    assert not list_is_open(w)


def test_enter_that_opened_the_list_does_not_choose_from_it(w):
    some_books(w, 1)
    w.click("bookButton")
    w.rec.took()
    w.win.findChild(QObject, "workBooks").setProperty("openedAt", 9e15)
    w.key(K.Key_Return)
    assert w.rec.took() == [] and list_is_open(w)


def test_a_row_of_the_list_has_its_menu_and_its_way_off(w):
    a, b, c = some_books(w)
    w.b.selectBook(0)
    open_list(w)
    w.click("workBookRow_2", B.RightButton)
    menu = w.win.findChild(QObject, "workBookMenu")
    assert menu.property("visible") and list_is_open(w)
    ids = [x.get("id") for x in w.h.bookMenu(2)]
    assert ids[:4] == ["open", "show", "again", "remove"]
    w.shot("books-menu")
    if not menu.property("visible"):
        if not list_is_open(w):
            open_list(w)
        w.click("workBookRow_2", B.RightButton)
    for _ in range(2):
        w.key(K.Key_Down)
    w.key(K.Key_Return)
    QTest.qWait(60)
    assert w.rec.took() == ["row:show"] and [os.path.basename(p) for p in w.opened] == ["Book 2.pdf"]
    assert wait_until(lambda: list_is_open(w), 1)
    # x and Del take the row off, and the list stays open for the next one
    w.click("workBookOff_2")
    assert [e.uid for e in w.b._entries] == [a.uid, b.uid] and list_is_open(w)
    w.key(K.Key_Home)
    w.key(K.Key_Down)
    w.key(K.Key_Delete)
    assert [e.uid for e in w.b._entries] == [a.uid] and list_is_open(w)


def test_a_book_with_changes_is_asked_about_and_enter_keeps_it(w):
    (e,) = some_books(w, 1)
    w.b.selectBook(0)
    e.changed()
    w.b._refresh_plan()
    open_list(w)
    w.click("workBookOff_0")
    box = w.win.findChild(QObject, "workRemoveBox")
    assert box.property("visible") and "will be lost" in box.property("text") and len(w.b._entries) == 1
    w.shot("remove-box")
    if box.property("visible"):
        QTest.qWait(320)
        w.key(K.Key_Return)
    assert len(w.b._entries) == 1 and not box.property("visible"), "Enter is the answer that loses nothing"
    w.b.askRemoveBook(0)
    QTest.qWait(60)
    w.key(K.Key_Escape)
    assert len(w.b._entries) == 1 and list_is_open(w)
    w.key(K.Key_Escape)
    assert not list_is_open(w)
    w.b.askRemoveBook(0)                              # Ctrl+W: the box comes without the list
    QTest.qWait(60)
    assert box.property("visible") and not list_is_open(w)
    QTest.mouseClick(w.win, B.LeftButton, NONE, QPoint(20, 600))
    QTest.qWait(40)
    assert len(w.b._entries) == 1 and not box.property("visible")
    assert w.win.activeFocusItem().objectName() == "workView"
    w.b.reanalyse()
    QTest.qWait(60)
    again = w.win.findChild(QObject, "workAgainBox")
    assert again.property("visible")
    QTest.qWait(320)
    w.key(K.Key_Return)
    QTest.qWait(300)
    assert e.unexported and e.has_plan and not again.property("visible"), "Enter is the answer that loses nothing"
    w.b.reanalyse()
    QTest.qWait(60)
    w.click("workAskSecond")
    assert wait_until(lambda: e.has_plan and not e.unexported, 30)
    e.changed()
    w.b.askRemoveBook(0)
    QTest.qWait(60)
    w.click("workAskSecond")
    assert w.b._entries == []


def test_forty_books_fit_the_window_and_scroll(w):
    from splitplus.ui.books import BookEntry, BookState
    entries = []
    for i in range(40):
        p = BookPlan(str(w.tmp / f"{LONG} {i}.pdf"), f"f{i}", 300, sections=[Section(1, 300, title="Sets", number="1")])
        entries.append(BookEntry(f"{LONG} {i}.pdf", p, state=BookState.ANALYSING if i == 3 else BookState.READY, progress=0.6))
    w.b.set_entries(entries)
    w.b.selectBook(35)
    open_list(w)
    box = w.win.findChild(QObject, "workBooks")
    assert box.property("height") <= w.win.height() - 80
    assert w.shows("workBooksEntry_throwAway") and w.shows("workBookRow_35"), "the book in front is not in sight"
    row, lst = w.at("workBookRow_35"), w.at("workBookList")
    top = row.mapToItem(lst, QPointF(0, 0)).y()
    assert -1 <= top and top + row.height() <= lst.height() + 1
    w.key(K.Key_Home)
    assert w.shows("workBookProgress_3")
    w.shot("books-forty")


def test_only_files_that_are_there_are_used():
    """No colour typed in a screen, nothing under 13 px, no control character, LF ends."""
    import re
    for name in ("WorkHome.qml", "WorkFolder.qml", "WorkBooks.qml"):
        raw = (QML / name).read_bytes()
        text = raw.decode("utf-8")
        assert b"\r" not in raw and len(text.splitlines()) < 700
        assert not re.search(r'"#[0-9a-fA-F]{6}', text) and not re.search(r"[\x00-\x08\x0b-\x1f\ue000-\uf8ff]", text)
        assert all(int(n) >= 13 for n in re.findall(r"pixelSize: (\d+)", text))
