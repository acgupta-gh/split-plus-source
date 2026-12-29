"""For every test: (1) his real Split+ folder is out of reach, (2) QTest.qWait lets the other threads run,
(3) asking a QML thing for its type leaves nothing behind (Meta below).

(1) Five made-up books stood in his real "corrections" folder (found 29 Dec 2026): a Backend that is not told where
to keep them uses his. So Windows' folder for app data is a throwaway one before anything of Split+ is loaded, and
in every program a test starts. tests/test_his_folder_is_safe.py holds this.

(2) PySide's own QTest.qWait keeps Python's lock for the whole wait. Qt can be starting its picture
thread just then; that thread waits for the lock and the wait waits for the thread, so the run
stands still for good (seen 25 Dec 2026 on a busy PC, `QQuickPixmapReader` with no Python frame).
The app itself waits in app.exec(), which gives the lock back: this is a fault of the tests only.
"""
from __future__ import annotations

import atexit
import os
import shutil
import tempfile
import time

REAL_APPDATA = os.environ.get("LOCALAPPDATA", "")
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="splitplus-tests-")
atexit.register(shutil.rmtree, os.environ["LOCALAPPDATA"], ignore_errors=True)

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QObject  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
import shiboken6  # noqa: E402

own_wait = QTest.qWait


class Meta:
    """o.metaObject(), asked anew for each question and let go of at once.

    PySide ties the type of a QML thing to the Python side of that thing. A test that still holds the thing when its
    window is gone holds a type that is gone too; the next window's things are made at the same place in memory, and
    PySide then hands out the dead type for a new item, or crashes (access violation while a window is being built,
    28 and 29 Dec 2026; made to happen each time in a small program). The app itself never asks for a type."""

    def __init__(self, o, up: int = 0):
        self._o, self._up = o, up

    def _ask(self, what):
        held = [own_meta(self._o)]
        try:
            for _ in range(self._up):
                held.append(held[-1].superClass())
            return what(held[-1])
        finally:
            for m in held:
                if m is not None and "_QML" in m.className():      # (the types of Qt and of Python stay for good)
                    shiboken6.invalidate(m)

    def superClass(self):  # noqa: N802
        return Meta(self._o, self._up + 1) if self._ask(lambda m: m.superClass() is not None) else None

    def __getattr__(self, name):
        return lambda *a, **k: self._ask(lambda m: getattr(m, name)(*a, **k))


own_meta = QObject.metaObject
QObject.metaObject = lambda self: Meta(self)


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
