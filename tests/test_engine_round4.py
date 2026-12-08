"""The three causes of the round-4 blind test (Dec 2026), as general rules:

1. a text layer that is only a watermark (the same few words on every page of
   a scan) counts as no text layer: the pages are read by OCR;
2. an answers heading at the top of a page after a paper, in a sample-paper
   book, starts the paper's answers (CHECK), even with no bookmark or
   contents entry; an 'Answers' block inside a chapter never does;
3. a divider page straight before an opener (a full-page picture, or a few
   words in large type) opens the section; a start is never SURE one page
   after such a page.

Every book is made in tmp_path with PyMuPDF; nothing of his is read.
"""
from __future__ import annotations

import pymupdf
import pytest

from splitplus.engine import analyze
from splitplus.models import Certainty, SectionKind
from tests.test_engine import (CHAPTERS, H, W, _need_ocr, _page, _rasterize, assert_tiles, body, chrome, opener,
                               textbook)


def _starts(plan, kind=None):
    return [s.start_page for s in plan.sections if s.kind != SectionKind.FRONT_MATTER
            and (kind is None or s.kind == kind)]


# ---------------------------------------------------------------------------
# 1. a watermark-only text layer

def test_a_watermark_only_text_layer_is_read_as_a_scan(tmp_path):
    """A picture-only scan whose only text layer is the same stamp on every
    page: it is OCR'd and its chapters are found, not kept whole."""
    _need_ocr()
    src = tmp_path / "text.pdf"
    starts = textbook(src)
    scan = tmp_path / "scan.pdf"
    _rasterize(src, scan)
    doc = pymupdf.open(str(scan))
    for page in doc:
        for k in range(4):     # a light stamp across the middle of the page
            page.insert_text((150, 420 + 18 * k), "@STUDYCHANNELxNOTES", fontsize=9, color=(0.85, 0.85, 0.85))
    marked = tmp_path / "marked.pdf"
    doc.save(str(marked))
    doc.close()
    plan = analyze(marked)
    assert_tiles(plan)
    assert any("watermark" in n for n in plan.notes)
    assert _starts(plan, SectionKind.CHAPTER) == list(starts.values())


def test_a_running_header_on_every_page_does_not_make_a_text_book_a_scan(tmp_path):
    pdf = tmp_path / "book.pdf"
    starts = textbook(pdf)
    doc = pymupdf.open(str(pdf))
    for page in doc:
        page.insert_text((300, 34), "Double Entry Book Keeping", fontsize=9)
    same = tmp_path / "same.pdf"
    doc.save(str(same))
    doc.close()
    plan = analyze(same)
    assert_tiles(plan)
    assert not any("watermark" in n for n in plan.notes)
    assert any("text layer" in n for n in plan.notes)
    assert _starts(plan, SectionKind.CHAPTER) == list(starts.values())


# ---------------------------------------------------------------------------
# 2. unbookmarked ANSWERS sections at the top of a page

def _answers_book(path, bookmarks: bool) -> dict:
    """A chapter of objective questions (with an 'ANSWERS' block at the top of
    one of its pages), then four papers. The answers of papers 1-3 begin at
    the top of a page under 'ANSWERS' (a little larger than the body, below
    the running header); paper 4's answers begin part-way down a page. With
    bookmarks, only the chapter and the papers are bookmarked."""
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Accountancy Model Test Papers", fontsize=28)
    where: dict = {}
    printed = 1

    def header(page):
        nonlocal printed
        page.insert_text((60, 70), f"Accountancy Model Test Papers   M.{printed}", fontsize=9)
        printed += 1

    page = _page(doc)
    where["chapter"] = page.number + 1
    opener(page, 1, "Objective Type Questions")
    for k in range(5):
        page = _page(doc)
        header(page)
        if k == 2:
            where["inner"] = page.number + 1
            page.insert_text((60, 108), "ANSWERS", fontsize=12)
            body(page, 140)
        else:
            body(page, 100)
    for i in range(1, 5):
        page = _page(doc)
        where[("paper", i)] = page.number + 1
        page.insert_text((60, 80), f"Model Test Paper {i}", fontsize=22)
        page.insert_text((60, 110), "Time Allowed: 3 hours        Maximum Marks: 80", fontsize=10)
        body(page, 150)
        for _ in range(3):
            page = _page(doc)
            header(page)
            body(page, 100)
        page = _page(doc)
        header(page)
        if i < 4:
            where[("answers", i)] = page.number + 1
            page.insert_text((60, 108), "ANSWERS", fontsize=12)
            body(page, 140)
        else:
            body(page, 100, 12)
            where["midpage"] = page.number + 1
            page.insert_text((60, 340), "ANSWERS", fontsize=12)
            body(page, 370, 10)
        for _ in range(2):
            page = _page(doc)
            header(page)
            body(page, 100)
    if bookmarks:
        doc.set_toc([[1, "Objective Type Questions", where["chapter"]]]
                     + [[1, f"Model Test Paper {i}", where[("paper", i)]] for i in range(1, 5)])
    doc.save(str(path))
    doc.close()
    return where


@pytest.mark.parametrize("bookmarks", [False, True])
def test_unbookmarked_answers_at_the_top_of_a_page_after_a_paper_are_starts(tmp_path, bookmarks):
    pdf = tmp_path / "answers.pdf"
    where = _answers_book(pdf, bookmarks)
    plan = analyze(pdf)
    assert_tiles(plan)
    assert _starts(plan, SectionKind.SAMPLE_PAPER) == [where[("paper", i)] for i in range(1, 5)]
    schemes = [s for s in plan.sections if s.kind == SectionKind.MARKING_SCHEME]
    assert [s.start_page for s in schemes] == [where[("answers", i)] for i in range(1, 4)]
    assert all(s.certainty == Certainty.CHECK for s in schemes)     # one signal only: never SURE
    starts = _starts(plan)
    assert where["chapter"] in starts
    # the chapter's own answers block and a block begun mid-page are not starts, nor offered
    for page in (where["inner"], where["midpage"]):
        assert page not in starts
        assert all(g.page != page for g in plan.suggestions)


# ---------------------------------------------------------------------------
# 3. a divider with no heading of its own straight before an opener

def _art(page) -> None:
    """A full-page picture: dark bands all over, no words."""
    for k in range(0, int(H), 24):
        page.draw_rect(pymupdf.Rect(30, k, W - 30, k + 12), color=(0.15, 0.15, 0.15), fill=(0.15, 0.15, 0.15))


def _divider_book(path, divider: str) -> tuple[dict, int]:
    """Listed chapters (contents page numbers map to the openers, headings on
    them: two signals, SURE) with no running headers. Before chapter 3's
    opener, a divider page: a full-page picture ('art') or a few words in
    large type part-way down ('title'). Returns ({title: opener}, divider)."""
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Double Entry Book Keeping", fontsize=28)
    toc = _page(doc)
    toc.insert_text((60, 90), "CONTENTS", fontsize=20)
    starts, plan, printed = {}, [], 1
    for i, (title, n) in enumerate(CHAPTERS, 1):
        if i == 3:
            printed += 1          # the divider takes a page of the numbering
        plan.append((i, title, n, printed))
        printed += n
    for k, (i, title, n, first) in enumerate(plan):
        toc.insert_text((60, 140 + 24 * k), f"{i}. {title}", fontsize=11)
        toc.insert_text((480, 140 + 24 * k), str(first), fontsize=11)
    div = 0
    for i, title, n, first in plan:
        if i == 3:
            page = _page(doc)
            div = page.number + 1
            if divider == "art":
                _art(page)
            else:
                page.insert_text((120, 380), "BUSINESS FINANCE", fontsize=34)
                page.insert_text((150, 430), "AND MARKETING", fontsize=26)
        for k in range(n):
            page = _page(doc)
            if k == 0:
                starts[title] = page.number + 1
                opener(page, i, title)
            else:
                body(page, 80)
            chrome(page, "", first + k)
    doc.save(str(path))
    doc.close()
    return starts, div


@pytest.mark.parametrize("divider", ["art", "title"])
def test_a_divider_without_a_heading_before_an_opener_opens_it_and_is_never_sure_late(tmp_path, divider):
    if divider == "art":
        _need_ocr()      # the picture page is read (and measured) by OCR
    pdf = tmp_path / "divider.pdf"
    starts, div = _divider_book(pdf, divider)
    plan = analyze(pdf)
    assert_tiles(plan)
    opener3 = starts[CHAPTERS[2][0]]
    assert opener3 == div + 1
    got = {s.start_page: s for s in plan.sections if s.kind == SectionKind.CHAPTER}
    # the divider opens chapter 3, to check; the opener is not a start of its own
    assert div in got and opener3 not in got
    assert got[div].certainty == Certainty.CHECK
    # the other chapters keep their SURE starts (the rule is not 'everything CHECK')
    others = [p for t, p in starts.items() if p != opener3]
    assert all(p in got and got[p].certainty == Certainty.SURE for p in others)


# ---------------------------------------------------------------------------
# what the OCR of such a scan exposed: a contents list read with a misread
# page number, in a PDF that leaves one chapter out

def test_contents_mapping_keeps_a_lone_numbering_run_and_drops_an_out_of_order_entry():
    from splitplus.engine.evidence import Book, _one_run_holds, _out_of_order
    from splitplus.engine.pages import Page
    book = Book([Page(no=i) for i in range(1, 181)], 10.0, 10.0)
    # printed = pdf - 1 up to pdf 149; a chapter is missing, so pdf 150.. print 162..
    book.folios = [("", p - 1, p) for p in range(3, 150)] + [("", p + 12, p) for p in range(150, 181)]
    assert _one_run_holds(book, "", 162, -12)        # printed 162 exists once: pdf 150
    assert not _one_run_holds(book, "", 140, -12)    # inside the other run
    entries = [{"title": f"{c}. T", "num": str(p - 1), "series": "", "pdf": p, "cnum": c}
               for c, p in ((5, 70), (6, 87), (7, 103), (8, 119), (9, 134), (11, 150))]
    bad = {"title": "12. T", "num": "17", "series": "", "pdf": 18, "cnum": 12}
    book.entries = entries + [bad]
    dropped = _out_of_order(book)
    assert dropped == {id(bad)} and bad["pdf"] is None
    assert all(e["pdf"] for e in entries)
    # chapter numbers that restart (per Part) are left alone
    again = dict(bad, pdf=18, cnum=5)
    book.entries = entries + [again]
    assert _out_of_order(book) == set()
