"""inspect_book: measure every page of a PDF in worker processes, then decide.

Runs off the screen's thread (the caller starts it in a thread or a job
runner). Cancelling is a normal outcome: the report comes back with
`cancelled=True` and only the pages measured so far.

Speed: one cheap gray render per page (150 dpi; decoding the scan is most of
the cost), OpenCV held to ONE thread per worker so workers do not fight
(the 1.5.3 slowness), and a third of the logical CPUs as workers (at most
6). Measured: 327-page picture-only scan in ~10 s, 540-page text-layer
book in ~17 s.
"""
from __future__ import annotations

import os
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import asdict, dataclass, field
from multiprocessing import get_context
from pathlib import Path
from typing import Any, Callable

from ..log import get_logger
from ..models import FixKind, PageFix
from ..workerguard import exit_with_parent, stop_workers
from . import decide
from .page import PageMetrics, analyse_pdf_page, render_gray
from .page import ocr_available as page_ocr_available

log = get_logger(__name__)

OrientationHint = Callable[[Any], "tuple[int, float] | None"]
_CHUNK = 6                   # pages per task: small, so cancel is quick
_IN_PROCESS_MAX_PAGES = 12   # tiny files are faster without starting workers


@dataclass
class NeedsYou:
    page: int
    why: str            # one plain-English line for the "Needs you" panel
    suggested: PageFix | None = None   # our best guess, NOT applied; one click to accept


@dataclass
class RescanItem:
    """One line of the per-book rescan list."""
    page: int           # PDF page (for missing pages: the PDF page they belong after)
    printed: str        # the printed page number(s) concerned, "" if unknown
    problem: str        # plain words: "Printed pages 45-46 are missing", "Text cut off at the left edge"
    # what he can do about it in the app (2.10): "order" (put the pages in `order`),
    # "copy" (leave out `pages[1]`, a second copy of `pages[0]`), "missing" (insert his
    # rescan `after` / `before` a page), "scan" (replace the page with his rescan)
    kind: str = "scan"
    pages: tuple = ()
    order: tuple = ()
    after: int = 0
    before: int = 0


@dataclass
class QualityReport:
    pdf_path: str
    page_count: int
    pages: list[PageMetrics] = field(default_factory=list)   # in page order
    fixes: list[PageFix] = field(default_factory=list)
    needs_you: list[NeedsYou] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    cancelled: bool = False
    seconds: float = 0.0
    workers: int = 0
    locked: bool = False            # password-protected: nothing was checked
    # scan audit
    rescan: list[RescanItem] = field(default_factory=list)
    page_labels: list[str] = field(default_factory=list)   # printed number per PDF page ("" = unknown)

    def label_of(self, page: int) -> str:
        """Printed page number of PDF page `page` (1-based), "" if unknown."""
        return self.page_labels[page - 1] if 0 < page <= len(self.page_labels) else ""

    def pdf_page_of(self, printed: str) -> int | None:
        """PDF page carrying printed number `printed` ("68", "xii", "15.30");
        None if unknown or printed on more than one page."""
        hits = [i + 1 for i, lab in enumerate(self.page_labels) if lab and lab.lower() == str(printed).strip().lower()]
        return hits[0] if len(hits) == 1 else None

    def fixes_by_kind(self) -> dict[str, int]:
        out: dict[str, int] = {k.value: 0 for k in FixKind}
        for f in self.fixes:
            out[f.kind.value] += 1
        return out

    def fix_for(self, page: int, kind: FixKind) -> PageFix | None:
        return next((f for f in self.fixes if f.page == page and f.kind == kind), None)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["fixes"] = [{**asdict(f), "kind": f.kind.value} for f in self.fixes]
        d["needs_you"] = [{"page": n.page, "why": n.why,
                           "suggested": ({**asdict(n.suggested), "kind": n.suggested.kind.value}
                                         if n.suggested else None)} for n in self.needs_you]
        return d


def default_workers() -> int:
    """A third of the logical CPUs, at most 6.

    Measured 6 Dec 2026 (a 327-page picture-only question bank, Core Ultra 7 155H,
    other jobs running): 1 worker 52 s, 2 26 s, 4 13 s, 6 10 s, 8 9 s,
    11 7 s. Past 6 the gain is small, and this pass runs in the background
    while he works on the plan, so it leaves the rest of the machine free.
    """
    n = os.cpu_count() or 2
    return max(1, min(6, n // 3))


def _is_cancelled(cancel) -> bool:
    if cancel is None:
        return False
    if hasattr(cancel, "is_set"):
        return bool(cancel.is_set())
    return bool(cancel())


# ------------------------------------------------------------ worker side

_doc = None
_flags = {"audit": False, "ocr": False}


def _init_worker(path: str, audit: bool = False, use_ocr: bool = False) -> None:
    exit_with_parent()      # a killed or crashed app must not leave this worker behind
    import cv2
    import pymupdf

    cv2.setNumThreads(1)
    try:
        pymupdf.TOOLS.mupdf_display_errors(False)
    except Exception:  # noqa: BLE001
        pass
    global _doc
    _doc = pymupdf.open(path)
    _flags["audit"], _flags["ocr"] = bool(audit), bool(use_ocr)


def _work(indices: list[int]) -> list[PageMetrics]:
    return [analyse_pdf_page(_doc, i, audit=_flags["audit"], use_ocr=_flags["ocr"]) for i in indices]


def _retry_isolated(path: str, pages: list[int], audit: bool, use_ocr: bool, cancel) -> dict[int, PageMetrics]:
    """Re-check pages whose worker process died, ONE page per task in a fresh
    worker, never in the app's own process: a page that crashes MuPDF
    natively would take the app down with it. A page that kills its worker
    again is marked unreadable. Returns {page_no: metrics}."""
    from concurrent.futures.process import BrokenProcessPool

    out: dict[int, PageMetrics] = {}
    todo = list(pages)
    while todo and not _is_cancelled(cancel):
        try:
            ex = ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn"),
                                     initializer=_init_worker, initargs=(path, audit, use_ocr))
        except Exception:  # noqa: BLE001 - no helper process at all: give up on these pages
            log.exception("could not start a helper to re-check pages")
            break
        finished = False
        try:
            while todo and not _is_cancelled(cancel):
                i = todo[0]
                try:
                    for m in ex.submit(_work, [i]).result():
                        out[m.page] = m
                    todo.pop(0)
                except BrokenProcessPool:
                    log.error("page crashed its checker twice", extra={"page": i + 1})
                    out[i + 1] = PageMetrics(page=i + 1, error="The page could not be read (it stopped the page checker).")
                    todo.pop(0)
                    break           # this helper is dead; start a fresh one
                except Exception as exc:  # noqa: BLE001
                    out[i + 1] = PageMetrics(page=i + 1, error=f"{type(exc).__name__}: {exc}"[:300])
                    todo.pop(0)
            finished = True
        finally:
            if not finished:            # an error is leaving this helper mid-page
                stop_workers(ex)
            ex.shutdown(wait=True, cancel_futures=True)
    for i in todo:
        if i + 1 not in out and not _is_cancelled(cancel):
            out[i + 1] = PageMetrics(page=i + 1, error="The page could not be re-checked.")
    return out


# ------------------------------------------------------------ main side

def inspect_book(pdf_path, progress: Callable[[int, int], None] | None = None,
                 cancel=None, workers: int | None = None,
                 orientation_hint: OrientationHint | None = None,
                 audit: bool = True, ocr: bool | None = None) -> QualityReport:
    """Check every page of `pdf_path` and decide what to fix.

    progress(done, total) is called as pages finish (from this thread).
    cancel: a threading.Event or a no-argument callable returning True to stop.
    workers: processes to use (default: default_workers()); 1 = in this process.
    orientation_hint(gray_page) -> (clockwise_degrees, confidence 0-1) or None:
        optional second opinion (e.g. OCR) asked ONLY about pages whose
        turning is in doubt or about to be changed. Runs in this process.
    audit: also run the scan audit (printed page numbers -> missing /
        duplicate / wrong-order pages; bad-scan flags; the rescan list).
    ocr: allow Windows OCR (page numbers, reading a lone mark); None = when
        available on this PC. Never call this from the UI thread.
    """
    import pymupdf

    t0 = time.perf_counter()
    path = str(Path(pdf_path))
    doc = pymupdf.open(path)
    n = len(doc)
    if doc.needs_pass:
        doc.close()
        report = QualityReport(pdf_path=path, page_count=n, locked=True)
        report.notes.append("This PDF is password-protected; open it without a password first "
                            "(for example, save an unlocked copy) and add that copy.")
        report.seconds = round(time.perf_counter() - t0, 2)
        log.info("quality pass skipped: password", extra={"book": Path(path).name})
        return report
    use_ocr = page_ocr_available() if ocr is None else bool(ocr and page_ocr_available())
    w = default_workers() if workers is None else max(1, int(workers))
    if n <= _IN_PROCESS_MAX_PAGES:
        w = 1
    report = QualityReport(pdf_path=path, page_count=n, workers=w)
    results: dict[int, PageMetrics] = {}

    def tick():
        if progress:
            try:
                progress(len(results), n)
            except Exception:  # noqa: BLE001 - a screen callback must not kill the job
                log.exception("progress callback failed")

    def run_here(indices) -> None:
        import cv2

        old = cv2.getNumThreads()
        cv2.setNumThreads(1)
        try:
            for i in indices:
                if _is_cancelled(cancel):
                    report.cancelled = True
                    return
                results[i + 1] = analyse_pdf_page(doc, i, audit=audit, use_ocr=use_ocr)
                tick()
        finally:
            cv2.setNumThreads(old)

    def pool_pass(chunks) -> list[int] | None:
        """Run chunks in `w` worker processes. Returns the pages (0-based) not
        checked because a worker died, in the order they were handed out, or
        None when no workers could be started at all."""
        from concurrent.futures.process import BrokenProcessPool

        failed: set[int] = set()
        broken = False
        try:
            ex = ProcessPoolExecutor(max_workers=w, mp_context=get_context("spawn"),
                                     initializer=_init_worker, initargs=(path, audit, use_ocr))
        except Exception:  # noqa: BLE001 - no workers available
            log.exception("could not start page-check workers")
            return None
        finished = False
        try:
            pending = {ex.submit(_work, c): c for c in chunks}
            while pending and not broken:
                if _is_cancelled(cancel):
                    report.cancelled = True
                    break
                done, _ = wait(set(pending), timeout=0.2, return_when=FIRST_COMPLETED)
                for f in done:
                    chunk = pending.pop(f)
                    try:
                        for m in f.result():
                            results[m.page] = m
                    except BrokenProcessPool:
                        broken = True       # a worker died: every page still out is lost
                    except Exception:  # noqa: BLE001 - this chunk could not come back
                        log.exception("page-check task failed", extra={"pages": [i + 1 for i in chunk]})
                        failed.update(chunk)
                tick()
            finished = True
        finally:
            if report.cancelled or not finished:   # abandoned: stop pages nobody will use
                stop_workers(ex)
            ex.shutdown(wait=not report.cancelled, cancel_futures=True)
        order = [i for c in chunks for i in c]
        if broken:
            failed.update(i for i in order if i + 1 not in results)
            log.error("a page-check worker died", extra={"pages_to_recheck": len(failed)})
        return [i for i in order if i in failed]

    if w == 1:
        run_here(range(n))
    else:
        chunks = [list(range(s, min(n, s + _CHUNK))) for s in range(0, n, _CHUNK)]
        todo = pool_pass(chunks)
        if todo is None:
            # no worker could even start (not a crash): check here, slower
            log.info("checking pages in this process")
            run_here(range(n))
        # A dead worker takes every page still out with it, so most of these
        # pages are fine. Re-check them in fresh workers, one page per task and
        # still in parallel. When a pool dies again, the pages that were being
        # read are the first ones still unchecked (tasks start in order), so
        # only those few are pinned down alone, each in its own helper and
        # never in the app's own process; the rest go round again in parallel.
        # (Before: one bad page sent nearly the whole book through the one-at-
        # a-time helper: 354 pages took 249 s instead of 41 s.)
        while todo and not report.cancelled:
            again = pool_pass([[i] for i in todo])
            if again is None:
                again = list(todo)
            if not again or report.cancelled:
                break
            suspects, todo = again[:w + 1], again[w + 1:]
            results.update(_retry_isolated(path, suspects, audit, use_ocr, cancel))
            tick()

    report.pages = [results[p] for p in sorted(results)]
    if report.cancelled:
        report.notes.append(f"Stopped after {len(results)} of {n} pages.")

    def hint_for(page_no: int):
        if orientation_hint is None:
            return None
        try:
            return orientation_hint(render_gray(doc, page_no - 1))
        except Exception:  # noqa: BLE001 - the second opinion is optional
            log.exception("orientation hint failed", extra={"page": page_no})
            return None

    decide.decide(report, hint_for if orientation_hint else None)
    if audit and not report.cancelled:
        from . import audit as A

        try:
            A.audit_report(report, used_ocr=use_ocr)
        except Exception:  # noqa: BLE001 - the audit is extra; the quality result stands
            log.exception("scan audit failed", extra={"book": Path(path).name})
            report.notes.append("The page-number and scan check could not finish for this book.")
    for m in report.pages:
        m.__dict__.pop("_sig", None)      # small pictures: only the audit needs them
        m.__dict__.pop("_words", None)
    report.seconds = round(time.perf_counter() - t0, 2)
    log.info("quality pass", extra={"book": Path(path).name, "pages": n, "seconds": report.seconds,
                                    "workers": w, "cancelled": report.cancelled,
                                    "fixes": report.fixes_by_kind(), "needs_you": len(report.needs_you)})
    doc.close()
    return report
