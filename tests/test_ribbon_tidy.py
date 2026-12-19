"""2.9.3 "C: ribbon tidy": ribbon buttons that repeated a button, menu entry or key right
beside them are gone; every action is still reachable another way. Off-screen.
Removed: Home > Stop, Remove, Next in Needs you, Open output folder; Pages > All pages;
Help > Dark/Light look. Kept on purpose: Cancel export, Check for updates, Install update
(each has only ONE other way). The Size cap combo moved to "Quality and size"."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QMetaObject, QObject, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tests.test_menus import _find  # noqa: E402
from tests.test_step_bar import _bar, _tab, window  # noqa: E402,F401
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: E402,F401

REMOVED = ("ribbonStop", "ribbonRemove", "ribbonNextDoubt", "ribbonOpenOutput", "ribbonAllPages", "ribbonDark")
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


def _visible_buttons(item, out):
    for c in item.childItems():
        if c.property("keyTip") and c.property("glyph") is not None and c.isVisible():
            out.append(c.objectName())
        else:
            _visible_buttons(c, out)
    return out


def test_the_repeating_buttons_are_gone(window):
    win, b, e = window
    for name in REMOVED:
        assert win.findChild(QObject, name) is None, name
    for kept in ("ribbonCancelExport", "ribbonCheckUpdates", "ribbonInstallUpdate", "ribbonReanalyse",
                 "ribbonReview", "exportButton", "ribbonExportAll"):
        assert win.findChild(QObject, kept) is not None, kept


def test_home_has_at_most_ten_buttons(window):
    win, b, e = window
    _tab(win, 0)
    names = _visible_buttons(win.findChild(QObject, "pane_home"), [])
    assert 0 < len(names) <= 10, names


def test_open_output_folder_is_still_on_the_output_tab_and_the_step_bar_menu(window, tmp_path):
    win, b, e = window
    b._last_export_dir = str(tmp_path)
    _tab(win, 3)
    btn = win.findChild(QObject, "ribbonOpenOutput2")
    assert btn is not None
    QMetaObject.invokeMethod(btn, "click")
    QTest.qWait(100)
    assert b.opened_folders == [str(tmp_path)]
    menu = win.findChild(QObject, "stepMenu")            # the step bar's right-click menu holds the other entry
    texts = [o.property("text") for o in menu.findChildren(QObject) if o.property("text")]
    assert "Open output folder" in texts, texts


def test_the_keys_that_replaced_the_buttons_work(window):
    win, b, e = window
    win.setProperty("view", 0)
    QTest.keyClick(win, Qt.Key.Key_F8)                   # was Home > Next in Needs you
    QTest.qWait(100)
    assert win.property("view") == 1
    QTest.keyClick(win, Qt.Key.Key_2, CTRL)              # was Pages > All pages (2.10: Ctrl+2)
    QTest.qWait(100)
    assert win.property("view") == 6
    before = b.darkLook
    QTest.keyClick(win, Qt.Key.Key_L, CTRL | SHIFT)      # was Help > Dark / Light look
    QTest.qWait(100)
    assert b.darkLook != before
    switch = win.findChild(QObject, "themeSwitch")       # the visible switch at the tab row
    QMetaObject.invokeMethod(switch, "click")
    QTest.qWait(100)
    assert b.darkLook == before
    assert b.hasBook
    asked = []
    b.removeAsked.connect(lambda *a: asked.append(a))
    QTest.keyClick(win, Qt.Key.Key_W, CTRL)              # was Home > Remove
    QTest.qWait(150)
    assert asked or not b.hasBook                        # the key asked first, or took the book off the list


def test_stop_and_all_pages_have_their_other_buttons(window):
    win, b, e = window
    assert win.findChild(QObject, "cancelAnalysisButton") is not None      # was Home > Stop
    assert _find(win.contentItem(), "removeBookButton") is not None or win.findChild(QObject, "bookMenuRemove")
    # (the sidebar's x on a book, its right-click menu and Ctrl+W are Home > Remove's other ways)
    assert win.findChild(QObject, "stepQuestions") is not None             # Needs you: n, was Next in Needs you


def test_the_size_cap_sits_with_the_compression(window):
    win, b, e = window
    files = win.findChild(QObject, "pane_output")
    cap = _find(files, "sizeCap")
    comp = _find(files, "compression")
    assert cap is not None and comp is not None
    assert cap.parent() == comp.parent()                 # one group, "Quality and size"
    assert _find(files, "subsectionFilesCheck") is None   # "Files" is under More since 19 Dec 2026


# ---------------------------------------------------------------- 19 Dec 2026: one name, one place

GONE = {"ribbonStartEarlier": "chapterMenuStartEarlier", "ribbonStartLater": "chapterMenuStartLater",
        "ribbonEndEarlier": "chapterMenuEndEarlier", "ribbonEndLater": "chapterMenuEndLater",
        "ribbonLooksRight": "chapterMenuLooksRight", "ribbonInclude": "chapterMenuLeaveOut",
        "ribbonRename": "chapterMenuRename", "ribbonJoinBefore": "chapterMenuJoinBefore"}


def test_the_chapters_tab_has_five_buttons_and_the_rest_are_on_right_click(window):
    win, b, e = window
    _tab(win, 1)
    names = _visible_buttons(win.findChild(QObject, "pane_chapters"), [])
    assert sorted(names) == ["ribbonChapterTable", "ribbonJoin", "ribbonPartsPlan", "ribbonReviewChapter",
                             "ribbonSplit"]
    for gone, menu in GONE.items():
        assert win.findChild(QObject, gone) is None and win.findChild(QObject, menu) is not None, gone
    for name in ("looksRightButton", "joinBeforeButton", "sectionTitleField", "sectionNumberField"):
        assert _find(win.contentItem(), name) is not None, name          # and in the panel beside the list


def test_the_keys_of_the_buttons_that_left_the_chapters_tab_still_work(window):
    win, b, e = window
    win.setProperty("view", 0)
    b.selectSection(1)
    at = e.plan.sections[1].start_page
    QTest.keyClick(win, Qt.Key.Key_Right, CTRL)
    assert e.plan.sections[1].start_page == at + 1
    QTest.keyClick(win, Qt.Key.Key_Z, CTRL)
    assert e.plan.sections[1].start_page == at
    QTest.keyClick(win, Qt.Key.Key_Down, CTRL)
    assert b.selectedSection == 2
    QTest.keyClick(win, Qt.Key.Key_Up, CTRL)
    assert b.selectedSection == 1


def test_review_has_one_name_wherever_it_opens_from(window):
    win, b, e = window
    for name in ("ribbonReview", "ribbonReviewChapter", "chapterMenuPartsEditor"):
        assert win.findChild(QObject, name).property("text") == "Review", name
    assert win.findChild(QObject, "ribbonPartsPlan").property("text") == "Parts for the whole book"
    assert win.findChild(QObject, "reviewMenuPartsPlan").property("text").rstrip("…") == "Parts for the whole book"
    b.selectSection(1)
    QMetaObject.invokeMethod(win.findChild(QObject, "ribbonReviewChapter"), "click")
    QTest.qWait(200)
    assert b.partsEditor.isOpen
    b.partsEditor.close()


# ---------------------------------------------------------------- 19 Dec 2026: the Pages tab and the chapter menu in order

def _menu_names(win, name):
    """The entries of an open right-click menu, top to bottom, its lines as "-"."""
    rows = [it for it in win.findChild(QObject, name).property("contentItem").property("contentItem").childItems()
            if it.isVisible() and it.height() > 0]
    return [it.objectName() or "-" for it in sorted(rows, key=lambda it: it.y())]


def test_the_pages_tab_holds_every_page_job_in_working_order(window):
    win, b, e = window
    _tab(win, 2)
    names = _visible_buttons(win.findChild(QObject, "pane_pages"), [])
    assert names == ["ribbonTurnRight", "ribbonTurnLeft", "ribbonTurn180", "ribbonMoveEarlier", "ribbonMoveLater",
                     "ribbonLeaveOut", "ribbonKeep", "ribbonStraighten", "ribbonReplacePage", "ribbonInsertPage",
                     "ribbonTakeOff"]
    for gone in ("ribbonUndoFix", "ribbonTakeSuggestion", "ribbonLeaveAsIs"):
        assert win.findChild(QObject, gone) is None, gone


def test_the_pages_tab_comes_with_all_pages_and_goes_with_it(window):
    win, b, e = window
    ribbon = win.findChild(QObject, "ribbon")
    _tab(win, 1)
    win.setProperty("view", 6)
    QTest.qWait(50)
    assert ribbon.property("current") == 2
    win.setProperty("view", 0)
    QTest.qWait(50)
    assert ribbon.property("current") == 1
    win.setProperty("view", 6)
    _tab(win, 3)                                        # he went to Output meanwhile: leaving changes nothing
    win.setProperty("view", 0)
    QTest.qWait(50)
    assert ribbon.property("current") == 3


def test_the_pages_tabs_buttons_do_what_the_menu_does(window):
    win, b, e = window
    win.setProperty("view", 6)
    _tab(win, 2)
    ed = e.plan.page_edits

    def press(name):
        button = win.findChild(QObject, name)
        assert button.property("enabled"), name
        button.clicked.emit()
        QTest.qWait(30)
    b.pickPage(6, False, False)
    press("ribbonMoveLater")
    assert e.plan.page_edits.orders
    b.undoEdit()
    press("ribbonMoveEarlier")
    assert e.plan.page_edits.orders
    b.undoEdit()
    assert e.plan.page_edits.empty
    b.pickPage(6, False, False)
    b.pickPage(7, False, True)
    press("ribbonLeaveOut")                             # every picked page, as the right-click does
    out = {f.page for f in e.plan.fixes if f.kind.value == "drop_blank" and f.applied}
    assert {6, 7} <= out
    press("ribbonKeep")
    assert not {6, 7} & {f.page for f in e.plan.fixes if f.kind.value == "drop_blank" and f.applied}
    b.pickPage(6, False, False)
    press("ribbonStraighten")
    dialog = win.findChild(QObject, "straightenDialog")
    assert dialog.property("visible") and dialog.property("page") == 6
    dialog.close()
    QTest.qWait(200)
    for name, insert in (("ribbonReplacePage", False), ("ribbonInsertPage", True)):
        press(name)
        picker = win.findChild(QObject, "gridRescanPicker")
        assert picker.property("visible") and picker.property("insert") is insert
        picker.close()
        QTest.qWait(50)


def test_the_chapter_menu_is_in_order_and_lacks_nothing(window):
    win, b, e = window
    win.resize(1266, 900)
    b.selectSection(1)
    b.renameSection("Changed", "2")
    b.undoEdit()
    QMetaObject.invokeMethod(win.findChild(QObject, "chapterMenu"), "open")
    QTest.qWait(200)
    names = _menu_names(win, "chapterMenu")
    want = ["chapterMenuPartsEditor", "chapterMenuRename", "chapterMenuLooksRight", "-",
            "chapterMenuStartEarlier", "chapterMenuStartLater", "chapterMenuEndEarlier", "chapterMenuEndLater", "-",
            "chapterMenuSplit", "chapterMenuJoinNext", "chapterMenuJoinBefore", "chapterMenuTable", "-",
            "chapterMenuParts", "chapterMenuWhole", "chapterMenuLeaveOut", "-", "chapterMenuUndo", "menuRedo"]
    assert names == want
