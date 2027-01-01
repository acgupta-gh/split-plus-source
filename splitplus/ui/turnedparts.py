"""The finder's guessed part lines on pages turned after it read them (11 Dec 2026).

The part search reads each page as it is turned at that moment (finder.scan_subsections
takes the applied turns). A page turned afterwards, by him (All pages, the Pages tab, the
parts editor, Undo) or by the page checks (which finish after the part search), has its
print somewhere else: a guess measured before the turn sits in the wrong place, and with
"Parts as files" on (and no line of his in the chapter) that guess cuts the file there.
A page that was sideways when read may also hold a part heading the finder could not see.

His own lines are measured again at once (Backend._resnap_lines). For the guesses, the
turned pages are read again as they now are, the finder's own rules (finder._parts_of)
find the part headings on them, and those replace the old guesses on THOSE pages only.
Guesses elsewhere in the chapter, and his answers about them ("looks right", "not a
separate part"), stay as they were. The finder's rules are not changed.

Before that, where a section begins part-way down a turned page is measured again
(remeasure_starts, 16 Dec 2026; see the section at the end of this file).

Pure functions (no Qt): the Backend calls read_pages on a worker thread and merge on
the screen's thread.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from splitplus.log import get_logger
from splitplus.models import BookPlan, Certainty, FixKind, Section, SectionKind, SubKind, SubSection
from splitplus.subsections import finder, partnames
from splitplus.subsections.pagelines import PageLines, read_page
from splitplus.ui import partsout

log = get_logger("splitplus.ui.turnedparts")

SAME = partnames.TOP_SAME        # a line this close to another on the same page is that line (partsvm.SAME)


def turns_of(plan: BookPlan) -> dict[int, int]:
    """Each page's turn in force (degrees clockwise, 0 left out), as the finder adds them up."""
    rot: dict[int, int] = {}
    for f in plan.fixes:
        if f.applied and f.kind == FixKind.ROTATE:
            rot[f.page] = (rot.get(f.page, 0) + f.rotate_degrees) % 360
    return {p: d for p, d in rot.items() if d}


def _chapters(plan: BookPlan) -> list[Section]:
    return [s for s in plan.sections if s.kind == SectionKind.CHAPTER and s.included]


def _pairs(sections: list[Section]) -> list[tuple[Section, Section]]:
    order = sorted(sections, key=lambda s: (s.start_page, s.start_y))
    return list(zip(order, order[1:]))


def _joined_at(prev: Section, s: Section) -> bool:
    """`s` starts where `prev` ends: with the page (the finder may cut it part-way down)
    or part-way down it (the finder did). Only such a start is measured on the page."""
    p = s.start_page
    if prev.start_page >= p:
        return False
    if s.start_said and s.start_y <= 0.0:
        return False                    # he put it at the page's top
    if s.start_y > 0.0:
        return prev.end_page == p and abs(prev.end_y - s.start_y) < SAME
    return finder._adjacent(prev, s)


def stale_pages(plan: BookPlan, measured: dict[int, int]) -> list[int]:
    """Pages inside a chapter, or where a section begins right after the one before it,
    whose turn is not the one they were read under by the part search. Every such page
    counts, with a guess on it or not: turned upright, a page that was sideways may show
    a part heading, or a chapter's heading, for the first time. Left-out blank pages do not."""
    now = turns_of(plan)
    dropped = {f.page for f in plan.fixes if f.applied and f.kind == FixKind.DROP_BLANK}
    pages = {p for s in _chapters(plan) for p in range(s.start_page, s.end_page + 1)}
    pages |= {s.start_page for prev, s in _pairs(plan.sections) if _joined_at(prev, s)}
    changed = {p for p in set(now) | set(measured) if now.get(p, 0) != measured.get(p, 0)}
    return sorted((changed & pages) - dropped)


def read_pages(pdf_path: str | Path, pages: list[int], turns: dict[int, int],
               cancel=None, known: dict[tuple[int, int], PageLines] | None = None,
               ) -> tuple[dict[int, PageLines], set[int]]:
    """Worker thread: these pages read as the finder reads them, each with its turn.
    Returns (pages read, pages that could not be read). known: what was read before, by
    (page, turn) (a turn undone is not read again); what is read now is added."""
    known = {} if known is None else known
    got = {p: known[p, turns.get(p, 0)] for p in pages if (p, turns.get(p, 0)) in known}
    failed: set[int] = set()
    todo = [p for p in pages if p not in got]
    if not todo:
        return got, failed
    with pymupdf.open(str(pdf_path)) as doc:
        for p in todo:
            if cancel and cancel():
                break
            try:
                got[p] = known[p, turns.get(p, 0)] = read_page(doc[p - 1], p, turns.get(p, 0))
            except Exception:  # noqa: BLE001  one unreadable page must not stop the others
                log.warning("turned page not read again", exc_info=True, extra={"page": p})
                failed.add(p)
    return got, failed


def _sig(x: SubSection) -> tuple:
    return (x.start_page, round(x.start_y, 4), x.title, x.short, x.kind)


def merge(plan: BookPlan, pages: dict[int, PageLines], failed: set[int] | frozenset = frozenset()) -> list[int]:
    """Put the guesses found on these pages (read again after a turn) in place of the old
    guesses on them. A page that could not be read again loses its guesses: a guess that
    cannot be checked on the page as it now is must not cut it. Returns the pages whose
    guesses changed (moved, came or went)."""
    changed: set[int] = set()
    # the new guesses take the names and "cut" of their kind as the book has them (18 Dec 2026)
    rules = {**(getattr(plan, "parts_rules", None) or {}), **partnames.rules_of(plan.sections)}
    after = {id(plan.sections[i]) for i in partnames.after_of(plan.sections)}
    for s in _chapters(plan):
        turned = {p for p in set(pages) | set(failed) if s.start_page <= p <= s.end_page}
        if turned:
            changed |= _merge_chapter(s, {p: pages[p] for p in turned if p in pages}, turned, partnames.rules_for(rules, id(s) in after))
    if changed:
        finder.ask_unlike(plan.sections, only=changed)      # as the search does for the whole book
    return sorted(changed)


def _merge_chapter(s: Section, read: dict[int, PageLines], turned: set[int], rules: dict | None = None) -> set[int]:
    old = list(s.subsections)
    # his lines, guesses on other pages, and the part at the chapter's very top (it starts
    # where the chapter does: no cut measured on the page) stay as they are
    keep = [x for x in old if x.by_hand or x.start_page not in turned or partnames.at_top(s, x)]
    fresh = finder._parts_of(s, read)   # the finder's rules, on the pages read again only
    merged = sorted(keep, key=lambda x: (x.start_page, x.start_y))
    added: list[SubSection] = []
    for h in sorted((h for h in fresh if h.start_page in turned and not partnames.at_top(s, h)),
                    key=lambda x: (x.start_page, x.start_y)):
        if any(x.start_page == h.start_page and abs(x.start_y - h.start_y) < SAME for x in merged):
            continue                    # a line is there already (his wins, as in _keep_hand_parts)
        if partnames.is_dropped(s, h):
            continue                    # he removed a line here: it stays away
        before = [x for x in merged if (x.start_page, x.start_y) < (h.start_page, h.start_y)]
        # the finder's rules across pages: the same heading again ("contd."), answers after
        # objective questions, a question type inside "Objective Type Questions"...
        if finder.inside_part(before, h):
            continue
        merged.append(h)
        merged.sort(key=lambda x: (x.start_page, x.start_y))
        added.append(h)
    # ... and a bare "Answers" in the middle of a chapter is the answer key of the questions
    # above it: only the chapter's closing answers are a part (applied to new guesses only)
    merged = [x for i, x in enumerate(merged)
              if not (any(x is a for a in added) and finder.stray_answers(merged, i))]
    added = [a for a in added if any(a is x for x in merged)]
    partnames.apply_rules(added, {**(rules or {}), **partnames.chapter_rules(s)})
    if added and not any(partnames.at_top(s, x) for x in merged):
        # the chapter had no guesses before: its opening part goes with them, as the finder does
        top = fresh[0] if fresh and partnames.at_top(s, fresh[0]) else SubSection(
            s.start_page, s.start_y, SubKind.THEORY, "Theory", Certainty.SURE, finder.LEAD_WHY, "Theory")
        merged.insert(0, top)
    if [_sig(x) for x in merged] == [_sig(x) for x in old]:
        return set()
    s.subsections = merged
    partsout.carry(s, old)              # a part he left out stays left out
    partnames.give_way(s)
    merged = s.subsections
    if [_sig(x) for x in merged] == [_sig(x) for x in old]:
        return set()
    was = {(_sig(x)) for x in old if x.start_page in turned and not x.by_hand}
    now = {(_sig(x)) for x in merged if x.start_page in turned and not x.by_hand}
    return {sig[0] for sig in was ^ now}


# ------------------------------------------------- a section's own start (16 Dec 2026)
#
# The part search also measures where a chapter that begins on the page its previous
# chapter ends on really begins (finder.refine_start: part-way down, at its heading).
# That cut was kept when the page was turned later, so it sat where the print was before
# the turn: the chapter file began (and the one before ended) in the wrong place. A page
# turned upright may also show the heading for the first time. The start is measured
# again on the page as it now is; a cut that cannot be found again goes back to the top
# of the page (nothing is cut through) and the start is asked about.

LOST = ("page {p} was turned, and its heading was not found on the page as it now is: "
        "it starts with the page; check where it starts")
HIS_LINE = ("page {p} was turned and holds a part line of yours: check where it starts")


@dataclass
class StartMove:
    page: int
    old: float          # where it began on the page before the turn (0 = with the page)
    new: float
    ask: bool           # it is a doubt: he is asked about it
    text: str           # what was measured, for the section's "why"
    title: str = ""
    lost: bool = False  # the cut was not found again: it starts with the page now


def _without_part_way(why: str, p: int) -> str:
    keep = [w for w in (why or "").split("; ") if not w.startswith(f"{finder.PART_WAY} {p} ")]
    return "; ".join(keep)


def _his_line_on(prev: Section, s: Section, p: int) -> bool:
    return any(x.by_hand and x.start_page == p and not partnames.at_top(s, x) for x in prev.subsections + s.subsections)


def remeasure_starts(plan: BookPlan, pages: dict[int, PageLines],
                     failed: set[int] | frozenset = frozenset()) -> list[StartMove]:
    """Measure again where each section begins on these pages (read again after a turn).
    Changes plan in place; returns what moved (for the message and the Undo copies)."""
    moves: list[StartMove] = []
    for prev, s in _pairs(plan.sections):
        p = s.start_page
        if (p not in pages and p not in failed) or not _joined_at(prev, s):
            continue
        if _his_line_on(prev, s, p):
            # his own line was moved with the turn (Backend._resnap_lines); the start is not
            # moved under it, it is asked about
            why = HIS_LINE.format(p=p)
            if s.start_y > 0.0 and why not in (s.why or ""):
                s.certainty = Certainty.CHECK
                s.why = (s.why + "; " if s.why else "") + why
            continue
        old = s.start_y
        new, doubt = (finder.measure_start(s, pages[p]) if p in pages else None) or (0.0, False)
        if abs(new - old) < SAME:
            continue
        lost = old > 0.0 and new == 0.0
        text = LOST.format(p=p) if lost else finder.part_way_text(p, new, doubt)
        move = StartMove(p, old, new, lost or doubt, text, s.title, lost)
        _move_start(prev, s, move)
        moves.append(move)
    return moves


def apply_moves(sections: list[Section], moves: list[StartMove], his_follow: bool = False) -> None:
    """These moves on the sections, where a section still begins where it did before: the plan
    itself (the part search's answer), or a copy of it that Undo or Review keeps (the turn stays
    when an edit is undone). What each says about its own certainty stays its own.

    his_follow: a line HE drew on the page goes with the print it is on (the part search
    measured the start on the same page he drew it on). Without it a start with such a line on
    its page is not moved (a turned page: remeasure_starts asks about it instead)."""
    for m in moves:
        for prev, s in _pairs(sections):
            if s.start_page == m.page and abs(s.start_y - m.old) < SAME and _joined_at(prev, s):
                if his_follow:
                    _his_lines_follow(prev, s, m)
                elif _his_line_on(prev, s, m.page):
                    break
                _move_start(prev, s, m)
                break


def _his_lines_follow(prev: Section, s: Section, m: StartMove) -> None:
    """The start of `s` goes down its page: his lines above it are now in the section before, one
    right at it is the start itself."""
    above = [x for x in s.subsections if x.by_hand and x.start_page == m.page
             and m.old + SAME <= x.start_y < m.new - 1e-6]
    for x in above:
        if m.new - x.start_y <= partnames.DROP_NEAR:
            x.start_y = m.new
        else:
            s.subsections = [o for o in s.subsections if o is not x]
            prev.subsections = prev.subsections + [x]


def _move_start(prev: Section, s: Section, m: StartMove) -> None:
    p, y = m.page, m.new
    for x in s.subsections:
        if x.start_page == p and abs(x.start_y - m.old) < SAME:
            x.start_y = y               # the chapter's opening part begins with it
    s.start_y = y
    s.start_said = s.start_said and y > 0.0     # (not found on the turned page: his place is gone, it is measured again)
    s.why = _without_part_way(s.why, p)
    finder.mark_start(s, m.text, m.ask)
    if y > 0.0:
        prev.end_page, prev.end_y = p, y
    else:
        prev.end_page, prev.end_y = p - 1, 1.0
    # guesses now outside their chapter go (his lines never: see apply_moves); the
    # turned page's own guesses are looked for again by merge
    prev.subsections = [x for x in prev.subsections if x.by_hand or x.start_page < p
                        or (x.start_page == p and y > 0.0 and x.start_y < y - 1e-6)]
    s.subsections = [x for x in s.subsections if x.by_hand or (x.start_page, x.start_y) >= (p, y - 1e-6)]
