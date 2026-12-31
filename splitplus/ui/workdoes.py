"""What he does on the new working screen (workvm.py): the answers, the corrections, the page shown and the three
cards. A part of WorkScreen, as the backend_*.py files are of the Backend: `self` is the whole screen.
"""
from __future__ import annotations

from PySide6.QtCore import Slot

from splitplus.models import Certainty, SectionKind
from splitplus.subsections import partnames
from splitplus.ui import chapterticks, needs as needwords, workparts, workrows as rows_
from splitplus.ui.backend_common import CHAPTER_FILE_STAYS
from splitplus.ui.chapterstart import starts_on
from splitplus.ui.partrows import TOO_NEAR
from splitplus.ui.workrows import At, again, holder, index_of, k_of, of_part, of_section, order

PART_TAKEN = "A part already begins there."
FRONT_NOT_SAVED = "Front pages are not saved. “Front matter too”, in the Output settings, saves them in every book."


class Actions:
    # ---- answers ----------------------------------------------------------------------------------------
    @Slot()
    def yes(self) -> None:
        """Enter: yes, looks right, keep the move, make the new one; then on to what comes next."""
        if self._ready():
            {"look": self._yes_look, "parts": self._yes_parts, "sec": self._yes_start, "problem": self._yes_start, "part": self._yes_part,
             "missing": self._yes_missing, "page": self._yes_page, "new": self._yes_new,
             "end": lambda: self.b.exportVm.open("parts" if self._front["extra"] != [] and self._front["extra"][0]["id"] == "exportChapters" else "chapters")
             }[self.at.kind]()

    def _yes_look(self) -> None:
        e, at = self.e, self.at
        with self._held():
            new = [chapterticks.tick(e, x.obj) for x in at.batch if x.obj.included]
            if any(new):
                self.b.show_ticks()
        passed = self._passed.setdefault(e.uid, [])
        passed.append(at.copy())
        del passed[:-200]
        self.at = self._next(order(at.batch[-1]))
        self._show(None)

    def _yes_start(self) -> None:
        at, p, link, b = self.at, order(self.at), self._link(), self.b
        s = at.sec
        if self.one_chapter():
            return self.walkPart(1) if rows_.part_rows(self, s) else self.say("Press P, or the page, where a part begins.")
        if self.draft is not None:
            if not self._move_start(at, *self.draft):
                return self._show(None)
        elif at.kind == "problem":
            self.say("Move the start of a chapter to take those pages in.")
            return
        elif s.certainty == Certainty.CHECK and s.included:
            if self._waits() or not self._change(lambda: (self._select(s), b.markLooksRight())):
                return
        elif s.included and s.kind != SectionKind.FRONT_MATTER:
            with self._held():
                self._select(s)
                b.markLooksRight()
        self._go_on(p, link)
        self._show(None)

    def _yes_part(self) -> None:
        at, p, b, link = self.at, order(self.at), self.b, self._link()
        s, x, asked = at.sec, at.obj, at.asked
        if self.draft is not None:
            k, to = k_of(s, x), self.draft
            if not self._change(lambda: self.lines.on(self.e, s, x).move(k, *to)):
                return self._show(None)
        elif self.is_guess(at):                          # his yes makes it a part that is cut
            if self._waits() or not self._change(self.lines.on(self.e, s, x).keep):
                return self._show(None)
        elif self.question() is not None:
            if self._waits() or not self._change(lambda: b.partLooksRight(index_of(self.e.plan, s), k_of(s, x))):
                return
        else:
            self._pick_part(at)                          # looked at
        self.draft = None
        if asked or link is not None:                    # opened from the parts side by side: back to them
            self._go_on(p, link)
            return self._show(None)
        rows = rows_.part_rows(self, s)
        i = next((i for i, r in enumerate(rows) if r["k"] == k_of(s, x)), len(rows))
        if i + 1 < len(rows):
            at = of_part(s, rows[i + 1]["k"])
            return self._show(at)
        if self.e.whole_file:
            return self._show(of_section(s))
        if s.included and not chapterticks.looked(self.e, s):
            return self._show(of_section(s, asked=s.certainty == Certainty.CHECK))
        self._go_on(p)
        self._show(None)

    def _yes_missing(self) -> None:
        at, p, b, e, g = self.at, order(self.at), self.b, self.e, self.at.obj
        page, py = self.draft or (at.page, at.y)
        if not page:
            return self.say("Go to the page where it begins first, or press Delete when it is not in this book.")
        there = starts_on(e.plan, page) if page != at.page else None
        if there:                                        # his own move: the chapter there is not answered unseen
            return self.say(f"A {rows_.noun(e)} already starts on page {page}. Go to another page, or press Delete.")
        k, old = next(i for i, y in enumerate(e.plan.suggestions) if y is g), g.page
        g.page = page
        def do() -> None:
            n = len(e.plan.sections)
            b.acceptSuggestion(k)
            new = next((s for s in e.plan.sections if (s.start_page, s.start_y) == (page, 0.0)), None)
            if py > 0.0 and new is not None and len(e.plan.sections) > n:      # part of the same Undo step
                b._put_start(e, e.plan.sections[index_of(e.plan, new) - 1], new, page, py)
                b._refresh_plan()
        if not self._change(do, at):
            g.page = old
            return self._show(None)
        if old != page:                                  # Undo asks again about the page Split+ had
            stack = b._undo.get(e.uid) or []
            for y in stack[-1][1] if stack and stack[-1][1] else ():
                if y.page == page and y.title == g.title:
                    y.page, y.tried = old, page          # (his answer was filed under the page he tried)
        s = next((s for s in e.plan.sections if (s.start_page, s.start_y) == (page, py)), None)
        if s is not None:
            self._trail[(e.uid, e.edits, "redo")] = of_section(s)
        self._go_on(p)
        self._show(None)

    def _yes_page(self) -> None:
        if isinstance(self.at.obj, rows_.Turned):
            return self._show(self._chapter_of_turned())
        q, p, b = self.question(), order(self.at), self.b
        if q is None or self._waits():
            return
        if needwords.group_of(q.row, False) == "way":
            return self.say("Turn it left or right, or press Delete to leave it as it is.")
        i = q.row["itemIndex"]
        if self._change(lambda: b.acceptPageDoubt(i)):   # (with nothing suggested: "it is all right")
            self._go_on(p)
            self._show(None)

    def _chapter_of_turned(self) -> At:
        if isinstance(self.at.obj, rows_.Shown):         # from a page he only looked at: back to where he was
            back = again(self, self.at.before)
            if back is not None:
                return back
        s = holder(self.e.plan, self.at.page, self.at.obj.y)
        return of_section(s) if s is not None else self.at

    def _yes_new(self) -> None:
        at, b, e = self.at, self.b, self.e
        if at.what == "part":
            return self.say("Name it with 1 to 9.")
        if starts_on(e.plan, at.page):
            return self.say(f"A {rows_.noun(e)} already starts there.")
        back = at.before
        stood, moves = back.copy(), e.moves
        with self._held():
            b.chapterStartVm._start(e, at.page, at.y)
            new = next((s for s in e.plan.sections if (s.start_page, s.start_y) == (at.page, at.y)), None)
            if e.moves != moves and new is not None and chapterticks.tick(e, new):
                b.show_ticks()
        if e.moves == moves or new is None:
            return
        self._trail[(e.uid, e.edits, "undo")] = stood
        self._trail[(e.uid, e.edits, "redo")] = of_section(new)
        self._show(of_section(new))
        self.editBox.emit("name")

    @Slot()
    def no(self) -> None:
        """Delete: no; with nothing asked, a chapter joins the one before it and a part is no part."""
        if not self._ready():
            return
        at, p, b, link = self.at, order(self.at), self.b, self._link()
        if at.kind == "new":
            return self.escape()
        if at.kind in ("look", "end"):
            return
        if at.kind == "parts":
            return self._not_a_part(at.batch[at.focus], p) if at.batch else None
        if at.kind == "problem" or at.kind == "missing" and self._waits():
            return
        self.draft = None
        if at.kind == "sec":
            if at.sec.kind == SectionKind.FRONT_MATTER:
                return self._show(None)
            if not self._join(at):
                return self._show(None)
        elif at.kind == "part":
            return self._not_a_part(at, p)
        elif at.kind == "missing":
            k = next(i for i, y in enumerate(self.e.plan.suggestions) if y is at.obj)
            self._change(lambda: b.dismissSuggestion(k))
        else:
            q = self.question()
            if q is None or self._waits() or not self._change(lambda: b.dismissPageDoubt(q.row["itemIndex"])):
                return
        self._go_on(p, link)
        self._show(None)

    def _join(self, at: At) -> bool:
        def do() -> None:
            self._select(at.sec)
            self.b.mergeWithPrevious()
        return self._change(do, at)

    def _not_a_part(self, at: At, p: tuple) -> None:
        s, asked = at.sec, at.asked
        if not asked and self._is_top(at):
            self.say("The chapter's first part begins with the chapter, so there is nothing before it to join.")
            return self._show(None)
        rows = rows_.part_rows(self, s)
        i = next((i for i, r in enumerate(rows) if r["k"] == k_of(s, at.obj)), 0)
        before = of_part(s, rows[i - 1]["k"]) if i > 0 else of_section(s)
        if not self._change(lambda: self.b.dropPart(index_of(self.e.plan, s), k_of(s, at.obj)), at):
            return self._show(None)
        if self.at.kind == "parts":
            return self._show(None)
        if asked or self.at.back:
            self._go_on(p, self._link())
            return self._show(None)
        self._show(again(self, before) or of_section(s))

    @Slot(str)
    def extra(self, what: str) -> None:
        if not self._ready():
            return
        b, p, link, q = self.b, order(self.at), self._link(), self.question()
        if what == "cancel":
            return self.escape()
        if what == "parts":
            return self.openParts()
        if what in ("exportParts", "exportChapters"):
            return b.exportVm.open("parts" if what == "exportParts" else "chapters")
        if what == "keepAll":
            if self.e.whole_file and self.draft is None:
                self._change(self.lines.on(self.e, self.at.sec).keepAll)
            return self._show(None)
        if what == "straight":
            b.straightenOpen(self.at.page)
        elif what in ("out", "leave"):
            self.leavePage()
        elif what in ("left", "right", "over"):
            self.turn({"left": -90, "right": 90, "over": 180}[what])
        elif what == "other" and q is not None and self.draft is None:
            if self._change(lambda: b.startElsewhere(q.row["needIndex"])):
                self._go_on(p, link)
            self._show(None)

    # ---- corrections: he stays where he is -------------------------------------------------------------------
    @Slot(str)
    def rename(self, name: str) -> None:
        if self._ready():
            if self.at.kind == "new" and self.at.what == "part":
                return self._make_part(name)
            self._name(self._item(), name)

    @Slot(str)
    def renumber(self, number: str) -> None:
        if self._ready():
            self._number(self._item(), number)

    def _item(self) -> At | None:
        """The chapter or part the boxes are about."""
        at = self.at
        if at.kind in ("look", "parts"):
            return at.batch[at.focus] if at.batch else None
        if at.kind == "part":
            return at
        return of_section(at.sec) if at.kind in ("sec", "end", "problem") and at.sec is not None else None

    def _name(self, at: At | None, name: str) -> None:
        if at is None:
            return
        if at.kind == "part":
            if self._pick_part(at):
                self._change(lambda: self.b.partRowsVm.rename(name), at)
        elif at.sec.kind != SectionKind.FRONT_MATTER:
            self._change(lambda: (self._select(at.sec), self.b.renameSection(name, at.sec.number or "")), at)
        self._show(None)
        self.told.emit()                                 # a name refused: the box shows the old one again

    def _number(self, at: At | None, number: str) -> None:
        if at is not None and at.kind == "sec" and at.sec.kind == SectionKind.CHAPTER:
            self._change(lambda: (self._select(at.sec), self.b.renameSection(at.sec.title, number)), at)
            self._show(None)
            self.told.emit()

    @Slot(str, str, str)
    def keepOn(self, key: str, what: str, text: str) -> None:
        """Something typed for a chapter he has left since: it is kept on that one, and he stays where he is."""
        if not self._ready():
            return
        at = again(self, self._refs.get(key) or self._part_by_key(key))
        if at is not None and at.kind in ("sec", "part"):
            (self._name if what == "name" else self._number)(at, text)

    @Slot(int)
    def nameKey(self, n: int) -> None:
        names = self.b.settings.names()
        if not self._ready() or not 1 <= n <= min(9, len(names)):
            return
        if self.at.kind in ("part", "parts") or self.at.kind == "new" and self.at.what == "part":
            self.rename(names[n - 1])

    def _make_part(self, name: str) -> None:
        """The new part and its name: one Undo step."""
        at, e = self.at, self.e
        s, ed = at.sec, self.lines.on(e, at.sec)
        if ed._existing((at.page, at.y)) is not None:
            return self.say(PART_TAKEN)
        if name and not ed.can_be_named(at.page, at.y, name):
            return self.say(TOO_NEAR)                    # said before a line without a name is made
        self.at = at.before.copy()                       # Undo: back to where he was before he began
        said = self._said

        def do() -> None:
            moves = e.moves
            ed.place(at.page, at.y)
            if e.moves != moves and name:
                ed.same_step = True
                try:
                    ed.rename(name)
                finally:
                    ed.same_step = False
        made = self._change(do, at.before)
        x = ed._sel
        if not made or x is None:
            self.at = at
            return self._show(None)
        new = of_part(s, k_of(s, x))
        self._trail[(e.uid, e.edits, "redo")] = new.copy()
        self._show(workparts.of_parts(self, s, x) if self.at.kind == "parts" else new)
        if self._said == said:                           # (what the edit itself had to say stays in sight)
            self.say(f"“{partnames.name_of(x) or 'The part'}” begins on page {x.start_page}. Ctrl+Z undoes it.")

    @Slot(str, result=str)
    def nameHint(self, text: str) -> str:
        return self.lines.nameHint(text)

    @Slot(str, result=list)
    def nameChoices(self, text: str) -> list:
        return self.lines.nameChoices(text)

    @Slot()
    def newPart(self) -> None:
        if not self._ready() or self.at.kind in ("new", "page", "missing"):
            return
        self._drop()
        e, s = self.e, self._chapter()
        if s.kind != SectionKind.CHAPTER or rows_.noun(e) == "paper":
            self.say("Parts are for chapters.")
            return self._show(None)
        here = self.at.batch[self.at.focus] if self.at.kind == "parts" and self.at.batch else None
        page, y = (here.page, here.y) if here is not None else self.place()
        ed = self.lines.on(e, s)
        at = (page + 1, 0.0) if page < s.end_page else ed.next_gap(page, y, 1)
        while at is not None and (at[0] > s.end_page or at >= (s.end_page, s.end_y) or ed._existing(at) is not None):
            if at[0] > s.end_page or at >= (s.end_page, s.end_y):
                at = None                                # nothing free below: any gap of the chapter, from its start
                break
            at = ed.next_gap(*at, 1)
        if at is None:
            at = next(((s.start_page, g) for g in ed._stops(s.start_page) if ed._where(s.start_page, g)[0]
                       and ed._existing((s.start_page, g)) is None), None)
        if at is None:
            self.say("There is no white gap left in this chapter for one more part.")
            return self._show(None)
        self._show(At("new", None, s, *at, what="part", before=self.at.copy()))

    @Slot()
    def newChapter(self) -> None:
        if not self._ready() or self.at.kind in ("new", "page"):
            return
        self._drop()
        if self.e.whole_file:
            self.say(CHAPTER_FILE_STAYS)
            return self._show(None)
        s, what = self._chapter(), rows_.noun(self.e)
        if s is None:
            return self._show(None)
        if s.paired_with is not None:
            self.say("Papers and marking schemes stay in pairs; splitting is for chapters.")
            return self._show(None)
        if s.end_page <= s.start_page:
            self.say(f"“{self.b._name_of(s)}” is one page long: no other {what} can begin inside it.")
            return self._show(None)
        page = self.place()[0] + (0 if self.at.kind == "part" else 1)
        self._show(At("new", None, s, max(s.start_page + 1, min(page, s.end_page)), 0.0, what="chapter", before=self.at.copy()))

    def _on_item(self, what: str, at: At | None = None) -> None:
        """One of the Backend's own edits about the chapter in front."""
        at = at or self._item()
        if at is not None:
            self._change(lambda: (self._select(at.sec), getattr(self.b, what)()), at)
        self._show(None)

    @Slot()
    def joinNext(self) -> None:
        if self._ready() and self.at.kind not in ("new", "page", "missing"):
            self._on_item("mergeWithNext", of_section(self._chapter()))

    @Slot()
    def leaveOut(self) -> None:
        if not self._ready() or self.at.kind in ("new", "missing"):
            return
        if self.at.kind == "page":
            return self.leavePage()
        if self._item() is not None:
            self._leave_out(self._item())

    @Slot()
    def saveAfter(self) -> None:
        """The switch beside "After the chapters" in the left list: the same one as in the table."""
        if self._ready():
            self._change(self.b.toggleAfter)
            self._show(None)

    def _leave_out(self, at: At) -> None:
        b, own = self.b, at.sec.kind == SectionKind.FRONT_MATTER
        if at.kind == "part":
            if self._pick_part(at):
                self._change(b.partRowsVm.toggleLeftOut, at)
        elif own and not b.settings.include_front_matter:
            return self.say(FRONT_NOT_SAVED)             # a setting for every book: not L's to change, nor Undo's to put back
        else:
            self._change(lambda: (self._select(at.sec), b.toggleIncluded()), at)
        self._show(None)

    @Slot(int)
    def endStep(self, by: int) -> None:
        """The chapter or part in front ends a page earlier or later: kept at once, as on the old screens."""
        if not self._ready() or self.at.kind in ("new", "page", "missing") or not by:
            return
        self._drop()
        self._end_step(self._item(), by)

    def _end_step(self, at: At | None, by: int) -> None:
        b = self.b
        if at is not None and at.kind == "part":
            if self._pick_part(at):
                self._change(lambda: b.partRowsVm.nudgeEnd(by), at)
        elif at is not None:
            self._change(lambda: (self._select(at.sec), b.nudgeEnd(by)), at)
        self._show(None)

    @Slot()
    def keepWhole(self) -> None:
        if self._ready() and self.at.kind not in ("new", "page", "missing"):
            self._on_item("toggleWhole", of_section(self._chapter()))

    @Slot()
    def notLooked(self) -> None:
        if self._ready() and self.at.kind not in ("new", "page", "missing"):
            self._on_item("markNotLooked", of_section(self._chapter()))

    # ---- the page shown ----------------------------------------------------------------------------------------------
    def _on_page(self, page: int, fn, done: str) -> None:
        """An edit of one page. When it answered the question in front, on to the next one."""
        b, p, said = self.b, order(self.at), self._said
        asked, link = self.at.kind == "page" and not isinstance(self.at.obj, rows_.Turned), self._link()
        if not page:
            return

        def do() -> None:
            if b._page != page:
                b.selectPage(page)
            fn()
        if self._change(do) and self._said == said:
            self.say(done)
        if asked and self.question() is None:
            self._go_on(p, link)
        self._show(None)

    def _shown_page(self) -> int:
        return self.at.batch[self.at.focus].page if self.at.kind in ("look", "parts") and self.at.batch else self.place()[0]

    @Slot(int)
    def turn(self, degrees: int) -> None:
        if self._ready() and self.at.kind != "new" and degrees % 360:
            page, q = self._shown_page(), self.question()
            if self.at.kind == "page" and q is not None:
                if self._waits():
                    return
                self._on_page(page, lambda: self.b.turnNeed(q.row["needIndex"], degrees), f"Page {page} is turned. Ctrl+Z puts it back.")
            else:
                self._on_page(page, lambda: self.b._turn_pages([page], degrees), f"Page {page} is turned. Ctrl+Z puts it back.")

    @Slot()
    def leavePage(self) -> None:
        if self._ready() and self.at.kind != "new":
            page = self._shown_page()
            out = not rows_._left_out(self.e, page)
            self._on_page(page, lambda: self.b._leave_pages([page], out),
                          f"Page {page} is left out of its file." if out else f"Page {page} is kept.")

    # ---- the cards of the three: kept at once, one Undo step each --------------------------------------------------------
    def _card(self, i: int) -> At | None:
        if not self._ready() or self.at.kind not in ("look", "parts") or not 0 <= i < len(self.at.batch):
            return None
        self.at.focus = i
        return self.at.batch[i]

    @Slot(int)
    def cardFocus(self, i: int) -> None:
        if self._card(i) is not None:
            self._show(None)

    @Slot(int)
    def cardStep(self, by: int) -> None:
        if self._ready() and self.at.kind in ("look", "parts") and self.at.batch:
            self.cardFocus(max(0, min(len(self.at.batch) - 1, self.at.focus + by)))

    @Slot(int)
    def cardOpen(self, i: int) -> None:
        x = self._card(i)
        if x is not None and x.kind == "part":
            at = of_part(x.sec, k_of(x.sec, x.obj), back=True, before=self.at.copy())
            at.asked = self.question(at) is not None
            self._show(at)
        elif x is not None:
            self._show(of_section(x.obj, back=True, before=self.at.copy()))

    @Slot(int, str)
    def cardRename(self, i: int, name: str) -> None:
        self._name(self._card(i), name)

    @Slot(int, str)
    def cardNumber(self, i: int, number: str) -> None:
        self._number(self._card(i), number)

    @Slot(int, str, result=bool)
    def cardPage(self, i: int, text: str) -> bool:
        """False = that page cannot be, and he was told why."""
        x, text = self._card(i), str(text or "").strip()
        if x is None:
            return False
        said, moves = self._said, self.e.moves
        if not text.isdigit():
            self.say(f"Type a page number from 1 to {self.e.plan.page_count}.")
        else:
            self._card_to(x, int(text))
        self.told.emit()
        return self._said == said or self.e.moves != moves

    @Slot(int, int)
    def cardNudge(self, i: int, by: int) -> None:
        x = self._card(i)
        if x is not None and by:
            self._card_to(x, x.page + (1 if by > 0 else -1))

    def _card_to(self, x: At, page: int) -> None:
        if x.kind == "part":
            return self._part_to(x, page)
        if (page, 0.0) != (x.page, x.y) and self._start_ok(x.sec, page):
            self._move_start(x, page)
        self._show(None)
