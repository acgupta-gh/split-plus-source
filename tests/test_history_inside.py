"""History finds a chapter or a part by its name, not only a book (feature 24 of the 2.16 audit).

Every record, file and book is made up and lives in tmp_path; no Explorer window and no PDF
program opens (stand-ins). The window test runs in a Python of its own, as in test_history_ui."""
import itertools
import shutil
import tempfile
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import gc  # noqa: E402
import json  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QObject, QPoint, QPointF, Qt, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.export import MANIFEST_NAME  # noqa: E402
from splitplus.library import Library, held, inside  # noqa: E402
from splitplus.library.history import SplitRecord  # noqa: E402
from splitplus.ui import libraryvm  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from tests.test_gap_gather_parts import make_old, split  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp, wait_until  # noqa: E402,F401

PARTS = ["Theory", "MCQs", "Case-Based", "Short Answer", "Long Answer", "Exercises", "Answers"]


def write_record(folder, chapters, *, old=False, files=True):
    """A split book's folder as the exporter leaves it. chapters: (number, title, [part names]); each
    chapter is 20 pages, its parts 2 pages each."""
    folder = Path(folder)
    entries, at = [], 1
    for number, title, parts in chapters:
        stem = f"{folder.name} - Ch-{number:02d} - {title}"
        entries.append({"name": f"{stem}.pdf", "kind": "chapter", "title": title, "part": None, "number": number,
                        "number_text": str(number), "source_pages": [[at, at + 19]], "cut_pages": []})
        for k, p in enumerate(parts):
            e = {"name": f"Ch-{number:02d} - {title}/{p}.pdf", "kind": "subsection", "title": f"{title} - {p}",
                 "part": None, "number": number, "number_text": str(number),
                 "source_pages": [[at + 2 * k, at + 2 * k + 1]], "cut_pages": []}
            if not old:
                e |= {"part_kind": p, "of_chapter": stem}
            entries.append(e)
        at += 20
    folder.mkdir(parents=True, exist_ok=True)
    if files:
        for e in entries:
            path = folder / e["name"]
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"%PDF-1.4")
    (folder / MANIFEST_NAME).write_text(json.dumps({"source": {"fingerprint": folder.name}, "files": entries}),
                                        encoding="utf-8")
    return folder


_NTH = itertools.count()
ABC, DEF, OLD, NOTES = "12A_WB_TB_ABC_2025-26", "11A_WB_TB_DEF_2025-26", "Ledger Drill", "Business Notes"


@pytest.fixture
def shelf(make_backend, request):  # noqa: F811
    """Four split books, the newest last: ABC and DEF with parts, one whose own name has "Ledger",
    and one whose folder has gone."""
    # a folder whose path holds no "ch": the search looks at a book's folder too, and pytest's own folder
    # ("pytest-141/test_a_chapter...") answered "ch 4" for every book on some days (29 Dec 2026)
    plain = Path(tempfile.gettempdir()) / f"inside-{os.getpid()}-{next(_NTH)}"
    plain.mkdir()
    request.addfinalizer(lambda: shutil.rmtree(plain, ignore_errors=True))
    lib = Library.open(plain / "library.json")
    out = plain / "out"
    write_record(out / ABC, [(1, "Goodwill", PARTS), (4, "Ledger", ["Theory", "MCQs"]),
                             (14, "Café Accounts & Costs", [])])
    write_record(out / DEF, [(4, "Goodwill – Résumé", ["Theory", "Case-Based"]), (5, "Trial Balance", [])])
    write_record(out / OLD, [(1, "Journal", []), (2, "Cash Book", [])])
    for day, name in enumerate((ABC, DEF, OLD, NOTES), start=1):
        lib.records.append(SplitRecord(f"fp:{name}", str(plain / "books" / f"{name}.pdf"), str(out / name),
                                       f"2026-12-0{day}T10:00:00", 3))
    lib.save()
    b = make_backend(library=lib)
    b.said, b.revealed = [], []
    b.message.connect(b.said.append)
    b.reveal_file = b.revealed.append
    b.historyVm.refresh()
    return b, b.historyVm, lib, out


def settled(vm):
    """Everything read, and every file on show looked for."""
    assert wait_until(lambda: vm._complete and not vm._looking and not vm._stale and not vm._lane.busy, 20)
    QTest.qWait(30)                     # the last answer is handed over


def search(vm, text):
    vm.setFilter(text)
    settled(vm)
    return [(r["title"], [x["name"] for x in r["lines"]]) for r in vm._model.rows]


# ------------------------------------------------------------------ what is found


def test_a_chapter_is_found_by_its_name_and_books_found_by_name_come_first(shelf):
    b, vm, *_ = shelf
    assert search(vm, "ledger") == [("Ledger Drill", []), ("ABC 2025-26", ["Ch 4 · Ledger"])]
    (line,) = vm._model.rows[1]["lines"]
    assert line["pages"] == "pp. 21–40" and line["chapter"] == "" and line["there"]
    assert search(vm, "trial BALANCE") == [("DEF 2025-26", ["Ch 5 · Trial Balance"])]


def test_a_part_says_its_chapter_and_words_may_be_split_between_them(shelf):
    b, vm, *_ = shelf
    assert search(vm, "mcqs") == [("ABC 2025-26", ["MCQs", "MCQs"])]
    lines = vm._model.rows[0]["lines"]
    assert [x["chapter"] for x in lines] == ["Ch 1 · Goodwill", "Ch 4 · Ledger"]
    assert lines[0]["pages"] == "pp. 3–4"
    assert search(vm, "mcqs ledger") == [("ABC 2025-26", ["MCQs"])]        # any order
    assert vm._model.rows[0]["lines"][0]["chapter"] == "Ch 4 · Ledger"
    assert search(vm, "ledger mcqs goodwill") == []                         # every word must be found
    assert search(vm, "abc goodwill") == [("ABC 2025-26", ["Ch 1 · Goodwill"])]   # a word may be the book's


def test_case_accents_and_spacing_do_not_matter(shelf):
    b, vm, *_ = shelf
    for text in ("cafe", "CAFÉ", "café  accounts", "costs cafe", "accounts and costs"):
        assert search(vm, text) == [("ABC 2025-26", ["Ch 14 · Café Accounts & Costs"])], text
    assert search(vm, "resume") == [("DEF 2025-26", ["Ch 4 · Goodwill – Résumé"])]
    for text in ("case based", "casebased", "Case-Based", "CASE   based"):
        assert [x[1] for x in search(vm, text)] == [["Case-Based"], ["Case-Based"]], text


def test_a_chapter_is_found_by_its_number(shelf):
    b, vm, *_ = shelf
    for text in ("ch 4", "Ch4", "chapter 04", "Ch-4"):
        assert search(vm, text) == [("DEF 2025-26", ["Ch 4 · Goodwill – Résumé"]),
                                    ("ABC 2025-26", ["Ch 4 · Ledger"])], text        # never 14
    assert search(vm, "4 ledger")[-1] == ("ABC 2025-26", ["Ch 4 · Ledger"])
    assert search(vm, "ch 4 mcqs") == [("ABC 2025-26", ["MCQs"])]


def test_at_most_five_lines_then_and_n_more(shelf):
    b, vm, lib, out = shelf
    write_record(out / OLD, [(n, f"Goodwill {n}", []) for n in range(1, 9)])
    assert search(vm, "goodwill")[0] == ("Ledger Drill", [f"Ch {n} · Goodwill {n}" for n in range(1, 6)])
    assert [r["more"] for r in vm._model.rows] == [3, 0, 0]


def test_an_empty_search_is_as_it_was(shelf):
    b, vm, *_ = shelf
    before = [dict(r) for r in vm._model.rows]
    assert vm._lane is None and vm.insideText == ""         # nothing is read before he searches
    search(vm, "goodwill")
    vm.setFilter("")
    assert vm._model.rows == before and vm.insideText == ""
    assert all(r["lines"] == [] and r["more"] == 0 for r in before)
    assert [r["title"] for r in before] == ["Business Notes", "Ledger Drill", "DEF 2025-26", "ABC 2025-26"]
    vm.setFilter("..")                                       # no word in it: not a search inside
    assert not vm.looking and vm.insideText == ""


def test_sort_by_name_keeps_the_books_found_by_name_first(shelf):
    b, vm, *_ = shelf
    vm.setSortByName(True)
    assert [x[0] for x in search(vm, "goodwill")] == ["ABC 2025-26", "DEF 2025-26"]
    assert [x[0] for x in search(vm, "ledger")] == ["Ledger Drill", "ABC 2025-26"]


def test_the_newest_split_into_a_folder_has_the_lines(shelf):
    b, vm, lib, out = shelf
    lib.records.append(SplitRecord(f"fp:{ABC}", str(out / f"{ABC}.pdf"), str(out / ABC).upper(),
                                   "2026-12-09T10:00:00", 9))
    vm.refresh()
    assert search(vm, "trial ledger") == []
    assert [r["dateText"] for r in vm._model.rows] == []
    search(vm, "mcqs")
    assert [(r["dateText"], len(r["lines"])) for r in vm._model.rows] == [("9 Dec 2026", 2)]


def test_records_of_real_exports_the_newest_and_the_older_kind(make_backend, tmp_path):  # noqa: F811
    lib = Library.open(tmp_path / "library.json")
    book = [("Goodwill", 6, [(1, "Theory"), (3, "MCQs"), (5, "Short Answer")]), ("Ledger", 2, [])]
    new, old = split(tmp_path, "Alpha", book), split(tmp_path, "Beta", book)
    make_old(old)                                   # as 2.15 wrote it: no part_kind, no of_chapter
    for day, folder in enumerate((old, new), start=1):
        lib.records.append(SplitRecord(folder.name, f"{folder.name}.pdf", str(folder), f"2026-12-0{day}T10:00:00", 5))
    b = make_backend(library=lib)
    vm = b.historyVm
    both = "MCQs (Multiple Choice Questions)"       # his list's name, and the book's own words
    assert search(vm, "mcqs goodwill") == search(vm, "multiple choice") == [("Alpha", [both]), ("Beta", [both])]
    for r in vm._model.rows:
        (line,) = r["lines"]
        assert line["chapter"] == "Ch 1 · Goodwill" and line["pages"] == "pp. 3–4"
        assert Path(line["file"]).is_file() and line["there"]
    assert search(vm, "ledger") == [("Alpha", ["Ch 2 · Ledger"]), ("Beta", ["Ch 2 · Ledger"])]


# ------------------------------------------------------------------ what cannot be read


def test_unread_books_keep_their_row_and_are_counted(shelf, monkeypatch):
    b, vm, lib, out = shelf
    assert search(vm, "journal") == [("Ledger Drill", ["Ch 1 · Journal"])]
    assert vm.insideText == "1 book could not be searched inside" and "Business Notes" in vm.insideWhy
    assert search(vm, "business") == [("Business Notes", [])]               # its own name is still found
    monkeypatch.setattr(libraryvm, "LOOK_AGAIN_S", 0)
    damaged = out / DEF / MANIFEST_NAME
    damaged.write_text("{ not a record", encoding="utf-8")
    (out / OLD / MANIFEST_NAME).unlink()
    lib.records.append(SplitRecord("fp:x", "Far Away.pdf", "\\\\?\\Q:\\no such drive\\Far Away", "2026-12-08T10:00:00", 1))
    lib.records.append(SplitRecord("fp:y", "No Folder.pdf", "", "2026-12-07T10:00:00", 1))
    before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
    vm.refresh()
    assert search(vm, "goodwill") == [("ABC 2025-26", ["Ch 1 · Goodwill"])]
    assert vm.insideText == "5 books could not be searched inside"
    assert search(vm, "def") == [("DEF 2025-26", [])]
    assert {p: p.read_bytes() for p in out.rglob("*") if p.is_file()} == before      # nothing written


def test_odd_entries_cost_only_themselves(shelf, monkeypatch):
    b, vm, lib, out = shelf
    monkeypatch.setattr(libraryvm, "LOOK_AGAIN_S", 0)
    path = out / OLD / MANIFEST_NAME
    data = json.loads(path.read_text(encoding="utf-8"))
    data["files"] += [None, 7, {"name": None}, {"name": "x.pdf"}, {"name": "y.pdf", "source_pages": "?", "title": None},
                      {"name": "z.pdf", "kind": "subsection", "title": "Lost - Part"}]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert search(vm, "journal") == [("Ledger Drill", ["Ch 1 · Journal"])]
    assert search(vm, "lost") == [("Ledger Drill", ["Lost - Part"])]


def test_a_held_record_is_not_damaged_and_is_read_when_it_is_free(shelf, monkeypatch):
    b, vm, lib, out = shelf
    monkeypatch.setattr(libraryvm, "LOOK_AGAIN_S", 0)
    real, holding = held.read_text, [True]

    def read_text(path, tries=None):
        if holding[0] and ABC in str(path):
            raise held.Busy("in use")
        return real(path, tries)
    monkeypatch.setattr(held, "read_text", read_text)
    assert search(vm, "ledger") == [("Ledger Drill", [])]
    assert vm.insideText == "2 books could not be searched inside"
    holding[0] = False
    assert search(vm, "ledger ") == [("Ledger Drill", []), ("ABC 2025-26", ["Ch 4 · Ledger"])]
    assert vm.insideText == "1 book could not be searched inside"


# ------------------------------------------------------------------ how it is read


def test_records_are_read_once_never_on_the_window_s_thread(shelf, monkeypatch):
    b, vm, lib, out = shelf
    monkeypatch.setattr(libraryvm, "LOOK_AGAIN_S", 0)
    reads, checks = [], []
    real, isfile = inside.read_record, os.path.isfile
    monkeypatch.setattr(inside, "read_record", lambda f, *a: (reads.append((Path(f).name, threading.current_thread())),
                                                              real(f, *a))[1])
    monkeypatch.setattr(os.path, "isfile", lambda p: (checks.append(threading.current_thread()), isfile(p))[1])
    for text in ("g", "go", "goo", "goodwill", "ledger", "", "mcqs"):
        search(vm, text)
    assert sorted(n for n, _ in reads) == sorted((ABC, DEF, OLD))
    assert checks and threading.main_thread() not in {t for _, t in reads} | set(checks)
    write_record(out / DEF, [(1, "Bills of Exchange", [])])            # split again: this one is read again
    assert search(vm, "bills") == [("DEF 2025-26", ["Ch 1 · Bills of Exchange"])]
    assert [n for n, _ in reads].count(DEF) == 2 and len(reads) == 4


def test_a_look_that_fails_is_said_and_tried_again(shelf, monkeypatch):
    b, vm, *_ = shelf
    monkeypatch.setattr(libraryvm, "LOOK_AGAIN_S", 0)
    with monkeypatch.context() as m:
        m.setattr(vm._insides, "look", lambda *a: 1 / 0)
        assert search(vm, "ledger") == [("Ledger Drill", [])]
        assert not vm.looking and vm.insideText == "4 books could not be searched inside"
    assert search(vm, "ledger ")[1] == ("ABC 2025-26", ["Ch 4 · Ledger"])


def test_a_late_answer_to_an_old_search_is_dropped(shelf, monkeypatch):
    b, vm, lib, out = shelf
    search(vm, "goodwill")
    (gone,) = [p for p in (out / ABC).rglob("*.pdf") if p.name.endswith("Ledger.pdf")]
    gone.unlink()
    gate, isfile = threading.Event(), os.path.isfile
    asked = []

    def slow(p):
        asked.append(str(p))
        gate.wait(20)
        return isfile(p)
    monkeypatch.setattr(libraryvm.os.path, "isfile", slow)
    drawn = []
    vm.setFilter("ledger")
    assert wait_until(lambda: asked, 10)                     # the worker is on "ledger"...
    vm.setFilter("mcqs")                                      # ... when he types on
    vm.changed.connect(lambda: drawn.append(vm.filterText))
    answers = []
    real = vm._checked
    monkeypatch.setattr(vm, "_checked", lambda gen, got: (answers.append((gen == vm._gen, got)), real(gen, got)))
    gate.set()
    settled(vm)
    assert [ok for ok, _ in answers] == [False, True]        # the first was an old search's
    assert str(gone) not in {str(p) for paths in vm._there for p in paths} and vm.filterText == "mcqs"
    vm.setFilter("ledger")
    settled(vm)
    assert [x["there"] for x in vm._model.rows[1]["lines"]] == [False]


def test_a_long_first_look_shows_what_it_has_and_says_it_is_looking(shelf, monkeypatch):
    b, vm, *_ = shelf
    monkeypatch.setattr(inside, "NEWS_S", 0)
    gate, real = threading.Event(), inside.read_record

    def slow(folder, *a):
        if ABC in str(folder):
            gate.wait(20)
        return real(folder, *a)
    monkeypatch.setattr(inside, "read_record", slow)
    vm.setFilter("goodwill")                                  # newest first: DEF is read, ABC is waited for
    assert vm.looking and vm.insideText.startswith("Looking inside")
    assert wait_until(lambda: [r["title"] for r in vm._model.rows] == ["DEF 2025-26"], 10)
    assert vm.looking
    gate.set()
    settled(vm)
    assert not vm.looking and [r["title"] for r in vm._model.rows] == ["DEF 2025-26", "ABC 2025-26"]


def test_300_books_of_60_files_do_not_slow_typing(make_backend, tmp_path):  # noqa: F811
    lib = Library.open(tmp_path / "library.json")
    for n in range(300):
        folder = write_record(tmp_path / "many" / f"Book {n:03d}",
                              [(c, f"Chapter about Topic {c}", PARTS[:5]) for c in range(1, 11)], files=False)
        lib.records.append(SplitRecord(f"fp:{n}", f"{folder.name}.pdf", str(folder),
                                       f"2026-11-01T10:{n // 60:02d}:{n % 60:02d}", 60))
    vm = make_backend(library=lib).historyVm
    search(vm, "nothing yet")
    slowest = 0.0
    for text in ("t", "to", "topic", "topic 7", "topic 7 mcqs", "case based"):
        t = time.perf_counter()
        vm.setFilter(text)
        slowest = max(slowest, time.perf_counter() - t)
    assert vm.shownCount == 300
    print("slowest key:", round(slowest * 1000), "ms")
    assert slowest < 0.6                                     # about 60 ms on a quiet PC


def test_closing_while_it_reads_leaves_nothing_running(shelf, monkeypatch):
    b, vm, *_ = shelf
    gate, real, reads = threading.Event(), inside.read_record, []

    def slow(folder, *a):
        reads.append(folder)
        gate.wait(20)
        return real(folder, *a)
    monkeypatch.setattr(inside, "read_record", slow)
    shown = []
    vm.setFilter("goodwill")
    assert wait_until(lambda: reads, 10)
    vm.changed.connect(lambda: shown.append(1))
    b.shutdown()
    gate.set()
    vm._lane.join(5)
    assert not vm._lane._thread.is_alive() and len(reads) == 1      # the book in hand, no other
    QTest.qWait(50)
    gc.collect()
    assert shown == []
    vm.setFilter("ledger")                                           # a last key: asks for nothing
    assert vm._lane._q.empty()


# ------------------------------------------------------------------ the files


def test_a_line_shows_its_file_in_the_folder_and_opens_it(shelf):
    b, vm, lib, out = shelf
    search(vm, "ledger mcqs")
    path = vm._model.rows[0]["lines"][0]["file"]
    assert path == str(out / ABC / "Ch-04 - Ledger" / "MCQs.pdf")
    vm.showFile(path)
    assert b.revealed == [path]
    vm.openFile(path)
    assert b.opened_folders == [path] and b.said == []


def test_a_file_gone_since_is_greyed_and_never_opened(shelf):
    b, vm, lib, out = shelf
    path = out / ABC / "Ch-04 - Ledger" / "MCQs.pdf"
    search(vm, "ledger mcqs")
    path.unlink()                                              # while it is on the screen
    vm.openFile(str(path))
    vm.showFile(str(path))
    assert b.revealed == [] and b.opened_folders == [] and "not there any more" in b.said[0]
    assert vm._model.rows[0]["lines"][0]["there"] is False
    search(vm, "ledger")
    search(vm, "mcqs")                                         # and found gone by looking
    assert [(x["chapter"], x["there"]) for x in vm._model.rows[0]["lines"]] == [
        ("Ch 1 · Goodwill", True), ("Ch 4 · Ledger", False)]
    path.write_bytes(b"%PDF-1.4")                              # put back: offered again
    search(vm, "mcqs ledger")
    assert vm._model.rows[0]["lines"][0]["there"] is True


def test_a_chapter_cut_by_the_size_limit_is_one_line(shelf, monkeypatch):
    b, vm, lib, out = shelf
    path = out / OLD / MANIFEST_NAME
    files = [{"name": f"Big - Ch-03 - Cash Flow - Part {k}.pdf", "kind": "chapter", "title": f"Cash Flow (Part {k})",
              "part": k, "number": 3, "number_text": "III", "source_pages": [[k * 10, k * 10 + 9]]} for k in (1, 2)]
    path.write_text(json.dumps({"files": files}), encoding="utf-8")
    (out / OLD / files[1]["name"]).write_bytes(b"%PDF-1.4")          # only its second piece is there
    assert search(vm, "cash flow") == [("Ledger Drill", ["Ch 3 · Cash Flow"])]
    (line,) = vm._model.rows[0]["lines"]
    assert line["pages"] == "pp. 10–29" and line["there"] and line["file"].endswith("Part 2.pdf")
    assert search(vm, "iii cash")[0][1] == ["Ch 3 · Cash Flow"]


# ------------------------------------------------------------------ the window

QML_CHILD = "SPLITPLUS_HISTORY_INSIDE_CHILD"


def test_the_window_in_its_own_process():
    """In a fresh Python, for the reason test_history_ui gives."""
    test = f"{Path(__file__).resolve()}::test_type_in_the_box_and_use_a_line"
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", test],
                       cwd=str(Path(__file__).resolve().parents[1]), env={**os.environ, QML_CHILD: "1"},
                       capture_output=True, text=True, timeout=200)
    assert r.returncode == 0 and "1 passed" in r.stdout, r.stdout[-3000:] + r.stderr[-2000:]


def _all(item, name):
    out = [item] if item.objectName() == name and item.isVisible() else []
    for c in item.childItems():
        out += _all(c, name)
    return out


def _click(win, item, button=Qt.MouseButton.LeftButton, at=None):
    x, y = at or (item.width() / 2, item.height() / 2)
    p = item.mapToItem(win.contentItem(), QPointF(x, y))
    QTest.mouseClick(win, button, Qt.KeyboardModifier.NoModifier, QPoint(int(p.x()), int(p.y())))
    QTest.qWait(120)


@pytest.mark.skipif(not os.environ.get(QML_CHILD), reason="runs in its own process (the test above)")
def test_type_in_the_box_and_use_a_line(qapp, shelf):  # noqa: F811
    b, vm, lib, out = shelf
    (out / ABC / "Ch-04 - Ledger" / "MCQs.pdf").unlink()
    write_record(out / DEF, [(n, f"Goodwill and other things with a very long name indeed, number {n}", ["MCQs"])
                             for n in range(1, 9)])
    problems = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)
    qInstallMessageHandler(handler)
    try:
        engine, _ = create_engine(qapp, backend=b)
        win = engine.rootObjects()[0]
        win.resize(1266, 689)
        win.setProperty("view", 4)
        QTest.qWait(300)
        root = win.contentItem()
        box = win.findChild(QObject, "historySearch")
        hint = box.property("placeholderText")
        assert all(w in hint for w in ("book", "chapter", "part"))
        rows = [r for r in win.findChild(QObject, "historyList").property("contentItem").childItems()
                if r.property("headHeight")]
        assert [r.height() for r in rows] == [56] * 4 and _all(root, "historyLine") == []

        _click(win, box)
        assert box.property("activeFocus")
        for key in "mcqs":
            QTest.keyClick(win, key)
        settled(vm)
        QTest.qWait(100)
        assert vm.filterText == "mcqs" and vm.shownCount == 2
        lines = _all(root, "historyLine")
        assert len(lines) == 7                                   # DEF 5 of 8, ABC 2
        (more,) = _all(root, "historyLinesMore")
        assert more.property("text") == "and 3 more"
        inside_text = win.findChild(QObject, "historyInside")
        assert inside_text.property("text") == "1 book could not be searched inside"
        for x in lines + [more, inside_text, *_all(root, "historySortName")]:       # nothing runs off the window
            right = x.mapToItem(root, QPointF(x.width(), 0)).x()
            assert right <= 1266
        for button in _all(root, "historyOpenBook"):              # the book's own row is where it was, above its lines
            holder = button
            while not holder.property("headHeight"):
                holder = holder.parentItem()
            top = button.mapToItem(holder, QPointF(0, 0)).y()
            assert holder.height() > 56 and abs(top + button.height() / 2 - 28) <= 2
        assert box.property("activeFocus")                       # and he can type on

        gone = _all(root, "historyLineGone")
        assert len(gone) == 1
        good, dead = lines[5], lines[6]
        path = str(out / ABC / "Ch-01 - Goodwill" / "MCQs.pdf")
        _click(win, good)
        assert b.revealed == [path] and b.listed_paths() == [] and win.property("view") == 4
        good.forceActiveFocus()
        QTest.keyClick(win, Qt.Key.Key_Return)
        QTest.keyClick(win, Qt.Key.Key_Space)
        assert b.revealed == [path] * 3
        # greyed: a click does nothing, and does not reach the book's row either
        _click(win, dead)
        _click(win, more)
        assert b.revealed == [path] * 3 and b.listed_paths() == [] and b.said == [] and win.property("view") == 4

        menu = win.findChild(QObject, "historyLineMenu")
        _click(win, good, Qt.MouseButton.RightButton, at=(60, 14))
        assert wait_until(lambda: menu.property("opened"), 5)
        assert not win.findChild(QObject, "historyRowMenu").property("visible")
        entries = {e.property("text"): e for e in (win.findChild(QObject, "historyLineOpen"),
                                                   win.findChild(QObject, "historyLineFolder"))}
        assert list(entries) == ["Open the file", "Show in folder"] and menu.property("count") == 2
        _click(win, entries["Open the file"])
        assert b.opened_folders == [path]
        assert wait_until(lambda: not menu.property("visible"), 5)
        _click(win, good, Qt.MouseButton.RightButton, at=(60, 14))
        assert wait_until(lambda: menu.property("opened"), 5)
        _click(win, entries["Show in folder"])
        assert b.revealed == [path] * 4
        assert wait_until(lambda: not menu.property("visible"), 5)
        _click(win, dead, Qt.MouseButton.RightButton, at=(60, 14))
        assert wait_until(lambda: menu.property("opened"), 5)
        assert [e.property("enabled") for e in entries.values()] == [False, False]
        QTest.keyClick(win, Qt.Key.Key_Escape)
        assert wait_until(lambda: not menu.property("visible"), 5)

        # its file goes while the line is on the screen: a click says so and greys it, nothing opens
        Path(path).unlink()
        _click(win, good)
        assert "not there any more" in b.said[-1] and b.revealed == [path] * 4
        assert wait_until(lambda: len(_all(root, "historyLineGone")) == 2, 5)

        # the row itself is as it was: right-click its own menu, a click opens the book (gone: he is told)
        row = next(r for r in _all(root, "historyLine")[0].parentItem().parentItem().parentItem().childItems()
                   if r.property("headHeight"))
        _click(win, row, Qt.MouseButton.RightButton, at=(300, 28))
        row_menu = win.findChild(QObject, "historyRowMenu")
        assert wait_until(lambda: row_menu.property("opened"), 5)
        QTest.keyClick(win, Qt.Key.Key_Escape)
        assert wait_until(lambda: not row_menu.property("visible"), 5)
        _click(win, row, at=(300, 28))
        assert "no longer at" in b.said[-1]

        _click(win, box)
        QTest.keyClick(win, Qt.Key.Key_Escape)                   # out of the search: as before it
        QTest.qWait(100)
        assert vm.filterText == "" and vm.shownCount == 4 and _all(root, "historyLine") == []
        assert problems == []
        engine.deleteLater()
    finally:
        qInstallMessageHandler(None)
