"""One damaged page never stops an export, and is never taken for an empty page (27 Dec 2026).

A page the PDF library cannot copy ended the whole export ("Unexpected problem while writing..."):
no later chapter was written. Now a picture of the page, or a page saying that it is damaged, stands
in its place, and the result names it. Made-up books only; nothing outside tmp_path."""
from __future__ import annotations

import os

import cv2
import numpy as np
import pymupdf
import pytest

from splitplus.engine import analyze, pages as P
from splitplus.engine.polish import UNREAD_NEAR
from splitplus.export import ExportOptions, ExportStatus, Preset, export_book, exporter, pages
from splitplus.export.options import Compression
from splitplus.models import Certainty, FixKind, PageFix, SubKind, SubSection
from splitplus.pageedits import PageEdits, Source
from tests.test_engine import H, W, textbook
from tests.test_round2_engine import as_pictures, needs_ocr

BAD = 12            # a page in the middle of chapter 2 (pages 8-13)
OPENER = 14         # the first page of chapter 3
CUT = 0.271         # a white gap between two lines of that page


def _stream(doc, data: bytes) -> int:
    x = doc.get_new_xref()
    doc.update_object(x, "<<>>")
    doc.update_stream(x, data)
    return x


def lost(doc, no):
    """Its contents are gone from the file (a PDF cut short): it draws as white paper, copying it fails."""
    doc.xref_set_key(doc[no - 1].xref, "Contents", "99999 0 R")


def nested(doc, no):
    """Drawings inside drawings without end: neither its text, nor its picture, nor a copy can be had."""
    inner = None
    for _ in range(300):
        x = doc.get_new_xref()
        res = f"/Resources<</XObject<</X {inner} 0 R>>>>" if inner else ""
        doc.update_object(x, f"<</Type/XObject/Subtype/Form/BBox[0 0 600 800]{res}>>")
        doc.update_stream(x, b"q /X Do Q" if inner else b"0 0 10 10 re f")
        inner = x
    page = doc[no - 1].xref
    doc.xref_set_key(page, "Resources", f"<</XObject<</X {inner} 0 R>>>>")
    doc.xref_set_key(page, "Contents", f"{_stream(doc, b'q /X Do Q')} 0 R")


def loose_end(doc, no):
    """It names something that is not in the file and does not use it: it draws well, copying it fails."""
    doc.xref_set_key(doc[no - 1].xref, "PieceInfo", "<</X 99999 0 R>>")
    doc.xref_set_key(doc[no - 1].xref, "Annots", "[99999 0 R]")
    doc.xref_set_key(doc[no - 1].xref, "Group", "99999 0 R")
    kind, value = doc.xref_get_key(doc[no - 1].xref, "Resources")
    if kind == "xref":
        doc.xref_set_key(int(value.split()[0]), "ExtGState", "<</G9 99999 0 R>>")
    else:
        doc.xref_set_key(doc[no - 1].xref, "Resources", value.rstrip()[:-2] + "/ExtGState<</G9 99999 0 R>>>>")


@pytest.fixture(scope="module")
def good(tmp_path_factory):
    path = tmp_path_factory.mktemp("good") / "Book.pdf"
    textbook(path, contents=True)
    return path


@pytest.fixture(scope="module")
def plan_of_good(good):
    return analyze(good)


def damaged(good, tmp_path, how, *nos):
    path = tmp_path / "Book.pdf"
    with pymupdf.open(good) as doc:
        for no in nos or (BAD,):
            how(doc, no)
        doc.save(path)
    return path


def run(pdf, out, plan=None, cleaner=None, change=None, **opts):
    """(the result, {file name without .pdf: an open PDF})"""
    plan = plan or analyze(pdf)
    if change:
        change(plan)
    r = export_book(plan, pdf, out, ExportOptions(**{"index_file": False, **opts}), cleaner=cleaner)
    return r, {f.path.stem: pymupdf.open(f.path) for f in r.files}


def said(r) -> str:
    return " ".join(w for w in r.warnings if "amaged" in w)


def picture(page, dpi=60) -> np.ndarray:
    p = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    return np.frombuffer(p.samples, np.uint8).reshape(p.height, p.stride)[:, : p.width].astype(int)


def alike(a, b) -> bool:
    """The same picture, soft edges apart (upside down gives over 10, three pixels off over 3)."""
    a, b = (cv2.blur(picture(x).astype(np.uint8), (5, 5)).astype(int) for x in (a, b))
    return a.shape == b.shape and np.abs(a - b).mean() < 2.5


# ------------------------------------------------------- the export goes on

@pytest.mark.parametrize("how", [lost, nested, loose_end])
@pytest.mark.parametrize("opts", [
    {}, {"compression": Compression.OFF}, {"max_mb": 0.02}, {"preset": Preset.HIGH_CRISP}, {"searchable_text": True},
    {"include_front_matter": True, "compression": Compression.LOOKS_IDENTICAL}],
    ids=["usual", "no compression", "size limit", "scans saved again", "searchable", "looks identical"])
def test_every_chapter_is_written(good, plan_of_good, tmp_path, how, opts):
    pdf = damaged(good, tmp_path, how)
    r, files = run(pdf, tmp_path / "out", **opts)
    assert r.status is ExportStatus.DONE, r.message
    want = sum(s.end_page - s.start_page + 1 for s in plan_of_good.sections
               if s.kind.value == "chapter" or opts.get("include_front_matter"))
    assert sum(d.page_count for d in files.values()) == want
    # every other page is the book's own page, in its order
    got = []
    for f in r.files:
        with pymupdf.open(f.path) as d:
            places = [p for a, b in f.source_ranges for p in range(a, b + 1)]
            assert len(places) == d.page_count
            got += [(p, d[k].get_text()) for k, p in enumerate(places)]
    with pymupdf.open(good) as book:
        for p, text in got:
            if p != BAD:
                assert text == book[p - 1].get_text(), f"page {p}"
    assert f"Page {BAD} " in said(r) and said(r).count(str(BAD)) == 1
    assert not list((tmp_path / "out").rglob("*.tmp")) and not list((tmp_path / "out").rglob("~*"))


def page_of(r, no):
    """(the PDF page standing for book page no, the file's record)"""
    for f in r.files:
        k = 0
        for a, b in f.source_ranges:
            if a <= no <= b:
                return pymupdf.open(f.path)[k + no - a], f
            k += b - a + 1
    raise AssertionError(f"page {no} is in no file")


def test_a_page_that_can_be_drawn_goes_out_as_its_picture(good, tmp_path):
    pdf = damaged(good, tmp_path, loose_end)
    r, _ = run(pdf, tmp_path / "out")
    page, _f = page_of(r, BAD)
    with pymupdf.open(good) as book:
        assert alike(page, book[BAD - 1])
    assert "picture" in said(r)


@pytest.mark.parametrize("how", [lost, nested])
def test_a_page_that_cannot_be_drawn_says_so_and_is_no_empty_page(good, tmp_path, how):
    pdf = damaged(good, tmp_path, how)
    r, _ = run(pdf, tmp_path / "out")
    page, _f = page_of(r, BAD)
    assert (round(page.rect.width), round(page.rect.height)) == (W, H)
    assert (picture(page) < 128).sum() > 50, "a white page"
    assert "could not be" in said(r)


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_its_picture_is_turned_as_the_page_would_be(good, tmp_path, turn):
    def change(plan):
        plan.fixes.append(PageFix(BAD, FixKind.ROTATE, turn, "test", True))
    want, _ = run(good, tmp_path / "a", change=change)
    r, _ = run(damaged(good, tmp_path, loose_end), tmp_path / "b", change=change)
    assert alike(page_of(r, BAD)[0], page_of(want, BAD)[0])


@pytest.mark.parametrize("how", [loose_end, lost, nested])
def test_a_page_cut_between_two_parts(good, tmp_path, how):
    def change(plan):
        s = next(s for s in plan.sections if s.start_page <= BAD <= s.end_page)
        s.subsections = [SubSection(s.start_page, 0.0, SubKind.THEORY, "Theory", by_hand=True),
                         SubSection(BAD, CUT, SubKind.EXERCISES, "Exercises", by_hand=True)]
    want, _ = run(good, tmp_path / "a", change=change, subsection_files=True)
    r, _ = run(damaged(good, tmp_path, how), tmp_path / "b", change=change, subsection_files=True)
    assert r.status is ExportStatus.DONE, r.message
    assert [(f.name, f.page_count, f.cut_pages) for f in r.files] == [(f.name, f.page_count, f.cut_pages)
                                                                     for f in want.files]
    assert [f.name for f in r.files if f.cut_pages], "nothing was cut"
    for a, b in zip(r.files, want.files):
        with pymupdf.open(a.path) as x, pymupdf.open(b.path) as y:
            for p, q in zip(x, y):
                assert abs(p.rect.height - q.rect.height) < 1 and abs(p.rect.width - q.rect.width) < 1
                assert how is not loose_end or alike(p, q), "another piece of the page"
    assert said(r).count(str(BAD)) == 1, "said once, though the page is in three files"


@pytest.mark.parametrize("fix", ["clean", "tilt"])
@pytest.mark.parametrize("how", [nested, lost, loose_end])
def test_a_damaged_page_to_be_cleaned_or_straightened(good, tmp_path, how, fix):
    def change(plan):
        if fix == "clean":
            plan.fixes.append(PageFix(BAD, FixKind.CLEAN, 0, "test", True))
        else:
            plan.page_edits.tilt[BAD] = 1.5
    r, files = run(damaged(good, tmp_path, how), tmp_path / "out", change=change, cleaner=lambda im: im)
    assert r.status is ExportStatus.DONE, r.message
    assert sum(d.page_count for d in files.values()) == 23
    if how is nested:
        assert said(r).count(f"Page {BAD} ") == 1, "said once: what became of it in the end"
        assert not any(f.cleaned_pages or f.straightened_pages for f in r.files), "nothing was cleaned or straightened"


def test_a_damaged_page_of_his_rescan(good, tmp_path):
    rescan = tmp_path / "rescan.pdf"
    with pymupdf.open(good) as d:
        lost(d, 2)
        d.save(rescan)

    def change(plan):
        plan.page_edits = PageEdits(replaced={BAD: Source(str(rescan), 2)})
    r, files = run(good, tmp_path / "out", change=change)
    assert r.status is ExportStatus.DONE, r.message
    assert "rescan.pdf" in said(r)
    assert (picture(page_of(r, BAD)[0]) < 128).sum() > 50


def test_two_damaged_pages_are_both_named(good, tmp_path):
    r, _ = run(damaged(good, tmp_path, lost, 10, BAD, 20), tmp_path / "out")
    assert r.status is ExportStatus.DONE
    assert "10, 12, 20" in said(r) or "10, 12 and 20" in said(r)


def test_every_page_damaged(good, tmp_path):
    pdf = damaged(good, tmp_path, lost, *range(1, 26))
    plan = analyze(good)
    plan.pdf_path, plan.fingerprint = str(pdf), analyze(pdf).fingerprint
    r, files = run(pdf, tmp_path / "out", plan=plan)
    assert r.status is ExportStatus.DONE and sum(d.page_count for d in files.values()) == 23


# ------------------------------------------------------- what must stay as it was

def test_a_good_book_never_comes_near_it(good, tmp_path, monkeypatch):
    def never(*a, **k):
        raise AssertionError("looked for damage in a good book")
    monkeypatch.setattr(pages, "can_copy", never)
    monkeypatch.setattr(pages, "stand_in", never)
    r, _ = run(good, tmp_path / "out", subsection_files=True)
    assert r.status is ExportStatus.DONE and not r.warnings


def test_another_fault_still_stops_the_export_and_says_so(good, tmp_path, monkeypatch):
    real = pages.build

    def fails(src, items):
        if any(it.page == BAD for it in items):
            raise RuntimeError("something else")
        return real(src, items)
    monkeypatch.setattr(pages, "build", fails)
    r, files = run(good, tmp_path / "out")
    assert r.status is ExportStatus.FAILED and "something else" in r.message
    assert len(files) == 1 and not list((tmp_path / "out").rglob("~*"))


def test_a_full_disk_is_not_taken_for_a_damaged_page(good, tmp_path, monkeypatch):
    def full(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(exporter, "_save_pdf", full)
    monkeypatch.setattr(pages, "can_copy", lambda *a: pytest.fail("looked for a damaged page"))
    r, files = run(good, tmp_path / "out")
    assert r.status is ExportStatus.FAILED and not files


def test_a_cleaner_that_goes_wrong_still_stops_it(good, tmp_path):
    def change(plan):
        plan.fixes.append(PageFix(BAD, FixKind.CLEAN, 0, "test", True))
    r, _ = run(damaged(good, tmp_path, loose_end), tmp_path / "out", change=change, cleaner=lambda im: "no picture")
    assert r.status is ExportStatus.FAILED and "cleaning step" in r.message


def test_a_fault_in_making_a_good_page_ready_still_stops_it(good, tmp_path, monkeypatch):
    """Only a page that cannot be drawn is copied without its cleaning; any other fault is told."""
    def change(plan):
        plan.page_edits.tilt[BAD] = 1.5
    real = pages.prepare

    def fails(doc, no, *a, **k):
        if no == BAD:
            raise RuntimeError("something else")
        return real(doc, no, *a, **k)
    monkeypatch.setattr(pages, "prepare", fails)
    r, _ = run(good, tmp_path / "out", change=change)
    assert r.status is ExportStatus.FAILED and "something else" in r.message


def test_a_page_that_cannot_be_cut_goes_out_as_the_picture_of_its_part(good, tmp_path, monkeypatch):
    """The page can be copied whole; only cutting it fails: so the check has to cut it too."""
    def change(plan):
        s = next(s for s in plan.sections if s.start_page <= BAD <= s.end_page)
        s.subsections = [SubSection(s.start_page, 0.0, SubKind.THEORY, "Theory", by_hand=True),
                         SubSection(BAD, CUT, SubKind.EXERCISES, "Exercises", by_hand=True)]
    want, _ = run(good, tmp_path / "a", change=change, subsection_files=True)

    def fails(*a, **k):
        raise RuntimeError("code=4: cannot be cut")
    monkeypatch.setattr(pages, "crop_page", fails)
    r, _ = run(good, tmp_path / "b", change=change, subsection_files=True)
    assert r.status is ExportStatus.DONE and f"Page {BAD} " in said(r) and "picture" in said(r)
    for a, b in zip(r.files, want.files, strict=True):
        with pymupdf.open(a.path) as x, pymupdf.open(b.path) as y:
            assert len(x) == len(y) and all(alike(p, q) for p, q in zip(x, y))


def test_stop_while_the_damaged_page_is_looked_for(good, tmp_path, monkeypatch):
    pdf = damaged(good, tmp_path, lost)
    stop = []
    real = pages.can_copy
    monkeypatch.setattr(pages, "can_copy", lambda *a: stop.append(1) or real(*a))
    r = export_book(analyze(pdf), pdf, tmp_path / "out", ExportOptions(), cancel=lambda: bool(stop))
    assert r.status is ExportStatus.CANCELLED and len(stop) == 1, "it went on looking"
    assert not list((tmp_path / "out").rglob("~*"))


# ------------------------------------------------------- reading: not an empty page

@needs_ocr
@pytest.mark.parametrize("no", [BAD, OPENER])
def test_a_page_whose_text_cannot_be_had_is_named(good, tmp_path, no):
    pdf = damaged(good, tmp_path, nested, no)
    plan = analyze(pdf)
    assert plan.unread == [no]
    near = [s for s in plan.sections if abs(s.start_page - no) <= UNREAD_NEAR]
    assert near and all(s.certainty is Certainty.CHECK and f"Page {no} could not be read" in s.why for s in near)


@needs_ocr
@pytest.mark.parametrize("drawn", ["white", "black"])
def test_a_scan_whose_picture_is_damaged_is_named(good, tmp_path, drawn):
    scan = as_pictures(good, tmp_path / "scan.pdf")
    want = analyze(scan)
    assert want.unread == []
    with pymupdf.open(scan) as d:
        x = d[OPENER - 1].get_images()[0][0]
        d.update_stream(x, os.urandom(3000), compress=False)
        d.xref_set_key(x, "Filter", "/JPXDecode" if drawn == "white" else "/DCTDecode")     # and it is neither
        d.save(tmp_path / "look.pdf")
    with pymupdf.open(tmp_path / "look.pdf") as d:
        assert P._ink_share(P._gray(d[OPENER - 1].get_pixmap(dpi=100, colorspace=pymupdf.csGRAY))) \
            == (0.0 if drawn == "white" else 1.0)
        d.save(tmp_path / "bad.pdf")
    plan = analyze(tmp_path / "bad.pdf")
    assert plan.unread == [OPENER]


def test_with_bookmarks_it_is_named_and_the_bookmarks_still_count(tmp_path):
    marked = tmp_path / "marked.pdf"
    textbook(marked, bookmarks="chapters")
    want = analyze(marked)
    with pymupdf.open(marked) as d:
        nested(d, BAD)
        d.save(tmp_path / "bad.pdf")
    plan = analyze(tmp_path / "bad.pdf")
    assert plan.unread == [BAD]
    assert [(s.start_page, s.certainty) for s in plan.sections] == [(s.start_page, s.certainty) for s in want.sections]


def test_a_page_that_raises_as_it_is_opened_does_not_stop_the_reading(good, monkeypatch):
    real = P.text_rows

    def rows(pg):
        if pg.number + 1 == BAD:
            raise RuntimeError("damaged")
        return real(pg)
    monkeypatch.setattr(P, "text_rows", rows)
    with pymupdf.open(good) as doc:
        r = P.PageReader(doc, None, lambda: False)
        r.read_text_layer()
        p = r.pages[BAD - 1]
        assert BAD in r.unread and p.picture and not p.blank and p.rows == []
        assert all(q.src == "text" for q in r.pages if q.no != BAD)


def test_one_damaged_page_does_not_send_a_slow_scan_down_the_slow_way(good, monkeypatch):
    def slow(pg, whole):
        if pg.number + 1 == 10:
            raise RuntimeError("damaged")
        import time
        time.sleep(0.1)
    monkeypatch.setattr(P, "render_strips", slow)
    with pymupdf.open(good) as doc:
        r = P.PageReader(doc, None, lambda: False)
        assert r._slow_to_render(list(range(1, 26)))


# ------------------------------------------------------- faults the fresh review of 27 Dec 2026 found

def sizes(out):
    return {f.name: (f.stat().st_size, f.read_bytes()[-200:]) for f in sorted(out.rglob("*.pdf"))}


@pytest.mark.parametrize("fault", [
    pymupdf.mupdf.FzErrorSystem("code=2: cannot read from file"), RuntimeError("code=2: malloc failed"),
    RuntimeError("code=7: cannot find object")], ids=["drive gone", "no memory", "drive gone, told otherwise"])
def test_a_book_that_can_no_longer_be_read_is_not_a_book_of_damaged_pages(good, tmp_path, monkeypatch, fault):
    """Replace, and the drive goes after the first file: the good old files stay."""
    first, _ = run(good, tmp_path / "out")
    assert first.status is ExportStatus.DONE
    was = sizes(tmp_path / "out")
    real, made = pages.build, []

    def gone(src, items):
        if made:
            raise fault
        made.append(1)
        return real(src, items)

    def lost_drive(self):
        raise RuntimeError("'Book.pdf' can no longer be read from the disk")
    monkeypatch.setattr(pages, "build", gone)
    if "code=7" in str(fault):
        monkeypatch.setattr(exporter._Run, "_read_whole", lost_drive)
    r, _ = run(good, tmp_path / "out", overwrite=True)
    assert r.status is ExportStatus.FAILED and not said(r)
    now = sizes(tmp_path / "out")
    assert set(now) == set(was) and sum(now[k] != was[k] for k in was) <= 1, "an old file was written over"


def test_the_whole_book_is_read_from_the_disk_before_a_page_is_blamed(good, tmp_path, monkeypatch):
    pdf = damaged(good, tmp_path, lost)
    plan = analyze(pdf)
    seen = []
    real = exporter._Run._read_whole
    monkeypatch.setattr(exporter._Run, "_read_whole", lambda self: seen.append(1) or real(self))
    r, _ = run(pdf, tmp_path / "out", plan=plan)
    assert r.status is ExportStatus.DONE and len(seen) == 2, "before and after"


def test_a_fault_that_passes_is_not_called_damage(good, tmp_path, monkeypatch):
    """The copy fails for a while (another program was at the file) and then does not."""
    real, n = pages.can_copy, []

    def for_a_while(src, items):
        n.append(len(items))
        return False if len(n) < 6 else real(src, items)
    build, once = pages.build, []

    def fails_once(src, items):
        if not once:
            once.append(1)
            raise RuntimeError("code=7: read error")
        return build(src, items)
    monkeypatch.setattr(pages, "build", fails_once)
    monkeypatch.setattr(pages, "can_copy", for_a_while)
    r, _ = run(good, tmp_path / "out")
    assert r.status is ExportStatus.FAILED and "read error" in r.message and not said(r)


def test_a_page_that_is_not_there_is_not_passed_over(good, tmp_path):
    """The book says 25 pages and has 24: the file must not come out a page short, its turn on another page."""
    pdf = tmp_path / "Book.pdf"
    with pymupdf.open(good) as d:
        x = int(d.xref_get_key(d.pdf_catalog(), "Pages")[1].split()[0])
        refs = [k.strip() + " R" for k in d.xref_get_key(x, "Kids")[1].strip("[]").split(" R") if k.strip()]
        d.xref_set_key(x, "Kids", "[" + " ".join(refs[:-1]) + "]")
        d.save(pdf)

    def change(plan):
        plan.fixes.append(PageFix(24, FixKind.ROTATE, 90, "test", True))
    r, files = run(pdf, tmp_path / "out", change=change)
    assert r.status is ExportStatus.DONE and "Page 25 " in said(r)
    last = [f for f in r.files if f.source_ranges[-1][1] == 25][0]
    with pymupdf.open(last.path) as d:
        assert len(d) == last.page_count
        assert [p.rotation for p in d][-3:] == [0, 90, 0]


def test_a_broken_form_list_costs_no_page_its_text(good, tmp_path):
    pdf = tmp_path / "Book.pdf"
    with pymupdf.open(good) as d:
        d.xref_set_key(d.pdf_catalog(), "AcroForm", "99999 0 R")
        d.save(pdf)
    r, files = run(pdf, tmp_path / "out")
    assert r.status is ExportStatus.DONE and not said(r)
    assert all(p.get_text().strip() for d in files.values() for p in d)


def test_a_page_that_cannot_be_opened_does_not_stop_a_searchable_export(good, tmp_path, monkeypatch):
    pdf = tmp_path / "Book.pdf"
    with pymupdf.open(good) as d:
        x = int(d.xref_get_key(d.pdf_catalog(), "Pages")[1].split()[0])
        d.xref_set_key(x, "Kids", d.xref_get_key(x, "Kids")[1].replace(f"{d[BAD - 1].xref} 0 R", f"{x} 0 R", 1))
        d.save(pdf)
    r, files = run(pdf, tmp_path / "out", plan=plan_for(good, pdf), searchable_text=True)
    assert r.status is ExportStatus.DONE, r.message
    assert said(r)


def plan_for(good, pdf):
    from splitplus.fingerprint import fingerprint
    plan = analyze(good)
    plan.pdf_path, plan.fingerprint = str(pdf), fingerprint(pdf)
    return plan


def one_scan(data, flt, more="", bits=8):
    """A page that is one picture, of these bytes."""
    d = pymupdf.open()
    page = d.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=cv2.imencode(".png", np.full((1754, 1240), 255, np.uint8))[1].tobytes())
    x = page.get_images()[0][0]
    d.update_object(x, f"<</Type/XObject/Subtype/Image/Width 1240/Height 1754/BitsPerComponent {bits}"
                       f"/ColorSpace/DeviceGray{more}>>")
    d.update_stream(x, data, compress=False)
    d.xref_set_key(x, "Filter", "/" + flt)
    return pymupdf.open("pdf", d.tobytes())


FAX = "/DecodeParms<</K -1/Columns 1240/Rows 1754>>"
WHITE = np.full((1754, 1240), 255, np.uint8)
NOISY = (255 - np.random.default_rng(1).integers(0, 20, (1754, 1240))).astype(np.uint8)


def jpg(img, ext=".jpg"):
    return cv2.imencode(ext, img)[1].tobytes()


@pytest.mark.parametrize("data, flt, more, bits", [
    (b"", "CCITTFaxDecode", FAX, 1), (b"\0" * 4000, "CCITTFaxDecode", FAX, 1), (b"\0" * 4000, "FlateDecode", "", 8),
    (b"\0" * 4000, "JPXDecode", "", 8), (b"\0" * 4000, "JBIG2Decode", "", 1), (b"", "DCTDecode", "", 8),
    (cv2.imencode(".jp2", NOISY)[1].tobytes()[:-2], "JPXDecode", "", 8)],
    ids=["fax empty", "fax zeros", "flate zeros", "jpeg2000 zeros", "jbig2 zeros", "jpeg empty", "jpeg2000 cut"])
def test_a_scan_with_nothing_left_of_its_picture_is_unreadable(data, flt, more, bits):
    with one_scan(data, flt, more, bits) as d:
        for _ in range(2):          # the library says it the first time only
            with pytest.raises(ValueError, match="damaged"):
                P.render_strips(d[0], False)


@pytest.mark.parametrize("data, flt", [
    (jpg(WHITE), "DCTDecode"), (jpg(WHITE)[:-2], "DCTDecode"), (jpg(NOISY)[:-2], "DCTDecode"),
    (jpg(NOISY)[:-200], "DCTDecode"), (jpg(WHITE, ".jp2"), "JPXDecode"), (jpg(NOISY, ".jp2"), "JPXDecode")],
    ids=["white", "white, no end mark", "grain, no end mark", "grain, cut", "jpeg2000", "jpeg2000 grain"])
def test_a_blank_scan_the_library_grumbles_about_is_a_blank_page(data, flt):
    with one_scan(data, flt) as d:
        assert P.render_strips(d[0], False)[0] is None


def test_a_damaged_page_is_found_by_halves(good, tmp_path, monkeypatch):
    """A page at a time takes minutes where all pages share one list of pictures."""
    n = []
    real = pages.can_copy
    monkeypatch.setattr(pages, "can_copy", lambda src, items: n.append(len(items)) or real(src, items))
    r, _ = run(damaged(good, tmp_path, lost), tmp_path / "out")
    chapter = next(f.page_count for f in r.files if any(a <= BAD <= b for a, b in f.source_ranges))
    assert r.status is ExportStatus.DONE and len(n) <= 2 * chapter.bit_length() + 1
    assert n[0] == chapter // 2, "a page at a time"


def test_the_result_says_his_rescans_apart_and_that_text_is_lost(good, tmp_path):
    rescan = tmp_path / "rescan.pdf"
    with pymupdf.open(good) as d:
        lost(d, 2)
        lost(d, 4)
        d.save(rescan)

    def change(plan):
        plan.page_edits = PageEdits(replaced={9: Source(str(rescan), 2), 10: Source(str(rescan), 4)})
    r, _ = run(damaged(good, tmp_path, loose_end), tmp_path / "out", change=change)
    mine = [w for w in r.warnings if "amaged" in w]
    assert len(mine) == 2, mine
    assert [w for w in mine if w.startswith("Page 12 is damaged") and "cannot be searched" in w]
    assert [w for w in mine if "replaced or added: rescan.pdf, page 2; rescan.pdf, page 4." in w]


# ------------------------------------------------------- a damaged page is no blank page (it was left out, unsaid)

def _null(d, x): d.update_object(x, "null")
def _number(d, x): d.update_object(x, "42")
def _empty(d, x): d.update_object(x, "<<>>")
def _no_words(d, x): d.xref_set_key(x, "Contents", "99999 0 R")
def _text_for_words(d, x): d.xref_set_key(x, "Contents", "(x)")


def _garbage(d, x):
    d.xref_set_key(x, "Contents", f"{_stream(d, np.random.default_rng(5).bytes(4000))} 0 R")


def _no_picture(d, x): d.xref_set_key(x, "Resources", "7")


def _unpacks_wrong(d, x):
    """Its content is packed, as in every real book, and the first bytes of it are spoilt."""
    n = int(d.xref_get_key(x, "Contents")[1].strip("[] ").split()[0])
    data = d.xref_stream(n) + b" % the same words again and again, as many as a page has" * 20
    d.update_stream(n, data, compress=True)
    raw = d.xref_stream_raw(n)
    assert 100 < len(raw) < len(data)
    d.update_stream(n, b"\xff\xff\xff" + raw[3:], compress=False)
    d.xref_set_key(n, "Filter", "/FlateDecode")


@needs_ocr
@pytest.mark.parametrize("scan", [False, True], ids=["text", "scan"])
@pytest.mark.parametrize("how", [_null, _number, _empty, _no_words, _text_for_words, _garbage, _no_picture,
                                 _unpacks_wrong])
def test_a_page_that_comes_out_white_is_named_and_not_left_out(good, tmp_path, how, scan):
    if how is _no_picture and not scan:
        pytest.skip("its text is still drawn, in another letter")
    from splitplus.quality.book import inspect_book
    book = as_pictures(good, tmp_path / "scan.pdf") if scan else good
    pdf = tmp_path / "Book.pdf"
    with pymupdf.open(book) as d:
        how(d, d[BAD - 1].xref)
        d.save(pdf)
    report = inspect_book(pdf, workers=1)
    assert not [f for f in report.fixes if f.page == BAD], "left out as a blank page"
    assert [n for n in report.needs_you if n.page == BAD]
    assert analyze(pdf).unread == [BAD]


STRAY = [b"q 1 0 0 1 0 0 cm foo Q", b"q (abc", b"q [ 1 2", b"/GS0 gs q Q", b"/CS0 cs 0 scn", b"q } Q", b"q --1.2.3 w Q"]


@pytest.mark.parametrize("half", [0, 1])
def test_a_blank_page_with_a_stray_word_on_it_is_still_blank(good, tmp_path, half):
    """The library grumbles about it; nothing is lost."""
    from splitplus.quality.book import inspect_book
    pdf = tmp_path / "Book.pdf"
    with pymupdf.open(good) as d:
        n = len(d)
        for few in STRAY[half::2]:
            page = d.new_page(width=W, height=H)
            d.xref_set_key(page.xref, "Contents", f"{_stream(d, few)} 0 R")
        page = d.new_page(width=W, height=H)    # with a white picture on it
        page.insert_image(page.rect, stream=jpg(WHITE))
        d.update_stream(page.get_contents()[0], page.read_contents() + b" q foo Q")
        d.save(pdf)
        m = len(d)
    report = inspect_book(pdf, workers=1)
    assert {f.page for f in report.fixes if f.kind is FixKind.DROP_BLANK} == set(range(n + 1, m + 1))
    assert not analyze(pdf).unread


def test_real_blank_pages_are_still_blank(good, tmp_path):
    """With nothing on it, with an empty drawing, with a white picture; also right after a damaged page."""
    from splitplus.quality.book import inspect_book
    pdf = tmp_path / "Book.pdf"
    with pymupdf.open(good) as d:
        n = len(d)
        d.new_page(width=W, height=H)
        page = d.new_page(width=W, height=H)
        d.xref_set_key(page.xref, "Contents", f"{_stream(d, b'q Q')} 0 R")
        page = d.new_page(width=W, height=H)
        page.insert_image(page.rect, stream=jpg(WHITE))
        for picture in (False, True):       # its watermark is missing, as on every page of a real book of his
            page = d.new_page(width=W, height=H)
            if picture:
                page.insert_image(page.rect, stream=jpg(WHITE))
            else:
                page.insert_text((50, 50), " ")
            d.update_stream(page.get_contents()[0], page.read_contents() + b" q /KSPE5 gs /KSPX5 Do Q")
        page = d.new_page(width=W, height=H)    # the same, its list of things on the entry above it
        d.xref_set_key(page.xref, "Contents", f"{_stream(d, b'q /KSPE5 gs Q')} 0 R")
        d.xref_set_key(page.xref, "Resources", "null")
        d.xref_set_key(int(d.xref_get_key(page.xref, "Parent")[1].split()[0]), "Resources", "<</ExtGState<<>>>>")
        _garbage(d, d[BAD - 1].xref)
        d.save(pdf)
        m = len(d)
    report = inspect_book(pdf, workers=1)
    assert {f.page for f in report.fixes if f.kind is FixKind.DROP_BLANK} == set(range(n + 1, m + 1))
    assert analyze(pdf).unread == [BAD]
