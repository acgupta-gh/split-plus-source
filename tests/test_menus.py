"""2.4 stage 3: right-click menus in the four places (chapter rows, the page pictures,
Needs-you rows, the parts inside a chapter), also opened by the Menu key and Shift+F10.
Each menu first opens the thing clicked, so its items act on that and on nothing else.
Off-screen; nothing on his screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QMetaObject, QObject, QPoint, QPointF, Qt, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import Certainty, FixKind, PageFix, SubKind, SubSection  # noqa: E402
from splitplus.quality.book import NeedsYou  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from tests.test_ui_wiring import _sure_book, make_backend, own_appdata, qapp  # noqa: E402,F401


def _parts(e):
    """Chapter 1 gets three parts, listed OUT of page order on purpose: the rows are sorted by
    page, so a right-click must act on the part's own place in the list, not its row."""
    s = e.plan.sections[0]
    s.subsections = [SubSection(4, 0.0, SubKind.EXERCISES, "Exercises", Certainty.SURE),
                     SubSection(2, 0.0, SubKind.OBJECTIVE, "MCQs", Certainty.CHECK, "read from a heading"),
                     SubSection(3, 0.5, SubKind.THEORY, "Examples", Certainty.SURE)]
    return s


# ---- the backend under the menus ------------------------------------------------
def test_part_rows_carry_their_own_place_and_page(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    _parts(e)
    b._refresh_plan()
    subs = b.sections.rows[0]["subsections"]
    assert [(r["title"], r["k"], r["page"]) for r in subs] == [
        ("Part 1", -1, 1), ("MCQs", 1, 2), ("Examples", 2, 3), ("Exercises", 0, 4)]   # as its files: page 1 is one too


def test_part_answers_are_one_undo_step_each(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    s = _parts(e)
    b._refresh_plan()
    b.partLooksRight(0, 0)                         # already sure: nothing to do, no Undo step
    assert b.undoText == ""
    b.partLooksRight(0, 1)
    assert s.subsections[1].certainty == Certainty.SURE
    assert b.undoText == "Undo “looks right” on “MCQs”"
    b.dropPart(0, 2)                               # "Examples", the k-th, not the 3rd row
    assert [x.title for x in e.plan.sections[0].subsections] == ["Exercises", "MCQs"]
    b.undoEdit()
    assert [x.title for x in e.plan.sections[0].subsections] == ["Exercises", "MCQs", "Examples"]
    b.undoEdit()
    assert e.plan.sections[0].subsections[1].certainty == Certainty.CHECK
    b.dropPart(0, 9)                               # no such part: nothing
    b.dropPart(7, 0)
    assert b.undoText == "" and len(e.plan.sections[0].subsections) == 3
    b._export_uid = e.uid                          # never while this book is being exported
    b.dropPart(0, 0)
    b.partLooksRight(0, 1)
    assert len(e.plan.sections[0].subsections) == 3 and e.plan.sections[0].subsections[1].certainty == Certainty.CHECK


def test_needs_you_part_answers_can_now_be_undone(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    _parts(e)
    b.setSubsectionFiles(True)                     # part guesses ask only when parts are files
    b._refresh_plan()
    (i,) = [r["needIndex"] for r in b.needs.rows if r["kind"] == "part"]
    b.selectNeed(i)
    b.dismissDoubtHere()                           # "Not a separate part"
    assert [x.title for x in e.plan.sections[0].subsections] == ["Exercises", "Examples"]
    b.undoEdit()                                   # before 2.4 this could not be undone
    assert [x.title for x in e.plan.sections[0].subsections] == ["Exercises", "MCQs", "Examples"]


def test_show_in_all_pages_and_show_its_chapter(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    went = []
    b.goToPlace.connect(went.append)
    b.showInAllPages(6)
    assert list(b.pickedPages) == [6] and b.currentPage == 6 and went == [6]
    b.showInAllPages(99)                           # no such page: nothing
    assert went == [6]
    b.setPagePanelOpen(False)
    b.showInChapters(10)
    s = e.plan.sections[b.selectedSection]
    assert s.start_page <= 10 <= s.end_page and b.currentPage == 10 and b.pagePanelOpen and went == [6, 0]


# ---- the menus in the window -------------------------------------------------------
def _click(win, item, button=Qt.MouseButton.RightButton, at=None):
    """A real mouse click on an item, at its middle (or `at`, in the item's own pixels)."""
    w, h = item.property("width"), item.property("height")
    x, y = at if at is not None else (w / 2, h / 2)
    p = item.mapToScene(QPointF(x, y))
    QTest.mouseClick(win, button, Qt.KeyboardModifier.NoModifier, QPoint(int(p.x()), int(p.y())))
    QTest.qWait(80)


def _press(item):
    QMetaObject.invokeMethod(item, "click")
    QTest.qWait(250)                                # the menu's closing has run


def _opened(menu):
    return bool(menu.property("opened")) or bool(menu.property("visible"))


def _find(item, name):
    """An item by name anywhere under `item` in what is drawn (made by a Repeater included)."""
    for c in item.childItems():
        if c.objectName() == name:
            return c
        hit = _find(c, name)
        if hit is not None:
            return hit
    return None


def _rows(lst, prefix):
    return {c.objectName(): c for c in lst.property("contentItem").childItems() if c.objectName().startswith(prefix)}


def test_menus_in_the_window(qapp, make_backend, tmp_path):  # noqa: F811
    problems: list[str] = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)

    qInstallMessageHandler(handler)
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        e = _sure_book(b, tmp_path / "a.pdf")
        win.setProperty("width", 1266)
        win.setProperty("height", 689)
        QTest.qWait(200)
        plan = win.findChild(QObject, "planView")
        chapter_menu = win.findChild(QObject, "chapterMenu")
        rows = _rows(win.findChild(QObject, "planList"), "sectionRow_")
        assert sorted(rows) == ["sectionRow_0", "sectionRow_1", "sectionRow_2"], sorted(rows)

        # 1. a right-click on the 2nd chapter opens IT, and "Leave out" acts on it alone
        b.selectSection(0)
        _click(win, rows["sectionRow_1"])
        assert _opened(chapter_menu) and b.selectedSection == 1
        _press(win.findChild(QObject, "chapterMenuLeaveOut"))
        assert [s.included for s in e.plan.sections] == [True, False, True]
        assert not _opened(chapter_menu)
        b.undoEdit()

        # 2. Rename from the menu: the name box has the keys once the menu has gone
        b.setPagePanelOpen(False)
        _click(win, rows["sectionRow_2"])
        _press(win.findChild(QObject, "chapterMenuRename"))
        title = win.findChild(QObject, "sectionTitleField")
        assert b.pagePanelOpen and b.selectedSection == 2 and title.property("activeFocus")
        QTest.keyClick(win, Qt.Key.Key_Escape)
        QTest.qWait(50)
        _click(win, rows["sectionRow_0"])                                   # Split in two…: its dialog
        _press(win.findChild(QObject, "chapterMenuSplit"))
        split = win.findChild(QObject, "splitDialog")
        assert split.property("visible") and b.selectedSection == 0
        QMetaObject.invokeMethod(split, "reject")
        QTest.qWait(250)
        assert len(e.plan.sections) == 3

        # 3. the Menu key and Shift+F10 open the open chapter's menu; not while typing a name
        b.selectSection(0)
        QTest.keyClick(win, Qt.Key.Key_Menu)
        QTest.qWait(80)
        assert _opened(chapter_menu)
        QTest.keyClick(win, Qt.Key.Key_Escape)
        QTest.qWait(250)
        assert not _opened(chapter_menu)
        QTest.keyClick(win, Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
        QTest.qWait(80)
        assert _opened(chapter_menu)
        QTest.keyClick(win, Qt.Key.Key_Escape)
        QTest.qWait(250)
        title.forceActiveFocus()
        QTest.qWait(30)
        QTest.keyClick(win, Qt.Key.Key_Menu)
        QTest.qWait(80)
        assert not _opened(chapter_menu)
        QTest.keyClick(win, Qt.Key.Key_Escape)
        QTest.qWait(50)

        # 4. a part's own menu acts on that part (rows are sorted by page; the list is not)
        _parts(e)
        b._refresh_plan()
        QTest.qWait(80)
        rows = _rows(win.findChild(QObject, "planList"), "sectionRow_")
        rows["sectionRow_0"].setProperty("open", True)
        QTest.qWait(80)
        line = _find(rows["sectionRow_0"], "partLine_2")       # "Examples", 2nd row on screen
        assert line is not None
        _click(win, line)
        part_menu = win.findChild(QObject, "partMenu")
        assert _opened(part_menu) and part_menu.property("k") == 2
        _press(win.findChild(QObject, "partMenuDrop"))
        assert [x.title for x in e.plan.sections[0].subsections] == ["Exercises", "MCQs"]
        assert not _opened(chapter_menu)                                    # the row's own menu stayed shut
        b.undoEdit()

        # 5. the page picture: right-click the chapter's first page, turn it right
        b.selectSection(1)
        b.setPagePanelOpen(True)
        QTest.qWait(120)
        pic = win.findChild(QObject, "startPageFieldPicture")
        start = e.plan.sections[1].start_page
        b.selectPage(e.plan.sections[1].end_page)                          # another page is the current one
        _click(win, pic)
        page_menu = pic.findChild(QObject, "pageMenu")
        assert _opened(page_menu) and b.currentPage == start
        assert not pic.findChild(QObject, "pageMenuNewChapter").property("enabled")   # its own first page
        _press(pic.findChild(QObject, "pageMenuTurnRight"))
        assert b.pageTurns == {str(start): 90}
        b.undoEdit()
        end_pic = win.findChild(QObject, "endPageFieldPicture")
        _click(win, end_pic)
        menu = end_pic.findChild(QObject, "pageMenu")
        assert menu.findChild(QObject, "pageMenuNewChapter").property("enabled")
        n = len(e.plan.sections)
        _press(menu.findChild(QObject, "pageMenuNewChapter"))
        assert len(e.plan.sections) == n + 1 and e.plan.sections[2].start_page == e.plan.sections[1].end_page + 1
        b.undoEdit()
        assert len(e.plan.sections) == n

        # 6. Needs you: a page in doubt, right-click its row, take the suggestion
        e.page_doubts = [NeedsYou(7, "Page is sideways; it probably needs a quarter turn clockwise.",
                                  suggested=PageFix(7, FixKind.ROTATE, 90, "Turned a quarter turn clockwise", False))]
        b._refresh_plan()
        QTest.keyClick(win, Qt.Key.Key_3, Qt.KeyboardModifier.ControlModifier)   # Needs you (2.10: Ctrl+3)
        QTest.qWait(200)
        area = win.findChild(QObject, "needsPanel")
        assert _find(area, "needCard_1") is None
        _click(win, _find(_find(area, "needCard_0"), "needCardPicture"))
        other = win.findChild(QObject, "otherNeedMenu")
        assert _opened(other)
        _press(win.findChild(QObject, "needMenuTake"))
        assert b.pageTurns == {"7": 90} and e.page_doubts == []

        # 7. "Show in All pages" from a page picture: the grid, that page picked
        QTest.keyClick(win, Qt.Key.Key_1, Qt.KeyboardModifier.ControlModifier)
        QTest.qWait(120)
        b.selectSection(2)
        QTest.qWait(80)
        _click(win, win.findChild(QObject, "startPageFieldPicture"))
        _press(win.findChild(QObject, "startPageFieldPicture").findChild(QObject, "pageMenuAllPages"))
        assert win.property("view") == 6 and list(b.pickedPages) == [e.plan.sections[2].start_page]
        # and back: "Show its chapter" from the grid's own menu
        grid_menu = win.findChild(QObject, "pageGridMenu")
        QTest.keyClick(win, Qt.Key.Key_Menu)
        QTest.qWait(80)
        assert _opened(grid_menu)
        _press(win.findChild(QObject, "gridMenuChapter"))
        assert win.property("view") == 0 and b.selectedSection == 2

        # 8. nothing open in Chapters: the Menu key opens the book's own menu (was parked)
        b.selectSection(-1)
        QTest.qWait(50)
        QTest.keyClick(win, Qt.Key.Key_Menu)
        QTest.qWait(80)
        book = _find(win.findChild(QObject, "bookList"), "sideBook")
        assert _opened(book.findChild(QObject, "bookMenu"))
        QTest.keyClick(win, Qt.Key.Key_Escape)
        QTest.qWait(250)
        assert problems == [], problems
    finally:
        qInstallMessageHandler(None)
        engine.deleteLater()
