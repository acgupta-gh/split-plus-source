"""Round 6 (Dec 2026): general rules found on the 37-book key, each as a small
synthetic case. Pages are built from rows (no PDF, no OCR) so every rule is
checked on its own:

1. 'CH-2 PRINCIPLES OF MANAGEMENT' and 'Chapter-I ...' are chapter headings
   with their numbers; 'Dissolution' is not an in-chapter 'Solution' heading;
2. a contents line that lost the page range its neighbours print, and whose
   lone number breaks the list's page order, is misread (dropped);
3. a numbered run of look-alike headings at the top of their pages is a
   second sign for each member, only where the run counts on cleanly;
4. an answers heading is the page's first print only when no numbered answer,
   answer option, line of figures or body text sits above it;
5. a questions / answers block headed by a named 'Unit N: ...' line covers the
   Unit: a start to check; other titles over a Unit line are not;
6. 'PART-B' below a paper's questions is a part of the paper;
7. a sunk title on a fresh page (nothing in the top fifth) is a heading;
8. a bookmark naming a block of papers once: each look-alike paper inside it
   is a start to check, the first one stays with the bookmark's page;
9. a page whose title names the next paper ('Design of CBSE Sample Paper
   2020') introduces it.
"""
from __future__ import annotations

from splitplus.engine import evidence as ev
from splitplus.engine import plan as pl
from splitplus.engine.evidence import Book, Clue, classify
from splitplus.engine.pages import Page, Row
from splitplus.engine.text import RE_INNER, dense, letters

BODY = 10.0


def row(text: str, y: float, size: float = BODY) -> Row:
    return Row(text, text, dense(text), size, y, 0.1, 0.9, tuple(dense(t) for t in text.split("  ")))


def page(no: int, rows: list[Row]) -> Page:
    return Page(no, "text", rows, full=True)


def book_of(pages: list[Page]) -> Book:
    b = Book(pages, BODY, BODY)
    b.front_span = 2
    return b


def filler(no: int, n: int = 12) -> Page:
    return page(no, [row(f"Body text line {k} of the page that goes on for a while", 0.2 + 0.05 * k)
                     for k in range(n)])


# 1 ---------------------------------------------------------------------------

def test_chapter_abbreviations_and_roman_numbers_are_chapter_headings():
    for text, num in [("CH-2 PRINCIPLES OF MANAGEMENT", 2), ("CH-I NATURE AND SIGNIFICANCE OF MANAGEMENT", 1),
                      ("Ch. 4 Money", 4), ("Chapter-I Accounting for Partnership Firms", 1)]:
        assert classify(dense(text), text, 1.3) == ("chapter", num), text
    assert classify(dense("Chemistry of Life"), "Chemistry of Life", 1.3) is None
    assert classify(dense("Ch. 2, p. 14"), "Ch. 2, p. 14", 1.3) is None


def test_a_chapter_abbreviation_in_the_header_band_is_not_a_running_header():
    r = row("CH-2  PRINCIPLES OF MANAGEMENT", 0.08, 11.5)
    assert not ev._running_line(r, 1.15)
    assert ev._running_line(row("SP-5  Sample Papers", 0.05, 10), 1.0)


def test_dissolution_is_not_an_in_chapter_solution_heading():
    assert not RE_INNER.search(letters("Dissolution of a Partnership Firm"))
    assert not RE_INNER.search(letters("Resolution of Disputes"))
    assert RE_INNER.search(letters("Solutions of Sample Paper 2"))


# 2 ---------------------------------------------------------------------------

def test_a_lone_number_that_breaks_the_page_order_is_dropped():
    b = book_of([filler(i) for i in range(1, 121)])
    rows = [("Sample Paper 3", 54, 61, 66), ("Sample Paper", 4, None, 16), ("Sample Paper 5", 69, 75, 81)]
    b.entries = [{"title": t, "series": "", "num": str(n), "page": 6, "end": e, "pdf": pdf} for t, n, e, pdf in rows]
    dropped = ev._dips(b)
    assert len(dropped) == 1 and b.entries[1]["pdf"] is None
    assert b.entries[0]["pdf"] == 66 and b.entries[2]["pdf"] == 81


def test_a_misread_neighbour_does_not_drop_a_good_entry_when_all_print_ranges():
    b = book_of([filler(i) for i in range(1, 60)])
    rows = [("Basics", 1, 6, 4), ("Ledger", 7, 12, 10), ("Books of Account", 2, 18, 5)]
    b.entries = [{"title": t, "series": "", "num": str(n), "page": 2, "end": e, "pdf": pdf} for t, n, e, pdf in rows]
    assert not ev._dips(b)
    assert b.entries[1]["pdf"] == 10


# 3 ---------------------------------------------------------------------------

def _run_book(numbers: list[int]) -> Book:
    pages = [filler(i) for i in range(1, 6 * len(numbers) + 3)]
    b = book_of(pages)
    for k, n in enumerate(numbers):
        no = 2 + 6 * k
        b.pages[no - 1] = page(no, [row(f"Sample Paper {n}", 0.08, 16)] + filler(no).rows)
        b.add(no, Clue("heading", 0.85, "paper", f"Sample Paper {n}", n, "paper heading", 0.08))
    return b


def test_a_clean_numbered_run_confirms_each_member():
    b = _run_book([1, 2, 3, 4, 5])
    assert pl.counted_runs(b) == {2, 8, 14, 20, 26}


def test_a_run_that_breaks_confirms_only_the_members_that_count_on():
    b = _run_book([1, 2, 3, 1, 5, 6])          # 'Set 1' printed twice, no 4
    got = pl.counted_runs(b)
    assert 2 not in got and 20 not in got     # the number 1 heads two pages
    assert 8 in got                           # 2 between 1 and 3
    assert 14 not in got and 26 not in got    # 3 before a repeated 1, 5 after it
    assert 32 in got                          # 6 after 5, last of the run


def test_two_members_are_not_a_run():
    assert not pl.counted_runs(_run_book([1, 2]))


# 4 ---------------------------------------------------------------------------

def _answers_page(above: list[Row]) -> Book:
    pages = [filler(i) for i in range(1, 6)]
    pages[2] = page(3, above + [row("Answers", 0.17, 18)] + filler(3).rows)
    return book_of(pages)


def test_an_answers_heading_under_a_numbered_answer_does_not_head_the_page():
    assert not pl._heads_page(_answers_page([row("30. (c) 60,000", 0.05, 11.7)]), 3, 0.17)
    assert not pl._heads_page(_answers_page([row("1.", 0.12), row("(c) a source voucher", 0.14)]), 3, 0.17)
    assert not pl._heads_page(_answers_page([row("20.000. 6", 0.08, 11)]), 3, 0.17)
    assert not pl._heads_page(_answers_page([row("of the firm and the partners must settle the accounts", 0.12)]),
                              3, 0.17)


def test_an_answers_heading_under_a_title_block_heads_the_page():
    above = [row("KENDRIYA VIDYALAYA SANGATHAN", 0.05, 16), row("Subject : Accountancy", 0.10),
             row("Class: XI", 0.12)]
    assert pl._heads_page(_answers_page(above), 3, 0.17)
    assert pl._heads_page(_answers_page([row("3.32 Saraswati Introductory Macroeconomics", 0.05, 7)]), 3, 0.17)


# 5 ---------------------------------------------------------------------------

def _unit_book(title: str, unit: str) -> Book:
    pages = [filler(i) for i in range(1, 13)]
    pages[7] = page(8, [row(title, 0.09, 11.5), row(unit, 0.14, 12)] + filler(8).rows)
    return book_of(pages)


def test_a_questions_block_for_a_whole_unit_is_a_start_to_check():
    b = _unit_book("Value Based and Higher Order Thinking (HOT) Questions", "U nit 5: National Income")
    starts = [pl.Start(2, 0.9, {"heading": 0.9}, "chapter", "One", 1)]
    got = pl.unit_end_starts(b, starts)
    assert [s.page for s in got] == [2, 8]
    assert got[1].doubt and "Unit 5" in got[1].doubt


def test_other_titles_over_a_unit_line_are_not_starts():
    starts = [pl.Start(2, 0.9, {"heading": 0.9}, "chapter", "One", 1)]
    for title, unit in [("Trading Account", "Unit 5: National Income"),
                        ("Value Based Questions", "Unit 2:"),                  # a bare label, no name
                        ("Syllabus 2024-25", "Unit 4: Accounting (30 Periods)")]:
        assert [s.page for s in pl.unit_end_starts(_unit_book(title, unit), starts)] == [2], title


# 6 ---------------------------------------------------------------------------

def test_part_b_below_a_papers_questions_is_not_a_part_heading():
    pages = [filler(i) for i in range(1, 6)]
    q = [row("26. Pass entries for the issue of debentures at par.", 0.12),
         row("(a) Prepare the Loss on Issue of Debentures Account", 0.15)]
    pages[2] = page(3, q + [row("PART-B", 0.20, 17), row("(Analysis of Financial Statements)", 0.23)]
                    + filler(3).rows)
    b = book_of(pages)
    ev.heading_pass(b, "sample_paper")
    assert not any(c.kind == "part" for c in b.clues.get(3, []))
    pages[2] = page(3, [row("PART-B", 0.20, 17), row("(Analysis of Financial Statements)", 0.23)] + filler(3).rows)
    b = book_of(pages)
    ev.heading_pass(b, "sample_paper")
    assert any(c.kind == "part" for c in b.clues.get(3, []))


# 7 ---------------------------------------------------------------------------

def test_a_sunk_title_on_a_fresh_page_is_a_heading():
    p = page(5, [row("Consumer's Behaviour and Demand", 0.30, 17.5)]
             + [row(f"Utility - satisfaction from the consumption of a good {k}", 0.36 + 0.03 * k) for k in range(8)])
    b = book_of([filler(i) for i in range(1, 5)] + [p])
    ev._sunk_title(b, p)
    assert [c.note for c in b.clues[5]] == ["sunk title on a fresh page"]
    # print above it, or a Part divider, is not a sunk title
    q = page(5, [row("Q. 4. What is meant by utility?", 0.10)] + p.rows)
    b = book_of([filler(i) for i in range(1, 5)] + [q])
    ev._sunk_title(b, q)
    assert not b.clues.get(5)
    d = page(5, [row("Introductory Macroeconomics", 0.37, 28), row("Part A", 0.44, 25)] + p.rows[1:])
    b = book_of([filler(i) for i in range(1, 5)] + [d])
    ev._sunk_title(b, d)
    assert not b.clues.get(5)


# 8 ---------------------------------------------------------------------------

def test_papers_inside_a_bookmarked_block_are_starts_to_check():
    pages = [filler(i) for i in range(1, 21)]
    pages[9] = page(10, [row("Practice Papers", 0.4, 30)])
    b = book_of(pages)
    for no, n in ((12, 1), (14, 2), (16, 3), (18, 4)):
        b.add(no, Clue("heading", 0.85, "paper", f"Practice Paper {n}", n, "paper heading", 0.05))
        b.add(no, Clue("series", 0.45, "paper", "", None, "one of 4 papers that open alike", -1))
    block = pl.Start(10, 0.9, {"bookmarks": 0.9}, "paper", "Practice Papers", None)
    block.marks = {10}
    got = pl._papers_in_blocks(b, [pl.Start(2, 0.9, {"bookmarks": 0.9}, "chapter", "One", 1), block])
    assert [s.page for s in got] == [2, 10, 14, 16, 18]
    assert all(s.doubt for s in got[2:])


# 9 ---------------------------------------------------------------------------

def test_a_page_naming_the_next_paper_introduces_it():
    d = pl.Start(43, 0.7, {"heading": 0.5}, "", "Design/Analysis of CBSE Sample Paper 2020", None,
                 [Clue("contents", 0.5, "", "Design/Analysis of CBSE Sample Paper 2020", None, "contents: 'x'")])
    s = pl.Start(44, 0.9, {"heading": 0.85}, "paper", "SOLVED PAPER", None,
                 [Clue("contents", 0.5, "paper", "CBSE Sample Paper 2020", None, "contents: 'y'")])
    assert pl._introduces(d, s)
    other = pl.Start(43, 0.7, {"heading": 0.5}, "", "Topper Tips", None,
                     [Clue("contents", 0.5, "", "Topper Tips", None, "contents: 'x'")])
    assert not pl._introduces(other, s)
