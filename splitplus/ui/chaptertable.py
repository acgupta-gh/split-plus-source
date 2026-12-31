"""View-model for the chapter table: every chapter's first page typed in one place.

For a book whose chapters the app could not settle (or any book he would rather set
himself). One row per chapter the book's own contents page lists, else per chapter of
the plan: number, name, the pages the contents page prints, and the PDF page it starts
on, which he types. Each row says at once what does not add up. "Fill the empty ones"
works the rest out from the lengths the contents page prints, marked to check.
"Use these pages" makes the plan from the table in one Undo step; Cancel changes nothing.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.engine.plan import pair
from splitplus.engine.text import letters, similar
from splitplus.models import BookPlan, Certainty, Section, SectionKind
from splitplus.ui.listmodel import DictListModel

if TYPE_CHECKING:
    from splitplus.ui.models import Backend

FILLED_WHY = "Worked out from the lengths on the contents page, in the chapter table. Check it is the first page."


@dataclass
class Row:
    number: str = ""
    title: str = ""
    printed: str = ""              # its pages as the contents page prints them
    pages: int | None = None       # how long that makes it
    text: str = ""                 # the first page, as typed
    guess: bool = False            # not typed or confirmed by him: worked out
    start: int | None = None       # the page its chapter starts on in the plan now; None = not in the plan

    @property
    def page(self) -> int | None:
        t = self.text.strip()
        return int(t) if t.isdecimal() and len(t) < 6 else None


def _number_is_his(s: Section, engine: list[Section] | None) -> bool:
    """He typed this number (or cleared it): Split+ itself gave the chapter another one. A start
    that was not Split+'s own has his number when it has one."""
    if engine is None:
        return False
    theirs = [x for x in engine if x.start_page == s.start_page] \
        or [x for x in engine if letters(x.title) and letters(x.title) == letters(s.title)]
    mine = (s.number or "").strip()
    return all((x.number or "").strip() != mine for x in theirs) if theirs else bool(mine)


def rows_of(plan: BookPlan, engine: list[Section] | None = None) -> list[Row]:
    """The table as it opens: what is known is filled in. engine: the chapters as Split+ found
    them, to tell a number he corrected from one the contents page may put right."""
    parts = [s for s in plan.sections if s.kind != SectionKind.FRONT_MATTER]
    if len(plan.listed) < 3:
        return [Row(s.number or "", s.title, "", None, str(s.start_page), s.certainty == Certainty.CHECK,
                    s.start_page) for s in parts]
    at = {s.start_page: s for s in parts}
    out: list[Row] = []
    for c in plan.listed:
        s = next((at[q] for q in (c.page, c.page - 1, c.page - 2) if q in at), None) if c.page else None
        if s is None:
            s = next((x for x in parts if x.number and x.number == c.number
                      and similar(letters(x.title), letters(c.title), 0.7)), None)
        if s is None:       # moved, and its number corrected by him: by its name alone
            s = next((x for x in parts if _number_is_his(x, engine) and letters(x.title)
                      and letters(x.title) == letters(c.title)), None)
        row = Row(c.number, c.title, c.printed, c.pages)
        if s is not None:
            row.text, row.guess, row.start = str(s.start_page), s.certainty == Certainty.CHECK, s.start_page
            if _number_is_his(s, engine):
                row.number = (s.number or "").strip()     # his correction, not the contents page's again
            if s.title:
                # the name the screen shows wins: his own, or the engine's repaired one. The
                # contents page's text can run words together or misread a dash ('Price
                # DeterminationandSimple...', 'Multi'disciplinary', 'Chapter 6' for 'Cost'),
                # and "Use these pages" writes every row's name into the plan
                row.title = s.title
        elif c.page:
            row.text, row.guess = str(c.page), True
        out.append(row)
    # the same page twice, or one out of order, is no help: left for him to type
    last = 0
    for r in out:
        if r.page is not None and r.page <= last:
            r.text, r.guess, r.start = "", False, None
        last = r.page or last
    # sections of the plan the list does not name (Appendix, Project Work, Answers, papers, a
    # back section after the last listed chapter) get a row of their own: never folded into
    # the chapter before without his seeing it. A plain chapter cut between two listed ones
    # is the kind of stray cut the table is for: it joins the chapter it is in, as it says.
    taken = {r.page for r in out if r.page}
    for s in parts:
        if s.start_page in taken or not (s.kind != SectionKind.CHAPTER or (last and s.start_page > last)):
            continue
        row = Row(s.number or "", s.title, "", None, str(s.start_page), s.certainty == Certainty.CHECK, s.start_page)
        at = next((i for i, r in enumerate(out) if r.page and r.page > s.start_page), len(out))
        out.insert(at, row)
        taken.add(s.start_page)
    return out


def problems(rows: list[Row], n: int) -> list[tuple[str, bool]]:
    """(what is wrong with the row, must it be put right?) for each row."""
    out: list[tuple[str, bool]] = []
    last = 0
    later = [any(x.page for x in rows[i + 1:]) for i in range(len(rows))]
    for i, r in enumerate(rows):
        if not r.text.strip():
            if last:
                out.append(("No page: its pages stay with the row above.", False))
            elif later[i]:
                # no row above to join: its pages would become front pages, which are not
                # exported, so a chapter would quietly go missing
                out.append(("Type its page, or remove the row: there is no row above to join.", True))
            else:
                out.append(("No page yet.", False))
            continue
        p = r.page
        if p is None:
            out.append(("Not a page number.", True))
            continue
        if not 1 <= p <= n:
            out.append((f"This PDF has pages 1 to {n}.", True))
            continue
        if p <= last:
            out.append((f"Must come after the row above (page {last}).", True))
            continue
        last = p
        after = rows[i + 1].page if i + 1 < len(rows) else None
        if r.pages and after and after > p:
            got = after - p
            if got < r.pages - 1 or got > r.pages + max(4, r.pages // 6):
                out.append((f"{got} page{'s' if got > 1 else ''} here; the contents page says {r.pages}.", False))
                continue
        out.append(("Worked out, not checked." if r.guess else "", False))
    return out


def fill(rows: list[Row], n: int) -> int:
    """Work out the empty rows from the ones with a page and the lengths the contents page
    prints: forwards from the row above, then backwards from the row below. A page that
    would break the order is not filled. Returns how many were."""
    done = 0

    def put(i: int, p: int) -> bool:
        before = max((r.page for r in rows[:i] if r.page), default=0)
        after = min((r.page for r in rows[i + 1:] if r.page), default=n + 1)
        if before < p < after:
            rows[i].text, rows[i].guess = str(p), True
            return True
        return False

    for i in range(1, len(rows)):
        if not rows[i].text.strip() and rows[i - 1].page and rows[i - 1].pages:
            done += put(i, rows[i - 1].page + rows[i - 1].pages)
    for i in range(len(rows) - 2, -1, -1):
        if not rows[i].text.strip() and rows[i + 1].page and rows[i].pages:
            done += put(i, rows[i + 1].page - rows[i].pages)
    return done


def sections_from(rows: list[Row], old: list[Section], n: int) -> list[Section]:
    """The plan the table describes: each row with a page runs to the next one. A chapter
    that stays where it was keeps all it had (kind, Part, a cut part-way down the page); one
    given another page is still that chapter: what it is, and whether he left it out, go with it."""
    was = {s.start_page: s for s in old if s.kind != SectionKind.FRONT_MATTER}
    subs = sorted((x for s in old for x in s.subsections), key=lambda x: (x.start_page, x.start_y))
    ones = sorted({str(k) for s in old for k in s.one_file or ()})      # the book's ticks: every chapter has them
    out: list[Section] = []
    for r in (r for r in rows if r.page):
        s = was.get(r.page)
        if s is not None:
            new = copy.copy(s)
        else:
            around = next((x for x in reversed(old) if x.start_page <= r.page), None)
            kind = SectionKind.APPENDIX if not r.number.strip() and letters(r.title).startswith("appendix") \
                else SectionKind.CHAPTER
            new = Section(r.page, n, kind, part=around.part if around is not None else "", source="manual")
        moved = was.get(r.start) if r.start is not None and r.start != r.page else None
        if moved is not None:
            new.kind, new.part, new.included = moved.kind, moved.part, moved.included
            new.keep_whole, new.hand_only, new.back = moved.keep_whole, moved.hand_only, moved.back
            new.none_of = list(moved.none_of or ())
        new.one_file = list(ones)
        new.end_said = any(x.end_said for x in old)
        new.title, new.number, new.paired_with = r.title.strip(), r.number.strip(), None
        new.certainty, new.why = (Certainty.CHECK, FILLED_WHY) if r.guess else (Certainty.SURE, "")
        out.append(new)
    for s, nxt in zip(out, [*out[1:], None]):
        if nxt is None:
            s.end_page, s.end_y = n, 1.0
        elif nxt.start_y > 0:
            s.end_page, s.end_y = nxt.start_page, nxt.start_y
        else:
            s.end_page, s.end_y = nxt.start_page - 1, 1.0
        a = (s.start_page, s.start_y)
        b = (nxt.start_page, nxt.start_y) if nxt is not None else (n + 1, 0.0)
        s.subsections = [copy.copy(x) for x in subs if a <= (x.start_page, x.start_y) < b]
    if out and (out[0].start_page > 1 or out[0].start_y > 0):
        first = out[0]
        end = (first.start_page, first.start_y) if first.start_y > 0 else (first.start_page - 1, 1.0)
        front = next((copy.copy(x) for x in old if x.kind == SectionKind.FRONT_MATTER and x.start_page == 1), None) \
            or Section(1, end[0], SectionKind.FRONT_MATTER, "Front matter", source="manual")
        front.end_page, front.end_y, front.subsections = end[0], end[1], []
        out.insert(0, front)
    pair(out)
    return out


class ChapterTable(QObject):
    changed = Signal()
    openChanged = Signal()

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self._b = backend
        self._model = DictListModel(["index", "number", "name", "printed", "page", "note", "bad", "guess"], self)
        self._rows: list[Row] = []
        self._start: list[Row] = []
        self._uid = -1
        self._n = 0
        self._moves = -1
        self._cur = -1
        self._listed = False

    # ------------------------------------------------------------ properties
    rows = Property(QObject, lambda s: s._model, constant=True)
    isOpen = Property(bool, lambda s: s._uid >= 0, notify=openChanged)
    current = Property(int, lambda s: s._cur, notify=changed)
    fromContents = Property(bool, lambda s: s._listed, notify=changed)
    pageCount = Property(int, lambda s: s._n, notify=changed)
    dirty = Property(bool, lambda s: s._rows != s._start, notify=changed)
    problem = Property(str, lambda s: s._problem(), notify=changed)
    canUse = Property(bool, lambda s: s._problem() == "", notify=changed)
    canFill = Property(bool, lambda s: fill(copy.deepcopy(s._rows), s._n) > 0, notify=changed)
    shownPage = Property(int, lambda s: s._shown(), notify=changed)

    def _shown(self) -> int:
        p = self._rows[self._cur].page if 0 <= self._cur < len(self._rows) else None
        return p if p and p <= self._n else 0

    def _problem(self) -> str:
        if not any(r.text.strip() for r in self._rows):
            return "Type the page at least one chapter starts on."
        bad = sum(1 for _, must in problems(self._rows, self._n) if must)
        return "" if not bad else "Put the row in red right first." if bad == 1 \
            else f"Put the {bad} rows in red right first."

    def _push(self) -> None:
        notes = problems(self._rows, self._n)
        self._model.set_rows([{"index": i, "number": r.number, "name": r.title, "printed": r.printed, "page": r.text,
                               "note": note, "bad": bad, "guess": r.guess}
                              for i, (r, (note, bad)) in enumerate(zip(self._rows, notes))])
        self.changed.emit()

    # ------------------------------------------------------------ opening and closing
    @Slot()
    def open(self) -> None:
        e = self._b._entry()
        if not e:
            self._b.message.emit("Add a book first.")
            return
        if not e.has_plan:      # still being read (audit 2.9 T8)
            self._b.message.emit("The chapters of this book are still being found. Open the table when they are.")
            return
        if e.uid == self._b._export_uid:
            self._b.message.emit("This book is being exported; change its chapters when that is done.")
            return
        if self._b._chapter_file_refuses():
            return
        self._uid, self._n, self._moves = e.uid, e.plan.page_count, e.moves
        self._listed = len(e.plan.listed) >= 3
        self._rows = rows_of(e.plan, e.engine_plan[0] if e.engine_plan else None)
        self._start = copy.deepcopy(self._rows)
        self._cur = next((i for i, r in enumerate(self._rows) if not r.page), 0 if self._rows else -1)
        self._push()
        self.openChanged.emit()

    @Slot()
    def close(self) -> None:
        """Cancel: the plan was never touched."""
        if self._uid >= 0:
            self._uid = -1
            self.openChanged.emit()

    # ------------------------------------------------------------ his edits
    def _row(self, i: int) -> Row | None:
        return self._rows[i] if 0 <= i < len(self._rows) else None

    @Slot(int)
    def select(self, i: int) -> None:
        if i != self._cur and self._row(i) is not None:
            self._cur = i
            self.changed.emit()

    @Slot(int, str)
    def setPage(self, i: int, text: str) -> None:
        r = self._row(i)
        if r is not None and r.text != text:
            r.text, r.guess = text, False
            self._push()

    @Slot(int, int)
    def nudge(self, i: int, by: int) -> None:
        r = self._row(i)
        if r is not None and r.page and 1 <= r.page + by <= self._n:
            self.setPage(i, str(r.page + by))

    @Slot(int)
    def confirm(self, i: int) -> None:
        """A page that was worked out is right."""
        r = self._row(i)
        if r is not None and r.guess:
            r.guess = False
            self._push()

    @Slot(int, str)
    def setName(self, i: int, text: str) -> None:
        r = self._row(i)
        if r is not None and r.title != text:
            r.title = text
            self._push()

    @Slot(int, str)
    def setNumber(self, i: int, text: str) -> None:
        r = self._row(i)
        if r is not None and r.number != text:
            r.number = text
            self._push()

    @Slot(int)
    def addRow(self, after: int) -> None:
        at = after + 1 if self._row(after) is not None else len(self._rows)
        self._rows.insert(at, Row())
        self._cur = at
        self._push()

    @Slot(int)
    def removeRow(self, i: int) -> None:
        if self._row(i) is not None:
            del self._rows[i]
            self._cur = min(self._cur, len(self._rows) - 1)
            self._push()

    @Slot()
    def fillEmpty(self) -> None:
        if fill(self._rows, self._n):
            self._push()

    @Slot(result=bool)
    def use(self) -> bool:
        """Make the plan from the table (one Undo step)."""
        e = self._b._entry()
        if self._problem() or self._uid < 0:
            return False
        if e and e.uid == self._uid and self._b._exporting_now(e):
            return False                    # the table stays open: nothing he typed is lost
        if not e or not e.has_plan or e.uid != self._uid or e.moves != self._moves:
            self._b.message.emit("The plan changed while the table was open, so nothing was used. Open it again.")
            self.close()
            return False
        self._b.use_chapter_table(sections_from(self._rows, e.plan.sections, e.plan.page_count))
        self.close()
        return True
