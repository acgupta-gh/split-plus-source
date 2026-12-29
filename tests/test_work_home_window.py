"""The new screens with no book in front, All pages and Bad pages, joined to the window (29 Dec 2026): how he gets
there and back, that one question is asked once, and that a key never reaches what is not on the screen. The real
app, off-screen, a made-up book (the window of test_work_window)."""
import pytest
from PySide6.QtCore import QMetaObject, QObject, QUrl
from PySide6.QtTest import QTest

from splitplus.quality.book import RescanItem
from tests.test_page_fix_ui import _rescan
from tests.test_ui_wiring import TITLES, make_book, wait_until
from tests.test_work_places import panel, shot, steps, view
from tests.test_work_window import (CTRL, K, NONE, SHIFT, Window, _clean, _front, _plan, problems, r,  # noqa: F401
                                    real_window)
from tests.test_work_window_review import opened


def home(x):
    return x.b.workHome.property("state")


def up(x, name):
    o = x.win.findChild(QObject, name)
    return o is not None and bool(o.property("visible"))


@pytest.fixture
def e(tmp_path, problems, monkeypatch):  # noqa: F811
    """A window of its own with no book in it."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    problems.clear()
    w = Window(tmp_path)
    w.win.setProperty("newScreen", True)
    QTest.qWait(80)
    yield w
    _clean(w, problems)
    w.shut()


# ---------------------------------------------------------------- no book, a folder, a book being read

def test_from_nothing_to_the_first_chapter(e):
    assert e.win.property("workOn") and home(e) == "empty" and e.shows("workHome") and not e.shows("oldScreens")
    assert e.drawn("workBookName").property("text") == "Split+"
    for name in ("workBarTable", "workAllPages", "workAllParts", "workExport", "workUndo", "workList", "workLarge"):
        assert not e.shows(name), name
    shot(e, "home_empty")
    for key, mod in [(K.Key_G, NONE), (K.Key_Tab, NONE), (K.Key_W, NONE), (K.Key_B, NONE), (K.Key_Z, CTRL), (K.Key_L, NONE),
                     (K.Key_F8, NONE), (K.Key_F9, NONE), (K.Key_3, CTRL), (K.Key_7, CTRL), (K.Key_E, CTRL)]:
        e.key(key, mod)
        assert panel(e) == "" and home(e) == "empty", key
    e.add()
    assert home(e) == "" and not e.shows("workHome") and e.shows("workBarTable") and e.has_keys()
    assert e.drawn("workBookName").property("text") != "Split+"
    e.key(K.Key_Tab)
    assert panel(e) == "table"


def test_a_folder_lies_over_the_book_and_esc_gives_it_back(e, tmp_path):
    e.add()
    front = _front(e)["key"]
    folder = tmp_path / "books"
    folder.mkdir()
    for n in ("one", "two"):
        make_book(folder / f"{n}.pdf", [n + " a", n + " b"], 3)
    e.b.scanFolder(QUrl.fromLocalFile(str(folder)))
    assert wait_until(lambda: e.b.folderScan.property("state") == "done", 20)
    QTest.qWait(60)
    assert home(e) == "folder" and e.shows("workFolder") and not e.shows("workList") and not up(e, "folderScanDialog")
    shot(e, "home_folder")
    e.key(K.Key_L)
    e.key(K.Key_Delete)
    e.key(K.Key_Escape)
    assert home(e) == "" and _front(e)["key"] == front and len(e.b._entries) == 1 and e.has_keys()
    e.b.scanFolder(QUrl.fromLocalFile(str(folder)))
    assert wait_until(lambda: e.b.folderScan.property("state") == "done", 20)
    QTest.qWait(400)
    e.key(K.Key_Return)
    assert wait_until(lambda: len(e.b._entries) == 3, 10)


def test_the_book_list_asks_once_and_takes_a_book_off(e):
    e.add()
    e.b.selectSection(1)
    e.b.renameSection("Goodwill", "2")
    e.click(e.drawn("workBook"))
    assert up(e, "workBooks")
    shot(e, "books")
    e.key(K.Key_L)                                        # nothing of the screen under it
    assert all(s.included for s in e.e.plan.sections)
    e.key(K.Key_Escape)
    assert not up(e, "workBooks") and e.has_keys()
    e.key(K.Key_W, CTRL)
    QTest.qWait(60)
    assert up(e, "workRemoveBox") and not up(e, "removeDialog")
    QTest.qWait(320)
    e.key(K.Key_Return)                                   # Enter keeps it
    QTest.qWait(40)
    assert not up(e, "workRemoveBox") and len(e.b._entries) == 1
    e.key(K.Key_F5)
    QTest.qWait(60)
    assert up(e, "workAgainBox") and not up(e, "reanalyseDialog")
    e.key(K.Key_Escape)
    QTest.qWait(40)
    e.b.removeBook(0)
    QTest.qWait(40)
    assert home(e) == "empty" and e.shows("workHome")


def test_a_place_closes_when_the_book_goes_and_settings_stay(e):
    e.add()
    for key, name in ((K.Key_G, "pages"), (K.Key_B, "bad"), (K.Key_Tab, "table")):
        e.key(key)
        assert panel(e) == name
        e.b.removeBook(0)
        QTest.qWait(40)
        assert panel(e) == "" and e.shows("workHome"), name
        e.add()
        e.has_keys()
    e.b.removeBook(0)
    e.click(e.drawn("workBarMore"))
    e.click(e.drawn("workEntry_output", e.get("workBarMenu").property("contentItem")))
    QTest.qWait(40)
    assert panel(e) == "settings" and not e.shows("workHome")
    e.key(K.Key_Escape)
    assert panel(e) == "" and e.shows("workHome")


def test_a_file_that_is_no_book_and_f12_over_and_back(e, tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.4 nothing")
    e.b.add_paths([bad])
    assert wait_until(lambda: home(e) in ("failed", "empty"), 20)
    shot(e, "home_failed")
    e.key(K.Key_F12)
    assert e.win.property("workOn") is False and e.shows("oldScreens"), (home(e), e.win.property("dialogOpen"), e.said)
    e.key(K.Key_F12)
    assert e.win.property("workOn") is True and e.shows("workHome")


# ---------------------------------------------------------------- All pages

def test_all_pages_a_page_by_its_number_and_its_chapter(r):  # noqa: F811
    s = opened(r, TITLES[1])
    r.key(K.Key_G)
    shot(r, "pages")
    assert panel(r) == "pages" and r.b.property("currentPage") == s.start_page and r.shows("workList")
    for d in (K.Key_1, K.Key_4):
        r.key(d)
    r.key(K.Key_Return)
    assert r.b.property("currentPage") == 14 and panel(r) == "pages"
    r.key(K.Key_Return)                                   # opens its chapter
    assert panel(r) == "" and _front(r)["page"] == 13 and r.has_keys()


def test_a_turn_of_several_pages_is_one_step_and_undo_stays_in_the_place(r):  # noqa: F811
    r.key(K.Key_G)
    n = steps(r)
    r.key(K.Key_Home)
    r.key(K.Key_Right, SHIFT)
    r.key(K.Key_Right, SHIFT)
    r.key(K.Key_R)
    assert sorted(r.b.pageTurns) == ["1", "2", "3"] and steps(r) == n + 1
    r.click(r.drawn("workUndo"))
    assert dict(r.b.pageTurns) == {} and panel(r) == "pages"


def test_a_chapter_and_a_part_begun_from_all_pages(r):  # noqa: F811
    plan = _plan(r)
    r.key(K.Key_G)
    r.key(K.Key_Home)
    for _ in range(11):
        r.key(K.Key_Right)
    r.key(K.Key_P)                                        # page 12: the part is shown on the working screen, not made yet
    assert panel(r) == "" and _front(r)["kind"] == "new" and _plan(r) == plan, r.said
    r.key(K.Key_G)
    assert panel(r) == "" and r.said[-1].startswith("Place the new one")
    r.key(K.Key_Escape)
    assert _plan(r) == plan and _front(r)["kind"] != "new"
    r.key(K.Key_G)
    r.key(K.Key_Home)
    r.key(K.Key_Right)
    r.key(K.Key_Right)
    r.key(K.Key_C)                                        # page 3
    assert len(_plan(r)) == len(plan) + 1 and panel(r) == "pages"
    r.key(K.Key_Z, CTRL)
    assert _plan(r) == plan


def test_show_in_all_pages_from_a_menu_and_the_page_menu_everywhere(r):  # noqa: F811
    s = opened(r, TITLES[2])
    r.b.showInAllPages(s.start_page + 2)
    QTest.qWait(40)
    assert panel(r) == "pages" and r.b.property("currentPage") == s.start_page + 2 and r.win.property("workOn")
    r.b.showInAllPages(4)                                 # asked for again: it goes there, it does not close
    QTest.qWait(40)
    assert panel(r) == "pages" and r.b.property("currentPage") == 4
    r.key(K.Key_Menu)
    menu = r.get("workMenu")
    assert wait_until(lambda: menu.property("visible"), 5), (panel(r), r.win.activeFocusItem())
    r.click(r.drawn("workEntry_pg:right", menu.property("contentItem")))
    QTest.qWait(40)
    assert list(r.b.pageTurns) == ["4"] and panel(r) == "pages"
    r.key(K.Key_Z, CTRL)


def test_a_move_not_kept_is_let_go_and_the_page_picked_stays(r):  # noqa: F811
    s = opened(r, TITLES[1])
    r.key(K.Key_Right)
    assert _front(r)["draft"]
    r.b.showInAllPages(15)
    QTest.qWait(40)
    assert panel(r) == "pages" and r.b.property("currentPage") == 15 and s.start_page == 7
    assert "not moved" in " ".join(r.said)


# ---------------------------------------------------------------- Bad pages

@pytest.fixture
def bad(r):  # noqa: F811
    r.e.report.rescan = [RescanItem(3, "3", "Text cut off at the bottom", "scan", (3,)),
                         RescanItem(9, "9", "Pages out of order", "order", (8, 9), (9, 8))]
    r.b._refresh_plan()
    r.b.stateChanged.emit()
    QTest.qWait(40)
    return r


def test_bad_pages_put_in_order_asks_and_one_undo(bad):
    r = bad  # noqa: F811
    n = steps(r)
    r.key(K.Key_B)
    shot(r, "bad")
    assert panel(r) == "bad" and not r.shows("workList") and r.b.workPages.property("againCount") == 2
    r.key(K.Key_End)
    r.key(K.Key_Home)
    r.key(K.Key_Down)
    QTest.qWait(420)
    r.key(K.Key_Return)
    QTest.qWait(400)
    assert up(r, "workOrderBox") and steps(r) == n
    shot(r, "order")
    r.key(K.Key_Escape)
    QTest.qWait(40)
    assert not up(r, "workOrderBox") and steps(r) == n and panel(r) == "bad"
    QTest.qWait(420)
    r.key(K.Key_Return)
    QTest.qWait(400)
    r.key(K.Key_Return)
    QTest.qWait(40)
    assert steps(r) == n + 1, r.said
    r.key(K.Key_Z, CTRL)
    assert steps(r) == n and panel(r) == "bad"
    r.key(K.Key_Escape)
    assert panel(r) == "" and r.has_keys()


def test_a_rescan_goes_to_the_page_it_was_asked_for(bad, tmp_path):
    r, asked = bad, []  # noqa: F811
    r.b.workPages.pickFile.connect(lambda what, arg: asked.append((what, arg)))
    pick = next(o for o in r.win.findChildren(QObject) if o.property("what") is not None and o.property("arg") is not None)
    r.b.workVm._pick()
    r.b.workPages.askRescan(5)
    assert asked == [("replace", 5)] and pick.property("arg") == 5
    QMetaObject.invokeMethod(pick, "close")
    r.win.requestActivate()                               # (off-screen nobody gives the window its keys back)
    assert wait_until(lambda: r.win.isActive(), 5)
    r.gone()
    r.b.workPages.filePicked("replace", 5, QUrl.fromLocalFile(str(_rescan(tmp_path))))
    assert 5 in r.e.plan.page_edits.replaced
    r.key(K.Key_Z, CTRL)
    assert 5 not in r.e.plan.page_edits.replaced


def test_straighten_is_one_box_and_one_step(r):  # noqa: F811
    n = steps(r)
    r.b.straightenOpen(4)
    QTest.qWait(400)
    assert up(r, "workStraightenBox") and not up(r, "straightenDialog")
    shot(r, "straighten")
    r.key(K.Key_L)
    assert steps(r) == n
    for _ in range(5):
        r.key(K.Key_Right)
    r.key(K.Key_Return)
    QTest.qWait(40)
    assert not up(r, "workStraightenBox"), (r.said, r.win.activeFocusItem())
    assert steps(r) == n + 1 and "4" in r.b.pageTilts
    r.key(K.Key_Z, CTRL)
    assert dict(r.b.pageTilts) == {} and r.has_keys()


def test_the_lists_by_ctrl_6_and_7_and_the_way_between_the_places(bad):
    r = bad  # noqa: F811
    r.key(K.Key_7, CTRL)
    r.key(K.Key_7, CTRL)
    assert panel(r) == "bad"                              # the list, not over and back
    r.key(K.Key_6, CTRL)
    assert panel(r) == "bad"
    r.key(K.Key_G)
    assert panel(r) == "pages"
    r.key(K.Key_B)
    assert panel(r) == "bad"
    r.click(r.drawn("workBad", r.get("workBar")))
    assert panel(r) == "" and r.has_keys()
    r.b.goToPlace.emit(3)
    QTest.qWait(40)
    assert panel(r) == "bad" and r.win.property("workOn")
    r.b.goToPlace.emit(0)
    QTest.qWait(40)
    assert panel(r) == ""


def test_a_message_that_names_an_old_place_is_said_in_the_new_words(r):  # noqa: F811
    r.b.message.emit("No parts found in this book. In Review (F9) you can click where each part begins.")
    assert r.drawn("workNoticeText").property("text").endswith("Press P where each part begins.")


@pytest.mark.parametrize("size", [(1266, 689), (1100, 640)])
def test_dark_pictures(bad, size):
    r = bad  # noqa: F811
    r.win.resize(*size)
    was = r.b.property("darkLook")
    r.b.setDarkLook(True)
    try:
        for key, name in ((K.Key_G, "pages"), (K.Key_B, "bad")):
            r.key(key)
            shot(r, f"{name}_dark_{size[0]}")
            r.key(K.Key_Escape)
            r.key(K.Key_Escape)
    finally:
        r.b.setDarkLook(was)
