"""All parts (W) of the new screens (28 Dec 2026): each kind of part once for the whole book, and the pages it
begins on. app.workKinds in QML.

It has no rules of its own. A private PartsPlan, the brain of today's Parts plan window, is opened, told ONE thing
and closed by its own Done, so the same change made here and there gives the same book, the same rules in the
export record and one Undo step. app.partsPlan, which that window shows, is never touched.

Every press is written at once. The kind he marked is held by its key and by the places its parts begin at: a kind
that is gone is marked no more, never "the same row number", or the next key would change another kind.

What comes after the last chapter (31 Dec 2026, his book: 7 chapters and "MCQs 12") has rows of its own, under
its own head line with the one switch of that group. A row counts, and changes, only the parts it stands for:
its key begins with AFTER there, and the plan is told which chapters it is about (_Plan.only).

Nothing is read or worked out while the screen is not shown.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus import backmatter
from splitplus.export.exporter import part_left_out
from splitplus.models import Certainty, Section, SectionKind, SubSection
from splitplus.subsections import partnames
from splitplus.subsections.partnames import AFTER
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.partsplanvm import PartsPlan, _plural

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry
    from splitplus.ui.models import Backend
    from splitplus.ui.partsplanvm import _Row

ROLES = ["key", "name", "printed", "found", "foundWhy", "other", "saved", "canSave", "saveWhy", "one", "canOne", "oneWhy",
         "cut", "canCut", "cutWhy", "differs", "marked", "after", "first"]
LINE = {"id": "", "text": "", "keys": "", "on": False}
CURRENT = {"key": "", "name": "", "title": "", "differs": 0, "differText": "", "canAlign": False, "alignText": "",
           "canReview": False, "cut": True, "canCut": False}
REFUSED = {"key": "", "text": "", "why": ""}
NO_NAME = "A kind of part needs a name. Esc keeps the old one."
EXPORTING = "This book is being exported; it can be changed when that ends."
NOTHING = "Nothing was changed."
# what Done says of a change it has no words of its own for, and nothing else with it
GENERAL = re.compile(r"(These parts are used in every chapter \(\d+ kinds? of part\)|\d+ chapters? changed to whole or to parts)"
                     r"\. Ctrl\+Z puts it back\.$")
NOT_AFTER = "Nothing after the chapters is saved. The switch above saves it again."
CUT, OUT = "A line you drew always cuts", "Its chapter is left out of the export"


class _Plan(PartsPlan):
    """The Parts plan without its window."""

    def only(self, e: "BookEntry", after: bool) -> None:
        """The rows are about the chapters, or about what comes after them."""
        there = after_of(e)
        self._only = there if after else set(range(len(e.plan.sections))) - there if there else None

    def look(self, e: "BookEntry") -> None:
        """Read the book as open() does, saying nothing: also while its files are being written."""
        self._uid = e.uid
        self._read()
        self._whole = [[i, s.whole, s.whole] for i, s in enumerate(self._sections()) if s.kind == SectionKind.CHAPTER]
        self._publish()

    def find(self, key: str) -> int:
        return next((j for j, r in enumerate(self._rows) if r.key == key), -1)

    def parts(self, r: "_Row") -> list[tuple[Section, SubSection]]:
        secs = self._sections()
        return [(secs[i], x) for i in r.chapters for x in self._parts_of(secs[i], r.key)]

    def why(self, r: "_Row", s: Section, x: SubSection) -> tuple[str, bool]:
        """How this part is not as its row says, and whether that is its name. As _differ counts, but part by
        part, and with a guess of another name, which Done changes in any case."""
        if partnames.name_of(x) != r.name:
            return f"Named “{partnames.name_of(x)}” there", True
        if partnames.at_top(s, x):
            return "", False
        if x.by_hand:
            return ("" if r.cut else CUT), False
        if s.hand_only:
            return ("Only the lines you drew cut in this chapter" if r.cut else ""), False
        return ("" if bool(x.cut) == r.cut else "Cut into a file there" if x.cut else "Only a bookmark there"), False


def after_of(e: "BookEntry") -> set[int]:
    return set() if e.whole_file else partnames.after_of(e.plan.sections)


def _twin(key: str) -> str:
    """The same kind in the other of the two groups."""
    return key.removeprefix(AFTER) if key.startswith(AFTER) else AFTER + key


class WorkKinds(QObject):
    told = Signal()                         # something shown differs
    shownChanged = Signal()
    editName = Signal()                     # the keys go to the marked row's name
    showWholes = Signal()                   # "Chapters kept whole…" was chosen in a menu
    opening = Signal(str, int, float)       # a page was pressed: "part" | "chapter", page, y
    scrollTo = Signal(int)

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self.b = backend
        self._plan = _Plan(backend)
        self._model = DictListModel(ROLES, self)
        self._rows: list[dict[str, Any]] = []
        self._starts: dict[str, list[dict[str, Any]]] = {}       # kind -> where its parts begin
        self._differ: dict[str, dict[str, Any]] = {}
        self._wholes: list[dict[str, Any]] = []
        self._uid = 0
        self._mark = ""
        self._refused = dict(REFUSED)
        self._locked = self._empty = self._menu = self._saves = ""
        self._trail: dict[tuple[int, int], tuple[str, set]] = {}  # (book, state) -> the kind that change was made to
        self._shown, self._old, self._holding = False, True, 0
        self._last: Any = None
        backend.stateChanged.connect(self._follow)
        backend.settingsChanged.connect(self._follow)

    # ---- what QML reads ----------------------------------------------------------------
    def _set_shown(self, on: bool) -> None:
        if bool(on) == self._shown:
            return
        self._shown, self._old = bool(on), True
        self._refused = dict(REFUSED)
        self.shownChanged.emit()
        if on:
            self._read()

    shown = Property(bool, lambda s: s._shown, _set_shown, notify=shownChanged)
    rows = Property(QObject, lambda s: s._model, constant=True)
    count = Property(int, lambda s: len(s._rows), notify=told)
    at = Property(int, lambda s: s._index(s._mark), notify=told)
    current = Property("QVariantMap", lambda s: s._current(), notify=told)
    starts = Property(list, lambda s: s._starts.get(s._mark, []), notify=told)
    wholes = Property(list, lambda s: s._wholes, notify=told)
    locked = Property(str, lambda s: s._locked, notify=told)
    refused = Property("QVariantMap", lambda s: s._refused, notify=told)
    empty = Property(str, lambda s: s._empty, notify=told)
    afterSaves = Property(str, lambda s: s._saves, notify=told)          # "all" | "some" | "none" | "" = no such rows

    def _index(self, key: str) -> int:
        return next((i for i, r in enumerate(self._rows) if r["key"] == key), -1)

    def _row(self, key: str) -> dict[str, Any] | None:
        i = self._index(key)
        return self._rows[i] if i >= 0 else None

    def _current(self) -> dict[str, Any]:
        r = self._row(self._mark)
        if r is None:
            return dict(CURRENT)
        n = r["differs"]
        return {**CURRENT, "key": r["key"], "name": r["name"], "title": f"begins on these pages{' after the chapters' if r['after'] else ''}. Press one to open it.",
                "differs": n, "cut": r["cut"], "canCut": r["canCut"], "canAlign": n > 0 and not self._locked,
                "canReview": n > 0, **self._differ.get(r["key"], {})}

    # ---- keeping up with the book --------------------------------------------------------
    def _follow(self) -> None:
        self._old = True
        if self._shown and not self._holding:
            self._read()

    @contextmanager
    def _held(self):
        """One change of his is several signals: the book is read once, when it is all done."""
        self._holding += 1
        try:
            yield
        finally:
            self._holding -= 1

    def _why_locked(self, e: "BookEntry | None") -> str:
        if e is None or not e.has_plan:
            return "This book's chapters are not found yet."
        if not self.b._can_make_parts(e):
            return "All parts is for a book with chapters."
        return EXPORTING if e.uid == self.b._export_uid else ""

    def _read(self) -> None:
        """Every kind as the book has it now; told() when something shown differs."""
        self._old = False
        b, e = self.b, self.b._entry()
        self._locked = self._why_locked(e)
        held = {(x["page"], x["y"]) for x in self._starts.get(self._mark, [])}
        if e is None or e.uid != self._uid:
            self._mark, held, self._refused = "", set(), dict(REFUSED)
        self._uid = e.uid if e is not None else 0
        self._rows, self._starts, self._differ, self._wholes, self._empty = [], {}, {}, [], ""
        self._saves = ""
        if b._can_make_parts(e):
            plan, twice = self._plan, {}
            try:
                for after in (False, True) if after_of(e) else (False,):
                    plan.only(e, after)
                    plan.look(e)
                    if after and plan._rows:
                        self._saves = backmatter.saves(e.plan.sections)
                    for r, shown in zip(plan._rows, plan.rows.rows):
                        self._rows.append(self._one_row(e, r, shown, after))
                        twice[self._rows[-1]["key"]] = r.repeats
                    if not after:
                        self._wholes = [{"index": w[0], "title": shown["title"], "rangeText": shown["rangeText"], "whole": w[1]}
                                        for w, shown in zip(plan._whole, plan.wholeRows.rows)]
            finally:
                plan.close()
            for r in self._rows:       # "One file" is the kind's, in the whole book: said where it does something
                if r["canOne"] and not twice[r["key"]] and twice.get(_twin(r["key"])):
                    r.update(one="A file each", canOne=False, oneWhy="It comes only once in each, so there is nothing to put together.")
            if not self._rows:
                self._empty = "The parts are still being looked for. They appear here by themselves." if e.parts_running \
                    else "No parts were found in this book."
        first = not self._mark
        self._mark = self._again(self._mark, held)
        if first and not self._mark and self._rows:
            self._mark = self._rows[0]["key"]
        if self._refused["key"] and self._index(self._refused["key"]) < 0:
            self._refused = dict(REFUSED)
        self._tell()

    def _again(self, key: str, places: set) -> str:
        """The kind marked before: by its key, else the kind that holds most of its places now, else none."""
        if key and (self._index(key) >= 0 or not places):
            return key if self._index(key) >= 0 else ""
        best = max(((sum((x["page"], x["y"]) in places for x in l), k) for k, l in self._starts.items()),
                   key=lambda t: t[0], default=(0, ""))
        return best[1] if best[0] else ""

    def _tell(self) -> None:
        for r in self._rows:
            r["marked"] = r["key"] == self._mark
        self._model.set_rows([dict(r) for r in self._rows])
        now = (self._current(), self._starts.get(self._mark, []), self._wholes, self._locked, self._refused, self._empty, self._saves,
               [dict(r) for r in self._rows])
        if now != self._last:
            self._last = now
            self.told.emit()

    def _one_row(self, e: "BookEntry", r: "_Row", shown: dict[str, Any], after: bool = False) -> dict[str, Any]:
        plan, name, key = self._plan, r.name, AFTER * after + r.key
        starts, named, cuts = [], 0, 0
        for s, x in plan.parts(r):
            why, by_name = plan.why(r, s, x)
            named += by_name
            cuts += bool(why) and not by_name
            left = part_left_out(s, x)
            number = f"Ch {s.number}" if s.number else s.title or "Chapter"
            starts.append({"key": f"{x.start_page}|{x.start_y:.4f}", "page": x.start_page, "y": float(x.start_y),
                           "text": f"{number}, p. {x.start_page}",
                           "label": f"{number}, p. {x.start_page}" if s.number else f"p. {x.start_page}", "out": left or not s.included, "why": why,
                           "note": why or ("Left out of the export" if left else "" if s.included else OUT),
                           "check": x.certainty == Certainty.CHECK and s.included and not left,
                           "top": partnames.at_top(s, x)})
        self._starts[key] = starts
        n, can = len(starts), bool(shown["canLeave"])
        self._differ[key] = {"differText": shown["differText"].replace("1 chapter differ:", "1 chapter differs:") or (f"{named} named otherwise" if named else ""),
                               "alignText": "Make them all the same" if cuts else "Same name in every chapter"}
        if not can:
            saved, why = "Not cut", (f"“{name}” is only a bookmark in the chapter's own file, so there is no file to leave out. "
                                     "The row's menu cuts it into files." if not r.cut else
                                     "These chapters are one file each, so there is no file of this part to leave out.")
        elif r.out:
            saved, why = "Left out", "No files of this part. Its pages stay in the chapter's own file. Press to save them again."
        else:
            some = r.out is None or not r.cut and r.files < n
            saved = "Some" if some else "Yes"
            kept = r.files - r.outs
            why = (f"{kept} of {n} are saved as files." if kept < n else "Saved as files.") \
                + f" Press to leave every “{name}” out of the export."
        if after and all(x["note"] == OUT for x in starts):
            saved, why, can = "No", NOT_AFTER, False
        return {"key": key, "after": after, "first": after and not any(x["after"] for x in self._rows), "name": name, "printed": partnames.SAID.get(w, w) if (w := r.key.partition("|")[2]) else "",
                "found": str(n), "foundWhy": "After the last chapter" if after else f"In {_plural(len(r.chapters), 'chapter')}",
                "other": f"{named} named otherwise" if named else f"{cuts} cut otherwise" if cuts else "",
                "saved": saved, "canSave": can and not self._locked, "saveWhy": self._locked or why,
                "one": "One file" if r.one else "A file each", "canOne": bool(shown["canOne"]) and not self._locked,
                "oneWhy": self._locked or shown["oneText"].replace("Tick to", "Press to") + ".",
                "cut": r.cut, "canCut": bool(shown["canCut"]) and not self._locked,
                "cutWhy": self._locked or ("" if shown["canCut"] else "Every one begins with its chapter, so there is nothing to cut."),
                "differs": named + cuts, "marked": False}

    # ---- the marked row --------------------------------------------------------------------
    @Slot(str)
    def setMark(self, key: str) -> None:
        i = self._index(key)
        if i >= 0 and key != self._mark:
            self._mark = key
            self._tell()
            self.scrollTo.emit(i)

    @Slot(int)
    def step(self, by: int) -> None:
        if self._rows:
            i = self._index(self._mark)
            self.setMark(self._rows[max(0, min(len(self._rows) - 1, i + by if i >= 0 else 0))]["key"])

    @Slot(int, float)
    def openAt(self, page: int, y: float) -> None:
        """Mark the kind of the part at this place: the last one that begins at or before it, in its chapter."""
        if not self._shown or self._old:
            self._read()
        e, best = self.b._entry(), (0, -1.0, "")
        s = next((s for s in e.plan.sections if s.kind == SectionKind.CHAPTER and (s.start_page, s.start_y) <= (page, y + 1e-4)
                  and page <= s.end_page), None) if self._rows else None
        for k, starts in self._starts.items() if s is not None else ():
            for x in starts:
                if (s.start_page, s.start_y - 1e-4) <= (x["page"], x["y"]) <= (page, y + 1e-4):
                    best = max(best, (x["page"], x["y"], k))
        if best[2]:
            self.setMark(best[2])

    # ---- one change = the Parts plan's own Done, once ----------------------------------------
    def _refuses(self) -> str:
        """Why nothing can be changed now; said, never passed over."""
        if self._old:
            self._read()
        if self._locked:
            self.b.message.emit(self._locked)
        return self._locked

    def _one(self, key: str, change: Callable[[_Plan, int], None], words: Callable[[], str] | None = None) -> bool:
        """Open the plan, change one thing of the row `key` ("" = none of them), Done. True = the book changed, and
        then there is one Undo step more; otherwise there is none. words: the exact notice, said after the plan's
        general one, and only when that was all there was to say."""
        b, e = self.b, self.b._entry()
        if self._refuses():
            return False
        plan, heard = self._plan, []
        moves, places = e.moves, {(x["page"], x["y"]) for x in self._starts.get(key, [])}
        with self._held():
            plan.only(e, key.startswith(AFTER))
            plan.open()
            j = plan.find(key.removeprefix(AFTER)) if key else 0
            if not plan.isOpen or j < 0:
                plan.close()
                return False
            change(plan, j)
            if not plan.dirty:
                plan.close()
                return False
            b.message.connect(heard.append)
            try:
                plan.done()
            finally:
                b.message.disconnect(heard.append)
                plan.close()
            did = e.moves != moves
            if did and b._undo[e.uid][-1][0] == e.plan.sections:       # an Undo step that would do nothing
                b._forget_last()
                b._refresh_plan()
                did, words, heard = False, lambda: NOTHING, heard[:1]
        if did:
            self._trail[(e.uid, e.edits)] = (key, places)
        self._refused = dict(REFUSED)
        self._read()
        if words is not None and len(heard) == 1 and (not did or GENERAL.match(heard[0])):
            b.message.emit(words())
        return did

    @Slot(str, str, result=str)
    def rename(self, key: str, text: str) -> str:
        """One name for the kind in every chapter. "" = done, or the name it has; else why not."""
        r = self._row(key)
        name = partnames.typed(text)[:80]
        if r is None or name == r["name"]:
            self._forget_refused()
            return ""
        why = NO_NAME if not name else self._refuses()
        if why:
            self._refused = {"key": key, "text": text, "why": why}
            self._tell()
            return why
        old = r["name"]

        def change(plan: _Plan, j: int) -> None:
            plan.setName(j, name)
            if all(x.by_hand for _s, x in plan.parts(plan._rows[j])):      # else nothing would follow: all are his
                plan.setUseHere(j, True)

        def words() -> str:
            now = self._row(self._again(key, set())) or r
            if not now["differs"] or now["name"] != name:
                return f"Every “{old}” part{self._where(key)} is now called “{name}”. Ctrl+Z undoes it."
            return (f"“{old}” is now called “{name}”, but {_plural(now['differs'], 'part')} you named or drew stayed as "
                    f"{'it was' if now['differs'] == 1 else 'they were'}. “{self._differ[now['key']]['alignText']}” changes "
                    "those too. Ctrl+Z undoes it.")
        self._one(key, change, words)
        return ""

    def _where(self, key: str) -> str:
        """Said only of a kind that stands in the chapters and after them: which of the two was changed."""
        return "" if self._index(_twin(key)) < 0 else " after the chapters" if key.startswith(AFTER) else " in the chapters"

    @Slot()
    def saveAfter(self) -> None:
        """The switch of "After the chapters": all of it is saved, or none of it. The same one as in the table."""
        b, e = self.b, self.b._entry()
        if self._refuses() or e is None:
            return
        moves, places = e.moves, {(x["page"], x["y"]) for x in self._starts.get(self._mark, [])}
        with self._held():
            b.toggleAfter()
        if e.moves != moves:
            self._trail[(e.uid, e.edits)] = (self._mark, places)
        self._read()

    def _forget_refused(self) -> None:
        if self._refused["key"]:
            self._refused = dict(REFUSED)
            self._tell()

    @Slot()
    def drop(self) -> None:
        """Esc in a name that was refused: the old one again."""
        self._forget_refused()

    @Slot(str, result=str)
    def nameHint(self, text: str) -> str:
        return self._plan.nameHint(text)

    @Slot(str, result=list)
    def nameChoices(self, text: str) -> list:
        return self._plan.nameChoices(text)

    def _may(self, key: str, can: str, why: str) -> dict[str, Any] | None:
        r = self._row(key)
        if r is None or self._refuses():
            return None
        if not r[can]:
            self.b.message.emit(r[why])
            return None
        return r

    @Slot(str)
    def toggleSaved(self, key: str) -> None:
        r = self._may(key, "canSave", "saveWhy")
        if r is not None:
            self._one(key, lambda plan, j: plan.setOut(j, r["saved"] != "Left out"))

    @Slot(str)
    def toggleOne(self, key: str) -> None:
        r = self._may(key, "canOne", "oneWhy")
        if r is not None:
            self._one(key, lambda plan, j: plan.setOne(j, r["one"] != "One file"))

    @Slot(str)
    def toggleCut(self, key: str) -> None:
        r = self._may(key, "canCut", "cutWhy")
        if r is None:
            return
        on = not r["cut"]

        def change(plan: _Plan, j: int) -> None:
            plan.setCut(j, on)
            if all(x.by_hand or s.hand_only for s, x in plan.parts(plan._rows[j]) if not partnames.at_top(s, x)):
                plan.setUseHere(j, True)             # all are lines he drew: else nothing would follow

        def words() -> str:
            now = self._row(self._again(key, set())) or r
            what = "is cut into files of its own" if on else "is only a bookmark now: its pages stay in the part before it"
            if now["cut"] == on and now["differs"]:
                return (f"“{r['name']}” {what}, but {_plural(now['differs'], 'part')} stayed as "
                        f"{'it was' if now['differs'] == 1 else 'they were'}. “{self._differ[now['key']]['alignText']}” "
                        "changes those too. Ctrl+Z undoes it.")
            return f"Every “{r['name']}”{self._where(key)} {what}. Ctrl+Z undoes it."
        self._one(key, change, words)

    @Slot(str)
    def align(self, key: str) -> None:
        """"Same name in every chapter": the parts that are not as the row says follow it, his own lines too."""
        r = self._row(key)
        if r is None or not r["differs"] or self._refuses():
            return
        named = self._differ[key]["alignText"].startswith("Same name")

        def change(plan: _Plan, j: int) -> None:
            plan.setUseHere(j, True)
            row = plan._rows[j]
            if not row.use_here:                     # only guesses of another name: Done sees to those
                row.use_here = True
        self._one(key, change, lambda: f"Every “{r['name']}” " + ("has that name" if named else "is the same")
                  + (" after the chapters" if key.startswith(AFTER) else " in every chapter") + " now. Ctrl+Z undoes it.")

    @Slot(int, bool)
    def setWhole(self, index: int, on: bool) -> None:
        """Keep one chapter whole, no parts, or let it have parts again."""
        w = next((w for w in self._wholes if w["index"] == index), None)
        if w is None or w["whole"] == bool(on) or self._refuses():
            return
        self._one("", lambda plan, _j: plan.setWhole(next((n for n, x in enumerate(plan._whole) if x[0] == index), -1), on),
                  lambda: f"“{w['title']}” " + ("is kept whole, no parts." if on else "can have parts again.") + " Ctrl+Z undoes it.")

    # ---- to the single view ------------------------------------------------------------------
    @Slot(str)
    def openStart(self, key: str) -> None:
        x = next((x for l in (self._starts.get(self._mark, []), *self._starts.values()) for x in l if x["key"] == key), None)
        if x is not None:
            self.opening.emit("chapter" if x["top"] else "part", x["page"], x["y"])

    @Slot(str)
    def openFirstOther(self, key: str) -> None:
        x = next((x for x in self._starts.get(key, []) if x["why"]), None)
        if x is not None:
            self.opening.emit("chapter" if x["top"] else "part", x["page"], x["y"])

    # ---- the menu ------------------------------------------------------------------------------
    @Slot(str, result=list)
    def menu(self, key: str) -> list:
        """The entries for a kind, or for one of the pages shown (its place)."""
        start = next((x for x in self._starts.get(self._mark, []) if x["key"] == key), None)
        self._menu = key = self._mark if start is not None or not key else key
        r = self._row(key)
        if r is None:
            return []

        def entry(what: str, text: str, keys: str = "", on: Any = True) -> dict[str, Any]:
            return {"id": what, "text": text, "keys": keys, "on": bool(on)}
        name, free, uid = r["name"], not self._locked, self._uid
        head = [entry("open|" + start["key"], "Open it with the pages around it"), LINE] if start is not None else []
        return head + [
            entry("rename", "Rename", "F2", free),
            entry("out", f"Put every “{name}” back" if r["saved"] == "Left out" else f"Leave out every “{name}”", "L", r["canSave"]),
            entry("cut", "Only a bookmark, no files" if r["cut"] else "Cut into files", on=r["canCut"]),
            entry("one", "A file each" if r["one"] == "One file" else "Both in one file", on=r["canOne"]), LINE,
            entry("align", self._differ[key]["alignText"], on=r["differs"] and free),
            entry("other", "Open the first that differs", on=r["differs"]), LINE,
            entry("only", "Export only this kind…", on=r["cut"] and r["saved"] != "Left out"),
            entry("wholes", "Chapters kept whole…", on=self._wholes), LINE,
            entry("undo", "Undo", "Ctrl+Z", self.b._undo.get(uid)), entry("redo", "Redo", "Ctrl+Y", self.b._redo.get(uid))]

    @Slot(str)
    def menuDo(self, what: str) -> None:
        """One entry of the last menu, on the kind it was asked for."""
        key = self._menu
        if what in ("undo", "redo"):
            return self.undo() if what == "undo" else self.redo()
        if what == "wholes":
            return self.showWholes.emit()
        if what.startswith("open|"):
            return self.openStart(what[5:])
        r = self._row(key)
        if r is None:
            return None
        self.setMark(key)
        if what == "rename":
            return self.editName.emit()
        if what == "only":
            after, name = key.startswith(partnames.AFTER), r["name"]
            return self.b.exportVm.openOnly("kind", lambda x: x.after == after and x.name.casefold() == name.casefold())
        do = {"out": self.toggleSaved, "cut": self.toggleCut, "one": self.toggleOne, "align": self.align,
              "other": self.openFirstOther}.get(what)
        return do(key) if do is not None else None

    # ---- back ------------------------------------------------------------------------------------
    @Slot()
    def undo(self) -> None:
        self._back("undo")

    @Slot()
    def redo(self) -> None:
        self._back("redo")

    def _back(self, way: str) -> None:
        """The window's one Undo; the kind that change was made to is marked."""
        b, e = self.b, self.b._entry()
        if self._refuses() or e is None:
            return
        if not (b._undo if way == "undo" else b._redo).get(e.uid):
            b.message.emit(f"Nothing to {way}")
            return
        moves, left = e.moves, e.edits
        with self._held():
            b.undoEdit() if way == "undo" else b.redoEdit()
        if e.moves == moves:
            return
        self._refused = dict(REFUSED)
        self._read()
        key, places = self._trail.get((e.uid, left if way == "undo" else e.edits), ("", set()))
        to = self._again(key, places) if key else ""
        if to:
            self.setMark(to)

    def shutdown(self) -> None:
        """(No timer and no lane of its own.)"""
        self._shown = False


__all__ = ["WorkKinds"]
