"""The parts plan for the whole book (18 Dec 2026, his pick A).

Naming parts chapter by chapter, one page at a time, was ~5 parts x 25 chapters of
work per book. Here each KIND of part found in the book is one row ("MCQs, found in
21 chapters"): its name, set ONCE (the list's short standard name by default, or
his own), and whether it is cut into files of its own. Done applies the rows to
every chapter. Chapters where a part of that kind is not as the row says (a name
he gave it in Review, a line of his where the row says "do not cut", a chapter
where only his lines cut since an export before 2.13) are listed: "Review them"
opens Review on the first, "Use the plan there too" makes them follow the row.

Nothing changes until Done, which is ONE Undo step; Cancel / Esc throw the rows
away (asking first when something was changed). Review stays for exceptions.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.log import get_logger
from splitplus.models import Section, SectionKind
from splitplus.subsections import partnames
from splitplus.ui.listmodel import DictListModel

if TYPE_CHECKING:
    from splitplus.models import SubSection
    from splitplus.ui.models import Backend

log = get_logger(__name__)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


class _Row:
    def __init__(self, key: str) -> None:
        self.key = key
        self.chapters: list[int] = []      # plan section indexes holding a part of this kind
        self.name = ""
        self.cut = True
        self.was_name = ""
        self.was_cut = True
        self.use_here = False              # "Use the plan there too": the chapters that differ follow it

    @property
    def changed(self) -> bool:
        return self.name != self.was_name or self.cut != self.was_cut or self.use_here


class PartsPlan(QObject):
    openChanged = Signal()
    changed = Signal()
    askFirst = Signal(str, str)            # "cancel", the question

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self._b = backend
        self._uid = -1
        self._rows: list[_Row] = []
        self._current = -1
        self._model = DictListModel(["key", "name", "found", "cut", "differ", "differText", "changed",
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

    def _summary(self) -> str:
        if not self._rows:
            e = self._entry()
            if e is not None and e.parts_running:
                return "The parts are still being looked for. Open this again in a moment."
            return "No parts found in this book. In Review (F9) you can click where each part begins."
        n = len({i for r in self._rows for i in r.chapters})
        return (f"{_plural(len(self._rows), 'kind')} of part in {_plural(n, 'chapter')}. "
                "Set each name once; it is used in every chapter.")

    # ---- the rows ---------------------------------------------------------------
    def _parts_of(self, s: Section, key: str) -> list["SubSection"]:
        return [x for x in s.subsections if partnames.key_of(x) == key]

    def _read(self) -> None:
        """One row per kind of part in the chapters, as most of its guesses are now."""
        secs = self._sections()
        rows: dict[str, _Row] = {}
        votes: dict[str, dict[str, int]] = {}           # names: the guesses decide, his lines break ties
        cuts: dict[str, dict[bool, int]] = {}           # cut: the guesses only (his lines always cut)
        for i, s in enumerate(secs):
            if s not in partnames.chapters_of([s]) or s.whole:
                continue
            for x in s.subsections:
                k = partnames.key_of(x)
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
            r.name = r.was_name = name or k
            r.cut = r.was_cut = c.get(True, 0) >= c.get(False, 0)
        self._rows = sorted(rows.values(), key=lambda r: (order.get(r.key, len(order)), r.key.lower()))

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
            out.append({"key": r.key, "name": r.name, "found": f"in {_plural(len(r.chapters), 'chapter')}",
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
            self._rows, self._whole = [], []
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
        name = partnames.standard(text)[:80]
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
            r.name, r.cut, r.use_here = r.was_name, r.was_cut, False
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
        near = partnames.closest(text)
        return near if near and near != " ".join(str(text or "").split()) else ""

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
        for r in todo:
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
        log.info("parts plan used", extra={"book": e.name, "kinds": len(todo), "changes": n, "whole": len(whole)})
        self.close()
        self._b._refresh_plan()
        self._b.selectedSectionChanged.emit()
        did = ([f"These parts are used in every chapter ({_plural(len(todo), 'kind')} of part)."] if todo else []) \
            + ([f"{_plural(len(whole), 'chapter')} changed to whole or to parts."] if whole else [])
        self._b.message.emit(" ".join(did) + " Ctrl+Z puts it back.")


__all__ = ["PartsPlan"]
