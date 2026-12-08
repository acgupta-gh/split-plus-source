"""Saves the window's screenshots to docs/screens/ without opening a visible window.

Runs in demo mode (made-up books and history, nothing written):
    python -m splitplus.ui.screenshots [WIDTHxHEIGHT]
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QCoreApplication, QEventLoop, QObject  # noqa: E402

from splitplus.ui.app import create_app, create_engine  # noqa: E402
from splitplus.ui.mock import build_mock_books, build_mock_library  # noqa: E402
from splitplus.ui.models import Backend  # noqa: E402

OUT = Path(__file__).resolve().parents[2] / "docs" / "screens"


def _pending_images(item) -> int:
    """Visible page pictures that have not arrived yet."""
    n = 0
    for c in item.childItems():
        if not c.isVisible():
            continue
        if c.metaObject().className().startswith("QQuickImage") and c.property("paintedWidth") == 0:
            n += 1
        n += _pending_images(c)
    return n


def _pump(ms: int) -> None:
    """Let the window and the picture threads run. (QTest.qWait keeps Python's lock, which can
    starve the page-picture threads; sleeping here releases it.)"""
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)
        time.sleep(0.01)


def _shot(window, name: str) -> None:
    _pump(300)
    for _ in range(120):  # pictures load in the background; a busy PC can take a while
        if _pending_images(window.contentItem()) == 0:
            break
        _pump(250)
    _pump(250)
    img = window.grabWindow()
    path = OUT / name
    img.save(str(path))
    print(path, img.width(), "x", img.height())


def _open_parts(win, index: int) -> None:
    """Open the parts list under plan row `index` (what a click on its arrow does)."""
    _pump(300)
    lst = win.findChild(QObject, "planList")
    for row in lst.property("contentItem").childItems():
        if row.property("index") == index and (row.property("subCount") or 0) > 0:
            row.setProperty("open", True)
    _pump(200)


def run(width: int, height: int, suffix: str) -> None:
    app = create_app([sys.argv[0]])
    backend = Backend([], demo=True, library=build_mock_library())
    engine, backend = create_engine(app, backend=backend)
    win = engine.rootObjects()[0]
    ribbon = win.findChild(QObject, "ribbon")
    win.resize(width, height)
    OUT.mkdir(parents=True, exist_ok=True)

    def view(v: int) -> None:
        win.setProperty("view", v)

    _shot(win, f"1-start-{suffix}.png")              # first start: no books yet
    backend.set_entries(build_mock_books())
    backend.selectBook(0)
    backend.selectSection(6)   # a chapter with a doubt
    _shot(win, f"2-textbook-section-{suffix}.png")

    ribbon.setProperty("current", 1)                 # the Chapters tab
    view(1)
    backend.selectNeed(0)
    _shot(win, f"3-needs-you-{suffix}.png")
    ribbon.setProperty("current", 2)                 # the Pages tab
    backend.selectNeed(backend.property("needsCount") - 1)
    _shot(win, f"3a-page-doubt-{suffix}.png")

    view(2)
    backend.selectFix(0)
    _shot(win, f"4-fixed-for-you-{suffix}.png")
    view(3)
    _shot(win, f"5-rescan-list-{suffix}.png")
    view(4)
    ribbon.setProperty("current", 0)
    _shot(win, f"6-history-{suffix}.png")

    view(0)
    backend.selectBook(1)
    backend.selectSection(3)
    _shot(win, f"7-sample-papers-{suffix}.png")
    backend.selectBook(2)
    _shot(win, f"7b-analysing-{suffix}.png")
    backend.selectBook(3)
    _shot(win, f"7c-already-split-{suffix}.png")

    backend.selectBook(4)                            # a book whose chapters sit in two Parts
    backend.selectSection(7)
    _shot(win, f"12-book-with-parts-{suffix}.png")
    backend.selectBook(0)
    backend.selectSection(2)
    _open_parts(win, 3)                              # a chapter opened to show its parts
    _shot(win, f"13-chapter-parts-{suffix}.png")
    backend.selectSection(1)
    ribbon.setProperty("current", 3)                 # the Output tab (was the settings drawer)
    _shot(win, f"8-output-tab-{suffix}.png")
    ribbon.setProperty("current", 0)
    backend.key_tips.setLevel(1)
    _shot(win, f"9-key-tips-{suffix}.png")
    backend.key_tips.setLevel(2)                     # after H: the Home tab's letters
    _shot(win, f"9b-key-tips-commands-{suffix}.png")
    backend.key_tips.setLevel(0)

    backend.setSidebarFolded(True)
    backend.setRibbonCollapsed(True)
    _pump(300)
    _shot(win, f"10-folded-{suffix}.png")
    backend.setSidebarFolded(False)
    backend.setRibbonCollapsed(False)
    backend.setDarkLook(True)
    backend.selectSection(6)
    _pump(300)
    _shot(win, f"11-dark-{suffix}.png")
    backend.setDarkLook(False)
    backend.shutdown()


if __name__ == "__main__":
    size = sys.argv[1] if len(sys.argv) > 1 else "1366x768"
    w, h = (int(x) for x in size.split("x"))
    run(w, h, size)
