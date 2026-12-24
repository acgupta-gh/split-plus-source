"""2.4 stage 4: the parts editor (a chapter cut into parts by hand), its logic and its window.
Off-screen; nothing on his screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from pathlib import Path  # noqa: E402

import pymupdf  # noqa: E402
from PySide6.QtCore import QObject, QPoint, QPointF, Qt, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import Certainty, SubKind, SubSection  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from splitplus.ui.settings import Settings  # noqa: E402
from tests.test_parts import _ink_free  # noqa: E402
from tests.test_ui_wiring import _export, _sure_book, make_backend, make_book, own_appdata, qapp, ready, wait_until  # noqa: E402,F401


def _open(b, e, si=0):
    ed = b.partsVm
    ed.openFor(si)
    assert ed.isOpen and ed.chapterTitle == e.plan.sections[si].title
    return ed


def _subs(e, si=0):
    return [(x.start_page, round(x.start_y, 3), x.title, x.by_hand) for x in e.plan.sections[si].subsections]


def test_a_click_places_a_part_in_a_white_gap_and_undo_takes_it_back(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    ed = _open(b, e)
    ed.place(2, 0.30)
    (sub,) = e.plan.sections[0].subsections
    assert sub.start_page == 2 and sub.by_hand and sub.certainty == Certainty.SURE
    with pymupdf.open(e.plan.pdf_path) as d:
        assert _ink_free(d[1], 0, sub.start_y), "the line sits on print"
    assert abs(sub.start_y - 0.30) < 0.04
    assert b.undoText == "Undo a new part on page 2"
    assert [(r["n"], r["key"], r["rangeText"]) for r in ed.parts.rows] == [(1, -1, "pp. 1-2"), (2, 0, "pp. 2-4")]
    assert ed.selectedKey == 0 and ed.selectedPage == 2 and ed.asFiles
    assert ed.folderText == "Ch-01 - Sets and Functions"
    b.undoEdit()
    assert e.plan.sections[0].subsections == [] and ed.isOpen
    assert [r["n"] for r in ed.parts.rows] == [1] and ed.selectedKey == -2


def test_where_a_line_may_not_go(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    said = []
    b.message.connect(said.append)
    ed = _open(b, e)
    ed.place(1, 0.01)                         # above the first print of its first page: Part 1 is there
    assert said[-1] == "The chapter's first part begins here already." and not e.plan.sections[0].subsections
    ed.place(4, 0.97)                         # below the last print of its last page
    assert said[-1] == "Nothing of this chapter is below that line."
    ed.place(9, 0.5)                          # another chapter's page: nothing
    assert not e.plan.sections[0].subsections and b.undoText == ""
    ed.place(2, 0.95)                         # below the print of a middle page: the next page's top
    assert _subs(e) == [(3, 0.0, "", True)]
    ed.place(3, 0.02)                         # the same place again: that line is picked, no new one
    assert len(e.plan.sections[0].subsections) == 1 and ed.selectedKey == 0


def test_a_picture_refuses_the_line_with_a_reason(make_backend, tmp_path):  # noqa: F811
    path = make_book(tmp_path / "pic.pdf")
    with pymupdf.open(path) as d:            # page 2: a dark picture over most of it
        d[1].draw_rect(pymupdf.Rect(30, 60, 390, 520), color=None, fill=(0.15, 0.15, 0.15))
        d.save(str(tmp_path / "pic2.pdf"))
    b = make_backend()
    (e,) = b.add_paths([str(tmp_path / "pic2.pdf")])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    said = []
    b.message.connect(said.append)
    ed = _open(b, e)
    ed.place(2, 0.5)
    assert not e.plan.sections[0].subsections and "on print" in said[-1]


def test_names_from_his_list_typed_and_cleared(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    ed = _open(b, e)
    ed.place(2, 0.3)
    ed.pickName(2)        # one list (18 Dec 2026): the finder's short names, MCQs second
    sub = e.plan.sections[0].subsections[0]
    assert (sub.short, sub.title, sub.kind) == ("MCQs", "Multiple Choice Questions", SubKind.OBJECTIVE)
    assert ed.selectedName == "MCQs"
    ed.rename("  Worked   examples ")
    assert _subs(e)[0][2] == "Worked examples"
    assert [r["name"] for r in ed.parts.rows] == ["", "Worked examples"]
    ed.select(-1)                            # the chapter's own top: Part 1 can be named too
    ed.pickName(1)
    assert _subs(e)[0][:3] == (1, 0.0, "Theory") and [r["name"] for r in ed.parts.rows] == ["Theory", "Worked examples"]
    ed.remove()                              # Delete on the top only clears its name
    assert [r["name"] for r in ed.parts.rows] == ["", "Worked examples"]
    ed.pickName(12)                          # no 12th name: nothing
    ed.setNames("Intro\n\n  Solved  problems \nintro\nPractice")
    # a list name is written as the list has it (one list, 18 Dec 2026)
    assert ed.names == ["Intro", "Solved Problems", "Practice"]
    assert Settings.load(tmp_path / "settings.json").names() == ["Intro", "Solved Problems", "Practice"]
    ed.setNaming(1)
    assert b.settings.part_pattern == "Part {pnum} - {part}" and ed.namingIndex == 1


def test_guesses_are_dashed_until_he_keeps_one_and_then_all_cut(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    s = e.plan.sections[0]
    s.subsections = [SubSection(1, s.start_y, SubKind.THEORY, "Theory", Certainty.SURE, short="Theory"),
                     SubSection(2, 0.5, SubKind.OBJECTIVE, "MCQs", Certainty.CHECK, "read from a heading"),
                     SubSection(4, 0.0, SubKind.EXERCISES, "Exercises", Certainty.SURE)]
    b._refresh_plan()
    ed = _open(b, e)
    lines = {ln["k"]: ln for row in ed.pages.rows for ln in row["lines"]}
    assert set(lines) == {1, 2} and all(ln["guess"] for ln in lines.values())   # option off: nothing cuts yet
    assert not ed.asFiles
    ed.select(1)
    assert ed.selectedIsGuess
    ed.keep()
    lines = {ln["k"]: ln for row in ed.pages.rows for ln in row["lines"]}
    # from his first line on the other guesses cut too, as the blue button and Ctrl+E write them (24 Dec 2026)
    assert not lines[1]["guess"] and not lines[2]["guess"] and lines[1]["label"] == "Part 2 · MCQs"
    with pymupdf.open(e.plan.pdf_path) as d:      # kept: moved off the print to a white gap
        assert _ink_free(d[1], 0, s.subsections[1].start_y)
    assert ed.asFiles and [r["rangeText"] for r in ed.parts.rows] == ["pp. 1-2", "pp. 2-3", "p. 4"]
    ed.close()
    _export(b)
    folder = tmp_path / "a" / "Ch-01 - Sets and Functions"
    assert sorted(p.name for p in folder.iterdir()) == ["a - Ch-01 - Part 1 - Theory.pdf", "a - Ch-01 - Part 2 - MCQs.pdf",
                                                         "a - Ch-01 - Part 3 - Exercises.pdf"]   # part 1 named by the part at the top
    assert (tmp_path / "a" / "a - Ch-01 - Sets and Functions.pdf").is_file()       # the chapter file as before


def test_move_and_remove_and_undo(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    ed = _open(b, e)
    ed.place(2, 0.3)
    ed.place(3, 0.5)
    k = next(i for i, x in enumerate(e.plan.sections[0].subsections) if x.start_page == 2)
    ed.move(k, 3, 0.2)
    assert [p for p, *_ in _subs(e)] == [3, 3]
    k = next(i for i, x in enumerate(e.plan.sections[0].subsections) if x.start_y > 0.4)
    ed.move(k, 3, 0.21)                      # onto the other line: refused, it stays
    assert len({y for _, y, *_ in _subs(e)}) == 2
    ed.select(0)
    ed.remove()
    assert len(_subs(e)) == 1
    b.undoEdit()
    b.undoEdit()
    assert sorted(p for p, *_ in _subs(e)) == [2, 3]
    b._export_uid = e.uid                    # never while this book is being exported
    ed.place(4, 0.3)
    assert len(_subs(e)) == 2
    b._export_uid = 0


def test_a_part_never_opens_on_a_paper_and_closes_with_its_book(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    e2 = _sure_book(b, tmp_path / "b.pdf", ["Light", "Sound", "Heat"])   # another book, not a duplicate
    ed = b.partsVm
    b.selectBook(b._entries.index(e))
    ed.openFor(1)
    assert ed.isOpen and b.selectedSection == 1
    b.selectBook(b._entries.index(e2))
    assert not ed.isOpen


# ---- the window ------------------------------------------------------------------
def _find(item, name):
    for c in item.childItems():
        if c.objectName() == name:
            return c
        hit = _find(c, name)
        if hit is not None:
            return hit
    return None


def _at(item, fx, fy):
    p = item.mapToScene(QPointF(item.property("width") * fx, item.property("height") * fy))
    return QPoint(int(p.x()), int(p.y()))


def test_the_editor_in_the_window(qapp, make_backend, tmp_path):  # noqa: F811
    problems: list[str] = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)

    qInstallMessageHandler(handler)
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        e = _sure_book(b, tmp_path / "a.pdf")
        win.setProperty("width", 1266)
        win.setProperty("height", 689)
        b.selectSection(0)
        QTest.qWait(200)
        # Ctrl+P opens it on the open chapter; the window's own keys are off meanwhile
        QTest.keyClick(win, Qt.Key.Key_P, Qt.KeyboardModifier.ControlModifier)
        assert wait_until(lambda: win.findChild(QObject, "reviewView") is not None
                          and win.findChild(QObject, "reviewView").property("visible"), timeout=10)
        editor = win.findChild(QObject, "reviewView")
        assert b.partsVm.isOpen and not win.property("keysOn")
        QTest.qWait(300)
        # a click on page 1, a third of the way down: a new part there, in a white gap
        click = _find(editor, "partsClick1")
        assert click is not None
        QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _at(click, 0.5, 0.45))
        QTest.qWait(150)
        (sub,) = e.plan.sections[0].subsections
        assert sub.start_page == 1 and abs(sub.start_y - 0.45) < 0.05 and sub.by_hand
        # 2 names it from the list (MCQs: one list since 18 Dec 2026), Delete removes it, Ctrl+Z brings it back
        QTest.keyClick(win, Qt.Key.Key_2)
        QTest.qWait(50)
        assert sub.short == "MCQs"
        line = _find(editor, "editorLine_1_0")
        assert line is not None and line.property("label") == "Part 2 · MCQs"
        QTest.keyClick(win, Qt.Key.Key_Delete)
        QTest.qWait(50)
        assert e.plan.sections[0].subsections == []
        QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        QTest.qWait(150)
        assert [x.short for x in e.plan.sections[0].subsections] == ["MCQs"]
        # drag the line further down the page: it lands in the white gap nearest to where it was let go
        line = _find(editor, "editorLine_1_0")
        start = _at(line, 0.6, 0.5)
        to = _at(_find(editor, "partsClick1"), 0.6, 0.62)
        QTest.mousePress(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
        for i in range(1, 11):
            QTest.mouseMove(win, QPoint(start.x(), start.y() + (to.y() - start.y()) * i // 10))
            QTest.qWait(15)
        QTest.mouseRelease(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, to)
        QTest.qWait(150)
        (sub,) = e.plan.sections[0].subsections
        assert sub.start_page == 1 and abs(sub.start_y - 0.62) < 0.05, sub.start_y
        # a click on the line picks it (the chapter's top first, then the line)
        ed = b.partsVm
        ed.select(-1)
        QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         _at(_find(editor, "editorLine_1_0"), 0.02, 0.5))
        QTest.qWait(100)
        assert ed.selectedKey == 0
        # F2 types a name
        QTest.keyClick(win, Qt.Key.Key_F2)
        QTest.qWait(50)
        field = win.findChild(QObject, "partNameField")
        assert field.property("activeFocus")
        field.setProperty("text", "Solved problems")      # (QTest types into widgets only)
        QTest.keyClick(win, Qt.Key.Key_Return)
        QTest.qWait(50)
        assert sub.short == "Solved Problems"       # a list name, written as the list has it
        # Esc closes; the window's keys are back
        QTest.keyClick(win, Qt.Key.Key_Escape)
        QTest.qWait(100)
        assert not b.partsVm.isOpen and win.property("keysOn") and not editor.property("visible")
        assert not problems, problems
    finally:
        qInstallMessageHandler(None)
        win.close()
        engine.deleteLater()
