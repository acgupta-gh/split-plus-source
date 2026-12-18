"""2.11 (the sweep of his real books, 17 Dec 2026): faults found on books the key did
not hold. Every book here is MADE UP; each test fails on the 2.10 engine.

(4) Chapter names that are file names: books joined from separate files keep each
file's name as its bookmark ('Final 004', 'Probability pdf', 'Lesson 13.pmd pdf',
'3.pdf'), and the chapter took it as its name while the page printed
'Chapter 11 Binomial Theorem'.
"""
import pymupdf

from splitplus.engine import analyze
from splitplus.engine import polish as tidy


# (4) file-name bookmarks ---------------------------------------------------------

def test_a_file_name_is_told_from_a_chapter_name():
    for t in ("Final 004", "Final Final 12", "Probability pdf", "Rolles theorem & MVT.pdf", "3.pdf",
              "Lesson 13.pmd pdf", "COMPUTER PDF-converted 1", "Final_003", "Final_Final_7"):
        assert tidy.file_name(t), t
    for t in ("Final Accounts", "Law Final", "Chapter 4 Partnership", "Depreciation", "Accounts of PDFs",
              "Working with PDF Files", "Doc Holliday"):
        assert not tidy.file_name(t), t


def test_what_is_left_of_a_file_name():
    assert tidy._file_rest("Probability pdf") == "Probability"
    assert tidy._file_rest("Rolles theorem & MVT.pdf") == "Rolles theorem & MVT"
    assert tidy._file_rest("maths pdf 1-converted 1") == "maths"
    assert tidy._file_rest("Final Final 7") == ""
    assert tidy.weak_name(tidy._file_rest("3.pdf")) and tidy.weak_name(tidy._file_rest("Lesson 13.pmd pdf"))
    assert not tidy.weak_name("Probability")
    # a real name's own number stays (fresh review of 2.11)
    assert tidy._file_rest("Revision Test 1.pdf") == "Revision Test 1"
    assert tidy._file_rest("Class 12 Accounts Part 2.pdf") == "Class 12 Accounts Part 2"
    assert tidy._file_rest("Section 4 pdf") == "Section 4"
    assert tidy._file_rest("Lesson 13.pmd pdf") == "Lesson 13"
    assert tidy._file_rest("Probability (2).pdf") == "Probability"


TITLES = ["Sets and Relations", "Binomial Theorem", "Straight Lines", "Probability"]


def _joined_book(tmp_path, marks):
    """A 40-page book of 4 chapters (pages 1, 11, 21, 31), each opening with
    'Chapter n' over its name in big print, bookmarked with the given names."""
    doc = pymupdf.open()
    for i in range(40):
        p = doc.new_page()
        if i % 10 == 0:
            k = i // 10
            p.insert_text((72, 90), f"Chapter {k + 1}", fontsize=20)
            p.insert_text((72, 125), TITLES[k], fontsize=24)
            p.insert_text((72, 170), "Learning Objectives", fontsize=13)
        for j in range(18):
            p.insert_text((72, 220 + 24 * j), f"Body text line {j} of page {i + 1}, ordinary words of the book here.",
                          fontsize=11)
    doc.set_toc([[1, m, 1 + 10 * k] for k, m in enumerate(marks)])
    path = tmp_path / "joined.pdf"
    doc.save(path)
    return path


def test_a_draft_file_name_gives_way_to_the_page_name(tmp_path):
    plan = analyze(_joined_book(tmp_path, ["Final_001", "Final 004", "Final_Final_7", "Final Final 12"]))
    chapters = [s for s in plan.sections if s.start_page in (1, 11, 21, 31)]
    assert [s.title for s in chapters] == TITLES, [s.title for s in chapters]


def test_a_file_name_keeps_its_own_words_without_the_pdf(tmp_path):
    plan = analyze(_joined_book(tmp_path, [t + " pdf" for t in TITLES]))
    names = [s.title for s in plan.sections if s.start_page in (1, 11, 21, 31)]
    assert names == TITLES, names
    assert not any("pdf" in n.lower() for n in names)


def test_a_numbered_file_name_gives_way_too(tmp_path):
    plan = analyze(_joined_book(tmp_path, ["1.pdf", "2.pdf", "3.pdf", "4.pdf"]))
    names = [s.title for s in plan.sections if s.start_page in (1, 11, 21, 31)]
    assert names == TITLES, names


def test_a_real_name_with_final_in_it_is_kept(tmp_path):
    marks = ["Final Accounts", "Binomial Theorem", "Straight Lines", "Probability"]
    plan = analyze(_joined_book(tmp_path, marks))
    assert plan.sections[0].title != "Accounts"


# (2) numbered topics in the outline -------------------------------------------------

WORDS = ("angle triangle circle proof square number prime graph vertex edge line point area ratio side "
         "theorem lemma axiom chord radius centre arc tangent equation solution value").split()

def _topic_book(tmp_path, toc, pages=60):
    doc = pymupdf.open()
    for i in range(pages):
        p = doc.new_page()
        for j in range(18):
            w = [WORDS[(i * 7 + j * 3 + k) % len(WORDS)] for k in range(9)]
            p.insert_text((72, 120 + 24 * j), " ".join(w).capitalize() + ".", fontsize=11)
    doc.set_toc(toc)
    path = tmp_path / "topics.pdf"
    doc.save(path)
    return path


TOPIC_TOC = [[1, "Preface", 2],
             [1, "Chapter 1: Plane Geometry", 5], [2, "1.1 Role of Geometry", 5], [2, "1.2 Triangles", 6],
             [3, "1.2.1 Basic notations", 6], [3, "1.2.2 The Pythagorean theorem", 8], [3, "1.2.3 Similarity", 10],
             [2, "1.3 Circles", 13], [3, "1.3.1 Inscribed angles", 13], [3, "1.2.3 Cyclic quadrilaterals", 16],
             [1, "Chapter 2: Number Theory", 21], [2, "2.1 Division", 21], [3, "2.1.1 The division algorithm", 22],
             [3, "2.1.2 Linear equations", 26], [2, "2.2 Graphs", 30], [3, "2.2.1 Trails", 31],
             # an outline whose levels drift, as in his book: chapter 3 one level down
             [2, "Chapter 3: Inequalities", 40], [3, "3.1 An Example", 40], [3, "3.2 Classical Inequalities", 43],
             [4, "3.2.1 The resultant", 46]]


def test_numbered_topics_stay_inside_their_chapter(tmp_path):
    plan = analyze(_topic_book(tmp_path, TOPIC_TOC))
    starts = [s.start_page for s in plan.sections if s.kind.value == "chapter"]
    assert starts == [5, 21, 40], [(s.start_page, s.title) for s in plan.sections]
    assert plan.check() == []


def test_an_outline_of_chapters_alone_is_unchanged(tmp_path):
    toc = [[1, f"Chapter {k}: Topic {k}", 2 + 8 * k] for k in range(1, 6)]
    plan = analyze(_topic_book(tmp_path, toc))
    assert [s.start_page for s in plan.sections if s.kind.value == "chapter"] == [10, 18, 26, 34, 42]


def test_numbered_sections_with_no_chapter_entries_are_kept(tmp_path):
    """'1.1 Introduction', '1.2 ...' with no chapter entry above them: nothing to
    stand for them, so they stay the plan (nothing is merged away)."""
    toc = [[1, f"{k}.{j} Section {k}{j}", 2 + 10 * (k - 1) + 4 * (j - 1)] for k in (1, 2, 3) for j in (1, 2)]
    plan = analyze(_topic_book(tmp_path, toc))
    assert len([s for s in plan.sections if s.kind.value == "chapter"]) == 6


# (1) unit openers missed: chapters started 2-3 pages late ------------------------

from splitplus.engine.evidence import RE_ENTRY, RE_F_OF, _entry_line, classify  # noqa: E402
from splitplus.engine.text import dense  # noqa: E402


def test_a_page_range_written_with_to_starts_at_its_first_page():
    m = RE_ENTRY.match(_entry_line("6. Company Accounts - Issue of Shares Pg. 73 to 88"))
    assert m and m.group(3) == "73" and m.group(1).strip() == "6. Company Accounts - Issue of Shares"


def test_page_n_of_m_is_page_n():
    m = RE_F_OF.match(dense("Page 58 of 146"))
    assert m and m.group(1) == "58"


def test_a_named_unit_heading_a_little_above_body_size_is_a_unit():
    for t, k in [("UNIT 2: MONEY AND BANKING", 2), ("UNIT -6 Company Accounts - Issue of Shares", 6),
                 ("UNIT – 5 Financial Statement of Not-For-Profit Organizations", 5)]:
        assert classify(dense(t), t, 1.17) == ("unit", k), t
    assert classify(dense("Unit 2"), "Unit 2", 1.17) is None      # a bare one still needs big print
    assert classify(dense("unit cost of production"), "unit cost of production", 1.4) is None


LISTED = ["Partnership Firms - Fundamentals", "Change in Profit Sharing Ratio", "Admission of a Partner",
          "Dissolution of Firm", "Not-for-Profit Organisations", "Issue of Shares"]
PRINTED = ["Accounting for Partnership Firms", "Reconstitution - Change in Ratio", "Admission of Partner",
           "Dissolution of a Partnership Firm", "Financial Statements of NPO", "Company Accounts - Issue of Shares"]
LENS = [13, 9, 17, 11, 15, 12]


def _unit_book(tmp_path, front=6, unlisted=(3,)):
    """A made-up question bank joined from pieces, like his STU and VWX books: a
    contents page listing units as 'n. Name   Pg. a to b' (one unit left off the
    list), every page headed 'Page k of N' (k = PDF page - front), each unit
    opening with 'UNIT -n Name' in 14 pt over 12 pt questions, its printed name
    worded differently from the list's. Returns the path and the true starts."""
    starts, a = [], 1
    for n in LENS:
        starts.append(a)
        a += n
    total = front + sum(LENS)
    doc = pymupdf.open()
    for i in range(total):
        p = doc.new_page()
        no = i + 1
        if no == 2:
            p.insert_text((72, 80), "CONTENTS", fontsize=14)
            y = 120
            for k, name in enumerate(LISTED):
                if k in unlisted:
                    continue
                p.insert_text((72, y), f"{k + 1}. {name}", fontsize=12)
                p.insert_text((400, y), f"Pg. {starts[k]} to {starts[k] + LENS[k] - 1}", fontsize=12)
                y += 30
            continue
        if no > front:
            pr = no - front
            p.insert_text((250, 40), f"Page {pr} of {total - front}", fontsize=9)
            k = max(j for j in range(len(starts)) if starts[j] <= pr)
            if pr == starts[k]:
                p.insert_text((72, 70), f"UNIT -{k + 1}  {PRINTED[k]}", fontsize=14)
            for j in range(20):
                w = [WORDS[(no * 5 + j * 3 + q) % len(WORDS)] for q in range(9)]
                p.insert_text((72, 90 + 24 * j), f"Q{j + 1}. " + " ".join(w) + " ?", fontsize=12)
    path = tmp_path / "units.pdf"
    doc.save(path)
    return path, [front + s for k, s in enumerate(starts) if k not in unlisted]


def test_each_listed_unit_starts_on_its_own_unit_page(tmp_path):
    path, truth = _unit_book(tmp_path)
    plan = analyze(path)
    starts = [s.start_page for s in plan.sections if s.kind.value == "chapter"]
    assert set(truth) <= set(starts), [(s.start_page, s.title) for s in plan.sections]
    assert not any(t < s <= t + 3 for t in truth for s in starts), starts     # no late copy of a start


def _pages_with(tmp_path, name, total, heads, contents, foot):
    """A made-up book: heads {pdf page: [(text, size), ...]} at the top, the
    contents rows on page 2, foot(no) the footer text (or '')."""
    doc = pymupdf.open()
    for i in range(total):
        p = doc.new_page()
        no = i + 1
        if no == 2:
            p.insert_text((72, 80), "INDEX", fontsize=14)
            for k, (left, right) in enumerate(contents):
                p.insert_text((72, 120 + 30 * k), left, fontsize=12)
                p.insert_text((430, 120 + 30 * k), right, fontsize=12)
            continue
        y = 60
        for text, size in heads.get(no, []):
            p.insert_text((72, y), text, fontsize=size)
            y += size + 12
        if no > 3:
            for j in range(18):
                w = [WORDS[(no * 5 + j * 3 + q) % len(WORDS)] for q in range(9)]
                p.insert_text((72, y + 24 * j), f"Q{j + 1}. " + " ".join(w) + " ?", fontsize=12)
        if foot(no):
            p.insert_text((260, 800), foot(no), fontsize=9)
    path = tmp_path / name
    doc.save(path)
    return path


def test_a_unit_listed_by_number_and_name_starts_where_its_heading_is(tmp_path):
    """His VWX book: joined from pieces whose footers restart ('Page 1 of 5' in
    each), so the list's page numbers fit no page; each unit's own heading
    'UNIT 3: DETERMINATION OF INCOME ...' is printed once, a little above body size."""
    names = [("NATIONAL INCOME AND RELATED AGGREGATES", "NATIONAL INCOME AND AGGREGATES"),
             ("MONEY AND BANKING", "MONEY AND BANKING"),
             ("DETERMINATION OF EQUILIBRIUM INCOME", "DETERMINATION OF INCOME AND EMPLOYMENT"),
             ("GOVT. BUDGET AND THE ECONOMY", "GOVERNMENT BUDGET AND THE ECONOMY")]
    opens = [7, 13, 21, 28]                       # true first pages; the book has 36
    listed = [6, 11, 18, 24]                      # what the list prints (another edition's pages)
    contents = [(f"{k + 1} UNIT-{k + 1}: {a}", f"{listed[k]}-{(listed + [31])[k + 1] - 1}")
                for k, (a, _) in enumerate(names)]
    heads = {o: [(f"UNIT {k + 1}: {b}", 14)] for k, (o, (_, b)) in enumerate(zip(opens, names))}

    def foot(no):
        if no < 7:
            return ""
        k = max(j for j in range(4) if opens[j] <= no)
        return f"{no - opens[k] + 3}"             # each piece numbers its own pages from 3
    plan = analyze(_pages_with(tmp_path, "vwx.pdf", 36, heads, contents, foot))
    starts = [s.start_page for s in plan.sections if s.kind.value == "chapter"]
    assert starts == opens, [(s.start_page, s.title) for s in plan.sections]


def test_a_listed_chapter_moves_back_onto_its_named_unit_page(tmp_path):
    """His VWX 2023-24 book: the list puts 'Producer Behaviour' two pages after
    the page that opens it ('UNIT-3' over 'PRODUCER'S EQUILIBRIUM')."""
    opens = [6, 16, 27]
    units = [("UNIT-1", "THEORY OF CONSUMER BEHAVIOUR"), ("UNIT-2", "DEMAND AND ELASTICITY OF DEMAND"),
             ("UNIT-3", "PRODUCER'S EQUILIBRIUM")]
    listed = ["Consumer Behaviour", "Elasticity of Demand", "Producer Equilibrium and Costs"]
    contents = [(t, str(o + 2)) for t, o in zip(listed, opens)]      # printed = PDF page here
    heads = {o: [(u, 18), (n, 18)] for o, (u, n) in zip(opens, units)}
    plan = analyze(_pages_with(tmp_path, "vwx2.pdf", 36, heads, contents, lambda no: str(no) if no > 3 else ""))
    starts = [s.start_page for s in plan.sections if s.kind.value == "chapter"]
    assert starts == opens, [(s.start_page, s.title) for s in plan.sections]


# (5) searchable text on a rescanned page (review #12 of 2.10) ----------------------

def _scan_of(path, words_per_page, width=400, height=600):
    """A made-up scan: pages of big words, as pictures only (no text layer)."""
    doc = pymupdf.open()
    for w in words_per_page:
        p = doc.new_page(width=width, height=height)
        p.insert_text((50, 120), w, fontsize=36)
        p.insert_text((50, 200), "PAGE TEXT", fontsize=36)
    out = pymupdf.open()
    for p in doc:
        pix = p.get_pixmap(dpi=200, colorspace=pymupdf.csGRAY)
        q = out.new_page(width=p.rect.width, height=p.rect.height)
        q.insert_image(q.rect, pixmap=pix)
    out.save(path)
    return path


def _have_ocr():
    from splitplus import ocr
    try:
        ocr.engine_language()
        return True
    except ocr.OcrUnavailable:
        return False


def test_a_rescanned_page_gets_searchable_text_like_the_others(tmp_path):
    import pytest
    if not _have_ocr():
        pytest.skip("Windows OCR unavailable")
    from splitplus.export import ExportOptions, Preset, export_book
    from splitplus.fingerprint import fingerprint
    from splitplus.models import BookPlan, Section, SectionKind
    from splitplus.pageedits import PageEdits, Source
    book = _scan_of(tmp_path / "Book.pdf", ["ALPHA", "BRAVO", "CHARLIE", "DELTA"])
    rescan = _scan_of(tmp_path / "rescan.pdf", ["RESCANNED"])
    plan = BookPlan(str(book), fingerprint(book), 4, sections=[Section(1, 4, SectionKind.CHAPTER, "One", "1")])
    plan.page_edits = PageEdits(replaced={2: Source(str(rescan), 1)})
    r = export_book(plan, book, tmp_path / "o", ExportOptions(preset=Preset.LOSSLESS, searchable_text=True))
    assert r.ok, r.message
    with pymupdf.open(r.files[0].path) as d:
        assert d[0].search_for("ALPHA"), "the book's own scanned page is searchable"
        assert d[1].search_for("RESCANNED"), "the rescanned page is searchable too"
    assert r.files[0].searchable_pages == [1, 2, 3, 4]


# (3) a chapter that opens part-way down a page, under the last one's answers --------

MID_TITLES = ["Collection of Facts", "Arranging the Facts", "Showing Facts in Tables", "Drawing the Facts"]


def _mid_book(tmp_path, opens=(3, 12, 21, 30), mid=(12, 21), total=38, stray=None):
    """A made-up book with no contents list: 'CHAPTER n' over a two-line title;
    chapters in `mid` open at 40% of their first page, under the answers of the
    chapter before."""
    doc = pymupdf.open()
    for no in range(1, total + 1):
        p = doc.new_page()
        if no in opens:
            n = opens.index(no) + 1
            y = 330 if no in mid else 70
            if no in mid:
                p.insert_text((72, 60), "Answers", fontsize=16, fontname="hebo")
                for j in range(9):
                    p.insert_text((72, 90 + 24 * j), f"{j + 1}. ({'abcd'[j % 4]})  {WORDS[(no + j) % len(WORDS)]}",
                                  fontsize=11)
            p.insert_text((72, y), f"CHAPTER {n}", fontsize=20, fontname="hebo")
            words = MID_TITLES[n - 1].upper().split()
            p.insert_text((72, y + 28), " ".join(words[:2]), fontsize=20, fontname="hebo")
            p.insert_text((72, y + 56), " ".join(words[2:]) or "AND MORE", fontsize=20, fontname="hebo")
            body_from = y + 90
        else:
            p.insert_text((72, 40), "Statistics for Classes", fontsize=9)
            body_from = 70
            if stray and no == stray[0]:
                # 'CHAPTER 1' again in big type part-way down: an answers section
                for j in range(9):
                    p.insert_text((72, 70 + 24 * j), f"{j + 1}. ({'abcd'[j % 4]}) {WORDS[j]}", fontsize=11)
                p.insert_text((72, 330), f"CHAPTER {stray[1]}", fontsize=20, fontname="hebo")
                p.insert_text((72, 358), MID_TITLES[stray[1] - 1].upper(), fontsize=20, fontname="hebo")
                body_from = 400
        for j in range(int((780 - body_from) // 24)):
            w = [WORDS[(no * 7 + j * 3 + q) % len(WORDS)] for q in range(9)]
            p.insert_text((72, body_from + 24 * j), f"Q{j + 1}. " + " ".join(w) + " ?", fontsize=11)
        p.insert_text((290, 815), str(no + 10), fontsize=9)
    path = tmp_path / "mid.pdf"
    doc.save(path)
    return path


def test_a_chapter_opening_part_way_down_a_page_is_still_a_chapter(tmp_path):
    plan = analyze(str(_mid_book(tmp_path)))
    starts = [s.start_page for s in plan.sections if s.kind.value == "chapter"]
    assert starts == [3, 12, 21, 30], [(s.start_page, s.title) for s in plan.sections]
    # named from its own heading, not from the answers of the chapter before above it
    names = [s.title.lower() for s in plan.sections if s.kind.value == "chapter"]
    assert all(t.split()[0].lower() in n for t, n in zip(MID_TITLES, names)), names


def test_the_part_search_cuts_it_where_its_heading_is(tmp_path):
    from splitplus.subsections import finder
    from splitplus.subsections.pagelines import read_page
    path = _mid_book(tmp_path)
    plan = analyze(str(path))
    with pymupdf.open(str(path)) as d:
        finder._refine_starts(plan, {no: read_page(d[no - 1], no) for no in (12, 21)})
    by = {s.start_page: s for s in plan.sections}
    for no in (12, 21):
        assert 0.33 < by[no].start_y < 0.42, (no, by[no].start_y)


def test_a_big_chapter_line_out_of_order_is_not_a_start(tmp_path):
    """An answers section that lists 'CHAPTER 1' again part-way down a page."""
    plan = analyze(str(_mid_book(tmp_path, stray=(35, 1))))
    assert [s.start_page for s in plan.sections if s.kind.value == "chapter"] == [3, 12, 21, 30]


def test_a_unit_line_repeated_over_several_pages_is_a_running_header(tmp_path):
    """'Unit 3: Producer Behaviour and Supply' a little above body size at the
    top of several pages inside the unit: a header, not three unit openers."""
    line = [("Unit 3: Producer Behaviour and Supply", 14)]
    heads = {4: [("CHAPTER 1", 20), ("COST AND REVENUE", 20)], 10: line, 15: line, 20: line}
    path = _pages_with(tmp_path, "rep.pdf", 26, heads, [], lambda no: "")
    from splitplus.engine import evidence as E
    grab = {}
    real = tidy.polish

    def keep(book, secs):
        grab["b"] = book
        return real(book, secs)
    tidy.polish = keep
    try:
        analyze(str(path))
    finally:
        tidy.polish = real
    units = [no for no, cs in grab["b"].clues.items() for c in cs if c.source == "heading" and c.kind == "unit"]
    assert units == [], units
    assert E  # the module the rule lives in


# the fresh review of 2.11 (18 Dec): faults in the new rules -------------------------

TWO_PARTS = [[1, "Part A: Facts", 3], [2, "Chapter 1: Introduction", 5], [3, "1.1 Meaning", 5],
             [3, "1.2 Scope", 10], [2, "Chapter 2: Gathering", 20], [3, "2.1 Sources", 20],
             [3, "2.2 Census and sample", 28], [1, "Part B: Choices", 58],
             [2, "Chapter 1: Introduction to Choices", 60], [3, "1.1 Central problems", 60],
             [3, "1.2 Production possibility", 66], [2, "Chapter 2: Balance", 80], [3, "2.1 Utility", 80],
             [3, "2.2 Indifference curve", 90]]
MARKS_TOC = [[1, "1 Real Numbers", 5], [2, "1.1 Euclid lemma", 5], [2, "1.2 Fundamental theorem", 9],
             [2, "3 Marks Questions", 14], [1, "2 Polynomials", 20], [2, "2.1 Zeroes", 20],
             [2, "2.2 Division algorithm", 25], [1, "3 Linear Equations", 40], [2, "3.1 Graphical method", 40],
             [2, "3.2 Substitution", 46], [1, "4 Quadratic Equations", 60], [2, "4.1 Roots", 60],
             [2, "4.2 Nature of roots", 66]]


def test_each_part_keeps_its_own_chapters_when_numbers_restart(tmp_path):
    plan = analyze(str(_topic_book(tmp_path, TWO_PARTS, pages=120)))
    starts = {s.start_page for s in plan.sections}
    assert {60, 80} <= starts, [(s.start_page, s.title) for s in plan.sections]
    assert not {66, 90} & starts


def test_a_numbered_entry_inside_a_chapter_does_not_claim_a_chapter_number(tmp_path):
    plan = analyze(str(_topic_book(tmp_path, MARKS_TOC, pages=80)))
    chapters = [s.start_page for s in plan.sections if s.kind.value == "chapter"]
    assert [p for p in chapters if p in (5, 20, 40, 60)] == [5, 20, 40, 60], chapters
    assert not {9, 25, 46, 66} & set(chapters)


def _answers_book(tmp_path, divider):
    """Chapters 1-4 at the top of 3, 12, 21, 30; then an answers section that
    prints 'CHAPTER 1' at the top and 'CHAPTER 2..4' part-way down later pages
    (after an 'ANSWERS' divider page when `divider`)."""
    doc = pymupdf.open()
    first = 35 if divider else 34
    ans = {first + k: (k + 1, 110 if k == 0 else 330) for k in range(4)}
    for no in range(1, 42):
        p = doc.new_page()
        body_from = 70
        if no in (3, 12, 21, 30):
            n = (3, 12, 21, 30).index(no) + 1
            p.insert_text((72, 70), f"CHAPTER {n}", fontsize=20, fontname="hebo")
            p.insert_text((72, 98), MID_TITLES[n - 1].upper(), fontsize=20, fontname="hebo")
            body_from = 140
        elif divider and no == 34:
            p.insert_text((72, 300), "ANSWERS", fontsize=28, fontname="hebo")
            body_from = 800
        elif no in ans:
            k, y = ans[no]
            if no == first:
                p.insert_text((72, 60), "ANSWERS", fontsize=20, fontname="hebo")
            else:
                for j in range(9):
                    p.insert_text((72, 70 + 24 * j), f"{j + 1}. ({'abcd'[j % 4]}) {WORDS[(no + j) % len(WORDS)]}",
                                  fontsize=11)
            p.insert_text((72, y), f"CHAPTER {k}", fontsize=20, fontname="hebo")
            p.insert_text((72, y + 28), MID_TITLES[k - 1].upper(), fontsize=20, fontname="hebo")
            body_from = y + 60
        else:
            p.insert_text((72, 40), "Statistics for Classes", fontsize=9)
        for j in range(int((780 - body_from) // 24)):
            w = [WORDS[(no * 7 + j * 3 + q) % len(WORDS)] for q in range(9)]
            p.insert_text((72, body_from + 24 * j), f"{j + 1}. ({'abcd'[j % 4]}) " + " ".join(w), fontsize=11)
        p.insert_text((290, 815), str(no + 10), fontsize=9)
    path = tmp_path / f"answers{int(divider)}.pdf"
    doc.save(path)
    return path


def test_chapter_numbers_restarting_in_the_answers_are_not_followed(tmp_path, monkeypatch):
    from splitplus.engine import evidence as E
    for divider in (False, True):
        path = _answers_book(tmp_path, divider)
        got = [s.start_page for s in analyze(str(path)).sections]
        monkeypatch.setattr(E, "mid_chapter_pass", lambda book: None)
        without = [s.start_page for s in analyze(str(path)).sections]
        monkeypatch.undo()
        assert got == without, (divider, got, without)


def test_a_roman_unit_keeps_its_number_and_a_unit_test_is_no_unit():
    for t, n in (("UNIT IV Theory of Demand", 4), ("UNIT I Introduction to Accounting", 1), ("UNIT X Money", 10)):
        assert classify(dense(t), t, 1.5) == ("unit", n), t
    t = "Unit 3 Assessment Worksheet"
    assert classify(dense(t), t, 1.15) is None


def test_no_windows_ocr_is_said_once_with_a_rescanned_page(tmp_path, monkeypatch):
    from splitplus.export import ExportOptions, Preset, export_book
    from splitplus.export import textlayer
    from splitplus.fingerprint import fingerprint
    from splitplus.models import BookPlan, Section, SectionKind
    from splitplus.ocr import OcrUnavailable
    from splitplus.pageedits import PageEdits, Source

    def no_ocr(*a, **k):
        raise OcrUnavailable("no OCR language")
    monkeypatch.setattr(textlayer, "ocr_words", no_ocr)
    book = _scan_of(tmp_path / "Book.pdf", ["ALPHA", "BRAVO", "CHARLIE", "DELTA"])
    rescan = _scan_of(tmp_path / "rescan.pdf", ["RESCANNED"])
    plan = BookPlan(str(book), fingerprint(book), 4, sections=[Section(1, 4, SectionKind.CHAPTER, "One", "1")])
    plan.page_edits = PageEdits(replaced={2: Source(str(rescan), 1)})
    r = export_book(plan, book, tmp_path / "o", ExportOptions(preset=Preset.LOSSLESS, searchable_text=True))
    assert r.ok, r.message
    said = [w for w in r.warnings if w.startswith("Searchable text was not added")]
    assert len(said) == 1, r.warnings
