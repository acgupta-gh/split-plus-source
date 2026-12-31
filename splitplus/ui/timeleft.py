"""How long an export still needs, worked out from how fast it has been going (31 Dec 2026). Plain Python.

Nothing is said until there is something to go by, and it is said in steps ("about 3 minutes left"), so the
words do not jump about. An estimate: a book whose last pages are heavier takes longer than it says."""
from __future__ import annotations

from collections import deque
from collections.abc import Callable
from time import monotonic

FIRST = 8.0              # seconds before anything is said ...
SOME = 0.03              # ... and this much must be written
RECENT = 60.0            # how fast it went over the last so many seconds counts twice, over the whole time once


class TimeLeft:
    def __init__(self, clock: Callable[[], float] = monotonic):
        self._clock, self._seen, self._said = clock, deque(), 0.0
        self._first: tuple[float, float] | None = None

    def tell(self, f: float) -> str:
        """The words for a share `f` (0 to 1) done by now; "" = not known yet."""
        now = self._clock()
        if self._first is None:
            self._first = (now, f)
        self._seen.append((now, f))
        while len(self._seen) > 2 and now - self._seen[1][0] >= RECENT:
            self._seen.popleft()
        t0, f0 = self._first
        if now - t0 < FIRST or f - f0 < SOME or f >= 1:
            return ""
        t1, f1 = self._seen[0]
        left = (1 - f) * (now - t0) / (f - f0)
        if f > f1 and now > t1:
            left = (left + 2 * (1 - f) * (now - t1) / (f - f1)) / 3
        # a little longer than was said a moment ago is noise; a lot longer is said
        if self._said and self._said < left < self._said * 1.25:
            left = self._said
        self._said = left
        return words(left)


def words(seconds: float) -> str:
    if seconds < 20:
        return "a few seconds left"
    if seconds < 50:
        return "less than a minute left"
    m = round(seconds / 60) if seconds < 600 else round(seconds / 300) * 5
    if m < 60:
        return f"about {max(1, m)} minute{'' if m <= 1 else 's'} left"
    h, rest = divmod(round(m / 15) * 15, 60)
    return f"about {h} hour{'' if h == 1 else 's'}{f' {rest} minutes' if rest else ''} left"
