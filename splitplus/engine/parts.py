"""Book structure above chapters: Parts / Sections / Units.

A Part is a division of the book printed as "Part A", "Part II", "Section 2"
or "Unit 3" (a letter or number after the word), plus, in a bookmarked book,
the outline groups at the same level as such a Part ("Practice Papers (1-3)"
beside "PART-A" and "PART-B"). A Part is never a section of its own: its
divider page opens the first chapter after it (plan.py), and each section
carries the display title of the innermost Part it begins in (Section.part).

Three sources, used in this order:
  bookmarks  outline groups (one level above the chapters)
  contents   Part headings on the contents list, with the entries listed under
             them; a heading's page range ("PART-C ... 335-355") ends it, and
             an unlabelled heading ("EXAMINATION CORNER") closes the open Parts
  pages      a "Part A : ..." line at the top of divider / opener pages, kept
             only when the labels rise through the book (the "Section A /
             Section B" of every question paper repeat, and are dropped)
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .text import RE_CONTENTS_WORD, dense, lead_strip, letters

ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}
SMALL = {"a", "an", "and", "as", "at", "for", "in", "of", "on", "or", "the", "to", "with"}

RE_PART_LINE = re.compile(
    r"^(?P<pre>[^A-Za-z0-9]{0,3}|[Il|]\s?)(?P<word>par[^A-Za-z0-9\s]?t|section|unit)(?![a-z]{2})"
    r"\s*[-–—:.,]*\s*(?P<label>[A-Ea-e]|[IVX]{1,4}|[1lI]{2,3}|\d{1,2})(?![A-Za-z0-9])"
    r"\s*[-–—:.,]*\s*(?P<sub>.*)$", re.I)
RE_RANGE = re.compile(r"[\s.·…_]*(\d{1,3})(?:\s*[-–—]\s*(\d{1,3})?)?\s*$")


@dataclass
class PartHead:
    title: str          # display title: "Part B: Indian Economic Development"
    scheme: str         # "letter" (A, B) or "num" (1, II): two schemes nest
    order: int          # 1 for A / I / 1
    word: str           # part / section / unit
    first: int | None = None    # printed page range on the contents list
    last: int | None = None


def _nice(sub: str) -> str:
    sub = re.split(r"(?i)\bchapter\b", sub)[0]
    sub = re.sub(r"(?<=[A-Za-z])[.'’`](?=[A-Za-z])", "", sub)
    sub = re.sub(r"[~|'’`\"“”•■●¤]", " ", sub)
    sub = re.sub(r"\s+", " ", sub).strip(" .-–—:,;")
    if len(letters(sub)) < 3 or len(sub) > 70:
        return ""
    upper = sum(1 for c in sub if c.isupper())
    if upper < 0.6 * sum(1 for c in sub if c.isalpha()):
        return sub
    words = []
    for i, w in enumerate(sub.split(" ")):
        bits = []
        for b in w.split("-"):
            if re.fullmatch(r"[IVX]+", b):
                bits.append(b)
            elif i and b.lower() in SMALL:
                bits.append(b.lower())
            else:
                bits.append(b[:1].upper() + b[1:].lower())
        words.append("-".join(bits))
    return " ".join(words)


def part_label(text: str) -> PartHead | None:
    """'PART - B: INDIAN ECONOMIC DEVELOPMENT 206- 334' -> Part B: Indian
    Economic Development (printed 206-334). None if the line is not a Part."""
    m = RE_PART_LINE.match((text or "").strip())
    if not m:
        return None
    word = "part" if m.group("word").lower().startswith("par") else m.group("word").lower()
    label = m.group("label").upper()
    sub = m.group("sub")
    first = last = None
    rng = RE_RANGE.search(sub)
    if rng:
        first = int(rng.group(1))
        last = int(rng.group(2)) if rng.group(2) else None
        sub = sub[:rng.start()]
    if re.fullmatch(r"[1lI]{2,3}", label):
        label = "I" * len(label)            # "PART-111" is PART-III read by OCR
    if label.isdigit():
        scheme, order = "num", int(label)
    elif label in ROMAN:
        scheme, order = "num", ROMAN[label]
        # a boxed heading's bars read as I: "IPART-II" is PART-I
        if m.group("pre").strip() in ("I", "l", "|") and label.endswith("I") and len(label) > 1 \
                and not letters(sub):
            label = label[:-1]
            order = ROMAN.get(label, order)
    elif label in "ABCDE":
        scheme, order = "letter", ord(label) - 64
    else:
        return None
    nice = _nice(sub)
    title = f"{word.capitalize()} {label}" + (f": {nice}" if nice else "")
    return PartHead(title, scheme, order, word, first, last)


# ---------------------------------------------------------------------------
# bookmarks

def bookmark_parts(toc: list, n: int) -> list[tuple[int, int, str]]:
    """Outline groups that are Parts: (first page, last page, title)."""
    groups = []
    for i, (lvl, title, page, *_) in enumerate(toc):
        if i + 1 < len(toc) and toc[i + 1][0] > lvl and 1 <= page <= n:
            groups.append((i, lvl, title, page))
    labelled = [g for g in groups if part_label(g[2])]
    if not labelled:
        return []
    level = min(g[1] for g in labelled)
    out = []
    for i, lvl, title, page in groups:
        if lvl != level:
            continue
        end = n
        for j in range(i + 1, len(toc)):
            if toc[j][0] <= level and toc[j][2] >= page:
                end = max(page, toc[j][2] - 1)
                break
        head = part_label(title)
        out.append((page, end, head.title if head else _nice(title) or title.strip()))
    return out


# ---------------------------------------------------------------------------
# contents

def _closing_heading(text: str) -> bool:
    """An unlabelled group heading on a contents list (EXAMINATION CORNER,
    PROJECT WORK): it ends the Parts open above it."""
    t = text.strip()
    if re.search(r"\d", t) or RE_CONTENTS_WORD.match(lead_strip(dense(t))):
        return False
    alpha = [c for c in t if c.isalpha()]
    if len(alpha) < 6 or sum(1 for c in alpha if c.isupper()) < 0.85 * len(alpha):
        return False
    return not re.search(r"(?i)\b(topic|page|s\.?\s?no)\b", t)


def tag_contents_parts(book) -> list[PartHead]:
    """Give every contents entry e["part"] (display title, "" if none) from the
    Part headings above it on the contents list. Returns the headings found."""
    heads: list[PartHead] = []
    for e in book.entries:
        e["part"] = ""
    if not book.entries:
        return heads
    rows = []
    for cp in sorted(book.contents_pages):
        for r in book.page(cp).rows:
            rows.append((cp, r.y, r))
    by_pos = {}
    for e in book.entries:
        by_pos.setdefault(e["page"], []).append(e)
    # Units under Parts are the level below a Part: Units count only in a book
    # whose list names no Part or Section
    words = {h.word for h in (part_label(r.readable) for _, _, r in rows) if h}
    stack: list[PartHead] = []
    done = set()
    bare = None         # a Part label alone on its line ("PART-A"): its name may follow
    above = None        # the Part line just read (page, row): a long name runs on under it
    under: set[str] = set()     # how the entries listed under the open Part are numbered ("" = 5.1, "A" = A.1)
    for cp, y, r in rows:
        head = part_label(r.readable)
        if head and head.word == "unit" and words - {"unit"}:
            head = None
        if head is None and bare is not None and stack and stack[-1] is bare and _closing_heading(r.readable):
            # the line straight under "PART-A" names that Part
            # ("INTRODUCTORY MACROECONOMICS"); it does not close it
            bare.title += f": {_nice(r.readable)}"
            bare = None
            continue
        if head is None and above is not None and stack and above[0] == cp and 0 < y - above[1].y <= 0.035 \
                and r.x0 >= above[1].x0 + 0.03 and 0.8 <= r.size / (above[1].size or 1) <= 1.25 \
                and _closing_heading(r.readable):
            # 'UNIT 7: FORMS OF MARKET AND PRICE DETERMINATION UNDER PERFECT' / '      COMPETITION
            # WITH SIMPLE APPLICATIONS': set in from the line above, it ends that Unit's name
            more = _nice(r.readable)
            if more and len(stack[-1].title) + len(more) < 110:
                stack[-1].title += f" {more}"
            above = None
            continue
        above = (cp, r) if head else None
        bare = head if head and ":" not in head.title else None
        if head:
            while stack and (stack[-1].scheme == head.scheme or
                             any(h.scheme == head.scheme for h in stack)):
                stack.pop()
            stack.append(head)
            heads.append(head)
            under = set()
        elif stack and _closing_heading(r.readable):
            stack.clear()
        # entries read from this row (an entry's y is its last row's)
        for e in by_pos.get(cp, []):
            if id(e) in done or e["y"] > y + 0.002:
                continue
            done.add(id(e))
            num = int(e["num"]) if e["num"].isdigit() and not e["series"] else None
            if stack and under and e["series"] and e["series"] not in under and "." not in e["num"] \
                    and e.get("last") and not part_label(e["title"]) and _closing_heading(e["title"]):
                # 'PROJECT WORK  P.1 - P.12' in capitals after a Unit's chapters 5.1 - 5.42: not in
                # that Unit (chapters all printed A.1 - A.30 under 'PART A' are)
                stack.clear()
            under.add(e["series"] or "")
            while stack and num is not None and stack[-1].last is not None and num > stack[-1].last \
                    and not part_label(e["title"]):
                stack.pop()
            e["part"] = stack[-1].title if stack else ""
    return heads


# ---------------------------------------------------------------------------
# lines at the top of pages

def _text_rows(p) -> int:
    return sum(1 for r in p.rows if len(letters(r.text)) >= 3)


def start_line(book, start: int) -> PartHead | None:
    """A Part line at the very top of a start page, or of a divider page up to
    two pages before the start's opener: 'Part A : Introductory
    Microeconomics' over a chapter opener, or a 'PART-C' divider page."""
    for no in (start, start + 1, start + 2):
        if not 1 <= no <= book.n or no in book.contents_pages:
            continue
        p = book.page(no)
        rows = [r for r in p.rows if len(letters(r.text)) >= 3]
        # few words on the page (a page read only in strips counts its top strip)
        divider = len(rows) <= 12 and (p.full or sum(1 for r in rows if r.y < 0.36) <= 4)
        for i, r in enumerate(rows[:4] if divider else rows[:2]):
            if r.y > 0.3 and not divider:
                break
            head = part_label(r.readable)
            # a Part line names its Part (a subtitle), or stands on a divider
            # page; "SECTION A" over a question paper's first questions does not
            if head and (": " in head.title or divider):
                if ": " not in head.title and i + 1 < len(rows):
                    # the divider's next line in large type is the Part's name
                    nxt = rows[i + 1]
                    name = _nice(nxt.readable)
                    if name and book.rel(p, nxt) >= 1.2 and not part_label(nxt.readable) \
                            and not re.search(r"\d", nxt.readable):
                        head.title += f": {name}"
                return head
        if no > start and _text_rows(p) > 3:
            break       # the opener: no divider beyond it
    return None


def page_parts(book, sections) -> list[tuple[int, int, str]]:
    """Part lines on start pages, kept only when the labels of one kind rise
    one by one through the book (A, B, C)."""
    marks: dict[tuple[str, str], list[tuple[int, PartHead]]] = {}
    for s in sections:
        if s.kind.value == "front_matter":
            continue
        head = start_line(book, s.start_page)
        if head:
            marks.setdefault((head.word, head.scheme), []).append((s.start_page, head))
    best: list[tuple[int, int, str]] = []
    for _, ms in marks.items():
        orders = [h.order for _, h in ms]
        if len(ms) < 2 or any(b != a + 1 for a, b in zip(orders, orders[1:])):
            continue
        spans = [[no, None, h.title] for no, h in ms]
        for i in range(len(spans) - 1):
            spans[i][1] = spans[i + 1][0] - 1
        spans[-1][1] = book.n
        if len(spans) > len(best):
            best = [tuple(x) for x in spans]
    return best


# ---------------------------------------------------------------------------
# sections

def _label(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", title.partition(":")[0].lower())


RE_BACK_TITLE = re.compile(r"^(?:appendi|projectwork|valuebasedquestions|glossary|bibliography|logtables?|index$)")


def _back_section(s) -> bool:
    """A book-level back section: an appendix, or one titled Project Work /
    Value Based Questions."""
    return s.kind.value == "appendix" or bool(RE_BACK_TITLE.match(letters(s.title)))


def _order(title: str) -> int:
    """Position of a Part by its label (Part A = 1, Unit 6 = 6); 0 for none."""
    head = part_label(title.partition(":")[0]) if title else None
    return head.order if head else 0


def assign(sections, book, toc: list | None, use_bookmarks: bool) -> str:
    """Set Section.part on every section. Returns the source used ('' if the
    book has no Parts)."""
    for s in sections:
        s.part = ""
    spans: list[tuple[int, int, str]] = []
    source = ""
    if use_bookmarks and toc:
        spans = bookmark_parts(toc, book.n)
        source = "bookmarks" if spans else ""
    if not spans and any(e.get("part") for e in book.entries):
        tagged = sorted((e["pdf"], e["part"], bool(e.get("few_folios")))
                        for e in book.entries if e.get("pdf") and not e.get("inside"))
        if len({t for _, t, _ in tagged if t}) >= 1:
            for s in sections:
                if s.kind.value == "front_matter" and s.start_page == 1:
                    continue
                near = [(t, few) for pdf, t, few in tagged if s.start_page <= pdf <= s.start_page + 2]
                before = [t for pdf, t, _ in tagged if pdf < s.start_page]
                # an appendix / Project Work after the last Part's chapters is not
                # part of that Part (it gets one only from its own entry or divider)
                inherit = before[-1] if before and not _back_section(s) else ""
                # papers after a Part of chapters, with no entry of their own
                # under that Part, are not part of it (as on the pages: the
                # last Part ends where the kind of section changes)
                if inherit and s.kind.value in ("sample_paper", "marking_scheme") and not any(
                        o.part == inherit and o.kind.value in ("sample_paper", "marking_scheme")
                        for o in sections if o.start_page < s.start_page):
                    inherit = ""
                s.part = near[0][0] if near else inherit
                # a divider page that the contents list gives no page for
                # ("PART-C" over its first project) names its Part
                line = start_line(book, s.start_page)
                if line and not near:
                    lab = _label(line.title)
                    # only a Part the contents list names, and whose entries
                    # come after this page ("PART-A" over a paper's questions is not)
                    named = [h.title for h in book.part_heads if _label(h.title) == lab
                             and min((pdf for pdf, t, _ in tagged if t == h.title), default=0) >= s.start_page]
                    if named:
                        s.part = named[0]
                if line:
                    # the divider's own label wins over an earlier Part that the
                    # page numbers mapped here ("PART C" page tagged Part B)
                    later = [h.title for h in book.part_heads if _label(h.title) == _label(line.title)
                             and _order(h.title) > _order(s.part)]
                    if later:
                        s.part = later[0]
                if near and near[0][1] and s.certainty.value == "sure":
                    s.certainty = type(s.certainty)("check")
                    s.why = ("Its Part comes from very few printed page numbers; check that this section "
                             "belongs to " + (s.part or "no Part") + ".")
            return "contents"
    if not spans:
        spans = page_parts(book, sections)
        if spans:
            # the last Part ends where the kind of section changes (papers after chapters)
            first_kind = next((s.kind for s in sections if s.start_page == spans[-1][0]), None)
            for s in sections:
                if s.start_page > spans[-1][0] and s.kind != first_kind:
                    spans[-1] = (spans[-1][0], s.start_page - 1, spans[-1][2])
                    break
            source = "pages"
    for s in sections:
        if s.kind.value == "front_matter" and s.start_page == 1:
            continue
        if _back_section(s) and source == "pages":
            continue      # an appendix after the last Part's chapters is not part of that Part
        inside = [sp for sp in spans if sp[0] <= s.start_page <= sp[1]]
        if inside:
            s.part = min(inside, key=lambda sp: sp[1] - sp[0])[2]
    return source if any(s.part for s in sections) else ""
