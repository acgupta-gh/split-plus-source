"""Where a part may begin part-way down a page: in a white gap between printed lines.

He places a line across a page in the parts editor (2.4). The line must never
sit on print, or one file would get the top of a line of text and the next file
its bottom. So the page is rendered (upright, as it will be exported: the turn
in force applied), the rows holding ink are found, and the line is moved to the
middle of the nearest white gap. Clicking ON a printed line moves it to the gap
just above or below (whichever is nearer); where there is no gap within reach
(a picture, a dense table) the line is refused and he is told why.

What counts as print (review of 9 Dec 2026):
- dark ink (under 140) always; and LIGHT ink too - grey or pastel print, anything
  clearly darker than the page's own paper (``ink_level``) - where it forms
  letter-sized marks (a grey "Note" line, a light-blue heading). Big light shapes
  (a tinted box or table, a large watermark across the page) stay as they were:
  a line may cross a tinted box between its lines of text.
- on a page with a text layer, every visible text line printed light (grey, pastel,
  see-through) is print as well, however faint its pixels, placed by the same
  transform the picture uses (the turn in force); dark text the picture shows exactly;
- a dark band down the left or right side of a scan over (nearly) the whole
  height is the binding shadow or the page edge, not a picture, whatever its width;
- a lone band of print at the foot is a page number / running foot only when it
  reads as a number, is narrow, carries a number set apart at one end, is two
  items far apart, or sits in the page's bottom margin; a heading standing alone
  at the foot of the body is body, so a line can go above it. A lone band at the
  top is a running head (a heading never stands that far above its text).

All positions are fractions (0-1) of the upright page height, 0 = the top, as
SubSection.start_y and the exporter's cut use them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import cv2
import numpy as np
import pymupdf

from .pagelines import render_gray, upright_matrix

DPI = 100                # enough to see every printed line; a page renders in ~30-120 ms
INK = 140                # darker than this is ink, always (as pagelines.ink_lines)
LIGHT_MAX = 200          # light ink: darker than the paper by PAPER_MARGIN, but never above this
PAPER_MARGIN = 45
LIGHT_TALL = 0.03        # a light mark taller than this share of the page is a box or watermark
LIGHT_MIN_PX = 4         # ... and one lower than this many pixels a hairline or scan line
MIN_GAP_PX = 3           # a white gap thinner than this (0.75 pt) is not a gap
EDGE = 0.03              # scanner shadows at the left / right edges are not print
SIDE_SHADOW = 0.25       # a dark band from a page side, at most this wide ...
SIDE_ROWS = 0.90         # ... dark in more than this share of the rows: binding shadow / page edge
REACH = 0.045            # how far (share of the page height) a click may be moved to a gap
LONE_BAND = 0.025        # a running head / page number: one band of print at most this tall ...
LONE_GAP = 0.04          # ... this far from the rest of the page's print
FOLIO_WIDE = 0.08        # a foot band this narrow (share of the width) is a page number
FOLIO_ITEM = 0.015       # items of a foot band are set apart by white this wide ...
FOLIO_NUM = 0.05         # ... and an end item this narrow is its page number
FOLIO_SPLIT = 0.25       # two items this far apart: a running foot (title + number)
FOOT_ZONE = 0.94         # a foot band starting below this is in the bottom margin
GLYPH_UP, GLYPH_DOWN = 0.78, 0.22   # a text line's print above / below its baseline, in em
LIGHT_TEXT = 100         # text this light or lighter (0-255) may be missed by the picture

_FOLIO = re.compile(r"^[\s\-–—|.()\[\]/•·]*(?:page|pg\.?|p\.)?\s*(?:[a-z]{1,3}[.\-]\s*)?"
                    r"(?:[0-9]+|[ivxlcdm]+)(?:\s*(?:of|/)\s*[0-9]+)?[\s\-–—|.()\[\]/•·]*$", re.I)


@dataclass
class Gaps:
    """The white gaps of one upright page: (top, bottom) fractions, top to bottom,
    and where the first and last ink of its body are (None: the page has no ink).
    A running head or a page number standing alone at the top or foot is not body:
    a line above the body is the top of the page, one below it the foot."""
    gaps: list[tuple[float, float]]
    first_ink: float | None
    last_ink: float | None
    rows: int                        # the rendered height in pixels (for tests)


@dataclass
class Snap:
    """Where a line goes: page and y (0 = the top of that page), or why it cannot."""
    ok: bool
    page: int = 0
    y: float = 0.0
    why: str = ""


@dataclass
class TextLine:
    """A visible text line of the page's text layer, in fractions of the upright page."""
    y0: float
    y1: float
    x0: float
    x1: float
    text: str
    light: bool = True               # printed light (the picture may miss it): its rows are print


def ink_level(img: np.ndarray) -> int:
    """Light ink is darker than this on this page: well under its paper (most of a
    page is paper), so paper texture and show-through on a scan stay white."""
    paper = float(np.percentile(img[::4, ::4], 90))
    return int(np.clip(paper - PAPER_MARGIN, INK, LIGHT_MAX))


def _ink(img: np.ndarray, light: int | None = None) -> np.ndarray:
    """Dark ink, plus light ink where it forms letter-sized marks."""
    dark = img < INK
    level = ink_level(img) if light is None else light
    if level > INK:
        H = img.shape[0]
        n, lab, st, _ = cv2.connectedComponentsWithStats((img < level).view(np.uint8), connectivity=8)
        h = st[:, cv2.CC_STAT_HEIGHT]
        keep = (h <= LIGHT_TALL * H) & (h >= LIGHT_MIN_PX)
        keep[0] = False                  # label 0: the paper
        dark |= keep[lab]
    return dark


def _ink_mask(img: np.ndarray, light: int | None = None) -> np.ndarray:
    """The ink of the page inside the side margins, without rules, borders and side shadows."""
    H, W = img.shape
    dark = _ink(img, light)
    a, b = int(W * EDGE), max(int(W * EDGE) + 1, int(W * (1 - EDGE)))
    dark = dark[:, a:b]
    # vertical rules and scan borders run through every row: they would hide every gap.
    # Only THIN runs of such columns are rules; a wide one is a picture, and a picture is
    # print - except a band from the page side down (nearly) the whole height: that is the
    # binding shadow or the page edge, however wide.
    tall = dark.mean(axis=0) > 0.45
    thin = max(2, int(0.012 * W))
    side = int(SIDE_SHADOW * W)
    x, n = 0, len(tall)
    while x < n:
        if not tall[x]:
            x += 1
            continue
        x0 = x
        while x < n and tall[x]:
            x += 1
        if x - x0 <= thin:
            dark[:, x0:x] = False
        elif (x0 == 0 or x == n) and x - x0 <= side and dark[:, x0:x].any(axis=1).mean() > SIDE_ROWS:
            dark[:, x0:x] = False
    return dark


def _rows_of(dark: np.ndarray) -> np.ndarray:
    # a speck or two of scan dust is not print
    return dark.sum(axis=1) >= max(2, int(0.002 * dark.shape[1]))


def ink_rows(img: np.ndarray, light: int | None = None) -> np.ndarray:
    """True for each pixel row of the page that carries print."""
    return _rows_of(_ink_mask(img, light))


def text_lines(page: pymupdf.Page, turn: int = 0) -> list[TextLine]:
    """The visible text lines of the page's text layer that run across the upright
    page, placed as on the picture (the turn in force applied). Hidden OCR text,
    white text and slanted or vertical text (watermarks, side labels) are left to
    the picture. Each line spans its glyphs only (baseline - 0.78 em to + 0.22 em),
    not the font's line box, which overlaps the next line in tightly set books."""
    m, W, H = upright_matrix(page, turn)
    out: list[TextLine] = []
    for b in page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        for ln in b.get("lines", []):
            dx, dy = ln["dir"]
            for s in ln["spans"]:
                text = s["text"].strip()
                alpha = int(s.get("alpha", 255))
                if not text or alpha == 0:
                    continue
                c = int(s.get("color", 0))
                lum = 0.299 * ((c >> 16) & 255) + 0.587 * ((c >> 8) & 255) + 0.114 * (c & 255)
                lum = 255 - (255 - lum) * alpha / 255          # see-through text looks lighter
                if lum >= 250:
                    continue
                ox, oy = s["origin"]
                p0, p1 = pymupdf.Point(ox, oy) * m, pymupdf.Point(ox + dx, oy + dy) * m
                if abs(p1.y - p0.y) > 0.05 * abs(p1.x - p0.x):      # not across the upright page
                    continue
                size = float(s["size"])
                x0, y0, x1, y1 = s["bbox"]
                along = [(px - ox) * dx + (py - oy) * dy for px in (x0, x1) for py in (y0, y1)]
                t0, t1 = min(along), max(along)
                ux, uy = dy, -dx            # 'up' from the baseline (y runs down the page)
                pts = [pymupdf.Point(ox + dx * t + ux * h, oy + dy * t + uy * h) * m
                       for t in (t0, t1) for h in (-GLYPH_DOWN * size, GLYPH_UP * size)]
                xs, ys = [p.x for p in pts], [p.y for p in pts]
                fy0, fy1 = max(0.0, min(ys) / H), min(1.0, max(ys) / H)
                fx0, fx1 = max(0.0, min(xs) / W), min(1.0, max(xs) / W)
                if fy1 > fy0 and fx1 > fx0:
                    out.append(TextLine(fy0, fy1, fx0, fx1, text, lum >= LIGHT_TEXT))
    return out


def _is_footer(dark: np.ndarray, r0: int, r1: int, lines: list[TextLine], H: int, W: int) -> bool:
    """Is the band of print in rows r0..r1 at the foot a page number / running foot
    (not body)? A heading alone at the foot of the body is not."""
    if r0 >= FOOT_ZONE * H:
        return True                      # in the bottom margin: a footer, whatever it says
    a, b = r0 / H, r1 / H
    texts = [ln for ln in lines if ln.y1 > a and ln.y0 < b]
    if texts and _FOLIO.match(" ".join(t.text for t in sorted(texts, key=lambda t: t.x0))):
        return True
    w = dark.shape[1]
    cols = dark[r0:r1].any(axis=0)
    off = int(W * EDGE)                  # the mask's first column is this page column
    for t in texts:
        c0, c1 = max(0, int(t.x0 * W) - off), min(w, int(np.ceil(t.x1 * W)) - off)
        if c1 > c0:
            cols[c0:c1] = True
    ink = np.nonzero(cols)[0]
    if ink.size == 0:
        return True
    if ink[-1] + 1 - ink[0] <= FOLIO_WIDE * W:
        return not texts                 # narrow: a page number, unless its text is a word
    # items: runs of print set apart by wide white ("Chapter title      117")
    breaks = np.nonzero(np.diff(ink) - 1 >= FOLIO_ITEM * W)[0]
    starts = np.concatenate(([ink[0]], ink[breaks + 1]))
    ends = np.concatenate((ink[breaks], [ink[-1]])) + 1
    if len(starts) < 2:
        return False
    if (ends[0] - starts[0]) <= FOLIO_NUM * W or (ends[-1] - starts[-1]) <= FOLIO_NUM * W:
        return True                      # a page number set apart at one end
    return int((starts[1:] - ends[:-1]).max()) >= FOLIO_SPLIT * W


def gaps_of(img: np.ndarray, lines: list[TextLine] | None = None) -> Gaps:
    lines = lines or []
    dark = _ink_mask(img)
    rows = _rows_of(dark)
    H = len(rows)
    for ln in lines:                 # dark text the picture shows exactly; light text by its glyph box
        if ln.light:
            rows[max(0, int(ln.y0 * H)): min(H, int(np.ceil(ln.y1 * H)))] = True
    ink = np.nonzero(rows)[0]
    if ink.size == 0:
        return Gaps([], None, None, H)
    out: list[tuple[float, float]] = []
    y = int(ink[0])
    last = int(ink[-1])
    while y <= last:
        if rows[y]:
            y += 1
            continue
        g0 = y
        while y <= last and not rows[y]:
            y += 1
        if y - g0 >= MIN_GAP_PX:
            out.append((g0 / H, y / H))
    first_ink, last_ink = ink[0] / H, (last + 1) / H
    if len(out) >= 2:
        a, b = out[0], out[-1]
        if a[0] - first_ink <= LONE_BAND and a[1] - a[0] >= LONE_GAP:
            first_ink = a[1]          # a running head alone at the top
            out = out[1:]
        if last_ink - b[1] <= LONE_BAND and b[1] - b[0] >= LONE_GAP \
                and _is_footer(dark, int(round(b[1] * H)), last + 1, lines, H, img.shape[1]):
            last_ink = b[0]           # a page number alone at the foot
            out = out[:-1]
    return Gaps(out, first_ink, last_ink, H)


def page_gaps(page: pymupdf.Page, turn: int = 0, dpi: int = DPI, clean=None) -> Gaps:
    """The gaps of a PDF page as it will be exported (turn = the quarter turn in force).

    clean: the cleaning step (RGB picture -> picture) when the page is cleaned in the
    export. Cleaning straightens a tilted scan, which moves its lines, so the gaps are
    then measured on the cleaned picture, turned first exactly as the export does. The
    text layer is not used then: the page goes out as that picture."""
    if clean is None:
        return gaps_of(render_gray(page, dpi, turn), text_lines(page, turn))
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, : pix.width * 3]
    img = img.reshape(pix.height, pix.width, 3)
    if turn % 360:
        img = np.rot90(img, k=-(turn % 360) // 90)
    out = np.asarray(clean(np.ascontiguousarray(img)))
    return gaps_of(_gray(out))


def _gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 3:
        img = cv2.cvtColor(np.ascontiguousarray(img[:, :, :3]), cv2.COLOR_RGB2GRAY)
    return np.ascontiguousarray(img)


SETTLE_WIDTH = 850       # an exported picture is measured at about 100 dpi (A4 width), as the editor


def settle_cut(img: np.ndarray, y: float, reach: float = REACH) -> float:
    """Where the export cuts a picture it has just made (a cleaned page): y itself when
    that row is white, else the middle of the nearest white gap within reach (the line
    was placed on the page as measured, and straightening may have moved its print a
    little), else y. Both parts of a cut page call this with the same picture and the
    same y, so they meet at the same row: nothing is lost, nothing is repeated."""
    if not 0.0 < y < 1.0:
        return y
    gray = _gray(img)
    h, w = gray.shape
    if w > SETTLE_WIDTH:
        gray = cv2.resize(gray, (SETTLE_WIDTH, max(8, int(round(h * SETTLE_WIDTH / w)))),
                          interpolation=cv2.INTER_AREA)
    g = gaps_of(gray)
    if g.first_ink is None or y <= g.first_ink or (g.last_ink is not None and y >= g.last_ink):
        return y
    best: tuple[float, float] | None = None
    for a, b in g.gaps:
        if a <= y <= b:
            return y
        d = a - y if y < a else y - b
        if d <= reach and (best is None or d < best[0]):
            best = (d, (a + b) / 2)
    return best[1] if best is not None else y


def snap(g: Gaps, y: float, reach: float = REACH) -> tuple[float | None, str]:
    """The y a line placed at y goes to on this page, or (None, why).

    Above the first print: the top of the page (0.0). Below the last print: 1.0
    (the caller turns that into the top of the next page). In a gap: its middle.
    On print: the middle of the nearest gap within reach."""
    y = min(1.0, max(0.0, float(y)))
    if g.first_ink is None or y <= g.first_ink:
        return 0.0, ""
    if g.last_ink is not None and y >= g.last_ink:
        return 1.0, ""
    best: tuple[float, float] | None = None
    for a, b in g.gaps:
        if a <= y <= b:
            return (a + b) / 2, ""
        d = a - y if y < a else y - b
        if d <= reach and (best is None or d < best[0]):
            best = (d, (a + b) / 2)
    if best is not None:
        return best[1], ""
    return None, ("That is on print, with no white space between lines near it "
                  "(a picture or a table?). Put the line in a white gap between printed lines.")
