"""Split+'s own small files when another program (a virus scan, a backup) holds one of them.

Held is not damaged (review of 2.14, point 19): such a file is tried again for a moment and
then reported as Busy. It is never set aside and never written over from what was not read.
What has to be kept meanwhile goes to a file of its own beside it, '<name>.waiting-<time>',
which is read together with the real one and taken away once the real one holds it."""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

TRIES = 10              # times a held file is tried again, 0.1 s apart
WAITING = ".waiting-"


class Busy(OSError):
    """The file is there but another program holds it just now: not damaged, never written over."""


def read_text(path: Path, tries: int | None = None) -> str:
    """The file's text. Raises FileNotFoundError, Busy, or UnicodeDecodeError (damaged)."""
    for left in range(TRIES if tries is None else tries, -1, -1):
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise
        except OSError as ex:
            if not left:
                raise Busy(str(ex)) from ex
            time.sleep(0.1)
    raise AssertionError


def waiting(path: Path) -> list[Path]:
    """What was kept beside `path` while it was held, the oldest first."""
    return sorted(path.parent.glob(f"{path.name}{WAITING}*"))


def put_waiting(path: Path, data: Any) -> Path:
    """Keep `data` beside a held file. Raises OSError when it cannot be written either."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="~", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        final = path.with_name(f"{path.name}{WAITING}{time.time_ns()}")
        os.rename(tmp, final)
        return final
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def done_waiting(files: list[Path]) -> list[Path]:
    """The real file holds what these held: they go. Returns the ones that could not go yet."""
    left = []
    for p in files:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            left.append(p)
    return left
