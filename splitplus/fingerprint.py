"""File identity helpers shared by the engine, the export and the bench.

fingerprint() is the quick identity a BookPlan carries: the file size plus the
SHA-256 of the first 4 MB (the same recipe as bench\\bench.py). It is cheap
on a 600-page scan and changes if the file is replaced or edited.
sha256_file() hashes a whole file, for the export manifest.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

FINGERPRINT_BYTES = 4 * 1024 * 1024
_CHUNK = 1024 * 1024


def fingerprint(path: Path | str) -> str:
    """'<size>:<first 16 hex of sha256 of the first 4 MB>'."""
    path = Path(path)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read(FINGERPRINT_BYTES))
    return f"{path.stat().st_size}:{h.hexdigest()[:16]}"


def sha256_file(path: Path | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()
