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
import dataclasses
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
from splitplus.engine.ranges import check_plan
from splitplus.export import PRESETS, ExportStatus, Preset, export_book, naming
from splitplus.export.exporter import RECORD_BUSY, other_book_in, page_edits_refused, rescanned_guesses
from splitplus.export.options import COMPRESSIONS, Compression, ExportOptions, MidPage
from splitplus.subsections import partnames
from splitplus.fingerprint import fingerprint
from splitplus.library import DupKind, Library, check_book, coc_export_target, default_library, parse_coc_name
from splitplus.library import corrections, held, joinparts, learned
from splitplus.library.identity import identify
from splitplus.library.splitfile import exported_info
from splitplus.log import get_logger
from splitplus.models import (BookMode, BookPlan, Certainty, FixKind, PageFix, Section, SectionKind,
                              SubKind)
from splitplus.ui.analysis import Analyzer, get_analyzer
from splitplus.ui.books import BookEntry, BookState
from splitplus.ui.chaptersvm import ChapterFolders
from splitplus.ui.chaptertable import ChapterTable
from splitplus.ui.partrows import SUB_KIND_LABEL, PartRows, rows_of
from splitplus.ui.chapterstart import ChapterStart
from splitplus.ui.partsplanvm import PartsPlan
from splitplus.ui.joinsetsvm import JoinSets
from splitplus.ui.joinvm import JoinParts, pages_continue, suggestion_text
from splitplus.ui.libraryvm import FolderScan, History, book_group, book_short, group_order
from splitplus.ui.keepopen import Busy, KeepOpen
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.reviewvm import Review
from splitplus.ui.terms import TERMS, WELCOME_STEPS, WELCOME_TERMS, WORDS
from splitplus.ui.settings import (IF_SPLIT_CHOICES, LAYOUT_CHOICES, MID_PAGE_CHOICES, NAMING_CHOICES,
                                   SIZE_CAP_CHOICES,
                                   Settings, bookmarks_supported, part_folders_supported)
from splitplus.ui.workers import Bridge, Lane, Latest
from splitplus.ui import needs as needwords
from splitplus.ui import batchwords, bookstate, chapterticks, partanswer, partsout, turnedparts
from splitplus.ui.partanswer import keep_hand_parts as _keep_hand_parts, plan_shape as _plan_shape  # noqa: F401
from splitplus.ui import pagefix, pagesteps
from splitplus.ui.pagesteps import LEFT_OUT_BY_YOU, TURNED_BY_YOU, UNLEARN_STEP, is_tilt_doubt as _is_tilt_doubt
from splitplus.pageedits import PageEdits, tilt_value
from splitplus.ui.settings import COMPRESSION_CHOICES  # 2.4 stage 6

log = get_logger(__name__)

__all__ = ["Backend", "PageProvider", "DictListModel", "NOT_NOW"]


def _range(a: int, b: int) -> str:
    return f"pp. {a}–{b}" if a != b else f"p. {a}"


def _has_files(folder: Path) -> bool:
    """True when the folder exists and holds anything (an earlier split of this book)."""
    try:
        return folder.is_dir() and any(folder.iterdir())
    except OSError:
        return False


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _in_quotes(names: list[str]) -> str:
    """'A', 'B' and 'C'"""
    q = [f"'{x}'" for x in names]
    return q[0] if len(q) == 1 else ", ".join(q[:-1]) + " and " + q[-1]


FIX_LABEL = {FixKind.ROTATE: "Turned page {p}", FixKind.DROP_BLANK: "Left out blank page {p}",
             FixKind.CLEAN: "Cleaned page {p}"}
BY_YOU = "Done by you."
STRAIGHTEN_MAX = 15.0      # "Straighten by hand": the dialog's slider runs -15..15 degrees


SUGGEST_LABEL = {FixKind.ROTATE: "Turn it", FixKind.DROP_BLANK: "Leave it out", FixKind.CLEAN: "Clean it"}
NOT_NOW = "Not now: a job is running. Update when it has finished."
CHAPTER_FILE_STAYS = ("This is a chapter file: it stays one chapter, from its first page to its last. "
                      "To cut it into parts, use Review (F9).")


def rgb_cleaner(img: np.ndarray) -> np.ndarray:
    """The exporter hands RGB pages; quality.clean_page works in OpenCV's BGR order."""
    from splitplus.quality import clean_page
    if img.ndim == 3 and img.shape[2] == 3:
        out = clean_page(np.ascontiguousarray(img[:, :, ::-1]))
        return np.ascontiguousarray(out[:, :, ::-1]) if out.ndim == 3 else out
    return clean_page(img)


def _default_inspector(path: str, progress, cancel):
    from splitplus.quality import inspect_book
    return inspect_book(path, progress=progress, cancel=cancel)


def _unread_text(name: str, pages: list[int]) -> str:
    """Said once when the chapters are found: which pages could not be read."""
    some = ", ".join(map(str, pages[:8])) + (f" and {len(pages) - 8} more" if len(pages) > 8 else "")
    one = len(pages) == 1
    return (f"{'Page' if one else 'Pages'} {some} of '{name}' could not be read, though Split+ tried again. "
            f"Chapters that begin near {'it' if one else 'them'} are under {WORDS['needs']}. "
            "“Find chapters again” (F5) tries once more.")


def _parts_unread_text(name: str, pages: list[int]) -> str:
    """Said once when the parts are found: which pages could not be read for them."""
    some = ", ".join(map(str, pages[:8])) + (f" and {len(pages) - 8} more" if len(pages) > 8 else "")
    one = len(pages) == 1
    return (f"{'Page' if one else 'Pages'} {some} of '{name}' could not be read while looking for the parts, though "
            f"Split+ tried again. What may begin on {'it' if one else 'them'} is under {WORDS['needs']}. "
            "“Find chapters again” (F5) tries once more.")


def _default_part_finder(path: str, plan: BookPlan, progress, cancel, known=None) -> BookPlan:
    from splitplus.subsections import find_subsections_apart
    return find_subsections_apart(path, plan, progress, cancel, known)


_default_part_finder.remembers = True      # takes the pages read before (BookEntry.part_pages)


def whole_file_plan(pdf_path: str, fp: str, pages: int, info=None) -> BookPlan:
    """A chapter (or part) file opened to be split into parts: the whole file is one chapter,
    named as Split+'s record names it (else by the file's name)."""
    title = (getattr(info, "title", "") or "").strip() or Path(pdf_path).stem
    number = (getattr(info, "number", "") or "").strip()
    s = Section(1, pages, SectionKind.CHAPTER, title, number, Certainty.SURE,
                why="a chapter file: the whole file is one chapter", source="file",
                keep_whole=False)        # it was opened to be cut into parts, whatever its name
    return BookPlan(pdf_path, fp, pages, sections=[s])


_EPS = 1e-6
TABLE_STEP = "the chapter table"   # the Undo step "Use these pages" makes


class EditsStep(tuple):
    """An Undo step for his page-order and rescan fixes (2.10): the page edits as they were,
    plus (like a page-fix step) each page's old fixes and the questions the edit answered.
    A tuple whose first two items are those turns and doubts, so the code that walks page
    steps (pagesteps) reads it like any other page step."""

    def __new__(cls, turns: list, doubts: list, old: PageEdits, added: tuple = ((), ())):
        return super().__new__(cls, (turns, doubts, old, added))

    @property
    def old(self) -> PageEdits:
        return self[2]

    @property
    def added(self) -> tuple:
        """(fixes, doubts) the edit put back (taking a rescan off: the page checks' own
        fixes and questions of the book page): Undo takes them away again."""
        return self[3] if len(self) > 3 else ((), ())
PAGES_WOULD_BE_LOST = ("Nothing before or after this section would take those pages, so they would be in no file. "
                    "To leave pages out, split them off and untick that part.")


def _touch(a: Section, b: Section) -> bool:
    """True when b begins exactly where a ends (at a page break or at a cut part-way
    down a shared page), so nothing of the book lies between them."""
    if a.end_page == b.start_page:
        return abs(a.end_y - b.start_y) < _EPS
    return a.end_page + 1 == b.start_page and a.end_y >= 1.0 - _EPS and b.start_y <= _EPS


def _rehome_parts(a: Section, b: Section) -> None:
    """After the boundary between neighbours a and b moved: each part inside a chapter
    (MCQs, Answers...) goes with the section that now holds the place it starts."""
    snap = partnames.snapshot([a, b])
    cut = (b.start_page, b.start_y)
    parts = sorted(a.subsections + b.subsections, key=lambda x: (x.start_page, x.start_y))
    a.subsections = [x for x in parts if (x.start_page, x.start_y) < cut]
    b.subsections = [x for x in parts if (x.start_page, x.start_y) >= cut]
    partnames.carry_over(snap, [a, b], flags=False)      # the places of lines he removed go too


class Backend(QObject):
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
                 open_books_dir: Path | str | None = None, parent: QObject | None = None):
        super().__init__(parent)
        # where books joined from parts are written while in the list (never beside his files):
        # %LOCALAPPDATA%\\SplitPlus\\joined for the real app; a throwaway folder for tests and demo
        real = settings_path == "default" and not demo
        self._real_app = real            # the welcome card shows only in the real app, never in tests
        self.preview = False             # "Split+ Preview": the code itself, so nothing to update
        if joined_dir is None:
            import tempfile
            joined_dir = (appinfo.data_dir() / "joined") if real else tempfile.mkdtemp(prefix="splitplus-joined-")
        self._joined_dir = Path(joined_dir)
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
                 else "" if e.state == BookState.FAILED else "Opening…")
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
        elif e.exported_to and not e.unexported:      # changed since: not "Exported" (audit 2.9 B9)
            state, text, prog = "exported", "Exported", 1.0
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

    @staticmethod
    def _rescan_rows(e: BookEntry) -> list[dict[str, Any]]:
        """Pages to scan again, from the page checks' report: PDF page, printed number, problem."""
        rows = []
        for i, it in enumerate(getattr(e.report, "rescan", None) or []):
            where = e.join.label(int(it.page)) if e.join is not None else ""   # "Part 2, page 14"
            action, done = pagefix.row_state(e.plan, it) if e.has_plan else ("", "")
            rows.append({"row": i, "page": int(it.page), "printed": str(it.printed or ""), "why": str(it.problem),
                         "where": where, "kind": str(getattr(it, "kind", "scan") or "scan"),
                         "fixText": action, "done": done})
        return rows

    def _refresh_plan(self) -> None:
        ask = bool(self.settings.subsection_files)
        for x in self._entries:           # part guesses are questions only when parts are files
            x.ask_parts = ask or self._parts_chosen(x)
        e = self._entry()
        for x in self._entries:           # (the book in front: below, once his lines have taken over)
            if x is not e:
                self._keep_left_out(x)
                self._look_at_moves(x)
                bookstate.check(x)
        sections, needs, fixes, rescan = [], [], [], []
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
            rescan = self._rescan_rows(e)
        self._picked = {p for p in self._picked if e and e.has_plan and 1 <= p <= e.plan.page_count}
        self._grid.set_rows(self._grid_rows(e) if e and e.has_plan else [])
        self._sections.set_rows(sections)
        self._needs.set_rows(needs)
        self._group_needs(e, needs)
        self._fixes.set_rows(fixes)
        self._rescan.set_rows(rescan)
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

    def _unexported_count(self) -> int:
        return sum(1 for e in list(self._entries) if e.has_plan and e.unexported)

    def _unexported_text(self) -> str:
        n = self._unexported_count()
        if not n:
            return ""
        return (f"{_plural(n, 'book')} {'has' if n == 1 else 'have'} changes not exported yet. "
                "Closing loses them: close anyway?" if self._keep is None else
                f"{_plural(n, 'book')} {'has' if n == 1 else 'have'} changes not exported yet, and Split+ could not "
                "save them for next time (is the disk full?). Closing loses them: close anyway?")

    @Slot(result=bool)
    def keepOpenBooks(self) -> bool:
        """Closing: the open books and every change are safely kept for next time (else the window asks)."""
        return self._keep is not None and self._keep.save()

    def bring_back_books(self) -> None:
        if self._keep is not None:
            self._keep.bring_back()

    # exported, and nothing changed since: these can all leave the list in one go
    exportedCount = _p(lambda s: len(s._finished()), int)

    def _finished(self) -> list[BookEntry]:
        return [e for e in list(self._entries) if e.has_plan and e.exported_to and not e.unexported
                and e.uid != self._export_uid]

    @Slot()
    def removeExportedBooks(self) -> None:
        """Every exported book with no change since leaves the list (nothing of his is lost: History has them)."""
        gone = self._finished()
        for e in gone:
            self.removeBook(self._entries.index(e))
        if gone:
            self.message.emit(f"{_plural(len(gone), 'exported book')} removed from the list. The files stay, and "
                              "History still lists them.")

    def _parts_text(self) -> str:
        e = self._entry()
        if not e or e.join is None:
            return ""
        return "Joined from: " + ", ".join(Path(p).name for p in e.join.parts)

    # ---- books joined from parts -----------------------------------------
    def joined_dir(self) -> Path:
        return self._joined_dir

    def joined_in_use(self) -> list[str]:
        """Working copies of joined books still in the list (never deleted while listed), and the
        one a "Join sets" run is writing now."""
        keep = [e.plan.pdf_path for e in self._entries if e.join is not None or e.restoring is not None]
        if self.joinSetsVm.working_path:
            keep.append(self.joinSetsVm.working_path)
        return keep

    def _clear_joined(self, base: Path, keep: list[str], queued: float | None = None) -> None:
        try:
            joinparts.clear_cache(base=base, keep=keep, older_than=queued)
        except Exception:  # noqa: BLE001  tidying must never stop anything
            log.exception("joined working copies not cleared")

    def _home_of(self, pdf_path: str) -> str:
        """For a joined book, the path it would have beside its parts (<parts folder>\\<joined name>.pdf):
        its outputs, "beside the book", the history and the rescan list's folder all use that, never
        Split+'s working folder. Any other book: the path itself."""
        key = os.path.normcase(os.path.abspath(str(pdf_path)))
        for e in self._entries:
            if e.join is not None and os.path.normcase(os.path.abspath(e.plan.pdf_path)) == key:
                return str(Path(e.join.parts[0]).parent / Path(pdf_path).name)
        return str(pdf_path)

    def add_joined(self, jb, parts: list[str]) -> BookEntry | None:
        """A join finished: the joined book takes the parts' place in the list (a part being exported
        stays) and is analysed like any book."""
        path = str(jb.path)
        if any(os.path.normcase(e.plan.pdf_path) == os.path.normcase(path) for e in self._entries):
            self.message.emit(f"'{Path(path).stem}' is already in the list.")
            return None
        keys = {os.path.normcase(os.path.abspath(p)) for p in parts}
        # joined now, so not offered for joining again (a part that stays in the list would be)
        self._join_dismissed.add(frozenset(os.path.normcase(p) for p in parts))
        kept: list[str] = []
        for i in range(len(self._entries) - 1, -1, -1):
            x = self._entries[i]
            if x.join is None and os.path.normcase(os.path.abspath(x.plan.pdf_path)) in keys \
                    and x.uid != self._export_uid:
                if (x.has_plan and x.unexported) or x.restoring is not None:
                    kept.insert(0, x.name)       # his work is in it: only he takes it off the list
                else:
                    self.removeBook(i)
        self._join_suggest = []
        e = BookEntry(Path(path).stem, BookPlan(path, "", 0), progress=0.0, state=BookState.QUEUED,
                      stage="Waiting for its turn")
        e.join = jb
        self._entries.append(e)
        self._start(e)
        log.info("joined book added", extra={"parts": len(parts), "pages": jb.total_pages})
        self.selectBook(len(self._entries) - 1)
        self.message.emit(f"Joined {len(parts)} parts into '{e.name}' ({jb.total_pages} pages). "
                          "Its chapters are being found now."
                          + (f" {_in_quotes(kept)} {'has' if len(kept) == 1 else 'have'} changes not exported, "
                             f"so {'it stays' if len(kept) == 1 else 'they stay'} in the list." if kept else ""))
        return e

    def _suggest_joins(self) -> None:
        """Offer to join parts in the list: files named ..._P1, ..._P2 (same folder), or two books in one
        folder whose printed page numbers carry on from one to the next. Never joined without his click."""
        plain = [e for e in self._entries if e.join is None and e.state != BookState.FAILED]
        found: list[str] = []
        for grp in joinparts.suggest_groups([e.plan.pdf_path for e in plain]):
            if frozenset(os.path.normcase(p) for p in grp) not in self._join_dismissed:
                found = list(grp)
                break
        if not found:
            checked = [e for e in plain if e.report is not None and getattr(e.report, "page_labels", None)]
            for a in checked:
                for b in checked:
                    if a is b or Path(a.plan.pdf_path).parent != Path(b.plan.pdf_path).parent:
                        continue
                    pair = [a.plan.pdf_path, b.plan.pdf_path]
                    if frozenset(os.path.normcase(p) for p in pair) in self._join_dismissed:
                        continue
                    if pages_continue(a.report.page_labels, b.report.page_labels):
                        found = pair
                        break
                if found:
                    break
        if found != self._join_suggest:
            self._join_suggest = found
            self.stateChanged.emit()

    @Slot()
    def acceptJoinSuggestion(self) -> None:
        """Open the join dialog with the suggested parts (he still sees the order and the joins)."""
        if self._join_suggest:
            self.joinVm.open_paths(list(self._join_suggest), keep_order=True)

    @Slot()
    def dismissJoinSuggestion(self) -> None:
        if self._join_suggest:
            self._join_dismissed.add(frozenset(os.path.normcase(p) for p in self._join_suggest))
            self._join_suggest = []
            self._suggest_joins()
            self.stateChanged.emit()

    @Slot()
    def saveJoinedBook(self) -> None:
        """Copy the joined book beside its parts as one PDF (a new name if one is there; never overwrites)."""
        e = self._entry()
        if not e or e.join is None:
            return
        if self._saving_joined:
            self.message.emit("The joined book is already being saved.")
            return
        src, dest = e.plan.pdf_path, Path(e.join.parts[0]).parent
        self._saving_joined = True
        self.stateChanged.emit()

        def job():
            try:
                out = joinparts.save_joined(src, dest)
                text, folder = f"Joined book saved: {out}", str(out.parent)
            except Exception as ex:  # noqa: BLE001
                log.exception("joined book not saved", extra={"book": src})
                text, folder = f"The joined book could not be saved: {ex}", ""

            def done():
                self._saving_joined = False
                self.message.emit(text)
                self.stateChanged.emit()
                if folder and self.settings.open_after_export:
                    try:
                        self._open_folder(folder)
                    except Exception:  # noqa: BLE001
                        log.exception("folder not opened")
            self._post(done)

        self._intake.submit(job)

    savingJoined = _p(lambda s: s._saving_joined, bool)

    def _duplicate_text(self) -> str:
        e = self._entry()
        info = e.duplicate if e else None
        if info is None:
            return ""
        text = f"'{e.name}' is {info.message}."
        if getattr(info, "also", ""):
            text += f" It was also {info.also}."
        return text

    def _book_message(self) -> str:
        e = self._entry()
        if not e:
            return ""
        if e.state == BookState.FAILED:
            return e.error
        if e.state == BookState.CANCELLED:
            return "You stopped it before this book's chapters were found."
        if e.state == BookState.HELD:
            return self._duplicate_text()
        return ""

    def _out_dir_for(self, pdf_path: str, options):
        """Where an export of this book goes, and the options to use (COC folders when on).
        No folder chosen = beside the book: <book folder>\\<book name>\\ (his choice, 7 Dec 2026).
        The COC tree is not added there: the book already sits in its own class/type folder.
        A book joined from parts counts as sitting beside its parts (see _home_of)."""
        if self._whole_entry(pdf_path) is not None:
            # a chapter file split later: its parts always go to a new folder beside it, named
            # like it; its pages are copied as they are (re-saving them would lower their
            # quality a second time); no index (2.4)
            return Path(pdf_path).parent, dataclasses.replace(
                options, book_subfolder=True, whole_file=True, book_name=Path(pdf_path).stem,
                preset=Preset.LOSSLESS, index_file=False)
        pdf_path = self._home_of(pdf_path)
        if not self.settings.output_dir:
            return Path(pdf_path).parent, dataclasses.replace(options, book_subfolder=True)
        root = Path(self.settings.output_dir)
        if self.settings.coc_folders and parse_coc_name(pdf_path):
            return coc_export_target(pdf_path, root, mirror_tree=True, options=options)
        return root, options

    def _whole_entry(self, pdf_path: str) -> BookEntry | None:
        """The listed chapter file (split into parts) at this path, if it is one."""
        key = os.path.normcase(os.path.abspath(pdf_path))
        return next((x for x in self._entries if x.whole_file
                     and os.path.normcase(os.path.abspath(x.plan.pdf_path)) == key), None)

    def _book_dir_for(self, pdf_path: str, options) -> Path:
        """The folder the exporter will write this book into (as export_book computes it)."""
        out_dir, opts = self._out_dir_for(pdf_path, options)
        if not opts.book_subfolder:
            return Path(out_dir)
        return Path(out_dir) / naming.safe_name(opts.book_name or Path(pdf_path).stem, "Book")

    def _resolve_existing(self, pdf_path: str, options, choice: str):
        """(out_dir, options) after the "already split here" rule: keep = a free "<book> (2)" folder,
        replace = same-named files are overwritten, missing = only the files not there any more are
        written; anything else = as is."""
        out_dir, opts = self._out_dir_for(pdf_path, options)
        book_dir = self._book_dir_for(pdf_path, options)
        if choice in ("replace", "missing"):
            return out_dir, dataclasses.replace(opts, overwrite=True, only_missing=choice == "missing")
        if choice == "keep" and _has_files(book_dir):
            n = 2
            while _has_files(book_dir.with_name(f"{book_dir.name} ({n})")) or \
                    book_dir.with_name(f"{book_dir.name} ({n})").is_file():
                n += 1
            return book_dir.with_name(f"{book_dir.name} ({n})"), dataclasses.replace(opts, book_subfolder=False)
        return out_dir, opts

    def _export_target_text(self) -> str:
        e = self._entry()
        if not e:
            return os.path.normpath(self.settings.output_dir) if self.settings.output_dir \
                else "A folder beside each book"
        out_dir, opts = self._out_dir_for(e.plan.pdf_path, self.settings.export_options())
        if opts.book_subfolder:
            out_dir = out_dir / Path(e.plan.pdf_path).stem
        return os.path.normpath(str(out_dir))

    def _problem(self) -> str:
        e = self._entry()
        if not e or not e.has_plan:
            return ""
        probs = e.plan.check()
        return ("The plan has a problem: " + probs[0]) if probs else ""

    @staticmethod
    def _hand_parts(e: BookEntry) -> int:
        """A chapter file: how many part files his lines make (fewer than 2 = nothing to write),
        without those he left out."""
        secs = [s for s in e.plan.sections if s.included]
        n, out = partsout.files_left(secs[0], True) if len(secs) == 1 else (0, 0)
        return n - out

    def _parts_out(self, e: BookEntry) -> int:
        """The parts he left out, in the chapters the export writes."""
        return sum(partsout.files_left(s, True if e.whole_file else None, self._whole_pages(e))[1]
                   for s in e.plan.sections if s.included)

    # ---- parts left out of the export: one check for every change (24 Dec 2026) --------
    def _left_how(self, e: BookEntry) -> partsout.How:
        return partsout.How(e.plan.page_edits, e.whole_file, self.settings.mid_page == MidPage.CROP.value,
                            bool(self.settings.include_front_matter))

    def _keep_left_out(self, e: BookEntry, moved: object = None) -> None:
        """Called whenever the screen is brought up to date, so after EVERY change to the plan, his or
        not: puts the "left out" marks right (partsout.settle) and tells him of pages that went from
        exported to left out or back. The edits themselves need not know of it; the exceptions say so:
        line_moved (he moves that part's own edge) and left_out_as_is (Undo, his own toggle)."""
        if not e.has_plan:
            return
        if e.left_was is not None and e.left_was.plan is not e.plan:     # analysed again: another plan altogether
            self.left_out_as_is(e)
        was, how, stack = e.left_was, self._left_how(e), self._undo.get(e.uid)
        secs, step = e.plan.sections, stack[-1] if stack else None
        if was is None:
            if partsout.any_mark(secs):          # just left out by him, or a book put back: as it is
                e.left_was = self._left_now(e, partsout.State.of(secs, how), step)
            return
        # a page he turned, moved or replaced: that Undo step holds no chapters. If a mark goes, it must
        keep = copy.deepcopy(secs) if step is not None and step is not was.step and step[0] is None else None
        searching = not e.parts_done or e.parts_running or e.turns_checking
        now, did = partsout.settle(was, secs, how, moved, searching, e.left_given)
        if did["changed"] and keep is not None:
            stack[-1] = step = (keep, *step[1:])
        told = e.left_told or {"was": was, "taken": 0, "quiet": [], "gone": [], "his": False}
        told["now"], told["taken"] = now, told["taken"] + did["taken"]
        told["quiet"], told["gone"] = told["quiet"] + did["quiet"], told["gone"] + did["gone"]
        told["his"] = told["his"] or (step is not None and step is not was.step)
        e.left_told = told
        e.left_was = self._left_now(e, now, step) if now.any else None
        if not self._shut and not self._say_timer.isActive():
            self._say_timer.start()

    @staticmethod
    def _left_now(e: BookEntry, state: partsout.State, step: object) -> partsout.State:
        state.plan, state.step, state.first_look = e.plan, step, not e.parts_done
        if e.parts_done:
            e.left_given = []
        return state

    def line_moved(self, line: object) -> None:
        """The edit about to be shown moves this part line itself (or lines of this chapter, a hair, to
        a white gap): a part left out that ends or begins there takes the pages he gives it."""
        self._line_moved = line

    def left_out_as_is(self, e: BookEntry) -> None:
        """What is left out now is so because he said it (his toggle), or a plan of before was put
        back exactly (Undo, Redo, Review's Cancel): nothing is altered and nothing said."""
        e.left_was = e.left_told = None

    def _look_at_moves(self, e: BookEntry) -> None:
        """After EVERY change to the plan: do his moved and replaced pages still fit it? A start or a
        part line put among them made the export refuse, and he first heard of it there (26 Dec
        2026). Asks the exporter itself; books with no such pages are not looked at."""
        if not e.has_plan or not (e.plan.page_edits.orders or e.plan.page_edits.replaced):
            e.moves_off, e.moves_say = ("", ""), False
            return
        try:
            o = self.settings.export_options()
            alone = dataclasses.replace(o, subsection_files=False, drawn_parts=False)
            there = self._book_dir_for(e.plan.pdf_path, o)
            chapters = page_edits_refused(e.plan, alone, there)
            now = (chapters or (page_edits_refused(e.plan, dataclasses.replace(o, subsection_files=True), there)
                                if self._parts_chosen(e) else ""), chapters)
        except Exception:  # noqa: BLE001  the export looks again and says it
            log.exception("moved pages not checked", extra={"book": e.name})
            now = ("", "")
        if now[0] and now[0] != e.moves_off[0]:
            e.moves_say = True
            if not self._shut and not self._say_timer.isActive():
                self._say_timer.start()
        elif not now[0]:
            e.moves_say = False
        e.moves_off = now

    def _heard(self, text: str) -> None:
        self._said = text
        if not self._shut and not self._say_timer.isActive():
            self._say_timer.start()

    @staticmethod
    def left_words(e: BookEntry) -> str:
        """What there is to tell of parts left out since the last notice (told once)."""
        told, e.left_told = e.left_told, None
        if told is None or not e.has_plan:
            return ""
        back, gone = partsout.changes(told["was"], told["now"], told["quiet"])
        return partsout.words(back, gone, told["gone"], told["taken"])

    def _say_left_out(self) -> None:
        """When the edit is done and has said its own word: the pages that went from exported to left
        out or back, in the SAME notice (a second one hides the first)."""
        first, self._said = self._said, ""
        for e in self._entries:
            told = e.left_told
            text = self.left_words(e)
            if not text:
                continue
            if self._entry() is not e:
                text = f"In '{e.name}': {text}"
            elif not first and told["his"]:
                text += " Ctrl+Z undoes it."
            first = f"{first} {text}" if first else text
            self.message.emit(first)
        for e in self._entries:
            say, e.moves_say = e.moves_say, False
            if not say or not e.has_plan:
                continue
            what = "this book" if e.moves_off[1] else "this book's chapters + parts"
            text = f"{e.moves_off[0]} Until then {what} cannot be exported."
            if self._entry() is not e:
                text = f"In '{e.name}': {text}"
            first = f"{first} {text}" if first else text
            self.message.emit(first)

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

    def _files_to_write(self, e: BookEntry) -> tuple[int, int]:
        """(chapter files the export writes, ticked front-matter sections it leaves out).

        Mirrors exporter.export's `chosen` / `used_in_combined` so the Export button
        counts what comes out (audit #4: "Export 7 PDFs" wrote 6). Screen side only;
        tests/test_audit_fixes.py checks it against the real exporter's output.
        Parts-as-files and size-cap pieces are extra files on top of these.
        """
        secs = e.plan.sections
        front_on = bool(self.settings.include_front_matter)
        chosen = [i for i, s in enumerate(secs)
                  if s.included and (s.kind != SectionKind.FRONT_MATTER or front_on)]
        front_off = sum(1 for s in secs
                        if s.included and s.kind == SectionKind.FRONT_MATTER and not front_on)
        used: set[int] = set()
        if self.settings.paper_layout == "combined":
            for i in chosen:
                if secs[i].kind == SectionKind.SAMPLE_PAPER and secs[i].paired_with in chosen:
                    used.add(secs[i].paired_with)
        return len([i for i in chosen if i not in used]), front_off

    # ---- the step bar (1 Check, 2 Export) ------------------------------
    def _part_files_to_write(self, e: BookEntry, all_parts: bool | None = None) -> int:
        """The part files the export writes beside the chapters, as the exporter decides them
        (its _build_jobs: chapters only; all_parts None = what Ctrl+E writes, as _options says).
        tests/test_step_bar.py checks it against the real exporter."""
        on = self._parts_chosen(e) if all_parts is None else all_parts
        n = 0
        for s in e.plan.sections:
            if s.included and s.kind == SectionKind.CHAPTER and (on or any(x.by_hand for x in s.subsections)):
                k, out = partsout.files_left(s, None if on else True, self._whole_pages(e))
                n += k - out
        return n

    def _whole_pages(self, e: BookEntry):
        """The rescanned pages, where a guess begins with the page (chapter_parts' rescans); none when
        shared pages are not cut at all ("whole in both"), as the exporter has it."""
        return e.plan.page_edits.replaced if self.settings.mid_page == MidPage.CROP.value else ()

    def _parts_chosen(self, e: BookEntry | None) -> bool:
        """The blue button (and Ctrl+E) is "chapters + parts": he asked for parts as files,
        or he drew part lines in this book."""
        return self._can_make_parts(e) and (bool(self.settings.subsection_files) or any(
            s.included and not s.whole and x.by_hand for s in e.plan.sections if s.kind == SectionKind.CHAPTER for x in s.subsections))

    @staticmethod
    def _can_make_parts(e: BookEntry | None) -> bool:
        """Only chapters are cut into parts: a book of papers alone has nothing to choose."""
        return bool(e and e.has_plan and not e.whole_file
                    and any(s.kind == SectionKind.CHAPTER for s in e.plan.sections))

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

    def _export_words(self, parts: bool) -> str:
        """The two export buttons, with how many PDFs each writes."""
        e = self._entry()
        if not e or not e.has_plan:
            return "Export"
        if e.whole_file:
            return self._export_label()
        n = self._files_to_write(e)[0]
        if not self._can_make_parts(e):
            return f"Export papers ({n})"
        if not parts:
            return f"Export chapters ({n})"
        k = self._part_files_to_write(e, True)
        return f"Export chapters + parts ({n + k})" if k else "Export chapters + parts"

    def _export_parts_tip(self) -> str:
        """What "Export chapters + parts" makes, or why there is nothing for it to make."""
        e = self._entry()
        if not self._can_make_parts(e):
            return ""
        n = self._part_files_to_write(e, True)
        out = self._parts_out(e)
        if not n:
            return ("The parts are still being looked for." if e.parts_running else
                    f"Every part of this book is left out of the export ({out})." if out else
                    "The parts of this book could not be looked for. In Review (F9) you can click where "
                    "each part begins." if getattr(e, "parts_failed", False) else
                    "No parts found in this book. In Review (F9) you can click where each part begins.")
        unsure = sum(1 for s in e.plan.sections if s.included and s.kind == SectionKind.CHAPTER
                     and not s.hand_only and not s.whole
                     for x in s.subsections if x.certainty == Certainty.CHECK and not x.by_hand and x.cut
                     and not x.left_out)
        return (f"{_plural(n, 'part file')} too (theory, MCQs, exercises…), in a folder for each chapter."
                + (f" {_plural(out, 'part')} left out." if out else "")
                + (f" Split+ is not sure of {_plural(unsure, 'part')}: they join the questions in step 1." if unsure else ""))

    def _can_export_parts(self) -> bool:
        e = self._entry()
        return bool(self._can_make_parts(e) and (e.parts_running or self._part_files_to_write(e, True)))

    def _book_export_done(self) -> bool:
        """This plan is written: no edit since."""
        e = self._entry()
        return bool(e and e.has_plan and e.exported_to and not e.unexported)

    def _exported_text(self) -> str:
        """The line under the buttons after an export: what was written."""
        e = self._entry()
        if not self._book_export_done():
            return ""
        return ("Parts" if e.whole_file else "Papers" if not self._can_make_parts(e)
                else "Chapters and parts" if e.exported_parts else "Chapters") + " exported"

    def _export_label(self) -> str:
        """The ribbon's Export button (Ctrl+E): what the blue button of the bar writes, in all."""
        e = self._entry()
        if e and e.has_plan and e.whole_file:
            n = self._hand_parts(e)
            return f"Export {n} parts" if n else "Export parts"
        n = self._files_to_write(e)[0] + self._part_files_to_write(e) if e and e.has_plan else 0
        return f"Export {n} PDF" + ("" if n == 1 else "s") if n else "Export"

    def _export_blocker(self, e: BookEntry | None = None) -> str:
        """'' when the book (default: the selected one) can be exported now, else why not."""
        e = e or self._entry()
        if not e or not e.has_plan:
            return "Pick a book whose chapters have been found."
        if self._export_uid:
            return "An export is already running."
        if not any(s.included for s in e.plan.sections):
            return "No sections are ticked for export."
        if not e.whole_file and self._files_to_write(e)[0] == 0:
            return ("Only the front matter is ticked, and front matter is not written "
                    "(tick Front matter too under Output > More).")
        if e.plan.check():
            return "The plan has a problem: " + e.plan.check()[0]
        if e.moves_off[1]:                # (refused with the parts only: "Export chapters" still works)
            return e.moves_off[1]
        if e.whole_file and not self._hand_parts(e) and self._parts_out(e):
            return ("Every part of this chapter file is left out, so there is nothing to write: "
                    "put one back in the export first.")
        if e.whole_file and not self._hand_parts(e):
            return ("Draw a line where each part of this chapter file begins first "
                    "(Review, F9). The file itself is never changed.")
        return ""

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

    # ---- books -------------------------------------------------------
    def set_entries(self, entries: list[BookEntry]) -> None:
        """Replace the whole list (demo mode and screenshots)."""
        self._entries = list(entries)
        self._book, self._sel = (0 if self._entries else -1), -1
        self._fix = self._need = -1
        self._page = 0
        self._refresh_plan()
        self.selectedSectionChanged.emit()

    @Slot(int)
    def selectBook(self, i: int) -> None:
        if i == self._book or not -1 <= i < len(self._entries):
            return
        self._book = i
        self._sel = -1
        self._fix = self._need = -1
        self._page = 0
        self._picked, self._anchor = set(), 0
        if 0 <= i < len(self._entries):
            self._entries[i].learned_seen = True
        self._refresh_plan()
        self.selectedSectionChanged.emit()

    @Slot(int)
    def selectSection(self, i: int) -> None:
        self._sel = i
        self.partRowsVm.clear()          # the chapter itself is in front, not a part of it
        s = self._section()
        if s:
            self._page = s.start_page
            self.pageSelectionChanged.emit()
        self.selectedSectionChanged.emit()

    @Slot(int)
    def selectPage(self, page: int) -> None:
        """The page the Pages tab acts on (a click on a page picture)."""
        e = self._entry()
        if e and e.has_plan and 1 <= page <= e.plan.page_count:
            self._page = page
            self.pageSelectionChanged.emit()

    @Slot(int)
    def selectFix(self, i: int) -> None:
        e = self._entry()
        if e and e.has_plan and 0 <= i < len(e.plan.fixes):
            self._fix = i
            self._page = e.plan.fixes[i].page
            self.pageSelectionChanged.emit()

    @Slot()
    def closeFix(self) -> None:
        """Fixed for you: back from one fix to what was checked."""
        self._fix = -1
        self.pageSelectionChanged.emit()

    @Slot(int)
    def selectNeed(self, i: int) -> None:
        rows = self._needs.rows
        if not 0 <= i < len(rows):
            return
        self._need = i
        row = rows[i]
        if row["kind"] in ("section", "part") or (row["kind"] == "suggestion" and row["sectionIndex"] >= 0):
            self.selectSection(row["sectionIndex"])
        if row["kind"] != "section":
            self._page = row["page"]
        self.pageSelectionChanged.emit()

    @Slot(int)
    def selectEntryOffset(self, step: int) -> None:
        """Next / previous book in the order the left panel shows them."""
        order = [r["entryIndex"] for r in self._books.rows]
        if not order:
            return
        pos = order.index(self._book) if self._book in order else -1
        self.selectBook(order[max(0, min(len(order) - 1, pos + step))])

    @Slot(int)
    def selectSectionOffset(self, step: int) -> None:
        n = self.sectionCount
        if n:
            self.selectSection(max(0, min(n - 1, (self._sel if self._sel >= 0 else -1) + step)))

    @Slot("QVariantList")
    def addUrls(self, urls: list) -> None:
        """From the file picker or a drop: keep the PDFs, say what was skipped. A file Split+
        exported (its record lists it) opens as a chapter file to split into parts."""
        self._add_urls(urls, None)

    @Slot("QVariantList")
    def addChapterFiles(self, urls: list) -> None:
        """"Split a chapter file…": each PDF opens as ONE chapter, straight into the parts
        editor; its parts go to a new folder beside it and the file itself is only read."""
        self._add_urls(urls, True)

    def _add_urls(self, urls: list, whole: bool | None) -> None:
        paths, skipped = [], []
        for u in urls:
            p = QUrl(u).toLocalFile() if not isinstance(u, QUrl) else u.toLocalFile()
            if not p and isinstance(u, str) and os.path.isabs(u):
                p = u
            if p and p.lower().endswith(".pdf") and os.path.isfile(p):
                paths.append(p)
            else:
                skipped.append(os.path.basename(p) if p else str(u))
        if paths and not self._demo:
            self._remember_add_dir(os.path.dirname(paths[0]))
        if skipped:
            self.message.emit(f"Only PDF files can be added; skipped {', '.join(skipped[:3])}"
                              + (" …" if len(skipped) > 3 else "") + ".")
        self.add_paths(paths, whole=whole)

    def add_paths(self, paths: list[str | Path], chosen: bool = False,
                  whole: bool | None = None) -> list[BookEntry]:
        """Add books and start their analysis in the background. Returns the new entries.

        Each is first checked against the list and the split history (on the
        intake thread); a likely duplicate waits for "Add anyway" or "Skip".
        `chosen`: he already picked these from a folder scan that showed their
        duplicate status, so they are not asked about again.
        `whole` (2.4): True = open each as a chapter file to split into parts; False = as a
        book; None = a chapter file when Split+'s own record lists it (one it exported)."""
        if self._demo:
            self.message.emit("Demo mode: books cannot be added. Start Split+ without --demo.")
            return []
        known = {os.path.normcase(os.path.abspath(e.plan.pdf_path)) for e in self._entries}
        added: list[BookEntry] = []
        self._add_batches += 1
        for p in paths:
            p = os.path.abspath(str(p))
            key = os.path.normcase(p)
            if key in known:
                self.message.emit(f"'{Path(p).name}' is already in the list.")
                if len(paths) == 1:         # opened from Explorer, say: show it
                    self.selectBook(next(i for i, e in enumerate(self._entries)
                                         if os.path.normcase(os.path.abspath(e.plan.pdf_path)) == key))
                continue
            known.add(key)
            e = BookEntry(Path(p).stem, BookPlan(p, "", 0), progress=0.0, state=BookState.QUEUED,
                          stage="Waiting for its turn", check_duplicates=not chosen,
                          whole_file=bool(whole), detect_whole=whole is None, batch=self._add_batches,
                          added_at=self._at_work())
            self._entries.append(e)
            added.append(e)
            self._start(e)
        if added:
            log.info("books added", extra={"count": len(added)})
            if self._entry() is None:
                self.selectBook(len(self._entries) - len(added))
            else:
                self._refresh_plan()
            self._suggest_joins()
        return added

    @Slot(int)
    def removeBook(self, i: int) -> None:
        if not 0 <= i < len(self._entries):
            return
        e = self._entries[i]
        if e.uid == self._export_uid:
            self.message.emit("This book is being exported. Cancel the export first.")
            return
        e.analyse_cancel.set()
        e.quality_cancel.set()
        e.generation += 1
        del self._entries[i]
        if e.join is not None:   # its working copy is not needed any more (his parts are not touched)
            base, keep, queued = self._joined_dir, self.joined_in_use(), time.time()
            self._intake.submit(lambda: self._clear_joined(base, keep, queued))
        if self._join_suggest:
            self._suggest_joins()
        if self.provider:
            self.provider.forget(e.uid)
        if i < self._book:
            self._book -= 1
        elif i == self._book:
            self._book = min(i, len(self._entries) - 1)
            self._sel = -1
            self._fix = self._need = -1
            self._page = 0
        self._refresh_plan()
        self.selectedSectionChanged.emit()

    @Slot()
    def removeSelectedBook(self) -> None:
        if self._entry() is not None:
            self.askRemoveBook(self._book)

    @Slot(int)
    def askRemoveBook(self, i: int) -> None:
        """What his Remove (button, Ctrl+W, menus) does: a book with edits not exported yet is asked
        about first (removing it loses them without a word, 2.5 A1); any other book goes at once.
        removeBook itself stays unasked: joins and "Skip it" use it for books with nothing of his."""
        if not 0 <= i < len(self._entries):
            return
        e = self._entries[i]
        if e.restoring is not None and e.restoring.get("unfinished"):      # not read back yet (review, 19 Dec 2026)
            self.removeAsked.emit(e.uid, f"Remove “{book_short(e.name)}” from the list? Your changes to it from last "
                                         "time are not exported and will be lost. The PDF is not touched.")
            return
        if e.has_plan and e.unexported and e.uid != self._export_uid:
            n = bookstate.count(e, self._undo.get(e.uid, []), self._redo.get(e.uid, []))
            self.removeAsked.emit(e.uid, f"Remove “{book_short(e.name)}” from the list? Your {_plural(n, 'change')} "
                                         "to it are not exported and will be lost. The PDF is not touched.")
            return
        self.removeBook(i)

    @Slot(int)
    def confirmRemoveBook(self, uid: int) -> None:
        """He answered Remove: the book asked about goes (found by uid: the list may have moved)."""
        for i, e in enumerate(self._entries):
            if e.uid == uid:
                self.removeBook(i)
                return

    # ---- the book list's right-click menu: Show in folder / Re-analyse / Remove from the list ----
    # Opens Explorer with a file selected; tests set a stand-in on the instance so no window appears.
    reveal_file: Callable[[str], None] | None = None

    @Slot(int, result="QVariantMap")
    def bookActions(self, i: int) -> dict:
        """What the menu of book i may do right now. Re-analyse follows the ribbon's rule (not while
        an export runs, not for a book held as a likely copy); Remove follows removeBook's."""
        if not 0 <= i < len(self._entries):
            return {"show": False, "reanalyse": False, "remove": False}
        e = self._entries[i]
        return {"show": True,
                "reanalyse": not self._export_uid and e.state != BookState.HELD,
                "remove": e.uid != self._export_uid}

    @staticmethod
    def _explorer_select(path: str) -> None:
        import subprocess
        subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')

    @Slot(int)
    def showBookInFolder(self, i: int) -> None:
        """Explorer with the book's PDF selected. A joined book: the saved joined PDF beside its parts
        if he saved one, else its first part (Split+'s working copy is never shown)."""
        if not 0 <= i < len(self._entries):
            return
        e = self._entries[i]
        if e.join is not None:
            home = self._home_of(e.plan.pdf_path)
            target = home if os.path.isfile(home) else next(
                (str(p) for p in e.join.parts if os.path.isfile(p)), "")
        else:
            target = e.plan.pdf_path if os.path.isfile(e.plan.pdf_path) else ""
        if not target:
            self.message.emit(f"'{e.name}' is not where it was: it may have been moved, renamed or deleted.")
            return
        try:
            (self.reveal_file or self._explorer_select)(target)
        except Exception as ex:  # noqa: BLE001  a failed Explorer must not stop anything
            log.exception("show in folder failed")
            self.message.emit(f"The folder could not be opened: {ex}")

    @Slot(int)
    def reanalyseBook(self, i: int) -> None:
        """Re-analyse book i (selected first), as the ribbon's Re-analyse does for the selected one."""
        if not 0 <= i < len(self._entries):
            return
        e = self._entries[i]
        if self._export_uid:
            self.message.emit("A book is being exported. Wait for it to finish first.")
            return
        if e.state == BookState.HELD:
            self.message.emit("This book looks like a copy. Choose Add anyway or Skip it first.")
            return
        self.selectBook(i)
        self.reanalyse()

    @Slot()
    def addAnyway(self) -> None:
        """A book held as a likely duplicate: analyse it after all."""
        e = self._entry()
        if e and e.state == BookState.HELD:
            e.check_duplicates = False
            self._start(e)
            self._refresh_plan()

    @Slot()
    def skipHeld(self) -> None:
        """A book held as a likely duplicate: take it off the list (the PDF is not touched)."""
        e = self._entry()
        if e and e.state == BookState.HELD:
            self.removeBook(self._book)

    @Slot()
    def cancelAnalysis(self) -> None:
        e = self._entry()
        if e and e.state in (BookState.QUEUED, BookState.ANALYSING) and e.restoring is None:
            e.analyse_cancel.set()
            e.stage = "Stopping…"
            self._refresh_plan()

    @Slot()
    def reanalyse(self) -> None:
        """Ribbon / F5 / the book menu / "Analyse again". Finding the chapters again replaces
        the plan, so changes not exported yet are asked about first (they were lost without a
        word before 2.6: "EVERY SCREEN, EVERY TIME" rule 5, found 10 Dec 2026)."""
        e = self._entry()
        if not e:
            return
        if e.uid == self._export_uid:
            self.message.emit("This book is being exported. Wait for it to finish first.")
            return
        if e.restoring is not None:              # its work from last time is on its way (review, 19 Dec 2026)
            self.message.emit(f"'{e.name}' is still being opened where you left off. Try again in a moment.")
            return
        if e.has_plan and e.unexported:
            n = bookstate.count(e, self._undo.get(e.uid, []), self._redo.get(e.uid, []))
            self.reanalyseAsked.emit(e.uid, f"Find the chapters of “{book_short(e.name)}” again? Your "
                                            f"{_plural(n, 'change')} to it are not exported and will be lost. "
                                            "The PDF is not touched.")
            return
        self._reanalyse_now(e)

    @Slot(int)
    def confirmReanalyse(self, uid: int) -> None:
        """He answered Analyse again: that book (found by uid) is analysed again, changes dropped."""
        for i, e in enumerate(self._entries):
            if e.uid == uid and not self._exporting_now(e):
                if self._book != i:
                    self.selectBook(i)
                self._reanalyse_now(e)
                return

    def _reanalyse_now(self, e: BookEntry) -> None:
        if e.restoring is not None:
            return
        e.analyse_cancel.set()
        e.quality_cancel.set()
        self._sel = -1
        self._start(e)
        self._refresh_plan()
        self.selectedSectionChanged.emit()

    # ---- background: open, analyse, check pages -------------------------
    def _start(self, e: BookEntry) -> None:
        e.generation += 1
        gen = e.generation
        e.analyse_cancel = threading.Event()
        e.quality_cancel = threading.Event()
        e.state, e.progress, e.stage, e.error = BookState.QUEUED, 0.0, "Waiting for its turn", ""
        e.quality_running, e.quality_done, e.quality_progress = False, False, 0.0
        e.page_doubts = []
        e.report, e.parts_running, e.parts_done = None, False, False
        e.guess_turns, e.turns_checking = {}, False
        e.parts_seen = []
        e.chapters_seen = []
        e.page_asked, e.suggestions_said = [], []
        e.recalled = e.recalled_aside = None
        e.part_pages, e.answered, e.unanswered = {}, [], []
        e.exported_to = ""
        e.table_used = e.table_kept = False       # found again: the contents page counts again (audit 2.9 B8)
        e.parts_failed = False
        others = [x.plan.pdf_path for x in self._entries if x is not e] if e.check_duplicates else None
        lib = self.library() if e.check_duplicates else None
        self._intake.submit(lambda: self._intake_job(e, gen, others, lib))

    def _post(self, fn: Callable[[], None]) -> None:
        self._bridge.post(fn)

    def _intake_job(self, e: BookEntry, gen: int, others: list[str] | None = None,
                    lib: Library | None = None) -> None:
        """Quick look at the file (worker thread): page count and fingerprint, or why it cannot be
        read; then, unless he already chose it, is it a copy of a listed book or split before?"""
        path = e.plan.pdf_path
        try:
            fp = fingerprint(path)
            with pymupdf.open(path) as doc:
                if doc.needs_pass:
                    raise _Unreadable("it is password-protected")
                if not doc.is_pdf:
                    raise _Unreadable("it is not a PDF")
                n = doc.page_count
                repaired = bool(doc.is_repaired)
            if n == 0:
                raise _Unreadable("it has no pages")
        except _Unreadable as ex:
            msg = f"'{Path(path).name}' cannot be split: {ex}."
            self._post(lambda: self._failed(e, gen, msg))
            return
        except Exception as ex:
            log.warning("book could not be opened", extra={"book": path, "why": str(ex)})
            msg = (f"'{Path(path).name}' could not be opened as a PDF ({ex}). "
                   "Is it still being downloaded, or open in another program?")
            self._post(lambda: self._failed(e, gen, msg))
            return

        try:
            kept = self._keep.waiting(fp) if self._keep is not None else None
        except Busy:
            msg = (f"'{Path(path).name}' has unfinished changes of yours, and another program is using them just now. "
                   "They are safe: try again in a moment.")
            self._post(lambda: self._failed(e, gen, msg))
            return
        if kept is not None:                 # his unfinished book, moved or renamed meanwhile
            self._post(lambda: self._alive(e, gen) and self._keep.found_again(e, kept, path))
            return

        info = None
        if e.whole_file or e.detect_whole:   # a file Split+ wrote: split it into parts, not into chapters
            try:
                info = exported_info(path)
            except Exception:  # noqa: BLE001  not knowing only means it opens as a book
                log.exception("split record not read", extra={"book": path})
        whole = e.whole_file or info is not None

        dup, gone = None, ""
        if others is not None and not whole:
            try:
                dup = check_book(path, others, library=lib, use_history=lib is not None)
            except Exception:  # noqa: BLE001  the check is a courtesy; never stop a book for it
                log.exception("duplicate check failed", extra={"book": path})
            if dup is not None and dup.kind == DupKind.IN_LIST:
                dup = None       # add_paths already refused exact repeats; a renamed path is not one
            if dup is not None and dup.gone:
                # its files were deleted: nothing to protect and nothing to ask, it opens to be split
                # again (19 Dec 2026, his pick). The same book gets his earlier choices (_learn)
                gone = (f"You split '{e.name}' on {dup.date_words}, but its files are not there any more. "
                        + ("It opens with your earlier choices, ready to split again."
                           if dup.kind == DupKind.SPLIT_BEFORE else "It opens as a new book."))
                dup = None

        def opened():
            if self._alive(e, gen):
                if self._keep is not None:
                    self._keep.opened(e, path, fp)
                e.plan = BookPlan(path, fp, n)
                e.whole_file, e.file_info = whole, info
                e.repaired = repaired
                if repaired:
                    log.warning("damaged PDF repaired on opening", extra={"book": path})
                    self.message.emit(f"'{e.name}' is damaged (cut short or broken inside). Split+ repaired "
                                      "it to read it: check its chapters and pages before exporting. "
                                      "The file itself is not changed.")
                if gone:
                    self.message.emit(gone)
                if dup is not None:
                    e.state, e.stage, e.duplicate = BookState.HELD, "", dup
                    self.message.emit(f"'{e.name}' is {dup.message}. Add it anyway, or skip it?")
                self._refresh_plan()
        self._post(opened)
        if dup is None:
            plan = whole_file_plan(path, fp, n, info) if whole else None
            self._analyse_lane.submit(lambda: self._analyse_job(e, gen, plan))

    def _analyse_job(self, e: BookEntry, gen: int, whole: BookPlan | None = None) -> None:
        cancel = e.analyse_cancel
        if cancel.is_set() or e.generation != gen:
            self._post(lambda: self._analysis_done(e, gen, None))
            return
        if whole is not None:   # a chapter file: no chapter finding, nothing learned from other books
            extra = self._learn(e, whole, chapter_file=True)        # only his own work on this file comes back
            self._post(lambda: self._analysis_done(e, gen, whole, extra))
            return

        def started():
            if self._alive(e, gen) and e.state == BookState.QUEUED:
                e.state, e.stage = BookState.ANALYSING, "Starting"
                self._refresh_plan()
        self._post(started)
        last = [0.0]

        def show(f: float, text: str) -> None:
            if self._alive(e, gen) and e.state == BookState.ANALYSING:
                e.progress, e.stage = max(0.0, min(1.0, float(f))), str(text)
                self._refresh_books()
                if self._entry() is e:
                    self.progressChanged.emit()
        tell = Latest(self._post, show)

        def progress(f: float, text: str) -> None:
            now = time.monotonic()
            if now - last[0] < 0.1 and f < 1:
                return
            last[0] = now

            tell(f, text)

        t0 = time.perf_counter()
        try:
            plan = self._analyze(e.plan.pdf_path, None, progress, cancel.is_set)
        except Exception as ex:
            log.exception("analysis failed", extra={"book": e.plan.pdf_path})
            msg = f"The chapters of '{e.name}' could not be found: {ex}. The details are in the log."
            self._post(lambda: self._failed(e, gen, msg))
            return
        log.info("analysis finished", extra={"book": e.plan.pdf_path, "seconds": round(time.perf_counter() - t0, 2),
                                             "sections": len(plan.sections) if plan else 0,
                                             "real_engine": self.real_engine})
        extra = None
        if plan is not None and plan.sections and not getattr(plan, "cancelled", False) and not cancel.is_set():
            extra = self._learn(e, plan)
        self._post(lambda: self._analysis_done(e, gen, plan, extra))

    def _learn(self, e: BookEntry, plan: BookPlan, chapter_file: bool = False) -> tuple:
        """Worker thread: keep the engine's plan (his fixes are measured against it, and Undo
        learned goes back to it), then apply what he taught Split+ before (not in demo)."""
        starts = corrections.starts_of(plan.sections)
        snap = (copy.deepcopy(plan.sections), list(plan.suggestions))
        got = None if self._demo else learned.apply_learned(plan, e.name, base=self._corrections_dir,
                                                                chapter_file=chapter_file)
        return starts, snap, got

    def _failed(self, e: BookEntry, gen: int, msg: str) -> None:
        if not self._alive(e, gen):
            return
        e.state, e.error, e.stage = BookState.FAILED, msg, ""
        self._refresh_plan()

    def _analysis_done(self, e: BookEntry, gen: int, plan: BookPlan | None, extra: tuple | None = None) -> None:
        if not self._alive(e, gen):
            return
        if plan is None or getattr(plan, "cancelled", False) or e.analyse_cancel.is_set():
            e.state, e.stage = BookState.CANCELLED, ""
            self._refresh_plan()
            return
        if not plan.sections:
            e.state, e.error = BookState.FAILED, f"No pages could be planned for '{e.name}'."
            self._refresh_plan()
            return
        e.plan = plan
        self._undo.pop(e.uid, None)       # edits to the plan this one replaces cannot be undone into it
        self._redo.pop(e.uid, None)
        e.exported_edits = e.edits        # ... and are gone: nothing of his is left unexported
        e.exported_key, e.went_back = "", False
        if extra is None:
            extra = (corrections.starts_of(plan.sections), (copy.deepcopy(plan.sections), list(plan.suggestions)),
                     None)
        # engine_starts: what his fixes are measured against (the engine's own, before anything learned)
        e.engine_starts, e.engine_plan, e.learned = extra
        unread_fixes = e.learned is not None and getattr(e.learned, "busy", False)
        if e.learned is not None and not e.learned.count:
            e.learned = None
        e.learned_turns, e.recalled, e.recalled_aside = {}, e.learned, None
        if e.learned is not None:
            # his turns from the last export of this book: his own turns again, so the page
            # checks treat them as his (his turn wins, no question about the page comes back)
            # the recorded turn is the page's whole turn (turns add up): it replaces any turn
            # already on the page, or his part lines on it would be measured on another picture
            for p, deg in sorted((getattr(e.learned, "turns", None) or {}).items()):
                if not 1 <= p <= plan.page_count:
                    continue
                plan.fixes = [f for f in plan.fixes if not (f.page == p and f.kind == FixKind.ROTATE)]
                plan.fixes.append(PageFix(p, FixKind.ROTATE, deg, TURNED_BY_YOU, True))
                e.learned_turns[p] = deg
            got = getattr(e.learned, "page_edits", None)
            if got is not None and not got.empty:       # his page order and rescans (2.10)
                plan.page_edits = got.copy()
                for p in plan.page_edits.replaced:      # a rescanned page has no fixes of the old picture
                    plan.fixes = [f for f in plan.fixes if not (
                        f.page == p and f.reason not in (TURNED_BY_YOU, LEFT_OUT_BY_YOU)
                        and f.kind in (FixKind.ROTATE, FixKind.CLEAN, FixKind.DROP_BLANK))]
            self._put_back_page_fixes(plan, e.learned)
        e.left_given = partsout.places(plan.sections) if e.learned is not None else []
        e.learned_seen = self._entry() is e
        e.suggestions_taken, e.suggestions_dismissed = [], []
        e.state, e.progress, e.stage = BookState.READY, 1.0, ""
        # a chapter file that waited comes to the front only when that takes nothing from him
        # (audit 2.16: it closed the chapter table he was typing in, and Review of another book)
        first = gen == 1 and e.whole_file and self._entry() is not e and e.batch not in self._screen_batches
        waits = first and not self._screen_free(e)
        if waits:
            self._screen_batches.add(e.batch)
        # a chapter file's pages were checked when its book was split: no page checks again
        e.quality_running, e.quality_progress = not e.whole_file, 0.0
        e.quality_done = e.whole_file
        e.parts_running, e.parts_done = True, False
        if self._entry() is e:
            self._sel = -1
            self.selectedSectionChanged.emit()
        self._refresh_plan()
        say = ([_unread_text(e.name, plan.unread)] if plan.unread else []) \
            + ([e.learned.message(e.name)] if e.learned is not None else []) \
            + ([f"What you changed in '{e.name}' before could not be read just now: another program is using "
                "that file. It is not lost: press F5 (Analyse again) in a moment to bring it back."]
               if unread_fixes else []) \
            + ([f"'{e.name}' is ready: click it in the list to split it into parts."] if waits else [])
        if e.learned is not None and not e.learned.applied:      # only something to say: nothing to take back
            e.learned = e.recalled = None
        if say:         # (one message: a second one would take the first one's place)
            self.message.emit(" ".join(say))
        # the parts inside chapters come first (quick, and they decide what Needs you shows), then the page checks
        self._look_for_parts(e)
        if not e.whole_file:
            self._quality_lane.submit(lambda: self._quality_job(e, gen))
        elif self._entry() is e or (first and not waits):
            # a chapter file just added (it opens in a moment) or analysed again: in front, and
            # straight into the parts editor (the finder's guesses follow as dashed lines).
            # Of several added together only the first takes the screen; the others wait in
            # the list (the screen jumping from one parts editor to the next lost his place).
            self._screen_batches.add(e.batch)
            if self._entry() is not e and e in self._entries:
                self.selectBook(self._entries.index(e))
            self.wholeFileReady.emit(e.uid)

    def _at_work(self) -> tuple:
        """The book in front, the changes made to it so far and the chapter picked in it."""
        x = self._entry()
        return (x.uid, x.moves, self._sel) if x is not None else ()

    def _screen_free(self, e: BookEntry) -> bool:
        """May this chapter file, added a while ago, come to the front by itself? Not while a dialog
        or Review is open or he types, nor once he picked or changed something since he added it."""
        return not (self._screen_busy or self.partsVm.isOpen or self.chapterTableVm.isOpen
                    or self.partsPlanVm.isOpen) and self._at_work() == e.added_at

    @Slot(bool)
    def setScreenBusy(self, on: bool) -> None:
        """The window says when one of its dialogs is open or he is typing in a box."""
        self._screen_busy = bool(on)

    @staticmethod
    def _put_back_page_fixes(plan: BookPlan, got: learned.Learned) -> None:
        """The pages he left out of his last export, left out again as his own, and the page
        checks' fixes he undid, listed as undone before the checks run: they then find the page
        decided and do not fix it again (24 Dec 2026: a second export silently held pages he
        had removed)."""
        for p in got.left_out:
            plan.fixes = [f for f in plan.fixes if not (f.page == p and f.kind == FixKind.DROP_BLANK)]
            plan.fixes.append(PageFix(p, FixKind.DROP_BLANK, 0, LEFT_OUT_BY_YOU, True))
        have = {(f.page, f.kind) for f in plan.fixes}
        for u in got.undone:
            key = (u["page"], FixKind(u["kind"]))
            if key not in have and key[0] not in plan.page_edits.replaced:
                plan.fixes.append(PageFix(*key, u["degrees"], u["reason"], False))

    def _settle(self, e: BookEntry, copies: list[list[Section]]) -> None:
        """Doubts the part search (or a turned page) raised just now that he answered before his
        last export: not asked again, in the plan and in these copies of it, as far as his last
        export counts there (Undo learned took it back; its Undo gives it back)."""
        for secs in [e.plan.sections, *copies]:
            got = self._recalled_in(e, secs)
            if got is not None and got.answers:
                learned.settle(secs, got.answers)

    def _recalled_in(self, e: BookEntry, secs: list[Section]):
        """What came back from his last export and counts in this copy of the plan."""
        if e.recalled_aside is not None:
            for steps in (self._undo.get(e.uid, []), [step for step, *_ in self._redo.get(e.uid, [])]):
                at = next((i for i, st in enumerate(steps) if st[3] == UNLEARN_STEP), None)
                if at is not None and any(st[0] is secs for st in steps[:at + 1]):
                    return e.recalled_aside[0]          # beyond Undo learned's step
        return e.recalled

    def _look_for_parts(self, e: BookEntry) -> None:
        """Look for the parts inside e's chapters, and where chapters begin part-way down a page."""
        e.parts_running, e.parts_done = True, False
        e.answered = [c for c in self._plan_copies(e) if not any(c is u for u in e.unanswered)]
        gen = e.generation
        self._parts_lane.submit(lambda: self._parts_job(e, gen))

    def _plan_copies(self, e: BookEntry) -> list[list[Section]]:
        """Every copy of the sections that can become the plan again: Undo's, Redo's, Review's Cancel."""
        snap = self.partsVm.kept_sections(e)
        return [step[0] for step in self._kept_steps(e) if step[0] is not None] + ([snap] if snap is not None else [])

    def _look_if_unanswered(self, e: BookEntry) -> None:
        """The plan is a copy from before the part search answered, whose chapters stood elsewhere:
        nothing has measured their starts or looked for their parts. Quick: its pages are remembered."""
        if any(e.plan.sections is c for c in e.unanswered):
            e.unanswered = [c for c in e.unanswered if c is not e.plan.sections]
            if not e.parts_running:
                self._look_for_parts(e)

    def _parts_job(self, e: BookEntry, gen: int) -> None:
        """Worker thread: find MCQs, exercises, answers... inside each chapter, and part-page cuts."""
        cancel, known = e.quality_cancel, e.part_pages
        if cancel.is_set() or e.generation != gen:
            self._post(lambda: self._parts_done(e, gen, None, None, ""))
            return
        work = copy.deepcopy(e.plan)       # the screen keeps editing e.plan; the search gets its own copy
        t0 = time.perf_counter()
        try:
            if getattr(self._find_parts, "remembers", False):
                found = self._find_parts(work.pdf_path, work, None, cancel.is_set, known)
            else:
                found = self._find_parts(work.pdf_path, work, None, cancel.is_set)
        except Exception as ex:  # noqa: BLE001  the parts are a bonus; the chapters stay usable
            log.exception("sub-section search failed", extra={"book": work.pdf_path})
            msg = f"The parts inside the chapters of '{e.name}' could not be found ({ex}); the chapters are fine."
            self._post(lambda: self._parts_done(e, gen, None, None, msg))
            return
        log.info("sub-sections found", extra={"book": work.pdf_path, "seconds": round(time.perf_counter() - t0, 2),
                                              "parts": sum(len(s.subsections) for s in found.sections)})
        turns = turnedparts.turns_of(work)      # what each page was read under (a later turn: read again)
        self._post(lambda: self._parts_done(e, gen, found, work, "", turns))

    def _parts_done(self, e: BookEntry, gen: int, found: BookPlan | None, searched: BookPlan | None, msg: str,
                    turns: dict | None = None) -> None:
        if not self._alive(e, gen):
            return
        if found is None or getattr(found, "cancelled", False):
            e.parts_running = False
            e.parts_failed = bool(msg)     # it could not run: not "no parts" (audit 2.9 B10)
            if msg:
                self.message.emit(msg)
            self._refresh_plan()
            return
        if _plan_shape(e.plan) != _plan_shape(searched):
            # he moved, joined, split or ticked a chapter while the search ran: its answer no longer
            # fits. Asked again, it reads only the pages it has not read yet
            self._parts_lane.submit(lambda: self._parts_job(e, gen))
            return
        # the answer goes INTO the plan as it stands now: a name, a number or a "looks right" he
        # gave meanwhile stays (22 Dec 2026)
        moves = partanswer.take(e.plan.sections, found.sections, searched.sections, e.plan.parts_rules)
        e.parts_failed = False
        # ... and into the copies made since the search began
        todo = [c for c in self._plan_copies(e) if not any(c is a for a in e.answered)]
        for c in todo:
            was = self._copy_was(e, c)
            partanswer.into_copy(c, e.plan.sections, moves)
            self._copy_settle(e, c, was)
        lost = list(getattr(found, "parts_unread", None) or [])
        news = [p for p in lost if p not in e.plan.parts_unread and p not in e.plan.unread]
        e.plan.parts_unread = lost
        for secs in [e.plan.sections, *self._plan_copies(e)]:
            partanswer.doubt_unread(secs, lost)
        self._settle(e, todo)
        if news:
            self.message.emit(_parts_unread_text(e.name, news))
        now = partanswer.shape_of(e.plan.sections)
        e.unanswered = [c for c in todo if partanswer.shape_of(c) != now]
        e.answered = []
        e.parts_running, e.parts_done = False, True
        e.guess_turns = dict(turns or {})
        self._check_turned_parts(e)        # a page turned while the search ran
        self._refresh_plan()
        self.selectedSectionChanged.emit()

    def _copy_was(self, e: BookEntry, c: list[Section]) -> partsout.State | None:
        """A copy kept for Undo is not on the screen, so _keep_left_out does not see it: the same
        check around what the part search (or a turned page) puts into it, with nothing said."""
        if not partsout.any_mark(c):
            return None
        was = partsout.State.of(c, self._left_how(e))
        was.first_look = not e.parts_done
        return was

    def _copy_settle(self, e: BookEntry, c: list[Section], was: partsout.State | None) -> None:
        if was is not None:
            partsout.settle(was, c, self._left_how(e), given=e.left_given)

    # ---- the guesses on pages turned after the part search read them (11 Dec 2026) ----
    def _check_turned_parts(self, e: BookEntry) -> None:
        """A page whose turn changed since its parts were looked for (his turn, its Undo, the
        page checks' turn, Fixed for you's undo) is read again on its own lane; its guesses
        are then replaced (turnedparts). Called after every plan change: cheap when nothing
        was turned."""
        if not e.has_plan or not e.parts_done or e.parts_running or e.turns_checking or self._shut:
            return
        pages = turnedparts.stale_pages(e.plan, e.guess_turns)
        if not pages:
            return
        e.turns_checking = True
        gen, path, shape, known = e.generation, e.plan.pdf_path, _plan_shape(e.plan), e.part_pages
        turns = {p: turnedparts.turns_of(e.plan).get(p, 0) for p in pages}
        cancel = e.quality_cancel

        def job() -> None:
            try:
                got, failed = turnedparts.read_pages(path, pages, turns, cancel.is_set, known)
            except Exception:  # noqa: BLE001  the file went away: nothing is changed
                log.exception("turned pages not read again", extra={"book": path})
                got, failed = {}, set(pages)
            self._post(lambda: self._turned_parts_done(e, gen, shape, turns, got, failed))
        self._turn_lane.submit(job)

    def _turned_parts_done(self, e: BookEntry, gen: int, shape: list, turns: dict, got: dict, failed: set) -> None:
        if not self._alive(e, gen):
            return
        e.turns_checking = False
        if e.quality_cancel.is_set():
            return
        now = turnedparts.turns_of(e.plan)
        # pages turned again meanwhile, or chapters moved meanwhile: those are read again
        same = {p for p, d in turns.items() if now.get(p, 0) == d}
        if _plan_shape(e.plan) != shape or e.parts_running:
            same = set()
        # where a chapter begins part-way down a turned page is measured again first: the
        # parts are then looked for between its new start and end (16 Dec 2026)
        copies = self._plan_copies(e)
        were = [self._copy_was(e, c) for c in copies]
        moves = turnedparts.remeasure_starts(e.plan, {p: pl for p, pl in got.items() if p in same}, failed & same)
        for c in copies if moves else []:
            turnedparts.apply_moves(c, moves)
        changed = turnedparts.merge(e.plan, {p: pl for p, pl in got.items() if p in same}, failed & same)
        for p in same:
            if turns[p]:
                e.guess_turns[p] = turns[p]
            else:
                e.guess_turns.pop(p, None)
        for c in copies if same else []:
            partanswer.into_copy(c, e.plan.sections, pages=same)
        gone = sorted(failed & same)
        e.plan.parts_unread = sorted((set(e.plan.parts_unread) - same) | set(gone))
        for secs in [e.plan.sections, *copies]:
            partanswer.doubt_unread(secs, gone)
        self._settle(e, copies)
        notes = [self._moves_text(moves)] if moves else []   # one notice: a second hides the first
        if gone and not changed:
            notes.append(_parts_unread_text(e.name, gone))
        for c, was in zip(copies, were):
            self._copy_settle(e, c, was)
        if changed:
            self.partsVm.guesses_changed(e.uid)
            pp = ", ".join(map(str, changed))
            text = (f"Page {pp} was turned, so its part headings were looked for again: "
                    if len(changed) == 1 else
                    f"Pages {pp} were turned, so their part headings were looked for again: ")
            text += "the guessed part lines there now fit the page as it is."
            if gone:
                text += (f" Page {', '.join(map(str, gone))} could not be read again; "
                         "its guessed part lines were taken off.")
            notes.append(text)
        if notes and self._entry() is e:
            self.message.emit(" ".join(notes))
        self._refresh_plan()               # (also starts the next look, if pages are still waiting)
        if changed or moves:
            self.selectedSectionChanged.emit()

    @staticmethod
    def _moves_text(moves: list) -> str:
        """What a turn did to where a chapter begins (turnedparts.remeasure_starts)."""
        out = []
        for m in moves:
            if m.lost:
                out.append(f"Page {m.page} was turned: '{m.title}' was found part-way down it before "
                           "and is not found on it now, so it starts with the page. Check it in Questions.")
            else:
                out.append(f"Page {m.page} was turned, so where '{m.title}' begins on it was measured "
                           f"again (now {round(m.new * 100)}% down the page).")
        return " ".join(out)

    def _quality_job(self, e: BookEntry, gen: int) -> None:
        cancel = e.quality_cancel
        if cancel.is_set() or e.generation != gen:
            return
        last = [0.0]

        def show(done: int, total: int) -> None:
            if self._alive(e, gen) and e.quality_running:
                e.quality_progress = done / total if total else 1.0
                self._refresh_books()
                if self._entry() is e:
                    self.progressChanged.emit()
        tell = Latest(self._post, show)

        def progress(done: int, total: int) -> None:
            now = time.monotonic()
            if now - last[0] < 0.2 and done < total:
                return
            last[0] = now

            tell(done, total)

        try:
            report = self._inspect(e.plan.pdf_path, progress, cancel)
        except Exception as ex:
            log.exception("page checks failed", extra={"book": e.plan.pdf_path})
            msg = f"Page checks for '{e.name}' could not finish ({ex}); the chapters are still fine to export."
            self._post(lambda: self._quality_done(e, gen, None, msg))
            return
        self._post(lambda: self._quality_done(e, gen, report, ""))

    def _quality_done(self, e: BookEntry, gen: int, report, msg: str) -> None:
        if not self._alive(e, gen):
            return
        e.quality_running = False
        e.quality_progress = 1.0
        if report is not None and not getattr(report, "cancelled", False):
            # pages he turned or left out himself while the checks ran are his: the app's own
            # turn does not replace his, and its question about the page is answered already.
            # Both go into the Undo step of his turn, so Ctrl+Z returns to what the app chose
            # (its turn, its question), not to a page with no turn at all.
            # And so it is for every state Undo and Redo can go back to (pagesteps.land).
            # A page he replaced with a rescan (2.10): the checks measured the OLD picture, so
            # their turn or cleaning of it, and their questions about it, are not for his rescan
            undo, redo = self._undo.get(e.uid, []), self._redo.get(e.uid, [])
            if not any(step[3] == UNLEARN_STEP for step, *_ in redo):
                self._drop_redo_of(e, {f.page for f in report.fixes} | {d.page for d in report.needs_you})
                redo = self._redo.get(e.uid, [])
            pagesteps.land(e, report, undo, redo)
            state = pagesteps.state_of(e)
            for f in report.fixes:
                mine = next((x for x in e.plan.fixes if (x.page, x.kind) == (f.page, f.kind)), None)
                old = None if mine is None else (mine.rotate_degrees, mine.applied, mine.reason)
                now = pagesteps.with_checks(old, f, state)
                if mine is not None:         # (one he undid: as proposed today, still undone)
                    mine.rotate_degrees, mine.applied, mine.reason = now
                elif now is not None:
                    e.plan.fixes.append(copy.copy(f))
            # the very question he answered before his last export is not asked again (24 Dec 2026)
            e.page_doubts = [d for d in report.needs_you if not pagesteps.decided(state, d)]
            e.page_asked = [d for d in report.needs_you if not pagesteps.decided(state, d, answers=False)]
            e.report = report
            e.quality_done = True
            self._check_turned_parts(e)    # pages the checks turned after the part search read them
            if e.join is None:
                self._suggest_joins()      # its printed page numbers may carry on from another book
        if msg:
            self.message.emit(msg)
        self._refresh_plan()

    # ---- plan editing --------------------------------------------------
    # ---- his edits to the plan: each can be undone (Ctrl+Z) ------------
    UNDO_DEPTH = 200          # was 40: older steps went without a word (his pick, 19 Dec 2026)

    def _remember(self, what: str) -> None:
        """Keep the plan as it is now, so the edit about to be made can be undone."""
        e = self._entry()
        if not e or not e.has_plan:
            return
        what = bookstate.words(what, e)
        e.changed()
        self._join_note = ""
        self._clear_redo(e)
        stack = self._undo.setdefault(e.uid, [])
        stack.append((copy.deepcopy(e.plan.sections), copy.deepcopy(list(getattr(e.plan, "suggestions", []))),
                      self._sel, what, None))
        del stack[:-self.UNDO_DEPTH]

    def _remember_pages(self, what: str, turns: list, doubts: list, sections: list | None = None) -> None:
        """An Undo step for page fixes: each page's fix before the edit, (page, old) for its
        turn or (page, old, kind) for another kind (old None = it had no such fix), and the
        doubts the edit answered. `sections`: a copy of the sections when the edit also moved
        part lines (a turned page's lines are measured again); Undo then puts those back too."""
        e = self._entry()
        if not e or not e.has_plan:
            return
        what = bookstate.words(what, e)
        e.changed()
        self._clear_redo(e)
        stack = self._undo.setdefault(e.uid, [])
        stack.append((sections, None, self._sel, what, (turns, doubts)))
        del stack[:-self.UNDO_DEPTH]

    def _remember_all(self, what: str, pages: list, asked_again: list) -> None:
        """One Undo step for Review's Cancel, which puts the whole book back: chapters and
        possible starts, the pages' fixes as (page, old, kind), and the questions it asks
        again (Undo of the Cancel takes those away once more: they are answered then)."""
        self._remember(what)
        e = self._entry()
        stack = self._undo.get(e.uid) if e else None
        if stack:
            secs, sugg, sel, what, _ = stack[-1]
            stack[-1] = (secs, sugg, sel, what, (pages, [], asked_again))

    def _undo_pages(self, e: BookEntry, turns: list, doubts: list, answered: list | tuple = ()) -> None:
        gone = {id(d) for d in answered}
        e.page_doubts = [d for d in e.page_doubts if id(d) not in gone]
        for t in turns:
            p, old, kind = (*t, FixKind.ROTATE)[:3]
            fix = next((f for f in e.plan.fixes if f.page == p and f.kind == kind), None)
            if old is None:
                if fix is not None:
                    e.plan.fixes.remove(fix)
                    self._fix = -1          # the list shifted: the picked fix may be another one now
            elif fix is not None:
                fix.rotate_degrees, fix.applied, fix.reason = old
            else:
                e.plan.fixes.append(PageFix(p, kind, old[0], old[2], old[1]))
        still = {(d.page, d.why) for d in e.page_doubts}
        e.page_doubts = sorted(e.page_doubts + [d for d in doubts if (d.page, d.why) not in still],
                               key=lambda d: d.page)
        asked = {(d.page, d.why) for d in e.page_asked}     # open now: one he was asked, whatever he does next
        e.page_asked = e.page_asked + [d for d in doubts if (d.page, d.why) not in asked]
        if not 0 <= self._fix < len(e.plan.fixes):
            self._fix = -1

    def _forget_last(self) -> None:
        """The edit was refused: drop the copy taken for it."""
        e = self._entry()
        if e and self._undo.get(e.uid):
            was = bookstate.state_of(self._undo[e.uid].pop())
            if was is not None:
                e.edits = was
                e.moves -= 1
            if self._redo_aside and self._redo_aside[0] == e.uid:      # nothing was changed: Redo stays
                self._redo[e.uid] = self._redo_aside[1]
            self._redo_aside = None

    def _undo_text(self) -> str:
        e = self._entry()
        stack = self._undo.get(e.uid) if e else None
        return f"Undo {stack[-1][3]}" if stack else ""

    def _redo_text(self) -> str:
        e = self._entry()
        stack = self._redo.get(e.uid) if e else None
        return f"Redo {stack[-1][0][3]}" if stack else ""

    # ---- Redo (his pick, 19 Dec 2026) ----------------------------------
    def _kept_steps(self, e: BookEntry) -> list[tuple]:
        """Every copy of the plan kept for Undo and for Redo: what the part search or a turned
        page's read finds later goes into all of them."""
        return self._undo.get(e.uid, []) + [step for step, *_ in self._redo.get(e.uid, [])]

    def _clear_redo(self, e: BookEntry) -> None:
        """A new edit: what was undone before it can no longer be redone on top of it."""
        self._redo_aside = (e.uid, self._redo.pop(e.uid, []))

    def _drop_redo_of(self, e: BookEntry, pages: set[int]) -> None:
        """The page checks answered about pages an undone fix was made on: that fix was made
        without knowing it (a rescan would get the old picture's turn), so it is not redone."""
        steps = self._redo.get(e.uid, [])
        if any(st[4] is not None and (isinstance(st[4], EditsStep) or any(t[0] in pages for t in st[4][0]))
               for st, *_ in steps):
            self._redo.pop(e.uid, None)

    @Slot()
    def undoEdit(self) -> None:
        """Put the plan back as it was before his last edit."""
        e = self._entry()
        stack = self._undo.get(e.uid) if e else None
        if not stack or not e.has_plan or self._exporting_now(e):
            return
        step = stack.pop()
        taken, dismissed = list(e.suggestions_taken), list(e.suggestions_dismissed)
        back = self._apply_step(e, step)
        if step[1] is not None:
            again = {g.page for g in step[1]}       # asked again: his earlier answer does not count
            e.suggestions_taken = [p for p in taken if p not in again]
            e.suggestions_dismissed = [p for p in dismissed if p not in again]
        self._redo.setdefault(e.uid, []).append((back, taken, dismissed))
        self._step_done(e, step[3], "Undone")

    @Slot()
    def redoEdit(self) -> None:
        """Make the edit he undid last once more (until he makes another one)."""
        e = self._entry()
        steps = self._redo.get(e.uid) if e else None
        if not steps or not e.has_plan or self._exporting_now(e):
            return
        step, taken, dismissed = steps.pop()
        self._undo.setdefault(e.uid, []).append(self._apply_step(e, step))
        if step[1] is not None:
            e.suggestions_taken, e.suggestions_dismissed = taken, dismissed
        self._step_done(e, step[3], "Redone")

    def _step_done(self, e: BookEntry, what: str, word: str) -> None:
        if what == TABLE_STEP:             # his table's word stands only while a table step does (B8)
            e.table_used = e.table_kept or any(st[3] == TABLE_STEP for st in self._undo.get(e.uid, []))
        bookstate.go_back(e, getattr(what, "back_to", None))
        self._look_if_unanswered(e)
        self.left_out_as_is(e)
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        self.message.emit(f"{word}: {what}.")

    def _apply_step(self, e: BookEntry, step: tuple) -> tuple:
        """Put the plan back as `step` says and return the step that does the opposite (Undo's
        for Redo, Redo's for Undo). Only what the step holds is touched: turns and questions the
        page checks added meanwhile on other pages stay."""
        secs, sugg, sel, what, pages = step
        what = bookstate.words(what, e)       # the opposite step comes back to the book as it is now
        back_pages = None
        if what == UNLEARN_STEP and e.recalled_aside is not None:     # what his last export says counts again, or no more
            now = (e.recalled, e.learned_turns, e.page_asked)
            e.recalled, e.learned_turns, e.page_asked = e.recalled_aside
            e.recalled_aside = now
        if isinstance(pages, EditsStep):  # his moves / rescans (2.10), and the fixes they cleared
            cleared, doubts = pages[0], pages[1]
            back_fixes, back_doubts = pages.added
            old_edits = e.plan.page_edits
            e.plan.page_edits = pages.old
            for old in back_fixes:         # a turn undone and redone is a new object: the same fix is meant
                at = next((i for i, f in enumerate(e.plan.fixes) if f is old), None)
                if at is None and old in e.plan.fixes:
                    at = e.plan.fixes.index(old)
                if at is not None:
                    del e.plan.fixes[at]
            gone = {id(d) for d in back_doubts}
            e.page_doubts = [d for d in e.page_doubts if id(d) not in gone]
            returned = [PageFix(p, kind, old[0], old[2], old[1]) for p, old, kind in cleared]
            e.plan.fixes.extend(returned)  # each removed fix back as it was (a page may have had two turns)
            self._undo_pages(e, [], doubts)
            back_pages = EditsStep([(f.page, (f.rotate_degrees, f.applied, f.reason), f.kind) for f in back_fixes],
                                   list(back_doubts), old_edits, (returned, list(doubts)))
        elif pages is not None:           # page turns: only those pages go back
            turns, doubts = pages[0], pages[1]
            answered = list(pages[2]) if len(pages) > 2 else []
            now = []
            for t in turns:
                p, kind = t[0], (t[2] if len(t) > 2 else FixKind.ROTATE)
                f = next((f for f in e.plan.fixes if f.page == p and f.kind == kind), None)
                now.append((p, None if f is None else (f.rotate_degrees, f.applied, f.reason), kind))
            back_pages = (now, answered, list(doubts))
            self._undo_pages(e, turns, doubts, answered)
        back = (None, None, self._sel, what, back_pages)
        if secs is not None:              # (a turn that moved part lines puts them back too)
            back = (e.plan.sections, None if sugg is None else e.plan.suggestions, self._sel, what, back_pages)
            e.plan.sections = secs
            if sugg is not None:
                e.plan.suggestions = sugg
            self._sel = sel if 0 <= sel < len(secs) else -1
        return back

    def _name_of(self, s: Section) -> str:
        return s.title or (f"Chapter {s.number}" if s.number else "This section")

    def _exporting_now(self, e: BookEntry | None) -> bool:
        """This book's files are being written, so an edit waits: said every time, or it looks
        as if the click did nothing (review of 2.14, point 15)."""
        if e is None or not self._export_uid or e.uid != self._export_uid:
            return False
        self.message.emit("This book is being exported; it can be changed when that ends.")
        return True

    def _chapter_file_refuses(self) -> bool:
        """A chapter file is one chapter covering the whole file (its export refuses anything
        else): edits that would move, cut, join or leave out that chapter are refused here,
        with the reason, rather than by the export afterwards with another one."""
        e = self._entry()
        if e is not None and e.whole_file and e.has_plan:
            self.message.emit(CHAPTER_FILE_STAYS)
            return True
        return False

    @Slot()
    def requestRename(self) -> None:
        """F2 / Rename: the name box of the open chapter takes the keys."""
        if self._section() is not None:
            self.renameRequested.emit()

    @Slot(int)
    def nudgeStart(self, delta: int) -> None:
        self.moveStartTo(self._section().start_page + delta) if self._section() else None

    @Slot(int)
    def nudgeEnd(self, delta: int) -> None:
        self.moveEndTo(self._section().end_page + delta) if self._section() else None

    @Slot(int)
    def moveStartTo(self, page: int) -> None:
        """The selected section starts on `page` (typed, or a page earlier/later);
        the one before ends on the page before. Says what changed, or why not."""
        e, s = self._entry(), self._section()
        if not e or not s or page == s.start_page or self._exporting_now(e) or self._chapter_file_refuses():
            return
        secs = e.plan.sections
        prev = secs[self._sel - 1] if self._sel > 0 else None
        if page > s.end_page:
            self.message.emit(f"“{self._name_of(s)}” ends on page {s.end_page}, so it cannot start on page {page}. "
                              f"To join it to the one before, use Join with the one before.")
            return
        if page < 1:
            return
        if prev is not None and _touch(prev, s) and page <= prev.start_page:
            self.message.emit(f"Page {page} is where “{self._name_of(prev)}” starts (page {prev.start_page}) or before. "
                              f"To make the two one file, use Join with the one before.")
            return
        self._remember(f"moving the start of “{self._name_of(s)}”")
        if not self._nudge(True, page - s.start_page):
            self._forget_last()
            return
        text = f"“{self._name_of(s)}” now starts on page {s.start_page}"
        if prev is not None and _touch(prev, s):
            text += f"; “{self._name_of(prev)}” ends on page {prev.end_page}"
        self.message.emit(text + ". Ctrl+Z undoes it.")

    @Slot(int)
    def moveEndTo(self, page: int) -> None:
        """The selected section ends on `page`; the one after starts on the page after."""
        e, s = self._entry(), self._section()
        if not e or not s or page == s.end_page or self._exporting_now(e) or self._chapter_file_refuses():
            return
        secs = e.plan.sections
        nxt = secs[self._sel + 1] if self._sel + 1 < len(secs) else None
        if page < s.start_page:
            self.message.emit(f"“{self._name_of(s)}” starts on page {s.start_page}, so it cannot end on page {page}.")
            return
        if page > e.plan.page_count:
            self.message.emit(f"The book has {e.plan.page_count} pages.")
            return
        if nxt is not None and _touch(s, nxt) and page >= nxt.end_page:
            self.message.emit(f"Page {page} is where “{self._name_of(nxt)}” ends (page {nxt.end_page}) or after. "
                              f"To make the two one file, use Join with next.")
            return
        self._remember(f"moving the end of “{self._name_of(s)}”")
        if not self._nudge(False, page - s.end_page):
            self._forget_last()
            return
        text = f"“{self._name_of(s)}” now ends on page {s.end_page}"
        if nxt is not None and _touch(s, nxt):
            text += f"; “{self._name_of(nxt)}” starts on page {nxt.start_page}"
        self.message.emit(text + ". Ctrl+Z undoes it.")

    @Slot(str, str)
    def renameSection(self, title: str, number: str) -> None:
        """His name (and, for a chapter, its number) for the selected section.
        The file names come from these."""
        e, s = self._entry(), self._section()
        if not e or not s:
            return
        title = re.sub(r"\s+", " ", title or "").strip()
        number = (number or "").strip()
        if len(re.sub(r"[^A-Za-z0-9]", "", title)) < 1:
            self.message.emit("Type a name with at least one letter or number.")
            self.selectedSectionChanged.emit()          # the box shows the old name again
            return
        if number and not re.fullmatch(r"\d{1,3}", number):
            self.message.emit("The chapter number is a number from 1 to 999, or empty.")
            self.selectedSectionChanged.emit()
            return
        title = title[:110]
        if title == s.title and number == (s.number or ""):
            return
        if self._exporting_now(e):
            self.selectedSectionChanged.emit()          # the box shows the old name again
            return
        self._remember(f"renaming “{self._name_of(s)}”")
        s.title = title
        if s.kind == SectionKind.CHAPTER:
            s.number = number              # "" when empty: never None (the plan checks read it as text)
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        self.message.emit(f"Renamed to “{title}”. Ctrl+Z undoes it.")

    @Slot()
    def mergeWithPrevious(self) -> None:
        """Join the selected section to the one before it (its start was not a start)."""
        e = self._entry()
        if self._chapter_file_refuses():
            return
        if not e or self._sel <= 0 or self._exporting_now(e):
            if e and self._sel == 0:
                self.message.emit("This is the first section; there is nothing before it to join.")
            return
        keep = self._sel
        self._sel -= 1
        why = self._merge_blocker()
        if why:
            self._sel = keep
            self.message.emit(why.replace("next section", "section before").replace("this one", "it"))
            return
        n = len(e.plan.sections)
        self.mergeWithNext()
        stack = self._undo.get(e.uid)
        if len(e.plan.sections) < n and stack:     # Undo opens the chapter he was on, not the one before
            secs, sugg, _, what, pages = stack[-1]
            stack[-1] = (secs, sugg, keep, what, pages)

    def _nudge(self, start: bool, delta: int) -> bool:
        """Move the selected section's first or last page by `delta`, moving the
        touching neighbour's edge with it so the sections still tile the book.
        A move that would empty the neighbour or leave the book is ignored.

        The boundary lands on a page break: a part-page cut on it (one chapter
        ending part-way down the page the next begins on) is reset on both
        sides, since the cut belonged to the old page. Without that, moving the
        end of a chapter that ended at (4, 0.4) back a page left the rest of
        page 3 and the top of page 4 in no file (review HIGH, 6 Dec 2026).
        A move that would leave pages in no section at all (the first section
        starting later, the last ending earlier) is refused, with the reason."""
        e, s = self._entry(), self._section()
        if not e or not s or e.uid == self._export_uid or not delta:
            return False
        secs = e.plan.sections
        neighbour = None
        j = self._sel + (-1 if start else 1)
        if 0 <= j < len(secs):
            neighbour = secs[j]
        was = [(x, chapterticks.place(x)) for x in (s, neighbour) if x is not None]
        if start:
            new = s.start_page + delta
            if not 1 <= new <= s.end_page:
                return False
            if neighbour is not None and _touch(neighbour, s):
                if new - 1 < neighbour.start_page:
                    return False
                neighbour.end_page, neighbour.end_y = new - 1, 1.0
            elif delta > 0:          # nothing before would take the pages it lets go of
                self.message.emit(PAGES_WOULD_BE_LOST)
                return False
            elif neighbour is not None and new <= neighbour.end_page:
                return False
            s.start_page, s.start_y = new, 0.0
            if neighbour is not None:
                _rehome_parts(neighbour, s)
        else:
            new = s.end_page + delta
            if not s.start_page <= new <= e.plan.page_count:
                return False
            if neighbour is not None and _touch(s, neighbour):
                if new + 1 > neighbour.end_page:
                    return False
                neighbour.start_page, neighbour.start_y = new + 1, 0.0
            elif delta < 0:          # nothing after would take the pages it lets go of
                self.message.emit(PAGES_WOULD_BE_LOST)
                return False
            elif neighbour is not None and new >= neighbour.start_page:
                return False
            s.end_page, s.end_y = new, 1.0
            if neighbour is not None:
                _rehome_parts(s, neighbour)
        s.source = "manual"
        for x, at in was:
            chapterticks.moved(e, x, at)
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        return True

    def _learned_text(self) -> str:
        e = self._entry()
        if not e or not e.has_plan or e.learned is None:
            return ""
        n = len(e.learned.changes)
        where = "this book" if e.learned.origin == "book" else "this publisher's books"
        said = [] if not n else [f"{n} of your earlier fixes to {where} applied (marked learned)" if n > 1 else
                                 f"Your earlier fix to {where} applied (marked learned)"]
        text = "; ".join(said + e.learned.notes)
        return text[:1].upper() + text[1:] + "."

    def _mismatch_text(self) -> str:
        """Why the chapters do not add up (a number twice, one the contents page lists that the
        plan has not), as the plan stands now; "" when they do."""
        e = self._entry()
        if not e or not e.has_plan or e.whole_file or e.plan.mode == BookMode.SAMPLE_PAPERS:
            return ""
        # once he has set the chapters from the table, his word stands against the contents page
        return check_plan(e.plan.sections, [] if e.table_used else e.plan.listed)

    def use_chapter_table(self, sections: list[Section]) -> None:
        """The plan as the chapter table has it, in one Undo step. The parts of its chapters are
        looked for again (the lines he drew stay)."""
        e = self._entry()
        if not e or not e.has_plan or self._exporting_now(e):
            return
        self._remember(TABLE_STEP)
        partnames.carry_over(partnames.snapshot(e.plan.sections), sections)
        e.table_used = True
        e.plan.sections, e.plan.suggestions = sections, []
        self._sel = -1
        if not e.parts_running:      # a search still running sees the plan changed and starts over
            self._look_for_parts(e)
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        count = sum(1 for s in sections if s.kind != SectionKind.FRONT_MATTER)
        self.message.emit(f"{_plural(count, 'chapter')} set from the table. Ctrl+Z puts the old plan back.")

    @Slot()
    def undoLearned(self) -> None:
        """Put back the plan exactly as the engine made it (his earlier fixes no longer applied)."""
        e = self._entry()
        if not e or not e.has_plan or e.learned is None or e.engine_plan is None \
                or self._exporting_now(e):
            return
        secs, sugg = e.engine_plan
        was, turns, undone = pagesteps.state_of(e), e.learned_turns, pagesteps.undone_before(e.recalled)
        edits, got = e.plan.page_edits, getattr(e.learned, "page_edits", None)
        if got is not None and not got.empty:   # his page order and rescans it put back go too (2.10)
            edits = edits.without(got)          # his edits since then stay (review #10)
        from_book = set(e.plan.page_edits.replaced) - set(edits.replaced)     # their rescan goes
        # the page fixes it put back, as far as he has not changed them since; and those of a
        # rescan that goes, which were made on its picture
        gone = [f for f in e.plan.fixes if f.page in from_book
                or (f.kind == FixKind.ROTATE and f.reason == TURNED_BY_YOU and turns.get(f.page) == f.rotate_degrees)
                or (f.kind == FixKind.DROP_BLANK and f.reason == LEFT_OUT_BY_YOU and f.applied
                    and f.page in e.learned.left_out)
                or (not f.applied and (f.page, f.kind) in undone)]
        ids, keys = {id(f) for f in gone}, {(f.page, f.kind) for f in gone}
        stay = [f for f in e.plan.fixes if id(f) not in ids]
        # ... and there the page checks' own fixes and questions stand again (none while they still
        # run: they go into this step when they come, pagesteps.land)
        here = {(f.page, f.kind) for f in stay}
        own = [PageFix(f.page, f.kind, f.rotate_degrees, f.reason, True) for f in getattr(e.report, "fixes", None) or []
               if (f.page, f.kind) not in here and f.page not in edits.replaced
               and ((f.page, f.kind) in keys or f.page in from_book)]
        to = pagesteps.PageState(pagesteps.fixes_of(stay + own), edits)
        is_open = {(d.page, d.why) for d in e.page_doubts}
        asked = {(d.page, d.why) for d in e.page_asked}
        # a question comes back when only his last export answered it, or he was never asked it
        again = [d for d in getattr(e.report, "needs_you", None) or []
                 if (d.page, d.why) not in is_open and not pagesteps.decided(to, d)
                 and (pagesteps.decided(was, d) or (d.page, d.why) not in asked)]
        # one Undo step: his changes since the book opened and the steps before stay (audit 2.9 B5)
        self._remember_all(UNLEARN_STEP, [(f.page, (f.rotate_degrees, f.applied, f.reason), f.kind) for f in gone],
                           list(again))
        if got is not None and not got.empty:
            st = self._undo[e.uid][-1]
            self._undo[e.uid][-1] = (*st[:4], EditsStep(list(st[4][0]), [], e.plan.page_edits.copy(),
                                                        (list(own), list(again))))
        e.plan.sections, e.plan.suggestions = copy.deepcopy(secs), list(sugg)
        e.plan.page_edits, e.plan.fixes = edits, stay + own
        e.page_doubts = sorted(e.page_doubts + again, key=lambda d: d.page)
        e.recalled_aside = (e.recalled, e.learned_turns, e.page_asked)
        e.recalled, e.learned_turns = None, {}
        e.page_asked = e.page_asked + [d for d in again if (d.page, d.why) not in asked]
        self._fix = -1
        e.changed()
        e.learned = None
        self._sel = -1
        if not e.parts_running:
            # the engine's copy was kept before the parts search: look for the parts again
            # (a search still running sees the plan changed and starts over by itself)
            self._look_for_parts(e)
        log.info("learned fixes undone", extra={"book": e.name})
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        self.message.emit("Back to the plan as Split+ found it. Ctrl+Z puts your earlier fixes back.")

    @Slot()
    def markLooksRight(self) -> None:
        e, s = self._entry(), self._section()
        if s and s.certainty == Certainty.SURE:
            if chapterticks.tick(e, s):    # no edit: no empty Undo step (audit 2.9 B11)
                self.show_ticks()
            return
        if s:
            self._remember(f"“looks right” on “{self._name_of(s)}”")
            learned.answer(s)
            s.why = ""
            chapterticks.tick(e, s)
            self._refresh_plan()
            self.selectedSectionChanged.emit()

    @Slot(result=bool)
    def sectionLooked(self) -> bool:
        """For the chapter's menu, asked as it opens."""
        e, s = self._entry(), self._section()
        return bool(e and e.has_plan and s and chapterticks.looked(e, s))

    @Slot()
    def markNotLooked(self) -> None:
        e, s = self._entry(), self._section()
        if s and chapterticks.untick(e, s):
            self.show_ticks()

    def show_ticks(self) -> None:
        """A tick changed and nothing else: the rows and the count, not the whole plan."""
        e = self._entry()
        if e and e.has_plan:
            self._sections.set_rows([{**r, "looked": chapterticks.looked(e, e.plan.sections[r["index"]])}
                                     for r in self._sections.rows])
        self.ticksChanged.emit()

    def _chapters_seen_text(self) -> str:
        e = self._entry()
        return chapterticks.count_text(e) if e and e.has_plan else ""

    chaptersSeenText = Property(str, _chapters_seen_text, notify=ticksChanged)

    @Slot()
    def toggleIncluded(self) -> None:
        """Leave the selected section out of the export, or put it back."""
        e, s = self._entry(), self._section()
        if s and not self._exporting_now(e) and not self._chapter_file_refuses():
            self._remember(f"{'leaving out' if s.included else 'putting back'} “{self._name_of(s)}”")
            s.included = not s.included
            self._refresh_plan()
            self.selectedSectionChanged.emit()

    @Slot()
    def toggleWhole(self) -> None:
        """"Keep whole, no parts" for the selected chapter, or parts allowed in it again. Its part
        lines are kept, unused, so nothing is lost either way. One Undo step."""
        e, s = self._entry(), self._section()
        if not s or s.kind != SectionKind.CHAPTER or self._exporting_now(e) or self._chapter_file_refuses():
            return
        on, name = not s.whole, self._name_of(s)
        self._remember(f"{'keeping' if on else 'allowing parts in'} “{name}”" + (" whole" if on else ""))
        s.keep_whole = on
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        self.message.emit(f"“{name}” is kept whole: one file, no parts. Ctrl+Z undoes it." if on else
                          f"“{name}” can have parts again. Ctrl+Z undoes it.")

    def _merge_blocker(self) -> str:
        e, s = self._entry(), self._section()
        if not s:
            return "Pick a chapter first."
        secs = e.plan.sections
        if self._sel + 1 >= len(secs):
            return "This is the last section; there is nothing after it to join."
        nxt = secs[self._sel + 1]
        if s.paired_with is not None or nxt.paired_with is not None:
            return "Papers and marking schemes stay in pairs; joining is for chapters."
        if not _touch(s, nxt):
            return "The next section does not follow on from this one."
        return ""

    @staticmethod
    def _shift_pairs(secs: list[Section], at: int, by: int) -> None:
        """After inserting (by=+1) or removing (by=-1) the section at `at`, keep pairs pointing right."""
        for x in secs:
            if x.paired_with is not None and x.paired_with >= at:
                x.paired_with += by

    @Slot()
    def mergeWithNext(self) -> None:
        """Join the selected section and the one after it into one file."""
        if self._chapter_file_refuses():
            return
        why = self._merge_blocker()
        e = self._entry()
        if why or self._exporting_now(e):
            if why:
                self.message.emit(why)
            return
        secs = e.plan.sections
        s, nxt = secs[self._sel], secs[self._sel + 1]
        self._remember(f"joining “{self._name_of(s)}” and “{self._name_of(nxt)}”")
        self._join_note = ""
        joined = f"“{self._name_of(s)}” and “{self._name_of(nxt)}” are now one file"
        snap = partnames.snapshot([s, nxt])
        # the joined file ends where the next one ended, part-way down a page included
        s.end_page, s.end_y = nxt.end_page, nxt.end_y
        s.subsections = s.subsections + nxt.subsections
        partnames.carry_over(snap, [s])        # removed lines and "only his lines cut" go with their pages
        s.source = "manual"
        note = ""
        if s.kind == SectionKind.FRONT_MATTER:
            if nxt.kind != SectionKind.FRONT_MATTER and not self.settings.include_front_matter:
                note = " The front pages are not saved, so these pages are not either (Output > More)."
        elif s.included != nxt.included:       # his pages never leave the export without a word
            s.included = True
            note = " One of the two was left out; the joined file is exported."
        if nxt.certainty == Certainty.CHECK and s.certainty == Certainty.SURE:
            s.certainty, s.why = Certainty.SURE, ""      # the doubt was about the start that is gone
        del secs[self._sel + 1]
        self._shift_pairs(secs, self._sel + 1, -1)
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        text = f"{joined}, pages {s.start_page} to {s.end_page}.{note} Ctrl+Z undoes it."
        self._join_note = text if note else ""
        self.message.emit(text)

    @Slot(int)
    def splitSectionAt(self, page: int) -> None:
        """Cut the selected section in two; the second part starts on `page`."""
        e, s = self._entry(), self._section()
        if not s or self._exporting_now(e) or self._chapter_file_refuses():
            return
        if s.paired_with is not None:
            self.message.emit("Papers and marking schemes stay in pairs; splitting is for chapters.")
            return
        if not s.start_page < page <= s.end_page:
            self.message.emit(f"Pick a page from {s.start_page + 1} to {s.end_page}.")
            return
        self._remember(f"splitting “{self._name_of(s)}”")
        snap = partnames.snapshot([s])
        # the second piece keeps the chapter's Part and its own end (a part-page cut
        # there included); the cut between the two pieces is a page break
        cut = (page, 0.0)
        # a chapter the finder missed inside the front pages IS a chapter (24 Dec 2026): as "Front
        # matter (part 2)" it had no number, no parts and was not exported
        front = s.kind == SectionKind.FRONT_MATTER
        part = Section(start_page=page, end_page=s.end_page, kind=SectionKind.CHAPTER if front else s.kind,
                       title="New chapter" if front else f"{s.title} (part 2)" if s.title else "Part 2",
                       source="manual", included=front or s.included, start_y=0.0, end_y=s.end_y, part=s.part,
                       subsections=[x for x in s.subsections if (x.start_page, x.start_y) >= cut])
        s.subsections = [x for x in s.subsections if (x.start_page, x.start_y) < cut]
        s.end_page, s.end_y = page - 1, 1.0
        partnames.carry_over(snap, [s, part])
        s.source = "manual"
        at = self._sel + 1
        self._shift_pairs(e.plan.sections, at, +1)
        e.plan.sections.insert(at, part)
        if front and not e.parts_running:
            self._look_for_parts(e)          # nobody looked for parts in the front pages
        self._refresh_plan()
        self.selectedSectionChanged.emit()

    # ---- page fixes he makes himself (the Pages tab) ----------------------
    def _page_edit_ok(self) -> BookEntry | None:
        e = self._entry()
        if not e or not e.has_plan or not self._page or self._exporting_now(e):
            if e and e.has_plan and not self._page:
                self.message.emit("Click a page picture first.")
            return None
        return e

    @Slot(int)
    def turnPage(self, degrees: int) -> None:
        """Turn the current page clockwise by 90 / 180 / 270 degrees (added to any turn already set)."""
        self._turn_pages([self._page] if self._page else [], degrees)

    def _turn_pages(self, pages: list[int], degrees: int) -> None:
        """Turn these pages clockwise (added to any turn already in force), as one Undo step.
        The old state of each page's turn and its open doubt are kept so Undo puts back
        exactly these pages and nothing else (a whole-list copy would also undo fixes the
        page checks added in the meantime)."""
        e = self._page_edit_ok()
        if not e or degrees % 90 or not pages:
            return
        pages = [p for p in pages if 1 <= p <= e.plan.page_count]
        if not degrees % 360 or not pages:
            return
        lines = self._hand_lines_on(e, pages)
        before = copy.deepcopy(e.plan.sections) if lines else None
        turns, doubts = [], []
        for p in pages:
            fix = next((f for f in e.plan.fixes if f.page == p and f.kind == FixKind.ROTATE), None)
            turns.append((p, None if fix is None else (fix.rotate_degrees, fix.applied, fix.reason)))
            if fix is None:
                e.plan.fixes.append(PageFix(p, FixKind.ROTATE, degrees % 360, TURNED_BY_YOU, True))
                fix = e.plan.fixes[-1]
            else:
                base = fix.rotate_degrees if fix.applied else 0
                new = (base + degrees) % 360
                if new == 0:
                    fix.applied = False
                else:
                    fix.rotate_degrees, fix.applied, fix.reason = new, True, TURNED_BY_YOU
            if p == self._page:
                self._fix = e.plan.fixes.index(fix)
            doubts += [d for d in e.page_doubts if d.page == p]
            e.page_doubts = [d for d in e.page_doubts if d.page != p]
        way = {90: "right", 180: "upside down", 270: "left"}[degrees % 360]
        what = f"turn page {pages[0]} {way}" if len(pages) == 1 else f"turn {len(pages)} pages {way}"
        note = self._resnap_lines(e, lines, degrees) if lines else ""
        self._remember_pages(what, turns, doubts, before)
        self._refresh_plan()
        if note:
            self.message.emit(note)
        elif len(pages) > 1:
            self.message.emit(f"Turned {len(pages)} pages {way}. Ctrl+Z puts them back.")

    @staticmethod
    def _hand_lines_on(e: BookEntry, pages: list[int]) -> list[tuple[Section, Any]]:
        """His part lines that cut part-way down one of these pages: (chapter, line)."""
        ps = set(pages)
        return [(s, x) for s in e.plan.sections for x in s.subsections
                if x.by_hand and x.start_page in ps and 1e-6 < x.start_y < 1 - 1e-6]

    def _resnap_lines(self, e: BookEntry, lines: list, degrees: int) -> str:
        """His part lines on pages just turned: the print has moved, so each line goes to the
        nearest white gap of the page as it now is (cutline.snap, as the parts editor places
        lines); upside down, first to the same place counted from the other edge. A line
        with no gap near it is removed. The caller keeps the sections from before in the
        same Undo step. Returns what to tell him ("" when no line had to move)."""
        from splitplus.subsections import cutline
        from splitplus.ui.partsvm import SAME
        moved, gone = [], []
        for s, x in lines:
            p, y = x.start_page, x.start_y
            if degrees % 360 == 180:
                y = 1.0 - y
            try:
                sy, _why = cutline.snap(self.partsVm.gaps(p), y)
            except Exception:  # noqa: BLE001  an unreadable page: the line cannot be checked there
                log.warning("part line not measured after a turn", exc_info=True, extra={"page": p})
                sy = None
            at = None if sy is None else ((p + 1, 0.0) if sy >= 1.0 else (p, sy))
            if at is not None and not (s.start_page, s.start_y) < at < (s.end_page, s.end_y):
                at = None
            if at is not None and any(o is not x and o.start_page == at[0] and abs(o.start_y - at[1]) < SAME
                                      for o in s.subsections):
                at = None           # another line is there already
            if at is None:
                s.subsections.remove(x)
                gone.append(p)
            elif at != (x.start_page, x.start_y):
                x.start_page, x.start_y = at
                moved.append(p)
            s.subsections.sort(key=lambda o: (o.start_page, o.start_y))
        bits = []
        if moved:
            pp = ", ".join(map(str, sorted(set(moved))))
            bits.append(f"The part line on page {pp} moved to the nearest white gap of the turned page: "
                        "check it in Review (F9)." if len(moved) == 1 else
                        f"The part lines on pages {pp} moved to the nearest white gaps of the turned pages: "
                        "check them in Review (F9).")
        if gone:
            pp = ", ".join(map(str, sorted(set(gone))))
            bits.append(f"The part line on page {pp} was removed: on the turned page it would cut through print."
                        if len(gone) == 1 else
                        f"{len(gone)} part lines (pages {pp}) were removed: on the turned pages they would "
                        "cut through print.")
        return " ".join(bits) + (" Ctrl+Z puts the page and its lines back." if bits else "")

    @Slot()
    def leaveOutPage(self) -> None:
        self._leave_pages([self._page] if self._page else [], True)

    @Slot(bool)
    def leaveOutPicked(self, out: bool) -> None:
        """All pages' right-click: the picked pages left out (or kept), one Undo step (2.5 C3)."""
        self._leave_pages(self._picked_pages() or ([self._page] if self._page else []), out)

    def _leave_pages(self, pages: list[int], out: bool) -> None:
        """Leave these pages out of the export (out=True) or keep them, as ONE Undo step: each
        page's old "left out" fix and the doubts it answers are kept for Undo. (Before 2.5 this
        was no Undo step at all: Ctrl+Z after "Leave page out" undid his edit BEFORE it.)"""
        e = self._page_edit_ok()
        if not e or not pages:
            return
        changes, doubts = [], []
        for p in pages:
            fix = next((f for f in e.plan.fixes if f.page == p and f.kind == FixKind.DROP_BLANK), None)
            old = None if fix is None else (fix.rotate_degrees, fix.applied, fix.reason)
            if out and fix is None:
                e.plan.fixes.append(PageFix(p, FixKind.DROP_BLANK, 0, LEFT_OUT_BY_YOU, True))
                changes.append((p, old, FixKind.DROP_BLANK))
            elif fix is not None and fix.applied != out:
                fix.applied = out
                if out:                   # his now, also where the page checks had left it out before he kept it
                    fix.rotate_degrees, fix.reason = 0, LEFT_OUT_BY_YOU
                elif fix.reason == LEFT_OUT_BY_YOU and p not in e.plan.page_edits.replaced:
                    fix.reason = next((x.reason for x in getattr(e.report, "fixes", None) or []
                                       if x.page == p and x.kind == FixKind.DROP_BLANK), fix.reason)
                changes.append((p, old, FixKind.DROP_BLANK))
            doubts += [d for d in e.page_doubts if d.page == p]
            e.page_doubts = [d for d in e.page_doubts if d.page != p]
            if p == self._page:
                f = next((f for f in e.plan.fixes if f.page == p and f.kind == FixKind.DROP_BLANK), None)
                self._fix = e.plan.fixes.index(f) if f is not None else self._fix
        if not changes and not doubts:
            return
        n = len(pages)
        what = (f"leave page {pages[0]} out" if out else f"keep page {pages[0]}") if n == 1 else \
            (f"leave {n} pages out" if out else f"keep {n} pages")
        self._remember_pages(what, changes, doubts)
        self._refresh_plan()

    @Slot()
    def keepPage(self) -> None:
        self._leave_pages([self._page] if self._page else [], False)

    # ---- his page order and rescans (2.10): applied when files are written -------------
    def _source_map(self) -> dict[str, str]:
        e = self._entry()
        if not e or not e.has_plan:
            return {}
        return {str(p): src.name for p, src in e.plan.page_edits.replaced.items()}

    def _tilt_map(self) -> dict[str, float]:
        e = self._entry()
        if not e or not e.has_plan:
            return {}
        return {str(p): float(a) for p, a in e.plan.page_edits.tilt.items() if a}

    def _edits_ok(self) -> BookEntry | None:
        e = self._entry()
        if not e or not e.has_plan:
            return None
        if e.uid == self._export_uid:
            self.message.emit("This book is being exported; its pages can be changed when that ends.")
            return None
        if e.whole_file:
            self.message.emit("Pages are put in order or replaced when the book is split, not in a chapter file.")
            return None
        return e

    def _edit_pages(self, e: BookEntry, what: str, change, said: str, clear: list[int] = (),
                    answers: list[int] = (), restore: tuple = ((), ())) -> None:
        """Make one change to his page edits as ONE Undo step. `clear`: pages whose fixes (turns,
        cleaning) and open questions belonged to the old picture: a replaced page starts afresh.
        `answers`: pages whose "tilted too much" question this change answers (his hand
        straightening): only that question goes (Undo puts it back); the page's turns stay.
        `restore`: (fixes, doubts) to put back after the clear (a rescan taken off: the page
        checks' fixes and questions of the book page); Undo takes them away again."""
        old = e.plan.page_edits.copy()
        new = e.plan.page_edits.copy()
        change(new)
        changes, doubts = [], []
        for p in clear:
            # a left-out page too (2.10 review #2): the blank check, or his leave-out, was of
            # the old picture; a rescan he puts there is meant to be in the file
            for f in [f for f in e.plan.fixes if f.page == p and f.kind in (FixKind.ROTATE, FixKind.CLEAN,
                                                                             FixKind.DROP_BLANK)]:
                changes.append((p, (f.rotate_degrees, f.applied, f.reason), f.kind))
                e.plan.fixes.remove(f)
            doubts += [d for d in e.page_doubts if d.page == p]
            e.page_doubts = [d for d in e.page_doubts if d.page != p]
        for p in answers:
            doubts += [d for d in e.page_doubts if d.page == p and _is_tilt_doubt(d)]
            e.page_doubts = [d for d in e.page_doubts if not (d.page == p and _is_tilt_doubt(d))]
        back_fixes, back_doubts = list(restore[0]), list(restore[1])
        e.plan.fixes.extend(back_fixes)
        e.page_doubts = sorted(e.page_doubts + back_doubts, key=lambda d: d.page)
        self._fix = -1 if changes or back_fixes else self._fix
        e.plan.page_edits = new
        what = bookstate.words(what, e)
        e.changed()
        self._clear_redo(e)
        stack = self._undo.setdefault(e.uid, [])
        stack.append((None, None, self._sel, what, EditsStep(changes, doubts, old, (back_fixes, back_doubts))))
        del stack[:-self.UNDO_DEPTH]
        self._refresh_plan()
        self.pageSelectionChanged.emit()
        self.message.emit(said + " Ctrl+Z undoes it.")

    def _rescan_item(self, row: int):
        e = self._entry()
        items = list(getattr(e.report, "rescan", None) or []) if e else []
        return items[row] if 0 <= row < len(items) else None

    def _printed_of(self, e: BookEntry) -> dict[int, str]:
        rep = e.report
        if rep is None or not hasattr(rep, "label_of"):
            return {}
        return {p: str(rep.label_of(p) or "") for p in range(1, e.plan.page_count + 1)}

    @Slot(int, result=str)
    def rescanOrderText(self, row: int) -> str:
        """The question before "Put in right order": the pages in the order they will go."""
        e, it = self._entry(), self._rescan_item(row)
        if not e or it is None or not getattr(it, "order", ()):
            return ""
        return pagefix.order_words(tuple(it.order), self._printed_of(e))

    @Slot(int)
    def rescanPutInOrder(self, row: int) -> None:
        e, it = self._edits_ok(), self._rescan_item(row)
        order = tuple(getattr(it, "order", ()) or ()) if it is not None else ()
        if not e or not order:
            return
        why = pagefix.order_problem(e.plan, order)
        if why:
            self.message.emit(why)
            return
        if pagefix.has_order(e.plan.page_edits, order):
            return
        self._edit_pages(e, f"put pages {min(order)}-{max(order)} in order", lambda ed: ed.add_order(order),
                         f"Pages {min(order)}-{max(order)} will go into the file in this order: "
                         + ", ".join(map(str, order)) + ". The book PDF is not changed.")

    @Slot(int)
    def rescanLeaveCopyOut(self, row: int) -> None:
        it = self._rescan_item(row)
        pages = tuple(getattr(it, "pages", ()) or ()) if it is not None else ()
        if len(pages) == 2 and self._edits_ok():
            self.selectPage(pages[1])
            self._leave_pages([pages[1]], True)

    @Slot(int, "QVariant")
    def rescanUseFile(self, row: int, url) -> None:
        """His rescan for a row: inserted where the missing pages belong, or put in place of
        the page (every page of the file for missing pages; its first page for a replace)."""
        e, it = self._edits_ok(), self._rescan_item(row)
        if not e or it is None:
            return
        path = url.toLocalFile() if isinstance(url, QUrl) else (QUrl(str(url)).toLocalFile() or str(url))
        if getattr(it, "kind", "") == "missing":
            before, after = int(getattr(it, "before", 0) or 0), int(getattr(it, "after", 0) or 0)
            self._insert_rescan(e, path, before=before, after=after)
        else:
            self._replace_page(e, int(it.page), path)

    @Slot(int)
    def rescanTakeBack(self, row: int) -> None:
        """Undo what he did about one row, as a new Undo step (Ctrl+Z puts it back)."""
        e, it = self._edits_ok(), self._rescan_item(row)
        if not e or it is None:
            return
        kind = getattr(it, "kind", "scan")
        if kind == "copy":
            pages = tuple(getattr(it, "pages", ()) or ())
            if len(pages) == 2:
                self.selectPage(pages[1])
                self._leave_pages([pages[1]], False)
        elif kind == "order":
            order = tuple(it.order)
            self._edit_pages(e, f"take back the order of pages {min(order)}-{max(order)}",
                             lambda ed: setattr(ed, "orders", [o for o in ed.orders if tuple(o) != order]),
                             f"Pages {min(order)}-{max(order)} go back to the book's order.")
        elif kind == "missing":
            before, after = int(getattr(it, "before", 0) or 0), int(getattr(it, "after", 0) or 0)
            at, d = (before, "before") if before else (after, "inserted")
            self._edit_pages(e, f"take out the inserted page(s) at page {at}",
                             lambda ed: getattr(ed, d).pop(at, None), "The inserted page(s) are taken out.")
        else:
            self._take_rescan_off(e, int(it.page))

    def _insert_rescan(self, e: BookEntry, path: str, before: int = 0, after: int = 0) -> None:
        try:
            got = pagefix.read_sources(path, every_page=True)
        except ValueError as ex:
            self.message.emit(str(ex))
            return
        at = before or after
        if not at:                       # only roughly placed (some numbers not read): his call where
            self.message.emit("Split+ is not sure where these missing pages go: some printed page numbers "
                              "could not be read. In All pages, right-click the page they follow and choose "
                              "\"Insert rescanned page after it…\".")
            return
        if not 1 <= at <= e.plan.page_count:
            return
        if pagefix.section_holding(e.plan, [at]) is None and not any(
                (s.start_page == at and s.start_y <= 1e-4) if before else (s.end_page == at and s.end_y >= 1 - 1e-4)
                for s in e.plan.sections):
            self.message.emit(f"A chapter line cuts page {at} part-way down, so it is not clear which chapter "
                              "the missing page belongs to. Move the line to the page's top or foot first.")
            return

        def change(ed: PageEdits) -> None:
            (ed.before if before else ed.inserted)[at] = got
        n = len(got)
        where = f"before page {at}" if before else f"after page {at}"
        self._edit_pages(e, f"insert {n} rescanned page{'s' if n > 1 else ''} {where}", change,
                         f"{n} page{'s' if n > 1 else ''} of '{Path(path).name}' will go in {where}. "
                         "The book PDF is not changed.")

    def _replace_page(self, e: BookEntry, page: int, path: str) -> None:
        if e.quality_running:
            self.message.emit("The page checks are still looking at this book. Replace the page when they "
                              "have finished, so their fixes are not made to your rescan.")
            return
        try:
            got = pagefix.read_sources(path, every_page=False)
        except ValueError as ex:
            self.message.emit(str(ex))
            return
        cut = [s for s in e.plan.sections if (s.start_page == page and s.start_y > 1e-4)
               or (s.end_page == page and s.end_y < 1 - 1e-4)]
        if cut:
            self.message.emit(f"A chapter line cuts page {page} part-way down; a rescan of the whole page "
                              "cannot be split there. Move the line to the page's top or foot first.")
            return
        if self._hand_lines_on(e, [page]):
            self.message.emit(f"A part line of yours cuts page {page} part-way down; a rescan of the whole page "
                              "cannot be split there. Move the line to the page's top, or take it out, in "
                              "Review (F9) first.")
            return
        src = got[0]
        names = [f"“{x.label}”" for s in e.plan.sections if s.included for x in rescanned_guesses(s, {page})]
        note = (f" A rescan is saved whole, so with parts as files {names[-1]} begins at the top of page {page}."
                if names else "")

        def change(ed: PageEdits) -> None:
            ed.replaced[page] = src
            ed.tilt.pop(page, None)      # his straightening was of the old picture (review #4)
        self._edit_pages(e, f"replace page {page} with a rescan", change,
                         f"Page {page} will come from '{src.name}'. Its old turns are taken off; turn the "
                         f"rescan in All pages if it needs it. The book PDF is not changed.{note}", clear=[page])

    def _take_rescan_off(self, e: BookEntry, page: int) -> None:
        ed = e.plan.page_edits
        if page not in ed.replaced and page not in ed.inserted and page not in ed.before:
            self.message.emit(f"Page {page} has no rescan of yours.")
            return

        was_replaced = page in ed.replaced

        def change(x: PageEdits) -> None:
            if page in x.replaced:
                x.tilt.pop(page, None)   # his straightening of the rescan is not the book page's
            x.replaced.pop(page, None)
            x.inserted.pop(page, None)
            x.before.pop(page, None)
        restore: tuple = ((), ())
        if was_replaced:                 # review #3: the book page's own turn, cleaning and questions
            rep = e.report
            restore = ([copy.copy(f) for f in getattr(rep, "fixes", None) or []
                        if f.page == page and f.kind in (FixKind.ROTATE, FixKind.CLEAN, FixKind.DROP_BLANK)],
                       [d for d in getattr(rep, "needs_you", None) or [] if d.page == page])
        self._edit_pages(e, f"take the rescan off page {page}", change,
                         f"Page {page} comes from the book again.", clear=[page] if was_replaced else [],
                         restore=restore)

    # All pages' right-click / the Pages tab, on the current page
    @Slot(int)
    def movePageBy(self, delta: int) -> None:
        e = self._edits_ok()
        if not e or not self._page:
            if e:
                self.message.emit("Click a page picture first.")
            return
        order, why = pagefix.neighbour_move(e.plan, self._page, delta)
        if why:
            self.message.emit(why)
            return
        page = self._page
        self._edit_pages(e, f"move page {page} {'earlier' if delta < 0 else 'later'}",
                         lambda ed: ed.add_order(order),
                         f"Page {page} goes one page {'earlier' if delta < 0 else 'later'} in its chapter's file.")

    @Slot("QVariant")
    def replaceCurrentPage(self, url) -> None:
        e = self._edits_ok()
        if e and self._page:
            path = url.toLocalFile() if isinstance(url, QUrl) else (QUrl(str(url)).toLocalFile() or str(url))
            self._replace_page(e, self._page, path)

    @Slot("QVariant")
    def insertAfterCurrent(self, url) -> None:
        e = self._edits_ok()
        if e and self._page:
            path = url.toLocalFile() if isinstance(url, QUrl) else (QUrl(str(url)).toLocalFile() or str(url))
            self._insert_rescan(e, path, after=self._page)

    @Slot()
    def takeRescanOff(self) -> None:
        e = self._edits_ok()
        if e and self._page:
            self._take_rescan_off(e, self._page)

    # "Straighten by hand…" (2.10): a page tilted too much for the cleaner to straighten safely.
    # The dialog (StraightenDialog.qml) shows the page turned live; nothing changes until
    # Straighten / No tilt, each ONE Undo step. Applied only in the exported files.
    @Slot(int, result=float)
    def straightenOpen(self, page: int) -> float:
        """Ask the window to open the dialog for `page`; returns (and sends) the angle to start
        at: his own straightening of it, else the tilt the page checks measured, else 0."""
        e = self._edits_ok()
        if not e:
            return 0.0
        if not 1 <= page <= e.plan.page_count:
            self.message.emit("Click a page picture first.")
            return 0.0
        self.selectPage(page)
        start = float(e.plan.page_edits.tilt.get(page, 0.0) or 0.0)
        if not start and page not in e.plan.page_edits.replaced:   # a rescan was not measured
            m = next((m for m in (getattr(e.report, "pages", None) or []) if getattr(m, "page", 0) == page), None)
            got = tilt_value(getattr(m, "skew_deg", 0.0)) if m is not None else 0.0
            start = max(-STRAIGHTEN_MAX, min(STRAIGHTEN_MAX, got))
        self.straightenAsked.emit(page, round(start, 1), self._straighten_note(e, page))
        return round(start, 1)

    def _straighten_note(self, e: BookEntry, page: int) -> str:
        """The page loses its hidden (searchable) text when it goes out as a picture, unless
        Searchable text is on: said in the dialog before he presses anything."""
        if page in e.plan.page_edits.replaced:
            return ""
        try:
            with pymupdf.open(e.plan.pdf_path) as d:
                has_text = bool(d[page - 1].get_text("text").strip())
        except Exception:  # noqa: BLE001  the note is a courtesy: never a reason to fail
            return ""
        if not has_text:
            return ""
        if self.settings.searchable_text:
            return ("This page has searchable text. Straightened, it goes out as a picture; "
                    "Searchable text (on) reads it again.")
        return ("This page has searchable text. Straightened, it goes out as a picture and loses that "
                "text, unless Searchable text is turned on (Output > More).")

    @Slot(int, float)
    def straightenPage(self, page: int, degrees: float) -> None:
        """Straighten `page` by `degrees` anticlockwise in the exported files (0 = as scanned)."""
        e = self._edits_ok()
        if not e or not 1 <= page <= e.plan.page_count:
            return
        try:
            deg = round(float(degrees), 1)
        except (TypeError, ValueError):
            return
        if deg != deg or abs(deg) > STRAIGHTEN_MAX:
            self.message.emit(f"Straighten by at most {STRAIGHTEN_MAX:.0f}° either way.")
            return
        had = float(e.plan.page_edits.tilt.get(page, 0.0) or 0.0)
        asked = any(d.page == page and _is_tilt_doubt(d) for d in e.page_doubts)
        if deg == had and not asked:
            self.message.emit(f"Page {page} is already straightened by {deg:g}°." if deg
                              else f"Page {page} has no straightening of yours.")
            return

        def change(ed: PageEdits) -> None:
            if deg:
                ed.tilt[page] = deg
            else:
                ed.tilt.pop(page, None)
        if deg:
            self._edit_pages(e, f"straighten page {page}", change,
                             f"Page {page} will be straightened by {deg:g}° in the exported files. "
                             "The book PDF is not changed.", answers=[page])
        else:
            self._edit_pages(e, f"leave page {page} as scanned", change,
                             f"Page {page} goes out as scanned, not straightened by you.", answers=[page])

    currentHasRescan = _pg_prop(lambda s: bool(s._entry() and s._entry().has_plan and s._page and (
        s._page in s._entry().plan.page_edits.replaced or s._page in s._entry().plan.page_edits.inserted
        or s._page in s._entry().plan.page_edits.before)), bool)


    @Slot()
    def toggleSelectedFix(self) -> None:
        if self._cur_fix() is not None:
            self.undoFix(self._fix)

    @Slot(int)
    def undoFix(self, i: int) -> None:
        """Fixed for you's Undo / Redo of one fix: one Ctrl+Z step (audit 2.9 B7). A turn
        undone or redone moves the print, so his part lines on that page are measured again,
        as after any turn (in the same step)."""
        e = self._entry()
        if not e or not e.has_plan or not 0 <= i < len(e.plan.fixes):
            return
        if e.uid == self._export_uid:
            self.message.emit("This book is being exported; its pages can be changed when that ends.")
            return
        f = e.plan.fixes[i]
        old = (f.page, (f.rotate_degrees, f.applied, f.reason), f.kind)
        lines = self._hand_lines_on(e, [f.page]) if f.kind == FixKind.ROTATE else []
        before = copy.deepcopy(e.plan.sections) if lines else None
        was = turnedparts.turns_of(e.plan).get(f.page, 0)
        f.applied = not f.applied                                  # undo, or redo
        moved = (turnedparts.turns_of(e.plan).get(f.page, 0) - was) % 360
        note = self._resnap_lines(e, lines, moved) if lines and moved else ""
        self._remember_pages(f"{'redoing' if f.applied else 'undoing'} the fix on page {f.page}",
                             [old], [], before)
        self._refresh_plan()
        if note:
            self.message.emit(note)

    def _doubt_edit_ok(self, i: int) -> BookEntry | None:
        e = self._entry()
        if not e or not e.has_plan or not 0 <= i < len(e.page_doubts):
            return None
        if e.uid == self._export_uid:
            self.message.emit("This book is being exported; its pages can be changed when that ends.")
            return None
        return e

    @Slot(int)
    def acceptPageDoubt(self, i: int) -> None:
        """Take the suggested fix for a doubtful page (it then shows under Fixed for you).
        One Undo step: the page's fix as it was and the question come back."""
        e = self._doubt_edit_ok(i)
        if not e:
            return
        d = e.page_doubts.pop(i)
        turns = [self._take_fix(e, d.suggested)] if d.suggested is not None else []
        self._remember_pages(f"taking the fix for page {d.page}", turns, [d])
        self._refresh_plan()

    @staticmethod
    def _take_fix(e: BookEntry, suggested: PageFix) -> tuple:
        """Put a suggested fix in force; returns the page's fix as it was, for Undo."""
        fix = copy.copy(suggested)
        fix.applied = True
        old = next((f for f in e.plan.fixes if f.page == fix.page and f.kind == fix.kind), None)
        e.plan.fixes = [f for f in e.plan.fixes if not (f.page == fix.page and f.kind == fix.kind)]
        e.plan.fixes.append(fix)
        return fix.page, None if old is None else (old.rotate_degrees, old.applied, old.reason), fix.kind

    @Slot(int)
    def dismissPageDoubt(self, i: int) -> None:
        """Leave the page as it is. One Undo step: the question comes back."""
        e = self._doubt_edit_ok(i)
        if not e:
            return
        d = e.page_doubts.pop(i)
        self._remember_pages(f"leaving page {d.page} as it is", [], [d])
        self._refresh_plan()

    @Slot(int)
    def acceptSuggestion(self, i: int) -> None:
        """A possible start from Needs you becomes a real start: the section that holds its
        page is cut there, and the new piece takes the suggestion's name."""
        e = self._entry()
        if not e or not e.has_plan or not 0 <= i < len(e.plan.suggestions) \
                or self._exporting_now(e) or self._chapter_file_refuses():
            return
        g = e.plan.suggestions[i]
        sec = self._section_of(e.plan, g.page) if g.page else -1
        if sec < 0:
            self.message.emit("No page was found for this one; use Split on the page where it begins.")
            return
        s = e.plan.sections[sec]
        if s.start_page != g.page:
            if s.paired_with is not None:
                self.message.emit("Papers and marking schemes stay in pairs; splitting is for chapters.")
                return
            self._sel = sec
            self.splitSectionAt(g.page)
            new = e.plan.sections[sec + 1]
            if new.start_page != g.page:
                return
            new.title = g.title or new.title
            try:
                new.kind = SectionKind(g.kind)
            except ValueError:
                pass
            new.certainty, new.why = Certainty.SURE, ""
            chapterticks.tick(e, new)                # "yes" confirms the new one
        else:                                        # a section starts there already: it is right
            self._remember(f"“yes” to “{g.title or 'a possible start'}”")
            s.title = s.title or g.title
            learned.answer(s)
            s.why = ""
            chapterticks.tick(e, s)
        if g.page:
            e.suggestions_taken.append(g.page)       # only now: a refused one was not taken
        e.suggestions_said.append(g)
        e.changed()
        e.plan.suggestions.pop(i)
        self._refresh_plan()

    @Slot(int)
    def dismissSuggestion(self, i: int) -> None:
        """Not a start: the suggestion leaves Needs you."""
        e = self._entry()
        if e and e.has_plan and 0 <= i < len(e.plan.suggestions):
            self._remember(f"“no” to “{e.plan.suggestions[i].title or 'a possible start'}”")
            g = e.plan.suggestions.pop(i)
            e.suggestions_said.append(g)
            if g.page:
                e.suggestions_dismissed.append(g.page)
            self._refresh_plan()

    # ---- Needs you, as cards: one answer for one page or for the whole group ----
    @Slot(int, bool)
    def answerNeed(self, i: int, yes: bool) -> None:
        """Yes / No on a card. One Undo step; the other cards stay where they are."""
        if not 0 <= i < len(self._needs.rows):
            return
        self.selectNeed(i)
        (self.reviewAccept if yes else self.reviewReject)()

    def _answers_wait(self) -> bool:
        """This book is being exported: an answer now could not be undone, so it waits."""
        e = self._entry()
        if e is not None and e.uid == self._export_uid:
            self.message.emit("This book is being exported; answer when that ends.")
            return True
        return False

    @Slot(int, int)
    def turnNeed(self, i: int, degrees: int) -> None:
        """Turn left / right on a card that asks which way. One Undo step."""
        if 0 <= i < len(self._needs.rows):
            self.selectNeed(i)
            self.reviewTurn(degrees)

    @Slot(int)
    def startElsewhere(self, i: int) -> None:
        """"It starts on p. N" on a card: the chapter starts on the page named in the reason,
        and is no longer in doubt. One Undo step."""
        rows = self._needs.rows
        e = self._entry()
        if not e or not 0 <= i < len(rows) or rows[i]["kind"] != "section" or self._answers_wait():
            return
        page = needwords.other_page(rows[i]["why"], rows[i]["page"])
        self.selectNeed(i)
        s = self._section()
        if page and s is not None:
            self.moveStartTo(page)
            if s.start_page == page:
                s.certainty, s.why = Certainty.SURE, ""
                chapterticks.tick(e, s)
                self._refresh_plan()
                self.selectedSectionChanged.emit()

    @Slot(str)
    def answerGroup(self, group: str) -> None:
        """One answer for every card of a group (the button says which), as one Undo step."""
        e = self._entry()
        rows = list(self._cards[group].rows) if group in self._cards else []
        if not e or not e.has_plan or not rows or group == "problem":
            return
        if self._answers_wait():
            return
        needs = [self._needs.rows[r["needIndex"]] for r in rows]
        n = len(needs)
        secs = e.plan.sections
        if group in ("start", "part"):
            self._remember(f"“yes” to {_plural(n, 'question')}")
            for r in needs:
                x = secs[r["sectionIndex"]]
                x = x if group == "start" else x.subsections[r["itemIndex"]]
                learned.answer(x)
                x.why = "" if group == "start" else x.why
                if group == "start":
                    chapterticks.tick(e, x)
        elif group in ("missing", "nopage"):
            self._remember(f"“no” to {_plural(n, 'possible start')}" if group == "missing"
                           else f"“OK” to {_plural(n, 'title')} not found")
            mine = {r["itemIndex"] for r in needs}
            e.suggestions_said += [g for k, g in enumerate(e.plan.suggestions) if k in mine]
            e.suggestions_dismissed += [g.page for k, g in enumerate(e.plan.suggestions) if k in mine and g.page]
            e.plan.suggestions = [g for k, g in enumerate(e.plan.suggestions) if k not in mine]
        else:
            doubts = [e.page_doubts[r["itemIndex"]] for r in needs]
            gone = {id(d) for d in doubts}
            e.page_doubts = [d for d in e.page_doubts if id(d) not in gone]
            turns = [self._take_fix(e, d.suggested) for d in doubts if group == "turn"]
            self._remember_pages(f"turning {_plural(n, 'page')}" if group == "turn"
                                 else f"“OK” to {_plural(n, 'page')}", turns, doubts)
        self._refresh_plan()
        self.selectedSectionChanged.emit()
        left = len(self._needs.rows)
        self.message.emit(f"{_plural(n, 'question')} answered" + (f", {left} left." if left else ": no questions left.")
                          + " Ctrl+Z undoes it.")

    @Slot(int)
    def reviewNeed(self, i: int) -> None:
        """A click on a card's picture: that page large (Review), with the same answers."""
        self.selectNeed(i)
        self.partsVm.openNeed(i)

    # ---- a question's words and answers: the same on its card and in Review (reviewvm.py) ----
    needOther = _pg_prop(lambda s: needwords.other_page(s._cur_need()["why"], s._cur_need()["page"])
                         if s._cur_need() and s._cur_need()["kind"] == "section" else 0, int)
    needShort = _pg_prop(lambda s: needwords.short_why(s._cur_need()["why"]) if s._cur_need() else "", str)
    reviewAcceptText = _pg_prop(lambda s: s._review_accept_text(), str)
    reviewRejectText = _pg_prop(lambda s: s._review_reject_text(), str)

    def _review_section(self) -> Section | None:
        """The doubtful section of the current row, if it is one (not a plan problem)."""
        need, e = self._cur_need(), self._entry()
        if not need or need["kind"] != "section" or not e or not e.has_plan:
            return None
        i = need["sectionIndex"]
        s = e.plan.sections[i] if 0 <= i < len(e.plan.sections) else None
        return s if s is not None and s.certainty == Certainty.CHECK else None

    def _review_question(self) -> str:
        """The card's own question, for one page."""
        need, e = self._cur_need(), self._entry()
        if not need or not e or not e.has_plan:
            return ""
        key = needwords.group_of(need, self._need < len(e.plan_problems()))
        noun = "paper" if e.plan.mode == BookMode.SAMPLE_PAPERS else "chapter"
        return need["title"] if key == "problem" else needwords.words(key, 1, noun)["question"]

    def _review_accept_text(self) -> str:
        need = self._cur_need()
        if not need:
            return ""
        if need["kind"] == "section":
            return "Yes, it starts here" if self._review_section() else ""
        if need["kind"] == "part":
            return "Yes, a new part"
        if need["kind"] == "suggestion":
            return "Yes, add it" if need["actionText"] else ""
        return f"Yes: {need['actionText'].lower()}" if need["actionText"] else ""

    def _review_reject_text(self) -> str:
        need = self._cur_need()
        if not need:
            return ""
        kind = need["kind"]
        if kind == "section":
            return "No, join it to the one before" if self._review_section() else ""
        if kind == "page" and not need["actionText"]:
            return "OK, leave it"
        return {"suggestion": "No, nothing starts here" if need["actionText"] else "OK, leave it out",
                "part": "No, same part"}.get(kind, "No, leave it as it is")

    @Slot()
    def startReview(self) -> None:
        """Needs you's "One at a time" (and F9 there): Review, at the question picked."""
        if not self._needs.rows:
            self.message.emit("No questions in this book.")
            return
        self.reviewNeed(self._need if self._cur_need() else 0)

    def _after_join(self, text: str) -> str:
        """A second message hides the first: the warning of the join just made is said with it."""
        note, self._join_note = self._join_note, ""
        return f"{note} {text}" if note else text

    def _review_next(self) -> None:
        """After an answer the answered row is gone; the same position is now the next doubt.
        (Review stays on its chapter and finds its own next question.)"""
        if self.partsVm.isOpen:
            return
        rows = self._needs.rows
        if not rows:
            self.message.emit(self._after_join("No questions are left in this book."))
            return
        self._join_note = ""
        self.selectNeed(min(max(self._need, 0), len(rows) - 1))

    @Slot()
    def reviewAccept(self) -> None:
        """Enter: the doubt is answered the suggested way (a start: it is right)."""
        need = self._cur_need()
        if not need or self._answers_wait():
            return
        if need["kind"] == "section":
            if self._review_section() is None:       # pages in no file etc.: only moving fixes it
                self.message.emit("This needs a start moved: use the arrow keys.")
                return
            self.selectSection(need["sectionIndex"])
            self.markLooksRight()
        else:
            self.acceptDoubtHere()
        self._review_next()

    @Slot()
    def reviewReject(self) -> None:
        """Delete: not a start (a doubtful chapter joins the one before), or leave the page as it is."""
        need = self._cur_need()
        if not need or self._answers_wait():
            return
        if need["kind"] == "section":
            i = need["sectionIndex"]
            if self._review_section() is None:
                self.message.emit("This needs a start moved: use the arrow keys.")
                return
            if i <= 0:
                self.message.emit("This is the first section; there is nothing before it to join.")
                return
            n_before = len(self._entry().plan.sections)
            self._sel = i - 1
            self.mergeWithNext()
            if len(self._entry().plan.sections) == n_before:     # refused (a message said why)
                self.selectSection(i)
                return
        else:
            self.dismissDoubtHere()
        self._review_next()

    @Slot(int)
    def reviewTurn(self, degrees: int) -> None:
        """Turn the page in question another way than the one suggested; that answers it.
        `degrees` is from what the screen shows, and that is the page turned the suggested way."""
        need = self._cur_need()
        if need and need["kind"] == "page" and not self._answers_wait():
            turn = degrees % 360
            if need["turn"]:             # shown turned the suggested way, whatever turn it has now
                turn = (degrees + need["turn"] - self.pageTurns.get(str(need["page"]), 0)) % 360
            if not turn:                 # back to how it was scanned
                self.reviewReject()
                return
            n = len(self._needs.rows)
            self.turnPage(turn)
            if len(self._needs.rows) < n:
                self._review_next()

    @Slot(int)
    def reviewMove(self, delta: int) -> None:
        """Left / Right: the start (or the possible start) is a page earlier or later."""
        need, e = self._cur_need(), self._entry()
        if not need or not e or not e.has_plan or not delta:
            return
        at = self._need
        if need["kind"] == "section":
            i = need["sectionIndex"]
            if not 0 <= i < len(e.plan.sections):
                return
            self.selectSection(i)
            self.nudgeStart(delta)
        elif need["kind"] == "suggestion":
            g = e.plan.suggestions[need["itemIndex"]]
            if g.page and 1 <= g.page + delta <= e.plan.page_count:
                self._remember(f"moving “{g.title or 'a possible start'}” to page {g.page + delta}")
                g.page += delta
                self._refresh_plan()
        else:
            return
        if 0 <= at < len(self._needs.rows):
            self.selectNeed(at)

    @Slot()
    def acceptDoubtHere(self) -> None:
        """Pages tab: take the suggestion for the current page's open doubt (or, on a part in
        Needs you, say the part is right)."""
        need = self._cur_need()
        if need and need["kind"] == "suggestion":
            self.acceptSuggestion(need["itemIndex"])
            return
        if need and need["kind"] == "part":
            self.partLooksRight(need["sectionIndex"], need["itemIndex"])
            return
        if self._doubt_on_page() >= 0:
            self.acceptPageDoubt(self._doubt_on_page())

    @Slot()
    def dismissDoubtHere(self) -> None:
        need = self._cur_need()
        if need and need["kind"] == "suggestion":
            self.dismissSuggestion(need["itemIndex"])
            return
        if need and need["kind"] == "part":     # "not a separate part": drop it
            self.dropPart(need["sectionIndex"], need["itemIndex"])
            return
        if self._doubt_on_page() >= 0:
            self.dismissPageDoubt(self._doubt_on_page())

    # ---- a part inside a chapter (MCQs, exercises...): from Needs you or its right-click menu
    def _part_at(self, si: int, k: int):
        """The chapter and its k-th part, or (None, None); never while this book exports."""
        e = self._entry()
        if not e or not e.has_plan or self._exporting_now(e):
            return None, None
        if not 0 <= si < len(e.plan.sections) or not 0 <= k < len(e.plan.sections[si].subsections):
            return None, None
        s = e.plan.sections[si]
        return s, s.subsections[k]

    def _part_name(self, sub) -> str:
        return sub.title or SUB_KIND_LABEL.get(sub.kind, "Part")

    @Slot(int, int)
    def partLooksRight(self, si: int, k: int) -> None:
        """The part starts where it was read: no longer a doubt. One Undo step."""
        s, sub = self._part_at(si, k)
        if sub is None or sub.certainty != Certainty.CHECK:
            return
        self._remember(f"“looks right” on “{self._part_name(sub)}”")
        learned.answer(sub)
        self._refresh_plan()

    @Slot(int, int)
    def dropPart(self, si: int, k: int) -> None:
        """Not a separate part: its pages stay in the chapter, it is no longer cut out or
        bookmarked as a part. One Undo step (Ctrl+Z puts it back)."""
        s, sub = self._part_at(si, k)
        if sub is None:
            return
        name = self._part_name(sub)
        self._remember(f"dropping the part “{name}”")
        was = s.whole
        partnames.drop(s, sub)          # a part search later must not bring it back
        del s.subsections[k]
        partnames.parts_stay(s, was)
        self._refresh_plan()
        self.message.emit(f"“{name}” is no longer a separate part; its pages stay in the chapter. "
                          "Ctrl+Z undoes it.")

    @Slot(int)
    def showInAllPages(self, page: int) -> None:
        """A right-click's "Show in All pages": that page picked (and scrolled to) in the grid."""
        e = self._entry()
        if not e or not e.has_plan or not 1 <= page <= e.plan.page_count:
            return
        self.pickPage(page, False, False)
        self.goToPlace.emit(6)

    @Slot(int)
    def showInChapters(self, page: int) -> None:
        """All pages' right-click "Show its chapter": the chapter holding that page opened in
        Chapters, its first and last page on the right."""
        e = self._entry()
        if not e or not e.has_plan:
            return
        si = self._section_of(e.plan, page)
        if si < 0:
            self.message.emit(f"Page {page} is in no chapter (left out with the front or back matter).")
            return
        self.selectSection(si)
        self.selectPage(page)
        self.setPagePanelOpen(True)
        self.goToPlace.emit(0)

    # ---- export ----------------------------------------------------------
    exporting = Property(bool, lambda s: bool(s._export_uid), notify=exportChanged)
    exportProgress = Property(float, lambda s: s._export_progress, notify=exportProgressed)
    exportStage = Property(str, lambda s: s._export_stage, notify=exportProgressed)
    exportBookName = Property(str, lambda s: (s.entry_by_uid(s._export_uid).name
                                              if s.entry_by_uid(s._export_uid) else ""), notify=exportChanged)
    lastExportFolder = Property(str, lambda s: s._last_export_dir, notify=exportChanged)

    def _options(self, e: BookEntry) -> ExportOptions:
        """The export options for this book, with what the button he pressed says about the parts.
        Every way to export that is not "Export chapters" (Ctrl+E, the ribbon, Export all ready)
        cuts the parts the chapter list shows, as the blue button does (24 Dec 2026: with "Parts as
        files" off, one part moved by him made Ctrl+E write 2 part files where the list showed 7)."""
        o = self.settings.export_options()
        if self._chapters_only:
            o.subsection_files = o.drawn_parts = False
        elif self._parts_chosen(e):
            o.subsection_files = True
        return o

    @Slot(bool)
    def exportAs(self, parts: bool) -> None:
        """The bar's two buttons. "Export chapters" writes the chapters and nothing else, even
        where he drew part lines; "Export chapters + parts" writes the parts too. The choice is
        the one setting "Parts as files" (Output > More) and stays for the next book."""
        if self._export_blocker():
            self.requestExport()             # says why, and the setting is not touched
            return
        if self._can_make_parts(self._entry()) and parts != bool(self.settings.subsection_files):
            self.setSubsectionFiles(parts)
        self._request_export(chapters_only=not parts)

    @Slot()
    def requestExport(self) -> None:
        """The ribbon's Export and Ctrl+E: what the bar's blue button does."""
        self._request_export(chapters_only=False)

    def _request_export(self, chapters_only: bool) -> None:
        """Ask once about open doubts, then export."""
        self._chapters_only = chapters_only
        why = self._export_blocker()
        if why:
            self.message.emit(why)
            return
        if self._demo:
            self.message.emit("Demo mode: nothing is written. Start Split+ without --demo to export.")
            return
        e = self._entry()
        parts = []
        n_sec, n_pages, n_parts = e.section_doubts(), len(e.page_doubts), e.part_doubts()
        noun = "paper" if e.plan.mode == BookMode.SAMPLE_PAPERS else "chapter"
        asked = [_plural(n, word) for n, word in ((n_sec, noun), (n_parts, "part"), (n_pages, "page")) if n]
        if asked:
            parts.append(" and ".join(asked) + (" is" if n_sec + n_parts + n_pages == 1 else " are") + " still in Questions")
        if e.turns_checking and not e.parts_running and not e.whole_file:
            parts.append("the parts on pages just turned are still being looked for again, so their "
                         "part-page cuts may be in the wrong place")
        if e.parts_running and not e.whole_file:
            parts.append("the parts inside the chapters are still being found, so part-page cuts "
                         "and part files would be left out")
        if e.quality_running:
            parts.append("page checks are still running, so their fixes would be left out")
        if parts:
            text = " and ".join(parts)
            self.confirmExport.emit(text[0].upper() + text[1:] + " — export anyway?")
            return
        self.exportNow()

    @Slot()
    def exportNow(self) -> None:
        why = self._export_blocker()
        if why:
            self.message.emit(why)
            return
        e = self._entry()
        said, self._existing_choice = self._existing_choice, ""
        choice = said or self.settings.if_split
        book_dir = self._book_dir_for(e.plan.pdf_path, self._options(e))
        try:
            if choice in ("ask", "replace", "missing") and other_book_in(book_dir, e.plan.fingerprint):
                # another PDF's export is there: never asked "Replace?", never written over (audit 2.9 F3)
                choice = "keep"
            elif _has_files(book_dir) and (choice == "ask" or (choice == "replace" and not said
                                                               and self._changed_by_him(e))):
                self._ask_existing(e, book_dir)     # "Already split: Replace" is no yes to losing his notes
                return
        except held.Busy:                # what is in the folder cannot be told: nothing is written over
            self.message.emit(RECORD_BUSY)
            return
        self._start_export(e, choice)

    @staticmethod
    def _record_of(e: BookEntry, plan: BookPlan) -> dict | None:
        """What he decided in this book, for corrections.record when the export of `plan` (a copy
        of e's) has ended well; None when there is nothing to measure it against."""
        engine = list(e.engine_starts)
        if e.whole_file and not engine and e.engine_plan:       # opened by 2.14 and kept open since
            engine = corrections.starts_of(e.engine_plan[0])
        if not engine:
            return None
        turned: dict[int, int] = {}
        for f in plan.fixes:
            if f.kind == FixKind.ROTATE and f.applied:
                turned[f.page] = (turned.get(f.page, 0) + f.rotate_degrees) % 360
        state, checks = pagesteps.state_of(e), getattr(e.report, "fixes", None) or []
        return {
            "fp": plan.fingerprint, "book": e.name, "page_count": plan.page_count, "engine": engine,
            "final": corrections.starts_of(plan.sections),
            "left_out": [s.start_page for s in plan.sections if not s.included],
            "suggestions_taken": list(e.suggestions_taken), "suggestions_dismissed": list(e.suggestions_dismissed),
            "hand_parts": corrections.hand_parts_of(plan.sections), "parts": corrections.parts_of(plan.sections),
            "turns": turned,
            # Split+'s own turn, put back from his last export, is not his work (the report counts his)
            "turned_by_you": sorted({f.page for f in plan.fixes
                                     if f.kind == FixKind.ROTATE and f.applied and f.reason == TURNED_BY_YOU
                                     and not pagesteps.splitplus_turn(state, f.page, f.rotate_degrees)}),
            "page_edits": None if plan.page_edits.empty else plan.page_edits.to_dict(),
            "left_out_pages": corrections.left_out_of(plan.fixes, checks, LEFT_OUT_BY_YOU),
            "undone_fixes": [] if e.whole_file else corrections.undone_of(
                plan.fixes, checks if e.quality_done else None, (TURNED_BY_YOU, LEFT_OUT_BY_YOU),
                plan.page_edits.replaced),
            "answers": corrections.answers_of(
                plan.sections, [d for d in e.page_asked if d.page not in plan.page_edits.replaced], e.page_doubts,
                e.suggestions_said, plan.suggestions, before=e.recalled.answers if e.recalled is not None else None),
            "chapter_file": e.whole_file}

    def _start_export(self, e: BookEntry, choice: str) -> None:
        """Write one book on the export lane (the checks were done by the caller)."""
        plan = copy.deepcopy(e.plan)       # he may keep editing while it writes
        there = self._book_dir_for(plan.pdf_path, self._options(e))
        self._export_note = ""
        try:
            theirs = choice in ("ask", "replace", "missing", "keep") and other_book_in(there, plan.fingerprint)
        except held.Busy:                  # the export looks again, and refuses to write over anything
            theirs = False
        if theirs:
            choice = "keep"                # another PDF's files: a new folder, theirs untouched (F3)
            self._export_note = (f"{os.path.normpath(str(there))} holds the files of another PDF with "
                                 "the same name, so these went to a new folder.")
        out_dir, options = self._resolve_existing(plan.pdf_path, self._options(e), choice)
        lib = None if e.whole_file else self.library()    # a chapter file is not a book of the history
        self._export_uid = e.uid
        self._export_edits = e.edits     # what this export covers (later edits stay unexported)
        try:
            self._export_key = bookstate.files_key(plan)
        except Exception:  # noqa: BLE001  the files come first
            log.exception("the exported plan could not be noted", extra={"book": e.name})
            self._export_key = bookstate.UNKNOWN
        self._export_parts = not self._chapters_only and self._part_files_to_write(e) > 0
        self._export_progress, self._export_stage = 0.0, "Starting"
        self._export_cancel = threading.Event()
        cancel = self._export_cancel
        uid = e.uid
        last = [0.0]

        def show(f: float, text: str) -> None:
            if self._export_uid == uid:
                self._export_progress, self._export_stage = float(f), str(text)
                self._refresh_books()
                self.exportProgressed.emit()
        tell = Latest(self._post, show)

        def progress(f: float, text: str) -> None:
            now = time.monotonic()
            if now - last[0] < 0.1 and f < 1:
                return
            last[0] = now

            tell(f, text)

        try:
            record = self._record_of(e, plan)
        except Exception:  # noqa: BLE001  the files come first: they are written without it
            log.exception("what he decided could not be put in a record", extra={"book": e.name})
            record = None
        corrections_base = self._corrections_dir
        # a joined book is remembered under its name beside the parts, not Split+'s working copy
        home = self._home_of(plan.pdf_path)
        joined = home != plan.pdf_path

        def job():
            result = export_book(plan, Path(plan.pdf_path), out_dir, options, progress, cancel.is_set,
                                 rgb_cleaner)
            if record is not None and result.status == ExportStatus.DONE:
                try:   # what he chose (only a finished export counts); never fails the export
                    corrections.record(**record, base=corrections_base)
                except Exception:  # noqa: BLE001
                    log.exception("corrections not recorded", extra={"book": record["book"]})
            if result.status == ExportStatus.DONE and lib is not None and result.out_dir:
                try:   # the history behind "already split on <date>"; never fails the export
                    lib.record_split(home, result.out_dir, len(result.files) + result.kept, plan.fingerprint,
                                     identify_from=plan.pdf_path if joined else None)
                except Exception:  # noqa: BLE001
                    log.exception("split not recorded in the history", extra={"book": plan.pdf_path})
            self._post(lambda: self._export_done(uid, result))

        self._export_lane.submit(job)
        self._refresh_books()
        self.exportChanged.emit()
        self.stateChanged.emit()

    # ---- Export all ready books ---------------------------------------------
    def _is_ready(self, e: BookEntry) -> bool:
        """Nothing left for him to decide, nothing still running, nothing blocking. Starts
        learned from OTHER books (a publisher rule) are not his own choice for this book:
        such a book waits until he has had it in front of him once."""
        return (e.has_plan and not e.running and not e.parts_running and not e.turns_checking
                and not e.section_doubts()
                and not e.page_doubts and not e.part_doubts() and not e.plan.suggestions
                and not self._learned_unseen(e) and not self._export_blocker(e))

    @staticmethod
    def _learned_unseen(e: BookEntry) -> bool:
        return e.learned is not None and getattr(e.learned, "origin", "") == "publisher" and not e.learned_seen

    readyCount = Property(int, lambda s: sum(1 for e in s._entries if s._is_ready(e)), notify=stateChanged)

    @Slot()
    def exportAllReady(self) -> None:
        """Export, one after another, every book with nothing left in doubt. Books that still
        need him are skipped and listed. A book already split here follows the "Already split"
        setting; when that is "Ask me", it is skipped (one question per book would defeat the point)."""
        if self._demo:
            self.message.emit("Demo mode: nothing is written. Start Split+ without --demo to export.")
            return
        if self._export_uid or self._batch_running:
            self.message.emit("An export is already running.")
            return
        todo, skipped = [], []
        for e in self._entries:
            why, detail = self._left_out_of_run(e)
            if why:
                skipped.append((book_short(e.name), why, detail))
            else:
                todo.append(e.uid)
        if not todo:
            self.message.emit(batchwords.nothing_to_do(skipped))
            return
        self._batch, self._batch_done, self._batch_failed, self._batch_notes = todo, [], [], []
        self._batch_skipped = [batchwords.skipped_text(*x) for x in skipped]
        self._batch_running = True
        self._next_in_batch()

    def _left_out_of_run(self, e: BookEntry) -> tuple[str, str]:
        """(why this book is not in the run (batchwords), its own words), ("", "") when it is."""
        if not e.has_plan:
            return (batchwords.HELD if e.state == BookState.HELD else batchwords.STOPPED
                    if e.state in (BookState.FAILED, BookState.CANCELLED) else batchwords.READING), ""
        if e.running:
            return batchwords.READING, ""
        if self._learned_unseen(e):
            return batchwords.LEARNED, ""
        if not self._is_ready(e):
            if e.needs_count():
                return batchwords.QUESTIONS, ""
            why = self._export_blocker(e)
            return (batchwords.BLOCKED, why) if why else (batchwords.READING, "")     # its parts are being looked for
        if self.settings.if_split == "ask" and _has_files(
                self._book_dir_for(e.plan.pdf_path, self.settings.export_options())):
            return batchwords.SPLIT, ""
        try:
            if self.settings.if_split == "replace" and self._changed_by_him(e):
                return batchwords.CHANGED, ""
        except held.Busy:
            return batchwords.BLOCKED, RECORD_BUSY
        return "", ""

    def _next_in_batch(self) -> None:
        while self._batch:
            e = self.entry_by_uid(self._batch.pop(0))
            if e is None:                       # removed meanwhile
                continue
            if not self._is_ready(e):           # he changed it meanwhile
                self._batch_skipped.append(f"{book_short(e.name)} (changed, now has questions)")
                continue
            self._chapters_only = False
            self._start_export(e, self.settings.if_split)
            return
        done, failed, skipped = self._batch_done, self._batch_failed, self._batch_skipped
        notes, self._batch_notes = self._batch_notes, []
        self._batch_done, self._batch_failed, self._batch_skipped = [], [], []
        self._batch_running = False
        self.batchFinished.emit(batchwords.summary(done, failed, skipped, notes))

    @Slot()
    def exportKeepBoth(self) -> None:
        self._existing_choice = "keep"
        self.exportNow()

    @Slot()
    def exportReplace(self) -> None:
        self._existing_choice = "replace"
        self.exportNow()

    @Slot()
    def exportMissing(self) -> None:
        """"Only the missing files": what he deleted from the folder is made again; nothing else there changes."""
        self._existing_choice = "missing"
        self.exportNow()

    def _ask_existing(self, e: BookEntry, book_dir: Path) -> None:
        """The one question when a book's folder already holds files (19 Dec 2026: it was two): what
        Replace overwrites and removes, and what is missing, all before he answers. The names are
        the export's own (same plan, same options)."""
        def listed(paths: list[Path]) -> str:
            shown = "\n".join("• " + f.name for f in paths[:4])
            return shown + (f"\n…and {len(paths) - 4} more" if len(paths) > 4 else "")
        what = "The parts of this chapter file" if e.whole_file else "This book"
        text = [f"{what} already {'have' if e.whole_file else 'has'} files in {os.path.normpath(str(book_dir))}.",
                "Keep both: the new files go to a new folder beside it."]
        missing: list[Path] = []
        try:
            over, gone, missing, total, why = self._replace_lists(e)
        except held.Busy:
            raise                            # exportNow says so
        except Exception:  # noqa: BLE001  the list is a courtesy: never a reason not to ask
            log.exception("files to be replaced not listed")
            text.append("Replace: files with the same names as the new ones are overwritten, and the last "
                        "export's files this one does not write again are removed.")
        else:
            if len(missing) == total:
                missing = []                    # nothing of this export is there: Replace writes them all
            if over:
                text.append(f"Replace: {_plural(len(over), 'file')} {'is' if len(over) == 1 else 'are'} "
                            f"overwritten:\n{listed(over)}")
            else:
                text.append("Replace: no file is overwritten.")
            mine = self._changed_by_him(e)
            if mine:
                text.append(f"You changed {_plural(len(mine), 'file')} there since the last export (your own "
                            f"notes?). Replace loses those changes; Keep both leaves them:\n{listed(mine)}")
            if gone:
                # what the last export wrote and this one does not (a renamed chapter, old parts):
                # removed, so the folder holds this export only (audit 2.9 F1, F2)
                text.append(f"{_plural(len(gone), 'old file')} from the last export "
                            f"{'is' if len(gone) == 1 else 'are'} removed (this export does not write "
                            f"{'it' if len(gone) == 1 else 'them'} again):\n{listed(gone)}")
            if missing:
                text.append(f"{_plural(len(missing), 'file')} of this export {'is' if len(missing) == 1 else 'are'} "
                            f"not there:\n{listed(missing)}")
                if why:             # only Replace (or Keep both) gives a folder that fits together
                    text[-1] += f"\nThey cannot be written alone: {why}."
                    missing = []
        self.askExisting.emit("\n\n".join(text), len(missing))

    def _replace_jobs(self, e: BookEntry):
        """(book folder, jobs, options) of a Replace export of this book, as export_book makes them."""
        from splitplus.export.exporter import _plan_jobs, _set_recipes   # read-only: the same names the export uses
        out_dir, o = self._resolve_existing(e.plan.pdf_path, self._options(e), "replace")
        book = naming.safe_name(o.book_name or Path(e.plan.pdf_path).stem, "Book")
        book_dir = Path(out_dir) / book if o.book_subfolder else Path(out_dir)
        jobs = _plan_jobs(copy.deepcopy(e.plan), o, book, book_dir)
        _set_recipes(e.plan, jobs)
        return book_dir, jobs, o

    def _changed_by_him(self, e: BookEntry) -> list[Path]:
        """The files in this book's folder that Replace would write over and he changed since."""
        from splitplus.export.exporter import changed_by_him
        try:
            book_dir, jobs, _o = self._replace_jobs(e)
            return changed_by_him(jobs, book_dir)
        except held.Busy:
            raise
        except Exception:  # noqa: BLE001  said by the export itself, with the reason
            log.exception("his changes to the exported files not looked for")
            return []

    def _replace_lists(self, e: BookEntry) -> tuple[list[Path], list[Path], list[Path], int, str]:
        """(files a Replace writes over, the old export's files it takes away, this export's files
        that are not there, how many it writes, why those cannot be written alone or ""), by the exporter's own rules (sizes compared, not
        whole files read, so the question comes at once)."""
        from splitplus.export.exporter import _old_record, missing_jobs, old_files_to_remove
        book_dir, jobs, o = self._replace_jobs(e)
        at = [Path(j.folder) / f"{j.stem}.pdf" for j in jobs]
        keep = {os.path.normcase(str(p.resolve())) for p in at}
        keep.add(os.path.normcase(str(Path(e.plan.pdf_path).resolve())))
        gone = old_files_to_remove(book_dir, _old_record(book_dir), keep,
                                   o.subsection_files or any(j.kind == "subsection" for j in jobs),
                                   o.whole_file, check_hash=False, plan=e.plan)
        away, why = missing_jobs(jobs, book_dir, e.plan, o, check_hash=False)
        missing = [Path(j.folder) / f"{j.stem}.pdf" for j in away]
        return [p for p in at if p.is_file()], gone, missing, len(jobs), why

    @Slot()
    def cancelExport(self) -> None:
        if self._export_uid:
            if self._batch:
                self._batch_skipped += [f"{book_short(x.name)} (stopped)" for x in
                                        map(self.entry_by_uid, self._batch) if x]
                self._batch = []
            self._export_cancel.set()
            self._export_stage = "Stopping…"
            self.exportChanged.emit()

    def _export_done(self, uid: int, result) -> None:
        self._export_uid = 0
        folder = str(result.out_dir) if result.out_dir else ""
        if folder:
            self._last_export_dir = folder
        if result.status == ExportStatus.DONE:
            n = len(result.files)
            text = f"{_plural(n, 'file')} written to {folder}."
            if result.removed:
                text += f" {_plural(len(result.removed), 'old file')} from the last export removed."
            if getattr(result, "left_out", 0):
                text += f" {_plural(result.left_out, 'part')} left out."
            if self._export_note:
                text += " " + self._export_note
            text = batchwords.with_warnings(text, result.warnings)
            e = self.entry_by_uid(uid)
            if e:
                e.exported_to = folder
                e.exported_edits, e.exported_key, e.went_back = self._export_edits, self._export_key, False
                e.exported_parts = self._export_parts
            self.historyVm.refresh()
            if self.settings.open_after_export and folder and os.path.isdir(folder) and not self._batch_running:
                try:
                    self._open_folder(folder)
                except Exception:  # noqa: BLE001  never fails the export
                    log.exception("output folder not opened", extra={"folder": folder})
        else:
            text = result.message
        self._refresh_books()
        self.exportChanged.emit()
        self.stateChanged.emit()
        if self._batch_running:                                     # part of "Export all ready books"
            e = self.entry_by_uid(uid)
            name = book_short(e.name) if e else "a book"
            if result.status == ExportStatus.DONE:
                self._batch_done.append(name)
                self._batch_notes += [(name, x) for x in batchwords.notes_of(result, self._export_note)]
            else:
                self._batch_failed.append(f"{name} ({text})")
            self._next_in_batch()
            return
        self.exportFinished.emit(text, result.status == ExportStatus.DONE)

    @Slot()
    def openBookFolder(self) -> None:
        """The ribbon's and the bar's "Open output folder": where the book in FRONT was exported, or
        else where it will go (audit 2.16: it opened the last exported book's, whichever was in front)."""
        e = self._entry()
        if e is None:
            self.openOutputFolder()
            return
        target = Path(self._out_dir_for(e.plan.pdf_path, self.settings.export_options())[0])
        for folder in (e.exported_to, str(target), self.settings.output_dir):
            if folder and os.path.isdir(folder):
                self._open_folder(folder)
                return
        self.message.emit("The output folder does not exist yet.")

    @Slot()
    def openOutputFolder(self) -> None:
        """The result box's button: the folder just written."""
        folder = self._last_export_dir or self.settings.output_dir
        if not folder and self._entry():
            folder = str(Path(self._home_of(self._entry().plan.pdf_path)).parent)
        if folder and os.path.isdir(folder):
            self._open_folder(folder)
        else:
            self.message.emit("The output folder does not exist yet.")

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
    welcomeTerms = Property("QVariantList", lambda s: [TERMS[k] for k in WELCOME_TERMS], constant=True)
    isPreview = Property(bool, lambda s: s.preview, constant=True)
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
        self.chaptersVm.shutdown()
        self.joinVm.shutdown()
        self.joinSetsVm.shutdown()
        self.partsVm.shutdown()
        for lane in (self._intake, self._analyse_lane, self._quality_lane, self._parts_lane, self._turn_lane,
                     self._export_lane):
            lane.stop()
        self._keep_lane.stop()
        self._keep_lane.join(5)
        if self._export_uid:
            self._export_lane.join(20)


class _Unreadable(Exception):
    pass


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

    def requestImage(self, id, size, requestedSize):  # noqa: A002
        """id = '<uid>/<page>' or '<uid>/<page>?rot=90' (the page as it will be, turned);
        '&clean=1': cleaned as the export cleans it (turned first, then straightened);
        '&tilt=<degrees>': straightened by hand, anticlockwise, as the export does it (after the
        turn, before the cleaning), the corners filled with the paper's colour."""
        try:
            head, _, query = id.partition("?")
            uid, page = (int(x) for x in head.split("/"))
            img = self._render(uid, page, requestedSize)
            args = {k: v for k, _, v in (p.partition("=") for p in query.split("&")) if k}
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

    def _render(self, uid, page, requestedSize):
        with self._lock:
            got = self._rescan_of(uid, page)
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
