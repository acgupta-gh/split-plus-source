"""He puts a chapter's start part-way down a page (31 Dec 2026, his pick; GAPS row 1): on the working screen and in the
table, in a white gap, one Undo step; the files then hold every printed line once; the place is his from then on."""
import copy
import os
import random

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402

from splitplus.export import MANIFEST_NAME, ExportOptions, export_book  # noqa: E402
from splitplus.library import corrections, learned  # noqa: E402
from splitplus.models import BookMode, BookPlan, Certainty, Section, SectionKind, SubKind, Suggestion  # noqa: E402
from splitplus.pageedits import Source  # noqa: E402
from splitplus.subsections import finder  # noqa: E402
from splitplus.subsections.pagelines import Line, PageLines  # noqa: E402
from splitplus.ui import bookstate, startplace, turnedparts  # noqa: E402
from splitplus.ui.backend_common import PAGES_WOULD_BE_LOST  # noqa: E402
from tests.test_still_works_files import LINES, book_state, gap, pdfs  # noqa: E402
from tests.test_ui_wiring import _export, make_backend, own_appdata, qapp, wait_until  # noqa: E402,F401
from tests.test_work_same_as_before import PAGES, New, _part, desk  # noqa: E402,F401
from tests.test_work_table import desk as table_desk  # noqa: E402
from tests.test_work_vm import THREE, book, no_checks, plain  # noqa: E402

CHECK = Certainty.CHECK


def exported(d):
    return next(p for p in d.folder.rglob("*.json") if p.name == MANIFEST_NAME).parent


@pytest.fixture
def d(desk):  # noqa: F811
    return desk(New, "a", plain(*THREE), no_checks)


def place(s):
    return s.start_page, s.start_y


def end(s):
    return s.end_page, s.end_y


# ---------------------------------------------------------------- the working screen

def test_a_press_shows_it_and_enter_keeps_it_in_one_step(d):
    before = book_state(d.b, d.e)
    d.chapter("Two")
    d.w.goPlace(11, gap(4) + 0.01)
    f = d.w.front
    assert (f["page"], f["y"]) == (11, pytest.approx(gap(4), abs=0.002)) and f["draft"] and "part-way down" in f["heading"]
    assert f["why"] == "It was at another place on this page." and f["extra"][0]["text"] == "Leave it where it was"
    assert book_state(d.b, d.e) == before                                    # only shown
    d.w.yes()
    one, two = d.sec("One"), d.sec("Two")
    assert place(two) == end(one) == (11, pytest.approx(gap(4), abs=0.002)) and two.start_said and d.undo_steps() == 1
    assert two.certainty == Certainty.SURE and not d.e.plan.check()
    d.w.undo()
    assert book_state(d.b, d.e) == before and place(d.sec("Two")) == (11, 0.0) and not d.sec("Two").start_said
    d.w.redo()
    assert place(d.sec("Two")) == end(d.sec("One")) and d.sec("Two").start_y > 0


def test_esc_leaves_it_and_shift_down_goes_gap_by_gap(d):
    before = book_state(d.b, d.e)
    d.chapter("Two")
    ys = []
    for _ in range(3):
        d.w.lineStep(1)
        ys.append(d.w.front["y"])
    assert 0 < ys[0] < ys[1] < ys[2]
    d.w.lineStep(-1)
    assert d.w.front["y"] == ys[1]
    d.w.escape()
    assert not d.w.front["draft"] and book_state(d.b, d.e) == before
    d.w.lineStep(-1)                                                         # up over the page's top: the page before
    assert d.w.front["page"] == 10 and d.w.front["y"] > 0.5


def test_back_to_the_top_of_its_page_and_to_another_page(d):
    d.chapter("Two")
    d.w.goPlace(13, gap(6))
    d.w.yes()
    assert place(d.sec("Two")) == end(d.sec("One")) and d.sec("Two").start_page == 13
    d.chapter("Two")
    d.w.goPlace(13, 0.0)
    assert d.w.front["draft"]
    d.w.yes()
    two = d.sec("Two")
    assert place(two) == (13, 0.0) and end(d.sec("One")) == (12, 1.0) and two.start_said
    d.chapter("Two")
    d.w.goPage(11)
    d.w.yes()
    assert place(d.sec("Two")) == (11, 0.0) and end(d.sec("One")) == (10, 1.0)
    assert not d.sec("Two").start_said                                     # a page, no place: measured there as ever


def test_places_it_cannot_go_are_refused_and_said(d):
    before = book_state(d.b, d.e)
    d.chapter("One")
    d.w.goPlace(1, gap(4))                                                   # nothing before it takes the top
    assert not d.w.front["draft"] and d.w.front["lineMoves"] is False
    d.chapter("Two")
    d.w.goPlace(1, gap(4))
    assert not d.w.front["draft"] and "begins on page 1 too" in d.b.said[-1]
    d.w.goPlace(21, gap(2))
    assert not d.w.front["draft"] and "begins on page 21 too" in d.b.said[-1]
    d.w.goPlace(30, gap(2))
    assert not d.w.front["draft"] and "ends on page 20" in d.b.said[-1]
    assert book_state(d.b, d.e) == before


def test_pages_in_no_file_stay_what_they_are(desk):  # noqa: F811
    d = desk(New, "a", plain(book("One", 1, 10, number="1"), book("Two", 13, 40, number="2")), no_checks)
    d.chapter("Two")
    d.w.goPlace(13, gap(4))
    assert not d.w.front["draft"] and d.b.said[-1] == PAGES_WOULD_BE_LOST


def test_the_parts_go_with_the_place_they_stand_on(desk):  # noqa: F811
    secs = copy.deepcopy(list(THREE))
    secs[1].subsections = [_part(11, gap(2), SubKind.OBJECTIVE, "MCQs", True), _part(14, gap(3), SubKind.ANSWERS, "Answers", True)]
    d = desk(New, "a", plain(*secs), no_checks)
    d.chapter("Two")
    d.w.goPlace(11, gap(5))
    d.w.yes()
    assert [x.short for x in d.sec("One").subsections] == ["MCQs"] and [x.short for x in d.sec("Two").subsections] == ["Answers"]
    d.w.undo()
    assert [x.short for x in d.sec("Two").subsections] == ["MCQs", "Answers"]


def test_a_new_chapter_and_a_possible_start_part_way_down(desk):  # noqa: F811
    d = desk(New, "a", plain(*THREE), no_checks)
    d.chapter("Two")
    d.w.newChapter()
    d.w.goPlace(15, gap(3))
    assert d.w.front["yes"].endswith("part-way down")
    d.w.yes()
    new = d.e.plan.sections[2]
    assert place(new) == end(d.sec("Two")) == (15, pytest.approx(gap(3), abs=0.002)) and end(new) == (20, 1.0) and d.undo_steps() == 1
    d.w.undo()
    assert len(d.e.plan.sections) == 3 and end(d.sec("Two")) == (20, 1.0)

    def mk(path):
        p = plain(*THREE)(path)
        p.suggestions = [Suggestion(25, "Series", "chapter", "listed there", "contents")]
        return p
    d = desk(New, "b", mk, no_checks)
    while d.w.front["kind"] != "missing":
        d.w.nextQuestion()
    d.w.goPlace(25, gap(6))
    d.w.yes()
    assert place(d.sec("Series")) == end(d.sec("Three")) == (25, pytest.approx(gap(6), abs=0.002)) and d.undo_steps() == 1
    d.w.undo()
    assert len(d.e.plan.sections) == 3 and [g.title for g in d.e.plan.suggestions] == ["Series"]


def test_a_paper_and_a_rescanned_page_have_no_place_part_way(desk):  # noqa: F811
    d = desk(New, "a", plain(*[copy.deepcopy(s) for s in THREE], mode=BookMode.SAMPLE_PAPERS), no_checks)
    d.w.open(d.w.rows.rows[-1]["key"])
    d.w.goPlace(d.w.front["page"], 0.5)
    assert not d.w.front["draft"]
    d = desk(New, "b", plain(*THREE), no_checks)
    d.e.plan.page_edits.replaced[13] = Source("new.pdf")
    d.chapter("Two")
    d.w.goPlace(13, gap(4))
    assert (d.w.front["page"], d.w.front["y"]) == (13, 0.0)


# ---------------------------------------------------------------- the table

def test_the_table_does_the_same(make_backend, tmp_path):  # noqa: F811
    d = table_desk.__wrapped__(make_backend, tmp_path)
    d = next(d)(plain(*THREE), no_checks) if hasattr(d, "__next__") else d(plain(*THREE), no_checks)
    t, two = d.t, d.e.plan.sections[1]
    d.go("Two")
    assert t.page["lineMoves"] and "drag the line" in t.page["hint"]
    t.draftPlace(gap(4))
    assert t.mark["draft"] and t.page["note"] == "begins part-way down" and place(two) == (11, 0.0)
    t.yes()
    one, two = d.e.plan.sections[:2]
    assert place(two) == end(one) == (11, pytest.approx(gap(4), abs=0.002)) and two.start_said
    d.b.undoEdit()
    assert place(d.e.plan.sections[1]) == (11, 0.0)
    d.go("One")
    assert not t.page["lineMoves"]


# ---------------------------------------------------------------- the files

def test_the_files_are_cut_at_the_line(d, tmp_path):
    d.chapter("Two")
    d.w.goPlace(11, gap(4))
    d.w.yes()
    _export(d.b)
    files = pdfs(exported(d))
    one, two = (next(v for k, v in files.items() if t in k) for t in ("One", "Two"))
    assert one[-1] == [f"Book-11-{k}" for k in range(5)] and two[0] == [f"Book-11-{k}" for k in range(5, LINES)]
    assert len(one) == 11 and len(two) == 10


@pytest.mark.parametrize("seed", range(6))
def test_any_moves_leave_every_printed_line_in_one_file_once(desk, tmp_path, seed):  # noqa: F811
    rnd = random.Random(seed)
    d = desk(New, "a", plain(*THREE), no_checks)
    placed = 0
    for _ in range(12):
        d.w.open(rnd.choice([r["key"] for r in d.w.rows.rows if r["key"]]))
        rnd.choice([lambda: d.w.goPlace(rnd.randint(1, PAGES), rnd.random()), lambda: d.w.lineStep(rnd.choice([1, -1])),
                    lambda: d.w.goPlace(d.w.front["page"], rnd.random()), lambda: d.w.undo(),
                    lambda: d.w.newChapter() or d.w.goPlace(rnd.randint(1, PAGES), rnd.random())])()
        d.w.yes()
        assert not d.e.plan.check(), d.e.plan.check()
        d.w.escape()
        placed += any(s.start_y > 0 for s in d.e.plan.sections)
    assert placed
    res = export_book(d.e.plan, d.e.plan.pdf_path, tmp_path / "out", ExportOptions(index_file=False, include_front_matter=True))
    got = sorted(x for pages in pdfs(res.out_dir).values() for page in pages for x in page)
    assert got == sorted(f"Book-{p}-{k}" for p in range(1, PAGES + 1) for k in range(LINES))


# ---------------------------------------------------------------- it stays where he put it

def lines(*rows):
    return PageLines(11, "text", list(rows))


def heading(title, y):
    return Line(title, 0.1, y, 0.6, y + 0.03, 24.0, True, True, True)


def secs(y=0.0, said=False):
    one, two = Section(1, 10 if y == 0 else 11, title="One"), Section(11, 20, title="Goodwill")
    one.end_y, two.start_y, two.start_said = y or 1.0, y, said
    return [one, two]


def test_no_search_measures_his_place_again(monkeypatch):
    monkeypatch.setattr(finder, "measure_start", lambda s, pl: (0.4, False))
    for y, said, to in ((0.0, False, 0.4), (0.0, True, 0.0), (0.7, True, 0.7)):
        plan = BookPlan("x.pdf", "f", 20, sections=secs(y, said))
        finder._refine_starts(plan, {11: object()})
        assert plan.sections[1].start_y == to and plan.sections[0].end_y == (to or 1.0)


def test_a_turned_page_is_measured_again_but_not_a_start_he_put_at_the_top(monkeypatch):
    monkeypatch.setattr(finder, "measure_start", lambda s, pl: (0.4, False))
    plan = BookPlan("x.pdf", "f", 20, sections=secs(0.0, True))
    assert turnedparts.remeasure_starts(plan, {11: object()}) == [] and plan.sections[1].start_y == 0
    plan = BookPlan("x.pdf", "f", 20, sections=secs(0.7, True))
    assert len(turnedparts.remeasure_starts(plan, {11: object()})) == 1
    assert plan.sections[1].start_y == 0.4 and plan.sections[1].start_said
    monkeypatch.setattr(finder, "measure_start", lambda s, pl: None)          # not found: he is asked
    turnedparts.remeasure_starts(plan, {11: object()})
    assert plan.sections[1].start_y == 0 and plan.sections[1].certainty == CHECK and not plan.sections[1].start_said


def record(*sections):
    return {"page_count": 20, "sessions": [{"final_starts": [vars(corrections.Start.of(s)) for s in sections], "parts": {"rule": 2}}]}


@pytest.mark.parametrize("y", [0.70123, 0.0])
def test_it_comes_back_when_the_book_is_opened_again(y):
    plan = BookPlan("x.pdf", "f", 20, sections=secs())
    said = learned.apply_same_book(plan, record(*secs(y, True)))
    one, two = plan.sections
    assert place(two) == (11, y) and two.start_said and end(one) == ((11, y) if y else (10, 1.0)) and bool(said) == (y > 0)
    plan = BookPlan("x.pdf", "f", 20, sections=[Section(1, 20, title="One")])  # Split+ did not find it at all
    learned.apply_same_book(plan, record(*secs(y, True)))
    assert place(plan.sections[1]) == (11, y) and plan.sections[1].start_said


def test_a_measured_place_is_not_taken_for_his():
    plan = BookPlan("x.pdf", "f", 20, sections=secs())
    learned.apply_same_book(plan, record(*secs(0.4, False)))
    assert place(plan.sections[1]) == (11, 0.0) and not plan.sections[1].start_said
    rec = record(*secs(0.4, True))
    rec["sessions"][0]["final_starts"][1].pop("said")                          # a record of 2.22 and before
    learned.apply_same_book(plan, rec)
    assert not plan.sections[1].start_said


def test_only_the_place_counts_for_the_files():
    a, b = (BookPlan("x.pdf", "f", 20, sections=secs(0.4, said)) for said in (False, True))
    assert bookstate.files_key(a) == bookstate.files_key(b) != bookstate.files_key(BookPlan("x.pdf", "f", 20, sections=secs(0.5)))


def test_reopened_after_an_export_the_files_are_the_same(d, make_backend):  # noqa: F811
    d.chapter("Two")
    d.w.goPlace(11, gap(4))
    d.w.yes()
    _export(d.b)
    was = pdfs(exported(d))
    rec = corrections.load(d.e.plan.fingerprint, d.b._corrections_dir)
    plan = plain(*THREE)(d.e.plan.pdf_path)
    learned.apply_same_book(plan, rec)
    assert place(plan.sections[1]) == (11, pytest.approx(d.sec("Two").start_y, abs=1e-5))
    res = export_book(plan, plan.pdf_path, d.folder / "again", ExportOptions(index_file=False))
    assert list(pdfs(res.out_dir).values()) == list(was.values())


def test_the_name_is_read_below_the_line(tmp_path):
    import pymupdf

    from splitplus.ui.chapterstart import heading_on
    doc = pymupdf.open()
    pg = doc.new_page(width=420, height=595)
    pg.insert_text((50, 80), "End of the Chapter Before", fontsize=22)
    pg.insert_text((50, 330), "Death of a Partner", fontsize=22)
    for k in range(5):
        pg.insert_text((50, 120 + 30 * k), "words of the page go on here", fontsize=10)
        pg.insert_text((50, 360 + 30 * k), "words of the page go on here", fontsize=10)
    doc.save(tmp_path / "a.pdf")
    assert heading_on(str(tmp_path / "a.pdf"), 1)[0].startswith("End of the")
    assert heading_on(str(tmp_path / "a.pdf"), 1, below=0.5)[0] == "Death of a Partner"
