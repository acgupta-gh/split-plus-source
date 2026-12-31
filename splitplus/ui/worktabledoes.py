"""What he does in the table of the whole book (worktable.py): a move shown and kept, yes and no, what a row's menu
and its letters do, Undo. A part of WorkTable, as workdoes.py is of the working screen: `self` is the whole table.
"""
from __future__ import annotations

from PySide6.QtCore import Slot

from splitplus.models import Certainty, Section, SectionKind
from splitplus.ui import startplace, worktablerows as rows_
from splitplus.ui.backend_common import PAGES_WOULD_BE_LOST, _touch
from splitplus.ui.chapterstart import starts_on
from splitplus.ui.partrows import _place
from splitplus.ui.workrows import (At, _left_out, index_of, k_of, noun, of_part, of_section, by_page, pages_text, questions,
                                   saved)
from splitplus.ui.worktablerows import same


class Actions:
    # ---- a move shown, not kept ---------------------------------------------------------------------------------
    def _movable(self) -> bool:
        """May the start of the marked row be moved here? Else he is told why."""
        if not self._ready():
            return False
        why = rows_.boxes(self, self.now)["start"][1]
        if self.still is not None and not why:            # the page shown is not the start of the row marked
            why = f"This is page {self.still.page}, which you turned. Pick a row to move its start."
        self.say(why if self.now.kind in ("sec", "part") else "")
        return not why

    def _on_page_of(self, page: int) -> tuple[tuple[int, float] | None, str]:
        """The top of that page for the marked part; taken by another line, the first white gap below that is free:
        the lower half of the page is his to choose, as in Review."""
        first = to, why = self.lines.spot(page, 0.0)
        y = 0.0
        while to is None:
            at, _no = self.lines.gap(page, y, 1)
            if at is None or at[0] != page:
                return first
            y = at[1]
            to, why = self.lines.spot(page, y)
        return to, why

    def _try(self, page: int, y: float, exact: bool = False) -> None:
        """`exact`: a place on the page he pointed at (else, for a chapter, the page only)."""
        at = self.now
        if at.kind == "part":
            self.lines.show(index_of(self.e.plan, at.sec), k_of(at.sec, at.obj))
            s = at.sec
            if (page, y) == (at.page, at.y):
                to, why = (page, y), ""                       # (a guess may stand on print: back to it is no move)
            elif not s.start_page <= page <= s.end_page:
                to, why = None, f"“{self.name_of(s)}” has {pages_text(s.start_page, s.end_page)}: its parts begin on those."
            else:
                to, why = self.lines.spot(page, y) if y > 0 else self._on_page_of(page)
        else:
            to, why = (page, 0.0), ""
            if exact and 1 <= page <= self.e.plan.page_count and (page, y) != (at.page, at.y):
                self.lines.show(index_of(self.e.plan, at.sec), -1)
                to, why = startplace.spot(self.lines, self.e, at.sec, page, y)
            elif page == at.page:
                to = at.page, at.y
            why = why or self._start_why(at.sec, *to)
            to = None if why else to
        if to is None:
            self.say(why)
            return self.told.emit()                           # the line dragged goes back where it was
        self.draft, self.look_end, self.look_at = None if to == (at.page, at.y) else to, False, 0
        self._again()

    def _start_why(self, s: Section, page: int, y: float = 0.0) -> str:
        """Why this chapter cannot begin on `page`, at its top or part-way down ("" = it can), in the words the move itself uses."""
        plan, i = self.e.plan, index_of(self.e.plan, s)
        before = plan.sections[i - 1] if i > 0 else None
        if not 1 <= page <= plan.page_count:
            return f"The book has pages 1 to {plan.page_count}."
        if page > s.end_page:
            return (f"“{self.b._name_of(s)}” ends on page {s.end_page}, so it cannot start on page {page}. "
                    "To join it to the one before, use Join with the one before.")
        if before is not None and page <= before.start_page:
            return (f"Page {page} is where “{self.b._name_of(before)}” starts (page {before.start_page}) or before. "
                    "To make the two one file, use Join with the one before.")
        if y > 0.0 and not (before is not None and _touch(before, s)):
            return PAGES_WOULD_BE_LOST
        return startplace.NOTHING_BELOW if (page, y) >= (s.end_page, s.end_y) else ""

    def elsewhere(self) -> bool:
        """He looks at another page of a row that asks or says something about ITS page: no answer is given
        about a page that is not on the screen, so Enter and Delete only go back to it."""
        return self.look_at > 0 and self.now is not None and rows_.kind_of(self.now) != "front"

    def _only_looks(self) -> bool:
        """The front pages and a question about a page have no start to move: the arrows go through the pages."""
        return self._ready() and self.still is None and self.now.page > 0 and rows_.kind_of(self.now) not in ("chapter", "part")

    @Slot(int)
    def showPage(self, page: int) -> None:
        """A small page pressed, only to see it large: nothing is moved. A move being tried goes, and that is said."""
        if not self._ready() or self.still is not None or not 1 <= page <= self.e.plan.page_count:
            return
        words = self._drop_words()
        self.draft, self.look_end = None, False
        self.look_at = 0 if page == self.now.page else page
        self._again()
        self.say(words)

    @Slot(int)
    def draftStep(self, by: int) -> None:
        if by and self._only_looks():
            return self.showPage((self.look_at or self.now.page) + (1 if by > 0 else -1))
        if by and self._movable():
            page, y = self.draft or (self.now.page, self.now.y)
            up_first = by < 0 and y > 0 and self.now.kind == "part"      # part-way down a page: its top comes first
            self._try(page if up_first else page + (1 if by > 0 else -1), 0.0)

    @Slot(int)
    def draftPage(self, page: int) -> None:
        if self._only_looks():
            return self.showPage(page)
        if self._movable():
            self._try(page, 0.0)

    @Slot(float)
    def draftPlace(self, y: float) -> None:
        """A press, or the line let go, on the large page: the white gap there."""
        if self._ready() and self.now.kind in ("sec", "part") and not self.look_end and self._movable():
            if self.now.kind == "sec" and not rows_.line_moves(self, self.now):
                return
            self._try((self.draft or (self.now.page, 0.0))[0], y, exact=True)

    @Slot(int)
    def lineStep(self, by: int) -> None:
        if not by or not self._ready() or self.now.kind not in ("sec", "part") or not self._movable():
            return
        if self.now.kind == "sec":
            return self._start_step(by)
        self.lines.show(index_of(self.e.plan, self.now.sec), k_of(self.now.sec, self.now.obj))
        to, why = self.lines.gap(*(self.draft or (self.now.page, self.now.y)), by)
        if to is None:
            return self.say(why)
        self._try(*to)

    def _start_step(self, by: int) -> None:
        if not rows_.line_moves(self, self.now):
            return
        page, y = self.draft or (self.now.page, self.now.y)
        self.lines.show(index_of(self.e.plan, self.now.sec), -1)
        try:
            to = startplace.next_gap(self.lines, page, y, by, self.e.plan.page_count)
        except Exception as ex:  # noqa: BLE001
            return self.say(f"Page {page} could not be read to find the white space between lines ({ex}).")
        if to is not None:
            self._try(*to, exact=True)

    def _keep_draft(self) -> str:
        at, to = self.now, self.draft
        if at.kind == "sec":
            return self._start(at, *to)
        s, x, e = at.sec, at.obj, self.e

        def do() -> None:
            moves, k = e.moves, k_of(s, x)
            if self.lines.show(index_of(e.plan, s), k):
                self.lines.move(k, *to)
            if e.moves != moves and _place(x.start_page, x.start_y) not in e.parts_seen:
                e.parts_seen.append(_place(x.start_page, x.start_y))
        return self._change(at, do)

    @Slot(result=bool)
    def escape(self) -> bool:
        had = self._ready() and (self.draft is not None or self.bad is not None or self.look_at > 0)
        if had:
            self.draft = self.bad = None
            self.look_at = 0
            self._again()
        return had

    # ---- the answers ------------------------------------------------------------------------------------------------
    def _look_up(self, at: At) -> int:
        """Where the thing asked about stands now in its list; never a number kept from before."""
        them = self.e.plan.suggestions if at.kind == "missing" else self.e.page_doubts
        return next((i for i, x in enumerate(them) if x is at.obj), -1)

    @Slot()
    def yes(self) -> None:
        """Enter: yes, looks right, or keep the move; then on to what is still to do."""
        if not self._ready():
            return
        if self.elsewhere():
            self.escape()
            return
        b, e, at, q, p = self.b, self.e, self.now, self.question(), by_page(self.now)
        if self.draft is not None:
            to = self.draft
            if not self._done(self._keep_draft()):
                return
            self.draft = None
            return self._next((1, *to, p[3]))
        if self._mark["main"]["id"] == "back":
            return
        if at.kind == "sec" and saved(self, at.sec):
            if at.sec.certainty == Certainty.CHECK:
                if b._answers_wait() or not self._done(self._change(at, lambda: self._select(at.sec) and b.markLooksRight())):
                    return
            elif at.sec.kind != SectionKind.FRONT_MATTER:     # a tick only: no Undo step, as on the old screens
                with self._held():
                    self._select(at.sec)
                    b.markLooksRight()
        elif at.kind == "part":
            if q is None:
                self._part_in_front(at)
            elif b._answers_wait() or not self._done(self._change(
                    at, lambda: b.partLooksRight(index_of(e.plan, at.sec), k_of(at.sec, at.obj)))):
                return
        elif at.kind == "missing" and at.page:
            if not self._done(self._change(at, lambda: b.acceptSuggestion(self._look_up(at)))):
                return
        elif at.kind == "page" and q is not None and rows_.page_group(q) != "way":
            if b._answers_wait() or not self._done(self._change(at, lambda: b.acceptPageDoubt(self._look_up(at)))):
                return
        elif q is not None:                                   # a problem, a title with no page: nothing to say yes to
            left = [x for x in self.todo() if not same(x, at)]
            return self._to(self._after(left, p)) if left else self.say("This is the only question left.")
        self._old = True
        self._next(p)

    @Slot()
    def no(self) -> None:
        """Delete: no; with nothing asked, a chapter joins the one before it and a part is no part."""
        if not self._ready():
            return
        if self.draft is not None or self.elsewhere():        # (it would act on what is not kept yet, or not seen)
            self.escape()
            return
        b, e, at, q, p = self.b, self.e, self.now, self.question(), by_page(self.now)
        if at.kind == "problem" or at.kind == "sec" and at.sec.kind == SectionKind.FRONT_MATTER:
            return
        to: At | None = None
        if at.kind == "sec":
            why = self._change(at, lambda: self._select(at.sec) and b.mergeWithPrevious())
        elif at.kind == "part":
            if q is None and rows_.is_top(at):
                return self.say("The chapter's first part begins with the chapter, so there is nothing before it to join.")
            subs = rows_.subs_of(self, at.sec, index_of(e.plan, at.sec))
            i = next((i for i, r in enumerate(subs) if r["k"] == k_of(at.sec, at.obj)), 0)
            to = of_part(at.sec, subs[i - 1]["k"]) if i > 0 else of_section(at.sec)
            why = self._change(at, lambda: self._not_a_part(at))
        elif b._answers_wait():
            return
        elif at.kind == "missing":
            why = self._change(at, lambda: b.dismissSuggestion(self._look_up(at)))
        else:
            why = self._change(at, lambda: b.dismissPageDoubt(self._look_up(at)))
        if not self._done(why):
            return
        if q is not None:
            self._next(p)
        elif to is not None:                                  # no question: he stays where it went
            self._to(self._strict(to))

    def _not_a_part(self, at: At) -> None:
        b, i, k = self.b, index_of(self.e.plan, at.sec), k_of(at.sec, at.obj)
        r = rows_.row_of(self, at)
        if at.obj.by_hand and r is not None and r["cuts"] and not r["top"]:
            if self._part_in_front(at):                       # his own line: as the part's panel does it
                b.partRowsVm.joinBefore()
        else:
            b.dropPart(i, k)

    # ---- the rest of what a row can do --------------------------------------------------------------------------------
    def _on_chapter(self, what: str) -> None:
        at = of_section(self._chapter()) if self._ready() and self._chapter() is not None else None
        if at is not None and self.now.kind in ("sec", "part"):
            self._done(self._change(at, lambda: self._select(at.sec) and getattr(self.b, what)()))

    @Slot()
    def joinNext(self) -> None:
        self._on_chapter("mergeWithNext")

    @Slot()
    def keepWhole(self) -> None:
        self._on_chapter("toggleWhole")

    @Slot()
    def notLooked(self) -> None:
        if self._ready() and self.now.kind == "sec":
            with self._held():
                self._select(self.now.sec)
                self.b.markNotLooked()
            self._again()

    @Slot()
    def leaveOut(self) -> None:
        if not self._ready():
            return
        b, at = self.b, self.now
        if at.kind == "part":
            self._done(self._change(at, lambda: self._part_in_front(at) and b.partRowsVm.toggleLeftOut()))
        elif at.kind == "page":
            page = self._page_shown()
            out = not _left_out(self.e, page)
            self._on_page(lambda: b._leave_pages([page], out),
                          f"Page {page} is left out of its file." if out else f"Page {page} is kept.")
        elif at.kind == "sec" and at.sec.kind == SectionKind.FRONT_MATTER and not saved(self, at.sec) \
                and not b.settings.include_front_matter:
            if not at.sec.included and not self._done(self._change(at, lambda: self._select(at.sec) and b.toggleIncluded())):
                return
            with self._held():
                b.setIncludeFrontMatter(True)
            self.say("Front pages are saved too now, in every book. Output settings can turn that off.")
            self._again()
        elif at.kind == "sec":
            self._done(self._change(at, lambda: self._select(at.sec) and b.toggleIncluded()))

    def _page_shown(self) -> int:
        return self.still.page if self.still is not None else self.draft[0] if self.draft else self.look_at or self.now.page

    @Slot()
    def saveAfter(self) -> None:
        """The switch on "After the chapters": all of it is saved, or none of it."""
        if self._ready():
            self._done(self._change(self.now, self.b.toggleAfter))

    def _end_here(self, s: Section) -> None:
        self._done(self._change(self.now, lambda: self.b.chaptersEndAt(index_of(self.e.plan, s))))

    def _on_page(self, fn, done: str) -> None:
        """An edit of the page of the marked row. When it answered the question there, on to the next one."""
        at, p, asked = self.now, by_page(self.now), self.now.kind == "page"
        said: list[str] = []

        def do() -> None:
            self.b.selectPage(self._page_shown())
            fn()

        def hear(text: str) -> None:
            said.append(text)
        self.b.message.connect(hear)
        try:
            why = self._change(at, do)
        finally:
            self.b.message.disconnect(hear)
        if not self._done(why):
            return
        if not said:
            self.say(done)
        if asked and self._strict(at) is None:
            self._next(p)

    @Slot(int)
    def turn(self, degrees: int) -> None:
        if not self._ready() or not self.now.page or degrees % 360 == 0:
            return
        b, at, q = self.b, self.now, self.question()
        page, turn = self._page_shown(), degrees % 360
        if at.kind == "page" and q is not None and not self.look_at:
            if b._answers_wait():
                return
            if q.row["turn"]:                                 # it is shown turned the suggested way already
                turn = (degrees + q.row["turn"] - b.pageTurns.get(str(page), 0)) % 360
            if not turn:
                return self._on_page(lambda: b.dismissPageDoubt(self._look_up(at)), f"Page {page} stays as it is.")
        self._on_page(lambda: b._turn_pages([page], turn), f"Page {page} is turned. Ctrl+Z puts it back.")

    def _leave(self) -> None:
        at = self.now
        self.say(self._drop_words())
        self.draft = None
        self._again()
        kind = at.kind if at.kind in ("part", "page", "missing") else "chapter"
        self.leaving.emit(kind, at.page, float(at.y))

    @Slot()
    def newChapter(self) -> None:
        s = self._chapter() if self._ready() else None
        if s is None or self.now.kind not in ("sec", "part"):
            return
        if s.paired_with is not None:
            return self.say("Papers and marking schemes stay in pairs; splitting is for chapters.")
        if s.end_page <= s.start_page:
            return self.say(f"“{self.b._name_of(s)}” is one page long: no other {noun(self.e)} can begin inside it.")
        self._leave()
        self.newOne.emit("chapter")

    @Slot()
    def newPart(self) -> None:
        s = self._chapter() if self._ready() else None
        if s is None:
            return
        if s.kind != SectionKind.CHAPTER or noun(self.e) == "paper":
            return self.say("Parts are for chapters.")
        self._leave()
        self.newOne.emit("part")

    def _chapter_here(self) -> None:
        """A chapter begins at the page asked about: made at once, as on the page's own menu in the single view."""
        b, e, page = self.b, self.e, self.now.page
        if starts_on(e.plan, page):
            return self.say(f"A {noun(e)} already starts there.")
        if self._done(self._change(self.now, lambda: b.chapterStartVm._start(e, page))):
            new = next((s for s in e.plan.sections if (s.start_page, s.start_y) == (page, 0.0)), None)
            if new is not None:
                self._trail[(e.uid, e.edits, "redo")] = of_section(new)
                self._to(of_section(new))
                self.editBox.emit("name")

    # ---- back ------------------------------------------------------------------------------------------------------------
    @Slot()
    def undo(self) -> None:
        self._back("undo")

    @Slot()
    def redo(self) -> None:
        self._back("redo")

    def _back(self, way: str) -> None:
        """Ctrl+Z / Ctrl+Y: the window's one Undo, and the row that changed is marked. A move being tried goes first."""
        if not self._ready():
            return
        b, e = self.b, self.e
        if self.draft is not None:
            self.draft = None
            return self._again()
        if not (b._undo if way == "undo" else b._redo).get(e.uid):
            return self.say(f"Nothing to {way}")
        moves, left = e.moves, e.edits
        with self._held():
            b.undoEdit() if way == "undo" else b.redoEdit()
        if e.moves == moves:
            return self._again()
        self.bad = None
        self.asked = questions(self, by_page)
        was = self._trail.get((e.uid, left if way == "undo" else e.edits, way))
        at, still = self._strict(was), None
        if at is None and was is not None:
            at, still = rows_.fallback(self, was.page, was.y), rows_.after_turning(self, was)
        if at is None and 0 <= b._sel < len(e.plan.sections):
            at = of_section(e.plan.sections[b._sel])
        self._to(at, still=still)

    # ---- the menus ----------------------------------------------------------------------------------------------------------
    @Slot(str, result=list)
    def menu(self, key: str) -> list:
        if not self._ready():
            return []
        if key == "book":
            self._menu = None
            return rows_.book_menu(self, self._head)
        if key == rows_.AFTER:
            self._menu = None
            return rows_.after_menu(self)
        if self.elsewhere():                                  # the menu is about the row: its own page is shown again
            self.escape()
        self._menu = self._by_key(key)
        return rows_.menu(self, self._menu) if self._menu is not None else []

    @Slot(str)
    def menuDo(self, what: str) -> None:
        if not self._ready() or not what:
            return
        b, at = self.b, self._strict(self._menu)
        if what in ("undo", "redo", "allopen"):
            return {"undo": self.undo, "redo": self.redo, "allopen": self.toggleAllOpen}[what]()
        if what == "aftersave":
            return self.saveAfter()
        if what == "allchapters":
            return self._end_here(self.e.plan.sections[-1])
        if what == "contents":
            self._pick()
            return b.chapterTableVm.open()
        if at is None:
            return
        if not same(at, self.now):
            self._to(at)
        if what in ("tr", "tl", "tu"):
            return self.turn({"tr": 90, "tl": -90, "tu": 180}[what])
        if what in ("earlier", "later"):                      # chosen by its words: written at once, as on the old screens
            why = self._start_why(at.sec, page := at.page + (1 if what == "later" else -1))
            if why:
                return self.say(why)
            if self._done(self._start(at, page)):
                self.draft = None
                self._again()
            return
        do = {"open": self._leave, "rename": lambda: self.edit("name"), "right": self.yes, "notlooked": self.notLooked,
              "before": self.no, "joinnext": self.joinNext, "inside": self.newChapter, "out": self.leaveOut, "pageout": self.leaveOut,
              "whole": self.keepWhole, "outall": self._out_everywhere, "newhere": self._chapter_here, "parthere": self.newPart,
              "endhere": lambda: self._end_here(at.sec)}
        if what in do:
            return do[what]()
        self._pick()
        if what == "every":
            b.kindWanted.emit(at.page, at.y)
        elif what == "straight":
            b.straightenOpen(at.page)
        elif what == "rescan":
            b.workPagesVm.askRescan(at.page)
        elif what in ("move", "all"):
            b.showInAllPages(self._page_shown() if self.look_at else at.page)

    def _out_everywhere(self) -> None:
        r = rows_.row_of(self, self.now)
        if r is not None:
            self._done(self._change(self.now, lambda: self._part_in_front(self.now)
                                    and self.b.partRowsVm.leaveOutNamed(r["title"], not r["leftOut"])))
