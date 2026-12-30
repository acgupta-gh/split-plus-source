"""One row of the books list: the plan plus where its background work is."""
from __future__ import annotations

import itertools
import threading
from dataclasses import dataclass, field
from enum import Enum

from splitplus.library.readpages import ReadPages
from splitplus.models import BookPlan, Certainty

_ids = itertools.count(1)


class BookState(str, Enum):
    QUEUED = "queued"          # waiting for another book's analysis to finish
    ANALYSING = "analysing"    # finding the chapters
    READY = "ready"            # plan shown (page checks may still be running)
    CANCELLED = "cancelled"    # he stopped the analysis; "Analyse again" offered
    FAILED = "failed"          # could not read the file; message says why
    HELD = "held"              # looks like a duplicate: waits for "Add anyway" or "Skip"


@dataclass
class BookEntry:
    """A book in the list. `plan` is what the screen shows and edits."""

    name: str
    plan: BookPlan
    progress: float = 1.0          # analysis progress 0..1
    stage: str = ""                # what the analysis is doing right now
    state: BookState = BookState.READY
    error: str = ""
    quality_running: bool = False
    quality_progress: float = 0.0
    quality_done: bool = False
    page_doubts: list = field(default_factory=list)   # quality NeedsYou items still open
    report: object = None          # the page checks' QualityReport (rescan list, printed page numbers)
    parts_running: bool = False    # the sub-sections are being looked for
    parts_done: bool = False
    parts_failed: bool = False     # the last search could not run (not: no parts found)
    # page -> the turn (degrees, 0 left out) its parts were looked for under; a page turned
    # since (by him or the page checks) is read again and its guesses replaced (turnedparts)
    guess_turns: dict = field(default_factory=dict)
    turns_checking: bool = False   # turned pages are being read again for their parts
    # (page, turn) -> what the part search read on it (22 Dec 2026): a search after an edit reads
    # only pages it has not read yet. Kept in the cache folder for next time (library/readpages.py)
    part_pages: ReadPages = field(default_factory=ReadPages)
    # copies of the sections (Undo, Redo, Review's Cancel): those there when the running search
    # began, which it does not change, and those it could not answer for (their chapters stood
    # elsewhere): looked at when one becomes the plan again (Backend._look_if_unanswered)
    answered: list = field(default_factory=list)
    unanswered: list = field(default_factory=list)
    # where each part he has looked at begins (partrows): its tick in the chapter list
    parts_seen: list = field(default_factory=list)
    # ... and each chapter, the same way (chapterticks)
    chapters_seen: list = field(default_factory=list)
    # parts left out of the export (partsout): where the pages went when the screen was last brought
    # up to date (None = nothing is left out), what he has still to be told of that, and where the
    # parts his last export left out begin, until the first part search has answered
    left_was: object = None
    left_told: dict | None = None
    left_given: list = field(default_factory=list)
    # his moved / replaced pages do not fit the chapters and parts as they are now: why, as the export
    # would say it (with parts, chapters alone); whether he has still to be told (Backend._look_at_moves)
    moves_off: tuple = ("", "")
    moves_say: bool = False
    uid: int = field(default_factory=lambda: next(_ids))
    analyse_cancel: threading.Event = field(default_factory=threading.Event)
    quality_cancel: threading.Event = field(default_factory=threading.Event)
    generation: int = 0            # bumps on Re-analyse: late results from an old run are ignored
    duplicate: object = None       # library.DuplicateInfo while HELD (or noted after "Add anyway")
    check_duplicates: bool = True  # False when he already chose it (folder scan, "Add anyway")
    exported_to: str = ""          # the folder of the last finished export this session
    engine_starts: list = field(default_factory=list)          # corrections.Start, as the engine proposed
    suggestions_taken: list = field(default_factory=list)      # pages of suggestions he made starts
    suggestions_dismissed: list = field(default_factory=list)  # pages he said are not starts
    suggestions_said: list = field(default_factory=list)       # the Suggestions he said yes or no to (for the record)
    page_asked: list = field(default_factory=list)   # the page questions he was asked: those not open now are answered
    # what came back from his last export and counts now (the same object as `learned` until Undo
    # learned; its Undo brings it back). Aside: what is on the other side of Undo learned's step,
    # as (recalled, learned_turns, page_asked), for its Undo and Redo (pagesteps)
    recalled: object = None
    recalled_aside: tuple | None = None
    engine_plan: tuple | None = None   # (sections, suggestions) as the engine made them: Undo learned
    learned: object = None             # library.learned.Learned applied to this plan, or None
    learned_seen: bool = False         # he has had this book in front of him since it was applied
    join: object = None                # library.joinparts.JoinedBook: a book joined from part files
    # a part (MCQs, exercises...) whose start is a guess is a question only when
    # parts become files of their own; as bookmarks inside the chapter a wrong
    # guess costs nothing, and 59 such questions buried his 1 real one (8 Dec 2026)
    ask_parts: bool = False
    # a chapter (or part) file split later (2.4): the whole file is one chapter, no chapter
    # finding, no page checks; only the parts HE draws are written, to a folder beside it;
    # the file itself is only read
    whole_file: bool = False
    file_info: object = None           # library.splitfile.SplitFileInfo when Split+'s record lists it
    detect_whole: bool = True
    repaired: bool = False             # the PDF was damaged; PyMuPDF repaired it on opening
    table_used: bool = False             # his chapter table made the plan: the contents page no longer overrules it
    table_kept: bool = False             # ... in an earlier session: no Undo step here takes it back
    learned_turns: dict = field(default_factory=dict)   # page -> degrees put back from his last export          # look for that record when added (False: he chose how to open it)
    # his edits (plan, turns, part lines) since the last finished export: closing the window or
    # an update asks first while any book has some. The number of the state the book is in, not a
    # flag: an edit made WHILE an export writes is not covered by it (the export works on a copy
    # taken when it started), and Undo back to the exported state is that state again (ui/bookstate.py)
    edits: int = 0
    exported_edits: int = 0
    last_edit: int = 0                 # the highest number given: none is used twice
    moves: int = 0                     # edits, Undos and Redos made: "did the plan change while this was open?"
    exported_key: str = ""             # what the files were made from (bookstate.files_key); "" = nothing written
    went_back: bool = False            # Undo or Redo brought the exported state back: bookstate.check
    differs: int = -1                  # ... and it was not what the files hold: the number it has since
    exported_parts: bool = False       # that export also wrote the parts as files (the bar says so)
    parts_by: int = 0                  # which part finder answered (finder.FINDER); 0 = none yet
    parts_new: list = field(default_factory=list)   # places (as in parts_seen) that got a file when it was asked again
    looking_again: bool = False        # ... it is being asked again now (ui/lookagain.py)
    old_names: bool = False            # his part lines are from before "Competency-Based" was in the list
    restoring: dict | None = None      # open last time and not read back yet: its row in keepopen's list
    batch: int = 0                     # books added together (one drop / pick / folder): see _analysis_done
    added_at: tuple = ()               # what was in front when it was added (Backend._at_work)

    @property
    def unexported(self) -> bool:
        return self.edits != self.exported_edits

    def changed(self) -> None:
        """An edit: the book is in a state it was never in before."""
        self.moves += 1
        self.new_number()

    def new_number(self) -> None:
        self.last_edit = self.edits = max(self.last_edit, self.edits, self.exported_edits) + 1

    @property
    def has_plan(self) -> bool:
        return self.state == BookState.READY

    @property
    def running(self) -> bool:
        return self.state in (BookState.QUEUED, BookState.ANALYSING) or self.quality_running

    def section_doubts(self) -> int:
        return len(self.plan.needs_you()) if self.has_plan else 0

    def part_doubts(self) -> int:
        """Sub-sections (MCQs, exercises...) whose start is a guess."""
        return len(self.plan.doubtful_subsections()) if self.has_plan and self.ask_parts else 0

    def plan_problems(self) -> list[str]:
        """What in the plan itself blocks export (pages in no section, an overlap); each is in Needs you."""
        return self.plan.check() if self.has_plan else []

    def suggestion_count(self) -> int:
        """Contents entries / bookmarks the engine could not place: possible starts he decides on."""
        return len(getattr(self.plan, "suggestions", [])) if self.has_plan else 0

    def needs_count(self) -> int:
        return (len(self.plan_problems()) + self.section_doubts() + self.part_doubts()
                + self.suggestion_count() + (len(self.page_doubts) if self.has_plan else 0))

    def check_sections(self) -> list:
        return [s for s in self.plan.sections if s.included and s.certainty == Certainty.CHECK]
