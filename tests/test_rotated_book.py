"""A textbook scanned sideways and shown upright by each page's own /Rotate flag
(12 Dec 2026): the text layer's lines were read as columns, so its contents page
was lost, real chapters were missed and test papers inside chapters became
chapters. Made-up economics book ("GHI"), generated in tmp_path, with the marks
of that layout: pages numbered c.k, a contents list with page ranges read badly by
the scan's own text recognition, running headers that name the chapter, a test
paper at each chapter's end, lettered back sections, an answers section that names
every chapter again."""
from __future__ import annotations

import random

import pymupdf
import pytest

import splitplus.engine as engine
from splitplus.models import Certainty, SectionKind

W, H = 595, 842
CHAPTER_PAGES = 12
CHAPTERS = ["Introduction", "Consumer Choice", "Demand", "Cost", "Supply"]
BACK = [("PROJECT WORK", "P", 6), ("Last Minute Revision", "Q", 6), ("Special Tips", "Q", 2),
        ("Answers of Revision Test Papers", "Q", 5)]
# the contents list as the scan's text recognition left it
CONTENTS = ["1. Introduction|1.1 - 1.12", "2. Consumer Choice|2'1 - 2.12", "3. Demand|3.1- 3'12",
            "|4.1 - 4.12", "5. Supply|5.1 '5.12",
            "PROJECT WORK|P.1 - P.6  I  I", "Last Minute Revision|Q.1 - Q.6", "Special Tips|Q.7 - Q.8",
            "Answers of Revision Test Papers|Q;9 - Q.l3"]
FIRST = 3      # chapter 1's PDF page


def true_starts() -> dict[int, str]:
    out, p = {}, FIRST
    for t in CHAPTERS:
        out[p] = t
        p += CHAPTER_PAGES
    for t, _, n in BACK:
        out[p] = t
        p += n
    return out


WORDS = ("the cost and supply of goods depend on price income taste buyers sellers market output labour capital "
         "land profit revenue choice wants scarce resources produce consume total average marginal curve shift").split()


def _body(page, seed: str, top: float = 150, bottom: float = 770) -> None:
    rnd, y = random.Random(seed), top      # every page its own words: the same line everywhere is a watermark
    while y < bottom:
        line = " ".join(rnd.choice(WORDS) for _ in range(13))
        page.insert_text((60, y), line[:1].upper() + line[1:], fontsize=10, fontname="helv")
        y += 15


def _upright() -> pymupdf.Document:
    doc = pymupdf.open()
    page = doc.new_page(width=W, height=H)
    page.insert_text((150, 300), "ECONOMICS FOR CLASS XI", fontsize=26, fontname="hebo")
    page = doc.new_page(width=W, height=H)
    page.insert_text((240, 80), "CONTENTS", fontsize=20, fontname="hebo")
    for i, line in enumerate(CONTENTS):
        name, pages = line.split("|")
        if name:
            page.insert_text((70, 130 + 30 * i), name, fontsize=12, fontname="helv")
        page.insert_text((430, 130 + 30 * i), pages, fontsize=12, fontname="helv")
    for c, title in enumerate(CHAPTERS, 1):
        for k in range(1, CHAPTER_PAGES + 1):
            page = doc.new_page(width=W, height=H)
            if k == 1:
                page.insert_text((60, 90), title, fontsize=26, fontname="hebo")
                page.insert_text((60, 130), "CHAPTER LEARNING OBJECTIVES", fontsize=12, fontname="hebo")
                _body(page, f"{c}.{k}", top=170)
                page.insert_text((280, 815), f"{c}.{k}", fontsize=10, fontname="helv")
                continue
            page.insert_text((60, 45), f"Chapter {c} > {title}", fontsize=15, fontname="hebo")
            page.insert_text((500, 45), f"{c}.{k}", fontsize=10, fontname="helv")
            if k == CHAPTER_PAGES - 1:
                page.insert_text((150, 100), "REVISION TEST PAPERS", fontsize=22, fontname="hebo")
                page.insert_text((60, 130), "Time allowed: 1 hour          Maximum marks: 25", fontsize=11, fontname="hebo")
            _body(page, f"{c}.{k}")
    at = {}
    for title, letter, n in BACK:
        for k in range(1, n + 1):
            at[letter] = at.get(letter, 0) + 1
            page = doc.new_page(width=W, height=H)
            if k == 1:
                page.insert_text((60, 100), title, fontsize=20, fontname="hebo")
            elif title.startswith("Answers"):
                page.insert_text((60, 100), f"CHAPTER {k}: {CHAPTERS[k - 1].upper()}", fontsize=18, fontname="hebo")
            _body(page, f"{letter}{k}")
            page.insert_text((280, 815), f"{letter}.{at[letter]}", fontsize=10, fontname="helv")
    return doc


def make_sideways_book(path):
    """Each page stored lying on its side, with /Rotate 90 to show it upright."""
    up, out = _upright(), pymupdf.open()
    for i in range(up.page_count):
        page = out.new_page(width=H, height=W)
        page.show_pdf_page(page.rect, up, i, rotate=90)
        page.set_rotation(90)
    out.save(str(path), garbage=3, deflate=True)
    out.close()
    up.close()
    return path


@pytest.fixture(scope="module")
def plan(tmp_path_factory):
    return engine.analyze(str(make_sideways_book(tmp_path_factory.mktemp("sideways") / "economics.pdf")))


def test_the_book_is_shown_upright(tmp_path):
    with pymupdf.open(make_sideways_book(tmp_path / "b.pdf")) as doc:
        page = doc[FIRST - 1]
        assert page.rotation == 90 and page.rect.width < page.rect.height
        box = pymupdf.Rect(page.get_text("dict")["blocks"][0]["lines"][0]["bbox"])
        assert box.height > box.width                                    # stored lying down
        shown = box * page.rotation_matrix
        assert shown.width > shown.height and shown.y0 < 0.2 * H         # shown: the title line at the top


def test_exactly_the_true_starts(plan):
    got = [s.start_page for s in plan.sections if s.kind != SectionKind.FRONT_MATTER]
    assert got == sorted(true_starts())


def test_names_and_numbers(plan):
    by_page = {s.start_page: s for s in plan.sections}
    for i, (p, title) in enumerate(sorted(true_starts().items())):
        assert by_page[p].title.lower() == title.lower()
        assert by_page[p].number == (str(i + 1) if i < len(CHAPTERS) else "")


def test_most_starts_are_sure_and_nothing_is_offered_inside_a_chapter(plan):
    body = [s for s in plan.sections if s.kind != SectionKind.FRONT_MATTER]
    assert [s.title for s in body[:5] if s.certainty == Certainty.CHECK] == []
    assert plan.suggestions == []


def test_last_section_is_answers_not_a_chapter(plan):
    last = plan.sections[-1]
    assert last.title.startswith("Answers") and last.number == ""


# ---- the smaller rules the book needed ------------------------------------------------
@pytest.mark.parametrize("read, meant", [
    ("3. Demand 4.1 - 4'54", "4.1 - 4.54"),              # the dot of a chapter page read as a speck
    ("Consumer Choice 2'1 - 2.66", "2.1 - 2.66"),
    ("5. Elasticity 5.1 '5.42", "5.1 - 5.42"),           # the dash read as a speck
    ("PROJECT WORK P.1 - P.12 I I", "P.1 - P.12"),       # specks at the page edge
    ("Important Questions R;l3 - R.16", "R.13 - R.16"),  # a 1 read as l
])
def test_a_page_range_with_specks_is_still_a_page_range(read, meant):
    from splitplus.engine.evidence import _entry_line
    out = _entry_line(read)
    assert out.endswith(meant), out


@pytest.mark.parametrize("line, last", [("Demand 5.1 - 5.42", 42), ("Answers R.53 - R.58", 58), ("Demand 5.1 - 6.42", None),
                                        ("Demand 42", None), ("Demand 5.42 - 5.1", None)])
def test_the_last_page_of_a_range(line, last):
    from splitplus.engine.evidence import _range_last
    assert _range_last(line) == last


def test_first_letters_the_scan_misread():
    from collections import Counter

    from splitplus.engine.polish import _misread_first
    vocab = Counter({"cost": 90, "gost": 1, "growth": 40, "goods": 80})
    assert _misread_first("lntroduction to Gost", vocab) == "Introduction to Cost"
    assert _misread_first("lmportant Goods and Growth", vocab) == "Important Goods and Growth"


def _entries(*pdf, page=1):
    return [{"pdf": p, "page": page, "end": None, "num": str(p), "series": ""} for p in pdf]


def test_a_page_number_before_the_three_entries_above_it_is_a_misread():
    from types import SimpleNamespace

    from splitplus.engine.evidence import _dips
    book = SimpleNamespace(entries=_entries(193, 211, 233, 11, 269))      # '12. Balance of Payments ... ~9'
    assert _dips(book) == {id(book.entries[3])} and book.entries[3]["pdf"] is None
    for fine in ((193, 211, 233, 251, 269), (5, 211, 233, 11, 269), (193, 211, 233, 11, 20)):
        book = SimpleNamespace(entries=_entries(*fine))
        assert _dips(book) == set(), fine


def _clue(source, weight, kind=None, title="", number=None, note=""):
    from splitplus.engine.evidence import Clue
    return Clue(source, weight, kind, title, number, note)


def test_a_number_inside_a_name_is_not_the_chapter_number():
    from splitplus.engine.plan import score_page
    listed = _clue("contents", 0.5, "", "Microeconomics in 12 Pages", None, "contents: 'Microeconomics in 12 Pages'")
    s = score_page(533, [listed, _clue("heading", 0.6, "chapter", "Microeconomics in 12", 12, "numbered title")])
    assert s.number is None and "12 Pages" in s.title
    s = score_page(533, [_clue("contents", 0.5, "", "Cost", None, "contents: 'Cost'"),
                         _clue("heading", 0.6, "chapter", "Chapter 6 Cost", 6, "numbered title")])
    assert s.number == 6


def test_answers_of_the_test_papers_are_not_a_paper():
    from splitplus.engine.plan import score_page
    listed = _clue("contents", 0.5, "", "Answers of Revision Test Papers", None, "contents: 'Answers of Revision'")
    head = _clue("heading", 0.8, "paper", "Test Papers", 1, "paper heading")
    s = score_page(585, [listed, head])
    assert (s.kind, s.number) == ("scheme", None)
    # in a run of look-alike papers the hints are their own section, as before
    assert score_page(119, [listed, head, _clue("series", 0.45, "paper")]).kind == "paper"


def test_a_section_never_moves_onto_the_page_of_another_listed_section():
    from types import SimpleNamespace

    from splitplus.engine.plan import snap_to_headings
    tips = _clue("contents", 0.5, "chapter", "Special Tips", None, "contents: 'Special Tips'")
    answers = _clue("contents", 0.5, "chapter", "Answers", None, "contents: 'Answers'")
    head = _clue("heading", 0.8, "chapter", "Answers", None, "chapter heading")
    book = SimpleNamespace(clues={583: [tips], 585: [answers, head]}, n=590, contents_pages=set())
    snap_to_headings(book)
    assert book.clues[583] == [tips] and tips not in book.clues[585]


# ---- found by the fresh review, 12 Dec 2026: books shaped differently --------------------
W2, H2 = 595, 842
NAMES = ["Introduction", "Consumer Choice", "Demand", "Cost", "Supply", "Market Price", "Money", "Banking"]


def _body(page, seed, top=170):
    r = random.Random(seed)
    words = "the cost and supply of goods depend on price income taste buyers sellers market output labour".split()
    for y in range(top, 770, 15):
        page.insert_text((60, y), " ".join(r.choice(words) for _ in range(13)).capitalize(), fontsize=10)


def test_pages_numbered_by_unit_do_not_hide_the_second_chapter_of_a_unit(tmp_path):
    """Pages 2.1 - 2.24 are Unit 2, which holds chapters 3 and 4."""
    doc, true = pymupdf.open(), []
    for u in range(1, 5):
        for k in range(1, 25):
            page = doc.new_page(width=W2, height=H2)
            if k in (1, 13):
                true.append(doc.page_count)
                page.insert_text((60, 80), f"CHAPTER {len(true)}", fontsize=20, fontname="hebo")
                page.insert_text((60, 120), NAMES[len(true) - 1].upper(), fontsize=26, fontname="hebo")
            _body(page, f"{u}.{k}")
            page.insert_text((500, 815), f"{u}.{k}", fontsize=10)
    doc.save(str(tmp_path / "units.pdf"))
    plan = engine.analyze(str(tmp_path / "units.pdf"))
    assert [s.start_page for s in plan.sections if s.kind == SectionKind.CHAPTER] == true


def test_answers_listed_per_paper_keep_their_own_sections(tmp_path):
    """'Answers: Sample Paper 3' in the contents, 'SAMPLE PAPER 3' on its page."""
    entries = [(f"Sample Paper {p}", 8) for p in range(1, 7)] + [(f"Answers: Sample Paper {p}", 6) for p in range(1, 7)]
    doc = pymupdf.open()
    doc.new_page(width=W2, height=H2).insert_text((100, 300), "ECONOMICS", fontsize=30, fontname="hebo")
    doc.new_page(width=W2, height=H2).insert_text((220, 80), "CONTENTS", fontsize=20, fontname="hebo")
    n, starts = 0, []
    for i, (title, length) in enumerate(entries):
        doc[1].insert_text((70, 130 + 30 * i), title, fontsize=12)
        doc[1].insert_text((480, 130 + 30 * i), str(n + 1), fontsize=12)
        starts.append(n + 3)
        for j in range(length):
            n += 1
            page = doc.new_page(width=W2, height=H2)
            if j == 0:
                page.insert_text((150, 90), f"SAMPLE PAPER {i % 6 + 1}", fontsize=24, fontname="hebo")
                if i < 6:
                    page.insert_text((60, 125), "Time allowed: 3 hours          Maximum marks: 80", fontsize=11, fontname="hebo")
            _body(page, f"{i}.{j}")
            page.insert_text((290, 815), str(n), fontsize=10)
    doc.save(str(tmp_path / "answers.pdf"))
    plan = engine.analyze(str(tmp_path / "answers.pdf"))
    assert [s.start_page for s in plan.sections if s.start_page > 2] == starts


def test_lettered_pages_under_a_part_keep_their_part(tmp_path):
    """'PART A: ...' over 'DEMAND  A.11 - A.20' in capitals: in that Part."""
    parts = {"A": ("PART A: INTRODUCTORY MICROECONOMICS", ["CONSUMER CHOICE", "DEMAND AND ELASTICITY", "PRODUCTION AND COST"]),
             "B": ("PART B: INTRODUCTORY MACROECONOMICS", ["NATIONAL INCOME", "MONEY AND BANKING", "GOVERNMENT BUDGET"])}
    doc = pymupdf.open()
    doc.new_page(width=W2, height=H2).insert_text((100, 300), "ECONOMICS", fontsize=30, fontname="hebo")
    contents = doc.new_page(width=W2, height=H2)
    contents.insert_text((220, 80), "CONTENTS", fontsize=20, fontname="hebo")
    y = 130
    for k, (head, chapters) in parts.items():
        contents.insert_text((70, y), head, fontsize=13, fontname="hebo")
        y += 30
        for i, c in enumerate(chapters):
            contents.insert_text((90, y), c, fontsize=12)
            contents.insert_text((440, y), f"{k}.{i * 10 + 1} - {k}.{i * 10 + 10}", fontsize=12)
            y += 28
    for k, (_, chapters) in parts.items():
        for i, c in enumerate(chapters):
            for j in range(10):
                page = doc.new_page(width=W2, height=H2)
                if j == 0:
                    page.insert_text((60, 100), c, fontsize=26, fontname="hebo")
                _body(page, f"{k}{i}{j}")
                page.insert_text((280, 815), f"{k}.{i * 10 + j + 1}", fontsize=10)
    doc.save(str(tmp_path / "letters.pdf"))
    plan = engine.analyze(str(tmp_path / "letters.pdf"))
    got = [s.part[:6] for s in plan.sections if s.start_page > 2]
    assert got == ["Part A"] * 3 + ["Part B"] * 3
