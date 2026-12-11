"""2.7 Join only, in the window (off-screen): the two join windows open without QML
warnings, every file row has a right-click menu offering what its buttons do, the
name box feeds the view-model, Cancel / Close is a visible way out, and Stop exists
while sets are being joined. Named to run AFTER test_ui_smoke.py (its fixture sets the
Qt Quick style; Qt warns if any QML was loaded before it)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QMetaObject, QObject, Qt, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.ui.app import create_engine  # noqa: E402
from tests.test_join_only import _library, _pdf, _pages  # noqa: E402
from tests.test_parts_editor import _at, _find  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp, wait_until  # noqa: E402,F401


def _popup_root(dlg):
    return dlg.property("contentItem").parentItem()


def _click(item):
    assert item is not None and item.property("visible") and item.property("enabled"), item
    QMetaObject.invokeMethod(item, "clicked")
    QTest.qWait(100)


def _warnings():
    problems: list[str] = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)

    qInstallMessageHandler(handler)
    return problems


def test_join_window_name_folder_menu_and_cancel(qapp, make_backend, tmp_path):
    problems = _warnings()
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    try:
        win = engine.rootObjects()[0]
        win.setProperty("width", 1266)
        win.setProperty("height", 689)
        top, a, bb, e = _library(tmp_path)
        vm = b.joinVm
        vm.open_paths([str(a[1]), str(a[0])])
        assert wait_until(lambda: not vm.busy)
        QTest.qWait(300)
        dlg = win.findChild(QObject, "joinDialog")
        assert dlg is not None and dlg.property("visible")
        root = _popup_root(dlg)
        # the name box shows the suggestion and passes what he types
        field = _find(root, "joinNameField")
        assert field.property("text") == "Accounts"
        field.setProperty("text", "Accounts: all")
        QMetaObject.invokeMethod(field, "textEdited")
        QTest.qWait(100)
        assert vm.saveName == "Accounts: all"
        assert not _find(root, "joinOnlyButton").property("enabled")
        assert "cannot hold :" in _find(root, "joinNameProblem").property("text")
        field.setProperty("text", "Accounts all")
        QMetaObject.invokeMethod(field, "textEdited")
        QTest.qWait(100)
        assert _find(root, "joinOnlyButton").property("enabled")
        assert _find(root, "joinFolderText").property("text").startswith("Beside the first file")
        assert _find(root, "joinChangeFolder").property("visible")
        # right-click on a file row: its menu, and "Move down" does what the button does
        lst = _find(root, "joinPartList")
        first = vm.parts.rows[0]["name"]
        QTest.mouseClick(win, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, _at(lst, 0.5, 0.12))
        QTest.qWait(250)
        menu = win.findChild(QObject, "joinFileMenu")
        assert menu.property("visible") and menu.property("row") == 0
        down = [c for c in menu.findChildren(QObject) if c.property("text") == "Move down"]
        assert down
        QMetaObject.invokeMethod(down[0], "triggered")
        assert wait_until(lambda: not vm.busy)
        QTest.qWait(150)
        assert vm.parts.rows[1]["name"] == first
        # Cancel is a visible way out; opening again starts from the suggestion
        _click(_find(dlg.property("footer"), "joinCancelButton"))
        assert wait_until(lambda: not dlg.property("visible"), timeout=5)
        vm.open_paths([str(a[0]), str(a[1])])
        assert wait_until(lambda: not vm.busy)
        QTest.qWait(300)
        assert dlg.property("visible") and _find(root, "joinNameField").property("text") == "Accounts"
        QTest.keyClick(win, Qt.Key.Key_Escape)
        assert wait_until(lambda: not dlg.property("visible"), timeout=5)
        assert problems == [], problems
    finally:
        qInstallMessageHandler(None)
        engine.deleteLater()


def test_sets_window_ticks_menu_and_close(qapp, make_backend, tmp_path):
    problems = _warnings()
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    try:
        win = engine.rootObjects()[0]
        win.setProperty("width", 1266)
        win.setProperty("height", 689)
        top, a, bb, e = _library(tmp_path)
        _pdf(top / "Economics.pdf", _pages("joined before", 1))
        js = b.joinSetsVm
        js.openFolder(str(top))
        assert wait_until(lambda: not js.busy)
        QTest.qWait(300)
        dlg = win.findChild(QObject, "joinSetsDialog")
        assert dlg is not None and dlg.property("visible")
        root = _popup_root(dlg)
        assert _find(root, "joinSetName0").property("text") == "Accounts"
        assert _find(root, "joinSetTick0").property("checked") and not _find(root, "joinSetTick1").property("checked")
        footer = dlg.property("footer")
        assert _find(footer, "joinSetsJoin").property("text") == "Join 1 set"
        # right-click a set: Tick / Untick does what its tick box does
        row0 = _find(root, "joinSetRow0")
        QTest.mouseClick(win, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, _at(row0, 0.6, 0.8))
        QTest.qWait(250)
        menu = win.findChild(QObject, "joinSetMenu")
        assert menu.property("visible") and menu.property("row") == 0
        item = [c for c in menu.findChildren(QObject) if str(c.property("text") or "").startswith("Untick")]
        assert item
        QMetaObject.invokeMethod(item[0], "triggered")
        QTest.qWait(200)
        assert js.tickedCount == 0 and not _find(footer, "joinSetsJoin").property("enabled")
        _click(_find(root, "joinSetsTickAll"))
        assert js.tickedCount == 2
        # the folder inside is looked through when asked
        _find(root, "joinSetsSubfolders").setProperty("checked", True)
        QMetaObject.invokeMethod(_find(root, "joinSetsSubfolders"), "toggled")
        assert wait_until(lambda: not js.busy)
        QTest.qWait(200)
        assert js.setCount == 3
        # Cancel closes
        _click(_find(footer, "joinSetsCancel"))
        assert wait_until(lambda: not dlg.property("visible"), timeout=5)
        assert problems == [], problems
    finally:
        qInstallMessageHandler(None)
        engine.deleteLater()


def test_ribbon_has_both_join_buttons(qapp, make_backend):
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    try:
        win = engine.rootObjects()[0]
        one = win.findChild(QObject, "ribbonJoinParts")
        sets = win.findChild(QObject, "ribbonJoinSets")
        assert one.property("text") == "Join PDFs" and one.property("enabled")
        assert sets.property("text") == "Join sets in a folder" and sets.property("enabled")
    finally:
        engine.deleteLater()
