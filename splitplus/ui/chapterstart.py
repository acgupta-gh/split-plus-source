"""All pages: "A chapter starts here" / "Not a chapter start" for the one page picked (25 Dec 2026).

The cut and the join are the Chapters screen's own (Backend.splitSectionAt, acceptSuggestion,
mergeWithPrevious), one Undo step each. Here is only what this screen adds: which of the two the
page can have, the plain reason when it can have neither, and the new chapter's name, read from the
page's own heading where the page has a text layer. (A scanned page would need text recognition,
seconds on the screen's thread: there the cut's own name stays, to be renamed.)
"""
from __future__ import annotations

import re
import statistics
from typing import TYPE_CHECKING

import pymupdf
from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.engine.evidence import classify
from splitplus.engine.pages import text_rows
from splitplus.engine.text import clean_title, letters
from splitplus.log import get_logger
from splitplus.models import BookMode, BookPlan, FixKind, SectionKind

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry
    from splitplus.ui.models import Backend

log = get_logger(__name__)

BIG = 1.3            # a heading is at least this much bigger than the text around it
HEAD = 0.6           # ... and stands in this much of the page, from its top
RE_LEAD = re.compile(r"^\W*(?:chap\w*|unit|lesson|module|ch(?=\W))(?:\W{0,3}\d{1,3}\b|\W{1,3}[ivxl]{1,5}\b|\W*$)\W*", re.I)
RE_LEAD_NO = re.compile(r"^\W*(\d{1,2})(\s*[.):]\s*|\s+[-\u2013\u2014]\s+|\s+)(?=[A-Za-z])")
SAME = 1.15          # a row up to this much bigger than the same words on a page beside it is their running header


def _runs_on(row, beside: list, kind: str | None, no: int | None) -> bool:
    """The page beside prints the same words at its top in the same size: a running header. Bigger
    here = the heading those small headers repeat; another number = the next chapter's own heading."""
    same = [r for r in beside if r.y < 0.15 and letters(r.text) == letters(row.text) and row.size <= SAME * r.size]
    if kind in ("chapter", "paper") and no:
        same = [r for r in same if (classify(r.dense, r.readable, 2.0) or ("", None))[1] == no]
    return bool(same)


def _without_number(text: str, number: str) -> str:
    """"2. Depreciation" -> "Depreciation"; "10 Marks Questions" and "3-D Geometry" keep theirs: a bare
    number goes only when it is the number the page gives this chapter."""
    m = RE_LEAD_NO.match(text)
    return text[m.end():] if m and (m[2].strip() or m[1].lstrip("0") == number) else text


def heading_on(path: str, page: int, turn: int = 0, paper: bool = False, below: float = 0.0) -> tuple[str, str]:
    """(name, chapter number) the page prints as its heading; ("", "") when it has no text
    layer or nothing on it stands out. `turn`: the quarter turns the page is exported with. `below`: only
    what stands under this place (a start part-way down)."""
    try:
        doc = pymupdf.open(path)
    except (RuntimeError, ValueError, OSError) as ex:      # (pymupdf's own errors are RuntimeErrors)
        log.warning("heading not read: the book did not open", extra={"err": str(ex)})
        return "", ""
    try:
        if doc.needs_pass or not 1 <= page <= doc.page_count:
            return "", ""
        pg = doc[page - 1]
        if turn:
            pg.set_rotation((pg.rotation + turn) % 360)    # in memory only
        rows = sorted(text_rows(pg), key=lambda r: r.y)
        beside = [r for p in (page - 1, page + 1) if 1 <= p <= doc.page_count for r in text_rows(doc[p - 1])]
    except (RuntimeError, ValueError) as ex:
        log.warning("heading not read", extra={"page": page, "err": str(ex)})
        return "", ""
    finally:
        doc.close()
    sizes = [r.size for r in [*rows, *beside] for _ in range(min(len(letters(r.text)), 60))]
    if not rows or not sizes:
        return "", ""
    body = statistics.median(sizes)
    number, found = "", []
    for r in rows:
        if r.y >= below + HEAD:
            break
        if below > 0.0 and r.y < below - 0.005:
            continue
        kind, no = classify(r.dense, r.readable, r.size / body) or ("", None)
        if letters(r.text) and _runs_on(r, beside, kind, no):
            continue
        if paper:
            if kind == "paper":
                return clean_title(r.readable), ""
            continue
        if kind == "chapter" and no and not number:
            number = str(no)
        if kind == "part" or r.size < BIG * body:
            continue
        # `readable` closes up spaced letters, but also "4 - Motion in a Line": only for a row with no whole word
        shown = r.text if re.search(r"[A-Za-z]{4}", r.text) else r.readable
        text = clean_title(_without_number(RE_LEAD.sub("", shown), number))
        if len(letters(text)) >= (3 if number else 4) and re.search(r"[A-Za-z]{3}", text) \
                and len(letters(text)) >= 0.6 * len(text.replace(" ", "")):
            found.append((r.size, r.y, text))
    if not found:
        return "", number
    top, out, last = max(f[0] for f in found), [], None
    for size, y, text in found:
        if size < 0.8 * top:
            continue
        if len(out) == 3 or (last is not None and y - last > 0.18):
            break
        out.append(text)
        last = y
    return clean_title(" ".join(out)), number


def starts_on(plan: BookPlan, page: int) -> list[int]:
    return [i for i, s in enumerate(plan.sections) if s.start_page == page]


def why_not_here(plan: BookPlan, page: int) -> str:
    """Why no file can begin with this page as the pages stand now; "" when one can."""
    if any(f.page == page and f.kind == FixKind.DROP_BLANK and f.applied for f in plan.fixes):
        return f"Page {page} is left out of the files, so nothing can start on it. Keep the page first, or pick the next one."
    run = next((o for o in plan.page_edits.orders if min(o) < page <= max(o)), None)
    seq = plan.page_edits.sequence(plan.page_count)
    if run is None and page in seq and seq.index(page) != page - 1:
        run = next((o for o in plan.page_edits.orders if page in o), (page,))
    if run is not None:
        return (f"Pages {min(run)} to {max(run)} were put in another order, so the cut cannot fall on page {page}. "
                "Put them back in order first, or pick a page outside them.")
    return ""


class ChapterStart(QObject):
    changed = Signal()

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self._b = backend
        for sig in (backend.pickedChanged, backend.pageSelectionChanged, backend.stateChanged):
            sig.connect(self.changed)

    def _page(self) -> int:
        """The one page picked, or the page in view when none is; 0 = several, or no page."""
        picked = self._b._picked_pages()
        return picked[0] if len(picked) == 1 else 0 if picked else self._b._page

    def _now(self) -> "tuple[BookEntry | None, int, list[int]]":
        e, page = self._b._entry(), self._page()
        if e is None or not e.has_plan or not 1 <= page <= e.plan.page_count:
            return e, 0, []
        return e, page, starts_on(e.plan, page)

    def _noun(self) -> str:
        e = self._b._entry()
        return "paper" if e is not None and e.has_plan and e.plan.mode == BookMode.SAMPLE_PAPERS else "chapter"

    def _short(self) -> str:
        _, page, starts = self._now()
        return f"Not a {self._noun()} start" if page and starts else f"A {self._noun()} starts here"

    def _text(self) -> str:
        e, page, starts = self._now()
        if not page or not starts:
            return self._short()
        mid = starts != [0] and all(e.plan.sections[i].start_y > 0 for i in starts if i)
        return self._short() + (" (it is part-way down)" if mid else "")

    def _blocker(self) -> str:
        """Why the button is off; "" when it can be pressed. (What depends on the page's own
        state is said when it is pressed: a greyed line cannot say why.)"""
        e, page, starts = self._now()
        if e is None or not e.has_plan:
            return "No book is open."
        if not page:
            return "Pick one page."
        if e.whole_file:
            return "This is a chapter file: it stays one chapter."
        if starts == [0]:
            return "The book's first file begins here; there is nothing before it to join."
        return ""

    def _hint(self) -> str:
        why = self._blocker()
        if why:
            return why
        _, page, starts = self._now()
        mid = "It begins part-way down. " if self._text() != self._short() else ""
        return (f"{mid}Page {page} and what follows go back to the {self._noun()} before." if starts else
                f"The files are cut at the top of page {page}: a new {self._noun()} begins there.")

    text = Property(str, _text, notify=changed)
    shortText = Property(str, _short, notify=changed)      # the button's: the long one cut the line beside it
    can = Property(bool, lambda s: s._blocker() == "", notify=changed)
    hint = Property(str, _hint, notify=changed)

    @Slot()
    def toggle(self) -> None:
        b = self._b
        e, page, starts = self._now()
        if e is None or not e.has_plan or b._exporting_now(e) or b._chapter_file_refuses():
            return
        why = self._blocker()
        if why:
            b.message.emit(why)
        elif starts:
            self._not_a_start(e, page, [i for i in starts if i])
        else:
            self._start(e, page)

    def _not_a_start(self, e: "BookEntry", page: int, starts: list[int]) -> None:
        b, secs = self._b, e.plan.sections
        if len(starts) > 1:
            names = " and ".join(f"“{b._name_of(secs[i])}”" for i in starts)
            b.message.emit(f"{names} both start on page {page}. Pick the one to join in Chapters.")
            return
        was, n, b._sel = b._sel, len(secs), starts[0]
        b.mergeWithPrevious()                              # says what it did, or why not
        if len(e.plan.sections) == n:
            b._sel = was

    def _start(self, e: "BookEntry", page: int, y: float = 0.0) -> None:
        b, plan = self._b, e.plan
        at = b._section_of(plan, page)
        why = f"Page {page} is in no {self._noun()}." if at < 0 else why_not_here(plan, page)
        if why:
            b.message.emit(why)
            return
        offered = next((k for k, g in enumerate(plan.suggestions) if g.page == page), -1)
        named = offered >= 0 and bool(plan.suggestions[offered].title)
        was, n = b._sel, len(plan.sections)
        if offered >= 0:
            b.acceptSuggestion(offered)
        else:
            b._sel = at
            b.splitSectionAt(page)
        if len(plan.sections) == n:                        # refused, and said so (papers in pairs)
            b._sel = was
            return
        new = plan.sections[at + 1]
        if y > 0.0 and (page, y) < (new.end_page, new.end_y):
            b._put_start(e, plan.sections[at], new, page, y)       # (part of the same Undo step)
        notes = ""
        if not named and page not in plan.page_edits.replaced:
            turn = sum(f.rotate_degrees for f in plan.fixes
                       if f.page == page and f.kind == FixKind.ROTATE and f.applied)
            title, number = heading_on(plan.pdf_path, page, turn, plan.mode == BookMode.SAMPLE_PAPERS, y)
            new.title = title or new.title
            if number and new.kind == SectionKind.CHAPTER \
                    and not any(s.number == number and s.part == new.part for s in plan.sections if s is not new):
                new.number = number
            named = bool(title)
        if not named:
            notes += " Give it its name in Chapters (F2)."
        if new.keep_whole and new.kind == SectionKind.CHAPTER:
            notes += " It is kept whole, like the chapter it was in."
        if not new.included:
            notes += " It is left out of the export, like the pages it was cut from."
        b._sel = at + 1
        b._refresh_plan()
        b.selectedSectionChanged.emit()
        where = f"page {page}, part-way down" if y > 0.0 else f"page {page}" if new.end_page == page else f"pages {page} to {new.end_page}"
        b.message.emit(f"“{b._name_of(new)}” is now a file of its own, {where}.{notes} Ctrl+Z undoes it.")
