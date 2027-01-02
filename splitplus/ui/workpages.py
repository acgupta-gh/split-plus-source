"""All pages, and Bad pages and fixes, in the new screens (stage 4 of the redesign): app.workPages in QML.

It says what the two places show and which of today's Backend slots a press means; it holds no rule about books
or pages and makes no change of its own, so the old and the new screens can never drift apart. The pages picked
are Backend's too. Its own are three things: which place is open (WorkView says so), the page in front of him
there, and the row in front in the list of bad pages.

A row of that list is found again in the book at the moment it is pressed: the page checks, Undo and a search can
change the lists behind it, and a press must never land on another page's fix. Lists and words: workpagerows.py.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.models import SectionKind
from splitplus.ui import pagefix, workpagerows as rows_
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.workmenus import LINE, _entry
from splitplus.ui.workrows import _left_out, holder, noun

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry
    from splitplus.ui.models import Backend

ONE_ONLY = "one page only"
GONE = "That line is not in the list any more. Nothing was changed."
OTHER_BOOK = "Another book is in front now, so the scan was not used. Nothing was changed."


class PagesWork(QObject):
    told = Signal()                         # something shown differs
    reveal = Signal(int)                    # scroll this page into view
    pickFile = Signal(str, int)             # "replace" | "insert": a page; "row": a row of app.rescan
    askOrder = Signal(int)                  # a row of app.rescan: the box with the pages in their new order
    went = Signal()                          # the working screen has something new in front: this place closes

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self.b = backend
        self._cells = DictListModel(rows_.CELLS, self)
        self._bad = DictListModel(rows_.BAD, self)
        self._panel = ""
        self._here = 0                      # the page in front (the grid's, or the picked row's)
        self._at = ""                       # the row in front, by its key
        self._uid = 0
        self._base: list[dict[str, Any]] = []        # the grid without what is picked: only a change of the book makes it anew
        self._meant: dict[str, tuple] = {}           # row key -> what it stood for when it was shown
        self._file_for: tuple | None = None          # (book, what, arg, what the row stood for) a file is being picked for
        self._order_for: tuple | None = None
        self._menu: tuple[str, int, str, float] = ("", 0, "", 0.0)       # where, page, row, place on the page
        self._stale, self._holding, self._old = True, 0, True
        self._shown: tuple = ()
        self._front = dict(rows_.FRONT)
        backend.stateChanged.connect(self._book_told)
        backend.pickedChanged.connect(self._picks_told)
        backend.pageSelectionChanged.connect(self._follow)

    def shutdown(self) -> None:
        """(No thread and no timer of its own.)"""
        self._panel = ""

    # ---- what QML reads ---------------------------------------------------------------
    panel = Property(str, lambda s: s._panel, notify=told)
    cells = Property(QObject, lambda s: s._cells, constant=True)
    bad = Property(QObject, lambda s: s._bad, constant=True)
    sayText = Property(str, lambda s: s._say(), notify=told)
    outText = Property(str, lambda s: s._out_text(), notify=told)
    at = Property(str, lambda s: s._at, notify=told)
    checksNote = Property(str, lambda s: rows_.checks_note(s.b, s._entry(), s._panel), notify=told)
    againCount = Property(int, lambda s: s._count(1), notify=told)
    fixedCount = Property(int, lambda s: s._count(2), notify=told)
    mineCount = Property(int, lambda s: s._count(3), notify=told)
    front = Property("QVariantMap", lambda s: s._front, notify=told)
    listAt = Property(int, lambda s: (s._row(s._at) or {}).get("list", 1), notify=told)      # which list of Bad pages he is in

    def _entry(self) -> "BookEntry | None":
        e = self.b._entry()
        return e if e is not None and e.has_plan else None

    def _count(self, n: int) -> int:
        return sum(1 for r in self._bad.rows if r["list"] == n and not r["head"]) if self._panel == "bad" else 0

    def _picked(self) -> list[int]:
        return self.b._picked_pages()

    def _pages(self) -> list[int]:
        """The pages a button acts on: the picked ones, else the page in front."""
        return (self._picked() if self._panel == "pages" else []) or ([self._here] if self._here else [])

    def _say(self) -> str:
        n, e = len(self._picked()), self._entry()
        if e is None or not self._here:
            return ""
        return f"{n} pages picked" if n > 1 and self._panel == "pages" else rows_.page_words(e, self._cell(self._here), self._here)

    def _cell(self, page: int) -> dict[str, Any] | None:
        rows = self.b.allPages.rows
        return rows[page - 1] if 0 < page <= len(rows) else None

    def _all_out(self, pages: list[int]) -> bool:
        e = self._entry()
        return bool(pages) and e is not None and all(_left_out(e, p) for p in pages)

    def _out_text(self) -> str:
        pages = self._pages()
        return ("Keep them" if len(pages) > 1 else "Keep it") if self._all_out(pages) else "Leave out"

    # ---- keeping up with the book --------------------------------------------------------
    def _book_told(self) -> None:
        self._stale = True
        self._follow()

    def _picks_told(self) -> None:
        if self._panel == "pages" and not self._holding and self.b._page:
            self._here = self.b._page            # picked from outside ("Show in all pages")
        self._follow()

    def _follow(self) -> None:
        self._old = True
        if self._panel and not self._holding:
            self._build()

    @contextmanager
    def _held(self):
        """One press is several signals: the lists are built once, when it is all done. And the page in front
        stays the one he sees, whatever else the edit has picked on its way."""
        self._holding += 1
        try:
            yield
        finally:
            if self._holding == 1 and self._panel:
                self._aim()
            self._holding -= 1
            if not self._holding and self._panel and self._old:
                self._build()

    def _aim(self) -> None:
        """Today's slots act on Backend's page (and its picked ones): the page in front here, and no page picked
        behind the list of bad pages."""
        b, e = self.b, self._entry()
        if e is None or not 1 <= self._here <= e.plan.page_count:
            return
        if self._panel == "bad" and b._picked:
            b.pickNoPages()
        if b._page != self._here:
            b.selectPage(self._here)

    def _build(self) -> None:
        self._old, e = False, self._entry()
        uid = e.uid if e is not None else 0
        if uid != self._uid:                     # another book: nothing of the last one stays in front
            self._uid, self._here, self._at, self._stale = uid, 0, "", True
        if e is None:
            self._here, self._at = 0, ""
        elif not 1 <= self._here <= e.plan.page_count:
            self._here = min(max(self.b._page, 1), e.plan.page_count)
        if self._panel == "pages":
            if self._stale:
                self._base, self._stale = rows_.cells(self.b, e) if e is not None else [], False
            picked = self.b._picked
            self._cells.set_rows([dict(r, picked=r["page"] in picked, cur=r["page"] == self._here) for r in self._base])
        elif self._panel == "bad":
            self._build_bad(e)
        self._front = rows_.front(e, self._here, self._row(self._at) if self._panel == "bad" else None,
                                  self._item(self._at)) if e is not None else dict(rows_.FRONT)
        shown = (self._panel, uid, self._here, self._say(), self._out_text(), self._at, self.checksNote,
                 self.againCount, self.fixedCount, self.mineCount, self._front)
        if shown != self._shown:
            self._shown = shown
            self.told.emit()

    def _build_bad(self, e: "BookEntry | None") -> None:
        rows = rows_.bad(self.b, e) if e is not None else []
        keys, before = [r["key"] for r in rows if not r["head"]], [r["key"] for r in self._bad.rows if not r["head"]]
        if self._at not in keys:                 # it went: the one now in its place, else the last
            i = before.index(self._at) if self._at in before else 0
            self._at = keys[min(i, len(keys) - 1)] if keys else ""
            page = next((r["page"] for r in rows if r["key"] == self._at), 0)
            if page:
                self._here = page
        self._meant = {k: rows_.meaning(self.b, e, k) for k in keys}
        self._bad.set_rows([dict(r, on=not r["head"] and r["key"] == self._at) for r in rows])

    # ---- the places open and close ----------------------------------------------------------
    @Slot(str)
    def show(self, what: str) -> None:
        """WorkView opened "pages" or "bad", or closed them ("")."""
        what = what if what in ("pages", "bad") else ""
        if what != self._panel:
            self._stale = True
        b, self._panel, self._old = self.b, what, True
        e = self._entry()
        if not what or e is None:
            self._shown = ()
            return self._build()
        if e.uid != self._uid:
            self._build()
        with self._held():
            self._here = b._page if 1 <= b._page <= e.plan.page_count else 1
            if what == "pages":
                if len(b._picked) < 2:
                    b.pickPage(self._here, False, False)
            else:
                b.pickNoPages()
                self._build_bad(e)
                row = self._row(self._at)
                if row is not None and row["page"]:
                    self._here = row["page"]
        if what == "pages":
            self.reveal.emit(self._here)

    @Slot(int)
    def showList(self, n: int) -> None:
        """Bad pages, at its list n (1 to scan again, 2 fixed by Split+, 3 changed by him); an empty one: the next."""
        if self._panel != "bad":
            self.show("bad")
        self.listStep(0, n)

    def listStep(self, by: int, n: int = 0) -> bool:
        """The first row of the list after (or before) this one; False = there is none that way."""
        rows = [r for r in self._bad.rows if not r["head"]]
        row = self._row(self._at)
        now = n or (row["list"] if row else 0)
        ways = [now, *range(now + 1, 5), *range(now - 1, 0, -1)] if not by else \
            list(range(now + 1, 5)) if by > 0 else list(range(now - 1, 0, -1))
        to = next((r for k in ways for r in rows if r["list"] == k), None)
        if to is not None:
            self.rowAt(to["key"])
        return to is not None

    @Slot(int, result=bool)
    def nextList(self, by: int) -> bool:
        """Ctrl+Tab / Ctrl+Shift+Tab in Bad pages; False after the last list: on to the next question."""
        return self.listStep(1 if by >= 0 else -1)

    # ---- picking pages --------------------------------------------------------------------------
    def _pick(self, page: int, shift: bool = False, ctrl: bool = False) -> bool:
        b, e = self.b, self._entry()
        if e is None or not 1 <= page <= e.plan.page_count:
            return False
        with self._held():
            if shift and not b._anchor:          # (after "Pick none" or on opening: the run begins at the page in front)
                b._anchor = self._here
            b.pickPage(page, shift, ctrl)
            self._here = page
        return True

    @Slot(int, bool, bool)
    def pick(self, page: int, shift: bool, ctrl: bool) -> None:
        self._pick(page, shift, ctrl)

    @Slot(int, bool)
    def step(self, by: int, shift: bool) -> None:
        """Arrows, PgUp / PgDn, Home / End: so many pages on, stopping at the first and the last."""
        e = self._entry()
        if e is not None and self._pick(max(1, min(e.plan.page_count, self._here + by)), shift):
            self.reveal.emit(self._here)

    @Slot(int, result=bool)
    def jump(self, page: int) -> bool:
        """A page number typed in All pages."""
        e = self._entry()
        if e is None:
            return False
        if not self._pick(page):
            self.b.message.emit(f"The book has pages 1 to {e.plan.page_count}.")
            return False
        self.reveal.emit(page)
        return True

    @Slot()
    def space(self) -> None:
        self._pick(self._here, False, True)

    @Slot()
    def pickAll(self) -> None:
        with self._held():
            self.b.pickAllPages()

    @Slot()
    def pickMarked(self) -> None:
        if not self.b.markedCount:
            return self.b.message.emit("No page looks sideways.")
        with self._held():
            self.b.pickMarkedPages()
            self._here = self._picked()[0]
        self.reveal.emit(self._here)

    @Slot(result=bool)
    def escape(self) -> bool:
        """True: several pages were picked, now only one is. False: nothing to give up, the place closes."""
        picked = self._picked()
        if self._panel != "pages" or len(picked) < 2:
            return False
        return self._pick(self._here if self._here in picked else picked[0])

    # ---- what the buttons and keys do: each is one of today's slots -----------------------------------
    def _one(self) -> bool:
        """Some things are done to one page only: said, never done to whichever page was pressed last."""
        if self._panel == "pages" and len(self._picked()) > 1:
            self.b.message.emit("This is done to one page at a time. Pick only that page first.")
            return False
        return bool(self._here)

    def _do(self, fn) -> None:
        with self._held():
            self._aim()
            fn()

    @Slot(int)
    def turn(self, degrees: int) -> None:
        self._do(lambda: self.b.turnPicked(degrees))

    @Slot()
    def leaveOrKeep(self) -> None:
        self._do(lambda: self.b.leaveOutPicked(not self._all_out(self._pages())))

    @Slot()
    def start(self) -> None:
        """"A chapter starts here" / "Not a chapter start"."""
        self._do(self.b.chapterStart.toggle)

    @Slot()
    def part(self) -> None:
        """"A part begins here": the working screen opens at this page with the new part shown, to be kept there."""
        if self._one():
            self._new("part", self._here, 0.0)

    def _new(self, what: str, page: int, y: float) -> None:
        """(It says why when it cannot; when it can, this place closes and the working screen shows it.)"""
        self.b.workVm.placeNew(what, page, y)
        at = self.b.workVm.at
        if at is not None and at.kind == "new":
            self.show("")
            self.went.emit()

    @Slot(int)
    def move(self, by: int) -> None:
        if self._one():
            self._do(lambda: self.b.movePageBy(by))

    @Slot()
    def straighten(self) -> None:
        if self._one():
            self._do(lambda: self.b.straightenOpen(self._here))

    @Slot()
    def openChapter(self) -> None:
        self._open(self._here)

    @Slot()
    def showLarge(self) -> None:
        """The page he picked, large, only to be read."""
        if self._entry() is not None and self._here:
            self.b.workVm.showPage(self._here)
            self.show("")
            self.went.emit()

    def _open(self, page: int) -> None:
        e = self._entry()
        if e is None or not page:
            return
        if self.b._section_of(e.plan, page) < 0:
            return self.b.message.emit(f"Page {page} is in no {noun(e)}.")
        self.b.workVm.openPage(page)
        self.show("")
        self.went.emit()

    # ---- the rows of Bad pages ------------------------------------------------------------------------
    def _row(self, key: str) -> dict[str, Any] | None:
        return next((r for r in self._bad.rows if r["key"] == key and not r["head"]), None) if key else None

    def _item(self, key: str) -> Any:
        e = self._entry()
        return rows_.item_of(self.b, e, key) if e is not None and key else None

    def _still(self, key: str) -> dict[str, Any] | None:
        """The row, if it still stands for what it showed; else he is told and the list is read again."""
        e, row = self._entry(), self._row(key)
        if e is not None and row is not None and rows_.meaning(self.b, e, key) == self._meant.get(key):
            return row
        self._book_told()
        self.b.message.emit(GONE)
        return None

    @Slot(str)
    def rowAt(self, key: str) -> None:
        row = self._row(key)
        if row is None:
            return
        with self._held():
            self._at, self._old = key, True
            if row["page"]:
                self._here = row["page"]

    @Slot(int)
    def rowStep(self, by: int) -> None:
        keys = [r["key"] for r in self._bad.rows if not r["head"]]
        if keys:
            i = keys.index(self._at) if self._at in keys else 0
            self.rowAt(keys[max(0, min(len(keys) - 1, i + by))])

    @Slot(str)
    def rowDo(self, key: str) -> None:
        """The row's first button (a done one has only "Take back")."""
        row = self._still(key)
        if row is None:
            return
        self.rowAt(key)
        what, n = rows_.split(key)
        if what == "fix":
            return self._do(lambda: self.b.undoFix(rows_.fix_index(self._entry(), key)))
        if row["done"]:
            return self.rowBack(key)
        kind = rows_.kind_of(self._item(key))
        if not row["button"]:
            return self.b.message.emit(rows_.NO_PLACE) if kind == "missing" else None
        if self.b._edits_ok() is None:           # exporting, or a chapter file: said, and no box opens for nothing
            return
        if kind == "copy":
            self._do(lambda: self.b.rescanLeaveCopyOut(n))
        elif kind == "order":
            if self.orderOf(n):
                self._order_for = (self._uid, n, self._meant[key])
                self.askOrder.emit(n)
        else:
            self._ask_file("row", n, self._meant[key])

    @Slot(str)
    def rowBack(self, key: str) -> None:
        """"Take back": only of what is in force, so a second press does not put it in force again."""
        row = self._still(key)
        if row is None or not row["done"]:
            return
        self.rowAt(key)
        what, n = rows_.split(key)
        self._do((lambda: self.b.undoFix(rows_.fix_index(self._entry(), key))) if what == "fix"
                 else (lambda: self.b.warningFine(n, False)) if row["list"] == 4
                 else lambda: self.b.rescanTakeBack(n))

    @Slot(str)
    def rowFine(self, key: str) -> None:
        """"It's fine": the line goes to the last list, and the next one to look at comes in front."""
        row = self._still(key)
        if row is None or not row["fine"]:
            return
        self.rowAt(key)
        open_ = [r["key"] for r in self._bad.rows if r["fine"]]
        i = open_.index(key)
        after = (open_[i + 1:] + open_[:i][::-1])[:1]
        self._do(lambda: self.b.warningFine(rows_.split(key)[1], True))
        if after and (self._row(key) or {}).get("list") == 4:
            self.rowAt(after[0])

    @Slot(int, result=list)
    def orderOf(self, row: int) -> list:
        """The pages in the order they will go; [] when that cannot be done (and he is told why)."""
        e, it = self._entry(), self.b._rescan_item(row)
        order = tuple(getattr(it, "order", ()) or ()) if it is not None else ()
        if e is None or not order:
            return []
        why = pagefix.order_problem(e.plan, order)
        if why:
            self.b.message.emit(why)
            return []
        printed = self.b._printed_of(e)
        return [{"page": p, "printed": printed.get(p, ""), "moved": p != q} for p, q in zip(order, sorted(order))]

    @Slot(int)
    def orderYes(self, row: int) -> None:
        asked, self._order_for = self._order_for, None
        if asked != (self._now_uid(), row, self._meaning_of(row)):
            return self.b.message.emit(GONE)     # another book, or another list, since the box was opened
        self._do(lambda: self.b.rescanPutInOrder(row))

    def _now_uid(self) -> int:
        e = self._entry()
        return e.uid if e is not None else 0

    def _meaning_of(self, row: int) -> tuple:
        return rows_.meaning(self.b, self._entry(), f"again:{row}")

    # ---- his rescans ---------------------------------------------------------------------------------------
    def _ask_file(self, what: str, arg: int, meant: tuple = ()) -> None:
        self._file_for = (self._now_uid(), what, arg, meant)
        self.pickFile.emit(what, arg)

    @Slot(str, int, "QVariant")
    def filePicked(self, what: str, arg: int, url: Any) -> None:
        """Windows' picker gave a file for `what`. It may have stood open for long: a scan is never put in
        another book than the one it was picked for, nor in another row's place."""
        b, asked = self.b, self._file_for
        self._file_for = None
        if asked is not None and asked[0] != self._now_uid():
            return b.message.emit(OTHER_BOOK)
        if asked is None or asked[1:] != (what, arg, self._meaning_of(arg) if what == "row" else ()):
            return b.message.emit(GONE)

        def do() -> None:
            if what == "row":
                b.rescanUseFile(arg, url)
            elif what in ("replace", "insert"):
                b.selectPage(arg)
                (b.replaceCurrentPage if what == "replace" else b.insertAfterCurrent)(url)
        with self._held():
            do()

    # ---- the page menu, one for all the new screens ----------------------------------------------------------
    @contextmanager
    def _as_picked(self, page: int):
        """Outside All pages a menu is about the page clicked, not about pages still picked there."""
        b = self.b
        kept = b._picked, b._anchor
        b._picked, b._page = {page}, page
        try:
            yield
        finally:
            b._picked, b._anchor = kept

    @Slot(int, str, result=list)
    @Slot(int, str, float, result=list)
    def menu(self, page: int, where: str, y: float = 0.0) -> list:
        """The entries for page `page` of `where`: "pages" (All pages; page 0 = beside the pages), "bad", or any
        other name (the large page of the working screen; y = the height clicked)."""
        e = self._entry()
        if e is None or page and not 1 <= page <= e.plan.page_count:
            self._menu = ("", 0, "", 0.0)
            return []
        self._menu = (where, page, "", y)
        if where == "pages" and page and page not in self.b._picked:
            self._pick(page)
        elif where == "pages" and page and page != self._here:
            with self._held():                   # of several picked: the one clicked is in front now
                self._here, self._old = page, True
        out = self._page_entries(e, page, where) if page else []
        if where == "pages":
            n, marked = len(self._picked()), self.b.markedCount
            out += ([LINE] if out else []) + [
                _entry("pg:all", "Pick all pages", "Ctrl+A"),
                _entry("pg:marked", f"Pick the ones that look sideways ({marked})" if marked else "Pick the ones that look sideways", on=marked)]
            if page:
                out.append(_entry("pg:one", "Pick only this one", on=n > 1))
        return out + [LINE, _entry("pg:undo", self.b._undo_text() or "Undo", "Ctrl+Z", self.b._undo_text()),
                      _entry("pg:redo", self.b._redo_text() or "Redo", "Ctrl+Y", self.b._redo_text())]

    def _page_entries(self, e: "BookEntry", page: int, where: str) -> list:
        b, grid = self.b, where == "pages"
        pages = self._picked() if grid else [page]
        many = len(pages) > 1
        free = grid or where == "bad" or not (b.workVm.at is not None and b.workVm.at.kind == "new")    # (placing something)
        start = b.chapterStart
        if grid:
            text, can = start.shortText, start.can
        else:
            was = b._page
            with self._as_picked(page):
                text, can = start.shortText, start.can
            b._page = was
        if text.startswith("A "):
            text = f"A new {noun(e)} begins here"
        s = holder(e.plan, page, self._menu[3])
        ed = e.plan.page_edits

        def one(what: str, words: str, keys: str = "", on: bool = True) -> dict[str, Any]:
            return _entry(what, words, ONE_ONLY if many else keys, on and not many)

        def turn(what: str, words: str, keys: str) -> dict[str, Any]:
            return _entry(what, f"{words} ({len(pages)} pages)" if many else words, keys, free)
        out = [one("pg:start", text, "C", can and free)]
        if noun(e) == "chapter":
            out.append(one("pg:part", "A part begins here", "P", free and s is not None and s.kind == SectionKind.CHAPTER))
        keep = self._all_out(pages)
        out += [LINE, turn("pg:right", "Turn right", "R"), turn("pg:left", "Turn left", "Shift+R"),
                turn("pg:over", "Turn upside down", "U"),
                _entry("pg:out", (f"{'Keep' if keep else 'Leave out'} ({len(pages)} pages)" if many else
                                  "Keep the page" if keep else "Leave the page out"), "L", free),
                LINE, one("pg:straight", "Straighten by hand"), one("pg:replace", "Use a rescan instead"),
                one("pg:insert", "Put a rescanned page in after it")]
        if not many and (page in ed.replaced or page in ed.inserted or page in ed.before):
            out.append(_entry("pg:off", "Take the rescan off"))
        out += [one("pg:earlier", "Move earlier", "Alt+Left"), one("pg:later", "Move later", "Alt+Right"), LINE,
                *([one("pg:large", "Show it with its chapter")] if grid else []), one("pg:zoom", "Enlarge", "Z"), one("pg:open", f"Open its {noun(e)}", "Enter")]
        return out if grid else out + [_entry("pg:grid", "Show in all pages", "G")]

    @Slot(str, result=list)
    def rowMenu(self, key: str) -> list:
        """A row's own buttons first, then its page's menu. It is about that row, not about the one in front."""
        row = self._row(key)
        if row is None:
            self._menu = ("", 0, "", 0.0)
            return []
        out = [_entry("pg:do", row["button"], "Enter")] if row["button"] else []
        if row["fine"]:
            out.append(_entry("pg:fine", row["fine"]))
        if row["back"]:
            out.append(_entry("pg:back", row["back"], "Del"))
        rest = self.menu(row["page"], "bad") if row["page"] else []
        self._menu = ("bad", row["page"], key, 0.0)
        return out + ([LINE] if out and rest else []) + rest

    @Slot(str)
    def menuDo(self, what: str) -> None:
        """One entry of the last menu asked for, done to what it was asked for."""
        where, page, key, y = self._menu
        e, b = self._entry(), self.b
        if e is None or not where or not what.startswith("pg:"):
            return
        what = what[3:]
        if what in ("undo", "redo"):
            work = b.workVm
            return getattr(work if work.shown else b, what + ("" if work.shown else "Edit"))()
        if what in ("do", "back"):
            return self.rowDo(key) if what == "do" else self.rowBack(key)
        if what == "fine":
            return self.rowFine(key)
        if what in ("all", "marked", "one"):
            return {"all": self.pickAll, "marked": self.pickMarked, "one": lambda: self._pick(page)}[what]()
        if not 1 <= page <= e.plan.page_count:
            return
        if key:
            self.rowAt(key)
        if where == "pages":
            return self._do_picked(what, page)
        self._do_page(what, page, y, where)

    def _do_picked(self, what: str, page: int) -> None:
        turns = {"right": 90, "left": 270, "over": 180}
        if what in turns:
            return self.turn(turns[what])
        if what in ("replace", "insert"):
            return self._ask_rescan(what, page) if self._one() else None
        {"start": self.start, "part": self.part, "out": self.leaveOrKeep, "straight": self.straighten,
         "off": lambda: self._do(self.b.takeRescanOff), "earlier": lambda: self.move(-1), "later": lambda: self.move(1),
         "large": self.showLarge, "open": self.openChapter}[what]()

    def _do_page(self, what: str, page: int, y: float, where: str) -> None:
        """In Bad pages and in the working screen: this page alone, whatever is still picked in All pages."""
        b, e = self.b, self._entry()
        work = b.workVm
        own = work.shown and where != "bad"      # (the working screen says what was done, and goes on after a question)

        def alone(fn) -> None:
            with self._held(), self._as_picked(page):
                b.selectPage(page)
                fn()
            b._refresh_grid()                    # (what is picked there is as it was)
        if what in ("right", "left", "over"):
            deg = {"right": 90, "left": 270, "over": 180}[what]
            if own:
                return work._on_page(page, lambda: b._turn_pages([page], deg), f"Page {page} is turned. Ctrl+Z puts it back.")
            alone(lambda: b._turn_pages([page], deg))
        elif what == "out":
            out = not _left_out(e, page)
            if own:
                return work._on_page(page, lambda: b._leave_pages([page], out),
                                     f"Page {page} is left out of its file." if out else f"Page {page} is kept.")
            alone(lambda: b._leave_pages([page], out))
        elif what == "start":
            starts = any(s.start_page == page for s in e.plan.sections)
            if own and not starts:
                return self._new("chapter", page, 0.0)
            alone(b.chapterStart.toggle)
        elif what == "part":
            self._new("part", page, y)
        elif what == "straight":
            alone(lambda: b.straightenOpen(page))
        elif what in ("replace", "insert"):
            self._ask_rescan(what, page)
        elif what == "off":
            alone(b.takeRescanOff)
        elif what in ("earlier", "later"):
            alone(lambda: b.movePageBy(-1 if what == "earlier" else 1))
        elif what == "open":
            self._open(page)
        elif what == "grid":
            b.showInAllPages(page)

    @Slot(int)
    def askRescan(self, page: int) -> None:
        """"Use a rescan" of a menu elsewhere: Windows' picker, then that page alone."""
        self._ask_rescan("replace", page)

    def _ask_rescan(self, what: str, page: int) -> None:
        if self.b._edits_ok() is not None:       # (else he is told why, before the picker opens)
            self._ask_file(what, page)
