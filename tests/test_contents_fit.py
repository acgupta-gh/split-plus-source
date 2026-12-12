"""A book the app has never seen, whose contents page prints every chapter's page range but
whose own pages give almost nothing to place them by (12 Dec 2026): each chapter's "c.1" is
readable once only, one of them is misread, and the running header on every left page names
the chapter, so every few pages looked like a new chapter (a real book came out in 40 pieces
for 11 chapters). Made-up statistics book ("JKL"), generated in tmp_path.

The whole contents list is fitted to the book at once; the chapters are then checked as a
plan: each number once, in order, none missing."""
from __future__ import annotations

import random

import numpy as np
import pymupdf
import pytest

import splitplus.engine as engine
from splitplus.engine import ranges
from splitplus.engine.evidence import _entry_line, fold, prints_title
from splitplus.engine.pages import Row
from splitplus.engine.polish import better_print
from splitplus.engine.text import roman_appendix
from splitplus.models import Certainty, ListedChapter, Section, SectionKind

W, H = 595, 842
CHAPTERS = [("Meaning of Statistics", 15), ("Collection of Data", 23), ("Organisation of Data", 19),
            ("Diagrams and Graphs", 26), ("Arithmetic Mean", 18), ("Median and Mode", 21), ("Correlation", 24)]
APPENDIX = [("Appendix I: Project Work", 5), ("Appendix II: Formulae", 4)]
FIRST = 3
MISREAD = 3        # this chapter's "3.1" is read as "3.15"
WORDS = ("data table value class item group series total range width count point line figure sample survey method "
         "source number size share rate index change month year city family income price output").split()


def layout() -> tuple[dict[int, tuple[str, int]], int]:
    """{first page: (name, pages)} and the page count; an odd-length chapter ends with a blank page."""
    out, p = {}, FIRST
    for t, n in [*CHAPTERS, *APPENDIX]:
        out[p] = (t, n)
        p += n + (n % 2)
    return out, p - 1


def _body(page, seed: str) -> None:
    rnd, y = random.Random(seed), 160
    while y < 770:
        line = " ".join(rnd.choice(WORDS) for _ in range(13))
        page.insert_text((60, y), line.capitalize(), fontsize=10, fontname="helv")
        y += 15


def make(path, *, contents_as_picture=False) -> None:
    doc = pymupdf.open()
    doc.new_page(width=W, height=H).insert_text((130, 300), "STATISTICS FOR CLASS XI", fontsize=26, fontname="hebo")
    lines = [(f"{c}. {t}", f"{c}.1 - {c}.{n}") for c, (t, n) in enumerate(CHAPTERS, 1)]
    lines += [(t, f"A.{1 if i == 0 else 6} - A.{5 if i == 0 else 9}") for i, (t, _) in enumerate(APPENDIX)]

    def contents(page, garble: bool) -> None:
        page.insert_text((230, 80), "CONTENTS" if not garble else "C0NT3 N1S", fontsize=20, fontname="hebo")
        for i, (name, pages) in enumerate(lines):
            if garble:
                name, pages = "".join(random.Random(i).choice("xqzjv~|") for _ in name), "~;"
            page.insert_text((70, 130 + 30 * i), name, fontsize=13, fontname="helv")
            page.insert_text((430, 130 + 30 * i), pages, fontsize=13, fontname="helv")

    page = doc.new_page(width=W, height=H)
    if contents_as_picture:      # the print is right; the scan's hidden text under it is rubbish
        shot = pymupdf.open()
        contents(shot.new_page(width=W, height=H), False)
        page.insert_image(page.rect, pixmap=shot[0].get_pixmap(dpi=200))
        tw = pymupdf.TextWriter(page.rect)
        for i in range(len(lines)):
            tw.append((70, 130 + 30 * i), "".join(random.Random(i).choice("xqzjv~|") for _ in range(18)), fontsize=13)
        tw.write_text(page, render_mode=3)
    else:
        contents(page, False)
    for c, (title, n) in enumerate([*CHAPTERS, *APPENDIX], 1):
        chapter = c <= len(CHAPTERS)
        for k in range(1, n + 1):
            page = doc.new_page(width=W, height=H)
            if k == 1:
                if chapter:
                    page.insert_text((60, 70), f"CHAPTER {c}", fontsize=14, fontname="hebo")
                page.insert_text((60, 120), title, fontsize=24, fontname="hebo")
                if chapter:
                    page.insert_text((290, 815), f"{c}.{15 if c == MISREAD else 1}", fontsize=9, fontname="helv")
            elif chapter and k % 4 == 0:      # the header reads a little differently each time
                mark = "oO*~"[(k // 4) % 4]
                page.insert_text((60, 60), f"Chapter {c} {mark} {title}", fontsize=15, fontname="hebo")
            _body(page, f"{c}-{k}")
        if n % 2:
            doc.new_page(width=W, height=H)
    doc.save(path)


def _check(plan) -> None:
    starts, n = layout()
    assert plan.page_count == n
    got = {s.start_page: s for s in plan.sections if s.kind != SectionKind.FRONT_MATTER}
    assert sorted(got) == sorted(starts)
    first = list(starts)
    for c, p in enumerate(first[:len(CHAPTERS)], 1):
        assert got[p].number == str(c) and fold(CHAPTERS[c - 1][0]) in fold(got[p].title)
        assert got[p].certainty == Certainty.SURE, (p, got[p].why)
    assert all(got[p].kind == SectionKind.APPENDIX for p in first[len(CHAPTERS):])
    assert plan.mismatch == ""
    assert [c.page for c in plan.listed] == first


@pytest.fixture(scope="module")
def book(tmp_path_factory):
    p = tmp_path_factory.mktemp("jkl") / "JKL.pdf"
    make(p)
    return engine.analyze(p)


def test_every_listed_chapter_starts_once_on_its_own_page(book):
    _check(book)


def test_a_contents_page_with_scrambled_text_is_read_from_its_picture(tmp_path):
    p = tmp_path / "JKL.pdf"
    make(p, contents_as_picture=True)
    _check(engine.analyze(p))


# ---------------------------------------------------------------- the plan as a whole

def _sec(a, b, number="", title="", kind=SectionKind.CHAPTER):
    return Section(a, b, kind, title or f"Name {number}", number=number, certainty=Certainty.SURE)


LISTED = [ListedChapter("1", "Name one", "1.1 - 1.10", 3, 10), ListedChapter("2", "Name two", "2.1 - 2.10", 13, 10),
          ListedChapter("3", "Name three", "3.1 - 3.10", 23, 10)]
WHOLE = [_sec(1, 2, kind=SectionKind.FRONT_MATTER), _sec(3, 12, "1", "Name one"), _sec(13, 22, "2", "Name two"),
         _sec(23, 32, "3", "Name three")]


def test_a_plan_that_holds_together_says_nothing():
    assert ranges.check_plan(WHOLE, LISTED) == ""
    assert ranges.check_plan(WHOLE, []) == ""


def test_what_does_not_add_up_is_said():
    twice = [*WHOLE[:3], _sec(18, 22, "2", "Name two"), WHOLE[3]]
    assert "2" in ranges.check_plan(twice, LISTED)
    missing = [WHOLE[0], WHOLE[1], _sec(13, 32, "2", "Name two")]
    assert "Name three" in ranges.check_plan(missing, LISTED) or "3" in ranges.check_plan(missing, LISTED)
    turned = [WHOLE[0], _sec(3, 12, "2", "Name two"), _sec(13, 22, "1", "Name one"), WHOLE[3]]
    assert ranges.check_plan(turned, LISTED)


def test_good_books_are_not_called_wrong():
    """12 Dec 2026, key books whose every start is right and the bar still showed."""
    answers = [*WHOLE, _sec(33, 36, "1", "Answers to Exercises")]            # a back section's stray number
    assert ranges.check_plan(answers, LISTED) == ""
    again = [*WHOLE, _sec(33, 36, "1", "Name one")]                          # the same name: chapter 1 twice
    assert "Chapter 1 starts 2 times" in ranges.check_plan(again, LISTED)
    solved = [*WHOLE[:2], _sec(8, 12, title="Solutions", kind=SectionKind.MARKING_SCHEME), *WHOLE[2:]]
    assert ranges.check_plan(solved, LISTED) == ""                           # a paper's solutions do not cut it
    volume = [*LISTED, ListedChapter("4", "Name four", "4.1 - 4.30", None, 30)]
    assert ranges.check_plan(WHOLE, volume) == ""                            # volume 1: chapter 4 is in the next file
    longer = [*WHOLE[:3], _sec(23, 62, "3", "Name three")]                   # here its pages ARE in this file
    assert "4" in ranges.check_plan(longer, volume)


def test_numbers_that_start_again_in_each_unit_are_no_fault():
    """No contents list to hold the plan to: a book numbered afresh in every Part is left alone."""
    parts = []
    for part in ("Part A", "Part B"):
        for c in "123":
            s = _sec(len(parts) * 10 + 1, len(parts) * 10 + 10, c, f"{part} name {c}")
            s.part = part
            parts.append(s)
    assert ranges.check_plan(parts, []) == ""


# ---------------------------------------------------------------- pieces

def test_the_best_chain_keeps_the_order_and_the_lengths():
    score = np.zeros((3, 41))
    score[0, 3] = 2.0
    score[1, 30] = 1.0                # a lone, wrong sign for the second one
    score[2, 23] = 2.0
    costs = [ranges._gap_cost(10, True, 40), ranges._gap_cost(10, True, 40)]
    assert ranges._best_chain(score, costs, 1) == [3, 13, 23]


def test_a_title_over_two_lines_is_seen():
    def row(text, y):
        return Row(text, text, text.replace(" ", ""), 20.0, y, 0.1, 0.6)
    rows = [row("Measures of", 0.1), row("Central Tendency", 0.14)]
    assert prints_title(rows, fold("Measures of Central Tendency"))
    assert not prints_title(rows, fold("Index Numbers"))


def test_a_range_whose_dash_was_not_read():
    assert _entry_line("4. Diagrams and Graphs  4.1  4.26").endswith("4.1 - 4.26")
    assert _entry_line("4. Diagrams and Graphs  4.1  5.26").endswith("4.1  5.26")      # not one chapter's pages
    assert _entry_line("4. Table 4.3  4.26").endswith("4.3  4.26")


def test_appendix_numbers_read_as_letters():
    assert roman_appendix("Appendix ll: Answers") == "Appendix II: Answers"
    assert roman_appendix("Appendix lll") == "Appendix III"
    for keep in ("Appendix 1: Tables", "Appendix 11: Tables", "Appendix: Tables", "Appendix law"):
        assert roman_appendix(keep) == keep


def test_the_openers_big_print_spells_the_name_better_than_the_list():
    assert better_print("Retirement/Death ofa Partner", "Retirement/Death of a Partner")
    assert better_print("Dissolution Of a partnership Finn", "Dissolution of a Partnership Firm")
    assert not better_print("Tools of Analysis: Comparative Statements", "Tools of Analysis Comparative Statements")
    assert not better_print("Organisation of Data", "Presentation of Data")


def _entries(*lines):
    return [{"title": t, "series": s, "num": n, "page": 2} for t, s, n in lines]


def test_a_whole_list_with_lettered_papers_first_is_not_read_again():
    papers = _entries(("Sample Paper 1", "a", "3"), ("Sample Paper 2", "a", "16"))
    chapters = _entries(("1. One", "", "3"), ("2. Two", "", "24"), ("3. Three", "", "46"))
    assert ranges._whole_list(papers + chapters)
    assert not ranges._whole_list(papers + chapters[:1] + chapters[2:])          # chapter 2 is missing
    assert not ranges._whole_list(papers + [chapters[0], {**chapters[1], "num": "90"}, chapters[2]])


def test_a_lettered_entry_that_starts_at_its_seventh_page_does_not_follow_at_once():
    a = ranges.Item({"series": "", "num": "10.1", "last": 21}, 10, "x", 1, 21)
    late = ranges.Item({"series": "a", "num": "7", "last": 10}, None, "y", 7, None)
    first = ranges.Item({"series": "a", "num": "1", "last": 10}, None, "y", 1, None)
    assert ranges._gap(a, late) == (None, False) and ranges._gap(a, first)[0] == 21
