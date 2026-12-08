"""Structured error log: one JSON object per line in logs\\splitplus.log.

Usage:
    from splitplus.log import get_logger
    log = get_logger(__name__)
    log.info("export done", extra={"book": name, "sections": 12})

Each line carries time, level, where, message, any `extra` fields and, for
errors, the traceback. Rotates at 2 MB, keeps 5 files.
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import time
from pathlib import Path

from . import appinfo

_STD = set(vars(logging.makeLogRecord({})).keys()) | {"message", "asctime"}
_configured = False


class JsonLines(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        out = {
            "t": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r.created)),
            "level": r.levelname,
            "where": r.name,
            "msg": r.getMessage(),
        }
        out.update({k: v for k, v in vars(r).items() if k not in _STD})
        if r.exc_info:
            out["trace"] = self.formatException(r.exc_info)
        return json.dumps(out, ensure_ascii=False, default=str)


def setup(log_dir: Path | None = None, level: int = logging.INFO) -> Path:
    """Call once at start-up. Returns the log file path."""
    global _configured
    path = (log_dir or appinfo.logs_dir()) / "splitplus.log"
    root = logging.getLogger("splitplus")
    if not _configured:
        h = logging.handlers.RotatingFileHandler(path, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
        h.setFormatter(JsonLines())
        root.addHandler(h)
        root.setLevel(level)
        _configured = True
    return path


def get_logger(name: str) -> logging.Logger:
    if not name.startswith("splitplus"):
        name = f"splitplus.{name}"
    return logging.getLogger(name)
