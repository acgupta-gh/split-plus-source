"""A scanned page is read WHOLE, so a part that begins half-way down is found too (31 Dec 2026).

Only the lines that looked most like headings were read, six to a page from the top. On paper with a
tint every line looked like one, and the headings further down were never read: 28 of 49 parts in his book."""
import numpy as np
import pymupdf
import pytest

from splitplus import ocr
from splitplus.models import BookPlan, Certainty, Section, SectionKind
from splitplus.subsections import finder, pagelines as P
from splitplus.subsections.headings import match_heading

W, H = 595, 842
try:
    ocr.engine_language()
    HAVE_OCR = True
except Exception:  # noqa: BLE001
    HAVE_OCR = False
needs_ocr = pytest.mark.skipif(not HAVE_OCR, reason="Windows OCR unavailable")
BODY = "Asha and Bina share the profits of the firm in the ratio of three to two after"


def scan(path, heads=(), tint=0.80, body=BODY, pages=1, layer=False):
    """A picture-only page (or one with a hidden layer that lacks the headings): body lines from top to
    bottom on tinted paper; heads = (y, text, size, x or None for the middle), {page: heads} for several."""
    out = pymupdf.open()
    for n in range(pages):
        d = pymupdf.open()
        pg = d.new_page(width=W, height=H)
        pg.draw_rect(pg.rect, color=None, fill=(tint, tint, tint))
        mine = heads.get(n, ()) if isinstance(heads, dict) else heads
        rows = [y for y in range(70, 790, 15) if not any(-26 < y - hy < 22 for hy, *_ in mine)]
        for y in rows:
            pg.insert_text((60, y), f"{y}. {body}", fontsize=10, fontname="helv")
        for y, text, size, x in mine:
            tw = pymupdf.get_text_length(text, fontname="hebo", fontsize=size)
            pg.insert_text(((W - tw) / 2 if x is None else x, y), text, fontsize=size, fontname="hebo")
        page = out.new_page(width=W, height=H)
        page.insert_image(page.rect, stream=pg.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY).tobytes("png"))
        if layer:
            for y in rows:
                page.insert_text((60, y), f"{y}. {body}", fontsize=10, fontname="helv", render_mode=3)
    out.save(str(path))
    return path


def heads_on(path, n=0):
    with pymupdf.open(path) as d:
        pl = P.read_page(d[n], n + 1)
    return pl, [(match_heading(ln.text).heading.short, round(ln.y0, 2)) for ln in pl.seen_by("parts").lines
                if ln.text and match_heading(ln.text)]


@needs_ocr
@pytest.mark.parametrize("tint", [0.72, 0.80, 0.86, 1.0])
def test_headings_half_way_down_a_tinted_page_are_read(tmp_path, tint):
    path = scan(tmp_path / "t.pdf", [(400, "EXERCISE", 12, None), (640, "MISSING VALUE QUESTIONS", 11, 60)], tint)
    pl, got = heads_on(path)
    assert pl.method == "ocr"
    assert [k for k, _ in got] == ["Exercises", "Missing Value"], got
    assert abs(got[0][1] - 389 / H) < 0.02 and abs(got[1][1] - 630 / H) < 0.02


@needs_ocr
def test_a_heading_the_hidden_text_left_out_is_read_in_the_picture(tmp_path):
    path = scan(tmp_path / "l.pdf", [(400, "CASE STUDY BASED MULTIPLE CHOICE QUESTIONS", 11, 60)], layer=True)
    pl, got = heads_on(path)
    assert pl.method == "text" and [k for k, _ in got] == ["Case-Based"], got


@needs_ocr
def test_ordinary_lines_make_no_heading(tmp_path):
    path = scan(tmp_path / "n.pdf", body="the exercise and the answers of the test are given in the next chapter of it")
    assert heads_on(path)[1] == []


@needs_ocr
def test_the_part_is_cut_above_its_heading_and_through_no_print(tmp_path):
    path = scan(tmp_path / "c.pdf", {0: (), 1: [(400, "EXERCISE", 12, None)], 2: ()}, pages=3)
    s = Section(1, 3, SectionKind.CHAPTER, "Goodwill", "2", certainty=Certainty.SURE)
    plan = finder.find_subsections(path, BookPlan(str(path), "1:a", 3, sections=[s]))
    parts = [(x.start_page, x.short, x.certainty) for x in plan.sections[0].subsections]
    assert parts == [(1, "Theory", Certainty.SURE), (2, "Exercises", Certainty.SURE)]
    assert 373 / H < plan.sections[0].subsections[1].start_y < 391 / H


class _O:
    def __init__(self, text, y, x=0.4, w=0.2, h=0.012):
        self.text, self.y, self.x, self.w, self.h, self.height = text, y * 1263, x * 893, w * 893, h * 1263, h * 1263


def _whole(monkeypatch, pl, *lines, ordinary=8):
    monkeypatch.setattr(P, "WHOLE_SCALE", 1.0)
    body = [_O("ordinary words of the page", 0.1 + i * 0.02, 0.1, 0.8, 0.010) for i in range(ordinary)]
    monkeypatch.setattr(P.ocr, "ocr_image", lambda img: type("R", (), {"lines": [*body, *lines]})())
    P._read_whole(np.full((1263, 893), 255, np.uint8), pl)
    return [ln.text for ln in pl.seen_by("parts").lines]


def test_a_heading_known_already_is_not_added_twice(monkeypatch):
    pl = P.PageLines(1, "ocr", [P.Line(0.5, 0.512, 0.4, 0.6, "EXERCISE", centred=True)])
    assert _whole(monkeypatch, pl, _O("EXERCISE", 0.501)) == ["EXERCISE"]


def test_a_doubtful_reading_gives_way_to_a_clear_one(monkeypatch):
    bad = "MULTIPLE CHOICE QUESTIONS abcdefg"
    assert match_heading(bad) is not None and not match_heading(bad).sure
    pl = P.PageLines(1, "ocr", [P.Line(0.5, 0.512, 0.3, 0.7, bad, centred=True)])
    assert _whole(monkeypatch, pl, _O("MULTIPLE CHOICE QUESTIONS", 0.5)).count("MULTIPLE CHOICE QUESTIONS") == 1
    assert bad not in [ln.text for ln in pl.seen_by("parts").lines]


def test_a_doubtful_reading_of_the_whole_page_adds_nothing(monkeypatch):
    assert _whole(monkeypatch, P.PageLines(1, "ocr", []), _O("MULTIPLE CHOICE QUESTIONS abcdefg", 0.5)) == []


def test_a_scan_with_words_is_still_read_where_windows_cannot_read_pictures(tmp_path, monkeypatch):
    path = scan(tmp_path / "w.pdf", layer=True)

    def none(*a, **k):
        raise ocr.OcrUnavailable("no language")
    monkeypatch.setattr(P.ocr, "ocr_image", none)
    with pymupdf.open(path) as d:
        assert len(P.read_page(d[0], 1).lines) > 40


@needs_ocr
@pytest.mark.parametrize("top, at", [(400, (373, 391)), (62, (0, 0))])
def test_the_banner_questions_goes_with_the_heading_under_it(tmp_path, top, at):
    path = scan(tmp_path / "q.pdf", {0: (), 1: [(top, "QUESTIONS", 13, None), (top + 26, "MULTIPLE CHOICE QUESTIONS (MCQs)", 11, 60)], 2: ()},
                pages=3)
    s = Section(1, 3, SectionKind.CHAPTER, "Goodwill", "2", certainty=Certainty.SURE)
    x = finder.find_subsections(path, BookPlan(str(path), "1:a", 3, sections=[s])).sections[0].subsections[1]
    assert (x.start_page, x.short) == (2, "MCQs") and at[0] / H <= x.start_y <= at[1] / H


@pytest.mark.parametrize("text, x, w, taken", [
    ("[Textbook Question]", 0.72, 0.13, False),         # at the end of a question
    ("theory.", 0.53, 0.06, False),                     # the last word of a sentence
    ("Solutions", 0.04, 0.11, False),                   # the label "Solution:" in front of a sum
    ("Summary", 0.44, 0.12, True),                      # one word, but in the middle
    ("ANSWERS", 0.04, 0.12, True),                      # one word in capitals
    ("Long Answer Type Questions", 0.07, 0.26, True),
])
def test_what_is_not_said_as_a_heading_is_not_one(monkeypatch, text, x, w, taken):
    line = _O(text, 0.171, x, w, 0.02)                  # larger than the lines round it, and close to them
    assert (text in _whole(monkeypatch, P.PageLines(1, "ocr", []), line)) is taken


def test_answers_to_a_test_named_in_quotes():
    assert match_heading("Answers to 'SELF ASSESSMENT TESTS' Questions").heading.short == "Answers"


# ---------------------------------------------------- a picture beside the heading

def _icon_page(swollen_text):
    """The last answer, white, a banner with a tall picture at its left, the first question."""
    img = np.full((1650, 1200), 255, np.uint8)
    for y in (0.10, 0.13, 0.16, 0.19):
        img[int(y * 1650):int(y * 1650) + 14, 100:1000:9] = 0          # printed lines
    img[int(0.218 * 1650):int(0.300 * 1650), 80:160] = 60              # the picture
    img[int(0.250 * 1650):int(0.280 * 1650), 200:1100] = 60            # the banner
    img[int(0.32 * 1650):int(0.32 * 1650) + 14, 100:1000:9] = 0
    boxes = [P.Line(y, y + 0.012, 0.08, 0.85, f"{i}. an answer in some words") for i, y in enumerate((0.10, 0.13, 0.16))]
    boxes += [P.Line(0.188, 0.302, 0.05, 0.6, swollen_text), P.Line(0.32, 0.332, 0.08, 0.85, "1. a question")]
    return img, P.PageLines(5, "text", boxes)


_READ = [("0. an answer in some words", 0.10), ("1. an answer in some words", 0.13), ("2. an answer in some words", 0.16),
         ("Ans. the last answer", 0.19), ("REVISION EXERCISE", 0.258), ("1. a question", 0.32)]


@pytest.mark.parametrize("swollen_text", ["I J Ans. the last answer", "I J (iii) True REVISION EXERCISE"])
def test_a_picture_beside_the_heading_does_not_take_the_answer_before_it(monkeypatch, swollen_text):
    img, pl = _icon_page(swollen_text)
    _whole(monkeypatch, pl, *[_O(t, y, 0.1 if "REV" not in t else 0.35, 0.3, 0.012 if "REV" not in t else 0.02)
                              for t, y in _READ], ordinary=0)
    P._white_gaps(img, pl)
    s = Section(1, 9, SectionKind.CHAPTER, "Goodwill", "2")
    hits, _ = finder._headings_of(s, {5: pl.seen_by("parts")}, [])
    assert [(h.start_page, h.short) for h in hits] == [(5, "Exercises")]
    assert 0.198 < hits[0].start_y < 0.218          # under the last answer, above the picture


def test_a_cut_already_in_white_stays():
    pl = P.PageLines(5, "text", [P.Line(0.1, 0.12, 0.1, 0.9, "a"), P.Line(0.3, 0.32, 0.1, 0.9, "MCQs")], gaps=[[0.12, 0.3]])
    assert finder._in_white(pl, pl.lines[1], 0.21) == 0.21


def test_a_heading_with_nothing_told_apart_above_it_is_asked_about():
    s = Section(1, 9, SectionKind.CHAPTER, "Goodwill", "2")
    for y, want in ((0.45, Certainty.CHECK), (0.10, Certainty.SURE)):
        pl = P.PageLines(5, "ocr", [P.Line(y, y + 0.02, 0.5, 0.9, "ASSERTION-REASONING QUESTIONS", big=True)])
        hits, _ = finder._headings_of(s, {5: pl}, [])
        assert [h.certainty for h in hits] == [want]


def test_chapter_starts_see_what_they_saw_before(monkeypatch):
    """His word: chapter finding is right as it is. What the whole page adds is for parts only."""
    img, pl = _icon_page("I J (iii) True REVISION EXERCISE")
    pl.lines[0].big = True
    before = [(ln.y0, ln.y1, ln.text) for ln in pl.lines]
    _whole(monkeypatch, pl, *[_O(t, y, 0.1 if "REV" not in t else 0.35, 0.3, 0.012 if "REV" not in t else 0.02)
                              for t, y in _READ], ordinary=0)
    assert len(pl.lines) > len(before)
    assert [(ln.y0, ln.y1, ln.text) for ln in pl.seen_by("starts").lines] == before
    seen = []
    monkeypatch.setattr(finder, "_top_heading_score", lambda s, ln: seen.append(ln.only) or 0.0)
    finder.measure_start(Section(5, 9, SectionKind.CHAPTER, "Goodwill", "2"), pl)
    assert seen and "parts" not in seen


def test_tests_under_their_answers_are_no_part():
    lines = [P.Line(0.08, 0.1, 0.3, 0.7, "Answers to 'SELF ASSESSMENT TESTS' Questions", big=True, centred=True),
             P.Line(0.12, 0.14, 0.1, 0.3, "Self Assessment Test 4.1", big=True), P.Line(0.5, 0.52, 0.5, 0.7, "Self Assessment Tests 4.2", big=True)]
    hits, _ = finder._headings_of(Section(1, 9, SectionKind.CHAPTER, "Poverty", "4"), {5: P.PageLines(5, "text", lines)}, [])
    assert [h.short for h in hits] == ["Answers"]


def test_answers_of_which_only_the_end_was_read(monkeypatch):
    pl = P.PageLines(1, "ocr", [P.Line(0.5, 0.52, 0.4, 0.6, "SELF ASSESSMENT TEST", centred=True)])
    assert _whole(monkeypatch, pl, _O("Answers to 'SELF ASSESSMENT TESTS' Questions", 0.5, 0.3, 0.4, 0.02)) \
        == ["Answers to 'SELF ASSESSMENT TESTS' Questions"]


def test_the_cut_goes_to_the_white_gap_when_no_line_was_told_apart():
    s = Section(1, 9, SectionKind.CHAPTER, "Demand", "3")
    pl = P.PageLines(5, "ocr", [P.Line(0.31, 0.33, 0.05, 0.2, "KEY TERMS", shaded=True)], gaps=[[0.05, 0.08], [0.27, 0.3]])
    hits, _ = finder._headings_of(s, {5: pl}, [])
    assert [(h.start_y, h.certainty) for h in hits] == [(0.285, Certainty.CHECK)]


def test_a_heading_whose_box_reaches_over_the_line_before():
    pl = P.PageLines(5, "text", [P.Line(0.6302, 0.6509, 0.1, 0.9, "Both ways give the same amount"),
                                 P.Line(0.6432, 0.6851, 0.1, 0.4, "MISSING VALUE QUESTIONS")],
                     gaps=[[0.6274, 0.6361], [0.6505, 0.6592], [0.6823, 0.6927]])
    y = finder._cut_above(pl, pl.lines[1])
    assert y < 0.6505                                   # on the feet of the letters
    assert finder._in_white(pl, pl.lines[1], y) == pytest.approx(0.6549, abs=1e-3)
