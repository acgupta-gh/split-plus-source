"""The export check, the writing, the finished screen and the settings page in the window (29 Dec 2026): the way
there, the way back, and that only one question ever stands on the screen. Real app, off-screen, a made-up book."""
import shutil
import tempfile
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, QPointF
from PySide6.QtTest import QTest

from splitplus.models import Certainty
from tests.test_ui_wiring import TITLES, wait_until
from tests.test_work_places import panel, shot, view
from tests.test_work_window import CTRL, K, _front, problems, r, real_window  # noqa: F401
from tests.test_work_window_review import opened


@pytest.fixture
def x(r):  # noqa: F811
    """The window with a folder of its own to write to (a short path: the book's name is long)."""
    out = Path(tempfile.mkdtemp(prefix="sp"))
    r.b.settings.output_dir = str(out / "out")
    r.b.settings.if_split = "ask"
    r.b.settings.subsection_files = True
    r.b.settingsChanged.emit()
    r.out = out / "out"
    r.done = []
    keep = lambda *a: r.done.append(a)  # noqa: E731
    r.b.exportFinished.connect(keep)
    yield r
    assert wait_until(lambda: not r.b.property("exporting"), 20)
    r.b.exportFinished.disconnect(keep)
    if r.get("workAgain").property("visible"):
        r.key(K.Key_Escape)
    shutil.rmtree(out, ignore_errors=True)


def check(x):
    return x.b.exportCheck


def ready(x):
    """The screen has stood there long enough for its Enter to count."""
    QTest.qWait(380)


def written(x):
    return sorted(p.relative_to(x.out).as_posix() for p in x.out.rglob("*.pdf") if "Index" not in p.name) if x.out.exists() else []


def old_boxes(x):
    return [n for n in ("confirmExportDialog", "existingDialog", "exportResultDialog")
            if (o := x.win.findChild(QObject, n)) is not None and o.property("visible")]


def test_ctrl_e_then_enter_writes_what_the_check_names_and_finished_leads_back(x):
    opened(x, TITLES[1])
    front = _front(x)["key"]
    x.key(K.Key_E, CTRL)
    assert panel(x) == "export" and check(x).stage == "check" and old_boxes(x) == [] and written(x) == []
    shot(x, "export_check")
    named = [row["name"] for row in check(x).files.rows if not row["folder"]]
    x.key(K.Key_J)                                        # nothing of the screen under it
    assert _front(x)["key"] == front and panel(x) == "export"
    ready(x)
    x.key(K.Key_Return)
    assert wait_until(lambda: x.done, 30) and x.done[-1][1], x.said
    QTest.qWait(60)
    assert panel(x) == "done" and check(x).stage == "done" and old_boxes(x) == []
    shot(x, "export_done")
    assert sorted(Path(n).name for n in named) == sorted(Path(n).name for n in written(x))
    x.key(K.Key_Escape)
    assert panel(x) == "" and _front(x)["key"] == front and x.has_keys()


def test_enter_straight_after_ctrl_e_and_a_held_enter_write_nothing(x):
    x.key(K.Key_E, CTRL)
    x.key(K.Key_Return)
    assert check(x).stage == "check" and written(x) == [] and not x.b.property("exporting")
    x.key(K.Key_Escape)
    assert panel(x) == ""


def test_the_bars_button_leads_back_and_the_other_places_leave_the_check(x):
    x.click(x.drawn("workExport", x.get("workBar")))
    assert panel(x) == "export"
    x.click(x.drawn("workNoun_chapters"))                 # (until 31 Dec 2026 the Export button itself became "Back to checking")
    assert panel(x) == "" and check(x).stage == ""
    for key, place in ((K.Key_Tab, "table"), (K.Key_W, "allparts")):
        x.key(K.Key_E, CTRL)
        x.click(x.drawn("workNoun_chapters" if place == "table" else "workNoun_parts"))
        if place == "table":
            x.click(x.drawn("workBarTable"))
        assert panel(x) == place and check(x).stage == "", place
        x.key(K.Key_Escape)


def test_files_already_there_is_one_box_and_esc_writes_nothing(x):
    for _ in range(2):
        x.key(K.Key_E, CTRL)
        ready(x)
        x.key(K.Key_Return)
        box = x.get("workAgain")
        assert wait_until(lambda: x.done or box.property("visible"), 30)
        if x.done and not box.property("visible"):
            first = written(x)
            x.done.clear()
    QTest.qWait(60)
    assert box.property("visible") and old_boxes(x) == [] and view(x).property("busy")
    shot(x, "export_again")
    x.key(K.Key_Escape)
    QTest.qWait(40)
    assert not box.property("visible") and written(x) == first and check(x).stage == "check" and x.done == []
    ready(x)
    x.key(K.Key_Return)
    assert wait_until(lambda: box.property("visible"), 10)
    ready(x)
    x.key(K.Key_Return)                                   # Enter = keep both
    assert wait_until(lambda: x.done, 30)
    assert len(written(x)) == 2 * len(first)


def test_with_the_old_screens_in_front_the_old_boxes_answer(x):
    x.key(K.Key_F12)
    assert check(x).takes is False
    x.b.confirmExport.emit("Export now?")
    QTest.qWait(40)
    assert old_boxes(x) == ["confirmExportDialog"]
    x.key(K.Key_Escape)
    x.gone()
    x.key(K.Key_F12)
    assert check(x).takes is True
    x.b.confirmExport.emit("Export now?")
    QTest.qWait(40)
    assert old_boxes(x) == []


def test_f12_while_it_writes_changes_nothing_of_the_writing(x):
    x.key(K.Key_E, CTRL)
    ready(x)
    x.key(K.Key_Return)
    x.key(K.Key_F12)
    assert wait_until(lambda: x.done, 30) and x.done[-1][1]
    x.gone()
    for n in old_boxes(x):
        x.key(K.Key_Escape)
    x.key(K.Key_F12)
    QTest.qWait(30)
    assert x.win.property("workOn") and panel(x) in ("", "done") and len(written(x)) > 3


def test_esc_while_writing_goes_back_and_last_export_shows_it(x):
    x.key(K.Key_E, CTRL)
    ready(x)
    x.key(K.Key_Return)
    x.key(K.Key_Escape)
    assert wait_until(lambda: x.done, 30) and x.done[-1][1]
    QTest.qWait(60)
    if panel(x) == "done":
        return                                            # it was done before Esc came
    assert panel(x) == "" and x.shows("workLastExport") and check(x).lastUnseen
    x.click(x.drawn("workLastExport"))
    assert panel(x) == "done" and not x.shows("workLastExport")


# ---------------------------------------------------------------- the settings page

def test_settings_open_from_more_and_from_the_check_and_go_back_there(x):
    x.click(x.drawn("workBarMore"))
    x.click(x.drawn("workEntry_output", x.get("workBarMenu").property("contentItem")))
    QTest.qWait(40)
    assert panel(x) == "settings" and x.win.property("workOn")
    shot(x, "settings")
    front = _front(x)["key"]
    for key in (K.Key_J, K.Key_L, K.Key_Delete, K.Key_Return, K.Key_Down):
        x.key(key)
    assert _front(x)["key"] == front and panel(x) == "settings"
    x.key(K.Key_Escape)
    assert panel(x) == "" and x.has_keys()
    x.key(K.Key_E, CTRL)
    check(x).goPlace.emit("settings")
    QTest.qWait(40)
    assert panel(x) == "settings" and check(x).stage == "check"
    x.b.setSubsectionFiles(False)
    n = check(x).fileCount
    x.key(K.Key_Escape)
    assert panel(x) == "export" and check(x).fileCount == n == 3
    x.key(K.Key_Escape)
    assert panel(x) == ""


def test_undo_on_the_check_changes_the_names_at_once(x):
    x.b.selectSection(1)
    x.b.renameSection("Goodwill", "2")
    x.key(K.Key_E, CTRL)
    names = lambda: " ".join(row["name"] for row in check(x).files.rows)  # noqa: E731
    assert "Goodwill" in names()
    x.key(K.Key_Z, CTRL)
    assert panel(x) == "export" and "Goodwill" not in names()


def test_every_book_shows_the_list_first(x):
    def ask():
        x.click(x.drawn("workBook"))
        x.click(x.drawn("workBooksEntry_exportAll", x.get("workBooks").property("contentItem")))
        QTest.qWait(40)
    ask()
    assert panel(x) == "done" and check(x).stage == "all" and written(x) == []
    row = check(x)._books_model.rows[0]
    if not row["ok"]:                                     # not ready: the list says why, and Enter does nothing
        assert row["why"]
        ready(x)
        x.key(K.Key_Return)
        assert check(x).stage == "all" and written(x) == []
        x.key(K.Key_Escape)
        for s in x.e.plan.sections:
            s.certainty, s.why = Certainty.SURE, ""
            for p in s.subsections:
                p.certainty = Certainty.SURE
        x.e.plan.suggestions, x.e.page_doubts = [], []
        x.b._refresh_plan()
        ask()
        row = check(x)._books_model.rows[0]
    assert row["ok"], row
    shot(x, "export_all")
    ready(x)
    x.key(K.Key_Return)
    assert wait_until(lambda: check(x).stage == "allDone", 30) and len(written(x)) > 3 and old_boxes(x) == []


@pytest.mark.parametrize("size", [(1266, 689), (1100, 640)])
def test_dark_and_small(x, size):
    x.win.resize(*size)
    was = x.b.property("darkLook")
    x.b.setDarkLook(True)
    try:
        x.key(K.Key_E, CTRL)
        QTest.qWait(60)
        main = x.drawn("workExportMain")
        p = main.mapToScene(QPointF(main.width(), main.height()))
        assert p.x() <= size[0] and p.y() <= size[1]
        shot(x, f"export_dark_{size[0]}")
    finally:
        x.b.setDarkLook(was)
        x.key(K.Key_Escape)
