"""Bad pages and fixes in the new screen (WorkBad.qml) and its two boxes (WorkOrder, WorkStraighten).

A real Backend with a made-up book of 30 coloured pages, and the real app.workPages: what a press does is
looked for in the book itself, not in a note of what was called. The working screen behind (app.work) only
notes what it is asked. Until the lead's two edits are in (WorkThumb.asBook, book=1 in PageProvider), the
stand-ins here have them, so the "own page" switch is tried as it will work.
"""
from __future__ import annotations

import copy
import os
import re
import shutil
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import (Property, QEvent, QObject, QPoint, QPointF, Qt, QtMsgType, QUrl, Slot,  # noqa: E402
                            qInstallMessageHandler)
from PySide6.QtGui import QColor, QKeyEvent  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent, QQmlEngine  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.library import Library  # noqa: E402
from splitplus.models import BookMode, BookPlan, Certainty, FixKind, PageFix, Section, SectionKind  # noqa: E402
from splitplus.quality.book import QualityReport, RescanItem  # noqa: E402
from splitplus.quality.page import PageMetrics  # noqa: E402
from splitplus.ui.app import QML_DIR, create_app  # noqa: E402
from splitplus.ui.books import BookEntry, BookState  # noqa: E402
from splitplus.ui.models import Backend, PageProvider  # noqa: E402
from splitplus.ui.pagesteps import TURNED_BY_YOU  # noqa: E402
from splitplus.ui.workpages import PagesWork  # noqa: E402

PAGES = 30
SMALL, LARGE = (848, 596), (1014, 645)          # what is left of 1100x640 and 1266x689 beside the list, under the bar
K, NONE, SHIFT, CTRL, ALT = (Qt.Key, Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier,
                             Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.AltModifier)
LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
LONG = ("Accounting for the Reconstitution of a Partnership Firm on the Admission, Retirement and Death of a Partner, "
        "with Notes, whose lower half is so blurred that no line of it can be read, on this page and on the page after it, "
        "and whose right edge is cut off by the scanner's lid")
RESCAN = [
    RescanItem(4, "2", "This page is damaged and could not be read. It is saved as a picture of the page."),
    RescanItem(8, "6", "Page is blurry: the lower half cannot be read"),
    RescanItem(10, "9, 8", "PDF pages 10-11 are in the wrong order (their printed numbers run 9, 8).", "order", (10, 11), (11, 10)),
    RescanItem(15, "13", "Page repeated: it is the same as page 14", "copy", (14, 15)),
    RescanItem(18, "17-18", "Printed pages 17-18 are missing", "missing", (18, 19), after=18),
    RescanItem(24, "24", LONG),
]
FIXES = [PageFix(6, FixKind.ROTATE, 90, "Page was scanned sideways."), PageFix(12, FixKind.DROP_BLANK, 0, "Blank page, no text or pictures."),
         PageFix(20, FixKind.CLEAN, 0, "Dark scan edge removed."), PageFix(22, FixKind.ROTATE, 180, TURNED_BY_YOU)]


def same(a, b, by=2):
    return all(abs(x - y) <= by for x, y in zip(a.getRgb()[:3], b.getRgb()[:3], strict=True))


def colour(page):
    return QColor.fromHsv(page * 37 % 360, 110, 240)


@pytest.fixture(scope="module")
def pdf(tmp_path_factory):
    path = tmp_path_factory.mktemp("bad") / "ABC Accountancy 12.pdf"
    doc = pymupdf.open()
    for n in range(1, PAGES + 1):
        p = doc.new_page(width=842 if n in (5, 6) else 595, height=595 if n in (5, 6) else 842)
        c = colour(n)
        p.draw_rect(p.rect, color=None, fill=(c.redF(), c.greenF(), c.blueF()))
        p.insert_text((200, 300), str(n), fontsize=80)
    doc.save(path)
    doc.close()
    scan = pymupdf.open()                        # his new scan of a page: black
    p = scan.new_page(width=595, height=842)
    p.draw_rect(p.rect, color=None, fill=(0, 0, 0))
    scan.save(path.parent / "new scan.pdf")
    scan.close()
    return path


@pytest.fixture(scope="module")
def qml(tmp_path_factory):
    """The screens' own folder; with WorkThumb.asBook put in while the lead's edit is still to come."""
    if "asBook" in (QML_DIR / "WorkThumb.qml").read_text(encoding="utf-8"):
        return QML_DIR
    d = tmp_path_factory.mktemp("qml") / "qml"
    shutil.copytree(QML_DIR, d)
    text = (d / "WorkThumb.qml").read_text(encoding="utf-8")
    for old, new in (("    property bool leftOut: false\n", "    property bool leftOut: false\n    property bool asBook: false\n"),
                     ('        const key = String(n), q = [], turned', '        if (asBook) return "image://pages/" + app.bookKey + "/" + n + "?book=1"\n'
                      '        const key = String(n), q = [], turned')):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    (d / "WorkThumb.qml").write_text(text, encoding="utf-8")
    return d


class Provider(PageProvider):
    """Notes every picture asked for; book=1 = the book's own page (the lead's edit 3.1.1)."""

    def __init__(self, backend):
        super().__init__(backend)
        self.asked, self._own = [], threading.local()

    def requestImage(self, id, size, requested):  # noqa: A002
        self.asked.append(id)
        self._own.on = "book=1" in id
        return super().requestImage(id, size, requested)

    def _rescan_of(self, uid, page):
        return None if getattr(self._own, "on", False) else super()._rescan_of(uid, page)


class Work(QObject):
    """The working screen behind the panel."""

    def __init__(self, did, parent):
        super().__init__(parent)
        self.did, self.at, self.shown = did, None, False

    @Slot()
    def nextQuestion(self): self.did.append(("nextQuestion",))

    def openPage(self, page): self.did.append(("openPage", page))

    def placeNew(self, what, page, y): self.did.append(("placeNew", what, page))

    def shutdown(self): pass


class Notes(QObject):
    """What the panel tells WorkView."""

    def __init__(self):
        super().__init__()
        self.did = []

    @Slot(str, float, float)
    def menu(self, key, x, y): self.did.append(("menu", key))

    @Slot(str)
    def ask(self, what): self.did.append(("ask", what))

    @Slot()
    def back(self): self.did.append(("back",))

    @Slot(int, result=bool)
    def left(self, key):
        self.did.append(("unused", key))
        return False


class Book(Backend):
    pagesVm = None
    workPages = Property(QObject, lambda s: s.pagesVm, constant=True)


HARNESS = b"""
import QtQuick
import QtQuick.Window
Window {
    id: win
    width: 1014; height: 645
    visible: true
    color: Press.bg
    Binding { target: Theme; property: "dark"; value: app.darkLook }
    Item {
        anchors.fill: parent
        focus: true
        Keys.onPressed: (ev) => {
            ev.accepted = true
            if ([Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt].includes(ev.key)) return
            const m = ev.modifiers
            if (!bad.handle(ev, !!(m & Qt.ControlModifier), !!(m & Qt.ShiftModifier), !!(m & Qt.AltModifier))) notes.left(ev.key)
        }
        WorkBad {
            id: bad
            anchors.fill: parent
            screen: behind
            onMenuAsked: (key, item, x, y) => notes.menu(key, x, y)
            onAsk: (what) => notes.ask(what)
            onBack: notes.back()
        }
    }
    WorkOrder { id: order }
    WorkStraighten { id: straight }
    Connections { target: app.workPages; function onAskOrder(row) { order.openFor(row) } }
    Connections { target: app; function onStraightenAsked(page, start, why) { straight.openFor(page, start, why) } }
}
"""


def make_plan(pdf, fixes=FIXES):
    s = [Section(1, 2, SectionKind.FRONT_MATTER, "Front pages", ""),
         Section(3, 16, SectionKind.CHAPTER, "Accounting for Partnership Firms", "1"),
         Section(17, PAGES, SectionKind.CHAPTER, "Goodwill: Nature and Valuation", "2")]
    for x in s:
        x.certainty = Certainty.SURE
    return BookPlan(str(pdf), "made-up", PAGES, sections=s, fixes=copy.deepcopy(fixes))


def make_entry(pdf, rescan=RESCAN, fixes=FIXES, done=True):
    e = BookEntry("ABC Accountancy 12", make_plan(pdf, fixes), state=BookState.READY)
    e.quality_done = done
    labels = [""] * 2 + [str(n) for n in range(1, PAGES - 1)]
    e.report = QualityReport(str(pdf), PAGES, page_labels=labels, rescan=list(rescan),
                             pages=[PageMetrics(n) for n in range(1, PAGES + 1)])
    return e


@pytest.fixture(scope="module")
def engine(qml):
    """One for the file: a second one in the same process now and then never got its first picture on a busy PC."""
    create_app()
    e = QQmlApplicationEngine()
    p = Provider(None)
    e.addImageProvider("pages", p)
    c = QQmlComponent(e)
    c.setData(HARNESS, QUrl.fromLocalFile(str(qml / "Try.qml")))
    yield e, p, c
    e.deleteLater()
    QTest.qWait(20)


class Screen:
    def __init__(self, engine, tmp, entries):
        self.app = create_app()
        self.warnings, self.said = [], []
        self.old = qInstallMessageHandler(self._heard)
        self.b = Book(entries, settings_path=tmp / "settings.json", check_updates=False, library=Library.open(tmp / "library.json"),
                      folder_opener=lambda p: None)
        self.b.message.connect(self.said.append)
        self.notes = Notes()
        self.b.workVm.shutdown()
        self.b.workVm = self.work = Work(self.notes.did, self.b)
        self.b.pagesVm = self.vm = PagesWork(self.b)
        self.vm.show("bad")
        engine, self.provider, c = engine
        self.provider._backend = self.b
        self.provider.asked.clear()
        ctx = engine.rootContext()
        for name, what in (("app", self.b), ("notes", self.notes), ("behind", self.work)):
            ctx.setContextProperty(name, what)
        self.w = c.create()
        assert self.w is not None, c.errorString()
        QQmlEngine.setObjectOwnership(self.w, QQmlEngine.ObjectOwnership.CppOwnership)
        self.w.requestActivate()
        self.panel, self.list = self.find("workBadPanel"), self.find("workBadList")
        self.quiet()

    def _heard(self, kind, where, text):
        if kind in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg) and "propagateSizeHints" not in text:
            self.warnings.append(text)

    def close(self):
        self.w.close()
        self.w.deleteLater()
        QTest.qWait(20)
        self.b.shutdown()
        QTest.qWait(20)
        qInstallMessageHandler(self.old)

    # ---- looking
    @property
    def did(self): return self.notes.did

    @property
    def e(self): return self.b._entry()

    @property
    def steps(self): return len(self.b._undo.get(self.e.uid, []))

    def items(self, top=None):
        out, todo = [], [top or self.w.contentItem()]
        while todo:
            i = todo.pop()
            out.append(i)
            todo += i.childItems()
        return out

    def find(self, name):
        for top in (self.w.contentItem(),):
            for i in self.items(top):
                if i.objectName() == name:
                    return i
        for box in ("workOrderBox", "workStraightenBox"):       # what stands in an open box
            pop = self.w.findChild(QObject, box)
            if pop is not None and pop.property("visible"):
                for i in self.items(pop.property("contentItem")):
                    if i.objectName() == name:
                        return i
        return None

    def pop(self, name): return self.w.findChild(QObject, name)

    def wait(self, cond, ms=40000):                    # Qt draws at the lowest priority: slow on a busy PC
        end = time.time() + ms / 1000
        while time.time() < end:
            if cond():
                return True
            QTest.qWait(15)
        return bool(cond())

    def quiet(self):
        QTest.qWait(40)
        pic = next((i for i in self.items(self.find("workBadPage")) if i.objectName() == "workPicture"), None)
        assert self.wait(lambda: not self.find("workBadPage").property("busy")), pic.property("source")
        QTest.qWait(20)

    def shot(self): return self.w.grabWindow()

    def colour_of_page(self):
        """The colour in the middle of the large page."""
        img = self.shot()
        p = self.find("workBadPage").property("paper")
        at = p.mapToScene(QPointF(p.width() * .5, p.height() * .85))
        r = img.devicePixelRatio()
        return img.pixelColor(round(at.x() * r), round(at.y() * r))

    @property
    def front(self): return self.vm.property("front")

    def text(self, name): return self.find(name).property("text")

    def in_view(self, key):
        row = self.find("workBadRow_" + key)
        if row is None:
            return False
        y = row.mapToItem(self.list, QPointF(0, 0)).y()
        return y >= -1 and y + row.height() <= self.list.height() + 1

    # ---- doing
    def key(self, k, mod=NONE, wait=30):
        QTest.keyClick(self.w, k, mod)
        QTest.qWait(wait)

    def hold(self, k, times):
        for n in range(times):
            self.app.sendEvent(self.w, QKeyEvent(QEvent.Type.KeyPress, k, NONE, "", n > 0))
            QTest.qWait(8)
        self.app.sendEvent(self.w, QKeyEvent(QEvent.Type.KeyRelease, k, NONE))
        QTest.qWait(30)

    def press(self, name, button=LEFT, at=(.5, .5)):
        i = self.find(name)
        assert i is not None and i.isVisible(), name
        p = i.mapToScene(QPointF(i.width() * at[0], i.height() * at[1]))
        QTest.mouseClick(self.w, button, NONE, QPoint(round(p.x()), round(p.y())))
        QTest.qWait(40)

    def apart(self):
        """Time for a second press that is meant as one."""
        QTest.qWait(420)


@pytest.fixture
def screen(pdf, engine, tmp_path):
    made = []

    def make(size=LARGE, dark=False, entries=None, **kw):
        s = Screen(engine, tmp_path, entries or [make_entry(pdf, **kw)])
        made.append(s)
        s.b.setDarkLook(dark)
        s.w.resize(*size)
        QTest.qWait(60)
        s.quiet()
        return s
    yield make
    for s in made:
        warned = list(s.warnings)
        s.b.setDarkLook(False)
        s.close()
        assert not warned, warned


def picture(s, name):
    if os.environ.get("SHOTS"):
        s.shot().save(os.path.join(os.environ["SHOTS"], name + ".png"))


# ---- how it looks ------------------------------------------------------------------------------------
def assert_nothing_cut(s, width, height, top=None):
    """Every visible text whole or ending in "...", inside the window; no two buttons over each other."""
    for i in s.items(top):
        if not i.isVisible() or i.property("text") in (None, "") or i.width() <= 0:
            continue
        a, b = i.mapToScene(QPointF(0, 0)), i.mapToScene(QPointF(i.width(), i.height()))
        if i.property("paintedWidth") is not None:
            assert i.property("truncated") or i.property("paintedWidth") <= i.width() + 1, i.property("text")
            assert i.property("font").pixelSize() >= 13, i.property("text")
        assert a.x() >= -1 and b.x() <= width + 1, i.property("text")
    buttons = [i for i in s.items(top) if i.isVisible() and i.metaObject().className().startswith("WorkButton")]
    spots = [(i.property("text"), i.mapRectToScene(i.boundingRect())) for i in buttons]
    for n, (t1, r1) in enumerate(spots):
        for t2, r2 in spots[n + 1:]:
            assert not r1.adjusted(1, 1, -1, -1).intersects(r2), (t1, t2)


@pytest.mark.parametrize("size, dark", [(LARGE, False), (SMALL, True), (SMALL, False), (LARGE, True)])
def test_everything_fits(screen, size, dark):
    s = screen(size, dark)
    picture(s, f"bad-{size[0]}-{'dark' if dark else 'light'}")
    assert_nothing_cut(s, *size)
    page = s.find("workBadPage")
    paper = page.property("paper")
    assert paper.height() >= (520 if size == LARGE else 440)
    top, foot = s.find("workBadCaption"), s.find("workBadLeft")
    p0, p1 = paper.mapToScene(QPointF(0, 0)), paper.mapToScene(QPointF(paper.width(), paper.height()))
    assert top.mapToScene(QPointF(0, top.height())).y() <= p0.y() and p1.y() <= foot.mapToScene(QPointF(0, 0)).y()
    assert foot.mapToScene(QPointF(0, foot.height())).y() <= size[1]
    note, switch = s.find("workBadNote"), s.find("workAsScanned")
    assert note.mapToScene(QPointF(note.width(), 0)).x() <= switch.mapToScene(QPointF(0, 0)).x()
    s.vm.rowAt("again:4")                                    # the longest caption
    s.quiet()
    assert re.sub("<.*?>", "", s.text("workBadCaption")) == "Something is missing after page 18"
    assert_nothing_cut(s, *size)
    picture(s, f"bad-missing-{size[0]}-{'dark' if dark else 'light'}")


def test_the_rows_say_what_is_wrong_and_what_can_be_done(screen):
    s = screen()
    words = {k: (s.text("workBadDo_" + k), s.find("workBadBack_" + k).isVisible()) for k in [f"again:{n}" for n in range(5)]}
    assert words == {"again:0": ("Use a rescan", False), "again:1": ("Use a rescan", False), "again:2": ("Put in order", False),
                     "again:3": ("Leave the copy out", False), "again:4": ("Put the pages in", False)}
    assert s.text("workBadBack_fix:6:rotate:0") == "Take back" and not s.find("workBadDo_fix:6:rotate:0").isVisible()
    long = s.find("workBadRow_again:5")
    lines = [i for i in s.items(long) if i.property("lineCount")]
    assert max(i.property("lineCount") for i in lines) == 3 and any(i.property("truncated") for i in lines)
    assert min(s.find(f"workBadRow_again:{n}").height() for n in range(6)) >= 40


# ---- walking -------------------------------------------------------------------------------------------
def test_the_arrows_walk_the_rows_and_the_page_follows(screen):
    s = screen()
    assert s.front["key"] == "again:0" and same(s.colour_of_page(), colour(4))
    s.key(K.Key_Down)
    s.quiet()
    assert (s.front["key"], s.front["page"]) == ("again:1", 8) and same(s.colour_of_page(), colour(8))
    s.press("workBadRow_again:3", at=(.3, .5))
    assert s.front["page"] == 15 and s.steps == 0
    s.key(K.Key_End)
    assert s.front["key"] == "fix:22:rotate:0" and s.in_view("fix:22:rotate:0")
    s.key(K.Key_Down)                                       # after the last row: what was checked
    assert s.panel.property("atChecked") is True and s.front["page"] == 22
    s.key(K.Key_Return)
    assert s.panel.property("checkedOpen") is True
    s.key(K.Key_Return)
    assert s.panel.property("checkedOpen") is False and s.steps == 0
    s.key(K.Key_Up)
    assert s.panel.property("atChecked") is False and s.front["key"] == "fix:22:rotate:0"
    s.key(K.Key_Home)
    assert s.front["key"] == "again:0" and s.list.property("contentY") == s.list.property("originY")


def test_ctrl_tab_goes_through_the_lists_to_the_next_question(screen):
    s = screen()
    seen = []
    for _ in range(3):
        s.key(K.Key_Tab, CTRL)
        seen.append(s.front["key"])
    assert seen == ["fix:6:rotate:0", "fix:22:rotate:0", "fix:22:rotate:0"] and s.did == [("nextQuestion",)]
    s.key(K.Key_Backtab, CTRL | SHIFT)
    assert s.front["key"] == "fix:6:rotate:0"


def test_holding_an_arrow_does_not_draw_every_page_passed(screen):
    s = screen(rescan=[RescanItem(n, "", f"Page {n} is faint") for n in range(1, 31)])
    s.provider.asked.clear()
    s.hold(K.Key_Down, 26)
    assert s.front["page"] == 27
    s.quiet()
    QTest.qWait(200)
    s.quiet()
    assert same(s.colour_of_page(), colour(27))
    drawn = {i.split("/")[1].split("?")[0] for i in s.provider.asked}
    assert "27" in drawn and len(drawn) <= 6, drawn


# ---- what the buttons and keys do, in the book itself ---------------------------------------------------
def test_take_back_and_fix_it_again_are_one_step_each(screen):
    s = screen()
    fix = s.e.plan.fixes[0]
    s.press("workBadBack_fix:6:rotate:0")
    assert fix.applied is False and s.steps == 1 and s.front["key"] == "fix:6:rotate:0"
    assert s.text("workBadDo_fix:6:rotate:0") == "Fix it again" and not s.find("workBadBack_fix:6:rotate:0").isVisible()
    s.apart()
    s.key(K.Key_Return)
    assert fix.applied is True and s.steps == 2
    s.apart()
    s.key(K.Key_Delete)
    assert fix.applied is False and s.steps == 3
    s.apart()
    s.key(K.Key_Delete)                                     # nothing left to take back: it is not put back in force
    assert fix.applied is False and s.steps == 3


def test_a_double_press_does_not_undo_itself(screen):
    """The button turns into its opposite under the pointer."""
    s = screen()
    i = s.find("workBadBack_fix:20:clean:0")
    s.list.setProperty("contentY", 200)
    QTest.qWait(30)
    i = s.find("workBadBack_fix:20:clean:0")
    p = i.mapToScene(QPointF(i.width() / 2, i.height() / 2)).toPoint()
    QTest.mouseClick(s.w, LEFT, NONE, p)
    QTest.qWait(60)
    QTest.mouseClick(s.w, LEFT, NONE, p)
    QTest.qWait(60)
    assert s.e.plan.fixes[2].applied is False and s.steps == 1
    s.apart()
    s.hold(K.Key_Return, 12)                                # a key held down is one answer
    assert s.e.plan.fixes[2].applied is True and s.steps == 2


def test_every_kind_of_row_does_its_job(screen, pdf):
    s = screen()
    files = []
    s.vm.pickFile.connect(lambda what, arg: files.append((what, arg)))
    s.press("workBadDo_again:3")                            # the copy: its second page out, one step
    assert s.steps == 1 and any(f.page == 15 and f.kind == FixKind.DROP_BLANK and f.applied for f in s.e.plan.fixes)
    assert s.text("workBadBack_again:3") == "Take back"
    scan = QUrl.fromLocalFile(str(pdf.parent / "new scan.pdf"))
    for row in (1, 4):
        s.press(f"workBadDo_again:{row}")
        assert files.pop() == ("row", row)
        s.vm.filePicked("row", row, scan)
        QTest.qWait(40)
        assert s.text(f"workBadBack_again:{row}") == "Take back"
    ed = s.e.plan.page_edits
    assert list(ed.replaced) == [8] and list(ed.inserted) == [18] and s.steps == 3
    s.apart()
    s.press("workBadBack_again:4")
    assert not s.e.plan.page_edits.inserted and s.steps == 4


def test_the_page_keys_act_on_the_page_in_front_only(screen):
    s = screen()
    s.vm.rowAt("again:1")
    s.key(K.Key_R)
    assert s.b.property("pageTurns").get("8") == 90
    s.key(K.Key_R, SHIFT)
    assert "8" not in s.b.property("pageTurns")
    s.key(K.Key_U)
    assert s.b.property("pageTurns").get("8") == 180
    s.key(K.Key_R, CTRL)
    assert s.b.property("pageTurns").get("8") == 270 and s.steps == 4
    s.key(K.Key_L)
    assert s.front["leftOut"] is True and s.text("workBadOut") == "Keep it" and s.text("workBadNote") == "left out"
    s.press("workBadOut")
    assert s.front["leftOut"] is False and s.steps == 6
    s.hold(K.Key_L, 9)
    assert s.front["leftOut"] is True and s.steps == 7
    assert s.front["key"] == "again:1" and s.front["page"] == 8        # the row stays in front through it all
    s.press("workBadOpen")
    s.key(K.Key_P)
    assert s.did == [("openPage", 8), ("placeNew", "part", 8)]


def test_the_ways_out_and_the_other_places(screen):
    s = screen()
    s.vm.show("bad")
    for k, mod, want in [(K.Key_Escape, NONE, ("back",)), (K.Key_B, NONE, ("back",)), (K.Key_G, NONE, ("ask", "allPages")),
                         (K.Key_W, NONE, ("ask", "allParts")), (K.Key_Tab, NONE, ("ask", "table"))]:
        s.did.clear()
        s.key(k, mod)
        assert s.did == [want], k
    s.did.clear()
    s.press("workPanelClose")
    s.press("workSaveList")
    assert s.did == [("back",), ("ask", "saveList")]
    s.did.clear()
    for k, mod in [(K.Key_F8, NONE), (K.Key_Z, CTRL), (K.Key_Down, ALT), (K.Key_E, CTRL)]:
        s.key(k, mod)
    assert [d[0] for d in s.did] == ["unused"] * 4 and s.steps == 0    # the whole-book keys go on to WorkView


def test_right_click_is_about_the_row_clicked(screen):
    s = screen()
    s.press("workBadRow_again:2", RIGHT, at=(.3, .5))
    s.press("workBadPage", RIGHT)
    s.key(K.Key_Menu)
    s.key(K.Key_F10, SHIFT)
    assert s.did == [("menu", "row:again:2"), ("menu", "page:4"), ("menu", "row:again:0"), ("menu", "row:again:0")]
    assert s.front["key"] == "again:0" and s.steps == 0


# ---- before and after --------------------------------------------------------------------------------------
def test_as_scanned_shows_the_page_before(screen, pdf):
    s = screen()
    s.vm.rowAt("fix:6:rotate:0")
    s.quiet()
    paper = s.find("workBadPage").property("paper")
    assert paper.height() > paper.width()                   # turned upright by Split+
    s.key(K.Key_S)
    s.quiet()
    paper = s.find("workBadPage").property("paper")
    assert paper.width() > paper.height() and s.text("workBadNote") == "as scanned"
    s.key(K.Key_Down)                                       # the next page: as it goes out again
    assert s.panel.property("asScanned") is False
    s.vm.rowAt("again:1")
    s.key(K.Key_S)
    assert s.panel.property("asScanned") is False and "Nothing was changed on page 8" in s.said[-1]
    s.press("workBadDo_again:1")
    s.vm.filePicked("row", 1, QUrl.fromLocalFile(str(pdf.parent / "new scan.pdf")))
    QTest.qWait(40)
    s.quiet()
    assert same(s.colour_of_page(), QColor(0, 0, 0))            # his scan, at once
    s.press("workAsScanned")
    s.quiet()
    assert same(s.colour_of_page(), colour(8)) and s.text("workBadNote") == "in your book file"
    s.key(K.Key_R)                                          # an edit is always seen
    assert s.panel.property("asScanned") is False


# ---- how the page checks stand -------------------------------------------------------------------------------
def test_the_line_about_the_page_checks(screen):
    s = screen(rescan=[], fixes=[])
    assert s.text("workBadStatus") == "No pages need scanning again." and not s.find("workSaveList").isVisible()
    assert s.panel.property("checkedOpen") is True          # nothing else to see: what was checked is open
    assert s.find("workCheckedText").isVisible()
    picture(s, "bad-none")
    s.press("workChecked")
    assert s.panel.property("checkedOpen") is False
    s.press("workBadLeft")                                  # with no row the page in front can still be turned
    assert s.steps == 1
    s.e.quality_done, s.e.quality_running, s.e.quality_progress = False, True, 0.4
    s.b.stateChanged.emit()
    s.b.progressChanged.emit()
    QTest.qWait(30)
    assert s.text("workBadStatus") == "Checking pages 40 %. Bad pages come here when the checks are done."
    bar = s.find("workBadBar")
    assert abs(bar.width() / bar.parentItem().width() - .4) < .01
    picture(s, "bad-checking")
    s.e.quality_running = False
    s.b.stateChanged.emit()
    QTest.qWait(30)
    assert s.text("workBadStatus").startswith("The page checks did not finish. F5")


def test_300_rows(screen):
    fixes = [PageFix(n % PAGES + 1, k, 0, "Dark scan edge removed.") for n in range(270) for k in [FixKind.CLEAN]]
    s = screen(fixes=fixes, rescan=RESCAN * 5)
    assert s.list.property("count") == 302
    assert len([i for i in s.items(s.list) if i.objectName().startswith("workBadRow_") and i.isVisible()]) < 25
    t = time.perf_counter()
    s.key(K.Key_End)
    assert time.perf_counter() - t < 1.5
    last = s.front["key"]
    assert s.in_view(last)
    s.key(K.Key_PageUp)
    assert s.in_view(s.front["key"]) and s.front["key"] != last


def test_the_list_stays_where_he_reads_when_rows_come(screen):
    s = screen(rescan=[RescanItem(n, "", f"Page {n} is faint") for n in range(1, 31)])
    s.vm.rowAt("again:12")
    QTest.qWait(30)
    s.list.setProperty("contentY", s.list.property("contentY") + 90)
    QTest.qWait(30)
    y = s.find("workBadRow_again:16").mapToItem(s.list, QPointF(0, 0)).y()
    s.b._turn_pages([3], 90)                                # a row more (list 3), made elsewhere
    QTest.qWait(60)
    assert abs(s.find("workBadRow_again:16").mapToItem(s.list, QPointF(0, 0)).y() - y) <= 2
    s.apart()
    s.press("workBadLeft")                                  # his own press: the row in front stays in sight or goes nowhere
    assert s.front["key"] == "again:12"


# ---- "Put in order" --------------------------------------------------------------------------------------------
def order_box(s):
    s.press("workBadDo_again:2")
    box = s.pop("workOrderBox")
    assert s.wait(lambda: box.property("visible"))
    QTest.qWait(320)
    return box


def test_put_in_order_asks_and_shows_the_pages(screen):
    s = screen()
    box = order_box(s)
    assert [s.text(f"workOrderText_{n}") for n in (0, 1)] == ["11,\nprinted 9", "10,\nprinted 8"] and s.steps == 0
    assert not s.find("workOrderText_2").isVisible() and not s.find("workOrderMore").isVisible()
    s.wait(lambda: not s.find("workOrderPage_1").property("busy"))
    picture(s, "order")
    s.key(K.Key_Return)
    assert not box.property("visible") and s.steps == 1 and s.e.plan.page_edits.orders == [(11, 10)]
    assert s.text("workBadBack_again:2") == "Take back"
    s.press("workBadBack_again:2")
    s.apart()
    assert s.e.plan.page_edits.orders == [] or s.steps == 2


@pytest.mark.parametrize("way", ["esc", "cancel", "outside", "other book"])
def test_the_order_box_closed_any_other_way_changes_nothing(screen, pdf, way):
    s = screen(entries=[make_entry(pdf), make_entry(pdf)])
    box = order_box(s)
    if way == "esc":
        s.key(K.Key_Escape)
    elif way == "cancel":
        s.press("workAskSecond")
    elif way == "outside":
        QTest.mouseClick(s.w, LEFT, NONE, QPoint(6, 6))
    else:
        s.b.selectBook(1)
    QTest.qWait(60)
    assert not box.property("visible") and all(not e.plan.page_edits.orders for e in s.b._entries) and s.steps == 0
    s.did.clear()
    s.key(K.Key_G)                                          # the keys are back on the panel
    assert s.did == [("ask", "allPages")]


def test_twelve_pages_in_order_say_how_many_more(screen):
    order = tuple(range(14, 2, -1))
    s = screen(SMALL, rescan=[RescanItem(3, "", "Pages 3-14 are upside down in order", "order", tuple(range(3, 15)), order)])
    s.press("workBadDo_again:0")
    box = s.pop("workOrderBox")
    assert s.wait(lambda: box.property("visible"))
    QTest.qWait(200)
    assert s.text("workOrderMore") == "and 4 more" and s.find("workOrderMore").isVisible() and s.find("workOrderText_7").isVisible()
    s.wait(lambda: not s.find("workOrderPage_7").property("busy"))
    picture(s, "order-12")
    assert_nothing_cut(s, *SMALL, top=box.property("contentItem"))
    foot = s.find("workAskMain")
    assert foot.mapToScene(QPointF(0, foot.height())).y() <= SMALL[1]


# ---- "Straighten by hand" ---------------------------------------------------------------------------------------
def straighten(s, page=8):
    s.vm.rowAt("again:1")
    s.b.straightenOpen(page)
    box = s.pop("workStraightenBox")
    assert s.wait(lambda: box.property("visible"))
    QTest.qWait(350)
    s.wait(lambda: s.find("workStraightenPicture").property("implicitHeight") > 300)
    return box


@pytest.mark.parametrize("size, dark", [((1266, 689), False), ((1100, 640), True)])
def test_straighten_fits_and_the_page_is_large(screen, size, dark):
    s = screen(size, dark)
    box = straighten(s)
    for _ in range(12):
        s.key(K.Key_Right, wait=5)
    QTest.qWait(400)
    picture(s, f"straighten-{size[0]}")
    assert_nothing_cut(s, *size, top=box.property("contentItem"))
    paper = s.find("workStraightenPaper")
    assert paper.height() >= size[1] - 80
    note, yes = s.find("workTiltNote").parentItem().parentItem(), s.find("workTiltYes")
    assert note.height() >= 40 and note.mapToScene(QPointF(0, note.height())).y() <= yes.mapToScene(QPointF(0, 0)).y()


def test_straighten_turns_the_page_the_way_he_pushes(screen):
    s = screen((1266, 689))
    box = straighten(s)
    s.hold(K.Key_Right, 20)                                 # 2 degrees to the right, as he sees it
    pic = s.find("workStraightenPicture")
    assert round(box.property("angle"), 1) == -2.0 and s.text("workTiltBox") == "2.0"
    assert s.wait(lambda: round(box.property("drawn"), 1) == -2.0)      # drawn again by the export's own straightening
    assert abs(pic.property("rotation")) < .01 and "tilt=-2.0" in pic.property("source").toString()
    s.key(K.Key_Right, wait=5)
    assert abs(pic.property("rotation") - .1) < .01         # at once under his hand, clockwise
    assert pic.isVisible()
    s.press("workTiltLeft")
    s.press("workTiltLeft")
    assert s.text("workTiltBox") == "1.9" and s.steps == 0
    s.key(K.Key_Return)
    assert not box.property("visible") and s.e.plan.page_edits.tilt == {8: -1.9} and s.steps == 1
    box = straighten(s)                                     # opened again: his own angle; "No tilt" takes it off
    assert round(box.property("angle"), 1) == -1.9
    s.press("workTiltNone")
    assert s.e.plan.page_edits.tilt == {} and s.steps == 2


def test_the_number_box_of_straighten(screen):
    s = screen((1266, 689))
    box = straighten(s)

    def typed(t):
        s.press("workTiltBox")
        s.key(K.Key_A, CTRL)
        for c in t:
            QTest.keyClick(s.w, c)
    typed("-3,5")
    s.key(K.Key_Home)
    s.key(K.Key_Left)                                       # moves in the number, not the page, at its start too
    assert box.property("angle") == 0
    s.key(K.Key_Return)                                     # Enter keeps the number; it does not straighten yet
    assert round(box.property("angle"), 1) == 3.5 and box.property("visible") and s.steps == 0
    typed("9")
    s.key(K.Key_Escape)                                     # the old number back, the box stays
    assert round(box.property("angle"), 1) == 3.5 and box.property("visible")
    typed("abc")
    s.key(K.Key_Return)
    assert round(box.property("angle"), 1) == 3.5 and "is not a number" in s.said[-1]
    typed("40")
    s.key(K.Key_Return)
    assert box.property("angle") == -15 and "at most 15" in s.said[-1]
    typed("4")
    s.press("workTiltYes")                                  # a number half typed counts
    assert s.e.plan.page_edits.tilt == {8: -4.0} and s.steps == 1


def test_the_slider(screen):
    s = screen((1266, 689))
    box = straighten(s)
    s.press("workTilt", at=(.75, .5))
    assert -8.2 < box.property("angle") < -6.8 and s.steps == 0


@pytest.mark.parametrize("way", ["esc", "cancel", "other book", "outside"])
def test_straighten_left_without_a_yes(screen, pdf, way):
    s = screen((1266, 689), entries=[make_entry(pdf), make_entry(pdf)])
    box = straighten(s)
    s.key(K.Key_Right)
    if way == "esc":
        s.key(K.Key_Escape)
    elif way == "cancel":
        s.press("workTiltCancel")
    elif way == "outside":                                  # a press beside it never throws his angle away
        QTest.mouseClick(s.w, LEFT, NONE, QPoint(5, 5))
        QTest.qWait(40)
        assert box.property("visible") and round(box.property("angle"), 1) == -.1
        return
    else:
        s.b.selectBook(1)
    QTest.qWait(60)
    assert not box.property("visible") and all(e.plan.page_edits.tilt == {} for e in s.b._entries) and s.steps == 0


def test_a_key_still_down_from_before_does_not_straighten(screen):
    """The Enter that opened the box from a menu may still be down, or come twice."""
    s = screen((1266, 689))
    s.vm.rowAt("again:1")
    s.b.straightenOpen(8)
    box = s.pop("workStraightenBox")
    assert s.wait(lambda: box.property("visible"))
    s.key(K.Key_Return)
    assert box.property("visible") and s.steps == 0
    QTest.qWait(350)
    s.hold(K.Key_Right, 3)
    s.app.sendEvent(s.w, QKeyEvent(QEvent.Type.KeyPress, K.Key_Return, NONE, "", True))
    assert box.property("visible") and s.steps == 0
    s.key(K.Key_Return)
    assert not box.property("visible") and s.steps == 1


def test_a_sample_paper_book_has_no_parts(screen, pdf):
    e = make_entry(pdf)
    e.plan.mode = BookMode.SAMPLE_PAPERS
    s = screen(entries=[e])
    s.key(K.Key_W)
    s.key(K.Key_P)
    assert s.did == [], s.b.property("modeLabel")
    s.key(K.Key_C)
    assert s.did == [] and s.steps == 1 and [x.start_page for x in s.e.plan.sections] == [1, 3, 4, 17]


# ---- "It's fine" (2.28) -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("size", [SMALL, LARGE])
def test_it_is_fine_beside_each_warning(screen, size):
    s = screen(size)
    steps = len(s.b._undo.get(s.e.uid, []))
    for n in range(6):
        good, do, words = (s.find(f"{x}_again:{n}") for x in ("workBadFine", "workBadDo", "workBadRow"))
        assert good.isVisible() and do.isVisible() and good.property("text") == "It's fine"
        a = do.mapToScene(QPointF(do.width(), 0)).x()
        assert a <= good.mapToScene(QPointF(0, 0)).x() and good.mapToScene(QPointF(good.width(), 0)).x() <= words.mapToScene(QPointF(words.width(), 0)).x()
    assert not s.find("workBadFine_fix:6:rotate:0").isVisible()
    picture(s, f"fine-before-{size[0]}")
    s.press("workBadFine_again:1")
    s.press("workBadFine_again:2")                           # at once, as a double press would be: it is one press
    assert s.vm.againCount == 5 and s.b.rescanCount == 5 and s.vm.at == "again:2"
    QTest.qWait(420)
    s.press("workBadFine_again:2")
    s.quiet()
    assert s.vm.againCount == 4 and s.vm.at == "again:3" and s.vm.front["page"] == 15 and s.in_view("again:3")
    assert len(s.b._undo.get(s.e.uid, [])) == steps
    s.vm.showList(4)
    s.quiet()
    assert s.vm.at == "again:1" and s.in_view("again:1") and s.text("workBadBack_again:1") == "Take back"
    assert not s.find("workBadDo_again:1").isVisible() and not s.find("workBadFine_again:1").isVisible()
    assert_nothing_cut(s, *size)
    picture(s, f"fine-after-{size[0]}")
    s.press("workBadBack_again:1")
    assert s.vm.againCount == 5 and s.find("workBadFine_again:1").isVisible()
