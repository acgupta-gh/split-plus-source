"""Where the update feed is.

Lesson 2 from 1.5.3: no update source was configured on his PC, so its updater
never found anything. 2.0 has a working default from day one.

The default follows QBank+'s house pattern: a SEPARATE PUBLIC repo that holds
installers and latest.json only (his source stays private), read as a plain
file from raw.githubusercontent.com (no API rate limit, no token in the app).
That repo does not exist yet; until it does, a check quietly says
"no update information", never an error.

Override order (first one set wins):
  1. environment variable SPLITPLUS_UPDATE_URL (for testing a local feed)
  2. key "update_feed_url" in %LOCALAPPDATA%\\SplitPlus\\settings.json
  3. DEFAULT_FEED_URL

A feed may be an https URL to latest.json (or to its folder), plain http only
on this PC (127.0.0.1 / localhost, for tests), or a local folder / .json path.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .. import appinfo

DEFAULT_FEED_URL = "https://raw.githubusercontent.com/acgupta-gh/split-plus-releases/main/latest.json"
CONFIG_KEY = "update_feed_url"
ENV_VAR = "SPLITPLUS_UPDATE_URL"


def settings_path() -> Path:
    return appinfo.data_dir() / "settings.json"


def feed_url(settings_file: Path | None = None) -> str:
    env = os.environ.get(ENV_VAR, "").strip()
    if env:
        return env
    path = settings_file if settings_file is not None else settings_path()
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        val = str(data.get(CONFIG_KEY, "") or "").strip() if isinstance(data, dict) else ""
        if val:
            return val
    except (OSError, ValueError):
        pass  # missing or unreadable settings: use the default, never fail
    return DEFAULT_FEED_URL
