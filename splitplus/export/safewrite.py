"""Write-to-temp-then-rename (lesson 6: 1.5.3 wrote straight to the final name).

A file is written under a temporary name in the SAME folder, flushed to disk,
and only then renamed to its final name, so a crash, a full disk or a cancel
never leaves a half-written file under a real name. An existing file is never
replaced unless the caller asked for overwrite; otherwise the new file gets
" (2)", " (3)"...

A crash (or the power going) can leave the temporary file itself behind: its name says which
process was writing it, and the next export into that folder takes it away (sweep).
"""
from __future__ import annotations

import hashlib
import itertools
import os
import re
import time
import uuid
from pathlib import Path
from typing import BinaryIO

TEMP_PREFIX = "~splitplus-"
TEMP_SUFFIX = ".tmp"
_TEMP = re.compile(re.escape(TEMP_PREFIX) + r"(?:([0-9a-f]{1,8})-)?[0-9a-f]{12}" + re.escape(TEMP_SUFFIX))
UNNUMBERED_AGE = 3600.0          # 2.16 and before did not say who was writing: an hour without a change
RENAME_TRIES = 20                # a file held for a moment (a virus scan, OneDrive): tried again, 0.1 s apart
ANY_AGE = 86400.0                # a process number is used again by Windows: a day old is nobody's


def temp_path_in(folder: Path) -> Path:
    return folder / f"{TEMP_PREFIX}{os.getpid():x}-{uuid.uuid4().hex[:12]}{TEMP_SUFFIX}"


def _running(pid: int) -> bool:
    """Is there a process with this number? True when that cannot be told."""
    if pid == os.getpid():
        return True
    try:
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = ctypes.c_void_p
        k.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
        k.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
        k.CloseHandle.argtypes = (ctypes.c_void_p,)
        h = k.OpenProcess(0x00100000, 0, pid)                 # SYNCHRONIZE
        if not h:
            return ctypes.get_last_error() != 87              # ERROR_INVALID_PARAMETER: no such process
        try:
            return k.WaitForSingleObject(h, 0) != 0           # 0 = it has ended
        finally:
            k.CloseHandle(h)
    except Exception:  # noqa: BLE001  cannot tell: leave the file
        return True


def sweep(folder: Path) -> int:
    """Take away the unfinished files a crashed export left in this folder (not in the folders
    inside it): only names temp_path_in gives, and only when nobody is writing them. Never fails."""
    gone = 0
    try:
        for p in list(folder.iterdir()):
            m = _TEMP.fullmatch(p.name)
            if m is None or not p.is_file():
                continue
            age = time.time() - p.stat().st_mtime
            if age < ANY_AGE and (age < UNNUMBERED_AGE if m[1] is None else _running(int(m[1], 16))):
                continue
            remove_quietly(p)
            gone += not p.exists()
    except OSError:                  # no such folder, or not to be read: nothing to take away
        pass
    return gone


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


def _patiently(do, tmp: Path, final: Path) -> None:
    """os.rename / os.replace, tried again for about two seconds while another program holds one of
    the two (audit 2.16: one short lock on one file stopped the whole export). A name that is
    taken is no lock: said at once."""
    for left in range(RENAME_TRIES, -1, -1):
        try:
            do(tmp, final)
            return
        except FileExistsError:
            raise
        except PermissionError:
            if not left:
                raise
            time.sleep(0.1)


def finalize(tmp: Path, final: Path, overwrite: bool = False, protect: tuple[Path, ...] = ()) -> Path:
    """Rename tmp to final (or 'final (2)', ...). Returns the name used.

    A protected path (the source PDF, or a file this same run already wrote)
    is never replaced, even with overwrite.
    """
    if overwrite and not any(_same(final, p) for p in protect) and not final.is_dir():
        _patiently(os.replace, tmp, final)
        return final
    for n in itertools.count(1):
        cand = final if n == 1 else final.with_name(f"{final.stem} ({n}){final.suffix}")
        if any(_same(cand, p) for p in protect) or os.path.lexists(cand):
            continue
        try:
            # On Windows os.rename refuses to replace an existing file, so a
            # file that appeared since the check above is still never lost.
            _patiently(os.rename, tmp, cand)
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
