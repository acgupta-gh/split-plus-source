"""Generated test books with chapters, sub-section headings and a chapter
that starts half-way down a page. Shared by test_subsections and
test_export_extras. Every book is made inside the test's tmp_path."""
from __future__ import annotations

from pathlib import Path


import pymupdf

W, H = 595, 842
BODY_TOP, BODY_BOTTOM, STEP = 70, 790, 15

# page -> list of (y in points, kind, text); kind: title / heading / shaded
LAYOUT: dict[int, list[tuple[float, str, str]]] = {
    1: [(80, "title", "CHAPTER 1 MOTION AND ITS LAWS")],
    3: [(430, "heading", "MULTIPLE CHOICE QUESTIONS")],
    4: [(80, "shaded", "SHORT ANSWER QUESTIONS")],
    6: [(430, "title", "CHAPTER 2 FORCE AND PRESSURE")],
    8: [(400, "heading", "ASSERTION-REASON QUESTIONS")],
    9: [(300, "heading", "ANSWERS")],
    10: [(500, "heading", "LONG ANSWER QUESTIONS")],
}
PAGES = 11


def rest_left_out(plan):
    """A plan must cover every page (review, 6 Dec 2026: check() refuses gaps). Tests
    that export only a few pages add the rest as left-out sections, appended so the
    indexes of the sections under test do not move."""
    from splitplus.models import Section, SectionKind
    taken = {p for s in plan.sections for p in range(s.start_page, s.end_page + 1)}
    free = [p for p in range(1, plan.page_count + 1) if p not in taken]
    runs: list[list[int]] = []
    for p in free:
        if runs and p == runs[-1][1] + 1:
            runs[-1][1] = p
        else:
            runs.append([p, p])
    plan.sections.extend(Section(a, b, SectionKind.FRONT_MATTER, "Not in this test", included=False)
                         for a, b in runs)
    return plan
# what the finder should report (page, kind value, title)
EXPECTED = {
    1: [(1, "theory", "Theory"), (3, "objective", "Multiple Choice Questions"),
        (4, "exercises", "Short Answer Questions")],
    2: [(6, "theory", "Theory"), (8, "objective", "Assertion-Reason Questions"),
        (10, "exercises", "Long Answer Questions")],
}
CH2_CUT = 0.48   # the gap above the chapter 2 heading (baseline 430 of 842) on page 6

WORDS = ("motion force energy body speed mass time rest friction pressure density volume "
         "acceleration velocity distance gravity weight object surface balance").split()


def _body_line(page_no: int, i: int) -> str:
    ws = [WORDS[(page_no * 7 + i * 3 + k) % len(WORDS)] for k in range(9)]
    return f"Line {i} of page {page_no}: " + " ".join(ws) + "."


def make_text_book(path: Path) -> Path:
    doc = pymupdf.open()
    for p in range(1, PAGES + 1):
        page = doc.new_page(width=W, height=H)
        blocks = sorted(LAYOUT.get(p, []))
        busy = [(y - 22, y + 26) for y, _, _ in blocks]
        i = 0
        y = BODY_TOP
        while y < BODY_BOTTOM:
            if not any(a <= y <= b for a, b in busy):
                text = _body_line(p, i)
                if p == 6 and y < CH2_CUT * H:
                    text = f"TOPHALF{p} " + text
                elif p == 6:
                    text = f"BOTTOMHALF{p} " + text
                page.insert_text((60, y), text, fontsize=10, fontname="helv")
                i += 1
            y += STEP
        for y, kind, text in blocks:
            size = 22 if kind == "title" else 16
            tw = pymupdf.get_text_length(text, "hebo", size)
            x = (W - tw) / 2
            if kind == "shaded":
                page.draw_rect(pymupdf.Rect(x - 12, y - size, x + tw + 12, y + 6), color=None,
                               fill=(0.8, 0.8, 0.8))
            page.insert_text((x, y), text, fontsize=size, fontname="hebo")
        page.insert_text((W / 2 - 8, 820), f"({p})", fontsize=9, fontname="helv")
    doc.save(str(path), garbage=3, deflate=True)
    doc.close()
    return path


def make_picture_book(path: Path, text_book: Path, dpi: int = 200) -> Path:
    """The same pages as pictures only (no text layer), like a scan."""
    src = pymupdf.open(text_book)
    out = pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        p = out.new_page(width=page.rect.width, height=page.rect.height)
        p.insert_image(p.rect, stream=pix.tobytes("png"))
    out.save(str(path), garbage=3, deflate=True)
    out.close()
    src.close()
    return path
