"""The window wired to its real parts, off-screen: add a book, plan, edit, export,
cancel, update refusal while busy, settings. Books are generated in tmp_path.

Runs with whichever chapter finder the app finds: the real engine when
splitplus.engine is installed, otherwise the labelled stand-in.
"""
import json
import os
import shutil
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import (QCoreApplication, QEventLoop, QMetaObject, QObject, QtMsgType,  # noqa: E402
                            QUrl, qInstallMessageHandler)
from PySide6.QtTest import QTest  # noqa: E402

from splitplus import update  # noqa: E402
from splitplus.export import MANIFEST_NAME  # noqa: E402
from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.library import Library  # noqa: E402
from splitplus.models import BookPlan, Certainty, Section, SectionKind  # noqa: E402
from splitplus.ui.app import create_app, create_engine  # noqa: E402
from splitplus.ui.books import BookState  # noqa: E402
from splitplus.ui.models import NOT_NOW, Backend  # noqa: E402
from splitplus.ui.settings import Settings  # noqa: E402

TITLES = ["Sets and Functions", "Algebra Basics", "Coordinate Geometry"]
PER = 4


@pytest.fixture(scope="module")
def qapp():
    return create_app(["test"])


@pytest.fixture(autouse=True)
def own_appdata(tmp_path, monkeypatch):
    """Nothing in these tests may touch the real %LOCALAPPDATA%\\SplitPlus."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))


def make_book(path, titles=TITLES, per=PER, toc=True):
    doc = pymupdf.open()
    entries = []
    for c, title in enumerate(titles, 1):
        for k in range(per):
            page = doc.new_page(width=420, height=595)
            if k == 0:
                page.insert_text((50, 90), f"CHAPTER {c}", fontsize=14)
                page.insert_text((50, 125), title, fontsize=22)
                entries.append([1, title, doc.page_count])
            y = 170 if k == 0 else 80
            for line in range(18):
                page.insert_text((50, y + line * 20), f"{title}: worked example line {line + 1} of page {k + 1}.",
                                 fontsize=10)
            page.insert_text((200, 570), str(doc.page_count), fontsize=9)
    if toc:
        doc.set_toc(entries)
    doc.save(str(path))
    doc.close()
    return path


def wait_until(cond, timeout=60.0):
    """Deliver queued results while waiting. (QTest.qWait keeps Python's lock, which starves
    the worker threads; app.exec() in the real app does not.)"""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def tiles(plan: BookPlan) -> bool:
    secs = sorted(plan.sections, key=lambda s: s.start_page)
    if not secs or secs[0].start_page != 1 or secs[-1].end_page != plan.page_count:
        return False
    return all(b.start_page == a.end_page + 1 for a, b in zip(secs, secs[1:])) and not plan.check()


@pytest.fixture
def make_backend(qapp, tmp_path):
    made = []

    def make(**kw):
        kw.setdefault("settings_path", tmp_path / "settings.json")
        kw.setdefault("check_updates", False)
        # each test its own split history (the app-wide one is shared across the process)
        kw.setdefault("library", Library.open(tmp_path / "library.json"))
        opened = []
        kw.setdefault("folder_opener", opened.append)      # no Explorer windows during tests
        b = Backend(**kw)
        b.opened_folders = opened
        made.append(b)
        return b
    yield make
    for b in made:
        b.shutdown()


def ready(b: Backend, e) -> bool:
    return e.state in (BookState.FAILED, BookState.CANCELLED) or (e.has_plan and not e.quality_running)


def test_add_book_shows_plan_then_page_checks(make_backend, tmp_path):
    pdf = make_book(tmp_path / "Maths Class 11.pdf")
    b = make_backend()
    (e,) = b.add_paths([pdf])
    assert b.hasBook and b.analysing           # selected at once, work is in the background
    assert wait_until(lambda: ready(b, e)), e.state
    assert e.state == BookState.READY, e.error
    assert e.quality_done                       # page checks ran after the plan
    plan = e.plan
    assert plan.page_count == len(TITLES) * PER
    assert plan.fingerprint == fingerprint(pdf)
    assert tiles(plan)
    starts = [s.start_page for s in plan.sections if s.kind == SectionKind.CHAPTER]
    assert starts == [1, 1 + PER, 1 + 2 * PER]
    assert b.sectionCount == len(plan.sections) and b._sections.rowCount() == len(plan.sections)
    assert not b.is_busy()


def test_moving_boundaries_keeps_the_plan_tiling(make_backend, tmp_path):
    b = make_backend()
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    secs = e.plan.sections
    b.selectSection(1)
    b.nudgeStart(-1)                       # chapter 2 starts a page earlier; chapter 1 ends earlier
    assert secs[1].start_page == PER and secs[0].end_page == PER - 1 and tiles(e.plan)
    b.nudgeEnd(1)                          # and ends a page later; chapter 3 starts later
    assert secs[1].end_page == 2 * PER + 1 and secs[2].start_page == 2 * PER + 2 and tiles(e.plan)
    for _ in range(10):                    # cannot squeeze chapter 1 to nothing
        b.nudgeStart(-1)
    assert secs[0].page_count >= 1 and tiles(e.plan)
    b.selectSection(len(secs) - 1)
    for _ in range(10):                    # cannot run past the last page
        b.nudgeEnd(1)
    assert secs[-1].end_page == e.plan.page_count and tiles(e.plan)


def test_looks_right_sets_sure(make_backend, tmp_path):
    b = make_backend()
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    e.plan.sections[2].certainty, e.plan.sections[2].why = Certainty.CHECK, "unsure"
    b._refresh_plan()
    n = b.needsCount
    b.selectSection(2)
    b.markLooksRight()
    assert e.plan.sections[2].certainty == Certainty.SURE and b.needsCount == n - 1


def test_export_writes_files_and_manifest(make_backend, tmp_path):
    out = tmp_path / "out"
    b = make_backend()
    b.settings.output_dir = str(out)
    (e,) = b.add_paths([make_book(tmp_path / "Maths Class 11.pdf")])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    for s in e.plan.sections:
        s.certainty = Certainty.SURE
    e.page_doubts = []
    b._refresh_plan()
    finished = []
    b.exportFinished.connect(lambda text, ok: finished.append((text, ok)))
    confirms = []
    b.confirmExport.connect(confirms.append)
    b.requestExport()
    assert confirms == []                     # nothing in doubt: no question asked
    assert wait_until(lambda: finished, timeout=60)
    text, ok = finished[0]
    assert ok, text
    book_dir = out / "Maths Class 11"
    pdfs = sorted(p for p in book_dir.glob("*.pdf") if not p.stem.endswith(" - Index"))
    expected = len([s for s in e.plan.sections if s.kind == SectionKind.CHAPTER])
    assert len(pdfs) == expected
    assert (book_dir / "Maths Class 11 - Index.pdf").is_file()   # the index is on by default
    assert (book_dir / MANIFEST_NAME).is_file()
    assert text.startswith(f"{expected} files written to ")
    assert b.lastExportFolder == str(book_dir)
    assert not b.exporting and not b.is_busy()


def test_export_beside_the_book_by_default(make_backend, tmp_path):
    """His choice (7 Dec 2026): no folder asked; PDFs go to <book folder>\\<book name>\\."""
    src = tmp_path / "Books" / "11A_WB_TB_Maths.pdf"      # a COC name: no class/type tree beside the book
    src.parent.mkdir()
    b = make_backend()
    assert b.besideBook and b.outputFolder == ""
    (e,) = b.add_paths([make_book(src)])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    for s in e.plan.sections:
        s.certainty = Certainty.SURE
    e.page_doubts = []
    b._refresh_plan()
    asked, finished = [], []
    b.askOutputFolder.connect(lambda: asked.append(1))
    b.exportFinished.connect(lambda text, ok: finished.append((text, ok)))
    book_dir = src.parent / src.stem
    assert b.exportTarget == str(book_dir)
    b.requestExport()
    assert wait_until(lambda: finished, timeout=60)
    assert asked == [] and finished[0][1], finished
    assert any(book_dir.glob("*.pdf"))
    assert b.lastExportFolder == str(book_dir)
    # a chosen folder wins, is remembered, and "Beside the book" goes back
    b.setOutputFolder(str(tmp_path / "out"))
    assert not b.besideBook
    assert Settings.load(tmp_path / "settings.json").output_dir == str(tmp_path / "out")
    b.useBesideBook()
    assert b.besideBook and Settings.load(tmp_path / "settings.json").output_dir == ""


def _sure_book(b, path, titles=TITLES):
    (e,) = b.add_paths([make_book(path, titles)])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    for s in e.plan.sections:
        s.certainty = Certainty.SURE
    e.page_doubts = []
    b._refresh_plan()
    return e


def _export(b):
    finished = []
    b.exportFinished.connect(lambda text, ok: finished.append((text, ok)))
    b.requestExport()
    assert wait_until(lambda: finished, timeout=60)
    assert finished[-1][1], finished
    return finished[-1]


def test_open_folder_after_export_is_a_setting(make_backend, tmp_path):
    b = make_backend()
    assert b.openAfterExport                               # on by default
    _sure_book(b, tmp_path / "book.pdf")
    _export(b)
    assert b.opened_folders == [str(tmp_path / "book")]
    b.setOpenAfterExport(False)
    assert not Settings.load(tmp_path / "settings.json").open_after_export
    b.setIfSplit(2)                                        # replace: no question
    _export(b)
    assert b.opened_folders == [str(tmp_path / "book")]   # not opened again


def test_already_split_asks_then_keeps_both_or_replaces(make_backend, tmp_path):
    b = make_backend()
    assert b.ifSplitOptions[b.ifSplitIndex].startswith("Ask")
    _sure_book(b, tmp_path / "book.pdf")
    first = _export(b)
    book_dir = tmp_path / "book"
    n_first = len(list(book_dir.iterdir()))
    asked = []
    b.askExisting.connect(lambda text, missing: asked.append(text))
    b.requestExport()
    assert len(asked) == 1 and str(book_dir) in asked[0] and not b.exporting   # nothing written yet
    finished = []
    b.exportFinished.connect(lambda text, ok: finished.append((text, ok)))
    b.exportKeepBoth()
    assert wait_until(lambda: finished, timeout=60) and finished[-1][1]
    second = tmp_path / "book (2)"
    assert b.lastExportFolder == str(second)
    assert len(list(second.iterdir())) == n_first
    assert len(list(book_dir.iterdir())) == n_first      # the first split is untouched
    assert not any("(2)" in f.name for f in second.iterdir())   # file names stay normal
    b.exportReplace()
    assert wait_until(lambda: len(finished) == 2, timeout=60) and finished[-1][1]
    assert b.lastExportFolder == str(book_dir)
    assert len(list(book_dir.iterdir())) == n_first      # replaced, no " (2)" copies
    assert len(asked) == 1                               # one-shot answers asked nothing more
    b.setIfSplit(1)                                      # keep both, without asking
    assert Settings.load(tmp_path / "settings.json").if_split == "keep"
    _export(b)
    assert b.lastExportFolder == str(tmp_path / "book (3)") and len(asked) == 1
    assert first[1]


def test_export_all_ready_books_skips_those_in_doubt(make_backend, tmp_path):
    b = make_backend()
    b.setOpenAfterExport(False)
    _sure_book(b, tmp_path / "a.pdf")
    _sure_book(b, tmp_path / "b.pdf", ("Sets", "Relations", "Functions"))     # different books, not duplicates
    (c,) = b.add_paths([make_book(tmp_path / "c.pdf", ("Limits", "Derivatives", "Integrals"))])
    assert wait_until(lambda: ready(b, c)) and c.has_plan
    c.plan.sections[0].certainty = Certainty.CHECK          # c still needs him
    b._refresh_plan()
    assert b.readyCount == 2
    summaries, singles = [], []
    b.batchFinished.connect(summaries.append)
    b.exportFinished.connect(lambda text, ok: singles.append(text))
    b.exportAllReady()
    assert wait_until(lambda: summaries, timeout=120)
    assert summaries[0].startswith("2 books exported"), summaries
    assert "c (still has questions)" in summaries[0]
    assert singles == []                                     # one summary, not a dialog per book
    assert any((tmp_path / "a").glob("*.pdf")) and any((tmp_path / "b").glob("*.pdf"))
    assert not (tmp_path / "c").exists()
    # run again with "Ask me": both are now already split, so they are skipped, nothing asked
    asked = []
    b.askExisting.connect(lambda text, missing: asked.append(text))
    b.exportAllReady()
    assert len(summaries) == 1 and asked == []               # nothing to do: a message instead
    b.setIfSplit(1)                                          # keep both
    b.exportAllReady()
    assert wait_until(lambda: len(summaries) == 2, timeout=120)
    assert (tmp_path / "a (2)").is_dir() and (tmp_path / "b (2)").is_dir()


def test_export_records_his_corrections(make_backend, tmp_path):
    from splitplus.library import corrections
    b = make_backend()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "book.pdf")
    engine_second = e.plan.sections[1].start_page
    b.selectSection(1)
    b.nudgeStart(1)                                   # he moves chapter 2's start a page later
    b.selectSection(2)
    b.toggleIncluded()                                # and leaves chapter 3 out
    _export(b)
    rec = corrections.load(e.plan.fingerprint)        # the tests' own %LOCALAPPDATA%
    last = rec["sessions"][-1]
    assert last["moved"] == [{"from": engine_second, "to": engine_second + 1, "kind": "chapter",
                              "title": e.plan.sections[1].title,
                              "engine_certainty": e.engine_starts[1].certainty}]   # the engine's own word
    assert last["left_out"] == [e.plan.sections[2].start_page]
    assert rec["book"] == e.name


def _doubtful_book(b, path):
    """A sure book, then chapter 2 and 3 made doubtful and one possible start added."""
    from splitplus.models import Suggestion
    e = _sure_book(b, path)
    for i in (1, 2):
        e.plan.sections[i].certainty, e.plan.sections[i].why = Certainty.CHECK, "unsure"
    e.plan.suggestions = [Suggestion(page=e.plan.sections[0].start_page + 2, title="Exercise", kind="chapter",
                                     why="a heading that looks like a start")]
    b._refresh_plan()
    return e


def test_review_answers_one_doubt_at_a_time(make_backend, tmp_path):
    """Opened from Needs you: each answer leads on to the next question, the last one closes it."""
    b = make_backend()
    e = _doubtful_book(b, tmp_path / "book.pdf")
    n_sections = len(e.plan.sections)
    second = e.plan.sections[1].start_page
    ed = b.partsVm
    b.startReview()
    assert ed.isOpen and ed.positionText == "2 of 3" and ed.questionKind == "section" and ed.questionPage == second
    assert ed.questionText == "Does a new chapter start on this page?" and ed.elsewhere == 2
    ed.moveStart(1)                                    # the start is really a page later
    assert e.plan.sections[1].start_page == second + 1 and ed.questionPage == second + 1
    assert ed.positionText == "2 of 3"                 # still on it until he answers
    ed.enter()                                         # Enter: now it is right
    assert e.plan.sections[1].certainty == Certainty.SURE and ed.positionText == "3 of 3"
    ed.drop()                                          # Delete: chapter 3 is not a start
    assert len(e.plan.sections) == n_sections - 1
    assert ed.questionKind == "suggestion" and ed.positionText == "1 of 2"
    ed.moveStart(1)                                    # the possible start, a page later
    page = e.plan.suggestions[0].page
    ed.enter()
    assert any(x.start_page == page for x in e.plan.sections)
    assert not ed.isOpen and b.needsCount == 0         # all answered: the review closes itself
    assert e.suggestions_taken == [page]


def test_review_window_keys(qapp, make_backend, tmp_path):
    from PySide6.QtCore import Qt
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        e = _doubtful_book(b, tmp_path / "book.pdf")
        view = win.findChild(QObject, "reviewView")
        assert not view.property("visible")
        b.startReview()
        QTest.qWait(150)
        assert view.property("visible")
        QTest.keyClick(win, Qt.Key_Return)             # chapter 2 is right
        QTest.qWait(50)
        assert e.plan.sections[1].certainty == Certainty.SURE
        QTest.keyClick(win, Qt.Key_F8)
        assert b.partsVm.questionKind == "suggestion"
        QTest.keyClick(win, Qt.Key_Delete)             # the possible start is not one
        QTest.qWait(50)
        assert e.plan.suggestions == [] and b.partsVm.isOpen
        QTest.keyClick(win, Qt.Key_Escape)
        QTest.qWait(100)
        assert not b.partsVm.isOpen and not view.property("visible")
    finally:
        engine.deleteLater()


def test_add_books_remembers_the_folder(make_backend, tmp_path):
    from PySide6.QtCore import QUrl
    b = make_backend()
    books = tmp_path / "My books"
    books.mkdir()
    b.addUrls([QUrl.fromLocalFile(str(make_book(books / "a.pdf")))])
    assert b.lastAddFolder.toLocalFile().replace("/", os.sep) == str(books)
    assert Settings.load(tmp_path / "settings.json").last_add_dir == str(books)


def test_export_asks_about_doubts(make_backend, tmp_path):
    b = make_backend()
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    confirms = []
    b.confirmExport.connect(confirms.append)
    e.page_doubts = []
    for s in e.plan.sections:       # three 4-page chapters are CHECK as a run of short sections
        s.certainty = Certainty.SURE
    e.plan.sections[0].certainty = Certainty.CHECK
    e.plan.sections[1].certainty = Certainty.CHECK
    b.requestExport()
    assert confirms == ["2 chapters are still in Questions — export anyway?"]
    assert not b.exporting                    # nothing written until he says yes


def test_cancel_analysis_is_a_normal_outcome(make_backend, tmp_path):
    started = threading.Event()

    def slow(pdf_path, mode_hint=None, progress=None, cancel=None):
        started.set()
        for i in range(400):
            if cancel():
                plan = BookPlan(str(pdf_path), fingerprint(pdf_path), 12)
                plan.cancelled = True
                return plan
            progress(i / 400, "Reading pages")
            time.sleep(0.025)
        raise AssertionError("cancel was never seen")

    b = make_backend(analyzer=slow)
    errors = []
    b.errorShown.connect(errors.append)
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: e.state == BookState.ANALYSING and started.is_set(), timeout=20)
    assert b.is_busy()
    b.cancelAnalysis()
    assert wait_until(lambda: e.state == BookState.CANCELLED, timeout=20)
    assert errors == [] and e.error == ""
    assert b.bookState == "cancelled" and not b.hasPlan
    assert not b.is_busy()


def test_busy_blocks_update(make_backend, tmp_path):
    gate = threading.Event()

    def held(pdf_path, mode_hint=None, progress=None, cancel=None):
        while not gate.is_set() and not cancel():
            time.sleep(0.02)
        plan = BookPlan(str(pdf_path), fingerprint(pdf_path), 12, sections=[Section(1, 12, title="All")])
        return plan

    b = make_backend(analyzer=held)
    msgs = []
    b.message.connect(msgs.append)
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: e.state == BookState.ANALYSING, timeout=20)
    man = update.Manifest(version="9.9.9", url="SplitPlus_Setup_9.9.9.exe", sha256="0" * 64, size=1)
    b._update_found = update.CheckResult(update.CheckStatus.NEWER, "2.0.0", man, str(tmp_path / "x.exe"))
    b._update_state = "available"
    b.installUpdate()
    assert NOT_NOW in msgs and b.updateState == "available"     # refused before any download
    # and the updater's own last-moment check sees the same busy flag
    exe = tmp_path / "SplitPlus_Setup_9.9.9.exe"
    exe.write_bytes(b"x")
    launched = []
    res = update.install(exe, man, is_busy=b.is_busy, request_quit=lambda: launched.append("quit"),
                         launcher=launched.append, state_dir=tmp_path)
    assert res.status == update.InstallStatus.BUSY and launched == []
    gate.set()
    assert wait_until(lambda: not b.is_busy(), timeout=30)


def test_settings_round_trip(make_backend, tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"something_else": 7}), encoding="utf-8")
    b = make_backend(settings_path=path)
    b.setOutputFolder(str(tmp_path / "PDFs"))
    b.setPreset(2)
    b.setNaming(1)
    b.setLayout(2)
    b.setSizeCap(2)
    b.setIncludeFrontMatter(True)
    s = Settings.load(path)
    assert s.output_dir == str(tmp_path / "PDFs")
    assert (s.preset, s.chapter_pattern, s.paper_layout, s.max_mb, s.include_front_matter) == \
           ("balanced", "{num} {title}", "subfolders", 25.0, True)
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["something_else"] == 7                      # other keys survive
    b2 = make_backend(settings_path=path)
    assert (b2.presetIndex, b2.namingIndex, b2.layoutIndex, b2.sizeCapIndex, b2.includeFrontMatter) == \
           (2, 1, 2, 2, True)
    opts = b2.settings.export_options()
    assert opts.max_mb == 25.0 and opts.include_front_matter
    assert not list(tmp_path.glob("settings.*.tmp"))       # atomic write left nothing behind


def test_several_books_queue_remove_and_duplicates(make_backend, tmp_path):
    b = make_backend()
    msgs = []
    b.message.connect(msgs.append)
    p1, p2 = make_book(tmp_path / "one.pdf"), make_book(tmp_path / "two.pdf", titles=TITLES[:2])
    e1, e2 = b.add_paths([p1, p2])
    assert b.add_paths([p1]) == [] and any("already in the list" in m for m in msgs)
    assert wait_until(lambda: ready(b, e1) and ready(b, e2))
    assert e1.has_plan and e2.has_plan and e2.plan.page_count == 2 * PER
    b.selectBook(1)
    b.removeBook(0)
    assert b._entries == [e2] and b.selectedBook == 0 and b.bookName == "two"
    b.removeBook(0)
    assert not b.hasBooks and not b.hasBook


def test_unreadable_file_says_why(make_backend, tmp_path):
    bad = tmp_path / "broken.pdf"
    bad.write_bytes(b"this is not a pdf at all")
    b = make_backend()
    (e,) = b.add_paths([bad])
    assert wait_until(lambda: e.state == BookState.FAILED, timeout=20)
    assert "broken.pdf" in b.bookMessage


def test_dropped_files_keep_only_pdfs(make_backend, tmp_path):
    from PySide6.QtCore import QUrl
    b = make_backend()
    msgs = []
    b.message.connect(msgs.append)
    pdf = make_book(tmp_path / "book.pdf")
    note = tmp_path / "notes.txt"
    note.write_text("x")
    b.addUrls([QUrl.fromLocalFile(str(pdf)), QUrl.fromLocalFile(str(note))])
    assert [e.name for e in b._entries] == ["book"]
    assert any("notes.txt" in m for m in msgs)


def test_unexpected_error_is_logged_and_shown(make_backend, tmp_path):
    import sys
    from splitplus.ui.app import install_error_hooks
    b = make_backend()
    shown = []
    b.errorShown.connect(shown.append)
    old_hook, old_thread_hook = sys.excepthook, threading.excepthook
    try:
        install_error_hooks(b, tmp_path / "splitplus.log")
        try:
            raise ValueError("boom")
        except ValueError:
            sys.excepthook(*sys.exc_info())
        t = threading.Thread(target=lambda: 1 / 0)
        t.start()
        t.join()
        assert wait_until(lambda: len(shown) == 2, timeout=5)
    finally:
        sys.excepthook, threading.excepthook = old_hook, old_thread_hook
    assert "boom" in shown[0] and "splitplus.log" in shown[0] and "division by zero" in shown[1]


def test_window_runs_with_real_backend_without_qml_warnings(qapp, make_backend, tmp_path):
    problems = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)

    qInstallMessageHandler(handler)
    try:
        b = make_backend()
        engine, _ = create_engine(qapp, backend=b)
        win = engine.rootObjects()[0]
        assert win.findChild(QObject, "dropZone").property("visible")
        (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
        assert wait_until(lambda: ready(b, e)) and e.has_plan
        QTest.qWait(200)
        assert win.findChild(QObject, "planList").property("count") == len(e.plan.sections)
        b.selectSection(1)
        b.nudgeEnd(1)
        ribbon = win.findChild(QObject, "ribbon")
        for tab in range(6):                   # every ribbon tab, then every place on the left
            ribbon.setProperty("current", tab)
            QTest.qWait(60)
        for view in range(5):
            win.setProperty("view", view)
            QTest.qWait(60)
        win.setProperty("view", 0)
        QTest.qWait(200)
        folder = tmp_path / "folder"                    # Add folder: the dialog opens by itself
        folder.mkdir()
        make_book(folder / f"{COC_QB}.pdf", titles=TITLES[:2])
        dialog = win.findChild(QObject, "folderScanDialog")
        b.scanFolder(QUrl.fromLocalFile(str(folder)))
        assert wait_until(lambda: b.folderScan.state == "done", timeout=30)
        QTest.qWait(300)
        assert dialog.property("visible") and b.folderScan.chosenCount == 1
        QMetaObject.invokeMethod(dialog, "reject")
        QTest.qWait(300)
        assert not dialog.property("visible") and b.folderScan.state == ""
        b.removeBook(0)
        QTest.qWait(200)
        engine.deleteLater()
    finally:
        qInstallMessageHandler(None)
    assert problems == []


# ---------------------------------------------------------------- library: folders, duplicates, history

COC_TB = "12A_WB_TB_ABC_2025-26_1"
COC_QB = "11A_WB_QB_PQR_2"


def test_add_folder_marks_the_copy_and_adds_what_he_ticks(make_backend, tmp_path):
    folder = tmp_path / "BOOKS"
    (folder / "sub").mkdir(parents=True)
    tb = make_book(folder / f"{COC_TB}.pdf")
    make_book(folder / f"{COC_QB}.pdf", titles=TITLES[:2])
    shutil.copy(tb, folder / "sub" / "copy of the textbook.pdf")
    b = make_backend()
    scan = b.folderScan
    readied = []
    scan.ready.connect(lambda: readied.append(1))
    b.scanFolder(QUrl.fromLocalFile(str(folder)))
    assert scan.state == "scanning"              # on a worker; the window stays free
    assert wait_until(lambda: scan.state == "done", timeout=60), scan.text
    assert readied == [1] and scan.count == 3
    rows = scan.model.rows
    copies = [r for r in rows if r["warn"]]
    assert len(copies) == 1 and not copies[0]["checked"]        # the copy is marked and left unticked
    assert scan.chosenCount == 2
    assert [r["group"] for r in rows if not r["warn"]] == ["11A · Question bank", "12A · Textbook"]
    scan.addChosen()
    assert scan.state == "" and scan.count == 0
    assert sorted(e.name for e in b._entries) == [COC_QB, COC_TB]
    assert all(not e.check_duplicates for e in b._entries)      # he chose them: not asked again
    assert wait_until(lambda: all(ready(b, e) for e in b._entries))
    assert all(e.state == BookState.READY for e in b._entries)


def test_add_folder_can_be_stopped(make_backend, tmp_path):
    folder = tmp_path / "many"
    folder.mkdir()
    for i in range(6):
        make_book(folder / f"book {i}.pdf", titles=TITLES[: 1 + i % 3])
    b = make_backend()
    b.scanFolder(QUrl.fromLocalFile(str(folder)))
    b.folderScan.cancel()
    assert wait_until(lambda: b.folderScan.state in ("cancelled", "done"), timeout=30)
    b.folderScan.close()
    assert b.folderScan.state == "" and b._entries == []          # nothing added


def test_a_copy_of_a_listed_book_is_held_until_he_chooses(make_backend, tmp_path):
    original = make_book(tmp_path / f"{COC_TB}.pdf")
    b = make_backend()
    (e1,) = b.add_paths([original])
    assert wait_until(lambda: ready(b, e1)) and e1.state == BookState.READY
    copy = shutil.copy(original, tmp_path / "Scan 0001.pdf")
    (e2,) = b.add_paths([copy])
    b.selectBook(b._entries.index(e2))
    assert wait_until(lambda: e2.state == BookState.HELD, timeout=20), e2.state
    assert b.bookHeld and e2.duplicate is not None
    assert b.bookDuplicate and e2.duplicate.message in b.bookDuplicate
    assert not e2.has_plan                                        # nothing analysed while held
    b.addAnyway()                                                 # "Add anyway"
    assert wait_until(lambda: ready(b, e2)) and e2.state == BookState.READY and e2.has_plan
    (e3,) = b.add_paths([shutil.copy(original, tmp_path / "Scan 0002.pdf")])
    b.selectBook(b._entries.index(e3))
    assert wait_until(lambda: e3.state == BookState.HELD, timeout=20)
    b.skipHeld()                                                  # "Skip it": off the list, file kept
    assert e3 not in b._entries and (tmp_path / "Scan 0002.pdf").is_file()


def test_export_goes_to_the_coc_tree_and_is_remembered(make_backend, tmp_path):
    from splitplus.library import coc_export_target
    out = tmp_path / "out"
    lib_path = tmp_path / "history.json"
    b = make_backend(library=Library.open(lib_path))
    b.settings.output_dir = str(out)
    pdf = make_book(tmp_path / f"{COC_TB}.pdf")
    (e,) = b.add_paths([pdf])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    for s in e.plan.sections:
        s.certainty = Certainty.SURE
    e.page_doubts = []
    b._refresh_plan()
    coc_dir, opts = coc_export_target(pdf, out, mirror_tree=True)
    assert opts.book_subfolder and coc_dir == out / "12A" / "TB"    # his BOOKS tree: class, then type
    expected_dir = coc_dir / COC_TB
    assert b.exportTarget == str(expected_dir)
    finished = []
    b.exportFinished.connect(lambda text, ok: finished.append(ok))
    b.requestExport()
    assert wait_until(lambda: finished, timeout=60) and finished == [True]
    assert b.lastExportFolder == str(expected_dir)
    assert any(expected_dir.glob("*.pdf"))
    assert wait_until(lambda: b.history.count == 1, timeout=10)  # listed under History
    assert Library.open(lib_path).find_fingerprint(e.plan.fingerprint) is not None
    # the same book added again, later, is recognised as split before
    b2 = make_backend(library=Library.open(lib_path))
    (again,) = b2.add_paths([pdf])
    assert wait_until(lambda: again.state == BookState.HELD, timeout=20), again.state
    assert "split" in b2.bookDuplicate.lower()


def test_coc_folders_off_keeps_the_flat_layout(make_backend, tmp_path):
    b = make_backend()
    b.settings.output_dir = str(tmp_path / "out")
    b.setCocFolders(False)
    (e,) = b.add_paths([make_book(tmp_path / f"{COC_TB}.pdf")])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    assert b.exportTarget == str(tmp_path / "out" / COC_TB)


def test_output_tab_settings_persist(qapp, make_backend, tmp_path):
    path = tmp_path / "settings.json"
    b = make_backend(settings_path=path)
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    win.findChild(QObject, "ribbon").setProperty("current", 3)    # the Output tab
    QTest.qWait(100)
    assert b.cocFolders and not b.includeFrontMatter
    QMetaObject.invokeMethod(win.findChild(QObject, "cocFoldersCheck"), "activate")
    QMetaObject.invokeMethod(win.findChild(QObject, "frontMatterCheck"), "activate")
    b.setDarkLook(True)
    b.setRibbonCollapsed(True)
    b.setSidebarFolded(True)
    b.setNaming(1)
    s = Settings.load(path)
    assert (s.coc_folders, s.include_front_matter, s.dark, s.ribbon_collapsed, s.sidebar_folded) == \
           (False, True, True, True, True)
    b2 = make_backend(settings_path=path)
    assert (b2.cocFolders, b2.includeFrontMatter, b2.darkLook, b2.ribbonCollapsed, b2.sidebarFolded,
            b2.namingIndex) == (False, True, True, True, True, 1)
    b.setDarkLook(False)                                          # leave the app's look as it was
    engine.deleteLater()


# ---------------------------------------------------------------- sub-sections, rescan list, new Output settings

def _with_parts(path, plan, progress=None, cancel=None):
    """A stand-in for find_subsections: the second chapter gets three parts, one of them doubtful."""
    import copy
    from splitplus.models import SubKind, SubSection
    out = copy.deepcopy(plan)
    ch = [s for s in out.sections if s.kind == SectionKind.CHAPTER][1]
    a = ch.start_page
    ch.subsections = [SubSection(a, 0.0, SubKind.THEORY, "Theory", Certainty.SURE, "", "Theory"),
                      SubSection(a + 1, 0.4, SubKind.OBJECTIVE, "MCQs", Certainty.CHECK,
                                 "heading read as 'MCQ'", "MCQs"),
                      SubSection(a + 3, 0.0, SubKind.ANSWERS, "Answers", Certainty.SURE, "", "Answers")]
    return out


def _report(path, plan_pages=12):
    from splitplus.quality import QualityReport, RescanItem
    return QualityReport(str(path), plan_pages, page_labels=[""] + [str(n) for n in range(1, plan_pages)],
                         rescan=[RescanItem(3, "2", "Text cut off at the left edge"),
                                 RescanItem(7, "6-7", "Printed pages 6-7 are missing")])


def test_parts_are_found_in_the_background_and_reach_chapters_and_needs_you(make_backend, tmp_path):
    names = []

    def finder(path, plan, progress, cancel):
        names.append(threading.current_thread().name)
        return _with_parts(path, plan)

    b = make_backend(part_finder=finder, inspector=lambda p, pr, c: _report(p))
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    assert names and names[0] != threading.main_thread().name and names[0].startswith("splitplus-")
    assert e.parts_done and not e.parts_running
    row = b._sections.rows[1]
    assert row["subCount"] == 3
    assert [(p["title"], p["kind"], p["rangeText"], p["check"]) for p in row["subsections"]] == [
        ("Theory", "Theory", "pp. 5–6", False), ("MCQs", "Objective questions", "pp. 6–7", True),
        ("Answers", "Answers", "p. 8", False)]
    # a guessed part is no question while parts are bookmarks inside the chapter (8 Dec 2026)
    assert not [r for r in b._needs.rows if r["kind"] == "part"] and b.partDoubtCount == 0
    assert b.needsCount == e.section_doubts() + len(e.page_doubts)
    b.setSubsectionFiles(True)               # parts become files of their own: now it is asked
    parts = [r for r in b._needs.rows if r["kind"] == "part"]
    assert len(parts) == 1 and parts[0]["page"] == 6 and "MCQs" in parts[0]["title"]
    assert "not sure" in parts[0]["why"] and b.partDoubtCount == 1
    assert b.needsCount == e.section_doubts() + 1 + len(e.page_doubts)
    confirms = []
    b.setOutputFolder(str(tmp_path / "out"))
    b.confirmExport.connect(confirms.append)
    b.requestExport()
    assert confirms and "1 part are" in confirms[-1]
    b.setSubsectionFiles(False)
    assert b.partDoubtCount == 0
    b.requestExport()
    assert " part" not in confirms[-1]


def test_a_failing_part_search_leaves_the_chapters_usable(make_backend, tmp_path):
    def finder(path, plan, progress, cancel):
        raise RuntimeError("boom")

    b = make_backend(part_finder=finder)
    seen = []
    b.message.connect(seen.append)
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    assert not e.parts_running and not e.parts_done and b.sectionCount > 0
    assert any("parts inside the chapters" in m for m in seen)


def test_an_edit_while_the_parts_are_searched_makes_it_search_again(make_backend, tmp_path):
    gate, calls = threading.Event(), []

    def finder(path, plan, progress, cancel):
        calls.append(1)
        if len(calls) == 1:
            gate.wait(30)
        return _with_parts(path, plan)

    b = make_backend(part_finder=finder)
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: calls and e.has_plan)
    e.plan.sections[0].included = not e.plan.sections[0].included      # he edits while it runs
    gate.set()
    assert wait_until(lambda: ready(b, e) and e.parts_done)
    assert len(calls) == 2 and e.parts_done                            # the stale answer was not used


def test_the_real_part_finder_runs_on_a_real_book(make_backend, tmp_path):
    b = make_backend()
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    assert e.parts_done and not e.parts_running and e.plan.check() == []


def test_rescan_rows_come_from_the_page_checks_and_export(make_backend, tmp_path):
    b = make_backend(inspector=lambda p, pr, c: _report(p))
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert b.rescanCount == 0
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    old = ("page", "printed", "why", "where")             # 2.10 adds each row's fix (test_page_fix_ui.py)
    assert [{k: r[k] for k in old} for r in b._rescan.rows] == [
        {"page": 3, "printed": "2", "why": "Text cut off at the left edge", "where": ""},
        {"page": 7, "printed": "6-7", "why": "Printed pages 6-7 are missing", "where": ""}]
    assert b.rescanFileName == "book - Rescan list.csv"
    seen = []
    b.message.connect(seen.append)
    written = b.exportRescanList(QUrl.fromLocalFile(str(tmp_path / "lists" / "rescan.csv")))
    assert written == str(tmp_path / "lists" / "rescan.csv")
    assert "7,6-7,Printed pages 6-7 are missing" in (tmp_path / "lists" / "rescan.csv").read_text("utf-8-sig")
    assert not list((tmp_path / "lists").glob("*.tmp"))                # written safely: no leftovers
    txt = b.exportRescanList(QUrl.fromLocalFile(str(tmp_path / "lists" / "rescan.txt")))
    assert "PDF page 3 (printed 2): Text cut off at the left edge" in open(txt, encoding="utf-8").read()
    assert b.exportRescanList(QUrl.fromLocalFile(str(tmp_path / "lists" / "noext"))).endswith("noext.csv")
    assert any(m.startswith("List of bad pages saved") for m in seen)


def test_new_output_settings_round_trip_and_reach_the_exporter(qapp, make_backend, tmp_path):
    from splitplus.export import ExportOptions
    from splitplus.export.options import MidPage
    path = tmp_path / "settings.json"
    b = make_backend(settings_path=path)
    d = ExportOptions()
    o = b.settings.export_options()                                    # defaults match the exporter's own
    assert (o.bookmarks, o.subsection_files, o.index_file, o.searchable_text, o.mid_page) == \
           (d.bookmarks, d.subsection_files, d.index_file, d.searchable_text, d.mid_page)
    assert (b.bookmarks, b.subsectionFiles, b.indexFile, b.searchableText, b.midPageIndex) == \
           (d.bookmarks, d.subsection_files, d.index_file, d.searchable_text, 0)
    assert b.bookmarksSupported
    b.setBookmarks(False)
    b.setSubsectionFiles(True)
    b.setIndexFile(False)
    b.setSearchableText(True)
    b.setMidPage(1)
    s = Settings.load(path)
    assert (s.bookmarks, s.subsection_files, s.index_file, s.searchable_text, s.mid_page) == \
           (False, True, False, True, "overlap")
    o = s.export_options()
    assert (o.bookmarks, o.subsection_files, o.index_file, o.searchable_text, o.mid_page) == \
           (False, True, False, True, MidPage.OVERLAP)
    b2 = make_backend(settings_path=path)                              # and after a restart
    assert (b2.bookmarks, b2.subsectionFiles, b2.indexFile, b2.searchableText, b2.midPageIndex) == \
           (False, True, False, True, 1)
    path.write_text(json.dumps({"mid_page": "sideways"}), encoding="utf-8")
    assert Settings.load(path).mid_page == "crop"                      # a bad value falls back to the default


def test_output_tab_tick_boxes_are_on_and_save(qapp, make_backend, tmp_path):
    path = tmp_path / "settings.json"
    b = make_backend(settings_path=path)
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    win.findChild(QObject, "ribbon").setProperty("current", 3)
    QTest.qWait(100)
    for name in ("bookmarksCheck", "subsectionFilesCheck", "indexFileCheck", "searchableTextCheck"):
        box = win.findChild(QObject, name)
        assert box is not None and box.property("enabled"), name
    assert win.findChild(QObject, "midPageBox").property("count") == 2
    for name in ("subsectionFilesCheck", "searchableTextCheck", "indexFileCheck", "bookmarksCheck"):
        QMetaObject.invokeMethod(win.findChild(QObject, name), "activate")
    s = Settings.load(path)
    assert (s.subsection_files, s.searchable_text, s.index_file, s.bookmarks) == (True, True, False, False)
    engine.deleteLater()


def test_part_folders_setting_follows_the_exporter(make_backend, tmp_path):
    from splitplus.export import ExportOptions
    from splitplus.ui.settings import part_folders_supported
    path = tmp_path / "settings.json"
    b = make_backend(settings_path=path)
    assert b.partFoldersSupported == part_folders_supported() == ("part_folders" in ExportOptions.__dataclass_fields__)
    assert b.partFolders is False                                 # off unless he ticks it
    b.setPartFolders(True)
    assert Settings.load(path).part_folders is True and make_backend(settings_path=path).partFolders
    if part_folders_supported():                                  # reaches the exporter once it has the option
        assert b.settings.export_options().part_folders is True
        assert ExportOptions().part_folders is False              # same default as the exporter's


# ---------------------------------------------------------------- review 6 Dec 2026: nothing of the book may be lost

def _same(path, plan, progress=None, cancel=None):
    import copy
    return copy.deepcopy(plan)


def _cuts(path, plan, progress=None, cancel=None):
    """A stand-in part search that cuts mid-page: chapter 1 ends 40% down page 4, where
    chapter 2 starts; chapter 2 ends 70% down page 8, where chapter 3 starts."""
    import copy
    out = copy.deepcopy(plan)
    ch = [s for s in out.sections if s.kind == SectionKind.CHAPTER]
    for a, b, page, y in ((ch[0], ch[1], PER, 0.4), (ch[1], ch[2], 2 * PER, 0.7)):
        a.end_page, a.end_y, b.start_page, b.start_y = page, y, page, y
    return out


def _quiet(path, progress, cancel):
    return _report(path)


def _left_out(plan, s, include_front_matter=False) -> bool:
    return not s.included or (s.kind == SectionKind.FRONT_MATTER and not include_front_matter)


def _plan_bands(plan: BookPlan) -> dict[int, list[tuple[float, float, str]]]:
    """Page -> the (y0, y1) bands every section holds of it, worked out from the plan alone."""
    bands = {p: [] for p in range(1, plan.page_count + 1)}
    for s in plan.sections:
        for p in range(s.start_page, s.end_page + 1):
            bands.setdefault(p, []).append((s.start_y if p == s.start_page else 0.0,
                                            s.end_y if p == s.end_page else 1.0, s.title))
    return bands


def _export_bands(book_dir, plan: BookPlan) -> dict[int, list[tuple[float, float, str]]]:
    """Page -> the bands the written files hold (from the manifest), plus what was left out on purpose."""
    man = json.loads((book_dir / MANIFEST_NAME).read_text(encoding="utf-8"))
    bands = {p: [] for p in range(1, plan.page_count + 1)}
    for f in man["files"]:
        cuts = {int(c[0]): (float(c[1]), float(c[2])) for c in f["cut_pages"]}
        for a, z in f["source_pages"]:
            for p in range(a, z + 1):
                bands[p].append((*cuts.get(p, (0.0, 1.0)), f["name"]))
    for s in plan.sections:
        if _left_out(plan, s):
            for p in range(s.start_page, s.end_page + 1):
                bands[p].append((s.start_y if p == s.start_page else 0.0,
                                 s.end_y if p == s.end_page else 1.0, "left out: " + s.title))
    return bands


def _each_region_once(bands) -> None:
    """Every page, top to bottom, is in exactly one band: no gap, no overlap."""
    for p, bs in bands.items():
        at = 0.0
        for y0, y1, who in sorted(bs):
            assert abs(y0 - at) < 1e-3, f"page {p}: {sorted(bs)}"
            at = y1
        assert abs(at - 1.0) < 1e-3, f"page {p}: {sorted(bs)}"


def _chapters(e):
    return [i for i, s in enumerate(e.plan.sections) if s.kind == SectionKind.CHAPTER]


def test_moving_a_cut_boundary_loses_nothing_and_the_export_holds_every_region_once(make_backend, tmp_path):
    """The reviewer's case: chapter 1 ends at (4, 0.4) where chapter 2 starts; 'last page
    earlier' on chapter 1 left the rest of page 3 and the top of page 4 in no file, check()
    said nothing and the export finished DONE."""
    out = tmp_path / "out"
    b = make_backend(part_finder=_cuts, inspector=_quiet)
    b.settings.output_dir = str(out)
    (e,) = b.add_paths([make_book(tmp_path / "Maths Class 11.pdf")])
    assert wait_until(lambda: ready(b, e) and e.parts_done) and e.has_plan
    one, two, _ = _chapters(e)
    secs = e.plan.sections
    assert (secs[one].end_page, secs[one].end_y, secs[two].start_page, secs[two].start_y) == (PER, 0.4, PER, 0.4)
    b.selectSection(one)
    b.nudgeEnd(-1)
    assert (secs[one].end_page, secs[one].end_y) == (PER - 1, 1.0)       # ends at a page break now
    assert (secs[two].start_page, secs[two].start_y) == (PER, 0.0)       # and chapter 2 takes all of page 4
    _each_region_once(_plan_bands(e.plan))
    assert e.plan.check() == []
    for s in secs:
        s.certainty = Certainty.SURE
    e.page_doubts = []
    b._refresh_plan()
    finished, confirms = [], []
    b.exportFinished.connect(lambda text, ok: finished.append((text, ok)))
    b.confirmExport.connect(confirms.append)
    b.requestExport()
    assert confirms == [] and wait_until(lambda: finished, timeout=60)
    assert finished[0][1], finished[0][0]
    _each_region_once(_export_bands(out / "Maths Class 11", e.plan))


def test_every_edit_keeps_the_book_covered_around_part_page_cuts(make_backend, tmp_path):
    import copy
    b = make_backend(part_finder=_cuts, inspector=_quiet)
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: ready(b, e) and e.parts_done) and e.has_plan
    start = copy.deepcopy(e.plan.sections)
    one, two, three = _chapters(e)

    def reset():
        e.plan.sections = copy.deepcopy(start)

    def ok():
        _each_region_once(_plan_bands(e.plan))
        assert e.plan.check() == [], e.plan.check()

    for slot, sel, delta in ((b.nudgeStart, two, -1), (b.nudgeStart, two, 1), (b.nudgeEnd, one, 1),
                             (b.nudgeEnd, one, -1), (b.nudgeEnd, two, 1), (b.nudgeStart, three, -1)):
        reset()
        b.selectSection(sel)
        before = copy.deepcopy(e.plan.sections)
        slot(delta)
        assert e.plan.sections != before, (slot, sel, delta)        # the move happened
        ok()
    reset()                                    # join across a cut: the joined file ends where the next ended
    b.selectSection(one)
    b.mergeWithNext()
    assert len(e.plan.sections) == len(start) - 1
    ok()
    reset()                                    # split a chapter that ends part-way down a page
    b.selectSection(two)
    b.splitSectionAt(PER + 2)
    assert len(e.plan.sections) == len(start) + 1
    ok()
    reset()                                    # leaving a chapter out is on purpose: still covered
    b.selectSection(two)
    b.toggleIncluded()
    ok()


def test_a_move_that_would_leave_pages_in_no_section_is_refused(make_backend, tmp_path):
    b = make_backend(part_finder=_same, inspector=_quiet)
    seen = []
    b.message.connect(seen.append)
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: ready(b, e) and e.parts_done) and e.has_plan
    secs = e.plan.sections
    b.selectSection(0)
    b.nudgeStart(1)                            # nothing before the first section would take page 1
    assert secs[0].start_page == 1 and seen and "in no file" in seen[-1]
    b.selectSection(len(secs) - 1)
    b.nudgeEnd(-1)                             # nor after the last one, the last page
    assert secs[-1].end_page == e.plan.page_count and len(seen) == 2
    assert tiles(e.plan)


def test_splitting_a_chapter_keeps_its_part_and_shares_out_its_parts(make_backend, tmp_path):
    b = make_backend(part_finder=_with_parts, inspector=_quiet)
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: ready(b, e) and e.parts_done) and e.has_plan
    i = _chapters(e)[1]
    a = e.plan.sections[i].start_page
    e.plan.sections[i].part = "Part B: Algebra"
    b.selectSection(i)
    b.splitSectionAt(a + 2)
    first, second = e.plan.sections[i], e.plan.sections[i + 1]
    assert (first.end_page, second.start_page) == (a + 1, a + 2)
    assert first.part == second.part == "Part B: Algebra"
    assert [x.title for x in first.subsections] == ["Theory", "MCQs"]
    assert [x.title for x in second.subsections] == ["Answers"]
    assert e.plan.check() == []


def test_export_while_the_parts_are_still_being_found_warns(make_backend, tmp_path):
    gate = threading.Event()

    def finder(path, plan, progress, cancel):
        gate.wait(30)
        return _same(path, plan)

    b = make_backend(part_finder=finder, inspector=_quiet)
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    try:
        assert wait_until(lambda: e.has_plan and e.parts_running)
        b.setOutputFolder(str(tmp_path / "out"))
        for s in e.plan.sections:
            s.certainty = Certainty.SURE
        e.page_doubts = []
        confirms = []
        b.confirmExport.connect(confirms.append)
        b.requestExport()
        assert confirms and "parts inside the chapters are still being found" in confirms[0], confirms
        assert not b.exporting                 # nothing written until he says yes
    finally:
        gate.set()
    assert wait_until(lambda: ready(b, e) and not e.parts_running)


def test_pages_in_no_section_go_to_needs_you_and_block_export(make_backend, tmp_path):
    b = make_backend(part_finder=_same, inspector=_quiet)
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: ready(b, e) and e.parts_done) and e.has_plan
    two = _chapters(e)[1]
    e.plan.sections[two].start_page += 1       # e.g. a plan edited elsewhere: page 5 in nothing
    b._refresh_plan()
    row = b._needs.rows[0]
    assert row["title"] == "Pages in no file" and row["page"] == PER + 1, row
    assert f"Page {PER + 1} is in no section" in row["why"]
    assert b.needsCount >= 1
    b.selectNeed(0)
    assert b.selectedSection == two            # opens the chapter whose first page takes it back
    seen = []
    b.message.connect(seen.append)
    b.setOutputFolder(str(tmp_path / "out"))
    b.requestExport()
    assert not b.exporting and seen and f"page {PER + 1} is in no section" in seen[-1]
    b.nudgeStart(-1)                           # he takes it back: the row goes, export is allowed
    assert not any(r["title"] == "Pages in no file" for r in b._needs.rows) and tiles(e.plan)


def test_a_suggestion_in_needs_you_can_be_accepted_or_dismissed(make_backend, tmp_path):
    """A contents entry the engine could not place is a row in Needs you: Accept
    cuts the section there under its name (SURE: he decided), Dismiss drops it.
    Neither touches the plan until he clicks."""
    from splitplus.models import Suggestion
    b = make_backend()
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    first = e.plan.sections[1]
    mid = first.start_page + 2
    e.plan.suggestions = [Suggestion(mid, "Worked Examples", "chapter", "listed in the contents", "contents"),
                          Suggestion(None, "Lost Chapter", "chapter", "page not found", "contents")]
    n_sections = len(e.plan.sections)
    b._refresh_plan()
    rows = [r for r in b._needs.rows if r["kind"] == "suggestion"]
    assert [(r["page"], r["actionText"]) for r in rows] == [(mid, "Make it a start"), (0, "")]
    assert "Worked Examples" in rows[0]["title"] and b.needsCount == e.needs_count()
    assert b.suggestionCount == 2          # the Needs-you bar has a button for them (8 Dec 2026)
    n = b.needsCount
    b.selectNeed(rows[0]["needIndex"])
    assert b.needKind == "suggestion" and b.needPage == mid
    b.acceptDoubtHere()
    assert len(e.plan.sections) == n_sections + 1 and tiles(e.plan)
    new = next(s for s in e.plan.sections if s.start_page == mid)
    assert new.title == "Worked Examples" and new.certainty == Certainty.SURE
    assert b.needsCount == n - 1 and len(e.plan.suggestions) == 1
    rows = [r for r in b._needs.rows if r["kind"] == "suggestion"]
    b.selectNeed(rows[0]["needIndex"])
    b.dismissDoubtHere()
    assert e.plan.suggestions == [] and b.needsCount == n - 2 and len(e.plan.sections) == n_sections + 1
    assert b.suggestionCount == 0


def test_his_earlier_fix_comes_back_marked_learned_and_can_be_undone(make_backend, tmp_path):
    """2.1 part 2: the same book analysed again gets his last export's fixes, never silently."""
    from splitplus.library import learned
    b = make_backend()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "book.pdf")
    engine = [s.start_page for s in e.plan.sections]
    b.selectSection(1)
    b.nudgeStart(1)                                   # he moves chapter 2's start a page later
    b.selectSection(2)
    b.toggleIncluded()                                # and leaves chapter 3 out
    mine = [s.start_page for s in e.plan.sections]
    _export(b)
    assert b.learnedText == ""                        # nothing learned on the first pass

    msgs = []
    b.message.connect(msgs.append)
    b.reanalyse()                                     # as if he added the book again:
    assert wait_until(lambda: e.state == BookState.HELD)   # "Seen this book before" first
    b.addAnyway()
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    assert [s.start_page for s in e.plan.sections] == mine
    assert e.plan.sections[2].included is False
    assert e.plan.check() == []
    assert [s.page for s in e.engine_starts] == engine          # his fixes still measured against the engine
    changed = [s for s in e.plan.sections if s.source == learned.SOURCE]
    assert [s.start_page for s in changed] == mine[1:3]
    assert changed[0].certainty == Certainty.SURE               # he moved it: no question about it
    # ... only ticked off: that is no answer to Split+'s doubt about where it begins (24 Dec 2026)
    assert changed[1].certainty == e.engine_plan[0][2].certainty == Certainty.CHECK and changed[1].why
    assert any("learned" in m for m in msgs)                    # a notice, not silent
    assert "learned" in b.learnedText
    assert any("learned" in r["subtitle"] for r in b._sections.rows)

    b.undoLearned()
    assert [s.start_page for s in e.plan.sections] == engine
    assert all(s.included for s in e.plan.sections)
    assert b.learnedText == ""


def test_his_part_lines_and_turns_come_back_with_the_book(make_backend, tmp_path):
    """2.4 (his pick, 9 Dec): the part lines he drew and the pages he turned are kept with
    the export record; the same book opened again gets them back, as his own, with the
    learned notice; Undo learned takes them away again."""
    import pymupdf
    from splitplus.models import SubKind, SubSection
    from splitplus.subsections import cutline
    b = make_backend()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "book.pdf")
    ch = e.plan.sections[1]
    page = ch.start_page + 1
    with pymupdf.open(e.plan.pdf_path) as d:
        y, _ = cutline.snap(cutline.page_gaps(d[page - 1]), 0.5)
    assert y is not None and 0 < y < 1
    ch.subsections.append(SubSection(page, y, SubKind.EXERCISES, "Exercise", short="Exercise", by_hand=True))
    turned = e.plan.sections[2].start_page + 1
    b.selectPage(turned)
    b.turnPage(270)                                   # he turns a page left
    # (11 Dec: the turned page's guesses are read again first; Export asks while that runs)
    assert wait_until(lambda: not e.turns_checking)
    _export(b)

    b.reanalyse()
    assert wait_until(lambda: e.state == BookState.HELD)
    b.addAnyway()
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    hand = [(x.start_page, round(x.start_y, 5), x.short) for s in e.plan.sections for x in s.subsections if x.by_hand]
    assert hand == [(page, round(y, 5), "Exercise")]
    assert b._turn_map() == {str(turned): 270}
    fix = next(f for f in e.plan.fixes if f.page == turned)
    assert fix.reason == "Turned by you."                     # his, so the page checks leave it alone
    assert "learned" in b.learnedText

    b.undoLearned()
    assert not any(x.by_hand for s in e.plan.sections for x in s.subsections)
    assert b._turn_map() == {}


def test_a_remembered_turn_is_the_pages_whole_turn(make_backend, tmp_path, monkeypatch):
    """Review 9 Dec (F2): the turn kept with his part lines is the page's whole turn: it
    replaces a turn already on the page (turns add up), else the line he drew on the
    turned page would be measured on another picture."""
    from splitplus.library import learned
    from splitplus.models import FixKind, PageFix
    from splitplus.ui.models import Backend
    real = Backend._learn

    def learn(self, e, plan):
        starts, snap, _got = real(self, e, plan)
        plan.fixes.append(PageFix(3, FixKind.ROTATE, 180, "Turned for you.", True))   # already on the page
        return starts, snap, learned.Learned(changes=["p. 3: turned right, as you turned it"], origin="book",
                                             turns={3: 90})
    monkeypatch.setattr(Backend, "_learn", learn)
    b = make_backend()
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    assert b._turn_map() == {"3": 90}
    assert [f.reason for f in e.plan.fixes if f.page == 3 and f.kind == FixKind.ROTATE] == ["Turned by you."]


def test_export_all_ready_waits_for_a_look_at_starts_learned_from_other_books(make_backend, tmp_path):
    from splitplus.library.learned import Learned
    b = make_backend()
    e1 = _sure_book(b, tmp_path / "a.pdf")
    e2 = _sure_book(b, tmp_path / "b.pdf", titles=["Probability", "Vectors", "Matrices"])
    b.selectBook(0)
    e2.learned, e2.learned_seen = Learned(["p. 5 -> p. 4"], "publisher"), False
    assert b._is_ready(e1) and not b._is_ready(e2)
    e1.learned, e1.learned_seen = Learned(["p. 5 -> p. 4"], "book"), False   # his own fix of this book
    assert b._is_ready(e1)
    b.selectBook(1)                                   # he has looked at it
    assert b._is_ready(e2)


# ---------------------------------------------------------------- fresh review of 2.1 (7 Dec)

def _learned_book(b, tmp_path):
    """A book exported once with a moved start, then analysed again: his fix comes back learned."""
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "book.pdf")
    b.selectSection(1)
    b.nudgeStart(1)
    _export(b)
    b.reanalyse()
    assert wait_until(lambda: e.state == BookState.HELD)
    b.addAnyway()
    assert wait_until(lambda: ready(b, e) and e.parts_done) and e.learned is not None
    return e


def _sure_parts(path, plan, progress=None, cancel=None):
    out = _with_parts(path, plan)
    for s in out.sections:
        for x in s.subsections:
            x.certainty, x.why = Certainty.SURE, ""
    return out


def test_undo_learned_after_the_parts_search_finds_the_parts_again(make_backend, tmp_path):
    """Review finding 1: Undo learned went back to a copy taken before the parts search, so
    the parts and part-page cuts were lost and never searched for again."""
    b = make_backend(part_finder=_sure_parts, inspector=_quiet)
    e = _learned_book(b, tmp_path)
    assert len(e.plan.sections[_chapters(e)[1]].subsections) == 3
    b.undoLearned()
    assert wait_until(lambda: e.parts_done and not e.parts_running)
    assert len(e.plan.sections[_chapters(e)[1]].subsections) == 3
    assert all(s.source != "learned" for s in e.plan.sections)


def test_a_cancelled_export_is_not_recorded_as_his_choice(make_backend, tmp_path, monkeypatch):
    """Review finding 4: corrections were saved before the export ran, so a plan he stopped
    exporting came back next time as 'learned'."""
    from splitplus.export import ExportResult, ExportStatus
    from splitplus.library import corrections
    from splitplus.ui import backend_export as ui_export
    b = make_backend()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "book.pdf")
    b.selectSection(1)
    b.nudgeStart(1)
    monkeypatch.setattr(ui_export, "export_book",
                        lambda *a, **k: ExportResult(ExportStatus.CANCELLED, "Stopped."))
    finished = []
    b.exportFinished.connect(lambda text, ok: finished.append(ok))
    b.requestExport()
    assert wait_until(lambda: finished) and finished == [False]
    assert corrections.load(e.plan.fingerprint, b._corrections_dir) == {}


def test_the_record_says_which_turns_were_his(make_backend, tmp_path, capsys):
    """16 Dec 2026: the record listed every page turned, the page checks' own turns too, and
    they were read as his work (9 'hand' turns in a book where Split+ had turned them all)."""
    from splitplus.library import corrections
    from splitplus.models import FixKind, PageFix
    from tools import corrections_report
    b = make_backend()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "book.pdf")
    e.plan.fixes.append(PageFix(2, FixKind.ROTATE, 90, "Page was scanned sideways."))      # Split+'s
    e.plan.fixes.append(PageFix(4, FixKind.ROTATE, 90, "Page was scanned sideways."))      # Split+'s, then his
    b.selectSection(1)
    b._turn_pages([3, 4], 90)
    assert wait_until(lambda: e.parts_done and not e.turns_checking, 90)   # else Export asks first
    finished = []
    b.exportFinished.connect(lambda text, ok: finished.append(ok))
    b.requestExport()
    assert wait_until(lambda: finished) and finished == [True]
    rec = corrections.load(e.plan.fingerprint, b._corrections_dir)
    last = rec["sessions"][-1]
    assert last["turns"] == {"2": 90, "3": 90, "4": 180}         # all in force: put back next time
    assert last["turned_by_you"] == [3, 4]
    t = corrections.summary([rec])
    assert t["turned_by_you"] == 2 and t["turns_unknown"] == 0 and t["books_corrected"] == 1
    del last["turned_by_you"]                                   # a record from before 2.9.2
    assert corrections.summary([rec])["turns_unknown"] == 1
    assert corrections_report.main(["--dir", str(corrections.folder(b._corrections_dir))]) == 0
    out = capsys.readouterr().out
    assert "pages you turned 2" in out and "turned by you p3, p4" in out
    assert "whether Split+ or you" not in out


def test_the_report_shows_renamed_chapters_and_unknown_turns(tmp_path, capsys):
    import json
    from splitplus.library import corrections
    from tools import corrections_report
    eng = [corrections.Start(3, "chapter", "Cost")]
    his = [corrections.Start(3, "chapter", "Chapter 6")]
    corrections.record("fp", "Book", 30, eng, his, base=tmp_path, turned_by_you=[7])
    corrections.record("old", "Old book", 30, eng, eng, base=tmp_path, turns={5: 90})
    p = tmp_path / "old.json"
    rec = json.loads(p.read_text(encoding="utf-8"))
    del rec["sessions"][-1]["turned_by_you"]                    # as 2.4 - 2.9.1 wrote it
    p.write_text(json.dumps(rec), encoding="utf-8")
    assert corrections_report.main(["--dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "renamed p3 'Cost' -> 'Chapter 6'" in out and "turned by you p7" in out
    assert "pages you turned 1" in out and "1 book(s) recorded before 2.9.2" in out
    assert "Old book" not in out                                # no fix of his to list


def test_export_all_ready_with_one_book_still_shows_the_summary(make_backend, tmp_path):
    """Review finding 6: with one ready book the skipped list was never shown, and each
    book of a batch opened its own Explorer window."""
    b = make_backend()
    _sure_book(b, tmp_path / "a.pdf")
    e2 = _sure_book(b, tmp_path / "b.pdf", titles=["Probability", "Vectors", "Matrices"])
    e2.plan.sections[1].certainty = Certainty.CHECK          # still needs him
    b._refresh_plan()
    summaries, singles = [], []
    b.batchFinished.connect(summaries.append)
    b.exportFinished.connect(lambda text, ok: singles.append(text))
    b.exportAllReady()
    assert wait_until(lambda: summaries or singles, timeout=60)
    assert summaries and not singles, (summaries, singles)
    assert "1 book exported" in summaries[0] and "Skipped" in summaries[0]
    assert b.opened_folders == []


def test_a_refused_suggestion_is_not_recorded_as_taken(make_backend, tmp_path):
    """Review finding 7: a suggestion inside a paper/scheme pair is refused, but was recorded."""
    from splitplus.models import Suggestion
    b = make_backend()
    e = _sure_book(b, tmp_path / "book.pdf")
    i = _chapters(e)[1]
    s = e.plan.sections[i]
    s.paired_with, e.plan.sections[i + 1].paired_with = i + 1, i
    e.plan.suggestions = [Suggestion(page=s.start_page + 1, title="maybe")]
    b._refresh_plan()
    b.acceptSuggestion(0)
    assert e.suggestions_taken == [] and len(e.plan.suggestions) == 1
