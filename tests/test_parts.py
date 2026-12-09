"""2.4 stage 4: parts inside a chapter, placed by hand.

The cut line (splitplus.subsections.cutline) must never sit on print, and the
part files must hold every bit of the chapter exactly once: the guards of the
plan's quality table ("A cut line loses or doubles content", "A part file
misses pages").
"""
from __future__ import annotations

import random
import re

import numpy as np
import pymupdf
import pytest

from splitplus.export import ExportOptions, Preset, export_book
from splitplus.export.exporter import chapter_parts
from splitplus.fingerprint import fingerprint
from splitplus.models import BookPlan, Section, SectionKind, SubKind, SubSection
from splitplus.subsections import cutline
from splitplus.subsections.pagelines import render_gray

import _books

CUT = _books.CH2_CUT


@pytest.fixture
def tbook(tmp_path):
    return _books.make_text_book(tmp_path / "Physics.pdf")


@pytest.fixture
def pbook(tmp_path, tbook):
    return _books.make_picture_book(tmp_path / "Scan.pdf", tbook, dpi=150)


def _ink_free(page: pymupdf.Page, turn: int, y: float) -> bool:
    """Checked apart from cutline: at 150 dpi (not its 100), with a lighter ink
    threshold, the pixel rows around y carry no print."""
    img = render_gray(page, 150, turn)
    H, W = img.shape
    r = int(round(y * H))
    band = img[max(0, r - 1): min(H, r + 2), int(W * 0.03): int(W * 0.97)]
    return int((band < 180).sum()) <= 1


# ----------------------------------------------------------------- the cut line

@pytest.mark.parametrize("turn", [0, 90, 180, 270])
@pytest.mark.parametrize("which", ["text", "scan"])
def test_a_line_never_sits_on_print(tbook, pbook, turn, which):
    pdf = tbook if which == "text" else pbook
    with pymupdf.open(pdf) as d:
        for pno in (2, 3, 6):
            page = d[pno - 1]
            # the page as scanned lies the other way round, so the turn in force makes it upright
            page.set_rotation((360 - turn) % 360)
            g = cutline.page_gaps(page, turn)
            placed = 0
            for i in range(1, 100):
                y, why = cutline.snap(g, i / 100)
                if y is None:
                    assert why
                    continue
                if 0.0 < y < 1.0:
                    placed += 1
                    assert _ink_free(page, turn, y), f"page {pno} turn {turn}: line at {y:.4f} (asked {i / 100}) is on print"
            assert placed >= 40, "almost every click on a page of text lines should find a gap"


def test_a_line_on_print_moves_to_the_nearest_gap(tbook):
    with pymupdf.open(tbook) as d:
        g = cutline.page_gaps(d[1])
        a, b = g.gaps[5]
        mid = (a + b) / 2
        assert cutline.snap(g, a + (b - a) * 0.2)[0] == pytest.approx(mid)
        # a click on the printed line just below this gap goes up to it
        nxt = g.gaps[6]
        on_line = b + (nxt[0] - b) * 0.3
        assert cutline.snap(g, on_line)[0] == pytest.approx(mid)
        # ... and one nearer the next gap goes down to that one
        assert cutline.snap(g, b + (nxt[0] - b) * 0.8)[0] == pytest.approx(sum(nxt) / 2)


def test_top_and_foot_and_a_picture(tmp_path):
    doc = pymupdf.open()
    pg = doc.new_page(width=595, height=842)
    for k in range(8):
        pg.insert_text((60, 120 + 15 * k), f"Line {k} above the picture", fontsize=10)
    pg.draw_rect(pymupdf.Rect(40, 300, 555, 560), color=None, fill=(0.2, 0.2, 0.2))   # a picture
    for k in range(8):
        pg.insert_text((60, 600 + 15 * k), f"Line {k} below the picture", fontsize=10)
    g = cutline.page_gaps(pg)
    assert cutline.snap(g, 0.05) == (0.0, "")          # above all print: the top of the page
    assert cutline.snap(g, 0.97) == (1.0, "")          # below all print: the next page's top
    y, why = cutline.snap(g, 430 / 842)                # in the middle of the picture
    assert y is None and "on print" in why
    y, _ = cutline.snap(g, 302 / 842)                  # its top edge: moved into the gap above it
    assert y is not None and y < 300 / 842 and _ink_free(pg, 0, y)
    doc.close()


def test_a_blank_page_takes_a_line_only_at_its_top():
    doc = pymupdf.open()
    pg = doc.new_page()
    assert cutline.snap(cutline.page_gaps(pg), 0.5) == (0.0, "")
    doc.close()


# ----------------------------------------------------------------- the parts of a chapter

def _covers_exactly(s: Section, parts) -> None:
    """Walking the chapter from its start, the parts follow each other with no gap and no overlap."""
    def at(p, y):
        return (p + 1, 0.0) if y >= 1 - 1e-9 else (p, y)
    cur = at(s.start_page, s.start_y)
    for p0, y0, p1, y1, _ in parts:
        assert (p0, y0) == cur, f"part starts at {(p0, y0)}, expected {cur}"
        assert (p1, y1) > (p0, y0)
        cur = at(p1, y1)
    assert cur == at(s.end_page, s.end_y)


def test_parts_cover_the_chapter_exactly_once():
    rng = random.Random(4)
    for _ in range(400):
        a = rng.randint(1, 30)
        b = a + rng.randint(0, 12)
        sy = rng.choice([0.0, 0.0, 0.3])
        ey = rng.choice([1.0, 1.0, 0.6]) if b > a or sy == 0.0 else 1.0
        s = Section(a, b, SectionKind.CHAPTER, "X", start_y=sy, end_y=ey)
        for _ in range(rng.randint(0, 6)):
            p = rng.randint(a - 1, b + 1)
            s.subsections.append(SubSection(p, rng.choice([0.0, 0.25, 0.5, 0.999999, 1.0 - 1e-9]), by_hand=True))
        parts = chapter_parts(s)
        _covers_exactly(s, parts)


def test_a_chapter_with_no_part_at_its_start_gets_an_unnamed_first_part():
    s = Section(10, 14, SectionKind.CHAPTER, "Ledger",
                subsections=[SubSection(12, 0.4, SubKind.OBJECTIVE, "MCQs", by_hand=True)])
    parts = chapter_parts(s)
    assert [(p0, y0, p1, y1) for p0, y0, p1, y1, _ in parts] == [(10, 0.0, 12, 0.4), (12, 0.4, 14, 1.0)]
    assert parts[0][4] is None and parts[1][4].title == "MCQs"


# ----------------------------------------------------------------- export

def _plan(pdf, subs, end_y=CUT):
    return BookPlan(str(pdf), fingerprint(pdf), _books.PAGES, sections=[
        Section(1, 6, SectionKind.CHAPTER, "Motion", "1", end_y=end_y, subsections=subs),
        Section(6, _books.PAGES, SectionKind.CHAPTER, "Force", "2", start_y=end_y),
    ])


def _hand_parts(pdf) -> list[SubSection]:
    """Parts placed the way the editor places them: clicks snapped by cutline."""
    out = []
    with pymupdf.open(pdf) as d:
        for page, click, name in ((2, 0.37, "Examples"), (3, 0.5, "MCQs"), (5, 0.71, "")):
            y, _ = cutline.snap(cutline.page_gaps(d[page - 1]), click)
            assert y is not None and 0 < y < 1
            out.append(SubSection(page, y, SubKind.THEORY, name, short=name, by_hand=True))
    return out


def test_parts_by_hand_become_files_even_with_the_option_off(tmp_path, tbook):
    r = export_book(_plan(tbook, _hand_parts(tbook)), tbook, tmp_path / "o",
                    ExportOptions(preset=Preset.LOSSLESS, subsection_files=False))
    assert r.ok, r.message
    chapters = [f for f in r.files if f.kind == "chapter"]
    parts = [f for f in r.files if f.kind == "subsection"]
    assert [f.name for f in chapters] == ["Physics - Ch-01 - Motion.pdf", "Physics - Ch-02 - Force.pdf"]
    assert [f.name for f in parts] == [
        "Ch-01 - Motion/Physics - Ch-01 - Part 1.pdf",           # before the first line: no name
        "Ch-01 - Motion/Physics - Ch-01 - Part 2 - Examples.pdf",
        "Ch-01 - Motion/Physics - Ch-01 - Part 3 - MCQs.pdf",
        "Ch-01 - Motion/Physics - Ch-01 - Part 4.pdf",           # a part he left unnamed
    ]
    # the chapter file is still the whole chapter, as before
    assert chapters[0].source_ranges == [[1, 6]]


@pytest.mark.parametrize("pattern,first", [
    ("{book} - Ch-{num} - Part {pnum} - {part}", "Physics - Ch-01 - Part 1.pdf"),
    ("{num}.{pnum} {part}", "01.1.pdf"),
])
def test_the_part_name_pattern(tmp_path, tbook, pattern, first):
    r = export_book(_plan(tbook, _hand_parts(tbook)), tbook, tmp_path / "o",
                    ExportOptions(preset=Preset.LOSSLESS, part_pattern=pattern))
    assert r.ok, r.message
    names = [f.name.split("/")[-1] for f in r.files if f.kind == "subsection"]
    assert names[0] == first and len(set(names)) == 4


def test_a_part_pattern_without_pnum_or_part_is_refused(tmp_path, tbook):
    r = export_book(_plan(tbook, _hand_parts(tbook)), tbook, tmp_path / "o",
                    ExportOptions(part_pattern="{book} - {title}"))
    assert not r.ok and "part name pattern" in r.message


def test_every_line_of_the_chapter_is_in_exactly_one_part(tmp_path, tbook):
    r = export_book(_plan(tbook, _hand_parts(tbook)), tbook, tmp_path / "o",
                    ExportOptions(preset=Preset.LOSSLESS))
    assert r.ok, r.message
    bd = tmp_path / "o" / "Physics"
    chapter = next(f for f in r.files if f.kind == "chapter" and f.number == 1)
    texts = []
    for f in r.files:
        if f.kind == "subsection":
            with pymupdf.open(bd / f.name) as d:
                texts.append("\n".join(pg.get_text() for pg in d))
    with pymupdf.open(bd / chapter.name) as d:
        whole = "\n".join(pg.get_text() for pg in d)
    lines = re.findall(r"Line \d+ of page \d+", whole)
    assert len(lines) > 200
    for ln in lines:
        hits = sum(t.count(ln + ":") for t in texts)
        assert hits == 1, f"'{ln}' is in {hits} part files"
    # the part pages are the chapter's pages: a page cut by a line is in two parts, the others in one
    seen: dict[int, int] = {}
    for f in r.files:
        if f.kind == "subsection":
            for a, b in f.source_ranges:
                for p in range(a, b + 1):
                    seen[p] = seen.get(p, 0) + 1
    assert sorted(seen) == list(range(1, 7))
    assert {p for p, n in seen.items() if n == 2} == {2, 3, 5}


def _dark_rows(img: np.ndarray) -> np.ndarray:
    return (img < 140).sum(axis=1)


@pytest.mark.parametrize("preset", [Preset.LOSSLESS, Preset.HIGH_CRISP])
def test_the_two_halves_of_a_cut_scan_page_make_the_whole_page(tmp_path, pbook, preset):
    """A scanned page (no text to count): the ink of the top part's last page and the
    bottom part's first page, stacked, is the ink of the page in the book."""
    subs = _hand_parts(pbook)
    r = export_book(_plan(pbook, subs), pbook, tmp_path / "o", ExportOptions(preset=preset))
    assert r.ok, r.message
    bd = tmp_path / "o" / "Scan"
    parts = [f for f in r.files if f.kind == "subsection"]
    with pymupdf.open(pbook) as src:
        for k, sub in enumerate(subs):
            top, bottom = parts[k], parts[k + 1]
            with pymupdf.open(bd / top.name) as a, pymupdf.open(bd / bottom.name) as b:
                pa, pb = a[a.page_count - 1], b[0]
                assert pa.rect.height + pb.rect.height == pytest.approx(src[sub.start_page - 1].rect.height, abs=1.5)
                ia, ib = render_gray(pa, 100), render_gray(pb, 100)
                whole = render_gray(src[sub.start_page - 1], 100)
            stitched = np.concatenate([_dark_rows(ia), _dark_rows(ib)])
            assert abs(len(stitched) - len(whole)) <= 2
            got, want = int(stitched.sum()), int(_dark_rows(whole).sum())
            assert abs(got - want) <= 0.02 * want, f"page {sub.start_page}: {got} dark pixels in the parts, {want} on the page"
