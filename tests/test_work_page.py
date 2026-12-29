"""The pages of the new working screen (WorkPage, WorkThumb, WorkLook), with a stand-in for app.work.

The pictures are real: a made-up book drawn by the app's own PageProvider. Each page has a colour of
its own and a blue band along its top, so a wrong page, a wrong turn or a wrong place shows in the
picture itself.
"""
from __future__ import annotations

import itertools
import os
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import (Property, QCoreApplication, QObject, QPoint, QPointF, Qt, QtMsgType, QUrl,  # noqa: E402
                            Signal, Slot, qInstallMessageHandler)
from PySide6.QtGui import QColor  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.ui.app import QML_DIR, create_app  # noqa: E402
from splitplus.ui.models import PageProvider  # noqa: E402

UPRIGHT, WIDE, NARROW = (595, 842), (842, 595), (400, 900)
# page: size as scanned. 5 = wide, 6 = scanned sideways (turned 90 by the app), 7 = long and narrow
SIZES = {5: WIDE, 6: WIDE, 7: NARROW}
PAGES = 14
BOOKS = itertools.count(1)
BAND = 0.1                                       # the blue band: this much of the page's height
MIDDLES = {(1266, 689): (738, 645), (1100, 640): (572, 596), (1500, 900): (972, 856)}


def colour(page):
    """A light colour no other page has."""
    return QColor.fromHsv(page * 25 % 360, 110, 240)


@pytest.fixture(scope="module")
def book(tmp_path_factory):
    path = tmp_path_factory.mktemp("work") / "book.pdf"
    doc = pymupdf.open()
    for n in range(1, PAGES + 1):
        w, h = SIZES.get(n, UPRIGHT)
        p = doc.new_page(width=w, height=h)
        c = colour(n)
        p.draw_rect(p.rect, color=None, fill=(c.redF(), c.greenF(), c.blueF()))
        # the band stands where the top is once the page is turned as it should be
        band = pymupdf.Rect(0, 0, w * BAND, h) if n == 6 else pymupdf.Rect(0, 0, w, h * BAND)
        p.draw_rect(band, color=None, fill=(0, 0, 1))
        p.insert_text((w / 2 - 40, h / 2), str(n), fontsize=60)
    doc.save(path)
    doc.close()
    return str(path)


def front(**kw):
    page = kw.get("page", 9)
    first = max(1, min(page - 3, PAGES - 7))
    return {"kind": "sec", "key": "s:4", "page": page, "y": 0.0, "turn": -1, "draft": False, "line": True,
            "lineMoves": True, "lineText": "Chapter 4 begins", "pageText": f"Page {page}", "pageNote": "begins at the top",
            "hint": "Not there? Press the right place, or drag the line.", "leftOut": False, "marks": [],
            "before": {"page": page - 1, "text": f"Page {page - 1}", "note": "end of chapter 3"} if page > 1
            else {"page": 0, "text": "The book begins here", "note": ""},
            "near": [{"page": n, "label": "Ch 4" if n == page else "", "cur": n == page} for n in range(first, first + 8)],
            } | kw


def three(*pages, **kw):
    names = ["Accounting for Partnership Firms", "Goodwill: Nature and Valuation", "Change in Profit Sharing Ratio"]
    return {"cards": [{"key": f"s:{i + 1}", "num": str(i + 1), "title": names[i], "page": p, "y": 0.0,
                       "canNumber": True, "leftOut": False} for i, p in enumerate(pages)],
            "focus": 0, "said": "5 of 16 starts looked at. Something wrong? Press the page to open it.",
            "yes": "All three look right, next", "canBack": False} | kw


class Work(QObject):
    told = Signal()

    def __init__(self):
        super().__init__()
        self._front, self._look, self.did = front(), three(2, 3, 4), []

    front = Property("QVariantMap", lambda s: s._front, notify=told)
    look = Property("QVariantMap", lambda s: s._look, notify=told)

    def show(self, front=None, look=None):
        self._front, self._look = front or self._front, look or self._look
        self.told.emit()

    @Slot(int)
    def goPage(self, p): self.did.append(("goPage", p))

    @Slot(int, float)
    def goPlace(self, p, y): self.did.append(("goPlace", p, round(y, 3)))

    @Slot(str)
    def open(self, key): self.did.append(("open", key))

    @Slot(int)
    def cardFocus(self, i):
        self.did.append(("cardFocus", i))
        self.show(look=self._look | {"focus": i})

    @Slot(int)
    def cardOpen(self, i): self.did.append(("cardOpen", i))

    @Slot(int, str)
    def cardRename(self, i, t): self.did.append(("cardRename", i, t))

    @Slot(int, str)
    def cardNumber(self, i, t): self.did.append(("cardNumber", i, t))

    @Slot(int, str)
    def cardPage(self, i, t): self.did.append(("cardPage", i, t))

    @Slot(int, int)
    def cardNudge(self, i, by): self.did.append(("cardNudge", i, by))

    @Slot(str, str, str)
    def keepOn(self, key, what, t): self.did.append(("keepOn", key, what, t))

    @Slot()
    def yes(self): self.did.append(("yes",))

    @Slot()
    def lookBack(self): self.did.append(("lookBack",))


class App(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.vm, self.book, self._dark = Work(), 0, False
        self._map = {"turns": {"6": 90}, "cleans": {}, "tilts": {}, "sources": {}}

    def entry_by_uid(self, _uid): return None

    work = Property(QObject, lambda s: s.vm, constant=True)
    bookKey = Property(int, lambda s: s.book, notify=changed)
    dark = Property(bool, lambda s: s._dark, notify=changed)
    pageTurns = Property("QVariantMap", lambda s: s._map["turns"], notify=changed)
    pageCleans = Property("QVariantMap", lambda s: s._map["cleans"], notify=changed)
    pageTilts = Property("QVariantMap", lambda s: s._map["tilts"], notify=changed)
    pageSources = Property("QVariantMap", lambda s: s._map["sources"], notify=changed)


class Pages(PageProvider):
    """The app's own page drawing; notes what was asked for, and can be held back."""

    def __init__(self, app, path):
        super().__init__(app)
        self.path = path
        self.asked, self.held, self.gate = [], (), threading.Event()
        self.gate.set()

    def requestImage(self, id, size, requestedSize):  # noqa: A002
        self.asked.append((id.partition("/")[2], requestedSize.height()))
        if id.split("/")[1].split("?")[0] in self.held:
            self.gate.wait(20)
        return super().requestImage(id, size, requestedSize)


class Screen:
    def __init__(self, engine, app, pages, win, item):
        self.engine, self.app, self.pages, self.win, self.item = engine, app, pages, win, item
        self.work = app.vm

    def get(self, name):
        got = self.item if self.item.objectName() == name else self.find(self.item, name)
        assert got is not None, name
        return got

    def find(self, item, name):
        for c in item.childItems():
            if c.objectName() == name:
                return c
            deep = self.find(c, name)
            if deep is not None:
                return deep
        return None

    def every(self, item=None):
        for c in (item or self.item).childItems():
            if c.isVisible():
                yield c
                yield from self.every(c)

    def show(self, **kw):
        self.work.show(**kw)
        self.settle()

    def settle(self, ms=40):
        """Every picture that is wanted is there."""
        QTest.qWait(ms)
        end = time.monotonic() + 20
        while time.monotonic() < end:
            waiting = [c for c in self.every() if c.metaObject().indexOfProperty("busy") >= 0 and c.property("busy")]
            if not waiting:
                QTest.qWait(30)
                return
            QTest.qWait(20)
        raise AssertionError("a page was never drawn")

    def at(self, item, fx, fy):
        p = item.mapToScene(QPointF(fx * item.width(), fy * item.height()))
        return QPoint(round(p.x()), round(p.y()))

    def paper(self, name="workLarge"):
        return self.get(name).property("paper")

    def picture_of(self, name):
        return self.find(self.get(name), "workPicture")

    def click(self, item, fx=0.5, fy=0.5, button=Qt.MouseButton.LeftButton):
        QTest.mouseClick(self.win, button, Qt.KeyboardModifier.NoModifier, self.at(item, fx, fy))
        QTest.qWait(20)

    def drag(self, start, end, during=None):
        none = Qt.KeyboardModifier.NoModifier
        QTest.mousePress(self.win, Qt.MouseButton.LeftButton, none, start)
        for i in range(1, 9):
            QTest.mouseMove(self.win, start + (end - start) * i / 8)
            QTest.qWait(5)
        if during:
            during()
        QTest.mouseRelease(self.win, Qt.MouseButton.LeftButton, none, end)
        QTest.qWait(20)

    def picture(self):
        return self.win.grabWindow()

    def colour_at(self, item, fx, fy):
        img = self.picture()
        r = img.width() / self.win.width()
        p = self.at(item, fx, fy)
        return img.pixelColor(round(p.x() * r), round(p.y() * r))


SOURCE = """import QtQuick
import QtQuick.Window
Window { id: w; objectName: "win"; visible: true; color: Press.bg; width: %d; height: %d
    property var told: []
    WorkBox { objectName: "aside"; about: "s:4"; saved: "Old name"; onSave: function(about, text) { w.told = [...w.told, [about, text]] } }
    %s { id: piece; anchors.fill: parent; %s }
}"""


@pytest.fixture(scope="module")
def qapp():
    return create_app(["test"])


@pytest.fixture(scope="module")
def windows(qapp, book):
    """One window for each piece, kept for the whole file: reading the QML again for each test is slow."""
    kept = {}

    def get(piece):
        if piece not in kept:
            app = App()
            pages = Pages(app, book)
            engine = QQmlApplicationEngine()
            engine.addImageProvider("pages", pages)
            engine.rootContext().setContextProperty("app", app)
            c = QQmlComponent(engine)
            asked = "onMenuAsked: function(...a) { w.told = [...w.told, a.map(v => typeof v === 'object' ? v.objectName : v)] }"
            c.setData((SOURCE % (738, 645, piece, asked)).encode(), QUrl.fromLocalFile(str(QML_DIR / "try.qml")))
            win = c.create()
            assert win is not None, c.errorString()
            kept[piece] = Screen(engine, app, pages, win, win.contentItem().childItems()[1]), c
        return kept[piece][0]

    yield get
    for s, _c in kept.values():
        s.win.close()
        QTest.qWait(50)
        s.win.deleteLater()
        s.engine.deleteLater()
    QTest.qWait(50)


@pytest.fixture
def screen(windows):
    problems, used = [], []

    def heard(kind, _context, text):
        if kind != QtMsgType.QtDebugMsg and kind != QtMsgType.QtInfoMsg:
            problems.append(text)

    qInstallMessageHandler(heard)

    def make(piece="WorkPage", size=(738, 645), **show):
        s = windows(piece)
        used.append(s)
        s.win.resize(*size)
        s.win.setProperty("told", [])
        # a book of its own each time: Qt keeps pictures by address, across windows too
        s.app.book = next(BOOKS)
        s.pages._paths[s.app.book] = s.pages.path
        s.app._map = {"turns": {"6": 90}, "cleans": {}, "tilts": {}, "sources": {}}
        s.item.setProperty("visible", True)
        s.app.changed.emit()
        s.show(**({"front": front(), "look": three(2, 3, 4)} | show))
        QTest.qWait(450)                          # a window that changed its size asks for its pictures anew
        s.settle()
        s.pages.asked.clear()
        s.work.did.clear()
        return s

    yield make
    for s in used:
        s.pages.gate.set()
        s.pages.held = ()
    QTest.qWait(30)
    qInstallMessageHandler(None)
    assert problems == []


def near(a, b, by=6):
    return all(abs(x - y) <= by for x, y in zip(a.getRgb()[:3], b.getRgb()[:3], strict=True))


BLUE = QColor(0, 0, 255)


# ---------------------------------------------------------------- the large page
@pytest.mark.parametrize("page", [9, 5, 6, 7])
def test_a_page_of_any_shape_is_shown_whole_and_the_right_way_up(screen, page):
    s = screen(front=front(page=page, line=False))
    paper, frame = s.paper(), s.get("workLarge")
    w, h = {5: WIDE, 6: (595, 842), 7: NARROW}.get(page, UPRIGHT)
    assert abs(paper.width() / paper.height() - w / h) < 0.01
    assert paper.width() <= frame.width() and paper.height() <= frame.height()
    assert paper.width() >= frame.width() - 1 or paper.height() >= frame.height() - 1      # as large as fits
    assert near(s.colour_at(paper, 0.5, 0.03), BLUE)                # the page's own top is at the top
    for spot in [(0.02, 0.98), (0.98, 0.98), (0.98, 0.13), (0.02, 0.13)]:                  # all four sides are there
        assert near(s.colour_at(paper, *spot), colour(page)), spot


@pytest.mark.parametrize("page", [9, 5, 6, 7])
def test_a_press_is_told_as_the_page_and_the_place_on_the_page_itself(screen, page):
    s = screen(front=front(page=page))
    s.click(s.paper(), 0.3, 0.62)
    (what, at, y), = s.work.did
    assert (what, at) == ("goPlace", page) and abs(y - 0.62) < 0.004


def test_a_press_near_the_top_means_the_top_and_places_that_may_not_move_do_nothing(screen):
    s = screen(front=front(y=0.5))
    s.click(s.paper(), 0.5, 0.05)
    assert s.work.did == [("goPlace", 9, 0.0)]
    s.work.did.clear()
    s.show(front=front(lineMoves=False, y=0.5))
    s.click(s.paper(), 0.5, 0.3)
    s.drag(s.at(s.paper(), 0.3, 0.5), s.at(s.paper(), 0.3, 0.8))
    assert s.work.did == []


@pytest.mark.parametrize("page", [9, 5, 6])
def test_the_line_and_the_grey_lie_exactly_at_the_place_on_the_page(screen, page):
    s = screen(front=front(page=page, y=BAND))                      # the edge of the band drawn on the page
    paper = s.paper()
    line = s.get("workLine")
    middle = line.mapToItem(paper, QPointF(0, line.height() / 2)).y()
    assert abs(middle - BAND * paper.height()) <= 1
    shade = s.get("workShade")
    assert abs(shade.height() - BAND * paper.height()) <= 1
    assert s.colour_at(paper, 0.2, BAND * 0.5) != BLUE              # greyed: it belongs to the chapter before
    assert near(s.colour_at(paper, 0.2, BAND + 0.05), colour(page))  # its own part is as it is
    s.show(front=front(page=page, y=0.0))
    assert not shade.isVisible()


def test_a_cleaned_and_a_tilted_page_are_drawn_as_exported_and_a_rescan_gets_its_own_address(screen):
    s = screen()
    s.app._map |= {"cleans": {"9": True, "8": True}, "tilts": {"9": 1.5}, "sources": {"9": "a b.pdf"}}
    s.pages.asked.clear()
    s.app.changed.emit()
    s.settle()
    assert ("9?clean=1&src=a b.pdf&tilt=1.5", 600) in s.pages.asked
    assert any(a == "8?clean=1" for a, _ in s.pages.asked)
    assert not any("clean" in a for a, h in s.pages.asked if h == 100)      # the small ones: quick, not cleaned


def test_a_turn_to_try_out_is_shown_beside_the_page_as_it_is(screen):
    f = front(page=9, turn=180, line=False, kind="page", before={"page": 9, "text": "Page 9", "note": "as it is now"})
    s = screen(front=f)
    assert near(s.colour_at(s.paper(), 0.5, 0.97), BLUE)
    assert near(s.colour_at(s.paper("workBefore"), 0.5, 0.03), BLUE)


# ---------------------------------------------------------------- dragging the line
def test_the_line_moves_after_three_pixels_and_says_the_place_only_when_let_go(screen):
    s = screen(front=front(y=0.5))
    paper, line = s.paper(), s.get("workLine")
    start = s.at(paper, 0.3, 0.5)
    s.click(line, 0.3)
    s.drag(start, start + QPoint(0, 2))
    assert s.work.did == []                                         # not moved: nothing
    seen = []
    end = s.at(paper, 0.4, 0.8)
    s.drag(start, end, during=lambda: seen.append((list(s.work.did), (line.y() + 10) / paper.height())))
    (before, at), = seen
    assert before == [] and abs(at - 0.8) < 0.006                   # it follows the pointer
    (what, page, y), = s.work.did
    assert (what, page) == ("goPlace", 9) and abs(y - 0.8) < 0.004
    assert abs((line.y() + 10) / paper.height() - 0.5) < 0.004      # refused: back where it was


def test_a_drag_stays_on_the_page(screen):
    s = screen(front=front(y=0.5))
    paper = s.paper()
    s.drag(s.at(paper, 0.3, 0.5), s.at(paper, 0.3, 1.04))
    s.drag(s.at(paper, 0.3, 0.5), s.at(paper, 0.3, 0.03))
    assert s.work.did == [("goPlace", 9, 0.94), ("goPlace", 9, 0.0)]


def test_a_refresh_while_the_button_is_down_takes_nothing_away_but_another_chapter_in_front_does(screen):
    s = screen(front=front(y=0.5, marks=[{"key": "p:7", "y": 0.7, "name": "MCQs"}]))
    paper = s.paper()
    again = front(y=0.5, near=front(page=8)["near"], marks=[{"key": "p:7", "y": 0.7, "name": "MCQs"}])

    def hold(at, then):
        QTest.mousePress(s.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at)
        s.work.show(front=then)
        QTest.qWait(40)
        QTest.mouseRelease(s.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at)
        QTest.qWait(20)
        did, s.work.did = s.work.did, []
        s.show(front=front(y=0.5, marks=again["marks"]))
        return did

    assert hold(s.at(paper, 0.5, 0.3), again)[0][:2] == ("goPlace", 9)
    assert hold(s.at(s.get("workMark_0"), 0.3, 0.5), again) == [("open", "p:7")]
    # the small pages moved on by one under the pointer: the one he pressed is meant
    pressed = s.get("workNear_1").property("one")
    pressed = (pressed.toVariant() if hasattr(pressed, "toVariant") else pressed)["page"]
    assert hold(s.at(s.get("workNear_1"), 0.5, 0.5), again) == [("goPage", pressed)]
    assert hold(s.at(paper, 0.5, 0.3), front(key="s:5", y=0.5)) == []
    assert hold(s.at(s.get("workNear_1"), 0.5, 0.5), front(key="s:5", y=0.5)) == []
    s.drag(s.at(paper, 0.3, 0.5), s.at(paper, 0.3, 0.8), during=lambda: s.work.show(front=front(key="s:5", y=0.5)))
    assert s.work.did == []


# ---------------------------------------------------------------- what stands around it
def test_the_page_before_the_pages_around_it_and_the_marks_open_what_they_show(screen):
    s = screen(front=front(y=0.2, marks=[{"key": "p:2", "y": 0.21, "name": "Theory"}, {"key": "p:7", "y": 0.7, "name": "MCQs"}]))
    s.click(s.get("workBefore"))
    s.click(s.get("workNear_0"))
    s.click(s.get("workNear_7"))
    s.click(s.get("workMark_1"), 0.3)
    assert s.work.did == [("goPage", 8), ("goPage", 6), ("goPage", 13), ("open", "p:7")]
    assert not s.get("workMark_0").isVisible()                      # it stands on the line itself
    for name, page in [("workBefore", 8), ("workLarge", 9)]:
        assert near(s.colour_at(s.paper(name), 0.2, 0.9), colour(page))
    for i in range(8):
        assert near(s.colour_at(s.picture_of(f"workNear_{i}"), 0.15, 0.85), colour(6 + i)), i


def test_a_press_on_a_page_keeps_the_name_typed_beside_it_and_ends_the_typing(screen):
    s = screen(front=front(y=0.5, marks=[{"key": "p:7", "y": 0.7, "name": "MCQs"}]))
    box = s.find(s.win.contentItem(), "aside")
    for i, (at, fy) in enumerate([(s.paper(), 0.3), (s.get("workLine"), 0.5), (s.get("workNear_2"), 0.5), (s.get("workMark_0"), 0.5)]):
        box.forceActiveFocus()
        box.setProperty("text", f"New name {i}")
        s.click(at, 0.3, fy)
        told = s.win.property("told")
        told = told.toVariant() if hasattr(told, "toVariant") else told
        assert not box.hasActiveFocus() and told[-1] == ["s:4", f"New name {i}"]
    assert [w for w, *_ in s.work.did] == ["goPlace", "goPage", "open"]


def test_right_click_asks_for_the_menu_of_the_page_at_that_height(screen):
    s = screen(front=front(y=0.5))
    right = Qt.MouseButton.RightButton
    s.click(s.paper(), 0.5, 0.75, right)
    s.click(s.get("workLine"), 0.3, 0.5, right)
    s.click(s.get("workNear_2"), button=right)
    told = s.win.property("told")
    told = told.toVariant() if hasattr(told, "toVariant") else told
    assert [(t[0], t[1]) for t in told] == [("page", 9), ("page", 9), ("page", 8)]
    assert all(abs(t[2] - y) < 0.005 for t, y in zip(told, (0.75, 0.5, 0.0), strict=True))
    assert s.work.did == []


def test_the_first_page_a_tiny_book_and_nothing_to_show(screen):
    s = screen(front=front(page=1))
    assert s.get("workBefore").property("page") == 0
    s.click(s.get("workBefore"))
    assert s.work.did == []
    s.show(front=front(page=2, near=[{"page": 1, "label": "", "cur": False}, {"page": 2, "label": "", "cur": True}]))
    assert [s.get(f"workNear_{i}").isVisible() for i in range(8)] == [True, True] + [False] * 6
    s.show(front=front(page=0, line=False, near=[], before={"page": 0, "text": "", "note": ""}))
    s.click(s.get("workLarge"))
    assert s.work.did == []


# ---------------------------------------------------------------- drawing: quick, sharp, never the wrong page
def test_while_the_next_page_is_drawn_the_old_one_is_gone_and_a_press_does_nothing(screen):
    s = screen(front=front(page=3))
    s.pages.held = ("12",)
    s.pages.gate.clear()
    s.work.show(front=front(page=12))
    assert not s.get("workLarge").property("shown")                        # at once, not a frame later
    QTest.qWait(60)
    assert near(s.colour_at(s.paper(), 0.2, 0.9), QColor("#fdfdfb"))        # blank paper, not page 3
    s.click(s.paper(), 0.5, 0.4)
    assert s.work.did == []                                                # he cannot see what he presses
    s.pages.gate.set()
    s.settle()
    assert near(s.colour_at(s.paper(), 0.2, 0.9), colour(12))


def test_a_page_that_stands_beside_it_is_shown_at_once_small_and_then_sharp(screen):
    s = screen(front=front(page=9))
    s.pages.held = ("10",)
    s.pages.gate.clear()
    s.work.show(front=front(page=10, near=front(page=9)["near"]))
    QTest.qWait(60)
    large = s.get("workLarge")
    assert large.property("shown") and not large.property("ready")
    assert near(s.colour_at(s.paper(), 0.2, 0.9), colour(10))
    s.pages.gate.set()
    s.settle()
    assert large.property("ready")


def test_a_refresh_draws_nothing_again_and_the_large_page_comes_first(screen):
    s = screen(front=front(page=3))
    s.pages.asked.clear()
    s.work.show(front=front(page=12))
    s.settle()
    pages = [a for a, _ in s.pages.asked]
    assert pages[:2] == ["12", "11"] and len(pages) == 8          # 7 and 8 stood there already
    s.pages.asked.clear()
    for y in (0.1, 0.4, 0.0):
        s.app.changed.emit()
        s.show(front=front(page=12, y=y))
    assert s.pages.asked == []


def test_while_he_moves_page_by_page_the_next_page_each_way_is_made_ready(screen):
    s = screen(front=front(page=9))
    assert s.pages.asked == []                                      # only looking: nothing is drawn ahead
    s.show(front=front(page=10, draft=True, near=front(page=9)["near"]))
    QTest.qWait(100)
    ask = s.get("workLarge").property("ask")
    assert {a for a, h in s.pages.asked if h == ask} >= {"10", "11"}                # 9 was there already
    s.pages.asked.clear()
    s.show(front=front(page=11, draft=True, near=front(page=9)["near"]))
    assert "11" not in [a for a, h in s.pages.asked if h == ask]


def test_sharp_on_a_150_percent_screen_and_not_drawn_again_while_the_window_is_resized(screen):
    s = screen()
    dpr = s.win.devicePixelRatio()
    for name in ("workLarge", "workBefore"):
        item = s.get(name)
        assert item.property("ask") >= item.height() * dpr and item.property("ask") % 100 == 0
    s.show(front=front(page=6))                 # turned a quarter: the height asked for becomes its width
    large = s.get("workLarge")
    assert large.property("ask") >= s.paper().width() * dpr
    s.show(front=front())
    s.pages.asked.clear()
    for h in (700, 780, 860, 900):
        s.win.resize(1100, h)
        QCoreApplication.processEvents()
    assert large.height() > 800 and s.pages.asked == [] and large.property("ready")
    QTest.qWait(600)
    s.settle()
    assert [h for a, h in s.pages.asked if a == "9" and h > 200] == [large.property("ask")]
    assert large.property("ask") >= large.height() * dpr


def test_a_hidden_screen_draws_nothing_and_comes_back_at_once(screen):
    s = screen(front=front(page=9))
    s.item.setProperty("visible", False)
    s.pages.asked.clear()
    s.work.show(front=front(page=3))
    QTest.qWait(80)
    s.work.show(front=front(page=9))
    s.item.setProperty("visible", True)
    s.settle()
    assert s.pages.asked == [] and s.get("workLarge").property("ready")


# ---------------------------------------------------------------- the three starts
def test_three_starts_show_their_own_page_and_the_cut_of_one_that_begins_part_way(screen):
    look = three(2, 5, 6)
    look["cards"][2]["y"] = 0.4
    s = screen("WorkLook", (1266, 645), look=look)
    for i, page in enumerate((2, 5, 6)):
        paper = s.picture_of(f"workCard_{i}")
        assert near(s.colour_at(paper, 0.2, 0.9), colour(page)), i
        assert near(s.colour_at(paper, 0.5, 0.03), BLUE) == (i != 2)
    line = s.get("workCardLine_2")
    paper = s.picture_of("workCard_2")
    assert abs(line.y() + 1 - 0.4 * paper.height()) <= 1 and line.isVisible()
    assert not s.get("workCardLine_0").isVisible()


def test_card_presses_arrows_and_the_foot(screen):
    s = screen("WorkLook", (1266, 645), look=three(2, 3, 4, canBack=True))
    s.click(s.get("workCardPaper_1"))
    s.click(s.get("workCardLater_2"))
    s.click(s.get("workCardPaper_0"), button=Qt.MouseButton.RightButton)
    assert s.work.did == [("cardOpen", 1), ("cardFocus", 2), ("cardNudge", 2, 1), ("cardFocus", 0)]
    s.work.did.clear()
    s.click(s.get("workBack"))
    s.click(s.get("workAll"))
    s.click(s.get("workAll"))                                       # a double press: the next three are not passed unseen
    assert s.work.did == [("lookBack",), ("yes",)]


def test_a_card_pressed_while_the_cards_change_opens_the_chapter_that_was_pressed(screen):
    s = screen("WorkLook", (1266, 645))
    one, two, last = three(2, 3, 4)["cards"]
    at = s.at(s.get("workCardPaper_1"), 0.5, 0.5)
    left = Qt.MouseButton.LeftButton
    QTest.mousePress(s.win, left, Qt.KeyboardModifier.NoModifier, at)
    s.work.show(look=three(2, 3, 4) | {"cards": [two, last]})       # the first one was joined away
    s.settle()
    QTest.mouseRelease(s.win, left, Qt.KeyboardModifier.NoModifier, s.at(s.get("workCardPaper_0"), 0.9, 0.5))
    QTest.qWait(20)
    assert s.work.did in ([], [("cardOpen", 0)])                    # never the third one, which now stands there
    s.work.did.clear()
    s.click(s.get("workCardPaper_1"))
    assert s.work.did == [("cardOpen", 1)]


def test_a_name_being_typed_is_kept_on_its_own_chapter_before_anything_else_happens(screen):
    s = screen("WorkLook", (1266, 645))
    box = s.get("workCardName_1")
    s.click(box)
    assert box.hasActiveFocus() and s.work.did == [("cardFocus", 1)]
    s.work.did.clear()
    box.setProperty("text", "Goodwill")
    s.click(s.get("workAll"))
    assert s.work.did == [("cardRename", 1, "Goodwill"), ("yes",)]
    s.work.did.clear()
    s.item.metaObject().invokeMethod(s.item, "edit", Qt.ConnectionType.DirectConnection, *_arg("page"))
    page = s.get("workCardPage_1")
    assert page.hasActiveFocus() and page.property("selectedText") == "3"
    page.setProperty("text", "7")
    QTest.keyClick(s.win, Qt.Key.Key_Return)
    assert s.work.did == [("cardPage", 1, "7")]
    s.work.did.clear()
    number = s.get("workCardNumber_0")
    s.click(number)
    s.work.did.clear()
    number.setProperty("text", "9")
    QTest.keyClick(s.win, Qt.Key.Key_Escape)
    s.click(s.get("workCardPaper_2"))
    assert s.work.did == [("cardOpen", 2)] and number.property("text") == "1"
    # the three changed under his typing: the name still goes to the chapter he typed it on
    s.click(box)
    box.setProperty("text", "Goodwill, again")
    s.work.did.clear()
    s.show(look=three(9, 10, 11) | {"cards": [c | {"key": c["key"] + "x"} for c in three(9, 10, 11)["cards"]]})
    assert s.work.did == [("keepOn", "s:2", "name", "Goodwill, again")]


def _arg(value):
    from PySide6.QtCore import Q_ARG
    return [Q_ARG("QVariant", value)]


# ---------------------------------------------------------------- it fits
def box_of(s, item):
    p = item.mapToScene(QPointF(0, 0))
    return p.x(), p.y(), p.x() + item.width(), p.y() + item.height()


def apart(a, b):
    return a[2] <= b[0] + 0.5 or b[2] <= a[0] + 0.5 or a[3] <= b[1] + 0.5 or b[3] <= a[1] + 0.5


def inside(s, item):
    x0, y0, x1, y1 = box_of(s, item)
    return x0 >= 0 and y0 >= 0 and x1 <= s.win.width() and y1 <= s.win.height()


@pytest.mark.parametrize("window", list(MIDDLES))
@pytest.mark.parametrize("page", [9, 5])
def test_the_middle_fits_with_nothing_overlapping(screen, window, page):
    s = screen(size=MIDDLES[window], front=front(page=page, lineText="“Very Short Answer Type Questions of the Whole Chapter” begins"))
    large = s.get("workLarge")
    pieces = [large, s.get("workBefore")] + [s.get(f"workNear_{i}") for i in range(8)]
    assert all(inside(s, p) for p in pieces)
    for i, a in enumerate(pieces):
        assert all(apart(box_of(s, a), box_of(s, b)) for b in pieces[i + 1:]), a.objectName()
    assert large.height() >= {689: 580, 640: 531, 900: 790}[window[1]]
    assert s.get("workNear_0").width() >= 44
    words = [t for t in s.every() if t.metaObject().className().startswith("QQuickText") or "Words" in t.metaObject().className()]
    assert len(words) > 12
    for t in words:
        assert t.property("font").pixelSize() >= 13 and inside(s, t), t.property("text")
    line = s.get("workLineText")
    note = next(t for t in words if t.property("text") == "begins at the top")
    assert apart(box_of(s, line), box_of(s, note))                  # a long name leaves the words above the page alone


@pytest.mark.parametrize("window", list(MIDDLES))
def test_three_cards_and_the_foot_fit(screen, window):
    s = screen("WorkLook", (window[0], window[1] - 44), look=three(2, 5, 4, canBack=True))
    cards = [s.get(f"workCard_{i}") for i in range(3)]
    foot = [s.get(n) for n in ("workLookTable", "workBack", "workSaid", "workAll")]
    for group in (cards, foot, [cards[1], *foot]):
        assert all(inside(s, p) for p in group)
        for i, a in enumerate(group):
            assert all(apart(box_of(s, a), box_of(s, b)) for b in group[i + 1:]), a.objectName()
    for i in range(3):
        row = [s.get(f"workCard{n}_{i}") for n in ("Number", "Name", "Page", "Earlier", "Later")]
        assert all(apart(box_of(s, a), box_of(s, b)) for a, b in zip(row, row[1:], strict=False))
        assert box_of(s, row[-1])[2] <= box_of(s, cards[i])[2] + 1
    assert cards[0].width() == cards[2].width() >= (400 if window[0] >= 1266 else 340)
    s.show(look=three(2))                                           # one alone: the same size, in the middle
    left, _, right, _ = box_of(s, cards[0])
    assert abs(left + right - window[0]) <= 2 and not cards[1].isVisible()
