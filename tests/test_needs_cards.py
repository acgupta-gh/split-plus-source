"""Needs you as questions (12 Dec 2026): look-alikes are one question, each page a card with
Yes and No, one button answers them all as ONE Undo step; a click on a page shows it large.
Off-screen; nothing on his screen."""
import time
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtCore import QMetaObject, QObject, Qt, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import Certainty, FixKind, PageFix, SubKind, SubSection, Suggestion  # noqa: E402
from splitplus.quality.book import NeedsYou  # noqa: E402
from splitplus.ui import needs as words  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from splitplus.ui.listmodel import DictListModel  # noqa: E402
from splitplus.ui.screenshots import _pump  # noqa: E402
from tests.test_menus import _click, _find, _opened  # noqa: E402
from tests.test_ui_wiring import _sure_book, make_backend, own_appdata, qapp  # noqa: E402,F401

ONLY_LIST = ("Only the contents list (through the printed page numbers) points to page 8; no second sign (a contents "
             "entry, a bookmark or a heading on the page) confirms it.")
EARLIER = ("Page 7 before it may be where this section really begins: the contents list points there. "
           "Check which page is its first.")


def _doubts(e):
    """Every kind of question at once: two starts, a possible start, two sideways pages, a faint one."""
    s = e.plan.sections
    s[1].certainty, s[1].why = Certainty.CHECK, EARLIER.replace("7", str(s[1].start_page - 1))
    s[2].certainty, s[2].why = Certainty.CHECK, ONLY_LIST
    e.plan.suggestions = [Suggestion(3, "Revision", "chapter", "The contents list names it on printed page 3", "contents")]
    e.page_doubts = [NeedsYou(p, "Page is sideways; it probably needs a quarter turn clockwise, but please check.",
                              suggested=PageFix(p, FixKind.ROTATE, 90, "Turned a quarter turn clockwise", False))
                     for p in (2, 4)]
    e.page_doubts.append(NeedsYou(5, "Very faint page: it may be blank, or the print may be too light to read."))


def _groups(b):
    return {k: [(c["page"], c["name"]) for c in b.needCards(k).rows] for k in b.needGroups if b.needCards(k).rows}


# ---- the words ----------------------------------------------------------------------
@pytest.mark.parametrize("why, short", [
    (ONLY_LIST, "The contents list says so, but the page shows no clear heading."),
    ("Only a heading printed on the page points to page 251; no second sign (a contents entry) confirms it.",
     "It has a heading, but the contents list does not name it here."),
    (EARLIER, "It may really start on p. 7."),
    ("This section is only 2 pages long; a divider or part of a section may have been taken for a start.",
     "It would be only 2 p. long."),
    ("The section before it (page 583) is only 2 pages long, so one of the two may not be a start of its own.",
     "The one before it (p. 583) is very short, so this may be part of it."),
    ("starts part-way down page 9 (cut at 38% of the page): check the cut", "It starts part-way down, at the blue line."),
    ("Page is tilted about 7 degrees - too much to straighten safely.",
     "Tilted about 7°: too much to straighten by itself."),
    ("PDF page 8 looks like a second copy of PDF page 7.", "PDF page 8 looks like a second copy of PDF page 7."),
])
def test_reasons_in_a_few_plain_words(why, short):
    assert words.short_why(why) == short and len(short) <= 75


def test_every_reason_the_chapter_finder_gives_has_plain_words():
    from splitplus.engine import plan as P
    reasons = [f"Only {t} points to page 9; no second sign" for t in P.SIGNAL_TEXT.values()]
    reasons += [P.ANSWERS_WHY, P.PAGE_WHY.format(t="Cost", what="chapter")]
    s = P.Start(9, 0.0, families={}, kind=None, title="", number=None)
    for clues in ((), (P.Clue("contents", 0.5, "chapter", "Cost"),), (P.Clue("heading", 0.9, "chapter", "Cost"),),
                  (P.Clue("header", 0.5),)):
        s.clues = list(clues)
        s.families = {c.source: c.weight for c in clues}
        s.score = sum(s.families.values())
        cert, why = P._certainty(s)
        if cert == Certainty.CHECK:
            reasons.append(why)
    for why in reasons:
        assert words.short_why(why) != why, why


# ---- the answers --------------------------------------------------------------------
def test_look_alikes_are_one_question(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    _doubts(e)
    b._refresh_plan()
    s = e.plan.sections
    assert _groups(b) == {"start": [(s[1].start_page, s[1].title), (s[2].start_page, s[2].title)],
                          "missing": [(3, "Revision")], "turn": [(2, "Page 2"), (4, "Page 4")], "look": [(5, "Page 5")]}
    w = b.needWords
    assert w["start"]["question"] == "Does a new chapter start on each of these pages?"
    assert (w["start"]["all"], w["turn"]["all"], w["look"]["count"]) == ("Yes to all 2", "Yes, turn all 2", 1)


def test_one_answer_for_a_group_is_one_undo_step(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    _doubts(e)
    b._refresh_plan()
    before = _groups(b)
    for key in ("start", "missing", "turn", "look"):
        b.answerGroup(key)
        assert _groups(b) == {k: v for k, v in before.items() if k != key}, key
        if key == "turn":
            assert b.pageTurns == {"2": 90, "4": 90}
        if key == "missing":
            assert e.suggestions_dismissed == [3]
        b.undoEdit()
        assert _groups(b) == before and b.undoText == "" and b.pageTurns == {}, key
        assert e.suggestions_dismissed == []           # asked again: the old answer does not count
    for key in ("start", "missing", "turn", "look"):
        b.answerGroup(key)
    assert b.needsCount == 0 and len(e.plan.sections) == 3


def test_yes_and_no_on_one_card(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    _doubts(e)
    b._refresh_plan()
    start = e.plan.sections[2].start_page

    def at(page):
        return next(r["needIndex"] for r in b.needs.rows if r["page"] == page)
    b.answerNeed(at(start), False)                     # no: it joins the one before
    assert [s.start_page for s in e.plan.sections] != [] and start not in [s.start_page for s in e.plan.sections]
    b.undoEdit()
    b.answerNeed(at(start), True)
    assert e.plan.sections[2].certainty == Certainty.SURE
    b.answerNeed(at(3), False)                         # "no" to a possible start can be undone now
    assert e.plan.suggestions == []
    b.undoEdit()
    assert [g.page for g in e.plan.suggestions] == [3]
    b.answerNeed(at(3), True)
    assert 3 in [s.start_page for s in e.plan.sections]
    b.answerNeed(at(4), False)                         # leave the page as it is
    assert b.pageTurns == {} and [d.page for d in e.page_doubts] == [2, 5]


def test_it_starts_on_the_page_before(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    _doubts(e)
    b._refresh_plan()
    was = e.plan.sections[1].start_page
    card = b.needCards("start").rows[0]
    assert card["other"] == was - 1 and b.needCards("start").rows[1]["other"] == 0
    b.startElsewhere(card["needIndex"])
    s = e.plan.sections
    assert (s[1].start_page, s[0].end_page, s[1].certainty) == (was - 1, was - 2, Certainty.SURE)
    b.undoEdit()
    s = e.plan.sections
    assert (s[1].start_page, s[0].end_page, s[1].certainty) == (was, was - 1, Certainty.CHECK)


def test_no_is_not_offered_where_it_cannot_be_done(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    for s in e.plan.sections:
        s.certainty, s.why = Certainty.CHECK, ONLY_LIST
    b._refresh_plan()
    assert [c["canNo"] for c in b.needCards("start").rows] == [False, True, True]     # nothing before the first


def test_nothing_is_answered_while_the_book_is_being_exported(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    _doubts(e)
    b._refresh_plan()
    before, marks = _groups(b), [s.certainty for s in e.plan.sections]
    b._export_uid = e.uid
    for key in b.needGroups:
        b.answerGroup(key)
    for i in range(len(b.needs.rows)):
        b.answerNeed(i, True)
        b.answerNeed(i, False)
        b.startElsewhere(i)
        b.turnNeed(i, 90)
    assert _groups(b) == before and b.undoText == ""
    assert all(s.certainty == c for s, c in zip(e.plan.sections, marks))


def test_parts_are_not_asked_about_unless_they_become_files(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    e.plan.sections[0].subsections = [SubSection(1, 0.0, SubKind.THEORY, "Theory"),
                                      SubSection(2, 0.4, SubKind.OBJECTIVE, "MCQs", Certainty.CHECK, "heading read as 'MCO'"),
                                      SubSection(3, 0.2, SubKind.ANSWERS, "Answers", Certainty.CHECK, "heading read as 'ANSWRS'")]
    b.setSubsectionFiles(False)
    b._refresh_plan()
    assert b.needsCount == 0 and _groups(b) == {}
    b.setSubsectionFiles(True)
    b._refresh_plan()
    assert [p for p, _ in _groups(b)["part"]] == [2, 3] and b.needCards("part").rows[0]["startY"] == 0.4
    b.answerGroup("part")
    assert b.needsCount == 0 and len(e.plan.sections[0].subsections) == 3
    b.undoEdit()
    assert b.needsCount == 2


def test_cards_that_stay_are_kept():
    m = DictListModel(["key", "v"])
    resets, removed, added = [], [], []
    m.modelReset.connect(lambda: resets.append(1))
    m.rowsRemoved.connect(lambda _p, a, _b: removed.append(a))
    m.rowsInserted.connect(lambda _p, a, _b: added.append(a))
    m.update_rows([{"key": k, "v": 0} for k in "abcd"], "key")
    m.update_rows([{"key": k, "v": 1} for k in "acd"], "key")
    assert removed == [1] and resets == [1] and [r["v"] for r in m.rows] == [1, 1, 1]
    m.update_rows([{"key": k, "v": 1} for k in "abcd"], "key")
    assert resets == [1, 1]              # a row comes back: afresh, never inserted (test_listmodel_freeze.py)
    m.update_rows([{"key": k, "v": 1} for k in "dcba"], "key")
    assert resets == [1, 1, 1] and [r["key"] for r in m.rows] == list("dcba") and not added
    m.update_rows([], "key")
    assert m.count == 0


def test_undo_of_an_answer_does_not_move_the_screen(qapp, make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    win.resize(1266, 689)
    e = _sure_book(b, tmp_path / "a.pdf")
    e.page_doubts = [NeedsYou(p, "Very faint page: it may be blank, or the print may be too light to read.")
                     for p in range(1, 13)]
    b._refresh_plan()
    win.setProperty("view", 1)
    _pump(400)
    area = win.findChild(QObject, "needsPanel")
    area.setProperty("contentY", 500.0)
    _pump(150)
    assert area.property("contentY") == 500
    b.selectNeed(8)
    b.dismissDoubtHere()
    _pump(200)
    assert b.needsCount == 11 and area.property("contentY") == 500
    b.undoEdit()
    _pump(200)
    assert b.needsCount == 12 and area.property("contentY") == 500
    engine.deleteLater()


def test_a_page_found_nowhere_and_a_page_turned_either_way(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    e.plan.suggestions = [Suggestion(0, "Project Work", "chapter", "The contents list names it on printed page 9", "contents")]
    e.page_doubts = [NeedsYou(p, "Page is sideways, but it is not clear which way to turn it.") for p in (2, 4)]
    b._refresh_plan()
    assert _groups(b) == {"nopage": [(0, "Project Work")], "way": [(2, "Page 2"), (4, "Page 4")]}
    words = b.needWords
    assert "not found" in words["nopage"]["question"] and "missing here" not in words["nopage"]["question"]
    assert words["way"]["no"] == "Leave it" and words["way"]["yes"] == ""
    card = b.needCards("way").rows[0]
    assert not card["canYes"]
    b.turnNeed(card["needIndex"], 270)
    assert b.pageTurns == {"2": 270} and _groups(b)["way"] == [(4, "Page 4")]
    b.undoEdit()
    assert b.pageTurns == {} and len(_groups(b)["way"]) == 2
    b.answerGroup("way")
    assert "way" not in _groups(b) and b.pageTurns == {}
    e.plan.suggestions.append(Suggestion(3, "Revision", "chapter", "The contents list names it", "contents"))
    b._refresh_plan()
    b.answerGroup("nopage")
    assert _groups(b) == {"missing": [(3, "Revision")]}      # only the one that was asked about goes
    b.undoEdit()
    assert set(_groups(b)) == {"missing", "nopage"}


def test_a_turn_counts_from_the_page_as_it_is_shown(make_backend, tmp_path):  # noqa: F811
    """A question shows the page turned the suggested way: upside down then means half a turn from that."""
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    for press, saved in ((180, {"2": 270}), (90, {"2": 180}), (270, {})):
        _doubts(e)
        e.page_doubts = e.page_doubts[:1]
        e.plan.suggestions = []
        b._refresh_plan()
        b.selectNeed(next(r["needIndex"] for r in b.needs.rows if r["kind"] == "page"))
        b.reviewTurn(press)
        assert b.pageTurns == saved and e.page_doubts == [], press
        b.undoEdit()
        assert b.pageTurns == {} and len(e.page_doubts) == 1


def test_two_questions_about_one_page_are_answered_one_by_one(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    e.page_doubts = [NeedsYou(2, "Page is tilted about 7 degrees - too much to straighten safely."),
                     NeedsYou(2, "Page is sideways; it probably needs a quarter turn clockwise, but please check.",
                              suggested=PageFix(2, FixKind.ROTATE, 90, "Turned a quarter turn clockwise", False))]
    b._refresh_plan()
    b.answerNeed(b.needCards("turn").rows[0]["needIndex"], True)      # the second of the two
    assert b.pageTurns == {"2": 90} and list(_groups(b)) == ["look"]
    b.undoEdit()
    b.answerNeed(b.needCards("look").rows[0]["needIndex"], False)
    assert list(_groups(b)) == ["turn"]
    b.undoEdit()
    assert set(_groups(b)) == {"turn", "look"}                 # the one answered is asked again
    b.answerNeed(b.needCards("turn").rows[0]["needIndex"], True)
    assert b.pageTurns == {"2": 90}


def test_yes_to_a_start_that_is_there_already_is_an_undo_step(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    page = e.plan.sections[1].start_page
    e.plan.suggestions = [Suggestion(page, "Revision", "chapter", "The contents list names it", "contents")]
    b._refresh_plan()
    n = len(e.plan.sections)
    b.answerNeed(0, True)
    assert b.needsCount == 0 and len(e.plan.sections) == n
    b.undoEdit()
    assert _groups(b) == {"missing": [(page, "Revision")]}


def test_review_draws_the_line_it_talks_about(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    s = e.plan.sections
    s[1].start_y, s[1].certainty, s[1].why = 0.38, Certainty.CHECK, f"starts part-way down page {s[1].start_page}"
    s[0].end_page, s[0].end_y = s[1].start_page, 0.38
    s[2].certainty, s[2].why = Certainty.CHECK, ONLY_LIST
    b._refresh_plan()
    b.reviewNeed(0)
    ed = b.partsVm                                       # the chapter begins at that line on its first page
    assert [r["fromY"] for r in ed.pages.rows][0] == 0.38 and ed.questionPage == s[1].start_page
    ed.nextQuestion()
    assert [r["fromY"] for r in ed.pages.rows][0] == 0 and ed.chapterIndex == 2
    ed.close()
    b.selectSection(2)                                   # the chapter's own panel: the same few words
    assert b.sectionShort == "The contents list says so, but the page shows no clear heading."
    assert b.sectionWhy == ONLY_LIST


# ---- in the window ----------------------------------------------------------------------
def test_cards_in_the_window(qapp, make_backend, tmp_path):  # noqa: F811
    problems: list[str] = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)

    qInstallMessageHandler(handler)
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        win.resize(1266, 689)
        QTest.qWait(200)
        e = _sure_book(b, tmp_path / "a.pdf")
        _doubts(e)
        b._refresh_plan()
        QTest.keyClick(win, Qt.Key.Key_3, Qt.KeyboardModifier.ControlModifier)   # Needs you (2.10: Ctrl+3)
        QTest.qWait(250)
        area = win.findChild(QObject, "needsPanel")
        starts = _find(area, "needGroup_start")
        card = _find(starts, "needCard_1")
        assert card.property("height") < 360 and card.property("width") < 360      # more than one fits
        _click(win, _find(card, "needYes"), Qt.MouseButton.LeftButton)
        assert e.plan.sections[2].certainty == Certainty.SURE and not b.partsVm.isOpen
        QTest.qWait(450)
        _click(win, _find(starts, "needOther"), Qt.MouseButton.LeftButton)
        assert "start" not in _groups(b) and not starts.property("visible")
        b.undoEdit()
        b.undoEdit()
        QTest.qWait(450)
        _click(win, _find(starts, "needAnswerAll"), Qt.MouseButton.LeftButton)
        assert "start" not in _groups(b) and len(b.needs.rows) == 4
        _click(win, win.findChild(QObject, "undoButton"), Qt.MouseButton.LeftButton)
        assert len(_groups(b)["start"]) == 2
        QTest.qWait(100)

        # the second half of a double click is not an answer for the card that slid in
        QTest.qWait(450)
        no = _find(_find(starts, "needCard_0"), "needNo")
        spot = no.mapToItem(win.contentItem(), no.width() / 2, no.height() / 2).toPoint()
        QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
        QTest.qWait(120)
        QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
        assert len(_groups(b)["start"]) == 1
        b.undoEdit()
        assert len(_groups(b)["start"]) == 2
        QTest.qWait(450)

        # ... also when the answer itself takes longer than the guard (a slow PC): counted from its end
        select = b.selectNeed
        b.selectNeed = lambda i: (time.sleep(0.5), select(i))
        QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
        QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, spot)
        b.selectNeed = select
        assert len(_groups(b)["start"]) == 1
        b.undoEdit()
        QTest.qWait(450)

        # right-click: the same two answers
        _click(win, _find(_find(starts, "needCard_1"), "needCardPicture"))
        assert _opened(win.findChild(QObject, "sectionNeedMenu")) and b.selectedNeed == 1
        QTest.keyClick(win, Qt.Key.Key_Escape)
        QTest.qWait(250)

        # a click on the picture: that page large, the same question, a turn of his own answers it
        b.answerGroup("start")
        b.answerGroup("missing")
        QTest.qWait(100)
        turn = _find(area, "needGroup_turn")
        _click(win, _find(turn, "needCardPicture"), Qt.MouseButton.LeftButton)
        assert b.partsVm.isOpen and b.needPage == 2 and b.partsVm.questionText == "Is this page the right way up now?"
        QTest.qWait(150)
        # Turn upside down now lives in Review's More menu (same name, same one Undo step)
        QMetaObject.invokeMethod(_find(win.findChild(QObject, "reviewView"), "reviewMore"), "click")
        QTest.qWait(200)
        QMetaObject.invokeMethod(win.findChild(QObject, "needTurn180"), "click")
        QTest.qWait(200)
        assert b.pageTurns == {"2": 270} and b.needPage == 4 and b.partsVm.isOpen      # 180 from the turn shown (90)
        QTest.keyClick(win, Qt.Key.Key_Escape)
        assert not b.partsVm.isOpen and win.property("view") == 1
        assert not [m for m in problems if "qml" in m.lower()], problems
    finally:
        qInstallMessageHandler(None)
        _pump(400)           # the pictures still loading finish first (they need Python's lock)
        win.close()
        engine.deleteLater()
