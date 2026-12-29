"""All parts (W) of the new screens: app.workKinds and WorkKindsView.qml, 28 Dec 2026.

(1) The same change made here and in today's Parts plan gives the same book, the same export record, the same
settings and one Undo step: two copies of the demo book, one changed by each, compared after every change.
(2) The marked kind stays the same kind. (3) The screen itself, with real keys and presses.
Off-screen; nothing on his screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt, QtMsgType, QUrl, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.library import corrections  # noqa: E402
from splitplus.models import Certainty, SubKind, SubSection  # noqa: E402
from splitplus.subsections import partnames  # noqa: E402
from splitplus.ui.mock import build_mock_books, build_mock_library  # noqa: E402
from splitplus.ui.models import Backend, PageProvider  # noqa: E402
from splitplus.ui.workkinds import EXPORTING, NO_NAME, WorkKinds  # noqa: E402
from tests.test_part_kinds import COMP, STUDY, _case, _two_kinds  # noqa: E402
from tests.test_parts_plan import _book_state  # noqa: E402
from tests.test_ui_wiring import qapp  # noqa: E402,F401

QML = Path(__file__).parent.parent / "splitplus" / "ui" / "qml"
TWO = "Case-Based|COMPETENCYBASEDQUESTIONS"


def _backend(where):
    b = Backend(build_mock_books(), demo=True, library=build_mock_library(), check_updates=False,
                settings_path=where / "settings.json")
    b.said = []
    b.message.connect(b.said.append)
    b.settings.subsection_files = True
    b.selectBook(0)
    return b


def _state(b):
    """All a change of the parts can touch: the chapters, the marks, the export record, the settings, Undo."""
    plan = b._entry().plan
    return {"parts": _book_state(plan), "out": [[x.left_out for x in s.subsections] + [s.first_left_out] for s in plan.sections],
            "one": [list(s.one_file) for s in plan.sections], "whole": [s.keep_whole for s in plan.sections],
            "rest": [(s.title, s.number, s.start_page, s.end_page, s.start_y, s.end_y, s.included, s.certainty, s.left_out_at)
                     for s in plan.sections],
            "rules": plan.parts_rules, "record": corrections.parts_of(plan.sections), "names": b.settings.names(),
            "settings": {k: v for k, v in vars(b.settings).items() if not k.startswith("_") and "path" not in k},
            "steps": len(b._undo.get(b._entry().uid, []))}


class Pair:
    """The same book twice: `new` is changed through All parts, `old` through the Parts plan window's brain."""

    def __init__(self, new, old):
        self.new, self.old = new, old
        self.kinds = WorkKinds(new)

    def both(self, fn):
        for b in (self.new, self.old):
            fn(b._entry().plan)
            b._refresh_plan()

    def do(self, here, there, steps=1):
        """`here` on All parts and `there` on the opened Parts plan, then its Done: the same in every way."""
        assert _state(self.new) == _state(self.old), "the two books differed before"
        was, said = _state(self.new)["steps"], len(self.new.said)
        here(self.kinds)
        pp = self.old.partsPlanVm
        pp.open()
        there(pp, lambda key: [r["key"] for r in pp.rows.rows].index(key))
        pp.done()
        new, old = _state(self.new), _state(self.old)
        for k in new:
            assert new[k] == old[k], k
        assert new["steps"] == was + steps
        assert not self.new.partsPlanVm.isOpen and not self.kinds._plan.isOpen
        return self.new.said[said:]


@pytest.fixture
def pair(qapp, tmp_path):  # noqa: F811
    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    p = Pair(_backend(tmp_path / "a"), _backend(tmp_path / "b"))
    p.kinds.shown = True
    yield p
    p.kinds.shutdown()
    p.new.shutdown()
    p.old.shutdown()


def _row(k, key):
    return next(r for r in k.rows.rows if r["key"] == key)


def _keys(k):
    return [r["key"] for r in k.rows.rows]


def _parts(b, name):
    return [x for s in b._entry().plan.sections for x in s.subsections if partnames.name_of(x) == name]


# ---------------------------------------------------------------- (1) the same as today's Parts plan

def test_the_rows_say_what_the_plan_says(pair):
    k, pp = pair.kinds, pair.old.partsPlanVm
    pp.open()
    assert [(r["key"], r["name"], r["cut"], r["canCut"], r["canOne"]) for r in k.rows.rows] \
        == [(r["key"], r["name"], r["cut"], r["canCut"], r["canOne"]) for r in pp.rows.rows]
    r = _row(k, "MCQs")
    assert r["found"] == str(len(_parts(pair.new, "MCQs"))) and r["saved"] == "Yes" and r["canSave"] and not r["other"]
    assert k.current["name"] == "Theory" and k.at == 0 and k.locked == "" == k.empty
    k.setMark("MCQs")
    assert [(x["page"], round(x["y"], 4)) for x in k.starts] \
        == [(x.start_page, round(x.start_y, 4)) for x in _parts(pair.new, "MCQs")]
    assert k.starts[0]["text"].startswith("Ch ") and k.starts[0]["text"].endswith(f"p. {k.starts[0]['page']}")
    assert _state(pair.new) == _state(pair.old)                   # looking changes nothing


CHANGES = {
    "a name of the list": ("Short Answer", lambda k: k.rename("Short Answer", "MCQs"), lambda pp, at: pp.setName(at, "MCQs")),
    "a name of his own": ("MCQs", lambda k: k.rename("MCQs", "Quick test"), lambda pp, at: pp.setName(at, "Quick test")),
    "another spelling": ("MCQs", lambda k: k.rename("MCQs", " exercise "), lambda pp, at: pp.setName(at, " exercise ")),
    "left out": ("Answers", lambda k: k.toggleSaved("Answers"), lambda pp, at: pp.setOut(at, True)),
    "not cut": ("MCQs", lambda k: k.toggleCut("MCQs"), lambda pp, at: pp.setCut(at, False)),
}


@pytest.mark.parametrize("what", CHANGES)
def test_one_change_here_is_the_same_change_there(pair, what):
    key, here, there = CHANGES[what]
    start = _state(pair.new)
    pair.do(here, lambda pp, find: there(pp, find(key)))
    made = _state(pair.new)
    assert made["parts"] != start["parts"] or made["out"] != start["out"]
    pair.kinds.undo()
    assert {**_state(pair.new), "steps": 0} == {**start, "steps": 0}, "one Ctrl+Z puts it all back"
    pair.kinds.redo()
    assert _state(pair.new) == made


def test_one_change_after_another_stays_the_same(pair):
    pair.both(lambda plan: _two_kinds(plan))
    pair.do(lambda k: k.toggleOne(TWO), lambda pp, at: pp.setOne(at(TWO), True))
    pair.do(lambda k: k.rename(TWO, "Competency"), lambda pp, at: pp.setName(at(TWO), "Competency"))
    pair.do(lambda k: k.toggleSaved("Answers"), lambda pp, at: pp.setOut(at("Answers"), True))
    pair.do(lambda k: k.toggleCut("Revision"), lambda pp, at: pp.setCut(at("Revision"), False))
    pair.do(lambda k: k.setWhole(2, True), lambda pp, _at: pp.setWhole([w[0] for w in pp._whole].index(2), True))
    pair.do(lambda k: k.toggleSaved("Answers"), lambda pp, at: pp.setOut(at("Answers"), False))
    pair.do(lambda k: k.setWhole(2, False), lambda pp, _at: pp.setWhole([w[0] for w in pp._whole].index(2), False))
    pair.do(lambda k: k.toggleCut("Revision"), lambda pp, at: pp.setCut(at("Revision"), True))
    for _ in range(8):
        pair.kinds.undo()
        pair.old.undoEdit()
        assert _state(pair.new) == _state(pair.old)
    assert _state(pair.new)["steps"] == 0


def test_nothing_changed_is_no_undo_step(pair):
    k = pair.kinds
    was = _state(pair.new)
    assert k.rename("MCQs", "MCQs") == "" and k.rename("MCQs", "  MCQs ") == ""
    k.align("MCQs")
    k.setWhole(1, bool(pair.new._entry().plan.sections[1].whole))
    k.rename("no such kind", "Theory")
    k.toggleSaved("no such kind")
    assert _state(pair.new) == was and not pair.new.said


def test_a_step_that_would_undo_nothing_is_not_kept_and_redo_stays(pair):
    k, b = pair.kinds, pair.new
    k.toggleSaved("Answers")
    k.undo()
    was, edits = _state(b), b._entry().edits
    assert not k._one("MCQs", lambda plan, j: setattr(plan._rows[j], "use_here", True), lambda: "never said")
    assert _state(b) == was and b._entry().edits == edits and b.said[-1] == "Nothing was changed."
    k.redo()
    assert _row(k, "Answers")["saved"] == "Left out"


def test_a_part_he_named_stays_until_he_says_the_same_name_everywhere(pair):
    def his(plan):
        x = next(x for x in plan.sections[2].subsections if x.short == "MCQs")
        partnames.set_name(x, "Fast ones", keep_kind=True)
        x.by_hand = True
    pair.both(his)
    k = pair.kinds
    k.setMark("MCQs")
    r = _row(k, "MCQs")
    assert r["other"] == "1 named otherwise" and r["differs"] == 1
    assert k.current["canAlign"] and k.current["alignText"] == "Same name in every chapter"
    odd = [x for x in k.starts if x["why"]]
    assert [x["why"] for x in odd] == ["Named “Fast ones” there"]
    heard = []
    k.opening.connect(lambda *a: heard.append(a))
    k.openFirstOther("MCQs")
    assert heard == [("part", odd[0]["page"], odd[0]["y"])]
    pair.do(lambda k: k.rename("MCQs", "Quick test"), lambda pp, at: pp.setName(at("MCQs"), "Quick test"))
    assert "1 part you named or drew stayed as it was" in pair.new.said[-1]
    pair.do(lambda k: k.align("MCQs"), lambda pp, at: pp.setUseHere(at("MCQs"), True))
    assert not _parts(pair.new, "Fast ones") and _row(k, "MCQs")["differs"] == 0
    assert "has that name in every chapter now" in pair.new.said[-1]


def test_a_kind_he_drew_himself_everywhere_takes_the_name_too(pair):
    def his(plan):
        for s in plan.sections:
            for x in s.subsections:
                x.by_hand = x.by_hand or x.short == "Revision"
    pair.both(his)

    def there(pp, at):
        pp.setName(at("Revision"), "Recap")
        pp.setUseHere(at("Revision"), True)
    pair.do(lambda k: k.rename("Revision", "Recap"), there)
    assert _parts(pair.new, "Recap") and not _parts(pair.new, "Revision")


def test_two_headings_have_a_row_each(pair):
    pair.both(lambda plan: _two_kinds(plan))
    k = pair.kinds
    rows = [r for r in k.rows.rows if r["key"].startswith("Case-Based")]
    assert {r["printed"] for r in rows} == {"Competency Based Questions", "Case Study Based Multiple Choice Questions"}
    assert all(r["canOne"] and r["one"] == "A file each" for r in rows)
    assert not any(r["canOne"] for r in k.rows.rows if r not in rows)
    k.toggleOne(rows[0]["key"])
    assert [r["one"] for r in k.rows.rows if r["key"].startswith("Case-Based")] == ["One file", "One file"]


def test_saved_says_what_is_true(pair):
    k, plan = pair.kinds, pair.new._entry().plan
    k.toggleCut("MCQs")
    r = _row(k, "MCQs")
    assert (r["saved"], r["canSave"], r["cut"], r["canCut"]) == ("Not cut", False, False, True)
    assert "only a bookmark" in r["saveWhy"]
    was = _state(pair.new)
    k.toggleSaved("MCQs")                                       # grey: says why, changes nothing
    assert _state(pair.new) == was and pair.new.said[-1] == r["saveWhy"]
    k.undo()
    x = next(x for x in plan.sections[1].subsections if x.short == "Answers") if pair.new._entry().plan is plan else None
    x = x or _parts(pair.new, "Answers")[0]
    x = next(y for y in _parts(pair.new, "Answers") if y.start_page == x.start_page)
    x.left_out = True
    pair.new.left_out_as_is(pair.new._entry())
    pair.new._refresh_plan()
    assert _row(k, "Answers")["saved"] == "Some"
    k.toggleSaved("Answers")
    assert _row(k, "Answers")["saved"] == "Left out" and all(x.left_out for x in _parts(pair.new, "Answers"))
    k.setMark("Answers")
    assert all(x["out"] for x in k.starts)
    k.toggleSaved("Answers")
    assert _row(k, "Answers")["saved"] == "Yes" and not any(x.left_out for x in _parts(pair.new, "Answers"))


def test_the_notice_says_exactly_what_was_done_once(pair):
    k, b = pair.kinds, pair.new
    k.rename("MCQs", "Objective")
    assert b.said[-1] == "Every “MCQs” part is now called “Objective”. Ctrl+Z undoes it."
    n = len(b.said)
    k.toggleSaved("Answers")
    assert len(b.said) == n + 1 and "left out of the export" in b.said[-1]      # the plan's own words stand


# ---------------------------------------------------------------- (2) the mark, refusals, being hidden

def test_the_mark_follows_the_kind_never_the_row_number(pair):
    k = pair.kinds
    k.setMark("Short Answer")
    places = {(x["page"], x["y"]) for x in k.starts}
    k.rename("Short Answer", "MCQs")                                            # its key goes: two kinds are one now
    assert places <= {(x["page"], x["y"]) for x in k.starts}
    k.undo()
    assert k.current["key"] == "Short Answer" and {(x["page"], x["y"]) for x in k.starts} == places
    k.setMark("Theory")
    k.toggleSaved("Answers")                                                    # a press on another row's button
    k.undo()
    assert k.current["key"] == "Answers"                                        # Undo shows what it changed
    k.setMark("MCQs")
    for s in pair.new._entry().plan.sections:                                   # the kind goes altogether
        s.subsections = [x for x in s.subsections if x.short != "MCQs"]
    pair.new._refresh_plan()
    assert k.at == -1 and k.current["key"] == "" and k.starts == []
    was = _state(pair.new)
    k.toggleSaved(k.current["key"])
    assert _state(pair.new) == was


def test_an_empty_name_is_refused_and_its_words_stay(pair):
    k = pair.kinds
    was = _state(pair.new)
    assert k.rename("MCQs", "   ") == NO_NAME
    assert k.refused == {"key": "MCQs", "text": "   ", "why": NO_NAME}
    assert _state(pair.new) == was
    k.drop()
    assert k.refused["key"] == ""


def test_nothing_changes_while_its_files_are_written(pair):
    k, b = pair.kinds, pair.new
    was = _state(b)
    b._export_uid = b._entry().uid
    b.stateChanged.emit()
    assert k.locked == EXPORTING and k.count == len(_keys(k)) > 0               # still to be read
    assert not any(r["canSave"] or r["canOne"] or r["canCut"] for r in k.rows.rows)
    assert not b.said                                                          # looking says nothing
    assert k.rename("MCQs", "Objective") == EXPORTING and k.refused["text"] == "Objective"
    for fn in (lambda: k.toggleSaved("MCQs"), lambda: k.toggleCut("MCQs"), lambda: k.toggleOne("MCQs"),
               lambda: k.setWhole(1, True), k.undo, k.redo):
        n = len(b.said)
        fn()
        assert b.said[n:] == [EXPORTING]
    assert _state(b) == was
    b._export_uid = 0
    b.stateChanged.emit()
    assert k.locked == "" and _row(k, "MCQs")["canSave"]


def test_hidden_it_reads_nothing(pair, monkeypatch):
    k, b = pair.kinds, pair.new
    k.shown = False
    looks = []
    read = k._plan.look
    monkeypatch.setattr(k._plan, "look", lambda e: (looks.append(1), read(e)))
    b.stateChanged.emit()
    b.undoEdit()
    b.partsPlanVm.open()
    b.partsPlanVm.setName(1, "Recap")
    b.partsPlanVm.done()
    assert not looks
    k.shown = True
    assert looks == [1] and any(r["name"] == "Recap" for r in k.rows.rows)


def test_a_paper_book_and_no_book(pair):
    k, b = pair.kinds, pair.new
    papers = next(i for i, e in enumerate(b._entries) if e.has_plan and e.plan.mode.name == "SAMPLE_PAPERS")
    b.selectBook(papers)
    assert k.count == 0 and k.locked and k.starts == [] and k.wholes == []
    k.rename("MCQs", "x")
    k.toggleSaved("MCQs")
    k.step(1)
    assert k.menu("") == []
    b.selectBook(0)
    assert k.count and not k.locked and k.current["key"] == "Theory"


def test_open_at_marks_the_kind_of_the_part_there(pair):
    k = pair.kinds
    x = _parts(pair.new, "MCQs")[1]
    k.openAt(x.start_page, x.start_y)
    assert k.current["key"] == "MCQs"
    k.openAt(x.start_page + 1, 0.0)
    assert k.current["key"] in ("MCQs", "Short Answer")
    s = pair.new._entry().plan.sections[2]
    k.openAt(s.start_page, s.start_y)
    assert k.current["key"] == "Theory"
    k.openAt(1, 0.0)                                                            # the front pages: stays
    assert k.current["key"] == "Theory"


def test_the_menu_does_what_it_says_to_the_kind_it_was_asked_for(pair):
    k = pair.kinds
    items = {m["id"]: m for m in k.menu("Answers") if m["id"]}
    assert list(items) == ["rename", "out", "cut", "one", "align", "other", "wholes", "undo", "redo"]
    assert items["out"]["text"] == "Leave out every “Answers”" and items["out"]["keys"] == "L"
    assert [i for i, m in items.items() if m["on"]] == ["rename", "out", "cut", "wholes"]
    k.setMark("Theory")
    k.menuDo("out")
    assert _row(k, "Answers")["saved"] == "Left out" and k.current["key"] == "Answers"
    items = {m["id"]: m for m in k.menu("Answers") if m["id"]}
    assert items["out"]["text"] == "Put every “Answers” back" and items["undo"]["on"]
    k.menuDo("undo")
    assert _row(k, "Answers")["saved"] == "Yes"
    k.setMark("MCQs")
    page = k.starts[1]
    assert k.menu(page["key"])[0]["text"] == "Open it with the pages around it"
    heard = []
    k.opening.connect(lambda *a: heard.append(a))
    k.menuDo("open|" + page["key"])
    assert heard == [("part", page["page"], page["y"])]


# ---------------------------------------------------------------- (3) the screen

SCREEN = b"""import QtQuick
import QtQuick.Window
Window {
    id: win
    visible: true; width: 1014; height: 645; color: Press.bg
    property bool dark: false
    property string asked: ""
    property int backs: 0
    property var menuKey: ""
    onDarkChanged: Theme.dark = dark
    FocusScope {
        objectName: "workView"; anchors.fill: parent; focus: true
        Keys.onPressed: e => { if (view.handle(e, !!(e.modifiers & Qt.ControlModifier), !!(e.modifiers & Qt.ShiftModifier), !!(e.modifiers & Qt.AltModifier))) e.accepted = true }
        WorkKindsView { id: view; anchors.fill: parent; kinds: kindsVm
            onBack: win.backs += 1
            onAsk: w => win.asked = w
            onMenuAsked: (key, item, x, y) => win.menuKey = key }
    }
}"""


class Screen:
    def __init__(self, win, b, kinds, problems):
        self.win, self.b, self.kinds, self.problems = win, b, kinds, problems

    def item(self, name, need=True):
        found = [i for i in _walk(self.win.contentItem()) if i.objectName() == name and _shown(i)]
        assert found or not need, f"{name} is not shown"
        return found[0] if found else None

    def click(self, item, button=Qt.MouseButton.LeftButton, wait=60):
        item = self.item(item) if isinstance(item, str) else item
        p = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
        QTest.mouseClick(self.win, button, Qt.KeyboardModifier.NoModifier, QPoint(int(p.x()), int(p.y())))
        QTest.qWait(wait)

    def key(self, *keys, mod=Qt.KeyboardModifier.NoModifier):
        for k in keys:
            QTest.keyClick(self.win, k, mod)
            QTest.qWait(30)

    def type(self, text):
        for c in text:
            QTest.keyClick(self.win, c)
        QTest.qWait(30)

    def name_box(self, key):
        """The name box open on this kind."""
        self.click(f"workKindName_{_keys(self.kinds).index(key)}")
        box = self.item("workKindBox")
        assert box.hasActiveFocus() and box.property("about") == key
        return box

    @property
    def steps(self):
        return len(self.b._undo.get(self.b._entry().uid, []))


def _js(v):
    return v.toVariant() if hasattr(v, "toVariant") else v


def _walk(item):
    yield item
    for c in item.childItems():
        yield from _walk(c)


def _shown(item):
    while item is not None:
        if not item.isVisible():
            return False
        item = item.parentItem()
    return True


@pytest.fixture
def screen(qapp, tmp_path):  # noqa: F811
    problems = []
    bad = (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg)
    before = qInstallMessageHandler(lambda t, c, m: problems.append(m) if t in bad else None)
    b = _backend(tmp_path)
    k = WorkKinds(b)
    k.shown = True
    engine = QQmlApplicationEngine()
    b.provider = PageProvider(b)                          # (the engine does not keep Python alive for it)
    engine.addImageProvider("pages", b.provider)
    engine.rootContext().setContextProperty("app", b)
    engine.rootContext().setContextProperty("kindsVm", k)
    comp = QQmlComponent(engine)
    comp.setData(SCREEN, QUrl.fromLocalFile(str(QML / "x.qml")))
    win = comp.create()
    assert win is not None, comp.errorString()
    win.requestActivate()
    QTest.qWait(200)
    s = Screen(win, b, k, problems)
    yield s
    win.setProperty("dark", False)
    k.shutdown()
    b.shutdown()
    win.close()
    win.deleteLater()
    QTest.qWait(40)
    engine.deleteLater()
    QTest.qWait(40)
    qInstallMessageHandler(before)
    mine = [m for m in problems if "WorkKinds" in m or "WorkAsk" in m or "x.qml" in m]
    assert not mine, mine


def test_a_name_typed_goes_into_every_chapter_as_one_step(screen):
    s = screen
    s.name_box("MCQs")
    s.type("Quick test")
    s.key(Qt.Key.Key_Return)
    assert _parts(s.b, "Quick test") and not _parts(s.b, "MCQs") and s.steps == 1
    assert s.item("workKindBox", need=False) is None
    s.key(Qt.Key.Key_Z, mod=Qt.KeyboardModifier.ControlModifier)               # the keys are the screen's again
    assert _parts(s.b, "MCQs") and s.steps == 0
    s.key(Qt.Key.Key_Y, mod=Qt.KeyboardModifier.ControlModifier)
    assert _parts(s.b, "Quick test") and s.steps == 1


def test_the_keys_of_the_rows(screen):
    s, k = screen, screen.kinds
    keys = _keys(k)
    s.key(Qt.Key.Key_Down, Qt.Key.Key_Down)
    assert k.current["key"] == keys[2]
    s.key(Qt.Key.Key_L)
    assert k.rows.rows[2]["saved"] == "Left out" and s.steps == 1
    s.key(Qt.Key.Key_L)
    assert k.rows.rows[2]["saved"] == "Yes" and s.steps == 2
    s.key(Qt.Key.Key_Delete)
    s.key(Qt.Key.Key_L, mod=Qt.KeyboardModifier.AltModifier)
    s.key(Qt.Key.Key_L, mod=Qt.KeyboardModifier.ControlModifier)
    assert s.steps == 2
    s.key(Qt.Key.Key_F2)
    assert s.item("workKindBox").property("about") == keys[2]
    s.key(Qt.Key.Key_Tab)                                                       # nothing typed: on to the next name
    assert s.item("workKindBox").property("about") == keys[3] and s.steps == 2
    s.type("Drill")
    s.key(Qt.Key.Key_Tab)
    assert _parts(s.b, "Drill") and s.steps == 3 and s.item("workKindBox").property("about") == _keys(k)[4]
    s.key(Qt.Key.Key_Escape)
    assert s.item("workKindBox", need=False) is None and s.win.property("backs") == 0
    s.key(Qt.Key.Key_Menu)
    assert s.win.property("menuKey") == k.current["key"]
    s.key(Qt.Key.Key_Escape)
    s.key(Qt.Key.Key_W)
    assert s.win.property("backs") == 2


def test_a_held_key_does_a_thing_once(screen):
    s = screen
    s.kinds.toggleSaved("Answers")
    s.kinds.toggleSaved("Answers")
    s.kinds.setMark("MCQs")

    def held(key, text="", mod=Qt.KeyboardModifier.NoModifier):
        QCoreApplication.sendEvent(s.win, QKeyEvent(QEvent.Type.KeyPress, key, mod, text, True))
        QTest.qWait(20)
    held(Qt.Key.Key_L, "l")
    held(Qt.Key.Key_Z, "", Qt.KeyboardModifier.ControlModifier)
    held(Qt.Key.Key_Return, "\r")
    held(Qt.Key.Key_Escape)
    held(Qt.Key.Key_W, "w")
    assert s.steps == 2 and s.item("workKindBox", need=False) is None and s.win.property("backs") == 0
    held(Qt.Key.Key_Down)
    assert s.kinds.at == _keys(s.kinds).index("MCQs") + 1                       # the arrows do repeat
    s.key(Qt.Key.Key_Return)
    s.key(Qt.Key.Key_Return, Qt.Key.Key_Return)                                 # shuts it; the second is a bounce
    assert s.item("workKindBox", need=False) is None


def test_typed_words_outlive_a_new_list_and_stay_on_their_kind(screen):
    s = screen
    box = s.name_box("MCQs")
    s.type("Quick te")
    s.b.stateChanged.emit()
    plan = s.b._entry().plan
    plan.sections[1].subsections.insert(1, SubSection(plan.sections[1].start_page + 1, 0.3, SubKind.THEORY, "Activities",
                                                      Certainty.SURE, "", "Activities"))
    s.b._refresh_plan()                                                         # a new row: the rows move
    QTest.qWait(40)
    assert "Activities" in _keys(s.kinds)
    assert box.property("text") == "Quick te" and box.hasActiveFocus() and box.property("about") == "MCQs"
    row = s.item(f"workKindName_{_keys(s.kinds).index('MCQs')}")
    assert abs(row.mapToScene(QPointF(0, 0)).y() - box.mapToScene(QPointF(0, 0)).y()) < 1
    s.type("st")
    s.key(Qt.Key.Key_Return)
    assert _parts(s.b, "Quick test") and not _parts(s.b, "MCQs")


def test_leaving_a_name_by_the_mouse_keeps_it_on_its_own_kind(screen):
    s = screen
    s.name_box("MCQs")
    s.type("Quick test")
    s.click(f"workKindSaved_{_keys(s.kinds).index('Answers')}")
    assert _parts(s.b, "Quick test") and _row(s.kinds, "Answers")["saved"] == "Left out" and s.steps == 2


def test_a_refused_name_stays_with_its_reason(screen):
    s = screen
    box = s.name_box("MCQs")
    s.key(Qt.Key.Key_Delete)
    s.key(Qt.Key.Key_Return)
    assert box.hasActiveFocus() and s.item("workKindRefused").property("text") == NO_NAME and s.steps == 0
    s.key(Qt.Key.Key_Tab)
    assert box.hasActiveFocus() and box.property("about") == "MCQs"
    s.key(Qt.Key.Key_Escape)
    if box.isVisible():                                                         # (first Esc shut the list of names)
        s.key(Qt.Key.Key_Escape)
    assert not box.isVisible() and s.item("workKindRefused", need=False) is None
    assert _row(s.kinds, "MCQs")["name"] == "MCQs"


def test_ctrl_z_in_a_name_puts_the_words_back_first(screen):
    s = screen
    s.kinds.toggleSaved("Answers")
    box = s.name_box("MCQs")
    s.type("abc")
    s.key(Qt.Key.Key_Z, mod=Qt.KeyboardModifier.ControlModifier)
    assert box.property("text") == "MCQs" and s.steps == 1
    s.key(Qt.Key.Key_Z, mod=Qt.KeyboardModifier.ControlModifier)
    assert s.steps == 0 and not box.isVisible()


def test_the_list_of_names_is_picked_with_the_arrows(screen):
    s = screen
    box = s.name_box("MCQs")
    s.type("sh")
    assert s.item("workKindChoice_0") is not None and _js(box.property("choices"))[0] == "Short Answer"
    while box.property("pick") < 0:
        s.key(Qt.Key.Key_Down)
    want = _js(box.property("choices"))[box.property("pick")]
    s.key(Qt.Key.Key_Return)
    assert not _parts(s.b, "MCQs") and _parts(s.b, want) and s.steps == 1


def test_a_page_is_pressed_and_a_grey_button_says_why(screen):
    s = screen
    s.kinds.setMark("MCQs")
    QTest.qWait(60)
    heard = []
    s.kinds.opening.connect(lambda *a: heard.append(a))
    s.click("workKindStart_1")
    x = s.kinds.starts[1]
    assert heard == [("part", x["page"], x["y"])]
    s.click("workKindStart_1", Qt.MouseButton.RightButton)
    assert s.win.property("menuKey") == x["key"] and len(heard) == 1
    assert not s.item("workKindOne_1").isEnabled() and "chapter" in _row(s.kinds, "MCQs")["oneWhy"]
    s.click("workKindClose")
    assert s.win.property("backs") == 1


def test_chapters_kept_whole_one_tick_one_step(screen):
    s = screen
    plan = s.b._entry().plan
    s.click("workKindWholes", wait=120)
    n = next(i for i, w in enumerate(s.kinds.wholes) if not w["whole"] and plan.sections[w["index"]].subsections)
    at = s.kinds.wholes[n]["index"]
    s.click(f"workKindWhole_{n}")
    assert s.b._entry().plan.sections[at].keep_whole is True and s.steps == 1
    assert s.item(f"workKindWhole_{n}") is not None                             # still open for the next one
    s.key(Qt.Key.Key_Z, mod=Qt.KeyboardModifier.ControlModifier)
    assert not s.b._entry().plan.sections[at].whole and s.steps == 0
    s.key(Qt.Key.Key_Space)
    assert s.steps == 1
    s.key(Qt.Key.Key_Escape)
    assert s.item("workKindWhole_0", need=False) is None and s.win.property("backs") == 0
    s.key(Qt.Key.Key_Down)                                                      # the keys are the rows' again
    assert s.kinds.at >= 0


@pytest.mark.parametrize("size", [(1014, 645), (848, 596)])
def test_forty_pages_scroll_through_a_fixed_set_of_pictures(screen, size):
    s = screen
    s.win.resize(*size)
    plan = s.b._entry().plan
    sec = next(x for x in plan.sections if x.end_page - x.start_page >= 15)
    sec.subsections += [_case(sec.start_page + 1 + i // 4, 0.05 + 0.2 * (i % 4), COMP) for i in range(40)]
    sec.subsections.sort(key=lambda x: (x.start_page, x.start_y))
    s.b._refresh_plan()
    s.kinds.setMark("Case-Based")
    QTest.qWait(80)
    want = [x["text"] + f"@{x['y']:.3f}" for x in s.kinds.starts]
    assert len(want) == 40
    pages = s.item("workKindPages")

    def slots():
        return [i for i in _walk(pages) if i.objectName().startswith("workKindStart_")]
    made, seen = len(slots()), set()
    end = pages.property("contentHeight") - pages.height()
    for step in range(12):
        pages.setProperty("contentY", end * step / 11)
        QTest.qWait(10)
        top, there = pages.property("contentY"), {}
        for i in slots():
            one = _js(i.property("one"))
            if i.isVisible() and one:
                n = i.property("n")
                assert want[n] == one["text"] + f"@{one['y']:.3f}" and n not in there
                there[n] = i
                seen.add(n)
        cols, cell = pages.property("cols"), pages.property("cellH")
        for n in range(40):                                                     # every page in view has its picture
            if top < 3 + n // cols * cell + 112 and 3 + n // cols * cell < top + pages.height():
                assert n in there, (step, n)
    assert seen == set(range(40)) and len(slots()) == made < 40


def test_everything_fits_and_nothing_is_under_13_px(screen):
    s = screen
    _two_kinds(s.b._entry().plan)
    s.b._refresh_plan()
    s.kinds.setMark(TWO)
    for size in ((1014, 645), (848, 596)):
        s.win.resize(*size)
        QTest.qWait(80)
        for i in _walk(s.item("workKinds")):
            if not _shown(i) or not i.width():
                continue
            p = i.mapToScene(QPointF(0, 0))
            assert p.x() >= -1 and p.x() + i.width() <= size[0] + 1, (i.objectName(), i.property("text"), size)
            f = i.property("font")
            if i.property("text") and f is not None:
                assert f.pixelSize() >= 13, i.property("text")
        assert STUDY and s.item("workKindMore_" + str(_keys(s.kinds).index(TWO)))
