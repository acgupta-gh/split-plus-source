"""The ONE place the version and the app's folders are defined.

Lesson from 1.5.3: the version drifted across README, installer script and
CHANGELOG. Everything (installer, updater, About box, CHANGELOG test) reads
VERSION from here.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

APP_NAME = "Split+"
PUBLISHER = "AC GUPTA"
VERSION = "2.13.0"
# Split+ uses PyMuPDF (AGPL-3.0), so Split+ itself is AGPL-3.0 and its source is public
# (a clean copy per version, made by tools/source_release.py). The About box and
# THIRD-PARTY-LICENCES.txt show this link; the installer copies LICENSE.txt beside the exe.
LICENCE_NAME = "GNU Affero General Public License 3.0"
SOURCE_URL = "https://github.com/acgupta-gh/split-plus-source"
# Help > Report a problem (his pick, 10 Dec 2026): the releases repo's Issues page, the house
# contact in PUBLISHING.md. Public: the app copies the details for the reporter to read and paste.
ISSUES_URL = "https://github.com/acgupta-gh/split-plus-releases/issues/new"


def data_dir() -> Path:
    """%LOCALAPPDATA%\\SplitPlus (same place 1.5.3 used; it was removed)."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    p = Path(base) / "SplitPlus"
    p.mkdir(parents=True, exist_ok=True)
    return p


def logs_dir() -> Path:
    p = data_dir() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def cache_dir() -> Path:
    p = data_dir() / "cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def work_dir() -> Path:
    """Scratch space for one job; callers clean up what they make."""
    p = Path(tempfile.gettempdir()) / "SplitPlus"
    p.mkdir(parents=True, exist_ok=True)
    return p
