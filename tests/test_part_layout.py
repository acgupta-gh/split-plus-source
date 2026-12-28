"""Where the part files go (his idea, 28 Dec 2026): a folder for each chapter, as always, a folder for
each part ("MCQs", one file per chapter, named after the chapter), or both.

What must never happen: "by chapter" writes anything it did not write before; a part file holds other
pages than its by-chapter twin; a part is lost, doubled in a list, or left behind by a Replace.
Exports are real, of made-up books; off-screen."""
import hashlib
import json
import random
from pathlib import Path

import pytest
from PySide6.QtCore import QObject
from PySide6.QtTest import QTest

from splitplus.export import exporter, safewrite
from splitplus.export.exporter import (MANIFEST_NAME, ExportStatus, _all_jobs, _place_page_edits, _Refused, _set_recipes,
                                       export_book)
from splitplus.export.options import ExportOptions, MidPage, PartLayout
from splitplus.fingerprint import fingerprint
from splitplus.library import gather, inside
from splitplus.library.chapters import read_split_book
from splitplus.models import BookPlan, Section, SectionKind, SubKind, SubSection
from splitplus.pageedits import PageEdits
from splitplus.ui.settings import Settings
from tests.test_menus import _find
from tests.test_one_file import _alternating, _flat, _made, _pdf
from tests.test_part_left_out import G, book, files, leave, part_files  # noqa: F401
from tests.test_parts_plan import window  # noqa: F401
from tests.test_ui_wiring import _export, make_backend, own_appdata, qapp  # noqa: F401

CH, PART, BOTH = PartLayout.CHAPTER, PartLayout.PART, PartLayout.BOTH


@pytest.fixture
def two(tmp_path):
    """Chapter 1 (1-8): Theory, MCQs (from part-way down 3), Answers (7); chapter 2 (9-12): MCQs, Answers."""
    s = Section(1, 8, SectionKind.CHAPTER, "Goodwill", "1")
    s.subsections = [G(1, 0.0, "Theory"), G(3, 0.3, "MCQs"), G(7, 0.0, "Answers")]
    t = Section(9, 12, SectionKind.CHAPTER, "Ledger", "2")
    t.subsections = [G(9, 0.0, "MCQs"), G(11, 0.6, "Answers")]
    return BookPlan(str(_pdf(tmp_path / "Book.pdf", 12)), "", 12, sections=[s, t])


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _parts(got):
    return {n: w for n, w in got.items() if "/" in n}


# ------------------------------------------------------------------------- the files

def test_by_chapter_is_the_default_and_its_record_says_nothing_new(two, tmp_path):
    assert ExportOptions().part_layout == CH and "part_layout" not in ExportOptions().to_dict()
    assert ExportOptions(part_layout=BOTH).to_dict()["part_layout"] == "both"
    assert ExportOptions(part_layout="sideways").problems()
    got, r = _made(two, tmp_path / "out")
    assert sorted(_parts(got)) == ["Ch-01 - Goodwill/Book - Ch-01 - Part 1 - Theory.pdf", "Ch-01 - Goodwill/Book - Ch-01 - Part 2 - MCQs.pdf",
                                   "Ch-01 - Goodwill/Book - Ch-01 - Part 3 - Answers.pdf", "Ch-02 - Ledger/Book - Ch-02 - Part 1 - MCQs.pdf",
                                   "Ch-02 - Ledger/Book - Ch-02 - Part 2 - Answers.pdf"]
    assert "same_as" not in r.manifest_path.read_text(encoding="utf-8")


def test_by_part_one_folder_for_each_part_and_files_named_after_the_chapter(two, tmp_path):
    before, _r = _made(two, tmp_path / "ch")
    now, r = _made(two, tmp_path / "part", part_layout=PART)
    assert sorted(_parts(now)) == ["Answers/Ch-01 - Goodwill.pdf", "Answers/Ch-02 - Ledger.pdf", "MCQs/Ch-01 - Goodwill.pdf",
                                   "MCQs/Ch-02 - Ledger.pdf", "Theory/Ch-01 - Goodwill.pdf"]
    twin = {("Goodwill", "Theory"): "Ch-01 - Goodwill/Book - Ch-01 - Part 1 - Theory.pdf", ("Goodwill", "MCQs"): "Ch-01 - Goodwill/Book - Ch-01 - Part 2 - MCQs.pdf",
            ("Goodwill", "Answers"): "Ch-01 - Goodwill/Book - Ch-01 - Part 3 - Answers.pdf", ("Ledger", "MCQs"): "Ch-02 - Ledger/Book - Ch-02 - Part 1 - MCQs.pdf",
            ("Ledger", "Answers"): "Ch-02 - Ledger/Book - Ch-02 - Part 2 - Answers.pdf"}
    for (ch, kind), old in twin.items():
        (mine,) = [n for n in now if n.startswith(kind + "/") and ch in n]
        assert now[mine] == before[old]
    assert {n: w for n, w in now.items() if "/" not in n} == {n: w for n, w in before.items() if "/" not in n}
    assert not (r.out_dir / "Ch-01 - Goodwill").exists()


def test_both_writes_each_part_once_and_copies_it(two, tmp_path, monkeypatch):
    drawn = []
    was = exporter._Run._save_group
    monkeypatch.setattr(exporter._Run, "_save_group", lambda self, *a, **k: drawn.append(1) or was(self, *a, **k))
    ticks = []
    two.fingerprint = fingerprint(Path(two.pdf_path))
    r = export_book(two, Path(two.pdf_path), tmp_path / "both", ExportOptions(subsection_files=True, book_name="Book", part_layout=BOTH),
                    progress=lambda f, _t: ticks.append(f))
    assert r.ok and len(r.files) == 12 and len(drawn) == 7               # 2 chapters + 5 parts, and 5 copies
    assert ticks == sorted(ticks) and ticks[-1] == 1.0 and max(ticks[:-1]) <= 0.99
    assert len([t for t in ticks if t >= 0.99]) <= 3 and max(ticks[:-1]) == 0.99, ticks        # the copies' pages count, once
    copies = [f for f in r.files if f.same_as]
    assert len(copies) == 5
    by_name = {f.name[:-4]: f for f in r.files}
    for f in copies:
        old = by_name[f.same_as]
        assert _sha(f.path) == _sha(old.path) == f.sha256 == old.sha256 and f.size_bytes == f.path.stat().st_size
        assert (f.source_ranges, f.cut_pages, f.part_kind, f.of_chapter, f.recipe, f.bookmarks) == \
            (old.source_ranges, old.cut_pages, old.part_kind, old.of_chapter, old.recipe, old.bookmarks)
    assert not list(r.out_dir.rglob(f"{safewrite.TEMP_PREFIX}*"))


def test_a_copy_that_does_not_read_back_the_same_is_made_from_the_book(two, tmp_path, monkeypatch):
    """The first file was changed or cannot be read a moment later: its twin is still right."""
    was = exporter._Run.write_job

    def spoil(self, job):
        n = len(self.files)
        was(self, job)
        if job.kind == "subsection" and job.twin is None and len(self.files) > n:
            self.files[-1].path.write_bytes(b"not a PDF")
    monkeypatch.setattr(exporter._Run, "write_job", spoil)
    two.fingerprint = fingerprint(Path(two.pdf_path))
    r = export_book(two, Path(two.pdf_path), tmp_path / "x", ExportOptions(subsection_files=True, book_name="Book", part_layout=BOTH))
    assert r.ok
    twins = [f for f in r.files if f.same_as]
    assert len(twins) == 5 and all(f.path.read_bytes().startswith(b"%PDF") and _sha(f.path) == f.sha256 for f in twins)


def test_a_kind_twice_in_a_chapter_is_two_files_or_one(tmp_path):
    alt = _alternating(_pdf(tmp_path / "Book.pdf", 16))
    before, _r = _made(alt, tmp_path / "ch")
    now, _r = _made(alt, tmp_path / "part", part_layout=PART)
    mcqs = [f"MCQs/Ch-01 - Past Questions{x}.pdf" for x in ("", " (2)", " (3)")]
    assert sorted(n for n in now if n.startswith("MCQs/")) == sorted([*mcqs, "MCQs/Ch-02 - Ledger.pdf"])
    olds = sorted(n for n in before if n.endswith("MCQs.pdf") and "Past" in n)
    assert [now[n] for n in mcqs] == [before[n] for n in olds]
    alt.sections[0].one_file = ["MCQs"]
    one, _r = _made(alt, tmp_path / "one", part_layout=PART)
    assert [n for n in one if n.startswith("MCQs/Ch-01")] == [mcqs[0]]
    assert _flat(one[mcqs[0]]) == [w for n in olds for w in _flat(before[n])]


def test_names_of_his_own_no_name_and_two_spellings(tmp_path):
    s = Section(1, 8, SectionKind.CHAPTER, "Goodwill", "1")
    s.subsections = [SubSection(2, 0.0, SubKind.OBJECTIVE, "x", short="Quick: A/B?", by_hand=True),
                     SubSection(4, 0.0, SubKind.THEORY, "", by_hand=True), SubSection(6, 0.0, SubKind.OBJECTIVE, "y", short="Drill", by_hand=True)]
    t = Section(9, 12, SectionKind.CHAPTER, "Ledger", "2")
    t.subsections = [SubSection(9, 0.0, SubKind.OBJECTIVE, "z", short="DRILL", by_hand=True),
                     SubSection(11, 0.0, SubKind.OBJECTIVE, "w", short="L" * 60, by_hand=True)]
    plan = BookPlan(str(_pdf(tmp_path / "Book.pdf", 12)), "", 12, sections=[s, t])
    before, _r = _made(plan, tmp_path / "ch")
    got, r = _made(plan, tmp_path / "part", part_layout=PART)
    folders = {n.split("/")[0] for n in _parts(got)}
    assert {"Drill", "Other parts", "L" * 40} < folders and len(folders) == 4       # one folder for Drill and DRILL
    assert {n for n in got if n.startswith("Drill/")} == {"Drill/Ch-01 - Goodwill.pdf", "Drill/Ch-02 - Ledger.pdf"}
    assert {n for n in got if n.startswith("Other")} == {"Other parts/Ch-01 - Goodwill (part 1).pdf", "Other parts/Ch-01 - Goodwill (part 3).pdf"}
    assert sorted(map(str, _parts(got).values())) == sorted(map(str, _parts(before).values()))
    assert all((r.out_dir / n).is_file() for n in got)


def test_a_book_with_parts_a_and_b_says_which(tmp_path):
    secs = [Section(1, 4, SectionKind.CHAPTER, "Goodwill", "1", part="Part A: Accounts"),
            Section(5, 8, SectionKind.CHAPTER, "Goodwill", "1", part="Part B: Analysis")]
    for s in secs:
        s.subsections = [G(s.start_page, 0.0, "Theory"), G(s.start_page + 2, 0.0, "MCQs")]
    plan = BookPlan(str(_pdf(tmp_path / "Book.pdf", 8)), "", 8, sections=secs)
    got, _r = _made(plan, tmp_path / "a", part_layout=PART)
    assert {n for n in got if n.startswith("MCQs/")} == {"MCQs/Part A - Ch-01 - Goodwill.pdf", "MCQs/Part B - Ch-01 - Goodwill.pdf"}
    got, _r = _made(plan, tmp_path / "b", part_layout=PART, part_folders=True)
    assert {n for n in got if "/MCQs/" in n} == {"Part A/MCQs/Part A - Ch-01 - Goodwill.pdf", "Part B/MCQs/Part B - Ch-01 - Goodwill.pdf"}


def test_a_size_limit_cuts_both_alike(two, tmp_path):
    one, _r = _made(two, tmp_path / "ch", max_mb=0.002)
    got, r = _made(two, tmp_path / "both", max_mb=0.002, part_layout=BOTH)
    pieces = [f for f in r.files if f.same_as and f.part]
    assert pieces and all(f.name.endswith(f" - Part {f.part}.pdf") for f in pieces)
    assert {n: w for n, w in got.items() if n in one} == one
    for f in pieces:
        assert got[f.name] == got[f"{f.same_as} - Part {f.part}.pdf"]


def test_a_long_path_shortens_names_and_never_refuses_what_by_chapter_can_do(two, tmp_path):
    two.sections[0].title = "The admission of a new partner and everything that follows from it, with worked examples " * 2
    for n in range(90, 200, 6):
        base = Path("C:/") / ("x" * n)
        say = {}
        for how in (CH, PART, BOTH):
            try:
                say[how] = _all_jobs(two, ExportOptions(subsection_files=True, part_layout=how), "Book", base)
            except exporter.naming.PathTooLong:
                say[how] = None
        assert (say[CH] is None) >= (say[PART] is None) and (say[CH] is None) == (say[BOTH] is None), n
        for jobs in filter(None, say.values()):
            at = [str(j.folder / j.stem).casefold() for j in jobs]
            assert len(set(at)) == len(at) and all(len(x) + 4 <= 240 for x in at)


@pytest.mark.parametrize("seed", range(120))
def test_any_chapter_any_move_the_same_pages_wherever_they_go(seed):
    rnd = random.Random(seed)
    n = rnd.randint(6, 24)
    s = Section(1, n, SectionKind.CHAPTER, "Past Questions", "1")
    names = ["MCQs", "Case-Based", "Exercises", "Answers"]
    for _ in range(rnd.randint(2, 8)):
        at = rnd.randint(1, n), rnd.choice((0.0, 0.0, 0.25, 0.5))
        if not any((x.start_page, x.start_y) == at for x in s.subsections):
            s.subsections.append(G(*at, rnd.choice(names), left_out=rnd.random() < 0.15, by_hand=rnd.random() < 0.2))
    s.subsections.sort(key=lambda x: (x.start_page, x.start_y))
    s.one_file = rnd.sample(names, rnd.randint(0, 2))
    ed = PageEdits()
    if rnd.random() < 0.6:
        p = rnd.randint(1, n - 2)
        order = list(range(p, p + 3))
        rnd.shuffle(order)
        ed.orders = [order]
    plan = BookPlan("x.pdf", "", n, sections=[s], page_edits=ed)
    crop = rnd.choice((MidPage.CROP, MidPage.OVERLAP))

    def made(how):
        jobs = _all_jobs(plan, ExportOptions(subsection_files=True, mid_page=crop, part_layout=how), "Book", Path("C:/nowhere"))
        _set_recipes(plan, jobs)
        try:
            _place_page_edits(plan, jobs, ExportOptions(subsection_files=True, mid_page=crop, part_layout=how))
        except _Refused as e:
            return str(e)
        return jobs
    a, b, c = made(CH), made(PART), made(BOTH)
    if isinstance(a, str):
        assert a == b == c
        return

    def held(jobs):
        return [(j.pages(), j.recipe, j.left_out, j.part_kind) for j in jobs]
    k = len(a) - 1
    assert held(b) == held(a) and held(c) == held(a) + held(a)[1:] and len(c) == 1 + 2 * k
    assert [(j.folder, j.stem) for j in c] == [(j.folder, j.stem) for j in a] + [(j.folder, j.stem) for j in b[1:]]


# ------------------------------------------------------------- again into the same folder

def _again(plan, out, how, **kw):
    r = export_book(plan, Path(plan.pdf_path), out, ExportOptions(subsection_files=True, book_name="Book", overwrite=True, part_layout=how, **kw))
    return r, {p.relative_to(out / "Book").as_posix(): _sha(p) for p in (out / "Book").rglob("*.pdf") if "Index" not in p.name}


def test_replace_leaves_only_what_was_asked_for_now(two, tmp_path):
    out = tmp_path / "out"
    first, _r = _made(two, out)
    seen = {}
    for how in (PART, BOTH, PART, CH, BOTH, CH):
        r, now = _again(two, out, how)
        assert r.ok and not r.warnings
        folders = {n.split("/")[0] for n in now if "/" in n}
        want = {CH: {"Ch-01 - Goodwill", "Ch-02 - Ledger"}, PART: {"Theory", "MCQs", "Answers"}}
        assert folders == (want[CH] | want[PART] if how == BOTH else want[how])
        assert {p.name for p in (out / "Book").iterdir() if p.is_dir()} == folders, "an empty folder stays"
        assert len(now) == {CH: 7, PART: 7, BOTH: 12}[how]
        listed = json.loads((out / "Book" / MANIFEST_NAME).read_text(encoding="utf-8"))["files"]
        assert {f["name"] for f in listed} == set(now)
        seen.setdefault(how, sorted(now))
        assert seen[how] == sorted(now)
    assert set(first) == set(seen[CH])


def test_a_file_he_marked_up_is_never_taken_away(two, tmp_path):
    out = tmp_path / "out"
    _made(two, out, part_layout=PART)
    mine = out / "Book" / "MCQs" / "Ch-01 - Goodwill.pdf"
    mine.write_bytes(mine.read_bytes() + b"\n% his notes")
    r, now = _again(two, out, CH)
    assert r.ok and mine.is_file() and mine.read_bytes().endswith(b"his notes")


def test_only_the_missing_files_adds_the_other_folders(two, tmp_path):
    out = tmp_path / "out"
    _made(two, out)
    was = {p: p.stat().st_mtime_ns for p in (out / "Book").rglob("Ch-*/*.pdf")}
    r, now = _again(two, out, BOTH, only_missing=True)
    assert r.ok and len(r.files) == 5 and all(f.same_as for f in r.files)
    assert {p: p.stat().st_mtime_ns for p in was} == was and len(now) == 12
    listed = json.loads((out / "Book" / MANIFEST_NAME).read_text(encoding="utf-8"))["files"]
    assert len(listed) == 12
    (out / "Book" / "MCQs" / "Ch-02 - Ledger.pdf").unlink()
    r, again = _again(two, out, BOTH, only_missing=True)
    assert r.ok and [f.name for f in r.files] == ["MCQs/Ch-02 - Ledger.pdf"] and set(again) == set(now)
    r, _n = _again(two, out, PART, only_missing=True)                      # the chapter folders would stay: refused, nothing written
    assert r.status == ExportStatus.FAILED and set(_n) == set(now)


def test_stopped_in_the_middle_of_the_copies(two, tmp_path):
    two.fingerprint = fingerprint(Path(two.pdf_path))
    out, full = tmp_path / "out", {}
    for stop_after in range(3, 40, 4):
        n = [0]

        def cancel():
            n[0] += 1
            return n[0] > stop_after
        o = ExportOptions(subsection_files=True, book_name="Book", part_layout=BOTH, overwrite=True)
        r = export_book(two, Path(two.pdf_path), out / str(stop_after), o, cancel=cancel)
        folder = out / str(stop_after) / "Book"
        assert not list(folder.rglob(f"{safewrite.TEMP_PREFIX}*"))
        full[r.status] = full.get(r.status, 0) + 1
        for f in r.files:
            assert _sha(f.path) == f.sha256
        done = export_book(two, Path(two.pdf_path), out / str(stop_after), o)
        assert done.ok and len([p for p in folder.rglob("*.pdf") if "Index" not in p.name]) == 12
    assert full.get(ExportStatus.CANCELLED, 0) > 3


# ---------------------------------------------------------- History and By chapter

def test_no_part_is_listed_twice_and_its_twin_stands_in_when_it_is_gone(two, tmp_path):
    _got, r = _made(two, tmp_path / "out", part_layout=BOTH)
    folder = r.out_dir

    def parts(ch=0):
        return [(p.kind, [x.relative_to(folder).as_posix() for x in p.paths]) for p in read_split_book(folder).chapters[ch].parts if p.there]

    def lines():
        data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
        return [(x.name, x.paths[0].relative_to(folder).as_posix()) for x in inside.lines_of(folder, data) if x.chapter]
    first = parts()
    assert [k for k, _p in first] == ["Theory", "MCQs", "Answers"] and all(p[0].startswith("Ch-01") for _k, p in first)
    assert len(lines()) == 5 and all(p.startswith("Ch-") for _n, p in lines())
    (folder / "Ch-01 - Goodwill" / "Book - Ch-01 - Part 2 - MCQs.pdf").unlink()
    assert [k for k, _p in parts()] == ["Theory", "MCQs", "Answers"] and parts()[1][1] == ["MCQs/Ch-01 - Goodwill.pdf"]
    assert len(lines()) == 5 and "MCQs/Ch-01 - Goodwill.pdf" in [p for _n, p in lines()]


def test_by_part_alone_is_known_to_by_chapter_too(two, tmp_path):
    _got, r = _made(two, tmp_path / "out", part_layout=PART)
    for ch, name in zip(read_split_book(r.out_dir).chapters, ("Goodwill", "Ledger")):
        (p,) = gather.of_kind(ch, "MCQs")
        assert p.there and name in p.paths[0].name


# ------------------------------------------------------------------------ the setting

def test_the_setting_is_kept_and_a_wrong_one_is_by_chapter(tmp_path):
    s = Settings()
    assert s.part_layout == "chapter" and s.export_options().part_layout == CH
    s.part_layout = "both"
    s.save(tmp_path / "s.json")
    assert Settings.load(tmp_path / "s.json").export_options().part_layout == BOTH
    s.part_layout = "chapter"
    s.save(tmp_path / "s.json")
    assert "part_layout" not in (tmp_path / "s.json").read_text(encoding="utf-8")
    assert Settings.load(tmp_path / "s.json").part_layout == "chapter"
    (tmp_path / "s.json").write_text('{"part_layout": "upside down"}', encoding="utf-8")
    assert Settings.load(tmp_path / "s.json").part_layout == "chapter"


@pytest.mark.parametrize("i", range(3))
def test_the_counts_on_the_buttons_are_the_files_written(book, i):  # noqa: F811
    b, e = book
    b.setPartLayout(i)
    leave(b, e, 0, "Exercises")
    text, _ok = _export(b)
    now = files(e)
    assert len(part_files(e)) == (12 if i == 2 else 6)
    assert b._export_words(True).endswith(f"({len(now)})") and text.startswith(f"{len(now)} files written")
    assert "1 part left out" in text
    b.setPartLayout((i + 1) % 3)                                          # changed since: Replace leaves the new kind only
    _export(b)
    assert len(files(e)) == 3 + (12 if (i + 1) % 3 == 2 else 6)
    assert b._export_words(True).endswith(f"({len(files(e))})")


def test_review_says_where_the_parts_go(book):  # noqa: F811
    b, e = book
    ed = b.partsVm
    ed.openFor(0)
    assert ed.goesTo == f"Its parts go in the folder “{ed.folderText}”."
    b.setPartLayout(1)
    assert "MCQs" in ed.goesTo and ed.folderText not in ed.goesTo
    b.setPartLayout(2)
    assert "MCQs" in ed.goesTo and ed.folderText in ed.goesTo


def test_the_choice_is_on_the_output_tab_and_fits(window):  # noqa: F811
    win, b = window[0], window[1]
    more = win.findChild(QObject, "morePanel")
    for size in ((1266, 689), (1100, 640)):
        win.resize(*size)
        QTest.qWait(150)
        more.open()
        QTest.qWait(250)
        assert more.property("width") <= size[0] and more.property("y") + more.property("height") <= size[1]
        box = win.findChild(QObject, "partLayoutBox")
        assert box.property("count") == 3 and box.property("currentIndex") == b.partLayoutIndex
        more.close()
        QTest.qWait(150)
    combo = _find(win.findChild(QObject, "moreBody"), "partLayout")
    combo.activated.emit(2)
    QTest.qWait(50)
    assert b.settings.part_layout == "both" and b.partLayoutIndex == 2
