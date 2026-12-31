"""The parts plan for the whole book (18 Dec 2026, his pick A).

Naming parts chapter by chapter, one page at a time, was ~5 parts x 25 chapters of
work per book. Here each KIND of part found in the book is one row ("MCQs, found in
21 chapters"): its name, set ONCE (the list's short standard name by default, or
his own), whether it is cut into files of its own, and whether those files are left out
of the export (26 Dec 2026). A kind that stands twice in a chapter under two printed
headings has a row for each heading (partnames.alike). "One file" (27 Dec 2026): where a kind comes more
than once in a chapter, its parts go into one file there; a tick of the KIND, so its rows share it. Done applies the rows to
every chapter. Chapters where a part of that kind is not as the row says (a name
he gave it in Review, a line of his where the row says "do not cut", a chapter
where only his lines cut since an export before 2.13) are listed: "Review them"
opens Review on the first, "Use the plan there too" makes them follow the row.

Nothing changes until Done, which is ONE Undo step; Cancel / Esc throw the rows
away (asking first when something was changed). Review stays for exceptions.
"""
from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.log import get_logger
from splitplus.models import Section, SectionKind
from splitplus.subsections import partnames
from splitplus.ui import partsout
from splitplus.ui.listmodel import DictListModel

if TYPE_CHECKING:
    from splitplus.models import SubSection
    from splitplus.ui.models import Backend

log = get_logger(__name__)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


class _Row:
    def __init__(self, key: str) -> None:
        self.key = key                     # partnames.row_key: the kind, and its heading when it has two
        self.chapters: list[int] = []      # plan section indexes holding a part of this kind
        self.name = ""
        self.cut = True
        self.was_name = ""
        self.was_cut = True
        self.out: bool | None = False      # left out of the export: True, False, None = in some chapters only
        self.was_out: bool | None = False
        self.outs = 0                      # how many of its files are left out now
        self.files = 0                     # how many files it makes now
        self.one = False                   # "One file": its parts of a chapter go into one file
        self.was_one = False
        self.repeats = False               # it comes more than once in a chapter, cut there or not
        self.several: list[int] = []       # the chapters where "One file" puts files together
        self.most = 0                      # ... and the most files it does in one of them
        self.use_here = False              # "Use the plan there too": the chapters that differ follow it

    @property
    def changed(self) -> bool:
        return self.name != self.was_name or self.cut != self.was_cut or self.use_here \
            or self.out != self.was_out or self.one != self.was_one


class PartsPlan(QObject):
    openChanged = Signal()
    changed = Signal()
    askFirst = Signal(str, str)            # "cancel", the question

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self._b = backend
        self._uid = -1
        self._rows: list[_Row] = []
        self._only: set[int] | None = None        # the chapters looked at and changed; None = all (always, in this window)
        self._split: dict[str, set[str]] = {}      # kinds with a row for each printed heading
        self._current = -1
        self._model = DictListModel(["key", "name", "printed", "found", "cut", "out", "outText", "canLeave", "one", "canOne", "oneText", "differ", "differText", "changed",
                                     "current", "canCut", "useHere"], self)
        # "Keep whole, no parts", every chapter in one list (19 Dec 2026): [plan index, tick, as it was]
        self._whole: list[list] = []
        self._whole_model = DictListModel(["title", "rangeText", "whole"], self)

    # ---- what the screen reads -------------------------------------------------
    rows = Property(QObject, lambda s: s._model, constant=True)
    isOpen = Property(bool, lambda s: s._uid >= 0, notify=openChanged)
    current = Property(int, lambda s: s._current, notify=changed)
    dirty = Property(bool, lambda s: any(r.changed for r in s._rows) or s._whole_changes() > 0, notify=changed)
    wholeRows = Property(QObject, lambda s: s._whole_model, constant=True)
    wholeText = Property(str, lambda s: s._whole_text(), notify=changed)
    summary = Property(str, lambda s: s._summary(), notify=changed)
    names = Property(list, lambda s: partnames.names_offered(s._b.settings.names()), notify=changed)

    def _entry(self):
        e = self._b.entry_by_uid(self._uid) if self._uid >= 0 else None
        return e if e is not None and e.has_plan else None

    def _sections(self) -> list[Section]:
        e = self._entry()
        return e.plan.sections if e is not None else []

    def _mine(self, i: int) -> bool:
        return self._only is None or i in self._only

    def _summary(self) -> str:
        if not self._rows:
            e = self._entry()
            if e is not None and e.parts_running:
                return "The parts are still being looked for. Open this again in a moment."
            return "No parts found in this book. In Review (F9) you can click where each part begins."
        n = len({i for r in self._rows for i in r.chapters})
        kinds = len({partnames.kind_of_row(r.key) for r in self._rows})
        return (f"{_plural(kinds, 'kind')} of part in {_plural(n, 'chapter')}. "
                "Set each name once; it is used in every chapter.")

    # ---- the rows ---------------------------------------------------------------
    def _parts_of(self, s: Section, key: str) -> list["SubSection"]:
        return [x for x in s.subsections if partnames.row_key(x, self._split) == key]

    def _files_of(self, r: _Row) -> list[tuple[Section, "SubSection"]]:
        """The files parts of this row make now, in every chapter."""
        e = self._entry()
        rescans = self._b._whole_pages(e) if e is not None else ()
        secs = self._sections()
        return [(secs[i], x) for i in r.chapters for x in partsout.files_of(secs[i], rescans)
                if x is not None and partnames.row_key(x, self._split) == r.key]

    def _to_join(self, e, kind: str) -> dict[int, int]:
        """The most files of this kind that "One file" makes one of, in each chapter: files with one
        name (a bookmark is no file, and two names he gave them stay two files)."""
        out: dict[int, int] = {}
        rescans = self._b._whole_pages(e) if e is not None else ()
        for i, s in enumerate(e.plan.sections if e is not None else ()):
            if not self._mine(i):
                continue
            names = Counter(partnames.name_of(x).casefold() for x in partsout.files_of(s, rescans)
                            if x is not None and partnames.key_of(x) == kind)
            out[i] = max(names.values(), default=0)
        return out

    def _read(self) -> None:
        """One row per kind of part in the chapters, as most of its guesses are now."""
        secs = self._sections()
        self._split = partnames.alike(secs)
        rows: dict[str, _Row] = {}
        votes: dict[str, dict[str, int]] = {}           # names: the guesses decide, his lines break ties
        cuts: dict[str, dict[bool, int]] = {}           # cut: the guesses only (his lines always cut)
        for i, s in enumerate(secs):
            if not self._mine(i) or s not in partnames.chapters_of([s]) or s.whole:
                continue
            for x in s.subsections:
                k = partnames.row_key(x, self._split)
                if not k:
                    continue
                r = rows.setdefault(k, _Row(k))
                if i not in r.chapters:
                    r.chapters.append(i)
                guess_here = not x.by_hand and not s.hand_only
                v = votes.setdefault(k, {})
                name = partnames.name_of(x)
                v[name] = v.get(name, 0) + (2 if guess_here else 1)
                if guess_here and not partnames.at_top(s, x):
                    c = cuts.setdefault(k, {})
                    c[bool(x.cut)] = c.get(bool(x.cut), 0) + 1
        order = {n: j for j, n in enumerate(partnames.STANDARD)}
        for k, r in rows.items():
            name = max(votes[k].items(), key=lambda kv: kv[1])[0]
            c = cuts.get(k) or {True: 1}
            r.name = r.was_name = name or partnames.kind_of_row(k)
            r.cut = r.was_cut = c.get(True, 0) >= c.get(False, 0)
            files = self._files_of(r)
            r.files, r.outs = len(files), sum(1 for _s, x in files if x.left_out)
            r.out = r.was_out = None if 0 < r.outs < r.files else r.outs > 0
        ones = {str(k) for s in partnames.chapters_of(secs) for k in s.one_file or ()}
        for r in rows.values():
            kind = partnames.kind_of_row(r.key)
            r.repeats = any(sum(1 for x in s.subsections if partnames.key_of(x) == kind) > 1
                            for i, s in enumerate(secs) if self._mine(i) and s.kind == SectionKind.CHAPTER and not s.whole)
            times = self._to_join(self._entry(), kind)
            r.several, r.most = [i for i, n in times.items() if n > 1], max(times.values(), default=0)
            r.one = r.was_one = kind in ones
        self._rows = sorted(rows.values(), key=lambda r: (order.get(partnames.kind_of_row(r.key), len(order)),
                                                          r.key.lower()))

    def _differ(self, r: _Row) -> list[tuple[int, str]]:
        """(section index, why) for each chapter Done would NOT bring in line with the row: his own
        part named or cut otherwise, or a chapter where only his own lines cut. A guess named or cut
        otherwise is no exception: Done changes it in every chapter."""
        secs = self._sections()
        out = []
        for i in r.chapters:
            s = secs[i]
            why = ""
            for x in self._parts_of(s, r.key):
                top = partnames.at_top(s, x)
                if x.by_hand and partnames.name_of(x) != r.name:
                    why = f"named “{partnames.name_of(x)}” there"
                elif top:
                    continue
                elif x.by_hand and not r.cut:
                    why = "your line cuts there"
                elif not x.by_hand and s.hand_only and r.cut:
                    why = "only your own lines cut there"
                elif not x.by_hand and not s.hand_only and r.cut == r.was_cut and bool(x.cut) != r.cut:
                    why = "cut there" if x.cut else "not cut there"    # the tick is not changed: Done leaves it
                if why:
                    break
            if why:
                out.append((i, why))
        return out

    def _printed(self, r: _Row) -> str:
        """The heading this row stands for, where its kind has a row for each."""
        w = r.key.partition("|")[2]
        return f"in the book: “{partnames.SAID.get(w, w)}”" if w else ""

    def _can_leave(self, r: _Row) -> bool:
        """Only a part with a file of its own can be left out of the export."""
        if r.cut and not r.was_cut:
            return True
        return r.files > 0 and (r.cut or any(x.by_hand for _s, x in self._files_of(r)))

    def _one_text(self, r: _Row) -> str:
        if not r.several:
            return "It comes only once in each chapter, so there is nothing to put together" if not r.repeats else \
                "Nothing to put together now: where it comes more than once, it is not cut or has names of its own"
        where = f"It comes more than once in {_plural(len(r.several), 'chapter')} (up to {r.most} times)"
        return where + (": one file there, in the book's order" if r.one
                        else ": a file for each now. Tick to put them in one file")

    def _chapter_name(self, i: int) -> str:
        s = self._sections()[i]
        return s.title or (f"Chapter {s.number}" if s.number else f"the chapter on p. {s.start_page}")

    # ---- chapters kept whole -------------------------------------------------------
    def _whole_changes(self) -> int:
        return sum(1 for _i, on, was in self._whole if on != was)

    def _whole_text(self) -> str:
        on = [self._chapter_name(i) for i, on, _was in self._whole if on]
        if not on:
            return "No chapter is kept whole: each one with parts can be cut."
        return (f"{_plural(len(on), 'chapter')} kept whole, no parts: " + ", ".join(on[:3])
                + (f" and {len(on) - 3} more" if len(on) > 3 else ""))

    @Slot(int, bool)
    def setWhole(self, j: int, on: bool) -> None:
        if 0 <= j < len(self._whole) and self._whole[j][1] != bool(on):
            self._whole[j][1] = bool(on)
            self._publish()

    def _publish(self) -> None:
        out: list[dict[str, Any]] = []
        for j, r in enumerate(self._rows):
            d = self._differ(r)
            if d and r.use_here:
                text = f"{_plural(len(d), 'chapter')} will follow this row too"
            elif d:
                names = ", ".join(f"{self._chapter_name(i)} ({why})" for i, why in d[:2])
                text = f"{_plural(len(d), 'chapter')} differ: {names}" + ("…" if len(d) > 2 else "")
            else:
                text = ""
            out.append({"key": r.key, "name": r.name, "printed": self._printed(r),
                        "found": f"in {_plural(len(r.chapters), 'chapter')}",
                        "out": 1 if r.out is None else 2 if r.out else 0,        # Qt's own numbers for a tick box
                        "outText": f"left out in {r.outs} of {r.files}" if r.out is None else "",
                        "canLeave": self._can_leave(r),
                        "one": r.one, "canOne": r.repeats or r.one, "oneText": self._one_text(r),
                        "cut": r.cut, "differ": len(d), "differText": text, "changed": r.changed,
                        "current": j == self._current, "useHere": r.use_here,
                        # the part at a chapter's top never cuts (the chapter starts there)
                        "canCut": any(not partnames.at_top(self._sections()[i], x)
                                      for i in r.chapters for x in self._parts_of(self._sections()[i], r.key))})
        self._model.set_rows(out)
        secs = self._sections()
        self._whole_model.set_rows([{"title": self._chapter_name(i), "whole": on,
                                     "rangeText": f"p. {secs[i].start_page}-{secs[i].end_page}"}
                                    for i, on, _was in self._whole])
        self.changed.emit()

    # ---- opening and closing ----------------------------------------------------
    @Slot()
    def open(self) -> None:
        e = self._b._entry()
        if not self._b._can_make_parts(e):
            self._b.message.emit("Parts for the whole book needs a book with chapters.")
            return
        if self._b._exporting_now(e):
            return
        self._uid = e.uid
        self._read()
        self._whole = [[i, s.whole, s.whole] for i, s in enumerate(self._sections()) if s.kind == SectionKind.CHAPTER]
        self._current = 0 if self._rows else -1
        self._publish()
        self.openChanged.emit()

    @Slot()
    def close(self) -> None:
        if self._uid >= 0:
            self._uid = -1
            self._rows, self._whole, self._split = [], [], {}
            self._model.set_rows([])
            self._whole_model.set_rows([])
            self.openChanged.emit()
            self.changed.emit()

    @Slot(bool)
    def cancel(self, sure: bool = False) -> None:
        """Cancel / Esc: nothing was changed in the book. Asks first when rows were changed."""
        if not sure and self.dirty:
            n = sum(1 for r in self._rows if r.changed)
            what = [_plural(n, "kind") + " of part"] if n else []
            if self._whole_changes():
                what.append(_plural(self._whole_changes(), "chapter") + " kept whole or not")
            self.askFirst.emit("cancel", f"Throw away your changes to {' and '.join(what)}? "
                                         "The chapters stay as they were.")
            return
        self.close()

    # ---- his changes (on the rows only, until Done) -------------------------------
    def _row(self, j: int) -> _Row | None:
        return self._rows[j] if 0 <= j < len(self._rows) else None

    @Slot(int)
    def select(self, j: int) -> None:
        if self._row(j) is not None and j != self._current:
            self._current = j
            self._publish()

    @Slot(int, str)
    def setName(self, j: int, text: str) -> None:
        """A row's name: a list name (or a spelling of one) as the list has it; else as typed."""
        r = self._row(j)
        name = partnames.typed(text)[:80]
        if r is None or not name or name == r.name:
            if r is not None and not name:
                self._b.message.emit("A kind of part needs a name. Esc or Cancel keeps the old one.")
                self._publish()
            return
        r.name = name
        self._publish()

    @Slot(int, bool)
    def setCut(self, j: int, on: bool) -> None:
        r = self._row(j)
        if r is not None and r.cut != bool(on):
            r.cut = bool(on)
            self._publish()

    @Slot(int, bool)
    def setOut(self, j: int, on: bool) -> None:
        """Leave this kind out of the export in every chapter, or have it in every chapter."""
        r = self._row(j)
        if r is not None and r.out is not bool(on):
            r.out = bool(on)
            self._publish()

    @Slot(int, bool)
    def setOne(self, j: int, on: bool) -> None:
        """Where this kind comes more than once in a chapter, one file for all of them, or a file each."""
        r = self._row(j)
        if r is None or r.one == bool(on):
            return
        for x in self._rows:                 # two headings of one kind are one kind here
            if partnames.kind_of_row(x.key) == partnames.kind_of_row(r.key):
                x.one = bool(on)
        self._publish()

    @Slot(int, bool)
    def setUseHere(self, j: int, on: bool) -> None:
        r = self._row(j)
        if r is not None and self._differ(r) and r.use_here != bool(on):
            r.use_here = bool(on)
            self._publish()

    @Slot(int)
    def reset(self, j: int) -> None:
        """The row back to how the book has it."""
        r = self._row(j)
        if r is not None and r.changed:
            r.name, r.cut, r.out, r.use_here = r.was_name, r.was_cut, r.was_out, False
            if r.one != r.was_one:
                self.setOne(j, r.was_one)
            self._publish()

    @Slot(int)
    def review(self, j: int) -> None:
        """Review on the first chapter where this kind differs. With rows changed, he is asked
        first whether to use them or throw them away (reviewWith)."""
        self.reviewWith(j, "")

    @Slot(int, str)
    def reviewWith(self, j: int, how: str) -> None:
        """how: "" = ask when rows were changed; "use" = Done first; "drop" = Cancel first."""
        r = self._row(j)
        d = self._differ(r) if r is not None else []
        if not d:
            return
        if not how and self.dirty:
            self.select(j)
            self.askFirst.emit("review", "You changed the plan. Use your changes in every chapter before "
                                         "going to Review, or throw them away?")
            return
        i = d[0][0]
        if how == "use":
            self.done()
            if self.isOpen:              # Done refused (another book in front): Review does not open
                return
        else:
            self.close()
        if self._b._entry() is not None:
            self._b.partsVm.openFor(i)

    @Slot(str, result=str)
    def nameHint(self, text: str) -> str:
        return partnames.hint(text)

    @Slot(str, result=list)
    def nameChoices(self, text: str) -> list:
        return partnames.matching(text, partnames.names_offered(self._b.settings.names()), limit=8)

    # ---- Done: every chapter, one Undo step ----------------------------------------
    @Slot()
    def done(self) -> None:
        e = self._entry()
        todo = [r for r in self._rows if r.changed]
        whole = [(i, on) for i, on, was in self._whole if on != was]
        if e is None or not (todo or whole):
            self.close()
            return
        front = self._b._entry()
        if front is None or e.uid != front.uid:
            self._b.message.emit("Another book is in front: nothing was changed.")
            return
        if self._b._exporting_now(e):       # the window stays open: nothing he chose is lost
            return
        self._b._remember("the parts plan")
        secs = e.plan.sections
        was_only = {i for i, s in enumerate(secs) if s.hand_only}     # before any row changes them
        n = 0
        named = [r for r in todo if r.name != r.was_name or r.cut != r.was_cut or r.use_here]
        leave = [r for r in todo if r.out is not None and r.out != r.was_out]
        for r in named:
            differ = {i for i, _w in self._differ(r)}
            for i in r.chapters:
                s = secs[i]
                follow = r.use_here and i in differ
                if follow and s.hand_only:
                    # only his lines cut here: the other kinds stay as they were (not cut), this one follows
                    for x in partnames.guesses(s):
                        x.cut = False
                    s.hand_only = False
                for x in self._parts_of(s, r.key):
                    if x.by_hand and not follow:
                        continue             # his own part: an exception, listed, until he says otherwise
                    if partnames.name_of(x) != r.name:
                        partnames.set_name(x, r.name, keep_kind=True)
                        n += 1
                    if x.by_hand and not r.cut and not partnames.at_top(s, x):
                        x.by_hand = False    # "do not cut" there too: his line becomes a bookmark
                        partnames.let_go(s, x)
                    # "cut" changes where he changed the tick, or where the chapter follows; in a
                    # chapter where only his lines cut, only a row it follows changes it
                    cut_here = follow or (r.cut != r.was_cut and i not in was_only)
                    if not x.by_hand and cut_here and bool(x.cut) != r.cut:
                        x.cut = r.cut
                        n += 1
        for i, on in whole:
            secs[i].keep_whole = on
        ticks = self._one_file(secs, [r for r in todo if r.one != r.was_one])
        log.info("parts plan used", extra={"book": e.name, "kinds": len(todo), "changes": n, "whole": len(whole)})
        split, chosen = self._split, [(r.name, r.key, r.out, list(r.chapters)) for r in leave]
        self.close()
        self._b._refresh_plan()
        ones = [self._one_words(e, name, kind, on) for name, kind, on in ticks]     # (as the files are now)
        # after the names and cuts are in force: only then is it known which parts have a file of their
        # own. What a cut taken away did to parts left out before is told, not lost
        also = self._b.left_words(e) if chosen else ""
        left = self._leave_out(e, split, chosen) if chosen else []
        self._b.selectedSectionChanged.emit()
        did = ([f"These parts are used in every chapter ({_plural(len(named), 'kind')} of part)."] if named else []) \
            + ones + left + ([also] if also else []) + ([f"{_plural(len(whole), 'chapter')} changed to whole or to parts."] if whole else [])
        self._b.message.emit(" ".join(did) + " Ctrl+Z puts it back.")

    def _one_words(self, e, name: str, kind: str, on: bool) -> str:
        if not on:
            return f"“{name}” have a file each again."
        n = sum(1 for k in self._to_join(e, kind).values() if k > 1)
        if not n:
            return f"“One file” is on for “{name}”. Nothing changes yet: no chapter has two files of that name."
        return f"“{name}” go into one file in each chapter ({_plural(n, 'chapter')} {'has' if n == 1 else 'have'} more than one)."

    def _one_file(self, secs: list[Section], rows: list[_Row]) -> list[tuple[str, str, bool]]:
        """Part of Done: the kinds he ticked "One file", or no longer. Returns (name, kind, on) of each."""
        said: list[tuple[str, str, bool]] = []
        done: set[str] = set()
        for r in rows:
            kind = partnames.kind_of_row(r.key)
            if kind in done:
                continue
            done.add(kind)
            for s in partnames.chapters_of(secs):
                s.one_file = sorted((set(s.one_file or ()) | {kind}) if r.one else set(s.one_file or ()) - {kind})
            said.append((r.name, kind, r.one))
        return said

    def _leave_out(self, e, split: dict, chosen: list[tuple[str, str, bool, list[int]]]) -> list[str]:
        """Part of Done, in the same Undo step: the rows whose files he left out or put back."""
        rescans, secs, said = self._b._whole_pages(e), e.plan.sections, []
        files = {i: partsout.files_of(secs[i], rescans) for i in {i for c in chosen for i in c[3]}}
        for name, key, out, chapters in chosen:
            mine = [(secs[i], x) for i in chapters for x in files[i]
                    if x is not None and partnames.row_key(x, split) == key]
            n = sum(1 for s, x in mine if partsout.leave(s, x, out))
            if not mine:
                said.append(f"“{name}” has no file of its own in any chapter, so there was none to leave out.")
            elif out:
                said.append(f"“{name}” is left out of the export ({_plural(n, 'part')}): no files of its own. "
                            "The chapters' own files still hold those pages.")
            else:
                said.append(f"“{name}” is back in the export ({_plural(n, 'part')}).")
        self._b.left_out_as_is(e)
        self._b._refresh_plan()
        return said


__all__ = ["PartsPlan"]
