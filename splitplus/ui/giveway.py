"""While a book's chapters are found, the thread that reads lets the window have its turn often (29 Dec 2026).

The two share Python, and a turn is 5 ms: every little thing the window asks for waited that long, and the
window stood still for 2 to 6 seconds when a book was added. At half a millisecond it is half a second, and the
reading takes as long as before. Only for that time: set for the whole app, a search for parts told its result a
moment later, and what he is told of an edit came in two notices, the second hiding the first."""
from __future__ import annotations

import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager

OFTEN = 0.0005
_lock = threading.Lock()
_inside = 0
_usual = 0.005


@contextmanager
def giving_way() -> Iterator[None]:
    """Several at once: the usual turn comes back when the last one ends."""
    global _inside, _usual
    with _lock:
        if _inside == 0:
            _usual = sys.getswitchinterval()
            sys.setswitchinterval(min(OFTEN, _usual))
        _inside += 1
    try:
        yield
    finally:
        with _lock:
            _inside -= 1
            if _inside == 0:
                sys.setswitchinterval(_usual)
