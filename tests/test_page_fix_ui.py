"""2.10: what he can do about a flagged page, from the rescan list and All pages (his
picks, 17 Dec 2026): put pages in the right order, move a page earlier / later, leave a
second copy out, insert or put in his rescan. Each is one Ctrl+Z step, nothing changes
the book PDF, a move that would cross a chapter is refused with the reason, and his fixes
come back when the same book is opened again. Off-screen; nothing on his screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import hashlib  # noqa: E402
import json  # noqa: E402

import pymupdf  # noqa: E402
from PySide6.QtCore import QUrl  # noqa: E402

from splitplus.library import corrections, learned  # noqa: E402
from splitplus.models import BookPlan, Certainty, FixKind, PageFix, Section, SectionKind  # noqa: E402
from splitplus.pageedits import PageEdits, Source  # noqa: E402
from splitplus.quality.book import RescanItem  # noqa: E402
from splitplus.ui import pagefix  # noqa: E402
from splitplus.ui.models import TURNED_BY_YOU  # noqa: E402
from tests.test_ui_wiring import _export, _sure_book, make_backend, own_appdata, qapp  # noqa: E402,F401

# the made-up book: 3 chapters of 4 pages (1-4, 5-8, 9-12)


def _rescan(tmp_path, name="rescan.pdf", pages=1, word="RESCAN"):
    doc = pymupdf.open()
    for k in range(pages):
        doc.new_page(width=420, height=595).insert_text((50, 90), f"{word} {k + 1}", fontsize=14)
    path = tmp_path / name
    doc.save(str(path))
    doc.close()
    return path


def _book(b, tmp_path, items):
    e = _sure_book(b, tmp_path / "book.pdf")
    assert [(s.start_page, s.end_page) for s in e.plan.sections] == [(1, 4), (5, 8), (9, 12)]
    e.report.rescan = list(items)
    b._refresh_plan()
    return e


def _said(b):
    out = []
    b.message.connect(out.append)
    return out


def _rows(b):
    return b.rescan.rows


def test_put_in_right_order_is_one_undo_step(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path, [RescanItem(2, "3", "Pages out of order", "order", (2, 3), (3, 2))])
    row = _rows(b)[0]
    assert (row["kind"], row["fixText"], row["done"]) == ("order", "Put in right order…", "")
    assert b.rescanOrderText(0) == "PDF page 3 (printed 3), then PDF page 2 (printed 2)"
    edits_before = e.edits
    b.rescanPutInOrder(0)
    assert e.plan.page_edits.orders == [(3, 2)]
    assert _rows(b)[0]["done"] == "Put in order by you"
    assert e.edits == edits_before + 1                      # unexported work: Remove / Close ask
    assert b.undoText == "Undo put pages 2-3 in order"
    b.rescanPutInOrder(0)                                   # pressed again: no second step
    assert e.plan.page_edits.orders == [(3, 2)]
    b.undoEdit()
    assert e.plan.page_edits.empty and _rows(b)[0]["done"] == ""
    # "Take it back" is a step of its own (Ctrl+Z puts the order back)
    b.rescanPutInOrder(0)
    b.rescanTakeBack(0)
    assert e.plan.page_edits.empty
    b.undoEdit()
    assert e.plan.page_edits.orders == [(3, 2)]


def test_an_order_across_two_chapters_is_refused_with_the_reason(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path, [RescanItem(4, "5", "Pages out of order", "order", (4, 5), (5, 4))])
    said = _said(b)
    b.rescanPutInOrder(0)
    assert e.plan.page_edits.empty and b.undoText == ""
    assert said and "only inside its own chapter" in said[-1]


def test_move_page_earlier_and_later(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path, [])
    said = _said(b)
    b.selectPage(3)
    b.movePageBy(-1)
    assert e.plan.page_edits.sequence(12)[:4] == [1, 3, 2, 4]
    b.movePageBy(-1)                                        # again: now before page 1
    assert e.plan.page_edits.sequence(12)[:4] == [3, 1, 2, 4]
    b.movePageBy(-1)                                        # page 3 is now first of its chapter
    assert "another chapter" in said[-1] or "first page" in said[-1]
    assert e.plan.page_edits.sequence(12)[:4] == [3, 1, 2, 4]
    b.undoEdit()
    assert e.plan.page_edits.sequence(12)[:4] == [1, 3, 2, 4]
    b.undoEdit()
    assert e.plan.page_edits.empty
    b.selectPage(4)
    b.movePageBy(1)                                         # page 5 opens the next chapter
    assert e.plan.page_edits.empty and "another chapter" in said[-1]
    marks = {r["page"]: r["markText"] for r in b.allPages.rows}
    assert marks[3] != "Moved by you"
    b.selectPage(2)
    b.movePageBy(1)
    marks = {r["page"]: r["markText"] for r in b.allPages.rows}
    assert marks[2] == marks[3] == "Moved by you"


def test_leave_the_copy_out(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path, [RescanItem(7, "7", "Page scanned twice", "copy", (6, 7))])
    assert _rows(b)[0]["fixText"] == "Leave the copy out"
    b.rescanLeaveCopyOut(0)
    assert any(f.page == 7 and f.kind == FixKind.DROP_BLANK and f.applied for f in e.plan.fixes)
    assert not any(f.page == 6 and f.kind == FixKind.DROP_BLANK for f in e.plan.fixes)
    assert _rows(b)[0]["done"] == "Copy (page 7) left out"
    b.undoEdit()
    assert not any(f.page == 7 and f.kind == FixKind.DROP_BLANK and f.applied for f in e.plan.fixes)
    assert _rows(b)[0]["done"] == ""


def test_insert_rescanned_pages_where_they_are_missing(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path, [RescanItem(5, "", "Chapter's first page missing", "missing", (5,), before=5),
                            RescanItem(10, "", "Page missing after 10", "missing", (10,), after=10)])
    scan = _rescan(tmp_path, pages=2)
    b.rescanUseFile(0, QUrl.fromLocalFile(str(scan)))
    assert [s.page for s in e.plan.page_edits.before[5]] == [1, 2]      # every page of the file
    assert _rows(b)[0]["done"] == "Inserted: rescan.pdf, page 1, rescan.pdf, page 2"
    b.rescanUseFile(1, QUrl.fromLocalFile(str(scan)))
    assert [s.page for s in e.plan.page_edits.inserted[10]] == [1, 2]
    b.undoEdit()
    assert 10 not in e.plan.page_edits.inserted and 5 in e.plan.page_edits.before
    b.rescanTakeBack(0)
    assert e.plan.page_edits.empty
    # a file that is not a PDF or picture: said plainly, nothing changed
    bad = tmp_path / "notes.pdf"
    bad.write_bytes(b"not a pdf")
    said = _said(b)
    b.rescanUseFile(0, QUrl.fromLocalFile(str(bad)))
    assert e.plan.page_edits.empty and "could not be read" in said[-1]


def test_replace_a_page_takes_its_old_turns_off_and_undo_puts_them_back(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path, [RescanItem(3, "3", "Text cut off at the bottom", "scan", (3,))])
    e.plan.fixes.append(PageFix(3, FixKind.ROTATE, 90, TURNED_BY_YOU, True))
    e.plan.fixes.append(PageFix(3, FixKind.CLEAN, 0, "Straightened", True))
    b._refresh_plan()
    assert b.pageTurns == {"3": 90}
    png = tmp_path / "page3.png"
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 80), False)
    pix.set_rect(pix.irect, (255, 255, 255))
    pix.save(str(png))
    b.rescanUseFile(0, QUrl.fromLocalFile(str(png)))
    assert e.plan.page_edits.replaced == {3: Source(str(png), 1)}
    assert b.pageTurns == {} and not any(f.page == 3 for f in e.plan.fixes)
    assert b.pageSources == {"3": "page3.png"}
    assert _rows(b)[0]["done"] == "Replaced by page3.png"
    b.undoEdit()
    assert e.plan.page_edits.empty and b.pageTurns == {"3": 90}
    assert {f.kind for f in e.plan.fixes if f.page == 3} == {FixKind.ROTATE, FixKind.CLEAN}


def test_a_replaced_page_is_shown_from_the_rescan(make_backend, tmp_path, qapp):  # noqa: F811
    from PySide6.QtCore import QSize
    from splitplus.ui.models import PageProvider
    b = make_backend()
    e = _book(b, tmp_path, [])
    scan = _rescan(tmp_path, word="WIDE")
    doc = pymupdf.open(str(scan))           # make the rescan a landscape page: its shape shows it is used
    doc[0].set_mediabox(pymupdf.Rect(0, 0, 800, 300))
    doc.saveIncr()
    doc.close()
    prov = PageProvider(b)
    old = prov.requestImage(f"{e.uid}/3", QSize(), QSize(0, 200))
    b.selectPage(3)
    b.replaceCurrentPage(QUrl.fromLocalFile(str(scan)))
    new = prov.requestImage(f"{e.uid}/3?src=x", QSize(), QSize(0, 200))
    assert old.width() < old.height() and new.width() > new.height()


def test_an_export_puts_his_fixes_in_the_files_and_the_book_is_untouched(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path, [RescanItem(2, "3", "Pages out of order", "order", (2, 3), (3, 2))])
    src = tmp_path / "book.pdf"
    before = hashlib.sha256(src.read_bytes()).hexdigest()
    b.rescanPutInOrder(0)
    b.selectPage(10)
    b.insertAfterCurrent(QUrl.fromLocalFile(str(_rescan(tmp_path))))
    _export(b)
    assert hashlib.sha256(src.read_bytes()).hexdigest() == before
    man = json.loads((tmp_path / "book" / "split_manifest.json").read_text(encoding="utf-8"))
    files = {f["source_pages"][0][0]: f for f in man["files"]}
    assert files[1]["moved_pages"] == [3, 2]                # in the order the file holds them
    assert files[9]["inserted_pages"] and files[9]["page_count"] == 5
    out = pymupdf.open(str(tmp_path / "book" / files[1]["name"]))
    folios = [pg.get_text().split()[-1] for pg in out]      # each page's own number, printed at its foot
    out.close()
    assert folios == ["1", "3", "2", "4"]
    # the export record keeps them for the next time the book is opened
    rec = corrections.load(e.plan.fingerprint)
    assert rec["sessions"][-1]["page_edits"]["orders"] == [[3, 2]]


def test_his_page_fixes_come_back_when_the_book_is_opened_again(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    scan = _rescan(tmp_path)
    gone = tmp_path / "gone.pdf"

    def plan():
        secs = [Section(1, 10, SectionKind.CHAPTER, "Motion", "1", certainty=Certainty.SURE),
                Section(11, 20, SectionKind.CHAPTER, "Force", "2", certainty=Certainty.SURE)]
        return BookPlan(pdf_path="C:/books/b.pdf", fingerprint="1:b", page_count=20, sections=secs)
    ed = PageEdits(orders=[(4, 3)], replaced={7: Source(str(scan), 1)}, inserted={12: [Source(str(gone), 1)]})
    p = plan()
    starts = corrections.starts_of(p.sections)
    corrections.record(p.fingerprint, "Book", 20, starts, starts, base=tmp_path, page_edits=ed.to_dict())
    fresh = plan()
    got = learned.apply_learned(fresh, "Book", base=tmp_path)
    assert got.page_edits.orders == [(4, 3)]
    assert got.page_edits.replaced == {7: Source(str(scan), 1)}
    assert got.page_edits.inserted == {}                    # its file is gone: said, not kept
    assert any("not there any more" in c for c in got.changes)


def test_row_state_and_marks_follow_the_edits():
    secs = [Section(1, 5, SectionKind.CHAPTER, "A", "1"), Section(6, 10, SectionKind.CHAPTER, "B", "2", start_y=0.4)]
    plan = BookPlan(pdf_path="x.pdf", fingerprint="f", page_count=10, sections=secs)
    assert pagefix.section_holding(plan, [2, 3]) == 0
    assert pagefix.section_holding(plan, [6, 7]) is None         # page 6 is cut part-way down
    assert pagefix.section_holding(plan, [7, 8]) == 1
    assert pagefix.order_problem(plan, (5, 6))
    assert pagefix.order_problem(plan, (3, 2)) == ""
    plan.page_edits = PageEdits(orders=[(3, 2)])
    assert pagefix.marks(plan) == {2: ("mine", "Moved by you"), 3: ("mine", "Moved by you")}
    assert pagefix.neighbour_move(plan, 3, -1) == ((3, 1), "")      # as the file holds them: 1, 3, 2, 4
    assert pagefix.neighbour_move(plan, 5, 1)[1]                    # page 6 is cut: refused


def _walk(item):
    yield item
    for c in item.childItems():
        yield from _walk(c)


def _row_buttons(win):
    from PySide6.QtCore import QObject
    lst = win.findChild(QObject, "rescanList")
    out = {}
    for row in lst.property("contentItem").childItems():
        for it in _walk(row):
            if it.objectName() in ("rescanFix", "rescanTakeBack"):
                out[(row.property("row"), it.objectName())] = it
    return out


def test_the_rescan_list_buttons_in_the_window(qapp, make_backend, tmp_path):  # noqa: F811
    """EVERY SCREEN: (1) the order question has Cancel and Esc; (2) Cancel changes nothing;
    (3) each press is a Ctrl+Z step; (4) right-click offers the row's fix and Take it back;
    (5) a change of order asks first and shows the order."""
    from PySide6.QtCore import QObject, Qt, QtMsgType, qInstallMessageHandler
    from PySide6.QtTest import QTest
    from splitplus.ui.app import create_engine
    problems = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)

    qInstallMessageHandler(handler)
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        e = _book(b, tmp_path, [RescanItem(2, "3", "Pages out of order", "order", (2, 3), (3, 2)),
                                RescanItem(7, "7", "Page scanned twice", "copy", (6, 7))])
        win.setProperty("view", 3)
        QTest.qWait(300)
        btn = _row_buttons(win)
        assert btn[(0, "rescanFix")].property("text") == "Put in right order…"
        assert btn[(1, "rescanFix")].property("text") == "Leave the copy out"
        assert not btn[(0, "rescanTakeBack")].property("visible")
        # (5) the order asks first, and (1)(2) Esc / Cancel leave it as it was
        ask = win.findChild(QObject, "rescanOrderAsk")
        btn[(0, "rescanFix")].clicked.emit()
        QTest.qWait(200)
        assert ask.property("visible") and "PDF page 3 (printed 3), then PDF page 2" in ask.property("text")
        QTest.keyClick(win, Qt.Key.Key_Escape)
        QTest.qWait(400)
        assert not ask.property("visible") and e.plan.page_edits.empty and b.undoText == ""
        btn[(0, "rescanFix")].clicked.emit()
        QTest.qWait(200)
        ask.accept()
        QTest.qWait(400)
        assert e.plan.page_edits.orders == [(3, 2)]
        btn = _row_buttons(win)
        assert btn[(0, "rescanTakeBack")].property("visible") and not btn[(0, "rescanFix")].property("visible")
        btn[(1, "rescanFix")].clicked.emit()
        QTest.qWait(100)
        assert any(f.page == 7 and f.kind == FixKind.DROP_BLANK and f.applied for f in e.plan.fixes)
        # (3) Ctrl+Z, one press per step
        QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        QTest.qWait(100)
        assert not any(f.page == 7 and f.kind == FixKind.DROP_BLANK and f.applied for f in e.plan.fixes)
        assert e.plan.page_edits.orders == [(3, 2)]
        QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        QTest.qWait(100)
        assert e.plan.page_edits.empty
        # (4) the right-click menu carries the same
        assert win.findChild(QObject, "rescanMenuFix") is not None
        assert win.findChild(QObject, "rescanMenuTakeBack") is not None
        # All pages: its menu has the moves and the rescans; Alt+Left moves the page in view
        win.setProperty("view", 6)
        QTest.qWait(300)
        for name in ("gridMenuEarlier", "gridMenuLater", "gridMenuReplace", "gridMenuInsert", "gridMenuTakeOff"):
            assert win.findChild(QObject, name) is not None, name
        b.selectPage(3)
        QTest.keyClick(win, Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
        QTest.qWait(100)
        assert e.plan.page_edits.orders == [(3, 2)]
        win.setProperty("view", 0)                       # elsewhere Alt+Left does nothing
        QTest.qWait(200)
        QTest.keyClick(win, Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
        QTest.qWait(100)
        assert e.plan.page_edits.orders == [(3, 2)]
        assert [p for p in problems if "qml" in p.lower()] == [], problems
    finally:
        qInstallMessageHandler(None)
        engine.deleteLater()
