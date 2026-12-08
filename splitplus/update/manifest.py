"""Version numbers and the latest.json manifest, shared by the app and tools\\release.py.

One file, one shape, so the feed the release tool writes is exactly the feed
the app reads.

latest.json:
    {
      "app": "Split+",
      "version": "2.0.1",
      "url": "SplitPlus_Setup_2.0.1.exe",   # absolute https URL, or relative to the feed
      "sha256": "<64 lowercase hex>",
      "size": 123456789,                     # bytes, exact
      "notes": "What changed, in his words"
    }

Versions are compared as NUMBERS (2.0.10 is newer than 2.0.9), never as text
or by file date. Pre-releases sort before their release:
2.0.0.dev0 < 2.0.0a1 < 2.0.0b1 < 2.0.0rc1 < 2.0.0.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_VER_RE = re.compile(r"^[vV]?(\d+)\.(\d+)\.(\d+)(?:\.?(dev|a|b|rc)(\d+))?$")
_STAGE_RANK = {"dev": 0, "a": 1, "b": 2, "rc": 3, None: 4}
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")

# An installer bigger than this is not ours; refuse rather than fill his disk.
MAX_INSTALLER_BYTES = 1_500_000_000


class BadManifest(ValueError):
    """The feed's latest.json is missing a field or has a wrong one."""


def parse_version(text: str) -> tuple[int, int, int, int, int]:
    """'2.0.10' -> (2, 0, 10, 4, 0). Raises ValueError for anything else."""
    m = _VER_RE.match(str(text).strip())
    if not m:
        raise ValueError(f"not a version number: {text!r}")
    major, minor, patch, stage, n = m.groups()
    return int(major), int(minor), int(patch), _STAGE_RANK[stage], int(n or 0)


def is_version(text: str) -> bool:
    try:
        parse_version(text)
        return True
    except ValueError:
        return False


def is_newer(candidate: str, current: str) -> bool:
    return parse_version(candidate) > parse_version(current)


def release_part(version: str) -> str:
    """'2.0.0.dev0' -> '2.0.0' (the release a dev version is heading for)."""
    a, b, c, _, _ = parse_version(version)
    return f"{a}.{b}.{c}"


def is_prerelease(version: str) -> bool:
    return parse_version(version)[3] != _STAGE_RANK[None]


@dataclass(frozen=True)
class Manifest:
    version: str
    url: str
    sha256: str
    size: int
    notes: str = ""
    app: str = "Split+"

    def to_dict(self) -> dict:
        return {"app": self.app, "version": self.version, "url": self.url,
                "sha256": self.sha256, "size": self.size, "notes": self.notes}


def parse_manifest(data: object) -> Manifest:
    """Strict: every field the updater relies on must be present and well formed."""
    if not isinstance(data, dict):
        raise BadManifest("latest.json is not an object")
    version = str(data.get("version", "")).strip()
    if not is_version(version):
        raise BadManifest(f"bad or missing version: {version!r}")
    url = str(data.get("url", "")).strip()
    if not url:
        raise BadManifest("missing url")
    sha = str(data.get("sha256", "")).strip().lower()
    if not _SHA_RE.fullmatch(sha):
        raise BadManifest("sha256 must be 64 hex characters")
    size = data.get("size")
    if isinstance(size, bool) or not isinstance(size, int) or not 0 < size <= MAX_INSTALLER_BYTES:
        raise BadManifest(f"bad or missing size: {size!r}")
    notes = str(data.get("notes", "") or "")
    app = str(data.get("app", "Split+") or "Split+")
    return Manifest(version=version, url=url, sha256=sha, size=size, notes=notes, app=app)
