"""The chapter finder: one PDF in, a BookPlan (sections that tile the book) out.

    from splitplus.engine import analyze
    plan = analyze(r"C:\\books\\question_bank.pdf", progress=lambda f, msg: ..., cancel=event)

Plain Python, no Qt. Run it on a worker thread, never the UI thread: it
waits on Windows OCR, which must not block a Qt UI thread. Cancelling
(cancel.set(), or a callable that returns True) is a normal outcome: the
plan comes back with cancelled=True and no sections, never an exception.
Scans whose pages are slow to render (JPEG 2000) are read by a small pool
of worker processes; the caller's script is shielded from being re-run by
Windows "spawn". Where none can be started the book is read with threads; a page that
ends its worker stays unread and is named (BookPlan.unread). In a frozen
(installed) app processes stay off (threads only, slower on such scans)
until it calls multiprocessing.freeze_support() and sets
pages.ALLOW_PROCESSES = True.

Divider pages (Part A, Unit 6, Sample Papers, Examination Corner) open the
first chapter / paper after them; contents or syllabus pages bound in later
stay inside the section before them; back sections (Case Based MCQs,
Project Work, Mind Maps) are chapters.

The book is opened read-only and never written.

How it decides, cheapest reliable evidence first:
  1. Read the text layer of every page (fast). Picture-only pages are read
     by Windows OCR: top strip + bottom band per page, whole pages where a
     contents list may be.
  2. If the PDF's bookmarks pass a trust check (not one per page, in order,
     real titles), they are the plan, cross-checked against the headings.
  3. Otherwise every source adds clues to pages: headings, the contents list
     mapped through printed page numbers, running-header changes, printed
     numbering restarts. Pages whose clues agree become starts (SURE); a
     start resting on one weak source is CHECK, with a plain-English why.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable

import pymupdf

from ..fingerprint import fingerprint
from ..log import get_logger
from ..models import BookMode, BookPlan, Certainty, Section, SectionKind
from . import evidence as ev
from .pages import PageReader, body_size, page_ink
from .parts import assign as assign_parts
from . import polish as tidy
from . import ranges as fit
from .plan import (answers_starts, bookmark_starts, build_sections, choose_starts, settle_starts,
                   unit_end_starts,
                   suggestions)

log = get_logger(__name__)

__all__ = ["analyze"]

Progress = Callable[[float, str], None]


def _cancel_fn(cancel: Any) -> Callable[[], bool]:
    if cancel is None:
        return lambda: False
    if isinstance(cancel, threading.Event) or hasattr(cancel, "is_set"):
        return cancel.is_set
    if callable(cancel):
        return lambda: bool(cancel())
    return lambda: False


def _progress_fn(progress: Progress | None) -> Progress:
    if progress is None:
        return lambda f, m: None

    def report(f: float, m: str) -> None:
        try:
            progress(max(0.0, min(1.0, f)), m)
        except Exception:  # a broken progress callback must not stop the analysis
            log.warning("progress callback failed", exc_info=True)
    return report


def analyze(pdf_path: str | Path, mode_hint: str | None = None, progress: Progress | None = None,
            cancel: Any = None) -> BookPlan:
    """Find the chapters / papers / marking schemes of one PDF.

    mode_hint: "textbook", "sample_paper" or None (decide from the book).
    """
    t0 = time.perf_counter()
    pdf_path = Path(pdf_path)
    cancelled = _cancel_fn(cancel)
    report = _progress_fn(progress)
    if isinstance(mode_hint, BookMode):
        mode_hint = mode_hint.value
    fp = fingerprint(pdf_path)
    doc = pymupdf.open(str(pdf_path))
    try:
        plan = BookPlan(pdf_path=str(pdf_path), fingerprint=fp, page_count=doc.page_count)
        if mode_hint == BookMode.SAMPLE_PAPERS.value:
            plan.mode = BookMode.SAMPLE_PAPERS
        _run(doc, plan, mode_hint, report, cancelled)
    finally:
        doc.close()
    secs = time.perf_counter() - t0
    log.info("analysis done", extra={"book": pdf_path.name, "pages": plan.page_count,
                                      "sections": len(plan.sections), "seconds": round(secs, 1),
                                      "cancelled": plan.cancelled,
                                      "check": len(plan.needs_you())})
    return plan


def _cancelled(plan: BookPlan, report: Progress) -> BookPlan:
    plan.cancelled = True
    plan.sections = []
    plan.notes.append("Cancelled before the plan was ready.")
    report(1.0, "Cancelled")
    return plan


UNREAD_RUN = 5          # pictures in a row that were not read: a whole chapter may begin and end in them
UNREAD_SHARE = 0.2      # ... or this share of the book's pages, wherever they are


def _not_looked_at(book: ev.Book, pictures: list[int], starts: list) -> list[int]:
    """Text recognition does not work on this PC: the picture pages where a chapter may have been
    missed, or [] when nothing hangs on them. A book of text with a picture for its cover, or a
    full-page drawing in a chapter, has lost nothing, and he is not bothered with it."""
    lost = [no for no in pictures if book.page(no).src != "ocr"]
    if len(lost) >= UNREAD_SHARE * book.n:
        return lost
    if not starts:
        return [no for no in lost if no > 1]
    first = {s.page for s in starts}
    known = sorted((s.page, s.number) for s in starts if isinstance(getattr(s, "number", None), int))
    # chapters 1, 3, 4 found: chapter 2 may open on a picture between 1 and 3
    skipped = [(a, b) for (a, n), (b, m) in zip(known, known[1:]) if m > n + 1]
    out: list[int] = []
    run: list[int] = []
    for no in lost + [0]:
        if run and no != run[-1] + 1:
            # a long run; or, the cover apart (chapter 1 may have taken it in), one a chapter was put
            # on, or straight before a chapter (its opening page may be a picture); or one where the
            # numbers of the chapters found leave one out
            if len(run) >= UNREAD_RUN or (first - {1}) & set(run) or run[-1] > 1 and run[-1] + 1 in first \
                    or any(a < no_ < b for a, b in skipped for no_ in run):
                out += run
            run = []
        run.append(no)
    return out


def _say_unread(plan: BookPlan, sections: list[Section], lost: list[int], reason: str) -> None:
    """Put what was not read, and what helps, into the plan: Windows' own words say which part of
    Windows is missing and how to add it (27 Dec 2026: a scanned book only said that no chapter
    starts were found, and the cure was in the notes nobody sees)."""
    plan.unread_why = reason
    whole = [s for s in sections if s.source == "none"]      # nothing was found: the book is one section
    for s in whole:
        n = len(plan.unread)
        s.why = (f"{n} of the {plan.page_count} pages {'is a picture' if n == 1 else 'are pictures'} that could not "
                 f"be read, so the chapters could not be found and the book is kept whole. {reason}")
    if not whole:
        tidy.doubt_near_unread([s for s in sections if s.start_page > 1], lost)


def _run(doc: pymupdf.Document, plan: BookPlan, mode_hint: str | None, report: Progress,
         cancelled: Callable[[], bool]) -> None:
    n = doc.page_count
    if n == 0:
        plan.notes.append("The PDF has no pages.")
        return
    reader = PageReader(doc, report, cancelled)
    t = time.perf_counter()
    reader.read_text_layer()
    t_text = time.perf_counter() - t
    if cancelled():
        _cancelled(plan, report)
        return
    pictures = [p.no for p in reader.pages if p.picture and not p.blank]
    leaves, why_not = ev.bookmark_entries(doc)
    front_span = min(30, max(12, n // 12))

    # Character of the book, for logs and the plan's notes
    text_pages = sum(1 for p in reader.pages if p.src == "text")
    character = ("picture-only scan" if text_pages < 0.2 * n else
                 "text layer" if not pictures else f"text layer, {len(pictures)} picture-only pages")
    plan.notes.append(f"Book: {n} pages, {character}.")
    if reader.watermark:
        plan.notes.append(f"Its text layer is only a watermark repeated on every page ('{reader.watermark}'); "
                          "the pages are read as a scan.")
    if leaves:
        plan.notes.append(f"Bookmarks: {len(leaves)} usable entries.")
    elif why_not and why_not != "no bookmarks":
        plan.notes.append(f"Bookmarks: {why_not}.")

    if pictures and not (leaves and len(leaves) >= 3):
        whole = {no for no in pictures if no <= min(12, front_span)}
        reader.ocr(pictures, whole, (0.25, 0.85), "Reading scanned pages")
        if cancelled():
            _cancelled(plan, report)
            return
        if not reader.ocr_ok:
            plan.notes.append(f"Picture-only pages could not be read: {reader.ocr_error}")
    book = ev.Book(reader.pages, body_size(reader.pages, "text"), body_size(reader.pages, "ocr"))
    book.front_span = front_span
    # (a page a worker process ended on is not drawn here: 1.0 = it is not called blank)
    book.ink_fn = lambda no: 1.0 if no in reader.crashed else page_ink(doc[no - 1])
    book.peek = None if leaves and len(leaves) >= 3 else reader.peek

    if pictures and reader.ocr_ok and not leaves:
        # pages that may hold a contents list are read whole
        cands = [no for no in ev.find_contents_candidates(book, front_span)
                 if book.page(no).picture and not book.page(no).full and not book.page(no).blank]
        if cands:
            reader.ocr(cands, set(cands), (0.85, 0.93), "Reading the contents pages")
            if cancelled():
                _cancelled(plan, report)
                return
            book.body_ocr = body_size(reader.pages, "ocr")

    report(0.94, "Finding chapters")
    ev.gather(book, mode_hint)
    if cancelled():
        _cancelled(plan, report)
        return

    used_bookmarks = bool(leaves and len(leaves) >= 3)
    if used_bookmarks:
        starts = bookmark_starts(book, leaves, mode_hint)
        agree = sum(1 for s in starts if any(c.source == "heading" for c in s.clues))
        plan.notes.append(f"Plan from bookmarks; {agree} of {len(starts)} confirmed by a heading on the page.")
    else:
        starts = choose_starts(book, mode_hint)
    starts = answers_starts(book, starts, mode_hint)
    starts = unit_end_starts(book, starts)
    starts = settle_starts(book, starts)
    starts = tidy.drop_inside_numbered(book, starts)
    if not used_bookmarks:
        starts = fit.drop_repeats(starts)
    fit.doubt_lengths(book, starts)
    sections, mode = build_sections(book, starts, mode_hint)
    tidy.polish(book, sections)
    plan.unread = sorted(reader.unread)
    lost = [] if reader.ocr_ok else _not_looked_at(book, pictures, starts)
    if lost:
        plan.unread = sorted({no for no in pictures if book.page(no).src != "ocr"} | reader.unread)
        _say_unread(plan, sections, sorted({*lost, *reader.unread}), reader.ocr_error)
    elif plan.unread:
        plan.notes.append(f"Pages that could not be read: {', '.join(map(str, plan.unread))}.")
        if not used_bookmarks:      # the bookmarks say where chapters begin, whatever is on that page
            tidy.doubt_near_unread(sections, plan.unread)
    try:
        toc = doc.get_toc()
    except Exception:
        toc = []
    part_source = assign_parts(sections, book, toc, bool(leaves and len(leaves) >= 3))
    if part_source:
        names = list(dict.fromkeys(s.part for s in sections if s.part))
        plan.notes.append(f"Parts ({part_source}): " + "; ".join(names))
    plan.sections = sections
    plan.listed = fit.listed_chapters(book)
    plan.mismatch = fit.check_plan(sections, plan.listed)
    start_pages = {s.page for s in starts}
    plan.suggestions = [g for g in suggestions(book, starts, leaves, used_bookmarks, mode_hint)
                        if not tidy.inside_numbered(book, g.page, start_pages)]
    if not used_bookmarks:      # the bookmarks say what the chapters are, whatever the contents page lists
        plan.suggestions += fit.ask_missing(book, sections, plan.listed, plan.suggestions)
    fit.doubt_long_front(sections)
    if plan.suggestions:
        plan.notes.append(f"Suggestions: {len(plan.suggestions)} contents entries / bookmarks with no start.")
    plan.mode = mode if mode_hint is None else (BookMode.SAMPLE_PAPERS if mode_hint == "sample_paper"
                                                else BookMode.TEXTBOOK if mode == BookMode.TEXTBOOK else mode)
    plan.notes.extend(book.notes)
    if reader.ocr_pages:
        plan.notes.append(f"Windows OCR read {reader.ocr_pages} pages in {reader.ocr_seconds:.0f} s.")
    problems = plan.check()
    if problems:  # never expected; logged loudly so a test or the log shows it
        log.error("plan does not tile the book", extra={"problems": problems})
        plan.notes.extend(problems)
    log.info("plan made", extra={"pages": n, "character": character, "text_s": round(t_text, 1),
                                  "ocr_pages": reader.ocr_pages, "ocr_s": round(reader.ocr_seconds, 1),
                                  "bookmarks": len(leaves), "contents_pages": sorted(book.contents_pages),
                                  "starts": [s.page for s in starts]})
    report(1.0, "Plan ready")
