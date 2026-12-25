"""A part line a hair below (or above) the place where its chapter starts IS the chapter's first part
(25 Dec 2026). It made a file of its own holding a blank strip before. Made-up books, off-screen."""
import copy
import random
from collections import Counter
from pathlib import Path

import pymupdf
import pytest

from splitplus.export import ExportOptions, export_book
from splitplus.export.exporter import _check_hand_cuts, _plan_jobs, chapter_parts, part_left_out, part_rows
from splitplus.fingerprint import fingerprint
from splitplus.library import corrections, learned
from splitplus.models import BookPlan, Section, SectionKind, SubKind, SubSection, at_top, top_line
from splitplus.pageedits import Source
from splitplus.subsections import partnames
from splitplus.ui.partrows import name_part
from tests.test_part_rows import C, P, edges, files, made, pages, rows, same_as_export  # noqa: F401
from tests.test_parts_editor import _open
from tests.test_ui_wiring import _sure_book, make_backend, own_appdata, qapp, wait_until  # noqa: F401

HAIR = 0.004
TOP = -1


def cuts(s, **kw):
    return [(p0, round(y0, 6), p1, round(y1, 6), x.short if x else None) for p0, y0, p1, y1, x in chapter_parts(s, **kw)]


# ------------------------------------------------------------------ the rule

@pytest.mark.parametrize("off", [0.003, -0.003, 0.0])
@pytest.mark.parametrize("y0", [0.0, 0.3])
@pytest.mark.parametrize("hand", [True, False])
def test_a_line_a_hair_from_the_start_is_the_first_part(y0, hand, off):
    if y0 + off < 0:
        return
    s = C(4, 9, P(4, y0 + off, "Theory", hand=hand), P(7), y0=y0)
    assert cuts(s) == [(4, y0, 6, 1.0, "Theory"), (7, 0.0, 9, 1.0, "MCQs")]
    assert chapter_parts(s)[0][4] is s.subsections[0]


def test_a_line_past_the_hair_is_a_part_of_its_own():
    s = C(4, 9, P(4, 0.3041, "Theory"), y0=0.3)
    assert cuts(s) == [(4, 0.3, 4, 0.3041, None), (4, 0.3041, 9, 1.0, "Theory")]


def test_a_line_in_the_hair_alone_leaves_the_chapter_in_one_piece():
    s = C(4, 9, P(4, 0.303, "Theory", hand=True), y0=0.3)
    assert cuts(s) == [(4, 0.3, 9, 1.0, "Theory")] and part_rows(s) == []


@pytest.mark.parametrize("first, second, wins", [
    (P(4, 0.301, "Theory"), P(4, 0.303, "Answers"), "Theory"),
    (P(4, 0.301, "Theory"), P(4, 0.303, "Answers", hand=True), "Answers"),
    (P(4, 0.301, "Theory", hand=True), P(4, 0.303, "Answers"), "Theory"),
    (P(4, 0.301, "Theory", hand=True), P(4, 0.303, "Answers", hand=True), "Theory"),
    (P(4, 0.301, "Theory", cut=False), P(4, 0.303, "Answers"), "Theory"),
    (P(4, 0.301, "Theory", cut=False), P(4, 0.303, "Answers", hand=True), "Answers"),
    (P(4, 0.303, "Theory"), P(4, 0.301, "Answers"), "Answers"),        # first on the page, not in the list
])
def test_two_lines_in_the_hair_are_one_part(first, second, wins):
    s = C(4, 9, first, second, P(7), y0=0.3)
    assert cuts(s) == [(4, 0.3, 6, 1.0, wins), (7, 0.0, 9, 1.0, "MCQs")]


def test_an_uncut_guess_there_names_the_first_part_and_cuts_nothing():
    s = C(4, 9, P(4, 0.303, "Theory", cut=False), y0=0.3)
    assert cuts(s) == [(4, 0.3, 9, 1.0, "Theory")]
    s.subsections.append(P(7))
    assert cuts(s) == [(4, 0.3, 6, 1.0, "Theory"), (7, 0.0, 9, 1.0, "MCQs")]


@pytest.mark.parametrize("how", ["only_hand", "hand_only"])
def test_where_only_his_lines_cut_a_guess_there_still_only_names_it(how):
    s = C(4, 9, P(4, 0.303, "Theory"), P(6), P(7, name="Answers", hand=True), y0=0.3)
    s.hand_only = how == "hand_only"
    assert cuts(s, only_hand=True if how == "only_hand" else None) \
        == [(4, 0.3, 6, 1.0, "Theory"), (7, 0.0, 9, 1.0, "Answers")]


def test_kept_whole_is_one_piece():
    s = C(4, 9, P(4, 0.303, "Theory", hand=True), P(7), y0=0.3, keep_whole=True)
    assert cuts(s) == [(4, 0.3, 9, 1.0, None)]


def test_on_a_rescanned_page():
    """Every guess on it begins with the page and the last one is the part, as before; his line in the
    hair is the first part and wins over them."""
    s = C(4, 9, P(4, 0.003, "Theory"), P(7))
    assert cuts(s, rescans=(4,)) == [(4, 0.0, 6, 1.0, "Theory"), (7, 0.0, 9, 1.0, "MCQs")]
    s = C(4, 9, P(4, 0.003, "Theory"), P(4, 0.5, "Answers"), P(7))
    assert cuts(s, rescans=(4,)) == [(4, 0.0, 6, 1.0, "Answers"), (7, 0.0, 9, 1.0, "MCQs")]
    s.subsections[0].by_hand = True
    assert cuts(s, rescans=(4,)) == [(4, 0.0, 6, 1.0, "Theory"), (7, 0.0, 9, 1.0, "MCQs")]


def test_a_chapter_that_starts_at_the_foot_of_a_page_starts_on_the_next():
    s = C(3, 9, P(4, 0.003, "Theory"), P(7), y0=1.0)
    assert cuts(s) == [(4, 0.0, 6, 1.0, "Theory"), (7, 0.0, 9, 1.0, "MCQs")]


# ------------------------------------------------------------------ left out

@pytest.mark.parametrize("hand", [True, False])
def test_the_lines_own_mark_leaves_the_first_part_out(hand):
    s = C(4, 9, P(4, 0.303, "Theory", hand=hand), P(7), y0=0.3)
    s.subsections[0].left_out = True
    assert [part_left_out(s, x[4]) for x in chapter_parts(s)] == [True, False]


def test_a_mark_of_the_nameless_first_part_goes_to_the_line_that_is_it_now():
    """Never exported again, and it does not leave out the part after it."""
    s = C(4, 9, P(4, 0.301, "Theory"), P(4, 0.303, "Answers", hand=True), P(7), y0=0.3, first_left_out=True)
    partnames.settle_left_out(s)
    assert not s.first_left_out and [x.left_out for x in s.subsections] == [False, True, False]
    assert [part_left_out(s, x[4]) for x in chapter_parts(s)] == [True, False]


def test_a_stale_mark_of_the_first_part_does_not_leave_out_pages_he_exports():
    s = C(4, 9, P(4, 0.303, "Theory", hand=True), P(7), y0=0.3, first_left_out=True)
    assert [part_left_out(s, x[4]) for x in chapter_parts(s)] == [False, False]


def test_left_out_in_the_list_one_undo_step_and_the_files_follow(made):  # noqa: F811
    b, e, v = made(C(1, 4, y1=0.3, title="Before"), C(4, 9, P(4, 0.303, "Theory"), P(7), y0=0.3))
    v.select(1, 0)
    assert v.name == "Theory" and (v.startPage, v.startY) == (4, 0.3) and not v.canMoveStart
    before = copy.deepcopy(e.plan.sections)
    v.toggleLeftOut()
    assert [r["leftOut"] for r in files(b, 1)] == [True, False] and v.partCount == 1
    (job,) = (j for j in _plan_jobs(e.plan, ExportOptions(subsection_files=True), "ABC", Path("C:/x")) if j.kind == "subsection")
    assert "MCQs" in job.stem and (job.segments[0].p0, job.segments[0].p1) == (7, 9)
    b.undoEdit()
    assert e.plan.sections == before and v.partCount == 2


# ------------------------------------------------------------------ the screens

def test_the_list_the_arrows_and_the_export_agree(made):  # noqa: F811
    b, e, v = made(C(1, 4, P(2), y1=0.3, title="Before"),
                   C(4, 9, P(4, 0.301, "Theory"), P(4, 0.303, "Answers", hand=True), P(7), y0=0.3))
    same_as_export(b, e)
    edges(b, 1)
    assert pages(b, 1) == [("Answers", 4, 6), ("MCQs", 7, 9)] and len(rows(b, 1)) == 2
    v.setAllOpen(True)
    b.selectSection(0)
    seen = []
    for _ in range(12):
        seen.append((b._sel, v.selectedKey))
        v.step(1)
    assert len(set(seen)) == 6, f"Down stopped or went in a circle: {seen}"


def test_review_shows_one_first_part_and_no_line_in_the_hair(made):  # noqa: F811
    b, e, _v = made(C(1, 4, y1=0.3, title="Before"),
                    C(4, 9, P(4, 0.303, "Theory", hand=True), P(4, 0.301, "Answers"), P(7), y0=0.3))
    ed = b.partsVm
    ed.openFor(1)
    assert [(r["n"], r["key"], r["name"]) for r in ed.parts.rows] == [(1, TOP, "Theory"), (2, 2, "MCQs")]
    assert [ln["k"] for r in ed._pages.rows for ln in r["lines"]] == [2]
    ed.select(TOP)
    ed.rename("Revision")
    assert sorted(x.short for x in e.plan.sections[1].subsections) == ["Answers", "MCQs", "Revision"] and pages(b, 1)[0] == ("Revision", 4, 6)


def test_naming_the_guess_that_is_the_first_part_needs_no_white_gap():
    s = C(4, 9, P(4, 0.303, "Theory"), P(7), y0=0.3)
    assert name_part(s, s.subsections[0], "Revision", gap_for=lambda x: None) == ""
    assert s.subsections[0].by_hand and cuts(s) == [(4, 0.3, 6, 1.0, "Revision"), (7, 0.0, 9, 1.0, "MCQs")]


def _part_way(b, tmp_path):
    """Chapter 2 begins part-way down page 4, in the white between two printed lines."""
    e = _sure_book(b, tmp_path / "ABC.pdf", ["Sets", "Algebra"])
    assert wait_until(lambda: not e.parts_running and not e.quality_running)
    one, two = e.plan.sections
    gaps = b.partsVm
    gaps._section = two
    from splitplus.subsections import cutline
    with pymupdf.open(e.plan.pdf_path) as d:
        g = cutline.page_gaps(d[two.start_page - 1])
    a, z = g.gaps[3]
    y = (a + z) / 2
    one.end_page, one.end_y, two.start_y = two.start_page, y, y
    for s in (one, two):
        s.subsections = []
    b._refresh_plan()
    return e, y


def test_a_click_or_a_drag_onto_the_start_changes_nothing(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e, y = _part_way(b, tmp_path)
    s = e.plan.sections[1]
    s.start_y = e.plan.sections[0].end_y = y - 0.002            # the gap's middle is a hair below the start
    s.subsections = [P(s.start_page + 1, 0.0, hand=True)]
    b._refresh_plan()
    said = []
    b.message.connect(said.append)
    ed = _open(b, e, 1)
    before = copy.deepcopy(e.plan.sections)
    ed.place(s.start_page, y)
    assert said[-1] == "The chapter's first part begins here already." and ed.selectedKey == TOP
    ed.move(0, s.start_page, y)
    assert said[-1] == "The chapter's first part begins here already."
    assert e.plan.sections == before and b.undoText == ""
    ed.select(TOP)
    ed.rename("Theory")                                         # and the first part can be named there
    assert cuts(s)[0][4] == "Theory" and len(cuts(s)) == 2


def test_keep_all_does_not_take_the_first_parts_name(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e, y = _part_way(b, tmp_path)
    s = e.plan.sections[1]
    s.start_y = e.plan.sections[0].end_y = y - 0.002
    s.subsections = [P(s.start_page, y - 0.002, "Theory"), P(s.start_page, y, "Answers"), P(s.start_page + 1, 0.0)]
    b._refresh_plan()
    said = []
    b.message.connect(said.append)
    ed = _open(b, e, 1)
    ed.keepAll()
    assert not [x for x in said if "stayed a guess" in x], "a guess that makes no part was counted"
    assert [(x.short, x.by_hand) for x in s.subsections] == [("Theory", False), ("Answers", False), ("MCQs", True)]
    assert [c[4] for c in cuts(s)] == ["Theory", "MCQs"]


def test_keep_all_leaves_a_guess_whose_gap_is_the_chapters_start(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e, y = _part_way(b, tmp_path)
    s = e.plan.sections[1]
    s.start_y = e.plan.sections[0].end_y = y - 0.002            # the gap's middle is a hair below the start
    s.subsections = [P(s.start_page, y - 0.002, "Theory"), P(s.start_page, y + 0.004, "Answers"), P(s.start_page + 1, 0.0)]
    b._refresh_plan()
    _open(b, e, 1).keepAll()
    assert [(x.short, x.by_hand) for x in s.subsections] == [("Theory", False), ("Answers", False), ("MCQs", True)]
    assert cuts(s)[0][4] == "Theory"


# ------------------------------------------------------------------ the export

def _pdf(path, n, lines=20):
    """Every printed line is a word of its own: p04l07."""
    d = pymupdf.open()
    for p in range(1, n + 1):
        pg = d.new_page(width=595, height=842)
        for k in range(lines):
            pg.insert_text((72, 60 + 38 * k), f"p{p:02d}l{k:02d}", fontsize=12)
    d.save(path, garbage=3, deflate=True)
    d.close()
    return path


@pytest.mark.parametrize("hand", [True, False])
@pytest.mark.parametrize("y0", [0.0, (60 + 38 * 6 - 22) / 842])
def test_every_printed_line_is_in_one_part_and_no_file_is_a_blank_strip(tmp_path, hand, y0):
    src = _pdf(tmp_path / "ABC.pdf", 9)
    before = C(1, 4, P(2), title="Before", number="1", y1=y0) if y0 else C(1, 3, P(2), title="Before", number="1")
    after = C(4, 9, P(4, y0 + 0.003, "Theory", hand=hand), P(6, (60 + 38 * 9 - 22) / 842, "MCQs", hand=hand),
              P(8, name="Answers"), title="After", number="2", y0=y0)
    plan = BookPlan(str(src), fingerprint(src), 9, sections=[before, after])
    r = export_book(plan, src, tmp_path / "out", ExportOptions(subsection_files=True))
    assert r.status.value == "done", r.message
    parts = [f for f in r.files if f.kind == "subsection"]
    assert len(parts) == 5
    words = Counter()
    for f in parts:
        with pymupdf.open(f.path) as d:
            here = [w[4] for pg in d for w in pg.get_text("words", clip=pg.rect)]
            assert here, f"{f.name} holds nothing"
            for pg in d:
                assert min(pg.get_pixmap(dpi=40).samples) < 160, f"a blank strip in {f.name}"
        words.update(here)
    want = {f"p{p:02d}l{k:02d}" for p in range(1, 10) for k in range(20)}
    assert words == Counter(dict.fromkeys(want, 1))
    names = [f.path.name for f in parts if "Theory" in f.path.name]
    assert len(names) == 1


def test_a_line_of_his_in_the_hair_cuts_nothing_so_it_is_never_refused_as_on_print(tmp_path):
    src = _pdf(tmp_path / "ABC.pdf", 9)
    on_print = (60 + 38 * 6 - 4) / 842
    plan = BookPlan(str(src), "1:x", 9, sections=[
        C(1, 4, y1=on_print - 0.003), C(4, 9, P(4, on_print, "Theory", hand=True), P(7), y0=on_print - 0.003)])
    with pymupdf.open(src) as d:
        _check_hand_cuts(d, plan, {})


@pytest.mark.parametrize("left", [False, True])
def test_the_export_record_gives_the_same_files_again(left):
    """His line in the hair, exported and opened again: the same parts, and left out as it was."""
    s = C(4, 9, P(4, 0.303, "Theory", hand=True), P(7, name="Answers", hand=True), y0=0.3)
    s.subsections[0].left_out = left
    hand, parts = corrections.hand_parts_of([s]), corrections.parts_of([s])
    again = C(4, 9, y0=0.3)
    learned._put_back_parts([again], hand)
    learned._put_back_parts_plan(BookPlan("x", "1:x", 9, sections=[again]), parts)
    assert cuts(again) == cuts(s) and len(cuts(s)) == 2
    assert [part_left_out(again, x[4]) for x in chapter_parts(again)] == [left, False]


def test_a_guess_left_out_in_the_hair_is_found_again_as_the_first_part():
    s = C(4, 9, P(4, 0.303, "Theory"), P(7), y0=0.3)
    s.subsections[0].left_out = True
    parts = corrections.parts_of([s])
    again = C(4, 9, y0=0.3)
    learned._put_back_parts_plan(BookPlan("x", "1:x", 9, sections=[again]), parts)
    again.subsections = [P(4, 0.303, "Theory"), P(7)]            # the part search's answer
    partnames.settle_left_out(again)
    assert [part_left_out(again, x[4]) for x in chapter_parts(again)] == [True, False]


# ------------------------------------------------------------------ nothing else changed

def _old_chapter_parts(s, only_hand=None, rescans=()):
    """chapter_parts of 2.15.0, word for word (its comments left out)."""
    def at(page, y):
        return (page + 1, 0.0) if y >= 1.0 - 1e-6 else (page, max(0.0, y))

    start, end = at(s.start_page, s.start_y), (s.end_page, s.end_y)
    if s.whole:
        return [(start[0], start[1], end[0], end[1], None)]
    if only_hand is None:
        only_hand = bool(getattr(s, "hand_only", False))
    subs = sorted(s.subsections, key=lambda x: (x.start_page, x.start_y))
    marks = []
    for sub in subs:
        if not sub.by_hand and (only_hand or not getattr(sub, "cut", True)):
            continue
        a = at(sub.start_page, sub.start_y)
        if not sub.by_hand and a[0] in rescans and start <= a < end and a[1] > 0.0:
            a = max(start, (a[0], 0.0))
            if any(m == a and x is not None and x.by_hand for m, x in marks):
                continue
        if start <= a < end:
            marks.append((a, sub))
    if not marks or marks[0][0] > start:
        top = next((x for x in subs if x.start_page == s.start_page
                    and abs(x.start_y - s.start_y) < 0.004), None)
        marks.insert(0, (start, top))
    out = []
    for k, (a, sub) in enumerate(marks):
        if k + 1 < len(marks):
            b = marks[k + 1][0]
            p1, y1 = (b[0] - 1, 1.0) if b[1] <= 0.0 else b
        else:
            p1, y1 = end
        if (p1, y1) <= a or (p1 < a[0]):
            continue
        out.append((a[0], a[1], p1, y1, sub))
    return out


def _made_up(rng, near_start):
    """A chapter with 0-6 lines anywhere in it, and with near_start one or two in the hair too."""
    p0 = rng.randint(2, 5)
    p1 = p0 + rng.randint(0, 5)
    y0 = rng.choice([0.0, 0.0, 0.3, round(rng.uniform(0.01, 0.5), 4), 1.0 if p1 > p0 else 0.0])
    y1 = rng.choice([1.0, 1.0, round(rng.uniform(0.6, 0.99), 4)])
    s = Section(p0, p1, SectionKind.CHAPTER, "Chapter", start_y=y0, end_y=y1, hand_only=rng.random() < 0.15,
                keep_whole=rng.choice([None] * 8 + [True, False]), first_left_out=rng.random() < 0.1)

    def line(p, y):
        return SubSection(p, y, rng.choice(list(SubKind)), f"T{rng.random()}", by_hand=rng.random() < 0.35,
                          cut=rng.random() < 0.8, left_out=rng.random() < 0.1)
    lines = [line(rng.randint(p0 - 1, p1 + 1), rng.choice([0.0, 0.0, 1.0, 0.5, round(rng.random(), 4), rng.random()]))
             for _ in range(rng.randint(0, 6))]

    def beside(x):
        first = (p0 + 1, 0.0) if y0 >= 1.0 - 1e-6 else (p0, y0)
        return any(x.start_page == p and abs(x.start_y - y) < HAIR + 1e-9 for p, y in (first, (p0, y0))) \
            or x.start_y >= 1.0 - 1e-6 and (x.start_page + 1, 0.0) == first
    s.subsections = [x for x in lines if not beside(x)]
    if near_start:
        s.subsections += [line(p0, min(1.0, max(0.0, y0 + rng.uniform(-0.0039, 0.0039))))
                          for _ in range(rng.randint(1, 2))]
    rng.shuffle(s.subsections)
    return s, {"only_hand": rng.choice([None, None, True, False]),
               "rescans": rng.sample(range(p0, p1 + 1), rng.randint(0, min(2, p1 - p0 + 1)))}


@pytest.mark.parametrize("seed", range(6))
def test_a_chapter_with_no_line_in_the_hair_is_cut_as_it_always_was(seed):
    rng = random.Random(seed)
    cut = 0
    for _ in range(300):
        s, how = _made_up(rng, near_start=False)
        want = _old_chapter_parts(s, **how)
        got = chapter_parts(s, **how)
        assert [x[:4] for x in got] == [x[:4] for x in want] and all(a[4] is b[4] for a, b in zip(got, want)), (s, how)
        cut += len(want) > 1
        # nor is one with a single line exactly where it starts
        if s.start_y < 1:
            s.subsections.append(SubSection(s.start_page, s.start_y, SubKind.THEORY, "Top", by_hand=rng.random() < 0.5,
                                            cut=rng.random() < 0.7))
            want, got = _old_chapter_parts(s, **how), chapter_parts(s, **how)
            assert [x[:4] for x in got] == [x[:4] for x in want] and all(
                a[4] is b[4] for a, b in zip(got, want)), (s, how)
    assert cut > 100, "too few of the made-up chapters are cut at all"


@pytest.mark.parametrize("seed", range(4))
def test_with_lines_in_the_hair_the_parts_still_are_the_whole_chapter_once(seed):
    rng = random.Random(100 + seed)
    changed = 0
    for _ in range(300):
        s, how = _made_up(rng, near_start=True)
        # (a line of his part-way down a rescan is refused by the export, and its parts overlap: as before)
        how["rescans"] = [p for p in how["rescans"] if not any(
            x.by_hand and x.start_page == p and 0 < x.start_y < 1 for x in s.subsections)]
        got, old = chapter_parts(s, **how), _old_chapter_parts(s, **how)

        def pos(p, y):
            return (p + 1, 0.0) if y >= 1.0 - 1e-6 else (p, y)
        at = pos(s.start_page, s.start_y)
        for p0, y0, p1, y1, _x in got:
            assert pos(p0, y0) == at, (s, how)
            assert pos(p1, y1) > at
            at = pos(p1, y1)
        assert at == pos(s.end_page, s.end_y)
        named = [id(x[4]) for x in got if x[4] is not None]
        assert len(named) == len(set(named)), "one line, two parts"
        assert not any(at_top(s, x[4]) for x in got[1:] if x[4] is not None)
        if not s.whole and top_line(s) is not None and top_line(s).by_hand:
            assert got[0][4] is top_line(s)
        # every other cut is where it was
        assert [x[:2] for x in got[1:]] == [x[:2] for x in old[1:] if not (
            x[0] == s.start_page and abs(x[1] - s.start_y) < HAIR)] or how["rescans"]
        changed += len(got) != len(old)
    assert changed > 50
