"""The settings page of the new screens (WorkSettings.qml, settingsvm.py): every saved setting is there once and
writes exactly what the old control writes; the part names are kept or put back; keys, menus, both window sizes.

The page alone in a small window over a real Backend, off-screen, with made-up books and its own settings file."""
import json
import os
import string

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from dataclasses import fields  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import (Property, QCoreApplication, QEvent, QObject, QPoint, QPointF, Qt, QtMsgType, QUrl,  # noqa: E402
                            qInstallMessageHandler)
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.library import Library, held  # noqa: E402
from splitplus.quality import QualityReport  # noqa: E402
from splitplus.subsections import partnames  # noqa: E402
from splitplus.ui.app import QML_DIR, create_app  # noqa: E402
from splitplus.ui.models import Backend, PageProvider  # noqa: E402
from splitplus.ui.settings import Settings  # noqa: E402
from splitplus.ui.settingsvm import NO_NAMES, UNREAD, UNSAVED, OutputSettings  # noqa: E402
from tests.test_review_four import _hold, windows  # noqa: E402
from tests.test_ui_wiring import TITLES, _with_parts, make_book, own_appdata, ready, wait_until  # noqa: E402,F401

K, M, B = Qt.Key, Qt.KeyboardModifier, Qt.MouseButton
NONE, CTRL, SHIFT = M.NoModifier, M.ControlModifier, M.ShiftModifier

# the saved settings nobody sets on a page: the window's place and habits, the updater's, and the ribbon and panels
# of the old screens (they keep their value for those)
WITHOUT = {"window_place", "last_view", "new_screens", "welcome_seen", "last_add_dir", "update_feed_url", "settings_version",
           "ribbon_collapsed", "sidebar_folded", "page_panel"}
# saved setting -> (its group on the page, the control's name)
WHERE = {"output_dir": (0, "workSetOutput"), "coc_folders": (0, "workSetClassFolders"), "if_split": (0, "workSetIfSplit"),
         "open_after_export": (0, "workSetOpenAfter"), "chapter_root": (0, "workSetChapterRoot"),
         "chapter_pattern": (1, "workSetNaming"), "part_pattern": (1, "workSetPartNaming"), "part_names": (1, "workSetPartNames"),
         "subsection_files": (2, "workSetParts"), "part_layout": (2, "workSetPartLayout"), "paper_layout": (2, "workSetPapers"),
         "include_front_matter": (2, "workSetFront"), "part_folders": (2, "workSetPartFolders"), "index_file": (2, "workSetIndex"),
         "bookmarks": (3, "workSetBookmarks"), "searchable_text": (3, "workSetSearchable"), "mid_page": (3, "workSetMidPage"),
         "preset": (4, "workSetQuality"), "compression": (4, "workSetCompression"), "max_mb": (4, "workSetSize"),
         "dark": (5, "workSetLook")}
# the ones with a tick, with what the old control called
TICKS = {"coc_folders": "setCocFolders", "open_after_export": "setOpenAfterExport", "subsection_files": "setSubsectionFiles",
         "include_front_matter": "setIncludeFrontMatter", "part_folders": "setPartFolders", "index_file": "setIndexFile",
         "bookmarks": "setBookmarks", "searchable_text": "setSearchableText"}
FEW = {"if_split": "setIfSplit", "part_layout": "setPartLayout", "paper_layout": "setLayout", "mid_page": "setMidPage",
       "compression": "setCompression", "dark": "setDarkLook"}
MANY = {"chapter_pattern": "setNaming", "part_pattern": "partsVm.setNaming", "preset": "setPreset", "max_mb": "setSizeCap"}

HOST = b'''import QtQuick
import QtQuick.Window
Window {
    id: win
    width: 1266; height: 645; visible: true; color: Press.bg
    property var asked: []
    property int doneCount: 0
    property alias on: loader.active
    property alias page: loader.item
    Binding { target: Theme; property: "dark"; value: app.darkLook }
    Loader { id: loader; anchors.fill: parent; focus: true; sourceComponent: WorkSettings {
        onDone: win.doneCount++
        onAsk: (what) => win.asked = win.asked.concat([what]) } }
}'''


class WithSettings(Backend):
    """The Backend with what the lead adds to it (WIRING3): app.outputSettings, and a word when a setting that
    waited for a held file is saved at last."""
    def _output(self):
        if not hasattr(self, "settingsVm"):
            self.settingsVm = OutputSettings(self)
        return self.settingsVm
    outputSettings = Property(QObject, _output, constant=True)

    def _settings_again(self):
        waited = self._settings_unsaved
        super()._settings_again()
        if waited and not self._settings_unsaved:
            self.settingsChanged.emit()


class Page:
    def __init__(self, tmp, **kw):
        self.app, self.tmp, self.opened, self.said = create_app(["test"]), tmp, [], []
        self.path = tmp / "settings.json"
        self.b = WithSettings(**{**dict(
            settings_path=self.path, check_updates=False, library=Library.open(tmp / "library.json"),
            folder_opener=self.opened.append, chapter_maps_path=tmp / "maps.json", part_finder=_with_parts,
            inspector=lambda path, progress, cancel: QualityReport(path, 12)), **kw})
        self.b.message.connect(self.said.append)
        self.warned: list[str] = []
        self._was = qInstallMessageHandler(lambda t, c, text: self.warned.append(text) if t != QtMsgType.QtDebugMsg else None)
        self.engine = QQmlApplicationEngine()
        self.b.provider = PageProvider(self.b)
        self.engine.addImageProvider("pages", self.b.provider)
        self.engine.rootContext().setContextProperty("app", self.b)
        part = QQmlComponent(self.engine)
        part.setData(HOST, QUrl.fromLocalFile(str(QML_DIR / "x.qml")))
        self.win = part.create()
        assert self.win is not None, part.errorString()
        self.part = part
        self.win.requestActivate()
        QTest.qWait(60)

    @property
    def vm(self):
        return self.b.outputSettings

    @property
    def item(self):
        return self.win.property("page")

    def add_book(self, name="ABC Maths.pdf", titles=TITLES):
        (e,) = self.b.add_paths([make_book(self.tmp / name, titles)])
        assert wait_until(lambda: ready(self.b, e) and e.quality_done and not e.parts_running)
        QTest.qWait(40)
        return e

    def group(self, i):
        self.press(self.get(f"workSettingsGroup_{i}"))
        assert self.item.property("group") == i

    def all(self, name):
        return [x for x in _walk(self.item) if x.objectName() == name]

    def get(self, name):
        (one,) = self.all(name)
        return one

    def press(self, item, button=B.LeftButton, x=None):
        flick, y = self.get("workSettingsScroll"), item.mapToScene(QPointF(0, 0)).y()
        if item.property("height") + y > self.win.height():          # below: as the wheel would
            flick.setProperty("contentY", flick.property("contentHeight") - flick.property("height"))
        at = item.mapToScene(QPointF(min(item.width() / 2, 60) if x is None else x, item.height() / 2)).toPoint()
        assert 0 <= at.y() < self.win.height(), item.objectName()
        QTest.mouseClick(self.win, button, NONE, at)
        QTest.qWait(30)

    def key(self, *keys, mod=NONE):
        for k in keys:
            QTest.keyClick(self.win, k, mod)
        QTest.qWait(30)

    def write(self, text):
        for c in text:
            if c == "\n":
                QTest.keyClick(self.win, K.Key_Return)
            else:
                QTest.keyClick(self.win, c)
        QTest.qWait(20)

    def few(self, field, i):
        self.press(next(x for x in _walk(self.get(WHERE[field][1])) if x.objectName() == f"workSegment_{i}"))

    def at(self):
        """The name of what has the keys."""
        o = self.win.activeFocusItem()
        return o.objectName() if o else ""

    def saved(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def asked(self):
        v = self.win.property("asked")
        return list(v.toVariant() if hasattr(v, "toVariant") else v)

    def close(self):
        self.b.setDarkLook(False)
        self.b.outputSettings.shutdown()
        self.b.shutdown()
        self.win.close()
        qInstallMessageHandler(self._was)
        self.engine.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)      # now, not during the next test


def _walk(item):
    yield item
    for c in item.childItems():
        yield from _walk(c)


def _shown(item):
    return item.isVisible() and item.width() > 0 and item.height() > 0


@pytest.fixture
def page(tmp_path):
    p = Page(tmp_path)
    yield p
    bad = [w for w in p.warned if "qml" in w.lower() or "binding" in w.lower()]
    p.close()
    assert not bad, bad


def _old(tmp_path, before: str | None):
    """The old way beside it: a Backend of its own with the same settings file."""
    d = tmp_path / "old"
    d.mkdir(exist_ok=True)
    if before is None:
        (d / "settings.json").unlink(missing_ok=True)
    else:
        (d / "settings.json").write_text(before, encoding="utf-8")
    return Backend(settings_path=d / "settings.json", check_updates=False, library=Library.open(d / "library.json"),
                   folder_opener=lambda f: None), d / "settings.json"


def _same_file(a, b):
    """The same names and values in the same order (0 and 0.0 are one: a size read from a file is a float)."""
    a, b = (json.loads(p.read_text(encoding="utf-8")) for p in (a, b))
    return list(a.items()) == list(b.items())


# ---------------------------------------------------------------- nothing missing, nothing twice

def test_every_saved_setting_is_here_exactly_once(page):
    assert set(WHERE) == {f.name for f in fields(Settings)} - WITHOUT
    for field, (group, name) in WHERE.items():
        assert len(page.all(name)) == 1, field
        for g in range(6):
            page.item.setProperty("group", g)
            assert page.get(name).isVisible() == (g == group), (field, g)


def test_every_tick_writes_what_the_old_control_wrote(page, tmp_path):
    for field, slot in TICKS.items():
        group, name = WHERE[field]
        page.group(group)
        for _ in range(2):                                    # on and off again
            before = page.path.read_text(encoding="utf-8") if page.path.exists() else None
            old, there = _old(tmp_path, before)
            want = not getattr(old.settings, field)
            getattr(old, slot)(want)
            page.press(page.get(name))
            assert _same_file(page.path, there), field
            assert page.saved()[field] is want and page.get(name).property("on") is want
            old.shutdown()


def test_every_choice_writes_what_the_old_control_wrote(page, tmp_path):
    counts = {"part_layout": 3, "mid_page": 2, "dark": 2, "paper_layout": 3, "if_split": 3, "compression": 3,
              "chapter_pattern": 3, "part_pattern": 3, "preset": 5, "max_mb": 4}
    for field, slot in {**FEW, **MANY}.items():
        group, name = WHERE[field]
        page.group(group)
        at = page.get(name).property("at" if field in FEW else "index")
        order = [i for i in range(counts[field]) if i != at] + [at]          # every one, and back to the first
        for i in order:
            before = page.path.read_text(encoding="utf-8") if page.path.exists() else None
            old, there = _old(tmp_path, before)
            call = old
            for step in slot.split("."):
                call = getattr(call, step)
            call(bool(i) if field == "dark" else i)
            if field in FEW:
                page.few(field, i)
            else:
                page.press(page.get(name))
                assert page.get(name).property("menuOpen")
                page.press_menu(i)
            assert _same_file(page.path, there), (field, i)
            assert page.get(name).property("at" if field in FEW else "index") == i
            old.shutdown()


def _press_menu(self, i):
    o = next(x for x in _walk(self.win.contentItem()) if x.objectName() == f"workEntry_{i}" and x.isVisible())
    QTest.mouseClick(self.win, B.LeftButton, NONE, o.mapToScene(QPointF(30, 12)).toPoint())
    QTest.qWait(60)


Page.press_menu = _press_menu


def test_the_choices_carry_the_apps_own_number_of_words(page):
    b = page.b
    for field, words in (("if_split", b.ifSplitOptions), ("part_layout", b.partLayoutOptions), ("paper_layout", b.layoutOptions),
                         ("mid_page", b.midPageOptions), ("compression", b.compressionOptions)):
        opts = page.get(WHERE[field][1]).property("options")
        opts = opts.toVariant() if hasattr(opts, "toVariant") else opts
        assert len(opts) == len(words), field
        if field != "compression":
            assert list(opts) != list(words), "the short words stand on the buttons"


# ---------------------------------------------------------------- folders

def test_where_files_go(page, tmp_path):
    page.press(next(x for x in _walk(page.get("workSetOutput")) if x.objectName() == "workSegment_1"))
    assert page.asked() == ["chooseFolder"] and page.b.besideBook and not page.path.exists(), "only the picker's answer writes"
    page.b.setOutputFolder(QUrl.fromLocalFile(str(tmp_path / "out")))
    QTest.qWait(30)
    assert page.get("workSetOutputPath").property("text") == str(tmp_path / "out")
    page.press(page.get("workSetOutputAnother"))
    assert page.asked() == ["chooseFolder"] * 2
    page.few("output_dir", 0)
    assert page.b.besideBook and page.saved()["output_dir"] == ""


def test_a_drive_that_is_not_there_is_said(page):
    letter = next(c for c in reversed(string.ascii_uppercase) if not os.path.exists(f"{c}:\\"))
    page.b.setOutputFolder(f"{letter}:/Books")
    QTest.qWait(30)
    assert page.get("workSetOutputNote").property("text") == f"The folder cannot be reached: {letter}:\\Books"
    page.b.setOutputFolder(str(page.tmp / "not made yet"))
    assert page.vm.folderNote == "", "a folder the export will make is no fault"


def test_choosing_by_chapters_folder_here_starts_no_copy(page, tmp_path, monkeypatch):
    vm, did = page.b.chaptersVm, []
    monkeypatch.setattr(type(vm), "copyFolders", lambda self: did.append("copy"))
    monkeypatch.setattr(type(vm), "joinAll", lambda self: did.append("join"))
    vm._pending = "copy"                                      # asked for earlier, the picker closed without an answer
    page.press(page.get("workSetChapterRoot"))
    assert page.asked() == ["chooseChapterFolder"]
    page.vm.setChapterRoot(QUrl.fromLocalFile(str(tmp_path / "Chapters")))
    assert did == [] and vm._pending == ""
    assert page.saved()["chapter_root"] == str(tmp_path / "Chapters") == vm.root == page.vm.chapterRoot
    page.vm.openChapterRoot()
    assert page.opened == [] and page.said[-1] == "This folder does not exist yet."
    (tmp_path / "Chapters").mkdir()
    page.vm.openChapterRoot()
    assert page.opened == [str(tmp_path / "Chapters")]


# ---------------------------------------------------------------- names

def test_a_pattern_written_by_hand_is_shown_and_stays(tmp_path):
    Settings(chapter_pattern="{num} = {title}", part_pattern="{num}-{pnum} {part}", welcome_seen=True).save(tmp_path / "settings.json")
    page = Page(tmp_path)
    try:
        page.group(1)
        assert page.get("workSetNaming").property("text") == "Custom: {num} = {title}"
        assert page.get("workSetPartNaming").property("text") == "Custom: {num}-{pnum} {part}"
        assert page.vm.examples["chapter"] == "06 = Partnership Accounts.pdf" and page.vm.examples["part"] == "06-2 MCQs.pdf"
        page.press(page.get("workSetPartNaming"))
        page.press_menu(3)                                    # the custom one again
        page.b.setIndexFile(False)
        assert (page.saved()["part_pattern"], page.saved()["chapter_pattern"]) == ("{num}-{pnum} {part}", "{num} = {title}")
        page.press(page.get("workSetPartNaming"))
        page.press_menu(1)
        assert page.saved()["part_pattern"] == "Part {pnum} - {part}" and len(page.vm.partNamingOptions) == 3
    finally:
        page.close()


def test_the_examples_are_names_the_export_writes(page, tmp_path):
    page.b.setSubsectionFiles(True)
    page.b.setOpenAfterExport(False)
    assert page.vm.examples["part"].startswith("Book name")   # no book yet: made up
    e = page.add_book()
    assert page.vm.examples["part"] == "ABC Maths - Ch-02 - Part 1 - Theory.pdf", "found later, without a setting changed"
    page.b.setNaming(2)
    page.vm.setPartNaming(2)
    said = page.vm.examples
    done = []
    page.b.exportFinished.connect(lambda *a: done.append(a))
    page.b.exportNow()
    assert wait_until(lambda: done)
    names = {f for _, _, fs in os.walk(e.exported_to) for f in fs}
    assert {said["chapter"], said["part"]} <= names, (said, names)
    assert said["chapter"].startswith("Chapter 01") and said["part"].startswith("02.1")
    assert os.path.normpath(said["folder"]) == os.path.normpath(e.exported_to)
    page.b.setNaming(1)                                       # at once, not after the next opening
    QTest.qWait(20)
    page.group(1)
    assert any("For example: 01 " in str(x.property("text")) for x in _walk(page.item) if _shown(x))


def test_the_names_box_keeps_what_was_typed(page):
    page.group(1)
    box = page.get("workSetPartNames")
    first = "\n".join(partnames.FIRST)
    assert box.property("text") == first
    page.press(box)
    assert page.at() == "workSetPartNames" and page.item.property("typing")
    page.key(K.Key_A, mod=CTRL)
    page.write("Theory\nmy own sums")
    assert not page.path.exists(), "nothing is written while he types"
    page.b.setIndexFile(False)                                # a refresh from the app meanwhile
    QTest.qWait(30)
    assert box.property("text") == "Theory\nmy own sums"
    assert page.get("workSetPartNamesDone").isVisible()
    page.press(page.get("workSetPartNamesDone"))
    assert not page.get("workSetPartNamesDone").isVisible()
    assert page.saved()["part_names"] == "Theory\nmy own sums" and not page.item.property("typing")
    assert page.b.partsVm.names == ["Theory", "my own sums"], "the keys 1 to 9 have them"


def test_leaving_the_names_box_keeps_it_every_way(page):
    ways = {"tab": lambda: page.key(K.Key_Tab), "group": lambda: page.press(page.get("workSettingsGroup_3")),
            "beside": lambda: QTest.mouseClick(page.win, B.LeftButton, NONE, QPoint(1100, 60)),
            "done": lambda: page.press(page.get("workSettingsDone")), "taken away": lambda: page.win.setProperty("on", False)}
    for n, (way, go) in enumerate(ways.items(), 1):
        page.group(1)
        page.press(page.get("workSetPartNames"))
        page.key(K.Key_A, mod=CTRL)
        page.write(f"Names {n}")
        go()
        QTest.qWait(40)
        assert page.saved()["part_names"] == f"Names {n}", way


def test_esc_puts_the_old_names_back_then_leaves(page):
    page.group(1)
    box = page.get("workSetPartNames")
    page.press(box)
    page.write("xyz")
    page.key(K.Key_Escape)
    assert box.property("text") == "\n".join(partnames.FIRST) and page.win.property("doneCount") == 0
    assert not page.path.exists() and not page.item.property("typing")
    page.key(K.Key_Escape)
    assert page.win.property("doneCount") == 1 and not page.path.exists()


def test_an_empty_names_box_says_so_and_is_kept(page):
    page.group(1)
    page.press(page.get("workSetPartNames"))
    page.key(K.Key_A, mod=CTRL)
    page.key(K.Key_Delete)
    assert page.get("workSetPartNamesNote").property("text") == NO_NAMES
    page.key(K.Key_Tab)
    assert page.saved()["part_names"] == "" and page.b.partsVm.names == []
    assert page.get("workSetPartNamesNote").property("text") == NO_NAMES
    assert "30 names" in page.vm.namesNote("\n".join(f"n{i}" for i in range(31)))
    assert "is cut after 60" in page.vm.namesNote("w" * 61) and page.vm.namesNote("w" * 60) == ""


def test_nothing_is_written_after_the_closing(page):
    page.vm.shutdown()
    page.vm.setPartNames("Late")
    assert not page.path.exists()


# ---------------------------------------------------------------- the settings file held by another program

@windows
def test_a_held_file_is_said_until_it_is_over(tmp_path, monkeypatch):
    monkeypatch.setattr(held, "TRIES", 1)
    Settings(output_dir="D:/Out", welcome_seen=True).save(tmp_path / "settings.json")
    let_go = _hold(tmp_path / "settings.json")
    page = None
    try:
        page = Page(tmp_path)
        page.b.HISTORY_AGAIN_MS = 100
        line = page.get("workSettingsHeld")
        assert line.isVisible() and page.vm.held == UNREAD
        page.b.setIndexFile(False)
        assert page.vm.held == UNREAD
    finally:
        let_go()
    try:
        assert wait_until(lambda: not line.isVisible(), timeout=20)
        assert page.saved()["output_dir"] == "D:/Out" and page.saved()["index_file"] is False
        page.b._settings_unsaved = True                       # read, but it could not be written
        page.b.settingsChanged.emit()
        assert line.isVisible() and page.vm.held == UNSAVED
        for words in (UNREAD, UNSAVED):
            assert "Output tab" not in words
    finally:
        page.close()


# ---------------------------------------------------------------- keys, menus, size

def test_every_setting_by_the_keyboard_alone(page):
    page.key(K.Key_Down, K.Key_Down)
    assert page.item.property("group") == 2
    page.key(K.Key_Up)
    assert page.item.property("group") == 1
    for g in range(6):
        page.item.setProperty("group", g)
        page.item.metaObject().invokeMethod(page.item, "settle")
        got = []
        for _ in range(12):
            page.key(K.Key_Tab)
            if page.at() in ("workSettings", ""):
                break
            got.append(page.at())
        want = {n for x, (i, n) in WHERE.items() if i == g}
        assert want <= set(got) and len(got) == len(set(got)), (g, got)
        back = []
        for _ in range(12):
            page.key(K.Key_Backtab, mod=SHIFT)
            if page.at() == "workSettings":
                break
            back.append(page.at())
        assert back == got[::-1], g
    page.item.setProperty("group", 3)
    page.key(K.Key_Tab, K.Key_Space)
    assert page.saved()["bookmarks"] is False
    page.key(K.Key_Tab, K.Key_Tab, K.Key_Right)
    assert page.saved()["mid_page"] == "overlap"
    page.key(K.Key_Right)
    page.key(K.Key_Left)
    assert page.saved()["mid_page"] == "crop"
    page.item.metaObject().invokeMethod(page.item, "settle")
    page.item.setProperty("group", 4)
    page.key(K.Key_Tab, K.Key_Return)
    QTest.qWait(60)
    page.key(K.Key_Down, K.Key_Return)
    QTest.qWait(80)
    assert page.saved()["preset"] == "balanced"
    assert page.at() == "workSetQuality", "the keys come back to the list's button"
    page.key(K.Key_Return)
    QTest.qWait(60)
    page.key(K.Key_Escape)
    QTest.qWait(60)
    assert page.win.property("doneCount") == 0 and page.at() == "workSetQuality"
    page.key(K.Key_Escape)
    assert page.win.property("doneCount") == 1


def test_letters_and_enter_do_nothing_here(page):
    before = page.item.property("group")
    page.key(K.Key_G, K.Key_L, K.Key_Return, K.Key_Delete, K.Key_Space, K.Key_1)
    assert not page.path.exists() and page.win.property("doneCount") == 0 and page.item.property("group") == before


def test_the_right_click_menu(page, tmp_path):
    def lines(item):
        page.press(item, B.RightButton)
        out = [x for x in _walk(page.win.contentItem()) if x.objectName().startswith("workEntry_") and x.isVisible()]
        return {x.property("text"): x for x in out if x.property("text")}

    got = lines(page.get("workSetClassFolders"))
    assert list(got) == ["Turn it off", "Done"]
    QTest.mouseClick(page.win, B.LeftButton, NONE, got["Turn it off"].mapToScene(QPointF(20, 10)).toPoint())
    QTest.qWait(60)
    assert page.saved()["coc_folders"] is False
    got = lines(page.get("workSetOutput"))
    assert list(got) == ["Open the folder", "Another folder…", "Beside each book", "Done"]
    QTest.mouseClick(page.win, B.LeftButton, NONE, got["Another folder…"].mapToScene(QPointF(20, 10)).toPoint())
    QTest.qWait(60)
    assert page.asked() == ["chooseFolder"]
    page.group(1)
    box = page.get("workSetPartNames")
    page.press(box)
    page.write("my ")
    page.key(K.Key_A, mod=CTRL)
    got = lines(box)
    assert list(got) == ["Cut", "Copy", "Paste", "Select all", "Done"]
    page.key(K.Key_Escape)
    assert page.at() == "workSetPartNames" and not page.saved()["part_names"].startswith("my "), "a menu is not leaving the box"
    assert box.property("text").startswith("my Theory") or "my " in box.property("text")
    page.key(K.Key_Escape)
    assert "my " not in box.property("text")
    page.group(4)
    got = lines(page.get("workSetQuality"))
    assert list(got)[:5] == page.b.presetOptions and list(got)[-1] == "Done"
    page.key(K.Key_Escape)
    assert page.win.property("doneCount") == 0
    got = lines(page.get("workSettingsGroup_1"))
    assert list(got) == ["Done"]
    QTest.mouseClick(page.win, B.LeftButton, NONE, got["Done"].mapToScene(QPointF(20, 10)).toPoint())
    QTest.qWait(60)
    assert page.win.property("doneCount") == 1


@pytest.mark.parametrize("size", [(1266, 645), (1100, 596)])
def test_nothing_is_cut_off_and_nothing_is_too_small(page, size):
    page.b.setOutputFolder("D:/" + "A very long folder name for every book of class twelve/" * 4)
    page.vm.setChapterRoot("D:/" + "Another long folder name for the chapters/" * 5)
    page.b.settings.chapter_pattern = "{book} - {title}" * 3
    page.b.settingsChanged.emit()
    page.win.resize(*size)
    flick = page.get("workSettingsScroll")
    for g in range(6):
        page.item.setProperty("group", g)
        QTest.qWait(60)
        for x in _walk(page.item):
            if not _shown(x) or not isinstance(x.property("text"), str) or not x.property("text") or not hasattr(x, "metaObject"):
                continue
            if x.property("font") is not None and x.metaObject().indexOfProperty("paintedWidth") >= 0:
                assert x.property("font").pixelSize() >= 13, x.property("text")
                right = x.mapToScene(QPointF(x.width(), 0)).x()
                assert right <= size[0] and x.property("paintedWidth") <= x.width() + 1.5, (g, x.property("text"))
        assert flick.property("contentHeight") >= max(
            x.mapToItem(flick, QPointF(0, x.height())).y() + flick.property("contentY")
            for n in WHERE.values() if n[0] == g for x in page.all(n[1]))
    page.item.setProperty("group", 0)
    page.item.metaObject().invokeMethod(page.item, "settle")
    page.win.resize(size[0], 380)                             # lower than all of it: Tab brings what it reaches into sight
    QTest.qWait(60)
    for _ in range(6):
        page.key(K.Key_Tab)
        o = page.win.activeFocusItem()
        y = o.mapToScene(QPointF(0, 0)).y()
        assert 0 <= y and y + o.height() <= 380, o.objectName()
