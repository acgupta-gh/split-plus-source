"""Join only, as a tool of its own: his own name and folder for a joined PDF, and
several sets joined in one run (every ``..._P1`` / ``..._P2`` set in a folder).

The joining itself is ``joinparts.join_parts`` (unchanged: same bytes for the same
files); this module only finds the sets, checks the names he types and runs the
sets one after another. His files are only READ. A joined PDF is written under a
temporary name and renamed into place (``joinparts.save_joined``), never over an
existing file, so Stop can never leave a half-made PDF under a real name: a set
that was stopped saves nothing, a set already saved stays as it is.
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from splitplus.export.options import PICKED_FOLDER
from splitplus.library import joinparts
from splitplus.log import get_logger

log = get_logger(__name__)

MANIFEST = "split_manifest.json"     # a folder Split+ wrote chapter files into
MAX_NAME = 150

_BAD_CHARS = set('<>:"/\\|?*')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}


# ---------------------------------------------------------------- names

def clean_name(name: str) -> tuple[str, str]:
    """(file name without .pdf, problem). The problem is plain words for him; "" = usable.
    A name is a NAME, never a path: Windows' forbidden characters, a trailing dot or space,
    and device names such as CON are refused rather than quietly changed."""
    s = (name or "").strip()
    if s.lower().endswith(".pdf"):
        s = s[:-4].rstrip()
    if not s:
        return "", "Type a name for the joined PDF."
    bad = sorted({c for c in s if c in _BAD_CHARS or ord(c) < 32})
    if bad:
        shown = " ".join("a line break" if ord(c) < 32 else c for c in bad)
        return "", f"A file name cannot hold {shown}."
    if s.endswith("."):
        return "", "A file name cannot end with a dot."
    if s.split(".")[0].strip().upper() in _RESERVED:
        return "", f"'{s}' is a name Windows keeps for itself. Choose another."
    if len(s) > MAX_NAME:
        return "", f"The name is too long ({len(s)} letters; at most {MAX_NAME})."
    return s, ""


# ---------------------------------------------------------------- finding sets

@dataclass
class FoundSet:
    paths: list[str]                 # in joining order
    name: str                        # suggested name of the joined PDF (no .pdf)
    folder: str                      # the folder the files are in
    exists: bool = False             # "<folder>\<name>.pdf" is there already: probably joined before


def _is_link(p: str) -> bool:
    try:
        return os.path.islink(p) or (hasattr(os.path, "isjunction") and os.path.isjunction(p))
    except OSError:
        return True


def _pdfs_in(folder: str) -> list[str]:
    out = []
    try:
        with os.scandir(folder) as it:
            for de in it:
                if de.name.lower().endswith(".pdf") and de.is_file(follow_symlinks=False):
                    out.append(de.path)
    except OSError:
        log.warning("folder not read", extra={"folder": folder})
    return out


def find_sets(folder, subfolders: bool = False,
              cancel: Callable[[], bool] | None = None) -> list[FoundSet]:
    """Every set of 2+ files named as parts of one another (``_P1``/``_P2``, ``Part 1``,
    ``Vol 1``; a bare ``_1``/``_2`` never) in the folder (and, if asked, the folders inside
    it). Only names are read. A folder Split+ wrote chapter files into (it holds
    ``split_manifest.json``) is skipped: those files are outputs, not sets to join."""
    root = str(folder)
    folders = [root]
    if subfolders:
        folders = []
        for cur, dirs, files in os.walk(root):
            if cancel is not None and cancel():
                return []
            dirs[:] = sorted(d for d in dirs if not _is_link(os.path.join(cur, d)))
            folders.append(cur)
    pdfs: list[str] = []
    for f in folders:
        if cancel is not None and cancel():
            return []
        if os.path.isfile(os.path.join(f, MANIFEST)) or os.path.basename(f).startswith(PICKED_FOLDER):
            continue
        pdfs.extend(_pdfs_in(f))
    sets = []
    for grp in joinparts.suggest_groups(pdfs):
        name = joinparts.joined_name(grp)
        where = str(Path(grp[0]).parent)
        sets.append(FoundSet(paths=grp, name=name, folder=where,
                             exists=(Path(where) / f"{name}.pdf").exists()))
    sets.sort(key=lambda s: (s.folder.casefold(), s.name.casefold()))
    return sets


# ---------------------------------------------------------------- joining sets

@dataclass
class SetJob:
    paths: list[str]
    name: str                        # checked with clean_name before the run
    dest: str                        # folder to save into


@dataclass
class SetResult:
    job: SetJob
    status: str = "waiting"          # waiting / saved / failed / stopped
    saved: str = ""                  # the file written (may end " (2).pdf": never overwritten)
    reason: str = ""                 # why it failed, plain words
    left_out: list[str] = field(default_factory=list)   # "File 2, page 1" for each repeat left out


def repeat_words(r) -> str:
    """A page scanned twice where two files meet, in words that do not assume a book."""
    return (f"File {r.part + 1}, page {r.page} is the same as file {r.part}, "
            f"page {r.prev_page} (scanned twice)")


def _remove_working(out: Path, base: Path, keep: Iterable[str]) -> None:
    """Remove the one working folder this set made, unless a book in the list uses it."""
    folder = out.parent
    if os.path.normcase(str(folder.parent.resolve())) != os.path.normcase(str(Path(base).resolve())):
        return                                    # never anything outside Split+'s working folder
    kept = {os.path.normcase(os.path.abspath(str(k))) for k in keep}
    if any(k == os.path.normcase(os.path.abspath(str(out))) or
           k.startswith(os.path.normcase(os.path.abspath(str(folder))) + os.sep) for k in kept):
        return
    shutil.rmtree(folder, ignore_errors=True)


def run_sets(jobs: list[SetJob], base, keep: Iterable[str] = (), drop_repeats: bool = True,
             progress: Callable[[int, float, str], None] | None = None,
             cancel: Callable[[], bool] | None = None,
             working: Callable[[str], None] | None = None) -> list[SetResult]:
    """Join each set and save it as <dest>\\<name>.pdf, one after another.

    One set failing does not stop the others. Stop (cancel) ends the run at the next step:
    the set being joined saves nothing (its working copy is removed), sets already saved
    stay, sets not started are listed as such. ``working`` is told the working copy being
    written ("" when none), so a clean-up elsewhere can keep it."""
    keep = list(keep)
    base = Path(base)
    results = [SetResult(job=j) for j in jobs]

    def stopped() -> bool:
        return cancel is not None and bool(cancel())

    for i, (job, res) in enumerate(zip(jobs, results)):
        if stopped():
            res.status = "stopped"
            continue

        def say(f: float, text: str, i=i) -> None:
            if progress is not None:
                progress(i, f, text)

        out = None
        try:
            name, problem = clean_name(job.name)
            if problem:
                raise joinparts.JoinError(problem)
            repeats = []
            if drop_repeats:
                say(0.0, "Checking where the files meet")
                repeats = joinparts.check_seams(job.paths, cancel=cancel)
            drop = [(r.part, r.page) for r in repeats]
            out = joinparts.cache_path_for(job.paths, drop, base=base)
            if working is not None:
                working(str(out))
            if out.is_file() and any(os.path.normcase(os.path.abspath(k)) ==
                                     os.path.normcase(os.path.abspath(str(out))) for k in keep):
                pass        # the same files are joined already for a book in the list: same bytes, reuse
            else:
                joinparts.join_parts(job.paths, out, drop=drop, cancel=cancel,
                                     progress=lambda f, t: say(0.1 + 0.8 * f, t))
            if stopped():
                raise joinparts.JoinError("Stopped")
            say(0.95, "Saving")
            res.saved = str(joinparts.save_joined(out, job.dest, name=name))
            res.status = "saved"
            res.left_out = [f"file {r.part + 1}, page {r.page}" for r in repeats]
        except Exception as ex:  # noqa: BLE001  one set failing must not stop the others
            if stopped():
                res.status = "stopped"
            else:
                res.status = "failed"
                res.reason = str(ex) if isinstance(ex, joinparts.JoinError) else f"it could not be joined: {ex}"
                if not isinstance(ex, joinparts.JoinError):
                    log.exception("set not joined", extra={"files": job.paths})
        finally:
            if out is not None:
                try:
                    _remove_working(out, base, keep)
                except Exception:  # noqa: BLE001  tidying must never stop anything
                    log.exception("working copy not removed")
            if working is not None:
                working("")
    log.info("sets joined", extra={"sets": len(jobs),
                                   "saved": sum(r.status == "saved" for r in results)})
    return results


def summary(results: list[SetResult]) -> str:
    """One plain summary for the whole run."""
    saved = [r for r in results if r.status == "saved"]
    failed = [r for r in results if r.status == "failed"]
    stopped = [r for r in results if r.status == "stopped"]
    lines = []
    head = f"{len(saved)} of {len(results)} joined PDF{'s' if len(results) != 1 else ''} saved."
    if stopped:
        head += " Stopped: the rest were not joined and nothing half-made was saved."
    lines.append(head)
    for r in saved:
        extra = f" (left out: {', '.join(r.left_out)}, scanned twice)" if r.left_out else ""
        wanted = f"{clean_name(r.job.name)[0]}.pdf"
        if Path(r.saved).name != wanted:
            extra += f" ('{wanted}' was there already, so a new name was used)"
        lines.append(f"Saved: {r.saved}{extra}")
    for r in failed:
        lines.append(f"Not joined: {clean_name(r.job.name)[0] or r.job.name}: {r.reason}")
    return "\n".join(lines)
