"""Evidence for section starts, one source at a time.

Every function here looks at the pages from one angle and adds Clues to the
pages it believes start something. The plan (plan.py) weighs the clues; a
page needs agreeing clues, or one very strong one, to become a start.

Sources, and what each is good at:
  bookmarks    the PDF's own outline, only after a trust check
  contents     a contents list mapped to PDF pages through printed page numbers
  heading      a heading pattern at the top of the page (Chapter 3, Sample
               Paper 2, Marking Scheme, an exam title block) or a big title
  header       the running header/footer changes (a new chapter's title)
  folio        printed page numbers restart (15.1, A-1, QP-1)
"""
from __future__ import annotations

import difflib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import pymupdf

from .parts import part_label, tag_contents_parts
from .pages import TOP, Page, Row
from .text import (DASH, ROMAN, RE_BACK, RE_CH_ABBR, RE_CHAPTER, RE_CONTENTS_WORD, RE_EXAM_BODY, RE_FRONT, RE_NUMTITLE,
                   RE_OPENER_MARK, RE_PAPER, RE_PAPER_START, RE_PART, RE_REGION_YEAR, RE_SCHEME,
                   RE_SCHEME_WORD, RE_SUBNUM, RE_UNIT, RE_INNER, clean_title, dense, lead_strip, letters, norm_heading,
                   number_in, similar)

HEAD_BAND = 0.11
FOOT_BAND = 0.895
# share of dark pixels (30 dpi, margins cut) below which a scanned page is blank:
# his blank scans measure 0.0000, a page number alone ~0.0003, the lightest
# real page seen (a ruled NOTES page) 0.0017, a one-word divider 0.0038
BLANK_INK = 0.0008


def edge_rows(p: Page) -> list[Row]:
    """Rows where running headers / footers and printed page numbers live: the
    top and bottom bands, plus the page's first / last line when it sits near
    the edge (scans with wide margins push headers down to ~0.12)."""
    out = [r for r in p.rows if r.y < HEAD_BAND or r.y > FOOT_BAND]
    texty = [r for r in p.rows if r.dense]
    if texty:
        first, last = min(texty, key=lambda r: r.y), max(texty, key=lambda r: r.y)
        if first.y < 0.14 and first not in out:
            out.append(first)
        # a scan read in strips has its footer band end at the last line of
        # print, wherever the page's bottom margin puts it
        foot = 0.86 if p.full or p.src != "ocr" else 0.70
        if last.y > foot and last not in out:
            out.append(last)
    return out


@dataclass
class Clue:
    source: str          # bookmarks / contents / heading / header / folio
    weight: float        # 0..1, how much this alone says "a start is here"
    kind: str = ""       # chapter / paper / scheme / part / front / back / "" (unknown)
    title: str = ""
    number: int | None = None
    note: str = ""       # what was seen, for logs and "why"
    y: float = -1.0      # where on the page the heading line was read (0 = top); -1 = not from a line


@dataclass
class Book:
    pages: list[Page]
    body_text: float
    body_ocr: float
    clues: dict[int, list[Clue]] = field(default_factory=lambda: defaultdict(list))
    contents_pages: set[int] = field(default_factory=set)
    folios: list[tuple[str, int, int]] = field(default_factory=list)      # (series, printed, pdf)
    dotted: dict[int, int] = field(default_factory=dict)                   # chapter c -> pdf page of c.1
    dotted_pages: dict[int, tuple[int, int]] = field(default_factory=dict)  # pdf page -> its printed (c, k) of "c.k"
    chapter_runs: dict[int, tuple[int, int]] = field(default_factory=dict)  # chapter c -> (pdf page of c.1, last page read as c.k)
    running: dict[int, set[int]] = field(default_factory=dict)             # page -> running-key ids
    bookwide: set[int] = field(default_factory=set)
    entries: list[dict] = field(default_factory=list)                      # contents entries
    notes: list[str] = field(default_factory=list)
    front_span: int = 30                                                   # pages that count as the front
    part_heads: list = field(default_factory=list)                         # Part headings on the contents list
    held: list = field(default_factory=list)            # (page, title, kind, why): kept from being starts by a rule, offered
    run_pages: set[int] = field(default_factory=set)    # headings that one numbered run of look-alikes confirms
    ink_fn: object = None          # page -> share of dark pixels on the whole page (picture pages), or None
    peek: object = None            # pages -> {page: Page read from its picture}, or None (no text recognition)
    confirmed: set[int] = field(default_factory=set)    # fitted first pages whose picture prints the listed title
    by_length: set[int] = field(default_factory=set)    # first pages only the contents list's lengths vouch for
    _ink: dict = field(default_factory=dict)

    @property
    def n(self) -> int:
        return len(self.pages)

    def blank_page(self, no: int) -> bool:
        """Nothing printed on the page, or nothing beyond a page number: an
        empty text-layer page, or a scanned page with no readable words whose
        WHOLE page (not just the strips OCR reads) carries almost no ink."""
        if not 1 <= no <= self.n:
            return False
        p = self.page(no)
        if p.blank:
            return True
        if any(len(letters(r.text)) >= 3 for r in p.rows) or not p.picture:
            return False
        if getattr(p, "ink", -1.0) >= 0:
            return p.ink < BLANK_INK
        if self.ink_fn is None:
            return False
        if no not in self._ink:
            try:
                self._ink[no] = self.ink_fn(no)
            except Exception:      # a page that cannot be rendered is not called blank
                self._ink[no] = 1.0
        return self._ink[no] < BLANK_INK

    def page(self, no: int) -> Page:
        return self.pages[no - 1]

    def chapter_of(self, no: int) -> tuple[int, int] | None:
        """(c, k) when the book's own page numbers place the page in chapter c
        as its page k ('5.39'), read on this page or from the run of c.k
        numbers on both sides of it."""
        for c, (first, last) in self.chapter_runs.items():
            if first <= no <= last:
                return c, no - first + 1
        return None

    def rel(self, p: Page, r: Row) -> float:
        body = self.body_text if p.src == "text" else self.body_ocr
        return r.size / body if body else 1.0

    def add(self, no: int, clue: Clue) -> None:
        if 1 <= no <= self.n:
            self.clues[no].append(clue)


def reread_contents(book: "Book") -> None:
    book.contents_pages.clear()
    book.entries = []
    contents_pass(book, book.front_span)


def gather(book: "Book", mode_hint: str | None) -> None:
    """Every source adds its clues, in the order they depend on each other."""
    from .ranges import contents_from_picture, fit_contents
    folio_pass(book)
    contents_pass(book, book.front_span)
    contents_from_picture(book)
    fit_contents(book)
    running_pass(book)
    heading_pass(book, mode_hint)
    drop_repeated_unit_lines(book)
    mid_chapter_pass(book)
    series_pass(book)
    folio_restart_pass(book)
    bare_page_pass(book)
    book.part_heads = tag_contents_parts(book)
    map_contents(book)


# ---------------------------------------------------------------------------
# printed page numbers (folios)

RE_F_PLAIN = re.compile(r"^[(\[{|]?(\d{1,3})[)\]}|]?$")
RE_F_SERIES = re.compile(r"^[(\[]?([a-z]{1,2})[" + DASH + r".,:'_\s]{0,3}(\d{1,3})[)\]]?$")
RE_F_DOT = re.compile(r"^[(\[]?(\d{1,2})\s?[.·,]\s?(\d{1,3})[)\]]?$")
RE_F_GLUED_L = re.compile(r"^[(\[]?(\d{1,3})[)\]]?(?=[a-z|])")
RE_F_GLUED_R = re.compile(r"(?<=[a-z)\]|])[(\[]?(\d{1,3})[)\]]?$")
# a c.k page number the text layer runs into the running header's words, with
# no space: '4.2doubleentrybookkeeping', 'chapter4.admissionofapartner4.3'
RE_F_DOT_GLUED_L = re.compile(r"^[(\[]?(\d{1,2})[.·,](\d{1,3})(?=[a-z]{4})")
RE_F_DOT_GLUED_R = re.compile(r"(?<=[a-z]{4})(\d{1,2})[.·,](\d{1,3})[)\]'\"`.,]{0,2}$")
GLUED_KEY = 8            # letters beside a glued number that make its header's key
GLUED_SEEN = 5           # pages that must carry one header key before its glued numbers count


def glued_dotted(piece: str) -> tuple[int, int, str] | None:
    """(c, k, key) of a c.k page number glued to the start or the end of a
    header's words, the key being the letters next to it (what repeats on
    every page of a running header); None when there is none."""
    m = RE_F_DOT_GLUED_L.match(piece)
    if m:
        return int(m.group(1)), int(m.group(2)), letters(piece[m.end():])[:GLUED_KEY]
    m = RE_F_DOT_GLUED_R.search(piece)
    if m:
        return int(m.group(1)), int(m.group(2)), letters(piece[:m.start()])[-GLUED_KEY:]
    return None


RE_FOOTER_ENTRY = re.compile(r"^\W{0,2}(?:page|pg)\W{0,2}\d{1,4}\W{0,2}(?:of)?\W{0,2}$")
RE_F_OF = re.compile(r"^\W{0,2}(?:page|pg|p)?\W{0,2}(\d{1,4})\W{0,2}of\W{0,2}(\d{1,4})\W{0,2}$")


def folio_pass(book: Book) -> None:
    """Collect printed page numbers from the header and footer bands."""
    votes: dict[int, Counter] = defaultdict(Counter)
    glued: list[tuple[int, int, int, str]] = []      # (pdf page, c, k, header key)
    for p in book.pages:
        for r in edge_rows(p):
            found = False
            m = RE_F_OF.match(r.dense)
            if m:
                # 'Page 58 of 146': the page is 58; 146 is how many there are (2.11, the sweep)
                if 0 < int(m.group(1)) <= int(m.group(2)):
                    book.folios.append(("", int(m.group(1)), p.no))
                continue
            for piece in r.pieces or (r.dense,):
                m = RE_F_DOT.match(piece)
                if m:
                    c, k = int(m.group(1)), int(m.group(2))
                    if 1 <= c <= 40 and 1 <= k <= 150:
                        votes[c][p.no - (k - 1)] += 1
                        book.dotted_pages.setdefault(p.no, (c, k))
                        found = True
                    continue
                m = RE_F_SERIES.match(piece)
                if m and m.group(1) not in ("x", "xi", "xii"):
                    book.folios.append((m.group(1), int(m.group(2)), p.no))
                    found = True
                    continue
                m = RE_F_PLAIN.match(piece)
                if m and 0 < int(m.group(1)) <= book.n + 500:
                    book.folios.append(("", int(m.group(1)), p.no))
                    found = True
            if not found and p.src == "ocr":
                # OCR joins a footer's words into one line: '48 See.' (a logo),
                # 'SAMPLE PAPER-4  49': a page number standing alone at either end
                toks = r.readable.split()
                for t in (toks[:1] + toks[-1:]) if len(toks) >= 2 else []:
                    if re.fullmatch(r"\d{1,3}", t) and 0 < int(t) <= book.n + 500:
                        book.folios.append(("", int(t), p.no))
                        found = True
                        break
            if found:
                continue
            d = r.dense
            g = glued_dotted(d)
            if g and 1 <= g[0] <= 40 and 1 <= g[1] <= 150 and len(g[2]) >= 4:
                glued.append((p.no, *g))
            if len(letters(d)) >= 6:
                for m in (RE_F_GLUED_L.match(d), RE_F_GLUED_R.search(d)):
                    if m and 0 < int(m.group(1)) <= book.n + 500:
                        book.folios.append(("", int(m.group(1)), p.no))
                # "a-6 u-like accountancy" with the series glued to a header
                m = re.match(r"^([a-z]{1,2})[" + DASH + r".,]{1,3}(\d{1,3})(?=[a-z|])", d)
                if m:
                    book.folios.append((m.group(1), int(m.group(2)), p.no))
    # glued numbers count only beside a header printed on many pages: a topic
    # heading at the top of one page ('4.2typesofpartners') is not a page number
    seen = Counter(key for _, key in {(no, key) for no, _, _, key in glued})
    for no, c, k, key in glued:
        if seen[key] >= GLUED_SEEN and no not in book.dotted_pages:
            votes[c][no - (k - 1)] += 1
            book.dotted_pages[no] = (c, k)
    found = []
    for c, cnt in votes.items():
        start, nvotes = cnt.most_common(1)[0]
        if nvotes >= 2 and 1 <= start <= book.n:
            found.append((start, c))
    # chapter numbers must rise through the book: keep the longest rising run
    # (a misread "21.40" as chapter 40 then drops out)
    found.sort()
    best: list[list[tuple[int, int]]] = []
    for item in found:
        prev = [b for b in best if b[-1][1] < item[1]]
        best.append((max(prev, key=len) if prev else []) + [item])
    for start, c in (max(best, key=len) if best else []):
        book.dotted[c] = start
    _chapter_runs(book)


TITLE_PRINTED = "contents title printed here"     # note of the clue on the page that prints the listed title
RUN_PAGES = 5         # pages of a chapter that must carry its c.k numbers, in step, for the run to count


RE_CHAPTER_ALONE = re.compile(r"^\W{0,2}chapter\W{0,3}(\d{1,2}|[ivxl]{1,5})\W{0,2}$", re.I)


def _openers_in(book: Book, first: int, last: int) -> set[str]:
    """The numbers of the chapters that open on these pages: 'CHAPTER 2' alone on
    its line near the top, in large type or over a large title (a running header
    is small, and names the chapter on the same line)."""
    out = set()
    for no in range(first, last + 1):
        p = book.page(no)
        rows = [r for r in p.rows if r.y < 0.4 and len(letters(r.text)) >= 3]
        for i, r in enumerate(rows[:4]):
            m = RE_CHAPTER_ALONE.match(r.readable.strip())
            if m and (book.rel(p, r) >= 1.5 or (i + 1 < len(rows) and rows[i + 1].y - r.y < 0.12
                                                and book.rel(p, rows[i + 1]) >= 1.5)):
                out.add(m.group(1).lower())
    return out


def _chapter_runs(book: Book) -> None:
    """The stretch of pages the book numbers c.1, c.2, ... c.n for each
    chapter: from c.1 to the last page that carries a c.k number in step with
    it. Only a well-read run (RUN_PAGES numbers in step, on a third of its
    pages or more) that ends before the next chapter's c.1."""
    starts = sorted(book.dotted.values())
    for c, first in book.dotted.items():
        inside = [no for no, (c2, k) in book.dotted_pages.items() if c2 == c and no - (k - 1) == first]
        nxt = next((s for s in starts if s > first), book.n + 1)
        inside = [no for no in inside if no < nxt]
        if len(inside) < RUN_PAGES or 3 * len(inside) < max(inside) - first + 1:
            continue
        if len(_openers_in(book, first, max(inside))) > 1:
            continue            # numbered by Unit ('2.1 ... 2.24' holds chapters 3 and 4): c is not a chapter
        book.chapter_runs[c] = (first, max(inside))


def map_printed(book: Book, series: str, num: int) -> tuple[int | None, int]:
    """Printed page -> (PDF page, number of agreeing folios)."""
    pairs = [(pr, pdf) for ser, pr, pdf in book.folios if ser == series]
    if not pairs:
        return None, 0
    near = [pdf - pr for pr, pdf in pairs if abs(pr - num) <= 30]
    allp = [pdf - pr for pr, pdf in pairs]
    for pool in ((near, allp) if len(near) >= 3 else (allp,)):
        off, c = Counter(pool).most_common(1)[0]
        if c >= 2:
            return num + off, c
    # near this page only misread numbers (unreadable footers): the book-wide offset decides
    return None, Counter(allp).most_common(1)[0][1]


def folio_restart_pass(book: Book) -> None:
    """Printed numbering that restarts: chapter-page folios (15.1) and series (A-1, QP-1)."""
    last = None
    plain = {pdf: pr for ser, pr, pdf in book.folios if not ser}

    def in_plain_run(no: int) -> bool:
        # plain page numbers in step on both sides ('145' before, '147' after):
        # the page is plain page 146, its '1.1' a misread (2.12, F3)
        before = [(q, plain[q]) for q in (no - 1, no - 2) if q in plain]
        after = [(q, plain[q]) for q in (no + 1, no + 2) if q in plain]
        return any(qa - qb == pa - pb for qb, pb in before for qa, pa in after)

    for start, c in sorted((s, c) for c, s in book.dotted.items()):
        if last is not None and not (last < c <= last + 3):
            continue      # "40.1" amid chapters 21 and 22: a misread folio
        if c not in book.chapter_runs and in_plain_run(start):
            continue
        last = c
        book.add(start, Clue("folio", 0.45, "chapter", f"Chapter {c}", c, f"printed pages restart at {c}.1")
                 if start not in book.by_length else
                 Clue("folio", 0.2, "chapter", f"Chapter {c}", c, f"the contents list's lengths put {c}.1 here"))
    # a lettered series beginning at 1-3 (A-1, P-1, QP-1): a new block of the book
    first: dict[str, tuple[int, int]] = {}
    for ser, num, pdf in sorted(book.folios, key=lambda x: x[2]):
        if not ser:
            continue
        if ser not in first or pdf < first[ser][1]:
            first[ser] = (num, pdf)
    counts = Counter(ser for ser, _, _ in book.folios if ser)
    for ser, (num, pdf) in first.items():
        if counts[ser] >= 4 and num <= 3:
            start = pdf - (num - 1)
            book.add(start, Clue("folio", 0.3, "", "", None, f"printed pages {ser.upper()}-1 begin"))


# ---------------------------------------------------------------------------
# running headers / footers

def header_key(r: Row) -> str:
    """A running header's identity: its letters, page numbers dropped."""
    return letters(r.text)


def running_pass(book: Book) -> None:
    """Find running headers/footers and where the chapter-like ones change."""
    canon: list[list] = []          # [key, id, last_page]
    pages_of: dict[int, list[int]] = defaultdict(list)
    for p in book.pages:
        ids = set()
        for r in edge_rows(p):
            k = header_key(r)
            if not (6 <= len(k) <= 70):
                continue
            hit = None
            for c in canon:
                if c[2] >= p.no - 8 and similar(k, c[0], 0.75):
                    hit = c
                    break
            if hit is None:
                hit = [k, len(canon), p.no]
                canon.append(hit)
            hit[2] = p.no
            if len(k) > len(hit[0]):
                hit[0] = k
            ids.add(hit[1])
        for i in ids:
            pages_of[i].append(p.no)
        book.running[p.no] = ids
    # keep keys that recur; split them into runs
    runs = []   # (first, last, id, count)
    for kid, pl in pages_of.items():
        if len(pl) < 3:
            continue
        cur = [pl[0]]
        for q in pl[1:]:
            if q - cur[-1] <= 4:
                cur.append(q)
            else:
                if len(cur) >= 3:
                    runs.append((cur[0], cur[-1], kid, len(cur)))
                cur = [q]
        if len(cur) >= 3:
            runs.append((cur[0], cur[-1], kid, len(cur)))
    span_of = defaultdict(int)
    for f, l, kid, c in runs:
        span_of[kid] += l - f + 1
    book.bookwide = {kid for kid, s in span_of.items() if s > 0.6 * book.n}
    for no in book.running:
        book.running[no] = {k for k in book.running[no] if any(r[2] == k for r in runs)}
    chap_runs = sorted(r for r in runs if r[2] not in book.bookwide)
    titles = {c[1]: c[0] for c in canon}
    folio_pages = {pdf for _, _, pdf in book.folios}

    def settled(no: int) -> bool:
        """The page is well inside a section: a header that has run for a few
        pages already, or page numbers on it and the page before."""
        keys = book.running.get(no, set())
        return any(r[2] in keys and r[0] <= no - 2 <= r[1] for r in runs) \
            or (no in folio_pages and no - 1 in folio_pages)
    for i, (f, l, kid, cnt) in enumerate(chap_runs):
        # the run that was going on before this one started
        prev_end = max((r[1] for r in chap_runs if r[1] < f and r[2] != kid), default=0)
        if prev_end == 0 and f > 12:
            prev_end = max(0, f - 3)
        lo = max(prev_end + 1, f - 3)
        title = titles.get(kid, "")
        # the page straight before the new header carries neither a header nor
        # a page number, while the page before it does: a section's title page
        # (opening pages drop the running header; picture title pages say
        # nothing OCR can read). The header's first page is then not a start of its own.
        q = f - 1
        # (scanned pages only: on a text page a title would have been read, and
        # a repeated table row can pass for a header there)
        bare = q >= max(lo, 2) and book.page(q).picture and not book.running.get(q) and q not in folio_pages \
            and not book.blank_page(q) and settled(q - 1)
        if not bare:
            book.add(f, Clue("header", 0.4, "", title, None, "running header changes here"))
        for q in range(lo, f):
            book.add(q, Clue("header", 0.25, "", title, None, "running header changes near here"))
        if bare:
            book.add(f - 1, Clue("header", 0.5, "", title, None,
                                 "no running header or page number here, and a new running header starts next"))


def has_running(book: Book, no: int) -> bool:
    return bool(book.running.get(no))


def bare_page_pass(book: Book) -> None:
    """A page with text but no page number or running header, while the pages
    around it have them: an opening page (chapter / paper first pages usually
    drop the header)."""
    marked = {pdf for _, _, pdf in book.folios} | {no for no, ids in book.running.items() if ids}
    if len(marked) < 0.4 * book.n:
        return   # the book does not print headers / numbers reliably
    for p in book.pages:
        if p.no in marked or p.words_top < 15:
            continue
        around = [q for q in (p.no - 2, p.no - 1, p.no + 1, p.no + 2) if 1 <= q <= book.n]
        hits = sum(1 for q in around if q in marked)
        if (len(around) >= 3 and hits >= len(around) - 1) or (len(around) == 2 and hits == 2):
            book.add(p.no, Clue("header", 0.25, "", "", None, "no page number or running header here"))


# ---------------------------------------------------------------------------
# headings at the top of a page

RE_DESIGN = re.compile(r"^.{0,10}?(?:questionpaperdesign|designofthequestionpaper|designofquestionpaper|"
                       r"blueprint|coursestruct)|^(?!infra).{0,6}?struct[a-zÀ-ɏ]{0,4}$")   # not "Infrastructure"


# book-level back sections he keeps as their own files (never inside a chapter
# when set as the page's first, large line)
RE_BACK_SECTION = re.compile(r"^(?:casebased(?:mcqs?|questions)|projectwork|valuebasedquestions|mindmaps?|"
                             r"revisionnotes)$")


# a unit's test or worksheet, not its opener ('Unit 3 Assessment Worksheet')
RE_UNIT_TASK = re.compile(r"worksheet|assessment|test|exercise|assignment|practice|revision|questions|quiz")
RE_UNIT_READ = re.compile(r"^\W{0,2}(?:unit|module)\s*[-:.\u2010-\u2014\u2212]?\s*(?:\d{1,2}|[IVX]{1,4})(?=\s+[A-Za-z(])", re.I)


def classify(d: str, rd: str, rel: float) -> tuple[str, int | None] | None:
    """(kind, number) for one heading-like row, or None. d is dense, rd readable."""
    if rd and re.search(r"[a-z]I[a-z]", rd):
        d = re.sub(r"\s+", "", re.sub(r"(?<=[a-z])I(?=[a-z])", "l", rd)).lower()   # OCR 'SoIutions'
    d = norm_heading(d)
    if not d or len(d) > 100:
        return None
    if RE_SCHEME_WORD.match(d):
        return "scheme", number_in(d)
    if RE_DESIGN.match(d) and len(d) <= 60:
        return "front", None        # "Suggested Question Paper Design", "Course Structure"
    if RE_PAPER.match(d) or RE_REGION_YEAR.match(d):
        if "markingscheme" in d or re.search(r"(solutions?|answers?)(of|to|for)", d[:20]):
            return "scheme", number_in(d)
        return "paper", number_in(d)
    if RE_EXAM_BODY.match(d) and rel >= 1.15:
        return "paper", None
    if RE_SCHEME.match(d) and len(d) <= 60:
        return "scheme?", number_in(d)
    m = RE_CHAPTER.match(d)
    if m and not d.startswith(("chapterataglance", "chapterat")):
        num = number_in(d)
        if re.match(r"^\W{0,3}chap\w*\W{0,3}[IVX]{1,4}-[A-Za-z]", rd or "", re.I):
            num = None      # 'Chapter X-Ray Diffraction': a word, not a roman number
        elif num is None:
            # 'Chapter-I Accounting ...': in dense text the roman I runs into the title
            m2 = re.match(r"^\W{0,3}chap\w*\W{0,3}([IVX]{1,4})(?![A-Za-z]|-[A-Za-z])", rd or "", re.I)
            num = ROMAN.get(m2.group(1).lower()) if m2 else None
        return "chapter", num
    m = RE_CH_ABBR.match(rd or "")
    if m:
        g = m.group(1)
        return "chapter", int(g) if g.isdigit() else ROMAN.get(g.lower().replace("l", "i"))
    if RE_FRONT.match(d) and len(d) <= 45:
        return "front", None
    if RE_BACK.match(d) and len(d) <= 30:
        return "back", None
    m = RE_PART.match(d)
    if m and len(d) <= 70 and not d.startswith(("particular", "partner", "partial", "parts")):
        return "part", None
    m = RE_UNIT.match(d)
    mr = None
    if not m and rd:
        # 'UNIT -6 Company Accounts': no sign after the number, so the dense line
        # runs it into the name; the readable line still has the space
        mr = RE_UNIT_READ.match(rd)
        if mr:
            m = re.match(r"^.{0,2}?(?:unit|module)[\W\u2010-\u2014\u2212]{0,3}(?:\d{1,2}|[ivx]{1,4})", d)
    # a unit's NAMED heading ('UNIT 2: MONEY AND BANKING') may be printed only a
    # little above body size (2.11, found by the sweep: 14 pt over 12 pt body);
    # a bare 'Unit 2' still needs big print
    named = m and len(letters(d[m.end():])) >= 8 and not RE_UNIT_TASK.search(d[m.end():])
    if m and len(d) <= 70 and (rel >= 1.3 or (named and rel >= 1.15)):
        num = number_in(d)
        if num is None and mr:
            # 'UNIT IV Theory of Demand': the readable line keeps the roman number apart
            tok = re.search(r"(\d{1,2}|[IVXivx]{1,4})$", mr.group(0))
            num = (int(tok.group(1)) if tok.group(1).isdigit() else ROMAN.get(tok.group(1).lower())) if tok else None
        return "unit", num
    m = RE_NUMTITLE.match(rd.strip())
    if m and rel >= 1.5 and len(letters(m.group(2))) >= 4 and len(m.group(2).split()) <= 9:
        return "numtitle", int(m.group(1)) if m.group(1) else 10
    return None


def _citation(rd: str) -> bool:
    """A source citation ('[CBSE Sample Paper 2017]', '(3 marks)'), not a heading.
    A tag after a real heading ('SAMPLE Paper 1 [Easy Concept]') is not one."""
    low = rd.lower()
    if re.search(r"\(\s*\d\s*marks?\)", low):
        return True
    if low.lstrip()[:1] in "[(":
        return True
    for m in re.finditer(r"\[([^\]]*)\]?", low):
        if re.search(r"paper|exam|cbse|board|delhi|india|20\d\d", m.group(1)):
            return True
    return False


COVER_MARKS = {
    "series": re.compile(r"^.{0,3}?series"),
    "roll": re.compile(r"rollno"),
    "code": re.compile(r"q\.?p\.?code|questionpapercode|codeno|(?<![a-z])code(?:no)?[:.\-]?\d|seriesea?[a-z]*code"),
    "set": re.compile(r"(?<![a-z])set[~\-:.]?\d"),
}


def cover_marks(rows: list[Row]) -> set[str]:
    """Which marks of a board-style question-paper cover the rows carry
    ('Series ARSP/02', 'Set ~ 2', 'Roll No.', 'Q.P Code 15/2/2')."""
    found = set()
    for r in rows:
        d = r.dense
        for name, rx in COVER_MARKS.items():
            if rx.search(d):
                found.add(name)
    return found


def _prev_tops(book: Book, no: int, back: int = 2) -> set[str]:
    ks = set()
    for q in range(no - back, no):
        if q >= 1 and q not in book.contents_pages:     # a contents line is not a running header
            for r in book.page(q).top():
                ks.add(header_key(r))
    return ks


def _renumbered(book: Book, p: Page, r: Row, num: int | None, rel: float) -> bool:
    """A large numbered heading whose name came on a page just before under
    another number ('Model Test Paper 2' two pages after 'Model Test Paper 1'):
    the next of a run, not a running header."""
    if num is None or rel < 1.4:
        return False
    key = header_key(r)
    seen = []
    for q in range(p.no - 2, p.no):
        if q < 1 or q in book.contents_pages:
            continue
        qp = book.page(q)
        for t in qp.top():
            if header_key(t) == key:
                hit = classify(t.dense, t.readable, book.rel(qp, t))
                seen.append(hit[1] if hit else None)
    return bool(seen) and all(n is not None and n != num for n in seen)


def _running_line(r: Row, rel: float) -> bool:
    """A line in the header band, at body size, that ends or begins with a
    printed page number (12, 7.3, SP.5, QP-13): a running header, never a heading."""
    if r.y >= HEAD_BAND or rel >= 1.25:
        return False
    if len(r.pieces) < 2:
        # one piece: the text layer ran the page number into the header's
        # words ('chapter4.admissionofapartner4.3')
        g = glued_dotted(r.dense) if r.pieces else None
        return bool(g and len(g[2]) >= 4)
    ends = (r.pieces[0], r.pieces[-1])
    if RE_CH_ABBR.match(r.readable or ""):
        ends = (r.pieces[-1],)      # 'CH-2 PRINCIPLES OF ...': the chapter's number, not a page number
    for piece in ends:
        if RE_F_DOT.match(piece) or RE_F_PLAIN.match(piece) or \
                (RE_F_SERIES.match(piece) and RE_F_SERIES.match(piece).group(1) not in ("x", "xi", "xii")):
            return True
    return False


RE_CHAPTER_LINE = re.compile(r"^\W{0,2}ch(?:apter|ap|\b)", re.I)


def _chapter_header(book: Book, p: Page, r: Row) -> bool:
    """The chapter's running header on a page the book numbers c.k, k >= 2
    ('Chapter 2 > Consumer Choice   2.17'): a line in the header band, the
    page's first, that names the chapter or carries that page number, whatever
    its type size and however the scan read the number."""
    if r.y >= 0.14:
        return False
    ck = book.chapter_of(p.no)
    if ck is None or ck[1] < 2 or any(t.y < r.y - 0.005 and len(letters(t.text)) >= 3 for t in p.rows):
        return False
    if any((m := RE_F_DOT.match(x)) and (int(m.group(1)), int(m.group(2))) == ck for x in r.pieces):
        return True
    return bool(RE_CHAPTER_LINE.match(r.readable.strip()))


RE_EDGE_NUM = re.compile(r"^\W{0,2}(\d{1,3})(?!\d)(?=\W*[A-Za-z])|(?<=[A-Za-z])\W*(?<!\d)(\d{1,3})\W{0,2}$")


def _edge_number(text: str) -> int | None:
    m = RE_EDGE_NUM.search((text or "").strip())
    if not m:
        return None
    return int(m.group(1) or m.group(2))


def _numbered_header(book: Book, p: Page, r: Row) -> bool:
    """A line near the top of the page that begins or ends with a number, while
    nearby pages carry the same words with numbers that advance page by page
    ('56 VIDYA marks Sample Question Papers' ... '58 VIDYA ...'): the book's
    running header with its page number, whatever its type size, never a heading."""
    if r.y >= 0.14:
        return False
    n = _edge_number(r.readable)
    key = letters(r.text)
    if n is None or len(key) < 6:
        return False
    hits = 0
    for q in range(p.no - 4, p.no + 5):
        if q == p.no or not 1 <= q <= book.n:
            continue
        for t in book.page(q).rows:
            if t.y >= 0.14:
                continue
            n2 = _edge_number(t.readable)
            k2 = letters(t.text)
            short, long_ = sorted((k2, key), key=len)
            if n2 is not None and n2 - n == q - p.no and (similar(k2, key, 0.7) or (len(short) >= 12 and short in long_)):
                hits += 1      # two such pages: one look-alike neighbour could be the next paper
                break
    return hits >= 2


def _same_header(a: str, b: str) -> bool:
    """Two letter keys are one header line read twice: fuzzily equal, or the
    shorter one almost whole inside the longer one ('ntacuetugeconomics' + 'e'
    against the same + 'trankbooier': a poor text layer adds junk letters)."""
    if len(a) < 10 or len(b) < 10:
        return False
    if similar(a, b, 0.75):
        return True
    short, long_ = sorted((a, b), key=len)
    m = difflib.SequenceMatcher(None, short, long_, autojunk=False).find_longest_match(0, len(short), 0, len(long_))
    return m.size >= max(10, 0.8 * len(short)) and m.size >= 0.6 * len(long_)


def _header_seen_before(book: Book, p: Page, r: Row) -> bool:
    """A big line at the top of the page that two or more of the six pages
    BEFORE it carry at their top (in any type size: a broken text layer gives
    the same header 8 to 17 points): the book's running header,
    misread here (its page number read as letters, junk letters after it, a
    huge type size from a broken text layer), never a title (2.12, F3: question
    banks split mid-chapter on '184 ~ NTA ... Economics'). Only pages before
    count: a chapter's title is the running header of the pages AFTER its opener."""
    if r.y >= 0.14 or re.match(r"^\W{0,2}\d{1,2}(?!\d)\W", r.text.strip() + " "):
        return False        # '9  PRACTICE SET': an opener's own number, under a header 'Practice Set-8'
    key = letters(r.text)
    if len(key) < 14:
        return False        # 'practiceset', 'sampletest': a kind of section, not a book's header
    own = _roman_tail(r.text)
    hits = 0
    for q in range(max(1, p.no - 6), p.no):
        if q in book.contents_pages:
            continue
        qp = book.page(q)
        if any(t.y < 0.14 and _same_header(key, letters(t.text)) and not _romans_clash(own, t.text) for t in qp.rows):
            hits += 1
    if hits >= 2:
        return True
    # the chapter that opened one or two pages before, its name in big type:
    # this page's big top line repeating that name is its running header
    # ('Analysis of Financial Statements [IIB' under the opener 'ANALYSIS OF
    # FINANCIAL STATEMENTS' the page before)
    for q in (p.no - 1, p.no - 2):
        if q < 1 or q in book.contents_pages:
            continue
        qp = book.page(q)
        big = [t for t in qp.rows if 0.08 <= t.y < 0.4 and book.rel(qp, t) >= 1.5 and len(letters(t.text)) >= 3]
        first = min((t for t in qp.rows if t.y >= 0.08 and len(letters(t.text)) >= 3), key=lambda t: t.y, default=None)
        if not big or first not in big:
            continue        # q does not open with its big line: a sub-heading under body text
            # ('What Factors Affect Demand?' mid-page) names no chapter (fix after the 2.12 sweep)
        name = letters(" ".join(t.text for t in sorted(big, key=lambda t: t.y)[:3]))
        if len(name) >= 14 and _same_header(key, name) and not _romans_clash(own, name):
            return True
    return False


def _romans_clash(own: str, other: str) -> bool:
    """Both lines end in a roman number, and not the same one ('... - I' and
    '... - II'); a misread header's stray 'I' against a clean one is no clash."""
    theirs = _roman_tail(other)
    return bool(own and theirs and own != theirs)


def _title_is_header(book: Book, q: int, tk: str) -> bool:
    """The listed title stands in the header band of page q and of two or more
    other pages within six of it: their running header, not a title printed
    once (2.12, F3: a block's name over its odd pages made a start two pages
    after the block's own opener)."""
    def heads(no: int) -> bool:
        # a running header is small print; a big heading that opens a page and
        # names the section ('Total U.S. Government Spending', 'STATE AND LOCAL
        # GOVERNMENT SPENDING') is no header (fix after the 2.12 sweep)
        if not 1 <= no <= book.n:
            return False
        page = book.page(no)
        return any(tk in letters(r.text) for r in edge_rows(page) if r.y < 0.5 and book.rel(page, r) <= 1.2)
    if not heads(q):
        return False
    return sum(1 for o in range(q - 6, q + 7) if o != q and heads(o)) >= 2


def _roman_tail(text: str) -> str:
    """The roman number a heading ends with, page numbers dropped ('Financial
    Statements - II 45' -> 'ii'): chapters I and II of one name are two chapters."""
    m = re.search(r"(?i)(?<![a-z])([ivx]{1,4})\W*$", re.sub(r"[\d\W]+$", "", text.strip()))
    return m.group(1).lower() if m else ""


def _sunk_title(book: Book, p: Page) -> None:
    """A chapter that opens on a fresh page with a sunk top: nothing at all is
    printed in the top fifth of the page (a banner picture at most), then the
    chapter's name in large type, then the chapter's text. Its name is the
    page's first line of print."""
    rows = sorted((r for r in p.rows if len(letters(r.text)) >= 2), key=lambda r: r.y)
    if len(rows) < 6 or p.landscape:
        return
    r = rows[0]
    if not 0.2 <= r.y < 0.5 or book.rel(p, r) < 1.6:
        return
    words = re.findall(r"[A-Za-z']{2,}", r.readable)
    if not 1 <= len(words) <= 8 or len(letters(r.text)) < 5 or re.search(r"\d", r.text) \
            or sum(1 for t in rows[1:] if t.y > r.y and book.rel(p, t) < 1.3) < 5 \
            or any(part_label(t.readable) for t in rows[:4]) or RE_INNER.search(dense(r.text)):
        return      # (a Part / Unit divider is weighed as a divider; 'Exercises' is inside a chapter)
    book.add(p.no, Clue("heading", 0.5, "", clean_title(r.readable), None, "sunk title on a fresh page", r.y))


LOOSE_UNIT = "named unit line, a little above body size"


def drop_repeated_unit_lines(book: Book) -> None:
    """A named unit line only a little above body size ('Unit 3: Producer
    Behaviour and Supply') printed at the top of several pages is the unit's
    running header over its sections, not an opener on each (2.11: it made
    three section starts of a blind book SURE that the key puts elsewhere)."""
    pages: dict[int | None, set[int]] = defaultdict(set)
    for no, clues in book.clues.items():
        for c in clues:
            if c.note == LOOSE_UNIT:
                pages[c.number].add(no)
    for num, nos in pages.items():
        if len(nos) >= 2:
            for no in nos:
                book.clues[no] = [c for c in book.clues[no] if not (c.note == LOOSE_UNIT and c.number == num)]


RE_MID_CHAPTER = re.compile(r"^(?:chapter|lesson)\W{0,2}(\d{1,2})$")


def mid_chapter_pass(book: Book) -> None:
    """'CHAPTER 5' in big type part-way down a page, under the answers of
    chapter 4 (2.11, found by the sweep: chapters 5-9 of one statistics book
    all open at 37-60% of a page, below the band the heading search reads).
    Also a title sunk below blank lines. Only the NEXT number after the last
    chapter heading, on a page with no chapter heading of its own: an answers
    section that lists 'Chapter 1' again is not a start, and once the numbers
    start again nothing more is taken (a run 2, 3, 4 in the answers). The part search then
    cuts the page at the heading, or starts with the page when nothing of the
    chapter before is above it (finder.refine_start)."""
    last = None
    for p in book.pages:
        mine = [c for c in book.clues.get(p.no, []) if c.source == "heading" and c.kind == "chapter"]
        if mine:
            nums = [c.number for c in mine if c.number is not None]
            if nums and last is not None and nums[0] <= last:
                return      # numbers start again (answers, a Part B): no run to follow
            if nums:
                last = nums[0]
            continue
        if last is None or p.no in book.contents_pages:
            continue
        rows = p.rows
        for i, r in enumerate(rows):
            if not (TOP <= r.y < 0.8) or book.rel(p, r) < 1.4:
                continue
            m = RE_MID_CHAPTER.match(lead_strip(r.dense))
            if not m or int(m.group(1)) != last + 1:
                continue
            words = []
            y = r.y
            for t in rows[i + 1:i + 4]:
                if t.y - y > 0.08 or book.rel(p, t) < 1.3:
                    break
                words.append(t.readable)
                y = t.y
            title = clean_title(" ".join([r.readable] + words))
            # 'Answers' at the top of the page closes the chapter before; this one opens below it
            book.clues[p.no] = [c for c in book.clues.get(p.no, [])
                                if not (c.source == "heading" and c.kind == "scheme" and 0 <= c.y < r.y)]
            book.add(p.no, Clue("heading", 0.5, "chapter", title, last + 1, "chapter heading part-way down", r.y))
            last += 1
            break


def heading_pass(book: Book, mode_hint: str | None) -> None:
    for p in book.pages:
        if p.no in book.contents_pages:
            continue
        listed = Counter()
        for r in p.rows:
            hit = classify(r.dense, r.readable, 1.3)
            if hit and hit[0] in ("paper", "chapter", "scheme") and hit[1] is not None:
                listed[hit[0]] += 1
        if listed and max(listed.values()) >= 3:
            book.contents_pages.add(p.no)       # a list of papers / chapters, not a start
            continue
        top = [r for r in p.top() if len(letters(r.text)) >= 2]
        _sunk_title(book, p)
        divider_only = False
        if not top:
            # a divider: nothing at the top, its name in large type part-way down
            mid = [r for r in p.rows if len(letters(r.text)) >= 2 and r.y < 0.75]
            if 0 < len(mid) <= 8 and max(book.rel(p, r) for r in mid) >= 1.4:
                top, divider_only = mid, True
        if not top:
            continue
        prev = None
        seen_kinds = set()
        best_big = None
        found: list[Clue] = []
        paper_start = any(RE_PAPER_START.match(lead_strip(r.dense)) for r in top[:8])
        opener = any(RE_OPENER_MARK.search(r.dense) for r in top[:12])
        cover = cover_marks(top[:10])
        rows_on_page = len([r for r in p.rows if len(letters(r.text)) >= 3])
        for idx, r in enumerate(top[:9]):
            rel = book.rel(p, r)
            d = lead_strip(r.dense)
            if _running_line(r, rel) or _numbered_header(book, p, r) or _chapter_header(book, p, r):
                continue            # 'CBSE Question Paper 2018  QP.13': a running header with its page number
            hit = classify(r.dense, r.readable, rel)
            if hit:
                kind, num = hit
                if kind == "paper" and p.no <= 3 and not paper_start:
                    kind = "front"      # "SAMPLE PAPERS" on the cover is the book's title
                if kind == "front" and p.no > book.front_span and any(
                        book.rel(p, t) >= 1.5 and len(letters(t.text)) >= 8 for t in top[:idx]):
                    continue            # a section's own list of contents under its title, mid-book
                if kind in seen_kinds or (divider_only and kind not in ("part", "unit")):
                    continue
                if kind == "part" and sum(1 for t in p.rows if len(letters(t.text)) >= 3 and HEAD_BAND <= t.y < r.y - 0.005
                                          and book.rel(p, t) < 1.2) >= 2:
                    continue            # "PART-B" below lines of questions: a part of the paper, not a divider
                if prev is None:
                    prev = _prev_tops(book, p.no)
                if header_key(r) in prev and not _renumbered(book, p, r, num, rel):
                    continue            # a running header that started earlier
                rd = r.readable.strip()
                if _citation(rd):
                    continue            # a source citation: [CBSE Sample Paper 2017]
                title = clean_title(r.readable)
                if kind in ("chapter", "part", "unit") and len(letters(title)) < 14 and idx + 1 < len(top):
                    nxt = top[idx + 1]
                    if book.rel(p, nxt) >= 1.2 or len(letters(title)) < 9:
                        title = clean_title(f"{title} {nxt.readable}")
                seen_kinds.add(kind)
                if kind == "part":
                    # "PART-A" alone (its name on the next lines) on a light page is a
                    # divider; "Part A : Microeconomics" over a chapter is that chapter
                    named = len(letters(re.sub(r"^part\W*[a-z0-9]{1,3}(?![a-z])", "", d))) >= 6
                    if named and rows_on_page > 12:
                        kind = "partchapter"
                w, note = _weigh(kind, rel, idx, r, paper_start, opener, rows_on_page, mode_hint)
                if kind == "unit" and rel < 1.3:
                    note = LOOSE_UNIT       # read only because it names the unit (classify)
                if w > 0:
                    ck = {"scheme?": "scheme", "numtitle": "chapter", "partchapter": "chapter"}.get(kind, kind)
                    found.append(Clue("heading", w, ck, title, num, note, r.y))
                continue
            # a huge lone number: a chapter opener ("5" over the title)
            if re.fullmatch(r"\d{1,2}", d) and rel >= 2.5 and r.y < 0.3:
                nxt = next((t.readable for t in top if t is not r and len(letters(t.text)) >= 5), "")
                book.add(p.no, Clue("heading", 0.4, "chapter", clean_title(f"{d} {nxt}"), int(d), "big chapter number"))
                continue
            # a big title near the top
            if rel >= 1.6 and r.y < 0.3 and len(letters(d)) >= 5 and best_big is None:
                words = re.findall(r"[A-Za-z]{3,}", r.readable)
                rd = lead_strip(r.readable)
                junk = len(re.sub(r"[A-Za-z0-9 ,&'\-:.()]", "", rd))
                toks = re.findall(r"[A-Za-z]{2,}", rd)
                wordy = sum(1 for t in toks if re.fullmatch(r"[A-Z]?[a-z]+|[A-Z]+", t)) / max(1, len(toks))
                if words and junk <= 0.15 * max(1, len(rd)) and sum(len(w) for w in words) >= 5 \
                        and wordy >= 0.75 and not RE_INNER.search(letters(rd)) and not RE_SUBNUM.match(rd) \
                        and len(cover) < 2 and not _header_seen_before(book, p, r):
                    best_big = (r, rel, idx)
                elif idx <= 1 and RE_BACK_SECTION.match(letters(rd)):
                    if prev is None:
                        prev = _prev_tops(book, p.no)
                    if header_key(r) not in prev:
                        found.append(Clue("heading", 0.45, "chapter", clean_title(r.readable), None,
                                          "back section title"))
        if len(cover) >= 2 and "scheme" not in seen_kinds:
            # a board-style question-paper cover: Series / Set / Roll No. / Q.P. Code
            srow = next((r for r in top[:10] if COVER_MARKS["series"].search(r.dense)), None)
            num = number_in(norm_heading(srow.dense)) if srow is not None else None
            papers = [c for c in found if c.kind == "paper"]
            if papers:
                for c in papers:
                    c.weight = max(c.weight, 0.6)
            else:
                subj = next((clean_title(r.readable) for r in top[:12] if not cover_marks([r])
                             and book.rel(p, r) >= 1.2 and len(letters(r.text)) >= 6
                             and not re.search(r"candidate|answer-?book|printed|check", r.dense)), "")
                title = clean_title(f"Question paper {srow.readable if srow is not None else ''}")
                if subj:
                    title = clean_title(f"{subj} - {title}")
                found.append(Clue("heading", 0.6, "paper", title, num, "question paper cover (series / roll no. / code)"))
                seen_kinds.add("paper")
        if paper_start and not seen_kinds & {"paper", "scheme", "front"}:
            first_rows = top[:6]
            timed = [r for r in first_rows if RE_PAPER_START.match(lead_strip(r.dense))]
            if timed:
                # the paper's name is printed above its "Time allowed" line
                title = next((clean_title(r.readable) for r in first_rows if r.y < timed[0].y
                              and book.rel(p, r) >= 1.2 and len(letters(r.text)) >= 6), "Paper")
                found.append(Clue("heading", 0.45, "paper", title, None, "time allowed / marks at the top"))
        # a page whose title block says "Marking Scheme" is the scheme, even
        # under the same exam title as its paper
        true_scheme = [c for c in found if c.kind == "scheme" and c.note == "marking scheme heading"]
        # 'HINTS & ANSWERS' as the page's first line, the paper's name under
        # it: the answers of that paper, not the paper again
        papers_y = [c.y for c in found if c.kind == "paper" and c.y >= 0]
        true_scheme += [c for c in found if c.kind == "scheme" and c.note.startswith("answers") and papers_y
                        and 0 <= c.y < min(papers_y) and c.y < 0.12
                        and not any(len(letters(t.text)) >= 3 and t.y < c.y - 0.005 for t in p.rows)]
        if true_scheme and any(c.kind == "paper" for c in found):
            pw = max(c.weight for c in found if c.kind == "paper")
            found = [c for c in found if c.kind != "paper"]
            true_scheme[0].weight = max(true_scheme[0].weight, pw)
        for c in found:
            book.add(p.no, c)
        if best_big is not None:
            r, rel, idx = best_big
            if prev is None:
                prev = _prev_tops(book, p.no)
            if header_key(r) not in prev:
                title = r.readable
                nxt = top[idx + 1] if idx + 1 < len(top) else None
                if nxt is not None and book.rel(p, nxt) >= 1.4 and nxt.y - r.y < 0.08:
                    title = f"{title} {nxt.readable}"
                w = 0.3 + (0.1 if rel >= 2.2 else 0) + (0.1 if idx <= 2 else 0)
                # the page's first line, set big and short in capitals: a chapter title
                caps = re.sub(r"[^A-Za-z]", "", r.readable)
                if idx == 0 and r.y < 0.15 and caps.isupper() and len(caps) >= 8 and rel >= 1.7:
                    w += 0.1
                book.add(p.no, Clue("heading", w, "", clean_title(title), None, "big title at the top"))
        if opener:
            book.add(p.no, Clue("heading", 0.3, "chapter", "", None, "chapter-opening words (objectives, overview)"))


def series_pass(book: Book) -> None:
    """Look-alike openers: the same heading line with a number that counts up
    ('Series ARSP/02' ... 'Series ARSP/15', 'Practice Paper-3' ... '-10') at the
    top of pages spread through the book. Each is the first page of one of a
    run of similar papers / chapters, even where the heading alone is weak (a
    recurring title is otherwise taken for an in-chapter heading).

    Running headers are not series: they come back on neighbouring pages, or
    with the same number page after page."""
    groups: list[list] = []            # [signature, [(page, number, title, paperish)]]
    for p in book.pages:
        if p.no in book.contents_pages:
            continue
        top = [r for r in p.top(0.3) if len(letters(r.text)) >= 4][:3]
        used = set()
        for idx, r in enumerate(top):
            d = norm_heading(r.dense)
            if len(d) > 70:
                continue
            num = number_in(d)
            sig = letters(d)[:24]
            if num is None or len(sig) < 5:
                continue
            if idx > 0 and book.rel(p, r) < 1.15:
                continue                   # body text, not a heading
            paperish = bool(RE_PAPER.match(d) or cover_marks([r]))
            if RE_INNER.search(sig) and not paperish:
                continue                   # Example 3, Exercise 2, Worksheet 4: inside a chapter
            g = next((g for g in groups if similar(sig, g[0], 0.8)), None)
            if g is None:
                g = [sig, []]
                groups.append(g)
            if id(g) in used:
                continue
            used.add(id(g))
            g[1].append((p.no, num, clean_title(r.readable), paperish))
    for sig, members in groups:
        if len(members) < 3:
            continue
        pages = [m[0] for m in members]
        nums = [m[1] for m in members]
        gaps = sorted(b - a for a, b in zip(pages, pages[1:]))
        if gaps[len(gaps) // 2] < 3 or min(gaps) < 2:
            continue                       # on neighbouring pages: a running header
        if len(set(nums)) < 0.9 * len(nums):
            continue                       # the same number again and again
        ups = sum(1 for a, b in zip(nums, nums[1:]) if 0 < b - a <= 2)
        if ups < 0.75 * (len(nums) - 1):
            continue                       # numbers must count up, one by one
        paper = sum(1 for m in members if m[3]) >= 0.5 * len(members)
        w = 0.5 if paper else 0.3
        for pno, num, title, _ in members:
            book.add(pno, Clue("series", w, "paper" if paper else "", title, num,
                               f"one of {len(members)} look-alike numbered headings"))
    # Papers whose name the scan cannot read still open alike: "Time allowed /
    # Maximum marks / General instructions" at the top, a few pages apart.
    timed = []
    for p in book.pages:
        if p.no in book.contents_pages:
            continue
        top = [r for r in p.top(0.3) if len(letters(r.text)) >= 4][:4]
        if not any(RE_PAPER_START.match(lead_strip(r.dense)) for r in top):
            continue
        if any(c.source == "heading" and c.kind == "paper" and c.weight >= 0.5 and "time allowed" not in c.note
               for c in book.clues.get(p.no - 1, [])):
            continue          # the instructions page after the paper's own title / cover page
        timed.append(p.no)
    if len(timed) >= 3:
        runs, cur = [], [timed[0]]
        for q in timed[1:]:
            if 2 <= q - cur[-1] <= 40:
                cur.append(q)
            else:
                runs.append(cur)
                cur = [q]
        runs.append(cur)
        for run in runs:
            if len(run) < 3:
                continue
            for pno in run:
                if not any(c.source == "series" for c in book.clues.get(pno, [])):
                    book.add(pno, Clue("series", 0.45, "paper", "", None,
                                       f"one of {len(run)} papers that open alike (time allowed / marks)"))


def _weigh(kind: str, rel: float, idx: int, r: Row, paper_start: bool, opener: bool,
           rows_on_page: int, mode_hint: str | None) -> tuple[float, str]:
    big = rel >= 1.25
    if kind == "paper":
        w = 0.5 + (0.15 if big else 0) + (0.15 if paper_start else 0) + (0.05 if idx <= 2 else 0)
        return min(w, 0.85), "paper heading"
    if kind == "scheme":
        return (0.65 if big or idx <= 2 else 0.5), "marking scheme heading"
    if kind == "scheme?":
        # "Answers", "Solutions", "Hints": only a start inside a paper block (plan decides)
        if len(r.dense) > 45:
            return 0, ""
        return (0.55 if big and len(r.dense) <= 20 else 0.45 if big else 0.3), "answers / solutions heading"
    if kind == "chapter":
        if rel < 1.15 and idx > 1:
            return 0, ""
        w = 0.5 + (0.15 if rel >= 1.4 else 0) + (0.1 if opener else 0)
        return min(w, 0.8), "chapter heading"
    if kind == "numtitle":
        # "4 Money" in a big font: often a chapter, sometimes a big list item
        return (0.55 if rel >= 2.5 or opener else 0.45), "numbered title"
    if kind == "partchapter":
        # at body size it is a line of a syllabus, not a heading
        return (0.5 if rel >= 1.15 else 0), "part and chapter heading"
    if kind == "part":
        # "Part A" at body size is a heading inside a paper or chapter
        w = 0.5 if rel >= 1.4 else 0.3 if rel >= 1.15 else 0
        return w, "part heading"
    if kind == "unit":
        return 0.35, "unit heading"
    if kind == "front":
        return (0.5 if rel >= 1.3 or idx <= 1 else 0), "contents / syllabus heading"
    if kind == "back":
        return (0.5 if rel >= 1.3 else 0), "appendix / index heading"
    return 0, ""


# ---------------------------------------------------------------------------
# contents pages

RE_ENTRY = re.compile(r"^(.*?[A-Za-z].*?)[\s.·…_:" + DASH + r"]*?(?:\b([A-Z]{1,3})\s*[." + DASH + r"]\s*)?"
                      r"\b(\d{1,3}(?:\s?\.\d{1,3}|\.\s?\d{1,3})?)(?:\s*[" + DASH + r"]\s*(?:[A-Z]{1,3}\s*[." + DASH + r"]\s*)?"
                      r"\d{1,3}(?:\.\d{1,3})?)?\s*$")


def _entry_line(text: str) -> str:
    """Repair what OCR does to a contents line's page numbers: '9,1-9,22' and
    '2.1 -2 29' (a dot read as a comma or lost), a dash read as an unknown sign."""
    # an underscore leader ('Paper-4. ._42') is a word sign and hides the number's start
    # (a macron '29\u00af57' is the same lost dash)
    line = re.sub(r"(?<=\d)\s?[\ufffd\u00af]\s?(?=[A-Z]{0,3}\s?\.?\s?\d)", "-", text.replace("_", " "))
    # 'Issue of Shares  Pg. 73 to 88': a range written with 'to' (2.11, the sweep:
    # the END was read as the first page, every chapter 15 pages late)
    # (a joined line keeps no spaces: 'Pg.23to39')
    line = re.sub(r"(?i)(?:\s*\b(?:pg|pp|pgs|page|pages)\.?\s*|\s+)(\d{1,3})\s*to\s*(\d{1,3})\s*$", r"  \1 - \2", line)
    # '74 \u2014 1 24': the end of a page range split in two; a range never ends
    # before it starts, so the two pieces are one number (124)
    m = re.search(r"\b(\d{1,3})(\s*[" + DASH + r"]\s*)(\d)\s(\d{1,2})\s*$", line)
    if m and int(m.group(3)) < int(m.group(1)) <= int(m.group(3) + m.group(4)):
        line = line[:m.start()] + m.group(1) + m.group(2) + m.group(3) + m.group(4)
    # 'PROJECT WORK  P.1 - P.12  I  I': specks at the page edge after a page range
    line = re.sub(r"(\d\s*[" + DASH + r"]\s*(?:[A-Z]{1,3}\s?\.\s?)?\d{1,3}(?:\.\d{1,3})?)(?:\s+[I|l.,'])+\s*$", r"\1", line)
    # "4.1 - 4'54", "2'1 - 2.66", "5.1 '5.42": the dot or the dash of a range of
    # chapter pages read as a stray mark; both ends name the same chapter
    m = re.search(r"(?<![\d.])(\d{1,2})\s?[.,'\u2019;:]\s?(\d{1,3})\s*[" + DASH + r"'\u2019~]+\s*(\d{1,2})\s?"
                  r"[.,'\u2019;:]\s?(\d{1,3})\s*$", line)
    if m and m.group(1) == m.group(3) and int(m.group(2)) < int(m.group(4)):
        line = f"{line[:m.start()]}{m.group(1)}.{m.group(2)} - {m.group(3)}.{m.group(4)}"
    # '4.1  4.26': the dash not read at all; only from a chapter's first page to a later page of it
    line = re.sub(r"(?<![\d.])(\d{1,2})\.1\s+\1\.(\d{1,3})\s*$",
                  lambda m: f"{m.group(1)}.1 - {m.group(1)}.{m.group(2)}" if int(m.group(2)) > 1 else m.group(0), line)
    # 'R;l3 - R.16': the same in a lettered range, a 1 read as l
    m = re.search(r"(?<![A-Za-z])([A-Z]{1,3})\s?[.;:,]\s?([lI|\d]\d{0,2})\s*[" + DASH + r"'\u2019~]+\s*\1\s?[.;:,]\s?"
                  r"([lI|\d]\d{0,2})\s*$", line)
    if m:
        a, b = (re.sub(r"[lI|]", "1", m.group(g)) for g in (2, 3))
        if int(a) <= int(b):
            line = f"{line[:m.start()]}{m.group(1)}.{a} - {m.group(1)}.{b}"
    # 'P.l-P.25', 'PP.I - PP.2': a 1 read as l / I in a lettered page number
    line = re.sub(r"\b([A-Z]{1,3})\s?\.\s?[lI|](?=\s*[" + DASH + r"]|\s*$)", r"\1.1", line)
    # '-P-II' at the end of the line: lettered page 11 read as letters
    line = re.sub(r"(?<![A-Za-z])([A-Z]{1,2})\s?[-.]\s?([lI|]{1,2})\s*$",
                  lambda m: f"{m.group(1)}-{'1' * len(m.group(2))}", line)
    line = re.sub(r"(?<!\d)(\d{1,2})\s?,\s?(\d{1,3})(?=\s*[" + DASH + r"])", _dot, line)
    return re.sub(r"(\b\d{1,2}\.\d{1,3}\s*[" + DASH + r"]\s*)(\d{1,2})\s(\d{1,3})\s*$", r"\1\2.\3", line)


RE_BARE_RANGE = re.compile(r"^\W{0,2}(\d{1,2})\.1\s*[" + DASH + r"]\s*(\d{1,2})\.(\d{1,3})\s*$")


def _range_last(line: str) -> int | None:
    """The last page of a range of chapter pages ('5.1 - 5.42' -> 42) or of
    lettered pages ('R.53 - R.58' -> 58); None for any other entry."""
    m = re.search(r"(?<![\w.])(\d{1,2}|[A-Z]{1,3})\s?\.\s?(\d{1,3})\s*[" + DASH + r"]\s*(\d{1,2}|[A-Z]{1,3})\s?\.\s?"
                  r"(\d{1,3})\s*$", line)
    if m and m.group(1) == m.group(3) and int(m.group(2)) < int(m.group(4)):
        return int(m.group(4))
    return None


def _own_range(line: str) -> tuple[str, int, int] | None:
    """A range in page numbers of the section's own, with two letters or more ('P.E.1-P.E.76', which
    RE_ENTRY reads as page 76 of a series E): (letters, first, last), else None. A letter read wrong
    at one end ('P.8.29-P.8.76') does no harm: the list prints the same letters twice."""
    m = re.search(r"(?<![\w.])((?:[A-Z]\s?\.\s?)(?:[A-Z0-9]\s?\.\s?){1,2})([lI|]|\d{1,3})\s*[" + DASH
                  + r"]\s*((?:[A-Z]\s?\.\s?)(?:[A-Z0-9]\s?\.\s?){1,2})(\d{1,3})\s*$", line)
    if not m or m.group(1).count(".") != m.group(3).count("."):
        return None
    first, last = int(re.sub(r"[lI|]", "1", m.group(2))), int(m.group(4))
    return (re.sub(r"\s", "", m.group(1)), first, last) if first < last else None


def find_contents_candidates(book: Book, front_span: int) -> list[int]:
    """Pages that may be a contents list (to be read whole when picture-only)."""
    out = []
    for p in book.pages:
        top = p.top(0.3)
        word = any(RE_CONTENTS_WORD.match(lead_strip(r.dense)) and len(letters(r.text)) <= 25 for r in top)
        if word or p.no <= front_span:
            out.append(p.no)
            if word and p.no + 1 <= book.n:
                out.append(p.no + 1)
    return sorted(set(out))


def _dot(m: re.Match) -> str:
    return f"{m.group(1)}.{m.group(2)}"


def _own_topics(book: Book, p: Page, found: list[dict]) -> bool:
    """The page is inside a chapter by the book's own page numbers ('8.1 ... 8.160') and its list is
    of that chapter's topics only ('Learning Objectives: Types of Companies 8.3 ...'): an opener, not
    a contents page. Taken for one, a whole chapter was lost in the front matter (1 Jan 2027)."""
    at = book.chapter_of(p.no)
    own = [e for e in found if "." in e["num"] and not e["series"]]
    return at is not None and 5 * len(own) >= 4 * len(found) and all(int(e["num"].split(".")[0]) == at[0] for e in own)


def page_entries(book: Book, p: Page, known: set[int], need_word: bool = False) -> tuple[list[dict], bool]:
    """(the entries read on the page, is it a contents list?). `known`: the
    contents pages found so far (a list runs on over the next page).
    need_word: only a page that says 'Contents' (or follows one that does)."""
    front_span = book.front_span
    rows = p.rows
    has_word = any(RE_CONTENTS_WORD.match(lead_strip(r.dense)) and len(letters(r.text)) <= 25
                   for r in rows if r.y < 0.3)
    if not has_word and p.no > front_span and p.no - 1 not in known:
        return [], False
    if need_word and not has_word and p.no - 1 not in known:
        return [], False
    found = []
    pending = ""
    breaks = set()      # a Part heading before found[i]: its numbers may start again
    for r in rows:
        if part_label(r.readable):
            breaks.add(len(found))
        line = _entry_line(r.readable)
        m = RE_ENTRY.match(line)
        bare = None if m else RE_BARE_RANGE.match(line)
        if bare and bare.group(1) == bare.group(2) and found and "." in found[-1]["num"]:
            # '6.1 - 6.64' alone, between entries printed the same way: the
            # line's name was not read, its chapter and pages were
            found.append({"title": f"Chapter {bare.group(1)}", "series": "", "num": f"{bare.group(1)}.1",
                          "page": p.no, "y": r.y, "dash": True, "end": None, "last": int(bare.group(3)), "nameless": True})
            pending = ""
            continue
        if not m:
            rd = r.readable.strip()
            pending = rd if re.match(r"^\W{0,3}\d{1,2}\s*\.", rd) and len(rd) < 90 else ""
            continue
        title = lead_strip(m.group(1)).strip(" .-:")
        if pending and not re.match(r"^\d", title):
            title = f"{lead_strip(pending)} {title}"
        pending = ""
        numbered = re.match(r"^\d{1,2}\s*[.)]", title) and len(letters(title)) >= 4
        # a one-word title with a page range ('Poverty 70-85') is a contents
        # line: a range of pages is what a contents list prints
        ranged = bool(re.search(r"\d\s*[" + DASH + r"]\s*\d{1,3}\s*$", line)) \
            and re.fullmatch(r"[A-Za-z][A-Za-z ,&'-]*[a-z]", title.strip()) and len(letters(title)) >= 5
        if not numbered and not ranged and (len(letters(title)) < 8 and not re.search(r"[A-Za-z]{3,}\W+\w*\d", title)
                             or len(re.findall(r"[A-Za-z]{2,}", title)) < 2 and len(letters(title)) < 10):
            continue
        num = m.group(3).replace(" ", "")
        rng = re.search(r"[" + DASH + r"]\s*(\d{1,2})\.\d{1,3}\s*$", line)
        if "." not in num and rng:
            num = f"{rng.group(1)}.1"     # "Ledger 9,1-9.22": chapter 9 starts at 9.1
        found.append({"title": title, "series": (m.group(2) or "").lower(), "num": num, "page": p.no,
                      "y": r.y, "dash": bool(re.search(r"\d\s*[" + DASH + r"]\s*\d{1,3}\s*$", line)),
                      "end": int(rng_end.group(1)) if (rng_end := re.search(r"\d\s*[" + DASH + r"]\s*(\d{1,3})\s*$",
                                                                              line)) else None,
                      "last": _range_last(line), "own": _own_range(line)})
    # "Topper's Sheet ... 25 44": a page range whose dash the scan lost; the
    # entry starts on the first number (only where the list gives ranges)
    if sum(1 for f in found if f["dash"]) >= 2:
        prev = prev_end = 0
        for f in found:
            mm = re.match(r"^(.*?[A-Za-z)].*?)[\s.·…_]+(\d{1,3})$", f["title"])
            if not f["dash"] and mm and "." not in f["num"] and 0 < int(f["num"]) - int(mm.group(2)) <= 150:
                first = int(mm.group(2))
                # "Sample Paper 2 15" is paper 2 on page 15; a range goes on
                # from where the entry before it ended
                numbered = re.search(r"(?i)(paper|chapter|unit|part|test|set|no\.?|project)\W*$", mm.group(1))
                if first == prev_end + 1 or (first >= prev and not numbered):
                    f["end"] = int(f["num"])
                    f["title"], f["num"] = mm.group(1).strip(" .-:"), mm.group(2)
            if "." not in f["num"]:
                prev = int(f["num"])
            prev_end = f.get("end") or 0
    # 1.12 comes after 1.6: dotted numbers compare chapter first, then page
    nums = [(int(f["num"].split(".")[0]) * 1000 + int(f["num"].split(".")[1]) if "." in f["num"]
             else int(f["num"])) / (1000 if "." in f["num"] else 1)
            + (1000 * (ord(f["series"][0]) - 96) if f["series"] else 0) for f in found]
    # a new lettered series (P.1, SP.1, QP.1 after chapter pages) starts its own order
    increasing = sum(1 for i, (a, b) in enumerate(zip(nums, nums[1:]), 1)
                     if b > a or i in breaks or found[i]["series"] != found[i - 1]["series"])
    texty = sum(1 for r in rows if len(letters(r.text)) >= 4)
    plain = sorted(int(float(x)) for x in nums if x < 1000)
    spread = plain[-1] - plain[0] if plain else 0
    page_like = (spread >= 15 or any(x >= 1000 for x in nums) or any("." in f["num"] for f in found)) \
        and len(found) >= 0.35 * texty
    ok_order = len(found) >= 2 and increasing >= 0.7 * (len(found) - 1)
    is_contents = (has_word and len(found) >= 3 and ok_order) or \
        (p.no <= front_span and len(found) >= 5 and page_like and ok_order) or \
        (p.no - 1 in known and len(found) >= 3 and ok_order
         and len(found) >= 0.25 * texty)
    return found, bool(is_contents) and not _own_topics(book, p, found)


def _ends_for_starts(entries: list[dict]) -> None:
    """'1. Financial Statements  1.76', the '1.1 -' of its range printed on the next line: the page read is
    the chapter's LAST one, and the chapter was lost as a topic inside chapter 1 (1 Jan 2027). Only where
    the entry has the chapter's own number and the list names that chapter once: a list of topics
    ('3. Nature of Goods  3.5') names it several times."""
    of = Counter(e["num"].split(".")[0] for e in entries if "." in e["num"] and not e["series"])
    for e in entries:
        c, _, k = e["num"].partition(".")
        m = re.match(r"^\W{0,2}(\d{1,2})\s*[.)]", e["title"])
        if k and int(k) > 1 and not e["series"] and not e["dash"] and m and m.group(1) == c and of[c] == 1 and len(of) >= 3:
            e["num"], e["last"], e["dash"] = f"{c}.1", int(k), True
            if "(" not in e["title"]:      # what was read of the '18.1 -' is no part of the name: '... Proprietorship 18)'
                e["title"] = re.sub(rf"\s+{c}\s*[).\-–]+\s*$", "", e["title"])


def contents_pass(book: Book, front_span: int) -> None:
    entries = []
    for p in book.pages:
        if not p.full or not p.rows:
            continue
        found, is_contents = page_entries(book, p, book.contents_pages)
        if not is_contents:
            continue
        book.contents_pages.add(p.no)
        # the contents page's own footer 'Page 5 of 116' is not an entry
        # ('Page 5 of' at page 116: a one-page chapter at the end, 2.12)
        entries.extend(e for e in found if not RE_FOOTER_ENTRY.match(dense(e["title"])))
    dotted_share = sum(1 for e in entries if "." in e["num"]) / max(1, len(entries))
    if dotted_share >= 0.6:
        # a stray plain number is a misread; a lettered series (P.1, A.3) is not
        entries = [e for e in entries if "." in e["num"] or e["series"]]
        _ends_for_starts(entries)
    book.entries = entries


def _restart_runs(book: Book) -> list[tuple[int, int, int, int]]:
    """Plain printed numbering that starts again (each Part from page 1):
    [(offset printed->PDF, lowest printed, highest printed, folios read)] for
    every offset that at least four folios agree on, when two of them reuse
    the same printed numbers. A short Part (a 3-page chapter) gives fewer
    folios: a run of 2-3 numbered from 1, on consecutive pages that no longer
    run covers, counts too (its entries are then marked as resting on few
    page numbers). [] for a book numbered in one run."""
    by_off: dict[int, list[int]] = defaultdict(list)
    for ser, pr, pdf in book.folios:
        if not ser:
            by_off[pdf - pr].append(pr)
    long_ = [(off, min(prs), max(prs), len(prs)) for off, prs in by_off.items() if len(prs) >= 4]
    spans = [(lo + off, hi + off) for off, lo, hi, _ in long_]
    short = [(off, min(prs), max(prs), len(set(prs))) for off, prs in by_off.items()
             if 2 <= len(set(prs)) < 4 and min(prs) == 1 and max(prs) - min(prs) + 1 == len(set(prs))
             and not any(a <= max(prs) + off and min(prs) + off <= b for a, b in spans)]
    runs = sorted(long_ + short, key=lambda r: r[0])
    reuse = any(a[1] <= b[2] and b[1] <= a[2] and abs(a[0] - b[0]) > 5
                for i, a in enumerate(long_) for b in long_[i + 1:])
    return runs if reuse else []


def _numbered_once(book: Book, front: list[int]) -> bool:
    """Parts, but one numbering through the whole book: the list's page numbers never fall, and half
    the page numbers read or more agree on one offset. A handful of misread ones looked like a Part
    that starts again, and put chapter 1 on page 91 for page 8, after chapter 3 (1 Jan 2027)."""
    nums = [int(e["num"]) for e in book.entries if not e["series"] and e["num"].isdigit() and e["page"] in front]
    offs = Counter(pdf - pr for ser, pr, pdf in book.folios if not ser)
    return len(nums) >= 4 and all(a <= b for a, b in zip(nums, nums[1:])) \
        and bool(offs) and 2 * offs.most_common(1)[0][1] >= sum(offs.values())


RE_SERIAL = re.compile(r"^\W{0,2}\d{1,2}\s*[.)]?\s+(?=\D)")
RE_UNIT_WORDS = re.compile(r"(?i)^\W*(?:unit|chapter|chap|ch|lesson|module)\W{0,3}(?:\d{1,2}|[ivxl]{1,4})\b\W*")


def _stems(title: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[a-z]{5,}", RE_UNIT_WORDS.sub("", title).lower())}


def _own_heading_page(book: Book, title: str, after: int) -> int | None:
    """The one page after the contents whose own heading names this entry's unit
    or chapter: the same number and the same name ('UNIT-3: DETERMINATION OF
    EQUILIBRIUM INCOME' listed; 'UNIT 3: DETERMINATION OF INCOME AND EMPLOYMENT'
    printed). For books joined from pieces whose printed page numbers restart
    (2.11, found by the sweep: the list's numbers put units 3-5 eleven pages
    early and units 1-2 nowhere). None unless exactly one page qualifies."""
    rest = RE_SERIAL.sub("", title)
    hit = classify(dense(rest), rest, 1.3)
    kinds: tuple[str, ...]
    if hit and hit[0] in ("unit", "chapter") and hit[1] is not None:
        kinds, num = (hit[0],), hit[1]
    else:
        # '6. Company Accounts - Issue of Shares Pg. 73': a list that numbers its
        # units without the word; the page prints 'UNIT -6 Company Accounts ...'
        m = RE_SERIAL.match(title)
        if not m or hit:
            return None
        kinds, num = ("unit", "chapter"), int(re.search(r"\d+", m.group(0)).group(0))
    rest = re.sub(r"(?i)\s*\bp(?:g|age)?s?\.?\s*\d.*$", "", rest)      # 'Pg. 73 to'
    hit = (kinds, num)
    mine = _stems(rest)
    if not mine:
        return None
    pages = set()
    for no, clues in book.clues.items():
        if no <= after or no in book.contents_pages:
            continue
        for c in clues:
            if c.source == "heading" and c.kind in hit[0] and c.number == hit[1]:
                theirs = _stems(c.title)
                if len(mine & theirs) >= min(2, len(mine), len(theirs)) and theirs:
                    pages.add(no)
    return pages.pop() if len(pages) == 1 else None


def _named_near(book: Book, title: str, page: int) -> bool:
    """A heading or running header on the page (or the one either side) shares
    the entry's name: the list's page number is right there."""
    rest = re.sub(r"(?i)\s*\bp(?:g|age)?s?\.?\s*\d.*$", "", RE_SERIAL.sub("", title))
    mine = _stems(rest)
    if not mine:
        return False
    need = min(2, len(mine))
    for no in (page - 1, page, page + 1):
        for c in book.clues.get(no, ()):
            if c.source in ("heading", "header"):
                # glued words ('ibaccountingforpartnershipfirms') still name it
                glued = re.sub(r"[^a-z]", "", (c.title or "").lower())
                if sum(w in glued for w in mine) >= need:
                    return True
    return False


def map_contents(book: Book) -> None:
    """Turn contents entries into clues on the PDF pages they point to."""
    if not book.entries:
        return
    after = max(book.contents_pages) if book.contents_pages else 0
    front = [c for c in book.contents_pages if c <= max(30, book.n // 10)]
    after = max(front) if front else 0
    mapped = 0
    pending: list[tuple[dict, int, Clue]] = []
    # one book numbers its pages in one run: an entry whose offset strays far
    # from the others found a page number of a paper that restarts at 1
    offs = []
    for e in book.entries:
        if "." not in e["num"] and e["num"].isdigit():
            t, _ = map_printed(book, e["series"], int(e["num"]))
            if t is not None:
                offs.append((e["series"], t - int(e["num"])))
    med: dict[str, int] = {}
    for ser in {s for s, _ in offs}:
        vals = sorted(o for s, o in offs if s == ser)
        if len(vals) >= 4:
            med[ser] = vals[len(vals) // 2]
    runs = _restart_runs(book) if len(book.part_heads) >= 2 and not _numbered_once(book, front) else []
    prev_plain = 0
    cur_part, cur_off = "", None
    for e in book.entries:
        title = clean_title(re.sub(r"\s+", " ", e["title"]))
        d = dense(title)
        hit = classify(d, title, 1.3)
        kind = hit[0].rstrip("?").replace("numtitle", "chapter") if hit else ""
        numm = re.match(r"^\W{0,2}(\d{1,2})\s*[.)]?\s", title)
        cnum = int(numm.group(1)) if numm else (hit[1] if hit else None)
        target, votes = None, 0
        home = None if e.get("fit") else _own_heading_page(book, title, after)
        if e.get("fit"):
            target, votes = e["fit"], 3       # the whole list was fitted to the book (ranges.py)
        elif "." in e["num"]:
            c, k = (int(x) for x in e["num"].split("."))
            if c in book.dotted:
                target, votes = book.dotted[c] + (k - 1), 3
                cnum = cnum or c
        else:
            target, votes = map_printed(book, e["series"], int(e["num"]))
            m = med.get(e["series"])
            pick = None
            if runs and not e["series"] and e["page"] in front:
                # Parts that number their pages from 1 each: a printed page
                # number exists once per Part; the entry is on the first
                # numbering run that puts it after the entry above it
                num = int(e["num"])
                cands = sorted((num + off, cnt, off) for off, lo, hi, cnt in runs if lo - 20 <= num <= hi + 20)
                part = e.get("part", "")
                if part and cur_off is not None:
                    # one Part keeps one numbering run; the next Part (its
                    # numbers start again) moves on to a later run, never back
                    if part == cur_part:
                        pick = next((c for c in cands if c[2] == cur_off), None)
                    else:
                        pick = next((c for c in sorted(cands, key=lambda c: c[2]) if c[2] > cur_off), None)
                if pick is None:
                    pick = next((c for c in cands if c[0] >= prev_plain), None)
            if pick is not None:
                target, votes = pick[0], 3 if pick[1] >= 4 else 2
                cur_part, cur_off = e.get("part", ""), pick[2]
                e["few_folios"] = pick[1] < 4
            elif target is not None and m is not None and abs(target - int(e["num"]) - m) > 10 \
                    and not _one_run_holds(book, e["series"], int(e["num"]), target - int(e["num"])):
                target = int(e["num"]) + m
                votes = 3 if any(s == e["series"] and pdf == target for s, _, pdf in book.folios) else 1
        if home is not None and home != target and "." not in e["num"] \
                and not (target and _named_near(book, title, target)):
            # its own numbered heading, printed once in the book, where the
            # list's page number lands on a page that does not name it
            target, votes = home, 3
        if target is None or not (1 <= target <= book.n) or target <= after or target in book.contents_pages:
            e["pdf"] = None
            continue
        e["pdf"] = target
        if "." not in e["num"] and not e["series"]:
            prev_plain = target
        mapped += 1
        w = 0.5 if votes >= 3 else 0.35
        pending.append((e, target, Clue("contents", w, kind, title, cnum, f"contents: '{title[:40]}'")))
        # the title itself printed on the mapped page (or one near it)
        tk = letters(re.sub(r"^\W*\d{1,2}\s*[.)]?\s*", "", title))[:40]
        if len(tk) >= 6 and not e.get("nameless"):     # "Chapter 6" stands in for a name never read
            for q in (target, target - 1, target + 1, target - 2, target + 2):
                if q != target and (book.chapter_of(q) or (0, 1))[1] > 1:
                    continue      # the page number says it is inside a chapter: the title is its running header
                if q != target and _title_is_header(book, q, tk):
                    continue      # a block's name ('Twenty-Twenty Chapterwise Practical Questions') heading its pages
                if 1 <= q <= book.n and q not in book.contents_pages and (
                        _title_on_page(book, book.page(q), tk)
                        or (q == target and book.page(q).rows and prints_title(book.page(q).rows, tk, 0.5)
                            and not _running_line(book.page(q).rows[0], 1.0))):
                    pending.append((e, q, Clue("contents", 0.35, kind, title, cnum, TITLE_PRINTED)))
                    break
        e["cnum"] = cnum
    dropped = _out_of_order(book) | _dips(book)
    if dropped:
        mapped -= len(dropped)
        pending = [x for x in pending if id(x[0]) not in dropped]
        book.notes.append(f"contents: {len(dropped)} entries dropped, their page numbers break the "
                          "order of the chapters' numbers (misread)")
    # Entries that sit INSIDE a chapter are not starts: numbered sub-sections
    # ("2.3 Presentation of Data") and the list a project or a paper prints of
    # its own parts (a contents page bound mid-book whose entries all point a
    # few pages after it).
    limit = max(30, book.n // 10)
    inner = set()
    for cp in {e["page"] for e in book.entries if e["page"] > limit}:
        targets = [e["pdf"] for e in book.entries if e["page"] == cp and e.get("pdf")]
        if targets and all(cp < t <= cp + 40 for t in targets):
            inner.add(cp)
    # a second list printed inside one section of the first list, all its
    # entries before that list's next entry: the parts of that section (a
    # 'Concept Maps' section's own index of its maps)
    # (not where the second list names chapters, or the section around it is a
    # Unit or Part: a Unit's own list of its chapters keeps them as starts)
    cps = sorted({e["page"] for e in book.entries})
    for cp in cps[1:]:
        own = [e for e in book.entries if e["page"] == cp and e.get("pdf")]
        targets = [e["pdf"] for e in own]
        outer = sorted(((e["pdf"], i) for i, e in enumerate(book.entries) if e["page"] < cp and e.get("pdf")))
        if len(targets) < 2 or len(outer) < 2 \
                or 2 * sum(1 for e in own if _entry_kind(e) == "chapter") >= len(own):
            continue
        for (a, ia), (b, ib) in zip(outer, outer[1:]):
            if a - 3 <= cp < b and a <= min(targets) and max(targets) < b:
                # the outer entries from a up to b (by printed number, mapped or not)
                lo, hi = _num_of(book.entries[ia]), _num_of(book.entries[ib])
                around = [x for x in book.entries if x["page"] < cp and lo is not None and hi is not None
                          and (n := _num_of(x)) is not None and lo <= n < hi] or [book.entries[ia]]
                if not any(_entry_kind(x) in ("unit", "part") for x in around):
                    inner.add(cp)
                break
    for e in book.entries:
        # numbering by chapter (c.1, c.2 ...) begins every chapter on c.1: an
        # entry on c.5 is a topic inside chapter c ("3. Nature of Goods  1.3")
        sub_page = "." in e["num"] and int(e["num"].split(".")[1]) > 1
        e["inside"] = bool(RE_SUBNUM.match(clean_title(e["title"]))) or e["page"] in inner or sub_page
    nested = _nested_entries(book.entries)
    for e in book.entries:
        if id(e) in nested:
            e["inside"] = True
    if nested:
        book.notes.append(f"contents: {len(nested)} entries are a chapter's own parts (inside a chapter's "
                          "page range, or a title repeated under every chapter)")
    for e, q, clue in pending:
        if not e["inside"]:
            book.add(q, clue)
    if inner:
        book.notes.append(f"contents pages {sorted(inner)} list the parts of one section, not chapters")
    filled = _fill_gaps(book)
    book.notes.append(f"contents: {len(book.entries)} entries, {mapped} mapped to pages"
                      + (f", {filled} placed by their heading" if filled else ""))


def _one_run_holds(book: Book, series: str, num: int, off: int) -> bool:
    """The printed page number lies inside one run of printed numbering (the
    pages read with this offset span it) and inside no other run: the number
    is printed once in the book, so its page is known even though the offset
    differs from the book's usual one (a PDF that leaves a chapter out)."""
    runs: dict[int, list[int]] = {}
    for ser, pr, pdf in book.folios:
        if ser == series:
            runs.setdefault(pdf - pr, []).append(pr)
    own = runs.get(off, [])
    if len(own) < 5 or not min(own) <= num <= max(own):
        return False
    return not any(o != off and len(prs) >= 2 and min(prs) <= num <= max(prs) for o, prs in runs.items())


def _out_of_order(book: Book) -> set[int]:
    """ids of mapped contents entries whose chapter number and page disagree
    with most of the others ('12. Consumer Protection ... 17' mapped before
    chapter 5): a misread page number. Only where the chapters are numbered
    once through the book (numbers that repeat restart per Part: skipped)."""
    items = [(e, e["cnum"], e["pdf"]) for e in book.entries
             if e.get("pdf") and e.get("cnum") is not None and not e["series"] and "." not in e["num"]]
    nums = [c for _, c, _ in items]
    if len(items) < 4 or len(set(nums)) != len(nums) or book.part_heads:
        return set()
    out = set()
    for e, c, t in items:
        comparable = [(c2, t2) for e2, c2, t2 in items if e2 is not e and t2 != t]
        bad = sum(1 for c2, t2 in comparable if (c - c2) * (t - t2) < 0)
        if len(comparable) >= 3 and bad * 2 > len(comparable):
            out.add(id(e))
    for e in book.entries:
        if id(e) in out:
            e["pdf"] = None
    return out


def _dips(book: Book) -> set[int]:
    """ids of mapped contents entries whose page falls outside the order of the
    two entries listed on either side of them, while those two agree with each
    other ('Sample Paper 3 ... 54', 'Sample Paper 4' with its range lost and
    the paper's own number read as the page, 'Sample Paper 5 ... 69'): a
    misread page number. A contents list runs in page order. Only an entry
    that lost the page range its neighbours print (its lone number is then
    more likely the item's own number than its page), or one that points
    before the three entries above it."""
    items = [e for e in book.entries if e.get("pdf")]
    out = set()
    for a, e, b in zip(items, items[1:], items[2:]):
        if a["page"] == e["page"] == b["page"] and a["pdf"] < b["pdf"] and not a["pdf"] <= e["pdf"] <= b["pdf"] \
                and a.get("end") and b.get("end") and not e.get("end"):
            out.add(id(e))
    # '12. Balance of Payments ... ~9' (249 half read) after '11. ... 231': it falls before
    # the three entries listed above it, which agree with each other and with the next one
    for i in range(3, len(items) - 1):
        e, b, above = items[i], items[i + 1], items[i - 3:i]
        if all(x["page"] == e["page"] for x in (*above, b)) and e["pdf"] < above[0]["pdf"] \
                and above[0]["pdf"] < above[1]["pdf"] < above[2]["pdf"] <= b["pdf"]:
            out.add(id(e))
    for e in items:
        if id(e) in out:
            e["pdf"] = None
    return out


def _nested_entries(entries: list[dict]) -> set[int]:
    """ids of contents entries that are a chapter's own parts, not chapters:
      - listed under an entry that prints a page RANGE ('Chapter 1 ... 8-28')
        and pointing inside that range, with no range of their own ('Objective
        Questions 16'): the list shows the chapter and what is in it;
      - a title the list repeats three times or more ('Self Assessment Test'
        under every chapter): a part every chapter has. Numbered papers differ
        by their numbers, and answers blocks are left to the paper rules."""
    out: set[int] = set()

    def plain(e: dict) -> bool:
        return not e["series"] and e["num"].isdigit()

    parent = None
    parents = 0
    for e in entries:
        kind = _entry_kind(e)
        if plain(e) and e.get("end") and e["end"] > int(e["num"]) and kind in ("", "chapter"):
            parent = e
            parents += 1
            continue
        if e.get("end") or kind != "":
            parent = None if kind else parent
            continue
        if parent is not None and plain(e) and int(parent["num"]) < int(e["num"]) <= parent["end"]:
            out.add(id(e))
    if parents < 2:
        out.clear()       # one ranged line is not a pattern

    def key(e: dict) -> tuple[str, tuple[str, ...]]:
        t = clean_title(e["title"])
        return letters(t), tuple(re.findall(r"\d+", t))

    keys = [(e, key(e)) for e in entries if _entry_kind(e) not in ("paper", "scheme")]
    for e, (k, digits) in keys:
        if len(k) < 6:
            continue
        same = sum(1 for _, (k2, d2) in keys if d2 == digits and len(k2) >= 6 and
                   (k2 == k or (abs(len(k2) - len(k)) <= 3 and similar(k, k2, 0.85))))
        if same >= 3:
            out.add(id(e))
    return out


def _fill_gaps(book: Book) -> int:
    """Entries whose page number could not be mapped (misread) still say that
    chapters exist between their mapped neighbours. If the pages between carry
    exactly as many clear titles as there are such entries, they are matched
    in order; with more titles, by title likeness."""
    es = book.entries
    filled = 0
    i = 0
    while i < len(es):
        if es[i].get("pdf"):
            i += 1
            continue
        j = i
        while j < len(es) and not es[j].get("pdf"):
            j += 1
        span = es[i:j]
        group = [e for e in span if _entry_kind(e) in ("", "chapter") and not e.get("inside")]
        lo = next((es[k]["pdf"] for k in range(i - 1, -1, -1) if es[k].get("pdf")), None)
        hi = es[j]["pdf"] if j < len(es) else None
        i = j
        if not group or lo is None or hi is None or hi - lo < 4:
            continue
        cands = []
        first = lo + 2
        if len(group) == len(span):
            # these entries are chapters, so they come after the papers on the way
            papers = [q for q in range(lo, hi) if any(c.kind in ("paper", "scheme") and c.weight >= 0.45
                                                       for c in book.clues.get(q, []))]
            if papers:
                first = max(first, papers[-1] + 2)
        for q in range(first, hi - 1):
            cl = book.clues.get(q, [])
            if any(c.kind in ("paper", "scheme") and c.weight >= 0.45 for c in cl) or q in book.contents_pages:
                continue
            ws = [c for c in cl if c.source == "heading" and c.weight >= 0.45 and c.kind in ("", "chapter")]
            if ws:
                cands.append((q, ws))
        if not cands:
            continue
        if len(cands) == len(group):
            pairs = list(zip(group, [q for q, _ in cands]))
        else:
            pairs = []
            last = lo
            for e in group:
                tk = _title_key(e["title"])
                best = max(((max(difflib.SequenceMatcher(None, tk, letters(c.title)[:40]).ratio() for c in ws), q)
                            for q, ws in cands if q > last), default=(0, None))
                if best[1] is not None and best[0] >= 0.6:
                    pairs.append((e, best[1]))
                    last = best[1]
        for e, q in pairs:
            title = clean_title(e["title"])
            book.add(q, Clue("contents", 0.4, _entry_kind(e), title, None, "contents entry placed by its heading"))
            e["pdf"] = q
            filled += 1
    # entries after the last one that mapped (page numbers of a back part that
    # could not be read): placed only where their own title is printed big at
    # the top of a later page
    last = max((e["pdf"] for e in es if e.get("pdf")), default=None)
    k = len(es)
    while k and not es[k - 1].get("pdf"):
        k -= 1
    if last is not None:
        lo = last + 2
        for e in es[k:]:
            if e.get("inside") or _entry_kind(e) not in ("", "chapter"):
                continue
            tk = _title_key(re.sub(r"(?i)^\W*(?:project|chapter|unit|part)\W*[0-9lI]{1,2}\W*", "", e["title"]))
            if len(tk) < 10:
                continue
            for q in range(lo, book.n + 1):
                ws = [c for c in book.clues.get(q, []) if c.source == "heading" and c.weight >= 0.4
                      and c.kind in ("", "chapter") and len(letters(c.title)) >= 10]
                if any(letters(c.title)[:40] in tk or tk in letters(c.title) or
                       difflib.SequenceMatcher(None, tk, letters(c.title)[:40]).ratio() >= 0.8 for c in ws):
                    book.add(q, Clue("contents", 0.4, _entry_kind(e), clean_title(e["title"]), None,
                                     "contents entry placed by its heading"))
                    e["pdf"] = q
                    filled += 1
                    lo = q + 2
                    break
    return filled


def listed_spans(book: Book) -> list[tuple[int, int, dict]]:
    """(first, last, entry) for the sections whose page range the contents
    list prints in chapter or lettered pages ('5.1 - 5.42', 'R.53 - R.58'):
    the PDF pages they cover."""
    out = []
    for e in book.entries:
        first, last = e.get("pdf"), e.get("last")
        k = int(e["num"].split(".")[-1])
        if e.get("own"):
            _, k, last = e["own"]
        if first and last and not e.get("inside"):
            end = min(book.n, first + last - k)
            # a range read too long never runs into the next listed section
            nxt = min((x["pdf"] for x in book.entries if x.get("pdf") and not x.get("inside") and x["pdf"] > first),
                      default=book.n + 1)
            out.append((first, min(end, nxt - 1), e))
    return out


def _num_of(e: dict) -> int | None:
    """An entry's printed page number, where it is a plain number."""
    return int(e["num"]) if e["num"].isdigit() else None


def _entry_kind(e: dict) -> str:
    title = clean_title(e["title"])
    hit = classify(dense(title), title, 1.3)
    return hit[0].rstrip("?").replace("numtitle", "chapter") if hit else ""


def _title_key(title: str) -> str:
    return letters(re.sub(r"^\W*\d{1,2}\s*[.)]?\s*", "", clean_title(title)))[:40]


def fold(s: str) -> str:
    """Letters that look alike in print, made one: 'lntroduction' is 'Introduction'."""
    return letters(s).replace("i", "l").replace("j", "l")


def prints_title(rows: list[Row], key: str, limit: float = 0.6) -> bool:
    """The title is printed in the upper part of the page, over one line or
    several ('Meaning, Scope / and Importance / of Statistics')."""
    key = fold(key)
    if len(key) < 5:
        return False
    parts = [fold(r.text) for r in rows if r.y < limit]
    parts = [p for p in parts if p]
    for i in range(len(parts)):
        run = ""
        for p in parts[i:i + 4]:
            run += p
            if len(run) > 1.4 * len(key) + 8:
                break
            if key == run or (len(key) >= 8 and len(run) >= 0.8 * len(key) and similar(key, run, 0.85)):
                return True
    return False


def _title_on_page(book: Book, p: Page, tk: str) -> bool:
    for r in p.top(0.45):
        s = letters(r.text)
        if len(s) < 5 or _running_line(r, book.rel(p, r)):   # 'Employment ... 7.3' heads every page
            continue
        if tk in s and len(tk) >= 0.5 * len(s):
            return True
        if s in tk and len(s) >= 0.75 * len(tk):
            return True
        if abs(len(s) - len(tk)) <= 0.25 * len(tk) and similar(s, tk, 0.8):
            return True
    return False


# ---------------------------------------------------------------------------
# bookmarks

def bookmark_entries(doc: pymupdf.Document) -> tuple[list[dict], str]:
    """Usable outline entries, or [] with the reason they were not trusted."""
    try:
        toc = doc.get_toc()
    except Exception:
        return [], "the outline could not be read"
    n = doc.page_count
    if not toc:
        return [], "no bookmarks"
    # an outline deeper than its chapters is cut to its chapter level first: its
    # topics made it look like a bookmark per page, and it was thrown away whole
    def per_page(t: list) -> bool:
        pages = [e[2] for e in t if e[2] >= 1]
        return len(t) > max(6, n / 3) or len(set(pages)) > max(6, n / 3)

    whole = toc
    depth = chapter_depth(toc)
    if depth:
        toc = _fold_back_entries(cut_to_chapters(toc))
        # a book of papers its outline lists paper by paper is read well from its
        # pages (the papers' headings): it keeps that reading (a syllabus's Units
        # in its outline became pieces)
        papers = [e for e in toc if e[0] == depth and (classify(dense(e[1]), e[1], 1.3) or ("",))[0]
                  .rstrip("?") in ("paper", "scheme")]
        usable = sum(1 for e in toc if 1 <= e[2] <= n)
        if per_page(whole) and (len(papers) >= 0.5 * sum(1 for e in toc if e[0] == depth) or usable < 3):
            toc = whole     # (or an outline of file names, with no pages to give: read as before)
    if per_page(toc):
        return [], f"{len(toc)} bookmarks for {n} pages (one per page), ignored"
    generic = sum(1 for e in toc if re.search(r"(page|pg|p)[_ ]?\d+\s*$", e[1].strip().lower()))
    if generic > len(toc) / 2:
        return [], "bookmarks are page names, ignored"
    leaves = []
    for i, (lvl, title, page, *_) in enumerate(toc):
        if page < 1 or page > n:
            continue
        if re.fullmatch(r"\W*(?:untitled\W*\d*)?\W*", title, re.I):
            continue    # an entry with no name ('Untitled' p93 between p60 and p84) names nothing
        nxt_lvl = toc[i + 1][0] if i + 1 < len(toc) else 0
        group = nxt_lvl > lvl and i + 1 < len(toc)
        if group and toc[i + 1][2] - page <= 0:
            continue  # a group whose first child starts on the same page
        leaves.append({"title": clean_title(title.replace("¤", "").replace("●", "")), "page": page,
                       "level": lvl, "group": group and toc[i + 1][2] - page == 1})
    leaves = _chapters_over_topics(toc, leaves, n)
    order = [e["page"] for e in leaves]
    back = sum(1 for a, b in zip(order, order[1:]) if b < a)
    if back > max(1, len(order) // 8):
        return [], "bookmarks are out of order, ignored"
    # the one or two allowed backward steps are dropped, never used: an entry that points
    # before the one above it ('Page 1' at page 1 after 'NPO' at page 8) made chapters
    # overlap (a plan that does not tile the book)
    # keep the LONGEST run in order (2.10 review #6): a stray early-numbered entry must not
    # throw away the good ones after it ('Answers' p290 listed second, then 14 chapters)
    return _longest_in_order(leaves), ""


RE_TOPIC_MARK = re.compile(r"^\W{0,2}(\d{1,2})\.\d{1,2}(?:\.\d{1,2})*\.?(?=\s|[A-Za-z])")
RE_CHAPTER_MARK = re.compile(r"^\W{0,2}(?:(?:chapter|chap|ch|unit|lesson)\W{0,3})?(\d{1,2})(?![\d.]\d)\W", re.I)


RE_ENTRY_LEAD = re.compile(r"^\W*(?:[A-Za-z]{1,2}\b\.?|\d+(?:\.\d+)*\.?)\s*")
RE_ENTRY_TOKEN = re.compile(r"^\W*(?:(?:chapter|chap|ch|unit|lesson)\W{0,3}|[cu]-\s*)?([A-Za-z]|\d{1,2})(?=[.:\s]|$)", re.I)   # ('C-1', 'U-2')


def _entry_words(title: str) -> str:
    """An outline entry's words without its number ('2. Chapter Summary',
    'Ch 3: Review Exercises' -> 'chaptersummary', 'reviewexercises')."""
    return re.sub(r"[^a-z]", "", RE_ENTRY_LEAD.sub("", title, count=1).lower())


def _outline_tree(toc: list) -> tuple[list[tuple[int, str]], dict[int, list[int]]]:
    ents = [(e[0], str(e[1])) for e in toc]
    kids: dict[int, list[int]] = {}
    stack: list[int] = []
    for i, (lvl, _) in enumerate(ents):
        while stack and ents[stack[-1]][0] >= lvl:
            stack.pop()
        if stack and ents[stack[-1]][0] == lvl - 1:
            kids.setdefault(stack[-1], []).append(i)
        stack.append(i)
    return ents, kids


def _family(ents: list, kids: dict, groups: list[int]) -> set[str]:
    """Entry names (without numbers) found under 3+ of these groups."""
    seen: Counter = Counter()
    for i in groups:
        for w in {_entry_words(ents[c][1]) for c in kids[i]}:
            if len(w) >= 4:
                seen[w] += 1
    return {w for w, c in seen.items() if c >= 3}


def _under(ents: list, kids: dict, i: int, family: set[str]) -> tuple[int, int, int]:
    """(closing entries shared with other chapters, own numbered topics,
    entries numbered as chapters of their own) under entry i."""
    m = RE_ENTRY_TOKEN.match(ents[i][1])
    tok = m.group(1) if m else None
    fam = subs = chapters = 0
    for c in kids.get(i, []):
        t = ents[c][1]
        own = RE_CHAPTER_MARK.match(t)
        words = _entry_words(t)
        if words in family and not (own and re.match(r"\W*(?:chapter|chap|ch|unit|lesson|part)", t, re.I)):
            fam += 1          # ('3-4 Cumulative Test' under chapter 4: shared, not chapter 3)
        elif own and not RE_TOPIC_MARK.match(t) and own.group(1) != tok:
            chapters += 1     # numbered as a chapter of its own, not its parent's ('1. Chapter Test')
        elif tok and re.match(rf"^\W*{re.escape(tok)}[.\-\u2013]\d", t, re.I):
            subs += 1
    return fam, subs, chapters


def chapter_depth(toc: list) -> int:
    """The outline level that holds the chapters, when the outline goes deeper
    than its chapters (2.11, F1 of the sweep): each chapter entry lists its own
    topics ('1.1 Graphs', '1.2 Lines', '1-1 Growth'), or the same closing entries
    as the other chapters ('Chapter Summary', 'Review Exercises', 'Rapid Review',
    'Practice Problems'), and the deepest entries, taken as chapters, cut one book
    into 240 pieces. A level counts when at least 3 of its entries with 2+ entries
    under them (and half of all such) are chapters of this kind, and none of what
    lies under them is numbered as a chapter itself ('Chapter 3', 'Unit 7': a Unit
    / Part over its chapters is the usual outline, and its chapters stay). The
    shallowest such level; 0 = the outline is used as it is."""
    ents, kids = _outline_tree(toc)
    for depth in sorted({lvl for lvl, _ in ents}):
        groups = [i for i, k in kids.items() if ents[i][0] == depth and len(k) >= 2]
        if len(groups) < 3:
            continue
        family = _family(ents, kids, groups)
        good = 0
        for i in groups:
            fam, subs, chapters = _under(ents, kids, i, family)
            if (fam >= 2 or subs >= 3) and chapters == 0:
                good += 1
        if good >= 3 and good >= 0.5 * len(groups):
            return depth
    return 0


RE_CHAPTER_WORD = re.compile(r"^\W{0,2}(?:chapter|chap|ch)?\W{0,3}\d{1,2}(?![\d.]\d)\W", re.I)


def cut_to_chapters(toc: list) -> list:
    """The outline with each chapter's own entries taken away, where the outline
    goes deeper than its chapters (chapter_depth). A chapter is cut where it
    stands, whatever its level: outlines drift ('Chapter 1' at the top, the other
    chapters a level down under 'Section 1'), and one cut at a single level split
    chapter 1 into its topics. Every entry at the chapters' level is a chapter;
    one higher up is a chapter when it is numbered as one and holds closing
    entries the other chapters share or its own numbered topics. Neither holds
    entries numbered as chapters of their own (a Unit over its chapters). A chapter entry ('Chapter 2: ...') that holds
    the NEXT chapter by mistake ('Chapter 3: ...' one level down) keeps it."""
    depth = chapter_depth(toc)
    if not depth:
        return toc
    ents, kids = _outline_tree(toc)
    family = _family(ents, kids, list(kids))
    keep: dict[int, set[int]] = {}
    for i in kids:
        fam, subs, chapters = _under(ents, kids, i, family)
        if ents[i][0] < depth and not ((fam or subs) and RE_CHAPTER_MARK.match(ents[i][1])):
            continue      # (above the chapters: a Section / Part, unless numbered as a chapter)
        nxt: set[int] = set()
        if chapters:
            me = RE_CHAPTER_WORD.match(ents[i][1])
            own = re.search(r"\d{1,2}", me.group(0)) if me else None
            for c in kids[i]:
                m = RE_CHAPTER_MARK.match(ents[c][1])
                if m and not RE_TOPIC_MARK.match(ents[c][1]) and own and int(m.group(1)) == int(own.group(0)) + 1:
                    nxt.add(c)
            if len(nxt) != chapters and ents[i][0] != depth:
                continue      # a Unit / Part over chapters of its own (at the chapters' own level the
                # outline has shown what its entries are: '50 Misconceptions' is no chapter 50)
        keep[i] = nxt
        for c in nxt:         # the next chapter, nested by mistake, is cut like the others
            if _under(ents, kids, c, family)[2] == 0 and c in kids:
                keep[c] = set()
    out, dropped = [], set()
    parent: dict[int, int] = {c: i for i, cs in kids.items() for c in cs}
    for i, e in enumerate(toc):
        p = parent.get(i)
        if p is not None and (p in dropped or (p in keep and i not in keep[p])):
            dropped.add(i)
            continue
        out.append(e)
    return out


RE_BACK_BLOCK = re.compile(r"^.{0,20}?(?:index|answers?|solutions|hintsandsolutions|answerkey)")


def _fold_back_entries(toc: list) -> list:
    """Entries under an Index / Answers entry ('A', 'B', ... 'W'; '1.1', '1.2')
    are that one back section's own pages, not sections (2.11, F1: an index's
    letters became 16 one-page pieces)."""
    out, block = [], 0
    for e in toc:
        if block and e[0] > block:
            continue
        block = e[0] if RE_BACK_BLOCK.match(dense(str(e[1]))) else 0
        out.append(e)
    return out


def _chapters_over_topics(toc: list, leaves: list[dict], n: int) -> list[dict]:
    """An outline that lists every numbered topic ('1.2.3 Similarity') under its
    chapter ('Chapter 1: Advanced Euclidean Geometry'): the topics are pages
    inside the chapter, not chapters (2.11, found by the sweep: one book's 7
    chapters became 100 'chapters'). Where most leaves are such topics, a
    chapter entry of the outline stands for every topic numbered under it;
    a topic whose chapter has no entry of its own is kept."""
    topics = [e for e in leaves if RE_TOPIC_MARK.match(e["title"])]
    if len(topics) < 4 or len(topics) < 0.5 * len(leaves):
        return leaves
    # each topic 'n.x' belongs to the nearest entry numbered n BEFORE it: two
    # Parts that both number from 1 keep their own chapters, and '3 Marks
    # Questions' inside chapter 1 owns nothing (fresh review of 2.11)
    cands = []
    for lvl, title, page, *_ in toc:
        if not 1 <= page <= n or RE_TOPIC_MARK.match(title):
            continue
        m = RE_CHAPTER_MARK.match(title)
        if m:
            cands.append({"title": clean_title(title.replace("¤", "").replace("●", "")),
                          "page": page, "level": lvl, "group": False, "num": int(m.group(1))})
    owners: dict[int, dict] = {}
    owned = []
    for t in topics:
        k, page = int(RE_TOPIC_MARK.match(t["title"]).group(1)), t["page"]
        mine = [i for i, c in enumerate(cands) if c["num"] == k and c["page"] <= page]
        if mine:
            owners[mine[-1]] = cands[mine[-1]]
            owned.append(t)
    if len(owners) < 2:
        return leaves
    heads = {c["page"] for c in owners.values()}
    kept = [e for e in leaves if not any(e is t for t in owned) and e["page"] not in heads]
    chapters = [{k: v for k, v in c.items() if k != "num"} for c in owners.values()]
    return sorted(kept + chapters, key=lambda e: e["page"])


def _longest_in_order(leaves: list[dict]) -> list[dict]:
    """The longest subsequence whose pages never go back (ties: the earliest)."""
    n = len(leaves)
    best = [1] * n
    prev = [-1] * n
    for i in range(n):
        for j in range(i):
            if leaves[j]["page"] <= leaves[i]["page"] and best[j] + 1 > best[i]:
                best[i], prev[i] = best[j] + 1, j
    if not n:
        return []
    i = max(range(n), key=lambda k: (best[k], -k))
    out = []
    while i >= 0:
        out.append(leaves[i])
        i = prev[i]
    return out[::-1]
