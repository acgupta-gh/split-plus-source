"""The screen side of his page-order and rescan fixes (2.10), kept out of models.py.

What each rescan-list row offers (it changes nothing until he presses it, and every
change is one Ctrl+Z step, made in Backend):

- "order"   -> "Put in right order"  (the page checks' order, once he has looked)
- "copy"    -> "Leave the copy out"  (the later of the two pages)
- "missing" -> "Insert rescanned page…" (his rescan, where the missing pages belong)
- "scan"    -> "Replace with rescan…" (his rescan stands in for the page)

A move only acts inside one chapter (see pageedits); these helpers say so before any
change is made, so the export never has to refuse it.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from splitplus.models import BookPlan, FixKind
from splitplus.pageedits import PageEdits, Source, open_source

EPS = 1e-4

ACTIONS = {"order": "Put in right order…", "copy": "Leave the copy out",
           "missing": "Insert rescanned page…", "scan": "Replace with rescan…"}


def section_holding(plan: BookPlan, pages: list[int]) -> int | None:
    """The index of the one section that holds all these pages as WHOLE pages, or None."""
    for i, s in enumerate(plan.sections):
        def whole(p: int) -> bool:
            top = s.start_page < p or (s.start_page == p and s.start_y <= EPS)
            foot = p < s.end_page or (p == s.end_page and s.end_y >= 1 - EPS)
            return top and foot
        if all(whole(p) for p in pages):
            return i
    return None


def order_problem(plan: BookPlan, order: tuple) -> str:
    """Why this move cannot be made, in plain words; "" when it can."""
    if len(order) < 2:
        return "There is nothing to move."
    if any(not 1 <= p <= plan.page_count for p in order):
        return "Those pages are not in this book."
    if section_holding(plan, list(order)) is None:
        return (f"Pages {min(order)}-{max(order)} are not all whole pages of one chapter, so they cannot "
                "be put in order here: a page moves only inside its own chapter. Move the chapter start "
                "first if a page belongs to the next chapter.")
    return ""


def order_words(order: tuple, printed: dict[int, str]) -> str:
    """'PDF page 151 (printed 137), then PDF page 150 (printed 138)'."""
    def one(p: int) -> str:
        pr = printed.get(p, "")
        return f"PDF page {p}" + (f" (printed {pr})" if pr else "")
    return ", then ".join(one(p) for p in order)


def has_order(ed: PageEdits, order: tuple) -> bool:
    return tuple(order) in [tuple(o) for o in ed.orders]


def row_state(plan: BookPlan, it: Any) -> tuple[str, str]:
    """(button words, done words) for one rescan-list item. done = what he did about it."""
    kind = getattr(it, "kind", "scan") or "scan"
    ed = plan.page_edits
    done = ""
    if kind == "order" and has_order(ed, tuple(getattr(it, "order", ()) or ())):
        done = "Put in order by you"
    elif kind == "copy":
        pages = tuple(getattr(it, "pages", ()) or ())
        if len(pages) == 2 and any(f.page == pages[1] and f.kind == FixKind.DROP_BLANK and f.applied
                                   for f in plan.fixes):
            done = f"Copy (page {pages[1]}) left out"
    elif kind == "missing":
        at = int(getattr(it, "before", 0) or 0)
        got = ed.before.get(at) if at else ed.inserted.get(int(getattr(it, "after", 0) or 0))
        if got:
            done = "Inserted: " + ", ".join(s.name for s in got)
    else:
        src = ed.replaced.get(int(it.page))
        if src is not None:
            done = "Replaced by " + src.name
    return ACTIONS.get(kind, ACTIONS["scan"]), done


def read_sources(path: str, every_page: bool) -> list[Source]:
    """His rescan file as pages: every page of it (missing pages), or its first page
    (a replaced page). Raises ValueError with plain words when it cannot be read."""
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"'{p.name}' was not found.")
    try:
        doc = open_source(str(p))
    except ValueError:
        raise
    except Exception as e:  # noqa: BLE001  any reason: say it plainly
        raise ValueError(f"'{p.name}' could not be read as a PDF or a picture ({type(e).__name__}).")
    try:
        if doc.needs_pass:
            raise ValueError(f"'{p.name}' is password-protected.")
        n = doc.page_count
    finally:
        doc.close()
    if n < 1:
        raise ValueError(f"'{p.name}' has no pages.")
    return [Source(str(p), k) for k in range(1, (n if every_page else 1) + 1)]


def marks(plan: BookPlan) -> dict[int, tuple[str, str]]:
    """All pages' marks for his page fixes (they show over the turn marks: the page is his)."""
    ed = plan.page_edits
    out: dict[int, tuple[str, str]] = {}
    for p in sorted(ed.moved_pages()):
        out[p] = ("mine", "Moved by you")
    for p, s in ed.replaced.items():
        out[p] = ("mine", "Rescan by you")
    for p, ss in ed.inserted.items():
        n = len(ss)
        out[p] = ("mine", f"+{n} page{'s' if n > 1 else ''} after")
    for p, ss in ed.before.items():
        n = len(ss)
        out[p] = ("mine", f"+{n} page{'s' if n > 1 else ''} before")
    for p, a in ed.tilt.items():       # one mark a page: added to a move / rescan mark
        if a:
            out[p] = ("mine", out[p][1] + ", straightened") if p in out else ("mine", "Straightened by you")
    return out


def neighbour_move(plan: BookPlan, page: int, delta: int) -> tuple[tuple, str]:
    """'Move page earlier / later': the order that swaps `page` with the page before or
    after it AS THE FILES WILL HOLD THEM (his earlier moves applied), and "" ; or (), why not."""
    seq = plan.page_edits.sequence(plan.page_count)
    if page not in seq:
        return (), "Click a page picture first."
    i = seq.index(page)
    j = i + (1 if delta > 0 else -1)
    if not 0 <= j < len(seq):
        return (), f"Page {page} is already the {'last' if delta > 0 else 'first'} page of the book."
    other = seq[j]
    order = (page, other) if delta < 0 else (other, page)
    if section_holding(plan, [page, other]) is None:
        return (), (f"Page {page} cannot move {'earlier' if delta < 0 else 'later'}: page {other} is in another "
                    "chapter (or a chapter line cuts one of them). A page moves only inside its own chapter.")
    return order, ""


__all__ = ["ACTIONS", "section_holding", "order_problem", "order_words", "has_order", "row_state",
           "read_sources", "marks", "neighbour_move"]
