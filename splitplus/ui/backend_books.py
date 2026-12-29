"""The list of books: add, pick, remove, find the chapters again, books joined from parts, and what is
said about the book in front.

A part of the window's Backend (models.py), which is built from these classes: every method here is one of its
methods, `self` is the whole Backend, and its signals and properties are all in models.py.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from PySide6.QtCore import QUrl, Slot

from splitplus.library import duplicates, joinparts
from splitplus.log import get_logger
from splitplus.models import BookPlan
from splitplus.ui import bookstate
from splitplus.ui.backend_common import _in_quotes, _plural
from splitplus.ui.books import BookEntry, BookState
from splitplus.ui.joinvm import pages_continue
from splitplus.ui.libraryvm import book_short

log = get_logger(__name__)


class BookList:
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

    def _files_being_made(self) -> list[str]:
        """What is writing files just now, a sentence each. (Reading a folder or matching chapters is
        not: stopping that loses nothing, so closing does not ask about it.)"""
        out = ["An export is running."] if self._export_uid else []
        out += [w for w in (self.chaptersVm.writing, self.joinSetsVm.writing, self.joinVm.writing) if w]
        return out + (["The joined book is being saved."] if self._saving_joined else [])

    @Slot(bool, result="QVariantMap")
    def closeQuestion(self, losing: bool) -> dict:
        """What the window asks before it closes while files are being made ({} = nothing is). `losing`:
        changes are lost too, so that is in this one question (audit 2.16, 13: a join was stopped unasked)."""
        now = [] if self._shut else self._files_being_made()       # (an update closes it: all is stopped already)
        if not now:
            return {}
        if now == ["An export is running."]:
            title, keep = "An export is running", "Keep exporting"
            text = "Closing now stops the export. Finished files are kept; the one being written is removed."
        elif len(now) == 1:
            title, keep = "Files are still being made", "Keep working"
            text = f"{now[0]} Closing now stops it. What is finished stays; the one being made is not saved."
        else:
            title, keep = "Files are still being made", "Keep working"
            text = f"{' '.join(now)} Closing now stops them. What is finished stays; what is being made is not saved."
        return {"title": title, "keep": keep, "text": text + (f"\n\n{self._unexported_text()}" if losing else "")}

    def bring_back_books(self) -> None:
        if self._keep is not None:
            self._keep.bring_back()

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

    def _duplicate_text(self) -> str:
        e = self._entry()
        info = e.duplicate if e else None
        if info is None:
            return ""
        text = f"'{e.name}' {duplicates.said(info.message)}."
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
            if e.state == BookState.QUEUED:
                # only waiting its turn: stopped now, not when the book ahead is done (audit 2.16, 14). The
                # job still in the queue is of an older generation, so it does nothing when its turn comes
                e.generation += 1
                e.state, e.stage = BookState.CANCELLED, ""
            else:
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
        e.part_pages.fresh = True       # he asked for it: no page is taken from the cache (27 Dec 2026)
        self._refresh_plan()
        self.selectedSectionChanged.emit()
