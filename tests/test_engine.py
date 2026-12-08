"""The chapter finder (splitplus.engine.analyze) on small generated books.

Every book is made in tmp_path with PyMuPDF, so nothing of his is read.
The picture-only book needs Windows OCR and is skipped where it is missing.
"""
from __future__ import annotations

import threading

import pymupdf
import pytest

from splitplus.engine import analyze
from splitplus.models import BookMode, Certainty, SectionKind

W, H = 595, 842
SENTENCES = [
    "The business keeps a record of every transaction in its books of account.",
    "Each entry shows the date, the accounts affected and the amount involved.",
    "A trader buys goods for cash and sells them on credit to his customers.",
    "The ledger groups all entries that belong to one account in one place.",
    "At the end of the year the balances are carried to the trial balance.",
    "Q.1. Explain the meaning of accounting with the help of an example.",
    "Ans. Accounting is the art of recording, classifying and summarising.",
]


def body(page: pymupdf.Page, y0: float = 150, lines: int = 34) -> None:
    y = y0
    for i in range(lines):
        if y > H - 70:
            break
        page.insert_text((60, y), SENTENCES[i % len(SENTENCES)], fontsize=10)
        y += 18


def chrome(page: pymupdf.Page, header: str, folio: int | None) -> None:
    """Running header at the top, printed page number at the bottom."""
    if header:
        page.insert_text((60, 34), header, fontsize=9)
    if folio is not None:
        page.insert_text((W / 2 - 6, H - 30), str(folio), fontsize=9)


def opener(page: pymupdf.Page, number: int, title: str, word: str = "CHAPTER") -> None:
    page.insert_text((60, 90), f"{word} {number}", fontsize=18)
    page.insert_text((60, 125), title, fontsize=24)
    body(page, 170)


CHAPTERS = [
    ("Introduction to Accounting", 5),
    ("Theory Base of Accounting", 6),
    ("Recording of Transactions", 7),
    ("Preparation of Ledger", 5),
]


def textbook(path, *, contents: bool = False, headings: bool = True, bookmarks=None) -> dict:
    """Front matter (cover, contents), then chapters. Printed page 1 is the
    first chapter's opener. Returns {chapter title: pdf start page}."""
    doc = pymupdf.open()
    cover = doc.new_page(width=W, height=H)
    cover.insert_text((80, 300), "Double Entry Book Keeping", fontsize=28)
    cover.insert_text((80, 340), "Class XI", fontsize=16)
    toc = doc.new_page(width=W, height=H)
    front = 2
    starts, printed = {}, 1
    for title, n in CHAPTERS:
        starts[title] = front + printed
        printed += n
    if contents:
        toc.insert_text((60, 90), "CONTENTS", fontsize=20)
        y = 140
        for i, (title, _) in enumerate(CHAPTERS, 1):
            toc.insert_text((60, y), f"{i}. {title}", fontsize=11)
            toc.insert_text((480, y), str(starts[title] - front), fontsize=11)
            y += 24
    else:
        toc.insert_text((60, 90), "Preface", fontsize=20)
        body(toc, 140, 12)
    printed = 1
    for i, (title, n) in enumerate(CHAPTERS, 1):
        for k in range(n):
            page = doc.new_page(width=W, height=H)
            if k == 0:
                if headings:
                    opener(page, i, title)
                else:
                    page.insert_text((60, 110), title, fontsize=13)
                    body(page, 150)
                chrome(page, "", printed)
            else:
                body(page)
                chrome(page, title, printed)
            printed += 1
    if bookmarks == "chapters":
        doc.set_toc([[1, t, starts[t]] for t, _ in CHAPTERS])
    elif bookmarks == "pages":
        doc.set_toc([[1, f"Page {p}", p] for p in range(1, doc.page_count + 1)])
    doc.save(str(path))
    doc.close()
    return starts


def starts_of(plan) -> list[tuple[int, SectionKind]]:
    return [(s.start_page, s.kind) for s in plan.sections]


def assert_tiles(plan) -> None:
    assert plan.check() == []
    assert plan.sections[0].start_page == 1
    assert plan.sections[-1].end_page == plan.page_count
    assert not plan.cancelled


def test_text_layer_book_with_headings(tmp_path):
    pdf = tmp_path / "book.pdf"
    starts = textbook(pdf)
    plan = analyze(pdf)
    assert_tiles(plan)
    assert plan.mode == BookMode.TEXTBOOK
    assert starts_of(plan) == [(1, SectionKind.FRONT_MATTER)] + [
        (p, SectionKind.CHAPTER) for p in starts.values()]
    # headings are the only signal here (no contents, no bookmarks): safety
    # first, each start is CHECK (tests/test_engine_strict.py)
    assert all(s.certainty == Certainty.CHECK and s.why for s in plan.sections[1:])
    assert "Introduction to Accounting" in plan.sections[1].title


def test_contents_page_with_printed_page_offset(tmp_path):
    """Openers carry only a modest title; the contents list (printed page
    numbers, which start two PDF pages late) is what finds the chapters."""
    pdf = tmp_path / "book.pdf"
    starts = textbook(pdf, contents=True, headings=False)
    plan = analyze(pdf)
    assert_tiles(plan)
    assert starts_of(plan)[1:] == [(p, SectionKind.CHAPTER) for p in starts.values()]
    assert plan.sections[0].kind == SectionKind.FRONT_MATTER
    assert "contents" in plan.sections[1].source
    assert plan.sections[2].title.endswith("Theory Base of Accounting")


def test_trustworthy_bookmarks_are_the_plan(tmp_path):
    pdf = tmp_path / "book.pdf"
    starts = textbook(pdf, bookmarks="chapters")
    plan = analyze(pdf)
    assert_tiles(plan)
    assert [s.start_page for s in plan.sections if s.kind == SectionKind.CHAPTER] == list(starts.values())
    assert all("bookmarks" in s.source for s in plan.sections if s.kind == SectionKind.CHAPTER)
    assert any("Plan from bookmarks" in n for n in plan.notes)


def test_one_bookmark_per_page_is_ignored(tmp_path):
    pdf = tmp_path / "book.pdf"
    starts = textbook(pdf, bookmarks="pages")
    plan = analyze(pdf)
    assert_tiles(plan)
    assert [s.start_page for s in plan.sections if s.kind == SectionKind.CHAPTER] == list(starts.values())
    assert not any("bookmarks" in s.source for s in plan.sections)
    assert any("one per page" in n for n in plan.notes)


def sample_paper_book(path) -> dict:
    """Three papers, each followed by its marking scheme on a fresh page."""
    doc = pymupdf.open()
    cover = doc.new_page(width=W, height=H)
    cover.insert_text((80, 300), "Sample Papers in Accountancy", fontsize=28)
    where = {}
    for i in range(1, 4):
        page = doc.new_page(width=W, height=H)
        where[("paper", i)] = page.number + 1
        page.insert_text((60, 80), f"Sample Question Paper {i}", fontsize=22)
        page.insert_text((60, 110), "Time Allowed: 3 hours        Maximum Marks: 80", fontsize=10)
        page.insert_text((60, 128), "General Instructions:", fontsize=10)
        body(page, 150)
        for _ in range(2):
            body(doc.new_page(width=W, height=H), 80)
        page = doc.new_page(width=W, height=H)
        where[("scheme", i)] = page.number + 1
        page.insert_text((60, 80), f"Marking Scheme of Sample Question Paper {i}", fontsize=20)
        body(page, 130)
        body(doc.new_page(width=W, height=H), 80)
    doc.save(str(path))
    doc.close()
    return where


def test_sample_paper_book_pairs_papers_with_schemes(tmp_path):
    pdf = tmp_path / "papers.pdf"
    where = sample_paper_book(pdf)
    plan = analyze(pdf)
    assert_tiles(plan)
    assert plan.mode == BookMode.SAMPLE_PAPERS
    got = starts_of(plan)
    want = [(1, SectionKind.FRONT_MATTER)]
    for i in range(1, 4):
        want += [(where[("paper", i)], SectionKind.SAMPLE_PAPER), (where[("scheme", i)], SectionKind.MARKING_SCHEME)]
    assert got == want
    for idx, s in enumerate(plan.sections):
        if s.kind == SectionKind.MARKING_SCHEME:
            partner = plan.sections[s.paired_with]
            assert partner.kind == SectionKind.SAMPLE_PAPER
            assert partner.paired_with == idx
            assert partner.start_page == s.start_page - 3


def test_picture_only_book_is_read_by_ocr(tmp_path):
    from splitplus import ocr
    try:
        ocr.engine_language()
    except ocr.OcrUnavailable as ex:  # pragma: no cover - depends on the PC
        pytest.skip(f"Windows OCR unavailable: {ex}")
    src = tmp_path / "text.pdf"
    starts = textbook(src)
    pdf = tmp_path / "scan.pdf"
    out = pymupdf.open()
    with pymupdf.open(str(src)) as doc:
        for page in doc:
            pix = page.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
            new = out.new_page(width=W, height=H)
            new.insert_image(new.rect, stream=pix.tobytes("png"))
    out.save(str(pdf))
    out.close()
    plan = analyze(pdf)
    assert_tiles(plan)
    assert any("picture-only" in n for n in plan.notes)
    assert [s.start_page for s in plan.sections if s.kind == SectionKind.CHAPTER] == list(starts.values())


def test_cancel_returns_an_empty_cancelled_plan(tmp_path):
    pdf = tmp_path / "book.pdf"
    textbook(pdf)
    stop = threading.Event()
    stop.set()
    plan = analyze(pdf, cancel=stop)
    assert plan.cancelled and plan.sections == []
    plan = analyze(pdf, cancel=lambda: True)
    assert plan.cancelled


def test_a_broken_progress_callback_does_not_stop_analysis(tmp_path):
    pdf = tmp_path / "book.pdf"
    textbook(pdf)
    seen = []

    def progress(fraction, message):
        seen.append(fraction)
        raise RuntimeError("UI went away")

    plan = analyze(pdf, progress=progress)
    assert_tiles(plan)
    assert seen and seen[-1] == 1.0


def test_book_left_untouched(tmp_path):
    pdf = tmp_path / "book.pdf"
    textbook(pdf)
    before = pdf.read_bytes()
    analyze(pdf)
    assert pdf.read_bytes() == before


# ---------------------------------------------------------------------------
# patterns found on the trial books (6 Dec 2026)

def _page(doc):
    return doc.new_page(width=W, height=H)


def _divider(doc, *lines):
    page = _page(doc)
    y = 330
    for i, text in enumerate(lines):
        page.insert_text((150, y), text, fontsize=30 if i == 0 else 18)
        y += 50
    return page.number + 1      # the PDF page number (a page object goes stale)


TWO_PARTS = [("PART A", "ALPHA STUDIES", [("Basics of Trade", 6), ("Books of Account", 6)]),
             ("PART B", "BETA STUDIES", [("Final Accounts", 7), ("Partnership Accounts", 7)])]


def two_part_book(path, parts=TWO_PARTS) -> dict:
    """Part A and Part B, each with a divider page and printed page numbers
    starting again at 1; the contents list gives each chapter's printed page
    under its Part. Chapter openers carry only a modest title, so the contents
    list is what places them."""
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Accountancy Made Easy", fontsize=28)
    toc = _page(doc)
    toc.insert_text((60, 90), "CONTENTS", fontsize=20)
    want, y, number = {}, 140, 1
    for label, name, chapters in parts:
        toc.insert_text((60, y), f"{label} : {name}", fontsize=12)
        y += 26
        printed = 1
        for title, n in chapters:
            toc.insert_text((80, y), f"{number}. {title}", fontsize=11)
            toc.insert_text((480, y), str(printed), fontsize=11)
            y += 24
            printed += n
            number += 1
        y += 10
    for label, name, chapters in parts:
        divider = _divider(doc, label, name)
        printed = 1
        for k, (title, n) in enumerate(chapters):
            for j in range(n):
                page = _page(doc)
                if j == 0:
                    page.insert_text((60, 110), title, fontsize=13)
                    body(page, 150)
                    chrome(page, "", printed)
                    want[title] = (divider if k == 0 else page.number + 1,
                                   f"{label.title()}: {name.title()}")
                else:
                    body(page)
                    chrome(page, title, printed)
                printed += 1
    doc.save(str(path))
    doc.close()
    return want


def test_parts_with_page_numbers_restarting_each_part(tmp_path):
    pdf = tmp_path / "parts.pdf"
    want = two_part_book(pdf)
    plan = analyze(pdf)
    assert_tiles(plan)
    def key(title):
        return "".join(c for c in title.lower() if c.isalpha())

    got = {key(s.title): (s.start_page, s.part) for s in plan.sections if s.kind == SectionKind.CHAPTER}
    assert got == {key(t): v for t, v in want.items()}
    assert plan.sections[0].kind == SectionKind.FRONT_MATTER and plan.sections[0].part == ""
    assert any(n.startswith("Parts (contents)") for n in plan.notes)


def test_bookmark_groups_give_parts_and_a_divider_bookmark_joins_its_opener(tmp_path):
    """PART-A / PART-B bookmark groups over their chapters, plus a 'Practice
    Papers' group at the same level: each section carries its group's title.
    The group bookmarks point at divider pages; each divider and the opener a
    page later are one start, at the divider."""
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Accountancy Class XII", fontsize=28)
    toc, groups = [[1, "Cover", 1]], []
    for label, chapters in (("PART-A", ["Partnership Basics", "Goodwill"]), ("PART-B", ["Cash Flow"])):
        divider = _divider(doc, label)
        toc.append([1, label, divider])
        for k, title in enumerate(chapters):
            first = None
            for j in range(8):
                page = _page(doc)
                if j == 0:
                    opener(page, len(toc), title)
                    first = page.number + 1
                else:
                    body(page)
                    chrome(page, title, None)
            toc.append([2, f"Chapter-{len(toc)}: {title}", first])
            groups.append((divider if k == 0 else first, label, title))
    divider = _divider(doc, "PRACTICE PAPERS")
    toc.append([1, "PRACTICE PAPERS: (1-2)", divider])
    for i in (1, 2):
        page = _page(doc)
        at = page.number + 1
        page.insert_text((60, 80), f"Practice Paper-{i}", fontsize=22)
        page.insert_text((60, 110), "Time Allowed: 3 hours        Maximum Marks: 80", fontsize=10)
        body(page, 140)
        for _ in range(3):
            body(_page(doc), 80)
        toc.append([2, f"Practice Paper-{i}", at])
        groups.append((divider if i == 1 else at, "PRACTICE PAPERS", f"Paper {i}"))
    doc.set_toc(toc)
    pdf = tmp_path / "grouped.pdf"
    doc.save(str(pdf))
    doc.close()
    plan = analyze(pdf)
    assert_tiles(plan)
    body_sections = [s for s in plan.sections if s.kind != SectionKind.FRONT_MATTER]
    assert [s.start_page for s in body_sections] == [g[0] for g in groups]
    assert [s.part for s in body_sections] == ["Part A", "Part A", "Part B",
                                               "Practice Papers: (1-2)", "Practice Papers: (1-2)"]
    assert [s.kind for s in body_sections][-2:] == [SectionKind.SAMPLE_PAPER] * 2


def test_part_divider_in_a_heading_led_book_opens_its_first_chapter(tmp_path):
    """No bookmarks, no contents: a 'PART B' divider page before Chapter 3 is
    the start of Chapter 3 (never front matter, never a section of its own)."""
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Economics Class XII", fontsize=28)
    want = []
    for i, title in enumerate(["National Income", "Money and Banking", "Development Experience",
                               "Rural Development"], 1):
        divider = None
        if i in (1, 3):
            divider = _divider(doc, "PART " + "AB"[i // 3], ["INTRODUCTORY MACROECONOMICS",
                                                              "INDIAN ECONOMIC DEVELOPMENT"][i // 3])
        for j in range(5):
            page = _page(doc)
            if j == 0:
                opener(page, i, title)
                want.append(divider if divider else page.number + 1)
            else:
                body(page)
                chrome(page, title, None)
    pdf = tmp_path / "dividers.pdf"
    doc.save(str(pdf))
    doc.close()
    plan = analyze(pdf)
    assert_tiles(plan)
    assert starts_of(plan) == [(1, SectionKind.FRONT_MATTER)] + [(p, SectionKind.CHAPTER) for p in want]
    assert [s.part for s in plan.sections[1:]] == ["Part A: Introductory Macroeconomics"] * 2 + \
        ["Part B: Indian Economic Development"] * 2


def test_question_paper_covers_start_each_paper(tmp_path):
    """Look-alike papers, each opening on a cover (Series / Roll No. / Q.P.
    Code) followed by a General Instructions page: every paper starts at its
    cover, not at its instructions page."""
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "15 Practice Papers", fontsize=28)
    want = []
    for i in range(1, 5):
        cover = _page(doc)
        cover.insert_text((60, 70), f"Series EF{i}GH/{i}        SET~{i}", fontsize=11)
        cover.insert_text((60, 95), "Roll No.  [ ][ ][ ][ ][ ][ ][ ]", fontsize=11)
        cover.insert_text((330, 95), f"Q.P. Code 58/{i}/1", fontsize=11)
        cover.insert_text((60, 150), "Candidates must write the Q.P. Code on the title page.", fontsize=10)
        cover.insert_text((60, 180), "ECONOMICS", fontsize=20)
        cover.insert_text((60, 210), "Time allowed: 3 hours                  Maximum Marks: 80", fontsize=10)
        want.append(cover.number + 1)
        ins = _page(doc)
        ins.insert_text((60, 70), "General Instructions:", fontsize=13)
        body(ins, 100, 12)
        for _ in range(3):
            body(_page(doc), 70)
    pdf = tmp_path / "covers.pdf"
    doc.save(str(pdf))
    doc.close()
    plan = analyze(pdf)
    assert_tiles(plan)
    assert [s.start_page for s in plan.sections if s.kind == SectionKind.SAMPLE_PAPER] == want


def test_numbered_subsections_on_the_contents_list_are_not_chapters(tmp_path):
    """'2.1 Collection of Data 15' under '2. Statistics ... 15-40' on the
    contents list is inside chapter 2, never a start of its own."""
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Statistics for Economics", fontsize=28)
    toc = _page(doc)
    toc.insert_text((60, 90), "CONTENTS", fontsize=20)
    chapters = [("Introduction", 4, []), ("Collection of Data", 12, ["Sources of Data", "Census and Sample",
                                                                      "Organisation of Data"]),
                ("Measures of Central Tendency", 9, ["Arithmetic Mean", "Median and Mode"])]
    y, printed, want, subs = 140, 1, [], {}
    for i, (title, n, inner) in enumerate(chapters, 1):
        toc.insert_text((60, y), f"{i}. {title}", fontsize=11)
        toc.insert_text((470, y), f"{printed} - {printed + n - 1}", fontsize=11)
        y += 22
        for k, sub in enumerate(inner, 1):
            at = printed + 1 + 3 * (k - 1)
            subs[(i, k)] = at
            toc.insert_text((80, y), f"{i}.{k} {sub}", fontsize=10)
            toc.insert_text((470, y), f"{at} - {at + 2}", fontsize=10)
            y += 20
        printed += n
    printed = 1
    for i, (title, n, inner) in enumerate(chapters, 1):
        starts_at = {at: k for (c, k), at in subs.items() if c == i}
        for j in range(n):
            page = _page(doc)
            if j == 0:
                page.insert_text((60, 110), f"{i}. {title}", fontsize=14)
                body(page, 150)
                want.append(page.number + 1)
            elif printed in starts_at:
                k = starts_at[printed]
                page.insert_text((60, 80), f"{i}.{k} {inner[k - 1]}", fontsize=16)
                body(page, 120)
            else:
                body(page)
            chrome(page, title if j else "", printed)
            printed += 1
    pdf = tmp_path / "subsections.pdf"
    doc.save(str(pdf))
    doc.close()
    plan = analyze(pdf)
    assert_tiles(plan)
    assert [s.start_page for s in plan.sections if s.kind == SectionKind.CHAPTER] == want


def test_an_unnamed_big_title_is_check_not_sure(tmp_path):
    """Topic banners (a big title, a new running header) with no chapter or
    paper name, no number and no contents entry: offered as CHECK with a
    plain reason, never SURE."""
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Accountancy Practice", fontsize=28)
    banners = []
    for title in ("JOURNAL ENTRIES", "CASH BOOK", "BANK RECONCILIATION", "DEPRECIATION"):
        for j in range(5):
            page = _page(doc)
            if j == 0:
                page.insert_text((60, 90), title, fontsize=24)
                body(page, 140)
                banners.append(page.number + 1)
            else:
                body(page)
                chrome(page, title, None)
    pdf = tmp_path / "banners.pdf"
    doc.save(str(pdf))
    doc.close()
    plan = analyze(pdf)
    assert_tiles(plan)
    later = [s for s in plan.sections if s.start_page in banners[1:]]
    assert later, "the banners should still be offered"
    assert all(s.certainty == Certainty.CHECK and s.why for s in later)
    assert not any(s.certainty == Certainty.SURE for s in plan.sections if s.start_page > banners[0])


def test_easy_concept_tag_is_not_an_exam_citation():
    from splitplus.engine.evidence import _citation
    assert not _citation("Sample Paper 1 [Easy Concept]")
    assert _citation("[CBSE Delhi 2019]")
    assert _citation("Explain the meaning of a budget [CBSE 2020]")


# ---------------------------------------------------------------------------
# scanned books: honesty rule, blank pages, back covers (Dec 2026 held-out test)

def _need_ocr():
    from splitplus import ocr
    try:
        ocr.engine_language()
    except ocr.OcrUnavailable as ex:  # pragma: no cover - depends on the PC
        pytest.skip(f"Windows OCR unavailable: {ex}")


def _rasterize(src, dst, white=()) -> None:
    """A picture-only copy of src (every page an image, no text layer);
    pages in `white` (1-based) become completely white scans."""
    out = pymupdf.open()
    with pymupdf.open(str(src)) as doc:
        for page in doc:
            pix = page.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
            if page.number + 1 in white:
                pix.set_rect(pix.irect, (255,))
            new = out.new_page(width=W, height=H)
            new.insert_image(new.rect, stream=pix.tobytes("png"))
    out.save(str(dst))
    out.close()


def test_scanned_book_sure_needs_a_second_signal(tmp_path):
    """On a picture-only book a chapter heading read by OCR alone is CHECK;
    the same book with a contents list whose page numbers map to the openers
    (printed folios) gets SURE starts."""
    _need_ocr()
    src = tmp_path / "plain.pdf"
    starts = textbook(src)
    scan = tmp_path / "scan.pdf"
    _rasterize(src, scan)
    plan = analyze(scan)
    assert_tiles(plan)
    chapters = [s for s in plan.sections if s.kind == SectionKind.CHAPTER]
    assert [s.start_page for s in chapters] == list(starts.values())
    assert all(s.certainty == Certainty.CHECK and "scanned page" in s.why for s in chapters)

    src2 = tmp_path / "listed.pdf"
    starts2 = textbook(src2, contents=True)
    scan2 = tmp_path / "scan2.pdf"
    _rasterize(src2, scan2)
    plan2 = analyze(scan2)
    assert_tiles(plan2)
    sure = [s.start_page for s in plan2.sections if s.kind == SectionKind.CHAPTER and s.certainty == Certainty.SURE]
    assert sure and set(sure) <= set(starts2.values())


def _book_with_blank_before_opener(path) -> tuple[int, int]:
    """Chapters with running headers; chapter 3's opener follows a page that
    is left blank. Returns (blank page, opener page), 1-based."""
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Double Entry Book Keeping", fontsize=28)
    blank = opener_no = 0
    for i, (title, n) in enumerate(CHAPTERS, 1):
        if i == 3:
            _page(doc)                       # the blank page (made white when scanned)
            blank = doc.page_count
        for k in range(n):
            page = _page(doc)
            if k == 0:
                opener(page, i, title)
                if i == 3:
                    opener_no = doc.page_count
            else:
                body(page)
                chrome(page, title, None)
    doc.save(str(path))
    doc.close()
    return blank, opener_no


def test_a_blank_page_before_an_opener_is_never_a_start(tmp_path):
    _need_ocr()
    src = tmp_path / "text.pdf"
    blank, first = _book_with_blank_before_opener(src)
    scan = tmp_path / "scan.pdf"
    _rasterize(src, scan, white={blank})
    plan = analyze(scan)
    assert_tiles(plan)
    pages = [s.start_page for s in plan.sections]
    assert blank not in pages
    assert first in pages
    # the blank page stays with the chapter before it
    before = next(s for s in plan.sections if s.end_page == first - 1)
    assert before.start_page < blank


def _bare_book(blank_pages=()):
    from splitplus.engine.evidence import Book
    from splitplus.engine.pages import Page, Row
    pages = [Page(no=i, src="ocr", picture=True, full=False) for i in range(1, 21)]
    for p in pages:
        if p.no in blank_pages:
            p.blank = True
        else:
            p.rows = [Row("Some words printed on this page", "", "", 15, 0.2, 0.1, 0.9)]
    return Book(pages, 10, 15)


def test_settle_moves_a_start_off_a_blank_page_and_drops_an_unnamed_back_cover():
    from splitplus.engine.evidence import Clue
    from splitplus.engine.plan import Start, settle_starts

    book = _bare_book(blank_pages={9, 15, 16})
    chapter = Clue("heading", 0.6, "chapter", "Chapter 2", 2, "chapter heading")
    big = Clue("heading", 0.4, "", "BOOK TITLE", None, "big title at the top")

    def mk(no, clues):
        return Start(no, 0.6, {"heading": 0.6}, "chapter", "T", None, clues)

    starts = [mk(2, [chapter]), mk(9, [chapter]), mk(15, [big]), mk(17, [chapter]), mk(20, [big])]
    out = settle_starts(book, starts)
    # 9 is blank: the start moves to 10; 15-16 are blank up to the next start, so
    # they stay with the section before; the last page with only a big title is a back cover
    assert [s.page for s in out] == [2, 10, 17]
    # a named last page (a real one-page section) is kept
    assert [s.page for s in settle_starts(book, [mk(2, [chapter]), mk(20, [chapter])])] == [2, 20]


def test_a_paper_name_part_way_down_an_answers_block_is_not_a_start(tmp_path):
    """One 'Answers to Sample Papers' block covers several papers; the name of
    the next paper printed part-way down a page inside it is not a new start."""
    pdf = tmp_path / "answers.pdf"
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Sample Papers in Accountancy", fontsize=28)
    want = {}
    for i in (1, 2):
        page = _page(doc)
        want[("paper", i)] = page.number + 1
        page.insert_text((60, 80), f"Sample Paper {i}", fontsize=22)
        page.insert_text((60, 110), "Time Allowed: 3 hours        Maximum Marks: 80", fontsize=10)
        body(page, 150)
        for _ in range(2):
            body(_page(doc), 80)
    page = _page(doc)
    want["answers"] = page.number + 1
    page.insert_text((60, 80), "Answers to Sample Papers (1 and 2)", fontsize=20)
    page.insert_text((60, 120), "Sample Paper 1", fontsize=16)
    body(page, 150)
    for _ in range(3):
        body(_page(doc), 80)
    page = _page(doc)
    mid = page.number + 1
    body(page, 80, 3)
    page.insert_text((60, 145), "SAMPLE PAPER-2", fontsize=18)
    body(page, 175)
    body(_page(doc), 80)
    doc.save(str(pdf))
    doc.close()
    plan = analyze(pdf)
    assert_tiles(plan)
    got = [s.start_page for s in plan.sections]
    assert mid not in got
    assert [want[("paper", 1)], want[("paper", 2)], want["answers"]] == got[1:]


def _timed_tests_book(path) -> tuple[dict, list[int]]:
    """A textbook with a contents list of chapters; inside each chapter a short
    test whose only heading is 'Test Yourself / Time Allowed ... Maximum Marks'."""
    chapters = CHAPTERS + [("Trial Balance", 5)]
    doc = pymupdf.open()
    _page(doc).insert_text((80, 300), "Double Entry Book Keeping", fontsize=28)
    toc = _page(doc)
    toc.insert_text((60, 90), "CONTENTS", fontsize=20)
    starts, tests, printed, y = {}, [], 1, 140
    for i, (title, n) in enumerate(chapters, 1):
        toc.insert_text((60, y), f"{i}. {title}", fontsize=11)
        toc.insert_text((480, y), str(printed), fontsize=11)
        y += 24
        printed += n
    printed = 1
    for i, (title, n) in enumerate(chapters, 1):
        for k in range(n):
            page = _page(doc)
            if k == 0:
                starts[title] = page.number + 1
                opener(page, i, title)
            elif k == n - 2:
                tests.append(page.number + 1)
                page.insert_text((60, 80), "Test Yourself", fontsize=18)
                page.insert_text((60, 110), "Time Allowed: 1 hour        Maximum Marks: 25", fontsize=10)
                body(page, 150)
            else:
                body(page)
            chrome(page, "" if k == 0 else title, printed)
            printed += 1
    doc.save(str(path))
    doc.close()
    return starts, tests


def test_a_timed_test_inside_a_listed_chapter_is_not_a_paper(tmp_path):
    """One 'Time Allowed / Maximum Marks' line is ONE source: it must not count
    as both a paper heading and a series of papers, and in a book whose contents
    lists chapters, a chapter's own timed test is not a start."""
    pdf = tmp_path / "tests.pdf"
    starts, tests = _timed_tests_book(pdf)
    plan = analyze(pdf)
    assert_tiles(plan)
    got = [s.start_page for s in plan.sections]
    for t in tests:
        assert t not in got
    assert [s.start_page for s in plan.sections if s.kind == SectionKind.CHAPTER] == list(starts.values())


def test_a_big_numbered_title_repeated_inside_chapters_is_not_a_start(tmp_path):
    """'Case Study 1 ... 8' in large type inside chapters: a numbered run of
    in-chapter headings, not new sections (the book is not a paper book)."""
    pdf = tmp_path / "cases.pdf"
    starts = textbook(pdf, contents=True)
    cases = []
    with pymupdf.open(str(pdf)) as doc:
        k = 1
        for no in range(4, doc.page_count + 1):
            if no in starts.values() or no - 1 in starts.values():
                continue
            if no % 2 == 0 and k <= 8:
                doc[no - 1].insert_text((60, 100), f"Case Study {k}", fontsize=22)
                cases.append(no)
                k += 1
        out = tmp_path / "cases2.pdf"
        doc.save(str(out))
    plan = analyze(out)
    assert_tiles(plan)
    got = [s.start_page for s in plan.sections]
    assert not set(cases) & set(got)
    assert [s.start_page for s in plan.sections if s.kind == SectionKind.CHAPTER] == list(starts.values())


def test_a_short_part_keeps_its_own_label(tmp_path):
    """A Part with too few printed page numbers to place its contents entries:
    its divider's own label wins over the Part before it, and a start whose
    Part rests on so few numbers is never SURE with another Part's name."""
    pdf = tmp_path / "three.pdf"
    parts = TWO_PARTS + [("PART C", "GAMMA STUDIES", [("Company Accounts", 3)])]
    want = two_part_book(pdf, parts)
    plan = analyze(pdf)
    assert_tiles(plan)
    page, part = want["Company Accounts"]
    s = next(s for s in plan.sections if s.start_page == page)
    assert s.part == part
    for s in plan.sections:
        if s.start_page >= page:
            assert s.part in ("", part)
