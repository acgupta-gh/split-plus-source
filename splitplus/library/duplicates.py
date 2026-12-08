"""The duplicate-book warning, in plain words.

check_book(path, current_list) answers one of:
  "already in the list"
  "same book as <other file> (byte-identical)"
  "looks like the same book as <other file> (same pages, different file)"
  "already split on 3 Dec 2026 to <folder>"
  "looks like a book already split on 3 Dec 2026 to <folder>"
or None. It never alarms on a guess: "looks like" needs equal page counts and
three matching inner pages (see identity.same_content).
"""
from __future__ import annotations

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


def history_match(ident: BookIdentity, library: Library) -> DuplicateInfo | None:
    rec = library.find_fingerprint(ident.fingerprint) if ident.ok else None
    if rec:
        return _split_info(DupKind.SPLIT_BEFORE, "already split on", rec)
    if ident.ok and ident.page_count in library.page_counts():
        rec = library.find_similar(ident.signature())
        if rec:
            return _split_info(DupKind.LOOKS_SPLIT_BEFORE, "looks like a book already split on", rec)
    return None


def _split_info(kind: DupKind, words: str, rec: SplitRecord) -> DuplicateInfo:
    return DuplicateInfo(kind, f"{words} {rec.date_words} to {rec.output_folder}",
                         other_path=rec.source_path, split_on=rec.date, output_folder=rec.output_folder)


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
        found.also = hist.message
        return found
    return found or hist
