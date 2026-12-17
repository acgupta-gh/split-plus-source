"""2.10 review of his rescanned pages (findings 1-4): a rescan he put in place of a page
(1) keeps his turn of it in the exported file, (2) is not dropped because the OLD page was
blank, (3) taken off again, the book page gets back Split+'s own turn and cleaning and
questions (Undo of the take-off takes them away again), (4) the old page's hand
straightening does not carry over to the rescan, nor the rescan's back to the book page.
Off-screen; made-up books only."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
from PySide6.QtCore import QUrl  # noqa: E402

from splitplus.models import FixKind, PageFix  # noqa: E402
from splitplus.pageedits import PageEdits, Source  # noqa: E402
from splitplus.quality.book import RescanItem  # noqa: E402
from splitplus.ui import pagefix  # noqa: E402
from splitplus.ui.models import TURNED_BY_YOU  # noqa: E402
from tests.test_page_edits import export, make_book, plan_of, words  # noqa: E402
from tests.test_page_fix_ui import _book, _rescan  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: E402,F401


def test_his_turn_of_a_rescan_is_in_the_file(tmp_path):
    book = make_book(tmp_path / "Book.pdf")
    rescan = make_book(tmp_path / "rescan.pdf", n=1, word="RESCAN")
    plan = plan_of(book, PageEdits(replaced={2: Source(str(rescan), 1)}))
    plan.fixes.append(PageFix(2, FixKind.ROTATE, 90, TURNED_BY_YOU, True))
    r = export(tmp_path, plan, book)
    assert r.ok
    out = tmp_path / "o" / "Book" / "Book - Ch-01 - One.pdf"
    assert words(out)[1] == "RESCAN 1"
    with pymupdf.open(out) as d:
        turned = d[1].rotation in (90, 270) or d[1].rect.width > d[1].rect.height
        upright = d[0].rotation == 0 and d[0].rect.width < d[0].rect.height
    assert turned and upright


def test_a_rescan_of_a_page_the_checks_left_out_is_in_the_file(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path, [RescanItem(3, "3", "Text cut off at the bottom", "scan", (3,))])
    e.plan.fixes.append(PageFix(3, FixKind.DROP_BLANK, 0, "Blank page", True))
    b._refresh_plan()
    b.rescanUseFile(0, QUrl.fromLocalFile(str(_rescan(tmp_path))))
    assert 3 in e.plan.page_edits.replaced
    assert not any(f.page == 3 and f.kind == FixKind.DROP_BLANK for f in e.plan.fixes)
    b.undoEdit()
    assert any(f.page == 3 and f.kind == FixKind.DROP_BLANK for f in e.plan.fixes)


def test_taking_a_rescan_off_gives_the_book_page_its_checks_back(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path, [RescanItem(3, "3", "Text cut off at the bottom", "scan", (3,))])
    app_turn = PageFix(3, FixKind.ROTATE, 90, "Sideways page", True)
    e.plan.fixes.append(app_turn)
    e.report.fixes = [PageFix(3, FixKind.ROTATE, 90, "Sideways page", True)]
    b._refresh_plan()
    assert b.pageTurns == {"3": 90}
    b.rescanUseFile(0, QUrl.fromLocalFile(str(_rescan(tmp_path))))
    assert b.pageTurns == {}
    b.straightenPage(3, 4.0)                  # he straightens the rescan
    b.rescanTakeBack(0)
    assert e.plan.page_edits.empty            # the rescan's straightening went with it
    assert b.pageTurns == {"3": 90}           # Split+'s own turn of the book page is back
    b.undoEdit()                              # Undo the take-off: the rescan, no turn of the old page
    assert 3 in e.plan.page_edits.replaced and b.pageTurns == {}
    assert e.plan.page_edits.tilt == {3: 4.0}


def test_the_old_pages_straightening_is_not_the_rescans(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path, [RescanItem(3, "3", "Text cut off at the bottom", "scan", (3,))])
    b.straightenPage(3, 6.0)
    assert e.plan.page_edits.tilt == {3: 6.0}
    b.rescanUseFile(0, QUrl.fromLocalFile(str(_rescan(tmp_path))))
    assert 3 in e.plan.page_edits.replaced and 3 not in e.plan.page_edits.tilt
    b.undoEdit()
    assert e.plan.page_edits.tilt == {3: 6.0} and not e.plan.page_edits.replaced


def test_a_straightened_rescan_shows_both_marks(tmp_path):
    book = make_book(tmp_path / "Book.pdf")
    plan = plan_of(book, PageEdits(replaced={2: Source("r.pdf", 1)}, tilt={2: 3.0, 4: 2.0}))
    m = pagefix.marks(plan)
    assert m[2][1] == "Rescan by you, straightened" and m[4][1] == "Straightened by you"


def _parts_plan(book, order, part_at):
    from splitplus.models import Certainty, SectionKind, SubSection
    ed = PageEdits()
    ed.add_order(order)
    plan = plan_of(book, ed)
    plan.sections[0].subsections = [
        SubSection(1, 0.0, SectionKind.CHAPTER, "Theory", Certainty.SURE),
        SubSection(part_at, 0.0, SectionKind.CHAPTER, "MCQs", Certainty.SURE)]
    return plan


def _part_files(tmp_path):
    files = sorted((tmp_path / "o" / "Book").rglob("*.pdf"))
    return {f.name: words(f) for f in files if "Theory" in f.name or "MCQs" in f.name}


def test_a_move_across_a_part_line_follows_the_parts_first_page(tmp_path):
    """Review #5: page 4 carries the MCQs heading and belongs before page 3."""
    book = make_book(tmp_path / "Book.pdf")
    r = export(tmp_path, _parts_plan(book, (4, 3), 4), book, subsection_files=True)
    assert r.ok, r.message
    got = _part_files(tmp_path)
    theory = next(v for k, v in got.items() if "Theory" in k)
    mcqs = next(v for k, v in got.items() if "MCQs" in k)
    assert theory == ["BOOKPAGE 1", "BOOKPAGE 2"]
    assert mcqs == ["BOOKPAGE 4", "BOOKPAGE 3", "BOOKPAGE 5"]
    ch1 = tmp_path / "o" / "Book" / "Book - Ch-01 - One.pdf"
    assert words(ch1) == ["BOOKPAGE 1", "BOOKPAGE 2", "BOOKPAGE 4", "BOOKPAGE 3", "BOOKPAGE 5"]
    with pymupdf.open(ch1) as d:     # review #9: the MCQs bookmark is on page 4's place (file page 3)
        assert [t[1:] for t in d.get_toc()] == [["Theory", 1], ["MCQs", 3]]


def test_a_part_starting_on_the_page_moved_later(tmp_path):
    """The MCQs heading is on page 3; page 4 belongs before it, so page 4 is Theory's."""
    book = make_book(tmp_path / "Book.pdf")
    r = export(tmp_path, _parts_plan(book, (4, 3), 3), book, subsection_files=True)
    assert r.ok, r.message
    got = _part_files(tmp_path)
    assert next(v for k, v in got.items() if "Theory" in k) == ["BOOKPAGE 1", "BOOKPAGE 2", "BOOKPAGE 4"]
    assert next(v for k, v in got.items() if "MCQs" in k) == ["BOOKPAGE 3", "BOOKPAGE 5"]
    with pymupdf.open(tmp_path / "o" / "Book" / "Book - Ch-01 - One.pdf") as d:
        assert [t[1:] for t in d.get_toc()] == [["Theory", 1], ["MCQs", 4]]


def test_without_keeps_his_later_edits():
    """Review #10: Undo learned takes off only the page edits the last export put back."""
    learned_ed = PageEdits(replaced={2: Source("a.pdf", 1)}, tilt={5: 2.0})
    learned_ed.add_order((4, 3))
    now = learned_ed.copy()
    now.add_order((8, 7))                       # a move he made after the book opened
    now.tilt[5] = 3.0                           # he changed the learned straightening
    now.inserted[9] = [Source("b.pdf", 1)]
    left = now.without(learned_ed)
    assert [tuple(o) for o in left.orders] == [(8, 7)]
    assert left.replaced == {} and left.tilt == {5: 3.0} and list(left.inserted) == [9]


def test_a_rescan_file_is_not_held_open(tmp_path):
    """Review #11: he can replace or delete his rescan file while Split+ runs."""
    from splitplus.pageedits import open_source
    for path in (make_book(tmp_path / "r.pdf", n=1), _rescan(tmp_path, "r2.pdf")):
        doc = open_source(str(path))
        assert doc.page_count == 1
        path.unlink()                    # Windows refuses this while a handle is open
        assert not path.exists() and doc[0].get_text()
        doc.close()


def test_each_run_of_missing_pages_has_its_own_place():
    """Review #8: printed 5 and 12 missing are two findings, each before its own page."""
    from splitplus.quality.numbers import Segment, _inside
    printed = [1, 2, 3, 4, 6, 7, 8, 9, 10, 11, 13, 14, 15]
    seg = Segment("plain", 0, 1, len(printed), clean={i + 1: v for i, v in enumerate(printed)})
    got = [(f.what, f.printed, f.before) for f in _inside(seg, lambda a, b: False)]
    assert got == [("missing", "5", 5), ("missing", "12", 11)], got


def test_roughly_placed_missing_pages_ask_him_where(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _book(b, tmp_path, [RescanItem(5, "5, 12", "2 printed pages seem to be missing", "missing", (5,))])
    said = []
    b.message.connect(said.append)
    b.rescanUseFile(0, QUrl.fromLocalFile(str(_rescan(tmp_path))))
    assert e.plan.page_edits.empty and "not sure where" in said[-1]
