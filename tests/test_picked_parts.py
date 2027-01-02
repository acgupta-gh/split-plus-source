"""Only the parts he picks (31 Dec 2026): the same pages as in a full export, a folder of their own, nothing else touched."""
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402

from splitplus.export import export_book, ExportOptions, ExportStatus, picked  # noqa: E402
from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.library.joinsets import find_sets  # noqa: E402
from splitplus.library.scan import scan_folder  # noqa: E402
from splitplus.models import BookMode, BookPlan  # noqa: E402
from splitplus.pageedits import PageEdits  # noqa: E402
from splitplus.ui.pickparts import Picks, Table  # noqa: E402
from tests.test_export_check import book, Desk, desk, left_out, one_file, papers  # noqa: E402,F401
from tests.test_still_works_files import ch, gap, make_pdf, P  # noqa: E402
from tests.test_ui_wiring import own_appdata, qapp  # noqa: E402,F401


def look(path):
    """Every page as it is seen: its size and its picture."""
    with pymupdf.open(path) as d:
        return [(p.get_pixmap(dpi=50).samples, p.get_text()) for p in d]


def plan_of(tmp_path, secs, **kw):
    path = make_pdf(tmp_path / "Book.pdf", "Boo")
    return BookPlan(str(path), fingerprint(path), 12, sections=secs, **kw)


def write(plan, out, **kw):
    r = export_book(plan, Path(plan.pdf_path), out, ExportOptions(compression="off", **kw))
    assert r.status == ExportStatus.DONE, r.message
    return r


def keys(plan, those=lambda p: True, **kw):
    return tuple(p.key for p in picked.parts(plan, ExportOptions(**kw), "Book", Path("C:/x")) if not p.whole and those(p))


BOOKS = {"plain": (book, {}), "one file a kind": (lambda: one_file(book()), {}), "left out": (lambda: left_out(book()), {}),
         "shared pages whole": (book, {"mid_page": "overlap"}), "a move across parts": (book, {"moved": [7, 6]}), "a move in a part": (book, {"moved": [4, 3]})}


@pytest.mark.parametrize("name", BOOKS)
def test_the_pages_are_those_of_the_full_export(tmp_path, name):
    make, kw = BOOKS[name]
    kw = dict(kw)
    moved = kw.pop("moved", None)
    secs = make()
    if moved:
        secs[2].start_page, secs[2].start_y = 7 if 7 in moved else 6, 0.0
        secs[1].end_page, secs[1].end_y = 6 if 7 in moved else 5, 1.0
        secs[1].subsections[1].start_y = 0.0
        moved = [9, 8] if 7 in moved else moved          # part "MCQs" p8 and "Answers" p9 change places in the book
        if moved == [9, 8]:
            secs[2].subsections = [P(8, 0.0, "MCQs"), P(10, 0.0, "Answers")]
        else:
            secs[1].subsections = [P(3, 0.0, "MCQs"), P(5, 0.0, "Case-Based")]
    plan = plan_of(tmp_path, secs)
    if moved:
        plan.page_edits = PageEdits(orders=[moved])
    full = write(plan, tmp_path / "full", subsection_files=True, **kw)
    theirs = [look(f.path) for f in full.files if f.kind == "subsection"]
    all_keys = keys(plan, **kw)
    assert len(all_keys) == len(theirs) > 2
    each = write(plan, tmp_path / "each", picked=all_keys, book_subfolder=False, **kw)
    assert [look(f.path) for f in each.files] == theirs and each.manifest_path is None and not each.index_paths
    # one of them, alone: exactly that file
    one = write(plan, tmp_path / "one", picked=all_keys[1:2], book_subfolder=False, **kw)
    assert [look(f.path) for f in one.files] == theirs[1:2]
    # one PDF for each kind: the pages of its parts one after another
    kinds = write(plan, tmp_path / "kinds", picked=all_keys, picked_as="kind", book_subfolder=False, **kw)
    parts = [p for p in picked.parts(plan, ExportOptions(**kw), "Book", Path("C:/x")) if not p.whole]
    order = list(dict.fromkeys(p.kind for p in parts))
    assert len(kinds.files) == len(order)
    for k, f in zip(order, kinds.files):
        want = [pg for p, pages in zip(parts, theirs) if p.kind == k for pg in pages]
        got = look(f.path)
        if kw.get("mid_page") != "overlap" and name != "one file a kind":
            assert got == want, k
        else:                                            # a page two neighbours share whole is there once
            assert [g for g in got if g not in want] == [] and [w for w in want if w not in got] == []


def test_names_carry_the_chapter_and_the_kind_file_says_which_chapters(tmp_path):
    plan = plan_of(tmp_path, book())
    mcq = keys(plan, lambda p: p.name == "MCQs")
    r = write(plan, tmp_path / "a", picked=mcq, book_subfolder=False)
    assert [f.name for f in r.files] == ["Book - Ch-01 - Goodwill - Nature - MCQs.pdf", "Book - Ch-01 - Goodwill - Nature - MCQs (2).pdf",
                                         "Book - Ch-02 - Admission - MCQs.pdf"]
    r = write(plan, tmp_path / "b", picked=mcq, picked_as="kind", book_subfolder=False)
    assert [f.name for f in r.files] == ["Book - MCQs.pdf"]
    with pymupdf.open(r.files[0].path) as d:
        assert [x[1] for x in d.get_toc()] == ["1. Goodwill: Nature (1)", "1. Goodwill: Nature (2)", "2. Admission"]
        assert [x[2] for x in d.get_toc()] == sorted(x[2] for x in d.get_toc()) and d.get_toc()[0][2] == 1
    r = write(plan, tmp_path / "c", picked=mcq[2:], picked_as="kind", book_subfolder=False)
    assert [f.name for f in r.files] == ["Book - MCQs (Ch 2).pdf"]
    # a chapter pattern of his without the title still gives the chapter's name
    r = write(plan, tmp_path / "d", picked=mcq[2:], book_subfolder=False, chapter_pattern="{num}")
    assert [f.name for f in r.files] == ["02 - Admission - MCQs.pdf"]


def test_refused_with_a_reason(tmp_path):
    plan = plan_of(tmp_path, book())
    r = export_book(plan, Path(plan.pdf_path), tmp_path / "x", ExportOptions(picked=((99, 0.0, 0),)))
    assert r.status == ExportStatus.FAILED and "pick them again" in r.message and not (tmp_path / "x").exists()
    r = export_book(plan, Path(plan.pdf_path), tmp_path / "x", ExportOptions(picked=keys(plan)[:1], overwrite=True))
    assert r.status == ExportStatus.FAILED and "never written over" in r.message
    assert "picked" not in ExportOptions().to_dict()


def test_a_line_on_print_in_another_chapter_does_not_stop_it(tmp_path):
    secs = book()
    bad = P(9, 0.5, "Answers")
    plan = plan_of(tmp_path, secs)
    with pymupdf.open(plan.pdf_path) as d:              # a height that lies on a printed line of page 9
        w = next(x for x in d[8].get_text("words") if x[1] > d[8].rect.height * 0.4)
        bad.start_y, bad.by_hand = (w[1] + w[3]) / 2 / d[8].rect.height, True
    secs[2].subsections[1] = bad
    assert export_book(plan, Path(plan.pdf_path), tmp_path / "f", ExportOptions(subsection_files=True)).status == ExportStatus.FAILED
    write(plan, tmp_path / "g", picked=keys(plan, lambda p: p.chapter[0] == 2)[:1], book_subfolder=False)
    r = export_book(plan, Path(plan.pdf_path), tmp_path / "h", ExportOptions(picked=keys(plan, lambda p: p.chapter[0] == 6)))
    assert r.status == ExportStatus.FAILED and "printed text" in r.message


def test_the_ticks(tmp_path):
    parts = picked.parts(plan_of(tmp_path, book()), ExportOptions(), "Book", Path("C:/x"))
    p, t = Picks(on=True), Table(parts)
    assert t.cols[:2] == ["", "theory"] or t.cols[0] == ""
    c = t.cols.index("mcqs")
    mcqs = [x for x in parts if x.name == "MCQs"]
    assert t.at(-1, c) == mcqs and p.chosen(parts) == [] and t.at(-1, -1) == [] and t.at(99, 0) == [] and t.at(0, 99) == []
    p.press(t.at(-1, c))                                 # a kind's name: in every chapter
    assert p.chosen(parts) == mcqs
    p.press(t.at(0, c))                                  # the square of the first chapter holds two: both go
    assert p.chosen(parts) == mcqs[2:]
    p.press([mcqs[0]])                                   # one of the two: the square is half ticked, a press ticks it whole
    cols, rows = t.show(p, lambda x: x.section.title)
    assert rows[0]["cells"][c] == {"n": 2, "on": 1} and cols[c]["on"] == 2 and cols[0]["text"] == "Whole chapter"
    p.press(t.at(0, c))
    assert p.chosen(parts) == mcqs
    p.only(t.at(1, -1))                                  # a chapter's name: its parts, not its whole file
    assert p.chosen(parts) == [x for x in parts if x.chapter[0] == 6 and not x.whole] and len(p.chosen(parts)) >= 2
    p.press(t.at(1, 0))
    assert [x.whole for x in p.chosen(parts)].count(True) == 1
    p.only(t.at(-1, 0))                                  # the chapters' files: not the appendix, which has a row of its own
    assert [x.section.title for x in p.chosen(parts)] == ["Goodwill: Nature", "Admission", "Retirement"]
    assert rows[-1]["after"] and [r["after"] for r in rows].count(True) == 1


def test_a_tick_goes_with_the_part_he_moves(tmp_path):
    secs = book()
    plan = plan_of(tmp_path, secs)
    parts = picked.parts(plan, ExportOptions(), "Book", Path("C:/x"))
    p = Picks(on=True)
    p.press([x for x in parts if x.name in ("Case-Based", "Answers")])
    secs[1].subsections[1].start_y = 0.0
    secs[2].subsections[1].start_page = 10
    now = picked.parts(plan, ExportOptions(), "Book", Path("C:/x"))
    p.settle(now)
    assert [x.name for x in p.chosen(now)] == ["Case-Based", "Answers"] and len(p.keys) == 2
    del secs[2].subsections[1]                           # taken away altogether: so is its tick
    p.settle(picked.parts(plan, ExportOptions(), "Book", Path("C:/x")))
    assert len(p.keys) == 1


@pytest.mark.parametrize("way", ["part", "kind"])
def test_a_whole_chapter_beside_single_parts(tmp_path, way):
    plan = plan_of(tmp_path, book())
    full = write(plan, tmp_path / "full", subsection_files=True)
    chapter = next(f for f in full.files if f.kind != "subsection" and "Admission" in f.name)
    mcq = next(f for f in full.files if f.kind == "subsection" and "MCQs" in f.name)
    parts = picked.parts(plan, ExportOptions(), "Book", Path("C:/x"))
    want = [next(p for p in parts if p.whole and p.section.title == "Admission"), next(p for p in parts if p.name == "MCQs")]
    r = write(plan, tmp_path / "p", picked=tuple(p.key for p in want), picked_as=way, book_subfolder=False)
    got = {f.name: look(f.path) for f in r.files}
    assert len(got) == 2 and got["Book - Ch-02 - Admission.pdf"] == look(chapter.path)
    assert [v for k, v in got.items() if "MCQs" in k] == [look(mcq.path)]
    with pymupdf.open(chapter.path) as a, pymupdf.open(tmp_path / "p" / "Book - Ch-02 - Admission.pdf") as b:
        assert a.get_toc() == b.get_toc()                # its parts stay bookmarks inside


def col(x, name, r=-1):
    """Press the name of a kind (or its square in row r)."""
    x.pickPress(r, [c["text"] for c in x.pickCols].index(name))


def state(folder):
    return {f.relative_to(folder).as_posix(): (f.read_bytes(), f.stat().st_mtime_ns) for f in folder.rglob("*") if f.is_file()}


@pytest.mark.parametrize("way", ["part", "kind"])
def test_the_check_lists_what_is_written_and_the_full_export_stays(desk, way):  # noqa: F811
    e = desk.add("Book", book())
    b, x = desk.b, desk.x
    x.open("parts")
    assert desk.write() == "done"
    full = Path(x.where["path"])
    before, exported = state(full), (e.exported_to, e.exported_edits, e.exported_key)
    x.open("")
    x.pick("picked")
    assert x.picking and not x.main["on"] and "Tick" in x.main["why"] and x.fileCount == 0
    col(x, "MCQs")
    x.pickSaveAs(way)
    assert x.fileCount == (3 if way == "part" else 1) and x.main["on"] and not x.again["on"]
    listed = desk.listed()
    assert desk.write() == "done" and not b.asked and not desk.boxes
    there = Path(x.where["path"])
    assert there == full / "Picked parts - MCQs" and sorted(state(there)) == listed
    after = state(full)
    assert {k: v for k, v in after.items() if not k.startswith("Picked parts - MCQs/")} == before
    assert (e.exported_to, e.exported_edits, e.exported_key) == exported and not b.settings.if_split == "keep"
    # the same names again: a folder beside, never over them; another kind: a folder of its own (until 2.27 it went into the first)
    x.open("")
    assert x.picking and x.where["path"].endswith("Picked parts - MCQs (2)")
    col(x, "MCQs"), col(x, "Answers")
    assert x.where["path"].endswith("Picked parts - Answers")
    # back to the whole book: as before
    x.pick("both")
    assert not x.picking and x.fileCount == len([f for f in before if f.endswith(".pdf") and "Index" not in f])


def test_picks_alone_do_not_make_the_book_exported(desk):  # noqa: F811
    e = desk.add("Book", book())
    x = desk.x
    x.open("")
    x.pick("picked"), col(x, "Answers")
    assert desk.write() == "done"
    there = Path(x.where["path"])
    assert not e.exported_to and not desk.b.library().records
    x.open("parts")
    assert desk.write() == "done" and not desk.boxes and Path(x.where["path"]) == there.parent      # not "already split"
    assert scan_folder(there, use_history=False).books[0].split_of
    assert find_sets(there.parent, subfolders=True) == []


def test_from_the_right_click_menus(desk):  # noqa: F811
    e = desk.add("Book", book())
    x, w = desk.x, desk.b.workVm
    mcq = e.plan.sections[2].subsections[0]
    w.menu(next(k for k, a in w._refs.items() if a.obj is mcq), 0, 0.0) if any(a.obj is mcq for a in w._refs.values()) else None
    x.openOnly("part", lambda p: p.section is e.plan.sections[2] and p.first == 8)
    assert x.stage == "check" and x.picking and desk.listed() == ["Book - Ch-02 - Admission - MCQs.pdf"]
    x.close()
    k = desk.b.workKinds
    k.shown = True
    assert "Export only this kind…" in [m.get("text") for m in k.menu("MCQs")]
    k.menuDo("only")
    assert x.picking and x.fileCount == 3
    # and by the table's own menu
    c = [k["text"] for k in x.pickCols].index("Answers")
    at = 0 * 1000 + c + 1                                # the kind's name
    assert [m["text"] for m in x.menu("pick", at) if m.get("text")][:2] == ["Tick it", "Only this kind, in every chapter"]
    x.menuDo(f"pickOnly:{at}")
    assert x.fileCount == 1
    c = [k["text"] for k in x.pickCols].index("MCQs")
    two = [m for m in x.menu("pick", 1000 + c + 1) if m.get("text", "").startswith("Tick MCQs, page")]
    assert len(two) == 2                                 # a chapter that has the kind twice: each by itself
    x.menuDo(two[1]["id"])
    assert x.fileCount == 2 and x.pickRows[0]["cells"][c] == {"n": 2, "on": 1}
    x.menuDo("pickAll")
    assert x.fileCount == 0 and x.menu("pick", 0) == []
    assert x.pickSaid(0, c).startswith("1 Goodwill: Nature: MCQs, page") and x.pickSaid(-1, c) == "MCQs: in every chapter"


def test_a_book_without_parts_still_gives_whole_chapters(desk):  # noqa: F811
    desk.add("Plain", [ch(1, 6, "One", "1"), ch(7, 12, "Two", "2")])
    x = desk.x
    x.open("")
    x.pick("picked")
    assert x.picking and [c["text"] for c in x.pickCols] == ["Whole chapter"] and x.pickRows[0]["n"] == 0
    x.pickPress(1, 0)
    assert desk.listed() == ["Plain - Ch-02 - Two.pdf"] and desk.write() == "done"
    assert there_are(x) == ["Plain - Ch-02 - Two.pdf"]


def test_not_for_papers(desk):  # noqa: F811
    desk.add("Papers", papers(), mode=BookMode.SAMPLE_PAPERS)
    desk.x.open("")
    assert "picked" not in [c["id"] for c in desk.x.choices]
    desk.x.pick("picked")
    assert not desk.x.picking


def there_are(x):
    return sorted(f.name for f in Path(x.where["path"]).glob("*.pdf"))


def test_on_the_screen(qapp, tmp_path):  # noqa: F811
    """Ticked with the mouse and with the keys; the Before-you-export lines are one press away."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from splitplus.ui.app import create_engine
    from tests.test_ui_wiring import wait_until
    d = Desk(tmp_path).start()
    b = d.b
    b.new_screens = b.settings.new_screens = True
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        win.setWidth(1266), win.setHeight(689), win.show()
        d.add("Book", book())
        b.workVm.shown = True
        x = b.exportVm
        x.open("")
        assert wait_until(lambda: item(win, "workPick_picked") is not None and item(win, "workPick_picked").isVisible(), 20)

        def click(name, button=Qt.MouseButton.LeftButton):
            at = item(win, name)
            assert at is not None and at.isVisible() and at.width() > 20 and at.height() > 10, name
            QTest.mouseClick(win, button, Qt.KeyboardModifier.NoModifier, at.mapToScene(QPointF(at.width() / 2, at.height() / 2)).toPoint())
            wait_until(lambda: False, 0.2)
        click("workPick_picked")
        assert x.picking and x.fileCount == 0
        c = [k["text"] for k in x.pickCols].index("MCQs")
        click(f"workPickCell_0_{c}")
        assert x.fileCount == 2
        click(f"workPickCell_1_{c}")
        assert x.fileCount == 3
        click("workPickName_1")                          # the chapter's name: its other parts too
        n = x.fileCount
        assert n > 3
        click("workPickCell_2_0")                        # a chapter without parts, whole
        assert x.fileCount == n + 1
        click("workPickAll")
        assert x.fileCount == 0
        click(f"workPickCell_0_{c}")
        for k in (Qt.Key.Key_Down, Qt.Key.Key_Down, Qt.Key.Key_Left, Qt.Key.Key_Space):
            QTest.keyClick(win, k)
        assert x.fileCount == 3 and x.pickRows[1]["cells"][c - 1]["on"] + x.pickRows[1]["cells"][c]["on"] == 1
        QTest.keyClick(win, Qt.Key.Key_K)
        assert x.pickAs[1]["on"]
        QTest.keyClick(win, Qt.Key.Key_K)
        assert x.pickAs[0]["on"]
        shown = item(win, "workExportLines")
        assert not shown.isVisible()
        QTest.keyClick(win, Qt.Key.Key_Tab)
        assert shown.isVisible() and not item(win, "workPickParts").isVisible()
        QTest.keyClick(win, Qt.Key.Key_1)
        assert not x.picking and shown.isVisible()
    finally:
        win.close()
        b.shutdown()


def item(win, name):
    todo = [win.contentItem()]
    while todo:
        at = todo.pop()
        if at.objectName() == name:
            return at
        todo.extend(at.childItems())
    return None


def test_the_tick_stays_when_he_goes_back_and_moves_the_part(desk):  # noqa: F811
    e = desk.add("Book", book())
    x = desk.x
    x.open("")
    x.pick("picked"), col(x, "Answers")
    x.close()
    e.plan.sections[2].subsections[1].start_page = 10
    x.open("")
    assert x.picking and x.fileCount == 1
