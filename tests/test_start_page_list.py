"""The list on the start page (1 Jan 2027, his "is there a way to remove the book I have added, and no section shows
whether it is done"): "In work" and "Finished", when a book was exported, and a way to take one off the list."""
import os

import pytest
from PySide6.QtCore import QObject
from PySide6.QtTest import QTest

from splitplus.export.options import PICKED_FOLDER
from splitplus.models import Suggestion
from tests.test_ui_wiring import make_backend, make_book, own_appdata, qapp, wait_until  # noqa: F401
from tests.test_work_frame import p  # noqa: F401
from tests.test_work_home_vm import _split_before, home, make_pdf, ready
from tests.test_work_home_window import e  # noqa: F401
from tests.test_work_window import K, problems  # noqa: F401


def _rows(s):
    return s.h.left.rows


def _three(s, tmp_path):
    """In work with a question, ready, exported; and none of them in front."""
    got = s.b.add_paths([make_pdf(tmp_path / f"{n}.pdf", n) for n in ("Ask", "Ready", "Done")], chosen=True)
    assert all(ready(s.b, x) for x in got)
    ask, _ok, done = got
    ask.plan.suggestions = [Suggestion(5, "x", why="y")]
    out = tmp_path / "out" / "Done"
    out.mkdir(parents=True)
    done.exported_to, done.exported_edits = str(out), done.edits
    s.b.library().record_split(done.plan.pdf_path, str(out), 12)
    s.b.historyVm.refresh()
    s.b.selectBook(-1)
    s.b._refresh_plan()
    s.is_("none")
    return got


def test_two_headings_and_when_it_was_exported(home, tmp_path):
    s = home()
    _split_before(s, tmp_path, "Old")
    _three(s, tmp_path)
    got = [(r["head"], r["title"], r["off"], r["folder"]) for r in _rows(s)]
    assert got == [("In work", "Ask", True, False), ("", "Ready", True, False),
                   ("Finished", "Done", False, True), ("", "Old", False, True)], "each heading once, over the first of its books"
    subs = {r["title"]: r["sub"] for r in _rows(s)}
    assert subs["Ask"] == "1 question left" and subs["Done"].startswith("Exported on ") and subs["Done"].endswith(", 12 files")
    assert subs["Old"].startswith("Exported on ")
    key = next(r["key"] for r in _rows(s) if r["title"] == "Done")
    s.h.openFolder(key)
    assert [os.path.basename(x) for x in s.b.opened_folders] == ["Done"], "a finished book's folder, not its PDF"


def test_a_book_changed_since_its_export_is_in_work_again(home, tmp_path):
    s = home()
    _ask, _ok, done = _three(s, tmp_path)
    done.changed()
    s.b._refresh_plan()
    row = next(r for r in _rows(s) if r["title"] == "Done")
    assert row["sub"] == "Changed since export" and row["off"]
    assert [r["title"] for r in _rows(s) if r["head"] == "Finished"] == []


def test_only_a_book_in_work_can_be_taken_off_and_the_history_stays(home, tmp_path):
    s = home()
    _split_before(s, tmp_path, "Old")
    _three(s, tmp_path)
    keys, n = {r["title"]: r["key"] for r in _rows(s)}, len(s.b.historyVm._records)
    s.h.takeOff(keys["Done"])
    s.h.takeOff(keys["Old"])
    s.h.takeOff("book:999")
    assert len(s.b._entries) == 3 and len(s.b.historyVm._records) == n
    s.h.takeOff(keys["Ready"])
    assert [x.name for x in s.b._entries] == ["Ask", "Done"] and os.path.exists(tmp_path / "Ready.pdf")
    assert "Ready" not in [r["title"] for r in _rows(s)]


def test_changes_of_his_are_asked_about_before_it_goes(home, tmp_path):
    s = home()
    _ask, ok, _done = _three(s, tmp_path)
    ok.changed()
    asked = []
    s.b.removeAsked.connect(lambda uid, text: asked.append((uid, text)))
    s.h.takeOff(f"book:{ok.uid}")
    assert len(s.b._entries) == 3 and asked[0][0] == ok.uid and "not exported and will be lost" in asked[0][1]


def test_he_stays_on_the_start_page_when_he_takes_books_off(home, tmp_path):
    s = home()
    got = _three(s, tmp_path)
    s.b.selectBook(1)
    s.h.goStart()
    assert s.h.state == "start"
    s.h.takeOff(f"book:{got[0].uid}")
    assert s.h.state == "start" and len(s.b._entries) == 2
    s.h.takeOff(f"book:{got[1].uid}")                                  # the book in front itself
    assert s.h.adding and s.h.state in ("start", "none") and len(s.b._entries) == 1


def test_picked_parts_alone_are_not_a_finished_book(home, tmp_path):
    s = home()
    _three(s, tmp_path)
    ok = s.b._entries[1]
    folder = s.b._book_dir_for(ok.plan.pdf_path, s.b._options(ok, True))
    for d, n in ((PICKED_FOLDER, 4), (PICKED_FOLDER + " (2)", 3)):
        (folder / d / "Ch-01").mkdir(parents=True)
        for i in range(n):
            (folder / d / "Ch-01" / f"{i}.pdf").write_bytes(b"x")
    s.h._look_afresh()
    row = next(r for r in _rows(s) if r["title"] == "Ready")
    assert row["sub"] == "7 files of picked parts made, full export not done" and row["off"]


def test_two_books_that_look_alike_show_their_file_names(home, tmp_path):
    s = home()
    names = ("12A_WB_TB_ABC_2026_01", "12A_WB_TB_ABC_2026_1", "12A_WB_TB_ABC_2026_2")
    got = s.b.add_paths([make_pdf(tmp_path / f"{n}.pdf", n) for n in names], chosen=True)
    assert all(ready(s.b, x) for x in got)
    s.b.selectBook(-1)
    s.b._refresh_plan()
    assert [r["title"] for r in _rows(s)] == [names[0], names[1], "ABC 2026 · Vol 2"]


# ---------------------------------------------------------------- the real window

def _start_page(w, tmp_path):
    entries = w.b.add_paths([str(make_book(tmp_path / f"{n}.pdf", [f"{n} one", f"{n} two"], 4)) for n in ("Second", "Third")])
    assert wait_until(lambda: all(x.has_plan and not x.running for x in entries), 40)
    w.b.selectBook(0)
    QTest.qWait(60)
    w.click(w.drawn("workStartPage"))
    QTest.qWait(60)
    return entries


def test_the_x_and_del_and_the_menu(p, tmp_path):  # noqa: F811
    second, third = _start_page(p, tmp_path)
    assert p.shows("workLeftHead_In work") and not p.shows("workLeftHead_Finished")
    p.click(p.drawn(f"workLeftOff_book:{second.uid}"))
    QTest.qWait(60)
    assert second not in p.b._entries and p.shows("workHome"), "gone, and he is still on the start page"
    root = p.drawn("workHome")
    while root.property("mark") != f"book:{third.uid}":
        before = root.property("mark")
        p.key(K.Key_Down)
        assert root.property("mark") != before
    p.key(K.Key_Menu)
    menu = p.win.findChild(QObject, "workHomeMenu")
    assert menu.property("visible")
    p.key(K.Key_Escape)
    p.key(K.Key_Delete)
    QTest.qWait(60)
    assert third not in p.b._entries and root.property("mark") == "" and len(p.b._entries) == 1 and p.shows("workHome")
    p.key(K.Key_Delete)
    assert len(p.b._entries) == 1, "nothing marked: Del takes nothing"


def test_a_book_with_changes_is_asked_about_on_the_start_page(p, tmp_path):  # noqa: F811
    second, _third = _start_page(p, tmp_path)
    second.changed()
    p.click(p.drawn(f"workLeftOff_book:{second.uid}"))
    QTest.qWait(80)
    assert second in p.b._entries
    p.key(K.Key_Escape)
    QTest.qWait(80)
    assert second in p.b._entries and p.shows("workHome")


def test_a_long_stretch_before_the_first_chapter_is_a_question_of_its_own(p):  # noqa: F811
    """The finder found no chapter in many pages (1 Jan 2027: 160 pages of chapter 8 were "front pages", sure)."""
    from splitplus.models import Certainty, Section, SectionKind
    plan = p.b._entry().plan
    first = plan.sections[0]
    at = first.start_page + 1
    plan.sections.insert(0, Section(first.start_page, at - 1, SectionKind.FRONT_MATTER, "Front matter",
                                    certainty=Certainty.CHECK, why="long"))
    first.start_page, first.subsections = at, []           # (its parts would stand before it)
    p.b._refresh_plan()
    assert p.b._entry().needs_count() >= 1
    p.b.workVm.openNeed()
    QTest.qWait(60)
    from tests.test_work_window import _front
    front = _front(p)
    assert front["heading"] == f"Are the first {at - 1} pages all front pages?" and front["yes"] == "Yes, all front pages"
    assert "open All pages" in front["why"]
    p.key(K.Key_Return)
    QTest.qWait(400)
    p.key(K.Key_Return)
    QTest.qWait(200)
    assert plan.sections[0].certainty == Certainty.SURE or p.b._entry().plan.sections[0].certainty == Certainty.SURE
