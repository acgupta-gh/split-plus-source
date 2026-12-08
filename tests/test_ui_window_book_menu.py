"""The book list's right-click menu in the real window, off-screen (folded and open
panel): right-click opens it, and Show in folder / Re-analyse / Remove act on the book
that was right-clicked. The backend side is in test_book_menu.py.

Kept in its own file, named to run AFTER test_ui_smoke.py: that file sets the Qt Quick
style in its own fixture, and Qt warns if any QML was loaded before it."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QMetaObject, QObject, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.ui.app import create_engine  # noqa: E402
from tests.test_book_menu import FAST, _index, _revealer, _two_books  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp, ready, wait_until  # noqa: E402,F401


def _rows(win):
    content = win.findChild(QObject, "bookList").property("contentItem")
    return [r for r in content.childItems() if r.objectName() == "sideBook" and r.property("visible")]


def _row_for(win, b, e):
    i = _index(b, e)
    return next(r for r in _rows(win) if r.property("entryIndex") == i)


def _right_click(win, row):
    p = row.mapToScene(QPointF(row.property("width") / 2, row.property("height") / 2))
    QTest.mouseClick(win, Qt.RightButton, Qt.NoModifier, QPoint(int(p.x()), int(p.y())))
    QTest.qWait(150)


def _trigger(row, name):
    item = row.findChild(QObject, name)
    assert item is not None and item.property("enabled")
    QMetaObject.invokeMethod(item, "triggered")
    QTest.qWait(150)


def test_right_click_opens_the_menu_and_its_items_work(qapp, make_backend, tmp_path):
    b = make_backend(inspector=FAST)
    shown = _revealer(b)
    engine, _ = create_engine(qapp, backend=b)
    try:
        win = engine.rootObjects()[0]
        e1, e2 = _two_books(b, tmp_path)
        b.selectBook(_index(b, e1))
        QTest.qWait(200)
        for folded in (False, True):                 # works when the panel is folded to icons too
            win.findChild(QObject, "sidebar").setProperty("folded", folded)
            QTest.qWait(250)
            row = _row_for(win, b, e2)
            menu = row.findChild(QObject, "bookMenu")
            _right_click(win, row)
            assert menu.property("visible"), "right-click opens the menu"
            assert b._entry() is e1, "right-click alone does not change the selected book"
            _trigger(row, "bookMenuShow")
            QTest.qWait(150)
            assert shown[-1] == e2.plan.pdf_path
            assert not menu.property("visible")
        g1, g2 = e1.generation, e2.generation
        row = _row_for(win, b, e2)
        _right_click(win, row)
        _trigger(row, "bookMenuReanalyse")
        assert e2.generation > g2 and e1.generation == g1 and b._entry() is e2
        assert wait_until(lambda: ready(b, e2))
        QTest.qWait(200)
        row = _row_for(win, b, e1)
        _right_click(win, row)
        _trigger(row, "bookMenuRemove")
        assert b._entries == [e2]
    finally:
        engine.deleteLater()
        QTest.qWait(50)
