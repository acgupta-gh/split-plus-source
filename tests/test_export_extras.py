"""Export extras: part-page cuts, bookmarks, sub-section files, the per-book
index, searchable text, and two safety faults found in review (names that
collide within one run; the source reached through another path)."""
from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path

import pymupdf
import pytest

import _books
from splitplus import ocr
from splitplus.export import MANIFEST_NAME, ExportOptions, ExportStatus, PaperLayout, Preset, export_book
from splitplus.export.options import MidPage
from splitplus.fingerprint import fingerprint, sha256_file
from splitplus.models import (BookMode, BookPlan, Section, SectionKind, SubKind,
                              SubSection)

try:
    ocr.engine_language()
    HAVE_OCR = True
except ocr.OcrUnavailable:  # pragma: no cover
    HAVE_OCR = False

CUT = _books.CH2_CUT   # chapter 2 starts here on page 6


def cut_plan(pdf: Path) -> BookPlan:
    return BookPlan(str(pdf), fingerprint(pdf), _books.PAGES, sections=[
        Section(1, 6, SectionKind.CHAPTER, "Motion", "1", end_y=CUT, subsections=[
            SubSection(1, 0.0, SubKind.THEORY, "Theory", short="Theory"),
            SubSection(3, 0.48, SubKind.OBJECTIVE, "Multiple Choice Questions", short="MCQs"),
            SubSection(4, 0.0, SubKind.EXERCISES, "Short Answer Questions", short="Short Answer")]),
        Section(6, _books.PAGES, SectionKind.CHAPTER, "Force", "2", start_y=CUT),
    ])


@pytest.fixture
def tbook(tmp_path):
    return _books.make_text_book(tmp_path / "Physics.pdf")


def text_of(pdf: Path, page_index: int) -> str:
    with pymupdf.open(pdf) as d:
        return d[page_index].get_text()


# ----------------------------------------------------------------- part-page cuts


def test_crop_gives_each_file_its_own_half_with_selectable_text(tmp_path, tbook):
    src_hash = sha256_file(tbook)
    r = export_book(cut_plan(tbook), tbook, tmp_path / "o", ExportOptions(preset=Preset.LOSSLESS))
    assert r.ok, r.message
    bd = tmp_path / "o" / "Physics"
    ch1, ch2 = bd / "Physics - Ch-01 - Motion.pdf", bd / "Physics - Ch-02 - Force.pdf"
    with pymupdf.open(ch1) as d:
        assert d.page_count == 6
        last = d[-1]
        assert "TOPHALF6" in last.get_text() and "BOTTOMHALF6" not in last.get_text()
        assert last.search_for("TOPHALF6"), "text on the cut page stays selectable"
        assert abs(last.rect.height - _books.H * CUT) < 2
        assert "CHAPTER 2" not in last.get_text()
    with pymupdf.open(ch2) as d:
        first = d[0]
        assert "BOTTOMHALF6" in first.get_text() and "TOPHALF6" not in first.get_text()
        assert "CHAPTER 2" in first.get_text()
        assert abs(first.rect.height - _books.H * (1 - CUT)) < 2
        assert d.page_count == _books.PAGES - 5
    files = {f.name: f for f in r.files}
    assert files["Physics - Ch-01 - Motion.pdf"].cut_pages == [[6, 0.0, CUT]]
    assert files["Physics - Ch-02 - Force.pdf"].cut_pages == [[6, CUT, 1.0]]
    assert sha256_file(tbook) == src_hash


def test_overlap_keeps_the_whole_shared_page_in_both(tmp_path, tbook):
    r = export_book(cut_plan(tbook), tbook, tmp_path / "o",
                    ExportOptions(preset=Preset.LOSSLESS, mid_page=MidPage.OVERLAP))
    assert r.ok, r.message
    bd = tmp_path / "o" / "Physics"
    for name, idx in (("Physics - Ch-01 - Motion.pdf", -1), ("Physics - Ch-02 - Force.pdf", 0)):
        t = text_of(bd / name, idx)
        assert "TOPHALF6" in t and "BOTTOMHALF6" in t
    assert all(f.cut_pages == [] for f in r.files)


def test_crop_on_scanned_pages_resaved_and_copied(tmp_path, tbook):
    pic = _books.make_picture_book(tmp_path / "Scan.pdf", tbook, dpi=100)
    for preset in (Preset.HIGH_CRISP, Preset.LOSSLESS):
        out = tmp_path / preset.value
        r = export_book(cut_plan(pic), pic, out, ExportOptions(preset=preset))
        assert r.ok, r.message
        with pymupdf.open(out / "Scan" / "Scan - Ch-01 - Motion.pdf") as d:
            assert abs(d[-1].rect.height - _books.H * CUT) < 2
        with pymupdf.open(out / "Scan" / "Scan - Ch-02 - Force.pdf") as d:
            assert abs(d[0].rect.height - _books.H * (1 - CUT)) < 2


def test_bad_cut_refused_before_writing(tmp_path, tbook):
    plan = cut_plan(tbook)
    plan.sections[1].start_y = 0.3   # above where chapter 1 ends on the shared page
    r = export_book(plan, tbook, tmp_path / "o", ExportOptions())
    assert r.status == ExportStatus.FAILED and "inside the section before" in r.message
    assert not (tmp_path / "o").exists()

# ----------------------------------------------------------------- bookmarks


def test_bookmarks_list_subsections_or_the_title(tmp_path, tbook):
    r = export_book(cut_plan(tbook), tbook, tmp_path / "o", ExportOptions(preset=Preset.LOSSLESS))
    bd = tmp_path / "o" / "Physics"
    with pymupdf.open(bd / "Physics - Ch-01 - Motion.pdf") as d:
        toc = d.get_toc(False)
        assert [(e[0], e[1], e[2]) for e in toc] == [
            (1, "Theory", 1), (1, "Multiple Choice Questions", 3), (1, "Short Answer Questions", 4)]
        assert abs(toc[1][3]["to"].y - 0.48 * _books.H) < 8   # jumps to the heading, not the page top
    with pymupdf.open(bd / "Physics - Ch-02 - Force.pdf") as d:
        assert [e[:3] for e in d.get_toc()] == [[1, "Force", 1]]
    assert r.files[0].bookmarks == ["Theory", "Multiple Choice Questions", "Short Answer Questions"]


def test_bookmarks_off(tmp_path, tbook):
    export_book(cut_plan(tbook), tbook, tmp_path / "o", ExportOptions(bookmarks=False))
    with pymupdf.open(tmp_path / "o" / "Physics" / "Physics - Ch-01 - Motion.pdf") as d:
        assert d.get_toc() == []


def test_combined_paper_and_scheme_bookmarks_and_mid_page_scheme(tmp_path, tbook):
    plan = BookPlan(str(tbook), fingerprint(tbook), _books.PAGES, BookMode.SAMPLE_PAPERS, [
        Section(1, 6, SectionKind.SAMPLE_PAPER, "Sample Paper 1", "1", paired_with=1, end_y=CUT),
        Section(6, 11, SectionKind.MARKING_SCHEME, "Marking Scheme", "", paired_with=0, start_y=CUT),
    ])
    r = export_book(plan, tbook, tmp_path / "o",
                    ExportOptions(paper_layout=PaperLayout.COMBINED, preset=Preset.LOSSLESS))
    assert r.ok, r.message
    f = tmp_path / "o" / "Physics" / "Physics - Paper 01 - with Marking Scheme.pdf"
    with pymupdf.open(f) as d:
        assert [e[:3] for e in d.get_toc()] == [[1, "Sample Paper 1", 1], [1, "Marking Scheme", 7]]
        # page 6 appears twice: its top half closes the paper, its bottom half opens the scheme
        assert d.page_count == 12
        assert "TOPHALF6" in d[5].get_text() and "BOTTOMHALF6" not in d[5].get_text()
        assert "BOTTOMHALF6" in d[6].get_text() and "TOPHALF6" not in d[6].get_text()

def test_combined_file_without_cutting_has_the_shared_page_once(tmp_path, tbook):
    # mid_page "overlap": no cut, so page 6 (end of paper, start of scheme) is
    # one whole page, once; the scheme's bookmark lands on it (review LOW, 6 Dec 2026)
    plan = BookPlan(str(tbook), fingerprint(tbook), _books.PAGES, BookMode.SAMPLE_PAPERS, [
        Section(1, 6, SectionKind.SAMPLE_PAPER, "Sample Paper 1", "1", paired_with=1, end_y=CUT),
        Section(6, 11, SectionKind.MARKING_SCHEME, "Marking Scheme", "", paired_with=0, start_y=CUT),
    ])
    r = export_book(plan, tbook, tmp_path / "o",
                    ExportOptions(paper_layout=PaperLayout.COMBINED, preset=Preset.LOSSLESS,
                                  mid_page=MidPage.OVERLAP))
    assert r.ok, r.message
    f = tmp_path / "o" / "Physics" / "Physics - Paper 01 - with Marking Scheme.pdf"
    with pymupdf.open(f) as d:
        assert d.page_count == 11
        assert "TOPHALF6" in d[5].get_text() and "BOTTOMHALF6" in d[5].get_text()
        assert [e[:3] for e in d.get_toc()] == [[1, "Sample Paper 1", 1], [1, "Marking Scheme", 6]]


# ----------------------------------------------------------------- sub-section files


def test_subsection_files_off_by_default_and_named_when_on(tmp_path, tbook):
    r = export_book(cut_plan(tbook), tbook, tmp_path / "a", ExportOptions(preset=Preset.LOSSLESS))
    assert not any(f.kind == "subsection" for f in r.files)
    r = export_book(cut_plan(tbook), tbook, tmp_path / "b",
                    ExportOptions(preset=Preset.LOSSLESS, subsection_files=True))
    assert r.ok, r.message
    subs = {f.name: f for f in r.files if f.kind == "subsection"}
    # 2.4 (his choice): the parts go into a folder named like the chapter, numbered, beside
    # the chapter file, which stays exactly as before
    F = "Ch-01 - Motion/"
    theory, mcqs, short = (F + "Physics - Ch-01 - Part 1 - Theory.pdf", F + "Physics - Ch-01 - Part 2 - MCQs.pdf",
                           F + "Physics - Ch-01 - Part 3 - Short Answer.pdf")
    assert sorted(subs) == sorted([theory, mcqs, short])
    assert "Physics - Ch-01 - Motion.pdf" in {f.name for f in r.files if f.kind == "chapter"}
    assert subs[theory].source_ranges == [[1, 3]]
    assert subs[theory].cut_pages == [[3, 0.0, 0.48]]
    assert subs[mcqs].source_ranges == [[3, 3]]   # page 4 begins the next part
    assert subs[short].source_ranges == [[4, 6]]
    assert subs[short].cut_pages == [[6, 0.0, CUT]]
    bd = tmp_path / "b" / "Physics"
    with pymupdf.open(bd / mcqs) as d:
        assert "MULTIPLE CHOICE QUESTIONS" in d[0].get_text()
        assert d.get_toc()[0][1] == "Multiple Choice Questions"

# ----------------------------------------------------------------- index file


def test_index_pdf_and_csv_list_every_file(tmp_path, tbook):
    r = export_book(cut_plan(tbook), tbook, tmp_path / "o", ExportOptions(subsection_files=True))
    assert r.ok
    bd = tmp_path / "o" / "Physics"
    assert sorted(p.name for p in r.index_paths) == ["Physics - Index.csv", "Physics - Index.pdf"]
    rows = list(csv.reader(io.StringIO((bd / "Physics - Index.csv").read_text(encoding="utf-8-sig"))))
    assert rows[0][:4] == ["File", "Kind", "Title", "Source pages"]
    assert [r_[0] for r_ in rows[1:]] == [f.name for f in r.files]
    assert rows[1][3] == "1-6" and "p.6 top 48%" in rows[1][5]
    with pymupdf.open(bd / "Physics - Index.pdf") as d:
        text = " ".join(p.get_text() for p in d).replace("\n", " ")
    for f in r.files:
        assert f.title.split(" - ")[0] in text
    m = json.loads((bd / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert m["index_files"] == ["Physics - Index.pdf", "Physics - Index.csv"]


def test_no_index_when_off_or_cancelled(tmp_path, tbook):
    r = export_book(cut_plan(tbook), tbook, tmp_path / "a", ExportOptions(index_file=False))
    assert r.ok and not list((tmp_path / "a").rglob("*Index*"))
    calls = {"n": 0}

    def cancel():
        calls["n"] += 1
        return calls["n"] > 8
    r = export_book(cut_plan(tbook), tbook, tmp_path / "b", ExportOptions(), cancel=cancel)
    assert r.cancelled and not list((tmp_path / "b").rglob("*Index*"))

# ----------------------------------------------------------------- searchable text


@pytest.mark.skipif(not HAVE_OCR, reason="Windows OCR unavailable")
@pytest.mark.parametrize("preset", [Preset.LOSSLESS, Preset.HIGH_CRISP])
def test_searchable_text_on_scanned_pages(tmp_path, tbook, preset):
    pic = _books.make_picture_book(tmp_path / "Scan.pdf", tbook, dpi=200)
    plan = cut_plan(pic)
    plain = export_book(plan, pic, tmp_path / "plain", ExportOptions(preset=preset))
    r = export_book(plan, pic, tmp_path / "ocr", ExportOptions(preset=preset, searchable_text=True))
    assert r.ok, r.message
    f1 = tmp_path / "ocr" / "Scan" / "Scan - Ch-01 - Motion.pdf"
    with pymupdf.open(f1) as d:
        hits = d[2].search_for("MULTIPLE")
        assert hits, "the heading on a scanned page can be found"
        # found where it is printed: about 49-51% down the page
        assert 0.45 < hits[0].y0 / d[2].rect.height < 0.53
        assert d[0].search_for("CHAPTER")
        # the cut page carries only its own words
        assert "TOPHALF6" in d[-1].get_text().replace(" ", "") and "BOTTOMHALF6" not in d[-1].get_text()
        # invisible: the page looks the same as without text
        with pymupdf.open(tmp_path / "plain" / "Scan" / "Scan - Ch-01 - Motion.pdf") as p:
            a = d[2].get_pixmap(dpi=40).samples
            b = p[2].get_pixmap(dpi=40).samples
            assert a == b
    assert r.files[0].searchable_pages == [1, 2, 3, 4, 5, 6]
    grow = sum(f.size_bytes for f in r.files) / sum(f.size_bytes for f in plain.files)
    assert grow < 1.5, f"searchable text made the files {grow:.2f}x bigger"


@pytest.mark.skipif(not HAVE_OCR, reason="Windows OCR unavailable")
def test_searchable_text_skips_pages_with_text(tmp_path, tbook):
    r = export_book(cut_plan(tbook), tbook, tmp_path / "o", ExportOptions(searchable_text=True))
    assert r.ok and all(f.searchable_pages == [] for f in r.files)
    with pymupdf.open(tmp_path / "o" / "Physics" / "Physics - Ch-01 - Motion.pdf") as d:
        assert len(d[0].search_for("CHAPTER 1")) == 1   # not doubled

# ----------------------------------------------------------------- review faults


def test_same_name_twice_in_one_run_never_replaces_with_overwrite(tmp_path):
    """Two papers both numbered 1 (Set A / Set B) used to land on one name and,
    with overwrite on, the second silently replaced the first."""
    pdf = _books.make_text_book(tmp_path / "SP.pdf")
    plan = _books.rest_left_out(BookPlan(str(pdf), fingerprint(pdf), _books.PAGES, BookMode.SAMPLE_PAPERS, [
        Section(1, 3, SectionKind.SAMPLE_PAPER, "Set A Paper 1", "1"),
        Section(4, 5, SectionKind.SAMPLE_PAPER, "Set B Paper 1", "1"),
        Section(7, 8, SectionKind.CHAPTER, "", ""),
        Section(9, 10, SectionKind.CHAPTER, "", ""),
    ]))
    for overwrite in (True, False):
        out = tmp_path / f"o{overwrite}"
        r = export_book(plan, pdf, out, ExportOptions(overwrite=overwrite, preset=Preset.LOSSLESS))
        assert r.ok, r.message
        names = [f.name for f in r.files]
        assert len(set(n.lower() for n in names)) == 4, names
        assert "SP - Paper 01.pdf" in names and "SP - Paper 01 (2).pdf" in names
        for f in r.files:
            assert f.path.is_file()
            with pymupdf.open(f.path) as d:
                assert d.page_count == f.page_count
        m = json.loads((out / "SP" / MANIFEST_NAME).read_text(encoding="utf-8"))
        assert len({f["name"] for f in m["files"]}) == 4


def test_overwrite_never_replaces_the_source_through_a_junction(tmp_path):
    """The source reached by another spelling (a folder junction) was not
    recognised, and overwrite replaced the book itself."""
    import _winapi
    real = tmp_path / "real"
    real.mkdir()
    pdf = _books.make_text_book(real / "Book.pdf")
    alias = tmp_path / "alias"
    try:
        _winapi.CreateJunction(str(real), str(alias))
    except OSError as e:  # pragma: no cover
        pytest.skip(f"cannot make a junction here: {e}")
    before = sha256_file(pdf)
    plan = _books.rest_left_out(BookPlan(str(pdf), fingerprint(pdf), _books.PAGES, sections=[
        Section(1, 5, SectionKind.CHAPTER, "Book", "1")]))
    r = export_book(plan, pdf, alias, ExportOptions(overwrite=True, book_subfolder=False, chapter_pattern="{title}",
                                                    index_file=False, preset=Preset.LOSSLESS))
    assert r.ok, r.message
    assert sha256_file(pdf) == before, "the source book was replaced"
    assert [f.name for f in r.files] == ["Book (2).pdf"]
    os.rmdir(alias)  # remove the junction itself, never what it points to


@pytest.mark.parametrize("rot", [0, 90, 180, 270])
def test_part_page_cut_never_loses_or_doubles_a_line(rot):
    # 12 pt text on 13 pt spacing (text boxes overlap). For cuts all over the
    # page, every line must end up in exactly one of the two halves
    # (review, 6 Dec 2026: the old crop removed a touching line from both).
    import pymupdf
    from splitplus.export.pages import crop_page
    n = 31

    def page_doc():
        doc = pymupdf.open()
        pg = doc.new_page(width=420, height=595)
        for k in range(n):
            pg.insert_text((40, 40 + 13 * k), f"Body line {k:02d} alpha beta", fontsize=12)
        pg.set_rotation(rot)
        return doc

    for i in range(0, 200, 9):
        cut = 0.25 + i * 0.0025
        a, b = page_doc(), page_doc()
        crop_page(a[0], 0.0, cut)
        crop_page(b[0], cut, 1.0)
        ta, tb = a[0].get_text(), b[0].get_text()
        for k in range(n):
            where = (f"Body line {k:02d}" in ta) + (f"Body line {k:02d}" in tb)
            assert where == 1, f"rotation {rot}, cut {cut:.4f}: line {k} is in {where} halves"
