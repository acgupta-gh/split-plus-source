"""Open books and unfinished changes come back after closing (his pick, 19 Dec 2026).

Each "session" is a Backend with the same folder of open books; closing is shutdown(). What
must never happen: a change lost without a word, or work brought back onto another PDF."""
import json
import os
import shutil
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QObject, QUrl  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.library import openbooks  # noqa: E402
from splitplus.library.openbooks import OpenBooks, Unreadable, pack, unpack  # noqa: E402
from splitplus.models import Certainty, FixKind, PageFix, Section, SubKind, SubSection, Suggestion  # noqa: E402
from splitplus.quality.book import NeedsYou, QualityReport, RescanItem  # noqa: E402
from splitplus.quality.page import PageMetrics  # noqa: E402
from splitplus.ui import keepopen  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from splitplus.ui.books import BookState  # noqa: E402
from tests.test_redo import _settled, whole  # noqa: E402
from tests.test_ui_wiring import (_export, _sure_book, make_backend, make_book, own_appdata, qapp, ready,  # noqa: E402,F401
                                  wait_until)


@pytest.fixture
def session(make_backend, tmp_path):  # noqa: F811
    """start() = Split+ opened again: a new window's worth of state, the same folder of open books."""
    def start(back=True, **kw):
        b = make_backend(open_books_dir=tmp_path / "open", **kw)
        b.said = []
        b.message.connect(b.said.append)
        if back:
            b.bring_back_books()
            assert wait_until(lambda: not any(e.restoring for e in b._entries))
        return b
    start.folder = tmp_path / "open"
    return start


def _worked_on(b, path):
    """A book with a change of every kind not exported yet."""
    e = _sure_book(b, path, ["Sets", "Algebra", "Geometry", "Trigonometry"])
    _settled(b, e)
    e.plan.suggestions = [Suggestion(6, "A possible start")]
    e.page_doubts = [NeedsYou(9, "page 9 may be sideways", PageFix(9, FixKind.ROTATE, 90, "sideways?"))]
    b.selectSection(1)
    b.renameSection("My own name", "2")
    b.partsVm.openFor(1)
    b.partsVm.place(6, 0.30)
    b.partsVm.close()
    b.selectPage(3)
    b.turnPage(90)
    b.straightenPage(13, -2.5)
    b.selectPage(10)
    b.movePageBy(1)
    b.selectSection(2)
    b.toggleWhole()
    b.selectSection(1)
    _settled(b, e)
    return e


OTHER = ["Ledger", "Journal", "Trial Balance"]          # another book's chapters: the same PDF twice is asked about


def _no_finder(*a, **k):
    raise AssertionError("the chapters were found again")


def test_everything_comes_back_and_nothing_is_found_again(session, tmp_path):
    b = session()
    e = _worked_on(b, tmp_path / "a.pdf")
    _sure_book(b, tmp_path / "second.pdf")
    b.selectBook(0)
    b.selectSection(1)
    was, report = whole(b, e), e.report
    starts, learned = list(e.engine_starts), e.engine_plan
    assert b.unexportedCount == 1
    b.shutdown()

    c = session(analyzer=_no_finder, inspector=_no_finder, part_finder=_no_finder)
    assert [x.name for x in c._entries] == ["a", "second"]
    f = c._entries[0]
    assert f.has_plan and f.quality_done and f.parts_done and not f.running
    assert whole(c, f) == was and f.report == report and f.engine_starts == starts and f.engine_plan == learned
    assert c._entry() is f and c.selectedSection == 1              # the same book and chapter in front
    assert c.unexportedCount == 1 and c._entries[1].unexported is False
    assert c.said == ["2 books are back as you left them. 1 book has changes not exported yet."]
    c.selectSection(0)                                             # ... and it works on as before
    c.renameSection("Later", "1")
    c.undoEdit()
    assert whole(c, f) == was
    c.exportNow()
    assert wait_until(lambda: f.exported_to and not c.exporting)
    assert c.unexportedCount == 0


def test_books_kept_with_a_part_twice_come_back_with_it_once(session, tmp_path):
    """2.14 kept his line and the guess for the same heading side by side (19 Dec 2026)."""
    b = session()
    for name, chapters in (("a.pdf", []), ("second.pdf", [OTHER])):
        e = _sure_book(b, tmp_path / name, *chapters)
        _settled(b, e)
        s = e.plan.sections[1]
        at = s.start_page + 1
        s.subsections = [SubSection(at, 0.10, SubKind.OBJECTIVE, "Multiple Choice Questions", short="MCQs", by_hand=True),
                         SubSection(at, 0.14, SubKind.OBJECTIVE, "Multiple Choice Questions", short="MCQs")]
    b.shutdown()
    c = session(analyzer=_no_finder, inspector=_no_finder, part_finder=_no_finder)
    assert len(c._entries) == 2                                    # the one in front and the one behind it
    for e in c._entries:
        assert [(x.start_y, x.by_hand) for x in e.plan.sections[1].subsections] == [(0.10, True)]


def test_kept_a_moment_after_each_change_so_a_crash_loses_nothing(session, tmp_path, monkeypatch):
    monkeypatch.setattr(keepopen, "SOON_MS", 50)
    b = session()
    _sure_book(b, tmp_path / "a.pdf")
    b.selectSection(0)
    b.renameSection("Kept", "1")

    def names() -> bool:
        try:
            return (session.folder / "list.json").exists() and any(
                '"Kept"' in p.read_text(encoding="utf-8") for p in session.folder.glob("*.json"))
        except PermissionError:         # looked at in the instant it is written over
            return False
    assert wait_until(names, 10)                                   # no closing: as if it had crashed
    c = session()
    assert c._entries[0].plan.sections[0].title == "Kept" and c.unexportedCount == 1


def test_nothing_is_written_again_when_nothing_changed(session, tmp_path, monkeypatch):
    b = session()
    _sure_book(b, tmp_path / "a.pdf")
    assert b.keepOpenBooks()
    wrote = []
    real = openbooks._write
    monkeypatch.setattr(openbooks, "_write", lambda p, t: (wrote.append(p.name), real(p, t)))
    assert b.keepOpenBooks() and wrote == []
    b.selectSection(0)
    b.renameSection("Changed", "1")
    assert b.keepOpenBooks() and len(wrote) == 2                    # the book, and the list ("unfinished")


def test_a_save_asked_for_earlier_never_lands_on_a_later_one(session, tmp_path):
    b = session()
    _sure_book(b, tmp_path / "a.pdf")
    gate = threading.Event()
    b._keep_lane.submit(gate.wait)                                  # the background save is held up
    b.selectSection(0)
    b.renameSection("Old", "1")
    b._keep._save_behind()
    b.renameSection("New", "1")
    assert b.keepOpenBooks()
    gate.set()
    b._keep_lane.stop()
    b._keep_lane.join(5)
    assert session()._entries[0].plan.sections[0].title == "New"


def test_closing_before_they_are_back_loses_nothing(session, tmp_path):
    b = session()
    _worked_on(b, tmp_path / "a.pdf")
    b.shutdown()
    for back in (False, True):                                      # closed at once; closed while it was being read
        c = session(back=False)
        if back:
            c.bring_back_books()
        assert c.keepOpenBooks()
        c.shutdown()
    d = session()
    assert d._entries[0].plan.sections[1].title == "My own name" and d.unexportedCount == 1


def test_the_window_closes_without_asking_and_asks_only_when_it_cannot_keep(qapp, session, tmp_path):  # noqa: F811
    b = session()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    dialog = win.findChild(QObject, "unexportedDialog")
    try:
        _sure_book(b, tmp_path / "a.pdf")
        b.selectSection(0)
        b.renameSection("Another name", "1")
        real, b._keep.store.write = b._keep.store.write, lambda *a: (_ for _ in ()).throw(OSError("disk full"))
        win.close()
        QTest.qWait(200)
        assert dialog.property("visible") and win.property("visible")
        assert "could not" in dialog.property("text") and "Closing loses them" in dialog.property("text")
        dialog.reject()
        QTest.qWait(300)
        b._keep.store.write = real
        win.close()
        QTest.qWait(200)
        assert not dialog.property("visible") and not win.property("visible")
    finally:
        win.setProperty("visible", False)
    assert session()._entries[0].plan.sections[0].title == "Another name"


def test_unfinished_work_waits_for_a_pdf_that_is_not_there(session, tmp_path):
    b = session()
    _worked_on(b, tmp_path / "a.pdf")
    _sure_book(b, tmp_path / "plain.pdf")
    b.shutdown()
    (tmp_path / "a.pdf").rename(tmp_path / "away.bin")
    (tmp_path / "plain.pdf").unlink()
    c = session()
    assert c._entries == [] and len(c.said) == 1                    # said once, and only for the unfinished one
    assert "'a' could not be opened" in c.said[0] and "are kept" in c.said[0]
    c.shutdown()
    d = session()
    assert d._entries == [] and d.said == []                        # not said at every start
    d.shutdown()
    (tmp_path / "away.bin").rename(tmp_path / "a.pdf")
    f = session()
    assert f._entries[0].plan.sections[1].title == "My own name" and f.unexportedCount == 1


def test_a_book_he_moved_or_renamed_gets_its_unfinished_work_back(session, tmp_path):
    b = session()
    _worked_on(b, tmp_path / "a.pdf")
    b.shutdown()
    (tmp_path / "new").mkdir()
    new = tmp_path / "new" / "renamed.pdf"
    shutil.move(tmp_path / "a.pdf", new)
    c = session(analyzer=_no_finder)
    (e,) = c.add_paths([new])
    assert wait_until(lambda: e.has_plan)
    assert e.plan.sections[1].title == "My own name" and e.plan.pdf_path == str(new) and e.name == "renamed"
    assert c.unexportedCount == 1 and "your changes are back" in c.said[-1]
    c.shutdown()
    d = session()
    assert [x.plan.pdf_path for x in d._entries] == [str(new)]      # kept once, under its new name
    assert len(json.loads((session.folder / "list.json").read_text(encoding="utf-8"))["books"]) == 1


def test_another_pdf_under_the_same_name_never_gets_the_old_work(session, tmp_path):
    b = session()
    _worked_on(b, tmp_path / "a.pdf")
    b.shutdown()
    make_book(tmp_path / "a.pdf", ["Other", "Book"])
    c = session()
    (e,) = c._entries
    assert wait_until(lambda: ready(c, e))
    assert e.plan.page_count == 8 and all(s.title != "My own name" for s in e.plan.sections)
    assert any("not the same PDF" in s for s in c.said) and not e.unexported
    c.shutdown()                                                    # the old work still waits for its own PDF
    waiting = [r for r in json.loads((session.folder / "list.json").read_text(encoding="utf-8"))["books"] if r.get("away")]
    assert len(waiting) == 1 and waiting[0]["unfinished"] and (session.folder / waiting[0]["file"]).is_file()


def test_a_damaged_file_is_set_aside_and_said(session, tmp_path):
    b = session()
    _worked_on(b, tmp_path / "a.pdf")
    _sure_book(b, tmp_path / "good.pdf")
    b.shutdown()
    bad = session.folder / OpenBooks.file_of(str(tmp_path / "a.pdf"))
    bad.write_text(bad.read_text(encoding="utf-8")[:500], encoding="utf-8")
    c = session()
    assert [x.name for x in c._entries] == ["a", "good"] and c._entries[1].has_plan
    assert wait_until(lambda: ready(c, c._entries[0])) and c._entries[0].has_plan
    assert any("'a' last time could not be read back" in s for s in c.said)
    c.shutdown()
    (session.folder / "list.json").write_text("{", encoding="utf-8")
    d = session()
    assert d._entries == [] and any("damaged" in s for s in d.said)
    assert list(session.folder.glob("list.unreadable-*"))


def test_a_book_taken_out_of_the_list_stays_out(session, tmp_path):
    b = session()
    _sure_book(b, tmp_path / "a.pdf")
    _sure_book(b, tmp_path / "b.pdf", OTHER)
    assert b.keepOpenBooks() and len(list(session.folder.glob("*.json"))) == 3
    b.removeBook(0)
    b.shutdown()
    assert len(list(session.folder.glob("*.json"))) == 2
    assert [x.name for x in session()._entries] == ["b"] and (tmp_path / "a.pdf").exists()


def test_a_book_not_read_to_the_end_starts_again_and_a_stopped_one_stays_stopped(session, tmp_path):
    gate = threading.Event()

    def slow(path, ocr, progress, cancelled):
        gate.wait(20)
        raise RuntimeError("closed")
    b = session(analyzer=slow)
    b.add_paths([make_book(tmp_path / "a.pdf"), make_book(tmp_path / "b.pdf", OTHER)])
    assert wait_until(lambda: b._entries[0].state == BookState.ANALYSING)
    b._entries[1].state = BookState.CANCELLED
    assert b.keepOpenBooks()
    b.shutdown()
    gate.set()
    c = session()
    assert wait_until(lambda: c._entries[0].has_plan)
    assert c._entries[1].state == BookState.CANCELLED


def test_page_checks_that_had_not_finished_run_again(session, tmp_path):
    b = session()
    e = _sure_book(b, tmp_path / "a.pdf")
    e.quality_done, e.report = False, None
    b.shutdown()
    c = session(analyzer=_no_finder)
    assert wait_until(lambda: c._entries[0].quality_done) and c._entries[0].report is not None


def test_books_that_crash_split_plus_do_not_crash_it_for_ever(session, tmp_path):
    b = session()
    _worked_on(b, tmp_path / "a.pdf")
    e = _sure_book(b, tmp_path / "c.pdf")
    e.state = BookState.QUEUED                                      # the one it would read at the start
    b.shutdown()
    (session.folder / "opening").write_text("2", encoding="utf-8")  # two starts ended while opening
    c = session(analyzer=_no_finder, inspector=_no_finder)
    assert c._entries[0].plan.sections[1].title == "My own name"    # his work is there
    assert c._entries[1].state == BookState.CANCELLED               # nothing is read by itself this time
    QTest.qWait(50)
    c._keep.soon()
    assert not (session.folder / "opening").exists()                # this start went well


def test_a_joined_books_working_copy_survives_the_start(session, tmp_path):
    joined = tmp_path / "joined"
    b = session(joined_dir=joined)
    one, two = make_book(tmp_path / "x_P1.pdf"), make_book(tmp_path / "x_P2.pdf", ["More", "Again"])
    from splitplus.library import joinparts
    out = joinparts.cache_path_for([str(one), str(two)], base=joined)
    jb = joinparts.join_parts([str(one), str(two)], out)
    e = b.add_joined(jb, [str(one), str(two)])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    b.shutdown()
    c = session(joined_dir=joined, settings_path="default")          # the real start clears old working copies
    (f,) = c._entries
    assert f.has_plan and f.join == e.join and Path(f.plan.pdf_path).exists()


def test_an_update_goes_ahead_when_the_changes_are_kept(session, tmp_path, monkeypatch):
    b = session()
    _sure_book(b, tmp_path / "a.pdf")
    b.selectSection(0)
    b.renameSection("Kept", "1")
    from splitplus import update
    monkeypatch.setattr(update, "Job", lambda work, on_done: None)
    b._update_found = object()
    b.installUpdate()
    assert b._update_state == "downloading"


def test_all_exported_books_leave_the_list_together(session, tmp_path):
    b = session()
    _sure_book(b, tmp_path / "a.pdf")
    _export(b)
    _sure_book(b, tmp_path / "b.pdf", OTHER)
    assert b.exportedCount == 1
    b.selectBook(0)
    b.selectSection(0)
    b.renameSection("Changed since", "1")
    assert b.exportedCount == 0                                     # a change since: not finished
    b.undoEdit()
    b._entries[0].exported_edits = b._entries[0].edits              # ... exported again
    b.removeExportedBooks()
    assert [x.name for x in b._entries] == ["b"]


def test_pack_gives_back_exactly_what_it_took_and_takes_only_what_it_knows():
    rep = QualityReport("x.pdf", 2, [PageMetrics(1, bbox=(0.1, 0.2, 0.3, 0.4), extra={"a": (1, 2)})],
                        [PageFix(1, FixKind.CLEAN)], [NeedsYou(2, "why", PageFix(2, FixKind.ROTATE, 90))],
                        rescan=[RescanItem(1, "45", "missing", "order", (1, 2), (2, 1))], page_labels=["1", ""])
    sec = Section(1, 2, title="“Trig” é\u2028", subsections=[SubSection(1, 0.25, SubKind.THEORY, "T", Certainty.CHECK)])
    for o in (rep, sec, {1: {2, 3}, "a": (None, 1.5, Path("C:/x"))}, ([sec], [Suggestion(None, "t")])):
        assert unpack(json.loads(json.dumps(pack(o)))) == o
    newer = {**pack(sec), "from_a_newer_version": 1}
    assert unpack(newer) == sec
    older = pack(sec)
    del older["keep_whole"]
    assert unpack(older) == sec
    with pytest.raises(Unreadable):
        unpack({"~c": "Popen", "args": "calc"})
    with pytest.raises(TypeError):
        pack(object())


def test_the_preview_and_the_demo_never_touch_the_real_list(qapp, tmp_path):  # noqa: F811
    from splitplus.ui.app import preview_backend
    from splitplus.ui.models import Backend
    b = preview_backend(library=None)
    assert b._keep.store.folder.name == "open-preview"
    b.shutdown()
    d = Backend([], demo=True, check_updates=False)
    assert d._keep is None and d.keepOpenBooks() is False
    d.shutdown()


# ---------------------------------------------------------------- the second review (19 Dec 2026)

def _names(b):
    return [s.title for e in b._entries for s in e.plan.sections]


def _unfinished(session, tmp_path):
    b = session()
    _worked_on(b, tmp_path / "a.pdf")
    b.shutdown()
    return tmp_path / "a.pdf"


@pytest.fixture
def slow_disk(monkeypatch):
    """Reading the books back waits for this gate."""
    gate, real = threading.Event(), keepopen.fingerprint
    monkeypatch.setattr(keepopen, "fingerprint", lambda p: (gate.wait(20), real(p))[1])
    yield gate
    gate.set()


@pytest.mark.parametrize("press", ["reanalyse", "confirm", "stop"])
def test_find_again_or_stop_while_it_is_coming_back_changes_nothing(session, tmp_path, slow_disk, press):
    _unfinished(session, tmp_path)
    c = session(back=False)
    c.bring_back_books()
    {"reanalyse": c.reanalyse, "confirm": lambda: c.confirmReanalyse(c._entries[0].uid), "stop": c.cancelAnalysis}[press]()
    slow_disk.set()
    assert wait_until(lambda: not c._entries[0].restoring and ready(c, c._entries[0]))
    assert "My own name" in _names(c)
    c.selectSection(0)
    c.renameSection("Today", "1")
    c.shutdown()
    assert {"Today", "My own name"} <= set(_names(session()))


def test_removing_unfinished_work_that_is_coming_back_asks(session, tmp_path, slow_disk):
    _unfinished(session, tmp_path)
    c = session(back=False)
    asked = []
    c.removeAsked.connect(lambda uid, text: asked.append((uid, text)))
    c.bring_back_books()
    c.removeSelectedBook()
    assert len(c._entries) == 1 and "will be lost" in asked[0][1]
    c.confirmRemoveBook(asked[0][0])
    assert c._entries == []


@pytest.mark.parametrize("how", ["a save meanwhile", "closed meanwhile"])
def test_back_at_its_place_but_slow_to_open(session, tmp_path, how):
    path = _unfinished(session, tmp_path)
    path.rename(tmp_path / "x.bin")
    c = session()
    (tmp_path / "x.bin").rename(path)
    gate = threading.Event()
    c._intake.submit(lambda: gate.wait(20))             # a file still coming from the cloud
    (e,) = c.add_paths([path])
    assert c.keepOpenBooks()
    if how == "closed meanwhile":
        c.shutdown()
        gate.set()
        c = session()
        (e,) = c._entries
    gate.set()
    assert wait_until(lambda: ready(c, e)) and "My own name" in _names(c)


def test_another_pdf_in_a_missing_ones_place_leaves_its_work_waiting(session, tmp_path):
    path = _unfinished(session, tmp_path)
    path.rename(tmp_path / "x.bin")
    c = session()
    make_book(path, ["Other", "Book"])
    (e,) = c.add_paths([path])
    assert wait_until(lambda: ready(c, e)) and "My own name" not in _names(c)
    assert any("not the PDF you had not finished" in s for s in c.said)
    c.shutdown()
    (tmp_path / "x.bin").rename(tmp_path / "b.pdf")
    d = session()
    (e,) = d.add_paths([tmp_path / "b.pdf"])
    assert wait_until(lambda: ready(d, e)) and "My own name" in [s.title for s in e.plan.sections]


def _hold(path):
    """Another program (a virus scan, a backup) has the file open and lets nobody else in."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32")
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                              wintypes.DWORD, wintypes.HANDLE]
    handle = k.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)
    assert handle not in (None, wintypes.HANDLE(-1).value)
    return lambda: k.CloseHandle(wintypes.HANDLE(handle))


@pytest.mark.skipif(os.name != "nt", reason="Windows file locks")
def test_a_kept_book_held_by_another_program_is_not_lost(session, tmp_path, monkeypatch):
    path = _unfinished(session, tmp_path)
    monkeypatch.setattr(openbooks, "TRIES", 1)
    let_go = _hold(session.folder / OpenBooks.file_of(str(path)))
    c = session()
    assert c._entries == [] and "Another program is using" in c.said[0]
    (e,) = c.add_paths([path])                          # still held: not opened over his work
    assert wait_until(lambda: e.state == BookState.FAILED) and "try again" in e.error
    let_go()
    c.shutdown()
    assert "My own name" in _names(session())


@pytest.mark.skipif(os.name != "nt", reason="Windows file locks")
def test_the_list_held_by_another_program_is_not_lost(session, tmp_path, monkeypatch):
    _unfinished(session, tmp_path)
    monkeypatch.setattr(openbooks, "TRIES", 1)
    let_go = _hold(session.folder / "list.json")
    c = session()
    assert c._entries == [] and any("come back the next time" in s for s in c.said)
    _sure_book(c, tmp_path / "b.pdf", OTHER)
    assert not c.keepOpenBooks()                        # still held: closing asks
    let_go()
    assert c.keepOpenBooks() and c.keepOpenBooks()      # twice: the second save forgets nothing either
    c.removeBook(0)
    c.shutdown()
    d = session()
    assert [e.name for e in d._entries] == ["a"] and "My own name" in _names(d)


@pytest.mark.parametrize("waits", [0.0, 0.5])
def test_a_renamed_pdf_opened_from_explorer_as_split_plus_starts(session, tmp_path, waits):
    path = _unfinished(session, tmp_path)
    shutil.move(path, tmp_path / "renamed.pdf")
    c = session(back=False)
    c.bring_back_books()                                # app.py's order: the window is not running yet
    c.add_paths([tmp_path / "renamed.pdf"])
    time.sleep(waits)
    assert wait_until(lambda: len(c._entries) == 1 and ready(c, c._entries[0]))
    assert "My own name" in _names(c) and not any("could not be opened" in s for s in c.said)


def test_a_renamed_pdf_is_not_called_missing_on_a_busy_pc(session, tmp_path, monkeypatch):
    """The renamed PDF is already added, but its turn to be looked at comes late."""
    path = _unfinished(session, tmp_path)
    shutil.move(path, tmp_path / "renamed.pdf")
    c = session(back=False)
    real = c._keep.waiting

    def late(fp):
        time.sleep(1.0)
        return real(fp)
    monkeypatch.setattr(c._keep, "waiting", late)
    c.bring_back_books()
    c.add_paths([tmp_path / "renamed.pdf"])
    assert wait_until(lambda: len(c._entries) == 1 and ready(c, c._entries[0]) and any("are back" in s for s in c.said))
    assert "My own name" in _names(c) and not any("could not be opened" in s for s in c.said), c.said


def test_closing_during_the_page_checks_is_not_a_crash(session, tmp_path):
    b = session()
    e = _sure_book(b, tmp_path / "a.pdf")
    e.quality_done, e.report = False, None
    b.shutdown()
    gate = threading.Event()                            # opened at the end: the closed sessions must stay silent

    def slow(path, progress, cancel):
        gate.wait(20)
        raise RuntimeError("closed")
    for _ in range(3):
        c = session(inspector=slow)
        running = c._entries[0].quality_running
        c.shutdown()
        if not running:
            break
    gate.set()
    assert running


def test_one_broken_character_does_not_stop_the_rest(session, tmp_path):
    b = session()
    e = _sure_book(b, tmp_path / "a.pdf")
    e.plan.sections[0].title = "A \ud835 B"
    assert b.keepOpenBooks()
    b.shutdown()
    assert _names(session())[0] == "A \ud835 B"
