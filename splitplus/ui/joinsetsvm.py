"""View-model for "Join sets in a folder…" (2.7): several sets joined in one run.

He picks a folder; every set of files named as parts of one another (``_P1`` /
``_P2``, ``Part 1``, ``Vol 1``) is listed, ticked, with the name its joined PDF will
get (he can change it). A set whose joined PDF is already there comes unticked and
says so. Saved beside each set's files by default, or all into one folder he
picks. One summary at the end. Stop ends the run at its next step: the set being
joined saves nothing, sets already saved stay. His files are only read; nothing is
ever written over an existing file. The work is splitplus.library.joinsets'.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.library import joinsets
from splitplus.log import get_logger
from splitplus.ui.joinvm import _to_path
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.workers import Lane

if TYPE_CHECKING:
    from splitplus.ui.models import Backend

log = get_logger(__name__)


class JoinSets(QObject):
    changed = Signal()
    ready = Signal()            # the folder was looked through: show the window
    finished = Signal()         # a run ended (the summary is in summaryText)

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self._b = backend
        self._lane = Lane("join-sets")
        self._model = DictListModel(["index", "name", "filesText", "folderText", "ticked", "note",
                                     "status"], self)
        self._folder = ""
        self._subfolders = False
        self._sets: list[joinsets.FoundSet] = []
        self._ticked: list[bool] = []
        self._names: list[str] = []
        self._status: list[str] = []
        self._drop = True
        self._save_dir = ""           # "" = beside each set's files
        self._job = ""                # "" / "looking" / "joining"
        self._progress = 0.0
        self._text = ""
        self._summary = ""
        self._working = ""            # the working copy being written (kept by clean-ups elsewhere)
        self._cancel = threading.Event()
        self._gen = 0

    # ------------------------------------------------------------ properties
    sets = Property(QObject, lambda s: s._model, constant=True)
    folder = Property(str, lambda s: s._folder, notify=changed)
    subfolders = Property(bool, lambda s: s._subfolders, notify=changed)
    setCount = Property(int, lambda s: len(s._sets), notify=changed)
    tickedCount = Property(int, lambda s: sum(s._ticked), notify=changed)
    busy = Property(bool, lambda s: s._job != "", notify=changed)
    looking = Property(bool, lambda s: s._job == "looking", notify=changed)
    working = Property(bool, lambda s: s._job == "joining", notify=changed)
    canStop = Property(bool, lambda s: s._job == "joining" and not s._cancel.is_set(), notify=changed)
    progress = Property(float, lambda s: s._progress, notify=changed)
    stage = Property(str, lambda s: s._text, notify=changed)
    dropRepeats = Property(bool, lambda s: s._drop, notify=changed)
    saveFolder = Property(str, lambda s: s._save_dir, notify=changed)
    saveFolderText = Property(str, lambda s: s._save_dir or "Beside each set's files", notify=changed)
    summaryText = Property(str, lambda s: s._summary, notify=changed)
    emptyText = Property(str, lambda s: s._empty_text(), notify=changed)
    problem = Property(str, lambda s: s._problem(), notify=changed)
    canJoin = Property(bool, lambda s: s._job == "" and s._problem() == "" and any(s._ticked), notify=changed)

    @property
    def working_path(self) -> str:
        return self._working

    @property
    def writing(self) -> str:
        """The files being made now, in words ("" = none): closing the window asks first."""
        return "Sets of files are being joined." if self._job == "joining" else ""

    def _empty_text(self) -> str:
        if self._job == "looking" or self._sets or not self._folder:
            return ""
        where = "this folder or the folders inside it" if self._subfolders else "this folder"
        return (f"No sets found in {where}. A set is two or more files whose names end the same way "
                "with a number: _P1, _P2 or Part 1, Part 2 or Vol 1, Vol 2.")

    def _problem(self) -> str:
        for i, on in enumerate(self._ticked):
            if on:
                bad = joinsets.clean_name(self._names[i])[1]
                if bad:
                    return f"Set {i + 1}: {bad}"
        names = [joinsets.clean_name(self._names[i])[0].casefold()
                 for i, on in enumerate(self._ticked) if on]
        if self._save_dir and len(names) != len(set(names)):
            return "Two ticked sets have the same name and would go into one folder. Change one name."
        return ""

    def _rows(self) -> None:
        rows = []
        for i, st in enumerate(self._sets):
            n = len(st.paths)
            files = ", ".join(Path(p).name for p in st.paths)
            rows.append({"index": i, "name": self._names[i], "filesText": f"{n} files: {files}",
                         "folderText": st.folder, "ticked": self._ticked[i],
                         "note": f"'{st.name}.pdf' is there already: joined before?" if st.exists else "",
                         "status": self._status[i]})
        self._model.set_rows(rows)

    def _emit(self) -> None:
        self._rows()
        self.changed.emit()

    # ------------------------------------------------------------ looking
    @Slot("QVariant")
    def openFolder(self, url) -> None:
        """From the folder picker: list the sets found there."""
        path = _to_path(url)
        if not path:
            return
        if self._job == "joining":
            self._b.message.emit("Sets are being joined. Wait for them to finish first.")
            return
        self._folder = str(Path(path))
        self._save_dir, self._drop, self._summary = "", True, ""
        self._look()
        self.ready.emit()

    @Slot(bool)
    def setSubfolders(self, on: bool) -> None:
        if self._job == "joining" or bool(on) == self._subfolders:
            return
        self._subfolders = bool(on)
        if self._folder:
            self._look()

    def _look(self) -> None:
        self._gen += 1
        gen = self._gen
        self._cancel.set()
        self._cancel = threading.Event()
        cancel = self._cancel
        folder, sub = self._folder, self._subfolders
        self._sets, self._ticked, self._names, self._status = [], [], [], []
        self._summary = ""
        self._job = "looking"
        self._emit()

        def job():
            try:
                found = joinsets.find_sets(folder, subfolders=sub, cancel=cancel.is_set)
            except Exception:  # noqa: BLE001  shown as "none found"; the log has why
                log.exception("sets not looked for")
                found = []

            def done():
                if gen != self._gen:
                    return
                self._sets = found
                self._ticked = [not s.exists for s in found]   # joined before: unticked, and it says so
                self._names = [s.name for s in found]
                self._status = [""] * len(found)
                self._job = ""
                self._emit()
            self._b._post(done)

        self._lane.submit(job)

    # ------------------------------------------------------------ his choices
    @Slot(int, bool)
    def setTicked(self, i: int, on: bool) -> None:
        if self._job or not 0 <= i < len(self._sets):
            return
        self._ticked[i] = bool(on)
        self._summary = ""
        self._emit()

    @Slot(bool)
    def tickAll(self, on: bool) -> None:
        if self._job:
            return
        self._ticked = [bool(on)] * len(self._sets)
        self._summary = ""
        self._emit()

    @Slot(int, str)
    def setName(self, i: int, name: str) -> None:
        if self._job or not 0 <= i < len(self._sets):
            return
        self._names[i] = str(name or "")
        self._summary = ""
        self.changed.emit()     # the rows are not rebuilt while he types (the box would lose its place)

    @Slot(bool)
    def setDropRepeats(self, on: bool) -> None:
        self._drop = bool(on)
        self.changed.emit()

    @Slot("QVariant")
    def setSaveFolder(self, url) -> None:
        path = _to_path(url)
        if path:
            self._save_dir = str(Path(path))
            self._summary = ""
            self.changed.emit()

    @Slot()
    def saveBeside(self) -> None:
        self._save_dir = ""
        self.changed.emit()

    @Slot()
    def close(self) -> None:
        """The window was closed: stop looking (a run that is writing is stopped by Stop only)."""
        if self._job == "looking":
            self._cancel.set()
            self._gen += 1
            self._job = ""
            self.changed.emit()

    @Slot()
    def stop(self) -> None:
        if self._job == "joining" and not self._cancel.is_set():
            self._cancel.set()
            self._text = "Stopping… (nothing half-made is saved)"
            self.changed.emit()

    # ------------------------------------------------------------ joining
    @Slot()
    def join(self) -> None:
        if not self.canJoin:
            if self._problem():
                self._b.message.emit(self._problem())
            return
        if self._b.joinVm.busy:          # both use Split+'s working folder: one join at a time
            self._b.message.emit("A join is still being written. Wait for it to finish first.")
            return
        order = [i for i, on in enumerate(self._ticked) if on]
        jobs = [joinsets.SetJob(paths=list(self._sets[i].paths), name=self._names[i],
                                dest=self._save_dir or self._sets[i].folder) for i in order]
        base = self._b.joined_dir()
        keep = self._b.joined_in_use()      # read here, on the screen's thread
        drop = self._drop
        self._cancel = threading.Event()
        cancel = self._cancel
        self._status = ["" if not on else "waiting" for on in self._ticked]
        self._job, self._progress, self._summary = "joining", 0.0, ""
        self._text = f"Joining set 1 of {len(jobs)}"
        self._emit()
        n = len(jobs)

        def progress(k: int, f: float, text: str) -> None:
            def show():
                if self._cancel.is_set():
                    return
                self._progress = (k + max(0.0, min(1.0, f))) / n
                self._text = f"Set {k + 1} of {n}: {text}"
                if self._status[order[k]] == "waiting":
                    self._status[order[k]] = "joining"
                    self._rows()
                self.changed.emit()
            self._b._post(show)

        def working(path: str) -> None:
            self._working = path          # a plain string: read by clean-ups on the screen's thread

        def job():
            try:
                results = joinsets.run_sets(jobs, base, keep=keep, drop_repeats=drop,
                                            progress=progress, cancel=cancel.is_set, working=working)
            except Exception as ex:  # noqa: BLE001  never leave the window stuck
                log.exception("sets run failed")
                results = [joinsets.SetResult(job=j, status="failed", reason=str(ex)) for j in jobs]
            self._b._post(lambda: self._done(order, results))

        self._lane.submit(job)

    def _done(self, order: list[int], results: list) -> None:
        for i, r in zip(order, results):
            self._status[i] = {"saved": "saved", "failed": "not joined", "stopped": "not joined (stopped)"}.get(
                r.status, r.status)
            if r.status == "saved":
                self._ticked[i] = False           # done: a second Join does not make " (2)" copies
        self._job, self._progress, self._text = "", 0.0, ""
        self._summary = joinsets.summary(results)
        self._emit()
        self.finished.emit()
        folders = {str(Path(r.saved).parent) for r in results if r.status == "saved"}
        if len(folders) == 1 and self._b.settings.open_after_export:
            try:
                self._b._open_folder(folders.pop())
            except Exception:  # noqa: BLE001
                log.exception("folder not opened")

    @Slot(int)
    def openSetFolder(self, i: int) -> None:
        if 0 <= i < len(self._sets):
            try:
                self._b._open_folder(self._sets[i].folder)
            except Exception:  # noqa: BLE001
                log.exception("folder not opened")

    def shutdown(self) -> None:
        self._cancel.set()
        self._lane.stop()
