"""Safety first (Dec 2026): a SURE start is never shown to him, so it must be
right. A start is SURE only when two independent kinds of evidence agree on
that exact page (bookmark, contents entry through printed page numbers, the
page's own heading), and no page next to it competes for the same section.
Contents entries and bookmarks the engine could not place become suggestions.

Every book is made in tmp_path with PyMuPDF; nothing of his is read.
"""
from __future__ import annotations

import pymupdf

from splitplus.engine import analyze
from splitplus.models import BookPlan, Certainty, SectionKind
from tests.test_engine import CHAPTERS, H, W, assert_tiles, body, chrome, opener, textbook


def _chapters(plan):
    return [s for s in plan.sections if s.kind == SectionKind.CHAPTER]


def test_a_heading_alone_is_check_and_heading_plus_contents_is_sure(tmp_path):
    """The same chapters: with only their headings every start is CHECK, saying
    that nothing else confirms it; with a contents list whose page numbers map
    to the openers, every start is SURE."""
    plain = tmp_path / "plain.pdf"
    starts = textbook(plain)
    plan = analyze(plain)
    assert_tiles(plan)
    chapters = _chapters(plan)
    assert [s.start_page for s in chapters] == list(starts.values())
    assert all(s.certainty == Certainty.CHECK for s in chapters)
    assert all("Only a heading printed on the page" in s.why for s in chapters)

    listed = tmp_path / "listed.pdf"
    starts = textbook(listed, contents=True)
    plan = analyze(listed)
    assert_tiles(plan)
    chapters = _chapters(plan)
    assert [s.start_page for s in chapters] == list(starts.values())
    assert all(s.certainty == Certainty.SURE for s in chapters)


def test_a_bookmark_alone_is_check_and_bookmark_plus_heading_is_sure(tmp_path):
    """Bookmarks on openers that print no heading (the title at body size) are
    one signal: CHECK. With the headings printed, bookmark and heading agree: SURE."""
    bare = tmp_path / "bare.pdf"
    starts = textbook(bare, headings=False, bookmarks="chapters")
    plan = analyze(bare)
    assert_tiles(plan)
    chapters = _chapters(plan)
    assert [s.start_page for s in chapters] == list(starts.values())
    assert all(s.certainty == Certainty.CHECK and "bookmark" in s.why for s in chapters)

    full = tmp_path / "full.pdf"
    starts = textbook(full, bookmarks="chapters")
    plan = analyze(full)
    chapters = _chapters(plan)
    assert [s.start_page for s in chapters] == list(starts.values())
    assert all(s.certainty == Certainty.SURE for s in chapters)


def _unit_page_book(path) -> tuple[dict, int]:
    """A listed, headed textbook where a 'UNIT II / This unit contains' page,
    full of text (so it is not taken as a divider), sits straight before
    chapter 3's opener. Returns ({title: opener page}, unit page)."""
    doc = pymupdf.open()
    doc.new_page(width=W, height=H).insert_text((80, 300), "Double Entry Book Keeping", fontsize=28)
    toc = doc.new_page(width=W, height=H)
    toc.insert_text((60, 90), "CONTENTS", fontsize=20)
    starts, printed, unit = {}, 1, 0
    plan = []
    for i, (title, n) in enumerate(CHAPTERS, 1):
        if i == 3:
            plan.append(("unit", printed))
            printed += 1
        plan.append((i, title, n, printed))
        printed += n
    y = 140
    for item in plan:
        if item[0] == "unit":
            continue
        i, title, _, first = item
        toc.insert_text((60, y), f"{i}. {title}", fontsize=11)
        toc.insert_text((480, y), str(first), fontsize=11)
        y += 24
    printed = 1
    for item in plan:
        if item[0] == "unit":
            page = doc.new_page(width=W, height=H)
            page.insert_text((60, 90), "UNIT II", fontsize=14)
            page.insert_text((60, 120), "This unit contains", fontsize=11)
            body(page, 150)
            chrome(page, "", printed)
            unit = page.number + 1
            printed += 1
            continue
        i, title, n, _ = item
        for k in range(n):
            page = doc.new_page(width=W, height=H)
            if k == 0:
                opener(page, i, title)
                starts[title] = page.number + 1
                chrome(page, "", printed)
            else:
                body(page)
                chrome(page, title, printed)
            printed += 1
    doc.save(str(path))
    doc.close()
    return starts, unit


def test_a_unit_page_before_the_opener_makes_the_start_check(tmp_path):
    """Off-by-one guard: the page before chapter 3's opener is a Unit page
    that may open the chapter (his rule puts such a start on the unit page).
    The start is CHECK and the why names that page; the others stay SURE."""
    pdf = tmp_path / "unit.pdf"
    starts, unit = _unit_page_book(pdf)
    plan = analyze(pdf)
    assert_tiles(plan)
    by_page = {s.start_page: s for s in plan.sections}
    third = starts[CHAPTERS[2][0]]
    flagged = by_page[third]
    assert flagged.certainty == Certainty.CHECK and f"Page {unit} before it" in flagged.why
    others = [starts[t] for t, _ in CHAPTERS if t != CHAPTERS[2][0]]
    assert all(by_page[p].certainty == Certainty.SURE for p in others)


def test_neighbour_rule_on_a_bare_book():
    """The rule itself, on hand-made clues: a contents entry and a heading on
    page 6 make it SURE; the same with a chapter heading for the same chapter
    on page 7 (a picture opener and the chapter's first text page) is CHECK."""
    from splitplus.engine.evidence import Clue
    from splitplus.engine.plan import Start, strict
    from tests.test_engine import _bare_book

    book = _bare_book()
    mapped = Clue("contents", 0.5, "chapter", "Theory Base of Accounting", 2, "contents: 'Theory Base of Accounting'")
    head = Clue("heading", 0.6, "chapter", "Theory Base of Accounting", 2, "chapter heading")
    book.add(6, mapped)
    book.add(6, head)
    s = Start(6, 0.8, {"contents": 0.5, "heading": 0.6}, "chapter", "Theory Base of Accounting", 2, [mapped, head])
    assert strict(s, book, {6}) == (Certainty.SURE, "")
    book.add(7, Clue("heading", 0.6, "chapter", "Chapter 2", 2, "chapter heading"))
    cert, why = strict(s, book, {6})
    assert cert == Certainty.CHECK and "Page 7 after it" in why
    # a heading alone on the page, or a folio restart with it, is not two signals
    lone = _bare_book()
    lone.add(6, head)
    lone.add(6, Clue("folio", 0.45, "chapter", "Chapter 2", 2, "printed pages restart at 2.1"))
    cert, why = strict(Start(6, 0.8, {"heading": 0.6, "folio": 0.45}, "chapter", "T", 2, [head]), lone, {6})
    assert cert == Certainty.CHECK and why.startswith("Only a heading")


def _lost_entry_book(path) -> tuple[dict, int]:
    """Contents with page numbers; chapter 3's opener prints its title at body
    size (no heading), and its contents line carries a misprinted number (the
    last page of the chapter). Returns ({title: opener page}, chapter 3's opener page)."""
    doc = pymupdf.open()
    doc.new_page(width=W, height=H).insert_text((80, 300), "Double Entry Book Keeping", fontsize=28)
    toc = doc.new_page(width=W, height=H)
    toc.insert_text((60, 90), "CONTENTS", fontsize=20)
    front = 2
    starts, printed = {}, 1
    for title, n in CHAPTERS:
        starts[title] = front + printed
        printed += n
    y = 140
    for i, (title, _) in enumerate(CHAPTERS, 1):
        toc.insert_text((60, y), f"{i}. {title}", fontsize=11)
        toc.insert_text((480, y), "18" if i == 3 else str(starts[title] - front), fontsize=11)
        y += 24
    printed = 1
    for i, (title, n) in enumerate(CHAPTERS, 1):
        for k in range(n):
            page = doc.new_page(width=W, height=H)
            if k == 0 and i != 3:
                opener(page, i, title)
                chrome(page, "", printed)
            elif k == 0:
                page.insert_text((60, 110), title, fontsize=10)
                body(page, 150)
                chrome(page, "", printed)
            else:
                body(page)
                chrome(page, title, printed)
            printed += 1
    doc.save(str(path))
    doc.close()
    return starts, starts[CHAPTERS[2][0]]


def test_a_contents_entry_with_no_start_becomes_a_suggestion(tmp_path):
    """The engine cannot place chapter 3 (no heading, its page number points
    at the wrong page): it is not a start, but a suggestion at the page that
    prints its title, and a saved plan keeps it."""
    pdf = tmp_path / "lost.pdf"
    starts, lost = _lost_entry_book(pdf)
    plan = analyze(pdf)
    assert_tiles(plan)
    assert lost not in {s.start_page for s in plan.sections}
    hits = [g for g in plan.suggestions if g.page == lost]
    assert len(hits) == 1, plan.suggestions
    g = hits[0]
    assert g.source == "contents" and g.kind == "chapter" and g.why
    assert "recordingoftransactions" in g.title.lower().replace(" ", "")
    # the chapters it did place are not suggested again
    assert not {g.page for g in plan.suggestions} & ({s.start_page for s in plan.sections} - {1})
    again = BookPlan.from_dict(plan.to_dict())
    assert again.suggestions == plan.suggestions


def test_short_sections_are_check():
    """A one- or two-page section (a Unit page taken for a start before its
    first chapter), the section after it, and a run of three very short
    sections (a page of concept maps per chapter) are never SURE."""
    from splitplus.engine.plan import short_run
    from tests.test_engine import _bare_book

    book = _bare_book()            # 20 pages
    assert short_run(book, 4, {4, 10, 16}) == ""
    assert "only 2 pages long" in short_run(book, 4, {4, 6, 16})
    assert "section before it (page 4)" in short_run(book, 6, {4, 6, 16})
    assert "several very short sections" in short_run(book, 9, {3, 6, 9, 12})


def _inner_parts_book(path) -> int:
    """Chapters numbered by chapter (1.1, 2.1 ...) on the contents list, each
    with its own 'Questions with Answers' line inside it, whose title heads its
    page. Returns the first such page."""
    doc = pymupdf.open()
    doc.new_page(width=W, height=H).insert_text((80, 300), "Introductory Macroeconomics", fontsize=28)
    toc = doc.new_page(width=W, height=H)
    toc.insert_text((60, 70), "CONTENTS", fontsize=20)
    y = 110
    for i, (title, _) in enumerate(CHAPTERS, 1):
        toc.insert_text((60, y), f"{i}. {title}", fontsize=12)
        toc.insert_text((470, y), f"{i}.1", fontsize=12)
        toc.insert_text((80, y + 18), "Questions with Answers", fontsize=10)
        toc.insert_text((470, y + 18), f"{i}.5", fontsize=10)
        y += 40
    first = 0
    for i, (title, _) in enumerate(CHAPTERS, 1):
        for k in range(1, 8):
            page = doc.new_page(width=W, height=H)
            if k == 1:
                opener(page, i, title)
            elif k == 5:
                page.insert_text((60, 90), "Questions with Answers", fontsize=16)
                body(page, 130)
                first = first or page.number + 1
            else:
                body(page)
            chrome(page, "" if k == 1 else title, None)
            page.insert_text((W - 60, H - 30), f"{i}.{k}", fontsize=9)
    doc.save(str(path))
    doc.close()
    return first


def test_a_part_listed_inside_a_chapter_is_not_split_nor_asked(tmp_path):
    """'Questions with Answers' listed under each chapter (inside its pages)
    is not a start. Its page is printed c.5 of a chapter whose c.1 is a start,
    so it is a part of that chapter (the part search makes it a bookmark), and
    since 8 Dec 2026 it is no longer offered as a possible chapter either."""
    pdf = tmp_path / "inner.pdf"
    first = _inner_parts_book(pdf)
    plan = analyze(pdf)
    assert_tiles(plan)
    assert first not in {s.start_page for s in plan.sections}
    offered = {g.page for g in plan.suggestions if "questionswithanswers" in g.title.lower().replace(" ", "")}
    assert first not in offered, plan.suggestions
