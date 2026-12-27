"""Audit 2.16, round 2, the screen: closing while files are being joined or copied asks first (13), Stop on
a book that only waits its turn stops it at once (14), and the book list says how a book really stands (18).
Off-screen; made-up books in tmp_path."""
import os
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtCore import QObject, Qt  # noqa: E402
from PySide6.QtGui import QFontMetricsF  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.library import chapters, ChapterMaps, joinparts, Library  # noqa: E402
from splitplus.library.history import SplitRecord  # noqa: E402
from splitplus.models import BookPlan, Section  # noqa: E402
from splitplus.ui import turnedparts  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from splitplus.ui.books import BookState  # noqa: E402
from tests.test_chapters import fake_book  # noqa: E402
from tests.test_menus import _click, _find  # noqa: E402
from tests.test_redo import _settled  # noqa: E402
from tests.test_ui_wiring import (_export, _sure_book, make_backend, make_book, own_appdata, qapp, ready,  # noqa: E402,F401
                                  wait_until)

LEFT = Qt.MouseButton.LeftButton
NOW_SAVED = "one being made is not saved"


def _until(event, most=20.0):
    end = time.monotonic() + most
    while not event.is_set() and time.monotonic() < end:
        time.sleep(0.02)


# ================================================================ 13: closing while files are being made

@pytest.fixture
def screen(qapp, make_backend, tmp_path):  # noqa: F811
    b = make_backend(joined_dir=tmp_path / "joined", chapter_maps_path=tmp_path / "maps.json")
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    win.resize(1266, 689)
    win.requestActivate()
    QTest.qWait(200)
    yield win, b
    win.setProperty("closeConfirmed", True)
    win.setProperty("visible", False)
    engine.deleteLater()


def _question(win):
    return next(o for o in win.findChildren(QObject) if o.property("acceptText") == "Stop and close")


def _button(win, text):
    """The button with these words that can be seen now."""
    def look(item):
        if item.property("text") == text and item.metaObject().indexOfSignal("clicked()") >= 0 and item.isVisible():
            return item
        for c in item.childItems():
            got = look(c)
            if got is not None:
                return got
        return None
    return look(win.contentItem())


def _press(win, text):
    button = _button(win, text)
    assert button is not None, f"no button '{text}'"
    _click(win, button, LEFT)
    QTest.qWait(400)


def _sets(tmp_path):
    folder = tmp_path / "scans"
    folder.mkdir()
    for name, titles in (("Atlas", ["Rivers", "Hills"]), ("Botany", ["Roots", "Leaves"])):
        make_book(folder / f"{name}_P1.pdf", titles[:1])
        make_book(folder / f"{name}_P2.pdf", titles[1:])
    return folder


def _held_pages(monkeypatch, vm, after=0):
    """Joining stands still (from the page run `after`) until it is told to stop."""
    real, seen, at = joinparts.copy_pages, [0], threading.Event()

    def copy(*a, **k):
        seen[0] += 1
        if seen[0] > after:
            at.set()
            _until(vm._cancel)
        return real(*a, **k)
    monkeypatch.setattr(joinparts, "copy_pages", copy)
    return at


def _sets_running(b, tmp_path, monkeypatch):
    folder = _sets(tmp_path)
    vm = b.joinSetsVm
    vm.openFolder(str(folder))
    assert wait_until(lambda: not vm.busy) and vm.setCount == 2
    at = _held_pages(monkeypatch, vm, after=2)          # the first set is saved, the second is under way
    vm.join()
    assert wait_until(at.is_set)
    return folder


def _names(folder):
    return sorted(p.name for p in folder.rglob("*") if p.is_file())


def test_closing_during_a_join_of_sets_asks_and_keep_working_goes_on(screen, tmp_path, monkeypatch):
    win, b = screen
    _sets_running(b, tmp_path, monkeypatch)
    q = _question(win)
    for how in ("button", "Esc", "Enter"):
        win.close()
        QTest.qWait(300)
        assert win.property("visible"), "closed without asking"
        assert q.property("visible")
        assert "Sets of files are being joined." in q.property("text") and NOW_SAVED in q.property("text")
        assert win.property("screenBusy")
        if how == "button":
            _press(win, "Keep working")
        else:
            QTest.keyClick(win, Qt.Key.Key_Escape if how == "Esc" else Qt.Key.Key_Return)
            QTest.qWait(400)
        assert not q.property("visible"), how
        assert win.property("visible") and b.joinSetsVm.working and not b.joinSetsVm._cancel.is_set()


def test_stop_and_close_keeps_the_finished_set_and_leaves_nothing_half_made(screen, tmp_path, monkeypatch):
    win, b = screen
    folder = _sets_running(b, tmp_path, monkeypatch)
    win.close()
    QTest.qWait(300)
    _press(win, "Stop and close")
    assert not win.property("visible")
    b.shutdown()                                        # what the app does when its last window has closed
    assert not b.joinSetsVm._lane._thread.is_alive()
    assert _names(folder) == ["Atlas.pdf", "Atlas_P1.pdf", "Atlas_P2.pdf", "Botany_P1.pdf", "Botany_P2.pdf"]
    assert not list((tmp_path / "joined").rglob("*.pdf"))


def test_closing_during_join_pdfs_asks(screen, tmp_path, monkeypatch):
    win, b = screen
    folder = _sets(tmp_path)
    vm = b.joinVm
    vm.open_paths([str(folder / "Atlas_P1.pdf"), str(folder / "Atlas_P2.pdf")])
    assert wait_until(lambda: not vm.busy)
    at = _held_pages(monkeypatch, vm)
    vm.joinOnly()
    assert wait_until(at.is_set)
    win.close()
    QTest.qWait(300)
    assert win.property("visible") and "PDFs are being joined." in _question(win).property("text")
    _press(win, "Stop and close")
    assert not win.property("visible")
    b.shutdown()
    assert "Atlas.pdf" not in _names(folder) and not [n for n in _names(folder) if n.startswith("~")]


def _by_chapter(b, tmp_path):
    """Two split books matched and saved, ready to copy or join."""
    books, titles = tmp_path / "books", [(1, "Rivers of the World"), (2, "Hills and Valleys")]
    for i, name in enumerate(("Atlas One", "Atlas Two")):
        f = fake_book(books, name, titles, fp=f"1:{name}", source=f"{name}.pdf")
        b.library().records.append(SplitRecord(f"1:{name}", str(books / f"{name}.pdf"), str(f),
                                               f"2026-12-0{i + 1}T10:00:00", 2))
    vm = b.chaptersVm
    vm.refresh()
    assert wait_until(lambda: not vm.busy) and vm.bookCount == 2
    vm.toggleBook(0)
    vm.toggleBook(1)
    vm.setSubject("Geography")
    vm.match()
    assert wait_until(lambda: not vm.busy)
    vm.tickAll(True)
    vm.saveTicked()
    assert wait_until(lambda: not vm.busy) and vm.savedCount == 2
    out = tmp_path / "chapters"
    out.mkdir()
    vm.setRoot(str(out))
    return vm, out


def test_closing_during_a_by_chapter_copy_asks_and_finished_copies_stay_on_record(screen, tmp_path, monkeypatch):
    win, b = screen
    vm, out = _by_chapter(b, tmp_path)
    real, seen, at = chapters._hash, [0], threading.Event()

    def hashed(p):
        if p.parent != out and tmp_path / "books" in p.parents:
            seen[0] += 1
            if seen[0] == 2:
                at.set()
                _until(vm._cancel)
        return real(p)
    monkeypatch.setattr(chapters, "_hash", hashed)
    vm.copyFolders()
    assert wait_until(at.is_set)
    win.close()
    QTest.qWait(300)
    assert win.property("visible"), "closed without asking"
    assert "copied into their folders (By chapter)" in _question(win).property("text")
    _press(win, "Stop and close")
    assert not win.property("visible")
    b.shutdown()
    (name,) = _names(out)
    assert name.endswith(".pdf")
    made = vm._made_files()
    (path,) = out.rglob("*.pdf")
    assert made._key(path) in made._load()              # so a later copy does not put "(2)" beside it
    assert ChapterMaps.open(tmp_path / "maps.json").get("Geography").chapters


def test_closing_during_a_by_chapter_join_asks(screen, tmp_path, monkeypatch):
    win, b = screen
    vm, out = _by_chapter(b, tmp_path)
    real, at = chapters.copy_pages, threading.Event()

    def copy(*a, **k):
        at.set()
        _until(vm._cancel)
        return real(*a, **k)
    monkeypatch.setattr(chapters, "copy_pages", copy)
    vm.joinAll()
    assert wait_until(at.is_set)
    win.close()
    QTest.qWait(300)
    assert win.property("visible") and "Chapters are being joined (By chapter)." in _question(win).property("text")
    _press(win, "Stop and close")
    b.shutdown()
    assert _names(out) == []


def test_one_question_for_an_export_a_join_and_changes_that_cannot_be_kept(screen, tmp_path):
    win, b = screen
    e = _sure_book(b, tmp_path / "Atlas.pdf")
    b.selectSection(0)
    b.renameSection("My name", "1")
    assert b.unexportedCount == 1 and not b.keepOpenBooks()
    b._export_uid, b.joinSetsVm._job = e.uid, "joining"
    win.close()
    QTest.qWait(300)
    q, lose = _question(win), win.findChild(QObject, "unexportedDialog")
    text = q.property("text")
    assert q.property("visible") and not lose.property("visible")
    assert "An export is running." in text and "Sets of files are being joined." in text
    assert "changes not exported yet" in text
    asked = []
    lose.visibleChanged.connect(lambda: asked.append(1))
    _press(win, "Stop and close")
    assert asked == [] and not win.property("visible")


def test_an_export_alone_and_changes_alone_ask_as_before(screen, tmp_path):
    win, b = screen
    e = _sure_book(b, tmp_path / "Atlas.pdf")
    b._export_uid = e.uid
    win.close()
    QTest.qWait(300)
    q = _question(win)
    assert (q.property("title"), q.property("text")) == (
        "An export is running",
        "Closing now stops the export. Finished files are kept; the one being written is removed.")
    _press(win, "Keep exporting")
    assert win.property("visible") and not b._export_cancel.is_set()
    b._export_uid = 0
    b.selectSection(0)
    b.renameSection("My name", "1")
    win.close()
    QTest.qWait(300)
    assert not q.property("visible") and win.findChild(QObject, "unexportedDialog").property("visible")
    _press(win, "Keep working")
    assert win.property("visible")


def test_changes_made_unkeepable_after_the_question_are_still_asked_about(screen, tmp_path):
    win, b = screen
    e = _sure_book(b, tmp_path / "Atlas.pdf")
    b._export_uid = e.uid
    win.close()
    QTest.qWait(300)
    e.changed()                                         # (its export stopped, say: the change is not in any file)
    b.stateChanged.emit()
    _press(win, "Stop and close")
    assert win.property("visible") and win.findChild(QObject, "unexportedDialog").property("visible")


def test_matching_or_reading_a_folder_does_not_ask_and_an_update_closes_it(screen):
    win, b = screen
    b.chaptersVm._job, b.joinSetsVm._job, b.joinVm._job = "matching", "looking", "checking"
    if hasattr(b, "closeQuestion"):
        assert b.closeQuestion(False) == {}
    b.joinSetsVm._job = "joining"
    b.shutdown()                                        # (_quit_for_update: shut down first, then quit)
    win.close()
    QTest.qWait(200)
    assert not win.property("visible")


# ================================================================ 14: Stop on a book that waits

class Finder:
    """A chapter finder that stands still at each book until it is let go."""

    def __init__(self):
        self.read, self.go = [], threading.Event()

    def __call__(self, pdf_path, mode_hint=None, progress=None, cancel=None):
        self.read.append(os.path.basename(str(pdf_path)))
        n = 0
        while not self.go.is_set():
            n += 1
            progress(min(0.9, n / 100), "Reading pages")
            time.sleep(0.02)
        plan = BookPlan(str(pdf_path), fingerprint(pdf_path), 4, sections=[Section(1, 4, title="All", number="1")])
        plan.cancelled = bool(cancel())
        return plan


@pytest.fixture
def two(make_backend, tmp_path):  # noqa: F811
    """One book being read, one waiting behind it (in front)."""
    f = Finder()
    b = make_backend(analyzer=f)
    ahead, waits = b.add_paths([make_book(tmp_path / "Ahead.pdf", ["Rivers"]),
                                make_book(tmp_path / "Waits.pdf", ["Hills"])])
    assert wait_until(lambda: f.read == ["Ahead.pdf"] and ahead.state == BookState.ANALYSING and waits.plan.page_count)
    b.selectBook(b._entries.index(waits))
    yield b, f, ahead, waits
    f.go.set()


def _row(b, e):
    return next(r for r in b._books.rows if r["entryIndex"] == b._entries.index(e))


def test_stop_on_a_waiting_book_stops_it_at_once_and_its_turn_is_skipped(two):
    b, f, ahead, waits = two
    b.cancelAnalysis()
    assert waits.state == BookState.CANCELLED and waits.stage == ""         # it said "Stopping…" here
    assert _row(b, waits)["stateText"] == "Stopped" and b.bookState == "cancelled"
    assert ahead.state == BookState.ANALYSING
    f.go.set()
    assert wait_until(lambda: ready(b, ahead)) and ahead.has_plan
    QTest.qWait(300)
    assert f.read == ["Ahead.pdf"] and waits.state == BookState.CANCELLED


def test_started_again_straight_after_it_is_read_once_and_not_stopped(two):
    b, f, ahead, waits = two
    b.cancelAnalysis()
    b.reanalyse()
    assert waits.state == BookState.QUEUED
    f.go.set()
    assert wait_until(lambda: ready(b, waits)) and waits.has_plan
    QTest.qWait(200)
    assert f.read == ["Ahead.pdf", "Waits.pdf"] and waits.has_plan


def test_a_book_really_being_read_keeps_saying_stopping(two):
    b, f, ahead, waits = two
    b.selectBook(b._entries.index(ahead))
    b.cancelAnalysis()
    QTest.qWait(500)                                    # its progress goes on coming in
    assert ahead.state == BookState.ANALYSING and b.stage == "Stopping…"
    f.go.set()
    assert wait_until(lambda: ahead.state == BookState.CANCELLED)


def test_stopped_before_it_was_even_opened(make_backend, tmp_path):  # noqa: F811
    f, gate = Finder(), threading.Event()
    f.go.set()
    b = make_backend(analyzer=f)
    b._intake.submit(lambda: gate.wait(20))
    (e,) = b.add_paths([make_book(tmp_path / "Slow.pdf", ["Hills"])])
    b.cancelAnalysis()
    assert e.state == BookState.CANCELLED
    row = _row(b, e)
    assert (row["stateText"], row["pagesText"]) == ("Stopped", "")          # not "Stopped · Opening…"
    gate.set()
    QTest.qWait(400)
    assert e.state == BookState.CANCELLED and f.read == []
    b.reanalyse()
    assert wait_until(lambda: ready(b, e)) and e.has_plan


def test_the_stop_button_on_the_screen(qapp, make_backend, tmp_path):  # noqa: F811
    f = Finder()
    b = make_backend(analyzer=f)
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    win.resize(1266, 689)
    try:
        ahead, waits = b.add_paths([make_book(tmp_path / "Ahead.pdf", ["Rivers"]),
                                    make_book(tmp_path / "Waits.pdf", ["Hills"])])
        assert wait_until(lambda: ahead.state == BookState.ANALYSING and waits.plan.page_count)
        b.selectBook(b._entries.index(waits))
        QTest.qWait(300)
        _click(win, _find(win.contentItem(), "cancelAnalysisButton"), LEFT)
        QTest.qWait(200)
        assert waits.state == BookState.CANCELLED
        _press(win, "Find the chapters again")
        f.go.set()
        assert wait_until(lambda: ready(b, waits)) and waits.has_plan
    finally:
        f.go.set()
        win.setProperty("closeConfirmed", True)
        engine.deleteLater()


# ================================================================ 18: the words of the book list

def test_the_row_after_an_export_a_change_and_its_undo(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "Atlas.pdf")
    _settled(b, e)
    assert _row(b, e)["stateText"] == "Ready to export"
    _export(b)
    assert (_row(b, e)["state"], _row(b, e)["stateText"]) == ("exported", "Exported")
    b.selectSection(1)
    b.renameSection("Later change", "2")
    assert (_row(b, e)["state"], _row(b, e)["stateText"]) == ("done", "Changed since export")
    b.undoEdit()
    assert _row(b, e)["stateText"] == "Exported"
    b.redoEdit()
    assert _row(b, e)["stateText"] == "Changed since export"
    b.settings.if_split = "replace"
    _export(b)
    assert _row(b, e)["stateText"] == "Exported"


def test_a_page_being_read_again_is_not_ready_yet_and_export_is_not_blocked(make_backend, tmp_path, monkeypatch):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "Atlas.pdf")
    _settled(b, e)
    gate, real = threading.Event(), turnedparts.read_pages
    monkeypatch.setattr(turnedparts, "read_pages", lambda *a, **k: (_until(gate), real(*a, **k))[1])
    b.selectPage(6)
    b.turnPage(90)
    try:
        assert e.turns_checking
        assert (_row(b, e)["state"], _row(b, e)["stateText"]) == ("checking", "Checking pages…")
        assert b.exportEnabled
    finally:
        gate.set()
    assert wait_until(lambda: not e.turns_checking)
    assert _row(b, e)["stateText"] == "Ready to export"


@pytest.mark.parametrize("what", ["page checks", "part search"])
def test_checks_that_could_not_run_are_not_called_ready(make_backend, tmp_path, what):  # noqa: F811
    def broken(*a, **k):
        raise RuntimeError("no")
    b = make_backend(**({"inspector": broken} if what == "page checks" else {"part_finder": broken}))
    e = _sure_book(b, tmp_path / "Atlas.pdf")
    assert wait_until(lambda: not e.parts_running and not e.quality_running)
    assert _row(b, e)["stateText"] == "Not fully checked" and b.exportEnabled
    _export(b)
    assert _row(b, e)["stateText"] == "Exported"


def test_questions_keep_their_words_and_badge(make_backend, tmp_path):  # noqa: F811
    from splitplus.models import Certainty
    b = make_backend()
    e = _sure_book(b, tmp_path / "Atlas.pdf")
    _settled(b, e)
    _export(b)
    b.selectSection(1)
    b.renameSection("Later change", "2")
    e.plan.sections[2].certainty = Certainty.CHECK
    b._refresh_plan()
    row = _row(b, e)
    assert (row["state"], row["stateText"], row["badge"]) == ("needs", "1 question", "1")


def test_the_new_words_fit_the_left_panel(screen, tmp_path):
    win, b = screen
    e = _sure_book(b, tmp_path / "Atlas.pdf")
    _settled(b, e)
    e.exported_to = str(tmp_path)
    e.changed()
    b._refresh_plan()
    QTest.qWait(200)
    side = _find(win.contentItem(), "sideBook")

    def labels(item):
        yield item
        for c in item.childItems():
            yield from labels(c)
    line = next(x for x in labels(side) if str(x.property("text")).startswith("Changed since export"))
    assert line.isVisible()
    font = QFontMetricsF(line.property("font"))         # (the number of pages after them may be cut, as it always was)
    for words in ("Changed since export", "Not fully checked", "Checking pages…"):
        assert font.horizontalAdvance(words) <= line.property("width"), words
