"""Whole-folder scan: every PDF under a folder, with its COC info and duplicate status.

Built for his OneDrive COC tree (lesson 7: listing a big OneDrive folder once
hung for 2+ minutes; cloud-only files download when opened):
- The listing walks os.scandir lazily on a helper thread, so a directory call
  that stalls inside Windows cannot hang the caller: the scan stops at the
  time limit or on cancel and returns what it has (timed_out / cancelled set).
- Cloud-only files are recognised from the listing's attributes and reported
  as "not downloaded"; they are never opened.
- _Duplicates folders are skipped unless asked for.
- Reading costs per file: 4 MB for the fingerprint, the PDF's page table for
  the page count, and only where two files have the same page count, three
  small page renders for the signature.
"""
from __future__ import annotations

import json
import os
import queue
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Iterator

from ..log import get_logger
from ..export.options import PICKED_FOLDER
from .coc import DUPLICATES_FOLDER, SPECIAL_FOLDERS, CocInfo, parse_coc_name, sort_key
from .duplicates import DuplicateInfo, DupKind, compare, history_match
from .history import Library, default_library
from .identity import BookIdentity, identify, is_cloud_only, norm

log = get_logger(__name__)

NOT_DOWNLOADED = "not downloaded"
READY = "ready"
NOT_CHECKED = "not checked"


@dataclass
class ScanEntry:
    path: str
    name: str
    relative: str                    # path under the scanned folder
    size: int
    coc: CocInfo | None
    in_duplicates_folder: bool
    cloud_only: bool
    status: str = NOT_CHECKED        # ready / not downloaded / could not open ... / not checked
    fingerprint: str = ""
    page_count: int | None = None
    duplicate: DuplicateInfo | None = None
    # a file of an earlier split (a chapter, a part, the index): it sits in a folder holding
    # Split+'s record (split_manifest.json), or under one. The book it came from, else "".
    split_of: str = ""

    @property
    def is_duplicate(self) -> bool:
        return self.duplicate is not None and not self.duplicate.is_split_before


@dataclass
class ScanResult:
    folder: str
    books: list[ScanEntry] = field(default_factory=list)
    cancelled: bool = False
    timed_out: bool = False          # listing stopped at the time limit; list is partial
    seconds: float = 0.0
    skipped_folders: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)   # folders that could not be listed

    def __iter__(self) -> Iterator[ScanEntry]:
        return iter(self.books)

    def __len__(self) -> int:
        return len(self.books)

    def duplicates(self) -> list[ScanEntry]:
        return [b for b in self.books if b.is_duplicate]

    def not_downloaded(self) -> list[ScanEntry]:
        return [b for b in self.books if b.cloud_only]


_DONE = object()
_scandir = os.scandir     # one indirection, so a test can make a listing stall


def _walk(root: Path, recursive: bool, skip_dups: bool, out: queue.Queue, stop: threading.Event) -> None:
    """Producer: put (path, stat, in_dups) for each PDF, ('skip', path) and
    ('error', path) notes, then _DONE."""
    stack: list[tuple[Path, bool]] = [(root, False)]
    try:
        while stack and not stop.is_set():
            folder, in_dups = stack.pop()
            try:
                it = _scandir(folder)
            except OSError as e:
                out.put(("error", f"{folder}: {e.strerror or e}"))
                continue
            subdirs: list[tuple[Path, bool]] = []
            with it:
                for entry in it:
                    if stop.is_set():
                        return
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if not recursive or entry.name.startswith("."):
                                continue
                            dup = entry.name.lower() == DUPLICATES_FOLDER.lower()
                            if dup and skip_dups:
                                out.put(("skip", entry.path))
                                continue
                            subdirs.append((Path(entry.path), in_dups or dup))
                        elif entry.name.lower().endswith(".pdf") and entry.is_file(follow_symlinks=False):
                            out.put((entry.path, entry.stat(follow_symlinks=False), in_dups))
                    except OSError:
                        continue
            stack.extend(reversed(sorted(subdirs, key=lambda d: d[0].name.lower())))
    finally:
        out.put(_DONE)


SPLIT_RECORD = "split_manifest.json"     # = export.exporter.MANIFEST_NAME (not imported: keeps this light)


def _split_of(folder: Path, root: Path, cache: dict[str, str | None]) -> str | None:
    """The book an exported file came from when `folder` (or one above it, up to the scanned
    root) holds Split+'s record of an export; None when no folder there holds one."""
    chain: list[str] = []
    here = folder
    found: str | None = None
    while True:
        key = os.path.normcase(str(here))
        if key in cache:
            found = cache[key]
            break
        chain.append(key)
        if here.name.startswith(PICKED_FOLDER):            # (parts he picked have no record)
            found = "a book"
            break
        record = here / SPLIT_RECORD
        if record.is_file():
            found = "a book"
            try:
                data = json.loads(record.read_text(encoding="utf-8"))
                src = data.get("source") if isinstance(data, dict) else None
                name = (data.get("book") if isinstance(data, dict) else "") or \
                    (Path(src["name"]).stem if isinstance(src, dict) and src.get("name") else "")
                if isinstance(name, str) and name.strip():
                    found = name.strip()
            except (OSError, ValueError, TypeError):
                pass
            break
        if os.path.normcase(str(here)) == os.path.normcase(str(root)) or here.parent == here:
            break
        here = here.parent
    for key in chain:
        cache[key] = found
    return found


def _preference(e: ScanEntry) -> tuple:
    """Which copy counts as the original: outside _Duplicates, no _copy
    marker, not parked in _Year unknown / _Unidentified, then COC order."""
    parked = any(part.lower() in SPECIAL_FOLDERS for part in Path(e.relative).parts[:-1])
    return (e.in_duplicates_folder, bool(e.coc and e.coc.copy), parked, sort_key(e.name), e.path.lower())


def scan_folder(path: str | Path, recursive: bool = True, skip_duplicates_folders: bool = True,
                cancel: Callable[[], bool] | None = None,
                progress: Callable[[float, str], None] | None = None,
                *, check_duplicates: bool = True, current_list: Iterable[str | Path] = (),
                library: Library | None = None, use_history: bool = True,
                time_limit: float = 60.0) -> ScanResult:
    """List the PDFs under `path` with their COC info and duplicate status,
    sorted by class / type / publisher / year / volume.

    progress(fraction, text) and cancel() follow the export's conventions.
    time_limit (seconds) bounds the LISTING; checking the files afterwards
    honours cancel. Nothing is ever written into the scanned folder."""
    t0 = time.perf_counter()
    root = Path(path)
    res = ScanResult(str(root))
    cancelled = (lambda: bool(cancel and cancel()))

    def tick(f: float, text: str) -> None:
        if progress:
            progress(max(0.0, min(0.99, f)), text)

    # ---- 1. list (lazy, on a helper thread, time-boxed)
    q: queue.Queue = queue.Queue()
    stop = threading.Event()
    threading.Thread(target=_walk, args=(root, recursive, skip_duplicates_folders, q, stop),
                     name="splitplus-scan", daemon=True).start()
    deadline = t0 + time_limit
    split_dirs: dict[str, str | None] = {}     # folder -> the book of the split record in or above it
    while True:
        if cancelled():
            res.cancelled = True
            break
        if time.perf_counter() > deadline:
            res.timed_out = True
            break
        try:
            item = q.get(timeout=0.1)
        except queue.Empty:
            continue
        if item is _DONE:
            break
        if item[0] == "skip":
            res.skipped_folders.append(item[1])
            continue
        if item[0] == "error":
            res.errors.append(item[1])
            continue
        fpath, st, in_dups = item
        cloud = is_cloud_only(fpath, st)
        res.books.append(ScanEntry(
            path=fpath, name=os.path.basename(fpath), relative=os.path.relpath(fpath, root),
            size=st.st_size, coc=parse_coc_name(fpath), in_duplicates_folder=in_dups, cloud_only=cloud,
            status=NOT_DOWNLOADED if cloud else NOT_CHECKED,
            split_of=_split_of(Path(fpath).parent, root, split_dirs) or ""))
        if len(res.books) % 25 == 0:
            tick(0.0, f"Found {len(res.books)} PDFs")
    stop.set()
    if res.timed_out:
        log.warning("folder listing hit the time limit", extra={"folder": str(root), "found": len(res.books)})

    res.books.sort(key=lambda e: (sort_key(e.name), e.in_duplicates_folder, e.path.lower()))
    if res.cancelled:
        res.seconds = time.perf_counter() - t0
        return res

    # ---- 2. identify local files (fingerprint + page count)
    local = [e for e in res.books if not e.cloud_only]
    ids: dict[str, BookIdentity] = {}
    for i, e in enumerate(local):
        if cancelled():
            res.cancelled = True
            break
        tick(i / max(1, len(local)) * (0.7 if check_duplicates else 1.0), f"Reading {e.name}")
        try:
            ident = identify(e.path)
        except OSError as err:
            e.status = f"could not read the file ({err.strerror or err})"
            continue
        if ident.ok:
            e.status, e.fingerprint, e.page_count = READY, ident.fingerprint, ident.page_count
            ids[e.path] = ident
        else:
            e.status = ident.error

    # ---- 3. duplicates: against the list, each other, and the history
    if check_duplicates and not res.cancelled:
        listed = {norm(p): str(p) for p in current_list}
        scanned = {norm(k) for k in ids}
        list_ids: list[BookIdentity] = []
        for p in listed.values():
            try:
                if os.path.exists(p) and not is_cloud_only(p) and norm(p) not in scanned:
                    list_ids.append(identify(p))
            except OSError:
                continue
        lib = (library or default_library()) if use_history else None
        originals: list[BookIdentity] = []
        order = sorted((e for e in res.books if e.path in ids or norm(e.path) in listed), key=_preference)
        for i, e in enumerate(order):
            if cancelled():
                res.cancelled = True
                break
            tick(0.7 + 0.3 * i / max(1, len(order)), f"Checking {e.name}")
            if norm(e.path) in listed:
                e.duplicate = DuplicateInfo(DupKind.IN_LIST, "already in the list", other_path=listed[norm(e.path)])
                if e.path in ids:
                    originals.append(ids[e.path])
                continue
            ident = ids[e.path]
            found = compare(ident, list_ids + originals)
            hist = history_match(ident, lib) if lib else None
            if found and hist:
                found.also = hist.message if not hist.gone else ""
            e.duplicate = found or (hist if hist is not None and not hist.gone else None)   # its files deleted: a new book
            if found is None:
                originals.append(ident)

    res.seconds = time.perf_counter() - t0
    log.info("folder scanned", extra={
        "folder": str(root), "pdfs": len(res.books), "seconds": round(res.seconds, 2),
        "duplicates": len(res.duplicates()), "not_downloaded": len(res.not_downloaded()),
        "timed_out": res.timed_out, "cancelled": res.cancelled})
    return res
