"""2.9.3 "C: ribbon tidy": ribbon buttons that repeated a button, menu entry or key right
beside them are gone; every action is still reachable another way. Off-screen.
Removed: Home > Stop, Remove, Next in Needs you, Open output folder; Pages > All pages;
Help > Dark/Light look. Kept on purpose: Cancel export, Check for updates, Install update
(each has only ONE other way). The Size cap combo moved to "Quality and size"."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QMetaObject, QObject, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tests.test_menus import _find  # noqa: E402
from tests.test_step_bar import _bar, _tab, window  # noqa: E402,F401
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: E402,F401

REMOVED = ("ribbonStop", "ribbonRemove", "ribbonNextDoubt", "ribbonOpenOutput", "ribbonAllPages", "ribbonDark")
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


def _visible_buttons(item, out):
    for c in item.childItems():
        if c.property("keyTip") and c.property("glyph") is not None and c.isVisible():
            out.append(c.objectName())
        else:
            _visible_buttons(c, out)
    return out


def test_the_repeating_buttons_are_gone(window):
    win, b, e = window
    for name in REMOVED:
        assert win.findChild(QObject, name) is None, name
    for kept in ("ribbonCancelExport", "ribbonCheckUpdates", "ribbonInstallUpdate", "ribbonReanalyse",
                 "ribbonReview", "exportButton", "ribbonExportAll"):
        assert win.findChild(QObject, kept) is not None, kept


def test_home_has_at_most_ten_buttons(window):
    win, b, e = window
    _tab(win, 0)
    names = _visible_buttons(win.findChild(QObject, "pane_home"), [])
    assert 0 < len(names) <= 10, names


def test_open_output_folder_is_still_on_the_output_tab_and_the_step_bar_menu(window, tmp_path):
    win, b, e = window
    b._last_export_dir = str(tmp_path)
    _tab(win, 3)
    btn = win.findChild(QObject, "ribbonOpenOutput2")
    assert btn is not None
    QMetaObject.invokeMethod(btn, "click")
    QTest.qWait(100)
    assert b.opened_folders == [str(tmp_path)]
    menu = win.findChild(QObject, "stepMenu")            # the step bar's right-click menu holds the other entry
    texts = [o.property("text") for o in menu.findChildren(QObject) if o.property("text")]
    assert "Open output folder" in texts, texts


def test_the_keys_that_replaced_the_buttons_work(window):
    win, b, e = window
    win.setProperty("view", 0)
    QTest.keyClick(win, Qt.Key.Key_F8)                   # was Home > Next in Needs you
    QTest.qWait(100)
    assert win.property("view") == 1
    QTest.keyClick(win, Qt.Key.Key_2, CTRL)              # was Pages > All pages (2.10: Ctrl+2)
    QTest.qWait(100)
    assert win.property("view") == 6
    before = b.darkLook
    QTest.keyClick(win, Qt.Key.Key_L, CTRL | SHIFT)      # was Help > Dark / Light look
    QTest.qWait(100)
    assert b.darkLook != before
    switch = win.findChild(QObject, "themeSwitch")       # the visible switch at the tab row
    QMetaObject.invokeMethod(switch, "click")
    QTest.qWait(100)
    assert b.darkLook == before
    assert b.hasBook
    asked = []
    b.removeAsked.connect(lambda *a: asked.append(a))
    QTest.keyClick(win, Qt.Key.Key_W, CTRL)              # was Home > Remove
    QTest.qWait(150)
    assert asked or not b.hasBook                        # the key asked first, or took the book off the list


def test_stop_and_all_pages_have_their_other_buttons(window):
    win, b, e = window
    assert win.findChild(QObject, "cancelAnalysisButton") is not None      # was Home > Stop
    assert _find(win.contentItem(), "removeBookButton") is not None or win.findChild(QObject, "bookMenuRemove")
    # (the sidebar's x on a book, its right-click menu and Ctrl+W are Home > Remove's other ways)
    assert win.findChild(QObject, "stepQuestions") is not None             # Needs you: n, was Next in Needs you


def test_the_size_cap_sits_with_the_compression(window):
    win, b, e = window
    files = win.findChild(QObject, "pane_output")
    cap = _find(files, "sizeCap")
    comp = _find(files, "compression")
    assert cap is not None and comp is not None
    assert cap.parent() == comp.parent()                 # one group, "Quality and size"
    assert _find(_find(files, "subsectionFilesCheck").parent(), "sizeCap") is None   # no longer in "Files"
