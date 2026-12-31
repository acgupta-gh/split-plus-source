"""The lines of one page, with what makes a line look like a heading.

Two ways to read a page:
- TEXT: the PDF's own text layer, when it is clean (a typeset book, or a scan
  with a decent hidden OCR layer). Cheap: no rendering.
- OCR: the page is rendered once in grey at 150 dpi; the text lines are found
  from the ink alone (no OCR), and only the lines that LOOK like headings
  (bigger letters, centred, in a shaded or framed box, or standing alone) are
  read with Windows OCR, stacked into one small picture.
- Every page that is a picture is then read WHOLE as well (_read_whole): choosing
  lines misses headings, and a whole page costs about 0.2 s.

All positions are fractions (0-1) of the page as read upright: the page's own
rotation and any applied rotate fix are taken into account.
"""
from __future__ import annotations

import re
import statistics
import time
from dataclasses import dataclass, field, replace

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
    only: str = ""               # "parts" / "starts": there for finding parts, or chapter starts, only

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
    gaps: list[list[float]] = field(default_factory=list)   # its white gaps, where a part begins on a picture

    def seen_by(self, who: str) -> PageLines:
        """The page for finding "parts", or where a chapter "starts". What reading the whole page
        changed is for parts only, so that chapter starts stay what they were."""
        if not any(ln.only for ln in self.lines):
            return self
        return replace(self, lines=[ln for ln in self.lines if ln.only in ("", who)])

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
        t0 = time.perf_counter()
        img = render_gray(page, OCR_DPI, extra_rot)
        pl.ocr_seconds += time.perf_counter() - t0
        try:
            _reread_garbled(page, pl, extra_rot, img)
            t0 = time.perf_counter()
            _read_whole(img, pl)
            _white_gaps(img, pl)
            pl.ocr_seconds += time.perf_counter() - t0
        except ocr.OcrUnavailable:      # no text recognition on this PC: the page's own words are what there is
            pass
    return pl


WHOLE_SCALE = 1.5    # the page drawn at OCR_DPI is read this much larger


def _read_whole(img: np.ndarray, pl: PageLines) -> None:
    """The whole page read by Windows, and every part heading on it that is not known yet added.

    Until 31 Dec 2026 only the lines that looked most like headings were read, six to a page
    from the top. On paper with a tint every line looked like one, so six ordinary lines at the
    top took all the places and the headings further down were never read: 28 of the 49 parts of
    one book were found; read whole, all 49.

    Only adds: a line that stands out as a heading does (as in a text layer) and clearly reads as
    one. What was read before stays, but a doubtful reading of the same line gives way to a clear one."""
    from .headings import answers_of, match_heading, over_questions
    H, W = img.shape
    big = cv2.resize(img, (int(W * WHOLE_SCALE), int(H * WHOLE_SCALE)), interpolation=cv2.INTER_CUBIC)
    h, w = big.shape
    lines = [Line(o.y / h, (o.y + o.h) / h, o.x / w, (o.x + o.w) / w, o.text, o.height / h)
             for o in ocr.ocr_image(big).lines]
    if not lines:
        return
    lines.sort(key=lambda ln: ln.y0)
    body = statistics.median(ln.size for ln in lines)
    for ln in lines:
        ln.big = ln.size >= 1.25 * body
        ln.size = ln.size * img.shape[0] * 72.0 / OCR_DPI
    _mark_layout(lines)
    added = _swollen(pl, lines)
    for ln in lines:
        if not ln.featured:
            continue
        if over_questions(ln.text):
            if not any(over_questions(t.text) and abs(t.y0 - ln.y0) < 0.01 for t in pl.lines):
                ln.only = "parts"
                pl.lines.append(ln)
                added = True
            continue
        if not _sure(match_heading(ln.text or "")) or not _said_as_heading(ln):
            continue
        same = [t for t in pl.lines if t.only != "starts"
                and min(t.y1, ln.y1) - max(t.y0, ln.y0) > 0.5 * min(t.y1 - t.y0, ln.y1 - ln.y0)]
        known = [t for t in same if t.text and match_heading(t.text) is not None]
        answers = answers_of(ln.text) is not None      # "Answers to 'SELF ASSESSMENT' Questions", of which only the end was read
        if any(_sure(match_heading(t.text)) and not (answers and answers_of(t.text) is None) for t in known):
            continue
        for t in known:
            t.only = "starts"   # the same heading, read badly
        ln.only = "parts"
        pl.lines.append(ln)
        added = True
    if added:
        pl.lines.sort(key=lambda x: x.y0)


SWOLLEN = 2.2        # a box this many times as tall as the page's lines holds several of them


def _swollen(pl: PageLines, read: list[Line]) -> bool:
    """Boxes of the hidden text that hold several printed lines give way to those lines.

    A picture beside a heading is taken for one tall letter, and the box round it then holds the
    last answer of the part before, the picture and the heading: the cut above it left that answer
    in the wrong file. A box that reads as a heading itself stays, unless the lines read there
    hold that heading in its true place."""
    from .headings import match_heading
    if pl.method != "text" or len(pl.lines) < 4:
        return False
    tall = SWOLLEN * statistics.median(t.y1 - t.y0 for t in pl.lines)
    changed = False
    for t in [t for t in pl.lines if t.y1 - t.y0 > tall]:
        others = [o for o in pl.lines if o is not t]
        held = [ln for ln in read if t.y0 <= (ln.y0 + ln.y1) / 2 <= t.y1 and ln.y1 - ln.y0 < 0.6 * (t.y1 - t.y0)]
        if len(held) < 2 or held[-1].y0 < held[0].y1:
            continue
        m = match_heading(t.text or "")
        if m is not None and not any(
                ln.featured and _said_as_heading(ln) and _sure(k := match_heading(ln.text or ""))
                and k.heading.short == m.heading.short for ln in held):
            continue
        t.only = "starts"
        changed = True
        for ln in held:
            if any(min(o.y1, ln.y1) - max(o.y0, ln.y0) > 0.5 * (ln.y1 - ln.y0) for o in others):
                continue                    # there already, in a box of its own
            if match_heading(ln.text or "") is None:        # headings are added by the caller, by its own rules
                pl.lines.append(replace(ln, big=False, shaded=False, framed=False, centred=False, alone=False,
                                        only="parts"))
    return changed


def _white_gaps(img: np.ndarray, pl: PageLines) -> None:
    """Where the page is white from side to side, for a page with a part heading on it: the finder
    cuts there, not through a picture beside the heading."""
    from .cutline import SETTLE_WIDTH, gaps_of
    from .headings import match_heading
    if not any(ln.text and ln.y0 >= HEADER_ZONE and match_heading(ln.text) for ln in pl.lines):
        return
    h, w = img.shape
    if w > SETTLE_WIDTH:
        img = cv2.resize(img, (SETTLE_WIDTH, int(round(h * SETTLE_WIDTH / w))), interpolation=cv2.INTER_AREA)
    pl.gaps = [[round(a, 4), round(b, 4)] for a, b in gaps_of(img).gaps]


def _said_as_heading(ln: Line) -> bool:
    """Not "[Textbook Question]" at the end of a question, not the last word of a sentence
    ("theory."), not the label "Solution:": seen when whole pages of 27 books were read."""
    from .headings import compact
    t = (ln.text or "").strip()
    if t[:1] in "[(" or not any(c.isupper() for c in t):
        return False
    one_word = len(_RUN.findall(t)) == 1 and len(compact(t)) >= 5
    return not one_word or t.isupper() or ln.centred or ln.alone


def _reread_garbled(page: pymupdf.Page, pl: PageLines, extra_rot: int, img: np.ndarray | None = None) -> None:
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

    def misread(ln: Line) -> bool:
        """A heading the layer read badly in another way (only read again in place):
        set in small capitals ("AssBnrroN-REAsoN BasBo MCQs"), or a heading word among
        the ornaments of its banner ("-, :t EXERCISE ;i")."""
        if not ln.text or not (_small_caps_misread(ln) or _heading_in_junk(ln.text, match_heading)
                               or _like_a_heading(ln)):
            return False      # (the cheap looks first: matching a line costs ~20 ms)
        return not garbled(ln) and match_heading(ln.text) is None

    # the lines most like a heading first: a page of garbled answer lines ("i. Seema's
    # Capital A,/c ...Dr. T 20,000") must not use up the places of "EXBRCISE l:i"
    redo = sorted((ln for ln in pl.lines if garbled(ln)), key=_heading_first)
    badly = [ln for ln in pl.lines if misread(ln)][:MAX_CANDIDATES]
    # a band too tall to be read (_read_gaps leaves it out) is no reason to draw the page (27 Dec 2026)
    gaps = [g for g in _gaps(pl) if g[1] - g[0] <= GAP_TALL]
    if not redo and not badly and not gaps:
        return
    t0 = time.perf_counter()
    if img is None:
        img = render_gray(page, OCR_DPI, extra_rot)
    if badly:
        _reread_in_place(img, badly, match_heading)
    if redo:
        # 1) read the garbled lines again where the text layer puts them
        old = {id(ln): ln.text for ln in redo}
        _ocr_stacked(img, redo[:MAX_CANDIDATES])
        for ln in redo:
            if not ln.text or match_heading(ln.text) is None:
                ln.text = old[id(ln)]
        still = [ln for ln in redo[:MAX_CANDIDATES] if match_heading(ln.text or "") is None
                 and (ln.big or ln.alone) and sum(c.isdigit() for c in ln.text or "") <= 2]
        if still:
            # the layer's box can hold a slice of the heading only: each across its whole run of ink
            _reread_in_place(img, still, match_heading)
    if not any(garbled(ln) for ln in pl.lines):
        if gaps:
            _read_gaps(img, pl, gaps, match_heading)
        pl.ocr_seconds += time.perf_counter() - t0
        return
    pl.ocr_seconds += time.perf_counter() - t0
    # 2) still unread: find the heading-like ink lines and read those
    pic = read_picture(page, pl.page, extra_rot, img=img, whole=False)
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
    if gaps:
        # a page of answer options set in tinted boxes fills step 2's places with them:
        # the bands the layer left empty are read on their own as well
        t1 = time.perf_counter()
        _read_gaps(img, pl, gaps, match_heading)
        pl.ocr_seconds += time.perf_counter() - t1


def _sure(m) -> bool:
    """A heading read again from the picture counts only when it reads clearly: a
    chapter title "Some Basic Concepts" is not the part "Basic Concepts"."""
    return m is not None and m.sure


def _heading_first(ln: Line) -> tuple[bool, bool]:
    t = ln.text or ""
    return sum(c.isdigit() for c in t) > 2, not (ln.big or ln.alone)


GAP = 0.035       # a band of the page this tall (of its height) where the layer has no line


def _gaps(pl: PageLines) -> list[tuple[float, float]]:
    """Bands of the body where the text layer holds no line: a scan's layer can leave out
    a heading set on a coloured banner altogether ("TEST YOUR KNOWLEDGE", 17 Dec 2026)."""
    body = sorted((ln for ln in pl.lines if ln.y1 > HEADER_ZONE), key=lambda ln: ln.y0)
    out, top = [], HEADER_ZONE
    for ln in body + [Line(0.97, 0.97, 0.0, 1.0)]:
        if ln.y0 - top >= GAP:
            out.append((top, ln.y0))
        top = max(top, ln.y1)
    return out


GAP_BANDS = 3     # empty bands read again on one page, at most
GAP_TALL = 0.16   # a band taller than this is a picture or a table, not a heading's place


def _read_gaps(img: np.ndarray, pl: PageLines, gaps: list[tuple[float, float]], match_heading) -> None:
    """Read again the bands the text layer left empty (a heading on a tinted banner the
    layer has no word of), each band whole and line by line, and add the lines that
    read clearly as a part heading."""
    bands = [Line(a, b, 0.02, 0.98, None) for a, b in gaps if b - a <= GAP_TALL][:GAP_BANDS]
    if not bands:
        return
    boxes: dict[int, list[Line]] = {}
    _ocr_stacked(img, bands, boxes=boxes)
    added = []
    for i in range(len(bands)):
        for ln in boxes.get(i, []):
            if not _sure(match_heading(ln.text or "")):
                continue
            if any(t.text and abs(t.y0 - ln.y0) < 0.01 and match_heading(t.text) for t in pl.lines):
                continue   # the text layer already has this heading
            ln.alone = True   # the only words the layer did not have in this band
            added.append(ln)
    if added:
        pl.lines.extend(added)
        pl.lines.sort(key=lambda x: x.y0)


def _reread_in_place(img: np.ndarray, lines: list[Line], match_heading) -> None:
    """Read these lines again from the page picture, each across the whole run of ink
    it sits in (the layer may hold only a piece of the heading: "RpasoN BesBn" of
    "ASSERTION-REASON BASED MCQs"). A line takes the new reading only when a heading
    is read on it; the lines above and below caught in its picture are not it."""
    H, W = img.shape
    was = [(ln.x0, ln.x1, ln.text) for ln in lines]
    for ln in lines:
        ln.x0, ln.x1 = _ink_run(img, ln)
    pieces: dict[int, list[tuple[float, str]]] = {}
    _ocr_stacked(img, lines, pieces)
    for i, ln in enumerate(lines):
        x0, x1, text = was[i]
        mid = (ln.y0 + ln.y1) / 2
        own = [t for y, t in sorted(pieces.get(i, []), key=lambda p: abs(p[0] - mid))
               if abs(y - mid) <= max(0.012, ln.y1 - ln.y0)]
        got = next((t for t in [ln.text or ""] + own if _sure(match_heading(t))), None)
        if got is None:
            ln.x0, ln.x1, ln.text = x0, x1, text
        else:
            ln.text = got


INK_GAP = 0.03    # a gap in a row of ink wider than this (of the page width) ends the run


def _ink_run(img: np.ndarray, ln: Line) -> tuple[float, float]:
    """The left and right ends of the run of ink the line's box sits in, on its rows."""
    H, W = img.shape
    a, b = max(0, int(ln.y0 * H)), min(H, int(ln.y1 * H) + 1)
    if b <= a:
        return ln.x0, ln.x1
    cols = (img[a:b] < 140).sum(axis=0) > 0
    gap = max(2, int(INK_GAP * W))
    lo, hi = max(0, int(ln.x0 * W)), min(W - 1, int(ln.x1 * W))
    while True:
        left = np.nonzero(cols[max(0, lo - gap):lo])[0]
        if not left.size:
            break
        lo = max(0, lo - gap) + int(left[0])
    while True:
        right = np.nonzero(cols[hi + 1:hi + 1 + gap])[0]
        if not right.size:
            break
        hi = hi + 1 + int(right[-1])
    return min(ln.x0, lo / W), max(ln.x1, (hi + 1) / W)


_RUN = re.compile(r"[A-Za-z]{3,}")
_CAPS_RUN = re.compile(r"[A-Z]{4,}(?:[\s-]+[A-Z]{2,})*")
_ODD = re.compile(r"[a-z][A-Z]")          # "REAsoN", "BasBo": a capital inside a word
_JUMBLE = re.compile(r"[a-z][A-Z]|[A-Z]{2}[a-rt-z]")   # ... or two capitals then a small letter ("CHo")
_OPTION = re.compile(r"^\W{0,2}\(?[a-dA-D1-9ivx]{1,3}[).]")   # "(c) ...", "4. ...": an answer or question


def _small_caps_misread(ln: Line) -> bool:
    """A heading set in SMALL CAPITALS that a scan's OCR layer read as a jumble of
    capitals and small letters: "AssBnrroN-REAsoN BasBo MCQs", "CoNrpBreNCY BAsED
    QuesrroNs", "MrsstNc Var.uB qunsrroNs" (17 Dec 2026). A short heading-like line,
    hardly any digits, a third or more of its words with a capital inside them."""
    t = ln.text or ""
    if not (ln.big or ln.centred or ln.alone) or _OPTION.match(t):
        return False
    if sum(c.isdigit() for c in t) > 2 or not 8 <= sum(c.isalpha() for c in t) <= 50:
        return False
    runs = _RUN.findall(t)
    odd = [r for r in runs if len(r) >= 4 and _ODD.search(r)]
    # "fr,cnse Siuov BasBn Mur-np^r-B CHo.rce egesrroxs": two capitals out of place
    jumbled = len(_JUMBLE.findall(t)) >= 2 and len(runs) >= 3
    return bool(odd) and (len(odd) >= len(runs) / 3 or jumbled)


def _like_a_heading(ln: Line) -> bool:
    """A big or lone line that holds half the letters of a long heading, in order, and is about as
    long: "Mrsstxc Ver,uB Quesrroxs" is "MISSING VALUE QUESTIONS" (30 Dec 2026). Only a reason to
    look at the picture: what counts is what is read there."""
    from .headings import nearly_heading
    t = ln.text or ""
    return (ln.big or ln.alone) and sum(c.isdigit() for c in t) <= 2 and not _OPTION.match(t) and nearly_heading(t)


def _heading_in_junk(text: str, match_heading) -> bool:
    """A heading word in capitals among the ornaments a scan's OCR layer read on its
    banner ("-, :t EXERCISE ;i" inside a line of dots, dashes and stray letters)."""
    if _junk_share(text) < 0.25:
        return False
    for run in _CAPS_RUN.findall(text):
        m = match_heading(run)
        if m is not None and m.exact:
            return True
    return False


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
                 dpi: int = OCR_DPI, img: np.ndarray | None = None, whole: bool = True) -> PageLines:
    """img: the page as render_gray draws it at dpi, when the caller has it already. whole: read
    the whole page too (False: the caller does that itself)."""
    if img is None:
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
    pl = PageLines(page_no, "ocr", _read_bars(img, lines, cands))
    if whole:
        _read_whole(img, pl)
        _white_gaps(img, pl)
    pl.ocr_seconds = time.perf_counter() - t0
    return pl


PAPER = 200          # lighter than this is paper, or a letter printed white
BAR_WIDE = 0.25      # a heading's bar crosses at least this much of the page
BAR_TALL = (0.008, 0.035)   # and is this tall
BARS = 3             # of one page, at most


def _bars(img: np.ndarray) -> list[Line]:
    """Dark or grey bars across the page with something printed white on them."""
    H, W = img.shape
    grey = img < PAPER
    full = grey.mean(axis=1) > 0.6 * BAR_WIDE    # (its letters take the rest of a row)
    full[1:-1] |= full[:-2] & full[2:]           # (a row the scan spoilt does not cut a bar in two)
    edges = np.flatnonzero(np.diff(np.concatenate(([0], full.astype(np.int8), [0]))))
    out = []
    for a, b in zip(edges[::2], edges[1::2]):
        if not BAR_TALL[0] * H <= b - a <= BAR_TALL[1] * H:
            continue
        xs = np.flatnonzero(grey[a:b].mean(axis=0) > 0.5)
        if not xs.size or (wide := xs[-1] + 1 - xs[0]) < BAR_WIDE * W or xs.size < 0.5 * wide:
            continue
        inside = img[a:b, xs[0]:xs[-1] + 1]
        if np.median(inside) < PAPER - 10 and 0.01 < (inside >= PAPER).mean() < 0.4:
            out.append(Line(float(a / H), float(b / H), float(xs[0] / W), float((xs[-1] + 1) / W), None, float(b - a) * 72.0 / OCR_DPI, shaded=True))
    return out


def _mostly_grey(img: np.ndarray, ln: Line) -> bool:
    H, W = img.shape
    inside = img[int(ln.y0 * H):max(int(ln.y0 * H) + 1, int(ln.y1 * H)), int(ln.x0 * W):int(ln.x1 * W)]
    return inside.size > 0 and ln.x1 - ln.x0 > 0.12 and ln.y1 - ln.y0 <= BAR_TALL[1] and float(np.median(inside)) < PAPER - 10


def _read_bars(img: np.ndarray, lines: list[Line], cands: list[Line] = ()) -> list[Line]:
    """Headings printed white on a dark or grey bar: the ink has no line for them, or an empty one, and
    Windows reads them in pieces. They are read with the letters black on white, and count only when
    each clearly is a heading (30 Dec 2026)."""
    from .headings import match_heading
    known = [ln for ln in lines if ln.text and match_heading(ln.text)]
    bars = [b for b in _bars(img) if not any(ln.y0 < b.y1 and ln.y1 > b.y0 for ln in known)]
    # a short bar, or one in pieces, that the ink did find
    bars = (bars + [Line(ln.y0, ln.y1, ln.x0, ln.x1, None, ln.size, shaded=True) for ln in cands
                    if not any(ln is k for k in known) and _mostly_grey(img, ln)
                    and not any(ln.y0 < b.y1 and ln.y1 > b.y0 for b in bars)])[:BARS]
    if not bars:
        return lines
    found: list[Line] = []
    for white in (PAPER, PAPER + 25):            # (a speckled bar: only its whitest parts are letters)
        left = [b for b in bars if not any(b is f for f in found)]
        if left:
            _ocr_stacked(np.where(img >= white, 0, 255).astype(np.uint8), left, plain=True)
            found += [b for b in left if (m := match_heading(b.text or "")) is not None and m.sure]
    if not found:
        return lines
    # (what the ink had of the same bar goes: its empty line is no print above the heading)
    kept = [ln for ln in lines if not any(ln.y0 >= b.y0 - 0.004 and ln.y1 <= b.y1 + 0.004 for b in found)]
    return sorted(kept + found, key=lambda ln: ln.y0)


def _ocr_stacked(img: np.ndarray, cands: list[Line],
                 pieces: dict[int, list[tuple[float, str]]] | None = None,
                 boxes: dict[int, list[Line]] | None = None, plain: bool = False) -> None:
    """OCR the candidate lines in ONE call: crops stacked with white gaps.

    pieces, when given, gets each candidate's OCR lines one by one: (where the
    middle of the OCR line is on the page, 0-1 of its height; its text). boxes gets
    them as Lines, placed on the page."""
    H, W = img.shape
    crops, spans, tops, lefts = [], [], [], []
    gap = 40
    y = 0
    for ln in cands:
        h = (ln.y1 - ln.y0) * H
        pad = int(max(4, 0.35 * h))
        a, b = max(0, int(ln.y0 * H) - pad), min(H, int(ln.y1 * H) + pad)
        c, d = max(0, int(ln.x0 * W) - 10), min(W, int(ln.x1 * W) + 10)
        crop = img[a:b, c:d]
        if ln.shaded and not plain:   # grey box behind the letters: OCR reads plain black on white better
            bg = float(np.median(crop))
            crop = np.where(crop < max(40.0, bg - 45), crop, 255).astype(np.uint8)
        # headings are short: reading them at double size costs little and helps a lot
        crop = cv2.resize(crop, (crop.shape[1] * 2, crop.shape[0] * 2), interpolation=cv2.INTER_CUBIC)
        crops.append(crop)
        spans.append((y, y + crop.shape[0]))
        tops.append(a)
        lefts.append(c)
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
                if pieces is not None:
                    pieces.setdefault(i, []).append(((tops[i] + (mid - a) / 2) / H, ol.text))
                if boxes is not None:
                    boxes.setdefault(i, []).append(Line(
                        (tops[i] + (ol.y - a) / 2) / H, (tops[i] + (ol.y + ol.h - a) / 2) / H,
                        (lefts[i] + ol.x / 2) / W, (lefts[i] + (ol.x + ol.w) / 2) / W, ol.text))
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
