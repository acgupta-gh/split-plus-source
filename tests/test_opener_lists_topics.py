"""A chapter that was lost without a word (1 Jan 2027). Volume 2 of a book opens, two pages after
its contents page, on a chapter whose first page lists its own topics with their page numbers
(8.1, 8.2 ... 8.19). That page was taken for a second contents page, where no chapter may begin:
160 pages went into "Front matter", called sure, and nothing was asked.

Made-up book ("JKL"), generated in tmp_path. Two things are held here: the chapter is found, and
a chapter the contents page lists is never missing without a question."""
from __future__ import annotations

import random

import pymupdf
import pytest

import splitplus.engine as engine
from splitplus.engine import ranges
from splitplus.models import Certainty, ListedChapter, Section, SectionKind

W, H = 595, 842
WORDS = ("data table value class item group series total range width count point line figure sample survey method "
         "source number size share rate index change month year city family income price output").split()
TOPICS = ["Meaning and Features of a Survey", "Difference between Survey and Census", "Types of Surveys Explained",
          "Categories of Respondents", "Choosing the Sample Size", "Meaning of Sampling Error",
          "Kinds of Questions Asked", "Preparing the Answer Sheet", "Collecting the Answer Sheets"]


def _body(page, seed: str, y: float = 160) -> None:
    rnd = random.Random(seed)
    while y < 770:
        page.insert_text((60, y), " ".join(rnd.choice(WORDS) for _ in range(13)).capitalize(), fontsize=10, fontname="helv")
        y += 15


def book(path, *, chapters=((8, "Surveys and Samples", 40), (9, "Index Numbers", 30)), topics=True, word="") -> dict[int, int]:
    """Title page, blank, contents, its blank back, then the chapters. Returns {number: first page}."""
    doc = pymupdf.open()
    doc.new_page(width=W, height=H).insert_text((130, 300), "STATISTICS FOR CLASS XI", fontsize=26, fontname="hebo")
    doc.new_page(width=W, height=H)
    page = doc.new_page(width=W, height=H)
    page.insert_text((230, 80), "CONTENTS", fontsize=20, fontname="hebo")
    for i, (c, name, n) in enumerate(chapters):
        page.insert_text((70, 150 + 34 * i), f"{c}. {name}", fontsize=12, fontname="helv")
        page.insert_text((440, 150 + 34 * i), f"{c}.1 - {c}.{n}", fontsize=12, fontname="helv")
    page.insert_text((70, 150 + 34 * len(chapters)), "Past Examinations and Sample Papers", fontsize=12, fontname="helv")
    page.insert_text((440, 150 + 34 * len(chapters)), "P.1 - P.12", fontsize=12, fontname="helv")
    doc.new_page(width=W, height=H)
    first = {}
    for c, name, n in chapters:
        first[c] = doc.page_count + 1
        for k in range(1, n + 1):
            page = doc.new_page(width=W, height=H)
            if k == 1:
                page.insert_text((60, 60), "CHAPTER", fontsize=16, fontname="hebo")
                page.insert_text((80, 90), str(c), fontsize=26, fontname="hebo")
                page.insert_text((190, 76), name, fontsize=24, fontname="hebo")
                y = 130
                if topics:
                    page.insert_text((220, y), word or "Learning Objectives", fontsize=13, fontname="hebo")
                    for i, t in enumerate(TOPICS):
                        y += 17
                        page.insert_text((70, y), t, fontsize=10, fontname="helv")
                        page.insert_text((500, y), f"{c}.{1 + 2 * i}", fontsize=10, fontname="helv")
                _body(page, f"{c}.{k}", y + 30)
                continue
            head = f"{c}.{k}  Statistics for Class XI" if k % 2 == 0 else f"Chapter {c} . {name}  {c}.{k}"
            page.insert_text((60 if k % 2 == 0 else 330, 40), head, fontsize=9, fontname="helv")
            _body(page, f"{c}.{k}", 80)
    for k in range(1, 13):
        page = doc.new_page(width=W, height=H)
        if k == 1:
            page.insert_text((60, 90), "Past Examinations and Sample Papers", fontsize=24, fontname="hebo")
        page.insert_text((60, 40), f"P.{k}", fontsize=9, fontname="helv")
        _body(page, f"P.{k}", 130)
    doc.save(path)
    return first


@pytest.mark.parametrize("word", ["", "Chapter Contents", "CONTENTS"])
def test_a_chapter_whose_first_page_lists_its_topics_is_found(tmp_path, word):
    first = book(tmp_path / "jkl.pdf", word=word)
    plan = engine.analyze(tmp_path / "jkl.pdf")
    got = {s.number: (s.start_page, s.title, s.certainty) for s in plan.sections if s.number}
    assert got == {"8": (first[8], "Surveys and Samples", Certainty.SURE), "9": (first[9], "Index Numbers", Certainty.SURE)}
    assert [s.end_page for s in plan.sections if s.kind == SectionKind.FRONT_MATTER] == [first[8] - 1]
    assert [(c.number, c.page) for c in plan.listed if c.number] == [("8", first[8]), ("9", first[9])]
    assert len(plan.listed) == 3                                      # the topics are no chapters
    assert plan.mismatch == "" and plan.suggestions == []


def test_without_the_topics_it_was_right_and_still_is(tmp_path):
    first = book(tmp_path / "jkl.pdf", topics=False)
    plan = engine.analyze(tmp_path / "jkl.pdf")
    assert [s.start_page for s in plan.sections if s.number] == [first[8], first[9]]


def test_a_second_contents_page_about_one_chapter_only_is_still_a_contents_page(tmp_path):
    """A long list names every topic: its second page may hold topics of one chapter only."""
    doc = pymupdf.open()
    doc.new_page(width=W, height=H).insert_text((130, 300), "STATISTICS FOR CLASS XI", fontsize=26, fontname="hebo")
    lists = [["1. Surveys and Samples  1.1"] + [f"{t}  1.{2 + i}" for i, t in enumerate(TOPICS)],
             ["2. Index Numbers  2.1"] + [f"{t}  2.{2 + i}" for i, t in enumerate(TOPICS)]]
    for n, lines in enumerate(lists):
        page = doc.new_page(width=W, height=H)
        if n == 0:
            page.insert_text((230, 80), "CONTENTS", fontsize=20, fontname="hebo")
        for i, t in enumerate(lines):
            name, no = t.rsplit("  ", 1)
            page.insert_text((70, 130 + 20 * i), name, fontsize=11, fontname="helv")
            page.insert_text((500, 130 + 20 * i), no, fontsize=11, fontname="helv")
    for c, name in ((1, "Surveys and Samples"), (2, "Index Numbers")):
        for k in range(1, 25):
            page = doc.new_page(width=W, height=H)
            if k == 1:
                page.insert_text((60, 80), f"CHAPTER {c}", fontsize=18, fontname="hebo")
                page.insert_text((60, 115), name, fontsize=24, fontname="hebo")
            else:
                page.insert_text((60, 40), f"{c}.{k}  Statistics for Class XI", fontsize=9, fontname="helv")
            _body(page, f"{c}.{k}", 150)
    doc.save(tmp_path / "two.pdf")
    seen = []
    real = engine.fit.listed_chapters
    try:
        engine.fit.listed_chapters = lambda b: (seen.append(sorted(b.contents_pages)), real(b))[1]
        plan = engine.analyze(tmp_path / "two.pdf")
    finally:
        engine.fit.listed_chapters = real
    assert seen == [[2, 3]]
    assert [s.start_page for s in plan.sections if s.kind == SectionKind.CHAPTER] == [4, 28]


# ---------------------------------------------------------------- never without a word

def _sec(a, b, number="", title="", kind=SectionKind.CHAPTER):
    return Section(a, b, kind, title or f"Name {number}", number=number, certainty=Certainty.SURE)


def test_a_short_list_that_lacks_a_chapter_says_so():
    """Two chapters listed, one found: nothing was said, because the list had fewer than three."""
    listed = [ListedChapter("8", "Name eight", "8.1 - 8.160", None, 160), ListedChapter("9", "Name nine", "9.1 - 9.92", 167, 92)]
    plan = [_sec(1, 166, kind=SectionKind.FRONT_MATTER), _sec(167, 258, "9", "Name nine")]
    assert "chapter 8" in ranges.check_plan(plan, listed)
    assert ranges.check_plan([_sec(1, 6, kind=SectionKind.FRONT_MATTER), _sec(7, 166, "8", "Name eight"), plan[1]],
                             [ListedChapter("8", "Name eight", "8.1 - 8.160", 7, 160), listed[1]]) == ""


def test_a_listed_chapter_with_no_start_is_always_asked_about(tmp_path, monkeypatch):
    """Whatever makes the finder lose a chapter (here it is simply taken away), the contents page's word
    for it reaches him as a question, and so does the long stretch of pages before the first chapter."""
    real = engine.choose_starts
    monkeypatch.setattr(engine, "choose_starts", lambda *a: [s for s in real(*a) if s.number != 8])
    first = book(tmp_path / "jkl.pdf")
    plan = engine.analyze(tmp_path / "jkl.pdf")
    assert first[8] not in {s.start_page for s in plan.sections}, "the fault this test needs did not happen"
    assert any("Surveys and Samples" in g.title for g in plan.suggestions)
    assert "chapter 8" in plan.mismatch
    front = plan.sections[0]
    assert front.kind == SectionKind.FRONT_MATTER and front.certainty == Certainty.CHECK and "44 pages" in front.why


def test_ordinary_front_pages_are_not_asked_about(tmp_path):
    book(tmp_path / "jkl.pdf")
    front = engine.analyze(tmp_path / "jkl.pdf").sections[0]
    assert front.kind == SectionKind.FRONT_MATTER and front.certainty == Certainty.SURE and front.why == ""


# ---------------------------------------------------------------- two more ways a listed chapter was lost

def test_the_end_of_a_range_is_not_taken_for_its_start():
    def entry(title, num, dash=False, last=None):
        return {"title": title, "series": "", "num": num, "dash": dash, "last": last}
    chapters = [entry("1. Surveys and Samples", "1.76"), entry("2. Index Numbers", "2.1", True, 18), entry("3. Averages", "3.50")]
    engine.ev._ends_for_starts(chapters)
    assert [(e["num"], e["last"]) for e in chapters] == [("1.1", 76), ("2.1", 18), ("3.1", 50)]
    scraps = [entry("1. Surveys 1)", "1.76"), entry("2. Index Numbers (Base 2)", "2.18"), entry("3. Averages since 3", "3.50")]
    engine.ev._ends_for_starts(scraps)
    assert [e["title"] for e in scraps] == ["1. Surveys", "2. Index Numbers (Base 2)", "3. Averages since 3"]
    topics = [entry("1. Surveys", "1.1"), entry("2. Kinds of Surveys", "1.4"), entry("3. Nature of Averages", "3.5"),
              entry("4. Kinds of Averages", "3.9"), entry("2. Index Numbers", "2.1"), entry("2. Weights", "2.7")]
    before = [dict(e) for e in topics]
    engine.ev._ends_for_starts(topics)
    assert topics == before                                   # topics inside chapters stay where they are


def test_a_chapter_is_never_moved_onto_the_contents_page(tmp_path):
    """No page numbers to read: the list's lengths place the chapters, and the page before chapter 1
    "prints its title" because it is the contents page."""
    doc = pymupdf.open()
    names = [("Surveys and Samples", 1, "Collecting What We Need"), ("Index Numbers", 13, "Index Numbers"),
             ("Averages and Their Uses", 27, "Averages and Their Uses"), ("Correlation Explained", 38, "Correlation Explained")]
    page = doc.new_page(width=W, height=H)
    page.insert_text((230, 80), "CONTENTS", fontsize=20, fontname="hebo")
    for i, (name, at, _) in enumerate(names):
        page.insert_text((70, 150 + 30 * i), f"{i + 1}. {name}", fontsize=12, fontname="helv")
        page.insert_text((500, 150 + 30 * i), str(at), fontsize=12, fontname="helv")
    for k in range(1, 51):
        page = doc.new_page(width=W, height=H)
        own = next((t for _, at, t in names if at == k), "")
        if own:
            page.insert_text((60, 90), own, fontsize=24, fontname="hebo")
        _body(page, f"x{k}", 130)
    doc.save(tmp_path / "plain.pdf")
    plan = engine.analyze(tmp_path / "plain.pdf")
    assert [s.start_page for s in plan.sections if s.kind == SectionKind.CHAPTER] == [2, 14, 28, 39]
    assert [c.page for c in plan.listed] == [2, 14, 28, 39]


def test_a_few_misread_page_numbers_are_no_part_that_starts_again():
    """Parts A and B, one numbering through the book: four misread numbers put chapter 1 on page 91 for page 8."""
    from types import SimpleNamespace
    entries = [{"series": "", "num": str(n), "page": 2} for n in (4, 18, 48, 75, 110)]
    good = [("", q + 10, q) for q in range(9, 90)]
    book = SimpleNamespace(entries=entries, folios=good + [("", 20, 93), ("", 22, 95), ("", 25, 98), ("", 9, 82)])
    assert engine.ev._numbered_once(book, [2])
    again = entries + [{"series": "", "num": "1", "page": 2}]                      # Part B really starts at 1 again
    assert not engine.ev._numbered_once(SimpleNamespace(entries=again, folios=good), [2])
    half = [("", q, q + 5) for q in range(1, 60)] + [("", q, q + 70) for q in range(1, 62)]     # two real runs
    assert not engine.ev._numbered_once(SimpleNamespace(entries=entries, folios=half + [("", 3, 200)] * 5), [2])


def test_a_box_headed_contents_does_not_make_a_listed_chapter_a_front_page():
    from splitplus.engine.evidence import Clue
    from splitplus.engine.plan import score_page
    box = Clue("heading", 0.55, "front", "Contents", None, "front heading")

    def listed(title):
        return Clue("contents", 0.5, "", title, None, f"contents: '{title}'")
    assert score_page(6, [box, listed("1. Fundamentals of Sampling")]).kind == "chapter"
    for front in ("1. Syllabus 2026-27", "1. Curriculum 2026-27", "1. Latest School Syllabus"):
        assert score_page(6, [box, listed(front)]).kind == "front"
    assert score_page(6, [box, listed("Fundamentals of Sampling")]).kind == "front"        # no number: as before
    assert score_page(6, [box]).kind == "front"


def _book(path, contents, pages):
    """A PDF: contents = [(text, number)], pages = [(title, printed page number)]; '' = none."""
    doc = pymupdf.open()
    page = doc.new_page(width=W, height=H)
    page.insert_text((230, 80), "CONTENTS", fontsize=20, fontname="hebo")
    for i, (text, no) in enumerate(contents):
        page.insert_text((70, 130 + 26 * i), text, fontsize=12, fontname="helv")
        page.insert_text((490, 130 + 26 * i), no, fontsize=12, fontname="helv")
    for k, (title, no) in enumerate(pages):
        page = doc.new_page(width=W, height=H)
        if title:
            page.insert_text((60, 100), title, fontsize=24, fontname="hebo")
        _body(page, f"x{k}", 140)
        page.insert_text((290, 815), no, fontsize=10, fontname="helv")
    doc.save(path)
    plan = engine.analyze(path)
    return ([(s.start_page, s.number) for s in plan.sections if s.kind == SectionKind.CHAPTER],
            [(c.page, c.number) for c in plan.listed if c.number])


def test_a_list_that_prints_only_where_chapters_end(tmp_path):
    names, lengths = ("Surveys and Samples", "Index Numbers", "Averages and Spread"), (14, 11, 12)
    pages = [(n if k == 1 else "", f"{c}.{k}") for c, (n, m) in enumerate(zip(names, lengths), 1) for k in range(1, m + 1)]
    got = _book(tmp_path / "ends.pdf", [(f"{c}. {n}", f"{c}.{m}") for c, (n, m) in enumerate(zip(names, lengths), 1)], pages)
    want = [(2, "1"), (16, "2"), (27, "3")]
    assert got == (want, want)


def test_misread_page_numbers_do_not_push_chapter_one_to_the_back(tmp_path):
    """The book's first pages are not in the PDF (printed 9 is page 3), and five misread numbers look like a Part that
    starts again on page 30: 'Circulars 2' and 'Syllabus 5' landed there, and chapter 1 behind them."""
    starts = {3: "Surveys and Samples", 15: "Index Numbers", 26: "Averages and Spread", 41: "Correlation Explained", 52: "Time Series"}
    pages = [(starts.get(p, ""), str(p - 24) if 30 <= p <= 34 else str(p + 6)) for p in range(2, 64)]
    n = list(starts.items())
    got = _book(tmp_path / "parts.pdf", [("Latest Circulars", "2"), ("New Rules for the Year", "5"), ("PART A: STATISTICS", "")]
                + [(f"{i}. {t}", str(p + 6)) for i, (p, t) in enumerate(n[:3], 1)] + [("PART B: ANALYSIS", "")]
                + [(f"{i}. {t}", str(p + 6)) for i, (p, t) in enumerate(n[3:], 4)], pages)
    want = [(3, "1"), (15, "2"), (26, "3"), (41, "4"), (52, "5")]
    assert got == (want, want)


def test_the_number_the_list_and_the_page_numbers_agree_on():
    from splitplus.engine.evidence import Clue
    from splitplus.engine.plan import score_page

    def at(listed, printed):
        return score_page(7, [Clue("heading", 0.75, "chapter", "CHAPTERI", 1, "chapter heading"),
                              Clue("contents", 0.5, "", f"{listed}. Index Numbers", listed, "contents: 'x'"),
                              Clue("folio", 0.45, "chapter", f"Chapter {printed}", printed, "restart")]).number
    assert at(9, 9) == 9 and at(9, 8) == 1 and at(1, 1) == 1


def test_a_page_before_a_short_contents_list_is_no_chapter():
    """Two listed chapters, both placed: the syllabus page before the list is front matter, as with a long list."""
    from types import SimpleNamespace
    from splitplus.engine.plan import _all_placed

    def says(*entries):
        return _all_placed(SimpleNamespace(entries=[{"title": t, "pdf": p} for t, p in entries]))
    assert says(("8. Surveys", 7), ("9. Index Numbers", 167), ("Past Papers", None))
    assert not says(("8. Surveys", 7), ("9. Index Numbers", None)) and not says(("8. Surveys", 7))
