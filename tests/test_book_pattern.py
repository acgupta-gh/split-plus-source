"""Parts that are none, and parts unlike the rest of the book (1 Jan 2027, his "Fix + pattern check").

Volume 2 of a book printed what volume 1 did, a little otherwise: the caption beside a QR code took two lines
and its second line became a part; "PART B" stood a hair higher on its page and was not seen; a box "Points to
Remember" in the middle of the theory cut it in two. All three were said to be sure. Made-up pages only."""
from __future__ import annotations

import copy

import pytest

from splitplus.models import BookPlan, Certainty, Section, SectionKind, SubKind, SubSection
from splitplus.subsections import finder, headings, partnames
from splitplus.subsections.pagelines import Line, PageLines
from splitplus.ui import needs, turnedparts

SURE, CHECK = Certainty.SURE, Certainty.CHECK


def ln(y, text, x0=0.1, x1=0.5, h=0.028, **kw):
    return Line(y, y + h, x0, x1, text, 12, **{"big": True, **kw})


def page(n, *lines):
    return PageLines(n, "text", list(lines))


def chapter(last=9, number="8"):
    return Section(1, last, SectionKind.CHAPTER, "Made Up", number)


def shorts(s, pages):
    return [(x.start_page, x.short) for x in finder._parts_of(s, pages)]


# ---------------------------------------------------------------- the caption beside a QR code
def _caption(*lines):
    return {1: page(1, ln(0.1, "Something of the text")), 2: page(2, ln(0.2, "EXERCISE")), 5: page(5, *lines)}


def test_the_second_line_of_a_qr_caption_is_no_part():
    pages = _caption(ln(0.690, "Scan for Additional Practical Problems and", 0.22, 0.76), ln(0.715, "Missing Value Questions", 0.22, 0.53),
                     ln(0.771, "Scan for Key Terms and Chapter Summary", 0.22, 0.75))
    assert shorts(chapter(), pages) == [(1, "Theory"), (2, "Exercises")]


def test_the_third_line_of_a_qr_caption_is_no_part():
    pages = _caption(ln(0.690, "Scan for Additional Practical Problems,", 0.22, 0.76), ln(0.717, "Assertion-Reason Questions", 0.22, 0.60),
                     ln(0.744, "Missing Value Questions", 0.22, 0.53))
    assert shorts(chapter(), pages) == [(1, "Theory"), (2, "Exercises")]


@pytest.mark.parametrize("below", [
    ln(0.76, "Missing Value Questions", 0.22, 0.53),        # white between the two: a heading of its own
    ln(0.716, "Missing Value Questions", 0.05, 0.40),       # begins left of the caption
    ln(0.716, "Missing Value Questions", 0.22, 0.95),       # wider than the caption
    ln(0.716, "Missing Value Questions", 0.22, 0.53, h=0.05)])   # much bigger letters
def test_a_heading_after_a_qr_caption_stays_a_part(below):
    pages = _caption(ln(0.690, "Scan for Additional Practical Problems", 0.22, 0.76), below)
    assert (5, "Missing Value") in shorts(chapter(), pages)


def test_a_heading_close_under_an_ordinary_line_stays_a_part():
    """A rule for every line close under another would have lost two real parts of volume 1."""
    pages = _caption(ln(0.690, "Solution: (c) 36,000.", 0.22, 0.76), ln(0.715, "Missing Value Questions", 0.22, 0.53))
    assert (5, "Missing Value") in shorts(chapter(), pages)


# ---------------------------------------------------------------- "PART B" at the very top of its page
def _past(y, **kw):
    return {1: page(1, ln(0.23, "PART A: ACCOUNTING THEORY", 0.26, 0.74, centred=True), ln(0.32, "MULTIPLE CHOICE QUESTIONS (MCQs)")),
            3: page(3, ln(0.31, "MULTIPLE CHOICE QUESTIONS (MCQs)")),
            5: page(5, ln(y, "PART B: PRACTICAL PROBLEMS", 0.25, 0.74, **{"centred": True, **kw})), 7: page(7, ln(0.6, "Case Study Based Questions"))}


@pytest.mark.parametrize("y", [0.05, 0.066, 0.084])
def test_part_b_high_on_its_page_is_seen(y):
    assert shorts(chapter(number=""), _past(y)) == [(1, "Part A"), (5, "Part B")]


@pytest.mark.parametrize("y, kw", [(0.02, {}), (0.066, {"big": False}), (0.066, {"centred": False})])
def test_a_running_head_is_no_part_b(y, kw):
    assert (5, "Part B") not in shorts(chapter(number=""), _past(y, **kw))


# ---------------------------------------------------------------- "Points to Remember" in the middle of the theory
def _box(*after, before=(43,)):
    pages = {1: page(1, ln(0.1, "Something of the text")), 9: page(9, ln(0.1, "EXERCISE"))}
    pages[2] = page(2, *[ln(0.1 + i * 0.2, f"Illustration {k}.") for i, k in enumerate(before)])
    pages[4] = page(4, ln(0.07, "POINTS TO REMEMBER", 0.43, 0.65, centred=True))
    for i, k in enumerate(after):
        pages[5 + i] = page(5 + i, ln(0.4, k if isinstance(k, str) else f"Illustration {k}."))
    return shorts(chapter(), pages)


def test_a_box_with_illustrations_going_on_after_it_is_theory():
    assert _box(44, 45) == [(1, "Theory"), (9, "Exercises")]
    assert _box("Illustratior. 44.", "lllustration 45 (Interest)") == [(1, "Theory"), (9, "Exercises")]


def test_a_second_box_at_the_end_of_the_theory_is_still_a_part():
    pages = {1: page(1, ln(0.1, "Text")), 2: page(2, ln(0.1, "Illustration 1.")), 3: page(3, ln(0.1, "POINTS TO REMEMBER")),
             4: page(4, ln(0.1, "Illustration 2."), ln(0.5, "Illustration 3.")), 6: page(6, ln(0.1, "POINTS TO REMEMBER")),
             9: page(9, ln(0.1, "EXERCISE"))}
    assert shorts(chapter(), pages) == [(1, "Theory"), (6, "Revision"), (9, "Exercises")]


@pytest.mark.parametrize("after, before", [((), (43,)), ((44,), (43,)), ((1, 2), (43,)), ((44, 3), (43,)), ((44, 45), ())])
def test_points_to_remember_elsewhere_stays_a_part(after, before):
    """Nothing after it, one left over, numbers that start again, no illustration before it."""
    assert (4, "Revision") in _box(*after, before=before)


# ---------------------------------------------------------------- unlike the rest of the book
USUAL = ("Theory", "MCQs", "Assertion-Reason", "Case-Based", "Exercises", "Test")


def made(*chapters, number=True):
    out = []
    for i, names in enumerate(chapters):
        a = 1 + i * 20
        s = Section(a, a + 19, SectionKind.CHAPTER, f"Chapter {i + 1}", str(i + 1) if number else "")
        s.subsections = [SubSection(a + k, 0.0, SubKind.THEORY, n, SURE, f"heading '{n}'", n) for k, n in enumerate(names)]
        out.append(s)
    return out


def asked(sections, **kw):
    was = [[(x.start_page, x.start_y, x.short, x.cut) for x in s.subsections] for s in sections]
    finder.ask_unlike(sections, **kw)
    assert was == [[(x.start_page, x.start_y, x.short, x.cut) for x in s.subsections] for s in sections]    # asks, changes nothing
    return [(x.start_page, x.short) for s in sections for x in s.subsections if x.certainty == CHECK]


def test_a_book_with_one_pattern_asks_nothing():
    assert asked(made(*[USUAL] * 7)) == []


def test_a_kind_twice_in_a_chapter_is_asked_about_even_in_a_book_of_two():
    book = made(USUAL, (*USUAL, "MCQs"))
    assert asked(book) == [(27, "MCQs")]
    assert "22" in book[1].subsections[-1].why and "MCQs" in book[1].subsections[-1].why      # says where the first one is


def test_a_kind_no_other_chapter_has_is_asked_about():
    assert asked(made(*[USUAL] * 4, ("Theory", "Revision", *USUAL[1:]))) == [(82, "Revision")]
    assert asked(made(*[USUAL] * 2, ("Theory", "Revision", *USUAL[1:]))) == []      # two others are no pattern yet


def test_out_of_the_usual_order_only_the_odd_one_is_asked_about():
    assert asked(made(*[USUAL] * 4, ("Theory", "Exercises", "MCQs", "Assertion-Reason", "Case-Based", "Test"))) == [(82, "Exercises")]


def test_what_is_his_or_was_asked_already_is_left_alone():
    book = made(USUAL, (*USUAL, "MCQs", "Test"))
    mine, other = book[1].subsections[-2:]
    mine.by_hand, other.certainty, other.why = True, CHECK, "heading read as 'TFST'"
    finder.ask_unlike(book)
    assert mine.certainty == SURE and other.why == "heading read as 'TFST'"      # one question, not two


def test_the_books_own_parts_and_appendices_are_left_alone():
    book = made(USUAL, ("Part A", "Part A"), (*USUAL, "MCQs"))
    for x in book[1].subsections:
        x.why = f"{finder.BOOK_PART_WHY} '{x.short}'"
    book[2].back = True
    assert asked(book) == []


def test_the_search_itself_asks(monkeypatch):
    s = chapter()
    pages = {1: page(1, ln(0.1, "Text")), 2: page(2, ln(0.1, "Missing Value Questions")), 4: page(4, ln(0.1, "EXERCISE")),
             6: page(6, ln(0.3, "Missing Value Questions"))}
    known = {(p, 0): pages.get(p) or page(p) for p in range(1, 10)}
    plan = finder.scan_subsections("nothing.pdf", BookPlan("nothing.pdf", "1:a", 9, sections=[s]), known=known).plan
    assert [(x.start_page, x.certainty) for x in plan.sections[0].subsections] == [(1, SURE), (2, SURE), (4, SURE), (6, CHECK)]


def test_a_part_found_on_a_turned_page_is_asked_about_too():
    s = chapter()
    s.subsections = [SubSection(1, 0.0, SubKind.THEORY, "Theory", SURE, "", "Theory"),
                     SubSection(2, 0.0, SubKind.EXERCISES, "Missing Value Questions", SURE, "", "Missing Value"),
                     SubSection(4, 0.0, SubKind.EXERCISES, "Exercises", SURE, "", "Exercises")]
    plan = BookPlan("x.pdf", "1:a", 9, sections=[copy.deepcopy(s)])
    assert turnedparts.merge(plan, {6: page(6, ln(0.3, "Missing Value Questions"))}) == [6]
    assert [(x.start_page, x.certainty) for x in plan.sections[0].subsections] == [(1, SURE), (2, SURE), (4, SURE), (6, CHECK)]


@pytest.mark.parametrize("why, said", [
    ("heading 'TEST' on page 9; this chapter has 'Previous Years' Questions' already, on page 4; check that a new part 'X' starts here",
     "This chapter has “Previous Years' Questions” already, on page 4."),
    ("heading 'KEY TERMS' on page 9; no other chapter has 'Chapter at a Glance'; check that a new part 'X' starts here",
     "No other chapter has “Chapter at a Glance”."),
    ("heading 'EXERCISE' on page 9; in the other chapters 'Theory' comes before 'Exercises'; check that a new part 'X' starts here",
     "In the other chapters “Theory” comes before “Exercises”.")])
def test_the_question_is_said_in_a_few_plain_words(why, said):
    assert needs.short_why(f"Split+ is not sure a new part starts here: {why}.") == said


def test_the_questions_of_the_search_have_their_short_words():
    book = made(*[USUAL] * 4, ("Theory", "Exercises", "MCQs", "Assertion-Reason", "Case-Based", "Test", "Revision", "MCQs"))
    finder.ask_unlike(book)
    odd = [x for x in book[4].subsections if x.certainty == CHECK]
    assert len(odd) == 3 and all(needs.short_why(x.why) != x.why for x in odd)


@pytest.mark.parametrize("h", headings.HEADINGS, ids=lambda h: h.short)
def test_the_finder_and_the_parts_plan_call_a_part_by_the_same_kind(h):
    """(the finder works it out by itself: partnames brings the export with it)"""
    x = SubSection(1, 0.0, h.kind, h.title, short=h.short)              # as it was found
    assert finder._kind(x) == partnames.key_of(x)
    partnames.set_name(x, "A name of his own", keep_kind=True)
    assert finder._kind(x) == partnames.key_of(x)
