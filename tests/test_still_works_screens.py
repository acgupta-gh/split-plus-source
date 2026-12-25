"""What the chapter list, All pages, By chapter and Review could do in 2.15.0 they can still
do: every key and menu entry is there and does its job, the rows and marks follow each edit,
each edit is one Undo step, By chapter writes the same files, and nothing lies outside the
window. New keys, menu entries and marks may be added; a missing one fails here.
The real window, off-screen, on made-up books; nothing on the user's screen."""
import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QMetaObject, QObject, QPoint, QPointF, Qt, QtMsgType, QUrl, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QImage, QKeySequence  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.library import Library  # noqa: E402
from splitplus.library.history import SplitRecord  # noqa: E402
from splitplus.models import Certainty, FixKind, PageFix, SectionKind, Suggestion  # noqa: E402
from splitplus.quality import QualityReport, RescanItem  # noqa: E402
from splitplus.quality.book import NeedsYou  # noqa: E402
from splitplus.ui.analysis import get_analyzer  # noqa: E402
from splitplus.ui.app import create_app, create_engine  # noqa: E402
from splitplus.ui.models import Backend  # noqa: E402
from tests.test_chapters import fake_book, make_pdf  # noqa: E402
from tests.test_ui_wiring import TITLES, _with_parts, make_book, ready, wait_until  # noqa: E402

K, M, B = Qt.Key, Qt.KeyboardModifier, Qt.MouseButton
NONE, CTRL, SHIFT, ALT = M.NoModifier, M.ControlModifier, M.ShiftModifier, M.AltModifier
PER = 12                             # pages a chapter: 36 in all, more than All pages shows at once
CHAPTERS, NEEDS, RESCAN, BY_CHAPTER, ALL_PAGES = 0, 1, 3, 5, 6       # the window's places
ABC, PQR = "12A_WB_TB_ABC_2025-26_3", "12A_WB_QB_PQR_2"


# ---------------------------------------------------------------- the window and one fresh book a test

def walk(item):
    for c in item.childItems():
        yield c
        yield from walk(c)


def _is_a(o, name):
    mo = o.metaObject()
    while mo is not None:
        if mo.className() == name:
            return True
        mo = mo.superClass()
    return False


def _inspector(path, progress, cancel):
    return QualityReport(path, 3 * PER, page_labels=[str(n) for n in range(1, 3 * PER + 1)],
                         rescan=[RescanItem(20, "20", "Text cut off at the left edge")])


def _paper(height):
    img = QImage(round(height * 420 / 595), height, QImage.Format.Format_RGB888)
    img.fill(0xFFFFFFFF)
    return img


class Window:
    def __init__(self, tmp):
        self.tmp = tmp
        books = tmp / "books"
        lib = Library.open(tmp / "library.json")
        for i, (name, last) in enumerate(((ABC, "Change in Profit Sharing Ratio"), (PQR, "Admission of a Partner"))):
            f = fake_book(books, name, [(1, "Accounting for Partnership Firms"), (2, "Goodwill"), (3, last)],
                          fp="1:" + name, source=f"{name}.pdf")
            lib.records.append(SplitRecord("1:" + name, str(books / f"{name}.pdf"), str(f), f"2026-12-0{i + 1}T10:00:00", 3))
        self.b = Backend(settings_path=tmp / "settings.json", check_updates=False, library=lib,
                         folder_opener=lambda f: None, chapter_maps_path=tmp / "maps.json",
                         analyzer=self._found, inspector=_inspector, part_finder=_with_parts)
        self._plan = None
        self.engine, _ = create_engine(create_app(["test"]), backend=self.b)
        # pages drawn as plain paper of the right shape: the pictures are not under test, and drawing them is most of the time
        self.b.provider._render = lambda uid, page, size: _paper(size.height() if size.height() > 0 else 400)
        self.win = self.engine.rootObjects()[0]
        self.said: list[str] = []
        self.b.message.connect(self.said.append)
        self.e = None
        self.book = make_book(tmp / "a.pdf", TITLES, PER)

    def fresh(self):
        """The same book again as it is first found: no edit, no Undo step, chapter 2 with three parts."""
        while self.b._entries:
            self.b.removeBook(0)
        self.win.resize(1266, 689)
        self.go(CHAPTERS)
        (self.e,) = self.b.add_paths([self.book])
        assert wait_until(lambda: ready(self.b, self.e) and self.e.quality_done and not self.e.parts_running
                          and self.e.plan.sections[1].subsections)
        self.b.selectSection(1)
        self.b.setPagePanelOpen(True)
        self.said.clear()
        QTest.qWait(80)

    def _found(self, *args):
        """The chapters of the book, found once."""
        if self._plan is None:
            self._plan = get_analyzer()[0](*args)
        return copy.deepcopy(self._plan)

    # ---- finding and using what is on the screen
    def get(self, name):
        o = self.win.findChild(QObject, name)
        assert o is not None, f"{name} is gone"
        return o

    def drawn(self, name, under=None):
        for c in walk(under or self.win.contentItem()):
            if c.objectName() == name and c.isVisible():
                return c
        raise AssertionError(f"{name} is not on the screen")

    def button(self, text, under=None):
        for c in walk(under or self.win.contentItem()):
            if c.property("text") == text and c.isVisible() and c.metaObject().indexOfSignal("clicked()") >= 0:
                return c
        raise AssertionError(f"no button says “{text}”")

    def go(self, view):
        self.win.setProperty("view", view)
        QTest.qWait(60)

    def key(self, key, mod=NONE):
        QTest.keyClick(self.win, key, mod)
        QTest.qWait(30)

    def click(self, item, button=B.LeftButton, mod=NONE, at=None):
        x, y = at or (item.width() / 2, item.height() / 2)
        p = item.mapToScene(QPointF(x, y))
        QTest.mouseClick(self.win, button, mod, QPoint(int(p.x()), int(p.y())))
        QTest.qWait(30)

    def right(self, item, menu, at=None):
        """Right-click `item`: that menu opens."""
        self.click(item, B.RightButton, at=at)
        m = self.get(menu)
        assert wait_until(lambda: m.property("opened"), 5), f"{menu} did not open"
        return m

    def entry(self, menu, which):
        """A line of a menu, by its name or by its words."""
        for o in menu.findChildren(QObject):
            if o.metaObject().indexOfProperty("keys") >= 0 and which in (o.objectName(), o.property("text")):
                return o
        raise AssertionError(f"“{which}” is gone from {menu.objectName()}")

    def choose(self, menu, which):
        it = self.entry(menu, which)
        assert it.property("visible") and it.property("enabled"), f"“{which}” cannot be chosen"
        QMetaObject.invokeMethod(it, "click")
        assert wait_until(lambda: not menu.property("visible"), 5)
        QTest.qWait(20)

    def press(self, item):
        assert item.property("enabled"), item.property("text")
        QMetaObject.invokeMethod(item, "click")
        QTest.qWait(40)

    def shut(self, name, how="close"):
        """Close a dialog and wait until it is gone (it blocks clicks until then)."""
        d = self.get(name)
        QMetaObject.invokeMethod(d, how)
        assert wait_until(lambda: not d.property("visible"), 5), name
        self.win.requestActivate()                          # off-screen the file picker is a window of its own
        assert wait_until(self.win.isActive, 5)
        QTest.qWait(30)

    def row(self, i):
        return self.drawn(f"sectionRow_{i}", self.get("planList").property("contentItem"))

    def tile(self, page, scroll=True):
        """A page of All pages, brought into view first (scroll=False: where it is now)."""
        grid = self.get("pageGrid")
        top = (page - 1) // grid.property("cols") * grid.property("cellHeight")
        at, most = grid.property("contentY"), max(0, grid.property("contentHeight") - grid.height())
        if scroll and not at <= top <= at + grid.height() - grid.property("cellHeight"):
            grid.setProperty("contentY", min(top, most))
            QTest.qWait(50)
        return self.drawn(f"pageTile_{page}", grid.property("contentItem"))

    # ---- the plan
    def state(self):
        """Everything of the book an edit can change."""
        p = self.e.plan
        return ([(s.start_page, round(s.start_y, 3), s.end_page, round(s.end_y, 3), s.kind, s.title, s.number, s.included,
                  bool(s.whole), s.certainty, [(x.start_page, round(x.start_y, 3), x.title, x.by_hand, x.cut, x.certainty,
                                                x.left_out) for x in s.subsections]) for s in p.sections],
                [(g.page, g.title) for g in p.suggestions],
                sorted((f.page, f.kind.value, f.rotate_degrees) for f in p.fixes if f.applied),
                sorted(d.page for d in self.e.page_doubts), repr(p.page_edits))

    def one_step(self, before, what=""):
        """The last thing done changed the book, one Ctrl+Z puts it all back and Ctrl+Y does it again."""
        after = self.state()
        assert after != before, f"{what}: nothing changed"
        self.b.undoEdit()
        assert self.state() == before, f"{what}: one Undo does not put it back"
        assert self.b.undoText == "", f"{what}: more than one Undo step"
        self.b.redoEdit()
        assert self.state() == after, f"{what}: Redo"
        self.b.undoEdit()

    def spans(self):
        return [(s.start_page, s.end_page) for s in self.e.plan.sections]

    def turns(self):
        return dict(self.b.pageTurns)

    def left_out(self):
        return {f.page for f in self.e.plan.fixes if f.kind == FixKind.DROP_BLANK and f.applied}


@pytest.fixture(scope="module")
def window(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("still")
    env = pytest.MonkeyPatch()
    env.setenv("LOCALAPPDATA", str(tmp / "appdata"))       # never the real one
    problems: list[str] = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)
    qInstallMessageHandler(handler)
    w = Window(tmp)
    w.problems = problems
    w.win.resize(1266, 689)
    for view in (CHAPTERS, NEEDS, 2, RESCAN, 4, BY_CHAPTER, ALL_PAGES):      # each place is made when first shown
        w.go(view)
    for o in w.win.findChildren(QObject):            # menus open and close at once: no fading
        if _is_a(o, "QQuickMenu"):
            o.setProperty("enter", None)
            o.setProperty("exit", None)
    yield w
    w.b.shutdown()
    qInstallMessageHandler(None)
    w.engine.deleteLater()
    env.undo()


@pytest.fixture
def s(window):
    window.fresh()
    window.problems.clear()
    yield window
    for o in window.win.findChildren(QObject):              # after a failure: no open menu or dialog for the next test
        if (_is_a(o, "QQuickPopup") or o.objectName() == "gridRescanPicker") and o.property("visible"):
            QMetaObject.invokeMethod(o, "close")
    if window.b.partsVm.isOpen:
        window.b.partsVm.close()
    if window.b.chapterTable.property("isOpen"):
        window.b.chapterTable.close()
    QTest.qWait(30)
    assert [m for m in window.problems if "qml" in m.lower()] == []


# ---------------------------------------------------------------- (1) every key and every menu entry of 2.15.0

KEYS = """Ctrl+O Ctrl+Shift+O Ctrl+E F5 Shift+F5 Ctrl+W F8 F9 Ctrl+1 Ctrl+2 Ctrl+3 Ctrl+4 Ctrl+5 Ctrl+6 Ctrl+7
Ctrl+Tab Ctrl+Shift+Tab Alt+Left Alt+Right Ctrl+Left Ctrl+Right Ctrl+Shift+Left Ctrl+Shift+Right Ctrl+Return Ctrl+Enter
Ctrl+J Up Down Right Left F2 Ctrl+Z Ctrl+Y Ctrl+Shift+Z Ctrl+Shift+J Ctrl+Shift+P Ctrl+P Ctrl+T Ctrl+Up Ctrl+Down
Alt+Up Alt+Down Ctrl+R Ctrl+Shift+R Ctrl+U Ctrl+F1 Ctrl+B F6 Ctrl+Shift+L F1 Menu Shift+F10""".split()

# menu -> its entries (the name in the QML, or the words where it has none) and the key each one shows
MENUS = {
    "chapterMenu": {
        "chapterMenuPartsEditor": "F9", "chapterMenuRename": "F2", "chapterMenuLooksRight": "Ctrl+Enter",
        "chapterMenuStartEarlier": "Ctrl+Left", "chapterMenuStartLater": "Ctrl+Right",
        "chapterMenuEndEarlier": "Ctrl+Shift+Left", "chapterMenuEndLater": "Ctrl+Shift+Right", "chapterMenuSplit": "",
        "chapterMenuJoinNext": "Ctrl+J", "chapterMenuJoinBefore": "", "chapterMenuTable": "Ctrl+T",
        "chapterMenuParts": "", "chapterMenuWhole": "", "chapterMenuLeaveOut": "", "chapterMenuUndo": "Ctrl+Z",
        "menuRedo": "Ctrl+Y"},
    "partMenu": {
        "partMenuShow": "", "partMenuLooksRight": "", "partMenuJoinBefore": "", "partMenuDrop": "",
        "partMenuLeaveOut": "", "partMenuEdit": "Ctrl+P", "partMenuShowPage": "", "partMenuUndo": "Ctrl+Z",
        "menuRedo": "Ctrl+Y"},
    "pageGridMenu": {
        "gridMenuTurnRight": "Ctrl+R", "Turn left": "Ctrl+Shift+R", "Turn upside down": "Ctrl+U", "gridMenuLeaveOut": "",
        "gridMenuKeep": "", "gridMenuEarlier": "Alt+Left", "gridMenuLater": "Alt+Right", "gridMenuReplace": "",
        "gridMenuInsert": "", "gridMenuTakeOff": "", "gridMenuStraighten": "", "Pick all pages": "Ctrl+A",
        "Pick the marked pages": "", "gridMenuChapter": "", "Undo": "Ctrl+Z", "menuRedo": "Ctrl+Y"},
    "chaptersRowMenu": {
        "chaptersMenuRename": "", "chaptersMenuTick": "", "chaptersMenuOnePdf": "", "chaptersMenuMember": "",
        "chaptersMenuMove": ""},
    "reviewMoreMenu": {
        "needTurnRight": "Ctrl+R", "needTurnLeft": "Ctrl+Shift+R", "needTurn180": "Ctrl+U", "reviewMoreEarlier": "Left",
        "reviewMoreLater": "Right", "reviewNextQuestion": "F8", "partsKeepGuess": "Enter", "partsRemoveLine": "Del",
        "partsKeepAll": "", "partsNoParts": "", "reviewMenuPartsPlan": "", "partNamesEdit": "", "Undo": "Ctrl+Z",
        "menuRedo": "Ctrl+Y"},
    "partsPageMenu": {
        "partsMenuPlace": "Click", "reviewMenuStart": "", "reviewMenuNewChapter": "", "partsMenuTurnRight": "Ctrl+R",
        "partsMenuTurnLeft": "Ctrl+Shift+R", "partsMenuTurn180": "Ctrl+U", "reviewMenuLeaveOut": "",
        "reviewMenuKeepPage": "", "partsMenuAllPages": "", "Undo": "Ctrl+Z", "menuRedo": "Ctrl+Y"},
    "partsLineMenu": {
        "partsMenuKeep": "Enter", "partsMenuName": "F2", "partsMenuRemove": "Del", "Undo": "Ctrl+Z",
        "menuRedo": "Ctrl+Y"},
    "reviewChapterMenu": {
        "reviewMenuRename": "F2", "reviewMenuEarlier": "Left", "Starts a page later": "Right", "reviewMenuJoin": "",
        "reviewMenuInclude": "", "Undo": "Ctrl+Z", "menuRedo": "Ctrl+Y"},
}


def _keys_of(o):
    many = o.property("sequences")
    many = many.toVariant() if hasattr(many, "toVariant") else many
    return [QKeySequence(str(q)).toString() for q in (list(many or []) or [o.property("sequence")])]


def test_no_key_is_missing_and_no_two_use_the_same_one(s):
    """Two keys the same that are both on at once would BOTH stop working (Qt calls it ambiguous)."""
    shortcuts = [o for o in s.win.findChildren(QObject) if _is_a(o, "QQuickShortcut")]
    have = {k for o in shortcuts for k in _keys_of(o)}
    assert {QKeySequence(k).toString() for k in KEYS} - have == set()
    for view in range(7):
        s.go(view)
        on = [k for o in shortcuts if o.property("enabled") for k in _keys_of(o)]
        assert len(on) > 30 and sorted(k for k in on if on.count(k) > 1) == [], view


def test_no_menu_entry_is_missing_and_each_shows_its_key(s):
    for name, entries in MENUS.items():
        menu = s.get(name)
        for which, keys in entries.items():
            assert s.entry(menu, which).property("keys") == keys, (name, which)


# ---------------------------------------------------------------- (2) the chapter list

def test_each_entry_of_the_chapter_menu_does_its_job(s):
    b = s.b
    s.e.plan.sections[1].certainty = Certainty.CHECK
    s.e.plan.sections[1].why = "Read from a faint heading."
    b._refresh_plan()
    before = s.state()

    def use(entry):
        b.selectSection(0)                                  # the row clicked is the one it acts on
        s.choose(s.right(s.row(1), "chapterMenu", at=(120, 30)), entry)
        assert b.selectedSection in (0, 1)
    want = {
        "chapterMenuLooksRight": lambda: s.e.plan.sections[1].certainty == Certainty.SURE,
        "chapterMenuStartEarlier": lambda: s.spans() == [(1, 11), (12, 24), (25, 36)],
        "chapterMenuStartLater": lambda: s.spans() == [(1, 13), (14, 24), (25, 36)],
        "chapterMenuEndEarlier": lambda: s.spans() == [(1, 12), (13, 23), (24, 36)],
        "chapterMenuEndLater": lambda: s.spans() == [(1, 12), (13, 25), (26, 36)],
        "chapterMenuJoinNext": lambda: s.spans() == [(1, 12), (13, 36)],
        "chapterMenuJoinBefore": lambda: s.spans() == [(1, 24), (25, 36)],
        "chapterMenuWhole": lambda: s.e.plan.sections[1].whole and "kept whole" in b.sections.rows[1]["subtitle"],
        "chapterMenuLeaveOut": lambda: [x.included for x in s.e.plan.sections] == [True, False, True],
    }
    for entry, done in want.items():
        use(entry)
        assert done(), entry
        s.one_step(before, entry)
    use("chapterMenuParts")
    assert b.partRowsVm.openChapters.get("1") and s.state() == before
    use("chapterMenuParts")
    assert not b.partRowsVm.openChapters.get("1")
    use("chapterMenuTable")
    assert s.b.chapterTable.isOpen
    s.b.chapterTable.close()
    QTest.qWait(200)
    use("chapterMenuPartsEditor")
    assert b.partsVm.isOpen and b.partsVm.chapterIndex == 1
    b.partsVm.close()
    b.toggleIncluded()
    use("chapterMenuUndo")
    assert s.state() == before
    use("menuRedo")
    assert not s.e.plan.sections[1].included


def test_the_keys_of_the_chapter_list(s):
    b = s.b
    s.e.plan.sections[1].certainty = Certainty.CHECK
    b._refresh_plan()
    before = s.state()
    for key, mod, spans in ((K.Key_Left, CTRL, [(1, 11), (12, 24), (25, 36)]), (K.Key_Right, CTRL, [(1, 13), (14, 24), (25, 36)]),
                            (K.Key_Left, CTRL | SHIFT, [(1, 12), (13, 23), (24, 36)]),
                            (K.Key_Right, CTRL | SHIFT, [(1, 12), (13, 25), (26, 36)]), (K.Key_J, CTRL, [(1, 12), (13, 36)])):
        b.selectSection(1)
        s.key(key, mod)
        assert s.spans() == spans, key
        after = s.state()
        s.key(K.Key_Z, CTRL)
        assert s.state() == before and b.undoText == "", key
        s.key(K.Key_Y, CTRL)
        assert s.state() == after, key
        s.key(K.Key_Z, CTRL)
    b.selectSection(1)
    s.key(K.Key_Return, CTRL)
    assert s.e.plan.sections[1].certainty == Certainty.SURE
    s.key(K.Key_Down)                                       # plain arrows: through the list, open and shut the parts
    assert b.selectedSection == 2
    s.key(K.Key_Up)
    assert b.selectedSection == 1 and not b.partRowsVm.selected
    s.key(K.Key_Right)
    assert b.partRowsVm.openChapters.get("1")
    s.key(K.Key_Left)
    assert not b.partRowsVm.openChapters.get("1")
    s.key(K.Key_F2)
    assert s.get("sectionTitleField").property("activeFocus")
    s.key(K.Key_Escape)
    s.key(K.Key_F6)
    assert not b.pagePanelOpen
    s.key(K.Key_F6)
    assert b.pagePanelOpen
    s.key(K.Key_T, CTRL)
    assert b.chapterTable.isOpen


def _shown_row(s, i):
    """What a row shows, read from the drawn row itself."""
    r = s.row(i)
    return {k: r.property(k) for k in ("title", "rangeText", "countText", "certainty", "included", "subCount")}


def test_rows_follow_a_new_name_number_start_and_end_typed_in_the_panel(s):
    b = s.b
    s.click(s.row(1), at=(120, 30))
    assert b.selectedSection == 1
    assert _shown_row(s, 1) == {"title": "Algebra Basics", "rangeText": "pp. 13–24", "countText": "12 pages",
                                "certainty": "sure", "included": True, "subCount": 3}

    def typed(field, text):
        box = s.get(field)
        s.click(box)
        assert box.property("activeFocus"), field
        box.setProperty("text", text)
        s.key(K.Key_Return)
    before = s.state()
    typed("sectionTitleField", "Algebra")
    assert _shown_row(s, 1)["title"] == "Algebra"
    s.one_step(before, "rename")
    assert _shown_row(s, 1)["title"] == "Algebra Basics"
    typed("sectionNumberField", "7")
    assert s.e.plan.sections[1].number == "7" and "Chapter 7" in b.sections.rows[1]["subtitle"]
    s.one_step(before, "number")
    typed("startPageField", "15")
    assert [_shown_row(s, i)["rangeText"] for i in range(3)] == ["pp. 1–14", "pp. 15–24", "pp. 25–36"]
    assert [_shown_row(s, i)["countText"] for i in range(2)] == ["14 pages", "10 pages"]
    s.one_step(before, "start")
    typed("endPageField", "20")
    assert [_shown_row(s, i)["rangeText"] for i in range(3)] == ["pp. 1–12", "pp. 13–20", "pp. 21–36"]
    s.one_step(before, "end")


def test_rows_follow_split_join_and_leaving_out(s):
    b, before = s.b, s.state()
    b.selectSection(2)
    s.choose(s.right(s.row(2), "chapterMenu", at=(120, 30)), "chapterMenuSplit")
    dialog = s.get("splitDialog")
    assert dialog.property("visible")
    s.get("splitSpin").setProperty("value", 30)
    s.shut("splitDialog", "accept")
    assert s.get("planList").property("count") == 4
    assert [_shown_row(s, i)["rangeText"] for i in range(4)] == ["pp. 1–12", "pp. 13–24", "pp. 25–29", "pp. 30–36"]
    s.one_step(before, "split")
    b.selectSection(1)
    s.press(s.drawn("joinBeforeButton"))
    assert s.get("planList").property("count") == 2
    assert _shown_row(s, 0)["rangeText"] == "pp. 1–24" and _shown_row(s, 0)["title"] == TITLES[0]
    s.one_step(before, "join before")
    b.selectSection(1)
    s.press(s.button("Leave out", s.get("sectionDetail")))
    assert not _shown_row(s, 1)["included"] and "not exported" in b.sections.rows[1]["subtitle"]
    assert s.drawn("rowTitle", s.row(1)).property("text") == "Algebra Basics"       # still there, struck through
    s.one_step(before, "leave out")


def test_part_rows_show_hide_and_count(s):
    b = s.b
    seen = s.get("partsSeen")
    assert s.drawn("partsBar") and seen.property("text") == "0 of 3 parts looked at"
    s.press(s.get("showAllParts"))
    assert wait_until(lambda: any(c.objectName() == "partLine_1" for c in walk(s.row(1))), 5)
    QTest.qWait(80)
    lines = [c for c in walk(s.row(1)) if c.objectName().startswith("partLine_")]
    assert [s.drawn("partRowTitle", x).property("text") for x in lines] == ["1  Theory", "2  MCQs", "3  Answers"]
    assert [s.drawn("partRowRange", x).property("text") for x in lines] == ["pp. 13–14", "pp. 14–15", "pp. 16–24"]
    badges = [next(c for c in walk(x) if c.objectName() == "partRowBadge").isVisible() for x in lines]
    assert badges == [False, True, False]
    s.click(lines[1], at=(120, 20))
    assert b.partRowsVm.selected and b.partRowsVm.selectedKey == 1 and s.get("partDetail").property("visible")
    s.click(s.row(1), at=(120, 30))                         # the chapter's own line: the chapter in front again
    assert not b.partRowsVm.selected and b.selectedSection == 1 and s.get("sectionDetail").property("visible")
    part = s.right(lines[1], "partMenu", at=(120, 20))
    s.choose(part, "partMenuLooksRight")
    assert s.e.plan.sections[1].subsections[1].certainty == Certainty.SURE
    b.undoEdit()
    s.press(s.get("showAllParts"))
    assert not any(c.objectName().startswith("partLine_") and c.isVisible() for c in walk(s.row(1)))


def test_looks_right_answers_a_doubtful_start_as_one_undo_step(s):
    b = s.b
    s.e.plan.sections[1].certainty = Certainty.CHECK
    s.e.plan.sections[1].why = "Read from a faint heading."
    b._refresh_plan()
    b.selectSection(0)
    b.selectSection(1)
    QTest.qWait(50)
    before = s.state()
    badge = next(c for c in walk(s.row(1)) if c.objectName() == "rowBadge")
    for use in (lambda: s.click(s.drawn("looksRightButton")), lambda: s.key(K.Key_Enter, CTRL)):
        assert badge.isVisible() and b.needsCount == 1 and b.sectionWhy != ""
        use()
        assert _shown_row(s, 1)["certainty"] == "sure" and not badge.isVisible() and b.needsCount == 0
        assert b.undoText == "Undo “looks right” on “Algebra Basics”"
        s.one_step(before, "looks right")


def test_looks_right_on_a_sure_chapter_is_no_edit(s):
    b, before = s.b, s.state()
    b.renameSection("Algebra", "2")
    named, steps = s.state(), b.undoText
    s.key(K.Key_Return, CTRL)
    b.markLooksRight()
    assert s.state() == named and b.undoText == steps       # no empty step on top of his last edit
    b.undoEdit()
    assert s.state() == before and b.undoText == ""
    b.markLooksRight()
    assert b.undoText == "" and b.redoText != ""             # and what he undid can still be done again


# ---------------------------------------------------------------- (3) All pages

def test_picking_pages_with_the_mouse_and_the_keys(s):
    b = s.b
    s.go(ALL_PAGES)
    cols = s.get("pageGrid").property("cols")

    def picked():
        return list(b.pickedPages)
    s.click(s.tile(3))
    assert picked() == [3] and b.currentPage == 3 and s.tile(3).property("picked")
    s.click(s.tile(6), mod=SHIFT)
    assert picked() == [3, 4, 5, 6]
    s.click(s.tile(4), mod=CTRL)
    assert picked() == [3, 5, 6] and not s.tile(4).property("picked")
    s.click(s.tile(5), B.RightButton)                       # a right-click on a picked page keeps the pick
    assert picked() == [3, 5, 6]
    s.key(K.Key_Escape)
    QTest.qWait(200)
    s.get("pageGrid").forceActiveFocus()
    s.key(K.Key_Escape)
    assert picked() == []
    for key, page in ((K.Key_Home, 1), (K.Key_Right, 2), (K.Key_Down, 2 + cols), (K.Key_Left, 1 + cols),
                      (K.Key_Up, 1), (K.Key_End, 36)):
        s.key(key)
        assert picked() == [page] and b.currentPage == page and s.tile(page, scroll=False).isVisible(), key
    s.key(K.Key_Left, SHIFT)
    assert picked() == [35, 36]
    s.key(K.Key_Space)
    assert picked() == [36]
    s.key(K.Key_A, CTRL)
    assert b.pickedCount == 36
    s.press(s.drawn("pickNoneButton"))
    assert picked() == []
    s.e.page_doubts = [NeedsYou(7, "It looks sideways.", PageFix(7, FixKind.ROTATE, 90, "Sideways", False))]
    b._refresh_plan()
    s.press(s.drawn("pickMarkedButton"))
    assert picked() == [7]


def test_each_entry_of_the_all_pages_menu_acts_on_every_picked_page(s):
    b, before = s.b, s.state()
    s.go(ALL_PAGES)
    for entry, done in (("gridMenuTurnRight", lambda: s.turns() == {"3": 90, "4": 90, "5": 90}),
                        ("Turn 3 pages left", lambda: s.turns() == {"3": 270, "4": 270, "5": 270}),
                        ("Turn 3 pages upside down", lambda: s.turns() == {"3": 180, "4": 180, "5": 180}),
                        ("gridMenuLeaveOut", lambda: s.left_out() == {3, 4, 5})):
        s.click(s.tile(3))
        s.click(s.tile(5), mod=SHIFT)
        s.choose(s.right(s.tile(4), "pageGridMenu"), entry)
        assert done(), entry
        assert list(b.pickedPages) == [3, 4, 5], entry       # still picked, ready for the next thing
        s.one_step(before, entry)
    b.redoEdit()                                            # the three pages are left out: Keep brings them back
    s.choose(s.right(s.tile(4), "pageGridMenu"), "gridMenuKeep")
    assert s.left_out() == set()
    b.undoEdit()
    b.undoEdit()
    assert s.state() == before
    for entry, order in (("gridMenuEarlier", (4, 3)), ("gridMenuLater", (5, 4))):       # the page clicked alone
        b.pickNoPages()
        s.choose(s.right(s.tile(4), "pageGridMenu"), entry)
        assert [tuple(o) for o in s.e.plan.page_edits.orders] == [order], entry
        s.one_step(before, entry)
    s.choose(s.right(s.tile(4), "pageGridMenu"), "gridMenuStraighten")
    assert s.get("straightenDialog").property("visible") and s.get("straightenDialog").property("page") == 4
    s.shut("straightenDialog")
    s.choose(s.right(s.tile(4), "pageGridMenu"), "Pick all pages")
    assert b.pickedCount == 36
    b.pickNoPages()
    s.choose(s.right(s.tile(14), "pageGridMenu"), "gridMenuChapter")
    assert s.win.property("view") == CHAPTERS and b.selectedSection == 1


def test_the_keys_of_all_pages(s):
    before = s.state()
    s.go(ALL_PAGES)
    s.click(s.tile(18))
    for key, mod, done in ((K.Key_R, CTRL, lambda: s.turns() == {"18": 90}), (K.Key_R, CTRL | SHIFT, lambda: s.turns() == {"18": 270}),
                           (K.Key_U, CTRL, lambda: s.turns() == {"18": 180}),
                           (K.Key_Left, ALT, lambda: [tuple(o) for o in s.e.plan.page_edits.orders] == [(18, 17)]),
                           (K.Key_Right, ALT, lambda: [tuple(o) for o in s.e.plan.page_edits.orders] == [(19, 18)])):
        s.key(key, mod)
        assert done(), key
        s.key(K.Key_Z, CTRL)
        assert s.state() == before and s.b.undoText == "", key
    s.click(s.tile(13))                                     # the first page of a chapter cannot leave it
    s.key(K.Key_Left, ALT)
    assert s.state() == before and "only inside its own chapter" in s.said[-1]


def test_the_marks_on_the_pages_follow_each_change(s):
    b = s.b
    s.go(ALL_PAGES)

    def shown(page):
        t = s.tile(page)
        words = {c.property("text") for c in walk(t) if c.isVisible() and c.property("text")}
        return t.property("turn"), t.property("leftOut"), t.property("markText"), words
    turn, out, mark, words = shown(13)
    assert (turn, out, mark) == (0, False, "") and {"p. 13", "Starts: Algebra Basics"} <= words
    b.pickPage(4, False, False)
    b.turnPicked(90)
    turn, out, mark, words = shown(4)
    assert turn == 90 and mark == "Turned 90° by you" and mark in words
    b.leaveOutPicked(True)
    assert shown(4)[1] and "left out" in shown(4)[3]
    b.pickPage(8, False, False)
    b.movePageBy(-1)
    assert shown(8)[2] == shown(7)[2] == "Moved by you"
    b.pickPage(14, False, False)
    rescan = QUrl.fromLocalFile(str(make_pdf(s.tmp / "rescan.pdf", 2, "scanned again")))
    b.replaceCurrentPage(rescan)
    assert shown(14)[2] == "Rescan by you" and "14" in b.pageSources
    b.straightenPage(14, 1.5)
    assert shown(14)[2] == "Rescan by you, straightened"
    b.pickPage(15, False, False)
    b.insertAfterCurrent(rescan)
    assert shown(15)[2] == "+2 pages after"
    s.e.page_doubts = [NeedsYou(17, "It looks sideways.", PageFix(17, FixKind.ROTATE, 90, "Sideways", False))]
    b._refresh_plan()
    assert shown(17)[2] == "Turn right? Question" and b.markedCount == 1
    b.selectSection(1)                                      # a chapter's new start carries its name along
    b.moveStartTo(11)
    assert "Starts: Algebra Basics" in shown(11)[3] and "Starts: Algebra Basics" not in shown(13)[3]


def test_the_rescan_entries_of_all_pages(s):
    b, before = s.b, s.state()
    rescan = QUrl.fromLocalFile(str(make_pdf(s.tmp / "again.pdf", 1, "scanned again")))
    s.go(ALL_PAGES)
    menu = s.right(s.tile(16), "pageGridMenu")
    assert not s.entry(menu, "gridMenuTakeOff").property("enabled")        # nothing to take off
    for entry, insert, put, held in (
            ("gridMenuReplace", False, b.replaceCurrentPage, lambda: set(s.e.plan.page_edits.replaced) == {16}),
            ("gridMenuInsert", True, b.insertAfterCurrent, lambda: set(s.e.plan.page_edits.inserted) == {16})):
        s.choose(menu, entry)
        picker = s.get("gridRescanPicker")
        assert picker.property("visible") and picker.property("insert") is insert
        s.shut("gridRescanPicker")
        put(rescan)                                         # what the picker does with the file picked
        assert held(), entry
        menu = s.right(s.tile(16), "pageGridMenu")
        s.choose(menu, "gridMenuTakeOff")
        assert s.e.plan.page_edits.empty, entry
        b.undoEdit()
        assert held(), entry
        b.undoEdit()
        assert s.state() == before and b.undoText == "", entry
        menu = s.right(s.tile(16), "pageGridMenu")
    s.key(K.Key_Escape)


def test_the_picked_page_stays_in_view_after_each_change(s):
    b = s.b
    s.go(ALL_PAGES)
    grid = s.get("pageGrid")
    row = grid.property("cellHeight")
    grid.setProperty("contentY", row)                       # scrolled down a row, the page in the second row seen
    QTest.qWait(60)
    page = 2 * grid.property("cols") + 3
    s.click(s.tile(page, scroll=False))
    at = grid.property("contentY")
    assert b.currentPage == page and at == row < grid.property("contentHeight") - grid.height()
    for what, do in (("turn", lambda: s.key(K.Key_R, CTRL)), ("leave out", lambda: b.leaveOutPicked(True)),
                     ("keep", lambda: b.leaveOutPicked(False)), ("move", lambda: s.key(K.Key_Left, ALT)),
                     ("undo", lambda: s.key(K.Key_Z, CTRL)), ("redo", lambda: s.key(K.Key_Y, CTRL)),
                     ("pick one more", lambda: b.pickPage(page - 1, False, True))):
        do()
        QTest.qWait(60)
        tile = s.tile(page, scroll=False)
        top = tile.mapToItem(grid, QPointF(0, 0)).y()
        assert grid.property("contentY") == at, what        # it did not jump
        assert top >= -1 and top + tile.height() <= grid.height() + 1, what
        assert page in b.pickedPages, what


def test_show_in_all_pages_from_the_other_screens(s):
    b = s.b

    def arrived(page):
        assert wait_until(lambda: s.win.property("view") == ALL_PAGES, 5)
        QTest.qWait(80)
        grid, tile = s.get("pageGrid"), s.tile(page, scroll=False)
        top = tile.mapToItem(grid, QPointF(0, 0)).y()
        assert list(b.pickedPages) == [page] and b.currentPage == page
        assert top >= -1 and top + tile.height() <= grid.height() + 1, page
    b.partRowsVm.setOpen(1, True)                           # a part's own menu
    assert wait_until(lambda: any(c.objectName() == "partLine_2" and c.y() > 0 for c in walk(s.row(1))), 5)
    QTest.qWait(80)
    s.choose(s.right(s.drawn("partLine_2", s.row(1)), "partMenu", at=(120, 20)), "partMenuShowPage")
    arrived(16)
    s.go(RESCAN)                                            # the rescan list
    s.choose(s.right(s.drawn("rescanRowRight"), "rescanMenu"), "rescanMenuAllPages")
    arrived(20)
    s.go(CHAPTERS)                                          # Review: it closes and keeps the changes
    b.partsVm.openFor(2)
    b.partsVm.renameChapter("Geometry", "3")
    QTest.qWait(200)
    s.choose(s.right(s.drawn("partsClick25"), "partsPageMenu", at=(60, 100)), "partsMenuAllPages")
    arrived(25)
    assert not b.partsVm.isOpen and s.e.plan.sections[2].title == "Geometry"


# ---------------------------------------------------------------- (4) Review

def _doubts(s):
    """Chapter 2's start and page 18 in question, and a possible start in chapter 3."""
    p = s.e.plan
    p.sections[1].certainty, p.sections[1].why = Certainty.CHECK, "Read from a faint heading."
    p.suggestions = [Suggestion(28, "Exercise", "chapter", "a heading that looks like a start")]
    s.e.page_doubts = [NeedsYou(18, "It looks sideways.", PageFix(18, FixKind.ROTATE, 90, "Sideways", False))]
    s.b._refresh_plan()
    s.b.selectSection(0)
    s.b.selectSection(1)


def test_review_opens_at_the_right_chapter_from_each_place(s):
    b, view = s.b, s.get("reviewView")

    def opened(i):
        assert view.property("visible") and b.partsVm.isOpen and b.partsVm.chapterIndex == i
        assert s.get("reviewTitle").property("text") == s.e.plan.sections[i].title
        s.key(K.Key_Escape)
        assert not view.property("visible") and not b.partsVm.isOpen
    b.selectSection(0)
    s.choose(s.right(s.row(2), "chapterMenu", at=(120, 30)), "chapterMenuPartsEditor")
    opened(2)
    b.selectSection(1)
    s.key(K.Key_F9)
    opened(1)
    b.partRowsVm.setOpen(1, True)
    assert wait_until(lambda: any(c.objectName() == "partLine_2" and c.y() > 0 for c in walk(s.row(1))), 5)
    QTest.qWait(80)
    b.selectSection(0)
    s.choose(s.right(s.drawn("partLine_2", s.row(1)), "partMenu", at=(120, 20)), "partMenuEdit")
    assert b.partsVm.selectedKey == 2
    opened(1)
    _doubts(s)
    s.go(NEEDS)
    s.key(K.Key_F9)                                         # from Needs you: at its first question
    assert b.partsVm.questionText != ""
    opened(1)


def test_the_keys_of_review(s):
    b, ed = s.b, s.b.partsVm
    _doubts(s)
    plan = s.e.plan.sections
    before = s.state()
    ed.openFor(1)
    QTest.qWait(150)
    assert ed.questionKind == "section"
    s.key(K.Key_Right)
    assert plan[1].start_page == 14
    s.key(K.Key_Left)
    assert plan[1].start_page == 13
    s.key(K.Key_Z, CTRL)
    s.key(K.Key_Z, CTRL)
    assert s.state() == before
    s.key(K.Key_Return)                                     # Enter: yes, it starts here
    assert s.e.plan.sections[1].certainty == Certainty.SURE and ed.questionKind == "page" and ed.questionPage == 18
    s.key(K.Key_F8)                                         # F8: the next question, in another chapter
    assert ed.chapterIndex == 2 and ed.questionPage == 28
    s.key(K.Key_Delete)                                     # Delete: no
    assert s.e.plan.suggestions == []
    s.key(K.Key_Up, CTRL)
    assert ed.chapterIndex == 1
    s.key(K.Key_Return)                                     # the sideways page: turn it
    assert s.turns() == {"18": 90} and ed.questionText == ""
    walked = []
    for key in (K.Key_Down, K.Key_Down, K.Key_Down, K.Key_Up):       # Down and Up walk the lines of the chapter
        s.key(key)
        walked.append(ed.selectedKey)
    assert walked == [-1, 1, 2, 1]                          # its first part, MCQs, Answers, MCQs
    for n in range(1, 10):                                  # 1 to 9: the name of the line picked
        s.key(getattr(K, f"Key_{n}"))
        assert ed.selectedName == ed.names[n - 1], n
    lines = len(s.e.plan.sections[1].subsections)
    s.key(K.Key_Delete)
    assert len(s.e.plan.sections[1].subsections) == lines - 1
    s.key(K.Key_Escape)
    assert not ed.isOpen


def test_review_done_keeps_and_cancel_puts_the_whole_book_back(s):
    b, ed = s.b, s.b.partsVm
    _doubts(s)
    before = s.state()

    def change():
        ed.openFor(1)
        QTest.qWait(120)
        s.key(K.Key_Return)                                 # the start
        s.key(K.Key_Return)                                 # the page turned
        ed.renameChapter("Algebra", "2")
        s.press(s.drawn("reviewNext"))
        s.key(K.Key_Delete)                                 # the possible start
        s.key(K.Key_Right)
        return s.state()
    after = change()
    assert s.turns() == {"18": 90} and s.e.plan.sections[1].title == "Algebra" and s.e.plan.suggestions == []
    assert s.spans() == [(1, 12), (13, 25), (26, 36)] and ed.changeCount >= 3
    s.press(s.drawn("partsCancel"))
    ask = s.get("partsAskDialog")
    assert ask.property("visible") and ed.isOpen
    s.press(s.button("Keep going", s.win.contentItem().parentItem() or s.win.contentItem()))
    QTest.qWait(250)
    assert ed.isOpen and s.state() == after                 # nothing lost by asking
    s.press(s.drawn("partsCancel"))
    s.press(s.button("Throw them away", s.win.contentItem().parentItem() or s.win.contentItem()))
    QTest.qWait(250)
    assert not ed.isOpen and s.state() == before
    s.key(K.Key_Z, CTRL)                                    # one step: all of it again, and away again
    assert s.state() == after
    s.key(K.Key_Y, CTRL)
    assert s.state() == before
    s.key(K.Key_Z, CTRL)
    ed.openFor(1)
    QTest.qWait(120)
    ed.renameChapter("Algebra again", "2")
    kept = s.state()
    s.press(s.drawn("partsDone"))
    assert not ed.isOpen and s.state() == kept != after


def test_the_menus_of_review(s):
    b, ed = s.b, s.b.partsVm
    before = s.state()

    def on_chapter(entry):
        ed.openFor(0)
        QTest.qWait(100)
        s.choose(s.right(s.drawn("reviewChapter1"), "reviewChapterMenu", at=(100, 14)), entry)

    def on_page(entry, page=18):
        ed.openFor(1)
        QTest.qWait(80)
        pages = s.get("partsPages")
        QMetaObject.invokeMethod(pages, "positionViewAtIndex", Qt.ConnectionType.DirectConnection)
        pages.setProperty("contentY", pages.property("contentHeight") * (page - 13) / 12)
        QTest.qWait(80)
        s.choose(s.right(s.drawn(f"partsClick{page}"), "partsPageMenu", at=(60, 60)), entry)
    for use, entry, done in (
            (on_chapter, "reviewMenuEarlier", lambda: s.spans() == [(1, 11), (12, 24), (25, 36)]),
            (on_chapter, "Starts a page later", lambda: s.spans() == [(1, 13), (14, 24), (25, 36)]),
            (on_chapter, "reviewMenuJoin", lambda: s.spans() == [(1, 24), (25, 36)]),
            (on_chapter, "reviewMenuInclude", lambda: not s.e.plan.sections[1].included),
            (on_page, "reviewMenuStart", lambda: s.spans() == [(1, 17), (18, 24), (25, 36)]),
            (on_page, "reviewMenuNewChapter", lambda: s.spans() == [(1, 12), (13, 17), (18, 24), (25, 36)]),
            (on_page, "partsMenuTurnRight", lambda: s.turns() == {"18": 90}),
            (on_page, "partsMenuTurnLeft", lambda: s.turns() == {"18": 270}),
            (on_page, "partsMenuTurn180", lambda: s.turns() == {"18": 180}),
            (on_page, "reviewMenuLeaveOut", lambda: s.left_out() == {18})):
        use(entry)
        assert done(), entry
        ed.close()
        s.one_step(before, entry)


# ---------------------------------------------------------------- (5) By chapter, with whole chapters

class ByChapter:
    """The place used as its buttons and boxes are; each test its own subject and folder, so nothing is shared."""

    def __init__(self, s, subject):
        self.s, self.subject, self.vm = s, subject, s.b.byChapter
        self.out = s.tmp / f"chapters {subject}"
        self.out.mkdir()
        s.key(K.Key_5, CTRL)                                 # as the user goes there: the split books are read again
        assert s.win.property("view") == BY_CHAPTER
        self.idle()
        assert s.get("chaptersBookList").property("count") == 2
        for row in [c for c in s.get("chaptersBookList").property("contentItem").childItems() if c.property("usable")]:
            if not row.property("ticked"):
                s.click(row)
        assert self.vm.chosenCount == 2
        box = s.get("chaptersSubject")
        s.click(box)
        box.setProperty("text", subject)
        s.key(K.Key_Return)
        s.press(s.get("chaptersMatch"))
        self.idle()
        assert self.vm.subject == subject and self.vm.groupCount == 4

    def idle(self):
        assert wait_until(lambda: not self.vm.busy, 30)
        QTest.qWait(80)

    def group(self, name):
        """The drawn row of a chapter, with the book lines under it."""
        lst = self.s.get("chaptersGroupList")
        i = next(r["index"] for r in self.vm._groups_model.rows if r["name"].startswith(name))
        lst.setProperty("contentY", 0)
        QTest.qWait(30)
        for _ in range(12):
            for c in lst.property("contentItem").childItems():
                if c.property("index") == i and c.property("members") is not None and c.isVisible():
                    top = c.mapToItem(lst, QPointF(0, 0)).y()
                    if top + c.height() <= lst.height() + 1:
                        return c
            lst.setProperty("contentY", lst.property("contentY") + 60)
            QTest.qWait(30)
        raise AssertionError(name)

    def lines(self, group):
        return [c for c in walk(group) if c.property("modelData") is not None and c.isVisible()]

    def members(self, name):
        rows = [r for r in self.vm._groups_model.rows if r["name"].startswith(name)]
        return [(m["full"].split(" - ")[0], m["on"]) for r in rows for m in r["members"]]

    def menu(self, name, entry, line=None):
        g = self.group(name)
        item, at = (g, (g.width() - 6, 4)) if line is None else (self.lines(g)[line], (60, 8))
        self.s.choose(self.s.right(item, "chaptersRowMenu", at=at), entry)

    def save_and_root(self):
        self.s.press(self.s.get("chaptersSave"))
        self.idle()
        self.vm.setRoot(str(self.out))
        self.idle()

    def make(self, button):
        self.s.press(self.s.get(button))
        self.said_so()

    def said_so(self):
        """The files are made and the window says so."""
        self.idle()
        assert self.s.get("chaptersResultDialog").property("visible")
        self.s.shut("chaptersResultDialog")

    def files(self):
        """Every file under the folder with the words of each page."""
        found = {}
        for p in sorted(self.out.rglob("*.pdf")):
            with pymupdf.open(p) as d:
                found[p.relative_to(self.out).as_posix()] = [page.get_text(clip=pymupdf.INFINITE_RECT()).strip() for page in d]
        return found


ACC, GOOD = "Accounting for Partnership Firms", "Goodwill"


def test_by_chapter_makes_the_same_files_and_a_second_run_adds_none(s):
    c = ByChapter(s, "12B")
    assert [(r["name"], r["checked"], len(r["members"])) for r in c.vm._groups_model.rows] == [
        (ACC, True, 2), (GOOD, True, 2), ("Admission of a Partner", False, 1), ("Change in Profit Sharing Ratio", False, 1)]
    c.save_and_root()
    c.make("chaptersCopy")
    pages = {n: {b: [f"{b} {n} 1 p{k}" for k in (1, 2)] for b in (ABC, PQR)} for n in (ACC, GOOD)}
    copies = {f"12B/0{k} {n}/{b} - Ch 0{k} - {n}.pdf": pages[n][b] for k, n in ((1, ACC), (2, GOOD)) for b in (ABC, PQR)}
    assert c.files() == copies
    c.make("chaptersJoinAll")
    joined = {f"12B/0{k} {n}/0{k} {n} - All books.pdf": pages[n][PQR] + pages[n][ABC] for k, n in ((1, ACC), (2, GOOD))}
    assert c.files() == copies | joined
    with pymupdf.open(c.out / f"12B/01 {ACC}/01 {ACC} - All books.pdf") as d:
        assert [t for lvl, t, _ in d.get_toc() if lvl == 1] == [f"{PQR} - Ch 1 - {ACC}", f"{ABC} - Ch 1 - {ACC}"]
    times = {p: p.stat().st_mtime_ns for p in c.out.rglob("*.pdf") if "All books" not in p.name}
    c.make("chaptersCopy")
    c.make("chaptersJoinAll")
    assert c.files() == copies | joined
    assert {p: p.stat().st_mtime_ns for p in times} == times       # not even written again


def test_by_chapter_never_writes_over_a_file_it_did_not_make(s):
    c = ByChapter(s, "12C")
    folder = c.out / "12C" / f"02 {GOOD}"
    mine = [folder / f"{ABC} - Ch 02 - {GOOD}.pdf", folder / f"02 {GOOD} - All books.pdf"]
    for p in mine:
        make_pdf(p, 1, "my own page")
    before = [p.read_bytes() for p in mine]
    c.save_and_root()
    for _ in range(2):
        c.make("chaptersCopy")
        c.make("chaptersJoinAll")
        assert [p.read_bytes() for p in mine] == before
        assert sorted(p.name for p in folder.iterdir()) == sorted(
            [p.name for p in mine] + [f"{ABC} - Ch 02 - {GOOD} (2).pdf", f"{PQR} - Ch 02 - {GOOD}.pdf",
                                      f"02 {GOOD} - All books (2).pdf"])


def test_by_chapter_ticks_moves_and_names_by_its_menus_and_boxes(s):
    c = ByChapter(s, "12D")
    vm = c.vm
    c.menu(ACC, "chaptersMenuTick")                          # the chapter itself
    assert not next(r for r in vm._groups_model.rows if r["name"] == ACC)["checked"]
    c.menu(ACC, "chaptersMenuTick")
    assert next(r for r in vm._groups_model.rows if r["name"] == ACC)["checked"]
    c.menu(GOOD, "chaptersMenuMember", line=1)               # one book's line under it
    assert [on for _, on in c.members(GOOD)] == [True, False]
    c.menu("Change in", "chaptersMenuMove", line=0)          # to another chapter
    move = next(o for o in s.win.findChildren(QObject) if _is_a(o, "QQuickMenu")
                and any(x.property("text") == "A chapter of its own" for x in o.findChildren(QObject)))
    assert wait_until(lambda: move.property("opened"), 5)
    QMetaObject.invokeMethod(s.entry(move, "Admission of a Partner"), "click")
    QMetaObject.invokeMethod(move, "close")                  # (it stays open by itself: its entries are made again)
    assert wait_until(lambda: not move.property("visible"), 5)
    QTest.qWait(80)
    assert vm.groupCount == 3 and [b for b, _ in c.members("Admission")] == [PQR, ABC]
    c.menu("Admission", "chaptersMenuRename")                # the name box has the keys, all of it picked
    box = s.win.activeFocusItem()
    assert box.property("text") == "Admission of a Partner" == box.property("selectedText")
    box.setProperty("text", "Reconstitution")
    s.key(K.Key_Return)
    assert not (c.out / "12D").exists()                      # nothing is written before Save and a button
    c.save_and_root()
    c.menu("Reconstitution", "chaptersMenuOnePdf")
    c.said_so()
    (name, words), = c.files().items()
    assert name.endswith("Reconstitution - All books.pdf")
    assert words == [f"{b} {t} 1 p{k}" for b, t in ((PQR, "Admission of a Partner"), (ABC, "Change in Profit Sharing Ratio"))
                     for k in (1, 2)]


# ---------------------------------------------------------------- (6) nothing cut off or outside the window

def _faults(s, root, size):
    """What of `root` is outside the window, or a button whose words are cut short. In a list that
    scrolls, rows below the edge are right; sideways they must fit."""
    bad = []

    def look(item, left, right, top, bottom):
        for c in item.childItems():
            if not c.isVisible() or c.opacity() == 0 or c.width() <= 0 or c.height() <= 0:
                continue
            p = c.mapToScene(QPointF(0, 0))
            box = (left, right, top, bottom)
            if _is_a(c, "QQuickAbstractButton") or _is_a(c, "QQuickText") or _is_a(c, "QQuickTextInput"):
                text = str(c.property("text") or c.objectName())
                if p.x() < left - 1 or p.x() + c.width() > right + 1 or p.y() < top - 1 or p.y() + c.height() > bottom + 1:
                    if text.strip():
                        bad.append((text, "outside", round(p.x()), round(p.y()), round(c.width()), round(c.height())))
                if _is_a(c, "QQuickAbstractButton") and not _is_a(c, "QQuickItemDelegate") and any(
                        x.property("truncated") for x in walk(c) if _is_a(x, "QQuickText") and x.isVisible()):
                    bad.append((text, "words cut", round(c.width()), round(c.property("implicitWidth"))))
            if _is_a(c, "QQuickFlickable"):
                box = (max(left, p.x()), min(right, p.x() + c.width()), -1e9, 1e9)
            if not _is_a(c, "QQuickText"):
                look(c, *box)
    look(root, 0, size[0], 0, size[1])
    return bad


@pytest.mark.parametrize("size", [(1266, 689), (1100, 640)])
def test_nothing_on_these_screens_is_cut_off(s, size):
    b = s.b
    _doubts(s)
    s.win.resize(*size)
    b.partRowsVm.setOpen(1, True)
    QTest.qWait(150)
    root = s.win.contentItem()
    assert (s.win.width(), s.win.height()) == size
    assert s.drawn("looksRightButton") and _faults(s, root, size) == []          # the chapter list, a doubt in front
    b.partRowsVm.select(1, 1)
    QTest.qWait(100)
    assert s.get("partDetail").property("visible") and _faults(s, root, size) == []
    s.go(ALL_PAGES)
    b.pickPage(2, False, False)
    b.pickPage(5, True, False)
    QTest.qWait(80)
    assert s.drawn("pickNoneButton") and s.drawn("pickMarkedButton") and _faults(s, root, size) == []
    s.go(CHAPTERS)
    b.partsVm.openFor(1)
    b.partsVm.place(17, 0.4)
    QTest.qWait(150)
    assert _faults(s, s.get("reviewView"), size) == []
    b.partsVm.close()
    ByChapter(s, f"12E{size[0]}").save_and_root()
    assert s.drawn("chaptersJoinAll") and s.drawn("chaptersChangeRoot") and _faults(s, root, size) == []


@pytest.mark.parametrize("size", [(1266, 689), (1100, 640)])
def test_the_menus_open_whole_inside_the_window(s, size):
    """Opened at the lowest thing on each screen, where there is least room below."""
    b = s.b
    s.win.resize(*size)
    QTest.qWait(150)

    def whole(menu):
        box = menu.property("contentItem")                  # the list of its lines
        p, q = box.mapToScene(QPointF(0, 0)), box.mapToScene(QPointF(box.width(), box.height()))
        assert p.x() >= 0 and p.y() >= 0 and q.x() <= size[0] and q.y() <= size[1], menu.objectName()
        assert box.property("contentHeight") <= box.height() + 1, f"{menu.objectName()}: lines are cut off"
        for o in menu.findChildren(QObject):
            if o.metaObject().indexOfProperty("keys") >= 0 and o.property("visible"):
                assert o.property("implicitWidth") <= max(menu.property("width"), 460) + 1, o.property("text")
        s.key(K.Key_Escape)
        assert wait_until(lambda: not menu.property("visible"), 5)
    whole(s.right(s.row(2), "chapterMenu", at=(120, 50)))
    s.go(ALL_PAGES)
    grid = s.get("pageGrid")
    low = max((c for c in grid.property("contentItem").childItems() if c.objectName().startswith("pageTile_")
               and c.mapToItem(grid, QPointF(0, 40)).y() < grid.height()), key=lambda c: c.property("page"))
    whole(s.right(low, "pageGridMenu", at=(60, 20)))
    s.go(CHAPTERS)
    b.partsVm.openFor(1)
    QTest.qWait(150)
    whole(s.right(s.drawn("reviewChapter2"), "reviewChapterMenu", at=(100, 14)))
    page = next(c for c in walk(s.get("partsPages")) if c.isVisible() and c.objectName().startswith("partsClick"))
    low = page.mapFromScene(QPointF(0, size[1] - 60)).y()                       # near the foot of the window
    whole(s.right(page, "partsPageMenu", at=(60, min(low, page.height() - 10))))
    s.press(s.drawn("reviewMore"))
    more = s.get("reviewMoreMenu")
    assert wait_until(lambda: more.property("opened"), 5)
    whole(more)
