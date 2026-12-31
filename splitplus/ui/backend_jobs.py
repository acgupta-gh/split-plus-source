"""What runs behind the window for each book, one after another: open it, find its chapters, look for the
parts, check the pages, read turned pages again. The answers are put into the plan here, on the window's thread.

A part of the window's Backend (models.py), which is built from these classes: every method here is one of its
methods, `self` is the whole Backend, and its signals and properties are all in models.py.
"""
from __future__ import annotations

import copy
import threading
import time
from pathlib import Path
from typing import Callable

import pymupdf
from PySide6.QtCore import Slot

from splitplus.fingerprint import fingerprint
from splitplus.library import check_book, corrections, duplicates, DupKind, learned, Library
from splitplus.library.readpages import ReadPages
from splitplus.library.splitfile import exported_info
from splitplus.log import get_logger
from splitplus.models import BookPlan, FixKind, PageFix, Section
from splitplus.subsections.finder import FINDER
from splitplus.ui import lookagain, pagesteps, partanswer, partsout, turnedparts
from splitplus.ui.backend_common import _parts_unread_text, _unread_text, _Unreadable, whole_file_plan
from splitplus.ui.books import BookEntry, BookState
from splitplus.ui.giveway import giving_way
from splitplus.ui.keepopen import Busy
from splitplus.ui.pagesteps import LEFT_OUT_BY_YOU, TURNED_BY_YOU, UNLEARN_STEP
from splitplus.ui.partanswer import plan_shape as _plan_shape
from splitplus.ui.workers import Latest

log = get_logger(__name__)


class BookJobs:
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
        e.parts_seen, e.parts_new, e.parts_by = [], [], 0
        e.looking_again = e.old_names = False
        e.chapters_seen = []
        e.page_asked, e.suggestions_said = [], []
        e.recalled = e.recalled_aside = None
        e.part_pages, e.answered, e.unanswered = ReadPages(), [], []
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
        if e.generation != gen:              # stopped, or started again, while it waited
            return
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
                    self.message.emit(f"'{e.name}' {duplicates.said(dup.message)}. Add it anyway, or skip it?")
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
            if self._alive(e, gen) and e.state == BookState.ANALYSING and not cancel.is_set():   # "Stopping…" stays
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
            with giving_way():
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
        e.old_names = e.learned is not None and getattr(e.learned, "parts_by", 0) < 2     # (see lookagain)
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
        say = ([_unread_text(e.name, plan.unread, plan.unread_why)] if plan.unread else []) \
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
                    or self.partsPlanVm.isOpen or self.workVm.busy
                    or self.workTableVm.shown or self.workKindsVm.shown
                    or self.partsTableVm.shown) and self._at_work() == e.added_at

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
        new = self.workVm.unsearched(e)
        e.answered = [c for c in self._plan_copies(e) if c is not new and not any(c is u for u in e.unanswered)]
        gen = e.generation
        self._parts_lane.submit(lambda: self._parts_job(e, gen))

    def _plan_copies(self, e: BookEntry) -> list[list[Section]]:
        """Every copy of the sections that can become the plan again: Undo's, Redo's, Review's Cancel, and the
        new working screen's "Throw away everything I changed"."""
        kept = (self.partsVm.kept_sections(e), self.workVm.kept_sections(e))
        return [step[0] for step in self._kept_steps(e) if step[0] is not None] + [x for x in kept if x is not None]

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
                if self._kept_pages is not None:
                    self._kept_pages.fill(known, work.pdf_path)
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
            if e.looking_again:            # the parts it has stay; asked again the next time Split+ starts
                e.looking_again, e.parts_done = False, True
                self._looked_again(e, [])
            else:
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
        again, before = e.looking_again, lookagain.files(e.plan)
        if again:
            lookagain.hold_starts(found.sections, searched.sections)
        if 0 < e.parts_by < FINDER:        # the old rule "only his lines cut" is gone (his word, 30 Dec 2026)
            for s in e.plan.sections:
                s.hand_only = False
        moves = partanswer.take(e.plan.sections, found.sections, searched.sections, e.plan.parts_rules, e.old_names)
        e.parts_failed = e.looking_again = e.old_names = False
        e.parts_by = FINDER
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
        if again:
            self._looked_again(e, [] if e.whole_file else lookagain.news(e, before))
            self._refresh_plan()
        self.selectedSectionChanged.emit()
        self._keep_read_pages(e)

    def _looked_again(self, e: BookEntry, new: list[int]) -> None:
        """This open book was asked for its parts again. Said once, when all of them were."""
        old = bool(new) and bool(e.exported_to)
        if old and not e.unexported:
            e.new_number()                 # its files are not what the plan makes any more
        self._again_told.append((e.name, [e.plan.sections[i].number or f"“{self._name_of(e.plan.sections[i])}”"
                                          for i in new], old))
        if any(x.looking_again for x in self._entries):
            return
        told, self._again_told = self._again_told, []
        self.message.emit(text) if (text := lookagain.words(told, self.settings.subsection_files)) else None

    def _keep_read_pages(self, e: BookEntry) -> None:
        """The answer is shown: the pages read for it are kept for next time, behind the window. A
        rescanned page is not: what was read there is the page he replaced."""
        if self._kept_pages is not None and not self._shut:
            known, leave = e.part_pages, set(e.plan.page_edits.replaced)
            self._parts_lane.submit(lambda: self._kept_pages.keep(known, leave))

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
        self._keep_read_pages(e)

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
