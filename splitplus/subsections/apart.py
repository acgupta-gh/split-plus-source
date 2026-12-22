"""The part search in a process of its own, so the window stays quick (19 Dec 2026).

Run as threads inside the app, the search's 8 page readers and the window take turns on one
Python lock: on a 638-page book a click waited up to 3.6 s and progress froze the window for
up to a minute. In a helper process they share nothing, and a page that crashes the PDF
library natively takes the helper with it, not the app.

The helper shares the page reading among a few more (reading_helpers): on that book the
parts took 105 s with threads and well under half of it this way, with the same answer.
"""
from __future__ import annotations

import copy
import os
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures import TimeoutError as NotYet
from multiprocessing import get_context

from ..engine import pages as engine_pages
from ..log import get_logger
from ..models import BookPlan
from ..workerguard import exit_with_parent, stop_workers
from .finder import CANCEL_NOTE, find_subsections, scan_subsections, unread

log = get_logger(__name__)
SMALL = 40            # up to this many pages: quicker here than starting a helper


def reading_helpers(cpus: int | None = None) -> int:
    """How many processes read the pages: 4 on a big PC, none of them on a small one (the page
    checks run at the same time on a third of the processors; all run below the window)."""
    return min(4, (cpus or os.cpu_count() or 2) // 4)


def _work(path: str, plan: BookPlan, known: dict | None = None) -> tuple[BookPlan, dict]:
    scan = scan_subsections(path, plan, helpers=reading_helpers(), known=known)
    return scan.plan, ({} if known is None else scan.read)


def find_subsections_apart(pdf_path, plan: BookPlan, progress: Callable[[float, str], None] | None = None,
                           cancel: Callable[[], bool] | None = None, known: dict | None = None) -> BookPlan:
    """find_subsections in a helper process. Same answer; an error in it is raised here.
    With few pages left to read (known holds the others) it is quicker here."""
    if not engine_pages.ALLOW_PROCESSES or plan.page_count <= SMALL or (known and unread(plan, known) <= SMALL):
        return find_subsections(pdf_path, plan, progress, cancel, known)

    def answer(got: tuple[BookPlan, dict]) -> BookPlan:
        if known is not None:
            known.update(got[1])
        return got[0]
    finished = False
    ex = ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn"), initializer=exit_with_parent)
    try:
        fut = ex.submit(_work, str(pdf_path), plan, known)
        while True:
            try:
                found = answer(fut.result(timeout=0.25))
                finished = True
                return found
            except NotYet:
                if fut.done():          # finished just now, or the search itself raised a time-out error
                    found = answer(fut.result())
                    finished = True
                    return found
                if cancel and cancel():
                    out = copy.deepcopy(plan)
                    out.notes.append(CANCEL_NOTE)
                    log.info("subsections cancelled")
                    return out
    finally:
        if not finished:                # cancelled or failed: do not read pages nobody will use
            stop_workers(ex)
        ex.shutdown(wait=True, cancel_futures=True)
