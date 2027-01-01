"""The new screens' home: no book in front, a folder being looked through, a book waiting, being read, stopped,
not readable or held as a likely copy. app.workHome in QML (stage 4 of the redesign, 28 Dec 2026).

It decides nothing about books. It says which of today's states is in front and in what words, and every press goes
to the Backend's own slots, so the old and the new screens can never drift apart. app.progress, app.stage and
app.folderScan are read straight by QML: they change many times a second and are no reason to tell the screen anew.
"""
from __future__ import annotations

import os
import re
import time
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.export.options import PICKED_FOLDER
from splitplus.log import get_logger
from splitplus.ui.backend_common import _plural
from splitplus.ui.books import BookState
from splitplus.ui.heldbook import HeldBook
from splitplus.ui.libraryvm import book_short
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.workmenus import LINE, _entry

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry
    from splitplus.ui.models import Backend

log = get_logger(__name__)

QUIET_S = 0.35          # a screen that changed by itself: Enter pressed for the one before does nothing
AT_MOST = 6             # lines in "Open where you left off"
LEFT = ["key", "st", "title", "sub", "folder", "there", "tip", "head", "off"]      # off: an x takes it off the list
IN_WORK, FINISHED = "In work", "Finished"
LOOK_S = 5.0            # how long a look at a book's folders on the disk holds
FRONT = {"title": "", "text": "", "note": "", "sign": "", "page": 0, "buttons": [], "name": "", "pages": "",
         "tip": "", "canStop": False}
# what a book in the list wants of him: his answer, his next step, nothing yet (it is being read), nothing at all
WANTS = {"needs": 0, "held": 0, "failed": 0, "stopped": 0, "done": 1, "analysing": 2, "checking": 2, "exporting": 2,
         "exported": 3}
SIGNS = {"needs": "check", "held": "check", "failed": "unread", "exported": "seen"}


def plain_path(text: str) -> str:
    """A path as he knows it: the PDF library writes each backslash twice."""
    return re.sub(r"(?<=[^\\])\\\\(?=[^\\])", lambda _m: "\\", text)


def _button(what: str, text: str, keys: str = "", look: str = "", on: bool = True) -> dict[str, Any]:
    return {"id": what, "text": text, "keys": keys, "look": look, "on": bool(on)}


def _path_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path)) if path else ""


class HomeScreen(QObject):
    told = Signal()                 # the state or its words changed
    ask = Signal(str)               # "addBooks" | "addFolder" | "history": the window opens it

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self._b = backend
        self._held = HeldBook(backend)
        self._state, self._front = "", dict(FRONT)
        self._left = DictListModel(LEFT, self)
        self._past: dict[tuple, int] = {}         # a split -> its number, so that a key never means another split
        self._shows: tuple = ()                   # what is in front, for `_since`
        self._since = float("-inf")               # when that last changed
        self._pressed = ("", float("-inf"))       # the last button and when
        self._seen: dict[tuple, tuple[float, int]] = {}       # a look at the disk -> when, and what it said
        self._menu_uid = 0
        self._start: tuple[int, int] | None = None        # he went to the start page: from which book, with how many in the list
        self._closed = False
        self.now = time.monotonic                 # (tests set their own clock)
        backend.stateChanged.connect(self._follow)
        backend.folderScanVm.changed.connect(self._follow)
        backend.historyVm.changed.connect(self._follow)
        backend._books.dataChanged.connect(self._listed)      # another book's share, while this one waits
        backend.exportFinished.connect(lambda *_: self._look_afresh())
        self._follow()

    state = Property(str, lambda s: s._state, notify=told)
    front = Property("QVariantMap", lambda s: s._front, notify=told)
    left = Property(QObject, lambda s: s._left, constant=True)
    adding = Property(bool, lambda s: s._state in ("start", "empty", "none"), notify=told)       # the start page is in front

    # ---- the start page, asked for while a book is in front ---------------------------
    @Slot()
    def goStart(self) -> None:
        """The start page over the book in front. It goes by itself when another book comes in front or one is added."""
        e = self._b._entry()
        self._start = (e.uid, len(self._b._entries)) if e is not None else None
        self._seen.clear()
        self._follow()

    def _look_afresh(self) -> None:
        self._seen.clear()
        if not self._closed:
            self._fill_left(self._state)

    @Slot()
    def leaveStart(self) -> None:
        if self._start is not None:
            self._start = None
            self._follow()

    def shutdown(self) -> None:
        self._closed = True

    # ---- keeping up ------------------------------------------------------------------
    def _follow(self, *_: Any) -> None:
        if self._closed:
            return
        state = self._state_now()
        front = self._front_now(state)
        scan = self._b.folderScanVm
        e = self._b._entry()
        # (from one book with chapters to another only he goes: that is no change by itself)
        shows = (state, scan.state, scan.folder) if state == "folder" else (state, e.uid if e and state else 0)
        if shows != self._shows:
            self._shows, self._since = shows, self.now()
        self._fill_left(state)
        if state != self._state or front != self._front:
            self._state, self._front = state, front
            self.told.emit()

    def _listed(self, *_: Any) -> None:
        """A row of the book list changed. (Many rows, one signal each: only the list at the right is made again.)"""
        if not self._closed:
            self._fill_left(self._state)

    def _state_now(self) -> str:
        b = self._b
        if b.folderScanVm.state in ("scanning", "done"):
            return "folder"
        e = b._entry()
        if self._start is not None and e is not None and len(b._entries) < self._start[1] and (
                e.uid == self._start[0] or self._start[0] not in {x.uid for x in b._entries}):
            self._start = (e.uid, len(b._entries))        # he took a book off the list here: he stays here
        if self._start is not None and (e is None or self._start != (e.uid, len(b._entries))):
            self._start = None
        if e is None:
            return "none" if b._entries else "empty"
        if self._start is not None:
            return "start"
        return {BookState.QUEUED: "waiting", BookState.ANALYSING: "finding", BookState.CANCELLED: "stopped",
                BookState.FAILED: "failed", BookState.HELD: "held"}.get(e.state, "")

    # ---- the words of each state -----------------------------------------------------
    def _front_now(self, state: str) -> dict[str, Any]:
        if not state:
            return dict(FRONT)
        e = self._b._entry()
        out = {**FRONT, **getattr(self, "_say_" + state)(e)}
        if e is not None and state not in ("folder", "start"):
            n = e.plan.page_count
            out.update(name=book_short(e.name), tip=os.path.basename(e.plan.pdf_path), pages=_plural(n, "page") if n else "")
        return out

    def _say_empty(self, _e: "BookEntry | None") -> dict[str, Any]:
        return {"title": "Drop a book here", "text": "PDF textbooks and sample-paper books, scanned or not",
                "buttons": [_button("add", "Add books", "Ctrl+O", "main"),
                            _button("addFolder", "Add a folder", "Ctrl+Shift+O")]}

    def _say_none(self, e: "BookEntry | None") -> dict[str, Any]:
        return {**self._say_empty(e), "title": "Pick a book on the right, or add another."}

    def _say_start(self, e: "BookEntry") -> dict[str, Any]:
        out = self._say_empty(e)
        return {**out, "buttons": out["buttons"] + [_button("leaveStart", "Back to the book", "Esc")]}

    def _say_folder(self, _e: "BookEntry | None") -> dict[str, Any]:
        scan = self._b.folderScanVm
        if scan.state == "scanning":        # (its share and its line of words are read from app.folderScan)
            return {"title": "Looking through the folder", "text": scan.folder, "tip": scan.folder, "canStop": True,
                    "buttons": [_button("folderStop", "Stop", "Esc")]}
        n, chosen = scan.count, scan.chosenCount
        if not n:
            return {"title": "No PDF books in this folder", "text": scan.folder, "tip": scan.folder, "note": scan.summary,
                    "buttons": [_button("folderCancel", "Cancel", "Esc"),
                                _button("addFolder", "Pick another folder", "Enter", "main")]}
        return {"title": f"{_plural(n, 'book')} in {scan.folder}", "text": "Tick the ones to add.", "tip": scan.folder,
                "note": scan.summary,
                "buttons": [_button("folderAll", "Tick all"), _button("folderNone", "Untick all", on=chosen > 0),
                            _button("folderCancel", "Cancel", "Esc"),
                            _button("folderAdd", f"Add {_plural(chosen, 'book')}" if chosen else "Add books", "Enter",
                                    "main", chosen > 0)]}

    def _say_waiting(self, e: "BookEntry") -> dict[str, Any]:
        out: dict[str, Any] = {"page": 1 if e.plan.page_count else 0}
        if e.restoring is not None:         # it cannot be stopped: his work from last time is on its way
            return {**out, "title": "Opening your books again", "text": "What you changed last time comes back with it."}
        ahead = next((x for x in self._b._entries if x is not e and x.state == BookState.ANALYSING), None)
        return {**out, "title": "Waiting for its turn", "canStop": True,
                "text": f"“{book_short(ahead.name)}” is being read first." if ahead else "It starts in a moment."}

    def _say_finding(self, e: "BookEntry") -> dict[str, Any]:
        return {"title": "Finding the chapters", "page": 1 if e.plan.page_count else 0,
                "canStop": not e.analyse_cancel.is_set(),
                "text": "You can leave this window. Your book file is only read, never changed.",
                "note": "Parts and page checks go on behind when the chapters are there."}

    def _again(self) -> list[dict[str, Any]]:
        return [_button("again", "Find the chapters again", "F5", "main"),
                _button("remove", "Take it off the list", "Ctrl+W")]

    def _say_stopped(self, _e: "BookEntry") -> dict[str, Any]:
        return {"title": "Stopped before the chapters were found", "text": self._b._book_message(), "sign": "new",
                "buttons": self._again()}

    def _say_failed(self, _e: "BookEntry") -> dict[str, Any]:
        return {"title": "This book could not be split", "text": plain_path(self._b._book_message()), "sign": "unread",
                "buttons": self._again()}

    def _say_held(self, _e: "BookEntry") -> dict[str, Any]:
        earlier = [_button("earlier", "Open the earlier folder")] if self._held.folder() else []
        return {"title": "Seen this book before", "text": self._b._duplicate_text(), "sign": "check",
                "note": "Nothing has been done with it yet.",
                "buttons": [_button("anyway", "Add anyway", "Enter", "main"), _button("skip", "Skip it"), *earlier]}

    # ---- "Open where you left off" ---------------------------------------------------
    def _fill_left(self, state: str) -> None:
        if not state:                       # a plan is in front: nobody sees it, and he is at work
            return
        rows = self._left_rows()
        if rows != self._left.rows:
            self._left.set_rows(rows)

    def _left_rows(self) -> list[dict[str, Any]]:
        b = self._b
        # the book in front is told about in the middle of the screen already
        rows = [r for r in b._books.rows if (r["entryIndex"] != b._book or self._start is not None) and r["entryIndex"] < len(b._entries)]
        rows.sort(key=lambda r: WANTS.get(r["state"], 1))        # (stable: the order of the book list inside each)
        out, names = [], []          # names: each line's file name, for two books that look alike
        for r in rows[:AT_MOST]:
            e = b._entries[r["entryIndex"]]
            done = r["state"] == "exported"
            out.append({"key": f"book:{e.uid}", "st": SIGNS.get(r["state"], "new"), "title": r["title"],
                        "sub": self._where_it_stands(r, e), "folder": done,
                        "there": not done or self._look(("is", e.exported_to), lambda f=e.exported_to: os.path.isdir(f)),
                        "tip": e.exported_to if done else os.path.basename(e.plan.pdf_path),
                        "head": FINISHED if done else IN_WORK, "off": not done and r["state"] != "exporting"})
            names.append(e.name)
        listed, prints = set(), set()
        for e in b._entries:
            listed |= {_path_key(e.plan.pdf_path), _path_key(b._home_of(e.plan.pdf_path))}
            prints.add(e.plan.fingerprint)
        h = b.historyVm
        for r, rec in zip(h._rows, h._records):
            if len(out) >= AT_MOST:
                break
            path = _path_key(rec.source_path)
            if path in listed or rec.fingerprint and rec.fingerprint in prints:
                continue
            listed.add(path)                # split more than once: its newest split only
            prints.add(rec.fingerprint)
            out.append({"key": f"split:{self._number(rec)}", "st": "seen", "title": r["title"],
                        "sub": f"Exported on {r['dateText']}, {r['filesText']}", "folder": True, "there": r["exists"],
                        "tip": r["folder"] if r["exists"] else "The folder is not there any more",
                        "head": FINISHED, "off": False})
            names.append(r["name"])
        titles = [x["title"] for x in out]
        last = ""
        for x, name in zip(out, names):
            if titles.count(x["title"]) > 1:        # 'ABC 2026 · Vol 1' twice: '..._2026_01' and '..._2026_1'
                x["title"] = name
            x["head"], last = "" if x["head"] == last else x["head"], x["head"]      # said once, over the first of them
        return out

    def _where_it_stands(self, r: dict[str, Any], e: "BookEntry") -> str:
        """One line: what is left to do in this book, or when it was exported."""
        if r["state"] == "needs":
            return r["stateText"] + " left"
        if r["state"] == "exported":
            h = self._b.historyVm
            paths = {_path_key(e.plan.pdf_path), _path_key(self._b._home_of(e.plan.pdf_path))}
            for row, rec in zip(h._rows, h._records):
                if _path_key(rec.source_path) in paths or rec.fingerprint and rec.fingerprint == e.plan.fingerprint:
                    return f"Exported on {row['dateText']}, {row['filesText']}"
        elif r["state"] == "done" and not e.exported_to:
            n = self._look(("picked", e.uid), lambda: self._picked_files(e))
            if n:
                return f"{_plural(n, 'file')} of picked parts made, full export not done"
        return r["stateText"]

    def _look(self, key: tuple, ask: Any) -> int:
        """What the disk says, asked at most every few seconds: the list is made again many times a second."""
        was = self._seen.get(key)
        if was is None or time.monotonic() - was[0] > LOOK_S:
            self._seen[key] = was = (time.monotonic(), ask())
        return was[1]

    def _picked_files(self, e: "BookEntry") -> int:
        """PDFs in this book's "Picked parts" folders."""
        b = self._b
        try:
            base = b._book_dir_for(e.plan.pdf_path, b._options(e, True))
            return sum(f.lower().endswith(".pdf") for d in base.glob(PICKED_FOLDER + "*") for _, _, files in os.walk(d)
                       for f in files)
        except OSError:
            return 0

    def _number(self, rec: Any) -> int:
        return self._past.setdefault((rec.source_path, rec.output_folder, rec.date), len(self._past) + 1)

    def _split_at(self, key: str) -> int:
        """Where this split stands in the history now (it moves down when another book is exported), or -1."""
        return next((i for i, r in enumerate(self._b.historyVm._records) if f"split:{self._number(r)}" == key), -1)

    def _book_at(self, key: str) -> int:
        """Where this book ("book:<uid>") stands in the list now, or -1."""
        return next((i for i, e in enumerate(self._b._entries) if f"book:{e.uid}" == key), -1)

    @Slot(str)
    def open(self, key: str) -> None:
        """A line of "Open where you left off": the book, or a split book added again."""
        i = self._book_at(key)
        if i >= 0:
            self.openBook(i)
        elif key.startswith("split:"):
            i = self._split_at(key)
            if i >= 0:
                self._b.historyVm.openBook(i)

    @Slot(str)
    def openFolder(self, key: str) -> None:
        i = self._book_at(key)
        if i >= 0:
            e = self._b._entries[i]
            if e.exported_to and not e.unexported:
                if os.path.isdir(e.exported_to):
                    self._b._open_folder(e.exported_to)
                else:
                    self._b.message.emit(f"That folder is no longer there: {e.exported_to}")
                return
            self._b.showBookInFolder(i)
        elif key.startswith("split:"):
            i = self._split_at(key)
            if i >= 0:
                self._b.historyVm.openFolder(i)

    @Slot(str)
    def takeOff(self, key: str) -> None:
        """The x, Del or the menu of a book in work: off the list, asked about first when that loses changes of his.
        A finished book has none: it stands in the history, and this never takes anything out of that."""
        row = next((r for r in self._left.rows if r["key"] == key), None)
        i = self._book_at(key)
        if i >= 0 and row is not None and row["off"]:
            self._b.askRemoveBook(i)

    @Slot(int)
    def openBook(self, i: int) -> None:
        """A book picked in a list while the folder's list lies over everything: he goes to that book, so the
        folder's list closes (nothing of it was added)."""
        if not 0 <= i < len(self._b._entries):
            return
        if self._state == "folder":
            self._b.folderScanVm.close()
        self._start = None
        self._b.selectBook(i)
        self._follow()

    # ---- a book's own menu -----------------------------------------------------------
    @Slot(int, result=list)
    def bookMenu(self, i: int) -> list:
        """Right-click on a row of the book list, or on the screen of a book without a plan."""
        b = self._b
        self._menu_uid = 0
        can = b.bookActions(i)
        if not can["show"]:
            return []
        e, n, front = b._entries[i], len(b._finished()), i == b._book
        self._menu_uid = e.uid
        out = [_entry("open", "Open it", "Enter", not front or self._state in ("folder", "start")),
               _entry("show", "Show the book's PDF"),
               _entry("again", "Find the chapters again", "F5" if front else "", can["reanalyse"] and e.restoring is None),
               _entry("remove", "Take it off the list", "Ctrl+W" if front else "Del", can["remove"])]
        return out + ([LINE, _entry("exported", "Take every exported book off the list" + (f" ({n})" if n else ""), on=n)])

    @Slot(str)
    def bookMenuDo(self, what: str) -> None:
        """The entry chosen, for the book the menu was opened on (by its uid: the list may have moved meanwhile)."""
        b = self._b
        if what == "exported":
            return b.removeExportedBooks()
        i = self._book_at(f"book:{self._menu_uid}")
        if i < 0:
            return
        if what == "open":
            self.openBook(i)
        elif what == "show":
            b.showBookInFolder(i)
        elif what == "again":
            b.reanalyseBook(i)              # (it goes to the book itself, or says why not and stays)
            if self._state == "folder" and b._book == i:
                b.folderScanVm.close()
        elif what == "remove":
            b.askRemoveBook(i)

    # ---- buttons and keys ------------------------------------------------------------
    @Slot(result=bool)
    def justChanged(self) -> bool:
        """The screen became another one a moment ago: an Enter pressed for the one before is not for this one."""
        return self.now() - self._since < QUIET_S

    @Slot(str)
    def do(self, what: str) -> None:
        b, scan, now = self._b, self._b.folderScanVm, self.now()
        # "Skip it" pressed twice quickly: the second press is not for the book that came up in its place
        twice = what in ("skip", "remove", "anyway", "again") and self._pressed[0] == what and now - self._pressed[1] < QUIET_S
        self._pressed = (what, now)
        if twice:
            return
        if what == "leaveStart":
            self.leaveStart()
        elif what in ("add", "addFolder", "history"):
            self.ask.emit({"add": "addBooks"}.get(what, what))
        elif what == "stop":
            if self._state == "folder":     # (never the book that lies under the folder's list)
                self.do("folderStop")
            else:
                b.cancelAnalysis()
        elif what == "again" and self._state in ("stopped", "failed"):
            b.reanalyse()
        elif what == "remove" and self._state not in ("folder", "start"):
            b.removeSelectedBook()
        elif what == "show" and self._state != "folder":
            b.showBookInFolder(b._book)
        elif what in ("anyway", "skip", "earlier") and self._state == "held":
            {"anyway": b.addAnyway, "skip": b.skipHeld, "earlier": self._held.openFolder}[what]()
        elif self._state == "folder":
            if what in ("folderStop", "folderCancel"):
                scan.close()                # (at once, as today: a slow drive may take long to notice Stop)
            elif what in ("folderAll", "folderNone") and scan.state == "done":
                scan.setAll(what == "folderAll")
            elif what == "folderAdd" and scan.state == "done" and scan.chosenCount:
                scan.addChosen()

    @Slot()
    def enter(self) -> None:
        """Enter: the filled button of the screen in front."""
        if self.justChanged():
            return
        main = next((x for x in self._front["buttons"] if x["look"] == "main" and x["on"]), None)
        if main is not None:
            self.do(main["id"])

    @Slot(result=bool)
    def escape(self) -> bool:
        """Esc: stop what is running, or close the folder's list. False: there was nothing to leave here."""
        if self._state == "folder":
            self.do("folderStop" if self._b.folderScanVm.state == "scanning" else "folderCancel")
            return True
        if self._state == "start":
            self.leaveStart()
            return True
        if self._state in ("waiting", "finding"):
            if not self.justChanged():      # (a book that took the place of the one he was leaving is not stopped)
                self._b.cancelAnalysis()
            return True
        return False
