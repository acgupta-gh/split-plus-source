"""All pages, Bad pages and Home in the new screens give exactly the book and the files today's screens give (28 Dec 2026).

One made-up book in two copies, one list of corrections to its pages. In one copy they are made through the slots
today's screens call; in the other by pressing keys in the new pieces themselves (WorkAllPages, WorkBad, WorkStraighten,
WorkOrder), shown off-screen over app.workPages. After each one the two books are compared (chapters, parts, page
fixes, moves, his rescans, questions, the open-book record), with Undo and Redo in between; at the end every page of
every exported file, print and picture. Then books and a folder are added both ways."""
import os
import shutil

import pymupdf
import pytest
from PySide6.QtCore import Property, QObject, Qt, QtMsgType, QUrl, qInstallMessageHandler
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
from PySide6.QtTest import QTest

from splitplus.library import Library
from splitplus.quality.book import RescanItem
from splitplus.ui.app import QML_DIR
from splitplus.ui.models import Backend, PageProvider
from splitplus.ui.workhome import HomeScreen
from splitplus.ui.workpages import PagesWork
from tests import test_ui_wiring
from tests.test_redo import _settled
from tests.test_still_works_files import make_pdf
from tests.test_ui_wiring import make_backend, own_appdata, qapp, wait_until  # noqa: F401
from tests.test_work_same_as_before import (PAGES, Desk, book, desk, differences, files, no_errors,  # noqa: F401
                                            remembered_files, the_checks)

K, NONE, SHIFT, CTRL, ALT = (Qt.Key, Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier,
                             Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.AltModifier)

# the rows of "Better to scan again", in the page checks' order (chapters of four pages: 3-6, 7-10 ... 35-38)
AGAIN = [RescanItem(30, "30", "Text cut off at the bottom", "scan", (30,)),
         RescanItem(23, "", "Chapter's first page is missing", "missing", (23,), before=23),
         RescanItem(20, "20", "Pages out of order", "order", (20, 21), (21, 20)),
         RescanItem(10, "10", "Page scanned twice", "copy", (9, 10))]
CUT, MISSING, ORDER, COPY = range(4)


def our_checks(path, progress=None, cancel=None):
    report = the_checks(path)
    report.rescan = list(AGAIN)
    return report


@pytest.fixture
def scans(tmp_path):
    """His rescans; the same files for both copies of the book."""
    def make(name, pages=1):
        path = tmp_path / f"{name}.pdf"
        with pymupdf.open() as doc:
            for n in range(pages):
                doc.new_page(width=420, height=595).insert_text((50, 90), f"{name}-{n + 1}", fontsize=20)
            doc.save(path)
        return QUrl.fromLocalFile(str(path))
    return {n: make(n, k) for n, k in (("better", 1), ("lost", 2), ("other", 1), ("extra", 1))}


# ------------------------------------------------------------------- the two routes

class Old(Desk):
    """Today's screens: the grid of All pages, its menu, the Rescan list, Fixed for you."""

    def pick(self, pages):
        for i, p in enumerate(pages):
            self.b.pickPage(p, False, i > 0)

    def turn(self, pages, degrees):
        self.pick(pages)
        self.b.turnPicked(degrees)

    def out(self, pages):
        self.pick(pages)
        self.b.leaveOutPicked(True)

    def keep(self, pages):
        self.pick(pages)
        self.b.leaveOutPicked(False)

    def straighten(self, page, degrees):
        self.b.straightenOpen(page)
        self.b.straightenPage(page, degrees)

    def no_tilt(self, page):
        self.straighten(page, 0.0)

    def move(self, page, by):
        self.pick([page])
        self.b.movePageBy(by)

    def order(self, row):
        self.b.rescanPutInOrder(row)

    def copy_out(self, row):
        self.b.rescanLeaveCopyOut(row)

    def row_file(self, row, url):
        self.b.rescanUseFile(row, url)

    def row_back(self, row):
        self.b.rescanTakeBack(row)

    def insert(self, page, url):
        self.pick([page])
        self.b.insertAfterCurrent(url)

    def replace(self, page, url):
        self.pick([page])
        self.b.replaceCurrentPage(url)

    def rescan_off(self, page):
        self.pick([page])
        self.b.takeRescanOff()

    def fix_back(self, page):
        self.b.undoFix(next(i for i, f in enumerate(self.e.plan.fixes) if f.page == page))

    def start(self, page):
        self.pick([page])
        self.b.chapterStart.toggle()

    not_start = start

    def _undo(self):
        self.b.undoEdit()

    def _redo(self):
        self.b.redoEdit()


# WorkView's part in it: which place is open, and what is not the place's own key.
SOURCE = """import QtQuick
import QtQuick.Window
Window { id: w; visible: true; color: Press.bg; width: 1014; height: 645
    property string told: ""
    readonly property var place: app.workPages.panel === "bad" ? bad : pages
    Item { anchors.fill: parent; focus: true
        Keys.onPressed: (e) => {
            const ctrl = !!(e.modifiers & Qt.ControlModifier), shift = !!(e.modifiers & Qt.ShiftModifier)
            e.accepted = true
            if (w.place.handle(e, ctrl, shift, !!(e.modifiers & Qt.AltModifier))) return
            if (ctrl && e.key === Qt.Key_Z) app.undoEdit()
            else if (ctrl && e.key === Qt.Key_Y) app.redoEdit()
            else if (![Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt].includes(e.key)) w.told += "not mine " + e.key + "; "
        }
        WorkAllPages { id: pages; anchors.fill: parent; visible: w.place === pages; onBack: w.told += "back; " }
        WorkBad { id: bad; anchors.fill: parent; visible: w.place === bad; onBack: w.told += "back; " }
        WorkStraighten { id: tilt; objectName: "tilt" }
        WorkOrder { id: order; objectName: "order" }
        Connections { target: app; function onStraightenAsked(page, start, note) { tilt.openFor(page, start, note) } }
        Connections { target: app.workPages; function onAskOrder(row) { order.openFor(row) } }
    }
}"""


class New(Desk):
    """The new pieces, by keys pressed in a window nobody sees. Windows' own file picker is the one stand-in."""

    def __init__(self, b, e, folder):
        super().__init__(b, e, folder)
        self.vm, self.url = b.workPagesVm, None
        b.preview = b.workVm.shown = True                         # the working screen lies under it, as in the app
        self.vm.pickFile.connect(self._picked)
        self.engine = QQmlApplicationEngine()
        self.engine.addImageProvider("pages", PageProvider(b))
        self.engine.rootContext().setContextProperty("app", b)
        self.vm.show("pages")
        c = self.part = QQmlComponent(self.engine)                # (kept: the window goes with it)
        c.setData(SOURCE.encode(), QUrl.fromLocalFile(str(QML_DIR / "try.qml")))
        self.win = c.create()
        assert self.win is not None, c.errorString()
        QTest.qWait(50)

    def close(self):
        self.win.close()
        self.win.deleteLater()
        QTest.qWait(50)
        self.engine.deleteLater()
        QTest.qWait(50)

    def _picked(self, what, arg):
        url, self.url = self.url, None
        assert url is not None, "a file was asked for that nothing here needs"
        self.vm.filePicked(what, arg, url)

    def key(self, key, mods=NONE):
        QTest.keyClick(self.win, key, mods)
        QTest.qWait(2)

    def box(self, name):
        return next(x for x in self.win.findChildren(QObject) if x.objectName() == name)

    def open_(self, name):
        return bool(self.box(name).property("visible"))

    def go(self, page, mods=NONE):
        """In All pages to this page by the arrows, as he goes."""
        if self.vm.panel != "pages":
            self.vm.show("pages")
        at = self.vm.front["page"]
        for _ in range(abs(page - at)):
            self.key(K.Key_Right if page > at else K.Key_Left, mods)
        assert self.vm.front["page"] == page

    def pick(self, pages):
        """A run: the first, then Shift and the arrows to the last."""
        assert pages == list(range(pages[0], pages[-1] + 1))
        self.key(K.Key_Home)
        self.go(pages[0])
        self.go(pages[-1], SHIFT)
        assert self.b._picked_pages() == pages

    def row(self, key):
        """In Bad pages to this row, by the arrows."""
        if self.vm.panel != "bad":
            self.vm.show("bad")
        self.key(K.Key_Home)
        for _ in range(40):
            if self.vm.at == key:
                QTest.qWait(420)              # (WorkBad takes a second press on one row within 0.4 s for a slip)
                return
            self.key(K.Key_Down)
        raise AssertionError((key, [r["key"] for r in self.vm.bad.rows]))

    def turn(self, pages, degrees):
        self.pick(pages)
        self.key(*{90: (K.Key_R, NONE), 270: (K.Key_R, SHIFT), 180: (K.Key_U, NONE)}[degrees])

    def out(self, pages):
        self.pick(pages)
        assert self.vm.outText == "Leave out"
        self.key(K.Key_L)

    def keep(self, pages):
        self.pick(pages)
        assert self.vm.outText.startswith("Keep")
        self.key(K.Key_L)

    def straighten(self, page, degrees):
        self.go(page)
        self.vm.menu(page, "pages")
        self.vm.menuDo("pg:straight")
        QTest.qWait(20)                                           # (the box opens once the menu's own call is over)
        assert self.open_("tilt")
        for _ in range(round(abs(degrees) * 10)):
            self.key(K.Key_Left if degrees > 0 else K.Key_Right)
        QTest.qWait(320)                                          # (the press that opened it is no answer)
        self.key(K.Key_Return)
        assert not self.open_("tilt")

    def no_tilt(self, page):
        self.go(page)
        self.vm.straighten()
        QTest.qWait(20)
        assert self.open_("tilt")
        self.box("workTiltNone").clicked.emit()
        assert not self.open_("tilt")

    def move(self, page, by):
        self.go(page)
        self.key(K.Key_Right if by > 0 else K.Key_Left, ALT)

    def order(self, row):
        self.row(f"again:{row}")
        self.key(K.Key_Return)
        assert wait_until(lambda: self.open_("order"), 5)
        assert self.undo_steps() == self.before, "nothing is moved before he says so"
        QTest.qWait(320)
        self.key(K.Key_Return)

    def copy_out(self, row):
        self.row(f"again:{row}")
        self.key(K.Key_Return)

    def row_file(self, row, url):
        self.row(f"again:{row}")
        self.url = url
        self.key(K.Key_Return)

    def row_back(self, row):
        self.row(f"again:{row}")
        self.key(K.Key_Delete)

    def insert(self, page, url, what="pg:insert"):
        self.go(page)
        self.url = url
        assert any(m["id"] == what and m["on"] for m in self.vm.menu(page, "pages"))
        self.vm.menuDo(what)

    def replace(self, page, url):
        self.insert(page, url, "pg:replace")

    def rescan_off(self, page):
        self.insert(page, None, "pg:off")

    def fix_back(self, page):
        self.row(next(r["key"] for r in self.vm.bad.rows if r["key"].startswith(f"fix:{page}:")) if self.vm.panel == "bad"
                 else f"fix:{page}:rotate:0")
        self.key(K.Key_Delete)

    def start(self, page):
        self.go(page)
        self.key(K.Key_C)

    not_start = start

    def do(self, what, *args):
        self.before = self.undo_steps()
        return super().do(what, *args)

    def _undo(self):
        self.key(K.Key_Z, CTRL)

    def _redo(self):
        self.key(K.Key_Y, CTRL)


@pytest.fixture
def both(monkeypatch, desk, no_errors):  # noqa: F811
    """The same book open in today's screens and in the new ones."""
    if not hasattr(Backend, "workPages"):                         # (until models.py has it: WIRING4.md)
        class WithPages(Backend):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                self.workPagesVm = PagesWork(self)
            workPages = Property(QObject, lambda s: s.workPagesVm, constant=True)
        monkeypatch.setattr(test_ui_wiring, "Backend", WithPages)
    problems = []
    before = qInstallMessageHandler(lambda kind, _c, text: problems.append(text)
                                    if kind not in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg) else None)
    old, new = desk(Old, "old", checks=our_checks), desk(New, "new", checks=our_checks)
    yield old, new
    left = new.win.property("told")
    new.close()
    qInstallMessageHandler(before)
    assert problems == []
    assert left == "", "a key none of the pieces knew, or one that closed the place"


def session(scans):  # noqa: F811
    """What he does to the pages of a book. The fourteen of the plan (4.), some of them more than once."""
    # (the turned pages hold no part: these made-up parts have no printed heading, so a second look at a turned page,
    # today's own rule, would find them gone and Undo could not bring them back)
    return [("turn", ([31, 32, 33], 90)),                         # 1 three pages at once
            ("turn", ([12], 270)),                                # ... and one there is a question about
            ("out", ([28, 29],)), ("keep", ([28],)),              # 2, 3
            ("straighten", (16, 2.0)), ("straighten", (17, -1.1)),        # 4
            ("no_tilt", (16,)),                                   # 5
            ("move", (12, 1)), ("move", (33, -1)),                # 6
            ("order", (ORDER,)),                                  # 7
            ("copy_out", (COPY,)),                                # 8
            ("insert", (13, scans["extra"])),                     # 9
            ("replace", (14, scans["other"])),                    # 10
            ("row_file", (CUT, scans["better"])), ("row_file", (MISSING, scans["lost"])),
            ("rescan_off", (14,)),                                # 11
            ("row_back", (MISSING,)), ("row_file", (MISSING, scans["lost"])),
            ("fix_back", (34,)),                                  # 12 Split+'s own turn
            ("start", (37,)), ("start", (5,)),                    # 13
            ("not_start", (11,)),                                 # 14
            ("turn", ([36], 180))]


# ------------------------------------------------------------------- the comparison

def test_the_same_page_corrections_give_the_same_book_and_the_same_files(both, scans, no_errors):
    old, new = both
    first = book(old)
    assert differences(first, book(new)) == []
    for what, args in session(scans):
        was = book(old)
        old.do(what, *args)
        new.do(what, *args)
        at = (what, args, old.b.said[-2:], new.b.said[-2:])
        assert no_errors == [], at
        assert book(old) != was, ("changed nothing", at)
        assert differences(book(old), book(new)) == [], at
        assert (old.did[-1], new.did[-1]) == (1, 1), at
        for d in both:
            d.undo(1)
        assert differences(was["book"], book(new)["book"]) == [], ("Undo", at)
        assert differences(book(old), book(new)) == [], ("Undo", at)
        for d in both:
            d.redo(1)
        assert differences(book(old), book(new)) == [], ("Redo", at)
    ed = new.e.plan.page_edits                                    # (each kind of change is really in the book)
    assert ed.orders and set(ed.tilt) == {17} and set(ed.replaced) == {30} and set(ed.inserted) == {13} and set(ed.before) == {23}
    last = book(new)

    one, two = remembered_files(old), remembered_files(new)
    assert differences(one, two) == []
    print_ = [w for f in two["chapters"].values() for p in f["pages"] for w in p["print"]]
    assert {"better-1", "lost-1", "lost-2", "extra-1"} <= set(print_) and "other-1" not in print_
    assert "Book-10-0" not in print_ and "Book-29-0" not in print_ and "Book-28-0" in print_, "left out, and kept"

    for d in both:                                                # Undo all = the start; Redo all = the end
        d.undo(sum(d.did))
        assert d.b.undoText == ""
        assert differences(first["book"], book(d)["book"]) == []
        d.redo(sum(d.did))
        assert d.b.redoText == ""
        assert differences(last["book"], book(d)["book"]) == []


def test_a_planted_difference_is_seen_in_the_book_and_in_the_files(both, scans):
    """The measuring stick: one page turned the other way, a tilt a tenth off, one page not moved."""
    old, new = both
    plants = [(("turn", ([36], 90)), ("turn", ([36], 270)), "fixes"),
              (("straighten", (17, 3.0)), ("straighten", (17, 2.9)), "tilt"),
              (("move", (8, 1)), ("move", (8, -1)), "orders"),
              (("insert", (13, scans["extra"])), ("insert", (13, scans["other"])), "inserted")]
    for one, two, where in plants:
        old.do(one[0], *one[1])
        new.do(two[0], *two[1])
        got = differences(book(old), book(new))
        assert any(where in x for x in got), (one, got)
        got = differences(files(old, False), files(new, False))
        assert got and all("/pages" in x or "/bookmarks" in x for x in got), (one, got)
        assert any("/print" in x or "/picture" in x for x in got), (one, got)
        for d in both:
            d.undo(1)
        assert differences(book(old), book(new)) == []


# ------------------------------------------------------------------- books and a folder, added both ways

def test_books_and_a_folder_added_from_home_are_the_same_list_in_the_same_order(make_backend, tmp_path):  # noqa: F811
    """Three files and a folder. In it: a book already in the list, a new one, one in a folder of its own, a note."""
    lists = []
    for way in ("old", "new"):
        folder = tmp_path / way / "in"
        shelf = folder / "Shelf"
        (shelf / "More").mkdir(parents=True)
        for n, name in enumerate(("Maths", "Accounts", "Physics", "Biology", "Chemistry")):
            make_pdf(tmp_path / f"{name}.pdf", name, 8 + n)
            shutil.copy2(tmp_path / f"{name}.pdf", {"Biology": shelf, "Chemistry": shelf / "More"}.get(name, folder))
        shutil.copy2(folder / "Maths.pdf", shelf / "Maths again.pdf")
        (shelf / "note.txt").write_text("not a book")
        b = make_backend(settings_path=tmp_path / way / "settings.json", library=Library.open(tmp_path / way / "library.json"),
                         part_finder=lambda path, p, *a, **k: p, inspector=lambda *a, **k: None)
        three = [QUrl.fromLocalFile(str(folder / f"{n}.pdf")) for n in ("Physics", "Accounts", "Maths")]
        shelf = QUrl.fromLocalFile(str(shelf))
        scan = b.folderScanVm

        def quiet():
            return b._entries and all(e.has_plan for e in b._entries)
        if way == "old":
            b.addUrls(three)
            assert wait_until(quiet, 60)
            b.scanFolder(shelf)
            assert wait_until(lambda: scan.state != "scanning", 30)
            ticked = [(r["name"], r["checked"], r["note"]) for r in scan.model.rows]
            scan.addChosen()
        else:
            h = getattr(b, "workHomeVm", None) or HomeScreen(b)
            # what WorkView does with the two questions: Windows' picker, then today's slot
            h.ask.connect(lambda what: {"addBooks": lambda: b.addUrls(three), "addFolder": lambda: b.scanFolder(shelf)}[what]())
            assert h.state == "empty"
            QTest.qWait(400)                                      # (Enter is dead for a moment after a change of the screen)
            h.enter()
            assert wait_until(quiet, 60)
            h.do("addFolder")
            assert wait_until(lambda: scan.state != "scanning", 30) and h.state == "folder"
            ticked = [(r["name"], r["checked"], r["note"]) for r in scan.model.rows]
            QTest.qWait(400)
            h.enter()
            assert scan.state == "", "the folder's list has gone"
            h.shutdown()
        assert len(b._entries) > 3
        assert wait_until(quiet, 60)
        lists.append({"ticked": ticked, "front": b._entry().name if b._entry() else "", "books": [
            (e.name, os.path.relpath(e.plan.pdf_path, folder), str(e.state), e.plan.page_count, [s.title for s in e.plan.sections])
            for e in b._entries]})
    assert lists[0] == lists[1]
    assert [x[0] for x in lists[0]["books"]][:3] == ["Physics", "Accounts", "Maths"]
    assert {"Biology", "Chemistry"} <= {x[0] for x in lists[0]["books"]}
