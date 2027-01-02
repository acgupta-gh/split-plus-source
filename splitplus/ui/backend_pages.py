"""His changes to pages: turn, straighten, leave out, page order, rescans, and the fixes the page checks
made or suggest.

A part of the window's Backend (models.py), which is built from these classes: every method here is one of its
methods, `self` is the whole Backend, and its signals and properties are all in models.py.
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pymupdf
from PySide6.QtCore import QUrl, Slot

from splitplus.export.exporter import rescanned_guesses
from splitplus.library import learned
from splitplus.log import get_logger
from splitplus.models import Certainty, FixKind, PageFix, Section, SectionKind
from splitplus.pageedits import PageEdits, tilt_value
from splitplus.ui import bookstate, chapterticks, pagefix, pagesfine, turnedparts
from splitplus.ui.backend_common import EditsStep, STRAIGHTEN_MAX
from splitplus.ui.books import BookEntry
from splitplus.ui.pagesteps import is_tilt_doubt as _is_tilt_doubt, LEFT_OUT_BY_YOU, TURNED_BY_YOU

log = get_logger(__name__)


class PageEditing:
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
        # one answer everywhere (2 Jan 2027): the same matter goes from the bad pages too; Undo brings both back
        self._say_fine(e, [it for it in getattr(e.report, "rescan", None) or [] if it.page == d.page and str(it.problem) in d.why], True)
        self._refresh_plan()

    def _say_fine(self, e: BookEntry, items: list, fine: bool) -> None:
        if items and not self._fine.put(e, items, fine):
            self.message.emit(pagesfine.NOT_KEPT)

    @Slot(int, bool)
    def warningFine(self, row: int, fine: bool) -> None:
        """"It's fine" on a line of the bad pages, or its "Take back". The book and its files are not touched, so this is
        no Undo step; where the same matter is an open question it is answered with it, and that is one."""
        e, it = self._entry(), self._rescan_item(row)
        if not e or not e.has_plan or it is None:
            return
        asked = pagesfine.question_of(e, it) if fine else -1
        if asked >= 0:
            return self.dismissPageDoubt(asked)
        self._say_fine(e, [it], fine)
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
