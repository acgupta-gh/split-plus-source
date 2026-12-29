"""No test may read or write his real %LOCALAPPDATA%\\SplitPlus.

On 29 Dec 2026 five full test runs left five records of a made-up book in his real corrections
folder: a test built a Backend and exported without saying where the records go. tests/conftest.py
now gives every test process a throwaway data folder before anything of Split+ is loaded.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from splitplus import appinfo
from splitplus.library import corrections

HIS = Path.home() / "AppData" / "Local"


def _is_his(p: Path) -> bool:
    return p.resolve().parent == HIS.resolve()


def test_the_data_folder_of_a_test_is_a_throwaway_one():
    assert appinfo.data_dir().name == "SplitPlus"
    assert not _is_his(appinfo.data_dir())


def test_a_record_saved_without_naming_a_folder_does_not_reach_his():
    where = corrections.folder(None)
    assert where.parent == appinfo.data_dir()
    assert not _is_his(where.parent)


def test_a_program_a_test_starts_gets_the_throwaway_folder_too():
    out = subprocess.run([sys.executable, "-c", "from splitplus import appinfo; print(appinfo.data_dir())"],
                         capture_output=True, text=True, timeout=60, cwd=Path(__file__).resolve().parents[1])
    assert out.returncode == 0, out.stderr
    assert Path(out.stdout.strip()) == appinfo.data_dir()
    assert not _is_his(Path(out.stdout.strip()))
