"""All pages in the new screen (WorkAllPages, WorkGridPage), with a stand-in for app.workPages.

The stand-in picks as Backend.pickPage does and notes what it is asked. The pictures are real: a
made-up book of 638 pages drawn by the app's own PageProvider, each page with a colour of its own.
"""
from __future__ import annotations

import os
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import (Property, QCoreApplication, QEvent, QObject, QPoint, QPointF, Qt, QtMsgType, QUrl,  # noqa: E402
                            Signal, Slot, qInstallMessageHandler)
from PySide6.QtGui import QColor, QKeyEvent  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.ui.app import QML_DIR, create_app  # noqa: E402
from splitplus.ui.listmodel import DictListModel  # noqa: E402
from splitplus.ui.models import Backend, PageProvider  # noqa: E402
from splitplus.ui.workpages import PagesWork as RealPagesWork  # noqa: E402
from tests import test_ui_wiring as wiring  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: E402,F401

PAGES = 638
ROLES = ["page", "tag", "tagKind", "tagY", "sign", "word", "tip", "leftOut", "picked", "cur"]
LONG = "Accounting for the Reconstitution of a Partnership Firm on the Admission, Retirement and Death of a Partner, with Notes"
SMALL, LARGE = (848, 596), (1014, 645)          # what is left of 1100x640 and 1266x689 beside the list, under the bar
K, NONE, SHIFT, CTRL, ALT = (Qt.Key, Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier,
                             Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.AltModifier)
LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
# page -> what is said about it
MARKS = {1: {"tag": "Front pages", "tagKind": "chapter"},
         5: {"word": "turned", "tip": "Turned 90° by you"},
         8: {"word": "sideways?", "sign": "check", "tip": "Sideways? Question"},
         12: {"word": "left out", "leftOut": True, "tip": "Left out by you"},
         13: {"tag": "1  " + LONG, "tagKind": "chapter"},
         16: {"tag": "MCQs", "tagKind": "part"},
         20: {"sign": "unread", "tip": "Could not be read"},
         25: {"tag": "2  Goodwill: Nature and Valuation  +1", "tagKind": "chapter", "tagY": 0.4},
         27: {"tag": "3  Change in Profit Sharing Ratio", "tagKind": "chapter"},
         30: {"tag": "Assertion-Reason Questions", "tagKind": "part"}}


def colour(page):
    return QColor.fromHsv(page * 37 % 360, 90 + page % 3 * 40, 240)


@pytest.fixture(scope="module")
def book(tmp_path_factory):
    path = tmp_path_factory.mktemp("pages") / "book.pdf"
    doc = pymupdf.open()
    for n in range(1, PAGES + 1):
        p = doc.new_page(width=842 if n == 5 else 595, height=595 if n == 5 else 842)
        c = colour(n)
        p.draw_rect(p.rect, color=None, fill=(c.redF(), c.greenF(), c.blueF()))
        p.insert_text((200, 300), str(n), fontsize=80)
    doc.save(path)
    doc.close()
    return str(path)


class PagesWork(QObject):
    told = Signal()
    reveal = Signal(int)
    slow = 0

    def __init__(self, app):
        super().__init__(app)
        self.a, self.did, self.note, self.anchor, self.marks = app, [], "", 0, MARKS
        self._cells = DictListModel(ROLES, self)
        self.fill()

    def rows(self):
        plain = {"tag": "", "tagKind": "", "tagY": 0.0, "sign": "", "word": "", "tip": "", "leftOut": False}
        return [plain | self.marks.get(n, {}) | {"page": n, "picked": n in self.a.picked, "cur": n == self.a.page}
                for n in range(1, self.a.count + 1)]

    def fill(self):
        self._cells.set_rows(self.rows())
        self.told.emit()
        self.a.changed.emit()

    cells = Property(QObject, lambda s: s._cells, constant=True)
    checksNote = Property(str, lambda s: s.note, notify=told)
    outText = Property(str, lambda s: "Keep them" if s.a.picked == {12, 13} else "Leave out", notify=told)

    def _say(self):
        if len(self.a.picked) > 1:
            return f"{len(self.a.picked)} pages picked"
        return f"Page {self.a.page}  {self.marks.get(self.a.page, {}).get('tip', '')}".strip()

    sayText = Property(str, _say, notify=told)

    @Slot(int, bool, bool)
    def pick(self, page, shift, ctrl):
        self.did.append(("pick", page, shift, ctrl))
        a = self.a
        page = max(1, min(a.count, page))
        if shift and self.anchor:
            run = set(range(min(self.anchor, page), max(self.anchor, page) + 1))
            a.picked = a.picked | run if ctrl else run
        else:
            a.picked = a.picked ^ {page} if ctrl else {page}
            self.anchor = page
        a.page = page
        self.fill()

    @Slot(int, bool)
    def step(self, by, shift):
        time.sleep(self.slow)
        self.pick(self.a.page + by, shift, False)

    @Slot()
    def space(self): self.pick(self.a.page, False, True)

    @Slot()
    def pickAll(self):
        self.did.append(("pickAll",))
        self.a.picked = set(range(1, self.a.count + 1))
        self.fill()

    @Slot(result=bool)
    def escape(self):
        self.did.append(("escape",))
        if len(self.a.picked) < 2:
            return False
        self.a.picked = {self.a.page}
        self.fill()
        return True

    def note_it(self, *what): self.did.append(what)

    @Slot()
    def pickMarked(self): self.note_it("pickMarked")

    @Slot(int)
    def turn(self, d): self.note_it("turn", d)

    @Slot()
    def leaveOrKeep(self): self.note_it("leaveOrKeep")

    @Slot()
    def start(self): self.note_it("start")

    @Slot(int)
    def move(self, by): self.note_it("move", by)

    @Slot()
    def part(self): self.note_it("part")

    @Slot(int, result=bool)
    def jump(self, page):
        self.note_it("jump", page)
        if page > self.a.count:
            return False
        self.a.page, self.a.picked = page, {page}
        self.fill()
        return True

    @Slot()
    def openChapter(self): self.note_it("openChapter")


class Start(QObject):
    changed = Signal()
    can_, short = True, "A chapter starts here"
    shortText = Property(str, lambda s: s.short, notify=changed)
    can = Property(bool, lambda s: s.can_, notify=changed)
    hint = Property(str, lambda s: "The files are cut at the top of page 88." if s.can_ else "Pick one page.", notify=changed)


class App(QObject):
    changed = Signal()
    message = Signal(str)

    def __init__(self):
        super().__init__()
        self.count, self.page, self.picked, self.marked, self.mode, self._dark = PAGES, 1, {1}, 0, "Chapters", False
        self.turns = {"5": 90}
        self.started, self.vm = Start(self), PagesWork(self)

    def entry_by_uid(self, _uid): return None

    workPages = Property(QObject, lambda s: s.vm, constant=True)
    chapterStart = Property(QObject, lambda s: s.started, constant=True)
    bookKey = Property(int, lambda s: 7, constant=True)
    dark = Property(bool, lambda s: s._dark, notify=changed)
    currentPage = Property(int, lambda s: s.page, notify=changed)
    pickedCount = Property(int, lambda s: len(s.picked), notify=changed)
    markedCount = Property(int, lambda s: s.marked, notify=changed)
    modeLabel = Property(str, lambda s: s.mode, notify=changed)
    pageTurns = Property("QVariantMap", lambda s: s.turns, notify=changed)
    pageSources = Property("QVariantMap", lambda s: {}, notify=changed)
    pageTilts = Property("QVariantMap", lambda s: {}, notify=changed)


class Pages(PageProvider):
    """The app's own drawing, noting which page was drawn and when it was done."""

    def __init__(self, app, path):
        super().__init__(app)
        self.path, self.asked, self.main = path, [], threading.get_ident()

    def path_for(self, _uid): return self.path

    def requestImage(self, id, size, requestedSize):  # noqa: A002
        assert threading.get_ident() != self.main, "a page was drawn on the screen's own thread"
        img = super().requestImage(id, size, requestedSize)
        self.asked.append((int(id.split("/")[1].split("?")[0]), time.monotonic()))
        return img


SOURCE = """import QtQuick
import QtQuick.Window
Window { id: w; visible: true; color: Press.bg; width: 1014; height: 645
    property var told: []
    Binding { target: Theme; property: "dark"; value: app.dark }
    function log(...a) { told = [...told, a.map(v => v !== null && typeof v === 'object' ? v.objectName : v)] }
    Item { id: keys; objectName: "keys"; anchors.fill: parent; focus: true
        Keys.onPressed: (e) => {
            const did = piece.handle(e, !!(e.modifiers & Qt.ControlModifier), !!(e.modifiers & Qt.ShiftModifier), !!(e.modifiers & Qt.AltModifier))
            if (!did && ![Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt].includes(e.key)) w.log("not mine", e.key)
            e.accepted = true
        }
        WorkAllPages { id: piece; anchors.fill: parent
            onMenuAsked: (key, item, x, y) => w.log("menu", key, item)
            onBack: w.log("back")
            onAsk: (what) => w.log("ask", what) }
    }
}"""


class Screen:
    def __init__(self, app, vm, pages, win):
        self.app, self.vm, self.pages, self.win = app, vm, pages, win
        self.panel, self.grid = self.find("workPagesPanel"), self.find("workGrid")

    def find(self, name, item=None):
        for c in (item or self.win.contentItem()).childItems():
            if c.objectName() == name:
                return c
            deep = self.find(name, c)
            if deep is not None:
                return deep
        return None

    def every(self, item=None):
        for c in (item or self.win.contentItem()).childItems():
            if c.isVisible():
                yield c
                yield from self.every(c)

    def cell(self, page): return self.find(f"workGridPage_{page}", self.grid)

    def cells(self):
        """The cells in use now, by page (the ones put aside are hidden)."""
        top, bottom = self.grid.property("contentY"), self.grid.property("contentY") + self.grid.height()
        return {c.property("page"): c for c in self.every(self.grid) if c.objectName().startswith("workGridPage_")
                and not c.property("away") and c.y() < bottom and c.y() + c.height() > top}

    def drawn(self, within=20.0):
        """Every page in view is there; how long it took."""
        since = time.monotonic()
        while time.monotonic() - since < within:
            QTest.qWait(5)
            pictures = [self.find("workPicture", c) for c in self.cells().values()]
            if pictures and all(p.isVisible() for p in pictures):
                return time.monotonic() - since
        waiting = [(c.property("page"), p.property("status"), p.property("source").toString()) for c in self.cells().values()
                   for p in [self.find("workPicture", c)] if not p.isVisible()]
        raise AssertionError(f"a page was never drawn: {waiting[:6]}, {len(self.pages.asked)} drawn, "
                             f"the last {time.monotonic() - self.pages.asked[-1][1] if self.pages.asked else -1:.1f} s ago")

    def told(self):
        got = self.win.property("told")
        got = got if isinstance(got, list) else got.toVariant()
        self.win.setProperty("told", [])
        return got

    def did(self):
        got, self.vm.did = self.vm.did, []
        return got

    def key(self, key, mods=NONE):
        QTest.keyClick(self.win, key, mods)
        QTest.qWait(10)

    def held(self, key, mods=NONE):
        """The same key again and again, as Windows sends it while it is held down."""
        text = chr(key).lower() if 32 < key < 127 else ""
        QCoreApplication.sendEvent(self.win, QKeyEvent(QEvent.Type.KeyPress, key, mods, text, True))
        QTest.qWait(1)

    def at(self, item, fx=0.5, fy=0.5):
        p = item.mapToScene(QPointF(fx * item.width(), fy * item.height()))
        return QPoint(round(p.x()), round(p.y()))

    def click(self, item, button=LEFT, mods=NONE, fy=0.5):
        QTest.mouseClick(self.win, button, mods, self.at(item, 0.5, fy))
        QTest.qWait(20)


def opened(app, vm, pages):
    """The panel in a window of its own; closed again at the end."""
    engine = QQmlApplicationEngine()
    engine.addImageProvider("pages", pages)
    engine.rootContext().setContextProperty("app", app)
    c = QQmlComponent(engine)
    c.setData(SOURCE.encode(), QUrl.fromLocalFile(str(QML_DIR / "try.qml")))
    win = c.create()
    assert win is not None, c.errorString()
    yield Screen(app, vm, pages, win)
    win.close()
    QTest.qWait(50)
    win.deleteLater()
    engine.deleteLater()
    QTest.qWait(50)


@pytest.fixture(scope="module")
def window(book):
    create_app(["test"])
    app = App()
    yield from opened(app, app.vm, Pages(app, book))


@pytest.fixture
def s(window):
    problems = []
    before = qInstallMessageHandler(lambda kind, _c, text: problems.append(text)
                                    if kind not in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg) else None)
    a, v = window.app, window.vm
    a.page, a.picked, a.marked, a.mode, a._dark, a.count, v.note, v.anchor, v.marks = 1, {1}, 0, "Chapters", False, PAGES, "", 1, MARKS
    a.started.can_, a.started.short = True, "A chapter starts here"
    window.panel.setProperty("jumpOn", False)
    window.find("keys").forceActiveFocus()
    size(window, LARGE)
    a.started.changed.emit()
    v.fill()
    v.reveal.emit(1)
    QTest.qWait(40)
    window.did(), window.told()
    yield window
    qInstallMessageHandler(before)
    assert problems == []


def size(s, wh):
    s.win.resize(*wh)
    QTest.qWait(60)


def box(item):
    p = item.mapToScene(QPointF(0, 0))
    return p.x(), p.y(), p.x() + item.width(), p.y() + item.height()


# ---- 638 pages: at once, and never a page he has scrolled past
def test_a_long_book_shows_only_what_is_in_view_and_shows_it_at_once(s):
    assert s.grid.property("count") == PAGES
    took = 99.0
    for page in (400, 60, 500, 250, 620):                             # the best of five: a busy PC stands still for seconds at times
        s.drawn()
        s.pages.asked.clear()
        since = time.monotonic()
        s.vm.reveal.emit(page)
        s.drawn()
        assert page in s.cells()
        took = min(took, max(t for _, t in s.pages.asked) - since)    # (looking for the pictures from here is slower than drawing them)
        if took < 1.0:
            break
    print(f"the first pages took {took * 1000:.0f} ms")
    assert took < 1.0, f"the first pages took {took:.2f} s"
    for page in range(20, PAGES, 60):
        s.vm.reveal.emit(page)
        QTest.qWait(20)
    made = [c for c in s.every(s.grid) if c.objectName().startswith("workGridPage_")]
    using = [c for c in made if not c.property("away")]
    assert len(using) <= s.grid.property("cols") * 6 and len(made) <= 150, "pages are made outside the view"


def test_page_down_held_never_waits_for_a_picture(s):
    s.drawn()
    s.pages.asked.clear()
    since, times = time.monotonic(), []
    while s.app.page < PAGES and time.monotonic() - since < 60:
        t = time.monotonic()
        s.held(K.Key_PageDown)
        times.append(time.monotonic() - t)
        QTest.qWait(20)
    took = time.monotonic() - since
    assert s.app.page == PAGES and PAGES in s.cells()
    s.drawn()
    seen = set(s.cells())
    print(f"PgDn held to the end {took:.2f} s, the longest {max(times) * 1000:.0f} ms, {len(s.pages.asked)} pages drawn")
    # the pages flown over are not drawn: what he stops at does not wait behind them
    asked = {p for p, _ in s.pages.asked}
    assert seen <= asked and len(asked) < 200


def test_the_pages_do_not_run_on_after_a_held_key_is_let_go(s):
    """Forty repeats that came while the grid was busy: only what it can keep up with counts."""
    s.drawn()
    s.key(K.Key_Right)
    s.did()
    s.vm.slow = 0.06                                                  # a PC that needs so long for a move
    try:
        since = time.monotonic()
        for _ in range(40):
            QCoreApplication.sendEvent(s.win, QKeyEvent(QEvent.Type.KeyPress, K.Key_Down, NONE, "", True))
        assert time.monotonic() - since < 1.5
        assert 1 <= len(s.did()) < 10
        s.key(K.Key_Down)                                             # a press of its own always counts
        s.key(K.Key_Down)
        assert len(s.did()) == 2
    finally:
        s.vm.slow = 0


def test_a_key_in_a_long_book_is_quick(s):
    s.drawn()
    t, c = time.monotonic(), time.process_time()
    for _ in range(20):
        QTest.keyClick(s.win, K.Key_Right)
    print(f"one arrow {(time.monotonic() - t) / 20 * 1000:.1f} ms")
    # by the processor's own clock, so a busy PC does not make it fail
    assert (time.process_time() - c) / 20 < 0.1


def test_a_cell_used_again_never_shows_the_page_that_stood_there(s):
    s.drawn()
    for page in (300, 40, 610, 13):
        s.vm.reveal.emit(page)
        s.drawn()
        img = s.win.grabWindow()
        r = img.width() / s.win.width()
        for n, c in s.cells().items():
            paper = s.find("workPicture", c).parentItem()
            at = s.at(paper, 0.5, 0.8)
            if n in MARKS or at.y() > s.win.height() - 4 or at.y() < 50:
                continue
            got, want = img.pixelColor(round(at.x() * r), round(at.y() * r)), colour(n)
            assert all(abs(x - y) < 12 for x, y in zip(got.getRgb()[:3], want.getRgb()[:3])), n


def test_another_book_fifty_times_with_the_pages_open(s):
    for i in range(50):
        s.app.count = 40 if i % 2 else PAGES
        s.app.page, s.app.picked = 1, {1}
        s.vm.fill()
        QTest.qWait(3)
    s.app.count = PAGES
    s.vm.fill()
    s.drawn()
    assert 1 in s.cells()


# ---- what stands on the page
@pytest.mark.parametrize("wh", [LARGE, SMALL])
@pytest.mark.parametrize("marked", [0, 24])
@pytest.mark.parametrize("state", ["one", "many", "cannot"])
def test_nothing_is_cut_and_nothing_overlaps(s, wh, marked, state):
    size(s, wh)
    s.app.marked = marked
    if state == "many":
        s.app.picked = set(range(1, PAGES + 1))
    if state == "cannot":
        s.app.started.can_, s.app.started.short = False, "Not a chapter start"
        s.app.started.changed.emit()
    s.vm.note = "Page checks are still running: more marks may come."
    s.app.page = 5
    s.vm.fill()
    QTest.qWait(40)
    tools = s.find("workPagesTools")
    row = [c for c in tools.childItems() if c.isVisible()]
    edges = [box(c) for c in row]
    assert all(a[2] <= b[0] for a, b in zip(edges, edges[1:]))
    assert edges[-1][2] <= wh[0] - 7
    say = s.find("workPagesSay")
    assert not say.property("truncated"), (say.property("text"), say.width())
    assert box(say)[2] <= edges[0][0]
    assert not s.find("workPagesNote").property("truncated")
    if marked and wh == LARGE:
        assert s.find("workPagesMarked").parentItem().isVisible()
    cols = s.grid.property("cols")
    assert cols == {LARGE: 9, SMALL: 7}[wh]
    met = set()
    for page in (1, 33):
        s.vm.reveal.emit(page)
        QTest.qWait(40)
        cells = s.cells()
        assert max(box(c)[2] for c in cells.values()) <= wh[0] - 11
        # a ribbon never lies over another tag, nor over the edge
        tags = {n: s.find(f"workGridTag_{n}", cells[n]) for n in MARKS if "tag" in MARKS[n] and n in cells}
        places = {n: box(t) for n, t in tags.items()}
        met |= set(places)
        for n, a in places.items():
            assert a[0] >= 12 and a[2] <= wh[0] - 11, n
            for m, b in places.items():
                assert n == m or a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], (n, m)
            c = box(cells[n])                                         # and it always stands over its own page
            assert a[0] <= c[2] - 30 and a[2] >= c[0] + 30, n
    assert met == {n for n in MARKS if "tag" in MARKS[n]}


def test_the_names_are_right_wherever_he_came_from(s):
    """After a jump the grid counts from another place than 0: the names were measured in the wrong rows."""
    def places():
        s.vm.reveal.emit(1)
        QTest.qWait(200)                                              # (measured one frame after the cells are made)
        cells = s.cells()
        return s.grid.property("contentY") - cells[1].y(), {n: (round(t.x()), round(t.width())) for n, c in cells.items()
                                                           for t in [s.find(f"workGridTag_{n}", c)] if t is not None}
    first = places()
    assert first[0] == -8 and {1, 13, 25, 27} <= set(first[1])
    for page in (33, 638, 310, 120, 600, 5, 638):
        s.vm.reveal.emit(page)
        QTest.qWait(40)
        assert places() == first, page


def test_what_is_said_under_and_over_a_page(s):
    s.app.page, s.app.picked = 6, {5, 6}
    s.vm.fill()
    s.vm.reveal.emit(1)
    s.drawn()
    cells = s.cells()

    def words(n):
        return (s.find("workGridNumber", cells[n]).property("text"), s.find("workGridWord", cells[n]).property("text"))
    assert words(12) == ("12", "left out") and words(5) == ("5", "turned") and words(9) == ("9", "")
    assert s.find("workPicture", cells[12]).property("opacity") == 0.25
    assert s.find("workPicture", cells[13]).property("opacity") == 1
    line = s.find("workGridStart", cells[25])
    assert abs(line.y() / line.parentItem().parentItem().height() - 0.4) < 0.02      # begins part-way down: the line stands there
    assert s.find("workGridNumber", cells[6]).property("font").bold()
    assert not s.find("workGridNumber", cells[5]).property("font").bold()
    # a page turned a quarter is shown as it will be exported
    paper = s.find("workPicture", cells[5])
    assert paper.width() < paper.height()


# ---- the mouse
def test_picking_with_the_mouse(s):
    c = s.cells()
    s.click(c[4])
    s.click(c[7], mods=SHIFT)
    s.click(c[11], mods=CTRL)
    s.click(c[13], mods=SHIFT | CTRL)
    assert s.did() == [("pick", 4, False, False), ("pick", 7, True, False), ("pick", 11, False, True), ("pick", 13, True, True)]
    assert s.app.picked == {4, 5, 6, 7, 11, 12, 13}
    assert {n for n, x in s.cells().items() if x.property("picked")} == s.app.picked


def test_double_click_opens_the_chapter_but_two_quick_ctrl_clicks_only_pick(s):
    QTest.qWait(500)
    QTest.mouseDClick(s.win, LEFT, NONE, s.at(s.cells()[14]))
    QTest.qWait(500)
    assert ("openChapter",) in s.did() and s.app.page == 14
    QTest.mouseDClick(s.win, LEFT, CTRL, s.at(s.cells()[15]))
    QTest.qWait(500)
    assert ("openChapter",) not in s.did()


def test_right_click_picks_first_only_when_the_page_is_not_picked(s):
    s.app.picked, s.app.page = {3, 4, 5}, 5
    s.vm.fill()
    s.click(s.cells()[4], RIGHT)
    assert s.did() == [] and s.told() == [["menu", "page:4", "workGridPage_4"]]
    s.click(s.cells()[9], RIGHT)
    assert s.did() == [("pick", 9, False, False)] and s.told() == [["menu", "page:9", "workGridPage_9"]]


def test_right_click_on_an_empty_place(s):
    s.app.count = 3
    s.vm.fill()
    QTest.qWait(30)
    QTest.mouseClick(s.win, RIGHT, NONE, QPoint(600, 500))
    QTest.qWait(20)
    assert s.told() == [["menu", "grid", "workGrid"]]


def test_the_buttons(s):
    s.app.marked = 3
    s.vm.fill()
    QTest.qWait(20)
    for name in ("workPagesMarked", "workPagesStart", "workPagesPart", "workPagesTurn", "workPagesOut", "workPagesMore", "workPanelClose"):
        s.click(s.find(name))
    assert s.did() == [("pickMarked",), ("start",), ("part",), ("turn", 90), ("leaveOrKeep",)]
    assert [t[:2] for t in s.told()] == [["menu", "page:1"], ["back"]]


def test_the_part_button_is_for_textbooks_and_for_one_page(s):
    s.app.mode = "Papers"
    s.app.started.short = "A paper starts here"
    s.app.started.changed.emit()
    s.vm.fill()
    QTest.qWait(20)
    assert not s.find("workPagesPart").isVisible()
    assert s.find("workPagesStart").property("text") == "A paper starts here"
    s.key(K.Key_P)
    assert s.did() == []
    s.app.mode, s.app.picked = "Chapters", {1, 2}
    s.vm.fill()
    QTest.qWait(20)
    assert not s.find("workPagesPart").property("enabled")
    s.key(K.Key_P)                                                    # the key asks: app.workPages says why not
    assert s.did() == [("part",)]


# ---- the keys
def test_the_keys_that_move(s):
    cols, seen = s.grid.property("cols"), s.grid.property("rowsSeen")
    assert (cols, seen) == (9, 3)
    for key, page in ((K.Key_Right, 2), (K.Key_Down, 11), (K.Key_Left, 10), (K.Key_Up, 1), (K.Key_PageDown, 28), (K.Key_PageUp, 1),
                      (K.Key_End, PAGES), (K.Key_Home, 1)):
        s.key(key)
        assert s.app.page == page and s.app.picked == {page}
        c = s.cells()[page]
        assert box(c)[1] >= 43 and box(c)[3] <= s.win.height()        # whole in view
    s.key(K.Key_Right, CTRL)                                          # as in today's All pages
    s.key(K.Key_Down, SHIFT)
    assert s.app.picked == set(range(2, 12))
    s.key(K.Key_End, SHIFT)
    assert s.app.picked == set(range(2, PAGES + 1))
    assert s.told() == []


@pytest.mark.parametrize("key, mods, did", [
    (K.Key_C, NONE, ("start",)), (K.Key_N, CTRL, ("start",)), (K.Key_L, NONE, ("leaveOrKeep",)), (K.Key_P, NONE, ("part",)),
    (K.Key_R, NONE, ("turn", 90)), (K.Key_R, CTRL, ("turn", 90)), (K.Key_R, SHIFT, ("turn", 270)),
    (K.Key_R, CTRL | SHIFT, ("turn", 270)), (K.Key_U, NONE, ("turn", 180)), (K.Key_U, CTRL, ("turn", 180)),
    (K.Key_Left, ALT, ("move", -1)), (K.Key_Right, ALT, ("move", 1)), (K.Key_Return, NONE, ("openChapter",)),
    (K.Key_Enter, NONE, ("openChapter",)), (K.Key_A, CTRL, ("pickAll",)), (K.Key_Space, NONE, ("pick", 1, False, True))])
def test_the_keys_that_do_something_do_it_once(s, key, mods, did):
    s.key(key, mods)
    assert s.did() == [did]
    for _ in range(5):
        s.held(key, mods)
    assert s.did() == [], "a key held down did it again"


@pytest.mark.parametrize("key, mods, told", [
    (K.Key_G, NONE, ["back"]), (K.Key_2, CTRL, ["back"]), (K.Key_Tab, NONE, ["ask", "table"]),
    (K.Key_W, NONE, ["ask", "allParts"]), (K.Key_B, NONE, ["ask", "badPages"]), (K.Key_Question, SHIFT, ["ask", "keys"]),
    (K.Key_Menu, NONE, ["menu", "page:1", "workGridPage_1"]), (K.Key_F10, SHIFT, ["menu", "page:1", "workGridPage_1"])])
def test_the_keys_that_lead_away(s, key, mods, told):
    s.key(key, mods)
    assert s.told() == [told] and s.did() == []
    s.held(key, mods)
    assert s.told() == []


def test_escape_gives_a_long_pick_back_first_and_then_closes(s):
    s.key(K.Key_A, CTRL)
    s.key(K.Key_Escape)
    assert s.app.picked == {1} and s.told() == []
    s.key(K.Key_Escape)
    assert s.told() == [["back"]]


def test_the_keys_of_the_whole_screen_are_left_to_it(s):
    for key, mods in ((K.Key_Z, CTRL), (K.Key_Y, CTRL), (K.Key_E, CTRL), (K.Key_F8, NONE), (K.Key_F1, NONE), (K.Key_Up, ALT), (K.Key_O, CTRL | SHIFT)):
        s.key(key, mods)
        assert s.told() == [["not mine", int(key)]] and s.did() == []
    for key in (K.Key_J, K.Key_X, K.Key_5):                           # letters of other screens do nothing here
        s.key(key)
        assert s.told() == [] and s.did() == []


def test_the_menu_key_brings_the_page_into_view(s):
    s.vm.reveal.emit(500)
    QTest.qWait(30)
    assert 1 not in s.cells()
    s.key(K.Key_Menu)
    assert s.told() == [["menu", "page:1", "workGridPage_1"]] and 1 in s.cells()


# ---- a page by its number: built, off until it is switched on
def test_a_page_by_its_number(s):
    s.key(K.Key_8)
    assert s.panel.property("jump") == "" and s.did() == []
    s.panel.setProperty("jumpOn", True)
    for d in (K.Key_0, K.Key_4, K.Key_2, K.Key_7):
        s.key(d)
    assert "427" in s.find("workPagesSay").property("text")
    s.key(K.Key_Return)
    assert s.did() == [("jump", 427)] and 427 in s.cells() and s.panel.property("jump") == ""
    s.key(K.Key_9)
    s.key(K.Key_Escape)                                               # clears the digits, closes nothing
    assert s.panel.property("jump") == "" and s.did() == [] and s.told() == []
    for d in (K.Key_9, K.Key_9, K.Key_9):
        s.key(d)
    s.key(K.Key_Return)
    assert s.did() == [("jump", 999)] and s.app.page == 427           # no such page: app.workPages says so
    s.key(K.Key_3)
    s.key(K.Key_L)                                                    # another key: the digits go, the key does its own
    assert s.panel.property("jump") == "" and s.did() == [("leaveOrKeep",)]


def test_an_empty_book_says_so(s):
    s.app.count, s.app.page, s.app.picked = 0, 0, set()
    s.vm.fill()
    QTest.qWait(20)
    assert any(c.property("text") == "The pages show here once the book is read." for c in s.every())
    s.key(K.Key_Menu)
    assert s.told() == [["menu", "grid", "workGrid"]]
    assert not s.find("workPagesTurn").property("enabled")


# ---- the real app.workPages on a real book: every key and button does today's own edit
class WithPages(Backend):
    """Until stage 4 is joined the app has no workPages of its own."""
    if not hasattr(Backend, "workPages"):
        workPages = Property(QObject, lambda s: s.workPagesVm, constant=True)


def test_with_the_real_book_and_the_real_app(make_backend, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(wiring, "Backend", WithPages)
    b = make_backend()
    e = wiring._sure_book(b, tmp_path / "book.pdf")
    vm = b.workPagesVm = getattr(b, "workPagesVm", None) or RealPagesWork(b)
    b.provider = PageProvider(b)
    pages = b.pageCount
    for s in opened(b, vm, b.provider):
        s.find("keys").forceActiveFocus()
        vm.show("pages")
        s.drawn()
        assert s.grid.property("count") == pages == len(s.cells())
        s.click(s.cells()[3])
        s.click(s.cells()[5], mods=SHIFT)
        assert list(b.pickedPages) == [3, 4, 5] and s.find("workPagesSay").property("text") == "3 pages picked"
        s.key(K.Key_R)
        assert b.pageTurns == {"3": 90, "4": 90, "5": 90}
        s.drawn()
        paper = s.find("workPicture", s.cells()[4])
        assert paper.width() > paper.height()                         # shown as it will be exported
        s.key(K.Key_L)
        assert all(s.cells()[n].property("leftOut") for n in (3, 4, 5))
        assert s.find("workPagesOut").property("text") == "Keep them"
        b.undoEdit()
        b.undoEdit()
        QTest.qWait(30)
        assert b.pageTurns == {} and not s.cells()[4].property("leftOut")
        s.key(K.Key_Escape)
        assert list(b.pickedPages) == [5]
        starts, n = [x.start_page for x in e.plan.sections], 6
        assert n not in starts
        s.click(s.cells()[n])
        s.key(K.Key_C)
        assert [x.start_page for x in e.plan.sections] == sorted([*starts, n])
        assert s.cells()[n].property("tagKind") == "chapter"
        assert s.find("workPagesStart").property("text") == "Not a chapter start"
        s.key(K.Key_C)
        assert [x.start_page for x in e.plan.sections] == starts
        s.click(s.cells()[7], RIGHT)
        assert list(b.pickedPages) == [7] and s.told() == [["menu", "page:7", "workGridPage_7"]]
        assert vm.menu(7, "pages")
