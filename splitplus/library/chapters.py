"""Chapter folders: the same chapter gathered from several split books.

His goal: "a teacher needs material by chapter, so he can work on that
chapter, maybe from multiple books". No Qt here; the screens call these, the
file-writing ones from a worker thread:

    books = [read_split_book(folder) for folder in book_folders]      # SplitBook
    subject = book_subject(books[0], given="")                      # "11A" for COC names
    maps = ChapterMaps.open()                                       # chapter_maps.json
    cmap = maps.get(subject)
    groups = suggest_groups(books, cmap)                            # ChapterGroup list
    cmap.confirm_group(groups[0])                                   # his yes; then maps.save()
    result = collect_chapter_folders(cmap, books, out_root, progress=..., cancel=...)
    merged = merge_chapter(cmap.chapters_in(cid, books), out_pdf, title=...)

Matching is by chapter TITLE (books number their chapters differently); the
number only breaks ties. A match the titles do not clearly support is never
made: that chapter stays in a group of its own for him to place. What he
confirms is remembered per subject and wins over any suggestion next time; a
book split again (same fingerprint) keeps its places.

Files: chapter folders are COPIES. Nothing of his is deleted or replaced; an
identical copy already there is skipped, a different file of the same name
gets " (2)". Every write goes to a temp file first (safewrite).
"""
from __future__ import annotations

import errno
import hashlib
import json
import math
import os
import re
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

import pymupdf

from .. import appinfo
from ..export import naming, safewrite
from ..export.exporter import MANIFEST_NAME
from ..log import get_logger
from ..pagecopy import CannotRead, copy_pages
from . import gather, held
from .coc import CocInfo, parse_coc_name
from .coc import sort_key as coc_sort_key

log = get_logger(__name__)

MAPS_FILE = "chapter_maps.json"
SCHEMA = 1
MATCH = 0.62     # a suggested match needs at least this title similarity
SURE = 0.85      # at or above this a suggestion is called "sure"
CANON_NAME_MAX = 60   # a chapter folder name is cut to this many characters

Progress = Callable[[float, str], None]
Cancel = Callable[[], bool]


# =============================================================== split books


@dataclass(frozen=True)
class BookChapter:
    """One chapter of one split book (several files when a size cap cut it)."""
    book: str                    # the book's display name, as in its file names
    fingerprint: str             # the source PDF's fingerprint
    key: str                     # stable within the book: its Part + normalised title
    number: int | None           # the number in its file name; None when not known
    title: str
    paths: tuple[Path, ...]      # the chapter's PDF(s), in order
    start_page: int | None = None   # first source page, to recognise it after a re-split
    book_part: str = ""
    number_text: str = ""        # as printed in the plan ("V"), "" when unnumbered
    parts: tuple[gather.BookPart, ...] = ()   # its part files in the record, in page order

    @property
    def path(self) -> Path:
        return self.paths[0]

    @property
    def label(self) -> str:
        """'Book - Ch 5 - Title', for lists and bookmarks."""
        if self.number is not None:
            return f"{self.book} - Ch {self.number} - {self.title}"
        return f"{self.book} - {self.title}"


@dataclass
class SplitBook:
    folder: Path
    name: str                    # display name
    fingerprint: str
    source_name: str             # the source PDF's file name
    chapters: list[BookChapter] = field(default_factory=list)
    status: str = "done"         # the manifest's status ("cancelled", "failed": some chapters missing)

    @property
    def coc(self) -> CocInfo | None:
        return parse_coc_name(self.source_name) or parse_coc_name(self.name)

    def sort_key(self) -> tuple:
        return (coc_sort_key(self.source_name or self.name), self.name.casefold(), self.fingerprint)


class BookReadError(Exception):
    """The folder is not a readable split book; the message says why."""


class RecordHeld(BookReadError):
    """Its record is there, but cannot be read just now (another program holds it): not damaged."""


_PART_SUFFIX = re.compile(r"\s*\(Part (\d+)\)\s*$")
_CH_IN_NAME = re.compile(r"\bCh-?\s*(\d+)\b", re.I)


def read_record(folder: str | Path, tries: int | None = None) -> dict[str, Any]:
    """What a split book's split_manifest.json holds, its "files" a list. Only reads. Raises
    BookReadError; RecordHeld when it cannot be read just now (tried again `tries` times first)."""
    folder = Path(folder)
    mpath = folder / MANIFEST_NAME
    if not mpath.is_file():
        raise BookReadError(f"'{folder.name}' has no {MANIFEST_NAME}; it does not look like a book "
                            "split by Split+.")
    try:
        data = json.loads(held.read_text(mpath, tries))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        log.warning("manifest unreadable", extra={"path": str(mpath), "error": repr(e)})
        why = RecordHeld if isinstance(e, OSError) else BookReadError
        raise why(f"The split record in '{folder.name}' could not be read ({e}).")
    if not isinstance(data, dict) or not isinstance(data.get("files"), list):
        raise BookReadError(f"The split record in '{folder.name}' is not in the expected form.")
    return data


def read_split_book(folder: str | Path) -> SplitBook:
    """Read a split book's chapters from its split_manifest.json.

    Only real chapters are returned (no index, front matter, appendix, paper
    or sub-section files); a chapter's part files are in its `parts`. Manifests
    written before 2.1 carry no book name or chapter number: the name then comes from the options or the source file,
    the number from the file name ("Ch-05"). Raises BookReadError."""
    folder = Path(folder)
    data = read_record(folder)
    src = data.get("source") if isinstance(data.get("source"), dict) else {}
    source_name = str(src.get("name") or "")
    fp = str(src.get("fingerprint") or "")
    if not fp:
        raise BookReadError(f"The split record in '{folder.name}' does not say which book it came from.")
    opts = data.get("options") if isinstance(data.get("options"), dict) else {}
    name = str(data.get("book") or opts.get("book_name") or Path(source_name).stem or folder.name)
    name = naming.safe_name(name, "Book")

    chapters: list[BookChapter] = []
    seen_keys: dict[str, int] = {}
    pending: dict[str, Any] | None = None   # parts of one size-capped chapter, being gathered
    homes: list[gather.Home] = []           # the same chapters, as its part files are matched to them

    def flush() -> None:
        nonlocal pending
        if pending is None:
            return
        key = chapter_key(pending["title"], pending["book_part"], pending["number"])
        seen_keys[key] = seen_keys.get(key, 0) + 1
        if seen_keys[key] > 1:
            key = f"{key}#{seen_keys[key]}"
        chapters.append(BookChapter(name, fp, key, pending["number"], pending["title"],
                                    tuple(pending["paths"]), pending["start"], pending["book_part"],
                                    pending["number_text"]))
        homes.append(pending["home"])
        pending = None

    for e in data["files"]:
        if not isinstance(e, dict) or e.get("kind") != "chapter" or not e.get("name"):
            continue
        title = str(e.get("title") or "")
        part = e.get("part") if isinstance(e.get("part"), int) else None
        if part is not None:
            title = _PART_SUFFIX.sub("", title)
        number = e.get("number") if isinstance(e.get("number"), int) else None
        if number is None:
            m = _CH_IN_NAME.search(Path(str(e["name"])).stem)
            number = int(m.group(1)) if m else None
        start = None
        sp = e.get("source_pages")
        if isinstance(sp, list) and sp and isinstance(sp[0], list) and sp[0] and isinstance(sp[0][0], int):
            start = sp[0][0]
        path = folder / Path(*str(e["name"]).split("/"))
        bpart = str(e.get("book_part") or "")
        if (part is not None and part > 1 and pending is not None and pending["title"] == title
                and pending["book_part"] == bpart):
            pending["paths"].append(path)
            pending["home"].bands.update(gather.bands(e))
            continue
        flush()
        pending = {"title": title, "number": number, "paths": [path], "start": start,
                   "book_part": bpart, "number_text": str(e.get("number_text") or ""),
                   "home": gather.Home(gather.stem_of(e), title, e.get("number"), bpart, gather.bands(e))}
    flush()
    try:
        chapters = [replace(ch, parts=p) if p else ch
                    for ch, p in zip(chapters, gather.file_parts(data["files"], homes, folder))]
    except Exception:  # noqa: BLE001  an odd part entry must not cost him the book's chapters
        log.exception("part files of a split book not read", extra={"path": str(folder / MANIFEST_NAME)})
    return SplitBook(folder, name, fp, source_name, chapters, str(data.get("status") or "done"))


def book_subject(book: SplitBook, given: str = "") -> str:
    """The subject a book's chapters are filed under: the class code of a
    COC-named book ("11A"), otherwise the subject he typed. '' if neither."""
    info = book.coc
    if info is not None:
        return info.klass
    return " ".join(str(given or "").split())


# =============================================================== matching

_ROMAN_RE = re.compile(r"^(M{0,3})(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$", re.I)
_ROMAN_VAL = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}
_PREFIX_WORDS = r"(?:chapter|chap|ch|unit|lesson|module|topic|section|part)"
_LEAD = re.compile(
    rf"""^\s*(?:
        {_PREFIX_WORDS}\.?\s*[-:.#]?\s*(?:no\.?\s*)?(?:\d+[a-z]?|[ivxlcdm]+)\b
      | \d+(?:\.\d+)*[a-z]?(?=$|[\s.:)\-])
      | [ivxlcdm]+(?=\s*[.:)\-])
    )\s*[-:.)–—]*\s*""",
    re.I | re.X)
_CONTEXT = {"part", "class", "unit", "section", "volume", "book", "paper", "chapter", "standard", "grade"}
STOP_WORDS = frozenset("a an the of and in on to for with by at from its their into as or".split())


def _roman(tok: str) -> int | None:
    if not tok or not _ROMAN_RE.match(tok):
        return None
    total, prev = 0, 0
    for ch in reversed(tok.lower()):
        v = _ROMAN_VAL[ch]
        total = total - v if v < prev else total + v
        prev = max(prev, v)
    return total or None


def strip_number_prefix(title: str) -> str:
    """'Chapter 5: Partnership' / 'Ch-5 Partnership' / 'Unit V - Partnership'
    / '5. Partnership' -> 'Partnership'. Up to three prefixes are removed."""
    text = str(title or "")
    for _ in range(3):
        m = _LEAD.match(text)
        if not m or m.end() == 0:
            break
        rest = text[m.end():]
        if not rest.strip():
            break   # the title IS the number ("Chapter 5"): keep it
        text = rest
    return text.strip()


def _tokens(title: str) -> list[str]:
    text = unicodedata.normalize("NFKD", str(title or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = _PART_SUFFIX.sub("", text)
    text = strip_number_prefix(text).lower().replace("&", " and ")
    text = re.sub(r"[^\w\s]", " ", text).replace("_", " ")
    words = text.split()
    out: list[str] = []
    for i, w in enumerate(words):
        prev = words[i - 1] if i else ""
        last_letter = i == len(words) - 1 and i > 0 and w in ("i", "v", "x")   # 'Transactions - I'
        if re.fullmatch(r"[ivx]{2,}", w) or last_letter or (prev in _CONTEXT and _ROMAN_RE.match(w)):
            n = _roman(w)
            if n:
                out.append(str(n))
                continue
        w = w.replace("isation", "ization").replace("ising", "izing").replace("ised", "ized")
        if len(w) > 3 and w.endswith("ies"):
            w = w[:-3] + "y"
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    content = [w for w in out if w not in STOP_WORDS]
    return content or out


def normalise_title(title: str) -> str:
    """The comparable form of a chapter title: no number prefix, lower case,
    no punctuation, '&' as 'and', roman numerals as numbers, plurals and
    common short words dropped."""
    return " ".join(_tokens(title))


def title_similarity(a: str, b: str) -> float:
    """0..1: how alike two chapter titles are, after normalising."""
    return _token_similarity(_tokens(a), _tokens(b))


def _token_similarity(ta: list[str], tb: list[str], weight: dict[str, float] | None = None) -> float:
    """Weighted Dice on the title words (a word close in spelling counts),
    with a little whole-string likeness. weight: how telling each word is
    (words that occur in many titles, like 'accounting', count less).
    Different numbers ('Transactions 1' / 'Transactions 2') mean different
    chapters, so such a pair never scores as a match."""
    if not ta or not tb:
        return 0.0
    if ta == tb:
        return 1.0
    sa, sb = set(ta), set(tb)
    w = (lambda x: weight.get(x, 1.0)) if weight else (lambda x: 1.0)

    def close(x: str, ys: set[str]) -> bool:
        return x in ys or (len(x) >= 5 and any(len(y) >= 5 and SequenceMatcher(None, x, y).ratio() >= 0.85
                                               for y in ys))

    got = sum(w(x) for x in sa if close(x, sb)) + sum(w(y) for y in sb if close(y, sa))
    dice = got / (sum(w(x) for x in sa) + sum(w(y) for y in sb))
    seq = SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio()
    if sa == sb:
        score = max(0.95, dice)          # same words, other order
    else:
        score = 0.8 * dice + 0.2 * seq
    na = {x for x in sa if x.isdigit()}
    nb = {y for y in sb if y.isdigit()}
    if na and nb and na != nb:
        score = min(score, 0.4)
    return round(min(1.0, score), 3)


def chapter_key(title: str, book_part: str = "", number: int | None = None) -> str:
    """A chapter's key inside its book: its Part plus the normalised title (or
    the number when the title is only a number). The same split repeated gives
    the same key, so his confirmed places survive a re-split."""
    norm = normalise_title(title) or (f"#{number}" if number is not None else "#")
    part = normalise_title(book_part) if book_part else ""
    return f"{part}|{norm}"


@dataclass
class GroupMember:
    chapter: BookChapter
    confidence: float            # 1.0 when he confirmed it
    confirmed: bool
    reason: str                  # plain English, for the screen


@dataclass
class ChapterGroup:
    name: str
    canonical_id: str | None     # set when the group is one of the subject's chapters
    members: list[GroupMember] = field(default_factory=list)

    @property
    def confidence(self) -> float:
        open_ = [m.confidence for m in self.members if not m.confirmed]
        return min(open_) if open_ else 1.0

    @property
    def sure(self) -> bool:
        return self.confidence >= SURE

    @property
    def needs_review(self) -> bool:
        return any(not m.confirmed for m in self.members)

    @property
    def chapters(self) -> list[BookChapter]:
        return [m.chapter for m in self.members]


def suggest_groups(books: Sequence[SplitBook], chapter_map: "ChapterMap | None" = None) -> list[ChapterGroup]:
    """Group the chapters of several books into chapter groups.

    His confirmed places come first and are never changed. The rest are
    matched by title: two chapters (or a chapter and one of the subject's
    chapter names) join only if their titles are at least MATCH alike, on
    average across the whole group, and a group never takes two chapters from
    the same book. A chapter with no such match stays in a group of its own.
    Groups come out in the subject's chapter order, then in book order."""
    books = sorted(books, key=lambda b: b.sort_key())
    book_rank = {b.fingerprint: i for i, b in enumerate(books)}
    canon = list(chapter_map.chapters) if chapter_map else []
    canon_ids = {c.id for c in canon}

    # items: chapters, plus one pseudo-item per canonical chapter (its name)
    groups: dict[int, dict] = {}       # cluster id -> {"items": [...], "canon": id|None, "books": set}
    item_cluster: dict[int, int] = {}
    items: list[tuple[BookChapter | None, str]] = []   # (chapter or None for a canonical name, title)
    confirmed: set[int] = set()
    canon_item: dict[str, int] = {}

    def new_cluster(idx: int, canon_id: str | None, fp: str | None) -> None:
        groups[idx] = {"items": [idx], "canon": canon_id, "books": {fp} if fp else set(), "links": {}}
        item_cluster[idx] = idx

    for c in canon:
        idx = len(items)
        items.append((None, c.name))
        new_cluster(idx, c.id, None)
        canon_item[c.id] = idx
    for b in books:
        for ch in b.chapters:
            idx = len(items)
            items.append((ch, ch.title))
            cid = chapter_map.assigned(ch, b.chapters) if chapter_map else None
            if cid in canon_ids:
                cl = item_cluster[canon_item[cid]]
                groups[cl]["items"].append(idx)
                groups[cl]["books"].add(ch.fingerprint)
                item_cluster[idx] = cl
                confirmed.add(idx)
            else:
                new_cluster(idx, None, ch.fingerprint)

    # every useful pair, best first; the chapter number only breaks ties
    norm = [_tokens(t) for _, t in items]
    df: dict[str, int] = {}
    for toks in norm:
        for x in set(toks):
            df[x] = df.get(x, 0) + 1
    weight = {x: 1.0 + math.log(len(items) / n) for x, n in df.items()}
    pairs: list[tuple[float, int, int, int]] = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            ci, cj = items[i][0], items[j][0]
            if ci is None and cj is None:
                continue
            if ci is not None and cj is not None and ci.fingerprint == cj.fingerprint:
                continue
            if i in confirmed and j in confirmed:
                continue
            s = _token_similarity(norm[i], norm[j], weight)
            if s < MATCH:
                continue
            same_no = int(ci is not None and cj is not None and ci.number is not None and ci.number == cj.number)
            pairs.append((s, same_no, i, j))
    pairs.sort(key=lambda p: (-p[0], -p[1], p[2], p[3]))
    score = {(i, j): s for s, _, i, j in pairs}

    def sim(i: int, j: int) -> float:
        return score.get((min(i, j), max(i, j)), 0.0)

    def scored(g: dict) -> list[int]:
        real = [x for x in g["items"] if items[x][0] is not None]
        return real or g["items"]

    for s, _, i, j in pairs:
        a, b = item_cluster[i], item_cluster[j]
        if a == b:
            continue
        ga, gb = groups[a], groups[b]
        if ga["canon"] and gb["canon"]:
            continue
        if ga["books"] & gb["books"]:
            continue    # one chapter per book in a suggested group
        # a chapter name he typed may differ from every book's wording: once a
        # group has book chapters, those are what a newcomer is compared with
        cross = [sim(x, y) for x in scored(ga) for y in scored(gb)]
        by_name = (items[i][0] is None or items[j][0] is None) and s >= SURE
        if sum(cross) / len(cross) < MATCH and not by_name:
            continue
        keep, gone = (a, b) if (ga["canon"] or len(ga["items"]) >= len(gb["items"])) else (b, a)
        gk, gg = groups[keep], groups.pop(gone)
        gk["items"].extend(gg["items"])
        gk["books"] |= gg["books"]
        gk["canon"] = gk["canon"] or gg["canon"]
        for x in gg["items"]:
            item_cluster[x] = keep

    # build the answer
    def position(g: dict) -> tuple:
        if g["canon"]:
            return (0, [c.id for c in canon].index(g["canon"]), 0.0)
        rel = []
        for x in g["items"]:
            ch = items[x][0]
            b = next(bk for bk in books if bk.fingerprint == ch.fingerprint)
            rel.append(b.chapters.index(ch) / max(1, len(b.chapters)))
        return (1, 0, sum(rel) / len(rel), min(g["items"]))

    out: list[ChapterGroup] = []
    for g in sorted(groups.values(), key=position):
        chapter_items = [x for x in g["items"] if items[x][0] is not None]
        if not chapter_items and not g["canon"]:
            continue
        chapter_items.sort(key=lambda x: (book_rank.get(items[x][0].fingerprint, 0), x))
        if g["canon"]:
            name = next(c.name for c in canon if c.id == g["canon"])
        else:
            name = strip_number_prefix(items[chapter_items[0]][1]) or items[chapter_items[0]][1]
        grp = ChapterGroup(name, g["canon"])
        for x in chapter_items:
            ch = items[x][0]
            if x in confirmed:
                grp.members.append(GroupMember(ch, 1.0, True, "you placed it here"))
                continue
            others = [y for y in g["items"] if y != x]
            if not others:
                grp.members.append(GroupMember(ch, 1.0, False, "no close match in the other books"))
                continue
            best = max(others, key=lambda y: (sim(x, y), -y))
            conf = sim(x, best)
            what = f"chapter name '{items[best][1]}'" if items[best][0] is None else f"'{items[best][0].label}'"
            grp.members.append(GroupMember(ch, conf, False, f"title is {round(conf * 100)}% like {what}"))
        out.append(grp)
    log.info("chapter groups suggested",
             extra={"books": len(books), "groups": len(out),
                    "to_review": sum(1 for g in out if g.needs_review)})
    return out


# =============================================================== memory


@dataclass
class CanonicalChapter:
    id: str
    name: str


@dataclass
class Assignment:
    fingerprint: str
    key: str
    canonical: str               # CanonicalChapter.id
    book: str = ""               # for people reading the file
    title: str = ""
    start_page: int | None = None


def _clean_name(name: str) -> str:
    s = " ".join(str(name or "").split())
    if not s:
        raise ValueError("a chapter name cannot be empty")
    return s


@dataclass
class ChapterMap:
    """One subject's chapter list and his confirmed places."""
    subject: str
    chapters: list[CanonicalChapter] = field(default_factory=list)
    assignments: list[Assignment] = field(default_factory=list)

    # ---------------------------------------------------- the chapter list

    def chapter(self, cid: str) -> CanonicalChapter:
        for c in self.chapters:
            if c.id == cid:
                return c
        raise KeyError(f"no chapter with id {cid!r} in {self.subject}")

    def position(self, cid: str) -> int:
        """1-based place of a chapter in the subject's order."""
        return [c.id for c in self.chapters].index(cid) + 1

    def add_chapter(self, name: str, index: int | None = None) -> CanonicalChapter:
        c = CanonicalChapter(uuid.uuid4().hex[:10], _clean_name(name))
        if index is None or index >= len(self.chapters):
            self.chapters.append(c)
        else:
            self.chapters.insert(max(0, index), c)
        return c

    def rename_chapter(self, cid: str, name: str) -> None:
        self.chapter(cid).name = _clean_name(name)

    def move_chapter(self, cid: str, index: int) -> None:
        c = self.chapter(cid)
        self.chapters.remove(c)
        self.chapters.insert(max(0, min(index, len(self.chapters))), c)

    def reorder(self, ids: Sequence[str]) -> None:
        """Put the chapters in this order (every id exactly once)."""
        if sorted(ids) != sorted(c.id for c in self.chapters):
            raise ValueError("the new order must list every chapter exactly once")
        by_id = {c.id: c for c in self.chapters}
        self.chapters = [by_id[i] for i in ids]

    def remove_chapter(self, cid: str) -> None:
        """Remove a chapter name; the book chapters placed in it become unplaced."""
        c = self.chapter(cid)
        self.chapters.remove(c)
        self.assignments = [a for a in self.assignments if a.canonical != cid]

    # ---------------------------------------------------- his places

    def _find(self, ch: BookChapter, siblings: Sequence[BookChapter] = ()) -> Assignment | None:
        for a in self.assignments:
            if a.fingerprint == ch.fingerprint and a.key == ch.key:
                return a
        # re-split with a corrected title: same first page, and no chapter of
        # the book still carries the old key
        if ch.start_page is None:
            return None
        keys = {s.key for s in siblings}
        hits = [a for a in self.assignments if a.fingerprint == ch.fingerprint
                and a.start_page == ch.start_page and a.key not in keys]
        return hits[0] if len(hits) == 1 else None

    def assigned(self, ch: BookChapter, siblings: Sequence[BookChapter] = ()) -> str | None:
        """The chapter id he placed this book chapter in, or None.
        siblings: the book's other chapters (lets a renamed chapter be found)."""
        a = self._find(ch, siblings)
        if a is None:
            return None
        return a.canonical if any(c.id == a.canonical for c in self.chapters) else None

    def confirm(self, ch: BookChapter, cid: str, siblings: Sequence[BookChapter] = ()) -> None:
        """He says this book chapter belongs to chapter cid (also used to move it)."""
        self.chapter(cid)   # KeyError if unknown
        old = self._find(ch, siblings)
        if old is not None:
            self.assignments.remove(old)
        self.assignments.append(Assignment(ch.fingerprint, ch.key, cid, ch.book, ch.title, ch.start_page))

    move = confirm

    def unassign(self, ch: BookChapter, siblings: Sequence[BookChapter] = ()) -> bool:
        old = self._find(ch, siblings)
        if old is None:
            return False
        self.assignments.remove(old)
        return True

    def confirm_group(self, group: ChapterGroup, name: str | None = None) -> str:
        """Accept a suggested group as it is: its chapter name is created if
        new (or renamed when name is given) and every member is placed in it.
        Returns the chapter id."""
        if group.canonical_id and any(c.id == group.canonical_id for c in self.chapters):
            cid = group.canonical_id
            if name:
                self.rename_chapter(cid, name)
        else:
            cid = self.add_chapter(name or group.name).id
            group.canonical_id = cid
        for m in group.members:
            self.confirm(m.chapter, cid)
            m.confirmed, m.confidence, m.reason = True, 1.0, "you placed it here"
        return cid

    def chapters_in(self, cid: str, books: Iterable[SplitBook]) -> list[BookChapter]:
        """The book chapters placed in chapter cid, in book order."""
        out = []
        for b in sorted(books, key=lambda b: b.sort_key()):
            out.extend(ch for ch in b.chapters if self.assigned(ch, b.chapters) == cid)
        return out

    # ---------------------------------------------------- JSON

    def to_dict(self) -> dict:
        return {"subject": self.subject,
                "chapters": [{"id": c.id, "name": c.name} for c in self.chapters],
                "assignments": [{"fingerprint": a.fingerprint, "key": a.key, "chapter": a.canonical,
                                 "book": a.book, "title": a.title, "start_page": a.start_page}
                                for a in self.assignments]}

    @classmethod
    def from_dict(cls, d: dict) -> "ChapterMap":
        m = cls(_clean_name(d["subject"]))
        for c in d.get("chapters") or []:
            try:
                m.chapters.append(CanonicalChapter(str(c["id"]), _clean_name(c["name"])))
            except (KeyError, TypeError, ValueError):
                log.warning("chapter map: a chapter entry was unreadable and left out",
                            extra={"subject": m.subject, "entry": repr(c)[:200]})
        ids = {c.id for c in m.chapters}
        for a in d.get("assignments") or []:
            try:
                sp = a.get("start_page")
                asg = Assignment(str(a["fingerprint"]), str(a["key"]), str(a["chapter"]),
                                 str(a.get("book") or ""), str(a.get("title") or ""),
                                 sp if isinstance(sp, int) else None)
            except (KeyError, TypeError, AttributeError):
                log.warning("chapter map: a placement was unreadable and left out",
                            extra={"subject": m.subject, "entry": repr(a)[:200]})
                continue
            if asg.canonical in ids:
                m.assignments.append(asg)
        return m


def _subject_key(subject: str) -> str:
    return " ".join(str(subject or "").split()).casefold()


@dataclass
class ChapterMaps:
    """All subjects' chapter maps: %LOCALAPPDATA%\\SplitPlus\\chapter_maps.json.

    A missing file means no maps yet. A damaged one is never fatal: it is kept
    aside as chapter_maps.json.corrupt-<time> (so his places are not lost to
    the next save), a warning is logged, and the maps start empty."""
    path: Path
    maps: dict[str, ChapterMap] = field(default_factory=dict)
    unreadable: str = ""     # why the file on disk could not be read; set = save() refuses
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @classmethod
    def open(cls, path: str | Path | None = None) -> "ChapterMaps":
        store = cls(Path(path) if path else appinfo.data_dir() / MAPS_FILE)
        store.maps = store._load()
        return store

    def _load(self) -> dict[str, ChapterMap]:
        if not self.path.exists():
            return {}
        for attempt in range(3):     # a virus scanner or OneDrive can hold the file a moment
            try:
                raw = self.path.read_text(encoding="utf-8")
                break
            except UnicodeDecodeError:
                raw = None           # damaged, handled below
                break
            except OSError as e:
                if attempt == 2:
                    # NOT damage: the file is there but busy. Start empty and never save over it.
                    self.unreadable = f"{self.path.name} could not be read ({e.strerror or e})"
                    log.warning("chapter map file could not be read; not overwriting it",
                                extra={"path": str(self.path), "error": repr(e)})
                    return {}
                time.sleep(0.2 * (attempt + 1))
        try:
            if raw is None:
                raise ValueError("not text")
            data = json.loads(raw)
            if not isinstance(data, dict) or not isinstance(data.get("subjects"), list):
                raise ValueError("not a Split+ chapter map file")
            out: dict[str, ChapterMap] = {}
            for d in data["subjects"]:
                try:
                    m = ChapterMap.from_dict(d)
                except (KeyError, TypeError, ValueError, AttributeError):
                    log.warning("chapter map: a subject was unreadable and left out",
                                extra={"path": str(self.path), "entry": repr(d)[:200]})
                    continue
                out[_subject_key(m.subject)] = m
            return out
        except Exception as e:
            kept: Path | None = self.path.with_name(f"{self.path.name}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}")
            try:
                os.replace(self.path, kept)
            except OSError:
                kept = None
                self.unreadable = f"{self.path.name} is damaged and could not be set aside"
            log.warning("chapter map file was damaged; kept aside and started empty",
                        extra={"path": str(self.path), "kept_as": str(kept or ""), "error": repr(e)})
            return {}

    def subjects(self) -> list[str]:
        return sorted((m.subject for m in self.maps.values()), key=str.casefold)

    def get(self, subject: str) -> ChapterMap:
        """The subject's map; a new empty one if there is none yet."""
        key = _subject_key(subject)
        if not key:
            raise ValueError("a subject is needed to remember chapters")
        if key not in self.maps:
            self.maps[key] = ChapterMap(" ".join(subject.split()))
        return self.maps[key]

    def save(self) -> None:
        """Atomic: a temp file in the same folder, flushed, then renamed over. Refuses (OSError)
        when the file on disk could not be read: saving would replace places it may hold."""
        if self.unreadable:
            raise OSError(f"{self.unreadable}; your saved chapter places were not overwritten")
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            data = {"schema": SCHEMA, "app_version": appinfo.VERSION,
                    "subjects": [m.to_dict() for m in self.maps.values()]}
            raw = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
            tmp = safewrite.temp_path_in(self.path.parent)
            try:
                with open(tmp, "wb") as f:
                    f.write(raw)
                    f.flush()
                    os.fsync(f.fileno())
                for attempt in range(5):   # a virus scanner can hold the file a moment
                    try:
                        os.replace(tmp, self.path)
                        break
                    except PermissionError:
                        if attempt == 4:
                            raise
                        time.sleep(0.1 * (attempt + 1))
            finally:
                if tmp.exists():
                    safewrite.remove_quietly(tmp)
        log.info("chapter maps saved", extra={"subjects": len(self.maps)})


# =============================================================== files Split+ made


MADE_FILE = "chapter_files_made.json"


@dataclass
class MadeFiles:
    """The chapter-folder copies and "All books" PDFs Split+ itself wrote:
    %LOCALAPPDATA%\\SplitPlus\\chapter_files_made.json, path -> size + sha256 + owners.

    Such a file may be replaced by a newer one of the same name (temp then rename), but
    only while its bytes are still exactly the ones Split+ wrote. A file it did not make,
    or one changed since, is never touched (the new one gets ' (2)'). `owners` says which
    book's chapter a copy is (its fingerprint, chapter and piece; for one kind of part also the kind
    and which part, and for its joined PDF the kind): two books of one name have
    files of one name, and each replaces only its own (review of 2.14, point 18). A copy with
    no owner on record (made before 2.14.4) is not replaced. A damaged record is set aside and the record starts empty, which only means nothing is replaced."""
    path: Path
    files: dict[str, dict] = field(default_factory=dict)
    unread: bool = False     # held by another program: nothing is replaced, and it is not written over
    _fresh: set = field(default_factory=set, repr=False)     # written, or found the same, in this run
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @classmethod
    def open(cls, path: str | Path | None = None) -> "MadeFiles":
        store = cls(Path(path) if path else appinfo.data_dir() / MADE_FILE)
        store.files = store._load()
        return store

    @staticmethod
    def _key(p: Path) -> str:
        return os.path.normcase(os.path.abspath(str(p)))

    def _load(self) -> dict[str, dict]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(held.read_text(self.path))
            files = data.get("files") if isinstance(data, dict) else None
            if not isinstance(files, dict):
                raise ValueError("not a Split+ record")
            return {str(k): {"size": int(v["size"]), "sha256": str(v["sha256"]),
                             "owners": [str(x) for x in v.get("owners") or []]}
                    for k, v in files.items()}
        except OSError as e:
            self.unread = True
            log.warning("record of made chapter files could not be read; nothing will be replaced",
                        extra={"path": str(self.path), "error": repr(e)})
            return {}
        except Exception as e:  # noqa: BLE001  damaged: keep it aside, start empty
            kept = self.path.with_name(f"{self.path.name}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}")
            try:
                if kept.exists():
                    raise OSError("name taken")
                os.rename(self.path, kept)
            except OSError:
                kept = None
            log.warning("record of made chapter files was damaged; kept aside and started empty",
                        extra={"path": str(self.path), "kept_as": str(kept or ""), "error": repr(e)})
            return {}

    def may_replace(self, p: Path, owner: str = "") -> bool:
        """True when p is a file Split+ wrote in an EARLIER run, for this owner and no other
        ("" = a joined PDF of whole chapters, which has none), and it still holds exactly those bytes. A file written in this run is never replaced (two chapters given one
        name keep both, as ' (2)')."""
        key = self._key(p)
        rec = self.files.get(key)
        if rec is None or key in self._fresh or not Path(p).is_file():
            return False
        if rec.get("owners", []) != ([owner] if owner else []):
            return False
        try:
            if Path(p).stat().st_size != rec["size"]:
                return False
            return _hash(Path(p))[1] == rec["sha256"]
        except OSError:
            return False

    def add(self, p: Path, size: int, sha: str, owner: str = "") -> None:
        with self._lock:
            key = self._key(p)
            self.files[key] = {"size": int(size), "sha256": str(sha), "owners": [owner] if owner else []}
            self._fresh.add(key)

    def claim(self, p: Path, owner: str) -> None:
        """This owner's file is there already, the very same bytes: it counts on it too, so
        nobody else may replace it (in this run or later)."""
        with self._lock:
            key = self._key(p)
            self._fresh.add(key)
            rec = self.files.get(key)
            if rec is not None and owner and owner not in rec.setdefault("owners", []):
                rec["owners"].append(owner)

    def out_of_date(self, folder: Path, family: str, begins: str) -> list[Path]:
        """The copies in this folder that Split+ made earlier for this chapter (its owners begin with
        `family`, its names with `begins`: the book) and did not make, or find the same, in this run:
        the chapter's parts are fewer, more or named otherwise now. Never one he changed since, one
        another book counts on, or a file Split+ did not make."""
        out = []
        try:
            there = sorted(p for p in folder.iterdir() if p.name.startswith(begins)) if folder.is_dir() else []
        except OSError:
            return out
        for p in there:
            owners = self.files.get(self._key(p), {}).get("owners", [])
            if len(owners) == 1 and owners[0].startswith(family) \
                    and re.fullmatch(r"\d+(\|\d+)?", owners[0][len(family):]) and self.may_replace(p, owners[0]):
                out.append(p)
        return out

    def save(self) -> None:
        """Atomic (temp then rename). A failure is logged, never fatal: a file left out
        of the record only means it is not replaced next time."""
        if self.unread:
            log.warning("record of made chapter files was held; left as it is", extra={"path": str(self.path)})
            return
        with self._lock:
            # files no longer there are forgotten, so the record does not grow for ever
            self.files = {k: v for k, v in self.files.items() if os.path.isfile(k)}
            raw = json.dumps({"schema": 1, "files": self.files}, ensure_ascii=False,
                             indent=1).encode("utf-8")
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                safewrite.atomic_write_bytes(self.path, raw, overwrite=True)
            except OSError:
                log.warning("record of made chapter files not saved", exc_info=True,
                            extra={"path": str(self.path)})


# =============================================================== chapter folders


@dataclass
class CollectResult:
    written: list[Path] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)    # an identical copy was already there
    removed: list[Path] = field(default_factory=list)    # Split+'s own older copies the new ones took the place of
    problems: list[str] = field(default_factory=list)
    cancelled: bool = False
    root: Path | None = None

    @property
    def ok(self) -> bool:
        return not self.problems and not self.cancelled

    @property
    def message(self) -> str:
        parts = [f"{len(self.written)} file(s) copied"]
        if self.skipped:
            parts.append(f"{len(self.skipped)} already there")
        if self.removed:
            parts.append(f"{len(self.removed)} old cop{'y' if len(self.removed) == 1 else 'ies'} taken away")
        if self.problems:
            parts.append(f"{len(self.problems)} problem(s)")
        text = ", ".join(parts) + "."
        return ("Cancelled. " + text) if self.cancelled else text


class _Cancelled(Exception):
    pass


def _why(e: OSError) -> str:
    if e.errno == errno.ENOSPC:
        return "the disk is full"
    if isinstance(e, PermissionError):
        return "Windows refused access (the file may be open in another program, or the folder is read-only)"
    return e.strerror or str(e)


def _hash(path: Path) -> tuple[int, str]:
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
            size += len(chunk)
    return size, h.hexdigest()


def _same_copy_there(final: Path, size: int, sha: str) -> Path | None:
    """An existing file at final or 'final (n)' with exactly these bytes."""
    if not final.parent.is_dir():
        return None
    pat = re.compile(re.escape(final.stem) + r"(?: \((\d+)\))?" + re.escape(final.suffix) + "$", re.I)
    for p in sorted(final.parent.iterdir()):
        if not pat.match(p.name) or not p.is_file():
            continue
        try:
            if p.stat().st_size == size and _hash(p)[1] == sha:
                return p
        except OSError:
            continue
    return None


def _replaceable(final: Path, made: "MadeFiles | None", owner: str = "") -> Path | None:
    """The file to write over: 'final' or the first 'final (n)' that Split+ made for this
    owner in an earlier run and that is unchanged since, looking only up to the first free name. None
    = write to a new name as before (a file he made or changed is never touched)."""
    if made is None:
        return None
    for n in range(1, 1000):
        cand = final if n == 1 else final.with_name(f"{final.stem} ({n}){final.suffix}")
        if not os.path.lexists(cand):
            return None
        if made.may_replace(cand, owner):
            return cand
    return None


def _copy(src: Path, final: Path, cancel: Cancel | None,
          made: "MadeFiles | None" = None, owner: str = "") -> tuple[Path | None, int, str]:
    """Copy src to final via a temp file. (path written or None if an identical
    copy is already there, size, sha256). Never replaces an existing file, except
    one that `made` says Split+ wrote for this owner and that is unchanged since (audit F6)."""
    size, sha = _hash(src)
    same = _same_copy_there(final, size, sha)
    if same is not None:
        if made is not None:
            made.claim(same, owner)
        return None, size, sha
    old = _replaceable(final, made, owner)
    final.parent.mkdir(parents=True, exist_ok=True)
    tmp = safewrite.temp_path_in(final.parent)
    try:
        with open(src, "rb") as fin, open(tmp, "w+b") as fout:
            while chunk := fin.read(1024 * 1024):
                if cancel and cancel():
                    raise _Cancelled()
                fout.write(chunk)
            got = safewrite.flush_and_hash(fout)
        if got != (size, sha):
            raise OSError(errno.EIO, "the source file changed while it was being copied")
        if old is not None:
            written = safewrite.finalize(tmp, old, overwrite=True, protect=(src,))
        else:
            written = safewrite.finalize(tmp, final, overwrite=False, protect=(src,))
        if made is not None:
            made.add(written, size, sha, owner)
        return written, size, sha
    finally:
        if tmp.exists():
            safewrite.remove_quietly(tmp)


def chapter_folder_name(cmap: ChapterMap, cid: str) -> str:
    """'03 Accounting for Partnership' (the number is its place in the list)."""
    name = naming.clean(cmap.chapter(cid).name)[:CANON_NAME_MAX].rstrip(" .-")
    return naming.safe_name(f"{cmap.position(cid):02d} {name}")


def collect_chapter_folders(chapter_map: ChapterMap, books: Sequence[SplitBook], root: str | Path,
                            progress: Progress | None = None,
                            cancel: Cancel | None = None,
                            made: MadeFiles | None = None, kind: str = "") -> CollectResult:
    """Copy every placed chapter of these books into
    <root>\\<Subject>\\<NN Chapter>\\<Book> - Ch N - Title.pdf.

    kind ("MCQs"): only each chapter's part files of that kind, into a folder of that name in the
    chapter's: ...\\<NN Chapter>\\MCQs\\<Book> - Ch N - Title - MCQs.pdf (several: "(part 1)").

    Only chapters he has placed (confirmed) are copied. His files are never
    deleted or replaced: an identical copy already there is skipped, a
    different file of that name makes this one ' (2)'. With `made`, a copy Split+
    wrote earlier and unchanged since is replaced by the new one, and goes when the
    chapter's files are named otherwise now ("MCQs" -> "MCQs (part 1)", "(part 2)"),
    once all the new ones are there (26 Dec 2026; the record is saved at the end).
    A missing source or a name too long for Windows is
    reported and the rest carry on."""
    try:
        return _collect(chapter_map, books, root, progress, cancel, made, kind)
    finally:
        if made is not None:
            made.save()


def _whole(ch: BookChapter) -> list[gather.Copy]:
    """The chapter's own file(s), as they are copied into its folder."""
    pattern = "{book} - Ch {num} - {title}" if ch.number is not None else "{book} - {title}"
    return [gather.Copy(src, pattern, ch.label, f"{ch.fingerprint}|{ch.key}|{k}",
                        ch.title + (f" - Part {k}" if len(ch.paths) > 1 else ""),
                        family=f"{ch.fingerprint}|{ch.key}|")
            for k, src in enumerate(ch.paths, start=1)]


def _collect(chapter_map: ChapterMap, books: Sequence[SplitBook], root: str | Path,
             progress: Progress | None, cancel: Cancel | None,
             made: MadeFiles | None, kind: str = "") -> CollectResult:
    root = Path(root)
    res = CollectResult(root=root)
    subject_dir = root / naming.safe_name(chapter_map.subject, "Subject")
    jobs: list[tuple[BookChapter, str]] = []
    for b in sorted(books, key=lambda b: b.sort_key()):
        for ch in b.chapters:
            cid = chapter_map.assigned(ch, b.chapters)
            if cid is not None:
                jobs.append((ch, cid))
    jobs.sort(key=lambda j: chapter_map.position(j[1]))
    todo = [(_whole(ch) if not kind else gather.copies(ch, kind), ch, cid) for ch, cid in jobs]
    total = max(1, sum(len(files) for files, _, _ in todo))
    done = 0
    swept: set[Path] = set()
    arrived: dict[tuple[Path, str, str], bool] = {}     # (folder, family, book): are all its copies there?
    log.info("chapter folders started", extra={"subject": chapter_map.subject, "chapters": len(jobs),
                                                "kind": kind, "root": str(root)})
    try:
        for files, ch, cid in todo:
            folder = subject_dir / chapter_folder_name(chapter_map, cid)
            if kind:
                folder = folder / gather.file_word(kind)
            if folder not in swept:
                swept.add(folder)
                safewrite.sweep(folder)           # what a crash left half-written
            for c in files:
                src = c.src
                mine = (folder, c.family, naming.clean(ch.book) + " - ")
                all_there, arrived[mine] = arrived.get(mine, True), False       # until it is
                if cancel and cancel():
                    raise _Cancelled()
                if progress:
                    progress(min(0.99, done / total), c.label)
                done += 1
                try:
                    stem = naming.fit_stem(folder, c.pattern, ch.book, ch.number or 0, c.title or ch.title)
                except naming.PathTooLong as e:
                    res.problems.append(f"'{c.label}' was not copied: {e}.")
                    continue
                if not src.is_file():
                    res.problems.append(f"'{c.label}' was not copied: its file '{src.name}' is no longer in "
                                        f"'{src.parent}'. Split the book again or put the file back.")
                    continue
                final = folder / (stem + ".pdf")
                try:
                    written, _, _ = _copy(src, final, cancel, made, c.owner)
                except OSError as e:
                    log.warning("chapter copy failed", exc_info=True,
                                extra={"source": str(src), "target": str(final)})
                    res.problems.append(f"'{c.label}' was not copied: {_why(e)}. Nothing half-written "
                                        "was left behind.")
                    if e.errno == errno.ENOSPC:
                        break
                    continue
                arrived[mine] = all_there
                if written is None:
                    res.skipped.append(final)
                else:
                    res.written.append(written)
        for (folder, family, begins), ok in arrived.items():
            for old in made.out_of_date(folder, family, begins) if ok and made is not None else ():
                try:
                    os.remove(old)
                except OSError:                   # open in another program: it stays
                    log.warning("old chapter copy not removed", exc_info=True, extra={"file": str(old)})
                    continue
                res.removed.append(old)
    except _Cancelled:
        res.cancelled = True
    if progress and not res.cancelled:
        progress(1.0, "Done")
    log.info("chapter folders finished", extra={"subject": chapter_map.subject, "written": len(res.written),
                                                 "removed": len(res.removed),
                                                 "skipped": len(res.skipped), "problems": len(res.problems),
                                                 "cancelled": res.cancelled})
    return res


# =============================================================== one PDF per chapter


@dataclass
class MergeResult:
    ok: bool
    message: str
    path: Path | None = None
    page_count: int = 0
    cancelled: bool = False


def _level_safe(toc: list[list], offset: int, first_page: int, last_page: int) -> list[list]:
    """A file's own bookmarks, one level down and moved to its place in the
    merged PDF; levels never jump by more than one."""
    out: list[list] = []
    prev = 1
    for e in toc:
        lvl = max(2, min(int(e[0]) + 1, prev + 1))
        page = int(e[2])
        page = first_page if page < 1 else min(page + offset, last_page)
        entry: list = [lvl, str(e[1]), page]
        dest = e[3] if len(e) > 3 and isinstance(e[3], dict) else None
        if dest and dest.get("kind") == pymupdf.LINK_GOTO and dest.get("to") is not None:
            entry.append({"kind": pymupdf.LINK_GOTO, "to": dest["to"]})
        out.append(entry)
        prev = lvl
    return out


def merge_chapter(chapters: Sequence[BookChapter], out_path: str | Path, title: str = "",
                  overwrite: bool = False, progress: Progress | None = None,
                  cancel: Cancel | None = None, made: MadeFiles | None = None,
                  owner: str = "") -> MergeResult:
    """Join one chapter from several books into one PDF.

    Books go in the order given (chapters_in() gives book order). Each book
    gets a top-level bookmark, with that file's own bookmarks nested under it.
    Every source is checked first: if one is missing, encrypted or unreadable,
    nothing is written. The file is written to a temp name and then renamed;
    an existing file is kept and this one gets ' (2)' unless overwrite, or unless
    `made` says Split+ wrote it in an earlier run and it is unchanged since (audit F6).
    owner: what `made` records it as, for a PDF of one kind of part. The caller saves `made`."""
    out_path = Path(out_path)
    if not chapters:
        return MergeResult(False, "No chapters to join.")
    if out_path.suffix.lower() != ".pdf":
        out_path = out_path.with_name(out_path.name + ".pdf")
    sources = [p for ch in chapters for p in ch.paths]
    docs: list[pymupdf.Document] = []
    merged: pymupdf.Document | None = None
    tmp: Path | None = None
    try:
        for ch in chapters:
            for p in ch.paths:
                if not p.is_file():
                    return MergeResult(False, f"'{ch.label}' could not be joined: its file '{p.name}' was not "
                                              f"found in '{p.parent}'. Nothing was written.")
                try:
                    d = pymupdf.open(p)
                except Exception as e:
                    return MergeResult(False, f"'{p.name}' could not be opened as a PDF ({e}). "
                                              "Nothing was written.")
                docs.append(d)
                if d.needs_pass or d.is_encrypted:
                    return MergeResult(False, f"'{p.name}' is password-protected, so it cannot be joined. "
                                              "Nothing was written.")
        merged = pymupdf.open()
        toc: list[list] = []
        k = 0
        total = len(docs)
        for ch in chapters:
            start = merged.page_count + 1
            sub: list[list] = []
            for _ in ch.paths:
                if cancel and cancel():
                    log.info("chapter join cancelled", extra={"target": str(out_path)})
                    return MergeResult(False, "Cancelled. Nothing was written.", cancelled=True)
                d = docs[k]
                k += 1
                if progress:
                    progress(min(0.95, (k - 1) / max(1, total)), ch.label)
                first = merged.page_count + 1
                if d.page_count:
                    copy_pages(merged, d, 0, d.page_count - 1)
                sub.extend(_level_safe(d.get_toc(simple=False), first - 1, first, merged.page_count))
            toc.append([1, ch.label, start])
            toc.extend(sub)
        if merged.page_count == 0:
            return MergeResult(False, "The chapter files have no pages. Nothing was written.")
        merged.set_toc(toc)
        merged.set_metadata({"title": title or (chapters[0].title if chapters else ""),
                             "creator": f"{appinfo.APP_NAME} {appinfo.VERSION}",
                             "producer": f"{appinfo.APP_NAME} {appinfo.VERSION}"})
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = safewrite.temp_path_in(out_path.parent)
        merged.save(str(tmp), garbage=3, deflate=True)
        pages = merged.page_count
        merged.close()
        merged = None
        old = None if overwrite else _replaceable(out_path, made, owner)
        if made is not None:
            size, sha = _hash(tmp)
        if old is not None:      # the file Split+ made here before, unchanged: replaced
            final = safewrite.finalize(tmp, old, True, protect=tuple(sources))
        else:
            final = safewrite.finalize(tmp, out_path, overwrite, protect=tuple(sources))
        tmp = None
        if made is not None:
            made.add(final, size, sha, owner)
    except CannotRead as e:
        log.warning("chapter join stopped: a file could not be read", exc_info=True, extra={"target": str(out_path)})
        return MergeResult(False, f"{e}. Nothing was written.")
    except OSError as e:
        log.warning("chapter join failed", exc_info=True, extra={"target": str(out_path)})
        return MergeResult(False, f"Could not write '{out_path.name}': {_why(e)}. Nothing half-written was "
                                  "left behind.")
    except Exception as e:
        log.exception("chapter join failed", extra={"target": str(out_path)})
        return MergeResult(False, f"Unexpected problem while joining '{out_path.name}': {e}. Nothing "
                                  "half-written was left behind.")
    finally:
        if merged is not None:
            merged.close()
        for d in docs:
            d.close()
        if tmp is not None and tmp.exists():
            safewrite.remove_quietly(tmp)
    if progress:
        progress(1.0, "Done")
    log.info("chapter joined", extra={"target": str(final), "books": len(chapters), "pages": pages})
    return MergeResult(True, f"{len(chapters)} book(s) joined into '{final.name}' ({pages} pages).", final, pages)
