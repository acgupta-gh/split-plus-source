"""Material after the last chapter (30 Dec 2026): "Past Examination Questions P.E.1 - P.E.24", with a
PART A and a PART B inside. It is one section, named as an appendix, with the two as its parts; it is not a chapter
"Ch-06" of a book of five. And a chapter whose number was not read is never taken for it. Made-up books only."""
from __future__ import annotations

import copy
import random

import pymupdf
import pytest

import splitplus.engine as engine
from splitplus.engine.evidence import _own_range
from splitplus.engine.plan import RE_NEXT_PART
from splitplus.export import export_book, ExportOptions, naming
from splitplus.export.exporter import _numbers, is_back
from splitplus.library import corrections, learned
from splitplus.models import BookMode, BookPlan, Certainty, Section, SectionKind
from splitplus.subsections import find_subsections
from splitplus.subsections.finder import _cut_above
from splitplus.subsections.headings import nearly_heading
from splitplus.subsections.pagelines import Line, PageLines
from splitplus.ui import bookstate, chaptertable
from tests.test_redo import _settled
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: F401
from tests.test_work_same_as_before import New, desk  # noqa: F401
from tests.test_work_vm import no_checks, plain

W, H = 595, 842
CHAPTERS = [("Meaning of Statistics", 14), ("Collection of Data", 12), ("Organisation of Data", 16),
            ("Diagrams and Graphs", 12), ("Arithmetic Mean", 14)]
WORDS = ("data table value class item group series total range width count point line figure sample survey method "
         "source number size share rate index change month year city family income price output").split()


def _body(page, seed, y=160):
    rnd = random.Random(seed)
    while y < 770:
        page.insert_text((60, y), " ".join(rnd.choice(WORDS) for _ in range(13)).capitalize(), fontsize=10)
        y += 15


def make(path, last_line, last_title, pages=24, prefix="P.E.", part_b=13, header=True):
    """Five chapters with "c.k" pages and one more section after them. {page: title} of the true starts."""
    doc = pymupdf.open()
    doc.new_page(width=W, height=H).insert_text((130, 300), "STATISTICS FOR CLASS XI", fontsize=26, fontname="hebo")
    page = doc.new_page(width=W, height=H)
    page.insert_text((230, 80), "CONTENTS", fontsize=20, fontname="hebo")
    lines = [(f"{c}. {t}", f"{c}.1 - {c}.{n}") for c, (t, n) in enumerate(CHAPTERS, 1)] + [last_line]
    for i, (name, rng) in enumerate(lines):
        page.insert_text((70, 130 + 30 * i), name, fontsize=13)
        page.insert_text((430, 130 + 30 * i), rng, fontsize=13)
    starts = {}
    for c, (title, n) in enumerate([*CHAPTERS, (last_title, pages)], 1):
        back = c > len(CHAPTERS)
        for k in range(1, n + 1):
            page = doc.new_page(width=W, height=H)
            page.insert_text((290, 815), f"{prefix}{k}" if back else f"{c}.{k}", fontsize=9)
            if k == 1:
                starts[doc.page_count] = title
                if not back:
                    page.insert_text((60, 70), f"CHAPTER {c}", fontsize=14, fontname="hebo")
                page.insert_text((60, 120), title, fontsize=24, fontname="hebo")
            if back and part_b and k in (1, part_b):
                y = 160 if k == 1 else 80
                page.insert_text((150, y), "PART A: THEORY QUESTIONS" if k == 1 else "PART B: PRACTICAL PROBLEMS",
                                 fontsize=17, fontname="hebo")
                _body(page, f"{c}-{k}", y + 40)
            else:
                _body(page, f"{c}-{k}")
    doc.save(path)
    return starts


@pytest.fixture(scope="module")
def past(tmp_path_factory):
    p = tmp_path_factory.mktemp("back") / "ABC.pdf"
    starts = make(p, ("Past Examination Questions", "P.E.1 - P.E.24"), "Past Examination Questions")
    return p, starts, engine.analyze(p)


def test_one_section_after_the_five_chapters_and_marked_as_back_material(past):
    _p, starts, plan = past
    secs = [s for s in plan.sections if s.kind != SectionKind.FRONT_MATTER]
    assert {s.start_page: s.title for s in secs} == starts
    assert [s.back for s in secs] == [False] * 5 + [True] and [s.number for s in secs] == ["1", "2", "3", "4", "5", ""]
    last = plan.listed[-1]
    assert (last.printed, last.page, last.pages) == ("P.E.1 - P.E.24", secs[-1].start_page, 24)
    assert not [s for s in plan.suggestions if "PART B" in (s.title or "").upper()]


def test_its_part_a_and_part_b_are_its_parts(past):
    p, starts, plan = past
    got = find_subsections(p, copy.deepcopy(plan))
    back = next(s for s in got.sections if s.back)
    a = back.start_page
    assert [x.start_page for x in back.subsections if x.start_page > a] == [a + 12]


def test_its_files_say_appendix_and_the_chapters_keep_their_numbers(past, tmp_path):
    p, _starts, plan = past
    plan = find_subsections(p, copy.deepcopy(plan))
    res = export_book(plan, p, tmp_path / "out", ExportOptions(subsection_files=True))
    names = sorted(x.relative_to(tmp_path / "out").as_posix() for x in (tmp_path / "out").rglob("*.pdf"))
    assert any("Appendix 01 - Past Examination Questions" in n or "Appendix 1 - Past Examination Questions" in n
               for n in names), (names, res)
    assert not [n for n in names if "Ch-06" in n] and any("Ch-05" in n for n in names)


@pytest.mark.parametrize("line, title, prefix", [
    (("Index Numbers", "6.1 - 6.24"), "Index Numbers", "6."),                # a chapter whose number is not printed in the list
    (("Correlation", "81 - 104"), "Correlation", ""),
])
def test_a_chapter_without_its_number_in_the_list_is_no_back_material(tmp_path, line, title, prefix):
    make(tmp_path / "ABC.pdf", line, title, prefix=prefix, part_b=0)
    plan = engine.analyze(tmp_path / "ABC.pdf")
    assert not any(s.back for s in plan.sections)


# ---- the rules on their own ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("line, want", [
    ("Past Examination Questions P.E.1 - P.E.76", ("P.E.", 1, 76)), ("Past Examination Questions P.E.l-P.E.76", ("P.E.", 1, 76)),
    ("Questions P.8.29 - P.8.76", ("P.8.", 29, 76)), ("Goodwill 2.1 - 2.40", None), ("Appendix A.1 - A.5", None),
    ("Revision R.53 - R.58", None), ("Back to front P.E.76 - P.E.1", None), ("P.E. is taught in Class XI", None)])
def test_a_range_in_page_numbers_of_its_own(line, want):
    assert _own_range(line) == want


@pytest.mark.parametrize("title, is_next", [
    ("PART B: PRACTICAL PROBLEMS", True), ("PART II - Problems", True), ("PART A: THEORY", False), ("PARTNERSHIP", False),
    ("Part", False), ("PART BOOKS", False)])
def test_what_a_second_part_looks_like(title, is_next):
    assert bool(RE_NEXT_PART.match(title)) is is_next


def _sec(a, b, title, number="", kind=SectionKind.CHAPTER, back=False):
    return Section(a, b, kind, title, number, back=back)


def test_numbers_and_what_he_types_wins():
    secs = [_sec(1, 9, "One", "1"), _sec(10, 19, "Two", "2"), _sec(20, 29, "Past Papers", back=True),
            _sec(30, 39, "Appendix I", kind=SectionKind.APPENDIX), _sec(40, 49, "Projects", back=True)]
    plan = BookPlan("x.pdf", "f", 49, BookMode.TEXTBOOK, secs)
    assert _numbers(plan) == {0: 1, 1: 2, 2: 2, 3: 1, 4: 3}                      # the book's own Appendix I stays 1
    secs[2].number = "3"                                                          # he gives it a number: a chapter
    assert not is_back(secs[2]) and _numbers(plan) == {0: 1, 1: 2, 2: 3, 3: 1, 4: 2}


@pytest.mark.parametrize("pattern, want", [
    ("{book} - Ch-{num} - {title}", "{book} - Appendix {num} - {title}"), ("Chapter {num} {title}", "Appendix {num} {title}"),
    ("{num} {title}", "Appendix {num} {title}"), ("{title}", "{title}")])
def test_the_pattern_of_an_appendix(pattern, want):
    assert naming.as_appendix(pattern) == want


def test_a_book_exported_before_is_not_said_to_have_changed():
    """The key of an older export has no word about back material: with none in the book it must stay the same."""
    plan = BookPlan("x.pdf", "f", 9, BookMode.TEXTBOOK, [_sec(1, 9, "One", "1")])
    now = bookstate.files_key(plan)
    assert '"back"' not in bookstate.text_of([1]) and now == bookstate.files_key(copy.deepcopy(plan))
    plan.sections[0].back = True
    assert bookstate.files_key(plan) != now


def test_the_chapter_table_keeps_what_it_is():
    old = [_sec(1, 9, "One", "1"), _sec(10, 20, "Past Papers", back=True)]
    rows = chaptertable.rows_of(BookPlan("x.pdf", "f", 20, BookMode.TEXTBOOK, old))
    assert [s.back for s in chaptertable.sections_from(rows, old, 20)] == [False, True]
    rows[1].text = "12"
    moved = chaptertable.sections_from(rows, old, 20)
    assert [(s.start_page, s.back) for s in moved] == [(1, False), (12, True)]


def test_a_part_b_he_once_took_for_a_chapter_is_asked_about_once():
    plan = BookPlan("x.pdf", "f", 40, BookMode.TEXTBOOK, [
        Section(1, 10, title="One", number="1", certainty=Certainty.SURE), Section(11, 40, title="Past Papers", back=True)])
    assert learned.PART_OF_BACK.format(t="Past Papers").count("Past Papers") == 1
    new = learned._cut(plan.sections, 1, 25, 0.0, SectionKind.CHAPTER, "PART B: PRACTICAL PROBLEMS")
    assert new.back and RE_NEXT_PART.match(new.title) and plan.sections[1].end_page == 24


def test_the_question_about_part_b_comes_through_his_last_export(tmp_path):
    """His record of an older Split+: "PART B" was a chapter of its own. Opened again it is one, and in doubt;
    answered, it is not asked again. A "PART B" that is no back material is his chapter, unasked."""
    def plan():
        return BookPlan("x.pdf", "f1", 40, BookMode.TEXTBOOK, [
            Section(1, 10, title="One", number="1", certainty=Certainty.SURE),
            Section(11, 40, title="Past Papers", certainty=Certainty.SURE, back=True)])
    made = [corrections.Start(1, "chapter", "One"), corrections.Start(11, "chapter", "Past Papers"),
            corrections.Start(25, "chapter", "PART B: PRACTICAL PROBLEMS")]
    corrections.record("f1", "x", 40, made[:2], made, base=tmp_path)
    rec = corrections.load("f1", tmp_path)
    p = plan()
    learned.apply_same_book(p, rec)
    asked = p.sections[2]
    assert (asked.start_page, asked.end_page, asked.back, asked.certainty) == (25, 40, True, Certainty.CHECK)
    assert asked.why == learned.PART_OF_BACK.format(t="Past Papers")
    assert p.sections[1].certainty == Certainty.SURE

    learned.answer(asked)                                                # "Yes": and exported again
    corrections.record("f1", "x", 40, made[:2], made, base=tmp_path, answers=corrections.answers_of(p.sections))
    again = plan()
    rec = corrections.load("f1", tmp_path)
    learned.apply_same_book(again, rec)
    learned.settle(again.sections, learned._answers_in(rec["sessions"][-1]))
    assert again.sections[2].start_page == 25 and again.sections[2].certainty == Certainty.SURE

    other = plan()
    other.sections[1].back = False
    learned.apply_same_book(other, rec)
    assert other.sections[2].certainty == Certainty.SURE


@pytest.mark.parametrize("back", [True, False])
def test_joined_again_its_parts_are_looked_for(desk, monkeypatch, back):  # noqa: F811
    """The two pieces were searched one by one; together the book's own Part A and Part B are the parts."""
    d = desk(New, "a", plain(Section(1, 14, title="One", number="1", source="contents"),
                             Section(15, 24, title="Past Papers", source="contents", back=back),
                             Section(25, 40, title="PART B: PRACTICAL PROBLEMS", source="contents", back=back)), no_checks)
    _settled(d.b, d.e)
    looked = []
    monkeypatch.setattr(d.b, "_look_for_parts", lambda e: looked.append(e))
    d.b.selectSection(2)
    d.b.mergeWithPrevious()
    assert [(s.start_page, s.end_page, s.back) for s in d.e.plan.sections] == [(1, 14, False), (15, 40, back)]
    assert looked == ([d.e] if back else [])


def test_a_line_that_may_be_a_long_heading_is_looked_at_and_print_is_not():
    assert nearly_heading("Mrsstxc Ver,uB Quesrroxs")
    for line in ("The partners share the profit equally", "Total of the debit side"):
        assert not nearly_heading(line), line


def test_the_cut_goes_above_a_heading_that_was_read_twice():
    good, bad = Line(0.265, 0.293, 0.1, 0.6, "CASE BASED QUESTIONS"), Line(0.255, 0.301, 0.1, 0.6, "[~:A$ 1;~ijJf")
    before = Line(0.243, 0.257, 0.1, 0.3, "services.")
    pl = PageLines(1, "text", [before, bad, good, Line(0.3, 0.32, 0.1, 0.9, "Read the following")])
    assert 0.25 < _cut_above(pl, good) < 0.262
    pl.lines.remove(bad)
    assert _cut_above(pl, good) == round((0.257 + 0.265) / 2, 4)
