"""View-models: turn BookPlans and background jobs into what the QML screens show.

All plan logic (moving a page boundary, what "Needs you" means, counts, when
export is allowed) and all job control lives here; QML only displays and
forwards clicks. Slow work (opening a book, finding chapters, page checks,
export, update download) runs on worker threads (see workers.py); results come
back to this thread through a Bridge, so nothing here is touched by two
threads at once.
"""
from __future__ import annotations

import copy
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pymupdf
from PySide6.QtCore import Property, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage, QTransform
from PySide6.QtQuick import QQuickImageProvider

from splitplus import appinfo
from splitplus.export import PRESETS, Preset
from splitplus.export.options import COMPRESSIONS, Compression
from splitplus.subsections import partnames
from splitplus.library import Library, default_library
from splitplus.library import held, learned
from splitplus.library.readpages import KeptPages
from splitplus.log import get_logger
from splitplus.models import BookMode, BookPlan, Certainty, FixKind, PageFix, Section, SectionKind
from splitplus.ui.analysis import Analyzer, get_analyzer
from splitplus.ui.backend_common import (  # noqa: F401  (tests and tools read them here)
    _range, _has_files, _plural, _in_quotes, FIX_LABEL, BY_YOU, STRAIGHTEN_MAX, SUGGEST_LABEL, NOT_NOW,
    CHAPTER_FILE_STAYS, rgb_cleaner, _default_inspector, _unread_text, _parts_unread_text, _default_part_finder,
    whole_file_plan, _EPS, TABLE_STEP, EditsStep, PAGES_WOULD_BE_LOST, _touch, _rehome_parts,
    _Unreadable)
from splitplus.ui.backend_export import Exporting
from splitplus.ui.backend_edits import PlanEdits
from splitplus.ui.backend_pages import PageEditing
from splitplus.ui.backend_answers import Answers
from splitplus.ui.backend_books import BookList
from splitplus.ui.backend_jobs import BookJobs
from splitplus.ui.books import BookEntry, BookState
from splitplus.ui.chaptersvm import ChapterFolders
from splitplus.ui.chaptertable import ChapterTable
from splitplus.ui.partrows import SUB_KIND_LABEL, PartRows, rows_of
from splitplus.ui.chapterstart import ChapterStart
from splitplus.ui.partsplanvm import PartsPlan
from splitplus.ui.joinsetsvm import JoinSets
from splitplus.ui.joinvm import JoinParts, suggestion_text
from splitplus.ui.libraryvm import FolderScan, History, book_group, book_short, group_order
from splitplus.ui.keepopen import KeepOpen
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.reviewvm import Review
from splitplus.ui.workhome import HomeScreen
from splitplus.ui.workpagerows import NOT_FINISHED, checks_note
from splitplus.ui.workpages import PagesWork
from splitplus.ui.workvm import WorkScreen
from splitplus.ui.partstable import PartsTable
from splitplus.ui.workkinds import WorkKinds
from splitplus.ui.worktable import WorkTable
from splitplus.ui.terms import NEW_WELCOME_STEPS, NEW_WELCOME_TERMS, TERMS, WELCOME_STEPS, WELCOME_TERMS
from splitplus.ui.settings import (IF_SPLIT_CHOICES, LAYOUT_CHOICES, MID_PAGE_CHOICES, NAMING_CHOICES, PART_LAYOUT_CHOICES,
                                   SIZE_CAP_CHOICES,
                                   Settings, bookmarks_supported, part_folders_supported)
from splitplus.ui.exportvm import ExportCheck
from splitplus.ui.settingsvm import OutputSettings
from splitplus.engine.pages import text_rows
from splitplus.ui.takename import TakeName
from splitplus.ui.workers import Bridge, Lane
from splitplus.ui import needs as needwords
from splitplus.ui import bookstate, chapterticks
from splitplus.ui.partanswer import keep_hand_parts as _keep_hand_parts, plan_shape as _plan_shape  # noqa: F401
from splitplus.ui import pagefix
from splitplus.ui.pagesfine import PagesFine
from splitplus.ui.pagesteps import LEFT_OUT_BY_YOU, TURNED_BY_YOU
from splitplus.pageedits import tilt_value
from splitplus.ui.settings import COMPRESSION_CHOICES  # 2.4 stage 6

log = get_logger(__name__)

__all__ = ["Backend", "PageProvider", "DictListModel", "NOT_NOW"]


class Backend(Exporting, PlanEdits, PageEditing, Answers, BookList, BookJobs, QObject):
    """Everything the main window needs; one object, exposed to QML as `app`."""

    stateChanged = Signal()
    ticksChanged = Signal()              # a "looked at" tick only: the plan is as it was
    # how far along the book in front is, and nothing else: stateChanged makes the window read
    # some 60 values again, far too much several times a second (19 Dec 2026: it froze)
    progressChanged = Signal()
    selectedSectionChanged = Signal()
    renameRequested = Signal()
    pageSelectionChanged = Signal()          # the page / fix / doubt the Pages tab acts on
    pickedChanged = Signal()                 # the pages picked in "All pages"
    settingsChanged = Signal()
    updateChanged = Signal()
    exportChanged = Signal()
    exportProgressed = Signal()      # the export's percentage and words only
    message = Signal(str)                    # short notice (toast)
    kindWanted = Signal(int, float)          # the new screens show this part's kind in the table of all parts, its name open to change
    goToPlace = Signal(int)                  # the window shows this place (0 chapters ... 6 all pages)
    askOutputFolder = Signal()               # Export needs a folder first
    askExisting = Signal(str, int)        # the question; how many of this export's files are missing there
    confirmExport = Signal(str)              # "2 sections still need you — export anyway?"
    exportFinished = Signal(str, bool)       # plain result, ok
    batchFinished = Signal(str)              # "Export all ready books" summary
    errorShown = Signal(str)                 # an unexpected error, in plain words
    raiseWindow = Signal()                   # a second launch asked for this window
    wholeFileReady = Signal(int)             # a chapter file (uid) is ready: the parts editor opens on it
    quitRequested = Signal()
    removeAsked = Signal(int, str)           # a book (uid) with unexported edits: remove it? (the question)
    reanalyseAsked = Signal(int, str)        # ... analyse it again (drops them)? (the question)
    welcomeAsked = Signal()                  # first run (or Help > Welcome guide): show the welcome card
    straightenAsked = Signal(int, float, str)  # "Straighten by hand…": page, the angle to start at, a note

    def __init__(self, entries: list[BookEntry] | None = None, *, demo: bool = False,
                 analyzer: Analyzer | None = None, inspector: Callable | None = None, part_finder: Callable | None = None,
                 settings_path: Path | None | str = "default", check_updates: bool = True,
                 library: Library | None = None, folder_opener: Callable[[str], None] | None = None,
                 url_opener: Callable[[str], None] | None = None,
                 chapter_maps_path: Path | str | None = None, joined_dir: Path | str | None = None,
                 open_books_dir: Path | str | None = None, kept_pages_dir: Path | str | None = "default",
                 parent: QObject | None = None):
        super().__init__(parent)
        # where books joined from parts are written while in the list (never beside his files):
        # %LOCALAPPDATA%\\SplitPlus\\joined for the real app; a throwaway folder for tests and demo
        real = settings_path == "default" and not demo
        self._real_app = real            # the welcome card shows only in the real app, never in tests
        self.preview = False             # "Split+ Preview": the code itself, so nothing to update
        self.new_screens = real          # F12 and a button change to the new screens and back (2.20; the Preview starts on them)
        if joined_dir is None:
            import tempfile
            joined_dir = (appinfo.data_dir() / "joined") if real else tempfile.mkdtemp(prefix="splitplus-joined-")
        self._joined_dir = Path(joined_dir)
        # what the part search read, kept for next time (library/readpages.py): the real app only
        if kept_pages_dir == "default":
            kept_pages_dir = appinfo.cache_dir() / "pages" if real else None
        self._kept_pages = KeptPages(kept_pages_dir) if kept_pages_dir else None
        self._join_suggest: list[str] = []          # parts suggested for joining (the bar above the plan)
        self._join_dismissed: set[frozenset] = set()
        self._saving_joined = False                 # "Save joined book" is copying
        # opens a folder in Explorer; tests pass a stand-in so no window appears
        self._open_folder = folder_opener or (lambda p: QDesktopServices.openUrl(QUrl.fromLocalFile(p)))
        # opens a web page in the browser (Report a problem); tests pass a stand-in
        self._open_url = url_opener or (lambda u: QDesktopServices.openUrl(QUrl(u)))
        self._existing_choice = ""       # one-shot answer to "already split here" (keep / replace)
        # where the per-book corrections go (None = %LOCALAPPDATA%\\SplitPlus\\corrections); demo writes none
        self._corrections_dir: Path | None = None
        self._batch: list[int] = []      # uids still to export in "Export all ready books"
        self._batch_done: list[str] = []
        self._batch_failed: list[str] = []
        self._batch_skipped: list[str] = []
        self._batch_notes: list[tuple[str, str]] = []     # (book, what its export had to say)
        self._batch_running = False      # "Export all ready books" is under way (its summary is due)
        self._undo: dict[int, list[tuple]] = {}    # per book uid: (sections, suggestions, sel, what) before each edit
        self._redo: dict[int, list[tuple]] = {}    # per book uid: (step, taken, dismissed) of each edit undone
        self._redo_aside: tuple | None = None      # (uid, steps) the edit being made cleared: back if it is refused
        self._export_parts = False       # ... and whether it writes the parts as files
        self._export_picked = False      # ... or only the parts he picked
        self._join_note = ""             # what the last join warned of, until another edit
        self._line_moved: object = None  # the part line this edit moves (or the chapter whose lines): line_moved
        self._said = ""                  # the last notice of this turn of the window: _say_left_out adds to it
        self._shut = False
        self._say_timer = QTimer(self)
        self._say_timer.setSingleShot(True)
        self._say_timer.setInterval(0)
        self._say_timer.timeout.connect(self._say_left_out)
        self.message.connect(self._heard)
        self._chapters_only = False      # "Export chapters" was pressed: no part files, not even of lines he drew
        self._export_note = ""            # said after the export (it went to a new folder, and why)
        self._export_edits = 0           # the book's state (bookstate) when the running export took its copy
        self._add_batches = 0            # books added together share a number (BookEntry.batch)
        self._screen_batches: set[int] = set()     # batches whose chapter file has taken the screen
        self._screen_busy = False      # the window: a dialog is open, or he is typing (setScreenBusy)
        self._entries: list[BookEntry] = list(entries or [])
        self._demo = demo
        self._history_waits = False     # held by another program: read again until it can be
        self._lib = library             # None: the real history, opened when first needed (not in demo)
        if analyzer is None:
            analyzer, real = get_analyzer()
        else:
            real = True
        self._analyze = analyzer
        self.real_engine = real
        self._inspect = inspector or _default_inspector
        self._find_parts = part_finder or _default_part_finder
        if settings_path == "default":
            settings_path = None if demo else appinfo.data_dir() / "settings.json"
        self._settings_path = Path(settings_path) if settings_path else None
        self.settings = Settings.load(self._settings_path)
        if self.settings.reset_reason:      # a damaged settings file was set aside: say so once (F5)
            QTimer.singleShot(2000, lambda: self.message.emit(self.settings.reset_reason))
        self._settings_unsaved = self._settings_waits = False
        if self.settings.unread:            # held by another program: his come back when they can be read
            self._settings_waits = True
            QTimer.singleShot(self.HISTORY_SAY_MS, self._settings_held)
        self._book = -1
        self._sel = -1
        self._fix = -1                   # selected row of Fixed for you
        self._need = -1                  # selected row of Needs you
        self._page = 0                   # the page the Pages tab acts on (0 = none)
        self._bridge = Bridge(self)
        self.stateChanged.connect(self.ticksChanged)
        self.stateChanged.connect(self.progressChanged)     # another book, another state: its progress too
        self.exportChanged.connect(self.exportProgressed)
        self._intake = Lane("intake")
        self._analyse_lane = Lane("analyse")
        self._quality_lane = Lane("quality")
        # turned pages read again for their parts: not behind the page checks (minutes on a scan)
        self._turn_lane = Lane("turned-parts")
        # the part search too: a search asked again after a moved start must not wait behind
        # the whole page check (audit 2.9 B6)
        self._parts_lane = Lane("parts")
        self._export_lane = Lane("export")
        # the open books, kept for next time (keepopen.py); None in tests, demo and tools
        self._keep_lane = Lane("open-books")
        self._again_told: list[tuple] = []       # open books asked for their parts again (lookagain.words)
        self._keep = KeepOpen(self, open_books_dir) if open_books_dir else None
        if self._keep:
            self.stateChanged.connect(self._keep.soon)
            self.ticksChanged.connect(self._keep.soon)
        # export state (one export at a time, any book)
        self._export_uid = 0
        self._export_progress = 0.0
        self._export_stage = ""
        self._export_cancel = threading.Event()
        self._last_export_dir = ""
        # update state
        self._update_found = None        # update.CheckResult with a newer version
        self._update_state = ""          # "" / "available" / "downloading" / "installing"
        self._update_progress = 0.0
        self._update_status = ""         # one line for the settings drawer
        self._update_job = None
        self.provider: PageProvider | None = None

        self._books = DictListModel(["entryIndex", "name", "title", "group", "pagesText", "state",
                                     "stateText", "progress", "badge"], self)
        self._sections = DictListModel(
            ["index", "title", "subtitle", "rangeText", "countText", "certainty", "thumb", "included",
             "subCount", "subsections", "partHeader", "looked"], self)
        self._needs = DictListModel(["needIndex", "kind", "itemIndex", "sectionIndex", "page", "title", "why",
                                     "rangeText", "actionText", "turn"], self)
        # the same questions as cards, look-alikes together (splitplus/ui/needs.py)
        self._cards = {k: DictListModel(["needIndex", "key", "page", "name", "short", "why", "turn", "other",
                                         "startY", "canNo", "canYes"], self) for k in needwords.GROUPS}
        self._need_words: dict[str, dict[str, Any]] = {}
        self._fixes = DictListModel(["fixIndex", "page", "kind", "rotate", "label", "reason", "applied"], self)
        # the warnings he says are fine (pagesfine.py): a folder beside the open books, never in them
        self._fine = PagesFine(Path(open_books_dir).with_name(Path(open_books_dir).name + "-fine") if open_books_dir else None)
        self._fine_rows: list[dict[str, Any]] = []       # rows as the list's own, but not in it and not counted
        self._rescan = DictListModel(["row", "page", "printed", "why", "where", "kind", "fixText", "done"], self)
        # "All pages" (2.4): one row per page of the book, for the grid where he turns pages
        self._grid = DictListModel(["page", "turn", "leftOut", "mark", "markText", "picked", "start", "startMid"], self)
        self._picked: set[int] = set()   # pages picked in the grid (click / Shift / Ctrl)
        self._anchor = 0                 # the page a Shift+click range runs from
        self.folderScanVm = FolderScan(self)
        self.historyVm = History(self)
        # "By chapter"; chapter_maps_path None = %LOCALAPPDATA%\SplitPlus\chapter_maps.json (demo saves none)
        self.chaptersVm = ChapterFolders(self, chapter_maps_path, demo=demo)
        self.joinVm = JoinParts(self)
        self.joinSetsVm = JoinSets(self)      # 2.7: several sets joined in one run
        self.partsVm = Review(self)           # Review: every chapter, its questions and its parts (2.4, 2.9)
        self.partRowsVm = PartRows(self)      # a part picked in the chapter list (24 Dec 2026)
        self.chapterTableVm = ChapterTable(self)   # every chapter's first page, typed in one table
        self.chapterStartVm = ChapterStart(self)   # All pages: "A chapter starts here" (25 Dec 2026)
        self.partsPlanVm = PartsPlan(self)         # each kind of part named once for the whole book (18 Dec 2026)
        self._existing: dict | None = None         # the facts of the last "already there" question (_existing_facts)
        self._last_result: tuple | None = None     # (uid, result, note, with parts) of the last export that ended
        self.workVm = WorkScreen(self)             # the new working screen, in the Preview only (28 Dec 2026)
        self.workHomeVm = HomeScreen(self)         # no book in front, a folder, a book being read
        self.workPagesVm = PagesWork(self)         # All pages, Bad pages
        self.settingsVm = OutputSettings(self)     # ... what its settings page needs beyond these
        self.takeNameVm = TakeName(self)           # a name taken from the page
        self.exportVm = ExportCheck(self)          # its export check; after workVm, which it reads
        self.workTableVm = WorkTable(self)         # ... its table of the whole book (Tab)
        self.workKindsVm = WorkKinds(self)         # ... each kind of part once, with all its pages
        self.partsTableVm = PartsTable(self)       # ... and every part of the book in one table (W)
        if real:   # working copies left by an earlier session (closed or crashed) are not needed
            base = self._joined_dir
            queued = time.time()
            keep = [r["path"] for r in self._keep.rows] if self._keep else []     # open last time: needed again
            self._intake.submit(lambda: self._clear_joined(base, keep, queued))
        if self._entries:
            self._book = 0
        self._refresh_plan()
        self.historyVm.refresh()
        if check_updates and not demo:
            self.checkForUpdates(quiet=True)

    # ---- models ------------------------------------------------------
    books = Property(QObject, lambda s: s._books, constant=True)
    sections = Property(QObject, lambda s: s._sections, constant=True)
    needs = Property(QObject, lambda s: s._needs, constant=True)
    needGroups = Property("QVariantList", lambda s: list(needwords.GROUPS), constant=True)

    @Slot(str, result=QObject)
    def needCards(self, group: str) -> DictListModel | None:
        return self._cards.get(group)
    fixes = Property(QObject, lambda s: s._fixes, constant=True)
    rescan = Property(QObject, lambda s: s._rescan, constant=True)
    allPages = Property(QObject, lambda s: s._grid, constant=True)
    folderScan = Property(QObject, lambda s: s.folderScanVm, constant=True)
    history = Property(QObject, lambda s: s.historyVm, constant=True)
    byChapter = Property(QObject, lambda s: s.chaptersVm, constant=True)
    joinParts = Property(QObject, lambda s: s.joinVm, constant=True)
    joinSets = Property(QObject, lambda s: s.joinSetsVm, constant=True)
    partsEditor = Property(QObject, lambda s: s.partsVm, constant=True)
    partView = Property(QObject, lambda s: s.partRowsVm, constant=True)
    chapterTable = Property(QObject, lambda s: s.chapterTableVm, constant=True)
    partsPlan = Property(QObject, lambda s: s.partsPlanVm, constant=True)
    chapterStart = Property(QObject, lambda s: s.chapterStartVm, constant=True)
    work = Property(QObject, lambda s: s.workVm, constant=True)
    takeName = Property(QObject, lambda s: s.takeNameVm, constant=True)
    workHome = Property(QObject, lambda s: s.workHomeVm, constant=True)
    workPages = Property(QObject, lambda s: s.workPagesVm, constant=True)
    exportCheck = Property(QObject, lambda s: s.exportVm, constant=True)
    outputSettings = Property(QObject, lambda s: s.settingsVm, constant=True)
    workTable = Property(QObject, lambda s: s.workTableVm, constant=True)
    workKinds = Property(QObject, lambda s: s.workKindsVm, constant=True)
    partsTable = Property(QObject, lambda s: s.partsTableVm, constant=True)

    def library(self) -> Library | None:
        """The split history (None in demo mode unless one was given)."""
        if self._lib is None and not self._demo:
            try:
                self._lib = default_library()
            except Exception:  # noqa: BLE001  a broken history must not stop the window
                log.exception("split history could not be opened")
                return None
        if self._lib is not None and self._lib.busy and not self._history_waits:
            self._history_waits = True
            self._post(lambda: QTimer.singleShot(self.HISTORY_SAY_MS, self._history_held))
        return self._lib

    HISTORY_SAY_MS = 2000          # opened at start-up: said once the window is there to show it
    HISTORY_AGAIN_MS = 3000

    def _history_held(self) -> None:
        """Another program holds the history file (a virus scan, a backup): say so once and go on
        trying; what is exported meanwhile is kept beside it (review of 2.14, point 19). A hold
        that is over by now is not worth a word."""
        if self._shut:
            return
        if self._lib.busy and not self._lib.catch_up():
            self.message.emit("Your split history could not be read just now: another program is using it. "
                              "Nothing is lost, and it comes back by itself. Until then Split+ cannot tell "
                              "which books were split before.")
        self._history_again()

    def _history_again(self) -> None:
        if self._shut:
            return
        if self._lib.busy and not self._lib.catch_up():
            QTimer.singleShot(self.HISTORY_AGAIN_MS, self._history_again)
            return
        self._history_waits = False
        self.historyVm.refresh()

    def listed_paths(self) -> list[str]:
        return [e.plan.pdf_path for e in self._entries]

    # ---- helpers -----------------------------------------------------
    def _entry(self) -> BookEntry | None:
        return self._entries[self._book] if 0 <= self._book < len(self._entries) else None

    def _section(self) -> Section | None:
        e = self._entry()
        if not e or not e.has_plan:
            return None
        return e.plan.sections[self._sel] if 0 <= self._sel < len(e.plan.sections) else None

    def _alive(self, e: BookEntry, gen: int) -> bool:
        return any(x is e for x in self._entries) and e.generation == gen

    def entry_by_uid(self, uid: int) -> BookEntry | None:
        return next((e for e in self._entries if e.uid == uid), None)

    def is_busy(self) -> bool:
        """Any analysis, page check, export or chapter copy/join running or waiting (the updater asks this)."""
        return (bool(self._export_uid) or self.chaptersVm.busy or self.joinVm.busy or self.joinSetsVm.busy
                or self._saving_joined
                or any(e.running for e in list(self._entries)))

    def _book_row(self, e: BookEntry) -> dict[str, Any]:
        pages = (f"{e.plan.page_count} pages" if e.plan.page_count
                 else "" if e.state in (BookState.FAILED, BookState.CANCELLED) else "Opening…")
        if e.whole_file and pages:
            pages = f"{pages} · chapter file"
        if e.repaired and pages:      # audit #11: never silent
            pages = f"{pages} · damaged file, repaired"
        if (e.plan.unread or e.plan.parts_unread) and pages:
            k = len({*e.plan.unread, *e.plan.parts_unread})
            pages = f"{pages} · {k} page{'s' if k > 1 else ''} not read"
        if e.join is not None:
            pages = f"{pages} · joined from {len(e.join.parts)} parts" if pages else f"Joined from {len(e.join.parts)} parts"
        if e.uid == self._export_uid:
            state, text, prog = "exporting", (self._export_stage if self._export_stage == "Stopping…" else
                                              f"Exporting {round(self._export_progress * 100)}%"), self._export_progress
        elif e.state == BookState.QUEUED:
            state, text, prog = "analysing", "Waiting", 0.0
        elif e.state == BookState.ANALYSING:
            state, text, prog = "analysing", f"Finding chapters {round(e.progress * 100)}%", e.progress
        elif e.state == BookState.CANCELLED:
            state, text, prog = "stopped", "Stopped", 0.0
        elif e.state == BookState.FAILED:
            state, text, prog = "failed", "Could not finish", 0.0
        elif e.state == BookState.HELD:
            state, text, prog = "held", "Already split?" if getattr(e.duplicate, "is_split_before", False) \
                else "Duplicate?", 0.0
        elif e.parts_running:
            state, text, prog = "checking", "Finding the parts", 0.0
        elif e.quality_running:
            state, text, prog = "checking", f"Checking pages {round(e.quality_progress * 100)}%", e.quality_progress
        elif e.needs_count():
            state, text, prog = "needs", _plural(e.needs_count(), "question"), 1.0
        elif e.turns_checking:        # pages turned just now are being read again (audit 2.16, 18)
            state, text, prog = "checking", "Checking pages…", 0.0
        elif e.exported_to and not e.unexported:      # changed since: not "Exported" (audit 2.9 B9)
            state, text, prog = "exported", "Exported", 1.0
        elif e.exported_to:           # it can be exported again, and its files are of the book as it was
            state, text, prog = "done", "Changed since export", 1.0
        elif not e.whole_file and (e.parts_failed or not (e.quality_done or self._demo)):
            # the page checks or the part search could not run to their end (said when it happened)
            state, text, prog = "done", "Not fully checked", 1.0
        else:
            state, text, prog = "done", "Ready to export", 1.0
        badge = str(e.needs_count()) if state == "needs" else ""
        return {"name": e.name, "title": book_short(e.name), "group": book_group(e.name), "pagesText": pages,
                "state": state, "stateText": text, "progress": prog, "badge": badge}

    def _refresh_books(self) -> None:
        """Grouped by class and type (his COC names), in COC order; other books last."""
        def key(i: int) -> tuple:
            k = group_order(self._entries[i].name)
            return (k[0], k[1:] if k[0] == 0 else (), i)
        order = sorted(range(len(self._entries)), key=key)
        rows = []
        for i in order:
            row = self._book_row(self._entries[i])
            row["entryIndex"] = i
            rows.append(row)
        self._books.set_rows(rows)

    def _checked_lines(self) -> list[dict[str, str]]:
        e = self._entry()
        if not e or not e.has_plan or not e.quality_done or e.whole_file:
            return []
        from splitplus.quality.summary import checked
        his = (TURNED_BY_YOU, LEFT_OUT_BY_YOU)
        return checked(e.report, [f for f in e.plan.fixes if f.reason not in his], len(e.page_doubts))

    def _checked_text(self) -> str:
        e = self._entry()
        n = len(e.report.pages) if e and e.quality_done and e.report is not None and not e.whole_file else 0
        return f"{_plural(n, 'page')} checked" if n else ""

    @staticmethod
    def _need_y(secs: list[Section], r: dict[str, Any], key: str) -> float:
        """How far down its page the chapter or part in question starts (0 = at the top)."""
        if key == "start":
            return float(secs[r["sectionIndex"]].start_y or 0.0)
        if key == "part":
            return float(secs[r["sectionIndex"]].subsections[r["itemIndex"]].start_y or 0.0)
        return 0.0

    def _group_needs(self, e: BookEntry | None, needs: list[dict[str, Any]]) -> None:
        """The Needs you rows as groups of cards: one question for all that look alike."""
        groups: dict[str, list[dict[str, Any]]] = {k: [] for k in needwords.GROUPS}
        problems = len(e.plan_problems()) if needs and e else 0
        secs = e.plan.sections if needs and e else []
        for r in needs:
            i = r["sectionIndex"]
            key = needwords.group_of(r, r["needIndex"] < problems)
            name = r["title"].removeprefix("Possible start: ")
            before = secs[i - 1] if 0 < i < len(secs) else None
            groups[key].append({
                "needIndex": r["needIndex"], "key": f"{r['kind']}|{r['page']}|{r['title']}|{r['why']}",
                "page": r["page"], "name": name, "short": needwords.short_why(r["why"]), "why": r["why"],
                "turn": r["turn"], "startY": self._need_y(secs, r, key), "canYes": key in ("start", "part") or bool(r["actionText"]),
                "other": needwords.other_page(r["why"], r["page"]) if key == "start" else 0,
                # "No" on a start joins it to the one before: not for the first, nor for a pair
                "canNo": key != "problem" and (key != "start" or (
                    before is not None and before.paired_with is None and secs[i].paired_with is None
                    and _touch(before, secs[i])))})
        noun = "paper" if e and e.has_plan and e.plan.mode == BookMode.SAMPLE_PAPERS else "chapter"
        self._need_words = {k: {**needwords.words(k, len(v), noun), "count": len(v)} for k, v in groups.items()}
        for k, rows in groups.items():
            self._cards[k].update_rows(rows, "key")

    def _rescan_rows(self, e: BookEntry, fine: bool = False) -> list[dict[str, Any]]:
        """Pages to scan again, from the page checks' report: PDF page, printed number, problem. Those he said are fine
        are not among them (fine: only those). "row" is the line's place in the report, whatever is left away."""
        rows = []
        for i, it in enumerate(getattr(e.report, "rescan", None) or []):
            where = e.join.label(int(it.page)) if e.join is not None else ""   # "Part 2, page 14"
            action, done = pagefix.row_state(e.plan, it) if e.has_plan else ("", "")
            if (not done and e.has_plan and self._fine.is_fine(e, it)) != fine:
                continue
            rows.append({"row": i, "page": int(it.page), "printed": str(it.printed or ""), "why": str(it.problem),
                         "where": where, "kind": str(getattr(it, "kind", "scan") or "scan"),
                         "fixText": action, "done": done})
        return rows

    def _refresh_plan(self) -> None:
        ask = bool(self.settings.subsection_files)
        for x in self._entries:           # part guesses are questions only when parts are files
            if x.has_plan:
                partnames.one_file_everywhere(x.plan.sections)
            x.ask_parts = ask or self._parts_chosen(x)
        e = self._entry()
        for x in self._entries:           # (the book in front: below, once his lines have taken over)
            if x is not e:
                self._keep_left_out(x)
                self._look_at_moves(x)
                bookstate.check(x)
        sections, needs, fixes, rescan, looked = [], [], [], [], []
        if e and e.has_plan:
            self._check_turned_parts(e)    # a page turned since its parts were looked for
            plan = e.plan
            for s in partnames.chapters_of(plan.sections):
                partnames.give_way(s)      # a guess beside a line he just placed, or in a book kept open by 2.14 or before
            self._keep_left_out(e, self._line_moved)
            self._line_moved = None
            self._look_at_moves(e)
            bookstate.check(e)
            has_parts = any(getattr(x, "part", "") for x in plan.sections)
            last_part = ""
            for i, s in enumerate(plan.sections):
                part = (getattr(s, "part", "") or "") if has_parts else ""
                head = ""
                if has_parts and part != last_part:
                    head = part or "Other pages"
                last_part = part
                if s.kind == SectionKind.FRONT_MATTER:
                    sub = "Front matter"
                elif s.kind == SectionKind.CHAPTER:
                    sub = f"Chapter {s.number}" if s.number else "Chapter"
                elif s.paired_with is not None and 0 <= s.paired_with < len(plan.sections):
                    other = plan.sections[s.paired_with]
                    verb = "Marking scheme" if s.kind == SectionKind.SAMPLE_PAPER else "Paper"
                    sub = f"{verb}: {_range(other.start_page, other.end_page)}"
                else:
                    sub = s.kind.value.replace("_", " ").capitalize()
                if s.source == learned.SOURCE:
                    sub += " · learned"
                shared = self._shared_pages(plan, i)
                if shared:   # audit #10: counts do not add up without this
                    sub += " · " + ", ".join(f"p. {p}" for p in shared) + " shared, cut mid-page"
                if not s.included:
                    sub += " · not exported"
                if s.kind == SectionKind.CHAPTER and s.whole:
                    sub += " · kept whole"
                subs = rows_of(s, e.whole_file, self._whole_pages(e))
                out = sum(1 for r in subs if r["leftOut"])
                if out and s.included:
                    sub += f" · {_plural(out, 'part')} left out"
                sections.append({"index": i, "title": s.title, "subtitle": sub,
                                 "rangeText": _range(s.start_page, s.end_page),
                                 "countText": _plural(s.page_count, "page"),
                                 "certainty": s.certainty.value, "thumb": s.start_page,
                                 "included": s.included, "subCount": len(subs), "subsections": subs,
                                 "partHeader": head, "looked": chapterticks.looked(e, s)})
            for problem in e.plan_problems():     # blocks export: first in the list
                needs.append(self._problem_row(plan, problem, len(needs)))
            for i, s in enumerate(plan.sections):
                if s.included and s.certainty == Certainty.CHECK:
                    needs.append({"needIndex": len(needs), "kind": "section", "itemIndex": i, "sectionIndex": i,
                                  "page": s.start_page, "title": s.title, "why": s.why,
                                  "rangeText": _range(s.start_page, s.end_page), "actionText": "", "turn": 0})
            for k, g in enumerate(getattr(plan, "suggestions", [])):
                # a contents entry / bookmark with no start: Accept makes it one, Dismiss drops it
                needs.append({"needIndex": len(needs), "kind": "suggestion", "itemIndex": k,
                              "sectionIndex": self._section_of(plan, g.page) if g.page else -1,
                              "page": g.page or 0, "title": f"Possible start: {g.title}" if g.title else "Possible start",
                              "why": g.why, "rangeText": f"p. {g.page}" if g.page else "page not found",
                              "actionText": "Make it a start" if g.page else "", "turn": 0})
            for si, s in enumerate(plan.sections):
                if not s.included or not e.ask_parts or s.whole:
                    continue
                for k, sub in enumerate(s.subsections):
                    if sub.certainty == Certainty.CHECK and not sub.left_out:
                        label = sub.title or SUB_KIND_LABEL.get(sub.kind, "Part")
                        needs.append({"needIndex": len(needs), "kind": "part", "itemIndex": k, "sectionIndex": si,
                                      "page": sub.start_page, "title": f"{label} in {s.title}" if s.title else label,
                                      "why": self._part_why(sub), "rangeText": f"from p. {sub.start_page}",
                                      "actionText": "Looks right", "turn": 0})
            for i, d in enumerate(e.page_doubts):
                sec = self._section_of(plan, d.page)
                where = f"in {plan.sections[sec].title}" if sec >= 0 and plan.sections[sec].title else ""
                action = SUGGEST_LABEL.get(d.suggested.kind, "") if d.suggested else ""
                turn = (d.suggested.rotate_degrees if d.suggested and d.suggested.kind == FixKind.ROTATE else 0)
                needs.append({"needIndex": len(needs), "kind": "page", "itemIndex": i, "sectionIndex": sec,
                              "page": d.page, "title": f"Page {d.page}", "why": d.why, "rangeText": where,
                              "actionText": action, "turn": turn})
            for i, f in enumerate(plan.fixes):
                fixes.append({"fixIndex": i, "page": f.page, "kind": f.kind.value,
                              "rotate": f.rotate_degrees if f.kind == FixKind.ROTATE else 0,
                              "label": self._fix_label(f), "reason": f.reason, "applied": f.applied})
            rescan, looked = self._rescan_rows(e), self._rescan_rows(e, fine=True)
        self._picked = {p for p in self._picked if e and e.has_plan and 1 <= p <= e.plan.page_count}
        self._grid.set_rows(self._grid_rows(e) if e and e.has_plan else [])
        self._sections.set_rows(sections)
        self._needs.set_rows(needs)
        self._group_needs(e, needs)
        self._fixes.set_rows(fixes)
        self._rescan.set_rows(rescan)
        self._fine_rows = looked
        if self._fix >= len(fixes):
            self._fix = -1
        if self._need >= len(needs):
            self._need = len(needs) - 1 if needs else -1
        self._refresh_books()
        self.stateChanged.emit()
        self.pageSelectionChanged.emit()

    # ---- "All pages" (2.4): every page small, the odd ones marked ----------
    MAYBE_TURN = 0.20     # a turn guess this sure is worth a glance (no upright page measured above 0.12)
    SIDEWAYS_AXIS = 0.80  # the lines run up the page (decide.py asks him from here too)

    def _page_marks(self, e: BookEntry) -> dict[int, tuple[str, str]]:
        """Page -> (mark, words) for pages worth a glance in the grid. Marks only:
        nothing here turns a page. "doubt": the page checks asked him (Needs you);
        "auto" / "mine": a turn is in force; "maybe": the picture looks sideways or
        upside down, too unsure to ask; "wide": a landscape page in a portrait book."""
        out: dict[int, tuple[str, str]] = {}
        turns = self._turn_map()
        report = e.report if e.quality_done else None
        metrics = list(getattr(report, "pages", None) or [])
        portrait = sum(1 for m in metrics if m.height_pt >= m.width_pt > 0)
        mostly_portrait = portrait * 2 > len(metrics)
        for m in metrics:
            if str(m.page) in turns or m.error:
                continue
            rot, conf = m.image_rotation, m.image_rotation_conf
            if rot == 180 and conf >= self.MAYBE_TURN:
                out[m.page] = ("maybe", "Upside down?")
            elif rot in (90, 270) and conf >= self.MAYBE_TURN:
                # image_rotation is the clockwise turn that would make it upright
                out[m.page] = ("maybe", "Sideways? Turn right" if rot == 90 else "Sideways? Turn left")
            elif m.extra.get("sideways_axis_conf", 0.0) >= self.SIDEWAYS_AXIS:
                out[m.page] = ("maybe", "Sideways?")     # lines run up the page; which way is not known
            elif mostly_portrait and m.width_pt > m.height_pt * 1.05:
                out[m.page] = ("wide", "Wide page")
        mine = {f.page for f in e.plan.fixes if f.kind == FixKind.ROTATE and f.applied and f.reason == TURNED_BY_YOU}
        for k, deg in turns.items():
            p = int(k)
            out[p] = ("mine", f"Turned {deg}° by you") if p in mine else ("auto", f"Turned {deg}° for you")
        for d in e.page_doubts:
            turn = d.suggested is not None and d.suggested.kind == FixKind.ROTATE
            why = d.why.lower()
            if turn or "sideways" in why or "way up" in why:
                deg = d.suggested.rotate_degrees % 360 if turn else 0
                text = {90: "Turn right? Question", 270: "Turn left? Question",
                        180: "Upside down? Question"}.get(deg) or \
                    ("Sideways? Question" if "sideways" in why else "Which way up? Question")
                out[d.page] = ("doubt", text)
        return out

    # what "Pick marked" picks and counts: pages that look turned the wrong way. Not "Wide page":
    # a landscape table is usually right as it is, and one Turn right would turn it wrongly.
    PICKABLE = ("doubt", "maybe")

    def _grid_rows(self, e: BookEntry) -> list[dict[str, Any]]:
        plan = e.plan
        turns = self._turn_map()
        left = {f.page for f in plan.fixes if f.kind == FixKind.DROP_BLANK and f.applied}
        marks = {**self._page_marks(e), **pagefix.marks(plan)}
        starts: dict[int, str] = {}
        for s in plan.sections:
            starts.setdefault(s.start_page, s.title or (f"Chapter {s.number}" if s.number else s.kind.value.replace("_", " ").capitalize()))
        mid = {s.start_page for s in plan.sections if s.start_y > 0} - {
            s.start_page for s in plan.sections if s.start_y <= 0}       # begins part-way down
        rows = []
        for p in range(1, plan.page_count + 1):
            mark, text = marks.get(p, ("", ""))
            rows.append({"page": p, "turn": turns.get(str(p), 0), "leftOut": p in left, "mark": mark,
                         "markText": text, "picked": p in self._picked, "start": starts.get(p, ""),
                         "startMid": p in mid})
        return rows

    def _refresh_grid(self) -> None:
        """Only the picked pages changed: update the rows in place (pictures are not reloaded)."""
        e = self._entry()
        if e and e.has_plan:
            self._grid.set_rows([dict(r, picked=r["page"] in self._picked) for r in self._grid.rows])
        self.pickedChanged.emit()

    def _picked_pages(self) -> list[int]:
        return sorted(self._picked)

    pickedPages = Property("QVariantList", lambda s: s._picked_pages(), notify=pickedChanged)
    pickedCount = Property(int, lambda s: len(s._picked), notify=pickedChanged)
    markedCount = Property(int, lambda s: sum(1 for r in s._grid.rows if r["mark"] in s.PICKABLE),
                           notify=stateChanged)

    @Slot(int, bool, bool)
    def pickPage(self, page: int, shift: bool = False, ctrl: bool = False) -> None:
        """A click on a page in the grid: alone it picks only that page; Ctrl adds or removes
        it; Shift picks the run from the last clicked page (Ctrl+Shift adds the run)."""
        e = self._entry()
        if not e or not e.has_plan or not 1 <= page <= e.plan.page_count:
            return
        if shift and self._anchor:
            a, b = sorted((self._anchor, page))
            run = set(range(a, b + 1))
            self._picked = (self._picked | run) if ctrl else run
        elif ctrl:
            self._picked ^= {page}
            self._anchor = page
        else:
            self._picked = {page}
            self._anchor = page
        self._page = page
        self.pageSelectionChanged.emit()
        self._refresh_grid()

    @Slot()
    def pickAllPages(self) -> None:
        e = self._entry()
        if e and e.has_plan:
            self._picked = set(range(1, e.plan.page_count + 1))
            self._refresh_grid()

    @Slot()
    def pickNoPages(self) -> None:
        self._picked = set()
        self._anchor = 0
        self._refresh_grid()

    @Slot()
    def pickMarkedPages(self) -> None:
        """Pick the pages marked sideways / upside down (not those already turned, and not the
        wide pages: those are usually tables printed across the page, right as they are)."""
        self._picked = {r["page"] for r in self._grid.rows if r["mark"] in self.PICKABLE}
        self._refresh_grid()

    @Slot(int)
    def turnPicked(self, degrees: int) -> None:
        """Turn every picked page clockwise by 90 / 180 / 270 (added to the turn each has).
        One step for Undo, however many pages. With none picked: the current page."""
        pages = self._picked_pages() or ([self._page] if self._page else [])
        self._turn_pages(pages, degrees)

    @staticmethod
    def _problem_row(plan: BookPlan, problem: str, at: int) -> dict[str, Any]:
        """A Needs you row for something that blocks export, e.g. pages in no section.
        It opens the section at (or just after) the trouble, where moving its first or
        last page puts it right."""
        m = re.search(r"pages? (\d+)", problem)
        page = int(m.group(1)) if m else 1
        last = len(plan.sections) - 1
        sec = next((k for k, x in enumerate(plan.sections) if x.end_page >= page), last)
        gap = "in no section" in problem
        why = problem[0].upper() + problem[1:] + (
            ". Move a chapter's first or last page to take them in; export waits until then." if gap
            else ". Export waits until this is put right.")
        return {"needIndex": at, "kind": "section", "itemIndex": sec, "sectionIndex": sec, "page": page,
                "title": "Pages in no file" if gap else "The plan has a problem", "why": why,
                "rangeText": "", "actionText": "", "turn": 0}

    @staticmethod
    def _part_why(sub) -> str:
        text = (sub.why or "").strip().rstrip(".")
        base = "Split+ is not sure a new part starts here"
        return f"{base}: {text}." if text else base + "."

    @staticmethod
    def _fix_label(f: PageFix) -> str:
        if f.kind == FixKind.DROP_BLANK and f.reason == LEFT_OUT_BY_YOU:
            return f"Left out page {f.page}"
        label = FIX_LABEL[f.kind].format(p=f.page)
        if f.kind == FixKind.ROTATE:
            label += f" by {f.rotate_degrees}°"
        return label

    @staticmethod
    def _section_of(plan: BookPlan, page: int) -> int:
        for i, s in enumerate(plan.sections):
            if s.start_page <= page <= s.end_page:
                return i
        return -1

    # ---- state for QML ----------------------------------------------
    def _p(fn, t, sig=stateChanged):  # noqa: N805  declares a read-only notifying property
        return Property(t, fn, notify=sig)

    hasBooks = _p(lambda s: bool(s._entries), bool)
    hasBook = _p(lambda s: s._entry() is not None, bool)
    selectedBook = _p(lambda s: s._book, int)
    analysing = _p(lambda s: bool(s._entry() and s._entry().state in (BookState.QUEUED, BookState.ANALYSING)), bool)
    hasPlan = _p(lambda s: bool(s._entry() and s._entry().has_plan), bool)
    # every page picture shows the page as it will be exported: {"<page>": degrees} of the turns
    # in force (the app's and his). 2.4: the pictures used to ignore turns, so a turn he made
    # looked like nothing and was pressed again (turns add up), and a page the app had already
    # turned still looked sideways, so his turn went on top of it.
    pageTurns = _p(lambda s: s._turn_map(), "QVariantMap")
    # pages the export cleans (straightens): {"<page>": true}; the parts editor shows them cleaned
    pageCleans = _p(lambda s: s._clean_map(), "QVariantMap")
    # pages shown from his rescan (2.10): {"<page>": "<file name>"}; the picture's address
    # changes with it, so Qt does not show the old page from its cache
    pageSources = _p(lambda s: s._source_map(), "QVariantMap")
    # pages he straightened by hand (2.10): {"<page>": degrees anticlockwise}; the pictures show them so
    pageTilts = _p(lambda s: s._tilt_map(), "QVariantMap")
    bookState = _p(lambda s: s._entry().state.value if s._entry() else "", str)
    bookMessage = _p(lambda s: s._book_message(), str)
    progress = _p(lambda s: s._entry().progress if s._entry() else 0.0, float, progressChanged)
    stage = _p(lambda s: s._entry().stage if s._entry() else "", str, progressChanged)
    checkingPages = _p(lambda s: bool(s._entry() and s._entry().has_plan and s._entry().quality_running), bool)
    findingParts = _p(lambda s: bool(s._entry() and s._entry().has_plan and s._entry().parts_running), bool)
    # what the page checks looked for and what came of it, one line each (quality/summary.py)
    checkedLines = _p(lambda s: s._checked_lines(), "QVariantList")
    checkedText = _p(lambda s: s._checked_text(), str)
    qualityProgress = _p(lambda s: s._entry().quality_progress if s._entry() else 0.0, float, progressChanged)
    bookName = _p(lambda s: s._entry().name if s._entry() else "", str)
    bookKey = _p(lambda s: s._entry().uid if s._entry() else 0, int)
    needWords = _p(lambda s: dict(s._need_words), "QVariantMap")
    needsCount = _p(lambda s: s._entry().needs_count() if s._entry() else 0, int)
    fixedCount = _p(lambda s: sum(f.applied for f in s._entry().plan.fixes) if s._entry() and s._entry().has_plan else 0, int)
    sectionCount = _p(lambda s: len(s._entry().plan.sections) if s._entry() and s._entry().has_plan else 0, int)
    planSummary = _p(lambda s: s._summary(), str)
    learnedText = _p(lambda s: s._learned_text(), str)
    mismatchText = _p(lambda s: s._mismatch_text(), str)
    problem = _p(lambda s: s._problem(), str)
    exportEnabled = _p(lambda s: s._export_blocker() == "", bool)
    exportLabel = _p(lambda s: s._export_label(), str)
    # the bar over the chapter list (StepBar.qml): 1 Check, 2 Export (two buttons)
    questionsText = _p(lambda s: s._questions_text(), str)
    canMakeParts = _p(lambda s: s._can_make_parts(s._entry()), bool)
    partsChosen = _p(lambda s: s._parts_chosen(s._entry()), bool)        # which export button is the blue one
    exportChaptersText = _p(lambda s: s._export_words(False), str)
    exportPartsText = _p(lambda s: s._export_words(True), str)
    exportPartsTip = _p(lambda s: s._export_parts_tip(), str)
    canExportParts = _p(lambda s: s._can_export_parts(), bool)
    exportedText = _p(lambda s: s._exported_text(), str)
    exportWhyNot = _p(lambda s: s._export_blocker(), str)
    bookExportDone = _p(lambda s: s._book_export_done(), bool)
    modeLabel = _p(lambda s: "Sample papers with marking schemes" if s._entry() and s._entry().plan.mode == BookMode.SAMPLE_PAPERS else "Chapters", str)
    checksFailed = _p(lambda s: checks_note(s, s._entry(), "bad") == NOT_FINISHED and s.hasPlan, bool)     # the page checks could not run to their end
    standIn = _p(lambda s: not s.real_engine and not s._demo, bool)
    bookUid = _p(lambda s: s._entry().uid if s._entry() else 0, int)
    bookShort = _p(lambda s: book_short(s._entry().name) if s._entry() else "", str)
    bookGroup = _p(lambda s: book_group(s._entry().name) if s._entry() else "", str)
    bookHeld = _p(lambda s: bool(s._entry() and s._entry().state == BookState.HELD), bool)
    bookDuplicate = _p(lambda s: s._duplicate_text(), str)
    bookExportedTo = _p(lambda s: s._entry().exported_to if s._entry() else "", str)
    sectionDoubtCount = _p(lambda s: s._entry().section_doubts() if s._entry() else 0, int)
    partDoubtCount = _p(lambda s: s._entry().part_doubts() if s._entry() else 0, int)
    pageDoubtCount = _p(lambda s: len(s._entry().page_doubts) if s._entry() and s._entry().has_plan else 0, int)
    suggestionCount = _p(lambda s: s._entry().suggestion_count() if s._entry() else 0, int)
    fixCount = _p(lambda s: len(s._entry().plan.fixes) if s._entry() and s._entry().has_plan else 0, int)
    rescanCount = _p(lambda s: s._rescan.rowCount(), int)
    pageCount = _p(lambda s: s._entry().plan.page_count if s._entry() and s._entry().has_plan else 0, int)
    exportTarget = _p(lambda s: s._export_target_text(), str)
    joinSuggestion = _p(lambda s: suggestion_text(s._join_suggest) if s._join_suggest else "", str)
    bookJoined = _p(lambda s: bool(s._entry() and s._entry().join is not None), bool)
    bookPartsText = _p(lambda s: s._parts_text(), str)
    # books whose edits (chapters, turns, part lines) have not been exported yet: closing the
    # window asks first, and an update waits (both would lose them without a word)
    unexportedCount = _p(lambda s: s._unexported_count(), int)
    unexportedText = _p(lambda s: s._unexported_text(), str)

    # exported, and nothing changed since: these can all leave the list in one go
    exportedCount = _p(lambda s: len(s._finished()), int)

    savingJoined = _p(lambda s: s._saving_joined, bool)

    def _problem(self) -> str:
        e = self._entry()
        if not e or not e.has_plan:
            return ""
        probs = e.plan.check()
        return ("The plan has a problem: " + probs[0]) if probs else ""

    def _summary(self) -> str:
        e = self._entry()
        if not e or not e.has_plan:
            return ""
        if e.whole_file:
            n, out = self._hand_parts(e), self._parts_out(e)
            return (f"{_plural(n, 'part file')} from {e.plan.page_count} pages"
                    + (f" · {_plural(out, 'part')} left out" if out else "") if n or out
                    else f"A chapter file of {e.plan.page_count} pages: draw where its parts begin")
        n, front_off = self._files_to_write(e)
        return (f"{_plural(n, 'file')} from {e.plan.page_count} pages"
                + (" · the front pages (cover, contents…) are not saved: Output > More" if front_off else ""))

    @staticmethod
    def _shared_pages(plan: BookPlan, i: int) -> list[int]:
        """Pages section i shares with another section (a cut half-way down the page)."""
        s = plan.sections[i]
        out = {p for j, t in enumerate(plan.sections) if j != i
               for p in (s.start_page, s.end_page) if t.start_page <= p <= t.end_page}
        return sorted(out)

    def _questions_text(self) -> str:
        """What the questions are about, for the bar's hover text."""
        e = self._entry()
        if not e or not e.has_plan:
            return ""
        noun = "paper" if e.plan.mode == BookMode.SAMPLE_PAPERS else "chapter"
        out = []
        for n, what in ((len(e.plan_problems()), "thing that stops the export"), (e.section_doubts(), f"{noun} start"),
                        (e.suggestion_count(), f"possible {noun}"), (e.part_doubts(), "part"),
                        (len(e.page_doubts), "page")):
            if n:
                out.append(f"{n} {what}" if n == 1 or what.startswith("thing") else f"{n} {what}s")
        return ", ".join(out)

    # selected section
    def _sel_prop(fn, t, sig=selectedSectionChanged):  # noqa: N805
        return Property(t, fn, notify=sig)

    selectedSection = _sel_prop(lambda s: s._sel if s._section() else -1, int)
    sectionTitle = _sel_prop(lambda s: s._section().title if s._section() else "", str)
    sectionKindText = _sel_prop(lambda s: s._kind_text(), str)
    sectionShort = _sel_prop(lambda s: needwords.short_why(s.sectionWhy), str)     # the same, in a few plain words
    sectionWhy = _sel_prop(lambda s: s._section().why if s._section() and s._section().certainty == Certainty.CHECK else "", str)
    sectionIsCheck = _sel_prop(lambda s: bool(s._section() and s._section().certainty == Certainty.CHECK), bool)
    firstPage = _sel_prop(lambda s: s._section().start_page if s._section() else 0, int)
    lastPage = _sel_prop(lambda s: s._section().end_page if s._section() else 0, int)
    sectionPages = _sel_prop(lambda s: s._section().page_count if s._section() else 0, int)

    sectionIncluded = _sel_prop(lambda s: bool(s._section() and s._section().included), bool)
    sectionNumber = _sel_prop(lambda s: str(s._section().number or "") if s._section() else "", str)
    sectionWhole = _sel_prop(lambda s: bool(s._section() and s._section().whole), bool)
    sectionIsChapter = _sel_prop(lambda s: bool(s._section() and s._section().kind == SectionKind.CHAPTER), bool)
    canJoinBefore = _sel_prop(lambda s: s._sel > 0 and s._section() is not None
                              and s._section().paired_with is None
                              and s._entry().plan.sections[s._sel - 1].paired_with is None
                              and _touch(s._entry().plan.sections[s._sel - 1], s._section()), bool)
    undoText = _p(lambda s: s._undo_text(), str)
    redoText = _p(lambda s: s._redo_text(), str)
    canMerge = _sel_prop(lambda s: s._merge_blocker() == "", bool)
    canSplit = _sel_prop(lambda s: bool(s._section() and s._section().page_count > 1
                                        and s._section().paired_with is None
                                        and not s._entry().whole_file), bool)
    # a chapter file stays one chapter: its start / end / cut / join / leave out are greyed out
    isChapterFile = _p(lambda s: bool(s._entry() and s._entry().whole_file), bool)

    def _kind_text(self) -> str:
        s = self._section()
        if not s:
            return ""
        if s.kind == SectionKind.CHAPTER:
            return f"Chapter {s.number}" if s.number else "Chapter"
        return s.kind.value.replace("_", " ").capitalize()

    # the page, fix and doubt the Pages tab acts on
    def _pg_prop(fn, t, sig=pageSelectionChanged):  # noqa: N805
        return Property(t, fn, notify=sig)

    def _cur_fix(self) -> PageFix | None:
        e = self._entry()
        if e and e.has_plan and 0 <= self._fix < len(e.plan.fixes):
            return e.plan.fixes[self._fix]
        return None

    def _cur_need(self) -> dict[str, Any] | None:
        rows = self._needs.rows
        return rows[self._need] if 0 <= self._need < len(rows) else None

    def _need_part(self, need: dict[str, Any]):
        e = self._entry()
        try:
            return e.plan.sections[need["sectionIndex"]].subsections[need["itemIndex"]]
        except (AttributeError, IndexError):
            return None

    def _turn_map(self) -> dict[str, int]:
        """Page -> clockwise degrees it is turned in the export (only pages that are turned)."""
        e = self._entry()
        if not e or not e.has_plan:
            return {}
        out: dict[str, int] = {}
        for f in e.plan.fixes:
            if f.kind == FixKind.ROTATE and f.applied:
                k = str(f.page)
                out[k] = (out.get(k, 0) + f.rotate_degrees) % 360
        return {k: v for k, v in out.items() if v}

    def _clean_map(self) -> dict[str, bool]:
        """Pages cleaned in the export (straightened, borders whitened): {"<page>": True}."""
        e = self._entry()
        if not e or not e.has_plan:
            return {}
        return {str(f.page): True for f in e.plan.fixes if f.kind == FixKind.CLEAN and f.applied}

    def _doubt_on_page(self) -> int:
        e = self._entry()
        if e and e.has_plan and self._page:
            r = self._cur_need()         # a page may have two questions: the one picked is meant
            if r and r["kind"] == "page" and r["page"] == self._page and 0 <= r["itemIndex"] < len(e.page_doubts):
                return r["itemIndex"]
            for i, d in enumerate(e.page_doubts):
                if d.page == self._page:
                    return i
        return -1

    def _page_fixes(self) -> list[PageFix]:
        e = self._entry()
        return [f for f in e.plan.fixes if f.page == self._page] if e and e.has_plan and self._page else []

    currentPage = _pg_prop(lambda s: s._page if s._entry() and s._entry().has_plan else 0, int)
    selectedFix = _pg_prop(lambda s: s._fix if s._cur_fix() else -1, int)
    fixLabel = _pg_prop(lambda s: s._fix_label(s._cur_fix()) if s._cur_fix() else "", str)
    fixReason = _pg_prop(lambda s: s._cur_fix().reason if s._cur_fix() else "", str)
    fixApplied = _pg_prop(lambda s: bool(s._cur_fix() and s._cur_fix().applied), bool)
    fixKind = _pg_prop(lambda s: s._cur_fix().kind.value if s._cur_fix() else "", str)
    fixRotate = _pg_prop(lambda s: s._cur_fix().rotate_degrees if s._cur_fix() and s._cur_fix().kind == FixKind.ROTATE else 0, int)
    selectedNeed = _pg_prop(lambda s: s._need if s._cur_need() else -1, int)
    needKind = _pg_prop(lambda s: s._cur_need()["kind"] if s._cur_need() else "", str)
    needTitle = _pg_prop(lambda s: s._cur_need()["title"] if s._cur_need() else "", str)
    needWhy = _pg_prop(lambda s: s._cur_need()["why"] if s._cur_need() else "", str)
    needWhere = _pg_prop(lambda s: s._cur_need()["rangeText"] if s._cur_need() else "", str)
    needPage = _pg_prop(lambda s: s._cur_need()["page"] if s._cur_need() else 0, int)
    needAction = _pg_prop(lambda s: s._cur_need()["actionText"] if s._cur_need() else "", str)
    needTurn = _pg_prop(lambda s: s._cur_need()["turn"] if s._cur_need() else 0, int)
    pageDoubt = _pg_prop(lambda s: s._doubt_on_page(), int)
    pageRotation = _pg_prop(lambda s: sum(f.rotate_degrees for f in s._page_fixes()
                                          if f.kind == FixKind.ROTATE and f.applied) % 360, int)
    pageLeftOut = _pg_prop(lambda s: any(f.kind == FixKind.DROP_BLANK and f.applied for f in s._page_fixes()), bool)
    pageHasFixes = _pg_prop(lambda s: bool(s._page_fixes()), bool)

    # ---- the book list's right-click menu: Show in folder / Re-analyse / Remove from the list ----
    # Opens Explorer with a file selected; tests set a stand-in on the instance so no window appears.
    reveal_file: Callable[[str], None] | None = None

    def _chapters_seen_text(self) -> str:
        e = self._entry()
        return chapterticks.count_text(e) if e and e.has_plan else ""

    chaptersSeenText = Property(str, _chapters_seen_text, notify=ticksChanged)

    currentHasRescan = _pg_prop(lambda s: bool(s._entry() and s._entry().has_plan and s._page and (
        s._page in s._entry().plan.page_edits.replaced or s._page in s._entry().plan.page_edits.inserted
        or s._page in s._entry().plan.page_edits.before)), bool)


    # ---- a question's words and answers: the same on its card and in Review (reviewvm.py) ----
    needOther = _pg_prop(lambda s: needwords.other_page(s._cur_need()["why"], s._cur_need()["page"])
                         if s._cur_need() and s._cur_need()["kind"] == "section" else 0, int)
    needShort = _pg_prop(lambda s: needwords.short_why(s._cur_need()["why"]) if s._cur_need() else "", str)
    reviewAcceptText = _pg_prop(lambda s: s._review_accept_text(), str)
    reviewRejectText = _pg_prop(lambda s: s._review_reject_text(), str)

    # ---- export ----------------------------------------------------------
    exporting = Property(bool, lambda s: bool(s._export_uid), notify=exportChanged)
    exportProgress = Property(float, lambda s: s._export_progress, notify=exportProgressed)
    exportStage = Property(str, lambda s: s._export_stage, notify=exportProgressed)
    exportBookName = Property(str, lambda s: (s.entry_by_uid(s._export_uid).name
                                              if s.entry_by_uid(s._export_uid) else ""), notify=exportChanged)
    lastExportFolder = Property(str, lambda s: s._last_export_dir, notify=exportChanged)

    readyCount = Property(int, lambda s: sum(1 for e in s._entries if s._is_ready(e)), notify=stateChanged)

    # ---- settings --------------------------------------------------------
    def _save_settings(self) -> None:
        unread = self.settings.unread
        try:
            self.settings.save(self._settings_path)
            self._settings_unsaved = False
        except (held.Busy, PermissionError):      # another program holds the file: again in a moment
            log.warning("settings held by another program; not saved yet")
            if not self._settings_unsaved:
                self.message.emit("This setting is in use now, but could not be saved yet: another program is "
                                  "using the settings file. Split+ goes on trying.")
            self._settings_unsaved = True
            if not self._settings_waits:
                self._settings_waits = True
                QTimer.singleShot(self.HISTORY_AGAIN_MS, self._settings_again)
        except OSError as ex:
            log.exception("settings not saved")
            self.message.emit(f"Settings could not be saved: {ex}")
        if unread and not self.settings.unread:
            self._settings_back()
        self.settingsChanged.emit()
        self.stateChanged.emit()          # the export target shown on the Output tab

    def _settings_held(self) -> None:
        """At start-up his settings were held by another program (a virus scan, a backup)."""
        if self._shut:
            return
        if self.settings.unread and self.settings.catch_up(self._settings_path, 0):
            self._settings_back()
        elif self.settings.unread:
            self.message.emit("Your settings could not be read just now: another program is using the file. "
                              "Nothing is lost, and they come back by themselves. Until then Split+ uses the "
                              "usual settings: check the Output tab before you export.")
        self._settings_again()

    def _settings_again(self) -> None:
        if self._shut:
            return
        s = self.settings
        if s.unread and s.catch_up(self._settings_path, 0):
            self._settings_back()
        if not s.unread and self._settings_unsaved:
            try:
                s.save(self._settings_path)
                self._settings_unsaved = False
                self.settingsChanged.emit()          # (the settings page says while one could not be saved)
            except OSError:
                log.warning("settings still not saved")
        self._settings_waits = s.unread or self._settings_unsaved
        if self._settings_waits:
            QTimer.singleShot(self.HISTORY_AGAIN_MS, self._settings_again)

    def _settings_back(self) -> None:
        """His own settings are in force again: the whole window follows them."""
        if self.settings.reset_reason:
            self.message.emit(self.settings.reset_reason)
        self.apply_look()
        self._refresh_plan()
        self.settingsChanged.emit()
        self.stateChanged.emit()

    def _sp(fn, t, sig=settingsChanged):  # noqa: N805
        return Property(t, fn, notify=sig)

    outputFolder = _sp(lambda s: os.path.normpath(s.settings.output_dir) if s.settings.output_dir else "", str)
    besideBook = _sp(lambda s: not s.settings.output_dir, bool)
    openAfterExport = _sp(lambda s: bool(s.settings.open_after_export), bool)
    ifSplitOptions = _sp(lambda s: [label for label, _ in IF_SPLIT_CHOICES], list)
    ifSplitIndex = _sp(lambda s: [v for _, v in IF_SPLIT_CHOICES].index(s.settings.if_split), int)
    lastAddFolder = _sp(lambda s: s._last_add_folder(), QUrl)
    presetOptions = _sp(lambda s: [PRESETS[p].label for p in Preset], list)
    presetIndex = _sp(lambda s: [p.value for p in Preset].index(s.settings.preset), int)
    presetMeaning = _sp(lambda s: PRESETS[Preset(s.settings.preset)].meaning, str)
    compressionOptions = _sp(lambda s: [label for label, _ in COMPRESSION_CHOICES], list)
    compressionIndex = _sp(lambda s: [v.value for _, v in COMPRESSION_CHOICES].index(s.settings.compression), int)
    compressionMeaning = _sp(lambda s: COMPRESSIONS[Compression(s.settings.compression)][1], str)
    namingOptions = _sp(lambda s: [label for label, _ in s._naming_choices()], list)
    namingIndex = _sp(lambda s: [p for _, p in s._naming_choices()].index(s.settings.chapter_pattern), int)
    layoutOptions = _sp(lambda s: [label for label, _ in LAYOUT_CHOICES], list)
    layoutIndex = _sp(lambda s: [v.value for _, v in LAYOUT_CHOICES].index(s.settings.paper_layout), int)
    sizeCapOptions = _sp(lambda s: [label for label, _ in s._size_choices()], list)
    sizeCapIndex = _sp(lambda s: [v for _, v in s._size_choices()].index(s.settings.max_mb), int)
    includeFrontMatter = _sp(lambda s: bool(s.settings.include_front_matter), bool)
    cocFolders = _sp(lambda s: bool(s.settings.coc_folders), bool)
    bookmarks = _sp(lambda s: bool(s.settings.bookmarks), bool)
    bookmarksSupported = Property(bool, lambda s: bookmarks_supported(), constant=True)
    partFolders = _sp(lambda s: bool(s.settings.part_folders), bool)
    partFoldersSupported = Property(bool, lambda s: part_folders_supported(), constant=True)
    subsectionFiles = _sp(lambda s: bool(s.settings.subsection_files), bool)
    partLayoutOptions = _sp(lambda s: [label for label, _ in PART_LAYOUT_CHOICES], list)
    partLayoutIndex = _sp(lambda s: [v.value for _, v in PART_LAYOUT_CHOICES].index(s.settings.part_layout), int)
    indexFile = _sp(lambda s: bool(s.settings.index_file), bool)
    searchableText = _sp(lambda s: bool(s.settings.searchable_text), bool)
    midPageOptions = _sp(lambda s: [label for label, _ in MID_PAGE_CHOICES], list)
    midPageIndex = _sp(lambda s: [v.value for _, v in MID_PAGE_CHOICES].index(s.settings.mid_page), int)
    darkLook = _sp(lambda s: bool(s.settings.dark), bool)
    ribbonCollapsed = _sp(lambda s: bool(s.settings.ribbon_collapsed), bool)
    sidebarFolded = _sp(lambda s: bool(s.settings.sidebar_folded), bool)
    pagePanelOpen = _sp(lambda s: bool(s.settings.page_panel), bool)
    windowPlace = _sp(lambda s: s._window_place(), list)
    lastView = _sp(lambda s: max(0, min(6, int(s.settings.last_view))), int)   # 6 = All pages (audit 2.9 F7)
    versionText = Property(str, lambda s: f"{appinfo.APP_NAME} {appinfo.VERSION}", constant=True)
    publisherText = Property(str, lambda s: f"by {appinfo.PUBLISHER}", constant=True)
    # AGPL section 5(d): the About box shows the copyright, the licence, NO WARRANTY,
    # and where the licence and the source code are.
    legalText = Property(str, lambda s: (
        f"© 2026 {appinfo.PUBLISHER}. {appinfo.APP_NAME} is free software under the "
        f"{appinfo.LICENCE_NAME} (AGPL-3.0), with NO WARRANTY. The licence and the licences "
        f"of the software it includes are in LICENSE.txt and THIRD-PARTY-LICENCES.txt in the "
        f"{appinfo.APP_NAME} program folder."), constant=True)
    sourceUrl = Property(str, lambda s: appinfo.SOURCE_URL, constant=True)

    def _naming_choices(self) -> list[tuple[str, str]]:
        ch = list(NAMING_CHOICES)
        if self.settings.chapter_pattern not in [p for _, p in ch]:
            ch.append((f"Custom: {self.settings.chapter_pattern}", self.settings.chapter_pattern))
        return ch

    def _size_choices(self) -> list[tuple[str, float]]:
        ch = list(SIZE_CAP_CHOICES)
        if self.settings.max_mb not in [v for _, v in ch]:
            ch.append((f"{self.settings.max_mb:g} MB (split bigger files into parts)", self.settings.max_mb))
        return ch

    @Slot("QVariant")
    def setOutputFolder(self, url) -> None:
        p = url.toLocalFile() if isinstance(url, QUrl) else (QUrl(url).toLocalFile() or str(url))
        if p:
            self.settings.output_dir = os.path.normpath(p)
            self._save_settings()

    @Slot(bool)
    def setOpenAfterExport(self, on: bool) -> None:
        self.settings.open_after_export = bool(on)
        self._save_settings()

    @Slot(int)
    def setIfSplit(self, i: int) -> None:
        if 0 <= i < len(IF_SPLIT_CHOICES):
            self.settings.if_split = IF_SPLIT_CHOICES[i][1]
            self._save_settings()

    def _last_add_folder(self) -> QUrl:
        d = self.settings.last_add_dir
        return QUrl.fromLocalFile(d if d and os.path.isdir(d) else str(Path.home() / "Documents"))

    def _remember_add_dir(self, folder: str) -> None:
        folder = os.path.normpath(folder) if folder else ""
        if folder and folder != self.settings.last_add_dir and os.path.isdir(folder):
            self.settings.last_add_dir = folder
            self._save_settings()

    @Slot()
    def useBesideBook(self) -> None:
        """Back to the default: each book's PDFs go into a folder beside the book."""
        self.settings.output_dir = ""
        self._save_settings()

    @Slot(int)
    def setPreset(self, i: int) -> None:
        presets = list(Preset)
        if 0 <= i < len(presets):
            self.settings.preset = presets[i].value
            self._save_settings()

    @Slot(int)
    def setCompression(self, i: int) -> None:
        if 0 <= i < len(COMPRESSION_CHOICES):
            self.settings.compression = COMPRESSION_CHOICES[i][1].value
            self._save_settings()

    @Slot(int)
    def setNaming(self, i: int) -> None:
        ch = self._naming_choices()
        if 0 <= i < len(ch):
            self.settings.chapter_pattern = ch[i][1]
            self._save_settings()

    @Slot(int)
    def setLayout(self, i: int) -> None:
        if 0 <= i < len(LAYOUT_CHOICES):
            self.settings.paper_layout = LAYOUT_CHOICES[i][1].value
            self._save_settings()

    @Slot(int)
    def setSizeCap(self, i: int) -> None:
        ch = self._size_choices()
        if 0 <= i < len(ch):
            self.settings.max_mb = float(ch[i][1])
            self._save_settings()

    @Slot(bool)
    def setIncludeFrontMatter(self, on: bool) -> None:
        self.settings.include_front_matter = bool(on)
        self._save_settings()

    @Slot(bool)
    def setCocFolders(self, on: bool) -> None:
        self.settings.coc_folders = bool(on)
        self._save_settings()

    @Slot(bool)
    def setBookmarks(self, on: bool) -> None:
        self.settings.bookmarks = bool(on)
        self._save_settings()

    @Slot(bool)
    def setPartFolders(self, on: bool) -> None:
        self.settings.part_folders = bool(on)
        self._save_settings()

    @Slot(bool)
    def setSubsectionFiles(self, on: bool) -> None:
        self.settings.subsection_files = bool(on)
        self._save_settings()
        self._refresh_plan()      # part guesses join or leave Needs you

    @Slot(int)
    def setPartLayout(self, i: int) -> None:
        """Part files in a folder for each chapter, for each part, or both."""
        if 0 <= i < len(PART_LAYOUT_CHOICES):
            self.settings.part_layout = PART_LAYOUT_CHOICES[i][1].value
            self._save_settings()
            self._refresh_plan()      # the numbers on the buttons

    @Slot(bool)
    def setIndexFile(self, on: bool) -> None:
        self.settings.index_file = bool(on)
        self._save_settings()

    @Slot(bool)
    def setSearchableText(self, on: bool) -> None:
        self.settings.searchable_text = bool(on)
        self._save_settings()

    @Slot(int)
    def setMidPage(self, i: int) -> None:
        if 0 <= i < len(MID_PAGE_CHOICES):
            self.settings.mid_page = MID_PAGE_CHOICES[i][1].value
            self._save_settings()

    # ---- the rescan list as a file ------------------------------------------
    rescanFileName = Property(str, lambda s: s._rescan_file_name(), notify=stateChanged)
    rescanFolder = Property(QUrl, lambda s: s._rescan_folder(), notify=stateChanged)

    def _rescan_file_name(self) -> str:
        e = self._entry()
        return f"{book_short(e.name)} - Rescan list.csv" if e else "Rescan list.csv"  # the saved file keeps its old name

    def _rescan_folder(self) -> QUrl:
        base = self.settings.output_dir
        if not base and self._entry():
            base = str(Path(self._home_of(self._entry().plan.pdf_path)).parent)
        return QUrl.fromLocalFile(base if base and Path(base).is_dir() else str(Path.home() / "Documents"))

    @Slot("QVariant", result=str)
    def exportRescanList(self, url) -> str:
        """Save the rescan list as .csv (opens in Excel) or .txt where he chose. Returns the path, or "" if it
        could not be written (a message says why)."""
        e = self._entry()
        report = e.report if e else None
        if report is None or not getattr(report, "rescan", None):
            self.message.emit("There are no bad pages to save for this book.")
            return ""
        p = url.toLocalFile() if isinstance(url, QUrl) else (QUrl(url).toLocalFile() or str(url))
        if not p:
            return ""
        if Path(p).suffix.lower() not in (".csv", ".txt"):
            p += ".csv"
        try:
            from splitplus.quality import write_rescan_list
            if e.has_plan:                   # without those he said are fine
                shown, report = self._rescan_rows(e), copy.copy(report)
                report.rescan = [report.rescan[r["row"]] for r in shown]
            where = e.join.label if e.join is not None else None   # which part file to rescan
            written = write_rescan_list(report, p, where=where)   # temp file, then rename: never half a list
        except Exception as ex:  # noqa: BLE001
            log.exception("bad pages list not saved", extra={"path": p})
            self.message.emit(f"The list of bad pages could not be saved: {ex}")
            return ""
        self.message.emit(f"List of bad pages saved: {written}")
        return str(written)

    @Slot(bool)
    def setDarkLook(self, on: bool) -> None:
        self.settings.dark = bool(on)
        self.apply_look()
        self._save_settings()

    def apply_look(self) -> None:
        """The standard controls (lists, switches, scroll bars) follow the same light or dark look."""
        app = QGuiApplication.instance()
        if app is not None:
            app.styleHints().setColorScheme(Qt.ColorScheme.Dark if self.settings.dark else Qt.ColorScheme.Light)

    @Slot(bool)
    def setRibbonCollapsed(self, on: bool) -> None:
        if bool(on) != self.settings.ribbon_collapsed:
            self.settings.ribbon_collapsed = bool(on)
            self._save_settings()

    @Slot(bool)
    def setSidebarFolded(self, on: bool) -> None:
        if bool(on) != self.settings.sidebar_folded:
            self.settings.sidebar_folded = bool(on)
            self._save_settings()

    @Slot(bool)
    def setPagePanelOpen(self, on: bool) -> None:
        if bool(on) != self.settings.page_panel:
            self.settings.page_panel = bool(on)
            self._save_settings()

    def _window_place(self) -> list:
        """[x, y, w, h, maximized] saved at the last close, or [] (first start, or unreadable)."""
        try:
            parts = self.settings.window_place.split(",")
            if len(parts) != 5:
                return []
            x, y, w, h = (int(float(p)) for p in parts[:4])
            if w < 400 or h < 300:
                return []
            return [x, y, w, h, parts[4].strip() == "1"]
        except ValueError:
            return []

    @Slot(result=bool)
    def frontCameBack(self) -> bool:
        """The book in front was open last time (not one he added now)."""
        e = self._entry()
        return e is not None and self._keep is not None and e.uid in self._keep.came

    @Slot(int, int, int, int, bool, int)
    def saveWindowState(self, x: int, y: int, w: int, h: int, maximized: bool, view: int) -> None:
        """Called once as the window closes: where it was, how big, and which place was open."""
        place = f"{int(x)},{int(y)},{int(w)},{int(h)},{1 if maximized else 0}"
        view = max(0, min(6, int(view)))
        if place != self.settings.window_place or view != int(self.settings.last_view):
            self.settings.window_place = place
            self.settings.last_view = view
            self._save_settings()

    @Slot()
    def openLogFolder(self) -> None:
        try:
            folder = appinfo.logs_dir()
        except OSError as ex:
            self.message.emit(f"The log folder could not be opened: {ex}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # ---- first run and getting help (outsider audit #5, #6) -------------------------------
    terms = Property("QVariantMap", lambda s: dict(TERMS), constant=True)
    welcomeSteps = Property("QVariantList", lambda s: list(WELCOME_STEPS), constant=True)
    newWelcomeSteps = Property("QVariantList", lambda s: list(NEW_WELCOME_STEPS), constant=True)
    newWelcomeTerms = Property("QVariantList", lambda s: list(NEW_WELCOME_TERMS), constant=True)
    welcomeTerms = Property("QVariantList", lambda s: [TERMS[k] for k in WELCOME_TERMS], constant=True)
    isPreview = Property(bool, lambda s: s.preview, constant=True)
    offersNew = Property(bool, lambda s: s.new_screens or s.preview, constant=True)
    # read once, as the window opens: the installed app opens on the screens he left it on
    startsNew = Property(bool, lambda s: s.preview or s.new_screens and s.settings.new_screens, constant=True)

    @Slot(bool)
    def keepNewScreens(self, on: bool) -> None:
        """He changed over: the next start opens the same way (the Preview always starts on the new ones)."""
        if self.new_screens and not self.preview and bool(on) != self.settings.new_screens:
            self.settings.new_screens = bool(on)
            self._save_settings()
    welcomeDue = Property(bool, lambda s: s._real_app and not s.settings.welcome_seen, constant=True)

    @Slot()
    def showWelcome(self) -> None:
        self.welcomeAsked.emit()

    @Slot()
    def welcomeClosed(self) -> None:
        """The card was closed (any way): it does not open by itself again."""
        if not self.settings.welcome_seen:
            self.settings.welcome_seen = True
            self._save_settings()

    def problem_details(self, max_lines: int = 60) -> str:
        """What Report a problem copies: version, Windows, the newest log lines. The home folder
        (which holds the user's name) is shown as ~, and the text says the page is public."""
        import platform
        lines = []
        try:
            log_file = appinfo.logs_dir() / "splitplus.log"
            with open(log_file, encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()[-max_lines:]
        except OSError:
            lines = ["(no log yet)"]
        home = str(Path.home())
        text = "\n".join(lines)
        for form in (home.replace("\\", "\\\\"), home, home.replace("\\", "/")):
            text = text.replace(form, "~")
        return (f"Split+ {appinfo.VERSION} on {platform.platform()}\n\n"
                "What I did, and what went wrong:\n\n\n"
                f"Newest lines of the log (read them first: this page is public):\n```\n{text}\n```\n")

    @Slot()
    def reportProblem(self) -> None:
        """Help > Report a problem: copy the details, open the Issues page (his pick, 10 Dec 2026)."""
        from urllib.parse import urlencode
        try:
            QGuiApplication.clipboard().setText(self.problem_details())
            copied = True
        except Exception:  # noqa: BLE001  no clipboard: the page still opens
            log.exception("problem details not copied")
            copied = False
        query = urlencode({"title": f"Split+ {appinfo.VERSION}: ",
                           "body": f"Split+ {appinfo.VERSION}\n\nWhat I did, and what went wrong:\n\n"
                                   + ("(Paste the details Split+ copied here: Ctrl+V. Read them first: "
                                      "this page is public.)" if copied else "")})
        self._open_url(f"{appinfo.ISSUES_URL}?{query}")
        self.message.emit("The problem page is opening in your browser."
                          + (" The details are copied: paste them with Ctrl+V." if copied else "")
                          + " A free GitHub account is needed to send it.")

    @Slot("QVariant")
    def scanFolder(self, url) -> None:
        """Add folder: look for books on a worker thread; the list to choose from comes back."""
        if self._demo:
            self.message.emit("Demo mode: books cannot be added. Start Split+ without --demo.")
            return
        p = url.toLocalFile() if isinstance(url, QUrl) else (QUrl(url).toLocalFile() or str(url))
        self._remember_add_dir(p)
        self.folderScanVm.start(url)

    # ---- updates -----------------------------------------------------------
    updateState = Property(str, lambda s: s._update_state, notify=updateChanged)
    updateVersion = Property(str, lambda s: (s._update_found.manifest.version
                                             if s._update_found and s._update_found.manifest else ""),
                             notify=updateChanged)
    updateButtonText = Property(str, lambda s: s._update_button_text(), notify=updateChanged)
    updateStatus = Property(str, lambda s: s._update_status, notify=updateChanged)

    def _update_button_text(self) -> str:
        if self._update_state == "downloading":
            return f"Downloading {round(self._update_progress * 100)}%"
        if self._update_state == "installing":
            return "Starting the update…"
        if self._update_found and self._update_found.manifest:
            return f"Update to {self._update_found.manifest.version}"
        return ""

    @Slot()
    def checkForUpdates(self, quiet: bool = False) -> None:
        from splitplus import update
        if self.preview:
            if not quiet:
                self.message.emit("This is the Preview. It always runs the newest code, so there is nothing to update.")
            return
        if self._update_state in ("downloading", "installing"):
            return
        saved = self.settings.update_feed_url
        # audit #7: only his releases repo; anything else falls back to config's order
        feed = saved if saved and update.config.allowed(saved) else None
        self._update_status = "Checking for updates…"
        self.updateChanged.emit()

        def done(res):
            self._post(lambda: self._update_checked(res, quiet))
        self._update_job = update.Job(lambda _c: update.check(feed), on_done=done)

    def _update_checked(self, res, quiet: bool) -> None:
        from splitplus import update
        if not isinstance(res, update.CheckResult):
            self._update_status = "Could not check for updates."
        elif res.status == update.CheckStatus.NEWER:
            self._update_found = res
            self._update_state = "available"
            self._update_status = f"Version {res.manifest.version} is available."
        elif res.status == update.CheckStatus.UP_TO_DATE:
            self._update_status = f"Up to date ({res.current})."
        else:
            self._update_status = f"No update information ({res.why})."
        self.updateChanged.emit()
        if not quiet:
            self.message.emit(self._update_status)

    @Slot()
    def installUpdate(self) -> None:
        """Download, verify, then hand over to the installer; never while a job runs."""
        from splitplus import update
        found = self._update_found
        if not found or self._update_state in ("downloading", "installing"):
            return
        if self.is_busy():
            self.message.emit(NOT_NOW)
            return
        if self._unexported_count() and not self.keepOpenBooks():
            self.message.emit(self._not_now_unexported())
            return
        self._update_state, self._update_progress = "downloading", 0.0
        self.updateChanged.emit()

        def progress(done: int, total: int) -> None:
            def show():
                self._update_progress = done / total if total else 0.0
                self.updateChanged.emit()
            self._post(show)

        def work(cancel):
            got = update.download(found, cancel=cancel, progress=progress)
            if got.status != update.DownloadStatus.OK:
                return got
            self._post(self._set_installing)
            # an edit made while it downloaded counts too: the update closes the app (kept for next
            # time by shutdown; where nothing is kept, it waits)
            return update.install(got.path, found.manifest,
                                  is_busy=lambda: self.is_busy() or bool(self._keep is None and self._unexported_count()),
                                  request_quit=lambda: self._post(self._quit_for_update))

        self._update_job = update.Job(work, on_done=lambda r: self._post(lambda: self._install_result(r)))

    def _not_now_unexported(self) -> str:
        n = self._unexported_count()
        return (f"Not now: {_plural(n, 'book')} {'has' if n == 1 else 'have'} changes not exported yet. "
                "Export them first; the update closes Split+.")

    def _set_installing(self) -> None:
        self._update_state = "installing"
        self.updateChanged.emit()

    def _install_result(self, r) -> None:
        from splitplus import update
        if isinstance(r, update.InstallResult) and r.status == update.InstallStatus.LAUNCHED:
            return  # the app is closing
        self._update_state = "available"
        why = getattr(r, "why", "") or str(r)
        if isinstance(r, update.InstallResult) and r.status == update.InstallStatus.BUSY:
            self.message.emit(why or NOT_NOW)
        else:
            self.message.emit(f"The update did not go ahead: {why}")
        self.updateChanged.emit()

    def _quit_for_update(self) -> None:
        self.shutdown()
        self.quitRequested.emit()

    # ---- app life ------------------------------------------------------------
    def show_error(self, text: str) -> None:
        self.errorShown.emit(text)

    def shutdown(self) -> None:
        """Stop background work quickly (window closing or update). An export in
        progress is cancelled and waited for, so it can remove its unfinished file."""
        if self._shut:
            return
        if self._keep is not None:
            self._keep.save()
            self._keep.closing()
        self._shut = True
        # still waiting when this object is thrown away, it crashes Python: the memory clean-up may run
        # on a background thread, which cannot stop a timer of this one (24 Dec 2026)
        self._say_timer.stop()
        if self._settings_unsaved:         # the last chance for a setting he changed while the file was held
            try:
                self.settings.save(self._settings_path)
            except OSError:
                log.warning("settings still held at closing; the last change is not saved")
        for e in self._entries:
            e.analyse_cancel.set()
            e.quality_cancel.set()
        self._export_cancel.set()
        self.folderScanVm.shutdown()
        self.historyVm.shutdown()
        self.chaptersVm.shutdown()
        self.joinVm.shutdown()
        self.joinSetsVm.shutdown()
        self.partsVm.shutdown()
        self.workVm.shutdown()
        self.workHomeVm.shutdown()
        self.workPagesVm.shutdown()
        self.exportVm.shutdown()
        self.takeNameVm.shutdown()
        self.settingsVm.shutdown()
        self.workTableVm.shutdown()
        self.workKindsVm.shutdown()
        self.partsTableVm.shutdown()
        for lane in (self._intake, self._analyse_lane, self._quality_lane, self._parts_lane, self._turn_lane,
                     self._export_lane):
            lane.stop()
        # a copy or a join being made ends at its next step: waited for, so its unfinished file goes and
        # the finished ones are on record as Split+'s own (else a later join makes "(2)" beside them)
        for vm in (self.chaptersVm, self.joinSetsVm, self.joinVm):
            if vm.writing:
                vm._lane.join(10)
        if self._saving_joined:
            self._intake.join(10)
        self._keep_lane.stop()
        self._keep_lane.join(5)
        if self._export_uid:
            self._export_lane.join(20)


class PageProvider(QQuickImageProvider):
    """Renders page pictures: image://pages/<book uid>/<page>."""

    def __init__(self, backend: Backend):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._backend = backend
        self._paths: dict[int, str] = {}
        self._docs: dict[int, pymupdf.Document] = {}
        self._rescans: dict[str, pymupdf.Document] = {}   # his rescan files, by path (2.10)
        self._lock = threading.Lock()  # PyMuPDF is not thread-safe; Qt calls us from its loader threads

    def path_for(self, uid: int) -> str | None:
        e = self._backend.entry_by_uid(uid)
        return e.plan.pdf_path if e else self._paths.get(uid)

    def forget(self, uid: int) -> None:
        with self._lock:
            doc = self._docs.pop(uid, None)
            self._paths.pop(uid, None)
            if doc is not None:
                doc.close()

    def text_of(self, uid: int, page: int) -> tuple[list, float, bool]:
        """(the rows of the page's own text layer, what turns their size into a share of its height, whether the
        page is a scan: one picture nearly as large as itself)."""
        with self._lock:
            doc = self._docs.get(uid)
            if doc is None:
                path = self.path_for(uid)
                if not path:
                    return [], 1.0, True
                doc = self._docs[uid] = pymupdf.open(path)
                self._paths[uid] = path
            pg = doc[min(max(page, 1), doc.page_count) - 1]
            whole = abs(pg.rect) or 1
            scan = any(abs(pymupdf.Rect(i["bbox"]) & pg.rect) > 0.6 * whole for i in pg.get_image_info())
            return text_rows(pg), 1.0 / (pg.rect.height or 1), scan

    def requestImage(self, id, size, requestedSize):  # noqa: A002
        """id = '<uid>/<page>' or '<uid>/<page>?rot=90' (the page as it will be, turned);
        '&clean=1': cleaned as the export cleans it (turned first, then straightened);
        '&tilt=<degrees>': straightened by hand, anticlockwise, as the export does it (after the
        turn, before the cleaning), the corners filled with the paper's colour;
        '?book=1': the book's own page, also where a rescan stands in its place."""
        try:
            head, _, query = id.partition("?")
            uid, page = (int(x) for x in head.split("/"))
            args = {k: v for k, _, v in (p.partition("=") for p in query.split("&")) if k}
            img = self._render(uid, page, requestedSize, args.get("book") == "1")
            rot = int(args.get("rot", 0) or 0)
            tilt = tilt_value(args.get("tilt", 0) or 0)
            if args.get("clean") == "1" or tilt:
                return self._cleaned(img, rot, tilt, clean=args.get("clean") == "1")
            if rot % 360:
                img = img.transformed(QTransform().rotate(rot % 360))
            return img
        except Exception:  # a missing file must never break the window: show a grey page
            img = QImage(max(requestedSize.width(), 100), max(requestedSize.height(), 140), QImage.Format.Format_RGB32)
            img.fill(0xFFEEEEEE)
            return img

    @staticmethod
    def _cleaned(img: QImage, rot: int, tilt: float = 0.0, clean: bool = True) -> QImage:
        rgb = img.convertToFormat(QImage.Format.Format_RGB888)
        w, h, bpl = rgb.width(), rgb.height(), rgb.bytesPerLine()
        arr = np.frombuffer(rgb.constBits(), np.uint8, count=bpl * h).reshape(h, bpl)[:, : w * 3]
        arr = arr.reshape(h, w, 3)
        if rot % 360:
            arr = np.rot90(arr, k=-(rot % 360) // 90)
        out = np.ascontiguousarray(arr)
        if tilt:     # his hand straightening, as the export does it (export/pages.picture_step)
            from splitplus.quality.clean import turn_by
            out = np.ascontiguousarray(turn_by(out, tilt))
        if clean:
            out = np.ascontiguousarray(rgb_cleaner(out))
        if out.ndim == 2:
            out = np.ascontiguousarray(np.dstack([out] * 3))
        oh, ow = out.shape[:2]
        return QImage(out.data, ow, oh, ow * 3, QImage.Format.Format_RGB888).copy()

    def _rescan_of(self, uid: int, page: int):
        """His rescan standing for this page (2.10): (document, page), or None."""
        e = self._backend.entry_by_uid(uid)
        # a stand-in entry (tests) or one with no plan yet has no rescans
        edits = getattr(getattr(e, "plan", None), "page_edits", None) if getattr(e, "has_plan", False) else None
        src = edits.replaced.get(page) if edits is not None else None
        if src is None:
            return None
        try:                             # a file he changed since is read again (review #11)
            st = os.stat(src.path)
            key = f"{src.path}|{st.st_mtime_ns}|{st.st_size}"
        except OSError:
            key = src.path
        doc = self._rescans.get(key)
        if doc is None:
            from splitplus.pageedits import open_source
            for k in [k for k in self._rescans if k.split("|", 1)[0] == src.path]:
                self._rescans.pop(k).close()
            doc = self._rescans[key] = open_source(src.path)
        return doc, src.page

    def _render(self, uid, page, requestedSize, own=False):
        with self._lock:
            got = None if own else self._rescan_of(uid, page)
            if got is not None:
                doc, n = got
                pg = doc[min(max(n, 1), doc.page_count) - 1]
                h = requestedSize.height() if requestedSize.height() > 0 else 400
                zoom = h / max(pg.rect.height, 1)
                pix = pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
                return QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
            doc = self._docs.get(uid)
            if doc is None:
                path = self.path_for(uid)
                if not path:
                    raise FileNotFoundError(uid)
                doc = self._docs[uid] = pymupdf.open(path)
                self._paths[uid] = path
            pg = doc[min(max(page, 1), doc.page_count) - 1]
            h = requestedSize.height() if requestedSize.height() > 0 else 400
            zoom = h / max(pg.rect.height, 1)
            pix = pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
        return img
