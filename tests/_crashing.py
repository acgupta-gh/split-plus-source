"""What a worker process of the chapter finder does in tests/test_round2_engine.py: a page ends it,
or hangs in it. In a file of its own, since every new worker imports it (no window code here)."""
from __future__ import annotations

import os
import time
from pathlib import Path

from splitplus.engine import pages as P

real_read = P._worker_read
real_init = P._worker_init
BAD = "SPLITPLUS_TEST_BAD_PAGES"        # "7,8": the pages that end the process reading them
SEEN = "SPLITPLUS_TEST_SEEN"            # a file written when a page begins to hang


def ends_on_bad_pages(chunk):
    bad = {int(x) for x in os.environ[BAD].split(",")}
    if any(no in bad for no, _ in chunk):
        os._exit(3)
    return real_read(chunk)


def hangs(chunk):
    Path(os.environ[SEEN]).write_text("hanging")
    time.sleep(25)
    return real_read(chunk)


def never_starts(path):
    os._exit(3)
