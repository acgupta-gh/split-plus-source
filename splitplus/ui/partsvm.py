"""The part lines of a chapter, drawn by hand (2.4). Since 2.9 this is the half of the
Review screen that draws parts (reviewvm.Review adds the rest of the book).

He opens a chapter (Review on its row, the ribbon, F9 or Ctrl+P). Its
pages are shown large, one under the other. He clicks where a part begins: the
line goes to the nearest white gap between printed lines (cutline.snap) and is
refused on print with a plain reason. He can drag a line, name a part from his
own list (keys 1-9) or by typing, keep one of the finder's dashed guesses
(Enter), remove a line (Delete) and undo (Ctrl+Z, the window's one Undo).

Every change is one step of the book's own Undo stack (Backend._remember), so
Ctrl+Z works the same here as everywhere else. Lines he places, keeps or names are
SubSection(by_hand=True): the exporter then writes the chapter's parts as files
in a folder named like the chapter. With "Parts as files" on, the finder's other
guesses KEEP cutting (his pick, 18 Dec 2026: naming one part turned the chapter's
other guesses off without a word); a guess goes only by Delete, or by "do not cut"
for its kind in the parts plan (partsplanvm). With it off, only his lines make files.

The page pictures come from the window's own page provider; the white gaps are
measured on the "parts" lane, off the screen's thread, page by page.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.export import naming
from splitplus.export.exporter import chapter_parts, part_folder_pattern, part_left_out, whole_file_part_pattern
from splitplus.export.options import PartLayout
from splitplus.log import get_logger
from splitplus.models import Certainty, FixKind, Section, SectionKind, SubKind, SubSection
from splitplus.subsections import cutline, partnames
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.partrows import TOO_NEAR, hold, make_his, name_part
from splitplus.ui.partsout import shared_files
from splitplus.ui.settings import PART_NAMING_CHOICES
from splitplus.ui.workers import Lane

if TYPE_CHECKING:
    from splitplus.ui.models import Backend

log = get_logger(__name__)

TOP = -1        # the chapter's own top: where its first part begins (it cannot move or go)
NONE = -2
FIRST_HERE = "The chapter's first part begins here already."
STEP = 0.001                 # less than any gap between two lines: only "not where it stands now"
SAME = partnames.TOP_SAME    # a line this close to another on the same page is that line


def _range(a: int, b: int) -> str:
    return f"p. {a}" if a == b else f"pp. {a}-{b}"


class PartsEditor(QObject):
    changed = Signal()
    # Cancel would throw away his own work: the question to ask first (kind "cancel", the text)
    askFirst = Signal(str, str)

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
        self._mark_gen = 0             # another chapter in front: pages still to be measured are skipped
        self._pages = DictListModel(["page", "lines", "fromY", "toY", "out"], self)
        # a row is a part (n = its number) or a dashed guess (guess True, n 0, rangeText its page):
        # the guesses are listed so he can see they exist and click to their page (10 Dec 2026:
        # on a 56-page chapter file the first guess was on p. 36 and the list showed none)
        self._parts = DictListModel(["n", "key", "name", "said", "rangeText", "selected", "guess", "off"], self)
        self._guesses_listed = 0
        backend.stateChanged.connect(self._follow)
        backend.settingsChanged.connect(self.changed)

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
    goesTo = Property(str, lambda s: s._goes_to(), notify=changed)
    namingOptions = Property(list, lambda s: s._naming_labels(), notify=changed)
    namingIndex = Property(int, lambda s: s._naming_index(), notify=changed)
    changeCount = Property(int, lambda s: s._change_count(), notify=changed)
    guessCount = Property(int, lambda s: sum(1 for x in s._section.subsections if not x.by_hand)
                          if s._section else 0, notify=changed)
    keptWhole = Property(bool, lambda s: bool(s._section and s._section.whole), notify=changed)
    lineCount = Property(int, lambda s: len(s._section.subsections) if s._section else 0, notify=changed)
    guessesListed = Property(int, lambda s: s._guesses_listed if s._section else 0, notify=changed)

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
        return partnames.top_line(self._section) if self._section is not None else None

    def _sel_name(self) -> str:
        sub = self._sub_at_top() if self._sel_top else self._sel
        return partnames.name_of(sub) if sub is not None else ""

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

    def _only_hand(self) -> bool:
        """Only his lines cut: a chapter file. In a book with no parts chosen nothing is cut yet
        (guesses dashed); from his first line on, every export but "Export chapters" cuts them all."""
        return self._whole() or not self._b._parts_chosen(self._b._entry())

    def _cuts(self, sub: SubSection) -> bool:
        """Does this line cut the chapter into files (solid), or is it a guess (dashed)?
        As exporter.chapter_parts: his lines always; a guess unless only his lines cut here
        or its kind is set to "do not cut"."""
        s = self._section
        if s is not None and s.whole:
            return False
        if sub.by_hand:
            return True
        return not (self._only_hand() or (s is not None and s.hand_only) or not sub.cut)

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

    def _goes_to(self) -> str:
        """Where this chapter's part files go, as Output > More has it."""
        how = self._b.settings.part_layout
        mine = f"Its parts go in the folder “{self._folder_text()}”"
        if how == PartLayout.CHAPTER.value:
            return mine + "."
        each = "a folder for each part (“MCQs”…)"
        return f"{mine} and in {each}." if how == PartLayout.BOTH.value else f"Its parts go in {each}."

    # ---- opening and closing ---------------------------------------------------
    def guesses_changed(self, uid: int) -> None:
        """The guesses on a turned page were found again (Backend._turned_parts_done): the
        rows carry each line's place in the list, so they are built again; a picked guess
        that is gone is no longer picked."""
        s = self._section
        if not self._open or s is None or uid != self._uid:
            return
        if self._sel is not None and not any(self._sel is x for x in s.subsections):
            self._sel = None
        self._rebuild()
        self.changed.emit()

    @Slot()
    def close(self) -> None:
        if self._open:
            self._open = False
            self._section = None
            self._sel, self._sel_top = None, False
            self._pages.set_rows([])
            self._parts.set_rows([])
            self.changed.emit()

    # ---- turning pages here, keep all, keep whole (2.5 B) ----------------------
    def _change_count(self) -> int:
        raise NotImplementedError          # Review: the whole book against when it opened

    @Slot(int, int)
    def turnPage(self, page: int, degrees: int) -> None:
        """Ctrl+R / Ctrl+Shift+R / Ctrl+U or the menu: this page of the chapter turned (one Undo
        step); his lines on it are measured again on the page as it now is."""
        s = self._section
        if not self._open or s is None or not s.start_page <= page <= s.end_page:
            return
        self._b._page = page
        self._b._turn_pages([page], degrees)
        self._measure([page])

    @Slot()
    def keepAll(self) -> None:
        """Every dashed guess becomes one of his lines (one Undo step). A guess that sits on
        print or where another line is stays a guess, and he is told how many."""
        s = self._section
        if s is None:
            return
        top = self._sub_at_top()
        guesses = [x for x in s.subsections if not x.by_hand and not partnames.at_top(s, x)
                   and (s.start_page, s.start_y) < (x.start_page, x.start_y) < (s.end_page, s.end_y)]
        if not guesses:
            self._b.message.emit("There are no guesses to keep.")
            return
        taken = {(x.start_page, round(x.start_y, 4)) for x in s.subsections if x.by_hand or x is top}
        plan, left = [], 0
        for g in guesses:
            at, _why = self._where(g.start_page, g.start_y)
            key = None if at is None else (at[0], round(at[1], 4))
            if key is None or any(k[0] == key[0] and abs(k[1] - key[1]) < SAME for k in taken):
                left += 1
                continue
            taken.add(key)
            plan.append((g, at))
        if not plan:
            self._b.message.emit("No guess could be kept: each sits on print or where a line is already.")
            return
        if not self._edit(f"keeping {len(plan)} guess{'es' if len(plan) != 1 else ''}"):
            return
        self._wants_parts()
        for g, at in plan:
            old = (g.start_page, g.start_y)
            g.start_page, g.start_y = at
            partnames.moved_away(s, g, old)
            g.by_hand, g.certainty, g.cut = True, Certainty.SURE, True
        s.subsections.sort(key=lambda x: (x.start_page, x.start_y))
        self._b._refresh_plan()
        if left:
            self._b.message.emit(f"Kept {len(plan)}; {left} stayed a guess (on print, or where a line is already).")

    @Slot()
    def toggleWhole(self) -> None:
        """"Keep whole, no parts" (one Undo step): the chapter is one file and no part search cuts it.
        Its lines stay, grey, so nothing is lost and nothing needs asking; the same entry lets
        parts in again. Placing or keeping a line does too."""
        s = self._section
        if s is None or self._whole():
            return
        on = not s.whole
        if not self._edit("keeping the chapter whole" if on else "allowing parts in this chapter"):
            return
        s.keep_whole = on
        self._sel, self._sel_top = None, False
        self._b._refresh_plan()
        self._b.message.emit(f"“{self._title()}” is kept whole: one file, no parts. Ctrl+Z undoes it." if on else
                             f"“{self._title()}” can have parts again. Ctrl+Z undoes it.")

    def _wants_parts(self) -> None:
        """He placed, moved or kept a part line: the chapter is not kept whole any more."""
        if self._section is not None and self._section.keep_whole:
            self._section.keep_whole = False

    def _follow(self) -> None:
        raise NotImplementedError          # Review: the plan changed, find the chapter again

    # ---- the rows ----------------------------------------------------------------
    def _rebuild(self) -> None:
        s = self._section
        if s is None:
            return
        files = self._as_files()
        top_sub = self._sub_at_top()
        numbered = chapter_parts(s, only_hand=True if self._only_hand() else None,
                                 rescans=self._b._whole_pages(self._b._entry())) if files and not s.whole else []
        number_of: dict[tuple[int, float], int] = {(p0, round(y0, 6)): n
                                                   for n, (p0, y0, *_x) in enumerate(numbered, start=1)}
        lines_by_page: dict[int, list[dict[str, Any]]] = {}
        guess_rows: list[tuple[tuple[int, float], dict[str, Any]]] = []
        for k, sub in enumerate(s.subsections):
            if partnames.at_top(s, sub):       # the first part, which has no line of its own
                continue
            at = (sub.start_page, sub.start_y) if sub.start_y < 1.0 - 1e-6 else (sub.start_page + 1, 0.0)
            if not ((s.start_page, s.start_y) < at < (s.end_page, s.end_y)):
                continue
            cut = self._cuts(sub)
            n = number_of.get((at[0], round(at[1], 6)), 0) if cut else 0
            name = partnames.name_of(sub)      # the name its file gets
            # "do not cut" in the parts plan, or the chapter is kept whole
            off = not cut and (s.whole or not self._only_hand() and not s.hand_only)
            label = (f"Part {n}" + (f" · {name}" if name else "")) if n else \
                (f"Not cut: {name}" if off and name else f"Guess: {name}" if not cut and name
                 else ("Guess" if not cut else (name or "Part")))
            picked = sub is self._sel and not self._sel_top
            lines_by_page.setdefault(at[0], []).append({
                "k": k, "y": at[1], "label": label, "guess": not cut, "selected": picked})
            if not cut:
                guess_rows.append((at, {"n": 0, "key": k, "name": name, "rangeText": f"p. {at[0]}",
                                        "selected": picked, "guess": True, "off": off}))
        e = self._b.entry_by_uid(self._uid)
        out = {f.page for f in e.plan.fixes if f.kind == FixKind.DROP_BLANK and f.applied} if e and e.has_plan else set()
        rows = []
        for p in range(s.start_page, s.end_page + 1):
            rows.append({"page": p, "lines": sorted(lines_by_page.get(p, []), key=lambda x: x["y"]),
                         "fromY": s.start_y if p == s.start_page else -1.0,
                         "toY": s.end_y if p == s.end_page else 1.0,
                         "out": p in out})
        self._pages.set_rows(rows)
        parts_rows = []
        top_name = partnames.name_of(top_sub) if top_sub is not None and not s.whole else ""
        if not numbered:
            parts_rows.append({"n": 1, "key": TOP, "name": top_name or "The whole chapter",
                               "rangeText": _range(s.start_page, s.end_page), "selected": self._sel_top,
                               "guess": False, "off": False})
        shared = shared_files(s, [x[4] for x in numbered])
        for n, (p0, y0, p1, y1, sub) in enumerate(numbered, start=1):
            key = TOP if n == 1 else next((k for k, x in enumerate(s.subsections) if x is sub), NONE)
            name = partnames.name_of(sub) if sub is not None else ""
            sel = self._sel_top if key == TOP else (sub is not None and sub is self._sel)
            out = "  ·  left out" if part_left_out(s, sub) else ""
            out += f"  ·  {shared[n - 1][1]}" if n - 1 in shared else ""
            parts_rows.append({"n": n, "key": key, "name": name, "rangeText": _range(p0, p1) + out, "selected": sel,
                               "guess": False, "off": False})
        guess_rows.sort(key=lambda r: r[0])
        listed = parts_rows + [r for _at, r in guess_rows]
        for r, text in zip(listed, partnames.told_apart(
                [s.subsections[r["key"]] if r["key"] >= 0 else top_sub for r in listed])):
            r["said"] = text                 # the printed heading, where two parts have one name
        if s.whole:
            guess_rows = []        # kept whole: one row, nothing to keep or name (the lines show grey on the pages)
        parts_rows += [row for _at, row in guess_rows]       # after the parts, in page order
        self._guesses_listed = len(guess_rows)
        self._parts.set_rows(parts_rows)
        self.changed.emit()

    # ---- white gaps (measured off the screen's thread) ----------------------------
    def _turn(self, page: int) -> int:
        return int(self._b._turn_map().get(str(page), 0))

    def _cleaned(self, page: int):
        """Is the page cleaned (straightened) in the export, or straightened by his hand? Then
        its gaps are measured on that picture: straightening moves the lines. False, True
        (cleaned), or (cleaned, his tilt in degrees) when he straightened it by hand."""
        e = self._b._entry()
        clean = bool(e and e.has_plan and any(
            f.kind == FixKind.CLEAN and f.applied and f.page == page for f in e.plan.fixes))
        ed = getattr(e.plan, "page_edits", None) if e and e.has_plan else None
        tilt = float(ed.tilt.get(page, 0.0) or 0.0) if ed is not None else 0.0
        return (clean, tilt) if tilt else clean

    def _page_gaps(self, doc, page: int, turn: int, clean) -> cutline.Gaps:
        clean, tilt = clean if isinstance(clean, tuple) else (bool(clean), 0.0)
        if not clean and not tilt:
            return cutline.page_gaps(doc[page - 1], turn)
        from splitplus.export.pages import picture_step
        from splitplus.ui.models import rgb_cleaner
        return cutline.page_gaps(doc[page - 1], turn, clean=picture_step(tilt, rgb_cleaner if clean else None))

    def _pdf(self) -> str:
        e = self._b._entry()
        return e.plan.pdf_path if e and e.has_plan else ""

    def _measure(self, pages: list[int]) -> None:
        pdf, gen = self._pdf(), self._mark_gen
        todo = [(p, self._turn(p), self._cleaned(p)) for p in pages]

        def work() -> None:
            import pymupdf
            try:
                with pymupdf.open(pdf) as doc:
                    for p, turn, clean in todo:
                        if gen != self._mark_gen:      # he has gone on to another chapter
                            return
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
            sy, why = (0.0, "") if self._rescanned(page) else cutline.snap(self.gaps(page), y)
        except Exception as e:  # noqa: BLE001
            log.exception("page gaps could not be measured", extra={"page": page})
            return None, f"Page {page} could not be read to find the white space between lines ({e})."
        if sy is None:
            return None, why
        at = (page + 1, 0.0) if sy >= 1.0 else (page, sy)
        if at <= (s.start_page, s.start_y):
            return None, FIRST_HERE
        if at >= (s.end_page, s.end_y) or at[0] > s.end_page:
            return None, "Nothing of this chapter is below that line."
        return at, ""

    def gap_for(self, sub: SubSection) -> float | None:
        """Where a guess of the finder may cut as a line of HIS: its own height when that is in a
        white gap, else the gap nearest to it; None = on print with none near. The export refuses
        a line of his that is on print, and writes nothing (24 Dec 2026: naming a guess made it
        his where the finder had read it, so a new name could stop the whole export)."""
        if self._rescanned(sub.start_page):
            return sub.start_y
        try:
            g = self.gaps(sub.start_page)
        except Exception:  # noqa: BLE001
            log.exception("page gaps could not be measured", extra={"page": sub.start_page})
            return None
        if cutline.snap(g, sub.start_y, reach=0.0)[0] is not None:
            return sub.start_y
        y = cutline.snap(g, sub.start_y)[0]
        return y if y is not None and 0.0 < y < 1.0 else None

    def _rescanned(self, page: int) -> bool:
        """His rescan stands for this page: it is saved whole, so a part can only begin at its top."""
        e = self._b._entry()
        return bool(e and e.has_plan and page in e.plan.page_edits.replaced)

    def _say_rescan(self, page: int) -> None:
        if self._rescanned(page):
            self._b.message.emit(f"Page {page} is your rescan, which is saved whole: the part begins at its top.")

    def _existing(self, at: tuple[int, float], but: SubSection | None = None) -> SubSection | None:
        s = self._section
        return next((x for x in s.subsections if x is not but and x.start_page == at[0]
                     and abs(x.start_y - at[1]) < SAME), None) if s else None

    def _edit(self, what: str) -> bool:
        b = self._b
        e = b._entry()
        if not self._open or not e or e.uid != self._uid or b._exporting_now(e):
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
        if partnames.at_top(self._section, SubSection(*at)):
            self.select(TOP)
            self._b.message.emit(FIRST_HERE)
            return
        same = self._existing(at)
        if same is not None:
            self._sel, self._sel_top = same, False
            self._rebuild()
            return
        if not self._edit(f"a new part on page {at[0]}"):
            return
        sub = SubSection(at[0], at[1], SubKind.THEORY, "", Certainty.SURE, "placed by you", "", by_hand=True)
        near = next((x for x in partnames.guesses(self._section) if not partnames.at_top(self._section, x)
                     and partnames.twin_of(x, [sub]) is not None), None)
        if near is not None:            # his line stands for that guess: it has its name too
            sub.kind, sub.title, sub.short, sub.group = near.kind, near.title, near.short, near.group
            sub.left_out = near.left_out
        self._section.subsections.append(sub)
        self._section.subsections.sort(key=lambda x: (x.start_page, x.start_y))
        self._wants_parts()
        self._sel, self._sel_top = sub, False
        self._b.line_moved(sub)
        self._b._refresh_plan()
        self._say_rescan(at[0])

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
        if partnames.at_top(s, SubSection(*at)):
            self._rebuild()
            self._b.message.emit(FIRST_HERE)
            return
        if self._existing(at, but=sub) is not None:
            self._rebuild()
            self._b.message.emit("Another part begins there already.")
            return
        if not self._edit(f"moving a part to page {at[0]}"):
            return
        old = None if sub.by_hand else (sub.start_page, sub.start_y)
        sub.start_page, sub.start_y = at
        if old is not None:
            partnames.moved_away(s, sub, old)
        self._wants_parts()
        sub.by_hand, sub.certainty, sub.cut = True, Certainty.SURE, True
        s.subsections.sort(key=lambda x: (x.start_page, x.start_y))
        self._sel, self._sel_top = sub, False
        self._b.line_moved(sub)
        self._b._refresh_plan()
        self._say_rescan(at[0])

    @Slot(int)
    def nudgeLine(self, by: int) -> None:
        """Shift+Up / Shift+Down: the picked line goes to the white gap before / after it (a page's top is one)."""
        s, sub = self._section, self._sel
        if s is None or not s.subsections:
            return
        if sub is None or self._sel_top:
            self._b.message.emit("The chapter's first part begins with the chapter: Left and Right move that." if self._sel_top
                                 else "Pick a part line first (Up and Down).")
            return
        k = next((i for i, x in enumerate(s.subsections) if x is sub), -1)
        if k < 0:
            return
        page, y = sub.start_page, sub.start_y
        try:
            here = self._stops(page)
            if by > 0:
                to = next(((page, g) for g in here if g > y + STEP), (page + 1, 0.0))
            else:
                up = [g for g in here if g < y - STEP]
                to = (page, up[-1]) if up else (page - 1, self._stops(page - 1)[-1]) if page > s.start_page else None
        except Exception as e:  # noqa: BLE001
            log.exception("page gaps could not be measured", extra={"page": page})
            self._b.message.emit(f"Page {page} could not be read to find the white space between lines ({e}).")
            return
        if to is None:
            self._b.message.emit(FIRST_HERE)
            return
        if to[0] > s.end_page:
            self._b.message.emit("Nothing of this chapter is below that line.")
            return
        self.move(k, *to)

    def _stops(self, page: int) -> list[float]:
        """The places on a page where a line may stand, top to bottom."""
        return [0.0] if self._rescanned(page) else [0.0, *((a + b) / 2 for a, b in self.gaps(page).gaps if a > 0.0)]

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
        """The picked part's name (typed, or from the list). "" = no name ("Part 2").
        A list name, or a spelling of one ("exercise", "Multiple Choice Questions"), is
        written as the list has it, with that name's kind; a name of his own keeps the
        part's kind (partnames.set_name). The other lines of the chapter are not touched."""
        name = partnames.typed(name)[:80]
        s = self._section
        if s is None or (self._sel is None and not self._sel_top):
            return
        sub = self._sub_at_top() if self._sel_top else self._sel
        if sub is not None and partnames.name_of(sub) == name and sub.by_hand:
            return
        held = [] if sub is None else hold(s, sub, [k for k, x in enumerate(s.subsections) if self._cuts(x)],
                                           self.gap_for, name=name)
        if held is None:
            self._b.message.emit(TOO_NEAR)
            self.changed.emit()
            return
        if not self._edit(f"naming a part “{name}”" if name else "clearing a part's name"):
            return
        make_his(s, held)
        whole_page = (sub is not None and self._rescanned(sub.start_page) and 0.0 < sub.start_y
                      and not self._sel_top and self._existing((sub.start_page, 0.0), but=sub) is None)
        stays = name_part(s, sub, name, whole_page, None if self._sel_top or whole_page else self.gap_for)
        self._b.line_moved(s)
        self._b._refresh_plan()
        if stays:
            self._b.message.emit(stays)

    @Slot(str, result=str)
    def nameHint(self, text: str) -> str:
        """The list name a typed name will be saved as ("" = it is saved as typed)."""
        return partnames.hint(text)

    @Slot(str, result=list)
    def nameChoices(self, text: str) -> list:
        """The names offered under the name box as he types."""
        return partnames.matching(text, partnames.names_offered(self._b.settings.names()))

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
        old = (sub.start_page, sub.start_y)
        sub.start_page, sub.start_y = at
        partnames.moved_away(self._section, sub, old)
        self._wants_parts()
        self._section.subsections.sort(key=lambda x: (x.start_page, x.start_y))
        sub.by_hand, sub.certainty, sub.cut = True, Certainty.SURE, True
        self._b.line_moved(sub)
        self._b._refresh_plan()
        self._say_rescan(at[0])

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
        was = s.whole
        partnames.drop(s, sub)         # a part search later must not bring it back as a guess
        del s.subsections[k]
        partnames.parts_stay(s, was)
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
