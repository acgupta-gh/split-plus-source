"""Sub-sections inside chapters and part-page chapter starts, on generated
books: one with a text layer, one with pictures only (Windows OCR)."""
from __future__ import annotations

import copy

import pytest

import _books
from splitplus import ocr
from splitplus.fingerprint import fingerprint
from splitplus.models import BookPlan, Certainty, Section, SectionKind, SubKind
from splitplus.subsections import CANCEL_NOTE, find_subsections, match_heading, scan_subsections

try:
    ocr.engine_language()
    HAVE_OCR = True
except ocr.OcrUnavailable:  # pragma: no cover - depends on the PC
    HAVE_OCR = False


def plan_for(pdf):
    return BookPlan(str(pdf), fingerprint(pdf), _books.PAGES, sections=[
        Section(1, 5, SectionKind.CHAPTER, "Motion and its Laws", "1"),
        Section(6, _books.PAGES, SectionKind.CHAPTER, "Force and Pressure", "2"),
    ])


@pytest.fixture(scope="module")
def books(tmp_path_factory):
    d = tmp_path_factory.mktemp("subs")
    text = _books.make_text_book(d / "text.pdf")
    pic = _books.make_picture_book(d / "pictures.pdf", text)
    return text, pic


def _check_found(plan: BookPlan, tol: float):
    assert plan.check() == []
    ch1, ch2 = plan.sections
    # chapter 2 begins half-way down page 6: chapter 1 now ends there
    assert ch1.end_page == 6 and ch2.start_page == 6
    assert abs(ch2.start_y - _books.CH2_CUT) < tol and ch1.end_y == ch2.start_y
    for n, ch in ((1, ch1), (2, ch2)):
        got = [(s.start_page, s.kind.value, s.title) for s in ch.subsections]
        assert got == _books.EXPECTED[n], f"chapter {n}: {got}"
        assert all(s.certainty == Certainty.SURE for s in ch.subsections)
    mcq = ch1.subsections[1]
    assert mcq.short == "MCQs" and 0.40 < mcq.start_y < 0.52    # heading at 430/842, cut just above it
    assert ch1.subsections[2].start_y == 0.0                     # heading at the top of page 4
    assert ch2.subsections[0].start_y == ch2.start_y             # the lead part starts with the chapter


def test_text_layer_book(books):
    text, _ = books
    plan = plan_for(text)
    before = copy.deepcopy(plan)
    scan = scan_subsections(text, plan)
    assert plan == before, "the plan passed in is never changed"
    assert scan.pages_ocr == 0 and not scan.cancelled
    _check_found(scan.plan, 0.03)


@pytest.mark.skipif(not HAVE_OCR, reason="Windows OCR unavailable")
def test_picture_only_book(books):
    _, pic = books
    progress = []
    plan = find_subsections(pic, plan_for(pic), progress=lambda f, t: progress.append(f))
    _check_found(plan, 0.04)
    assert progress and progress[-1] == 1.0 and progress == sorted(progress)


def test_cancel_returns_plan_unchanged_with_note(books):
    text, _ = books
    plan = plan_for(text)
    scan = scan_subsections(text, plan, cancel=lambda: True)
    assert scan.cancelled
    assert [s.subsections for s in scan.plan.sections] == [[], []]
    assert scan.plan.sections == plan.sections
    assert CANCEL_NOTE in scan.plan.notes


def test_left_out_chapter_not_read_and_doubtful_heading_needs_you(books, tmp_path):
    text, _ = books
    plan = plan_for(text)
    plan.sections[0].included = False
    out = find_subsections(text, plan)
    assert out.sections[0].subsections == []
    assert [s.title for s in out.sections[1].subsections][-1] == "Long Answer Questions"


@pytest.mark.parametrize("line, title", [
    ("MULTIPLE- CHOICE Q0ESTIONS WL", "Multiple Choice Questions"),
    ("f ASSERTION-REASON QUESTIONS WL", "Assertion-Reason Questions"),
    ("VERY SHORT ANSWER TYPE QUESTIONS", "Very Short Answer Questions"),
    ("SHORT ANSWER TYPE&OUESTIONS", "Short Answer Questions"),
    ("Long Answer Type Questions", "Long Answer Questions"),
    ("Case Based Integrated Questions", "Case Based Questions"),
    ("NCERT Textbook Questions", "NCERT Questions"),
    ("Hints & Solutions", "Hints & Solutions"),
    ("Previous Years' Questions", "Previous Years' Questions"),
    ("Practical Exercises", "Practical Exercises"),
    ("Chapter at a Glance", "Chapter at a Glance"),
    ("PROJECT WORK", "Project Work"),
    ("ANSWERS", "Answers"),
])
def test_heading_wording(line, title):
    m = match_heading(line)
    assert m is not None and m.heading.title == title


@pytest.mark.parametrize("line", [
    "Q.7. When should revenue be recognised?",
    "Short answer questions carry three marks each and must be answered briefly.",
    "The accounting equation shows that assets equal liabilities plus capital.",
    "Ans. Source document.",
    "(34)",
])
def test_sentences_are_not_headings(line):
    assert match_heading(line) is None


def test_kinds_cover_the_approved_list():
    from splitplus.subsections import HEADINGS
    kinds = {h.kind for h in HEADINGS}
    assert kinds == set(SubKind)


def _two_chapters_with_heading_at(y: float, above: int):
    from splitplus.subsections.finder import _refine_starts
    from splitplus.subsections.pagelines import Line, PageLines
    plan = BookPlan("x.pdf", "fp", 4, sections=[Section(1, 2, SectionKind.CHAPTER, "Ledger", "9"),
                                                 Section(3, 4, SectionKind.CHAPTER, "Journal", "8")])
    lines = [Line(y0=y - 0.06 - 0.025 * k, y1=y - 0.045 - 0.025 * k, x0=0.1, x1=0.9, text=f"faint words {k}")
             for k in range(above)]
    head = Line(y0=y, y1=y + 0.04, x0=0.1, x1=0.6, text="CHAPTER 8 Journal", big=True)
    _refine_starts(plan, {3: PageLines(page=3, method="ocr", lines=lines + [head])})
    return plan.sections[1]


def test_doubtful_cut_near_the_top_is_a_whole_page_start():
    # DEF p141 (8 Dec 2026): two faint lines at the very top (print showing
    # through) above CHAPTER 8: no cut and no question about it
    s = _two_chapters_with_heading_at(0.16, above=2)
    assert s.start_y == 0.0 and s.certainty == Certainty.SURE and "cut" not in s.why
    # lower down the same doubt is still a real cut, asked about
    s = _two_chapters_with_heading_at(0.45, above=2)
    assert s.start_y > 0.3 and s.certainty == Certainty.CHECK and "check the cut" in s.why


def test_cut_above_heading_never_runs_through_the_line_before():
    # 11 pt body on 13 pt spacing: the last body line's box ends just BELOW the
    # heading's top (boxes overlap). The cut must fall between the two lines,
    # not through the body line (review, 6 Dec 2026: the line was lost from both files).
    from splitplus.subsections.finder import _cut_above
    from splitplus.subsections.pagelines import Line, PageLines
    body = [Line(y0=0.10 + 0.02 * k, y1=0.10 + 0.02 * k + 0.0215, x0=0.1, x1=0.9, text=f"Body line {k}")
            for k in range(10)]
    last = body[-1]
    heading = Line(y0=last.y1 - 0.0010, y1=last.y1 + 0.02, x0=0.1, x1=0.9, text="MULTIPLE CHOICE QUESTIONS",
                   bold=True)
    pl = PageLines(page=1, method="text", lines=body + [heading])
    cut = _cut_above(pl, heading)
    letters_end = last.y1 - 0.25 * (last.y1 - last.y0)   # below this: descenders and padding only
    assert cut > letters_end, f"cut {cut} runs through the letters of the line before the heading"
    assert cut < (heading.y0 + heading.y1) / 2, "cut runs through the heading"   # may sit inside the box overlap
