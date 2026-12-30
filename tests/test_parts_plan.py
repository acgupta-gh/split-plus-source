"""The whole-book parts plan (18 Dec 2026, his picks A of the parts naming audit).

(1) one screen naming each kind of part once for the whole book, with a cut tick; (2) the
trap: naming, moving or placing one part no longer turns the chapter's other guesses off;
(3) one list of part names; (4) export records from before still reopen the same.
Off-screen; nothing on his screen."""
import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtCore import QObject, Qt, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.export.exporter import _plan_jobs, chapter_parts  # noqa: E402
from splitplus.export.options import ExportOptions  # noqa: E402
from splitplus.library import corrections, learned  # noqa: E402
from splitplus.models import Certainty, SubKind, SubSection  # noqa: E402
from splitplus.subsections import partnames  # noqa: E402
from splitplus.ui.mock import build_mock_books, build_mock_library  # noqa: E402
from splitplus.ui.models import Backend, _keep_hand_parts  # noqa: E402
from splitplus.ui.settings import Settings  # noqa: E402
from tests.test_menus import _click, _find, _opened, _press  # noqa: E402
from tests.test_ui_wiring import qapp  # noqa: E402,F401


@pytest.fixture
def demo(qapp, tmp_path):  # noqa: F811
    """The demo books (5 parts in each of most chapters), Parts as files on."""
    b = Backend(build_mock_books(), demo=True, library=build_mock_library(), check_updates=False,
                settings_path=tmp_path / "settings.json")
    b.said = []
    b.message.connect(b.said.append)
    b.settings.subsection_files = True
    b.selectBook(0)
    yield b
    b.shutdown()


def _plan(b):
    return b._entry().plan


def _sub_files(plan, si, **opts):
    """The part files the real exporter would write for section si."""
    o = ExportOptions(**{"subsection_files": True, **opts})
    jobs = _plan_jobs(plan, o, "Book", __import__("pathlib").Path("C:/nowhere"))
    title = plan.sections[si].title
    return [j for j in jobs if j.kind == "subsection" and j.title.startswith(title)]


def _guess(s, short):
    return next(k for k, x in enumerate(s.subsections) if x.short == short)


def _book_state(plan):
    return [[(x.start_page, round(x.start_y, 4), x.title, x.short, x.kind.value, x.by_hand, x.cut, x.group)
             for x in s.subsections] + [s.hand_only, list(s.dropped_parts)] for s in plan.sections]


# ---------------------------------------------------------------- (2) the trap

def test_naming_one_guess_keeps_the_chapters_other_guesses_cutting(demo):
    b = demo
    plan = _plan(b)
    s = plan.sections[1]
    assert len(chapter_parts(s)) == 5 and len(_sub_files(plan, 1)) == 5
    ed = b.partsVm
    ed.openFor(1)
    ed.select(_guess(s, "MCQs"))
    ed.rename("MCQs")                     # he presses Enter on the name of one guess
    assert s.subsections[_guess(s, "MCQs")].by_hand
    assert len(chapter_parts(s)) == 5, "naming one part turned the other guesses off"
    assert len(_sub_files(plan, 1)) == 5
    numbered = [r for r in ed.parts.rows if r["n"]]
    assert len(numbered) == 5 and not [r for r in ed.parts.rows if r["guess"]]
    assert b._part_files_to_write(b._entry(), True) == sum(len(chapter_parts(x)) for x in plan.sections
                                                           if x.kind.value == "chapter" and len(chapter_parts(x)) >= 2)


def test_moving_or_keeping_one_guess_keeps_the_others_too(demo):
    b = demo
    plan = _plan(b)
    s = plan.sections[2]
    k = _guess(s, "Answers")
    s.subsections[k].by_hand = True        # as a move / keep / a line of his would
    assert len(chapter_parts(s)) == 5 and len(_sub_files(plan, 2)) == 5


def test_with_parts_as_files_off_only_his_lines_make_files(demo):
    b = demo
    plan = _plan(b)
    s = plan.sections[1]
    s.subsections[_guess(s, "MCQs")].by_hand = True
    assert len(_sub_files(plan, 1, subsection_files=False, drawn_parts=True)) == 2    # top + his line
    b.settings.subsection_files = False
    b.partsVm.openFor(1)
    assert [r["n"] for r in b.partsVm.parts.rows if r["n"]] == [1, 2, 3, 4, 5]    # as Ctrl+E writes them (24 Dec 2026)


def test_delete_drops_a_guess_and_a_new_search_does_not_bring_it_back(demo):
    b = demo
    plan = _plan(b)
    s = plan.sections[1]
    found = copy.deepcopy(plan.sections)            # what a part search finds again
    ed = b.partsVm
    ed.openFor(1)
    ed.select(_guess(s, "Answers"))
    ed.remove()
    assert len(chapter_parts(s)) == 4 and s.dropped_parts
    _keep_hand_parts(plan.sections, found)
    assert [x.short for x in found[1].subsections] == ["Theory", "Revision", "MCQs", "Short Answer"]
    assert len(found[2].subsections) == 5            # other chapters untouched
    b.undoEdit()                                     # Ctrl+Z: the line and its place back
    s = plan.sections[1]                             # (Undo puts back a copy of the chapters)
    assert len(chapter_parts(s)) == 5 and not s.dropped_parts


# ---------------------------------------------------------------- (3) one list of names

def test_one_list_of_names():
    for name in ("Assertion-Reason", "Missing Value", "Case-Based", "Exercises", "MCQs", "Very Short Answer"):
        assert name in partnames.STANDARD
    assert partnames.FIRST == partnames.STANDARD[:9]
    # the finder's own short names ARE the list
    from splitplus.subsections.headings import HEADINGS
    assert {h.short for h in HEADINGS} == set(partnames.STANDARD)
    assert partnames.standard("exercise") == "Exercises" and partnames.standard("Case Study") == "Case-Based"
    assert partnames.standard("Multiple Choice Questions") == "MCQs"
    assert partnames.standard("Ledger notes") == "Ledger notes"          # his own: as typed
    assert partnames.closest("Asserson Reasoning Question") == "Assertion-Reason"   # his 14 Dec typo
    assert partnames.closest("Worked examples") == ""
    assert partnames.matching("sh", partnames.STANDARD) == ["Short Answer", "Very Short Answer"]


def test_his_old_list_becomes_the_one_list_and_his_own_names_stay(tmp_path):
    s = Settings()
    s.part_names = "\n".join(partnames.OLD_DEFAULT)                  # the 2.4-2.12 default, never changed
    assert s.names() == list(partnames.FIRST)
    s.part_names = "Ledger\nexercise\nCase study\nLedger"
    assert s.names() == ["Ledger", "Exercises", "Case-Based"]


def test_picking_a_list_name_gives_its_kind_and_a_name_of_his_own_keeps_it(demo):
    b = demo
    s = _plan(b).sections[1]
    ed = b.partsVm
    ed.openFor(1)
    k = _guess(s, "Short Answer")
    ed.select(k)
    ed.rename("Ledger practice")              # his own name: still an exercises part
    x = s.subsections[k]
    assert (x.short, x.kind, partnames.key_of(x)) == ("Ledger practice", SubKind.EXERCISES, "Short Answer")
    ed.rename("mcq")                          # a list name, as the list writes it, with its kind
    assert (x.short, x.title, x.kind, x.group) == ("MCQs", "Multiple Choice Questions", SubKind.OBJECTIVE, "MCQs")
    assert ed.nameHint("Asserson Reasoning Question") == "Assertion-Reason"
    assert ed.nameHint("MCQs") == ""
    assert "Short Answer" in ed.nameChoices("short")


def test_part_files_get_the_short_standard_names(demo):
    plan = _plan(demo)
    names = [j.stem for j in _sub_files(plan, 1)]
    assert [n.rsplit(" - ", 1)[-1] for n in names] == ["Theory", "Revision", "MCQs", "Short Answer", "Answers"]


# ---------------------------------------------------------------- (1) the parts plan

def _rows(pp):
    return {r["key"]: r for r in pp.rows.rows}


def test_the_plan_lists_each_kind_once_with_its_chapters(demo):
    pp = demo.partsPlanVm
    pp.open()
    assert pp.isOpen
    rows = _rows(pp)
    chapters = [s for s in _plan(demo).sections if s.kind.value == "chapter" and s.subsections]
    assert list(rows) == ["Theory", "MCQs", "Short Answer", "Answers", "Revision"]      # the list's order
    assert rows["MCQs"]["found"] == f"in {len(chapters)} chapters" and rows["MCQs"]["cut"]
    assert not rows["Theory"]["canCut"]                 # it opens each chapter
    assert all(r["differ"] == 0 for r in rows.values())


def test_done_names_and_cuts_every_chapter_in_one_undo_step(demo):
    b = demo
    plan = _plan(b)
    before = _book_state(plan)
    pp = b.partsPlanVm
    pp.open()
    keys = [r["key"] for r in pp.rows.rows]
    pp.setName(keys.index("MCQs"), "Objective")       # a list name
    pp.setName(keys.index("Revision"), "Notes")        # his own
    pp.setCut(keys.index("Answers"), False)
    assert _book_state(plan) == before                # nothing changes before Done
    pp.done()
    assert not pp.isOpen
    for i, s in enumerate(plan.sections):
        if len(s.subsections) != 5:
            continue
        assert [x.short for x in s.subsections] == ["Theory", "Notes", "Objective", "Short Answer", "Answers"]
        assert len(chapter_parts(s)) == 4                    # Answers: a bookmark only
        assert len(_sub_files(plan, i)) == 4
        assert [partnames.key_of(x) for x in s.subsections] == ["Theory", "Revision", "MCQs", "Short Answer", "Answers"]
    pp.open()                                         # the rows keep their kinds
    rows = _rows(pp)
    assert rows["MCQs"]["name"] == "Objective" and not rows["Answers"]["cut"] and rows["Revision"]["name"] == "Notes"
    pp.close()
    b.undoEdit()                                      # ONE Ctrl+Z: all of it back
    assert _book_state(plan) == before


def test_cancel_puts_nothing_and_asks_when_rows_changed(demo):
    b = demo
    plan = _plan(b)
    before = _book_state(plan)
    pp = b.partsPlanVm
    asked = []
    pp.askFirst.connect(lambda kind, text: asked.append((kind, text)))
    pp.open()
    pp.cancel(False)                                  # nothing changed: closes, no question
    assert not pp.isOpen and not asked
    pp.open()
    pp.setCut(1, False)
    pp.cancel(False)
    assert pp.isOpen and asked and asked[-1][0] == "cancel" and "Throw away" in asked[-1][1]
    pp.cancel(True)
    assert not pp.isOpen and _book_state(plan) == before
    assert not b._undo.get(b._entry().uid)            # no Undo step was made


def test_chapters_that_differ_are_listed_and_can_follow(demo):
    b = demo
    plan = _plan(b)
    s1, s2 = plan.sections[1], plan.sections[2]
    ed = b.partsVm
    ed.openFor(1)
    ed.select(_guess(s1, "MCQs"))
    ed.rename("Objective Qs")                          # an exception, named in Review
    ed.close()
    s2.hand_only = True                                # only his lines cut there (an old export)
    pp = b.partsPlanVm
    pp.open()
    rows = _rows(pp)
    assert rows["MCQs"]["differ"] == 2 and "named “Objective Qs”" in rows["MCQs"]["differText"]
    assert "only your own lines cut there" in rows["Answers"]["differText"]
    keys = [r["key"] for r in pp.rows.rows]
    pp.setCut(keys.index("Revision"), False)           # guesses follow Done everywhere: no exception
    assert _rows(pp)["Revision"]["differ"] == 0
    pp.setCut(keys.index("Revision"), True)
    pp.setName(keys.index("MCQs"), "MCQ practice")
    pp.done()
    assert s1.subsections[_guess(s1, "Objective Qs")].by_hand        # his exception stays
    assert all(x.short == "MCQ practice" for s in plan.sections[3:] for x in s.subsections
               if partnames.key_of(x) == "MCQs")
    pp.open()
    keys = [r["key"] for r in pp.rows.rows]
    pp.setUseHere(keys.index("MCQs"), True)
    pp.setUseHere(keys.index("Answers"), True)
    pp.done()
    assert s1.subsections[2].short == "MCQ practice"
    assert not s2.hand_only and len(chapter_parts(s2)) == 3          # top, MCQs, Answers: the rest stay uncut
    assert [x.cut for x in s2.subsections] == [False, False, True, False, True]


def test_review_them_opens_review_on_the_chapter(demo):
    b = demo
    plan = _plan(b)
    plan.sections[3].hand_only = True
    pp = b.partsPlanVm
    pp.open()
    keys = [r["key"] for r in pp.rows.rows]
    pp.review(keys.index("Answers"))
    assert not pp.isOpen and b.partsVm.isOpen and b.partsVm.chapterIndex == 3


def test_new_guesses_take_the_plan(demo):
    b = demo
    plan = _plan(b)
    found = copy.deepcopy(plan.sections)
    pp = b.partsPlanVm
    pp.open()
    keys = [r["key"] for r in pp.rows.rows]
    pp.setName(keys.index("MCQs"), "MCQ practice")
    pp.setName(keys.index("Revision"), "mcq")       # a spelling of a list name: written as the list has it
    pp.setCut(keys.index("Answers"), False)
    pp.done()
    assert plan.sections[1].subsections[1].short == "MCQs"
    _keep_hand_parts(plan.sections, found)          # the part search answered again
    s = found[1]
    assert [x.short for x in s.subsections][1:3] == ["MCQs", "MCQ practice"] and not s.subsections[4].cut


# ---------------------------------------------------------------- (4) records reopen the same

def _record(tmp_path, plan, parts=None):
    corrections.record(plan.fingerprint, "Book", plan.page_count, corrections.starts_of(plan.sections),
                       corrections.starts_of(plan.sections), base=tmp_path,
                       hand_parts=corrections.hand_parts_of(plan.sections), parts=parts)
    return corrections.load(plan.fingerprint, tmp_path)


def _fresh(plan):
    """The book opened again: the engine's chapters (no parts yet), then the part search."""
    new = copy.deepcopy(plan)
    found = copy.deepcopy(plan.sections)
    for s in found:
        for x in s.subsections:
            x.by_hand, x.cut, x.group = False, True, ""
    for s in new.sections:
        s.subsections, s.hand_only, s.dropped_parts = [], False, []
    new.parts_rules = {}
    return new, found


def test_guesses_read_again_on_a_turned_page_take_the_plan(demo, monkeypatch):
    from splitplus.ui import turnedparts as tp
    plan = _plan(demo)
    pp = demo.partsPlanVm
    pp.open()
    keys = [r["key"] for r in pp.rows.rows]
    pp.setName(keys.index("MCQs"), "MCQ practice")
    pp.setCut(keys.index("Answers"), False)
    pp.done()
    s = plan.sections[1]
    mcq, ans = s.subsections[_guess(s, "MCQ practice")], s.subsections[_guess(s, "Answers")]
    # the turned pages are read again and the finder names the parts in its own words
    fresh = [SubSection(mcq.start_page, mcq.start_y, SubKind.OBJECTIVE, "Multiple Choice Questions",
                        Certainty.CHECK, "read again", "MCQs"),
             SubSection(ans.start_page, ans.start_y, SubKind.ANSWERS, "Answers", Certainty.CHECK, "read again", "Answers")]
    monkeypatch.setattr(tp.finder, "_parts_of", lambda sec, read: list(fresh))
    tp.merge(plan, {mcq.start_page: None, ans.start_page: None})
    got = {x.start_page: (x.short, x.cut) for x in plan.sections[1].subsections}
    assert got[mcq.start_page] == ("MCQ practice", True)
    assert got[ans.start_page] == ("Answers", False)


def test_an_old_record_with_his_lines_reopens_and_what_is_found_is_cut_too(demo, tmp_path):
    """Changed on purpose, 30 Dec 2026 (his "Drop the old rule"): until then only his lines cut here."""
    plan = _plan(demo)
    s = plan.sections[1]
    s.subsections.append(SubSection(s.start_page + 5, 0.4, SubKind.THEORY, "Ledger", Certainty.SURE, "", "Ledger",
                                     by_hand=True))
    s.subsections.sort(key=lambda x: (x.start_page, x.start_y))
    rec = _record(tmp_path, plan)                   # as 2.12 wrote it: no "parts"
    rec["sessions"][-1].pop("parts", None)
    new, found = _fresh(plan)
    learned.apply_same_book(new, rec)
    assert not new.sections[1].hand_only and not new.sections[2].hand_only
    _keep_hand_parts(new.sections, found, new.parts_rules)
    new.sections = found
    # 2.12 cut that chapter at his lines only (Theory and Ledger); now his line and what is found
    assert [p[4].label for p in chapter_parts(new.sections[1])] == \
        ["Theory", "Ledger", *[p[4].label for p in chapter_parts(new.sections[2])][1:]]
    assert len(chapter_parts(new.sections[2])) == 5


def test_a_new_record_reopens_with_the_plan_and_the_removed_lines(demo, tmp_path):
    b = demo
    plan = _plan(b)
    pp = b.partsPlanVm
    pp.open()
    keys = [r["key"] for r in pp.rows.rows]
    pp.setName(keys.index("MCQs"), "MCQ practice")
    pp.setCut(keys.index("Answers"), False)
    pp.done()
    ed = b.partsVm
    s = plan.sections[2]
    ed.openFor(2)
    ed.select(_guess(s, "Short Answer"))
    ed.remove()
    ed.select(_guess(s, "Revision"))
    ed.rename("Notes")
    ed.close()
    want = [[(p[0], round(p[1], 3), p[4].label if p[4] else "") for p in chapter_parts(x)] for x in plan.sections]
    rec = _record(tmp_path, plan, corrections.parts_of(plan.sections))
    new, found = _fresh(plan)
    learned.apply_same_book(new, rec)
    _keep_hand_parts(new.sections, found, new.parts_rules)
    new.sections = found
    assert [[(p[0], round(p[1], 3), p[4].label if p[4] else "") for p in chapter_parts(x)]
            for x in new.sections] == want


# ---------------------------------------------------------------- the window (EVERY SCREEN)

@pytest.fixture
def window(qapp, tmp_path):  # noqa: F811
    from splitplus.ui.app import create_engine
    problems = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)

    qInstallMessageHandler(handler)
    b = Backend(build_mock_books(), demo=True, library=build_mock_library(), check_updates=False,
                settings_path=tmp_path / "settings.json")
    b.settings.subsection_files = True
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    win.resize(1266, 689)
    b.selectBook(0)
    b.selectSection(1)
    QTest.qWait(250)
    yield win, b
    QTest.qWait(200)
    qInstallMessageHandler(None)
    b.shutdown()
    engine.deleteLater()
    assert [m for m in problems if "qml" in m.lower()] == []


def _dialog(win):
    return win.findChild(QObject, "partsPlanDialog")


def _item(win, name):
    d = _dialog(win)
    return (_find(d.property("contentItem"), name) or _find(d.property("footer"), name)
            or _find(d.property("header"), name))


def test_the_window_opens_from_the_ribbon_closes_by_cancel_and_esc(window):
    win, b = window
    _press(_find(win.contentItem(), "ribbonPartsPlan"))
    QTest.qWait(250)
    d = _dialog(win)
    assert d is not None and d.property("visible") and b.partsPlanVm.isOpen and not win.property("keysOn")
    assert _item(win, "partsPlanRow1") is not None and _item(win, "partsPlanCancel") is not None
    _press(_item(win, "partsPlanCancel"))                # (1) a button way out
    QTest.qWait(250)
    assert not d.property("visible") and not b.partsPlanVm.isOpen
    b.partsPlanVm.open()
    QTest.qWait(250)
    QTest.keyClick(win, Qt.Key.Key_Escape)                # Esc too
    QTest.qWait(250)
    assert not d.property("visible") and win.property("keysOn")


def test_the_window_asks_before_throwing_changes_away_and_done_is_one_undo(window):
    win, b = window
    plan = _plan(b)
    before = _book_state(plan)
    b.partsPlanVm.open()
    QTest.qWait(250)
    cut = _item(win, "partsPlanCut3")
    _click(win, cut, Qt.MouseButton.LeftButton)          # Answers: do not cut
    assert b.partsPlanVm.dirty
    QTest.keyClick(win, Qt.Key.Key_Escape)                # (5) asks first
    QTest.qWait(250)
    ask = win.findChild(QObject, "partsPlanAsk")
    assert ask.property("visible") and _dialog(win).property("visible")
    QMetaObject_reject(ask)
    QTest.qWait(250)
    assert _dialog(win).property("visible") and _book_state(plan) == before
    _press(_item(win, "partsPlanDone"))
    QTest.qWait(250)
    assert not _dialog(win).property("visible") and _book_state(plan) != before
    b.undoEdit()                                          # (3) one Ctrl+Z step
    assert _book_state(plan) == before


def test_right_click_on_a_row_offers_what_the_row_does(window):
    win, b = window
    b.partsPlanVm.open()
    QTest.qWait(250)
    _click(win, _item(win, "partsPlanRow1"), at=(400, 20))     # (4) right-click
    menu = _dialog(win).findChild(QObject, "partsPlanMenu")
    assert _opened(menu)
    _press(menu.findChild(QObject, "partsPlanMenuNoCut"))
    QTest.qWait(100)
    assert not _rows(b.partsPlanVm)["MCQs"]["cut"]
    b.partsPlanVm.cancel(True)


def test_the_name_box_offers_the_list_and_takes_the_near_name(window):
    win, b = window
    b.partsPlanVm.open()
    QTest.qWait(250)
    box = _item(win, "partsPlanName1")
    box.forceActiveFocus()
    box.setProperty("text", "Asserson Reasoning Question")
    box.textEdited.emit()
    QTest.qWait(100)
    assert box.property("choices")[box.property("pick")] == "Assertion-Reason"
    QTest.keyClick(win, Qt.Key.Key_Return)
    QTest.qWait(100)
    assert _rows(b.partsPlanVm)["MCQs"]["name"] == "Assertion-Reason"
    b.partsPlanVm.cancel(True)


def test_review_has_the_whole_list_uncut_and_a_way_to_the_plan(window):
    win, b = window
    b.partsVm.openFor(1)
    QTest.qWait(300)
    view = win.findChild(QObject, "reviewView")
    for n in range(1, 10):
        chip = _find(view, f"partName{n}")
        label = chip.property("contentItem")
        assert not label.property("truncated"), label.property("text")
    from PySide6.QtCore import QMetaObject
    QMetaObject.invokeMethod(win.findChild(QObject, "reviewMenuPartsPlan"), "click")   # More > Parts for the whole book
    QTest.qWait(250)
    assert b.partsPlanVm.isOpen and _dialog(win).property("visible")
    b.partsPlanVm.cancel(True)
    QTest.qWait(150)
    b.partsVm.close()


def QMetaObject_reject(dialog):
    from PySide6.QtCore import QMetaObject
    QMetaObject.invokeMethod(dialog, "reject")


# ------------------------------------------- the fresh review's findings (18 Dec 2026)

def _search_again(plan):
    """What a new part search finds: the same lines, as fresh guesses (cut, the finder's names)."""
    found = copy.deepcopy(plan.sections)
    for s in found:
        s.subsections = [x for x in s.subsections if not x.by_hand]
        for x in s.subsections:
            x.cut, x.group = True, ""
    _keep_hand_parts(plan.sections, found, plan.parts_rules)
    plan.sections[:] = found
    return found


def test_a_chapter_that_follows_keeps_its_uncut_kinds_after_a_new_search(demo):
    plan = _plan(demo)
    s2 = plan.sections[2]
    s2.hand_only = True                                  # only his lines cut there (an old export)
    pp = demo.partsPlanVm
    pp.open()
    keys = [r["key"] for r in pp.rows.rows]
    pp.setUseHere(keys.index("MCQs"), True)
    pp.done()
    assert len(chapter_parts(plan.sections[2])) == 2      # its top and MCQs
    _search_again(plan)
    assert len(chapter_parts(plan.sections[2])) == 2, "the other kinds started cutting again"
    assert len(chapter_parts(plan.sections[3])) == 5


def test_a_row_it_does_not_follow_leaves_a_his_lines_only_chapter_alone(demo):
    plan = _plan(demo)
    for s in plan.sections:                              # Short Answer is kept uncut in the book
        for x in s.subsections:
            if x.short == "Short Answer":
                x.cut = False
    s2 = plan.sections[2]
    s2.hand_only = True
    pp = demo.partsPlanVm
    pp.open()
    keys = [r["key"] for r in pp.rows.rows]
    assert not pp.rows.rows[keys.index("Short Answer")]["cut"]
    pp.setUseHere(keys.index("MCQs"), True)              # MCQs follows there (first row)...
    pp.setCut(keys.index("Short Answer"), True)          # ...Short Answer cut elsewhere, not followed there
    pp.done()
    assert not plan.sections[2].subsections[_guess(plan.sections[2], "Short Answer")].cut
    assert plan.sections[3].subsections[_guess(plan.sections[3], "Short Answer")].cut


def test_the_tick_comes_from_the_guesses_and_a_rename_leaves_cut_alone(demo):
    plan = _plan(demo)
    for i, s in enumerate(plan.sections):
        for x in s.subsections:
            if x.short == "Answers":
                x.cut = False
                x.by_hand = i != 1                       # his lines everywhere but chapter 1
    pp = demo.partsPlanVm
    pp.open()
    keys = [r["key"] for r in pp.rows.rows]
    assert not pp.rows.rows[keys.index("Answers")]["cut"]
    pp.setName(keys.index("Answers"), "Solutions")       # a new name only
    pp.done()
    s1 = plan.sections[1]
    x = s1.subsections[_guess(s1, "Solutions")]
    assert not x.cut, "renaming the row switched a do-not-cut part back on"


def test_removed_lines_and_his_lines_only_go_with_split_and_join(demo):
    b = demo
    plan = _plan(b)
    s1 = plan.sections[1]
    ed = b.partsVm
    ed.openFor(1)
    ed.select(_guess(s1, "Answers"))                     # p. 31
    ed.remove()
    ed.close()
    s1.hand_only = True
    b.selectSection(1)
    b.splitSectionAt(26)                                 # the second piece: pp. 26-32
    a, c = plan.sections[1], plan.sections[2]
    assert not a.dropped_parts and c.dropped_parts and c.dropped_parts[0][0] == 31
    assert a.hand_only and c.hand_only
    b.undoEdit()
    s1, s2 = plan.sections[1], plan.sections[2]
    s1.hand_only, s2.hand_only = True, False             # join one of his-lines-only with one that is not
    b.selectSection(1)
    b.mergeWithNext()
    j = plan.sections[1]
    assert not j.hand_only and j.dropped_parts
    mine = [x for x in j.subsections if x.start_page <= 32 and not partnames.at_top(j, x)]
    theirs = [x for x in j.subsections if x.start_page > 32 and x.start_page != s2.start_page]
    assert mine and not any(x.cut for x in mine)          # the first chapter's guesses: still not cut
    assert theirs and all(x.cut for x in theirs)          # the second's: still cut


def test_a_new_search_keeps_the_finders_own_title_when_the_name_is_unchanged():
    x = SubSection(5, 0.3, SubKind.OBJECTIVE, "M.C.Q. Practice Set", Certainty.CHECK, "read", "MCQs", group="MCQs")
    partnames.apply_rules([x], {"MCQs": {"title": "Multiple Choice Questions", "short": "MCQs", "cut": True}})
    assert (x.title, x.short) == ("M.C.Q. Practice Set", "MCQs")
    partnames.apply_rules([x], {"MCQs": {"title": "MCQ practice", "short": "MCQ practice", "cut": False}})
    assert (x.title, x.short, x.cut) == ("MCQ practice", "MCQ practice", False)


def test_review_them_after_a_refused_done_does_not_open_another_book(demo):
    b = demo
    pp = b.partsPlanVm
    s1 = _plan(b).sections[1]
    b.partsVm.openFor(1)
    b.partsVm.select(_guess(s1, "MCQs"))
    b.partsVm.rename("Objective Qs")                     # chapter 1 differs
    b.partsVm.close()
    pp.open()
    keys = [r["key"] for r in pp.rows.rows]
    pp.setCut(keys.index("Answers"), False)
    b.selectBook(1)                                      # another book in front
    pp.reviewWith(keys.index("MCQs"), "use")
    assert not b.partsVm.isOpen
