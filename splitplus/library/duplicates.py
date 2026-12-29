"""The duplicate-book warning, in plain words.

check_book(path, current_list) answers one of:
  "already in the list"
  "same book as <other file> (byte-identical)"
  "looks like the same book as <other file> (same pages, different file)"
  "already split on 3 Dec 2026 to <folder>"
  "looks like a book already split on 3 Dec 2026 to <folder>"
(with how many of that split's files are not there any more; `gone` when none is) or None. It never alarms on a guess: "looks like" needs equal page counts and
three matching inner pages (see identity.same_content).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Iterable

from .history import Library, SplitRecord, default_library
from .identity import BookIdentity, identify, is_cloud_only, norm, same_content


class DupKind(str, Enum):
    IN_LIST = "in_list"
    IDENTICAL = "identical"
    LOOKS_SAME = "looks_same"
    SPLIT_BEFORE = "split_before"
    LOOKS_SPLIT_BEFORE = "looks_split_before"


@dataclass
class DuplicateInfo:
    kind: DupKind
    message: str                 # the line to show him
    other_path: str = ""         # the other file, for IDENTICAL / LOOKS_SAME / IN_LIST
    split_on: str = ""           # ISO date, for the SPLIT kinds
    output_folder: str = ""      # for the SPLIT kinds
    also: str = ""               # a second fact, e.g. "also split on ..." when a list match came first
    gone: bool = False           # that split's files are all deleted: no reason to hold the book
    date_words: str = ""         # "3 Dec 2026"

    @property
    def is_split_before(self) -> bool:
        return self.kind in (DupKind.SPLIT_BEFORE, DupKind.LOOKS_SPLIT_BEFORE)


def _label(path: str | Path) -> str:
    return Path(str(path)).name


def identical(a: BookIdentity, b: BookIdentity) -> bool:
    """Byte-identical: same fingerprint, confirmed by a whole-file hash."""
    if not (a.ok and b.ok) or a.fingerprint != b.fingerprint or a.size != b.size:
        return False
    if norm(a.path) == norm(b.path):
        return True
    return a.sha256() == b.sha256()


def looks_same(a: BookIdentity, b: BookIdentity) -> bool:
    if not (a.ok and b.ok) or a.page_count != b.page_count or not a.page_count:
        return False
    return same_content(a.signature(), b.signature())


def split_files(output_folder: str | Path) -> tuple[int, int] | None:
    """(how many of the files that split's record lists are there, how many it lists). (0, 0) = its
    folder is gone or empty. None = cannot be told: the drive is not there, or the folder holds
    files but no record that can be read. Never guesses "deleted" from a drive that is away."""
    folder = Path(str(output_folder))
    try:
        if not folder.is_dir():
            return (0, 0) if folder.anchor and Path(folder.anchor).is_dir() else None
        try:
            data = json.loads((folder / "split_manifest.json").read_text(encoding="utf-8"))
            names = [f["name"] for f in data["files"]]
        except FileNotFoundError:
            return None if any(folder.iterdir()) else (0, 0)
        except (ValueError, KeyError, TypeError):
            return None
        return sum((folder / n).is_file() for n in names), len(names)
    except OSError:
        return None


def history_match(ident: BookIdentity, library: Library) -> DuplicateInfo | None:
    """The latest split of this book whose files are still there; else the latest one, `gone`."""
    recs = library.all_fingerprint(ident.fingerprint) if ident.ok else []
    if recs:
        return _split_info(DupKind.SPLIT_BEFORE, "already split on", recs)
    if ident.ok and ident.page_count in library.page_counts():
        recs = library.all_similar(ident.signature())
        if recs:
            return _split_info(DupKind.LOOKS_SPLIT_BEFORE, "looks like a book already split on", recs)
    return None


def _split_info(kind: DupKind, words: str, recs: list[SplitRecord]) -> DuplicateInfo:
    rec, there = recs[0], split_files(recs[0].output_folder)
    for r in recs:
        n = split_files(r.output_folder)
        if n is None or n[0] > 0:
            rec, there = r, n
            break
    message = f"{words} {rec.date_words} to {rec.output_folder}"
    if there is not None and 0 < there[0] < there[1]:
        message += f" ({there[1] - there[0]} of its {there[1]} files are not there any more)"
    return DuplicateInfo(kind, message, other_path=rec.source_path, split_on=rec.date,
                         output_folder=rec.output_folder, gone=there is not None and there[0] == 0,
                         date_words=rec.date_words)


def said(message: str) -> str:
    """The message as the rest of a sentence that begins with the book's name."""
    return message if message.startswith("looks ") else "is " + ("the " if message.startswith("same ") else "") + message


def compare(ident: BookIdentity, others: Iterable[BookIdentity]) -> DuplicateInfo | None:
    """Byte-identical first (cheap), then same-content among equal page counts."""
    others = [o for o in others if o.ok and norm(o.path) != norm(ident.path)]
    for o in others:
        if identical(ident, o):
            return DuplicateInfo(DupKind.IDENTICAL, f"same book as {_label(o.path)} (byte-identical)",
                                 other_path=o.path)
    for o in others:
        if o.page_count == ident.page_count and looks_same(ident, o):
            return DuplicateInfo(DupKind.LOOKS_SAME,
                                 f"looks like the same book as {_label(o.path)} (same pages, different file)",
                                 other_path=o.path)
    return None


def check_book(path: str | Path, current_list: Iterable[str | Path] = (),
               library: Library | None = None, use_history: bool = True) -> DuplicateInfo | None:
    """Is this book already in the list, a copy of one in it, or split before?

    current_list holds the paths already in his list. A cloud-only file is
    only checked by path (reading it would start a download)."""
    me = norm(path)
    listed = [str(p) for p in current_list]
    for p in listed:
        if norm(p) == me:
            return DuplicateInfo(DupKind.IN_LIST, "already in the list", other_path=p)
    if is_cloud_only(path):
        return None
    try:
        ident = identify(path)
    except OSError:
        return None
    if not ident.ok:
        return None
    others: list[BookIdentity] = []
    for p in listed:
        try:
            if os.path.exists(p) and not is_cloud_only(p):
                others.append(identify(p))
        except OSError:
            continue
    found = compare(ident, others)
    hist = history_match(ident, library or default_library()) if use_history else None
    if found and hist:
        found.also = hist.message if not hist.gone else ""
        return found
    return found or hist
