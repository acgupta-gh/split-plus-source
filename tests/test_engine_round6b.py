"""Round 6b (Dec 2026): the review's fixes to round 6, and tests that go
through the planner's own entry points (gather, choose_starts, bookmark_starts,
map_contents, analyze), so each fails if a rule's wiring is taken out, not only
the rule.

His principle for every rule here: when a rule is unsure, the start is kept
as a CHECK, or offered as a suggestion with the rule's reason; never dropped
in silence. Missed starts are silent; extra CHECKs are not.
"""
from __future__ import annotations

import pymupdf

from splitplus.engine import analyze
from splitplus.engine import evidence as ev
from splitplus.engine import plan as pl
from splitplus.engine.evidence import Clue, classify
from splitplus.models import Certainty
from splitplus.engine.text import RE_INNER, RE_REGION_YEAR, dense
from tests.test_engine import H, W, body, opener
from tests.test_engine_round6 import book_of, filler, page, row


def _gathered(pages, mode=None):
    b = book_of(pages)
    ev.gather(b, mode)
    return b


def _papers(n_pages: int = 40) -> list:
    """A sample-paper book: papers 1-3 open on pages 6, 16 and 26."""
    pages = [filler(i) for i in range(1, n_pages + 1)]
    for no, n in ((6, 1), (16, 2), (26, 3)):
        pages[no - 1] = page(no, [row(f"Sample Paper {n}", 0.08, 18)] + filler(no).rows)
    return pages


# 1 HIGH: a title block above a marking scheme is not a reason to merge it ---

def test_title_block_lines_above_an_answers_heading_do_not_hide_it():
    above = [row("2024-25", 0.03), row("Accountancy (055)", 0.05),
             row("Time Allowed: 3 Hours                              Maximum Marks: 80", 0.07)]
    b = book_of([filler(1), filler(2), page(3, above + [row("MARKING SCHEME", 0.10, 16)] + filler(3).rows)])
    assert pl._heads_verdict(b, 3, 0.10) is True
    # positive evidence that the answers began earlier: a numbered answer above
    b = book_of([filler(1), filler(2), page(3, [row("30. (c) 60,000", 0.05)] + [row("ANSWERS", 0.10, 16)])])
    assert pl._heads_verdict(b, 3, 0.10) is False
    # a line of body text above it: unsure, never a silent False
    b = book_of([filler(1), filler(2), page(3, [row("of the firm and the partners must settle the accounts", 0.05),
                                                row("ANSWERS", 0.10, 16)])])
    assert pl._heads_verdict(b, 3, 0.10) is None


def test_choose_starts_keeps_a_scheme_under_a_title_block_and_not_one_under_an_answer():
    pages = _papers()
    pages[10] = page(11, [row("2024-25", 0.03), row("Accountancy (055)", 0.05),
                          row("MARKING SCHEME", 0.10, 16)] + filler(11).rows)
    pages[20] = page(21, [row("30. (c) 60,000", 0.05), row("MARKING SCHEME", 0.10, 16)] + filler(21).rows)
    b = _gathered(pages, "sample_paper")
    got = {s.page: s for s in pl.choose_starts(b, "sample_paper")}
    assert 11 in got and not got[11].doubt       # the title block is no doubt
    assert 21 not in got


def test_answers_heads_skips_a_heading_under_a_numbered_answer():
    pages = _papers()
    pages[10] = page(11, [row("2024-25", 0.03), row("ANSWERS", 0.08, 16)] + filler(11).rows)
    pages[20] = page(21, [row("30. (c) 60,000", 0.03), row("ANSWERS", 0.08, 16)] + filler(21).rows)
    b = _gathered(pages, "sample_paper")
    starts = [pl.Start(no, 0.9, {"heading": 0.9}, "paper", f"Sample Paper {n}", n) for no, n in ((6, 1), (16, 2))]
    got = {q: heads for q, _, _, heads in pl.answers_heads(b, starts, "sample_paper")}
    assert got.get(11) is True
    assert 21 not in got


# 2: a page that carries on numbered items is offered, not dropped ------------

def test_an_answers_start_on_a_page_that_continues_numbered_items_is_offered():
    pages = _papers()
    pages[29] = page(30, [row("26. Match the following items with their meanings:", 0.06)] + filler(30).rows)
    b = _gathered(pages, "sample_paper")
    # named as the answers by a source other than a heading on the page
    for src, note in (("contents", "contents title printed here"), ("series", "x")):
        b.add(30, Clue(src, 0.6, "scheme", "Marking Scheme", None, note, -1.0))
    got = [s.page for s in pl.choose_starts(b, "sample_paper")]
    assert 30 not in got
    assert any(q == 30 for q, *_ in b.held)
    sug = pl.suggestions(b, pl.choose_starts(b, "sample_paper"), [], False, "sample_paper")
    assert any(s.page == 30 for s in sug)


# 3: a sunk title counts as the page's heading only under its own name -------

def test_a_sunk_title_confirms_a_start_only_when_it_is_the_listed_name():
    rows = [row(f"Utility - satisfaction from the consumption of a good {k}", 0.36 + 0.03 * k) for k in range(8)]
    pages = [filler(i) for i in range(1, 9)]
    pages[4] = page(5, [row("Consumer's Behaviour and Demand", 0.30, 17.5)] + rows)
    b = book_of(pages)
    ev._sunk_title(b, b.page(5))
    listed = pl.Start(5, 0.8, {"contents": 0.5}, "chapter", "Consumer's Behaviour and Demand", None,
                      [Clue("contents", 0.5, "", "Consumer's Behaviour and Demand", None, "contents: 'x'")])
    assert "page" in pl.page_signals(b, listed, 5)
    other = pl.Start(5, 0.8, {"contents": 0.5}, "chapter", "Theory of Production", None,
                     [Clue("contents", 0.5, "", "Theory of Production", None, "contents: 'x'")])
    assert "page" not in pl.page_signals(b, other, 5)
    # an in-chapter title ('Exercises') is never a sunk title
    pages[4] = page(5, [row("Exercises", 0.30, 17.5)] + rows)
    b = book_of(pages)
    ev._sunk_title(b, b.page(5))
    assert not b.clues.get(5)


def test_a_sunk_title_does_not_count_as_a_strong_heading_in_choose_starts():
    """Two big titles one page apart: a sunk title is not strong enough to keep
    both as starts (strong_heading leaves it out)."""
    rows = [row(f"Utility - satisfaction from the consumption of a good {k}", 0.36 + 0.03 * k) for k in range(8)]
    pages = [filler(i) for i in range(1, 30)]
    pages[9] = page(10, [row("CHAPTER 2", 0.08, 18), row("Theory of Demand", 0.12, 24)] + filler(10).rows)
    pages[10] = page(11, [row("Elasticity of Demand", 0.30, 17.5)] + rows)
    b = _gathered(pages)
    assert any(c.note.startswith("sunk") for c in b.clues.get(11, []))
    # (counted as strong, it would make page 11 the chapter's opener after page 10)
    assert [(s.page, s.opener) for s in pl.choose_starts(b, None)] == [(10, None)]


# 4: a second contents list inside one section --------------------------------

def _foliated(n: int, offset: int = 4) -> list:
    """Pages with their printed page number (page - offset) at the foot."""
    pages = [filler(i) for i in range(1, n + 1)]
    for no in range(offset + 1, n + 1):
        pages[no - 1] = page(no, pages[no - 1].rows + [row(str(no - offset), 0.96, 9)])
    return pages


def _inner_book(outer_title: str, inner_titles: list[str]):
    b = book_of(_foliated(120))
    ev.folio_pass(b)
    b.contents_pages = {4, 25}
    e = lambda t, n, cp: {"title": t, "series": "", "num": str(n), "page": cp, "y": 0.3, "dash": False, "end": None}
    b.entries = [e("Ledger", 22, 4), e(outer_title, 23, 4), e("Trial Balance", 96, 4)]
    b.entries += [e(t, 24 + 3 * k, 25) for k, t in enumerate(inner_titles)]
    return b


def test_a_list_inside_one_section_is_its_parts_unless_it_names_chapters_or_a_unit():
    def inside(b):
        ev.map_contents(b)
        return [x["inside"] for x in b.entries[3:]]
    maps = ["Concept map of Financial Statements", "Concept map of Partnership", "Concept map of Shares"]
    assert all(inside(_inner_book("Special Concept Maps", maps)))
    assert not any(inside(_inner_book("Unit 3: Company Accounts", maps)))
    chapters = ["Chapter 5 Issue of Shares", "Chapter 6 Issue of Debentures", "Chapter 7 Redemption"]
    assert not any(inside(_inner_book("Special Concept Maps", chapters)))


# map_contents drops a misread entry (wiring of _dips) ------------------------

def test_map_contents_drops_an_entry_whose_lone_number_breaks_the_order():
    b = book_of(_foliated(120, 6))
    ev.folio_pass(b)
    b.contents_pages = {5}
    e = lambda t, n, end: {"title": t, "series": "", "num": str(n), "page": 5, "y": 0.3, "dash": end is not None,
                           "end": end}
    b.entries = [e("Sample Paper 3", 54, 61), e("Sample Paper Four", 4, None), e("Sample Paper 5", 69, 75)]
    ev.map_contents(b)
    titles = {c.title for cl in b.clues.values() for c in cl if c.source == "contents"}
    assert "Sample Paper 3" in titles and "Sample Paper 5" in titles
    assert "Sample Paper Four" not in titles


# 5: an unnamed title between numbered chapters is offered, not dropped -------

def test_an_unnamed_title_between_numbered_chapters_is_offered():
    pages = [filler(i) for i in range(1, 41)]
    for no, n, t in ((5, 1, "Theory of Demand"), (15, 2, "Theory of Supply"), (25, 3, "Market Forms")):
        pages[no - 1] = page(no, [row(f"CHAPTER {n}", 0.08, 18), row(t, 0.12, 24)] + filler(no).rows)
    pages[9] = page(10, [row("Price Elasticity", 0.08, 24)] + filler(10).rows)
    b = _gathered(pages)
    got = [s.page for s in pl.choose_starts(b, None)]
    assert got == [5, 15, 25]
    assert any(q == 10 for q, *_ in b.held)
    assert any(s.page == 10 for s in pl.suggestions(b, pl.choose_starts(b, None), [], False))


# 6: a bookmark on an in-chapter section is not SURE --------------------------

def _bookmarked(heading: str, contents: str | None = None, printed: bool = False):
    pages = [filler(i) for i in range(1, 30)]
    b = book_of(pages)
    clues = [Clue("bookmarks", 0.9, "chapter", "Ch-4 NCERT", 4, "bookmark")]
    if contents:
        b.add(12, Clue("contents", 0.5, "", contents, None, f"contents: '{contents}'"))
        if printed:
            b.add(12, Clue("contents", 0.35, "", contents, None, "contents title printed here"))
    if heading:
        b.add(12, Clue("heading", 0.5, "", heading, None, "big title at the top", -1.0))
    s = pl.score_page(12, clues + list(b.clues.get(12, [])))
    s.kind, s.title, s.marks = "chapter", "Ch-4 NCERT", {12}
    return b, s


def test_a_bookmark_over_an_in_chapter_heading_is_check():
    b, s = _bookmarked("NCERT Textual Questions with Answers")
    assert pl.strict(s, b, {2, 20})[0] == Certainty.CHECK
    b, s = _bookmarked("", contents="Money and Credit")
    assert pl.strict(s, b, {2, 20})[0] == Certainty.CHECK          # bookmark + contents, no heading
    b, s = _bookmarked("Money and Credit")
    assert pl.strict(s, b, {2, 20})[0] == Certainty.SURE
    b, s = _bookmarked("MONEY AND CREDIT VERY SHORT ANSWER TYPE QUESTIONS", contents="Money and Credit",
                       printed=True)
    assert pl.strict(s, b, {2, 20})[0] == Certainty.SURE           # the chapter's name is printed there


# plan.py: a Part heading inside a paper is a part of that paper --------------

def test_a_part_heading_over_a_papers_questions_is_not_a_start():
    pages = _papers()
    pages[17] = page(18, [row("PART-B", 0.06, 17)] + [row(f"{k}. Pass journal entries for the following "
                                                          "transactions of the firm", 0.1 + 0.04 * k)
                                                      for k in range(1, 20)])
    b = _gathered(pages, "sample_paper")
    assert any(c.kind == "part" for c in b.clues.get(18, []))
    assert 18 not in [s.page for s in pl.choose_starts(b, "sample_paper")]


# evidence.py: 'HINTS & ANSWERS' over a paper heading is a scheme -------------

def test_hints_and_answers_over_a_paper_heading_is_its_answers():
    pages = [filler(i) for i in range(1, 12)]
    pages[7] = page(8, [row("HINTS & ANSWERS", 0.05, 16), row("MOCK TEST PAPER 2", 0.10, 16)] + filler(8).rows)
    b = book_of(pages)
    ev.heading_pass(b, "sample_paper")
    kinds = {c.kind for c in b.clues.get(8, []) if c.source == "heading"}
    assert "scheme" in kinds and "paper" not in kinds


# plan.py: a short page between a bookmarked divider and its opener -----------

def test_a_short_page_between_a_bookmarked_divider_and_its_opener_stays_with_the_divider():
    pages = [filler(i) for i in range(1, 30)]
    pages[9] = page(10, [row("PART A", 0.4, 30)])
    pages[10] = page(11, [row("This Unit Contains:", 0.2, 14), row("1. Theory of Demand", 0.3),
                          row("2. Theory of Supply", 0.35)])
    pages[11] = page(12, [row("CHAPTER 1", 0.08, 18), row("Theory of Demand", 0.12, 24)] + filler(12).rows)
    b = book_of(pages)
    leaves = [{"title": "Front", "page": 1, "level": 0}, {"title": "Part A", "page": 10, "level": 0},
              {"title": "Theory of Demand", "page": 12, "level": 1}, {"title": "Theory of Supply", "page": 20, "level": 1}]
    got = pl.bookmark_starts(b, leaves, None)
    first = next(s for s in got if s.page == 10)
    assert first.opener == 12 and 12 not in [s.page for s in got]


# papers inside a bookmarked block, through bookmark_starts -------------------

def test_bookmark_starts_offers_the_papers_inside_a_block():
    pages = [filler(i) for i in range(1, 21)]
    pages[9] = page(10, [row("Practice Papers", 0.4, 30)])
    b = book_of(pages)
    for no, n in ((12, 1), (14, 2), (16, 3), (18, 4)):
        b.add(no, Clue("heading", 0.85, "paper", f"Practice Paper {n}", n, "paper heading", 0.05))
        b.add(no, Clue("series", 0.45, "paper", "", None, "one of 4 papers that open alike", -1))
    leaves = [{"title": "Chapter 1 One", "page": 2, "level": 0}, {"title": "Practice Papers", "page": 10, "level": 0}]
    got = pl.bookmark_starts(b, leaves, None)
    assert [s.page for s in got] == [2, 10, 14, 16, 18]


# the intro merge, through choose_starts --------------------------------------

def test_choose_starts_opens_a_paper_on_the_page_that_introduces_it():
    pages = _papers(60)
    # (a full page of text, so it is no divider)
    pages[42] = page(43, [row("Design/Analysis of CBSE Sample Paper 2020", 0.08, 22)]
                     + [row(f"Weightage of unit {k} in the paper: marks and questions", 0.12 + 0.025 * k)
                        for k in range(30)])
    pages[43] = page(44, [row("CBSE Sample Paper 2020", 0.08, 22)] + filler(44).rows)
    b = _gathered(pages, "sample_paper")
    got = {s.page: s for s in pl.choose_starts(b, "sample_paper")}
    assert 43 in got and 44 not in got
    assert got[43].doubt


# 7: small reads --------------------------------------------------------------

def test_small_reads_of_titles():
    assert classify(dense("Chapter X-Ray Diffraction"), "Chapter X-Ray Diffraction", 1.3) == ("chapter", None)
    assert classify(dense("Ch-0 Introduction"), "Ch-0 Introduction", 1.3) is None
    assert classify(dense("Ch: 3 Marks Distribution"), "Ch: 3 Marks Distribution", 1.3) is None
    assert classify(dense("CH-2 PRINCIPLES OF MANAGEMENT"), "CH-2 PRINCIPLES OF MANAGEMENT", 1.3) == ("chapter", 2)
    assert RE_INNER.search(dense("More Solutions")) and RE_INNER.search(dense("Sure Solutions"))
    assert not RE_INNER.search(dense("Dissolution of a Partnership Firm"))
    assert not RE_INNER.search(dense("Resolution of Forces"))
    assert RE_REGION_YEAR.match(dense("Delhi - Set-1")) and not RE_REGION_YEAR.match(dense("Delhi Public School"))


def test_a_listed_title_keeps_its_leading_article():
    pages = [filler(i) for i in range(1, 30)]
    pages[3] = page(4, [row("CONTENTS", 0.05, 18), row("A Letter to God", 0.2), row("Z One Day in the Life", 0.25)])
    b = book_of(pages)
    b.contents_pages = {4}
    assert pl._listed_unnumbered(b, "A Letter to God")
    assert pl._listed_unnumbered(b, "One Day in the Life")


# the unit-end block, through the whole engine (analyze) ----------------------

def test_analyze_starts_a_unit_questions_block(tmp_path):
    doc = pymupdf.open()
    doc.new_page(width=W, height=H).insert_text((80, 300), "Introductory Economics", fontsize=28)
    for n, title in ((1, "Theory of Demand"), (2, "Theory of Supply")):
        p = doc.new_page(width=W, height=H)
        opener(p, n, title)
        for _ in range(5):
            body(doc.new_page(width=W, height=H), 80)
    p = doc.new_page(width=W, height=H)
    p.insert_text((60, 60), "Value Based and Higher Order Thinking (HOT) Questions", fontsize=12.5)
    p.insert_text((60, 85), "Unit 2: Theory of Supply", fontsize=12)
    body(p, 130)
    for _ in range(3):
        body(doc.new_page(width=W, height=H), 80)
    pdf = tmp_path / "unit.pdf"
    doc.save(pdf)
    unit_page = 2 + 2 * 6
    plan = analyze(pdf)
    sec = [s for s in plan.sections if s.start_page == unit_page]
    assert sec and sec[0].certainty == Certainty.CHECK
