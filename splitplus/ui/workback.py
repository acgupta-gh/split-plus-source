"""A book as it was when it was opened today, for "Throw away everything I changed" (28 Dec 2026). Review's Cancel
does the same for the time Review was open (reviewvm.throwAway); this is the whole time the book is open.

What the page checks and the part search find after that is nobody's change: it goes into the kept copy too, and
stays when his changes go. His page order and his rescans are not touched, nor are the ticks: a start he looked at
is looked at, and Undo could not bring a tick back.
"""
from __future__ import annotations

import copy
from collections import Counter
from typing import TYPE_CHECKING, Any

from splitplus.models import PageFix
from splitplus.ui import bookstate
from splitplus.ui.pagesteps import LEFT_OUT_BY_YOU, TURNED_BY_YOU
from splitplus.ui.reviewvm import PAGE_KINDS, _in_force, _section_sig, _sub_sig

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry
    from splitplus.ui.models import Backend


def _states(e: "BookEntry") -> dict[tuple, tuple]:
    return {(f.page, f.kind): (f.rotate_degrees, f.applied, f.reason) for f in e.plan.fixes if f.kind in PAGE_KINDS}


def _signs(sections: list) -> tuple[Counter, Counter]:
    return Counter(map(_section_sig, sections)), Counter(_sub_sig(x) for s in sections for x in s.subsections)


class AsOpened:
    def __init__(self, e: "BookEntry"):
        self.generation = e.generation
        self.sections, self.suggestions = copy.deepcopy(e.plan.sections), copy.deepcopy(e.plan.suggestions)
        self.taken, self.dismissed = list(e.suggestions_taken), list(e.suggestions_dismissed)
        self.pages, self.doubts = _states(e), list(e.page_doubts)
        self.state, self.order = e.edits, e.plan.page_edits.copy()
        self.searched = e.parts_done           # the parts in this copy are what a search found

    def add_found(self, e: "BookEntry") -> None:
        """Questions and fixes of the page checks that came since: as if they had been there from the start."""
        self.searched = self.searched or e.parts_done
        known = {id(d) for d in self.doubts}
        self.doubts += [d for d in e.page_doubts if id(d) not in known]
        asked = {d.page for d in self.doubts}
        for key, now in _states(e).items():
            if key not in self.pages and key[0] not in asked and now[2] not in (TURNED_BY_YOU, LEFT_OUT_BY_YOU):
                self.pages[key] = now

    def _pages(self, e: "BookEntry") -> list[tuple]:
        now = _states(e)
        return [k for k in sorted(self.pages.keys() | now.keys(), key=lambda k: (k[0], k[1].value))
                if _in_force(k[1], self.pages.get(k)) != _in_force(k[1], now.get(k))]

    def _asked_before(self, e: "BookEntry") -> list[Any]:
        """The questions he answered. One about a page he put a rescan in place of is not asked again."""
        still = {id(d) for d in e.page_doubts}
        return [d for d in self.doubts if id(d) not in still and d.page not in e.plan.page_edits.replaced]

    def differs(self, e: "BookEntry") -> bool:
        return self.generation == e.generation and (
            _signs(self.sections) != _signs(e.plan.sections)
            or [(g.page, g.title) for g in self.suggestions] != [(g.page, g.title) for g in e.plan.suggestions]
            or bool(self._pages(e)) or bool(self._asked_before(e)))

    def put_back(self, b: "Backend", e: "BookEntry") -> None:
        """All of it back, as ONE Undo step."""
        now, keys, back = _states(e), self._pages(e), self._asked_before(e)
        b._remember_all("throwing your changes away", [(p, now.get((p, k)), k) for p, k in keys], back)
        for p, k in keys:
            was = self.pages.get((p, k))
            fix = next((f for f in e.plan.fixes if f.page == p and f.kind == k), None)
            if was is None:
                if fix is not None:
                    fix.applied = False
            elif fix is not None:
                fix.rotate_degrees, fix.applied, fix.reason = was
            else:
                e.plan.fixes.append(PageFix(p, k, was[0], was[2], was[1]))
        e.page_doubts = sorted(e.page_doubts + back, key=lambda d: d.page)
        # the kept list itself goes in (a part search may still owe it an answer, and knows it by that); a copy
        # is kept in its place, since the book is changed again after this and may be thrown back a second time
        self.searched = not any(self.sections is c for c in e.unanswered)
        e.plan.sections, e.plan.suggestions = self.sections, self.suggestions
        self.sections, self.suggestions = copy.deepcopy(self.sections), copy.deepcopy(self.suggestions)
        e.suggestions_taken, e.suggestions_dismissed = list(self.taken), list(self.dismissed)
        if e.plan.page_edits == self.order:
            bookstate.go_back(e, self.state)
        b._sel = b._sel if b._sel < len(e.plan.sections) else -1
        b._look_if_unanswered(e)
        b.left_out_as_is(e)
        b._refresh_plan()
        b.selectedSectionChanged.emit()
