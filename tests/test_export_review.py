"""The fresh review of Replace / "Only the missing files" (19 Dec 2026): five faults, each with a
test that failed before the fix. Made-up PDFs; export only, no window."""
import json
import os

import pymupdf
import pytest

from splitplus.export import MANIFEST_NAME, ExportOptions, ExportStatus, export_book
from splitplus.fingerprint import fingerprint
from splitplus.models import BookPlan, FixKind, PageFix, Section, SubKind, SubSection


def _pdf(path, pages=20, fat=False):
    doc = pymupdf.open()
    for i in range(1, pages + 1):
        page = doc.new_page()
        for k in range(1, 11):
            page.insert_text((72, 40 + k * 70), f"page {i} line {k}")
        if fat:
            pix = pymupdf.Pixmap(pymupdf.csRGB, 500, 500, os.urandom(750000), False)
            page.insert_image(pymupdf.Rect(100, 100, 300, 300), pixmap=pix)
    doc.save(path)
    doc.close()
    return path


@pytest.fixture
def src(tmp_path):
    return _pdf(tmp_path / "Book.pdf")


def _plan(src, *secs, pages=20, **kw):
    return BookPlan(str(src), fingerprint(src), pages, sections=list(secs), **kw)


def _ch(a, b, title, n, **kw):
    return Section(a, b, title=title, number=n, **kw)


def _go(plan, src, out, **opts):
    return export_book(plan, src, out, ExportOptions(overwrite=True, book_subfolder=True, **opts))


def _of(r, word):
    return next(f.path for f in r.files if word in f.name)


def _listed(r):
    return [f["name"] for f in json.loads((r.out_dir / MANIFEST_NAME).read_text(encoding="utf-8"))["files"]]


def _mark_up(path):
    """He highlights something in a file (saved in place)."""
    with pymupdf.open(path) as d:
        d[0].add_highlight_annot(pymupdf.Rect(72, 90, 200, 115))
        d.saveIncr()


def _marks(path):
    with pymupdf.open(path) as d:
        return len(list(d[0].annots()))


@pytest.mark.parametrize("change", ["boundary", "turn", "move"])
def test_missing_files_are_not_written_beside_files_of_an_older_plan(src, tmp_path, change):
    """Chapter 2 from its new page beside chapter 1 ending at its old one: pages in no file."""
    r = _go(_plan(src, _ch(1, 10, "Alpha", "1"), _ch(11, 20, "Beta", "2")), src, tmp_path / "o")
    os.remove(_of(r, "Beta"))
    cut = 12 if change == "boundary" else 10
    plan = _plan(src, _ch(1, cut, "Alpha", "1"), _ch(cut + 1, 20, "Beta", "2"))
    if change == "turn":
        plan.fixes = [PageFix(3, FixKind.ROTATE, 90)]
    if change == "move":
        plan.page_edits.add_order((4, 3))
    again = _go(plan, src, tmp_path / "o", only_missing=True)
    assert again.status == ExportStatus.FAILED and "before your latest changes" in again.message
    assert not _of(r, "Beta").exists()                          # nothing was written
    assert _go(plan, src, tmp_path / "o").ok                     # Replace brings it all up to date


def test_the_missing_file_alone_when_nothing_changed(src, tmp_path):
    plan = _plan(src, _ch(1, 10, "Alpha", "1"), _ch(11, 20, "Beta", "2"), fixes=[PageFix(3, FixKind.ROTATE, 90)])
    r = _go(plan, src, tmp_path / "o")
    stamp = _of(r, "Alpha").stat().st_mtime_ns
    os.remove(_of(r, "Beta"))
    again = _go(plan, src, tmp_path / "o", only_missing=True)
    assert again.ok and len(again.files) == 1 and _of(r, "Beta").exists()
    assert _of(r, "Alpha").stat().st_mtime_ns == stamp
    os.remove(_of(r, "Alpha"))                                  # the kept file's mark was carried over too
    assert _go(plan, src, tmp_path / "o", only_missing=True).ok


def test_a_piece_he_marked_up_is_never_written_over_by_the_missing_files(tmp_path):
    fat = _pdf(tmp_path / "Fat.pdf", fat=True)
    plan = _plan(fat, _ch(1, 20, "Alpha", "1"))
    r = _go(plan, fat, tmp_path / "o", max_mb=5)
    assert len(r.files) > 2
    _mark_up(r.files[0].path)
    os.remove(r.files[1].path)
    again = _go(plan, fat, tmp_path / "o", max_mb=5, only_missing=True)
    assert again.status == ExportStatus.FAILED and "you changed a piece" in again.message
    assert _marks(r.files[0].path) == 1


def _two_sharing_page_10():
    theory, answers = SubKind.THEORY, SubKind.ANSWERS
    return (_ch(1, 10, "Alpha", "1", end_y=0.5, subsections=[SubSection(1, 0.0, theory, "Theory", by_hand=True),
                                                             SubSection(10, 0.0, answers, "Answers", by_hand=True)]),
            _ch(10, 20, "Beta", "2", start_y=0.5, subsections=[SubSection(10, 0.5, theory, "Theory", by_hand=True),
                                                               SubSection(15, 0.0, answers, "Answers", by_hand=True)]))


def test_an_unticked_chapters_part_on_the_shared_page_stays(src, tmp_path):
    r = _go(_plan(src, *_two_sharing_page_10()), src, tmp_path / "o", subsection_files=True)
    all_files = {f.path for f in r.files}
    a, b = _two_sharing_page_10()
    a.included = False
    again = _go(_plan(src, a, b), src, tmp_path / "o", subsection_files=True)
    assert again.ok and again.removed == [] and all(p.exists() for p in all_files)
    a, b = _two_sharing_page_10()                               # ... and the ticked one's old parts still go
    a.included = False
    b.subsections = [b.subsections[0]]
    b.title = "Gamma"
    again = _go(_plan(src, a, b), src, tmp_path / "o", subsection_files=True)
    left = {p for p in all_files if p.exists()}
    assert left == {p for p in all_files if "Alpha" in str(p)}


@pytest.mark.parametrize("way", ["missing", "unticked"])
def test_a_file_he_marked_up_stays_in_the_index_and_the_record(src, tmp_path, way):
    secs = (_ch(1, 10, "Alpha", "1"), _ch(11, 20, "Beta", "2"))
    r = _go(_plan(src, *secs), src, tmp_path / "o", index_file=True)
    alpha = _of(r, "Alpha")
    _mark_up(alpha)
    if way == "missing":
        os.remove(_of(r, "Beta"))
    else:
        secs[0].included = False
    again = _go(_plan(src, *secs), src, tmp_path / "o", index_file=True, only_missing=way == "missing")
    assert again.ok and again.kept == 1 and _marks(alpha) == 1
    assert len(_listed(again)) == 2
    assert "Alpha" in next(r.out_dir.glob("*Index.csv")).read_text(encoding="utf-8-sig")
    secs[0].included, secs[0].title = True, "Renamed"           # a later Replace never deletes his marks
    last = _go(_plan(src, *secs), src, tmp_path / "o", index_file=True)
    assert last.ok and alpha.exists() and _marks(alpha) == 1
    assert not any("Alpha" in n for n in _listed(last))         # out of date: not in the list of this export


def test_keep_whole_takes_its_old_part_files_away(src, tmp_path):
    a, b = _two_sharing_page_10()
    b.keep_whole = True
    r = _go(_plan(src, a, b), src, tmp_path / "o", subsection_files=True)
    parts = [f.path for f in r.files if f.kind == "subsection"]
    assert parts
    a.keep_whole = True
    again = _go(_plan(src, a, b), src, tmp_path / "o", subsection_files=True)
    assert again.ok and not any(p.exists() for p in parts)


def test_an_old_file_with_the_only_copy_of_an_unticked_chapter_stays(src, tmp_path):
    """One chapter exported, then split in two and only the second half ticked: the old file is
    the only one that holds the first half's pages."""
    r = _go(_plan(src, _ch(1, 20, "Alpha", "1")), src, tmp_path / "o")
    old = r.files[0].path
    first = _ch(1, 5, "Alpha", "1", included=False)
    again = _go(_plan(src, first, _ch(6, 20, "Beta", "2")), src, tmp_path / "o")
    assert again.ok and old.exists() and again.removed == []


def test_a_chapter_renamed_since_is_not_there_twice(src, tmp_path):
    """Second review: the new name counted as missing, and the file of the old name stayed too."""
    r = _go(_plan(src, _ch(1, 10, "Alpha", "1"), _ch(11, 20, "Beta", "2")), src, tmp_path / "o")
    plan = _plan(src, _ch(1, 10, "Alpha", "1"), _ch(11, 20, "Better name", "2"))
    again = _go(plan, src, tmp_path / "o", only_missing=True)
    assert again.status == ExportStatus.FAILED and "Beta" in again.message
    assert not [p for p in r.out_dir.rglob("*.pdf") if "Better" in p.name]
