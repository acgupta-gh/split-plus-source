"""What he ticks under "Only what I pick" (31 Dec 2026): one table, chapters down the side, kinds across the top.

A tick stands where a chapter and a kind meet: that chapter's parts of that kind; the first column is the
chapter's own whole file. A press on a kind's name takes it in every chapter, on a chapter's name all its parts.
Plain Python: the files are the export's (export/picked.py)."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from splitplus.export.picked import AFTER, Key, Part

WHOLE = "Whole chapter"
MIXED = "Mixed"
MOST_KINDS, MOST_LETTERS = 3, 60          # a folder's name says so many kinds, and is no longer than this


@dataclass
class Picks:
    on: bool = False                             # "Only what I pick" is the card that is picked
    one_pdf: bool = False                        # one PDF for each kind, not a file for each part
    keys: dict[Key, tuple[str, int]] = field(default_factory=dict)     # what is ticked: its kind, and the page its chapter begins on

    def has(self, p: Part) -> bool:
        return p.key in self.keys

    def chosen(self, parts: list[Part]) -> list[Part]:
        return [p for p in parts if self.has(p)]

    def tick(self, some: Iterable[Part], on: bool) -> None:
        for p in some:
            if on:
                self.keys[p.key] = (p.kind, p.chapter[0])
            else:
                self.keys.pop(p.key, None)

    def press(self, some: list[Part]) -> None:
        """Tick them, or untick them when all are."""
        self.tick(some, not all(self.has(p) for p in some))

    def only(self, some: list[Part]) -> None:
        self.on, self.keys = True, {}
        self.tick(some, True)

    def settle(self, parts: list[Part]) -> None:
        """He went back and moved a line: the tick goes with the part, to the nearest one of its kind that has none."""
        there = {p.key for p in parts}
        for key in [k for k in self.keys if k not in there]:
            kind, chapter = self.keys.pop(key)
            near = [p for p in parts if p.kind == kind and not self.has(p)
                    and (p.chapter[0] == chapter or abs(p.key[0] - key[0]) <= 2)]
            if near:
                self.tick([min(near, key=lambda p: abs(p.key[0] + p.key[1] - key[0] - key[1]))], True)


class Table:
    """The parts as rows and columns. Row -1 is the kinds' names, column -1 the chapters', column 0 the whole chapters."""

    def __init__(self, parts: list[Part]):
        self.parts = parts
        # A kind has one column, also where a chapter calls it otherwise ("Exercise" among "Exercises": that chapter was
        # left out without a word, 1 Jan 2027). Only where two names of one kind meet in ONE chapter has each its own.
        named: dict[tuple, set[str]] = {}
        for p in parts:
            if not p.whole:
                named.setdefault((p.chapter, self._kind(p)), set()).add(p.kind.removeprefix(AFTER))
        self._apart = {kind for (_chapter, kind), names in named.items() if len(names) > 1}
        self.rows = list(dict.fromkeys(p.chapter for p in parts))
        inside = [p for p in sorted(parts, key=lambda p: p.after) if not p.whole]
        # one column for a kind, also where it comes again after the last chapter: the row tells which it is
        self.cols = [""] + list(dict.fromkeys(self._col(p) for p in inside))

    @staticmethod
    def _kind(p: Part) -> str:
        """What it was read as, whatever it is called; a part with no kind counts by its name."""
        return (getattr(p.job, "part_kind", "") or p.kind.removeprefix(AFTER)).casefold()

    def _col(self, p: Part) -> str:
        if p.whole:
            return ""
        kind = self._kind(p)
        return p.kind.removeprefix(AFTER) if kind in self._apart else kind

    def like(self, p: Part) -> list[Part]:
        """Every part of this one's kind, as its column has them (those after the chapters apart)."""
        return [x for x in self.parts if x.whole == p.whole and x.after == p.after and self._col(x) == self._col(p)]

    def at(self, r: int, c: int) -> list[Part]:
        """The parts a press there means."""
        if not (-1 <= r < len(self.rows) and -1 <= c < len(self.cols)) or r == c == -1:
            return []
        some = [p for p in self.parts if (r < 0 or p.chapter == self.rows[r]) and (not p.whole if c < 0 else self._col(p) == self.cols[c])]
        if r < 0:                                # a kind in every chapter: what comes after the chapters has rows of its own
            some = [p for p in some if not p.after] or some
        return some

    def name(self, c: int) -> str:
        return WHOLE if c == 0 else self._called(self.cols[c])

    def _called(self, col: str) -> str:
        """The name most of its parts have; the first of them when it is a tie."""
        return Counter(p.name for p in self.parts if self._col(p) == col).most_common(1)[0][0]

    def folder_words(self, chosen: list[Part]) -> str:
        """What is in a folder of these: "Theory", "Exercises and Theory", "Mixed" for many, "" for nothing."""
        cols = {self._col(p) for p in chosen}
        names = [WHOLE + "s" if c == "" else self._called(c) for c in self.cols if c in cols]
        said = " and ".join(x for x in (", ".join(names[:-1]), *names[-1:]) if x)
        return said if len(names) <= MOST_KINDS and len(said) <= MOST_LETTERS else MIXED

    def show(self, picks: Picks, called: Callable[[Part], str]) -> tuple[list[dict], list[dict]]:
        """(columns [{text, on}], rows [{text, after, on, cells [{n, on}]}]): on = how many are ticked, n = of how many."""
        def count(some: list[Part]) -> dict:
            return {"n": len(some), "on": len(picks.chosen(some))}
        cols = [{"text": self.name(c), **count(self.at(-1, c))} for c in range(len(self.cols))]
        rows = []
        for r in range(len(self.rows)):
            one = next(p for p in self.parts if p.chapter == self.rows[r])
            rows.append({"text": called(one), "after": one.after, **count(self.at(r, -1)),
                         "cells": [count(self.at(r, c)) for c in range(len(self.cols))]})
        return cols, rows
