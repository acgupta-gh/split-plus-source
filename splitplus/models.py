"""The data shapes every part of Split+ 2.0 shares: engine, export and screens.

Pages are 1-based PDF page numbers everywhere (page 1 is the first page of
the file), so the plan reads the same as the page numbers he sees.
Everything here turns into plain JSON (to_dict / from_dict) for the cache,
the export manifest and tests.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from .pageedits import PageEdits


class BookMode(str, Enum):
    TEXTBOOK = "textbook"          # chapters
    SAMPLE_PAPERS = "sample_paper"  # papers paired with marking schemes


class SectionKind(str, Enum):
    FRONT_MATTER = "front_matter"
    CHAPTER = "chapter"
    SAMPLE_PAPER = "sample_paper"
    MARKING_SCHEME = "marking_scheme"
    APPENDIX = "appendix"


class Certainty(str, Enum):
    SURE = "sure"    # shown with a "sure" badge; needs nothing from him
    CHECK = "check"  # goes into "Needs you"


class SubKind(str, Enum):
    """What a part inside a chapter is (bookmarks, optional separate files)."""

    THEORY = "theory"              # the teaching text, key concepts
    REVISION = "revision"          # chapter at a glance, quick revision, NCERT questions
    OBJECTIVE = "objective"        # MCQs, objective type, assertion-reason, fill in the blanks
    EXERCISES = "exercises"        # very short / short / long answer, practicals, previous years
    CASE_STUDY = "case_study"      # case based / source based questions
    ANSWERS = "answers"            # answers, hints and solutions
    PROJECT = "project"            # project work


class FixKind(str, Enum):
    ROTATE = "rotate"
    DROP_BLANK = "drop_blank"
    CLEAN = "clean"        # deskew / brighten / remove dark borders


@dataclass
class SubSection:
    """A part inside a chapter (MCQs, Short Answer, Answers...).

    It begins at start_page, start_y (0-1 fraction of the page height, as the
    page is read upright, 0 = the top) and runs until the next sub-section or
    the end of its chapter.
    """

    start_page: int
    start_y: float = 0.0
    kind: SubKind = SubKind.THEORY
    title: str = ""                  # as shown in bookmarks: "Multiple Choice Questions"
    certainty: Certainty = Certainty.SURE
    why: str = ""                    # what was read, or what is doubtful
    short: str = ""                  # for file names: "MCQs"; "" = use the title
    by_hand: bool = False            # placed by him in the parts editor (2.4): the chapter's parts become files
    # the whole-book parts plan (18 Dec 2026): False = a bookmark only, never a cut ("do not cut"
    # for its kind); a line of his always cuts
    cut: bool = True
    group: str = ""                  # its kind in the parts plan ("MCQs"); "" = read from its name (partnames.key_of)
    answered: str = ""               # the doubts he said "looks right" to (learned.answer), for the export record
    # "Leave this part out" (24 Dec 2026): it still begins here, so the parts beside it stay as
    # they are, but it gets no file of its own. The chapter's own file keeps its pages
    left_out: bool = False
    # the line of the book it was found by, as read: tells two parts of one kind apart (partnames.said)
    printed: str = ""

    @property
    def label(self) -> str:
        return self.short or self.title or self.kind.value


# chapters that are one piece unless he says otherwise (19 Dec 2026): an appendix, Project Work, the
# answers at the back... Cutting "Project Work" gave "Project, Exercises, Project", no use. Past
# papers and question banks are NOT here: one of his books cuts them into Theory and Practical
RE_WHOLE_TITLE = re.compile(r"^(?:appendix|appendices|annexure|projectwork|glossary|bibliography|references$|"
                            r"logtables?|index$|mindmaps?|lastminuterevision|answersof|answersto|answerkey)")


@dataclass
class Section:
    """One output PDF: a chapter, a sample paper or a marking scheme.

    start_y / end_y (0-1 fractions of the page height, page read upright) let a
    section begin or end part-way down a page; 0.0 / 1.0 mean whole pages. Two
    neighbouring sections may share one page only where their parts of it do
    not overlap (the earlier one's end_y <= the later one's start_y).
    """

    start_page: int
    end_page: int
    kind: SectionKind = SectionKind.CHAPTER
    title: str = ""
    number: str = ""                 # "3", "II", "Paper 4" as printed
    certainty: Certainty = Certainty.SURE
    why: str = ""                    # one line for "Needs you": what is doubtful
    source: str = ""                 # bookmarks / contents / heading / manual
    paired_with: int | None = None   # index of the paper <-> scheme partner
    included: bool = True
    start_y: float = 0.0             # where on start_page it begins (0 = top)
    end_y: float = 1.0               # where on end_page it ends (1 = bottom)
    subsections: list[SubSection] = field(default_factory=list)
    part: str = ""                   # the Part it belongs to ("Part B: Indian Economic Development"); "" if none
    # only his own part lines cut this chapter (an export record from before 2.13 said so:
    # it then cut only at his lines, and reopening it must give the same files)
    hand_only: bool = False
    # part lines he removed: [page, y]; a guess found there again stays away (18 Dec 2026)
    dropped_parts: list = field(default_factory=list)
    # "Keep whole, no parts": True / False = his choice; None = by its title (RE_WHOLE_TITLE). Its
    # part lines stay here unused, so taking the tick off brings the parts back
    keep_whole: bool | None = None
    answered: str = ""               # the doubts he said "looks right" to (learned.answer), for the export record
    # the same "left out" for a first part no line names (the stretch before the first line)...
    first_left_out: bool = False
    # ... and for parts he left out that are not found yet: [page, y], from his last export's record,
    # or of a guess being looked for again (partnames.settle_left_out gives them to the guess)
    left_out_at: list = field(default_factory=list)
    # "One file" in the parts plan (27 Dec 2026): the kinds of part ("MCQs") whose parts go into ONE
    # file where they come more than once in the chapter. The same in every chapter of the book
    one_file: list = field(default_factory=list)
    # back material by the book's own contents list ("Past Examination Questions P.E.1 - P.E.76", after
    # the last numbered chapter): counted and named as an appendix while it has no number (30 Dec 2026)
    back: bool = False
    # he said where the chapters end (every section then has it: a join or a cut cannot lose it); what is
    # after that place has `back` (backmatter.py)
    end_said: bool = False
    # he put the start at this very place on its page (its top too): Split+ does not measure it again
    # by itself, except part-way down a page he turns, whose print has moved (31 Dec 2026)
    start_said: bool = False
    # kinds of part ("MCQs") he said this chapter has not, though most others have them: they are not asked
    # about again (the parts table, 31 Dec 2026). No file depends on it
    none_of: list = field(default_factory=list)

    @property
    def whole(self) -> bool:
        """One file with no parts. A line he drew in a chapter he never ticked means he wants parts."""
        if self.keep_whole is not None:
            return bool(self.keep_whole)
        return (self.kind == SectionKind.CHAPTER
                and bool(RE_WHOLE_TITLE.match(re.sub(r"[^a-z0-9]", "", self.title.lower())))
                and not any(x.by_hand for x in self.subsections))

    @property
    def page_count(self) -> int:
        return self.end_page - self.start_page + 1


TOP_SAME = 0.004   # of a page: a part line this close to another place on the same page is at that place


def at_top(s: Section, sub: SubSection) -> bool:
    """Does this part line stand where its chapter starts? Then it is the chapter's first part, which
    begins exactly there: the hair between the two is never a part of its own (25 Dec 2026)."""
    if sub.start_page != s.start_page:       # a chapter from the very foot of a page starts at the next page's top
        return s.start_y >= 1.0 - 1e-6 and sub.start_page == s.start_page + 1 and sub.start_y < TOP_SAME
    return abs(sub.start_y - s.start_y) < TOP_SAME


def top_line(s: Section) -> SubSection | None:
    """The line that is the chapter's first part (its name, kind and left-out mark), or None. Of
    several there his own wins over a guess, else the first; the others make no part."""
    there = sorted((x for x in s.subsections if at_top(s, x)), key=lambda x: (x.start_page, x.start_y))
    return next((x for x in there if x.by_hand), there[0] if there else None)


@dataclass
class PageFix:
    """A safe automatic fix, listed under "Fixed for you" and undoable."""

    page: int
    kind: FixKind
    rotate_degrees: int = 0          # 90 / 180 / 270 for ROTATE
    reason: str = ""
    applied: bool = True             # False once he undoes it


@dataclass
class Suggestion:
    """A possible start the engine read (a contents entry or a bookmark) but
    could not place: not a start, nothing is split on it. "Needs you" offers
    it with Accept (it becomes a start) and Dismiss."""

    page: int | None                 # best guess at its first page; None = not found
    title: str = ""
    kind: str = "chapter"            # a SectionKind value: chapter / sample_paper / marking_scheme
    why: str = ""                    # one plain line: what was read and why it is not a start
    source: str = ""                 # contents / bookmarks / heading


@dataclass
class ListedChapter:
    """One chapter as the book's own contents page lists it."""

    number: str = ""                 # "3" as printed; "" where the list gives none
    title: str = ""
    printed: str = ""                # its pages as printed: "3.1 - 3.42"
    page: int | None = None          # the PDF page it was matched to
    pages: int | None = None         # how long the list says it is


@dataclass
class BookPlan:
    """Everything the engine decided about one book; the screen edits it."""

    pdf_path: str
    fingerprint: str                 # size:sha256-of-first-4MB, as in bench.py
    page_count: int
    mode: BookMode = BookMode.TEXTBOOK
    sections: list[Section] = field(default_factory=list)
    fixes: list[PageFix] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    cancelled: bool = False          # analysis was stopped; sections are empty
    suggestions: list[Suggestion] = field(default_factory=list)   # possible starts he decides on
    listed: list[ListedChapter] = field(default_factory=list)     # the book's contents page, chapter by chapter
    mismatch: str = ""               # why the plan does not match it (one plain line); "" = it does
    unread: list[int] = field(default_factory=list)   # pages whose picture could not be read, after trying again
    unread_why: str = ""             # Windows cannot read pictures on this PC: why, and what helps (one or two lines)
    parts_unread: list[int] = field(default_factory=list)   # ... and those the part search could not read
    # his moves, replaced and inserted pages (2.10): applied only when files are written
    page_edits: PageEdits = field(default_factory=PageEdits)
    # names / cut of each kind of part from his last export of this book: given to guesses
    # found later (partnames.apply_rules); the parts themselves carry what is in force
    parts_rules: dict = field(default_factory=dict)

    def needs_you(self) -> list[Section]:
        return [s for s in self.sections if s.included and s.certainty == Certainty.CHECK]

    def doubtful_subsections(self) -> list[tuple[int, SubSection]]:
        """(section index, sub-section) pairs that should go to "Needs you"."""
        return [(i, sub) for i, s in enumerate(self.sections) if s.included and not s.whole
                for sub in s.subsections if sub.certainty == Certainty.CHECK and not sub.left_out]

    def check(self) -> list[str]:
        """Problems that must block export: overlaps, gaps, pages out of range, bad cuts.

        A gap is any stretch of the book, whole pages or part of a page after a
        cut, that no section covers: it would be in no file. A section that is
        left out (included=False) still covers its pages, since leaving it out
        was his choice; a plan with no sections yet has no gaps to report.
        """
        problems: list[str] = []
        prev_end = (0, 1.0)  # (page, y) where the sections so far end
        order = sorted(self.sections, key=lambda x: (x.start_page, x.start_y))
        for i, s in enumerate(order):
            if not (1 <= s.start_page <= s.end_page <= self.page_count):
                problems.append(f"section {i + 1}: pages {s.start_page}-{s.end_page} outside 1-{self.page_count}")
            if not (0.0 <= s.start_y < 1.0 and 0.0 < s.end_y <= 1.0):
                problems.append(f"section {i + 1}: a part-page cut lies outside the page")
            elif s.start_page == s.end_page and s.start_y >= s.end_y:
                problems.append(f"section {i + 1}: ends on page {s.end_page} above where it starts")
            if s.start_page < prev_end[0] or (s.start_page == prev_end[0] and s.start_y < prev_end[1] - 1e-6):
                problems.append(f"section {i + 1} starts on page {s.start_page}, inside the section before it")
            prev_end = max(prev_end, (s.end_page, s.end_y))
            last = (s.start_page, s.start_y)
            for sub in sorted(s.subsections, key=lambda x: (x.start_page, x.start_y)):
                at = (sub.start_page, sub.start_y)
                if not 0.0 <= sub.start_y < 1.0 or at < (s.start_page, s.start_y) \
                        or at >= (s.end_page, s.end_y) or sub.start_page > s.end_page:
                    problems.append(f"section {i + 1}: part '{sub.title}' (page {sub.start_page}) lies outside it")
                last = max(last, at)

        # gaps: walk the book from the top of page 1; the foot of a page is the top of the next
        eps = 1e-6

        def place(page: int, y: float) -> tuple[int, float]:
            return (page + 1, 0.0) if y >= 1.0 - eps else (page, max(0.0, y))

        def lost(a: tuple[int, float], b: tuple[int, float]) -> str:
            first, last_page = a[0], (b[0] if b[1] > eps else b[0] - 1)
            pages = f"page {first}" if first == last_page else f"pages {first}-{last_page}"
            if a[1] <= eps and b[1] <= eps:
                one = first == last_page
                return f"{pages} {'is' if one else 'are'} in no section, so no file would have {'it' if one else 'them'}"
            return f"part of {pages} is in no section, so no file would have it"

        book_end = (self.page_count + 1, 0.0)
        if order:
            cursor = (1, 0.0)
            for s in order:
                begin = min(place(s.start_page, s.start_y), book_end)
                if begin[0] > cursor[0] or (begin[0] == cursor[0] and begin[1] > cursor[1] + eps):
                    problems.append(lost(cursor, begin))
                cursor = max(cursor, place(s.end_page, s.end_y))
            if cursor[0] < book_end[0]:
                problems.append(lost(cursor, book_end))
        return problems

    def to_dict(self) -> dict[str, Any]:
        return _plain(asdict(self))

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "BookPlan":
        return cls(
            pdf_path=d["pdf_path"],
            fingerprint=d["fingerprint"],
            page_count=int(d["page_count"]),
            mode=BookMode(d.get("mode", "textbook")),
            sections=[_section_from(s) for s in d.get("sections", [])],
            fixes=[PageFix(**{**f, "kind": FixKind(f["kind"])}) for f in d.get("fixes", [])],
            notes=list(d.get("notes", [])),
            cancelled=bool(d.get("cancelled", False)),
            suggestions=[Suggestion(**x) for x in d.get("suggestions", [])],
            page_edits=PageEdits.from_dict(d.get("page_edits"), int(d["page_count"])),
            parts_rules=dict(d.get("parts_rules") or {}),
        )


def _section_from(s: dict[str, Any]) -> Section:
    subs = [SubSection(**{**x, "kind": SubKind(x.get("kind", "theory")),
                          "certainty": Certainty(x.get("certainty", "sure"))})
            for x in s.get("subsections", [])]
    return Section(**{**s, "kind": SectionKind(s["kind"]), "certainty": Certainty(s["certainty"]),
                      "subsections": subs})


def _plain(o: Any) -> Any:
    if isinstance(o, Enum):
        return o.value
    if isinstance(o, dict):
        return {k: _plain(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_plain(v) for v in o]
    return o
