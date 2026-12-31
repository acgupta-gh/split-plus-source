"""A page over the whole screen (31 Dec 2026): Z, the wheel, the menus; read there, and the line placed there; nothing is answered."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from tests.test_ui_wiring import own_appdata, qapp, wait_until  # noqa: E402,F401
from tests.test_work_library_window import act  # noqa: E402
from tests.test_work_window import B, CTRL, K, NONE, problems, r, real_window  # noqa: E402,F401
from tests.test_work_rest import chosen, steps  # noqa: E402
from tests.test_work_window import TITLES  # noqa: E402
from tests.test_work_window_review import opened  # noqa: E402


def wheel(w, item, by, fx=0.5, fy=0.5):
    at = item.mapToScene(QPointF(item.width() * fx, item.height() * fy))
    ev = QWheelEvent(at, QPointF(w.win.mapToGlobal(at.toPoint())), QPoint(0, 0), QPoint(0, by), B.NoButton, NONE, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(w.win, ev)
    QTest.qWait(40)


def box(w):
    return w.get("workZoom")


def is_open(w):
    return bool(box(w).property("visible"))


def paper(w):
    return w.drawn("workZoomPage")


def test_z_enlarges_the_page_in_front_and_z_or_esc_goes_back(r):  # noqa: F811
    front, was = dict(r.b.workVm.front), steps(r)
    for back in (K.Key_Z, K.Key_Escape, K.Key_Return):
        r.key(K.Key_Z)
        assert is_open(r) and box(r).property("page") == front["page"]
        assert paper(r).width() > 1.8 * r.get("workLarge").width()              # much larger than behind it
        r.key(back)
        assert not is_open(r)
    assert r.b.workVm.front["key"] == front["key"] and steps(r) == was          # Enter answered nothing


def test_larger_smaller_other_pages_and_never_out_of_the_book(r):  # noqa: F811
    r.key(K.Key_Z)
    w0, page = box(r).property("w"), box(r).property("page")
    r.key(K.Key_Plus)
    assert box(r).property("w") > w0
    for _ in range(30):
        r.key(K.Key_Plus)
    assert box(r).property("w") <= box(r).property("most") + 1
    r.key(K.Key_0)
    view = r.drawn("workZoomView")
    assert abs(box(r).property("w") - box(r).property("least")) < 1 and paper(r).height() <= view.height()
    r.key(K.Key_Right)
    assert box(r).property("page") == page + 1 and r.b.workVm.front["page"] == page          # only looked at
    for _ in range(25):
        r.key(K.Key_Right)
    assert box(r).property("page") == r.b.pageCount
    for _ in range(25):
        r.key(K.Key_Left)
    assert box(r).property("page") == 1
    r.key(K.Key_Escape)


def test_the_wheel_opens_it_there_and_zooms_about_the_pointer(r):  # noqa: F811
    opened(r, TITLES[1])
    large = r.drawn("workLarge")
    wheel(r, large, -120)
    assert not is_open(r)
    wheel(r, large, 120, 0.5, 0.8)
    assert is_open(r) and r.drawn("workZoomView").property("contentY") > 100     # at the foot of the page, where he pointed
    view, p = r.drawn("workZoomView"), paper(r)

    def under(fx, fy):
        at = p.mapFromItem(view, QPointF(view.width() * fx, view.height() * fy))
        return at.x() / p.width(), at.y() / p.height()
    was = under(0.6, 0.4)
    wheel(r, view, 120, 0.6, 0.4)
    now = under(0.6, 0.4)
    assert abs(was[0] - now[0]) < 0.01 and abs(was[1] - now[1]) < 0.01
    r.key(K.Key_Z)


def test_from_the_table_all_pages_bad_pages_and_their_menus(r):  # noqa: F811
    for place in ("table", "allPages", "badPages"):
        act(r, place)
        QTest.qWait(80)
        if place != "badPages":                      # (nothing is wrong with this book: no page in front there)
            r.key(K.Key_Z)
            assert is_open(r), place
            r.key(K.Key_Escape)
            assert not is_open(r)
        r.key(K.Key_Escape)
    act(r, "allPages")
    r.b.workPagesVm.pick(7, False, False)
    r.key(K.Key_Menu)
    chosen(r, "pg:zoom")
    assert is_open(r) and box(r).property("page") == 7
    r.key(K.Key_Escape)


def test_z_typed_in_a_box_is_a_letter(r):  # noqa: F811
    r.key(K.Key_F2)
    r.key(K.Key_Z)
    assert not is_open(r)
    r.key(K.Key_Escape)


def test_the_line_of_a_part_is_placed_there(r):  # noqa: F811
    w = r.b.workVm
    w.newPart()
    assert wait_until(lambda: w.front["kind"] == "new", 5)
    r.key(K.Key_Z)
    page = w.front["page"]
    at = r.drawn("workZoomPaper")
    spot = at.mapToScene(QPointF(at.width() * 0.5, at.height() * 0.2)).toPoint()
    QTest.mouseClick(r.win, B.LeftButton, NONE, spot)
    QTest.qWait(80)
    assert is_open(r) and w.front["page"] == page and 0.12 < w.front["y"] < 0.28 and r.drawn("workZoomLine").isVisible()
    r.key(K.Key_Escape)
    assert not is_open(r) and w.front["kind"] == "new"                           # still being placed: Enter makes it, Esc lets it go
    r.key(K.Key_Escape)


def test_undo_works_from_there_and_another_book_closes_it(r):  # noqa: F811
    r.b.renameSection("Another name", "1")
    n = steps(r)
    r.key(K.Key_Z)
    r.key(K.Key_Z, CTRL)
    assert steps(r) != n and is_open(r)
    r.b.removeBook(0)
    assert wait_until(lambda: not is_open(r), 5)


def test_a_picture(r):  # noqa: F811
    out = Path(os.environ.get("SPLITPLUS_SHOTS", ""))
    if not os.environ.get("SPLITPLUS_SHOTS"):
        pytest.skip("only for looking at")
    r.key(K.Key_Z)
    QTest.qWait(900)
    r.win.grabWindow().save(str(out / "zoom.png"))
