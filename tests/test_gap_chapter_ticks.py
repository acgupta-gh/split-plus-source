"""Chapters have a lasting "looked at" tick, as parts do (BookEntry.chapters_seen,
ui/chapterticks.py). Off-screen; nothing on his screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QMetaObject, QObject  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import BookMode, Certainty, Suggestion  # noqa: E402
from splitplus.ui import chapterticks, keepopen  # noqa: E402
from tests.test_menus import _find  # noqa: E402
from tests.test_open_books import session  # noqa: E402,F401
from tests.test_part_screens import Screen, screen  # noqa: E402,F401
from tests.test_review_screen import _book  # noqa: E402
from tests.test_ui_wiring import _sure_book, make_backend, own_appdata, qapp, wait_until  # noqa: E402,F401

FOUR = ["Sets", "Algebra", "Geometry", "Trigonometry"]
# the page checks start worker processes and are not what is tested here: skipped, or a busy PC
# runs past the helper's minute
NO_CHECKS = dict(inspector=lambda *_: None)


def _four(b, tmp_path):
    e = _sure_book(b, tmp_path / "a.pdf", FOUR)
    assert wait_until(lambda: not e.parts_running)
    return e


def _seen(b, e):
    return [chapterticks.looked(e, s) for s in e.plan.sections]


def _doubt(b, e, i):
    e.plan.sections[i].certainty = Certainty.CHECK
    e.plan.sections[i].why = "not sure it starts here"
    b._refresh_plan()


def test_looks_right_on_a_sure_chapter_is_no_edit(make_backend, tmp_path):  # noqa: F811
    b = make_backend(**NO_CHECKS)
    e = _four(b, tmp_path)
    b.selectSection(1)
    edits, undo = e.edits, b.undoText if hasattr(b, "undoText") else b._undo_text()
    assert b.chaptersSeenText == "0 of 4 chapters looked at" and not b.sectionLooked()
    b.markLooksRight()
    assert b.sectionLooked() and b._sections.rows[1]["looked"]
    assert b.chaptersSeenText == "1 of 4 chapters looked at"
    assert e.edits == edits and b._undo_text() == undo
    b.markNotLooked()
    assert not b.sectionLooked() and not b._sections.rows[1]["looked"] and e.edits == edits


def test_yes_to_a_question_and_undo_and_redo(make_backend, tmp_path):  # noqa: F811
    b = make_backend(**NO_CHECKS)
    e = _four(b, tmp_path)
    _doubt(b, e, 2)
    b.answerNeed(0, True)
    assert _seen(b, e) == [False, False, True, False]
    b.undoEdit()
    assert _seen(b, e) == [False] * 4 and not b._sections.rows[2]["looked"]
    b.redoEdit()
    assert _seen(b, e) == [False, False, True, False] and b._sections.rows[2]["looked"]


def test_one_yes_for_the_whole_group(make_backend, tmp_path):  # noqa: F811
    b = make_backend(**NO_CHECKS)
    e = _four(b, tmp_path)
    _doubt(b, e, 1)
    _doubt(b, e, 2)
    b.answerGroup("start")
    assert _seen(b, e) == [False, True, True, False]


def test_a_start_he_moves_keeps_its_tick_and_an_unticked_one_gets_none(make_backend, tmp_path):  # noqa: F811
    b = make_backend(**NO_CHECKS)
    e = _four(b, tmp_path)
    b.selectSection(1)
    b.markLooksRight()
    b.nudgeStart(1)
    assert _seen(b, e) == [False, True, False, False]
    b.undoEdit()
    assert _seen(b, e) == [False, True, False, False]
    b.redoEdit()
    assert _seen(b, e) == [False, True, False, False]
    b.selectSection(1)
    b.nudgeEnd(1)                                   # moves the start of the next one, not ticked
    assert _seen(b, e) == [False, True, False, False]
    b.markLooksRight()                              # at its new start, then taken off again
    b.selectSection(2)
    b.markLooksRight()
    b.selectSection(1)
    b.nudgeEnd(1)
    assert _seen(b, e) == [False, True, True, False]
    b.selectSection(2)
    b.markNotLooked()
    b.nudgeStart(-1)                                # back to a page it was ticked on before
    assert _seen(b, e) == [False, True, False, False]


def test_a_start_found_elsewhere_by_a_check_is_not_looked_at(make_backend, tmp_path):  # noqa: F811
    b = make_backend(**NO_CHECKS)
    e = _four(b, tmp_path)
    b.selectSection(1)
    b.markLooksRight()
    e.plan.sections[1].start_y = 0.4                # as a page measured again leaves it
    b._refresh_plan()
    assert not b._sections.rows[1]["looked"]


def test_split_and_join_hand_no_tick_to_a_chapter_never_looked_at(make_backend, tmp_path):  # noqa: F811
    b = make_backend(**NO_CHECKS)
    e = _four(b, tmp_path)
    for i in (1, 2):
        b.selectSection(i)
        b.markLooksRight()
    s = e.plan.sections[1]
    page = s.start_page + 1
    b.selectSection(1)
    b.splitSectionAt(page)
    assert _seen(b, e) == [False, True, False, True, False]
    b.undoEdit()
    assert _seen(b, e) == [False, True, True, False]
    b.redoEdit()
    assert _seen(b, e) == [False, True, False, True, False]
    b.undoEdit()
    b.selectSection(0)
    b.mergeWithNext()                               # the joined one starts where the unticked one did
    assert _seen(b, e) == [False, True, False]
    b.undoEdit()
    assert _seen(b, e) == [False, True, True, False]


def test_the_chapter_table_and_a_new_analysis(make_backend, tmp_path):  # noqa: F811
    import copy
    b = make_backend(**NO_CHECKS)
    e = _four(b, tmp_path)
    for i in (1, 2):
        b.selectSection(i)
        b.markLooksRight()
    new = copy.deepcopy(e.plan.sections)
    new[1].end_page += 1
    new[2].start_page += 1
    b.use_chapter_table(new)
    assert _seen(b, e) == [False, True, False, False]
    b.confirmReanalyse(e.uid)                       # the table left an edit, so it is asked first
    assert e.chapters_seen == []


def test_review_shows_feeds_and_keeps_the_ticks_and_cancel_puts_them_back(make_backend, tmp_path):  # noqa: F811
    b = make_backend(**NO_CHECKS)
    e = _book(b, tmp_path / "a.pdf")
    b.selectSection(2)
    b.markLooksRight()
    ed = b.partsVm
    ed.openFor(0)
    assert [r["mark"] for r in ed.chapters.rows] == ["", "", "seen"]
    ed.enter()
    assert [r["mark"] for r in ed.chapters.rows] == ["seen", "", "seen"]
    assert b._sections.rows[0]["looked"]
    ed.close()                                      # Done keeps them
    assert _seen(b, e) == [True, False, True]
    ed.openFor(1)
    ed.next()
    ed.cancel()                                     # nothing else changed: closes, ticks as they were
    assert not ed.isOpen and _seen(b, e) == [True, False, True] and not b._sections.rows[1]["looked"]
    ed.openFor(1)
    ed.next()
    ed.renameChapter("Other name", "")
    ed.cancel()
    ed.throwAway()
    assert _seen(b, e) == [True, False, True]
    ed.openFor(2)
    ed.next()                                       # past the last one: looked at, and closed
    assert not ed.isOpen
    b.selectSection(1)
    ed.openFor(1)
    ed.next()
    assert _seen(b, e) == [True, True, True]


def test_going_past_a_chapter_in_doubt_does_not_tick_it(make_backend, tmp_path):  # noqa: F811
    b = make_backend(**NO_CHECKS)
    e = _book(b, tmp_path / "a.pdf")
    _doubt(b, e, 0)
    ed = b.partsVm
    ed.openFor(0)
    ed.stepChapter(1)
    assert e.chapters_seen == []


def test_paper_books_count_papers(make_backend, tmp_path):  # noqa: F811
    b = make_backend(**NO_CHECKS)
    e = _four(b, tmp_path)
    e.plan.mode = BookMode.SAMPLE_PAPERS
    b._refresh_plan()
    assert b.chaptersSeenText == "0 of 4 papers looked at"


def test_the_ticks_are_kept_with_the_open_book(session, tmp_path):  # noqa: F811
    b = session(**NO_CHECKS)
    e = _four(b, tmp_path)
    b.selectSection(1)
    b.markLooksRight()
    assert b.keepOpenBooks()
    again = session(**NO_CHECKS)
    e2 = again._entries[0]
    assert e2.chapters_seen == e.chapters_seen and again._sections.rows[1]["looked"]


def test_a_book_kept_before_ticks_still_opens(session, tmp_path, monkeypatch):  # noqa: F811
    b = session(**NO_CHECKS)
    _four(b, tmp_path)
    monkeypatch.setattr(keepopen, "KEPT", tuple(k for k in keepopen.KEPT if k != "chapters_seen"))
    assert b.keepOpenBooks()
    monkeypatch.undo()
    again = session(**NO_CHECKS)
    assert again._entries[0].has_plan and again._entries[0].chapters_seen == []


def test_the_row_the_menu_and_the_count_on_screen(screen):  # noqa: F811
    s = screen(chapters=())
    b = s.b
    assert s.get("partsBar").property("visible") and not s.get("showAllParts").property("visible")
    assert s.get("chaptersSeen").property("text") == "0 of 3 chapters looked at"
    assert not _find(s.row(0), "rowTick").property("visible")
    menu, entry = s.get("chapterMenu"), s.get("chapterMenuLooksRight")

    def open_menu():
        QMetaObject.invokeMethod(menu, "open")
        QTest.qWait(200)

    open_menu()
    assert entry.property("text") == "Looks right" and entry.property("enabled")
    QMetaObject.invokeMethod(entry, "triggered")
    menu.setProperty("visible", False)
    QTest.qWait(200)
    assert _find(s.row(0), "rowTick").property("visible")
    assert s.get("chaptersSeen").property("text") == "1 of 3 chapters looked at"
    open_menu()
    assert entry.property("text") == "Not looked at yet"
    QMetaObject.invokeMethod(entry, "triggered")
    menu.setProperty("visible", False)
    QTest.qWait(200)
    assert not _find(s.row(0), "rowTick").property("visible")
    assert s.get("chaptersSeen").property("text") == "0 of 3 chapters looked at"


# ---------------------------------------------------------------- inspector's findings


def test_no_in_review_ticks_nothing_he_did_not_look_at(make_backend, tmp_path):  # noqa: F811
    b = make_backend(**NO_CHECKS)
    e = _four(b, tmp_path)
    _doubt(b, e, 1)
    _doubt(b, e, 3)
    ed = b.partsVm
    ed.openNeed(0)
    ed.answer(False)                                # joins the one before; Review leads on
    assert len(e.plan.sections) == 3 and ed.chapterIndex == 2
    assert _seen(b, e) == [False] * 3 and e.chapters_seen == []


def test_f8_leads_on_without_a_tick(make_backend, tmp_path):  # noqa: F811
    b = make_backend(**NO_CHECKS)
    e = _four(b, tmp_path)
    _doubt(b, e, 2)
    ed = b.partsVm
    ed.openFor(0)
    ed.nextQuestion()
    assert ed.chapterIndex == 2 and e.chapters_seen == []


def _possible_start(b, e):
    """Chapter 2 folded into chapter 1, and offered as a possible start."""
    second = e.plan.sections.pop(1)
    e.plan.sections[0].end_page = second.end_page
    e.plan.suggestions = [Suggestion(second.start_page, "Algebra")]
    b._refresh_plan()
    return next(r["needIndex"] for r in b._needs.rows if r["kind"] == "suggestion")


def test_yes_to_a_possible_start_on_its_card_ticks_the_new_chapter(make_backend, tmp_path):  # noqa: F811
    b = make_backend(**NO_CHECKS)
    e = _four(b, tmp_path)
    b.answerNeed(_possible_start(b, e), True)
    assert _seen(b, e) == [False, True, False, False]


def test_yes_to_a_possible_start_in_review_ticks_the_new_one_not_the_one_before(make_backend, tmp_path):  # noqa: F811
    b = make_backend(**NO_CHECKS)
    e = _four(b, tmp_path)
    _possible_start(b, e)
    _doubt(b, e, 2)
    i = next(r["needIndex"] for r in b._needs.rows if r["kind"] == "suggestion")
    ed = b.partsVm
    ed.openNeed(i)
    ed.answer(True)
    assert _seen(b, e) == [False, True, False, False]


def test_join_split_and_two_undos_keep_the_tick(make_backend, tmp_path):  # noqa: F811
    b = make_backend(**NO_CHECKS)
    e = _four(b, tmp_path)
    b.selectSection(1)
    b.markLooksRight()
    page = e.plan.sections[1].start_page
    b.mergeWithPrevious()
    b.selectSection(0)
    b.splitSectionAt(page)
    b.undoEdit()
    b.undoEdit()
    assert _seen(b, e) == [False, True, False, False]


def test_join_table_and_two_undos_keep_the_tick(make_backend, tmp_path):  # noqa: F811
    import copy
    b = make_backend(**NO_CHECKS)
    e = _four(b, tmp_path)
    b.selectSection(1)
    b.markLooksRight()
    table = copy.deepcopy(e.plan.sections)
    b.mergeWithPrevious()
    b.use_chapter_table(table)
    b.undoEdit()
    b.undoEdit()
    assert _seen(b, e) == [False, True, False, False]


def test_moving_on_in_review_draws_the_window_again_once(make_backend, tmp_path):  # noqa: F811
    b = make_backend(**NO_CHECKS)
    e = _book(b, tmp_path / "a.pdf")
    ed = b.partsVm
    ed.openFor(0)
    heavy, light = [], []
    b.stateChanged.connect(lambda: heavy.append(1))
    b.ticksChanged.connect(lambda: light.append(1))
    ed.stepChapter(1)
    assert b._sections.rows[0]["looked"] and e.chapters_seen
    assert not heavy and light                      # the tick alone does not have 60 values read again
