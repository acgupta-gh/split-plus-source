"""Background work for the window: nothing slow ever runs on the screen's thread.

Lane:   a queue served by ONE worker thread, in order. The window uses one lane
        for chapter finding and one for page checks, so at most two books are
        being worked on at once (light on the PC), and a book's plan shows
        before the slower page checks finish.
Latest: progress for the screen: only the newest value waits, never a queue of them.
Bridge: hands a result back to the screen's thread (a queued Qt signal), so
        view-models are only ever touched there.
"""
from __future__ import annotations

import queue
import threading
from typing import Callable

from PySide6.QtCore import QObject, Signal, Slot

from ..log import get_logger

log = get_logger(__name__)


class Bridge(QObject):
    """bridge.post(fn) runs fn() on the thread that created the bridge (the UI thread)."""

    _call = Signal(object)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._call.connect(self._run)

    def post(self, fn: Callable[[], None]) -> None:
        self._call.emit(fn)

    @Slot(object)
    def _run(self, fn) -> None:
        try:
            fn()
        except Exception:
            log.exception("a screen update failed")


class Latest:
    """Progress from a worker thread to the screen, at most one update waiting.

    A worker that reports faster than the window can draw used to leave a queue of updates
    behind it; with eight reader threads holding Python's lock each one took seconds, and the
    window stood still until the queue was empty (measured 19 Dec 2026: 53 s). Here a new
    value replaces the one still waiting, so the window is never more than one behind."""

    def __init__(self, post: Callable[[Callable[[], None]], None], show: Callable[..., None]):
        self._post, self._show = post, show
        self._lock = threading.Lock()
        self._value: tuple | None = None

    def __call__(self, *value) -> None:
        with self._lock:
            waiting = self._value is not None
            self._value = value
        if not waiting:
            self._post(self._run)

    def _run(self) -> None:
        with self._lock:
            value, self._value = self._value, None
        if value is not None:
            self._show(*value)


class Lane:
    """Runs submitted callables one at a time on its own daemon thread."""

    def __init__(self, name: str):
        self.name = name
        self._q: queue.Queue[Callable[[], None] | None] = queue.Queue()
        self._busy = threading.Event()
        self._thread = threading.Thread(target=self._loop, name=f"splitplus-{name}", daemon=True)
        self._thread.start()

    def submit(self, work: Callable[[], None]) -> None:
        self._q.put(work)

    @property
    def busy(self) -> bool:
        return self._busy.is_set() or not self._q.empty()

    def stop(self) -> None:
        self._q.put(None)

    def join(self, timeout: float | None = None) -> None:
        """After stop(): wait for the job in hand to finish."""
        self._thread.join(timeout)

    def _loop(self) -> None:
        while True:
            work = self._q.get()
            if work is None:
                return
            self._busy.set()
            try:
                work()
            except Exception:  # the work functions report their own failures; belt and braces
                log.exception("background job failed", extra={"lane": self.name})
            finally:
                self._busy.clear()
