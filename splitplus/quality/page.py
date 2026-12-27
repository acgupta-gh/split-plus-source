"""Inspect ONE page: render it cheaply, measure it, return plain numbers.

Runs inside worker processes, so it returns a plain dict-friendly dataclass
and never decides anything that needs the rest of the book (decide.py does).
"""
from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field

import cv2
import numpy as np

from . import measure as M

WORK_DPI = 150      # one render per page; decoding the scan dominates the cost
SMALL_DPI = 75      # skew, axis, blank and border checks run on a half-size copy

_SAYS_BLANK = re.compile(r"(intentionally|deliberately)\s+(left\s+)?blank|this\s+page\s+(is\s+)?(left\s+)?blank", re.I)


@dataclass
class PageMetrics:
    page: int                       # 1-based
    width_pt: float = 0.0
    height_pt: float = 0.0
    error: str = ""
    # text layer
    text_chars: int = 0             # letters/digits in the text layer
    text_rotation: int = -1         # clockwise fix the text layer implies, -1 = none
    text_rotation_share: float = 0.0
    says_blank: bool = False        # text layer says "intentionally left blank"
    has_images: bool = False
    # a picture covers most of the page (a scan, or a page saved as a picture).
    # False = text and drawings only: nothing on it went through a scanner, so
    # the bad-scan checks (cut off, lid, shadow, blur...) do not apply
    scanned: bool = True
    # levels
    paper: float = 0.0              # paper brightness 0-255
    ink_level: float = 0.0          # darkest ink 0-255
    mean: float = 0.0
    # content
    ink: float = 0.0
    weak_ink: float = 0.0           # fraction even slightly darker than paper (faint print, show-through)
    clusters: int = 0
    bbox: tuple = (0.0, 0.0, 0.0, 0.0)
    small_mark_only: bool = False
    border: float = 0.0             # fraction of the page that is black scanner border
    border_sides: str = ""
    # geometry
    skew_deg: float = 0.0
    line_score_h: float = 0.0       # how crisp horizontal text lines are
    line_score_v: float = 0.0       # the same for vertical lines (sideways text)
    gain_h: float = 0.0             # line score at best angle / at 0 deg
    image_rotation: int = 0         # clockwise fix the picture implies
    image_rotation_conf: float = 0.0
    updown: float = 0.0
    lines_up: int = 0
    lines_down: int = 0
    spread: bool = False
    sharpness: float = -1.0
    ms: int = 0
    extra: dict = field(default_factory=dict)
    # a lone small mark near the top/bottom: True only when it READS as a
    # page number (digits or roman numerals); only then is the page blank
    mark_number: bool = False
    # scan audit (scan.py; filled only when the audit runs)
    audit_turn: int = 0             # clockwise turn the audit used to read the page
    numbers: list = field(default_factory=list)   # [kind, value, key] page-number candidates
    number_source: str = ""         # "text" (PDF text layer) / "ocr" / ""
    ink_contrast: float = 0.0       # paper minus typical ink level
    edge_sharp: float = -1.0        # crispness of the ink edges (book-relative)
    glyphs: int = 0                 # letter-sized ink marks
    cut_edges: str = ""             # "left:7" = 7 text lines touch the left edge
    cut_line: str = ""              # "bottom:12" = content stops at a straight cut
    dark_area: float = 0.0          # share of the page in large solid black areas
    shadow_depth: float = 0.0       # soft dark band (spine shadow), gray levels
    shadow_side: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def text_layer_info(page) -> tuple[int, int, float, bool, frozenset]:
    """(chars, clockwise fix implied by text direction or -1, share of chars
    agreeing, says-blank, words) from the PDF's own text layer. `words` is the
    set of lower-case words of 3+ letters/digits; the audit uses it to tell
    look-alike pages apart."""
    try:
        d = page.get_text("dict", flags=0)
    except Exception:  # noqa: BLE001 - a broken text layer is simply "no text"
        return 0, -1, 0.0, False, frozenset()
    votes = {0: 0, 90: 0, 180: 0, 270: 0}
    words = []
    for b in d.get("blocks", []):
        for ln in b.get("lines", []):
            txt = "".join(s.get("text", "") for s in ln.get("spans", []))
            n = sum(ch.isalnum() for ch in txt)
            if n == 0:
                continue
            words.append(txt)
            c, s = ln.get("dir", (1.0, 0.0))
            ang = math.degrees(math.atan2(s, c))   # y points down: + = clockwise
            disp = (ang + page.rotation) % 360
            q = int(round(disp / 90.0)) % 4 * 90
            votes[(360 - q) % 360] += n
    chars = sum(votes.values())
    text = " ".join(words)
    says_blank = bool(_SAYS_BLANK.search(text))
    vocab = frozenset(re.findall(r"[a-z0-9]{3,}", text.lower()))
    if chars == 0:
        return 0, -1, 0.0, says_blank, vocab
    best = max(votes, key=votes.get)
    return chars, best, round(votes[best] / chars, 3), says_blank, vocab


def analyse_image(gray: np.ndarray, dpi: float = WORK_DPI, m: PageMetrics | None = None) -> PageMetrics:
    """All picture measurements for one page image (gray uint8 at `dpi`)."""
    m = m or PageMetrics(page=0)
    h, w = gray.shape
    scale = SMALL_DPI / dpi
    small = cv2.resize(gray, (max(8, int(w * scale)), max(8, int(h * scale))), interpolation=cv2.INTER_AREA) if scale < 1 else gray
    sdpi = dpi * min(1.0, scale)

    paper, ink = M.levels(small)
    m.paper, m.ink_level, m.mean = round(paper, 1), round(ink, 1), round(float(small.mean()), 1)

    border = M.dark_border_mask(small, sdpi)
    m.border = round(float(border.mean()), 4)
    if m.border > 0:
        sh, sw = border.shape
        sides = []
        if border[:, : max(1, sw // 50)].any():
            sides.append("left")
        if border[:, -max(1, sw // 50):].any():
            sides.append("right")
        if border[: max(1, sh // 50), :].any():
            sides.append("top")
        if border[-max(1, sh // 50):, :].any():
            sides.append("bottom")
        m.border_sides = ",".join(sides)
        # judge the paper without the black border
        paper_px = small[border == 0]
        if paper_px.size > 100:
            paper = float(np.percentile(paper_px[::3], 90))
            ink = float(np.percentile(paper_px[::3], 0.5))
            m.paper, m.ink_level = round(paper, 1), round(ink, 1)

    smask = M.ink_mask(small, paper, ink)
    smask[border > 0] = 0
    weak = small < (paper - 30)
    weak[border > 0] = False
    m.weak_ink = round(float(weak.mean()), 5)
    c = M.content(smask, sdpi)
    m.ink, m.clusters, m.bbox, m.small_mark_only = round(c.ink, 5), c.clusters, c.bbox, c.small_mark_only

    if c.ink < 0.0005:
        return m   # nothing on the page worth turning or straightening

    m.spread = bool((w / h) >= 1.25 and M.has_gutter(smask))

    # text-line axis: crisp rows of ink = horizontal lines; crisp columns = sideways
    x0, y0, x1, y1 = c.bbox
    sh, sw = smask.shape
    crop = smask[int(y0 * sh):int(math.ceil(y1 * sh)), int(x0 * sw):int(math.ceil(x1 * sw))]
    a_h, s_h, base_h = M.line_sweep(crop)
    a_v, s_v, _ = M.line_sweep(crop.T)
    m.line_score_h, m.line_score_v = round(s_h, 3), round(s_v, 3)
    m.gain_h = round(s_h / base_h, 3) if base_h > 0 else 0.0
    vertical = s_v > 1.6 * s_h and s_v > 0.25
    # skew is reported for the page once it is turned upright (a half turn
    # does not change it; a quarter turn flips the transposed sign)

    # up/down on the full-resolution mask, turned so lines run horizontally
    fmask = M.ink_mask(gray, paper, ink)
    if m.border > 0:
        fmask[cv2.resize(border, (w, h), interpolation=cv2.INTER_NEAREST) > 0] = 0

    def updown(sideways: bool):
        fm = cv2.rotate(fmask, cv2.ROTATE_90_CLOCKWISE) if sideways else fmask
        # after a clockwise quarter turn the transposed sweep angle flips sign
        sk = -a_v if sideways else a_h
        if abs(sk) >= 0.4:
            fh, fw = fm.shape
            mat = cv2.getRotationMatrix2D((fw / 2.0, fh / 2.0), sk, 1.0)
            fm = cv2.warpAffine(fm, mat, (fw, fh), flags=cv2.INTER_NEAREST, borderValue=0)
        return M.updown_score(fm, dpi)

    ratio = s_v / max(s_h, 1e-6)
    score, up, down = updown(vertical)
    axis_conf = min(1.0, (ratio - 1.6) / 1.4 + 0.5) if vertical else 1.0
    # Tables can make the line test unsure which way the lines run. Then read
    # the text both ways and keep the way that finds clearly more text lines,
    # but never trust that enough to turn the page without a second opinion.
    if (not vertical and ratio > 0.9) or (vertical and ratio < 2.2):
        s2, u2, d2 = updown(not vertical)
        if (u2 + d2) >= 6 and (u2 + d2) >= 1.5 * (up + down):
            vertical = not vertical
            score, up, down = s2, u2, d2
            axis_conf = 0.5
            m.extra["axis_by_text"] = True
    m.skew_deg = -a_v if vertical else a_h
    m.updown, m.lines_up, m.lines_down = round(score, 3), up, down
    ud, conf = M.updown_confidence(score, up, down)
    if vertical:
        # picture was turned 90 clockwise to read it: upright then => fix 90
        m.image_rotation = 90 if ud == 0 else 270
        m.image_rotation_conf = round(min(axis_conf, conf), 3) if conf > 0 else 0.0
        m.extra["sideways_axis_conf"] = round(axis_conf, 3)
    else:
        m.image_rotation = ud
        m.image_rotation_conf = round(min(axis_conf, conf), 3)

    m.sharpness = M.sharpness(small, smask, paper, ink)
    return m


_ocr_state: dict = {}


def ocr_available() -> bool:
    """Windows OCR usable in this process (checked once per process)."""
    if "ok" not in _ocr_state:
        try:
            from ..ocr import engine_language

            engine_language()
            _ocr_state["ok"] = True
        except Exception:  # noqa: BLE001 - OcrUnavailable or a broken install
            _ocr_state["ok"] = False
    return _ocr_state["ok"]


def mark_reads_as_number(page, gray: np.ndarray, m: PageMetrics, use_ocr: bool) -> bool:
    """Does the page's one small mark read as a page number (digits / roman)?

    The text layer answers when it has any letters; otherwise the mark is
    read by OCR, both ways up (the page may be upside down). Anything else,
    including "cannot tell", is NOT a number: real content (an answer
    spilling one line onto the next page) must never be dropped as blank.
    """
    from .scan import number_token

    def is_number(text: str) -> bool:
        toks = [t for t in text.split() if t.strip("()[]{}|-.,:;'\"")]
        return bool(toks) and len(toks) <= 3 and all(number_token(t) for t in toks)

    if m.text_chars > 0 and page is not None:
        try:
            return is_number(page.get_text())
        except Exception:  # noqa: BLE001
            return False
    if not use_ocr or not ocr_available():
        return False
    from ..ocr import ocr_image

    h, w = gray.shape
    x0, y0, x1, y1 = m.bbox
    pad = int(0.08 * dpi_of(gray, m))
    crop = gray[max(0, int(y0 * h) - pad):min(h, int(y1 * h) + pad), max(0, int(x0 * w) - pad):min(w, int(x1 * w) + pad)]
    if crop.size == 0:
        return False
    if crop.shape[0] < 60:
        f = 60.0 / crop.shape[0]
        crop = cv2.resize(crop, (max(1, int(crop.shape[1] * f)), 60), interpolation=cv2.INTER_CUBIC)
    crop = cv2.copyMakeBorder(crop, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=int(m.paper or 255))
    for img in (crop, cv2.rotate(crop, cv2.ROTATE_180)):
        try:
            if is_number(ocr_image(np.ascontiguousarray(img)).text):
                return True
        except Exception:  # noqa: BLE001 - unreadable = not a number
            return False
    return False


# what the PDF library says when it could not draw a picture (it says it, and draws nothing)
_PICTURE_FAILED = re.compile(r"image|jpeg|jpx|jbig2|fax|flate|zlib|lzw|read error", re.I)


def picture_failed(warnings: str) -> bool:
    return bool(_PICTURE_FAILED.search(warnings or ""))


# what it says when the page itself is broken, not a picture of it: then too it draws white paper
_NO_CONTENT = re.compile(r"content stream is not a stream", re.I)
_NOT_PACKED_RIGHT = re.compile(r"zlib|flate|lzw|ascii85|ahx|run ?length", re.I)
_NOT_THERE = re.compile(r"cannot find (\w+) resource", re.I)
A_FEW_BYTES = 100       # a page with print on it says more; a blank page may hold a stray word or two
_RESOURCES = ("XObject", "Font", "ColorSpace", "ExtGState", "Pattern", "Shading", "Properties")


def besides_syntax(said: str) -> bool:
    """Whether an error is named that is not about the page's own few words (a blank page may hold
    a stray one): a picture of it that could not be read."""
    return any("error:" in x and not x.startswith("syntax error") for x in (said or "").splitlines())


def besides_not_there(said: str) -> str:
    """The warnings without those that something the page names is not in its list, and the general
    remark that follows them."""
    return "\n".join(x for x in (said or "").splitlines()
                     if not _NOT_THERE.search(x) and not x.startswith("encountered syntax errors"))


def page_broken(page, said: str) -> bool:
    """Asked of a page drawn as white paper; said: the library's warnings as it was drawn. True: what
    was on it is lost, so it is no blank page (27 Dec 2026: such pages were left out, and nothing said)."""
    from ..pagecopy import read_failed

    said, doc = said or "", page.parent
    if _NO_CONTENT.search(said) or read_failed(doc, said):    # (after a failed read no white page can be believed)
        return True
    if "syntax error" in besides_not_there(said) or _NOT_PACKED_RIGHT.search(said):
        try:
            pieces = [(len(doc.xref_stream_raw(x) or b""), len(doc.xref_stream(x) or b"")) for x in page.get_contents()]
        except Exception:  # noqa: BLE001  not even that
            return True
        if "syntax error" in besides_not_there(said) and sum(read for _, read in pieces) > A_FEW_BYTES:
            return True
        if any(written > A_FEW_BYTES and read < written for written, read in pieces):
            return True                 # unpacked it is larger, not smaller: the rest is lost
    if any(what in ("XObject", "Font") for what in _NOT_THERE.findall(said)):
        # something it names is missing. On a page that has its list of things that is a watermark
        # left out on every page of the book (a real blank page of his: only cutting marks on it)
        x, (kind, value) = page.xref, doc.xref_get_key(page.xref, "Resources")
        for _ in range(20):             # or on the entry above it, for many pages at once
            up = doc.xref_get_key(x, "Parent")
            if kind != "null" or up[0] != "xref":
                break
            x = int(up[1].split()[0])
            kind, value = doc.xref_get_key(x, "Resources")
        there = doc.xref_get_keys(int(value.split()[0])) if kind == "xref" else re.findall(r"/(\w+)", value)
        if not set(there) & set(_RESOURCES):
            return True
    # an entry with nothing in it: a real blank page says at least what it is
    return all(doc.xref_get_key(page.xref, k)[0] == "null" for k in ("Type", "MediaBox", "Contents", "Resources"))


SCANNED_COVER = 0.5     # share of the page under pictures for it to count as scanned


def picture_cover(page) -> float:
    """Share of the page (0-1) covered by its pictures, overlaps counted once.
    A scan is one picture over the whole page (or a few strips of one); a
    typeset page has none, or small figures."""
    try:
        infos = page.get_image_info()
    except Exception:  # noqa: BLE001 - cannot tell: treat it as a scan (the checks still run)
        return 1.0
    W, H = page.cropbox.width, page.cropbox.height      # unrotated, like the image boxes
    if not infos or W <= 0 or H <= 0:
        return 0.0
    grid = np.zeros((40, 40), bool)
    for info in infos:
        x0, y0, x1, y1 = info.get("bbox", (0, 0, 0, 0))
        c0 = int(max(0.0, min(1.0, x0 / W)) * 40)
        c1 = int(math.ceil(max(0.0, min(1.0, x1 / W)) * 40))
        r0 = int(max(0.0, min(1.0, y0 / H)) * 40)
        r1 = int(math.ceil(max(0.0, min(1.0, y1 / H)) * 40))
        grid[r0:r1, c0:c1] = True
    return float(grid.mean())


def dpi_of(gray: np.ndarray, m: PageMetrics) -> float:
    return gray.shape[1] / (m.width_pt / 72.0) if m.width_pt else WORK_DPI


def analyse_pdf_page(doc, index: int, dpi: int = WORK_DPI, audit: bool = False,
                     use_ocr: bool = False) -> PageMetrics:
    """Render page `index` (0-based) in gray at `dpi` and measure it.

    audit: also take the scan-audit measurements (scan.audit_page).
    use_ocr: Windows OCR may be used (page numbers, a lone small mark).
    """
    import os
    import sys
    import time

    import pymupdf

    from ..pagecopy import fresh_warnings, read_failed

    t0 = time.perf_counter()
    m = PageMetrics(page=index + 1)
    # test hook only: never active in the installed (frozen) app, and a stray
    # non-number value is ignored rather than stopping the page check
    crash = "" if getattr(sys, "frozen", False) else os.environ.get("SPLITPLUS_TEST_CRASH_PAGE", "")
    if crash.isdigit() and int(crash) == index + 1:
        os._exit(3)     # test hook: a page that kills the process reading it
    try:
        page = doc[index]
        r = page.rect
        m.width_pt, m.height_pt = round(r.width, 1), round(r.height, 1)
        m.has_images = bool(page.get_images(full=False))
        m.scanned = m.has_images and picture_cover(page) >= SCANNED_COVER
        m.text_chars, m.text_rotation, m.text_rotation_share, m.says_blank, words = text_layer_info(page)
        m._words = words            # kept off the dataclass, like _sig: only the audit needs it
        fresh_warnings(doc)
        pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
        said = pymupdf.TOOLS.mupdf_warnings()
        read_failed(doc, said)
        gray = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
        if pix.stride != pix.width:
            gray = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width]
        analyse_image(gray, dpi, m)
        if m.has_images and (m.clusters == 0 or m.small_mark_only) and picture_failed(said):
            # a damaged picture is drawn as white paper: that is not a blank page (26 Dec 2026)
            raise ValueError(f"its picture is damaged: {said.splitlines()[0]}")
        if (m.clusters == 0 or m.small_mark_only) and m.text_chars < 15 and page_broken(page, said):
            raise ValueError(f"the page is damaged: {(said or 'there is nothing in it').splitlines()[0]}")
        if m.small_mark_only and m.text_chars < 15:
            m.mark_number = mark_reads_as_number(page, gray, m, use_ocr)
        if audit:
            from .scan import audit_page

            try:
                audit_page(page, gray, dpi, m, use_ocr and ocr_available())
            except Exception as exc:  # noqa: BLE001 - the audit is extra; never lose the page
                m.extra["audit_error"] = f"{type(exc).__name__}: {exc}"[:200]
    except Exception as exc:  # noqa: BLE001 - one bad page must not stop the book
        m.error = f"{type(exc).__name__}: {exc}"[:300]
    m.ms = int((time.perf_counter() - t0) * 1000)
    return m


def render_gray(doc, index: int, dpi: int = WORK_DPI) -> np.ndarray:
    import pymupdf

    pix = doc[index].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    return np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width].copy()
