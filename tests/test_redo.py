"""Redo (his pick, 19 Dec 2026): what Undo took away comes back, for every kind of edit.

The main test makes one edit of each kind, then walks all the way back and forward again and
compares the WHOLE book (chapters, parts, possible starts, page fixes, questions, page order,
rescans, tilts) with what it was at each step."""
import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from dataclasses import asdict  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QObject, Qt, QUrl  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import Certainty, FixKind, PageFix, SubKind, SubSection, Suggestion  # noqa: E402
from splitplus.quality.book import NeedsYou, QualityReport  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from tests.test_ui_wiring import (_sure_book, make_backend, make_book, own_appdata, qapp, ready,  # noqa: E402,F401
                                  wait_until)


def whole(b, e):
    """Everything an edit can change, as plain values."""
    return copy.deepcopy({
        "sections": [asdict(s) for s in e.plan.sections],
        "suggestions": [asdict(s) for s in e.plan.suggestions],
        "fixes": sorted((f.page, f.kind.value, f.rotate_degrees, f.applied, f.reason) for f in e.plan.fixes),
        "doubts": sorted((d.page, d.why) for d in e.page_doubts),
        "edits": e.plan.page_edits.to_dict(), "table": e.table_used,
        "taken": list(e.suggestions_taken), "dismissed": list(e.suggestions_dismissed)})


def _settled(b, e):
    assert wait_until(lambda: not e.parts_running and not e.turns_checking and not e.quality_running)


@pytest.fixture
def book(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf", ["Sets", "Algebra", "Geometry", "Trigonometry"])
    _settled(b, e)
    e.plan.sections[3].certainty = Certainty.CHECK
    e.plan.suggestions = [Suggestion(6, "A possible start"), Suggestion(11, "Not a start")]
    e.plan.sections[0].subsections = [SubSection(1, 0.0, SubKind.THEORY, "Theory"),
                                      SubSection(3, 0.0, SubKind.OBJECTIVE, "MCQs", Certainty.CHECK)]
    e.page_doubts = [NeedsYou(9, "page 9 may be sideways", PageFix(9, FixKind.ROTATE, 90, "sideways?")),
                     NeedsYou(13, "page 13 is tilted")]
    e.plan.fixes = [PageFix(12, FixKind.CLEAN, 0, "cleaned"), PageFix(15, FixKind.ROTATE, 180, "turned")]
    b._refresh_plan()
    return b, e, tmp_path


def _edits(b, e, tmp_path):
    rescan = make_book(tmp_path / "rescan.pdf", ["One page"], per=1, toc=False)
    url = QUrl.fromLocalFile(str(rescan))

    def part_line():
        b.partsVm.openFor(1)
        b.partsVm.place(6, 0.30)
        b.partsVm.close()

    def at(page, do):
        def go():
            b.selectPage(page)
            do()
        return go
    return [
        ("rename", lambda: (b.selectSection(0), b.renameSection("New name", "7"))),
        ("start earlier", lambda: (b.selectSection(2), b.nudgeStart(-1))),
        ("looks right", lambda: (b.selectSection(3), b.markLooksRight())),
        ("left out", lambda: (b.selectSection(3), b.toggleIncluded())),
        ("keep whole", lambda: (b.selectSection(0), b.toggleWhole())),
        ("part looks right", lambda: b.partLooksRight(0, 1)),
        ("part dropped", lambda: b.dropPart(0, 1)),
        ("part line", part_line),
        ("turn", at(2, lambda: b.turnPage(90))),
        ("turn a page with a part line", at(6, lambda: b.turnPage(180))),
        ("leave page out", at(4, b.leaveOutPage)),
        ("keep page", at(4, b.keepPage)),
        ("take the page question", lambda: b.acceptPageDoubt(0)),
        ("undo the app's fix", lambda: b.undoFix(0)),
        ("straighten", lambda: b.straightenPage(13, -2.5)),
        ("move page", at(10, lambda: b.movePageBy(1))),
        ("rescan over the app's turn", at(15, lambda: b.replaceCurrentPage(url))),
        ("insert", at(5, lambda: b.insertAfterCurrent(url))),
        ("rescan off", at(15, b.takeRescanOff)),
        ("suggestion yes", lambda: b.acceptSuggestion(0)),
        ("suggestion no", lambda: b.dismissSuggestion(0)),
        ("split", lambda: (b.selectSection(len(e.plan.sections) - 1),
                           b.splitSectionAt(e.plan.sections[-1].start_page + 2))),
        ("join", lambda: (b.selectSection(1), b.mergeWithNext())),
        ("a chapter starts here", lambda: (b.pickPage(3, False, False), b.chapterStart.toggle())),
        ("not a chapter start", lambda: b.chapterStart.toggle()),
    ]


def test_every_kind_of_edit_goes_back_and_forward_to_exactly_the_same_book(book):
    b, e, tmp_path = book
    states, names = [whole(b, e)], []
    for name, do in _edits(b, e, tmp_path):
        steps = len(b._undo.get(e.uid, []))
        do()
        _settled(b, e)
        assert len(b._undo[e.uid]) == steps + 1, f"{name} made no Undo step"
        assert b.redoText == "", name
        states.append(whole(b, e))
        names.append(name)
    for turn in range(2):                       # back and forward twice: the second time must match too
        for i in range(len(names) - 1, -1, -1):
            b.undoEdit()
            _settled(b, e)
            assert whole(b, e) == states[i], f"Undo of {names[i]} (round {turn})"
        assert b.undoText == "" and b.redoText.startswith("Redo ")
        for i, name in enumerate(names):
            b.redoEdit()
            _settled(b, e)
            assert whole(b, e) == states[i + 1], f"Redo of {name} (round {turn})"
        assert b.redoText == "" and b.undoText
    assert not e.plan.check()


def test_a_new_edit_ends_redo_and_a_refused_one_does_not(book):
    b, e, tmp_path = book
    b.selectSection(0)
    b.renameSection("First", "1")
    b.undoEdit()
    assert b.redoText
    b.partsVm.openFor(1)
    b.partsVm.close()                           # Review opened and closed with nothing changed
    b.selectSection(3)
    b.splitSectionAt(999)                       # refused: no such page
    assert b.redoText, "a refused edit took Redo away"
    b.renameSection("Other", "9")
    assert b.redoText == ""
    b.redoEdit()
    assert e.plan.sections[3].title == "Other" and e.plan.sections[0].title != "First"


def test_redo_does_nothing_while_the_book_is_exported_and_belongs_to_its_book(book):
    b, e, tmp_path = book
    b.selectSection(0)
    b.renameSection("First", "1")
    b.undoEdit()
    b._export_uid = e.uid
    b.redoEdit()
    assert e.plan.sections[0].title != "First" and b.redoText
    b._export_uid = 0
    (other,) = b.add_paths([make_book(tmp_path / "other.pdf")])
    assert wait_until(lambda: ready(b, other))
    b.selectBook(1)
    assert b.redoText == ""
    b.selectBook(0)
    b.redoEdit()
    assert e.plan.sections[0].title == "First"


def test_what_the_page_checks_find_between_undo_and_redo_is_not_lost(book):
    """His turn undone, then the checks answer about that page: Redo would undo their answer."""
    b, e, tmp_path = book
    b.selectPage(2)
    b.turnPage(90)
    b.undoEdit()
    e.quality_running = True
    b._quality_done(e, e.generation, QualityReport(e.plan.pdf_path, 16,
                                                   fixes=[PageFix(2, FixKind.ROTATE, 180, "app", True)]), "")
    _settled(b, e)
    assert b.redoText == "" and b.pageTurns["2"] == 180
    b.selectSection(0)                          # an undone rename has nothing to do with pages: it stays
    b.renameSection("First", "1")
    b.undoEdit()
    b._quality_done(e, e.generation, QualityReport(e.plan.pdf_path, 16,
                                                   fixes=[PageFix(3, FixKind.ROTATE, 180, "app", True)]), "")
    b.redoEdit()
    assert e.plan.sections[0].title == "First" and b.pageTurns["3"] == 180


def test_reviews_cancel_is_one_step_both_ways(book):
    b, e, tmp_path = book
    before = whole(b, e)
    ed = b.partsVm
    ed.openFor(1)
    ed.place(6, 0.30)
    ed.turnPage(6, 90)
    _settled(b, e)
    ed.throwAway()                              # Cancel, answered "Throw them away"
    _settled(b, e)
    cancelled = whole(b, e)
    assert cancelled["sections"] == before["sections"] and "6" not in b.pageTurns
    b.undoEdit()
    _settled(b, e)
    changed = whole(b, e)
    assert changed["sections"] != before["sections"]
    b.redoEdit()
    _settled(b, e)
    assert whole(b, e) == cancelled


def test_keys_and_buttons_in_the_window(qapp, make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    ctrl, shift = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier
    try:
        e = _sure_book(b, tmp_path / "a.pdf")
        _settled(b, e)
        undo, redo = win.findChild(QObject, "undoButton"), win.findChild(QObject, "redoButton")
        assert not undo.property("enabled") and not redo.property("enabled")
        b.selectSection(0)
        b.renameSection("First", "1")
        assert undo.property("enabled") and not redo.property("enabled")
        for key, mods in ((Qt.Key.Key_Y, ctrl), (Qt.Key.Key_Z, ctrl | shift)):
            QTest.keyClick(win, Qt.Key.Key_Z, ctrl)
            QTest.qWait(50)
            assert e.plan.sections[0].title != "First" and redo.property("enabled"), key
            QTest.keyClick(win, key, mods)
            QTest.qWait(50)
            assert e.plan.sections[0].title == "First" and not redo.property("enabled"), key
        undo.clicked.emit()
        assert e.plan.sections[0].title != "First"
        entry = win.findChild(QObject, "chapterMenuRedo")
        redo.clicked.emit()
        assert e.plan.sections[0].title == "First"
        if entry is not None:
            b.undoEdit()
            entry.triggered.emit()
            QTest.qWait(50)
            assert e.plan.sections[0].title == "First"
    finally:
        win.setProperty("visible", False)


def test_undo_goes_back_further_than_forty_steps(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    b.selectSection(0)
    first = whole(b, e)
    for i in range(60):
        b.renameSection(f"Name {i}", "1")
    last = whole(b, e)
    for _ in range(60):
        b.undoEdit()
    assert whole(b, e) == first
    for _ in range(60):
        b.redoEdit()
    assert whole(b, e) == last


@pytest.mark.parametrize("first", ["turn", "leave out"])
def test_a_rescan_over_a_fix_of_his_goes_back_and_forward(make_backend, tmp_path, first):  # noqa: F811
    """Second review: Redo made the turn a new object, the rescan's step no longer knew it, and the
    old page's turn stayed on the rescan (it would have been exported sideways)."""
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    _settled(b, e)
    rescan = make_book(tmp_path / "r.pdf", ["One"], per=1, toc=False)
    states = [whole(b, e)]
    b.selectPage(2)
    b.turnPage(90) if first == "turn" else b.leaveOutPage()
    _settled(b, e)
    states.append(whole(b, e))
    b.selectPage(2)
    b.replaceCurrentPage(QUrl.fromLocalFile(str(rescan)))
    _settled(b, e)
    states.append(whole(b, e))
    assert len({str(s) for s in states}) == 3
    for _ in range(3):
        for want in (states[1], states[0]):
            b.undoEdit()
            _settled(b, e)
            assert whole(b, e) == want
        for want in (states[1], states[2]):
            b.redoEdit()
            _settled(b, e)
            assert whole(b, e) == want
