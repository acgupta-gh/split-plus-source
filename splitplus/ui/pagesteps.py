"""What he decided about a page, now and in every state Undo and Redo can go back to (24 Dec 2026).

The page checks answer minutes after the plan is there, when he may already have turned a page,
left one out, or gone back to the plan as Split+ found it. Their fixes and questions must then fit
not only the plan as it is but each step of Undo and Redo: a question stays away exactly where a
decision of his is in force, and is open in the steps where it is not.

Plain functions (no Qt), called on the screen's thread. A step is Backend's
(sections, suggestions, selected, words, pages); pages is (fixes, doubts), (fixes, doubts, doubts to
take away) or an EditsStep (fixes, doubts, page edits before, (fixes, doubts to take away)).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from splitplus.library import learned
from splitplus.models import FixKind, PageFix
from splitplus.pageedits import PageEdits

TURNED_BY_YOU = "Turned by you."
LEFT_OUT_BY_YOU = "Left out by you."
HIS = (TURNED_BY_YOU, LEFT_OUT_BY_YOU)
# the Undo step of Undo learned: on its other side what he decided before his last export counts
# (or no longer counts), see BookEntry.recalled_aside
UNLEARN_STEP = "going back to the plan as Split+ found it"


def is_tilt_doubt(d: Any) -> bool:
    """The page checks' "tilted too much to straighten safely" question (quality/decide.py)."""
    return str(getattr(d, "why", "")).startswith("Page is tilted")


@dataclass
class PageState:
    """What a book's pages are in one state: their fixes as (page, kind) -> (degrees, applied,
    reason), his page edits, and what came back from his last export (library.learned.Learned)
    with the turns it put back."""

    fixes: dict = field(default_factory=dict)
    edits: PageEdits = field(default_factory=PageEdits)
    recalled: Any = None
    turns: dict = field(default_factory=dict)


def fixes_of(fixes: list[PageFix]) -> dict:
    return {(f.page, f.kind): (f.rotate_degrees, f.applied, f.reason) for f in fixes}


def state_of(e: Any) -> PageState:
    return PageState(fixes_of(e.plan.fixes), e.plan.page_edits, e.recalled, e.learned_turns)


def splitplus_turn(state: PageState, page: int, degrees: int) -> bool:
    """The turn of this page is the one Split+ made itself before his last export, put back with
    his own ones: it is no decision of his."""
    return state.recalled is not None and page in state.recalled.turns_not_his and state.turns.get(page) == degrees


def decided(state: PageState, d: Any, answers: bool = True) -> bool:
    """In this state the question d is not open: he turned the page or left it out, a rescan or his
    straightening took its place, or (answers) he answered this very question before his last export."""
    if d.page in state.edits.replaced or (d.page in state.edits.tilt and is_tilt_doubt(d)):
        return True
    for kind in (FixKind.ROTATE, FixKind.DROP_BLANK):
        fix = state.fixes.get((d.page, kind))
        # one he took back decides nothing: the page is in the file as it was scanned
        if fix is not None and fix[1] and fix[2] in HIS and not (
                kind == FixKind.ROTATE and splitplus_turn(state, d.page, fix[0])):
            return True
    return answers and state.recalled is not None and learned.page_answered(d, state.recalled.answers)


def undone_before(recalled: Any) -> set[tuple]:
    """(page, kind) of the page checks' fixes he undid before his last export of the book."""
    return {(u["page"], FixKind(u["kind"])) for u in (recalled.undone if recalled is not None else [])}


def with_checks(old: tuple | None, fix: PageFix, state: PageState) -> tuple | None:
    """A page's fix in `state` once the page checks propose `fix` there: theirs where there was
    none, their words on one he undid or took back, else what it was."""
    if fix.page in state.edits.replaced:         # his rescan: the checks measured the old picture
        return old
    if old is None:
        return fix.rotate_degrees, fix.applied, fix.reason
    if not old[1] and (old[2] in HIS or (fix.page, fix.kind) in undone_before(state.recalled)):
        return fix.rotate_degrees, False, fix.reason
    return old


def _after(state: PageState, step: tuple, aside: tuple | None) -> tuple[PageState, tuple | None]:
    """The state this step goes to, and what is set aside then (Backend._apply_step on paper)."""
    pages, to = step[4], PageState(dict(state.fixes), state.edits, state.recalled, state.turns)
    if pages is not None:
        if len(pages) > 3:
            for f in pages[3][0]:
                to.fixes.pop((f.page, f.kind), None)
            to.edits = pages[2]
        for t in pages[0]:
            page, old, kind = (*t, FixKind.ROTATE)[:3]
            if old is None:
                to.fixes.pop((page, kind), None)
            else:
                to.fixes[(page, kind)] = old
    if step[3] == UNLEARN_STEP and aside is not None:
        to.recalled, to.turns = aside[0], aside[1]
        aside = (state.recalled, state.turns, [])
    return to, aside


def _landed(step: tuple, was: PageState, to: PageState, report: Any) -> tuple:
    """The step from `was` to `to` with the page checks' answer in it: their fixes and questions
    that stand on one side only come and go with it."""
    pages = step[4]
    cleared, doubts = list(pages[0]), list(pages[1])
    edits = len(pages) > 3
    back, asked = (list(pages[3][0]), list(pages[3][1])) if edits else ([], list(pages[2]) if len(pages) > 2 else [])
    for f in report.fixes:
        key = (f.page, f.kind)
        for i, t in enumerate(cleared):
            if (t[0], t[2] if len(t) > 2 else FixKind.ROTATE) == key:
                cleared[i] = (t[0], with_checks(t[1], f, to), f.kind)
        if edits:       # (a step of fixes alone holds each page it changes: done above)
            here = key not in was.fixes and with_checks(None, f, was) is not None
            there = key not in to.fixes and with_checks(None, f, to) is not None
            if there and not here:
                cleared.append((f.page, with_checks(None, f, to), f.kind))
            elif here and not there:
                back.append(PageFix(f.page, f.kind, f.rotate_degrees, f.reason, f.applied))
    for d in report.needs_you:
        a, b = decided(was, d), decided(to, d)
        if a and not b:
            doubts.append(d)
        elif b and not a:
            asked.append(d)
    new = type(pages)(cleared, doubts, pages[2], (back, asked)) if edits else (cleared, doubts, asked)
    return (*step[:4], new)


def land(e: Any, report: Any, undo: list[tuple], redo: list[tuple]) -> None:
    """The page checks answered: put it into every step of Undo and Redo (changed in place), before
    it goes into the plan itself."""
    for steps, step_at, put in ((undo, lambda x: x, lambda x, st: st),
                                (redo, lambda x: x[0], lambda x, st: (st, *x[1:]))):
        state, aside = state_of(e), e.recalled_aside
        for i in range(len(steps) - 1, -1, -1):
            st = step_at(steps[i])
            to, aside = _after(state, st, aside)
            if st[4] is not None:
                steps[i] = put(steps[i], _landed(st, state, to, report))
            if st[3] == UNLEARN_STEP and e.recalled_aside is not None:
                e.recalled_aside = (*e.recalled_aside[:2],
                                    [d for d in report.needs_you if not decided(to, d, answers=False)])
            state = to


__all__ = ["TURNED_BY_YOU", "LEFT_OUT_BY_YOU", "HIS", "UNLEARN_STEP", "PageState", "is_tilt_doubt", "fixes_of",
           "state_of", "splitplus_turn", "decided", "undone_before", "with_checks", "land"]
