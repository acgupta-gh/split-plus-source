"""The new boxes "Join PDF files into one" and "Join sets in a folder" (WorkSheet, WorkJoin, WorkJoinSets):
every key, button, menu line and way out, on the real view-models; and pressed through beside today's
dialogs on two copies of the same files, both must leave the same files, byte for byte. Off-screen."""
import hashlib
import os
import shutil
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtCore import QMetaObject, QObject, QPoint, QPointF, Qt, QtMsgType, QUrl, qInstallMessageHandler  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.library import Library, joinparts  # noqa: E402
from splitplus.ui import app as app_module  # noqa: E402
from tests.test_join_only import _library, _pages, _pdf  # noqa: E402
from tests.test_parts_editor import _find  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, wait_until  # noqa: E402,F401

K, B = Qt.Key, Qt.MouseButton
NONE, CTRL, SHIFT, ALT = (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ControlModifier,
                          Qt.KeyboardModifier.ShiftModifier, Qt.KeyboardModifier.AltModifier)
AWAKE = 380                                  # a filled button that has just changed takes no answer for 300 ms

WINDOW = b"""import QtQuick
import QtQuick.Window
Window { id: top; width: 1266; height: 689; visible: true; color: Press.bg
    property bool dark: false
    onDarkChanged: Theme.dark = dark
    property int under: 0
    Item { objectName: "under"; anchors.fill: parent; focus: true; Keys.onPressed: top.under++ }
    WorkJoin {}
    WorkJoinSets {}
    WorkAsk { objectName: "over"; property int yes: 0; heading: "Stop and close?"; main: "Keep working"; onMainPressed: yes++ }
}"""


@pytest.fixture(scope="module")
def qapp():
    return app_module.create_app()           # with the app's own style: the boxes set it aside, and must


class Screen:
    """The two boxes over an empty screen, on a real Backend."""

    def __init__(self, b):
        self.b = b
        self.engine = QQmlApplicationEngine()
        self.engine.rootContext().setContextProperty("app", b)
        made = self.made = QQmlComponent(self.engine)      # kept: it owns the window
        made.setData(WINDOW, QUrl.fromLocalFile(str(app_module.QML_DIR / "TestJoin.qml")))
        self.win = made.create()
        assert self.win is not None, made.errorString()
        self.said = []
        b.message.connect(self.said.append)
        QTest.qWait(50)

    def box(self, name):
        return self.win.findChild(QObject, name)

    def item(self, name):
        return _find(self.win.contentItem(), name)

    def at(self, name, fx=0.5, fy=0.5):
        it = self.item(name)
        assert it is not None and it.isVisible(), name
        p = it.mapToScene(QPointF(it.width() * fx, it.height() * fy))
        return QPoint(int(p.x()), int(p.y()))

    def press(self, name, button=B.LeftButton, fx=0.5, fy=0.5, wait=80):
        QTest.mouseClick(self.win, button, NONE, self.at(name, fx, fy))
        QTest.qWait(wait)

    def key(self, *keys, mods=NONE, wait=60):
        for k in keys:
            QTest.keyClick(self.win, k, mods)
        QTest.qWait(wait)

    def type(self, text):
        for ch in text:
            QTest.keyClick(self.win, ch)
        QTest.qWait(40)

    def shows(self, name):
        it = self.item(name)
        return it is not None and it.isVisible()

    def words(self, name):
        return self.item(name).property("text")

    def entry(self, id_):
        self.press("workEntry_" + id_, wait=120)

    def close(self):
        self.win.close()
        self.win.deleteLater()
        self.engine.deleteLater()
        QTest.qWait(20)


@pytest.fixture
def screen(qapp, make_backend):
    problems = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)
    qInstallMessageHandler(handler)
    s = Screen(make_backend())
    yield s
    s.close()
    qInstallMessageHandler(None)
    assert problems == [], problems


@pytest.fixture
def held(monkeypatch):
    """The joining itself stands still until `go` is set: time to look at the box while it runs."""
    real, held_ = joinparts.join_parts, threading.Event()
    held_.started = threading.Event()

    def wait(*a, **k):
        held_.started.set()
        held_.wait(20)
        return real(*a, **k)
    monkeypatch.setattr(joinparts, "join_parts", wait)
    yield held_
    held_.set()


def _join(s, paths, wait=AWAKE):
    vm = s.b.joinVm
    vm.open_paths([str(p) for p in paths])
    assert wait_until(lambda: not vm.busy)
    QTest.qWait(wait)
    box = s.box("workJoin")
    assert box.property("visible")
    return vm, box


def _sets(s, folder, wait=AWAKE):
    js = s.b.joinSetsVm
    js.openFolder(str(folder))
    assert wait_until(lambda: not js.busy)
    QTest.qWait(wait)
    box = s.box("workJoinSets")
    assert box.property("visible")
    return js, box


def _names(vm):
    return [r["name"] for r in vm.parts.rows]


def _three(tmp_path):
    top = tmp_path / "t"
    return top, [_pdf(top / f"Notes_P{i}.pdf", _pages(f"N{i}", 2)) for i in (1, 2, 3)]


def _files(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*.pdf"))}


# ---------------------------------------------------------------- join PDF files into one

def test_the_words_the_rows_and_the_buttons(screen, tmp_path):
    top, files = _three(tmp_path)
    vm, box = _join(screen, files)
    assert box.property("heading") == "Join PDF files into one"
    assert box.property("text") == "In reading order. Your files are not changed."
    assert screen.words("workJoinTotal") == "6 pages in all"
    assert screen.words("workJoinSeams") == "Where the files meet: no page is repeated."
    assert not screen.shows("workJoinRepeats"), "nothing is repeated: nothing to tick"
    assert screen.words("workJoinName") == "Notes"
    assert screen.words("workJoinFolder").startswith("Beside the first file")
    assert not screen.shows("workJoinBeside") and screen.words("workJoinChange") == "Change…"
    assert screen.words("workJoinCancel") == "Cancel" and screen.words("workJoinOnly") == "Join only (save one PDF)"
    assert screen.words("workSheetMain") == "Join and find chapters"
    assert not screen.item("workJoinUp_0").isEnabled() and not screen.item("workJoinDown_2").isEnabled()
    # the row's three buttons
    screen.press("workJoinDown_0")
    assert wait_until(lambda: not vm.busy) and _names(vm) == ["Notes_P2.pdf", "Notes_P1.pdf", "Notes_P3.pdf"]
    assert box.property("at") == 1, "the row he moved stays the one the keys act on"
    screen.press("workJoinUp_1")
    assert wait_until(lambda: not vm.busy) and _names(vm)[0] == "Notes_P1.pdf"
    screen.press("workJoinOut_1")
    assert wait_until(lambda: not vm.busy) and _names(vm) == ["Notes_P1.pdf", "Notes_P3.pdf"]
    assert files[1].exists(), "taken out of the list only"
    screen.press("workJoinOut_1")
    assert "at least two" in screen.words("workJoinProblem")
    assert not screen.item("workSheetMain").isEnabled() and not screen.shows("workJoinName")


def test_the_keys_of_the_list(screen, tmp_path):
    top, files = _three(tmp_path)
    vm, box = _join(screen, files)
    screen.key(K.Key_Down, K.Key_Down, K.Key_Down)
    assert box.property("at") == 2
    screen.key(K.Key_Up, mods=ALT)
    assert wait_until(lambda: not vm.busy) and _names(vm) == ["Notes_P1.pdf", "Notes_P3.pdf", "Notes_P2.pdf"]
    assert box.property("at") == 1
    screen.key(K.Key_Down, mods=ALT)
    assert wait_until(lambda: not vm.busy) and _names(vm)[2] == "Notes_P3.pdf" and box.property("at") == 2
    screen.key(K.Key_Home)
    assert box.property("at") == 0
    screen.key(K.Key_End, K.Key_Delete)
    assert wait_until(lambda: not vm.busy) and _names(vm) == ["Notes_P1.pdf", "Notes_P2.pdf"]
    assert box.property("at") == 1
    screen.key(K.Key_F2)
    assert screen.item("workJoinName").hasActiveFocus()
    screen.key(K.Key_Escape)
    assert not screen.item("workJoinName").hasActiveFocus() and box.property("visible"), "Esc leaves the name first"
    assert screen.win.property("under") == 0, "no key goes to the screen under the box"


def test_the_row_menu_does_what_the_buttons_do(screen, tmp_path):
    top, files = _three(tmp_path)
    vm, box = _join(screen, files)
    screen.press("workJoinRow_1", B.RightButton, fx=0.4, wait=150)
    menu = screen.box("workJoinMenu")
    assert menu.property("visible") and box.property("at") == 1
    texts = [x["text"] for x in menu.property("lines").toVariant() if x["text"]]
    assert texts == ["Move up", "Move down", "Take out of the list (the file is not touched)"]
    screen.entry("up")
    assert wait_until(lambda: not vm.busy) and _names(vm)[0] == "Notes_P2.pdf"
    screen.key(K.Key_Down)                    # the keys are the list's again
    assert box.property("at") == 1
    screen.key(K.Key_F10, mods=SHIFT, wait=150)
    assert menu.property("visible")
    screen.key(K.Key_Escape, wait=150)
    assert not menu.property("visible") and box.property("visible"), "Esc closes the menu, not the box"
    screen.key(K.Key_Menu, wait=150)
    screen.entry("out")
    assert wait_until(lambda: not vm.busy) and _names(vm) == ["Notes_P2.pdf", "Notes_P3.pdf"]
    screen.press("workJoinRow_0", B.RightButton, fx=0.4, wait=150)
    assert not screen.item("workEntry_up").isEnabled() and screen.item("workEntry_down").isEnabled()


def test_a_name_counts_as_typed_also_when_a_button_is_pressed_next(screen, tmp_path):
    """A button never takes the keys, so nothing tells the box to keep its words first."""
    top, files = _three(tmp_path)
    vm, box = _join(screen, files)
    done = []
    vm.finished.connect(done.append)
    screen.press("workJoinName")
    screen.key(K.Key_A, mods=CTRL)
    screen.type("All of it")
    assert vm.saveName == "All of it"
    screen.press("workJoinOnly")
    assert wait_until(lambda: done, 60) and done == [True]
    assert (top / "All of it.pdf").is_file() and not (top / "Notes.pdf").exists()
    assert not box.property("visible"), "done: the box closes itself"
    assert screen.said[-1] == f"Joined PDF saved: {top / 'All of it.pdf'}"


def test_enter_and_esc_in_the_name_box_are_about_the_name_only(screen, tmp_path):
    top, files = _three(tmp_path)
    vm, box = _join(screen, files)
    screen.key(K.Key_F2)
    screen.type("Mine")
    screen.key(K.Key_Return)
    assert vm.saveName == "Mine" and not vm.working and box.property("visible")
    screen.key(K.Key_F2)
    screen.type("Other rfb")                    # letters are letters while he types, never the box's keys
    assert vm.saveName == "Other rfb" and vm.saveFolder == ""
    screen.key(K.Key_Delete, K.Key_Delete)      # nothing after the last letter to delete
    screen.key(K.Key_Down, mods=ALT)
    assert not vm.busy and _names(vm) == [f"Notes_P{i}.pdf" for i in (1, 2, 3)], "no key in the box touches the files"
    screen.key(K.Key_Escape)
    assert screen.words("workJoinName") == "Mine" and vm.saveName == "Mine", "what will be written is what stands there"
    screen.key(K.Key_F2)
    screen.type("Accounts: all")
    assert "cannot hold :" in screen.words("workJoinNameProblem")
    assert not screen.item("workJoinOnly").isEnabled() and screen.item("workSheetMain").isEnabled()
    screen.key(K.Key_Return)
    screen.key(K.Key_Return, mods=CTRL)
    assert not vm.busy and not list(top.glob("Acc*"))
    assert _files(top).keys() == {f"Notes_P{i}.pdf" for i in (1, 2, 3)}


def test_a_name_typed_back_and_a_check_that_ends_never_move_the_cursor(screen, tmp_path):
    top, files = _three(tmp_path)
    vm, box = _join(screen, files)
    name = screen.item("workJoinName")
    screen.press("workJoinName", fx=0.9)
    screen.type("x")
    screen.key(K.Key_Backspace)
    assert name.property("text") == "Notes" and name.property("cursorPosition") == 5
    screen.type("y")
    vm.changed.emit()
    QTest.qWait(30)
    assert name.property("text") == "Notesy" and vm.saveName == "Notesy"


def test_the_folder_of_the_one_pdf(screen, tmp_path):
    top, files = _three(tmp_path)
    vm, box = _join(screen, files)
    long = tmp_path / "x" / ("a folder with a long name " * 7).strip()
    vm.setSaveFolder(str(long))
    QTest.qWait(60)
    assert screen.words("workJoinFolder") == str(long) and screen.item("workJoinFolder").property("lineCount") > 1
    assert screen.shows("workJoinBeside")
    screen.key(K.Key_B)
    assert vm.saveFolder == "" and not screen.shows("workJoinBeside")


def test_a_page_scanned_twice_is_his_to_keep(screen, tmp_path):
    top = tmp_path / "t"
    a = _pdf(top / "Notes_P1.pdf", _pages("A", 2) + ["the page that was scanned twice, word for word"])
    b = _pdf(top / "Notes_P2.pdf", ["the page that was scanned twice, word for word"] + _pages("B", 2))
    vm, box = _join(screen, [a, b])
    assert vm.hasRepeats and screen.words("workJoinTotal") == "5 pages in all (1 repeated page left out)"
    tick = screen.item("workJoinRepeats")
    assert tick.isVisible() and tick.property("on")
    screen.press("workJoinRepeats", fx=0.02)
    assert not vm.dropRepeats and not tick.property("on") and screen.words("workJoinTotal") == "6 pages in all"
    screen.key(K.Key_R)
    assert vm.dropRepeats and tick.property("on")


def test_a_file_that_cannot_be_joined_says_so_on_its_row(screen, tmp_path):
    top, files = _three(tmp_path)
    files[1].write_bytes(b"not a pdf")
    vm, box = _join(screen, files)
    assert vm.parts.rows[1]["note"]
    assert "Notes_P2.pdf" in screen.words("workJoinProblem")
    assert not screen.item("workSheetMain").isEnabled()
    screen.key(K.Key_Return)
    assert not vm.busy, "Enter does nothing while the filled button is off"
    screen.press("workJoinOut_1")
    assert wait_until(lambda: not vm.busy) and screen.item("workSheetMain").isEnabled()


def test_three_ways_out_and_what_he_set_up_is_not_lost_by_a_stray_press(screen, tmp_path):
    top, files = _three(tmp_path)
    vm, box = _join(screen, files)
    for out in (lambda: screen.press("workJoinCancel"), lambda: screen.key(K.Key_Escape),
                lambda: (QTest.mouseClick(screen.win, B.LeftButton, NONE, QPoint(20, 300)), QTest.qWait(80))):
        assert box.property("visible")
        out()
        assert not box.property("visible")
        screen.key(K.Key_Down)
        assert screen.win.property("under") > 0, "the keys go back to the screen under it"
        screen.win.setProperty("under", 0)
        vm, box = _join(screen, files, wait=60)
    screen.key(K.Key_Down, mods=ALT)
    assert wait_until(lambda: not vm.busy)
    QTest.mouseClick(screen.win, B.LeftButton, NONE, QPoint(20, 300))
    QTest.qWait(80)
    assert box.property("visible"), "an order he made is thrown away by a button or Esc only"
    screen.key(K.Key_Escape)
    vm, box = _join(screen, files, wait=60)
    assert _names(vm)[0] == "Notes_P1.pdf" and box.property("at") == 0 and not box.property("touched")
    assert _files(top).keys() == {f"Notes_P{i}.pdf" for i in (1, 2, 3)}, "nothing was written"


def test_while_it_joins_only_stop_works(screen, tmp_path, held):
    top, files = _three(tmp_path)
    vm, box = _join(screen, files)
    done = []
    vm.finished.connect(done.append)
    screen.key(K.Key_Return, mods=CTRL)
    assert wait_until(held.started.is_set) and vm.working
    QTest.qWait(60)
    assert screen.shows("workJoinBar") and screen.words("workJoinTotal") == vm.stage
    assert screen.shows("workJoinStop") and not any(map(screen.shows, ("workSheetMain", "workJoinCancel", "workJoinOnly")))
    screen.key(K.Key_Escape, K.Key_Return, K.Key_Delete, K.Key_F2, K.Key_B)
    QTest.mouseClick(screen.win, B.LeftButton, NONE, QPoint(20, 300))
    QTest.qWait(80)
    assert box.property("visible") and vm.working and len(_names(vm)) == 3, "Esc and a press beside it do nothing"
    screen.press("workJoinStop")
    assert not vm.canStop and not screen.item("workJoinStop").isEnabled()
    held.set()
    assert wait_until(lambda: done, 60) and done == [False]
    QTest.qWait(60)
    assert box.property("visible") and "Nothing was saved" in screen.said[-1]
    assert not (top / "Notes.pdf").exists()
    screen.key(K.Key_Escape)
    assert not box.property("visible"), "and the box can be left again"


def test_a_question_that_comes_up_over_the_box_gets_the_keys(screen, tmp_path, held):
    top, files = _three(tmp_path)
    vm, box = _join(screen, files)
    screen.press("workJoinName")
    screen.press("workJoinOnly")               # the name box, with the cursor in it, is switched off now
    assert wait_until(held.started.is_set)
    over = screen.box("over")
    QMetaObject.invokeMethod(over, "open")
    QTest.qWait(AWAKE)
    screen.key(K.Key_Return)
    assert over.property("yes") == 1 and not over.property("visible") and box.property("visible")
    screen.press("workJoinStop")
    held.set()
    assert wait_until(lambda: not vm.busy, 60)
    QTest.qWait(60)
    screen.key(K.Key_Down)
    assert box.property("at") == 1, "and then they are the box's again"


def test_an_enter_on_its_way_is_not_an_answer(screen, tmp_path):
    top, files = _three(tmp_path)
    vm, box = _join(screen, files, wait=0)
    screen.key(K.Key_Return, wait=0)
    screen.key(K.Key_Return, mods=CTRL, wait=0)
    assert not vm.busy, "pressed as the box came up"
    QTest.qWait(AWAKE)
    screen.key(K.Key_Return, wait=0)
    assert vm.working
    assert wait_until(lambda: not box.property("visible"), 60)
    assert [e.name for e in screen.b._entries] == ["Notes"], "Enter: joined, and its chapters looked for"


def test_the_box_does_not_move_under_the_mouse_while_files_are_looked_at(screen, tmp_path):
    top, files = _three(tmp_path)
    vm, box = _join(screen, files)
    before = (box.property("y"), box.property("height"))
    real, gate = joinparts.check_seams, threading.Event()
    joinparts.check_seams = lambda *a, **k: (gate.wait(10), real(*a, **k))[1]
    try:
        screen.press("workJoinDown_0")
        assert vm.checking and screen.words("workJoinTotal") == "Looking at where the files meet…"
        assert (box.property("y"), box.property("height")) == before
        gate.set()
        assert wait_until(lambda: not vm.busy)
        QTest.qWait(60)
        assert (box.property("y"), box.property("height")) == before
    finally:
        gate.set()
        joinparts.check_seams = real


# ---------------------------------------------------------------- join sets in a folder

def test_sets_words_ticks_menu_and_keys(screen, tmp_path):
    top, *_ = _library(tmp_path)
    _pdf(top / "Economics.pdf", _pages("joined before", 1))
    js, box = _sets(screen, top)
    assert box.property("heading") == "Join sets in a folder" and box.property("text") == str(top)
    assert screen.words("workSetsCount") == "2 sets of files to join"
    assert screen.words("workSetName_0") == "Accounts" and screen.words("workSheetMain") == "Join 1 set"
    assert screen.item("workSetTick_0").property("on") and not screen.item("workSetTick_1").property("on")
    screen.press("workSetTick_0")
    assert js.tickedCount == 0 and screen.words("workSheetMain") == "Join sets"
    assert not screen.item("workSheetMain").isEnabled()
    screen.key(K.Key_Space)
    assert js.tickedCount == 1 and screen.item("workSetTick_0").property("on")
    screen.press("workSetsTickAll")
    assert js.tickedCount == 2 and screen.words("workSheetMain") == "Join 2 sets"
    screen.key(K.Key_A, mods=CTRL)
    assert js.tickedCount == 0, "Ctrl+A with all ticked: none"
    screen.key(K.Key_A, mods=CTRL)
    screen.press("workSetsUntickAll")
    assert js.tickedCount == 0
    # the menu of a row
    screen.press("workSetRow_1", B.RightButton, fx=0.7, fy=0.8, wait=150)
    texts = [x["text"] for x in screen.box("workSetsMenu").property("lines").toVariant() if x["text"]]
    assert texts == ["Tick (join this set)", "Open its folder"] and box.property("at") == 1
    screen.entry("tick")
    assert [r["ticked"] for r in js.sets.rows] == [False, True]
    screen.key(K.Key_Menu, wait=150)
    screen.entry("open")
    assert screen.b.opened_folders == [str(top)]
    # the folders inside
    screen.key(K.Key_I)
    assert wait_until(lambda: not js.busy) and js.setCount == 3 and js.subfolders
    QTest.qWait(60)
    assert screen.words("workSetsCount") == "3 sets of files to join" and box.property("at") == 0
    screen.press("workSetsInside", fx=0.02)
    assert wait_until(lambda: not js.busy) and js.setCount == 2
    screen.key(K.Key_R)
    assert not js.dropRepeats and not screen.item("workSetsRepeats").property("on")
    js.setSaveFolder(str(tmp_path / "one"))
    QTest.qWait(40)
    assert screen.words("workSetsFolder") == str(tmp_path / "one")
    screen.key(K.Key_B)
    assert js.saveFolder == "" and screen.words("workSetsFolder") == "Beside each set's files"
    screen.key(K.Key_Escape)
    assert not box.property("visible") and screen.win.property("under") == 0


def test_a_set_keeps_the_name_he_typed_also_when_its_row_scrolls_away(screen, tmp_path):
    """Today's dialog shows the old name again when the row comes back, while the set is joined under the new one."""
    top = tmp_path / "many"
    for i in range(14):
        for n in (1, 2):
            _pdf(top / f"Book {i:02}_P{n}.pdf", _pages(f"B{i}{n}", 1))
    js, box = _sets(screen, top)
    screen.key(K.Key_F2)
    screen.type("Mine")
    screen.key(K.Key_End)                      # the cursor in the box, not the last row
    assert box.property("at") == 0 and js._names[0] == "Mine"
    lst = screen.item("workSetsList")
    lst.setProperty("contentY", 64 * 9)        # the wheel, with the cursor still in the box
    QTest.qWait(80)
    assert screen.item("workSetName_0") is None
    lst.setProperty("contentY", 0)
    QTest.qWait(80)
    assert screen.words("workSetName_0") == "Mine" == js.sets.rows[0]["name"]
    screen.press("workSetName_0", fx=0.9)
    screen.type(" and more")
    assert js._names[0] == "Mine and more"
    screen.key(K.Key_Escape)
    assert screen.words("workSetName_0") == "Mine" == js._names[0], "Esc: the words, and what will be written"
    screen.key(K.Key_F2)
    screen.type("x?")
    screen.key(K.Key_Return)
    assert "Set 1" in screen.words("workSetsProblem") and not screen.item("workSheetMain").isEnabled()
    assert not js.working and box.property("visible"), "Enter in the box keeps the name only"


def test_no_set_says_what_a_set_is(screen, tmp_path):
    top = tmp_path / "none"
    _pdf(top / "Maths_2.pdf", _pages("M", 1))
    js, box = _sets(screen, top)
    assert "_P1, _P2" in screen.words("workSetsCount") and screen.words("workSheetMain") == "Close"
    assert not screen.shows("workSetsCancel") and not screen.shows("workSetsRepeats")
    screen.key(K.Key_Return)
    assert not box.property("visible")


def test_a_run_ends_with_its_summary_and_close(screen, tmp_path, held):
    top, a, b, _ = _library(tmp_path)
    js, box = _sets(screen, top)
    screen.key(K.Key_Return, wait=0)
    assert wait_until(held.started.is_set)
    QTest.qWait(60)
    assert js.working and screen.shows("workSetsBar") and screen.words("workSetsStage") == js.stage
    assert screen.shows("workSetsStop") and not screen.shows("workSheetMain") and not screen.shows("workSetsCancel")
    screen.key(K.Key_Escape, K.Key_Space, K.Key_I)
    QTest.mouseClick(screen.win, B.LeftButton, NONE, QPoint(20, 300))
    QTest.qWait(80)
    assert box.property("visible") and js.working and js.tickedCount == 2 and not js.subfolders
    held.set()
    assert wait_until(lambda: not js.busy, 60)
    screen.key(K.Key_Return, wait=30)
    assert box.property("visible"), "an Enter on its way as the run ended does not close the summary unread"
    QTest.qWait(AWAKE)
    assert screen.words("workSheetMain") == "Close" and screen.words("workSetsSummary") == js.summaryText != ""
    assert screen.words("workSetStatus_0") == "saved" and not screen.shows("workSetsAgain")
    assert (top / "Accounts.pdf").is_file() and (top / "Economics.pdf").is_file()
    screen.key(K.Key_Space)                    # ticked again: a new run, so the main button joins again
    assert screen.words("workSheetMain") == "Join 1 set"
    screen.key(K.Key_Escape)
    assert not box.property("visible")


def test_a_stopped_run_can_be_joined_again(screen, tmp_path, held):
    top, a, b, _ = _library(tmp_path)
    js, box = _sets(screen, top)
    screen.press("workSheetMain")
    assert wait_until(held.started.is_set)
    screen.press("workSetsStop")
    held.set()
    assert wait_until(lambda: not js.busy, 60)
    QTest.qWait(AWAKE)
    assert not (top / "Accounts.pdf").exists() and screen.words("workSetStatus_0") == "not joined (stopped)"
    assert screen.words("workSetsAgain") == "Join 2 sets" and screen.words("workSheetMain") == "Close"
    screen.press("workSetsAgain")
    assert wait_until(lambda: not js.busy, 60)
    assert (top / "Accounts.pdf").is_file() and (top / "Economics.pdf").is_file()


def test_one_join_at_a_time_is_refused_in_words(screen, tmp_path, held):
    top, a, b, _ = _library(tmp_path)
    js, box = _sets(screen, top)
    screen.press("workSheetMain")
    assert wait_until(held.started.is_set)
    screen.b.joinVm.open_paths([str(p) for p in a])
    QTest.qWait(60)
    assert "Wait for it to finish" in screen.said[-1] and not screen.box("workJoin").property("visible")
    held.set()
    assert wait_until(lambda: not js.busy, 60)


# ---------------------------------------------------------------- both boxes

@pytest.mark.parametrize("size", [(1266, 689), (1100, 640)])
def test_nothing_is_cut_with_30_files_and_long_paths(screen, tmp_path, size):
    screen.win.resize(*size)
    top = tmp_path / ("a folder " + "x" * 40)
    long = "The Made Up Book of Accounts for Class Twelve with Examples"
    files = [_pdf(top / f"{long}_P{i}.pdf", _pages(f"N{i}", 1)) for i in range(1, 31)]
    vm, box = _join(screen, files)
    vm.setSaveFolder(str(tmp_path / ("one long path " * 14).strip()))
    vm.setSaveName("a:b")
    QTest.qWait(80)

    def whole(names):
        for n in names:
            it = screen.item(n)
            assert it is not None and it.isVisible(), n
            p = it.mapToScene(QPointF(0, 0))
            left, up = box.property("x") + 22 - 1, box.property("y") + 22 - 1
            assert p.x() >= left and p.x() + it.width() <= box.property("x") + box.property("width") - 21, n
            assert p.y() >= up and p.y() + it.height() <= box.property("y") + box.property("height") - 21, n
    assert box.property("y") >= 20 and box.property("y") + box.property("height") <= size[1] - 19
    whole(["workSheetHeading", "workJoinList", "workJoinTotal", "workJoinSeams", "workJoinName", "workJoinNameProblem",
           "workJoinFolder", "workJoinChange", "workJoinBeside", "workJoinCancel", "workJoinOnly", "workSheetMain"])
    assert screen.item("workJoinList").height() >= 3 * 38
    screen.key(K.Key_End)
    assert screen.item("workJoinRow_29") is not None, "the row in front is always in view"
    screen.key(K.Key_Escape)
    js, box = _sets(screen, top)
    assert js.setCount == 1
    whole(["workSheetText", "workSetsInside", "workSetsList", "workSetsRepeats", "workSetsFolder", "workSetsChange",
           "workSetsCancel", "workSheetMain"])


def test_todays_dialogs_and_these_boxes_leave_the_same_files(qapp, make_backend, tmp_path):
    """The same presses in Main.qml's dialogs and here, on two copies: same names, same bytes."""
    first = tmp_path / "old"
    _library(first)
    _pdf(first / "books" / "Accounts.pdf", _pages("his own file", 1))
    shutil.copytree(first, tmp_path / "new")

    def through(side, press, field, tick_all):
        b, folder = side.b, side.folder
        vm, js, done = b.joinVm, b.joinSetsVm, []
        vm.finished.connect(done.append)
        accounts = [str(folder / "Accounts_P2.pdf"), str(folder / "Accounts_P1.pdf")]
        vm.open_paths(accounts)                                     # 1: join only, a name that is taken
        assert wait_until(lambda: not vm.busy)
        QTest.qWait(AWAKE)
        press("only")
        assert wait_until(lambda: done, 60) and done.pop() is True
        vm.open_paths(accounts)                                     # 2: another order, another name
        assert wait_until(lambda: not vm.busy)
        QTest.qWait(AWAKE)
        press("down")
        assert wait_until(lambda: not vm.busy)
        QTest.qWait(AWAKE)
        field("Second first")
        press("only")
        assert wait_until(lambda: done, 60) and done.pop() is True
        js.openFolder(str(folder))                                  # 3: every set of the folder
        assert wait_until(lambda: not js.busy)
        QTest.qWait(AWAKE)
        tick_all()
        QTest.qWait(AWAKE)
        press("sets")
        assert wait_until(lambda: js.summaryText, 60)
        vm.open_paths([str(folder / f"Economics Part {i}.pdf") for i in (1, 2)])       # 4: one book
        js.close()
        side.away()
        vm.open_paths([str(folder / f"Economics Part {i}.pdf") for i in (1, 2)])
        assert wait_until(lambda: not vm.busy)
        QTest.qWait(AWAKE)
        press("split")
        assert wait_until(lambda: b._entries and b._entries[0].has_plan, 60)
        e = b._entries[0]
        return _files(folder), e.name, hashlib.sha256(open(e.plan.pdf_path, "rb").read()).hexdigest(), b.settings.output_dir

    class Side:
        pass

    old = Side()
    old.b, old.folder = make_backend(settings_path=tmp_path / "s1.json"), first / "books"
    engine, _ = app_module.create_engine(qapp, backend=old.b)
    win = engine.rootObjects()[0]

    def in_old(name):
        for d in ("joinDialog", "joinSetsDialog"):
            dlg = win.findChild(QObject, d)
            hit = _find(dlg.property("contentItem").parentItem(), name) or _find(dlg.property("footer"), name)
            if hit is not None:
                return hit
        raise AssertionError(name)

    def old_press(what):
        if what == "down":
            old.b.joinVm.move(0, 1)                                 # the row's button has no name to find it by
            return
        QMetaObject.invokeMethod(in_old({"only": "joinOnlyButton", "sets": "joinSetsJoin", "split": "joinSplitButton"}[what]), "clicked")

    def old_field(text):
        in_old("joinNameField").setProperty("text", text)
        QMetaObject.invokeMethod(in_old("joinNameField"), "textEdited")
    old.away = lambda: [QMetaObject.invokeMethod(win.findChild(QObject, d), "close") for d in ("joinDialog", "joinSetsDialog")]
    left = through(old, old_press, old_field, lambda: QMetaObject.invokeMethod(in_old("joinSetsTickAll"), "clicked"))
    engine.deleteLater()

    s = Screen(make_backend(settings_path=tmp_path / "s2.json", library=Library.open(tmp_path / "library2.json")))
    s.folder = tmp_path / "new" / "books"

    def new_field(text):
        s.press("workJoinName")
        s.key(K.Key_A, mods=CTRL)
        s.type(text)
    s.away = lambda: (s.key(K.Key_Escape), s.key(K.Key_Escape))
    right = through(s, lambda what: s.press({"only": "workJoinOnly", "sets": "workSheetMain", "split": "workSheetMain",
                                             "down": "workJoinDown_0"}[what]), new_field, lambda: s.press("workSetsTickAll"))
    s.close()
    assert left == right
    assert {"Accounts.pdf", "Accounts (2).pdf", "Accounts (3).pdf", "Second first.pdf", "Economics.pdf"} <= left[0].keys()
    # and a difference is seen
    (s.folder / "Second first.pdf").write_bytes((s.folder / "Accounts (2).pdf").read_bytes())
    assert _files(s.folder) != left[0]
