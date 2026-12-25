"""The "looked at" tick of a chapter (BookEntry.chapters_seen), as parts have one (partrows).

Kept by where the chapter begins, so a start found elsewhere (page checks, a new analysis, the
chapter table) is not looked at, and Undo / Redo show the tick of whatever begins where. A
chapter still in doubt never shows it: that keeps it right when "Looks right" is undone.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from splitplus.models import BookMode, Certainty, Section, SectionKind
from splitplus.ui.partrows import _place as part_place

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry


def place(s: Section) -> str:
    return part_place(s.start_page, s.start_y)


def looked(e: "BookEntry", s: Section) -> bool:
    return s.certainty == Certainty.SURE and place(s) in e.chapters_seen


def tick(e: "BookEntry", s: Section) -> bool:
    """True when this changed anything."""
    if s.certainty != Certainty.SURE or place(s) in e.chapters_seen:
        return False
    e.chapters_seen.append(place(s))
    return True


def untick(e: "BookEntry", s: Section) -> bool:
    if place(s) not in e.chapters_seen:
        return False
    e.chapters_seen.remove(place(s))
    return True


def moved(e: "BookEntry", s: Section, old: str) -> None:
    """The user moved this chapter's start from `old`: the tick (or none) goes with it. The old
    place keeps its own, for Undo."""
    if place(s) == old:
        return
    if old in e.chapters_seen:
        if place(s) not in e.chapters_seen:
            e.chapters_seen.append(place(s))
    else:
        untick(e, s)


def count_text(e: "BookEntry") -> str:
    own = [s for s in e.plan.sections if s.included and s.kind != SectionKind.FRONT_MATTER]
    if not own:
        return ""
    noun = "paper" if e.plan.mode == BookMode.SAMPLE_PAPERS else "chapter"
    n = sum(1 for s in own if looked(e, s))
    return f"{n} of {len(own)} {noun}{'' if len(own) == 1 else 's'} looked at"
