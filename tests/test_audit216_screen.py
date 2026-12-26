"""The audit of 2.16.1 (docs/AUDIT-2.16.md), Round 1, on the screen: findings 3, 4, 9, 10, 11 and 12.
Made-up books only; off-screen; nothing outside tmp_path."""
from __future__ import annotations

import os
import threading
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import SubKind, SubSection  # noqa: E402
from splitplus.subsections import partnames  # noqa: E402
from tests.test_chapter_file import _split_book  # noqa: E402
from tests.test_join_ui import _join, _parts  # noqa: E402
from tests.test_part_screens import Screen  # noqa: E402
from tests.test_ui_wiring import (_sure_book, make_backend, make_book, own_appdata, qapp, ready,  # noqa: E402,F401
                                  wait_until)


def told(b) -> list[str]:
    said: list[str] = []
    b.message.connect(said.append)
    return said


# ------------------------------------------------------- 3. Join and find chapters
def test_a_book_with_changes_not_exported_stays_when_its_files_are_joined(make_backend, tmp_path):  # noqa: F811
    _, p1, p2 = _parts(tmp_path)
    b = make_backend()
    one, two = b.add_paths([p1, p2])
    assert wait_until(lambda: ready(b, one) and ready(b, two) and not one.parts_running and not two.parts_running)
    b.selectBook(0)
    b.selectSection(0)
    b.renameSection("My own name", "1")
    said = told(b)
    assert _join(b, [p1, p2])
    names = [e.name for e in b._entries]
    assert one in b._entries and one.plan.sections[0].title == "My own name"      # 2.16.1: gone, no question
    assert two not in b._entries and len(names) == 2 and b._entry().join is not None
    assert any(one.name in m and "not exported" in m for m in said), said
    assert b.joinSuggestion == ""                          # the same files are not offered for joining again
    b.selectBook(0)
    b.undoEdit()
    assert one.plan.sections[0].title != "My own name"     # its Undo steps are still there


def test_a_book_being_brought_back_stays_too(make_backend, tmp_path):  # noqa: F811
    _, p1, p2 = _parts(tmp_path)
    b = make_backend()
    one, two = b.add_paths([p1, p2])
    assert wait_until(lambda: ready(b, one) and ready(b, two))
    one.restoring = {"file": "x.json", "path": str(p1), "name": one.name, "unfinished": True}
    assert _join(b, [p1, p2])
    assert one in b._entries and two not in b._entries
    one.restoring = None


# ------------------------------------------------------- 4. a chapter file that waited
class Slow:
    """The chapter finder, held on the books named; so a chapter file waits behind them."""

    def __init__(self, real, name):
        self.real, self.name, self.gate, self.begun = real, name, threading.Event(), threading.Event()

    def __call__(self, path, *a):
        if self.name in str(path):
            self.begun.set()
            self.gate.wait(60)
        return self.real(path, *a)


@pytest.fixture
def waited(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    _, chapter = _split_book(b, tmp_path)
    slow = b._analyze = Slow(b._analyze, "slow")
    b.add_paths([make_book(tmp_path / "slow.pdf", titles=["Atoms", "Forces", "Light"])])
    assert wait_until(slow.begun.is_set, 20)
    (e,) = b.add_paths([chapter])

    def go():
        slow.gate.set()
        assert wait_until(lambda: e.has_plan and not e.parts_running)
    yield b, e, go
    slow.gate.set()


def test_nothing_going_on_the_chapter_file_comes_to_the_front(waited):
    b, e, go = waited
    go()
    assert b._entry() is e and b.partsVm.isOpen


def test_the_chapter_table_he_is_typing_in_stays(waited):
    b, e, go = waited
    b.chapterTable.open()
    front = b._entry()
    assert b.chapterTable.isOpen
    said = told(b)
    go()
    assert b._entry() is front and b.chapterTable.isOpen and not b.partsVm.isOpen
    assert any(e.name in m and "ready" in m for m in said), said


def test_review_stays_on_its_book(waited):
    b, e, go = waited
    b.partsVm.openFor(0)
    front = b._entry()
    go()
    assert b._entry() is front and b.partsVm.isOpen and b.partsVm._uid == front.uid


def test_work_in_the_book_in_front_is_not_interrupted(waited):
    b, e, go = waited
    front = b._entry()
    b.selectSection(1)
    b.renameSection("Another", "2")
    go()
    assert b._entry() is front and not b.partsVm.isOpen


def test_a_dialog_of_the_window_keeps_the_screen(waited, qapp):  # noqa: F811
    from splitplus.ui.app import create_engine
    b, e, go = waited
    front = b._entry()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    QTest.qWait(100)
    from PySide6.QtCore import QMetaObject, QObject
    about = win.findChild(QObject, "aboutDialog")
    QMetaObject.invokeMethod(about, "open")
    QTest.qWait(200)
    go()
    assert b._entry() is front and not b.partsVm.isOpen
    QMetaObject.invokeMethod(about, "close")
    assert wait_until(lambda: not b._screen_busy)
    win.close()
    engine.deleteLater()


# ------------------------------------------------------- 9. "Cut" unticked: where the pages go
def test_the_parts_plan_says_where_an_uncut_kind_goes():
    qml = (Path(partnames.__file__).parents[1] / "ui" / "qml" / "PartsPlanDialog.qml").read_text("utf-8")
    assert "inside the chapter file" not in qml and qml.count("part before") == 3


# ------------------------------------------------------- 10. Open output folder
def test_open_output_folder_is_the_one_of_the_book_in_front(make_backend, tmp_path):  # noqa: F811
    from tests.test_ui_wiring import _export
    b = make_backend()
    for n, titles in (("a", ["Atoms", "Forces", "Light"]), ("c", ["Cells", "Tissues", "Plants"])):
        (tmp_path / n).mkdir()
        _sure_book(b, tmp_path / n / f"{n}.pdf", titles)
        b.selectBook(len(b._entries) - 1)
        _export(b)
    a, c = b._entries
    b.selectBook(0)
    b.openBookFolder()
    assert Path(b.opened_folders[-1]) == Path(a.exported_to) != Path(c.exported_to)
    b.openOutputFolder()                                   # the result box: what was just exported
    assert Path(b.opened_folders[-1]) == Path(c.exported_to)
    # not exported yet: where its files will go, never another book's folder
    (tmp_path / "d").mkdir()
    _sure_book(b, tmp_path / "d" / "d.pdf", ["Rivers", "Soils", "Winds"])
    b.selectBook(2)
    b.openBookFolder()
    assert Path(b.opened_folders[-1]) == tmp_path / "d"


# ------------------------------------------------------- 11. a name being typed
def test_a_name_being_typed_stays_when_a_search_ends(qapp, make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    s = Screen(qapp, b, tmp_path)
    box, number = s.get("sectionTitleField"), s.get("sectionNumberField")
    box.forceActiveFocus()
    QTest.qWait(50)
    box.setProperty("text", "Sets, Relations and")
    b.selectedSectionChanged.emit()                        # what the end of any book's part search does
    QTest.qWait(50)
    assert box.property("text") == "Sets, Relations and"
    # another chapter in front: the box shows that one
    b.selectSection(1)
    QTest.qWait(50)
    assert box.property("text") == s.e.plan.sections[1].title
    # not being typed in: it shows what the plan holds
    s.get("planList").forceActiveFocus()
    QTest.qWait(50)
    s.e.plan.sections[1].title, s.e.plan.sections[1].number = "Named elsewhere", "9"
    b.selectedSectionChanged.emit()
    QTest.qWait(50)
    assert (box.property("text"), number.property("text")) == ("Named elsewhere", "9")


# ------------------------------------------------------- 12. his own wording
@pytest.mark.parametrize("text", ["Competency Based Questions", "Source Based Questions", "Key Points", "Test Yourself"])
def test_another_wording_is_kept_as_typed(text):
    assert partnames.typed(text) == text
    x = SubSection(3, 0.0, SubKind.OBJECTIVE, "Multiple Choice Questions", short="MCQs")
    kind = partnames.heading_of(text)
    partnames.set_name(x, text)
    assert (x.title, x.short) == (text, text) and (x.kind, partnames.key_of(x)) == (kind.kind, kind.short)


@pytest.mark.parametrize("text,want", [
    ("exercise", "Exercises"), ("Case Study", "Case-Based"), ("case study based questions", "Case-Based"),
    ("Multiple Choice Questions", "MCQs"), ("mcq", "MCQs"), ("Assertion Reasoning Questions", "Assertion-Reason"),
    ("Short Answer Type Questions", "Short Answer"), ("Assertion and Reason", "Assertion-Reason"),
    ("Previous Year Questions", "Previous Years"), ("Hints and Solutions", "Solutions"), ("Ledger notes", "Ledger notes"), ("", "")])
def test_a_spelling_of_a_list_name_is_still_put_right(text, want):
    assert partnames.typed(text) == want


def test_the_box_does_not_pick_the_other_name_for_him(qapp, make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    vm = b.partsVm
    assert vm.nameHint("Competency Based Questions") == "" and b.partsPlan.nameHint("Competency Based Questions") == ""
    assert "Case-Based" in vm.nameChoices("Competency Based Questions")          # still offered, not taken
    assert vm.nameHint("Asserson Reasoning Question") == "Assertion-Reason"      # his 14 Dec typo
    assert vm.nameHint("Multiple Choise Questions") == "MCQs"


def test_the_name_he_gave_is_in_the_list_and_in_the_file_name(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    assert wait_until(lambda: not e.parts_running)
    s = e.plan.sections[0]
    s.subsections = [SubSection(1, 0.0, SubKind.THEORY, "Theory", short="Theory"),
                     SubSection(3, 0.0, SubKind.CASE_STUDY, "Case Based Questions", short="Case-Based")]
    b._refresh_plan()
    b.selectSection(0)
    b.partRowsVm.setOpen(0, True)
    b.partRowsVm.select(0, 1)
    b.partRowsVm.rename("Competency Based Questions")
    assert partnames.name_of(s.subsections[1]) == "Competency Based Questions"
    b.undoEdit()
    assert partnames.name_of(e.plan.sections[0].subsections[1]) == "Case-Based"
