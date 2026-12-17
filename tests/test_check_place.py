"""2.10, his picks "A" and "E": Needs you, Fixed for you and the Rescan list are one place,
"Check", with a tab each (the three screens unchanged); the left panel has one entry for
them; Ctrl+1..5 follow the left panel from the top, Ctrl+6 / 7 are Check's other tabs and
Ctrl+Tab goes round them. Off-screen; nothing on his screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtCore import QMetaObject, QObject, Qt, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.quality.book import NeedsYou, RescanItem  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from tests.test_ui_wiring import _sure_book, make_backend, own_appdata, qapp  # noqa: E402,F401

CTRL = Qt.KeyboardModifier.ControlModifier


@pytest.fixture
def opened(qapp, make_backend, tmp_path):  # noqa: F811
    problems = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)
    qInstallMessageHandler(handler)
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    e = _sure_book(b, tmp_path / "a.pdf")
    yield win, b, e
    qInstallMessageHandler(None)
    engine.deleteLater()
    assert [p for p in problems if "qml" in p.lower()] == [], problems


def _key(win, k, mod=CTRL):
    QTest.keyClick(win, k, mod)
    QTest.qWait(120)
    return win.property("view")


def test_one_entry_in_the_left_panel_opens_the_tab_with_something_in_it(opened):
    win, b, e = opened
    nav = win.findChild(QObject, "navCheck")
    assert nav is not None
    for gone in ("navNeeds", "navFixed", "navRescan"):
        assert win.findChild(QObject, gone) is None, gone
    e.page_doubts = [NeedsYou(3, "Page is sideways, but it is not clear which way to turn it.")]
    b._refresh_plan()
    QMetaObject.invokeMethod(nav, "clicked")
    QTest.qWait(150)
    assert win.property("view") == 1                                   # questions first
    e.page_doubts = []
    e.report.rescan = [RescanItem(4, "4", "Page is very faint")]
    b._refresh_plan()
    win.setProperty("view", 0)
    QMetaObject.invokeMethod(nav, "clicked")
    QTest.qWait(150)
    assert win.property("view") == 3                                   # then pages to scan again
    assert nav.property("active")
    assert "1 bad" in nav.property("sub")


def test_the_tabs_switch_and_show_only_in_check(opened):
    win, b, e = opened
    tabs = win.findChild(QObject, "checkTabs")
    assert not tabs.isVisible()                                         # Chapters in front: no tabs
    _key(win, Qt.Key.Key_3)
    assert win.property("view") == 1 and tabs.isVisible()
    def walk(it):
        yield it
        for c in it.childItems():
            yield from walk(c)

    def tab(name):                                   # Repeater rows are reached through childItems
        return next(c for c in walk(tabs) if c.objectName() == name)
    for name, v in (("checkTabFixed", 2), ("checkTabRescan", 3), ("checkTabNeeds", 1)):
        QMetaObject.invokeMethod(tab(name), "click")
        QTest.qWait(120)
        assert win.property("view") == v, name
    assert win.findChild(QObject, "checkTabsMenu") is not None          # right-click offers the same


def test_keys_follow_the_left_panel(opened):
    win, b, e = opened
    got = {n: _key(win, getattr(Qt.Key, f"Key_{n}")) for n in range(1, 8)}
    assert got == {1: 0, 2: 6, 3: 1, 4: 4, 5: 5, 6: 2, 7: 3}
    _key(win, Qt.Key.Key_3)
    assert _key(win, Qt.Key.Key_Tab) == 2 and _key(win, Qt.Key.Key_Tab) == 3 and _key(win, Qt.Key.Key_Tab) == 1
    assert _key(win, Qt.Key.Key_Backtab, CTRL | Qt.KeyboardModifier.ShiftModifier) == 3
    _key(win, Qt.Key.Key_1)
    assert _key(win, Qt.Key.Key_Tab) == 0                               # Ctrl+Tab only inside Check


def test_the_look_at_his_screen_size(opened):
    win, b, e = opened
    e.page_doubts = [NeedsYou(3, "Page is sideways, but it is not clear which way to turn it.")]
    e.report.rescan = [RescanItem(4, "4", "Page is very faint")]
    b._refresh_plan()
    win.setWidth(1266)
    win.setHeight(689)
    _key(win, Qt.Key.Key_3)
    QTest.qWait(300)
    tabs = win.findChild(QObject, "checkTabs")
    assert tabs.isVisible() and tabs.property("height") == 44
    shot = os.environ.get("SPLITPLUS_SHOT")
    if shot:
        win.grabWindow().save(shot)
