"""Chapter openers with a "Unit n" line and a big chapter number above the title
(outsider audit row #1, 10 Dec 2026): the cut must go above the WHOLE opener, so
each chapter file starts with its own unit line and number and the chapter before
it does not end with a strip of the next opener. Made-up Biology book, generated
inside the test's tmp_path; a text-layer copy and a pictures-only copy (OCR)."""
from __future__ import annotations

import pymupdf
import pytest

import _books
from splitplus import ocr
from splitplus.fingerprint import fingerprint
from splitplus.models import BookPlan, Section, SectionKind
from splitplus.subsections import find_subsections
from splitplus.subsections.pagelines import read_page

try:
    ocr.engine_language()
    HAVE_OCR = True
except ocr.OcrUnavailable:  # pragma: no cover - depends on the PC
    HAVE_OCR = False

W, H = 595, 842
PAGES = 13
# page -> (baseline of the first opener line, unit line or None, number, title)
OPENERS = {
    1: (95, "Unit 1", "1", "THE LIVING WORLD"),
    4: (95, "Unit 1", "2", "PLANT KINGDOM"),        # top of the page: the whole page is chapter 2's
    8: (430, "Unit 2", "3", "CELL STRUCTURE"),      # part-way down: cut above "Unit 2"
    11: (430, None, "4", "BIOMOLECULES"),           # no unit line: cut above the big "4"
}
CHAPTERS = [(1, 3, "The Living World", "1"), (4, 7, "Plant Kingdom", "2"),
            (8, 10, "Cell Structure", "3"), (11, 13, "Biomolecules", "4")]


def _opener(page, top: float, unit: str | None, num: str, title: str) -> None:
    if unit:   # a plain, small, left-set line: not a heading by its look
        page.insert_text((60, top), unit, fontsize=11, fontname="helv")
    for y, size, text in ((top + 55, 40, num), (top + 105, 22, title)):
        tw = pymupdf.get_text_length(text, "hebo", size)
        page.insert_text(((W - tw) / 2, y), text, fontsize=size, fontname="hebo")


def make_unit_book(path):
    doc = pymupdf.open()
    for p in range(1, PAGES + 1):
        page = doc.new_page(width=W, height=H)
        page.insert_text((60, 30), "Biology for Class 11", fontsize=8, fontname="helv")   # running head
        o = OPENERS.get(p)
        busy = (0 if o[0] < 200 else o[0] - 20, o[0] + 145) if o else (-1, -1)
        y, i = 70, 0
        while y < 790:
            if not busy[0] <= y <= busy[1]:
                page.insert_text((60, y), f"Body {p}.{i}: cells tissue organ plant animal growth",
                                 fontsize=10, fontname="helv")
                i += 1
            y += 15
        if o:
            _opener(page, *o)
        page.insert_text((W / 2 - 8, 820), f"({p})", fontsize=9, fontname="helv")
    doc.save(str(path), garbage=3, deflate=True)
    doc.close()
    return path


def _plan(pdf):
    return BookPlan(str(pdf), fingerprint(pdf), PAGES,
                    sections=[Section(a, b, SectionKind.CHAPTER, t, n) for a, b, t, n in CHAPTERS])


@pytest.fixture(scope="module")
def books(tmp_path_factory):
    d = tmp_path_factory.mktemp("units")
    text = make_unit_book(d / "biology.pdf")
    return text, _books.make_picture_book(d / "biology_pictures.pdf", text)


def _opener_lines(text_pdf, page_no: int):
    """(last body line above the opener, first opener line), read from the text layer."""
    with pymupdf.open(text_pdf) as doc:
        pl = read_page(doc[page_no - 1], page_no)
    first = next(ln for ln in pl.lines if ln.text and (ln.text.startswith("Unit")
                                                       or ln.text.strip() == OPENERS[page_no][2]))
    body = [ln for ln in pl.lines if ln.text and ln.text.startswith("Body") and ln.y1 <= first.y0]
    return max(body, key=lambda ln: ln.y1), first


def _check(plan, text_pdf):
    assert plan.check() == []
    s1, s2, s3, s4 = sorted(plan.sections, key=lambda s: s.start_page)
    # an opener at the top of its page: the whole page is the new chapter's, nothing asked
    assert (s2.start_page, s2.start_y) == (4, 0.0), f"chapter 2 cut at {s2.start_y} on page 4"
    assert (s1.end_page, s1.end_y) == (3, 1.0)
    assert "check the cut" not in s2.why
    # part-way down: the cut lies between the last body line and the opener's FIRST line
    for prev, s, page in ((s2, s3, 8), (s3, s4, 11)):
        body, first = _opener_lines(text_pdf, page)
        assert s.start_page == page and prev.end_page == page and prev.end_y == s.start_y
        assert body.y1 - 0.004 <= s.start_y <= first.y0 + 0.002, \
            f"page {page}: cut at {s.start_y}, opener starts at {first.y0:.3f}, body ends {body.y1:.3f}"


def test_only_opener_lines_count_as_part_of_the_opener():
    from splitplus.subsections.finder import _opener_furniture, _opener_top
    from splitplus.subsections.pagelines import Line, PageLines

    def L(text, **kw):
        return Line(y0=0.5, y1=0.52, x0=0.1, x1=0.9, text=text, **kw)
    for t in ("Unit 2", "UNIT II", "Chapter", "Chapter 7:", "Lesson 3", "unit-4"):
        assert _opener_furniture(L(t)), t
    assert _opener_furniture(L("12", big=True)) and _opener_furniture(L("IV", centred=True))
    assert _opener_furniture(L("UNIT 2 THE CELL", big=True))
    for t in ("Unit cell is the smallest repeating part", "Chapter summary", "Unity of life",
              "Unit 2 of this book covers cells", "4."):   # last two: not heading-like
        assert not _opener_furniture(L(t)), t
    assert not _opener_furniture(L("", big=True)), "a wide unread mark is a picture, not a number"
    # the climb stops at an ordinary line: a body line ending in a label word stays with its chapter
    body = Line(y0=0.30, y1=0.32, x0=0.1, x1=0.9, text="the last line of the chapter before")
    num = Line(y0=0.34, y1=0.40, x0=0.47, x1=0.53, text="3", big=True, centred=True)
    title = Line(y0=0.42, y1=0.45, x0=0.3, x1=0.7, text="CELL STRUCTURE", big=True)
    far = Line(y0=0.10, y1=0.12, x0=0.1, x1=0.9, text="Unit 2")
    assert _opener_top(PageLines(1, "text", [body, num, title]), title) is num
    assert _opener_top(PageLines(1, "text", [far, num, title]), title) is num, "too far above to belong"


def test_unit_and_number_lines_go_with_their_chapter_text_layer(books):
    text, _ = books
    _check(find_subsections(text, _plan(text)), text)


@pytest.mark.skipif(not HAVE_OCR, reason="Windows OCR unavailable")
def test_unit_and_number_lines_go_with_their_chapter_pictures(books):
    text, pic = books
    _check(find_subsections(pic, _plan(pic)), text)


def _title_page(path, top: float, body: bool):
    """A title set over three lines, then "CHAPTER LEARNING OBJECTIVES" under it."""
    doc = pymupdf.open()
    for p in (1, 2):
        page = doc.new_page(width=W, height=H)
        for y in range(60, 780, 15):
            if p == 1 or (body and y < top - 60) or y > top + 120:
                page.insert_text((60, y), f"Body {p}: cells tissue organ plant animal growth {y}", fontsize=10)
        if p == 2:
            for k, text in enumerate(("Transport of Water", "and Simple", "Minerals")):
                page.insert_text((330, top + 32 * k), text, fontsize=24, fontname="hebo")
            page.insert_text((330, top + 100), "CHAPTER LEARNING OBJECTIVES", fontsize=13, fontname="hebo")
    doc.save(str(path))
    doc.close()
    s = [Section(1, 1, SectionKind.CHAPTER, "Cell Structure", "1"),
         Section(2, 2, SectionKind.CHAPTER, "Transport of Water and Simple Minerals", "2")]
    plan = BookPlan(str(path), "fp", 2, sections=s)
    from splitplus.subsections import finder
    with pymupdf.open(str(path)) as d:
        finder._refine_starts(plan, {2: read_page(d[1], 2)})
    return plan


def test_a_title_over_three_lines_is_never_cut_from_its_chapter(tmp_path):
    plan = _title_page(tmp_path / "top.pdf", 85, body=False)     # the whole page is chapter 2's
    assert plan.sections[1].start_y == 0 and plan.sections[0].end_page == 1
    assert plan.sections[1].why == ""
    plan = _title_page(tmp_path / "mid.pdf", 430, body=True)     # part-way down: above the title's first line
    assert 0.40 < plan.sections[1].start_y < 0.485 and plan.sections[0].end_page == 2
