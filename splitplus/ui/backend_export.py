"""What the Export buttons say and do: where a book's files go, how many there will be, one book's export,
"Export all ready books", and the question when the book was split before.

A part of the window's Backend (models.py), which is built from these classes: every method here is one of its
methods, `self` is the whole Backend, and its signals and properties are all in models.py.
"""
from __future__ import annotations

import copy
import dataclasses
import os
import threading
import time
from pathlib import Path

from PySide6.QtCore import Slot

from splitplus.export import export_book, ExportStatus, naming, picked, Preset
from splitplus.export.exporter import _plan_jobs, _Refused, other_book_in, RECORD_BUSY
from splitplus.export.options import ExportOptions, MidPage, PartLayout, PICKED_FOLDER
from splitplus.library import coc_export_target, corrections, held, parse_coc_name
from splitplus.log import get_logger
from splitplus.models import BookMode, BookPlan, Certainty, FixKind, SectionKind
from splitplus.ui import batchwords, bookstate, exportwords, pagesteps, partsout
from splitplus.ui.backend_common import _has_files, _plural, rgb_cleaner
from splitplus.ui.books import BookEntry, BookState
from splitplus.ui.libraryvm import book_short
from splitplus.ui.pagesteps import LEFT_OUT_BY_YOU, TURNED_BY_YOU
from splitplus.ui.pickparts import Table
from splitplus.ui.workers import Latest

log = get_logger(__name__)


class Exporting:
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

    # ---- only the parts he picks (31 Dec 2026, export/picked.py) ----------------
    def _parts_to_pick(self, e: BookEntry) -> list:
        """Every part of this book that has a file of its own in a full export; [] = none, or it cannot be told."""
        if not self._can_make_parts(e):
            return []
        book_dir = self._book_dir_for(e.plan.pdf_path, self._options(e, True))
        try:
            return picked.parts(e.plan, self._out_dir_for(e.plan.pdf_path, self._options(e, True))[1],
                                self._book_name(e), book_dir / PICKED_FOLDER)
        except (_Refused, naming.PathTooLong):
            return []

    @staticmethod
    def _book_name(e: BookEntry) -> str:
        return naming.safe_name(Path(e.plan.pdf_path).stem, "Book")

    def _picked_jobs(self, e: BookEntry, keys, as_kind: bool, every: list | None = None):
        """(folder, jobs, options) of an export of only these parts: "Picked parts - Theory" in the book's folder, called
        after what is in it (his pick, 2 Jan 2027); where one of the names is there already, "Picked parts - Theory (2)":
        nothing is ever written over, and the book's own export stays. The name begins with PICKED_FOLDER always: that is
        how the folder scan, the joining and the start page know it."""
        _out, o = self._out_dir_for(e.plan.pdf_path, self._options(e, True))
        o = dataclasses.replace(o, book_name=o.book_name or self._book_name(e), book_subfolder=False, index_file=False,
                                picked=tuple(keys), picked_as="kind" if as_kind else "part")
        there = self._book_dir_for(e.plan.pdf_path, self._options(e, True))
        every = self._parts_to_pick(e) if every is None else every
        want = {tuple(k) for k in keys}
        said = naming.clean(Table(every).folder_words([p for p in every if p.key in want]))
        try:
            return self._picked_in(e, o, there, f"{PICKED_FOLDER} - {said}" if said else PICKED_FOLDER)
        except naming.PathTooLong:           # (no room for the words: as it was without them)
            return self._picked_in(e, o, there, PICKED_FOLDER)

    def _picked_in(self, e: BookEntry, o: ExportOptions, there: Path, name: str):
        base = there
        try:
            if other_book_in(there, e.plan.fingerprint):     # another PDF's export: beside it, never inside
                base, name = there.parent, f"{name} - {there.name}"
        except held.Busy:
            pass                             # (nothing in that folder is read or changed by this)
        n = 1
        while True:
            folder = base / (name if n == 1 else f"{name} ({n})")
            jobs = _plan_jobs(copy.deepcopy(e.plan), o, naming.safe_name(o.book_name, "Book"), folder)
            if not any((Path(j.folder) / f"{j.stem}.pdf").exists() for j in jobs):
                return folder, jobs, o
            n += 1

    def exportPicked(self, keys, as_kind: bool) -> None:
        """Write only these parts. Everything the export check says stands there already: nothing is asked."""
        why = self._export_blocker()
        if why:
            self.message.emit(why)
            return
        if self._demo:
            self.message.emit("Demo mode: nothing is written. Start Split+ without --demo to export.")
            return
        e = self._entry()
        try:
            folder, _jobs, o = self._picked_jobs(e, keys, as_kind)
        except (_Refused, naming.PathTooLong) as ex:
            self.message.emit(str(ex))
            return
        self._start_export(e, "", (folder, o))

    def _export_target_text(self) -> str:
        e = self._entry()
        if not e:
            return os.path.normpath(self.settings.output_dir) if self.settings.output_dir \
                else "A folder beside each book"
        out_dir, opts = self._out_dir_for(e.plan.pdf_path, self.settings.export_options())
        if opts.book_subfolder:
            out_dir = out_dir / Path(e.plan.pdf_path).stem
        return os.path.normpath(str(out_dir))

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
        return n * 2 if self.settings.part_layout == PartLayout.BOTH.value else n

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

    def _options(self, e: BookEntry, parts: bool | None = None) -> ExportOptions:
        """The export options for this book, with what the button he pressed says about the parts
        (parts True / False: as if "chapters + parts" / "chapters" were pressed; the export check asks for both).
        Every way to export that is not "Export chapters" (Ctrl+E, the ribbon, Export all ready)
        cuts the parts the chapter list shows, as the blue button does (24 Dec 2026: with "Parts as
        files" off, one part moved by him made Ctrl+E write 2 part files where the list showed 7)."""
        o = self.settings.export_options()
        if parts is not None:
            o.subsection_files = parts
            o.drawn_parts = o.drawn_parts and parts
        elif self._chapters_only:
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

    @Slot(bool)
    def exportChecked(self, parts: bool) -> None:
        """The export check's button (exportvm.py): as exportAs, without "export anyway?", because all
        that box says stands on the check."""
        why = self._export_blocker()
        if why:                              # (the setting is not touched)
            self.message.emit(why)
            return
        if self._demo:
            self.message.emit("Demo mode: nothing is written. Start Split+ without --demo to export.")
            return
        if self._can_make_parts(self._entry()) and parts != bool(self.settings.subsection_files):
            self.setSubsectionFiles(parts)
        self._chapters_only = not parts
        self.exportNow()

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
        n_sec += self.workVm.not_found()          # the new screen asks about those too, so the two numbers agree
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

    def _start_export(self, e: BookEntry, choice: str, only: tuple | None = None) -> None:
        """Write one book on the export lane (the checks were done by the caller). only = (folder, options) of
        the parts he picked: the book is then not exported (no history, no record, still "not exported")."""
        plan = copy.deepcopy(e.plan)       # he may keep editing while it writes
        self._export_picked = only is not None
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
        out_dir, options = only or self._resolve_existing(plan.pdf_path, self._options(e), choice)
        lib = None if e.whole_file or only else self.library()    # a chapter file is not a book of the history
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
            record = None if only else self._record_of(e, plan)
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
        the export's own (same plan, same options). The words: exportwords.existing; the facts are kept
        for the new screen's box."""
        self._existing = facts = self._existing_facts(e, book_dir)
        self.askExisting.emit(exportwords.existing(facts), 0 if facts["why"] else len(facts["missing"]))

    def _existing_facts(self, e: BookEntry, book_dir: Path) -> dict:
        """What Replace would do in that folder, and which files of this export are not there. `why` = those
        cannot be written alone; `listed` False = it could not be told."""
        out = {"uid": e.uid, "folder": os.path.normpath(str(book_dir)), "whole": e.whole_file, "listed": False,
               "over": [], "changed": [], "gone": [], "missing": [], "why": ""}
        try:
            over, gone, missing, total, why = self._replace_lists(e)
        except held.Busy:
            raise                            # exportNow says so
        except Exception:  # noqa: BLE001  the list is a courtesy: never a reason not to ask
            log.exception("files to be replaced not listed")
            return out
        if len(missing) == total:
            missing = []                     # nothing of this export is there: Replace writes them all
        out.update(listed=True, over=over, gone=gone, missing=missing, why=why if missing else "",
                   changed=self._changed_by_him(e))
        return out

    def _jobs(self, e: BookEntry, choice: str, parts: bool | None = None):
        """(book folder, jobs, options) of an export of this book, as export_book makes them; choice = what
        is done with files already there, parts as _options has it. Nothing is read or written but the
        folder's own list."""
        from splitplus.export.exporter import _plan_jobs         # read-only: the same names the export uses
        out_dir, o = self._resolve_existing(e.plan.pdf_path, self._options(e, parts), choice)
        book = naming.safe_name(o.book_name or Path(e.plan.pdf_path).stem, "Book")
        book_dir = Path(out_dir) / book if o.book_subfolder else Path(out_dir)
        return book_dir, _plan_jobs(copy.deepcopy(e.plan), o, book, book_dir), o

    def _replace_jobs(self, e: BookEntry):
        """The same of a Replace, with what each file is made from."""
        from splitplus.export.exporter import _set_recipes
        book_dir, jobs, o = self._jobs(e, "replace")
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
        self._last_result = (uid, result, self._export_note, self._export_parts)      # for the export check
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
            if e and not self._export_picked:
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
