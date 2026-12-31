"""The window around the new screens (29 Dec 2026): closing while files are made, no menu past the edge, the questions
before something is lost, the welcome on a first start, every place once without a fault. The closing tests are the old
screens' own (test_round2_screen), run again with the new screens in front."""
import inspect

import pytest
from PySide6.QtCore import QMetaObject, QObject, QPointF
from PySide6.QtTest import QTest

from splitplus.ui.settings import Settings
from tests import test_round2_screen as closing
from tests.test_ui_wiring import ready, wait_until
from tests.test_work_home_window import e, up  # noqa: F401
from tests.test_work_library_window import more
from tests.test_work_places import panel, steps, view
from tests.test_work_window import (CTRL, K, NONE, SHIFT, Window, _clean, _front, _plan, problems, r,  # noqa: F401
                                    real_window)
from tests.test_work_window_review import opened


@pytest.fixture
def screen(tmp_path, problems, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    problems.clear()
    w = Window(tmp_path)
    w.win.setProperty("newScreen", True)
    QTest.qWait(200)
    assert w.win.property("workOn")
    yield w.win, w.b
    w.win.setProperty("closeConfirmed", True)
    w.win.setProperty("visible", False)
    w.shut()
    assert problems == []


@pytest.mark.parametrize("name", [
    "test_closing_during_a_join_of_sets_asks_and_keep_working_goes_on",
    "test_stop_and_close_keeps_the_finished_set_and_leaves_nothing_half_made",
    "test_closing_during_join_pdfs_asks",
    "test_closing_during_a_by_chapter_copy_asks_and_finished_copies_stay_on_record",
    "test_closing_during_a_by_chapter_join_asks",
    "test_one_question_for_an_export_a_join_and_changes_that_cannot_be_kept",
    "test_an_export_alone_and_changes_alone_ask_as_before",
    "test_changes_made_unkeepable_after_the_question_are_still_asked_about",
    "test_matching_or_reading_a_folder_does_not_ask_and_an_update_closes_it"])
def test_closing_asks_as_with_the_old_screens(name, screen, tmp_path, monkeypatch):
    test, has = getattr(closing, name), dict(screen=screen, tmp_path=tmp_path, monkeypatch=monkeypatch)
    test(**{p: has[p] for p in inspect.signature(test).parameters})


# ---------------------------------------------------------------- questions before something is lost

def test_ctrl_w_and_f5_ask_when_changes_would_be_lost(r):  # noqa: F811
    s = opened(r, r.e.plan.sections[1].title)
    r.key(K.Key_L)
    assert not s.included and steps(r) == 1
    for key, mod, name in ((K.Key_W, CTRL, "workRemoveBox"), (K.Key_F5, NONE, "workAgainBox")):
        r.key(key, mod)
        QTest.qWait(60)
        box = r.get(name)
        assert box.property("visible"), name
        if name == "workRemoveBox":
            assert box.property("main") == "Keep it" and not up(r, "removeDialog")      # one question, not two
        r.key(K.Key_J)                                       # (nothing goes through it)
        r.key(K.Key_Escape)
        r.gone()
        assert r.b._entries == [r.e] and steps(r) == 1 and ready(r.b, r.e) and r.has_keys(), name


# ---------------------------------------------------------------- what is drawn

def _inside(w, item):
    a = item.mapToScene(QPointF(0, 0))
    b = item.mapToScene(QPointF(item.width(), item.height()))
    return a.x() >= 0 and a.y() >= 0 and b.x() <= w.win.width() + .5 and b.y() <= w.win.height() + .5


@pytest.mark.parametrize("size", [(1266, 689), (1100, 640)])
def test_no_menu_opens_past_the_windows_edge(r, size):  # noqa: F811
    r.win.resize(*size)
    QTest.qWait(80)
    menus = [o for o in r.win.findChildren(QObject) if o.metaObject().className().startswith("WorkMenu")]
    assert len(menus) >= 2
    entries = [dict(id=f"x{i}", text=f"An entry of this menu, number {i}", keys="Ctrl+E", on=True) for i in range(14)]
    seen, parent = 0, view(r)
    for m in menus:
        for x, y in ((0, 0), (parent.width() - 1, 0), (0, parent.height() - 1), (parent.width() - 1, parent.height() - 1)):
            QMetaObject.invokeMethod(m, "show", *[_arg(v) for v in (entries, parent, x, y)])
            assert wait_until(lambda: m.property("visible"), 3), (m.objectName(), x, y)
            QTest.qWait(30)
            assert _inside(r, m.property("contentItem")), (m.objectName(), x, y)
            seen += 1
            QMetaObject.invokeMethod(m, "close")
            assert wait_until(lambda: not m.property("visible"), 3)
    assert seen >= 8
    r.win.resize(1266, 689)


def _arg(v):
    from PySide6.QtCore import Q_ARG
    return Q_ARG("QVariant", v)


def test_every_place_once_and_back_without_a_fault(r):  # noqa: F811
    front = _front(r)["key"]                                  # (`r` itself fails on any fault the window reports)
    for what, where in (("table", "table"), ("allParts", "allparts"), ("kindPages", "kinds"), ("allPages", "pages"), ("badPages", "bad"), ("fixed", "bad"),
                        ("history", "history"), ("byChapter", "bychapter"), ("export", "export"), ("output", "settings")):
        QMetaObject.invokeMethod(view(r), "act", _arg(what))
        QTest.qWait(60)
        assert panel(r) == where, what
        for _ in range(3):
            if panel(r):
                r.key(K.Key_Escape)
                QTest.qWait(30)
        assert panel(r) == "" and _front(r)["key"] == front and r.has_keys(), what
    assert steps(r) == 0


def test_the_menu_and_the_start_page_hold_what_more_had(r):  # noqa: F811
    """Until 31 Dec 2026 all of it stood under "More": the jobs are on the start page now, the rest in the menu."""
    r.click(r.drawn("workBarMore"))
    content = r.get("workBarMenu").property("contentItem")
    for name in ("history", "openFolder", "output", "dark", "keys", "help", "oldScreens"):
        assert r.drawn("workEntry_" + name, content).isEnabled(), name
    r.key(K.Key_Escape)
    r.click(r.drawn("workStartPage"))
    QTest.qWait(40)
    for name in ("byChapter", "joinParts", "joinSets", "splitChapterFile"):
        assert r.drawn("workJob_" + name).isEnabled(), name
    r.key(K.Key_Escape)
    r.key(K.Key_6, CTRL)                                    # "What was checked and fixed": a view of Pages
    assert panel(r) == "bad" and r.shows("workBad")
    r.key(K.Key_Escape)


def test_a_long_message_is_whole_and_stays_long_enough(r):  # noqa: F811
    r.b.message.emit("A chapter now ends on page 6; the next one starts on page 7. Ctrl+Z undoes it. " * 3)
    QTest.qWait(80)
    note = r.drawn("workNoticeText")
    assert _inside(r, note) and not note.property("truncated") and note.property("lineCount") >= 2
    QTest.qWait(4600)
    assert r.shows("workNoticeText")                           # (a short one is gone after 4.5 s)


def test_the_places_are_built_when_they_are_opened(e):  # noqa: F811
    places = ["workTablePlace", "workKindsPlace", "workPagesPlace", "workBadPlace", "workExportPlace", "workSettingsPlace",
              "workHistoryPlace", "workByChapterPlace"]
    assert [p for p in places if e.get(p).property("active")] == []
    e.key(K.Key_4, CTRL)
    assert panel(e) == "history" and [p for p in places if e.get(p).property("active")] == ["workHistoryPlace"]


def test_the_welcome_opens_by_itself_on_a_first_start_only(tmp_path, problems, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    problems.clear()
    w = Window(tmp_path)
    try:
        w.b._real_app = True                                   # as on a fresh PC
        assert w.b.welcomeDue
        w.win.setProperty("newScreen", True)
        assert wait_until(lambda: up(w, "workWelcomeBox"), 10) and not up(w, "welcomeDialog")
        w.key(K.Key_Escape)
        QTest.qWait(300)
        assert not up(w, "workWelcomeBox") and not w.b.welcomeDue
        assert Settings.load(tmp_path / "settings.json").welcome_seen is True
    finally:
        _clean(w, problems)
        w.shut()
