"""2.11, his picks after the sweep of his real books (18 Dec 2026): F1 (an outline
deeper than its chapters) and F4 (front matter wrong). Every book here is MADE
UP; each test fails on the engine before these fixes.
"""
from splitplus.engine import analyze
from splitplus.models import SectionKind
from splitplus.engine.evidence import bookmark_entries, chapter_depth, cut_to_chapters

from test_sweep_211 import _topic_book


def _chapters(plan):
    return [s.start_page for s in plan.sections if s.kind.value == "chapter"]


# F1: a bookmark outline deeper than its chapters --------------------------------

def _closing(k, at):
    return [[2, f"{k}. Chapter Summary", at], [2, f"{k}. Review Exercises", at + 1], [2, f"{k}. Chapter Test", at + 2]]


DEEP_TOC = ([[1, "Preface", 2]]
            + [[1, "1. Functions and Graphs", 5], [2, "Introduction to Functions", 6], [2, "1.1 Graphs", 7],
               [2, "1.2 Lines", 9], [2, "1.3 Slopes", 11]] + _closing(1, 13)
            + [[1, "2. Equations", 17], [2, "2.1 Linear Equations", 18], [2, "2.2 Quadratics", 20],
               [2, "2.3 Inequalities", 22]] + _closing(2, 25)
            + [[1, "3. Polynomials", 29], [2, "3.1 Division", 30], [2, "3.2 Zeros", 33],
               [2, "3.3 Graphs of Polynomials", 36]] + _closing(3, 39)
            + [[1, "Answers to Odd-Numbered Exercises", 44], [2, "1.1", 44], [2, "1.2", 45], [2, "2.1", 46],
               [2, "2.2", 47], [2, "3.1", 48]])


def test_an_outline_of_chapters_and_their_topics_gives_the_chapters(tmp_path):
    plan = analyze(_topic_book(tmp_path, DEEP_TOC, pages=50))
    assert _chapters(plan)[:3] == [5, 17, 29], [(s.start_page, s.title) for s in plan.sections]
    assert not any(s.start_page in (7, 9, 13, 14, 15, 18, 25, 45, 46) for s in plan.sections)
    assert plan.check() == []


STEPS_TOC = ([[1, "Introduction: The Plan", 2], [1, "Step 1 Get Ready", 4], [2, "1 Know the Exam", 5],
              [3, "Background", 5], [3, "Questions People Ask", 6],
              [1, "Step 2 Review the Knowledge", 8]]
             + [x for k, at in ((2, 9), (3, 21), (4, 33))
                for x in ([[2, f"{k} Topic Number {k}", at], [3, f"Idea {k}a", at + 1], [3, f"Idea {k}b", at + 3],
                           [3, "Rapid Review", at + 6], [3, "Practice Problems", at + 7],
                           [3, "Solutions to Practice Problems", at + 9]])]
             + [[1, "Step 3 Practice Exams", 45]])


def test_steps_over_numbered_chapters_over_topics_give_the_chapters(tmp_path):
    """An exam guide: Steps hold numbered chapters, each chapter its own topics and
    the same closing entries ('Rapid Review', 'Practice Problems'): the chapters
    are the second level, not the topics under them."""
    plan = analyze(_topic_book(tmp_path, STEPS_TOC, pages=50))
    got = _chapters(plan)
    assert {9, 21, 33} <= set(got), [(s.start_page, s.title) for s in plan.sections]
    assert not any(s.start_page in (10, 12, 15, 16, 18, 22, 27, 34, 40) for s in plan.sections)
    assert plan.check() == []


def test_an_outline_whose_chapters_sit_at_two_levels_keeps_each_chapter_whole(tmp_path):
    """Chapter 1 at the top of the outline, the others a level down under
    'Section 1': cut at one level, chapter 1 fell apart into its topics; and a
    'Supplementary material' entry inside chapter 3 is chapter 3's."""
    toc = [[1, "Contents", 2],
           [1, "Chapter 1 The foundations", 4], [2, "1.1 Scarcity", 4], [2, "1.2 A social science", 7],
           [2, "1.3 Central themes", 9],
           [1, "Section 1 Micro", 12]]
    for k, at in ((2, 13), (3, 22), (4, 31)):
        toc += [[2, f"Chapter {k} Area {k}", at], [3, f"{k}.1 First", at], [3, f"{k}.2 Second", at + 3],
                [3, f"{k}.3 Third", at + 5]]
    toc[-3:-3] = [[3, "Supplementary material for Chapter 3", 28]]
    plan = analyze(_topic_book(tmp_path, toc, pages=40))
    assert _chapters(plan) == [4, 13, 22, 31], [(s.start_page, s.title) for s in plan.sections]   # (12: a full page, no divider)


def test_slides_under_topics_under_c_numbered_chapters_give_the_chapters(tmp_path):
    """An outline with a bookmark per page ('Slide Number 7') under each topic
    ('1.2 Area', 'HOTs 1.2'), under 'C-1', 'C-2': the C- entries are the chapters
    (once read as a single chapter, then as its topics)."""
    toc = []
    for k, at in ((1, 1), (2, 11), (3, 21)):
        toc.append([1, f"C-{k}", at])
        for j, off in ((1, 0), (2, 4), (3, 7)):
            toc.append([2, f"{k}.{j} {('Income', 'Output', 'Prices', 'Money', 'Banks', 'Credit', 'Budget', 'Taxes', 'Trade')[3 * k + j - 4]}", at + off])
            end = at + (4, 7, 10)[j - 1]
            toc += [[3, f"Slide Number {p}", p] for p in range(at + off, end)]
    assert chapter_depth(toc) == 1
    plan = analyze(_topic_book(tmp_path, toc, pages=30))
    assert _chapters(plan) == [1, 11, 21], [(s.start_page, s.title) for s in plan.sections]


def test_a_shared_cumulative_test_and_a_chapter_nested_by_mistake_lose_nothing(tmp_path):
    """'1-2 Cumulative Test' under chapter 2 (as under 3 and 5) is a closing entry
    the chapters share, not chapter 1 inside chapter 2; 'Chapter 4' set one level down under chapter 3 by
    mistake is still chapter 4, and its own topics stay inside it."""
    toc = [[1, "Contents", 2]]
    for k, at in ((1, 4), (2, 12), (3, 20), (4, 28), (5, 36)):
        lvl = 2 if k == 4 else 1
        toc += [[lvl, f"Chapter {k}: Area {k}", at], [lvl + 1, f"{k}.1 First", at],
                [lvl + 1, f"{k}.2 Second", at + 2], [lvl + 1, "Chapter Summary", at + 5],
                [lvl + 1, "Review Exercises", at + 6]]
        if k in (2, 3, 5):      # a cumulative test after every second chapter or so
            toc.append([2, f"{k - 1}-{k} Cumulative Test", at + 7])
    toc.append([1, "Index", 44])
    plan = analyze(_topic_book(tmp_path, toc, pages=46))
    assert _chapters(plan) == [4, 12, 20, 28, 36], [(s.start_page, s.title) for s in plan.sections]


def test_a_numbered_closing_entry_at_the_chapters_level_is_no_chapter():
    """'50 Misconceptions' under a 'Final Review' set among the chapters is that
    section's own entry, not a chapter 50 that keeps everything under it."""
    toc = []
    for k, at in ((1, 3), (2, 10), (3, 17)):
        toc += [[1, f"Unit {k}: Area {k}", at], [2, "Rapid Review", at + 3], [2, "Practice Questions", at + 5]]
    toc += [[1, "Final Review", 24], [2, "Rapid Review", 24], [2, "Practice Questions", 26],
            [2, "50 Misconceptions", 28], [2, "50 Exam Hints", 30]]
    assert chapter_depth(toc) == 1
    assert [e[1] for e in cut_to_chapters(toc)] == ["Unit 1: Area 1", "Unit 2: Area 2", "Unit 3: Area 3",
                                                    "Final Review"]


def test_a_unit_entry_over_its_first_chapter_is_not_front_matter(tmp_path):
    """'U-1: Alpha' (2 pages) then its 'C-1: Beta': the unit opens the book's
    body, so it is not taken for a short front-matter piece."""
    toc = [[1, "Preface", 2], [1, "Contents", 3], [1, "U-1:Alpha", 5], [2, "C-1:Beta", 7],
           [2, "C-2:Gamma", 13], [1, "U-2 Delta", 19], [2, "C-3:Eps", 21]]
    plan = analyze(_topic_book(tmp_path, toc, pages=28))
    front = [s for s in plan.sections if s.kind == SectionKind.FRONT_MATTER]
    assert [s.end_page for s in front] == [4], [(s.start_page, s.kind, s.title) for s in plan.sections]


def test_answers_above_the_chapters_level_stay_one_section(tmp_path):
    """Parts over chapters over topics, then 'Answers to Odd-Numbered Exercises'
    at the top with an entry per exercise set: one back section, not 6 pieces."""
    toc = []
    for part, chs in (("Part A", ((1, 3), (2, 9))), ("Part B", ((3, 15), (4, 21)))):
        toc.append([1, part, chs[0][1]])
        for k, at in chs:
            toc += [[2, f"{k}. Area {k}", at], [3, f"{k}.1 First", at], [3, f"{k}.2 Second", at + 2],
                    [3, f"{k}.3 Third", at + 4]]
    toc += [[1, "Answers to Odd-Numbered Exercises", 27]] + [[2, f"{k}.1", 27 + k] for k in range(1, 5)]
    plan = analyze(_topic_book(tmp_path, toc, pages=34))
    assert [s.start_page for s in plan.sections if s.start_page >= 27] == [27], \
        [(s.start_page, s.title) for s in plan.sections]


def test_an_outline_of_file_names_with_no_pages_is_read_as_before(tmp_path):
    """A bookmark per page under file-name entries that lead nowhere ('Part I.pdf',
    page -1): cutting to those leaves nothing to split by, so the outline is put
    aside as before ('one per page') and the pages' headings decide."""
    toc = []
    for f, at in (("Book (Part I).pdf", -1), ("Book (Part II).pdf", 1), ("Book (Part III).pdf", 1)):
        toc.append([1, f, at])
        toc += [[2, "Chapter Summary", -1], [2, "Review Exercises", -1]]
    toc += [[2, f"Page {p}", p] for p in range(1, 31)]
    assert chapter_depth(toc) == 1
    path = tmp_path / "files.pdf"
    doc = pymupdf.open()
    for _ in range(30):
        doc.new_page()
    doc.set_toc(toc)
    doc.save(path)
    entries, why = bookmark_entries(pymupdf.open(path))
    assert entries == [] and "one per page" in why, (entries, why)


def test_units_over_chapters_keep_their_chapters():
    """The usual outline (a Unit over its chapters, each Unit with the same
    'Introduction' and 'Unit Test'): the chapters stay the chapters."""
    toc = []
    for u in (1, 2, 3):
        toc += [[1, f"Unit {u}: Area {u}", 10 * u], [2, "Introduction", 10 * u],
                [2, f"Chapter {2 * u - 1} First of unit {u}", 10 * u + 1],
                [2, f"Chapter {2 * u} Second of unit {u}", 10 * u + 5], [2, "Unit Test", 10 * u + 9]]
    assert chapter_depth(toc) == 0


def test_a_deep_outline_is_not_thrown_away_as_a_bookmark_per_page(tmp_path):
    """So many topics that the outline had a bookmark for nearly every page: it was
    ignored whole and the chapters guessed from headings. Cut to its chapter
    level it is a good outline."""
    toc = []
    for k, at in ((1, 3), (2, 13), (3, 23)):
        toc += [[1, f"Chapter {k}. Part of the course {k}", at]]
        toc += [[2, f"{k}.{j} Topic {j}", at + j] for j in range(1, 8)]
        toc += [[2, "Objectives Outline", at + 8], [2, "Reviewing the Concepts", at + 9]]
    plan = analyze(_topic_book(tmp_path, toc, pages=33))
    assert _chapters(plan) == [3, 13, 23], [(s.start_page, s.title) for s in plan.sections]


# F4: front matter wrong -----------------------------------------------------------

from test_sweep_211 import WORDS  # noqa: E402

import pymupdf  # noqa: E402


def _opener_among_contents(tmp_path):
    """His 582-page maths book, made up: the scan put two of the contents pages
    AFTER chapter 1's opener (pages 5-6), so its opener (page 4) sat inside the
    contents and was taken into the front matter, marked sure. The pages carry
    the book's own numbers: '1.2', '1.3' ... on chapter 1's pages."""
    opens = {4: (1, "Logs and Their Uses"), 16: (2, "Angles and Arcs"), 28: (3, "Plane Equations")}
    doc = pymupdf.open()
    chap, k = 0, 0
    for no in range(1, 41):
        p = doc.new_page()
        if no == 1:
            p.insert_text((150, 300), "A MADE-UP BOOK OF ALGEBRA", fontsize=24)
            continue
        if no in (2, 5, 6):
            p.insert_text((72, 70), "Contents", fontsize=18)
            for j in range(16):
                c = 1 + (no > 2) + j // 8
                p.insert_text((72, 120 + 36 * j), f"{WORDS[(no + j) % len(WORDS)].capitalize()} of the "
                              f"{WORDS[(no * 3 + j) % len(WORDS)]}", fontsize=11)
                p.insert_text((480, 120 + 36 * j), f"{c}.{2 + j % 8}", fontsize=11)
            continue
        if no == 3:
            p.insert_text((72, 70), "Preface", fontsize=18)
        if no in opens:
            chap, k = opens[no][0], 1
            p.insert_text((72, 80), "CHAPTER", fontsize=26)
            p.insert_text((72, 130), opens[no][1], fontsize=22)
            top = 170
        elif chap:
            k += 1
            p.insert_text((72, 50), f"{chap}.{k}", fontsize=10)
            p.insert_text((250, 50), "Algebra", fontsize=10)
            top = 90
        else:
            top = 120
        for j in range(18):
            w = [WORDS[(no * 5 + j * 3 + q) % len(WORDS)] for q in range(9)]
            p.insert_text((72, top + 30 * j), " ".join(w).capitalize() + ".", fontsize=11)
    path = tmp_path / "algebra.pdf"
    doc.save(path)
    return path


def test_a_first_chapter_whose_contents_pages_follow_it_is_still_a_chapter(tmp_path):
    plan = analyze(_opener_among_contents(tmp_path))
    first = plan.sections[0]
    assert _chapters(plan)[:3] == [4, 16, 28], [(s.start_page, s.kind.value, s.title) for s in plan.sections]
    assert first.kind.value == "front_matter" and first.end_page == 3


def test_short_unnamed_pieces_before_the_first_chapter_are_front_matter(tmp_path):
    """Outline entries before the first chapter that nothing names as front
    matter ('IFC-1', 'Statement', 'Other Books By') were chapter files; the back
    cover and an advert on the last two pages ('Page 1', 'Gems_back') too."""
    toc = [[1, "Cover", 1], [1, "IFC-1", 2], [1, "Statement", 3], [1, "Other Books By", 4],
           [1, "Chapter 1: Alpha Topics", 5], [1, "Chapter 2: Beta Topics", 15], [1, "Chapter 3: Gamma Topics", 25],
           [1, "Page 1", 39], [1, "Gems of the Series_back", 40]]
    plan = analyze(_topic_book(tmp_path, toc, pages=40))
    secs = [(s.start_page, s.end_page, s.kind.value) for s in plan.sections]
    assert secs == [(1, 4, "front_matter"), (5, 14, "chapter"), (15, 24, "chapter"), (25, 40, "chapter")], secs


def test_a_long_first_piece_or_a_numbered_one_is_never_front_matter(tmp_path):
    """Only what lies before the book's first chapter goes: a first piece numbered
    '1' or running 10+ pages IS that first chapter, and the short pieces after it
    stay chapters."""
    toc = [[1, "Cover", 1], [1, "1 First Steps", 3], [1, "Second Steps", 8], [1, "Chapter 3: Gamma Topics", 12],
           [1, "Chapter 4: Delta Topics", 24]]
    plan = analyze(_topic_book(tmp_path, toc, pages=36))
    assert _chapters(plan) == [3, 8, 12, 24], [(s.start_page, s.kind.value, s.title) for s in plan.sections]
    toc = [[1, "Cover", 1], [1, "Getting Started", 2], [1, "Notes", 14], [1, "Chapter 2: Beta Topics", 18],
           [1, "Chapter 3: Gamma Topics", 27]]
    plan = analyze(_topic_book(tmp_path, toc, pages=36))
    assert _chapters(plan) == [2, 14, 18, 27], [(s.start_page, s.kind.value, s.title) for s in plan.sections]


def test_a_book_of_papers_keeps_its_old_reading_when_its_outline_is_per_page():
    """A deep outline of papers (each with Part A / Part B / Solutions under it)
    with nearly a bookmark per page: the papers are read from their pages as
    before, not from the cut outline (its syllabus Units became pieces)."""
    from splitplus.engine.evidence import bookmark_entries
    doc = pymupdf.open()
    for _ in range(60):
        doc.new_page()
    toc = [[1, "Syllabus", 2], [2, "Unit 1 : Partnership", 2], [2, "Unit 2 : Companies", 3]]
    for k in range(1, 8):
        at = 4 + 8 * (k - 1)
        toc += [[1, f"Sample Question Paper - {k}", at], [2, "PART A ACCOUNTING", at], [3, "Realisation", at + 1],
                [3, "Capital", at + 2], [2, "PART B ANALYSIS", at + 4], [3, "Balance Sheet", at + 5],
                [2, "SOLUTIONS", at + 6]]
    doc.set_toc(toc)
    assert chapter_depth(toc) == 1
    leaves, why = bookmark_entries(doc)
    assert leaves == [] and "one per page" in why


def test_an_index_letter_by_letter_is_one_section(tmp_path):
    toc = ([[1, "Section 1 Overview", 2]]
           + [x for k, at in ((1, 3), (2, 12), (3, 21))
              for x in [[2, f"Chapter {k}. Area {k}", at], [3, "Learning Objectives", at],
                        [3, "Key Terms", at + 4], [3, "Review Questions", at + 7]]]
           + [[1, "Subject Index", 31]] + [[2, ch, 31 + i] for i, ch in enumerate("ABCDEFG")])
    plan = analyze(_topic_book(tmp_path, toc, pages=40))
    assert not any(s.start_page in range(32, 38) for s in plan.sections), \
        [(s.start_page, s.title) for s in plan.sections]
    assert not any(s.start_page in (7, 10, 16, 19) for s in plan.sections)


def test_an_untitled_entry_out_of_order_loses_no_chapter(tmp_path):
    toc = [[1, "Contents", 2], [1, "UNIT 1 Alpha", 5], [1, "UNIT 2 Beta", 12], [1, "Untitled", 22],
           [1, "UNIT 3 Gamma", 19], [1, "UNIT 4 Delta", 28]]
    plan = analyze(_topic_book(tmp_path, toc, pages=36))
    assert _chapters(plan) == [5, 12, 19, 28], [(s.start_page, s.title) for s in plan.sections]
