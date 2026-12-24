"""Smoke test of the Split+ 2.0 main window: loads off-screen in demo mode (mock data), no QML errors."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtCore import QObject, Qt, QtMsgType, QUrl, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import Certainty  # noqa: E402
from splitplus.ui.app import create_app, create_engine  # noqa: E402


@pytest.fixture(scope="module")
def ui():
    problems: list[str] = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)

    qInstallMessageHandler(handler)
    app = create_app(["test"])
    engine, backend = create_engine(app, demo=True)
    roots = engine.rootObjects()
    assert roots, "Main.qml did not load: " + "; ".join(problems)
    QTest.qWait(300)
    yield roots[0], backend, problems
    backend.shutdown()
    qInstallMessageHandler(None)


def test_loads_without_qml_warnings(ui):
    win, backend, problems = ui
    backend.selectBook(0)
    backend.selectSection(6)
    backend.selectBook(1)
    backend.selectBook(2)
    backend.selectBook(0)
    QTest.qWait(300)
    assert problems == []


def test_left_panel_ribbon_and_places_exist(ui):
    win, *_ = ui
    for name in ("sidebar", "bookList", "navPlan", "navCheck", "navHistory", "checkTabs",
                 "ribbon", "exportButton", "planPanel", "needsPanel", "fixedPanel", "rescanView", "historyView",
                 "navByChapter", "chaptersView", "chaptersGroupList"):
        assert win.findChild(QObject, name) is not None, name


def test_needs_you_count_matches_check_sections(ui):
    from tests.test_menus import _find
    win, backend, _ = ui
    for i, entry in enumerate(backend._entries):
        backend.selectBook(i)
        QTest.qWait(50)
        if not entry.has_plan:
            continue
        expected = (sum(1 for s in entry.plan.sections if s.certainty == Certainty.CHECK)
                    + len(entry.page_doubts))          # guessed parts: asked only when parts are files
        assert backend.needsCount == expected
        assert len([k for k in range(expected + 3) if _find(win.findChild(QObject, "needsPanel"), f"needCard_{k}")]) == expected
    backend.selectBook(0)
    assert backend.needsCount == 3  # two unsure chapter starts, one doubtful page (its 2 guessed parts: not asked)
    kinds = [r["kind"] for r in backend._needs.rows]
    assert kinds == ["section", "section", "page"]
    backend.setSubsectionFiles(True)
    assert [r["kind"] for r in backend._needs.rows] == ["section", "section", "part", "part", "page"]
    backend.setSubsectionFiles(False)


def test_nudging_a_boundary_keeps_the_plan_valid(ui):
    _, backend, _ = ui
    backend.selectBook(0)
    backend.selectSection(3)
    secs = backend._entry().plan.sections
    start, prev_end = secs[3].start_page, secs[2].end_page
    backend.nudgeStart(-1)
    assert secs[3].start_page == start - 1 and secs[2].end_page == prev_end - 1
    assert backend._entry().plan.check() == []
    backend.nudgeStart(1)
    assert secs[3].start_page == start


def test_undo_fix_and_looks_right(ui):
    _, backend, _ = ui
    backend.selectBook(0)
    n = backend.fixedCount
    backend.undoFix(0)
    assert backend.fixedCount == n - 1
    backend.undoFix(0)
    assert backend.fixedCount == n
    backend.selectSection(6)
    backend.markLooksRight()
    assert backend.needsCount == 2


# ---------------------------------------------------------------- ribbon and left panel

TABS = ("home", "chapters", "pages", "output", "help")


def find_item(item, name):
    """An item by objectName in the visual tree (Repeater-made items are not QObject children)."""
    for c in item.childItems():
        if c.objectName() == name:
            return c
        hit = find_item(c, name)
        if hit is not None:
            return hit
    return None


def test_ribbon_has_its_five_tabs(ui):
    win, backend, _ = ui
    ribbon = win.findChild(QObject, "ribbon")
    for i, key in enumerate(TABS):
        assert find_item(win.contentItem(), "tab_" + key) is not None, key
        assert win.findChild(QObject, "pane_" + key) is not None, key
        ribbon.setProperty("current", i)
        QTest.qWait(30)
    ribbon.setProperty("current", 0)
    backend.selectBook(1)                          # a sample-paper book: the tab says so
    QTest.qWait(30)
    assert find_item(win.contentItem(), "tab_chapters").property("text") == "Papers"
    backend.selectBook(0)
    QTest.qWait(30)
    assert find_item(win.contentItem(), "tab_chapters").property("text") == "Chapters"


def test_key_tips_alt_letter_escape(ui):
    win, backend, problems = ui
    tips, ribbon = backend.key_tips, win.findChild(QObject, "ribbon")
    backend.selectBook(0)
    win.setProperty("view", 0)
    ribbon.setProperty("current", 0)
    QTest.keyClick(win, Qt.Key.Key_Alt)            # a lone Alt shows the tab letters
    assert tips.level == 1
    QTest.keyClick(win, Qt.Key.Key_Alt)            # and again puts them away
    assert tips.level == 0
    QTest.keyClick(win, Qt.Key.Key_Alt)
    QTest.keyClick(win, Qt.Key.Key_O)              # O: the Output tab, with its own letters
    assert ribbon.property("current") == 3 and tips.level == 2
    QTest.keyClick(win, Qt.Key.Key_Escape)         # Esc steps back a level at a time
    assert tips.level == 1
    QTest.keyClick(win, Qt.Key.Key_Escape)
    assert tips.level == 0
    QTest.keyClick(win, Qt.Key.Key_Alt)
    QTest.keyClick(win, Qt.Key.Key_P)              # P: the Pages tab (2.9.3: Home's "Next in Needs you" left the
    assert ribbon.property("current") == 2 and tips.level == 2     # ribbon; F8 does it, see test_ribbon_tidy)
    QTest.keyClick(win, Qt.Key.Key_Escape)
    QTest.keyClick(win, Qt.Key.Key_Escape)
    ribbon.setProperty("current", 0)
    win.setProperty("view", 0)
    QTest.qWait(50)
    assert problems == []


def test_ctrl_f1_and_ctrl_b_fold_and_unfold(ui):
    win, backend, _ = ui
    QTest.keyClick(win, Qt.Key.Key_F1, Qt.KeyboardModifier.ControlModifier)
    assert backend.ribbonCollapsed
    QTest.keyClick(win, Qt.Key.Key_F1, Qt.KeyboardModifier.ControlModifier)
    assert not backend.ribbonCollapsed
    QTest.keyClick(win, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
    assert backend.sidebarFolded
    QTest.keyClick(win, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier)
    assert not backend.sidebarFolded


def test_left_panel_counters_equal_the_model(ui):
    win, backend, _ = ui
    for i, entry in enumerate(backend._entries):
        backend.selectBook(i)
        QTest.qWait(30)
        assert win.findChild(QObject, "navCheck").property("count") == backend.needsCount   # one Check place (2.10)
        assert win.findChild(QObject, "navHistory").property("count") == backend.history.property("count")
        fixed = win.findChild(QObject, "fixedList")
        assert fixed.property("count") == backend.fixCount
    backend.selectBook(0)
    assert backend.history.property("count") == 3   # the demo's three past splits


def test_books_are_grouped_by_class_and_type(ui):
    _, backend, _ = ui
    groups = [backend._books.rows[i]["group"] for i in range(backend._books.rowCount())]
    assert groups == ["11A · Question bank", "12A · Sample papers", "12A · Textbook", "12E · Textbook",
                      "Other books"]


def test_chapters_show_their_parts_with_kind_and_pages(ui):
    _, backend, _ = ui
    backend.selectBook(0)
    rows = backend._sections.rows
    parts = rows[1]["subsections"]                       # chapter 1: pp. 13-32
    assert rows[1]["subCount"] == len(parts) == 5
    assert [p["kind"] for p in parts] == ["Theory", "Revision", "Objective questions", "Exercises", "Answers"]
    assert parts[0]["rangeText"] == "pp. 13–23" and parts[-1]["rangeText"] == "pp. 31–32"
    assert parts[2]["title"] == "MCQs" and parts[2]["long"] == "Multiple Choice Questions" and not parts[2]["check"]
    assert rows[3]["subsections"][2]["check"]            # chapter 3: the doubtful MCQs start


def test_rescan_list_shows_pages_printed_numbers_and_problems(ui, tmp_path):
    win, backend, _ = ui
    backend.selectBook(0)
    QTest.qWait(50)
    rows = backend._rescan.rows
    assert len(rows) == 7 == backend.rescanCount         # 2.10: the demo shows a wrong-order row too
    assert rows[2] == {"row": 2, "page": 143, "printed": "131-132", "why": "Printed pages 131-132 are missing",
                       "where": "",   # "where" is only filled for a book joined from parts
                       "kind": "missing", "fixText": "Insert rescanned page…", "done": ""}
    assert win.findChild(QObject, "rescanList").property("count") == 7
    out = backend.exportRescanList(QUrl.fromLocalFile(str(tmp_path / "list.csv")))
    text = (tmp_path / "list.csv").read_text(encoding="utf-8-sig")
    assert out.endswith("list.csv") and text.splitlines()[0] == "PDF page,Printed page,Problem"
    assert "143,131-132,Printed pages 131-132 are missing" in text
    backend.selectBook(1)                                  # no report for this one: nothing to save
    assert backend.rescanCount == 0 and backend.exportRescanList(QUrl.fromLocalFile(str(tmp_path / "x.csv"))) == ""
    assert not (tmp_path / "x.csv").exists()
    backend.selectBook(0)


def test_a_doubtful_part_can_be_confirmed_or_dropped_from_needs_you(ui):
    _, backend, _ = ui
    backend.selectBook(0)
    backend.setSubsectionFiles(True)          # parts as files of their own: guessed ones are asked
    n = backend.needsCount
    first = next(i for i, r in enumerate(backend._needs.rows) if r["kind"] == "part")
    backend.selectNeed(first)
    assert backend.needKind == "part" and "Multiple Choice" in backend.needTitle
    backend.acceptDoubtHere()                              # "Looks right"
    assert backend.needsCount == n - 1
    again = next(i for i, r in enumerate(backend._needs.rows) if r["kind"] == "part")
    sec = backend._needs.rows[again]["sectionIndex"]
    parts_before = len(backend._entry().plan.sections[sec].subsections)
    backend.selectNeed(again)
    backend.dismissDoubtHere()                             # "Not a separate part"
    assert backend.needsCount == n - 2
    assert len(backend._entry().plan.sections[sec].subsections) == parts_before - 1
    backend.setSubsectionFiles(False)


def test_chapters_of_a_book_with_parts_sit_under_part_headers(ui):
    win, backend, _ = ui
    names = [e.name for e in backend._entries]
    backend.selectBook(names.index("12E_WB_TB_JKL_2025-26"))
    QTest.qWait(50)
    rows = backend._sections.rows
    heads = [(r["index"], r["partHeader"]) for r in rows if r["partHeader"]]
    assert heads == [(1, "Part A: Statistics for Economics"), (7, "Part B: Indian Economic Development")]
    assert backend.sectionCount == len(rows) == 12              # headers are not rows, so not files
    assert win.findChild(QObject, "planList").property("count") == 12
    backend.selectBook(0)                                        # a book without Parts: no headers at all
    assert all(r["partHeader"] == "" for r in backend._sections.rows)


def test_about_shows_agpl_notice_and_source_link(ui):
    """AGPL 5(d): the About box carries the copyright, the licence, NO WARRANTY and the source link."""
    from PySide6.QtCore import QMetaObject
    from splitplus import appinfo
    win, backend, problems = ui
    dlg = win.findChild(QObject, "aboutDialog")
    assert dlg is not None
    QMetaObject.invokeMethod(dlg, "open")
    QTest.qWait(200)
    legal = win.findChild(QObject, "aboutLegal")
    assert legal is not None and legal.property("visible")
    text = legal.property("text")
    for must in ("Affero General Public License 3.0", "NO WARRANTY", "LICENSE.txt",
                 "THIRD-PARTY-LICENCES.txt", appinfo.SOURCE_URL, appinfo.PUBLISHER):
        assert must in text, must
    QMetaObject.invokeMethod(dlg, "close")
    QTest.qWait(100)
    assert problems == []


# ---------------------------------------------------------------- correcting (8 Dec 2026)

def _shown(item, name):
    """The VISIBLE item of that name (the plan and Needs you each have a detail panel)."""
    if item.objectName() == name and item.isVisible():
        return item
    for c in item.childItems():
        hit = _shown(c, name)
        if hit is not None:
            return hit
    return None


def test_rename_and_move_by_typing_in_the_detail_panel_and_ctrl_z(ui):
    win, backend, problems = ui
    backend.selectBook(0)
    win.setProperty("view", 0)
    backend.selectSection(3)
    QTest.qWait(150)
    title = _shown(win.contentItem(), "sectionTitleField")
    number = _shown(win.contentItem(), "sectionNumberField")
    start = _shown(win.contentItem(), "startPageField")
    assert title is not None and number is not None and start is not None
    old_title, old_start = backend.sectionTitle, backend.firstPage
    assert title.property("text") == old_title and start.property("text") == str(old_start)

    QTest.keyClick(win, Qt.Key.Key_F2)                       # F2: the name box takes the keys
    QTest.qWait(50)
    assert title.hasActiveFocus()
    title.setProperty("text", "Journal Entries")
    QTest.keyClick(win, Qt.Key.Key_Return)
    QTest.qWait(50)
    assert backend.sectionTitle == "Journal Entries" and backend._sections.rows[3]["title"] == "Journal Entries"
    assert not title.hasActiveFocus()

    start.forceActiveFocus()
    start.setProperty("text", str(old_start - 1))
    QTest.keyClick(win, Qt.Key.Key_Return)
    QTest.qWait(50)
    assert backend.firstPage == old_start - 1 and start.property("text") == str(old_start - 1)

    assert win.findChild(QObject, "toast").property("visible")   # a notice is up: keys must still work
    QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)   # undo the move
    QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)   # undo the name
    QTest.qWait(50)
    assert backend.firstPage == old_start and backend.sectionTitle == old_title
    assert title.property("text") == old_title and start.property("text") == str(old_start)
    assert problems == []

