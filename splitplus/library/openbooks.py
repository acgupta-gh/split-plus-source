"""The open books, kept on disk so closing Split+ (or a crash) loses nothing (his pick, 19 Dec 2026).

`%LOCALAPPDATA%\\SplitPlus\\open\\` holds `list.json` (which books, in order) and one file per
book: its plan with his changes, what the page checks found, and how far its work had got.
Written through a temp file and os.replace, and only when something changed. The PDFs
themselves are never copied or touched.

Everything is kept by `pack` / `unpack`: plain JSON with the class name beside each record.
Only the classes in CLASSES are ever made again, a field this version does not know is
skipped, and one a saved book lacks gets its default, so an older or newer Split+ can read it.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from dataclasses import MISSING, fields, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from .. import models
from ..log import get_logger
from ..pageedits import PageEdits, Source
from ..quality.book import NeedsYou, QualityReport, RescanItem
from ..quality.page import PageMetrics
from .corrections import Start
from .joinparts import JoinedBook
from .learned import Learned, ShiftRule
from .splitfile import SplitFileInfo

log = get_logger(__name__)
VERSION = 1
TRIES = 10              # times a file held by another program is tried again, 0.1 s apart
WAIT_DAYS = 90          # unfinished work on a PDF that is not there (a drive not connected) is kept this long
CLASSES = {c.__name__: c for c in (
    models.BookPlan, models.Section, models.SubSection, models.PageFix, models.Suggestion, models.ListedChapter,
    PageEdits, Source, NeedsYou, QualityReport, RescanItem, PageMetrics, Start, JoinedBook, Learned, ShiftRule,
    SplitFileInfo)}
ENUMS = {c.__name__: c for c in (
    models.BookMode, models.SectionKind, models.SubKind, models.Certainty, models.FixKind)}


class Unreadable(Exception):
    """A saved book this version cannot bring back."""


class Busy(OSError):
    """A kept file another program holds just now: not damaged, never written over."""


def pack(o: Any) -> Any:
    if isinstance(o, Enum):
        return {"~e": type(o).__name__, "v": o.value}
    if o is None or isinstance(o, (bool, str)):
        return o
    if isinstance(o, (int, float)):
        return o if type(o) in (int, float) else o.item()      # a NumPy number from the page checks
    if is_dataclass(o):
        name = type(o).__name__
        if name not in CLASSES:
            raise TypeError(f"not a class a saved book holds: {name}")
        return {"~c": name, **{f.name: pack(getattr(o, f.name)) for f in fields(o)}}
    if isinstance(o, list):
        return [pack(x) for x in o]
    if isinstance(o, tuple):
        return {"~t": [pack(x) for x in o]}
    if isinstance(o, (set, frozenset)):
        return {"~s": [pack(x) for x in sorted(o)]}
    if isinstance(o, dict):
        return {"~d": [[pack(k), pack(v)] for k, v in o.items()]}
    if isinstance(o, Path):
        return {"~p": str(o)}
    if hasattr(o, "item"):
        return o.item()
    raise TypeError(f"cannot be kept: {type(o).__name__}")


def unpack(o: Any) -> Any:
    if isinstance(o, list):
        return [unpack(x) for x in o]
    if not isinstance(o, dict):
        return o
    if "~c" in o:
        cls = CLASSES.get(o["~c"])
        if cls is None:
            raise Unreadable(f"unknown record {o['~c']}")
        known = {f.name: f for f in fields(cls)}
        got = {k: unpack(v) for k, v in o.items() if k in known}
        lacking = [n for n, f in known.items()
                   if n not in got and f.default is MISSING and f.default_factory is MISSING]
        if lacking:
            raise Unreadable(f"{o['~c']} without {', '.join(lacking)}")
        return cls(**got)
    if "~e" in o:
        try:
            return ENUMS[o["~e"]](o["v"])
        except (KeyError, ValueError) as ex:
            raise Unreadable(f"unknown value {o}") from ex
    if "~t" in o:
        return tuple(unpack(x) for x in o["~t"])
    if "~s" in o:
        return {unpack(x) for x in o["~s"]}
    if "~d" in o:
        return {unpack(k): unpack(v) for k, v in o["~d"]}
    if "~p" in o:
        return Path(o["~p"])
    raise Unreadable("not a saved book")


def text_of(o: Any) -> str:
    # plain ASCII: one broken character in a name must not stop every book from being kept
    return json.dumps(pack(o), separators=(",", ":"))


def _read(path: Path) -> str:
    """The file's text. Another program (a virus scan, a backup) may hold it for a moment: tried
    again for a second, then Busy. Busy is not damaged: such a file is never written over."""
    for left in range(TRIES, -1, -1):
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise
        except OSError as ex:
            if not left:
                raise Busy(str(ex)) from ex
            time.sleep(0.1)
    raise AssertionError


def _write(path: Path, text: str) -> None:
    fd, tmp = tempfile.mkstemp(prefix=path.stem + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _rows_of(text: str) -> tuple[list[dict], str]:
    data = json.loads(text)
    rows = [dict(r) for r in data["books"] if isinstance(r.get("file"), str) and isinstance(r.get("path"), str)
            and r["file"] == Path(r["file"]).name]
    now = time.time()
    return ([r for r in rows if not r.get("away") or now - float(r["away"]) < WAIT_DAYS * 86400],
            str(data.get("front") or ""))


class OpenBooks:
    """The folder of open books. `rows` is the list as last read or written: one dict per book,
    {"file", "path", "name", "unfinished", "away" (when its PDF was first not found)}."""

    def __init__(self, folder: Path | str):
        self.folder = Path(folder)
        self.rows: list[dict] = []
        self.front = ""
        self._written: dict[str, str] = {}      # file name -> a digest of what is on disk
        self.broken = ""                        # why the list could not be read (it is set aside)
        self.busy = False                       # the list was held by another program: not read yet
        self.missed: list[dict] = []            # ... and read later: its books are kept for next time
        self._damaged: set[str] = set()         # files still to be set aside before they are written

    @staticmethod
    def file_of(pdf_path: str) -> str:
        key = os.path.normcase(os.path.abspath(pdf_path))
        return hashlib.sha256(key.encode("utf-8")).hexdigest()[:20] + ".json"

    # ------------------------------------------------------------ reading
    def read_list(self) -> list[dict]:
        path = self.folder / "list.json"
        self.rows, self.front, self.broken, self.busy = [], "", "", False
        try:
            self.rows, self.front = _rows_of(_read(path))
        except FileNotFoundError:
            return []
        except Busy:
            log.warning("list of open books held by another program")
            self.busy = True
            return []
        except Exception as ex:  # noqa: BLE001  damaged: set aside, never written over
            log.exception("list of open books not read")
            self.broken = str(ex) or type(ex).__name__
            self._aside(path)
            return []
        return list(self.rows)

    def read_book(self, row: dict) -> dict:
        """What was kept of one book: a dict of BookEntry fields. Raises when it cannot be read
        (Busy: not now, but it is not damaged)."""
        raw = json.loads(_read(self.folder / row["file"]))
        if not isinstance(raw, dict) or not isinstance(raw.get("entry"), dict):
            raise Unreadable("not a saved book")
        return {**unpack(raw["entry"]), **{k: unpack(raw[k]) for k in ("report", "engine") if raw.get(k) is not None}}

    def _aside(self, path: Path) -> None:
        try:
            os.replace(path, path.with_name(f"{path.stem}.unreadable-{time.time_ns() // 1000000}"))
            self._damaged.discard(path.name)
        except FileNotFoundError:
            self._damaged.discard(path.name)
        except OSError:
            self._damaged.add(path.name)        # held just now: tried again before anything is written there
            log.exception("a damaged file could not be set aside", extra={"file": path.name})

    def _clear_the_way(self, name: str) -> None:
        """Raises rather than write over a damaged file that could not be set aside yet."""
        if name in self._damaged:
            self._aside(self.folder / name)
            if name in self._damaged:
                raise Busy(f"{name} is held by another program")

    def set_aside(self, row: dict) -> None:
        self._aside(self.folder / row["file"])
        self._written.pop(row["file"], None)

    def step_aside(self, row: dict) -> dict:
        """Another PDF is at this book's path now: the work kept for the old one moves to a file name
        of its own (by what the PDF holds, not where it is) and goes on waiting. Returns its row."""
        name = hashlib.sha256(("fp " + str(row.get("fp"))).encode("utf-8")).hexdigest()[:20] + ".json"
        try:
            os.replace(self.folder / row["file"], self.folder / name)
        except OSError:
            self.set_aside(row)
            raise
        self._written.pop(row["file"], None)
        return {**row, "file": name}

    # ------------------------------------------------------------ writing
    def write(self, books: list[tuple[dict, dict[str, str] | None]], front: str = "") -> None:
        """Keep these books, in this order: (row, {"entry"/"report"/"engine": JSON text}), or
        (row, None) = what is on disk for it stays as it is. Raises when the disk refuses."""
        self.folder.mkdir(parents=True, exist_ok=True)
        if self.busy:                           # not read at the start: its books must not be forgotten now
            try:
                self.missed = _rows_of(_read(self.folder / "list.json"))[0]
            except FileNotFoundError:
                pass
            except Busy:
                raise
            except Exception:  # noqa: BLE001
                log.exception("list of open books not read")
                self._aside(self.folder / "list.json")
            self.busy = False
            for name in {r["file"] for r in self.missed} & {r["file"] for r, t in books if t is not None}:
                self._aside(self.folder / name)     # opened afresh meanwhile: the older work stays as a copy
        if self.missed:
            here = {r["file"] for r, _ in books}
            self.missed = [r for r in self.missed if r["file"] not in here]
            books = [*books, *((r, None) for r in self.missed)]
        rows = []
        for row, texts in books:
            rows.append(row)
            if texts is None:
                continue
            text = '{"v":%d,%s}' % (VERSION, ",".join(f'"{k}":{t}' for k, t in texts.items()))
            mark = hashlib.sha256(text.encode("utf-8")).hexdigest()
            if self._written.get(row["file"]) != mark:
                self._clear_the_way(row["file"])
                _write(self.folder / row["file"], text)
                self._written[row["file"]] = mark
        listing = json.dumps({"v": VERSION, "front": front, "books": rows}, indent=1)
        if self._written.get("list.json") != listing:
            self._clear_the_way("list.json")
            _write(self.folder / "list.json", listing)
            self._written["list.json"] = listing
        old = {r["file"] for r in self.rows} - {r["file"] for r in rows}
        self.rows, self.front = rows, front
        for name in old:                        # a book he removed from the list: only files we listed ourselves
            self._written.pop(name, None)
            try:
                (self.folder / name).unlink(missing_ok=True)
            except OSError:
                log.warning("kept book not removed", extra={"file": name})
