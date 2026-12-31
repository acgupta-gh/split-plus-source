"""His changes to the chapters (start, end, name, number, join, split, ticks) with Undo and Redo, and the check
after every change of what is left out of the export.

A part of the window's Backend (models.py), which is built from these classes: every method here is one of its
methods, `self` is the whole Backend, and its signals and properties are all in models.py.
"""
from __future__ import annotations

import copy
import dataclasses
import re

from PySide6.QtCore import Slot

from splitplus import backmatter
from splitplus.engine.ranges import check_plan
from splitplus.export.exporter import page_edits_refused
from splitplus.export.options import MidPage
from splitplus.library import learned
from splitplus.log import get_logger
from splitplus.models import BookMode, Certainty, FixKind, PageFix, Section, SectionKind
from splitplus.subsections import partnames
from splitplus.ui import bookstate, chapterticks, pagesteps, partsout, turnedparts
from splitplus.ui.backend_common import (_plural, _rehome_parts, _touch, CHAPTER_FILE_STAYS, EditsStep,
                                         PAGES_WOULD_BE_LOST, TABLE_STEP)
from splitplus.ui.books import BookEntry
from splitplus.ui.pagesteps import LEFT_OUT_BY_YOU, TURNED_BY_YOU, UNLEARN_STEP

log = get_logger(__name__)


class PlanEdits:
    # ---- parts left out of the export: one check for every change (24 Dec 2026) --------
    def _left_how(self, e: BookEntry) -> partsout.How:
        return partsout.How(e.plan.page_edits, e.whole_file, self.settings.mid_page == MidPage.CROP.value,
                            bool(self.settings.include_front_matter))

    def _keep_left_out(self, e: BookEntry, moved: object = None) -> None:
        """Called whenever the screen is brought up to date, so after EVERY change to the plan, his or
        not: puts the "left out" marks right (partsout.settle) and tells him of pages that went from
        exported to left out or back. The edits themselves need not know of it; the exceptions say so:
        line_moved (he moves that part's own edge) and left_out_as_is (Undo, his own toggle)."""
        if not e.has_plan:
            return
        if e.left_was is not None and e.left_was.plan is not e.plan:     # analysed again: another plan altogether
            self.left_out_as_is(e)
        was, how, stack = e.left_was, self._left_how(e), self._undo.get(e.uid)
        secs, step = e.plan.sections, stack[-1] if stack else None
        if was is None:
            if partsout.any_mark(secs):          # just left out by him, or a book put back: as it is
                e.left_was = self._left_now(e, partsout.State.of(secs, how), step)
            return
        # a page he turned, moved or replaced: that Undo step holds no chapters. If a mark goes, it must
        keep = copy.deepcopy(secs) if step is not None and step is not was.step and step[0] is None else None
        searching = not e.parts_done or e.parts_running or e.turns_checking
        now, did = partsout.settle(was, secs, how, moved, searching, e.left_given)
        if did["changed"] and keep is not None:
            stack[-1] = step = (keep, *step[1:])
        told = e.left_told or {"was": was, "taken": 0, "quiet": [], "gone": [], "his": False}
        told["now"], told["taken"] = now, told["taken"] + did["taken"]
        told["quiet"], told["gone"] = told["quiet"] + did["quiet"], told["gone"] + did["gone"]
        told["his"] = told["his"] or (step is not None and step is not was.step)
        e.left_told = told
        e.left_was = self._left_now(e, now, step) if now.any else None
        if not self._shut and not self._say_timer.isActive():
            self._say_timer.start()

    @staticmethod
    def _left_now(e: BookEntry, state: partsout.State, step: object) -> partsout.State:
        state.plan, state.step, state.first_look = e.plan, step, not e.parts_done
        if e.parts_done:
            e.left_given = []
        return state

    def line_moved(self, line: object) -> None:
        """The edit about to be shown moves this part line itself (or lines of this chapter, a hair, to
        a white gap): a part left out that ends or begins there takes the pages he gives it."""
        self._line_moved = line

    def left_out_as_is(self, e: BookEntry) -> None:
        """What is left out now is so because he said it (his toggle), or a plan of before was put
        back exactly (Undo, Redo, Review's Cancel): nothing is altered and nothing said."""
        e.left_was = e.left_told = None

    def _look_at_moves(self, e: BookEntry) -> None:
        """After EVERY change to the plan: do his moved and replaced pages still fit it? A start or a
        part line put among them made the export refuse, and he first heard of it there (26 Dec
        2026). Asks the exporter itself; books with no such pages are not looked at."""
        if not e.has_plan or not (e.plan.page_edits.orders or e.plan.page_edits.replaced):
            e.moves_off, e.moves_say = ("", ""), False
            return
        try:
            o = self.settings.export_options()
            alone = dataclasses.replace(o, subsection_files=False, drawn_parts=False)
            there = self._book_dir_for(e.plan.pdf_path, o)
            chapters = page_edits_refused(e.plan, alone, there)
            now = (chapters or (page_edits_refused(e.plan, dataclasses.replace(o, subsection_files=True), there)
                                if self._parts_chosen(e) else ""), chapters)
        except Exception:  # noqa: BLE001  the export looks again and says it
            log.exception("moved pages not checked", extra={"book": e.name})
            now = ("", "")
        if now[0] and now[0] != e.moves_off[0]:
            e.moves_say = True
            if not self._shut and not self._say_timer.isActive():
                self._say_timer.start()
        elif not now[0]:
            e.moves_say = False
        e.moves_off = now

    def _heard(self, text: str) -> None:
        self._said = text
        if not self._shut and not self._say_timer.isActive():
            self._say_timer.start()

    @staticmethod
    def left_words(e: BookEntry) -> str:
        """What there is to tell of parts left out since the last notice (told once)."""
        told, e.left_told = e.left_told, None
        if told is None or not e.has_plan:
            return ""
        back, gone = partsout.changes(told["was"], told["now"], told["quiet"])
        return partsout.words(back, gone, told["gone"], told["taken"])

    def _say_left_out(self) -> None:
        """When the edit is done and has said its own word: the pages that went from exported to left
        out or back, in the SAME notice (a second one hides the first)."""
        first, self._said = self._said, ""
        for e in self._entries:
            told = e.left_told
            text = self.left_words(e)
            if not text:
                continue
            if self._entry() is not e:
                text = f"In '{e.name}': {text}"
            elif not first and told["his"]:
                text += " Ctrl+Z undoes it."
            first = f"{first} {text}" if first else text
            self.message.emit(first)
        for e in self._entries:
            say, e.moves_say = e.moves_say, False
            if not say or not e.has_plan:
                continue
            what = "this book" if e.moves_off[1] else "this book's chapters + parts"
            text = f"{e.moves_off[0]} Until then {what} cannot be exported."
            if self._entry() is not e:
                text = f"In '{e.name}': {text}"
            first = f"{first} {text}" if first else text
            self.message.emit(first)

    # ---- plan editing --------------------------------------------------
    # ---- his edits to the plan: each can be undone (Ctrl+Z) ------------
    UNDO_DEPTH = 200          # was 40: older steps went without a word (his pick, 19 Dec 2026)

    def _remember(self, what: str) -> None:
        """Keep the plan as it is now, so the edit about to be made can be undone."""
        e = self._entry()
        if not e or not e.has_plan:
            return
        what = bookstate.words(what, e)
        e.changed()
        self._join_note = ""
        self._clear_redo(e)
        stack = self._undo.setdefault(e.uid, [])
        stack.append((copy.deepcopy(e.plan.sections), copy.deepcopy(list(getattr(e.plan, "suggestions", []))),
                      self._sel, what, None))
        del stack[:-self.UNDO_DEPTH]

    def _remember_pages(self, what: str, turns: list, doubts: list, sections: list | None = None) -> None:
        """An Undo step for page fixes: each page's fix before the edit, (page, old) for its
        turn or (page, old, kind) for another kind (old None = it had no such fix), and the
        doubts the edit answered. `sections`: a copy of the sections when the edit also moved
        part lines (a turned page's lines are measured again); Undo then puts those back too."""
        e = self._entry()
        if not e or not e.has_plan:
            return
        what = bookstate.words(what, e)
        e.changed()
        self._clear_redo(e)
        stack = self._undo.setdefault(e.uid, [])
        stack.append((sections, None, self._sel, what, (turns, doubts)))
        del stack[:-self.UNDO_DEPTH]

    def _remember_all(self, what: str, pages: list, asked_again: list) -> None:
        """One Undo step for Review's Cancel, which puts the whole book back: chapters and
        possible starts, the pages' fixes as (page, old, kind), and the questions it asks
        again (Undo of the Cancel takes those away once more: they are answered then)."""
        self._remember(what)
        e = self._entry()
        stack = self._undo.get(e.uid) if e else None
        if stack:
            secs, sugg, sel, what, _ = stack[-1]
            stack[-1] = (secs, sugg, sel, what, (pages, [], asked_again))

    def _undo_pages(self, e: BookEntry, turns: list, doubts: list, answered: list | tuple = ()) -> None:
        gone = {id(d) for d in answered}
        e.page_doubts = [d for d in e.page_doubts if id(d) not in gone]
        for t in turns:
            p, old, kind = (*t, FixKind.ROTATE)[:3]
            fix = next((f for f in e.plan.fixes if f.page == p and f.kind == kind), None)
            if old is None:
                if fix is not None:
                    e.plan.fixes.remove(fix)
                    self._fix = -1          # the list shifted: the picked fix may be another one now
            elif fix is not None:
                fix.rotate_degrees, fix.applied, fix.reason = old
            else:
                e.plan.fixes.append(PageFix(p, kind, old[0], old[2], old[1]))
        still = {(d.page, d.why) for d in e.page_doubts}
        e.page_doubts = sorted(e.page_doubts + [d for d in doubts if (d.page, d.why) not in still],
                               key=lambda d: d.page)
        asked = {(d.page, d.why) for d in e.page_asked}     # open now: one he was asked, whatever he does next
        e.page_asked = e.page_asked + [d for d in doubts if (d.page, d.why) not in asked]
        if not 0 <= self._fix < len(e.plan.fixes):
            self._fix = -1

    def _forget_last(self) -> None:
        """The edit was refused: drop the copy taken for it."""
        e = self._entry()
        if e and self._undo.get(e.uid):
            was = bookstate.state_of(self._undo[e.uid].pop())
            if was is not None:
                e.edits = was
                e.moves -= 1
            if self._redo_aside and self._redo_aside[0] == e.uid:      # nothing was changed: Redo stays
                self._redo[e.uid] = self._redo_aside[1]
            self._redo_aside = None

    def _undo_text(self) -> str:
        e = self._entry()
        stack = self._undo.get(e.uid) if e else None
        return f"Undo {stack[-1][3]}" if stack else ""

    def _redo_text(self) -> str:
        e = self._entry()
        stack = self._redo.get(e.uid) if e else None
        return f"Redo {stack[-1][0][3]}" if stack else ""

    # ---- Redo (his pick, 19 Dec 2026) ----------------------------------
    def _kept_steps(self, e: BookEntry) -> list[tuple]:
        """Every copy of the plan kept for Undo and for Redo: what the part search or a turned
        page's read finds later goes into all of them."""
        return self._undo.get(e.uid, []) + [step for step, *_ in self._redo.get(e.uid, [])]

    def _clear_redo(self, e: BookEntry) -> None:
        """A new edit: what was undone before it can no longer be redone on top of it."""
        self._redo_aside = (e.uid, self._redo.pop(e.uid, []))

    def _drop_redo_of(self, e: BookEntry, pages: set[int]) -> None:
        """The page checks answered about pages an undone fix was made on: that fix was made
        without knowing it (a rescan would get the old picture's turn), so it is not redone."""
        steps = self._redo.get(e.uid, [])
        if any(st[4] is not None and (isinstance(st[4], EditsStep) or any(t[0] in pages for t in st[4][0]))
               for st, *_ in steps):
            self._redo.pop(e.uid, None)

    @Slot()
    def undoEdit(self) -> None:
        """Put the plan back as it was before his last edit."""
        e = self._entry()
        stack = self._undo.get(e.uid) if e else None
        if not stack or not e.has_plan or self._exporting_now(e):
            return
        step = stack.pop()
        taken, dismissed = list(e.suggestions_taken), list(e.suggestions_dismissed)
        back = self._apply_step(e, step)
        if step[1] is not None:
            again = {p for g in step[1] for p in (g.page, getattr(g, "tried", None))}   # asked again: his earlier answer does not count
            e.suggestions_taken = [p for p in taken if p not in again]
            e.suggestions_dismissed = [p for p in dismissed if p not in again]
        self._redo.setdefault(e.uid, []).append((back, taken, dismissed))
        self._step_done(e, step[3], "Undone")

    @Slot()
    def redoEdit(self) -> None:
        """Make the edit he undid last once more (until he makes another one)."""
        e = self._entry()
        steps = self._redo.get(e.uid) if e else None
        if not steps or not e.has_plan or self._exporting_now(e):
            return
        step, taken, dismissed = steps.pop()
        self._undo.setdefault(e.uid, []).append(self._apply_step(e, step))
        if step[1] is not None:
            e.suggestions_taken, e.suggestions_dismissed = taken, dismissed
        self._step_done(e, step[3], "Redone")

    def _step_done(self, e: BookEntry, what: str, word: str) -> None:
        if what == TABLE_STEP:             # his table's word stands only while a table step does (B8)
            e.table_used = e.table_kept or any(st[3] == TABLE_STEP for st in self._undo.get(e.uid, []))
        bookstate.go_back(e, getattr(what, "back_to", None))
        self._look_if_unanswered(e)
        self.left_out_as_is(e)
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        self.message.emit(f"{word}: {what}.")

    def _apply_step(self, e: BookEntry, step: tuple) -> tuple:
        """Put the plan back as `step` says and return the step that does the opposite (Undo's
        for Redo, Redo's for Undo). Only what the step holds is touched: turns and questions the
        page checks added meanwhile on other pages stay."""
        secs, sugg, sel, what, pages = step
        what = bookstate.words(what, e)       # the opposite step comes back to the book as it is now
        back_pages = None
        if what == UNLEARN_STEP and e.recalled_aside is not None:     # what his last export says counts again, or no more
            now = (e.recalled, e.learned_turns, e.page_asked)
            e.recalled, e.learned_turns, e.page_asked = e.recalled_aside
            e.recalled_aside = now
        if isinstance(pages, EditsStep):  # his moves / rescans (2.10), and the fixes they cleared
            cleared, doubts = pages[0], pages[1]
            back_fixes, back_doubts = pages.added
            old_edits = e.plan.page_edits
            e.plan.page_edits = pages.old
            for old in back_fixes:         # a turn undone and redone is a new object: the same fix is meant
                at = next((i for i, f in enumerate(e.plan.fixes) if f is old), None)
                if at is None and old in e.plan.fixes:
                    at = e.plan.fixes.index(old)
                if at is not None:
                    del e.plan.fixes[at]
            gone = {id(d) for d in back_doubts}
            e.page_doubts = [d for d in e.page_doubts if id(d) not in gone]
            returned = [PageFix(p, kind, old[0], old[2], old[1]) for p, old, kind in cleared]
            e.plan.fixes.extend(returned)  # each removed fix back as it was (a page may have had two turns)
            self._undo_pages(e, [], doubts)
            back_pages = EditsStep([(f.page, (f.rotate_degrees, f.applied, f.reason), f.kind) for f in back_fixes],
                                   list(back_doubts), old_edits, (returned, list(doubts)))
        elif pages is not None:           # page turns: only those pages go back
            turns, doubts = pages[0], pages[1]
            answered = list(pages[2]) if len(pages) > 2 else []
            now = []
            for t in turns:
                p, kind = t[0], (t[2] if len(t) > 2 else FixKind.ROTATE)
                f = next((f for f in e.plan.fixes if f.page == p and f.kind == kind), None)
                now.append((p, None if f is None else (f.rotate_degrees, f.applied, f.reason), kind))
            back_pages = (now, answered, list(doubts))
            self._undo_pages(e, turns, doubts, answered)
        back = (None, None, self._sel, what, back_pages)
        if secs is not None:              # (a turn that moved part lines puts them back too)
            back = (e.plan.sections, None if sugg is None else e.plan.suggestions, self._sel, what, back_pages)
            e.plan.sections = secs
            if sugg is not None:
                e.plan.suggestions = sugg
            self._sel = sel if 0 <= sel < len(secs) else -1
        return back

    def _name_of(self, s: Section) -> str:
        return s.title or (f"Chapter {s.number}" if s.number else "This section")

    def _exporting_now(self, e: BookEntry | None) -> bool:
        """This book's files are being written, so an edit waits: said every time, or it looks
        as if the click did nothing (review of 2.14, point 15)."""
        if e is None or not self._export_uid or e.uid != self._export_uid:
            return False
        self.message.emit("This book is being exported; it can be changed when that ends.")
        return True

    def _chapter_file_refuses(self) -> bool:
        """A chapter file is one chapter covering the whole file (its export refuses anything
        else): edits that would move, cut, join or leave out that chapter are refused here,
        with the reason, rather than by the export afterwards with another one."""
        e = self._entry()
        if e is not None and e.whole_file and e.has_plan:
            self.message.emit(CHAPTER_FILE_STAYS)
            return True
        return False

    @Slot()
    def requestRename(self) -> None:
        """F2 / Rename: the name box of the open chapter takes the keys."""
        if self._section() is not None:
            self.renameRequested.emit()

    @Slot(int)
    def nudgeStart(self, delta: int) -> None:
        self.moveStartTo(self._section().start_page + delta) if self._section() else None

    @Slot(int)
    def nudgeEnd(self, delta: int) -> None:
        self.moveEndTo(self._section().end_page + delta) if self._section() else None

    @Slot(int)
    def moveStartTo(self, page: int) -> None:
        """The selected section starts on `page` (typed, or a page earlier/later);
        the one before ends on the page before. Says what changed, or why not."""
        e, s = self._entry(), self._section()
        if not e or not s or page == s.start_page or self._exporting_now(e) or self._chapter_file_refuses():
            return
        secs = e.plan.sections
        prev = secs[self._sel - 1] if self._sel > 0 else None
        if page > s.end_page:
            self.message.emit(f"“{self._name_of(s)}” ends on page {s.end_page}, so it cannot start on page {page}. "
                              f"To join it to the one before, use Join with the one before.")
            return
        if page < 1:
            return
        if prev is not None and _touch(prev, s) and page <= prev.start_page:
            self.message.emit(f"Page {page} is where “{self._name_of(prev)}” starts (page {prev.start_page}) or before. "
                              f"To make the two one file, use Join with the one before.")
            return
        self._remember(f"moving the start of “{self._name_of(s)}”")
        if not self._nudge(True, page - s.start_page):
            self._forget_last()
            return
        text = f"“{self._name_of(s)}” now starts on page {s.start_page}"
        if prev is not None and _touch(prev, s):
            text += f"; “{self._name_of(prev)}” ends on page {prev.end_page}"
        self.message.emit(text + ". Ctrl+Z undoes it.")

    @staticmethod
    def _put_start(e: "BookEntry", prev: Section, s: Section, page: int, y: float) -> None:
        """The boundary itself, with the parts and ticks beside it."""
        was, old = [(x, chapterticks.place(x)) for x in (s, prev)], s.start_page
        s.start_page, s.start_y, s.start_said, s.source = page, y, True, "manual"
        prev.end_page, prev.end_y = (page, y) if y > 0.0 else (page - 1, 1.0)
        s.why = turnedparts._without_part_way(s.why, old)
        _rehome_parts(prev, s)
        for x, at in was:
            chapterticks.moved(e, x, at)

    @Slot(int, float)
    def placeStart(self, page: int, y: float) -> None:
        """The selected section starts at this place of the page, 0 = its top; the one before ends there. The new
        screens' (startplace.py found the white gap). Its place is his then: no search measures it again."""
        e, s = self._entry(), self._section()
        if not e or not s or (page, y) == (s.start_page, s.start_y):
            return
        if y <= 0.0 and page != s.start_page:
            return self.moveStartTo(page)
        if self._exporting_now(e) or self._chapter_file_refuses():
            return
        prev, name = e.plan.sections[self._sel - 1] if self._sel > 0 else None, self._name_of(s)
        if prev is None or not _touch(prev, s):
            return self.message.emit(PAGES_WOULD_BE_LOST)
        first = (prev.start_page + 1, 0.0) if y <= 0.0 else (prev.start_page, prev.start_y)
        if (page, y) < first or y > 0.0 and (page, y) <= first:
            return self.message.emit(f"“{self._name_of(prev)}” would have nothing left. "
                                     "To make the two one file, use Join with the one before.")
        if (page, y) >= (s.end_page, s.end_y):
            return self.message.emit(f"“{name}” would have nothing left: it ends on page {s.end_page}.")
        self._remember(f"moving the start of “{name}”")
        self._put_start(e, prev, s, page, y)
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        where = "part-way down" if y > 0.0 else "at the top of"
        self.message.emit(f"“{name}” now begins {where} page {page}; “{self._name_of(prev)}” ends "
                          + (f"there, on page {page}" if y > 0.0 else f"on page {prev.end_page}") + ". Ctrl+Z undoes it.")

    @Slot(int)
    def moveEndTo(self, page: int) -> None:
        """The selected section ends on `page`; the one after starts on the page after."""
        e, s = self._entry(), self._section()
        if not e or not s or page == s.end_page or self._exporting_now(e) or self._chapter_file_refuses():
            return
        secs = e.plan.sections
        nxt = secs[self._sel + 1] if self._sel + 1 < len(secs) else None
        if page < s.start_page:
            self.message.emit(f"“{self._name_of(s)}” starts on page {s.start_page}, so it cannot end on page {page}.")
            return
        if page > e.plan.page_count:
            self.message.emit(f"The book has {e.plan.page_count} pages.")
            return
        if nxt is not None and _touch(s, nxt) and page >= nxt.end_page:
            self.message.emit(f"Page {page} is where “{self._name_of(nxt)}” ends (page {nxt.end_page}) or after. "
                              f"To make the two one file, use Join with next.")
            return
        self._remember(f"moving the end of “{self._name_of(s)}”")
        if not self._nudge(False, page - s.end_page):
            self._forget_last()
            return
        text = f"“{self._name_of(s)}” now ends on page {s.end_page}"
        if nxt is not None and _touch(s, nxt):
            text += f"; “{self._name_of(nxt)}” starts on page {nxt.start_page}"
        self.message.emit(text + ". Ctrl+Z undoes it.")

    @Slot(str, str)
    def renameSection(self, title: str, number: str) -> None:
        """His name (and, for a chapter, its number) for the selected section.
        The file names come from these."""
        e, s = self._entry(), self._section()
        if not e or not s:
            return
        title = re.sub(r"\s+", " ", title or "").strip()
        number = (number or "").strip()
        if len(re.sub(r"[^A-Za-z0-9]", "", title)) < 1:
            self.message.emit("Type a name with at least one letter or number.")
            self.selectedSectionChanged.emit()          # the box shows the old name again
            return
        if number and not re.fullmatch(r"\d{1,3}", number):
            self.message.emit("The chapter number is a number from 1 to 999, or empty.")
            self.selectedSectionChanged.emit()
            return
        title = title[:110]
        if title == s.title and number == (s.number or ""):
            return
        if self._exporting_now(e):
            self.selectedSectionChanged.emit()          # the box shows the old name again
            return
        self._remember(f"renaming “{self._name_of(s)}”")
        s.title = title
        if s.kind == SectionKind.CHAPTER:
            s.number = number              # "" when empty: never None (the plan checks read it as text)
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        self.message.emit(f"Renamed to “{title}”. Ctrl+Z undoes it.")

    @Slot()
    def mergeWithPrevious(self) -> None:
        """Join the selected section to the one before it (its start was not a start)."""
        e = self._entry()
        if self._chapter_file_refuses():
            return
        if not e or self._sel <= 0 or self._exporting_now(e):
            if e and self._sel == 0:
                self.message.emit("This is the first section; there is nothing before it to join.")
            return
        keep = self._sel
        self._sel -= 1
        why = self._merge_blocker()
        if why:
            self._sel = keep
            self.message.emit(why.replace("next section", "section before").replace("this one", "it"))
            return
        n = len(e.plan.sections)
        self.mergeWithNext()
        stack = self._undo.get(e.uid)
        if len(e.plan.sections) < n and stack:     # Undo opens the chapter he was on, not the one before
            secs, sugg, _, what, pages = stack[-1]
            stack[-1] = (secs, sugg, keep, what, pages)

    def _nudge(self, start: bool, delta: int) -> bool:
        """Move the selected section's first or last page by `delta`, moving the
        touching neighbour's edge with it so the sections still tile the book.
        A move that would empty the neighbour or leave the book is ignored.

        The boundary lands on a page break: a part-page cut on it (one chapter
        ending part-way down the page the next begins on) is reset on both
        sides, since the cut belonged to the old page. Without that, moving the
        end of a chapter that ended at (4, 0.4) back a page left the rest of
        page 3 and the top of page 4 in no file (review HIGH, 6 Dec 2026).
        A move that would leave pages in no section at all (the first section
        starting later, the last ending earlier) is refused, with the reason."""
        e, s = self._entry(), self._section()
        if not e or not s or e.uid == self._export_uid or not delta:
            return False
        secs = e.plan.sections
        neighbour = None
        j = self._sel + (-1 if start else 1)
        if 0 <= j < len(secs):
            neighbour = secs[j]
        was = [(x, chapterticks.place(x)) for x in (s, neighbour) if x is not None]
        if start:
            new = s.start_page + delta
            if not 1 <= new <= s.end_page:
                return False
            if neighbour is not None and _touch(neighbour, s):
                if new - 1 < neighbour.start_page:
                    return False
                neighbour.end_page, neighbour.end_y = new - 1, 1.0
            elif delta > 0:          # nothing before would take the pages it lets go of
                self.message.emit(PAGES_WOULD_BE_LOST)
                return False
            elif neighbour is not None and new <= neighbour.end_page:
                return False
            s.start_page, s.start_y, s.start_said = new, 0.0, False
            if neighbour is not None:
                _rehome_parts(neighbour, s)
        else:
            new = s.end_page + delta
            if not s.start_page <= new <= e.plan.page_count:
                return False
            if neighbour is not None and _touch(s, neighbour):
                if new + 1 > neighbour.end_page:
                    return False
                neighbour.start_page, neighbour.start_y, neighbour.start_said = new + 1, 0.0, False
            elif delta < 0:          # nothing after would take the pages it lets go of
                self.message.emit(PAGES_WOULD_BE_LOST)
                return False
            elif neighbour is not None and new >= neighbour.start_page:
                return False
            s.end_page, s.end_y = new, 1.0
            if neighbour is not None:
                _rehome_parts(s, neighbour)
        s.source = "manual"
        for x, at in was:
            chapterticks.moved(e, x, at)
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        return True

    def _learned_text(self) -> str:
        e = self._entry()
        if not e or not e.has_plan or e.learned is None:
            return ""
        n = len(e.learned.changes)
        where = "this book" if e.learned.origin == "book" else "this publisher's books"
        said = [] if not n else [f"{n} of your earlier fixes to {where} applied (marked learned)" if n > 1 else
                                 f"Your earlier fix to {where} applied (marked learned)"]
        text = "; ".join(said + e.learned.notes)
        return text[:1].upper() + text[1:] + "."

    def _mismatch_text(self) -> str:
        """Why the chapters do not add up (a number twice, one the contents page lists that the
        plan has not), as the plan stands now; "" when they do."""
        e = self._entry()
        if not e or not e.has_plan or e.whole_file or e.plan.mode == BookMode.SAMPLE_PAPERS:
            return ""
        # once he has set the chapters from the table, his word stands against the contents page
        return check_plan(e.plan.sections, [] if e.table_used else e.plan.listed)

    def use_chapter_table(self, sections: list[Section]) -> None:
        """The plan as the chapter table has it, in one Undo step. The parts of its chapters are
        looked for again (the lines he drew stay)."""
        e = self._entry()
        if not e or not e.has_plan or self._exporting_now(e):
            return
        self._remember(TABLE_STEP)
        partnames.carry_over(partnames.snapshot(e.plan.sections), sections)
        e.table_used = True
        e.plan.sections, e.plan.suggestions = sections, []
        self._sel = -1
        if not e.parts_running:      # a search still running sees the plan changed and starts over
            self._look_for_parts(e)
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        count = sum(1 for s in sections if s.kind != SectionKind.FRONT_MATTER)
        self.message.emit(f"{_plural(count, 'chapter')} set from the table. Ctrl+Z puts the old plan back.")

    @Slot()
    def undoLearned(self) -> None:
        """Put back the plan exactly as the engine made it (his earlier fixes no longer applied)."""
        e = self._entry()
        if not e or not e.has_plan or e.learned is None or e.engine_plan is None \
                or self._exporting_now(e):
            return
        secs, sugg = e.engine_plan
        was, turns, undone = pagesteps.state_of(e), e.learned_turns, pagesteps.undone_before(e.recalled)
        edits, got = e.plan.page_edits, getattr(e.learned, "page_edits", None)
        if got is not None and not got.empty:   # his page order and rescans it put back go too (2.10)
            edits = edits.without(got)          # his edits since then stay (review #10)
        from_book = set(e.plan.page_edits.replaced) - set(edits.replaced)     # their rescan goes
        # the page fixes it put back, as far as he has not changed them since; and those of a
        # rescan that goes, which were made on its picture
        gone = [f for f in e.plan.fixes if f.page in from_book
                or (f.kind == FixKind.ROTATE and f.reason == TURNED_BY_YOU and turns.get(f.page) == f.rotate_degrees)
                or (f.kind == FixKind.DROP_BLANK and f.reason == LEFT_OUT_BY_YOU and f.applied
                    and f.page in e.learned.left_out)
                or (not f.applied and (f.page, f.kind) in undone)]
        ids, keys = {id(f) for f in gone}, {(f.page, f.kind) for f in gone}
        stay = [f for f in e.plan.fixes if id(f) not in ids]
        # ... and there the page checks' own fixes and questions stand again (none while they still
        # run: they go into this step when they come, pagesteps.land)
        here = {(f.page, f.kind) for f in stay}
        own = [PageFix(f.page, f.kind, f.rotate_degrees, f.reason, True) for f in getattr(e.report, "fixes", None) or []
               if (f.page, f.kind) not in here and f.page not in edits.replaced
               and ((f.page, f.kind) in keys or f.page in from_book)]
        to = pagesteps.PageState(pagesteps.fixes_of(stay + own), edits)
        is_open = {(d.page, d.why) for d in e.page_doubts}
        asked = {(d.page, d.why) for d in e.page_asked}
        # a question comes back when only his last export answered it, or he was never asked it
        again = [d for d in getattr(e.report, "needs_you", None) or []
                 if (d.page, d.why) not in is_open and not pagesteps.decided(to, d)
                 and (pagesteps.decided(was, d) or (d.page, d.why) not in asked)]
        # one Undo step: his changes since the book opened and the steps before stay (audit 2.9 B5)
        self._remember_all(UNLEARN_STEP, [(f.page, (f.rotate_degrees, f.applied, f.reason), f.kind) for f in gone],
                           list(again))
        if got is not None and not got.empty:
            st = self._undo[e.uid][-1]
            self._undo[e.uid][-1] = (*st[:4], EditsStep(list(st[4][0]), [], e.plan.page_edits.copy(),
                                                        (list(own), list(again))))
        e.plan.sections, e.plan.suggestions = copy.deepcopy(secs), list(sugg)
        e.plan.page_edits, e.plan.fixes = edits, stay + own
        e.page_doubts = sorted(e.page_doubts + again, key=lambda d: d.page)
        e.recalled_aside = (e.recalled, e.learned_turns, e.page_asked)
        e.recalled, e.learned_turns = None, {}
        e.page_asked = e.page_asked + [d for d in again if (d.page, d.why) not in asked]
        self._fix = -1
        e.changed()
        e.learned = None
        self._sel = -1
        if not e.parts_running:
            # the engine's copy was kept before the parts search: look for the parts again
            # (a search still running sees the plan changed and starts over by itself)
            self._look_for_parts(e)
        log.info("learned fixes undone", extra={"book": e.name})
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        self.message.emit("Back to the plan as Split+ found it. Ctrl+Z puts your earlier fixes back.")

    @Slot()
    def markLooksRight(self) -> None:
        e, s = self._entry(), self._section()
        if s and s.certainty == Certainty.SURE:
            if chapterticks.tick(e, s):    # no edit: no empty Undo step (audit 2.9 B11)
                self.show_ticks()
            return
        if s:
            self._remember(f"“looks right” on “{self._name_of(s)}”")
            learned.answer(s)
            s.why = ""
            chapterticks.tick(e, s)
            self._refresh_plan()
            self.selectedSectionChanged.emit()

    @Slot(result=bool)
    def sectionLooked(self) -> bool:
        """For the chapter's menu, asked as it opens."""
        e, s = self._entry(), self._section()
        return bool(e and e.has_plan and s and chapterticks.looked(e, s))

    @Slot()
    def markNotLooked(self) -> None:
        e, s = self._entry(), self._section()
        if s and chapterticks.untick(e, s):
            self.show_ticks()

    def show_ticks(self) -> None:
        """A tick changed and nothing else: the rows and the count, not the whole plan."""
        e = self._entry()
        if e and e.has_plan:
            self._sections.set_rows([{**r, "looked": chapterticks.looked(e, e.plan.sections[r["index"]])}
                                     for r in self._sections.rows])
        self.ticksChanged.emit()

    @Slot()
    def toggleIncluded(self) -> None:
        """Leave the selected section out of the export, or put it back."""
        e, s = self._entry(), self._section()
        if s and not self._exporting_now(e) and not self._chapter_file_refuses():
            self._remember(f"{'leaving out' if s.included else 'putting back'} “{self._name_of(s)}”")
            s.included = not s.included
            self._refresh_plan()
            self.selectedSectionChanged.emit()

    @Slot(int)
    def chaptersEndAt(self, i: int) -> None:
        """"Chapters end here": the rows after this one are the group "After the chapters". On a row of that
        group: it is a chapter too. One Undo step."""
        e = self._entry()
        if not e or not e.has_plan or self._chapter_file_refuses() or not backmatter.can_end(e.plan, i) or self._exporting_now(e):
            return
        secs = e.plan.sections
        name = self._name_of(secs[i])
        self._remember(f"ending the chapters with “{name}”")
        backmatter.end_at(secs, i)
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        n = len(backmatter.group(secs))
        self.message.emit(f"“{name}” is the last chapter. " + (f"{_plural(n, 'row')} after it {'is' if n == 1 else 'are'} "
                          f"under “{backmatter.TITLE}”." if n else "Every row is a chapter now.") + " Ctrl+Z undoes it.")

    @Slot()
    def toggleAfter(self) -> None:
        """The one switch of "After the chapters": all of it is saved, or none of it. One Undo step."""
        e = self._entry()
        rows = [e.plan.sections[i] for i in backmatter.group(e.plan.sections)] if e and e.has_plan else []
        if not rows or self._exporting_now(e):
            return
        on = not all(s.included for s in rows)
        self._remember("saving what comes after the chapters" if on else "leaving out what comes after the chapters")
        for s in rows:
            s.included = on
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        self.message.emit(f"What comes after the chapters is {'saved' if on else 'not saved'}. Ctrl+Z undoes it.")

    @Slot()
    def toggleWhole(self) -> None:
        """"Keep whole, no parts" for the selected chapter, or parts allowed in it again. Its part
        lines are kept, unused, so nothing is lost either way. One Undo step."""
        e, s = self._entry(), self._section()
        if not s or s.kind != SectionKind.CHAPTER or self._exporting_now(e) or self._chapter_file_refuses():
            return
        on, name = not s.whole, self._name_of(s)
        self._remember(f"{'keeping' if on else 'allowing parts in'} “{name}”" + (" whole" if on else ""))
        s.keep_whole = on
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        self.message.emit(f"“{name}” is kept whole: one file, no parts. Ctrl+Z undoes it." if on else
                          f"“{name}” can have parts again. Ctrl+Z undoes it.")

    def _merge_blocker(self) -> str:
        e, s = self._entry(), self._section()
        if not s:
            return "Pick a chapter first."
        secs = e.plan.sections
        if self._sel + 1 >= len(secs):
            return "This is the last section; there is nothing after it to join."
        nxt = secs[self._sel + 1]
        if s.paired_with is not None or nxt.paired_with is not None:
            return "Papers and marking schemes stay in pairs; joining is for chapters."
        if not _touch(s, nxt):
            return "The next section does not follow on from this one."
        return ""

    @staticmethod
    def _shift_pairs(secs: list[Section], at: int, by: int) -> None:
        """After inserting (by=+1) or removing (by=-1) the section at `at`, keep pairs pointing right."""
        for x in secs:
            if x.paired_with is not None and x.paired_with >= at:
                x.paired_with += by

    @Slot()
    def mergeWithNext(self) -> None:
        """Join the selected section and the one after it into one file."""
        if self._chapter_file_refuses():
            return
        why = self._merge_blocker()
        e = self._entry()
        if why or self._exporting_now(e):
            if why:
                self.message.emit(why)
            return
        secs = e.plan.sections
        s, nxt = secs[self._sel], secs[self._sel + 1]
        self._remember(f"joining “{self._name_of(s)}” and “{self._name_of(nxt)}”")
        self._join_note = ""
        joined = f"“{self._name_of(s)}” and “{self._name_of(nxt)}” are now one file"
        snap = partnames.snapshot([s, nxt])
        # the joined file ends where the next one ended, part-way down a page included
        s.end_page, s.end_y = nxt.end_page, nxt.end_y
        s.subsections = s.subsections + nxt.subsections
        partnames.carry_over(snap, [s])        # removed lines and "only his lines cut" go with their pages
        s.source = "manual"
        note = ""
        if s.kind == SectionKind.FRONT_MATTER:
            if nxt.kind != SectionKind.FRONT_MATTER and not self.settings.include_front_matter:
                note = " The front pages are not saved, so these pages are not either (Output > More)."
        elif s.included != nxt.included:       # his pages never leave the export without a word
            s.included = True
            note = " One of the two was left out; the joined file is exported."
        if nxt.certainty == Certainty.CHECK and s.certainty == Certainty.SURE:
            s.certainty, s.why = Certainty.SURE, ""      # the doubt was about the start that is gone
        del secs[self._sel + 1]
        self._shift_pairs(secs, self._sel + 1, -1)
        if s.back and s.included and not e.parts_running:
            self._look_for_parts(e)            # back material whole again: the book's own Part A, Part B are its parts
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        text = f"{joined}, pages {s.start_page} to {s.end_page}.{note} Ctrl+Z undoes it."
        self._join_note = text if note else ""
        self.message.emit(text)

    @Slot(int)
    def splitSectionAt(self, page: int) -> None:
        """Cut the selected section in two; the second part starts on `page`."""
        e, s = self._entry(), self._section()
        if not s or self._exporting_now(e) or self._chapter_file_refuses():
            return
        if s.paired_with is not None:
            self.message.emit("Papers and marking schemes stay in pairs; splitting is for chapters.")
            return
        if not s.start_page < page <= s.end_page:
            self.message.emit(f"Pick a page from {s.start_page + 1} to {s.end_page}.")
            return
        self._remember(f"splitting “{self._name_of(s)}”")
        snap = partnames.snapshot([s])
        # the second piece keeps the chapter's Part and its own end (a part-page cut
        # there included); the cut between the two pieces is a page break
        cut = (page, 0.0)
        # a chapter the finder missed inside the front pages IS a chapter (24 Dec 2026): as "Front
        # matter (part 2)" it had no number, no parts and was not exported
        front = s.kind == SectionKind.FRONT_MATTER
        part = Section(start_page=page, end_page=s.end_page, kind=SectionKind.CHAPTER if front else s.kind,
                       title="New chapter" if front else f"{s.title} (part 2)" if s.title else "Part 2",
                       source="manual", included=front or s.included, start_y=0.0, end_y=s.end_y, part=s.part, back=s.back,
                       subsections=[x for x in s.subsections if (x.start_page, x.start_y) >= cut])
        s.subsections = [x for x in s.subsections if (x.start_page, x.start_y) < cut]
        s.end_page, s.end_y = page - 1, 1.0
        partnames.carry_over(snap, [s, part])
        s.source = "manual"
        at = self._sel + 1
        self._shift_pairs(e.plan.sections, at, +1)
        e.plan.sections.insert(at, part)
        if front and not e.parts_running:
            self._look_for_parts(e)          # nobody looked for parts in the front pages
        self._refresh_plan()
        self.selectedSectionChanged.emit()
