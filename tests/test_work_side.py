"""The new screen's left list (WorkList.qml) and right panel (WorkSide.qml), 28 Dec 2026.

They are tried here with a stand-in for app.work that holds the agreed names and writes down what it
is asked for: every case of the panel, every press, typed text, both window sizes. The real app.work
is tested in test_work_vm.py, the whole screen in test_work_window.py.
"""
from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest
from PySide6.QtCore import Property, QObject, QPoint, QPointF, Qt, QtMsgType, QUrl, Signal, Slot, qInstallMessageHandler
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
from PySide6.QtTest import QTest

from splitplus.ui.app import create_app
from splitplus.ui.listmodel import DictListModel

QML = Path(__file__).parent.parent / "splitplus" / "ui" / "qml"
KEYS = ["key", "head", "group", "st", "num", "title", "tail", "pageText", "on", "quiet", "count", "saves"]
NAMES = ["Theory", "MCQs", "Assertion-Reason", "Case-Based", "Very Short Answer", "Short Answer", "Long Answer",
         "Exercises", "Answers"]


# ---------------------------------------------------------------- the stand-in
def row(group, key, title, page="", num="", st="new", tail="", on=False, quiet=False):
    return dict(key=key, head=False, group=group, st=st, num=num, title=title, tail=tail, pageText=str(page),
                on=on, quiet=quiet, count=0, saves="")


def head(group, title, count):
    return dict(key="", head=True, group=group, st="", num="", title=title, tail="", pageText="", on=False,
                quiet=False, count=count, saves="")


def part(key, name, page, st="new", on=False, out=False):
    return dict(key=key, st=st, name=name, tail="not saved" if out else "", page=page, on=on, out=out)


def names(on=""):
    return [dict(n=i + 1, text=t, on=t == on) for i, t in enumerate(NAMES)]


NO_BOXES = dict(show=False, kind="chapter", title="Name", name="", canNumber=False, number="", startLabel="Starts on page",
                start=0, canStart=False, canOut=False, out=False, canSplit=False, note="")


def front(kind, key, heading, why, yes="", yes_key="Enter", no="", no_key="Del", boxes=None, **more):
    f = dict(kind=kind, key=key, what="chapter", sign="", left="", heading=heading, why=why, yes=yes,
             yesKey=yes_key if yes else "", no=no, noKey=no_key if no else "", extra=[], page=37, y=0.0, turn=-1,
             draft=False, line=True, lineMoves=True, lineText="", pageText="", pageNote="", hint="", before={},
             near=[], marks=[], leftOut=False, boxes={**NO_BOXES, **(boxes or {})}, names=[], partsHead="", parts=[],
             canAddPart=False, partsNote="", unreadNote="")
    f.update(more)
    return f


CHAPTER = dict(show=True, name="Goodwill: Nature and Valuation", canNumber=True, number="2", start=37, canStart=True,
               canOut=True, canSplit=True)
PARTS = [part("sec:2", "Theory", 37, on=True), part("part:2", "MCQs", 46), part("part:3", "Short Answer", 51),
         part("part:4", "Exercises", 52), part("part:5", "Answers", 54)]


def cases():
    """Every state of the right panel."""
    of4 = [part("sec:4", "Theory", 72), part("part:m", "MCQs", 87, "check", on=True), part("part:c", "Case-Based", 92),
           part("part:s", "Short Answer", 94), part("part:e", "Exercises", 97, out=True), part("part:a", "Answers", 99, "seen")]
    return {
        "question": front(
            "sec", "sec:6", "Does “Death of a Partner” start here?", "Two headings on the page look alike.",
            "Yes, it starts here", no="No, join it to the one before", sign="check", left="7 questions left", page=124,
            boxes={**CHAPTER, "name": "Death of a Partner", "number": "6", "start": 124},
            extra=[dict(id="other", text="It starts on page 123", keys="")],
            partsHead="Parts of chapter 6", parts=[], partsNote="No parts: it is saved whole.", canAddPart=True),
        "unread": front(
            "sec", "sec:13", "This page could not be read. Does “Ratio Analysis” start here?",
            "Windows could not read page 247, so the name comes from the contents page.", "Yes, it starts here",
            no="No, join it to the one before", sign="unread", left="the last question", page=247,
            boxes={**CHAPTER, "name": "Ratio Analysis", "number": "13", "start": 247}, unreadNote="Pages 247 and 248 could not be read.",
            partsHead="Parts of chapter 13", parts=PARTS, canAddPart=True),
        "part": front(
            "part", "part:m", "Does the part “MCQs” start here?", "Heading read as “MULTIPLE CHOCE QUESTIONS”.",
            "Yes, a part starts here", no="No, not a part", sign="check", left="8 questions left", page=87, y=.46,
            boxes=dict(show=True, kind="part", title="Part name", name="MCQs", startLabel="Begins on page", start=87,
                       canStart=True, canOut=True),
            names=names("MCQs"), partsHead="Parts of chapter 4", parts=of4, canAddPart=True),
        "page": front(
            "page", "page:88", "Turn this page the right way up?",
            "This page may be upside down. Its text is too faint to be sure.", "Yes, turn it", no="No, leave it",
            sign="check", left="7 questions left", page=88, turn=180, line=False, lineMoves=False,
            extra=[dict(id="left", text="Turn left", keys=""), dict(id="right", text="Turn right", keys="")],
            boxes=dict(canOut=True, note="It is in chapter 4, Admission of a Partner.")),
        "missing": front(
            "missing", "missing:205", "Is “Summary Table” a chapter that is not in the list?",
            "Its heading is as large as a chapter's.", "Yes, add it", no="No, leave it out", sign="check",
            left="3 questions left", page=205),
        "problem": front(
            "problem", "problem:1", "Two chapters begin on page 40", "Move one of them, or join them.",
            sign="check", left="2 questions left", extra=[dict(id="see", text="Show the first one", keys="Enter")]),
        "sure": front(
            "sec", "sec:2", "Goodwill: Nature and Valuation", "Not looked at yet. Pages 37 to 54.", "Looks right, go on",
            no="Not a start, join it to the one before", boxes=CHAPTER, partsHead="Parts of chapter 2", parts=PARTS,
            canAddPart=True),
        "newchapter": front(
            "new", "new", "Where does the new chapter begin?", "Go to the page and press the place where it begins.",
            "It begins on page 38", no="Cancel", no_key="Esc", page=38,
            boxes=dict(startLabel="Begins on page", start=38, canStart=True)),
        "newpart": front(
            "new", "new", "Where does the new part begin?", "Go to the page and press the place where it begins.",
            no="Cancel", no_key="Esc", what="part", page=38, names=names(),
            boxes=dict(kind="part", startLabel="Begins on page", start=38, canStart=True)),
        "paper": front(
            "sec", "sec:p3", "Sample Paper 3", "Not looked at yet. Pages 41 to 60.", "Looks right, go on",
            no="Not a start, join it to the one before", boxes={**CHAPTER, "name": "Sample Paper 3", "canNumber": False, "canSplit": False}),
        "frontpages": front(
            "sec", "sec:0", "Front pages", "Not saved. Pages 1 to 12.", "Leave it so, go on", page=1, line=False,
            boxes=dict(canOut=True, out=True)),
        "end": front(
            "end", "end", "Everything is checked", "No questions are open. All 15 starts looked at.",
            "Export chapters + parts (61)", "Ctrl+E", extra=[dict(id="exportChapters", text="Export chapters (15)", keys="")]),
    }


def book(on="part:m", needs=True):
    """The list of the drawing: 8 questions, 11 to look at, the rest done."""
    need = [row("need", "part:m", "MCQs", 87, "4", "check", "part"), row("need", "page:88", "Page 88", "", "", "check", "turn it?"),
            row("need", "sec:6", "Death of a Partner", 124, "6", "check"), row("need", "part:s8", "Short Answer", 173, "8", "check", "part"),
            row("need", "sec:9", "Forfeiture of Shares", 176, "9", "check"), row("need", "sec:t", "Summary Table", 205, "", "check"),
            row("need", "sec:11", "Redemption of Debentures", 213, "11", "check"), row("need", "sec:13", "Ratio Analysis", 247, "13", "unread")]
    look = [row("look", f"sec:{n}", t, p, str(n)) for n, t, p in (
        (1, "Accounting for Partnership Firms", 13), (2, "Goodwill: Nature and Valuation", 37),
        (3, "Change in Profit Sharing Ratio", 55), (4, "Admission of a Partner", 72), (5, "Retirement of a Partner", 101),
        (7, "Dissolution of a Firm", 138), (8, "Issue of Shares", 157), (10, "Issue of Debentures", 194),
        (12, "Financial Statements of a Company with a very long name that goes on and on without end", 229),
        (14, "Cash Flow Statement", 268))] + [row("look", "sec:pw", "Project Work", 291, quiet=True)]
    done = [row("done", "sec:0", "Front pages", 1, st="out", tail="not saved", quiet=True)]
    if not needs:
        done += [row("done", r["key"], r["title"], r["pageText"], r["num"], "seen") for r in need if r["key"].startswith("sec:")]
        need = []
    rows = [head("need", "Needs you", len(need)), *(need or [row("need", "", "No questions left.", st="", quiet=True)]),
            head("look", "Look at", len(look)), *look, head("done", "Done", len(done) - 1), *done]
    for r in rows:
        r["on"] = r["key"] == on and not r["head"]
    return rows


class Work(QObject):
    told = Signal()
    shownChanged = Signal()
    editBox = Signal(str)

    def __init__(self):
        super().__init__()
        self.rows_model = DictListModel(KEYS, self)
        self.rows_model.set_rows(book())
        self._front = cases()["sure"]
        self.calls: list[tuple] = []
        self.answers: dict = {}              # what the app would do on a call, e.g. {"rename": fn}

    rows = Property(QObject, lambda s: s.rows_model, constant=True)
    front = Property("QVariantMap", lambda s: s._front, notify=told)

    def set(self, f, rows=None):
        if rows is not None:
            self.rows_model.set_rows(rows)
        self._front = f
        self.told.emit()

    def change(self, **more):
        boxes = more.pop("boxes", {})
        self.set({**self._front, **more, "boxes": {**self._front["boxes"], **boxes}})

    def _did(self, *what):
        self.calls.append(what)
        if what[0] in self.answers:
            self.answers[what[0]](*what[1:])

    @Slot(str)
    def open(self, key): self._did("open", key)
    @Slot()
    def openNeed(self): self._did("openNeed")
    @Slot()
    def openLook(self): self._did("openLook")
    @Slot()
    def yes(self): self._did("yes")
    @Slot()
    def no(self): self._did("no")
    @Slot(str)
    def extra(self, i): self._did("extra", i)
    @Slot(int)
    def step(self, by): self._did("step", by)
    @Slot(str)
    def typePage(self, t): self._did("typePage", t)
    @Slot(str)
    def rename(self, t): self._did("rename", t)
    @Slot(str)
    def renumber(self, t): self._did("renumber", t)
    @Slot(str, str, str)
    def keepOn(self, key, what, t): self._did("keepOn", key, what, t)
    @Slot(int)
    def nameKey(self, n): self._did("nameKey", n)
    @Slot(str, result=list)
    def nameChoices(self, t): return [n for n in NAMES if t.lower() in n.lower()]
    @Slot(str, result=str)
    def nameHint(self, t): return ""
    @Slot()
    def newPart(self): self._did("newPart")
    @Slot()
    def newChapter(self): self._did("newChapter")
    @Slot()
    def leaveOut(self): self._did("leaveOut")
    @Slot()
    def leavePage(self): self._did("leavePage")
    @Slot()
    def undo(self): self._did("undo")


class Plan(QObject):
    def __init__(self):
        super().__init__()
        self.opened = 0

    @Slot()
    def open(self): self.opened += 1


class App(QObject):
    kindWanted = Signal(int, float)

    def __init__(self, work, plan):
        super().__init__()
        self._w, self._p = work, plan
        self.kindWanted.connect(lambda *_: plan.open())          # (the new table of all parts, no longer the old box)

    work = Property(QObject, lambda s: s._w, constant=True)
    partsPlan = Property(QObject, lambda s: s._p, constant=True)


SCREEN = b"""import QtQuick
import QtQuick.Window
Window {
    id: win
    visible: true; width: 1266; height: 689; color: Press.bg
    property var asked: []
    property string pressed: ""
    property bool dark: false
    onDarkChanged: Theme.dark = dark
    FocusScope {
        objectName: "workView"; anchors.fill: parent; focus: true
        Keys.onPressed: e => { win.pressed += e.text; e.accepted = true }
        WorkList { id: list; y: 44; height: parent.height - 44; width: 252
            onMenuAsked: (key, item, x, y) => win.asked = [key, Math.round(item.mapToItem(null, x, y).x), Math.round(item.mapToItem(null, x, y).y)] }
        WorkSide { id: side; y: 44; height: parent.height - 44; width: 276; anchors.right: parent.right
            onMenuAsked: (key, item, x, y) => win.asked = [key, Math.round(item.mapToItem(null, x, y).x), Math.round(item.mapToItem(null, x, y).y)] }
    }
    function edit(what, first) { return side.edit(what, first) }
    function leave() { side.settle() }
}"""


class Screen:
    def __init__(self, engine, win, work, plan, problems):
        self.engine, self.win, self.work, self.plan, self.problems = engine, win, work, plan, problems

    def fresh(self, name="sure", size=(1266, 689), rows=None, dark=False):
        self.win.leave()
        self.win.resize(*size)
        self.win.setProperty("dark", dark)
        self.work.answers.clear()
        self.work.set(cases()["end"], [head("need", "Needs you", 0)])      # nothing left of the test before
        QTest.qWait(30)
        self.work.set(cases()[name], book() if rows is None else rows)
        QTest.qWait(80)
        self.item("workSide").setProperty("answered", 0)     # past the guard against a double press
        self.work.calls.clear()
        self.plan.opened = 0
        self.win.setProperty("asked", [])
        self.win.setProperty("pressed", "")
        return self

    def item(self, name, need=True):
        found = [i for i in walk(self.win.contentItem()) if i.objectName() == name and shown(i)]
        assert found or not need, f"{name} is not shown"
        return found[0] if found else None

    def click(self, item, button=Qt.MouseButton.LeftButton, at=None, wait=60):
        item = self.item(item) if isinstance(item, str) else item
        x, y = at or (item.width() / 2, item.height() / 2)
        p = item.mapToScene(QPointF(x, y))
        QTest.mouseClick(self.win, button, Qt.KeyboardModifier.NoModifier, QPoint(int(p.x()), int(p.y())))
        QTest.qWait(wait)

    def key(self, k, mod=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(self.win, k, mod)
        QTest.qWait(40)

    def type(self, text):
        for c in text:
            QTest.keyClick(self.win, c)
        QTest.qWait(30)

    @property
    def calls(self):
        return self.work.calls

    @property
    def focus(self):
        return self.win.activeFocusItem().objectName()

    def asked(self):
        v = self.win.property("asked")
        return v.toVariant() if hasattr(v, "toVariant") else v


def walk(item):
    yield item
    for c in item.childItems():
        yield from walk(c)


def shown(item):
    while item is not None:
        if not item.isVisible():
            return False
        item = item.parentItem()
    return True


def box_of(item):
    p = item.mapToScene(QPointF(0, 0))
    return p.x(), p.y(), p.x() + item.width(), p.y() + item.height()


@pytest.fixture(scope="module")
def made():
    problems: list[str] = []
    bad = (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg)
    before = qInstallMessageHandler(lambda t, c, m: problems.append(m) if t in bad else None)
    create_app(["test"])
    work, plan = Work(), Plan()
    app = App(work, plan)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("app", app)
    comp = QQmlComponent(engine)
    comp.setData(SCREEN, QUrl.fromLocalFile(str(QML / "x.qml")))
    win = comp.create()
    assert win is not None, comp.errorString()
    QTest.qWait(150)
    yield Screen(engine, win, work, plan, problems)
    win.close()
    win.deleteLater()
    QTest.qWait(50)
    engine.deleteLater()
    QTest.qWait(50)
    qInstallMessageHandler(before)
    del app


@pytest.fixture
def s(made):
    made.problems.clear()
    yield made.fresh()
    QTest.qWait(30)
    assert [p for p in made.problems if "qml" in p.lower()] == []


ENTER, ESC = Qt.Key.Key_Return, Qt.Key.Key_Escape
RIGHT = Qt.MouseButton.RightButton
SIZES = [(1266, 689), (1100, 640)]


# ---------------------------------------------------------------- the left list
def test_the_three_groups_and_their_headings(s):
    names_ = [i.objectName() for i in walk(s.item("workListFlick")) if i.objectName().startswith("workHead_") and shown(i)
              and "Line" not in i.objectName()]
    assert names_ == ["workHead_need", "workHead_look", "workHead_done"]
    s.click("workHead_needLinePress")
    s.click("workHead_lookLinePress")
    assert s.calls == [("openNeed",), ("openLook",)]
    assert s.item("workHead_doneLinePress").property("enabled") is False


def test_several_at_once_opens_its_menu_under_the_button(s):
    b = s.item("workHead_needLineMore")
    s.click(b)
    key, x, y = s.asked()
    left, top, right, bottom = box_of(b)
    assert key == "needs" and abs(x - left) <= 1 and 0 < y - bottom < 8


def test_no_questions_left(s):
    s.fresh(rows=book("sec:2", needs=False))
    texts = [i.property("text") for i in walk(s.item("workNone_need")) if i.property("text")]
    assert texts == ["No questions left."]
    assert s.item("workHead_needLineMore", need=False) is None
    assert s.item("workHead_needLinePress").property("enabled") is False
    s.click("workNone_need")
    assert s.calls == []


def test_a_row_opens_what_it_names_and_its_menu(s):
    s.click("workRow_sec:6")
    assert s.calls == [("open", "sec:6")]
    r = s.item("workRow_page:88")
    s.click(r, RIGHT, at=(40, 10))
    x, y, *_ = box_of(r)
    assert s.asked() == ["page:88", round(x + 40), round(y + 10)] and len(s.calls) == 1


def test_a_long_title_is_cut_after_two_lines_and_a_short_one_is_whole(s):
    def name(key):
        return next(i for i in walk(s.item("workRow_" + key)) if i.objectName() == "workRowName")
    assert name("sec:12").property("truncated") and name("sec:12").property("lineCount") == 2
    assert not name("sec:1").property("truncated")
    assert not name("part:m").property("truncated") and "part" in name("part:m").property("text")


def test_a_title_is_never_read_as_markup(s):
    s.fresh(rows=[head("look", "Look at", 1), row("look", "sec:1", "Costs <b>& more", 5, "1")])
    n = next(i for i in walk(s.item("workRow_sec:1")) if i.objectName() == "workRowName")
    assert "&lt;b&gt;&amp; more" in n.property("text")


def long_book(on, n=120, asks=()):
    need = [row("need", f"sec:{i}", f"Chapter number {i}", i * 5, str(i), "check") for i in asks]
    look = [row("look", f"sec:{i}", f"Chapter number {i}" + (" with a longer name on two lines" if i % 3 == 0 else ""),
                i * 5, str(i)) for i in range(1, n + 1) if i not in asks]
    rows = [head("need", "Needs you", len(need)), *need, head("look", "Look at", len(look)), *look,
            head("done", "Done", 0)]
    for r in rows:
        r["on"] = r["key"] == on and not r["head"]
    return rows


def test_the_row_in_front_comes_into_view_and_his_own_scrolling_stays(s):
    s.fresh(rows=long_book("sec:1"))
    flick = s.item("workListFlick")
    assert flick.property("contentY") == 0
    s.work.set(s.work._front, long_book("sec:90"))
    QTest.qWait(80)
    x, y, right, bottom = box_of(s.item("workRow_sec:90"))
    assert 44 + 32 <= y and bottom <= 689
    s.item("workHeadStuck")                  # the heading of the group stays on top
    # he scrolls away: a refresh that moves nothing leaves him there
    flick.setProperty("contentY", 200)
    s.work.set(s.work._front, [{**r, "count": 5} if r["head"] else r for r in long_book("sec:90")])
    QTest.qWait(80)
    assert flick.property("contentY") == 200


def test_an_answer_does_not_make_the_list_jump(s):
    """A row goes from Needs you to Done above what he sees: what he sees stays where it is."""
    s.fresh(rows=long_book("sec:60", asks=(2, 4, 6)))
    flick = s.item("workListFlick")
    before = box_of(s.item("workRow_sec:58"))[1]
    assert flick.property("contentY") > 0
    s.work.set(s.work._front, long_book("sec:60", asks=(4, 6)))
    QTest.qWait(80)
    # chapter 2 is back in the group he looks at, above him: one row went and one came
    assert abs(box_of(s.item("workRow_sec:58"))[1] - before) <= 1
    s.work.set(s.work._front, long_book("sec:60", asks=()))
    QTest.qWait(80)
    assert abs(box_of(s.item("workRow_sec:58"))[1] - before) <= 1


def test_the_rows_are_not_made_again_for_an_answer(s):
    """120 chapters: an answer costs no new rows, so it is quick and no press loses its row."""
    s.fresh(rows=long_book("sec:60", asks=(2, 4)))
    old = s.item("workRow_sec:60")
    s.work.set(s.work._front, long_book("sec:61", asks=(4,)))
    QTest.qWait(80)
    assert old.objectName().startswith("workRow_") and shown(old)


def test_papers_have_no_column_for_numbers(s):
    s.fresh("paper", rows=[head("look", "Look at", 1), row("look", "sec:p3", "Sample Paper 3", 41, on=True)])
    n = next(i for i in walk(s.item("workRow_sec:p3")) if i.objectName() == "workRowName")
    assert n.x() == 30


# ---------------------------------------------------------------- the right panel: every case
@pytest.mark.parametrize("case,there,gone", [
    ("question", "workSign workLeft workYes workNo workExtra_other workName workNumber workStart workEarlier workLater "
                 "workOut workSplit workMore workAddPart workPartsNote", "workNameKey_1 workEverywhere"),
    ("unread", "workSign workUnread workYes workNo workPart_sec:2", "workNameKey_1"),
    ("part", "workSign workYes workNo workName workNameKey_1 workNameKey_9 workStart workOut workEverywhere workPart_part:m",
             "workNumber workSplit"),
    ("page", "workSign workYes workNo workExtra_left workExtra_right workOut workMore workNote",
             "workName workStart workNumber workSplit workParts"),
    ("missing", "workSign workYes workNo", "workName workParts workOut workMore"),
    ("problem", "workSign workExtra_see", "workYes workNo workName workParts"),
    ("sure", "workYes workNo workName workNumber workStart workOut workSplit workMore workPart_sec:2", "workSign workNameKey_1"),
    ("newchapter", "workYes workNo workStart workEarlier workLater", "workName workParts workOut workSplit workMore workNameKey_1"),
    ("newpart", "workNo workStart workNameKey_1 workNameKey_9", "workYes workName workParts workOut workEverywhere"),
    ("paper", "workYes workNo workName workStart workOut", "workNumber workSplit workParts workAddPart"),
    ("frontpages", "workYes workOut", "workNo workName workStart workSplit workParts"),
    ("end", "workYes workExtra_exportChapters", "workNo workName workParts workMore workOut"),
])
def test_what_each_case_shows(s, case, there, gone):
    s.fresh(case)
    for n in there.split():
        s.item(n)
    for n in gone.split():
        assert s.item(n, need=False) is None, n
    assert s.item("workHeading").property("text") == cases()[case]["heading"]


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("case", list(cases()))
def test_nothing_is_cut_off_or_too_small(s, case, size):
    """No text under 13 px; the answers always whole in sight; the rest inside or to be scrolled to."""
    s.fresh(case, size)
    w, h = size
    for i in walk(s.item("workView")):
        text = i.property("text")
        if not text or not shown(i) or not isinstance(text, str):
            continue
        font = i.property("font")
        assert font.pixelSize() >= 13, text
        if i.property("truncated"):
            assert "very long name" in text, f"cut short: {text}"
    for n in ("workYes", "workNo", "workHeading", "workWhy", "workLeft"):
        i = s.item(n, need=False)
        if i is not None:
            x, y, right, bottom = box_of(i)
            assert w - 276 < x and right <= w and 44 <= y and bottom <= h, n
    low = s.item("workLow")
    end = low.property("contentHeight")
    for n in ("workName", "workNumber", "workStart", "workEarlier", "workLater", "workOut", "workSplit", "workMore",
              "workEverywhere", "workNote", "workAddPart", "workNameKey_9"):
        i = s.item(n, need=False)
        if i is None:
            continue
        x, y, right, bottom = box_of(i)
        assert w - 276 < x and right <= w - 8, n
        if n != "workNameKey_9" or case != "newpart":
            assert bottom - box_of(low)[1] + low.property("contentY") <= max(end, low.height()) + 1, n
    # neighbours do not lie over each other
    for a, b in (("workNumber", "workStart"), ("workStart", "workEarlier"), ("workEarlier", "workLater")):
        a, b = s.item(a, need=False), s.item(b, need=False)
        if a and b:
            assert box_of(a)[2] < box_of(b)[0]


@pytest.mark.parametrize("size", SIZES)
def test_a_part_question_leaves_room_for_the_parts(s, size):
    s.fresh("part", size)
    low, flick = s.item("workLow"), s.item("workPartsFlick")
    assert flick.height() >= 72              # three rows at least
    assert low.property("contentHeight") <= low.height()     # all of it in sight, nothing to scroll but the parts
    assert box_of(s.item("workPart_part:m"))[3] <= size[1]


def test_a_very_long_question_keeps_its_answers_in_sight(s):
    f = cases()["part"]
    f["heading"] = "Does the part “" + "A name that is far too long for this panel " * 6 + "” start here?"
    f["why"] = "Because " + "the heading on this page was read in a way that is hard to believe, " * 8
    s.fresh("part", (1100, 640))
    s.work.set(f)
    QTest.qWait(60)
    assert box_of(s.item("workNo"))[3] <= 640
    low = s.item("workLow")
    assert low.property("interactive")       # the corrections scroll under them
    s.win.edit("page", "")
    QTest.qWait(30)
    x, y, right, bottom = box_of(s.item("workStart"))
    assert box_of(low)[1] <= y and bottom <= 640


# ---------------------------------------------------------------- the right panel: presses
def test_the_answers(s):
    s.fresh("question")
    for name, call in (("workYes", ("yes",)), ("workNo", ("no",)), ("workExtra_other", ("extra", "other"))):
        s.click(name, wait=450)
        assert s.calls.pop() == call
    s.fresh("page")
    s.click("workExtra_left")
    s.click("workOut")
    assert s.calls == [("extra", "left"), ("leavePage",)]


def test_a_double_press_answers_once(s):
    s.fresh("question")
    s.click("workYes", wait=20)
    s.click("workYes", wait=20)
    s.click("workNo", wait=20)
    assert s.calls == [("yes",)]


def test_the_corrections(s):
    for name in ("workEarlier", "workLater", "workOut", "workSplit", "workAddPart"):
        s.click(name)
    assert s.calls == [("step", -1), ("step", 1), ("leaveOut",), ("newChapter",), ("newPart",)]
    more = s.item("workMore")
    s.click(more)
    assert s.asked()[0] == "sec:2" and abs(s.asked()[1] - box_of(more)[0]) <= 1


def test_the_words_of_leave_out(s):
    def words(case, **boxes):
        s.fresh(case)
        s.work.change(boxes=boxes)
        QTest.qWait(30)
        return s.item("workOut").property("text")
    assert words("sure") == "Leave out" and words("sure", out=True) == "Put it back"
    assert words("frontpages") == "Save them too" and words("frontpages", out=False) == "Leave them out"
    assert words("page") == "Leave the page out" and words("page", out=True) == "Keep the page"


def test_the_nine_names(s):
    s.fresh("part")
    s.click("workNameKey_4")
    assert s.calls == [("nameKey", 4)]
    s.click("workEverywhere")
    assert s.plan.opened == 1
    s.fresh("newpart")
    s.click("workNameKey_2")
    assert s.calls == [("nameKey", 2)]


def test_a_part_row_opens_it_and_its_menu(s):
    s.click("workPart_part:3")
    assert s.calls == [("open", "part:3")]
    s.click("workPart_part:4", RIGHT)
    assert s.asked()[0] == "part:4" and len(s.calls) == 1


def test_a_long_list_of_parts_shows_the_one_in_front(s):
    many = [part(f"part:{i}", f"Part {i}", 40 + i, on=i == 25) for i in range(30)]
    f = {**cases()["part"], "parts": many}
    s.fresh("part")
    s.work.set(f)
    QTest.qWait(80)
    flick = s.item("workPartsFlick")
    top, bottom = box_of(flick)[1], box_of(flick)[3]
    x, y, right, b = box_of(s.item("workPart_part:25"))
    assert top <= y and b <= bottom + 1
    flick.setProperty("contentY", 0)         # he scrolls; a refresh leaves him there
    s.work.change(left="6 questions left")
    QTest.qWait(80)
    assert flick.property("contentY") == 0


# ---------------------------------------------------------------- the boxes
def test_enter_keeps_the_name_and_gives_the_keys_back(s):
    s.work.answers["rename"] = lambda t: s.work.change(boxes=dict(name=t))
    s.win.edit("name", "")
    s.type("Goodwill")
    assert s.focus == "workName" and s.win.property("pressed") == ""      # letters are letters in a box
    s.key(ENTER)
    assert s.calls == [("rename", "Goodwill")] and s.focus == "workView"
    assert s.item("workName").property("text") == "Goodwill"
    s.type("l")
    assert s.win.property("pressed") == "l"


def test_esc_puts_the_old_words_back(s):
    s.win.edit("name", "")
    s.type("Nonsense")
    s.key(ESC)
    assert s.calls == [] and s.focus == "workView"
    assert s.item("workName").property("text") == "Goodwill: Nature and Valuation"


def test_a_name_the_app_refuses_is_the_old_one_again(s):
    s.win.edit("number", "")
    s.type("99")
    s.key(ENTER)
    QTest.qWait(40)
    assert s.calls == [("renumber", "99")] and s.item("workNumber").property("text") == "2"


def test_a_refresh_does_not_wipe_what_he_types(s):
    s.win.edit("name", "")
    s.type("Half a na")
    s.work.change(left="6 questions left", why="Looked at. Pages 37 to 54.", boxes=dict(name="Found meanwhile"))
    QTest.qWait(40)
    assert s.item("workName").property("text") == "Half a na" and s.focus == "workName"
    s.type("me")
    s.key(ENTER)
    assert s.calls == [("rename", "Half a name")]


@pytest.mark.parametrize("press,then", [("workRow_sec:3", ("open", "sec:3")), ("workPart_part:3", ("open", "part:3")),
                                        ("workYes", ("yes",)), ("workHead_lookLinePress", ("openLook",)),
                                        ("workSplit", ("newChapter",))])
def test_leaving_the_box_by_a_press_keeps_the_name_first(s, press, then):
    s.win.edit("name", "")
    s.type("New words")
    s.click(press)
    assert s.calls == [("rename", "New words"), then] and s.focus == "workView"


def test_a_name_is_kept_on_its_own_chapter_when_another_comes_in_front(s):
    s.win.edit("name", "")
    s.type("For two")
    s.work.set(cases()["question"])
    QTest.qWait(40)
    assert s.calls == [("keepOn", "sec:2", "name", "For two")]
    assert s.item("workName").property("text") == "Death of a Partner"
    assert s.item("workNumber").property("text") == "6"


def test_a_page_he_typed_is_dropped_when_another_comes_in_front(s):
    """A typed page is only a move shown, and a move not kept goes when he goes elsewhere."""
    s.win.edit("page", "4")
    s.type("1")
    s.work.set(cases()["question"])
    QTest.qWait(40)
    assert s.calls == [] and s.item("workStart").property("text") == "124"


def test_a_digit_begins_the_page_box(s):
    s.win.edit("page", "4")
    s.type("1")
    s.key(ENTER)
    assert s.calls == [("typePage", "41")] and s.focus == "workView"


def test_the_box_of_something_not_shown_takes_no_keys(s):
    s.fresh("page")
    assert s.win.edit("name", "") is False and s.focus == "workView"


def test_ctrl_z_in_an_untouched_box_undoes_in_the_book(s):
    s.win.edit("name", "")
    s.key(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert s.calls == [("undo",)]
    s.type("abc")
    s.key(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert s.calls == [("undo",)]            # now it takes back the typing


def test_a_part_name_is_offered_from_the_list(s):
    s.fresh("part")
    s.win.edit("name", "")
    s.type("short")
    s.key(Qt.Key.Key_Down)
    s.key(Qt.Key.Key_Down)
    assert s.item("workName").property("text") == "Short Answer"
    s.key(ENTER)
    assert s.calls == [("rename", "Short Answer")]
    # his own words stay his own when he picks nothing
    s.work.calls.clear()
    s.win.edit("name", "")
    s.type("Very")
    s.key(ENTER)
    assert s.calls == [("rename", "Very")]


def test_a_press_on_an_offered_name_takes_it(s):
    s.fresh("part")
    s.win.edit("name", "")
    s.type("case")
    QTest.qWait(60)
    s.click("workNameOffer_0")
    assert s.calls == [("rename", "Case-Based")] and s.focus == "workView"


def test_a_name_key_wins_over_half_typed_words(s):
    s.fresh("part")
    s.win.edit("name", "")
    s.type("Cas")
    s.key(ESC)
    s.win.edit("name", "")
    s.type("qq")                             # nothing on the list fits: no list in the way
    s.click("workNameKey_4")
    assert s.calls == [("nameKey", 4)]


# ---------------------------------------------------------------- pictures, on request
@pytest.mark.skipif(not os.environ.get("SPLITPLUS_SHOT"), reason="only to look at it")
def test_pictures(s):
    out = Path(os.environ["SPLITPLUS_SHOT"])
    for size in SIZES:
        for dark in (False, True):
            for case in cases():
                f = cases()[case]
                s.fresh(case, size, rows=book(f["key"], needs=bool(f["left"])), dark=dark)
                s.win.grabWindow().save(str(out / f"{size[0]}-{'dark' if dark else 'light'}-{case}.png"))
    s.fresh("sure")
