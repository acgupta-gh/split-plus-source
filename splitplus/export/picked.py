"""Only the parts he picks (31 Dec 2026, his idea): the part files of a full export, and only some of them.

The parts are the ones a full export would write: same pages, same cuts. They come from the exporter's own
list, so nothing here decides where a page is cut. Either a file for each part, called after its chapter and
itself ("Book - Ch-02 - Goodwill - MCQs", his pick 31 Dec; the full export's names stay as they are), or one
PDF for each kind (every "MCQs" of the picked chapters, a bookmark for each chapter). A whole chapter can be
picked too: its own file, as it is in the full export. They go to a folder of their own, with no record and no index: the book's full export is never touched.

    parts(plan, options, book, folder)      every part he can pick, in the book's order
    ExportOptions(picked=(key, ...), picked_as="part" | "kind")
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING

from ..models import BookPlan, Section
from . import naming
from .options import ExportOptions, PartLayout, UNNAMED_FOLDER

if TYPE_CHECKING:
    from .exporter import _Job

Key = tuple[int, float, int]             # the page it begins on, where on it, and which of those at that place (WHOLE = the chapter's own file)
WHOLE = -1
AFTER = "after:"                         # before the kind of a part that stands after the last chapter


@dataclass
class Part:
    """One part file of the full export."""
    key: Key
    kind: str                            # what counts as one kind: the name, apart from "after the chapters"
    name: str                            # "MCQs", or "Other parts" when it has none
    after: bool                          # it stands after the last chapter
    chapter: tuple[int, float]           # where its chapter begins
    section: Section = field(repr=False)
    first: int = 0
    last: int = 0
    job: "_Job" = field(default=None, repr=False)   # type: ignore[assignment]

    @property
    def whole(self) -> bool:
        """The chapter's own file, not a part of it."""
        return self.key[2] == WHOLE


def _own(plan: BookPlan, o: ExportOptions, book: str, folder: Path) -> tuple[list["_Job"], list[Part]]:
    """(every file of the full export, the chapters and the parts among them)."""
    from ..subsections.partnames import after_of
    from .exporter import _book_jobs
    jobs = _book_jobs(plan, replace(o, picked=(), subsection_files=True, part_layout=PartLayout.CHAPTER, part_folders=False),
                      book, folder)
    behind = {id(plan.sections[i]) for i in after_of(plan.sections)}
    out: list[Part] = []
    seen: dict[tuple[int, float], int] = {}
    for j in jobs:
        if j.left_out:
            continue
        g, s = j.segments[0], j.segments[0].section
        if j.kind != "subsection":
            out.append(Part((g.p0, round(g.y0, 5), WHOLE), "whole", s.title, id(s) in behind, (s.start_page, s.start_y), s,
                            min(x.p0 for x in j.segments), max(x.p1 for x in j.segments), j))
            continue
        at = (g.p0, round(g.y0, 5))
        n = seen[at] = seen.get(at, -1) + 1
        name, after = j.part_name or UNNAMED_FOLDER, id(s) in behind
        out.append(Part((*at, n), (AFTER if after else "") + naming.safe_name(name, "Part").casefold(), name, after,
                        (s.start_page, s.start_y), s, min(x.p0 for x in j.segments), max(x.p1 for x in j.segments), j))
    return jobs, out


def parts(plan: BookPlan, o: ExportOptions, book: str, folder: Path) -> list[Part]:
    return [] if o.whole_file else _own(plan, o, book, folder)[1]


def _spans(numbers: list[int]) -> str:
    out: list[list[int]] = []
    for n in sorted(set(numbers)):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


def _which(some: list[Part], every: list[Part]) -> str:
    """" (Ch 4-6)" when the file holds only some of the kind's parts, else ""."""
    if len(some) == len(every):
        return ""
    nums = [p.job.number or 0 for p in some]
    if some[0].after or not all(nums):
        return f" ({len(some)} of {len(every)})"
    return f" (Ch {_spans(nums)})"


def _one_pdf(some: list[Part], every: list[Part], book: str, folder: Path, with_book: bool) -> "_Job":
    """The picked parts of one kind as one file, in the book's order. The parts' own jobs are its pieces,
    so his moved pages and the shared pages are worked out as they are for their own files."""
    from .exporter import _Job
    pieces = [x for p in some for x in (p.job.pieces or [p.job]) if not x.left_out]
    names = [f"{j.number_text}. {j.segments[0].section.title}" if j.number_text else j.segments[0].section.title or f"Page {j.segments[0].p0}"
             for j in pieces]
    for k, (j, text) in enumerate(zip(pieces, names)):
        j.segments[0].label = f"{text} ({names[:k + 1].count(text)})" if names.count(text) > 1 else text
    title = some[0].name + (" after the chapters" if some[0].after else "") + _which(some, every)
    stem = naming.fit_stem(folder, "{book} - {title}" if with_book else "{title}", book, 0, title)
    return _Job("subsection", title, folder, stem, [j.segments[0] for j in pieces], part_kind=pieces[0].part_kind,
                pieces=pieces, part_name=some[0].name, gathers=True)


def _named(p: Part, o: ExportOptions, folder: Path) -> None:
    """The chapter's own name, then the part's, all in one folder."""
    j = p.job
    chapter = j.chapter.stem if j.chapter is not None else p.section.title
    if "{title}" not in o.chapter_pattern and p.section.title:
        chapter = f"{chapter} - {p.section.title}"
    said = (j.part_name or naming.clean(j.segments[0].label)).replace("{", "(").replace("}", ")")
    j.folder, j.stem = folder, naming.fit_stem(folder, "{title} - " + said, "", 0, chapter)


def _own_folder(chapters: list[Part], folder: Path) -> None:
    for p in chapters:
        p.job.folder, p.job.stem = folder, naming.fit_stem(folder, "{title}", "", 0, p.job.stem)


def jobs(plan: BookPlan, o: ExportOptions, book: str, folder: Path) -> list["_Job"]:
    """The files to write, and the rest of the full export marked `unsaved`: his moved pages land by all of them."""
    from .exporter import _Refused, _unique_stems
    if o.whole_file:
        raise _Refused("Single parts are picked in a book, not in a chapter file.")
    every, all_parts = _own(plan, o, book, folder)
    want = {tuple(k) for k in o.picked}
    mine = [p for p in all_parts if p.key in want]
    if not mine:
        raise _Refused("None of the parts you picked is there any more: pick them again. Nothing was written.")
    chapters, mine = [p for p in mine if p.whole], [p for p in mine if not p.whole]
    write = {id(p.job) for p in (chapters if o.picked_as == "kind" else [*chapters, *mine])}
    for j in every:
        j.unsaved = id(j) not in write
    if o.picked_as != "kind":
        for p in mine:
            _named(p, o, folder)
        _own_folder(chapters, folder)
        _unique_stems([p.job for p in [*chapters, *mine]], reserved=set(), book_dir=folder)
        return every
    kinds: dict[str, list[Part]] = {}
    for p in mine:
        kinds.setdefault(p.kind, []).append(p)
    made = [_one_pdf(some, [p for p in all_parts if p.kind == k], book, folder, "{book}" in o.part_pattern) for k, some in kinds.items()]
    _own_folder(chapters, folder)
    _unique_stems([*(p.job for p in chapters), *made], reserved=set(), book_dir=folder)
    return [*every, *made]
