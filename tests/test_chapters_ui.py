"""'By chapter' wired to its real parts, off-screen: tick split books from
History, match, save his choices, copy into chapter folders, join one PDF per
chapter. Every file lives in tmp_path; the chapter map is never the real one."""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEventLoop  # noqa: E402

from splitplus.library import ChapterMaps, Library  # noqa: E402
from splitplus.library.history import SplitRecord  # noqa: E402
from splitplus.ui.app import create_app  # noqa: E402
from splitplus.ui.models import Backend  # noqa: E402
from tests.test_chapters import fake_book  # noqa: E402

ABC = "12A_WB_TB_ABC_2025-26_3"
PQR = "12A_WB_QB_PQR_2"


@pytest.fixture(scope="module")
def qapp():
    return create_app(["test"])


@pytest.fixture(autouse=True)
def own_appdata(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))


def wait_until(cond, timeout=30.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        if cond():
            return True
        time.sleep(0.02)
    return cond()


@pytest.fixture
def setup(qapp, tmp_path):
    books = tmp_path / "books"
    f1 = fake_book(books, ABC, [(1, "Accounting for Partnership Firms"), (2, "Goodwill"),
                                (3, "Change in Profit Sharing Ratio")], fp="1:abc", source=f"{ABC}.pdf")
    f2 = fake_book(books, PQR, [(1, "Accounting for Partnership Firms"), (2, "Goodwill"),
                                (3, "Admission of a Partner")], fp="1:pqr", source=f"{PQR}.pdf")
    lib = Library.open(tmp_path / "library.json")
    for i, (f, name) in enumerate(((f1, ABC), (f2, PQR))):
        lib.records.append(SplitRecord("1:" + name, str(books / f"{name}.pdf"), str(f),
                                       f"2026-12-0{i + 1}T10:00:00", 3))
    opened = []
    b = Backend(settings_path=tmp_path / "settings.json", check_updates=False, library=lib,
                folder_opener=opened.append, chapter_maps_path=tmp_path / "maps.json")
    b.opened = opened
    vm = b.chaptersVm
    finished = []
    vm.finished.connect(lambda text, folder: finished.append((text, folder)))
    asked = []
    vm.askRoot.connect(lambda: asked.append(True))
    vm.done_list, vm.asked_list = finished, asked
    yield b, vm, tmp_path
    b.shutdown()


def idle(vm):
    return wait_until(lambda: not vm.busy)


def matched(vm):
    vm.refresh()
    assert idle(vm)
    assert vm.bookCount == 2
    vm.toggleBook(0)
    vm.toggleBook(1)
    assert vm.subject == "12A"          # from his COC names
    vm.match()
    assert idle(vm)
    return [r for r in vm._groups_model.rows]


def by_name(rows, name):
    return next(r for r in rows if r["name"].startswith(name))


def test_books_come_from_history_and_sure_matches_arrive_ticked(setup):
    b, vm, _ = setup
    rows = matched(vm)
    acc = by_name(rows, "Accounting for Partnership")
    assert len(acc["members"]) == 2 and acc["kind"] == "sure" and acc["checked"]
    single = [r for r in rows if len(r["members"]) == 1]
    assert {r["members"][0]["full"].split(" - ")[-1] for r in single} == \
        {"Change in Profit Sharing Ratio", "Admission of a Partner"}
    assert all(not r["checked"] for r in single)        # a one-book chapter waits for him
    assert vm.savedCount == 0 and not vm.stale


def test_save_is_remembered_and_files_never_replace_his(setup):
    b, vm, tmp = setup
    rows = matched(vm)
    vm.saveTicked()
    assert idle(vm)
    saved = ChapterMaps.open(tmp / "maps.json").get("12A")
    assert {c.name for c in saved.chapters} >= {"Accounting for Partnership Firms", "Goodwill"}
    rows = vm._groups_model.rows
    assert by_name(rows, "Accounting")["kind"] == "saved" and by_name(rows, "Accounting")["canJoin"]
    assert vm.savedCount == 2

    # no root yet: he is asked, and the copy runs once he chooses
    vm.copyFolders()
    assert vm.asked_list and not vm.busy
    out = tmp / "chapters"
    out.mkdir()
    vm.setRoot(str(out))
    assert b.settings.chapter_root == str(out)
    assert idle(vm) and vm.done_list
    text, folder = vm.done_list[-1]
    assert "4 file(s) copied" in text, text
    acc_dir = out / "12A" / "01 Accounting for Partnership Firms"
    assert sorted(p.name for p in acc_dir.iterdir()) == sorted([
        f"{ABC} - Ch 01 - Accounting for Partnership Firms.pdf", f"{PQR} - Ch 01 - Accounting for Partnership Firms.pdf"])
    assert folder == str(out / "12A")

    # a second copy replaces nothing: identical files are skipped
    mine = acc_dir / f"{ABC} - Ch 01 - Accounting for Partnership Firms.pdf"
    before = mine.stat().st_mtime_ns
    vm.copyFolders()
    assert idle(vm)
    assert "already there" in vm.done_list[-1][0]
    assert mine.stat().st_mtime_ns == before

    # one PDF per chapter, each book a bookmark; a second join keeps the first
    vm.joinAll()
    assert idle(vm)
    assert "2 chapter PDFs made" in vm.done_list[-1][0], vm.done_list[-1][0]
    joined = acc_dir / "01 Accounting for Partnership Firms - All books.pdf"
    with pymupdf.open(joined) as d:
        tops = [e[1] for e in d.get_toc() if e[0] == 1]
        assert d.page_count == 4
    assert tops == [f"{PQR} - Ch 1 - Accounting for Partnership Firms",     # his COC order: QB before TB
                    f"{ABC} - Ch 1 - Accounting for Partnership Firms"]
    # a second join replaces the file Split+ made (2.9 audit F6: no growing "(2)", "(3)");
    # a file he made or changed is never replaced (tests/test_audit29_low.py)
    vm.joinOne(next(r["index"] for r in vm._groups_model.rows if r["name"].startswith("Accounting")))
    assert idle(vm)
    assert joined.is_file()
    assert not (acc_dir / "01 Accounting for Partnership Firms - All books (2).pdf").exists()


def test_move_untick_and_rename_are_saved_only_on_his_yes(setup):
    b, vm, tmp = setup
    rows = matched(vm)
    g = by_name(rows, "Goodwill")
    adm = next(r for r in rows if r["members"][0]["full"].endswith("Admission of a Partner"))
    # Goodwill already has the PQR chapter: moving PQR's Admission there is refused
    vm.moveMember(adm["index"], 0, g["index"])
    assert len(by_name(vm._groups_model.rows, "Goodwill")["members"]) == 2
    # move the ABC 'Change in PSR' chapter into Admission's group (another book: allowed)
    rows = vm._groups_model.rows
    psr = next(r for r in rows if r["members"][0]["full"].endswith("Change in Profit Sharing Ratio"))
    adm = next(r for r in rows if r["members"][0]["full"].endswith("Admission of a Partner"))
    vm.moveMember(psr["index"], 0, adm["index"])
    rows = vm._groups_model.rows
    adm = next(r for r in rows if r["members"][0]["full"].endswith("Admission of a Partner"))
    assert len(adm["members"]) == 2 and adm["checked"] and adm["kind"] == "check"
    assert not any(r["members"] == [] for r in rows)
    vm.renameGroup(adm["index"], "Reconstitution of a Partnership")
    # nothing written before Save
    assert not (tmp / "maps.json").exists()
    # untick PQR's Goodwill: saved without it
    g = by_name(vm._groups_model.rows, "Goodwill")
    vm.toggleMember(g["index"], 1)
    vm.saveTicked()
    assert idle(vm)
    saved = ChapterMaps.open(tmp / "maps.json").get("12A")
    names = [c.name for c in saved.chapters]
    assert "Reconstitution of a Partnership" in names
    cid = next(c.id for c in saved.chapters if c.name == "Reconstitution of a Partnership")
    assert len([a for a in saved.assignments if a.canonical == cid]) == 2
    gid = next(c.id for c in saved.chapters if c.name == "Goodwill")
    assert [a.book for a in saved.assignments if a.canonical == gid] == [g["members"][0]["full"].split(" - ")[0]]


def test_changed_books_must_be_matched_again_and_busy_blocks_updates(setup):
    b, vm, _ = setup
    matched(vm)
    vm.toggleBook(1)
    assert vm.stale
    vm.saveTicked()            # refused, with the reason
    assert not vm.busy
    vm.copyFolders()
    assert not vm.asked_list   # refused before asking for a folder
    vm._job = "copying"
    assert b.is_busy()         # the updater refuses while chapters are copied
    vm._job = ""


def test_a_folder_that_is_not_a_split_book_is_refused(setup, tmp_path):
    b, vm, _ = setup
    msgs = []
    b.message.connect(msgs.append)
    (tmp_path / "plain").mkdir()
    vm.addFolder(str(tmp_path / "plain"))
    assert msgs and "split record" in msgs[-1]
    assert vm.bookCount == 0
