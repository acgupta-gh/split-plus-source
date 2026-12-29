"""View-model for Review (2.9): the one screen that goes through EVERY chapter of a book.

It is the parts editor (partsvm.PartsEditor: the chapter's pages large, a click starts a
part, keys 1-9 name it) with the whole book around it: the chapters in a list, the open
questions about the chapter in front (the same rows and the same answers as Needs you),
its name, number and first page, and Next / Previous. F9, Ctrl+P, "Split into parts..."
and a click on a question's picture all open this screen, at the right chapter.

Every change is one step of the book's own Undo stack. Cancel puts the whole book back as
it was when the screen opened, as ONE such step (asked first); Done keeps everything.
"""
from __future__ import annotations

import copy
from collections import Counter
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.log import get_logger
from splitplus.models import FixKind, PageFix, Section, SectionKind, SubSection
from splitplus.ui import bookstate, chapterticks, needs as needwords
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.partsvm import TOP, PartsEditor

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry
    from splitplus.ui.models import Backend

log = get_logger(__name__)

PAGE_KINDS = (FixKind.ROTATE, FixKind.DROP_BLANK)


def _sub_sig(x: SubSection) -> tuple:
    return x.start_page, round(x.start_y, 4), x.title, x.short, bool(x.by_hand), x.certainty.value, bool(x.cut), \
        bool(x.left_out)


def _section_sig(s: Section) -> tuple:
    return (s.start_page, round(s.start_y, 4), s.title, s.number or "", s.kind.value, s.included, s.certainty.value, s.keep_whole,
            bool(s.hand_only), bool(s.first_left_out))


def _in_force(kind: FixKind, state: tuple | None) -> int:
    """What a page's fix does to it: degrees turned, or 1 = left out (0 = nothing)."""
    if state is None or not state[1]:
        return 0
    return state[0] % 360 if kind == FixKind.ROTATE else 1


def _differ(a: Counter, b: Counter) -> int:
    return max(sum((a - b).values()), sum((b - a).values()))


class Review(PartsEditor):
    # its own signal, sent with `changed`: a Property here that names a signal of the parent
    # class (notify=PartsEditor.changed) makes PySide 6 crash when the class is read
    told = Signal()
    chapterShown = Signal()        # another chapter is in front: its pages from the top
    showPage = Signal(int)         # bring this page of the chapter into view

    def __init__(self, backend: "Backend"):
        self._snap: dict[str, Any] = {}        # the book when the screen opened (Cancel)
        self._qi = 0                           # which of the chapter's questions is asked
        self._from_need = False                # opened from a question: an answer leads on to the next one
        self._asked: tuple | None = None       # (its kind, page, title): has another one come up?
        self._on_his = False                   # he is at work on a line of his own: it stays the picked one
        super().__init__(backend)
        # one row per chapter, paper or other piece; mark: "ask" (open questions), "seen", "out", ""
        self._chapters = DictListModel(["si", "label", "rangeText", "mark", "current"], self)
        self.changed.connect(self.told)
        backend.wholeFileReady.connect(self._open_whole)

    # ---- what the screen reads ---------------------------------------------------
    chapters = Property(QObject, lambda s: s._chapters, constant=True)
    chapterIndex = Property(int, lambda s: s._index(), notify=told)
    chapterCount = Property(int, lambda s: len(s._sections()), notify=told)
    positionText = Property(str, lambda s: s._position(), notify=told)
    sectionTitle = Property(str, lambda s: s._section.title if s._section else "", notify=told)
    sectionNumber = Property(str, lambda s: (s._section.number or "") if s._section else "", notify=told)
    included = Property(bool, lambda s: bool(s._section and s._section.included), notify=told)
    canPart = Property(bool, lambda s: s._can_part(), notify=told)
    questionCount = Property(int, lambda s: len(s._questions()), notify=told)
    questionPos = Property(str, lambda s: s._question_pos(), notify=told)
    questionText = Property(str, lambda s: s._b._review_question() if s._question() else "", notify=told)
    questionWhy = Property(str, lambda s: needwords.short_why(s._question()["why"]) if s._question() else "",
                           notify=told)
    questionKind = Property(str, lambda s: (s._question() or {}).get("kind", ""), notify=told)
    questionPage = Property(int, lambda s: (s._question() or {}).get("page", 0), notify=told)
    # the turn a page question suggests: the page is shown turned that way while it is asked
    questionTurn = Property(int, lambda s: (s._question() or {}).get("turn", 0), notify=told)
    yesText = Property(str, lambda s: s._b._review_accept_text() if s._question() else "", notify=told)
    noText = Property(str, lambda s: s._b._review_reject_text() if s._question() else "", notify=told)
    elsewhere = Property(int, lambda s: s._count_elsewhere(), notify=told)
    isLast = Property(bool, lambda s: s._index() == len(s._sections()) - 1, notify=told)

    def _sections(self) -> list[Section]:
        e = self._b.entry_by_uid(self._uid) if self._open else None
        return e.plan.sections if e and e.has_plan else []

    def _index(self) -> int:
        return next((i for i, s in enumerate(self._sections()) if s is self._section), -1)

    def _position(self) -> str:
        n = len(self._sections())
        return f"{self._index() + 1} of {n}" if n > 1 and self._section else ""

    def _can_part(self) -> bool:
        return bool(self._section and self._section.kind == SectionKind.CHAPTER)

    def _as_files(self) -> bool:
        return self._can_part() and super()._as_files()

    # ---- the questions of the chapter in front -----------------------------------
    def _rows_of(self, si: int) -> list[dict[str, Any]]:
        rows = [r for r in self._b._needs.rows if r["sectionIndex"] == si] if si >= 0 else []
        return sorted(rows, key=lambda r: (r["kind"] != "section", r["page"]))

    def _questions(self) -> list[dict[str, Any]]:
        return self._rows_of(self._index()) if self._open else []

    def _question(self) -> dict[str, Any] | None:
        rows = self._questions()
        return rows[min(self._qi, len(rows) - 1)] if rows else None

    def _question_pos(self) -> str:
        n = len(self._questions())
        return f"{min(self._qi, n - 1) + 1} of {n}" if n > 1 else ""

    def _count_elsewhere(self) -> int:
        """Questions about other chapters (those about no chapter stay in Needs you)."""
        si = self._index()
        return sum(1 for r in self._b._needs.rows if r["sectionIndex"] not in (-1, si)) if self._open else 0

    def _sync_question(self) -> dict[str, Any] | None:
        """Needs you's current row is the question asked here, so both give the same answers."""
        q, b = self._question(), self._b
        if q is not None:
            b._need = q["needIndex"]
            if q["kind"] != "section":
                b._page = q["page"]
        return q

    # ---- opening, going through the book, closing --------------------------------
    @Slot(int)
    def openFor(self, si: int) -> None:
        b = self._b
        e = b._entry()
        if not e or not e.has_plan or not 0 <= si < len(e.plan.sections):
            return
        if e.uid == b._export_uid:
            b.message.emit("This book is being exported; its chapters can be changed when that ends.")
            return
        if not self._open or e.uid != self._uid:
            self._uid, self._from_need = e.uid, False
            self._take_snapshot(e)
        self._open = True
        self._show(si)

    def _open_whole(self, uid: int) -> None:
        """A chapter file has just been opened: straight here, on its one chapter."""
        e = self._b._entry()
        if self._b.workVm.shown:                       # the new working screen draws its parts itself
            return
        if e is not None and e.uid == uid and e.whole_file and not self._open:
            self.openFor(0)

    @Slot()
    def openSelected(self) -> None:
        """F9 / Ctrl+P: at the chapter picked in the list, else the first one after the front pages."""
        b = self._b
        e = b._entry()
        if not e or not e.has_plan:
            b.message.emit("There is nothing to review yet: pick a book whose chapters have been found.")
            return
        secs = e.plan.sections
        si = b._sel if 0 <= b._sel < len(secs) else next(
            (i for i, s in enumerate(secs) if s.kind != SectionKind.FRONT_MATTER), 0)
        if b.partRowsVm.selected:
            b.partRowsVm.openInReview()     # at the part picked in the list
            return
        self.openFor(si)

    @Slot(int, int)
    def openPart(self, si: int, k: int) -> None:
        """At one part of a chapter (its row in the chapter list), its page large."""
        self.openFor(si)
        if not self._open or self._section is None:
            return
        subs = self._section.subsections
        top = k == TOP or 0 <= k < len(subs) and subs[k] is self._sub_at_top()
        self.select(TOP if top else k)
        page = self._sel_page()
        if page:
            self.showPage.emit(page)

    @Slot(int)
    def openNeed(self, i: int) -> None:
        """A question of Needs you, its page large. One about no chapter (a page left out with
        the front pages) is shown in All pages instead."""
        rows = self._b._needs.rows
        if not 0 <= i < len(rows):
            return
        r = rows[i]
        if r["sectionIndex"] < 0:
            if r["page"]:
                self._b.showInAllPages(r["page"])
            return
        self.openFor(r["sectionIndex"])
        if self._open:
            self._qi = next((k for k, q in enumerate(self._questions()) if q["needIndex"] == r["needIndex"]), 0)
            self._from_need = True
            self._rebuild()

    def _show(self, si: int) -> None:
        """Chapter `si` comes to the front, its pages from the top, its first question asked."""
        self._section = self._b._entry().plan.sections[si]
        self._sel, self._sel_top = None, False
        self._qi, self._asked = 0, None
        self._b.selectSection(si)
        self._mark_gen += 1               # pages of the chapter he left are no longer measured ahead
        self.chapterShown.emit()
        self._rebuild()
        s = self._section
        if self._can_part():
            self._measure(list(range(s.start_page, s.end_page + 1)))

    @Slot(int)
    def goTo(self, si: int) -> None:
        self._from_need = False            # from here on, chapter by chapter
        if self._open and 0 <= si < len(self._sections()) and si != self._index():
            self._tick_front()             # he moves on himself; an answer that leads on does not tick
        self._go(si)

    def _go(self, si: int) -> None:
        if self._open and 0 <= si < len(self._sections()) and si != self._index():
            self._show(si)

    def _tick_front(self) -> None:
        """Going past a chapter: looked at (kept with the book; never one still in doubt)."""
        e = self._b.entry_by_uid(self._uid)
        if e is not None and self._section is not None and chapterticks.tick(e, self._section):
            self._b.show_ticks()

    @Slot(int)
    def stepChapter(self, by: int) -> None:
        self.goTo(self._index() + by)

    @Slot()
    def next(self) -> None:
        """The big button: the next chapter; after the last one, done."""
        if not self._open:
            return
        if self._index() >= len(self._sections()) - 1:
            whole, left = self._whole(), len(self._b._needs.rows)
            self._tick_front()
            self.close()
            if not whole:
                self._b.message.emit("That was the last chapter. " + (
                    f"{left} question{'s' if left != 1 else ''} still open in Questions." if left
                    else "No questions are left: you can export."))
            return
        self.stepChapter(1)

    @Slot()
    def nextQuestion(self) -> None:
        """F8: the next open question, in this chapter or a later one (then from the start)."""
        if not self._open:
            return
        if self._qi + 1 < len(self._questions()):
            self._qi, self._asked = self._qi + 1, None
            self._rebuild()
            return
        si, n = self._index(), len(self._sections())
        for k in range(1, n + 1):
            j = (si + k) % n
            if self._rows_of(j):
                if j == si:
                    self._qi, self._asked = 0, None      # brought to the front also when he had picked another line
                    self._rebuild()
                else:
                    self._go(j)
                return
        self._b.message.emit("No question is open about a chapter of this book.")

    @Slot()
    def close(self) -> None:
        if self._open:
            super().close()
            self._chapters.set_rows([])
            self._snap = {}
            self._mark_gen += 1

    def _follow(self) -> None:
        """The plan changed (an edit, an answer, Undo, a new analysis): find the chapter again."""
        if not self._open:
            return
        b, s = self._b, self._section
        e = b._entry()
        if not e or e.uid != self._uid or not e.has_plan or not e.plan.sections:
            self.close()
            return
        secs = e.plan.sections
        if not any(x is s for x in secs):
            # Undo puts back copies and picks the chapter the undone edit was about (it may be
            # another one than is in front); a join takes the chapter into the one before
            again = secs[b._sel] if 0 <= b._sel < len(secs) else next(
                (x for x in secs if x.start_page <= s.start_page <= x.end_page), secs[0])
            if again.start_page != s.start_page:
                self._qi, self._asked = 0, None
                self.chapterShown.emit()
            at = (self._sel.start_page, self._sel.start_y) if self._sel is not None else None
            self._section = again
            self._sel = next((x for x in again.subsections if (x.start_page, x.start_y) == at), None)
        elif self._sel is not None and not any(x is self._sel for x in s.subsections):
            self._sel = None
        self._rebuild()

    def _rebuild(self) -> None:
        s = self._section
        if s is None:
            return
        cur, rows = self._index(), []
        e = self._b.entry_by_uid(self._uid)
        for i, x in enumerate(self._sections()):
            name = x.title or ("Front pages" if x.kind == SectionKind.FRONT_MATTER else "No name")
            rows.append({"si": i, "label": f"{x.number}  {name}" if x.number else name,
                         "rangeText": f"p. {x.start_page}", "current": i == cur,
                         "mark": "ask" if self._rows_of(i) else "out" if not x.included
                         else "seen" if chapterticks.looked(e, x) else ""})
        self._chapters.set_rows(rows)
        self._qi = max(0, min(self._qi, len(self._questions()) - 1))
        q = self._sync_question()
        asked = (q["kind"], q["page"], q["title"]) if q else None
        new, self._asked = asked is not None and asked != self._asked, asked
        # (his first line in a book makes its doubtful parts questions, 24 Dec 2026: the name he typed
        # next went to the part asked about, not to the line he had just drawn)
        new = new and not self._on_his
        if new and q["kind"] == "part":        # its dashed line is the one asked about
            self._sel, self._sel_top = s.subsections[q["itemIndex"]], False
        super()._rebuild()
        self._b.pageSelectionChanged.emit()
        if new and s.start_page <= q["page"] <= s.end_page:
            self.showPage.emit(q["page"])

    # ---- the answers: Enter, Delete, and the buttons -----------------------------
    def _guess_picked(self) -> bool:
        """He picked a dashed guess himself (not the one the question is about)."""
        if self._sel is None or self._sel.by_hand or self._sel_top:
            return False
        q = self._question()
        return not (q and q["kind"] == "part" and self._section.subsections[q["itemIndex"]] is self._sel)

    enterText = Property(str, lambda s: s._enter_text(), notify=told)

    def _enter_text(self) -> str:
        """What Enter does now, for the hint on the button that does it: guess | yes | no | next."""
        if not self._open:
            return ""
        if self._guess_picked():
            return "guess"
        if self._question() is not None:
            return "yes" if self._b._review_accept_text() else "no" if self._b._review_reject_text() else "next"
        return "next"

    @Slot()
    def enter(self) -> None:
        what = self._enter_text()
        if what == "guess":
            self.keep()
        elif what in ("yes", "no"):
            self.answer(what == "yes")
        elif what:
            self.next()

    @Slot()
    def drop(self) -> None:
        """Delete: the picked line goes; with none picked, "No" to the question."""
        q = self._question()
        about = bool(q and q["kind"] == "part" and self._sel is not None and not self._guess_picked()
                     and not self._sel.by_hand)
        if (self._sel is not None or self._sel_top) and not about:
            self.remove()
        elif q is not None and self._b._review_reject_text():
            self.answer(False)

    @Slot(bool)
    def answer(self, yes: bool) -> None:
        """Yes / No to the question in front: the same one Undo step as on its card."""
        q = self._question()
        if q is not None:
            self._b.answerNeed(q["needIndex"], yes)
            self._answered()

    def _answered(self) -> None:
        """Opened from a question ("One at a time", a card's picture): with none left in this
        chapter the next one comes up by itself, and after the last one the screen closes.
        Opened on a chapter: it stays, Enter goes on to the next chapter."""
        if not self._from_need or not self._open or self._questions():
            return
        if self._count_elsewhere():
            self.nextQuestion()
            return
        self.close()
        left = len(self._b._needs.rows)
        self._b.message.emit(self._b._after_join(
            f"{left} question{'s' if left != 1 else ''} left, about no chapter: see Questions." if left
            else "No questions are left in this book."))

    # ---- the chapter itself: first page, name, join, leave out ---------------------
    def _here(self) -> bool:
        """The chapter in front is the one the Backend's chapter edits act on."""
        i = self._index()
        if i < 0:
            return False
        self._b._sel = i
        return True

    @Slot(int)
    def moveStart(self, by: int) -> None:
        """Left / Right: the chapter (or the possible chapter asked about) starts a page away."""
        q = self._question()
        if q and q["kind"] == "suggestion":
            page = q["page"] + by
            self._b.reviewMove(by)
            self.showPage.emit(page)
        elif self._here():
            s, was = self._section, self._section.start_page
            self._b.nudgeStart(by)
            if s.start_page != was:
                self.chapterShown.emit()

    @Slot(int)
    def startAt(self, page: int) -> None:
        """The page's menu: this chapter starts here."""
        if self._here():
            self._b.moveStartTo(page)
            self.chapterShown.emit()

    @Slot(int)
    def splitAt(self, page: int) -> None:
        """The page's menu: a new chapter starts here (it follows this one in the list)."""
        if self._here():
            self._b.splitSectionAt(page)

    @Slot(str, str)
    def renameChapter(self, title: str, number: str) -> None:
        if self._here():
            self._b.renameSection(title, number)
            self.changed.emit()            # a refused name: the boxes show the old one again

    @Slot()
    def joinWithPrevious(self) -> None:
        if self._here():
            self._b.mergeWithPrevious()

    @Slot()
    def toggleIncluded(self) -> None:
        if self._here():
            self._b.toggleIncluded()

    @Slot(int, bool)
    def leavePageOut(self, page: int, out: bool) -> None:
        self._b._page = page
        self._b._leave_pages([page], out)

    def _previewed(self, page: int) -> bool:
        """The page is shown turned as a question suggests, not as it is now."""
        q = self._question()
        return bool(q and q["kind"] == "page" and q["turn"] and q["page"] == page)

    @Slot(int, int)
    def turnPage(self, page: int, degrees: int) -> None:
        q = self._question()
        if q and q["kind"] == "page" and q["page"] == page:
            self._b.turnNeed(q["needIndex"], degrees)       # from the turn shown; that answers it
            self._answered()
        else:
            super().turnPage(page, degrees)

    @Slot(int)
    def select(self, k: int) -> None:
        if self._can_part():
            super().select(k)

    @Slot(int)
    def step(self, by: int) -> None:
        if self._can_part():
            super().step(by)

    @Slot(int, float)
    def place(self, page: int, y: float) -> None:
        if self._section is None:
            return
        if not self._can_part():
            self._b.message.emit("Parts are for chapters: a paper, a marking scheme or the front pages are one file.")
        elif self._previewed(page):
            self._b.message.emit("Answer the question about this page first: it is shown turned, and is not turned yet.")
        else:
            self._keeps(super().place, page, y)

    @Slot(int, int, float)
    def move(self, k: int, page: int, y: float) -> None:
        self._keeps(super().move, k, page, y)

    @Slot(str)
    def rename(self, name: str) -> None:
        q = self._question()
        if q and q["kind"] == "part" and self._section.subsections[q["itemIndex"]] is self._sel:
            super().rename(name)           # that answers the question: the next one comes to the front
        else:
            self._keeps(super().rename, name)

    def _keeps(self, edit: Callable[..., None], *args: Any) -> None:
        """An edit of a line of his: a question it brings up does not take the picked part away."""
        self._on_his = True
        try:
            edit(*args)
        finally:
            self._on_his = False

    # ---- Cancel: the whole book as it was --------------------------------------
    def _page_states(self, e: "BookEntry") -> dict[tuple[int, FixKind], tuple]:
        return {(f.page, f.kind): (f.rotate_degrees, f.applied, f.reason) for f in e.plan.fixes if f.kind in PAGE_KINDS}

    def _take_snapshot(self, e: "BookEntry") -> None:
        self._snap = {"sections": copy.deepcopy(e.plan.sections), "suggestions": copy.deepcopy(e.plan.suggestions),
                      "taken": list(e.suggestions_taken), "dismissed": list(e.suggestions_dismissed),
                      "pages": self._page_states(e), "doubts": list(e.page_doubts),
                      "seen": list(e.chapters_seen), "state": e.edits, "kept": self._not_put_back(e)}

    @staticmethod
    def _not_put_back(e: "BookEntry") -> tuple:
        """What Cancel leaves as it is: his page order and rescans, and the pages' other fixes."""
        return e.plan.page_edits.copy(), {(f.page, f.kind, f.applied) for f in e.plan.fixes if f.kind not in PAGE_KINDS}

    def kept_sections(self, e: "BookEntry") -> list[Section] | None:
        """The chapters Cancel would put back. What the part search (or a turned page's) finds
        while the screen is open goes into them as well: it is nobody's change, so it is not
        counted as one, and Cancel must not take it away again."""
        return self._snap["sections"] if self._open and e.uid == self._uid and self._snap else None

    def _changed_pages(self, e: "BookEntry") -> list[tuple[int, FixKind]]:
        """Pages he turned, left out or answered about since the screen opened. A fix the page
        checks made meanwhile is not his: it stays."""
        from splitplus.ui.models import LEFT_OUT_BY_YOU, TURNED_BY_YOU
        was, now = self._snap["pages"], self._page_states(e)
        asked = {d.page for d in self._snap["doubts"]}
        out = []
        for key in sorted(was.keys() | now.keys(), key=lambda k: (k[0], k[1].value)):
            a, b = was.get(key), now.get(key)
            if _in_force(key[1], a) == _in_force(key[1], b):
                continue
            if a is None and b[2] not in (TURNED_BY_YOU, LEFT_OUT_BY_YOU) and key[0] not in asked:
                continue
            out.append(key)
        return out

    def _change_count(self) -> int:
        """How much Cancel would undo: chapters, part lines, pages and answers that differ from
        when the screen opened. Undone changes do not count (compared by what is there)."""
        e = self._b.entry_by_uid(self._uid) if self._open else None
        if not e or not e.has_plan or not self._snap:
            return 0
        was, now = self._snap["sections"], e.plan.sections
        n = _differ(Counter(map(_section_sig, was)), Counter(map(_section_sig, now)))
        n += _differ(Counter(_sub_sig(x) for s in was for x in s.subsections),
                     Counter(_sub_sig(x) for s in now for x in s.subsections))
        n += len(set(e.suggestions_dismissed) - set(self._snap["dismissed"]))
        pages = {p for p, _ in self._changed_pages(e)}
        open_now = {id(d) for d in e.page_doubts}
        return n + len(pages | {d.page for d in self._snap["doubts"] if id(d) not in open_now})

    @Slot()
    def cancel(self) -> None:
        """Cancel: nothing changed = closes; else asks first (his work is not thrown away unasked)."""
        n = self._change_count()
        if n == 0:
            e, snap = self._b.entry_by_uid(self._uid), self._snap
            self.close()
            if e is not None and snap and e.chapters_seen != snap["seen"]:
                e.chapters_seen = list(snap["seen"])
                self._b.show_ticks()
            return
        self.askFirst.emit("cancel", f"Leave without your {n} change{'s' if n != 1 else ''} since Review opened? "
                                     "They are thrown away (Ctrl+Z brings them back).")

    @Slot()
    def throwAway(self) -> None:
        """Cancel answered "Throw them away": the book as it was when the screen opened, as ONE
        Undo step, and the screen closes."""
        b = self._b
        e = b._entry()
        if not self._open or not e or e.uid != self._uid or not e.has_plan or b._exporting_now(e):
            return
        snap, now = self._snap, self._page_states(e)
        keys = self._changed_pages(e)
        open_now = {id(d) for d in e.page_doubts}
        back = [d for d in snap["doubts"] if id(d) not in open_now]
        b._remember_all("throwing away your changes in Review", [(p, now.get((p, k)), k) for p, k in keys], back)
        for p, k in keys:
            was = snap["pages"].get((p, k))
            fix = next((f for f in e.plan.fixes if f.page == p and f.kind == k), None)
            if was is None:
                if fix is not None:
                    fix.applied = False
            elif fix is not None:
                fix.rotate_degrees, fix.applied, fix.reason = was
            else:
                e.plan.fixes.append(PageFix(p, k, was[0], was[2], was[1]))
        e.page_doubts = sorted(e.page_doubts + back, key=lambda d: d.page)
        e.plan.sections, e.plan.suggestions = snap["sections"], snap["suggestions"]
        e.suggestions_taken, e.suggestions_dismissed = snap["taken"], snap["dismissed"]
        e.chapters_seen = list(snap["seen"])
        order, fixes = self._not_put_back(e)
        if order == snap["kept"][0] and snap["kept"][1] <= fixes:       # (the page checks may have added some)
            bookstate.go_back(e, snap["state"])
        self.close()
        b._sel = b._sel if b._sel < len(e.plan.sections) else -1
        b._look_if_unanswered(e)
        b.left_out_as_is(e)
        b._refresh_plan()
        b.selectedSectionChanged.emit()
        b.message.emit("Your changes in Review were thrown away. Ctrl+Z brings them back.")

