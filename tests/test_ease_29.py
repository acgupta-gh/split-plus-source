"""Five ease-of-use findings of the 2.9 audit (T1, T2, T3, T5, T6): text boxes with an outline, the
By chapter hint, the chapter panel at the smallest window, one name per job, and the History row.
Off-screen; nothing on his screen."""
import os
import re
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtCore import QMetaObject, QObject, QPointF, Qt, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtQml import QQmlProperty  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.library import Library  # noqa: E402
from splitplus.library.duplicates import DupKind, DuplicateInfo  # noqa: E402
from splitplus.library.history import SplitRecord  # noqa: E402
from splitplus.models import BookMode, Certainty, SectionKind  # noqa: E402
from splitplus.ui.books import BookState  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from splitplus.ui.terms import WORDS  # noqa: E402
from tests.test_chapters import fake_book  # noqa: E402
from tests.test_menus import _click, _find  # noqa: E402
from tests.test_ui_wiring import (make_backend, make_book, own_appdata, qapp, ready,  # noqa: E402,F401
                                  wait_until)

QML = Path(__file__).resolve().parents[1] / "splitplus" / "ui" / "qml"
LEFT = Qt.MouseButton.LeftButton


def _src(name):
    return (QML / name).read_text(encoding="utf-8")


@pytest.fixture
def window(qapp, make_backend, tmp_path):  # noqa: F811
    problems: list[str] = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)

    qInstallMessageHandler(handler)
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    win.resize(1266, 689)
    QTest.qWait(200)
    yield win, b, tmp_path
    qInstallMessageHandler(None)
    engine.deleteLater()
    assert problems == []


def _book(b, tmp_path, doubt=True):
    (e,) = b.add_paths([make_book(tmp_path / "Physics.pdf")])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    if doubt:
        e.plan.sections[1].certainty = Certainty.CHECK
        e.plan.sections[1].why = "A heading suggests a start here, but the page before looks like part of it."
    b._refresh_plan()
    QTest.qWait(150)
    return e


def _right(item):
    return item.mapToScene(QPointF(item.property("width"), 0)).x()


def _left(item):
    return item.mapToScene(QPointF(0, 0)).x()


def _texts(item, out):
    for c in item.childItems():
        if c.isVisible():
            t = c.property("text")
            if isinstance(t, str) and t:
                out.append(t)
            _texts(c, out)
    return out


def _all_with_text(item, text, out):
    for c in item.childItems():
        if c.isVisible() and c.property("text") == text and c.property("height") > 15:
            out.append(c)                       # the button; not the text drawn inside it
        else:
            _all_with_text(c, text, out)
    return out


# ---------------------------------------------------------------- T1: one text box, with an outline

def test_t1_the_four_boxes_are_the_shared_box_with_an_outline():
    box = _src("TextBox.qml")
    assert "border.width: 1" in box and "Theme.fieldEdge" in box        # an outline, light and dark
    for name in ("JoinDialog.qml", "JoinSetsDialog.qml", "ChaptersView.qml"):
        assert not re.search(r"^\s*TextField \{", _src(name), re.M), name
        assert re.search(r"^\s*TextBox \{", _src(name), re.M), name
    split = _src("Main.qml")
    assert 'id: splitDialog' in split and "border.width: 1" in split[split.index("id: splitSpin"):][:900]


def test_t1_the_subject_box_and_the_split_page_box_have_a_visible_border(window):
    win, b, tmp = window
    win.setProperty("view", 5)
    QTest.qWait(200)
    subject = win.findChild(QObject, "chaptersSubject")
    assert subject is not None and subject.property("isTextBox") is True
    bg = subject.property("background")
    assert QQmlProperty(bg, "border.width").read() > 0
    spin = win.findChild(QObject, "splitSpin")
    assert QQmlProperty(spin.property("background"), "border.width").read() > 0


# ---------------------------------------------------------------- T2: By chapter says why it waits

@pytest.fixture
def by_chapter(qapp, make_backend, tmp_path):  # noqa: F811
    books = tmp_path / "books"
    lib = Library.open(tmp_path / "library.json")
    for i, name in enumerate(("12A_WB_TB_ABC_2025-26_3", "12A_WB_QB_PQR_2")):
        f = fake_book(books, name, [(1, "Goodwill"), (2, "Admission of a Partner")], fp="1:" + name,
                      source=f"{name}.pdf")
        lib.records.append(SplitRecord("1:" + name, str(books / f"{name}.pdf"), str(f),
                                       f"2026-12-0{i + 1}T10:00:00", 3))
    b = make_backend(library=lib, chapter_maps_path=tmp_path / "maps.json")
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    win.resize(1266, 689)
    vm = b.byChapter
    vm.refresh()
    assert wait_until(lambda: not vm.busy)
    vm.toggleBook(0)
    vm.toggleBook(1)
    win.setProperty("view", 5)
    QTest.qWait(250)
    yield win, vm
    engine.deleteLater()


def test_t2_match_with_no_subject_is_off_and_says_why(by_chapter):
    win, vm = by_chapter
    field = win.findChild(QObject, "chaptersSubject")
    button, hint = win.findChild(QObject, "chaptersMatch"), win.findChild(QObject, "chaptersHint")
    assert vm.chosenCount == 2 and field.property("text") == "12A"
    assert button.property("enabled") and "subject first" not in hint.property("text")
    field.setProperty("text", "")                    # he clears the box
    QTest.qWait(120)
    assert not button.property("enabled")
    assert "Type a subject first" in hint.property("text")
    field.setProperty("text", "Physics 11")
    QTest.qWait(120)
    assert button.property("enabled") and "subject first" not in hint.property("text")


# ---------------------------------------------------------------- T3: the chapter panel at 1100x640

def test_t3_every_button_of_the_chapter_panel_is_inside_it_at_both_sizes(window):
    win, b, tmp = window
    _book(b, tmp)
    b.selectSection(1)
    QTest.qWait(150)
    for size in ((1266, 689), (1100, 640)):
        win.resize(*size)
        QTest.qWait(250)
        panel = win.findChild(QObject, "sectionDetail")
        assert panel.isVisible()
        edge = _right(panel)
        buttons = [_find(panel, "joinBeforeButton"), _find(panel, "looksRightButton")]
        buttons += _all_with_text(panel, "Leave out", [])[:1]
        buttons += _all_with_text(panel, "1 page later", [])
        buttons += _all_with_text(panel, "1 page earlier", [])
        assert len(buttons) == 7 and all(x is not None and x.isVisible() for x in buttons), size
        for x in buttons:
            assert _left(x) >= _left(panel) and _right(x) <= edge + 1, (size, x.property("text"), _right(x), edge)
        assert edge <= size[0], size


# ---------------------------------------------------------------- T5: one name per job

def test_t5_the_names_come_from_one_place_and_the_old_ones_are_gone():
    assert WORDS == {"review": "Review", "needs": "Questions", "next": "Next question",
                     "fixed": "Auto fixes", "rescan": "Bad pages", "check": "?", "checkTip": "Not sure: please look"}
    shown = "".join(_src(n) for n in ("Ribbon.qml", "StepBar.qml", "NeedsView.qml", "Sidebar.qml"))
    for old in ("Review chapters", "One at a time", "Next to check", "Answer the questions", "Review one at a time",
                " to check\"", "to answer", "Re-analyse", "Analyse again"):
        assert old not in shown, old


def test_t5_the_screens_use_those_words(window):
    win, b, tmp = window
    _book(b, tmp)
    assert win.findChild(QObject, "ribbonReview").property("text") == WORDS["review"]
    assert win.findChild(QObject, "stepReview").property("text") == WORDS["review"] + " (F9)"
    assert win.findChild(QObject, "stepQuestions").property("text") == WORDS["needs"] + ": 3"
    win.setProperty("view", 1)
    QTest.qWait(200)
    assert win.findChild(QObject, "needReview").property("text") == WORDS["review"]


def test_t5_a_paper_book_never_says_chapters_on_its_bar(window):
    win, b, tmp = window
    e = _book(b, tmp)
    e.plan.mode = BookMode.SAMPLE_PAPERS
    for s in e.plan.sections:
        s.kind = SectionKind.SAMPLE_PAPER
    b._refresh_plan()
    QTest.qWait(200)
    assert b.modeLabel != "Chapters"
    said = _texts(win.findChild(QObject, "stepBar"), [])
    assert said and not [t for t in said if "chapter" in t.lower()], said
    assert win.findChild(QObject, "stepReview").property("text") == "Review (F9)"


# ---------------------------------------------------------------- T6: a History row opens the book

@pytest.fixture
def history(qapp, make_backend, tmp_path):  # noqa: F811
    books = tmp_path / "books"
    books.mkdir()
    lib = Library.open(tmp_path / "library.json")
    pdf = make_book(books / "Maths Class 11.pdf")
    out = tmp_path / "out" / "Maths Class 11"
    out.mkdir(parents=True)
    (out / "Ch 1.pdf").write_bytes(b"%PDF-1.4 chapter")
    lib.records.append(SplitRecord("fp:maths", str(pdf), str(out), "2026-12-01T10:00:00", 4))
    lib.save()
    b = make_backend(library=lib)
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    win.resize(1266, 689)
    b.historyVm.refresh()
    win.setProperty("view", 4)
    QTest.qWait(300)
    yield win, b
    engine.deleteLater()


def test_t6_clicking_the_row_opens_the_book_again(history):
    win, b = history
    row = win.findChild(QObject, "historyList").property("contentItem").childItems()[0]
    assert b.listed_paths() == []
    _click(win, row, LEFT, at=(300, 28))                 # on the row's own text, not on a button
    assert wait_until(lambda: len(b.listed_paths()) == 1)
    assert win.property("view") == 0                      # and the chapters are shown


def test_t6_open_book_is_a_visible_button_on_the_row(history):
    win, b = history
    button = _find(win.contentItem(), "historyOpenBook")
    assert button is not None and button.isVisible() and button.property("text") == "Open book"
    win.resize(1100, 640)
    QTest.qWait(200)
    assert _right(button) <= 1100 and _left(button) > 208          # fits the smallest window too
    win.resize(1266, 689)
    QTest.qWait(200)
    _click(win, button, LEFT)
    assert wait_until(lambda: len(b.listed_paths()) == 1)
    assert win.property("view") == 0


# ================================================================= round 2

def _groups(item, out):
    for c in item.childItems():
        if c.isVisible() and c.property("label") is not None and c.property("separator") is not None:
            out.append(c)
        else:
            _groups(c, out)
    return out


# ---------------------------------------------------------------- T4: every ribbon group fits

def test_t4_every_ribbon_group_of_every_tab_is_inside_the_window(window):
    win, b, tmp = window
    rib = win.findChild(QObject, "ribbon")
    for size in ((1266, 689), (1100, 640)):          # at 1100 the ribbon goes compact (Main.qml: width < 1000)
        win.resize(*size)
        QTest.qWait(250)
        for i, tab in enumerate(("home", "chapters", "pages", "output", "help")):
            rib.setProperty("current", i)
            QTest.qWait(120)
            groups = _groups(win.findChild(QObject, "pane_" + tab), [])
            assert groups, tab
            for g in groups:
                assert _right(g) <= size[0], (size, tab, g.property("label"), _right(g))


# ---------------------------------------------------------------- T7: the shortcut list

def test_t7_no_shortcut_line_is_cut_and_the_look_key_is_listed(window):
    win, b, tmp = window
    for size in ((1266, 689), (1100, 640)):
        win.resize(*size)
        QTest.qWait(150)
        QMetaObject.invokeMethod(win, "openShortcutsDialog")
        QTest.qWait(400)
        dlg = win.findChild(QObject, "shortcutsDialog")
        assert dlg is not None and dlg.property("visible")
        content = dlg.property("contentItem")
        keys = [t for t in _texts(content, [])]
        assert "Ctrl+Shift+L" in keys
        labels = []

        def walk(item):
            for c in item.childItems():
                if c.objectName() == "shortcutText":
                    labels.append(c)
                walk(c)
        walk(content)
        assert len(labels) > 25
        for lab in labels:
            assert not lab.property("truncated"), lab.property("text")
            assert lab.property("lineCount") >= 1
        QMetaObject.invokeMethod(dlg, "close")
        QTest.qWait(300)


# ---------------------------------------------------------------- T10: the held-book card

def _held(b, tmp_path, folder):
    (e,) = b.add_paths([make_book(tmp_path / "Scan.pdf")])
    assert wait_until(lambda: ready(b, e))
    e.state = BookState.HELD
    e.duplicate = DuplicateInfo(DupKind.SPLIT_BEFORE, "split before", split_on="2026-12-01", output_folder=str(folder))
    b.selectBook(0)
    b.stateChanged.emit()
    QTest.qWait(250)
    return e


def test_t10_a_held_book_that_was_split_before_can_open_its_folder(window):
    win, b, tmp = window
    out = tmp / "earlier"
    out.mkdir()
    _held(b, tmp, out)
    button = _find(win.contentItem(), "heldOpenFolder")
    assert button is not None and button.isVisible()
    _click(win, button, LEFT)
    assert b.opened_folders == [str(out)]


def test_t10_the_close_question_says_what_each_button_does():
    src = _src("Main.qml")
    box = src[src.index('id: unexportedDialog'):][:500]
    assert 'acceptText: "Close and lose them"' in box and 'rejectText: "Keep working"' in box


# ---------------------------------------------------------------- L1: a long path stays inside the box

def test_l1_a_200_character_path_wraps_inside_the_finished_box(window):
    win, b, tmp = window
    path = "C:\\Books\\" + "\\".join(["VeryLongFolderNameNumber%d" % i for i in range(8)])
    path = (path + "x" * 200)[:200]
    b.exportFinished.emit("Chapters written to " + path, True)
    b.settings.open_after_export = False
    QTest.qWait(50)
    dlg = win.findChild(QObject, "exportResultDialog")
    dlg.setProperty("text", "Chapters written to " + path)
    QMetaObject.invokeMethod(dlg, "open")
    QTest.qWait(400)
    label = [c for c in _all_labels(dlg.property("contentItem"), []) if "Chapters written" in (c.property("text") or "")][0]
    assert _right(label) <= _right(dlg.property("contentItem")) + 1
    assert label.property("contentWidth") <= label.property("width") + 1
    assert label.property("lineCount") > 1


def _all_labels(item, out):
    for c in item.childItems():
        if isinstance(c.property("lineCount"), int):
            out.append(c)
        _all_labels(c, out)
    return out


# ---------------------------------------------------------------- B11: Stopping… on the ribbon

def test_b11_after_stop_the_ribbon_and_bar_say_stopping(window):
    win, b, tmp = window
    _book(b, tmp)
    b._export_uid, b._export_stage, b._export_progress = b._entries[0].uid, "Writing", 0.47
    b.exportChanged.emit()
    QTest.qWait(150)
    text = win.findChild(QObject, "ribbonExportText")
    assert "47%" in text.property("text")
    b._export_stage = "Stopping…"
    b.exportChanged.emit()
    QTest.qWait(150)
    assert text.property("text") == "Stopping…"
    b._export_uid = 0
    b.exportChanged.emit()
