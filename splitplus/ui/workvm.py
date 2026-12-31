"""The new working screen (28 Dec 2026, the Preview only): one question, one chapter or three starts in front,
Enter for yes, Delete for no, and on to the next one by itself. app.work in QML.

It holds only what is in front, the move being tried (the draft) and the way back. Every edit goes through the
Backend's own slots, or through Lines, which is the part editor of Review without its screen, so a book is changed
by the very same code here and on the old screens. What the screen shows is built in workrows.py.

Nothing happens here while the screen is not shown: a signal only marks what is held as old.
"""
from __future__ import annotations

import copy
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.library import learned
from splitplus.log import get_logger
from splitplus.models import Certainty, Section, SectionKind, SubKind, SubSection
from splitplus.subsections import partnames
from splitplus.ui import chapterticks, startplace, workparts, workrows as rows_
from splitplus.ui.backend_common import CHAPTER_FILE_STAYS, PAGES_WOULD_BE_LOST, _plural, _touch
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.partrows import hold
from splitplus.ui.placewords import new_words
from splitplus.ui.partsvm import FIRST_HERE, STEP, PartsEditor
from splitplus.ui.workback import AsOpened
from splitplus.ui.workdoes import PART_TAKEN, Actions
from splitplus.ui.workmenus import Menus
from splitplus.ui.workparts import PartsCheck
from splitplus.ui.workrows import At, again, holder, index_of, k_of, of_part, of_section, order

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry
    from splitplus.ui.models import Backend

log = get_logger(__name__)


class Lines(PartsEditor):
    """Review's part lines without Review: open on the chapter in front, and told so by WorkScreen."""

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self.same_step = False           # the second half of one change: it has its Undo step already

    def _follow(self) -> None:
        """(WorkScreen says which chapter: `on`.)"""

    def _rebuild(self) -> None:
        """(No lists of its own.)"""

    def _change_count(self) -> int:
        return 0

    def on(self, e: "BookEntry", s: Section, sub: SubSection | None = None) -> "Lines":
        self._open, self._uid, self._section = True, e.uid, s
        self._sel, self._sel_top = sub, sub is None
        return self

    def _edit(self, what: str) -> bool:
        return True if self.same_step else super()._edit(what)

    def can_be_named(self, page: int, y: float, name: str) -> bool:
        """Would a new line there keep this name? (Not when the part beside it would be taken for the same one and
        cannot stand clear of it: rename refuses that, but only once the line is made.)"""
        at, _ = self._where(page, y)
        if at is None:
            return True                                  # place() says why
        new = SubSection(at[0], at[1], SubKind.THEORY, "", Certainty.SURE, "placed by you", "", by_hand=True)
        s = copy.copy(self._section)
        s.subsections = sorted([x for x in s.subsections if x.by_hand or partnames.twin_of(x, [new]) is None] + [new],
                               key=lambda x: (x.start_page, x.start_y))
        return hold(s, new, [k for k, x in enumerate(s.subsections) if self._cuts(x)], self.gap_for,
                    name=partnames.typed(name)[:80]) is not None

    def next_gap(self, page: int, y: float, by: int) -> tuple[int, float] | None:
        """The white gap after (or before) this place, a page's top being one, as Shift+Down goes in Review."""
        s = self._section
        try:
            if by > 0:
                return next(((page, g) for g in self._stops(page) if g > y + STEP), (page + 1, 0.0))
            up = [g for g in self._stops(page) if g < y - STEP]
            return (page, up[-1]) if up else (page - 1, self._stops(page - 1)[-1]) if page > s.start_page else None
        except Exception as e:  # noqa: BLE001
            log.exception("page gaps could not be measured", extra={"page": page})
            self._b.message.emit(f"Page {page} could not be read to find the white space between lines ({e}).")
            return None


class WorkScreen(Actions, Menus, PartsCheck, QObject):
    told = Signal()                 # something shown differs
    shownChanged = Signal()
    editBox = Signal(str)           # "name" | "number" | "page": that box, its text selected
    goOld = Signal(int)             # a place of the old screens

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self.b = backend
        self.e: "BookEntry | None" = None
        self.at: At | None = None
        self.draft: tuple[int, float] | None = None       # a move shown and not kept
        self.asked: list[At] = []
        self.counts = (0, 0)
        self._rows = DictListModel(rows_.ROLES, self)
        self._refs: dict[str, At] = {}
        self._front, self._look, self._parts = rows_.front(self), dict(rows_.LOOK), dict(workparts.LOOK)
        self._numbers = (0, 0, 0, 0, False, dict(rows_.NONE_LEFT))
        self._stood: dict[int, At] = {}                   # book -> where he stood in it
        self._passed: dict[int, list[At]] = {}            # book -> the threes gone by, for Back
        self._trail: dict[tuple[int, int, str], At] = {}  # (book, state, "undo" | "redo") -> where that change was made
        self._answered: dict[tuple[int, int], tuple] = {} # the same -> the possible starts he had answered then
        self._was: dict[int, AsOpened] = {}               # book -> how it was when it was opened today
        self._centre = 0
        self._shown, self._old, self._holding, self._said = False, True, 0, 0
        self.lines = Lines(backend)
        backend.message.connect(self._count_said)
        backend.ticksChanged.connect(self._follow)        # (stateChanged sends it too)
        backend.settingsChanged.connect(self._follow)

    # ---- what QML reads ------------------------------------------------------------
    def _read(self, name: str) -> Any:
        self._fresh()
        return getattr(self, name)

    def _set_shown(self, on: bool) -> None:
        if bool(on) == self._shown:
            return
        if not on:
            self._drop(say=False)
        self._shown, self._old = bool(on), True
        self.shownChanged.emit()
        if on:
            self._build()

    shown = Property(bool, lambda s: s._shown, _set_shown, notify=shownChanged)
    rows = Property(QObject, lambda s: s._read("_rows"), constant=True)
    front = Property("QVariantMap", lambda s: s._read("_front"), notify=told)
    look = Property("QVariantMap", lambda s: s._read("_look"), notify=told)
    partsLook = Property("QVariantMap", lambda s: s._read("_parts"), notify=told)
    needCount = Property(int, lambda s: s._read("_numbers")[0], notify=told)
    lookCount = Property(int, lambda s: s._read("_numbers")[1], notify=told)
    seenCount = Property(int, lambda s: s._read("_numbers")[2], notify=told)
    allCount = Property(int, lambda s: s._read("_numbers")[3], notify=told)
    canThrowAway = Property(bool, lambda s: s._read("_numbers")[4], notify=told)
    places = Property("QVariantMap", lambda s: s._read("_numbers")[5], notify=told)      # {"chapters", "parts", "pages"}: what is left there

    @property
    def busy(self) -> bool:
        """He is in the middle of something: a book added a while ago does not come to the front by itself."""
        return self._shown and (self.draft is not None or self.at is not None and self.at.kind == "new")

    def _count_said(self, *_: Any) -> None:
        self._said += 1

    def say(self, text: str) -> None:
        self.b.message.emit(text)

    # ---- keeping up with the book -----------------------------------------------------
    def _follow(self) -> None:
        self._old = True
        if self._holding:
            return
        if self._shown:
            self._build()
        elif self.b.offersNew:                              # (on an old screen for now: his changes there count too)
            self._keep_as_opened()

    def _keep_as_opened(self) -> None:
        for uid in self._was.keys() - {e.uid for e in self.b._entries}:
            del self._was[uid]
        for e in self.b._entries:
            if not e.has_plan:
                continue
            kept = self._was.get(e.uid)
            if kept is None or kept.generation != e.generation:
                self._was[e.uid] = AsOpened(e)
            else:
                kept.add_found(e)

    def kept_sections(self, e: "BookEntry") -> list[Section] | None:
        """What a part search finds goes into the kept copy too: it is nobody's change (Backend._plan_copies)."""
        kept = self._was.get(e.uid)
        return kept.sections if kept is not None and kept.generation == e.generation else None

    def unsearched(self, e: "BookEntry") -> list[Section] | None:
        """The kept copy while no part search has answered yet: the one about to begin does (_look_for_parts)."""
        kept = self._was.get(e.uid)
        return kept.sections if kept is not None and not kept.searched else None

    @contextmanager
    def _held(self):
        """One change of his is several signals: the screen is built once, when it is all done."""
        self._holding += 1
        try:
            yield
        finally:
            self._holding -= 1
            self._old = True

    def _fresh(self) -> None:
        if self._old and not self._holding:
            self._build()

    @Slot()
    def refresh(self) -> None:
        self._old = True
        self._fresh()

    def _build(self) -> None:
        """Find everything again in the book as it is now, and tell QML when something shown differs."""
        b, self._old = self.b, False
        self._keep_as_opened()
        e = b._entry()
        e = e if e is not None and e.has_plan and e.plan.sections else None
        left, note = self.e, ""
        if left is not None and (e is None or e.uid != left.uid):
            note = self._drop_words()
            self.draft = None
            if self.at is not None:
                self._stood[left.uid] = self.at.before if self.at.kind == "new" and self.at.before is not None else self.at
            self.at, self._centre = None, 0              # (the page number of one book says nothing in another)
        self.e = e
        if e is not None:
            if self.at is None and e.uid in self._stood:
                self.at = self._stood.pop(e.uid)
            self.asked = rows_.questions(self)
            was, now = self.at, again(self, self.at)
            if now is None and was is not None and was.page and was.kind not in ("end", "parts"):
                s = holder(e.plan, was.page, was.y)          # its question is gone: its page stays in front
                now = of_section(s) if s is not None else None
            if now is not None and now.kind == "end" and (self.asked or rows_.to_look(e) or workparts.left(self)):
                now = None                                   # something turned up: not everything is checked
            if self.draft is not None and (now is None or was is None or now.kind != was.kind):
                note, self.draft = self._drop_words(), None
            own = [s for s in e.plan.sections if s.included and s.kind != SectionKind.FRONT_MATTER]
            self.counts = (sum(1 for s in own if chapterticks.looked(e, s)), len(own))
            self.at = now if now is not None else self._next(order(was) if was is not None and was.kind == "parts" else None)
            if self.draft is not None and self.draft == (self.at.page, self.at.y) and self.at.kind != "new":
                self.draft = None
            rows, self._refs = rows_.list_rows(self)
            kept = self._was.get(e.uid)
            numbers = (len(self.asked), len(rows_.to_look(e)), *self.counts, kept is not None and kept.differs(e), self._places())
        else:
            self.at, self.asked, self.counts, rows, self._refs = None, [], (0, 0), [], {}
            numbers = (0, 0, 0, 0, False, dict(rows_.NONE_LEFT))
        front, look, parts = rows_.front(self), rows_.look(self), workparts.look(self)
        new = rows != self._rows.rows
        if new:
            self._rows.set_rows(rows)
        if new or front != self._front or look != self._look or parts != self._parts or numbers != self._numbers:
            self._front, self._look, self._parts, self._numbers = front, look, parts, numbers
            self.told.emit()
        if self._shown and self.at is not None:
            self._pick()
        if note:
            self.say(note)

    def _pick(self) -> None:
        """The old screens' picked chapter and page are the ones in front (F12, All pages, the ribbon)."""
        b, page = self.b, self._front["page"]
        if b.workTableVm.shown or b.workPagesVm.panel:
            return                                       # the table, All pages or Bad pages lies over it: what is picked there counts
        if b.partsVm.isOpen or b.chapterTableVm.isOpen or b.partsPlanVm.isOpen:
            return                                       # Review or a table over this screen has its own pick
        i = index_of(self.e.plan, self.at.sec)
        with self._quiet():
            if i >= 0 and b._sel != i:
                b.selectSection(i)
            if self.at.kind != "part":                   # (F12: the old keys act on the chapter in front, not on a part left)
                b.partRowsVm.clear()
            if page and b._page != page:
                b.selectPage(page)

    @contextmanager
    def _quiet(self):
        self._holding += 1
        try:
            yield
        finally:
            self._holding -= 1

    # ---- where things are ---------------------------------------------------------------
    def place(self) -> tuple[int, float]:
        if self.draft is not None:
            return self.draft
        if self.at.kind == "missing" and not self.at.page:     # (no page was found: the pages near where he was)
            return max(1, self._centre), 0.0
        return self.at.page, self.at.y

    def window(self, page: int) -> int:
        """The page the small pages are centred on: it stays while a move is tried inside them."""
        a = max(1, min(self._centre - 3, self.e.plan.page_count - 7))
        if self.draft is None and not (self.at.kind == "missing" and self._centre) and self.at.kind != "new" \
                or not a <= page <= a + 7 or not self._centre:
            self._centre = page
        return self._centre

    def question(self, at: At | None = None) -> At | None:
        """The open question about what is in front, if there is one."""
        at = at or self.at
        return None if at is None else next((q for q in self.asked if q.kind == at.kind and q.obj is at.obj
                                             and (at.kind != "problem" or q.n == at.n)), None)

    def one_chapter(self) -> bool:
        """A chapter file, with its chapter (not one of its parts) in front: a place on its pages is a new part's."""
        return self.e is not None and self.e.whole_file and self.at is not None and self.at.kind == "sec"

    def is_guess(self, at: At) -> bool:
        """A part Split+ found in a chapter file: it is cut only once he says yes to it."""
        return self.e.whole_file and at.kind == "part" and at.obj is not None and not at.obj.by_hand and not self._is_top(at)

    def can_back(self) -> bool:
        return bool(self.e and self._passed.get(self.e.uid))

    def _next(self, p: tuple | None) -> At:
        """What comes after an answer at place p: he stays among the chapters, the parts or the pages while anything
        is left there (questions first, then the starts or the parts to look at); then the first of the three
        that has something left; then nothing is."""
        self.asked = rows_.questions(self)
        here = rows_.place_at(p) if p is not None else ""
        for place in dict.fromkeys((here, *rows_.PLACES) if here else rows_.PLACES):
            at = self._next_in(place, p if place == here else None)
            if at is not None:
                return at
        if self.e.whole_file:                            # a chapter file: its one chapter stays in front
            return of_section(self.e.plan.sections[0])
        own = [s for s in self.e.plan.sections if s.kind != SectionKind.FRONT_MATTER and s.included] or self.e.plan.sections
        end = of_section(own[-1])
        end.kind = "end"
        return end

    def _next_in(self, place: str, p: tuple | None) -> At | None:
        q = rows_.next_asked(self.asked, p, place)
        if q is not None:
            return q.copy()
        if place == "chapters":
            left = rows_.to_look(self.e)
            return again(self, At("look", batch=[of_section(s) for s in left[:3]])) if left else None
        # (from a question about a part the check begins at the first chapter; inside the check it goes on from where he is)
        return self._next_parts(p if p is not None and p[0] == 4 else None) if place == "parts" else None

    def _places(self) -> dict[str, Any]:
        """What is left in each place of the bar, and in words; -1 = no number there (parts are not checked in this book)."""
        ask = {k: sum(1 for q in self.asked if rows_.place_at(order(q)) == k) for k in rows_.PLACES}
        starts, parts = len(rows_.to_look(self.e)), len(workparts.left(self))
        checked = ask["parts"] > 0 or workparts.in_use(self) and self.e.parts_done and not self.e.parts_running
        what, bad = rows_.noun(self.e), self.b._rescan.rowCount()

        def say(questions: int, look: int, of: str) -> str:
            words = [_plural(questions, "question")] if questions else []
            return ", ".join(words + ([f"{look} {of} to look at"] if look else [])) or "No questions left here"
        return {"chapters": ask["chapters"] + starts, "parts": ask["parts"] + parts if checked else -1, "pages": ask["pages"],
                "chaptersText": say(ask["chapters"], starts, "start" if starts == 1 else "starts"),
                "partsText": say(ask["parts"], parts, what if parts == 1 else what + "s") if checked else "",
                "pagesText": say(ask["pages"], 0, "") if ask["pages"] or not bad or self.e.whole_file
                else f"{_plural(bad, 'page')} worth scanning again"}

    def not_found(self) -> int:
        """Starts the book names and Split+ did not place, while this screen is the one that asks about them."""
        if not self._shown or self.e is None:
            return 0
        self._fresh()
        return sum(1 for x in self.asked if x.kind == "missing")

    def _go_on(self, p: tuple, link: At | None = None) -> None:
        """After an answer: back to the three, or the parts, it was opened from while they are there, else the next."""
        self.draft = None
        back = again(self, link) if link is not None else None
        if back is not None and back.kind == "look":
            back.focus = next((i for i, x in enumerate(back.batch) if not chapterticks.looked(self.e, x.obj)), 0)
            back = again(self, back)
        self.at = back or self._next(p)

    def _link(self) -> At | None:
        return self.at.before if self.at.back else None

    def _drop_words(self) -> str:
        at = self.at
        if at is None:
            return ""
        if at.kind == "new":
            return f"The new {at.what} was not made."
        if self.draft is None:
            return ""
        if at.kind == "part":
            r = self._row_of(at)
            return f"“{r['title'] if r else 'The part'}” was not moved. Press Enter to keep a move."
        return f"The start of “{at.title or (self.b._name_of(at.sec) if at.sec is not None else 'it')}” was not moved. " \
               "Press Enter to keep a move."

    def _drop(self, say: bool = True) -> None:
        """He goes elsewhere: a move not kept with Enter goes, and he is told."""
        text = self._drop_words() if say else ""
        self.draft = None
        if self.at is not None and self.at.kind == "new":
            self.at = self.at.before
        if text:
            self.say(text)

    def _ready(self) -> bool:
        self._fresh()
        return self.e is not None and self.at is not None

    def _show(self, at: At | None) -> None:
        if at is not None:
            self.at = at
        self._old = True
        if self._shown:
            self._build()

    # ---- making a change --------------------------------------------------------------------
    def _change(self, fn, at: At | None = None) -> bool:
        """Do one edit about `at`; True when the book was changed. Remembers where it was made, for Undo and Redo."""
        e, was, moves = self.e, self.e.edits, self.e.moves
        stood = (self.at.before if self.at.kind == "new" else self.at).copy()
        about, said = at or self.at, (list(e.suggestions_taken), list(e.suggestions_dismissed))
        with self._held():
            fn()
        if e.moves == moves:
            return False
        self.asked = rows_.questions(self)
        # (Undo looks it up by the state it leaves: an undone state's number is met again, and the change made from it
        # next may be another one, made in another place)
        self._trail[(e.uid, e.edits, "undo")], self._answered[(e.uid, was)] = stood, said
        there = again(self, about if stood.kind not in ("look", "parts") else stood)
        if there is not None:
            self._trail[(e.uid, e.edits, "redo")] = there.copy()
        return True

    def _select(self, s: Section) -> bool:
        i = index_of(self.e.plan, s)
        if i >= 0 and self.b._sel != i:
            self.b.selectSection(i)
        return i >= 0

    def _row_of(self, at: At) -> dict[str, Any] | None:
        k = k_of(at.sec, at.obj)
        return next((r for r in rows_.part_rows(self, at.sec) if r["k"] == k), None)

    def _pick_part(self, at: At) -> bool:
        """The part's own panel (partView) has it in front: its actions are used here. This ticks it as looked at."""
        r = self._row_of(at)
        if r is None:
            return False
        with self._quiet():
            self.b.partRowsVm.select(index_of(self.e.plan, at.sec), r["k"])
        return self.b.partRowsVm._row is not None

    def _waits(self) -> bool:
        """The book is being exported: the app says so, and nothing is changed."""
        return self.b._answers_wait()

    def _start_ok(self, s: Section, page: int, y: float = 0.0) -> bool:
        """May this chapter begin on `page`, at its top or part-way down? Said at once, in the words the move itself uses."""
        plan, name = self.e.plan, self.b._name_of(s)
        i = index_of(plan, s)
        before = plan.sections[i - 1] if i > 0 else None
        if not 1 <= page <= plan.page_count:
            self.say(f"The book has pages 1 to {plan.page_count}.")
        elif page > s.end_page:
            self.say(f"“{name}” ends on page {s.end_page}, so it cannot start on page {page}. "
                     "To join it to the one before, use Join with the one before.")
        elif before is not None and page <= before.start_page:
            self.say(f"Page {page} is where “{self.b._name_of(before)}” starts (page {before.start_page}) or before. "
                     "To make the two one file, use Join with the one before.")
        elif (page > s.start_page or y > 0.0) and not (before is not None and _touch(before, s)):
            self.say(PAGES_WOULD_BE_LOST)                # as the move itself says; so Enter is never offered for it
        elif before is not None and page <= before.end_page and not _touch(before, s):
            self.say(f"“{self.b._name_of(before)}” has page {page}. The first page in no file is {before.end_page + 1}.")
        elif (page, y) >= (s.end_page, s.end_y):
            self.say(startplace.NOTHING_BELOW)
        else:
            return True
        return False

    def _move_start(self, at: At, page: int, y: float = 0.0) -> bool:
        """The chapter begins at this place: the move, "yes, it starts here" and the tick, all in one Undo step."""
        b, e, s = self.b, self.e, at.sec

        def do() -> None:
            self._select(s)
            b.placeStart(page, y)
            if (s.start_page, s.start_y) == (page, y):
                learned.answer(s)
                s.why = ""
                chapterticks.tick(e, s)
                b._refresh_plan()
                b.selectedSectionChanged.emit()
        return self._change(do, at)

    # ---- going places --------------------------------------------------------------------------
    @Slot(str)
    def open(self, key: str) -> None:
        if not self._ready():
            return
        at = self._refs.get(key) or self._part_by_key(key)
        if at is None or key == self._front["key"] and self.at.kind != "end":
            return
        self._drop()
        self._show(at.copy())

    def _part_by_key(self, key: str) -> At | None:
        if not key.startswith("p:"):
            return next((of_section(s) for s in self.e.plan.sections if rows_.key_of(self.e, of_section(s)) == key), None)
        for s in self.e.plan.sections:
            for r in rows_.part_rows(self, s) if s.kind == SectionKind.CHAPTER else ():
                at = of_part(s, r["k"])
                if rows_.key_of(self.e, at) == key:
                    return at
        return None

    @Slot(str, int, float)
    def openPlace(self, kind: str, page: int, y: float) -> None:
        """A row of the table, a page of All parts: "chapter" | "part" | "parts" | "page" | "missing" at this place comes in
        front; when it is gone, the chapter that holds the page."""
        if not self._ready():
            return
        plan, s = self.e.plan, holder(self.e.plan, page, y)
        if kind in ("page", "missing"):
            at = next((q.copy() for q in self.asked if q.kind == kind and q.page == page), None)
        elif kind == "part" and s is not None:
            at = again(self, At("part", None, s, page, y))
        elif kind == "parts" and s is not None and workparts.has_check(s) and workparts.in_use(self):
            at = workparts.of_parts(self, s)             # (its parts side by side, from the parts table)
        else:
            s = next((x for x in plan.sections if x.start_page == page and abs(x.start_y - y) < partnames.TOP_SAME), s)
            at = None
        at = at or (of_section(s) if s is not None else None)
        self._drop()
        if at is not None:
            at.asked = self.question(at) is not None
        self._show(at)

    @Slot(int)
    def openPage(self, page: int) -> None:
        """From All pages and Bad pages: the chapter that holds this page comes in front."""
        if self._ready():
            s = holder(self.e.plan, page)
            self._drop()
            self._show(of_section(s) if s is not None else None)
            if s is not None and s.kind == SectionKind.FRONT_MATTER and page != s.start_page:
                self.showPage(page)                      # (nothing starts there: the page itself, the contents list say)

    @Slot(int)
    def showPage(self, page: int) -> None:
        """This page large, only to be read. Enter or Esc goes back to where he was."""
        if not self._ready() or not 1 <= page <= self.e.plan.page_count:
            return
        if self.at.kind == "new":
            return self.say("Place the new one first, or press Esc.")
        self._drop()
        was = self.at.before if self._shows() and self.at.before is not None else self.at
        self._show(At("page", rows_.Shown(page), holder(self.e.plan, page), page, 0.0, before=was.copy()))

    def _shows(self) -> bool:
        return self.at is not None and isinstance(self.at.obj, rows_.Shown)

    @Slot(str, int, float)
    def placeNew(self, what: str, page: int, y: float) -> None:
        """A new "chapter" or "part" shown at that place, to be kept or let go on this screen."""
        if self._ready():
            self._new_here(what == "part", page, y)

    @Slot(str, result=str)
    def words(self, text: str) -> str:
        """A message made for the old screens, naming the new places."""
        return new_words(text)

    @Slot(str)
    def openPlaceOf(self, place: str) -> None:
        """A place of the bar pressed: he stays where he is in it, else its first question, start or chapter's parts
        left, else simply the chapter in front (the parts: of the first chapter that has any)."""
        if not self._ready() or place not in rows_.PLACES:
            return
        self._drop()
        if self._front.get("place") == place:
            return self._show(None)
        at = self._next_in(place, None)
        if at is not None:
            return self._show(at)
        if place == "parts":
            return self.openParts()
        if place == "pages":
            self.say("No page is asked about.")
        own = [s for s in self.e.plan.sections if s.kind != SectionKind.FRONT_MATTER] or self.e.plan.sections
        self._show(of_section(self._chapter() or own[0]))

    @Slot()
    def openNeed(self) -> None:
        if not self._ready():
            return
        self._drop()
        if not self.asked:
            self.say("No questions are open.")
        self._show(self.asked[0].copy() if self.asked else None if rows_.to_look(self.e) else self._next(None))

    @Slot()
    def openLook(self) -> None:
        if not self._ready():
            return
        self._drop()
        left = rows_.to_look(self.e)
        if not left:
            self.say("You have seen every start.")
        self._show(At("look", batch=[of_section(s) for s in left[:3]]) if left else None if self.asked else self._next(None))

    @Slot()
    def nextQuestion(self) -> None:
        if not self._ready() or self.at.kind == "new":
            return
        self._drop()
        here = self.question()
        rest = [q for q in self.asked if here is None or q is not here]
        if not rest:
            self.say("No questions are open." if here is None else "This is the only question left.")
            return self._show(None)
        p = order(here or self.at) if self.at.kind != "look" else order(self.at.batch[self.at.focus])
        self._show(next((q for q in rest if order(q) > p), rest[0]).copy())

    def _chapter(self) -> Section | None:
        """The chapter in front (of a page question: the one that holds the page)."""
        at = self.at
        if at.kind == "look":
            return at.batch[at.focus].obj
        if at.kind == "parts":
            return at.sec
        return at.sec or holder(self.e.plan, self.place()[0])

    @Slot(int)
    def walk(self, by: int) -> None:
        if not self._ready() or self.at.kind == "new" or not by:
            return
        self._drop()
        secs = self.e.plan.sections
        i = index_of(self.e.plan, self._chapter()) + (1 if by > 0 else -1)
        if not 0 <= i < len(secs):
            self.say("That was the last one." if by > 0 else "That was the first one.")
            return self._show(None)
        self._show(of_section(secs[i], asked=self.question(of_section(secs[i])) is not None))

    @Slot(int)
    def walkPart(self, by: int) -> None:
        if not self._ready() or self.at.kind in ("new", "look", "parts") or not by:
            return
        self._drop()
        s = self._chapter()
        rows = rows_.part_rows(self, s) if s is not None and s.kind == SectionKind.CHAPTER else []
        i = next((i for i, r in enumerate(rows) if self.at.kind == "part" and r["k"] == k_of(s, self.at.obj)), -1) + (1 if by > 0 else -1)
        if i >= len(rows):
            self.say("That was the last part." if rows else "This one has no parts.")
        elif i >= 0:
            at = of_part(s, rows[i]["k"], back=self.at.back, before=self.at.before)
            at.asked = self.question(at) is not None
            return self._show(at)
        elif self.at.kind == "part":
            return self._show(of_section(s))
        self._show(None)

    @Slot()
    def toChapter(self) -> None:
        """From a part to its chapter (Shift+F2 names it)."""
        if self._ready() and self.at.kind == "part":
            self._drop()
            s = self._chapter()
            self._show(of_section(s) if s is not None else None)

    @Slot()
    def lookBack(self) -> None:
        """PgUp at the three, or at the parts: the ones before, their ticks as they are."""
        if not self._ready():
            return
        while self._passed.get(self.e.uid):
            at = again(self, self._passed[self.e.uid].pop())
            if at is not None:
                self._drop()
                at.focus = 0
                return self._show(at)
        self.say("These are the first ones.")
        self._show(None)

    @Slot()
    def escape(self) -> None:
        """Drops the move being tried, or the new one being placed; else back to the three it was opened from."""
        if not self._ready():
            return
        if self.draft is not None or self.at.kind == "new":
            self._drop(say=False)
        elif self.at.back:
            self.at = again(self, self.at.before) or self.at
        elif isinstance(self.at.obj, rows_.Turned):      # from a page he turned: back to its chapter
            self.at = self._chapter_of_turned()
        self._show(None)

    # ---- trying a place out ------------------------------------------------------------------------
    @Slot(int)
    def goPage(self, page: int) -> None:
        """A small page, a typed page: the start goes there, to be kept with Enter."""
        if not self._ready():
            return
        at = self.at
        if self._shows() or at.kind == "sec" and at.sec.kind == SectionKind.FRONT_MATTER:
            return self.showPage(page)                   # (the front pages have no start to move)
        if at.kind == "page":
            s = holder(self.e.plan, page)
            return self._show(of_section(s) if s is not None else None)
        if at.kind in ("look", "parts"):
            return
        if self.one_chapter():
            return self._new_here(True, page, 0.0)
        self._try(page, 0.0)

    @Slot(int, float)
    def goPlace(self, page: int, y: float) -> None:
        """A press, or the line let go, on the large page: the white gap there (startplace.py, for a chapter)."""
        if not self._ready() or self.at.kind in ("page", "look", "parts"):
            return
        if self.one_chapter():
            return self._new_here(True, page, y)
        self._try(page, y, exact=True)

    @Slot(int)
    def step(self, by: int) -> None:
        if self._ready() and self._shows() and by:
            return self.showPage(self.at.page + (1 if by > 0 else -1))
        if not self._ready() or self.at.kind in ("page", "look", "parts") or not by:
            return
        if self.one_chapter():
            return self.say(CHAPTER_FILE_STAYS)
        page, y = self.place()
        part = self.at.kind == "part" or self.at.kind == "new" and self.at.what == "part"     # (a part: this page's top first)
        self._try(page if part and by < 0 and y > 0 else page + (1 if by > 0 else -1), 0.0)

    @Slot(int)
    def lineStep(self, by: int) -> None:
        if not self._ready() or not by or self.at.kind in ("page", "look", "parts"):
            return
        if self.at.kind != "part" and self.at.what != "part":
            return self._start_step(by)
        if self.at.kind == "part" and self._is_top(self.at):
            return self.say(FIRST_HERE)
        to = self.lines.on(self.e, self.at.sec, self.at.obj).next_gap(*self.place(), by)
        if to is None:
            return self.say(FIRST_HERE)
        self._try(*to)

    def _start_step(self, by: int) -> None:
        """Shift+Up / Shift+Down on a chapter: its line goes to the next white gap."""
        page, y = self.place()
        if not page or not self._front["lineMoves"]:
            return
        try:
            to = startplace.next_gap(self.lines.on(self.e, self.at.sec), page, y, by, self.e.plan.page_count)
        except Exception as ex:  # noqa: BLE001
            return self.say(f"Page {page} could not be read to find the white space between lines ({ex}).")
        if to is not None:
            self._try(*to, exact=True)

    @Slot(str, result=bool)
    def typePage(self, text: str) -> bool:
        """False = that page cannot be, and he was told why."""
        if not self._ready():
            return False
        text = str(text or "").strip()
        if not text.isdigit() or not 1 <= int(text) <= self.e.plan.page_count:
            self.say(f"Type a page number from 1 to {self.e.plan.page_count}.")
            self.told.emit()
            return False
        said, was = self._said, self.place()
        self.goPage(int(text))
        return self._said == said or self.place() != was

    def _is_top(self, at: At) -> bool:
        return at.obj is None or partnames.at_top(at.sec, at.obj)

    def _try(self, page: int, y: float, exact: bool = False) -> None:
        """Show the start, the part or the new one at this place. Nothing is changed in the book. `exact`: a place on
        the page he pointed at (else the page only: a chapter's own page is then where it stands on it)."""
        at, plan = self.at, self.e.plan
        if at.kind == "end":
            at = of_section(at.sec)
        to = self._part_place(at, page, y) if at.kind == "part" or at.kind == "new" and at.what == "part" \
            else self._start_place(at, page, y, exact)
        if to is None:
            return self.told.emit()                      # refused, and said why: the line and the box go back
        if at.kind == "new":
            at = at.copy()
            at.page, at.y, self.draft = *to, None
        else:
            self.draft = to if at.kind == "missing" and not at.page or to != (at.page, at.y) else None
        assert 1 <= to[0] <= plan.page_count
        self._show(at)

    def _start_place(self, at: At, page: int, y: float = 0.0, exact: bool = False) -> tuple[int, float] | None:
        own = None if at.kind in ("missing", "new") else at.sec
        if own is not None and exact and not startplace.part_way(self.e, own) and page == at.page:
            return at.page, at.y                         # (a paper begins with its page)
        if 1 <= page <= self.e.plan.page_count and exact and (page, y) != (at.page, at.y):
            to, why = startplace.spot(self.lines.on(self.e, at.sec), self.e, own, page, y)
            if to is None:
                self.say(why)
                return None
            page, y = to
        if at.kind in ("missing", "new"):
            if 1 <= page <= self.e.plan.page_count:
                return page, y
            self.say(f"The book has pages 1 to {self.e.plan.page_count}.")
        elif at.sec is not None and at.sec.kind == SectionKind.FRONT_MATTER:
            self.say("The front pages end where the first one after them starts. Move that one.")
        elif at.sec is not None and page == at.page and not exact:     # back to where it is, part-way down or not
            return at.page, at.y
        elif at.sec is not None and self._start_ok(at.sec, page, y):
            return page, y
        return None

    def _part_place(self, at: At, page: int, y: float) -> tuple[int, float] | None:
        s, own = at.sec, at.obj if at.kind == "part" else None
        if at.kind == "part" and self._is_top(at):
            self.say(FIRST_HERE)
            return None
        if not s.start_page <= page <= s.end_page:
            self.say(f"“{self.b._name_of(s)}” has {rows_.pages_text(s.start_page, s.end_page)}: its parts begin on those.")
            return None
        if own is not None and (page, y) == (own.start_page, own.start_y):
            return page, y                               # (a guess may stand on print: back to it is no move)
        ed = self.lines.on(self.e, s, own)
        to, why = ed._where(page, y)
        if to is None:
            why = why or FIRST_HERE
        elif partnames.at_top(s, SubSection(*to)):
            why = FIRST_HERE
        elif ed._existing(to, but=own) is not None:
            why = PART_TAKEN
        if why:
            self.say(why)
            return None
        return to

    # ---- back ----------------------------------------------------------------------------------------------------------------
    @Slot()
    def undo(self) -> None:
        self._back("undo")

    @Slot()
    def redo(self) -> None:
        self._back("redo")

    def _back(self, way: str) -> None:
        """Ctrl+Z / Ctrl+Y: the window's one Undo, and he stands where that change was made. A move being
        tried is dropped first, and nothing else with it."""
        if not self._ready():
            return
        b, e = self.b, self.e
        if self.draft is not None or self.at.kind == "new":
            self._drop(say=False)
            return self._show(None)
        steps = (b._undo if way == "undo" else b._redo).get(e.uid)
        if not steps:
            return self.say(f"Nothing to {way}")
        moves, left = e.moves, e.edits
        with self._held():
            b.undoEdit() if way == "undo" else b.redoEdit()
        if e.moves == moves:
            return
        self.asked = rows_.questions(self)
        if way == "undo" and (e.uid, e.edits) in self._answered:     # (Backend's Undo works it out from the pages asked about)
            e.suggestions_taken, e.suggestions_dismissed = map(list, self._answered[(e.uid, e.edits)])
        at = self._trail.get((e.uid, left if way == "undo" else e.edits, way))
        at = again(self, at.before if at is not None and at.kind == "new" else at)    # (Undo never starts placing something)
        if at is None and 0 <= b._sel < len(e.plan.sections):
            at = of_section(e.plan.sections[b._sel])
        if at is not None:
            at.asked = self.question(at) is not None
        self._show(at)

    @Slot()
    def throwAway(self) -> None:
        """The book as it was when it was opened today, as ONE Undo step (he was asked first)."""
        if not self._ready():
            return
        self._drop(say=False)
        kept = self._was.get(self.e.uid)
        if kept is None or not kept.differs(self.e) or self.b._exporting_now(self.e):
            return self._show(None)
        if self._change(lambda: kept.put_back(self.b, self.e)):
            self._passed.pop(self.e.uid, None)
            self.at = self._next(None)
            self.say("Your changes in this book were thrown away. Ctrl+Z brings them back.")
        self._show(None)

    def shutdown(self) -> None:
        self.lines.shutdown()
