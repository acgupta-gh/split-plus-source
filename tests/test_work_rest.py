"""What only a test of an old screen still guarded (29 Dec 2026; docs/redesign/TEST-FATE.md names which): the same
things on the new screens, so that the old screens and their tests can go. The real app, off-screen, made-up books."""
import re
from pathlib import Path

import pytest
from PySide6.QtCore import Q_ARG, Q_RETURN_ARG, QMetaObject, QObject, QPointF, QRectF
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlProperty
from PySide6.QtTest import QTest

from splitplus.library import Library
from splitplus.models import Certainty
from splitplus.quality import QualityReport
from splitplus.ui.app import create_app, create_engine
from splitplus.ui.models import Backend
from splitplus.ui.settings import Settings
from splitplus.ui.terms import WORDS
from tests.test_export_window import check, ready as check_ready, written, x  # noqa: F401
from tests.test_ui_wiring import TITLES, _with_parts, make_book, ready, wait_until
from tests.test_work_home_window import bad, e, home, up  # noqa: F401
from tests.test_work_library_window import act
from tests.test_work_notices import n, read  # noqa: F401
from tests.test_work_places import panel, steps, view
from tests.test_work_window import (ALT, B, CTRL, K, NONE, SHIFT, Window, _clean, _front, _is_a, _plan, problems, r,  # noqa: F401
                                    real_window, walk)
from tests.test_work_window_review import opened

QML = Path(__file__).resolve().parents[1] / "splitplus" / "ui" / "qml"
SIZES = [(1266, 689), (1100, 640)]
# what WorkView.act is told -> the place that opens
PLACES = {"table": "table", "allParts": "allparts", "kindPages": "kinds", "allPages": "pages", "badPages": "bad", "history": "history",
          "byChapter": "bychapter", "output": "settings", "export": "export"}


def rect(item):
    a, b = item.mapToScene(QPointF(0, 0)), item.mapToScene(QPointF(item.width(), item.height()))
    return QRectF(a, b)


def typed(w, text):
    for c in text:
        QTest.keyClick(w.win, c)
    QTest.qWait(30)


def section(w, title):
    return next(s for s in w.e.plan.sections if s.title == title)


def chosen(w, what):
    """An entry of the right-click menu that is open is pressed."""
    menu = w.get("workMenu")
    assert wait_until(lambda: menu.property("visible"), 5)
    w.click(w.drawn("workEntry_" + what, menu.property("contentItem")))
    QTest.qWait(60)


# ---------------------------------------------------------------- the window: where, how large, which place

@pytest.fixture
def start(tmp_path, problems, monkeypatch):  # noqa: F811
    """start(place=, view=) = Split+ Preview opened again on what the settings file says."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    problems.clear()
    made = []

    def go(place=None, last=None):
        file = tmp_path / "settings.json"
        s = Settings.load(file)
        if place is not None:
            s.window_place = place
        if last is not None:
            s.last_view = last
        s.save(file)
        w = object.__new__(Window)
        w.tmp, w.said, w.book = tmp_path, [], tmp_path / "a.pdf"
        w.b = Backend(settings_path=file, check_updates=False, library=Library.open(tmp_path / "library.json"),
                      folder_opener=lambda f: None, chapter_maps_path=tmp_path / "maps.json", part_finder=_with_parts,
                      open_books_dir=tmp_path / "open",
                      inspector=lambda path, progress, cancel: QualityReport(path, 18, page_labels=[str(i + 1) for i in range(18)]))
        w.b.preview = True
        w.b.message.connect(w.said.append)
        w.engine, _ = create_engine(create_app(["test"]), backend=w.b)
        w.win = w.engine.rootObjects()[0]
        QTest.qWait(100)
        w.b.bring_back_books()
        assert wait_until(lambda: not any(x.restoring for x in w.b._entries), 30)
        QTest.qWait(100)
        made.append(w)
        return w

    def add(w):
        if not w.book.exists():
            make_book(w.book, TITLES, 6)
        (w.e,) = w.b.add_paths([w.book])
        assert wait_until(lambda: ready(w.b, w.e) and w.e.quality_done and not w.e.parts_running, 30)
        QTest.qWait(100)
        return w.e
    go.add = add
    go.saved = lambda: Settings.load(tmp_path / "settings.json")
    yield go
    for w in made:
        w.win.setProperty("closeConfirmed", True)
        w.win.setProperty("visible", False)
        w.shut()
    assert [m for m in problems if "qml" in m.lower()] == []


# ---------------------------------------------------------------- the installed app offers both (2.20)

@pytest.fixture
def installed(tmp_path, problems, monkeypatch):  # noqa: F811
    """installed() = the installed app opened: not the Preview, its settings kept from one start to the next."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    problems.clear()
    made = []

    def go():
        w = object.__new__(Window)
        w.tmp, w.said, w.book = tmp_path, [], tmp_path / "a.pdf"
        w.b = Backend(settings_path=tmp_path / "settings.json", check_updates=False, library=Library.open(tmp_path / "library.json"),
                      folder_opener=lambda f: None, chapter_maps_path=tmp_path / "maps.json", part_finder=_with_parts,
                      inspector=lambda path, progress, cancel: QualityReport(path, 18, page_labels=[str(i + 1) for i in range(18)]))
        w.b.new_screens = True
        w.b.message.connect(w.said.append)
        w.engine, _ = create_engine(create_app(["test"]), backend=w.b)
        w.win = w.engine.rootObjects()[0]
        w.win.resize(1266, 689)
        w.win.requestActivate()
        QTest.qWait(100)
        made.append(w)
        return w
    go.file = tmp_path / "settings.json"
    yield go
    for w in made:
        w.win.setProperty("closeConfirmed", True)
        w.win.setProperty("visible", False)
        w.shut()
    assert [m for m in problems if "qml" in m.lower()] == []


def test_the_installed_app_opens_as_before_and_changes_over_and_back(installed):
    w = installed()
    assert not w.b.isPreview and "PREVIEW" not in w.win.property("title")
    assert w.shows("oldScreens") and not w.win.property("workOn") and w.shows("newScreenButton")
    assert w.win.findChild(QObject, "workView") is None          # nothing of them is read until he asks
    make_book(w.book, TITLES, 6)
    (w.e,) = w.b.add_paths([w.book])
    assert wait_until(lambda: ready(w.b, w.e) and w.e.quality_done and not w.e.parts_running, 30)
    QTest.qWait(80)
    assert w.shows("oldScreens") and not w.win.property("workOn")            # a book found does not bring them up either
    w.b.selectSection(0)
    w.b.renameSection("Named on the old screens", "1")
    was = _plan(w), steps(w)
    for size in SIZES:                                         # the button is whole, and inside the window
        w.win.resize(*size)
        QTest.qWait(60)
        button = w.drawn("newScreenButton")
        assert rect(button).right() <= size[0] and button.width() >= button.property("implicitWidth") - 1
    w.click(w.drawn("newScreenButton"))
    QTest.qWait(100)
    assert w.win.property("workOn") and (w.shows("workList") or w.shows("workCard_0"))
    assert (_plan(w), steps(w)) == was
    opened(w, TITLES[1])
    w.key(K.Key_L)
    assert not section(w, TITLES[1]).included
    w.key(K.Key_F12)
    assert w.shows("oldScreens") and not w.win.property("workOn") and not section(w, TITLES[1]).included
    w.key(K.Key_Z, CTRL)                                       # the old screens take back what the new ones did
    assert (_plan(w), steps(w)) == was
    assert w.win.property("title").endswith("Split+ by AC GUPTA")


def test_the_installed_app_opens_on_the_screens_he_left_it_on(installed):
    w = installed()
    w.key(K.Key_L, CTRL | SHIFT)                               # any other setting saved
    assert "new_screens" not in installed.file.read_text(encoding="utf-8")       # the file says nothing new until he changes over
    w.key(K.Key_F12)
    assert w.win.property("workOn") and w.shows("workHome")
    w.key(K.Key_4, CTRL)
    closed(w)
    w = installed()
    assert w.win.property("workOn") and panel(w) == "history" and "PREVIEW" not in w.win.property("title")
    w.key(K.Key_F12)
    assert w.shows("oldScreens")
    closed(w)
    w = installed()
    assert w.shows("oldScreens") and not w.win.property("workOn") and w.win.property("view") == 0
    assert "new_screens" not in installed.file.read_text(encoding="utf-8")


def test_an_update_is_offered_on_the_new_screens_too(installed):
    w = installed()
    w.key(K.Key_F12)
    found = type("Found", (), {"manifest": type("M", (), {"version": "9.9.9"})()})()
    w.b._update_found, w.b._update_state = found, "available"
    w.b.updateChanged.emit()
    QTest.qWait(60)
    act(w, "help")
    assert wait_until(lambda: w.b.updateButtonText == "Update to 9.9.9", 3)
    texts = [str(c.property("text")) for c in walk(w.win.contentItem()) if c.isVisible() and c.property("text")]
    texts += [str(o.property("text")) for o in w.win.findChildren(QObject) if o.property("visible") and o.property("text")]
    assert any("Update to 9.9.9" in t for t in texts)


def closed(w):
    w.win.close()
    QTest.qWait(80)
    assert not w.win.property("visible")
    w.b.shutdown()                                            # as app.py does when the window is gone: the open books are kept


@pytest.mark.parametrize("last, place", [(4, "history"), (5, "bychapter")])
def test_it_opens_where_and_as_it_was_closed(start, last, place):
    w = start("30,40,1150,660,0", last)
    scr = QGuiApplication.primaryScreen().geometry()          # (off-screen tests: 800 x 800)
    assert w.win.property("width") == min(1150, scr.width()) and w.win.property("height") == min(660, scr.height() - 40)
    assert w.win.property("workOn") and panel(w) == place
    w.key(K.Key_Escape)
    assert panel(w) == "" and w.shows("workHome")
    closed(w)
    assert start.saved().last_view == 0                       # he went back: that is the place now
    w = start()
    assert panel(w) == ""
    w.key(K.Key_4 if last == 4 else K.Key_5, CTRL)
    closed(w)
    assert start.saved().last_view == last


def test_all_pages_comes_back_with_the_book_that_comes_back(start):
    w = start()
    start.add(w)
    w.key(K.Key_G)
    assert panel(w) == "pages"
    closed(w)
    assert start.saved().last_view == 6
    w = start()
    assert len(w.b._entries) == 1 and wait_until(lambda: panel(w) == "pages", 10)
    assert w.win.property("workOn") and w.has_keys()
    w.key(K.Key_Escape)
    assert panel(w) == "" and home(w) == ""
    closed(w)
    assert start.saved().last_view == 0


@pytest.mark.parametrize("last", [1, 2, 3, 6])
def test_a_new_book_opens_on_its_chapters_whatever_place_was_open_last(start, last):
    """His own settings say 6 (All pages): a book he adds shows its first question, on the new screens."""
    w = start(last=last)
    assert w.win.property("workOn") and panel(w) == "" and w.shows("workHome")
    act(w, "settle")                                          # (he is at work: what was open last is past)
    start.add(w)
    assert w.win.property("workOn") and panel(w) == "" and home(w) == "" and w.shows("workCard_0"), w.said
    assert not any("F12 opens the new screen" in t for t in w.said)


def test_closed_maximised_keeps_the_size_he_last_chose(start):
    w = start()
    w.win.setProperty("width", 1150)
    w.win.setProperty("height", 660)
    QTest.qWait(50)
    w.win.setProperty("visibility", 4)                        # Window.Maximized
    QTest.qWait(100)
    closed(w)
    assert start.saved().window_place.split(",")[2:] == ["1150", "660", "1"]


def test_a_place_on_a_monitor_that_is_gone_opens_on_a_screen_and_fits(start):
    w = start("9000,9000,4000,3000,0")
    scr = QGuiApplication.primaryScreen().geometry()
    x_, y, wide, high = (w.win.property(p) for p in ("x", "y", "width", "height"))
    slack = 8                                                  # the platform may nudge by a frame
    assert wide <= scr.width() and high <= scr.height()
    assert scr.left() - slack <= x_ <= scr.right() - wide + 1 + slack and scr.top() - slack <= y <= scr.bottom()


def test_the_title_the_logo_and_the_look_that_is_kept(start):
    w = start()
    assert w.win.property("title").endswith("Split+ by AC GUPTA") and not QGuiApplication.windowIcon().isNull()
    assert not w.b.darkLook
    w.key(K.Key_L, CTRL | SHIFT)
    assert w.b.darkLook and start.saved().dark
    w.key(K.Key_L, CTRL | SHIFT)
    assert not w.b.darkLook and not start.saved().dark


def test_closing_keeps_everything_and_asks_only_when_it_cannot(start):
    w = start()
    start.add(w)
    opened(w, TITLES[0])
    w.b.property("work").rename("Another name")
    write, store = w.b._keep.store.write, w.b._keep.store
    store.write = lambda *a: (_ for _ in ()).throw(OSError("disk full"))
    w.win.close()
    QTest.qWait(200)
    box = w.get("unexportedDialog")
    assert box.property("visible") and w.win.property("visible") and "Closing loses them" in box.property("text")
    assert wait_until(lambda: box.property("opened"), 10)
    QMetaObject.invokeMethod(box, "reject")
    assert wait_until(lambda: not box.property("visible"), 10)
    store.write = write
    closed(w)
    w = start()
    assert w.b._entries[0].plan.sections[0].title == "Another name" and w.win.property("workOn")


# ---------------------------------------------------------------- a box that is open is not walked over

def boxes(w, of_home=False):
    """Every box and menu of the new screens that is built; those of the screen without a book apart: they never open over a book."""
    def inside(o):                                             # a menu of a box: it opens only over that box, which holds the screen
        while (o := o.parent()) is not None:
            if o.metaObject().className().startswith("Work") and _is_a(o, "QQuickPopup"):
                return True
        return False
    own = {id(o) for o in w.win.findChild(QObject, "workHome").findChildren(QObject)} if w.win.findChild(QObject, "workHome") else set()
    return [o for o in w.win.findChildren(QObject)
            if o.metaObject().className().startswith("Work") and _is_a(o, "QQuickPopup") and (id(o) in own) == of_home and not inside(o)]


def held(w, o, free):
    """The box is opened and closed: the screen is held for just that long."""
    name = o.objectName() or o.metaObject().className()
    if _is_a(o, "QQuickMenu"):
        QMetaObject.invokeMethod(o, "show", Q_ARG("QVariant", [dict(id="x", text="An entry", keys="", on=True)]),
                                 Q_ARG("QVariant", view(w)), Q_ARG("QVariant", 40), Q_ARG("QVariant", 40))
    else:
        QMetaObject.invokeMethod(o, "open")
    assert wait_until(lambda: o.property("visible"), 5), name
    QTest.qWait(20)
    assert w.b._screen_busy and not free(), name
    assert view(w).property("busy") or panel(w) == "settings", name        # (the lists of the settings page have the keys themselves)
    QMetaObject.invokeMethod(o, "close")
    assert wait_until(lambda: not o.property("visible"), 5), name
    QTest.qWait(20)
    assert not view(w).property("busy"), name
    return name


def test_the_boxes_of_the_screen_without_a_book_hold_it_too(e):  # noqa: F811
    act(e, "settle")
    names = [held(e, o, lambda: not e.b._screen_busy) for o in boxes(e, of_home=True)]
    assert "workHomeMenu" in names and not e.b._screen_busy


def test_every_box_and_menu_holds_the_screen_while_it_is_open(r):  # noqa: F811
    """A book that waited does not come to the front over it, and no key goes through to the book beneath."""
    r.e.added_at = r.b._at_work()
    assert r.b._screen_free(r.e) and not r.b._screen_busy
    for sets in (False, True):                                 # (built at their first use)
        QMetaObject.invokeMethod(view(r), "openJoin", Q_ARG("QVariant", sets))
        QTest.qWait(40)
        for o in boxes(r):
            if o.property("visible"):
                QMetaObject.invokeMethod(o, "close")
        r.gone()
    seen = {}
    for what in ("", *PLACES):
        if what:
            act(r, what)
            assert panel(r) == PLACES[what]
        for o in boxes(r):
            if id(o) in seen:
                continue
            seen[id(o)] = held(r, o, lambda: r.b._screen_free(r.e))
        act(r, "work")
        assert not r.b._screen_busy, what
    assert len(seen) >= 20, sorted(seen.values())


def test_a_short_message_covers_no_button(r):  # noqa: F811
    seen = 0
    for size in SIZES:
        r.win.resize(*size)
        for what in ("", *PLACES):
            if what:
                act(r, what)
            for text in ("Chapter 2 now starts on page 14.", "A long message about this chapter. " * 9):
                r.b.message.emit(text)
                QTest.qWait(60)
                note = rect(r.drawn("workNotice"))
                assert note.left() >= 0 and note.right() <= size[0]
                for c in walk(view(r)):
                    if c.isVisible() and c.objectName() in ANSWERS and c.height() < 100:      # (a place has such a name too)
                        seen += 1
                        assert not note.intersects(rect(c)), (c.objectName(), what, size, len(text))
            act(r, "work")
    r.win.resize(*SIZES[0])
    assert seen >= 40


# the buttons that answer, keep or write something, in every place
ANSWERS = {"workYes", "workNo", "workMore", "workAddPart", "workExport", "workUndo", "workRedo", "workExportMain", "workExportBack",
           "workBadLeft", "workBadRight", "workBadOut", "workBadOpen", "workTableYes", "workTableNo", "workSettingsDone",
           "bycCopy", "bycJoinAll", "bycSave", "bycMatch", "workKindClose", "workPagesStart", "workPagesPart",
           "workPartsMain", "workPartsNotHere", "workPartsBackToBook", "workPartsNone", "workPartsDrop", "workPartsMove"}


# ---------------------------------------------------------------- boxes to type in

def test_every_box_to_type_in_is_one_of_the_shared_ones():
    """A box of its own has its own faults: how it keeps, puts back and gives the keys back is written once."""
    own = {q.name for q in QML.glob("Work*.qml") if re.search(r"^\s*(T\.)?(TextField|TextArea|SpinBox|ComboBox)\s*\{", q.read_text(encoding="utf-8"), re.M)}
    assert own == {"WorkBox.qml",            # the shared box
                   "WorkCell.qml",           # a cell of the table
                   "WorkKindsView.qml",      # the one name box of All parts
                   "WorkSettings.qml"}       # the list of names: several lines


@pytest.mark.parametrize("dark", [False, True])
def test_a_box_to_type_in_can_be_seen_to_be_one(r, dark):  # noqa: F811
    opened(r, TITLES[1])
    r.b.setDarkLook(dark)
    try:
        for what, names in (("", {"workName", "workStart"}), ("byChapter", {"bycSubject"})):
            if what:
                act(r, what)
            there = {c.objectName(): c for c in walk(view(r)) if c.property("isTextBox") is True and c.isVisible() and c.property("plain") is not True}
            assert names <= set(there), (what, sorted(there))
            for name, box in there.items():
                edge = box.property("background")
                assert QQmlProperty(edge, "border.width").read() >= 1, name
                line, fill = QQmlProperty(edge, "border.color").read(), edge.property("color")
                assert line.alpha() == 255 and abs(line.lightness() - fill.lightness()) >= 12, (name, line.name(), fill.name())
            act(r, "work")
    finally:
        r.b.setDarkLook(False)


def test_a_slip_in_a_parts_name_is_offered_the_name_it_means(r):  # noqa: F811
    opened(r, TITLES[1])
    r.key(K.Key_Down)
    r.key(K.Key_Down)
    assert _front(r)["kind"] == "part"
    r.key(K.Key_F2)
    typed(r, "Asserson Reasoning")
    r.key(K.Key_Return)
    names = [p["name"] for p in _front(r)["parts"]]
    assert "Assertion-Reason" in names and not any("Asserson" in x_ for x_ in names), names
    r.key(K.Key_F2)                                            # his own words stay his own
    typed(r, "Lab work of the term")
    r.key(K.Key_Return)
    assert "Lab work of the term" in [p["name"] for p in _front(r)["parts"]]


# ---------------------------------------------------------------- keys

def test_shift_f2_names_the_chapter_while_a_part_is_in_front(r):  # noqa: F811
    s = opened(r, TITLES[1])
    r.key(K.Key_Down)
    r.key(K.Key_Down)
    part = _front(r)["key"]
    assert _front(r)["kind"] == "part"
    r.key(K.Key_F2, SHIFT)
    assert _front(r)["kind"] != "part" and r.win.activeFocusItem().objectName() == "workName"
    typed(r, "Another name")
    r.key(K.Key_Return)
    assert s.title == "Another name" and steps(r) == 1 and r.has_keys()
    r.key(K.Key_Z, CTRL)
    r.key(K.Key_Down)
    r.key(K.Key_Down)
    assert _front(r)["key"] == part
    r.key(K.Key_F2)                                            # F2 alone: the part, as before
    typed(r, "Half")
    r.key(K.Key_F2, SHIFT)                                     # what was half typed is kept, on the part
    assert any(p["name"] == "Half" for p in _front(r)["parts"]) and r.win.activeFocusItem().objectName() == "workName"
    r.key(K.Key_Escape)
    r.key(K.Key_F2, SHIFT)                                     # with no part in front: the number, as it is written in the list
    assert r.win.activeFocusItem().objectName() == "workNumber"
    r.key(K.Key_Escape)


def test_the_end_of_a_chapter_and_of_a_part_moves_with_ctrl_shift_and_an_arrow(r):  # noqa: F811
    s, after = opened(r, TITLES[0]), section(r, TITLES[1])
    end, begins, was = s.end_page, after.start_page, _plan(r)
    r.key(K.Key_Left, CTRL | SHIFT)
    assert (s.end_page, steps(r)) == (end - 1, 1)
    r.key(K.Key_Right, CTRL | SHIFT)
    assert (s.end_page, steps(r)) == (end, 2) and after.start_page == begins
    r.key(K.Key_Z, CTRL)
    r.key(K.Key_Z, CTRL)
    assert _plan(r) == was
    s = opened(r, TITLES[1])
    r.key(K.Key_Down)
    r.key(K.Key_Down)
    at = [x_.start_page for x_ in s.subsections]
    r.key(K.Key_Left, CTRL | SHIFT)
    now = [x_.start_page for x_ in section(r, TITLES[1]).subsections]
    assert now != at and now[:2] == at[:2] and steps(r) == 1
    r.key(K.Key_Z, CTRL)
    assert [x_.start_page for x_ in section(r, TITLES[1]).subsections] == at


def test_ctrl_1_leads_back_to_the_book_from_every_place(r):  # noqa: F811
    opened(r, TITLES[1])
    front = _front(r)["key"]
    for what, place in PLACES.items():
        act(r, what)
        assert panel(r) == place
        r.key(K.Key_1, CTRL)
        assert panel(r) == "" and _front(r)["key"] == front and r.has_keys(), what


def test_undo_and_redo_are_grey_when_there_is_nothing_to_do(r):  # noqa: F811
    def on():
        return r.drawn("workUndo").isEnabled(), r.drawn("workRedo").isEnabled()
    s = opened(r, TITLES[0])
    assert on() == (False, False)
    r.key(K.Key_L)
    assert not s.included and on() == (True, False)
    r.click(r.drawn("workUndo"))
    assert section(r, TITLES[0]).included and on() == (False, True)
    r.click(r.drawn("workRedo"))
    assert not section(r, TITLES[0]).included and on() == (True, False)


# ---------------------------------------------------------------- the lists

def test_part_a_and_part_b_are_headings_in_the_list_of_chapters(r):  # noqa: F811
    parts = ("Part A: Statistics for Economics", "Part B: Indian Economic Development")
    rows = r.b.property("work").property("rows")

    def said():
        return [(x_["group"], x_["title"]) for x_ in rows.rows if not x_["head"] and (x_["title"] in TITLES or x_["title"].startswith("Part ") or x_["title"] == "Other pages")]
    r.b._refresh_plan()
    assert [t for _, t in said()] == TITLES                    # a book without Parts: nothing more than before
    opened(r, TITLES[2])
    for s, p in zip(r.e.plan.sections, (parts[0], parts[0], parts[1])):
        s.part = p
    r.b._refresh_plan()
    QTest.qWait(80)
    assert said() == [("look", parts[0]), ("look", TITLES[0]), ("look", TITLES[1]), ("look", parts[1]), ("look", TITLES[2])]
    shown = [c.property("text") for c in walk(r.drawn("workList")) if c.isVisible() and str(c.property("text") or "").startswith("Part ")]
    assert shown == list(parts)
    opened(r, TITLES[0])                                       # looked at: it goes to Done, under its own heading there
    r.key(K.Key_Return)
    QTest.qWait(60)
    assert ("done", parts[0]) in said() and said().index(("done", TITLES[0])) == said().index(("done", parts[0])) + 1
    assert ("look", parts[0]) in said() and steps(r) == 0


def test_the_book_list_says_whole_words_and_has_its_headings(e):  # noqa: F811
    e.book = make_book(e.tmp / "12A_WB_TB_ABC_2025-26_3.pdf", TITLES, 6)
    first = e.add()
    others = e.b.add_paths([make_book(e.tmp / n_, TITLES, k) for n_, k in (("11A_WB_QB_PQR_2.pdf", 5), ("An atlas of many maps and long names for the whole year.pdf", 4))])
    assert wait_until(lambda: all(ready(e.b, o) and o.quality_done and not o.parts_running for o in (first, *others)), 40)
    for o in (first, others[0]):
        o.exported_to = str(e.tmp)
        o.changed()
    e.b._refresh_plan()
    QTest.qWait(80)
    for size in SIZES:
        e.win.resize(*size)
        e.click(e.drawn("workBook"))
        assert up(e, "workBooks")
        QTest.qWait(60)
        texts = [c for c in walk(e.get("workBookList")) if c.isVisible() and c.property("text")]
        says = [c for c in texts if str(c.property("text")).startswith("Changed since export")]
        assert len(says) == 2 and not any(c.property("truncated") for c in says), [c.property("text") for c in says]
        groups = list(dict.fromkeys(row["group"] for row in e.b._books.rows))
        heads = sorted((rect(c).top(), c.property("text")) for c in texts if c.property("text") in groups)
        assert len(groups) == 3 and [t for _, t in heads] == groups
        e.key(K.Key_Escape)
    e.win.resize(*SIZES[0])


def test_the_screens_say_the_words_of_the_app(r):  # noqa: F811
    for s in r.e.plan.sections:
        s.certainty = Certainty.CHECK
    r.b._refresh_plan()
    QTest.qWait(80)
    head = next(x_ for x_ in r.b.property("work").property("rows").rows if x_["head"] and x_["group"] == "need")
    assert (head["title"], head["count"]) == (WORDS["needs"], 3)
    act(r, "allPages")                                         # (since 31 Dec 2026 a view of Pages)
    QTest.qWait(40)
    assert r.drawn("workBad").property("text").startswith(WORDS["rescan"])


# ---------------------------------------------------------------- pages stay in sight

def in_sight(w, page):
    grid = w.drawn("workGrid")
    tile = next((c for c in walk(grid) if c.objectName() == f"workGridPage_{page}" and c.isVisible()), None)
    assert tile is not None, page
    top = tile.mapToItem(grid, QPointF(0, 0)).y()
    return top >= -1 and top + tile.height() <= grid.height() + 1


def test_show_in_all_pages_brings_the_page_into_sight_from_every_place(bad):  # noqa: F811
    r = bad  # noqa: F811
    r.win.resize(1100, 640)

    def arrived(page):
        assert wait_until(lambda: panel(r) == "pages", 5)
        QTest.qWait(120)
        assert list(r.b.pickedPages) == [page] and r.b.currentPage == page and in_sight(r, page), page
        r.key(K.Key_Escape)
        assert panel(r) == ""
    s = opened(r, TITLES[1])
    w = r.b.property("work")
    for key, what, page in ((_front(r)["key"], "all", s.start_page), (_front(r)["key"], "last", s.end_page),
                            (_front(r)["parts"][2]["key"], "all", s.subsections[2].start_page)):
        assert any(x_["id"] == what and x_["on"] for x_ in w.menu(key, 0, 0.0)), (key, what)
        w.menuDo(what)
        arrived(page)
    opened(r, TITLES[2])
    w.goPage(16)                                               # the page he looks at, from its own menu
    w.menu("page", 16, 0.0)
    w.menuDo("pg:grid")
    arrived(16)
    act(r, "badPages")                                         # a row of Bad pages
    assert panel(r) == "bad"
    r.key(K.Key_G)
    arrived(3)
    r.win.resize(*SIZES[0])


def test_the_page_he_works_on_stays_where_it_is_after_each_change(e):  # noqa: F811
    e.book = make_book(e.tmp / "long.pdf", TITLES, 30)
    e.b._inspect = lambda path, progress, cancel: QualityReport(path, 90, page_labels=[str(i + 1) for i in range(90)])
    e.add()
    e.key(K.Key_G)
    QTest.qWait(150)
    grid = e.drawn("workGrid")
    cols = grid.property("cols")
    page = 4 * cols + 3
    e.b.workPages.jump(page)
    QMetaObject.invokeMethod(e.drawn("workPagesPanel"), "show", Q_ARG("QVariant", page), Q_ARG("QVariant", True))
    QTest.qWait(150)
    at = grid.property("contentY")
    assert at > grid.property("originY") + 10 and in_sight(e, page) and e.b.currentPage == page
    for what, key, mod in (("turn", K.Key_R, NONE), ("leave out", K.Key_L, NONE), ("keep", K.Key_L, NONE), ("move", K.Key_Left, ALT),
                           ("undo", K.Key_Z, CTRL), ("redo", K.Key_Y, CTRL), ("a chapter here", K.Key_C, NONE)):
        e.key(key, mod)
        QTest.qWait(100)
        assert panel(e) == "pages", what
        assert abs(grid.property("contentY") - at) < 1, what   # it did not jump
        assert in_sight(e, page) and page in e.b.pickedPages, what


# ---------------------------------------------------------------- exporting

def test_open_questions_never_stop_the_export(x):  # noqa: F811
    for s in x.e.plan.sections:
        s.certainty = Certainty.CHECK
    x.b._refresh_plan()
    QTest.qWait(60)
    assert x.b.needsCount >= 3
    x.key(K.Key_E, CTRL)
    assert check(x).stage == "check" and check(x).main["on"] and len(check(x).lines) >= 1      # it says so, and lets him
    check_ready(x)
    x.key(K.Key_Return)
    assert wait_until(lambda: x.done, 30) and x.done[-1][1], x.said
    assert len(written(x)) >= 3 and [s.certainty for s in x.e.plan.sections] == [Certainty.CHECK] * 3      # (and answers nothing)


def test_typing_the_starts_ends_the_notice_that_the_chapters_do_not_add_up(n):  # noqa: F811
    read(n, "mismatch")
    n.key(K.Key_Return)
    QTest.qWait(80)
    table = n.b.chapterTable
    assert table.isOpen
    table.nudge(0, 1)                                          # chapter 2, not in this book, stays empty: his word
    assert table.use(), table.property("problem")
    n.gone()
    QTest.qWait(80)
    assert n.b.mismatchText == "" and not n.shows("workNotices")


# ---------------------------------------------------------------- Windows' file and folder windows

PICKERS = {"addBooks": "Add PDF books", "addFolder": "Add every PDF book in a folder", "joinParts": "Pick the PDF files to join",
           "joinSets": "A folder holding sets of files to join (_P1, _P2...)",
           "splitChapterFile": "A chapter file to split into parts (the file itself is not changed)",
           "chooseFolder": "Where should the PDFs be saved?", "saveList": "Save the list of bad pages",
           "chooseChapterFolder": "Where should the chapter folders go?", "chapterRoot": "Where should the chapter folders go?",
           "splitFolder": "A split book's folder (the one with its chapter files)"}


def test_each_picker_opens_from_the_new_screens_and_holds_the_screen(r):  # noqa: F811
    r.e.added_at = r.b._at_work()

    def one(open_it, title):
        open_it()
        QTest.qWait(60)
        open_now = [o for o in r.win.findChildren(QObject) if "Dialog" in o.metaObject().className() and o.metaObject().indexOfProperty("currentFolder") >= 0
                    and o.property("visible")]
        assert {o.property("title") for o in open_now} == {title}
        assert not r.b._screen_free(r.e), title
        for o in open_now:
            QMetaObject.invokeMethod(o, "close")
        assert wait_until(lambda: not any(o.property("visible") for o in open_now), 5)
        QTest.qWait(40)
        assert r.b._screen_free(r.e), title
    for what, title in PICKERS.items():
        one(lambda: act(r, what), title)
    one(lambda: r.b.workPages.pickFile.emit("replace", 3), "Pick the rescan")
    one(lambda: r.b.workPages.pickFile.emit("insert", 3), "Pick the rescanned page(s) to put in after page 3")


# ---------------------------------------------------------------- the menus, entry by entry

def test_no_entry_of_a_menu_is_missing_and_each_shows_its_key(bad):  # noqa: F811
    """The whole list once. An entry that goes, or loses its key, is seen here."""
    r = bad  # noqa: F811
    s = opened(r, TITLES[1])
    w, b = r.b.property("work"), r.b

    def said(lines):
        lines = lines.toVariant() if hasattr(lines, "toVariant") else lines
        return {x_["id"]: x_["keys"] for x_ in lines if x_["id"]}
    front = _front(r)
    back = {"undo": "Ctrl+Z", "redo": "Ctrl+Y"}
    assert said(w.menu(front["key"], 0, 0.0)) == {
        "open": "", "rename": "F2", "right": "Enter", "earlier": "", "later": "", "endearlier": "Ctrl+Shift+Left",
        "endlater": "Ctrl+Shift+Right", "before": "Del", "joinnext": "J", "inside": "C", "out": "L", "whole": "", "endhere": "",
        "all": "", "last": ""} | back
    assert said(w.menu(front["parts"][1]["key"], 0, 0.0)) == {
        "open": "", "rename": "F2", "right": "Enter", "endearlier": "Ctrl+Shift+Left", "endlater": "Ctrl+Shift+Right", "before": "Del",
        "out": "L", "outall": "", "every": "W", "only": "", "all": ""} | back
    page = {"here": "", "pg:start": "C", "pg:part": "P", "pg:right": "R", "pg:left": "Shift+R", "pg:over": "U", "pg:out": "L", "pg:straight": "",
            "pg:replace": "", "pg:insert": "", "pg:earlier": "Alt+Left", "pg:later": "Alt+Right", "pg:zoom": "Z", "pg:open": "Enter", "pg:grid": "G"}
    pages = {k: v for k, v in page.items() if k != "here"}
    back_pg, picks = {"pg:undo": "Ctrl+Z", "pg:redo": "Ctrl+Y"}, {"pg:all": "Ctrl+A", "pg:marked": ""}
    assert said(w.menu("page", s.start_page + 1, 0.3)) == page | {"large": ""} | back_pg
    assert said(b.workPages.menu(5, "pages")) == {k: v for k, v in pages.items() if k != "pg:grid"} | {"pg:large": ""} | picks | {"pg:one": ""} | back_pg
    assert said(b.workPages.menu(0, "pages")) == picks | back_pg                    # beside the pages
    assert said(b.workPages.menu(3, "bad")) == pages | back_pg
    act(r, "badPages")
    row = next(x_ for x_ in b.workPages.property("bad").rows if not x_["head"])
    got = said(b.workPages.rowMenu(row["key"]))
    assert pages.items() <= got.items() and "pg:do" in got, got
    act(r, "table")
    assert said(b.workTable.menu("")) == {
        "open": "", "rename": "F2", "right": "Enter", "earlier": "", "later": "", "before": "Del", "joinnext": "J", "inside": "C", "out": "L",
        "whole": "", "endhere": "", "zoom": "Z", "all": ""} | back
    act(r, "allParts")
    t = b.partsTableVm
    part = next((i, c) for i in range(len(t.rows)) for c in range(len(t.cols)) if t.rows[i]["cells"][c]["st"] == "ok")
    assert said(t.menu(*part)) == {"rename": "F2", "move": "M", "drop": "Del", "out": "L", "open": ""} | back
    assert said(t.menu(part[0], -1)) == {"tick": "", "side": "", "new": "P", "whole": "", "out": "L", "open": ""} | back
    assert said(t.menu(-1, part[1])) == {"rename": "F2", "saved": "L", "cut": "", "one": "", "align": "", "pages": "", "only": ""} | back
    act(r, "kindPages")
    assert said(b.workKinds.menu("")) == {"rename": "F2", "out": "L", "cut": "", "one": "", "align": "", "only": "", "other": "", "wholes": ""} | back
    act(r, "work")

    def bar(name):
        got = QMetaObject.invokeMethod(r.drawn("workBar"), "entries", Q_RETURN_ARG("QVariant"), Q_ARG("QVariant", name))
        return said(got)
    # (since 31 Dec 2026 the other jobs are on the start page: test_work_frame; "fixed" is a view of Pages)
    assert bar("more") == {
        "history": "Ctrl+4", "output": "", "openFolder": "", "dark": "Ctrl+Shift+L", "keys": "F1", "help": "", "oldScreens": "F12"}
    assert bar("books") == {
        "addBooks": "Ctrl+O", "addFolder": "Ctrl+Shift+O", "findAgain": "F5", "showFolder": "", "removeBook": "Ctrl+W", "exportAll": "",
        "lastExport": "", "removeExported": "", "throwAway": ""}
