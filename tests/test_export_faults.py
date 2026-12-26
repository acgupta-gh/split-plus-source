"""Five small faults that spoiled or stopped an export (26 Dec 2026): a long chapter name with parts,
a part with no name, old copies in By chapter, a page move a later edit breaks, and the
unfinished file a crash leaves behind. Made-up books only; nothing outside tmp_path."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pymupdf
import pytest

from splitplus.export import ExportOptions, export_book, naming, safewrite
from splitplus.fingerprint import fingerprint
from splitplus.library.chapters import MadeFiles, collect_chapter_folders
from splitplus.models import BookPlan, Section, SectionKind, SubSection
from tests.test_gap_gather_parts import ABC, DEF, names, own_appdata, part, placed, split  # noqa: F401

LONG = "Accounting for Partnership Firms " * 6


def out_of_length(tmp: Path, n: int) -> Path:
    """A folder under tmp whose full path is n characters long."""
    left = n - len(str(tmp)) - 1
    assert left > 0
    return tmp / ("d" * left)


def book(tmp: Path, title: str, subs, name: str = "B") -> tuple[Path, BookPlan]:
    pdf = tmp / f"{name}.pdf"
    doc = pymupdf.open()
    for i in range(1, 7):
        doc.new_page(width=300, height=400).insert_text((30, 50), f"PAGE {i}", fontsize=12)
    doc.save(str(pdf))
    doc.close()
    return pdf, BookPlan(str(pdf), fingerprint(pdf), 6, sections=[
        Section(1, 6, SectionKind.CHAPTER, title, "2", subsections=subs)])


def pages_in(files) -> list[str]:
    out = []
    for f in files:
        with pymupdf.open(f.path) as d:
            out += [d[i].get_text().strip() for i in range(d.page_count)]
    return out


# ------------------------------------------------------------------ 1. path too long
@pytest.mark.parametrize("length", [120, 150, 170, 185])
def test_a_long_chapter_name_exports_with_its_parts(tmp_path, length):
    pdf, plan = book(tmp_path, LONG, [part(1, "Theory"), part(3, "MCQs"), part(5, "Exercises")])
    out = out_of_length(tmp_path, length)
    r = export_book(plan, pdf, out, ExportOptions(subsection_files=True, book_subfolder=False))
    assert r.ok, r.message
    subs = [f for f in r.files if f.kind == "subsection"]
    assert pages_in(subs) == [f"PAGE {i}" for i in range(1, 7)]
    assert len({f.path.parent for f in subs}) == 1 and subs[0].path.parent != out
    assert all(len(str(f.path)) <= naming.MAX_PATH for f in r.files)


def test_the_parts_folder_keeps_its_name_where_it_worked(tmp_path):
    """Names on his disk must not change: only a folder that left no room is made shorter."""
    from splitplus.export import exporter
    pattern = "{book} - Ch-{num} - {title}"
    for length in range(60, 206):
        base = Path("C:/" + "d" * (length - 3))
        old = naming.fit_stem(base, "Ch-{num} - {title}", "B", 2, "Ledger and Trial Balance")
        try:
            naming.fit_stem(base / old, "{num}", "B", 2, "")
        except naming.PathTooLong:
            continue
        assert exporter._part_folder(base, pattern, "B", 2, "Ledger and Trial Balance") == base / old


def test_no_room_for_a_parts_folder_says_what_still_works(tmp_path):
    pdf, plan = book(tmp_path, "Ledger", [part(1, "Theory"), part(3, "MCQs")])
    out = out_of_length(tmp_path, 205)
    alone = export_book(plan, pdf, out, ExportOptions(book_subfolder=False))
    assert alone.ok, alone.message
    r = export_book(plan, pdf, out, ExportOptions(subsection_files=True, book_subfolder=False))
    assert not r.ok and "Export chapters" in r.message and "shorter" in r.message, r.message


# ------------------------------------------------------------------ 2. a part with no name
@pytest.mark.parametrize("pattern,first,second", [
    ("{part}", "Part 1.pdf", "MCQs.pdf"),
    ("{num} - {part}", "02.pdf", "02 - MCQs.pdf"),
    ("{book} - Ch-{num} - Part {pnum} - {part}", "B - Ch-02 - Part 1.pdf", "B - Ch-02 - Part 2 - MCQs.pdf"),
    ("{num}.{pnum} {part}", "02.1.pdf", "02.2 MCQs.pdf")])
def test_a_part_with_no_name_is_never_untitled(tmp_path, pattern, first, second):
    pdf, plan = book(tmp_path, "Ledger", [part(3, "MCQs")])
    r = export_book(plan, pdf, tmp_path / "o", ExportOptions(subsection_files=True, part_pattern=pattern))
    assert r.ok, r.message
    assert [f.path.name for f in r.files if f.kind == "subsection"] == [first, second]


def test_an_unnamed_line_has_a_bookmark_he_can_read(tmp_path):
    line = SubSection(3, 0.0)
    line.title = line.short = ""
    pdf, plan = book(tmp_path, "Ledger", [part(1, "Theory"), line, part(5, "MCQs")])
    r = export_book(plan, pdf, tmp_path / "o", ExportOptions(subsection_files=True, part_pattern="{part}"))
    assert r.ok, r.message
    with pymupdf.open(r.files[0].path) as d:
        toc = [t[1] for t in d.get_toc()]
    assert toc == ["Theory", "Part 2", "Multiple Choice Questions"]
    assert "Untitled.pdf" not in [f.path.name for f in r.files]


# ------------------------------------------------------------------ 3. By chapter: old copies
GOODWILL = {1: [(1, "Theory"), (3, "MCQs")], 2: [(1, "Theory"), (3, "MCQs"), (4, "Exercises"), (5, "MCQs")]}


def abc(tmp, n):
    """The same PDF exported again (Replace) with the other choice of parts; its folder."""
    pdf = tmp / f"{ABC}.pdf"
    if not pdf.exists():
        book(tmp, "Goodwill", [], ABC)
    plan = BookPlan(str(pdf), fingerprint(pdf), 6, sections=[
        Section(1, 6, SectionKind.CHAPTER, "Goodwill", "1", subsections=[part(*x) for x in GOODWILL[n]])])
    r = export_book(plan, pdf, tmp / "out", ExportOptions(subsection_files=True, overwrite=True))
    assert r.ok, r.message
    return r.out_dir


def gathered(tmp, n, made, kind="MCQs", extra=()):
    books, cmap = placed([abc(tmp, n), *extra])
    return collect_chapter_folders(cmap, books, tmp / "g", made=made, kind=kind)


def mcqs(tmp):
    return next((tmp / "g").rglob("MCQs"))


@pytest.mark.parametrize("first,then", [(1, 2), (2, 1)])
def test_copies_of_parts_that_are_gone_are_taken_away(tmp_path, first, then):
    record = tmp_path / "made.json"
    other = split(tmp_path, DEF, [("Goodwill", 3, [(1, "Theory"), (2, "MCQs")])])
    assert gathered(tmp_path, first, MadeFiles.open(record), extra=[other]).ok
    his = mcqs(tmp_path) / "my notes.pdf"
    his.write_bytes(b"his own")
    was = names(mcqs(tmp_path))
    r = gathered(tmp_path, then, MadeFiles.open(record), extra=[other])
    assert r.ok, r.problems
    now = names(mcqs(tmp_path))
    mine = [n for n in now if n.startswith(ABC)]
    assert len(mine) == then and "my notes.pdf" in now and any(n.startswith(DEF) for n in now)
    assert len(r.removed) == first and {p.name for p in r.removed} <= set(was)
    assert "old" in r.message


def test_a_copy_he_wrote_on_stays(tmp_path):
    record = tmp_path / "made.json"
    gathered(tmp_path, 1, MadeFiles.open(record))
    old = next(p for p in mcqs(tmp_path).iterdir())
    old.write_bytes(old.read_bytes() + b"\n% his note")
    r = gathered(tmp_path, 2, MadeFiles.open(record))
    assert old.exists() and not r.removed


def test_nothing_goes_when_the_new_copies_did_not_all_arrive(tmp_path):
    record = tmp_path / "made.json"
    gathered(tmp_path, 1, MadeFiles.open(record))
    old = next(p for p in mcqs(tmp_path).iterdir())
    folder = abc(tmp_path, 2)
    books, cmap = placed([folder])
    books[0].chapters[0].parts[-1].paths[0].unlink()
    r = collect_chapter_folders(cmap, books, tmp_path / "g", made=MadeFiles.open(record), kind="MCQs")
    assert r.problems and old.exists() and not r.removed


def test_stopping_half_way_takes_nothing_away(tmp_path):
    record = tmp_path / "made.json"
    gathered(tmp_path, 1, MadeFiles.open(record))
    old = next(p for p in mcqs(tmp_path).iterdir())
    folder = abc(tmp_path, 2)
    books, cmap = placed([folder])
    r = collect_chapter_folders(cmap, books, tmp_path / "g", made=MadeFiles.open(record), kind="MCQs",
                                cancel=lambda: True)
    assert r.cancelled and old.exists() and not r.removed


def test_another_folder_and_another_kind_are_left_alone(tmp_path):
    record = tmp_path / "made.json"
    gathered(tmp_path, 1, MadeFiles.open(record), kind="Theory")
    gathered(tmp_path, 1, MadeFiles.open(record), kind="")
    folder = abc(tmp_path, 1)
    books, cmap = placed([folder])
    collect_chapter_folders(cmap, books, tmp_path / "elsewhere", made=MadeFiles.open(record), kind="MCQs")
    before = {p for p in (*(tmp_path / "g").rglob("*.pdf"), *(tmp_path / "elsewhere").rglob("*.pdf"))}
    assert len(before) == 3
    gathered(tmp_path, 2, MadeFiles.open(record))
    assert all(p.exists() for p in before)


def test_only_this_books_own_older_copies_count(tmp_path):
    """What may go: the same book's name, one owner, of this chapter and kind, unchanged, of an earlier run."""
    store, fam = MadeFiles(tmp_path / "made.json"), "fp|k|part:mcqs|"

    def put(name, owners, text=b"x"):
        p = tmp_path / name
        p.write_bytes(text)
        store.add(p, len(text), __import__("hashlib").sha256(text).hexdigest(), owners[0])
        for o in owners[1:]:
            store.claim(p, o)
        return p
    old = put("B - MCQs.pdf", [fam + "1|1"])
    put("B (2) - MCQs.pdf", [fam + "1|1"])                   # the book kept twice ("Keep both")
    put("B - shared.pdf", [fam + "1|1", "other|k|part:mcqs|1|1"])
    put("B - Theory.pdf", ["fp|k|part:theory|1|1"])
    put("B - whole.pdf", ["fp|k|1"])
    changed = put("B - noted.pdf", [fam + "2|1"])
    changed.write_bytes(b"y")
    (tmp_path / "B - his.pdf").write_bytes(b"x")
    assert store.out_of_date(tmp_path, fam, "B - ") == []    # all of this run
    store._fresh.clear()
    assert store.out_of_date(tmp_path, fam, "B - ") == [old]
    assert [p.name for p in store.out_of_date(tmp_path, "fp|k|", "B - ")] == ["B - whole.pdf"]


# ------------------------------------------------------------------ 5. what a crash leaves behind
def dead_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def left_by(folder: Path, pid: int, age: float = 0.0) -> Path:
    p = folder / f"{safewrite.TEMP_PREFIX}{pid:x}-{'0' * 12}{safewrite.TEMP_SUFFIX}"
    p.write_bytes(b"half a file")
    if age:
        os.utime(p, (time.time() - age,) * 2)
    return p


def test_a_killed_export_leaves_a_file_and_the_next_export_removes_it(tmp_path):
    """The real thing: Split+ ended in the middle of writing a chapter."""
    pdf, plan = book(tmp_path, "Ledger", [part(1, "Theory"), part(3, "MCQs")])
    out = tmp_path / "o"
    code = ("import os, sys\n"
            "from pathlib import Path\n"
            "from splitplus.export import ExportOptions, export_book, safewrite\n"
            "from splitplus.fingerprint import fingerprint\n"
            "from splitplus.models import BookPlan, Section, SectionKind\n"
            "real = safewrite.finalize\n"
            "safewrite.finalize = lambda *a, **k: os._exit(9)\n"
            "pdf = Path(sys.argv[1])\n"
            "export_book(BookPlan(str(pdf), fingerprint(pdf), 6, sections=[Section(1, 6, SectionKind.CHAPTER,"
            " 'Ledger', '2')]), pdf, Path(sys.argv[2]), ExportOptions())\n")
    root = Path(__file__).resolve().parents[1]
    done = subprocess.run([sys.executable, "-c", code, str(pdf), str(out)], cwd=root, timeout=120)
    assert done.returncode == 9
    assert len(list(out.rglob("~splitplus-*"))) == 1        # the fault
    r = export_book(plan, pdf, out, ExportOptions(subsection_files=True))
    assert r.ok, r.message
    assert not list(out.rglob("~splitplus-*"))


def test_only_files_nobody_is_writing_are_swept(tmp_path):
    gone, mine, old_name = dead_pid(), os.getpid(), f"{safewrite.TEMP_PREFIX}{'a' * 12}{safewrite.TEMP_SUFFIX}"
    dead, live = left_by(tmp_path, gone), left_by(tmp_path, mine)
    day_old = tmp_path / f"{safewrite.TEMP_PREFIX}{mine:x}-{'1' * 12}{safewrite.TEMP_SUFFIX}"
    day_old.write_bytes(b"x")
    os.utime(day_old, (time.time() - 2 * 86400,) * 2)
    fresh_old_name = tmp_path / old_name                      # written by 2.16 or before: no number in it
    fresh_old_name.write_bytes(b"x")
    his = [tmp_path / "~splitplus-notes.pdf", tmp_path / "~other.tmp", tmp_path / "Ch-01.pdf"]
    for p in his:
        p.write_bytes(b"his")
    safewrite.sweep(tmp_path)
    assert not dead.exists() and not day_old.exists()
    assert live.exists() and fresh_old_name.exists() and all(p.exists() for p in his)
    os.utime(fresh_old_name, (time.time() - 7200,) * 2)
    safewrite.sweep(tmp_path)
    assert not fresh_old_name.exists() and live.exists()


def test_a_folder_that_is_not_there_is_no_problem(tmp_path):
    safewrite.sweep(tmp_path / "nowhere")
