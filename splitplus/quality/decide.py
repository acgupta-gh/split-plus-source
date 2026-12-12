"""Turn page measurements into (a) safe automatic fixes and (b) the SHORT list
of pages that genuinely need him. Everything else stays silent.

His complaint about 1.5.3: 279 of 540 pages flagged. The rules here:
- A fix is applied automatically only when it is confident AND undoable
  (every PageFix is listed under "Fixed for you" and can be undone).
- A page reaches "Needs you" only when keeping it as it is might be wrong
  AND we cannot tell which fix is right.
- Doubtful measurements with a harmless default (keep the page, leave it
  unturned, leave it uncleaned) stay silent.

Blank pages:
- No ink, or only a page number near the top or bottom edge, counts as blank
  and is dropped automatically. The lone mark must READ as a number (text
  layer, else OCR); a short line of anything else keeps the page.
- "This page is intentionally left blank": dropped when the PDF's own text
  layer says so. On picture-only scans we cannot read it without OCR, so such
  a page (one short line of text mid-page) is KEPT, silently: keeping a
  near-empty page costs nothing; dropping a page with a real heading would.
- Faint marks that might be very light print rather than show-through from
  the back of the sheet: kept, and listed for him (a real doubt).
"""
from __future__ import annotations

from typing import Callable

from ..models import FixKind, PageFix

# --- thresholds (measured on a 327-page picture-only question bank, a 540-page textbook and a scanned economics book; see tests/test_quality.py)
# Turning, measured 6 Dec 2026 on ~1,100 real pages of the three books turned
# by a known amount: no upright page ever scored above 0.12 for a turn; no
# upside-down page was ever called the wrong way; sideways pages were called
# the wrong way (90 vs 270) at up to 0.49.
AUTO_ROTATE_180 = 0.35         # upside down: auto from here (84-96 % of real cases)
AUTO_ROTATE_90 = 0.60          # sideways: auto from here (73-95 %)
SIDEWAYS_DOUBT = 0.35          # sideways below auto: he picks the direction
NEIGHBOUR_ROTATE_CONF = 0.30   # a weaker guess counts if a neighbour agrees
HINT_TRUST = 0.70              # second opinion (OCR) must be at least this sure
TEXT_LAYER_MIN_CHARS = 40
TEXT_LAYER_MIN_SHARE = 0.85
BLANK_WEAK_INK_MAX = 0.003     # show-through on real blank backs measured <= 0.0011
BLANK_SHARE_LIMIT = 0.30       # more blanks than this = something odd; drop none
DESKEW_MIN, DESKEW_MAX = 0.5, 5.0
TOO_TILTED = 5.0
BORDER_MIN = 0.003             # 0.3 % of the page in black scanner border
GREY_PAPER = 220               # paper darker than this is worth evening out (real books: >= 248)
PICTURE_ONLY_MAX_CHARS = 30    # pages with a real text layer are never repainted


def _text_rotation(m) -> int | None:
    if m.text_chars >= TEXT_LAYER_MIN_CHARS and m.text_rotation_share >= TEXT_LAYER_MIN_SHARE and m.text_rotation >= 0:
        return m.text_rotation
    return None


def is_blank(m) -> str:
    """'' if not blank, else why ('empty', 'page number only', 'says blank')."""
    if m.error:
        return ""
    if m.says_blank and m.clusters <= 4:
        return "says blank"
    if m.text_chars >= 15:
        return ""
    if m.weak_ink >= BLANK_WEAK_INK_MAX:
        return ""
    if m.clusters == 0:
        return "empty"
    if m.small_mark_only and m.mark_number:
        # only a mark that READS as a page number; one short line of real
        # content ("Ans. (b)" spilling over) keeps the page
        return "page number only"
    return ""


def is_faint_doubt(m) -> bool:
    """Nothing dark on the page, but enough light marks to be faint print."""
    return (not m.error and m.text_chars < 15 and m.weak_ink >= BLANK_WEAK_INK_MAX
            and (m.clusters == 0 or m.small_mark_only) and m.ink < 0.0005)


def scan_dirt(m) -> list[str]:
    """What a scan-cleaning would put right on this page: a tilt, a black scanner edge, a
    grey background (says nothing about whether the page may be cleaned)."""
    reasons = []
    if (m.lines_up + m.lines_down) >= 6 and DESKEW_MIN <= abs(m.skew_deg) <= DESKEW_MAX and m.gain_h >= 1.05:
        reasons.append(f"tilted {abs(m.skew_deg):.1f} deg")
    if m.border >= BORDER_MIN:
        reasons.append("black scanner edge")
    if m.paper < GREY_PAPER and m.ink >= 0.0005:
        reasons.append("grey background")
    return reasons


def decide(report, hint_for: Callable[[int], tuple[int, float] | None] | None = None) -> None:
    pages = report.pages
    fixes: list[PageFix] = []
    needs: list = []
    from .book import NeedsYou  # local import: book.py imports this module

    # ---------------- blanks
    blank_why = {m.page: is_blank(m) for m in pages}
    n_blank = sum(1 for v in blank_why.values() if v)
    drop_blanks = n_blank <= max(3, BLANK_SHARE_LIMIT * len(pages))
    if not drop_blanks:
        report.notes.append(f"{n_blank} of {len(pages)} pages look blank - too many to be sure, so none were dropped.")
    for m in pages:
        why = blank_why[m.page]
        if why and drop_blanks:
            fixes.append(PageFix(m.page, FixKind.DROP_BLANK, reason={
                "empty": "Blank page",
                "page number only": "Blank page (only a page number or a small mark)",
                "says blank": "Page says it is intentionally left blank",
            }[why]))
        elif is_faint_doubt(m):
            needs.append(NeedsYou(m.page, "Very faint page: it may be blank, or the print may be too light to read."))

    # ---------------- rotation
    proposals: dict[int, tuple[int, float, str]] = {}
    for m in pages:
        if m.error or blank_why[m.page]:
            continue
        t = _text_rotation(m)
        if t is not None:
            proposals[m.page] = (t, 1.0, "text")
            if t == 0 and m.image_rotation != 0 and m.image_rotation_conf >= AUTO_ROTATE_90:
                needs.append(NeedsYou(m.page, "The page's hidden text and its picture disagree about which way up it is."))
            continue
        proposals[m.page] = (m.image_rotation, m.image_rotation_conf, "image")

    def neighbours_agree(page: int, rot: int) -> bool:
        for q in (page - 2, page - 1, page + 1, page + 2):
            p = proposals.get(q)
            if p and p[0] == rot and p[1] >= NEIGHBOUR_ROTATE_CONF:
                return True
        return False

    for m in pages:
        if m.page not in proposals:
            continue
        rot, conf, src = proposals[m.page]
        sideways_axis = m.extra.get("sideways_axis_conf", 0.0)
        if hint_for and src == "image" and (
                (rot != 0 and conf >= 0.2) or (sideways_axis >= 0.8 and conf < AUTO_ROTATE_90)):
            h = hint_for(m.page)
            if h and h[1] >= HINT_TRUST and h[0] in (0, 90, 180, 270):
                rot, conf, src = int(h[0]), float(h[1]), "hint"
                proposals[m.page] = (rot, conf, src)
        if rot == 0:
            continue
        if src == "text":
            ok = True
        elif src == "hint":
            ok = True
        else:
            auto = AUTO_ROTATE_180 if rot == 180 else AUTO_ROTATE_90
            ok = conf >= auto or (conf >= NEIGHBOUR_ROTATE_CONF and neighbours_agree(m.page, rot))
        if ok:
            fixes.append(PageFix(m.page, FixKind.ROTATE, rotate_degrees=rot, reason=_rotate_reason(rot, src)))
        elif rot in (90, 270) and (conf >= SIDEWAYS_DOUBT or sideways_axis >= 0.8):
            if conf >= SIDEWAYS_DOUBT:
                way = "clockwise" if rot == 90 else "anticlockwise"
                needs.append(NeedsYou(
                    m.page, f"Page is sideways; it probably needs a quarter turn {way}, but please check.",
                    suggested=PageFix(m.page, FixKind.ROTATE, rotate_degrees=rot,
                                      reason=_rotate_reason(rot, "image"), applied=False)))
            else:
                needs.append(NeedsYou(m.page, "Page is sideways, but it is not clear which way to turn it."))

    # ---------------- clean (picture-only scans only)
    for m in pages:
        if m.error or blank_why[m.page] or m.text_chars >= PICTURE_ONLY_MAX_CHARS or not m.has_images:
            continue
        reasons = scan_dirt(m)
        if abs(m.skew_deg) > TOO_TILTED and m.gain_h >= 1.3 and (m.lines_up + m.lines_down) >= 10 \
                and not any(r.startswith("tilted") for r in reasons):
            needs.append(NeedsYou(m.page, f"Page is tilted about {abs(m.skew_deg):.0f} degrees - too much to straighten safely."))
        if reasons:
            fixes.append(PageFix(m.page, FixKind.CLEAN, reason="Cleaned: " + ", ".join(reasons)))

    # ---------------- unreadable pages
    for m in pages:
        if m.error:
            needs.append(NeedsYou(m.page, "This page could not be read from the file (it may be damaged)."))

    # ---------------- book-level notes (never flags)
    portrait = sum(1 for m in pages if m.height_pt >= m.width_pt)
    spreads = [m.page for m in pages if m.spread]
    if pages and len(spreads) >= 0.5 * len(pages):
        report.notes.append("Most sheets hold two book pages side by side.")
    elif pages and portrait < 0.5 * len(pages):
        report.notes.append("Most pages are landscape.")

    fixes.sort(key=lambda f: (f.page, f.kind.value))
    seen = set()
    uniq = []
    for n in sorted(needs, key=lambda x: x.page):
        if n.page not in seen:
            seen.add(n.page)
            uniq.append(n)
    report.fixes = fixes
    report.needs_you = uniq


def _rotate_reason(rot: int, src: str) -> str:
    what = {90: "Turned a quarter turn clockwise", 180: "Turned upside-down page the right way up",
            270: "Turned a quarter turn anticlockwise"}[rot]
    how = {"text": " (from the page's own text)", "hint": " (text recognition agreed)", "image": ""}[src]
    return what + how
