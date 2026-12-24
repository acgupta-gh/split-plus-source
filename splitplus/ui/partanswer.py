"""The part search's answer put into the plan, and into the copies of it (22 Dec 2026).

The search works on a copy of the plan for up to two minutes while he goes on editing. Its
answer used to REPLACE the sections, so a number he typed meanwhile was lost, and every
rename or "looks right" made it start over. Now only what the search found goes into the
sections as they are now: where a chapter begins part-way down a page, and its parts.

The copies that can become the plan again (Undo's, Redo's, Review's Cancel) get the same:
else Ctrl+Z of a rename also took back the measured starts, without a word, and the end of
one chapter was exported in the next one's file.

Pure functions (no Qt), called on the screen's thread.
"""
from __future__ import annotations

import copy

from splitplus.models import BookPlan, Certainty, Section, SectionKind
from splitplus.subsections import finder, partnames
from splitplus.ui import partsout
from splitplus.ui.turnedparts import SAME, StartMove, apply_moves


def shape_of(sections: list[Section]) -> list[tuple]:
    """What a part search depends on: which pages each section holds. If this changed while it
    ran, its answer does not fit; names, numbers and his "looks right" do not matter to it."""
    return [(s.start_page, s.end_page, s.kind, s.included, s.start_y, s.end_y) for s in sections]


def plan_shape(plan: BookPlan) -> list[tuple]:
    return shape_of(plan.sections)


def keep_hand_parts(current: list[Section], found: list[Section], rules: dict | None = None) -> None:
    """Make the parts in `found` (the search's answer) the ones `current` should have. The lines
    HE drew while it ran (by_hand) are carried over, and a guess that is the same part gives way
    to his (partnames.give_way). (found and current have the same shape.)
    And what he decided about parts stays (18 Dec 2026): a guess where he removed a line
    stays away, a chapter where only his lines cut keeps that, and the new guesses take the
    names and "cut" of their kind as the book has them now (rules: from his last export,
    under what the parts carry now). A guess he said "looks right" to, found again, is not
    asked about again."""
    now = {**(rules or {}), **partnames.rules_of(current)}
    for cur, new in zip(current, found):
        new.hand_only, new.dropped_parts = cur.hand_only, list(cur.dropped_parts or [])
        new.keep_whole = cur.keep_whole
        hand = [x for x in cur.subsections if x.by_hand]
        at = {(x.start_page, round(x.start_y, 4)) for x in hand}
        rest = [x for x in new.subsections if (x.start_page, round(x.start_y, 4)) not in at
                and (partnames.at_top(new, x) or not partnames.is_dropped(new, x))]
        sure = {(x.start_page, round(x.start_y, 4), partnames.key_of(x)): x.answered for x in partnames.guesses(cur)
                if x.certainty == Certainty.SURE}
        for x in rest:
            at_x = (x.start_page, round(x.start_y, 4), partnames.key_of(x))
            if at_x in sure:
                x.certainty, x.answered = Certainty.SURE, sure[at_x]     # (what he answered is recorded at the export)
        partnames.apply_rules(rest, {**now, **partnames.chapter_rules(cur)})
        for x in rest:
            x.left_out = False
        new.subsections = sorted(hand + rest, key=lambda x: (x.start_page, x.start_y))
        # a part he left out is left out where it is found now (24 Dec 2026)
        new.first_left_out, new.left_out_at = cur.first_left_out, list(cur.left_out_at or [])
        partsout.carry(new, cur.subsections)
        partnames.give_way(new)


def moves_of(searched: list[Section], found: list[Section]) -> list[StartMove]:
    """Which starts the search measured part-way down their page, and what it said of each."""
    out = []
    for was, new in zip(searched, found):
        if abs(new.start_y - was.start_y) < 1e-9:
            continue
        text = new.why
        if was.why and text.startswith(was.why):
            text = text[len(was.why):].removeprefix("; ")
        ask = text.endswith(finder.CHECK_CUT) or (new.certainty == Certainty.CHECK != was.certainty)
        out.append(StartMove(new.start_page, was.start_y, new.start_y, ask, text, new.title))
    return out


def take(current: list[Section], found: list[Section], searched: list[Section],
         rules: dict | None = None) -> list[StartMove]:
    """Put the search's answer into `current`, which still has the shape it was asked about
    (`searched`). Only where sections begin and their parts change; returns the starts moved."""
    moves = moves_of(searched, found)
    apply_moves(current, moves, his_follow=True)
    keep_hand_parts(current, found, rules)
    for cur, new in zip(current, found):
        cur.start_page, cur.start_y, cur.end_page, cur.end_y = new.start_page, new.start_y, new.end_page, new.end_y
        cur.subsections, cur.dropped_parts = new.subsections, new.dropped_parts
        cur.first_left_out, cur.left_out_at = new.first_left_out, new.left_out_at
    partsout.rehome(current)
    return moves


def into_copy(copied: list[Section], live: list[Section], moves: list[StartMove] | None = None,
              pages: set[int] | None = None) -> None:
    """The same answer in a copy of the plan: its starts (moves), and the guesses in the plan now
    on every chapter that begins where the copy's does, as far as the copy's goes. pages: only the
    guesses on these (turned) pages. His own lines in the copy stay, and what he removed there."""
    if moves:
        apply_moves(copied, moves, his_follow=True)

    def key(s: Section) -> tuple:
        return s.start_page, round(s.start_y, 4)
    by_start = {key(s): s for s in live if s.kind == SectionKind.CHAPTER}
    for old in copied:
        now = by_start.get(key(old)) if old.kind == SectionKind.CHAPTER else None
        if now is None:
            continue
        keep = [x for x in old.subsections if x.by_hand or (pages is not None and x.start_page not in pages)]
        end = (old.end_page, old.end_y)
        new = [copy.copy(x) for x in now.subsections
               if not x.by_hand and (pages is None or x.start_page in pages)
               and (x.start_page, x.start_y) < end
               and (partnames.at_top(old, x) or not partnames.is_dropped(old, x))
               and not any(k.start_page == x.start_page and abs(k.start_y - x.start_y) < SAME for k in keep)]
        said = {(x.start_page, round(x.start_y, 4), partnames.key_of(x)): x.answered for x in old.subsections
                if not x.by_hand and x.certainty == Certainty.SURE}
        for x in new:
            x.left_out = False              # what is left out in the copy is the copy's own
            at = (x.start_page, round(x.start_y, 4), partnames.key_of(x))     # ... and so is what he answered
            if at in said:
                x.certainty, x.answered = Certainty.SURE, said[at]
            elif x.answered:
                x.certainty, x.why, x.answered = Certainty.CHECK, x.answered, ""
        gone = old.subsections
        old.subsections = sorted(keep + new, key=lambda x: (x.start_page, x.start_y))
        partsout.carry(old, gone)
