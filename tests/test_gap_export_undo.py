"""Two gaps of 2.15, fixed 25 Dec 2026.

"Export all ready" says the true reason when nothing is left to do, and what each export had to say
reaches the summary. An edit and its Undo is no change: Undo back to exactly what was exported is
exported again, and nothing that differs from the files ever counts as exported."""
import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import json  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QObject, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.export import ExportStatus  # noqa: E402
from splitplus.models import Certainty, FixKind, PageFix, SubKind, SubSection, Suggestion  # noqa: E402
from splitplus.quality.book import NeedsYou, QualityReport  # noqa: E402
from splitplus.ui import batchwords, bookstate  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from splitplus.ui.books import BookState  # noqa: E402
from splitplus.ui.models import _default_part_finder  # noqa: E402
from tests.test_open_books import session  # noqa: E402,F401
from tests.test_redo import _edits, _settled, book  # noqa: E402,F401
from tests.test_turned_parts import make_book as turned_book  # noqa: E402
from tests.test_ui_wiring import Backend, Library, _export, _sure_book, own_appdata, qapp, ready, wait_until  # noqa: E402,F401

OTHER = ["Probability", "Vectors", "Matrices"]
REAL = bool(os.environ.get("REAL_CHECKS"))     # the real page checks and part search: minutes on a busy PC


@pytest.fixture
def make_backend(qapp, tmp_path):  # noqa: F811
    """As in test_ui_wiring, with page checks and a part search that answer at once and find nothing."""
    made = []

    def make(**kw):
        quick = {} if REAL else {"inspector": lambda path, progress, cancel: QualityReport(path, 12),
                                 "part_finder": lambda path, plan, progress, cancel: plan}
        b = Backend(**{"settings_path": tmp_path / "settings.json", "check_updates": False,
                       "library": Library.open(tmp_path / "library.json"), "folder_opener": lambda folder: None,
                       **quick, **kw})
        made.append(b)
        return b
    yield make
    for b in made:
        b.shutdown()


@pytest.fixture
def exported(make_backend, tmp_path):  # noqa: F811
    """A book just exported, with all its checks done; every message is kept."""
    b = make_backend()
    b.setOpenAfterExport(False)
    b.said = []
    b.message.connect(b.said.append)
    e = _sure_book(b, tmp_path / "ABC.pdf", ["Sets", "Algebra", "Geometry", "Trigonometry"])
    _settled(b, e)
    _export(b)
    assert e.exported_to and not e.unexported
    return b, e


def _is_exported(b, e) -> bool:
    """What the whole window says, and that all of it says the same."""
    says = {not e.unexported, b.exportedCount == 1, b._book_export_done(), b.unexportedCount == 0,
            not b.unexportedText}
    assert len(says) == 1, says
    return says.pop()


def _again(b, e):
    """Analysed again; it was split before, so it waits for "Add anyway"."""
    b.confirmReanalyse(e.uid)
    assert wait_until(lambda: e.state == BookState.HELD)
    b.addAnyway()
    assert wait_until(lambda: ready(b, e))
    _settled(b, e)


def _rename(b, name, row=1):
    b.selectSection(row)
    b.renameSection(name, str(row + 1))


# ================================================================ gap 6: an edit and its Undo

def test_an_edit_undone_is_no_change_and_redone_is_one(exported):
    b, e = exported
    _rename(b, "Mine")
    assert not _is_exported(b, e)
    b.undoEdit()
    assert _is_exported(b, e)
    b.redoEdit()
    assert not _is_exported(b, e)
    b.undoEdit()
    assert _is_exported(b, e)
    asked = []
    b.removeAsked.connect(lambda uid, text: asked.append(text))
    b.askRemoveBook(0)
    assert not asked and not b._entries, "asked about changes that are not there"


def test_undo_past_the_export_is_a_change_and_redo_back_to_it_is_none(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "ABC.pdf")
    _settled(b, e)
    _rename(b, "First")
    _rename(b, "Second")
    _export(b)
    assert not e.unexported
    b.undoEdit()                                         # the files say "Second", the book "First"
    assert not _is_exported(b, e)
    b.undoEdit()
    assert not _is_exported(b, e)
    b.redoEdit()
    assert not _is_exported(b, e)
    b.redoEdit()
    assert _is_exported(b, e)
    b.undoEdit()
    _rename(b, "Third")                                  # another road from "First": the export is on neither
    assert not _is_exported(b, e)
    b.undoEdit()
    assert not _is_exported(b, e)
    b.undoEdit()
    assert not _is_exported(b, e)


def test_a_book_never_exported_has_nothing_to_lose_after_undo(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "ABC.pdf")
    _settled(b, e)
    _rename(b, "Mine")
    _rename(b, "Mine again", 2)
    asked = []
    b.removeAsked.connect(lambda uid, text: asked.append(text))
    b.askRemoveBook(0)
    assert "2 changes" in asked[-1]
    b.undoEdit()
    b.askRemoveBook(0)
    assert "1 change " in asked[-1]                      # (it said 3: the Undo was one more)
    b.undoEdit()
    assert b.unexportedCount == 0
    b.askRemoveBook(0)
    assert len(asked) == 2 and not b._entries


def test_every_kind_of_edit_walks_away_from_the_export_and_back(book):  # noqa: F811
    """Each kind of edit is a change, its Undo is none, over the whole walk back and forward."""
    b, e, tmp_path = book
    b.setOpenAfterExport(False)
    e.page_doubts, e.plan.sections[3].certainty = list(e.page_doubts), Certainty.CHECK
    edits = _edits(b, e, tmp_path)
    for name, do in edits[:12]:
        do()
        _settled(b, e)
    done = []
    b.exportFinished.connect(lambda text, ok: done.append(ok))
    b.exportNow()
    assert wait_until(lambda: done, 60) and done == [True]
    assert not e.unexported
    for name, do in edits[12:]:
        do()
        _settled(b, e)
        assert e.unexported, name
    after, before = len(edits) - 12, 12
    for turn in range(2):
        for n in range(1, after + before + 1):
            what = b.undoText
            b.undoEdit()
            _settled(b, e)
            assert e.unexported == (n != after), (turn, n, what)
        for n in range(1, after + before + 1):
            what = b.redoText
            b.redoEdit()
            _settled(b, e)
            assert e.unexported == (n != before), (turn, n, what)


def test_a_question_answered_and_a_start_dismissed_are_changes(exported):
    b, e = exported
    e.plan.suggestions = [Suggestion(6, "A possible start")]
    e.page_doubts = [NeedsYou(9, "page 9 may be sideways", PageFix(9, FixKind.ROTATE, 90, "sideways?"))]
    b._refresh_plan()
    b.dismissSuggestion(0)
    assert e.unexported
    b.undoEdit()
    assert not e.unexported and len(e.plan.suggestions) == 1
    b.dismissPageDoubt(0)
    assert e.unexported
    b.undoEdit()
    assert not e.unexported and len(e.page_doubts) == 1


def test_an_edit_that_was_refused_is_no_change(exported):
    b, e = exported
    b.selectSection(0)
    assert e.plan.sections[0].start_page == 1
    first = e.plan.sections[0]
    b._remember("moving the start")                      # what moveStartTo does when _nudge says no
    b._forget_last()
    assert e.plan.sections[0] is first and _is_exported(b, e)


def test_page_checks_that_come_between_edit_and_undo_keep_it_unexported(exported):
    """The checks put their fix into every kept step: going back is not going back to the files."""
    b, e = exported
    _rename(b, "Mine")
    b._quality_done(e, e.generation, QualityReport(
        e.plan.pdf_path, e.plan.page_count, fixes=[PageFix(5, FixKind.ROTATE, 180, "upside down")]), "")
    _settled(b, e)
    b.undoEdit()
    assert any(f.page == 5 and f.applied for f in e.plan.fixes)
    assert not _is_exported(b, e), "a page turned since the export, and it says exported"


def test_parts_found_between_edit_and_undo_keep_it_unexported(exported):
    b, e = exported
    _rename(b, "Mine")
    for secs in b._plan_copies(e):                       # what a part search does to every kept copy
        secs[1].subsections = [SubSection(secs[1].start_page + 1, 0.0, SubKind.OBJECTIVE, "MCQs")]
    b.undoEdit()
    assert e.plan.sections[1].subsections and not _is_exported(b, e)


def test_what_a_search_finds_after_the_undo_counts_too(exported):
    b, e = exported
    _rename(b, "Mine")
    b.undoEdit()
    assert _is_exported(b, e)
    e.plan.sections[1].subsections = [SubSection(e.plan.sections[1].start_page + 1, 0.0, SubKind.OBJECTIVE, "MCQs")]
    b._refresh_plan()                                    # as every search does when it has answered
    assert not _is_exported(b, e)


def test_a_page_turned_and_turned_back_is_exported_once_its_parts_are_read_again(make_backend, tmp_path):
    """Undo of a turn puts the page back at once; its part lines only when it has been read again."""
    b = make_backend(part_finder=_default_part_finder)
    b.setOpenAfterExport(False)
    (e,) = b.add_paths([turned_book(tmp_path / "ABC.pdf")])
    assert wait_until(lambda: ready(b, e))
    _settled(b, e)
    for s in e.plan.sections:
        s.certainty = Certainty.SURE
    e.page_doubts = []
    b._refresh_plan()
    was = [(x.start_page, x.start_y) for x in e.plan.sections[0].subsections]
    assert any(p == 3 for p, _y in was)
    _export(b)
    assert not e.unexported
    b.selectPage(3)
    b.turnPage(180)
    _settled(b, e)
    assert [(x.start_page, x.start_y) for x in e.plan.sections[0].subsections] != was
    b.undoEdit()
    if e.turns_checking:
        assert e.unexported, "its parts still stand where the turned page had them"
    _settled(b, e)
    assert [(x.start_page, x.start_y) for x in e.plan.sections[0].subsections] == was
    assert _is_exported(b, e)


def test_a_number_is_never_used_twice(exported):
    b, e = exported
    seen = {e.edits}
    for n in range(5):
        _rename(b, f"Name {n}")
        assert e.edits not in seen
        seen.add(e.edits)
        b.undoEdit()
        assert _is_exported(b, e)


def test_an_edit_made_while_the_export_writes(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "ABC.pdf")
    _settled(b, e)
    e.plan.suggestions = [Suggestion(6, "A possible start")]
    done = []
    b.exportFinished.connect(lambda text, ok: done.append(ok))
    b.exportNow()
    b.dismissSuggestion(0)                               # allowed while it writes
    assert b.exporting
    b.undoEdit()                                         # waits for the export
    assert wait_until(lambda: done, 60) and done == [True]
    assert not _is_exported(b, e)
    b.undoEdit()
    assert _is_exported(b, e)


def test_the_oldest_steps_gone_the_export_cannot_be_reached(exported):
    b, e = exported
    b.UNDO_DEPTH = 2
    for n in range(4):
        _rename(b, f"Name {n}")
    b.undoEdit()
    b.undoEdit()
    assert not b.undoText and not _is_exported(b, e)


def test_the_chapter_table_and_its_undo(exported):
    b, e = exported
    secs = copy.deepcopy(e.plan.sections)
    secs[1].title = "From the table"
    b.use_chapter_table(secs)
    _settled(b, e)
    assert not _is_exported(b, e)
    b.undoEdit()
    _settled(b, e)
    assert e.table_used is False and _is_exported(b, e)
    b.redoEdit()
    _settled(b, e)
    assert e.table_used and not _is_exported(b, e)


@pytest.mark.parametrize("meanwhile", ["a search lands", "an edit"])
def test_the_chapter_table_is_used_unless_the_plan_was_edited_meanwhile(exported, meanwhile):
    """What a part search finds while the table is open gives the book a new number, but is no edit."""
    b, e = exported
    _rename(b, "Other")
    b.undoEdit()
    _settled(b, e)
    assert _is_exported(b, e)
    t = b.chapterTable
    t.open()
    t.setName(1, "Typed")
    if meanwhile == "an edit":
        _rename(b, "Edited")
        assert not t.use() and "The plan changed while the table was open" in b.said[-1]
        return
    e.plan.sections[2].subsections.append(SubSection(e.plan.sections[2].start_page + 1, 0.0, SubKind.OBJECTIVE, "MCQs"))
    b._refresh_plan()
    assert e.unexported                                  # the files do not have that part
    assert t.use()
    _settled(b, e)
    assert e.plan.sections[1].title == "Typed"


def test_review_cancel_goes_back_to_what_was_exported(exported):
    b, e = exported
    v = b.partsVm
    v.openFor(1)
    v.place(e.plan.sections[1].start_page + 1, 0.0)
    _rename(b, "Mine")
    assert e.unexported
    v.throwAway()
    _settled(b, e)
    assert _is_exported(b, e)
    b.undoEdit()                                         # the changes thrown away are back
    _settled(b, e)
    assert e.plan.sections[1].title == "Mine" and not _is_exported(b, e)
    b.redoEdit()
    _settled(b, e)
    assert _is_exported(b, e)


@pytest.mark.parametrize("written", [True, False])
def test_review_cancel_after_a_page_was_moved_is_still_a_change(make_backend, tmp_path, written):
    """Review's Cancel leaves the page order as it is, so that is still a change, also when the
    book was never exported (there are no files to compare it with)."""
    b = make_backend()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "ABC.pdf", ["Sets", "Algebra", "Geometry", "Trigonometry"])
    _settled(b, e)
    if written:
        _export(b)
    v = b.partsVm
    v.openFor(1)
    _rename(b, "Mine")
    b.selectPage(e.plan.sections[1].start_page + 1)
    b.movePageBy(1)
    assert not e.plan.page_edits.empty
    v.throwAway()
    _settled(b, e)
    assert not e.plan.page_edits.empty and e.unexported


def test_undo_learned_and_its_undo(session, tmp_path):  # noqa: F811
    b = session()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "ABC.pdf")
    _settled(b, e)
    _rename(b, "My own name")
    _export(b)
    _again(b, e)
    assert e.learned is not None
    assert e.plan.sections[1].title == "My own name" and not e.unexported
    b.undoLearned()
    _settled(b, e)
    assert e.unexported and e.plan.sections[1].title != "My own name"
    b.undoEdit()
    _settled(b, e)
    assert not e.unexported and e.plan.sections[1].title == "My own name"


def test_analysed_again_after_an_export_starts_afresh(exported):
    b, e = exported
    _rename(b, "Mine")
    _again(b, e)
    assert e.exported_key == "" and not e.unexported
    _rename(b, "Mine")
    b.undoEdit()
    assert not e.unexported and b.exportedCount == 0     # nothing to lose, and no export of this plan


# ---- closing Split+ and opening it again

def test_the_exported_state_is_known_after_reopening(session, tmp_path):  # noqa: F811
    b = session()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "ABC.pdf")
    _settled(b, e)
    _export(b)
    _rename(b, "Mine")
    b.undoEdit()
    b.shutdown()
    row = json.loads((session.folder / "list.json").read_text(encoding="utf-8"))["books"][0]
    assert row["unfinished"] is False
    c = session()
    f = c._entries[0]
    assert _is_exported(c, f)
    _rename(c, "Mine")
    assert not _is_exported(c, f)
    c.undoEdit()
    assert _is_exported(c, f)


def test_a_book_kept_by_2_15_still_opens_and_is_never_wrongly_exported(session, tmp_path):  # noqa: F811
    b = session()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "ABC.pdf")
    _settled(b, e)
    _export(b)
    b.shutdown()
    files = [p for p in session.folder.rglob("*.json") if '"exported_key"' in p.read_text(encoding="utf-8")]
    assert files
    for p in files:                                      # 2.15 did not write these two
        d = json.loads(p.read_text(encoding="utf-8"))

        def strip(o):
            if isinstance(o, dict):
                if "~d" in o:
                    o["~d"] = [kv for kv in o["~d"] if kv[0] not in ("exported_key", "went_back")]
                for x in list(o.values()):
                    strip(x)
            elif isinstance(o, list):
                for x in o:
                    strip(x)
        strip(d)
        p.write_text(json.dumps(d), encoding="utf-8")
        assert '"exported_key"' not in p.read_text(encoding="utf-8")
    c = session()
    f = c._entries[0]
    assert _is_exported(c, f)                            # as it was left
    _rename(c, "Mine")
    c.undoEdit()
    assert not _is_exported(c, f)                        # what was exported is not known: the safe side
    _export_again(c)
    _rename(c, "Mine")
    c.undoEdit()
    assert _is_exported(c, f)


def _export_again(b):
    done = []
    b.exportFinished.connect(lambda text, ok: done.append(ok))
    b.exportReplace()
    assert wait_until(lambda: done, 60) and done == [True]


# ================================================================ gap 5: Export all ready

@pytest.fixture
def run(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    b.setOpenAfterExport(False)
    b.said, b.sums, b.singles = [], [], []
    b.message.connect(b.said.append)
    b.batchFinished.connect(b.sums.append)
    b.exportFinished.connect(lambda text, ok: b.singles.append(text))
    return b


def _go(b):
    b.sums.clear()
    b.said.clear()
    b.exportAllReady()
    assert wait_until(lambda: (b.sums or b.said) and not b._batch_running, 120)


def test_all_already_split_says_so_and_what_to_do(run, tmp_path):
    b = run
    _settled(b, _sure_book(b, tmp_path / "ABC.pdf"))
    _settled(b, _sure_book(b, tmp_path / "DEF.pdf", OTHER))
    _go(b)
    assert b.sums and b.sums[0].startswith("2 books exported")
    _go(b)
    assert not b.sums and len(b.said) == 1
    text = b.said[0]
    assert "2 books already split" in text and "ABC" in text and "DEF" in text
    assert "“Already split” on the Output tab" in text and "by itself" in text
    assert "question" not in text and "being read" not in text


def test_each_reason_is_said_once_with_its_books(run, tmp_path):
    b = run
    e1 = _sure_book(b, tmp_path / "ABC.pdf")
    e2 = _sure_book(b, tmp_path / "DEF.pdf", OTHER)
    e3 = _sure_book(b, tmp_path / "GHI.pdf", ["Light", "Sound", "Heat"])
    for e in (e1, e2, e3):
        _settled(b, e)
    e1.plan.sections[0].certainty = Certainty.CHECK
    for s in e2.plan.sections:
        s.included = False
    e3.parts_running = True
    b._refresh_plan()
    _go(b)
    text = b.said[0]
    assert "1 book still has questions (ABC)" in text
    assert "DEF: No sections are ticked for export." in text       # (it said: still has questions)
    assert "1 book still being read or checked (GHI)" in text
    assert "already split" not in text
    e3.parts_running = False


def test_reasons_of_books_that_are_not_read(run, tmp_path):
    b = run
    e = _sure_book(b, tmp_path / "ABC.pdf")
    _settled(b, e)
    for state, words in ((BookState.FAILED, "not read to the end"), (BookState.CANCELLED, "not read to the end"),
                         (BookState.QUEUED, "being read"), (BookState.HELD, "split already")):
        e.state = state
        _go(b)
        assert words in b.said[0] and "ABC" in b.said[0], state
    e.state = BookState.READY


def test_words_for_many_books_stay_short():
    text = batchwords.nothing_to_do([(f"B{n}", batchwords.SPLIT, "") for n in range(9)]
                                    + [("C1", batchwords.CHANGED, ""), ("D1", batchwords.LEARNED, "")])
    assert "9 books already split (B0, B1, B2 and 6 more)" in text and "B5" not in text
    assert "1 book with files you changed" in text and "learned from other books" in text
    assert batchwords.nothing_to_do([]) == "There is no book in the list to export."


def test_what_each_export_had_to_say_reaches_the_summary(run, tmp_path):
    b = run
    e1 = _sure_book(b, tmp_path / "ABC.pdf")
    e2 = _sure_book(b, tmp_path / "DEF.pdf", OTHER)
    for e in (e1, e2):
        _settled(b, e)
    real = b._export_done

    def told(uid, result):
        name = b.entry_by_uid(uid).name
        if name == "ABC":
            result.warnings[:] = ["first warning.", "second warning."]
        else:
            result.left_out = 2
            b._export_note = "These went to a new folder."
        real(uid, result)
    b._export_done = told
    _go(b)
    text = b.sums[0]
    for line in ("• ABC: first warning.", "• ABC: second warning.", "• DEF: 2 parts left out.",
                 "• DEF: These went to a new folder."):
        assert line in text, text
    assert not b.singles
    b._export_done = real
    b.setIfSplit(1)
    _go(b)
    assert "•" not in b.sums[0] and "\n" not in b.sums[0]           # said once, not again in the next run


def test_a_single_export_says_all_its_warnings(exported):
    b, e = exported
    texts = []
    b.exportFinished.connect(lambda text, ok: texts.append(text))

    def done(*warnings):
        b._export_done(e.uid, SimpleNamespace(status=ExportStatus.DONE, files=[1, 2], out_dir=None, removed=[],
                                              left_out=0, warnings=list(warnings)))
        return texts[-1]
    assert done() == "2 files written to ."
    assert done("only one.") == "2 files written to . Note: only one."      # word for word as before
    text = done("one.", "two.", "three.")
    assert "3 notes:" in text and all(f"\n• {w}" in text for w in ("one.", "two.", "three."))


def _height(item):
    return item.property("height")


def press_end(win, page):
    QTest.keyClick(win, Qt.Key.Key_End)
    QTest.qWait(30)
    return page.property("contentY")


def test_the_box_keeps_its_buttons_in_view_however_much_there_is_to_say(qapp, make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    try:
        win = engine.rootObjects()[0]
        win.setProperty("width", 1266)
        win.setProperty("height", 689)
        QTest.qWait(100)
        box, toast = win.findChild(QObject, "exportResultDialog"), win.findChild(QObject, "toast")
        area = box.findChild(QObject, "resultNotes")
        b.setOpenAfterExport(True)
        b.exportFinished.emit("2 files written. Note: only one.", True)
        QTest.qWait(200)
        assert toast.property("visible") and not box.property("visible")    # as before
        b.exportFinished.emit("2 files written.\n\n2 notes:\n• one\n• two", True)
        QTest.qWait(300)
        assert box.property("visible") and "• two" in box.property("text") and not area.property("visible")
        QTest.keyClick(win, Qt.Key.Key_Escape)
        assert wait_until(lambda: not box.property("visible"))
        b.batchFinished.emit("40 books exported.\n\nNotes:\n" + "\n".join(
            f"• ABC {n}: Some pages do not look quite as they do in the book." for n in range(40)))
        QTest.qWait(300)
        assert box.property("visible") and _height(box) <= 689 - 40
        assert box.property("text") == "40 books exported." and "ABC 39" in area.property("notes")
        assert area.property("contentHeight") > _height(area) == 260
        page, focus = area.property("contentItem"), win.activeFocusItem()
        end = area.property("contentHeight") - page.property("height")

        def press(key):
            QTest.keyClick(win, key)
            QTest.qWait(30)
            assert box.property("visible") and win.activeFocusItem() is focus     # no key moves the focus
            return page.property("contentY")
        assert press(Qt.Key.Key_Up) == 0
        assert press(Qt.Key.Key_Down) == 40 and press(Qt.Key.Key_PageDown) == 280
        assert press(Qt.Key.Key_PageUp) == 40 and press(Qt.Key.Key_Up) == 0
        assert end > 280 and abs(press(Qt.Key.Key_End) - end) < 1 and abs(press(Qt.Key.Key_Down) - end) < 1
        assert press(Qt.Key.Key_Home) == 0
        QTest.keyClick(win, Qt.Key.Key_Tab)                    # Tab still goes to the button
        QTest.qWait(30)
        assert win.activeFocusItem() is not focus
        assert abs(press_end(win, page) - end) < 1                     # ... and the keys still scroll from there
        shot = os.environ.get("SHOT")
        if shot:
            win.grabWindow().save(shot)
        QTest.keyClick(win, Qt.Key.Key_Escape)
        assert wait_until(lambda: not box.property("visible"))
        b.batchFinished.emit("1 book exported: ABC.")          # the long one leaves nothing behind
        QTest.qWait(200)
        assert box.property("text") == "1 book exported: ABC." and not area.property("visible")
        box.close()
    finally:
        for o in engine.rootObjects():
            o.close()
        engine.deleteLater()


def test_the_key_of_the_files_sees_what_the_files_hold(exported):
    b, e = exported
    was = bookstate.files_key(e.plan)
    assert bookstate.files_key(copy.deepcopy(e.plan)) == was
    e.plan.fixes.append(PageFix(3, FixKind.ROTATE, 90, "x", False))
    assert bookstate.files_key(e.plan) == was            # not applied: not in the files
    e.plan.fixes[-1].applied = True
    assert bookstate.files_key(e.plan) != was
