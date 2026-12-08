"""The chapter finder on general book patterns found in the blind round-2
test (Dec 2026): contents lists that nest a chapter's own parts, Parts whose
names sit under their labels, running headers that carry page numbers, runs of
papers two pages apart, answers on their own page, scanned title pages.

Every book is made in tmp_path with PyMuPDF; nothing of his is read.
"""
from __future__ import annotations

import pymupdf

from splitplus.engine import analyze
from splitplus.engine.evidence import _entry_line
from splitplus.models import Certainty, SectionKind
from tests.test_engine import (CHAPTERS, H, SENTENCES, W, _need_ocr, _page, _rasterize, assert_tiles, body,
                               chrome)


def _starts(plan, kind=None):
    return [s.start_page for s in plan.sections if s.kind != SectionKind.FRONT_MATTER
            and (kind is None or s.kind == kind)]


# ---------------------------------------------------------------------------
# 1. a contents list that shows each chapter's own parts

def _nested_contents_book(path) -> tuple[list[int], list[int]]:
    """Each chapter is listed with its page range, then its own parts:
    'Objective Questions', 'Self Assessment Test' (every chapter) and one
    topic of its own, each with a page inside the chapter's range. The parts
    carry big headings on their pages. Returns (chapter starts, part pages)."""
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Indian Economic Development", fontsize=28)
    toc = _page(doc)
    toc.insert_text((60, 70), "CONTENTS", fontsize=20)
    lengths = [7, 7, 7, 7]
    y, printed, plan = 110, 1, []
    for i, ((title, _), n) in enumerate(zip(CHAPTERS, lengths), 1):
        parts = [(f"{title.split()[0]} in Daily Practice", 1), ("Objective Questions", 3),
                 ("Self Assessment Test", 5)]
        toc.insert_text((60, y), f"Chapter {i}: {title}", fontsize=12)
        toc.insert_text((470, y), f"{printed}-{printed + n - 1}", fontsize=12)
        y += 20
        for name, k in parts:
            toc.insert_text((80, y), name, fontsize=10)
            toc.insert_text((470, y), str(printed + k), fontsize=10)
            y += 16
        plan.append((i, title, n, parts, printed))
        printed += n
    starts, inner = [], []
    for i, title, n, parts, first in plan:
        at = {k: name for name, k in parts}
        for k in range(n):
            page = _page(doc)
            if k == 0:
                starts.append(page.number + 1)
                page.insert_text((60, 110), title, fontsize=13)
                body(page, 150)
            elif k in at:
                inner.append(page.number + 1)
                page.insert_text((60, 90), at[k], fontsize=22)
                body(page, 130)
            else:
                body(page)
            chrome(page, "" if k == 0 else title, first + k)
    doc.save(str(path))
    doc.close()
    return starts, inner


def test_a_chapters_own_parts_on_the_contents_list_are_not_starts(tmp_path):
    """Entries listed under a chapter's page range, and titles the list repeats
    for every chapter, are the chapter's parts: never starts, never SURE."""
    pdf = tmp_path / "nested.pdf"
    starts, inner = _nested_contents_book(pdf)
    plan = analyze(pdf)
    assert_tiles(plan)
    assert _starts(plan) == starts
    assert not set(inner) & {s.start_page for s in plan.sections}


# ---------------------------------------------------------------------------
# 2. Parts: name under the label, one-word chapters, a misread page number

def _parts_book(path) -> dict:
    """Part A / Part B, each from printed page 1, with a divider page. The
    contents list prints 'PART-A' on one line and the Part's name on the next,
    page RANGES, a one-word chapter ('Ledger'), and in Part A a page number
    misread low (the third chapter listed at 2 instead of 12). Model papers at
    the end belong to no Part."""
    parts = [("PART-A", "ALPHA STUDIES", [("Basics of Trade", 6), ("Ledger", 6), ("Books of Account", 6)]),
             ("PART-B", "BETA STUDIES", [("Final Accounts", 6), ("Partnership Accounts", 6)])]
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Accountancy Made Easy", fontsize=28)
    toc = _page(doc)
    toc.insert_text((60, 90), "CONTENTS", fontsize=20)
    y = 140
    for label, name, chapters in parts:
        toc.insert_text((60, y), label, fontsize=12)
        toc.insert_text((60, y + 18), name, fontsize=12)
        y += 44
        printed = 1
        for title, n in chapters:
            shown = 2 if title == "Books of Account" else printed      # misread "12" as "2"
            toc.insert_text((80, y), title, fontsize=11)
            toc.insert_text((450, y), f"{shown}-{printed + n - 1}", fontsize=11)
            y += 22
            printed += n
        y += 10
    want = {}
    for label, name, chapters in parts:
        div = _page(doc)
        div.insert_text((150, 330), label, fontsize=30)
        div.insert_text((150, 380), name, fontsize=18)
        div_no = doc.page_count
        printed = 1
        for k, (title, n) in enumerate(chapters):
            for j in range(n):
                page = _page(doc)
                if j == 0:
                    page.insert_text((60, 110), title, fontsize=13)
                    body(page, 150)
                    chrome(page, "", printed)
                    want[title] = (div_no if k == 0 else doc.page_count,
                                   f"Part {label[-1]}: {name.title()}")
                else:
                    body(page)
                    chrome(page, title, printed)
                printed += 1
    for i in (1, 2):
        page = _page(doc)
        page.insert_text((60, 80), f"Model Question Paper {i}", fontsize=22)
        page.insert_text((60, 110), "Time Allowed: 3 hours        Maximum Marks: 80", fontsize=10)
        body(page, 140)
        want[f"Model Question Paper {i}"] = (page.number + 1, "")
        body(_page(doc), 80)
    doc.save(str(path))
    doc.close()
    return want


def test_parts_named_under_their_label_keep_their_own_numbering(tmp_path):
    """The line under 'PART-A' is the Part's name, not a heading that ends it;
    a one-word chapter with a page range is a contents line; a misread page
    number in Part A does not move the rest of Part A into Part B's numbering;
    papers after the last Part's chapters belong to no Part."""
    pdf = tmp_path / "parts.pdf"
    want = _parts_book(pdf)
    plan = analyze(pdf)
    assert_tiles(plan)
    got = {s.start_page: s.part for s in plan.sections if s.kind != SectionKind.FRONT_MATTER}
    for title, (page, part) in want.items():
        if title == "Books of Account":
            continue          # its own page number was misread: it may be missed, never mis-parted
        assert got.get(page) == part, (title, page, got.get(page), part)


def test_contents_line_repairs():
    assert _entry_line("Determination of Income 74 — 1 24").endswith("74 — 124")
    assert _entry_line("Indian Economy 1950-1990 29¯57").endswith("29-57")
    assert _entry_line("Project 1: Monopoly Market -P-II").endswith("P-11")
    assert _entry_line("Money and Banking 53 - 73").endswith("53 - 73")      # left alone


# ---------------------------------------------------------------------------
# 3. a chapter's contents entry does not move onto its neighbour's test page

def test_a_contents_entry_does_not_snap_onto_a_test_page(tmp_path):
    """The opener shows only a body-size title; just before it the previous
    chapter ends with a 'Self Evaluation Test' (time allowed / marks). The
    chapter starts on its opener, not on that test."""
    pdf = tmp_path / "snap.pdf"
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Economics Refresher", fontsize=28)
    toc = _page(doc)
    toc.insert_text((60, 90), "CONTENTS", fontsize=20)
    lengths = [6, 6, 6, 6]
    printed, y = 1, 140
    for (title, _), n in zip(CHAPTERS, lengths):
        toc.insert_text((60, y), title, fontsize=11)
        toc.insert_text((480, y), str(printed), fontsize=11)
        y += 24
        printed += n
    starts, tests, printed = [], [], 1
    for i, ((title, _), n) in enumerate(zip(CHAPTERS, lengths)):
        for k in range(n):
            page = _page(doc)
            if k == 0:
                starts.append(page.number + 1)
                page.insert_text((60, 110), title, fontsize=11)
                body(page, 150)
            elif k == n - 1 and i == 1:
                tests.append(page.number + 1)
                page.insert_text((60, 80), "SELF EVALUATION TEST", fontsize=16)
                page.insert_text((60, 105), "Time Allowed: 30 Minutes        Max. Marks: 20", fontsize=10)
                body(page, 140)
            else:
                body(page)
            chrome(page, "" if k == 0 else title, printed)
            printed += 1
    doc.save(str(pdf))
    doc.close()
    plan = analyze(pdf)
    assert_tiles(plan)
    assert _starts(plan) == starts


# ---------------------------------------------------------------------------
# 4. papers two pages apart under a section's running header

def test_a_counted_run_of_papers_two_pages_apart_is_kept(tmp_path):
    """'Sample Question Paper 1 ... 6 (for Practice)', one every other page,
    under the section's running header: each is a paper, though its own title
    line repeats like a running header."""
    pdf = tmp_path / "practice.pdf"
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Economics Question Bank", fontsize=28)
    printed = 1
    chapter_starts = []
    for title, n in CHAPTERS:
        for k in range(n + 6):
            page = _page(doc)
            if k == 0:
                chapter_starts.append(page.number + 1)
                page.insert_text((60, 90), f"CHAPTER {len(chapter_starts)}", fontsize=18)
                page.insert_text((60, 125), title, fontsize=24)
                body(page, 170)
            else:
                body(page)
            chrome(page, "" if k == 0 else title, printed)
            printed += 1
    papers = []
    for i in range(1, 7):
        for k in range(2):
            page = _page(doc)
            page.insert_text((60, 34), f"New Sample Question Papers 2021   {printed}", fontsize=9)
            if k == 0:
                papers.append(page.number + 1)
                page.insert_text((60, 75), f"Sample Question Paper {i} (for Practice)", fontsize=20)
                body(page, 110)
            else:
                body(page, 60)
            printed += 1
    doc.save(str(pdf))
    doc.close()
    plan = analyze(pdf)
    assert_tiles(plan)
    assert _starts(plan, SectionKind.SAMPLE_PAPER) == papers
    assert _starts(plan, SectionKind.CHAPTER) == chapter_starts


# ---------------------------------------------------------------------------
# 5. answers on their own page in small type; 6. numbered running headers;
# 7. a paper's name at body size inside an answer key

def _papers_book(path, *, answers_small=False, noisy_header=False, key_block=False) -> dict:
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Sample Papers in Accountancy", fontsize=28)
    where = {}
    junk = ["marks", "rnarks", "mark", "maiks"]
    dy = 25 if noisy_header else 0          # room for the header band
    for i in range(1, 5):
        page = _page(doc)
        where[("paper", i)] = page.number + 1
        page.insert_text((60, 80 + dy), f"Sample Question Paper - {i}", fontsize=22)
        page.insert_text((60, 110 + dy), "Time Allowed: 3 hours        Maximum Marks: 80", fontsize=10)
        body(page, 140 + dy)
        for _ in range(3):
            body(_page(doc), 90 + dy)
        page = _page(doc)
        if answers_small:
            where[("scheme", i)] = page.number + 1
            page.insert_text((60, 62), "Answers", fontsize=11)
            body(page, 90)
        else:
            body(page, 90 + dy)
        body(_page(doc), 90 + dy)
    if key_block:
        page = _page(doc)
        where["key"] = page.number + 1
        page.insert_text((60, 80), "ANSWER KEY", fontsize=20)
        body(page, 110)
        for i in range(1, 4):
            page = _page(doc)
            page.insert_text((60, 70), f"Sample Question Paper-{i}   18. (iv), (iii), (i), (ii) in Britain.",
                             fontsize=9)
            body(page, 90)
    if noisy_header:
        # a big running header with the page number in front on every even page,
        # read a little differently each time (as OCR does)
        for no in range(2, doc.page_count + 1):
            page = doc[no - 1]
            if no % 2:
                page.insert_text((60, 62), f"ACCOUNTANCY | CLASS 12 | Term 2   {no}", fontsize=11)
            else:
                page.insert_text((60, 62), f"{no} VIDYA {junk[no // 2 % 4]} Sample Question Papers", fontsize=14)
    doc.save(str(path))
    doc.close()
    return where


def test_answers_in_small_type_at_the_top_of_a_page_after_a_paper_start_a_scheme(tmp_path):
    pdf = tmp_path / "answers.pdf"
    where = _papers_book(pdf, answers_small=True)
    plan = analyze(pdf)
    assert_tiles(plan)
    assert _starts(plan, SectionKind.SAMPLE_PAPER) == [where[("paper", i)] for i in range(1, 5)]
    assert _starts(plan, SectionKind.MARKING_SCHEME) == [where[("scheme", i)] for i in range(1, 5)]


def test_a_numbered_running_header_in_large_type_is_not_a_paper(tmp_path):
    pdf = tmp_path / "header.pdf"
    where = _papers_book(pdf, noisy_header=True)
    plan = analyze(pdf)
    assert_tiles(plan)
    assert _starts(plan) == [where[("paper", i)] for i in range(1, 5)]


def test_a_papers_name_at_body_size_inside_an_answer_key_is_not_a_paper(tmp_path):
    pdf = tmp_path / "key.pdf"
    where = _papers_book(pdf, key_block=True)
    plan = analyze(pdf)
    assert_tiles(plan)
    assert _starts(plan) == [where[("paper", i)] for i in range(1, 5)] + [where["key"]]


# ---------------------------------------------------------------------------
# 8. a chapter's name over its own timed test; 9. a one-page chapter

def test_the_chapters_name_over_its_own_timed_test_is_not_a_new_chapter(tmp_path):
    pdf = tmp_path / "tests.pdf"
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Double Entry Book Keeping", fontsize=28)
    starts, tests, printed = [], [], 1
    for i, (title, n) in enumerate(CHAPTERS, 1):
        for k in range(n + 2):
            page = _page(doc)
            if k == 0:
                starts.append(page.number + 1)
                page.insert_text((60, 90), f"CHAPTER {i}", fontsize=18)
                page.insert_text((60, 125), title, fontsize=24)
                body(page, 170)
            elif k == n:
                tests.append(page.number + 1)
                page.insert_text((60, 70), f"Self Assessment Test {i}.1", fontsize=10)
                page.insert_text((60, 95), f"Chapter {i}: {title}", fontsize=15)
                page.insert_text((60, 115), "Time allowed : 1 hour        Maximum Marks : 25", fontsize=10)
                body(page, 140)
            else:
                body(page)
            chrome(page, "" if k == 0 else title, printed)
            printed += 1
    doc.save(str(pdf))
    doc.close()
    plan = analyze(pdf)
    assert_tiles(plan)
    assert _starts(plan) == starts


def test_a_one_page_chapter_next_to_the_next_chapter_keeps_both(tmp_path):
    """Contents entries map to two neighbouring pages and each page prints its
    entry's title: a one-page chapter, then the next chapter."""
    pdf = tmp_path / "onepage.pdf"
    chapters = [("Issue of Debentures", 6), ("Redemption of Debentures", 1), ("Financial Statements", 6),
                ("Cash Flow Statement", 5)]
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Accountancy Question Bank", fontsize=28)
    toc = _page(doc)
    toc.insert_text((60, 90), "CONTENTS", fontsize=20)
    printed, y = 1, 140
    for i, (title, n) in enumerate(chapters, 1):
        toc.insert_text((60, y), f"{i}. {title}", fontsize=11)
        toc.insert_text((480, y), str(printed), fontsize=11)
        y += 24
        printed += n
    starts, printed = [], 1
    for i, (title, n) in enumerate(chapters, 1):
        for k in range(n):
            page = _page(doc)
            if k == 0:
                starts.append(page.number + 1)
                page.insert_text((60, 100), str(i), fontsize=18)
                page.insert_text((60, 125), title, fontsize=15)
                body(page, 160)
            else:
                body(page)
            chrome(page, "" if k == 0 else title, printed)
            printed += 1
    doc.save(str(pdf))
    doc.close()
    plan = analyze(pdf)
    assert_tiles(plan)
    assert _starts(plan) == starts


# ---------------------------------------------------------------------------
# 10. a back part listed with an unreadable page number; its own contents list

def test_a_listed_project_is_placed_by_its_title_and_its_own_contents_is_not_front_matter(tmp_path):
    pdf = tmp_path / "project.pdf"
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Economics Refresher", fontsize=28)
    toc = _page(doc)
    toc.insert_text((60, 90), "CONTENTS", fontsize=20)
    printed, y = 1, 140
    for i, (title, n) in enumerate(CHAPTERS, 1):
        toc.insert_text((60, y), f"{i}. {title}", fontsize=11)
        toc.insert_text((480, y), str(printed), fontsize=11)
        y += 24
        printed += n
    toc.insert_text((60, y), "Project 1: Human Development Index - HDI", fontsize=11)
    toc.insert_text((480, y), "P-1", fontsize=11)
    starts, printed = [], 1
    for i, (title, n) in enumerate(CHAPTERS, 1):
        for k in range(n):
            page = _page(doc)
            if k == 0:
                starts.append(page.number + 1)
                page.insert_text((60, 110), f"{i}. {title}", fontsize=13)
                body(page, 150)
            else:
                body(page)
            chrome(page, "" if k == 0 else title, printed)
            printed += 1
    page = _page(doc)
    starts.append(page.number + 1)
    page.insert_text((60, 110), "Human Development Index", fontsize=26)
    page.insert_text((60, 220), "CONTENTS", fontsize=26)
    for j, line in enumerate(["Meaning and Origin", "Dimensions of the Index", "Conclusion"]):
        page.insert_text((80, 280 + 24 * j), line, fontsize=12)
    for k in range(4):
        page = _page(doc)
        body(page)
        chrome(page, "Project Work", None)
    doc.save(str(pdf))
    doc.close()
    plan = analyze(pdf)
    assert_tiles(plan)
    assert _starts(plan) == starts


# ---------------------------------------------------------------------------
# 11. scanned books: a picture divider, a picture title page of a back section

def _art(page, caption: str = "") -> None:
    """A full-page picture: dark bands all over (title artwork OCR cannot read)."""
    for k in range(0, int(H), 24):
        page.draw_rect(pymupdf.Rect(30, k, W - 30, k + 12), color=(0.15, 0.15, 0.15), fill=(0.15, 0.15, 0.15))
    if caption:
        page.draw_rect(pymupdf.Rect(40, H - 80, W - 40, H - 50), color=(1, 1, 1), fill=(1, 1, 1))
        page.insert_text((60, H - 60), caption, fontsize=8)


def test_scanned_picture_divider_and_picture_title_page(tmp_path):
    """A scanned book whose contents list gives page ranges for its chapters.
    Chapter 4 is preceded by a full-page picture (its Unit divider): the
    divider opens the chapter. After the last listed chapter a back section
    begins with a picture title page (no readable words, no header, no page
    number) followed by pages under its own running header: it is a start,
    to check, never sure."""
    _need_ocr()
    src = tmp_path / "plain.pdf"
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Indian Economic Development", fontsize=28)
    toc = _page(doc)
    toc.insert_text((60, 90), "CONTENTS", fontsize=22)
    lengths, printed, y = [6, 6, 6, 6], 1, 150
    for i, ((title, _), n) in enumerate(zip(CHAPTERS, lengths), 1):
        first = printed + (1 if i == 4 else 0)
        toc.insert_text((60, y), f"Chapter {i}: {title}", fontsize=13)
        toc.insert_text((440, y), f"{first}-{printed + n - 1}", fontsize=13)
        y += 30
        printed += n
    starts, printed = [], 1
    for i, ((title, _), n) in enumerate(zip(CHAPTERS, lengths), 1):
        for k in range(n):
            page = _page(doc)
            if i == 4 and k == 0:
                starts.append(page.number + 1)
                _art(page, "Whom God has so joined together, let no man put asunder.")
            elif k == 0 or (i == 4 and k == 1):
                if i != 4:
                    starts.append(page.number + 1)
                page.insert_text((60, 90), f"CHAPTER {i}", fontsize=20)
                page.insert_text((60, 130), title, fontsize=24)
                body(page, 170)
            else:
                body(page)
                chrome(page, f"{title} - Economics", printed)
            printed += 1
    page = _page(doc)
    back = page.number + 1
    _art(page)
    printed += 1
    for k in range(6):
        page = _page(doc)
        body(page, 80)
        chrome(page, "Preparing for Examinations", printed)
        printed += 1
    doc.save(str(src))
    doc.close()
    scan = tmp_path / "scan.pdf"
    _rasterize(src, scan)
    plan = analyze(scan)
    assert_tiles(plan)
    got = _starts(plan)
    assert got == starts + [back]
    last = next(s for s in plan.sections if s.start_page == back)
    assert last.certainty == Certainty.CHECK
    assert not any(s.certainty == Certainty.SURE and s.start_page not in starts for s in plan.sections
                   if s.kind != SectionKind.FRONT_MATTER)
