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
separate part"), stay as they were. The finder itself is not changed.

Pure functions (no Qt): the Backend calls read_pages on a worker thread and merge on
the screen's thread.
"""
from __future__ import annotations

from pathlib import Path

import pymupdf

from splitplus.log import get_logger
from splitplus.models import BookPlan, Certainty, FixKind, Section, SectionKind, SubKind, SubSection
from splitplus.subsections import finder
from splitplus.subsections.pagelines import PageLines, read_page

log = get_logger("splitplus.ui.turnedparts")

SAME = 0.004        # a line this close to another on the same page is that line (partsvm.SAME)
_OBJECTIVE_LIKE = (SubKind.OBJECTIVE, SubKind.CASE_STUDY)


def turns_of(plan: BookPlan) -> dict[int, int]:
    """Each page's turn in force (degrees clockwise, 0 left out), as the finder adds them up."""
    rot: dict[int, int] = {}
    for f in plan.fixes:
        if f.applied and f.kind == FixKind.ROTATE:
            rot[f.page] = (rot.get(f.page, 0) + f.rotate_degrees) % 360
    return {p: d for p, d in rot.items() if d}


def _chapters(plan: BookPlan) -> list[Section]:
    return [s for s in plan.sections if s.kind == SectionKind.CHAPTER and s.included]


def stale_pages(plan: BookPlan, measured: dict[int, int]) -> list[int]:
    """Pages inside a chapter whose turn is not the one their parts were looked for under.
    Every such page counts, with a guess on it or not: turned upright, a page that was
    sideways may show a part heading for the first time. Left-out blank pages do not."""
    now = turns_of(plan)
    dropped = {f.page for f in plan.fixes if f.applied and f.kind == FixKind.DROP_BLANK}
    pages = {p for s in _chapters(plan) for p in range(s.start_page, s.end_page + 1)}
    changed = {p for p in set(now) | set(measured) if now.get(p, 0) != measured.get(p, 0)}
    return sorted((changed & pages) - dropped)


def read_pages(pdf_path: str | Path, pages: list[int], turns: dict[int, int],
               cancel=None) -> tuple[dict[int, PageLines], set[int]]:
    """Worker thread: these pages read as the finder reads them, each with its turn.
    Returns (pages read, pages that could not be read)."""
    got: dict[int, PageLines] = {}
    failed: set[int] = set()
    with pymupdf.open(str(pdf_path)) as doc:
        for p in pages:
            if cancel and cancel():
                break
            try:
                got[p] = read_page(doc[p - 1], p, turns.get(p, 0))
            except Exception:  # noqa: BLE001  one unreadable page must not stop the others
                log.warning("turned page not read again", exc_info=True, extra={"page": p})
                failed.add(p)
    return got, failed


def _at_top(s: Section, x: SubSection) -> bool:
    return x.start_page == s.start_page and abs(x.start_y - s.start_y) < SAME


def _sig(x: SubSection) -> tuple:
    return (x.start_page, round(x.start_y, 4), x.title, x.short, x.kind)


def merge(plan: BookPlan, pages: dict[int, PageLines], failed: set[int] | frozenset = frozenset()) -> list[int]:
    """Put the guesses found on these pages (read again after a turn) in place of the old
    guesses on them. A page that could not be read again loses its guesses: a guess that
    cannot be checked on the page as it now is must not cut it. Returns the pages whose
    guesses changed (moved, came or went)."""
    changed: set[int] = set()
    for s in _chapters(plan):
        turned = {p for p in set(pages) | set(failed) if s.start_page <= p <= s.end_page}
        if turned:
            changed |= _merge_chapter(s, {p: pages[p] for p in turned if p in pages}, turned)
    return sorted(changed)


def _merge_chapter(s: Section, read: dict[int, PageLines], turned: set[int]) -> set[int]:
    old = list(s.subsections)
    # his lines, guesses on other pages, and the part at the chapter's very top (it starts
    # where the chapter does: no cut measured on the page) stay as they are
    keep = [x for x in old if x.by_hand or x.start_page not in turned or _at_top(s, x)]
    fresh = finder._parts_of(s, read)   # the finder's rules, on the pages read again only
    merged = sorted(keep, key=lambda x: (x.start_page, x.start_y))
    added: list[SubSection] = []
    for h in sorted((h for h in fresh if h.start_page in turned and not _at_top(s, h)),
                    key=lambda x: (x.start_page, x.start_y)):
        if any(x.start_page == h.start_page and abs(x.start_y - h.start_y) < SAME for x in merged):
            continue                    # a line is there already (his wins, as in _keep_hand_parts)
        before = [x for x in merged if (x.start_page, x.start_y) < (h.start_page, h.start_y)]
        prev = before[-1] if before else None
        # the finder's rules across pages (finder._parts_of): the same heading again is a
        # running head or "contd."; a bare "Answers" after objective questions is their key
        if prev is not None and prev.title == h.title:
            continue
        if h.title == "Answers" and prev is not None and prev.kind in _OBJECTIVE_LIKE:
            continue
        merged.append(h)
        merged.sort(key=lambda x: (x.start_page, x.start_y))
        added.append(h)
    # ... and a bare "Answers" in the middle of a chapter is the answer key of the questions
    # above it: only the chapter's closing answers are a part (applied to new guesses only)
    merged = [x for i, x in enumerate(merged)
              if not (any(x is a for a in added) and x.title == "Answers" and i != len(merged) - 1)]
    added = [a for a in added if any(a is x for x in merged)]
    if added and not any(_at_top(s, x) for x in merged):
        # the chapter had no guesses before: its opening part goes with them, as the finder does
        top = fresh[0] if fresh and _at_top(s, fresh[0]) else SubSection(
            s.start_page, s.start_y, SubKind.THEORY, "Theory", Certainty.SURE, finder.LEAD_WHY, "Theory")
        merged.insert(0, top)
    if [_sig(x) for x in merged] == [_sig(x) for x in old]:
        return set()
    s.subsections = merged
    was = {(_sig(x)) for x in old if x.start_page in turned and not x.by_hand}
    now = {(_sig(x)) for x in merged if x.start_page in turned and not x.by_hand}
    return {sig[0] for sig in was ^ now}
