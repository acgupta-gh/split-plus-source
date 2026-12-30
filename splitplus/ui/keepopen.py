"""The open books come back next time, with his unfinished changes (his pick, 19 Dec 2026).

Before, closing Split+ asked, then lost every change not exported. Now the open books are
kept (library/openbooks.py) a moment after each change and again on closing, and the next
start puts them back: chapters, part lines, turns, questions answered, page checks. Nothing
is found again unless it had not finished. Undo starts afresh: its steps are not kept.

A book is left as it is on disk until it has been read back, so closing during the start
cannot lose it. A book whose PDF is not there (a drive not connected, a file moved) is not
shown, and its unfinished work waits until the PDF is there again.
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QTimer

from splitplus import backmatter
from splitplus.fingerprint import fingerprint
from splitplus.library.openbooks import Busy, OpenBooks, text_of
from splitplus.log import get_logger
from splitplus.models import BookPlan
from splitplus.subsections import partnames
from splitplus.subsections.finder import FINDER
from splitplus.ui import bookstate
from splitplus.ui.books import BookEntry, BookState

if TYPE_CHECKING:
    from splitplus.ui.models import Backend

log = get_logger(__name__)
SOON_MS = 2000
KEPT = ("name", "plan", "page_doubts", "guess_turns", "parts_done", "parts_failed", "quality_done", "exported_to",
        "suggestions_taken", "suggestions_dismissed", "learned", "learned_seen", "join", "whole_file", "file_info",
        "detect_whole", "check_duplicates", "repaired", "table_used", "learned_turns", "edits", "exported_edits",
        "exported_parts", "parts_seen", "chapters_seen", "suggestions_said", "page_asked", "recalled",
        "exported_key", "went_back", "parts_by", "parts_new", "old_names")
BACK = "Opening where you left off"


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


class KeepOpen(QObject):
    def __init__(self, backend: "Backend", folder: Path | str):
        super().__init__(backend)
        self.b = backend
        self.store = OpenBooks(folder)
        self.rows = self.store.read_list()
        self.away: list[dict] = []              # unfinished work whose PDF is not there
        self._gone: list[dict] = []             # the same, as the reading thread finds them (before `away` has them)
        self._claimed: set[str] = set()         # ... and those whose PDF was found again under another name
        self.careful = False
        self._due: list[BookEntry] = []         # their parts were found by an older finder: asked again (lookagain)
        self._lock = threading.Lock()           # one writer at a time
        self._asked = self._wrote = 0           # a save asked for earlier never lands on a later one
        self._heavy: dict[tuple, tuple] = {}    # (uid, part) -> (the object, its text): the page checks' report is big
        self.came: set[int] = set()             # the books that came back, by uid
        self._back = [0, 0]                     # books brought back / with changes not exported
        self._ready = not self.rows             # nothing is written before the list was brought back
        self._mark = self.store.folder / "opening"
        self._died = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(SOON_MS)
        self._timer.timeout.connect(self._save_behind)

    # ------------------------------------------------------------ keeping
    def soon(self) -> None:
        if self._ready and not self._timer.isActive() and not self.b._shut:
            self._timer.start()
        self._opening_over()

    def _texts(self, e: BookEntry) -> dict[str, str]:
        sel = self.b._sel if self.b._entry() is e else -1
        state = e.state.value if e.state in (BookState.READY, BookState.CANCELLED) else BookState.QUEUED.value
        out = {"entry": text_of({**{k: getattr(e, k) for k in KEPT}, "state": state, "sel": sel})}
        for part, obj in (("report", e.report), ("engine", (e.engine_starts, e.engine_plan) if e.has_plan else None)):
            if obj is None:
                continue
            key, was = (e.uid, part), self._heavy.get((e.uid, part))
            same = was is not None and (was[0] is obj or (part == "engine" and was[0][0] is obj[0] and was[0][1] is obj[1]))
            if not same:
                self._heavy[key] = was = (obj, text_of(obj))
            out[part] = was[1]
        return out

    def _snapshot(self) -> tuple[list, str]:
        books = []
        waits = {r["file"]: r for r in self.away}
        for e in self.b._entries:
            if e.restoring is not None:
                books.append((e.restoring, None))
                continue
            if e.state == BookState.FAILED:
                continue
            path = e.plan.pdf_path
            if OpenBooks.file_of(path) in waits:    # his unfinished work was there before: not written over until
                books.append((waits[OpenBooks.file_of(path)], None))        # it is known which PDF this is (opened)
                continue
            books.append(({"file": OpenBooks.file_of(path), "path": path, "name": e.name, "fp": e.plan.fingerprint,
                           "unfinished": bool(e.has_plan and e.unexported)}, self._texts(e)))
        here = {r["file"] for r, _ in books}
        books += [(r, None) for r in self.away if r["file"] not in here]
        live = {e.uid for e in self.b._entries}
        self._heavy = {k: v for k, v in self._heavy.items() if k[0] in live}
        front = self.b._entry()
        return books, (front.plan.pdf_path if front else "")

    def _write(self, n: int, books: list, front: str) -> None:
        with self._lock:
            if n > self._wrote:
                self.store.write(books, front)
                self._wrote = n

    def _save_behind(self) -> None:
        if self.b._shut or not self._ready:
            return
        try:
            books, front = self._snapshot()
        except Exception:  # noqa: BLE001  the closing save reports it; work goes on
            log.exception("open books not kept")
            return
        self._asked += 1
        n = self._asked

        def job() -> None:
            try:
                self._write(n, books, front)
            except Exception:  # noqa: BLE001
                log.exception("open books not kept")
        self.b._keep_lane.submit(job)

    def save(self) -> bool:
        """Now, and say whether it is safely on disk (closing asks first when it is not)."""
        if not self._ready:
            return True             # not brought back yet: the disk still holds all of it
        self._timer.stop()
        try:
            books, front = self._snapshot()
            self._asked += 1
            self._write(self._asked, books, front)
        except Exception:  # noqa: BLE001
            log.exception("open books not kept")
            return False
        return True

    def closing(self) -> None:
        """Split+ closes in the ordinary way: whatever was still being opened did not crash it."""
        if self._ready:
            try:
                self._mark.unlink(missing_ok=True)
            except OSError:
                pass

    # ------------------------------------------------------------ bringing back
    def _opening_over(self) -> None:
        """Nothing is being opened any more: this start did not end in a crash."""
        if self._died < 0 or not self._ready or any(e.restoring is not None or e.running for e in self.b._entries):
            return
        self._died = -1
        try:
            self._mark.unlink(missing_ok=True)
        except OSError:
            pass

    def bring_back(self) -> None:
        """At the start, once: the books of last time, in their order (read on a worker thread)."""
        if self.store.broken:
            self.b.message.emit("The list of your open books from last time is damaged and could not be read. "
                                "It was set aside; your PDFs and exported files are not touched.")
        if self.store.busy:
            self.b.message.emit("Another program is using the list of your open books, so they are not shown now. "
                                "They come back the next time you start Split+.")
        rows, self.rows = self.rows, []
        self._ready = True
        if not rows:
            return
        try:
            self._died = int(self._mark.read_text(encoding="utf-8") or 0)
        except (OSError, ValueError):
            self._died = 0
        try:
            self._mark.write_text(str(self._died + 1), encoding="utf-8")
        except OSError:
            pass
        # Split+ died twice while opening these: whatever reads a PDF is left out this time
        self.careful = self._died >= 2
        if self.careful:
            self.b.message.emit("Split+ stopped twice while opening these books, so this time their pages are not "
                                "checked and unread books stay stopped. “Find chapters again” reads a book in full.")
        here = {os.path.normcase(os.path.abspath(e.plan.pdf_path)) for e in self.b._entries}
        front = None
        todo = []
        for r in rows:
            if os.path.normcase(os.path.abspath(r["path"])) in here:
                continue
            e = BookEntry(str(r.get("name") or Path(r["path"]).stem), BookPlan(r["path"], str(r.get("fp") or ""), 0),
                          progress=0.0, state=BookState.QUEUED, stage=BACK)
            e.restoring = r
            e.generation += 1
            self.b._entries.append(e)
            todo.append(e)
            if r["path"] == self.store.front:
                front = e
        if todo and self.b._entry() is None:
            self.b.selectBook(self.b._entries.index(front or todo[0]))
        self.b._refresh_plan()
        for e in todo:
            self.b._intake.submit(lambda e=e: self._read(e, e.generation, e.restoring))

    def _read(self, e: BookEntry, gen: int, row: dict) -> None:
        """Worker thread: is the PDF there and the same, and what was kept of it?"""
        b, fp, kept, why, busy = self.b, "", None, "", False
        try:
            fp = fingerprint(row["path"])
        except Exception as ex:  # noqa: BLE001
            why = str(ex) or type(ex).__name__
            if row.get("unfinished"):
                self._gone.append(row)      # a book added in the meantime may be this one (waiting)
        if fp:
            try:
                kept = self.store.read_book(row)
            except Busy:
                busy = True
            except Exception:  # noqa: BLE001
                log.exception("a kept book could not be read", extra={"book": row["path"]})
        b._post(lambda: self._read_done(e, gen, row, fp, kept, why, busy))

    def _read_done(self, e: BookEntry, gen: int, row: dict, fp: str, kept: dict | None, why: str,
                   busy: bool = False) -> None:
        b = self.b
        if b._shut or e not in b._entries or e.generation != gen or e.restoring is None:
            self._gone = [r for r in self._gone if r is not row]
            return
        if not fp:                          # not there: out of the list; unfinished work waits for it
            e.restoring = None
            b.removeBook(b._entries.index(e))
            if row.get("unfinished"):
                if not row.get("away"):
                    text = (f"'{e.name}' could not be opened: its PDF is not at {Path(row['path']).parent} any "
                            "more, or its drive is not connected. Your unfinished changes to it are kept, and "
                            "come back when the PDF is there again.")
                    # said only after the PDFs already added are looked at (one at a time, in order): one of
                    # them may be this book under another name, and then it does come back

                    def say() -> None:
                        if row["file"] not in self._claimed and not b._shut:
                            b.message.emit(text)
                    b._intake.submit(lambda: b._post(say))
                self.away.append({**row, "away": row.get("away") or time.time()})
                self._gone = [r for r in self._gone if r is not row]
            log.info("kept book not there", extra={"book": row["path"], "why": why})
        elif busy and row.get("unfinished"):    # not damaged: it stays on disk, for next time or when he adds it again
            e.restoring = None
            b.removeBook(b._entries.index(e))
            self.away.append(row)
            b.message.emit(f"Another program is using what Split+ kept of '{e.name}', so it is not shown now. Your "
                           "unfinished changes are safe: add the PDF again in a moment, or start Split+ again.")
        elif kept is None and busy:
            e.restoring = None
            b._start(e)
        elif kept is None:
            self.store.set_aside(row)
            e.restoring = None
            b.message.emit(f"What you had done to '{e.name}' last time could not be read back, so its chapters are "
                           "found again.")
            b._start(e)
        elif row.get("fp") and fp != row["fp"]:
            e.restoring = None
            if row.get("unfinished"):
                self._waits_elsewhere(row)
                b.message.emit(f"'{e.name}' is not the same PDF as last time, so your unfinished changes do not fit it "
                               "and its chapters are found again. They are kept for the PDF they were made on.")
            b._start(e)
        else:
            self._put_back(e, kept)
        b._refresh_plan()
        self._all_back()

    def _put_back(self, e: BookEntry, kept: dict, path: str = "") -> None:
        b = self.b
        e.restoring = None
        self.came.add(e.uid)
        for k in KEPT:
            if k in kept:
                setattr(e, k, kept[k])
        if "recalled" not in kept:          # kept by 2.14 or before
            e.recalled = e.learned
        if "parts_by" not in kept:          # by 2.21.0 or before
            e.parts_by = 1 if e.parts_done else 0
            e.old_names = True
            if e.plan is not None and backmatter.mark_from_list(e.plan) and e.exported_to and not e.unexported:
                e.new_number()                  # those files would be named as an appendix now
        if "exported_key" not in kept and e.exported_to:       # by 2.15 or before
            e.exported_key = bookstate.UNKNOWN
        e.went_back = e.went_back and not (e.parts_done and e.quality_done)     # only a search still to come can differ
        if path:
            e.plan.pdf_path, e.name = path, Path(path).stem
        for s in partnames.chapters_of(e.plan.sections if e.plan else []):
            partnames.give_way(s)           # kept by 2.14 or before: each part once, also in a book not in front
        e.table_kept = e.table_used
        starts, plan = kept.get("engine") or ([], None)
        e.engine_starts, e.engine_plan, e.report = starts, plan, kept.get("report")
        careful = self.careful
        state = kept.get("state")
        if state == BookState.CANCELLED.value or (careful and state != BookState.READY.value):
            e.state, e.stage, e.progress = BookState.CANCELLED, "", 0.0
            return
        if state != BookState.READY.value or not e.plan.sections:
            b._start(e)                     # it had not been read to the end: from the start
            return
        e.state, e.progress, e.stage, e.error = BookState.READY, 1.0, "", ""
        e.quality_progress = 1.0 if e.quality_done else 0.0
        self._back[0] += 1
        self._back[1] += e.unexported
        gen = e.generation
        if not careful:
            if 0 < e.parts_by < FINDER and not e.parts_failed:
                self._due.append(e)
            elif not e.parts_done and not e.parts_failed:
                for s in e.plan.sections if e.old_names else ():
                    s.hand_only = False             # (kept by 2.21.0 or before: the old rule is gone)
                b._look_for_parts(e)
            if not e.quality_done and not e.whole_file:
                e.quality_running = True
                b._quality_lane.submit(lambda: b._quality_job(e, gen))
            b._check_turned_parts(e)
        if b._entry() is e:
            sel = kept.get("sel", -1)
            b._refresh_plan()
            if isinstance(sel, int) and 0 <= sel < len(e.plan.sections):
                b.selectSection(sel)
            b.selectedSectionChanged.emit()

    def _all_back(self) -> None:
        if any(e.restoring is not None for e in self.b._entries):
            return
        self._look_again()
        if not self._back[0]:
            return
        n, changed = self._back
        self._back = [0, 0]
        text = f"{_plural(n, 'book')} {'is' if n == 1 else 'are'} back as you left {'it' if n == 1 else 'them'}."
        if changed:
            text += (" Your changes not exported yet are there too." if n == 1 else
                     f" {_plural(changed, 'book')} {'has' if changed == 1 else 'have'} changes not exported yet.")
        self.b.message.emit(text)

    def _look_again(self) -> None:
        """Split+ finds more parts now than when these books were read: once more, the one in front first."""
        due, self._due = self._due, []
        front = self.b._entry()
        for e in sorted(due, key=lambda e: e is not front):
            if e in self.b._entries and e.has_plan and not e.parts_running:
                e.looking_again = True
                self.b._look_for_parts(e)

    def waiting(self, fp: str) -> dict | None:
        """Worker thread: unfinished work waiting for the PDF with this fingerprint (he moved or renamed it).
        Raises Busy when another program holds that work just now."""
        row = next((r for r in [*self.away, *self._gone] if r.get("fp") == fp), None)
        if row is None:
            return None
        self._claimed.add(row["file"])
        try:
            return {**self.store.read_book(row), "row": row}
        except Busy:
            raise
        except Exception:  # noqa: BLE001
            log.exception("a kept book could not be read", extra={"book": row["path"]})
            return None

    def _waits_elsewhere(self, row: dict) -> None:
        """Another PDF has this one's place: its unfinished work goes on waiting under another name."""
        try:
            self.away.append({**self.store.step_aside(row), "away": row.get("away") or time.time()})
        except OSError:
            log.exception("unfinished work could not be moved", extra={"book": row["path"]})

    def opened(self, e: BookEntry, path: str, fp: str) -> None:
        """This PDF opens as a book of its own, at a path where unfinished work was waiting: that work
        belongs to another PDF (or cannot be read), so it makes room before this book is kept there."""
        row = next((r for r in self.away if r["file"] == OpenBooks.file_of(path)), None)
        if row is None:
            return
        self.away.remove(row)
        if row.get("fp") == fp:
            self.store.set_aside(row)
            self.b.message.emit(f"What you had done to '{e.name}' last time could not be read back, so its chapters "
                                "are found again.")
            return
        self._waits_elsewhere(row)
        self.b.message.emit(f"'{e.name}' is not the PDF you had not finished under this name, so your changes do not "
                            "fit it. They are kept for the PDF they were made on.")

    def found_again(self, e: BookEntry, kept: dict, path: str) -> None:
        """The PDF came back under another name or folder: his unfinished work goes on with it."""
        self.away = [r for r in self.away if r["file"] != kept["row"]["file"]]
        self._put_back(e, kept, path)
        self._back = [0, 0]
        self._look_again()
        self.b.message.emit(f"'{e.name}' is the book you had not finished: your changes are back.")
        self.b._refresh_plan()
