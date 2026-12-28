"""The 3-step bar over the chapter list (1 Check, 2 Export: two buttons since 2.9) and the one Output tab
that replaced Output + Files (2.8). Off-screen; nothing on his screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtCore import QMetaObject, QObject, QPointF, Qt, QtMsgType, qInstallMessageHandler  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import Certainty, FixKind, PageFix, SectionKind, SubKind, SubSection  # noqa: E402
from splitplus.quality.book import NeedsYou  # noqa: E402
from splitplus.ui import settings as ui_settings  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from splitplus.ui.settings import Settings  # noqa: E402
from tests.test_audit_fixes import _written  # noqa: E402
from tests.test_menus import _click, _find, _opened  # noqa: E402
from tests.test_ui_wiring import (_export, _sure_book, make_backend, own_appdata, qapp, ready,  # noqa: E402,F401
                                  wait_until)

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
# every setting the old Output and Files tabs held: each must still be on the new tab, once
SETTINGS = ("ribbonOutputFolder", "ribbonBesideBook", "outputFolderLabel", "cocFoldersCheck", "ribbonOpenOutput2",
            "openAfterExportCheck", "ifSplitCombo", "preset", "compression", "naming", "layout", "sizeCap",
            "frontMatterCheck", "bookmarksCheck", "subsectionFilesCheck", "indexFileCheck", "searchableTextCheck",
            "partFoldersCheck", "partLayout", "midPage")


def _book(b, path):
    e = _sure_book(b, path)
    assert wait_until(lambda: not e.parts_running)
    return e


def _three_parts(s, doubt=False):
    """Theory, MCQs (a guess when `doubt`), Answers: three files with Parts as files."""
    a = s.start_page
    s.subsections = [SubSection(a, 0.0, SubKind.THEORY, "Theory", Certainty.SURE, "", "Theory"),
                     SubSection(a + 1, 0.0, SubKind.OBJECTIVE, "MCQs", Certainty.CHECK if doubt else Certainty.SURE,
                                "heading read as 'MCQ'", "MCQs"),
                     SubSection(a + 3, 0.0, SubKind.ANSWERS, "Answers", Certainty.SURE, "", "Answers")]


# ---------------------------------------------------------------- the buttons' counts, against real exports

def _chapters_and_parts(folder):
    files = _written(folder)
    top = [p for p in files if p.parent == folder]
    return len(top), len(files) - len(top)


def test_the_part_count_is_what_the_export_writes(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    b.setSubsectionFiles(True)
    e = _book(b, tmp_path / "Physics.pdf")
    s = e.plan.sections
    _three_parts(s[0])
    s[1].subsections = [SubSection(s[1].start_page, 0.0, SubKind.THEORY, "Theory", Certainty.SURE, "", "Theory")]
    _three_parts(s[2])
    s[2].included = False                               # left out: neither it nor its parts
    b._refresh_plan()
    assert (b.exportChaptersText, b.exportPartsText) == ("Export chapters (2)", "Export chapters + parts (5)")
    assert b.exportLabel == "Export 5 PDFs" and b.partsChosen                      # one part alone is no part
    _export(b)
    assert _chapters_and_parts(tmp_path / "Physics") == (2, 3)


def test_lines_he_drew_are_counted_with_parts_off(make_backend, tmp_path):  # noqa: F811
    """From his first line on Ctrl+E writes what the blue button writes: every part the list shows
    (24 Dec 2026; before, only the chapters he drew in were cut, and only at his lines)."""
    b = make_backend()
    e = _book(b, tmp_path / "Physics.pdf")
    s = e.plan.sections
    _three_parts(s[0])                                   # guesses
    s[1].subsections = [SubSection(s[1].start_page + 2, 0.0, SubKind.OBJECTIVE, "MCQs", Certainty.SURE, "", "MCQs",
                                   by_hand=True)]
    b._refresh_plan()
    assert not b.subsectionFiles and b.partsChosen and b.exportLabel == "Export 8 PDFs"
    assert b.exportPartsText == "Export chapters + parts (8)"
    _export(b)
    assert _chapters_and_parts(tmp_path / "Physics") == (3, 5)


def _export_as(b, parts):
    done = []
    b.exportFinished.connect(lambda text, ok: done.append((text, ok)))
    b.exportAs(parts)
    assert wait_until(lambda: done and not b.exporting) and done[0][1], done


def test_export_chapters_writes_chapters_only(make_backend, tmp_path):  # noqa: F811
    """His two buttons: "Export chapters" leaves out even the parts he drew himself."""
    b = make_backend()
    b.setSubsectionFiles(True)
    e = _book(b, tmp_path / "Physics.pdf")
    s = e.plan.sections
    _three_parts(s[0])
    s[1].subsections = [SubSection(s[1].start_page + 2, 0.0, SubKind.OBJECTIVE, "MCQs", Certainty.SURE, "", "MCQs",
                                   by_hand=True)]
    b._refresh_plan()
    _export_as(b, False)
    assert _chapters_and_parts(tmp_path / "Physics") == (3, 0)
    assert not b.subsectionFiles and b.bookExportDone and b.exportedText == "Chapters exported"


def test_export_chapters_and_parts_writes_both(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path / "Physics.pdf")
    _three_parts(e.plan.sections[0])
    b._refresh_plan()
    assert not b.partsChosen and b.exportPartsText == "Export chapters + parts (6)" and b.canExportParts
    _export_as(b, True)
    assert _chapters_and_parts(tmp_path / "Physics") == (3, 3)
    assert b.subsectionFiles and b.exportedText == "Chapters and parts exported"     # the choice stays


def test_export_chapters_does_not_stop_at_a_line_it_does_not_cut(make_backend, tmp_path):  # noqa: F811
    """A drawn line that sits on print stops an export that cuts there, not one that does not."""
    b = make_backend()
    e = _book(b, tmp_path / "Physics.pdf")
    s = e.plan.sections[0]
    import pymupdf
    with pymupdf.open(e.plan.pdf_path) as d:
        page = d[s.start_page]
        w = page.get_text("words")[8]
        y = (w[1] + w[3]) / 2 / page.rect.height
    s.subsections = [SubSection(s.start_page + 1, y, SubKind.OBJECTIVE, "MCQs", Certainty.SURE, "", "MCQs", by_hand=True)]
    b._refresh_plan()
    done = []
    b.exportFinished.connect(lambda text, ok: done.append(ok))
    b.exportAs(True)
    assert wait_until(lambda: bool(done)) and done == [False]
    _export_as(b, False)
    assert _chapters_and_parts(tmp_path / "Physics") == (3, 0)


def test_a_refused_button_leaves_the_setting_alone(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path / "a.pdf")
    said = []
    b.message.connect(said.append)
    for s in e.plan.sections:
        s.included = False
    b._refresh_plan()
    b.exportAs(True)
    assert said[-1] == "No sections are ticked for export." and not b.subsectionFiles


def test_papers_are_saved_whole_and_have_nothing_to_choose(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    b.setSubsectionFiles(True)
    e = _book(b, tmp_path / "Papers.pdf")
    for i, s in enumerate(e.plan.sections):
        s.kind = SectionKind.SAMPLE_PAPER
        _three_parts(s)
    b._refresh_plan()
    assert not b.canMakeParts and not b.partsChosen and b.exportChaptersText == "Export papers (3)"
    _export(b)
    assert _chapters_and_parts(tmp_path / "Papers") == (3, 0)
    assert b.bookExportDone


def test_paper_and_scheme_words_follow_the_choice_of_files(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path / "Papers.pdf")
    p, m, x = e.plan.sections
    p.kind, p.paired_with, m.kind, m.paired_with = SectionKind.SAMPLE_PAPER, 1, SectionKind.MARKING_SCHEME, 0
    x.kind = SectionKind.SAMPLE_PAPER
    b._refresh_plan()
    assert b.exportChaptersText == "Export papers (3)"
    b.setLayout([i for i, (_, v) in enumerate(ui_settings.LAYOUT_CHOICES) if v.value == "combined"][0])
    assert b.exportChaptersText == "Export papers (2)"


# ---------------------------------------------------------------- the words, and when step 3 is ticked

def test_choosing_parts_says_how_many_questions_it_adds(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path / "a.pdf")
    _three_parts(e.plan.sections[0], doubt=True)
    e.plan.sections[1].certainty = Certainty.CHECK
    e.page_doubts = [NeedsYou(p, "Very faint page: it may be blank.") for p in (6, 7)]
    b._refresh_plan()
    assert (b.needsCount, b.questionsText) == (3, "1 chapter start, 2 pages")
    tip = b.exportPartsTip                                # said before he presses it
    assert tip.startswith("3 part files too") and "not sure of 1 part: they join" in tip
    b.setSubsectionFiles(True)
    assert b.needsCount == 4 and b.questionsText == "1 chapter start, 1 part, 2 pages"
    e.plan.sections[0].subsections = []
    e.parts_running = True
    assert b.canExportParts and b.exportPartsTip == "The parts are still being looked for."
    e.parts_running = False
    b._refresh_plan()
    assert not b.canExportParts and b.exportPartsTip.startswith("No parts found in this book.")
    assert b.exportPartsText == "Export chapters + parts"


def test_export_is_ticked_only_while_the_files_match_the_plan(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path / "a.pdf")
    _three_parts(e.plan.sections[0])
    b._refresh_plan()
    assert not b.bookExportDone
    _export(b)
    assert b.bookExportDone
    b.setSubsectionFiles(True)                            # the bar says what was written
    assert b.bookExportDone and b.exportedText == "Chapters exported"
    b.selectSection(1)
    b.nudgeStart(1)                                       # an edit since
    assert not b.bookExportDone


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
    e = _book(b, tmp_path / "a.pdf")
    _three_parts(e.plan.sections[0], doubt=True)
    e.plan.sections[1].certainty, e.plan.sections[1].why = Certainty.CHECK, "A heading suggests a start."
    e.plan.fixes = [PageFix(6, FixKind.ROTATE, 90, "Turned a quarter turn clockwise", True)]
    b._refresh_plan()
    QTest.qWait(150)
    yield win, b, e
    qInstallMessageHandler(None)
    engine.deleteLater()
    assert problems == []


def _bar(win, name):
    it = _find(win.findChild(QObject, "stepBar"), name)
    assert it is not None, name
    return it


def _by_text(item, text):
    for c in item.childItems():
        if c.isVisible() and c.property("text") == text and c.property("height") > 15:
            return c
        hit = _by_text(c, text)
        if hit is not None:
            return hit
    return None


def _tab(win, i):
    win.findChild(QObject, "ribbon").setProperty("current", i)
    QTest.qWait(80)


def test_every_step_is_a_door(window):
    win, b, e = window
    assert _bar(win, "stepQuestions").property("text") == "Questions: 1"
    _click(win, _bar(win, "stepQuestions"), LEFT)
    assert win.property("view") == 1 and b.selectedNeed == 0
    back = _find(win.contentItem(), "needsBack")           # a way out of step 1 with questions still open
    assert back.property("visible")
    _click(win, back, LEFT)
    assert win.property("view") == 0
    _click(win, _bar(win, "stepFixedLink"), LEFT)
    assert win.property("view") == 2
    win.setProperty("view", 0)
    QTest.qWait(50)
    ribbon = win.findChild(QObject, "ribbon")
    assert ribbon.property("current") == 0
    _click(win, _bar(win, "stepExportNote"), LEFT)         # where it goes: the Output tab
    assert ribbon.property("current") == 3


def test_the_facts_of_the_old_line_are_still_there(window):
    from tests.test_ui_wiring import _report
    win, b, e = window
    e.report, e.quality_done = _report(e.plan.pdf_path), True
    e.report.pages = [None] * 12
    b._checked_lines = lambda: []
    b._grid_rows = lambda x: []
    b._refresh_plan()
    QTest.qWait(80)
    assert _bar(win, "stepFixedLink").property("text") == "12 pages checked, 1 fixed"
    rescan = _bar(win, "stepRescanLink")
    assert rescan.property("visible") and rescan.property("text") == "Bad pages: 2"
    _click(win, rescan, LEFT)
    assert win.property("view") == 3
    win.setProperty("view", 0)
    e.quality_running, e.quality_progress = True, 0.4
    b.stateChanged.emit()
    QTest.qWait(50)
    assert _bar(win, "stepChecking").property("visible")
    assert _bar(win, "stepChecking").property("text") == "Checking pages 40%"
    e.plan.sections[1].certainty = Certainty.SURE           # no question left, but pages still being checked
    b._refresh_plan()
    QTest.qWait(50)
    assert _bar(win, "stepNothing").property("text") == "nothing so far" and not _bar(win, "step1Mark").property("done")
    e.quality_running = False
    b.stateChanged.emit()
    QTest.qWait(50)
    assert _bar(win, "stepNothing").property("text") == "no questions" and _bar(win, "step1Mark").property("done")


def test_the_blue_button_follows_parts_as_files(window):
    win, b, e = window
    tick = win.findChild(QObject, "subsectionFilesCheck")
    chapters, parts = _bar(win, "stepExport"), _bar(win, "stepExportParts")
    assert chapters.property("on") and not parts.property("on") and not tick.property("checked")
    asked = []
    b.confirmExport.connect(asked.append)
    _click(win, parts, LEFT)
    assert parts.property("on") and not chapters.property("on") and tick.property("checked")
    assert Settings.load(b._settings_path).subsection_files is True
    assert "1 chapter and 1 part are still in Questions" in asked[0] and not b.exporting
    assert _bar(win, "stepQuestions").property("text") == "Questions: 2"     # the bar says step 1 grew
    win.findChild(QObject, "confirmExportDialog").setProperty("visible", False)
    QTest.qWait(300)
    _tab(win, 3)
    _click(win, win.findChild(QObject, "ribbonMore"), LEFT)
    QTest.qWait(200)
    _click(win, tick, LEFT)                                 # the other place
    assert chapters.property("on") and not parts.property("on")
    assert Settings.load(b._settings_path).subsection_files is False


def test_questions_never_block_the_export(window):
    win, b, e = window
    asked = []
    b.confirmExport.connect(asked.append)
    button = _bar(win, "stepExport")
    assert button.property("enabled") and button.property("text") == "Export chapters (3)"
    _click(win, button, LEFT)
    assert len(asked) == 1 and "export anyway?" in asked[0] and not b.exporting
    win.findChild(QObject, "confirmExportDialog").setProperty("visible", False)
    QTest.qWait(300)
    for s in e.plan.sections:
        s.included = False
    b._refresh_plan()
    QTest.qWait(50)
    assert not button.property("enabled")                   # and when it cannot, the bar says why
    assert _bar(win, "stepExportNote").property("text") == "No sections are ticked for export."


def test_right_click_offers_what_the_buttons_do(window):
    win, b, e = window
    menu = win.findChild(QObject, "stepMenu")
    asked = []
    b.confirmExport.connect(asked.append)
    _click(win, _bar(win, "stepExportParts"))
    assert _opened(menu)
    assert win.findChild(QObject, "stepMenuChapters").property("text") == "Export chapters (3)"
    QMetaObject.invokeMethod(win.findChild(QObject, "stepMenuParts"), "click")
    QTest.qWait(250)
    assert b.subsectionFiles and len(asked) == 1
    win.findChild(QObject, "confirmExportDialog").setProperty("visible", False)
    QTest.qWait(300)
    _click(win, win.findChild(QObject, "stepBar"), at=(900, 10))
    assert _opened(menu)
    QMetaObject.invokeMethod(win.findChild(QObject, "stepMenuAnswer"), "click")
    QTest.qWait(250)
    assert win.property("view") == 1


def test_review_chapters_opens_review(window):
    win, b, e = window
    _click(win, _bar(win, "stepReview"), LEFT)
    assert b.partsEditor.isOpen and b.partsEditor.chapterIndex == 0
    b.partsEditor.close()


def test_nothing_left_in_needs_you_leads_on_to_step_2(window):
    win, b, e = window
    for s in e.plan.sections:
        s.certainty = Certainty.SURE
    b._refresh_plan()
    win.setProperty("view", 1)
    QTest.qWait(250)
    _click(win, _find(win.contentItem(), "needsNextStep"), LEFT)
    assert win.property("view") == 0 and _bar(win, "step1Mark").property("done")


def test_a_chapter_file_is_offered_its_parts_editor(qapp, make_backend, tmp_path):  # noqa: F811
    from tests.test_ui_wiring import make_book
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    win.resize(1266, 689)
    make_book(tmp_path / "Ch-03.pdf")
    b.addChapterFiles([str(tmp_path / "Ch-03.pdf")])
    e = b._entries[0]
    assert wait_until(lambda: ready(b, e) and not e.parts_running) and e.whole_file
    QTest.qWait(150)
    b.partsEditor.close()
    QTest.qWait(150)
    assert not b.partsEditor.isOpen
    assert not _bar(win, "stepExportParts").isVisible() and not _bar(win, "stepReview").isVisible()
    assert _bar(win, "stepExport").property("text") == "Export parts"
    assert not _bar(win, "stepExport").property("enabled")
    _click(win, _bar(win, "makeDrawParts"), LEFT)
    assert b.partsEditor.isOpen
    b.partsEditor.close()
    engine.deleteLater()


# ---------------------------------------------------------------- the one Output tab

def _tips(item, out):
    for c in item.childItems():
        tip = c.property("keyTip")
        if tip:
            out.append((tip, c.objectName()))
        else:
            _tips(c, out)
    return out


def test_every_setting_is_still_there_once(window):
    win, b, e = window
    assert win.findChild(QObject, "pane_files") is None
    pane, more = win.findChild(QObject, "pane_output"), win.findChild(QObject, "moreBody")
    for name in SETTINGS:
        assert sum(_find(x, name) is not None for x in (pane, more)) == 1, name


def test_no_key_tip_letter_is_used_twice(window):
    win, b, e = window
    tabs = [t.toVariant() if hasattr(t, "toVariant") else t
            for t in win.findChild(QObject, "ribbon").property("tabs").toVariant()]
    letters = [t["tip"] for t in tabs]
    assert len(tabs) == 5 and len(set(letters)) == 5
    for t in tabs:
        tips = _tips(win.findChild(QObject, "pane_" + t["key"]), [])
        if t["key"] == "output":
            tips += _tips(win.findChild(QObject, "moreBody"), [])
            assert len(tips) == 20                         # 19 settings (the folder's name is a label) + More
        used = [k for k, _ in tips]
        assert len(used) == len(set(used)), (t["key"], sorted(tips))


def test_the_output_tab_fits_his_window_and_the_smallest(window):
    win, b, e = window
    _tab(win, 3)
    pane = win.findChild(QObject, "pane_output")
    for size in ((1266, 689), (1100, 640)):
        win.resize(*size)
        QTest.qWait(120)
        more = win.findChild(QObject, "ribbonMore")
        right = more.mapToScene(QPointF(more.property("width"), 0)).x()
        assert right <= size[0] and pane.property("implicitWidth") <= size[0] - 208, (size, right)
        bar = win.findChild(QObject, "stepBar")
        note = _bar(win, "stepExport")
        assert note.mapToScene(QPointF(note.property("width"), 0)).x() <= bar.mapToScene(
            QPointF(bar.property("width"), 0)).x(), size


def test_the_front_of_the_output_tab_is_where_names_quality_and_size(window):
    """19 Dec 2026, his pick: what is seldom changed is under More, nothing is gone."""
    win, b, e = window
    front = {n for _, n in _tips(win.findChild(QObject, "pane_output"), [])}
    assert front == {"ribbonOutputFolder", "ribbonBesideBook", "ribbonOpenOutput2", "naming", "layout",
                     "preset", "compression", "sizeCap", "ribbonMore"}
    _tab(win, 3)
    win.resize(1100, 640)
    _click(win, win.findChild(QObject, "ribbonMore"), LEFT)
    QTest.qWait(200)
    more = win.findChild(QObject, "morePanel")
    assert more.property("x") >= 0 and more.property("x") + more.property("width") <= 1100


def test_more_opens_closes_and_saves(window):
    win, b, e = window
    _tab(win, 3)
    more, button = win.findChild(QObject, "morePanel"), win.findChild(QObject, "ribbonMore")
    _click(win, button, LEFT)
    QTest.qWait(200)
    assert more.property("visible")
    assert b.indexFile
    _click(win, win.findChild(QObject, "indexFileCheck"), LEFT)
    assert not b.indexFile and not Settings.load(b._settings_path).index_file and more.property("visible")
    # a drop-down inside it: choosing there leaves the panel open
    box = win.findChild(QObject, "ifSplitComboBox")
    _click(win, box, LEFT)
    QTest.qWait(250)
    row = _by_text(win.contentItem().parentItem() or win.contentItem(), "Replace files with the same name")
    _click(win, row, LEFT)
    QTest.qWait(250)
    assert b.ifSplitIndex == 2 and more.property("visible")
    _click(win, win.findChild(QObject, "moreClose"), LEFT)                # a button, not only a key
    QTest.qWait(250)
    assert not more.property("visible")
    _click(win, button, LEFT)
    QTest.qWait(300)
    assert more.property("visible")
    QTest.keyClick(win, Qt.Key.Key_Escape)
    QTest.qWait(300)
    assert not more.property("visible")
    _click(win, button, LEFT)
    QTest.qWait(300)
    assert more.property("visible")
    at = button.mapToScene(QPointF(20, 20)).toPoint()                     # its own button closes it too,
    QTest.mousePress(win, LEFT, Qt.KeyboardModifier.NoModifier, at)       # a slow click included
    QTest.qWait(500)
    QTest.mouseRelease(win, LEFT, Qt.KeyboardModifier.NoModifier, at)
    QTest.qWait(300)
    assert not more.property("visible")
    _click(win, button, LEFT)
    QTest.qWait(300)
    assert more.property("visible")


def test_key_tips_reach_inside_more(window):
    win, b, e = window
    tips, more = b.key_tips, win.findChild(QObject, "morePanel")
    assert b.bookmarks
    QTest.keyClick(win, Qt.Key.Key_Alt)
    QTest.keyClick(win, Qt.Key.Key_O)
    QTest.keyClick(win, Qt.Key.Key_V)
    QTest.qWait(250)
    assert more.property("visible") and tips.level == 2                   # its letters show at once
    QTest.keyClick(win, Qt.Key.Key_B)
    assert not b.bookmarks and tips.level == 0 and more.property("visible")
    QTest.keyClick(win, Qt.Key.Key_Escape)
    QTest.qWait(250)
    assert not more.property("visible")


def test_the_bar_opens_output_when_the_ribbon_is_folded(window):
    win, b, e = window
    b.setRibbonCollapsed(True)
    QTest.qWait(150)
    _click(win, _bar(win, "stepExportNote"), LEFT)
    QTest.qWait(250)
    assert win.findChild(QObject, "ribbonMore").isVisible()               # dropped over the page
    _click(win, win.findChild(QObject, "ribbonMore"), LEFT)
    QTest.qWait(300)
    more = win.findChild(QObject, "morePanel")
    assert more.property("visible")
    _click(win, win.findChild(QObject, "searchableTextCheck"), LEFT)
    assert b.searchableText
