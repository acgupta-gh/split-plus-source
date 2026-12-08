"""Measurements on one page image: pure functions on numpy arrays, no PDF.

Conventions used everywhere in splitplus.quality:
- Images are uint8, gray (H, W) or BGR (H, W, 3). Dark = ink, light = paper.
- `skew_deg` is the angle to turn the picture COUNTER-clockwise (OpenCV's
  getRotationMatrix2D sign) to make its text lines level.
- Rotation fixes are CLOCKWISE degrees (0/90/180/270) to add to the page, as
  PyMuPDF's page.set_rotation counts them.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np


def to_gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 2:
        return img
    if img.shape[2] == 4:
        return cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def levels(gray: np.ndarray) -> tuple[float, float]:
    """(paper, ink): the paper brightness and the darkest real ink level.

    Paper = 90th percentile (most of a page is paper); ink = 0.5th percentile.
    Read from a subsample, so it costs well under a millisecond.
    """
    sub = gray[::3, ::3]
    paper = float(np.percentile(sub, 90))
    ink = float(np.percentile(sub, 0.5))
    return paper, ink


def ink_threshold(paper: float, ink: float) -> float:
    """Gray level below which a pixel counts as ink.

    At least 45 levels darker than the paper (so show-through from the back of
    the sheet and paper grain do not count) and at least halfway to the
    darkest ink on the page.
    """
    return paper - max(45.0, 0.5 * (paper - ink))


def ink_mask(gray: np.ndarray, paper: float, ink: float) -> np.ndarray:
    return (gray < ink_threshold(paper, ink)).astype(np.uint8)


# ---------------------------------------------------------------- borders

def dark_border_mask(gray: np.ndarray, dpi: float) -> np.ndarray:
    """Mask (uint8 0/1) of black scanner borders.

    Per page edge: the run of solid black from the edge inwards, kept when it
    is shallow (<= 12 % of the page) along at least 20 % of that edge, and
    featureless. Text strokes vanish under the opening; a printed dark bar
    touching the edge (a header band with white words in it) has light holes
    inside its outline and is left alone; pictures do not hug an edge.
    """
    h, w = gray.shape
    dark = (gray < 80).astype(np.uint8)
    k = max(3, int(round(dpi / 10))) | 1  # ~2.5 mm, odd so the opening cannot shift
    opened = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((k, k), np.uint8)) > 0
    light = gray >= 80            # anything not black counts as a hole
    mask = np.zeros((h, w), dtype=bool)
    depths = {}
    # each view puts the edge at column 0: (view of opened, view of light, view of mask)
    dkb = dark > 0
    views = {
        "left": (opened, light, mask, dkb),
        "right": (opened[:, ::-1], light[:, ::-1], mask[:, ::-1], dkb[:, ::-1]),
        "top": (opened.T, light.T, mask.T, dkb.T),
        "bottom": (opened[::-1, :].T, light[::-1, :].T, mask[::-1, :].T, dkb[::-1, :].T),
    }
    for side, (op, li, mk, dk) in views.items():
        length, inward = op.shape
        limit = int(0.12 * inward)
        if limit < 2:
            continue
        band = op[:, : limit + 1]
        # depth = how far solid black runs in from the edge on each line
        depth = np.where(band.all(axis=1), limit + 1, np.argmin(band, axis=1))
        valid = (depth > 0) & (depth <= limit)
        if valid.sum() < 0.2 * length:
            continue
        # lines far deeper than usual are a corner or a picture, not this edge
        valid &= depth <= max(3.0, 2.5 * float(np.median(depth[valid])))
        if valid.sum() < 0.2 * length:
            continue
        if valid.mean() >= 0.95 and float(np.std(depth[valid])) < 0.75:
            continue        # a perfect band along the whole edge: page design, not a scan edge
        d = np.where(valid, depth, 0)
        win = max(3, length // 50)
        env = np.array([d[max(0, i - win):i + win + 1].max() for i in range(length)]) if length < 6000 else d
        cols = np.arange(limit + 1)[None, :]
        inside = cols < (env[:, None] - 1)     # the last, anti-aliased pixel is fringe
        if inside.sum() == 0:
            continue
        if float(li[:, : limit + 1][inside].mean()) > 0.02:
            continue        # light holes inside: printed, not the scanner lid
        # a printed bar carries on past a white letter; the lid's black stops
        # at the paper, which then stays clear for at least a millimetre or so
        r = max(2, int(round(dpi * 0.06)))
        rows = np.nonzero(valid)[0]
        ends = depth[rows]
        resumes = np.zeros(rows.size, dtype=bool)
        for off in range(2, r + 1):
            resumes |= dk[rows, np.minimum(ends + off, inward - 1)]
        if float(resumes.mean()) > 0.10:
            continue
        mk[:, : limit + 1] |= cols < d[:, None]
        depths[side] = int(d.max())
    if not mask.any():
        return np.zeros((h, w), dtype=np.uint8)
    # corners where two borders meet
    for (sy, sx) in (("top", "left"), ("top", "right"), ("bottom", "left"), ("bottom", "right")):
        if sy in depths and sx in depths:
            ys = slice(0, depths[sy]) if sy == "top" else slice(h - depths[sy], h)
            xs = slice(0, depths[sx]) if sx == "left" else slice(w - depths[sx], w)
            mask[ys, xs] |= opened[ys, xs]
    # take in the grey fringe the opening shaved off
    grow = max(2, k // 2)
    m8 = mask.astype(np.uint8)
    grown = cv2.dilate(m8, np.ones((2 * grow + 1, 2 * grow + 1), np.uint8)) & (gray < 160).astype(np.uint8)
    return grown | m8


# ---------------------------------------------------------------- skew / axis

def _proj_score(ys: np.ndarray, xs: np.ndarray, tan: float, length: int) -> float:
    rows = np.round(ys - xs * tan).astype(np.int64)
    rows -= rows.min()
    counts = np.bincount(rows)
    m = counts.mean()
    if m <= 0:
        return 0.0
    return float(counts.var() / (m * m))


def line_sweep(mask: np.ndarray, max_deg: float = 12.0) -> tuple[float, float, float]:
    """Find the angle that makes rows of ink line up best.

    Returns (skew_deg, best_score, score_at_0). Score is the normalised
    variance of the row projection (high = crisp text lines with clean gaps).
    """
    ys, xs = np.nonzero(mask)
    if ys.size < 50:
        return 0.0, 0.0, 0.0
    if ys.size > 60000:  # subsample big masks; the score is a ratio
        idx = np.random.default_rng(0).choice(ys.size, 60000, replace=False)
        ys, xs = ys[idx], xs[idx]
    ys = ys.astype(np.float64)
    xs = xs.astype(np.float64) - mask.shape[1] / 2.0
    base = _proj_score(ys, xs, 0.0, mask.shape[0])
    best_a, best_s = 0.0, base
    for a in np.arange(-max_deg, max_deg + 0.01, 1.0):
        s = _proj_score(ys, xs, math.tan(math.radians(a)), mask.shape[0])
        if s > best_s:
            best_a, best_s = float(a), s
    centre = best_a
    for a in np.arange(centre - 0.9, centre + 0.91, 0.1):
        s = _proj_score(ys, xs, math.tan(math.radians(a)), mask.shape[0])
        if s > best_s:
            best_a, best_s = float(a), s
    # rows = y - x*tan(a) levels lines that drop to the right by angle a;
    # turning the picture counter-clockwise by a straightens them.
    return round(best_a, 1), best_s, base


# ---------------------------------------------------------------- up / down

def updown_score(mask: np.ndarray, dpi: float) -> tuple[float, int, int]:
    """Ascender/descender test on a mask whose text lines are horizontal.

    In Latin text far more letters reach above the x-height (b d f h k l t,
    capitals, digits, i-dots) than drop below the baseline (g j p q y). So in
    an upright line there is more ink above the core band than below it.
    Returns (score, lines_up, lines_down): score in [-1, 1], positive =
    upright, negative = upside down; the counts are lines that voted.
    """
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if n < 20:
        return 0.0, 0, 0
    hs = stats[1:, cv2.CC_STAT_HEIGHT]
    ws = stats[1:, cv2.CC_STAT_WIDTH]
    areas = stats[1:, cv2.CC_STAT_AREA]
    lo_h, hi_h = 0.03 * dpi, 0.30 * dpi
    glyph = (hs >= lo_h) & (hs <= hi_h) & (ws <= 8 * hs) & (areas >= 4)
    if glyph.sum() < 20:
        return 0.0, 0, 0
    keep = np.concatenate([[False], glyph])
    gmask = keep[labels].astype(np.uint8)
    hx = float(np.median(hs[glyph]))
    kw = max(3, int(round(1.6 * hx)))
    smear = cv2.morphologyEx(gmask, cv2.MORPH_CLOSE, np.ones((1, kw), np.uint8))
    m2, _, lstats, _ = cv2.connectedComponentsWithStats(smear, connectivity=8)
    up = down = 0
    tot_a = tot_d = 0.0
    for i in range(1, m2):
        x, y, bw, bh, _area = lstats[i]
        if bw < 6 * hx or bh < 0.8 * hx or bh > 2.6 * hx:
            continue
        prof = gmask[y:y + bh, x:x + bw].sum(axis=1).astype(np.float64)
        pk = prof.max()
        if pk < 3:
            continue
        core = np.nonzero(prof >= 0.5 * pk)[0]
        top, bot = core[0], core[-1]
        if bot - top < 2:
            continue
        a = prof[:top].sum()
        d = prof[bot + 1:].sum()
        tot_a += a
        tot_d += d
        if a > 1.4 * d + 2:
            up += 1
        elif d > 1.4 * a + 2:
            down += 1
    tot = tot_a + tot_d
    if tot <= 0:
        return 0.0, up, down
    return float((tot_a - tot_d) / tot), up, down


def updown_confidence(score: float, up: int, down: int) -> tuple[int, float]:
    """(0 or 180, confidence 0-1) from an updown_score result."""
    votes = up + down
    if votes < 4:
        return 0, 0.0
    lead = abs(up - down) / votes          # 0 = split vote, 1 = unanimous
    weight = min(1.0, votes / 12.0)        # few lines = less sure
    conf = round(lead * weight * min(1.0, abs(score) / 0.25), 3)
    return (0 if up >= down else 180), conf


# ---------------------------------------------------------------- content

@dataclass
class Content:
    ink: float          # fraction of the page that is ink (borders excluded)
    clusters: int       # separate ink groups bigger than dust
    bbox: tuple[float, float, float, float]   # x0, y0, x1, y1 as page fractions
    small_mark_only: bool   # all ink is one small mark near top/bottom


def content(mask: np.ndarray, dpi: float) -> Content:
    h, w = mask.shape
    speck = max(3, int((dpi / 100.0) ** 2 * 4))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if n <= 1:
        return Content(0.0, 0, (0.0, 0.0, 0.0, 0.0), False)
    areas = stats[1:, cv2.CC_STAT_AREA]
    real = areas >= speck
    if not real.any():
        return Content(0.0, 0, (0.0, 0.0, 0.0, 0.0), False)
    keep = np.concatenate([[False], real])
    cm = keep[labels].astype(np.uint8)
    ink = float(areas[real].sum()) / (h * w)
    # group nearby glyphs into clusters (~4 mm reach)
    r = max(3, int(dpi * 0.16))
    grouped = cv2.dilate(cm, np.ones((r, 2 * r), np.uint8))
    g, _, gstats, _ = cv2.connectedComponentsWithStats(grouped, connectivity=8)
    gs = gstats[1:]
    x0 = gs[:, 0].min() / w
    y0 = gs[:, 1].min() / h
    x1 = (gs[:, 0] + gs[:, 2]).max() / w
    y1 = (gs[:, 1] + gs[:, 3]).max() / h
    small_mark = False
    if g - 1 == 1:
        bx, by, bw, bh = gs[0, 0], gs[0, 1], gs[0, 2], gs[0, 3]
        cy = (by + bh / 2) / h
        small_mark = bool(bw <= 0.22 * w and bh <= 0.06 * h and (cy <= 0.15 or cy >= 0.85))
    return Content(ink, int(g - 1), (round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)), small_mark)


def has_gutter(mask: np.ndarray) -> bool:
    """True if a wide page holds two pages side by side: an empty vertical
    band near the middle with plenty of ink on both sides."""
    h, w = mask.shape
    cols = mask.sum(axis=0).astype(np.float64)
    total = cols.sum()
    if total <= 0:
        return False
    mid = cols[int(0.40 * w):int(0.60 * w)]
    band = max(3, int(0.02 * w))
    if mid.size < band:
        return False
    run = np.convolve(mid, np.ones(band), mode="valid")
    left = cols[:w // 2].sum() / total
    return bool(run.min() <= 0.002 * total and 0.25 <= left <= 0.75)


def sharpness(gray: np.ndarray, mask: np.ndarray, paper: float, ink: float) -> float:
    """Edge sharpness around the ink, scaled by the page's own contrast, so a
    grey but crisp scan scores like a black-on-white one. ~1 = crisp."""
    span = max(20.0, paper - ink)
    lap = cv2.Laplacian(gray, cv2.CV_32F)
    near = cv2.dilate(mask, np.ones((3, 3), np.uint8)) > 0
    if near.sum() < 200:
        return -1.0
    return round(float(np.abs(lap[near]).mean()) / span, 3)
