"""The lines of one page, with what makes a line look like a heading.

Two ways to read a page:
- TEXT: the PDF's own text layer, when it is clean (a typeset book, or a scan
  with a decent hidden OCR layer). Cheap: no rendering.
- OCR: the page is rendered once in grey at 150 dpi; the text lines are found
  from the ink alone (no OCR), and only the lines that LOOK like headings
  (bigger letters, centred, in a shaded or framed box, or standing alone) are
  read with Windows OCR, stacked into one small picture. A whole-page OCR is
  0.25-2.4 s; this is a fraction of that.

All positions are fractions (0-1) of the page as read upright: the page's own
rotation and any applied rotate fix are taken into account.
"""
from __future__ import annotations

import re
import statistics
import time
from dataclasses import dataclass, field

import cv2
import numpy as np
import pymupdf

from .. import ocr

OCR_DPI = 150
HEADER_ZONE = 0.07       # top part of a page where running heads live
MAX_CANDIDATES = 6


@dataclass
class Line:
    y0: float
    y1: float
    x0: float
    x1: float
    text: str | None = None      # None: an ink line that was not read
    size: float = 0.0            # letter height in points
    bold: bool = False
    shaded: bool = False
    framed: bool = False
    centred: bool = False
    big: bool = False
    alone: bool = False

    @property
    def featured(self) -> bool:
        """Looks like a heading by its layout or type. Bold alone is not enough:
        some books (and OCR layers) set every question in bold."""
        return self.big or self.shaded or self.framed or self.centred or _mostly_caps(self.text) \
            or (self.bold and self.alone)


@dataclass
class PageLines:
    page: int
    method: str                       # "text" | "ocr" | "empty"
    lines: list[Line] = field(default_factory=list)
    ocr_seconds: float = 0.0

    def above(self, y: float, min_y: float = HEADER_ZONE) -> list[Line]:
        """Body lines ending above y (running heads at the very top left out)."""
        return [ln for ln in self.lines if ln.y1 <= y + 1e-6 and ln.y0 >= min_y]


def _mostly_caps(text: str | None) -> bool:
    if not text:
        return False
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 5 and sum(c.isupper() for c in letters) >= 0.8 * len(letters)


# ------------------------------------------------------------ geometry

def upright_matrix(page: pymupdf.Page, extra_rot: int) -> tuple[pymupdf.Matrix, float, float]:
    """Matrix from the page's unrotated coordinates to the upright page, and
    the upright width and height (points)."""
    m = page.rotation_matrix
    w, h = page.rect.width, page.rect.height
    r = extra_rot % 360
    if r == 90:
        m = m * pymupdf.Matrix(0, 1, -1, 0, h, 0)
        w, h = h, w
    elif r == 180:
        m = m * pymupdf.Matrix(-1, 0, 0, -1, w, h)
    elif r == 270:
        m = m * pymupdf.Matrix(0, -1, 1, 0, 0, w)
        w, h = h, w
    return m, w, h


# ------------------------------------------------------------ text layer

_WORDLIKE = re.compile(r"^[A-Za-z][a-z]+[.,;:?]?$|^[A-Z]{2,}[.,;:?]?$|^\(?[0-9]+[.)]?$")


def text_layer_is_clean(page: pymupdf.Page) -> bool:
    """Enough real words that headings can be read from the text layer."""
    words = [w[4] for w in page.get_text("words")]
    if len(words) < 12:
        return False
    good = sum(1 for w in words if _WORDLIKE.match(w))
    return good >= 0.5 * len(words)


def read_text_layer(page: pymupdf.Page, page_no: int, extra_rot: int = 0) -> PageLines:
    m, W, H = upright_matrix(page, extra_rot)
    raw: list[tuple[pymupdf.Rect, str, float, bool, int]] = []
    for b in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        for ln in b.get("lines", []):
            spans = [s for s in ln["spans"] if s["text"].strip()]
            if not spans:
                continue
            text = "".join(s["text"] for s in ln["spans"]).strip()
            main = max(spans, key=lambda s: len(s["text"].strip()))
            chars = sum(len(s["text"].strip()) for s in spans)
            bold_chars = sum(len(s["text"].strip()) for s in spans
                             if s["flags"] & 16 or "bold" in s["font"].lower())
            r = pymupdf.Rect(ln["bbox"]) * m
            r.normalize()
            raw.append((r, text, float(main["size"]), bold_chars >= 0.6 * chars, chars))
    if not raw:
        return PageLines(page_no, "empty")
    # pieces of one visual line (OCR layers split them) are joined
    raw.sort(key=lambda t: (t[0].y0, t[0].x0))
    merged: list[list] = []
    for r, text, size, bold, chars in raw:
        for g in merged:
            gr = g[0]
            ov = min(gr.y1, r.y1) - max(gr.y0, r.y0)
            if ov >= 0.6 * min(gr.height, r.height) > 0:
                g[1].append((r.x0, text))
                g[0] = gr | r
                g[2].append((size, chars))
                g[3].append((bold, chars))
                break
        else:
            merged.append([pymupdf.Rect(r), [(r.x0, text)], [(size, chars)], [(bold, chars)]])
    sizes = [s for g in merged for s, c in g[2] for _ in range(min(c, 50))]
    body = statistics.median(sizes) if sizes else 10.0
    lines: list[Line] = []
    for r, parts, sz, bd in merged:
        text = " ".join(t for _, t in sorted(parts))
        size = max(sz, key=lambda t: t[1])[0]
        chars = sum(c for _, c in bd)
        bold = sum(c for b, c in bd if b) >= 0.6 * chars
        lines.append(Line(r.y0 / H, r.y1 / H, r.x0 / W, r.x1 / W, text, size, bold,
                          big=size >= 1.25 * body))
    lines.sort(key=lambda ln: ln.y0)
    _mark_layout(lines)
    pl = PageLines(page_no, "text", lines)
    if page_has_picture(page):
        _reread_garbled(page, pl, extra_rot)
    return pl


def _reread_garbled(page: pymupdf.Page, pl: PageLines, extra_rot: int) -> None:
    """A scan's hidden OCR layer can garble a heading ("[IVIUtTl,PlE',CHOI.CE")
    or keep only its icon ("WL_"). When a big line matches no heading and
    looks garbled, the page's heading-like ink lines are read with Windows OCR
    and any heading found that way is added."""
    from .headings import compact, match_heading

    def garbled(ln: Line) -> bool:
        if not (ln.big or ln.centred) or not ln.text or match_heading(ln.text) is not None:
            return False
        n = len(compact(ln.text))
        return n < 4 or (n <= 50 and (_caps_share(ln.text) >= 0.6 or _junk_share(ln.text) >= 0.25))

    redo = [ln for ln in pl.lines if garbled(ln)]
    if not redo:
        return
    # 1) read the garbled lines again where the text layer puts them
    t0 = time.perf_counter()
    img = render_gray(page, OCR_DPI, extra_rot)
    old = {id(ln): ln.text for ln in redo}
    _ocr_stacked(img, redo[:MAX_CANDIDATES])
    for ln in redo:
        if not ln.text or match_heading(ln.text) is None:
            ln.text = old[id(ln)]
    pl.ocr_seconds += time.perf_counter() - t0
    if not any(garbled(ln) for ln in pl.lines):
        return
    # 2) still unread: find the heading-like ink lines and read those
    pic = read_picture(page, pl.page, extra_rot)
    pl.ocr_seconds += pic.ocr_seconds
    added = False
    for ln in pic.lines:
        if not ln.text or match_heading(ln.text) is None:
            continue
        if any(t.text and abs(t.y0 - ln.y0) < 0.01 and match_heading(t.text) for t in pl.lines):
            continue   # the text layer already has this heading
        pl.lines.append(ln)
        added = True
    if added:
        pl.lines.sort(key=lambda x: x.y0)


def _junk_share(text: str) -> float:
    s = text.replace(" ", "")
    return sum(not c.isalnum() for c in s) / len(s) if s else 0.0


def _caps_share(text: str) -> float:
    letters = [c for c in text if c.isalpha()]
    return sum(c.isupper() for c in letters) / len(letters) if letters else 0.0


# ------------------------------------------------------------ picture pages

def render_gray(page: pymupdf.Page, dpi: int, extra_rot: int = 0) -> np.ndarray:
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, : pix.width]
    if extra_rot % 360:
        img = np.rot90(img, k=-(extra_rot % 360) // 90)
    return np.ascontiguousarray(img)


def ink_lines(img: np.ndarray, dpi: int = OCR_DPI) -> tuple[list[Line], list[int]]:
    """Text lines found from the ink alone, and the rows that hold long rules."""
    H, W = img.shape
    dark = img < 140
    # page borders and vertical rules would join every line into one
    col_share = dark.mean(axis=0)
    dark[:, col_share > 0.45] = False
    row_ink = dark.sum(axis=1)
    rules = np.nonzero(row_ink > 0.45 * W)[0]
    dark[rules, :] = False
    row_ink = dark.sum(axis=1)
    rows = row_ink >= 2
    lines: list[Line] = []
    y, gap_tol = 0, max(2, dpi // 50)
    while y < H:
        if not rows[y]:
            y += 1
            continue
        y0 = y
        last = y
        while y < H and (rows[y] or y - last <= gap_tol):
            if rows[y]:
                last = y
            y += 1
        y1 = last + 1
        if y1 - y0 < max(3, dpi // 40):
            continue  # a speck row
        band = dark[y0:y1]
        cols = band.sum(axis=0)
        xs = np.nonzero(cols)[0]
        if xs.size == 0:
            continue
        csum = np.cumsum(cols[xs[0]: xs[-1] + 1])
        total = csum[-1]
        x0 = xs[0] + int(np.searchsorted(csum, total * 0.003))
        x1 = xs[0] + int(np.searchsorted(csum, total * 0.997)) + 1
        if total < 0.25 * (y1 - y0) * 2:
            continue
        sub = img[y0:y1, x0:x1]
        light = sub[~dark[y0:y1, x0:x1]]
        bg = float(np.median(light)) if light.size else 255.0
        ln = Line(y0 / H, y1 / H, x0 / W, x1 / W, None, (y1 - y0) * 72.0 / dpi)
        ln.shaded = bg < 225 and (x1 - x0) > 0.12 * W
        lines.append(ln)
    return lines, [int(r) for r in rules]


def _mark_layout(lines: list[Line], rules_y: list[float] | None = None) -> None:
    """Mark centred, framed and stand-alone lines; big is set by the caller."""
    if not lines:
        return
    wide = [ln for ln in lines if ln.x1 - ln.x0 > 0.3]
    if wide:
        cx0 = float(np.percentile([ln.x0 for ln in wide], 10))
        cx1 = float(np.percentile([ln.x1 for ln in wide], 90))
    else:
        cx0, cx1 = min(ln.x0 for ln in lines), max(ln.x1 for ln in lines)
    cw = max(1e-3, cx1 - cx0)
    centre = (cx0 + cx1) / 2
    gaps = [b.y0 - a.y1 for a, b in zip(lines, lines[1:]) if b.y0 > a.y1]
    gap = statistics.median(gaps) if gaps else 0.01
    for i, ln in enumerate(lines):
        w = ln.x1 - ln.x0
        mid = (ln.x0 + ln.x1) / 2
        if (abs(mid - centre) < 0.06 * cw or abs(mid - 0.5) < 0.04) and w < 0.8 * cw and ln.x0 - cx0 > 0.08 * cw:
            ln.centred = True
        above = ln.y0 - lines[i - 1].y1 if i else ln.y0
        below = lines[i + 1].y0 - ln.y1 if i + 1 < len(lines) else 1.0
        if (w < 0.6 * cw and above >= 1.8 * gap and below >= 1.0 * gap) or \
                (above >= 2.5 * gap and below >= 1.5 * gap):
            ln.alone = True
        if rules_y:
            h = ln.y1 - ln.y0
            up = any(0 <= ln.y0 - r <= 1.5 * h for r in rules_y)
            down = any(0 <= r - ln.y1 <= 1.5 * h for r in rules_y)
            ln.framed = up and down


def read_picture(page: pymupdf.Page, page_no: int, extra_rot: int = 0,
                 dpi: int = OCR_DPI) -> PageLines:
    img = render_gray(page, dpi, extra_rot)
    H, W = img.shape
    lines, rules = ink_lines(img, dpi)
    if not lines:
        return PageLines(page_no, "empty")
    hs = [ln.y1 - ln.y0 for ln in lines]
    med = statistics.median(hs)
    for ln in lines:
        ln.big = (ln.y1 - ln.y0) >= 1.35 * med
    _mark_layout(lines, [r / H for r in rules])
    cands = [ln for ln in lines if (ln.y1 - ln.y0) >= 0.6 * med
             and (ln.big or ln.shaded or ln.framed or ln.centred or ln.alone)]
    cands.sort(key=lambda ln: (not (ln.shaded or ln.framed or ln.big), ln.y0))
    cands = cands[:MAX_CANDIDATES]
    t0 = time.perf_counter()
    if cands:
        _ocr_stacked(img, cands)
    return PageLines(page_no, "ocr", lines, time.perf_counter() - t0)


def _ocr_stacked(img: np.ndarray, cands: list[Line]) -> None:
    """OCR the candidate lines in ONE call: crops stacked with white gaps."""
    H, W = img.shape
    crops, spans = [], []
    gap = 40
    y = 0
    for ln in cands:
        h = (ln.y1 - ln.y0) * H
        pad = int(max(4, 0.35 * h))
        a, b = max(0, int(ln.y0 * H) - pad), min(H, int(ln.y1 * H) + pad)
        c, d = max(0, int(ln.x0 * W) - 10), min(W, int(ln.x1 * W) + 10)
        crop = img[a:b, c:d]
        if ln.shaded:   # grey box behind the letters: OCR reads plain black on white better
            bg = float(np.median(crop))
            crop = np.where(crop < max(40.0, bg - 45), crop, 255).astype(np.uint8)
        # headings are short: reading them at double size costs little and helps a lot
        crop = cv2.resize(crop, (crop.shape[1] * 2, crop.shape[0] * 2), interpolation=cv2.INTER_CUBIC)
        crops.append(crop)
        spans.append((y, y + crop.shape[0]))
        y += crop.shape[0] + gap
    width = max(c.shape[1] for c in crops)
    stack = np.full((y, width), 255, np.uint8)
    for crop, (a, b) in zip(crops, spans):
        stack[a:b, : crop.shape[1]] = crop
    res = ocr.ocr_image(stack)
    texts: dict[int, list[tuple[float, str]]] = {}
    for ol in res.lines:
        mid = ol.y + ol.h / 2
        for i, (a, b) in enumerate(spans):
            if a - 4 <= mid <= b + 4:
                texts.setdefault(i, []).append((ol.x, ol.text))
                break
    for i, ln in enumerate(cands):
        parts = texts.get(i)
        ln.text = " ".join(t for _, t in sorted(parts)) if parts else ""


def page_has_picture(page: pymupdf.Page) -> bool:
    area = abs(page.rect)
    for info in page.get_image_info():
        if abs(pymupdf.Rect(info["bbox"]) & page.rect) >= 0.3 * area:
            return True
    return False


def read_page(page: pymupdf.Page, page_no: int, extra_rot: int = 0) -> PageLines:
    """Text layer when it is clean; else Windows OCR of the heading-like lines."""
    if text_layer_is_clean(page):
        return read_text_layer(page, page_no, extra_rot)
    if page_has_picture(page):
        return read_picture(page, page_no, extra_rot)
    if page.get_text("words"):
        return read_text_layer(page, page_no, extra_rot)
    return PageLines(page_no, "empty")
