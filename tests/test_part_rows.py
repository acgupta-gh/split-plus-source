"""The parts of a chapter as rows of the chapter list (24 Dec 2026): splitplus/ui/partrows.py.

Written against the design, not against the code, by somebody who did not write the code. What
must never happen: a row that is not the file the export writes, a page of a chapter in no part or
in two, a part in front that is not the one he picked, an edit Undo does not take back exactly.
Made-up books only, off-screen."""
import copy
import os
import random

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from dataclasses import asdict  # noqa: E402
from pathlib import Path  # noqa: E402

import pymupdf  # noqa: E402
import pytest  # noqa: E402

from splitplus.export.exporter import _plan_jobs  # noqa: E402
from splitplus.export.options import ExportOptions, MidPage  # noqa: E402
from splitplus.models import BookPlan, Certainty, Section, SectionKind, SubKind, SubSection  # noqa: E402
from splitplus.pageedits import Source  # noqa: E402
from splitplus.subsections import partnames  # noqa: E402
from splitplus.ui.books import BookEntry  # noqa: E402
from splitplus.ui.mock import build_mock_library  # noqa: E402
from splitplus.ui.models import Backend, _keep_hand_parts  # noqa: E402
from tests.test_audit_fixes import _written  # noqa: E402
from tests.test_open_books import session  # noqa: E402,F401
from tests.test_ui_wiring import (_sure_book, make_backend, own_appdata, qapp, ready, wait_until)  # noqa: E402,F401

TOP, NONE = -1, -2
KIND = {"Theory": SubKind.THEORY, "MCQs": SubKind.OBJECTIVE, "Answers": SubKind.ANSWERS,
        "Case-Based": SubKind.CASE_STUDY, "Revision": SubKind.REVISION}


def P(page, y=0.0, name="MCQs", hand=False, cut=True, check=False):
    """A part line."""
    return SubSection(page, y, KIND.get(name, SubKind.EXERCISES), name, Certainty.CHECK if check else Certainty.SURE,
                      "", name, by_hand=hand, cut=cut)


def C(p0, p1, *subs, title="", y0=0.0, y1=1.0, **kw):
    return Section(p0, p1, title=title or f"Chapter from {p0}", start_y=y0, end_y=y1, subsections=list(subs), **kw)


def _finds_nothing(path, plan, progress, cancel):
    """In place of the part search: the lines are the test's own."""
    return plan


@pytest.fixture
def made(qapp):  # noqa: F811
    """made(section, ...) = a window's worth of state with that book in front. No PDF is opened."""
    out = []

    def make(*sections, rescans=(), **entry):
        def book(name, secs):
            plan = BookPlan("C:/nowhere/ABC.pdf", "1:abc" + name, max(s.end_page for s in secs), sections=list(secs))
            for p in rescans:
                plan.page_edits.replaced[p] = Source("C:/nowhere/rescan.png")
            return BookEntry(name, plan, **entry)
        b = Backend([book("ABC", sections), book("DEF", [C(1, 9, P(4), P(7, name="Answers"), title="Other")])],
                    demo=True, library=build_mock_library(), check_updates=False, settings_path=None,
                    part_finder=_finds_nothing)
        b.said = []
        b.message.connect(b.said.append)
        b.partsVm.gap_for = lambda sub: sub.start_y      # no page to measure: every line is in white
        b.selectBook(0)
        out.append(b)
        return b, b._entry(), b.partRowsVm
    yield make
    for b in out:
        b.shutdown()


def state(e):
    return [asdict(s) for s in e.plan.sections]


def steps(b, e):
    return len(b._undo.get(e.uid, []))


def rows(b, si):
    return b.sections.rows[si]["subsections"]


def files(b, si):
    return [r for r in rows(b, si) if r["cuts"]]


def pages(b, si):
    """(name, first page, last page) of each part file the list shows."""
    return [(r["name"], r["page"], r["toPage"]) for r in files(b, si)]


def _pos(page, y):
    return (page + 1, 0.0) if y >= 1.0 - 1e-6 else (page, round(y, 6))


def edges(b, si):
    """Where each part file begins, and where the last one ends; fails when they do not tile the chapter."""
    s, ff = b._entry().plan.sections[si], files(b, si)
    if not ff:
        return []
    out = [_pos(ff[0]["page"], ff[0]["fromY"])]
    assert out == [_pos(s.start_page, s.start_y)], "the first part does not begin with the chapter"
    for r in ff:
        assert _pos(r["page"], r["fromY"]) == out[-1], f"a gap or an overlap before {r['title']}: {ff}"
        assert _pos(r["toPage"], r["toY"]) > out[-1], f"an empty part: {r}"
        out.append(_pos(r["toPage"], r["toY"]))
    assert out[-1] == _pos(s.end_page, s.end_y), "the last part does not end with the chapter"
    return out


def jobs_of(e, si=None, **opts):
    """The part files the REAL exporter plans: (first page, y, last page, y, the name at the end of the file)."""
    o = ExportOptions(**{"subsection_files": True, "part_pattern": "{pnum}={part}", **opts})
    secs = e.plan.sections if si is None else [e.plan.sections[si]]
    return [(g.p0, round(g.y0, 6), g.p1, round(g.y1, 6), j.stem.split("=", 1)[1])
            for j in _plan_jobs(e.plan, o, "ABC", Path("C:/nowhere")) if j.kind == "subsection"
            for g in j.segments if any(g.section is s for s in secs)]


def same_as_export(b, e, **opts):
    """Every row that makes a file IS that file: its pages, its cuts, its name; and no file has no row."""
    for si, r in enumerate(b.sections.rows):
        shown = [(x["page"], round(x["fromY"], 6), x["toPage"], round(x["toY"], 6), x["name"]) for x in files(b, si)]
        if r["included"]:
            assert shown == jobs_of(e, si, **opts)
        assert [x["n"] for x in files(b, si)] == list(range(1, len(shown) + 1))
        assert all(x["n"] == 0 for x in rows(b, si) if not x["cuts"])
    assert b.partRowsVm.partCount == len(jobs_of(e, **opts))


# ================================================================ 1 the rows are the files

def _odd_book():
    """Every special case side by side, one a chapter."""
    return [
        C(1, 6, P(1, name="Theory"), P(3, 0.4), P(5, name="Answers"), title="Plain"),
        C(7, 12, P(8, 0.5), P(8, 0.8, name="Case-Based"), P(10, cut=False, name="Revision"), y1=0.4, title="Nameless first"),
        C(12, 18, P(12, 0.4, name="Theory"), P(14, 0.9999999), P(17, name="Answers"), y0=0.4, title="Starts part-way"),
        C(19, 24, P(20), P(22, name="Answers", hand=True), P(23, name="Revision"), hand_only=True, title="Old record"),
        C(25, 28, P(26), keep_whole=True, title="Whole by his word"),
        C(29, 32, P(30), P(31, name="Answers"), title="Project Work"),
        C(33, 36, P(34), included=False, title="Left out"),
        C(37, 40, P(37, name="Theory"), title="One line at the top"),
        C(41, 44, P(42, cut=False), title="Only a bookmark"),
        C(45, 48, title="No lines"),
        Section(49, 50, SectionKind.APPENDIX, "Tables", subsections=[P(50)]),
    ]


def test_1_every_row_is_a_file_and_every_file_a_row(made):
    b, e, v = made(*_odd_book())
    assert not e.plan.check()
    same_as_export(b, e)
    for si in range(len(e.plan.sections)):
        edges(b, si)
    assert pages(b, 0) == [("Theory", 1, 3), ("MCQs", 3, 4), ("Answers", 5, 6)]
    assert pages(b, 1) == [("", 7, 8), ("MCQs", 8, 8), ("Case-Based", 8, 12)]
    assert pages(b, 2) == [("Theory", 12, 14), ("MCQs", 15, 16), ("Answers", 17, 18)], "a line at a page's very foot"
    assert pages(b, 3) == [("", 19, 21), ("Answers", 22, 24)], "an old record: only his lines cut"
    assert [r["subCount"] for r in b.sections.rows[4:6]] == [0, 0], "kept whole: nothing under it"
    assert [(r["name"], r["cuts"], r["n"]) for r in rows(b, 8)] == [("MCQs", False, 0)]
    assert v.partCount == b._part_files_to_write(e, True) == 3 + 3 + 3 + 2


def test_1_rows_that_make_no_file_are_marked_and_sit_in_page_order(made):
    b, e, v = made(C(1, 9, P(3, cut=False, name="Revision"), P(5), P(7, 0.5, cut=False, name="Answers")))
    assert [(r["name"], r["n"], r["cuts"], r["rangeText"]) for r in rows(b, 0)] == [
        ("", 1, True, "pp. 1–4"), ("Revision", 0, False, "pp. 3–4"), ("MCQs", 2, True, "pp. 5–9"),
        ("Answers", 0, False, "pp. 7–9")]
    v.select(0, rows(b, 0)[1]["k"])
    assert not v.makesFile and "Bookmark" in v.heading and not v.canMoveEnd and not v.canJoinBefore


def test_1_a_chapter_file_is_cut_only_by_his_lines(made):
    lines = [P(3), P(5, name="Answers", hand=True), P(7, name="Revision")]
    b, e, v = made(C(1, 9, *lines), whole_file=True)
    assert pages(b, 0) == [("", 1, 4), ("Answers", 5, 9)] and v.partCount == 2 == b._hand_parts(e)
    b, e, v = made(C(1, 9, *lines[:1]), whole_file=True)
    assert not files(b, 0) and v.partCount == 0


def test_1_a_rescanned_page_is_saved_whole(made):
    b, e, v = made(C(1, 9, P(3, 0.4), P(6, name="Answers")), rescans=(3,))
    assert [(r["name"], r["page"], r["fromY"]) for r in files(b, 0)] == [("", 1, 0.0), ("MCQs", 3, 0.0), ("Answers", 6, 0.0)]
    edges(b, 0)
    same_as_export(b, e)


def test_1_with_pages_not_cut_a_rescan_does_not_move_a_part(made):
    """Output > "a page shared by two parts: whole in both": the rows still are the files."""
    b, e, v = made(C(1, 9, P(3, 0.4), P(3, 0.7, name="Answers")), rescans=(3,))
    b.settings.mid_page = MidPage.OVERLAP.value
    b._refresh_plan()
    want = jobs_of(e, 0, mid_page=MidPage.OVERLAP)
    assert v.partCount == len(want), f"the export writes {want}"
    assert [(r["page"], r["toPage"]) for r in files(b, 0)] == [(j[0], j[2]) for j in want]


@pytest.mark.xfail(strict=True, reason="chapter_parts (export) makes the sliver; older than the part rows, listed for his pick")
def test_1_a_line_a_hair_below_the_chapters_start_is_its_first_part(made):
    """partnames.at_top and Review call this line the chapter's top; two rows with one key also
    stop step() for good."""
    b, e, v = made(C(1, 4, y1=0.3, title="Before"), C(4, 9, P(4, 0.303, name="Theory"), P(7), y0=0.3))
    keys = [r["k"] for r in rows(b, 1)]
    assert len(set(keys)) == len(keys), f"two rows for one line: {files(b, 1)}"
    assert pages(b, 1) == [("Theory", 4, 6), ("MCQs", 7, 9)]


def _text(pdf):
    with pymupdf.open(pdf) as d:
        return [p.get_text() for p in d]


def test_1_the_real_export_writes_the_rows(make_backend, tmp_path):  # noqa: F811
    b = make_backend(part_finder=_finds_nothing)
    e = _sure_book(b, tmp_path / "ABC.pdf", ["Sets", "Algebra", "Geometry"])
    assert wait_until(lambda: not e.parts_running and not e.quality_running)
    secs = e.plan.sections
    a, g, h = (s.start_page for s in secs)
    gap = (80 + 6 * 20 + 6) / 595                    # the white between two printed lines
    secs[0].subsections = [P(a, name="Theory"), P(a + 1, gap), P(a + 3, name="Answers")]
    secs[1].subsections = [P(g + 1), P(g + 2, name="Answers", hand=True), P(g + 3, name="Revision", cut=False)]
    secs[2].subsections, secs[2].included = [P(h + 1)], False
    b._refresh_plan()
    v = b.partRowsVm
    v.select(0, 1)
    v.nudgeEnd(-1)                                   # and one edit of his own: Answers begins a page earlier
    v.rename("My MCQs")
    shown = [(si, r) for si in (0, 1) for r in files(b, si)]
    assert v.partCount == len(shown) == 6
    done = []
    b.exportFinished.connect(lambda text, ok: done.append((text, ok)))
    b.exportAs(True)
    assert wait_until(lambda: done and not b.exporting) and done[0][1], done
    out = tmp_path / "ABC"
    got = [p for p in _written(out) if p.parent != out]
    assert len(got) == v.partCount
    by_chapter = {}
    for p in got:
        by_chapter.setdefault(p.parent.name, []).append(p)
    ordered = [p for _, ps in sorted(by_chapter.items())
               for p in sorted(ps, key=lambda p: int(p.stem.split("Part ")[1].split()[0]) if "Part " in p.stem else 0)]
    for (si, r), p in zip(shown, ordered):
        text = _text(p)
        assert len(text) == r["toPage"] - r["page"] + 1, (r, p.name)
        assert not r["name"] or p.stem.endswith(r["name"]), (r["name"], p.name)
        first = f"of page {r['page'] - secs[si].start_page + 1}."
        assert first in text[0], (r, text[0][:80])
    # every printed line of a chapter is in exactly one of its part files
    with pymupdf.open(e.plan.pdf_path) as d:
        for si, ps in enumerate(ps for _, ps in sorted(by_chapter.items())):
            s = secs[si]
            want = sorted(ln for n in range(s.start_page, s.end_page + 1) for ln in d[n - 1].get_text().splitlines())
            assert sorted(ln for p in ps for t in _text(p) for ln in t.splitlines()) == want, s.title


# ================================================================ 2 the part in front: the right one or none

def _two(**kw):
    return [C(1, 9, P(3), P(6, 0.5, name="Answers"), title="One", **kw),
            C(10, 18, P(12, name="Theory"), P(15, 0.5, name="Case-Based"), title="Two", **kw)]


def front(v):
    return (v.name, v.startPage, v.endPage) if v.selected else None


def test_2_picking_a_part_and_picking_its_chapter(made):
    b, e, v = made(*_two())
    assert not v.selected and v.selectedKey == NONE and v.title == "" and v.endY == 1.0
    v.select(1, 0)
    assert front(v) == ("Theory", 12, 15) and b.selectedSection == 1 and v.selectedKey == 0
    assert v.heading == "Part 2 of 3 in “Two”" and (v.beforeName, v.afterName) == ("Part 1", "Case-Based")
    assert v.startY == 0.0 and v.endY == 0.5
    b.selectSection(1)                              # the chapter it is in
    assert not v.selected
    v.select(0, TOP)
    assert front(v) == ("", 1, 2) and v.title == "Part 1" and not v.canMoveStart and not v.canJoinBefore
    for bad in ((9, 0), (-1, 0), (0, 7), (0, NONE)):
        v.select(*bad)                              # no such part: nothing happens
        assert front(v) == ("", 1, 2)
    b.selectBook(1)
    assert not v.selected
    b.selectBook(0)
    assert not v.selected


def test_2_undo_of_an_edit_in_another_chapter_leaves_no_wrong_part(made):
    """He edits chapter 2, looks at a part of chapter 1, presses Ctrl+Z: Undo opens chapter 2."""
    b, e, v = made(*_two())
    b.selectSection(1)
    b.renameSection("Two, renamed", "2")
    v.select(0, 0)
    assert front(v) == ("MCQs", 3, 6)
    b.undoEdit()
    assert front(v) in (None, ("MCQs", 3, 6)), f"in front now: {front(v)} of {v.heading}"
    b.redoEdit()
    assert front(v) in (None, ("MCQs", 3, 6)), f"in front now: {front(v)} of {v.heading}"


def test_2_a_new_part_search_never_leaves_another_part_in_front(made):
    b, e, v = made(*_two())
    v.select(0, 0)
    found = copy.deepcopy(e.plan)                    # the same place found again: it stays
    b._parts_done(e, e.generation, found, copy.deepcopy(e.plan), "", {})
    assert front(v) == ("MCQs", 3, 6)
    found = copy.deepcopy(e.plan)                    # MCQs is not found any more, a Revision further on is
    found.sections[0].subsections = [P(5, name="Revision"), P(6, 0.5, name="Answers")]
    b._parts_done(e, e.generation, found, copy.deepcopy(e.plan), "", {})
    assert front(v) is None, f"MCQs was picked; now in front: {front(v)}"


@pytest.mark.parametrize("do", ["drop", "whole", "leave out", "join chapters", "split before", "split after",
                                "chapter start", "chapter end", "remove", "again"])
def test_2_after_anything_else_the_part_is_right_or_gone(made, do):
    b, e, v = made(*_two())
    v.select(1, 0)
    acts = {"drop": lambda: b.dropPart(1, 0), "whole": b.toggleWhole, "leave out": b.toggleIncluded,
            "join chapters": b.mergeWithPrevious, "split before": lambda: b.splitSectionAt(12),
            "split after": lambda: b.splitSectionAt(14), "chapter start": lambda: b.moveStartTo(11),
            "chapter end": lambda: b.moveEndTo(14), "remove": lambda: b.removeBook(0), "again": lambda: b._start(e)}
    acts[do]()
    b._refresh_plan()

    def right():
        if not v.selected:
            return
        assert v.name == "Theory" and v.startPage == 12, front(v)
        assert any(r["k"] == v.selectedKey and r["name"] == "Theory" for r in rows(b, b.selectedSection))
    right()
    assert (do in ("drop", "whole", "remove", "again")) <= (not v.selected)
    assert (do in ("leave out", "join chapters", "split after", "chapter start")) <= v.selected
    if do not in ("remove", "again"):
        b.undoEdit()
        right()
        b.redoEdit()
        right()


def test_2_undo_of_a_move_a_name_and_a_join_keeps_the_part(made):
    b, e, v = made(*_two())
    v.select(0, 1)
    v.nudgeStart(1)
    v.rename("Mine")
    assert front(v) == ("Mine", 7, 9)
    b.undoEdit()
    assert front(v) == ("Answers", 7, 9)
    b.undoEdit()
    assert front(v) == ("Answers", 6, 9) and v.startY == 0.5
    b.redoEdit()
    assert front(v) == ("Answers", 7, 9)
    v.joinBefore()
    assert front(v) == ("MCQs", 3, 9)
    b.undoEdit()
    assert front(v) == ("MCQs", 3, 6)


SCREEN = ("selected", "selectedKey", "title", "name", "kind", "heading", "startPage", "endPage", "startY", "endY",
          "beforeName", "afterName", "isCheck", "makesFile", "canMoveStart", "canMoveEnd", "canJoinBefore",
          "openChapters", "anyParts", "allOpen", "seen", "seenCount", "partCount")


def _screen(v):
    """What the window shows: QML reads these again only when `changed` comes."""
    now = {}

    def read():
        now.update({n: getattr(v, n) for n in SCREEN})
    v.changed.connect(read)
    read()
    return now


def _stale(v, shown):
    return {n: (shown[n], getattr(v, n)) for n in SCREEN if shown[n] != getattr(v, n)}


def test_2_the_screen_is_told_when_the_part_in_front_goes_away(made):
    """A part looked at before, picked again, and gone with the Undo of a name in another chapter:
    everything `_follow` compares is as it was before the pick, so it said nothing."""
    b, e, v = made(C(1, 9, P(3), title="One"), *_two()[1:])
    shown = _screen(v)
    v.select(0, 0)
    b.selectSection(1)
    b.renameSection("Two, renamed", "2")
    v.select(0, 0)
    assert not _stale(v, shown)
    b.undoEdit()
    assert not _stale(v, shown), "shown on the screen, and the truth"


def test_2_the_screen_is_told_of_the_next_parts_new_name(made):
    b, e, v = made(*_two())
    shown = _screen(v)
    v.select(0, 1)
    v.rename("First name")
    v.rename("Second name")
    v.select(0, 0)
    assert shown["afterName"] == "Second name"
    b.undoEdit()
    assert v.afterName == "First name" and not _stale(v, shown)
    b.undoEdit()
    assert v.afterName == "Answers" and not _stale(v, shown), "shown on the screen, and the truth"


# ================================================================ 3 moving an edge moves the neighbour's

def test_3_the_neighbour_follows_and_the_outer_edges_do_not(made):
    b, e, v = made(*_two())
    v.select(0, 0)                                  # MCQs, p. 3 to 6 (0.5)
    v.nudgeStart(-1)
    assert pages(b, 0) == [("", 1, 1), ("MCQs", 2, 6), ("Answers", 6, 9)] and "ends on page 1" in b.said[-1]
    v.moveEndTo(7)
    assert pages(b, 0) == [("", 1, 1), ("MCQs", 2, 7), ("Answers", 8, 9)]
    assert "now ends on page 7" in b.said[-1] and "starts on page 8" in b.said[-1]
    assert edges(b, 0) == [(1, 0.0), (2, 0.0), (8, 0.0), (10, 0.0)] and steps(b, e) == 2
    assert all(x.by_hand and x.cut and x.certainty == Certainty.SURE for x in e.plan.sections[0].subsections)


def test_3_whole_pages_with_the_two_buttons(made):
    b, e, v = made(C(1, 9, P(3, 0.4), P(6, 0.5, name="Answers")))
    v.select(0, 0)
    v.endAtFoot()
    assert edges(b, 0) == [(1, 0.0), (3, 0.4), (7, 0.0), (10, 0.0)]
    v.startAtTop()
    assert edges(b, 0) == [(1, 0.0), (3, 0.0), (7, 0.0), (10, 0.0)] and steps(b, e) == 2
    v.endAtFoot()
    v.startAtTop()                                  # nothing left to do: no step
    assert steps(b, e) == 2


REFUSED = [(TOP, "nudgeStart 1"), (TOP, "nudgeStart -1"), (1, "nudgeEnd -1"), (1, "nudgeEnd 1"),
           (0, "moveStartTo 1"), (0, "moveStartTo 0"), (0, "moveStartTo -5"), (0, "moveStartTo 7"), (0, "moveStartTo 99"),
           (0, "moveEndTo 9"), (0, "moveEndTo 99"), (0, "moveEndTo 2"), (0, "moveEndTo -1"),
           (TOP, "moveEndTo 0"), (TOP, "moveEndTo 6"), (1, "moveStartTo 10"), (1, "moveStartTo 3")]


def test_3_a_refused_move_says_why_and_changes_nothing(made):
    b, e, v = made(*_two())
    was = state(e)
    for k, do in REFUSED:
        v.select(0, k)
        was_front = front(v)
        b.said.clear()
        name, page = do.split()
        getattr(v, name)(int(page))
        assert state(e) == was and steps(b, e) == 0 and front(v) == was_front and not e.unexported, (k, do)
        assert len(b.said) == 1 and b.said[0].strip(), f"{do} on part {k} was refused without a word"


def test_3_a_move_past_a_bookmark_leaves_the_bookmark_alone(made):
    b, e, v = made(C(1, 9, P(3), P(5, 0.5, cut=False, name="Revision"), P(7, name="Answers")))
    v.select(0, 2)
    v.nudgeStart(-2)
    assert pages(b, 0) == [("", 1, 2), ("MCQs", 3, 4), ("Answers", 5, 9)]
    kept = next(x for x in e.plan.sections[0].subsections if x.title == "Revision")
    assert (kept.start_page, kept.start_y, kept.cut, kept.by_hand) == (5, 0.5, False, False)
    same_as_export(b, e)


def test_3_a_short_part_at_the_foot_of_a_page_is_not_swallowed(made):
    """MCQs begins at the foot of page 5; the part after it is moved to the top of page 6."""
    b, e, v = made(C(1, 9, P(5, 0.985), P(8, name="Answers")))
    v.select(0, 1)
    v.moveStartTo(6)
    assert [r["name"] for r in files(b, 0)] == ["", "MCQs", "Answers"], "a part is gone after a move of its neighbour"


def test_3_moving_a_part_off_a_rescanned_page_makes_no_new_part(made):
    """Two headings on the page he rescanned: the second one's part holds the page, the first is a row
    with no file. Moving that part's start must move one edge, not bring the first one out."""
    b, e, v = made(C(1, 9, P(5, 0.3), P(5, 0.7, name="Answers")), rescans=(5,))
    assert pages(b, 0) == [("", 1, 4), ("Answers", 5, 9)]
    v.select(0, 1)
    v.nudgeStart(1)
    assert pages(b, 0) == [("", 1, 5), ("Answers", 6, 9)], b.said[-1]


NAMES = ["Theory", "MCQs", "Answers", "Case-Based", "Revision", "Notes one", "Notes two", "Notes three"]


def _random_book(rng):
    """Two to four chapters, some meeting part-way down a page, with lines of every sort. Lines are at
    least a tenth of a page apart (closer ones of the finder are one part: partnames.give_way)."""
    secs, page, y = [], 1, 0.0
    for c in range(rng.randint(2, 4)):
        last = page + rng.randint(2, 9)
        end = 1.0 if rng.random() < 0.6 else rng.choice([0.2, 0.5, 0.8])
        spots = [(p, q) for p in range(page, last + 1) for q in (0.0, 0.25, 0.45, 0.65, 0.88)
                 if (page, y) < (p, q) < (last, end) and not (p == page and q - y < 0.05)
                 and not (p == last and end - q < 0.05)]
        lines = [P(p, q, name=n, hand=rng.random() < 0.3, cut=rng.random() < 0.8, check=rng.random() < 0.3)
                 for (p, q), n in zip(rng.sample(spots, min(len(spots), rng.randint(0, 5))), rng.sample(NAMES, 5))]
        if rng.random() < 0.5:
            lines.append(P(page, y, name="Examples", hand=rng.random() < 0.3))
        secs.append(C(page, last, *sorted(lines, key=lambda x: (x.start_page, x.start_y)), y0=y, y1=end,
                      hand_only=rng.random() < 0.15, title=f"Chapter {c}"))
        page, y = (last + 1, 0.0) if end == 1.0 else (last, end)
    if y:                                            # the last page belongs to the last chapter
        secs[-1].end_y = 1.0
    return secs


@pytest.mark.parametrize("seed", range(8))
def test_3_hundreds_of_random_moves_lose_nothing(made, seed):
    """Every move against a list of edges worked out here; then all of it back and forward again."""
    rng = random.Random(1000 + seed)
    b, e, v = made(*_random_book(rng))
    assert not e.plan.check()
    history, moved = [state(e)], 0
    for _ in range(60):
        with_files = [i for i in range(len(e.plan.sections)) if files(b, i)]
        if not with_files:
            return
        si = rng.choice(with_files)
        r = rng.choice(files(b, si))
        v.select(si, r["k"])
        assert v.selected and v.startPage == r["page"]
        s, i = e.plan.sections[si], r["n"] - 1
        was, was_edges, others = state(e), edges(b, si), [edges(b, j) for j in with_files if j != si]
        spans = [(x.start_page, x.start_y, x.end_page, x.end_y) for x in e.plan.sections]
        start = rng.random() < 0.5
        name, edge, now = ("Start", i, r["page"]) if start else ("End", i + 1, r["toPage"])
        by = rng.choice([-3, -2, -1, 1, 2, 3])
        n0 = steps(b, e)
        b.said.clear()
        if rng.random() < 0.5:
            getattr(v, "nudge" + name)(by)
        else:
            getattr(v, f"move{name}To")(now + by)
        at = (now + by + (0 if start else 1), 0.0)
        there = any(not x.cut and (x.start_page, x.start_y) == at or x.start_page == at[0] and x.start_y == at[1]
                    for x in s.subsections)
        inside = 0 < edge < len(was_edges) - 1 and was_edges[edge - 1] < at < was_edges[edge + 1]
        if state(e) != was:
            assert inside and at != was_edges[edge]
            want = [*was_edges[:edge], at, *was_edges[edge + 1:]]
            assert edges(b, si) == want, (r["title"], name, by, was_edges)
            assert steps(b, e) == n0 + 1 and v.selected and v.selectedKey != NONE
            assert v.title == r["title"] and v.heading.startswith(f"Part {r['n']} of {len(was_edges) - 1} ")
            history.append(state(e))
            moved += 1
        else:
            assert steps(b, e) == n0 and b.said, "refused without a word, or a step for nothing"
            if inside and at != was_edges[edge]:
                assert there, f"a good move was refused: {b.said}"
        assert [(x.start_page, x.start_y, x.end_page, x.end_y) for x in e.plan.sections] == spans
        assert [edges(b, j) for j in with_files if j != si] == others
        same_as_export(b, e)
        assert not e.plan.check()
    for _round in range(2):
        for i in range(len(history) - 2, max(-1, len(history) - 2 - b.UNDO_DEPTH), -1):
            b.undoEdit()
            assert state(e) == history[i], f"Undo of move {i + 1}"
            same_as_export(b, e)
        first = max(0, len(history) - 1 - b.UNDO_DEPTH)
        for i in range(first + 1, len(history)):
            b.redoEdit()
            assert state(e) == history[i], f"Redo of move {i}"
    assert moved == len(history) - 1


def test_3_the_random_moves_are_not_all_refused(made):
    """The test above would pass over a screen where nothing moves."""
    done = 0
    for seed in range(4):
        rng = random.Random(1000 + seed)
        b, e, v = made(*_random_book(rng))
        for si in range(len(e.plan.sections)):
            for r in files(b, si)[1:]:
                n = steps(b, e)
                v.select(si, r["k"])
                v.nudgeStart(1)
                done += steps(b, e) - n
    assert done > 8


@pytest.mark.parametrize("seed", range(12))
def test_3_any_edits_in_any_order_keep_rows_files_and_undo_together(made, seed):
    """Parts moved, named, joined, chapters joined, split, moved, kept whole, a part search, Undo and Redo,
    in any order, in a book with a rescanned page: no crash, no lost page, the rows always the files."""
    rng = random.Random(7000 + seed)
    secs = _random_book(rng)
    rescan = next((x.start_page for s in secs for x in s.subsections if s.start_page < x.start_page < s.end_page), 2)
    for s in secs:                                   # a line of his part-way down that page is refused elsewhere
        for x in s.subsections:
            x.by_hand = x.by_hand and x.start_page != rescan
    b, e, v = made(*secs, rescans=(rescan,))
    ops = {
        "v.nudgeStart": lambda: v.nudgeStart(rng.choice([-2, -1, 1, 2])),
        "v.nudgeEnd": lambda: v.nudgeEnd(rng.choice([-2, -1, 1, 2])),
        "v.startAtTop": v.startAtTop, "v.endAtFoot": v.endAtFoot, "v.joinBefore": v.joinBefore, "v.joinNext": v.joinNext,
        "v.rename": lambda: v.rename(rng.choice(["Alpha", "Beta", "Gamma", "", "Delta"]) + str(rng.randint(1, 99))),
        "v.looksRight": v.looksRight, "v.step": lambda: v.step(rng.choice([-1, 1])),
        "b.nudgeStart": lambda: b.nudgeStart(rng.choice([-1, 1])), "b.nudgeEnd": lambda: b.nudgeEnd(rng.choice([-1, 1])),
        "b.toggleWhole": b.toggleWhole, "b.toggleIncluded": b.toggleIncluded, "b.mergeWithNext": b.mergeWithNext,
        "b.splitSectionAt": lambda: b.splitSectionAt(b._section().start_page + rng.randint(1, 4)),
        "search": lambda: b._parts_done(e, e.generation, copy.deepcopy(e.plan), copy.deepcopy(e.plan), "", {}),
        "undo": b.undoEdit, "redo": b.redoEdit}
    names = [n for n in ops for _ in range(3 if n[:2] == "v." and "join" not in n else 1)]
    done, parts_edits = [], 0
    for _ in range(120):
        si = rng.randrange(len(e.plan.sections))
        have = rows(b, si)
        if have:
            v.select(si, rng.choice(have)["k"])
        else:
            b.selectSection(si)
        name, was, n0 = rng.choice(names), state(e), steps(b, e)
        n_files = v.partCount
        ops[name]()
        done.append(name)
        now = state(e)
        if name not in ("undo", "redo", "search"):
            assert steps(b, e) == n0 + (now != was) or steps(b, e) == n0 == b.UNDO_DEPTH, done[-5:]
            if now != was and steps(b, e) > n0:
                parts_edits += name[0] == "v"
                assert name[0] == "b" or v.partCount >= n_files - (2 if "join" in name else 0), done[-5:]
                b.undoEdit()
                assert state(e) == was, f"Undo of {name}"
                b.redoEdit()
                assert state(e) == now, f"Redo of {name}"
        elif name == "search":
            def his(book):                           # his lines stay (guesses may take their kind's name and cut)
                return [[x for x in s["subsections"] if x["by_hand"]] for s in book]
            assert his(now) == his(was)
        assert not e.plan.check(), done[-5:]
        same_as_export(b, e)
        for i in range(len(e.plan.sections)):
            edges(b, i)
        if v.selected:
            assert any(r["k"] == v.selectedKey and (r["name"], r["page"], r["toPage"]) == front(v)
                       for r in rows(b, b.selectedSection)), f"in front, but not in the list: {front(v)}"
    assert parts_edits > 5, "next to nothing was tried"


# ================================================================ 4 his line from then on

@pytest.mark.parametrize("do", ["start", "end", "name"])
def test_4_a_guess_he_touched_is_his_and_does_not_come_back(made, do):
    b, e, v = made(C(1, 12, P(4, 0.4, check=True), P(8, 0.3, name="Answers", check=True)))
    found = copy.deepcopy(e.plan)                    # what the part search will find again
    v.select(0, 0)
    if do == "name":
        v.rename("Mine")
    else:
        v.nudgeStart(2) if do == "start" else v.nudgeEnd(-2)
    subs = e.plan.sections[0].subsections
    x = subs[1] if do == "end" else subs[0]
    assert x.by_hand and x.cut and x.certainty == Certainty.SURE
    want = edges(b, 0)
    if do != "name":
        old = P(8, 0.3) if do == "end" else P(4, 0.4)
        assert partnames.is_dropped(e.plan.sections[0], old)
    b._parts_done(e, e.generation, found, copy.deepcopy(e.plan), "", {})
    assert edges(b, 0) == want and len(want) == 4, "the search brought the old line back"


def test_4_a_part_named_on_a_rescanned_page_does_not_come_back(made):
    """Named, the line goes to the page's top (saved whole); its old place is remembered as keep() does,
    or the next search brings it back and, with the rescan taken off, the page is cut twice."""
    b, e, v = made(C(1, 12, P(4, 0.4)), rescans=(4,))
    found = copy.deepcopy(e.plan)
    v.select(0, 0)
    v.rename("Mine")
    _keep_hand_parts(e.plan.sections, found.sections)
    assert [(x.start_page, x.start_y, x.title) for x in found.sections[0].subsections] == [(4, 0.0, "Mine")]


# ================================================================ 5 joining

def test_5_each_join_takes_exactly_one_line_out(made):
    b, e, v = made(*_odd_book())
    for si in range(len(e.plan.sections)):
        for r in files(b, si):
            for before in (True, False):
                was, lines, n = pages(b, si), len(e.plan.sections[si].subsections), steps(b, e)
                was_edges, was_state = edges(b, si), state(e)
                v.select(si, r["k"])
                b.said.clear()
                v.joinBefore() if before else v.joinNext()
                gone = r["n"] - 1 if before else r["n"]           # the edge that goes
                if not 0 < gone < len(was):
                    assert state(e) == was_state and steps(b, e) == n and b.said
                    continue
                left = edges(b, si)
                assert len(e.plan.sections[si].subsections) == lines - 1 and steps(b, e) == n + 1
                if len(was) == 2:
                    assert left == [] and not v.selected, "one piece now: the chapter itself is in front"
                else:
                    assert left == was_edges[:gone] + was_edges[gone + 1:]
                    assert front(v) == (was[gone - 1][0], was[gone - 1][1], was[gone][2])
                same_as_export(b, e)
                b.undoEdit()
                assert state(e) == was_state


def test_5_joining_beside_a_second_heading_on_a_rescanned_page(made):
    b, e, v = made(C(1, 9, P(5, 0.3), P(5, 0.7, name="Answers"), P(8, name="Revision")), rescans=(5,))
    v.select(0, 1)
    v.joinBefore()
    assert pages(b, 0) == [("", 1, 7), ("Revision", 8, 9)], "the join left as many parts as before"


def test_5_joining_his_one_line_away_does_not_take_the_other_parts_too(made):
    """"Project Work" has parts only since he drew a line in it (Section.whole)."""
    b, e, v = made(C(1, 9, P(3), P(5, name="Revision", hand=True), P(7, name="Answers"), title="Project Work"))
    assert len(files(b, 0)) == 4
    v.select(0, 1)
    v.joinBefore()
    assert pages(b, 0) == [("", 1, 2), ("MCQs", 3, 6), ("Answers", 7, 9)]


# ================================================================ 6 names

@pytest.mark.parametrize("typed, name, kind", [
    ("mcq", "MCQs", SubKind.OBJECTIVE), ("Multiple Choice Questions", "MCQs", SubKind.OBJECTIVE),
    ("  case study ", "Case-Based", SubKind.CASE_STUDY), ("exercise", "Exercises", SubKind.EXERCISES),
    ("My own  sums", "My own sums", SubKind.ANSWERS), ("", "", SubKind.ANSWERS)])
def test_6_names(made, typed, name, kind):
    b, e, v = made(*_two())
    v.select(0, 1)
    was = edges(b, 0)
    v.rename(typed)
    x = e.plan.sections[0].subsections[1]
    assert (v.name, partnames.name_of(x), x.kind) == (name, name, kind) and v.title == (name or "Part 3")
    assert edges(b, 0) == was and steps(b, e) == 1
    same_as_export(b, e)
    v.rename(typed)                                  # the same again: nothing to do
    assert steps(b, e) == 1
    b.undoEdit()
    assert v.name == "Answers" and not e.plan.sections[0].subsections[1].by_hand


def test_6_the_nameless_first_part_gets_a_name(made):
    b, e, v = made(C(1, 4, y1=0.3, title="Before"), C(4, 9, P(6), y0=0.3))
    v.select(1, TOP)
    v.rename("")
    assert steps(b, e) == 0
    v.rename("theory")
    assert pages(b, 1) == [("Theory", 4, 5), ("MCQs", 6, 9)] and v.selectedKey == 0 and v.name == "Theory"
    assert edges(b, 1) == [(4, 0.3), (6, 0.0), (10, 0.0)] and not v.canMoveStart
    same_as_export(b, e)
    b.undoEdit()
    assert v.selectedKey == TOP and v.name == "" and len(e.plan.sections[1].subsections) == 1


def test_6_a_name_never_takes_the_next_part_away(made):
    """Two headings of one kind 8% of a page apart, read as two parts: naming one keeps both files."""
    b, e, v = made(C(1, 9, P(4, 0.40), P(4, 0.48, name="Notes")))
    was = edges(b, 0)
    v.select(0, 1)
    v.rename("MCQs")
    assert edges(b, 0) == was, "naming a part took the part before it away"


def test_6_naming_on_a_rescanned_page_moves_only_to_its_top(made):
    b, e, v = made(C(1, 9, P(4, 0.4), P(7, 0.3, name="Answers")), rescans=(4,))
    v.select(0, 0)
    was = edges(b, 0)
    v.rename("Mine")
    assert edges(b, 0) == was and [(x.start_page, x.start_y) for x in e.plan.sections[0].subsections] == [(4, 0.0), (7, 0.3)]
    same_as_export(b, e)


def test_6_naming_a_bookmark_does_not_put_two_lines_in_one_place(made):
    """His part begins at the top of the page he rescanned; a heading further down it makes no file.
    Review leaves that one where it is; two lines at one place would hide his own part."""
    b, e, v = made(C(1, 9, P(5, name="Answers", hand=True), P(5, 0.6)), rescans=(5,))
    k = next(r["k"] for r in rows(b, 0) if not r["cuts"])
    v.select(0, k)
    v.rename("Mine")
    places = [(x.start_page, x.start_y) for x in e.plan.sections[0].subsections]
    assert len(set(places)) == len(places), f"two lines at one place: {places}"
    assert "Answers" in [r["name"] for r in files(b, 0)], f"his own part makes no file now: {files(b, 0)}"


# ================================================================ 7 ticks

def test_7_looking_ticks_and_is_no_edit(made):
    b, e, v = made(*_two())
    assert (v.seenCount, v.partCount) == (0, 6)
    v.select(0, 0)
    v.select(0, 0)
    v.select(1, TOP)
    assert (v.seenCount, v.partCount) == (2, 6)
    assert not e.unexported and steps(b, e) == 0
    assert {r["place"]: v.seen.get(r["place"], False) for si in (0, 1) for r in files(b, si)} == {
        "1:0": False, "3:0": True, "6:0.5": False, "10:0": True, "12:0": False, "15:0.5": False}
    b.selectBook(1)
    assert (v.seenCount, v.partCount) == (0, 3)      # its own ticks


def test_7_ticks_follow_a_moved_edge_from_both_sides(made):
    b, e, v = made(*_two())
    v.select(0, 1)
    v.nudgeStart(1)
    assert v.seenCount == 1
    v.select(0, 0)
    v.nudgeEnd(-2)                                   # moves the start of a part already looked at
    assert pages(b, 0)[1:] == [("MCQs", 3, 4), ("Answers", 5, 9)] and v.seenCount == 2


def test_7_a_part_not_looked_at_gets_no_tick_from_a_move(made):
    b, e, v = made(*_two())
    v.select(0, 0)
    v.nudgeEnd(2)
    assert v.seenCount == 1 and not v.seen.get("9:0")


def test_7_undo_of_a_move_keeps_the_ticks(made):
    b, e, v = made(*_two())
    v.select(0, 1)                                   # Answers looked at, then MCQs
    v.select(0, 0)
    v.nudgeEnd(1)
    assert v.seenCount == 2
    b.undoEdit()
    assert v.seenCount == 2, "the part whose start came back lost its tick"
    b.redoEdit()
    assert v.seenCount == 2


def test_7_the_first_parts_tick_stays_when_the_chapters_start_moves(made):
    b, e, v = made(*_two())
    v.select(1, TOP)
    assert v.seenCount == 1
    b.selectSection(1)
    b.nudgeStart(1)
    assert v.seenCount == 1


def test_7_ticks_come_back_after_closing_and_go_with_analyse_again(session, tmp_path):  # noqa: F811
    b = session(part_finder=_finds_nothing)
    e = _sure_book(b, tmp_path / "ABC.pdf")
    assert wait_until(lambda: not e.parts_running and not e.quality_running)
    a = e.plan.sections[0].start_page
    e.plan.sections[0].subsections = [P(a, name="Theory"), P(a + 2, 0.4)]
    b._refresh_plan()
    edits = e.edits
    b.partRowsVm.select(0, 1)
    assert e.edits == edits
    b.shutdown()

    c = session(part_finder=_finds_nothing)
    f, v = c._entries[0], c.partRowsVm
    assert f.parts_seen == [f"{a + 2}:0.4"] and (v.seenCount, v.partCount) == (1, 2)
    v.select(0, 0)
    assert v.seenCount == 2
    c._reanalyse_now(f)
    assert wait_until(lambda: ready(c, f) and not f.parts_running)
    assert f.parts_seen == [] and v.seenCount == 0 and not v.selected


# ================================================================ 8 open chapters

def test_8_open_chapters_through_edits_undo_and_searches(made):
    b, e, v = made(*_two(), C(19, 25, P(21), title="Three"))
    assert v.openChapters == {} and v.anyParts and not v.allOpen
    v.setOpen(1, True)
    v.select(2, 0)                                   # picking a part opens its chapter
    assert sorted(v.openChapters) == ["1", "2"]
    v.setOpen(2, False)
    assert not v.selected and sorted(v.openChapters) == ["1"]
    v.setOpen(2, True)
    b.selectSection(0)
    b.splitSectionAt(5)                              # everything after it moves down the list
    assert sorted(v.openChapters) == ["2", "3"]
    b.undoEdit()
    assert sorted(v.openChapters) == ["1", "2"]
    b._parts_done(e, e.generation, copy.deepcopy(e.plan), copy.deepcopy(e.plan), "", {})
    assert sorted(v.openChapters) == ["1", "2"]
    b.selectBook(1)
    assert v.openChapters == {}
    v.setAllOpen(True)
    b.selectBook(0)
    assert sorted(v.openChapters) == ["1", "2"] and not v.allOpen
    v.toggleOpen(0)
    assert v.allOpen
    v.setAllOpen(False)
    assert v.openChapters == {}


def test_8_a_chapter_renamed_and_moved_stays_open_through_undo(made):
    b, e, v = made(*_two())
    v.setOpen(1, True)
    b.selectSection(1)
    b.renameSection("Another name", "2")
    b.nudgeStart(-1)
    b.toggleIncluded()
    assert list(v.openChapters) == ["1"]
    b.undoEdit()                                     # only "leave out" is taken back
    assert e.plan.sections[1].title == "Another name" and e.plan.sections[1].start_page == 9
    assert list(v.openChapters) == ["1"], "it closed by itself"


def test_8_step_walks_what_is_shown(made):
    b, e, v = made(*_two())
    v.setOpen(0, True)

    def here():
        return b.selectedSection, v.selectedKey
    walked = []
    b.selectSection(0)
    for _ in range(6):
        walked.append(here())
        v.step(1)
    # chapter 2 is closed: its parts are not walked
    assert walked == [(0, NONE), (0, TOP), (0, 0), (0, 1), (1, NONE), (1, NONE)]
    for want in ((0, 1), (0, 0), (0, TOP), (0, NONE), (0, NONE)):
        v.step(-1)
        assert here() == want
    b.selectBook(1)
    v.step(1)                                        # nothing picked yet: the first row
    assert here() == (0, NONE)


# ================================================================ 9 while the book is exported

def test_9_every_edit_waits_for_the_export(made):
    b, e, v = made(C(1, 12, P(3, 0.4, check=True), P(8, 0.3, name="Answers")))
    v.select(0, 0)
    was = state(e)
    for name, *args in (("nudgeStart", 1), ("nudgeEnd", 1), ("moveStartTo", 4), ("moveEndTo", 5), ("startAtTop",),
                        ("endAtFoot",), ("rename", "Mine"), ("joinBefore",), ("joinNext",), ("looksRight",)):
        b.said.clear()
        b._export_uid = e.uid
        try:
            getattr(v, name)(*args)
        finally:
            b._export_uid = 0
        assert state(e) == was and steps(b, e) == 0, name
        assert len(b.said) == 1 and "being exported" in b.said[0], (name, b.said)
        assert front(v) == ("MCQs", 3, 8), name
        getattr(v, name)(*args)                      # ... and the same click works afterwards
        assert state(e) != was and steps(b, e) == 1, name
        b.undoEdit()
        v.select(0, 0)
        assert state(e) == was
    b._export_uid = e.uid
    v.openInReview()
    b._export_uid = 0
    assert not b.partsVm.isOpen and front(v) == ("MCQs", 3, 8) and "being exported" in b.said[-1]


# ================================================================ 10 Review at the part

@pytest.mark.parametrize("k", [TOP, 0, 1])
def test_10_review_opens_on_that_very_part(made, k):
    b, e, v = made(C(1, 9, P(3, check=True), P(6, 0.5, name="Answers"), certainty=Certainty.CHECK), *_two()[1:])
    b.settings.subsection_files = True
    b._refresh_plan()                                # the chapter asks about itself and about MCQs
    ed, shown = b.partsVm, []
    ed.showPage.connect(shown.append)
    v.select(0, k)
    name, page, was = v.name, v.startPage, state(e)
    v.openInReview()
    assert ed.isOpen and ed.chapterIndex == 0 and ed.selectedKey == k
    assert (ed.selectedName, ed.selectedPage, shown[-1]) == (name, page, page)
    ed.rename("Changed there")
    assert v.partCount == 6 and ed.changeCount
    ed.throwAway()
    assert state(e) == was and not ed.isOpen
    v.select(0, k)
    ed.openSelected()                                # F9: at the part picked in the list
    assert ed.isOpen and ed.selectedKey == k
    ed.cancel()
    assert not ed.isOpen
    b.selectSection(1)
    ed.openSelected()
    assert ed.chapterIndex == 1 and ed.selectedKey == NONE
