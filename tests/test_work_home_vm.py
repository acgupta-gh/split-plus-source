"""app.workHome (stage 4 of the redesign, 28 Dec 2026): what the new screens show while no book with chapters is in
front. Every state is reached through a real Backend with its own temp folders; made-up PDFs; the chapter finder is
a stand-in that waits until the test lets it go, so "being read" and "waiting" can be looked at in peace."""
import os
import shutil
import threading
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QUrl  # noqa: E402

from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.library import identity  # noqa: E402
from splitplus.models import BookPlan, Section, Suggestion  # noqa: E402
from splitplus.ui.books import BookState  # noqa: E402
from splitplus.ui.workhome import plain_path, AT_MOST, FRONT, LEFT, HomeScreen  # noqa: E402
from tests.test_still_works_files import make_pdf  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp, wait_until  # noqa: E402,F401


class Finder:
    """The chapter finder of these tests: it stands at 40 % until `go` is set (a book named in `hold` only)."""

    def __init__(self):
        self.go, self.hold, self.broken = threading.Event(), set(), set()

    def __call__(self, path, profile=None, progress=None, cancel=None):
        name = os.path.basename(path)
        if name in self.broken:
            raise RuntimeError("its contents page is in an unknown writing")
        if name in self.hold:
            progress(0.4, "Reading the headings")
            while not self.go.wait(0.02):
                if cancel():
                    p = BookPlan(str(path), fingerprint(path), 12)
                    p.cancelled = True
                    return p
        return BookPlan(str(path), fingerprint(path), 12, sections=[
            Section(1 + 4 * i, 4 + 4 * i, title=t, number=str(i + 1)) for i, t in enumerate(("Sets", "Algebra", "Limits"))])


class Home:
    def __init__(self, b, finder):
        self.b, self.finder = b, finder
        self.h = getattr(b, "workHomeVm", None) or HomeScreen(b)
        self.said, self.asked, self.told, self.t = [], [], 0, 1000.0
        b.message.connect(self.said.append)
        self.h.ask.connect(self.asked.append)
        self.h.told.connect(self._count)
        self.h.now = lambda: self.t                  # the clock stands still unless a test moves it
        self.h._since = self.t - 10

    def _count(self):
        self.told += 1

    def later(self):
        self.t += 1

    def is_(self, state):
        assert wait_until(lambda: self.h.state == state, 30), (self.h.state, self.said)
        f = self.h.front
        assert set(f) == set(FRONT), "the screen reads every one of these names"
        return f

    def ids(self):
        return [x["id"] for x in self.h.front["buttons"]]

    def left(self):
        for r in self.h.left.rows:
            assert set(r) == set(LEFT)
        return [(r["title"], r["sub"]) for r in self.h.left.rows]


@pytest.fixture
def home(make_backend):  # noqa: F811
    made = []

    def start(**kw):
        finder = Finder()
        b = make_backend(analyzer=finder, part_finder=lambda path, p, *a, **k: p, inspector=lambda *a, **k: None, **kw)
        b.setOpenAfterExport(False)
        b.shown_files = []
        b.reveal_file = b.shown_files.append         # never an Explorer window
        made.append(Home(b, finder))
        return made[-1]
    yield start
    for x in made:
        x.finder.go.set()
        x.h.shutdown()


def ready(b, e):
    return wait_until(lambda: e.has_plan and not e.quality_running and not e.parts_running, 30)


# ------------------------------------------------------------------- the states

def test_with_no_book_it_asks_for_one(home):
    s = home()
    f = s.is_("empty")
    assert f["title"] == "Drop a book here" and s.ids() == ["add", "addFolder"] and s.left() == []
    s.h.enter()
    s.h.do("addFolder")
    s.h.do("history")
    assert s.asked == ["addBooks", "addFolder", "history"]
    assert s.h.escape() is False, "there is nothing to leave: Esc is not eaten"


def test_a_book_waits_is_read_and_becomes_ready(home, tmp_path):
    s = home()
    s.finder.hold = {"A.pdf"}
    a, c, d = s.b.add_paths([make_pdf(tmp_path / f"{n}.pdf", n) for n in ("A", "B", "C")])
    f = s.is_("finding")
    assert (f["name"], f["page"], f["pages"], f["canStop"], f["buttons"]) == ("A", 1, "12 pages", True, [])
    assert wait_until(lambda: c.plan.page_count and d.plan.page_count)
    assert s.left() == [("B", "Waiting"), ("C", "Waiting")]
    s.b.selectBook(1)
    f = s.is_("waiting")
    assert (f["title"], f["text"], f["canStop"]) == ("Waiting for its turn", "“A” is being read first.", True)
    assert wait_until(lambda: ("A", "Finding chapters 40%") in s.left()), "the other book's share is not followed"
    told = s.told
    s.b.progressChanged.emit()
    assert s.told == told, "a share that moves is no new screen"
    s.finder.go.set()
    assert ready(s.b, a) and ready(s.b, c) and ready(s.b, d)
    s.is_("")


def test_stop_and_find_again(home, tmp_path):
    s = home()
    s.finder.hold = {"A.pdf", "B.pdf"}
    s.b.add_paths([make_pdf(tmp_path / "A.pdf"), make_pdf(tmp_path / "B.pdf", "x")])
    s.is_("finding")
    s.h.do("stop")
    f = s.is_("stopped")
    assert f["title"] == "Stopped before the chapters were found" and f["text"] == s.b.bookMessage and s.ids() == ["again", "remove"]
    s.b.selectBook(1)
    s.is_("finding")
    s.later()
    assert s.h.escape() is True, "Esc stops the book being read"
    s.is_("stopped")
    s.later()
    s.finder.hold = set()
    s.h.enter()
    s.is_("")


def test_a_waiting_book_stops_at_once(home, tmp_path):
    s = home()
    s.finder.hold = {"A.pdf"}
    a, c = s.b.add_paths([make_pdf(tmp_path / "A.pdf"), make_pdf(tmp_path / "B.pdf", "x")])
    s.b.selectBook(1)
    s.is_("waiting")
    s.h.do("stop")
    assert c.state == BookState.CANCELLED and s.h.state == "stopped" and a.state != BookState.CANCELLED


def test_esc_for_the_book_he_left_does_not_stop_the_one_that_came(home, tmp_path):
    s = home()
    s.finder.hold = {"A.pdf"}
    _a, c = s.b.add_paths([make_pdf(tmp_path / "A.pdf"), make_pdf(tmp_path / "B.pdf", "x")])
    s.is_("finding")
    s.later()
    s.b.selectBook(1)                                    # (as when a book goes off the list and the next takes its place)
    s.is_("waiting")
    assert s.h.escape() is True and c.state == BookState.QUEUED and s.h.state == "waiting"
    s.later()
    assert s.h.escape() is True and c.state == BookState.CANCELLED


@pytest.mark.parametrize("kind", ["not a pdf", "password", "engine"])
def test_a_book_that_cannot_be_read_says_why(home, tmp_path, kind):
    s, path = home(), tmp_path / "Odd.pdf"
    if kind == "not a pdf":
        path.write_bytes(b"this is only text")
    elif kind == "password":
        with pymupdf.open() as d:
            d.new_page()
            d.save(str(path), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o")
    else:
        make_pdf(path)
        s.finder.broken = {"Odd.pdf"}
    (e,) = s.b.add_paths([path])
    f = s.is_("failed")
    assert f["title"] == "This book could not be split" and f["text"] == plain_path(e.error) and "Odd" in e.error and f["sign"] == "unread"
    assert s.ids() == ["again", "remove"]
    s.h.do("remove")
    assert s.h.state == "empty" and not s.b._entries and path.exists()


def _split_before(s, tmp_path, name="Book", files=("one.pdf",)):
    path = make_pdf(tmp_path / f"{name}.pdf", name)
    out = tmp_path / f"{name} out"
    out.mkdir()
    for f in files:
        (out / f).write_bytes(b"%PDF")
    rec = s.b.library().record_split(path, out, len(files))
    rec.date = f"2026-12-{len(s.b.library().records):02d}T10:00:00"        # (one day each: "newest" is known)
    s.b.historyVm.refresh()
    return path, out


def test_a_book_seen_before_is_held_and_nothing_is_done_with_it(home, tmp_path):
    s = home()
    path, out = _split_before(s, tmp_path)
    (e,) = s.b.add_paths([path])
    f = s.is_("held")
    assert f["text"] == s.b.bookDuplicate and f["note"] == "Nothing has been done with it yet." and f["sign"] == "check"
    assert s.ids() == ["anyway", "skip", "earlier"] and e.state == BookState.HELD and not e.plan.sections
    s.h.do("earlier")
    assert [os.path.normcase(x) for x in s.b.opened_folders] == [os.path.normcase(str(out))]
    s.later()
    s.h.enter()                                          # "Add anyway" is the filled button
    assert ready(s.b, e) and s.h.state == ""


def test_a_quick_second_press_of_skip_does_not_skip_the_next_book(home, tmp_path):
    s = home()
    s.b.library()
    paths = [_split_before(s, tmp_path, n)[0] for n in ("A", "B")]
    s.b.add_paths(paths)
    s.is_("held")
    assert wait_until(lambda: all(e.state == BookState.HELD for e in s.b._entries))
    s.h.do("skip")
    s.h.do("skip")
    assert [e.name for e in s.b._entries] == ["B"]
    s.later()
    s.h.do("skip")
    assert not s.b._entries


def test_enter_pressed_for_the_screen_before_does_nothing(home, tmp_path):
    s = home()
    path, _out = _split_before(s, tmp_path)
    (e,) = s.b.add_paths([path])                         # it comes up held by itself
    s.is_("held")
    assert s.h.justChanged()
    s.h.enter()
    assert e.state == BookState.HELD, "an Enter meant for the screen before added the copy"
    s.t += 0.34
    s.h.enter()
    assert e.state == BookState.HELD
    s.t += 0.02
    assert not s.h.justChanged()
    s.h.enter()
    assert e.state != BookState.HELD


def test_a_book_that_becomes_ready_is_told_as_a_change(home, tmp_path):
    """WorkView asks justChanged() before it takes an Enter as an answer to the first question."""
    s = home()
    s.finder.hold = {"A.pdf"}
    (e,) = s.b.add_paths([make_pdf(tmp_path / "A.pdf")])
    s.is_("finding")
    s.later()
    assert not s.h.justChanged()
    s.finder.go.set()
    s.is_("")
    assert s.h.justChanged()
    ready(s.b, e)
    s.later()
    s.b.selectSection(1)
    s.b.nudgeStart(1)
    assert not s.h.justChanged(), "his own edits do not make Enter dead"


def test_a_book_opened_again_from_last_time_cannot_be_stopped(home, tmp_path):
    s = home()
    s.finder.hold = {"A.pdf"}
    (e,) = s.b.add_paths([make_pdf(tmp_path / "A.pdf")])
    s.is_("finding")
    e.state, e.restoring = BookState.QUEUED, {"path": "x"}
    s.b._refresh_plan()
    f = s.is_("waiting")
    assert f["title"] == "Opening your books again" and f["canStop"] is False
    s.later()
    s.h.escape()
    s.h.do("stop")
    assert e.restoring and e.state == BookState.QUEUED
    e.restoring = None


def test_books_in_the_list_and_none_in_front(home, tmp_path):
    s = home()
    s.finder.hold = {"A.pdf"}
    s.b.add_paths([make_pdf(tmp_path / "A.pdf")])
    s.is_("finding")
    s.b.selectBook(-1)
    assert s.is_("none")["title"] == "Pick a book on the right, or add another." and s.ids() == ["add", "addFolder"]
    (row,) = s.h.left.rows
    s.h.open(row["key"])
    assert s.h.state == "finding"


# ------------------------------------------------------------------- "Open where you left off"

def test_left_off_holds_no_book_twice_and_the_ones_that_want_him_first(home, tmp_path):
    s = home()
    old = [_split_before(s, tmp_path, n) for n in ("P", "Q", "R", "S", "T", "U", "V")]
    s.b.library().record_split(old[6][0], old[6][1], 3)            # V was split twice
    s.b.historyVm.refresh()
    s.finder.hold = {"New.pdf"}
    a, v, new = s.b.add_paths([make_pdf(tmp_path / "A.pdf"), old[6][0], make_pdf(tmp_path / "New.pdf", "n")], chosen=True)
    assert ready(s.b, a) and ready(s.b, v)
    v.plan.suggestions = [Suggestion(5, "x", why="y")]
    a.exported_to, a.exported_edits = "somewhere", a.edits
    s.b.selectBook(2)
    s.b._refresh_plan()
    s.is_("finding")
    got = s.left()
    assert got[:2] == [("V", "1 question left"), ("A", "Exported")] and len(got) == AT_MOST
    names = [t for t, _ in got]
    assert len(set(names)) == len(names) and "New" not in names
    assert [t for t in names[2:]] == ["U", "T", "S", "R"], "the newest splits first, and none that is in the list"
    assert got[2][1].startswith("Exported on ") and got[2][1].endswith(", 1 file")
    assert [r["st"] for r in s.h.left.rows[:3]] == ["check", "seen", "seen"]


def test_a_split_book_opens_again_also_when_the_history_has_moved(home, tmp_path):
    s = home()
    (p, out), (_q, gone) = _split_before(s, tmp_path, "P"), _split_before(s, tmp_path, "Q")
    keys = {r["title"]: r["key"] for r in s.h.left.rows}
    _split_before(s, tmp_path, "Z")                                 # every place in the history moves down
    shutil.rmtree(gone)
    s.b.historyVm.refresh()
    rows = {r["title"]: r for r in s.h.left.rows}
    assert rows["P"]["key"] == keys["P"] and rows["P"]["there"] and not rows["Q"]["there"]
    s.h.openFolder(keys["Q"])
    assert s.b.opened_folders == [] and "no longer there" in s.said[-1]
    s.h.openFolder(keys["P"])
    assert [os.path.normcase(x) for x in s.b.opened_folders] == [os.path.normcase(str(out))]
    s.h.open(keys["P"])
    (e,) = s.b._entries
    assert e.name == "P" and ready(s.b, e) and s.h.state == "", "opened again, and not asked about"
    s.h.open("split:999")
    s.h.open("book:999")
    s.h.open("")
    assert len(s.b._entries) == 1


# ------------------------------------------------------------------- a folder

def _folder(tmp_path, *names):
    d = tmp_path / "Class 12"
    d.mkdir(exist_ok=True)
    for n in names:
        make_pdf(d / f"{n}.pdf", n)
    return d


def _scan(s, folder):
    s.b.scanFolder(QUrl.fromLocalFile(str(folder)))
    assert s.h.state == "folder"
    assert wait_until(lambda: s.b.folderScanVm.state != "scanning", 30)
    return s.h.front


def test_an_empty_folder_offers_another(home, tmp_path):
    s = home()
    f = _scan(s, _folder(tmp_path))
    assert f["title"] == "No PDF books in this folder" and s.ids() == ["folderCancel", "addFolder"]
    s.later()
    s.h.enter()
    assert s.asked == ["addFolder"]
    assert s.h.escape() and s.h.state == "empty"


def test_a_folder_is_chosen_from_and_added(home, tmp_path, monkeypatch):
    s = home()
    d = _folder(tmp_path, "One", "Two", "Three")
    shutil.copyfile(d / "One.pdf", d / "One again.pdf")            # a copy: shown, unticked
    make_pdf(d / "Far.pdf", "far")
    real = identity.file_attributes
    monkeypatch.setattr(identity, "file_attributes", lambda p, st=None: identity.FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | 0x400
                        if os.path.basename(str(p)) == "Far.pdf" else real(p, st))
    f = _scan(s, d)
    scan = s.b.folderScanVm
    assert f["title"] == f"5 books in {d}" and f["note"] == scan.summary and "1 not downloaded" in f["note"]
    assert scan.chosenCount == 3 and not next(r["checked"] for r in scan.model.rows if r["title"] == "Far")
    add = f["buttons"][-1]
    assert (add["text"], add["keys"], add["on"]) == ("Add 3 books", "Enter", True)
    s.h.do("folderNone")
    add = s.h.front["buttons"][-1]
    assert (add["text"], add["on"]) == ("Add books", False)
    s.later()
    s.h.enter()
    s.h.do("folderAdd")
    assert not s.b._entries and s.h.state == "folder", "nothing is ticked: nothing is added and the list stays"
    scan.toggle(next(r["index"] for r in scan.model.rows if r["title"] == "Two"))
    assert s.h.front["buttons"][-1]["text"] == "Add 1 book"
    s.h.enter()
    assert [e.name for e in s.b._entries] == ["Two"] and s.h.state != "folder" and scan.state == ""


def test_enter_held_from_the_picker_does_not_add_the_folder(home, tmp_path):
    s = home()
    _scan(s, _folder(tmp_path, "One"))
    s.h.enter()                                          # the list came up this moment
    assert not s.b._entries and s.h.state == "folder"


def test_a_look_stopped_half_way_leaves_nothing(home, tmp_path, monkeypatch):
    s, going = home(), threading.Event()

    def slow(folder, cancel=None, progress=None, **kw):
        while not cancel():
            going.set()
        return SimpleNamespace(cancelled=True)
    monkeypatch.setattr("splitplus.library.scan_folder", slow)
    s.b.scanFolder(QUrl.fromLocalFile(str(_folder(tmp_path, "One"))))
    f = s.is_("folder")
    assert f["title"] == "Looking through the folder" and s.ids() == ["folderStop"] and going.wait(10)
    s.later()
    assert s.h.escape() is True
    assert s.h.state == "empty" and not s.b._entries
    wait_until(lambda: False, 0.3)                       # what the look still has to say comes too late
    assert s.h.state == "empty" and not s.said


def test_the_folder_list_covers_a_book_and_gives_it_back(home, tmp_path):
    s = home()
    a, c = s.b.add_paths([make_pdf(tmp_path / "A.pdf"), make_pdf(tmp_path / "B.pdf", "x")])
    assert ready(s.b, a) and ready(s.b, c) and s.h.state == ""
    before = (s.b._book, a.edits)
    _scan(s, _folder(tmp_path, "One"))
    s.h.do("stop")                                       # Shift+F5 is for the folder, not for the book under it
    assert s.h.state == "" and (s.b._book, a.edits) == before and a.has_plan
    _scan(s, _folder(tmp_path, "One"))
    s.later()
    s.h.do("remove")
    s.h.do("again")
    s.h.do("skip")
    assert len(s.b._entries) == 2, "the buttons of the book that is covered do nothing"
    s.h.openBook(1)
    assert s.h.state == "" and s.b._entry() is c, "a book picked in the list is seen, not left under the folder"


# ------------------------------------------------------------------- a book's menu

def test_the_book_menu_acts_on_the_book_it_was_opened_on(home, tmp_path):
    s = home()
    a, c, d = s.b.add_paths([make_pdf(tmp_path / f"{n}.pdf", n) for n in ("A", "B", "C")])
    assert all(ready(s.b, e) for e in (a, c, d))
    lines = s.h.bookMenu(2)
    assert [(x["id"], x["on"]) for x in lines] == [("open", True), ("show", True), ("again", True), ("remove", True),
                                                   ("", False), ("exported", False)]
    s.b.removeBook(0)                                    # the list moves while the menu is open
    s.h.bookMenuDo("show")
    assert s.b.shown_files == [d.plan.pdf_path]
    s.h.bookMenuDo("remove")
    assert [e.name for e in s.b._entries] == ["B"]
    s.h.bookMenuDo("remove")                             # that book is gone: nobody else's turn
    assert [e.name for e in s.b._entries] == ["B"]
    assert s.h.bookMenu(5) == []
    s.h.bookMenuDo("remove")
    assert len(s.b._entries) == 1


def test_the_menu_asks_before_changes_are_lost_and_counts_the_exported(home, tmp_path):
    s = home()
    a, c = s.b.add_paths([make_pdf(tmp_path / "A.pdf"), make_pdf(tmp_path / "B.pdf", "x")])
    assert ready(s.b, a) and ready(s.b, c)
    asked = []
    s.b.removeAsked.connect(lambda uid, text: asked.append(("remove", uid)))
    s.b.reanalyseAsked.connect(lambda uid, text: asked.append(("again", uid)))
    s.b.selectSection(1)
    s.b.toggleIncluded()
    s.h.bookMenu(0)
    s.h.bookMenuDo("remove")
    s.h.bookMenuDo("again")
    assert asked == [("remove", a.uid), ("again", a.uid)] and len(s.b._entries) == 2 and a.unexported
    c.exported_to, c.exported_edits = "somewhere", c.edits
    assert s.h.bookMenu(0)[-1] == {"id": "exported", "text": "Take every exported book off the list (1)", "keys": "", "on": True}
    s.h.bookMenuDo("exported")
    assert s.b._entries == [a]


def test_edits_with_a_book_in_front_cost_next_to_nothing(home, tmp_path):
    """The object lives in the installed app too: with chapters in front it does no work and tells nobody."""
    s = home()
    (a,) = s.b.add_paths([make_pdf(tmp_path / "A.pdf")])
    assert ready(s.b, a) and s.h.state == ""
    told, called = s.told, []
    s.h._left_rows = lambda: called.append(1) or []
    for _ in range(20):
        s.b.stateChanged.emit()
        s.b._refresh_plan()
    assert s.told == told and not called
