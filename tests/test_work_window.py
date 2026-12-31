"""The new working screen in the window (Preview only): when it shows, what each key, button and menu of
it does, and that the keys always come back. With the Preview off nothing of it is there.

Two windows: one whose app.work only writes down what it is asked (every key of the table, exactly), one with
the real app.work (the way there and back, dialogs, a chapter file). Off-screen, made-up books."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtCore import (Property, QMetaObject, QMimeData, QObject, QPoint, QPointF, Qt, QtMsgType, QUrl,  # noqa: E402
                            Signal, Slot, qInstallMessageHandler)
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QGuiApplication  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.library import Library  # noqa: E402
from splitplus.quality import QualityReport  # noqa: E402
from splitplus.ui.app import create_app, create_engine  # noqa: E402
from splitplus.ui.listmodel import DictListModel  # noqa: E402
from splitplus.ui.models import Backend  # noqa: E402
from tests.test_ui_wiring import TITLES, _with_parts, make_book, ready, wait_until  # noqa: E402

K, M, B = Qt.Key, Qt.KeyboardModifier, Qt.MouseButton
NONE, CTRL, SHIFT, ALT = M.NoModifier, M.ControlModifier, M.ShiftModifier, M.AltModifier
LONG = "The Made Up Book of Accounts for Class Twelve with Many Solved Examples and Sample Papers Part One"

ROLES = ["key", "head", "group", "st", "num", "title", "tail", "pageText", "on", "quiet", "count"]
BOXES = dict(show=True, kind="chapter", title="Name", name="Goodwill", canNumber=True, number="2", startLabel="Starts on page",
             start=13, canStart=True, canOut=True, out=False, canSplit=True, note="")
FRONT = dict(kind="sec", key="s1", what="", sign="check", left="2 questions left", heading="Does Chapter 2 start here?",
             why="The heading is not clear.", yes="Yes, start it here", yesKey="Enter", no="No, join it to the one before",
             noKey="Del", extra=[], page=13, y=0.0, turn=-1, draft=False, line=True, lineMoves=False, lineText="Chapter 2 begins",
             pageText="Page 13", pageNote="begins at the top", hint="", before=dict(page=12, text="Page 12", note=""),
             near=[dict(page=p, label=str(p), cur=p == 13) for p in range(9, 17)], marks=[], leftOut=False, boxes=BOXES,
             names=[], dropText="", next=None, partsHead="Parts of chapter 2", parts=[], canAddPart=True, partsNote="", unreadNote="")
CARDS = [dict(key=f"s{i}", num=str(i + 1), title=t, page=1 + 12 * i, y=0.0, canNumber=True, leftOut=False)
         for i, t in enumerate(TITLES[:3])]
LOOK = dict(cards=CARDS, focus=1, said="0 of 3 starts looked at.", yes="All three look right, next", canBack=False)


SLOTS = dict(refresh=(), open=(str,), openNeed=(), openLook=(), yes=(), no=(), extra=(str,), escape=(), goPage=(int,),
             goPlace=(int, float), step=(int,), lineStep=(int,), typePage=(str,), rename=(str,), renumber=(str,),
             keepOn=(str, str, str), nameKey=(int,), cardFocus=(int,), cardStep=(int,), cardOpen=(int,),
             cardRename=(int, str), cardNumber=(int, str), cardPage=(int, str), cardNudge=(int, int), lookBack=(),
             walk=(int,), walkPart=(int,), nextQuestion=(), newPart=(), newChapter=(), joinNext=(), leaveOut=(),
             keepWhole=(), notLooked=(), turn=(int,), leavePage=(), openPlaceOf=(str,), undo=(), redo=(), throwAway=(), menuDo=(str,))


def _slot(name, *types):
    def f(self, *a):
        self.calls.append((name, *a))
        if name == "escape" and self._front["draft"]:
            self.show()
    f.__name__ = name
    return Slot(*types)(f)


class Asked(QObject):
    """app.work that does nothing but write down what it is asked."""
    told, shownChanged = Signal(), Signal()
    editBox, goOld = Signal(str), Signal(int)
    for _name, _types in SLOTS.items():
        locals()[_name] = _slot(_name, *_types)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.calls: list[tuple] = []
        self._front, self._look, self._shown = dict(FRONT), dict(LOOK), False
        self._rows = DictListModel(ROLES)
        self._rows.set_rows([dict(key="", head=True, group="need", st="", num="", title="Needs you", tail="", pageText="",
                                  on=False, quiet=False, count=2)])

    def show(self, **front):
        self._front = {**FRONT, "place": "chapters", **front}
        self.told.emit()

    def did(self):
        out, self.calls = self.calls, []
        return out

    rows = Property(QObject, lambda s: s._rows, constant=True)
    front = Property("QVariantMap", lambda s: s._front, notify=told)
    look = Property("QVariantMap", lambda s: s._look, notify=told)
    canThrowAway = Property(bool, lambda s: True, notify=told)
    needCount = Property(int, lambda s: 2, notify=told)
    places = Property("QVariantMap", lambda s: {"chapters": 2, "parts": 0, "pages": 0}, notify=told)

    def _set_shown(self, on):
        self._shown = on
    shown = Property(bool, lambda s: s._shown, _set_shown, notify=shownChanged)

    @Slot(str, result=str)
    def words(self, text):
        return text

    @Slot(str, int, float, result="QVariantList")
    def menu(self, key, page, y):
        self.calls.append(("menu", key, page))
        return [dict(id="open", text="Open it", keys="", on=True), dict(id=""), dict(id="rename", text="Rename", keys="F2", on=True)]


class AskedBackend(Backend):
    def _asked(self):
        if not hasattr(self, "_asked_work"):
            self._asked_work = Asked(self)
        return self._asked_work
    work = Property(QObject, _asked, constant=True)


def walk(item):
    for c in item.childItems():
        yield c
        yield from walk(c)


def _is_a(o, name):
    mo = o.metaObject()
    while mo is not None:
        if mo.className() == name:
            return True
        mo = mo.superClass()
    return False


class Window:
    def __init__(self, tmp, cls=Backend, preview=True, name="a.pdf"):
        self.tmp = tmp
        self.b = cls(settings_path=tmp / "settings.json", check_updates=False, library=Library.open(tmp / "library.json"),
                     folder_opener=lambda f: None, chapter_maps_path=tmp / "maps.json", part_finder=_with_parts,
                     inspector=lambda path, progress, cancel: QualityReport(path, 18, page_labels=[str(n + 1) for n in range(18)]))
        self.b.preview = preview
        self.engine, _ = create_engine(create_app(["test"]), backend=self.b)
        self.win = self.engine.rootObjects()[0]
        self.win.resize(1266, 689)
        self.win.requestActivate()
        self.said: list[str] = []
        self.b.message.connect(self.said.append)
        self.book = make_book(tmp / name, TITLES, 6)

    def add(self):
        self.win.setProperty("view", 0)                  # (in another place the new screen waits: tested below)
        self.win.setProperty("newScreen", bool(self.b.preview))
        while self.b._entries:
            self.b.removeBook(0)
        (self.e,) = self.b.add_paths([self.book])
        assert wait_until(lambda: ready(self.b, self.e) and self.e.quality_done and not self.e.parts_running)
        QTest.qWait(80)
        self.said.clear()
        return self.e

    def get(self, name):
        o = self.win.findChild(QObject, name)
        assert o is not None, f"{name} is not there"
        return o

    def drawn(self, name, under=None):
        for c in walk(under or self.win.contentItem()):
            if c.objectName() == name and c.isVisible():
                return c
        raise AssertionError(f"{name} is not on the screen")

    def shows(self, name):
        return any(c.objectName() == name and c.isVisible() for c in walk(self.win.contentItem()))

    def key(self, key, mod=NONE):
        QTest.keyClick(self.win, key, mod)
        QTest.qWait(20)

    def click(self, item, button=B.LeftButton):
        p = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
        QTest.mouseClick(self.win, button, NONE, QPoint(int(p.x()), int(p.y())))
        QTest.qWait(40)

    def gone(self):
        """No dialog is on the screen any more: while one fades away it still takes the presses."""
        shown = lambda o: _is_a(o, "QQuickPopup") and o.property("visible") and o.property("modal")  # noqa: E731
        assert wait_until(lambda: not any(shown(o) for o in self.win.findChildren(QObject)), 5)

    def has_keys(self):
        """The keys are on the new screen itself, or in a box of it."""
        at = self.win.activeFocusItem()
        while at is not None:
            if at.objectName() == "workView":
                return True
            at = at.parentItem()
        return False

    def fresh_enter(self):
        view = self.get("workView")
        assert wait_until(lambda: view.property("drawn"), 10), self.pictures()    # nothing is answered before its page is there
        assert wait_until(lambda: not self.b.workHomeVm.justChanged(), 5)          # (nor in the moment the book came up)
        view.setProperty("answeredAt", 0)

    def pictures(self):
        """What each large page is waiting for (when one never comes)."""
        out = []
        for c in walk(self.win.contentItem()):
            if c.metaObject().indexOfProperty("seen") >= 0 and c.isVisible() and c.property("page"):
                pic = next((x for x in walk(c) if x.objectName() == "workPicture"), None)
                out.append((c.objectName(), c.property("page"), c.property("use"), c.property("want"), c.property("wait"),
                            c.property("live"), pic is not None and pic.isVisible()))
        return out

    def shut(self):
        self.b.shutdown()
        self.engine.deleteLater()


@pytest.fixture(scope="module")
def problems():
    said: list[str] = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            said.append(msg)
    qInstallMessageHandler(handler)
    yield said
    qInstallMessageHandler(None)


def _module_window(tmp_path_factory, cls, preview, name="a.pdf"):
    tmp = tmp_path_factory.mktemp("work")
    env = pytest.MonkeyPatch()
    env.setenv("LOCALAPPDATA", str(tmp / "appdata"))
    w = Window(tmp, cls, preview, name)
    w.add()
    yield w
    w.shut()
    env.undo()


@pytest.fixture(scope="module")
def asked_window(tmp_path_factory, problems):
    yield from _module_window(tmp_path_factory, AskedBackend, True)


@pytest.fixture(scope="module")
def real_window(tmp_path_factory, problems):
    yield from _module_window(tmp_path_factory, Backend, True, LONG + ".pdf")


def _clean(w, problems):
    for o in w.win.findChildren(QObject):
        if _is_a(o, "QQuickPopup") and o.property("visible"):
            QMetaObject.invokeMethod(o, "close")
    for d in (w.b.chapterTable, w.b.partsPlan):
        if d.property("isOpen"):
            d.close()
    view = w.win.findChild(QObject, "workView")
    if view is not None and view.property("panel"):       # a place over the working screen
        QMetaObject.invokeMethod(view, "dropPanel")
    QTest.qWait(30)
    assert [m for m in problems if "qml" in m.lower()] == []


@pytest.fixture
def a(asked_window, problems):
    w = asked_window
    w.win.setProperty("view", 0)
    w.win.setProperty("newScreen", True)
    w.win.resize(1266, 689)
    w.work = w.b.property("work")
    w.work.show()
    QTest.qWait(40)
    w.fresh_enter()
    w.work.did()
    w.said.clear()
    problems.clear()
    yield w
    _clean(w, problems)


@pytest.fixture
def r(real_window, problems):
    problems.clear()
    real_window.win.resize(1266, 689)
    real_window.add()
    yield real_window
    _clean(real_window, problems)


# ---------------------------------------------------------------- with the Preview off there is no such screen

def test_a_window_that_does_not_offer_them_has_nothing_of_them(tmp_path, problems, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    w = Window(tmp_path, Backend, preview=False)
    try:
        w.add()
        assert w.get("workLoader").property("item") is None
        assert w.shows("oldScreens") and not w.shows("newScreenButton")
        assert w.win.findChild(QObject, "newScreenButton") is None
        w.key(K.Key_F12)
        assert w.win.property("workOn") is False and w.win.property("keysOn") is True
        w.win.setProperty("view", 0)
        QMetaObject.invokeMethod(w.win, "showNewScreen", Qt.ConnectionType.DirectConnection)
        assert w.win.property("workOn") is False and w.shows("oldScreens")
        assert w.b.key_tips._off is False
    finally:
        w.shut()


# ---------------------------------------------------------------- every key of the table, through real key events

SINGLE = [
    (K.Key_Return, NONE, ("yes",)), (K.Key_Enter, M.KeypadModifier, ("yes",)), (K.Key_Return, CTRL, ("yes",)),
    (K.Key_Delete, NONE, ("no",)), (K.Key_N, NONE, ("no",)),
    (K.Key_Left, NONE, ("step", -1)), (K.Key_Right, NONE, ("step", 1)), (K.Key_Left, CTRL, ("step", -1)),
    (K.Key_Right, CTRL, ("step", 1)), (K.Key_Up, SHIFT, ("lineStep", -1)), (K.Key_Down, SHIFT, ("lineStep", 1)),
    (K.Key_Up, NONE, ("walkPart", -1)), (K.Key_Down, NONE, ("walkPart", 1)),
    (K.Key_PageUp, NONE, ("walk", -1)), (K.Key_PageDown, NONE, ("walk", 1)), (K.Key_Up, CTRL, ("walk", -1)),
    (K.Key_Down, CTRL, ("walk", 1)), (K.Key_Escape, NONE, ("escape",)), (K.Key_F8, NONE, ("nextQuestion",)),
    (K.Key_F9, NONE, ("openNeed",)), (K.Key_3, CTRL, ("openNeed",)),
    (K.Key_C, NONE, ("newChapter",)), (K.Key_P, NONE, ("newPart",)), (K.Key_J, NONE, ("joinNext",)), (K.Key_J, CTRL, ("joinNext",)),
    (K.Key_L, NONE, ("leaveOut",)), (K.Key_R, NONE, ("turn", 90)), (K.Key_R, SHIFT, ("turn", 270)), (K.Key_U, NONE, ("turn", 180)),
    (K.Key_R, CTRL, ("turn", 90)), (K.Key_R, CTRL | SHIFT, ("turn", 270)), (K.Key_U, CTRL, ("turn", 180)),
    (K.Key_Z, CTRL, ("undo",)), (K.Key_Y, CTRL, ("redo",)), (K.Key_Z, CTRL | SHIFT, ("redo",)),
]


def test_each_key_does_its_thing_on_one_chapter(a):
    for key, mod, want in SINGLE:
        a.fresh_enter()
        a.key(key, mod)
        assert a.work.did() == [want], (key, mod)
    for key in (K.Key_Space, K.Key_X, K.Key_Q):
        a.key(key)
    a.key(K.Key_N, CTRL)
    a.key(K.Key_C, CTRL)
    a.key(K.Key_L, ALT)
    assert a.work.did() == []


def test_the_keys_of_the_three(a):
    a.work.show(kind="look", key="")
    QTest.qWait(40)
    for key, mod, want in [
            (K.Key_Return, NONE, ("yes",)), (K.Key_PageDown, NONE, ("yes",)), (K.Key_Down, CTRL, ("yes",)), (K.Key_Delete, NONE, ("no",)),
            (K.Key_PageUp, NONE, ("lookBack",)), (K.Key_Left, NONE, ("cardStep", -1)), (K.Key_Right, NONE, ("cardStep", 1)),
            (K.Key_Left, CTRL, ("cardNudge", 1, -1)), (K.Key_Right, CTRL, ("cardNudge", 1, 1)), (K.Key_Space, NONE, ("cardOpen", 1)),
            (K.Key_Down, NONE, ("cardOpen", 1)), (K.Key_Down, SHIFT, ("cardOpen", 1)), (K.Key_L, NONE, ("leaveOut",)),
            (K.Key_J, NONE, ("joinNext",)), (K.Key_C, NONE, ("newChapter",)), (K.Key_P, NONE, ("newPart",))]:
        a.fresh_enter()
        a.key(key, mod)
        assert a.work.did() == [want], (key, mod)
    for key, mod in [(K.Key_Up, NONE), (K.Key_Up, SHIFT), (K.Key_7, NONE)]:
        a.key(key, mod)
        assert a.work.did() == [], key


def test_the_keys_of_a_part_a_page_a_new_one_and_the_end(a):
    a.work.show(kind="part", key="p1", boxes={**BOXES, "kind": "part"})
    a.key(K.Key_4)
    a.key(K.Key_0)
    assert a.work.did() == [("nameKey", 4)]

    a.work.show(kind="page", key="g1", boxes={**BOXES, "show": False, "canStart": False})
    for key, mod in [(K.Key_Left, NONE), (K.Key_Right, CTRL), (K.Key_Up, NONE), (K.Key_Down, SHIFT), (K.Key_7, NONE), (K.Key_C, NONE),
                     (K.Key_J, NONE)]:
        a.key(key, mod)
    assert a.work.did() == []
    a.key(K.Key_L)
    a.key(K.Key_R)
    assert a.work.did() == [("leavePage",), ("turn", 90)]

    a.work.show(kind="new", what="part", key="new")
    for key, mod in [(K.Key_L, NONE), (K.Key_C, NONE), (K.Key_P, NONE), (K.Key_J, NONE), (K.Key_R, NONE), (K.Key_U, NONE),
                     (K.Key_F8, NONE), (K.Key_J, CTRL), (K.Key_P, CTRL), (K.Key_Up, NONE), (K.Key_Menu, NONE)]:
        a.key(key, mod)
    assert a.work.did() == []                             # one thing at a time
    a.key(K.Key_2)
    a.key(K.Key_Right)
    a.key(K.Key_Down, SHIFT)
    a.key(K.Key_Escape)
    assert a.work.did() == [("nameKey", 2), ("step", 1), ("lineStep", 1), ("escape",)]

    a.work.show(kind="end", key="s1")
    a.fresh_enter()
    a.key(K.Key_Return)
    assert a.work.did() == []                             # Enter never exports


def test_enter_held_down_or_pressed_twice_answers_once(a):
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent
    a.key(K.Key_Return)
    for _ in range(5):
        QGuiApplication.sendEvent(a.win, QKeyEvent(QEvent.Type.KeyPress, K.Key_Return, NONE, "\r", True))
    a.key(K.Key_Return)                                   # at once again: a double press
    assert a.work.did() == [("yes",)]
    for key in (K.Key_Delete, K.Key_J, K.Key_L, K.Key_C):
        QGuiApplication.sendEvent(a.win, QKeyEvent(QEvent.Type.KeyPress, key, NONE, "", True))
    assert a.work.did() == []
    QTest.qWait(320)
    a.key(K.Key_Return)
    assert a.work.did() == [("yes",)]


def test_a_digit_types_the_page_and_a_box_gives_the_keys_back(a):
    for d in (K.Key_1, K.Key_7):
        a.key(d)
    box = a.drawn("workStart")
    assert box.property("activeFocus") and box.property("text") == "17" and a.work.did() == []
    a.key(K.Key_Return)                                   # keeps it, does not answer
    assert a.work.did() == [("typePage", "17")]
    a.key(K.Key_Return)                                   # the second one does
    assert a.work.did() == [("yes",)]

    a.key(K.Key_F2)
    name = a.drawn("workName")
    assert name.property("activeFocus")
    for key in (K.Key_N, K.Key_J, K.Key_L):
        a.key(key)
    assert a.work.did() == [] and name.property("text").lower() == "njl"
    a.key(K.Key_Escape)
    assert a.work.did() == [] and name.property("text") == "Goodwill"
    a.key(K.Key_Left)
    assert a.work.did() == [("step", -1)]

    a.key(K.Key_F2, SHIFT)
    assert a.drawn("workNumber").property("activeFocus")
    a.key(K.Key_5)
    a.key(K.Key_F8)                                       # going on keeps what was typed
    assert a.work.did() == [("renumber", "5"), ("nextQuestion",)]


def test_no_two_keys_that_are_on_are_the_same(a):
    def on():
        out = []
        for o in a.win.findChildren(QObject):
            if _is_a(o, "QQuickShortcut") and o.property("enabled"):
                many = o.property("sequences")
                many = many.toVariant() if hasattr(many, "toVariant") else many
                out += [str(q) for q in (list(many or []) or [o.property("sequence")])]
        return out
    assert on() == ["F12"]                                # the rest are this screen's own
    a.key(K.Key_F12)
    keys = on()
    assert len(keys) > 30 and "F12" in keys and [k for k in keys if keys.count(k) > 1] == []


# ---------------------------------------------------------------- the way to the other places

def test_the_whole_book_keys_and_buttons_go_where_they_say(a, monkeypatch):
    exported = []
    a.b.confirmExport.connect(lambda *x: exported.append(x))
    view = a.get("workView")
    bar = a.get("workBar")

    def through(place, name):                             # (since 31 Dec 2026: the place in the bar, then its view in the line under it)
        a.click(a.drawn("workNoun_" + place, bar))
        QTest.qWait(30)
        if name:
            a.click(a.drawn(name))
    for n, (how, place) in enumerate([(lambda: a.key(K.Key_Tab), "table"), (lambda: a.key(K.Key_T, CTRL), "table"),
                                      (lambda: a.click(a.drawn("workBarTable")), "table"), (lambda: a.key(K.Key_W), "allparts"),
                                      (lambda: through("parts", ""), "allparts"),
                                      (lambda: a.key(K.Key_G), "pages"), (lambda: a.key(K.Key_2, CTRL), "pages"),
                                      (lambda: through("pages", ""), "pages"), (lambda: a.key(K.Key_B), "bad"),
                                      (lambda: a.key(K.Key_4, CTRL), "history"), (lambda: a.key(K.Key_5, CTRL), "bychapter"),
                                      (lambda: a.key(K.Key_7, CTRL), "bad"), (lambda: a.key(K.Key_6, CTRL), "bad"),
                                      (lambda: through("pages", "workBad"), "bad")]):
        how()
        assert view.property("panel") == place and a.win.property("workOn") is True, (n, a.said)
        a.key(K.Key_Escape)
        assert wait_until(lambda: view.property("panel") == "" and a.win.property("workKeys") and a.has_keys(), 5)
        a.work.did()
        a.key(K.Key_Right)
        assert a.work.did() == [("step", 1)]
        a.gone()


def test_a_move_not_kept_is_said_when_he_goes_away(a):
    a.work.show(draft=True, dropText="The start of “Goodwill” was not moved. Press Enter to keep a move.")
    a.key(K.Key_G)
    assert a.work.did() == [("escape",)] and a.said == ["The start of “Goodwill” was not moved. Press Enter to keep a move."]


def test_dark_and_light_and_the_keys_box(a):
    dark = a.b.property("darkLook")
    a.key(K.Key_L, CTRL | SHIFT)
    assert a.b.property("darkLook") is not dark
    a.key(K.Key_L, CTRL | SHIFT)
    def by_menu():
        a.click(a.drawn("workBarMore"))
        a.click(a.drawn("workEntry_keys", a.get("workBarMenu").property("contentItem")))
    for how in [lambda: a.key(K.Key_F1), lambda: QTest.keyClick(a.win, "?"), by_menu]:
        how()
        QTest.qWait(40)
        box = a.get("workKeysBox")
        assert box.property("visible") and a.win.property("workKeys") is False
        a.key(K.Key_J)                                    # nothing reaches the book meanwhile
        a.key(K.Key_Escape)
        QTest.qWait(30)
        assert not box.property("visible") and a.has_keys() and a.work.did() == []


def test_the_menus_pick_by_mouse_and_by_key_and_give_the_keys_back(a):
    a.key(K.Key_Menu)
    menu = a.get("workMenu")
    assert menu.property("visible") and a.work.did() == [("menu", "s1", 0)]
    a.key(K.Key_J)
    assert a.work.did() == []                             # swallowed
    a.key(K.Key_Escape)
    assert not menu.property("visible") and a.has_keys() and a.work.did() == []

    a.key(K.Key_F10, SHIFT)
    a.key(K.Key_Down)
    a.key(K.Key_Down)
    a.key(K.Key_Return)
    QTest.qWait(40)
    assert a.work.did() == [("menu", "s1", 0), ("menuDo", "rename")] and a.has_keys()
    a.click(a.drawn("workBarMore"))
    bar = a.get("workBarMenu")
    assert bar.property("visible")
    a.click(a.drawn("workEntry_oldScreens", bar.property("contentItem")))
    assert a.win.property("workOn") is False and a.shows("newScreenButton")
    a.click(a.drawn("newScreenButton"))
    assert a.win.property("workOn") is True and a.has_keys()


def test_throw_away_asks_first(a):
    def ask():
        a.click(a.drawn("workBook"))
        a.click(a.drawn("workBooksEntry_throwAway", a.get("workBooks").property("contentItem")))
        QTest.qWait(350)
        assert a.get("workThrowBox").property("visible") and a.work.did() == []
        return a.get("workThrowBox")
    box = ask()
    a.key(K.Key_Return)                                   # the main button keeps them
    assert not box.property("visible") and a.work.did() == []
    ask()
    a.key(K.Key_Escape)
    assert not box.property("visible") and a.work.did() == []
    ask()
    a.click(a.drawn("workAskSecond", box.property("contentItem")))
    assert a.work.did() == [("throwAway",)] and a.has_keys()


def _bar_fits(a, size):
    bar = a.drawn("workBar")
    spots = []
    for row in bar.childItems():
        for c in row.childItems():
            if c.isVisible() and c.width() > 0:
                x = c.mapToItem(bar, QPointF(0, 0)).x()
                spots.append((x, x + c.width(), c.objectName()))
    spots.sort()
    assert len(spots) > 10 and spots[0][0] >= 0 and spots[-1][1] <= size[0], spots
    for left, right in zip(spots, spots[1:]):
        assert left[1] <= right[0] + 0.5, (left, right)
    return {name for _, _, name in spots}


@pytest.mark.parametrize("size", [(1100, 640), (1266, 689), (1900, 1000)])
def test_nothing_in_the_bar_is_cut_off_or_overlaps(a, size, monkeypatch):
    monkeypatch.setattr(a.e, "name", LONG)
    a.b.stateChanged.emit()
    a.win.resize(*size)
    QTest.qWait(120)
    _bar_fits(a, size)
    name = a.drawn("workBookName")
    assert name.width() >= 100 and name.property("truncated") == (name.property("implicitWidth") > name.width())
    side = a.drawn("workSide")
    assert side.x() + side.width() == size[0] and a.drawn("workView").height() == size[1]

    # everything it can ever show, at the same time
    monkeypatch.setattr(a.e, "quality_running", True)
    monkeypatch.setattr(a.e, "quality_progress", 0.4)
    a.work.show(unreadNote="Page 4 could not be read.")
    a.b.stateChanged.emit()
    a.b.progressChanged.emit()
    QTest.qWait(60)
    assert {"workChecking", "workNotices", "workExport"} <= _bar_fits(a, size)
    monkeypatch.setattr(a.b, "_export_uid", a.e.uid)
    a.b.stateChanged.emit()
    a.b.exportChanged.emit()
    a.b.exportProgressed.emit()
    QTest.qWait(60)
    assert {"workChecking", "workNotices", "workExporting", "workCancelExport"} <= _bar_fits(a, size)
    assert a.drawn("workBookName").width() >= 60
    monkeypatch.undo()
    a.b.exportChanged.emit()
    a.b.stateChanged.emit()


def test_a_notice_opens_and_enter_only_closes_what_would_undo_his_fixes(a):
    a.work.show(unreadNote="Page 4 could not be read.")
    QTest.qWait(30)
    a.click(a.drawn("workNotices"))
    a.click(a.drawn("workEntry_notice:unread", a.get("workBarMenu").property("contentItem")))
    QTest.qWait(350)
    box = a.get("workNoticeBox")
    assert box.property("visible") and box.property("text") == "Page 4 could not be read." and box.property("main") == "Find the chapters again"
    a.click(a.drawn("workAskSecond", box.property("contentItem")))
    assert not box.property("visible") and a.has_keys() and a.b.property("hasPlan")
    box.setProperty("one", {"id": "learned", "title": "T", "text": "x", "yes": "Undo learned", "no": ""})
    assert box.property("main") == "Close" and box.property("second") == "Undo learned"


# ---------------------------------------------------------------- with the real app.work

def _front(w):
    return w.b.property("work").property("front")


def _plan(w):
    return [(s.start_page, s.end_page, s.title, s.included) for s in w.e.plan.sections]


def test_there_and_back_is_the_same_book_and_the_same_undo_steps(r):
    assert r.win.property("workOn") is True and not r.shows("oldScreens") and r.has_keys()
    r.b.selectSection(1)
    r.b.renameSection("Goodwill", "2")
    QTest.qWait(40)
    book, undo, plan = r.b.property("bookKey"), r.b.property("undoText"), _plan(r)
    assert undo != ""
    for back in [lambda: r.key(K.Key_F12), lambda: r.click(r.drawn("newScreenButton"))]:
        r.key(K.Key_F12)
        assert r.win.property("workOn") is False and r.shows("oldScreens") and r.win.property("keysOn") is True
        assert r.b.key_tips._off is False
        back()
        assert r.win.property("workOn") is True and r.has_keys() and r.b.key_tips._off is True
        assert (r.b.property("bookKey"), r.b.property("undoText"), _plan(r)) == (book, undo, plan)
    r.key(K.Key_Z, CTRL)
    assert r.b.property("undoText") == "" and _plan(r)[1][2] != "Goodwill"
    r.key(K.Key_Y, CTRL)
    assert _plan(r) == plan


def test_enter_goes_through_the_whole_book_and_stops_at_the_end(r):
    before = _plan(r)
    kinds = []
    for _ in range(30):
        kinds.append(_front(r)["kind"])
        if kinds[-1] == "end":
            break
        r.fresh_enter()
        r.key(K.Key_Return)
    assert kinds[-1] == "end" and "look" in kinds, kinds
    assert _plan(r) == before and r.has_keys() and not r.b.property("exporting")
    r.fresh_enter()
    r.key(K.Key_Return)
    assert not r.b.property("exporting") and r.get("workView").property("panel") == ""


def test_the_export_question_and_the_closing_question_give_the_keys_back(r, monkeypatch):
    r.key(K.Key_E, CTRL)
    QTest.qWait(40)
    assert r.get("workView").property("panel") == "export"
    plan = _plan(r)
    r.key(K.Key_J)
    r.key(K.Key_Escape)
    r.gone()
    assert r.has_keys() and _plan(r) == plan

    r.b.selectSection(1)
    r.b.renameSection("Goodwill", "2")
    r.win.close()
    closing = r.get("unexportedDialog")
    assert wait_until(lambda: closing.property("visible"), 5) and r.win.isVisible()
    r.key(K.Key_Escape)
    r.gone()
    QTest.qWait(30)
    at = _front(r)["key"]
    r.key(K.Key_PageDown) if _front(r)["kind"] != "look" else r.key(K.Key_Space)
    assert r.has_keys() and _front(r)["key"] != at


def test_a_dropped_pdf_is_added(r, tmp_path):
    second = make_book(tmp_path / "second.pdf", TITLES, 3)
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(second))])
    at = QPoint(600, 300)
    for ev in (QDragEnterEvent(at, Qt.DropAction.CopyAction, data, B.LeftButton, NONE),
               QDropEvent(QPointF(at), Qt.DropAction.CopyAction, data, B.LeftButton, NONE)):
        QGuiApplication.sendEvent(r.win, ev)
        QTest.qWait(30)
    assert wait_until(lambda: len(r.b._entries) == 2 and all(ready(r.b, e) and e.quality_done for e in r.b._entries))
    book = r.b.property("selectedBook")
    r.key(K.Key_Down if book == 0 else K.Key_Up, ALT)
    assert r.b.property("selectedBook") != book and r.win.property("workOn") is True and r.has_keys()


def test_a_chapter_file_has_the_new_screen_too(r):        # (its own tests: test_work_chapter_file)
    r.e.whole_file = True
    r.b.stateChanged.emit()
    QTest.qWait(40)
    assert r.win.property("workOn") is True and not r.shows("oldScreens") and not r.shows("workBarTable")
    r.e.whole_file = False
    r.b.stateChanged.emit()
    QTest.qWait(40)
    assert r.win.property("workOn") is True and r.shows("workBarTable") and r.has_keys()


def test_all_pages_and_back(r):
    front = _front(r)["key"]
    r.key(K.Key_G)
    assert r.win.property("workOn") is True and r.get("workView").property("panel") == "pages"
    r.key(K.Key_G)
    assert r.get("workView").property("panel") == "" and r.has_keys() and _front(r)["key"] == front
    r.key(K.Key_G)
    page = r.b.property("currentPage")
    r.key(K.Key_R, CTRL)
    assert list(r.b.pageTurns) == [str(page)]
    r.key(K.Key_Z, CTRL)
    assert dict(r.b.pageTurns) == {} and r.get("workView").property("panel") == "pages"
    r.key(K.Key_G)
    assert r.get("workView").property("panel") == "" and r.has_keys()


def test_places_asked_for_while_the_new_screen_is_up_are_the_new_ones(r):
    r.b.goToPlace.emit(4)
    QTest.qWait(40)
    assert r.win.property("workOn") is True and r.get("workView").property("panel") == "history"


def test_a_menu_entry_does_its_work_and_undo_takes_it_back(r):
    """The menu of the marked start, by key alone: its page turns up in the plan, one Undo step."""
    plan = _plan(r)
    r.key(K.Key_Menu)
    menu = r.get("workMenu")
    assert menu.property("visible")
    entries = [o for o in walk(menu.property("contentItem")) if o.objectName().startswith("workEntry_")]
    assert len(entries) > 5 and any("export" in o.property("text").lower() for o in entries)
    out = next(o for o in entries if "Leave" in o.property("text") and o.isEnabled())
    r.click(out)
    QTest.qWait(40)
    assert not menu.property("visible") and [x[3] for x in _plan(r)].count(False) == 1 and r.has_keys()
    r.key(K.Key_Z, CTRL)
    assert _plan(r) == plan and r.b.property("undoText") == "" and r.has_keys()
