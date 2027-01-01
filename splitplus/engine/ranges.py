"""The contents list fitted to the book as a whole.

A contents page gives more than names: it gives every chapter's length ('3.1 -
3.42', or the next chapter's page). One page number misread, or read only once,
says little on its own; eleven chapters whose lengths all have to add up say a
great deal. So the chapters are placed together: the one set of first pages, in
order, that the lengths, the page numbers, the running headers and the titles
agree on best.

  contents_from_picture  the contents page is read from its picture when its
                         hidden text is missing lines or scrambled
  fit_contents           the chapters' first pages, from the list as a whole
  check_plan             does the finished plan match the contents list? If not,
                         in one plain line, why not
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

from ..log import get_logger
from ..models import Certainty, ListedChapter, Section, SectionKind, Suggestion
from .evidence import (Book, _entry_kind, _running_line, _title_key, _title_on_page, edge_rows, fold, page_entries,
                       prints_title, reread_contents)
from .pages import Page
from .text import clean_title, letters, roman_appendix, similar, to_int

log = get_logger("engine.ranges")

PICTURE_FRONT = 12        # pages at the front looked at for a contents page the hidden text does not show
MIN_ITEMS = 3             # a list of two chapters fits anywhere
FAR = 8.0                 # the most a gap of the wrong length can cost: one misread length never outweighs the rest
RE_HEAD_NUMBER = re.compile(r"(?i)\bchapter\W{0,3}([\dTIl|]{1,2})(?![A-Za-z\d])")

PLACED_WHY = ("Placed here by the chapter lengths on the contents page; the page itself could not be read well "
              "enough to confirm it. Check it is the chapter's first page.")


# ---------------------------------------------------------------------------
# the contents page read from its picture

def _in_order(found: list[dict]) -> int:
    """How many of a page's entries carry page numbers that run on in order:
    the entries that can be right together. Each lettered run ('A-3, A-16')
    counts by itself, wherever on the list it stands."""
    runs: dict[str, list[tuple[int, int]]] = {}
    for f in found:
        a, _, b = f["num"].partition(".")
        runs.setdefault(f["series"], []).append((int(a), int(b or 0)))
    total = 0
    for keys in runs.values():
        best: list[int] = []
        for i, k in enumerate(keys):
            best.append(1 + max((best[j] for j in range(i) if keys[j] < k), default=0))
        total += max(best)
    return total


def _chapter_numbers(found: list[dict]) -> list[int]:
    return [int(m.group(1)) for f in found if (m := re.match(r"^\W{0,2}(\d{1,2})\s*[.)]", f["title"]))]


def _whole_list(found: list[dict]) -> bool:
    """The list reads whole: its chapters count 1, 2, 3 ... with none missing,
    and every page number is in order. Nothing is gained by looking again."""
    nums = _chapter_numbers(found)
    return len(nums) >= MIN_ITEMS and nums == list(range(nums[0], nums[0] + len(nums))) and nums[0] == 1 \
        and _in_order(found) == len(found)


def contents_from_picture(book: Book) -> None:
    """Replace the hidden text of the contents pages with what their pictures
    say, where the picture gives more entries in order. Only pages with a text
    layer (a scan was read from its picture already)."""
    if book.peek is None:
        return
    front = sorted(p for p in book.contents_pages if p <= book.front_span)
    if front:
        if _whole_list([e for e in book.entries if e["page"] in front]):
            return
        look = [q for q in (*front, front[-1] + 1) if q <= book.n]
    else:
        look = list(range(1, min(PICTURE_FRONT, book.front_span, book.n) + 1))
    look = [q for q in look if book.page(q).src == "text"]
    if not look:
        return
    seen = book.peek(look)
    changed = []
    known = set(front)
    for q in look:
        pic: Page | None = seen.get(q)
        if pic is None:
            continue
        found, is_list = page_entries(book, pic, known, need_word=not front)
        now = [e for e in book.entries if e["page"] == q]
        # (a picture that loses the chapter numbers the text has is no better)
        if is_list and _in_order(found) >= MIN_ITEMS and _in_order(found) > _in_order(now) \
                and len(_chapter_numbers(found)) >= len(_chapter_numbers(now)):
            p = book.page(q)
            p.rows, p.src, p.full = pic.rows, "ocr", True
            known.add(q)
            changed.append(q)
    if changed:
        book.notes.append("The contents page was read from its picture: its hidden text was incomplete "
                          f"(page {', '.join(map(str, changed))}).")
        reread_contents(book)


# ---------------------------------------------------------------------------
# the fit

@dataclass
class Item:
    e: dict
    c: int | None              # chapter number
    key: str                   # letters of its title
    k: int                     # printed page number (inside the chapter, or of the book)
    last: int | None           # last printed page of its range
    page: int = 0              # where the fit puts it
    direct: bool = False       # something on or around that page says so
    placed: bool = False       # direct, or held by its neighbours' lengths


def _name_key(title: str) -> str:
    """Letters of the name itself: 'Appendix II: Answers' is printed as a big
    II over 'Answers'."""
    bare = re.sub(r"(?i)^\W*appendix\s+[ivxl\d]{1,4}\W+", "", title)
    return _title_key(bare if len(letters(bare)) >= 5 else title)


def _items(book: Book) -> list[Item]:
    """The contents entries that begin a section, in the list's order."""
    front = {c for c in book.contents_pages if c <= max(30, book.n // 10)}
    es = [e for e in book.entries if e["page"] in front]
    dotted = any("." in e["num"] for e in es)
    out: list[Item] = []
    seen: set[int] = set()
    wrong = 0
    for e in es:
        title = clean_title(re.sub(r"\s+", " ", e["title"]))
        m = re.match(r"^\W{0,2}(\d{1,2})\s*[.)]?\s", title)
        lead = int(m.group(1)) if m else None
        if "." in e["num"]:
            c, k = (int(x) for x in e["num"].split("."))
            if k != 1:
                continue                  # a topic inside chapter c
            wrong += lead is not None and lead != c
            if c in seen or (out and out[-1].c is not None and c < out[-1].c):
                return []                 # numbered some other way (by Unit): not this list
            seen.add(c)
            out.append(Item(e, c, _name_key(title), 1, e.get("last")))
        elif e["series"] or not dotted:
            if _entry_kind(e) in ("front", "part", "unit"):
                continue
            out.append(Item(e, None if e["series"] else lead, _name_key(title), int(e["num"]), None))
    if wrong * 4 > len(out):
        return []
    if not dotted:
        plain = [i for i in out if not i.e["series"]]
        if any(b.k <= a.k for a, b in zip(plain, plain[1:])):
            return []                     # numbers that start again per Part, or misread
    return out


def _gap(a: Item, b: Item) -> tuple[int | None, bool]:
    """(pages from a's first page to b's, exact?): the length the list prints."""
    sa, sb = a.e["series"], b.e["series"]
    if "." not in a.e["num"] and "." not in b.e["num"] and sa == sb:
        return (b.k - a.k, True) if b.k > a.k else (None, False)
    if sb and sb != sa and b.k != 1:
        return None, False                # 'A.7' straight after chapter 10: what is on A.1 - A.6 is not listed
    last = a.last if "." in a.e["num"] else a.e.get("last")
    if last and last >= a.k:
        step = b.c is not None and a.c is not None and b.c != a.c + 1
        return last - a.k + 1, False if not step else None
    return None, False


def _gap_cost(length: int | None, exact: bool | None, n: int) -> np.ndarray:
    """What each distance (index, in pages) between two first pages costs,
    given the length the list prints. A blank page after a chapter is usual; a
    Part page or two happens; pages left out of a scan too."""
    g = np.arange(n + 1, dtype=float)
    cost = np.zeros(n + 1)
    if length is not None:
        d = g - length
        short, long_ = -d, d - (0 if exact else 1)
        cost = np.where(d < 0, 1.0 * short, np.where(long_ > 0, 0.5 * long_, 0.0))
        if exact is None:                 # a chapter between the two is missing from the list
            cost = np.where(d >= 0, 0.5, cost)
        cost = np.minimum(cost, FAR)
    cost[0] = 1e6
    return cost


def head_number(text: str) -> int | None:
    """Chapter number in a running header ('Chapter 7', 'ChapterT' where the 7
    was read as a T)."""
    m = RE_HEAD_NUMBER.search(text)
    if not m:
        return None
    tok = re.sub(r"[Il|]", "1", m.group(1).replace("T", "7"))
    return int(tok) if tok.isdigit() else to_int(tok)


def _evidence(book: Book, items: list[Item], lengths: list[int | None]) -> tuple[np.ndarray, np.ndarray]:
    """(score, direct) for every item and every page it could start on."""
    n = book.n
    score = np.zeros((len(items), n + 2))
    direct = np.zeros((len(items), n + 2), bool)
    by_c = {it.c: i for i, it in enumerate(items) if it.c is not None}
    dotted = any("." in it.e["num"] for it in items)
    if dotted:
        votes: dict[int, Counter] = defaultdict(Counter)
        firsts: set[tuple[int, int]] = set()
        for no, (c, k) in book.dotted_pages.items():
            if c in by_c and 1 <= no - (k - 1) <= n:
                votes[c][no - (k - 1)] += 1
                if k == 1:
                    firsts.add((c, no))
        for c, cnt in votes.items():
            i = by_c[c]
            for s, v in cnt.items():
                own = (c, s) in firsts
                score[i, s] += min(4.0, v + own) + (3.0 if book.dotted.get(c) == s else 0.0)
                direct[i, s] |= own or v >= 2
    else:
        offs = Counter(pdf - pr for ser, pr, pdf in book.folios if not ser)
        for i, it in enumerate(items):
            for off, v in offs.items():
                if not it.e["series"] and v >= 2 and 1 <= it.k + off <= n:
                    score[i, it.k + off] += min(2.0, 0.25 * v)
    # pages whose running header names the chapter: they lie inside it
    named = np.zeros((len(items), n + 2))
    tops: dict[int, list[str]] = {}
    for p in book.pages:
        tops[p.no] = [r.readable for r in edge_rows(p) if r.y < 0.14]
    for p in book.pages:
        if p.no in book.contents_pages:
            continue
        for t in tops[p.no]:
            c = head_number(t)
            if c in by_c:
                named[by_c[c], p.no] = 1
                break
            f = fold(t)
            hit = [i for i, it in enumerate(items) if len(it.key) >= 8 and fold(it.key) in f
                   and len(f) <= len(it.key) + 30]
            if len(hit) == 1:
                named[hit[0], p.no] = 1
                break
    for i, it in enumerate(items):
        total = named[i].sum()
        if total >= 2:
            cs = np.concatenate([[0], np.cumsum(named[i])])           # cs[p + 1] = named pages up to p
            span = (lengths[i] or n) + 2
            s = np.arange(n + 2)
            hi = np.minimum(s + span, n + 2)
            inside = cs[hi] - cs[s]
            score[i] += 4.0 * (2 * inside / total - 1)
            first = int(np.argmax(named[i]))
            # its header runs from here on and nowhere else (an opening page
            # carries no running header, a right-hand header starts a page later)
            for q in range(max(1, first - 2), first + 1):
                direct[i, q] |= inside[q] >= 0.9 * total
        for p in book.pages:
            if it.key and len(it.key) >= 6 and p.no not in book.contents_pages \
                    and (_title_on_page(book, p, it.key) or prints_title(
                        [r for r in p.rows if not _running_line(r, book.rel(p, r)) and book.rel(p, r) >= 1.3], it.key)):
                score[i, p.no] += 1.5
                direct[i, p.no] = True
    for p in book.pages:
        if not any(len(letters(r.text)) >= 3 for r in p.rows):
            score[:, p.no] -= 1.5         # a page with no words is rarely a first page
        if p.no in book.contents_pages:
            score[:, p.no] -= 50
    return score, direct


def _best_chain(score: np.ndarray, costs: list[np.ndarray], first: int) -> list[int]:
    """First pages, rising, with the most evidence for the least misfit."""
    m, width = score.shape
    n = width - 2
    best = np.full((m, n + 1), -1e9)
    back = np.zeros((m, n + 1), int)
    pages = np.arange(n + 1)
    best[0, first:] = score[0, first:n + 1] - 0.01 * (pages[first:] - first)
    for i in range(1, m):
        gap = pages[None, :] - pages[:, None]                       # [from, to]
        cost = np.where(gap >= 1, costs[i - 1][np.clip(gap, 0, n)], 1e9)
        total = best[i - 1][:, None] - cost
        back[i] = total.argmax(axis=0)
        best[i] = total.max(axis=0) + score[i, :n + 1]
    out = [int(best[-1].argmax())]
    for i in range(m - 1, 0, -1):
        out.append(int(back[i, out[-1]]))
    return out[::-1]


def _hold(items: list[Item], gaps: list[tuple[int | None, bool]]) -> tuple[list[bool], int]:
    """Which gaps come out at the length the list prints; and mark the items
    that have evidence of their own, or that such items hold in place through
    lengths that all fit."""
    good = []
    for (length, exact), a, b in zip(gaps, items, items[1:]):
        d = b.page - a.page - (length or 0)
        good.append(length is not None and exact is not None and (-1 <= d <= 1 if exact else 0 <= d <= 2))
    a = 0
    while a < len(items):                  # a stretch of sections whose lengths all come out right
        b = a
        while b < len(good) and good[b]:
            b += 1
        run = items[a:b + 1]
        held = sum(it.direct for it in run) >= 2
        for it in run:
            it.placed = it.direct or held
        a = b + 1
    return good, sum(good)


def fit_contents(book: Book) -> None:
    """Place the whole contents list. Only a list that fits is used: half the
    sections or more with evidence of their own, and most lengths met. What is
    learnt goes where page numbers read in the usual way go (book.dotted,
    chapter_runs, the entry's own page), so every later rule uses it."""
    items = _items(book)
    if len(items) < MIN_ITEMS:
        return
    dotted = any("." in it.e["num"] for it in items)
    if not dotted:
        from .evidence import map_printed
        known = sum(1 for it in items if map_printed(book, it.e["series"], it.k)[1] >= 3)
        if 2 * known >= len(items):
            return                        # its page numbers are readable: they say it directly
    gaps = [_gap(a, b) for a, b in zip(items, items[1:])]
    if sum(1 for g, _ in gaps if g) < max(2, len(gaps) // 2):
        return                            # no lengths to fit
    lengths = [g for g, _ in gaps] + [items[-1].last]
    score, direct = _evidence(book, items, lengths)
    front = [c for c in book.contents_pages if c <= max(30, book.n // 10)]
    first = max(front, default=0) + 1
    if first + len(items) > book.n:
        return
    pages = _best_chain(score, [_gap_cost(g, x, book.n) for g, x in gaps], first)
    for i, (it, p) in enumerate(zip(items, pages)):
        it.page, it.direct = p, bool(direct[i, p])
    good, fitted = _hold(items, gaps)
    anchored = sum(it.direct for it in items)
    known_gaps = sum(1 for g, _ in gaps if g)
    log.info("contents fitted", extra={"pages": pages, "anchored": anchored, "lengths_met": fitted,
                                        "lengths": known_gaps})
    if anchored < max(2, (len(items) + 1) // 2) or 3 * fitted < 2 * known_gaps:
        return
    _confirm(book, items)
    new = 0
    for it in items:
        if not it.placed:
            continue
        e, c = it.e, it.c
        if "." in e["num"]:
            if c in book.dotted and book.dotted[c] != it.page:
                continue                  # two or more page numbers read here say otherwise
            new += c not in book.dotted
            book.dotted[c] = it.page
            if it.last and c not in book.chapter_runs:
                nxt = min((x.page for x in items if x.page > it.page), default=book.n + 1)
                book.chapter_runs[c] = (it.page, min(it.page + it.last - 1, nxt - 1, book.n))
        else:
            new += 1
            e["fit"] = it.page
        if not it.direct:
            book.by_length.add(it.page)
    if new:
        book.notes.append(f"contents: {len(items)} sections placed together by the lengths the list prints "
                          f"({anchored} confirmed on their own pages, {fitted} of {known_gaps} lengths met).")


def _confirm(book: Book, items: list[Item]) -> None:
    """Look at the picture of each first page whose hidden text does not print
    the title (decorated opening pages often read as noise). Where the picture
    prints it, the page is read from its picture from then on."""
    unsure = []
    for it in items:
        if it.placed and len(it.key) >= 6:
            if prints_title(book.page(it.page).rows, it.key):
                it.direct = True
                book.confirmed.add(it.page)
            elif book.page(it.page).src == "text":
                unsure.append(it)
    if not unsure or book.peek is None:
        return
    seen = book.peek([it.page for it in unsure])
    for it in unsure:
        pic = seen.get(it.page)
        if pic is not None and prints_title(pic.rows, it.key):
            p = book.page(it.page)
            p.rows, p.src, p.full = pic.rows, "ocr", True
            it.direct = True
            book.confirmed.add(it.page)
    later = [it for it in unsure if not it.direct]
    near = book.peek([q for it in later for q in (it.page - 1, it.page + 1) if 1 <= q <= book.n]) if later else {}
    taken = {it.page for it in items} | book.contents_pages      # (the list itself prints every title)
    for it in later:
        for q in (it.page - 1, it.page + 1):
            if q in near and q not in taken and prints_title(near[q].rows, it.key):
                taken.add(q)
                it.page, it.direct = q, True
                p = book.page(q)
                p.rows, p.src, p.full = near[q].rows, "ocr", True
                book.confirmed.add(q)
                break


# ---------------------------------------------------------------------------
# the finished plan against the contents list

def listed_chapters(book: Book) -> list[ListedChapter]:
    """The chapters the book's contents list names, for the plan's check and
    for the table of start pages."""
    front = {c for c in book.contents_pages if c <= max(30, book.n // 10)}
    out = []
    for e in book.entries:
        if e["page"] not in front or e.get("inside") or _entry_kind(e) in ("front", "part", "unit"):
            continue
        title = roman_appendix(clean_title(re.sub(r"\s+", " ", e["title"])))
        m = re.match(r"^\W{0,2}(\d{1,2})\s*[.):]?\s+(.*)$", title)
        pre = e["series"].upper() + "." if e["series"] else ""
        printed = pre + e["num"]
        last = e.get("last") or e.get("end")
        if e.get("own"):                       # "P.E.1 - P.E.76": the section's own page numbers
            pre, first, last = e["own"]
            out.append(ListedChapter(number=m.group(1) if m else "", title=m.group(2) if m else title,
                                     printed=f"{pre}{first} - {pre}{last}", page=e.get("pdf"), pages=last - first + 1))
            continue
        if last:
            printed += " - " + (pre or (e["num"].split(".")[0] + "." if "." in e["num"] else "")) + str(last)
        first = int(e["num"].split(".")[-1])
        out.append(ListedChapter(number=m.group(1) if m else "", title=m.group(2) if m else title, printed=printed,
                                 page=e.get("pdf"), pages=last - first + 1 if last and last >= first else None))
    return out


FRONT_LONG = 24       # pages: 40 books read by eye have 17 at most before their first chapter
FRONT_WHY = ("No chapter was found in the first {n} pages, which is long for front pages: a chapter may begin in them. "
             "Look through them before you say they are right.")


def _not_found(sections: list[Section], listed: list[ListedChapter]) -> tuple[list[ListedChapter], list[tuple[str, int]]]:
    """(the numbered chapters the contents page lists that no section starts, the listed chapters
    cut again inside their own pages as (number, page))."""
    chapters = [s for s in sections if s.kind == SectionKind.CHAPTER and s.included]
    starts = sorted(s.start_page for s in sections)
    begins = sorted(s.start_page for s in chapters)      # (a paper's solutions do not cut it)
    last = max((s.end_page for s in sections), default=0)
    missing, cut, ended = [], [], False
    for c in (c for c in listed if c.number):
        at = next((q for q in (c.page, c.page - 1, c.page - 2, c.page + 1) if q in starts), None) if c.page else None
        if at is None:
            at = next((x.start_page for x in chapters if x.number == c.number and len(letters(c.title)) >= 5
                       and similar(letters(x.title), letters(c.title), 0.8)), None)
        if at is None:
            if not ended:
                missing.append(c)
            continue
        # one volume of a book in two: its list goes on after the last page of this file
        ended = bool(c.pages) and at + c.pages - 1 >= last - 3
        # a start inside the pages the list gives the chapter, before the next listed one
        nxt = min((x.page for x in listed if x.page and x.page > at + 1), default=10 ** 6)
        inner = [q for q in begins if c.pages and at < q < min(nxt - 2, at + 0.9 * c.pages)]
        if inner:
            cut.append((c.number, inner[0]))
    return missing, cut


def ask_missing(book: Book, sections: list[Section], listed: list[ListedChapter], asked: list[Suggestion]) -> list[Suggestion]:
    """A question for every chapter the contents page lists that the plan has not, where none was
    asked. One was lost in 160 "front" pages with its name read and nothing said (1 Jan 2027)."""
    out = []
    for c in _not_found(sections, listed)[0]:
        name = letters(c.title)
        if len(name) < 3 or any(similar(letters(g.title), name, 0.8) or name in letters(g.title) for g in asked + out):
            continue
        page = c.page or (book.dotted.get(int(c.number)) if c.printed.startswith(f"{c.number}.1 ") else None)
        out.append(Suggestion(page, f"{c.number}. {c.title}", SectionKind.CHAPTER.value,
                              f"The contents list names it (printed page {c.printed}), but "
                              + (f"nothing starts there, on page {page} of this PDF." if page else
                                 "that page number could not be matched to a page of this PDF."), "contents"))
    return out


def doubt_long_front(sections: list[Section]) -> None:
    """Many pages before the first chapter are one to look at, never "sure"."""
    s = sections[0] if sections else None
    if s is not None and s.kind == SectionKind.FRONT_MATTER and s.end_page > FRONT_LONG and s.certainty == Certainty.SURE:
        s.certainty, s.why = Certainty.CHECK, FRONT_WHY.format(n=s.end_page)


def check_plan(sections: list[Section], listed: list[ListedChapter]) -> str:
    """"" when the plan holds together, else why not, in one plain line: every
    chapter number once and in order, every listed chapter started, and
    lengths as the contents list prints them."""
    chapters = [s for s in sections if s.kind == SectionKind.CHAPTER and s.included]
    numbered = [s for s in chapters if s.number.isdigit()]
    # a back section after the last chapter can carry a stray number from its own list ("1.
    # Answers"): not a second chapter 1 when its name is another one (two such at most)
    for _ in range(2):
        end = numbered[-1] if numbered else None
        if not any((x.part, int(x.number)) == (end.part, int(end.number))
                   and not similar(letters(x.title), letters(end.title), 0.6) for x in numbered[:-1]):
            break
        numbered.pop()
    numbers = [(s.part, int(s.number)) for s in numbered]
    twice = [(k, v) for k, v in Counter(numbers).items() if v > 1]
    if twice:
        (_, num), times = max(twice, key=lambda x: x[1])
        return f"Chapter {num} starts {times} times in the plan."
    for (pa, a), (pb, b) in zip(numbers, numbers[1:]):
        if pa == pb and b < a:
            return f"Chapter {b} comes after chapter {a} in the plan."
    lost, cut = _not_found(sections, listed)
    missing = [c.number for c in lost]
    if missing:
        return (f"The contents page lists chapter{'s' if len(missing) > 1 else ''} {', '.join(missing[:8])}"
                f"{' ...' if len(missing) > 8 else ''}, not found in the book.")
    if cut:
        return (f"Chapter {cut[0][0]} is cut again at page {cut[0][1]}, inside the pages the contents page gives it.")
    return ""


def drop_repeats(starts: list) -> list:
    """The same chapter never starts twice: 'Chapter 3 . Collection of Data'
    heading page after page is its running header. The first stays; a later
    one the contents list or a bookmark names is left alone."""
    out: list = []
    cur = None
    for s in starts:
        numbered = s.kind == "chapter" and s.number is not None
        if numbered and cur is not None and s.number == cur.number \
                and not any(c.source in ("contents", "bookmarks") for c in s.clues) \
                and all(0 <= c.y < 0.14 for c in s.clues if c.source == "heading"):
            a, b = fold(_title_key(cur.title)), fold(_title_key(s.title))
            if min(len(a), len(b)) >= 6 and (a in b or b in a or similar(a, b, 0.85)):
                continue
        if numbered:
            cur = s
        out.append(s)
    return out


def doubt_lengths(book: Book, starts: list) -> None:
    """A start that only the list's lengths put there is one to check."""
    for s in starts:
        if s.page in book.by_length and not s.doubt:
            s.doubt = PLACED_WHY

