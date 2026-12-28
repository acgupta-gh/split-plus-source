"""28 Dec 2026, seen while the redesign was measured: Review's notice covered "Yes", no key moved
a part line, the chapter could not be named by key while a part was picked, and Enter in "Split
this chapter" did not split. Off-screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QObject, QRectF, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from tests.test_menus import _find  # noqa: E402
from tests.test_review_screen import _state, window  # noqa: E402,F401
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: E402,F401

SHIFT, CTRL = Qt.KeyboardModifier.ShiftModifier, Qt.KeyboardModifier.ControlModifier
K = Qt.Key


def _rect(win, item):
    return item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))


def test_a_notice_in_review_covers_no_button(window):  # noqa: F811
    win, b, e, view = window
    b.partsVm.openFor(1)
    QTest.qWait(200)
    toast = win.findChild(QObject, "toast")
    names = ("reviewAccept", "reviewReject", "reviewNext", "reviewPrevious", "reviewEarlier", "reviewLater",
             "partsDone", "partsCancel", "reviewMore")
    seen = 0
    for w, h in ((1266, 689), (1100, 640)):
        win.resize(w, h)
        for text in ("Chapter 2 now starts on page 14.", "A long notice about this chapter. " * 9):
            b.message.emit(text)
            QTest.qWait(250)
            assert toast.property("visible")
            r = QRectF(toast.property("x"), toast.property("y"), toast.property("width"), toast.property("height"))
            for n in names:
                it = _find(view, n)
                if it is not None and it.isVisible():
                    seen += 1
                    assert not r.intersects(_rect(win, it)), (n, w, h, len(text))
            toast.setProperty("visible", False)
            QTest.qWait(50)
    assert seen >= 28                                                    # the question's buttons were there


def test_shift_up_and_down_move_the_picked_line_by_one_white_space(window):  # noqa: F811
    win, b, e, view = window
    ed, s = b.partsVm, e.plan.sections[0]
    s.subsections.clear()
    b._refresh_plan()
    ed.openFor(0)
    QTest.qWait(200)
    ed.place(1, 0.4)
    (sub,) = s.subsections
    stops, first = ed._stops(1), sub.start_y
    assert len(stops) > 3 and first in stops
    before, i = _state(e), stops.index(first)
    QTest.keyClick(win, K.Key_Down, SHIFT)
    assert (sub.start_page, sub.start_y) == (1, stops[i + 1]) and ed.selectedKey == 0
    QTest.keyClick(win, K.Key_Z, CTRL)                                   # one press = one Undo step
    assert _state(e) == before
    ed.select(0)
    sub = e.plan.sections[0].subsections[0]                             # (Undo puts copies back)
    QTest.keyClick(win, K.Key_Up, SHIFT)
    assert sub.start_y == stops[i - 1]
    while sub.start_page == 1:                                           # over the foot: the top of the next page
        was = sub.start_y
        QTest.keyClick(win, K.Key_Down, SHIFT)
        assert (sub.start_page, sub.start_y) > (1, was)
    assert (sub.start_page, sub.start_y) == (2, 0.0)
    QTest.keyClick(win, K.Key_Up, SHIFT)                                 # and back to the last space of page 1
    assert (sub.start_page, sub.start_y) == (1, stops[-1])


def test_a_line_cannot_leave_its_chapter_by_key(window):  # noqa: F811
    win, b, e, view = window
    ed, s, said = b.partsVm, e.plan.sections[0], []
    b.message.connect(said.append)
    s.subsections.clear()
    b._refresh_plan()
    ed.openFor(0)
    QTest.qWait(150)
    ed.place(1, 0.4)
    (sub,) = s.subsections
    for key, n in ((K.Key_Up, 80), (K.Key_Down, 1500)):
        for _ in range(n):
            was, count = (sub.start_page, sub.start_y), len(said)
            QTest.keyClick(win, key, SHIFT)
            assert (s.start_page, 0.0) < (sub.start_page, sub.start_y) and sub.start_page <= s.end_page
            if (sub.start_page, sub.start_y) == was:
                assert len(said) > count                                 # it says why it stopped
                break
        else:
            raise AssertionError("the line never stopped")
    ed.select(-1)
    before = _state(e)
    QTest.keyClick(win, K.Key_Down, SHIFT)
    assert _state(e) == before and "Left and Right" in said[-1]


def test_shift_f2_names_the_chapter_while_a_part_is_picked(window):  # noqa: F811
    win, b, e, view = window
    b.partsVm.openFor(0)
    QTest.qWait(200)
    b.partsVm.place(1, 0.4)
    assert b.partsVm.selectedKey == 0
    QTest.keyClick(win, K.Key_F2, SHIFT)
    QTest.qWait(50)
    assert win.findChild(QObject, "reviewTitle").property("activeFocus")
    QTest.keyClick(win, K.Key_Escape)
    QTest.qWait(50)
    QTest.keyClick(win, K.Key_F2)                                        # F2 alone: the part, as before
    QTest.qWait(50)
    assert win.findChild(QObject, "partNameField").property("activeFocus")


def test_enter_splits_at_the_page_typed(window):  # noqa: F811
    win, b, e, view = window
    b.selectSection(1)
    s = e.plan.sections[1]
    first, last, n, before = s.start_page, s.end_page, len(e.plan.sections), _state(e)
    dialog, spin = win.findChild(QObject, "splitDialog"), win.findChild(QObject, "splitSpin")

    def shown():
        dialog.open()
        QTest.qWait(400)
        assert spin.property("activeFocus")
        return spin.property("contentItem")

    shown().setProperty("text", str(last + 500))                         # not a page of it: put right, not split
    QTest.keyClick(win, K.Key_Return)
    QTest.qWait(100)
    assert dialog.property("visible") and spin.property("value") == last and _state(e) == before
    QTest.keyClick(win, K.Key_Escape)
    QTest.qWait(400)
    assert not dialog.property("visible") and _state(e) == before
    shown().setProperty("text", str(first + 3))
    QTest.keyClick(win, K.Key_Return)
    QTest.qWait(400)
    assert not dialog.property("visible") and len(e.plan.sections) == n + 1
    assert e.plan.sections[2].start_page == first + 3
    b.undoEdit()
    assert _state(e) == before
