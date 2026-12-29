"""History, By chapter, the join boxes, Help, About, the welcome card and the keys, joined to the new screens
(29 Dec 2026): how each opens and closes, that no key goes through to the book, and that the old boxes never open
beside the new ones. The real app, off-screen, made-up books (the window of test_work_window)."""
import pytest
from PySide6.QtCore import Q_ARG, QMetaObject, QObject, QUrl
from PySide6.QtTest import QTest

from tests.test_ui_wiring import TITLES, make_book, wait_until
from tests.test_work_home_window import e, home, up  # noqa: F401
from tests.test_work_places import panel, shot, steps, view
from tests.test_work_window import ALT, CTRL, K, NONE, SHIFT, _front, _plan, problems, r, real_window  # noqa: F401
from tests.test_work_window_review import opened


def act(w, what):
    QMetaObject.invokeMethod(view(w), "act", Q_ARG("QVariant", what))
    QTest.qWait(40)


def old_join_boxes(w):
    """The old screens' join boxes that are open."""
    return [o for o in w.win.findChildren(QObject) if o.metaObject().className().startswith(("JoinDialog", "JoinSetsDialog"))
            and o.property("visible")]


def more(w, what):
    w.click(w.drawn("workBarMore"))
    w.click(w.drawn("workEntry_" + what, w.get("workBarMenu").property("contentItem")))
    QTest.qWait(40)


# ---------------------------------------------------------------- History and By chapter

@pytest.mark.parametrize("key, name", [(K.Key_4, "history"), (K.Key_5, "bychapter")])
def test_a_library_place_opens_with_and_without_a_book_and_edits_nothing(e, key, name):  # noqa: F811
    e.key(key, CTRL)
    assert panel(e) == name and not e.shows("workHome") and e.win.property("workOn")
    e.key(K.Key_Escape)
    assert panel(e) == "" and e.shows("workHome")
    e.add()
    plan, front = _plan(e), _front(e)["key"]
    e.key(key, CTRL)
    assert panel(e) == name and not e.shows("workList") and not e.shows("workLarge")
    for k in (K.Key_Delete, K.Key_L, K.Key_J, K.Key_C, K.Key_P, K.Key_Right, K.Key_1, K.Key_Return, K.Key_R):
        e.key(k)
    assert _plan(e) == plan and steps(e) == 0 and panel(e) == name
    e.key(K.Key_1, CTRL)
    assert panel(e) == "" and _front(e)["key"] == front and e.has_keys()
    e.b.goToPlace.emit(4 if name == "history" else 5)
    QTest.qWait(40)
    assert panel(e) == name and e.win.property("workOn")
    e.b.goToPlace.emit(4 if name == "history" else 5)       # (again: it stays)
    QTest.qWait(40)
    assert panel(e) == name
    e.key(K.Key_G) if name == "history" else act(e, "allPages")
    assert panel(e) == "pages"


def test_a_book_exported_is_in_history_and_opens_again(e):  # noqa: F811
    e.add()
    done = []
    e.b.exportFinished.connect(lambda t, ok: done.append(ok))
    e.b.exportNow()
    assert wait_until(lambda: done, 60) and done == [True]
    QTest.qWait(60)
    e.key(K.Key_Escape)
    e.b.removeBook(0)
    QTest.qWait(40)
    more(e, "history")
    shot(e, "history")
    assert panel(e) == "history" and e.b.historyVm.count == 1
    e.key(K.Key_Return)
    assert wait_until(lambda: len(e.b._entries) == 1, 10) and panel(e) == ""


def test_undo_from_history_closes_it_first(r):  # noqa: F811
    s = opened(r, TITLES[1])
    r.key(K.Key_L)
    assert not s.included
    r.key(K.Key_4, CTRL)
    r.key(K.Key_Z, CTRL)
    assert panel(r) == "" and r.e.plan.sections[1].included


def test_the_folder_picker_of_by_chapter_and_its_result_in_one_box(r):  # noqa: F811
    r.key(K.Key_5, CTRL)
    r.key(K.Key_Escape)
    r.b.byChapter.finished.emit("2 chapter folders were written.", "")
    QTest.qWait(40)
    assert up(r, "bycResult") and not up(r, "chaptersResultDialog")
    plan = _plan(r)
    r.key(K.Key_Delete)                                    # nothing of the book under it
    assert _plan(r) == plan
    r.key(K.Key_Escape)
    QTest.qWait(40)
    assert not up(r, "bycResult") and r.has_keys()


# ---------------------------------------------------------------- joining

def test_join_opens_the_new_box_only_and_a_refusal_is_read_over_it(r, tmp_path):  # noqa: F811
    a, b = make_book(tmp_path / "x_P1.pdf", ["One"], 3), make_book(tmp_path / "x_P2.pdf", ["Two"], 3)
    n = len(r.b._entries)
    r.b.joinParts.open([QUrl.fromLocalFile(str(p)) for p in (a, b)])
    assert wait_until(lambda: up(r, "workJoin"), 10) and not old_join_boxes(r)
    QTest.qWait(300)
    r.b.message.emit("This is said while the box is open.")
    QTest.qWait(40)
    note = r.drawn("workNoticeText")
    assert note.property("text").startswith("This is said")
    shot(r, "join")
    plan = _plan(r)
    r.key(K.Key_L)
    r.key(K.Key_Escape)
    QTest.qWait(60)
    assert not up(r, "workJoin") and _plan(r) == plan and len(r.b._entries) == n and r.has_keys()
    r.b.joinParts.open([QUrl.fromLocalFile(str(p)) for p in (a, b)])      # built already: it opens again, once
    assert wait_until(lambda: up(r, "workJoin"), 10) and not old_join_boxes(r)
    r.key(K.Key_Escape)


def test_sets_in_a_folder_open_the_new_box_only(r, tmp_path):  # noqa: F811
    for p in ("y_P1", "y_P2"):
        make_book(tmp_path / f"{p}.pdf", [p], 3)
    r.b.joinSets.openFolder(QUrl.fromLocalFile(str(tmp_path)))
    assert wait_until(lambda: up(r, "workJoinSets"), 10) and not old_join_boxes(r)
    shot(r, "joinsets")
    wait_until(lambda: not r.b.joinSets.busy, 20)
    QTest.qWait(60)
    r.key(K.Key_Escape)
    QTest.qWait(60)
    assert not up(r, "workJoinSets") and r.has_keys()


def test_the_old_screens_keep_their_own_join_box(r, tmp_path):  # noqa: F811
    a, b = make_book(tmp_path / "z_P1.pdf", ["One"], 3), make_book(tmp_path / "z_P2.pdf", ["Two"], 3)
    r.key(K.Key_F12)
    r.b.joinParts.open([QUrl.fromLocalFile(str(p)) for p in (a, b)])
    try:
        assert wait_until(lambda: old_join_boxes(r), 10) and not up(r, "workJoin")
    finally:
        for o in old_join_boxes(r):
            QMetaObject.invokeMethod(o, "close")
        assert wait_until(lambda: not old_join_boxes(r), 5)
        r.gone()
        r.key(K.Key_F12)
    assert r.win.property("workOn")


# ---------------------------------------------------------------- Help

def test_help_about_welcome_and_keys(r):  # noqa: F811
    plan = _plan(r)
    more(r, "help")
    assert up(r, "workHelpBox") and r.win.property("workOn")
    r.key(K.Key_Escape)
    act(r, "about")
    assert up(r, "workAboutBox")
    r.key(K.Key_Escape)
    r.b.welcomeAsked.emit()
    QTest.qWait(40)
    assert up(r, "workWelcomeBox") and not up(r, "welcomeDialog")
    r.key(K.Key_Escape)
    r.key(K.Key_G)
    r.key(K.Key_F1)
    keys = r.get("workKeysBox")
    assert keys.property("visible") and keys.property("place") == "pages"
    r.key(K.Key_Escape)
    assert panel(r) == "pages"
    r.key(K.Key_Escape)
    assert _plan(r) == plan and r.has_keys()
