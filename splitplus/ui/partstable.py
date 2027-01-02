"""Every part of the book in one table (31 Dec 2026, his yes to docs/redesign/designs/e.md): app.partsTable in QML.
Chapters down the side, kinds of part across the top, and where they meet the page the part begins on; what most
other chapters have and this one has not is a yellow square.

A square of a missing part leads to "where does it begin": only the pages it can be on, one press on its heading,
Enter. The name is known already, and the next missing part comes by itself.

It holds only what is marked and a place shown and not kept. Every change goes through the Backend's own slots, the
part panel (partRowsVm), Review's line editor (Lines) or All parts (a WorkKinds of its own), so a book is changed
by the same code here and on the other screens, one Undo step each. Nothing is worked out while it is not shown.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.log import get_logger
from splitplus.models import Section, SectionKind, SubSection
from splitplus.subsections import cutline, partnames
from splitplus.subsections.partnames import AFTER
from splitplus.ui import workparts, workrows as rows_
from splitplus.ui.partrows import TOO_NEAR, TOP, _place
from splitplus.ui.partsvm import FIRST_HERE
from splitplus.ui.workkinds import EXPORTING, WorkKinds, after_of
from splitplus.ui.workrows import holder, index_of
from splitplus.ui.workvm import Lines

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry
    from splitplus.ui.models import Backend

log = get_logger(__name__)
SHOWN = 3                                # pages side by side where a missing part is looked for
TAKEN = "Another part begins there already."
LINE = {"id": "", "text": "", "keys": "", "on": False}
SIDE = {"what": "", "title": "", "text": "", "why": "", "page": 0, "y": 0.0, "name": "", "st": "", "canMove": False, "moveWhy": "",
        "canDrop": False, "missing": False, "none": False, "whole": False, "canWhole": False, "canLook": False, "out": False,
        "kind": "", "key": "", "count": "", "row": {}}
GAP = {"on": False, "title": "", "text": "", "pages": [], "before": False, "after": False, "say": "", "marked": False,
       "name": "", "moving": False, "yes": "", "canNone": False}


@dataclass
class Pick:
    """What is marked: a square, a chapter (col None) or a kind (chapter None)."""
    chapter: tuple[int, float] | None = None     # where the chapter begins
    col: str | None = None
    n: int = 0                                   # which of the parts in the square, where there are two


@dataclass
class Gap:
    """Where a part begins, being looked for. sub: a part that is there and is moved."""
    chapter: tuple[int, float]
    col: str
    at: int = 0                                  # the first page shown
    mark: tuple[int, float] | None = None        # the place shown, not kept
    moves: tuple[int, float] | None = None       # ... of a part that begins here now


class PartsTable(QObject):
    told = Signal()
    shownChanged = Signal()
    editName = Signal()                          # the keys go to the name box
    scrollTo = Signal(int, int)                  # row, column
    opening = Signal(str, int, float)            # "part" | "chapter" | "parts" | "new": on the working screen, at this place
    going = Signal(str)                          # another place: "work" | "badPages" | "kindPages"

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self.b = backend
        self.e: "BookEntry | None" = None
        self.at = None                           # (the rows are made by the working screen's own functions)
        self.kinds = WorkKinds(backend)          # All parts, for what is done to a kind in the whole book
        self.lines = Lines(backend)
        self.pick, self.gap = Pick(), None
        self._cols: list[str] = []
        self._chapters: list[Section] = []
        self._cells: dict[tuple[int, str], dict[str, Any]] = {}      # (row, column) -> its parts and how it stands
        self._todo: list[tuple[int, str]] = []
        self._left: list[Section] = []
        self._shows: dict[str, Any] = {}
        self._uid, self._locked, self._did = 0, "", ""
        self._trail: dict[tuple[int, int, str], tuple[Pick, bool]] = {}
        self._menu: tuple[str, Any] = ("", None)
        self._shown, self._old, self._holding = False, True, 0
        backend.stateChanged.connect(self._follow)
        backend.ticksChanged.connect(self._follow)
        backend.settingsChanged.connect(self._follow)

    # ---- what QML reads ---------------------------------------------------------------------------------
    def _set_shown(self, on: bool) -> None:
        if bool(on) == self._shown:
            return
        self._shown, self._old = bool(on), True
        self.kinds.shown = bool(on)
        if not on:
            self.gap = None
        self.shownChanged.emit()
        if on:
            self._read()

    def _get(self, name: str, empty: Any) -> Any:
        return self._shows.get(name, empty)

    shown = Property(bool, lambda s: s._shown, _set_shown, notify=shownChanged)
    cols = Property(list, lambda s: s._get("cols", []), notify=told)
    rows = Property(list, lambda s: s._get("rows", []), notify=told)
    markR = Property(int, lambda s: s._get("r", -1), notify=told)            # -1 = a kind is marked
    markC = Property(int, lambda s: s._get("c", -1), notify=told)            # -1 = a chapter is
    side = Property("QVariantMap", lambda s: s._get("side", SIDE), notify=told)
    gapView = Property("QVariantMap", lambda s: s._get("gap", GAP), notify=told)
    said = Property(str, lambda s: s._get("said", ""), notify=told)
    count = Property(str, lambda s: s._get("count", ""), notify=told)
    main = Property("QVariantMap", lambda s: s._get("main", {"text": "", "what": ""}), notify=told)
    todoCount = Property(int, lambda s: len(s._todo), notify=told)
    locked = Property(str, lambda s: s._locked, notify=told)
    empty = Property(str, lambda s: s._get("empty", ""), notify=told)
    afterSaves = Property(str, lambda s: s.kinds._saves, notify=told)
    allKinds = Property(QObject, lambda s: s.kinds, constant=True)

    # ---- keeping up with the book --------------------------------------------------------------------------
    def _follow(self) -> None:
        self._old = True
        if self._shown and not self._holding:
            self._read()

    @contextmanager
    def _held(self):
        self._holding += 1
        try:
            yield
        finally:
            self._holding -= 1
            self._old = True

    def _read(self) -> None:
        b, e, self._old = self.b, self.b._entry(), False
        self.e = e
        if e is None or e.uid != self._uid:
            self.pick, self.gap, self._did = Pick(), None, ""
        self._uid = e.uid if e is not None else 0
        self._cols, self._chapters, self._cells, self._todo, self._left = [], [], {}, [], []
        self._locked = "This book's chapters are not found yet." if e is None or not e.has_plan \
            else "This is for a book with chapters." if not b._can_make_parts(e) or rows_.noun(e) != "chapter" \
            else EXPORTING if e.uid == b._export_uid else ""
        if e is not None and b._can_make_parts(e) and rows_.noun(e) == "chapter":
            self._lay_out(e)
            self._again()
        else:
            self.gap = None
        self._tell()

    def _lay_out(self, e: "BookEntry") -> None:
        """The chapters, the kinds, and what stands where they meet."""
        plan, after = e.plan, after_of(e)
        split = partnames.alike(plan.sections)
        self._chapters = [s for s in plan.sections if s.kind == SectionKind.CHAPTER]
        self._after = {id(plan.sections[i]) for i in after}
        there: list[dict[str, list[dict[str, Any]]]] = []
        for s in self._chapters:
            cells: dict[str, list[dict[str, Any]]] = {}
            for r in rows_.part_rows(self, s):
                x = s.subsections[r["k"]] if r["k"] >= 0 else None
                cells.setdefault(partnames.row_key(x, split) if x is not None else "", []).append(r)
            there.append(cells)
        self._cols = _in_order(there, [id(s) in self._after for s in self._chapters])
        asks = workparts.in_use(self) and not self._searching()   # (what is still looked for is no question yet)
        known = {id(s): workparts._kinds(self, s) for s in self._chapters} if asks else {}
        for i, (s, cells) in enumerate(zip(self._chapters, there)):
            kinds = {partnames.kind_of_row(k) for k in cells}
            missing: set[str] = set()
            if asks and workparts.has_check(s) and any(cells):       # (a chapter with no parts at all is asked about once)
                missing = {self._col_of(k) for k in workparts.unlike(self, s, known)[0] if k not in kinds}
            for k in self._cols:
                rs = cells.get(k, [])
                doubt = asks and s.included and any(r["check"] for r in rs)
                no = not rs and partnames.kind_of_row(k) in (s.none_of or ())
                st = "check" if doubt else "none" if k in missing else "not" if no else "" if not rs \
                    else "off" if not s.included or all(r["leftOut"] or not r["cuts"] for r in rs) else "ok"
                self._cells[i, k] = {"rows": rs, "st": st}
                if st in ("check", "none"):
                    self._todo.append((i, k))
        self._left = workparts.left(self)

    def _searching(self) -> bool:
        return not self.e.parts_done or self.e.parts_running

    def _col_of(self, kind: str) -> str:
        """The column of a kind (the first of them, where its headings have a column each)."""
        return next((k for k in self._cols if partnames.kind_of_row(k) == kind), kind)

    def _again(self) -> None:
        """What was marked, in the book as it is now."""
        p, g = self.pick, self.gap
        if p.chapter is not None and self._row_at(p.chapter) < 0:
            s = holder(self.e.plan, *p.chapter)
            p.chapter = (s.start_page, s.start_y) if s is not None and s in self._chapters else None
            p.col = p.col if p.chapter is not None else None
        if p.col is not None and p.col not in self._cols:
            p.col = None
        if p.chapter is None and p.col is None and self._chapters:
            self.pick = p = Pick((self._chapters[0].start_page, self._chapters[0].start_y))
        if p.chapter is not None and p.col is not None:
            p.n = max(0, min(p.n, len(self._cell()["rows"]) - 1))
        if g is not None:                        # its chapter or its question is gone: back to the table
            i = self._row_at(g.chapter)
            cell = self._cells.get((i, g.col))
            if self._locked or cell is None or (self._part_of(cell, g.moves) is None if g.moves else bool(cell["rows"])):
                self.gap = None

    def _row_at(self, place: tuple[int, float] | None) -> int:
        if place is None:
            return -1
        return next((i for i, s in enumerate(self._chapters) if s.start_page == place[0] and abs(s.start_y - place[1]) < partnames.TOP_SAME), -1)

    def _cell(self) -> dict[str, Any]:
        return self._cells.get((self._row_at(self.pick.chapter), self.pick.col or ""), {"rows": [], "st": ""})

    @staticmethod
    def _part_of(cell: dict[str, Any], at: tuple[int, float]) -> dict[str, Any] | None:
        return next((r for r in cell["rows"] if r["page"] == at[0] and abs(r["fromY"] - at[1]) < 1e-6), None)

    def _picked(self) -> tuple[Section | None, dict[str, Any] | None]:
        """The chapter marked, and the part marked in it."""
        i = self._row_at(self.pick.chapter)
        if i < 0:
            return None, None
        rs = self._cell()["rows"] if self.pick.col is not None else []
        return self._chapters[i], rs[self.pick.n] if rs else None

    # ---- what is shown ----------------------------------------------------------------------------------------
    def _name(self, col: str) -> str:
        """A kind as the book calls it now."""
        if not col:
            return self._no_name
        r = self.kinds._row(col) or self.kinds._row(AFTER + col)
        return r["name"] if r is not None else partnames.kind_of_row(col)

    @property
    def _no_name(self) -> str:
        tops = all(r["k"] == TOP or r["top"] for (_i, k), c in self._cells.items() if not k for r in c["rows"])
        return "First pages" if tops else "No name"

    def _chapter_words(self, s: Section) -> str:
        n = rows_.number_of(self.e, s)
        return f"chapter {n}" if n else f"“{self.b._name_of(s)}”"

    def _tell(self) -> None:
        if self.kinds._old:
            self.kinds._read()
        e, now = self.e, {}
        if self._chapters and self._cols:
            now["cols"] = [{"key": k, "text": self._name(k)} for k in self._cols]
            now["rows"] = [self._show_row(i, s) for i, s in enumerate(self._chapters)]
        elif self._locked in ("", EXPORTING) and e is not None:
            now["empty"] = "The parts are still being looked for. They appear here by themselves." if e.parts_running \
                else "No parts were found in this book. Press P in a chapter to mark one."
        now["r"] = self._row_at(self.pick.chapter)
        now["c"] = self._cols.index(self.pick.col) if self.pick.col in self._cols else -1
        now["side"], now["gap"], now["main"] = self._side(), self._gap_view(), self._main()
        now["said"], now["count"] = self._words()
        now["locked"], now["todo"], now["saves"] = self._locked, len(self._todo), self.kinds._saves
        if now != self._shows:
            self._shows = now
            self.told.emit()

    def _show_row(self, i: int, s: Section) -> dict[str, Any]:
        cells, after = [], id(s) in self._after
        for k in self._cols:
            c = self._cells[i, k]
            cells.append({"st": c["st"], "text": "not found" if c["st"] == "none" else "–" if c["st"] == "not"
                          else ", ".join(str(r["page"]) for r in c["rows"])})
        has = any(c["text"] and c["st"] not in ("none", "not") for c in cells)
        note = "" if has else "Saved whole, no parts" if s.whole else "" if not s.included else "No parts found"
        asked = workparts.in_use(self) and workparts.has_check(s) and not self._searching() and has
        return {"num": rows_.number_of(self.e, s), "title": self.b._name_of(s), "cells": cells, "after": after,
                "first": after and (i == 0 or id(self._chapters[i - 1]) not in self._after), "off": not s.included,
                "note": note, "ask": not has and s in self._left,
                "tick": "" if not asked and s not in self._left else "new" if s in self._left else "seen"}

    def _words(self) -> tuple[str, str]:
        n, m = len(self._left), sum(1 for i, k in self._todo if self._cells[i, k]["st"] == "none")
        d = len(self._todo) - m
        if self._locked or not self._cols:
            return self._locked, ""
        if not workparts.in_use(self):
            return "The page each part begins on. No files are made of them: “Parts as files” is off in the Output settings.", ""
        if self._searching():
            return "The parts are still being looked for. More may appear here by themselves.", ""
        said = "The page each part begins on. " + (f"{n} chapter{'' if n == 1 else 's'} to look at" if n else "Every chapter is looked at")
        t = len(self._todo)
        said += f"; {t} yellow square{' needs' if t == 1 else 's need'} you." if t else "."
        return said, ", ".join(x for x in (f"{m} not found" if m else "", f"{d} in doubt" if d else "") if x) + ("." if t else "")

    def _main(self) -> dict[str, str]:
        """What Enter does: the one filled button."""
        if self._locked or not self._cols:
            return {"text": "", "what": ""}
        st = self._cell()["st"] if self.pick.chapter is not None and self.pick.col is not None else ""
        if st == "check":
            return {"text": "Yes, it is right", "what": "yes"}
        if st == "none":
            return {"text": "Show me where it can be", "what": "find"}
        if self._todo:
            return {"text": f"Take me through the {len(self._todo)}" if len(self._todo) > 1 else "Take me to it", "what": "next"}
        if self._left:
            n = rows_.number_of(self.e, self._left[0])
            return {"text": f"Look at chapter {n}" if n else "Look at the next chapter", "what": "look"}
        return {"text": "Go back" if self._searching() else "The parts are done: go back", "what": "work"}

    def _side(self) -> dict[str, Any]:
        s, r = self._picked()
        out = dict(SIDE)
        if s is None:
            k = self.pick.col
            if k is None:
                return out
            found = sum(1 for i, _s in enumerate(self._chapters) if self._cells[i, k]["rows"])
            row = self.kinds._row(k) or self.kinds._row(AFTER + k) or {}
            return out | {"row": {x: row[x] for x in ("saved", "canSave", "saveWhy", "one", "canOne", "oneWhy", "differs", "other") if x in row},
                          "what": "kind", "title": self._name(k), "name": self._name(k), "kind": k,
                          "count": f"In {found} of {len(self._chapters)} chapters."}
        title = (rows_.number_of(self.e, s) + " " if rows_.number_of(self.e, s) else "") + self.b._name_of(s)
        if self.pick.col is None:
            n = sum(len(self._cells[self._row_at(self.pick.chapter), k]["rows"]) for k in self._cols)
            return out | {"what": "chapter", "title": title, "whole": s.whole, "canWhole": not self._locked,
                          "canLook": n > 0 and workparts.in_use(self) and workparts.has_check(s),
                          "text": "Its file is not saved." if not s.included else "Saved as one file, with no files of its parts." if s.whole
                          else f"{n} part{'' if n == 1 else 's'}, {rows_.pages_text(s.start_page, s.end_page)}.",
                          "page": s.start_page, "y": s.start_y}
        k, c = self.pick.col, self._cell()
        out |= {"what": "part", "title": self._name(k), "text": title, "kind": k, "st": c["st"]}
        if r is None:
            out["missing"], out["none"] = not s.whole and not self._locked, c["st"] == "none"
            out["why"] = "Not found here, but most other chapters have it." if c["st"] == "none" else \
                "You said this chapter has none." if c["st"] == "not" else "This chapter is saved whole." if s.whole else "None was found in this chapter."
            return out
        x = s.subsections[r["k"]] if r["k"] >= 0 else None
        top = r["top"] or x is None or partnames.at_top(s, x)
        many = len(c["rows"])
        return out | {"key": f"{self._uid}|{r['place']}", "page": r["page"], "y": r["fromY"], "name": r["name"], "out": r["leftOut"],
                      "title": r["title"] if k else self._name(k), "canMove": not top and not self._locked,
                      "moveWhy": "It begins with its chapter." if top else "", "canDrop": not self._locked and not top,
                      "count": f"{self.pick.n + 1} of {many} in this chapter. Press the square again for the next one." if many > 1 else "",
                      "why": (x.why if x is not None and x.why else "Look at where it begins.") if c["st"] == "check" and r["check"] else
                      "It has no file of its own." if r["leftOut"] else "Only a bookmark, no file." if not r["cuts"]
                      else "It begins with its chapter, so it moves with it." if top else ""}

    # ---- moving about -------------------------------------------------------------------------------------------
    def _ready(self) -> bool:
        if self._shown and self._old:
            self._read()
        return self._shown and bool(self._chapters)

    def _mark(self, r: int, c: int, n: int = 0) -> None:
        self.pick = Pick((self._chapters[r].start_page, self._chapters[r].start_y) if r >= 0 else None, self._cols[c] if c >= 0 else None, n)
        if r < 0 and c >= 0 and self._cols[c]:
            key = self._cols[c]
            self.kinds.setMark(key if self.kinds._row(key) is not None else AFTER + key)

    @Slot(int, int)
    def press(self, r: int, c: int) -> None:
        """A press on a square, a chapter (c = -1) or a kind (r = -1). A yellow "not found" shows its pages at once."""
        if not self._ready() or not (-1 <= r < len(self._chapters) and -1 <= c < len(self._cols)) or r == c == -1:
            return
        same = (r, c) == (self._get("r", -1), self._get("c", -1))
        many = len(self._cell()["rows"]) if same and r >= 0 <= c else 0
        self._mark(r, c, (self.pick.n + 1) % many if many > 1 else 0)
        if r >= 0 <= c and self._cell()["st"] == "none" and not self._locked:
            return self._find()
        self._tell()

    @Slot(int, int)
    def step(self, dr: int, dc: int) -> None:
        """The arrows. The kinds' names are above the first chapter, the chapters' names left of the first kind."""
        if not self._ready() or not self._cols:
            return
        r = max(-1, min(len(self._chapters) - 1, self._get("r", -1) + dr))
        c = max(-1, min(len(self._cols) - 1, self._get("c", -1) + dc))
        if r == c == -1:
            r, c = (0, -1) if dr >= 0 and dc else (-1, 0)
        self._mark(r, c)
        self._tell()
        self.scrollTo.emit(r, c)

    @Slot(int, float)
    def openAt(self, page: int, y: float) -> None:
        """Mark the part at this place, else its chapter."""
        self._did = ""
        if not self._ready():
            return
        s, best = holder(self.e.plan, page, y), (0, -1.0, "", 0)
        i = next((i for i, x in enumerate(self._chapters) if x is s), -1)
        for k in self._cols if i >= 0 else ():
            for n, r in enumerate(self._cells[i, k]["rows"]):
                if (r["page"], r["fromY"]) <= (page, y + 1e-4):
                    best = max(best, (r["page"], r["fromY"], k, n))
        if i >= 0:
            self._mark(i, self._cols.index(best[2]) if best[0] else -1, best[3])
            self._tell()
            self.scrollTo.emit(i, self._get("c", -1))

    @Slot(int, float)
    def openKind(self, page: int, y: float) -> None:
        """The column of the part at this place, for its name in every chapter ("Rename ... in every chapter")."""
        self.openAt(page, y)
        c = self._get("c", -1)
        if c >= 0:
            self._mark(-1, c)
            self._tell()
            self.scrollTo.emit(-1, c)
            self.editName.emit()

    @Slot(result="QVariantMap")
    def here(self) -> dict[str, Any]:
        """Where he stands, for the place that is opened next."""
        s, r = self._picked()
        if s is None:
            k = self.pick.col or ""
            key = k if self.kinds._row(k) is not None else AFTER + k
            first = next((r for i, _s in enumerate(self._chapters) for r in self._cells.get((i, k), {"rows": []})["rows"]), None)
            return {"what": "kind", "kind": key, "page": first["page"] if first else 0, "y": first["fromY"] if first else 0.0}
        page, y = (r["page"], r["fromY"]) if r is not None else (s.start_page, s.start_y)
        return {"what": "", "kind": "part" if r is not None and not self._side()["moveWhy"] else "chapter", "page": page, "y": y}

    # ---- one change --------------------------------------------------------------------------------------------------
    def _change(self, fn, gap: bool = False) -> bool:
        """Do one edit about what is marked; True when the book was changed. gap: Undo opens its question again."""
        e, pick = self.e, Pick(self.pick.chapter, self.pick.col, self.pick.n)
        moves = e.moves
        with self._held():
            fn()
        if e.moves == moves:
            return False
        self._trail[(e.uid, e.edits, "undo")], self._trail[(e.uid, e.edits, "redo")] = (pick, gap), (pick, False)
        return True

    def _waits(self) -> bool:
        if self._locked:
            self.b.message.emit(self._locked)
        return bool(self._locked)

    def _done(self) -> None:
        self._read()

    def _select(self, s: Section) -> None:
        i = index_of(self.e.plan, s)
        if i >= 0 and self.b._sel != i:
            self.b.selectSection(i)

    def _in_front(self, s: Section, r: dict[str, Any]) -> bool:
        """The part's own panel has it: its actions are used here."""
        v = self.b.partRowsVm
        with self._held():
            v.select(index_of(self.e.plan, s), r["k"])
        return v._row is not None and v._section is s and v._row["k"] == r["k"]

    # ---- the walk through what is asked --------------------------------------------------------------------------------
    @Slot()
    def go(self) -> None:
        """Enter."""
        if not self._ready():
            return
        if self.gap is not None:
            return self.gapYes()
        what = self._main()["what"]
        if what == "yes":
            self.right()
        elif what == "find":
            self._find()
        elif what == "next":
            self._to_next(None)
        elif what == "look":
            s = self._left[0]
            self.opening.emit("parts", s.start_page, s.start_y)
        elif what:
            self.going.emit(what)

    def _to_next(self, after: tuple[int, str] | None) -> None:
        """The next yellow square after this one, then round again: a missing part at once with its pages."""
        self.gap = None
        if not self._todo:
            return self._tell()
        order = {k: n for n, k in enumerate(self._cols)}
        def place(t):
            return t[0], order[t[1]]
        r, k = next((t for t in self._todo if after is not None and after[1] in order and place(t) > place(after)), self._todo[0])
        self._mark(r, self._cols.index(k))
        rs = self._cells[r, k]["rows"]
        self.pick.n = next((n for n, x in enumerate(rs) if x["check"]), 0)
        self.scrollTo.emit(r, self._cols.index(k))
        if self._cells[r, k]["st"] == "none" and not self._locked:
            return self._find()
        self._tell()

    def _here(self) -> tuple[int, str]:
        return self._row_at(self.pick.chapter), self.pick.col or ""

    @Slot()
    def right(self) -> None:
        """Yes to a part in doubt; the next one comes."""
        if not self._ready() or self._waits():
            return
        s, r = self._picked()
        if r is None or not r["check"]:
            return
        here = self._here()
        if self._change(lambda: self.b.partLooksRight(index_of(self.e.plan, s), r["k"])):
            self._done()
            self._to_next((here[0], here[1]))
        else:
            self._tell()

    @Slot()
    def no(self) -> None:
        """Del: a part that is none; a kind this chapter has not."""
        if not self._ready() or self._waits():
            return
        if self.gap is not None:
            return self.gapNone()
        s, r = self._picked()
        if s is None or self.pick.col is None:
            return
        if r is None:
            return self.noneHere()
        if not self._side()["canDrop"]:
            return self.b.message.emit(FIRST_HERE)
        here, asked = self._here(), bool(r["check"])
        if self._change(lambda: self.b.dropPart(index_of(self.e.plan, s), r["k"])):
            self._done()
            if asked:
                return self._to_next(here)
        self._tell()

    @Slot()
    def noneHere(self) -> None:
        """"This chapter has none": remembered with the chapter, and not asked again."""
        if not self._ready() or self._waits() or self.pick.col is None:
            return
        s, r = self._picked()
        if s is None or r is not None or self._cell()["st"] != "none":
            return
        here, was = self._here(), self.gap is not None
        kind, name, words = partnames.kind_of_row(self.pick.col), self._name(self.pick.col), self._chapter_words(s)

        def do() -> None:
            self.b._remember(f"“{name}” not being in {words}")
            s.none_of = [*(s.none_of or ()), kind]
            self.b._refresh_plan()
        self._change(do, gap=was)
        self._did = f"{words[:1].upper()}{words[1:]} has no “{name}”."
        self._done()
        if was:
            return self._to_next(here)
        self.b.message.emit(self._did + " Ctrl+Z undoes it.")

    # ---- the ticks at the right ------------------------------------------------------------------------------------------
    @Slot(int)
    def tick(self, i: int) -> None:
        """The parts of this chapter are right; again: not looked at yet. A look is no change of the book."""
        if not self._ready() or not 0 <= i < len(self._chapters):
            return
        s, e = self._chapters[i], self.e
        places = list(dict.fromkeys([r["place"] for r in rows_.part_rows(self, s)] + [_place(s.start_page, s.start_y)]))
        if s in self._left:
            e.parts_seen.extend(p for p in places if p not in e.parts_seen)
        else:
            e.parts_seen[:] = [p for p in e.parts_seen if p not in places]
        with self._held():
            self.b.show_ticks()
        if self.b._keep:
            self.b._keep.soon()
        self._mark(i, -1)
        self._done()

    # ---- the marked part ------------------------------------------------------------------------------------------------
    @Slot(str, str)
    def renamePart(self, key: str, name: str) -> None:
        """The name box of one part. key: the part he typed it on."""
        if not self._ready() or self._waits():
            return
        place = key.partition("|")[2]
        found = next(((i, k, n) for (i, k), c in self._cells.items() for n, r in enumerate(c["rows"]) if r["place"] == place), None)
        if found is None:
            return
        s, r = self._chapters[found[0]], self._cells[found[0], found[1]]["rows"][found[2]]
        mine = self._here() == found[:2]
        if partnames.typed(name) == r["name"]:
            return self.told.emit()
        if self._change(lambda: self._in_front(s, r) and self.b.partRowsVm.rename(name)):
            self._done()
            if mine:                             # it may stand in another column now: it stays the marked one
                self._mark_place(s, r["place"])
        self._tell()
        self.told.emit()                         # a name refused: the box shows the old one again

    def _mark_place(self, s: Section, place: str) -> None:
        i = next((i for i, x in enumerate(self._chapters) if x is s), -1)
        for c, k in enumerate(self._cols):
            for n, r in enumerate(self._cells[i, k]["rows"]) if i >= 0 else ():
                if r["place"] == place:
                    return self._mark(i, c, n)

    @Slot()
    def leaveOut(self) -> None:
        """L: the marked part, the marked kind in every chapter, or the marked chapter, gets no file; again: it does."""
        if not self._ready() or self._waits():
            return
        s, r = self._picked()
        if s is None:
            return self.kindDo("saved")
        if r is not None:
            self._change(lambda: self._in_front(s, r) and self.b.partRowsVm.toggleLeftOut())
        elif self.pick.col is None:
            self._change(lambda: (self._select(s), self.b.toggleIncluded()))
        self._done()

    @Slot()
    def keepWhole(self) -> None:
        s, _r = self._picked()
        if self._ready() and s is not None and not self._waits():
            self._change(lambda: (self._select(s), self.b.toggleWhole()))
            self._done()

    @Slot()
    def openIt(self) -> None:
        """The marked part, or chapter, large on the working screen."""
        s, r = self._picked()
        if s is not None and self._ready():
            self.opening.emit("part" if r is not None and not self._side()["moveWhy"] else "chapter",
                              r["page"] if r is not None else s.start_page, r["fromY"] if r is not None else s.start_y)

    @Slot()
    def sideBySide(self) -> None:
        s, _r = self._picked()
        if s is not None and self._ready():
            self.opening.emit("parts", s.start_page, s.start_y)

    @Slot()
    def newPart(self) -> None:
        """P: one more part in the marked chapter. A kind of the table: its square. Else the working screen places it."""
        s, r = self._picked()
        if s is not None and self._ready() and not self._waits():
            self.opening.emit("new", r["page"] if r is not None else s.start_page, r["fromY"] if r is not None else s.start_y)

    # ---- a kind, in the whole book: All parts does it ---------------------------------------------------------------------
    @Slot(str)
    def kindDo(self, what: str) -> None:
        """"saved" | "one" | "cut" | "align" for the marked kind."""
        k = self.pick.col
        if not self._ready() or self._waits() or self.pick.chapter is not None or not k:
            return
        key = k if self.kinds._row(k) is not None else AFTER + k
        do = {"saved": self.kinds.toggleSaved, "one": self.kinds.toggleOne, "cut": self.kinds.toggleCut, "align": self.kinds.align}[what]
        self._change(lambda: do(key))
        self._done()

    @Slot(str, str, result=str)
    def renameKind(self, col: str, name: str) -> str:
        """One name in every chapter. "" = done, else why not."""
        if not self._ready() or not col:
            return ""
        key, was, why = col if self.kinds._row(col) is not None else AFTER + col, self.kinds._row(col), []
        self._change(lambda: why.append(self.kinds.rename(key, name)))
        new = self.kinds._mark.removeprefix(AFTER) if was is not None else col
        self._read()
        if self.pick.chapter is None and self.pick.col is None or self.pick.col not in self._cols:
            self.pick = Pick(None, new if new in self._cols else None)
            self._again()
        self._tell()
        self.told.emit()
        return why[0] if why else ""

    @Slot()
    def saveAfter(self) -> None:
        if self._ready():
            self._change(self.kinds.saveAfter)
            self._done()

    # ---- where does it begin ------------------------------------------------------------------------------------------------
    def _bounds(self, s: Section, col: str, but: dict[str, Any] | None = None) -> tuple[int, int, Any, Any]:
        """(first page, last page, the part before, the part after), by the order of the kinds in this book. Where a
        chapter has them in another order there is no telling: all its pages."""
        i, at = self._row_at((s.start_page, s.start_y)), self._cols.index(col) if col in self._cols else len(self._cols)
        rs = sorted(((r["page"], r["fromY"], c, r) for c, k in enumerate(self._cols) for r in self._cells[i, k]["rows"] if r is not but),
                    key=lambda t: t[:2])
        lo = max((t for t in rs if t[2] < at), key=lambda t: t[:2], default=None)
        hi = min((t for t in rs if t[2] > at), key=lambda t: t[:2], default=None)
        if lo is not None and hi is not None and hi[:2] < lo[:2]:
            return s.start_page, s.end_page, None, None
        first = lo[0] if lo is not None else s.start_page
        last = s.end_page if hi is None else hi[0] if hi[1] > 0 else hi[0] - 1
        return first, max(first, last), lo and lo[3], hi and hi[3]

    def _likely(self, col: str, lo: int, a: dict[str, Any] | None, z: dict[str, Any] | None) -> int:
        """The page it is most likely on: as many pages before the part that follows it, or after the one before it,
        as in the other chapters (the nearer of the two). With nothing to go by, the first it can be on."""
        def far(r: dict[str, Any] | None) -> float | None:
            """How many pages lie between the two, in the middle one of the chapters that have both."""
            k = next((k for (_i, k), c in self._cells.items() if r is not None and any(x is r for x in c["rows"])), None)
            both = sorted(abs(self._cells[i, k]["rows"][0]["page"] - self._cells[i, col]["rows"][0]["page"]) for i in range(len(self._chapters))
                          if k is not None and self._cells[i, k]["rows"] and self._cells[i, col]["rows"])
            return both[len(both) // 2] if both else None
        before, after = far(a), far(z)
        if after is not None and (before is None or after <= before):
            return z["page"] - after
        return a["page"] + before if before is not None else lo

    @Slot()
    def find(self) -> None:
        """The pages where the marked kind can begin in the marked chapter."""
        if self._ready() and not self._waits():
            self._find()

    def _find(self) -> None:
        s, r = self._picked()
        if s is None or r is not None or not self.pick.col or s.whole:
            return self._tell()
        lo, hi, a, z = self._bounds(s, self.pick.col)
        first = lo if hi - lo < SHOWN else max(lo, min(hi - SHOWN + 1, self._likely(self.pick.col, lo, a, z) - 1))
        self.gap = Gap(self.pick.chapter, self.pick.col, first)
        self._tell()

    @Slot()
    def move(self) -> None:
        """The marked part begins elsewhere: its page and those round it, one press on the right place."""
        if not self._ready() or self._waits():
            return
        s, r = self._picked()
        if r is None:
            return
        if self._side()["moveWhy"]:
            return self.b.message.emit(FIRST_HERE)
        page = r["page"]
        self.gap = Gap(self.pick.chapter, self.pick.col, max(s.start_page, min(page - 1, s.end_page - SHOWN + 1)),
                       (page, r["fromY"]), (page, r["fromY"]))
        self._tell()

    def _gap_section(self) -> Section | None:
        i = self._row_at(self.gap.chapter) if self.gap is not None else -1
        return self._chapters[i] if i >= 0 else None

    def _gap_view(self) -> dict[str, Any]:
        g, s = self.gap, self._gap_section()
        if g is None or s is None:
            return dict(GAP)
        name, words = self._name(g.col), self._chapter_words(s)
        moved = self._part_of(self._cells[self._row_at(g.chapter), g.col], g.moves) if g.moves else None
        _lo, _hi, a, z = self._bounds(s, g.col, moved)
        a, z = (r if r is not None and r["name"] else None for r in (a, z))      # ("Part 1" would tell him nothing)

        def of(r: dict[str, Any]) -> str:
            return f"{r['title']} (page {r['page']})"
        where = f"It should be between {of(a)} and {of(z)}." if a and z else f"It should be after {of(a)}." if a else f"It should be before {of(z)}." if z \
            else f"{words[:1].upper()}{words[1:]} has {rows_.pages_text(s.start_page, s.end_page)}."
        others = [r for k in self._cols for r in self._cells[self._row_at(g.chapter), k]["rows"] if r is not moved]
        pages = [{"page": p, "y": g.mark[1] if g.mark and g.mark[0] == p else -1.0,
                  "others": [{"y": r["fromY"], "name": r["title"]} for r in others if r["page"] == p and r["fromY"] > 0]}
                 for p in range(g.at, min(s.end_page, g.at + SHOWN - 1) + 1)]
        more = sum(1 for t in self._todo if self._cells[t]["st"] == "none") - 1
        say = "Wrong place? Press another." if g.mark and g.mark != g.moves else "Press its heading on the page."
        if g.moves is None and more > 0:
            say += f" {more} more after this."
        return GAP | {"on": True, "name": name, "moving": g.moves is not None, "pages": pages, "marked": g.mark is not None and g.mark != g.moves,
                      "title": f"Where does {name} begin in {words}?", "text": where, "before": g.at > s.start_page,
                      "after": g.at + SHOWN - 1 < s.end_page, "say": (self._did + "  " if self._did else "") + say,
                      "yes": "Move it here" if g.moves else "Yes, it begins here", "canNone": g.moves is None
                      and self._cells[self._row_at(g.chapter), g.col]["st"] == "none"}

    @Slot(int)
    def gapPage(self, by: int) -> None:
        """The pages before or after, as far as the chapter goes."""
        g, s = self.gap, self._gap_section()
        if s is not None and by:
            last = max(s.start_page, s.end_page - SHOWN + 1)
            g.at = max(s.start_page, min(last, g.at + (SHOWN - 1 if by > 0 else 1 - SHOWN)))
            self._tell()

    @Slot(int, float)
    def gapPress(self, page: int, y: float) -> None:
        """A press on the heading: the line stands in the white above it. Nothing is written yet."""
        g, s = self.gap, self._gap_section()
        if s is None or self._waits():
            return
        ed = self.lines.on(self.e, s)
        to, why = ed._where(page, self._above(ed, page, min(1.0, max(0.0, float(y)))))
        self._did = ""
        if to is None:
            self.b.message.emit(why or FIRST_HERE)
        else:
            self._show_at(to)

    def _above(self, ed: Lines, page: int, y: float) -> float:
        """The white gap above the line he pressed; pressed on white, that place itself."""
        try:
            gaps = ed.gaps(page)
        except Exception:  # noqa: BLE001  (_where says that the page cannot be read)
            log.exception("page gaps could not be measured", extra={"page": page})
            return y
        if gaps.first_ink is None or y <= gaps.first_ink or any(a <= y <= b for a, b in gaps.gaps):
            return y
        up = [(a + b) / 2 for a, b in gaps.gaps if b <= y]
        if up and y - up[-1] <= 2 * cutline.REACH:
            return up[-1]
        return 0.0 if not up and y - gaps.first_ink <= 2 * cutline.REACH else y

    def _show_at(self, to: tuple[int, float]) -> bool:
        g, s = self.gap, self._gap_section()
        if to != g.moves and self._taken(s, to, g.moves):
            self.b.message.emit(TAKEN)
            return False
        g.mark = to
        if not g.at <= to[0] < g.at + SHOWN:
            g.at = max(s.start_page, min(to[0], max(s.start_page, s.end_page - SHOWN + 1)))
        self._tell()
        return True

    def _taken(self, s: Section, to: tuple[int, float], but: tuple[int, float] | None) -> bool:
        if partnames.at_top(s, SubSection(*to)):           # the chapter's own top: only a first part with no name can take one
            return but is not None or any(r["name"] for r in rows_.part_rows(self, s) if r["top"])
        return any(x.start_page == to[0] and abs(x.start_y - to[1]) < partnames.TOP_SAME for x in s.subsections
                   if (x.start_page, x.start_y) != but)

    @Slot(int)
    def gapStep(self, by: int) -> None:
        """Up / Down: the line shown goes to the next white gap."""
        g, s = self.gap, self._gap_section()
        if s is None or g.mark is None or not by:
            return
        ed = self.lines.on(self.e, s)
        to = ed.next_gap(*g.mark, by)
        for _ in range(40):                                # (over the places where other parts begin)
            if to is None or not (s.start_page, s.start_y) <= to < (s.end_page + 1, 0.0) or not self._taken(s, to, g.moves):
                break
            to = ed.next_gap(*to, by)
        if to is not None and (s.start_page, s.start_y) <= to < (s.end_page + 1, 0.0):
            self._did = ""
            self._show_at(to)

    @Slot()
    def gapYes(self) -> None:
        """It begins here: the line and its name, one Undo step; the next missing part comes."""
        g, s = self.gap, self._gap_section()
        if s is None or self._waits():
            return
        if g.mark is None or g.mark == g.moves:
            return self.b.message.emit("Press its heading on the page first." if g.moves is None else "It begins there already. Press the right place, or Esc.")
        here, name = self._here(), self._name(g.col)
        i = self._row_at(g.chapter)
        if g.moves is not None:
            r = self._part_of(self._cells[i, g.col], g.moves)
            x = s.subsections[r["k"]]
            if self._change(lambda: self.lines.on(self.e, s, x).move(r["k"], *g.mark)):
                self.gap, page = None, x.start_page
                self._done()
                self._mark_place(s, _place(x.start_page, x.start_y))
                self.b.message.emit(f"“{name}” begins on page {page} now. Ctrl+Z undoes it.")
            return self._tell()
        ed = self.lines.on(self.e, s)
        if not partnames.at_top(s, SubSection(*g.mark)) and not ed.can_be_named(*g.mark, name):
            return self.b.message.emit(TOO_NEAR)
        if not self._change(lambda: self._make(s, g, name), gap=True):
            return self._tell()
        self._did = f"“{name}” is on page {g.mark[0]}."
        self.gap = None
        self._done()
        if self._todo:
            return self._to_next(here)
        self.b.message.emit(f"“{name}” begins on page {g.mark[0]}. Ctrl+Z undoes it.")

    def _make(self, s: Section, g: Gap, name: str) -> None:
        e, ed = self.e, self.lines.on(self.e, s)
        if partnames.at_top(s, SubSection(*g.mark)):       # the chapter's first part, which had no name
            r = next(r for r in rows_.part_rows(self, s) if r["top"])
            if self._in_front(s, r):
                self.b.partRowsVm.rename(name)
            x = next((x for x in s.subsections if partnames.at_top(s, x)), None)
        else:
            moves = e.moves
            ed.place(*g.mark)
            if e.moves == moves:
                return
            x, ed.same_step = ed._sel, True
            try:
                ed.rename(name)
            finally:
                ed.same_step = False
        kind = partnames.kind_of_row(g.col)
        if x is not None and partnames.key_of(x) != kind:   # a kind he renamed: the new part is one of them
            like = next((y for t in self._chapters if t is not s for y in t.subsections if partnames.key_of(y) == kind), None)
            x.group, x.kind = kind, like.kind if like is not None else x.kind
            self.b._refresh_plan()

    @Slot()
    def gapNone(self) -> None:
        g = self.gap
        if g is not None and g.moves is None:
            self.noneHere()

    @Slot()
    def gapBack(self) -> None:
        """Esc: the table again. A place shown and not kept is let go."""
        if self.gap is not None:
            self.gap, self._did = None, ""
            self._tell()

    # ---- the menus ---------------------------------------------------------------------------------------------------------
    @Slot(int, int, result=list)
    def menu(self, r: int, c: int) -> list:
        """The entries for a square, a chapter or a kind; it is marked first."""
        if not self._ready() or r == c == -1 or not (-1 <= r < len(self._chapters) and -1 <= c < len(self._cols)):
            return []
        if (r, c) != (self._get("r", -1), self._get("c", -1)):
            self._mark(r, c)
            self._tell()
        free, d = not self._locked, self._side()
        s, part = self._picked()

        def entry(what: str, text: str, keys: str = "", on: Any = True) -> dict[str, Any]:
            return {"id": what, "text": text, "keys": keys, "on": bool(on)}
        back = [LINE, entry("undo", "Undo", "Ctrl+Z", self.b._undo.get(self._uid)), entry("redo", "Redo", "Ctrl+Y", self.b._redo.get(self._uid))]
        if s is None:
            k = self.kinds._row(d["kind"]) or self.kinds._row(AFTER + d["kind"])
            if k is None:
                return back[1:]
            out = k["saved"] == "Left out"
            return [entry("rename", "Rename in every chapter", "F2", free),
                    entry("saved", "Put every one back" if out else "Leave out every one", "L", k["canSave"]),
                    entry("cut", "Only a bookmark, no files" if k["cut"] else "Cut into files", on=k["canCut"]),
                    entry("one", "A file each" if k["one"] == "One file" else "Two in a chapter: one file", on=k["canOne"]),
                    entry("align", "The same in every chapter", on=k["differs"] and free), LINE,
                    entry("pages", "Show every page it begins on"), entry("only", "Export only this kind…", on=k["cut"] and not out), *back]
        if c < 0:
            tick = self._get("rows", [])[r]["tick"]
            return [entry("tick", "Its parts are not looked at yet" if tick == "seen" else "Its parts are right", on=tick),
                    entry("side", "See its parts side by side", on=d["canLook"]), entry("new", "Mark another part", "P", free),
                    entry("whole", "Let it have parts again" if d["whole"] else "Keep this chapter whole", on=free),
                    entry("out", "Save this chapter again" if not s.included else "Leave this chapter out", "L", free), LINE,
                    entry("open", "Open it with the pages around it"), *back]
        if part is None:
            return [entry("find", "Show me where it can be", "", d["missing"]), entry("none", "This chapter has none", "Del", d["none"]), *back]
        return [*([entry("right", "Yes, it is right", "Enter")] if part["check"] else []), entry("rename", "Rename", "F2", free),
                entry("move", "Move it", "M", d["canMove"]), entry("drop", "Not a part", "Del", d["canDrop"]),
                entry("out", "Give it a file again" if part["leftOut"] else "Leave it out, no file", "L", free and part["cuts"]), LINE,
                entry("open", "Open it with the pages around it"), *back]

    @Slot(str)
    def menuDo(self, what: str) -> None:
        if what == "rename":
            return self.editName.emit()
        if what == "only":
            name = self._name(self.pick.col or "")
            return self.b.exportVm.openOnly("kind", lambda x: not x.after and x.name.casefold() == name.casefold())
        do = {"saved": lambda: self.kindDo("saved"), "cut": lambda: self.kindDo("cut"), "one": lambda: self.kindDo("one"), "align": lambda: self.kindDo("align"),
              "pages": lambda: self.going.emit("kindPages"), "side": self.sideBySide, "new": self.newPart, "whole": self.keepWhole, "out": self.leaveOut,
              "open": self.openIt, "find": self.find, "none": self.noneHere, "right": self.right, "move": self.move, "drop": self.no,
              "tick": lambda: self.tick(self._get("r", -1)), "undo": self.undo, "redo": self.redo}.get(what)
        if do is not None:
            do()

    @Slot(str, result=str)
    def nameHint(self, text: str) -> str:
        return self.lines.nameHint(text)

    # ---- back -------------------------------------------------------------------------------------------------------------------
    @Slot()
    def undo(self) -> None:
        self._back("undo")

    @Slot()
    def redo(self) -> None:
        self._back("redo")

    def _back(self, way: str) -> None:
        """The window's one Undo; the square it was about is marked, and a missing part is asked about again."""
        b, e = self.b, self.e
        if not self._ready() or self._waits():
            return
        if not (b._undo if way == "undo" else b._redo).get(e.uid):
            return b.message.emit(f"Nothing to {way}")
        moves, left = e.moves, e.edits
        self.gap, self._did = None, ""
        with self._held():
            b.undoEdit() if way == "undo" else b.redoEdit()
        if e.moves == moves:
            return self._tell()
        pick, gap = self._trail.get((e.uid, left if way == "undo" else e.edits, way), (None, False))
        if pick is not None:
            self.pick = Pick(pick.chapter, pick.col, pick.n)
        self._read()
        if pick is not None:
            self.scrollTo.emit(self._get("r", -1), self._get("c", -1))
            if gap and way == "undo" and self._cell()["st"] == "none":
                self._find()

    def shutdown(self) -> None:
        """(No timer and no lane of its own.)"""
        self._shown = False
        self.kinds.shutdown()


def _in_order(chapters: list[dict[str, list[dict[str, Any]]]], after: list[bool]) -> list[str]:
    """The kinds in the order they come in most chapters; what stands only after the chapters is last, and parts
    without a name are where they mostly are."""
    first = [{k: min((r["page"], r["fromY"]) for r in rs) for k, rs in c.items()} for c in chapters]
    inside = [c for c, a in zip(first, after) if not a]
    kinds = list(dict.fromkeys(k for c in inside for k in sorted(c, key=c.get)))
    rest = [k for k in dict.fromkeys(k for c in first for k in sorted(c, key=c.get)) if k not in kinds]

    def ahead(a: str, b: str) -> int:
        both = [c for c in inside if a in c and b in c]
        n = sum(1 if c[a] < c[b] else -1 for c in both)
        return (n > 0) - (n < 0)
    score = {k: sum(ahead(k, x) for x in kinds if x != k) for k in kinds}
    # two kinds that never meet in a chapter say nothing of each other: the place they have in their chapters decides
    place = {k: _mean([sorted(c, key=c.get).index(k) / max(1, len(c) - 1) for c in inside if k in c]) for k in kinds}
    return sorted(kinds, key=lambda k: (-score[k], place[k])) + rest


def _mean(numbers: list[float]) -> float:
    return sum(numbers) / len(numbers) if numbers else 0.0


__all__ = ["PartsTable"]
