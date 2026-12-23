"""The split history: %LOCALAPPDATA%\\SplitPlus\\library.json.

One entry per finished split: fingerprint, content signature, source path,
output folder, date, number of files, app version. Writes go to a temp file
in the same folder and are then renamed over the old one (the previous good
copy is kept as library.json.bak). A damaged file is never fatal: it is kept
aside as library.json.corrupt-<time>, the .bak is used if it is good,
otherwise the history starts empty; either way it is logged. A file another
program holds is not damaged (held.py): it is left alone, a split recorded
meanwhile is kept beside it, and the history is read as soon as it can be.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .. import appinfo
from ..log import get_logger
from . import held
from .identity import Signature, identify, same_content

log = get_logger(__name__)

FILE_NAME = "library.json"
SCHEMA = 1
MAX_ENTRIES = 5000


@dataclass
class SplitRecord:
    fingerprint: str
    source_path: str
    output_folder: str
    date: str                       # ISO local time, "2026-12-03T14:05:00"
    files: int
    app_version: str = appinfo.VERSION
    signature: dict | None = None   # Signature.to_dict()

    @property
    def when(self) -> datetime:
        try:
            return datetime.fromisoformat(self.date)
        except ValueError:
            return datetime.min

    @property
    def date_words(self) -> str:
        """'3 Dec 2026'."""
        d = self.when
        return f"{d.day} {d:%b %Y}" if d != datetime.min else "an earlier date"

    def sig(self) -> Signature | None:
        return Signature.from_dict(self.signature)


@dataclass
class Library:
    path: Path
    records: list[SplitRecord] = field(default_factory=list)
    busy: bool = False      # held by another program when it was opened: records lacks what it holds
    _waiting: list[Path] = field(default_factory=list, repr=False)     # kept beside it meanwhile (held.py)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    # ------------------------------------------------------------ load / save

    @classmethod
    def open(cls, path: str | Path | None = None) -> "Library":
        lib = cls(Path(path) if path else appinfo.data_dir() / FILE_NAME)
        try:
            old = lib._load()
        except held.Busy as e:
            lib.busy, old = True, []
            log.warning("library file held by another program; not read yet",
                        extra={"path": str(lib.path), "error": repr(e)})
        lib.records = lib._with_waiting(old)
        return lib

    @staticmethod
    def _key(r: SplitRecord) -> tuple:
        return (r.fingerprint, r.date, r.output_folder, r.source_path)

    def _with_waiting(self, records: list[SplitRecord]) -> list[SplitRecord]:
        """... and the splits kept beside the file while it was held."""
        for p in held.waiting(self.path):
            try:
                got = self._read(p)
            except Exception as e:  # noqa: BLE001  left where it is
                log.warning("a split kept beside the library was not read", extra={"path": str(p), "error": repr(e)})
                continue
            self._waiting.append(p)
            known = {self._key(r) for r in records}
            records = records + [r for r in got if self._key(r) not in known]
        return records

    def catch_up(self) -> bool:
        """Held when it was opened: read it now, if it can be read at once. True = it came back."""
        if not self.busy or not self._lock.acquire(blocking=False):
            return False
        try:
            self._catch_up(0)
            return True
        except held.Busy:
            return False
        finally:
            self._lock.release()

    def _catch_up(self, tries: int | None = None) -> None:
        old = self._load(tries)
        known = {self._key(r) for r in old}
        self.records = old + [r for r in self.records if self._key(r) not in known]
        self.busy = False
        log.info("library file read after it was held", extra={"records": len(self.records)})

    def _read(self, p: Path, tries: int | None = None) -> list[SplitRecord]:
        data = json.loads(held.read_text(p, tries))
        if not isinstance(data, dict) or not isinstance(data.get("splits"), list):
            raise ValueError("not a Split+ library file")
        out = []
        for d in data["splits"]:
            out.append(SplitRecord(
                fingerprint=str(d["fingerprint"]), source_path=str(d.get("source_path", "")),
                output_folder=str(d.get("output_folder", "")), date=str(d.get("date", "")),
                files=int(d.get("files", 0)), app_version=str(d.get("app_version", "")),
                signature=d.get("signature") if isinstance(d.get("signature"), dict) else None))
        return out

    def _load(self, tries: int | None = None) -> list[SplitRecord]:
        """The file's entries. Raises held.Busy when another program holds it."""
        if not self.path.exists():
            return []
        try:
            return self._read(self.path, tries)
        except held.Busy:
            raise
        except Exception as e:
            stamp = time.strftime("%Y%m%d-%H%M%S")
            kept = self.path.with_name(f"{self.path.name}.corrupt-{stamp}")
            try:
                os.replace(self.path, kept)
            except OSError:
                kept = None
            bak = self.path.with_name(self.path.name + ".bak")
            records: list[SplitRecord] = []
            used_bak = False
            if bak.exists():
                try:
                    records, used_bak = self._read(bak), True
                except Exception:
                    records = []
            log.warning("library file was damaged; kept aside and started %s"
                        % ("from the backup" if used_bak else "fresh"),
                        extra={"path": str(self.path), "kept_as": str(kept) if kept else "",
                               "error": repr(e), "records_recovered": len(records)})
            return records

    def save(self) -> None:
        with self._lock:
            self._save_locked()

    def _save_locked(self) -> None:
        if self.busy:                  # never written from what was not read: raises while it is held
            self._catch_up()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"schema": SCHEMA, "app_version": appinfo.VERSION,
                "splits": [asdict(r) for r in self.records[-MAX_ENTRIES:]]}
        tmp = self.path.with_name(f"~{self.path.name}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
                f.flush()
                os.fsync(f.fileno())
            if self.path.exists():
                try:
                    bak = self.path.with_name(self.path.name + ".bak")
                    self._read(self.path)          # only a GOOD file becomes the backup
                    _replace(self.path, bak, copy=True)
                except Exception:
                    pass
            _replace(tmp, self.path)
            self._waiting = held.done_waiting(self._waiting)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass

    # ------------------------------------------------------------ record / find

    def record_split(self, source_pdf: str | Path, output_folder: str | Path, files: int,
                     fingerprint: str = "", signature: Signature | None = None,
                     identify_from: str | Path | None = None) -> SplitRecord:
        """Call after a split finishes. Missing fingerprint / signature are
        worked out from the source (it was just read, so it is local), or from
        `identify_from` when the recorded source is not the file that was read
        (a book joined from parts: recorded beside its parts, read from Split+'s
        working copy)."""
        if not fingerprint or signature is None:
            ident = identify(identify_from or source_pdf)
            fingerprint = fingerprint or ident.fingerprint
            if signature is None:
                signature = ident.signature()
        rec = SplitRecord(
            fingerprint=fingerprint, source_path=str(source_pdf), output_folder=str(output_folder),
            date=datetime.now().replace(microsecond=0).isoformat(), files=int(files),
            signature=signature.to_dict() if signature else None)
        with self._lock:
            self.records.append(rec)
            try:
                self._save_locked()
            except OSError as e:       # held by another program: beside it, so that closing loses nothing
                self._waiting.append(held.put_waiting(self.path, {"schema": SCHEMA, "splits": [asdict(rec)]}))
                log.warning("library file held by another program; the split is kept beside it",
                            extra={"path": str(self.path), "error": repr(e)})
        log.info("split recorded", extra={"source": str(source_pdf), "files": files})
        return rec

    def forget(self, record: SplitRecord) -> bool:
        """Take one split off the list (his "Remove from history"). Only the
        list entry goes: the chapter files and the book are never touched. A
        book whose every entry is gone is no longer recognised as split."""
        with self._lock:
            for i, r in enumerate(self.records):
                if r is record or r == record:
                    del self.records[i]
                    try:
                        self._save_locked()
                    except Exception:
                        self.records.insert(i, r)   # not saved: keep the list as it is on disk
                        raise
                    log.info("split forgotten", extra={"source": r.source_path, "date": r.date})
                    return True
        return False

    def find_fingerprint(self, fingerprint: str) -> SplitRecord | None:
        """The latest split of a file with this fingerprint."""
        return next(iter(self.all_fingerprint(fingerprint)), None)

    def all_fingerprint(self, fingerprint: str) -> list[SplitRecord]:
        """Every split of a file with this fingerprint, the latest first."""
        return sorted((r for r in self.records if r.fingerprint == fingerprint), key=lambda r: r.date, reverse=True)

    def find_similar(self, signature: Signature | None) -> SplitRecord | None:
        return next(iter(self.all_similar(signature)), None)

    def all_similar(self, signature: Signature | None) -> list[SplitRecord]:
        if signature is None:
            return []
        return sorted((r for r in self.records if same_content(signature, r.sig())), key=lambda r: r.date, reverse=True)

    def page_counts(self) -> set[int]:
        out = set()
        for r in self.records:
            if r.signature and isinstance(r.signature.get("pages"), int):
                out.add(r.signature["pages"])
        return out


def _replace(src: Path, dst: Path, copy: bool = False) -> None:
    """os.replace with a few retries (a virus scanner can hold the file)."""
    import shutil
    for attempt in range(5):
        try:
            if copy:
                shutil.copyfile(src, dst)
            else:
                os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.1 * (attempt + 1))


_default: Library | None = None
_default_lock = threading.Lock()


def default_library() -> Library:
    global _default
    with _default_lock:
        if _default is None:
            _default = Library.open()
        return _default
