"""Copied pages look as they do in the book (review of 2.14.2, points 8 to 10; 22 Dec 2026):
their colour mixing (/Group) and the layers switched off go with them. Made-up PDFs."""
import pymupdf
import pytest

from splitplus.export import ExportOptions, export_book
from splitplus.export.options import Compression
from splitplus.fingerprint import fingerprint
from splitplus.library.joinparts import join_parts
from splitplus.models import BookPlan, Section
from splitplus.pagecopy import copy_pages


def _pdf(path, pages=6, group=True, hidden=None, base_off=False):
    """Each page: a see-through tint over a colour, mixed in CMYK (what /Group says). hidden: a
    word in a layer that is switched off."""
    doc = pymupdf.open()
    off = doc.add_ocg("Answers", on=False) if hidden else 0
    shown = doc.add_ocg("Text", on=True) if hidden else 0
    for i in range(1, pages + 1):
        pg = doc.new_page(width=300, height=400)
        pg.insert_text((40, 60), f"Page {i} of the book", fontsize=14, oc=shown)
        pg.draw_rect((40, 100, 260, 200), fill=(0.9, 0.2, 0.1), color=None)
        pg.draw_rect((80, 120, 220, 300), fill=(0.1, 0.3, 0.9), color=None, fill_opacity=0.5)
        if hidden:
            pg.insert_text((40, 360), hidden, fontsize=30, oc=off)
        if group:
            doc.xref_set_key(pg.xref, "Group", "<</Type/Group/S/Transparency/CS/DeviceCMYK/I true/K false>>")
    if base_off:
        root = doc.pdf_catalog()
        kind, x = doc.xref_get_key(root, "OCProperties")
        x = int(x.split()[0]) if kind == "xref" else root
        pre = "" if kind == "xref" else "OCProperties/"
        doc.xref_set_key(x, pre + "D/BaseState", "/OFF")
        doc.xref_set_key(x, pre + "D/ON", f"[{shown} 0 R]")
        doc.xref_set_key(x, pre + "D/OFF", "null")
    doc.save(path, garbage=3, deflate=True)
    doc.close()
    return path


def _look(page):
    return page.get_pixmap(dpi=60, alpha=False).samples


def _looks(path):
    with pymupdf.open(path) as d:
        return [_look(p) for p in d]


def _plan(src, n):
    return BookPlan(str(src), fingerprint(src), n, sections=[Section(1, 3, title="Alpha", number="1"),
                                                            Section(4, n, title="Beta", number="2")])


def test_the_made_up_book_shows_the_fault(tmp_path):
    """The library's own copy changes these pages: else the tests here would prove nothing."""
    src = _pdf(tmp_path / "b.pdf", hidden="HIDDEN")
    plain = pymupdf.open()
    with pymupdf.open(src) as d:
        plain.insert_pdf(d)
        assert _look(plain[0]) != _look(d[0])


@pytest.mark.parametrize("how", [Compression.OFF, Compression.IDENTICAL])
@pytest.mark.parametrize("kind", ["colours", "layer", "all off but one"])
def test_exported_pages_look_as_in_the_book(tmp_path, how, kind):
    src = _pdf(tmp_path / "Book.pdf", group=kind == "colours", hidden=None if kind == "colours" else "HIDDEN",
               base_off=kind == "all off but one")
    book = _looks(src)
    r = export_book(_plan(src, 6), src, tmp_path / "o", ExportOptions(compression=how))
    assert r.ok, r.message
    got = [x for f in sorted(r.files, key=lambda f: f.source_ranges) for x in _looks(f.path)]
    assert got == book


def _button(doc, pg, name):
    w = pymupdf.Widget()
    w.field_type, w.field_name, w.field_value = pymupdf.PDF_WIDGET_TYPE_TEXT, name, "Click here"
    w.rect, w.fill_color = pymupdf.Rect(40, 340, 200, 370), (1, 0.8, 0.8)
    pg.add_widget(w)


def test_every_file_keeps_its_buttons_and_boxes(tmp_path):
    """Found by the check below on a real book: they were in the first file only."""
    doc = pymupdf.open()
    for i in range(1, 7):
        pg = doc.new_page(width=300, height=400)
        pg.insert_text((40, 60), f"Page {i} of the book", fontsize=14)
        _button(doc, pg, f"Box {i}")
    root, x = doc.pdf_catalog(), doc.get_new_xref()       # its form as an object of its own, as books have it
    doc.update_object(x, doc.xref_get_key(root, "AcroForm")[1])
    doc.xref_set_key(root, "AcroForm", f"{x} 0 R")
    doc.save(tmp_path / "Book.pdf", garbage=3, deflate=True)
    src = tmp_path / "Book.pdf"
    r = export_book(_plan(src, 6), src, tmp_path / "o", ExportOptions())
    assert r.ok and not r.warnings, r.message or r.warnings
    names = []
    for f in sorted(r.files, key=lambda f: f.source_ranges):
        with pymupdf.open(f.path) as d:
            names += [w.field_name for p in d for w in p.widgets()]
    assert names == [f"Box {i}" for i in range(1, 7)]
    assert [x for f in sorted(r.files, key=lambda f: f.source_ranges) for x in _looks(f.path)] == _looks(src)


def test_joined_pages_look_as_in_the_parts(tmp_path):
    """Two PDFs, each with its own hidden layer (one says so the other way round)."""
    a = _pdf(tmp_path / "a_P1.pdf", 3, hidden="ONE")
    b = _pdf(tmp_path / "a_P2.pdf", 2, hidden="TWO", base_off=True)
    join_parts([a, b], tmp_path / "j.pdf")
    assert _looks(tmp_path / "j.pdf") == _looks(a) + _looks(b)


def _with_profile(path, icc: bytes):
    """A page in printing inks, in a book that says what they look like."""
    doc = pymupdf.open(_pdf(path.with_name("x.pdf"), pages=4))
    p = doc.get_new_xref()
    doc.update_object(p, "<</N 4/Alternate/DeviceCMYK>>")
    doc.update_stream(p, icc, new=True)
    i = doc.get_new_xref()
    doc.update_object(i, f"<</Type/OutputIntent/S/GTS_PDFX/OutputConditionIdentifier(Made up)/DestOutputProfile {p} 0 R>>")
    doc.xref_set_key(doc.pdf_catalog(), "OutputIntents", f"[{i} 0 R]")
    doc.save(path, garbage=3, deflate=True)
    return path


def _profile(path):
    from splitplus.pagecopy import _inks
    with pymupdf.open(path) as d:
        return _inks(d)


def test_the_books_colour_profile_goes_with_its_pages(tmp_path):
    src = _with_profile(tmp_path / "Book.pdf", b"inks one" * 40)
    r = export_book(BookPlan(str(src), fingerprint(src), 4, sections=[
        Section(1, 2, title="Alpha", number="1"), Section(3, 4, title="Beta", number="2")]),
        src, tmp_path / "o", ExportOptions())
    assert r.ok, r.message
    assert [_profile(f.path) is not None for f in r.files] == [True, True]
    other = _with_profile(tmp_path / "Other.pdf", b"inks two" * 40)
    for name, parts, kept in (("same", [src, _with_profile(tmp_path / "Again.pdf", b"inks one" * 40)], True),
                              ("mixed", [src, other], False)):
        join_parts(parts, tmp_path / f"{name}.pdf")
        assert (_profile(tmp_path / f"{name}.pdf") is not None) is kept, name


def test_a_page_with_neither_is_copied_byte_for_byte_as_before(tmp_path):
    src = _pdf(tmp_path / "b.pdf", group=False)
    out = []
    for how in (lambda o, d: copy_pages(o, d, 1, 4), lambda o, d: o.insert_pdf(d, from_page=1, to_page=4)):
        with pymupdf.open(src) as d:
            o = pymupdf.open()
            how(o, d)
            out.append(o.tobytes(garbage=3, deflate=True, no_new_id=True))
    assert out[0] == out[1]


# ---------------------------------------------------------------- 10: the check against the book itself

def test_a_page_that_looks_different_from_the_book_is_said(tmp_path, monkeypatch):
    """As if the fix were not there: 2.14.2 wrote such files and said nothing."""
    from splitplus.export import pages
    src = _pdf(tmp_path / "Book.pdf")
    ok = export_book(_plan(src, 6), src, tmp_path / "o", ExportOptions())
    assert ok.ok and not ok.warnings
    monkeypatch.setattr(pages, "copy_pages", lambda out, d, a, b: out.insert_pdf(d, from_page=a, to_page=b))
    for how in (Compression.OFF, Compression.IDENTICAL):
        r = export_book(_plan(src, 6), src, tmp_path / how.value, ExportOptions(compression=how))
        assert r.ok and "do not look quite as they do in the book (pages 1, 4)" in r.warnings[0]


def test_turned_moved_and_cut_pages_raise_no_false_alarm(tmp_path):
    from splitplus.models import FixKind, PageFix
    src = _pdf(tmp_path / "Book.pdf", hidden="HIDDEN")
    plan = _plan(src, 6)
    plan.sections[0].end_page, plan.sections[0].end_y, plan.sections[1].start_y = 4, 0.8, 0.8
    plan.fixes = [PageFix(2, FixKind.ROTATE, 90), PageFix(5, FixKind.ROTATE, 180)]
    plan.page_edits.add_order((6, 5))
    r = export_book(plan, src, tmp_path / "o", ExportOptions())
    assert r.ok and not r.warnings, r.warnings
