"""The parts of a chapter as rows of the chapter list (24 Dec 2026, his pick: "parts below the
chapter exactly like chapters, so I can review each part as well").

A row is a file the export writes with "chapters + parts" (exporter.chapter_parts decides, so
the list and the files never differ), or a guess that cuts nothing (a bookmark only). One row
can be in front: the right-hand panel then shows its first and last page, and its start and
end move like a chapter's, one page at a time or to a typed page. An edge moved here lands on
a page break; a line part-way down a page is drawn in Review.

A part ends where the next begins, so moving an end moves the next part's start: every bit of
the chapter stays in exactly one part. The first part begins, and the last one ends, with the
chapter; those two edges are the chapter's own.

Every change is one step of the book's own Undo stack (Backend._remember).
"""
from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.export.exporter import chapter_parts, part_left_out
from splitplus.log import get_logger
from splitplus.models import Certainty, Section, SectionKind, SubKind, SubSection
from splitplus.subsections import partnames
from splitplus.ui import needs as needwords, partsout

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry
    from splitplus.ui.models import Backend

log = get_logger(__name__)

TOP = -1        # the key of a chapter's first part when nothing names it (partsvm's TOP)
NONE = -2       # no part in front
SUB_KIND_LABEL = {SubKind.THEORY: "Theory", SubKind.REVISION: "Revision", SubKind.OBJECTIVE: "Objective questions",
                  SubKind.EXERCISES: "Exercises", SubKind.CASE_STUDY: "Case study", SubKind.ANSWERS: "Answers",
                  SubKind.PROJECT: "Project"}


def _range(a: int, b: int) -> str:
    return f"p. {a}" if a == b else f"pp. {a}–{b}"


def _place(page: int, y: float) -> str:
    """Where a part begins, as one word: what its "looked at" tick is kept by."""
    return f"{page}:{round(y, 4):g}"


def rows_of(s: Section, whole_file: bool = False, rescans=()) -> list[dict[str, Any]]:
    """The rows under a chapter, in page order. k = the part's place in the chapter's own list
    (TOP = the first part, which no line names); n = its number among the files (0 = no file:
    a guess that cuts nothing); page/fromY .. toPage/toY = exactly what its file holds, or, where
    parts of one kind share a file ("One file"), its share of it: fileText says which file."""
    if s.whole:
        return []
    parts = chapter_parts(s, only_hand=True if whole_file else None, rescans=rescans) \
        if s.kind == SectionKind.CHAPTER else []
    if len(parts) < 2:
        parts = []
    index = {id(x): k for k, x in enumerate(s.subsections)}
    shared = partsout.shared_files(s, [x[4] for x in parts])
    out = []
    for n, (p0, y0, p1, y1, sub) in enumerate(parts, start=1):
        out.append(_row(index.get(id(sub), TOP), n, len(parts), sub, p0, y0, p1, y1, part_left_out(s, sub),
                        shared.get(n - 1, (0, ""))))
    used = {id(sub) for *_x, sub in parts if sub is not None}
    for x in s.subsections:            # lines that make no file
        if id(x) not in used and (not parts or not partnames.at_top(s, x)):
            out.append(_row(index[id(x)], 0, 0, x, x.start_page, x.start_y, s.end_page, s.end_y))
    out.sort(key=lambda r: (r["page"], r["fromY"], r["n"] == 0))
    for r, nxt in zip(out, out[1:]):   # a bookmark runs to the next row, whichever that is
        if r["n"] == 0:
            r["toPage"], r["toY"] = (nxt["page"], nxt["fromY"]) if nxt["fromY"] > 0 else (nxt["page"] - 1, 1.0)
            if r["toPage"] < r["page"]:
                r["toPage"], r["toY"] = r["page"], 1.0
            _say_pages(r)
    subs = [s.subsections[r["k"]] if r["k"] >= 0 else None for r in out]
    for r, text in zip(out, partnames.told_apart(subs)):
        r["said"] = text
    return out


def _say_pages(r: dict[str, Any]) -> None:
    n = r["toPage"] - r["page"] + 1
    r["rangeText"] = _range(r["page"], r["toPage"])
    r["countText"] = f"{n} page" + ("" if n == 1 else "s")


def _row(k: int, n: int, of: int, sub: SubSection | None, p0: int, y0: float, p1: int, y1: float,
         out: bool = False, file: tuple[int, str] = (0, "")) -> dict[str, Any]:
    """out: he left this part out of the export: no file, and no question about it. file: (the number
    in its file's name, the words about it) in a chapter where parts share a file, else (0, "")."""
    name = partnames.name_of(sub) if sub is not None else ""
    r = {"k": k, "n": n, "title": name or (f"Part {file[0] or n}" if n else SUB_KIND_LABEL.get(sub.kind, "Part")),
         "name": name, "long": (sub.title if sub is not None else "") or name,
         "kind": SUB_KIND_LABEL.get(sub.kind, str(sub.kind.value).replace("_", " ").capitalize()) if sub is not None else "",
         "check": sub is not None and sub.certainty == Certainty.CHECK and not out, "leftOut": out,
         "page": p0, "fromY": float(y0), "toPage": p1, "toY": float(y1),
         "said": "", "cuts": n > 0, "top": n == 1, "last": n > 0 and n == of, "place": _place(p0, y0),
         "fileText": file[1]}
    _say_pages(r)
    return r


ON_PRINT = ("The name is saved. This part's line is on print, so it stays as Split+ found it; "
            "to fix its place, move it in Review (F9).")


TOO_NEAR = ("Another part of the same kind begins just beside this one, and its line is on print, so the two would "
            "become one part. Move that line to a white gap in Review (F9) first. Nothing was changed.")


def hold(s: Section, sub: SubSection, cutting: list[int], gap_for: Callable[[SubSection], float | None],
         at: tuple[int, float] | None = None, name: str | None = None) -> list[tuple[SubSection, float]] | None:
    """The parts beside `sub` that would be taken for the same part once it is his (at `at`, named
    `name`), each with the height it can have as a line of his own: then both stay (make_his).
    None = one of them has no white gap to stand in, so the change is refused."""
    out = []
    for i in partnames.taken_by(s, next(k for k, x in enumerate(s.subsections) if x is sub), cutting, at, name):
        g = s.subsections[i]
        y = gap_for(g) if 1e-6 < g.start_y < 1 - 1e-6 else g.start_y
        if y is None or any(x is not g and x.start_page == g.start_page and abs(x.start_y - y) < partnames.TOP_SAME
                            for x in s.subsections):
            return None
        out.append((g, y))
    return out


def make_his(s: Section, held: list[tuple[SubSection, float]]) -> None:
    for g, y in held:
        old, g.start_y = (g.start_page, g.start_y), y
        partnames.moved_away(s, g, old)
        g.by_hand, g.cut = True, True


def name_part(s: Section, sub: SubSection | None, name: str, whole_page: bool = False,
              gap_for: Callable[[SubSection], float | None] | None = None) -> str:
    """Give a part his name (Review and the chapter list both). None = the chapter's top, which
    had no line of its own yet. whole_page: the part begins on a page saved whole (his rescan).
    gap_for: where a guess part-way down a page may cut as a line of his (PartsEditor.gap_for);
    nowhere = it keeps the name and stays a guess. Returns what to tell him about that, or ""."""
    if sub is None:
        sub = SubSection(s.start_page, s.start_y, SubKind.THEORY, "", Certainty.SURE, "named by you", "", by_hand=True)
        partnames.set_name(sub, name)
        sub.left_out, s.first_left_out = s.first_left_out, False      # left out by him or not: as it was
        s.subsections.insert(0, sub)
        return ""
    partnames.set_name(sub, name)
    if gap_for is not None and not sub.by_hand and 1e-6 < sub.start_y < 1 - 1e-6 and not partnames.at_top(s, sub):
        y = gap_for(sub)
        if y is None or any(x is not sub and x.start_page == sub.start_page and abs(x.start_y - y) < partnames.TOP_SAME
                            for x in s.subsections):
            return ON_PRINT
        old, sub.start_y = (sub.start_page, sub.start_y), y
        partnames.moved_away(s, sub, old)
    if whole_page:
        old, sub.start_y = (sub.start_page, sub.start_y), 0.0
        partnames.moved_away(s, sub, old)
    s.subsections.sort(key=lambda x: (x.start_page, x.start_y))
    sub.by_hand, sub.certainty, sub.cut = True, Certainty.SURE, True
    return ""


class PartRows(QObject):
    """app.partView: which part is in front, which chapters are open, which parts were looked at."""
    changed = Signal()

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self._b = backend
        self._uid = 0
        self._section: Section | None = None
        self._sub: SubSection | None = None     # the line in front (None with _row set = a nameless first part)
        self._row: dict[str, Any] | None = None
        self._at = 0                            # its place among the chapter's rows
        self._len = 0
        self._open: dict[int, list[tuple[Section, int, str]]] = {}      # book -> its open chapters
        self._told: tuple = ()
        self._firsts: list[tuple[Section, str]] = []     # each chapter's first part, as last seen
        self._busy = False
        backend.stateChanged.connect(self._follow)
        backend.selectedSectionChanged.connect(self._follow)

    # ---- what the screen reads -------------------------------------------------
    selected = Property(bool, lambda s: s._row is not None, notify=changed)
    selectedKey = Property(int, lambda s: s._row["k"] if s._row else NONE, notify=changed)
    title = Property(str, lambda s: s._get("title", ""), notify=changed)
    name = Property(str, lambda s: s._get("name", ""), notify=changed)          # what the name box holds
    kind = Property(str, lambda s: s._get("kind", ""), notify=changed)
    printed = Property(str, lambda s: s._printed(), notify=changed)             # the book's own heading, where it differs
    heading = Property(str, lambda s: s._heading(), notify=changed)             # "Part 2 of 7 in “Death of a Partner”"
    countText = Property(str, lambda s: s._get("countText", "")
                         + (f"  ·  {s._row['fileText']}" if s._get("fileText", "") else ""), notify=changed)
    startPage = Property(int, lambda s: s._get("page", 0), notify=changed)
    endPage = Property(int, lambda s: s._get("toPage", 0), notify=changed)
    startY = Property(float, lambda s: s._get("fromY", 0.0), notify=changed)    # 0 = the page's top: not cut
    endY = Property(float, lambda s: s._get("toY", 1.0), notify=changed)        # 1 = the page's foot: not cut
    beforeName = Property(str, lambda s: s._neighbour_name(-1), notify=changed)
    afterName = Property(str, lambda s: s._neighbour_name(1), notify=changed)
    isCheck = Property(bool, lambda s: s._get("check", False), notify=changed)
    why = Property(str, lambda s: s._why(), notify=changed)
    shortWhy = Property(str, lambda s: needwords.short_why(s._why()) if s._why() else "", notify=changed)
    makesFile = Property(bool, lambda s: s._get("cuts", False), notify=changed)
    canMoveStart = Property(bool, lambda s: bool(s._row and not s._row["top"]), notify=changed)
    canMoveEnd = Property(bool, lambda s: bool(s._row and s._row["cuts"] and not s._row["last"]), notify=changed)
    canJoinBefore = Property(bool, lambda s: bool(s._row and s._row["cuts"] and not s._row["top"]), notify=changed)
    leftOut = Property(bool, lambda s: s._get("leftOut", False), notify=changed)
    leftOutCount = Property(int, lambda s: sum(1 for r in s._b._sections.rows if r["included"]
                                               for p in r["subsections"] if p["leftOut"]), notify=changed)
    openChapters = Property("QVariantMap", lambda s: {str(i): True for i in s._open_now()}, notify=changed)
    anyParts = Property(bool, lambda s: any(r["subCount"] for r in s._b._sections.rows), notify=changed)
    allOpen = Property(bool, lambda s: s._all_open(), notify=changed)
    seen = Property("QVariantMap", lambda s: {p: True for p in s._seen()}, notify=changed)
    seenCount = Property(int, lambda s: s._counts()[0], notify=changed)
    partCount = Property(int, lambda s: s._counts()[1], notify=changed)

    def _get(self, key: str, default):
        return self._row[key] if self._row else default

    def _entry(self) -> "BookEntry | None":
        e = self._b._entry()
        return e if e is not None and e.has_plan else None

    def _rows(self, s: Section | None = None) -> list[dict[str, Any]]:
        e, s = self._entry(), s if s is not None else self._section
        return rows_of(s, e.whole_file, self._b._whole_pages(e)) if e and s is not None else []

    def _files(self) -> list[dict[str, Any]]:
        return [r for r in self._rows() if r["cuts"]]

    def _heading(self) -> str:
        r = self._row
        if r is None:
            return ""
        chapter = self._b._name_of(self._section)
        return f"Part {r['n']} of {len(self._files())} in “{chapter}”" if r["cuts"] else f"Bookmark only, in “{chapter}”"

    def _printed(self) -> str:
        text = partnames.said(self._sub) if self._sub is not None else ""
        return "" if text.casefold() in (self._get("title", "").casefold(), self._get("long", "").casefold()) else text

    def _neighbour(self, by: int) -> dict[str, Any] | None:
        """The part file before (-1) or after (1) the one in front."""
        if self._row is None or not self._row["cuts"]:
            return None
        files, i = self._files(), self._row["n"] - 1 + by
        return files[i] if 0 <= i < len(files) else None

    def _neighbour_name(self, by: int) -> str:
        r = self._neighbour(by)
        return r["title"] if r else ""

    def _why(self) -> str:
        return self._b._part_why(self._sub) if self._sub is not None and self._get("check", False) else ""

    def _counts(self) -> tuple[int, int]:
        seen, places = self._seen(), [p["place"] for r in self._b._sections.rows if r["included"]
                                      for p in r["subsections"] if p["cuts"] and not p["leftOut"]]
        return sum(1 for p in places if p in seen), len(places)

    def _seen(self) -> set[str]:
        e = self._entry()
        return set(e.parts_seen) if e else set()

    # ---- which chapters show their parts -----------------------------------------
    def _open_now(self) -> list[int]:
        e = self._entry()
        if e is None:
            return []
        out = []
        for s, page, title in self._open.get(e.uid, []):
            i = self._again(e.plan.sections, s, page, title)
            if i >= 0:
                out.append(i)
        return sorted(set(out))

    @staticmethod
    def _again(secs: list[Section], s: Section, page: int, title: str) -> int:
        """An open chapter found again: Undo and a new part search put copies in its place."""
        for test in (lambda x: x is s, lambda x: x.start_page == page and x.title == title,
                     lambda x: x.start_page == page, lambda x: title and x.title == title):
            i = next((i for i, x in enumerate(secs) if test(x)), -1)
            if i >= 0:
                return i
        return -1

    def _with_parts(self) -> list[int]:
        return [r["index"] for r in self._b._sections.rows if r["subCount"]]

    def _all_open(self) -> bool:
        have = self._with_parts()
        return bool(have) and set(have) <= set(self._open_now())

    def _set_open(self, which: list[int]) -> None:
        e = self._entry()
        if e is None:
            return
        secs = e.plan.sections
        self._open[e.uid] = [(secs[i], secs[i].start_page, secs[i].title) for i in which if 0 <= i < len(secs)]

    @Slot(int, bool)
    def setOpen(self, si: int, on: bool) -> None:
        now = set(self._open_now())
        if (si in now) == on:
            return
        self._set_open(sorted(now | {si} if on else now - {si}))
        if not on and self._row is not None and self._b._sel == si:
            self._clear()                # its row is gone from the list: the chapter is in front again
        self._tell()

    @Slot(int)
    def toggleOpen(self, si: int) -> None:
        self.setOpen(si, si not in self._open_now())

    @Slot(bool)
    def setAllOpen(self, on: bool) -> None:
        self._set_open(self._with_parts() if on else [])
        if not on:
            self._clear()
        self._tell()

    # ---- the part in front ---------------------------------------------------------
    def _clear(self) -> None:
        self._section = self._sub = self._row = None

    def clear(self) -> None:
        """A chapter was picked: no part is in front (Backend.selectSection)."""
        if self._row is not None and not self._busy:
            self._clear()
            self._tell()

    def _put(self, s: Section, rows: list[dict[str, Any]], i: int) -> None:
        r = rows[i]
        self._section, self._row, self._at, self._len = s, r, i, len(rows)
        self._sub = s.subsections[r["k"]] if r["k"] >= 0 else None
        e = self._entry()
        if e is not None and r["cuts"] and r["place"] not in e.parts_seen:
            e.parts_seen.append(r["place"])
            if self._b._keep:
                self._b._keep.soon()     # looking is no edit, but it is kept for next time

    @Slot(int, int)
    def select(self, si: int, k: int) -> None:
        """Part `k` of chapter `si` comes to the front; the chapter stays the one picked in the list."""
        e = self._entry()
        if e is None or not 0 <= si < len(e.plan.sections):
            return
        s = e.plan.sections[si]
        rows = self._rows(s)
        i = next((i for i, r in enumerate(rows) if r["k"] == k), -1)
        if i < 0:
            return
        self._uid = e.uid
        self._busy = True                # selecting its chapter must not put this part away again
        try:
            if self._b._sel != si:
                self._clear()
                self._b.selectSection(si)
        finally:
            self._busy = False
        self._put(s, rows, i)
        self.setOpen(si, True)
        self._b.selectPage(self._row["page"])
        self._tell()

    @Slot(int)
    def step(self, by: int) -> None:
        """Up / Down: the row before or after, through the chapters and the parts that are shown."""
        e = self._entry()
        if e is None or not e.plan.sections:
            return
        opened, order = set(self._open_now()), []
        for i, s in enumerate(e.plan.sections):
            order.append((i, None))
            if i in opened:
                order += [(i, r["k"]) for r in self._rows(s)]
        cur = (self._b._sel, self._row["k"] if self._row else None)
        i = order.index(cur) + by if cur in order else (0 if by > 0 else len(order) - 1)
        si, k = order[max(0, min(len(order) - 1, i))]
        if (si, k) == cur:
            return
        if k is None:
            self._b.selectSection(si)
        else:
            self.select(si, k)

    def _same_chapter(self, e: "BookEntry", s: Section) -> bool:
        """Is `s`, the chapter picked now, the one whose part is in front? Undo puts a copy in its
        place, and picks the chapter it changed, which can be another one."""
        old = self._section
        if s is old or (self._sub is not None and any(x is self._sub for x in s.subsections)):
            return True                  # (his chapter was joined into the one before: the part went with it)
        return not any(x is old for x in e.plan.sections) and (
            s.start_page == old.start_page or bool(s.title and s.title == old.title))

    def _copy_of_row(self, rows: list[dict[str, Any]]) -> int:
        """The row in front, in a copy of its chapter: never another part because it stands where
        this one stood (the next key would edit it)."""
        was = self._row
        like = [i for i, r in enumerate(rows) if (r["cuts"], r["kind"], r["name"]) == (was["cuts"], was["kind"], was["name"])]
        here = [i for i, r in enumerate(rows) if r["place"] == was["place"] and r["cuts"] == was["cuts"]]
        if here:
            return here[0]
        if len(rows) == self._len and self._at in like:
            return self._at
        return like[0] if len(like) == 1 else -1

    def _follow(self) -> None:
        """The plan or the chapter picked changed (an edit, Undo, another book): find the part again."""
        if self._busy:
            return
        if self._row is not None:
            e, s = self._entry(), self._b._section()
            if e is None or e.uid != self._uid or s is None or not self._same_chapter(e, s):
                self._clear()
            else:
                rows = self._rows(s)
                i = next((i for i, r in enumerate(rows) if r["k"] >= 0 and s.subsections[r["k"]] is self._sub), -1)
                if i < 0:        # Undo put copies back: the part at the same place, else the one of its name
                    i = self._copy_of_row(rows)
                if i < 0:
                    self._clear()
                else:
                    self._put(s, rows, i)
        self._keep_marks()
        if self._shown() != self._told:  # stateChanged also comes for every step of a progress bar
            self._tell()

    def _shown(self) -> tuple:
        """Everything the screen shows of this."""
        return (self._uid, repr(self._row), tuple(self._open_now()), self._counts(), self.leftOutCount, len(self._with_parts()),
                self._b._book, self._heading(), self._why(), self._neighbour_name(-1), self._neighbour_name(1))

    def _tell(self) -> None:
        self._told = self._shown()
        self.changed.emit()

    def _keep_marks(self) -> None:
        """Open chapters and ticks follow a chapter he renames or whose start he moves."""
        e = self._entry()
        if e is None:
            return
        secs = e.plan.sections
        for n, (s, page, title) in enumerate(self._open.get(e.uid, [])):
            i = self._again(secs, s, page, title)
            if i >= 0:
                self._open[e.uid][n] = (secs[i], secs[i].start_page, secs[i].title)
        first = {r["index"]: p["place"] for r in self._b._sections.rows for p in r["subsections"] if p["n"] == 1}
        for s, place in self._firsts:
            i = next((i for i in first if i < len(secs) and secs[i] is s), -1)
            if i >= 0 and first[i] != place and place in e.parts_seen and first[i] not in e.parts_seen:
                e.parts_seen.append(first[i])        # the chapter's start moved, its first part with it
        self._firsts = [(secs[i], place) for i, place in first.items() if i < len(secs)]

    # ---- his changes ---------------------------------------------------------------
    def _editable(self) -> "BookEntry | None":
        e = self._entry()
        return e if e is not None and self._row is not None and not self._b._exporting_now(e) else None

    def _say(self, text: str) -> None:
        self._b.message.emit(text)

    def _begin_at(self, r: dict[str, Any], at: tuple[int, float], what: str) -> bool:
        """The line `r` begins at `at` (a page break) from now on, and is his. One Undo step."""
        s = self._section
        sub = s.subsections[r["k"]]
        cutting = {id(s.subsections[x["k"]]) for x in self._files() if x["k"] >= 0}
        there = [x for x in s.subsections if x is not sub and x.start_page == at[0] and abs(x.start_y - at[1]) < partnames.TOP_SAME]
        if any(x.by_hand or id(x) in cutting for x in there):
            self._say(f"Another part begins at the top of page {at[0]} already.")
            return False
        held = hold(s, sub, [x["k"] for x in self._files() if x["k"] >= 0], self._b.partsVm.gap_for, at)
        if held is None:
            self._say(TOO_NEAR)
            return False
        e = self._entry()
        self._b._remember(what)
        make_his(s, held)
        if there:                        # a bookmark that cuts nothing: his line takes its place, and its name
            if not partnames.name_of(sub):
                sub.kind, sub.title, sub.short, sub.group = there[0].kind, there[0].title, there[0].short, there[0].group
            s.subsections[:] = [x for x in s.subsections if not any(x is t for t in there)]
        old = (sub.start_page, sub.start_y)
        self._quiet_behind(s, sub, r)
        sub.start_page, sub.start_y = at
        if not sub.by_hand:
            partnames.moved_away(s, sub, old)
        sub.by_hand, sub.certainty, sub.cut = True, Certainty.SURE, True
        s.keep_whole = False if s.keep_whole else s.keep_whole
        s.subsections.sort(key=lambda x: (x.start_page, x.start_y))
        if r["place"] in e.parts_seen and _place(*at) not in e.parts_seen:
            e.parts_seen.append(_place(*at))         # a part looked at stays looked at; the old place too, for Undo
        self._b.line_moved(sub)
        self._b._refresh_plan()
        return True

    def _quiet_behind(self, s: Section, sub: SubSection, r: dict[str, Any]) -> bool:
        """On a page he replaced (saved whole) every guess begins at the page's top, and the last
        one there is the part. With that one moved or joined the guess behind it would begin there
        instead, and the page would still be a file of its own: those behind become bookmarks."""
        page = r["page"]
        if sub.by_hand or page not in self._b._whole_pages(self._entry()) or r["fromY"] > 0:
            return False
        behind = [x for x in s.subsections if x is not sub and x.start_page == page and not x.by_hand and x.cut]
        for x in behind:
            x.cut = False
        return bool(behind)

    @Slot(int)
    def nudgeStart(self, delta: int) -> None:
        if self._row is not None:
            self.moveStartTo(self._row["page"] + delta)

    @Slot(int)
    def nudgeEnd(self, delta: int) -> None:
        if self._row is not None:
            self.moveEndTo(self._row["toPage"] + delta)

    @Slot(int)
    def moveStartTo(self, page: int) -> None:
        """This part begins at the top of `page`; the one before ends on the page before."""
        if self._editable() is None:
            return
        r, before = self._row, self._neighbour(-1)
        at = (int(page), 0.0)
        if r["top"]:
            self._say("The first part begins where the chapter does. To move it, move the chapter's start.")
            return
        if at == (r["page"], r["fromY"]):
            return
        s = self._section
        low = (before["page"], before["fromY"]) if before else (s.start_page, s.start_y)
        if at <= low:
            self._say(f"Page {page} is where “{before['title']}” starts (page {before['page']}) or before. To make the "
                      "two one part, use Join with the part before." if before else
                      f"The chapter starts on page {s.start_page}.")
            return
        if at >= (r["toPage"], r["toY"]):
            self._say(f"“{r['title']}” ends on page {r['toPage']}, so it cannot start on page {page}.")
            return
        if not self._begin_at(r, at, f"moving the start of “{r['title']}”"):
            return
        text = f"“{r['title']}” now starts on page {page}"
        if not r["cuts"]:
            text += " and is a part of its own"
        if before:
            text += f"; “{before['title']}” ends on page {page - 1}"
        self._say(text + ". Ctrl+Z undoes it.")

    @Slot(int)
    def moveEndTo(self, page: int) -> None:
        """This part ends with the whole of `page`; the one after begins on the page after."""
        if self._editable() is None:
            return
        r, after = self._row, self._neighbour(1)
        if after is None:
            self._say("The last part ends where the chapter does. To move it, move the chapter's end." if r["cuts"]
                      else "This is a bookmark only: it has no end of its own.")
            return
        at = (int(page) + 1, 0.0)
        if at == (after["page"], after["fromY"]):
            return
        if at <= (r["page"], r["fromY"]):
            self._say(f"“{r['title']}” starts on page {r['page']}, so it cannot end on page {page}.")
            return
        if at >= (after["toPage"], after["toY"]):
            self._say(f"Page {page} is where “{after['title']}” ends (page {after['toPage']}) or after. To make the two "
                      "one part, open that part and use Join with the part before.")
            return
        if self._begin_at(after, at, f"moving the end of “{r['title']}”"):
            self._say(f"“{r['title']}” now ends on page {page}; “{after['title']}” starts on page {page + 1}. "
                      "Ctrl+Z undoes it.")

    @Slot()
    def startAtTop(self) -> None:
        """A part that begins part-way down its first page takes the whole of that page."""
        if self._row is not None and self._row["fromY"] > 0:
            self.moveStartTo(self._row["page"])

    @Slot()
    def endAtFoot(self) -> None:
        """A part that ends part-way down its last page takes the whole of that page."""
        if self._row is not None and self._row["toY"] < 1.0:
            self.moveEndTo(self._row["toPage"])

    @Slot(str)
    def rename(self, name: str) -> None:
        """His name for the part in front ("" = none: its file is "Part 2"), as in Review."""
        if self._row is None:
            return
        name = partnames.typed(name)[:80]
        if name == self._row["name"] and (self._sub is None or self._sub.by_hand or not name):
            return
        if self._editable() is None:
            self._tell()          # the box shows the old name again
            return
        if name == self._row["name"] and self._row["cuts"] and not self._row["top"] and self._b.partsVm.gap_for(self._sub) is None:
            self._say(ON_PRINT)          # nothing to change: no Undo step
            return
        held = [] if self._sub is None or not self._row["cuts"] else hold(
            self._section, self._sub, [x["k"] for x in self._files() if x["k"] >= 0], self._b.partsVm.gap_for, name=name)
        if held is None:
            self._say(TOO_NEAR)
            self._tell()
            return
        self._b._remember(f"naming a part “{name}”" if name else "clearing a part's name")
        s, sub, r, stays = self._section, self._sub, self._row, ""
        make_his(s, held)
        if sub is not None and not r["cuts"]:
            partnames.set_name(sub, name)            # a bookmark's name; it does not start cutting
        else:
            whole_page = (sub is not None and not r["top"] and sub.start_y > 0
                          and sub.start_page in self._entry().plan.page_edits.replaced
                          and not any(x is not sub and x.by_hand and x.start_page == sub.start_page
                                      and x.start_y < partnames.TOP_SAME for x in s.subsections))
            stays = name_part(s, sub, name, whole_page, None if r["top"] or whole_page else self._b.partsVm.gap_for)
            if sub is None:
                self._sub = s.subsections[0]
        self._b.line_moved(s)            # a guess named becomes his line, in the nearest white gap
        self._b._refresh_plan()
        if stays:
            self._say(stays)

    @Slot()
    def looksRight(self) -> None:
        if self._row is not None and self._row["k"] >= 0:
            self._b.partLooksRight(self._b._sel, self._row["k"])

    @Slot()
    def toggleLeftOut(self) -> None:
        """Leave the part in front out of the export, or put it back. The parts beside it, and the
        chapter's own file, stay as they are. One Undo step."""
        e, r = self._editable(), self._row
        if e is None or r is None:
            return
        name = r["title"]
        if not r["cuts"]:
            self._say(f"“{name}” is a bookmark only: it has no file of its own to leave out.")
            return
        out, s = not r["leftOut"], self._section
        self._b._remember(f"{'leaving out' if out else 'putting back'} the part “{name}”")
        if self._sub is not None:
            self._sub.left_out = out
        else:
            s.first_left_out = out
        self._b.left_out_as_is(e)
        self._b._refresh_plan()
        every = all(x["leftOut"] for x in self._files())
        if not out:
            text = f"“{name}” is back in the export" + ("." if s.included else ", but its chapter is left out.")
        elif e.whole_file:
            text = (f"“{name}” is left out: its pages go in no part file. The file you opened is not changed."
                    + (" Every part is left out now, so there is nothing to export." if every else ""))
        else:
            text = (f"“{name}” is left out: it gets no file of its own. The chapter's own file still holds its pages."
                    + (" Every part of this chapter is left out now." if every else ""))
        self._say(text + " Ctrl+Z undoes it.")

    # ---- one kind of part in every chapter (audit 2.16, 23) ----------------------------
    def _named(self, name: str) -> list[tuple[Section, SubSection | None]]:
        """Every part file of the book shown under this name."""
        e = self._entry()
        if e is None or e.whole_file or not name:
            return []
        rescans = self._b._whole_pages(e)
        return [(s, x) for s in partnames.chapters_of(e.plan.sections) for x in partsout.files_of(s, rescans)
                if x is not None and partnames.name_of(x).casefold() == name.casefold()]

    @Slot(str, bool, result=int)
    def countNamed(self, name: str, out: bool) -> int:
        """How many parts of this name are left out (out) or exported: the menu says the number."""
        return sum(1 for s, x in self._named(name) if part_left_out(s, x) == out)

    @Slot(str, bool)
    def leaveOutNamed(self, name: str, out: bool) -> None:
        """Every part of this name, in every chapter, left out of the export or put back: one Undo step."""
        e = self._entry()
        if e is None or self._b._exporting_now(e):
            return
        todo = [(s, x) for s, x in self._named(name) if part_left_out(s, x) != out]
        if not todo:
            return
        self._b._remember(f"{'leaving out' if out else 'putting back'} every part “{name}”")
        for s, x in todo:
            partsout.leave(s, x, out)
        self._b.left_out_as_is(e)
        self._b._refresh_plan()
        n = len(todo)
        self._say((f"“{name}” is left out in {n} chapter part{'' if n == 1 else 's'}: no file of its own. "
                   "The chapters' own files still hold those pages." if out else
                   f"“{name}” is back in the export ({n} part{'' if n == 1 else 's'}).") + " Ctrl+Z undoes it.")

    @Slot()
    def joinBefore(self) -> None:
        """Not a part of its own: its pages go to the part before, which comes to the front."""
        r, before = self._row, self._neighbour(-1)
        if self._editable() is None or r is None:
            return
        if before is None:
            self._say("This is the chapter's first part: there is none before it to join." if r["cuts"] else
                      "This is a bookmark only: its pages are in the part around it already.")
            return
        self._drop(r, before["n"] - 1)

    @Slot()
    def joinNext(self) -> None:
        """The part after this one goes into it (Ctrl+J, as with chapters)."""
        after = self._neighbour(1)
        if self._editable() is None:
            return
        if after is None:
            self._say("There is no part after this one in the chapter.")
            return
        self._drop(after, self._row["n"] - 1)

    def _drop(self, r: dict[str, Any], show: int) -> None:
        """The part of row `r` goes into the one before it; the `show`-th file comes to the front."""
        si, s = self._b._sel, self._section
        sub = s.subsections[r["k"]]
        self._b.dropPart(si, r["k"])
        if not any(x is sub for x in s.subsections) and self._quiet_behind(s, sub, r):
            self._b._refresh_plan()                  # in the same Undo step
        self._show_file(si, show)

    def _show_file(self, si: int, n: int) -> None:
        """The n-th part file of the chapter in front; the chapter itself when it is one piece now."""
        e = self._entry()
        if e is None or not 0 <= si < len(e.plan.sections):
            return
        files = [r for r in self._rows(e.plan.sections[si]) if r["cuts"]]
        if files:
            self.select(si, files[min(n, len(files) - 1)]["k"])
        else:
            self._b.selectSection(si)

    @Slot()
    def openInReview(self) -> None:
        """Review at this part: its line can be drawn anywhere on a page there."""
        if self._row is not None:
            self._b.partsVm.openPart(self._b._sel, self._row["k"])
