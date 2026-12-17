"""Part headings a scan's hidden text layer read badly (17 Dec 2026).

A made-up scanned chapter: each page is a picture with a good hidden text layer,
except the part headings. They are set in SMALL CAPITALS, which the layer read as
"AssBnrroN-REAsoN BasBo MCQs", or among the ornaments of a banner, read as
"-, :t EXERCISE ;i" inside a line of junk. The part search must read those lines
again from the picture. And a back section the book divides into "PART A: ..." and
"PART B: ..." gets those two as its parts, not every heading inside them.
"""
from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from splitplus import ocr
from splitplus.models import BookPlan, Certainty, Section, SectionKind, SubKind, SubSection
from splitplus.subsections import find_subsections, finder
from splitplus.subsections import pagelines as pgl
from splitplus.subsections.pagelines import Line, PageLines

try:
    ocr.engine_language()
    HAVE_OCR = True
except ocr.OcrUnavailable:  # pragma: no cover - depends on the PC
    HAVE_OCR = False

W, H = 595, 842
WORDS = ("partner capital profit ratio goodwill share firm interest drawings salary deed "
         "account balance reserve loss sacrifice gain").split()

# page -> (y of the heading's baseline, heading as printed, heading as the layer read it)
HEADS = {
    2: (300, "ASSERTION-REASON BASED MCQS", "AssBnrroN-REAsoN BasBo MCQs"),
    3: (420, "EXERCISE", ".. .-.s' '\\::i\\, -' \"=*\\s\\.--.'- .\\i.ir- - * -, :t EXERCISE ;i \"l -r., : . =^A/'rz'.a"),
    4: (250, "MISSING VALUE QUESTIONS", "MrsstNc Var.uB qunsrroNs"),
    5: (90, "TEST YOUR KNOWLEDGE", None),    # on a banner the layer left out altogether
}
PAGES = 6


def _body(p: int, i: int) -> str:
    return f"Question {i} on page {p}: " + " ".join(WORDS[(p * 5 + i * 3 + k) % len(WORDS)] for k in range(8)) + "."


def _write(page: pymupdf.Page, p: int, printed: bool) -> None:
    """The page as printed (printed=True) or its hidden layer (render_mode 3)."""
    mode = 0 if printed else 3
    if p == 1:
        page.insert_text((60, 90), "CHAPTER 3 RECONSTITUTION OF A FIRM", fontsize=20, fontname="hebo",
                         render_mode=mode)
    head = HEADS.get(p)
    i, y = 0, 130 if p == 1 else 70
    while y < 790:
        if not (head and head[0] - 30 <= y <= head[0] + 14):
            page.insert_text((60, y), _body(p, i), fontsize=10, fontname="helv", render_mode=mode)
            i += 1
        y += 15
    if head:
        by, good, bad = head
        if printed:
            if bad is None:
                tw = pymupdf.get_text_length(good, "hebo", 16)
                page.draw_rect(pymupdf.Rect((W - tw) / 2 - 14, by - 18, (W + tw) / 2 + 14, by + 6),
                               color=None, fill=(0.75, 0.75, 0.75))
                page.insert_text(((W - tw) / 2, by), good, fontsize=16, fontname="hebo")
            elif good == "EXERCISE":
                page.draw_line((60, by - 6), (220, by - 6), width=2)
                page.draw_line((370, by - 6), (535, by - 6), width=2)
                page.insert_text((240, by), good, fontsize=16, fontname="hebo")
            else:
                page.insert_text((60, by), good, fontsize=16, fontname="hebo")
        elif bad is None:
            pass
        elif good == "EXERCISE":
            page.insert_text((40, by), bad, fontsize=11, fontname="helv", render_mode=3)
        else:
            page.insert_text((60, by), bad, fontsize=16, fontname="helv", render_mode=3)


def make_book(path: Path) -> Path:
    printed = pymupdf.open()
    for p in range(1, PAGES + 1):
        _write(printed.new_page(width=W, height=H), p, True)
    out = pymupdf.open()
    for p in range(1, PAGES + 1):
        pix = printed[p - 1].get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
        page = out.new_page(width=W, height=H)
        page.insert_image(page.rect, stream=pix.tobytes("png"))
        _write(page, p, False)
    out.save(str(path), garbage=3, deflate=True)
    out.close()
    printed.close()
    return path


@pytest.fixture(scope="module")
def book(tmp_path_factory):
    return make_book(tmp_path_factory.mktemp("garbled") / "scan.pdf")


def _plan(pdf) -> BookPlan:
    return BookPlan(str(pdf), "fp", PAGES, sections=[
        Section(1, PAGES, SectionKind.CHAPTER, "Reconstitution of a Firm", "3")])


@pytest.mark.skipif(not HAVE_OCR, reason="Windows OCR unavailable")
def test_badly_read_headings_are_read_again_from_the_picture(book):
    parts = find_subsections(book, _plan(book)).sections[0].subsections
    got = [(x.start_page, x.kind, x.title) for x in parts]
    assert got == [(1, SubKind.THEORY, "Theory"),
                   (2, SubKind.OBJECTIVE, "Assertion-Reason Questions"),
                   (3, SubKind.EXERCISES, "Exercises"),
                   (4, SubKind.EXERCISES, "Missing Value Questions"),
                   (5, SubKind.EXERCISES, "Chapter Test")], got
    for x in parts[1:]:
        assert x.certainty == Certainty.SURE
        y = HEADS[x.start_page][0] / H
        if x.start_page == 5:
            assert x.start_y == 0.0          # nothing of the page above it
        else:
            assert y - 0.06 < x.start_y < y, (x.title, x.start_y)   # cut just above the heading


@pytest.mark.skipif(not HAVE_OCR, reason="Windows OCR unavailable")
def test_the_whole_heading_is_read_where_the_layer_holds_a_piece_of_it(book):
    doc = pymupdf.open(book)
    try:
        page = doc[1]
        pl = pgl.read_text_layer(page, 2)
        head = next(ln for ln in pl.lines if "MCQ" in (ln.text or "").upper())
        assert head.text.upper().replace(" ", "") == "ASSERTION-REASONBASEDMCQS"
        # a layer that holds only the middle of it ("RpasoN BesBn")
        piece = Line(head.y0, head.y1, 0.30, 0.55, "RpasoN BesBn", 16, big=True, alone=True)
        img = pgl.render_gray(page, pgl.OCR_DPI)
        from splitplus.subsections.headings import match_heading
        pgl._reread_in_place(img, [piece], match_heading)
        assert match_heading(piece.text) is not None and piece.x0 < 0.15, (piece.text, piece.x0)
    finally:
        doc.close()


@pytest.mark.parametrize("text, odd", [
    ("AssBnrroN-REAsoN BasBo MCQs", True),
    ("CoNrpBreNCY BAsED QuesrroNs", True),
    ("Mulnple CsoIcB Quesrtons (MC", True),
    ("(c) RamT300andMohan{200. (d) Noneofthese.", False),   # an answer line
    ("X's CapitalA/c ...Dr. 6,000", False),                   # an entry: figures
    ("Multiple Choice Questions", False),                     # read well
    ("McDonald and the Accounting Standards Board", False),   # one name among plain words
])
def test_small_capitals_read_as_a_jumble(text, odd):
    assert pgl._small_caps_misread(Line(0.3, 0.32, 0.1, 0.6, text, 12, big=True)) is odd


def _banner_page(path: Path, banner: str = "TEST YOUR KNOWLEDGE", junk: bool = True) -> Path:
    """One scanned page: a banner heading the layer has no word of, and lower down a
    big mark the layer holds as junk ("- -\\") where nothing is printed."""
    def write(page, printed):
        mode = 0 if printed else 3
        if printed:
            tw = pymupdf.get_text_length(banner, "hebo", 16)
            page.draw_rect(pymupdf.Rect((W - tw) / 2 - 14, 72, (W + tw) / 2 + 14, 96),
                           color=None, fill=(0.75, 0.75, 0.75))
            page.insert_text(((W - tw) / 2, 90), banner, fontsize=16, fontname="hebo")
        elif junk:
            page.insert_text((60, 330), "- -\\", fontsize=18, fontname="helv", render_mode=3)
        for i, y in enumerate(range(130, 790, 15)):
            if not 300 <= y <= 345:
                page.insert_text((60, y), _body(9, i), fontsize=10, fontname="helv", render_mode=mode)
    printed = pymupdf.open()
    write(printed.new_page(width=W, height=H), True)
    out = pymupdf.open()
    pix = printed[0].get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
    page = out.new_page(width=W, height=H)
    page.insert_image(page.rect, stream=pix.tobytes("png"))
    write(page, False)
    out.save(str(path))
    return path


@pytest.mark.skipif(not HAVE_OCR, reason="Windows OCR unavailable")
def test_an_empty_band_is_read_even_when_a_garbled_line_stays(tmp_path, monkeypatch):
    """A page of answer options read as junk goes to the picture reading, which fills
    its places with the options; the banner the layer left out must still be read (as
    on a made-up book's "Test Your Knowledge" page)."""
    doc = pymupdf.open(_banner_page(tmp_path / "banner.pdf"))
    try:
        calls = []
        monkeypatch.setattr(pgl, "read_picture", lambda *a, **k: calls.append(1) or PageLines(1, "ocr", []))
        pl = pgl.read_text_layer(doc[0], 1)
        texts = [ln.text for ln in pl.lines]
        assert calls                                                  # the page went to step 2
        assert any((t or "").upper() == "TEST YOUR KNOWLEDGE" for t in texts), texts
    finally:
        doc.close()


@pytest.mark.skipif(not HAVE_OCR, reason="Windows OCR unavailable")
def test_an_empty_band_adds_only_a_clear_heading(tmp_path):
    """A chapter's title on a banner ("Some Basic Concept") is not the part "Basic Concepts"."""
    doc = pymupdf.open(_banner_page(tmp_path / "title.pdf", "SOME BASIC CONCEPT", junk=False))
    try:
        pl = pgl.read_text_layer(doc[0], 1)
        assert not any("BASIC" in (ln.text or "").upper() for ln in pl.lines)
    finally:
        doc.close()


def test_two_capitals_out_of_place_among_more_words():
    line = Line(0.3, 0.32, 0.1, 0.6, "fr,cnse Siuov BasBn Mur-np^r-B CHo.rce egesrroxs)", 12, big=True)
    assert pgl._small_caps_misread(line)


def test_lines_most_like_a_heading_are_read_first():
    entries = [Line(0.1 + 0.03 * k, 0.12 + 0.03 * k, 0.3, 0.6, f"i. Seema's Capital A,/c ...Dr. T {k}0,000",
                    8, centred=True) for k in range(7)]
    head = Line(0.6, 0.63, 0.4, 0.6, "EXBRCISE l:i", 13, big=True, centred=True, alone=True)
    assert sorted(entries + [head], key=pgl._heading_first)[0] is head


def test_bands_the_layer_left_empty():
    lines = [Line(0.04, 0.05, 0.5, 0.9, "running head"), Line(0.12, 0.14, 0.1, 0.9, "a"),
             Line(0.15, 0.17, 0.1, 0.9, "b"), Line(0.30, 0.32, 0.1, 0.9, "c"), Line(0.94, 0.96, 0.1, 0.9, "d")]
    gaps = pgl._gaps(PageLines(1, "text", lines))
    assert [(round(a, 2), round(b, 2)) for a, b in gaps] == [(0.07, 0.12), (0.17, 0.30), (0.32, 0.94)]


def test_a_heading_read_again_must_read_clearly():
    from splitplus.subsections.headings import match_heading
    assert not pgl._sure(match_heading("Some Basic Concept"))     # a chapter's title, not "Basic Concepts"
    assert pgl._sure(match_heading("CASE STUDY BASED MULTIPLE CIIOICE QUESTIONS"))


def test_a_sentence_ending_in_more_words_is_not_a_heading():
    from splitplus.subsections.headings import match_heading
    assert match_heading("March, 2026 on the following terms:") is None
    assert match_heading("MATCH THE FOLLOWING").heading.title == "Match the Following"
    # a heading read badly, with no figures on it, is still one (a made-up book's scan)
    assert match_heading("very short Anniif;iisype Questions").heading.title == "Very Short Answer Questions"


def test_a_line_must_look_like_a_heading_to_be_read_again():
    assert not pgl._small_caps_misread(Line(0.3, 0.32, 0.1, 0.6, "AssBnrroN-REAsoN BasBo MCQs", 9))


@pytest.mark.parametrize("text, found", [
    ("-, :t EXERCISE ;i \"l -r., : . =^A/'rz'", True),
    ("Do the EXERCISE on page 3 before class", False),   # a plain line, no ornaments
    ("=*\\s\\.--. PROFIT ;i \"l -r., :", False),       # a word, not a heading
    ("=*\\s\\.--. PRACTICAL PROBLEMX ;i \"l -r., :", False),   # only nearly a heading: not read again
])
def test_a_heading_word_among_ornaments(text, found):
    from splitplus.subsections.headings import match_heading
    assert pgl._heading_in_junk(text, match_heading) is found


# ------------------------------------------------------------ the book's own parts

def _line(y, text, **kw):
    return Line(y, y + 0.02, 0.1, 0.7, text, 12, **kw)


def _past_questions(part_b: str = "PART B: PRACTICAL PROBLEMS"):
    """A back section of past questions: PART A (theory) and PART B (problems), each with
    MCQs and Assertion-Reason headings for every chapter."""
    s = Section(1, 6, SectionKind.CHAPTER, "Past Examination Questions")
    pages = {
        1: PageLines(1, "text", [_line(0.09, "Past Examination Questions", big=True),
                                 _line(0.18, "PART A: ACCOUNTING THEORY", big=True, centred=True),
                                 _line(0.26, "MULTIPLE CHOICE QUESTIONS (MCQs)", big=True),
                                 _line(0.4, "Q.1. The business of a partnership firm may be carried on by")]),
        2: PageLines(2, "text", [_line(0.3, "ASSERTION-REASON BASED MCQs", big=True),
                                 _line(0.5, "Assertion (A): Partners share profits.")]),
        3: PageLines(3, "text", [_line(0.2, "MULTIPLE CHOICE QUESTIONS (MCQs)", big=True),
                                 _line(0.5, "Q.7. Goodwill is valued at three years' purchase.")]),
        4: PageLines(4, "text", [_line(0.08, part_b, big=True, centred=True),
                                 _line(0.3, "Q.1. A, B and C were partners in a firm.")]),
        5: PageLines(5, "text", [_line(0.1, "PART B: PRACTICAL PROBLEMS", big=True, centred=True),
                                 _line(0.4, "SHORT ANSWER QUESTIONS", big=True)]),
        6: PageLines(6, "text", [_line(0.5, "Q.9. Prepare the Revaluation Account.")]),
    }
    return s, pages


def test_a_section_the_book_divides_into_parts_gets_those_parts():
    s, pages = _past_questions()
    parts = finder._parts_of(s, pages)
    got = [(x.start_page, x.title, x.short, x.kind) for x in parts]
    assert got == [(1, "Part A: Accounting Theory", "Part A", SubKind.THEORY),
                   (4, "Part B: Practical Problems", "Part B", SubKind.EXERCISES)], got
    assert parts[0].start_y == s.start_y and parts[1].start_y == 0.0


def test_a_numbered_chapter_is_not_divided_into_book_parts():
    """A chapter's "Part I: Balance Sheet", "Part II: ..." are topics of its theory."""
    s, pages = _past_questions()
    s.number = "3"
    titles = [x.title for x in finder._parts_of(s, pages)]
    assert not any(t.startswith("Part ") for t in titles), titles


def test_book_parts_must_run_in_order():
    s, pages = _past_questions(part_b="PART C: PRACTICAL PROBLEMS")
    del pages[5]
    titles = [x.title for x in finder._parts_of(s, pages)]
    assert not any(t.startswith("Part ") for t in titles), titles


def test_one_part_a_alone_does_not_divide_the_section():
    s, pages = _past_questions(part_b="Q.1. A, B and C were partners in a firm.")
    del pages[5]
    titles = [x.title for x in finder._parts_of(s, pages)]
    assert not any(t.startswith("Part ") for t in titles)
    assert "Assertion-Reason Questions" in titles and "Multiple Choice Questions" in titles


@pytest.mark.parametrize("text, kw, found", [
    ("PART A: ACCOUNTING THEORY", {"big": True}, ("A", "ACCOUNTING THEORY")),
    ("Part II - Practical Problems", {"centred": True}, ("II", "Practical Problems")),
    ("PART A: ACCOUNTING THEORY", {}, None),                        # body size, not a heading
    ("Part a of the question is compulsory", {"big": True}, None),  # a sentence
    ("PART B", {"big": True}, None),                                 # no name: a paper's section
])
def test_book_part_heading(text, kw, found):
    assert finder.book_part(_line(0.3, text, **kw)) == found


def test_a_page_read_again_keeps_the_book_parts():
    """A heading found on a page read again after a turn is inside the book's part."""
    a = SubSection(1, 0.0, SubKind.THEORY, "Part A: Accounting Theory", Certainty.SURE,
                   f"{finder.BOOK_PART_WHY} 'PART A' on page 1", "Part A")
    mcq = SubSection(3, 0.2, SubKind.OBJECTIVE, "Multiple Choice Questions", Certainty.SURE, "", "MCQs")
    b = SubSection(4, 0.0, SubKind.EXERCISES, "Part B: Practical Problems", Certainty.SURE,
                   f"{finder.BOOK_PART_WHY} 'PART B' on page 4", "Part B")
    assert finder.inside_part([a], mcq)
    assert not finder.inside_part([a], b)
    assert finder.inside_part([a, b], b)
