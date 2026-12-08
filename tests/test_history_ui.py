"""History place: search, sort, "Open the book again", "Remove from history", and the
"Recent splits" list on the empty start screen. Every file lives in tmp_path; the split
history is a temp one (never his real %LOCALAPPDATA%\\SplitPlus)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import subprocess  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QObject, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.library import Library  # noqa: E402
from splitplus.library.history import SplitRecord  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from tests.test_ui_wiring import (make_backend, make_book, own_appdata, qapp, ready,  # noqa: E402,F401
                                  wait_until)

# (file name, day of December): seven splits, so "recent" (5) leaves two out
BOOKS = [
    ("12A_WB_TB_ABC_2025-26_3.pdf", 1),
    ("11A_WB_QB_PQR_2.pdf", 2),
    ("Maths Class 11.pdf", 3),
    ("12A_WB_TB_ABC_2025-26_1.pdf", 4),
    ("Business Studies Notes.pdf", 5),
    ("11A_WB_TB_DEF_2025-26_P1.pdf", 6),
    ("Accounts Sample Papers.pdf", 7),
]


@pytest.fixture
def hist(make_backend, tmp_path):
    books = tmp_path / "books"
    out = tmp_path / "out"
    books.mkdir()
    lib = Library.open(tmp_path / "library.json")
    for name, day in BOOKS:
        folder = out / Path(name).stem
        folder.mkdir(parents=True)
        (folder / "Ch 1.pdf").write_bytes(b"%PDF-1.4 chapter")
        lib.records.append(SplitRecord(f"fp:{name}", str(books / name), str(folder),
                                       f"2026-12-0{day}T10:00:00", 3 + day))
    lib.save()
    b = make_backend(library=lib)
    said = []
    b.message.connect(said.append)
    b.said = said
    b.historyVm.refresh()
    return b, b.historyVm, lib, tmp_path


def shown(vm):
    return list(vm._model.rows)


def source_of(vm, row):
    return vm._records[row["index"]].source_path


def test_starts_newest_first_and_recent_is_the_five_newest(hist):
    b, vm, lib, _ = hist
    assert vm.count == 7 and vm.shownCount == 7
    days = [int(vm._records[r["index"]].date[8:10]) for r in shown(vm)]
    assert days == [7, 6, 5, 4, 3, 2, 1]
    recent = vm._recent.rows
    assert [Path(source_of(vm, r)).name for r in recent] == [n for n, _ in sorted(BOOKS, key=lambda x: -x[1])][:5]
    assert vm._recent.rowCount() == 5


def test_search_is_case_insensitive_and_matches_name_title_group_and_folder(hist):
    b, vm, *_ = hist
    vm.setFilter("abc")
    names = sorted(Path(source_of(vm, r)).name for r in shown(vm))
    assert names == ["12A_WB_TB_ABC_2025-26_1.pdf", "12A_WB_TB_ABC_2025-26_3.pdf"]
    assert vm.shownCount == 2 and vm.count == 7            # "2 of 7"
    vm.setFilter("TEXTBOOK  abc_2025-26_3")                 # every word must match (group + name)
    assert [Path(source_of(vm, r)).name for r in shown(vm)] == ["12A_WB_TB_ABC_2025-26_3.pdf"]
    vm.setFilter("11A")                                     # the group ("11A · Question bank" etc.)
    assert {Path(source_of(vm, r)).name for r in shown(vm)} == {"11A_WB_QB_PQR_2.pdf",
                                                              "11A_WB_TB_DEF_2025-26_P1.pdf"}
    vm.setFilter("out")                                     # the folder: all of them live under ...\out
    assert vm.shownCount == 7
    vm.setFilter("nothing like this")
    assert vm.shownCount == 0 and vm.count == 7
    vm.setFilter("")
    assert vm.shownCount == 7


def test_removing_the_second_shown_row_of_a_search_removes_that_split_only(hist):
    b, vm, lib, tmp = hist
    vm.setFilter("abc")
    rows = shown(vm)
    target = source_of(vm, rows[1])                       # newest first: the _3 book (1 Dec) is second
    assert Path(target).name == "12A_WB_TB_ABC_2025-26_3.pdf"
    folder = vm._records[rows[1]["index"]].output_folder
    assert vm.forget(rows[1]["index"]) is True
    left = [r.source_path for r in lib.records]
    assert target not in left and len(left) == 6
    # saved to disk, and the files on disk were not touched
    again = Library.open(tmp / "library.json")
    assert target not in [r.source_path for r in again.records] and len(again.records) == 6
    assert os.path.isfile(os.path.join(folder, "Ch 1.pdf"))
    # the search is kept, and the list shows what is left
    assert vm.filterText == "abc" and [Path(source_of(vm, r)).name for r in shown(vm)] == [
        "12A_WB_TB_ABC_2025-26_1.pdf"]
    assert vm.count == 6


def test_sort_by_name_and_buttons_still_act_on_their_own_row(hist):
    b, vm, *_ = hist
    vm.setSortByName(True)
    titles = [r["title"].casefold() for r in shown(vm)]
    assert titles == sorted(titles)
    assert vm.sortByName
    row = shown(vm)[0]
    vm.openFolder(row["index"])
    assert b.opened_folders == [vm._records[row["index"]].output_folder]
    assert os.path.basename(b.opened_folders[0]) == row["name"]
    vm.setSortByName(False)
    assert [int(vm._records[r["index"]].date[8:10]) for r in shown(vm)] == [7, 6, 5, 4, 3, 2, 1]


def test_open_again_with_the_pdf_gone_says_so_and_adds_nothing(hist):
    b, vm, *_ = hist
    assert vm.openBook(0) is False                          # none of the fake sources exist
    assert b.listed_paths() == []
    assert b.said and "no longer at" in b.said[-1]


def test_open_again_adds_the_book_selects_it_and_does_not_add_it_twice(hist):
    b, vm, lib, tmp = hist
    pdf = make_book(tmp / "books" / "Maths Class 11.pdf")
    i = next(k for k, r in enumerate(vm._records) if Path(r.source_path).name == "Maths Class 11.pdf")
    assert vm.openBook(i) is True
    assert [os.path.normcase(p) for p in b.listed_paths()] == [os.path.normcase(str(pdf))]
    assert b._book == 0
    (e,) = b._entries
    assert wait_until(lambda: ready(b, e))
    assert e.state.name != "HELD"                           # he asked for it: not held as "already split"
    other = make_book(tmp / "other.pdf", titles=["Ratios", "Sets", "Limits"])
    b.add_paths([other])
    b.selectBook(1)
    assert vm.openBook(i) is True                           # already listed: selected, not added again
    assert len(b.listed_paths()) == 2 and b._book == 0
    for e in b._entries:
        assert wait_until(lambda: ready(b, e))


def test_a_remove_that_cannot_be_saved_keeps_the_split(hist, monkeypatch):
    b, vm, lib, tmp = hist

    def broken():
        raise OSError("disk busy")
    monkeypatch.setattr(lib, "_save_locked", broken)
    assert vm.forget(0) is False
    assert len(lib.records) == 7 and vm.count == 7
    assert "could not be saved" in b.said[-1]


QML_CHILD = "SPLITPLUS_HISTORY_QML_CHILD"


def test_screens_in_their_own_process():
    """The window test below runs in a fresh Python: loading Main.qml here, before
    test_ui_smoke makes its app, would make Qt complain there that the style was set
    after QML had loaded (a test-order artefact, not a fault of the app)."""
    test = f"{Path(__file__).resolve()}::test_screens_load_and_show_recent_and_no_match"
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", test],
                       cwd=str(Path(__file__).resolve().parents[1]), env={**os.environ, QML_CHILD: "1"},
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0 and "1 passed" in r.stdout, r.stdout[-3000:] + r.stderr[-2000:]


@pytest.mark.skipif(not os.environ.get(QML_CHILD), reason="runs in its own process (the test above)")
def test_screens_load_and_show_recent_and_no_match(qapp, hist):
    b, vm, *_ = hist
    problems = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)
    qInstallMessageHandler(handler)
    try:
        engine, _ = create_engine(qapp, backend=b)
        win = engine.rootObjects()[0]
        QTest.qWait(200)
        recent = win.findChild(QObject, "recentSplits")
        assert recent is not None and recent.property("visible")   # no books: the start screen lists them
        assert win.findChild(QObject, "recentList").property("count") == 5
        hv = win.findChild(QObject, "historyView")
        assert hv is not None
        win.setProperty("view", 4)                          # the History place
        QTest.qWait(50)
        no_match = win.findChild(QObject, "historyNoMatch")
        assert not no_match.property("visible")
        search = win.findChild(QObject, "historySearch")
        search.setProperty("text", "nothing like this")
        QTest.qWait(50)
        assert vm.filterText == "nothing like this" and vm.shownCount == 0
        assert no_match.property("visible")
        assert not win.findChild(QObject, "historyList").property("visible")
        search.setProperty("text", "")
        QTest.qWait(50)
        assert win.findChild(QObject, "historyList").property("visible")
        win.findChild(QObject, "historySortName").clicked.emit()
        assert vm.sortByName
        QTest.qWait(100)
        assert problems == []
        engine.deleteLater()
    finally:
        qInstallMessageHandler(None)
