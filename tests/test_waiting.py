"""The tests' own wait (tests/conftest.py): other threads run while a test waits."""
from __future__ import annotations

import os
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402


def test_other_threads_run_while_a_test_waits():
    app = QCoreApplication.instance() or QCoreApplication([])
    assert QTest.qWait.__module__ != "PySide6.QtTest"
    turns, stop, fired = [], threading.Event(), []

    def work():
        while not stop.is_set():
            turns.append(time.monotonic())
            time.sleep(0.005)

    t = threading.Thread(target=work, daemon=True)
    t.start()
    QTimer.singleShot(50, lambda: fired.append(1))
    time.sleep(0.02)
    begin = time.monotonic()
    QTest.qWait(400)
    end = time.monotonic()
    stop.set()
    t.join(5)
    assert end - begin >= 0.4 and fired
    assert len([x for x in turns if begin + 0.05 < x < end - 0.05]) >= 5       # (PySide's own wait: none)
    assert app is not None
