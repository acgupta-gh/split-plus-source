"""A book whose text layer runs each page's printed number into the running
header's words, with no space (17 Dec 2026): '4.2Double Entry Accounts' on left
pages, 'Chapter 4. Admission of a Partner4.3' on right pages. No "c.k" number
was read anywhere, so the contents list was placed by the chapters' lengths and
their titles alone; the running header on page 3 of every chapter prints the
chapter's name, and was taken for its title. A chapter whose opening page
shows its name only as a picture then pulled itself and every chapter before
it one or two pages late, all SURE (a real 638-page book: four chapters late).
Made-up accounts book ("MNO"), generated in tmp_path.

Now the glued numbers are read (only beside a header printed on many pages),
a header that ends in one is a running line and never a title, and a SURE
start the book's own page numbers place elsewhere is CHECK."""
from __future__ import annotations

import random

import pymupdf
import pytest

import splitplus.engine as engine
from splitplus.engine import evidence
from splitplus.engine.evidence import Book, glued_dotted
from splitplus.engine.pages import Page, Row
from splitplus.engine.polish import better_print, doubt_against_print
from splitplus.models import Certainty, Section, SectionKind

W, H = 595, 842
HEADER = "Double Entry Accounts-Class XII"
CHAPTERS = [("Accounting for Partnership Firms", 14), ("Goodwill: Nature and Valuation", 9),
            ("Change in Profit-Sharing Ratio", 11), ("Admission of a Partner", 16),
            ("Retirement of a Partner", 13), ("Death of a Partner", 9), ("Dissolution of a Partnership Firm", 12)]
PICTURE_TITLE = 7          # this chapter's opening page prints its name as a picture only
FIRST = 3
WORDS = ("partner capital account profit share ratio goodwill firm asset liability reserve sacrifice gain "
         "balance sheet revaluation premium cash bank debit credit entry journal ledger").split()


def starts() -> list[int]:
    out, p = [], FIRST
    for _, n in CHAPTERS:
        out.append(p)
        p += n
    return out


def _body(page, seed: str, y: int = 160) -> None:
    rnd = random.Random(seed)
    while y < 770:
        page.insert_text((60, y), " ".join(rnd.choice(WORDS) for _ in range(12)).capitalize(),
                         fontsize=10, fontname="helv")
        y += 15


def make(path) -> None:
    doc = pymupdf.open()
    doc.new_page(width=W, height=H).insert_text((130, 300), "ACCOUNTANCY FOR CLASS XII", fontsize=26,
                                                 fontname="hebo")
    page = doc.new_page(width=W, height=H)
    page.insert_text((230, 80), "CONTENTS", fontsize=20, fontname="hebo")
    for i, (t, n) in enumerate(CHAPTERS):
        c = i + 1
        page.insert_text((70, 130 + 30 * i), f"{c}. {t}", fontsize=13, fontname="helv")
        page.insert_text((430, 130 + 30 * i), f"{c}.1 - {c}.{n}", fontsize=13, fontname="helv")
    for c, (title, n) in enumerate(CHAPTERS, 1):
        for k in range(1, n + 1):
            page = doc.new_page(width=W, height=H)
            if k == 1:
                page.insert_text((60, 70), "CHAPTER", fontsize=14, fontname="hebo")
                page.insert_text((60, 100), str(c), fontsize=30, fontname="hebo")
                if c == PICTURE_TITLE:          # a decorated title: print, but no hidden text
                    shot = pymupdf.open()
                    sp = shot.new_page(width=W, height=60)
                    sp.insert_text((10, 40), title, fontsize=24, fontname="hebo")
                    page.insert_image(pymupdf.Rect(50, 110, 50 + W, 170), pixmap=sp.get_pixmap(dpi=150))
                else:
                    page.insert_text((60, 150), title, fontsize=24, fontname="hebo")
                page.insert_text((60, 200), "Learning Objectives", fontsize=14, fontname="hebo")
                _body(page, f"{c}-{k}", 230)
                continue
            # the number runs into the header's words: one piece of text, no gap
            head = f"{c}.{k} {HEADER}" if k % 2 == 0 else f"Chapter {c}. {title} {c}.{k}"
            page.insert_text((60, 40), head, fontsize=10, fontname="helv")
            _body(page, f"{c}-{k}")
    doc.save(path)


@pytest.fixture(scope="module")
def plan(tmp_path_factory):
    p = tmp_path_factory.mktemp("mno") / "MNO.pdf"
    make(p)
    return engine.analyze(p)


def test_every_chapter_starts_on_its_own_opening_page(plan):
    got = [s for s in plan.sections if s.kind != SectionKind.FRONT_MATTER]
    assert [s.start_page for s in got] == starts()
    for c, s in enumerate(got, 1):
        assert s.number == str(c)
        assert s.certainty == Certainty.SURE, (s.start_page, s.why)


def test_glued_numbers_are_read_both_ends():
    assert glued_dotted("4.2doubleentryaccounts-classxii") == (4, 2, "doubleen")
    assert glued_dotted("chapter4.admissionofapartner4.3") == (4, 3, "apartner")
    assert glued_dotted("chapter7.dissolutionofapartnershipfirm7.3'") == (7, 3, "shipfirm")
    assert glued_dotted("4.2") is None                      # a plain number is read the usual way
    assert glued_dotted("chapter4") is None
    assert glued_dotted("6.atulbringshisshare") is None    # a question number, not a page number


def _row(text: str, y: float, size: float = 10.0) -> Row:
    from splitplus.engine.text import dense
    return Row(text, text, dense(text), size, y, 0.1, 0.9, pieces=(dense(text),))


def _book(pages: dict[int, list[Row]], n: int) -> Book:
    ps = [Page(no=i, src="text", rows=pages.get(i, [_row("body text of the page here", 0.3)]), full=True)
          for i in range(1, n + 1)]
    return Book(ps, 10.0, 10.0)


def test_a_topic_heading_at_the_top_of_one_page_is_not_a_page_number():
    """'4.2 Types of Partners' glued at the top of a page or two: no header repeats it."""
    pages = {5: [_row("4.2typesofpartners", 0.05)], 9: [_row("4.3sharingofprofits", 0.05)]}
    b = _book(pages, 20)
    evidence.folio_pass(b)
    assert b.dotted_pages == {} and b.dotted == {}


def test_a_repeated_glued_header_gives_the_chapter_its_first_page():
    pages = {no: [_row(f"4.{no - 9}doubleentryaccounts", 0.05)] for no in range(11, 20)}
    b = _book(pages, 22)
    evidence.folio_pass(b)
    assert b.dotted.get(4) == 10
    assert b.dotted_pages[11] == (4, 2)


def test_a_sure_start_the_page_numbers_place_elsewhere_is_check():
    """The start is one page late: page 11 is printed 4.2, so 4.1 is page 10."""
    pages = {no: [_row(f"4.{no - 9}doubleentryaccounts", 0.05)] for no in range(11, 20)}
    pages.update({no: [_row(f"3.{no - 1}doubleentryaccounts", 0.05)] for no in range(3, 10)})
    b = _book(pages, 22)
    evidence.folio_pass(b)
    late = [Section(1, 1, SectionKind.FRONT_MATTER, certainty=Certainty.SURE),
            Section(2, 10, SectionKind.CHAPTER, "Three", number="3", certainty=Certainty.SURE),
            Section(11, 22, SectionKind.CHAPTER, "Four", number="4", certainty=Certainty.SURE)]
    doubt_against_print(b, late)
    assert late[1].certainty == Certainty.SURE
    assert late[2].certainty == Certainty.CHECK and "10" in late[2].why
    early = [Section(1, 1, SectionKind.FRONT_MATTER, certainty=Certainty.SURE),
             Section(2, 8, SectionKind.CHAPTER, "Three", number="3", certainty=Certainty.SURE),
             Section(9, 22, SectionKind.CHAPTER, "Four", number="4", certainty=Certainty.SURE)]
    doubt_against_print(b, early)
    assert early[2].certainty == Certainty.CHECK and "3.8" in early[2].why
    right = [Section(1, 1, SectionKind.FRONT_MATTER, certainty=Certainty.SURE),
             Section(2, 9, SectionKind.CHAPTER, "Three", number="3", certainty=Certainty.SURE),
             Section(10, 22, SectionKind.CHAPTER, "Four", number="4", certainty=Certainty.SURE)]
    doubt_against_print(b, right)
    assert all(s.certainty == Certainty.SURE for s in right)


def test_the_opener_misread_word_does_not_replace_the_listed_one():
    vocab = {"firm": 2000, "finn": 6, "dissolution": 40, "partnership": 900}
    from collections import Counter
    assert not better_print("Dissolution of a Partnership Firm", "Dissolution of a Partnership Finn",
                            Counter(vocab))
    assert better_print("Dissolution of a Partnership Finn", "Dissolution of a Partnership Firm", Counter(vocab))
    assert better_print("Retirement ofa Partner", "Retirement of a Partner", Counter({"partner": 50}))


def test_a_header_with_its_number_glued_on_is_a_running_line_not_a_title():
    head = _row("Chapter 4. Admission of a Partner 4.3", 0.05)
    assert evidence._running_line(head, 1.0)
    assert evidence._running_line(_row("4.2 Double Entry Accounts-Class XII", 0.05), 1.0)
    assert not evidence._running_line(_row("Admission of a Partner", 0.05), 1.0)
    assert not evidence._running_line(_row("Admission of a Partner 4.3", 0.05), 2.0)     # big print: a title
    b = _book({5: [head]}, 8)
    assert not evidence._title_on_page(b, b.page(5), "admissionofapartner")
