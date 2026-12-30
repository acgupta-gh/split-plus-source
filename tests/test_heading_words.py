"""More ways a book writes a part's heading (30 Dec 2026): brackets after it, "Short Question Answers", the
answers of some questions, and headings printed white on a dark or grey bar. Made-up pages only."""
from __future__ import annotations

import pymupdf
import pytest

from splitplus import ocr
from splitplus.models import Section, SectionKind
from splitplus.subsections import finder
from splitplus.subsections import pagelines as pgl
from splitplus.subsections.headings import match_heading
from splitplus.subsections.pagelines import Line, PageLines

try:
    HAVE_OCR = bool(ocr.engine_language())
except ocr.OcrUnavailable:
    HAVE_OCR = False


@pytest.mark.parametrize("text, short", [
    ("Very Short Question Answers (1 mark)", "Very Short Answer"),
    ("Short Question Answers (3-4 marks, 60-100 words)", "Short Answer"),
    ("LONG QUESTION ANSWERS", "Long Answer"),
    ("CBSE QUESTIONS", "Previous Years"),
    ("C.B.S.E. Board Questions", "Previous Years"),
    ("TEXTUAL QUESTIONS (Solved)", "NCERT"),
    ("4. NCERT Questions (With Hints to Answers", "NCERT"),
    ("GUIDELINES TO NCERT QUESTIONS", "NCERT"),
    ("SELF EVALUATION TEST", "Test"),
    ("SELF-PRACTICE QUESTIONS", "Exercises"),
    ("HOTS AND APPLICATION-BASED QUESTIONS", "HOTS"),
    ("Solutions for Practice Questions (Topic-1)", "Solutions"),
    ("ANSWERS OF COMPETENCY-BASED QUESTIONS", "Answers"),
    ("Hints to Selected Problems", "Solutions"),
    # as before
    ("Answers to Objective Questions", "Answers"),
    ("Case Study Based MCQs", "Case-Based"),
    ("Exercise", "Exercises"),
])
def test_a_heading_by_its_words(text, short):
    m = match_heading(text)
    assert m is not None and m.heading.short == short and m.sure


@pytest.mark.parametrize("text", [
    "Exercise (see page 12)", "Solutions to the Problem of unemployment", "Answers to the following questions",
    "Solution to Question 5", "Colt lr,rExcy Basro Quesrroxs", "Answer to this question is given below", "Solutions for a firm (with goodwill)"])
def test_a_sentence_is_not_a_heading(text):
    assert match_heading(text) is None


def _page(lines):
    return PageLines(1, "text", [Line(y, y + 0.015, 0.1, 0.5, t, 11.0, True, centred=True) for y, t in lines])


def test_the_answers_page_is_not_divided_by_the_questions_it_answers():
    """"Assertion Reason Questions" under "ANSWERS OF COMPETENCY-BASED QUESTIONS" are its answers."""
    s = Section(1, 4, SectionKind.CHAPTER, "Made Up")
    pages = {1: _page([(0.1, "Something of the text")]), 2: _page([(0.1, "Multiple Choice Questions")]),
             3: _page([(0.1, "ANSWERS OF COMPETENCY-BASED QUESTIONS"), (0.3, "Assertion Reason Questions"),
                       (0.5, "Statement Based Questions")]),
             4: _page([(0.1, "Assertion Reason Questions")])}
    got = [(x.start_page, x.short) for x in finder._parts_of(s, pages)]
    assert got == [(1, "Theory"), (2, "MCQs"), (4, "Assertion-Reason")], got


@pytest.mark.skipif(not HAVE_OCR, reason="Windows OCR is not here")
@pytest.mark.parametrize("bar, x0, x1", [(0.25, 60, 535), (0.6, 60, 535), (0.25, 170, 390)])
def test_a_heading_printed_white_on_a_bar(bar, x0, x1):
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    for i in range(30):
        page.insert_text((60, 120 + i * 22), "The firm pays a sum of money each year to the partners of it", fontsize=11)
    box = pymupdf.Rect(x0, 430, x1, 446)
    page.draw_rect(box + (0, -9, 0, 9), color=None, fill=(1, 1, 1))
    page.draw_rect(box, color=None, fill=(bar, bar, bar))
    page.insert_text((190, 442), "MULTIPLE CHOICE QUESTIONS", fontsize=11, fontname="hebo", color=(1, 1, 1))
    pix = page.get_pixmap(dpi=150)
    out = pymupdf.open()
    out.new_page(width=595, height=842).insert_image(pymupdf.Rect(0, 0, 595, 842), pixmap=pix)
    got = [ln for ln in pgl.read_page(out[0], 1).lines if ln.text and match_heading(ln.text)]
    assert [match_heading(ln.text).heading.short for ln in got] == ["MCQs"]
    assert abs(got[0].y0 - 430 / 842) < 0.02


@pytest.mark.parametrize("y, parts", [
    (0.125, ["Theory", "Competency-Based", "Exercises"]),                # straight under it: its first kind of question
    (0.40, ["Theory", "Competency-Based", "Case-Based", "Exercises"])])  # questions stand between: a part of its own
def test_case_based_straight_under_competency_based_is_inside_it(y, parts):
    s = Section(1, 4, SectionKind.CHAPTER, "Made Up")
    pages = {1: _page([(0.1, "Something of the text")]),
             2: _page([(0.1, "COMPETENCY BASED QUESTIONS"), (y, "Case based MCQs")]),
             4: _page([(0.1, "Exercises")])}
    assert [x.short for x in finder._parts_of(s, pages)] == parts
