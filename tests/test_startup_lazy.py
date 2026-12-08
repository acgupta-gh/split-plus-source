"""Start-up speed (7 Dec 2026): the real start builds the places other than Chapters, the
review and the big dialogs only after the first frame. Each must still appear when it is
first needed, and everything must be built soon after the window shows."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import time  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QMetaObject, QObject, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.ui.app import build_after_first_frame, create_app, create_engine  # noqa: E402

LAZY = ("needsList", "fixedList", "rescanList", "historyView", "chaptersView", "reviewView",
        "folderScanDialog", "joinDialog", "shortcutsDialog")


@pytest.fixture(scope="module")
def qapp():
    return create_app(["test"])   # once: the style may only be set before any QML loads


@pytest.fixture
def lazy_ui(qapp):
    problems: list[str] = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)

    qInstallMessageHandler(handler)
    engine, backend = create_engine(qapp, demo=True, lazy=True)
    win = engine.rootObjects()[0]
    yield qapp, win, backend, problems
    win.setProperty("visible", False)
    backend.shutdown()
    qInstallMessageHandler(None)


def _wait(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        QTest.qWait(20)
    return cond()


def test_lazy_parts_are_not_built_at_first(lazy_ui):
    _, win, _, problems = lazy_ui
    assert win.findChild(QObject, "planList") is not None        # the first place is there at once
    assert win.findChild(QObject, "ribbon") is not None
    for name in LAZY:
        assert win.findChild(QObject, name) is None, name
    assert problems == []


def test_a_lazy_place_is_built_when_opened(lazy_ui):
    _, win, _, problems = lazy_ui
    win.setProperty("view", 5)                                     # By chapter, before the background build
    assert win.findChild(QObject, "chaptersView") is not None     # built at once, not later
    assert win.findChild(QObject, "chaptersGroupList") is not None
    win.setProperty("view", 1)
    assert win.findChild(QObject, "needsList") is not None
    QMetaObject.invokeMethod(win, "openShortcuts")                 # F1 before the background build
    dialog = win.findChild(QObject, "shortcutsDialog")
    assert dialog is not None
    assert _wait(lambda: dialog.property("visible"), 3)
    assert problems == []


def test_everything_is_built_after_the_first_frame(lazy_ui):
    _, win, _, problems = lazy_ui
    build_after_first_frame(win)
    assert _wait(lambda: win.property("allBuilt"))
    assert win.property("built")
    for name in LAZY:
        assert win.findChild(QObject, name) is not None, name
    assert problems == []
