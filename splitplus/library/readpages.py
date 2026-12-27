"""What the part search read on a book's pages, kept for the next time (27 Dec 2026).

Reading the pages is all but a second of a part search (up to 4 minutes on a book of 638 pages).
Until now a book taken out of the list and added again was read from nothing. Its pages are now
kept in the cache folder, one file per book, and read back.

What is kept must be what a fresh reading would give. So a file counts only for the very same PDF
(all of its bytes, not only its size and first 4 MB), the same version of Split+ and the same
Windows OCR language; anything odd about it means nothing is kept and the pages are read. Nothing
here is ever said on the screen or stops a search: this only saves time.

"Find chapters again" (F5) goes round it: what was kept is thrown away and the pages are read afresh.

No Qt. fill() and keep() read and write files: background threads only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
from dataclasses import dataclass, fields
from pathlib import Path

from .. import appinfo, ocr
from ..fingerprint import sha256_file
from ..log import get_logger
from ..subsections.pagelines import Line, PageLines

log = get_logger(__name__)

MAX_BOOKS = 40                      # the books used last are kept, up to this many ...
MAX_BYTES = 150 * 1024 * 1024       # ... and up to this much altogether
FORM = 1                            # how the file is written
LINE = [f.name for f in fields(Line)]
PAGE = [f.name for f in fields(PageLines) if f.name != "lines"]
OWN = re.compile(r"[0-9a-f]{64}\.pages")            # the only files the clean-up looks at ...
OWN_TMP = re.compile(r"~pages-.*\.tmp")             # ... with those a stopped Split+ left half-written
TMP_AGE = 3600.0


@dataclass(frozen=True)
class Mark:
    """The PDF whose pages these are, as it was when they were first asked for."""
    path: str
    size: int
    changed: int
    key: str


class ReadPages(dict):
    """(page, turn) -> PageLines: what was read of one book since it was added."""

    def __init__(self, *a):
        super().__init__(*a)
        self.fresh = False                  # F5: nothing kept before counts
        self.mark: Mark | None = None       # None: not looked for in the cache yet
        self.on_disk: set = set()           # what the cache holds of them

    def __reduce__(self):                   # a helper process gets the pages only
        return dict, (dict(self),)


def _stat(path: str) -> tuple[int, int]:
    st = os.stat(path)
    return st.st_size, st.st_mtime_ns


def _language() -> str:
    try:
        return ocr.engine_language()
    except ocr.OcrUnavailable:
        return "none"


def key_of(path: str) -> str:
    """Everything a reading depends on besides the page and its turn: the whole file, the
    program that reads it, and the language Windows reads pictures in."""
    parts = (sha256_file(path), appinfo.VERSION, _language())
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


# ------------------------------------------------------------ one file

def pack(key: str, pages: dict[tuple[int, int], PageLines]) -> bytes:
    """A first line saying what this is, then one line per page. Page by page, so the window's
    thread gets its turn in between."""
    rows = []
    for (_, turn), pl in sorted(pages.items()):
        row = [turn, [getattr(pl, f) for f in PAGE], [[getattr(ln, f) for f in LINE] for ln in pl.lines]]
        rows.append(json.dumps(row, ensure_ascii=False, separators=(",", ":"), default=lambda o: o.item()))
    body = "".join(r + "\n" for r in rows).encode("utf-8", "surrogatepass")
    head = {"splitplus": "pages", "form": FORM, "key": key, "page": PAGE, "line": LINE,
            "sha256": hashlib.sha256(body).hexdigest()}
    return json.dumps(head).encode("utf-8") + b"\n" + body


def unpack(key: str, data: bytes) -> dict[tuple[int, int], PageLines]:
    """Raises (ValueError, KeyError, TypeError...) when it is not whole or not what is asked for."""
    first, _, body = data.partition(b"\n")
    head = json.loads(first)
    if (head["splitplus"], head["form"], head["key"], head["page"], head["line"]) != ("pages", FORM, key, PAGE, LINE):
        raise ValueError("kept for something else")
    if hashlib.sha256(body).hexdigest() != head["sha256"]:
        raise ValueError("damaged")
    out = {}
    for row in body.split(b"\n")[:-1]:
        turn, page, lines = json.loads(row.decode("utf-8", "surrogatepass"))
        pl = PageLines(**dict(zip(PAGE, page)), lines=[Line(*ln) for ln in lines])
        out[pl.page, turn] = pl
    return out


# ------------------------------------------------------------ the folder

class KeptPages:
    def __init__(self, folder: Path | str):
        self.folder = Path(folder)          # made when there is something to write

    def _file(self, key: str) -> Path:
        return self.folder / f"{key}.pages"

    def fill(self, known: ReadPages, path: str) -> None:
        """Before a book's first search: the pages kept of it, into `known`. After F5 what was
        kept is thrown away instead."""
        if known.mark is not None:
            return
        try:
            t0 = time.perf_counter()
            size, changed = _stat(path)
            mark = Mark(path, size, changed, key_of(path))
            file = self._file(mark.key)
            known.mark = mark
            if known.fresh:
                file.unlink(missing_ok=True)
                return
            if not file.exists():
                return
            got = unpack(mark.key, file.read_bytes())
            for at, pl in got.items():
                known.setdefault(at, pl)
            known.on_disk = set(got)
            log.info("pages read before", extra={"book": path, "pages": len(got),
                                                 "seconds": round(time.perf_counter() - t0, 2)})
            os.utime(file)                  # used now: the clean-up takes the longest unused first
        except Exception as ex:  # noqa: BLE001  not there, held, damaged: the pages are read
            log.info("kept pages not used", extra={"book": path, "why": f"{type(ex).__name__}: {ex}"})

    def keep(self, known: ReadPages, leave: set[int] = frozenset()) -> None:
        """After a search: what is known of the book now, for next time. `leave`: pages with a
        rescan of his in their place."""
        mark = known.mark
        if mark is None:
            return
        pages = {at: pl for at, pl in list(known.items()) if at[0] not in leave}
        if not pages or set(pages) == known.on_disk:
            return
        tmp = ""
        try:
            data = pack(mark.key, pages)
            # another PDF saved in its place meanwhile: some of these pages may be the new one's
            if _stat(mark.path) != (mark.size, mark.changed):
                log.info("pages not kept: the PDF changed", extra={"book": mark.path})
                return
            self.folder.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix="~pages-", suffix=".tmp", dir=self.folder)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, self._file(mark.key))
            tmp, known.on_disk = "", set(pages)
        except Exception as ex:  # noqa: BLE001  a full disk, a held file: next time they are read again
            log.info("pages not kept", extra={"book": mark.path, "why": f"{type(ex).__name__}: {ex}"})
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        self.tidy()

    def tidy(self) -> None:
        """The books used longest ago go when there are too many. Only files of this cache."""
        try:
            own, half = [], []
            for f in os.scandir(self.folder):
                if OWN.fullmatch(f.name):
                    own.append((f.stat().st_mtime, f.stat().st_size, f.path))
                elif OWN_TMP.fullmatch(f.name) and f.stat().st_mtime < time.time() - TMP_AGE:
                    half.append(f.path)
        except OSError:
            return
        total, gone = 0, half
        for i, (_, size, path) in enumerate(sorted(own, reverse=True)):
            total += size
            if i >= MAX_BOOKS or total > MAX_BYTES:
                gone.append(path)
        for path in gone:
            try:
                os.unlink(path)
            except OSError:
                pass                        # held: the next time
