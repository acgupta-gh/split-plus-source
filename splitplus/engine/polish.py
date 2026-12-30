"""The last tidy-up of a plan: chapter names, numbers and doubts.

Found on his first real split (a 780-page scanned textbook, 8 Dec 2026): every
chapter start was right, yet the plan read badly, because the names came from
a badly scanned contents page ("0 Accounting Equation", "Special Purpos~ Books
I-Cash Bciok"), one heading inside a chapter (printed page 20.4) became a
chapter of its own, and right chapters were left "check".

General rules only, none tuned to one book:

* drop_inside_numbered: a start with no name, number or contents entry behind
  it, on a page whose printed number says it is page k >= 2 of a chapter that
  starts earlier (20.4 after 20.1), is inside that chapter, not a new one.
* polish:
  - the name is read from the chapter's own opening page (the big lines above
    "Learning Objectives"), when that page clearly opens a chapter and the
    name agrees with the one found before (or none was found);
  - words the scan misread are put right from the book's own words ("Accounring"
    -> "Accounting": the right word is printed hundreds of times, the wrong one
    once); a number or stray letter in front of the name goes (the number has
    its own field);
  - chapter numbers that run 1, 2, ... N get a missing or misread one filled
    in only where both neighbours agree (Parts that restart at 1 are left);
  - a "check" chapter becomes sure only when three signs agree: the word
    CHAPTER on its page, a number that fits the run, and a contents entry of
    the same name.

Starts are never moved and pages never change hands, so a plan still tiles
the book exactly as before.
"""
from __future__ import annotations

import difflib
import re
from collections import Counter

from ..models import Certainty, Section, SectionKind
from .evidence import RUN_PAGES, Book, _openers_in
from .plan import Start, _alike
from .text import RE_OPENER_MARK, RE_PART, clean_title, dense, letters, norm_heading, roman_appendix

TOP_BAND = 0.36
RE_STOP = re.compile(r"(?:objectiv|thischapter|learningout|chapteroverview|afterstudying|inthischapter|"
                     r"leamingobj|learningobj|cruxof|crux$|chapteratagl|conceptmap|keyconcepts|"
                     r"ataglance|multiplechoice)")


def _stop(r) -> bool:
    return bool(RE_STOP.search(r.dense) or RE_OPENER_MARK.search(r.dense))
RE_WORD = re.compile(r"[A-Za-z]+")


# ---------------------------------------------------------------------------
# a start inside a chapter's own printed page run

def inside_numbered(book: Book, page: int | None, start_pages: set[int]) -> bool:
    """The page is printed c.k (k >= 2) of a chapter c whose page c.1 is a start."""
    ck = book.chapter_of(page) if page else None
    if ck and ck[1] >= 2 and page - (ck[1] - 1) in start_pages:
        return True
    ck = book.dotted_pages.get(page) if page else None
    return bool(ck and ck[1] >= 2 and book.dotted.get(ck[0]) == page - (ck[1] - 1)
                and page - (ck[1] - 1) in start_pages)


def drop_inside_numbered(book: Book, starts: list[Start]) -> list[Start]:
    pages = {s.page for s in starts}
    out = []
    for s in starts:
        named = s.number is not None or any(c.source in ("contents", "bookmarks", "folio") for c in s.clues)
        # a start a planning rule made on purpose (a Unit's end-of-unit question
        # section, answers, a block of papers) carries its reason in .doubt: kept
        if not named and not s.doubt and s.kind in ("", "chapter") and inside_numbered(book, s.page, pages):
            ck = book.chapter_of(s.page) or book.dotted_pages[s.page]
            book.notes.append(f"Page {s.page} is printed {ck[0]}.{ck[1]}: inside chapter {ck[0]}, "
                              "so its heading is not a new chapter.")
            continue
        out.append(s)
    return out


# ---------------------------------------------------------------------------
# names

def _vocab(book: Book) -> Counter:
    words = getattr(book, "_tidy_vocab", None)
    if words is None:
        words = Counter()
        for p in book.pages:
            for r in p.rows:
                words.update(w.lower() for w in RE_WORD.findall(r.readable) if len(w) >= 3)
        book._tidy_vocab = words
    return words


SMALL = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "into", "of", "on", "or", "the", "to", "with"}


def _split_run(word: str, vocab: Counter) -> str:
    """A name the scan ran together ('AdmissionofaPartner', 'PolicyMeasures')
    is split into the book's own words. Only where every piece is a small
    joining word or a word of 4+ letters the book prints at least 5 times, and
    a joining word sits INSIDE it or a capital starts a piece: a real long word
    ('Information' = in + form + at + ion) is never cut."""
    lw = word.lower()
    if len(lw) < 10 or vocab[lw] >= 50:
        return word
    n = len(lw)
    best: list = [None] * (n + 1)
    best[0] = []
    for i in range(1, n + 1):
        for j in range(max(0, i - 20), i):
            if best[j] is None:
                continue
            piece = lw[j:i]
            if piece in SMALL or (len(piece) >= 4 and vocab[piece] >= 5):
                cand = best[j] + [(j, i)]
                if best[i] is None or len(cand) < len(best[i]):
                    best[i] = cand
    seg = best[n]
    if not seg or len(seg) < 2:
        return word
    inner_small = any(lw[a:b] in SMALL for a, b in seg[1:-1])
    capital = any(word[a].isupper() for a, _ in seg[1:])
    if not (inner_small or capital) or lw[seg[0][0]:seg[0][1]] in SMALL or lw[seg[-1][0]:seg[-1][1]] in SMALL:
        return word
    return " ".join(word[a:b] for a, b in seg)


def _small_tail_or_run(piece: str, vocab: Counter) -> str:
    out = _split_run(piece, vocab) if len(piece) >= 10 else piece
    return out if out != piece else _small_tail(piece, vocab)


def drop_own_initials(title: str) -> str:
    """'Practice Set-3 Ps': a last word that is only the initials of the
    words before it (the book's own label, 'PS') is not part of the name."""
    m = re.match(r"^(.*\S)\s+([A-Za-z]{2,4})$", title)
    if not m:
        return title
    words = [w for w in re.findall(r"[A-Za-z]+", m.group(1)) if w.lower() not in SMALL]
    if len(words) >= len(m.group(2)) and "".join(w[0] for w in words[:len(m.group(2))]).lower() == m.group(2).lower():
        return m.group(1).rstrip(" -,:")
    return title


def _split_camel(word: str) -> str:
    """Words run together with their capitals kept ('LearnByDoing',
    'PuttingItTogether'): split where a small letter meets a capital, when every
    piece keeps 2+ letters. A short word with one capital inside ('McGraw',
    'PowerPoint') stays."""
    pieces = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", word)
    if "".join(pieces) != word or len(pieces) < 2 or any(len(x) < 2 for x in pieces[1:]):
        return word
    if len(pieces) == 2 and len(word) < 12:
        return word
    return " ".join(pieces)


TAIL_SMALL = ("and", "of", "in", "to", "the", "for", "with", "on", "by", "from", "into")


def _small_tail(piece: str, vocab: Counter) -> str:
    """A piece of a capitals-run name with a joining word glued to its end
    ('Supplyand', 'Changesin'): split it off where the rest is a word the book prints."""
    lw = piece.lower()
    for s in sorted(TAIL_SMALL, key=len, reverse=True):
        head = lw[:-len(s)]
        if lw.endswith(s) and len(head) >= 4 and vocab[head] >= 3 and vocab[lw] < 3:
            return f"{piece[:-len(s)]} {piece[-len(s):]}"
    return piece


def split_runs(title: str, vocab: Counter) -> str:
    t = re.sub(r"[A-Za-z]{10,}", lambda m: _split_run(m.group(0), vocab), title)

    def camel(m: re.Match) -> str:
        out = _split_camel(m.group(0))
        if out == m.group(0):
            return out
        return " ".join(_small_tail_or_run(x, vocab) for x in out.split())
    t = re.sub(r"(?<![A-Za-z])[A-Za-z]{8,}(?![A-Za-z])", camel, t)
    # 'Module1:Economic' -> 'Module 1: Economic'
    t = re.sub(r"(?i)\b(module|unit|chapter|lesson|part|section|topic)(?=\d)", r"\1 ", t)
    return re.sub(r"(?<=\w):(?=[A-Za-z])", ": ", t)


def _junk_row(text: str, vocab: Counter) -> bool:
    """A heading row of scan noise ('RY H RTANS ER EQUE TIONS'): broken into
    fragments (a third of its pieces are 1-2 letters and no joining word) AND
    most of its longer words are not the book's. A real title of rare words
    ('Introduction to Accounting' printed once) is not noise."""
    toks = RE_WORD.findall(text)
    ws = [w.lower() for w in toks if len(w) >= 3]
    bits = [t for t in toks if len(t) <= 2 and t.lower() not in SMALL]
    return bool(ws) and len(bits) * 3 >= len(toks) and sum(1 for w in ws if vocab[w] >= 2) / len(ws) < 0.5


def _chapter_word(tok: str) -> bool:
    t = letters(tok)
    return 5 <= len(t) <= 9 and difflib.SequenceMatcher(None, t, "chapter").ratio() >= 0.7


def _clean_row(text: str) -> tuple[str, bool]:
    """A heading row made readable; also whether it began with a dash (the
    title runs on from the row above: 'Special Purpose Books I' / '=-Cash Book')."""
    toks = [t for t in text.split() if not _chapter_word(t)]
    s = " ".join(toks)
    s = re.sub(r"(?<=[a-z])\.(?=[a-z])", " ", s)                 # 'Accounting.of' -> 'Accounting of'
    s = re.sub(r"\s*[\u2014\u2013]\s*", " - ", s)                    # a long dash is a dash
    s = re.sub(r"[^A-Za-z0-9&(),'\-:/. ]", " ", s)                # stray marks of the scan
    dash = bool(re.match(r"^[\s=~_]*-", s))
    s = re.sub(r"^[\W\d_]+", "", s)                               # '3, , Accounting', '2 0 Records'
    s = re.sub(r"^[lIO]\s+(?=[A-Z])", "", s) if len(toks) > 1 else s   # a lone misread digit in front
    s = re.sub(r"\s+\d{1,2}$", "", s.rstrip(" :"))                # the chapter's own number beside it
    s = re.sub(r"[\s:.]+$", "", s)
    s = re.sub(r"(?:\s*,)+", ",", s)                              # 'Accounting, ,' -> 'Accounting,'
    return re.sub(r"\s+", " ", s).strip(), dash


def _head_rows(book: Book, no: int) -> list:
    """The rows of the page's top band above its 'Learning Objectives' line."""
    out = []
    for r in sorted(book.page(no).top(TOP_BAND), key=lambda r: r.y):
        if _stop(r):
            break
        out.append(r)
    return out


def _running(book: Book) -> set[str]:
    """Lines printed at the top of many pages (the author's or book's running
    header, 'dr deepashree'): never part of a chapter's name."""
    got = getattr(book, "_tidy_running", None)
    if got is None:
        seen: Counter = Counter()
        for p in book.pages:
            seen.update({letters(r.text) for r in p.top(0.15) if len(letters(r.text)) >= 4})
        got = {k for k, c in seen.items() if c >= max(5, book.n // 20)}
        book._tidy_running = got
    return got


def _has_chapter_word(book: Book, no: int) -> bool:
    return any(_chapter_word(t) for r in _head_rows(book, no) for t in r.text.split())


RE_PLACEHOLDER = re.compile(r"^\W*chapter\s*\d{1,2}\W*$", re.I)


def page_title(book: Book, no: int, least: int = 5) -> str:
    """The big title lines printed at the top of a chapter's opening page, or "".

    Read only where the page clearly opens a chapter: the word CHAPTER or a
    'Learning Objectives' line in its top band. Bracketed subtitles and the
    small print under the title are left out."""
    if not 1 <= no <= book.n:
        return ""
    rows = _head_rows(book, no)
    opener = _has_chapter_word(book, no) or any(_stop(r) for r in book.page(no).top(TOP_BAND))
    if not opener:
        return ""
    keep = []
    running = _running(book)
    vocab = _vocab(book)
    for r in rows:
        if re.match(r"^[^A-Za-z0-9(]{0,3}\(", r.readable):
            break                                               # '(Meaning and Objectives ...)'
        if letters(r.text) in running or RE_PART.match(norm_heading(r.dense)) \
                or re.match(r"^\W*part\W", r.readable, re.I):
            continue                                            # a running header; a Part heading above
        text, dash = _clean_row(r.readable)
        if len(letters(text)) < 3 or not re.search(r"[A-Za-z]{3}", text) or _junk_row(text, vocab):
            continue
        keep.append((r.size, text, dash))
    if not keep:
        return ""
    top = max(sz for sz, _, _ in keep)
    out = ""
    for sz, text, dash in keep:
        if sz < 0.6 * top:
            continue
        if not out:
            out = text
        elif out.endswith("-") or dash:
            out = out.rstrip(" -") + " - " + text.lstrip(" -")
        else:
            out = f"{out} {text}"
    out = re.sub(r"\s+-\s*|\s*-\s+", " - ", out).strip(" -,.")
    return out if len(letters(out)) >= least else ""


def _known_share(title: str, vocab: Counter) -> float:
    ws = [w.lower() for w in RE_WORD.findall(title) if len(w) >= 3]
    if not ws:
        return 0.0
    return sum(1 for w in ws if vocab[w] >= 2) / len(ws)


def trim_junk_tail(title: str, vocab: Counter) -> str:
    """'Cash Flow Statement TDPIC-Wl iE QUE iTID i': a banner the scan
    garbled, glued after the name. A trailing run of 3+ pieces that are broken
    bits (1-2 letters, not a joining word) or words the book never prints
    again is dropped when at least two of the book's words stay."""
    toks = title.split()

    def junk(tok: str) -> bool:
        ws = re.findall(r"[A-Za-z]+", tok)
        return not ws or all((len(w) <= 2 and w.lower() not in SMALL) or (len(w) >= 3 and vocab[w.lower()] < 2)
                             for w in ws)
    k = len(toks)
    while k > 0 and junk(toks[k - 1]):
        k -= 1
    keep = toks[:k]
    if len(toks) - k >= 3 and sum(1 for w in keep if len(w) >= 3 and vocab[letters(w)] >= 2) >= 2:
        return " ".join(keep).rstrip(" -,:")
    return title


def _ocr_key(word: str) -> str:
    """A word with a scan's usual look-alikes evened out."""
    w = word.lower()
    for a, b in (("rn", "m"), ("vv", "w"), ("nv", "m"), ("cl", "d"), ("0", "o")):
        w = w.replace(a, b)
    return re.sub(r"[il1j|!]", "i", w)


def repair_words(title: str, vocab: Counter) -> str:
    """A word the scan misread is replaced by the book's own spelling of it.
    Only a same-length misreading ('Accounring' -> 'Accounting', one letter
    for another) of a form found at most once in the whole book, where the
    right form is printed at least ten times as often: a real but rarer word
    ('Basics' beside 'Basis') is never touched. A word the scan split
    ('C omparative') is joined first when the joined word is the book's."""
    title = re.sub(r"(?<=[A-Za-z])0(?=[A-Za-z])", "o", title)     # 'EcoN0Mlc': a nought inside a word
    title = re.sub(r"\b([A-Za-z]) ([a-z]{3,})\b",
                   lambda m: (m.group(1) + m.group(2)) if vocab[(m.group(1) + m.group(2)).lower()] >= 3
                   else m.group(0), title)
    common = None

    def fix(m: re.Match) -> str:
        nonlocal common
        w = m.group(0)
        lw = w.lower()
        if len(lw) < 5 or vocab[lw] >= 2:
            return w
        if common is None:
            common = [v for v, c in vocab.items() if c >= 10 and len(v) >= 5]
        near = [v for v in common if len(v) == len(lw)]
        best = difflib.get_close_matches(lw, near, n=1, cutoff=0.8)
        if not best:
            # the usual misreadings of a scan, evened out ('Unenvloyrnent' ->
            # 'unemployment', 'MathematlcaJ' -> 'mathematical'; 2.12, F5)
            key = _ocr_key(lw)
            best = [v for v in common if abs(len(v) - len(lw)) <= 2 and _ocr_key(v) == key][:1]
            if not best and len(lw) >= 8:
                like = [v for v in common if abs(len(v) - len(lw)) <= 2 and v[0] == lw[0]
                        and v[-2:] == lw[-2:]]      # same ending: never another form ('debenture(s)')
                best = difflib.get_close_matches(key, like, n=1, cutoff=0.86)
        if not best or vocab[best[0]] < 10 * max(1, vocab[lw]):
            return w
        v = best[0]
        return v.upper() if w.isupper() else (v.capitalize() if w[:1].isupper() else v)

    return RE_WORD.sub(fix, title)


def _strip_number(title: str) -> str:
    """'2. Basic Accounting Terms', '0 Accounting Equation', 'I Accounts ...',
    'IO. Accounts' (an OCR'd 10): the chapter's number has its own field; a
    number or stray letter in front of the name goes."""
    t = re.sub(r"^\W*(?:\d{1,2}|[Il1][O0o]|[IVXl]{1,4}|[0O]|i(?=\s*\.))(?:\s*[.:)\-]\s*|\s+)(?=[A-Z(])", "", title)
    return t if len(letters(t)) >= 3 else title


CONFUSED = {"g": "c", "c": "g"}


def _misread_first(title: str, vocab: Counter) -> str:
    """A first letter the scan misread: 'lntroduction', 'lmportant' (no English
    word begins ln- or lm-: the l is a capital I), and 'Gost' / 'Gase' where
    the book prints 'cost' / 'case' ten times as often."""
    title = re.sub(r"\bl(?=[nm][a-z]{2})", "I", title)

    def fix(m: re.Match) -> str:
        w = m.group(0)
        other = CONFUSED.get(w[0].lower())
        if other is None or vocab[other + w[1:].lower()] < 10 * max(1, vocab[w.lower()]):
            return w
        return (other.upper() if w[0].isupper() else other) + w[1:]
    return re.sub(r"[A-Za-z]{4,}", fix, title)


RE_LEAD_CH = re.compile(r"^\W*(?:chapter|chap|ch)\s*[-.]?\s*(\d{1,2})\s*[:.\-]?\s*(?=[A-Za-z(])", re.I)
RE_LEAD_C = re.compile(r"^\W*c\s*-\s*(\d{1,2})\s*[:.]\s*(?=[A-Za-z(])", re.I)


def lead_number(title: str) -> tuple[str, str | None]:
    """'Chapter-3: Dissolution ...', 'C-7:Problems ...', 'chapter 7 Employment',
    '2. Basic ...': the name without its number, and the number printed in
    front of it (None for a misread one like 'IO.' or none at all)."""
    for rx in (RE_LEAD_CH, RE_LEAD_C):
        m = rx.match(title)
        if m and len(letters(title[m.end():])) >= 3:
            return title[m.end():], str(int(m.group(1)))
    rest = _strip_number(title)
    m = re.match(r"^\W*(\d{1,2})(?:\s*[.:)\-]\s*|\s+)(?=[A-Z(])", title)
    return rest, (str(int(m.group(1))) if m and rest != title else None)


# a bookmark that is a file's name, left by the tool that joined the book's files
# ('Final 004', 'Probability pdf', 'Lesson 13.pmd pdf', 'COMPUTER PDF-converted 1', '3.pdf')
# a file's own words only at the END of the name: 'Probability pdf', '3.pdf',
# 'Lesson 13.pmd pdf', 'Notes (2).pdf'; never 'Working with PDF Files'
_EXT_END = r"(?:[\s._-]*(?:pdf|pmd|docx?|indd|jpe?g)\b)+(?:\s*\(?\d{1,2}\)?)?\W*$"
RE_FILE_MARK = re.compile(r"(?i)" + _EXT_END + r"|-?converted\s*\d*\s*$|^\W*(?:final\W*)+\d+\W*$")
RE_FILE_JUNK = re.compile(r"(?i)-?converted\s*\d*\s*$")
RE_FILE_EXT = re.compile(r"(?i)" + _EXT_END)
RE_WEAK_NAME = re.compile(r"(?i)^\W*(?:(?:lesson|chapter|unit|ch|l|part)\W*)?[0-9ivx]{0,4}\W*$")


def file_name(title: str) -> bool:
    """The name is a file's name, not the chapter's: 'Final 004', 'Probability pdf', '3.pdf'."""
    return bool(RE_FILE_MARK.search((title or "").replace("_", " ")))


def weak_name(title: str) -> bool:
    """A name that says only where the chapter sits: '3', 'Lesson 13', 'L1', 'Chapter 7'."""
    return bool(RE_WEAK_NAME.match(title or "")) or len(letters(title or "")) < 3


def _file_rest(title: str) -> str:
    """What is left of a file-name bookmark once the file's own words go:
    'Probability pdf' -> 'Probability'; 'Final 004' -> ''; 'Revision Test 1.pdf' ->
    'Revision Test 1' (a real name's own number stays)."""
    t = RE_FILE_JUNK.sub("", title.replace("_", " "))
    t = RE_FILE_EXT.sub("", t)
    t = re.sub(r"\s*\(\d{1,2}\)\s*$", "", t)                       # 'Notes (2)': a copy's mark
    t = re.sub(r"\s+", " ", t).strip(" -_.,")
    return "" if re.match(r"(?i)^(?:final\W*)+\d*$", t) else t     # 'Final Final 7': a draft's number


def clue_name(book: Book, no: int) -> str:
    """The best name the page's own evidence gives a chapter that starts there:
    the book's contents line for it, else its chapter heading, else its
    strongest heading. Running headers never."""
    clues = [c for c in book.clues.get(no, []) if c.source in ("contents", "heading")
             and len(letters(c.title)) >= 3 and not weak_name(c.title)]
    if not clues:
        return ""
    best = max(clues, key=lambda c: (c.source == "contents", c.kind == "chapter", c.weight))
    t = re.sub(r"(?i)\s*\b(?:chapter|chap|ch)\s*[-.]?\s*\d{1,2}\W*$", "", best.title)  # 'Binomial Theorem Chapter 11'
    t = re.sub(r"(?i)^\W*lesson\s*\d{1,2}\W+", "", t)                                # 'Lesson 1 CONSIGNMENT'
    return t.strip() if len(letters(t)) >= 3 else best.title


def _end_number(title: str) -> str | None:
    m = re.search(r"(?i)\b(?:chapter|chap|ch|lesson)\s*[-.]?\s*(\d{1,2})\W*$|^\W*lesson\s*(\d{1,2})\b", title or "")
    return str(int(m.group(1) or m.group(2))) if m else None


def keeps_own_name(old: str) -> bool:
    """A start on a Part page keeps the Part's name ('Part B: Indian Economic
    Development'): the chapter name under it belongs to the next file."""
    return bool(re.match(r"^\W*part\b", old or "", re.I))


def _same_run(old: str, page: str) -> bool:
    """The old name's words are the first or the last words of the page's name."""
    ow = [w.lower() for w in RE_WORD.findall(old)]
    pw = [w.lower() for w in RE_WORD.findall(page)]
    k = len(ow)
    if not k or k > len(pw):
        return False

    def same(a: str, b: str) -> bool:
        return a == b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.85
    return all(map(same, ow, pw[:k])) or all(map(same, ow, pw[-k:]))


def _fuller(page: str, old: str, vocab: Counter, contents_words: list[str] | None = None) -> bool:
    """The name on the page is the one to use: nothing was found before; or
    what was found is a cut-off piece of it ('Sole Proprietorship' of
    'Financial Statements of Sole Proprietorship') AND every word the page
    adds is printed on the book's contents pages too (so a box title, 'LESSON
    AT A GLANCE', or a header never joins the name); or what was found is a
    garbled copy of it ('Special Purpos~ Books I-Cash Bciok'). A page name
    that only shares a word or two (a Part heading above) is not taken."""
    lp, lo = letters(page), letters(_strip_number(old))
    if len(lo) < 3:
        return True
    sm = difflib.SequenceMatcher(None, lo, lp, autojunk=False)
    covered = sum(b.size for b in sm.get_matching_blocks()) / len(lo)
    if len(lp) >= len(lo) + 3 and covered >= 0.85 and contents_words and _same_run(_strip_number(old), page):
        have = {w.lower() for w in RE_WORD.findall(old)}
        extra = [w.lower() for w in RE_WORD.findall(page) if len(w) >= 4 and w.lower() not in have]
        if extra and all(w in contents_words or difflib.get_close_matches(w, contents_words, n=1, cutoff=0.8)
                         for w in extra):
            return True
    garbled = _known_share(old, vocab) < 0.8 or re.search(r"[~=@#$%^*{}\[\]|\\]", old)
    return bool(garbled and covered >= 0.75 and _known_share(page, vocab) > _known_share(old, vocab))


def better_print(listed: str, page: str, vocab: Counter | None = None) -> bool:
    """The opener prints the listed name, a letter or a space apart ('ofa Partner',
    'Finn' for 'Firm'): its big print was read better than the small list's.
    Not when the opener's own reading is the misread one: a word of its the
    book prints ten times less often than the listed word it would replace
    ('Firm' printed 2,000 times, the opener's 'Finn' 6)."""
    a, b = ([w.lower() for w in RE_WORD.findall(t)] for t in (listed, page))
    if not b or a == b:
        return False                      # the same words: the list's own punctuation stays
    la, lb = letters(listed), letters(page)
    if not (abs(len(la) - len(lb)) <= 1 and difflib.SequenceMatcher(None, la, lb, autojunk=False).ratio() >= 0.92):
        return False
    if vocab is not None:
        gone = [w for w in a if len(w) >= 3 and w not in b]
        new = [w for w in b if len(w) >= 3 and w not in a]
        if gone and new and min(vocab[w] for w in new) * 10 < max(vocab[w] for w in gone):
            return False
    return True


def _tidy(title: str) -> str:
    t = re.sub(r"(?<=\w)\s*[=~]+[.\s]*(?=\w)", " - ", title)     # 'Procedures=.Rules' -> 'Procedures - Rules'
    t = re.sub(r"\s*[\u2014\u2013]\s*", " - ", t)                  # a long dash is a dash
    t = re.sub(r"[^A-Za-z0-9&(),'\-:/. ]", " ", t)
    t = re.sub(r"(?<=[a-z])\.(?=[a-z])", " ", t)
    t = re.sub(r"\s+\.+(?=\s)", " ", t)                              # a stray ' .. '
    t = re.sub(r"\s+-\s*|\s*-\s+", " - ", t)                          # 'Statements - With' stays spaced
    t = re.sub(r"\s+", " ", t)
    return clean_title(t, 110).strip(" -,'.")


def _on_contents(title: str, contents_words: list[str]) -> bool:
    """The chapter's name is printed on the contents pages (word by word, with
    the scan's misreadings allowed): most of its words of 4+ letters are there."""
    ws = [w.lower() for w in RE_WORD.findall(title) if len(w) >= 4]
    if not ws or not contents_words:
        return False
    hit = sum(1 for w in ws if w in contents_words
              or difflib.get_close_matches(w, contents_words, n=1, cutoff=0.8))
    return hit >= max(1, round(0.75 * len(ws))) and (len(ws) >= 2 or len(ws[0]) >= 7)


# ---------------------------------------------------------------------------
# the tidy-up

RE_NUMBER_ONLY = re.compile(r"^\W*(?:chapter|unit|lesson|ch)?\W*(\d{1,3})\W*$", re.I)


def _biggest_name(book: Book, page, vocab: Counter) -> str:
    """The name a chapter's opening page prints in its biggest type (top 60%
    of the page), for a chapter whose name is only its number ('Chapter 4' over
    'Presentation of Data', '2' beside 'Theory of Consumer Behaviour'). "" when
    no line stands out from the body text or its words are not the book's."""
    def once(s: str) -> str:
        return re.sub(r"^(.{4,}?)\s+\1$", r"\1", s.strip())         # text drawn twice: 'X, X,'
    body_sizes = sorted(r.size for r in page.rows if len(letters(once(r.text))) >= 20)
    body = body_sizes[len(body_sizes) // 2] if body_sizes else 0.0
    running = _running(book)
    cands = []
    for r in sorted(page.rows, key=lambda r: r.y):
        big = bool(body) and r.size >= 1.4 * body
        if r.y >= 0.7 or (letters(r.text) in running and not big) or RE_PART.match(norm_heading(r.dense)) \
                or re.match(r"^\W*part\W", r.readable, re.I):
            continue        # (the chapter's own name may run along its pages' tops in small type)
        text, _ = _clean_row(re.sub(r"(?i)^\W*(?:unit|lesson|module)\W*\d{1,3}\W*", "", once(r.readable)))
        if len(letters(text)) < 4 or not re.search(r"[A-Za-z]{3}", text) or _junk_row(text, vocab):
            continue
        cands.append((r.size, r.y, text))
    if not cands:
        return ""
    top = max(sz for sz, _, _ in cands)
    if body and top < 1.4 * body:
        return ""
    out, last = [], None
    for sz, y, text in cands:
        if sz < 0.8 * top:
            continue
        if last is not None and y - last > 0.18 or len(out) == 3:
            break               # (one name in very big type sits up to a sixth of the page per line)
        out.append(text)
        last = y
    name = re.sub(r"\s+", " ", " ".join(out)).strip(" -,.")
    return name if len(letters(name)) >= 5 and _known_share(name, vocab) >= 0.6 else ""


def _name_numbered(book: Book, chapters: list[Section], vocab: Counter) -> None:
    """Chapters named only by their number take the name their opening page
    prints big (2.12, F5). A scanned page read only in its top and bottom bands
    is read whole first (few pages: only these)."""
    bare = [s for s in chapters if RE_NUMBER_ONLY.match(s.title or "") and 1 <= s.start_page <= book.n]
    if not bare:
        return
    unread = [s.start_page for s in bare if not book.page(s.start_page).full]
    seen = book.peek(unread[:40]) if unread and book.peek is not None else {}
    for s in bare:
        name = _biggest_name(book, seen.get(s.start_page, book.page(s.start_page)), vocab)
        if name:
            s.number = s.number or RE_NUMBER_ONLY.match(s.title).group(1).lstrip("0") or "0"
            s.title = name


LISTED_CHAPTERS = 3    # so many numbered chapters in the list before a line without a number means something


def mark_back(book: Book, sections: list[Section]) -> None:
    """Back material is named so when the BOOK says it is: its contents list numbers the chapters and,
    after the last of them, gives this section no number and pages lettered on their own ('Past
    Examination Questions P.E.1 - P.E.76'). A section without a number alone says nothing: in three
    test books such a one is a chapter whose number was not read."""
    es = [e for e in book.entries if not e.get("inside")]
    for i, e in enumerate(es):
        if not e.get("pdf") or e.get("cnum") is not None or not (e.get("own") or e.get("series") and e.get("last")):
            continue
        if sum(1 for x in es[:i] if x.get("cnum") is not None and not x.get("series")) < LISTED_CHAPTERS \
                or any(x.get("cnum") is not None and not x.get("series") for x in es[i + 1:]):
            continue
        for s in sections:
            if s.kind == SectionKind.CHAPTER and s.start_page == e["pdf"] and not s.number:
                s.back = True


def polish(book: Book, sections: list[Section]) -> None:
    for s in sections:
        s.title = roman_appendix(s.title)
        if s.kind == SectionKind.CHAPTER and not s.number and re.match(r"(?i)appendix\b", s.title):
            s.kind = SectionKind.APPENDIX
    chapters = [s for s in sections if s.kind == SectionKind.CHAPTER]
    if not chapters:
        return
    vocab = _vocab(book)
    entries = [e.get("title", "") for e in book.entries]
    contents_words = sorted({w.lower() for no in book.contents_pages if 1 <= no <= book.n
                             for r in book.page(no).rows for w in RE_WORD.findall(r.readable) if len(w) >= 4})

    _name_numbered(book, chapters, vocab)

    # names
    for s in chapters:
        old = s.title
        if file_name(old):
            # a file's name as its bookmark ('Final 004', 'Probability pdf'): what is
            # left of it, or, when nothing real is left, the page's own name for it
            rest = _file_rest(old)
            if weak_name(rest):
                from_page = clue_name(book, s.start_page)
                if from_page:
                    s.number = s.number or (_end_number(from_page) or lead_number(from_page)[1] or "")
                    rest = from_page
            old = rest if len(letters(rest)) >= 1 else old
            s.title = old
        # a start on a Part page keeps the Part's name ('Part B: Indian Economic Development')
        unnamed = bool(RE_PLACEHOLDER.match(old or ""))     # its line of the contents list lost its words
        on_page = "" if keeps_own_name(old) else page_title(book, s.start_page, 4 if unnamed else 5)
        on_page = _misread_first(on_page, vocab)
        if unnamed and on_page and _known_share(on_page, vocab) >= 0.7:
            new = on_page
        elif on_page and _known_share(on_page, vocab) >= 0.7 and _fuller(on_page, old, vocab, contents_words):
            new = on_page
        elif s.start_page in book.confirmed and better_print(_strip_number(old), on_page, vocab):
            s.number = s.number or (lead_number(old)[1] or "")
            new = on_page
        else:
            new = old
        new = re.sub(r"(?<=[a-z])'(?=[a-z]{4})", "-", new)     # "Multi'disciplinary": a hyphen read as a speck
        new, lead = lead_number(_misread_first(_tidy(new), vocab))
        new = _tidy(trim_junk_tail(repair_words(split_runs(new, vocab), vocab), vocab))
        if len(letters(new)) >= 3:
            s.title = new
        if lead and not s.number:
            s.number = lead                 # 'C-7: Problems ...' is chapter 7

    # other named sections (an appendix, a back section) are re-spaced the same
    # way ('IntroductiontoGraphsinEconomics', 2.12, F5)
    for s in sections:
        if s.kind not in (SectionKind.CHAPTER, SectionKind.FRONT_MATTER) and s.title:
            new = _tidy(split_runs(s.title, vocab))
            if len(letters(new)) >= 3:
                s.title = new
        if s.kind != SectionKind.FRONT_MATTER and s.title:
            s.title = drop_own_initials(s.title)

    # numbers: fill a missing or misread one where both neighbours agree
    def num(s: Section) -> int | None:
        return int(s.number) if str(s.number).isdigit() else None

    for i, s in enumerate(chapters):
        prev = num(chapters[i - 1]) if i > 0 else None
        nxt = num(chapters[i + 1]) if i + 1 < len(chapters) else None
        cur = num(s)
        want = None
        if prev is not None and nxt is not None and nxt == prev + 2:
            want = prev + 1
        elif prev is None and i == 0 and nxt is not None and nxt in (2,):
            want = 1
        elif nxt is None and prev is not None and i == len(chapters) - 1 and i >= 3:
            run = [num(c) for c in chapters[:i]]
            if run == list(range(run[0] or -9, (run[0] or -9) + i)) and str(prev + 1) in dense(
                    " ".join(r.readable for r in book.page(s.start_page).top(TOP_BAND))):
                want = prev + 1
        if want is not None and cur != want:
            s.number = str(want)

    # a right chapter left "check": sure when three signs agree
    for i, s in enumerate(chapters):
        if s.certainty != Certainty.CHECK or num(s) is None:
            continue
        prev = num(chapters[i - 1]) if i > 0 else None
        nxt = num(chapters[i + 1]) if i + 1 < len(chapters) else None
        fits = ((prev is None or prev == num(s) - 1) and (nxt is None or nxt == num(s) + 1)
                and (prev is not None or nxt is not None))
        listed = (any(_alike(s.title, t) for t in entries if len(letters(t)) >= 5)
                  or _on_contents(s.title, contents_words))
        if _has_chapter_word(book, s.start_page) and fits and listed:
            s.certainty = Certainty.SURE
            s.why = ""

    mark_back(book, sections)
    doubt_against_print(book, sections)


# ---------------------------------------------------------------------------
# a sure start the book's own print places elsewhere

LOOK = 6          # pages from a start whose printed c.k numbers are read for it
NEAR = 2          # pages before a start where its own opening page may sit


def _print_runs(book: Book) -> set[tuple[int, int]]:
    """(c, page of c.1) for each chapter the book's own c.k page numbers
    place: RUN_PAGES or more numbers read in step. A book numbered by Unit
    ('2.1 ... 2.24' holds two chapters) says nothing about chapters."""
    cnt = Counter((c, no - (k - 1)) for no, (c, k) in book.dotted_pages.items())
    out = set()
    for (c, first), v in cnt.items():
        if v < RUN_PAGES or not 1 <= first <= book.n:
            continue
        last = max(no for no, (c2, k) in book.dotted_pages.items() if c2 == c and no - (k - 1) == first)
        if len(_openers_in(book, first, last)) <= 1:
            out.add((c, first))
    return out


def _same_name(a: str, b: str) -> bool:
    la, lb = letters(_strip_number(a or "")), letters(_strip_number(b or ""))
    if min(len(la), len(lb)) < 6:
        return False
    return la in lb or lb in la or difflib.SequenceMatcher(None, la, lb, autojunk=False).ratio() >= 0.85


UNREAD_NEAR = 3     # pages: how far from an unread page a start is still in doubt


def doubt_near_unread(sections: list[Section], unread: list[int]) -> None:
    """A start with an unread page close by is never SURE: the heading that belongs there,
    or the one that would have put the start on another page, may be on the unread page."""
    for s in sections:
        q = min(unread, key=lambda p: abs(p - s.start_page))
        if abs(q - s.start_page) <= UNREAD_NEAR:
            s.certainty = Certainty.CHECK
            s.why = (f"Page {q} could not be read, so this section may begin on another page. "
                     f"Check which page is its first. {s.why}").strip()


def doubt_against_print(book: Book, sections: list[Section]) -> None:
    """A start may be SURE only when the book's own print agrees with it. When
    the c.k page numbers on the pages after it put the chapter's page 1
    somewhere else (one or two pages before it, inside the chapter before; or
    the start page itself is printed as page k of another chapter), or the
    chapter's own opening page, printing its name, sits just before it, the
    start is CHECK, saying why. Starts are not moved."""
    runs = _print_runs(book)
    for i, s in enumerate(sections):
        if s.kind != SectionKind.CHAPTER or s.certainty != Certainty.SURE:
            continue
        prev = sections[i - 1].start_page if i else 0
        nxt = sections[i + 1].start_page if i + 1 < len(sections) else book.n + 1
        why = ""
        votes: Counter = Counter()
        for no in range(s.start_page, min(s.start_page + LOOK, max(nxt, s.start_page + 1), book.n + 1)):
            ck = book.dotted_pages.get(no)
            if ck and (ck[0], no - (ck[1] - 1)) in runs:
                votes[(ck[0], no - (ck[1] - 1))] += 1
        if votes:
            (c, first), v = votes.most_common(1)[0]
            own = book.dotted_pages.get(s.start_page)
            if v >= 2 and prev < first < s.start_page:
                why = (f"The book's own page numbers put page {c}.1 at page {first}, before this start "
                       f"(page {s.start_page}): check where the chapter begins.")
            elif v >= 2 and first > s.start_page and own and own[0] != c and own[1] >= 2:
                why = (f"Page {s.start_page} is printed {own[0]}.{own[1]}, inside chapter {own[0]}; the book's own "
                       f"page numbers put page {c}.1 at page {first}: check where the chapter begins.")
        if not why and len(letters(s.title)) >= 6 and not page_title(book, s.start_page):
            for q in range(s.start_page - 1, max(prev, s.start_page - NEAR - 1), -1):
                if _same_name(page_title(book, q), s.title):
                    why = (f"Page {q}, just before this start, looks like the chapter's own opening page "
                           f"(it prints '{s.title}'): check where the chapter begins.")
                    break
        if why:
            s.certainty = Certainty.CHECK
            s.why = why
