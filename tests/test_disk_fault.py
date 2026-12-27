"""The disk fails while a book is being copied: never white pages where there was print (27 Dec 2026).

When a read fails the PDF library raises nothing: it takes the rest of the page's picture for empty, and
goes on so when the disk is back. A Replace then put white pages over good files and said "done" (all
versions up to 2.18.0). The fault is a real one here: a part of the file is locked, so Windows refuses
to read it. Made-up books only; nothing outside tmp_path."""
from __future__ import annotations

import contextlib
import hashlib
import os

import pymupdf
import pytest

from splitplus.engine import analyze
from splitplus.export import ExportOptions, ExportStatus, export_book, exporter, pages, textlayer
from splitplus.fingerprint import fingerprint
from splitplus.library import chapters, joinparts
from splitplus import pagecopy
from splitplus.pagecopy import CannotRead, read_failed
from tests.test_damaged_page import nested
from tests.test_engine import textbook
from tests.test_round2_engine import as_pictures, needs_ocr

msvcrt = pytest.importorskip("msvcrt", reason="locks a part of a file, as Windows does")


class Locked:
    """From `a` to `b` (shares of the file) nobody can read it."""

    def __init__(self, path, a=0.4, b=0.45):
        size = os.path.getsize(path)
        self.path, self.at, self.n = path, int(size * a), int(size * (b - a))

    def __enter__(self):
        self.f = open(self.path, "r+b")
        self.f.seek(self.at)
        msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, self.n)

    def __exit__(self, *_):
        self.f.seek(self.at)
        msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, self.n)
        self.f.close()


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """(a scanned book, its plan): the plan is read from the same book with its text."""
    d = tmp_path_factory.mktemp("made")
    textbook(d / "text.pdf", contents=True)
    as_pictures(d / "text.pdf", d / "Book.pdf")
    plan = analyze(d / "text.pdf")
    plan.fingerprint, plan.pdf_path = fingerprint(d / "Book.pdf"), str(d / "Book.pdf")
    return d / "Book.pdf", plan


@pytest.fixture
def book(made, tmp_path):
    pdf = tmp_path / "Book.pdf"
    pdf.write_bytes(made[0].read_bytes())
    return pdf, made[1]


def export(book, out, **o):
    pdf, plan = book
    return export_book(plan, pdf, out, ExportOptions(index_file=False, **o))


def hashes(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*.pdf")}


def pages_seen(folder):
    """{file: how many of its pages have print}"""
    out = {}
    for p in folder.rglob("*.pdf"):
        with pymupdf.open(p) as d:
            out[p.name] = sum(min(x.get_pixmap(dpi=20, colorspace=pymupdf.csGRAY).samples) < 128 for x in d)
    return out


def nothing_lost(r, out, was, seen, why):
    assert r.status is ExportStatus.FAILED and why in r.message, r.message
    assert not [w for w in r.warnings if "damaged" in w], "the disk's fault, not a page's"
    now = hashes(out)
    assert set(now) == set(was) and pages_seen(out) == seen, "a good old file was written over"
    assert not list(out.rglob("~*"))


@pytest.mark.parametrize("o", [{}, {"subsection_files": True}, {"max_mb": 3}], ids=["chapters", "parts", "pieces"])
def test_a_read_that_fails_for_a_moment_never_puts_white_pages_over_good_files(book, tmp_path, monkeypatch, o):
    out = tmp_path / "out"
    assert export(book, out, **o).status is ExportStatus.DONE
    was, seen = hashes(out), pages_seen(out)
    real, n = pages.build, []

    def for_a_moment(src, items):
        n.append(1)
        if len(n) != 3:
            return real(src, items)
        with Locked(book[0], *((0.02, 0.98) if "max_mb" in o else (0.3, 0.7))):
            return real(src, items)
    monkeypatch.setattr(pages, "build", for_a_moment)
    r = export(book, out, overwrite=True, **o)
    nothing_lost(r, out, was, seen, "'Book.pdf' can no longer be read from the disk")
    assert len(n) == 3, "it went on"


def test_a_book_cut_short_by_another_program_stops_the_export(book, tmp_path, monkeypatch):
    out = tmp_path / "out"
    assert export(book, out).status is ExportStatus.DONE
    was, seen = hashes(out), pages_seen(out)
    real, n = pages.build, []

    def cut(src, items):
        n.append(1)
        if len(n) == 3:
            os.truncate(book[0], int(os.path.getsize(book[0]) * 0.45))
        return real(src, items)
    monkeypatch.setattr(pages, "build", cut)
    nothing_lost(export(book, out, overwrite=True), out, was, seen, "was changed by another program")


def test_a_book_whose_date_alone_changes_is_exported(book, tmp_path, monkeypatch):
    """OneDrive may touch it: nothing is wrong with the book."""
    real = pages.build

    def touched(src, items):
        os.utime(book[0])
        return real(src, items)
    monkeypatch.setattr(pages, "build", touched)
    r = export(book, tmp_path / "out")
    assert r.status is ExportStatus.DONE and len(r.files) > 2, r.message


def test_a_page_made_into_a_picture_while_the_disk_fails_is_not_used(book, tmp_path, monkeypatch):
    """A page he straightened is drawn, not copied: the copy has nothing to notice."""
    from copy import deepcopy
    plan = deepcopy(book[1])
    for no in range(1, plan.page_count + 1):
        plan.page_edits.tilt[no] = 1.0
    out = tmp_path / "out"
    assert export((book[0], plan), out).status is ExportStatus.DONE
    was, seen = hashes(out), pages_seen(out)
    real = pages.prepare

    def drawn(doc, no, fx, *a, **k):
        if no != 12:
            return real(doc, no, fx, *a, **k)
        with Locked(book[0], 0.3, 0.7):
            return real(doc, no, fx, *a, **k)
    monkeypatch.setattr(pages, "prepare", drawn)
    nothing_lost(export((book[0], plan), out, overwrite=True), out, was, seen, "can no longer be read")


@needs_ocr
def test_searchable_text_that_could_not_be_read_is_not_left_out_unsaid(book, tmp_path, monkeypatch):
    real, n = textlayer.ocr_words, []

    def locked(page, *a, **k):
        n.append(1)
        if len(n) > 1:
            return real(page, *a, **k)
        with Locked(book[0], 0.02, 0.98):
            return real(page, *a, **k)
    monkeypatch.setattr(exporter._OcrPool.__init__, "__defaults__", (1,))
    monkeypatch.setattr(textlayer, "ocr_words", locked)
    r = export(book, tmp_path / "out", searchable_text=True)
    assert r.status is ExportStatus.FAILED and "can no longer be read" in r.message


def test_joining_files_stops_when_one_of_them_cannot_be_read(made, tmp_path, monkeypatch):
    one, two = tmp_path / "a_P1.pdf", tmp_path / "a_P2.pdf"
    for p in (one, two):
        p.write_bytes(made[0].read_bytes())
    real = joinparts.copy_pages

    def locked(out, src, a, b):
        if src.name != str(two):
            return real(out, src, a, b)
        with Locked(two):
            return real(out, src, a, b)
    monkeypatch.setattr(joinparts, "copy_pages", locked)
    with pytest.raises(joinparts.JoinError, match="'a_P2.pdf' can no longer be read from the disk"):
        joinparts.join_parts([one, two], tmp_path / "joined.pdf")
    monkeypatch.setattr(chapters, "copy_pages", locked)
    ch = [chapters.BookChapter(p.stem, p.stem, "ledger", 1, "Ledger", (p,), 1) for p in (one, two)]
    r = chapters.merge_chapter(ch, tmp_path / "chapter.pdf")
    assert not r.ok and "'a_P2.pdf' can no longer be read from the disk. Nothing was written." in r.message
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a_P1.pdf", "a_P2.pdf"]


def test_the_mark_of_a_failed_read_stays_and_a_good_book_never_has_it(book):
    with pymupdf.open(book[0]) as d, pymupdf.open() as new, pymupdf.open(stream=book[0].read_bytes()) as held:
        for doc in (d, held):
            for p in doc:
                p.get_pixmap(dpi=20)
        assert not read_failed(d) and not read_failed(new) and not read_failed(held)
        pictures = [p.get_images()[0][0] for p in d]
        with Locked(book[0], 0.02, 0.98):
            for x in pictures:
                d.xref_stream_raw(x)
        assert read_failed(d)
        d[0].get_pixmap(dpi=20)
        assert read_failed(d), "the disk is back, the pages are not"
        pymupdf.TOOLS.reset_mupdf_warnings()
        assert read_failed(d, "exception stack overflow!"), "whatever else is said since"


def test_a_copy_that_raises_because_of_the_disk_says_so(book):
    """Nothing of the book was read yet: then the library does raise, in words of its own."""
    with pymupdf.open(book[0]) as d, pymupdf.open() as out, Locked(book[0], 0.001, 0.999):
        with pytest.raises(CannotRead, match="'Book.pdf' can no longer be read from the disk"):
            pagecopy.copy_pages(out, d, 3, 5)


def test_a_page_nested_too_deep_is_not_taken_for_a_failing_disk(book, tmp_path, monkeypatch):
    """The library leaves the same mark. Then a real fault after it is still seen."""
    pdf = tmp_path / "nested.pdf"
    with pymupdf.open(book[0]) as d:
        nested(d, 12)
        d.save(pdf)
    with pymupdf.open(pdf) as d:
        pictures = [p.get_images()[0][0] for p in d if p.number != 11]
    with pymupdf.open(pdf) as d:            # just opened: then it is this page's copy that leaves the mark
        real, marked = pagecopy._copy, []

        def seen(out, src, a, b):
            try:
                real(out, src, a, b)
            finally:
                marked.append(pymupdf._as_pdf_document(src).m_internal.file.error)
        monkeypatch.setattr(pagecopy, "_copy", seen)
        try:
            pymupdf.mupdf.fz_warn("system error: read error: that was another book")
            with pymupdf.open() as out, contextlib.suppress(RuntimeError):     # it may raise, or say nothing
                pagecopy.copy_pages(out, d, 11, 11)
        except CannotRead:
            pytest.fail("a damaged page, not the disk")
        assert marked == [1], "nothing was tested"
        assert not read_failed(d)
        pymupdf.TOOLS.reset_mupdf_warnings()
        assert not read_failed(d), "settled once and for all"
        with Locked(pdf, 0.02, 0.98):
            for x in pictures:
                with contextlib.suppress(Exception):
                    d.xref_stream_raw(x)
        assert read_failed(d)
