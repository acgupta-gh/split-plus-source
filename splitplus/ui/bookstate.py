"""Which state of a book is in front of him, and whether his last export wrote it (25 Dec 2026).

`BookEntry.edits` is the name of the state: a new number for every edit, never used twice. An Undo
or Redo step carries the number of the state it goes to, on its words (step[3]): steps are taken
apart and made again as plain tuples in many places, and all of them hand the words on. A step
without one goes to a state nobody knows, which counts as not exported.

The number alone is not enough once files were written: the page checks and the part search put
their answers into the plan and into every kept step without being edits. So a state gone back to
counts as exported only while the plan says exactly what the export was made from (`files_key`).
The number can therefore change with no edit made: who wants to know whether the plan was edited
meanwhile compares `BookEntry.moves` (the chapter table).

Plain functions (no Qt), called on the screen's thread.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import replace
from typing import TYPE_CHECKING

from splitplus.library.openbooks import text_of
from splitplus.models import BookPlan
from splitplus.subsections import partnames

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry

UNKNOWN = "?"       # an export whose plan is not known (kept by 2.15 or before): matches nothing


class Words(str):
    """An Undo step's words, and the state the step goes to."""

    back_to: int | None = None


def words(what: str, e: "BookEntry") -> Words:
    """The words of a step that goes back to the book as it is now."""
    w = Words(what)
    w.back_to = e.edits
    return w


def state_of(step: tuple) -> int | None:
    return getattr(step[3], "back_to", None)


NONE_OF = re.compile(r',"none_of":\[(?:"(?:[^"\\]|\\.)*",?)*\]')


def files_key(plan: BookPlan) -> str:
    """Everything in the plan the exported files are made from. (A part read again carries its
    kind's name written out, `group`; the same name counts the same either way.)"""
    sections = [replace(s, subsections=[replace(x, group=partnames.key_of(x)) for x in s.subsections])
                for s in plan.sections]
    fixes = sorted([f.page, f.kind.value, f.rotate_degrees] for f in plan.fixes if f.applied)
    # a mark no book had before 2.18 is not written when it is not set: the key of an older export stays
    text = text_of([sections, fixes, plan.page_edits])
    for quiet in (',"one_file":[]', ',"back":false', ',"end_said":false', ',"end_said":true',
                  ',"start_said":false', ',"start_said":true'):    # (what he said is no file: only `back` and the places are)
        text = text.replace(quiet, "")
    text = NONE_OF.sub("", text)                                  # (nor is a kind he said a chapter has not)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def go_back(e: "BookEntry", state: int | None) -> None:
    """The book is as it was in `state` again (Undo, Redo, Review's Cancel)."""
    if state is None:
        e.changed()
        return
    e.last_edit = max(e.last_edit, e.edits, e.exported_edits)
    e.moves += 1
    e.edits, e.went_back = state, True
    check(e)


def check(e: "BookEntry") -> None:
    """The exported state gone back to is it only while nothing in it differs from the files: what
    a search still running finds later counts too, also when it takes the difference away again
    (the parts of a page turned and turned back are read again)."""
    if not e.has_plan or not e.went_back or not e.exported_key or e.edits not in (e.exported_edits, e.differs):
        return
    same = files_key(e.plan) == e.exported_key
    if same:
        e.edits = e.exported_edits
    elif not e.unexported:
        e.new_number()                   # (a search did it: no edit)
        e.differs = e.edits


def count(e: "BookEntry", undo: list[tuple], redo: list[tuple]) -> int:
    """How many changes the book is away from its last export (or from how it was found)."""
    for steps in (undo, [step for step, *_ in redo]):
        for n, step in enumerate(reversed(steps), 1):
            if state_of(step) == e.exported_edits:
                return n
    return max(1, e.edits - e.exported_edits)


__all__ = ["UNKNOWN", "Words", "words", "state_of", "files_key", "go_back", "check", "count"]
