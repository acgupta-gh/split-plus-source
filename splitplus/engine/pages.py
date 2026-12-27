"""Read every page into one shape (rows of text with size and position).

Text-layer pages give all their rows from PyMuPDF. Picture-only pages are
read by Windows OCR: the top strip (headings, running headers) and a bottom
band (printed page numbers) are cut from the page, stacked into ONE image
and read in one call, in a pool of worker threads while the main thread
renders the next pages. Pages that may hold a contents list are read whole.

Measured on his picture-only scans (Dec 2026): a 150-dpi strip renders in
~0.02 s and OCR of the stacked strips is ~15 ms per page with 8 threads, so
a 600-page scan is read in well under a minute.
"""
from __future__ import annotations

import re
import statistics
import sys
import time
import contextlib
import multiprocessing
import os
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, ThreadPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pymupdf

from ..log import get_logger
from ..pagecopy import system_fault
from ..workerguard import exit_with_parent, stop_workers
from .text import dense, letters, readable

log = get_logger(__name__)

TOP = 0.36            # the part of a page searched for headings
BOTTOM = 0.10         # bottom band read for printed page numbers / running footers
OCR_DPI = 150
TEXT_MIN = 50         # fewer characters than this = picture-only page
OCR_THREADS = 8
PROCESS_MIN = 60      # this many picture pages or more, and slow to render: worker processes
SLOW_RENDER = 0.07    # seconds per page (two strips) that counts as slow to render
TASK_PAGES = 6        # pages handed to a worker process at a time
STOP_LOOK = 0.2       # seconds between two looks at Stop while the worker processes read
# A watermark-only text layer (the same few words stamped on every page of a scan)
WATERMARK_SHARE = 0.5     # a line on at least this share of the text pages is repeated
WATERMARK_LETTERS = 120   # the repeated lines together are at most this many letters (a short stamp)
WATERMARK_REST = 25       # a page with fewer letters than this besides them carries no text of its own
WATERMARK_PAGES = 0.6     # ...and at least this share of the text pages are like that
# Worker processes are off in a frozen (installed) app until its entry point
# calls multiprocessing.freeze_support() first thing and sets this to True;
# without that, a spawned child would start a second copy of the app.
ALLOW_PROCESSES = (not getattr(sys, "frozen", False)
                   or os.environ.get("SPLITPLUS_FREEZE_SUPPORT") == "1")   # set by installer/entry.py


@dataclass
class Row:
    text: str
    readable: str
    dense: str
    size: float           # font size (text layer, points) or letter height (OCR, px)
    y: float              # top of the row, fraction of the page height
    x0: float             # fractions of the page width
    x1: float
    pieces: tuple[str, ...] = ()   # the separate lines/words that share the row, left to right


@dataclass
class Page:
    no: int                       # 1-based
    src: str = "none"             # text / ocr / none
    rows: list[Row] = field(default_factory=list)
    full: bool = False            # rows cover the whole page (not just strips)
    landscape: bool = False
    picture: bool = False         # no usable text layer
    blank: bool = False           # nothing on it at all
    chars: int = 0
    words_top: int = 0            # letters in the top region
    inkless: bool = False         # a picture page whose top and bottom strips carry almost no ink
    ink: float = -1.0             # share of dark pixels on the whole scanned page (-1 = not measured)

    def top(self, limit: float = TOP) -> list[Row]:
        return [r for r in self.rows if r.y < limit]


def _make_row(pieces: list[tuple[str, float, float, float, float]]) -> Row | None:
    """pieces: (text, size, y_top_frac, x0_frac, x1_frac) sharing one baseline."""
    pieces = sorted(pieces, key=lambda p: p[3])
    texts = [p[0].strip() for p in pieces if p[0].strip()]
    if not texts:
        return None
    text = "  ".join(texts)
    weights = [(p[1], max(1, len(re.sub(r"[^0-9A-Za-z]", "", p[0])))) for p in pieces]
    total = sum(w for _, w in weights)
    acc, size = 0, weights[0][0]
    for s, w in sorted(weights):
        acc += w
        if acc >= total / 2:
            size = s
            break
    return Row(text=text, readable=readable(text), dense=dense(text), size=size,
               y=min(p[2] for p in pieces), x0=min(p[3] for p in pieces), x1=max(p[4] for p in pieces),
               pieces=tuple(dense(t) for t in texts))


def _cluster(pieces, tol: float) -> list[Row]:
    """Group pieces (text, size, y, x0, x1, ycentre) whose centres are within tol."""
    pieces = sorted(pieces, key=lambda p: p[5])
    groups, cur, cy = [], [], None
    for p in pieces:
        if cur and abs(p[5] - cy) > tol:
            groups.append(cur)
            cur = []
        if not cur:
            cy = p[5]
        cur.append(p)
    if cur:
        groups.append(cur)
    out = []
    for g in groups:
        row = _make_row([(p[0], p[1], p[2], p[3], p[4]) for p in g])
        if row:
            out.append(row)
    return out


def text_rows(page: pymupdf.Page) -> list[Row]:
    """The text layer's rows, placed as the page is SHOWN. PyMuPDF gives text
    positions on the page before its own /Rotate: in a book scanned sideways
    and shown turned by that flag, every line would otherwise read as a
    column (its contents page and headings lost)."""
    W = page.rect.width or 1
    H = page.rect.height or 1
    turn = page.rotation_matrix if page.rotation else None
    pieces = []
    for b in page.get_text("dict", flags=0)["blocks"]:
        for ln in b.get("lines", []):
            t = "".join(s["text"] for s in ln["spans"])
            if not t.strip():
                continue
            sizes = [(s["size"], len(s["text"].strip())) for s in ln["spans"] if s["text"].strip()]
            size = max(sizes, key=lambda x: x[1])[0]
            x0, y0, x1, y1 = ln["bbox"] if turn is None else pymupdf.Rect(ln["bbox"]) * turn
            pieces.append((t, size, y0 / H, x0 / W, x1 / W, (y0 + y1) / 2 / H))
    return _cluster(pieces, tol=0.008)


def ocr_rows(result, full_h: float, full_w: float, segments: list[tuple[float, float, float]]) -> list[Row]:
    """Rows from an OcrResult of stacked strips.

    segments: (y_in_image_start, y_in_image_end, y_on_page_start) in pixels,
    so a line found in a strip is put back at its height on the full page.
    """
    pieces = []
    for ln in result.lines:
        if not ln.text.strip():
            continue
        cy = ln.y + ln.h / 2
        for s0, s1, page_y0 in segments:
            if s0 <= cy < s1:
                top = ln.y - s0 + page_y0
                h = ln.height
                pieces.append((ln.text, h, top / full_h, ln.x / full_w, (ln.x + ln.w) / full_w,
                               (top + ln.h / 2) / full_h))
                break
    return _cluster(pieces, tol=0.006)


def _gray(pix: pymupdf.Pixmap) -> np.ndarray:
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, : pix.width]
    return a


def page_ink(pg: pymupdf.Page) -> float:
    """Share of dark pixels on the whole page (for a page OCR did not read)."""
    return _ink_share(_gray(pg.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csGRAY, alpha=False)))


def _has_drawings(pg: pymupdf.Page) -> bool:
    try:
        return bool(pg.get_drawings())
    except Exception:
        return False


def is_blankish(img: np.ndarray) -> bool:
    """Almost no ink: a blank or near-blank scan."""
    small = img[::4, ::4]
    return float((small < 128).mean()) < 0.004


class PageReader:
    """Reads all pages of one document; OCR runs in a thread pool."""

    def __init__(self, doc: pymupdf.Document, progress: Callable[[float, str], None] | None,
                 cancelled: Callable[[], bool]):
        self.doc = doc
        self.n = doc.page_count
        self.progress = progress or (lambda f, m: None)
        self.cancelled = cancelled
        self.pages: list[Page] = [Page(no=i + 1) for i in range(self.n)]
        self.ocr_ok = True
        self.ocr_error = ""
        self.ocr_pages = 0
        self.ocr_seconds = 0.0
        self.unread: set[int] = set()   # pages whose picture could not be read (tried again at the end of a round)
        self.crashed: set[int] = set()  # pages a worker process ended on: never drawn in the app's own process
        self.watermark = ""           # the repeated text of a watermark-only text layer, if found

    # ---- text layer
    def read_text_layer(self) -> None:
        for i in range(self.n):
            if i % 25 == 0:
                if self.cancelled():
                    return
                self.progress(0.25 * i / self.n, "Reading the text layer")
            try:
                self.doc[i]
            except Exception as e:
                if system_fault(e):         # the file is gone, not this page: say so, as always
                    raise
            try:
                self._read_text(i)
            except Exception:
                # a damaged page: not an empty one. Its picture may still be read; if not, it stays
                # unread and is named (27 Dec 2026: it was called blank, and nothing was said)
                log.warning("text layer not read", extra={"page": i + 1}, exc_info=True)
                self.pages[i] = Page(no=i + 1, landscape=self.pages[i].landscape, picture=True)
                self.unread.add(i + 1)
        self._drop_watermark()

    def _read_text(self, i: int) -> None:
        pg = self.doc[i]
        p = self.pages[i]
        r = pg.rect
        p.landscape = r.width > r.height * 1.05
        txt = pg.get_text()
        p.chars = len(txt.strip())
        if p.chars >= TEXT_MIN:
            p.src = "text"
            p.rows = text_rows(pg)
            p.full = True
        else:
            p.picture = True
            try:
                has_img = bool(pg.get_images(full=False))
            except Exception:
                has_img = True
            p.blank = not has_img and p.chars == 0 and not pg.get_drawings()
            if p.blank and _page_broken(pg):
                raise ValueError("the page is damaged")     # white paper, but no blank page
            if not has_img and len(letters(txt)) >= 6:
                # a page of a few words and no picture (a "PART B" divider
                # in a text-layer book): its text is all there is to read
                p.picture = False
                p.src = "text"
                p.rows = text_rows(pg)
                p.full = True
        p.words_top = sum(len(letters(rw.text)) for rw in p.top())

    def _drop_watermark(self) -> None:
        """A text layer that is (nearly) the same short text on most pages is a
        watermark stamped over a scan ('@SOMECHANNEL' on every page), not the
        book's text: those pages are picture-only and must be read by OCR.

        A line counts as repeated when it is on at least half of the text pages.
        The book's text layer is a watermark only when, on most text pages,
        almost nothing is left once the repeated lines are taken away, and the
        repeated lines are short. A real text book's running headers repeat too,
        but its pages carry plenty of other, varying text, so it never qualifies.
        """
        text_pages = [p for p in self.pages if p.src == "text"]
        if len(text_pages) < 4:
            return
        keys_of: dict[int, list[tuple[str, int]]] = {}
        seen: dict[str, int] = {}
        for p in text_pages:
            ks = [(letters(r.text), len(letters(r.text))) for r in p.rows]
            keys_of[p.no] = ks
            for k in {k for k, _ in ks if k}:
                seen[k] = seen.get(k, 0) + 1
        repeated = {k for k, c in seen.items() if c >= WATERMARK_SHARE * len(text_pages)}
        if not repeated or sum(len(k) for k in repeated) > WATERMARK_LETTERS:
            return
        bare = [p for p in text_pages
                if sum(n for k, n in keys_of[p.no] if k not in repeated) < WATERMARK_REST]
        if len(bare) < WATERMARK_PAGES * len(text_pages):
            return
        for p in bare:
            pg = self.doc[p.no - 1]
            try:
                has_img = bool(pg.get_images(full=False))
            except Exception:
                has_img = True
            p.src, p.rows, p.full, p.picture = "none", [], False, True
            p.chars = sum(n for k, n in keys_of[p.no] if k not in repeated)
            p.blank = not has_img and p.chars == 0 and not _has_drawings(pg)
            p.words_top = 0
        self.watermark = " / ".join(sorted(repeated))[:60]
        log.info("text layer is a watermark", extra={"pages": len(bare), "text": self.watermark})

    # ---- OCR
    def ocr(self, pages: list[int], whole: set[int], phase: tuple[float, float], label: str) -> None:
        """OCR the given picture pages (1-based). Pages in `whole` are read whole.

        Big jobs run in worker processes (each renders and reads its own pages:
        PyMuPDF holds Python's lock while rendering, so threads cannot render in
        parallel, and JPEG-2000 scans take 0.15-0.3 s a page to decode). Small
        jobs run here, with OCR in a thread pool.
        """
        pages = [no for no in pages if no not in self.crashed]
        if not pages or not self.ocr_ok:
            return
        try:
            from ..ocr.windows import engine_language
            engine_language()
        except Exception as ex:  # OcrUnavailable or import trouble
            self.ocr_ok = False
            self.ocr_error = str(ex) or "Windows text recognition is not available."
            log.error("ocr unavailable", extra={"error": self.ocr_error})
            return
        t0 = time.perf_counter()
        path = getattr(self.doc, "name", "") or ""
        if ALLOW_PROCESSES and len(pages) >= PROCESS_MIN and path and os.path.exists(path) \
                and self._slow_to_render(pages):
            try:
                self._ocr_processes(path, pages, whole, phase, label)
            except Exception:
                # no worker process can be started (frozen app without freeze_support,
                # AV blocking child processes...): fall back to this process
                log.warning("process pool failed; reading in this process", exc_info=True)
                rest = [no for no in pages if self.pages[no - 1].src != "ocr" and no not in self.crashed]
                self._ocr_threads(rest, whole, phase, label)
            self.unread |= self.crashed
        else:
            self._ocr_threads(pages, whole, phase, label)
        self._read_again(whole)
        self.ocr_seconds += time.perf_counter() - t0

    def _read_again(self, whole: set[int]) -> None:
        """The pages that failed, once more, here and one at a time: an unread page looks
        like a page without a heading, and the chapter that begins on it, or on the page
        after it, would go to another page and still be called sure. Not the pages a worker
        process ended on: here they would end the app."""
        for no in sorted(self.unread - self.crashed):
            if self.cancelled() or not self.ocr_ok:
                return
            try:
                img, H, W, segs, ink, w = render_strips(self.doc[no - 1], no in whole)
                rows = [] if img is None else ocr_rows(read_strips(img), H, W, segs)
            except Exception as ex:
                from ..ocr import OcrUnavailable
                if isinstance(ex, OcrUnavailable):
                    self.ocr_ok, self.ocr_error = False, str(ex)
                log.warning("page not read, tried again", extra={"page": no, "error": f"{type(ex).__name__}: {ex}"})
                continue
            log.info("page read the second time", extra={"page": no})
            self._store(no, rows, w, img is None, ink)

    def peek(self, pages: list[int]) -> dict[int, Page]:
        """What the pictures of these pages say, whole, without changing the
        pages (for a page whose text layer cannot be trusted). {} when text
        recognition is not available. A page a worker process ended on is left out."""
        pages = [no for no in pages if no not in self.crashed]
        if not pages or not self.ocr_ok:
            return {}
        out: dict[int, Page] = {}
        jobs = []
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=OCR_THREADS, thread_name_prefix="splitplus-peek") as pool:
            for no in dict.fromkeys(pages):
                if self.cancelled():
                    break
                try:
                    img, H, W, segs, _, _ = render_strips(self.doc[no - 1], True)
                except Exception:
                    log.warning("render failed", extra={"page": no}, exc_info=True)
                    self.unread.add(no)
                    continue
                if img is not None:
                    jobs.append((no, pool.submit(read_strips, img), H, W, segs))
            for no, fut, H, W, segs in jobs:
                try:
                    rows = ocr_rows(fut.result(), H, W, segs)
                except Exception as ex:
                    log.warning("ocr failed", extra={"page": no, "error": str(ex)})
                    self.unread.add(no)
                    continue
                self.unread.discard(no)
                out[no] = Page(no=no, src="ocr", rows=rows, full=True)
        self.ocr_seconds += time.perf_counter() - t0
        return out

    def _store(self, no: int, rows: list[Row], whole: bool, inkless: bool = False, ink: float = -1.0) -> None:
        p = self.pages[no - 1]
        self.unread.discard(no)
        p.rows = rows
        p.inkless = inkless
        if ink >= 0:
            p.ink = ink
        p.src = "ocr"
        p.full = whole
        p.words_top = sum(len(letters(rw.text)) for rw in p.top())
        self.ocr_pages += 1

    def _slow_to_render(self, pages: list[int]) -> bool:
        """Time a few strip renders: JPEG-2000 / colour scans are 5-10x slower
        than fax-style (CCITT / JBIG2) scans, and only they need processes."""
        sample = pages[len(pages) // 3: len(pages) // 3 + 4]
        took = []
        for no in sample:
            t = time.perf_counter()
            try:
                render_strips(self.doc[no - 1], False)
            except Exception:       # a damaged page says nothing about the others
                continue
            took.append(time.perf_counter() - t)
        if not took:
            return False
        per_page = sum(took) / len(took)
        log.info("render cost", extra={"seconds_per_page": round(per_page, 3)})
        return per_page >= SLOW_RENDER

    def _ocr_processes(self, path: str, pages: list[int], whole: set[int], phase, label) -> None:
        """Read the pages in worker processes.

        A page that ends its worker (a fault inside the PDF library) takes every page
        still out with it. The pages left are read again in new workers, one page a
        task; when that ends one too, only the few pages being read just then are taken
        aside and read alone, and the one that ends its worker there as well stays
        unread (self.crashed). It is never drawn in the app's own process: there it
        would close the app. Raises when no worker process can be started at all."""
        lo, hi = phase
        many = max(2, min(6, (os.cpu_count() or 4) // 3))

        done = [0]

        def tell(more: int) -> None:
            done[0] += more
            self.progress(lo + (hi - lo) * done[0] / len(pages), label)

        left, per_task = list(pages), TASK_PAGES
        while left and not self.cancelled():
            before = len(left)
            left, ended = self._workers_read(path, left, whole, many, per_task, tell)
            if not ended or not left or self.cancelled():
                return
            # tasks are taken in order: what was being read when a worker ended is the first of what is left
            suspects = left[:many * per_task]
            self.crashed.update(suspects)
            log.error("a page-reading worker ended", extra={"pages_left": len(left), "first": suspects[0]})
            if len(left) == before and not self._worker_starts(path) and not self.cancelled():
                if before == len(pages):        # none ever answered: no page is to blame
                    self.crashed.difference_update(suspects)
                raise RuntimeError("worker processes cannot be started")
            if per_task > 1:
                per_task = 1
                continue
            left = left[len(suspects):]
            while suspects and not self.cancelled():
                suspects, ended = self._workers_read(path, suspects, whole, 1, 1, tell)
                if ended and suspects:
                    log.error("page ended its worker again; left unread", extra={"page": suspects[0]})
                    suspects = suspects[1:]

    def _workers_read(self, path: str, pages: list[int], whole: set[int], workers: int, per_task: int,
                      tell: Callable[[int], None]) -> tuple[list[int], bool]:
        """One set of worker processes over these pages: (the pages no worker answered for,
        in order; whether a worker ended). Stop is looked at all the time, also while a page
        hangs in its worker: the workers are then ended with it."""
        answered: set[int] = set()
        ended = False
        out: dict[Future, list[tuple[int, bool]]] = {}
        finished = False
        with _main_shielded(), _workers(path, workers) as pool:
            try:
                try:
                    for chunk in _chunks([(no, no in whole) for no in pages], per_task):
                        out[pool.submit(_worker_read, chunk)] = chunk
                except BrokenProcessPool:       # one ended while the tasks were still being handed out
                    ended = True
                while out and not self.cancelled():
                    before = len(answered)
                    for fut in wait(out, timeout=STOP_LOOK, return_when=FIRST_COMPLETED).done:
                        chunk = out.pop(fut)
                        try:
                            rows_of = fut.result()
                        except BrokenProcessPool:
                            ended = True
                            continue
                        except Exception as ex:         # the answer did not come back: read again here
                            rows_of = [(no, [], w, f"{type(ex).__name__}: {ex}", False, -1.0) for no, w in chunk]
                        for no, rows, w, err, inkless, ink in rows_of:
                            answered.add(no)
                            self.crashed.discard(no)
                            if err:
                                # (text recognition works in this process, so it is not switched off
                                # for one helper that could not start it: the page is read again)
                                log.warning("page read failed", extra={"page": no, "error": err})
                                self.unread.add(no)
                                continue
                            self._store(no, rows, w, inkless, ink)
                    if len(answered) > before:
                        tell(len(answered) - before)
                finished = not out
            finally:
                for f in out:
                    f.cancel()
                if not finished:        # cancelled or failed: do not finish pages nobody will use
                    stop_workers(pool)
        return [no for no in pages if no not in answered], ended

    def _worker_starts(self, path: str) -> bool:
        """Whether a worker process can be started on this PC at all: asked after one ended,
        since a PC that lets none run and a page that ends them look alike."""
        with _main_shielded(), _workers(path, 1) as pool:
            fut = pool.submit(os.getpid)
            while not wait([fut], timeout=STOP_LOOK).done:
                if self.cancelled():
                    stop_workers(pool)
                    return False
        return fut.exception() is None

    def _ocr_threads(self, pages: list[int], whole: set[int], phase, label) -> None:
        lo, hi = phase
        pending: list[tuple[int, Future, int, int, list, bool]] = []
        with ThreadPoolExecutor(max_workers=OCR_THREADS, thread_name_prefix="splitplus-ocr") as pool:
            try:
                for k, no in enumerate(pages):
                    if self.cancelled():
                        return
                    if k % 10 == 0:
                        self.progress(lo + (hi - lo) * k / len(pages), label)
                    w = no in whole
                    try:
                        job = render_strips(self.doc[no - 1], w)
                    except Exception:
                        log.warning("render failed", extra={"page": no}, exc_info=True)
                        self.unread.add(no)
                        continue
                    img, H, W, segs, ink, w = job
                    if img is None:
                        self._store(no, [], w, True, ink)   # nothing to read on the page
                        continue
                    pending.append((no, pool.submit(read_strips, img), H, W, segs, w, ink))
                    while len(pending) > 48:       # keep memory bounded
                        self._collect(pending.pop(0))
                while pending:
                    if self.cancelled():
                        return
                    self._collect(pending.pop(0))
            finally:
                for item in pending:
                    item[1].cancel()

    def _collect(self, item) -> None:
        no, fut, H, W, segs, w, ink = item
        try:
            res = fut.result()
        except Exception as ex:
            log.warning("ocr failed", extra={"page": no, "error": str(ex)})
            self.unread.add(no)
            return
        self._store(no, ocr_rows(res, H, W, segs), w, False, ink)


def read_strips(img: np.ndarray):
    """What the picture says. There is print in it (render_strips gives no picture of an
    empty page), so an answer without a word is asked for once more."""
    from ..ocr import ocr_image

    res = ocr_image(img)
    return res if res.lines else ocr_image(img)


def render_strips(pg: pymupdf.Page, whole: bool):
    """(image or None, page_h_px, page_w_px, segments, ink, whole) for OCR.

    The page is rendered ONCE (a JPEG-2000 scan costs its full decode for
    every render, clipped or not) and cut in memory: the top strip, and the
    footer band ending at the page's last line of print (his scans leave
    wide bottom margins, so a fixed bottom band can miss the page numbers).
    ink is the share of dark pixels on the whole page, for blank-page checks.
    A page whose strips are empty but which has print part-way down (a
    divider: 'APPENDICES' in a box) is read whole. image is None when the
    page has nothing to read."""
    pix = pg.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csGRAY, alpha=False)
    full = np.ascontiguousarray(_gray(pix))
    H, W = full.shape
    ink = _ink_share(full)
    if ink in (0.0, 1.0) and _picture_failed(pg, white=ink == 0.0, plain=int(full.min()) == int(full.max())):
        raise ValueError("its picture is damaged")      # drawn all white or all black: that is not an empty page
    if whole:
        return full, H, W, [(0, H, 0)], ink, True
    t_h = round(H * TOP)
    b0, b1 = _foot_band(full, t_h)
    top, bot = full[:t_h], full[b0:b1]
    gap = np.full((24, W), 255, np.uint8)
    img = np.ascontiguousarray(np.vstack([top, gap, bot]))
    if is_blankish(img):
        if ink >= MIDPAGE_INK:
            return full, H, W, [(0, H, 0)], ink, True
        return None, H, W, [], ink, False
    return img, H, W, [(0, t_h, 0), (t_h + 24, t_h + 24 + bot.shape[0], b0)], ink, False


def _picture_failed(pg: pymupdf.Page, white: bool, plain: bool) -> bool:
    """The PDF library says, as it draws the page, that it could not draw a picture of it. It says
    so only the first time (it keeps what it has drawn), so the page is drawn afresh.
    On an all-white page only a real error counts, and only when it is one plain white: many
    scanners leave a picture's end mark out, which the library mentions and draws rightly, and a
    blank page of such a book is a blank page. Nothing can be read on an all-black one anyway."""
    from ..quality.page import besides_syntax, picture_failed
    from ..pagecopy import fresh_warnings
    if (white and not plain) or not pg.get_images(full=False):
        return _page_broken(pg) if white and plain else False
    pymupdf.TOOLS.store_shrink(100)
    fresh_warnings(pg.parent)
    pg.get_pixmap(dpi=20)
    said = pymupdf.TOOLS.mupdf_warnings()
    return (besides_syntax(said) or _page_broken(pg)) if white else picture_failed(said)


def _page_broken(pg: pymupdf.Page) -> bool:
    from ..quality.page import page_broken
    from ..pagecopy import fresh_warnings
    fresh_warnings(pg.parent)
    pg.get_pixmap(dpi=20)
    return page_broken(pg, pymupdf.TOOLS.mupdf_warnings())


MIDPAGE_INK = 0.0015     # print enough to be worth reading whole when the strips are empty


def _ink_share(img: np.ndarray) -> float:
    """Dark pixels on the page, a thin margin (scanner shadows) cut off."""
    h, w = img.shape
    core = img[int(h * 0.04): int(h * 0.96): 5, int(w * 0.05): int(w * 0.95): 5]
    return float((core < 128).mean()) if core.size else 0.0


def _foot_band(img: np.ndarray, floor: int) -> tuple[int, int]:
    """Rows of the footer band: BOTTOM of the page height, ending just below
    the lowest line of print in the bottom 30% (edges and shadows ignored)."""
    h, w = img.shape
    band = round(h * BOTTOM)
    lo, hi = round(h * 0.70), round(h * 0.985)
    core = img[lo:hi, int(w * 0.06): int(w * 0.94)]
    rows = np.nonzero((core < 128).sum(axis=1) > max(2, 0.002 * core.shape[1]))[0]
    if not rows.size:
        return h - band, h
    end = min(h, lo + int(rows[-1]) + round(h * 0.012))
    if end >= h - band:
        return h - band, h
    return max(floor, end - band), end


# ---- worker processes (module level, so Windows "spawn" can import them)

_wdoc = None


@contextlib.contextmanager
def _main_shielded():
    """Stop spawned workers from re-running the caller's script.

    Windows "spawn" children import the parent's __main__ again; a script
    without an `if __name__ == "__main__"` guard would then run itself in every
    worker (lesson 8 in CLAUDE.md). The workers only need this module, so the
    main module's file / spec are hidden while the pool starts its workers.
    """
    main = sys.modules.get("__main__")
    saved = {}
    if main is not None:
        for attr in ("__file__", "__spec__"):
            if attr in main.__dict__:
                saved[attr] = main.__dict__[attr]
        main.__dict__.pop("__file__", None)
        main.__dict__["__spec__"] = None
    try:
        yield
    finally:
        if main is not None:
            main.__dict__.update(saved)
            if "__spec__" not in saved:
                main.__dict__.pop("__spec__", None)


def _workers(path: str, count: int) -> ProcessPoolExecutor:
    return ProcessPoolExecutor(max_workers=count, mp_context=multiprocessing.get_context("spawn"),
                               initializer=_worker_init, initargs=(path,))


def _worker_init(path: str) -> None:
    exit_with_parent()      # a killed or crashed app must not leave this worker behind
    global _wdoc
    _wdoc = pymupdf.open(path)


def _worker_read(chunk: list[tuple[int, bool]]) -> list[tuple[int, list[Row], bool, str, bool, float]]:
    from ..ocr import OcrUnavailable

    out = []
    for no, whole in chunk:
        try:
            img, H, W, segs, ink, w = render_strips(_wdoc[no - 1], whole)
            if img is None:
                out.append((no, [], w, "", True, ink))
                continue
            out.append((no, ocr_rows(read_strips(img), H, W, segs), w, "", False, ink))
        except OcrUnavailable as ex:
            out.append((no, [], whole, f"OcrUnavailable: {ex}", False, -1.0))
        except Exception as ex:  # one bad page must not stop the book
            out.append((no, [], whole, f"{type(ex).__name__}: {ex}", False, -1.0))
    return out


def _chunks(items: list, size: int) -> list[list]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def body_size(pages: list[Page], src: str) -> float:
    """Median letter-weighted row size of ordinary text from one source."""
    vals: list[float] = []
    for p in pages:
        if p.src != src:
            continue
        for r in p.rows:
            n = len(letters(r.text))
            if n >= 3:
                vals.extend([r.size] * min(n, 60))
    return statistics.median(vals) if vals else (10.0 if src == "text" else 15.0)
