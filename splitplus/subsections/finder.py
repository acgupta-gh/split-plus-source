"""find_subsections: the parts inside each chapter, and part-page starts.

Runs after the chapter plan is shown. Pages are read by a pool of threads (each
with its own copy of the PDF) or, for a big book, by a few processes (apart.py):
the PDF library holds Python's lock while it reads, so threads take turns. Cancelling is a normal outcome: the
plan comes back unchanged with a note.
"""
from __future__ import annotations

import copy
import os
import re
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from multiprocessing import get_context
from pathlib import Path
from typing import Callable

import pymupdf

from ..log import get_logger
from ..models import BookPlan, Certainty, FixKind, Section, SectionKind, SubKind, SubSection
from ..workerguard import exit_with_parent
from . import headings as hd
from .pagelines import HEADER_ZONE, Line, PageLines, read_page

log = get_logger("splitplus.subsections")

# Which finder this is. An open book keeps the answer it got; one from an older finder is asked again (ui/lookagain).
# Raise it whenever headings.py, pagelines.py or this file can find something they could not (a test says so).
# 1: up to 2.21.0. 2: "Competency Based Questions" is a kind of its own; what 2.21.0 learnt reaches open books.
# 3: a scanned page is read whole, so what begins half-way down is found too.
# 4: a QR caption over two lines and a box in the middle of the theory are no parts; "PART B" at the very top of its
#    page is seen; a part unlike the rest of the book is asked about (ask_unlike).
FINDER = 4
THREADS = 8
CHUNK = 12            # pages a helper process takes at a time
CANCEL_NOTE = "Sub-section search was cancelled; no sub-sections were added."
AGAIN_WAIT = 0.3      # seconds before the pages that failed are read once more
GIVE_UP = 8           # so many failing again one after the other: the reader does not work here at all


@dataclass
class SubsectionScan:
    plan: BookPlan
    cancelled: bool = False
    seconds: float = 0.0
    pages_read: int = 0
    pages_ocr: int = 0
    ocr_seconds: float = 0.0     # summed over threads
    failed_pages: int = 0        # not read, after trying again (plan.parts_unread says which)
    read: dict = field(default_factory=dict)    # what was read now: (page, turn) -> PageLines


def find_subsections(pdf_path, plan: BookPlan, progress: Callable[[float, str], None] | None = None,
                     cancel: Callable[[], bool] | None = None,
                     known: dict[tuple[int, int], PageLines] | None = None) -> BookPlan:
    """A copy of plan with each chapter's sub-sections filled in (replacing any
    it had) and with start_y / end_y set where a section's heading sits
    part-way down its first page. Doubtful ones carry Certainty.CHECK.

    known: the pages read before, by (page, turn); they are not read again, and those read now
    are added. Reading is all but a second of a search (22 Dec 2026: 128 s of 129 on a book of
    638 pages), and what a page says does not depend on the chapters."""
    scan = scan_subsections(pdf_path, plan, progress, cancel, known=known)
    if known is not None:
        known.update(scan.read)
    return scan.plan


# ------------------------------------------------------------ reading pages

def _pages_to_read(plan: BookPlan, dropped: set[int]) -> list[int]:
    want: set[int] = set()
    order = sorted(plan.sections, key=lambda s: (s.start_page, s.start_y))
    for i, s in enumerate(order):
        if not s.included and s.kind != SectionKind.CHAPTER:
            continue
        if s.kind == SectionKind.CHAPTER and s.included:
            want.update(range(s.start_page, s.end_page + 1))
        if i and _adjacent(order[i - 1], s):
            want.add(s.start_page)
    return sorted(p for p in want if 1 <= p <= plan.page_count and p not in dropped)


def _turns_and_dropped(plan: BookPlan) -> tuple[dict[int, int], set[int]]:
    rot: dict[int, int] = {}
    dropped: set[int] = set()
    for f in plan.fixes:
        if f.applied and f.kind == FixKind.ROTATE:
            rot[f.page] = (rot.get(f.page, 0) + f.rotate_degrees) % 360
        elif f.applied and f.kind == FixKind.DROP_BLANK:
            dropped.add(f.page)
    return rot, dropped


def unread(plan: BookPlan, known: dict[tuple[int, int], PageLines]) -> int:
    """How many pages a search of this plan would still have to read."""
    rot, dropped = _turns_and_dropped(plan)
    return sum((p, rot.get(p, 0)) not in known for p in _pages_to_read(plan, dropped))


def _adjacent(prev: Section, s: Section) -> bool:
    return prev.end_page == s.start_page - 1 and prev.end_y >= 1.0 and s.start_y <= 0.0


_OPENING = threading.Lock()


def _open(path: str) -> pymupdf.Document:
    """One thread at a time. Several opening the same DAMAGED PDF at the same instant ended the whole
    program (30 Dec 2026: 19 of 48 runs, 2.20.1 too; never with a whole PDF)."""
    with _OPENING:
        return pymupdf.open(path)


def _read_chunk(path: str, todo: list[tuple[int, int]]) -> list[tuple[int, PageLines | None]]:
    """In a helper process: these (page, turn)s read, two at a time (Windows OCR does wait). None = not read."""
    local = threading.local()
    docs: list[pymupdf.Document] = []

    def one(at: tuple[int, int]) -> tuple[int, PageLines | None]:
        p, turn = at
        try:
            d = getattr(local, "doc", None)
            if d is None:
                d = local.doc = _open(path)
                docs.append(d)
            return p, read_page(d[p - 1], p, turn)
        except Exception:
            log.warning("page not read", exc_info=True, extra={"page": p})
            return p, None
    try:
        with ThreadPoolExecutor(2) as ex:
            return list(ex.map(one, todo))
    finally:
        for d in docs:
            d.close()


def _read_in_helpers(path: str, todo: list[tuple[int, int]], helpers: int) -> dict[int, PageLines | None]:
    """The pages read by `helpers` processes. Fewer than asked for = a helper died (a page that
    crashes the PDF library): the caller reads the rest itself."""
    got: dict[int, PageLines | None] = {}
    ex = ProcessPoolExecutor(max_workers=helpers, mp_context=get_context("spawn"), initializer=exit_with_parent)
    try:
        for fut in [ex.submit(_read_chunk, path, todo[i:i + CHUNK]) for i in range(0, len(todo), CHUNK)]:
            got.update(fut.result())
    except BrokenProcessPool:
        log.warning("a part-search helper stopped; its pages are read again", extra={"read": len(got), "of": len(todo)})
    finally:
        ex.shutdown(wait=True, cancel_futures=True)
    return got


def scan_subsections(pdf_path, plan: BookPlan, progress=None, cancel=None,
                     threads: int = THREADS, helpers: int = 0, known: dict | None = None) -> SubsectionScan:
    """helpers > 1: the pages are read by that many processes first (no progress or cancel
    meanwhile: apart.py runs this in a process of its own and stops that one). known: see
    find_subsections; the pages read now come back in .read."""
    t0 = time.perf_counter()
    out = copy.deepcopy(plan)
    rot, dropped = _turns_and_dropped(plan)
    todo = _pages_to_read(plan, dropped)
    scan = SubsectionScan(out)
    local = threading.local()
    docs: list[pymupdf.Document] = []
    lock = threading.Lock()
    path = str(Path(pdf_path))

    def read(p: int) -> PageLines:
        d = getattr(local, "doc", None)
        if d is None:
            d = local.doc = _open(path)
            with lock:
                docs.append(d)
        return read_page(d[p - 1], p, rot.get(p, 0))

    pages: dict[int, PageLines] = {p: known[p, rot.get(p, 0)] for p in todo if (p, rot.get(p, 0)) in known} \
        if known else {}
    todo = [p for p in todo if p not in pages]
    remembered = len(pages)
    stop = False
    failed: list[int] = []

    def take(p: int, pl: PageLines | None) -> None:
        if pl is None:
            failed.append(p)
            return
        pages[p] = scan.read[p, rot.get(p, 0)] = pl
        if pl.method == "ocr":
            scan.pages_ocr += 1
            scan.ocr_seconds += pl.ocr_seconds
    if helpers > 1:
        got = _read_in_helpers(path, [(p, rot.get(p, 0)) for p in todo], helpers)
        for p, pl in got.items():
            take(p, pl)
        todo = [p for p in todo if p not in got]
    ex = ThreadPoolExecutor(max_workers=max(1, min(threads, os.cpu_count() or 4)),
                            thread_name_prefix="subsections")
    try:
        pending = {ex.submit(read, p): p for p in todo}
        done = 0
        while pending:
            if cancel and cancel():
                stop = True
                break
            finished, _ = wait(list(pending), timeout=0.25, return_when=FIRST_COMPLETED)
            for fut in finished:
                p = pending.pop(fut)
                done += 1
                try:
                    pl = fut.result()
                except Exception:
                    log.warning("page not read", exc_info=True, extra={"page": p})
                    pl = None
                take(p, pl)
            if progress and finished:
                progress(min(0.99, done / max(1, len(todo))), f"Looking for parts of chapters: page {done} of {len(todo)}")
        # a page that fails on a busy PC reads well a moment later: once more, one at a time
        again, failed[:] = sorted(failed), []
        if again and not stop:
            time.sleep(AGAIN_WAIT)
        for i, p in enumerate(again):
            if cancel and cancel():
                stop = True
            if stop or len(failed) == i >= GIVE_UP:
                failed += again[i:]
                break
            try:
                take(p, ex.submit(read, p).result())
                log.info("page read the second time", extra={"page": p})
            except Exception:
                log.warning("page not read, tried again", exc_info=True, extra={"page": p})
                take(p, None)
    finally:
        ex.shutdown(wait=True, cancel_futures=True)
        for d in docs:
            d.close()
    scan.pages_read = len(pages) - remembered
    if stop:
        scan.plan = copy.deepcopy(plan)
        scan.plan.notes.append(CANCEL_NOTE)
        scan.cancelled = True
        scan.seconds = round(time.perf_counter() - t0, 2)
        log.info("subsections cancelled", extra={"pages_read": scan.pages_read})
        return scan

    _refine_starts(out, pages)
    for s in out.sections:
        if s.kind == SectionKind.CHAPTER and s.included:
            s.subsections = _parts_of(s, pages)
    ask_unlike(out.sections)
    out.parts_unread = sorted(failed)
    scan.failed_pages = len(failed)
    if failed:
        out.notes.append(f"{scan.failed_pages} page(s) could not be read while looking for parts of chapters.")
    scan.seconds = round(time.perf_counter() - t0, 2)
    if progress:
        progress(1.0, "Parts of chapters found")
    log.info("subsections done", extra={"pages_read": scan.pages_read, "remembered": remembered, "pages_ocr": scan.pages_ocr,
                                        "seconds": scan.seconds,
                                        "parts": sum(len(s.subsections) for s in out.sections)})
    return scan


# ------------------------------------------------------------ part-page starts

def _top_heading_score(s: Section, ln: Line) -> float:
    if not ln.text:
        return 0.0
    if s.kind == SectionKind.CHAPTER:
        words = hd.CHAPTER_WORDS
    elif s.kind == SectionKind.SAMPLE_PAPER:
        words = hd.PAPER_WORDS
    elif s.kind == SectionKind.MARKING_SCHEME:
        words = hd.SCHEME_WORDS
    else:
        words = hd.CHAPTER_WORDS + hd.PAPER_WORDS
    return max(hd.starts_like(ln.text, words), hd.title_score(ln.text, s.title))


def _cut_above(pl: PageLines, ln: Line) -> float:
    """The cut between the heading `ln` and the last line above it.

    A line counts as "above" when it STARTS above the heading: with tight
    spacing the text boxes of neighbouring lines overlap a little, and a line
    whose box ends just below the heading's top is still the line before it
    (review, 6 Dec 2026: counting only boxes that end above the heading put the
    cut through that line and it vanished from both files). The cut is the middle
    of the gap, or of the overlap when the boxes touch, where there is no ink.

    A box that covers most of the heading is no line before it: it is the heading
    itself, read a second time (the garbled reading beside the good one), or stands
    beside it. The cut goes above both (30 Dec 2026: the garbled box ended below the
    heading, so the cut ran through the middle of its words).
    """
    top = ln.y0
    for a in pl.lines:
        if a is not ln and min(a.y1, ln.y1) - max(a.y0, ln.y0) > SAME_LINE * (ln.y1 - ln.y0):
            top = min(top, a.y0)
    above = [a for a in pl.lines if a is not ln and a.y0 < top - 1e-6]
    prev = max((a.y1 for a in above), default=0.0)
    return round((prev + top) / 2, 4)


def _in_white(pl: PageLines, ln: Line, y: float) -> float:
    """The cut `y` above the heading `ln`, moved to the nearest white gap between that heading and
    the middle of the line before it when `y` itself is on print or on a picture beside the
    heading (31 Dec 2026). No gap known there: `y`. Chapter starts do not use this."""
    if any(a <= y <= b for a, b in pl.gaps):
        return y
    ends = ln.y0 + 0.3 * (ln.y1 - ln.y0)        # a line reaching further down stands beside the heading
    floor = max((m for a in pl.lines if a is not ln and a.y0 < ln.y0 - 1e-6 and a.y1 <= ends
                 and a.y1 - a.y0 > 0.004 and (m := (a.y0 + a.y1) / 2) < y), default=0.0)
    ends = ln.y0 + 0.35 * (ln.y1 - ln.y0)       # its box may begin in the white above it, or on the line before
    mids = [(a + b) / 2 for a, b in pl.gaps if a >= floor and (a + b) / 2 <= ends]
    return round(min(mids, key=lambda m: abs(m - y)), 4) if mids else y


def _under_questions(pl: PageLines, ln: Line) -> Line:
    """The banner "QUESTIONS" straight above the heading, else the heading: the banner was left as
    the last line of the part before (31 Dec 2026)."""
    return next((a for a in pl.lines if hd.over_questions(a.text) and a.featured
                 and a.y0 < ln.y0 and -0.01 < ln.y0 - a.y1 < UNDER_BANNER), ln)


SAME_LINE = 0.6      # a box over more than this share of the heading's height is the heading, or beside it


TOP_CUT = 0.2    # a doubtful part-page start above this is a whole-page start

# An opener's own lines above its title: "Unit 2", "Chapter", "Lesson III", and a big
# chapter number ("3", "IV", "07"); OCR reads a big 1 as l or |.
_LABEL = r"(unit|chapter|lesson|module|theme|block)"
_NUM = r"([0-9]{1,3}|[ivxlc]{1,6}|[a-z])"
_LABEL_ALONE = re.compile(rf"^{_LABEL}(\s*[-:.#]?\s*{_NUM})?\s*[.:]?$", re.I)
_LABEL_LEAD = re.compile(rf"^{_LABEL}\s*[-:.#]?\s*{_NUM}\b", re.I)
_BARE_NUMBER = re.compile(r"^(no\.?\s*)?([0-9]{1,3}|[ivxlc]{1,6}|[l|])\s*[.:]?$", re.I)
OPENER_GAP = 0.12   # a line further than this above the opener's next line is not part of it
OPENER_MARK_W = 0.1  # widest unread big mark taken as a chapter number (a 2-digit "12" is ~0.07)


def _opener_furniture(ln: Line) -> bool:
    """A unit / chapter label, or a big chapter number on a line of its own.

    A label with more words after it ("UNIT 2 THE CELL") counts only when it looks
    like a heading, so a sentence such as "Unit cell is the smallest..." never does."""
    t = (ln.text or "").strip()
    if not t:
        # Windows OCR often reads nothing in a lone big digit: a big, narrow mark
        # on a line of its own is taken as the chapter number
        return ln.big and ln.x1 - ln.x0 <= OPENER_MARK_W
    if len(t) > 60:
        return False
    if _BARE_NUMBER.match(t):
        return ln.featured      # a centred or big number, not a stray answer "4."
    if _LABEL_ALONE.match(t):
        return True
    return ln.featured and bool(_LABEL_LEAD.match(t))


def _opener_top(pl: PageLines, ln: Line) -> Line:
    """The first line of the opener whose title is `ln`.

    Outsider audit #1 (10 Dec 2026): a "Unit 2" line and a big "3" above the title
    belong to the chapter; cutting just above the title left them at the foot of
    the chapter before. Climbs up from the title over unit / chapter labels and big
    numbers (and at most two heading-like lines between them, such as the unit's
    name), and stops at the first ordinary line, an unread line or a wide gap.
    """
    above = sorted((a for a in pl.lines if a is not ln and a.y0 < ln.y0 - 1e-6 and a.y0 >= HEADER_ZONE),
                   key=lambda a: a.y0, reverse=True)
    top, low, pending = ln, ln, 0
    for a in above:
        if a.y1 - a.y0 <= 0.004:
            continue            # a thin rule: neither stops the climb nor joins it
        if low.y0 - a.y1 > OPENER_GAP:
            break
        if _opener_furniture(a):
            top, low, pending = a, a, 0
        elif a.featured and pending < 2:
            low, pending = a, pending + 1
        else:
            break
    return top


def _title_above(pl: PageLines, s: Section, ln: Line) -> Line | None:
    """The first line of the section's title when it is set over two to four lines
    above `ln`: none of its lines names the section alone, so the first line that
    did was one under the title ("CHAPTER LEARNING OBJECTIVES"), and the cut fell
    between the two (12 Dec 2026)."""
    above = [a for a in pl.lines if a.y0 < ln.y0 - 1e-6 and a.y1 - a.y0 > 0.004]
    above.sort(key=lambda a: (a.y0, a.x0))
    for n in range(2, 5):
        for i in range(len(above) - n + 1):
            run = above[i:i + n]
            if all(a.text and (a.featured or a.big) for a in run) \
                    and hd.title_score(" ".join(a.text.strip() for a in run), s.title) >= 0.85:
                return run[0]
    return None


def _refine_starts(plan: BookPlan, pages: dict[int, PageLines]) -> None:
    order = sorted(plan.sections, key=lambda s: (s.start_page, s.start_y))
    for prev, s in zip(order, order[1:]):
        if _adjacent(prev, s) and not s.start_said:
            pl = pages.get(s.start_page)
            if pl is not None:
                refine_start(prev, s, pl)


PART_WAY = "starts part-way down page"


CHECK_CUT = ": check the cut"


def part_way_text(page: int, cut: float, doubt: bool) -> str:
    return f"{PART_WAY} {page} (cut at {round(cut * 100)}% of the page)" + (CHECK_CUT if doubt else "")


def mark_start(s: Section, text: str, ask: bool) -> None:
    """Say on the section where its start was measured, and ask about it when that is a doubt.
    (Never makes a doubtful section sure.)"""
    if ask:
        s.certainty = Certainty.CHECK
        s.why = "; ".join(x for x in (s.why, text) if x)
    elif not s.why:
        s.why = text


def refine_start(prev: Section, s: Section, pl: PageLines) -> bool:
    """`s` (a whole-page start right after `prev`) begins where its heading is on its first
    page, read as `pl`. Moves the boundary and returns True when that is part-way down."""
    got = measure_start(s, pl)
    if got is None:
        return False
    cut, doubt = got
    s.start_y = cut
    prev.end_page, prev.end_y = s.start_page, cut
    mark_start(s, part_way_text(s.start_page, cut, doubt), doubt)
    return True


def measure_start(s: Section, pl: PageLines) -> tuple[float, bool] | None:
    """(cut, is it a doubt) where `s`, which starts with its first page, really begins on it:
    part-way down when its heading sits below the end of the section before. None = with the
    page. Also used when that page is turned later (ui.turnedparts.remeasure_starts)."""
    if pl.method == "empty":
        return None
    pl = pl.seen_by("starts")
    best: tuple[float, Line] | None = None
    for ln in pl.lines:
        if ln.y0 < HEADER_ZONE or not (ln.featured or ln.big):
            continue
        sc = _top_heading_score(s, ln)
        if sc >= 0.85:
            best = (sc, ln)
            break   # the first heading-like line that names the section
    if best is None:
        return None
    sc, ln = best
    top = _opener_top(pl, _title_above(pl, s, ln) or ln)
    body_above = [a for a in pl.above(top.y0) if a.y1 - a.y0 > 0.004]
    if len(body_above) < 2:
        return None   # nothing of the previous section on this page
    cut = _cut_above(pl, top)
    if not 0.05 < cut < 0.95:
        return None
    doubt = sc < 0.95 or len(body_above) < 3
    if doubt and cut < TOP_CUT:
        # two or three lines at the very top above a heading that may be the
        # chapter's (a header, print showing through from the back): the
        # chapter starts with the page and nothing is asked (DEF p141, 8 Dec 2026)
        return None
    return cut, doubt


# ------------------------------------------------------------ chapter parts

LEAD_WHY = "the chapter's opening part, before the first sub-heading"

_OBJECTIVE_LIKE = (SubKind.OBJECTIVE, SubKind.CASE_STUDY)
_HOLDS_OBJECTIVE = "Objective Type Questions"   # its MCQs, blanks, matching... are inside it
_HOLDS_ANSWERS = "Exercises"                    # "Revision Exercise": its short and long answer questions
_ANSWER_TYPES = ("Short Answer Questions", "Long Answer Questions")
_AFTER_ANSWERS = ("Chapter Test",)              # what may follow a chapter's answers
_TOPIC = re.compile(r"^\W{0,2}([0-9]{1,2})\s?[.·]\s?([0-9]{1,2})\.?\s+(?=\S*[A-Za-z]{2})(.{4,90})$")
_KEY = re.compile(r"(?:^|\s)[0-9lIOSsote]{1,3}\s?[.,)]\s{0,2}[(\[]\s?[a-d]\s?[)\]]")   # "4. (a)" of an answer key
KEY_LEAST = 5       # this many "4. (a)" on one page below a heading: answers, not questions


BOOK_PART_WHY = "the book's own part heading"
# "PART A: ACCOUNTING THEORY", "Part II - Practical Problems": a back section's own parts
_BOOK_PART = re.compile(r"^\W{0,3}PART\s*[-–—]?\s*([A-F]|I{1,3}|IV|V|VI)\s*[:.\-–—)]?\s+([A-Za-z].{2,70})$",
                        re.I)


BOOK_PART_TOP = 0.04     # large AND centred, a book part may stand this high: volume 1 had it at 0.084, volume 2 at 0.066


def book_part(ln: Line) -> tuple[str, str] | None:
    """(letter, title) of a "PART A: ..." heading set large or centred, else None."""
    m = _BOOK_PART.match((ln.text or "").strip())
    if not m or not (ln.big or ln.centred) or not ln.featured:
        return None
    if ln.y0 < (BOOK_PART_TOP if ln.big and ln.centred else HEADER_ZONE):
        return None
    if not m[1][0].isupper() or sum(c.isalpha() for c in m[2]) < 4:
        return None
    return m[1].upper(), m[2].strip(" .:-–—")


def is_book_part(x: SubSection) -> bool:
    return x.why.startswith(BOOK_PART_WHY)


def inside_part(before: list[SubSection], h: SubSection) -> bool:
    """Is this heading inside the part before it, not a part of its own?

    Rules across the parts of one chapter (also used when a turned page is read again)."""
    if not before:
        return False
    if any(is_book_part(x) for x in before):
        # a section split into the book's own parts (Part A, Part B): every other
        # heading (MCQs, Assertion-Reason... over and over) is inside one of them
        return not is_book_part(h) or any(is_book_part(x) and x.short == h.short for x in before)
    prev = before[-1]
    if prev.title == h.title:
        return True         # the same heading again (running head, "contd.")
    if h.title == "Answers" and prev.kind in _OBJECTIVE_LIKE:
        return True         # a bare "Answers" after objective questions is their answer key
    if prev.title == _HOLDS_OBJECTIVE and h.kind == SubKind.OBJECTIVE:
        return True
    if prev.title == _HOLDS_ANSWERS and h.title in _ANSWER_TYPES:
        return True
    # an answer key repeats the headings of the objective questions it answers; with
    # none before it, these are new questions that follow the answers
    return prev.title == "Answers" and h.kind in _OBJECTIVE_LIKE and any(x.kind in _OBJECTIVE_LIKE for x in before[:-1])


def stray_answers(parts: list[SubSection], i: int) -> bool:
    """A bare "Answers" in the middle of a chapter is the answer key of the questions
    above it (whose heading was missed); only the chapter's closing answers are a part
    of their own (a test paper may still follow them)."""
    return parts[i].title == "Answers" and any(x.title not in _AFTER_ANSWERS for x in parts[i + 1:])


def _topics(s: Section, pages: dict[int, PageLines]) -> list[tuple[int, float, int]]:
    """(page, y, k) of the chapter's own numbered topics, "9.4 SUPPLY FUNCTION" in chapter 9.

    Empty when the chapter's number is not known or fewer than three topics were read."""
    digits = re.sub(r"[^0-9]", "", s.number or "")
    if not digits:
        return []
    out = []
    for p in range(s.start_page, s.end_page + 1):
        pl = pages.get(p)
        for ln in pl.lines if pl else ():
            m = _TOPIC.match((ln.text or "").strip()) if ln.y0 >= HEADER_ZONE else None
            if (m and int(m[1]) == int(digits) and ln.x0 < 0.5 and m[3][0].isupper()
                    and (ln.featured or m[3].upper() == m[3]) and hd.match_heading(ln.text) is None):
                out.append((p, ln.y0, int(m[2])))
    return out if len({k for _, _, k in out}) >= 3 else []


def _contents_box(s: Section, pl: PageLines) -> float:
    """Where the list of the chapter's topics on its opening page ends (0 = there is none).

    "4.8 Solved Practicals" in that list is not where the practicals start."""
    digits = re.sub(r"[^0-9]", "", s.number or "")
    if not digits or pl.page != s.start_page:
        return 0.0
    seen: list[tuple[float, int]] = []
    for ln in pl.lines:
        m = _TOPIC.match((ln.text or "").strip())
        if m and int(m[1]) == int(digits):
            seen.append((ln.y0, int(m[2])))
    # the list runs up to where the numbers start again: 4.1 ... 4.8, then "4.1 Introduction"
    for (a, ka), (b, kb) in zip(seen, seen[1:]):
        if kb < ka:
            return b
    return seen[-1][0] + 1e-6 if len(seen) >= 4 else 0.0


_SCAN = re.compile(r"\W*(?:\S\W+)?scan\b", re.I)          # as in headings.match_heading, which knows one line only


def _qr_captions(pl: PageLines) -> list[Line]:
    """The further lines of a caption beside a QR code: "Scan for Additional Practical Problems and" / "Missing
    Value Questions" (1 Jan 2027). Only a block that BEGINS with "Scan": a real heading may stand as close under
    an ordinary line (two did in volume 1 of the same book)."""
    out: list[Line] = []
    for a in pl.lines:
        if not _SCAN.match(a.text or ""):
            continue
        last, h = a, a.y1 - a.y0
        for b in sorted(pl.lines, key=lambda x: x.y0):
            if (b.text and b.y0 > last.y0 + 0.3 * h and b.y0 - last.y1 < 0.35 * h and not _SCAN.match(b.text)
                    and b.x0 >= a.x0 - 0.02 and b.x1 <= a.x1 + 0.03 and 0.7 * h < b.y1 - b.y0 < 1.4 * h):
                out.append(b)
                last = b
    return out


_ILLUSTRATION = re.compile(r"^\W{0,3}[Il1|]{2,3}ustrat\w{0,5}\W{0,3}(?:No\W{0,3})?([0-9]{1,3})(?![0-9])")


def _illustrations(s: Section, pages: dict[int, PageLines]) -> list[tuple[int, float, int]]:
    """(page, y, number) of the chapter's worked examples, "Illustration 44.", in reading order."""
    return sorted((p, ln.y0, int(m[1])) for p in range(s.start_page, s.end_page + 1)
                  for ln in (pages[p].lines if p in pages else ()) if ln.x0 < 0.5
                  for m in [_ILLUSTRATION.match((ln.text or "").strip())] if m)


def _theory_goes_on(examples: list[tuple[int, float, int]], p: int, y: float) -> bool:
    """Do the numbered illustrations simply go on after this place (43 before it, 44 and 45 after)?"""
    before = [k for q, v, k in examples if (q, v) < (p, y)]
    after = [k for q, v, k in examples if (q, v) > (p, y)][:2]
    return bool(before) and len(after) == 2 and before[-1] < after[0] <= before[-1] + 3 and after[0] < after[1] <= after[0] + 3


def _answer_key_below(pl: PageLines, ln: Line) -> bool:
    n = sum(len(_KEY.findall(a.text)) for a in pl.lines if a.text and a.y0 >= ln.y0 - 1e-6)
    return n >= KEY_LEAST


def _parts_of(s: Section, pages: dict[int, PageLines]) -> list[SubSection]:
    pages = {p: pl.seen_by("parts") for p, pl in pages.items() if pl is not None and s.start_page <= p <= s.end_page}
    topics = _topics(s, pages)
    hits, inside = _headings_of(s, pages, topics)
    if s.number or not _book_parts_in_order(hits):
        # only a back section (no chapter number: "Past Examination Questions") is divided
        # into the book's own parts, and only into Part A, B... or I, II... in order; a
        # chapter's "Part I: Balance Sheet" is a topic, and one "Part A" alone is nothing
        hits, inside = _headings_of(s, pages, topics, book_parts=False)
    if not hits and len(inside) >= 3:
        # every one of three or more different parts would go: the numbered topics after
        # them are the chapter's closing pages (a glossary), not its theory going on
        hits, _ = _headings_of(s, pages, [])
    return _with_lead(s, hits)


UNDER_BANNER = 0.04      # of a page: a line this close below a heading has no question between the two
_PART_ORDER = ("ABCDEF", ("I", "II", "III", "IV", "V", "VI"))


def _book_parts_in_order(hits: list[SubSection]) -> bool:
    """True when there are no book parts, or two or more that run A, B, C... (or I, II...)."""
    got = [x.short.removeprefix("Part ") for x in hits if is_book_part(x)]
    if not got:
        return True
    return len(got) >= 2 and any(list(seq[:len(got)]) == got for seq in _PART_ORDER)


def _letters(text: str) -> str:
    """"Self Assessment Tests 4.2" -> SELFASSESSMENTTEST."""
    return re.sub(r"[^A-Z]|S$", "", hd.compact(re.sub(r"[\s0-9.\-]+$", "", text)))


def _headings_of(s: Section, pages: dict[int, PageLines], topics: list[tuple[int, float, int]],
                 book_parts: bool = True) -> tuple[list[SubSection], set[str]]:
    """The chapter's part headings, and the names of those held back because its
    numbered topics go on after them (two or more: one alone is a closing page).

    A section the book itself divides into parts ("PART A: ACCOUNTING THEORY", "PART B:
    PRACTICAL PROBLEMS" in a back section of past questions) gets those as its parts;
    the headings inside them are not parts of their own (17 Dec 2026)."""
    hits: list[SubSection] = []
    inside: set[str] = set()
    banner = (0, 0.0)           # where "Competency Based Questions" was last printed: page, its lower edge
    examples = _illustrations(s, pages)
    answers_on, answers_to = 0, ""      # the page where "ANSWERS OF OBJECTIVE QUESTIONS" was last printed
    for p in range(s.start_page, s.end_page + 1):
        pl = pages.get(p)
        if pl is None:
            continue
        box = _contents_box(s, pl)
        captions = _qr_captions(pl)
        for ln in pl.lines:
            if not ln.text:
                continue
            if p == s.start_page and ln.y0 < s.start_y - 1e-6:
                continue
            if p == s.end_page and ln.y0 >= s.end_y - 1e-6:
                continue
            if pl.method == "text" and not ln.featured:
                continue
            bp = book_part(ln) if book_parts else None
            if bp is not None:
                letter, name = bp
                y = _cut_above(pl, ln) if [a for a in pl.above(ln.y0) if a.y1 - a.y0 > 0.004] else 0.0
                named = hd.match_heading(name)
                new = SubSection(p, y, named.heading.kind if named else SubKind.THEORY,
                                 f"Part {letter}: {name.title()}", Certainty.SURE,
                                 f"{BOOK_PART_WHY} '{ln.text.strip()}' on page {p}", f"Part {letter}")
                if not inside_part(hits, new):
                    hits.append(new)
                continue
            m = hd.match_heading(ln.text)
            if m is None:
                continue
            h = m.heading
            if any(ln is c for c in captions):
                continue            # "Missing Value Questions", the second line beside a QR code
            if h.kind == SubKind.REVISION and h.short == "Revision" and _theory_goes_on(examples, p, ln.y0):
                continue            # a box "Points to Remember" in the middle of the theory
            if ln.y0 < box:
                continue            # a line of the topics list on the chapter's opening page
            if len({k for q, y, k in topics if (q, y) > (p, ln.y0)}) >= 2:
                inside.add(h.title)
                continue            # numbered topics go on after it: a short exercise inside the theory
            if h.short == "Competency-Based":
                banner = (p, ln.y1)
            elif (h.short == "Case-Based" and hits and hits[-1].short == "Competency-Based"
                    and p == banner[0] and ln.y0 - banner[1] < UNDER_BANNER):
                continue            # "Case based MCQs" straight under it: the first kind of question in it
            if hd.answers_of(ln.text) is not None:
                answers_on, answers_to = p, hd.compact(ln.text)
            elif p == answers_on and (h.kind in _OBJECTIVE_LIKE or _letters(ln.text) in answers_to):
                continue            # "Assertion Reason Questions" / "Self Assessment Test 4.2" under it: their answers
            if (h.kind in _OBJECTIVE_LIKE and hits and hits[-1].kind not in _OBJECTIVE_LIKE
                    and any(x.kind in _OBJECTIVE_LIKE for x in hits) and _answer_key_below(pl, ln)):
                h = next(x for x in hd.HEADINGS if x.title == "Answers")
            top = _under_questions(pl, ln)
            body_above = [a for a in pl.above(top.y0) if a.y1 - a.y0 > 0.004]
            y = _in_white(pl, top, _cut_above(pl, top)) if body_above else 0.0
            sure = m.sure
            why = f"heading '{m.text}' on page {p}"
            lost = pl.method == "ocr" and not body_above and top.y0 > TOP_CUT and p > s.start_page
            if lost:            # so far down a page, and no line told apart above it: two columns, a box, a dirty scan
                near = [(a + b) / 2 for a, b in pl.gaps if a >= HEADER_ZONE and top.y0 - 0.06 < (a + b) / 2 <= top.y0]
                y = round(near[-1], 4) if near else 0.0
                why += "; what is above it on the page could not be told apart" + (
                    CHECK_CUT if near else ", so the whole page goes to this part")
            if h is not m.heading:
                why = f"the answers start at '{m.text}' on page {p}"
            elif not sure:
                why = f"heading read as '{m.text}' on page {p}; check that a new part '{h.title}' starts here"
            new = SubSection(p, y, h.kind, h.title, Certainty.SURE if sure and not lost else Certainty.CHECK, why, h.short,
                             printed=m.text if h is m.heading else "")
            if not inside_part(hits, new):
                hits.append(new)
    return [h for i, h in enumerate(hits) if not stray_answers(hits, i)], inside


def _with_lead(s: Section, hits: list[SubSection]) -> list[SubSection]:
    """The parts with the chapter's opening part before them."""
    if not hits:
        return []
    first = hits[0]
    if first.start_page == s.start_page:
        if len(hits) == 1:
            return []                       # "Project Work" at the top of Project Work: the whole chapter, no part of it
        first.start_y = s.start_y           # the chapter's title goes with its first part
    else:
        hits.insert(0, SubSection(s.start_page, s.start_y, SubKind.THEORY, "Theory", Certainty.SURE,
                                  LEAD_WHY, "Theory"))
    return hits


# ------------------------------------------------------------ unlike the rest of the book

OTHERS = 4          # chapters with parts, this one counted, before the book has a pattern
WITH_PARTS = 3      # a chapter of fewer parts says nothing about the pattern


def _kind(x: SubSection) -> str:
    return x.group or x.short                # (partnames.key_of says the same of a guess; the finder must not need the export)


def ask_unlike(sections: list[Section], only: set[int] | None = None) -> None:
    """Ask about a part that does not fit the book's own pattern, where it was said to be sure (his "Fix +
    pattern check", 1 Jan 2027). Its chapters are made alike, so the odd one out is where the finder is most
    often wrong: a kind that is in its chapter already, one that stands out of the usual order, one that no
    other chapter has. Nothing is moved, renamed or taken away: he decides. only: parts on these pages.

    What most chapters have and one lacks is said by the parts check (ui.workparts.unlike)."""
    chapters = [s for s in sections if s.kind == SectionKind.CHAPTER and s.included and not s.back
                and not any(is_book_part(x) for x in s.subsections)]
    alike = [s for s in chapters if s.number and len(s.subsections) >= WITH_PARTS]
    rows = {id(s): list(dict.fromkeys(_kind(x) for x in s.subsections)) for s in alike}
    for s in chapters:
        odd: dict[int, str] = {}
        first: dict[str, SubSection] = {}
        for i, x in enumerate(s.subsections):
            was = first.setdefault(_kind(x), x)
            if was is not x:
                odd[i] = f"this chapter has '{was.title}' already, on page {was.start_page}"
        others = [rows[id(o)] for o in alike if o is not s]
        if id(s) in rows and len(others) >= OTHERS - 1:
            for i, x in enumerate(s.subsections):
                if i not in odd and not any(_kind(x) in o for o in others):
                    odd[i] = f"no other chapter has '{x.title}'"
            odd.update(_out_of_order(s, others, odd))
        for i, why in odd.items():
            x = s.subsections[i]
            if x.certainty == Certainty.SURE and not x.by_hand and (only is None or x.start_page in only):
                x.certainty = Certainty.CHECK
                x.why = "; ".join(w for w in (x.why, f"{why}; check that a new part '{x.title}' starts here") if w)


def _out_of_order(s: Section, others: list[list[str]], known: dict[int, str]) -> dict[int, str]:
    """The fewest parts that explain why this chapter's order is not the book's: one part too early is one
    question, not one for each part it stands before."""
    at = {i: _kind(x) for i, x in enumerate(s.subsections) if i not in known}
    def comes_first(a: str, b: str) -> bool:
        ab = sum(a in o and b in o and o.index(a) < o.index(b) for o in others)
        ba = sum(a in o and b in o and o.index(b) < o.index(a) for o in others)
        return ab >= OTHERS - 1 and ab >= 2 * max(1, ba)
    wrong = {(i, j) for i in at for j in at if i < j and comes_first(at[j], at[i])}
    out: dict[int, str] = {}
    while wrong:
        n = {i: sum(i in w for w in wrong) for i in at}
        i = max(at, key=lambda k: (n[k], k))
        j = next(b if a == i else a for a, b in sorted(wrong) if i in (a, b))
        early, late = sorted((i, j))
        out[i] = f"in the other chapters '{s.subsections[late].title}' comes before '{s.subsections[early].title}'"
        wrong = {w for w in wrong if i not in w}
    return out
