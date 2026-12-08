"""2.1 part 1, no silent miss: a page whose own heading looks like a chapter
or paper opener, which no start rule took, is offered as a suggestion with a
plain reason. Starts and their certainty are never changed by it.

The tests go through gather, choose_starts and suggestions, so each fails if
the rule or its wiring into suggestions() is taken out.
"""
from __future__ import annotations

from splitplus.engine import evidence as ev
from splitplus.engine import plan as pl
from splitplus.engine.evidence import Clue
from tests.test_engine_round6 import book_of, filler, page, row


def _chapters(n_pages: int = 60) -> list:
    """A textbook: chapters 1-3 open on pages 5, 15 and 25."""
    pages = [filler(i) for i in range(1, n_pages + 1)]
    for no, n, t in ((5, 1, "Theory of Demand"), (15, 2, "Theory of Supply"), (25, 3, "Market Forms")):
        pages[no - 1] = page(no, [row(f"CHAPTER {n}", 0.08, 18), row(t, 0.12, 24)] + filler(no).rows)
    return pages


def _paper_top(no: int, name: str) -> object:
    """A paper's first page: its name (here mis-read by OCR, so it is not
    known as a paper) over a 'Time / Maximum Marks' block."""
    return page(no, [row(name, 0.10, 30), row("Time: 2 Hours        Maximum Marks: 40", 0.15, 13),
                     row("General Instructions:", 0.18, 13)] + filler(no).rows)


def _plan(pages, mode=None):
    b = book_of(pages)
    ev.gather(b, mode)
    starts = pl.choose_starts(b, mode)
    return b, starts, pl.suggestions(b, starts, [], False, mode)


def test_papers_the_start_rules_drop_are_offered_not_lost():
    pages = _chapters()
    for no, name in ((35, "SANfPLE PAPER 1"), (42, "SAIVfPLE PAPER 2"), (49, "SANfPLE PAPER 3")):
        pages[no - 1] = _paper_top(no, name)
    b, starts, sugg = _plan(pages)
    got = [s.page for s in starts]
    assert not {35, 42, 49} & set(got)            # too weak to be starts (unchanged by the rule)
    offered = {g.page: g for g in sugg}
    for no in (35, 42, 49):
        assert no in offered, no
        assert offered[no].kind == "sample_paper"
        assert "looks like the start of a new paper" in offered[no].why
    assert got == [5, 15, 25]


def test_the_rule_never_changes_starts_or_certainty(monkeypatch):
    pages = _chapters()
    for no, name in ((35, "SANfPLE PAPER 1"), (42, "SAIVfPLE PAPER 2"), (49, "SANfPLE PAPER 3")):
        pages[no - 1] = _paper_top(no, name)
    b, starts, with_rule = _plan(pages)
    monkeypatch.setattr(pl, "page_openers", lambda book, st: [])
    b2, starts2, without = _plan(pages)
    assert [(s.page, s.kind) for s in starts] == [(s.page, s.kind) for s in starts2]
    assert [pl.strict(s, b, {x.page for x in starts} - {s.page}) for s in starts] == \
        [pl.strict(s, b2, {x.page for x in starts2} - {s.page}) for s in starts2]
    assert {g.page for g in without} < {g.page for g in with_rule}
    assert {35, 42, 49} <= {g.page for g in with_rule} - {g.page for g in without}


def _clued(extra: dict[int, list[Clue]], n_pages: int = 60):
    """A book whose starts are pages 5, 15 and 25, with hand-made clues."""
    b = book_of([filler(i) for i in range(1, n_pages + 1)])
    for no, cl in extra.items():
        for c in cl:
            b.add(no, c)
    starts = [pl.Start(no, 0.9, {"heading": 0.9}, "chapter", t, None)
              for no, t in ((5, "Theory of Demand"), (15, "Theory of Supply"), (25, "Market Forms"))]
    return b, starts


def big(title: str, w: float = 0.5) -> Clue:
    return Clue("heading", w, "", title, None, "big title at the top")


def chap(title: str, w: float = 0.65) -> Clue:
    return Clue("heading", w, "chapter", title, None, "chapter heading")


def test_a_lone_opener_heading_is_offered():
    b, starts = _clued({40: [chap("Chapter 4 Consumer Equilibrium")], 33: [big("NATIONAL INCOME ACCOUNTING")]})
    got = {q: (t, k) for q, t, k, _ in pl.page_openers(b, starts)}
    assert got == {33: ("NATIONAL INCOME ACCOUNTING", "chapter"), 40: ("Chapter 4 Consumer Equilibrium", "chapter")}


def test_what_is_not_offered():
    b, starts = _clued({
        3: [chap("Chapter 0 Introduction")],                       # front matter: before the first start
        16: [chap("Chapter 2 Theory of Supply, continued")],       # next to a start
        30: [big("POWER BOOSTER")], 36: [big("POWER BOOSTER")], 44: [big("POWER BOOSTER")],   # recurs
        33: [chap("2.3 Price Elasticity of Demand")],              # a numbered sub-section
        38: [big("Case Based Questions")],                         # an in-chapter heading
        47: [big("COLLECTION OF DATA")], 48: [big("PRESENTATION OF DATA")],   # a run, a topic a page
        51: [big("SOLVED PAPERS", 0.4)],                           # too weak
        53: [Clue("heading", 0.65, "scheme", "ANSWERS", None, "marking scheme heading")],   # other rules
        55: [Clue("heading", 0.45, "paper", "Paper", None, "time allowed / marks at the top")],   # no series
        59: [chap("Chapter 9 Other Books by the Publisher")],      # the last two pages
    })
    assert pl.page_openers(b, starts) == []


def test_a_heading_lower_down_the_page_is_not_offered():
    b, starts = _clued({})
    b.pages[39] = page(40, [row("of the firm and the partners must settle the accounts", 0.15),
                            row("Chapter 4 Consumer Equilibrium", 0.40, 18)])
    b.add(40, Clue("heading", 0.65, "chapter", "Chapter 4 Consumer Equilibrium", 4, "chapter heading", 0.40))
    assert pl.page_openers(b, starts) == []
    b.pages[39] = page(40, [row("Chapter 4 Consumer Equilibrium", 0.10, 18)] + filler(40).rows)
    b.clues[40] = [Clue("heading", 0.65, "chapter", "Chapter 4 Consumer Equilibrium", 4, "chapter heading", 0.10)]
    assert [q for q, *_ in pl.page_openers(b, starts)] == [40]


def test_a_page_already_offered_is_not_offered_twice():
    b, starts = _clued({40: [chap("Chapter 4 Consumer Equilibrium")]})
    b.held.append((40, "Chapter 4 Consumer Equilibrium", "chapter", "held by a rule"))
    sugg = [g for g in pl.suggestions(b, starts, [], False) if g.page in (39, 40, 41)]
    assert len(sugg) == 1 and sugg[0].why == "held by a rule"
