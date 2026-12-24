"""2.10 "one notice bar": the up to five banners over the chapter list are ONE bar of fixed
height that shows one notice at a time (problem, chapters do not add up, join suggestion,
learned, parts), with "1 of 3" and < > when there are several. Off-screen."""
import copy
import os
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtCore import QObject, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.library.learned import Learned  # noqa: E402
from splitplus.models import ListedChapter  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from tests.test_menus import _click, _find, _opened, _press  # noqa: E402
from tests.test_ui_wiring import _sure_book, make_backend, own_appdata, qapp, wait_until  # noqa: E402,F401


@pytest.fixture
def opened(qapp, make_backend, tmp_path):  # noqa: F811
    """A book whose plan is missing chapter 2 (the "do not add up" notice), in the window."""
    bad = []
    qInstallMessageHandler(lambda t, c, m: bad.append(m) if t != QtMsgType.QtDebugMsg and "qml" in m.lower() else None)
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    win.resize(1266, 689)
    e = _sure_book(b, tmp_path / "a.pdf")
    assert wait_until(lambda: not e.parts_running)
    n = [s.start_page for s in e.plan.sections]
    e.plan.listed = [ListedChapter(str(i), s.title, f"{i}.1 - {i}.9", s.start_page, s.page_count)
                     for i, s in enumerate(e.plan.sections, 1)]
    e.plan.listed[1].page = None
    del e.plan.sections[1]
    e.plan.sections[0].end_page = n[2] - 1
    for s, no in zip(e.plan.sections, (1, 3)):
        s.number = str(no)
    b._refresh_plan()
    QTest.qWait(100)
    yield win, b, e
    qInstallMessageHandler(None)
    engine.deleteLater()
    assert bad == []


def _bar(win):
    return _find(win.contentItem(), "noticeBar")


def _shown(win, name):
    it = _find(_bar(win), name)
    return it is not None and it.isVisible()


def _counter(win):
    return _find(_bar(win), "noticeCounter").property("text")


def _add_learned(b, e):
    e.learned = Learned(changes=["p. 3 -> p. 4", "p. 9 -> p. 10"], origin="book")
    e.engine_plan = (copy.deepcopy(e.plan.sections), [])
    b.stateChanged.emit()
    QTest.qWait(60)


def _add_join(b):
    b._join_suggest = ["a_P1.pdf", "a_P2.pdf"]
    b.stateChanged.emit()
    QTest.qWait(60)


def _add_problem(b, e):
    e.plan.sections[-1].end_page = e.plan.page_count + 5
    b._refresh_plan()
    QTest.qWait(60)


def test_no_notice_no_bar_and_the_list_does_not_jump(opened):
    win, b, e = opened
    bar = _bar(win)
    lst = _find(win.contentItem(), "planList")

    def top():
        return lst.mapToScene(lst.boundingRect().topLeft()).y()

    assert b.mismatchText and bar.isVisible()
    e.plan.listed = []                                             # no notice left: no bar, no room taken
    b._refresh_plan()
    QTest.qWait(60)
    assert b.mismatchText == "" and not bar.isVisible()
    clear = top()
    _add_join(b)
    one = top()
    assert one > clear                                             # the bar takes its room...
    _add_learned(b, e)
    ys = [top()]
    _press(_find(bar, "noticeNext"))
    ys.append(top())
    assert ys == [one, one], ys                                    # ...and the same room for 1 or 2 notices
    assert bar.property("height") == 44


def test_one_at_a_time_in_order_of_importance_and_the_arrows_reach_each(opened):          # check 1
    win, b, e = opened
    assert _shown(win, "mismatchBar") and not _shown(win, "noticeCounter")      # one notice: no pager
    _add_join(b)
    _add_learned(b, e)
    assert _counter(win) == "1 of 3" and _shown(win, "mismatchBar")             # mismatch before join, learned
    nxt, prev = _find(_bar(win), "noticeNext"), _find(_bar(win), "noticePrevious")
    _press(nxt)
    assert _counter(win) == "2 of 3" and _shown(win, "joinSuggestBar") and not _shown(win, "mismatchBar")
    _press(nxt)
    assert _counter(win) == "3 of 3" and _shown(win, "learnedBar")
    _press(nxt)
    assert _counter(win) == "1 of 3" and _shown(win, "mismatchBar")             # round again
    _press(prev)
    assert _counter(win) == "3 of 3" and _shown(win, "learnedBar")
    b.stateChanged.emit()                                                       # a refresh: he stays where he is
    QTest.qWait(60)
    assert _counter(win) == "3 of 3" and _shown(win, "learnedBar")
    _add_problem(b, e)                          # a problem turns up: it comes to the front, not hidden behind
    assert b.problem and _counter(win) == "1 of 4" and _shown(win, "problemNotice")


def test_a_problem_comes_first_and_the_parts_line_last(opened, tmp_path):
    win, b, e = opened
    _add_problem(b, e)
    _add_join(b)
    _add_learned(b, e)
    e.join = SimpleNamespace(parts=["a_P1.pdf", "a_P2.pdf"])
    b.stateChanged.emit()
    QTest.qWait(60)
    assert b.problem and b.bookPartsText
    seen = []
    for _ in range(5):
        seen.append(next(n for n in ("problemNotice", "mismatchBar", "joinSuggestBar", "learnedBar", "partsNotice")
                         if _shown(win, n)))
        _press(_find(_bar(win), "noticeNext"))
    assert seen == ["problemNotice", "mismatchBar", "joinSuggestBar", "learnedBar", "partsNotice"], seen
    assert _counter(win) == "1 of 5"
    e.join = None


def test_the_buttons_still_do_what_they_did(opened):                                   # checks 2 and 3
    win, b, e = opened
    t = b.chapterTable
    _press(_find(_bar(win), "mismatchTableButton"))                  # opens the chapter table
    assert t.isOpen
    t.close()
    QTest.qWait(250)
    _add_join(b)
    _press(_find(_bar(win), "noticeNext"))
    assert _shown(win, "joinSuggestBar")
    _press(_find(_bar(win), "joinSuggestNo"))                        # "Not parts": gone, not offered again
    assert b.joinSuggestion == "" and not _shown(win, "joinSuggestBar")


def test_undo_learned_button_goes_back_to_the_engines_plan(opened):
    win, b, e = opened
    e.plan.listed = []                                               # only the learned notice
    _add_learned(b, e)
    assert _shown(win, "learnedBar")
    e.plan.sections[0].title = "Changed by learning"
    _press(_find(_bar(win), "undoLearnedButton"))
    assert e.plan.sections[0].title != "Changed by learning"


def test_right_click_offers_the_notice_buttons_and_next_previous(opened):                    # check 4
    win, b, e = opened
    _add_join(b)
    bar = _bar(win)
    menu = win.findChild(QObject, "noticeMenu")
    _click(win, bar, at=(40, 20))
    assert _opened(menu)
    vis = {n: _find(menu.property("contentItem"), n) for n in
           ("noticeMenuTable", "noticeMenuJoin", "noticeMenuNext", "noticeMenuPrevious")}
    assert vis["noticeMenuTable"] is not None and vis["noticeMenuTable"].isVisible()      # mismatch is up
    assert not vis["noticeMenuJoin"].isVisible()
    _press(vis["noticeMenuNext"])
    assert _counter(win) == "2 of 2" and _shown(win, "joinSuggestBar")
    _click(win, bar, at=(40, 20))
    assert _opened(menu) and _find(menu.property("contentItem"), "noticeMenuNotParts").isVisible()
    _press(_find(menu.property("contentItem"), "noticeMenuPrevious"))
    assert _counter(win) == "1 of 2" and _shown(win, "mismatchBar")


def test_the_bar_changes_nothing_by_itself(opened):                                       # check 5
    win, b, e = opened
    edits, undo, plan = e.edits, b.undoText, copy.deepcopy(e.plan.sections)
    _add_join(b)
    for _ in range(3):
        _press(_find(_bar(win), "noticeNext"))
    assert e.edits == edits and b.undoText == undo and e.plan.sections == plan


def test_the_look_at_1266_by_689_with_two_notices(opened):
    win, b, e = opened
    _add_join(b)
    QTest.qWait(300)
    out = Path(os.environ.get("NOTICE_SHOT", ""))
    if str(out):
        win.grabWindow().save(str(out))
    assert _counter(win) == "1 of 2"


@pytest.mark.parametrize("size", [(1100, 640), (1266, 689)])
def test_a_long_message_stays_inside_the_window_and_long_enough_to_read(opened, size):
    """It ran off the right edge, page numbers and all, and was gone after 4.5 s (24 Dec 2026)."""
    win, b, _e = opened
    win.resize(*size)
    toast, timer = win.findChild(QObject, "toast"), win.findChild(QObject, "toastTimer")
    b.message.emit("Done. Ctrl+Z undoes it.")
    QTest.qWait(60)
    assert timer.property("interval") == 4500
    b.message.emit("A chapter now ends on page 6; the next one starts on page 7. Ctrl+Z undoes it. " * 3)
    assert wait_until(lambda: toast.property("visible") and toast.property("height") > 60)
    left, width = toast.property("x"), toast.property("width")
    assert left >= 180 and left + width <= size[0], (left, width)       # right of the left panel, inside the window
    assert timer.property("interval") >= 10000
