"""2.4 fresh review (9 Dec 2026): the faults he picked, each with a guard that fails on the
code before the fix. Off-screen; nothing on his screen."""
import json
import os
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from pathlib import Path  # noqa: E402

import pymupdf  # noqa: E402
from PySide6.QtCore import QObject, QPointF  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.export import MANIFEST_NAME, ExportOptions, ExportStatus, export_book  # noqa: E402
from splitplus.export.exporter import chapter_parts  # noqa: E402
from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.library.scan import scan_folder  # noqa: E402
from splitplus.models import (BookPlan, Certainty, FixKind, PageFix, Section, SectionKind,  # noqa: E402
                              SubKind, SubSection)
from splitplus.quality import QualityReport  # noqa: E402
from splitplus.quality.book import NeedsYou  # noqa: E402
from splitplus.subsections import cutline  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from splitplus.ui.libraryvm import FolderScan  # noqa: E402
from splitplus.ui.models import CHAPTER_FILE_STAYS, TURNED_BY_YOU  # noqa: E402
from tests.test_ui_wiring import (_export, _sure_book, make_backend, make_book, own_appdata, qapp,  # noqa: E402,F401
                                  ready, wait_until)

APP_TURN = "Turned a quarter turn clockwise"


def _line_with_part(b, e, page=2, y=0.30):
    ed = b.partsVm
    ed.openFor(0)
    ed.place(page, y)
    ed.close()
    (sub,) = e.plan.sections[0].subsections
    return sub


def _turn_of(e, page):
    return sum(f.rotate_degrees for f in e.plan.fixes if f.page == page and f.kind == FixKind.ROTATE
               and f.applied) % 360


def _in_a_gap(pdf, page, turn, y):
    with pymupdf.open(pdf) as d:
        return cutline.snap(cutline.page_gaps(d[page - 1], turn), y, reach=0.0)[0] is not None


# ---- 1 (HIGH): a page turned after a part line was drawn on it ----------------------------

def test_turning_a_page_measures_its_part_line_again_in_the_same_undo_step(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    sub = _line_with_part(b, e)
    y0 = sub.start_y
    said = []
    b.message.connect(said.append)
    b.selectPage(2)
    b.turnPage(180)                       # upside down: the line goes to the same gap, from the other edge
    (moved,) = e.plan.sections[0].subsections
    assert moved.start_page == 2 and abs(moved.start_y - (1 - y0)) < 0.05, moved.start_y
    assert _in_a_gap(e.plan.pdf_path, 2, 180, moved.start_y), "the line sits on print after the turn"
    assert said and "moved to the nearest white gap" in said[-1]
    y180 = moved.start_y
    b.turnPage(90)                        # sideways: wherever it lands, never on print
    (side,) = e.plan.sections[0].subsections
    assert _in_a_gap(e.plan.pdf_path, 2, 270, side.start_y)
    b.undoEdit()
    # a page with no white gap near the line (a picture, a dense table): the line is removed, and said
    real = b.partsVm.gaps
    b.partsVm.gaps = lambda page: cutline.Gaps([], 0.02, 0.98, 100)
    try:
        b.turnPage(90)
    finally:
        b.partsVm.gaps = real
    assert e.plan.sections[0].subsections == []
    assert "removed" in said[-1] and "Ctrl+Z" in said[-1]
    b.undoEdit()                          # one step: the page's turn AND its line come back
    assert _turn_of(e, 2) == 180
    assert [(x.start_page, round(x.start_y, 4)) for x in e.plan.sections[0].subsections] == \
        [(2, round(y180, 4))]
    b.undoEdit()
    assert _turn_of(e, 2) == 0
    assert [(x.start_page, round(x.start_y, 4), x.by_hand) for x in e.plan.sections[0].subsections] == \
        [(2, round(y0, 4), True)]


def test_the_export_refuses_a_part_line_on_print(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    _line_with_part(b, e)
    # a turn that did not pass through the turn command (an older plan, a future path): the
    # line keeps its place, which on the sideways page is print
    e.plan.fixes.append(PageFix(2, FixKind.ROTATE, 90, TURNED_BY_YOU, True))
    b._refresh_plan()
    # (11 Dec: the turned page's guesses are read again first; Export asks while that runs)
    assert wait_until(lambda: not e.turns_checking)
    finished = []
    b.exportFinished.connect(lambda text, ok: finished.append((text, ok)))
    b.requestExport()
    assert wait_until(lambda: finished, timeout=60)
    text, ok = finished[-1]
    assert not ok and "page 2" in text and "Sets and Functions" in text and "Nothing was written" in text
    assert not (tmp_path / "a").exists() or not any((tmp_path / "a").rglob("*.pdf"))


# ---- 3: turns made in All pages while the page checks still run ---------------------------

def test_his_turns_during_the_page_checks(make_backend, tmp_path):  # noqa: F811
    gate = threading.Event()

    def inspector(path, progress, cancel):
        while not gate.is_set():
            time.sleep(0.02)
        return QualityReport(str(path), 12,
                             fixes=[PageFix(5, FixKind.ROTATE, 90, APP_TURN, True)],
                             needs_you=[NeedsYou(6, "page 6 may be sideways",
                                                 PageFix(6, FixKind.ROTATE, 90, "sideways?", True))])

    b = make_backend(inspector=inspector)
    (e,) = b.add_paths([make_book(tmp_path / "a.pdf")])
    assert wait_until(lambda: e.has_plan and e.quality_running)
    b.pickPage(5, False, False)
    b.turnPicked(90)
    b.pickPage(6, False, False)
    b.turnPicked(270)
    gate.set()
    assert wait_until(lambda: not e.quality_running)
    assert e.page_doubts == [], "a question came back for a page he turned himself"
    assert b.pageTurns == {"5": 90, "6": 270}
    b.undoEdit()                          # his turn of page 6: the app's question about it is back
    assert b.pageTurns == {"5": 90} and [d.page for d in e.page_doubts] == [6]
    b.undoEdit()                          # his turn of page 5: back to the APP's turn, not to none
    assert b.pageTurns == {"5": 90}
    (f5,) = [f for f in e.plan.fixes if f.page == 5 and f.kind == FixKind.ROTATE]
    assert f5.reason == APP_TURN and f5.applied


# ---- 4: edits not exported yet ----------------------------------------------------------

def test_edits_not_exported_hold_the_update_until_exported(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    assert b.unexportedCount == 0
    b.selectSection(1)
    b.renameSection("Algebra", "2")
    assert b.unexportedCount == 1 and "1 book has changes not exported yet" in b.unexportedText
    said = []
    b.message.connect(said.append)
    b._update_found = object()           # an update is offered
    b.installUpdate()
    assert said and said[-1].startswith("Not now: 1 book has changes not exported yet")
    assert b._update_state != "downloading"
    _export(b)
    assert b.unexportedCount == 0
    b.selectPage(3)
    b.turnPage(90)                        # a turn counts too
    assert b.unexportedCount == 1
    b.undoEdit()
    e.page_doubts = []


def test_closing_the_window_asks_while_edits_are_not_exported(qapp, make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        _sure_book(b, tmp_path / "a.pdf")
        b.selectSection(0)
        b.renameSection("Another name", "")     # an edit (Looks right on a sure chapter is none: 2.9 B11)
        assert b.unexportedCount == 1
        win.close()
        QTest.qWait(200)
        dialog = win.findChild(QObject, "unexportedDialog")
        assert dialog is not None and dialog.property("visible"), "closed without asking"
        assert win.property("visible")
        assert "close anyway?" in dialog.property("text")
        dialog.reject()
        QTest.qWait(100)
        assert win.property("visible")
    finally:
        win.setProperty("closeConfirmed", True)
        engine.deleteLater()


# ---- 6: Add folder over books that were split beside themselves -----------------------------

def test_add_folder_leaves_the_files_of_a_split_unticked(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    _sure_book(b, tmp_path / "a.pdf")
    _export(b)                                         # a\ beside a.pdf: chapters, index, record
    make_book(tmp_path / "b.pdf", ["Light", "Sound"])
    res = scan_folder(tmp_path, library=b.library(), use_history=False)
    by = {Path(x.path).relative_to(tmp_path).as_posix(): x for x in res.books}
    assert by["a.pdf"].split_of == "" and by["b.pdf"].split_of == ""
    split = [k for k in by if k.startswith("a/")]
    assert len(split) == 4 and all(by[k].split_of == "a" for k in split)   # 3 chapters + the index
    chosen = {k for k, x in by.items() if FolderScan._default_choice(x)}
    assert "b.pdf" in chosen and not any(k.startswith("a/") for k in chosen)


def test_several_chapter_files_opened_together_take_the_screen_once(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    _sure_book(b, tmp_path / "a.pdf")
    _export(b)
    shown = []
    b.wholeFileReady.connect(shown.append)
    files = sorted((tmp_path / "a").glob("a - Ch-*.pdf"))
    added = b.add_paths(files)
    assert wait_until(lambda: all(ready(b, x) and not x.parts_running for x in added))
    assert all(x.whole_file for x in added)
    assert shown == [added[0].uid], "the screen jumped from one chapter file to the next"
    assert b._entry() is added[0] and b.partsVm.isOpen


# ---- 8: chapter names use the row's width ----------------------------------------------

def _all(item, name, out=None):
    out = [] if out is None else out
    for c in item.childItems():
        if c.objectName() == name:
            out.append(c)
        _all(c, name, out)
    return out


def test_chapter_names_fill_the_row_at_his_screen_size(qapp, make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        win.setProperty("width", 1266)
        win.setProperty("height", 689)
        long_name = "Accounting for Partnership Firms: Fundamentals and Past Adjustments"
        _sure_book(b, tmp_path / "a.pdf", [long_name, "Goodwill: Nature and Valuation", "Sets"])
        b.selectSection(1)
        QTest.qWait(400)
        view = win.findChild(QObject, "planView")
        titles = {t.property("text"): t for t in _all(view.property("contentItem") or view, "rowTitle")}
        assert set(titles) == {long_name, "Goodwill: Nature and Valuation", "Sets"}
        ranges = _all(view, "rowRange")
        assert ranges
        for t in titles.values():
            # the name's box reaches the column of page numbers (the chevron between them at most)
            right = t.mapToScene(QPointF(t.property("width"), 0)).x()     # the box, not the text
            gap = min(r.mapToScene(QPointF(0, 0)).x() for r in ranges) - right
            assert 0 <= gap <= 60, f"{gap:.0f} px empty beside “{t.property('text')}”"
            assert t.property("width") >= 230
        assert not titles["Goodwill: Nature and Valuation"].property("truncated")
        assert titles[long_name].property("truncated")       # cut at the true edge; whole on hover
    finally:
        engine.deleteLater()


# ---- 9: the first part keeps its name once a line is placed -------------------------------

def test_the_first_part_keeps_the_name_of_the_part_at_the_chapter_top(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    s = e.plan.sections[0]
    s.subsections = [SubSection(1, s.start_y, SubKind.THEORY, "Theory", Certainty.CHECK, "", "Theory")]
    b._refresh_plan()
    ed = b.partsVm
    ed.openFor(0)
    ed.place(3, 0.30)
    ed.rename("MCQs")
    assert [(r["n"], r["name"]) for r in ed.parts.rows] == [(1, "Theory"), (2, "MCQs")]
    # his first line makes the doubtful part a question (24 Dec 2026): answered, or Export asks first
    assert ed._question()["kind"] == "part"
    ed.answer(True)
    assert ed._question() is None and [r["name"] for r in ed.parts.rows] == ["Theory", "MCQs"]
    ed.close()
    parts = chapter_parts(s, only_hand=True)
    assert [p[4].label if p[4] else None for p in parts] == ["Theory", "MCQs"]
    b.setIfSplit(2)
    _export(b)
    folder = tmp_path / "a" / "Ch-01 - Sets and Functions"
    assert sorted(p.name for p in folder.glob("*.pdf")) == ["a - Ch-01 - Part 1 - Theory.pdf",
                                                            "a - Ch-01 - Part 2 - MCQs.pdf"]


def test_a_line_he_draws_stays_picked_when_doubtful_parts_become_questions(make_backend, tmp_path):  # noqa: F811
    """His first line in a book makes its doubtful parts questions; the first of them was picked in
    place of his line, so the name he typed next went to it (24 Dec 2026)."""
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    s = e.plan.sections[0]
    s.subsections = [SubSection(2, 0.40, SubKind.OBJECTIVE, "MCQs", Certainty.CHECK, "in doubt", "MCQs")]
    b._refresh_plan()
    ed = b.partsVm
    ed.openFor(0)
    assert ed._question() is None                    # nothing chosen yet: not asked
    ed.place(3, 0.30)
    mine = ed._sel
    assert mine.by_hand and mine.start_page == 3
    assert ed._question()["kind"] == "part", "the doubtful part is a question now"
    ed.move(s.subsections.index(mine), 4, 0.30)
    assert ed._sel is mine and mine.start_page == 4
    ed.rename("Exercises")
    assert ed._sel is mine and [(x.start_page, x.short) for x in s.subsections] == [(2, "MCQs"), (4, "Exercises")]
    ed.nextQuestion()                                # asked for: now the doubtful part is picked
    assert ed._sel is s.subsections[0]
    ed.rename("Answers")                             # naming the part asked about is the answer
    assert s.subsections[0].by_hand and ed._question() is None


# ---- 10: Pick marked leaves the wide pages alone -----------------------------------------

def test_pick_marked_leaves_wide_pages_and_marks_say_which_way(make_backend, tmp_path):  # noqa: F811
    from types import SimpleNamespace

    from splitplus.quality.page import PageMetrics
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    pages = [PageMetrics(page=p, width_pt=420, height_pt=595) for p in range(1, 13)]
    pages[1].image_rotation, pages[1].image_rotation_conf = 90, 0.25
    pages[3].image_rotation, pages[3].image_rotation_conf = 270, 0.25
    pages[5].width_pt, pages[5].height_pt = 842, 595             # a wide table, right as it is
    e.report = SimpleNamespace(pages=pages)
    e.quality_done = True
    e.page_doubts = [NeedsYou(7, "Page is sideways; it probably needs a quarter turn anticlockwise.",
                              suggested=PageFix(7, FixKind.ROTATE, 270, APP_TURN, False))]
    b._refresh_plan()
    marks = {r["page"]: (r["mark"], r["markText"]) for r in b.allPages.rows if r["mark"]}
    assert marks == {2: ("maybe", "Sideways? Turn right"), 4: ("maybe", "Sideways? Turn left"),
                     6: ("wide", "Wide page"), 7: ("doubt", "Turn left? Question")}
    assert b.markedCount == 3
    b.pickMarkedPages()
    assert list(b.pickedPages) == [2, 4, 7]


# ---- 11: a chapter file stays one chapter --------------------------------------------------

def test_a_chapter_file_refuses_chapter_edits(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    loose = make_book(tmp_path / "Loose chapter.pdf", ["Ledger"], per=5, toc=False)
    b.addChapterFiles([str(loose)])
    e = b._entries[-1]
    assert wait_until(lambda: ready(b, e) and not e.parts_running) and e.whole_file
    b.partsVm.close()
    b.selectSection(0)
    said = []
    b.message.connect(said.append)
    assert b.isChapterFile and not b.canSplit
    for act in (lambda: b.splitSectionAt(3), lambda: b.nudgeStart(1), lambda: b.nudgeEnd(-1),
                lambda: b.moveEndTo(3), lambda: b.toggleIncluded(), lambda: b.mergeWithNext()):
        said.clear()
        act()
        assert said == [CHAPTER_FILE_STAYS]
    (s,) = e.plan.sections
    assert (s.start_page, s.end_page, s.included) == (1, 5, True) and b.undoText == ""


GREYED = ["ribbonSplit", "ribbonChapterTable", "chapterMenuStartEarlier", "chapterMenuStartLater", "chapterMenuEndEarlier",
          "chapterMenuEndLater", "chapterMenuSplit", "chapterMenuJoinNext", "chapterMenuLeaveOut"]


def test_a_chapter_file_greys_those_commands_in_the_window(qapp, make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        _sure_book(b, tmp_path / "a.pdf")
        b.selectSection(0)
        QTest.qWait(200)
        on = {n: win.findChild(QObject, n) for n in GREYED}
        assert all(o is not None for o in on.values()), [n for n, o in on.items() if o is None]
        assert all(o.property("enabled") for o in on.values()), "a book's chapter commands are off"
        loose = make_book(tmp_path / "Loose chapter.pdf", ["Ledger"], per=5, toc=False)
        b.addChapterFiles([str(loose)])
        e = b._entries[-1]
        assert wait_until(lambda: ready(b, e) and not e.parts_running)
        b.partsVm.close()
        b.selectSection(0)
        QTest.qWait(200)
        assert [n for n in GREYED if win.findChild(QObject, n).property("enabled")] == []
    finally:
        engine.deleteLater()


# ---- 12: answering a page's question is an Undo step, and waits for the export -------------

def test_page_doubt_answers_are_undo_steps_and_wait_for_the_export(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    e.page_doubts = [NeedsYou(4, "page 4 may be sideways", PageFix(4, FixKind.ROTATE, 90, APP_TURN, False)),
                     NeedsYou(7, "page 7 may be blank", PageFix(7, FixKind.DROP_BLANK, 0, "blank?", False))]
    b._refresh_plan()
    b.acceptPageDoubt(0)
    assert _turn_of(e, 4) == 90 and [d.page for d in e.page_doubts] == [7]
    assert b.undoText.startswith("Undo taking the fix for page 4")
    b.dismissPageDoubt(0)
    assert e.page_doubts == []
    b.undoEdit()
    assert [d.page for d in e.page_doubts] == [7]
    b.undoEdit()
    assert _turn_of(e, 4) == 0 and [d.page for d in e.page_doubts] == [4, 7]
    b._export_uid = e.uid                 # while this book exports: nothing changes
    try:
        b.acceptPageDoubt(0)
        b.dismissPageDoubt(1)
    finally:
        b._export_uid = 0
    assert [d.page for d in e.page_doubts] == [4, 7] and _turn_of(e, 4) == 0


# ---- 14: Replace removes the part files of the last export that are gone now ----------------

def _parts_plan(pdf, names):
    with pymupdf.open(pdf) as d:
        n = d.page_count
    s = Section(start_page=1, end_page=n, kind=SectionKind.CHAPTER, title="Ledger", number="3",
                subsections=[SubSection(p, 0.0, SubKind.THEORY, t, Certainty.SURE, "", t, by_hand=True)
                             for p, t in names])
    return BookPlan(str(pdf), fingerprint(pdf), n, sections=[s])


def test_replace_removes_only_old_part_files_this_export_did_not_write(tmp_path):
    pdf = make_book(tmp_path / "bk.pdf", ["Ledger"], per=4, toc=False)
    out = tmp_path / "out"
    first = export_book(_parts_plan(pdf, [(1, "Theory"), (2, "MCQs"), (3, "Exercises")]), pdf, out,
                        ExportOptions())
    assert first.ok
    folder = out / "bk" / "Ch-03 - Ledger"
    old = {p.name for p in folder.glob("*.pdf")}
    assert old == {"bk - Ch-03 - Part 1 - Theory.pdf", "bk - Ch-03 - Part 2 - MCQs.pdf",
                   "bk - Ch-03 - Part 3 - Exercises.pdf"}
    (folder / "my notes.pdf").write_bytes(b"%PDF-1.4 his own file")              # never listed
    edited = folder / "bk - Ch-03 - Part 3 - Exercises.pdf"
    edited.write_bytes(edited.read_bytes() + b"\n% his highlights")               # changed since
    chapter = out / "bk" / "bk - Ch-03 - Ledger.pdf"
    # MCQs renamed "Objective"; Exercises' line removed
    second = export_book(_parts_plan(pdf, [(1, "Theory"), (2, "Objective")]), pdf, out,
                         ExportOptions(overwrite=True))
    assert second.ok, second.message
    now = {p.name for p in folder.glob("*.pdf")}
    assert now == {"bk - Ch-03 - Part 1 - Theory.pdf", "bk - Ch-03 - Part 2 - Objective.pdf",
                   "my notes.pdf", "bk - Ch-03 - Part 3 - Exercises.pdf"}
    assert chapter.is_file() and pdf.is_file()
    man = json.loads((out / "bk" / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert {Path(f["name"]).name for f in man["files"] if f["kind"] == "subsection"} == \
        {"bk - Ch-03 - Part 1 - Theory.pdf", "bk - Ch-03 - Part 2 - Objective.pdf"}
    # without Replace ("Keep both"/default) nothing is removed
    third = export_book(_parts_plan(pdf, [(1, "Theory")]), pdf, out, ExportOptions())
    assert third.ok and (folder / "bk - Ch-03 - Part 2 - Objective.pdf").is_file()


def test_replace_never_follows_a_record_out_of_the_book_folder(tmp_path):
    pdf = make_book(tmp_path / "bk.pdf", ["Ledger"], per=4, toc=False)
    out = tmp_path / "out"
    assert export_book(_parts_plan(pdf, [(1, "Theory"), (2, "MCQs")]), pdf, out, ExportOptions()).ok
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"%PDF-1.4 not his split")
    record = out / "bk" / MANIFEST_NAME
    man = json.loads(record.read_text(encoding="utf-8"))
    import hashlib
    for name in ("../../outside.pdf", str(outside), "../bk.pdf"):
        man["files"].append({"name": name, "kind": "subsection", "size_bytes": outside.stat().st_size,
                             "sha256": hashlib.sha256(outside.read_bytes()).hexdigest()})
    record.write_text(json.dumps(man), encoding="utf-8")
    assert export_book(_parts_plan(pdf, [(1, "Theory")]), pdf, out, ExportOptions(overwrite=True)).ok
    assert outside.is_file() and pdf.is_file()
