"""The whole book as a table (28 Dec 2026, the redesign's stage 2): app.workTable in QML. A row for each chapter, the
parts of an open one, and what is asked; one row is marked, and what is typed in its boxes is written at once.

It holds only which row is marked, a move shown and not kept (the draft), a typed text that was refused, and the way
back. Every change goes through the Backend's own slots, the part panel's (partRowsVm) or _Lines, which is Review's
part editor without its screen: a book is changed by the same code here and on the old screens. What is shown is
built in worktablerows.py. While the table is not shown nothing is done: a signal only marks what is held as old.
"""
from __future__ import annotations

import re
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.library import learned
from splitplus.log import get_logger
from splitplus.models import Section, SectionKind, SubSection
from splitplus.subsections import partnames
from splitplus.ui import chapterticks, worktablerows as rows_
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.partrows import PartRows
from splitplus.ui.partsvm import FIRST_HERE, STEP, PartsEditor
from splitplus.ui.workrows import At, again, holder, index_of, k_of, of_section, by_page, questions, section_at, to_look
from splitplus.ui.worktabledoes import Actions
from splitplus.ui.worktablerows import same

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry
    from splitplus.ui.models import Backend

log = get_logger(__name__)
NOTHING = "Nothing was changed."
GONE = "That row is not there any more. Nothing was changed."
TAKEN = "Another part begins there already."
A_PAGE = re.compile(r"\s*(?:p(?:age|g)?\s*\.?)?\s*([0-9]{1,9})\s*", re.I)
NO_REFUSAL = {"key": "", "box": "", "text": "", "why": ""}


class _Lines(PartsEditor):
    """Review's part lines without Review: open on the chapter of the marked part, and told so by WorkTable."""

    def _follow(self) -> None:
        """The plan changed: a chapter that is gone is let go (Undo puts copies in place of them all)."""
        e = self._b._entry()
        if self._open and (e is None or e.uid != self._uid or not e.has_plan or index_of(e.plan, self._section) < 0):
            self._open, self._section, self._sel = False, None, None

    def _rebuild(self) -> None:
        """(No lists of its own.)"""

    def _change_count(self) -> int:
        return 0

    def show(self, si: int, k: int) -> bool:
        e = self._b._entry()
        if e is None or not e.has_plan or not 0 <= si < len(e.plan.sections):
            return False
        s = e.plan.sections[si]
        self._uid, self._open, self._section = e.uid, True, s
        self._sel = s.subsections[k] if 0 <= k < len(s.subsections) else None
        self._sel_top = self._sel is None
        return True

    def spot(self, page: int, y: float) -> tuple[tuple[int, float] | None, str]:
        """Where the line shown goes when it is let go at this place, or why it cannot go there."""
        to, why = self._where(page, y)
        if to is None:
            return None, why or FIRST_HERE
        if partnames.at_top(self._section, SubSection(*to)):
            return None, FIRST_HERE
        return (None, TAKEN) if self._existing(to, but=self._sel) is not None else (to, "")

    def gap(self, page: int, y: float, by: int) -> tuple[tuple[int, float] | None, str]:
        """The next white gap down or up from this place (a page's top is one), as Shift+Down goes in Review."""
        s = self._section
        try:
            if by > 0:
                to = next(((page, g) for g in self._stops(page) if g > y + STEP), (page + 1, 0.0))
            else:
                up = [g for g in self._stops(page) if g < y - STEP]
                to = (page, up[-1]) if up else (page - 1, self._stops(page - 1)[-1]) if page > s.start_page else None
        except Exception as e:  # noqa: BLE001
            log.exception("page gaps could not be measured", extra={"page": page})
            return None, f"Page {page} could not be read to find the white space between lines ({e})."
        if to is None:
            return None, FIRST_HERE
        return (None, "Nothing of this chapter is below that line.") if to[0] > s.end_page else (to, "")


class Refused:
    """A typed text that could not be written: it waits in its box, on its own row."""
    __slots__ = ("at", "box", "text", "why")

    def __init__(self, at: At, box: str, text: str, why: str):
        self.at, self.box, self.text, self.why = at, box, text, why


class WorkTable(Actions, QObject):
    told = Signal()                       # rows, mark or page differ
    shownChanged = Signal()
    refusedChanged = Signal()
    editBox = Signal(str)                 # "number" | "name" | "start" | "end": that box has the keys, its text selected
    typeInto = Signal(str, str)           # the same, with this text in it (a digit pressed on a row)
    scrollTo = Signal(int)
    leaving = Signal(str, int, float)     # "chapter" | "part" | "page" | "missing": open it with the pages around it
    newOne = Signal(str)                  # "chapter" | "part": the single view places it

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self.b = backend
        self.e: "BookEntry | None" = None
        self.now: At | None = None                        # the marked row
        self.draft: tuple[int, float] | None = None       # a move shown and not kept
        self.bad: Refused | None = None
        self.look_at = 0                                  # another page he looks at beside the row (0: where it begins)
        self.look_end = False                             # the page shown is where it ends (its Ends box has the keys)
        self.asked: list[At] = []
        self._rows = DictListModel(rows_.ROLES, self)
        self._refs: list[tuple[str, At | None]] = []
        self._known: dict[str, At] = {}                   # keys of rows as they were: what is typed there still finds them
        self._head, self._mark, self._page = dict(rows_.HEAD), dict(rows_.MARK), dict(rows_.PAGE)
        self._refused = dict(NO_REFUSAL)
        self._opened: dict[int, list[tuple[Section, int, str]]] = {}      # book -> its open chapters
        self._stood: dict[int, At] = {}                   # book -> the row he left marked
        self._trail: dict[tuple[int, int, str], At] = {}  # (book, state, "undo" | "redo") -> the row that change was on
        self._menu: At | None = None
        self.still: rows_.Turned | None = None            # a page he turned at a part that went with it: it stays shown
        self._shown, self._old, self._holding = False, True, 0
        self.lines = _Lines(backend)
        backend.stateChanged.connect(self._follow)
        backend.ticksChanged.connect(self._follow)
        backend.settingsChanged.connect(self._follow)

    # ---- what QML reads ----------------------------------------------------------------
    def _read(self, name: str) -> Any:
        self._fresh()
        return getattr(self, name)

    def _set_shown(self, on: bool) -> None:
        if bool(on) == self._shown:
            return
        words = ""
        if not on:
            words = self._drop_words() or self._bad_words()
            self._pick()
            self.draft, self.bad, self.look_end, self.look_at = None, None, False, 0
            self.lines.close()
        self._shown, self._old = bool(on), True
        self.shownChanged.emit()
        if on:
            self._build()
        elif words:
            self.say(words)
        if self._refused["why"] and self.bad is None:
            self._refused = dict(NO_REFUSAL)
            self.refusedChanged.emit()

    shown = Property(bool, lambda s: s._shown, _set_shown, notify=shownChanged)
    rows = Property(QObject, lambda s: s._read("_rows"), constant=True)
    count = Property(int, lambda s: len(s._read("_rows").rows), notify=told)
    at = Property(int, lambda s: s._at_now(), notify=told)
    head = Property("QVariantMap", lambda s: s._read("_head"), notify=told)
    mark = Property("QVariantMap", lambda s: s._read("_mark"), notify=told)
    page = Property("QVariantMap", lambda s: s._read("_page"), notify=told)
    refused = Property("QVariantMap", lambda s: s._read("_refused"), notify=refusedChanged)

    def _at_now(self) -> int:
        self._fresh()
        return next((i for i, (_, at) in enumerate(self._refs) if same(at, self.now)), -1)

    def say(self, text: str) -> None:
        if text:
            self.b.message.emit(text)

    def name_of(self, s: Section) -> str:
        return "Front pages" if s.kind == SectionKind.FRONT_MATTER else self.b._name_of(s)

    # ---- keeping up with the book --------------------------------------------------------
    def _follow(self) -> None:
        self._old = True
        self._fresh()

    def _fresh(self) -> None:
        if self._shown and self._old and not self._holding:
            self._build()

    @contextmanager
    def _held(self):
        """One change of his is several signals: the table is built once, when it is all done."""
        self._holding += 1
        try:
            yield
        finally:
            self._holding -= 1
            self._old = True

    def _strict(self, at: At | None) -> At | None:
        """The same row in the plan as it is now, or None: never what took its place in the list."""
        if at is None or self.e is None or at.kind == "sec" and section_at(self.e.plan, at) is None:
            return None
        new = again(self, at)
        return new if new is not None and new.kind == at.kind else None

    def _build(self) -> None:
        """Find everything again in the book as it is now, and tell QML when something shown differs."""
        b, self._old = self.b, False
        e = b._entry()
        e = e if e is not None and e.has_plan and e.plan.sections else None
        left, note = self.e, ""
        if left is not None and (e is None or e.uid != left.uid):
            note = self._drop_words() or self._bad_words()
            if self.now is not None:
                self._stood[left.uid] = self.now
            self.still = None
            self.now, self.draft, self.bad, self.look_end, self._known, self._menu = None, None, None, False, {}, None
            self.look_at = 0
        self.e = e
        if e is not None:
            self.asked = questions(self, by_page)
            was = self.now if self.now is not None else self._stood.pop(e.uid, None)
            now = self._strict(was)
            if self.still is not None:                    # a page he turned: its part may be back
                back = rows_.after_turning(self, self.still)
                if not isinstance(back, rows_.Turned):
                    now, self.still = back or now, None
            elif now is None and was is not None:
                self.still = rows_.after_turning(self, was)
            if now is None and was is not None:
                note = note or self._drop_words()
                self.draft, self.look_end = None, False
                now = rows_.fallback(self, was.page, was.y)
            self.now = now or next(iter(self.todo()), None) or of_section(e.plan.sections[0])
            if not same(self.now, was) or self.draft is not None or self.look_at > e.plan.page_count:
                self.look_at = 0
            if self.draft == (self.now.page, self.now.y):
                self.draft = None
            if self.bad is not None:
                at = self._strict(self.bad.at)
                self.bad = Refused(at, self.bad.box, self.bad.text, self.bad.why) if at is not None else None
            rows, self._refs, head = rows_.table_rows(self)
            self._known |= {k: at for k, at in self._refs if at is not None}
            mark, page = rows_.mark(self, self.key_of(self.now)), rows_.page(self)
        else:
            self.now, self.asked, rows, self._refs = None, [], [], []
            head, mark, page = dict(rows_.HEAD), dict(rows_.MARK), dict(rows_.PAGE)
        new = rows != self._rows.rows
        if new:
            self._rows.set_rows(rows)
        if new or (head, mark, page) != (self._head, self._mark, self._page):
            self._head, self._mark, self._page = head, mark, page
            self.told.emit()
        refused = dict(NO_REFUSAL) if self.bad is None else \
            {"key": self.key_of(self.bad.at), "box": self.bad.box, "text": self.bad.text, "why": self.bad.why}
        if refused != self._refused:
            self._refused = refused
            self.refusedChanged.emit()
        self.say(note)

    def key_of(self, at: At) -> str:
        key = next((k for k, x in self._refs if same(x, at)), "")
        if not key:                                       # a part of a closed chapter: no row now, a key all the same
            key = rows_._key(at)
            self._known.setdefault(key, at)
        return key

    def _by_key(self, key: str) -> At | None:
        if not key:
            return self.now
        return next((at for k, at in self._refs if k == key), None) or self._strict(self._known.get(key))

    def question(self, at: At | None = None) -> At | None:
        """The open question about this row (the marked one), if there is one."""
        at = at or self.now
        return next((q for q in self.asked if q.kind == at.kind and q.obj is at.obj and (at.kind != "problem" or q.n == at.n)), None)

    def todo(self) -> list[At]:
        """Still to do, in the book's order: the open questions, and the sure starts he has not looked at."""
        return sorted(self.asked + [of_section(s) for s in to_look(self.e)], key=by_page) if self.e is not None else []

    def _pick(self) -> None:
        """The old screens' picked chapter and page are the marked row's (All pages, a dialog, F12)."""
        if self.e is None or self.now is None or not self.now.page:
            return
        s = self.now.sec if self.now.sec is not None else holder(self.e.plan, self.now.page)
        self._select(s)
        if self.b._page != self.now.page:
            self.b.selectPage(self.now.page)

    # ---- which row is marked -----------------------------------------------------------------
    def _ready(self) -> bool:
        self._fresh()
        return self._shown and self.e is not None and self.now is not None

    def _drop_words(self) -> str:
        if self.draft is None or self.now is None:
            return ""
        name = self._name_now(self.now)
        return f"The start of “{name}” was not moved. Press Enter to keep a move."

    def _name_now(self, at: At) -> str:
        if at.kind != "part":
            return self.name_of(at.sec) if at.sec is not None else at.title or f"Page {at.page}"
        r = rows_.row_of(self, at)
        return r["title"] if r else "the part"

    def _bad_words(self) -> str:
        return (f"“{self.bad.text}” was not kept. " if self.bad.text else "") + self.bad.why if self.bad is not None else ""

    def _to(self, at: At | None, end: bool = False, still: "rows_.Turned | None" = None) -> None:
        """This row is marked; a move shown on another one goes, and he is told."""
        if at is None:
            return self._again()
        self.still = still
        other = not same(at, self.now)
        words = self._drop_words() if other else ""
        if other:
            self.draft = None
        self.now, self.look_end, self.look_at = at.copy(), end, 0
        self._again()
        if other:
            self.scrollTo.emit(self._at_now())
        self.say(words)

    def _again(self) -> None:
        self._old = True
        self._fresh()

    def _lines_of(self) -> list[At]:
        return [at for _, at in self._refs if at is not None]

    def _index(self, at: At | None = None) -> int:
        return next((i for i, x in enumerate(self._lines_of()) if same(x, at or self.now)), 0)

    @Slot(str, int, float)
    def openAt(self, kind: str, page: int, y: float) -> None:
        if self._ready():
            self.draft = None
            self._to(rows_.find(self, kind, page, y) or rows_.fallback(self, page, y) or self._lines_of()[0])
            self.scrollTo.emit(self._at_now())

    @Slot(result="QVariantMap")
    def here(self) -> dict:
        if not self._ready():
            return {"kind": "", "page": 0, "y": 0.0}
        kind = self.now.kind
        return {"kind": kind if kind in ("part", "page", "missing") else "chapter", "page": self.now.page, "y": float(self.now.y)}

    @Slot(str)
    def setMark(self, key: str) -> None:
        if self._ready() and key and not same(self._by_key(key), self.now):
            self._to(self._by_key(key))

    @Slot(int)
    def step(self, by: int) -> None:
        if self._ready() and by:
            rows = self._lines_of()
            self._to(rows[max(0, min(len(rows) - 1, self._index() + by))])

    @Slot()
    def first(self) -> None:
        if self._ready():
            self._to(self._lines_of()[0])

    @Slot()
    def last(self) -> None:
        if self._ready():
            self._to(self._lines_of()[-1])

    @Slot(int)
    def walk(self, by: int) -> None:
        if not self._ready() or not by:
            return
        secs, s = self.e.plan.sections, self._chapter()
        i = index_of(self.e.plan, s)
        if by < 0 and self.now.kind != "sec" and i >= 0:      # from inside a chapter: its own row first
            return self._to(of_section(secs[i]))
        self._to(of_section(secs[max(0, min(len(secs) - 1, i + (1 if by > 0 else -1)))]))

    def _chapter(self) -> Section | None:
        """The chapter the marked row is, or lies in."""
        return self.now.sec if self.now.sec is not None else holder(self.e.plan, self.now.page) if self.now.page else None

    @Slot()
    def nextQuestion(self) -> None:
        if not self._ready():
            return
        here = self.question()
        rest = [q for q in self.asked if q is not here]
        if not rest:
            return self.say("No questions are open." if here is None else "This is the only question left.")
        self._to(self._after(rest, by_page(here or self.now)))

    @staticmethod
    def _after(them: list[At], p: tuple) -> At:
        return next((q for q in them if by_page(q) > p), them[0])

    def _next(self, p: tuple) -> None:
        """After an answer at place p: the next thing still to do, then round again; else he stays."""
        self._fresh()
        left = self.todo()
        self._to(self._after(left, p) if left else self.now)

    # ---- parts shown or not ---------------------------------------------------------------------
    def opened(self) -> set[int]:
        out, plan = set(), self.e.plan
        kept, where = self._opened.get(self.e.uid, []), {id(s): i for i, s in enumerate(plan.sections)}
        for n, (s, page, title) in enumerate(kept):
            i = where[id(s)] if id(s) in where else PartRows._again(plan.sections, s, page, title)
            if i >= 0:
                out.add(i)
                kept[n] = (plan.sections[i], plan.sections[i].start_page, plan.sections[i].title)
        return out

    def _open_these(self, which: set[int]) -> None:
        secs = self.e.plan.sections
        self._opened[self.e.uid] = [(secs[i], secs[i].start_page, secs[i].title) for i in sorted(which)]

    @Slot(str)
    def toggleOpen(self, key: str) -> None:
        at = self._by_key(key) if self._ready() else None
        if at is None or at.sec is None:
            return
        i, now = index_of(self.e.plan, at.sec), self.opened()
        if i in now or at.kind == "part":
            self._open_these(now - {i})
            if self.now.kind == "part" and self.now.sec is at.sec:
                return self._to(of_section(at.sec))           # its row goes: the chapter's own is marked
        elif rows_.subs_of(self, at.sec, i):
            self._open_these(now | {i})
        self._again()

    @Slot()
    def toggleAllOpen(self) -> None:
        if self._ready():
            on = not self._head["allOpen"]
            self._open_these({i for i, s in enumerate(self.e.plan.sections) if rows_.subs_of(self, s, i)} if on else set())
            if not on and self.now.kind == "part":
                return self._to(of_section(self.now.sec))
            self._again()
            self.scrollTo.emit(self._at_now())                # the rows above it are more or fewer: it stays in sight

    # ---- one change ------------------------------------------------------------------------------------
    def _change(self, at: At, fn) -> str:
        """Do one edit about `at`: "" = the book was changed, else what the app said about it. A refused one leaves
        nothing behind, not even the tick that bringing a part to the front gives it."""
        b, e = self.b, self.e
        heard: list[str] = []

        def hear(text: str) -> None:
            heard.append(text)
        seen, moves, before = list(e.parts_seen), e.moves, at.copy()
        b.message.connect(hear)
        try:
            with self._held():
                fn()
        finally:
            b.message.disconnect(hear)
        if e.moves == moves:
            if e.parts_seen != seen:
                e.parts_seen[:] = seen
                b.partRowsVm.clear()                          # (else it would tick it again at the next change)
            return heard[-1] if heard else NOTHING
        self.asked = questions(self, by_page)
        self._trail[(e.uid, e.edits, "undo")] = before           # (by the state Undo leaves, as in workvm)
        self._trail[(e.uid, e.edits, "redo")] = self._strict(at) or rows_.fallback(self, at.page, at.y) or before
        return ""

    def _done(self, why: str) -> bool:
        """After an edit that is no cell: what was refused without a word is said."""
        if why == NOTHING:
            self.say(why)
        self._again()
        return not why

    def _select(self, s: Section | None) -> bool:
        i = index_of(self.e.plan, s)
        if i >= 0 and self.b._sel != i:
            self.b.selectSection(i)
        return i >= 0

    def _part_in_front(self, at: At) -> bool:
        """The part's own panel (partView) has it in front: its actions are used here. It is ticked as looked at."""
        v, i, k = self.b.partRowsVm, index_of(self.e.plan, at.sec), k_of(at.sec, at.obj)
        with self._held():
            v.select(i, k)
        return v._row is not None and v._section is at.sec and v._row["k"] == k

    # ---- the cells ------------------------------------------------------------------------------------------
    @Slot(str, str, str, result=str)
    def keep(self, key: str, box: str, text: str) -> str:
        """Write one cell. "" = written, or nothing to change; else why not (the text waits in its box)."""
        if not self._ready() or box not in rows_.COLS:
            return NOTHING
        at, text = self._by_key(key), str(text or "")
        if at is None:
            self.say(GONE)
            return GONE
        at = at.copy()
        why = self._write(at, box, text)
        if why:
            self.bad = Refused(at, box, text, why)
        elif self.bad is not None and same(self._strict(self.bad.at), self._strict(at)) and self.bad.box == box:
            self.bad = None
        self._again()
        return why

    def _write(self, at: At, box: str, text: str) -> str:
        b, s = self.b, at.sec
        now, cannot = rows_.boxes(self, at)[box]
        if cannot:
            return cannot
        words = " ".join(text.split())
        if box == "number":
            return "" if words == now else self._change(at, lambda: self._select(s) and b.renameSection(s.title, words))
        if box == "name":
            if at.kind == "part":
                return "" if partnames.typed(words) == now else \
                    self._change(at, lambda: self._part_in_front(at) and b.partRowsVm.rename(words))
            return "" if words == now else self._change(at, lambda: self._select(s) and b.renameSection(words, s.number or ""))
        m, last, mine = A_PAGE.fullmatch(text), self.e.plan.page_count, same(at, self.now)
        page = int(m[1]) if m else 0
        if not page:
            return "Type a page number."
        if page > last:
            return f"The book has {last} pages."
        if box == "start" and mine and self.draft is not None:
            if page == self.draft[0]:                         # what the box shows already: a move is kept with Enter only
                return ""
            if page == at.page:
                self.draft = None
        if str(page) == now:
            return ""
        if box == "start":
            why = self._start(at, page) if at.kind == "sec" else \
                self._change(at, lambda: self._part_in_front(at) and b.partRowsVm.moveStartTo(page))
        else:
            why = self._change(at, (lambda: self._select(s) and b.moveEndTo(page)) if at.kind == "sec" else
                               lambda: self._part_in_front(at) and b.partRowsVm.moveEndTo(page))
        if not why and mine:
            self.draft, self.look_end = None, box == "end"
        return why

    def _start(self, at: At, page: int, y: float = 0.0) -> str:
        """The chapter begins at this place: the move, "yes, it starts here" and the tick, all in one Undo step."""
        b, e, s = self.b, self.e, at.sec

        def do() -> None:
            moves = e.moves
            if not self._select(s):
                return
            b.placeStart(page, y)
            if e.moves != moves and (s.start_page, s.start_y) == (page, y):
                learned.answer(s)                             # (before the reason goes: which doubt he answered is kept)
                s.why = ""
                chapterticks.tick(e, s)
                b._refresh_plan()
                b.selectedSectionChanged.emit()
        return self._change(at, do)

    @Slot(str, str)
    def drop(self, key: str, box: str) -> None:
        if self.bad is not None and self.bad.box == box and (not key or key == self._refused["key"]):
            self.bad = None
            self._again()

    def _boxes(self, at: At) -> list[str]:
        have = rows_.boxes(self, at)
        return [c for c in rows_.COLS if not have[c][1]]

    @Slot(str, str, int, result="QVariantMap")
    def nextBox(self, key: str, box: str, by: int) -> dict:
        """Where Tab goes from this box: the row's next one, else the next row's first; box "" = there is no other."""
        at = self._by_key(key) if self._ready() else None
        if at is None or not by:
            return {"key": self._mark["key"], "box": ""}
        own, by = self._boxes(at), 1 if by > 0 else -1
        cols = list(rows_.COLS)
        ahead = [c for c in own if (cols.index(c) - (cols.index(box) if box in cols else -1)) * by > 0]
        if ahead:
            to = ahead[0 if by > 0 else -1]
        else:
            rows, to = self._lines_of(), ""
            i = self._index(at) + by
            while 0 <= i < len(rows) and not self._boxes(rows[i]):
                i += by
            if 0 <= i < len(rows):
                at, own = rows[i], self._boxes(rows[i])
                to = own[0 if by > 0 else -1]
        self._to(at, end=(to or box) == "end")
        return {"key": self._mark["key"], "box": to}

    @Slot(int, str, result=str)
    def boxInRow(self, by: int, box: str) -> str:
        if not self._ready():
            return ""
        self.step(by)
        if box not in self._boxes(self.now):
            return ""
        self._to(self.now, end=box == "end")
        return box

    @Slot(str)
    def digit(self, d: str) -> None:
        if not self._ready() or not d.isdigit():
            return
        if self.now.kind == "part":
            self.nameKey(int(d))
        elif "start" in self._boxes(self.now):
            self.typeInto.emit("start", d)

    @Slot(str)
    def edit(self, box: str) -> None:
        if not self._ready() or box not in rows_.COLS:
            return
        why = rows_.boxes(self, self.now)[box][1]
        if why:
            return self.say(why)
        self._to(self.now, end=box == "end")
        self.editBox.emit(box)

    @Slot(int)
    def nameKey(self, n: int) -> None:
        names = self.b.settings.names()
        if self._ready() and self.now.kind == "part" and 1 <= n <= min(9, len(names)):
            self.keep(self._mark["key"], "name", names[n - 1])

    @Slot(str, result=str)
    def nameHint(self, text: str) -> str:
        return self.lines.nameHint(text)

    @Slot(str, result=list)
    def nameChoices(self, text: str) -> list:
        return self.lines.nameChoices(text)

    def shutdown(self) -> None:
        self._shown = False
        self.lines.shutdown()
