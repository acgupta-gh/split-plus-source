"""The whole-book table on the screen (WorkTableView, WorkCell, WorkTableRow, WorkTablePage): real keys
and presses, off-screen, with a stand-in for app.workTable (table_standin.py). A frame around the view
passes on the keys as WorkView does."""
from __future__ import annotations

import itertools
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import (Property, QObject, QPoint, QPointF, Qt, QtMsgType, QUrl, Signal, Slot,  # noqa: E402
                            qInstallMessageHandler)
from PySide6.QtGui import QColor, QGuiApplication, QKeyEvent, QWheelEvent  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.ui.app import QML_DIR, create_app  # noqa: E402
from splitplus.ui.models import PageProvider  # noqa: E402
from table_standin import Row, Table  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: E402,F401
from tests.test_work_table import desk as real_book  # noqa: E402,F401

K, M = Qt.Key, Qt.KeyboardModifier
NONE, CTRL, SHIFT, ALT = M.NoModifier, M.ControlModifier, M.ShiftModifier, M.AltModifier
SIZES = [(1266, 645), (1100, 596)]               # the window less the bar of 44
BOOKS = itertools.count(1000)
WIDE_PAGE, TURNED_PAGE, PAGES = 5, 6, 60


@pytest.fixture(scope="module")
def pdf(tmp_path_factory):
    path = tmp_path_factory.mktemp("table") / "book.pdf"
    doc = pymupdf.open()
    for n in range(1, PAGES + 1):
        w, h = (842, 595) if n in (WIDE_PAGE, TURNED_PAGE) else (595, 842)
        p = doc.new_page(width=w, height=h)
        c = QColor.fromHsv(n * 25 % 360, 40, 245)
        p.draw_rect(p.rect, color=None, fill=(c.redF(), c.greenF(), c.blueF()))
        p.insert_text((60, 90), f"Page {n}", fontsize=40)
        for i in range(24):
            p.insert_text((60, 140 + i * 18), "The entry is passed on the date of the change and not at the end.", fontsize=12)
    doc.save(path)
    doc.close()
    return str(path)


class App(QObject):
    changed = Signal()

    def __init__(self, table):
        super().__init__()
        self.vm, self.book, self._dark, self.said = table, 0, False, []

    def entry_by_uid(self, _uid): return None

    @Slot(str)
    def message(self, text): self.said.append(text)

    workTable = Property(QObject, lambda s: s.vm, constant=True)
    bookKey = Property(int, lambda s: s.book, notify=changed)
    dark = Property(bool, lambda s: s._dark, notify=changed)
    pageTurns = Property("QVariantMap", lambda s: {str(TURNED_PAGE): 90}, constant=True)
    pageCleans = Property("QVariantMap", lambda s: {}, constant=True)
    pageTilts = Property("QVariantMap", lambda s: {}, constant=True)
    pageSources = Property("QVariantMap", lambda s: {}, constant=True)


class Pages(PageProvider):
    def __init__(self, app, path):
        super().__init__(app)
        self.path, self.asked = path, []

    def requestImage(self, id, size, requestedSize):  # noqa: A002
        self.asked.append((int(id.split("/")[1].split("?")[0]), requestedSize.height()))
        return super().requestImage(id, size, requestedSize)


FRAME = """import QtQuick
import QtQuick.Window
Window { id: w; visible: true; color: Press.bg; width: 1266; height: 645
    property var told: []
    Binding { target: Theme; property: "dark"; value: app.dark }
    property var left: []
    Rectangle { id: frame; anchors.fill: parent; color: Press.bg; focus: true
        Keys.onPressed: (ev) => {
            const m = ev.modifiers
            if (view.handle(ev, !!(m & Qt.ControlModifier), !!(m & Qt.ShiftModifier), !!(m & Qt.AltModifier))) { ev.accepted = true; return }
            if (ev.key !== Qt.Key_Control && ev.key !== Qt.Key_Shift && ev.key !== Qt.Key_Alt) w.left = [...w.left, ev.key]
        }
        WorkTableView { id: view; anchors.fill: parent
            onBack: w.told = [...w.told, ["back"]]
            onAsk: (what) => w.told = [...w.told, ["ask", what]]
            onMenuAsked: (key, item, x, y) => w.told = [...w.told, ["menu", key, item.objectName, x, y]]
        }
    }
}"""


class Desk:
    def __init__(self, engine, app, pages, win):
        self.engine, self.app, self.pages, self.win, self.t = engine, app, pages, win, app.vm
        self.view = self.get("workTable")

    def find(self, name, item=None):
        for c in (item or self.win.contentItem()).childItems():
            if c.objectName() == name:
                return c
            deep = self.find(name, c)
            if deep is not None:
                return deep
        return None

    def get(self, name):
        got = self.find(name)
        assert got is not None, name
        return got

    def every(self, item=None):
        for c in (item or self.win.contentItem()).childItems():
            if c.isVisible() and c.opacity() > 0:
                yield c
                yield from self.every(c)

    def settle(self):
        QTest.qWait(30)
        end = time.monotonic() + 20
        while time.monotonic() < end:
            if self.get("workTablePage").property("racing") or any(
                    c.metaObject().indexOfProperty("busy") >= 0 and c.property("busy") for c in self.every()):
                QTest.qWait(20)
                continue
            QTest.qWait(30)
            return
        raise AssertionError("a page was never drawn")

    def key(self, k, mods=NONE):
        QTest.keyClick(self.win, k, mods)
        QTest.qWait(5)

    def held(self, k, n, ms=5):
        """The key goes down and repeats, as Windows sends it."""
        send = lambda kind, rep: QGuiApplication.sendEvent(self.win, QKeyEvent(kind, k.value, NONE, "", rep))  # noqa: E731
        send(QKeyEvent.Type.KeyPress, False)
        for _ in range(n - 1):
            QTest.qWait(ms)
            send(QKeyEvent.Type.KeyPress, True)
        send(QKeyEvent.Type.KeyRelease, False)

    def type(self, text):
        for c in text:
            QTest.keyClick(self.win, c)
        QTest.qWait(5)

    def at(self, item, fx=0.5, fy=0.5):
        item = self.get(item) if isinstance(item, str) else item
        p = item.mapToScene(QPointF(fx * item.width(), fy * item.height()))
        return QPoint(round(p.x()), round(p.y()))

    def click(self, item, fx=0.5, fy=0.5, button=Qt.MouseButton.LeftButton):
        QTest.mouseClick(self.win, button, NONE, self.at(item, fx, fy))
        QTest.qWait(10)

    def press_row(self, i, box, button=Qt.MouseButton.LeftButton):
        """A press on row i, in the column `box` (its strip, if it has one, is not the row)."""
        row, (x, w) = self.get(f"workTableRow_{i}"), self.cols()[box]
        p = row.mapToScene(QPointF(x + w / 2, 15))
        QTest.mouseClick(self.win, button, NONE, QPoint(round(p.x()), round(p.y())))
        QTest.qWait(10)

    def cols(self):
        return self.view.property("cols").toVariant()

    def cell(self, box):
        return self.get("workCell_" + box)

    def typing(self):
        return next((b for b in ("number", "name", "start", "end") if self.cell(b).hasActiveFocus()), "")

    def told(self):
        got = self.listed("told")
        self.win.setProperty("told", [])
        return got

    def listed(self, name):
        got = self.win.property(name)
        return got.toVariant() if hasattr(got, "toVariant") else got

    def did(self, *names):
        return [d for d in self.t.did if d[0] in names]

    def list_y(self):
        return self.get("workTableList").property("contentY")

    def small(self, i):
        return self.get(f"workTableNear_{i}").childItems()[0]

    def show(self, rows=None, **kw):
        self.t.fill(rows, **kw)
        QTest.qWait(20)


def opened(app, path):
    pages = Pages(app, path)
    engine = QQmlApplicationEngine()
    engine.addImageProvider("pages", pages)
    engine.rootContext().setContextProperty("app", app)
    c = QQmlComponent(engine)
    c.setData(FRAME.encode(), QUrl.fromLocalFile(str(QML_DIR / "try.qml")))
    win = c.create()
    assert win is not None, c.errorString()
    QTest.qWait(50)
    return Desk(engine, app, pages, win), c


def closed(d):
    d.win.close()
    QTest.qWait(50)
    d.win.deleteLater()
    d.engine.deleteLater()
    QTest.qWait(50)


@pytest.fixture(scope="module")
def made(pdf):
    create_app(["test"])
    got = opened(App(Table()), pdf)
    yield got
    closed(got[0])


@pytest.fixture
def desk(made):
    from table_standin import book
    d, problems = made[0], []

    def heard(kind, _context, text):
        if kind not in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg):
            problems.append(text)

    qInstallMessageHandler(heard)
    d.win.resize(1266, 645)
    d.app.book = next(BOOKS)                     # Qt keeps pictures by address: a book of its own each time
    d.pages._paths[d.app.book] = d.pages.path
    d.app._dark = False
    d.app.changed.emit()
    d.view.setProperty("keysOn", True)
    d.view.setProperty("answeredAt", 0)
    d.find("workTable").parentItem().forceActiveFocus()
    d.show(book(30))
    to_the_top(d)
    d.settle()
    d.app.said.clear()
    d.t.did.clear()
    d.pages.asked.clear()
    d.win.setProperty("told", [])
    d.win.setProperty("left", [])
    yield d
    QTest.mouseMove(d.win, QPoint(690, 5))
    QTest.qWait(20)
    qInstallMessageHandler(None)
    assert problems == []


def to_the_top(d):
    d.get("workTableList").setProperty("contentY", 0)
    d.view.setProperty("follow", True)


# ---------------------------------------------------------------- how it looks
def texts(desk):
    for c in desk.every():
        if c.metaObject().indexOfProperty("truncated") >= 0 and c.property("text"):
            yield c


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("state", ["part", "chapter", "draft", "refused", "unread"])
def test_nothing_is_cut_off_and_nothing_overlaps(desk, size, state):
    desk.win.resize(*size)
    rows = desk.t.rows_
    if state == "unread":
        rows[6].__dict__.update(st="unread", why="The page could not be read. " * 6)
    desk.t.setMark(rows[4].parts[1].key if state == "part" else rows[6].key)
    if state == "draft":
        desk.t.draftStep(1)
    if state == "refused":
        desk.t.keep(rows[6].key, "start", "9000")
    desk.settle()
    QTest.qWait(450)
    # words: whole, but for long names and the state words of a narrow row, which have their tip
    for c in texts(desk):
        if c.property("truncated"):
            r = c
            while r and not r.objectName().startswith("workTableRow_"):
                r = r.parentItem()
            assert r is not None, c.property("text")
            assert r.property("nameCut") or r.property("stateCut")
        assert c.property("font").pixelSize() >= 13
    # the page, its captions, the three small pages and the button are inside the window, apart
    w, h = size
    pieces = [desk.get(n) for n in ("workTableLarge", "workTableNear_0", "workTableNear_1", "workTableNear_2", "workTableYes")]
    boxes = []
    for p in pieces:
        a, b = desk.at(p, 0, 0), desk.at(p, 1, 1)
        assert a.x() >= desk.view.property("leftW") and b.x() <= w and a.y() >= 32 and b.y() <= h, p.objectName()
        boxes.append((a, b))
    for (a, b), (c, d) in itertools.pairwise(boxes[1:]):
        assert b.y() <= c.y()
    assert boxes[0][1].x() < boxes[1][0].x()
    # the strip lies under its row and over no other
    strip, row = desk.get("workTableStrip"), desk.view.property("markedRow")
    assert strip.height() > 30
    assert row.height() == 30 + strip.height()
    assert desk.at(strip, 0, 0).y() == desk.at(row, 0, 0).y() + 30


def test_the_sizes_are_those_of_the_drawing(desk):
    assert desk.view.property("leftW") == 670
    large = desk.get("workTableLarge")
    assert abs(large.width() - 435) <= 1 and abs(large.height() - 580) <= 2
    assert 146 <= desk.small(0).height() <= 150
    desk.win.resize(1100, 596)
    QTest.qWait(20)
    assert desk.view.property("leftW") == 560
    assert desk.cols()["state"][1] == 96


def test_head_rows_are_words_only(desk):
    from table_standin import book
    rows = book(3)
    rows.insert(1, Row("head", "Part A", 0))
    desk.show(rows)
    desk.t.did.clear()
    desk.press_row(1, "name")
    assert desk.did("setMark") == []
    assert desk.get("workTableRow_1").property("head")


def test_no_chapters(desk):
    desk.show([])
    assert desk.t.count == 0
    assert any(c.property("text") == "No chapters yet." for c in texts(desk))
    desk.key(K.Key_Return)
    assert desk.told() == [["back"]]


# ---------------------------------------------------------------- keys
def test_keys_of_the_table(desk):
    want = [(K.Key_PageUp, NONE, ("walk", -1)), (K.Key_PageDown, NONE, ("walk", 1)), (K.Key_Up, CTRL, ("walk", -1)),
            (K.Key_Left, NONE, ("draftStep", -1)), (K.Key_Right, NONE, ("draftStep", 1)), (K.Key_Up, SHIFT, ("lineStep", -1)),
            (K.Key_Down, SHIFT, ("lineStep", 1)), (K.Key_C, NONE, ("newChapter",)), (K.Key_P, NONE, ("newPart",)), (K.Key_J, NONE, ("joinNext",)),
            (K.Key_L, NONE, ("leaveOut",)), (K.Key_R, NONE, ("turn", 90)), (K.Key_R, SHIFT, ("turn", 270)), (K.Key_U, CTRL, ("turn", 180)),
            (K.Key_F8, NONE, ("nextQuestion",)), (K.Key_Z, CTRL, ("undo",)), (K.Key_Y, CTRL, ("redo",)), (K.Key_Z, CTRL | SHIFT, ("redo",))]
    for k, mods, did in want:
        desk.t.did.clear()
        desk.key(k, mods)
        assert desk.t.did == [did], (k, mods)
    for k, mods, told in [(K.Key_W, NONE, ["ask", "allParts"]), (K.Key_G, NONE, ["ask", "allPages"]), (K.Key_Tab, NONE, ["back"]),
                          (K.Key_T, CTRL, ["back"])]:
        desk.key(k, mods)
        assert desk.told() == [told]
    # the whole-book keys go on to the working screen; letters with Ctrl or Alt do nothing here
    desk.t.did.clear()
    for k, mods in [(K.Key_E, CTRL), (K.Key_L, CTRL), (K.Key_N, CTRL), (K.Key_L, ALT), (K.Key_Down, ALT), (K.Key_F1, NONE)]:
        desk.key(k, mods)
    assert desk.t.did == [] and len(desk.listed("left")) == 6


def test_enter_answers_once(desk):
    desk.held(K.Key_Return, 5)
    assert len(desk.did("yes")) == 1
    desk.key(K.Key_Return)                       # a second Enter at once would answer the next question
    assert len(desk.did("yes")) == 1
    QTest.qWait(320)
    desk.key(K.Key_Return)
    assert len(desk.did("yes")) == 2
    QTest.qWait(320)
    desk.held(K.Key_Delete, 4)
    assert len(desk.did("no")) == 1
    QTest.qWait(320)
    QTest.mouseDClick(desk.win, Qt.MouseButton.LeftButton, NONE, desk.at("workTableYes"))
    assert len(desk.did("yes")) == 3


def test_nothing_left_goes_back_and_never_answers(desk):
    from table_standin import book
    desk.show(book(), main={"text": "Back to checking", "keys": "Enter", "id": "back"})
    desk.key(K.Key_Return)
    assert desk.told() == [["back"]] and desk.did("yes") == []


def test_escape_drops_the_move_first(desk):
    desk.key(K.Key_Right)
    desk.key(K.Key_Escape)
    assert desk.told() == []
    desk.key(K.Key_Escape)
    assert desk.told() == [["back"]]


def test_with_a_dialog_open_no_key_is_taken(desk):
    desk.view.setProperty("keysOn", False)
    for k in (K.Key_Return, K.Key_Down, K.Key_Delete, K.Key_F2):
        desk.key(k)
    assert desk.t.did == []


# ---------------------------------------------------------------- the boxes
def test_tab_walks_the_boxes_and_the_rows(desk):
    desk.key(K.Key_F2)
    assert desk.typing() == "name" and desk.cell("name").property("selectedText") == "Accounting for Partnership Firms"
    seen = []
    for _ in range(5):
        desk.key(K.Key_Tab)
        seen.append((desk.t.row().number, desk.typing()))
    assert seen == [("1", "start"), ("1", "end"), ("2", "number"), ("2", "name"), ("2", "start")]
    desk.key(K.Key_Backtab, SHIFT)
    assert desk.typing() == "name"
    desk.key(K.Key_Down)
    assert (desk.t.row().number, desk.typing()) == ("3", "name")
    assert desk.did("keep", "yes") == []         # nothing was typed, so nothing is written
    desk.key(K.Key_Return)
    assert desk.typing() == "" and desk.did("yes") == []
    desk.key(K.Key_Down)
    assert desk.t.row().number == "4"            # the keys are the table's again


def test_every_way_out_of_a_box_keeps_the_words_on_their_own_row(desk):
    ways = {"enter": lambda: desk.key(K.Key_Return), "tab": lambda: desk.key(K.Key_Tab), "down": lambda: desk.key(K.Key_Down),
            "page down": lambda: desk.key(K.Key_PageDown), "f8": lambda: desk.key(K.Key_F8), "other row": lambda: desk.press_row(7, "name"),
            "its state": lambda: desk.press_row(1, "state"), "the page": lambda: desk.click("workTableLarge", 0.5, 0.5),
            "ground": lambda: QTest.mouseClick(desk.win, Qt.MouseButton.LeftButton, NONE, QPoint(676, 300)),
            "settle": lambda: desk.view.metaObject().invokeMethod(desk.view, "settle"), "back": lambda: desk.click("workTableBack")}
    for how, leave in ways.items():
        desk.t.setMark(desk.t.rows_[1].key)
        desk.t.did.clear()
        desk.key(K.Key_F2)
        desk.type("Name by " + how)
        leave()
        assert desk.did("keep") == [("keep", desk.t.rows_[1].key, "name", "Name by " + how)], how
        assert desk.t.rows_[1].name == "Name by " + how
        desk.view.parentItem().forceActiveFocus()


def test_words_are_kept_when_something_else_takes_the_keys_or_the_row(desk):
    desk.key(K.Key_F2)
    desk.type("Taken by the screen")
    desk.view.parentItem().forceActiveFocus()    # as WorkView.settle() does: a bar button, a menu, a dialog
    assert desk.t.rows_[1].name == "Taken by the screen" and desk.typing() == ""
    desk.key(K.Key_F2)
    desk.type("Another row is marked")
    desk.t.setMark(desk.t.rows_[5].key)          # by the app itself (an answer elsewhere, an Undo)
    QTest.qWait(20)
    assert desk.t.rows_[1].name == "Another row is marked" and desk.t.rows_[5].name == "Retirement of a Partner"
    assert desk.cell("name").property("text") == "Retirement of a Partner"
    desk.t.setMark(desk.t.rows_[1].key)
    desk.key(K.Key_F2)
    desk.type("And gone at once")                # the screen goes away in the same moment
    desk.t.setMark(desk.t.rows_[5].key)
    desk.view.metaObject().invokeMethod(desk.view, "settle")
    assert desk.t.rows_[1].name == "And gone at once"


def test_typed_words_survive_a_new_list(desk):
    desk.key(K.Key_F2)
    desk.type("Half ty")
    desk.t.toggleOpen(desk.t.rows_[1].key)       # a new list (the part search landed): every row is made anew
    desk.t.rows_[1].name = "Another name"        # and the app's own name for it changed
    desk.t.refresh()
    QTest.qWait(30)
    assert desk.typing() == "name" and desk.cell("name").property("text") == "Half ty"
    desk.type("ped")
    desk.key(K.Key_Return)
    assert desk.t.rows_[1].name == "Half typed"


def test_a_box_not_typed_in_shows_the_new_name(desk):
    desk.key(K.Key_F2)
    desk.t.rows_[1].name = "Another name"
    desk.t.refresh()
    assert desk.cell("name").property("text") == "Another name"


def red(desk, box):
    """The red edge, as drawn."""
    p = desk.at(desk.cell(box), 0.5, 0)
    img = desk.win.grabWindow()
    c = img.pixelColor(round(p.x() * img.width() / desk.win.width()), round((p.y() + 1) * img.height() / desk.win.height()))
    return c.red() > 140 and c.green() < 90


@pytest.mark.parametrize("k,mods", [(K.Key_Return, NONE), (K.Key_Tab, NONE), (K.Key_Backtab, SHIFT), (K.Key_Down, NONE), (K.Key_Up, NONE),
                                    (K.Key_PageDown, NONE), (K.Key_F8, NONE), (K.Key_F2, NONE), (K.Key_T, CTRL)])
def test_refused_words_stay_with_their_reason_and_keep_the_keys(desk, k, mods):
    key = desk.t.marked
    desk.key(K.Key_9)                            # a digit pressed on the row begins its page number
    desk.type("999")
    assert desk.typing() == "start" and desk.cell("start").property("text") == "9999"
    desk.key(k, mods)
    assert desk.typing() == "start" and desk.cell("start").property("text") == "9999"
    assert desk.t.marked == key and desk.told() == []
    assert red(desk, "start")
    assert "The book has 900 pages." in [c.property("text") for c in texts(desk)]
    desk.key(K.Key_Escape)                       # the old page again, and the keys back
    assert desk.cell("start").property("text") == "13" and desk.typing() == "" and not red(desk, "start")
    assert desk.t._refused["why"] == ""


def test_refused_words_wait_while_he_looks_at_another_row(desk):
    key = desk.t.marked
    desk.key(K.Key_9)
    desk.type("999")
    desk.press_row(5, "name")
    assert desk.t.marked != key and desk.typing() == ""
    assert desk.cell("start").property("text") != "9999" and not red(desk, "start")
    desk.press_row(1, "name")
    assert desk.t.marked == key and desk.cell("start").property("text") == "9999" and red(desk, "start")
    desk.click(desk.cell("start"))
    desk.key(K.Key_A, CTRL)
    desk.type("14")
    desk.key(K.Key_Return)
    assert desk.t.rows_[1].start == 14 and not red(desk, "start") and desk.typing() == ""


def test_an_emptied_page_is_refused_too(desk):
    desk.key(K.Key_F2)
    desk.key(K.Key_Tab)
    desk.key(K.Key_Delete)
    desk.key(K.Key_Return)
    assert desk.typing() == "start" and desk.cell("start").property("text") == "" and red(desk, "start")


def test_going_away_drops_refused_words_and_says_so(desk):
    desk.key(K.Key_9)
    desk.type("999")
    desk.view.metaObject().invokeMethod(desk.view, "settle")
    assert desk.app.said == ["“9999” was not kept. The book has 900 pages."]
    assert desk.did("drop") and desk.typing() == ""


def test_a_refused_box_answers_nothing(desk):
    """Yes, No and the names pressed with a page in the box that is not accepted: nothing is answered."""
    desk.t.setMark(desk.t.rows_[4].parts[1].key)
    desk.t.did.clear()
    for name in ("workTableYes", "workTableNo", "workTableChip_3", "workTableAll", "workTableBack", "workTableNear_1"):
        desk.key(K.Key_F2)
        desk.key(K.Key_Tab)
        desk.type("9999")
        desk.click(name)
        assert desk.did("yes", "no", "nameKey", "draftPage") == [] and desk.told() == [] and desk.typing() == "start", name
        desk.key(K.Key_Escape)


def test_undo_in_a_box(desk):
    desk.key(K.Key_F2)
    desk.type("Wrong")
    desk.key(K.Key_Z, CTRL)
    assert desk.cell("name").property("text") == "Accounting for Partnership Firms" and desk.typing() == "name"
    assert desk.did("undo", "keep") == []
    desk.key(K.Key_Z, CTRL)
    assert len(desk.did("undo")) == 1
    desk.key(K.Key_Y, CTRL)
    assert len(desk.did("redo")) == 1


def test_letters_and_arrows_in_a_box_are_only_typing(desk):
    desk.key(K.Key_F2)
    desk.key(K.Key_Home)
    for k in (K.Key_Left, K.Key_Left, K.Key_L, K.Key_N, K.Key_Space, K.Key_1, K.Key_Delete):
        desk.key(k)
    desk.key(K.Key_End)
    desk.key(K.Key_Right)
    assert desk.t.did == [] and desk.typing() == "name"


def test_names_of_parts_are_offered(desk):
    desk.t.setMark(desk.t.rows_[4].parts[1].key)
    desk.key(K.Key_F2)
    assert not desk.cell("name").property("choosing")
    desk.type("Asserson")
    assert desk.cell("name").property("choosing")
    desk.key(K.Key_Return)                       # the near name was picked already
    assert desk.t.rows_[4].parts[1].name == "Assertion-Reason" and desk.typing() == ""
    desk.key(K.Key_F2)
    desk.type("sh")
    before = desk.t.marked
    desk.key(K.Key_Down)                         # in the open list the arrows pick, they do not go away
    assert desk.t.marked == before and desk.cell("name").property("pick") == 0
    desk.key(K.Key_Escape)                       # first the list, then the words
    assert desk.typing() == "name" and not desk.cell("name").property("choosing")
    desk.key(K.Key_Escape)
    assert desk.cell("name").property("text") == "Assertion-Reason"


def test_a_box_scrolled_away_comes_back_when_he_types(desk):
    desk.key(K.Key_F2)
    desk.type("Ab")
    wheel(desk, -3000)
    assert desk.list_y() > 200 and desk.typing() == "name"
    desk.type("c")
    QTest.qWait(30)
    assert desk.list_y() < 60 and desk.cell("name").property("text") == "Abc"


# ---------------------------------------------------------------- the mouse
def wheel(desk, by):
    p = QPointF(desk.at("workTableList", 0.5, 0.8))
    for _ in range(abs(by) // 120):
        e = QWheelEvent(p, p, QPoint(), QPoint(0, 120 if by > 0 else -120), Qt.MouseButton.NoButton, NONE, Qt.ScrollPhase.NoScrollPhase, False)
        QGuiApplication.sendEvent(desk.win, e)
        QTest.qWait(10)


def test_presses_on_rows(desk):
    desk.press_row(5, "name")
    assert desk.t.at == 5 and desk.typing() == ""
    desk.click(desk.cell("name"), 0.3)           # the marked row's name is a box
    assert desk.typing() == "name"
    desk.press_row(3, "start")                   # a number of another row: marked, and its box opens
    assert desk.t.at == 3 and desk.typing() == "start" and desk.cell("start").property("selectedText") == "53"
    desk.press_row(2, "state")
    assert desk.t.at == 2 and desk.typing() == ""
    p = desk.at("workTableRow_7", 0.3, 0.4)
    QTest.mouseDClick(desk.win, Qt.MouseButton.LeftButton, NONE, p)
    QTest.mouseClick(desk.win, Qt.MouseButton.LeftButton, NONE, p)
    assert desk.t.at in (6, 7)


def test_the_arrow_opens_and_the_list_stays_where_it_was(desk):
    wheel(desk, -120)
    y, mark = desk.list_y(), desk.t.marked
    assert y == 90                               # three rows a notch
    row = desk.t._model.rows[9]["key"]
    desk.click("workTableOpen_9")
    QTest.qWait(30)
    assert desk.did("toggleOpen") == [("toggleOpen", row)] and desk.t.marked == mark
    assert abs(desk.list_y() - y) <= 1
    assert desk.get("workTableRow_10").property("sub")
    desk.key(K.Key_Space)
    assert desk.did("toggleOpen")[-1] == ("toggleOpen", mark)


def test_typing_an_end_then_pressing_the_row_it_moves(desk):
    """The press keeps what was typed first; that moves the very row he pressed, which is marked all the same."""
    desk.key(K.Key_F2)
    desk.key(K.Key_Tab)
    desk.key(K.Key_Tab)
    assert desk.typing() == "end"
    desk.type("40")
    desk.press_row(2, "name")
    assert desk.t.rows_[2].start == 41 and desk.t.marked == desk.t.rows_[2].key


def test_menus(desk):
    desk.press_row(5, "name", Qt.MouseButton.RightButton)
    [[_, key, item, x, y]] = desk.told()
    assert key == desk.t.marked == desk.t.rows_[4].parts[1].key and item == "workTableRows"
    desk.click("workTableMore")
    assert desk.told()[0][:3] == ["menu", key, "workTableMore"]
    desk.key(K.Key_Menu)
    assert desk.told()[0][:3] == ["menu", key, "workTableMore"]
    desk.key(K.Key_F10, SHIFT)
    assert desk.told()[0][:2] == ["menu", key]
    desk.click("workTableBook")
    assert desk.told()[0][:2] == ["menu", "book"]
    desk.click(desk.cell("name"), button=Qt.MouseButton.RightButton)
    assert desk.told()[0][:2] == ["menu", key]
    desk.click("workTableLarge", button=Qt.MouseButton.RightButton)
    assert desk.told()[0][:2] == ["menu", key]


def test_the_strip(desk):
    desk.t.setMark(desk.t.rows_[4].parts[1].key)
    QTest.qWait(20)
    desk.t.did.clear()
    desk.click("workTableChip_4")
    assert desk.did("nameKey") == [("nameKey", 4)]
    desk.click("workTableStrip", 0.02, 0.5)      # its ground does nothing, and does not mark the row under it
    assert desk.t.did == [("nameKey", 4)]
    desk.click("workTableNo")
    assert desk.did("no") == [("no", desk.t.marked)]


# ---------------------------------------------------------------- the page
def test_the_page_beside_it(desk):
    desk.t.setMark(desk.t.rows_[4].parts[1].key)
    desk.settle()
    desk.t.did.clear()
    desk.click("workTablePaper", 0.5, 0.7)
    desk.click("workTablePaper", 0.5, 0.02)
    desk.click("workTableNear_0")
    assert desk.t.did == [("draftPlace", 0.7), ("draftPlace", 0.0), ("draftPage", 75)]
    start, end = desk.at("workTableGrab", 0.3), desk.at("workTablePaper", 0.3, 0.6)
    QTest.mousePress(desk.win, Qt.MouseButton.LeftButton, NONE, start)
    for i in range(1, 6):
        QTest.mouseMove(desk.win, start + (end - start) * i / 5)
        QTest.qWait(5)
    desk.t.refresh()                             # the list is told anew while the button is down
    assert desk.get("workTableLine").property("at") == pytest.approx(0.6, abs=0.02)
    QTest.mouseRelease(desk.win, Qt.MouseButton.LeftButton, NONE, end)
    assert desk.t.did[-1] == ("draftPlace", pytest.approx(0.6, abs=0.02))


def test_a_chapter_is_not_placed_on_the_page(desk):
    desk.click("workTablePaper", 0.5, 0.7)
    assert desk.did("draftPlace") == []


@pytest.mark.parametrize("page", [WIDE_PAGE, TURNED_PAGE])
def test_wide_and_turned_pages_show_whole(desk, page):
    desk.show([Row("front", "Front pages", 1), Row("chapter", "Wide", page, "1")])
    desk.settle()
    large = desk.get("workTableLarge")
    paper = large.property("paper")
    turned = page == TURNED_PAGE
    assert large.property("ready") and (paper.width() > paper.height()) != turned
    assert paper.width() <= large.width() and paper.height() <= large.height()


def test_the_ends_of_the_book_have_no_page_beside_them(desk):
    desk.t.setMark(desk.t.rows_[0].key)
    desk.settle()
    desk.t.did.clear()
    desk.click("workTableNear_0")
    assert desk.t.did == [] and desk.small(0).height() == desk.small(1).height()


# ---------------------------------------------------------------- a long book
def test_down_held_for_forty_rows(desk):
    from table_standin import book
    desk.show(book(60, 1), last=60)
    desk.settle()
    desk.pages.asked.clear()
    began = time.monotonic()
    desk.held(K.Key_Down, 40, ms=10)
    spent = time.monotonic() - began
    assert desk.t.at == 41 and desk.t.row().number == "40"
    over, body = desk.get("workCell_name"), desk.get("workTableList")
    desk.settle()
    assert desk.at(body, 0, 0).y() <= desk.at(over, 0, 0).y() and desk.at(over, 0, 1).y() <= desk.at(body, 0, 1).y()
    # only the rows he stopped on are drawn: the first, and the last with its three small ones
    assert len(desk.pages.asked) <= 9, desk.pages.asked
    assert desk.get("workTableLarge").property("ready")
    assert spent < 4


def test_sixty_chapters_open_and_scroll_quickly(desk):
    from table_standin import book
    rows = book(60, 1)
    desk.show(rows, last=70)
    began = time.monotonic()
    desk.t.toggleAllOpen()
    QTest.qWait(1)
    opened = time.monotonic() - began
    assert desk.t.count == 61 + 60 * 4
    made = [c for c in desk.every(desk.get("workTableList")) if c.objectName().startswith("workTableRow_")]
    assert len(made) < 40                        # only the rows in sight exist
    steps = []
    view = desk.get("workTableList")
    for y in range(0, 6000, 300):
        a = time.monotonic()
        view.setProperty("contentY", y)
        desk.win.grabWindow()
        steps.append(time.monotonic() - a)
    print("opened", round(opened, 3), "slowest screenful", round(max(steps), 3))
    assert opened < 1.0 and sorted(steps)[len(steps) // 2] < 0.25


def test_the_strip_of_the_last_row_is_in_sight(desk):
    rows = desk.t.rows_
    rows[-1].__dict__.update(st="check", why="No heading was found on this page.", no="No, join it to the one before")
    desk.key(K.Key_End)
    QTest.qWait(40)
    assert desk.t.row() is rows[-1]
    assert desk.at("workTableStrip", 0, 1).y() <= 645


# ---------------------------------------------------------------- with the real app.workTable
@pytest.fixture
def real(real_book):  # noqa: F811
    problems, it = [], real_book()
    app = App(it.t)
    app.book = next(BOOKS)
    qInstallMessageHandler(lambda kind, _c, text: problems.append(text) if kind not in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg) else None)
    d, c = opened(app, it.e.plan.pdf_path)
    d.pages._paths[app.book] = it.e.plan.pdf_path
    app.changed.emit()
    d.win.contentItem().childItems()[0].forceActiveFocus()
    d.settle()
    yield d, it
    qInstallMessageHandler(None)
    closed(d)
    assert problems == []


def test_a_real_book_put_right_in_the_table(real):
    d, it = real
    rows = it.rows()
    d.press_row(next(i for i, r in enumerate(rows) if r["name"] == "Relations"), "start")
    assert d.typing() == "start" and d.cell("start").property("selectedText") == "7"
    steps = it.steps()
    d.type("8")
    d.key(K.Key_Return)
    assert it.sec("Relations").start_page == 8 and it.sec("Sets").end_page == 7 and it.steps() == steps + 1
    assert d.typing() == "" and it.marked() == ["Relations"]
    d.key(K.Key_F2)
    d.type("Relations and Pairs")
    d.key(K.Key_Tab)
    assert it.sec("Relations and Pairs").start_page == 8 and d.typing() == "start" and it.steps() == steps + 2
    d.type("999")
    d.key(K.Key_Return)
    assert d.typing() == "start" and it.steps() == steps + 2 and red(d, "start")
    assert "The book has 40 pages." in [c.property("text") for c in texts(d)]
    d.key(K.Key_Escape)
    d.key(K.Key_Z, CTRL)
    d.key(K.Key_Z, CTRL)
    assert it.sec("Relations").start_page == 7 and it.steps() == steps
    d.settle()


def test_a_real_part_named_and_answered(real):
    d, it = real
    it.t.nextQuestion()
    while it.t.mark["kind"] != "part":
        it.t.nextQuestion()
    QTest.qWait(40)
    d.settle()
    steps = it.steps()
    d.key(K.Key_7)
    assert it.t.mark["name"] == "Long Answer" and it.steps() == steps + 1
    assert d.view.property("markedRow").property("rowKey") == it.t.mark["key"]
    assert d.at("workTableStrip", 0, 1).y() <= 645
    before = it.t.mark["key"]
    QTest.qWait(320)
    d.key(K.Key_Return)
    assert it.t.mark["key"] != before            # answered, and the next one is in front
    assert d.view.property("markedRow").property("rowKey") == it.t.mark["key"]


def test_every_row_of_a_real_book_shows_without_a_warning(real):
    d, it = real
    it.t.toggleAllOpen()
    it.t.first()
    for size in SIZES:
        d.win.resize(*size)
        for _ in range(it.t.count):
            assert d.view.property("markedRow") is not None, it.t.mark
            end = time.monotonic() + 2           # (a strip of another height: the list follows a moment later)
            while (low := d.at("workTableStrip", 0, 1).y()) > size[1] + 1 and time.monotonic() < end:
                QTest.qWait(20)
            assert low <= size[1] + 1
            for c in texts(d):
                if c.property("truncated"):
                    r = c
                    while r and not r.objectName().startswith("workTableRow_"):
                        r = r.parentItem()
                    assert r is not None, (c.property("text"), it.t.mark)
            d.key(K.Key_Down)
        it.t.first()


def test_harmless_without_its_table(desk):
    """Before app.workTable exists the view opens empty, says nothing and takes no key."""
    e = QQmlApplicationEngine()
    c = QQmlComponent(e)
    c.setData(b"import QtQuick\nWorkTableView { table: null; width: 1266; height: 645 }", QUrl.fromLocalFile(str(QML_DIR / "try.qml")))
    e.rootContext().setContextProperty("app", desk.app)
    view = c.create()
    assert view is not None, c.errorString()
    QTest.qWait(30)
    view.metaObject().invokeMethod(view, "settle")
    assert desk.app.said == [] and desk.t.did == []
    view.deleteLater()
    e.deleteLater()
    QTest.qWait(20)


# ---------------------------------------------------------------- "After the chapters" and the front pages (30 Dec 2026)
def after(state="all", said="Saved"):
    from table_standin import book
    rows = book(3)
    rows.insert(3, Row("head", "After the chapters", 0, saves=state, said=said))
    return rows


@pytest.mark.parametrize("state, said", [("all", "Saved"), ("some", "Some saved"), ("none", "Not saved")])
def test_the_one_switch_of_after_the_chapters(desk, state, said):
    desk.show(after(state, said))
    row = desk.get("workTableRow_3")
    assert desk.find("workTableSaves", row) is not None and desk.find("workTableSaves", desk.get("workTableRow_1")) is None
    shown = [c for c in desk.every(row) if c.metaObject().indexOfProperty("truncated") >= 0 and c.property("text")]
    assert {c.property("text") for c in shown} == {"After the chapters", said} and not any(c.property("truncated") for c in shown)
    desk.t.did.clear()
    desk.press_row(3, "name")
    assert desk.t.did == [], "its words are no switch"
    desk.press_row(3, "state")
    assert desk.t.did == [("saveAfter",)]
    desk.press_row(3, "name", Qt.MouseButton.RightButton)
    assert [x[:2] for x in desk.told() if x[0] == "menu"] == [["menu", row.property("rowKey")]]


def test_a_small_page_of_the_front_pages_is_shown_large(desk):
    desk.show(after())
    desk.press_row(0, "name")
    desk.t.did.clear()
    desk.settle()
    desk.click(desk.small(1))
    assert desk.t.did == [("showPage", 2)]
    desk.press_row(1, "name")
    desk.settle()
    desk.t.did.clear()
    desk.click(desk.small(1))
    assert desk.t.did == [("draftPage", desk.t.row().start + 1)], "a chapter's start goes there, as before"
