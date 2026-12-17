"""The CLEAN fix: straighten, whiten black scanner borders, even out levels.

`clean_page(img)` takes a uint8 gray or BGR (or BGRA) picture of one page at
any resolution and returns the same shape and type. It never crops: the
canvas keeps its size, borders are painted paper-coloured rather than cut
off, and a deskew that would push ink past the edge is skipped.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from . import measure as M

_ANALYSE_WIDTH = 900          # measure on a copy about this wide (~100 dpi A4)
MIN_DESKEW_DEG = 0.3          # smaller tilts are invisible; leave the pixels alone
MAX_DESKEW_DEG = 10.0         # bigger "tilts" are more likely a mis-measure


def clean_page(img: np.ndarray, *, deskew: bool = True, borders: bool = True,
               levels: bool = True) -> np.ndarray:
    if img.dtype != np.uint8 or img.ndim not in (2, 3):
        raise ValueError("clean_page needs a uint8 gray or BGR image")
    alpha = None
    work = img
    if img.ndim == 3 and img.shape[2] == 4:
        alpha = img[:, :, 3].copy()
        work = img[:, :, :3]
    out = work.copy()
    gray = M.to_gray(out)
    h, w = gray.shape
    scale = min(1.0, _ANALYSE_WIDTH / float(w))
    small = cv2.resize(gray, (max(8, int(w * scale)), max(8, int(h * scale))), interpolation=cv2.INTER_AREA) if scale < 1 else gray.copy()
    sdpi = 100.0 * small.shape[1] / 827.0     # nominal: an A4 page this wide

    border = M.dark_border_mask(small, sdpi) if borders else np.zeros_like(small)
    sel = small[border == 0] if border.any() else small
    paper = float(np.percentile(sel[::3], 90)) if sel.size else 255.0
    ink = float(np.percentile(sel[::3], 0.5)) if sel.size else 0.0
    paper_colour = _paper_colour(out, gray, paper)

    if border.any():
        big = cv2.resize(border, (w, h), interpolation=cv2.INTER_NEAREST) > 0
        out[big] = paper_colour
        gray = M.to_gray(out)
        small[border > 0] = int(round(paper))

    if deskew:
        mask = M.ink_mask(small, paper, ink)
        c = M.content(mask, sdpi)
        if c.ink >= 0.002:
            x0, y0, x1, y1 = c.bbox
            sh, sw = mask.shape
            crop = mask[int(y0 * sh):int(math.ceil(y1 * sh)), int(x0 * sw):int(math.ceil(x1 * sw))]
            angle, best, base = M.line_sweep(crop, max_deg=MAX_DESKEW_DEG)
            if (MIN_DESKEW_DEG <= abs(angle) <= MAX_DESKEW_DEG and base > 0 and best / base >= 1.05
                    and _fits_after_turn(c.bbox, w, h, angle)):
                mat = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
                fill = paper_colour if np.ndim(paper_colour) else int(paper_colour)
                bv = tuple(int(v) for v in np.atleast_1d(fill)) if out.ndim == 3 else int(fill)
                out = cv2.warpAffine(out, mat, (w, h), flags=cv2.INTER_LINEAR,
                                     borderMode=cv2.BORDER_CONSTANT, borderValue=bv)

    if levels:
        lo, hi = ink, paper
        span = hi - lo
        # stretch only when it helps and stays gentle: grey paper, or ink so
        # grey that the darkest marks on the page are lighter than mid-dark
        if span >= 40 and (hi < 235 or lo > 90) and 255.0 / span <= 4.0:
            lut = np.clip((np.arange(256, dtype=np.float32) - lo) * (255.0 / span), 0, 255).astype(np.uint8)
            out = cv2.LUT(out, lut)

    if alpha is not None:
        out = np.dstack([out, alpha])
    return out


def _paper_colour(img: np.ndarray, gray: np.ndarray, paper: float):
    if img.ndim == 2:
        return int(round(paper))
    sel = gray >= paper - 8
    if sel.sum() < 50:
        return np.array([int(round(paper))] * 3, dtype=np.uint8)
    return np.median(img[sel][::7], axis=0).astype(np.uint8)


def _fits_after_turn(bbox, w: int, h: int, angle: float) -> bool:
    """Would the ink's bounding box stay on the canvas after turning?"""
    x0, y0, x1, y1 = bbox
    pts = np.array([[x0 * w, y0 * h], [x1 * w, y0 * h], [x0 * w, y1 * h], [x1 * w, y1 * h]], dtype=np.float64)
    mat = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
    moved = pts @ mat[:, :2].T + mat[:, 2]
    return bool((moved[:, 0] >= 0).all() and (moved[:, 0] <= w).all() and (moved[:, 1] >= 0).all() and (moved[:, 1] <= h).all())


def turn_by(img: np.ndarray, degrees: float) -> np.ndarray:
    """His hand straightening ("Straighten by hand"): the picture turned `degrees`
    COUNTER-clockwise (positive = anticlockwise, as getRotationMatrix2D and skew_deg)
    about its middle, on a canvas of the same size; the corners it uncovers are filled
    with the paper's own colour (the median of its light pixels, as the cleaner fills).
    Gray (H, W) or colour (H, W, 3); same shape and type back. 0 = the picture itself."""
    if not degrees or img.size == 0:
        return img
    if img.dtype != np.uint8 or img.ndim not in (2, 3):
        raise ValueError("turn_by needs a uint8 gray or colour image")
    gray = M.to_gray(img) if img.ndim == 3 else img
    paper = float(np.percentile(gray[::3, ::3], 90))
    fill = _paper_colour(img, gray, paper)
    bv = tuple(int(v) for v in np.atleast_1d(fill)) if img.ndim == 3 else int(fill)
    h, w = gray.shape
    mat = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), float(degrees), 1.0)
    return cv2.warpAffine(np.ascontiguousarray(img), mat, (w, h), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=bv)
