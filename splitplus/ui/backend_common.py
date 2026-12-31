"""Words and small helpers that the window's Backend (models.py) and its parts (backend_*.py) share."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from splitplus.export.options import PICKED_FOLDER
from splitplus.models import BookPlan, Certainty, FixKind, Section, SectionKind
from splitplus.pageedits import PageEdits
from splitplus.subsections import partnames
from splitplus.ui.terms import WORDS


def _range(a: int, b: int) -> str:
    return f"pp. {a}–{b}" if a != b else f"p. {a}"


def _has_files(folder: Path) -> bool:
    """True when the folder exists and holds anything (an earlier split of this book). The parts he picked
    ("Picked parts") are no split of it."""
    try:
        return folder.is_dir() and any(not x.name.startswith(PICKED_FOLDER) for x in folder.iterdir())
    except OSError:
        return False


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _in_quotes(names: list[str]) -> str:
    """'A', 'B' and 'C'"""
    q = [f"'{x}'" for x in names]
    return q[0] if len(q) == 1 else ", ".join(q[:-1]) + " and " + q[-1]


FIX_LABEL = {FixKind.ROTATE: "Turned page {p}", FixKind.DROP_BLANK: "Left out blank page {p}",
             FixKind.CLEAN: "Cleaned page {p}"}
BY_YOU = "Done by you."
STRAIGHTEN_MAX = 15.0      # "Straighten by hand": the dialog's slider runs -15..15 degrees


SUGGEST_LABEL = {FixKind.ROTATE: "Turn it", FixKind.DROP_BLANK: "Leave it out", FixKind.CLEAN: "Clean it"}
NOT_NOW = "Not now: a job is running. Update when it has finished."
CHAPTER_FILE_STAYS = ("This is a chapter file: it stays one chapter, from its first page to its last. "
                      "To cut it into parts, use Review (F9).")


def rgb_cleaner(img: np.ndarray) -> np.ndarray:
    """The exporter hands RGB pages; quality.clean_page works in OpenCV's BGR order."""
    from splitplus.quality import clean_page
    if img.ndim == 3 and img.shape[2] == 3:
        out = clean_page(np.ascontiguousarray(img[:, :, ::-1]))
        return np.ascontiguousarray(out[:, :, ::-1]) if out.ndim == 3 else out
    return clean_page(img)


def _default_inspector(path: str, progress, cancel):
    from splitplus.quality import inspect_book
    return inspect_book(path, progress=progress, cancel=cancel)


def _unread_text(name: str, pages: list[int], why: str = "") -> str:
    """Said once when the chapters are found: which pages could not be read. why: Windows cannot
    read pictures on this PC at all (what is missing, and the cure)."""
    if why:
        n = len(pages)
        return (f"{n} {'page' if n == 1 else 'pages'} of '{name}' {'is a picture' if n == 1 else 'are pictures'} "
                f"that could not be read, so chapters may be missing. {why} Once that is put right, "
                f"“Find chapters again” (F5) reads {'it' if n == 1 else 'them'}.")
    some = ", ".join(map(str, pages[:8])) + (f" and {len(pages) - 8} more" if len(pages) > 8 else "")
    one = len(pages) == 1
    return (f"{'Page' if one else 'Pages'} {some} of '{name}' could not be read, though Split+ tried again. "
            f"Chapters that begin near {'it' if one else 'them'} are under {WORDS['needs']}. "
            "“Find chapters again” (F5) tries once more.")


def _parts_unread_text(name: str, pages: list[int]) -> str:
    """Said once when the parts are found: which pages could not be read for them."""
    some = ", ".join(map(str, pages[:8])) + (f" and {len(pages) - 8} more" if len(pages) > 8 else "")
    one = len(pages) == 1
    return (f"{'Page' if one else 'Pages'} {some} of '{name}' could not be read while looking for the parts, though "
            f"Split+ tried again. What may begin on {'it' if one else 'them'} is under {WORDS['needs']}. "
            "“Find chapters again” (F5) tries once more.")


def _default_part_finder(path: str, plan: BookPlan, progress, cancel, known=None) -> BookPlan:
    from splitplus.subsections import find_subsections_apart
    return find_subsections_apart(path, plan, progress, cancel, known)


_default_part_finder.remembers = True      # takes the pages read before (BookEntry.part_pages)


def whole_file_plan(pdf_path: str, fp: str, pages: int, info=None) -> BookPlan:
    """A chapter (or part) file opened to be split into parts: the whole file is one chapter,
    named as Split+'s record names it (else by the file's name)."""
    title = (getattr(info, "title", "") or "").strip() or Path(pdf_path).stem
    number = (getattr(info, "number", "") or "").strip()
    s = Section(1, pages, SectionKind.CHAPTER, title, number, Certainty.SURE,
                why="a chapter file: the whole file is one chapter", source="file",
                keep_whole=False)        # it was opened to be cut into parts, whatever its name
    return BookPlan(pdf_path, fp, pages, sections=[s])


_EPS = 1e-6
TABLE_STEP = "the chapter table"   # the Undo step "Use these pages" makes


class EditsStep(tuple):
    """An Undo step for his page-order and rescan fixes (2.10): the page edits as they were,
    plus (like a page-fix step) each page's old fixes and the questions the edit answered.
    A tuple whose first two items are those turns and doubts, so the code that walks page
    steps (pagesteps) reads it like any other page step."""

    def __new__(cls, turns: list, doubts: list, old: PageEdits, added: tuple = ((), ())):
        return super().__new__(cls, (turns, doubts, old, added))

    @property
    def old(self) -> PageEdits:
        return self[2]

    @property
    def added(self) -> tuple:
        """(fixes, doubts) the edit put back (taking a rescan off: the page checks' own
        fixes and questions of the book page): Undo takes them away again."""
        return self[3] if len(self) > 3 else ((), ())
PAGES_WOULD_BE_LOST = ("Nothing before or after this section would take those pages, so they would be in no file. "
                    "To leave pages out, split them off and untick that part.")


def _touch(a: Section, b: Section) -> bool:
    """True when b begins exactly where a ends (at a page break or at a cut part-way
    down a shared page), so nothing of the book lies between them."""
    if a.end_page == b.start_page:
        return abs(a.end_y - b.start_y) < _EPS
    return a.end_page + 1 == b.start_page and a.end_y >= 1.0 - _EPS and b.start_y <= _EPS


def _rehome_parts(a: Section, b: Section) -> None:
    """After the boundary between neighbours a and b moved: each part inside a chapter
    (MCQs, Answers...) goes with the section that now holds the place it starts."""
    snap = partnames.snapshot([a, b])
    cut = (b.start_page, b.start_y)
    parts = sorted(a.subsections + b.subsections, key=lambda x: (x.start_page, x.start_y))
    a.subsections = [x for x in parts if (x.start_page, x.start_y) < cut]
    b.subsections = [x for x in parts if (x.start_page, x.start_y) >= cut]
    partnames.carry_over(snap, [a, b], flags=False)      # the places of lines he removed go too


class _Unreadable(Exception):
    pass
