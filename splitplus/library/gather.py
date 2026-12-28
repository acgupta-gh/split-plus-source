"""One kind of part ("MCQs") of a chapter, gathered from several split books.

A book exported with "Export chapters + parts" lists its part files in split_manifest.json
beside the chapter files. This reads them, puts each under its chapter (read_split_book), and
answers what "By chapter" asks once he picks a kind: which files, which books have none. The
matching of chapters and the saved chapter map know nothing of parts.

Everything comes from the record: its part_kind and of_chapter (since 25 Dec 2026), or, in an older
record, the part's title ("Goodwill - Multiple Choice Questions"), number and pages. A part he
left out was never written, so it is not in the record. No Qt here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable, Sequence

from ..export import naming
from ..log import get_logger
from ..subsections import partnames

if TYPE_CHECKING:
    from .chapters import BookChapter, SplitBook

log = get_logger(__name__)

KIND_MAX = 40                    # a kind's folder, and its name in a file name, is cut to this
_PIECE = re.compile(r" - Part \d+$")           # a file the size limit cut: "... - Part 2"
_PIECE_TITLE = re.compile(r"\s*\(Part \d+\)\s*$")
_UNNAMED = re.compile(r"^Part \d+$")            # what a part with no name is called


@dataclass(frozen=True)
class BookPart:
    """One part of one chapter of a split book (several files when the size limit cut it)."""
    kind: str                    # "MCQs"; a name of his own as he typed it; "" = no name
    paths: tuple[Path, ...]
    at: tuple[int, float]        # where it begins in the book: page, how far down
    there: bool                  # all its files were on the disk when the record was read


@dataclass
class Home:
    """A chapter as the record lists it: what a part is matched against."""
    stem: str                    # its file as listed, without ".pdf" (and "- Part 2")
    title: str
    number: Any
    book_part: str
    bands: dict[int, tuple[float, float]] = field(default_factory=dict)


def stem_of(entry: dict) -> str:
    stem = re.sub(r"\.pdf$", "", str(entry.get("name") or ""), flags=re.I)
    return _PIECE.sub("", stem) if isinstance(entry.get("part"), int) else stem


def bands(entry: dict) -> dict[int, tuple[float, float]]:
    """Which stretch of which source page a listed file holds."""
    out: dict[int, tuple[float, float]] = {}
    try:
        for a, b in entry.get("source_pages") or []:
            for p in range(int(a), int(b) + 1):
                out[p] = (0.0, 1.0)
        cut: dict[int, tuple[float, float]] = {}
        for p, y0, y1 in entry.get("cut_pages") or []:
            if int(p) in out:                # two stretches of one page ("One file"): from the first to the last
                a, b = cut.get(int(p), (1.0, 0.0))
                cut[int(p)] = (min(a, float(y0)), max(b, float(y1)))
        out.update(cut)
    except (TypeError, ValueError):
        pass
    return out


def _inside(part: dict[int, tuple[float, float]], home: Home) -> bool:
    if not part or not home.bands:
        return False
    return all(p in home.bands and home.bands[p][0] - 0.01 <= y0 and y1 <= home.bands[p][1] + 0.01
               for p, (y0, y1) in part.items())


def _titled(entry: dict) -> str:
    title = str(entry.get("title") or "")
    return _PIECE_TITLE.sub("", title) if isinstance(entry.get("part"), int) else title


def _home_of(entry: dict, homes: Sequence[Home]) -> int | None:
    """The chapter a part file belongs to, or None when the record does not tell."""
    link = str(entry.get("of_chapter") or "").casefold()
    if link:
        hit = [i for i, h in enumerate(homes) if h.stem.casefold() == link]
        if len(hit) == 1:
            return hit[0]
    title, mine = _titled(entry), bands(entry)
    near = [i for i, h in enumerate(homes) if h.book_part == str(entry.get("book_part") or "")]
    named = [i for i in near if homes[i].number == entry.get("number") and homes[i].title
             and title.startswith(homes[i].title + " - ")]
    if len(named) == 1:
        return named[0]
    held = [i for i in (named or near) if _inside(mine, homes[i])]
    if len(held) == 1:
        return held[0]
    best = max((len(homes[i].title) for i in held), default=0)      # "Goodwill" / "Goodwill - II"
    longest = [i for i in held if len(homes[i].title) == best]
    return longest[0] if named and len(longest) == 1 else None


def _kind_of(entry: dict, home: Home) -> str:
    said = " ".join(str(entry.get("part_kind") or "").split())
    if said:
        return said
    title = _titled(entry)
    shown = title[len(home.title) + 3:] if home.title and title.startswith(home.title + " - ") \
        else title.rpartition(" - ")[2]
    return "" if _UNNAMED.match(shown.strip()) else partnames.standard(shown)


def once(files: Iterable[Any], folder: Path) -> list[dict]:
    """The record's part files, each part once. Saved by chapter and by part ("Both"), its second
    file says which one it is the same as: it counts only when that one is not there any more."""
    parts = [e for e in files if isinstance(e, dict) and e.get("kind") == "subsection" and isinstance(e.get("name"), str) and e["name"]]
    doubles = {str(e.get("same_as")).casefold() for e in parts if e.get("same_as")}
    if not doubles:
        return parts
    first: dict[str, bool] = {}              # the file it is the same as -> are all its pieces there?
    for e in parts:
        stem = stem_of(e).casefold()
        if not e.get("same_as") and stem in doubles:
            first[stem] = first.get(stem, True) and (folder / Path(*e["name"].split("/"))).is_file()
    return [e for e in parts if (not first.get(str(e["same_as"]).casefold(), False) if e.get("same_as")
                                 else first.get(stem_of(e).casefold(), True))]


def file_parts(files: Iterable[Any], homes: Sequence[Home], folder: Path) -> list[tuple[BookPart, ...]]:
    """The part files of each chapter in homes (same order), in page order."""
    groups: dict[str, list[dict]] = {}
    for e in once(files, folder):
        groups.setdefault(stem_of(e).casefold(), []).append(e)
    found: list[list[tuple[tuple, BookPart]]] = [[] for _ in homes]
    for stem, pieces in groups.items():
        pieces.sort(key=lambda e: e["part"] if isinstance(e.get("part"), int) else 0)
        i = _home_of(pieces[0], homes)
        if i is None:
            log.info("part file fits no chapter of its record", extra={"file": stem})
            continue
        held: dict[int, tuple[float, float]] = {}
        for e in reversed(pieces):
            held.update(bands(e))
        first = min(held, default=0)
        at = (first, held[first][0] if held else 0.0)
        paths = tuple(folder / Path(*str(e["name"]).split("/")) for e in pieces)
        found[i].append(((at, stem), BookPart(_kind_of(pieces[0], homes[i]), paths, at,
                                             all(p.is_file() for p in paths))))
    return [tuple(p for _k, p in sorted(x, key=lambda t: t[0])) for x in found]


# =============================================================== what he picked


def same_kind(a: str, b: str) -> bool:
    return a.casefold() == b.casefold()


def of_kind(ch: "BookChapter", kind: str) -> list[BookPart]:
    """This chapter's parts of one kind, in page order, those whose file is gone included."""
    return [p for p in ch.parts if p.kind and same_kind(p.kind, kind)]


def has(ch: "BookChapter", kind: str) -> bool:
    return any(p.there for p in of_kind(ch, kind))


def kinds_in(books: Iterable["SplitBook"]) -> list[str]:
    """The kinds these books have part files of: the standard names in their order, then his own."""
    seen: dict[str, str] = {}
    for b in books:
        for ch in b.chapters:
            for p in ch.parts:
                if p.kind and p.there:
                    seen.setdefault(p.kind.casefold(), p.kind)
    order = {k.casefold(): i for i, k in enumerate(partnames.STANDARD)}
    return [seen[k] for k in sorted(seen, key=lambda k: (order.get(k, len(order)), k))]


def file_word(kind: str) -> str:
    """The kind as it stands in file and folder names."""
    return naming.safe_name(naming.clean(kind)[:KIND_MAX].rstrip(" .-"), "Part")


@dataclass(frozen=True)
class Copy:
    """One part file to copy: how it is named (naming.fit_stem) and whose it is (MadeFiles)."""
    src: Path
    pattern: str
    label: str
    owner: str
    title: str = ""              # "" = the chapter's own
    family: str = ""             # what the owners of all this chapter's copies (of this kind) begin with


def copies(ch: "BookChapter", kind: str) -> list[Copy]:
    """This chapter's files of one kind. The kind and "(part 2)" stand in the pattern, so a long
    title is cut before them."""
    parts = of_kind(ch, kind)
    word = file_word(kind).replace("{", "(").replace("}", ")")
    head = "{book} - Ch {num} - {title} - " if ch.number is not None else "{book} - {title} - "
    out = []
    family = f"{ch.fingerprint}|{ch.key}|part:{kind.casefold()}|"
    for n, part in enumerate(parts, start=1):
        which = f" (part {n})" if len(parts) > 1 else ""
        for k, src in enumerate(part.paths, start=1):
            piece = f" - Part {k}" if len(part.paths) > 1 else ""
            out.append(Copy(src, head + word + which + piece, f"{ch.label} - {kind}{which}",
                            f"{family}{n}|{k}", family=family))
    return out


def to_join(chapters: Sequence["BookChapter"], kind: str) -> tuple[list["BookChapter"], list[str]]:
    """(the same chapters holding only their files of this kind, those with none left out; what
    could not be used because its file is gone)."""
    out, gone = [], []
    for ch in chapters:
        paths: list[Path] = []
        for part in of_kind(ch, kind):
            lost = [p for p in part.paths if not p.is_file()]
            if lost:
                gone.append(f"'{ch.label}': its {kind} file '{lost[0].name}' is no longer in '{lost[0].parent}', "
                            "so it was left out. Export the book again or put the file back.")
            else:
                paths.extend(part.paths)
        if paths:
            out.append(replace(ch, paths=tuple(paths)))
    return out, gone


def gaps(kind: str, groups: Sequence[tuple[str, Sequence["BookChapter"]]],
         books: Iterable["SplitBook"]) -> list[str]:
    """Plain lines about what was not there: chapters no book has this kind for, books with no part
    files at all (and how to get them), and book chapters without this kind."""
    cut = {b.fingerprint for b in books if any(ch.parts for ch in b.chapters)}
    empty = [name for name, chs in groups if chs and not any(of_kind(ch, kind) for ch in chs)]
    some = [ch for _n, chs in groups if any(of_kind(x, kind) for x in chs) for ch in chs]
    bare = list(dict.fromkeys(ch.book for _n, chs in groups for ch in chs if ch.fingerprint not in cut))
    without = [ch.label for ch in some if ch.fingerprint in cut and not of_kind(ch, kind)]
    out = []
    if empty:
        out.append(f"Skipped, no {kind} file in any of the books: {_some(empty)}.")
    if bare:
        out.append(f"No part files yet: {_some(bare)}. Open the book in Split+ and press "
                   "\"Export chapters + parts\", then come back here.")
    if without:
        out.append(f"No {kind} part in: {_some(without)}.")
    return out


def _some(names: Sequence[str], most: int = 6) -> str:
    text = "; ".join(names[:most])
    return text + (f"; and {len(names) - most} more" if len(names) > most else "")
