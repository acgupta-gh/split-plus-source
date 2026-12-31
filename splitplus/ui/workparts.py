"""The parts of one chapter side by side, looked at and passed with one press (30 Dec 2026, his "check parts the way
chapters are checked"). A part of WorkScreen: `self` is the whole screen; the words and rows are plain maps for QML.

It comes after the starts, one chapter at a time, only while parts are saved as files. A part looked at has the tick
the chapter list knows (BookEntry.parts_seen). Every correction is one the working screen has already: from here it
is done on the marked part, and he stays on, or comes back to, the chapter he was checking.
"""
from __future__ import annotations

import statistics
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Slot

from splitplus.models import Section, SectionKind
from splitplus.subsections import partnames
from splitplus.ui import workrows as rows_
from splitplus.ui.partrows import _place
from splitplus.ui.workrows import At, k_of, of_part, order

if TYPE_CHECKING:
    from splitplus.ui.workvm import WorkScreen

SKIPPED = "*"                    # in parts_seen: he does not want this check for this book
COLS = 3
LOOK = {"key": "", "num": "", "title": "", "count": "", "cards": [], "focus": 0, "notes": [], "cutText": "", "said": "",
        "yes": "", "canBack": False}
# "unlike the other chapters" is said only where enough others agree
OTHERS, MOST, LONG, LONG_PAGES = 3, 0.7, 3.0, 8.0


# ---- what is left to look at ----------------------------------------------------------------------------------------
def in_use(vm: "WorkScreen") -> bool:
    e = vm.e
    return e is not None and not e.whole_file and bool(vm.b.settings.subsection_files) and rows_.noun(e) == "chapter"


def has_check(s: Section) -> bool:
    return s.included and s.kind == SectionKind.CHAPTER and not s.whole


def _ticked(vm: "WorkScreen", s: Section, r: dict[str, Any]) -> bool:
    x = s.subsections[r["k"]] if r["k"] >= 0 else None
    return r["place"] in vm.e.parts_seen or r["leftOut"] or x is not None and (x.by_hand or bool(x.answered))


def is_new(vm: "WorkScreen", s: Section, r: dict[str, Any]) -> bool:
    """Found when the open book was asked for its parts again (lookagain), and not looked at since."""
    return r["cuts"] and r["place"] in vm.e.parts_new and not _ticked(vm, s, r)


def left(vm: "WorkScreen") -> list[Section]:
    """The chapters whose parts he has not looked at. None while they are still being looked for."""
    e = vm.e
    if not in_use(vm) or not e.parts_done or SKIPPED in e.parts_seen:
        return []
    chapters = [(s, [r for r in rows_.part_rows(vm, s) if r["cuts"]]) for s in e.plan.sections if has_check(s)]
    with_parts = sum(1 for _s, rows in chapters if rows)
    out = []
    for s, rows in chapters:
        if rows:
            if not all(_ticked(vm, s, r) for r in rows):
                out.append(s)
        elif with_parts >= OTHERS and with_parts >= len(chapters) / 2 and _place(s.start_page, s.start_y) not in e.parts_seen:
            out.append(s)                                # no parts, where most chapters have them
    return out


def of_parts(vm: "WorkScreen", s: Section, focus: Any = None, at: int = 0) -> At:
    """The parts of this chapter side by side, the part `focus` (else number `at`) marked."""
    rows = rows_.part_rows(vm, s)
    batch = [of_part(s, r["k"]) for r in rows]
    if focus is not None:
        at = next((i for i, x in enumerate(batch) if x.obj is focus), at)
    return At("parts", s, s, s.start_page, s.start_y, title=s.title, batch=batch, focus=max(0, min(at, len(batch) - 1)))


def again(vm: "WorkScreen", at: At, s: Section | None) -> At | None:
    if s is None or not has_check(s):
        return None
    was = at.batch[at.focus] if 0 <= at.focus < len(at.batch) else None
    new = of_parts(vm, s, None, at.focus)
    if was is not None:                                  # the same part, a copy of it, or what stands in its place
        same = [i for i, x in enumerate(new.batch) if x.obj is was.obj and was.obj is not None] \
            or [i for i, x in enumerate(new.batch) if (x.page, round(x.y, 4)) == (was.page, round(was.y, 4))]
        if same:
            new.focus = same[0]
    return new


# ---- unlike the other chapters -----------------------------------------------------------------------------------------
def _kinds(vm: "WorkScreen", s: Section) -> dict[str, float]:
    """The kinds of part in a chapter and how many pages each has."""
    out: dict[str, float] = {}
    for r in rows_.part_rows(vm, s):
        x = s.subsections[r["k"]] if r["k"] >= 0 else None
        kind = partnames.key_of(x) if x is not None else ""
        if kind and r["cuts"]:
            out[kind] = out.get(kind, 0.0) + r["toPage"] - r["page"] + r["toY"] - r["fromY"]
    return out


def unlike(vm: "WorkScreen", s: Section, known: dict[int, dict[str, float]] | None = None) -> tuple[list[str], dict[str, str]]:
    """(the kinds most other chapters have and this one has not, {kind: why it is marked} for one far longer here).
    known: _kinds of every chapter, by id, when it was worked out already."""
    def kinds(x: Section) -> dict[str, float]:
        return _kinds(vm, x) if known is None else known[id(x)]
    if s.back or not s.number:
        return [], {}                                    # an appendix is not made like a chapter
    others = [k for k in (kinds(x) for x in vm.e.plan.sections if x is not s and has_check(x) and x.number and not x.back) if k]
    if len(others) < OTHERS:
        return [], {}
    mine = kinds(s)
    names = dict.fromkeys(k for o in others for k in o)
    missing = [k for k in names if k not in mine and k not in (s.none_of or ()) and sum(k in o for o in others) >= MOST * len(others)]
    long = {}
    for k, n in mine.items():
        usual = [o[k] for o in others if k in o]
        if len(usual) >= OTHERS:
            mid = statistics.median(usual)
            if n > LONG * mid and n - mid >= LONG_PAGES:
                long[k] = f"{round(n)} pages, about {max(1, round(mid))} in the other chapters"
    return missing, long


def not_cut(vm: "WorkScreen", s: Section) -> list[dict[str, Any]]:
    """Parts Split+ found in a chapter where only his own lines cut."""
    return [r for r in rows_.part_rows(vm, s) if s.hand_only and not r["cuts"] and r["k"] >= 0
            and not s.subsections[r["k"]].by_hand and s.subsections[r["k"]].cut is not False]


# ---- words ----------------------------------------------------------------------------------------------------------------
def look(vm: "WorkScreen") -> dict[str, Any]:
    e, at = vm.e, vm.at
    if e is None or at is None or at.kind != "parts":
        return dict(LOOK)
    s, rows = at.sec, rows_.part_rows(vm, at.sec)
    missing, long = unlike(vm, s)
    cards, fresh = [], []
    for r, x in zip(rows, at.batch):
        sub = x.obj
        kind = partnames.key_of(sub) if sub is not None else ""
        new = is_new(vm, s, r)
        if new:
            fresh.append(r["title"])
        cards.append({"key": rows_.key_of(e, x), "title": r["title"], "name": r["name"], "said": r["said"],
                      "pages": r["rangeText"], "count": r["countText"], "page": r["page"], "y": r["fromY"],
                      "st": "out" if r["leftOut"] else "check" if r["check"] else "seen" if _ticked(vm, s, r) else "new",
                      "tail": "not saved" if r["leftOut"] else "new" if new else "" if r["cuts"] else "bookmark only", "note": long.get(kind, "")})
    notes = []
    if not rows:
        notes.append("No parts were found here. Most other chapters have them. Press P to mark one.")
    elif missing:
        words = " and ".join([", ".join(f"“{k}”" for k in missing[:-1]), f"“{missing[-1]}”"] if len(missing) > 1 else [f"“{missing[0]}”"])
        notes.append(f"Most other chapters have {words}. This one has not. If you see one here, press P to mark it.")
    if fresh:
        notes.append(f"Found after you last looked: {', '.join(dict.fromkeys(fresh))}. {'It is' if len(fresh) == 1 else 'They are'} marked “new”.")
    found = not_cut(vm, s)
    if found:
        names = ", ".join(dict.fromkeys(r["title"] for r in found))
        notes.append(f"Only the parts you marked are cut here. Split+ also found: {names}.")
    todo = left(vm)
    more = any(x is not s for x in todo)
    whole = [x for x in e.plan.sections if has_check(x)]
    cut = sum(1 for r in rows if r["cuts"])
    n = rows_.number_of(e, s)
    return {"key": rows_.key_of(e, at), "num": n, "title": s.title or vm.b._name_of(s),
            "count": f"{cut} part{'' if cut == 1 else 's'}, {rows_.pages_text(s.start_page, s.end_page)}",
            "cards": cards, "focus": at.focus, "notes": notes,
            "cutText": "" if not found else "Cut it too" if len(found) == 1 else f"Cut these {len(found)} too",
            "said": f"{len(whole) - len(todo)} of {len(whole)} chapters looked at. Something wrong? Press the part to open it.",
            "yes": ("These parts look right" if rows else "Right, it has no parts") + (", next chapter" if more else ""),
            "canBack": vm.can_back()}


def list_rows(vm: "WorkScreen", row: Any, head: Any) -> None:
    """"Parts to look at" in the left list: its rows once no start is left to look at."""
    todo = left(vm)
    if not todo:
        return
    head("parts", "Parts to look at", len(todo), "")
    if rows_.to_look(vm.e):
        return
    for s in todo:
        rows = rows_.part_rows(vm, s)
        n, new = sum(1 for r in rows if r["cuts"]), sum(1 for r in rows if is_new(vm, s, r))
        row("parts", of_parts(vm, s), st="new", num=rows_.number_of(vm.e, s), title=vm.b._name_of(s),
            tail="no parts" if not n else f"{n} part{'' if n == 1 else 's'}" + (f", {new} new" if new else ""), pageText=str(s.start_page))


# ---- what he does ------------------------------------------------------------------------------------------------------------
class PartsCheck:
    def _next_parts(self, p: tuple | None) -> At | None:
        todo = left(self)
        if not todo:
            return None
        s = next((s for s in todo if p is not None and (s.start_page, s.start_y) > (p[1], p[2])), todo[0])
        return of_parts(self, s)

    def _yes_parts(self) -> None:
        """These parts look right: ticked, and on to the next chapter."""
        e, at = self.e, self.at
        places = [r["place"] for r in rows_.part_rows(self, at.sec)] + [_place(at.sec.start_page, at.sec.start_y)]
        with self._held():
            e.parts_seen.extend(p for p in dict.fromkeys(places) if p not in e.parts_seen)
            self.b.show_ticks()
        passed = self._passed.setdefault(e.uid, [])
        passed.append(at.copy())
        del passed[:-200]
        self.at = self._next(order(at))
        self._show(None)

    @Slot()
    def openParts(self) -> None:
        """The heading of the list, the last screen's button: the first chapter left, else the first that has parts."""
        if not self._ready() or not in_use(self):
            return
        self._drop()
        e = self.e
        if SKIPPED in e.parts_seen:
            e.parts_seen.remove(SKIPPED)
            self.b.show_ticks()
        todo = left(self) or [s for s in e.plan.sections if has_check(s) and rows_.part_rows(self, s)]
        if not todo:
            self.say("This book has no parts to look at.")
        self._show(of_parts(self, todo[0]) if todo else None)

    @Slot()
    def skipParts(self) -> None:
        """No parts check for this book. Nothing is ticked and nothing else changes."""
        if not self._ready() or self.at.kind != "parts":
            return
        if SKIPPED not in self.e.parts_seen:
            self.e.parts_seen.append(SKIPPED)
            with self._held():
                self.b.show_ticks()
        self.at = self._next(None)
        self._show(None)
        self.say("The parts of this book are not checked. “Look at the parts” brings the check back.")

    @Slot()
    def cutFound(self) -> None:
        """A chapter where only his lines cut: the parts Split+ found there are cut too. One Undo step."""
        if not self._ready() or self.at.kind != "parts" or not not_cut(self, self.at.sec) or self._waits():
            return
        b, s = self.b, self.at.sec
        name = b._name_of(s)

        def do() -> None:
            b._remember(f"cutting the parts found in “{name}”")
            s.hand_only = False
            b._refresh_plan()
            b.selectedSectionChanged.emit()
        if self._change(do):
            self.say(f"The parts found in “{name}” are cut too. Ctrl+Z undoes it.")
        self._show(None)

    def _part_to(self, x: At, page: int) -> None:
        """Ctrl+Left / Ctrl+Right on a part: it begins at the top of that page."""
        to = self._part_place(x, page, 0.0)
        if to is not None and to != (x.page, x.y):
            self._change(lambda: self.lines.on(self.e, x.sec, x.obj).move(k_of(x.sec, x.obj), *to), x)
        self._show(None)

    def _parts_card_do(self, what: str, at: At) -> None:
        """One entry of a part's menu, chosen here."""
        i = next((i for i, x in enumerate(self.at.batch) if x.obj is at.obj), -1)
        if i < 0:
            return
        self.at.focus = i
        x = self.at.batch[i]
        if what == "open":
            self.cardOpen(i)
        elif what == "rename":
            self._show(None)
            self.editBox.emit("name")
        elif what == "right":
            self._pick_part(x)
            self._show(None)
        elif what in ("endearlier", "endlater"):
            self.endStep(1 if what == "endlater" else -1)
        elif what == "before":
            self.no()
        elif what == "out":
            self.leaveOut()
        elif what == "outall":
            r = self._row_of(x)
            if r is not None and self._pick_part(x):
                self._change(lambda: self.b.partRowsVm.leaveOutNamed(r["title"], not r["leftOut"]))
            self._show(None)
        elif what == "every":
            self.b.kindWanted.emit(x.page, x.y)
