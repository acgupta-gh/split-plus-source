"""What comes after the last chapter: old exam papers, practical work, the appendices (30 Dec 2026).

His book has 7 chapters, and the list said 9: "Past Examination Questions" and "Part B" behind them were
counted as chapters. Now the end of the list is a group of its own, "After the chapters", with one switch to
save it or not. Which rows are in it: those the book's own contents list says are no chapters
(Section.back, engine.polish.mark_back), its appendices, and whatever stands after the place where he
said "Chapters end here" (Section.end_said).

Plain functions on a plan's sections; the caller makes the Undo step.
"""
from __future__ import annotations

import re

from splitplus.export import naming
from splitplus.models import BookMode, BookPlan, Section, SectionKind

TITLE = "After the chapters"
ENOUGH = 3              # so many numbered chapters in the contents list before a line without a number says something
RE_LETTERED = re.compile(r"[A-Za-z]")


def is_after(s: Section) -> bool:
    """A numbered one is a chapter, wherever it stands."""
    return s.kind == SectionKind.APPENDIX or s.back and s.kind == SectionKind.CHAPTER and naming.parse_number(s.number) is None


def group(sections: list[Section]) -> list[int]:
    """The places of the rows after the last chapter; [] when there are none (or no chapter before them)."""
    i = len(sections)
    while i > 0 and is_after(sections[i - 1]):
        i -= 1
    return list(range(i, len(sections))) if any(s.kind == SectionKind.CHAPTER for s in sections[:i]) else []


def saves(sections: list[Section]) -> str:
    """The switch of the group: "all" | "some" | "none" of it is saved; "" = there is no such group."""
    on = [sections[i].included for i in group(sections)]
    return "" if not on else "all" if all(on) else "some" if any(on) else "none"


def can_end(plan: BookPlan, i: int) -> bool:
    """May the chapters be said to end with row i? Not where they do already, nor in a book of papers."""
    secs = plan.sections
    if plan.mode != BookMode.TEXTBOOK or not 0 <= i < len(secs) or secs[i].kind not in (SectionKind.CHAPTER, SectionKind.APPENDIX):
        return False
    after = group(secs)
    return i in after or i < (after[0] if after else len(secs)) - 1


def end_at(sections: list[Section], i: int) -> None:
    """The chapters end with row i. What follows loses its chapter number: it is named as an appendix."""
    for j, s in enumerate(sections):
        s.end_said = True
        if s.kind == SectionKind.CHAPTER:
            s.back = j > i
            if s.back:
                s.number = ""
    sections[i].kind = SectionKind.CHAPTER


def said_end(sections: list[Section]) -> int:
    """The first page of the last chapter, when he said which one that is; else 0."""
    if not any(s.end_said for s in sections):
        return 0
    after = group(sections)
    last = [s for s in sections[:after[0] if after else len(sections)] if s.kind == SectionKind.CHAPTER]
    return last[-1].start_page if last else 0


def mark_from_list(plan: BookPlan) -> bool:
    """A book kept open since before 2.21: its contents list was read then, but nobody asked it what comes
    after the chapters. As polish.mark_back has it: after the last numbered line, a line without a number
    whose pages are lettered on their own ("E.76"), and all that was cut out of it."""
    if plan.mode != BookMode.TEXTBOOK or any(s.back or s.end_said for s in plan.sections):
        return False
    numbered = [k for k, x in enumerate(plan.listed) if naming.parse_number(x.number) is not None]
    if len(numbered) < ENOUGH:
        return False
    pages = {x.page for x in plan.listed[numbered[-1] + 1:] if x.page and not x.number and RE_LETTERED.search(x.printed or "")}
    first = next((i for i, s in enumerate(plan.sections) if s.start_page in pages and s.kind == SectionKind.CHAPTER
                  and not s.number), None)
    if first is None or any(s.kind == SectionKind.CHAPTER and s.number for s in plan.sections[first:]):
        return False
    for s in plan.sections[first:]:
        s.back = s.back or s.kind == SectionKind.CHAPTER
    return True


__all__ = ["TITLE", "is_after", "group", "saves", "can_end", "end_at", "said_end", "mark_from_list"]
