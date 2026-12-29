"""The questions under "Needs you": the answer to one card, to a whole group, and in Review, and the places
the window goes to for them.

A part of the window's Backend (models.py), which is built from these classes: every method here is one of its
methods, `self` is the whole Backend, and its signals and properties are all in models.py.
"""
from __future__ import annotations

from PySide6.QtCore import Slot

from splitplus.library import learned
from splitplus.models import BookMode, Certainty, Section
from splitplus.subsections import partnames
from splitplus.ui import chapterticks, needs as needwords
from splitplus.ui.backend_common import _plural
from splitplus.ui.partrows import SUB_KIND_LABEL


class Answers:
    # ---- Needs you, as cards: one answer for one page or for the whole group ----
    @Slot(int, bool)
    def answerNeed(self, i: int, yes: bool) -> None:
        """Yes / No on a card. One Undo step; the other cards stay where they are."""
        if not 0 <= i < len(self._needs.rows):
            return
        self.selectNeed(i)
        (self.reviewAccept if yes else self.reviewReject)()

    def _answers_wait(self) -> bool:
        """This book is being exported: an answer now could not be undone, so it waits."""
        e = self._entry()
        if e is not None and e.uid == self._export_uid:
            self.message.emit("This book is being exported; answer when that ends.")
            return True
        return False

    @Slot(int, int)
    def turnNeed(self, i: int, degrees: int) -> None:
        """Turn left / right on a card that asks which way. One Undo step."""
        if 0 <= i < len(self._needs.rows):
            self.selectNeed(i)
            self.reviewTurn(degrees)

    @Slot(int)
    def startElsewhere(self, i: int) -> None:
        """"It starts on p. N" on a card: the chapter starts on the page named in the reason,
        and is no longer in doubt. One Undo step."""
        rows = self._needs.rows
        e = self._entry()
        if not e or not 0 <= i < len(rows) or rows[i]["kind"] != "section" or self._answers_wait():
            return
        page = needwords.other_page(rows[i]["why"], rows[i]["page"])
        self.selectNeed(i)
        s = self._section()
        if page and s is not None:
            self.moveStartTo(page)
            if s.start_page == page:
                s.certainty, s.why = Certainty.SURE, ""
                chapterticks.tick(e, s)
                self._refresh_plan()
                self.selectedSectionChanged.emit()

    @Slot(str)
    def answerGroup(self, group: str) -> None:
        """One answer for every card of a group (the button says which), as one Undo step."""
        e = self._entry()
        rows = list(self._cards[group].rows) if group in self._cards else []
        if not e or not e.has_plan or not rows or group == "problem":
            return
        if self._answers_wait():
            return
        needs = [self._needs.rows[r["needIndex"]] for r in rows]
        n = len(needs)
        secs = e.plan.sections
        if group in ("start", "part"):
            self._remember(f"“yes” to {_plural(n, 'question')}")
            for r in needs:
                x = secs[r["sectionIndex"]]
                x = x if group == "start" else x.subsections[r["itemIndex"]]
                learned.answer(x)
                x.why = "" if group == "start" else x.why
                if group == "start":
                    chapterticks.tick(e, x)
        elif group in ("missing", "nopage"):
            self._remember(f"“no” to {_plural(n, 'possible start')}" if group == "missing"
                           else f"“OK” to {_plural(n, 'title')} not found")
            mine = {r["itemIndex"] for r in needs}
            e.suggestions_said += [g for k, g in enumerate(e.plan.suggestions) if k in mine]
            e.suggestions_dismissed += [g.page for k, g in enumerate(e.plan.suggestions) if k in mine and g.page]
            e.plan.suggestions = [g for k, g in enumerate(e.plan.suggestions) if k not in mine]
        else:
            doubts = [e.page_doubts[r["itemIndex"]] for r in needs]
            gone = {id(d) for d in doubts}
            e.page_doubts = [d for d in e.page_doubts if id(d) not in gone]
            turns = [self._take_fix(e, d.suggested) for d in doubts if group == "turn"]
            self._remember_pages(f"turning {_plural(n, 'page')}" if group == "turn"
                                 else f"“OK” to {_plural(n, 'page')}", turns, doubts)
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        left = len(self._needs.rows)
        self.message.emit(f"{_plural(n, 'question')} answered" + (f", {left} left." if left else ": no questions left.")
                          + " Ctrl+Z undoes it.")

    @Slot(int)
    def reviewNeed(self, i: int) -> None:
        """A click on a card's picture: that page large (Review), with the same answers."""
        self.selectNeed(i)
        self.partsVm.openNeed(i)

    def _review_section(self) -> Section | None:
        """The doubtful section of the current row, if it is one (not a plan problem)."""
        need, e = self._cur_need(), self._entry()
        if not need or need["kind"] != "section" or not e or not e.has_plan:
            return None
        i = need["sectionIndex"]
        s = e.plan.sections[i] if 0 <= i < len(e.plan.sections) else None
        return s if s is not None and s.certainty == Certainty.CHECK else None

    def _review_question(self) -> str:
        """The card's own question, for one page."""
        need, e = self._cur_need(), self._entry()
        if not need or not e or not e.has_plan:
            return ""
        key = needwords.group_of(need, self._need < len(e.plan_problems()))
        noun = "paper" if e.plan.mode == BookMode.SAMPLE_PAPERS else "chapter"
        return need["title"] if key == "problem" else needwords.words(key, 1, noun)["question"]

    def _review_accept_text(self) -> str:
        need = self._cur_need()
        if not need:
            return ""
        if need["kind"] == "section":
            return "Yes, it starts here" if self._review_section() else ""
        if need["kind"] == "part":
            return "Yes, a new part"
        if need["kind"] == "suggestion":
            return "Yes, add it" if need["actionText"] else ""
        return f"Yes: {need['actionText'].lower()}" if need["actionText"] else ""

    def _review_reject_text(self) -> str:
        need = self._cur_need()
        if not need:
            return ""
        kind = need["kind"]
        if kind == "section":
            return "No, join it to the one before" if self._review_section() else ""
        if kind == "page" and not need["actionText"]:
            return "OK, leave it"
        return {"suggestion": "No, nothing starts here" if need["actionText"] else "OK, leave it out",
                "part": "No, same part"}.get(kind, "No, leave it as it is")

    @Slot()
    def startReview(self) -> None:
        """Needs you's "One at a time" (and F9 there): Review, at the question picked."""
        if not self._needs.rows:
            self.message.emit("No questions in this book.")
            return
        self.reviewNeed(self._need if self._cur_need() else 0)

    def _after_join(self, text: str) -> str:
        """A second message hides the first: the warning of the join just made is said with it."""
        note, self._join_note = self._join_note, ""
        return f"{note} {text}" if note else text

    def _review_next(self) -> None:
        """After an answer the answered row is gone; the same position is now the next doubt.
        (Review stays on its chapter and finds its own next question; so does the new working screen.)"""
        if self.partsVm.isOpen or self.workVm.shown:
            return
        rows = self._needs.rows
        if not rows:
            self.message.emit(self._after_join("No questions are left in this book."))
            return
        self._join_note = ""
        self.selectNeed(min(max(self._need, 0), len(rows) - 1))

    @Slot()
    def reviewAccept(self) -> None:
        """Enter: the doubt is answered the suggested way (a start: it is right)."""
        need = self._cur_need()
        if not need or self._answers_wait():
            return
        if need["kind"] == "section":
            if self._review_section() is None:       # pages in no file etc.: only moving fixes it
                self.message.emit("This needs a start moved: use the arrow keys.")
                return
            self.selectSection(need["sectionIndex"])
            self.markLooksRight()
        else:
            self.acceptDoubtHere()
        self._review_next()

    @Slot()
    def reviewReject(self) -> None:
        """Delete: not a start (a doubtful chapter joins the one before), or leave the page as it is."""
        need = self._cur_need()
        if not need or self._answers_wait():
            return
        if need["kind"] == "section":
            i = need["sectionIndex"]
            if self._review_section() is None:
                self.message.emit("This needs a start moved: use the arrow keys.")
                return
            if i <= 0:
                self.message.emit("This is the first section; there is nothing before it to join.")
                return
            n_before = len(self._entry().plan.sections)
            self._sel = i - 1
            self.mergeWithNext()
            if len(self._entry().plan.sections) == n_before:     # refused (a message said why)
                self.selectSection(i)
                return
        else:
            self.dismissDoubtHere()
        self._review_next()

    @Slot(int)
    def reviewTurn(self, degrees: int) -> None:
        """Turn the page in question another way than the one suggested; that answers it.
        `degrees` is from what the screen shows, and that is the page turned the suggested way."""
        need = self._cur_need()
        if need and need["kind"] == "page" and not self._answers_wait():
            turn = degrees % 360
            if need["turn"]:             # shown turned the suggested way, whatever turn it has now
                turn = (degrees + need["turn"] - self.pageTurns.get(str(need["page"]), 0)) % 360
            if not turn:                 # back to how it was scanned
                self.reviewReject()
                return
            n = len(self._needs.rows)
            self.turnPage(turn)
            if len(self._needs.rows) < n:
                self._review_next()

    @Slot(int)
    def reviewMove(self, delta: int) -> None:
        """Left / Right: the start (or the possible start) is a page earlier or later."""
        need, e = self._cur_need(), self._entry()
        if not need or not e or not e.has_plan or not delta:
            return
        at = self._need
        if need["kind"] == "section":
            i = need["sectionIndex"]
            if not 0 <= i < len(e.plan.sections):
                return
            self.selectSection(i)
            self.nudgeStart(delta)
        elif need["kind"] == "suggestion":
            g = e.plan.suggestions[need["itemIndex"]]
            if g.page and 1 <= g.page + delta <= e.plan.page_count:
                self._remember(f"moving “{g.title or 'a possible start'}” to page {g.page + delta}")
                g.page += delta
                self._refresh_plan()
        else:
            return
        if 0 <= at < len(self._needs.rows):
            self.selectNeed(at)

    @Slot()
    def acceptDoubtHere(self) -> None:
        """Pages tab: take the suggestion for the current page's open doubt (or, on a part in
        Needs you, say the part is right)."""
        need = self._cur_need()
        if need and need["kind"] == "suggestion":
            self.acceptSuggestion(need["itemIndex"])
            return
        if need and need["kind"] == "part":
            self.partLooksRight(need["sectionIndex"], need["itemIndex"])
            return
        if self._doubt_on_page() >= 0:
            self.acceptPageDoubt(self._doubt_on_page())

    @Slot()
    def dismissDoubtHere(self) -> None:
        need = self._cur_need()
        if need and need["kind"] == "suggestion":
            self.dismissSuggestion(need["itemIndex"])
            return
        if need and need["kind"] == "part":     # "not a separate part": drop it
            self.dropPart(need["sectionIndex"], need["itemIndex"])
            return
        if self._doubt_on_page() >= 0:
            self.dismissPageDoubt(self._doubt_on_page())

    # ---- a part inside a chapter (MCQs, exercises...): from Needs you or its right-click menu
    def _part_at(self, si: int, k: int):
        """The chapter and its k-th part, or (None, None); never while this book exports."""
        e = self._entry()
        if not e or not e.has_plan or self._exporting_now(e):
            return None, None
        if not 0 <= si < len(e.plan.sections) or not 0 <= k < len(e.plan.sections[si].subsections):
            return None, None
        s = e.plan.sections[si]
        return s, s.subsections[k]

    def _part_name(self, sub) -> str:
        return sub.title or SUB_KIND_LABEL.get(sub.kind, "Part")

    @Slot(int, int)
    def partLooksRight(self, si: int, k: int) -> None:
        """The part starts where it was read: no longer a doubt. One Undo step."""
        s, sub = self._part_at(si, k)
        if sub is None or sub.certainty != Certainty.CHECK:
            return
        self._remember(f"“looks right” on “{self._part_name(sub)}”")
        learned.answer(sub)
        self._refresh_plan()

    @Slot(int, int)
    def dropPart(self, si: int, k: int) -> None:
        """Not a separate part: its pages stay in the chapter, it is no longer cut out or
        bookmarked as a part. One Undo step (Ctrl+Z puts it back)."""
        s, sub = self._part_at(si, k)
        if sub is None:
            return
        name = self._part_name(sub)
        self._remember(f"dropping the part “{name}”")
        was = s.whole
        partnames.drop(s, sub)          # a part search later must not bring it back
        del s.subsections[k]
        partnames.parts_stay(s, was)
        self._refresh_plan()
        self.message.emit(f"“{name}” is no longer a separate part; its pages stay in the chapter. "
                          "Ctrl+Z undoes it.")

    @Slot(int)
    def showInAllPages(self, page: int) -> None:
        """A right-click's "Show in All pages": that page picked (and scrolled to) in the grid."""
        e = self._entry()
        if not e or not e.has_plan or not 1 <= page <= e.plan.page_count:
            return
        self.pickPage(page, False, False)
        self.goToPlace.emit(6)

    @Slot(int)
    def showInChapters(self, page: int) -> None:
        """All pages' right-click "Show its chapter": the chapter holding that page opened in
        Chapters, its first and last page on the right."""
        e = self._entry()
        if not e or not e.has_plan:
            return
        si = self._section_of(e.plan, page)
        if si < 0:
            self.message.emit(f"Page {page} is in no chapter (left out with the front or back matter).")
            return
        self.selectSection(si)
        self.selectPage(page)
        self.setPagePanelOpen(True)
        self.goToPlace.emit(0)
