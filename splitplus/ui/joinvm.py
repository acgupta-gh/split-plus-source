"""View-model for "Join PDFs" (was "Join parts"): several PDF files made one.

He picks the part files (or accepts a suggestion: files named ..._P1, ..._P2, or
whose printed page numbers carry on from one file to the next), sees them in
order with the check of each join (a page scanned twice where two parts meet),
can reorder or take one out, then either

* "Join and find chapters": the parts are joined into Split+'s own working
  folder (never next to his files) and the joined book replaces the parts in
  the list; it is then analysed, checked and exported like any book, with its
  files named without "_P1" and written beside the parts, or
* "Join only": the joined PDF is saved under the name he gives, in the folder he
  picks (default: the joined name, beside the first file); a new name if one is
  there already, nothing is overwritten, and nothing is split.

The words say "files", not "parts of one book": Join only is also a plain
"make these PDFs one" tool (2.7). Several sets at once: ui/joinsetsvm.py.

The joining itself is splitplus.library.joinparts'; this runs it off the
screen's thread and keeps his choices. His part files are only read.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from splitplus.library import joinparts, joinsets
from splitplus.log import get_logger
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.workers import Lane

if TYPE_CHECKING:
    from splitplus.ui.models import Backend

log = get_logger(__name__)


def _to_path(url) -> str:
    if isinstance(url, QUrl):
        return url.toLocalFile()
    s = str(url or "")
    return QUrl(s).toLocalFile() or s


def _first_number(labels: list[str], first: bool) -> tuple[int, int] | None:
    """(index, printed number) of the first (or last) page within 6 pages of that end whose printed
    number is plain digits; None when there is none."""
    idx = range(min(6, len(labels))) if first else range(len(labels) - 1, max(-1, len(labels) - 7), -1)
    for i in idx:
        lab = (labels[i] or "").strip()
        if lab.isdigit():
            return i, int(lab)
    return None


def pages_continue(labels_a: list[str], labels_b: list[str]) -> bool:
    """True when the printed page numbers of B carry straight on from A: A's last page would be
    printed n and B's first page n + 1 (one page of slack for a blank or a repeat at the join).
    A must reach at least page 20, so two short papers numbered 1-4 and 5-8 are not taken for parts."""
    a, b = _first_number(labels_a, first=False), _first_number(labels_b, first=True)
    if a is None or b is None:
        return False
    a_end = a[1] + (len(labels_a) - 1 - a[0])      # printed number A's last page would carry
    b_start = b[1] - b[0]                          # printed number B's first page would carry
    return a_end >= 20 and b_start > 1 and abs(b_start - (a_end + 1)) <= 1


class JoinParts(QObject):
    changed = Signal()
    ready = Signal()             # the parts are listed and checked: show the dialog
    finished = Signal(bool)      # a join ended: True = joined (or saved), False = it failed

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self._b = backend
        self._lane = Lane("join")
        self._parts_model = DictListModel(["index", "name", "pagesText", "note"], self)
        self._paths: list[str] = []
        self._pages: dict[str, int] = {}
        self._unreadable: dict[str, str] = {}
        self._repeats: list = []         # joinparts.SeamRepeat for the current order
        self._seam_failed = False        # the joins could not be checked (never shown as "none repeated")
        self._drop = True                # leave the repeated pages out (he sees and can untick it)
        self._job = ""                   # "" / "checking" / "joining" / "saving"
        self._progress = 0.0
        self._text = ""
        self._cancel = threading.Event()
        self._gen = 0
        self._save_name: str | None = None   # typed by him (None = the suggested name, which follows the order)
        self._save_dir = ""              # "" = beside the first file

    # ------------------------------------------------------------ properties
    parts = Property(QObject, lambda s: s._parts_model, constant=True)
    partCount = Property(int, lambda s: len(s._paths), notify=changed)
    busy = Property(bool, lambda s: s._job != "", notify=changed)
    checking = Property(bool, lambda s: s._job == "checking", notify=changed)
    working = Property(bool, lambda s: s._job in ("joining", "saving"), notify=changed)
    canStop = Property(bool, lambda s: s._job == "joining" and not s._cancel.is_set(), notify=changed)
    progress = Property(float, lambda s: s._progress, notify=changed)
    stage = Property(str, lambda s: s._text, notify=changed)
    joinedName = Property(str, lambda s: joinparts.joined_name(s._paths) if len(s._paths) >= 2 else "",
                          notify=changed)
    seamText = Property(str, lambda s: s._seam_text(), notify=changed)
    hasRepeats = Property(bool, lambda s: bool(s._repeats), notify=changed)
    dropRepeats = Property(bool, lambda s: s._drop, notify=changed)
    problem = Property(str, lambda s: s._problem(), notify=changed)
    canJoin = Property(bool, lambda s: s._job == "" and s._problem() == "", notify=changed)
    totalText = Property(str, lambda s: s._total_text(), notify=changed)
    saveName = Property(str, lambda s: s._name(), notify=changed)
    nameProblem = Property(str, lambda s: joinsets.clean_name(s._name())[1] if len(s._paths) >= 2 else "",
                           notify=changed)
    saveFolder = Property(str, lambda s: s._save_dir, notify=changed)
    saveFolderText = Property(str, lambda s: s._folder_text(), notify=changed)
    canSave = Property(bool, lambda s: s.canJoin and joinsets.clean_name(s._name())[1] == "", notify=changed)

    @property
    def writing(self) -> str:
        """The file being made now, in words ("" = none): closing the window asks first."""
        return "PDFs are being joined." if self._job in ("joining", "saving") else ""

    def _name(self) -> str:
        if self._save_name is not None:
            return self._save_name
        return joinparts.joined_name(self._paths) if len(self._paths) >= 2 else ""

    def _dest(self) -> str:
        return self._save_dir or (str(Path(self._paths[0]).parent) if self._paths else "")

    def _folder_text(self) -> str:
        if not self._paths:
            return ""
        return self._save_dir if self._save_dir else f"Beside the first file ({Path(self._paths[0]).parent})"

    def _names(self) -> list[str]:
        return [Path(p).name for p in self._paths]

    def _seam_text(self) -> str:
        if self._job == "checking":
            return "Checking where the files meet…"
        if len(self._paths) < 2 or self._problem():
            return ""
        if self._seam_failed:
            return "Where the files meet could not be checked. Look at the first page of each file after joining."
        if not self._repeats:
            return "Where the files meet: no page is repeated."
        return "\n".join(joinsets.repeat_words(r) for r in self._repeats)

    def _problem(self) -> str:
        if len(self._paths) < 2:
            return "Pick at least two PDF files to join."
        bad = [f"'{Path(p).name}': {self._unreadable[p]}" for p in self._paths if p in self._unreadable]
        if bad:
            return "Cannot be joined: " + "; ".join(bad) + ". Take it out of the list."
        return ""

    def _total_text(self) -> str:
        if self._job == "checking" or any(p not in self._pages for p in self._paths):
            return ""
        n = sum(self._pages[p] for p in self._paths)
        dropped = len(self._repeats) if self._drop else 0
        return f"{n - dropped} pages in all" + (f" ({dropped} repeated page left out)" if dropped == 1 else
                                                f" ({dropped} repeated pages left out)" if dropped else "")

    def _rows(self) -> None:
        rows = []
        for i, p in enumerate(self._paths):
            n = self._pages.get(p)
            rows.append({"index": i, "name": Path(p).name,
                         "pagesText": f"{n} pages" if n else "",
                         "note": self._unreadable.get(p, "")})
        self._parts_model.set_rows(rows)

    def _emit(self) -> None:
        self._rows()
        self.changed.emit()

    # ------------------------------------------------------------ opening
    @Slot("QVariantList")
    def open(self, urls: list) -> None:
        """From the "Join PDFs" file picker: order the files and check their joins."""
        paths = [_to_path(u) for u in urls]
        self.open_paths([p for p in paths if p.lower().endswith(".pdf")])

    def open_paths(self, paths: list[str], keep_order: bool = False) -> None:
        """keep_order: the caller already knows the order (a suggestion found from the
        printed page numbers): do not re-sort by file name."""
        if self._job in ("joining", "saving") or self._b.joinSetsVm.busy:
            self._b.message.emit("A join is still being written. Wait for it to finish first.")
            return
        seen, uniq = set(), []
        for p in paths:
            k = str(Path(p).resolve()).casefold()
            if k not in seen:
                seen.add(k)
                uniq.append(str(Path(p)))
        if len(uniq) < 2:
            self._b.message.emit("Pick at least two PDF files to join.")
            return
        self._paths = uniq if keep_order else joinparts.order_parts(uniq)
        self._drop = True
        self._save_name, self._save_dir = None, ""   # each opening starts from the suggestion
        self._check()
        self.ready.emit()

    @Slot(int, int)
    def move(self, i: int, step: int) -> None:
        j = i + step
        if self._job or not (0 <= i < len(self._paths) and 0 <= j < len(self._paths)):
            return
        self._paths[i], self._paths[j] = self._paths[j], self._paths[i]
        self._check()

    @Slot(int)
    def remove(self, i: int) -> None:
        if self._job or not 0 <= i < len(self._paths):
            return
        del self._paths[i]
        self._check()

    @Slot(bool)
    def setDropRepeats(self, on: bool) -> None:
        self._drop = bool(on)
        self.changed.emit()

    @Slot(str)
    def setSaveName(self, name: str) -> None:
        """The name box: kept as typed (an empty box is refused when saving, never guessed)."""
        self._save_name = str(name or "")
        self.changed.emit()

    @Slot("QVariant")
    def setSaveFolder(self, url) -> None:
        path = _to_path(url)
        if path:
            self._save_dir = str(Path(path))
            self.changed.emit()

    @Slot()
    def saveBeside(self) -> None:
        self._save_dir = ""
        self.changed.emit()

    @Slot()
    def close(self) -> None:
        """The dialog was closed: stop a running check (a join that is writing finishes)."""
        if self._job == "checking":
            self._cancel.set()

    @Slot()
    def stop(self) -> None:
        """Stop (2.5 C1): a join running stops at its next step (saving, one short copy,
        finishes). The half-made working copy is removed, nothing is saved, and his parts
        are only ever read."""
        if self._job == "joining" and not self._cancel.is_set():
            self._cancel.set()
            self._text = "Stopping…"
            self.changed.emit()

    def _check(self) -> None:
        """Count the pages and look for a page scanned twice at each join (worker thread)."""
        self._gen += 1
        gen = self._gen
        self._cancel.set()
        self._cancel = threading.Event()
        cancel = self._cancel
        paths = list(self._paths)
        self._repeats = []
        self._seam_failed = False
        self._job = "checking" if len(paths) >= 2 else ""
        self._emit()
        if len(paths) < 2:
            return

        def job():
            pages, bad = {}, {}
            for p in paths:
                try:
                    pages[p] = _count(p)
                except Exception as ex:  # noqa: BLE001  shown on its row; the join is refused
                    bad[p] = str(ex) or "it could not be opened"
            repeats, failed = [], False
            if not bad:
                try:
                    repeats = joinparts.check_seams(paths, cancel=cancel.is_set)
                except Exception:  # noqa: BLE001  a check that fails must not stop the join
                    if not cancel.is_set():        # a cancel (order changed) is normal, not a fault
                        failed = True
                        log.exception("seam check failed")

            def done():
                if gen != self._gen:
                    return
                self._pages.update(pages)
                self._unreadable = bad
                self._repeats = repeats
                self._seam_failed = failed
                self._job = ""
                self._emit()
            self._b._post(done)

        self._lane.submit(job)

    # ------------------------------------------------------------ joining
    def _drop_list(self) -> list[tuple[int, int]]:
        return [(r.part, r.page) for r in self._repeats] if self._drop else []

    @Slot()
    def joinAndSplit(self) -> None:
        """Join into Split+'s working folder; the joined book replaces the parts in the list."""
        self._join(split=True)

    @Slot()
    def joinOnly(self) -> None:
        """Join and save the one PDF beside the parts; nothing is split."""
        self._join(split=False)

    def _join(self, split: bool) -> None:
        if not self.canJoin:
            if self._problem():
                self._b.message.emit(self._problem())
            return
        if self._b.joinSetsVm.busy:     # both use Split+'s working folder: one join at a time
            self._b.message.emit("Several sets are being joined. Wait for them to finish first.")
            return
        name, bad = joinsets.clean_name(self._name())
        if not split and bad:
            self._b.message.emit(bad)
            return
        dest = self._dest()
        paths, drop = list(self._paths), self._drop_list()
        base = self._b.joined_dir()
        keep = self._b.joined_in_use()       # read here, on the screen's thread
        self._cancel = threading.Event()
        cancel = self._cancel
        self._job, self._progress, self._text = "joining", 0.0, "Joining the parts"
        self.changed.emit()

        def progress(f: float, text: str) -> None:
            def show():
                self._progress, self._text = float(f), str(text)
                self.changed.emit()
            self._b._post(show)

        def job():
            try:
                # reads the parts (a few MB each): off the screen's thread, and a part
                # renamed or locked since the check is reported, never a dead button
                out = joinparts.cache_path_for(paths, drop, base=base)
                if joinparts.in_use(out, keep):
                    # the same files are joined already for a book in the list, and its pages
                    # are open, so Windows would refuse a new copy: same bytes, reuse it
                    jb = joinparts.joined_already(paths, out, drop)
                else:
                    jb = joinparts.join_parts(paths, out, drop=drop, progress=progress,
                                              cancel=cancel.is_set)
                if cancel.is_set():          # stopped just as it finished: the copy is not wanted
                    joinparts.clear_cache(base=base, keep=keep)
                    raise joinparts.JoinError("Stopped")
                saved = ""
                if not split:
                    self._b._post(lambda: self._set_stage("saving", "Saving the joined PDF"))
                    saved = str(joinparts.save_joined(jb.path, dest, name=name))
                    try:   # the working copy is not needed once it is saved
                        joinparts.clear_cache(base=base, keep=keep)
                    except Exception:  # noqa: BLE001
                        log.exception("joined working copy not removed")
            except Exception as ex:  # noqa: BLE001  JoinError says why in plain words
                if cancel.is_set():          # he pressed Stop: a normal outcome, not a fault
                    self._b._post(lambda: self._finish("Join stopped. Nothing was saved; your files are not touched."))
                    return
                if not isinstance(ex, joinparts.JoinError):
                    log.exception("join failed", extra={"parts": paths})
                msg = str(ex) if isinstance(ex, joinparts.JoinError) else f"The files could not be joined: {ex}"
                self._b._post(lambda: self._finish(msg))
                return
            if split:
                self._b._post(lambda: self._joined(jb, paths))
            else:
                note = "" if Path(saved).name == f"{name}.pdf" else \
                    f" ('{name}.pdf' was there already, so a new name was used)"
                self._b._post(lambda: self._finish(f"Joined PDF saved: {saved}{note}", saved))

        self._lane.submit(job)

    def _set_stage(self, job: str, text: str) -> None:
        self._job, self._text = job, text
        self.changed.emit()

    def _joined(self, jb, paths: list[str]) -> None:
        self._job = ""
        self.changed.emit()
        self._b.add_joined(jb, paths)
        self.finished.emit(True)

    def _finish(self, text: str, folder_file: str = "") -> None:
        self._job = ""
        self.changed.emit()
        self._b.message.emit(text)
        self.finished.emit(bool(folder_file))
        if folder_file and self._b.settings.open_after_export:
            try:
                self._b._open_folder(str(Path(folder_file).parent))
            except Exception:  # noqa: BLE001
                log.exception("folder not opened")

    def shutdown(self) -> None:
        self._cancel.set()
        self._lane.stop()


def _count(path: str) -> int:
    """Pages of one part, or a plain reason it cannot be joined."""
    import pymupdf
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise ValueError("it is password-protected")
        if not doc.is_pdf:
            raise ValueError("it is not a PDF")
        if doc.page_count == 0:
            raise ValueError("it has no pages")
        return doc.page_count


def suggestion_text(paths: list[str]) -> str:
    names = [Path(p).name for p in paths]
    return (f"{' and '.join([', '.join(names[:-1]), names[-1]]) if len(names) > 1 else names[0]} "
            "look like parts of one book. Join them before splitting?")
