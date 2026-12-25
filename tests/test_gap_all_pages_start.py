"""All pages: "A chapter starts here" / "Not a chapter start" for the page picked (25 Dec 2026).
Off-screen; nothing on the screen."""
import os
import time
from dataclasses import asdict

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QMetaObject, QObject, QPointF, Qt, QtMsgType, QUrl, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import BookMode, Section, SectionKind, SubKind, SubSection, Suggestion  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from splitplus.ui.chapterstart import heading_on  # noqa: E402
from tests.test_ui_wiring import (_export, _sure_book, make_backend, make_book, own_appdata, qapp,  # noqa: E402,F401
                                  wait_until)

NAMES = ["Sets", "Algebra", "Geometry"]


def _settled(e):
    assert wait_until(lambda: not e.parts_running and not e.turns_checking and not e.quality_running)


def _wait(ms):
    """Never QTest.qWait here: it keeps Python's lock while page pictures load, and can stand still for good."""
    end = time.monotonic() + ms / 1000
    wait_until(lambda: time.monotonic() >= end, ms / 1000 + 1)


def _secs(e):
    return [asdict(s) for s in e.plan.sections]


def _starts(b):
    return {r["page"]: r["start"] for r in b.allPages.rows if r["start"]}


def _files(tmp_path):
    return sorted(f for f in (tmp_path / "book").rglob("*.pdf") if "ndex" not in f.name)


@pytest.fixture
def book(make_backend, tmp_path):  # noqa: F811
    """Three chapters of four pages; Split+ missed the second (one chapter "Sets", pages 1 to 8)."""
    b = make_backend()
    e = _sure_book(b, tmp_path / "book.pdf", NAMES)
    _settled(e)
    first, second = e.plan.sections[:2]
    first.end_page = second.end_page
    del e.plan.sections[1]
    for s in e.plan.sections:
        s.subsections = []
    b._refresh_plan()
    b.said = []
    b.message.connect(b.said.append)
    return b, e


def _pick(b, page):
    b.pickPage(page, False, False)
    return b.chapterStart


def test_a_start_is_made_named_marked_and_is_one_undo_step(book):
    b, e = book
    e.plan.sections[0].title = "My sets"
    e.plan.sections[0].subsections = [SubSection(1, 0.0, SubKind.THEORY, "Theory", by_hand=True),
                                      SubSection(3, 0.0, SubKind.OBJECTIVE, "MCQs", by_hand=True),
                                      SubSection(6, 0.0, SubKind.EXERCISES, "Sums", by_hand=True)]
    b._refresh_plan()
    before, vm = _secs(e), _pick(b, 5)
    assert vm.text == "A chapter starts here" and vm.can
    assert _starts(b) == {1: "My sets", 9: "Geometry"}
    vm.toggle()
    after = _secs(e)
    assert [(s.title, s.number, s.start_page, s.end_page) for s in e.plan.sections] == [
        ("My sets", e.plan.sections[0].number, 1, 4), ("Algebra", "2", 5, 8),
        ("Geometry", e.plan.sections[2].number, 9, 12)]
    assert [x.title for x in e.plan.sections[0].subsections] == ["Theory", "MCQs"]
    assert [x.title for x in e.plan.sections[1].subsections] == ["Sums"]
    assert _starts(b) == {1: "My sets", 5: "Algebra", 9: "Geometry"}        # at once
    assert list(b.pickedPages) == [5] and b.currentPage == 5 and b.selectedSection == 1
    assert vm.text == "Not a chapter start" and "“Algebra”" in b.said[-1]
    assert len(b._undo[e.uid]) == 1
    b.undoEdit()
    assert _secs(e) == before and vm.text == "A chapter starts here" and list(b.pickedPages) == [5]
    b.redoEdit()
    assert _secs(e) == after and _starts(b)[5] == "Algebra"


def test_not_a_start_joins_with_the_one_before(book):
    b, e = book
    before = _secs(e)
    vm = _pick(b, 9)
    assert vm.text == "Not a chapter start" and vm.can
    vm.toggle()
    assert [(s.title, s.start_page, s.end_page) for s in e.plan.sections] == [("Sets", 1, 12)]
    assert _starts(b) == {1: "Sets"} and list(b.pickedPages) == [9] and len(b._undo[e.uid]) == 1
    b.undoEdit()
    assert _secs(e) == before


def test_files_and_their_pages_after_a_real_export(book, tmp_path):
    b, e = book
    _pick(b, 5).toggle()                                 # the missed chapter
    _pick(b, 9).toggle()                                 # ... and one that is none
    _settled(e)
    b.setSubsectionFiles(False)
    _export(b)
    got = []
    for f in _files(tmp_path):
        with pymupdf.open(f) as doc:
            got.append((doc.page_count, [int(p.get_text().split()[-1]) for p in doc]))
            assert ("Algebra" in f.name) == (doc.page_count == 8), f.name
    assert sorted(got) == [(4, [1, 2, 3, 4]), (8, [5, 6, 7, 8, 9, 10, 11, 12])]


def test_a_possible_start_on_the_page_is_taken(book):
    b, e = book
    e.plan.suggestions = [Suggestion(7, "Other"), Suggestion(5, "Algebra, from the contents page")]
    b._refresh_plan()
    _pick(b, 5).toggle()
    assert e.plan.sections[1].title == "Algebra, from the contents page"
    assert [g.page for g in e.plan.suggestions] == [7] and e.suggestions_taken == [5]
    assert len(b._undo[e.uid]) == 1
    b.undoEdit()
    assert [g.page for g in e.plan.suggestions] == [7, 5] and e.suggestions_taken == []


def test_what_cannot_be_done_is_off_or_says_why(book):
    b, e = book
    before = _secs(e)

    def refused(page, words):
        n = len(b.said)
        _pick(b, page).toggle()
        assert _secs(e) == before and len(b.said) == n + 1 and words in b.said[-1], b.said[n:]
    vm = _pick(b, 1)                                     # the book's first file
    assert not vm.can
    refused(1, "nothing before it")
    b.pickPage(5, False, False)
    b.pickPage(7, True, False)
    assert not vm.can
    vm.toggle()
    assert _secs(e) == before and "one page" in b.said[-1]
    b.pickPage(5, False, False)
    b.leaveOutPicked(True)
    refused(5, "left out")
    b.undoEdit()
    b.pickPage(6, False, False)
    b.movePageBy(-1)                                     # the file holds 6, 5 now
    refused(5, "another order")
    refused(6, "another order")
    b.undoEdit()
    b._export_uid = e.uid
    refused(5, "being exported")
    b._export_uid = 0
    e.whole_file = True
    b._refresh_plan()
    assert not _pick(b, 5).can
    refused(5, "chapter file")
    e.whole_file = False
    b._refresh_plan()
    _pick(b, 5).toggle()
    assert len(e.plan.sections) == 3


def test_every_page_of_a_moved_run_is_refused_but_the_page_after_it_is_not(book):
    b, e = book
    before = _secs(e)
    for run in ((6, 7, 5), (7, 6, 5), (6, 5, 7)):        # ... also where the middle or last page kept its place
        e.plan.page_edits.orders = [run]
        for page in (5, 6, 7):                           # first, middle, last
            n = len(b.said)
            _pick(b, page).toggle()
            assert _secs(e) == before and len(b.said) == n + 1 and "another order" in b.said[-1], (run, page)
    _pick(b, 8).toggle()
    assert [s.start_page for s in e.plan.sections] == [1, 8, 9]


def test_a_moved_run_elsewhere_does_not_stop_it(book):
    b, e = book
    b.pickPage(8, False, False)
    b.movePageBy(-1)                                     # 8, 7
    _pick(b, 5).toggle()
    assert [s.start_page for s in e.plan.sections] == [1, 5, 9]


def test_a_start_part_way_down_a_page_says_so_and_can_go(book):
    b, e = book
    e.plan.sections[0].end_page, e.plan.sections[0].end_y = 9, 0.4
    e.plan.sections[1].start_y = 0.4
    b._refresh_plan()
    assert next(r for r in b.allPages.rows if r["page"] == 9)["startMid"]
    vm = _pick(b, 9)
    assert vm.text == "Not a chapter start (it is part-way down)" and vm.can
    vm.toggle()
    assert [(s.start_page, s.end_page, s.end_y) for s in e.plan.sections] == [(1, 12, 1.0)]
    assert not any(r["startMid"] for r in b.allPages.rows)


def test_two_starts_on_one_page_are_not_guessed_between(book):
    b, e = book
    a, c = e.plan.sections
    a.end_page, a.end_y = 9, 0.2
    c.start_page, c.start_y = 9, 0.6
    e.plan.sections.insert(1, Section(9, 9, SectionKind.CHAPTER, "Short one", start_y=0.2, end_y=0.6))
    b._refresh_plan()
    _pick(b, 9).toggle()
    assert len(e.plan.sections) == 3 and "Short one" in b.said[-1] and "Geometry" in b.said[-1]


def test_front_pages_a_whole_chapter_and_one_left_out(book):
    b, e = book
    e.plan.sections[0].kind = SectionKind.FRONT_MATTER
    b._refresh_plan()
    _pick(b, 5).toggle()                                 # a chapter missed inside the front pages
    s = e.plan.sections[1]
    assert (s.kind, s.title, s.included) == (SectionKind.CHAPTER, "Algebra", True)
    _settled(e)
    s.keep_whole, s.included = True, False
    b._refresh_plan()
    _pick(b, 7).toggle()
    n = e.plan.sections[2]
    assert (n.start_page, n.keep_whole, n.included) == (7, True, False)
    assert "kept whole" in b.said[-1] and "left out of the export" in b.said[-1]


def test_papers_keep_their_pairs_and_their_word(book):
    b, e = book
    e.plan.mode = BookMode.SAMPLE_PAPERS
    a, c = e.plan.sections
    a.kind, c.kind, a.paired_with, c.paired_with = SectionKind.SAMPLE_PAPER, SectionKind.MARKING_SCHEME, 1, 0
    b._refresh_plan()
    before, sel = _secs(e), b.selectedSection
    for page, text in ((5, "A paper starts here"), (9, "Not a paper start")):
        vm = _pick(b, page)
        assert vm.text == text
        vm.toggle()
        assert "stay in pairs" in b.said[-1] and _secs(e) == before and b.selectedSection == sel
    e.plan.suggestions = [Suggestion(5, "Paper 2", "sample_paper")]
    b._refresh_plan()
    _pick(b, 5).toggle()
    assert _secs(e) == before and len(e.plan.suggestions) == 1


def test_a_rescanned_page_can_start_a_chapter_and_a_page_put_before_it_opens_it(book, tmp_path):
    b, e = book
    url = QUrl.fromLocalFile(str(make_book(tmp_path / "rescan.pdf", ["One page"], per=1, toc=False)))
    b.pickPage(5, False, False)
    b.replaceCurrentPage(url)
    b.pickPage(4, False, False)
    b.insertAfterCurrent(url)
    _settled(e)
    _pick(b, 5).toggle()
    assert "Give it its name" in b.said[-1]
    assert e.plan.sections[1].title == "Sets (part 2)"   # the book's own page is not what the file holds
    b.setSubsectionFiles(False)
    _export(b)
    counts = []
    for f in _files(tmp_path):
        with pymupdf.open(f) as doc:
            counts.append((doc.page_count, "One page" in doc[0].get_text(), "One page" in doc[-1].get_text()))
    assert sorted(counts) == [(4, False, False), (4, True, False), (5, False, True)]


def test_the_name_is_read_from_the_page_or_left_alone(tmp_path):
    path = str(tmp_path / "h.pdf")
    doc = pymupdf.open()

    def page(*lines, rot=0):
        pg = doc.new_page(width=420, height=595)
        for y, size, text in lines:
            pg.insert_text((50, y), text, fontsize=size)
        for k in range(15):
            pg.insert_text((50, 240 + 20 * k), f"plain words of the body on line {k}", fontsize=10)
    page((30, 14, "My Big Book"))
    page((30, 14, "My Big Book"), (90, 20, "Chapter 7: Forces and"), (120, 20, "Pressure"))
    page((30, 14, "My Big Book"))
    page((90, 20, "Sample Paper 3"))
    page((90, 20, "Chi Square Test"))
    page((500, 20, "Low Down Heading"))
    doc.save(path)
    doc.close()
    assert heading_on(path, 2) == ("Forces and Pressure", "7")
    assert heading_on(path, 3) == ("", "")               # a running header is no name
    assert heading_on(path, 4, paper=True) == ("Sample Paper 3", "")
    assert heading_on(path, 5) == ("Chi Square Test", "")
    assert heading_on(path, 6) == ("", "")
    assert heading_on(str(tmp_path / "none.pdf"), 1) == ("", "") and heading_on(path, 99) == ("", "")


def test_the_name_when_small_headers_repeat_it_and_when_it_begins_with_a_number(tmp_path):
    path = str(tmp_path / "h.pdf")
    doc = pymupdf.open()

    def page(*lines):
        pg = doc.new_page(width=420, height=595)
        for y, size, text in lines:
            pg.insert_text((50, y), text, fontsize=size)
        for k in range(15):
            pg.insert_text((50, 240 + 20 * k), f"plain words of the body on line {k}", fontsize=10)
    want = {}

    def opener(name, number, *lines):
        page(*[(60 + 34 * i, 22, t) for i, t in enumerate(lines)])
        want[doc.page_count] = (name, number)
    page((40, 9, "Money and Banking"))
    page((80, 16, "Chapter 7"), (120, 24, "National Income"))
    want[2] = ("National Income", "7")
    page((40, 9, "National Income"))
    page((80, 16, "Chapter 8"), (120, 24, "Inflation"))
    want[4] = ("Inflation", "8")
    page((40, 9, "Chapter 8"))
    page((40, 16, "Chapter 9"), (120, 24, "Trade"))      # two one-page chapters side by side
    want[6] = ("Trade", "9")
    page((40, 16, "Chapter 10"), (120, 24, "Growth"))
    want[7] = ("Growth", "10")
    page()
    opener("3-D Geometry", "", "3-D Geometry")
    opener("10 Marks Questions", "", "10 Marks Questions")
    opener("GST", "1", "Chapter 1", "GST")
    opener("5 S Principles", "", "5 S Principles")
    opener("Money and Banking", "2", "Chapter 2", "M o n e y  a n d  B a n k i n g")
    opener("Depreciation", "", "2. Depreciation")
    opener("Motion in a Line", "", "4 - Motion in a Line")
    opener("Principles of Management", "12", "Chapter 12", "12 Principles of Management")
    opener("2D Shapes", "", "Unit 5: 2D Shapes")
    doc.save(path)
    doc.close()
    got = {p: heading_on(path, p) for p in want}
    assert got == want


def test_a_number_already_in_the_book_is_not_given_twice(book):
    b, e = book
    e.plan.sections[1].number = "2"
    _pick(b, 5).toggle()
    assert (e.plan.sections[1].title, e.plan.sections[1].number) == ("Algebra", "")


def test_key_button_and_menu_in_the_window(qapp, make_backend, tmp_path):  # noqa: F811
    problems = []
    qInstallMessageHandler(lambda mode, ctx, msg: problems.append(msg)
                           if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg) else None)
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        win.resize(1000, 600)
        e = _sure_book(b, tmp_path / "book.pdf", NAMES)      # 12 pages: checked without helper processes
        _settled(e)
        n = len(e.plan.sections)
        ctrl = Qt.KeyboardModifier.ControlModifier
        b.selectPage(11)
        QTest.keyClick(win, Qt.Key.Key_N, ctrl)          # another screen: the key does nothing there
        assert len(e.plan.sections) == n
        b.showInAllPages(11)
        _wait(200)
        grid, button = win.findChild(QObject, "pageGrid"), win.findChild(QObject, "startHereButton")
        entry = win.findChild(QObject, "gridMenuStart")
        at = grid.property("contentY")
        assert at > 0 and button.property("enabled") and button.property("text") == "A chapter starts here"
        QTest.keyClick(win, Qt.Key.Key_N, ctrl)
        _wait(50)
        assert len(e.plan.sections) == n + 1 and button.property("text") == "Not a chapter start"
        assert entry.property("text") == "Not a chapter start"
        assert grid.property("contentY") == at and list(b.pickedPages) == [11]        # nothing jumped
        button.clicked.emit()
        _wait(50)
        assert len(e.plan.sections) == n and grid.property("contentY") == at
        entry.triggered.emit()
        assert len(e.plan.sections) == n + 1
        b.pickPage(1, False, False)
        assert not button.property("enabled") and not entry.property("enabled")
        assert button.property("x") + button.property("width") <= win.width()
        assert problems == [], problems
    finally:
        qInstallMessageHandler(None)
        win.setProperty("visible", False)
        engine.deleteLater()


def test_nothing_in_the_header_is_cut_on_a_part_way_start(qapp, make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        e = _sure_book(b, tmp_path / "Accounts for Class Twelve Part One.pdf", NAMES)
        _settled(e)
        e.plan.sections[0].end_page, e.plan.sections[0].end_y = 5, 0.4
        e.plan.sections[1].start_y = 0.4
        b._refresh_plan()
        b.showInAllPages(5)
        b.pickPage(5, False, False)
        view = win.findChild(QObject, "allPagesView")
        line, button = view.findChild(QObject, "viewSubtitle"), win.findChild(QObject, "startHereButton")
        entry = win.findChild(QObject, "gridMenuStart")
        assert "part-way down" in entry.property("text") and "part-way down" in b.chapterStart.hint
        for checking in (False, True):
            e.quality_running = checking
            b.stateChanged.emit()
            for w, h in ((1266, 689), (1100, 640)):
                win.resize(w, h)
                _wait(200)
                assert line.property("text").endswith("1 picked") and b.checkingPages == checking
                assert not line.property("truncated"), (w, checking, line.property("text"), line.property("width"))
                assert button.property("text") == "Not a chapter start"
                assert button.property("width") >= button.property("implicitWidth")
                assert _frame(button)[2] <= w
        e.quality_running = False
    finally:
        win.setProperty("visible", False)
        engine.deleteLater()


def _frame(item):
    a = item.mapToScene(QPointF(0, 0))
    z = item.mapToScene(QPointF(item.width(), item.height()))
    return a.x(), a.y(), z.x(), z.y()


def test_the_page_menu_and_every_other_menu_stay_inside_the_window(qapp, make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        e = _sure_book(b, tmp_path / "book.pdf", NAMES)
        _settled(e)
        b.selectSection(1)
        b.renameSection("Another name", "2")
        b.undoEdit()                                     # "Redo" shows: the menu at its longest
        b.showInAllPages(12)
        view, menu, grid = (win.findChild(QObject, n) for n in ("allPagesView", "pageGridMenu", "pageGrid"))

        def shown(m):
            _wait(50)
            wait_until(lambda: not m.property("visible") or m.property("height") == m.property("implicitHeight"), 10)
            _wait(100)                             # it grew open to its full height, however busy the PC is
            entries = [i for i in m.property("contentItem").property("contentItem").childItems()
                       if i.isVisible() and i.height() > 0]
            return sorted(entries, key=lambda i: i.y())

        for w, h in ((1266, 689), (1100, 640)):
            win.resize(w, h)
            _wait(200)
            for page in (1, 6, 7, 12):                   # corners: last column, last row
                b.pickPage(page, False, False)
                QMetaObject.invokeMethod(view, "openPageMenu")
                entries = shown(menu)
                assert entries[0].property("text") == "Turn right"
                assert entries[-1].property("text").startswith("Redo")
                for i in (entries[0], entries[-1], menu.property("background")):
                    x0, y0, x1, y1 = _frame(i)
                    assert x0 >= 0 and y0 >= 0 and x1 <= w and y1 <= h, (w, h, page, i.property("text"), y0, y1)
                assert not menu.property("contentItem").property("interactive")      # nothing hidden: no scrolling
                QMetaObject.invokeMethod(menu, "close")
                _wait(250)
        others = [m for m in win.findChildren(QObject) if m.metaObject().className().startswith("AppMenu")]
        assert len(others) >= 5
        opened = 0
        for m in others:                                 # opened in the far corner
            m.setProperty("x", 5000)
            m.setProperty("y", 5000)
            QMetaObject.invokeMethod(m, "open")
            shown(m)
            if m.property("visible"):
                opened += 1
                x0, y0, x1, y1 = _frame(m.property("background"))
                assert x0 >= 0 and y0 >= 0 and x1 <= w and y1 <= h, (m.objectName(), x0, y0, x1, y1)
            QMetaObject.invokeMethod(m, "close")
            _wait(150)
        assert opened >= 5
        win.setProperty("minimumHeight", 480)            # a smaller screen: the menu scrolls to its last entry
        win.resize(1100, 500)
        _wait(200)
        QMetaObject.invokeMethod(view, "openPageMenu")
        last = shown(menu)[-1]
        entries = menu.property("contentItem")
        assert _frame(menu.property("background"))[3] <= 500 and entries.property("interactive")
        QMetaObject.invokeMethod(entries, "positionViewAtEnd")
        _wait(50)
        assert _frame(last)[3] <= 500
    finally:
        win.setProperty("visible", False)
        engine.deleteLater()
