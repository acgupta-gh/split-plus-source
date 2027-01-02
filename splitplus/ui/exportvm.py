"""app.exportCheck: the export check, the writing, Finished, and "every ready book" of the new screen (28 Dec 2026).

It decides nothing about files. Names, folders and refusals come from the exporter's own code
(Backend._jobs, page_edits_refused), so what the check lists is what is then written
(tests/test_export_check.py compares the two). The sentences are in exportwords.py.

Nothing here waits or runs beside the screen: no timer, no thread. The disk is looked at when the check
opens, after a setting or the plan changed, and when files were written. While `stage` is "" a signal
costs nothing.
"""
from __future__ import annotations

import os
import pickle
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.export import ExportStatus, naming
from splitplus.export.exporter import _Refused, is_back, NOTHING_WRITTEN, other_book_in, page_edits_refused, RECORD_BUSY
from splitplus.export.options import Compression, PartLayout, PICKED_FOLDER, Preset
from splitplus.library.held import Busy
from splitplus.log import get_logger
from splitplus.models import Certainty, FixKind, SectionKind
from splitplus.ui import batchwords, chapterticks, exportwords as W, partrows, workrows
from splitplus.ui.backend_common import _has_files
from splitplus.ui.libraryvm import book_short
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.pagesteps import LEFT_OUT_BY_YOU
from splitplus.ui.pickparts import Picks, Table
from splitplus.ui.timeleft import TimeLeft
from splitplus.ui.workmenus import _entry, LINE

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry

log = get_logger(__name__)

FILE_ROLES = ["name", "folder", "inset", "now", "path"]
BOOK_ROLES = ["uid", "name", "count", "where", "why", "ok", "notes"]
LAYOUTS = (("chapter", "A folder for each chapter", PartLayout.CHAPTER), ("part", "A folder for each part", PartLayout.PART),
           ("both", "Both", PartLayout.BOTH))
PICK_AS = (("part", "A file for each part"), ("kind", "One PDF for each kind"))
NOT_ASKED: dict[str, Any] = {"on": False, "folder": "", "keepName": "", "over": 0, "overNames": [], "changed": 0,
                             "changedNames": [], "gone": 0, "goneNames": [], "missing": 0, "missingNames": [], "why": ""}
NO_PROGRESS = {"f": 0.0, "text": "", "left": "", "tip": "", "stopping": False, "row": -1}
ONE_BOOK = ("check", "writing", "done")


def file_rows(files: Iterable[tuple[str, str]], last: Iterable[str] = ()) -> tuple[list[dict[str, Any]], list[int]]:
    """The names as a list of folders and files: (rows, the row of each file). `files` = (name with
    its folder, "/" between, the path). A folder stands where its first file is, with all its files;
    those of `last` (a folder for each part) come after everything else."""
    files, last = list(files), set(last)
    inside: dict[str, list[int]] = {}
    for i, (name, _path) in enumerate(files):
        inside.setdefault(name.rpartition("/")[0], []).append(i)
    rows: list[dict[str, Any]] = []
    at = [-1] * len(files)

    def put(i: int, inset: bool) -> None:
        at[i] = len(rows)
        rows.append({"name": files[i][0].rpartition("/")[2], "folder": False, "inset": inset, "now": False, "path": files[i][1]})

    def put_folder(name: str) -> None:
        those = inside.pop(name, [])
        if those:
            rows.append({"name": name.replace("/", "\\"), "folder": True, "inset": False, "now": False,
                         "path": os.path.dirname(files[those[0]][1])})
        for i in those:
            put(i, True)
    for i, (name, _path) in enumerate(files):
        folder = name.rpartition("/")[0]
        if not folder:
            put(i, False)
        elif folder not in last:
            put_folder(folder)
    for folder in list(inside):
        if folder:
            put_folder(folder)
    return rows, at


@dataclass
class _Files:
    """What one export would write, by the exporter's own steps."""
    where: str = ""
    cond: str = ""                       # what there is to say about the folder (exportwords.where_note)
    reachable: bool = True
    stems: list[tuple[str, str]] = field(default_factory=list)       # (stem, title) of each file, in the order written
    paths: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)                   # with the folder, "/" between
    last: list[str] = field(default_factory=list)
    preset: str = Preset.LOSSLESS.value
    block: tuple[str, str] = ("", "")    # it cannot be written: (exportwords condition, its own reason)
    parts_only: bool = False             # ... with the parts; the chapters alone could


@dataclass
class _Run:
    """The export that is being written now."""
    uid: int
    name: str
    files: _Files
    rows: list[dict[str, Any]] = field(default_factory=list)
    at_row: list[int] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)       # what the check showed when it began
    not_saved: list[str] = field(default_factory=list)
    only_missing: bool = False
    picked: bool = False                 # only the parts he picked ...
    as_kind: bool = False                # ... one PDF for each kind
    n: int = 0                           # the file being written, from 0
    stopping: bool = False
    clock: TimeLeft = field(default_factory=TimeLeft)
    # every ready book
    pages: dict[int, int] = field(default_factory=dict)      # how many pages each has: a long book takes longer
    todo: list[int] = field(default_factory=list)
    names: dict[int, str] = field(default_factory=dict)
    skipped: list[dict[str, Any]] = field(default_factory=list)
    results: dict[int, tuple[Any, str]] = field(default_factory=dict)


class ExportCheck(QObject):
    told = Signal()                      # something shown differs
    moved = Signal()                     # the progress only
    asked = Signal()                     # the "already there" box should open
    goPlace = Signal(str)                # "allPages" | "badPages" | "settings" | "folder"

    def __init__(self, backend):
        super().__init__(backend)
        self.b = backend
        self._files_model, self._books_model = DictListModel(FILE_ROLES, self), DictListModel(BOOK_ROLES, self)
        self._picks: dict[int, Picks] = {}                   # book: the parts he picks ("Only what I pick")
        self._table = Table([])
        self._to_pick: list[Any] = []                        # the parts the book in front has (export/picked.Part)
        self._d: dict[str, Any] = {
            "stage": "", "takes": bool(backend.workVm.shown), "head": {"title": "", "sub": "", "notes": []}, "choices": [],
            "layouts": [], "where": {"path": "", "note": "", "chosen": False, "reachable": True, "other": False}, "foot": "",
            "fileCount": 0, "lines": [], "main": {"text": "", "keys": "", "on": False, "why": ""}, "next": {"uid": 0, "name": ""},
            "picking": False, "pickAs": [], "pickCols": [], "pickRows": [], "pickCount": 0, "again": dict(NOT_ASKED), "lastText": "", "lastUnseen": False}
        self._progress = dict(NO_PROGRESS)
        self._uid = 0                                        # the book in front when the screen opened
        self._picked: dict[int, tuple[bool, bool]] = {}      # book: (with its parts, the setting when that was picked)
        self._f = _Files()
        self._cond = ("", "")
        self._key: Any = None
        self._run: _Run | None = None
        self._last: dict[str, Any] | None = None             # the last export, as Finished shows it
        self._seen: Any = None
        self._busy = self._shut = False
        self._menu_path = ""
        backend.stateChanged.connect(self._follow)
        backend.ticksChanged.connect(self._follow)
        backend.progressChanged.connect(self._follow)
        backend.settingsChanged.connect(self._setting)
        backend.exportChanged.connect(self._export_changed)
        backend.exportProgressed.connect(self._on_progress)
        backend.batchFinished.connect(self._batch_finished)
        backend.workVm.shownChanged.connect(self._shown)

    # ---- what the screen reads ----------------------------------------------------------
    stage = Property(str, lambda s: s._d["stage"], notify=told)
    takes = Property(bool, lambda s: s._d["takes"], notify=told)
    head = Property("QVariantMap", lambda s: s._d["head"], notify=told)
    choices = Property("QVariantList", lambda s: s._d["choices"], notify=told)
    layouts = Property("QVariantList", lambda s: s._d["layouts"], notify=told)
    where = Property("QVariantMap", lambda s: s._d["where"], notify=told)
    files = Property(QObject, lambda s: s._files_model, constant=True)
    picking = Property(bool, lambda s: s._d["picking"], notify=told)
    pickAs = Property("QVariantList", lambda s: s._d["pickAs"], notify=told)
    pickCols = Property("QVariantList", lambda s: s._d["pickCols"], notify=told)
    pickRows = Property("QVariantList", lambda s: s._d["pickRows"], notify=told)
    pickCount = Property(int, lambda s: s._d["pickCount"], notify=told)
    foot = Property(str, lambda s: s._d["foot"], notify=told)
    fileCount = Property(int, lambda s: s._d["fileCount"], notify=told)
    lines = Property("QVariantList", lambda s: s._d["lines"], notify=told)
    main = Property("QVariantMap", lambda s: s._d["main"], notify=told)
    next = Property("QVariantMap", lambda s: s._d["next"], notify=told)
    progress = Property("QVariantMap", lambda s: s._progress, notify=moved)
    again = Property("QVariantMap", lambda s: s._d["again"], notify=told)
    books = Property(QObject, lambda s: s._books_model, constant=True)
    lastText = Property(str, lambda s: s._d["lastText"], notify=told)
    lastUnseen = Property(bool, lambda s: s._d["lastUnseen"], notify=told)

    def _put(self, **new: Any) -> None:
        now = {**self._d, **new}
        if now != self._d and not self._shut:
            self._d = now
            self.told.emit()

    def shutdown(self) -> None:
        self._shut = True

    # ---- keeping up ------------------------------------------------------------------------
    def _shown(self) -> None:
        """The new screen came or went (F12): with the old one, today's boxes answer again."""
        on = bool(self.b.workVm.shown)
        self._put(takes=on, **({} if on else {"stage": "", "again": dict(NOT_ASKED)}))

    def _setting(self) -> None:
        self._key = None
        self._follow()

    def _follow(self) -> None:
        stage = self._d["stage"]
        if self._shut or self._busy or not stage:
            return
        e = self.b._entry()
        if (e.uid if e else 0) != self._uid:                 # another book is in front: this was about the old one
            self.close()
        elif stage == "check":
            self._show_check(e)
        elif stage == "all":
            self._show_all()
        elif stage in ("done", "allDone"):
            self._show_last()

    @Slot(str)
    def open(self, pick: str) -> None:
        """The check of the book in front; pick "parts" / "chapters" = with that card."""
        e = self.b._entry()
        if e is None or not e.has_plan:
            self.b.message.emit(W.NO_CHAPTERS)
            return
        self._uid = e.uid
        if self._run is not None and self.b._export_uid:
            if self._run.todo:
                return self._show_writing_all()
            if self._run.uid == e.uid:
                return self._show_writing()
        if pick in ("parts", "chapters") and self.b._can_make_parts(e):
            self._picked[e.uid] = (pick == "parts", bool(self.b.settings.subsection_files))
            self._pick_off(e.uid)
        self._key = None
        self._show_check(e)

    @Slot()
    def close(self) -> None:
        """Back to the book. What is being written goes on."""
        self._put(stage="", again=dict(NOT_ASKED))

    # ---- the check -----------------------------------------------------------------------------
    def _want(self, e: "BookEntry") -> bool | None:
        """With the part files? None = nothing to choose (papers, a chapter file)."""
        if not self.b._can_make_parts(e):
            return None
        kept = self._picked.get(e.uid)
        if kept is not None and kept[1] == bool(self.b.settings.subsection_files):
            return kept[0]
        return self.b._parts_chosen(e)

    def _plan_files(self, e: "BookEntry", want: bool | None, choice: str = "") -> _Files:
        """Where the files go and how they are called. choice: what he answered about the files there."""
        b, f, plan = self.b, _Files(), e.plan
        path = plan.pdf_path
        there = b._book_dir_for(path, b._options(e, want))
        f.where = os.path.normpath(str(there))
        anchor = there.anchor
        f.reachable = not anchor or os.path.isdir(anchor)
        how = choice or b.settings.if_split
        if not f.reachable:
            f.cond, f.block, how = "unreachable", (W.FOLDER, f.where), "ask"
        else:
            try:
                other = bool(other_book_in(there, plan.fingerprint))
            except Busy:                                     # the export looks again, and says so
                other = False
            if other:
                f.cond = how = "other"
            elif _has_files(there):
                f.cond = how
        try:
            book_dir, jobs, o = b._jobs(e, "keep" if how == "other" else how, want)
            refused = page_edits_refused(plan, o, book_dir)
        except (_Refused, naming.PathTooLong) as ex:
            if f.reachable:
                f.block = (W.PATH_LONG, "") if isinstance(ex, naming.PathTooLong) else \
                    (W.REFUSED, str(ex).removesuffix(NOTHING_WRITTEN))
        else:
            f.where, f.preset = os.path.normpath(str(book_dir)), Preset(o.preset).value
            if refused and f.reachable:
                f.block = (W.MOVES, refused)
            for j in jobs:
                at = Path(j.folder) / f"{j.stem}.pdf"
                f.stems.append((j.stem, j.title))
                f.paths.append(str(at))
                f.names.append(at.relative_to(book_dir).as_posix())
            by_part = PartLayout(o.part_layout)
            f.last = sorted({n.rpartition("/")[0] for n, j in zip(f.names, jobs) if j.kind == "subsection"
                             and (by_part == PartLayout.PART or j.twin is not None)})
        if want and f.block[0] in (W.MOVES, W.PATH_LONG, W.REFUSED):
            f.parts_only = not self._plan_files(e, False, choice).block[0]
        return f

    # ---- only the parts he picks ----------------------------------------------------------------
    def _pick(self, e: "BookEntry") -> Picks | None:
        """His ticks, while "Only what I pick" is the card that is picked."""
        p = self._picks.get(e.uid)
        return p if p is not None and p.on and self.b._can_make_parts(e) else None

    def _pick_off(self, uid: int) -> None:
        if uid in self._picks:
            self._picks[uid].on = False                      # (his ticks stay, for when he comes back to it)

    def _picked_files(self, e: "BookEntry", p: Picks) -> _Files:
        """As _plan_files, for the parts he picked."""
        b, f = self.b, _Files()
        there = b._book_dir_for(e.plan.pdf_path, b._options(e, True))
        f.where = os.path.normpath(str(there / PICKED_FOLDER))
        f.reachable = not there.anchor or os.path.isdir(there.anchor)
        if not f.reachable:
            f.cond, f.block = "unreachable", (W.FOLDER, f.where)
            return f
        p.settle(self._to_pick)
        chosen = p.chosen(self._to_pick)
        if not chosen:
            return f
        try:
            folder, jobs, o = b._picked_jobs(e, [x.key for x in chosen], p.one_pdf, self._to_pick)
            refused = page_edits_refused(e.plan, o, folder)
        except (_Refused, naming.PathTooLong) as ex:
            f.block = (W.PATH_LONG, "") if isinstance(ex, naming.PathTooLong) else (W.REFUSED, str(ex).removesuffix(NOTHING_WRITTEN))
            return f
        f.where, f.preset = os.path.normpath(str(folder)), Preset(o.preset).value
        if refused:
            f.block = (W.MOVES, refused)
        for j in jobs:
            at = Path(j.folder) / f"{j.stem}.pdf"
            f.stems.append((j.stem, j.title))
            f.paths.append(str(at))
            f.names.append(at.relative_to(folder).as_posix())
        return f

    def _pick_rows(self, e: "BookEntry", p: Picks | None) -> dict[str, Any]:
        """The ticks, for the screen."""
        if p is None:
            return {"picking": False, "pickAs": [], "pickCols": [], "pickRows": [], "pickCount": 0}

        self._table = Table(self._to_pick)
        cols, rows = self._table.show(p, self._called)
        return {"picking": True, "pickAs": [{"id": i, "text": t, "on": (i == "kind") == p.one_pdf} for i, t in PICK_AS],
                "pickCols": cols, "pickRows": rows, "pickCount": len(p.chosen(self._to_pick))}

    def _called(self, x: Any) -> str:
        s = x.section
        return f"{s.number} {s.title}" if s.number and s.title and not x.after else self.b._name_of(s)

    def _tick(self, change: Any) -> None:
        e = self.b._entry()
        p = self._pick(e) if e is not None else None
        if self._d["stage"] == "check" and p is not None:
            change(p)
            self._setting()

    @Slot(int, int)
    def pickPress(self, r: int, c: int) -> None:
        """A square of the table; row -1 = that kind in every chapter, column -1 = every part of that chapter."""
        some = self._table.at(r, c)
        if some:
            self._tick(lambda p: p.press(some))

    @Slot()
    def pickAll(self) -> None:
        """Every part of the book, or nothing when something is ticked."""
        self._tick(lambda p: p.only([] if p.chosen(self._to_pick) else [x for x in self._to_pick if not x.whole] or self._to_pick))

    @Slot(int, int, result=str)
    def pickSaid(self, r: int, c: int) -> str:
        """What a square holds, in a line under the table."""
        some = self._table.at(r, c)
        if not some:
            return ""
        chapter, kind = self._called(some[0]), self._table.name(c) if c >= 0 else "every part"
        if r < 0:
            return f"{kind}: {W.files(len(some)).replace('file', 'chapter') if c == 0 else 'in every chapter'}"
        return f"{chapter}: {kind}" + (f", {' and '.join(W.span(x.first, x.last) for x in some[:3])}" if c >= 0 else "")

    @Slot(str)
    def pickSaveAs(self, what: str) -> None:
        self._tick(lambda p: setattr(p, "one_pdf", what == "kind"))

    def openOnly(self, what: str, find: Any) -> None:
        """The check with only one kind ("kind") or one part ("part") ticked: the right-click menus. find(part) = that one."""
        e = self.b._entry()
        if e is None or not e.has_plan:
            return self.open("")
        got = next((x for x in self.b._parts_to_pick(e) if find(x)), None)
        if got is None:
            self.b.message.emit("This part has no file of its own: it is left out, or its chapter is.")
            return
        self._to_pick = self.b._parts_to_pick(e)
        self._picks.setdefault(e.uid, Picks()).only(
            Table(self._to_pick).like(got) if what == "kind" else [got])
        self.open("")

    def _condition(self, e: "BookEntry") -> tuple[str, str]:
        """What stands in the way of this book, whatever is picked: the conditions of
        Backend._export_blocker, in its order, never by its words."""
        b = self.b
        if not e.has_plan:
            return W.NO_PLAN, ""
        if b._export_uid:
            x = b.entry_by_uid(b._export_uid)
            return W.RUNNING, book_short(x.name) if x else "A book"
        if not any(s.included for s in e.plan.sections):
            return W.NOTHING_TICKED, ""
        if not e.whole_file and b._files_to_write(e)[0] == 0:
            return W.FRONT_ONLY, ""
        wrong = e.plan.check()
        if wrong:
            return W.PROBLEM, wrong[0]
        if e.moves_off[1]:
            return W.MOVES, e.moves_off[1]
        if e.whole_file and not b._hand_parts(e):
            return (W.ALL_OUT if b._parts_out(e) else W.NO_LINES), ""
        left = b._export_blocker(e)                          # a new condition there is never passed over here
        return (W.REFUSED, left) if left else ("", "")

    def _show_check(self, e: "BookEntry") -> None:
        b, want = self.b, self._want(e)
        s = b.settings
        # (the plan as it is, at the speed of a copy: bookstate.files_key takes 0.1 s on a book of 300 parts)
        key = (e.uid, want, b._export_uid, e.parts_running, pickle.dumps(e.plan))
        p = self._pick(e)
        if key != self._key:                                 # what the files are made of differs: ask the exporter again
            self._key = key
            self._to_pick = b._parts_to_pick(e) if e.has_plan else []
            self._f = _Files() if not e.has_plan else self._picked_files(e, p) if p is not None else self._plan_files(e, want)
            self._files_model.set_rows(file_rows(zip(self._f.names, self._f.paths), self._f.last)[0])
        f = self._f
        self._cond = self._condition(e)
        if not self._cond[0] and not f.parts_only:
            self._cond = f.block
        choices = self._choices(e, want)
        n = len(f.names)
        if not n and p is None:                                            # the names cannot be told: the number still can
            n = b._hand_parts(e) if e.whole_file else b._files_to_write(e)[0] + (b._part_files_to_write(e, True) if want else 0)
        lines, checked = self._lines(e)
        why = W.blocker(*self._cond)[0] if self._cond[0] else W.blocker(*f.block)[0] if f.parts_only else ""
        if p is not None and not n and not why:
            why = W.PICK_NOTHING
        shows_parts = any(c["id"] == "both" and c["on"] for c in choices)
        self._put(
            stage="check", **self._pick_rows(e, p), next={"uid": 0, "name": ""}, choices=choices, fileCount=n, lines=lines,
            head={"title": W.head(checked and not why), "sub": book_short(e.name), "notes": []},
            layouts=[{"id": i, "text": t, "on": v.value == s.part_layout} for i, t, v in LAYOUTS] if shows_parts else [],
            where={"path": f.where, "note": W.where_note(f.cond, f.where), "chosen": bool(s.output_dir) and not e.whole_file,
                   "reachable": f.reachable, "other": False},
            foot=W.foot(f.preset, bool(s.bookmarks), bool(s.index_file) and not e.whole_file and p is None, float(s.max_mb or 0),
                        s.compression == Compression.LOOKS_IDENTICAL.value),
            main={"text": W.export_words(n), "keys": "Enter", "on": not why, "why": why})

    def _kinds(self, e: "BookEntry") -> str:
        """"16 chapters", "8 papers, 8 marking schemes": the files beside the parts."""
        s = self.b.settings
        secs = [x for x in e.plan.sections if x.included and (x.kind != SectionKind.FRONT_MATTER or s.include_front_matter)]
        n = {k: sum(1 for x in secs if (SectionKind.APPENDIX if is_back(x) else x.kind) == k) for k in SectionKind}
        inside = sum(1 for x in secs if x.kind == SectionKind.SAMPLE_PAPER and x.paired_with is not None
                     and any(e.plan.sections[x.paired_with] is y for y in secs)) if s.paper_layout == "combined" else 0
        return W.kinds(n[SectionKind.CHAPTER], n[SectionKind.SAMPLE_PAPER], n[SectionKind.MARKING_SCHEME] - inside,
                       n[SectionKind.APPENDIX], n[SectionKind.FRONT_MATTER],
                       combined=bool(inside) and inside == n[SectionKind.SAMPLE_PAPER])

    def _choices(self, e: "BookEntry", want: bool | None) -> list[dict[str, Any]]:
        b, s = self.b, self.b.settings
        if e.whole_file:
            n, out = b._hand_parts(e), b._parts_out(e)
            return [{"id": "file", "text": "The parts of this chapter file", "tail": f"{out} left out" if out else "",
                     "count": W.files(n), "on": True, "can": True}]
        own = b._files_to_write(e)[0]
        if want is None:
            schemes = any(x.included and x.kind == SectionKind.MARKING_SCHEME for x in e.plan.sections)
            return [{"id": "papers", "text": "Papers and marking schemes" if schemes else "Papers",
                     "tail": self._kinds(e), "count": W.files(own), "on": True, "can": True}]
        n, out = b._part_files_to_write(e, True), b._parts_out(e)
        twice = s.part_layout == PartLayout.BOTH.value
        looking = e.parts_running and not n
        can = bool(n) or e.parts_running
        both, only = W.tails(self._kinds(e), n // 2 if twice else n, out, twice=twice, bookmarks=bool(s.bookmarks), looking=looking)
        if not n and not out and not looking and any(x.subsections for x in e.plan.sections):
            both = W.NO_PART_FILE                            # (found, but bookmarks only, or in chapters left out)
        p, own_parts = self._pick(e), self._to_pick
        return [{"id": "both", "text": "Chapters and parts", "tail": both, "count": W.files(own + n) if n else "",
                 "on": bool(want and can) and p is None, "can": can},
                {"id": "chapters", "text": "Chapters only", "tail": only, "count": W.files(own), "on": not (want and can) and p is None, "can": True},
                {"id": "picked", "text": "Only what I pick", "tail": W.PICK_OWN if own_parts or p is not None else W.PICK_NONE,
                 "count": W.files(len(self._f.names)) if p is not None else "", "on": p is not None, "can": bool(own_parts)}]

    # ---- the lines ---------------------------------------------------------------------------------
    @staticmethod
    def _line(key: str, sign: str, strong: str = "", text: str = "", button: str = "", page: int = 0, tip: str = "") -> dict[str, Any]:
        return {"key": key, "sign": sign, "strong": strong, "text": text, "button": button, "page": page, "tip": tip}

    def _starts(self, e: "BookEntry") -> tuple[int, int, int]:
        """(starts not looked at, looked at, still a question)."""
        own = [s for s in e.plan.sections if s.included and s.kind != SectionKind.FRONT_MATTER]
        seen = sum(1 for s in own if chapterticks.looked(e, s))
        ask = sum(1 for s in own if s.certainty == Certainty.CHECK)
        return len(own) - seen - ask, seen, ask

    def _unread(self, e: "BookEntry") -> tuple[list[int], str, bool]:
        """(pages that could not be read, "chapter 13" of a single one, are they saved)."""
        plan = e.plan
        gone = {f.page for f in plan.fixes if f.kind == FixKind.DROP_BLANK and f.applied} | set(plan.page_edits.replaced)
        at = {p: workrows.holder(plan, p) for p in sorted({*(plan.unread or ()), *(plan.parts_unread or ())} - gone)}
        inside = [p for p, s in at.items() if s is not None and self._saved(s)]
        said = inside or list(at)
        place = workrows.called(e, at[said[0]]) if len(said) == 1 and at[said[0]] is not None else ""
        return said, place, bool(inside) or not at

    def _saved(self, s: Any) -> bool:
        return s.included and (s.kind != SectionKind.FRONT_MATTER or bool(self.b.settings.include_front_matter))

    def _not_saved(self, e: "BookEntry", parts: bool) -> list[str]:
        """What of the book is in no file, or has none of its own."""
        plan, b = e.plan, self.b
        if e.whole_file:
            return [W.part_out(r["name"], "this chapter") for r in partrows.rows_of(plan.sections[0], True, b._whole_pages(e))
                    if r["leftOut"]] if plan.sections else []
        out = [f"front {W.span(s.start_page, s.end_page)}" for s in plan.sections
               if s.kind == SectionKind.FRONT_MATTER and not self._saved(s)]
        out += [f"“{b._name_of(s)}”" for s in plan.sections if s.kind != SectionKind.FRONT_MATTER and not s.included]
        if parts:
            out += [W.part_out(r["name"], workrows.called(e, s)) for s in plan.sections if s.included and s.kind == SectionKind.CHAPTER
                    for r in partrows.rows_of(s, False, b._whole_pages(e)) if r["leftOut"] and r["cuts"]]
        kept = [s for s in plan.sections if self._saved(s)]
        drops = [f for f in plan.fixes if f.kind == FixKind.DROP_BLANK and f.applied and f.page not in plan.page_edits.replaced
                 and any(s.start_page <= f.page <= s.end_page for s in kept)]
        mine = sorted({f.page for f in drops if f.reason == LEFT_OUT_BY_YOU})
        return out + W.out_pages(mine, sorted({f.page for f in drops} - set(mine)))

    def _lines(self, e: "BookEntry") -> tuple[list[dict[str, Any]], bool]:
        """(the lines "Before you export", is everything checked)."""
        out, line = [], self._line
        if self._cond[0]:
            why, button = W.blocker(*self._cond)
            out.append(line("block", "unread", W.BLOCKED, why, button))
        elif self._f.parts_only:
            out.append(line("parts_block", "unread", W.PARTS_BLOCKED, W.blocker(*self._f.block)[0], "Chapters only"))
        if not e.has_plan:
            return out, False
        busy = not e.whole_file and (e.quality_running or e.parts_running or e.turns_checking)
        if not e.whole_file:
            if e.quality_running:
                out.append(line("running", "wait", text=W.running("checks", round(e.quality_progress * 100))))
            if e.parts_running:
                out.append(line("running_parts", "wait", text=W.running("parts")))
            elif e.turns_checking:
                out.append(line("running_turns", "wait", text=W.running("turns")))
        lost = [x for x, on in (("checks", not e.quality_running and not e.quality_done and not self.b._demo),
                                ("parts", e.parts_failed and not e.parts_running and self.b._can_make_parts(e))) if on] \
            if not e.whole_file else []
        out += [line("failed" if x == "checks" else "failed_parts", "check", text=W.failed(x)) for x in lost]
        n = e.needs_count()
        out.append(line("questions", "check", W.questions(n), "", "Answer them") if n else line("questions", "seen", text=W.questions(0)))
        left, seen, ask = (0, 0, 0) if e.whole_file else self._starts(e)
        said = W.starts(left, seen, ask)
        if said:
            out.append(line("starts", "new", said, "", "Look at them") if left else line("starts", "seen", text=said))
        pages, place, saved = self._unread(e)
        if pages or not (e.parts_running or e.whole_file):
            strong, text = W.unread(pages, place, saved)
            out.append(line("unread", "unread", strong, text, "Show it" if len(pages) == 1 else "Show the first", pages[0]) if pages
                       else line("unread", "seen", text=text))
        out += self._rescan_line(e)
        text, tip = W.not_saved(self._not_saved(e, bool(self._want(e))) if self._pick(e) is None else [])
        if text:
            out.append(line("notsaved", "page", text=text, button="" if e.whole_file else "All pages", tip=tip))
        return out, not (n or left or busy or lost)

    def _rescan_line(self, e: "BookEntry") -> list[dict[str, Any]]:
        rows = [r for r in self.b._rescan_rows(e) if not r["done"]]
        pages = sorted({r["page"] for r in rows})
        return [self._line("rescan", "check", text=W.rescan(pages, all(r["kind"] == "scan" for r in rows)), button="Show it" if len(pages) == 1 else "Show them",
                           page=pages[0])] if pages else []

    # ---- what he picks --------------------------------------------------------------------------------
    @Slot(str)
    def pick(self, what: str) -> None:
        e = self.b._entry()
        if self._d["stage"] != "check" or e is None or what not in ("both", "chapters", "picked"):
            return
        if not any(c["id"] == what and c["can"] and not c["on"] for c in self._d["choices"]):
            return
        if what == "picked":
            self._picks.setdefault(e.uid, Picks()).on = True
            return self._setting()
        self._pick_off(e.uid)
        parts = what == "both"
        self._picked[e.uid] = (parts, parts)                 # (lines he drew mean parts whatever the setting says)
        self._busy = True
        try:
            if parts != bool(self.b.settings.subsection_files):
                self.b.setSubsectionFiles(parts)
        finally:
            self._busy = False
        self._setting()

    @Slot(str)
    def layout(self, what: str) -> None:
        i = next((i for i, x in enumerate(LAYOUTS) if x[0] == what), -1)
        if self._d["stage"] == "check" and i >= 0 and LAYOUTS[i][2].value != self.b.settings.part_layout:
            self.b.setPartLayout(i)

    @Slot()
    def besideBook(self) -> None:
        self.b.useBesideBook()

    # ---- writing one book ---------------------------------------------------------------------------------
    @Slot()
    def go(self) -> None:
        """The big button of the screen in front."""
        stage, main = self._d["stage"], self._d["main"]
        if stage in ("", "writing", "allWriting"):
            return
        if not main["on"]:
            if main["why"]:
                self.b.message.emit(main["why"])
            return
        if stage == "check":
            self._begin("")
        elif stage == "all":
            self._begin_all()
        elif stage == "done" and self._last and self._last["status"] != "done":
            self.open("")
        else:
            self.nextBook()

    def _begin(self, answer: str) -> None:
        """Hand the book to the export; it begins, asks about the files there, or says why not."""
        b, e = self.b, self.b._entry()
        if e is None or e.uid != self._uid:
            return self.close()
        p = self._pick(e)
        if p is not None and not answer:
            return self._begin_picked(e, p)
        want = self._want(e)
        f = self._plan_files(e, want, answer) if answer else self._f
        facts = b._existing if answer else None
        if answer == "missing" and facts:
            gone = {os.path.normcase(str(p)) for p in facts["missing"]}
            keep = [i for i, p in enumerate(f.paths) if os.path.normcase(p) in gone]
            f.stems, f.paths, f.names = ([x[i] for i in keep] for x in (f.stems, f.paths, f.names))
        self._busy, b._existing = True, None
        try:
            if answer:
                b._chapters_only = want is False             # (as exportChecked left it)
                {"keep": b.exportKeepBoth, "replace": b.exportReplace, "missing": b.exportMissing}[answer]()
            else:
                b.exportChecked(want is not False)
        finally:
            self._busy = False
        if want is not None:                                 # "Chapters only" stays picked although lines of his own are there
            self._picked[e.uid] = (want, bool(b.settings.subsection_files))
        if b._export_uid == e.uid:
            rows, at = file_rows(zip(f.names, f.paths), f.last)
            self._run = _Run(e.uid, book_short(e.name), f, rows, at, dict(self._d), self._not_saved(e, bool(want)),
                             only_missing=answer == "missing")
            self._on_progress()
            self._show_writing()
        elif b._existing is not None:
            self._put(again=self._again(e, b._existing, want))
            self.asked.emit()
        else:                                                # refused, and why was said: the check shows how it is now
            self._setting()

    def _begin_picked(self, e: "BookEntry", p: Picks) -> None:
        f = self._f
        self._busy = True
        try:
            self.b.exportPicked([x.key for x in p.chosen(self._to_pick)], p.one_pdf)
        finally:
            self._busy = False
        if self.b._export_uid != e.uid:                      # refused, and why was said
            return self._setting()
        rows, at = file_rows(zip(f.names, f.paths), f.last)
        self._run = _Run(e.uid, book_short(e.name), f, rows, at, dict(self._d), picked=True, as_kind=p.one_pdf)
        self._on_progress()
        self._show_writing()

    def _again(self, e: "BookEntry", facts: dict[str, Any], want: bool | None) -> dict[str, Any]:
        keep, _o = self.b._resolve_existing(e.plan.pdf_path, self.b._options(e, want), "keep")
        out = {"on": True, "folder": facts["folder"], "keepName": Path(keep).name, "why": facts["why"]}
        for name in ("over", "changed", "gone", "missing"):
            out[name], out[name + "Names"] = len(facts[name]), [p.name for p in facts[name][:4]]
        if not facts["listed"]:
            out["over"] = -1                                 # what Replace does could not be listed
        return out

    @Slot(str)
    def answer(self, what: str) -> None:
        if not self._d["again"]["on"]:
            return
        self._put(again=dict(NOT_ASKED))
        if what in ("keep", "replace", "missing"):
            self._begin(what)

    @Slot()
    def stop(self) -> None:
        if self.b._export_uid:
            if self._run is not None:
                self._run.stopping = True
            self.b.cancelExport()
            self._on_progress()

    def _show_writing(self) -> None:
        """What the check showed when the writing began stays on the screen while it goes on."""
        r = self._run
        same = {k: v for k, v in r.data.items() if k in ("head", "choices", "layouts", "foot", "lines", "main", "next")}
        self._put(**same, stage="writing", again=dict(NOT_ASKED), fileCount=len(r.files.names),
                  where={**r.data["where"], "path": r.files.where, "note": ""})
        self._mark_row()

    def _mark_row(self) -> None:
        """The name being written is bold. (The list is another book's while he looks at that.)"""
        r = self._run
        if r is None or self._d["stage"] != "writing":
            return
        row = r.at_row[r.n] if r.n < len(r.at_row) else -1
        self._files_model.set_rows([{**x, "now": True} if i == row else x for i, x in enumerate(r.rows)])

    def _on_progress(self) -> None:
        r, b = self._run, self.b
        if self._shut or r is None or not b._export_uid:
            return
        f, text = float(b._export_progress), str(b._export_stage)
        if r.todo:
            k = r.todo.index(b._export_uid) if b._export_uid in r.todo else 0
            new = {"f": (k + f) / len(r.todo), "text": W.writing_book(k + 1, len(r.todo), r.names.get(b._export_uid, "")), "tip": text,
                   "row": -1}
            sizes = [max(1, r.pages.get(uid, 1)) for uid in r.todo]
            share = (sum(sizes[:k]) + sizes[k] * f) / sum(sizes)
        else:
            share = f
            stems, was = r.files.stems, r.n
            # the words of the export begin with the file's name, or the chapter's title: look onward from the last one found
            # (one stem can be in two folders); none = still that one
            r.n = next((i for i in range(r.n, len(stems)) if any(text == x or text.startswith(x + ":") for x in stems[i] if x)), r.n)
            if r.n != was:
                self._mark_row()
            new = {"f": f, "text": W.writing(r.n + 1, len(stems)), "tip": stems[r.n][0] + ".pdf" if stems else "",
                   "row": r.at_row[r.n] if r.n < len(r.at_row) else -1}
        new["stopping"] = r.stopping
        new["left"] = "" if r.stopping else r.clock.tell(share)
        if r.stopping:
            new["text"] = W.STOPPING
        if new != self._progress:
            self._progress = new
            self.moved.emit()

    # ---- it ended -----------------------------------------------------------------------------------------------
    def _export_changed(self) -> None:
        if self._shut:
            return
        got = self.b._last_result
        if got is not None and got is not self._seen:
            self._seen = got
            uid, result, note, _parts = got
            if self._run is not None and self._run.todo:
                self._run.results[uid] = (result, note)
            elif not self.b._batch_running:
                self._ended(uid, result, note)
        if self._run is not None and self._run.todo:
            self._on_progress()
        self._follow()

    def _ended(self, uid: int, result: Any, note: str) -> None:
        r, self._run = self._run, None
        e = self.b.entry_by_uid(uid)
        status = "done" if result.status == ExportStatus.DONE else "cancelled" if result.status == ExportStatus.CANCELLED else "failed"
        name = r.name if r else book_short(e.name) if e else ""
        made = [(f.name, str(f.path)) for f in result.files]
        parts = sum(1 for f in result.files if f.kind == "subsection" and not f.same_as)
        chapters = self._kinds(e) if e is not None and len(made) > parts and not (r and r.only_missing) else ""
        title, sub = W.result(status, len(made), chapters, 0 if r and r.as_kind else parts, name)
        notes = W.result_notes(removed=len(result.removed), kept=int(result.kept or 0), only_missing=bool(r and r.only_missing),
                               note=note) if status == "done" else W.stopped_notes(status, result.message, len(made))
        folder = os.path.normpath(str(result.out_dir)) if result.out_dir else r.files.where if r else ""
        there = os.path.isdir(folder)
        lines = [self._line(f"warning{i}", "unread", text=W.sentence(w)) for i, w in enumerate(result.warnings)]
        saved_not, tip = W.not_saved(r.not_saved if r else [])
        last_dirs = [n.rpartition("/")[0] for n in r.files.last] if r else []
        self._last = {
            "uid": uid, "status": status, "warnings": lines, "made": file_rows(made, r.files.last if r else last_dirs)[0],
            "not_saved": [self._line("notsaved", "page", text=saved_not, button="All pages", tip=tip)] if saved_not else [],
            "head": {"title": title, "sub": sub, "notes": notes}, "fileCount": len(made),
            "where": {"path": folder, "note": "", "chosen": False, "reachable": there,
                      # a file that could not be written, or a folder that is not there: another one may do
                      "other": status == "failed" and (not there or result.message.startswith("Could not write"))}}
        self._ended_words(W.last_text(status, len(made)), W.notice(status, len(made), name), "writing", uid)

    def _ended_words(self, last: str, notice: str, stage: str, uid: int) -> None:
        """Finished is shown where he waited for it; else a notice, and "Last export" in the bar."""
        if self._d["stage"] == stage and self._uid == uid:
            self._put(lastText=last, lastUnseen=False)
            self._show_last()
        else:
            self._put(lastText=last, lastUnseen=self._d["takes"])
            if self._d["takes"]:
                self.b.message.emit(notice)

    def _next(self) -> dict[str, Any]:
        """The book after the one in front (then from the top) that has its chapters and is not exported as it stands."""
        es = self.b._entries
        at = self.b._book if 0 <= self.b._book < len(es) else -1
        for e in es[at + 1:] + es[:max(at, 0)]:
            if e.has_plan and not e.running and not (e.exported_to and not e.unexported):
                return {"uid": e.uid, "name": book_short(e.name)}
        return {"uid": 0, "name": ""}

    def _show_last(self) -> None:
        d = self._last
        if d is None:
            return self.close()
        nxt = self._next() if d["status"] == "done" else {"uid": 0, "name": ""}
        text = W.TRY_AGAIN if d["status"] != "done" else nxt["name"] or W.ADD_BOOK
        new = {"head": d["head"], "next": nxt, "main": {"text": text, "keys": "Enter", "on": True, "why": ""}, "again": dict(NOT_ASKED),
               "fileCount": d["fileCount"], "where": d["where"]}
        if "books" in d:
            self._books_model.set_rows(d["books"])
            self._put(stage="allDone", lines=[], **new)
            return
        self._files_model.set_rows(d["made"])
        self._put(stage="done", lines=self._done_lines(d, self.b.entry_by_uid(d["uid"])), **new)

    def _done_lines(self, d: dict[str, Any], e: "BookEntry | None") -> list[dict[str, Any]]:
        out, line = list(d["warnings"]), self._line
        checked = e is not None and e.has_plan and (e.whole_file or e.quality_done and not e.parts_failed and not e.turns_checking)
        if e is not None and e.has_plan:
            pages, place, saved = self._unread(e)
            if pages:
                strong, text = W.unread(pages, place, saved, after=True)
                out.append(line("unread", "unread", strong, text, "Show it" if len(pages) == 1 else "Show the first", pages[0]))
            n = e.needs_count()
            if n:
                out.append(line("questions", "check", text=W.questions(n, after=True), button="Answer them"))
            left = 0 if e.whole_file else self._starts(e)[0]
            if left:
                out.append(line("starts", "new", text=W.starts(left, 0, 0), button="Look at them"))
            out += self._rescan_line(e)          # ("Nothing" was said here while the bar counted five, 2 Jan 2027)
        out += d["not_saved"]
        if d["status"] == "done":
            if not out and checked:
                out.append(line("nothing", "seen", text=W.NOTHING))
            if not d["warnings"]:
                out.append(line("samples", "seen", text=W.SAMPLES))
        return out

    @Slot()
    def showLast(self) -> None:
        """"Last export" in the bar: Finished again, with its book in front."""
        d = self._last
        if d is None:
            return
        i = next((i for i, e in enumerate(self.b._entries) if e.uid == d["uid"]), -1) if "books" not in d else -1
        if i >= 0 and i != self.b._book:
            self.b.selectBook(i)
        e = self.b._entry()
        self._uid = e.uid if e else 0
        self._put(lastUnseen=False)
        self._show_last()

    @Slot()
    def nextBook(self) -> None:
        uid = self._d["next"]["uid"]
        i = next((i for i, e in enumerate(self.b._entries) if e.uid == uid), -1)
        self.close()
        if i >= 0:
            self.b.selectBook(i)

    # ---- every book that is ready ----------------------------------------------------------------------------------
    @Slot()
    def openAll(self) -> None:
        e = self.b._entry()
        self._uid = e.uid if e else 0
        if self._run is not None and self._run.todo and self.b._export_uid:
            return self._show_writing_all()
        self._show_all()

    def _why_out(self, e: "BookEntry") -> str:
        code, detail = self.b._left_out_of_run(e)
        if code == batchwords.BLOCKED and detail != RECORD_BUSY:
            cond = self._condition(e)
            detail = W.blocker(*cond)[0] if cond[0] else detail
        return W.left_out(code, detail) if code else ""

    def _book_row(self, uid: int, name: str, **kw: Any) -> dict[str, Any]:
        return {"uid": uid, "name": name, "count": "", "where": "", "why": "", "ok": False, "notes": [], **kw}

    def _show_all(self) -> None:
        rows = []
        for e in self.b._entries:
            why, name = self._why_out(e), book_short(e.name)
            if not why:
                f = self._plan_files(e, self.b._parts_chosen(e) if self.b._can_make_parts(e) else None)
                why = W.blocker(*f.block)[0] if f.block[0] else ""
            rows.append(self._book_row(e.uid, name, why=why) if why else
                        self._book_row(e.uid, name, count=W.files(len(f.names)), where=f.where, ok=True))
        self._books_model.set_rows(rows)
        n = sum(1 for r in rows if r["ok"])
        x = self.b.entry_by_uid(self.b._export_uid) if self.b._export_uid else None
        why = W.blocker(W.RUNNING, book_short(x.name))[0] if x else ""
        self._put(stage="all", head={"title": W.ready(n), "sub": "", "notes": []}, lines=[], next={"uid": 0, "name": ""},
                  again=dict(NOT_ASKED), fileCount=0, main={"text": W.export_books(n), "keys": "Enter", "on": bool(n) and not x, "why": why})

    def _begin_all(self) -> None:
        b, rows = self.b, list(self._books_model.rows)
        self._busy = True
        try:
            b.exportAllReady()
        finally:
            self._busy = False
        if not b._batch_running or not b._export_uid:        # (why was said)
            return self._show_all()
        todo = [b._export_uid, *b._batch]
        self._run = _Run(0, "", _Files(), todo=todo, names={r["uid"]: r["name"] for r in rows}, skipped=[r for r in rows if r["uid"] not in todo],
                         pages={e.uid: e.plan.page_count for e in b._entries if e.uid in todo and e.has_plan})
        self._on_progress()
        self._show_writing_all()

    def _show_writing_all(self) -> None:
        self._put(stage="allWriting", main={"text": "", "keys": "", "on": False, "why": ""})

    def _batch_finished(self, _text: str) -> None:
        r, self._run = self._run, None
        if self._shut or r is None or not r.todo:
            return
        bad, good, files = [], [], 0
        for uid in r.todo:
            e, name = self.b.entry_by_uid(uid), r.names.get(uid, "")
            if uid not in r.results:                         # it was not begun
                if e is not None:
                    bad.append(self._book_row(uid, name, why=W.NOT_BEGUN if r.stopping else W.CHANGED_MEANWHILE))
                continue
            result, note = r.results[uid]
            n, folder = len(result.files), os.path.normpath(str(result.out_dir)) if result.out_dir else ""
            if result.status != ExportStatus.DONE:
                status = "cancelled" if result.status == ExportStatus.CANCELLED else "failed"
                bad.append(self._book_row(uid, name, where=folder, why=" ".join(
                    ([W.result(status, 0, "", 0, "")[0] + "."] if status == "cancelled" else []) + W.stopped_notes(status, result.message, n))))
                continue
            files += n
            good.append(self._book_row(uid, name, count=W.files(n), where=folder, ok=True, notes=[
                W.sentence(x) for x in W.result_notes(removed=len(result.removed), kept=int(result.kept or 0))
                + batchwords.notes_of(result, note)]))
        e = self.b._entry()
        self._last = {"uid": 0, "status": "done", "books": bad + good + r.skipped, "fileCount": files,
                      "where": {"path": "", "note": "", "chosen": False, "reachable": True, "other": False},
                      "head": {"title": W.books_written(len(good)), "sub": f"{W.files(files)} in all" if good else "", "notes": []}}
        self._ended_words(W.last_text("done", files, len(good)), W.notice_all(len(good), len(bad)), "allWriting",
                          e.uid if e else 0)

    # ---- a line's button, the menus ------------------------------------------------------------------------------------
    @Slot(str)
    def line(self, key: str) -> None:
        got = next((x for x in self._d["lines"] if x["key"] == key), None)
        if got is None or not got["button"]:
            return
        if key == "parts_block":
            return self.pick("chapters")
        cond = self._cond[0] if key == "block" else ""
        if cond in (W.FOLDER, W.PATH_LONG):
            return self.goPlace.emit("folder")
        if cond == W.FRONT_ONLY:
            return self.b.setIncludeFrontMatter(True)
        if cond == W.NOTHING_TICKED:
            return self._put_all_back()
        self.close()
        if key == "questions" or cond == W.PROBLEM:
            self.b.workVm.openNeed()
        elif key == "starts":
            self.b.workVm.openLook()
        elif key == "unread":
            self._show_page(got["page"])
        else:
            self.goPlace.emit("badPages" if key == "rescan" else "allPages")

    def _show_page(self, page: int) -> None:
        show = getattr(self.b.workVm, "showPage", None)
        if show is not None:
            show(page)
        else:
            self.b.showInAllPages(page)

    def _put_all_back(self) -> None:
        """Every chapter was left out: all of them are saved again, in one Undo step."""
        b, e = self.b, self.b._entry()
        if e is None or b._exporting_now(e):
            return
        b._remember("putting every chapter back")
        for s in e.plan.sections:
            s.included = s.included or s.kind != SectionKind.FRONT_MATTER
        b._refresh_plan()
        b.selectedSectionChanged.emit()

    @Slot(str)
    def openFolder(self, path: str) -> None:
        path = path or self._d["where"]["path"]
        folder = path if os.path.isdir(path) else os.path.dirname(path) if path.lower().endswith(".pdf") else ""
        if folder and os.path.isdir(folder):
            self.b._open_folder(folder)
        else:
            self.b.message.emit("The folder is not there yet: the export makes it.")

    @Slot(str, int, result=list)
    def menu(self, where: str, row: int) -> list:
        """The right-click menu of: "files" | "where" | "line" | "book" | "" (anywhere else)."""
        stage, d = self._d["stage"], self._d
        self._menu_path = d["where"]["path"]
        if where == "files" and 0 <= row < self._files_model.count:
            path = self._files_model.rows[row]["path"]
            self._menu_path = path if self._files_model.rows[row]["folder"] else os.path.dirname(path)
            return [self._folder_entry()]
        if where == "pick":
            return self._pick_menu(row)
        if where == "book" and 0 <= row < self._books_model.count:
            r = self._books_model.rows[row]
            self._menu_path = r["where"]
            return [_entry(f"book:{r['uid']}", "Open this book", on=self.b.entry_by_uid(r["uid"]) is not None), self._folder_entry()]
        places = [self._folder_entry(), _entry("choose", "Another folder", on=stage != "writing"),
                  _entry("beside", "Beside the book", on=bool(d["where"]["chosen"]) and stage == "check")]
        if where == "where":
            return [*places, dict(LINE), _entry("settings", "Output settings")]
        if where == "line" and 0 <= row < len(d["lines"]) and d["lines"][row]["button"]:
            x = d["lines"][row]
            return [_entry(f"line:{x['key']}", x["button"])]
        out = [_entry("stop", "Stop", on=not self._progress["stopping"])] if stage in ("writing", "allWriting") else \
            [_entry("go", d["main"]["text"], "Enter", d["main"]["on"])] if d["main"]["text"] not in ("", W.ADD_BOOK) else []
        out += [_entry("close", "Back to checking", "Esc"), dict(LINE), _entry("settings", "Output settings")]
        return out if stage.startswith("all") else [*out, self._folder_entry()]

    def _pick_menu(self, at: int) -> list:
        """On a square: `at` = (row + 1) * 1000 + column + 1. Where a chapter has the kind twice, each one by itself too."""
        r, c = at // 1000 - 1, at % 1000 - 1
        some, p = self._table.at(r, c), self._pick(self.b._entry())
        if not some or p is None:
            return []
        on = all(p.has(x) for x in some)
        text = "this kind, in every chapter" if r < 0 else "this chapter's parts" if c < 0 else "this"
        if r < 0 and c == 0:
            text = "the whole chapters"
        out = [_entry(f"pick:{at}", "Untick it" if on else "Tick it", "Space"), _entry(f"pickOnly:{at}", f"Only {text}")]
        if r >= 0 and c > 0 and len(some) > 1:
            out += [dict(LINE), *(_entry(f"pickOne:{self._to_pick.index(x)}", f"{'Untick' if p.has(x) else 'Tick'} {x.name}, {W.span(x.first, x.last)}")
                                  for x in some)]
        return [*out, dict(LINE), _entry("pickAll", "Untick all" if p.chosen(self._to_pick) else "Tick every part")]

    def _pick_do(self, what: str, n: int) -> None:
        if what == "pickOne":
            if 0 <= n < len(self._to_pick):
                self._tick(lambda p: p.press([self._to_pick[n]]))
            return
        r, c = n // 1000 - 1, n % 1000 - 1
        some = self._table.at(r, c)
        if what == "pick":
            self.pickPress(r, c)
        elif some:
            self._tick(lambda p: p.only(some))

    def _folder_entry(self) -> dict[str, Any]:
        return _entry("folder", "Open the folder", "O" if self._d["stage"] == "done" else "", os.path.isdir(self._menu_path))

    @Slot(str)
    def menuDo(self, what: str) -> None:
        if what.startswith("line:"):
            self.line(what[5:])
        elif what == "pickAll":
            self.pickAll()
        elif what.partition(":")[0] in ("pick", "pickOnly", "pickOne"):
            self._pick_do(what.partition(":")[0], int(what.partition(":")[2]))
        elif what.startswith("book:"):
            i = next((i for i, e in enumerate(self.b._entries) if str(e.uid) == what[5:]), -1)
            if i >= 0:
                self.close()
                self.b.selectBook(i)
        elif what in ("choose", "settings"):
            self.goPlace.emit("folder" if what == "choose" else what)
        elif what in ("go", "stop", "close", "beside"):
            {"go": self.go, "stop": self.stop, "close": self.close, "beside": self.besideBook}[what]()
        elif what == "folder":
            self.openFolder(self._menu_path)
