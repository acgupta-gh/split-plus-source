"""What is inside the split books: the chapter and part files each book's record lists, and the
search for them by name that History offers ("ledger", "ch 4", "mcqs goodwill").

Only reads (split_manifest.json, through chapters.read_record; which chapter a part file belongs
to is gather's answer). Insides keeps what it read: a record is read again only when its time or
size changed. A book that could not be read is said (`unread`), never taken for "no match".
look() runs on a worker thread; find() reads no file. No Qt here.
"""
from __future__ import annotations

import os
import re
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

from ..export.exporter import MANIFEST_NAME
from ..log import get_logger
from . import gather
from .chapters import _CH_IN_NAME, BookReadError, RecordHeld, read_record

log = get_logger(__name__)

HELD_TRIES = 2          # a held record is tried again this often, then its book counts as not read
NEWS_S = 0.5            # a long first reading tells what it has this often


# =============================================================== words


def fold(text: str) -> str:
    """Small letters, no accents, one space for anything that is not a letter or a digit."""
    text = str(text or "").replace("&", " and ")
    if text.isascii():
        return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))
    # accents only (Latin marks): the vowel signs of an Indian script are part of the word
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if unicodedata.combining(c) < 200).casefold()
    return " ".join("".join(c if c.isalnum() or unicodedata.category(c)[0] == "M" else " " for c in text).split())


_CHAPTER = re.compile(r"\b(?:chapter|chap|ch) ?0*(\d+)\b")


@dataclass(frozen=True)
class Text:
    """A name as it is searched."""
    key: str = ""
    tight: str = ""                          # without its spaces: "casebased" finds "Case-Based"
    numbers: frozenset[str] = frozenset()    # whole numbers: "4" finds 4, never 14 or 40
    chapters: frozenset[str] = frozenset()   # the chapter numbers it bears: "ch 4"

    @classmethod
    def of(cls, text: str, number: int | None = None) -> "Text":
        key = fold(text)
        own = {str(number)} if number is not None else set()
        return cls(key, key.replace(" ", ""),
                   frozenset({n.lstrip("0") or "0" for n in re.findall(r"\d+", key)} | own),
                   frozenset(set(_CHAPTER.findall(key)) | own))

    def has(self, word: str) -> bool:
        if word[0] == "#":
            return word[1:] in self.chapters
        if word.isdecimal():
            return (word.lstrip("0") or "0") in self.numbers
        return word in self.key or (len(word) >= 4 and word in self.tight)


def words_of(search: str) -> tuple[str, ...]:
    """The words of a search; "ch 4" and "Chapter 4" become one, "#4"."""
    return tuple(_CHAPTER.sub(r" #\1 ", fold(search)).split())


# =============================================================== a book's files


@dataclass(frozen=True)
class Line:
    """One chapter or part of a split book (several files when the size limit cut it)."""
    name: str                                # "Ch 4 · Ledger"; a part: "MCQs"
    chapter: str                             # a part: the chapter it is of; "" = a chapter, or not known
    pages: tuple[tuple[int, int], ...]       # of the book it was cut from
    paths: tuple[Path, ...]
    own: Text = field(repr=False)
    of: Text = field(default=Text(), repr=False)      # its chapter, as it is searched


_SAYS_NUMBER = re.compile(r"\s*(?:chapter|chap|ch|unit|lesson)\b", re.I)


def _pages(pieces: Sequence[dict]) -> tuple[tuple[int, int], ...]:
    out: list[list[int]] = []
    try:
        for a, b in sorted((int(a), int(b)) for e in pieces for a, b in e.get("source_pages") or []):
            if out and a <= out[-1][1] + 1:
                out[-1][1] = max(out[-1][1], b)
            else:
                out.append([a, b])
    except (TypeError, ValueError):
        return ()
    return tuple((a, b) for a, b in out)


def _number(e: dict) -> int | None:
    n = e.get("number")
    if isinstance(n, int):
        return n
    m = _CH_IN_NAME.search(Path(str(e["name"])).stem)      # a record from before 2.1 has it there only
    return int(m.group(1)) if m else None


def lines_of(folder: Path, data: dict[str, Any]) -> tuple[Line, ...]:
    """The files a record lists: chapters (papers, appendices) first, then parts, each in the book's order."""
    groups: dict[tuple[bool, str], list[dict]] = {}
    others = [e for e in data["files"] if not isinstance(e, dict) or e.get("kind") != "subsection"]
    for e in others + gather.once(data["files"], folder):
        if isinstance(e, dict) and isinstance(e.get("name"), str) and e["name"]:
            groups.setdefault((e.get("kind") == "subsection", gather.stem_of(e).casefold()), []).append(e)
    whole: list[Line] = []
    parts: list[Line] = []
    homes: list[gather.Home] = []
    shown: list[tuple[str, Text]] = []       # the same chapters, as a part's line names them
    for part, pieces in sorted(groups.items(), key=lambda g: g[0][0]):       # chapters first: parts look them up
        pieces.sort(key=lambda e: e["part"] if isinstance(e.get("part"), int) else 0)
        e = pieces[0]
        paths = tuple(folder / Path(*x["name"].split("/")) for x in pieces)
        title = " ".join(gather._titled(e).split()) or gather.stem_of(e)
        number = _number(e)
        if not part[0]:
            chapter = e.get("kind") == "chapter"
            name = f"Ch {number} · {title}" if chapter and number is not None and not _SAYS_NUMBER.match(title) \
                else title
            text = Text.of(f"{title} {e.get('number_text') or ''}", number if chapter else None)
            whole.append(Line(name, "", _pages(pieces), paths, text))
            if chapter:
                homes.append(gather.Home(gather.stem_of(e), gather._titled(e), e.get("number"),
                                         str(e.get("book_part") or ""), gather.bands(e)))
                for x in pieces[1:]:
                    homes[-1].bands.update(gather.bands(x))
                shown.append((name, text))
            continue
        i = gather._home_of(e, homes)
        if i is None:                        # the record does not tell: its own title says all there is
            parts.append(Line(title, "", _pages(pieces), paths, Text.of(f"{title} {e.get('part_kind') or ''}")))
            continue
        head = homes[i].title + " - "
        name = gather._titled(e)
        name = name[len(head):].strip() if homes[i].title and name.startswith(head) else title
        kind = gather._kind_of(e, homes[i])          # "MCQs", as his list and the file's name have it
        text = Text.of(f"{kind} {name}")
        if kind and fold(kind) != fold(name):        # the book's own words for it, which he may search for
            name = f"{kind} ({name})"
        parts.append(Line(name, shown[i][0], _pages(pieces), paths, text, shown[i][1]))
    return tuple(whole + sorted(parts, key=lambda x: x.pages[:1] or ((0, 0),)))


def find(lines: Iterable[Line], words: Sequence[str], book: Text) -> list[Line]:
    """The lines these words find. Every word must be found, at least one in the line's own name;
    the others may be its chapter's or its book's ("mcqs goodwill", "abc ledger"). Lines that
    need nothing of the book's name come first."""
    alone, helped = [], []
    for x in lines:
        hit = helps = False
        for w in words:
            if x.own.has(w):
                hit = hit or len(w) > 1 or w.isdecimal()       # one letter alone is in every name
            elif x.of.has(w):
                pass
            elif book.has(w):
                helps = True
            else:
                break
        else:
            if hit:
                (helped if helps else alone).append(x)
    return alone + helped


# =============================================================== kept in memory


def key_of(folder: str) -> str:
    return os.path.normcase(os.path.normpath(folder))


@dataclass(frozen=True)
class Known:
    """What is known of the books' insides; never changed, so any thread may hold it."""
    lines: dict[str, tuple[Line, ...]] = field(default_factory=dict)     # by key_of(folder)
    unread: tuple[str, ...] = ()             # folders whose books cannot be searched inside


class Insides:
    """The records of the split books, read once. Used by one worker thread at a time."""

    def __init__(self) -> None:
        self._kept: dict[str, tuple[tuple[int, int], tuple[Line, ...] | None]] = {}     # stamp, None = damaged

    def look(self, folders: Sequence[str], cancel: Callable[[], bool] = lambda: False,
             news: Callable[[Known], None] | None = None) -> Known | None:
        """Read what is new or changed. None = cancelled. `news` gets what is known so far."""
        drives: dict[str, bool] = {}         # a drive that is not there is asked once, not once a book
        lines: dict[str, tuple[Line, ...]] = {}
        unread: list[str] = []
        said = time.monotonic()
        for folder in folders:
            if cancel():
                return None
            got = self._one(folder, drives)
            if got is None:
                unread.append(folder)
            else:
                lines[key_of(folder)] = got
            if news is not None and time.monotonic() - said >= NEWS_S:
                news(Known(dict(lines), tuple(unread)))
                said = time.monotonic()
        self._kept = {k: v for k, v in self._kept.items() if k in {key_of(f) for f in folders}}
        return Known(lines, tuple(unread))

    def _one(self, folder: str, drives: dict[str, bool]) -> tuple[Line, ...] | None:
        """The book's lines; None = its record is missing, damaged or cannot be read just now."""
        key = key_of(folder)
        drive = os.path.splitdrive(key)[0]
        if drive and drive not in drives:
            drives[drive] = os.path.isdir(drive + os.sep)
        if drive and not drives[drive]:
            return None
        try:
            st = os.stat(os.path.join(folder, MANIFEST_NAME))
        except (OSError, ValueError):
            return None
        stamp = (st.st_mtime_ns, st.st_size)      # taken before reading: a change meanwhile is seen next time
        old = self._kept.get(key)
        if old is not None and old[0] == stamp:
            return old[1]
        lines: tuple[Line, ...] | None = None
        try:
            lines = lines_of(Path(folder), read_record(folder, HELD_TRIES))
        except RecordHeld:
            return None                           # not kept: tried again at the next look
        except BookReadError:
            pass
        except Exception:  # noqa: BLE001  an odd record must not cost him the other books
            log.exception("split record not understood", extra={"path": folder})
        self._kept[key] = (stamp, lines)
        return lines
