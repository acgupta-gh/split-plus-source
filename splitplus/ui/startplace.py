"""Where a chapter may begin when he puts it part-way down a page (31 Dec 2026, his pick; GAPS row 1).

The same white gaps as a part's line (subsections/cutline.py): a cut never goes through print. The working
screen and the table both ask here; Backend.placeStart makes the change."""
from __future__ import annotations

from typing import TYPE_CHECKING

from splitplus.log import get_logger
from splitplus.models import BookMode, BookPlan, Section, SectionKind
from splitplus.subsections import cutline
from splitplus.ui.partsvm import STEP, PartsEditor

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry

log = get_logger(__name__)

NOTHING_BELOW = "Nothing of this chapter is below that line."


def part_way(e: "BookEntry", s: Section | None) -> bool:
    """Can this section begin part-way down a page? Papers and their schemes, the front pages and the one
    chapter of a chapter file cannot."""
    return s is not None and not e.whole_file and e.plan.mode == BookMode.TEXTBOOK \
        and s.kind in (SectionKind.CHAPTER, SectionKind.APPENDIX) and s.paired_with is None


def _never(e: "BookEntry", s: Section | None) -> bool:
    return not part_way(e, s) if s is not None else e.whole_file or e.plan.mode != BookMode.TEXTBOOK


def other_on(plan: BookPlan, s: Section | None, page: int) -> Section | None:
    """Another section that begins on this page. Two starts on one page are not made by hand: the record of an
    export knows a start by its page."""
    return next((x for x in plan.sections if x is not s and x.start_page == page), None)


def spot(lines: PartsEditor, e: "BookEntry", s: Section | None, page: int, y: float) -> tuple[tuple[int, float] | None, str]:
    """Where a start pressed at (page, y) goes, or why it cannot. `s` = the section it is the start of (None = a new
    one). Whether the chapter may begin on that page at all is the caller's to ask."""
    if y <= 0 or _never(e, s) or page in e.plan.page_edits.replaced:
        return (page, 0.0), ""                           # (a rescan is saved whole: nothing begins part-way down one)
    try:
        sy, why = cutline.snap(lines.gaps(page), y)
    except Exception as ex:  # noqa: BLE001
        log.exception("page gaps could not be measured", extra={"page": page})
        return None, f"Page {page} could not be read to find the white space between lines ({ex})."
    if sy is None:
        return None, why
    if sy >= 1.0:
        return ((page + 1, 0.0), "") if page < e.plan.page_count else (None, NOTHING_BELOW)
    if sy <= 0.0:
        return (page, 0.0), ""
    there = other_on(e.plan, s, page)
    if there is not None:
        name = there.title or "Another section"
        return None, f"“{name}” begins on page {page} too, and only one can begin on a page."
    return (page, sy), ""


def next_gap(lines: PartsEditor, page: int, y: float, by: int, last: int) -> tuple[int, float] | None:
    """The white gap after (or before) this place, a page's top being one; None = the book ends there."""
    if by > 0:
        to = next(((page, g) for g in lines._stops(page) if g > y + STEP), (page + 1, 0.0))
        return to if to[0] <= last else None
    up = [g for g in lines._stops(page) if g < y - STEP]
    return (page, up[-1]) if up else (page - 1, lines._stops(page - 1)[-1]) if page > 1 else None


def moved_words(at_page: int, page: int) -> str:
    return f"It was on page {at_page}." if page != at_page else "It was at another place on this page."
