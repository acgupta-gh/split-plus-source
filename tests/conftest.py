"""For every test: QTest.qWait lets the other threads run.

PySide's own QTest.qWait keeps Python's lock for the whole wait. Qt can be starting its picture
thread just then; that thread waits for the lock and the wait waits for the thread, so the run
stands still for good (seen 25 Dec 2026 on a busy PC, `QQuickPixmapReader` with no Python frame).
The app itself waits in app.exec(), which gives the lock back: this is a fault of the tests only.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop
from PySide6.QtTest import QTest

own_wait = QTest.qWait


def wait(ms: int) -> None:
    """The same wait: events are handled and deleted objects go, until `ms` have passed."""
    end = time.monotonic() + ms / 1000
    while True:
        left = end - time.monotonic()
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, max(1, int(left * 1000)))
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(0.01, left))


QTest.qWait = wait
