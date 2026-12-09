"""View-model for the parts editor (2.4): a chapter cut into parts by hand.

He opens a chapter ("Split into parts…" on its row, the ribbon or Ctrl+P). Its
pages are shown large, one under the other. He clicks where a part begins: the
line goes to the nearest white gap between printed lines (cutline.snap) and is
refused on print with a plain reason. He can drag a line, name a part from his
own list (keys 1-9) or by typing, keep one of the finder's dashed guesses
(Enter), remove a line (Delete) and undo (Ctrl+Z, the window's one Undo).

Every change is one step of the book's own Undo stack (Backend._remember), so
Ctrl+Z works the same here as everywhere else. Lines he places or keeps are
SubSection(by_hand=True): the exporter then writes the chapter's parts as files
in a folder named like the chapter, cutting ONLY at his lines (the finder's
other guesses stay bookmarks: nothing is cut unless he accepted it).

The page pictures come from the window's own page provider; the white gaps are
measured on the "parts" lane, off the screen's thread, page by page.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.export import naming
from splitplus.export.exporter import chapter_parts, part_folder_pattern, whole_file_part_pattern
from splitplus.log import get_logger
from splitplus.models import Certainty, Section, SectionKind, SubKind, SubSection
from splitplus.subsections import cutline
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.settings import PART_NAMING_CHOICES
from splitplus.ui.workers import Lane

if TYPE_CHECKING:
    from splitplus.ui.models import Backend

log = get_logger(__name__)

TOP = -1        # the chapter's own top: where its first part begins (it cannot move or go)
NONE = -2
SAME = 0.004    # a line this close to another on the same page is that line


def _range(a: int, b: int) -> str:
    return f"p. {a}" if a == b else f"pp. {a}-{b}"


class PartsEditor(QObject):
    changed = Signal()

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self._b = backend
        self._lane = Lane("parts")
        self._lock = threading.Lock()
        self._gaps: dict[tuple[str, int, int, bool], cutline.Gaps] = {}   # (pdf, page, turn, cleaned) -> gaps
        self._open = False
        self._uid = 0                  # the book the editor is open on
        self._section: Section | None = None
        self._sel: SubSection | None = None
        self._sel_top = False
        self._pages = DictListModel(["page", "lines", "fromY", "toY"], self)
        self._parts = DictListModel(["n", "key", "name", "rangeText", "selected"], self)
        backend.stateChanged.connect(self._follow)
        backend.settingsChanged.connect(self.changed)
        backend.wholeFileReady.connect(self._open_whole)

    # ---- what the screen reads -------------------------------------------------
    pages = Property(QObject, lambda s: s._pages, constant=True)
    parts = Property(QObject, lambda s: s._parts, constant=True)
    isOpen = Property(bool, lambda s: s._open, notify=changed)
    chapterTitle = Property(str, lambda s: s._title(), notify=changed)
    rangeText = Property(str, lambda s: _range(s._section.start_page, s._section.end_page)
                         if s._section else "", notify=changed)
    names = Property(list, lambda s: s._b.settings.names(), notify=changed)
    namesText = Property(str, lambda s: "\n".join(s._b.settings.names()), notify=changed)
    selectedKey = Property(int, lambda s: s._key(), notify=changed)
    selectedName = Property(str, lambda s: s._sel_name(), notify=changed)
    selectedIsGuess = Property(bool, lambda s: bool(s._sel and not s._sel.by_hand), notify=changed)
    selectedPage = Property(int, lambda s: s._sel_page(), notify=changed)
    firstPage = Property(int, lambda s: s._section.start_page if s._section else 0, notify=changed)
    asFiles = Property(bool, lambda s: s._as_files(), notify=changed)
    wholeFile = Property(bool, lambda s: s._whole(), notify=changed)
    folderText = Property(str, lambda s: s._folder_text(), notify=changed)
    namingOptions = Property(list, lambda s: s._naming_labels(), notify=changed)
    namingIndex = Property(int, lambda s: s._naming_index(), notify=changed)

    def _title(self) -> str:
        s = self._section
        if s is None:
            return ""
        return s.title or (f"Chapter {s.number}" if s.number else "Chapter")

    def _naming_labels(self) -> list[str]:
        """The file-name choices as examples. On a chapter file they show its real names
        ("DEF - Ch-02 - Ledger - Part 2 - MCQs"), since {book} is then the file's own name."""
        e = self._b.entry_by_uid(self._uid) if self._open else None
        if not (e and e.whole_file and self._section is not None):
            return [label for label, _ in PART_NAMING_CHOICES]
        num = naming.parse_number(self._section.number)
        stem = Path(e.plan.pdf_path).stem
        out = []
        for _, pat in PART_NAMING_CHOICES:
            wp = whole_file_part_pattern(pat, num is not None).replace("{pnum}", "2").replace("{part}", "MCQs")
            out.append(naming.render(wp, stem, num or 0, self._section.title))
        return out

    def _naming_index(self) -> int:
        pats = [p for _, p in PART_NAMING_CHOICES]
        pat = self._b.settings.part_pattern
        return pats.index(pat) if pat in pats else 0

    def _key(self) -> int:
        if self._sel_top:
            return TOP
        s = self._section
        if s is None or self._sel is None:
            return NONE
        return next((k for k, x in enumerate(s.subsections) if x is self._sel), NONE)

    def _sub_at_top(self) -> SubSection | None:
        s = self._section
        if s is None:
            return None
        return next((x for x in s.subsections if x.start_page == s.start_page
                     and abs(x.start_y - s.start_y) < SAME), None)

    def _sel_name(self) -> str:
        sub = self._sub_at_top() if self._sel_top else self._sel
        return (sub.title or sub.short) if sub is not None else ""

    def _sel_page(self) -> int:
        if self._sel_top and self._section is not None:
            return self._section.start_page
        return self._sel.start_page if self._sel is not None else 0

    def _any_hand(self) -> bool:
        return bool(self._section and any(x.by_hand for x in self._section.subsections))

    def _whole(self) -> bool:
        """Open on a chapter file split later: only his lines cut it, never a guess."""
        e = self._b.entry_by_uid(self._uid) if self._open else None
        return bool(e and e.whole_file)

    def _as_files(self) -> bool:
        """Will this chapter's parts be written as files? (his lines, or "Parts as files" on)"""
        return self._whole() or self._any_hand() or bool(self._b.settings.subsection_files)

    def _cuts(self, sub: SubSection) -> bool:
        """Does this line cut the chapter into files (solid), or is it a guess (dashed)?"""
        if self._any_hand() or self._whole():
            return sub.by_hand
        return bool(self._b.settings.subsection_files)

    def _folder_text(self) -> str:
        """The part folder's name as the export will write it (its number as in the file names)."""
        s = self._section
        e = self._b._entry()
        if s is None or not e or not e.has_plan:
            return ""
        if e.whole_file:      # a new folder beside the file, named like it
            return Path(e.plan.pdf_path).stem
        num = naming.parse_number(s.number)
        if num is None:     # unnumbered: counted among the chapters, as the exporter does
            chapters = sorted((x for x in e.plan.sections if x.kind == SectionKind.CHAPTER and not naming.parse_number(x.number)
                               and getattr(x, "part", "") == getattr(s, "part", "")), key=lambda x: x.start_page)
            num = next((i for i, x in enumerate(chapters, start=1) if x is s), 1)
        return naming.render(part_folder_pattern(self._b.settings.chapter_pattern), "", num, s.title)

    # ---- opening and closing ---------------------------------------------------
    @Slot(int)
    def openFor(self, si: int) -> None:
        b = self._b
        e = b._entry()
        if not e or not e.has_plan or not 0 <= si < len(e.plan.sections):
            return
        s = e.plan.sections[si]
        if s.kind != SectionKind.CHAPTER:
            b.message.emit("Parts are for chapters: a paper or marking scheme is one file.")
            return
        if e.uid == b._export_uid:
            b.message.emit("This book is being exported; its parts can be changed when that ends.")
            return
        b.selectSection(si)
        self._uid, self._section = e.uid, s
        self._sel, self._sel_top = None, False
        self._open = True
        self._rebuild()
        self._measure(list(range(s.start_page, s.end_page + 1)))

    def _open_whole(self, uid: int) -> None:
        """A chapter file has just been opened: straight into the editor, on its one chapter."""
        e = self._b._entry()
        if e is not None and e.uid == uid and e.whole_file and not self._open:
            self.openFor(0)

    @Slot()
    def openSelected(self) -> None:
        self.openFor(self._b._sel)

    @Slot()
    def close(self) -> None:
        if self._open:
            self._open = False
            self._section = None
            self._sel, self._sel_top = None, False
            self._pages.set_rows([])
            self._parts.set_rows([])
            self.changed.emit()

    def _follow(self) -> None:
        """The plan changed (his edit, Undo, a new analysis): find the chapter again."""
        if not self._open:
            return
        b = self._b
        e = b._entry()
        if not e or e.uid != self._uid or not e.has_plan:
            self.close()
            return
        s = self._section
        if s is None or not any(x is s for x in e.plan.sections):
            # Undo puts back copies of the sections: the chapter is the one that starts where it did
            old = s
            s = next((x for x in e.plan.sections if old is not None and x.kind == SectionKind.CHAPTER
                      and x.start_page == old.start_page), None)
            if s is None:
                self.close()
                return
            self._section = s
            if self._sel is not None:
                at = (self._sel.start_page, self._sel.start_y)
                self._sel = next((x for x in s.subsections if (x.start_page, x.start_y) == at), None)
        if self._sel is not None and not any(x is self._sel for x in s.subsections):
            self._sel = None
        self._rebuild()

    # ---- the rows ----------------------------------------------------------------
    def _rebuild(self) -> None:
        s = self._section
        if s is None:
            return
        files = self._as_files()
        top_sub = self._sub_at_top()
        numbered = chapter_parts(s, only_hand=self._any_hand() or self._whole()) if files else []
        number_of: dict[tuple[int, float], int] = {(p0, round(y0, 6)): n
                                                   for n, (p0, y0, *_x) in enumerate(numbered, start=1)}
        lines_by_page: dict[int, list[dict[str, Any]]] = {}
        for k, sub in enumerate(s.subsections):
            if sub is top_sub:
                continue
            at = (sub.start_page, sub.start_y) if sub.start_y < 1.0 - 1e-6 else (sub.start_page + 1, 0.0)
            if not ((s.start_page, s.start_y) < at < (s.end_page, s.end_y)):
                continue
            cut = self._cuts(sub)
            n = number_of.get((at[0], round(at[1], 6)), 0) if cut else 0
            name = sub.title or sub.short
            label = (f"Part {n}" + (f" · {name}" if name else "")) if n else \
                (f"Guess: {name}" if not cut and name else ("Guess" if not cut else (name or "Part")))
            lines_by_page.setdefault(at[0], []).append({
                "k": k, "y": at[1], "label": label, "guess": not cut,
                "selected": sub is self._sel and not self._sel_top})
        rows = []
        for p in range(s.start_page, s.end_page + 1):
            rows.append({"page": p, "lines": sorted(lines_by_page.get(p, []), key=lambda x: x["y"]),
                         "fromY": s.start_y if p == s.start_page else -1.0,
                         "toY": s.end_y if p == s.end_page else 1.0})
        self._pages.set_rows(rows)
        parts_rows = []
        top_name = (top_sub.title or top_sub.short) if top_sub is not None else ""
        if not numbered:
            parts_rows.append({"n": 1, "key": TOP, "name": top_name or "The whole chapter",
                               "rangeText": _range(s.start_page, s.end_page), "selected": self._sel_top})
        for n, (p0, y0, p1, y1, sub) in enumerate(numbered, start=1):
            key = TOP if n == 1 else next((k for k, x in enumerate(s.subsections) if x is sub), NONE)
            name = (sub.title or sub.short) if sub is not None else ""
            sel = self._sel_top if key == TOP else (sub is not None and sub is self._sel)
            parts_rows.append({"n": n, "key": key, "name": name, "rangeText": _range(p0, p1), "selected": sel})
        self._parts.set_rows(parts_rows)
        self.changed.emit()

    # ---- white gaps (measured off the screen's thread) ----------------------------
    def _turn(self, page: int) -> int:
        return int(self._b._turn_map().get(str(page), 0))

    def _cleaned(self, page: int) -> bool:
        """Is the page cleaned (straightened) in the export? Then its gaps are measured
        on the cleaned picture: straightening moves the lines."""
        from splitplus.models import FixKind
        e = self._b._entry()
        return bool(e and e.has_plan and any(
            f.kind == FixKind.CLEAN and f.applied and f.page == page for f in e.plan.fixes))

    def _page_gaps(self, doc, page: int, turn: int, clean: bool) -> cutline.Gaps:
        if not clean:
            return cutline.page_gaps(doc[page - 1], turn)
        from splitplus.ui.models import rgb_cleaner
        return cutline.page_gaps(doc[page - 1], turn, clean=rgb_cleaner)

    def _pdf(self) -> str:
        e = self._b._entry()
        return e.plan.pdf_path if e and e.has_plan else ""

    def _measure(self, pages: list[int]) -> None:
        pdf = self._pdf()
        todo = [(p, self._turn(p), self._cleaned(p)) for p in pages]

        def work() -> None:
            import pymupdf
            try:
                with pymupdf.open(pdf) as doc:
                    for p, turn, clean in todo:
                        with self._lock:
                            if (pdf, p, turn, clean) in self._gaps:
                                continue
                        g = self._page_gaps(doc, p, turn, clean)
                        with self._lock:
                            self._gaps[(pdf, p, turn, clean)] = g
            except Exception:  # noqa: BLE001  a click measures its page itself
                log.warning("page gaps not measured ahead", exc_info=True, extra={"pages": len(todo)})
        self._lane.submit(work)

    def gaps(self, page: int) -> cutline.Gaps:
        pdf, turn, clean = self._pdf(), self._turn(page), self._cleaned(page)
        with self._lock:
            g = self._gaps.get((pdf, page, turn, clean))
        if g is None:   # not measured yet: this one page now (~30-120 ms; cleaned ~0.3 s)
            import pymupdf
            with pymupdf.open(pdf) as doc:
                g = self._page_gaps(doc, page, turn, clean)
            with self._lock:
                self._gaps[(pdf, page, turn, clean)] = g
        return g

    def _where(self, page: int, y: float) -> tuple[tuple[int, float] | None, str]:
        """Where a line placed at (page, y) goes, or why it cannot."""
        s = self._section
        if s is None or not s.start_page <= page <= s.end_page:
            return None, ""
        try:
            sy, why = cutline.snap(self.gaps(page), y)
        except Exception as e:  # noqa: BLE001
            log.exception("page gaps could not be measured", extra={"page": page})
            return None, f"Page {page} could not be read to find the white space between lines ({e})."
        if sy is None:
            return None, why
        at = (page + 1, 0.0) if sy >= 1.0 else (page, sy)
        if at <= (s.start_page, s.start_y):
            return None, "The chapter's first part begins here already."
        if at >= (s.end_page, s.end_y) or at[0] > s.end_page:
            return None, "Nothing of this chapter is below that line."
        return at, ""

    def _existing(self, at: tuple[int, float], but: SubSection | None = None) -> SubSection | None:
        s = self._section
        return next((x for x in s.subsections if x is not but and x.start_page == at[0]
                     and abs(x.start_y - at[1]) < SAME), None) if s else None

    def _edit(self, what: str) -> bool:
        b = self._b
        e = b._entry()
        if not self._open or not e or e.uid != self._uid or e.uid == b._export_uid:
            return False
        b._remember(what)
        return True

    # ---- his actions -------------------------------------------------------------
    @Slot(int, float)
    def place(self, page: int, y: float) -> None:
        """A click on a page: a new part begins at the white gap nearest to it."""
        at, why = self._where(page, y)
        if at is None:
            if why:
                self._b.message.emit(why)
            return
        same = self._existing(at)
        if same is not None:
            self._sel, self._sel_top = same, False
            self._rebuild()
            return
        if not self._edit(f"a new part on page {at[0]}"):
            return
        sub = SubSection(at[0], at[1], SubKind.THEORY, "", Certainty.SURE, "placed by you", "", by_hand=True)
        self._section.subsections.append(sub)
        self._section.subsections.sort(key=lambda x: (x.start_page, x.start_y))
        self._sel, self._sel_top = sub, False
        self._b._refresh_plan()

    @Slot(int, int, float)
    def move(self, k: int, page: int, y: float) -> None:
        """A line dragged to (page, y): it goes to the white gap nearest to it there."""
        s = self._section
        if s is None or not 0 <= k < len(s.subsections):
            return
        sub = s.subsections[k]
        at, why = self._where(page, y)
        if at is None:
            self._rebuild()                 # the line goes back where it was
            if why:
                self._b.message.emit(why)
            return
        if (sub.start_page, sub.start_y) == at:
            self._sel, self._sel_top = sub, False
            self._rebuild()
            return
        if self._existing(at, but=sub) is not None:
            self._rebuild()
            self._b.message.emit("Another part begins there already.")
            return
        if not self._edit(f"moving a part to page {at[0]}"):
            return
        sub.start_page, sub.start_y = at
        sub.by_hand, sub.certainty = True, Certainty.SURE
        s.subsections.sort(key=lambda x: (x.start_page, x.start_y))
        self._sel, self._sel_top = sub, False
        self._b._refresh_plan()

    @Slot(int)
    def select(self, key: int) -> None:
        s = self._section
        if s is None:
            return
        if key == TOP:
            self._sel, self._sel_top = None, True
        elif 0 <= key < len(s.subsections):
            self._sel, self._sel_top = s.subsections[key], False
        else:
            self._sel, self._sel_top = None, False
        self._rebuild()

    @Slot(int)
    def step(self, by: int) -> None:
        """Up / Down: the part before or after the one picked."""
        keys = [r["key"] for r in self._parts.rows if r["key"] != NONE]
        guesses = [ln["k"] for row in self._pages.rows for ln in row["lines"] if ln["guess"]]
        order = keys + [g for g in guesses if g not in keys]
        if self._section is not None:
            def place_of(key: int) -> tuple[int, float]:
                if key == TOP:
                    return (self._section.start_page, -1.0)
                x = self._section.subsections[key]
                return (x.start_page, x.start_y)
            order.sort(key=place_of)
        if not order:
            return
        cur = self._key()
        i = order.index(cur) + by if cur in order else (0 if by > 0 else len(order) - 1)
        self.select(order[max(0, min(len(order) - 1, i))])

    @Slot(str)
    def rename(self, name: str) -> None:
        """The picked part's name (typed, or from his list). "" = no name ("Part 2")."""
        name = " ".join(str(name or "").split())[:80]
        s = self._section
        if s is None or (self._sel is None and not self._sel_top):
            return
        sub = self._sub_at_top() if self._sel_top else self._sel
        if sub is not None and (sub.title or sub.short) == name and sub.by_hand:
            return
        if not self._edit(f"naming a part “{name}”" if name else "clearing a part's name"):
            return
        if sub is None:     # the chapter's top had no part of its own yet
            sub = SubSection(s.start_page, s.start_y, SubKind.THEORY, name, Certainty.SURE, "named by you",
                             name, by_hand=True)
            s.subsections.insert(0, sub)
        else:
            sub.title = sub.short = name
            sub.by_hand, sub.certainty = True, Certainty.SURE
        self._b._refresh_plan()

    @Slot(int)
    def pickName(self, n: int) -> None:
        """Keys 1-9: the n-th name of his list for the picked part."""
        names = self._b.settings.names()
        if 1 <= n <= min(9, len(names)):
            self.rename(names[n - 1])

    @Slot()
    def keep(self) -> None:
        """Enter on a dashed guess: it becomes one of his lines (it cuts the chapter)."""
        sub = self._sel
        if sub is None or sub.by_hand or self._sel_top:
            return
        # a guess sits where the finder read its heading, which may be ON the print: once
        # it cuts, it goes to the white gap nearest to it, as a click there would (review,
        # 9 Dec 2026: a kept guess at mid-line cut a printed line in two)
        at, why = self._where(sub.start_page, sub.start_y)
        if at is None:
            self._b.message.emit(why or "This part cannot cut the chapter there.")
            return
        if self._existing(at, but=sub) is not None:
            self._b.message.emit("Another part begins there already.")
            return
        if not self._edit(f"keeping the part “{sub.title or 'Part'}”"):
            return
        sub.start_page, sub.start_y = at
        self._section.subsections.sort(key=lambda x: (x.start_page, x.start_y))
        sub.by_hand, sub.certainty = True, Certainty.SURE
        self._b._refresh_plan()

    @Slot()
    def remove(self) -> None:
        """Delete: the picked line goes (its pages join the part before). The chapter's top
        cannot go; Delete there only clears its name."""
        s = self._section
        if s is None:
            return
        if self._sel_top:
            sub = self._sub_at_top()
            if sub is not None and (sub.title or sub.short):
                self.rename("")
            return
        sub = self._sel
        if sub is None:
            return
        if not self._edit(f"removing the part “{sub.title}”" if sub.title else "removing a part line"):
            return
        k = next(i for i, x in enumerate(s.subsections) if x is sub)
        del s.subsections[k]
        self._sel = None
        self._b._refresh_plan()

    @Slot(str)
    def setNames(self, text: str) -> None:
        """His list of part names (one a line), kept in his settings."""
        self._b.settings.part_names = "\n".join(" ".join(x.split()) for x in str(text or "").splitlines()
                                                if x.strip())
        self._b._save_settings()

    @Slot(int)
    def setNaming(self, i: int) -> None:
        if 0 <= i < len(PART_NAMING_CHOICES):
            self._b.settings.part_pattern = PART_NAMING_CHOICES[i][1]
            self._b._save_settings()

    def shutdown(self) -> None:
        self._lane.stop()
