"""'By chapter' gathers ONE KIND OF PART ("all MCQs of Goodwill from every book"), 25 Dec 2026.

Real chain: made-up PDFs exported with parts by the exporter, read back from their record, copied
and joined, and the text of the pages checked. Nothing outside tmp_path."""
import json
import os
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QObject  # noqa: E402

from splitplus.export import MANIFEST_NAME, ExportOptions, export_book  # noqa: E402
from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.library import (ChapterMap, Library, collect_chapter_folders, merge_chapter,  # noqa: E402
                               read_split_book, suggest_groups)
from splitplus.library import gather  # noqa: E402
from splitplus.library.chapters import MadeFiles  # noqa: E402
from splitplus.library.history import SplitRecord  # noqa: E402
from splitplus.models import BookPlan, Section, SectionKind, SubSection  # noqa: E402
from splitplus.subsections import partnames  # noqa: E402
from splitplus.ui.app import create_app, create_engine  # noqa: E402
from splitplus.ui.models import Backend  # noqa: E402
from tests.test_chapters_ui import idle  # noqa: E402

ABC, DEF, GHI = "12A_WB_TB_ABC_2025-26", "12A_WB_TB_DEF_2025-26", "12A_WB_TB_GHI_2025-26"


@pytest.fixture(scope="module")
def qapp():
    return create_app(["test"])


@pytest.fixture(autouse=True)
def own_appdata(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))


def part(page, name, **kw):
    s = SubSection(page, 0.0, **kw)
    partnames.set_name(s, name)
    return s


def split(tmp, name, chapters, parts=True, **opts):
    """Export a made-up book. chapters: (title, pages, [(page in the chapter, part name)...])."""
    n = sum(c[1] for c in chapters)
    pdf = tmp / "src" / f"{name}.pdf"
    pdf.parent.mkdir(exist_ok=True)
    doc = pymupdf.open()
    for i in range(1, n + 1):
        doc.new_page(width=300, height=400).insert_text((30, 50), f"{name} page {i}", fontsize=12)
    doc.save(str(pdf))
    doc.close()
    secs, at = [], 1
    for k, (title, pages, subs) in enumerate(chapters, start=1):
        secs.append(Section(at, at + pages - 1, SectionKind.CHAPTER, title, str(k),
                            subsections=[x if isinstance(x, SubSection) else part(at + x[0] - 1, x[1])
                                         for x in subs]))
        at += pages
    res = export_book(BookPlan(str(pdf), fingerprint(pdf), n, sections=secs), pdf, tmp / "out",
                      ExportOptions(subsection_files=parts, **opts))
    assert res.ok, res.message
    return res.out_dir


def three(tmp):
    """ABC: two MCQ parts in Goodwill; DEF: one, part-way in the book; GHI: chapters only."""
    return [split(tmp, ABC, [("Goodwill", 6, [(1, "Theory"), (3, "MCQs"), (5, "Short Answer"), (6, "MCQs")]),
                             ("Ledger", 2, [(1, "Theory"), (2, "Exercises")])]),
            split(tmp, DEF, [("Ledger", 2, []), ("Goodwill", 3, [(1, "Theory"), (2, "MCQs")])]),
            split(tmp, GHI, [("Goodwill", 2, [(1, "Theory"), (2, "MCQs")]), ("Ledger", 2, [])], parts=False)]


def placed(folders):
    books = [read_split_book(f) for f in folders]
    cmap = ChapterMap("12A")
    for g in suggest_groups(books, cmap):
        cmap.confirm_group(g)
    return books, cmap


def text(pdf):
    with pymupdf.open(pdf) as d:
        return [p.get_text().strip() for p in d]


def names(folder):
    return sorted(p.name for p in Path(folder).iterdir())


def edit_record(folder, change):
    path = Path(folder) / MANIFEST_NAME
    data = json.loads(path.read_text(encoding="utf-8"))
    for f in data["files"]:
        change(f)
    path.write_text(json.dumps(data), encoding="utf-8")


def make_old(folder):
    """The record as 2.15 wrote it."""
    def change(f):
        f.pop("part_kind", None)
        f.pop("of_chapter", None)
    edit_record(folder, change)


# ------------------------------------------------------------------ reading the record


def test_the_record_says_each_part_files_kind_and_chapter(tmp_path):
    out = three(tmp_path)[0]
    files = json.loads((out / MANIFEST_NAME).read_text(encoding="utf-8"))["files"]
    subs = [f for f in files if f["kind"] == "subsection"]
    chapters = {f["name"][:-4] for f in files if f["kind"] == "chapter"}
    assert [f["part_kind"] for f in subs] == ["Theory", "MCQs", "Short Answer", "MCQs", "Theory", "Exercises"]
    assert {f["of_chapter"] for f in subs} == chapters
    assert all("part_kind" not in f and "of_chapter" not in f for f in files if f["kind"] == "chapter")


@pytest.mark.parametrize("old", [False, True])
def test_parts_come_under_their_chapter_in_page_order(tmp_path, old):
    out = three(tmp_path)[0]
    if old:
        make_old(out)
    good, ledger = read_split_book(out).chapters
    assert [(p.kind, p.at[0], p.there) for p in good.parts] == \
        [("Theory", 1, True), ("MCQs", 3, True), ("Short Answer", 5, True), ("MCQs", 6, True)]
    assert [p.kind for p in ledger.parts] == ["Theory", "Exercises"]
    assert gather.kinds_in([read_split_book(out)]) == ["Theory", "MCQs", "Short Answer", "Exercises"]


@pytest.mark.parametrize("old", [False, True])
def test_a_name_of_his_own(tmp_path, old):
    """A renamed kind stays that kind where the record says so; an older record offers his name."""
    mine = part(2, "MCQs")
    partnames.set_name(mine, "One-markers", keep_kind=True)
    out = split(tmp_path, ABC, [("Goodwill", 3, [(1, "Theory"), mine, (3, "Board corner")])])
    if old:
        make_old(out)
    kinds = [p.kind for p in read_split_book(out).chapters[0].parts]
    assert kinds == ["Theory", "One-markers" if old else "MCQs", "Board corner"]


@pytest.mark.parametrize("old", [False, True])
def test_two_chapters_of_one_name_keep_their_own_parts(tmp_path, old):
    out = split(tmp_path, ABC, [("Ledger", 2, [(1, "Theory"), (2, "MCQs")]),
                                ("Ledger", 2, [(1, "Theory"), (2, "MCQs")]),
                                ("Ledger - II", 2, [(1, "Theory"), (2, "MCQs")])])

    def one_number(f):
        f["number"] = 1
        f["number_text"] = "1"
    edit_record(out, one_number)
    if old:
        make_old(out)
    b = read_split_book(out)
    assert [[p.at[0] for p in ch.parts] for ch in b.chapters] == [[1, 2], [3, 4], [5, 6]]


def test_a_chapter_renamed_since_still_finds_its_parts_by_their_pages(tmp_path):
    out = three(tmp_path)[0]

    def rename(f):
        if f["kind"] == "chapter" and f["title"] == "Goodwill":
            f["title"], f["name"] = "Valuation of Goodwill", "Valuation.pdf"
    edit_record(out, rename)
    assert [p.kind for p in read_split_book(out).chapters[0].parts] == ["Theory", "MCQs", "Short Answer", "MCQs"]


def test_an_odd_part_entry_never_costs_the_chapters(tmp_path, monkeypatch):
    out = three(tmp_path)[0]

    def spoil(f):
        if f["kind"] == "subsection":
            f["source_pages"], f["cut_pages"], f["part"] = [["x"]], 7, "one"
    edit_record(out, spoil)
    assert [c.title for c in read_split_book(out).chapters] == ["Goodwill", "Ledger"]

    def boom(*_):
        raise ValueError("an entry nobody thought of")
    monkeypatch.setattr(gather, "file_parts", boom)
    assert [c.title for c in read_split_book(out).chapters] == ["Goodwill", "Ledger"]


def test_a_part_left_out_is_not_gathered(tmp_path):
    out = split(tmp_path, ABC, [("Goodwill", 3, [(1, "Theory"), part(2, "MCQs"), (3, "Exercises")])])
    off = split(tmp_path, DEF, [("Goodwill", 3, [(1, "Theory"), part(2, "MCQs", left_out=True), (3, "Exercises")])])
    assert gather.has(read_split_book(out).chapters[0], "MCQs")
    assert not gather.has(read_split_book(off).chapters[0], "MCQs")


# ------------------------------------------------------------------ copies


def test_copies_of_one_kind(tmp_path):
    books, cmap = placed(three(tmp_path))
    root, made = tmp_path / "chapters", tmp_path / "made.json"
    res = collect_chapter_folders(cmap, books, root, made=MadeFiles.open(made), kind="MCQs")
    assert res.ok and res.message == "3 file(s) copied."
    good = next(p for p in (root / "12A").iterdir())
    assert good.name.endswith("Goodwill") and names(root / "12A") == [good.name]     # no folder for Ledger
    assert names(good) == ["MCQs"]
    assert names(good / "MCQs") == [f"{ABC} - Ch 01 - Goodwill - MCQs (part 1).pdf",
                                    f"{ABC} - Ch 01 - Goodwill - MCQs (part 2).pdf",
                                    f"{DEF} - Ch 02 - Goodwill - MCQs.pdf"]
    got = [text(p) for p in sorted((good / "MCQs").iterdir())]
    assert got == [[f"{ABC} page 3", f"{ABC} page 4"], [f"{ABC} page 6"], [f"{DEF} page 4", f"{DEF} page 5"]]

    before = {p: p.stat().st_mtime_ns for p in root.rglob("*.pdf")}      # once more: nothing new
    res = collect_chapter_folders(cmap, books, root, made=MadeFiles.open(made), kind="MCQs")
    assert res.message == "0 file(s) copied, 3 already there."
    assert {p: p.stat().st_mtime_ns for p in root.rglob("*.pdf")} == before


def test_whole_chapters_are_what_they_were(tmp_path):
    books, cmap = placed(three(tmp_path))
    root = tmp_path / "chapters"
    collect_chapter_folders(cmap, books, root, made=MadeFiles.open(tmp_path / "made.json"), kind="MCQs")
    res = collect_chapter_folders(cmap, books, root, made=MadeFiles.open(tmp_path / "made.json"))
    assert res.message == "6 file(s) copied."
    got = {p.relative_to(root / "12A").as_posix().split(" ", 1)[1] for p in res.written}
    assert got == {f"{t}/{b} - Ch {n} - {t}.pdf" for b, t, n in
                   [(ABC, "Goodwill", "01"), (ABC, "Ledger", "02"), (DEF, "Ledger", "01"),
                    (DEF, "Goodwill", "02"), (GHI, "Goodwill", "01"), (GHI, "Ledger", "02")]}


def test_a_kinds_file_never_replaces_another_books_or_a_marked_one(tmp_path):
    books, cmap = placed(three(tmp_path)[:1])
    root, rec = tmp_path / "chapters", tmp_path / "made.json"
    collect_chapter_folders(cmap, books, root, made=MadeFiles.open(rec), kind="MCQs")
    first, second = sorted(root.rglob("*(part *).pdf"))
    owners = [v["owners"][0] for v in json.loads(rec.read_text(encoding="utf-8"))["files"].values()]
    whole = f"{books[0].fingerprint}|{books[0].chapters[0].key}|1"
    assert len(set(owners)) == 2 and whole not in owners

    # the part file changes: the copy Split+ made is replaced; one he marked up stays, "(2)" beside it
    marked = second.read_bytes() + b"%mine"
    second.write_bytes(marked)
    for p in books[0].chapters[0].parts:
        if p.kind == "MCQs":
            p.paths[0].write_bytes(p.paths[0].read_bytes() + b"%new")
    res = collect_chapter_folders(cmap, books, root, made=MadeFiles.open(rec), kind="MCQs")
    assert len(res.written) == 2 and first.read_bytes().endswith(b"%new")
    assert second.read_bytes() == marked and second.with_name(second.stem + " (2).pdf").is_file()

    # another book of the same name: its file gets a name of its own
    data = json.loads(rec.read_text(encoding="utf-8"))
    for v in data["files"].values():
        v["owners"] = [o.replace(books[0].fingerprint, "other") for o in v["owners"]]
    rec.write_text(json.dumps(data), encoding="utf-8")
    kept = first.read_bytes()
    src = next(p for p in books[0].chapters[0].parts if p.kind == "MCQs").paths[0]
    src.write_bytes(src.read_bytes() + b"%again")
    collect_chapter_folders(cmap, books, root, made=MadeFiles.open(rec), kind="MCQs")
    assert first.read_bytes() == kept


def test_a_missing_part_file_is_named_and_the_rest_are_copied(tmp_path):
    folders = three(tmp_path)
    gone = next(p for p in Path(folders[0]).rglob("*MCQs*.pdf"))
    gone.unlink()
    books, cmap = placed(folders)
    res = collect_chapter_folders(cmap, books, tmp_path / "chapters", kind="MCQs")
    assert len(res.written) == 2 and len(res.problems) == 1 and gone.name in res.problems[0]
    assert "(part 1)" in res.problems[0]
    assert any(p.name.endswith("(part 2).pdf") for p in res.written)     # it keeps its number
    good = next(c for c in books[0].chapters if c.title == "Goodwill")
    left, said = gather.to_join([good], "MCQs")
    assert [len(c.paths) for c in left] == [1] and gone.name in said[0]

    # the only one gone: the book does not count as having it any more
    next(p for p in Path(folders[1]).rglob("*MCQs*.pdf")).unlink()
    b = read_split_book(folders[1])
    assert not any(gather.has(c, "MCQs") for c in b.chapters) and "MCQs" not in gather.kinds_in([b])


def test_a_part_cut_by_the_size_limit_is_one_part(tmp_path):
    out = three(tmp_path)[1]
    data = json.loads((out / MANIFEST_NAME).read_text(encoding="utf-8"))
    f = next(x for x in data["files"] if x.get("part_kind") == "MCQs")
    stem = f["name"][:-4]
    pieces = []
    for n, page in enumerate((4, 5), start=1):
        (out / f"{stem} - Part {n}.pdf").write_bytes((out / f["name"]).read_bytes() + b"%%%d" % n)
        pieces.append({**f, "name": f"{stem} - Part {n}.pdf", "part": n, "title": f"{f['title']} (Part {n})",
                       "source_pages": [[page, page]]})
    data["files"] = [x for x in data["files"] if x is not f] + pieces[::-1]
    (out / MANIFEST_NAME).write_text(json.dumps(data), encoding="utf-8")
    books, cmap = placed([out])
    (p,) = gather.of_kind(next(c for c in books[0].chapters if c.title == "Goodwill"), "MCQs")
    assert [x.name[-10:] for x in p.paths] == ["Part 1.pdf", "Part 2.pdf"]
    res = collect_chapter_folders(cmap, books, tmp_path / "chapters", kind="MCQs")
    assert [x.name for x in res.written] == [f"{DEF} - Ch 02 - Goodwill - MCQs - Part {n}.pdf" for n in (1, 2)]


def test_a_long_title_is_cut_before_the_kind(tmp_path):
    b = read_split_book(split(tmp_path, ABC, [("Goodwill", 2, [(1, "Theory"), (2, "MCQs")])]))
    b.chapters[0] = replace(b.chapters[0], title="Goodwill " * 25)
    books, cmap = [b], ChapterMap("12A")
    cmap.confirm(b.chapters[0], cmap.add_chapter("Goodwill").id)
    root = tmp_path / ("r" * max(1, 120 - len(str(tmp_path))))
    res = collect_chapter_folders(cmap, books, root, kind="MCQs")
    assert res.ok and res.written[0].name.endswith(" - MCQs.pdf"), res.problems


# ------------------------------------------------------------------ the screen


@pytest.fixture
def screen(qapp, tmp_path):
    lib = Library.open(tmp_path / "library.json")
    for i, f in enumerate(three(tmp_path)):
        lib.records.append(SplitRecord(f"1:{i}", str(tmp_path / f"{f.name}.pdf"), str(f), f"2026-12-0{i + 1}T10:00:00", 2))
    b = Backend(settings_path=tmp_path / "settings.json", check_updates=False, library=lib,
                folder_opener=lambda _f: None, chapter_maps_path=tmp_path / "maps.json")
    vm = b.chaptersVm
    vm.said = []
    vm.finished.connect(lambda t, _f: vm.said.append(t))
    root = tmp_path / "chapters"
    root.mkdir()
    b.settings.chapter_root = str(root)
    vm.refresh()
    assert idle(vm)
    for i in range(3):
        vm.toggleBook(i)
    vm.match()
    assert idle(vm)
    vm.tickAll(True)
    vm.saveTicked()
    assert idle(vm)
    yield b, vm, root / "12A"
    b.shutdown()


def row(vm, name):
    return next(r for r in vm._groups_model._rows if r["name"] == name)


def pick(vm, kind):
    vm.setGather(vm.gatherChoices.index(kind))


def test_the_screen_counts_copies_joins_and_says_what_is_missing(screen):
    b, vm, out = screen
    assert vm.gatherChoices == ["Whole chapters", "Theory", "MCQs", "Short Answer", "Exercises"]
    assert vm.gatherIndex == 0 and row(vm, "Goodwill")["kindText"] == ""
    pick(vm, "MCQs")
    assert not out.exists()                                    # choosing writes nothing
    assert row(vm, "Goodwill")["kindText"] == "MCQs in 2 of 3 books"
    assert row(vm, "Ledger")["kindText"] == "MCQs in 0 of 3 books"
    assert [m["gap"] for m in row(vm, "Goodwill")["members"]] == ["", "", "no MCQs file"]

    vm.copyFolders()
    assert idle(vm)
    said = vm.said[-1]
    assert said.startswith("MCQs: 3 file(s) copied.")
    assert "Skipped, no MCQs file in any of the books: Ledger." in said
    assert f"No part files yet: {GHI}." in said and "Export chapters + parts" in said

    vm.joinAll()
    assert idle(vm)
    assert vm.said[-1].startswith("MCQs: 1 chapter PDF made")
    good = next(p for p in out.iterdir() if p.name.endswith("Goodwill"))
    joined = good / f"{good.name} - MCQs - All books.pdf"
    assert names(good) == sorted(["MCQs", joined.name]) and len(names(out)) == 1       # no empty Ledger PDF
    assert text(joined) == [f"{ABC} page {n}" for n in (3, 4, 6)] + [f"{DEF} page {n}" for n in (4, 5)]
    with pymupdf.open(joined) as d:
        assert [e[1] for e in d.get_toc() if e[0] == 1] == [f"{ABC} - Ch 1 - Goodwill", f"{DEF} - Ch 2 - Goodwill"]

    # whole chapters beside it: neither takes the other's place, and again = nothing new
    pick(vm, "Whole chapters")
    vm.joinOne(row(vm, "Goodwill")["index"])
    assert idle(vm)
    whole = good / f"{good.name} - All books.pdf"
    assert vm.said[-1] == "1 chapter PDF made (each book is a bookmark)."
    assert len(text(whole)) == 11 and len(text(joined)) == 5
    pick(vm, "MCQs")
    vm.joinOne(row(vm, "Goodwill")["index"])
    assert idle(vm)
    assert names(good) == sorted(["MCQs", joined.name, whole.name])
    owners = [v["owners"] for v in json.loads((out.parent.parent / "chapter_files_made.json")
                                             .read_text(encoding="utf-8"))["files"].values()]
    assert ["part:mcqs"] in owners and [] in owners

    vm.joinOne(row(vm, "Ledger")["index"])                     # none anywhere: said, no empty PDF
    assert idle(vm)
    assert vm.said[-1].startswith("MCQs: 0 chapter PDFs made.") and "Ledger" in vm.said[-1]
    assert len(names(out)) == 1


def test_the_choice_waits_for_a_running_job_and_stays_when_books_change(screen):
    b, vm, _out = screen
    vm._job = "copying"
    pick(vm, "MCQs")
    assert vm.gatherKind == "" and vm.gatherIndex == 0
    vm._job = ""
    pick(vm, "MCQs")
    for i in range(3):
        if vm._cands[i].on and vm._cands[i].title != "GHI 2025-26":
            vm.toggleBook(i)
    # never back to whole chapters by itself
    assert vm.gatherKind == "MCQs" and vm.gatherChoices[vm.gatherIndex] == "MCQs"


def test_the_box_follows_the_choice(screen):
    b, vm, _out = screen
    engine, _ = create_engine(create_app(["test"]), backend=b)
    win = engine.rootObjects()[0]
    from tests.test_chapters_ui import wait_until
    box = win.findChild(QObject, "chaptersGather")
    assert wait_until(lambda: box.property("count") == 5) and box.property("currentIndex") == 0
    box.activated.emit(2)
    assert vm.gatherKind == "MCQs"
    assert wait_until(lambda: box.property("displayText") == "MCQs")
    for i in range(3):              # the list gets shorter: the box still shows what is in force
        if vm._cands[i].on and vm._cands[i].book.name != DEF:
            vm.toggleBook(i)
    assert wait_until(lambda: box.property("count") == 3 and box.property("displayText") == "MCQs")
    vm._job = "copying"
    vm.changed.emit()
    assert wait_until(lambda: not box.property("enabled"))
    box.activated.emit(0)
    assert vm.gatherKind == "MCQs"
    vm._job = ""
    vm.changed.emit()
    engine.deleteLater()
