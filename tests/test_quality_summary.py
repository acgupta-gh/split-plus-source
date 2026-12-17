"""What the page checks did, said in plain words (12 Dec 2026: "quality control seems to do
nothing"): each check has a line, and pages left alone say why."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from PySide6.QtCore import QObject, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import FixKind, PageFix  # noqa: E402
from splitplus.quality.book import QualityReport, RescanItem  # noqa: E402
from splitplus.quality.page import PageMetrics  # noqa: E402
from splitplus.quality.summary import checked  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from splitplus.ui.screenshots import _pump  # noqa: E402
from tests.test_menus import _click  # noqa: E402
from tests.test_ui_wiring import _sure_book, make_backend, own_appdata, qapp  # noqa: E402,F401


def _page(no: int, text: int, **kw) -> PageMetrics:
    m = PageMetrics(page=no)
    m.text_chars, m.has_images, m.scanned, m.paper, m.ink = text, True, True, 250, 0.05
    m.lines_up, m.lines_down = 10, 10
    for k, v in kw.items():
        setattr(m, k, v)
    return m


def _report(pages, labels=True, **kw) -> QualityReport:
    r = QualityReport("x.pdf", len(pages), pages=pages, **kw)
    r.page_labels = [str(m.page) if labels else "" for m in pages]
    return r


def _by(lines):
    return {x["title"]: (x["text"], x["tone"]) for x in lines}


def test_a_searchable_scan_says_why_it_was_left_alone():
    pages = [_page(i, 900) for i in range(1, 11)]
    pages[3].skew_deg, pages[3].gain_h = 1.4, 1.2        # tilted
    pages[6].border = 0.02                               # dark edge
    lines = _by(checked(_report(pages), []))
    text, tone = lines["Tilted or dirty scans"]
    assert tone == "left" and text.startswith("10 pages left exactly as scanned: they carry searchable text")
    assert "2 of them look a little tilted, grey or dark-edged: p. 4, 7." in text
    text, tone = _by(checked(_report([_page(i, 900) for i in range(1, 11)]), []))["Tilted or dirty scans"]
    assert text.endswith("None of them looks tilted, grey or dark-edged.") and tone == "left"
    assert lines["Blank pages"] == ("None found.", "clean")
    assert lines["Missing or double pages"] == ("None found.", "clean")


def test_a_typeset_book_is_not_called_a_scan():
    lines = _by(checked(_report([_page(i, 900, has_images=False, scanned=False) for i in range(1, 6)]), []))
    assert lines["Tilted or dirty scans"] == ("None found.", "clean")


def test_a_picture_only_scan_is_not_said_to_carry_text():
    lines = _by(checked(_report([_page(i, 0) for i in range(1, 11)]), []))
    assert lines["Tilted or dirty scans"] == ("None found.", "clean")


def test_fixes_are_counted_as_they_stand_now():
    fixes = [PageFix(3, FixKind.DROP_BLANK), PageFix(5, FixKind.ROTATE, 90), PageFix(6, FixKind.ROTATE, 90, "", False)]
    fixes += [PageFix(p, FixKind.CLEAN) for p in range(10, 20)]
    for f in fixes:
        f.applied = f.page != 6                          # he undid that one
    lines = _by(checked(_report([_page(i, 0) for i in range(1, 21)]), fixes, asked=2))
    assert lines["Blank pages"] == ("1 page left out: p. 3", "done")
    assert lines["Sideways or upside-down pages"] == ("1 page turned: p. 5", "done")
    assert lines["Tilted or dirty scans"][0] == "10 pages straightened or cleaned: p. 10, 11, 12, 13, 14, 15 and 4 more"
    assert lines["Not sure"][1] == "look"


def test_bad_pages_and_missing_numbers():
    rescan = [RescanItem(7, "7", "Text cut off at the left edge"), RescanItem(9, "9", "Printed pages 10-11 are missing")]
    lines = _by(checked(_report([_page(i, 0) for i in range(1, 21)], rescan=rescan), []))
    assert lines["Blurred, faint or cut-off pages"] == ("1 page worth scanning again: p. 7", "look")
    assert lines["Missing or double pages"] == ("1 place to look at: p. 9", "look")
    lines = _by(checked(_report([_page(i, 0) for i in range(1, 21)], labels=False), []))
    assert "could not be checked" in lines["Missing or double pages"][0] and lines["Missing or double pages"][1] == "left"


def test_nothing_before_the_checks_have_run():
    assert checked(None, []) == []


# ---- on the screen ---------------------------------------------------------------------
def test_fixed_for_you_says_what_was_checked(qapp, make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        win.resize(1266, 689)
        e = _sure_book(b, tmp_path / "a.pdf")
        assert b.checkedText == f"{e.plan.page_count} pages checked"
        assert {x["title"] for x in b.checkedLines} >= {"Blank pages", "Tilted or dirty scans", "Missing or double pages"}
        for fixes in (0, 1):                             # also when nothing needed fixing
            if fixes:
                e.plan.fixes.append(PageFix(2, FixKind.ROTATE, 90, "turned", True))
                b._refresh_plan()
                assert "1 page turned: p. 2" in [x["text"] for x in b.checkedLines]
            QTest.keyClick(win, Qt.Key.Key_6, Qt.KeyboardModifier.ControlModifier)   # Fixed for you (2.10: Ctrl+6)
            QTest.qWait(200)
            shown = [p for p in win.findChildren(QObject, "checkedPanel") if p.property("visible")]
            assert len(shown) == 1 and shown[0].property("contentHeight") > 150
        b.selectFix(0)
        QTest.qWait(50)
        assert not [p for p in win.findChildren(QObject, "checkedPanel") if p.property("visible")]
        _click(win, win.findChild(QObject, "showChecked"), Qt.MouseButton.LeftButton)
        assert b.selectedFix == -1
    finally:
        _pump(300)
        win.close()
        engine.deleteLater()


def test_nothing_is_called_fine_that_was_not_checked_or_was_undone():
    """Review, 12 Dec 2026: "None found" when the check had stopped, or after he took a fix back."""
    pages = [_page(i, 0) for i in range(1, 21)]
    lines = _by(checked(_report(pages, notes=["The page-number and scan check could not finish for this book."]), []))
    assert lines["Blurred, faint or cut-off pages"] == ("Not checked: this check stopped early.", "look")
    assert lines["Missing or double pages"] == ("Not checked: this check stopped early.", "look")
    off = [PageFix(3, FixKind.DROP_BLANK), PageFix(4, FixKind.DROP_BLANK), PageFix(5, FixKind.CLEAN)]
    for f in off:
        f.applied = False
    lines = _by(checked(_report(pages), off))
    assert lines["Blank pages"][0] == "2 pages found, fix undone: p. 3, 4"
    assert lines["Tilted or dirty scans"][0] == "1 page found, fix undone: p. 5"
    pages[1].error = "bad xref"
    assert _by(checked(_report(pages), []))["Pages that could not be read"][0] == "1 page, so not checked: p. 2"


def test_a_half_scanned_page_is_a_bad_scan_not_a_missing_page():
    rescan = [RescanItem(8, "8", "Part of this page seems missing from the scan (a large black area)."),
              RescanItem(12, "12", "PDF pages 12-13 are in the wrong order (their printed numbers run 13, 12).")]
    lines = _by(checked(_report([_page(i, 0) for i in range(1, 21)], rescan=rescan), []))
    assert lines["Blurred, faint or cut-off pages"][0].endswith("p. 8")
    assert lines["Missing or double pages"][0] == "1 place to look at: p. 12"


def test_his_own_fixes_are_not_called_split_plus_findings(make_backend, tmp_path):  # noqa: F811
    from splitplus.ui.models import LEFT_OUT_BY_YOU
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    e.plan.fixes.append(PageFix(3, FixKind.DROP_BLANK, 0, LEFT_OUT_BY_YOU, True))
    assert _by(b.checkedLines)["Blank pages"] == ("None found.", "clean")
