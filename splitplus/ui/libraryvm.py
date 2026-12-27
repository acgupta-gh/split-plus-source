"""View-models for the book library: "Add folder" (scan on a worker thread),
the split History, and the short names / groups the left panel shows.

No plan logic here; scanning, duplicate checks and the history file are
splitplus.library's. This only runs them off the screen's thread and turns
their results into rows.
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from splitplus.library import NOT_DOWNLOADED, inside, parse_coc_name, sort_key
from splitplus.log import get_logger
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.workers import Lane

if TYPE_CHECKING:
    from splitplus.ui.models import Backend

log = get_logger(__name__)

OTHER_GROUP = "Other books"


# ---------------------------------------------------------------- names

def book_group(name_or_path: str) -> str:
    """'12A · Textbook' for his COC names, else 'Other books'."""
    info = parse_coc_name(name_or_path)
    return f"{info.klass} · {info.type_name}" if info else OTHER_GROUP


def book_short(name_or_path: str) -> str:
    """'ABC 2025-26 · Vol 3' for his COC names (the group says class and type), else the name."""
    info = parse_coc_name(name_or_path)
    if not info:
        return Path(str(name_or_path)).stem if str(name_or_path).lower().endswith(".pdf") else str(name_or_path)
    parts = [info.publisher] + ([info.year] if info.year else [])
    text = " ".join(parts)
    if info.volume is not None:
        text += f" · Vol {info.volume}"
    if info.copy:
        text += f" (copy {info.copy})"
    return text


def group_order(name_or_path: str) -> tuple:
    """COC books by class / type / publisher / year / volume; other books after them."""
    return sort_key(name_or_path if str(name_or_path).lower().endswith(".pdf") else f"{name_or_path}.pdf")


def _mb(size: int) -> str:
    return f"{size / 1_048_576:.0f} MB" if size >= 1_048_576 else f"{max(1, size // 1024)} KB"


# ---------------------------------------------------------------- Add folder

class FolderScan(QObject):
    """One folder scan at a time: listing, page counts and duplicate checks on a
    worker thread, then a list he ticks before the chosen books are added."""

    changed = Signal()
    ready = Signal()          # the list is ready to choose from

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self._b = backend
        self._lane = Lane("folder-scan")
        self._model = DictListModel(["index", "name", "title", "group", "detail", "note", "warn",
                                     "checked", "enabled"], self)
        self._state = ""          # "" / "scanning" / "done" / "cancelled"
        self._folder = ""
        self._progress = 0.0
        self._text = ""
        self._books: list = []    # ScanEntry
        self._checked: list[bool] = []
        self._cancel = threading.Event()
        self._gen = 0
        self._summary = ""

    model = Property(QObject, lambda s: s._model, constant=True)
    state = Property(str, lambda s: s._state, notify=changed)
    folder = Property(str, lambda s: s._folder, notify=changed)
    progress = Property(float, lambda s: s._progress, notify=changed)
    text = Property(str, lambda s: s._text, notify=changed)
    count = Property(int, lambda s: len(s._books), notify=changed)
    chosenCount = Property(int, lambda s: sum(s._checked), notify=changed)
    summary = Property(str, lambda s: s._summary, notify=changed)

    @Slot("QVariant")
    def start(self, url) -> None:
        if isinstance(url, QUrl):
            folder = url.toLocalFile()
        else:
            folder = QUrl(str(url)).toLocalFile() or str(url)
        if not folder or not os.path.isdir(folder):
            self._b.message.emit("That folder could not be opened.")
            return
        if self._state == "scanning":
            self._cancel.set()
        self._gen += 1
        gen = self._gen
        self._cancel = threading.Event()
        cancel = self._cancel
        self._folder = os.path.normpath(folder)
        self._state, self._progress, self._text = "scanning", 0.0, "Looking for PDF books…"
        self._books, self._checked, self._summary = [], [], ""
        self._model.set_rows([])
        self.changed.emit()
        current = self._b.listed_paths()
        lib = self._b.library()
        last = [0.0]

        def progress(f: float, text: str) -> None:
            now = time.monotonic()
            if now - last[0] < 0.1:
                return
            last[0] = now

            def show():
                if gen == self._gen and self._state == "scanning":
                    self._progress, self._text = float(f), str(text)
                    self.changed.emit()
            self._b._post(show)

        def job():
            from splitplus.library import scan_folder
            try:
                res = scan_folder(self._folder, cancel=cancel.is_set, progress=progress,
                                  current_list=current, library=lib, use_history=lib is not None)
            except Exception as ex:  # noqa: BLE001  a scan must never take the window down
                log.exception("folder scan failed", extra={"folder": self._folder})
                self._b._post(lambda: self._failed(gen, str(ex)))
                return
            self._b._post(lambda: self._done(gen, res))

        self._lane.submit(job)

    def _failed(self, gen: int, why: str) -> None:
        if gen != self._gen:
            return
        self._state, self._text = "", ""
        self.changed.emit()
        self._b.message.emit(f"The folder could not be read: {why}")

    def _done(self, gen: int, res) -> None:
        if gen != self._gen:
            return
        if res.cancelled:
            self._state, self._text = "cancelled", ""
            self.changed.emit()
            return
        self._books = list(res.books)
        self._checked = [self._default_choice(e) for e in self._books]
        n_dup = sum(1 for e in self._books if e.duplicate is not None)
        n_cloud = len(res.not_downloaded())
        parts = [f"{len(self._books)} PDF" + ("" if len(self._books) == 1 else "s")]
        if n_dup:
            parts.append(f"{n_dup} already in the list, copies or split before")
        if n_cloud:
            parts.append(f"{n_cloud} not downloaded")
        n_split = sum(1 for e in self._books if e.split_of)
        if n_split:
            parts.append(f"{n_split} from earlier splits, not ticked")
        if res.skipped_folders:
            parts.append(f"{len(res.skipped_folders)} _Duplicates folder(s) skipped")
        if res.timed_out:
            parts.append("the listing stopped at its time limit, so some may be missing")
        self._summary = "; ".join(parts) + "."
        self._state, self._progress, self._text = "done", 1.0, ""
        self._refresh()
        self.changed.emit()
        self.ready.emit()

    @staticmethod
    def _default_choice(e) -> bool:
        # a file of an earlier split (chapter, part, index) is shown, unticked: added, it opens
        # as a chapter file to cut into parts, and a folder of them is not what he came for
        return e.status == "ready" and e.duplicate is None and not e.cloud_only and not e.split_of

    def _refresh(self) -> None:
        rows = []
        for i, e in enumerate(self._books):
            bits = []
            if e.page_count:
                bits.append(f"{e.page_count} pages")
            bits.append(_mb(e.size))
            parent = os.path.dirname(e.relative)
            if parent:
                bits.append(parent)
            note, warn = "", False
            if e.split_of:
                note = f"A split of {e.split_of}: added, it opens as a chapter file to cut into parts"
            elif e.duplicate is not None:
                note, warn = e.duplicate.message[0].upper() + e.duplicate.message[1:], True
                if e.duplicate.also:
                    note += f"; {e.duplicate.also}"
            elif e.cloud_only:
                note = "Not downloaded: OneDrive fetches it when it is added"
            elif e.status not in ("ready", "not checked"):
                note, warn = e.status[0].upper() + e.status[1:], True
            rows.append({"index": i, "name": e.name, "title": book_short(e.name), "group": book_group(e.name),
                         "detail": " · ".join(bits), "note": note, "warn": warn,
                         "checked": self._checked[i],
                         "enabled": e.status in ("ready", NOT_DOWNLOADED)})
        self._model.set_rows(rows)

    @Slot(int)
    def toggle(self, i: int) -> None:
        if 0 <= i < len(self._books) and self._model.rows[i]["enabled"]:
            self._checked[i] = not self._checked[i]
            self._refresh()
            self.changed.emit()

    @Slot(bool)
    def setAll(self, on: bool) -> None:
        for i, row in enumerate(self._model.rows):
            if row["enabled"]:
                self._checked[i] = bool(on) and self._books[i].duplicate is None and not self._books[i].split_of
        self._refresh()
        self.changed.emit()

    @Slot()
    def cancel(self) -> None:
        if self._state == "scanning":
            self._cancel.set()
            self._text = "Stopping…"
            self.changed.emit()

    @Slot()
    def addChosen(self) -> None:
        paths = [e.path for e, on in zip(self._books, self._checked) if on]
        self.close()
        if paths:
            self._b.add_paths(paths, chosen=True)

    @Slot()
    def close(self) -> None:
        self._gen += 1
        self._cancel.set()
        self._state, self._books, self._checked, self._summary, self._text = "", [], [], "", ""
        self._model.set_rows([])
        self.changed.emit()

    def shutdown(self) -> None:
        self._cancel.set()
        self._lane.stop()


# ---------------------------------------------------------------- History

RECENT = 5   # newest splits shown on the empty start screen
LINES = 5    # chapters and parts shown under one book; then "and n more"
LOOK_AGAIN_S = 3.0     # while he types, the records' times are looked at again this often at most


def _pages(line: inside.Line) -> str:
    said = [str(a) if a == b else f"{a}–{b}" for a, b in line.pages[:3]]
    if not said:
        return ""
    one = len(line.pages) == 1 and line.pages[0][0] == line.pages[0][1]
    return ("p. " if one else "pp. ") + ", ".join(said) + ("…" if len(line.pages) > 3 else "")


class History(QObject):
    """Past splits from splitplus.library's history.

    `_records` is every split, newest first; each row's "index" points into it,
    whatever the search box and the sort show (so a row's buttons always act on
    that row's split). `model` = the rows shown; `recent` = the newest few, for
    the start screen.

    The search also finds chapters and parts inside the books (library/inside.py). Their records
    are read on a worker thread, from the first search on, and kept; the words are looked up in
    memory. A folder split into more than once holds one record, its newest split's, so only
    that row has lines."""

    changed = Signal()

    _KEYS = ["index", "name", "title", "group", "dateText", "filesText", "folder", "exists", "lines", "more"]

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self._b = backend
        self._model = DictListModel(self._KEYS, self)
        self._recent = DictListModel(self._KEYS, self)
        self._records: list = []
        self._rows: list[dict[str, Any]] = []      # one per record, same order as _records
        self._filter = ""
        self._by_name = False
        self._holders: dict[int, str] = {}         # record -> its folder's key, for the newest split into it
        self._folders: list[str] = []
        self._homeless: list[str] = []             # books whose split has no folder on record
        self._texts: dict[int, inside.Text] = {}   # each book's own name, as it is searched
        self._insides = inside.Insides()           # the worker's
        self._known = inside.Known()               # ... and what it told this thread
        self._complete = False                     # every record was looked at once
        self._looking = self._stale = False
        self._looked = 0.0
        self._there: dict[tuple, int] = {}         # a line's files -> which of them is on the disk, -1 = none
        self._on_show: list[inside.Line] = []
        self._gen = 0                              # of the search text: an answer to an older one is dropped
        self._lane: Lane | None = None             # made at the first search
        self._closed = threading.Event()

    model = Property(QObject, lambda s: s._model, constant=True)
    recent = Property(QObject, lambda s: s._recent, constant=True)
    count = Property(int, lambda s: len(s._records), notify=changed)
    shownCount = Property(int, lambda s: s._model.rowCount(), notify=changed)
    filterText = Property(str, lambda s: s._filter, notify=changed)
    sortByName = Property(bool, lambda s: s._by_name, notify=changed)
    # the first look inside the books is under way: "no match" cannot be said yet
    looking = Property(bool, lambda s: s._searches_inside() and not s._complete, notify=changed)
    insideText = Property(str, lambda s: s._inside_text(), notify=changed)
    insideWhy = Property(str, lambda s: s._inside_why(), notify=changed)

    def refresh(self) -> None:
        lib = self._b.library()
        recs = list(lib.records) if lib is not None else []
        self._records = sorted(recs, key=lambda r: r.date, reverse=True)
        self._rows = []
        for i, r in enumerate(self._records):
            name = Path(r.source_path).name
            self._rows.append({"index": i, "name": Path(r.source_path).stem, "title": book_short(name),
                               "group": book_group(name), "dateText": r.date_words,
                               "filesText": f"{r.files} file" + ("" if r.files == 1 else "s"),
                               "folder": os.path.normpath(r.output_folder) if r.output_folder else "",
                               "exists": bool(r.output_folder) and os.path.isdir(r.output_folder),
                               "lines": [], "more": 0})
        self._recent.set_rows(self._rows[:RECENT])
        self._texts, self._holders, self._folders, self._homeless = {}, {}, [], []
        seen: set[str] = set()
        for i, r in enumerate(self._records):
            key = inside.key_of(r.output_folder) if r.output_folder else ""
            if not key:
                self._homeless.append(self._rows[i]["title"])
            elif key not in seen:
                seen.add(key)
                self._holders[i] = key
                self._folders.append(r.output_folder)
        self._stale = True                # a book split again: its record is another one now
        self._gen += 1
        self._show()
        self._look()

    def _show(self) -> None:
        """Apply the search words and the sort to the rows; their "index" is left as it is.
        Books found by their own name come first, then those with a chapter or part that is."""
        words = self._filter.casefold().split()
        inner = inside.words_of(self._filter)
        named, within = [], []
        self._on_show = []
        for r in self._rows:
            by_name = all(w in " ".join((r["name"], r["title"], r["group"], r["folder"])).casefold() for w in words)
            found = self._found_in(r, inner) if inner else []
            if found:
                self._on_show += found[:LINES]
                r = {**r, "lines": [self._line_row(x) for x in found[:LINES]], "more": max(0, len(found) - LINES)}
            if by_name:
                named.append(r)
            elif found:
                within.append(r)
        for rows in (named, within):
            if self._by_name:   # stable: the same name stays newest first
                rows.sort(key=lambda r: (r["title"].casefold(), r["group"].casefold(), r["name"].casefold()))
        self._model.set_rows(named + within)
        self.changed.emit()

    # ---- inside the books

    def _searches_inside(self) -> bool:
        return bool(self._records) and bool(inside.words_of(self._filter))

    def _found_in(self, row: dict[str, Any], words: tuple[str, ...]) -> list[inside.Line]:
        i = row["index"]
        lines = self._known.lines.get(self._holders.get(i, ""), ())
        if not lines:
            return []
        if i not in self._texts:
            self._texts[i] = inside.Text.of(" ".join((row["name"], row["title"], row["group"], row["folder"])))
        return inside.find(lines, words, self._texts[i])

    def _line_row(self, x: inside.Line) -> dict[str, Any]:
        k = self._there.get(x.paths, 0)          # not looked at yet: taken to be there, and looked at on a click
        return {"name": x.name, "chapter": x.chapter, "pages": _pages(x), "file": str(x.paths[max(k, 0)]),
                "there": k >= 0}

    def _inside_text(self) -> str:
        if not self._searches_inside():
            return ""
        if not self._complete:
            return "Looking inside the books…"
        n = len(self._known.unread) + len(self._homeless)
        return f"{n} book{'' if n == 1 else 's'} could not be searched inside" if n else ""

    def _inside_why(self) -> str:
        """Which books, and why, for the line above."""
        if not self._complete or not self._inside_text():
            return ""
        title = {key: self._rows[i]["title"] for i, key in self._holders.items()}
        names = [title[k] for k in map(inside.key_of, self._known.unread) if k in title] + self._homeless
        more = f"\nand {len(names) - 8} more" if len(names) > 8 else ""
        return ("The folder with the chapter files, or Split+'s record in it, is missing or cannot be read "
                "just now:\n" + "\n".join(names[:8]) + more)

    def _later(self, work, done) -> None:
        """work() on the worker thread; its answer goes to done() on this one."""
        if self._lane is None:
            self._lane = Lane("history-search")

        def job():
            got = None
            if not self._closed.is_set():
                try:
                    got = work()
                except Exception:  # noqa: BLE001  the search by book name goes on without it
                    log.exception("looking inside the split books failed")
            if not self._closed.is_set():
                self._b._post(lambda: None if self._closed.is_set() else done(got))

        self._lane.submit(job)

    def _look(self) -> None:
        """Have the records read that are new or changed, then see which of the files shown are there."""
        if self._closed.is_set() or not self._searches_inside():
            return
        if self._looking:                 # one at a time; the one under way is followed by _looked_at
            return
        if self._complete and not self._stale and time.monotonic() - self._looked < LOOK_AGAIN_S:
            self._check()
            return
        self._looking, self._stale = True, False
        folders = list(self._folders)

        def news(known: inside.Known) -> None:       # a long first look shows what it has so far
            self._b._post(lambda: self._tell(known))
        first = not self._complete
        self._later(lambda: self._insides.look(folders, self._closed.is_set, news if first else None), self._looked_at)

    def _tell(self, known: inside.Known) -> None:
        if not self._closed.is_set() and not self._complete:
            self._known = known
            self._show()

    def _looked_at(self, known: inside.Known | None) -> None:
        self._looking, self._looked = False, time.monotonic()
        if known is None:                 # it failed (logged): said, never taken for "no match"
            known = inside.Known(unread=tuple(self._folders))
        changed = known != self._known or not self._complete
        self._known, self._complete = known, True
        if changed:
            self._show()
        if self._stale:                   # a split was added or removed meanwhile
            self._look()
        else:
            self._check()

    def _check(self) -> None:
        """Which of the files on show are still on the disk (never asked on this thread)."""
        gen, lines = self._gen, [x.paths for x in self._on_show]
        if not lines or self._closed.is_set():
            return

        def work() -> dict[tuple, int] | None:
            out: dict[tuple, int] = {}
            for paths in lines:
                if gen != self._gen or self._closed.is_set():
                    return None           # he typed on
                out[paths] = next((k for k, p in enumerate(paths) if os.path.isfile(p)), -1)
            return out
        self._later(work, lambda got: self._checked(gen, got))

    def _checked(self, gen: int, there: dict[tuple, int] | None) -> None:
        if gen != self._gen or there is None:
            return                        # an answer to an older search
        if any(self._there.get(p, 0) != k for p, k in there.items()):
            self._there.update(there)
            self._show()

    def _file(self, path: str) -> str:
        """The file of a line he clicked, or "" (said, and greyed) when it is not there any more."""
        if path and os.path.isfile(path):
            return path
        if path:
            self._b.message.emit(f"'{os.path.basename(path)}' is not there any more: it may have been moved, "
                                 "renamed or deleted.")
            for x in self._on_show:
                if path in map(str, x.paths):
                    self._there[x.paths] = -1
            self._show()
            self._check()
        return ""

    @Slot(str)
    def showFile(self, path: str) -> None:
        """Explorer with this chapter or part file selected."""
        if not self._file(path):
            return
        try:
            (self._b.reveal_file or self._b._explorer_select)(path)
        except Exception as ex:  # noqa: BLE001  a failed Explorer must not stop anything
            log.exception("show in folder failed")
            self._b.message.emit(f"The folder could not be opened: {ex}")

    @Slot(str)
    def openFile(self, path: str) -> None:
        """This chapter or part file in the PC's own PDF program."""
        if self._file(path):
            self._b._open_folder(path)    # (opens whatever it is given; tests set a stand-in)

    def shutdown(self) -> None:
        self._closed.set()
        if self._lane is not None:
            self._lane.stop()

    @Slot(str)
    def setFilter(self, text: str) -> None:
        if text != self._filter:
            self._filter = text
            self._gen += 1
            self._show()
            self._look()

    @Slot(bool)
    def setSortByName(self, on: bool) -> None:
        if bool(on) != self._by_name:
            self._by_name = bool(on)
            self._show()

    def _record(self, i: int):
        return self._records[i] if 0 <= i < len(self._records) else None

    @Slot(int)
    def openFolder(self, i: int) -> None:
        r = self._record(i)
        if r is None:
            return
        folder = r.output_folder
        if folder and os.path.isdir(folder):
            self._b._open_folder(folder)
        else:
            self._b.message.emit("That folder is no longer there.")

    @Slot(int, result=QUrl)
    def folderUrl(self, i: int) -> QUrl:
        """Where "Split a chapter file of it…" opens its picker: that split's folder (its chapter
        files), or nothing when it has gone (the picker then opens where he last added books)."""
        r = self._record(i)
        if r is None or not r.output_folder or not os.path.isdir(r.output_folder):
            if r is not None:
                self._b.message.emit("That folder is no longer there; pick the chapter file where it is now.")
            return QUrl()
        return QUrl.fromLocalFile(r.output_folder)

    @Slot(int, result=bool)
    def openBook(self, i: int) -> bool:
        """"Open the book again": put its PDF back in the book list and select it.
        False (and a message) when the PDF has gone; nothing is added then."""
        r = self._record(i)
        if r is None:
            return False
        path = os.path.abspath(r.source_path)
        if not os.path.isfile(path):
            self._b.message.emit(f"The book is no longer at {os.path.normpath(r.source_path)}.")
            return False
        key = os.path.normcase(path)
        listed = [os.path.normcase(os.path.abspath(p)) for p in self._b.listed_paths()]
        if key in listed:              # already in the list: just show it
            self._b.selectBook(listed.index(key))
            return True
        added = self._b.add_paths([path], chosen=True)   # he knows it was split: do not ask again
        if not added:
            return False
        self._b.selectBook(self._b.listed_paths().index(added[0].plan.pdf_path))
        return True

    @Slot(int, result=bool)
    def forget(self, i: int) -> bool:
        """"Remove from history": only the list entry goes; the files on disk stay."""
        r = self._record(i)
        lib = self._b.library()
        if r is None or lib is None:
            return False
        try:
            gone = lib.forget(r)
        except OSError:
            log.exception("split could not be removed from the history")
            self._b.message.emit("The history could not be saved, so nothing was removed.")
            self.refresh()
            return False
        self.refresh()
        if gone:
            self._b.message.emit(f"'{book_short(Path(r.source_path).name)}' was removed from the history.")
        return gone
