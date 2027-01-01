"""Weigh the clues and turn them into a plan of sections that tile the book.

A page becomes a start when its clues add up (ACCEPT), and is SURE when two
different sources agree or one source is unmistakable (a "Sample Paper 3"
heading, a trusted bookmark). Everything else that is still accepted is
CHECK, with one plain line saying what is doubtful.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field, replace

from ..models import BookMode, Certainty, Section, SectionKind, Suggestion
from .evidence import TITLE_PRINTED, Book, Clue, listed_spans
from .parts import part_label
from .text import (RE_CONTENTS_WORD, RE_FRONT, RE_INNER, RE_SUBNUM, clean_title, dense, lead_strip, letters, number_in,
                   similar)

ACCEPT = 0.5
SURE_ONE = 0.65      # one source this strong is enough
SURE_TWO = 0.6       # two sources together this strong are enough

KIND_PRIORITY = {"bookmarks": 5, "heading": 4, "series": 3.5, "contents": 3, "folio": 2, "header": 1}


@dataclass
class Start:
    page: int
    score: float
    families: dict[str, float]
    kind: str
    title: str
    number: int | None
    clues: list[Clue] = field(default_factory=list)
    doubt: str = ""          # a reason found while planning that the start needs a look
    marks: set[int] = field(default_factory=set)   # pages the book's own bookmarks point at
    opener: int | None = None    # moved back to a divider: the opener page its signals are on


def _combine(ws: list[float]) -> float:
    miss = 1.0
    for w in ws:
        miss *= 1 - w
    return 1 - miss


def same_line(c: Clue, clues: list[Clue]) -> bool:
    """A series clue that was read from the same line (or block) of print as
    one of the page's heading clues: the look-alike numbered heading itself,
    the 'Time allowed / Maximum marks' block, or a question-paper cover's
    'Series ...' line. Two clues from one line are one source, not two."""
    if c.source != "series":
        return False
    heads = [h for h in clues if h.source == "heading"]
    key = letters(c.title)[:24]
    for h in heads:
        if key and len(key) >= 5 and letters(h.title)[:24] == key:
            return True
        if "open alike" in c.note and h.note.startswith("time allowed"):
            return True
        if h.note.startswith("question paper cover") and (re.search(r"series", dense(c.title))
                                                           or "open alike" in c.note):
            return True
    return False


def score_page(no: int, clues: list[Clue]) -> Start:
    fam: dict[str, list[float]] = {}
    echo = 0.0
    for c in clues:
        if same_line(c, clues):
            echo = max(echo, c.weight)
            continue
        fam.setdefault(c.source, []).append(c.weight)
    families = {}
    for f, ws in fam.items():
        if f in ("heading", "contents"):
            families[f] = min(0.9, _combine(ws))
        else:
            families[f] = max(ws)
    if echo:
        families["heading"] = max(families.get("heading", 0.0), echo)
    score = _combine(list(families.values()))
    # kind and title: the most trusted clue that names one
    kind, title, number = "", "", None
    best_k, best_t = -1.0, -1.0
    for c in clues:
        pr = KIND_PRIORITY.get(c.source, 0) + c.weight
        if c.kind and pr > best_k:
            kind, best_k = c.kind, pr
        if c.number is not None and number is None and c.kind in ("chapter", "paper", "scheme", ""):
            number = c.number
        if c.title and len(letters(c.title)) >= 3:
            # contents titles are typed-out names; heading rows are often OCR'd art
            tp = pr + {"contents": 3, "bookmarks": 3, "heading": 0.5 if c.weight >= 0.45 else 0}.get(c.source, 0)
            if tp > best_t:
                title, best_t = c.title, tp
    agreed = {c.number for c in clues if c.source == "contents"} & {c.number for c in clues if c.source == "folio"} - {None}
    if number is not None and len(agreed) == 1 and number not in agreed:
        number = agreed.pop()  # 'CHAPTERI' for CHAPTER 9: the contents page and the page numbers both say 9
    listed = next((c.title for c in clues if _mapped(c) and c.title), "")
    if listed and number is not None and not any(c.number is not None and _mapped(c) for c in clues) \
            and re.search(rf"[A-Za-z]{{2,}}\W.*?(?<!\d){number}(?!\d)", listed):
        number = None          # 'Microeconomics in 12 Pages': the number is a word of its name, not chapter 12
    if kind == "paper" and RE_ANSWERS_HEAD.match(letters(listed)) and not re.search(r"\d|\b[IVX]+\b", listed) \
            and not any(c.source == "series" for c in clues):
        # 'Answers of Revision Test Papers', set on two lines: the line 'Test Papers'
        # is the end of its name, and 'Chapter 1' under it is the first block of answers
        # ('Answers: Sample Paper 3' is one paper's: its number stays)
        kind, number = "scheme", None
    if kind == "front" and re.match(r"\W{0,2}\d{1,2}\s*[.)]", listed) and not any(
            c.kind == "front" for c in clues if c.source == "contents") and not RE_FRONT.match(dense(lead_strip(listed))) \
            and not re.search(r"syllabus|curricul", dense(listed)):
        kind = "chapter"       # a box headed 'Contents' in the drawing chapter 1 opens with: the list says what it is
    # 'Chapter: Cost', 'ChapterCost' lose the word; 'Chapterwise ...' keeps its name (2.12, F5)
    title = re.sub(r"^(?:(?i:c\W?h\W?a\W?p\W?t\W?e\W?r)\W+|[Cc]hapter(?=[A-Z][a-z]))(?=[A-Za-z])", "",
                   title).strip() or title
    return Start(no, score, families, kind, title, number, list(clues))


def snap_to_headings(book: Book) -> None:
    """A contents / numbering clue lands on the printed first page (say 6.1), but
    the chapter may open a page or two earlier on unnumbered pages with its
    heading. Move such clues onto the heading page."""
    def heading_w(no: int) -> float:
        return max((c.weight for c in book.clues.get(no, []) if c.source == "heading"
                    and c.kind in ("chapter", "paper", "scheme", "")), default=0.0)

    def fits(q: int, movable: list[Clue], no: int) -> bool:
        """The heading on q can be the one the moved clue names: it names a
        kind of section, or its words match the contents title."""
        here = book.clues.get(q, [])
        own = [c for c in here if _mapped(c)]
        if own and not any(_alike(c.title, m.title) for c in own for m in movable):
            return False      # q is where the contents list puts another section ('Special Tips ... R.51',
            # 'Answers ... R.53'): its heading is that section's
        heads = [c for c in here if c.source == "heading" and c.weight >= 0.45]
        if no in book.confirmed:
            # this very page prints the listed title, where the whole list puts
            # it: only a heading with the same name can open the section earlier
            return any(_alike(h.title, m.title) for h in heads for m in movable if m.title)
        for h in heads:
            for m in movable:
                # a chapter's entry does not move onto a test / paper heading (a
                # chapter's last-page "Self Evaluation Test") unless the titles match
                paper_only = h.kind in ("paper", "scheme") and m.kind not in ("paper", "scheme")
                if h.kind and not paper_only and (not m.kind or m.kind == h.kind
                                                  or {m.kind, h.kind} <= {"chapter", "part", "unit"}):
                    return True
                if _alike(h.title, m.title) or not m.title:
                    return True
        return False

    def named_unit(q: int, movable: list[Clue]) -> bool:
        """q is a unit's opening page whose heading names the listed section
        ('UNIT-3 PRODUCER'S EQUILIBRIUM' for 'Producer Behaviour'), a page or
        three before where the list's numbers put it (2.11, the sweep)."""
        if any(_mapped(c) and not any(_alike(c.title, m.title) for m in movable) for c in book.clues.get(q, [])):
            return False
        return any(c.source == "heading" and c.kind == "unit" and _alike(c.title, m.title)
                   for c in book.clues.get(q, []) for m in movable if m.source == "contents" and m.title)

    def printed_here(q: int, movable: list[Clue]) -> bool:
        """q prints the listed title under a heading of its own: the entry's own
        page, a page or two from where its number lands (2.12, F2: 'CS-02
        Theory Base ...' under 'Comprehensive Sheet-2', listed two pages early)."""
        def own_heading(kind: str) -> bool:
            # an answers heading ('Answer' over a worked solution that says
            # 'Prepare a cash flow statement') is not a chapter's own heading
            # (fix after the 2.12 sweep: a book's cash flow chapter moved there, SURE)
            return any(c.source == "heading" and c.weight >= 0.3 and (
                c.kind in ("chapter", "paper", "") or (c.kind == "scheme" and kind == "scheme"))
                for c in book.clues.get(q, []))
        return any(c.note == TITLE_PRINTED and c.title and c.title == m.title and own_heading(m.kind)
                   for c in book.clues.get(q, []) for m in movable)

    def title_page_named(q: int, movable: list[Clue]) -> bool:
        """q is a title page (a few words in large type, nothing else) whose
        words are the listed title's, a page or three before where its number
        lands: the section's cover ('Higher Order Thinking Skills' for 'Higher
        Order Thinking Skills (HOTS) Questions', 2.12, F2)."""
        if not any(m.source == "contents" and m.title for m in movable) or not callable(getattr(book, "page", None)):
            return False
        if q <= max(book.contents_pages, default=0) or not _title_page(book, q):
            return False        # the book's own cover ('ACCOUNTANCY') names no section
        words = letters(" ".join(r.text for r in book.page(q).rows if len(letters(r.text)) >= 3))
        return len(words) >= 10 and any(
            m.source == "contents" and m.title and words in letters(m.title)
            and len(words) >= 0.5 * len(letters(m.title)) for m in movable)

    moves = []
    for no, clues in list(book.clues.items()):
        movable = [c for c in clues if c.source in ("contents", "folio")]
        if not movable or heading_w(no) >= 0.45:
            continue
        for q in (no - 1, no - 2, no - 3, no + 1, no + 2):
            if q > no and any(c.note == TITLE_PRINTED for c in movable):
                break       # the contents title is printed on this very page: the section does not open later
            if 1 <= q <= book.n and ((heading_w(q) >= 0.45 and fits(q, movable, no))
                                     or (q < no and named_unit(q, movable)) or printed_here(q, movable)
                                     or (q < no and title_page_named(q, movable))):
                between = range(min(q, no) + 1, max(q, no))
                if any(heading_w(b) >= 0.45 for b in between):
                    break
                moves.append((no, q, movable))
                break
    for no, q, movable in moves:
        book.clues[no] = [c for c in book.clues[no] if c not in movable]
        book.clues[q].extend(movable)


def _alike(a: str, b: str) -> bool:
    """Two titles name the same thing (OCR noise, one cut short, a number in front)."""
    ka = letters(re.sub(r"^\W*\d{1,2}\s*[.)]?\s*", "", a or ""))
    kb = letters(re.sub(r"^\W*\d{1,2}\s*[.)]?\s*", "", b or ""))
    if len(ka) < 5 or len(kb) < 5:
        return False
    if ka in kb or kb in ka:
        return True
    wa = {w for w in re.findall(r"[a-z]{5,}", (a or "").lower())}
    wb = {w for w in re.findall(r"[a-z]{5,}", (b or "").lower())}
    if wa & wb - {"paper", "chapter", "sample", "practice", "question", "questions"}:
        return True
    import difflib
    return difflib.SequenceMatcher(None, ka[:40], kb[:40]).ratio() >= 0.6


def _same_title(a: str, b: str) -> bool:
    """Two chapter titles are the same name (the chapter word, its number and
    OCR noise aside): one holds the other, or they read nearly alike."""
    def key(t: str) -> str:
        t = re.sub(r"(?i)^\W*(?:c\W?h\W?a\W?p\W?t\W?e\W?r|unit|lesson)\W*(?:\d{1,2}|[ivxlo]{1,4}|i0|io)?\b\W*", "", t or "")
        t = re.sub(r"(?i)^\W*(?:[ivxlo]{1,4}|i0)\s*[.):]\s*", "", t)      # 'IO:' is an OCR'd '10:'
        return letters(re.sub(r"^\W*\d{1,2}\s*[.):]?\s*", "", t))
    ka, kb = key(a), key(b)
    if len(ka) < 12 or len(kb) < 12:
        return False
    import difflib
    short, long_ = sorted((ka, kb), key=len)
    return short in long_ or difflib.SequenceMatcher(None, ka[:50], kb[:50]).ratio() >= 0.85


def _contents_blocks_later(book: Book) -> None:
    """A contents list / syllabus bound in after the first chapter (a 327-page picture-only question bank
    has them at the back) is its own front-matter section."""
    pages = sorted(c for c in book.contents_pages if c > book.front_span)
    blocks = []
    for no in pages:
        if blocks and no - blocks[-1][-1] <= 1:
            blocks[-1].append(no)
        else:
            blocks.append([no])
    for b in blocks:
        first = b[0]
        # a syllabus / design page just before the contents list belongs with it
        for q in range(first - 1, max(first - 5, 0), -1):
            if any(c.kind == "front" for c in book.clues.get(q, [])):
                first = q
        book.add(first, Clue("heading", 0.6, "front", "Contents / syllabus", None, "contents list"))


def _inside_run(book: Book, no: int) -> bool:
    """The page carries the same chapter running header as the pages around it:
    it sits inside a chapter, so a lone heading there is an inner heading."""
    keys = {k for k in book.running.get(no, set()) if k not in book.bookwide}
    if not keys:
        return False
    before = set().union(*(book.running.get(q, set()) for q in range(no - 3, no)))
    after = set().union(*(book.running.get(q, set()) for q in range(no + 1, no + 4)))
    return bool(keys & before & after)


def _empty(book: Book, no: int) -> bool:
    p = book.page(no)
    return p.blank or not any(len(letters(r.text)) >= 3 for r in p.rows)


def _text_rows(book: Book, no: int) -> int:
    return sum(1 for r in book.page(no).rows if len(letters(r.text)) >= 3)


def _in_chapter_run(book: Book, no: int) -> bool:
    return any(k not in book.bookwide for k in book.running.get(no, set()))


def _all_placed(book: Book) -> bool:
    """A short list (volume 2 of a book: two chapters) whose every numbered chapter has its page:
    it says what the chapters are as surely as a long one."""
    own = [e for e in book.entries if re.match(r"^\W{0,2}\d{1,2}\s*[.)]", e["title"]) and not e.get("inside")]
    return len(own) >= 2 and all(e.get("pdf") for e in own)


def _contents_heading(book: Book, no: int) -> bool:
    """The book's own contents page, by its heading: not the title page of a Part with its list."""
    rows = book.page(no).rows
    return no == min(book.contents_pages, default=0) and not any(part_label(r.readable) for r in rows if r.y < 0.3) \
        and any(RE_CONTENTS_WORD.match(lead_strip(r.dense)) and len(letters(r.text)) <= 25 for r in rows if r.y < 0.3)


def _opens_own_run(book: Book, s: Start) -> bool:
    """A chapter heading at the top of a page whose chapter's own page numbers
    ('1.2', '1.3' ... printed on the pages) begin within the next 3 pages and run
    on: the book's first chapter, even where the scan put a contents page after it
    (2.11, F4 of the sweep: chapter 1 of a 582-page book was taken into 59 pages
    of front matter, marked sure, because two contents pages followed its opener)."""
    if not any(c.source == "heading" and c.kind == "chapter" and c.weight >= 0.5 for c in s.clues):
        return False
    return any(s.page < a <= s.page + 3 and b - a >= 8 and (s.number is None or s.number == k)
               for k, (a, b) in book.chapter_runs.items())


def _front_page(book: Book, no: int) -> bool:
    return no in book.contents_pages or any(c.kind == "front" for c in book.clues.get(no, []))


def _says_part(book: Book, no: int) -> bool:
    return any(c.source in ("heading", "bookmarks") and c.kind in ("part", "unit") for c in book.clues.get(no, []))


def _blankish(book: Book, no: int) -> bool:
    """A blank page: nothing on it, almost no ink in its strips, or one of the
    rotated empty pages his scans put between a divider and its opener."""
    p = book.page(no)
    return p.blank or getattr(p, "inkless", False) or (p.landscape and _empty(book, no))


PICTURE_INK = 0.25    # a scanned page this dark all over is a picture (text pages measure ~0.1-0.15)


def _picture_page(book: Book, no: int) -> bool:
    """A full-page picture (a divider's artwork) on which OCR read at most a
    caption or a quotation in small type."""
    p = book.page(no)
    rows = [r for r in p.rows if len(letters(r.text)) >= 3]
    return p.picture and getattr(p, "ink", -1.0) >= PICTURE_INK and len(rows) <= 2 \
        and all(book.rel(p, r) < 1.3 for r in rows)


def _textless_run(book: Book, no: int) -> int:
    """How many pages up to and including `no` in a row carry ink but no
    readable text (handwritten answers, photographs)."""
    k = 0
    q = no
    while q >= 1 and _empty(book, q) and not book.page(q).blank:
        k += 1
        q -= 1
    return k


def _divider_pair(book: Book, a: "Start", b: "Start") -> bool:
    """a is a divider page (Part / Unit / a section's name in large type, little
    text) straight before b, the opener it introduces."""
    if b.page - a.page != 1 or _in_chapter_run(book, a.page) or a.page in book.contents_pages:
        return False
    if _text_rows(book, a.page) > 25 or b.kind in ("front", "scheme"):
        return False
    return a.kind in ("part", "unit") or _says_part(book, a.page)


def _numbered_inside(book: Book, no: int) -> bool:
    """The page's header line carries a printed page number well inside a
    chapter's own numbering ('Cost  6.59'): a page of the chapter before, never
    a divider before the next one (2.12, F3: a 'POWER BOOSTER' summary page,
    then a blank page, then chapter 7's opener)."""
    for r in book.page(no).rows:
        if r.y >= 0.08:
            continue
        for piece in (r.pieces[0], r.pieces[-1]) if r.pieces else ():
            m = re.fullmatch(r"\W{0,2}(\d{1,2})\s?\.\s?(\d{1,3})\W{0,2}", piece)
            if m and int(m.group(2)) >= 3 and len(letters(r.text)) >= 3:
                return True
    return False


def _divider_before(book: Book, opener: int, floor: int) -> int | None:
    """A divider page (Part A, Unit 6, Sample Papers, Examination Corner) just
    before an opener, with at most one empty page between: the divider is
    where his file should begin. It carries little text and no running header
    of the chapter before it."""
    for d in (opener - 2, opener - 1):
        if d <= floor or d < 1:
            continue
        full = [q for q in range(d + 1, opener) if not _empty(book, q)]
        if full:
            # only a Part divider may have one front-matter page (a question-paper
            # design, a syllabus) between it and the opener
            if not (len(full) == 1 and _front_page(book, full[0])
                    and (_says_part(book, d) or _empty(book, d))):
                continue
        p = book.page(d)
        if _in_chapter_run(book, d) or book.blank_page(d) or _numbered_inside(book, d):
            continue      # a blank page is never a start, nor a divider
        if _contents_heading(book, d):
            continue      # a short list (two chapters) is no divider of the first of them (1 Jan 2027)
        if _empty(book, d) or _picture_page(book, d):
            # an image-only divider (a picture, no readable words) is upright;
            # the blank end-of-chapter pages in his scans are the rotated ones
            if p.landscape:
                continue
            if _textless_run(book, d) >= 3:
                continue      # one of a run of pages with no readable text (handwriting, pictures)
            # a picture page between two chapters' running headers, or a
            # picture page followed by a blank page (or a question-paper design)
            # before the opener; a text-less page that is not blank between them
            # means handwriting or pictures, not a divider
            if d == opener - 1 and d > 1 and _in_chapter_run(book, d - 1):
                return d
            if d == opener - 2 and (_blankish(book, d + 1) or full):
                return d
            continue
        if _text_rows(book, d) > (12 if d in book.contents_pages else 25):
            continue
        big = max((book.rel(p, r) for r in p.rows if len(letters(r.text)) >= 3), default=0)
        if big < 1.6:
            continue          # a divider shows its name in large type
        if d == opener - 1 and not any(c.source == "heading" and c.kind in ("part", "unit")
                                       for c in book.clues.get(d, [])) \
                and not _names_contents_group(book, d):
            continue          # with no empty page between, it must say Part / Unit
        return d
    return None


def _title_page(book: Book, no: int) -> bool:
    """A section's own title page: a few words, all in large type, part-way
    down the page, and nothing else ('SAMPLE PAPERS / WITH COMPLETE SOLUTIONS')."""
    p = book.page(no)
    if p.landscape:
        return False
    rows = [r for r in p.rows if len(letters(r.text)) >= 3 and 0.11 <= r.y < 0.9]
    if not rows or len(rows) > 8 or any(r.y < 0.3 for r in rows):
        return False
    rels = [book.rel(p, r) for r in rows]
    return max(rels) >= 2.0 and min(rels) >= 1.4


def _art_page(book: Book, no: int) -> bool:
    """A full-page picture with no readable words of its own, upright and not
    one of a run of such pages (handwriting, photographs)."""
    p = book.page(no)
    return _picture_page(book, no) and not p.landscape and _textless_run(book, no) < 3 \
        and not (no > 1 and _picture_page(book, no - 1))


DIVIDER_WHY = ("Page {d} before the heading on page {o} looks like this section's divider page ({what}), so the "
               "section is started on it. Check it begins there and not on page {o}.")


def _plain_divider(book: Book, opener: int, floor: int) -> tuple[int, str] | None:
    """The page straight before an opener is a divider that _divider_before
    could not confirm by a Part / Unit label or a running header around it: a
    title page (a few words in large type, nothing else) or a full-page
    picture. Returns (page, what it looks like); the start moves there and is
    CHECK, never SURE."""
    d = opener - 1
    if d <= floor or d < 2 or d in book.contents_pages or _front_page(book, d) or book.blank_page(d) \
            or _in_chapter_run(book, d):
        return None
    if _title_page(book, d):
        return d, "a few words in large type and nothing else"
    if _art_page(book, d):
        return d, "a full-page picture with no heading"
    return None


def _divider_like(book: Book, q: int) -> str:
    """What makes page q look like a divider page that may open the section
    after it ('' if nothing): a title page, or a page with ink but no readable
    words (a picture divider OCR cannot read)."""
    if not 1 <= q <= book.n or book.blank_page(q) or q in book.contents_pages or _front_page(book, q):
        return ""
    if _title_page(book, q):
        return "a few words in large type and nothing else"
    p = book.page(q)
    if _empty(book, q) and not p.landscape:
        return "a page with print but no readable words"
    return ""


def _listed_unnumbered(book: Book, title: str) -> bool:
    """The title is a line of the contents list whose page number was not read
    ('PROJECT WORK', '5. Depreciation, Provision and Reserves'): the list
    names the section, only its page is unknown."""
    tk = letters(title)
    if len(tk) < 6:
        return False
    for cp in book.contents_pages:
        own = [e for e in book.entries if e["page"] == cp]
        if own and all(e.get("inside") for e in own):
            continue      # a project's or paper's own list of its parts, bound mid-book
        for r in book.page(cp).rows:
            text = re.sub(r"^\W*\d{1,2}\s*[.)]\s*", "", r.text)
            if re.search(r"\d", text):
                continue          # it carries a page number: the mapping handles it
            # as printed, and without a bullet read as a letter ('Z One Day ...';
            # but 'A Letter to God' keeps its 'A')
            for t in {letters(text), letters(re.sub(r"^\W*[A-Za-z]\s+(?=[A-Za-z]{3})", "", text))}:
                if t == tk or (len(t) >= 12 and abs(len(t) - len(tk)) <= 3 and similar(t, tk, 0.9)):
                    return True
    return False


def _names_contents_group(book: Book, d: int) -> bool:
    """The divider's large type repeats a group heading of the contents list, a
    line there with no page number ('SOLVED SAMPLE PAPERS' over papers 1-10)."""
    if d in book.contents_pages:
        return False
    p = book.page(d)
    big = "".join(letters(r.text) for r in p.rows if book.rel(p, r) >= 1.6)
    if len(big) < 8 or big.startswith(("contents", "index")):
        return False
    for cp in book.contents_pages:
        for r in book.page(cp).rows:
            t = letters(r.text)
            if len(t) >= 8 and not re.search(r"\d", r.text) and t in big:
                return True
    return False


def _repeated_on_next(book: Book, no: int, title: str) -> bool:
    """The heading line comes back at the same place and size on the next page:
    a running header ("Chapter 1: ..." over every Self Assessment Test), not
    an opener."""
    key = letters(title)[:18]
    if len(key) < 8 or no >= book.n:
        return False
    here = [r for r in book.page(no).top() if letters(r.text)[:18] == key]
    if not here:
        return False
    r = here[0]
    return any(letters(t.text)[:18] == key and abs(t.y - r.y) <= 0.03 and t.size and
               0.85 <= r.size / t.size <= 1.18 for t in book.page(no + 1).top())


def _entry_kind_of(e: dict) -> str:
    from .evidence import _entry_kind
    return _entry_kind(e)


TIMED_WHY = ("Only a 'Time allowed / Maximum marks' line marks a new paper here; no paper name was read. "
             "Check that a new paper starts on this page.")


def timed_only(c: Start) -> bool:
    """The page's only paper evidence is a 'Time allowed / Maximum marks' block
    (no paper name, no question-paper cover)."""
    papers = [cl for cl in c.clues if cl.kind == "paper"]
    return bool(papers) and all(cl.note.startswith("time allowed") or "open alike" in cl.note for cl in papers)


def _top_of_page(book: Book, no: int, y: float) -> bool:
    """A heading at y is at the top of its page: no line of text above it
    except a running header / page number in the header band."""
    if y < 0:
        return True
    return not any(len(letters(r.text)) >= 3 and 0.11 <= r.y < y - 0.005 for r in book.page(no).rows)


RE_TITLE_BLOCK = re.compile(
    r"(?:^|\W)(?:19|20)\d{2}\s*[-\u2013/]\s*\d{2,4}(?!\d)"          # a session or year ('2024-25')
    r"|time\s*allowed|max(?:imum|\.)?\s*marks|general\s*instructions"
    r"|^\W*(?:session|class|subject|set|code)\b"
    r"|\(\s*\d{3}\s*\)",                                            # a subject code ('Accountancy (055)')
    re.I)


def _heads_verdict(book: Book, no: int, y: float) -> bool | None:
    """Is an answers heading at y the first thing printed on its page? True:
    above it there is at most a running header (the same words at the top of
    a page next to it), a bare page number or the lines of a paper's title
    block (its subject and code, its session, 'Time allowed ... Maximum
    marks'). False only on positive evidence that the answers began on an
    earlier page: a numbered answer ('30. (c) 60,000') or an answer's option
    above it. None (unsure): a line of figures or of body text above it."""
    if y < 0:
        return True
    near: set[str] = set()
    for q in (no - 2, no - 1, no + 1, no + 2):
        if 1 <= q <= book.n:
            near.update(letters(r.text) for r in book.page(q).top(0.12))
    p = book.page(no)
    verdict: bool | None = True
    for r in p.rows:
        if r.y >= y - 0.005:
            continue
        t = r.text.strip()
        lt, digits = letters(t), sum(ch.isdigit() for ch in t)
        if re.match(r"^\W*\d{1,3}\s*[.)](?!\d)|^\(?[a-dA-D]\)\s", t):
            return False      # a numbered answer ('1.', '20. (a) ...') or an answer's option ('(c) ...')
        if RE_TITLE_BLOCK.search(t):
            continue          # a line of the paper's title block
        if len(lt) < 3 and digits <= 3:
            continue          # a page number, a mark
        if len(lt) >= 3 and lt in near:
            continue          # the running header
        if r.y < 0.07 and book.rel(p, r) < 1.0:
            continue          # small print in the header band: a running header with its page number
        if len(lt) < 3 and digits > 3:
            verdict = None    # a line of figures: perhaps the end of an answer, perhaps a date
            continue
        if len(lt) <= 25 and len(t.split()) <= 4:
            continue          # a short line of a title block ('Subject: Accountancy', 'Class: XI')
        if book.rel(p, r) < 1.15:
            verdict = None    # a line of body text above it
    return verdict


def _heads_page(book: Book, no: int, y: float) -> bool:
    """The answers heading at y surely heads its page (see _heads_verdict)."""
    return _heads_verdict(book, no, y) is True


def _continues(book: Book, no: int) -> bool:
    """The page's first line (past a running header or page number) is a
    numbered question or answer ('26. Match the following:'): the page carries
    on what the page before began."""
    near = {letters(x.text) for q in (no - 1, no + 1) if 1 <= q <= book.n for x in book.page(q).top(0.12)}
    for r in sorted(book.page(no).rows, key=lambda r: r.y):
        t = r.text.strip()
        if len(letters(t)) < 3 and sum(ch.isdigit() for ch in t) <= 3:
            continue          # a page number, a mark
        if r.y < 0.12 and len(letters(t)) >= 3 and letters(t) in near:
            continue          # the running header
        return bool(re.match(r"^\W*\d{1,3}\s*[.)]", t))
    return False


BETWEEN_WHY = ("A title ('{t}') is printed here, between two chapter headings numbered one after the other, so "
               "it is taken as a topic inside the first of them; nothing is split here unless you make it a start.")
MIDPAGE_WHY = ("The answers heading on page {p} may not be the first thing on the page: there is text above it, "
               "so the answers may begin part-way down this page or on an earlier one. Check where they begin.")
CONTINUES_WHY = ("Answers are named for page {p}, but the page begins with a numbered item, so it seems to carry "
                 "on from the page before; nothing is split here unless you make it a start.")
INTRO_WHY = ("Page {d} names the paper that begins on page {o} (its design or analysis page), so the paper is "
             "started on it. Check it begins there and not on page {o}.")


def _introduces(d: "Start", s: "Start") -> bool:
    """d's own title contains the name of the paper s (as the contents list or
    its heading gives it) and says more: a page that introduces that paper."""
    names = {letters(c.title) for c in s.clues if c.source in ("contents", "heading") and c.kind == "paper"}
    mine = {letters(c.title) for c in d.clues if c.source in ("contents", "heading") and c.title}
    return any(len(n) >= 10 and n in m and len(m) >= len(n) + 5 for n in names for m in mine)


def _counted_papers(book: Book) -> set[int]:
    """Pages whose big paper heading carries a number that the paper heading
    before or after it (within 40 pages) counts on from: one of a run of papers."""
    heads: list[tuple[int, int, str]] = []
    for no, cl in book.clues.items():
        for c in cl:
            if c.source == "heading" and c.kind == "paper" and c.number is not None and c.weight >= 0.65:
                heads.append((no, c.number, letters(re.sub(r"\d", "", c.title))[:20]))
                break
    out = set()
    for no, num, fam in heads:
        for no2, num2, fam2 in heads:
            if 0 < abs(no2 - no) <= 40 and num2 - num == (1 if no2 > no else -1) and similar(fam, fam2, 0.8):
                out.add(no)
                break
    return out


def _clipped_alike(a: str, b: str) -> bool:
    """Two letter keys are one title read with its first few letters clipped or
    garbled: at most 6 letters apart in length, and the same from the shorter
    one's 4th letter on ('eyourpreparedness' / 'scaleyourpreparedness'; a
    misread header 'elntacuetugeconomics' / 'dntacuetugeconomics')."""
    short, long_ = sorted((a, b), key=len)
    if len(long_) - len(short) > 6:
        return False
    same = 0
    while same < len(short) and short[-1 - same] == long_[-1 - same]:
        same += 1
    return same >= len(short) - 3


def _opens_with_title(book: Book, no: int) -> bool:
    """The page's first line of print below the header band is a big title
    (twice body size or more, in the top 30%): the page opens a section, even
    when its 'Chapter' word is set under the name (2.12: 'DISSOLUTION OF
    PARTNERSHIP FIRM' over 'Chapter', just after an answer key)."""
    p = book.page(no)
    rows = sorted((r for r in p.rows if len(letters(r.text)) >= 3 and r.y >= 0.11), key=lambda r: r.y)
    return bool(rows) and rows[0].y < 0.3 and book.rel(p, rows[0]) >= 1.6


def _first_line(book: Book, no: int, y: float) -> bool:
    """The line at y is the page's first line of text at body size or larger
    (only a running header in the top 7% may sit above it)."""
    p = book.page(no)
    here = [r for r in p.rows if abs(r.y - y) < 0.003]
    if not here or book.rel(p, here[0]) < 0.95:
        return False
    return not any(len(letters(r.text)) >= 3 and 0.07 <= r.y < y - 0.003 for r in p.rows)


def begun_before(book: Book, c: Start) -> bool:
    """Only the contents list points here, and the title it gives already heads
    pages just before: the page carries it as a running header, so it is inside
    that section (a misprinted page number), not its first page."""
    from .evidence import _title_key, _title_on_page
    if any(cl.source != "contents" for cl in c.clues):
        return False
    tk = next((_title_key(cl.title) for cl in c.clues if _mapped(cl) and cl.title), "")
    if len(tk) < 6:
        return False
    before = [no for no in range(max(1, c.page - 4), c.page) if no not in book.contents_pages]
    return sum(_title_on_page(book, book.page(no), tk) for no in before) >= 2


def inside_listed(book: Book, c: Start, spans: list[tuple[int, int, dict]]) -> bool:
    """The book's own page numbers put this page inside a section, past its
    first page: printed c.k (k >= 2) in a chapter's run of pages (a chapter's
    own 'Revision Test Paper' on page 5.39), or inside a page range the
    contents list prints ('Answers ... R.53 - R.58', whose pages name every
    chapter again). A start the contents list or a bookmark names is not
    judged, nor a paper inside a listed block of papers."""
    if any(cl.source in ("contents", "bookmarks") for cl in c.clues):
        return False
    ck = book.chapter_of(c.page)
    if ck is not None and ck[1] >= 2:
        return True
    for first, last, e in spans:
        if first < c.page <= last:
            return not (c.kind in ("paper", "scheme") and _entry_kind_of(e) in ("paper", "scheme"))
    return False


def choose_starts(book: Book, mode_hint: str | None) -> list[Start]:
    _contents_blocks_later(book)
    snap_to_headings(book)
    # When a contents list maps well, it names the chapters: a start the list
    # does not know needs an unmistakable heading (a paper, a "Chapter 7"), or
    # a clear title backed by a second kind of evidence.
    mapped = sum(1 for e in book.entries if e.get("pdf"))
    governed = mapped >= 5
    def _lead(t: str) -> int | None:
        m = re.match(r"^\W*(\d{1,2}|[IVX]{1,4}|I[O0])\s*[.)]", t or "")
        if not m:
            return None
        g = m.group(1).replace("O", "0")
        if g.isdigit():
            return int(g)
        return {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10,
                "I0": 10}.get(g)

    tops = sorted(((e["pdf"], _lead(e["title"])) for e in book.entries if e.get("pdf") and not e.get("inside")),
                  key=lambda t: t[0])

    kinds_at = {e["pdf"]: _entry_kind_of(e) for e in book.entries if e.get("pdf") and not e.get("inside")}

    def inside_chapter_entry(no: int) -> bool:
        """Inside the page span of a chapter the contents list names."""
        for (a, _), (b, _) in zip(tops, tops[1:]):
            if a < no < b:
                return kinds_at.get(a) in ("", "chapter") and inside_entry(no)
        return False

    def inside_entry(no: int) -> bool:
        """Strictly between two pages the contents list points at, when the list
        leaves no room for a chapter it lost (4. then 7. means 5 and 6 were
        not read)."""
        for (a, na), (b, nb) in zip(tops, tops[1:]):
            if a < no < b:
                return not (na is not None and nb is not None and nb - na > 1)
        return False
    def in_paper_entry(no: int) -> bool:
        """Inside the span of a contents entry for papers ('Practice Papers 3-10')."""
        for a in sorted((a for a, _ in tops if a <= no), reverse=True):
            if kinds_at.get(a) != "scheme":      # a paper's own answers entry
                return kinds_at.get(a) == "paper"
        return False

    cands = [score_page(no, cl) for no, cl in book.clues.items() if cl]
    cands = [c for c in cands if not begun_before(book, c)]
    spans = listed_spans(book)
    held_in = [c for c in cands if inside_listed(book, c, spans)]
    if held_in:
        cands = [c for c in cands if c not in held_in]
        big_ = sorted(c.page for c in held_in if c.families.get("heading", 0) >= 0.45)
        if big_:
            book.notes.append(f"Headings on {len(big_)} pages are inside a chapter by the book's own page numbers, "
                              f"so they are not new sections (pages {', '.join(map(str, big_[:12]))}"
                              f"{' ...' if len(big_) > 12 else ''}).")
    # A page whose only paper sign is its 'Time allowed / Maximum marks' line
    # (one source, however many clues it gave) opens a paper only where papers
    # are expected: inside the contents' papers, or in a paper book. It is
    # then a start to check, never a sure one.
    timed_ok: set[int] = set()
    for c in cands:
        if any(cl.source == "series" for cl in c.clues) and timed_only(c) \
                and (in_paper_entry(c.page) if governed else mode_hint == "sample_paper"):
            timed_ok.add(c.page)
            if c.score < ACCEPT:
                c.score = ACCEPT
                c.doubt = TIMED_WHY
    cands = [c for c in cands if c.score >= 0.3]
    if governed:
        # a list that prints page ranges says where its last chapter ends: past
        # that, the book goes on beyond what the list covers (back sections),
        # and the list has no say there
        ranged = [e for e in book.entries if e.get("pdf") and e.get("end") and e["num"].isdigit()
                  and not e["series"] and e["end"] > int(e["num"])]
        covered = max((e["pdf"] + e["end"] - int(e["num"]) for e in ranged), default=book.n) \
            if len(ranged) >= 2 else book.n
        covered = max(covered, max((e["pdf"] for e in book.entries if e.get("pdf")), default=0))
        kept = []
        for c in cands:
            if "contents" in c.families or c.page > covered + 1:
                kept.append(c)
                continue
            strong = [cl for cl in c.clues if cl.source in ("heading", "series") and cl.weight >= 0.5
                      and cl.kind in ("paper", "scheme", "chapter", "part", "front", "back")]
            weak_answers = [cl for cl in c.clues if cl.kind == "scheme" and cl.weight < 0.6]
            # a clear title backed by another kind of evidence, where the list
            # leaves room for a section it does not name (not inside an entry)
            backed = c.families.get("heading", 0) >= 0.5 and len([f for f, w in c.families.items()
                                                                 if w >= 0.25]) >= 2 \
                                                                         and not inside_entry(c.page)
            # one of a run of look-alike papers ("Practice Papers 3-10" is one
            # contents line for eight papers)
            run_paper = c.kind == "paper" and (("series" in c.families and c.score >= 0.65) or
                                                  c.page in timed_ok)
            if timed_only(c) and inside_chapter_entry(c.page):
                continue      # a chapter's own test ("Time allowed 1 hour") inside a listed chapter
            # a title the list prints without a readable page number ('PROJECT WORK')
            listed = any(cl.source == "heading" and cl.weight >= 0.45 and _listed_unnumbered(book, cl.title)
                         for cl in c.clues)
            if strong or weak_answers or backed or run_paper or listed:
                kept.append(c)
        cands = kept
    # a lone heading inside a chapter's run of running headers is an inner
    # heading; not one of a counting run of big paper headings ("Sample
    # Question Paper 2 ... 3 ... 4" every other page, whose own title line
    # repeats like a running header)
    counted = _counted_papers(book)
    cands = [c for c in cands if not (set(c.families) == {"heading"} and c.score < 0.75
                                      and c.kind not in ("front", "part", "scheme") and c.page not in timed_ok
                                      and c.page not in counted and _inside_run(book, c.page))]
    # "Time allowed" over page after page: short class tests, not papers
    timed = {no for no, cl in book.clues.items() if any(c.note.startswith("time allowed") for c in cl)}
    for c in cands:
        rep_ = [cl for cl in c.clues if cl.note.startswith("time allowed")
                and (c.page - 1 in timed or c.page + 1 in timed)]
        rep_ += [cl for cl in c.clues if cl.source == "heading" and cl.note == "chapter heading"
                and _repeated_on_next(book, c.page, cl.title)]
        if rep_:
            nc = score_page(c.page, [cl for cl in c.clues if cl not in rep_])
            c.score, c.families, c.kind, c.title, c.number, c.clues = (
                nc.score, nc.families, nc.kind, nc.title, nc.number, nc.clues)
    cands = [c for c in cands if c.score >= 0.3]
    # big titles that recur on many pages are in-chapter headings ("HOTS", "Exercises")
    big = Counter()
    tails: dict[str, list[str]] = {}
    for c in cands:
        for cl in c.clues:
            if cl.note == "big title at the top":
                k = letters(cl.title)
                big[k[:20]] += 1
                if len(k) >= 14:
                    tails.setdefault(k[-14:], []).append(k)

    def recurs(title: str) -> bool:
        k = letters(title)
        if big[k[:20]] >= 3:
            return True
        # a scan clips a title's first letters differently each time ('eyour
        # Preparedness', 'Scale Your Preparedness'): the same title, its first
        # few letters lost (2.12, F3). Titles that only END alike are different
        # ones ('Quadratic Functions and Graphs', 'Linear Functions and Graphs';
        # 'MODULE: PERFECT COMPETITION', 'Self Check: Defining Perfect Competition')
        return len(k) >= 14 and sum(1 for o in tails.get(k[-14:], ()) if _clipped_alike(k, o)) >= 3
    for c in cands:
        if any(cl.source == "series" and cl.kind == "paper" for cl in c.clues) or \
                ("series" in c.families and mode_hint == "sample_paper"):
            continue      # a numbered run of look-alike papers, not an in-chapter heading
        drop = [cl for cl in c.clues if cl.note == "big title at the top" and recurs(cl.title)]
        if drop:
            keep = [cl for cl in c.clues if cl not in drop]
            nc = score_page(c.page, keep)
            c.score, c.families, c.kind, c.title, c.number, c.clues = (
                nc.score, nc.families, nc.kind, nc.title, nc.number, nc.clues)

    # an unnamed title (no chapter / paper word, nothing listed or bookmarked)
    # between two chapter headings numbered one after the other ('Chapter-1'
    # on page 1, 'Chapter-2' on page 19) is a topic inside the first chapter
    numbered = sorted((no, cl.number) for no, cls in book.clues.items() for cl in cls
                      if cl.source == "heading" and cl.kind == "chapter" and cl.number is not None
                      and cl.weight >= 0.5)
    if len({n for _, n in numbered}) == len(numbered) >= 3:
        def between_numbered(no: int) -> bool:
            for (a, na), (b, nb) in zip(numbered, numbered[1:]):
                if a < no < b:
                    return nb == na + 1
            return False
        inside = [c for c in cands if not c.kind and set(c.families) <= {"heading", "header"}
                  and between_numbered(c.page)]
        for c in inside:
            # not a start, but offered to him: the rule may be wrong
            book.held.append((c.page, c.title or "Untitled", "chapter", BETWEEN_WHY.format(t=clean_title(c.title, 50))))
        cands = [c for c in cands if c not in inside]

    def strong_heading(s: Start) -> bool:
        return any(cl.source in ("heading", "bookmarks") and cl.weight >= 0.5 and not cl.note.startswith("sunk")
                   for cl in s.clues)

    def listed_here(s: Start) -> bool:
        """A contents entry maps to this page AND its title is printed on it: a
        one-page chapter next to the next one is still two chapters."""
        mapped_ = {cl.title for cl in s.clues if cl.source == "contents" and cl.note.startswith("contents: '")}
        printed = {cl.title for cl in s.clues if cl.source == "contents" and cl.note == TITLE_PRINTED}
        return bool(mapped_ & printed)

    # neighbours compete: two starts one page apart are rarely both real
    accepted: list[Start] = []
    for c in sorted(cands, key=lambda s: -s.score):
        clash = False
        for a in accepted:
            dist = abs(a.page - c.page)
            lo, hi = (a, c) if a.page < c.page else (c, a)
            if dist == 1 and not (strong_heading(a) and strong_heading(c)) and not _divider_pair(book, lo, hi) \
                    and "front" not in (a.kind, c.kind) and not (listed_here(a) and listed_here(c)):
                clash = True
            elif dist == 2 and set(c.families) <= {"header", "folio"} and c.score < ACCEPT + 0.1:
                clash = True
            elif dist == 2 and c.families.get("heading", 0) < 0.45 and c.families.get("contents", 0) < 0.35 \
                    and "bookmarks" not in c.families and c.score < ACCEPT + 0.15 and (strong_heading(a) or a.score >= 0.7) \
                    and not any(cl.source == "heading" and cl.kind == "scheme" for cl in c.clues):
                clash = True      # the running header starts two pages after a clear opener
                # (a two-page paper's answers heading is not a running header)
            if clash:
                # the clash winner takes over the loser's title / kind if it has none
                if not a.title and c.title:
                    a.title = c.title
                break
        if not clash:
            accepted.append(c)
    accepted.sort(key=lambda s: s.page)

    # a divider accepted as its own start opens the chapter / paper after it
    merged: list[Start] = []
    for s in accepted:
        if merged:
            # a question-paper design page between a Part divider and its first
            # paper was accepted as front matter: the divider still opens the paper
            di = len(merged) - 1
            if merged[di].kind == "front" and di >= 1 and s.page - merged[di - 1].page <= 2 \
                    and _says_part(book, merged[di - 1].page):
                di -= 1
            d = merged[di]
            between = [q for q in range(d.page + 1, s.page) if not _empty(book, q)]
            if (s.page - d.page <= 2 and (not between or (_says_part(book, d.page) and _front_page(book, between[0])))
                    and (d.kind in ("part", "unit", "", "chapter") or (d.kind == "paper" == s.kind and _says_part(book, d.page)))
                    and s.kind not in ("front", "scheme")
                    and not _in_chapter_run(book, d.page) and _text_rows(book, d.page) <= 25
                    and d.page not in book.contents_pages
                    # a syllabus 'Unit 4: ...' before the book's contents list
                    # opens nothing after the list (2.11)
                    and not (book.contents_pages and d.page < min(book.contents_pages) < s.page)):
                merged[di:] = [Start(d.page, max(d.score, s.score), {**d.families, **s.families}, s.kind,
                                     s.title, s.number, d.clues + s.clues, opener=s.opener or s.page)]
                continue
            d = merged[-1]
            if s.page - d.page == 1 and s.kind == "paper" and d.kind in ("", "chapter") \
                    and _introduces(d, s):
                # 'Design / Analysis of CBSE Sample Paper 2020' the page before
                # 'CBSE Sample Paper 2020': the paper's own intro page opens it
                merged[-1] = Start(d.page, max(d.score, s.score), {**d.families, **s.families}, s.kind, s.title,
                                   s.number, d.clues + s.clues, marks=d.marks | s.marks, opener=s.page,
                                   doubt=INTRO_WHY.format(d=d.page, o=s.page))
                continue
            chapterish = ("chapter", "", "unit", "numtitle")
            if s.page - d.page == 1 and d.kind in chapterish and s.kind in chapterish \
                    and "contents" not in d.families:
                # a one-page chapter is implausible: an opener picture page
                # followed by the chapter's first text page
                keep_s = "contents" in s.families or s.score > d.score
                merged[-1] = Start(d.page, max(d.score, s.score), {**d.families, **s.families},
                                   s.kind if keep_s else d.kind, s.title if keep_s else d.title,
                                   s.number if s.number is not None else d.number, d.clues + s.clues,
                                   opener=s.opener or s.page)
                continue
        merged.append(s)
    accepted = merged

    # before the first chapter the contents list names, a page the list does
    # not know is front matter (a syllabus page that says "Part B ...")
    front_lists = [c for c in book.contents_pages if c <= book.front_span]
    if front_lists and (governed or _all_placed(book)):
        first = max(front_lists)
        accepted = [s for s in accepted if not (s.page <= first
                                                 and "contents" not in s.families
                                                 and s.kind not in ("paper", "scheme")
                                                 and not _opens_own_run(book, s))]

    # walk the book in order: what a clue means depends on where we are
    out: list[Start] = []
    current = ""          # kind of the section we are inside
    content_started = False
    for s in accepted:
        kind = s.kind
        mapped_here = any(cl.source in ("contents", "bookmarks") for cl in s.clues)
        heads = [cl for cl in s.clues if cl.source == "heading" and cl.kind in ("paper", "chapter", "scheme")]
        if current == "scheme" and kind in ("paper", "chapter", "") and not mapped_here and heads \
                and (not (any(_top_of_page(book, s.page, cl.y) for cl in heads) or _opens_with_title(book, s.page))
                     or (kind == "paper" and all(cl.weight < 0.6 for cl in heads)
                         and not any(cl.source == "series" for cl in s.clues))):
            # inside an answers block, a paper's name printed part-way down a page,
            # or at body size with no 'Time allowed' under it, heads that paper's
            # answers: the block runs on
            continue
        if kind == "scheme" and not content_started and not mapped_here:
            continue      # a "Marking Scheme" before any paper or chapter: front matter (project marks)
        if kind == "scheme" and not any(cl.kind == "scheme" and cl.weight >= 0.6 for cl in s.clues) \
                and current not in ("paper", "scheme"):
            kind = "scheme?"
        if kind == "scheme?":
            if current == "paper" and s.score >= 0.4:
                kind = "scheme"
            else:
                # an "Answers" block inside a chapter belongs to the chapter
                rest = [cl for cl in s.clues if cl.kind not in ("scheme",)]
                if not rest:
                    continue
                kind = ""
                s.score = score_page(s.page, rest).score
        if kind == "scheme" and all(letters(cl.title).startswith("hint") and not _top_of_page(book, s.page, cl.y)
                                    for cl in s.clues if cl.kind in ("scheme", "scheme?") and cl.title):
            continue      # a short HINTS block begun part-way down a page stays with its paper
        scheme_heads = [cl for cl in s.clues if cl.source == "heading" and cl.kind in ("scheme", "scheme?")]
        if kind == "scheme" and not any(cl.source == "bookmarks" for cl in s.clues):
            listed = any(_mapped(cl) for cl in s.clues)
            verdicts = {_heads_verdict(book, s.page, cl.y) for cl in scheme_heads}
            if scheme_heads and True not in verdicts:
                if None not in verdicts and not listed:
                    # a numbered answer above the heading: the answers began
                    # on an earlier page and stay with the paper
                    continue
                # text above it, or the contents list names it here: a start to check
                s.doubt = MIDPAGE_WHY.format(p=s.page)
            elif not scheme_heads and _continues(book, s.page):
                # the page carries on numbered items: not a start, but offered
                book.held.append((s.page, s.title or "Answers", "scheme", CONTINUES_WHY.format(p=s.page)))
                continue
        # an "Answers" heading set as the page's first line, after a paper: the
        # paper's answers begin on their own page (however small the type)
        top_answers = kind == "scheme" and current == "paper" and any(
            cl.source == "heading" and cl.kind == "scheme" and 0 <= cl.y < 0.2 and _first_line(book, s.page, cl.y)
            for cl in s.clues)
        if s.score < ACCEPT and not (kind == "scheme" and (s.score >= 0.4 or top_answers)):
            continue
        def named_before(o: Start) -> bool:
            return o.kind == "chapter" and _same_title(s.title, o.title) \
                and (s.number is None or o.number is None or s.number == o.number)
        timed_here = any(cl.note.startswith("time allowed") for cl in book.clues.get(s.page, []))
        in_answers = current == "scheme" or bool(out and re.match(r"(?:answers?|solutions?|markingscheme)",
                                                                   letters(out[-1].title)))
        if kind in ("chapter", "") and out and not mapped_here and s.page - out[-1].page >= 2 \
                and ((in_answers and any(named_before(o) for o in out))
                     or (timed_here and named_before(out[-1]))):
            # a chapter's name again: inside an answers block (the answers of
            # that chapter), or over a timed test of the chapter we are in
            continue
        if kind == "front":
            # front matter before the first chapter becomes the front-matter
            # section; a syllabus / contents bound in later stays inside the
            # section before it (his rule: it is never a start)
            continue
        if kind == "part" and current == "paper" and not mapped_here and _text_rows(book, s.page) > 12:
            continue      # 'PART-B' over the next questions of the paper we are in: a part of that paper
        if kind == "part":
            # a Part page that opens no chapter after it carries its own content;
            # a divider mid-book is never front matter
            kind = "chapter"
        if kind == "unit":
            kind = "chapter"
        if kind == "" and current in ("paper", "scheme") and mode_hint == "sample_paper":
            # inside a run of papers a start that nothing names is most likely the next paper
            if not any(cl.kind for cl in s.clues):
                kind = "paper"
        s.kind = kind or "chapter"
        out.append(s)
        current = s.kind
        if s.kind not in ("front",):
            content_started = True
    for i, s in enumerate(out):
        if s.kind in ("chapter", "paper", "back"):
            floor = out[i - 1].page if i else 0
            d = _divider_before(book, s.page, floor)
            if d is not None:
                s.opener = s.opener or s.page
                s.page = d
                continue
            plain = _plain_divider(book, s.page, floor) if s.opener in (None, s.page) else None
            if plain is not None:
                d, what = plain
                s.opener = s.opener or s.page
                s.doubt = DIVIDER_WHY.format(d=d, o=s.opener, what=what)
                s.page = d
    return out


ANSWERS_WHY = ("An answers heading is set at the top of this page, straight after a paper, so the paper's answers "
               "are taken to begin here; no contents entry or bookmark confirms it. Check it.")
ANSWERS_PROMINENT = 1.15   # at least this much larger than the body text: a heading, not a line of the paper
RE_ANSWERS_HEAD = re.compile(r"^(?:detailed|hintsand|fully)?(?:answers?|solutions?|markingscheme|hints?|"
                             r"explanations?|answerkey|valuepoints)")


def _paper_book(starts: list[Start], mode_hint: str | None) -> bool:
    if mode_hint == "sample_paper":
        return True
    if mode_hint is not None:
        return False
    papers = sum(1 for s in starts if s.kind in ("paper", "scheme"))
    return papers >= 2 and papers > len(starts) - papers


def answers_heads(book: Book, starts: list[Start], mode_hint: str | None) -> list[tuple[int, Clue, bool, bool]]:
    """Pages of a sample-paper book where a paper's answers / solutions /
    marking scheme begin under their own heading at the TOP of a page that no
    start covers: (page, heading clue, prominent). Only after a paper (the
    start before it is a paper), and only the first such page after each
    paper; an 'Answers' block inside a chapter belongs to the chapter, and a
    block that begins part-way down a page stays with its paper."""
    if not starts or not _paper_book(starts, mode_hint):
        return []
    pages = sorted(s.page for s in starts)
    by_page = {s.page: s for s in starts}
    out: list[tuple[int, Clue, bool]] = []
    taken: set[int] = set()       # the paper each answers page belongs to
    for q in sorted(book.clues):
        if q in by_page or q in book.contents_pages or _front_page(book, q):
            continue
        before = [p for p in pages if p < q]
        if not before or by_page[before[-1]].kind != "paper" or before[-1] in taken:
            continue
        p = book.page(q)
        for c in book.clues[q]:
            if c.source != "heading" or c.kind != "scheme" or not 0 <= c.y < 0.25 \
                    or not _top_of_page(book, q, c.y):
                continue
            heads = _heads_verdict(book, q, c.y)
            if heads is False:
                continue      # a numbered answer above it: the answers began on an earlier page
            row = next((r for r in p.rows if abs(r.y - c.y) < 0.003), None)
            if row is None or len(letters(row.text)) > 40 or not RE_ANSWERS_HEAD.match(letters(row.text)):
                continue      # the heading's own words, not a question ending '... your answer'
            prominent = book.rel(p, row) >= ANSWERS_PROMINENT or c.weight >= 0.45
            out.append((q, c, prominent, heads is True))
            taken.add(before[-1])
            break
    return out


def answers_starts(book: Book, starts: list[Start], mode_hint: str | None) -> list[Start]:
    """Starts for the answers sections answers_heads finds with a prominent
    heading (CHECK unless a second, independent signal confirms them)."""
    add = []
    for q, c, prominent, heads in answers_heads(book, starts, mode_hint):
        if not prominent or not heads:
            continue      # small type, or text above it: offered as a suggestion only
        st = score_page(q, list(book.clues[q]))
        st.kind, st.title = "scheme", c.title or "Answers"
        if not second_signal(st):
            st.doubt = ANSWERS_WHY
        add.append(st)
    if not add:
        return starts
    return sorted(starts + add, key=lambda s: s.page)


def _named(s: Start) -> bool:
    """Something names the section: a bookmark, a contents entry, or a heading
    that says chapter / paper / answers / appendix."""
    return any(c.source in ("bookmarks", "contents") or
               (c.source in ("heading", "series") and c.kind in ("chapter", "paper", "scheme", "back")
                and c.weight >= 0.45) for c in s.clues)


def settle_starts(book: Book, starts: list[Start]) -> list[Start]:
    """Two rules no clue can override.
    A blank page (no ink beyond a page number) is never a start: a start that
    lands on one moves to the next page with ink; blank pages only (up to the
    next start) stay with the section before.
    The last page of the book (a back cover) is a start only when something
    names it."""
    out: list[Start] = []
    for i, s in enumerate(starts):
        nxt = starts[i + 1].page if i + 1 < len(starts) else book.n + 1
        q = s.page
        while q < nxt and book.blank_page(q):
            q += 1
        if q >= nxt:
            continue
        if q != s.page:
            s.page = q
            if not any(c.source == "heading" for c in book.clues.get(q, [])) and not s.doubt:
                s.doubt = ("The signs pointed at the blank page before this one; the section is started "
                           "on the first printed page after it.")
        if s.page == book.n and s.page > 1 and not _named(s):
            continue
        if out and out[-1].page == s.page:
            continue
        out.append(s)
    return out


def second_signal(s: Start) -> bool:
    """Evidence that does not come from reading the page's own heading: a
    trusted bookmark, a contents entry whose printed page number maps here,
    or printed page numbering that restarts here (c.1, A-1)."""
    for c in s.clues:
        if c.source == "bookmarks":
            return True
        if c.source == "contents" and c.weight >= 0.35 and c.note.startswith("contents: '"):
            return True
        if c.source == "folio" and c.weight >= 0.3:
            return True
    return False


SCANNED_WHY = ("This is a scanned page: its heading was read by text recognition, and no contents entry, "
               "bookmark or page numbering confirms that a new section starts here.")


def certainty(s: Start, book: Book | None = None, others: set[int] | None = None) -> tuple[Certainty, str]:
    cert, why = _certainty(s)
    # Honesty rule: on a scanned (picture-only) page, a start is SURE only when
    # a second, independent signal confirms it; OCR of one heading is not enough
    if cert == Certainty.SURE and book is not None and s.page > 1 and _scanned(book, s.page) \
            and not second_signal(s) and (s.opener or s.page) not in book.run_pages:
        return Certainty.CHECK, SCANNED_WHY
    if cert == Certainty.SURE and book is not None:
        return strict(s, book, others or set())
    return cert, why


# The safety-first rule (Dec 2026): a SURE start is never shown to him, so a
# wrong one silently makes a wrong file. A start is SURE only when two
# independent kinds of evidence agree on that exact page, and no page next to
# it carries a competing sign that the same section begins there instead.
SIGNAL_TEXT = {"bookmark": "the book's own bookmark",
               "contents": "the contents list (through the printed page numbers)",
               "page": "a heading printed on the page",
               "run": "the numbering of a run of look-alike headings"}


def _prints_start(c: Clue) -> bool:
    """A clue read from the page's own print that says a section opens here."""
    if c.source == "heading":
        return c.kind != "front" and c.weight >= (0.3 if c.kind else 0.4)
    if c.source == "series":
        return c.weight >= 0.45
    return c.source == "contents" and c.note in (TITLE_PRINTED,
                                                 "contents entry placed by its heading")


def _mapped(c: Clue) -> bool:
    """A contents entry whose printed page number maps to this page."""
    return c.source == "contents" and c.weight >= 0.35 and c.note.startswith("contents: '")


def page_signals(book: Book, s: Start, page: int) -> set[str]:
    """The independent kinds of evidence that a section begins on `page`:
    the book's bookmark, a contents entry mapped through printed page numbers,
    and the page's own heading. A change of running header or a page number
    that restarts is not one of them. A blank page cannot be a start, so a
    bookmark or contents number that lands on the blank page just before means
    this page."""
    sig: set[str] = set()
    look = [page]
    q = page - 1
    while q >= 1 and len(look) < 3 and book.blank_page(q):
        look.append(q)
        q -= 1
    for q in look:
        if q in s.marks:
            sig.add("bookmark")
        if any(_mapped(c) for c in book.clues.get(q, [])):
            sig.add("contents")
    named = [letters(c.title) for c in s.clues if c.source in ("contents", "bookmarks") and c.title]

    def says_start(c: Clue) -> bool:
        if not _prints_start(c):
            return False
        if c.note.startswith("sunk"):
            # a sunk title counts only where it is the name the contents list
            # or the bookmark gives this section
            t = letters(c.title)
            return any(n and (t == n or (min(len(t), len(n)) >= 8 and (t in n or n in t)) or similar(t, n, 0.85))
                       for n in named)
        return True
    if any(says_start(c) for c in book.clues.get(page, [])):
        sig.add("page")
        if page in book.run_pages:
            sig.add("run")
    return sig


# PARKED (round 6, needs his decision): a clean numbered run of look-alike
# headings as a second sign. On the 37-book key it made 29 more starts SURE,
# all right, and would bring two of the key books under the Needs-you limit; but it
# changes the approved rule that what a page's own heading says (on one page
# or many) is one source, so it stays off until he says yes.
RUN_IS_SECOND_SIGNAL = False

RE_RUN_HEAD = re.compile(r"^\W*([A-Za-z][A-Za-z .&'/-]{2,40}?)\W{0,4}(\d{1,2}|[IVX]{1,4})(?![\dA-Za-z])")


def counted_runs(book: Book) -> set[int]:
    """Pages whose heading is one of a numbered run of look-alike headings
    ('Sample Paper 4' between 'Sample Paper 3' and 'Sample Paper 5', 'Chapter-7'
    between 'Chapter-6' and 'Chapter-8'), each set at the top of its page: the
    book's own numbering confirms the heading, a second sign besides the
    heading itself. Only where the run counts on cleanly: the number heads no
    other page of the run, the run has three or more members, and the members
    on either side carry the numbers just before and just after."""
    fams: dict[tuple[str, str], list[tuple[int, int]]] = {}
    for no, cl in book.clues.items():
        for c in cl:
            if c.source != "heading" or c.kind not in ("chapter", "paper", "scheme") or c.number is None \
                    or c.weight < 0.5 or c.y < 0 or not _top_of_page(book, no, c.y):
                continue
            m = RE_RUN_HEAD.match(c.title or "")
            if not m or len(letters(m.group(1))) < 4:
                continue
            fams.setdefault((c.kind, letters(m.group(1))), []).append((no, c.number))
            break
    out: set[int] = set()
    for members in fams.values():
        if len(members) < 3:
            continue
        members.sort()
        nums = [n for _, n in members]
        for i, (no, n) in enumerate(members):
            if nums.count(n) > 1:
                continue
            prev_ok = i == 0 or nums[i - 1] == n - 1
            next_ok = i == len(members) - 1 or nums[i + 1] == n + 1
            if prev_ok and next_ok:
                out.add(no)
    return out


def _same_section(c: Clue, s: Start) -> bool:
    if c.number is not None and s.number is not None:
        return c.number == s.number
    return bool(c.title and s.title and (_alike(c.title, s.title) or _same_title(c.title, s.title)))


def competitor(book: Book, s: Start, others: set[int]) -> tuple[int, str] | None:
    """A page next to the start (one before or after; two before across a
    blank page) that carries its own sign that this section begins there: the
    off-by-one that a divider, a unit page or a blank page next to an opener
    causes. Pages that are starts themselves do not compete."""
    near = [(s.page - 1, "before"), (s.page + 1, "after")]
    if s.page - 2 >= 1 and book.blank_page(s.page - 1):
        near.append((s.page - 2, "before"))
    for q, side in near:
        if not 1 <= q <= book.n or q in others or q in book.contents_pages or book.blank_page(q):
            continue
        if q in s.marks:
            return q, "the book's bookmark points there"
        for c in book.clues.get(q, []):
            if c.source == "contents" and (_mapped(c) or c.note == TITLE_PRINTED):
                return q, "the contents list points there"
            if c.source in ("heading", "series") and c.weight >= 0.45 and c.kind in ("chapter", "paper", "scheme", "back") \
                    and _same_section(c, s):
                return q, "it carries a heading for this same section"
            if c.source == "heading" and not c.kind and c.weight >= 0.4 and _same_section(c, s):
                return q, "its title is this section's title"
            if side == "before" and c.source == "heading" and c.kind in ("part", "unit") and c.weight >= 0.35:
                return q, "it looks like a Part or Unit page, which would open this section"
    return None


def strict(s: Start, book: Book, others: set[int]) -> tuple[Certainty, str]:
    if s.opener is not None and s.opener != s.page:
        # moved back to a divider the plan recognised (Part / Unit page, a
        # section's own title page): the evidence is on the opener after it
        if _empty(book, s.page):
            return Certainty.CHECK, (f"The section is started on page {s.page}, a page with no readable words, "
                                     f"before its heading on page {s.opener}. Check it begins there and not on "
                                     f"page {s.opener}.")
        sig = page_signals(book, s, s.opener) | ({"bookmark"} if s.page in s.marks else set())
        where = s.opener
    else:
        sig = page_signals(book, s, s.page)
        where = s.page
    if len(sig) < 2:
        if sig:
            only = SIGNAL_TEXT[next(iter(sig))]
            return Certainty.CHECK, (f"Only {only} points to page {where}; no second sign (a contents entry, "
                                     "a bookmark or a heading on the page) confirms it.")
        return Certainty.CHECK, "Some signs of a new section here, but no heading, contents entry or bookmark confirms it."
    if "page" not in sig:
        # a bookmark and a contents entry agree, but the page itself prints no
        # heading that opens a section
        return Certainty.CHECK, (f"The bookmark and the contents list point to page {where}, but no heading on the "
                                 "page confirms a new section there.")
    names = [c.title for c in s.clues if c.source in ("contents", "bookmarks") and c.title]
    heads = [c for c in book.clues.get(where, []) if c.source == "heading" and _prints_start(c) and c.title]
    keys = [re.sub(r"^\d+", "", letters(n)) for n in names]
    name_printed = any(c.source == "contents" and c.note in (TITLE_PRINTED,
                                                             "contents entry placed by its heading")
                       for c in book.clues.get(where, [])) \
        or any(len(k) >= 6 and k in letters(c.title) for k in keys for c in heads)
    if names and heads and not name_printed and all(RE_INNER.search(dense(c.title)) for c in heads) \
            and not any(RE_INNER.search(dense(n)) for n in names):
        # the page's heading names a part inside a chapter ('NCERT Textual
        # Questions with Answers') while the bookmark names a chapter
        return Certainty.CHECK, (f"Page {where} is named '{clean_title(names[0], 40)}', but its own heading "
                                 f"('{clean_title(heads[0].title, 40)}') names a part inside a chapter. Check "
                                 "that the section begins here.")
    if s.opener is None or s.opener == s.page:
        rival = competitor(book, s, others)
        if rival is not None:
            q, what = rival
            return Certainty.CHECK, (f"Page {q} {'before' if q < s.page else 'after'} it may be where this section "
                                     f"really begins: {what}. Check which page is its first.")
        # a divider page straight before (across a blank page) opens the
        # section by his rule; one the plan could not confirm leaves the start
        # possibly a page late: never SURE
        q = s.page - 1
        if q >= 1 and book.blank_page(q):
            q -= 1
        what = _divider_like(book, q) if q >= 1 and q not in others else ""
        if what:
            return Certainty.CHECK, (f"Page {q} before it may be this section's divider page ({what}), which "
                                     f"would make page {q} its first. Check which page is its first.")
    short = short_run(book, s.page, others)
    if short:
        return Certainty.CHECK, short
    return Certainty.SURE, ""


SHORT = 2          # a section this many pages or fewer is suspect, and so is the one after it
SHORT_RUN = 4      # three sections in a row this short are likely the parts of one


def short_run(book: Book, page: int, others: set[int]) -> str:
    """Very short sections are where a Unit / Part page, or the parts of one
    section (a page of concept maps per chapter), were taken for starts. A
    start is doubtful when its own section or the one before it is a page or
    two long, or when it is one of three short sections in a row."""
    pages = sorted(others | {page})
    i = pages.index(page)
    ends = pages[1:] + [book.n + 1]
    lens = [b - a for a, b in zip(pages, ends)]
    own = lens[i]
    prev = lens[i - 1] if i else None
    if own <= SHORT:
        return (f"This section is only {own} page{'s' if own > 1 else ''} long; a divider or part of a section "
                "may have been taken for a start. Check it is a section of its own.")
    if prev is not None and prev <= SHORT:
        return (f"The section before it (page {pages[i - 1]}) is only {prev} page{'s' if prev > 1 else ''} long, "
                "so one of the two may not be a start of its own (a Unit or Part page before its first chapter). "
                "Check where this section begins.")
    for a in range(max(0, i - 2), min(i, len(lens) - 3) + 1):
        if all(x <= SHORT_RUN for x in lens[a:a + 3]):
            return ("It is one of several very short sections in a row; they may be the parts of one section "
                    "rather than sections of their own. Check it.")
    return ""


def _scanned(book: Book, no: int) -> bool:
    """The start's heading was read by OCR: the start page has no text layer,
    or (a divider with no words) the opener after it has none."""
    q = no
    while q < min(book.n, no + 2) and _empty(book, q):
        q += 1
    return book.page(q).src != "text"


def _certainty(s: Start) -> tuple[Certainty, str]:
    fams = {f: w for f, w in s.families.items() if w >= 0.25}
    if s.doubt:
        return Certainty.CHECK, s.doubt
    if "bookmarks" in fams:
        return Certainty.SURE, ""
    # a chapter / paper name, or chapter-opening words (objectives, overview)
    named = any(c.source == "heading" and c.kind and c.weight >= 0.3 for c in s.clues)
    if s.page > 1 and not named and set(fams) <= {"heading", "header"}:
        # an unnamed large title plus a change of page header is also what a
        # topic banner inside a chapter looks like
        return Certainty.CHECK, ("A large title and a change in the page headers suggest a new section here, "
                                 "but no chapter or paper name, number or contents entry confirms it.")
    if max(fams.values(), default=0) >= SURE_ONE and fams.get("heading", 0) >= 0.5:
        return Certainty.SURE, ""
    if len(fams) >= 2 and s.score >= SURE_TWO:
        return Certainty.SURE, ""
    if fams.get("contents", 0) >= 0.5 and s.score >= SURE_ONE:
        return Certainty.SURE, ""
    # say what is doubtful, in plain words
    if set(fams) == {"contents"}:
        return Certainty.CHECK, "Only the contents list points here; the page shows no heading."
    if set(fams) == {"heading"}:
        return Certainty.CHECK, "A heading suggests a new section here, but nothing else confirms it."
    if set(fams) <= {"header", "folio"}:
        return Certainty.CHECK, "The page headers change here, but there is no clear heading."
    return Certainty.CHECK, "Some signs of a new section here, but they are weak."


KIND_MAP = {
    "chapter": SectionKind.CHAPTER,
    "paper": SectionKind.SAMPLE_PAPER,
    "scheme": SectionKind.MARKING_SCHEME,
    "part": SectionKind.FRONT_MATTER,
    "front": SectionKind.FRONT_MATTER,
    "back": SectionKind.APPENDIX,
}


def build_sections(book: Book, starts: list[Start], mode_hint: str | None) -> tuple[list[Section], BookMode]:
    n = book.n
    sections: list[Section] = []
    if not starts:
        sections.append(Section(1, n, SectionKind.CHAPTER, "Whole book", certainty=Certainty.CHECK,
                                why="No chapter or paper starts were found; the book is kept whole.",
                                source="none"))
        return sections, BookMode.TEXTBOOK
    if starts[0].page > 1:
        sections.append(Section(1, starts[0].page - 1, SectionKind.FRONT_MATTER, "Front matter",
                                source="layout"))
    others = {x.page for x in starts}
    book.run_pages = counted_runs(book) if RUN_IS_SECOND_SIGNAL else set()
    for i, s in enumerate(starts):
        end = starts[i + 1].page - 1 if i + 1 < len(starts) else n
        cert, why = certainty(s, book, others)
        kind = KIND_MAP.get(s.kind, SectionKind.CHAPTER)
        if (cert == Certainty.CHECK and not why == SCANNED_WHY and kind == SectionKind.MARKING_SCHEME and i > 0
                and starts[i - 1].kind == "paper"
                and any(c.source == "heading" and c.kind == "scheme" and c.weight >= 0.5 for c in s.clues)):
            # an Answers heading at the top of a page straight after its paper
            cert, why = certainty(replace(s, families={"heading": 0.9}), book, others)
        title = s.title or {"paper": "Paper", "scheme": "Marking scheme", "part": "Part",
                            "front": "Contents / syllabus"}.get(s.kind, "Chapter")
        num = ""
        if s.number is not None and kind in (SectionKind.CHAPTER, SectionKind.SAMPLE_PAPER,
                                             SectionKind.MARKING_SCHEME):
            num = str(s.number)
        src = "+".join(sorted(f for f, w in s.families.items() if w >= 0.25)) or "heading"
        sections.append(Section(s.page, end, kind, clean_title(title, 80), num, cert, why, src))
    papers = sum(1 for s in sections if s.kind in (SectionKind.SAMPLE_PAPER, SectionKind.MARKING_SCHEME))
    chapters = sum(1 for s in sections if s.kind == SectionKind.CHAPTER)
    mode = BookMode.SAMPLE_PAPERS if papers > chapters else BookMode.TEXTBOOK
    pair(sections)
    return sections, mode


def _paper_no(s: Section) -> int | None:
    if s.number:
        try:
            return int(s.number)
        except ValueError:
            return None
    return number_in(dense(s.title))


def _family(title: str) -> str:
    """'Solutions of Sample Question Paper - 2' -> 'samplequestionpaper'."""
    t = letters(title)
    t = re.sub(r"^(markingscheme|detailed|solutions?|answers?|hints?|explanations?|valuepoints)+"
               r"(of|to|for)?(the)?", "", t)
    return t


def pair(sections: list[Section]) -> None:
    """Pair each marking scheme with its paper: the same number (and the most
    alike title, so 'Solutions of Sample Paper 2' finds 'Sample Paper 2', not
    'Self Assessment Paper 2'), else the paper just before it."""
    import difflib

    papers = [i for i, s in enumerate(sections) if s.kind == SectionKind.SAMPLE_PAPER]
    for i, s in enumerate(sections):
        if s.kind != SectionKind.MARKING_SCHEME:
            continue
        num = number_in(dense(s.title))     # the scheme's OWN title must name the paper
        partner = None
        if num is not None:
            same = [j for j in papers if j < i and _paper_no(sections[j]) == num
                    and sections[j].paired_with is None]
            if same:
                fam = _family(s.title)
                partner = max(same, key=lambda j: (difflib.SequenceMatcher(None, fam, _family(sections[j].title))
                                                   .ratio(), j))
        if partner is None:
            before = [j for j in papers if j < i]
            if before and before[-1] == i - 1 and sections[before[-1]].paired_with is None:
                partner = before[-1]
        if partner is not None:
            s.paired_with = partner
            sections[partner].paired_with = i


FRONT_SHORT = 6       # pages: a bookmarked piece before the first chapter at most this long is front matter
RE_BACK_JUNK = re.compile(r"(?i)(?<![a-z])(?:back|cover|blank)(?![a-z])|^\W*page\W*\d+\W*$|^\W*\d+\W*$")


def _front_and_back_entries(book: Book, leaves: list[dict], kinds: list[tuple]) -> list[tuple]:
    """2.11, F4 of the sweep: an outline's short pieces before its first chapter
    ('IFC-1', 'Statement', 'Other Books By', 'HEOA-1', 'Instructor Resources') became
    chapter files. Before the first entry that is a chapter (its title or its
    page's heading says chapter / unit / part / paper, its title is numbered, or it
    runs 10+ pages), an entry nothing classifies, of at most FRONT_SHORT pages, is
    front matter. At the end, an entry on the last two pages named only 'Page 1',
    '... back', 'Cover' (the back cover, an advert) is no section: it stays with
    the one before. Where no entry is surely a chapter, the front is left as it was."""
    n = len(leaves)
    ends = [leaves[i + 1]["page"] if i + 1 < n else book.n + 1 for i in range(n)]
    real = ("chapter", "paper", "scheme", "unit", "part")
    first = 0          # no entry is surely a chapter: nothing is moved to the front matter
    for i, (e, (kind, _)) in enumerate(zip(leaves, kinds)):
        heads = any(c.source == "heading" and c.kind in real and c.weight >= 0.5
                    for c in book.clues.get(e["page"], []))
        numbered = bool(re.match(r"^\W{0,2}(?:(?:chapter|chap|ch|unit|lesson|part|u|c)\W{0,3})?\d{1,2}(?:\.\d{1,2})*\W",
                                 e["title"], re.I))
        holds = i + 1 < n and leaves[i + 1]["level"] > e["level"]     # a Unit over its chapters ('U-1:', 'C-1:')
        if kind in real or heads or numbered or holds or ends[i] - e["page"] >= 10:
            first = i
            break
    out = list(kinds)
    for i in range(first):
        if out[i][0] == "" and ends[i] - leaves[i]["page"] <= FRONT_SHORT:
            out[i] = ("front", out[i][1])
    for i in range(n - 1, first, -1):
        e = leaves[i]
        if e["page"] < book.n - 1 or not RE_BACK_JUNK.search(e["title"]) or out[i][0] in real[1:] \
                or any(c.source == "heading" and c.kind in real for c in book.clues.get(e["page"], [])):
            break
        out[i] = ("drop", out[i][1])
    return out


def bookmark_starts(book: Book, leaves: list[dict], mode_hint: str | None) -> list[Start]:
    """Starts straight from a trusted outline; front-matter entries merge."""
    from .evidence import classify
    kinds = []
    for e in leaves:
        d = dense(e["title"])
        hit = classify(d, e["title"], 1.3)
        kind = hit[0].rstrip("?") if hit else ""
        if re.match(r"^.{0,3}(cover|titlecover|title|copyright|halftitle|frontmatter)", d) or RE_FRONT.match(d):
            kind = "front"
        kinds.append((kind, hit[1] if hit else None))
    kinds = _front_and_back_entries(book, leaves, kinds)
    papers = sum(1 for k, _ in kinds if k in ("paper", "scheme"))
    others = sum(1 for k, _ in kinds if k in ("chapter", "unit", "part", ""))
    paper_book = mode_hint == "sample_paper" or (mode_hint is None and papers > others)
    out: list[Start] = []
    levels: list[int] = []
    divider: list[bool] = []
    content = False
    textual = sum(1 for no in range(1, book.n + 1) if not _empty(book, no)) >= 0.6 * book.n
    for e, (kind, num) in zip(leaves, kinds):
        if kind == "drop":
            continue
        if kind == "front" and (not content or (out and out[-1].kind == "front")):
            continue
        is_part = kind in ("part", "unit") or bool(re.match(r"^.{0,3}(?:part|unit|section)\W*[a-z0-9]{1,4}\W*$",
                                                           dense(e["title"])))
        if e.get("group") and not ((is_part or _text_rows(book, e["page"]) <= 12)
                                   and not _in_chapter_run(book, e["page"])):
            continue     # a group bookmark a page before its first child, on no divider page
        if kind in ("", "unit", "part"):
            kind = "chapter"     # Mind Maps, revision notes: his own files, as chapters
        if out and out[-1].page == e["page"]:
            continue
        clues = [Clue("bookmarks", 0.9, kind, e["title"], num, "bookmark")]
        clues += [c for c in book.clues.get(e["page"], []) if c.source == "heading"]
        st = score_page(e["page"], clues)
        st.kind, st.title = kind, e["title"]
        st.marks = {e["page"]}
        # a divider page (PART-A, "Practice Papers 1-3") bookmarked as a group
        # above the opener of its first chapter / paper, a page or two later:
        # one start, at the divider, named after the opener
        if out and divider[-1] and levels[-1] < e["level"] and 1 <= e["page"] - out[-1].page <= 2 \
                and all(_empty(book, q) or (_text_rows(book, q) <= 12 and not _in_chapter_run(book, q))
                        for q in range(out[-1].page + 1, e["page"])):
            # (a short page between them, 'This Unit Contains: 1. ... 2. ...',
            # is the divider's own and stays with it)
            d = out[-1]
            out[-1] = Start(d.page, max(d.score, st.score), {**d.families, **st.families}, st.kind, st.title,
                            st.number, d.clues + st.clues, marks=d.marks | st.marks, opener=e["page"])
            levels[-1], divider[-1] = e["level"], False
            continue
        if _empty(book, e["page"]) and textual and not any(c.source == "heading" for c in clues):
            # in a book that otherwise has readable pages, a bookmark on a page
            # with no words cannot be checked: scanned books' bookmarks are often
            # a page off (a rotated intro page before the one it points at)
            st.doubt = ("The book's bookmark points here, but this page has no readable heading, "
                        "so the exact first page could not be confirmed.")
        out.append(st)
        levels.append(e["level"])
        divider.append((is_part or _text_rows(book, e["page"]) <= 12) and not _in_chapter_run(book, e["page"]))
        content = True
    return _papers_in_blocks(book, out)


BLOCK_WHY = ("One of a run of look-alike papers inside the block the book's bookmark '{b}' names once; the "
             "bookmarks have no entry for this paper itself. Check it starts here.")


def _papers_in_blocks(book: Book, out: list[Start]) -> list[Start]:
    """A bookmark that names a block of papers once ('Practice Papers', no
    number): each paper of the run of look-alike papers inside the block (a
    paper heading on a page that opens like the others) is a start of its own,
    to check. The block's first paper stays with the bookmark's page when only
    empty or short divider pages lie between them."""
    add: list[Start] = []
    for i, st in enumerate(out):
        if st.kind != "paper" or st.number is not None:
            continue
        end = out[i + 1].page if i + 1 < len(out) else book.n + 1
        first = True
        for q in range(st.page + 1, end):
            cl = book.clues.get(q, [])
            if not (any(c.source == "series" and c.kind == "paper" for c in cl)
                    and any(c.source == "heading" and c.kind == "paper" for c in cl)):
                continue
            if first and (q == st.opener or all(_empty(book, x) or _text_rows(book, x) <= 12
                                                for x in range(st.page, q))):
                first = False
                continue      # the block's first paper: the bookmark's page opens it
            first = False
            new = score_page(q, list(cl))
            new.kind = "paper"
            new.doubt = BLOCK_WHY.format(b=clean_title(st.title, 40))
            add.append(new)
    if not add:
        return out
    return sorted(out + add, key=lambda s: s.page)


UNIT_END_WHY = ("A section for the whole of '{u}' begins at the top of this page ('{t}'), after that Unit's "
                "chapters; nothing else marks it. Check it is a section of its own.")


def _unsplit(text: str) -> str:
    """Undo OCR / text-layer splits of a word's first letter ('U nit 9', 'I ncome')."""
    return re.sub(r"\b([A-Z])\s(?=[a-z]{2,}\b)", r"\1", text or "")


def unit_end_starts(book: Book, starts: list[Start]) -> list[Start]:
    """A section that covers a whole Unit / Part rather than its last chapter
    ('Value Based Questions' / 'NCERT Textual Questions with Answers' with a
    'Unit 5: National Income ...' line under the title), set at the top of a
    page after that Unit's chapters: a start of its own, to check. Its page
    numbers often continue the last chapter's, so the contents list may show
    it inside that chapter and the bookmarks may leave it out."""
    from .parts import part_label
    if not starts:
        return starts
    have = {s.page for s in starts}
    first = min(have)
    add: list[Start] = []
    for q in range(first + 1, book.n + 1):
        if q in have or q in book.contents_pages or book.blank_page(q):
            continue
        p = book.page(q)
        rows = sorted((r for r in p.rows if len(letters(r.text)) >= 3 and 0 <= r.y < 0.3), key=lambda r: r.y)
        title = None
        for r in rows:
            if title is None:
                if book.rel(p, r) >= 1.05 and _heads_page(book, q, r.y) and not part_label(_unsplit(r.readable)):
                    title = r
                    if not RE_INNER.search(letters(r.text)) or re.search(r"\d", r.text) or _front_page(book, q):
                        break     # only a block of questions / answers / exercises covers a whole Unit
                continue
            if r.y - title.y > 0.1:
                break
            head = part_label(_unsplit(r.readable).lstrip(" -_–—"))
            if head is not None and head.word in ("unit", "part") and book.rel(p, r) >= 1.0 \
                    and r.y > title.y + 0.015 and ":" in head.title:
                # a named Unit line set under the title (not a label beside it)
                st = score_page(q, list(book.clues.get(q, [])))
                st.kind, st.title = "chapter", clean_title(title.readable)
                st.doubt = UNIT_END_WHY.format(u=head.title, t=clean_title(title.readable, 50))
                add.append(st)
                break
    if not add:
        return starts
    return sorted(starts + add, key=lambda s: s.page)


# ---------------------------------------------------------------------------
# suggestions: what the engine read but could not place

def _placed(starts: list[Start], page: int | None, title: str) -> bool:
    """A start already stands for this entry: on its page; one page off when
    no other entry or bookmark claims that start (it is then CHECK and says
    which page competes); or nearby (anywhere, when the entry has no page)
    under the same name."""
    def alike(n: str) -> bool:
        return bool(n) and (_alike(n, title) or _same_title(n, title))

    for st in starts:
        names = [c.title for c in st.clues if c.source in ("contents", "bookmarks")]
        if len({letters(n)[:30] for n in names}) > 1:
            # two entries point at one start: it stands for the one it is named after
            names = [n for n in names if alike(st.title) and _alike(n, st.title)]
            if not names:
                continue
        if page is not None and st.page == page:
            return True
        if page is not None and abs(st.page - page) <= 1 and (not names or any(alike(n) for n in names)):
            return True
        if (page is None or abs(st.page - page) <= 3) and any(alike(n) for n in [st.title] + names):
            return True
    return False


def _find_title(book: Book, title: str, lo: int, hi: int) -> int | None:
    """The first page in lo..hi whose top prints this title (a contents entry
    whose page number could not be read)."""
    from .evidence import _title_key, _title_on_page
    tk = _title_key(title)
    if len(tk) < 6:
        return None
    for q in range(max(1, lo), min(book.n, hi) + 1):
        if q not in book.contents_pages and _title_on_page(book, book.page(q), tk):
            return q
    return None


PAGE_WHY = ("A heading ('{t}') at the top of this page looks like the start of a new {what}, but nothing else "
            "confirms it, so nothing is split here unless you make it a start.")
RE_DEFAULT_TITLE = re.compile(r"^\W*(?:paper|untitled)?\W*$", re.I)


def _heading_key(title: str) -> str:
    """A heading's words and numbers ('samplepaper13'): the same title again
    on many pages is an in-chapter heading, but numbered papers differ."""
    return re.sub(r"[^a-z0-9]", "", (title or "").lower())[:30]


def _opener_clue(book: Book, no: int) -> Clue | None:
    """The page's own heading says it opens a chapter or a paper: a chapter,
    paper or back-section heading, or a big title at the top, of a weight
    that could make a start; or a paper's title over its 'Time allowed /
    Maximum marks' block, where a run of papers opening alike or counting
    up confirms it.
    Not an answers / front-matter / Part / Unit heading (other rules offer
    those), a numbered sub-section, an in-chapter heading ('Exercises',
    'Case Study') or a heading set lower down the page."""
    cl = book.clues.get(no, [])
    series = any(c.source == "series" for c in cl)     # papers that open alike, or count up
    best = None
    for c in cl:
        if c.source != "heading" or c.note.startswith("sunk") or len(letters(c.title)) < 4:
            continue
        if c.kind not in ("chapter", "paper", "back", ""):
            continue
        timed = c.note.startswith("time allowed")
        if timed:
            if not (c.kind == "paper" and series and not RE_DEFAULT_TITLE.match(c.title)):
                continue
        elif c.weight < 0.5:
            continue
        if RE_SUBNUM.match(c.title) or (c.kind != "paper" and RE_INNER.search(letters(c.title))):
            continue
        if c.y >= 0 and not _top_of_page(book, no, c.y):
            continue
        if best is None or c.weight > best.weight:
            best = c
    return best


RE_NEXT_PART = re.compile(r"^\W{0,3}PART\s*[-\u2013\u2014.]?\s*([B-F]|I{2,3}|IV|V|VI)\s*[:.\-\u2013\u2014)]?\s+[A-Za-z]", re.I)
_PART_BEFORE = {"B": "A", "C": "B", "D": "C", "E": "D", "F": "E", "II": "I", "III": "II", "IV": "III", "V": "IV", "VI": "V"}


def _part_goes_on(book: Book, starts: list[Start], no: int, title: str) -> bool:
    """'PART B: PRACTICAL PROBLEMS' where the same section already prints its 'PART A: ...': the
    second part of that section, not a chapter of its own (30 Dec 2026: offered, taken, and the
    back section's parts were lost with it)."""
    m = RE_NEXT_PART.match(title or "")
    if not m or not m.group(1).isupper():
        return False
    before = re.compile(r"^\W{0,3}PART\s*[-\u2013\u2014.]?\s*" + _PART_BEFORE[m.group(1)]
                        + r"\s*[:.\-\u2013\u2014)]?\s+[A-Za-z]", re.I)
    first = max((s.page for s in starts if s.page < no), default=no)
    return any(before.match(r.readable.strip()) and len(letters(r.readable)) <= 60
               for q in range(first, no) for r in book.page(q).rows)


def page_openers(book: Book, starts: list[Start]) -> list[tuple[int, str, str, str]]:
    """Pages whose own heading looks like an opener (see _opener_clue) that
    the start rules did not take: (page, title, kind, why), to offer. Left
    out: front matter (before the first start or the front contents list),
    the last two pages (a back cover, the publisher's list of books), pages
    next to a start (its divider or its first text page), headings
    whose title recurs on three or more pages (an in-chapter heading, a
    running title), and runs of such pages side by side (revision notes or
    concept maps, a topic a page)."""
    if not starts:
        return []
    first = starts[0].page
    front = max((c for c in book.contents_pages if c <= book.front_span), default=0)
    taken = {s.page for s in starts} | {s.opener for s in starts if s.opener}
    seen = Counter(_heading_key(c.title) for cl in book.clues.values() for c in cl
                   if c.source == "heading" and c.title)
    # any page with a heading of some weight: a neighbour of a run
    heady = {no for no, cl in book.clues.items()
             if any(c.source == "heading" and c.weight >= 0.45 for c in cl)}
    out = []
    spans = listed_spans(book)
    for no in sorted(book.clues):
        if no < first or no <= front or no in book.contents_pages or no >= book.n - 1 \
                or any(abs(no - t) <= 1 for t in taken):
            continue
        c = _opener_clue(book, no)
        if c is not None and any(a < no <= b and not (c.kind == "paper" and _entry_kind_of(e) in ("paper", "scheme"))
                                 for a, b, e in spans):
            continue          # inside a page range the contents list prints for one section
        if c is None or seen[_heading_key(c.title)] >= 3 or {no - 1, no + 1} & heady \
                or _part_goes_on(book, starts, no, c.title):
            continue
        kind = "paper" if c.kind == "paper" else "chapter"
        out.append((no, c.title, kind, PAGE_WHY.format(t=clean_title(c.title, 50),
                                                       what="paper" if kind == "paper" else "chapter or section")))
    return out


SUGGEST_KIND = {"paper": SectionKind.SAMPLE_PAPER, "scheme": SectionKind.MARKING_SCHEME}


def suggestions(book: Book, starts: list[Start], leaves: list[dict], used_bookmarks: bool,
                mode_hint: str | None = None) -> list[Suggestion]:
    """Contents entries and bookmarks the plan has no start for. They are not
    starts and nothing is split on them; "Needs you" offers each one to him."""
    from .evidence import _entry_kind
    out: list[Suggestion] = []
    front = max((c for c in book.contents_pages if c <= book.front_span), default=0)
    first = starts[0].page if starts else 1
    mapped = [(i, e["pdf"]) for i, e in enumerate(book.entries) if e.get("pdf")]

    def add(page: int | None, title: str, kind: str, why: str, source: str) -> None:
        for x in out:
            if page is not None and x.page is not None and abs(x.page - page) <= 1:
                return
            if (page is None or x.page is None) and _alike(x.title, title):
                return
        out.append(Suggestion(page, clean_title(title, 80), SUGGEST_KIND.get(kind, SectionKind.CHAPTER).value,
                              why, source))

    from .evidence import _title_key, _title_on_page
    for i, e in enumerate(book.entries):
        title = clean_title(re.sub(r"\s+", " ", e["title"]))
        if e.get("inside"):
            # listed as part of a chapter: offered only when it is not a
            # numbered sub-section and its title heads the page it maps to
            # (questions with answers, a test of its own)
            q = e.get("pdf")
            if q is None or RE_SUBNUM.match(title) or _entry_kind(e) in ("front", "part", "unit") \
                    or len(_title_key(title)) < 6 or not _title_on_page(book, book.page(q), _title_key(title)) \
                    or q <= front or q < first or any(abs(st.page - q) <= 1 for st in starts):
                continue
            add(q, title, _entry_kind(e), "The contents list shows it inside a chapter's pages, on page "
                f"{q}, where its title heads the page. It stays part of that chapter unless you make it a start.",
                "contents")
            continue
        kind = _entry_kind(e)
        if kind in ("front", "part", "unit") or RE_FRONT.match(dense(title)) or len(letters(title)) < 3:
            continue
        page = e.get("pdf")
        printed = f"{e['series']}-{e['num']}" if e.get("series") else e["num"]
        if page is not None and (page <= front or page < first - 2):
            continue      # front matter: never a start
        if page is not None and _placed(starts, page, title):
            continue
        # where its title is printed, between the entries around it that did map
        lo = max((q for k, q in mapped if k < i), default=front + 1)
        hi = min((q for k, q in mapped if k > i), default=book.n + 1)
        seen = _find_title(book, title, lo + 1, hi - 1)
        if page is None:
            page = seen
            why = (f"The contents list names it (printed page {printed}), but that page number could not be "
                   "matched to a page of this PDF" + (f"; its title is printed on page {page}." if page else "."))
        elif seen is not None and seen != page:
            why = (f"The contents list gives printed page {printed} (page {page} of this PDF), but its title is "
                   f"printed on page {seen}, and neither page confirms a new section, so nothing is split yet.")
            page = seen
        else:
            why = (f"The contents list names it on printed page {printed} (page {page} of this PDF), but the "
                   "page does not confirm a new section there, so nothing is split yet.")
        if page is not None and (page <= front or page < first - 2):
            continue
        if _placed(starts, page, title):
            continue
        add(page, title, kind, why, "contents")

    for e in leaves:
        if e.get("group"):
            continue
        d = dense(e["title"])
        if RE_FRONT.match(d) or re.match(r"^.{0,3}(cover|titlecover|title|copyright|halftitle|frontmatter)", d):
            continue
        if e["page"] < first or _placed(starts, e["page"], e["title"]):
            continue
        why = (f"The book's bookmark '{clean_title(e['title'], 60)}' points to page {e['page']}, "
               + ("but no start was made there." if used_bookmarks else
                  "but there are too few bookmarks to plan from them."))
        from .evidence import classify
        hit = classify(d, e["title"], 1.3)
        kind = hit[0].rstrip("?") if hit else ""
        if kind in ("part", "unit"):
            continue
        add(e["page"], e["title"], kind, why, "bookmarks")
    if used_bookmarks:
        # the bookmarks name a block of papers once; each paper of a numbered
        # run of look-alikes the plan has no start for is offered
        for q in sorted(book.clues):
            cl = book.clues[q]
            if q < first or not any(c.source == "series" and c.kind == "paper" for c in cl):
                continue
            heads = [c for c in cl if c.source == "heading" and c.kind == "paper" and c.weight >= 0.45]
            if not heads or any(abs(st.page - q) <= 1 for st in starts):
                continue
            add(q, heads[0].title, "paper", f"A paper heading ('{clean_title(heads[0].title, 50)}'), one of a "
                "numbered run of look-alike papers, is printed here, but the book's bookmarks have no entry "
                "for it.", "heading")
    # an answers heading at the top of a page after a paper, in type too small
    # to be sure it heads a section of its own
    # titles a rule kept from being starts, offered with the rule's reason
    for q, title, kind, why in book.held:
        if q >= first and not _placed(starts, q, title):
            add(q, title, kind, why, "heading")
    for q, c, _, heads in answers_heads(book, starts, mode_hint):
        add(q, c.title or "Answers", "scheme", f"An answers heading ('{clean_title(c.title, 40)}') is set at the "
            + ("top of this page after a paper, but in small type; the paper's answers may begin here." if heads else
               "top of this page after a paper, below some other text; the paper's answers may begin here."),
            "heading")
    # a page whose own heading says it opens a chapter or paper, which no
    # rule made a start: never dropped in silence (a contents entry with no
    # page that looks alike, 'Sample Paper 1', does not stand for page q)
    for q, title, kind, why in page_openers(book, starts):
        if not any(x.page is not None and abs(x.page - q) <= 1 for x in out):
            out.append(Suggestion(q, clean_title(title, 80), SUGGEST_KIND.get(kind, SectionKind.CHAPTER).value,
                                  why, "heading"))
    out.sort(key=lambda x: (x.page is None, x.page or 0))
    return out
