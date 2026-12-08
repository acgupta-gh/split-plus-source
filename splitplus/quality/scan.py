"""Scan audit, worker side: the extra measurements one page needs for the
missing / duplicate / wrong-order check and the bad-scan flags.

Runs inside the page-check workers right after page.analyse_image, on the
picture already decoded there (decoding the scan is most of the cost), so the
audit adds no second pass over the file. Everything here measures ONE page
and returns plain numbers; audit.py compares pages with each other and with
the book's own norm.

The page is first turned the way the quality pass thinks is upright (OCR of
an upside-down page gives garbage). Then:
- page-number candidates from the header and footer strips: the PDF's own
  text layer when it reads upright, else Windows OCR of the strips (a second
  OCR on a black-and-white version when the first finds nothing: numbers
  printed on a dotted band are missed otherwise);
- a small content picture (for duplicate pages), kept off the dataclass
  fields so the report stays plain JSON;
- edge sharpness, typical ink contrast, text clipped at an edge, a straight
  cut through the text (half-scanned), large solid dark areas, and a soft
  dark shadow (book spine).
"""
from __future__ import annotations

import re

import cv2
import numpy as np

from . import measure as M

STRIP = 0.12            # header / footer zone, share of the page height
SIG_W, SIG_H = 48, 64   # duplicate-page picture, cells

_PUNCT = "()[]{}|-–—.,:;'\"‘’“”•*_~<>/\\!"
_ARABIC = re.compile(r"^\d{1,4}$")
_CHAP_PAGE = re.compile(r"^(\d{1,2})\s?[.\-–]\s?(\d{1,3})$")
_ROMAN = re.compile(r"^(?=[ivxlc]+$)(c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$", re.I)
_RV = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}


# ------------------------------------------------------------ page numbers

def roman_value(tok: str) -> int:
    """Value of a valid lower/upper-case roman numeral up to 399, else 0."""
    t = tok.lower()
    if not t or not _ROMAN.match(t):
        return 0
    total = 0
    for i, ch in enumerate(t):
        v = _RV[ch]
        total += -v if i + 1 < len(t) and _RV[t[i + 1]] > v else v
    return total


def number_token(raw: str) -> tuple[str, int] | None:
    """('a', n) arabic, ('c<chapter>', n) chapter-page like 15.30, ('r', n)
    roman, or None. Surrounding brackets and dashes are ignored: '( 68)',
    '- 68 -', '68.' and '[68]' all read 68."""
    t = raw.strip().strip(_PUNCT).strip()
    if not t:
        return None
    if _ARABIC.match(t):
        v = int(t)
        return ("a", v) if 0 < v <= 3000 else None
    m = _CHAP_PAGE.match(t)
    if m:
        c, v = int(m.group(1)), int(m.group(2))
        return (f"c{c}", v) if c > 0 and v > 0 else None
    if len(t) <= 7:
        v = roman_value(t)
        if 0 < v <= 80:
            return ("r", v)
    return None


def _zone(xc: float) -> str:
    return "L" if xc < 0.35 else ("R" if xc > 0.65 else "C")


def candidates_from_lines(lines, width: float, strip: str) -> list[tuple[str, int, str]]:
    """Page-number candidates from text lines of a header ('T') or footer
    ('B') strip. `lines` = [(y_centre, height, [(text, x0, x1), ...])] in
    the strip's pixels, each word list left to right.

    A page number sits in the line nearest the page edge (the running header
    or footer), at the start or end of that line or alone on it.
    Returns [(kind, value, key)] with key = strip + zone (L / C / R).
    """
    lines = [ln for ln in lines if ln[2]]
    if not lines:
        return []
    hs = sorted(ln[1] for ln in lines)
    lh = max(1.0, hs[len(hs) // 2])
    if strip == "T":
        edge = min(ln[0] for ln in lines)
        near = [ln for ln in lines if ln[0] <= edge + 1.5 * lh]
    else:
        edge = max(ln[0] for ln in lines)
        near = [ln for ln in lines if ln[0] >= edge - 1.5 * lh]
    out = []
    for _y, _h, words in near:
        real = [w for w in words if w[0].strip(_PUNCT).strip()]
        if not real:
            continue
        picks = real if len(real) <= 3 else [real[0], real[-1]]
        for text, x0, x1 in picks:
            nt = number_token(text)
            if nt:
                out.append((nt[0], nt[1], strip + _zone((x0 + x1) / 2.0 / max(1.0, width))))
    return out


def text_layer_candidates(page) -> list[tuple[str, int, str]] | None:
    """Candidates from the PDF's own text layer, in the page as displayed.
    None when the layer has no words in either strip (then OCR is tried)."""
    import pymupdf

    try:
        words = page.get_text("words")
    except Exception:  # noqa: BLE001 - a broken text layer is simply "no text"
        return None
    if not words:
        return None
    rect = page.rect
    W, H = rect.width, rect.height
    mat = page.rotation_matrix
    groups: dict[tuple, list] = {}
    for x0, y0, x1, y1, t, b, ln, _n in words:
        r = pymupdf.Rect(x0, y0, x1, y1) * mat if page.rotation else pymupdf.Rect(x0, y0, x1, y1)
        yc = (r.y0 + r.y1) / 2.0
        if yc < STRIP * H:
            s = "T"
        elif yc > (1 - STRIP) * H:
            s = "B"
        else:
            continue
        groups.setdefault((s, b, ln), []).append((t, r.x0, r.x1, yc, r.height))
    if not groups:
        return None
    out = []
    for s in ("T", "B"):
        lines = []
        for (gs, _b, _l), ws in groups.items():
            if gs != s:
                continue
            ws.sort(key=lambda w: w[1])
            lines.append((sum(w[3] for w in ws) / len(ws), max(w[4] for w in ws), [(w[0], w[1], w[2]) for w in ws]))
        out += candidates_from_lines(lines, W, s)
    return out


def _ocr_lines(img: np.ndarray):
    from ..ocr import ocr_image

    res = ocr_image(np.ascontiguousarray(img))
    out = []
    for ln in res.lines:
        ws = sorted(ln.words, key=lambda w: w.x)
        out.append((ln.y + ln.h / 2.0, ln.height, [(w.text, w.x, w.x + w.w) for w in ws]))
    return out


def ocr_candidates(up: np.ndarray, ink_thr: float) -> list[tuple[str, int, str]]:
    """OCR the header and footer strips of an upright page picture."""
    h, w = up.shape
    k = int(STRIP * h)
    strips = (("T", up[:k]), ("B", up[h - k:]))
    out: list = []
    plain = []
    for s, img in strips:
        if not (img < ink_thr).any():
            continue
        plain.append((s, img))
        out += candidates_from_lines(_ocr_lines(img), w, s)
    if not out:
        # numbers printed on a dotted (halftone) band: OCR sees them only once
        # the band is turned white
        for s, img in plain:
            bw = np.where(img < min(ink_thr, 140), 0, 255).astype(np.uint8)
            out += candidates_from_lines(_ocr_lines(bw), w, s)
    if not out:
        # a short number alone in a wide empty strip ("(iv)" in a footer) is
        # often skipped: read just the outermost line, twice the size
        for s, img in plain:
            rows = np.nonzero((img < ink_thr).any(axis=1))[0]
            if rows.size == 0:
                continue
            band_h = max(20, int(0.05 * h))
            if s == "T":
                y0 = max(0, int(rows[0]) - 8)
                band = img[y0:y0 + band_h]
            else:
                y1 = min(img.shape[0], int(rows[-1]) + 8)
                band = img[max(0, y1 - band_h):y1]
            big = cv2.resize(band, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
            big = cv2.copyMakeBorder(big, 30, 30, 0, 0, cv2.BORDER_CONSTANT, value=255)
            out += candidates_from_lines(_ocr_lines(big), 2 * w, s)
    return out


# ------------------------------------------------------------ helpers

def audit_turn(m) -> int:
    """Clockwise turn that makes the page upright, as far as the quality pass
    is sure (unsure = leave as is)."""
    from .decide import AUTO_ROTATE_90, AUTO_ROTATE_180, _text_rotation

    t = _text_rotation(m)
    if t is not None:
        return t
    r, c = m.image_rotation, m.image_rotation_conf
    if r == 180 and c >= AUTO_ROTATE_180:
        return 180
    if r in (90, 270) and c >= AUTO_ROTATE_90:
        return r
    return 0


def turn(img: np.ndarray, deg: int) -> np.ndarray:
    if deg == 90:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    if deg == 180:
        return cv2.rotate(img, cv2.ROTATE_180)
    if deg == 270:
        return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return img


def signature(small_up: np.ndarray, small_mask: np.ndarray) -> np.ndarray | None:
    """The page's content (cropped to its ink) shrunk to SIG_W x SIG_H cells
    of darkness: two scans of one page match closely wherever they sit on the
    glass; different pages do not."""
    ys, xs = np.nonzero(small_mask)
    if ys.size < 200:
        return None
    y0, y1 = np.percentile(ys, [0.2, 99.8]).astype(int)
    x0, x1 = np.percentile(xs, [0.2, 99.8]).astype(int)
    if y1 - y0 < 20 or x1 - x0 < 20:
        return None
    crop = 255 - small_up[y0:y1 + 1, x0:x1 + 1]
    return cv2.resize(crop, (SIG_W, SIG_H), interpolation=cv2.INTER_AREA).astype(np.uint8)


def print_quality(up: np.ndarray, gmask: np.ndarray, paper: float) -> tuple[float, float]:
    """(edge sharpness, ink contrast) measured on LETTERS printed on clean
    paper only: text on a dotted tint box, pictures and rules would look soft
    or grey however good the scan. Sharpness = median gradient across the
    letters' edges per level of contrast: crisp print goes from ink to paper
    within a pixel or two, a blurred scan takes several. Both are compared
    only with the book's own pages. (-1, 0) when there is too little text."""
    near_paper = cv2.dilate(up, np.ones((5, 5), np.uint8)) >= paper - 25
    er = cv2.erode(gmask, np.ones((3, 3), np.uint8))
    edge = (gmask > 0) & (er == 0) & near_paper
    if edge.sum() < 1500:
        return -1.0, 0.0
    core = (gmask > 0) & cv2.dilate(near_paper.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    ink = float(np.median(up[core][::2]))
    span = max(20.0, paper - ink)
    gx = cv2.Sobel(up, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(up, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    # the edge pixels sit on the ink side; the steepest step is one pixel out
    mag = cv2.dilate(mag, np.ones((3, 3), np.uint8))
    return round(float(np.median(mag[edge])) / (4.0 * span), 4), round(paper - ink, 1)


def _glyph_stats(mask: np.ndarray, dpi: float):
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    st = stats[1:]
    if st.size == 0:
        return st, np.zeros(0, bool), labels
    hs, ws = st[:, cv2.CC_STAT_HEIGHT], st[:, cv2.CC_STAT_WIDTH]
    glyph = (hs >= 0.035 * dpi) & (hs <= 0.35 * dpi) & (ws <= 0.6 * dpi) & (st[:, cv2.CC_STAT_AREA] >= 6)
    return st, glyph, labels


def _distinct(vals: np.ndarray, gap: float) -> int:
    if vals.size == 0:
        return 0
    v = np.sort(vals)
    return int(1 + (np.diff(v) > gap).sum())


def edge_cut(st, glyph, shape, dpi: float, frame: int = 2) -> dict[str, int]:
    """Per side, how many separate text lines (left/right) or letters
    (top/bottom) have glyphs touching the very edge of the picture: printed
    text never does unless the scan cut it off."""
    h, w = shape
    out = {}
    if st.size == 0:
        return out
    x, y = st[:, 0], st[:, 1]
    bw, bh = st[:, 2], st[:, 3]
    g = glyph
    med_h = float(np.median(bh[g])) if g.any() else 0.08 * dpi
    sides = {
        "left": g & (x <= frame),
        "right": g & (x + bw >= w - frame),
        "top": g & (y <= frame),
        "bottom": g & (y + bh >= h - frame),
    }
    for side, sel in sides.items():
        if not sel.any():
            continue
        if side in ("left", "right"):
            n = _distinct((y[sel] + bh[sel] / 2.0), 0.6 * med_h)
        else:
            n = _distinct((x[sel] + bw[sel] / 2.0), 0.3 * med_h)
        if n:
            out[side] = n
    return out


def straight_cut(st, glyph, shape, dpi: float) -> tuple[str, int]:
    """A side where the content stops at a straight line through the text,
    with a wide empty area beyond it: the sheet was only partly scanned.
    Natural text ends with whole letters (descenders below the last line);
    a cut leaves many letters ending exactly on one line, shorter than
    usual. Returns (side, letters on the cut) or ('', 0)."""
    h, w = shape
    if st.size == 0 or glyph.sum() < 40:
        return "", 0
    big = st[:, cv2.CC_STAT_AREA] >= 6
    med_h, med_w = float(np.median(st[glyph, 3])), float(np.median(st[glyph, 2]))
    # cut letters can be too short to pass as glyphs: take every small mark
    g = big & (st[:, 3] <= 0.35 * dpi) & (st[:, 2] <= 0.6 * dpi)
    x, y, bw, bh = st[g, 0], st[g, 1], st[g, 2], st[g, 3]
    ax, ay = st[big, 0], st[big, 1]
    ax1, ay1 = ax + st[big, 2], ay + st[big, 3]
    X0, Y0, X1, Y1 = int(ax.min()), int(ay.min()), int(ax1.max()), int(ay1.max())
    best = ("", 0)
    tests = {
        "bottom": ((h - Y1) / h, y + bh >= Y1 - 1, bh, med_h, x + bw / 2.0),
        "top": (Y0 / h, y <= Y0 + 1, bh, med_h, x + bw / 2.0),
        "right": ((w - X1) / w, x + bw >= X1 - 1, bw, med_w, y + bh / 2.0),
        "left": (X0 / w, x <= X0 + 1, bw, med_w, y + bh / 2.0),
    }
    # long non-letter marks (ruled lines, frames, table borders) along a side
    # mean the content ends on a printed line, not a cut
    lng = ~glyph & big
    lx, ly, lw, lh = st[lng, 0], st[lng, 1], st[lng, 2], st[lng, 3]
    ruled = {
        "bottom": bool(((ly + lh >= Y1 - 4) & (lw >= 0.3 * w)).any()),
        "top": bool(((ly <= Y0 + 4) & (lw >= 0.3 * w)).any()),
        "right": bool(((lx + lw >= X1 - 4) & (lh >= 0.3 * h)).any()),
        "left": bool(((lx <= X0 + 4) & (lh >= 0.3 * h)).any()),
    }
    for side, (empty, flush, size, med, along) in tests.items():
        if empty < 0.18 or not flush.any() or ruled[side]:
            continue
        n = _distinct(along[flush], 0.3 * med_h if side in ("top", "bottom") else 0.6 * med_h)
        if n >= 12 and float(np.median(size[flush])) < 0.55 * med:
            if n > best[1]:
                best = (side, n)
    return best


def dark_area(small_up: np.ndarray, border_small: np.ndarray) -> float:
    """Share of the page covered by the largest even, solid-black area
    reaching the edge, beyond the thin scanner border the clean fix already
    removes: the scanner lid where part of the sheet is missing, or a folded
    corner. The lid is ONE area; a page's printed design is several smaller
    ones (a footer bar and side tabs on a chapter opener, in a scanned economics book), so they are
    not added up."""
    h, w = small_up.shape
    dark = (small_up < 70).astype(np.uint8)
    dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    if not dark.any():
        return 0.0
    n, labels, stats, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    best = 0
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if area < 0.01 * h * w:
            continue
        if not (x <= 1 or y <= 1 or x + bw >= w - 1 or y + bh >= h - 1):
            continue
        sel = labels == i
        if float(small_up[sel].std()) > 30:
            continue        # a printed picture has texture; the lid is even
        if _printed_inside(small_up, sel, area):
            continue        # a printed banner or cover: words or pictures inside it
        best = max(best, int((sel & (border_small == 0)).sum()))
    return round(best / float(h * w), 4)


def _printed_inside(small_up: np.ndarray, sel: np.ndarray, area: int) -> bool:
    """A dark area with light marks well inside it (white title on a black
    banner, a cover's lettering) is printed. The scanner lid has nothing
    printed on it: at most a few specks of dust."""
    sel_u8 = sel.astype(np.uint8)
    cnts, _ = cv2.findContours(sel_u8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled = np.zeros_like(sel_u8)
    cv2.drawContours(filled, cnts, -1, 1, thickness=-1)
    inner = cv2.erode(filled, np.ones((7, 7), np.uint8)) > 0   # away from the area's own rim
    level = float(np.median(small_up[sel]))
    light = inner & (small_up > level + 60)
    return int(light.sum()) >= max(15, int(0.002 * area))


def _light_marks(region: np.ndarray, background: np.ndarray, depth: float) -> int:
    """Small marks much lighter than the background around them, inside a
    dark band along a page edge: the white lettering of a printed header bar.
    Inside a real shadow the paper is shadowed too and the print on it is
    darker still, so nothing there stands out light."""
    lm = (region.astype(np.int16) > background.astype(np.int16) + max(40.0, 0.35 * depth)).astype(np.uint8)
    if not lm.any():
        return 0
    n, _lab, st, _ = cv2.connectedComponentsWithStats(lm, connectivity=8)
    big = 0.02 * lm.size
    return int(sum(1 for k in range(1, n) if 3 <= st[k, cv2.CC_STAT_AREA] <= big))


def shadow(small_up: np.ndarray) -> tuple[float, str]:
    """(depth in gray levels, side) of a soft dark band along an edge of the
    page, such as the shadow of the book's spine. It must reach the page edge
    and fade gradually inwards; printed tint boxes and dark bars sit inside
    the margins or have sharp edges, and are not counted."""
    h, w = small_up.shape
    if h < 40 or w < 40:
        return 0.0, ""
    bg = cv2.morphologyEx(small_up, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    bg = cv2.medianBlur(bg, 9)
    paper = float(np.percentile(bg, 90))
    best = (0.0, "")
    profiles = (
        ("x", np.percentile(bg[int(0.1 * h):int(0.9 * h)], 50, axis=0)),
        ("y", np.percentile(bg[:, int(0.1 * w):int(0.9 * w)], 50, axis=1)),
    )
    for axis, prof in profiles:
        prof = cv2.blur(prof.astype(np.float32).reshape(1, -1), (5, 1)).ravel()
        n = prof.size
        i = int(np.argmin(prof))
        depth = paper - float(prof[i])
        if depth < 25:
            continue
        # fade: how far from the darkest point the background takes to get
        # from deep shadow (75 % of the depth) back to near paper (25 %)
        hi, lo = paper - 0.75 * depth, paper - 0.25 * depth
        fades = []
        for step in (-1, 1):
            j = i
            while 0 <= j + step < n and prof[j] < hi:
                j += step
            k = j
            while 0 <= k + step < n and prof[k] < lo:
                k += step
            if (step == -1 and k == 0) or (step == 1 and k == n - 1):
                continue        # runs off the page edge: no fade on this side
            fades.append(abs(k - j))
        if not fades or max(fades) < 0.025 * n:
            continue            # sharp edges: printed, not a shadow
        pos = i / float(n)
        e = max(2, int(0.03 * n))
        if pos < 0.5:
            reaches = float(prof[:e].mean()) <= paper - 0.5 * depth
        else:
            reaches = float(prof[-e:].mean()) <= paper - 0.5 * depth
        if not reaches and 0.3 <= pos <= 0.7:
            reaches = True      # middle of a two-page sheet: the spine itself
        if not reaches:
            continue            # paper between the band and the edge: printed
        if pos < 0.3 or pos > 0.7:
            # the deep part of the band, from the page edge to where it fades
            k = i
            step = 1 if pos < 0.5 else -1
            while 0 <= k + step < n and prof[k + step] < hi:
                k += step
            a, b = (0, k + 1) if pos < 0.5 else (k, n)
            if axis == "x":
                cut = np.s_[int(0.1 * h):int(0.9 * h), a:b]
            else:
                cut = np.s_[a:b, int(0.1 * w):int(0.9 * w)]
            if small_up[cut].size and _light_marks(small_up[cut], bg[cut], depth) >= 5:
                continue        # light lettering inside: a printed header bar, not a shadow
        if axis == "x":
            side = "left" if pos < 0.3 else ("right" if pos > 0.7 else "middle")
        else:
            side = "top" if pos < 0.3 else ("bottom" if pos > 0.7 else "middle")
        if depth > best[0]:
            best = (round(depth, 1), side)
    return best


# ------------------------------------------------------------ one page

def audit_page(page, gray: np.ndarray, dpi: float, m, use_ocr: bool) -> None:
    """Fill the audit fields of PageMetrics `m` (and m._sig) for one page.

    `page` is the PyMuPDF page (for its text layer) or None; `gray` the page
    picture at `dpi` as analyse_image saw it.
    """
    if m.error or m.ink < 0.0005:
        return                  # blank: nothing to number, compare or judge
    deg = audit_turn(m)
    m.audit_turn = deg
    up = turn(gray, deg)
    h, w = up.shape
    paper, ink = float(m.paper), float(m.ink_level)
    thr = M.ink_threshold(paper, ink)
    mask = (up < thr).astype(np.uint8)

    scale = 75.0 / dpi
    small = cv2.resize(up, (max(8, int(w * scale)), max(8, int(h * scale))), interpolation=cv2.INTER_AREA)
    border = M.dark_border_mask(small, 75.0) if m.border > 0 else np.zeros(small.shape, np.uint8)
    if border.any():
        big = cv2.resize(border, (w, h), interpolation=cv2.INTER_NEAREST) > 0
        mask[cv2.dilate(big.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0] = 0
    smask = (small < thr).astype(np.uint8)
    smask[border > 0] = 0

    # page numbers
    cands = None
    if page is not None and m.text_chars >= 40 and m.text_rotation == 0:
        cands = text_layer_candidates(page)
        if cands is not None:
            m.number_source = "text"
    if not cands and use_ocr:
        cands = ocr_candidates(up, thr)
        m.number_source = "ocr"
    m.numbers = [list(c) for c in (cands or [])]

    m._sig = signature(small, smask)

    # print quality
    st, glyph, labels = _glyph_stats(mask, dpi)
    m.glyphs = int(glyph.sum())
    if not getattr(m, "scanned", True):
        return      # typeset page: no scanner touched it, so no bad-scan measurements
    if m.glyphs >= 50:
        gmask = np.concatenate([[False], glyph])[labels].astype(np.uint8)
        m.edge_sharp, m.ink_contrast = print_quality(up, gmask, paper)
    cut = edge_cut(st, glyph, (h, w), dpi)
    m.cut_edges = ",".join(f"{k}:{v}" for k, v in sorted(cut.items()))
    side, n = straight_cut(st, glyph, (h, w), dpi)
    m.cut_line = f"{side}:{n}" if side else ""
    m.dark_area = dark_area(small, border)
    m.shadow_depth, m.shadow_side = shadow(small)
