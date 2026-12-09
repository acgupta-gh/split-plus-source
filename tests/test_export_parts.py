"""Book structure in the export (approved 6 Dec 2026): a book with Parts
("Part A: Statistics for Economics", "Part B: Indian Economic Development",
"Practice Papers"), each restarting its chapter numbers, names its files
"<book> - Part B - Ch-01 - Title", groups the index by Part, records the Part
in the manifest and, when asked, puts each Part in its own folder.

The Part is read as getattr(section, "part", ""), so it is set here with
setattr: these tests work before and after Section gains the field."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pymupdf
import pytest

import _books
from splitplus.export import MANIFEST_NAME, ExportOptions, PaperLayout, Preset, export_book
from splitplus.export import naming
from splitplus.fingerprint import fingerprint
from splitplus.models import BookMode, BookPlan, Section, SectionKind, SubKind, SubSection

PA = "Part A: Statistics for Economics"
PB = "Part B: Indian Economic Development"
PP = "Practice Papers"


def _with_part(s: Section, part: str) -> Section:
    setattr(s, "part", part)
    return s


def parts_plan(pdf: Path) -> BookPlan:
    """Front matter, two Parts that each start again at Chapter 1 (both
    titled 'Introduction'), then practice papers with their marking scheme."""
    secs = [
        _with_part(Section(1, 1, SectionKind.FRONT_MATTER, "Contents"), ""),
        _with_part(Section(2, 3, SectionKind.CHAPTER, "Introduction", "1"), PA),
        _with_part(Section(4, 5, SectionKind.CHAPTER, "Collection of Data", "2"), PA),
        _with_part(Section(6, 7, SectionKind.CHAPTER, "Introduction", "1"), PB),
        _with_part(Section(8, 9, SectionKind.CHAPTER, "", ""), PB),      # unnumbered: 2nd in Part B
        _with_part(Section(10, 10, SectionKind.SAMPLE_PAPER, "Practice Paper 1", "1", paired_with=6), PP),
        _with_part(Section(11, 11, SectionKind.MARKING_SCHEME, "Marking Scheme 1", "1", paired_with=5), PP),
    ]
    return BookPlan(str(pdf), fingerprint(pdf), _books.PAGES, BookMode.TEXTBOOK, secs)


@pytest.fixture
def ebook(tmp_path):
    return _books.make_text_book(tmp_path / "Economics.pdf")


def opts(**kw) -> ExportOptions:
    return ExportOptions(preset=Preset.LOSSLESS, include_front_matter=True, **kw)


# ----------------------------------------------------------------- the label


@pytest.mark.parametrize("title, label", [
    (PA, "Part A"), (PB, "Part B"), ("PART-c Something", "Part C"), ("Part II: Macro", "Part II"),
    ("Section II Microeconomics", "Section II"), ("Unit 3 Ecology", "Unit 3"), ("Part One - Intro", "Part One"),
    (PP, "Practice Papers"), ("Sections of a book", "Sections of a book"), ("", ""),
    ("Part: Why? <Really>", "Part - Why - Really"),
])
def test_part_label(title, label):
    assert naming.part_label(title) == label


def test_part_label_long_title_is_cut_safely():
    lab = naming.part_label("Questions from the previous years' board examinations with complete solutions")
    assert 0 < len(lab) <= naming.PART_LABEL_MAX and lab == naming.safe_name(lab)
    assert not lab.endswith((" ", ".", "-"))


# ----------------------------------------------------------------- names


def test_names_carry_the_part_after_the_book(tmp_path, ebook):
    r = export_book(parts_plan(ebook), ebook, tmp_path / "o", opts())
    assert r.ok, r.message
    assert [f.name for f in r.files] == [
        "Economics - 00 - Contents.pdf",
        "Economics - Part A - Ch-01 - Introduction.pdf",
        "Economics - Part A - Ch-02 - Collection of Data.pdf",
        "Economics - Part B - Ch-01 - Introduction.pdf",
        "Economics - Part B - Ch-02.pdf",
        "Economics - Practice Papers - Paper 01.pdf",
        "Economics - Practice Papers - Paper 01 - Marking Scheme.pdf",
    ]
    for f in r.files:
        assert f.path.is_file()


def test_two_parts_each_with_chapter_1_give_two_distinct_files(tmp_path, ebook):
    r = export_book(parts_plan(ebook), ebook, tmp_path / "o", opts())
    assert r.ok
    intro = [f for f in r.files if f.title == "Introduction"]
    assert len(intro) == 2 and intro[0].path != intro[1].path
    assert [f.source_ranges for f in intro] == [[[2, 3]], [[6, 7]]]
    assert not any("(2)" in f.name for f in r.files)   # told apart by the Part, not by a copy number
    for f in intro:
        with pymupdf.open(f.path) as d:
            assert d.page_count == 2


def test_book_without_parts_keeps_its_names(tmp_path, ebook):
    plan = parts_plan(ebook)
    for s in plan.sections:
        setattr(s, "part", "")
    r = export_book(plan, ebook, tmp_path / "o", opts())
    assert r.ok
    names = [f.name for f in r.files]
    assert names[:5] == ["Economics - 00 - Contents.pdf", "Economics - Ch-01 - Introduction.pdf",
                         "Economics - Ch-02 - Collection of Data.pdf", "Economics - Ch-01 - Introduction (2).pdf",
                         "Economics - Ch-04.pdf"]   # unnumbered: counted across the whole book, as before
    assert all(f.book_part == "" for f in r.files)


def test_plan_from_before_the_part_field_still_exports(tmp_path, ebook):
    """A Section without any 'part' attribute at all (plans made before)."""
    plan = BookPlan(str(ebook), fingerprint(ebook), _books.PAGES, sections=[
        Section(1, 5, SectionKind.CHAPTER, "Alpha", "1"), Section(6, 11, SectionKind.CHAPTER, "Beta", "2")])
    for s in plan.sections:
        if "part" in vars(s):
            delattr(s, "part")   # falls back to the class default, or no attribute at all
    r = export_book(plan, ebook, tmp_path / "o", opts())
    assert r.ok and [f.name for f in r.files] == ["Economics - Ch-01 - Alpha.pdf", "Economics - Ch-02 - Beta.pdf"]


def test_subsection_files_and_combined_papers_carry_the_part(tmp_path, ebook):
    plan = parts_plan(ebook)
    plan.sections[3].subsections = [SubSection(6, 0.0, SubKind.THEORY, "Theory", short="Theory"),
                                    SubSection(7, 0.0, SubKind.OBJECTIVE, "Multiple Choice Questions",
                                               short="MCQs")]
    r = export_book(plan, ebook, tmp_path / "o",
                    opts(subsection_files=True, paper_layout=PaperLayout.COMBINED))
    assert r.ok, r.message
    names = {f.name: f for f in r.files}
    mcqs = "Part B - Ch-01 - Introduction/Economics - Part B - Ch-01 - Part 2 - MCQs.pdf"   # 2.4: a folder per chapter
    assert mcqs in names, sorted(names)
    assert names[mcqs].book_part == PB
    assert "Economics - Practice Papers - Paper 01 - with Marking Scheme.pdf" in names


# ----------------------------------------------------------------- index and manifest


def test_index_groups_by_part_and_csv_has_the_part_column(tmp_path, ebook):
    r = export_book(parts_plan(ebook), ebook, tmp_path / "o", opts())
    assert r.ok
    bd = tmp_path / "o" / "Economics"
    rows = list(csv.reader(io.StringIO((bd / "Economics - Index.csv").read_text(encoding="utf-8-sig"))))
    assert rows[0][:4] == ["File", "Kind", "Title", "Source pages"] and rows[0][-1] == "Part"
    assert [x[-1] for x in rows[1:]] == ["", PA, PA, PB, PB, PP, PP]
    with pymupdf.open(bd / "Economics - Index.pdf") as d:
        text = " ".join(p.get_text() for p in d).replace("\n", " ")
    at = [text.find(h) for h in (PA, PB, PP)]
    assert all(a >= 0 for a in at) and at == sorted(at), at
    # each heading comes before its Part's files and after the previous Part's
    assert text.find("Economics - Part A - Ch-01") > at[0]
    assert at[0] < text.find("Economics - Part A - Ch-02") < at[1] < text.find("Economics - Part B - Ch-01") < at[2]
    assert text.count(PA) == 1 and text.count(PB) == 1   # one heading per Part, not one per row


def test_index_of_a_book_without_parts_has_no_headings(tmp_path, ebook):
    plan = parts_plan(ebook)
    for s in plan.sections:
        setattr(s, "part", "")
    r = export_book(plan, ebook, tmp_path / "o", opts())
    bd = tmp_path / "o" / "Economics"
    rows = list(csv.reader(io.StringIO((bd / "Economics - Index.csv").read_text(encoding="utf-8-sig"))))
    assert all(x[-1] == "" for x in rows[1:])
    with pymupdf.open(bd / "Economics - Index.pdf") as d:
        assert "Not in a Part" not in " ".join(p.get_text() for p in d)


def test_manifest_records_the_part_of_every_file(tmp_path, ebook):
    r = export_book(parts_plan(ebook), ebook, tmp_path / "o", opts(max_mb=0))
    assert r.ok
    m = json.loads((tmp_path / "o" / "Economics" / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert [f["book_part"] for f in m["files"]] == ["", PA, PA, PB, PB, PP, PP]
    assert all(f["part"] is None for f in m["files"])   # "part" stays the size-cap piece number
    assert m["options"]["part_folders"] is False


# ----------------------------------------------------------------- folders


def test_part_folders_off_by_default_everything_in_the_book_folder(tmp_path, ebook):
    r = export_book(parts_plan(ebook), ebook, tmp_path / "o", opts())
    assert r.ok
    bd = tmp_path / "o" / "Economics"
    assert all(f.path.parent == bd for f in r.files)
    assert not [p for p in bd.iterdir() if p.is_dir()]


def test_part_folders_on(tmp_path, ebook):
    r = export_book(parts_plan(ebook), ebook, tmp_path / "o", opts(part_folders=True))
    assert r.ok, r.message
    bd = tmp_path / "o" / "Economics"
    assert [f.name for f in r.files] == [
        "Economics - 00 - Contents.pdf",                                    # front matter stays on top
        "Part A/Economics - Part A - Ch-01 - Introduction.pdf",
        "Part A/Economics - Part A - Ch-02 - Collection of Data.pdf",
        "Part B/Economics - Part B - Ch-01 - Introduction.pdf",
        "Part B/Economics - Part B - Ch-02.pdf",
        "Practice Papers/Economics - Practice Papers - Paper 01.pdf",
        "Practice Papers/Economics - Practice Papers - Paper 01 - Marking Scheme.pdf",
    ]
    assert sorted(p.name for p in bd.iterdir() if p.is_dir()) == ["Part A", "Part B", "Practice Papers"]
    assert (bd / "Economics - Index.pdf").is_file() and (bd / MANIFEST_NAME).is_file()


def test_part_folders_with_paper_subfolders(tmp_path, ebook):
    r = export_book(parts_plan(ebook), ebook, tmp_path / "o",
                    opts(part_folders=True, paper_layout=PaperLayout.SUBFOLDERS))
    assert r.ok
    names = [f.name for f in r.files]
    assert "Practice Papers/Question Papers/Economics - Practice Papers - Paper 01.pdf" in names
    assert "Practice Papers/Marking Schemes/Economics - Practice Papers - Paper 01 - Marking Scheme.pdf" in names


def test_part_folders_on_a_book_without_parts_changes_nothing(tmp_path, ebook):
    plan = parts_plan(ebook)
    for s in plan.sections:
        setattr(s, "part", "")
    a = export_book(plan, ebook, tmp_path / "a", opts())
    b = export_book(plan, ebook, tmp_path / "b", opts(part_folders=True))
    assert a.ok and b.ok and [f.name for f in a.files] == [f.name for f in b.files]


def test_long_part_titles_stay_under_the_windows_path_limit(tmp_path, ebook):
    plan = parts_plan(ebook)
    long = "An extremely long part title that goes on and on " * 3
    for s in plan.sections[1:5]:
        setattr(s, "part", long)
        s.title = "A very long chapter title " * 6
    r = export_book(plan, ebook, tmp_path / "o", opts(part_folders=True))
    assert r.ok, r.message
    for f in r.files:
        assert len(str(f.path)) <= naming.MAX_PATH
