"""Help and updates, About, the welcome card and the list of keys (the redesign, stage 5).

The boxes are tried with a stand-in for app that writes down what it is asked for; their words and their
one saved mark ("the welcome card was seen") once more with the real Backend. No browser and no folder
is opened: a link goes to a catcher of this file.
"""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest
from PySide6.QtCore import Property, QObject, QPoint, QPointF, Qt, QtMsgType, QUrl, Signal, Slot, qInstallMessageHandler
from PySide6.QtGui import QDesktopServices
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
from PySide6.QtTest import QTest

from splitplus.ui.app import create_app
from splitplus.ui.terms import NEW_WELCOME_STEPS, NEW_WELCOME_TERMS

QML = Path(__file__).parent.parent / "splitplus" / "ui" / "qml"
KEYS_FILE = Path(os.environ.get("SPLITPLUS_KEYS_FILE") or QML / "WorkKeys.qml")
K = Qt.Key
LINES = ["update", "welcome", "keys", "about", "log", "report"]
SIZES = [(1266, 689), (1100, 640)]


class App(QObject):
    updateChanged = Signal()

    def __init__(self):
        super().__init__()
        self.calls: list = []
        self.words = ("none", "", "")        # state, button text, status

    def update(self, state, button="", status=""):
        self.words = (state, button, status)
        self.updateChanged.emit()

    updateState = Property(str, lambda s: s.words[0], notify=updateChanged)
    updateButtonText = Property(str, lambda s: s.words[1], notify=updateChanged)
    updateStatus = Property(str, lambda s: s.words[2], notify=updateChanged)
    versionText = Property(str, lambda s: "Split+ 3.0.0", constant=True)
    publisherText = Property(str, lambda s: "by AC GUPTA", constant=True)
    legalText = Property(str, lambda s: "© 2026 AC GUPTA. Split+ is free software under the GNU Affero General Public License "
                         "version 3 (AGPL-3.0), with NO WARRANTY. " + "The licences are in the program folder. " * 3, constant=True)
    sourceUrl = Property(str, lambda s: "https://example.invalid/split-plus-source", constant=True)
    newWelcomeSteps = Property("QVariantList", lambda s: list(NEW_WELCOME_STEPS), constant=True)
    newWelcomeTerms = Property("QVariantList", lambda s: list(NEW_WELCOME_TERMS), constant=True)

    @Slot()
    def checkForUpdates(self): self.calls.append("checkForUpdates")
    @Slot()
    def installUpdate(self): self.calls.append("installUpdate")
    @Slot()
    def showWelcome(self): self.calls.append("showWelcome")
    @Slot()
    def welcomeClosed(self): self.calls.append("welcomeClosed")
    @Slot()
    def openLogFolder(self): self.calls.append("openLogFolder")
    @Slot()
    def reportProblem(self): self.calls.append("reportProblem")


SCREEN = """import QtQuick
import QtQuick.Window
Window {
    id: win
    visible: true; width: 1266; height: 689; color: Press.bg
    property var asked: []
    property string pressed: ""
    property bool dark: false
    onDarkChanged: Theme.dark = dark
    FocusScope {
        objectName: "under"; anchors.fill: parent; focus: true
        Keys.onPressed: e => { win.pressed += e.text; e.accepted = true }
    }
    WorkHelp { onAsk: (what) => win.asked = win.asked.concat([what]) }
    WorkAbout {}
    WorkWelcome {}
    %s
}"""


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


class Browser(QObject):
    def __init__(self):
        super().__init__()
        self.opened: list[str] = []

    @Slot(QUrl)
    def open(self, url): self.opened.append(url.toString())


class Screen:
    def __init__(self, app, qml=QML, more=""):
        self.app, self.problems = app, []
        qInstallMessageHandler(lambda mode, ctx, msg: self.problems.append(msg)
                               if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg) else None)
        self.engine = QQmlApplicationEngine()
        self.engine.rootContext().setContextProperty("app", app)
        c = QQmlComponent(self.engine)
        c.setData((SCREEN % more).encode(), QUrl.fromLocalFile(str(qml / "HelpTry.qml")))
        self.win = c.create()
        assert self.win is not None, c.errorString()
        self._keep = c
        QTest.qWait(100)

    def box(self, name): return self.win.findChild(QObject, name)

    def open(self, name, size=(1266, 689), dark=False):
        self.win.resize(*size)
        self.win.setProperty("dark", dark)
        for b in ("workHelpBox", "workAboutBox", "workWelcomeBox"):
            self.box(b).close()
        QTest.qWait(30)
        self.app.calls.clear()
        self.win.setProperty("asked", [])
        self.win.setProperty("pressed", "")
        box = self.box(name)
        box.open()
        QTest.qWait(60)
        box.setProperty("openedAt", 0)       # past the guard against the key that opened it
        return box

    def item(self, name):
        found = [i for w in [self.win.contentItem()] for i in walk(w.parentItem() or w) if i.objectName() == name and shown(i)]
        assert found, f"{name} is not shown"
        return found[0]

    def click(self, name, at=None):
        item = self.item(name) if isinstance(name, str) else name
        x, y = at or (item.width() / 2, item.height() / 2)
        p = item.mapToScene(QPointF(x, y))
        QTest.mouseClick(self.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(p.x()), int(p.y())))
        QTest.qWait(40)

    def key(self, k, mod=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(self.win, k, mod)
        QTest.qWait(30)

    def asked(self):
        v = self.win.property("asked")
        return list(v.toVariant() if hasattr(v, "toVariant") else v)

    def fits(self, name):
        """Nothing outside the window or its box, nothing cut short, nothing under 13 px."""
        w, h = self.win.width(), self.win.height()
        frame = self.box(name).property("contentItem")
        for i in walk(frame):
            text = i.property("text")
            if not shown(i) or not isinstance(text, str) or not text:
                continue
            assert i.property("font").pixelSize() >= 13, text
            assert not i.property("truncated"), text
            p = i.mapToScene(QPointF(0, 0))
            assert 20 <= p.x() and p.x() + i.width() <= w - 20, text
        p, main = frame.mapToScene(QPointF(0, 0)), self.item("workAskMain")
        assert p.y() >= 20 and p.y() + frame.height() <= h - 20
        assert main.mapToScene(QPointF(0, main.height())).y() <= h - 20


@pytest.fixture(scope="module")
def qapp():
    return create_app(["test"])


@pytest.fixture(scope="module")
def browser(qapp):
    b = Browser()
    QDesktopServices.setUrlHandler("https", b, "open")
    yield b
    QDesktopServices.unsetUrlHandler("https")


@pytest.fixture(scope="module")
def screen(qapp, browser):
    s = Screen(App())
    yield s
    qInstallMessageHandler(None)
    s.win.setProperty("dark", False)
    s.win.close()
    s.win.deleteLater()
    s.engine.deleteLater()


@pytest.fixture
def s(screen):
    screen.problems.clear()
    screen.app.update("none", "", "")
    yield screen
    assert screen.problems == []


# ---------------------------------------------------------------- help and updates
def test_each_line_does_its_own_job(s):
    for name, calls, asked, closes in (("update", ["checkForUpdates"], [], False), ("log", ["openLogFolder"], [], False),
                                       ("report", ["reportProblem"], [], False), ("welcome", ["showWelcome"], [], True),
                                       ("keys", [], ["keys"], True), ("about", [], ["about"], True)):
        box = s.open("workHelpBox")
        s.click("workHelp_" + name)
        assert (s.app.calls, s.asked(), box.property("visible")) == (calls, asked, not closes), name


def test_the_lines_by_key(s):
    box = s.open("workHelpBox")
    assert box.property("at") == -1 and s.item("workAskMain").property("keys") == "Enter"
    for i in range(len(LINES)):
        s.key(K.Key_Down)
        assert box.property("at") == i
    s.key(K.Key_Down)
    assert box.property("at") == len(LINES) - 1
    assert s.item("workAskMain").property("keys") == "Esc"
    s.key(K.Key_Return)
    assert s.app.calls == ["reportProblem"] and box.property("visible")
    for _ in range(9):
        s.key(K.Key_Up)
    assert box.property("at") == 0
    s.key(K.Key_Enter)
    assert s.app.calls == ["reportProblem", "checkForUpdates"]
    s.key(K.Key_Escape)
    assert not box.property("visible") and s.win.property("pressed") == ""


def test_enter_alone_only_closes_and_never_updates(s):
    """An update closes Split+: it is pressed or picked, never what Enter does by itself."""
    s.app.update("available", "Update to 3.1.0", "Version 3.1.0 is available.")
    box = s.open("workHelpBox")
    s.key(K.Key_Return)
    assert not box.property("visible") and s.app.calls == []


def test_the_update_line_in_each_state(s):
    def words():
        return [i.property("text") for i in walk(s.item("workHelp_update")) if i.property("text") and shown(i)]
    s.open("workHelpBox")
    assert words() == ["Check for updates", "Checked each time Split+ starts."]
    s.app.update("none", "", "Up to date (3.0.0).")
    assert words()[1] == "Up to date (3.0.0)."
    s.app.update("available", "Update to 3.1.0", "Version 3.1.0 is available.")
    assert words()[0] == "Update to 3.1.0" and "opens again by itself" in words()[1]
    s.click("workHelp_update")
    assert s.app.calls == ["installUpdate"]
    s.app.update("downloading", "Downloading 40%", "")
    assert words()[0] == "Downloading 40%"
    s.click("workHelp_update")
    assert s.app.calls == ["installUpdate"]
    s.box("workHelpBox").setProperty("at", -1)
    s.key(K.Key_Down)                        # a line that cannot be pressed is passed over
    assert s.box("workHelpBox").property("at") == 1


def test_the_help_box_says_what_goes_where(s):
    s.open("workHelpBox")
    assert "Nothing is sent by itself" in s.item("workHelpUnder_report").property("text")
    assert s.item("workHelpVersion").property("text") == "Split+ 3.0.0, by AC GUPTA"


# ---------------------------------------------------------------- about
def test_about_has_all_the_licence_asks_for(s, browser):
    box = s.open("workAboutBox")
    assert box.property("heading") == "Split+ 3.0.0"
    legal = s.item("workAboutLegal").property("text")
    assert all(w in legal for w in ("©", "AC GUPTA", "AGPL-3.0", "NO WARRANTY"))
    browser.opened.clear()
    s.click("workAboutLink", at=(20, 8))
    assert browser.opened == ["https://example.invalid/split-plus-source"] and box.property("visible")
    s.item("workAboutLink").forceActiveFocus()
    s.key(K.Key_Space)
    assert len(browser.opened) == 2
    s.key(K.Key_Return)
    assert not box.property("visible")


# ---------------------------------------------------------------- the welcome card
@pytest.mark.parametrize("way", ["start", "enter", "esc", "beside"])
def test_closed_any_way_the_welcome_counts_as_seen(s, way):
    box = s.open("workWelcomeBox")
    s.app.calls.clear()
    if way == "start":
        s.click("workAskMain")
    elif way == "beside":
        QTest.mouseClick(s.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(8, 8))
    else:
        s.key(K.Key_Return if way == "enter" else K.Key_Escape)
    QTest.qWait(40)
    assert not box.property("visible") and s.app.calls == ["welcomeClosed"]


@pytest.mark.parametrize("size", SIZES)
def test_the_whole_welcome_can_be_read(s, size):
    s.open("workWelcomeBox", size)
    assert [s.item(f"workWelcomeStep_{i}").property("text") for i in range(3)] == NEW_WELCOME_STEPS
    assert s.item(f"workWelcomeTerm_{len(NEW_WELCOME_TERMS) - 1}").property("text") == NEW_WELCOME_TERMS[-1]
    area = s.item("workWelcomeScroll")
    end = area.property("contentHeight") - area.height()
    for _ in range(20):
        s.key(K.Key_PageDown)
    assert area.property("contentY") == pytest.approx(max(0, end), abs=1)
    for _ in range(20):
        s.key(K.Key_Up)
    assert area.property("contentY") >= 0


# ---------------------------------------------------------------- how they look
@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("name", ["workHelpBox", "workAboutBox", "workWelcomeBox"])
def test_nothing_is_cut_off(s, name, size):
    s.app.update("none", "", "No update information (the update feed could not be read: the server did not answer in time, "
                             "and nothing was changed on this computer).")
    s.open(name, size)
    s.fits(name)


@pytest.mark.skipif(not os.environ.get("SPLITPLUS_SHOT"), reason="only makes pictures")
def test_pictures(s):
    out = Path(os.environ["SPLITPLUS_SHOT"])
    s.app.update("available", "Update to 3.1.0", "")
    for size in SIZES:
        for dark in (False, True):
            for name in ("workHelpBox", "workAboutBox", "workWelcomeBox"):
                s.open(name, size, dark)
                if name == "workHelpBox":
                    s.key(K.Key_Down)
                s.win.grabWindow().save(str(out / f"{name}-{size[0]}-{'dark' if dark else 'light'}.png"))


# ---------------------------------------------------------------- with the real app behind them
def test_with_the_real_backend(qapp, browser, tmp_path):
    import json

    from splitplus.library import Library
    from splitplus.ui.models import Backend
    path = tmp_path / "settings.json"
    b = Backend(settings_path=path, check_updates=False, library=Library.open(tmp_path / "library.json"),
                folder_opener=lambda folder: None)
    s = Screen(b)
    try:
        asked = []
        b.welcomeAsked.connect(lambda: asked.append(1))
        for name in ("workHelpBox", "workAboutBox", "workWelcomeBox"):
            box = s.box(name)
            box.open()
            QTest.qWait(60)
            s.fits(name)
            if name == "workAboutBox":
                assert "NO WARRANTY" in s.item("workAboutLegal").property("text")
                assert s.item("workAboutLink").property("text") == b.sourceUrl
            box.close()
            QTest.qWait(40)
        assert json.loads(path.read_text("utf-8"))["welcome_seen"] is True
        s.box("workHelpBox").open()
        QTest.qWait(60)
        s.click("workHelp_welcome")
        assert asked == [1] and s.problems == []
    finally:
        qInstallMessageHandler(None)
        b.shutdown()
        s.win.close()
        s.win.deleteLater()
        s.engine.deleteLater()


# ---------------------------------------------------------------- the list of keys: every key the screens take
NAME = {"Return": "Enter", "Enter": "Enter", "Escape": "Esc", "Backtab": "Shift+Tab", "PageUp": "PgUp", "PageDown": "PgDn",
        "F10": "Shift+F10", "Question": "?", "Plus": "+", "Minus": "-", "Equal": "+"}
TYPING = {"Backspace", "F35"}                # takes back a digit typed; the end of a run of keys


def taken_keys() -> set[str]:
    """What the screens' own key code asks for, in the words of the list."""
    out = set()
    for f in sorted(QML.glob("Work*.qml")):
        if f.name in ("WorkKeys.qml", "WorkBox.qml", "WorkMenu.qml", "WorkAsk.qml"):
            continue
        text = "\n".join(line.split("//")[0] for line in f.read_text("utf-8").splitlines())
        out |= {k for k in re.findall(r"Qt\.Key_(\w+)", text) if not re.fullmatch(r"F12", k)} - TYPING
        for table, mod in (("plain", "Ctrl+"), ("shifted", "Ctrl+Shift+")):
            m = re.search(rf"const {table} = \{{(.*?)\}}", text, re.S)
            if m and "wholeBook" in text:
                out |= {mod + k for k in re.findall(r"\[Qt\.Key_(\w+)\]:", m.group(1))}
    return {NAME.get(k, k) for k in out}


def listed_keys(text: str) -> set[str]:
    shown_keys = " ".join(re.findall(r'\["([^"]+)", ', text))
    words = set(re.split(r"[ ,]+", shown_keys))
    words |= {w.split("+")[-1] for w in words}
    if "Arrows" in words:
        words |= {"Left", "Right", "Up", "Down"}
    if "1 to 9" in shown_keys:
        words |= set("123456789")
    return words


def _final_list() -> str:
    text = KEYS_FILE.read_text(encoding="utf-8")
    if "History and By chapter" not in text:
        pytest.skip("the whole list of keys comes with the join of stage 5 (WIRING5.md, row D)")
    return text


def test_every_key_of_the_screens_is_in_the_list():
    listed = listed_keys(_final_list())
    assert len(taken_keys()) > 40
    assert sorted(taken_keys() - listed) == []


def test_a_key_that_is_missing_is_noticed():
    text = _final_list()
    assert "Ctrl+Shift+J" in taken_keys() - listed_keys(text.replace("Ctrl+Shift+J", "Ctrl+Shift+Q"))
    assert "F8" in taken_keys() - listed_keys(text.replace("F8 or F9", "F9"))


@pytest.mark.parametrize("size", SIZES)
def test_the_list_of_keys_fits_scrolls_and_begins_with_the_place_he_is_in(qapp, size, tmp_path):
    text = _final_list()
    for f in [*QML.glob("Work*.qml"), QML / "Press.qml", QML / "Theme.qml", QML / "AppMenu.qml", QML / "qmldir"]:
        shutil.copy(f, tmp_path)
    shutil.copytree(QML / "fonts", tmp_path / "fonts")
    (tmp_path / "WorkKeys.qml").write_text(text, encoding="utf-8")
    s = Screen(App(), tmp_path, 'WorkKeys { objectName: "workKeysBox" }')
    try:
        s.win.resize(*size)
        box = s.box("workKeysBox")
        for place, first in (("", "Checking"), ("table", "In the table"), ("parts", "Checking the parts of a chapter"), ("bychapter", "History and By chapter")):
            box.setProperty("place", place)
            box.open()
            QTest.qWait(80)
            s.fits("workKeysBox")
            assert box.property("columns").toVariant()[0][0]["name"] == first
            area = s.item("workKeysScroll")
            s.key(K.Key_End)
            assert area.property("contentY") == pytest.approx(max(0, area.property("contentHeight") - area.height()), abs=1)
            if os.environ.get("SPLITPLUS_SHOT") and place != "table":
                s.key(K.Key_Home)
                s.win.grabWindow().save(str(Path(os.environ["SPLITPLUS_SHOT"]) / f"keys-{place or 'work'}-{size[0]}.png"))
            box.setProperty("openedAt", 0)
            s.key(K.Key_Return)
            assert not box.property("visible")
        box.setProperty("textbook", False)
        assert not re.search(r"\bparts?\b", str(box.property("columns").toVariant()).lower())     # papers have none
        assert s.problems == []
    finally:
        qInstallMessageHandler(None)
        s.win.close()
        s.win.deleteLater()
        s.engine.deleteLater()
