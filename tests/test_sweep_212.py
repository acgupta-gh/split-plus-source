"""After 2.11 (the sweep's fault families F3, F2, F5, his picks 18 Dec 2026). Every
book here is MADE UP; each test fails on the 2.11.0 engine.

F3. A running header misread into a big title: a question bank whose page header
('184 ~ EXAM SERIES ~ Economics') comes out of the text layer in huge type, its
page number misread as letters ('Iill', 'IIB') or with junk letters after it, was
taken as a new chapter's title in the middle of a chapter.
"""
import random

import pymupdf
import pytest

from splitplus.engine import analyze
from splitplus.engine import evidence as ev
from splitplus.engine.pages import Page, Row
from splitplus.engine.text import dense, readable

NAMES = ["Indian Economy on the Eve of Independence", "Development Policies and Experience",
         "Poverty and Human Capital", "Rural Development and Employment"]
OPENS = [3, 13, 23, 33]
WORDS = ("market price demand supply cost revenue output income labour capital land rent wage profit "
         "saving credit bank money policy growth sector farm trade export import budget tax").split()


def _header_book(tmp_path, odd_head, even_head, garbled, opener=lambda k: NAMES[k].upper()):
    """A 42-page question bank: chapters open on OPENS with the name in big
    capitals; every other page carries a small running header,
    even_head(printed) on even pages and odd_head(chapter name, printed) on odd
    ones (printed = pdf page + 16). garbled {pdf page: (text, size)} replaces
    that page's header with a misread one."""
    doc = pymupdf.open()
    for i in range(42):
        p = doc.new_page()
        no = i + 1
        if no <= 2:
            p.insert_text((72, 300), "QUESTION BANK" if no == 1 else "Preface", fontsize=24 if no == 1 else 14)
            continue
        ch = max(k for k, o in enumerate(OPENS) if o <= no)
        printed = no + 16
        y = 150
        if no in OPENS:          # like his question banks: the name alone, in capitals, no 'Chapter n'
            p.insert_text((72, 110), opener(ch), fontsize=20)
        elif no in garbled:
            text, size = garbled[no]
            p.insert_text((40, 30 + size), text, fontsize=size)
            y = 60 + size + 30
        else:
            head = even_head(printed) if no % 2 == 0 else odd_head(NAMES[ch], printed)
            p.insert_text((40, 36), head, fontsize=8)
            y = 70
        rnd = random.Random(no)
        for j in range(20):
            w = rnd.sample(WORDS, 9)
            p.insert_text((72, y + 24 * j), f"{(no * 20 + j) % 97 + 1}. " + " ".join(w) + " ?", fontsize=10)
    path = tmp_path / "bank.pdf"
    doc.save(path)
    return path


def _even(printed):
    return f"{printed} ~ EXAM SERIES (UG) - Economics"


def _odd(name, printed):
    return f"{name} {printed}"


GARBLED = {
    "page number read as letters": (8, "[Iill EXAM.SERIES (UG)''-Economics e", 17),
    "the odd header, its number misread": (19, f"!{NAMES[1]} [IIB", 17),
    "junk letters after it, huge type": (28, "- ~ 44 ~ EXAM SERIES (UG) ~ Economics 8 [tRk Bo!i~er", 22),
}


@pytest.mark.parametrize("what", list(GARBLED))
def test_a_misread_running_header_in_big_type_is_not_a_chapter(tmp_path, what):
    no, text, size = GARBLED[what]
    plan = analyze(_header_book(tmp_path, _odd, _even, {no: (text, size)}))
    starts = [s.start_page for s in plan.sections if s.kind.value != "front_matter"]
    assert starts == OPENS, [(s.start_page, s.title) for s in plan.sections]


def test_a_chapter_title_that_its_pages_then_repeat_still_opens_it(tmp_path):
    """The guard's other side: a chapter's title is printed big on its first page
    and then repeated as the running header of the pages AFTER it; only pages
    BEFORE a line count."""
    plan = analyze(_header_book(tmp_path, _odd, _even, {}))
    starts = [s.start_page for s in plan.sections if s.kind.value != "front_matter"]
    assert starts == OPENS, [(s.start_page, s.title) for s in plan.sections]


def test_a_header_read_differently_is_still_the_header_of_the_pages_before():
    """The header lines exactly as the text layers of his question banks read them
    (PWA-like books): the big misread line against the small header of earlier pages."""
    same = ev._same_header
    assert same("iillntacuetugaccountancye", "ntacuetugacountancye")          # page number read as 'Iill'
    assert same("iillntacuetugaccountancye", "jntacuetugaccountancy")
    assert same("ntacuetugeconomicstrankbooier", "ntacuetugeconomicse")       # junk letters after it
    assert same("analysisoffinancialstatementsiib", "analysisoffinancialstatements")
    # a different header, or a chapter's name against the header of the chapter before
    assert not same("analysisoffinancialstatementsiib", "accountingforsharecapital")
    assert not same("developmentpoliciesandexperience", "indianeconomyontheeveofindependence")
    assert not same("povertyandhumancapital", "ntacuetugeconomics")


def _lines_book(lines):
    """A Book of text pages whose only row is lines[k] = (text, size, y) on page k + 1."""
    pages = []
    for k, (text, size, y) in enumerate(lines):
        row = Row(text, readable(text), dense(text), size, y, 0.1, 0.9)
        pages.append(Page(k + 1, "text", [row], full=True))
    return ev.Book(pages, 10.0, 15.0)


def test_a_numbered_opener_under_a_header_of_the_same_words_still_opens():
    """A book of practice sets (his CUET question banks): the pages' header says
    'PS-82 Practice Set-8 Accountancy', the next set opens with '9  PRACTICE SET
    ACCOUNTANCY' in big type. The opener's own number says it is the next set."""
    head = [(f"PS-{80 + k}  Practice Set-8 Accountancy", 9.0, 0.04) for k in range(6)]
    book = _lines_book(head + [("9  PRACTICE SET ACCOUNTANCY", 24.0, 0.12)])
    assert not ev._header_seen_before(book, book.page(7), book.page(7).rows[0])
    # the same line misread, with no number of its own, is the header
    book = _lines_book(head + [("[Iill PRACTICE SET-8 ACCOUNTANCY", 24.0, 0.04)])
    assert ev._header_seen_before(book, book.page(7), book.page(7).rows[0])


def test_a_chapter_named_over_its_chapter_word_after_an_answer_key_opens(tmp_path):
    """The answers of chapter 1 open on their own page ('Answer Key'); chapter 2's
    first page prints its name big ABOVE the word 'Chapter'. A heading set
    part-way down a page inside answers heads those answers, but a page that
    opens with a big title is a new chapter (his question bank: 'DISSOLUTION OF
    PARTNERSHIP FIRM' was lost into the answer key before it)."""
    doc = pymupdf.open()
    for i in range(36):
        p = doc.new_page()
        no = i + 1
        y = 80
        if no in (3, 24):
            p.insert_text((72, 110), "ACCOUNTING FOR PARTNERSHIP" if no == 3 else "ACCOUNTING FOR COMPANIES", fontsize=20)
            p.insert_text((72, 150), "Chapter", fontsize=16)
            y = 190
        elif no == 12:
            p.insert_text((200, 70), "Answer Key", fontsize=16)
            for j in range(12):
                p.insert_text((72, 110 + 18 * j), "   ".join(f"{j * 8 + q + 1}. (b)" for q in range(8)), fontsize=9)
            continue
        elif no == 14:
            p.insert_text((150, 125), "DISSOLUTION OF PARTNERSHIP FIRM", fontsize=19)
            p.insert_text((72, 160), "Chapter", fontsize=16)
            y = 200
        elif no > 2:
            p.insert_text((300, 36), f"Question Bank in Accountancy {no + 10}", fontsize=8)
        if no <= 2:
            p.insert_text((72, 300), "QUESTION BANK" if no == 1 else "Preface", fontsize=24 if no == 1 else 14)
            continue
        rnd = random.Random(no)
        for j in range(22):
            p.insert_text((72, y + 24 * j), f"{(no * 20 + j) % 97 + 1}. " + " ".join(rnd.sample(WORDS, 9)) + " ?",
                          fontsize=10)
    path = tmp_path / "answers.pdf"
    doc.save(path)
    plan = analyze(path)
    starts = [s.start_page for s in plan.sections if s.kind.value != "front_matter"]
    assert 14 in starts and 3 in starts and 24 in starts, [(s.start_page, s.kind.value, s.title) for s in plan.sections]


def test_a_practice_heading_clipped_differently_each_time_is_not_a_chapter(tmp_path):
    """Every chapter of a question bank ends with a practice page under the same
    big heading, which the scan reads with its first letters clipped differently
    each time ('Scale Your Preparedness', 'eyour Preparedness', 'eeyour ...'):
    one heading repeated, inside each chapter, not a chapter of its own."""
    variants = ["Scale Your Preparedness", "eyour Preparedness", "Your Preparedness", "eeyour Preparedness"]
    practice = {o + 8: v for o, v in zip(OPENS, variants)}
    doc = pymupdf.open()
    for i in range(42):
        p = doc.new_page()
        no = i + 1
        if no <= 2:
            p.insert_text((72, 300), "QUESTION BANK" if no == 1 else "Preface", fontsize=24 if no == 1 else 14)
            continue
        ch = max(k for k, o in enumerate(OPENS) if o <= no)
        y = 70
        if no in OPENS:
            p.insert_text((72, 110), NAMES[ch].upper(), fontsize=20)
            y = 150
        elif no in practice:
            p.insert_text((72, 110), practice[no], fontsize=24)
            y = 150
        else:
            p.insert_text((40, 36), f"{NAMES[ch]} {no + 16}", fontsize=8)
        rnd = random.Random(no)
        for j in range(20):
            p.insert_text((72, y + 24 * j), f"{(no * 20 + j) % 97 + 1}. " + " ".join(rnd.sample(WORDS, 9)) + " ?",
                          fontsize=10)
    path = tmp_path / "practice.pdf"
    doc.save(path)
    plan = analyze(path)
    starts = [s.start_page for s in plan.sections if s.kind.value != "front_matter"]
    assert starts == OPENS, [(s.start_page, s.title) for s in plan.sections]


def test_a_sub_heading_mid_page_two_pages_before_does_not_hide_the_next_opener(tmp_path):
    """A module book: two pages before chapter 3's opener ('POVERTY AND HUMAN
    CAPITAL' in big capitals), a page of chapter 2 has body text, then a
    sub-heading in big type part-way down, 'Poverty and Human Capital Today'.
    That page does not open with it, so it is no chapter whose name the opener
    repeats as a header: chapter 3 still opens (fix after the 2.12 sweep)."""
    doc = pymupdf.open()
    sub_page = OPENS[2] - 2
    for i in range(42):
        p = doc.new_page()
        no = i + 1
        if no <= 2:
            p.insert_text((72, 300), "QUESTION BANK" if no == 1 else "Preface", fontsize=24 if no == 1 else 14)
            continue
        ch = max(k for k, o in enumerate(OPENS) if o <= no)
        rnd = random.Random(no)
        lines = [f"{(no * 20 + j) % 97 + 1}. " + " ".join(rnd.sample(WORDS, 9)) + " ?" for j in range(20)]
        if no in OPENS:
            p.insert_text((72, 110), NAMES[ch].upper(), fontsize=20)
            ys = [150 + 24 * j for j in range(20)]
        elif no == sub_page:
            ys = [70 + 24 * j for j in range(8)] + [330 + 24 * j for j in range(12)]
            p.insert_text((72, 290), f"{NAMES[2]} Today", fontsize=16)
        else:
            p.insert_text((40, 36), f"{NAMES[ch]} {no + 16}", fontsize=8)
            ys = [70 + 24 * j for j in range(20)]
        for y, line in zip(ys, lines):
            p.insert_text((72, y), line, fontsize=10)
    path = tmp_path / "module.pdf"
    doc.save(path)
    plan = analyze(path)
    starts = [s.start_page for s in plan.sections if s.kind.value != "front_matter"]
    assert OPENS[2] in starts, [(s.start_page, s.title) for s in plan.sections]


def test_chapters_whose_names_only_end_alike_are_not_one_recurring_heading(tmp_path):
    """A maths book's chapters 'Linear Functions and Graphs', 'Quadratic
    Functions and Graphs' ... (a module book's 'MODULE: PERFECT COMPETITION' and
    its 'Self Check: Defining Perfect Competition'): their names end in the same
    letters, but no name is another with its first letters clipped, so they are
    different titles and each opens its chapter (fix after the 2.12 sweep)."""
    names = ["Linear Functions and Graphs", "Quadratic Functions and Graphs",
             "Exponential Functions and Graphs", "Rational Functions and Graphs"]
    doc = pymupdf.open()
    for i in range(42):
        p = doc.new_page()
        no = i + 1
        if no <= 2:
            p.insert_text((72, 300), "ALGEBRA WORKBOOK" if no == 1 else "Preface", fontsize=24 if no == 1 else 14)
            continue
        ch = max(k for k, o in enumerate(OPENS) if o <= no)
        y = 70
        if no in OPENS:
            p.insert_text((72, 110), names[ch].upper(), fontsize=20)
            y = 150
        else:
            p.insert_text((40, 36), f"ALGEBRA WORKBOOK {no + 16}", fontsize=8)
        rnd = random.Random(no)
        for j in range(20):
            p.insert_text((72, y + 24 * j), f"{(no * 20 + j) % 97 + 1}. " + " ".join(rnd.sample(WORDS, 9)) + " ?",
                          fontsize=10)
    path = tmp_path / "functions.pdf"
    doc.save(path)
    plan = analyze(path)
    starts = [s.start_page for s in plan.sections if s.kind.value != "front_matter"]
    assert starts == OPENS, [(s.start_page, s.title) for s in plan.sections]



def test_the_contents_page_footer_is_not_a_chapter():
    """A scanned study material whose every page ends 'Page n of 116', the
    contents page too, and whose list prints page ranges ('82-116'). On a
    scan the footer is a row like any other (a text layer drops it as a page
    number), and 'Page 5 of 116' read as a contents line made the last page a
    chapter named 'Page 5 of'."""
    lines = [("CONTENTS", 16.0, 0.08)]
    lines += [(f"{k + 1}  CHAPTER-{k + 1}: {NAMES[k].upper()}  {o}-{o + 9}", 12.0, 0.2 + 0.05 * k)
              for k, o in enumerate([10, 20, 30, 40])]
    lines += [("16  MULTIPLE CHOICE QUESTIONS  82-116", 12.0, 0.6), ("Page 5 of 116", 11.0, 0.929)]
    rows = [Row(text, readable(text), dense(text), size, y, 0.1, 0.9) for text, size, y in lines]
    pages = [Page(no, "ocr", rows if no == 6 else [], full=True) for no in range(1, 118)]
    book = ev.Book(pages, 10.0, 15.0)
    book.front_span = 12
    ev.contents_pass(book, book.front_span)
    titles = [e["title"] for e in book.entries]
    assert len(titles) == 5 and not any(t.startswith("Page") for t in titles), titles


def test_a_summary_page_of_a_chapter_before_a_blank_page_is_not_the_next_ones_divider(tmp_path):
    """A textbook whose chapters number their own pages ('Cost  2.9') under a
    one-word header: chapter 2 ends with a big 'POWER BOOSTER' summary page,
    then a blank page, then chapter 3 opens (3.1). The summary page looked like
    a divider before chapter 3 and took its start; its own page number 2.9 says
    it is a page of chapter 2."""
    short = ["Land", "Cost", "Rent", "Wage"]
    doc = pymupdf.open()
    for i in range(42):
        p = doc.new_page()
        no = i + 1
        if no <= 2:
            p.insert_text((72, 300), "ECONOMICS" if no == 1 else "Preface", fontsize=24 if no == 1 else 14)
            continue
        if no == 22:
            continue                                    # the blank page
        ch = max(k for k, o in enumerate(OPENS) if o <= no)
        j = no - OPENS[ch] + 1
        y = 90
        if no in OPENS:
            p.insert_text((72, 130), NAMES[ch].upper(), fontsize=20)
            p.insert_text((290, 800), f"{ch + 1}.1", fontsize=9)
            y = 170
        else:
            p.insert_text((40, 40), short[ch], fontsize=9)
            p.insert_text((540, 40), f"{ch + 1}.{j}", fontsize=9)
        lines = 20
        if no == 21:
            p.insert_text((180, 80), "POWER BOOSTER", fontsize=26)
            y, lines = 120, 6
        rnd = random.Random(no)
        for k in range(lines):
            p.insert_text((72, y + 24 * k), " ".join(rnd.sample(WORDS, 10)) + ".", fontsize=10)
    path = tmp_path / "booster.pdf"
    doc.save(path)
    plan = analyze(path)
    starts = [s.start_page for s in plan.sections if s.kind.value != "front_matter"]
    assert starts == OPENS, [(s.start_page, s.title) for s in plan.sections]


def test_a_page_number_misread_as_a_chapters_first_page_is_not_a_start(tmp_path):
    """A question bank numbered in one run (page 144, 145, ...): the scan read
    two pages' numbers as '1.1' and '1.2', as if chapter 1's own numbering
    began there, and a chapter 'Chapter 1' started mid-problem. The pages
    around say 137 and 140: those pages are 138 and 139."""
    doc = pymupdf.open()
    for i in range(42):
        p = doc.new_page()
        no = i + 1
        if no <= 2:
            p.insert_text((72, 300), "PRACTICAL QUESTIONS" if no == 1 else "Preface", fontsize=24 if no == 1 else 14)
            continue
        ch = max(k for k, o in enumerate(OPENS) if o <= no)
        y = 80
        if no in OPENS:
            p.insert_text((72, 120), NAMES[ch].upper(), fontsize=20)
            y = 160
        rnd = random.Random(no)
        for k in range(20):
            p.insert_text((72, y + 24 * k), f"Problem {no * 3 + k}: " + " ".join(rnd.sample(WORDS, 8)) + ".",
                          fontsize=10)
        p.insert_text((290, 800), {18: "1.1", 19: "1.2"}.get(no, str(no + 120)), fontsize=9)
    path = tmp_path / "misread.pdf"
    doc.save(path)
    plan = analyze(path)
    starts = [s.start_page for s in plan.sections if s.kind.value != "front_matter"]
    assert starts == OPENS, [(s.start_page, s.title) for s in plan.sections]


def test_chapter_two_of_a_name_is_not_the_header_of_chapter_one():
    """Class 11 accountancy: 'Financial Statements - I' then 'Financial
    Statements - II'. Chapter I's pages carry its name as their header; chapter
    II's title is a new chapter, not that header."""
    head = [(f"{40 + k}  Financial Statements - I", 9.0, 0.04) for k in range(6)]
    book = _lines_book(head + [("FINANCIAL STATEMENTS - II", 22.0, 0.1)])
    assert not ev._header_seen_before(book, book.page(7), book.page(7).rows[0])
    book = _lines_book(head + [("Financial Statements - I 46", 22.0, 0.05)])
    assert ev._header_seen_before(book, book.page(7), book.page(7).rows[0])


def test_the_header_naming_the_opener_just_before_is_not_a_new_start():
    """A question bank whose chapter opens with its name in big capitals; from
    the next page on, the same name is the running header, in large type
    ('Analysis of Financial Statements [IIB'). That first header page took the
    chapter's start from its opener."""
    book = _lines_book([("ANALYSIS OF FINANCIAL STATEMENTS", 18.0, 0.12),
                        ("Analysis of Financial Statements [IIB", 15.0, 0.05)])
    assert ev._header_seen_before(book, book.page(2), book.page(2).rows[0])
    book = _lines_book([("ANALYSIS OF FINANCIAL STATEMENTS", 18.0, 0.12),
                        ("ACCOUNTING RATIOS AND TOOLS", 15.0, 0.05)])
    assert not ev._header_seen_before(book, book.page(2), book.page(2).rows[0])


def test_a_chapter_whose_next_page_repeats_its_name_big_opens_on_its_opener(tmp_path):
    doc = pymupdf.open()
    for i in range(42):
        p = doc.new_page()
        no = i + 1
        if no <= 2:
            p.insert_text((72, 300), "QUESTION BANK" if no == 1 else "Preface", fontsize=24 if no == 1 else 14)
            continue
        ch = max(k for k, o in enumerate(OPENS) if o <= no)
        y = 90
        if no in OPENS:
            p.insert_text((200, 110), NAMES[ch].upper(), fontsize=18)
            p.insert_text((200, 150), "TOPIC-WISE QUESTIONS", fontsize=13)
            y = 190
        elif no % 2:
            p.insert_text((330, 40), f"{NAMES[ch]} [IIB", fontsize=15)
        else:
            p.insert_text((40, 40), f"~ EXAM SERIES (UG) - Economics {no + 10}", fontsize=8)
        rnd = random.Random(no)
        for k in range(20):
            p.insert_text((60, y + 24 * k), f"{(no * 20 + k) % 97 + 1}. " + " ".join(rnd.sample(WORDS, 9)) + " ?",
                          fontsize=10)
    path = tmp_path / "opener.pdf"
    doc.save(path)
    plan = analyze(path)
    starts = [s.start_page for s in plan.sections if s.kind.value != "front_matter"]
    assert starts == OPENS, [(s.start_page, s.title) for s in plan.sections]


def test_a_blocks_name_heading_its_pages_does_not_start_it_again(tmp_path):
    """A question bank in four blocks listed in its contents. The practical
    questions block opens with its first chapter's title; from there the
    block's name heads every odd page ('CHAPTERWISE PRACTICAL QUESTIONS 15').
    That header two pages on was taken for the listed title printed there and
    made a second start."""
    blocks = [("Accountancy Basics Revision", 3), ("Chapterwise Practical Questions", 13),
              ("Evaluation Based Questions", 23), ("Mock Test Papers", 33)]
    doc = pymupdf.open()
    for i in range(42):
        p = doc.new_page()
        no = i + 1
        if no == 1:
            p.insert_text((72, 300), "ACCOUNTANCY", fontsize=24)
            continue
        if no == 2:
            p.insert_text((72, 80), "CONTENTS", fontsize=16)
            for k, (title, page) in enumerate(blocks):
                p.insert_text((72, 130 + 30 * k), title, fontsize=12)
                p.insert_text((450, 130 + 30 * k), str(page - 1), fontsize=12)
            continue
        b = max(k for k, (_, o) in enumerate(blocks) if o <= no)
        y = 80
        if no in OPENS:
            p.insert_text((120, 110), "FUNDAMENTALS OF PARTNERSHIP" if b == 1 else blocks[b][0].upper(), fontsize=20)
            y = 160
        elif b == 1 and no % 2:
            p.insert_text((200, 40), f"CHAPTERWISE PRACTICAL QUESTIONS {no - 1}", fontsize=9)
        else:
            p.insert_text((40, 40), f"{no - 1}  EXAM SERIES IN ACCOUNTANCY", fontsize=9)
        rnd = random.Random(no)
        for k in range(20):
            p.insert_text((72, y + 24 * k), " ".join(rnd.sample(WORDS, 10)) + ".", fontsize=10)
    path = tmp_path / "blocks.pdf"
    doc.save(path)
    plan = analyze(path)
    starts = [s.start_page for s in plan.sections if s.kind.value != "front_matter"]
    assert starts == OPENS, [(s.start_page, s.title) for s in plan.sections]


def test_big_headings_naming_a_section_are_not_its_running_header(tmp_path):
    """A module book with no running headers: its contents list puts
    'Government Spending' a page early, on the last page of the module's
    introduction. The section's own page opens with 'Total Government Spending'
    in big type, and two later pages open with big headings that name it again
    ('STATE GOVERNMENT SPENDING'). Big headings are not a running header, so the
    section opens on its own page (fix after the 2.12 sweep, LUM_1 p388)."""
    topics = ["Economic Growth", "Unemployment", "Government Spending", "Monetary Policy"]
    listed = [3, 13, 22, 33]
    opens = [3, 13, 23, 33]
    big = {23: ("Total Government Spending", 16), 25: ("STATE GOVERNMENT SPENDING", 20),
           27: ("LOCAL GOVERNMENT SPENDING", 20)}
    doc = pymupdf.open()
    for i in range(42):
        p = doc.new_page()
        no = i + 1
        if no == 1:
            p.insert_text((72, 300), "PRINCIPLES OF MACROECONOMICS", fontsize=24)
            continue
        if no == 2:
            p.insert_text((72, 80), "CONTENTS", fontsize=16)
            for k, (t, page) in enumerate(zip(topics, listed)):
                p.insert_text((72, 130 + 30 * k), t, fontsize=12)
                p.insert_text((450, 130 + 30 * k), str(page), fontsize=12)
            continue
        y = 60
        if no in (3, 13, 33):
            p.insert_text((72, 100), topics[opens.index(no)].upper(), fontsize=22)
            y = 140
        elif no in big:
            text, size = big[no]
            p.insert_text((72, 30 + size), text, fontsize=size)
            y = 70 + size
        rnd = random.Random(no)
        for k in range(22):
            p.insert_text((72, y + 24 * k), " ".join(rnd.sample(WORDS, 11)) + ".", fontsize=10)
        p.insert_text((290, 815), str(no), fontsize=9)
    path = tmp_path / "macro.pdf"
    doc.save(path)
    plan = analyze(path)
    at = {s.start_page: s for s in plan.sections}
    # the listed entry itself lands on 23 (its title page), not only the big heading
    assert 22 not in at and 23 in at and "contents" in at[23].source, \
        [(s.start_page, s.title, s.source) for s in plan.sections]


def test_a_listed_sheet_two_pages_early_starts_where_its_title_is_printed(tmp_path):
    """Study material in comprehensive sheets; its contents list gives sheet 3
    two pages early, where sheet 2's questions still run. Sheet 3's own page
    prints 'Comprehensive Sheet-3' over the listed title: the sheet starts there."""
    topics = ["Introduction to Accounting Terms", "Theory Base of Accounting", "Cash Book and Bank Statement",
              "Rectification of Errors Made"]
    listed = [3, 13, 21, 33]
    doc = pymupdf.open()
    for i in range(42):
        p = doc.new_page()
        no = i + 1
        if no == 1:
            p.insert_text((72, 300), "STUDY MATERIAL", fontsize=24)
            continue
        if no == 2:
            p.insert_text((72, 80), "CONTENTS", fontsize=16)
            for k, (t, page) in enumerate(zip(topics, listed)):
                p.insert_text((72, 130 + 30 * k), f"CS-0{k + 1} {t}", fontsize=12)
                p.insert_text((450, 130 + 30 * k), str(page - 1), fontsize=12)
            continue
        ch = max(k for k, o in enumerate(OPENS) if o <= no)
        y = 80
        if no in OPENS:
            p.insert_text((150, 100), f"Comprehensive Sheet-{ch + 1}", fontsize=20)
            p.insert_text((150, 130), topics[ch].upper(), fontsize=12)
            y = 170
        rnd = random.Random(no)
        for k in range(20):
            p.insert_text((72, y + 24 * k), f"{(no * 20 + k) % 97 + 1}. " + " ".join(rnd.sample(WORDS, 9)) + " ?",
                          fontsize=10)
        p.insert_text((290, 800), str(no - 1), fontsize=9)
    path = tmp_path / "sheets.pdf"
    doc.save(path)
    plan = analyze(path)
    starts = [s.start_page for s in plan.sections if s.kind.value != "front_matter"]
    assert starts == OPENS, [(s.start_page, s.title) for s in plan.sections]


def test_an_answer_heading_over_a_question_naming_the_chapter_does_not_draw_it(tmp_path):
    """Study material whose contents list puts 'Cash Flow Statement' on a page
    of worked solutions with no heading. Two pages on, a solution's 'Answer'
    heading sits over a question and its table captioned 'Cash flow statement':
    an answer's heading is not the chapter's own, so the start stays where the
    list put it (fix after the 2.12 sweep: a book's chapter moved there, SURE)."""
    topics = ["Financial Statements", "Ratio Analysis", "Comparative Statements", "Cash Flow Statement"]
    listed = [3, 13, 21, 33]
    doc = pymupdf.open()
    for i in range(42):
        p = doc.new_page()
        no = i + 1
        if no == 1:
            p.insert_text((72, 300), "SUPPORT MATERIAL", fontsize=24)
            continue
        if no == 2:
            p.insert_text((72, 80), "CONTENTS", fontsize=16)
            for k, (t, page) in enumerate(zip(topics, listed)):
                p.insert_text((72, 130 + 30 * k), f"{k + 1} {t.upper()}", fontsize=12)
                p.insert_text((450, 130 + 30 * k), str(page), fontsize=12)
            continue
        y = 80
        if no == 35:
            p.insert_text((72, 80), "Answer", fontsize=14)
            p.insert_text((72, 110), "23. Prepare a cash flow statement after considering the adjustments:",
                          fontsize=10)
            p.insert_text((250, 140), "Cash flow statement", fontsize=10)      # the answer's table caption
            y = 170
        rnd = random.Random(no)
        for k in range(20):
            p.insert_text((72, y + 24 * k), f"{(no * 20 + k) % 97 + 1}. " + " ".join(rnd.sample(WORDS, 9)) + " ?",
                          fontsize=10)
        p.insert_text((290, 800), str(no), fontsize=9)
    path = tmp_path / "support.pdf"
    doc.save(path)
    plan = analyze(path)
    starts = [s.start_page for s in plan.sections if s.kind.value != "front_matter"]
    assert 35 not in starts and 33 in starts, [(s.start_page, s.title, s.source) for s in plan.sections]


def test_a_sections_cover_page_before_where_its_number_lands_opens_it(tmp_path):
    """A question bank whose HOTS section has a cover page ('HIGHER ORDER
    THINKING SKILLS' alone in big type), then its questions; the contents list's
    number lands two pages after the cover. The section starts on its cover."""
    opens = [3, 13, 21, 33]
    names = NAMES[:2] + ["Higher Order Thinking Skills", NAMES[3]]
    listed = [3, 13, 23, 33]
    doc = pymupdf.open()
    for i in range(42):
        p = doc.new_page()
        no = i + 1
        if no == 1:
            p.insert_text((72, 300), "QUESTION BANK", fontsize=24)
            continue
        if no == 2:
            p.insert_text((72, 80), "CONTENTS", fontsize=16)
            for k, (t, page) in enumerate(zip(names, listed)):
                title = t + (" (HOTS) Questions" if k == 2 else "")
                p.insert_text((72, 130 + 30 * k), f"{k + 1}. {title}", fontsize=12)
                p.insert_text((450, 130 + 30 * k), str(page - 1), fontsize=12)
            continue
        if no == 21:
            p.insert_text((90, 330), "HIGHER ORDER THINKING SKILLS", fontsize=26)
            continue
        ch = max(k for k, o in enumerate(opens) if o <= no)
        y = 80
        if no in opens:
            p.insert_text((150, 110), names[ch].upper(), fontsize=20)
            y = 160
        rnd = random.Random(no)
        for k in range(20):
            p.insert_text((72, y + 24 * k), f"{(no * 20 + k) % 97 + 1}. " + " ".join(rnd.sample(WORDS, 9)) + " ?",
                          fontsize=10)
        p.insert_text((290, 800), str(no - 1), fontsize=9)
    path = tmp_path / "cover.pdf"
    doc.save(path)
    plan = analyze(path)
    starts = [s.start_page for s in plan.sections if s.kind.value != "front_matter"]
    assert starts == opens, [(s.start_page, s.title) for s in plan.sections]


def test_names_run_together_with_their_capitals_are_spaced():
    """Bookmarks of an online-course book: 'LearnByDoing:GraphingSupplyandDemand'.
    Split where a small letter meets a capital, then a joining word glued to a
    word the book prints; short names with one capital inside stay."""
    from collections import Counter
    from splitplus.engine.polish import split_runs
    vocab = Counter({"supply": 900, "demand": 990, "changes": 200, "price": 300, "floors": 10,
                     "inefficiency": 5, "trucks": 4, "food": 20, "standard": 40})
    assert split_runs("LearnByDoing:GraphingSupplyandDemand", vocab) == "Learn By Doing: Graphing Supply and Demand"
    assert split_runs("InefficiencyofPriceFloorsandPriceCeilings", vocab) == \
        "Inefficiency of Price Floors and Price Ceilings"
    assert split_runs("Module1:EconomicThinking", vocab) == "Module 1: Economic Thinking"
    for same in ("PowerPoint Basics", "McGraw Hill", "NCERT Solutions", "Measures of Central Tendency",
                 "Brand Standard", "Chapterwise Practical Questions"):
        assert split_runs(same, vocab) == same


def test_a_name_beginning_with_the_word_chapterwise_keeps_it():
    from splitplus.engine.plan import score_page
    from splitplus.engine.evidence import Clue
    for title, want in (("Chapterwise Practical Questions", "Chapterwise Practical Questions"),
                        ("Chapter: Cost", "Cost"), ("ChapterCost", "Cost")):
        s = score_page(5, [Clue("heading", 0.5, "", title, None, "big title at the top")])
        assert s.title == want, (title, s.title)


def test_chapters_named_only_by_number_take_the_big_title_on_their_page(tmp_path):
    """A book whose bookmarks say only 'Chapter 1'..'Chapter 4'; each opening
    page prints the chapter's name in big type below a small 'CHAPTER n'. One
    name also runs along its chapter's page tops in small type; one opener has
    its title drawn twice (a text layer that repeats every line)."""
    names = ["Presentation of Data", "Measures of Central Tendency", "Measures of Dispersion",
             "Index Numbers"]
    doc = pymupdf.open()
    toc = []
    for i in range(40):
        p = doc.new_page()
        no = i + 1
        ch = (no - 1) // 10
        y = 80
        if (no - 1) % 10 == 0:
            toc.append([1, f"Chapter {ch + 1}", no])
            p.insert_text((72, 70), f"CHAPTER {ch + 1}", fontsize=11)
            title = names[ch]
            p.insert_text((72, 130), f"{title} {title}" if ch == 3 else title, fontsize=26)
            y = 190
        elif ch == 1:
            p.insert_text((72, 40), names[1], fontsize=8)        # its name as a running header
        rnd = random.Random(no)
        for k in range(22):
            p.insert_text((72, y + 24 * k), " ".join(rnd.sample(WORDS, 9)) + " " + names[ch].lower(),
                          fontsize=10)
        p.insert_text((290, 800), str(no), fontsize=9)
    doc.set_toc(toc)
    path = tmp_path / "numbered.pdf"
    doc.save(path)
    plan = analyze(path)
    got = [(s.number, s.title) for s in plan.sections if s.kind.value == "chapter"]
    assert got == [(str(k + 1), n) for k, n in enumerate(names)], got


def test_a_names_own_initials_after_it_are_dropped():
    from splitplus.engine.polish import drop_own_initials
    assert drop_own_initials("Practice Set-3 Ps") == "Practice Set-3"
    assert drop_own_initials("Unit Test UT") == "Unit Test"
    for same in ("Accounting for NPO", "Indian Economy Part A", "Cash Book", "Theory of Demand"):
        assert drop_own_initials(same) == same


def test_misread_words_and_a_garbled_banner_tail_are_repaired_in_names():
    """A scan's usual misreadings ('rn' for 'm', '0' for 'o', 'l'/'J' for 'i')
    take the book's own spelling when it prints that word ten times as often;
    another form of a word ('Debenture' beside 'debentures') is never changed.
    A garbled banner glued after the name is dropped."""
    from collections import Counter
    from splitplus.engine.polish import repair_words, trim_junk_tail
    vocab = Counter({"income": 50, "unemployment": 40, "mathematical": 30, "economics": 300, "debentures": 80, "cash": 90,
                     "flow": 80, "statement": 100, "accounting": 300, "ratios": 50})
    assert repair_words("Employment and Unenvloyrnent", vocab) == "Employment and Unemployment"
    assert repair_words("MathematlcaJ Reasoning", vocab) == "Mathematical Reasoning"
    assert repair_words("EcoN0Mlcs", vocab) == "Economics"
    assert repair_words("National Incorne", vocab) == "National Income"
    assert repair_words("Issue of Debenture", vocab) == "Issue of Debenture"
    assert trim_junk_tail("Cash Flow Statement TDPIC-Wl iE QUE iTID i", vocab) == "Cash Flow Statement"
    assert trim_junk_tail("Accounting Ratios - am-1", vocab) == "Accounting Ratios - am-1"


def test_one_title_clipped_or_garbled_at_its_front_is_the_same_title():
    """The recurring-heading count joins one title read with its first letters
    clipped or garbled (a practice heading; a misread running header), never two
    titles that only end alike (fix after the 2.12 sweep)."""
    from splitplus.engine.plan import _clipped_alike
    assert _clipped_alike("eyourpreparedness", "scaleyourpreparedness")
    assert _clipped_alike("elntacuetugeconomics", "dntacuetugeconomics")      # garbled, not clipped
    assert _clipped_alike("qbntacuetugeconomics", "illntacuetugeconomics")
    assert not _clipped_alike("quadraticfunctionsandgraphs", "linearfunctionsandgraphs")
    assert not _clipped_alike("moduleperfectcompetition", "selfcheckdefiningperfectcompetition")
    assert not _clipped_alike("howtostudyforapmicroeconomics", "ultimatelistofapmicroeconomics")
