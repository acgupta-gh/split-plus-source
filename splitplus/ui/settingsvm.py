"""app.outputSettings: what the settings page of the new screens needs and `app` does not offer already (28 Dec 2026).

Nothing is kept here: the same settings file, the same setters as the old screens (partsvm, chaptersvm), so the two can
never drift apart. Everything else on the page binds straight to today's properties of `app`.
"""
from __future__ import annotations

import copy
import dataclasses
import os
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.export import naming
from splitplus.export.options import PartLayout
from splitplus.log import get_logger
from splitplus.ui.settings import PART_NAMING_CHOICES

if TYPE_CHECKING:
    from splitplus.ui.models import Backend

log = get_logger(__name__)

UNREAD = ("Your settings could not be read just now: another program is using the file. Nothing is lost, and they come "
          "back by themselves. Until then Split+ uses the usual settings. What you change here holds at once and is saved then.")
UNSAVED = ("This setting is in use now, but could not be saved yet: another program is using the settings file. "
           "Split+ goes on trying.")
NO_NAMES = "No names: the keys 1 to 9 name nothing."
MOST_NAMES, LONGEST_NAME = 30, 60            # as Settings.names() cuts them
MADE_UP = ("Book name", 6, "Partnership Accounts")      # the book of today's labels, when none is in front


def _tidy(text: str) -> list[str]:
    return [" ".join(x.split()) for x in str(text or "").splitlines() if x.strip()]


def _drive_gone(folder: str) -> bool:
    """The drive or the network place itself is not there (a folder that is only missing is made by the export)."""
    root = Path(folder).anchor
    return bool(root) and not os.path.exists(root)


class OutputSettings(QObject):
    changed = Signal()

    def __init__(self, backend: "Backend"):
        super().__init__(backend if isinstance(backend, QObject) else None)
        self._b = backend
        self._shut = False
        self._examples: tuple[tuple, dict] | None = None      # (what they were made from, the names)
        self._notes: dict[str, str] = {}                      # folder -> what is wrong with it, looked at once
        self._front = self._book()
        backend.settingsChanged.connect(self._settings_changed)
        backend.stateChanged.connect(self._book_changed)      # another book in front: other examples

    # ------------------------------------------------------------ when to tell
    def _settings_changed(self) -> None:
        if not self._shut:
            self.changed.emit()

    def _book(self) -> tuple:
        e = self._b._entry()
        if e is None or not e.has_plan:
            return (e.uid,) if e is not None else ()
        secs = e.plan.sections             # the part search adds parts, and that is no edit
        return e.uid, e.generation, e.edits, len(secs), sum(len(s.subsections) for s in secs)

    def _book_changed(self) -> None:
        now = self._book()
        if not self._shut and now != self._front:
            self._front = now
            self.changed.emit()

    @Slot()
    def refresh(self) -> None:
        """The page has just been opened: look at the folders again (a drive may be back)."""
        self._notes.clear()
        self._settings_changed()

    def shutdown(self) -> None:
        self._shut = True

    # ------------------------------------------------------------ the part names
    partNames = Property(str, lambda s: "\n".join(s._b.settings.names()), notify=changed)

    @Slot(str)
    def setPartNames(self, text: str) -> None:
        # after the closing nothing is written: a save that fails then would wait on a timer (24 Dec 2026)
        if not self._shut and _tidy(text) != self._b.settings.names():
            self._b.partsVm.setNames(text)

    @Slot(str, result=str)
    def namesNote(self, text: str) -> str:
        """What the box says while he types ("" = nothing to say)."""
        lines = _tidy(text)
        if not lines:
            return NO_NAMES
        if len(lines) > MOST_NAMES:
            return f"Only the first {MOST_NAMES} names are kept."
        long = next((x for x in lines if len(x) > LONGEST_NAME), None)
        return f"“{long[:24]}…” is cut after {LONGEST_NAME} letters." if long else ""

    # ------------------------------------------------------------ how part files are named
    def _part_choices(self) -> list[tuple[str, str]]:
        ch, now = list(PART_NAMING_CHOICES), self._b.settings.part_pattern
        if now not in [p for _, p in ch]:                     # written into the file by hand: shown, and it stays
            ch.append((f"Custom: {now}", now))
        return ch

    partNamingOptions = Property(list, lambda s: [label for label, _ in s._part_choices()], notify=changed)
    partNamingIndex = Property(int, lambda s: [p for _, p in s._part_choices()].index(s._b.settings.part_pattern),
                               notify=changed)

    @Slot(int)
    def setPartNaming(self, i: int) -> None:
        self._b.partsVm.setNaming(i)                          # its own list ends before "Custom": that one stays as it is

    # ------------------------------------------------------------ By chapter's folder
    chapterRoot = Property(str, lambda s: os.path.normpath(s._b.settings.chapter_root)
                           if s._b.settings.chapter_root else "", notify=changed)

    @Slot("QVariant")
    def setChapterRoot(self, url) -> None:
        # By chapter goes on with a copy that waited for this folder. Asked for here, it is only a setting:
        # nothing may start to be copied by itself
        self._b.chaptersVm.cancelRootChoice()
        self._b.chaptersVm.setRoot(url)

    @Slot()
    def openChapterRoot(self) -> None:
        folder = self._b.settings.chapter_root
        if folder and os.path.isdir(folder):
            self._b._open_folder(os.path.normpath(folder))
        else:
            self._b.message.emit("This folder does not exist yet.")

    # ------------------------------------------------------------ what is wrong now
    def _held_words(self) -> str:
        if self._b.settings.unread:
            return UNREAD
        return UNSAVED if self._b._settings_unsaved else ""
    held = Property(str, _held_words, notify=changed)

    def _note(self, folder: str) -> str:
        if folder and folder not in self._notes:
            self._notes[folder] = f"The folder cannot be reached: {folder}" if _drive_gone(folder) else ""
        return self._notes.get(folder, "")
    folderNote = Property(str, lambda s: s._note(s._b.outputFolder), notify=changed)
    chapterRootNote = Property(str, lambda s: s._note(s.chapterRoot), notify=changed)

    # ------------------------------------------------------------ the names as the book in front would get them
    examples = Property("QVariantMap", lambda s: s._names(), notify=changed)

    def _names(self) -> dict[str, str]:
        s = self._b.settings
        key = (self._book(), s.chapter_pattern, s.part_pattern, s.output_dir, s.coc_folders, s.part_folders,
               s.include_front_matter)
        if self._examples is None or self._examples[0] != key:
            self._examples = (key, {**self._made_up(), **self._of_the_book()})
        return self._examples[1]

    def _made_up(self) -> dict[str, str]:
        s, (book, num, title) = self._b.settings, MADE_UP
        part = s.part_pattern.replace("{pnum}", "2").replace("{part}", "MCQs")
        return {"chapter": naming.render(s.chapter_pattern, book, num, title) + ".pdf",
                "part": naming.render(part, book, num, title) + ".pdf", "folder": ""}

    def _of_the_book(self) -> dict[str, str]:
        """From the exporter's own list of files, so an example is a name that will really be written."""
        e = self._b._entry()
        if e is None or not e.has_plan:
            return {}
        from splitplus.export.exporter import _plan_jobs
        out: dict[str, str] = {}
        try:
            out["folder"] = self._b.exportTarget
            path = e.plan.pdf_path
            out_dir, o = self._b._out_dir_for(path, self._b.settings.export_options())
            o = dataclasses.replace(o, subsection_files=True, part_layout=PartLayout.CHAPTER)
            book = naming.safe_name(o.book_name or Path(path).stem, "Book")
            folder = Path(out_dir) / book if o.book_subfolder else Path(out_dir)
            jobs = _plan_jobs(copy.deepcopy(e.plan), o, book, folder)
        except Exception:  # noqa: BLE001  a name too long, a plan that cannot be exported yet: the made-up names do
            log.debug("no example names from this book", exc_info=True)
            return out
        for name, kind in (("chapter", "chapter"), ("part", "subsection")):
            stem = next((j.stem for j in jobs if j.kind == kind), "")
            if stem:
                out[name] = f"{stem}.pdf"
        return out
