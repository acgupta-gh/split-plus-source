"""Scan audit, book side: compare pages with each other and with the book's
own norm, then fill the report's page labels, rescan list, "Needs you"
entries and notes.

What reaches him (his rule: only real doubts):
- Missing, duplicated, swapped or out-of-order pages, from the printed page
  numbers (numbers.py) and, for duplicates, the pictures agreeing too.
  Exact duplicate scans next to each other are found from the pictures even
  without numbers.
- Bad scans judged against THIS book: a page much blurrier or fainter than
  the book's own typical page (so a book scanned a little soft throughout
  does not flag every page), text cut off at an edge, a page only partly
  scanned, a dark shadow (book spine).
- When one kind of problem is on many pages, it is ONE note for the book
  instead of a long list; the rescan list still names every page.

What does NOT (false alarms found 6 Dec 2026 on a scanned economics book and generated books):
- bad-scan flags on typeset pages that no scanner touched (page.scanned);
  printed design on scans: banners with lettering, footer bars, header bars,
  covers (cut-off and shadow are judged on text pages only);
- "duplicates" that are only the book's shared layout (header bar,
  watermark): a twin must look more like its twin than like the pages
  around it; and near-empty pages (ruled NOTES, "left blank") repeating.
"""
from __future__ import annotations

import csv
import io
import os
import uuid
from pathlib import Path

import numpy as np

from ..log import get_logger
from . import numbers as N

log = get_logger(__name__)

# ---- thresholds (measured on a 327-page picture-only question bank, a 540-page textbook and a sample-paper book; see tests/test_quality_audit.py)
DUP_NEAR = 0.93          # picture match of two neighbouring pages with no numbers to tell them apart
DUP_NUMBERED = 0.85      # picture match when the printed numbers already repeat
DUP_WINDOW = 2           # neighbours compared for unnumbered duplicates
DUP_MARGIN = 0.02        # a twin must look more like its twin than like the pages around it
TEXT_MIN_WORDS = 15      # a text layer this rich can prove two look-alike pages differ
TEXT_SAME = 0.5          # word overlap below this = different pages (two OCR passes of one page overlap far more)
TEXT_PAGE_GLYPHS = 150   # letter-sized marks for a page to count as a text page
BLUR_RATIO = 0.62        # edge sharpness below this share of the book's median
FAINT_RATIO = 0.55       # ink contrast below this share of the book's median ...
FAINT_MAX = 110          # ... and below this many gray levels
CUT_LINES = 3            # text lines touching the left/right edge
CUT_LETTERS = 8          # letters touching the top/bottom edge
DARK_AREA = 0.12         # one solid black area (not a thin scanner border). Printed solid
                         # bars run up to ~10 % of a page (footer bars 7-10 %); a missing
                         # strip smaller than this rarely loses text, and cut text has its own check
SHADOW_MIN = 70          # gray levels
SHADOW_OVER_NORM = 40    # ... and this much darker than the book's usual
WIDESPREAD = 0.10        # a problem on more than this share of pages = one book note


def similarity(a: np.ndarray | None, b: np.ndarray | None) -> float:
    """Best normalised correlation of two page pictures, allowing a one-cell
    shift either way (the same page scanned twice never sits identically)."""
    if a is None or b is None:
        return 0.0
    A = a.astype(np.float32)
    B = b.astype(np.float32)
    best = -1.0
    h, w = A.shape
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            a2 = A[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)]
            b2 = B[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
            a2 = a2 - a2.mean()
            b2 = b2 - b2.mean()
            den = float(np.sqrt((a2 * a2).sum() * (b2 * b2).sum()))
            if den > 0:
                best = max(best, float((a2 * b2).sum()) / den)
    return best


def _median(vals) -> float:
    v = [x for x in vals if x is not None and x > 0]
    return float(np.median(v)) if v else 0.0


def _side_words(side: str) -> str:
    return {"left": "left edge", "right": "right edge", "top": "top", "bottom": "bottom"}.get(side, side)


def scan_flags(pages) -> dict[str, list[tuple[int, str]]]:
    """{kind: [(page, one-line why)]} for bad scans, judged against the book."""
    pages = [m for m in pages if getattr(m, "scanned", True)]   # typeset pages were never scanned
    text_pages = [m for m in pages if not m.error and m.glyphs >= TEXT_PAGE_GLYPHS]
    sharp_norm = _median(m.edge_sharp for m in text_pages)
    contrast_norm = _median(m.ink_contrast for m in text_pages)
    shadow_norm = float(np.median([m.shadow_depth for m in text_pages])) if text_pages else 0.0
    out: dict[str, list] = {"blurry": [], "faint": [], "cut": [], "half": [], "shadow": []}
    for m in pages:
        if m.error or m.ink < 0.0005:
            continue
        text = m.glyphs >= TEXT_PAGE_GLYPHS
        if text and len(text_pages) >= 8:
            if sharp_norm > 0 and 0 < m.edge_sharp < BLUR_RATIO * sharp_norm:
                out["blurry"].append((m.page, "This page is much blurrier than the rest of the book."))
            elif contrast_norm > 0 and 0 < m.ink_contrast < min(FAINT_MAX, FAINT_RATIO * contrast_norm):
                out["faint"].append((m.page, "The print on this page is much fainter than the rest of the book."))
        cut = {}
        # only on a page of text: a cover's lettering and pictures run off
        # the edge by design (a book whose cover has a dark band was "cut off at the right edge")
        for part in filter(None, m.cut_edges.split(",") if text else []):
            side, n = part.split(":")
            need = CUT_LINES if side in ("left", "right") else CUT_LETTERS
            if int(n) >= need:
                cut[side] = int(n)
        if cut:
            side = max(cut, key=cut.get)
            out["cut"].append((m.page, f"Text is cut off at the {_side_words(side)} of this page."))
        if m.cut_line:
            side = m.cut_line.split(":")[0]
            out["half"].append((m.page, f"The scan seems to stop part-way: the text is cut off by a straight line "
                                        f"near the {_side_words(side)}."))
        elif m.dark_area >= DARK_AREA:
            out["half"].append((m.page, "Part of this page seems missing from the scan (a large black area)."))
        # a shadow is judged on text printed on paper; on a cover or a photo
        # page the dark design is not paper in shadow (a book whose cover has a dark band)
        if (text and m.shadow_depth >= SHADOW_MIN and m.shadow_depth >= shadow_norm + SHADOW_OVER_NORM
                and m.shadow_side and m.shadow_side != "middle"):
            out["shadow"].append((m.page, f"A dark shadow covers the {_side_words(m.shadow_side)} of this page."))
    return out


_KIND_NOTE = {
    "blurry": "pages are blurry",
    "faint": "pages are very faint",
    "cut": "pages have text cut off at an edge",
    "half": "pages seem only partly scanned",
    "shadow": "pages have a dark shadow",
}


def audit_report(report, used_ocr: bool = True) -> None:
    """Add page labels, rescan list, Needs-you entries and notes to `report`
    (a QualityReport whose pages carry the scan.py measurements)."""
    from .book import NeedsYou, RescanItem

    pages = report.pages
    n = report.page_count
    by_page = {m.page: m for m in pages}
    sigs = {m.page: getattr(m, "_sig", None) for m in pages}
    num = N.fit({m.page: m.numbers for m in pages if m.numbers})
    report.page_labels = [num.labels.get(p, "") for p in range(1, n + 1)]
    if not num.segments:
        report.notes.append("No printed page numbers could be read, so missing or out-of-order pages "
                            "could not be checked." + ("" if used_ocr else
                                                       " (Windows text recognition is not available on this PC.)"))

    sim_cache: dict[tuple, float] = {}

    def sim(p: int, q: int) -> float:
        key = (min(p, q), max(p, q))
        if key not in sim_cache:
            sim_cache[key] = similarity(sigs.get(p), sigs.get(q))
        return sim_cache[key]

    words = {m.page: getattr(m, "_words", None) or frozenset() for m in pages}

    def texts_differ(p: int, q: int) -> bool:
        """Both pages carry real text and it is plainly not the same page."""
        a, b = words.get(p, frozenset()), words.get(q, frozenset())
        if len(a) < TEXT_MIN_WORDS or len(b) < TEXT_MIN_WORDS:
            return False
        return len(a & b) / len(a | b) < TEXT_SAME

    def has_text(p: int) -> bool:
        return len(words.get(p, frozenset())) >= TEXT_MIN_WORDS

    def same_page(p: int, q: int, need: float) -> bool:
        """PDF pages p and q are two copies of one page. With real text on
        both, the text decides (plus the picture). Without it, the pictures
        must match AND p and q must look more alike than either looks like
        the pages around the other: in a book whose every page carries the
        same header bar and watermark, all pages of one side match at ~0.94
        (a scanned economics book), so a match alone proves nothing."""
        s = sim(p, q)
        if s < need or texts_differ(p, q):
            return False
        if has_text(p) and has_text(q):
            return True
        rivals = [sim(p, r) for r in (q - 2, q - 1, q + 1, q + 2) if 1 <= r <= n and r not in (p, q)]
        rivals += [sim(r, q) for r in (p - 2, p - 1, p + 1, p + 2) if 1 <= r <= n and r not in (p, q)]
        return s >= max(rivals, default=-1.0) + DUP_MARGIN

    found = N.findings(num, lambda p, q: same_page(p, q, DUP_NUMBERED))
    dup_pages = {f.page for f in found if f.what == "duplicate"}

    def near_empty(p: int) -> bool:
        # a ruled NOTES page, "intentionally left blank": too little on it to
        # tell a second scan from the book's own repeated layout pages
        return by_page[p].glyphs < TEXT_PAGE_GLYPHS and not has_text(p)

    # duplicates without numbers: the same picture twice close together
    blank = {f.page for f in report.fixes if f.kind.value == "drop_blank"}
    for p in sorted(sigs):
        if sigs[p] is None or p in blank or by_page[p].ink < 0.01 or near_empty(p):
            continue
        for q in range(p + 1, min(n, p + DUP_WINDOW) + 1):
            if q in dup_pages or sigs.get(q) is None or q in blank or q not in by_page or near_empty(q):
                continue
            rp, rq = num.reads.get(p), num.reads.get(q)
            if rp and rq and not (rp & rq):
                continue            # different printed numbers: different pages
            if same_page(p, q, DUP_NEAR):
                found.append(N.Finding("duplicate", q, report.label_of(q),
                                       f"PDF page {q} looks like a second copy of PDF page {p}.", (p, q)))
                dup_pages.add(q)
                break

    rescan = []
    needs = []
    kinds = {"out_of_order": "order", "swap": "order", "duplicate": "copy", "missing": "missing"}
    for f in found:
        kind = kinds.get(f.what, "scan")
        if kind == "order" and not getattr(f, "order", ()):
            kind = "scan"
        rescan.append(RescanItem(f.page, f.printed, f.text, kind, tuple(f.pages),
                                 tuple(getattr(f, "order", ()) or ()), int(getattr(f, "after", 0) or 0),
                                 int(getattr(f, "before", 0) or 0)))
        needs.append(NeedsYou(f.page, f.text))

    flags = scan_flags(pages)
    widespread = []
    for kind, items in flags.items():
        for page, why in items:
            rescan.append(RescanItem(page, report.label_of(page), why, "scan", (page,)))
        if len(items) > max(5, WIDESPREAD * n):
            widespread.append(f"{len(items)} {_KIND_NOTE[kind]}")
        # a page cut off at an edge, blurred or faint is on the rescan list and
        # nowhere else: Split+ cannot put it right and there is nothing to decide,
        # so it is not a question (10 of his 13 were these, DEF 8 Dec 2026).
        # Missing, doubled or out-of-order pages (above) still are.
    if widespread:
        report.notes.append("Scan problems on many pages: " + "; ".join(widespread)
                            + ". Every page is on the rescan list.")

    rescan.sort(key=lambda r: r.page)
    report.rescan = rescan
    merged: dict[int, NeedsYou] = {}
    for x in needs:
        if x.page in merged:
            if x.why not in merged[x.page].why:
                merged[x.page].why += " " + x.why
        else:
            merged[x.page] = x
    have = {x.page for x in report.needs_you}
    for page in sorted(merged):
        if page not in have:     # a turning/blank doubt on the page comes first
            report.needs_you.append(merged[page])
    report.needs_you.sort(key=lambda x: x.page)
    log.info("scan audit", extra={"pages": n, "segments": len(num.segments), "keys": num.keys,
                                  "labelled": sum(1 for x in report.page_labels if x),
                                  "findings": [f.what for f in found],
                                  "flags": {k: len(v) for k, v in flags.items()}})


def write_rescan_list(report, path, where=None) -> Path:
    """Write the book's rescan list: CSV when `path` ends in .csv (opens in
    Excel), otherwise a short text file. Written to a temporary name in the
    same folder and then renamed, so a half-written list never appears.
    `where(page)`: for a book joined from parts, the part file and its page
    ("Part 2, page 14"), so the right file is rescanned; it adds a column.
    Returns the path written."""
    path = Path(path)
    book = Path(report.pdf_path).name
    if path.suffix.lower() == ".csv":
        buf = io.StringIO()
        wr = csv.writer(buf, lineterminator="\r\n")
        wr.writerow(["PDF page", "Printed page", "Problem"] + (["Part file"] if where else []))
        for r in report.rescan:
            wr.writerow([r.page, r.printed, r.problem] + ([where(r.page)] if where else []))
        data = buf.getvalue().encode("utf-8-sig")
    else:
        lines = [f"Rescan list for {book}", ""]
        if not report.rescan:
            lines.append("Nothing needs rescanning.")
        for r in report.rescan:
            pr = f" (printed {r.printed})" if r.printed else ""
            wh = f" [{where(r.page)}]" if where else ""
            lines.append(f"PDF page {r.page}{pr}{wh}: {r.problem}")
        for note in report.notes:
            lines += ["", note]
        data = ("\r\n".join(lines) + "\r\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"~splitplus-{uuid.uuid4().hex[:12]}.tmp")
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return path
