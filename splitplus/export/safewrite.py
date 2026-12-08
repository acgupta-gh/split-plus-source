"""Write-to-temp-then-rename (lesson 6: 1.5.3 wrote straight to the final name).

A file is written under a temporary name in the SAME folder, flushed to disk,
and only then renamed to its final name, so a crash, a full disk or a cancel
never leaves a half-written file under a real name. An existing file is never
replaced unless the caller asked for overwrite; otherwise the new file gets
" (2)", " (3)"...
"""
from __future__ import annotations

import hashlib
import itertools
import os
import uuid
from pathlib import Path
from typing import BinaryIO

TEMP_PREFIX = "~splitplus-"
TEMP_SUFFIX = ".tmp"


def temp_path_in(folder: Path) -> Path:
    return folder / f"{TEMP_PREFIX}{uuid.uuid4().hex[:12]}{TEMP_SUFFIX}"


def flush_and_hash(f: BinaryIO) -> tuple[int, str]:
    """Force an open file's bytes to disk; return (size, sha256).

    Works on the handle that wrote the file: reopening a just-written PDF
    costs about a second each time while the virus scanner looks at it.
    """
    f.flush()
    os.fsync(f.fileno())
    f.seek(0)
    h = hashlib.sha256()
    size = 0
    while chunk := f.read(1024 * 1024):
        h.update(chunk)
        size += len(chunk)
    return size, h.hexdigest()


def _same(a: Path, b: Path) -> bool:
    """The same file on disk, however it is spelt (junctions, links, 8.3 short
    names, different case): compared by file identity when both exist."""
    try:
        if os.path.exists(a) and os.path.exists(b):
            return os.path.samefile(a, b)
    except OSError:
        pass
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def finalize(tmp: Path, final: Path, overwrite: bool = False, protect: tuple[Path, ...] = ()) -> Path:
    """Rename tmp to final (or 'final (2)', ...). Returns the name used.

    A protected path (the source PDF, or a file this same run already wrote)
    is never replaced, even with overwrite.
    """
    if overwrite and not any(_same(final, p) for p in protect) and not final.is_dir():
        os.replace(tmp, final)
        return final
    for n in itertools.count(1):
        cand = final if n == 1 else final.with_name(f"{final.stem} ({n}){final.suffix}")
        if any(_same(cand, p) for p in protect) or os.path.lexists(cand):
            continue
        try:
            # On Windows os.rename refuses to replace an existing file, so a
            # file that appeared since the check above is still never lost.
            os.rename(tmp, cand)
        except FileExistsError:
            continue
        return cand
    raise AssertionError("unreachable")


def remove_quietly(path: Path) -> None:
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError:
        pass


def atomic_write_bytes(final: Path, data: bytes, overwrite: bool = False,
                       protect: tuple[Path, ...] = ()) -> Path:
    tmp = temp_path_in(final.parent)
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        return finalize(tmp, final, overwrite, protect)
    finally:
        if tmp.exists():
            remove_quietly(tmp)
