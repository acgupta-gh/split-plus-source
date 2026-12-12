"""Fewer false parts inside a chapter (12 Dec 2026): a 590-page textbook gave 187
guessed parts for 19 chapters. Running headers, the topics list on an opening page, short
exercises in the middle of the theory, question types inside "Objective Questions" and the
headings an answer key repeats are not parts. Wording and layout as read on real scans;
the pages are made here."""
from __future__ import annotations

import pytest

from splitplus.models import Certainty, Section, SectionKind, SubKind, SubSection
from splitplus.subsections import finder, match_heading
from splitplus.subsections.pagelines import Line, PageLines


@pytest.mark.parametrize("line", [
    "Chapter3 ) Demand 3.25",                    # a running header: not "Chapter Test"
    "ChapterT > Revenue 7.2s",
    "CHAPTER6: COST",
    "lmportant Questions",                       # not "Practice Questions"
    "Practicals on PPF",
    "CHAPTER Trial Balance",                     # not "Chapter at a Glance"
    "asset in real sense.",                      # not "Assertion Reason"
    "SUBJECTIVE  TYPE  QUESTIONS",               # not "Objective"
    "Scan for HOTS and Very Short Answer Type Questions",      # the line beside a QR code
    "~~~~I Scan for Very Short Answer Type Questions",
])
def test_lines_that_are_not_a_part(line):
    assert match_heading(line) is None


@pytest.mark.parametrize("line, title", [
    ("Revision Test Paper - 1", "Chapter Test"),
    ("HOTS: HIGHER ORDER THINKING SKltts QUESTIONS", "HOTS Questions"),
    ("Very Short AnswerType Questions (VSAQs)", "Very Short Answer Questions"),
    ("Multiple Choice Questions IMCQs)", "Multiple Choice Questions"),
    ("C:MULTIPLE CHOICE QUESTIONS (MCQs)~", "Multiple Choice Questions"),
    ("Statement Based Questions (SBQsl", "Statement Based Questions"),
    ("C: ASSERTION-REASON BASED MCQs.~ .", "Assertion-Reason Questions"),
    ("1.10 SOLVED PRACTICALS", "Solved Problems"),
    ("OBJECTIVE  TYPE  QUESTIONS (1 mark each)", "Objective Type Questions"),
    ("Short Answer Type", "Short Answer Questions"),
    ("PREVIOUS YEARS\u2019 EXAMINATION QUESTIONS", "Previous Years' Questions"),
])
def test_well_read_headings_are_not_asked_about(line, title):
    m = match_heading(line)
    assert m is not None and m.heading.title == title and m.sure


def _page(no: int, *lines: tuple[float, str]) -> PageLines:
    rows = [Line(y0=0.02, y1=0.035, x0=0.1, x1=0.5, text=f"Chapter 9 > Supply 9.{no}", centred=True)]
    rows += [Line(y0=y, y1=y + 0.02, x0=0.1, x1=0.6, text=t, size=14, bold=True, centred=True) for y, t in lines]
    rows += [Line(y0=0.9, y1=0.915, x0=0.1, x1=0.9, text="goods are sold in the market at a price")]
    return PageLines(page=no, method="text", lines=rows)


KEY = "1. (a) 2. (c) 3. (d) 4. (b) 5. (a) 6. (c)"

CHAPTER = {
    1: _page(1, (0.1, "Supply"), (0.3, "9.1 Introduction"), (0.33, "9.2 Supply Schedule"), (0.36, "9.3 Supply Curve"),
             (0.39, "9.4 Solved Practicals"), (0.5, "9.1 INTRODUCTION")),
    2: _page(2, (0.3, "Test Yourself"), (0.6, "9.2 SUPPLY SCHEDULE")),
    3: _page(3, (0.4, "9.3 SUPPLY CURVE")),
    4: _page(4, (0.1, "9.4 SOLVED PRACTICALS")),
    5: _page(5, (0.2, "Revision of Key Points")),
    6: _page(6, (0.1, "OBJECTIVE QUESTIONS"), (0.15, "Fill in the Blanks"), (0.6, "Matching Type Questions")),
    7: _page(7, (0.1, "Multiple Choice Questions (MCQs)"), (0.6, "Assertion Reason Questions (ARQs)")),
    8: _page(8, (0.1, "Very Short Answer Type Questions (VSAQs)")),
    9: _page(9, (0.1, "REVISION EXERCISE"), (0.15, "Short Answer Type Questions"), (0.6, "Long Answer Type Questions")),
    10: _page(10, (0.1, "Multiple Choice Questions (MCQs)"), (0.15, KEY), (0.4, "Assertion Reason Questions (ARQs)")),
    11: _page(11, (0.2, "Revision Test Paper - 1")),
}


def _parts(pages=CHAPTER, number="9"):
    s = Section(1, len(pages), SectionKind.CHAPTER, "Supply", number)
    return finder._parts_of(s, pages)


def test_a_chapter_keeps_its_real_parts_only():
    assert [(x.start_page, x.title) for x in _parts()] == [
        (1, "Theory"), (4, "Solved Problems"), (5, "Chapter at a Glance"), (6, "Objective Type Questions"),
        (8, "Very Short Answer Questions"), (9, "Exercises"), (10, "Answers"), (11, "Chapter Test")]
    assert all(x.certainty == Certainty.SURE for x in _parts())


def test_without_a_chapter_number_nothing_is_guessed_from_topic_numbers():
    titles = [(x.start_page, x.title) for x in _parts(number="")]
    assert (2, "Exercises") in titles          # the test inside the theory cannot be told apart


def test_repeated_heading_without_an_answer_key_is_a_real_part_again():
    pages = dict(CHAPTER)
    pages[10] = _page(10, (0.1, "Multiple Choice Questions (MCQs)"), (0.5, "1. Which good is scarce?"))
    assert (10, "Multiple Choice Questions") in [(x.start_page, x.title) for x in _parts(pages)]


def test_one_heading_at_the_top_is_the_whole_chapter_not_a_part():
    s = Section(1, 4, SectionKind.CHAPTER, "Project Work", "")
    pages = {p: _page(p, (0.1, "PROJECT WORK")) for p in range(1, 5)}
    assert finder._parts_of(s, pages) == []


def test_question_types_stay_parts_where_no_heading_holds_them():
    pages = {1: _page(1, (0.1, "Supply")), 2: _page(2, (0.1, "Multiple Choice Questions")),
             3: _page(3, (0.1, "Assertion Reason Questions")), 4: _page(4, (0.1, "Short Answer Type Questions")),
             5: _page(5, (0.1, "Long Answer Type Questions"))}
    assert [x.title for x in _parts(pages)] == ["Theory", "Multiple Choice Questions", "Assertion-Reason Questions",
                                                "Short Answer Questions", "Long Answer Questions"]


def test_turned_pages_follow_the_same_rules():
    from splitplus.models import BookPlan
    from splitplus.ui import turnedparts
    s = Section(1, 11, SectionKind.CHAPTER, "Supply", "9", subsections=_parts())
    before = [(x.start_page, x.title) for x in s.subsections]
    plan = BookPlan("x.pdf", "fp", 11, sections=[s])
    turnedparts.merge(plan, {7: CHAPTER[7]})           # read again alone: still inside "Objective Questions"
    assert [(x.start_page, x.title) for x in s.subsections] == before


def test_inside_part_needs_the_holder_just_before():
    obj = SubSection(1, 0, SubKind.OBJECTIVE, "Objective Type Questions")
    case = SubSection(2, 0, SubKind.CASE_STUDY, "Case Based Questions")
    mcq = SubSection(3, 0, SubKind.OBJECTIVE, "Multiple Choice Questions")
    assert finder.inside_part([obj], mcq) and not finder.inside_part([obj, case], mcq)
    assert not finder.inside_part([obj], case) and not finder.inside_part([], mcq)


def test_the_topics_list_on_the_opening_page_is_not_the_parts_themselves():
    pages = {1: _page(1, (0.1, "Supply"), (0.3, "9.1 Introduction"), (0.33, "9.2 Supply Schedule"),
                      (0.36, "9.3 Supply Curve"), (0.39, "9.4 Solved Practicals")),
             2: _page(2), 3: _page(3, (0.2, "Revision of Key Points"))}
    assert [(x.start_page, x.title) for x in _parts(pages)] == [(1, "Theory"), (3, "Chapter at a Glance")]


def test_a_closing_numbered_topic_does_not_remove_the_parts_before_it():
    """Review, 12 Dec 2026: "9.4 GLOSSARY OF TERMS" on the last page removed every part."""
    pages = {1: _page(1, (0.1, "Supply"), (0.3, "9.1 INTRODUCTION")), 2: _page(2, (0.2, "9.2 SUPPLY SCHEDULE")),
             3: _page(3, (0.2, "9.3 SUPPLY CURVE")), 4: _page(4, (0.1, "MULTIPLE CHOICE QUESTIONS")),
             5: _page(5, (0.1, "SHORT ANSWER QUESTIONS")), 6: _page(6, (0.1, "LONG ANSWER QUESTIONS")),
             7: _page(7, (0.5, "9.4 GLOSSARY OF TERMS"))}
    want = ["Theory", "Multiple Choice Questions", "Short Answer Questions", "Long Answer Questions"]
    assert [x.title for x in _parts(pages)] == want
    pages[8] = _page(8, (0.2, "9.5 FURTHER READING"))       # two closing topics: still the parts
    assert [x.title for x in _parts(pages)][:4] == want


def test_mcqs_after_the_answers_in_the_middle_are_not_lost():
    pages = {1: _page(1, (0.1, "Supply")), 2: _page(2), 3: _page(3, (0.1, "SHORT ANSWER QUESTIONS")),
             4: _page(4, (0.3, "ANSWERS")), 5: _page(5, (0.1, "MULTIPLE CHOICE QUESTIONS")),
             6: _page(6, (0.1, "LONG ANSWER QUESTIONS"))}
    assert (5, "Multiple Choice Questions") in [(x.start_page, x.title) for x in _parts(pages)]
    del pages[6]
    assert [x.title for x in _parts(pages)][-1] == "Multiple Choice Questions"


def test_one_numbered_topic_after_a_lone_heading_is_a_closing_page():
    pages = {1: _page(1, (0.1, "Supply"), (0.3, "9.1 INTRODUCTION")), 2: _page(2, (0.2, "9.2 SUPPLY SCHEDULE")),
             3: _page(3, (0.2, "9.3 SUPPLY CURVE")), 4: _page(4, (0.1, "MULTIPLE CHOICE QUESTIONS")),
             5: _page(5, (0.5, "9.4 GLOSSARY OF TERMS"))}
    assert [x.title for x in _parts(pages)] == ["Theory", "Multiple Choice Questions"]
