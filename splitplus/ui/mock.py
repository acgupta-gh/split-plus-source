"""Made-up books for demo mode (`python -m splitplus --demo`) and the screenshots.

Everything is built from the shared `splitplus.models` classes, so the real
engine can hand over a BookPlan and nothing on the screen changes.
The PDFs are tiny generated files (in a temp folder, removed on exit) so the
page pictures on screen are real renders, not image files in the repo.
"""
from __future__ import annotations

import atexit
import shutil
import tempfile
from pathlib import Path

import pymupdf

from splitplus.library import DuplicateInfo, DupKind, Library, SplitRecord
from splitplus.models import (BookMode, BookPlan, Certainty, FixKind, PageFix,
                              Section, SectionKind, SubKind, SubSection)
from splitplus.ui.books import BookEntry, BookState


CHAPTERS = [
    "Accounting for Partnership Firms", "Goodwill: Nature and Valuation",
    "Change in Profit Sharing Ratio", "Admission of a Partner", "Retirement of a Partner",
    "Death of a Partner", "Dissolution of a Firm", "Issue of Shares",
    "Forfeiture of Shares", "Issue of Debentures", "Redemption of Debentures",
    "Financial Statements of a Company", "Analysis of Financial Statements",
    "Cash Flow Statement",
]


def _parts(s: Section, i: int) -> list[SubSection]:
    """Parts inside a chapter, as the sub-section finder reports them (two chapters carry a doubtful one)."""
    a = s.start_page
    subs = [SubSection(a, 0.0, SubKind.THEORY, "Theory", Certainty.SURE, "heading 'Theory'", "Theory"),
            SubSection(a + 11, 0.0, SubKind.REVISION, "Chapter at a Glance", Certainty.SURE, "", "Revision"),
            SubSection(a + 13, 0.0, SubKind.OBJECTIVE, "Multiple Choice Questions", Certainty.SURE, "", "MCQs"),
            SubSection(a + 16, 0.0, SubKind.EXERCISES, "Short Answer Questions", Certainty.SURE, "", "Short Answer"),
            SubSection(a + 18, 0.0, SubKind.ANSWERS, "Answers", Certainty.SURE, "", "Answers")]
    if i == 3:
        subs[2].certainty = Certainty.CHECK
        subs[2].why = (f"heading read as 'Multiple Choice Question' on page {a + 13}; "
                       "check that a new part 'MCQs' starts here")
    if i == 9:
        subs[3].certainty = Certainty.CHECK
        subs[3].why = (f"heading read as 'Short Answers' on page {a + 16}; "
                       "check that a new part 'Short Answer' starts here")
    return subs


def _textbook() -> BookPlan:
    pages = 296
    sections = [Section(1, 12, SectionKind.FRONT_MATTER, "Front matter", "", source="bookmarks")]
    start = 13
    for i, title in enumerate(CHAPTERS, 1):
        end = start + 19 if i < len(CHAPTERS) else pages
        s = Section(start, end, SectionKind.CHAPTER, title, str(i), source="bookmarks")
        if i == 6:
            s.certainty = Certainty.CHECK
            s.why = "Only found in the contents page; the heading on its first page is faint."
            s.source = "contents"
        if i == 11:
            s.certainty = Certainty.CHECK
            s.why = "Starts part-way down page 213 (cut at 38% of the page): check the cut."
            s.source = "headings"
            s.start_y = 0.38
            sections[-1].end_page, sections[-1].end_y = s.start_page, 0.38   # chapter 10 ends on the shared page
        if i not in (6, 11):
            s.subsections = _parts(s, i)
        sections.append(s)
        start = end + 1
    fixes = [
        PageFix(57, FixKind.ROTATE, 90, "Page was scanned sideways."),
        PageFix(112, FixKind.ROTATE, 180, "Page was upside down."),
        PageFix(12, FixKind.DROP_BLANK, 0, "Blank page, no text or pictures."),
        PageFix(143, FixKind.DROP_BLANK, 0, "Blank page between two chapters."),
        PageFix(201, FixKind.CLEAN, 0, "Dark scan edge removed."),
        PageFix(202, FixKind.CLEAN, 0, "Page straightened by 1.2 degrees."),
    ]
    return BookPlan("mock/accountancy_textbook.pdf", "mock:1", pages, BookMode.TEXTBOOK,
                    sections, fixes)


def _papers() -> BookPlan:
    sections = [Section(1, 4, SectionKind.FRONT_MATTER, "Instructions", "", source="contents")]
    start = 5
    pages = 0
    for n in range(1, 7):
        p_end = start + 13
        m_end = p_end + 7
        paper = Section(start, p_end, SectionKind.SAMPLE_PAPER, f"Sample Paper {n}", f"Paper {n}",
                        source="contents", paired_with=len(sections) + 1)
        scheme = Section(p_end + 1, m_end, SectionKind.MARKING_SCHEME, f"Marking Scheme {n}",
                         f"Paper {n}", source="contents", paired_with=len(sections))
        sections += [paper, scheme]
        start = m_end + 1
        pages = m_end
    return BookPlan("mock/sample_papers.pdf", "mock:2", pages, BookMode.SAMPLE_PAPERS, sections,
                    [PageFix(31, FixKind.ROTATE, 90, "Page was scanned sideways."),
                     PageFix(70, FixKind.CLEAN, 0, "Dark scan edge removed.")])


ECO_PARTS = [
    ("Part A: Statistics for Economics", ["Introduction", "Collection of Data", "Organisation of Data",
                                          "Presentation of Data", "Measures of Central Tendency",
                                          "Measures of Dispersion"]),
    ("Part B: Indian Economic Development", ["Indian Economy on the Eve of Independence",
                                              "Indian Economy 1950-1990", "Liberalisation, Privatisation and Globalisation",
                                              "Poverty", "Human Capital Formation"]),
]


def _economics() -> BookPlan:
    """A book whose chapters sit in two Parts (the Chapters screen groups them under Part headers)."""
    sections = [Section(1, 8, SectionKind.FRONT_MATTER, "Front matter", "", source="bookmarks")]
    start, n = 9, 0
    for part, titles in ECO_PARTS:
        for title in titles:
            n += 1
            s = Section(start, start + 13, SectionKind.CHAPTER, title, str(n), source="bookmarks")
            s.part = part                      # Section.part, read by the screens with getattr
            sections.append(s)
            start += 14
    return BookPlan("mock/economics_textbook.pdf", "mock:5", start - 1, BookMode.TEXTBOOK, sections, [])


def _analysing() -> BookPlan:
    return BookPlan("mock/question_bank.pdf", "mock:3", 200, BookMode.TEXTBOOK)


def _held() -> BookPlan:
    return BookPlan("mock/economics_guide.pdf", "mock:4", 180, BookMode.TEXTBOOK)


_drawn: dict[str, bytes] = {}        # each demo book is drawn once per run and written again from here


def _write_pdf(path: Path, title: str, plan: BookPlan) -> None:
    """A small stand-in PDF: page number, heading on section starts, grey text lines."""
    if title in _drawn:
        path.write_bytes(_drawn[title])
        return
    starts = {s.start_page: s for s in plan.sections}
    doc = pymupdf.open()
    for n in range(1, plan.page_count + 1):
        page = doc.new_page(width=300, height=420)
        page.draw_rect(pymupdf.Rect(0, 0, 300, 420), color=None, fill=(1, 1, 0.99))
        page.insert_text((24, 28), title, fontsize=7, color=(0.5, 0.5, 0.5))
        sec = starts.get(n)
        y = 70
        if sec:
            label = sec.number if sec.kind == SectionKind.CHAPTER else sec.kind.value.replace("_", " ").title()
            page.insert_text((24, 66), label.upper() if sec.kind != SectionKind.CHAPTER else f"CHAPTER {label}",
                             fontsize=9, color=(0.0, 0.4, 0.75))
            page.insert_textbox(pymupdf.Rect(24, 74, 276, 130), sec.title, fontsize=16,
                                fontname="hebo", color=(0.1, 0.12, 0.15))
            y = 140
        lines = page.new_shape()          # one drawing for all of them: one each took 15 s for the demo books
        for k in range(14):
            w = 252 if k % 5 != 4 else 140
            lines.draw_rect(pymupdf.Rect(24, y, 24 + w, y + 4))
            y += 13
            if y > 370:
                break
        lines.finish(color=None, fill=(0.82, 0.84, 0.87))
        lines.commit()
        page.insert_text((135, 404), str(n), fontsize=9, color=(0.35, 0.35, 0.4))
    doc.save(str(path))
    doc.close()
    _drawn[title] = path.read_bytes()


def build_mock_books() -> list[BookEntry]:
    """Five books named as his COC files are: a textbook with 2 'check' sections, sample
    papers, one still analysing, and one held as "already split" (the duplicate warning)."""
    folder = Path(tempfile.mkdtemp(prefix="splitplus_mock_"))
    atexit.register(shutil.rmtree, folder, True)
    held = DuplicateInfo(DupKind.SPLIT_BEFORE,
                         "already split on 3 Dec 2026 to D:\\COC\\Split\\Economics Class 12 Sample Book",
                         split_on="2026-12-03T10:15:00", output_folder="D:\\COC\\Split\\Economics Class 12 Sample Book")
    entries = [
        BookEntry("12A_WB_TB_ABC_2025-26_1", _textbook()),
        BookEntry("12A_WB_SP_PQR_2025-26", _papers()),
        BookEntry("11A_WB_QB_PQR_2", _analysing(), progress=0.4,
                  stage="Reading the contents page", state=BookState.ANALYSING),
        BookEntry("Economics Class 12 Sample Book", _held(), state=BookState.HELD, duplicate=held),
        BookEntry("12E_WB_TB_JKL_2025-26", _economics()),
    ]
    from splitplus.quality import NeedsYou, QualityReport, RescanItem
    entries[0].page_doubts = [NeedsYou(88, "This page may be upside down; its text is too faint to be sure.",
                                       PageFix(88, FixKind.ROTATE, 180, "Page was upside down."))]
    labels = [""] * 12 + [str(n) for n in range(1, 285)]      # printed numbers start after the front matter
    entries[0].report = QualityReport(
        "mock/accountancy_textbook.pdf", 296, page_labels=labels, rescan=[
            RescanItem(57, "45", "Text cut off at the left edge"),
            RescanItem(88, "76", "Page is blurry: the lower half cannot be read"),
            RescanItem(143, "131-132", "Printed pages 131-132 are missing", "missing", (142, 143), after=142),
            RescanItem(150, "138, 137", "PDF pages 150-151 are in the wrong order (their printed numbers run 138, 137).",
                       "order", (150, 151), (151, 150)),
            RescanItem(201, "189", "Page is very faint"),
            RescanItem(240, "228", "Page repeated: it is the same as page 239", "copy", (239, 240)),
            RescanItem(268, "256", "Only half the page was scanned"),
        ])
    for e in entries:
        pdf = folder / (e.name + ".pdf")          # named as his files are, so COC folders show
        _write_pdf(pdf, e.name, e.plan)
        e.plan.pdf_path = str(pdf)
    return entries


def build_mock_library() -> Library:
    """A split history to show on the History screen (never saved)."""
    lib = Library(Path(tempfile.gettempdir()) / "splitplus_mock_library.json")
    for src, out, when, n in [
        ("D:\\COC\\11A\\BOOKS\\TB\\11A_WB_TB_ABC_2025-26_3.pdf", "D:\\COC\\Split\\11A\\TB\\11A_WB_TB_ABC_2025-26_3",
         "2026-12-05T17:40:00", 14),
        ("D:\\COC\\12E\\BOOKS\\SP\\12E_WB_SP_PQR.pdf", "D:\\COC\\Split\\12E\\SP\\12E_WB_SP_PQR",
         "2026-12-04T11:02:00", 24),
        ("D:\\Books\\Economics Class 12 Sample Book.pdf", "D:\\COC\\Split\\Economics Class 12 Sample Book",
         "2026-12-03T10:15:00", 9),
    ]:
        lib.records.append(SplitRecord(fingerprint="mock", source_path=src, output_folder=out, date=when, files=n))
    return lib
