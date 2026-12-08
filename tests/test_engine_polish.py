"""2.3: the plan's last tidy-up (engine/polish.py), from his first real split
(a scanned 780-page textbook, 8 Dec 2026): every start was right, but names
came from a badly scanned contents page, a heading inside chapter 20 (printed
20.4) became a chapter, and right chapters were left "check".

Each test fails if its rule is taken out (proven red before the rule existed).
"""
from __future__ import annotations

from collections import Counter

from splitplus.engine import polish as tidy
from splitplus.engine.evidence import Clue
from splitplus.engine.plan import Start
from splitplus.engine.text import clean_title
from splitplus.models import Certainty, Section, SectionKind
from tests.test_engine_round6 import book_of, filler, page, row

CH = SectionKind.CHAPTER


def _opener(no: int, title_rows: list, number: str, extra: list | None = None):
    rows = [row("CHAPTER", 0.11, 20)] + title_rows + [row(number, 0.17, 40)] + (extra or []) + [
        row("Learning Objectives", 0.26, 13), row("This chapter would enable understanding:", 0.29, 10)]
    return page(no, rows + filler(no).rows)


def _sec(start, end, title, number, cert=Certainty.SURE):
    return Section(start, end, CH, title, number, cert, "why" if cert == Certainty.CHECK else "", "heading")


# names -------------------------------------------------------------------------

def test_the_name_is_read_from_the_opening_page_over_several_lines():
    pages = [filler(i) for i in range(1, 11)]
    pages[4] = _opener(5, [row("Origin of Transactions-Source", 0.08, 23), row("Documents and Preparation of", 0.14, 24),
                           row(";,,,/' Vouchers .", 0.18, 24)], "7")
    b = book_of(pages)
    assert tidy.page_title(b, 5) == "Origin of Transactions-Source Documents and Preparation of Vouchers"


def test_a_bracketed_subtitle_and_small_print_are_left_out():
    pages = [filler(i) for i in range(1, 11)]
    pages[2] = _opener(3, [row("Introduction to Accounting", 0.13, 24),
                           row("(Final Accounts: Trading Account, Profit &", 0.172, 18)], "1")   # big as on DEF p579
    b = book_of(pages)
    assert tidy.page_title(b, 3) == "Introduction to Accounting"


def test_a_title_run_on_with_a_dash_keeps_its_dash():
    pages = [filler(i) for i in range(1, 11)]
    pages[2] = _opener(3, [row("CHAPTER Special Purpose Books I", 0.12, 25), row("=-Cash Book", 0.17, 27)], "10")
    b = book_of(pages)
    assert tidy.page_title(b, 3) == "Special Purpose Books I - Cash Book"


def test_no_name_is_read_from_a_page_that_does_not_open_a_chapter():
    pages = [filler(i) for i in range(1, 11)]
    pages[2] = page(3, [row("STATEMENT OF AFFAIRS METHOD", 0.10, 24)] + filler(3).rows)
    assert tidy.page_title(book_of(pages), 3) == ""


def test_a_misread_word_is_put_right_from_the_books_own_words():
    vocab = Counter({"accounting": 400, "goods": 50, "services": 60, "tax": 80, "accounring": 1, "zygote": 1})
    assert tidy.repair_words("Accounring of Goods and Services Tax", vocab) == "Accounting of Goods and Services Tax"
    assert tidy.repair_words("Zygote", vocab) == "Zygote"          # rare but nothing common near it: kept


def test_a_number_or_stray_letter_in_front_of_the_name_goes():
    for t in ("0 Accounting Equation", "8 Depreciation", "2. Basic Accounting Terms", "I Accounts from Incomplete"):
        assert not tidy._strip_number(t)[0].isdigit() and not tidy._strip_number(t).startswith("I "), t
    assert tidy._strip_number("Special Purpose Books I") == "Special Purpose Books I"


def test_a_contents_page_range_is_not_part_of_a_title():
    assert clean_title("20.1-20.32 Project Work") == "Project Work"
    assert clean_title("2.3 Presentation of Data") == "2.3 Presentation of Data"   # a sub-section keeps its number


def test_polish_takes_the_page_name_when_it_agrees_with_the_contents_name():
    pages = [filler(i) for i in range(1, 31)]
    pages[9] = _opener(10, [row("Financial Statements of", 0.09, 27), row("Sole Proprietorship", 0.13, 28)], "18")
    for no in (12, 15):   # a real book prints the chapter's words again in its body
        pages[no - 1] = page(no, [row("Financial Statements of a Sole Proprietorship are prepared", 0.3)])
    pages[1] = page(2, [row("CONTENTS", 0.05, 20), row("18. Financial Statements of", 0.2),
                        row("Sole Proprietorship 18.1", 0.23)])
    b = book_of(pages)
    b.contents_pages = {2}
    secs = [_sec(1, 9, "Front", ""), _sec(10, 30, "Sole Proprietorship", "18")]
    secs[0].kind = SectionKind.FRONT_MATTER
    tidy.polish(b, secs)
    assert secs[1].title == "Financial Statements of Sole Proprietorship"


def test_a_real_but_rarer_word_is_never_respelt():
    vocab = Counter({"basis": 300, "basics": 1, "partnership": 200})
    assert tidy.repair_words("Basics of Partnership", vocab) == "Basics of Partnership"


def test_a_word_the_scan_split_is_joined_back():
    vocab = Counter({"comparative": 12, "development": 40})
    assert tidy.repair_words("C omparative Development", vocab) == "Comparative Development"


def test_an_ocr_ten_in_front_goes_too():
    assert tidy._strip_number("IO. Accounts from Incomplete Records") == "Accounts from Incomplete Records"


def test_a_part_heading_above_the_chapter_does_not_replace_its_name():
    vocab = Counter({w: 9 for w in "part indian economic development economy on the eve of independence".split()})
    assert not tidy._fuller("PART-B INDIAN ECONOMIC DEVELOPMENT", "1. Indian Economy on the Eve of Independence",
                            vocab)
    on_contents = ["financial", "proprietorship", "sole", "statements"]
    assert tidy._fuller("Financial Statements of Sole Proprietorship", "Sole Proprietorship", vocab, on_contents)


def test_words_the_contents_page_does_not_print_never_join_the_name():
    vocab = Counter({w: 9 for w in "organisation of data lesson at a glance".split()})
    assert not tidy._fuller("Organisation of Data LESSON AT A GLANCE", "Organisation of Data", vocab,
                            ["data", "organisation"])


def test_a_running_header_is_not_part_of_the_name():
    pages = [page(i, [row("dr deepashree", 0.02, 9)] + filler(i).rows) for i in range(1, 21)]
    pages[4] = page(5, [row("dr deepashree", 0.02, 26), row("CHAPTER 5", 0.10, 20), row("Banking", 0.14, 26),
                        row("Learning Objectives", 0.26, 13)] + filler(5).rows)
    assert tidy.page_title(book_of(pages), 5) == "Banking"


def test_a_crux_line_ends_the_name():
    pages = [filler(i) for i in range(1, 11)]
    pages[2] = page(3, [row("CHAPTER 6", 0.10, 20), row("Banking", 0.14, 26), row("CRUX OF THE CHAPTER", 0.19, 22)]
                    + filler(3).rows)
    assert tidy.page_title(book_of(pages), 3) == "Banking"


# numbers -----------------------------------------------------------------------

def test_a_missing_or_misread_number_is_filled_where_both_neighbours_agree():
    b = book_of([filler(i) for i in range(1, 60)])
    secs = [_sec(1, 9, "Alpha", ""), _sec(10, 19, "Beta", "2"), _sec(20, 29, "Gamma", "8"),
            _sec(30, 39, "Delta", "4"), _sec(40, 59, "Epsilon", "5")]
    tidy.polish(b, secs)
    assert [s.number for s in secs] == ["1", "2", "3", "4", "5"]


def test_numbers_that_restart_in_a_new_part_are_left_alone():
    b = book_of([filler(i) for i in range(1, 60)])
    secs = [_sec(1, 9, "Alpha", "11"), _sec(10, 19, "Beta", "12"), _sec(20, 29, "Gamma", "1"),
            _sec(30, 39, "Delta", "2"), _sec(40, 59, "Epsilon", "3")]
    tidy.polish(b, secs)
    assert [s.number for s in secs] == ["11", "12", "1", "2", "3"]


# a start inside a chapter --------------------------------------------------------

def _dotted_book():
    b = book_of([filler(i) for i in range(1, 40)])
    b.dotted = {19: 5, 20: 20}
    for k in range(1, 15):
        b.dotted_pages[19 + k] = (20, k)
    return b


def test_a_heading_on_a_chapters_own_page_4_is_not_a_new_chapter():
    b = _dotted_book()
    starts = [Start(5, 0.9, {}, "chapter", "Nineteen", 19), Start(20, 0.9, {}, "chapter", "Twenty", 20),
              Start(23, 0.5, {}, "", "STATEMENT OF AFFAIRS METHOD", None)]
    assert [s.page for s in tidy.drop_inside_numbered(b, starts)] == [5, 20]


def test_a_start_a_planning_rule_made_on_purpose_is_kept_there():
    """A Unit's end-of-unit question section (the key counts it, GHI) carries its reason."""
    b = _dotted_book()
    starts = [Start(20, 0.9, {}, "chapter", "Twenty", 20),
              Start(23, 0.5, {}, "chapter", "Value Based Questions", None, doubt="A section for the whole of Unit 5")]
    assert [s.page for s in tidy.drop_inside_numbered(b, starts)] == [20, 23]


def test_a_start_the_contents_names_is_kept_even_there():
    b = _dotted_book()
    starts = [Start(20, 0.9, {}, "chapter", "Twenty", 20),
              Start(23, 0.5, {}, "chapter", "Listed", None, [Clue("contents", 0.4, "chapter", "Listed")])]
    assert [s.page for s in tidy.drop_inside_numbered(b, starts)] == [20, 23]


# check -> sure ---------------------------------------------------------------------

def _three_chapter_book(word=True, listed=True):
    pages = [filler(i) for i in range(1, 40)]
    pages[1] = page(2, [row("CONTENTS", 0.05, 20), row("13. Bank Reconciliation Statement 13.1", 0.2),
                        row("Trial Balance 14.1" if listed else "Something Else 14.1", 0.25),
                        row("15. Depreciation 15.1", 0.3)])
    top = [row("CHAPTER", 0.12, 17)] if word else []
    pages[19] = page(20, top + [row("-Trial Balance", 0.14, 25), row("14", 0.17, 37),
                                row("Learning Objectives", 0.26, 13)] + filler(20).rows)
    b = book_of(pages)
    b.contents_pages = {2}
    secs = [_sec(10, 19, "Bank Reconciliation Statement", "13"),
            _sec(20, 29, "Trial Balance", "14", Certainty.CHECK), _sec(30, 39, "Depreciation", "15")]
    return b, secs


def test_a_check_chapter_becomes_sure_when_three_signs_agree():
    b, secs = _three_chapter_book()
    tidy.polish(b, secs)
    assert secs[1].certainty == Certainty.SURE and secs[1].why == ""


def test_without_the_chapter_word_or_the_contents_name_it_stays_check():
    for word, listed in ((False, True), (True, False)):
        b, secs = _three_chapter_book(word, listed)
        tidy.polish(b, secs)
        assert secs[1].certainty == Certainty.CHECK, (word, listed)


# the 38-book check of 8 Dec 2026 (names) ----------------------------------------

def test_words_the_scan_ran_together_are_split_into_the_books_words():
    vocab = Counter({"admission": 12, "partner": 40, "policy": 6, "measures": 7, "issue": 9, "shares": 30,
                     "information": 40, "formation": 30, "form": 10, "shareholders": 3, "share": 50, "holders": 9})
    assert tidy.split_runs("AdmissionofaPartner", vocab) == "Admission of a Partner"
    assert tidy.split_runs("3 IssueofShares", vocab) == "3 Issue of Shares"
    assert tidy.split_runs("PolicyMeasures to Correct", vocab) == "Policy Measures to Correct"
    for word in ("Information", "Shareholders", "information"):   # real long words stay whole
        assert tidy.split_runs(word, vocab) == word


def test_a_number_printed_before_the_name_goes_to_the_number():
    assert tidy.lead_number("Chapter-3: Dissolution of a Partnership Firm") == ("Dissolution of a Partnership Firm", "3")
    assert tidy.lead_number("C-7:Problems of Excess Demand") == ("Problems of Excess Demand", "7")
    assert tidy.lead_number("chapter 7 Employment: Growth") == ("Employment: Growth", "7")
    assert tidy.lead_number("1.Introduction") == ("Introduction", "1")
    assert tidy.lead_number("IO. Accounts from Incomplete Records") == ("Accounts from Incomplete Records", None)
    assert tidy.lead_number("Chapter at a Glance") == ("Chapter at a Glance", None)
    pages = [filler(i) for i in range(1, 21)]
    b = book_of(pages)
    secs = [_sec(1, 10, "C-6:Income Determination", ""), _sec(11, 20, "C-7:Problems of Excess Demand", "")]
    tidy.polish(b, secs)
    assert [(s.number, s.title) for s in secs] == [("6", "Income Determination"), ("7", "Problems of Excess Demand")]


def test_a_heading_row_of_scan_noise_is_not_part_of_the_name():
    assert tidy._junk_row("RY H RTANS ER EQUE TIONS", Counter())
    assert not tidy._junk_row("Introduction to Accounting", Counter())      # rare words, but whole
    pages = [filler(i) for i in range(1, 11)]
    pages[4] = _opener(5, [row("Introduction to Accounting", 0.08, 24), row("RY H RTANS ER EQUE TIONS", 0.13, 22)], "1")
    assert tidy.page_title(book_of(pages), 5) == "Introduction to Accounting"


def test_a_page_name_is_taken_only_where_the_old_name_is_its_first_or_last_words():
    assert tidy._same_run("Sole Proprietorship", "Financial Statements of Sole Proprietorship")
    assert tidy._same_run("Accounts from Incomplete", "Accounts from Incomplete Records - Single Entry System")
    assert not tidy._same_run("Introduction", "INTRODUCTORY MACROECONOMICS")   # a Part heading of the book
    words = ["introductory", "macroeconomics", "introduction"]
    assert not tidy._fuller("INTRODUCTORY MACROECONOMICS", "1.Introduction", Counter({"introduction": 9}), words)


def test_a_part_page_keeps_the_parts_name():
    assert tidy.keeps_own_name("Part B : Indian Economic Development")
    assert tidy.keeps_own_name("PART-A STATISTICS FOR ECONOMICS")
    assert not tidy.keeps_own_name("Partnership Accounts")


def test_dashes_slashes_and_spacing_survive_the_tidy_up():
    assert tidy._tidy("Accounting for Partnership Firms \u2014 Fundamentals") == "Accounting for Partnership Firms - Fundamentals"
    assert tidy._tidy("Retirement/Death of a Partner") == "Retirement/Death of a Partner"
    assert tidy._tidy("Financial Statements - With Adjustments") == "Financial Statements - With Adjustments"
    assert tidy._tidy("Accounting Procedures=.Rules of Debit") == "Accounting Procedures - Rules of Debit"
    assert tidy._tidy("Not-for-Profit Organisations (N.P.O.)") == "Not-for-Profit Organisations (N.P.O.)"
