"""The right-click menus of the new working screen (workvm.py). A part of WorkScreen: `self` is the whole screen.

A menu's entries do what the keys and buttons do, on what was clicked: in the list that is opened first, a card
is changed where it is.
"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Slot

from splitplus.models import SectionKind
from splitplus.ui import chapterticks, workrows as rows_
from splitplus.ui.workrows import At, index_of, of_section
from splitplus.ui.worktablerows import end_entry

LINE = {"id": "", "text": "", "keys": "", "on": False}
# the "..." beside "Needs you": what one answer for every question of a kind says
ALL = {"start": "Yes to all {n} questions about where a {what} starts", "missing": "No to all {n} possible starts",
       "part": "Yes to all {n} questions about parts", "turn": "Turn all {n} pages as suggested",
       "way": "Leave all {n} sideways pages as they are", "look": "All {n} pages in question are all right",
       "nopage": "None of the {n} titles without a page is in this book"}
ONE = {"start": "Yes to the question about where a {what} starts", "missing": "No to the possible start",
       "part": "Yes to the question about a part", "turn": "Turn the page as suggested",
       "way": "Leave the sideways page as it is", "look": "The page in question is all right",
       "nopage": "The title without a page is not in this book"}


def _entry(what: str, text: str, keys: str = "", on: bool = True) -> dict[str, Any]:
    return {"id": what, "text": text, "keys": keys, "on": bool(on)}


class Menus:
    _menu: tuple[str, At | None, int, float] = ("", None, 0, 0.0)

    @Slot(str, int, float, result=list)
    def menu(self, key: str, page: int, y: float) -> list:
        """The entries for a row, a part, a card, "page" (the place clicked) or "needs"."""
        if not self._ready():
            return []
        card = next((x for x in self.at.batch if rows_.key_of(self.e, x) == key), None) if self.at.kind in ("look", "parts") else None
        at = None if key in ("page", "needs") else card or self._refs.get(key) or self._part_by_key(key)
        if key not in ("page", "needs") and at is None:
            self._menu = ("", None, 0, 0.0)
            return []
        self._menu = ("card" if card is not None else key if at is None else "row", at, page, y)
        if key == "needs":
            return self._needs_menu()
        if at is None:
            return self._page_menu(page, y)
        if at.kind == "parts":                           # its row in the list
            return [_entry("open", "Look at its parts"), LINE, _entry("chapter", "Open the chapter"), _entry("all", "Show in all pages")] \
                + self._back_entries()
        if at.kind == "page":                            # its row in the list and "...": the page's own menu
            self._menu = ("page", at, at.page, 0.0)
            front = key == self._front["key"]
            own = [x for x in self._page_menu(at.page, 0.0) if front or x["id"] != "here"]   # (far from what is in front)
            return ([] if front else [_entry("open", "Open it"), LINE]) + own
        if at.kind == "part":
            out = self._part_menu(at)
        elif at.sec is not None and at.kind in ("sec", "end", "problem"):
            out = self._chapter_menu(at)
        else:
            out = [_entry("open", "Open it"), LINE, _entry("all", "Show in all pages", on=bool(at.page))]
        return out + self._back_entries()

    def _back_entries(self) -> list:
        uid = self.e.uid
        return [LINE, _entry("undo", "Undo", "Ctrl+Z", self.b._undo.get(uid)), _entry("redo", "Redo", "Ctrl+Y", self.b._redo.get(uid))]

    def _needs_menu(self) -> list:
        out, what = [], rows_.noun(self.e)
        for group, words in ALL.items():
            n = len(self.b._cards[group].rows) if group in self.b._cards else 0
            if n:
                out.append(_entry("g:" + group, (words if n > 1 else ONE[group]).format(n=n, what=what)))
        return out + ([LINE] if out else []) + [_entry("one", "See them one at a time", "F9", self.asked)]

    def _chapter_menu(self, at: At) -> list:
        e, s, plan = self.e, at.sec, self.e.plan
        i, own, saved = index_of(plan, s), s.kind == SectionKind.FRONT_MATTER, rows_.saved(self, s)
        if e.whole_file:
            return [_entry("open", "Open it"), _entry("rename", "Rename", "F2"), LINE,
                    _entry("part", "A new part begins in it", "P"), LINE,
                    _entry("all", "Show in all pages"), _entry("last", "Show its last page in all pages")]
        looked, parts = chapterticks.looked(e, s), s.kind == SectionKind.CHAPTER and rows_.noun(e) == "chapter"
        return [_entry("open", "Open it"), _entry("rename", "Rename", "F2", not own),
                _entry("notlooked", "Not looked at yet") if looked else _entry("right", "Looks right", "Enter", saved and not own),
                LINE, _entry("earlier", "Starts a page earlier", on=not own and (s.start_page > 1 or s.start_y > 0)),
                _entry("later", "Starts a page later", on=not own and s.start_page < s.end_page),
                _entry("endearlier", "Ends a page earlier", "Ctrl+Shift+Left", s.end_page > s.start_page),
                _entry("endlater", "Ends a page later", "Ctrl+Shift+Right", s.end_page < plan.page_count),
                _entry("before", "Join with the one before", "Del", i > 0 and not own),
                _entry("joinnext", "Join with the next one", "J", i + 1 < len(plan.sections)),
                _entry("inside", f"A new {rows_.noun(e)} begins inside it", "C", not own and s.end_page > s.start_page),
                _entry("out", "Leave it out of the export" if saved else "Put it back in the export", "L"),
                _entry("whole", "Parts allowed in it again" if s.whole else "Keep whole, no parts",
                       on=parts and (s.whole or bool(s.subsections))),
                *([LINE, end_entry(plan, i)] if parts or s.kind == SectionKind.APPENDIX else []),
                LINE, _entry("all", "Show in all pages"), _entry("last", "Show its last page in all pages")]

    def _end_here(self, at: At) -> None:
        """The chapters end with this one (or: this one is a chapter too). What is in front stays there."""
        self._change(lambda: self.b.chaptersEndAt(index_of(self.e.plan, at.sec)))
        self._show(None)

    def _part_menu(self, at: At) -> list:
        r = self._row_of(at)
        if r is None:
            return [_entry("open", "Open it")]
        name, top = r["title"], self._is_top(at)
        named = bool(r["name"])
        return [_entry("open", "Open it"), _entry("rename", "Rename", "F2"), _entry("right", "Looks right", "Enter"), LINE,
                _entry("endearlier", "Ends a page earlier", "Ctrl+Shift+Left"), _entry("endlater", "Ends a page later", "Ctrl+Shift+Right"),
                _entry("before", "Not a part, join it to the one before", "Del", not top),
                _entry("out", "Put it back in the export" if r["leftOut"] else "Leave this part out", "L", r["cuts"]),
                _entry("outall", f"Put back every “{name}”" if r["leftOut"] else f"Leave out every “{name}”", on=named and r["cuts"]),
                *([] if self.e.whole_file else [_entry("every", f"Rename “{name}” in every chapter", "W"),
                                                _entry("only", "Export only this part…", on=r["cuts"] and not r["leftOut"])]), LINE, _entry("all", "Show in all pages")]

    def _page_menu(self, page: int, y: float) -> list:
        at, e, out = self.at, self.e, []
        if at.kind == "part" and not self._is_top(at):
            r = self._row_of(at)
            out.append(_entry("here", f"“{r['title'] if r else 'This part'}” begins here"))
        elif not e.whole_file and at.kind in ("sec", "end", "problem") and at.sec is not None and at.sec.kind != SectionKind.FRONT_MATTER:
            n = rows_.number_of(e, at.sec)
            out.append(_entry("here", f"Chapter {n} begins here" if n else f"“{at.sec.title}” begins here"))
        if at.kind != "new" and page != self._shown_page():
            out.append(_entry("large", "Show this page large"))
        if y > 0 and self.front["boxes"]["show"] and at.kind != "new" and page == self._shown_page():
            out.append(_entry("takename", "Use this line as the name", "T"))
        return out + self.b.workPagesVm.menu(page, "page", y)      # (one page menu for all the new screens)

    # ---- one entry chosen -----------------------------------------------------------------------------
    @Slot(str)
    def menuDo(self, what: str) -> None:
        kind, at, page, y = self._menu
        if not self._ready() or not kind or not what:
            return
        b = self.b
        if what in ("undo", "redo"):
            return self.undo() if what == "undo" else self.redo()
        if kind == "needs":
            return self.openNeed() if what == "one" else self._answer_all(what[2:])
        if kind == "page":
            if what.startswith("pg:"):
                return self._own_page(what[3:], page)
            if what == "open":
                self._drop()
                at.asked = self.question(at) is not None
                return self._show(at)
            return self._page_do(what, page, y)
        at = rows_.again(self, at)
        if at is None:
            return
        if what == "all":
            return b.showInAllPages(at.page)
        if what == "last":
            return b.showInAllPages(at.sec.end_page)
        if kind == "card":
            return self._parts_card_do(what, at) if at.kind == "part" else self._card_do(what, at)
        if what == "chapter":
            at = of_section(at.sec, asked=False)
            what = "open"
        if what == "open" or rows_.key_of(self.e, at) != self._front["key"]:
            self._drop()
            at.asked = self.question(at) is not None
            self._show(at)
        if self.at.kind == "end" and what != "open":     # "Everything is checked" stands before its last chapter
            self.at = of_section(self.at.sec)
        at = self.at
        if what == "rename":
            self.editBox.emit("name")
        elif what in ("earlier", "later"):
            self.draft = None
            self._card_to(at, at.page + (1 if what == "later" else -1))
        elif what in ("endearlier", "endlater"):
            self.endStep(1 if what == "endlater" else -1)
        elif what == "outall":
            r = self._row_of(at)
            if r is not None and self._pick_part(at):
                self._change(lambda: b.partRowsVm.leaveOutNamed(r["title"], not r["leftOut"]))
                self._show(None)
        elif what == "only":
            b.exportVm.openOnly("part", lambda x: x.section is at.sec and at.obj is not None and any(
                g.p0 == at.page and abs(g.y0 - at.y) < 0.03 for g in x.job.segments))
        elif what == "every":
            b.kindWanted.emit(at.page, at.y)
        elif what == "endhere":
            self._end_here(at)
        elif what != "open":
            {"right": self.yes, "notlooked": self.notLooked, "before": self.no, "joinnext": self.joinNext,
             "inside": self.newChapter, "part": self.newPart, "out": self.leaveOut, "whole": self.keepWhole}[what]()

    def _card_do(self, what: str, at: At) -> None:
        i = next((i for i, x in enumerate(self.at.batch) if x.obj is at.obj), -1)
        if i < 0:
            return
        self.at.focus = i
        if what == "open":
            self.cardOpen(i)
        elif what == "rename":
            self._show(None)
            self.editBox.emit("name")
        elif what == "right":
            chapterticks.tick(self.e, at.sec)
            with self._held():
                self.b.show_ticks()
            self._show(None)
        elif what in ("earlier", "later"):
            self.cardNudge(i, 1 if what == "later" else -1)
        elif what in ("endearlier", "endlater"):
            self.endStep(1 if what == "endlater" else -1)
        elif what == "before":
            self._join(at)
            if rows_.again(self, self.at) is None:       # it was the only one left of the three
                self.at = self._next(rows_.order(at))
            self._show(None)
        elif what == "inside":
            self.newChapter()
        elif what == "out":
            self._leave_out(at)
        elif what == "endhere":
            self._end_here(at)
        else:
            self._on_item({"notlooked": "markNotLooked", "joinnext": "mergeWithNext", "whole": "toggleWhole"}[what], at)

    def _own_page(self, what: str, page: int) -> None:
        """An entry of the page menu. A page he is being asked about is turned from what he sees, as the keys do."""
        turns = {"right": 90, "left": -90, "over": 180}
        if what in turns and self.at.kind == "page" and self.at.page == page:
            return self.turn(turns[what])
        self.b.workPagesVm.menuDo("pg:" + what)

    def _page_do(self, what: str, page: int, y: float) -> None:
        b = self.b
        if what == "here":
            part = self.at.kind == "part"
            large = page == self._shown_page()           # (on a small page only the page is meant)
            self._try(page, y if part or large else 0.0, exact=large)
        elif what == "large":
            self.showPage(page)
        elif what in ("newhere", "parthere"):
            self._new_here(what == "parthere", page, y)
        elif what in ("tr", "tl", "tu") and self.at.kind == "page" and self.at.page == page:
            self.turn({"tr": 90, "tl": -90, "tu": 180}[what])    # from what he sees, as the keys do
        elif what in ("tr", "tl", "tu"):
            self._on_page(page, lambda: b._turn_pages([page], {"tr": 90, "tl": -90, "tu": 180}[what]),
                          f"Page {page} is turned. Ctrl+Z puts it back.")
        elif what == "pageout":
            out = not rows_._left_out(self.e, page)
            self._on_page(page, lambda: b._leave_pages([page], out),
                          f"Page {page} is left out of its file." if out else f"Page {page} is kept.")
        elif what == "straight":
            b.straightenOpen(page)
        elif what == "rescan":
            b.workPagesVm.askRescan(page)
        else:                                            # "move", "all": today's All pages, at that page
            b.showInAllPages(page)

    def _new_here(self, part: bool, page: int, y: float) -> None:
        s = rows_.holder(self.e.plan, page, y if part else 0.0)
        if s is None:
            self.say(f"Page {page} is in no {rows_.noun(self.e)}.")
            return
        self._drop()
        before = self.at.copy()
        if part:
            to = self._part_place(At("new", None, s, page, y, what="part"), page, y)
            if to is None:
                return self._show(None)
            return self._show(At("new", None, s, *to, what="part", before=before))
        self.at = At("new", None, s, page, 0.0, what="chapter", before=before)
        self._yes_new()
        if self.at.kind == "new":                        # refused, and said why
            self.at = before
            self._show(None)

    def _answer_all(self, group: str) -> None:
        if self.draft is not None or self.at.kind == "new":
            return self.say("First keep the move with Enter, or put it back with Esc.")
        p, asked = rows_.order(self.at), self.at.asked
        if self._change(lambda: self.b.answerGroup(group)) and asked and self.question() is None:
            self._go_on(p, self._link())
        self._show(None)
