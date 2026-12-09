"""The cut line after the review of 9 Dec 2026 (splitplus.subsections.cutline).

Three faults, one test (group) each:
1. light print counted as white: a line snapped THROUGH a grey or pastel text line;
2. a wide binding shadow down one side made every row print (no gaps at all);
3. a heading standing alone at the foot of a page was taken for a page number,
   so a line could never go above it.
"""
from __future__ import annotations

import numpy as np
import pymupdf
import pytest

from splitplus.subsections import cutline
from splitplus.subsections.pagelines import render_gray

W, H = 595, 842


def _picture_only(src: pymupdf.Page, dpi: int = 150) -> pymupdf.Document:
    """The page as a scan: its picture only, no text layer."""
    pix = src.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    out = pymupdf.open()
    p = out.new_page(width=src.rect.width, height=src.rect.height)
    p.insert_image(p.rect, stream=pix.tobytes("png"))
    return out


def _no_print_at(page: pymupdf.Page, turn: int, y: float, paper: int = 235) -> bool:
    """Checked apart from cutline: at 150 dpi, ANY pixel clearly off white in the
    rows around y is print (much stricter than cutline's own ink levels)."""
    img = render_gray(page, 150, turn)
    h, w = img.shape
    r = int(round(y * h))
    band = img[max(0, r - 1): min(h, r + 2), int(w * 0.03): int(w * 0.97)]
    return int((band < paper).sum()) <= 1


# ----------------------------------------------------------------- 1. light print

def _light_line_page(doc: pymupdf.Document, colour) -> pymupdf.Page:
    pg = doc.new_page(width=W, height=H)
    y = 60
    for i in range(30):
        pg.insert_text((50, y), f"Line {i} the quick brown fox jumps over the lazy dog",
                       fontsize=11, color=colour if i == 15 else (0, 0, 0))
        y += 25
    return pg            # line 15: baseline 435 pt, glyphs ~427-438 pt = 0.507-0.520 of the page


LINE15 = (426.0 / H, 438.5 / H)
ON_LINE15 = (0.508, 0.511, 0.514, 0.517, 0.519)


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
@pytest.mark.parametrize("colour", [(0.7, 0.7, 0.7), (0.6, 0.9, 1.0)], ids=["grey", "pastel-blue"])
def test_light_text_line_on_a_text_page_is_print(colour, turn):
    """Grey 0.7 (178/255) and pastel blue (~209/255, lighter than any picture ink
    level): the text layer says where the line is, the turn in force applied."""
    doc = pymupdf.open()
    pg = _light_line_page(doc, colour)
    pg.set_rotation((360 - turn) % 360)       # scanned the other way round; the turn makes it upright
    g = cutline.page_gaps(pg, turn)
    for click in ON_LINE15:
        y, why = cutline.snap(g, click)
        assert y is not None, why
        assert not LINE15[0] <= y <= LINE15[1], f"turn {turn}: click {click} snapped to {y:.4f}, inside the light line"
        assert _no_print_at(pg, turn, y), f"turn {turn}: line at {y:.4f} (asked {click}) is on print"
    doc.close()


def test_grey_text_line_on_a_picture_only_page_is_print():
    doc = pymupdf.open()
    scan = _picture_only(_light_line_page(doc, (0.7, 0.7, 0.7)))
    pg = scan[0]
    assert cutline.text_lines(pg) == []         # nothing but the picture to go by
    g = cutline.page_gaps(pg)
    for click in ON_LINE15:
        y, why = cutline.snap(g, click)
        assert y is not None, why
        assert not LINE15[0] <= y <= LINE15[1], f"click {click} snapped to {y:.4f}, inside the grey line"
        assert _no_print_at(pg, 0, y), f"line at {y:.4f} (asked {click}) is on print"
    scan.close()
    doc.close()


@pytest.mark.parametrize("which", ["text", "scan"])
def test_a_tinted_box_still_takes_a_line_between_its_text_lines(which):
    """Light ink counts as print only as letter-sized marks: a big tinted box
    (a shaded example or table) is not a picture, so a line may still go between
    the dark lines of text inside it, as before."""
    doc = pymupdf.open()
    pg = doc.new_page(width=W, height=H)
    pg.draw_rect(pymupdf.Rect(40, 200, 555, 640), color=None, fill=(0.75, 0.75, 0.75))   # 191/255
    for k in range(20):
        pg.insert_text((60, 230 + 20 * k), f"Line {k} inside a tinted box", fontsize=10)
    page = pg if which == "text" else _picture_only(pg)[0]
    g = cutline.page_gaps(page)
    inside = [(a, b) for a, b in g.gaps if 210 / H < a and b < 630 / H]
    assert len(inside) >= 15, f"only {len(inside)} gaps between the box's 20 lines"
    doc.close()


# ----------------------------------------------------------------- 2. a binding shadow

def _lines_image(shadow: float, side: str) -> np.ndarray:
    h, w = 1169, 827                       # A4 at 100 dpi
    img = np.full((h, w), 240, np.uint8)
    for r in range(100, 1100, 30):         # text lines 14 px tall, 16 px gaps
        img[r:r + 14, 80:760] = 30
    if shadow:
        n = int(w * shadow)
        ramp = np.linspace(60, 200, n).astype(np.uint8)    # darkest at the binding
        if side == "left":
            img[:, :n] = np.minimum(img[:, :n], ramp[None, :])
        else:
            img[:, w - n:] = np.minimum(img[:, w - n:], ramp[::-1][None, :])
    return img


@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize("shadow", [0.06, 0.12, 0.20])
def test_a_wide_binding_shadow_hides_no_gap(shadow, side):
    plain = cutline.gaps_of(_lines_image(0.0, side))
    g = cutline.gaps_of(_lines_image(shadow, side))
    assert len(g.gaps) == len(plain.gaps) >= 30
    y, why = cutline.snap(g, 0.5)
    assert y is not None and 0 < y < 1, why


def test_a_wide_dark_band_inside_the_page_is_still_a_picture():
    """Only a band from the page SIDE is a shadow: one in the page (a picture down
    the middle of the page) still covers every row."""
    img = _lines_image(0.0, "left")
    img[:, 300:420] = 40
    g = cutline.gaps_of(img)
    assert g.gaps == []
    assert cutline.snap(g, 0.5)[0] is None


# ----------------------------------------------------------------- 3. a heading alone at the foot

def _foot_page(doc: pymupdf.Document, foot: str) -> pymupdf.Page:
    pg = doc.new_page(width=W, height=H)
    for k in range(30):                    # the body: baselines 70-505 pt
        pg.insert_text((60, 70 + 15 * k), f"Line {k} of the body text on this page", fontsize=10)
    if foot == "wide heading":
        pg.insert_text((60, 700), "EXERCISE 3.2  LONG ANSWER QUESTIONS", fontsize=16, fontname="hebo")
    elif foot == "short heading":
        pg.insert_text((60, 700), "EXERCISE 3.2", fontsize=14, fontname="hebo")
    elif foot == "page number":
        pg.insert_text((W / 2 - 8, 700), "117", fontsize=9)
    elif foot == "running foot":           # a title, and the number set apart at the right
        pg.insert_text((380, 700), "Theory of Demand", fontsize=9, fontname="helv")
        pg.insert_text((500, 700), "117", fontsize=11, fontname="hebo")
    elif foot == "bottom margin":          # a stamp in the bottom margin
        pg.insert_text((200, 812), "www.example-site.test", fontsize=14, fontname="hebo")
    return pg


BETWEEN = 600 / H                          # a click in the white between the body and the foot band


@pytest.mark.parametrize("which", ["text", "scan"])
@pytest.mark.parametrize("foot", ["wide heading", "short heading"])
def test_a_heading_alone_at_the_foot_can_start_the_next_part(which, foot):
    doc = pymupdf.open()
    pg = _foot_page(doc, foot)
    page = pg if which == "text" else _picture_only(pg)[0]
    g = cutline.page_gaps(page)
    y, why = cutline.snap(g, BETWEEN)
    assert y is not None and 0.0 < y < 1.0, f"{foot}: a line above it went to {y} (the next page)"
    assert 510 / H < y < 680 / H and _no_print_at(page, 0, y)
    assert g.last_ink is not None and g.last_ink > 690 / H     # the heading is body
    doc.close()


@pytest.mark.parametrize("which", ["text", "scan"])
@pytest.mark.parametrize("foot", ["page number", "running foot", "bottom margin"])
def test_a_page_number_alone_at_the_foot_is_still_not_body(which, foot):
    doc = pymupdf.open()
    pg = _foot_page(doc, foot)
    page = pg if which == "text" else _picture_only(pg)[0]
    g = cutline.page_gaps(page)
    assert cutline.snap(g, BETWEEN) == (1.0, ""), f"{foot}: below the body is the next page's top"
    doc.close()
