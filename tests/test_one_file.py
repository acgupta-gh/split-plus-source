"""One file per kind where a kind comes several times in a chapter (audit 2.16, 25; his pick of
27 Dec 2026: a tick beside each kind in the Parts plan, off at first).

A past-questions chapter that goes MCQs, Assertion-Reason, MCQs... gave ten small files; ticked, it
gives two, each holding exactly the pages those files would hold, in the book's order. What must
never happen: a page lost or doubled, a count on a button that is not the number of files, another
kind or another chapter's files changed. Exports are real, of made-up books; off-screen."""
import copy
import random
from pathlib import Path

import pymupdf
import pytest
from PySide6.QtCore import QObject, Qt
from PySide6.QtTest import QTest

from splitplus.export.exporter import (_all_jobs, _each_part, _of_unticked, _place_page_edits, _Refused, _set_recipes,
                                       chapter_parts, export_book, page_edits_refused, part_rows)
from splitplus.export.options import ExportOptions, MidPage
from splitplus.fingerprint import fingerprint
from splitplus.library import gather, learned
from splitplus.library.chapters import read_split_book
from splitplus.models import BookPlan, Section, SectionKind, SubKind, SubSection
from splitplus.pageedits import PageEdits
from splitplus.subsections import partnames
from splitplus.ui import bookstate, partsout
from splitplus.ui.partrows import rows_of
from tests.test_menus import _click, _press
from tests.test_part_kinds import _two_kinds
from tests.test_part_left_out import G, MID, book, files, leave, part_files  # noqa: F401
from tests.test_parts_plan import _dialog, _item, _plan, _record, demo, window  # noqa: F401
from tests.test_ui_wiring import _export, make_backend, make_book, own_appdata, qapp, wait_until  # noqa: F401

Y = 0.3, 0.6                     # white gaps of the made-up pages below


def _pdf(path, n):
    """Pages with a word in each third: "p3a" at the top, "p3b" in the middle, "p3c" at the foot."""
    d = pymupdf.open()
    for p in range(1, n + 1):
        pg = d.new_page(width=400, height=600)
        for y, w in ((90, "a"), (270, "b"), (480, "c")):
            pg.insert_text((40, y), f"p{p}{w}", fontsize=14)
    d.save(path)
    d.close()
    return path


def _alternating(path, n=12):
    """One chapter, 1-12: MCQs, Case-Based, MCQs, Case-Based, MCQs, Exercises; chapter 2 beside it."""
    s = Section(1, n, SectionKind.CHAPTER, "Past Questions", "1")
    s.subsections = [G(1, 0.0, "MCQs"), G(3, Y[0], "Case-Based"), G(3, Y[1], "MCQs"), G(6, 0.0, "Case-Based"),
                     G(7, Y[0], "MCQs"), G(10, 0.0, "Exercises")]
    t = Section(n + 1, n + 4, SectionKind.CHAPTER, "Ledger", "2")
    t.subsections = [G(n + 1, 0.0, "Theory"), G(n + 3, 0.0, "MCQs")]
    plan = BookPlan(str(path), "", n + 4, sections=[s, t])
    return plan


def _made(plan, out, **kw):
    """{file: [the words of each page as shown]} of a real export."""
    plan.fingerprint = fingerprint(Path(plan.pdf_path))
    r = export_book(plan, Path(plan.pdf_path), out, ExportOptions(subsection_files=True, book_name="Book", **kw))
    assert r.ok, r.message
    got = {}
    for f in r.files:
        with pymupdf.open(f.path) as d:
            got[f.name] = [pg.get_text("text", clip=pg.rect).split() for pg in d]
    return got, r


def _flat(pages):
    return [w for p in pages for w in p]


@pytest.fixture
def alt(tmp_path):
    p = _pdf(tmp_path / "Book.pdf", 16)
    return _alternating(p)


# ------------------------------------------------------------------------- the files

def test_each_kinds_parts_are_one_file_with_exactly_their_pages(alt, tmp_path):
    before, _r = _made(alt, tmp_path / "off")
    parts = [n for n in before if "/" in n and "Past" in n.split("/")[0]]
    assert len(parts) == 6
    for s in alt.sections:
        s.one_file = ["MCQs", "Case-Based"]
    now, r = _made(alt, tmp_path / "on")
    mine = [n for n in now if "/" in n and "Past" in n.split("/")[0]]
    assert [n[:-4].split(" - Ch-01 - ")[1] for n in mine] == ["Part 1 - MCQs", "Part 2 - Case-Based", "Part 3 - Exercises"]
    for name, k in (("MCQs", 0), ("Case-Based", 1), ("Exercises", 2)):
        want = [w for n in parts if name in n for w in _flat(before[n])]
        assert _flat(now[mine[k]]) == want and want
    # the chapters' own files, and the other chapter's parts, are word for word the same
    assert {n: w for n, w in now.items() if n not in mine} == {n: w for n, w in before.items() if n not in parts}
    assert sorted(_flat([_flat(now[n]) for n in mine])) == sorted(_flat([_flat(before[n]) for n in parts]))


def test_off_nothing_changes_and_the_tick_alone_does_not_touch_a_kind_that_comes_once(alt):
    o, here = ExportOptions(subsection_files=True), Path("C:/nowhere")

    def shape(p):
        jobs = _all_jobs(p, o, "Book", here)
        _set_recipes(p, jobs)
        return [(j.kind, j.title, j.stem, j.pages(), j.recipe, j.part_kind, [g.label for g in j.segments]) for j in jobs]
    want = shape(alt)
    for s in alt.sections:
        s.one_file = ["Exercises", "Theory", "Answers"]        # each comes once in a chapter
    assert shape(alt) == want


def test_a_bookmark_for_each_part_at_its_place(alt, tmp_path):
    alt.sections[0].one_file = ["MCQs"]
    _now, r = _made(alt, tmp_path / "on")
    f = next(f for f in r.files if f.name.endswith("Part 1 - MCQs.pdf"))
    with pymupdf.open(f.path) as d:
        toc = d.get_toc()
        assert [t[0] for t in toc] == [1, 1, 1] and [t[1] for t in toc] == ["MCQs (1)", "MCQs (2)", "MCQs (3)"]
        words = [d[t[2] - 1].get_text("text").split() for t in toc]
    # pages 1, 2, 3 (its top) | 3 (its foot), 4, 5 | 7 (from the middle), 8, 9
    assert [w[0] for w in words] == ["p1a", "p3c", "p7b"]
    assert f.cut_pages == [[3, 0.0, 0.3], [3, 0.6, 1.0], [7, 0.3, 1.0]] and f.part_kind == "MCQs"


def test_two_headings_are_the_bookmarks_and_two_names_stay_two_files(demo):
    plan = _plan(demo)
    _two_kinds(plan, which=(1,))
    s = plan.sections[1]
    s.one_file = ["Case-Based"]
    o = ExportOptions(subsection_files=True)

    def case():
        return [j for j in _all_jobs(plan, o, "Book", Path("C:/nowhere")) if j.chapter is not None
                and j.chapter.title == s.title and j.part_kind == "Case-Based"]
    (j,) = case()
    assert [g.label for g in j.segments] == ["Source Based Questions", "Case Study Based Multiple Choice Questions"]
    partnames.set_name(next(x for x in s.subsections if x.short == "Case-Based"), "Source", keep_kind=True)
    assert len(case()) == 2


def test_two_parts_side_by_side_share_their_page_once(alt, tmp_path):
    """The page they share is one page again, not two halves; whole, when shared pages are not cut."""
    s = alt.sections[0]
    s.subsections = [G(1, 0.0, "MCQs"), G(3, Y[0], "MCQs"), G(6, 0.0, "Case-Based")]
    s.one_file = ["MCQs"]
    now, r = _made(alt, tmp_path / "crop")
    (n,) = [n for n in now if n.endswith("MCQs.pdf") and "Past" in n]
    assert len(now[n]) == 5 and _flat(now[n]) == [f"p{p}{w}" for p in range(1, 6) for w in "abc"]
    with pymupdf.open(next(f.path for f in r.files if f.name == n)) as d:
        toc = d.get_toc(simple=False)
    assert [t[2] for t in toc] == [1, 3] and toc[1][3]["to"].y > 100      # its place on the page
    now, _r = _made(alt, tmp_path / "whole", mid_page=MidPage.OVERLAP)
    (n,) = [n for n in now if n.endswith("MCQs.pdf") and "Past" in n]
    assert _flat(now[n]) == [f"p{p}{w}" for p in range(1, 6) for w in "abc"]


def test_a_part_left_out_is_not_in_the_file_and_all_left_out_is_no_file(alt, tmp_path):
    s = alt.sections[0]
    s.one_file = ["MCQs"]
    s.subsections[2].left_out = True
    now, r = _made(alt, tmp_path / "one")
    n = next(n for n in now if n.endswith("Part 1 - MCQs.pdf"))
    assert _flat(now[n]) == ["p1a", "p1b", "p1c", "p2a", "p2b", "p2c", "p3a", "p7b", "p7c"] + [
        f"p{p}{w}" for p in (8, 9) for w in "abc"]
    assert r.left_out == 1 and partsout.files_left(s) == (5, 1)          # 4 files written, 1 part left out
    for x in s.subsections:
        x.left_out = x.short == "MCQs"
    now, r = _made(alt, tmp_path / "all")
    assert not [n for n in now if "MCQs" in n and "Past" in n] and r.left_out == 3
    assert [n for n in now if "Case-Based" in n and "Part 2" in n], "the other files keep their numbers"
    assert partsout.files_left(s) == (6, 3)


def test_a_size_limit_cuts_it_like_any_file(alt, tmp_path):
    alt.sections[0].one_file = ["MCQs"]
    whole, _r = _made(alt, tmp_path / "whole")
    n = next(n for n in whole if n.endswith("Part 1 - MCQs.pdf"))
    now, r = _made(alt, tmp_path / "cap", max_mb=0.003)
    pieces = [x for x in now if x.startswith(n[:-4] + " - Part ")]
    assert len(pieces) > 1 and _flat([_flat(now[x]) for x in pieces]) == _flat(whole[n])
    marks = [t for f in r.files if f.name in pieces for t in f.bookmarks]
    assert len(marks) >= 3


# ------------------------------------------------------------------ any chapter, any edit

@pytest.mark.parametrize("seed", range(150))
def test_the_joined_file_is_the_separate_files_one_after_the_other(seed):
    """Random parts, left-out marks, uncut and hand lines, moves and rescans: each file holds what the
    files without the tick would, no page lost, none twice; and a move is refused for the same reason."""
    rnd = random.Random(seed)
    n = rnd.randint(6, 30)
    s = Section(1, n, SectionKind.CHAPTER, "Past Questions", "1", start_y=rnd.choice((0.0, 0.0, 0.3)))
    names = ["MCQs", "Case-Based", "Exercises", "Answers"]
    for _ in range(rnd.randint(2, 9)):
        at = rnd.randint(1, n), rnd.choice((0.0, 0.0, 0.25, 0.5, 0.75))
        if (s.start_page, s.start_y) <= at and not any((x.start_page, x.start_y) == at for x in s.subsections):
            s.subsections.append(G(*at, rnd.choice(names), by_hand=rnd.random() < 0.2, cut=rnd.random() > 0.15,
                                   left_out=rnd.random() < 0.15))
    s.subsections.sort(key=lambda x: (x.start_page, x.start_y))
    ed = PageEdits()
    if rnd.random() < 0.6:
        p = rnd.randint(1, n - 2)
        order = list(range(p, p + 3))
        rnd.shuffle(order)
        ed.orders = [order]
    plan = BookPlan("x.pdf", "", n, sections=[s], page_edits=ed)
    crop = rnd.random() < 0.8
    o = ExportOptions(subsection_files=True, mid_page=MidPage.CROP if crop else MidPage.OVERLAP)

    def made(one):
        s.one_file = one
        jobs = _all_jobs(plan, o, "Book", Path("C:/nowhere"))
        try:
            _place_page_edits(plan, jobs, o)
        except _Refused as e:
            return str(e), page_edits_refused(plan, o, Path("C:/nowhere"))
        return jobs[0], jobs[1:]
    chap, off = made([])
    ones = rnd.sample(names, rnd.randint(1, 4))
    chap2, on = made(ones)
    if isinstance(chap, str):
        # refused either way, for the same pages (which of the parts is named may differ)
        assert chap2.partition(" in '")[0] == chap.partition(" in '")[0] and bool(on) == bool(off) is True
        return
    assert chap2.pages() == chap.pages() and chap2.stem == chap.stem

    def area(rows):
        return {p: round(sum(b - a for q, a, b, *_ in rows if q == p), 6) for p in {r[0] for r in rows}}
    want = {}
    for j in off:
        want.setdefault(j.part_kind if j.part_kind in ones else id(j), []).append(j)
    assert len(on) == len(want)
    for j, group in zip(on, want.values()):
        rows = [r[:3] for g in group if not g.left_out for r in g.pages()]
        got = [r[:3] for r in j.pages()] if not j.left_out else []
        assert j.left_out == all(g.left_out for g in group)
        assert [p for i, (p, *_y) in enumerate(got) if not i or got[i - 1][0] != p] == \
            [p for i, (p, *_y) in enumerate(rows) if not i or rows[i - 1][0] != p]        # the same order
        if crop:
            assert area(got) == area(rows)               # nothing lost, nothing twice
            assert all(q[0] != p[0] or q[1] > p[2] + 1e-6 for p, q in zip(got, got[1:])), "one page in two halves"
        else:
            assert {p for p, *_ in got} == {p for p, *_ in rows} and len(got) <= len(rows)
    files, out = partsout.files_left(s, rescans=())
    assert files - out == sum(1 for j in on if not j.left_out) and out == sum(1 for j in off if j.left_out)
    assert sum(1 for j in _each_part(on) if j.left_out) == out
    if not crop:
        return                    # (part_rows asks where each part really begins, also when pages stay whole)
    assert [[r[:3] for r in rr] for _s, rr in part_rows(s, None, ed, crop)] == \
        [[r[:3] for r in j._book_pages()] for j in sorted(_each_part(on), key=lambda j: (j.segments[0].p0, j.segments[0].y0))]


@pytest.mark.parametrize("block", range(4))
def test_the_parts_hold_what_the_chapters_own_file_holds_whatever_he_moved(block):
    """Pages two parts share, whole in both, and a move (review, 27 Dec 2026): 2.17 stopped, or gave one
    part without its last page and the next with it twice. Each export is refused with the reason, or the
    parts put together are the chapter's own file, each page once but those that two parts share."""
    seen = {"moved": 0, "refused": 0}
    for seed in range(block * 400, block * 400 + 400):
        rnd = random.Random(seed)
        n = rnd.randint(6, 16)
        s = Section(1, n, SectionKind.CHAPTER, "Past Questions", "1")
        for k in range(rnd.randint(1, 5)):
            s.subsections.append(SubSection(rnd.randint(1, n), rnd.choice((0.0, 0.25, 0.5)), SubKind.OBJECTIVE,
                                            f"Name {k}", short=f"Name {k}"))
        s.subsections.sort(key=lambda x: (x.start_page, x.start_y))
        p = rnd.randint(1, n - 2)
        order = list(range(p, p + 3))
        rnd.shuffle(order)
        plan = BookPlan("x.pdf", "", n, sections=[s], page_edits=PageEdits(orders=[order]))
        o = ExportOptions(subsection_files=True, mid_page=MidPage.OVERLAP)
        chapter, *parts = _all_jobs(plan, o, "Book", Path("C:/nowhere"))
        if len(parts) < 2:
            continue
        before = [[r[0] for r in j._book_pages()] for j in parts]
        shared = {q for i, a in enumerate(before) for b in before[i + 1:] for q in set(a) & set(b)}
        try:
            _place_page_edits(plan, [chapter, *parts], o)
        except _Refused:
            seen["refused"] += 1
            continue
        got = [[r[0] for r in j.pages()] for j in parts]
        assert not shared & set(order) or order == sorted(order), (seed, order, before)
        assert all(len(set(g)) == len(g) for g in got), f"a page twice in one file: {seed} {order} {before} {got}"
        assert {q for i, a in enumerate(got) for b in got[i + 1:] for q in set(a) & set(b)} == shared, (seed, got)
        flat = [q for g in got for q in g]
        assert [q for i, q in enumerate(flat) if not i or flat[i - 1] != q] == [r[0] for r in chapter.pages()], (seed, got)
        seen["moved"] += order != sorted(order)
    assert seen["moved"] > 40 and seen["refused"] > 40, seen


def test_a_part_without_a_name_has_its_files_number_in_the_bookmarks_and_the_list(tmp_path):
    s = Section(1, 8, SectionKind.CHAPTER, "Past Questions", "1")
    s.subsections = [G(1, 0.0, "MCQs"), G(3, 0.0, "Case-Based"), G(4, 0.0, "MCQs"),
                     SubSection(6, 0.0, SubKind.THEORY, "", by_hand=True)]
    plan = BookPlan(str(_pdf(tmp_path / "a.pdf", 8)), "", 8, sections=[s])
    for k, ones in enumerate(([], ["MCQs"])):
        s.one_file = ones
        want = "Part 3" if ones else "Part 4"
        got, r = _made(plan, tmp_path / str(k))
        assert any(Path(f).stem.endswith(want) for f in got), list(got)
        whole = next(f.path for f in r.files if f.kind == "chapter")
        with pymupdf.open(whole) as d:
            assert d.get_toc()[-1][1:] == [want, 6]
        assert rows_of(s)[-1]["title"] == want


# --------------------------------------------------------------------- the plan's tick

def _keys(pp):
    return [r["key"] for r in pp.rows.rows]


def test_the_tick_is_off_at_first_and_only_where_a_kind_repeats(demo):
    plan = _plan(demo)
    _two_kinds(plan)
    pp = demo.partsPlanVm
    pp.open()
    rows = {r["key"]: r for r in pp.rows.rows}
    assert not any(r["one"] for r in rows.values())
    assert not rows["MCQs"]["canOne"] and "only once" in rows["MCQs"]["oneText"]
    case = [r for k, r in rows.items() if k.startswith("Case-Based")]
    assert len(case) == 2 and all(r["canOne"] and "3 chapters (up to 2 times)" in r["oneText"] for r in case)
    j = _keys(pp).index(case[0]["key"])
    pp.setOne(j, True)                       # the kind's tick: both headings show it
    assert [r["one"] for r in pp.rows.rows if r["key"].startswith("Case-Based")] == [True, True] and pp.dirty
    pp.reset(j)
    assert not any(r["one"] for r in pp.rows.rows) and not pp.dirty
    assert not any(s.one_file for s in plan.sections)
    pp.cancel(True)


def test_done_is_one_undo_step_and_redo_brings_it_again(demo):
    b, plan = demo, _plan(demo)
    _two_kinds(plan)
    b._refresh_plan()
    n = b._part_files_to_write(b._entry(), True)
    steps = len(b._undo.get(b._entry().uid, []))
    pp = b.partsPlanVm
    pp.open()
    pp.setOne(next(i for i, k in enumerate(_keys(pp)) if k.startswith("Case-Based")), True)
    pp.done()
    assert len(b._undo[b._entry().uid]) == steps + 1 and not pp.isOpen
    assert all(s.one_file == ["Case-Based"] for s in partnames.chapters_of(plan.sections))
    assert b._part_files_to_write(b._entry(), True) == n - 3 and "one file in each chapter (3 chapters have" in b.said[-1]
    assert b._export_words(True).endswith(f"({n - 3 + b._files_to_write(b._entry())[0]})")
    b.undoEdit()
    assert not any(s.one_file for s in _plan(b).sections) and b._part_files_to_write(b._entry(), True) == n
    b.redoEdit()
    assert b._part_files_to_write(b._entry(), True) == n - 3
    pp.open()
    pp.setOne(next(i for i, k in enumerate(_keys(pp)) if k.startswith("Case-Based")), False)
    pp.done()
    assert b._part_files_to_write(b._entry(), True) == n and "a file each again" in b.said[-1]


def test_the_list_and_review_say_which_file(demo):
    b, plan = demo, _plan(demo)
    s = plan.sections[1]
    assert all(r["fileText"] == "" for r in rows_of(s))
    _two_kinds(plan, which=(1,))
    s.one_file = ["Case-Based"]
    b._refresh_plan()
    rows = rows_of(s)
    case = [r for r in rows if r["name"] == "Case-Based"]
    assert len(case) == 2 and case[0]["fileText"] == case[1]["fileText"] and case[0]["fileText"].endswith("with 1 more")
    assert [r["n"] for r in rows if r["cuts"]] == list(range(1, len([r for r in rows if r["cuts"]]) + 1))
    assert sum(r["top"] for r in rows) == 1
    b.partsVm.openFor(1)
    assert sum("with 1 more" in r["rangeText"] for r in b.partsVm.parts.rows) == 2
    b.partsVm.close()
    b.partView.select(1, case[0]["k"])
    assert "with 1 more" in b.partView.countText


def test_a_chapter_made_since_has_the_tick_too(demo):
    b, plan = demo, _plan(demo)
    for s in partnames.chapters_of(plan.sections):
        s.one_file = ["MCQs"]
    plan.sections[2].one_file = []               # as a chapter start he adds makes one
    b._refresh_plan()
    assert all(s.one_file == ["MCQs"] for s in partnames.chapters_of(plan.sections))


def test_the_tick_stays_when_the_chapter_table_moves_every_chapter(demo):
    """Every number one page off: no chapter keeps its place, so none was left to have the tick from."""
    from splitplus.ui.chaptertable import rows_of as table_rows, sections_from
    plan = demo._entry().plan
    for s in partnames.chapters_of(plan.sections):
        s.one_file = ["Case-Based"]
    n = plan.page_count
    rows = [r for r in table_rows(plan) if r.page]
    for r in rows:
        r.text = str(min(n, r.page + 1))
    new = sections_from(rows, plan.sections, n)
    chapters = partnames.chapters_of(new)
    assert len(chapters) > 3 and all(s.one_file == ["Case-Based"] for s in chapters)


@pytest.mark.parametrize("why", ["not cut", "his own name"])
def test_the_plan_does_not_promise_one_file_where_there_will_be_two_or_nothing_changes(demo, why):
    b = demo
    plan = b._entry().plan
    for s in plan.sections:
        s.subsections = []
    s = partnames.chapters_of(plan.sections)[0]
    p = s.start_page
    s.subsections = [G(p, 0.0, "MCQs"), G(p + 2, 0.0, "Case-Based"), G(p + 3, 0.0, "MCQs", cut=why != "not cut")]
    if why == "his own name":
        partnames.set_name(s.subsections[2], "Tricky ones", keep_kind=True)
    b._refresh_plan()
    said = []
    b.message.connect(said.append)
    pp = b.partsPlanVm
    pp.open()
    k = next(i for i, r in enumerate(pp.rows.rows) if r["key"].startswith("MCQs"))
    pp.setOne(k, True)
    assert "one file there" not in pp.rows.rows[k]["oneText"]
    pp.done()
    assert "one file in each chapter" not in said[-1] and "Nothing" in said[-1], said[-1]
    assert [len(g) for g in partnames.file_groups(s, [x[4] for x in chapter_parts(s)])] == \
        ([1, 1] if why == "not cut" else [1, 1, 1])


def test_it_comes_back_with_the_book(demo, tmp_path):
    from splitplus.library import corrections, openbooks
    plan = _plan(demo)
    old = bookstate.files_key(plan)
    for s in partnames.chapters_of(plan.sections):
        s.one_file = ["Case-Based", "MCQs"]
    assert bookstate.files_key(plan) != old                 # not exported as it stands now
    kept = openbooks.unpack(openbooks.pack(plan))
    assert kept.sections[1].one_file == ["Case-Based", "MCQs"]
    assert BookPlan.from_dict(plan.to_dict()).sections[1].one_file == ["Case-Based", "MCQs"]
    rec = _record(tmp_path, plan, corrections.parts_of(plan.sections))
    new = copy.deepcopy(plan)
    for s in new.sections:
        s.subsections, s.one_file = [], []
    got = learned.apply_same_book(new, rec)
    assert all(s.one_file == ["Case-Based", "MCQs"] for s in partnames.chapters_of(new.sections))
    assert any("one file in each chapter" in c for c in got)


def test_the_mark_of_an_export_made_before_this_still_fits(demo):
    """A book exported by 2.17 and kept open: Undo back to that state must still say "exported"."""
    from splitplus.library.openbooks import pack, text_of
    plan = _plan(demo)
    assert ',"one_file":[]' in text_of(plan.sections)          # the field is written ...
    import hashlib
    from dataclasses import replace
    secs = [replace(s, subsections=[replace(x, group=partnames.key_of(x)) for x in s.subsections]) for s in plan.sections]
    rows = pack(secs)
    for r in rows:
        r.pop("one_file")                                        # ... and 2.17 did not know it
        assert r.pop("back") is False                            # (nor these two, 30 Dec 2026)
        assert r.pop("end_said") is False
        assert r.pop("start_said") is False                      # (31 Dec 2026)
        assert r.pop("none_of") == []                            # ("not in this chapter", 31 Dec 2026)
    import json
    fixes = sorted([f.page, f.kind.value, f.rotate_degrees] for f in plan.fixes if f.applied)
    text = json.dumps([rows, pack(fixes), pack(plan.page_edits)], separators=(",", ":"))
    assert bookstate.files_key(plan) == hashlib.sha256(text.encode("ascii")).hexdigest()


# --------------------------------------------------------------- the whole way, on the screen's code

def test_replace_takes_the_small_files_away_and_the_counts_are_right(book):  # noqa: F811
    b, e = book
    s = e.plan.sections[0]
    s.subsections = [G(1, 0.0, "MCQs"), G(2, 0.0, "Exercises"), G(3, MID, "MCQs"), G(4, 0.0, "Answers")]
    b._refresh_plan()
    _export(b)
    before = files(e)
    b.partsPlanVm.open()
    b.partsPlanVm.setOne(_keys(b.partsPlanVm).index("MCQs"), True)
    b.partsPlanVm.done()
    assert e.unexported
    text, _ok = _export(b)
    now = files(e)
    ch1 = [n for n in part_files(e) if "Ch-01" in n]
    assert [n.rsplit(" - ", 1)[1] for n in sorted(ch1)] == ["MCQs.pdf", "Exercises.pdf", "Answers.pdf"]
    olds = [_flat(before[n]) for n in sorted(before) if "/" in n and "Ch-01" in n and "MCQs" in n]
    assert _flat(now[sorted(ch1)[0]]) == olds[0] + olds[1]
    assert b._export_words(True).endswith(f"({len(now)})") and text.startswith(f"{len(now)} files written")
    leave(b, e, 0, "Exercises")
    text, _ok = _export(b)
    # (its file of the export before stays, as a left-out part's file always does)
    assert "1 part left out" in text and text.startswith(f"{len(files(e)) - 1} files written")
    b.undoEdit(), b.undoEdit()                                            # back to a file each
    _export(b)
    assert files(e) == before


def test_an_old_file_with_two_stretches_of_one_page_is_weighed_whole(tmp_path):
    """Replace keeps the old file of a part he left out. A file of one kind can hold two stretches of
    the same page: both count, else its only copy would be taken away."""
    s = Section(1, 3, SectionKind.CHAPTER, "Past Questions", "1")
    s.subsections = [G(1, 0.0, "Theory"), G(3, 0.0, "MCQs"), G(3, Y[1], "Case-Based")]
    s.subsections[1].left_out = True
    plan = BookPlan(str(tmp_path / "b.pdf"), "", 3, sections=[s])
    old = {"name": "Past Questions - MCQs.pdf", "kind": "subsection", "source_pages": [[3, 3]]}
    assert _of_unticked(plan, {**old, "cut_pages": [[3, 0.0, 0.55], [3, 0.9, 1.0]]}), "most of it is left out"
    assert not _of_unticked(plan, {**old, "cut_pages": [[3, 0.55, 0.65], [3, 0.7, 1.0]]}), "most of it is exported"


def test_by_chapter_takes_the_one_file(alt, tmp_path):
    alt.sections[0].one_file = ["MCQs"]
    _now, r = _made(alt, tmp_path / "out")
    got = read_split_book(r.out_dir)
    ch = got.chapters[0]
    (p,) = gather.of_kind(ch, "MCQs")
    assert p.there and [x.name for x in p.paths] == ["Book - Ch-01 - Part 1 - MCQs.pdf"]
    assert gather.bands({"source_pages": [[3, 3]], "cut_pages": [[3, 0.0, 0.3], [3, 0.6, 1.0]]}) == {3: (0.0, 1.0)}


# ------------------------------------------------------------------------- the window

def test_the_tick_box_its_menu_cancel_and_done(window):  # noqa: F811
    win, b = window
    plan = b._entry().plan
    _two_kinds(plan)
    b.partsPlanVm.open()
    QTest.qWait(300)
    j = next(i for i, k in enumerate(_keys(b.partsPlanVm)) if k.startswith("Case-Based"))
    once = _item(win, f"partsPlanOne{_keys(b.partsPlanVm).index('MCQs')}")
    box = _item(win, f"partsPlanOne{j}")
    assert box.property("enabled") and not once.property("enabled") and not box.property("checked")
    _click(win, box, Qt.MouseButton.LeftButton)
    QTest.qWait(50)
    assert b.partsPlanVm.rows.rows[j]["one"] and b.partsPlanVm.dirty
    _click(win, _item(win, f"partsPlanFound{j}"))                 # (4) right-click offers it
    QTest.qWait(200)
    entry = win.findChild(QObject, "partsPlanMenuOne")
    assert entry.property("text") == "A file for each part of this kind"
    _press(entry)
    QTest.qWait(200)
    assert not b.partsPlanVm.dirty
    _click(win, _item(win, f"partsPlanOne{j}"), Qt.MouseButton.LeftButton)
    QTest.qWait(50)
    QTest.keyClick(win, Qt.Key.Key_Escape)                        # (5) asks before throwing it away
    QTest.qWait(250)
    ask = win.findChild(QObject, "partsPlanAsk")
    assert ask.property("visible") and not any(s.one_file for s in plan.sections)
    ask.close()
    QTest.qWait(200)
    _click(win, _item(win, "partsPlanDone"), Qt.MouseButton.LeftButton)
    QTest.qWait(300)
    assert not _dialog(win).property("visible") and plan.sections[1].one_file == ["Case-Based"]
    QTest.keyClick(win, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)      # (3)
    QTest.qWait(200)
    assert not any(s.one_file for s in b._entry().plan.sections)
