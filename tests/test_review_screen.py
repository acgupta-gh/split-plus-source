"""Review (2.9): the one screen that goes through every chapter, with its questions and its
parts. Logic and window; off-screen, nothing on his screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import copy  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QMetaObject, QPointF, QObject, Qt, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import Certainty, FixKind, PageFix, SectionKind, SubKind, SubSection, Suggestion  # noqa: E402
from splitplus.quality.book import NeedsYou  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from tests.test_menus import _click, _find, _opened  # noqa: E402
from tests.test_ui_wiring import _sure_book, make_backend, own_appdata, qapp, wait_until  # noqa: E402,F401

LEFT = Qt.MouseButton.LeftButton


def _book(b, path):
    e = _sure_book(b, path)
    assert wait_until(lambda: not e.parts_running)
    return e


def _state(e):
    """The whole book as he sees it: what Cancel must put back."""
    return ([(s.start_page, s.end_page, s.title, s.number, s.included, s.certainty.value,
              [(x.start_page, round(x.start_y, 3), x.title, x.by_hand) for x in s.subsections]) for s in e.plan.sections],
            [(g.page, g.title) for g in e.plan.suggestions],
            sorted((f.page, f.kind.value, f.rotate_degrees) for f in e.plan.fixes if f.applied),
            [d.page for d in e.page_doubts])


# ---------------------------------------------------------------- through the book

def test_it_goes_through_every_chapter_and_ends(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path / "a.pdf")
    e.plan.sections[0].kind = SectionKind.FRONT_MATTER
    b._refresh_plan()
    said = []
    b.message.connect(said.append)
    ed = b.partsVm
    ed.openSelected()                                  # nothing picked: the first one after the front pages
    assert ed.chapterIndex == 1 and ed.positionText == "2 of 3" and ed.enterText == "next"
    ed.enter()
    assert ed.chapterIndex == 2 and ed.isLast and b.selectedSection == 2
    assert [r["mark"] for r in ed.chapters.rows] == ["", "seen", ""]
    assert [r["page"] for r in ed.pages.rows] == list(range(e.plan.sections[2].start_page, e.plan.sections[2].end_page + 1))
    ed.stepChapter(1)
    assert ed.chapterIndex == 2                        # there is no next one
    ed.enter()
    assert not ed.isOpen and said[-1] == "That was the last chapter. No questions are left: you can export."


def test_it_opens_on_the_chapter_picked(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    _book(b, tmp_path / "a.pdf")
    b.selectSection(2)
    b.partsVm.openSelected()
    assert b.partsVm.chapterIndex == 2


def test_a_paper_has_questions_but_no_parts(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path / "a.pdf")
    s = e.plan.sections[1]
    s.kind, s.certainty = SectionKind.SAMPLE_PAPER, Certainty.CHECK
    b._refresh_plan()
    said = []
    b.message.connect(said.append)
    ed = b.partsVm
    ed.openFor(1)
    assert not ed.canPart and ed.questionKind == "section"
    ed.place(s.start_page, 0.4)
    ed.select(-1)
    ed.step(1)
    ed.pickName(1)
    assert not s.subsections and ed.selectedKey == -2 and "Parts are for chapters" in said[0]
    ed.enter()
    assert s.certainty == Certainty.SURE and ed.chapterIndex == 1


# ---------------------------------------------------------------- Enter and Delete: one meaning at a time

def test_enter_keeps_the_guess_he_picked_before_it_answers(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path / "a.pdf")
    s = e.plan.sections[0]
    s.subsections = [SubSection(2, 0.5, SubKind.OBJECTIVE, "MCQs", Certainty.SURE, "", "MCQs")]
    s.certainty = Certainty.CHECK
    b._refresh_plan()
    ed = b.partsVm
    ed.openFor(0)
    assert ed.enterText == "yes"
    ed.select(0)
    assert ed.enterText == "guess"
    ed.enter()
    assert s.subsections[0].by_hand and s.certainty == Certainty.CHECK
    ed.enter()                                         # now the question
    assert s.certainty == Certainty.SURE and ed.enterText == "next"
    ed.drop()                                          # Delete: the line he has picked
    assert s.subsections == []
    ed.drop()                                          # nothing picked, nothing asked: nothing goes
    assert len(e.plan.sections) == 3


def test_a_question_about_a_part_picks_its_line(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    b.setSubsectionFiles(True)
    e = _book(b, tmp_path / "a.pdf")
    s = e.plan.sections[0]
    s.subsections = [SubSection(2, 0.0, SubKind.OBJECTIVE, "MCQs", Certainty.CHECK, "a heading", "MCQs"),
                     SubSection(3, 0.0, SubKind.EXERCISES, "Exercises", Certainty.CHECK, "a heading", "Exercises")]
    b._refresh_plan()
    ed = b.partsVm
    ed.openFor(0)
    assert ed.questionPos == "1 of 2" and ed.questionPage == 2 and ed.selectedKey == 0 and ed.enterText == "yes"
    ed.enter()
    assert s.subsections[0].certainty == Certainty.SURE and ed.questionPage == 3 and ed.selectedKey == 1
    ed.drop()                                          # Delete = No, same part
    assert [x.title for x in e.plan.sections[0].subsections] == ["MCQs"] and ed.questionText == ""


def test_next_question_goes_round_the_book(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path / "a.pdf")
    for i in (0, 2):
        e.plan.sections[i].certainty = Certainty.CHECK
    b._refresh_plan()
    ed = b.partsVm
    ed.openFor(0)
    assert ed.elsewhere == 1
    ed.nextQuestion()
    assert ed.chapterIndex == 2
    ed.nextQuestion()                                  # from the end back to the start
    assert ed.chapterIndex == 0


# ---------------------------------------------------------------- the chapter itself

def test_start_name_number_join_and_leaving_out(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path / "a.pdf")
    ed = b.partsVm
    ed.openFor(1)
    first = ed.firstPage
    ed.moveStart(1)
    assert ed.firstPage == first + 1 and e.plan.sections[0].end_page == first and ed.chapterIndex == 1
    ed.moveStart(-1)
    ed.renameChapter("Limits", "7")
    assert (ed.sectionTitle, ed.sectionNumber) == ("Limits", "7")
    assert ed.chapters.rows[1]["label"] == "7  Limits"
    ed.toggleIncluded()
    assert not ed.included and ed.chapters.rows[1]["mark"] == "out"
    ed.splitAt(first + 1)                              # a new chapter starts on its second page
    assert len(e.plan.sections) == 4 and e.plan.sections[2].start_page == first + 1
    b.undoEdit()
    ed.openFor(1)
    ed.joinWithPrevious()                              # it is gone: the one it joined is in front
    assert len(e.plan.sections) == 2 and ed.chapterIndex == 0 and ed.isOpen
    b.undoEdit()
    assert len(e.plan.sections) == 3 and ed.chapterIndex == 1 and ed.sectionTitle == "Limits"


# ---------------------------------------------------------------- Cancel: the whole book, one Undo step

def _busy_book(b, path):
    e = _book(b, path)
    s = e.plan.sections
    s[0].subsections = [SubSection(2, 0.5, SubKind.OBJECTIVE, "MCQs", Certainty.SURE, "", "MCQs")]
    s[1].certainty = Certainty.CHECK
    e.plan.suggestions = [Suggestion(s[0].start_page + 2, "Exercise", "chapter", "a heading that looks like a start")]
    e.plan.fixes = [PageFix(6, FixKind.ROTATE, 90, "Turned a quarter turn clockwise", True)]
    e.page_doubts = [NeedsYou(3, "Very faint page: it may be blank."),
                     NeedsYou(7, "It looks sideways.", PageFix(7, FixKind.ROTATE, 90, "Sideways", False))]
    b._refresh_plan()
    return e


def test_cancel_puts_the_whole_book_back_and_undo_brings_it_again(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _busy_book(b, tmp_path / "a.pdf")
    before = _state(e)
    ed = b.partsVm
    asked = []
    ed.askFirst.connect(lambda kind, text: asked.append((kind, text)))
    ed.openFor(0)
    assert ed.changeCount == 0
    ed.keepAll()                                       # chapter 1: a part line ...
    ed.renameChapter("Sets", "1")                      # ... its name ...
    while ed.questionCount:                            # ... its questions: the possible start, the faint page
        ed.answer(False)
    ed.turnPage(6, 90)
    ed.turnPage(2, 90)                                 # a page of it turned
    ed.next()                                          # chapter 2: its start is right, its page turned
    while ed.questionCount:
        ed.answer(True)
    ed.leavePageOut(8, True)
    after = _state(e)
    assert after != before and after[1] == [] and after[3] == []
    assert ed.changeCount >= 6
    ed.cancel()
    assert [a[0] for a in asked] == ["cancel"] and f"your {ed.changeCount} changes" in asked[0][1] and ed.isOpen
    ed.throwAway()
    assert not ed.isOpen and _state(e) == before
    assert b.undoText == "Undo throwing away your changes in Review"
    b.undoEdit()
    assert _state(e) == after


def test_cancel_leaves_what_the_checks_found_meanwhile(make_backend, tmp_path):  # noqa: F811
    """Page checks and the part search can finish while Review is open: that is not his doing."""
    b = make_backend()
    e = _book(b, tmp_path / "a.pdf")
    ed = b.partsVm
    ed.openFor(0)
    e.plan.sections[0].subsections = [SubSection(2, 0.5, SubKind.OBJECTIVE, "MCQs", Certainty.SURE, "", "MCQs")]
    from splitplus.ui import partanswer
    partanswer.into_copy(ed.kept_sections(e), e.plan.sections)    # as Backend._parts_done does
    e.plan.fixes.append(PageFix(6, FixKind.ROTATE, 90, "Turned a quarter turn clockwise", True))
    e.page_doubts.append(NeedsYou(7, "Very faint page: it may be blank."))
    b._refresh_plan()
    assert ed.changeCount == 0                         # Cancel closes without a question
    ed.place(3, 0.4)
    ed.throwAway()
    assert [(x.title, x.by_hand) for x in e.plan.sections[0].subsections] == [("MCQs", False)]
    assert b.pageTurns == {"6": 90} and [d.page for d in e.page_doubts] == [7]


def test_done_keeps_everything(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _busy_book(b, tmp_path / "a.pdf")
    ed = b.partsVm
    ed.openFor(0)
    ed.renameChapter("Sets", "1")
    now = copy.deepcopy(_state(e))
    ed.close()
    assert _state(e) == now and e.plan.sections[0].title == "Sets"


def test_not_while_its_book_is_being_exported(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path / "a.pdf")
    b._export_uid = e.uid
    b.partsVm.openFor(0)
    assert not b.partsVm.isOpen
    b._export_uid = 0


# ---------------------------------------------------------------- in the window

@pytest.fixture
def window(qapp, make_backend, tmp_path):  # noqa: F811
    problems: list[str] = []

    def handler(mode, ctx, msg):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            problems.append(msg)

    qInstallMessageHandler(handler)
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    win.resize(1266, 689)
    QTest.qWait(200)
    e = _busy_book(b, tmp_path / "a.pdf")
    QTest.qWait(150)
    yield win, b, e, win.findChild(QObject, "reviewView")
    QTest.qWait(300)                                   # pictures still loading finish first
    qInstallMessageHandler(None)
    engine.deleteLater()
    assert [m for m in problems if "qml" in m.lower()] == []


def test_f9_ctrl_p_and_the_bar_open_the_same_screen(window):
    win, b, e, view = window
    for key, mod in ((Qt.Key.Key_F9, Qt.KeyboardModifier.NoModifier), (Qt.Key.Key_P, Qt.KeyboardModifier.ControlModifier)):
        b.selectSection(2)
        QTest.keyClick(win, key, mod)
        QTest.qWait(120)
        assert view.property("visible") and b.partsVm.chapterIndex == 2 and not win.property("keysOn")
        QTest.keyClick(win, Qt.Key.Key_Escape)
        QTest.qWait(80)
        assert not view.property("visible") and win.property("keysOn")


def test_keys_and_clicks_through_the_chapters(window):
    win, b, e, view = window
    ed = b.partsVm
    ed.openFor(2)
    QTest.qWait(200)
    CTRL = Qt.KeyboardModifier.ControlModifier
    QTest.keyClick(win, Qt.Key.Key_Up, CTRL)
    assert ed.chapterIndex == 1
    QTest.keyClick(win, Qt.Key.Key_Down, CTRL)
    assert ed.chapterIndex == 2
    start = ed.firstPage
    QTest.keyClick(win, Qt.Key.Key_Right)              # the chapter starts a page later
    assert e.plan.sections[2].start_page == start + 1
    QTest.keyClick(win, Qt.Key.Key_Left)
    assert e.plan.sections[2].start_page == start
    QTest.qWait(100)
    _click(win, _find(view, "reviewChapter0"), LEFT, at=(100, 14))
    assert ed.chapterIndex == 0
    QTest.qWait(150)
    # its name, typed in the box at the top; Esc in the box keeps the old one
    box = win.findChild(QObject, "reviewTitle")
    QTest.keyClick(win, Qt.Key.Key_F2)
    QTest.qWait(50)
    assert box.property("activeFocus")
    box.setProperty("text", "Wrong")
    QTest.keyClick(win, Qt.Key.Key_Escape)
    QTest.qWait(50)
    assert ed.isOpen and box.property("text") == e.plan.sections[0].title != "Wrong"
    QTest.keyClick(win, Qt.Key.Key_F2)
    box.setProperty("text", "Sets")
    QTest.keyClick(win, Qt.Key.Key_Return)
    QTest.qWait(50)
    assert e.plan.sections[0].title == "Sets" and ed.chapterIndex == 0


def test_moving_to_another_chapter_saves_the_name_being_typed_on_its_own_chapter(window):
    win, b, e, view = window
    ed = b.partsVm
    ed.openFor(0)
    QTest.qWait(200)
    other = e.plan.sections[1].title
    QTest.keyClick(win, Qt.Key.Key_F2)
    QTest.qWait(50)
    win.findChild(QObject, "reviewTitle").setProperty("text", "Sets")
    _click(win, win.findChild(QObject, "reviewNext"), LEFT)
    QTest.qWait(50)
    assert ed.chapterIndex == 1 and [s.title for s in e.plan.sections[:2]] == ["Sets", other]


def test_the_question_bar_buttons_answer(window):
    win, b, e, view = window
    ed = b.partsVm
    ed.openFor(1)
    QTest.qWait(200)
    yes = win.findChild(QObject, "reviewAccept")
    assert yes.property("visible") and yes.property("text") == "Yes, it starts here  (Enter)"
    _click(win, yes, LEFT)
    QTest.qWait(100)
    assert e.plan.sections[1].certainty == Certainty.SURE and ed.questionKind == "page" and ed.questionPage == 7
    _click(win, yes, LEFT)                             # the sideways page: turn it
    QTest.qWait(100)
    assert b.pageTurns["7"] == 90 and ed.questionText == "" and not yes.property("visible")


def test_right_click_on_a_chapter_and_on_a_page(window):
    win, b, e, view = window
    ed = b.partsVm
    ed.openFor(0)
    QTest.qWait(200)
    _click(win, _find(view, "reviewChapter1"), at=(100, 14))
    menu = win.findChild(QObject, "reviewChapterMenu")
    assert _opened(menu) and ed.chapterIndex == 1      # what was clicked is in front: the menu acts on it
    QMetaObject.invokeMethod(win.findChild(QObject, "reviewMenuInclude"), "click")
    QTest.qWait(250)
    assert not e.plan.sections[1].included
    ed.openFor(0)
    QTest.qWait(200)
    page = win.findChild(QObject, "partsPageMenu")
    _click(win, _find(view, "partsClick3"), at=(60, 120))     # the page its first question is about
    assert _opened(page)
    QMetaObject.invokeMethod(win.findChild(QObject, "reviewMenuLeaveOut"), "click")
    QTest.qWait(250)
    assert any(f.page == 3 and f.kind == FixKind.DROP_BLANK and f.applied for f in e.plan.fixes)
    assert ed.pages.rows[2]["out"]


@pytest.mark.parametrize("size", [(1266, 689), (1100, 640)])
def test_everything_fits_the_window(window, size):
    win, b, e, view = window
    win.resize(*size)
    b.partsVm.openFor(1)
    b.partsVm.place(e.plan.sections[1].start_page + 1, 0.4)
    QTest.qWait(250)
    for name in ("reviewPosition", "reviewTitle", "partsUndo", "partsCancel", "partsDone", "reviewAccept", "reviewReject",
                 "reviewMore", "reviewPrevious", "reviewNext"):
        it = _find(view, name)
        assert it is not None and it.isVisible(), name
        at = it.mapToItem(view, 0, 0)
        assert at.x() >= 0 and at.y() >= 0 and at.x() + it.width() <= size[0] and at.y() + it.height() <= size[1], name
        assert it.width() >= it.property("implicitWidth") - 1 or name == "reviewTitle", name
    # the More menu opens inside the window too
    QMetaObject.invokeMethod(_find(view, "reviewMore"), "click")
    QTest.qWait(250)
    menu = win.findChild(QObject, "reviewMoreMenu")
    top = _find(view, "reviewMore").mapToScene(QPointF(0, 0)).y() + menu.property("y")    # the menu sits on the button
    assert menu.property("visible") and top >= 0 and top + menu.property("height") <= size[1]
