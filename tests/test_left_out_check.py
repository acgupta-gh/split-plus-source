"""The one check behind "Leave this part out" (24 Dec 2026): after ANY change to the plan, no page of
his goes from the export to a part left out, or back, without a word.

An independent review found eight ways round the checks each edit made for itself; every one is a test
here, on the words really in the exported PDFs. The random edits at the end look for the ninth."""
import copy
import os
import random
import re
import time
from collections import Counter
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402

from splitplus.export.exporter import _all_jobs, _check_page_edits, _plan_jobs, _Refused  # noqa: E402
from splitplus.library import corrections, learned  # noqa: E402
from splitplus.models import Certainty, Section, SectionKind, SubKind, SubSection  # noqa: E402
from splitplus.subsections import partnames  # noqa: E402
from splitplus.ui import partsout  # noqa: E402
from tests.test_page_fix_ui import _rescan  # noqa: E402
from tests.test_part_left_out import (MID, TOP, G, _found, _k, book, files, leave, out_of, part_files,  # noqa: E402,F401
                                      told)
from tests.test_ui_wiring import (TITLES, _export, _sure_book, make_backend, own_appdata, qapp,  # noqa: E402,F401
                                  wait_until)


def in_parts(e, words=None):
    """{book page: how many of its lines are in a part file}, read from the exported PDFs."""
    got = set()
    for pages in (part_files(e) if words is None else words).values():
        for w in pages:
            for m in re.finditer(r"([A-Za-z ]+): worked example line (\d+) of page (\d+)", " ".join(w)):
                c = next((i for i, t in enumerate(TITLES) if m[1].endswith(t)), None)
                if c is not None:
                    got.add((c * 4 + int(m[3]), int(m[2])))
    return Counter(p for p, _line in got)


def fresh(b, tmp_path):
    """Export into a folder of its own (a Replace keeps an old file of a part left out, on purpose)."""
    n = len(list(tmp_path.glob("out*")))
    b.settings.output_dir = str(tmp_path / f"out{n}")
    (tmp_path / f"out{n}").mkdir()
    return _export(b)


def only(e, si, *subs):
    e.plan.sections[si].subsections = list(subs)


# ------------------------------------------------------------------- the review's eight faults

@pytest.mark.parametrize("which", ["end", "start"])
def test_1_a_chapters_edge_moved_into_a_part_left_out(book, which):
    b, e = book
    only(e, 1, G(8, 0.0, "Answers"))                    # chapter 2's first part: pages 5-7
    b._refresh_plan()
    if which == "end":
        leave(b, e, 0, "Answers")                       # page 4, chapter 1's last part
        b.selectSection(0)
        b.moveEndTo(6)
        back = "Page 4 is"
    else:
        leave(b, e, 1, "")
        b.selectSection(1)
        b.moveStartTo(3)                                # takes pages 3 and 4 of chapter 1
        back = "Pages 5-7 are"
    assert f"{back} exported again" in told(b) and "now" in b.said[-1]
    _export(b)
    assert set(in_parts(e)) == set(range(1, 9))
    b.undoEdit()
    assert out_of(e, 0) + out_of(e, 1) == (["Answers"] if which == "end" else [""])
    assert told(b).startswith("Undone") and "exported again" not in b.said[-1]


def test_2_a_page_moved_into_a_part_left_out_and_out_of_it(book, tmp_path):
    b, e = book
    leave(b, e, 1, "Answers")                           # page 8; MCQs are 6-7
    b.selectPage(7)
    b.movePageBy(1)
    assert "Page 7 is now left out" in told(b) and "goes one page later" in b.said[-1]
    assert out_of(e, 1) == ["Answers"], "he moved the page there himself"
    fresh(b, tmp_path)
    assert 7 not in in_parts(e) and in_parts(e)[6] == 18
    b.undoEdit()
    assert "left out" not in told(b)
    leave(b, e, 1, "Answers")                           # back in
    leave(b, e, 1, "MCQs")
    b.selectPage(8)
    b.movePageBy(-1)
    assert "Page 7 is exported again" in told(b)
    fresh(b, tmp_path)
    assert in_parts(e)[7] == 18 and 6 not in in_parts(e)


@pytest.mark.parametrize("left", ["Exercises", "MCQs"])
def test_3_a_rescan_of_a_page_two_parts_share(book, tmp_path, left):
    b, e = book
    only(e, 1, G(6, 0.2, "MCQs"), G(6, 0.6, "Exercises"), G(8, 0.0, "Answers"))
    b._refresh_plan()
    leave(b, e, 1, left)
    was = copy.deepcopy(e.plan.sections)
    b._replace_page(e, 6, str(_rescan(tmp_path)))
    text = told(b)
    assert out_of(e, 1) == [], "the page is saved whole, with what was in the exported parts"
    assert ("part of page 6 and page 7 are exported again" if left == "Exercises"
            else "part of page 6 is exported again") in text.lower()
    result, _ok = _export(b)
    assert any("RESCAN" in w for pages in part_files(e).values() for w in sum(pages, []))
    assert in_parts(e)[7] == 18
    assert "MCQs” begins at the top" not in result
    after = copy.deepcopy(e.plan.sections)
    b.undoEdit()                                        # the marks went in the same step
    assert e.plan.sections == was and "exported" not in told(b)
    b.redoEdit()
    assert e.plan.sections == after
    b.partView.select(1, _k(e, 1, "Answers"))           # a later join finds nothing more to change
    b.partView.joinBefore()
    assert "exported again" not in told(b)


def test_4_a_part_not_found_again_is_said_once_and_the_mark_is_gone(book):
    b, e = book
    leave(b, e, 0, "MCQs")                              # from page 2
    asked = copy.deepcopy(e.plan)
    b._parts_done(e, e.generation, _found(e, G(4, 0.0, "Answers")), asked, "", {})
    assert "exported" in told(b) and out_of(e) == []
    n = len(b.said)
    b._parts_done(e, e.generation, _found(e, G(2, 0.0, "MCQs"), G(4, 0.0, "Answers")), copy.deepcopy(e.plan), "", {})
    assert out_of(e) == [] and not any("left out" in t for t in b.said[n:]), "he was told that it is exported"
    _export(b)
    assert set(in_parts(e)) >= {1, 2, 3, 4}


def _back(e, sections=None):
    """The book analysed again with its last export put back; no parts looked for yet."""
    new = copy.deepcopy(e.plan)
    for s in new.sections:
        s.subsections, s.first_left_out, s.left_out_at = [], False, []
    learned.apply_same_book(new, corrections.load(e.plan.fingerprint))
    return new


def test_4_the_waiting_mark_never_lands_on_a_line_of_his_or_on_another_part(book):
    b, e = book
    leave(b, e, 0, "MCQs")
    _export(b)
    e.plan = _back(e)
    e.parts_done, e.parts_running, e.left_given = False, True, []
    b._refresh_plan()
    s = e.plan.sections[0]
    assert s.left_out_at == [[2, 0.0]]
    b.partsVm.openFor(0)
    b.partsVm.place(2, 0.0)                             # his own line, while the search still runs
    b.partsVm.rename("Theory")
    b.partsVm.close()
    assert not s.left_out_at and out_of(e) == [] and "are exported" in " ".join(b.said) + told(b)
    b._parts_done(e, e.generation, _found(e, G(2, 0.0, "MCQs"), G(4, 0.0, "Answers")), copy.deepcopy(e.plan), "", {})
    told(b)
    assert out_of(e) == [] and e.plan.sections[0].subsections[0].by_hand
    _export(b)
    assert set(in_parts(e)) >= {1, 2, 3, 4}
    assert out_of(type("E", (), {"plan": _back(e)})) == [], "opened again it is exported too"
    assert not any(s.left_out_at for s in _back(e).sections)


def _table(b, page, to):
    """The chapter that starts on `page` starts on `to`, by the chapter table."""
    t = b.chapterTableVm
    t.open()
    t.setPage(next(i for i, r in enumerate(t._rows) if r.page == page), str(to))
    assert t.canUse, t._problem()
    t.use()


def test_4_a_line_of_his_where_a_part_waits_is_never_left_out_by_it():
    s = Section(1, 4, title="ABC", left_out_at=[[2, 0.0], [3, 0.5]],
                subsections=[SubSection(2, 0.01, SubKind.OBJECTIVE, "MCQs", by_hand=True)])
    assert partnames.left_out_places(s) == [[3, 0.5]]
    partnames.settle_left_out(s)
    assert not s.subsections[0].left_out and s.left_out_at == [[3, 0.5]]


def test_parts_found_after_opening_are_exported_as_in_the_last_export(book):
    """Until the parts are looked for again, a line of his that is left out holds the pages of the
    guesses after it: those were exported last time, are so now, and nothing is said."""
    b, e = book
    e.plan.sections[0].subsections[0].by_hand = True
    leave(b, e, 0, "MCQs")
    _export(b)
    e.plan = _back(e)
    e.parts_done, e.parts_running, e.left_given = False, True, partsout.places(e.plan.sections)
    b._refresh_plan()
    assert out_of(e) == ["MCQs"]
    told(b)
    n = len(b.said)
    b._parts_done(e, e.generation, _found(e, G(3, MID, "Exercises"), G(4, 0.0, "Answers")), copy.deepcopy(e.plan), "", {})
    told(b)
    assert out_of(e) == ["MCQs"] and len(e.plan.sections[0].subsections) == 3
    assert not any("exported again" in t or "left out" in t for t in b.said[n:])


def test_undo_after_a_late_search_leaves_out_no_page_more(book):
    """What a search finds goes into the copies kept for Undo too: the same check there."""
    b, e = book
    leave(b, e, 0, "MCQs")
    b.renameSection("Other", "1")                       # its Undo copy: MCQs left out, Exercises exported
    b._parts_done(e, e.generation, _found(e, G(2, 0.0, "MCQs"), G(4, 0.0, "Answers")), copy.deepcopy(e.plan), "", {})
    assert out_of(e) == [] and "exported again" in told(b)
    b.undoEdit()
    told(b)
    assert [x.short for x in e.plan.sections[0].subsections] == ["MCQs", "Answers"] and out_of(e) == []


def test_4_after_the_chapter_table_a_place_he_was_told_of_lands_on_nothing(book):
    b, e = book
    leave(b, e, 0, "Exercises")                         # page 3, from the middle
    b._parts_done(e, e.generation, _found(e, G(2, 0.0, "MCQs"), G(4, 0.0, "Answers")), copy.deepcopy(e.plan), "", {})
    assert "exported" in told(b) and out_of(e) == []
    _table(b, 5, 6)
    s = e.plan.sections[0]
    s.subsections = [G(2, 0.0, "MCQs"), G(3, MID + 0.01, "Case-Based"), G(4, 0.0, "Answers")]   # what is found then
    partsout.rehome(e.plan.sections)
    b._refresh_plan()
    assert out_of(e) == [], "another part, and he was told that those pages are exported"


def test_6_the_chapter_table_moves_an_edge_into_a_part_left_out(book):
    b, e = book
    only(e, 1, G(8, 0.0, "Answers"))                    # chapter 2's first part: pages 5-7
    b._refresh_plan()
    leave(b, e, 0, "Answers")                           # page 4
    _table(b, 5, 7)
    assert out_of(e) == [] and "Page 4 is exported again" in told(b)
    _export(b)
    assert set(in_parts(e, files(e))) == set(range(1, 13))


def test_5_a_line_dragged_past_another_in_review(book):
    b, e = book
    leave(b, e, 0, "MCQs")
    b.partsVm.openFor(0)
    b.partsVm.move(_k(e, 0, "Exercises"), 4, MID)       # past Answers (4.0): MCQs take page 3
    b.partsVm.close()
    assert out_of(e) == [] and "exported again" in told(b)
    _export(b)
    assert all(in_parts(e)[p] == 18 for p in (2, 3, 4))


def test_5_the_start_and_end_buttons_say_left_out(book):
    b, e = book
    leave(b, e, 1, "MCQs")                              # 6-7
    b.partView.moveStartTo(7)
    assert out_of(e, 1) == ["MCQs"] and "Page 6 is exported again" in told(b) and "now starts on page 7" in b.said[-1]
    b.partView.moveStartTo(6)
    assert out_of(e, 1) == ["MCQs"] and "Page 6 is now left out" in told(b)
    b.partView.select(1, TOP)
    b.partView.moveEndTo(6)                             # the first part's end is MCQs' start
    assert out_of(e, 1) == ["MCQs"] and "Page 6 is exported again" in told(b)
    _export(b)
    assert in_parts(e)[6] == 18 and 7 not in in_parts(e)


def test_6_pages_left_out_that_come_back_are_said(book):
    b, e = book
    leave(b, e, 0, "Answers")
    b.selectSection(1)
    b.moveStartTo(4)                                    # chapter 2 begins at that part, which runs on to page 5
    assert out_of(e, 1) == [] and "Page 4 is exported again" in told(b)
    b.undoEdit()
    only(e, 1, G(5, 0.0, "Theory"), G(6, 0.0, "MCQs"), G(8, 0.0, "Answers"))
    b.selectSection(0)
    b.moveEndTo(3)
    assert out_of(e, 1) == ["Answers"] and "exported again" not in told(b)
    b.selectSection(0)
    b.toggleWhole()                                     # nothing there is left out now
    b.selectSection(1)
    b.toggleWhole()
    assert "Page 4 is exported again" in told(b) and "kept whole" in b.said[-1]
    b.toggleWhole()
    assert "Page 4 is now left out" in told(b)


def test_6_a_line_or_a_part_found_inside_a_part_left_out_is_left_out_too(book):
    b, e = book
    leave(b, e, 1, "MCQs")                              # 6-7
    b.partsVm.openFor(1)
    b.partsVm.place(7, 0.0)
    b.partsVm.close()
    assert out_of(e, 1) == ["MCQs", ""] and "exported again" not in told(b)
    b.undoEdit()
    new = copy.deepcopy(e.plan)
    for x in new.sections[1].subsections:
        x.left_out = False
    new.sections[1].subsections.insert(1, G(7, 0.0, "Exercises"))
    b._parts_done(e, e.generation, new, copy.deepcopy(e.plan), "", {})
    assert out_of(e, 1) == ["MCQs", "Exercises"] and "exported again" not in told(b)
    _export(b)
    assert not {6, 7} & set(in_parts(e))


def test_7_joined_while_kept_whole(book):
    b, e = book
    leave(b, e, 0, "Answers")
    b.selectSection(0)
    b.toggleWhole()
    b.mergeWithNext()
    assert "Page 4 is exported again" in told(b)
    b.toggleWhole()
    told(b)
    assert out_of(e) == []
    _export(b)
    assert set(in_parts(e)) == set(range(1, 9))


def test_8_replace_takes_the_old_name_away(book):
    b, e = book
    _export(b)
    assert any("MCQs" in n and "Ch-02" in n for n in part_files(e))
    b.partView.select(1, _k(e, 1, "MCQs"))
    b.partView.rename("Quiz")
    b.partsVm.openFor(1)
    b.partsVm.place(7, 0.0)
    b.partsVm.close()
    b.partView.select(1, 1 + _k(e, 1, "Quiz"))
    b.partView.toggleLeftOut()
    told(b)
    _export(b)
    two = [n for n in part_files(e) if "Ch-02" in n]
    assert any("Quiz" in n for n in two) and not any("MCQs" in n for n in two)


# ------------------------------------------------------------------- what the review could not check

def test_exported_closed_and_opened_again(make_backend, tmp_path):  # noqa: F811
    """A full export with parts left out, Split+ closed, the same PDF added again: the same files."""
    b = make_backend()
    b.settings.subsection_files = True
    b.setOpenAfterExport(False)
    b.setIfSplit(2)
    b.said = []
    e = _sure_book(b, tmp_path / "a.pdf")
    b.partsVm.openFor(0)
    for p in (2, 4):
        b.partsVm.place(p, 0.0)
    b.partsVm.close()
    b.partView.select(0, 0)
    b.partView.toggleLeftOut()                          # pages 2-3
    told(b)
    _export(b)
    first, where = files(e), Path(e.exported_to)
    b.shutdown()
    b2 = make_backend()
    b2.settings.subsection_files = True
    b2.setOpenAfterExport(False)
    b2.setIfSplit(2)
    b2.said = []
    b2.message.connect(b2.said.append)
    e2 = _add(b2, tmp_path / "a.pdf")
    told(b2)
    assert out_of(e2) == [""] and "of your" in b2._learned_text()
    assert not any("exported again" in t or "now left out" in t for t in b2.said)
    _export(b2)
    assert Path(e2.exported_to) == where and files(e2) == first
    assert not {2, 3} & set(in_parts(e2))


def _add(b, path):
    b.add_paths([path])
    e = b._entries[-1]
    assert wait_until(lambda: e.state.value == "held" or e.has_plan)
    if e.state.value == "held":                         # "already split": Add anyway
        b.selectBook(b._entries.index(e))
        b.addAnyway()
    assert wait_until(lambda: e.has_plan and not e.parts_running and not e.quality_running)
    for s in e.plan.sections:
        s.certainty = Certainty.SURE                    # no "export anyway?"
    e.page_doubts = []
    b._refresh_plan()
    return e


def test_export_all_ready(book, tmp_path):
    """Two books, a part left out in the one that is not in front."""
    b, e = book
    leave(b, e, 0, "MCQs")
    e2 = _sure_book(b, tmp_path / "b.pdf", TITLES[::-1])
    assert wait_until(lambda: not e2.parts_running and not e.parts_running)
    only(e2, 0, G(2, 0.0, "MCQs"), G(4, 0.0, "Answers"))
    b._refresh_plan()
    done = []
    b.exportFinished.connect(lambda t, ok: done.append((t, ok)))
    b.exportAllReady()
    assert wait_until(lambda: e.exported_to and e2.exported_to and not b._batch_running, 90), b.said
    assert not any("MCQs" in n and "Ch-01" in n for n in part_files(e)), part_files(e).keys()
    assert any("MCQs" in n and "Ch-01" in n for n in part_files(e2))
    assert out_of(e) == ["MCQs"]


def test_a_book_that_is_not_in_front_is_named(book, tmp_path):
    b, e = book
    leave(b, e, 0, "MCQs")
    b.selectBook(b._entries.index(_sure_book(b, tmp_path / "b.pdf", TITLES[::-1])))
    told(b)
    b._parts_done(e, e.generation, _found(e, G(4, 0.0, "Answers")), copy.deepcopy(e.plan), "", {})
    assert "In 'a': " in told(b) and "exported again" in b.said[-1]


# ------------------------------------------------------------------- any edit at all

STEP = 40                               # heights looked at on each page


def destinations(b, e):
    """{(book page, height): "file" | "out"} from the export's own plan of files; None = the export
    refuses this plan. A chapter in one piece is a file; a chapter left out is neither."""
    plan, o, home = copy.deepcopy(e.plan), b._options(e), Path("x")
    try:
        written = _plan_jobs(plan, o, "a", home)
        jobs = _all_jobs(plan, o, "a", home)
        _check_page_edits(plan, jobs, o)
    except _Refused:
        return None, 0
    parts = [j for j in jobs if j.kind == "subsection"]
    cut = {id(j.segments[0].section) for j in parts}
    got = {}
    for j in jobs:
        if j.kind == "subsection" or (j.kind == "chapter" and id(j.segments[0].section) not in cut):
            for p, a, y1, _s in j.pages():
                for k in range(STEP):
                    if a <= (k + 0.5) / STEP < y1:
                        got[p, k] = "out" if j.left_out else "file"
    return got, sum(1 for j in written if j.kind == "subsection")


def pages_said(text):
    """The pages a notice says are (exported again, now left out)."""
    out = []
    for what in ("exported again", "now left out"):
        pp = set()
        for m in re.finditer(r"((?:[Pp]art of )?[Pp]ages? [^.;]*?) (?:is|are) " + what, text):
            for a, z in re.findall(r"(\d+)(?:-(\d+))?", m[1]):
                pp |= set(range(int(a), int(z or a) + 1))
        out.append(pp)
    return out


def _state(e):
    return copy.deepcopy((e.plan.sections, e.plan.page_edits, sorted((f.page, f.kind.value, f.rotate_degrees, f.applied)
                                                                     for f in e.plan.fixes)))


EDITS = ("leave", "start", "end", "rename", "join", "place", "drag", "delete", "merge", "split", "chapter start",
         "chapter end", "whole", "include", "plan", "table", "move page", "rescan", "rescan off", "turn", "search")
LATER = {"table", "turn", "search"}     # the parts are looked for again, in Undo's copies too
SEEDS, EACH = 100, 14


def _random_edit(b, e, op, rnd, scan):
    si = rnd.randrange(len(e.plan.sections))
    s = e.plan.sections[si]
    k = rnd.randrange(-1, len(s.subsections))
    d, page, y = rnd.choice((-2, -1, 1, 2)), rnd.randint(1, 12), rnd.choice((0.0, 0.0, MID))
    pv, rv = b.partView, b.partsVm
    b.selectSection(si)
    if op in ("leave", "start", "end", "rename", "join"):
        pv.select(si, k)
        if op == "leave":
            pv.toggleLeftOut()
        elif op == "start":
            pv.nudgeStart(d)
        elif op == "end":
            pv.nudgeEnd(d)
        elif op == "rename":
            pv.rename(rnd.choice(("Quiz", "MCQs", "Theory")))
        else:
            rnd.choice((pv.joinBefore, pv.joinNext))()
    elif op in ("place", "drag", "delete"):
        if s.kind != SectionKind.CHAPTER or (op != "place" and k < 0):
            return
        at = rnd.randint(s.start_page, s.end_page)
        rv.openFor(si)
        if op == "place":
            rv.place(at, y)
        else:
            rv.select(k)
            rv.move(k, at, y) if op == "drag" else rv.remove()
        rv.close()
    elif op == "merge":
        b.mergeWithNext()
    elif op == "split":
        b.splitSectionAt(rnd.randint(s.start_page, s.end_page))
    elif op == "chapter start":
        b.nudgeStart(d)
    elif op == "chapter end":
        b.nudgeEnd(d)
    elif op == "whole":
        b.toggleWhole()
    elif op == "include":
        b.toggleIncluded()
    elif op == "plan":
        pp = b.partsPlanVm
        pp.open()
        if pp.rows.rows:
            pp.setCut(rnd.randrange(len(pp.rows.rows)), rnd.random() < 0.5)
        pp.done()
    elif op == "table":
        t = b.chapterTableVm
        t.open()
        if t.rows.rowCount() > 1:
            t.setPage(rnd.randrange(1, t.rows.rowCount()), str(page))
        if t.canUse:
            t.use()
        t.close()
    elif op == "move page":
        b.selectPage(page)
        b.movePageBy(1 if d > 0 else -1)
    elif op == "rescan":
        shared = [x.start_page for q in e.plan.sections for x in q.subsections if x.start_y > 0]
        b._replace_page(e, rnd.choice(shared) if shared and rnd.random() < 0.6 else page, scan)
    elif op == "rescan off":
        done = list(e.plan.page_edits.replaced)
        if done:
            b._take_rescan_off(e, rnd.choice(done))
    elif op == "turn":
        b.selectPage(page)
        b.turnPage(90)
    elif op == "search":
        new = copy.deepcopy(e.plan)
        for q in new.sections:
            q.first_left_out, q.left_out_at = False, []
            q.subsections = [x for x in q.subsections if not x.by_hand and rnd.random() < 0.8]
            for x in q.subsections:
                x.left_out = False
            if q.kind == SectionKind.CHAPTER and rnd.random() < 0.4:
                at = rnd.randint(q.start_page, q.end_page)
                if not any(x.start_page == at for x in q.subsections):
                    q.subsections = sorted([*q.subsections, G(at, rnd.choice((0.0, 0.31)), "Case-Based")],
                                           key=lambda x: (x.start_page, x.start_y))
        b._parts_done(e, e.generation, new, copy.deepcopy(e.plan), "", {p: d for p, d in e.guess_turns.items()})


def random_edits(b, e, tmp_path, seeds=range(SEEDS)):
    """Problems found, and how often each kind of edit really changed something."""
    did, crossed, bad = Counter(), Counter(), []
    scan = str(_rescan(tmp_path, "one.pdf"))
    first = _state(e)
    ops = list(EDITS) + ["leave", "leave", "leave", "start", "end", "join", "drag", "move page", "rescan"]
    for seed in seeds:
        rnd = random.Random(seed)
        e.plan.sections, e.plan.page_edits, _fixes = copy.deepcopy(first)
        e.plan.fixes, e.guess_turns = [], {}
        b._undo.clear()
        b._redo.clear()
        b.left_out_as_is(e)
        b._sel = -1
        b._refresh_plan()
        leave(b, e, rnd.randrange(2), rnd.choice(("Answers", "MCQs", "")))
        told(b)
        for n in range(EACH):
            op = rnd.choice(ops)
            was, before, said = destinations(b, e)[0], _state(e), len(b.said)
            _random_edit(b, e, op, rnd, scan)
            assert wait_until(lambda: not (e.parts_running or e.turns_checking or b._say_timer.isActive()))
            now, files_written = destinations(b, e)
            after = _state(e)
            if after == before:
                continue
            did[op] += 1
            text, where = " ".join(b.said[said:]), f"seed {seed} step {n} {op}"
            if was is not None and now is not None:
                back = {p for (p, k), v in was.items() if v == "out" and now.get((p, k)) == "file"}
                gone = {p for (p, k), v in was.items() if v == "file" and now.get((p, k)) == "out"}
                if op == "leave":
                    if any(pages_said(text)):
                        bad.append(f"{where}: his own toggle announced: {text}")
                else:
                    crossed[op] += bool(back or gone)
                    said_back, said_gone = pages_said(b.said[-1] if len(b.said) > said else "")
                    if not back <= said_back or not gone <= said_gone:
                        bad.append(f"{where}: exported again {back}, left out {gone}, but he was told: {text}")
                if b._parts_chosen(e) and files_written != b._part_files_to_write(e, True):
                    bad.append(f"{where}: {files_written} part files, the screen says {b._part_files_to_write(e, True)}")
            if op not in LATER and b._undo.get(e.uid):
                b.undoEdit()
                quiet = told(b)
                if _state(e) != before:
                    bad.append(f"{where}: Undo did not put it back")
                b.redoEdit()
                if any(pages_said(quiet)) or any(pages_said(told(b))):
                    bad.append(f"{where}: Undo or Redo said more than its word: {quiet} / {b.said[-1]}")
                if _state(e) != after:
                    bad.append(f"{where}: Redo is not what it was")
    return bad, did, crossed


def test_no_edit_moves_pages_across_without_a_word(book, tmp_path):
    b, e = book
    t0 = time.monotonic()
    bad, did, crossed = random_edits(b, e, tmp_path)
    print("\nedits that changed something:", dict(did), "\npages went across:", dict(crossed),
          f"\n{time.monotonic() - t0:.0f} s")
    assert not bad, "\n".join(bad[:12]) + f"\n... {len(bad)} in all"
    assert set(did) == set(EDITS) and min(did.values()) >= 2, did
    assert sum(crossed.values()) >= 30, crossed
    assert all(crossed[op] for op in ("move page", "rescan", "turn", "whole", "table", "search", "join", "drag")), crossed


def test_the_random_edits_see_it_when_the_check_is_off(book, tmp_path, monkeypatch):
    b, e = book
    monkeypatch.setattr(b, "_keep_left_out", lambda *_a: None)
    bad, _did, _crossed = random_edits(b, e, tmp_path, range(6))
    assert any("but he was told" in x for x in bad)


def test_nothing_waits_to_fire_once_split_is_closed(make_backend, tmp_path):  # noqa: F811
    """A timer still waiting when the closed Backend is thrown away crashed Python (24 Dec 2026)."""
    from PySide6.QtCore import QTimer
    b = make_backend(open_books_dir=tmp_path / "open")
    e = _sure_book(b, tmp_path / "ABC.pdf")
    assert e.has_plan
    b.message.emit("the last word before closing")
    assert b._say_timer.isActive()                   # (else this test would show nothing)
    b.shutdown()
    b.message.emit("a late word from the background")
    assert [t for t in b.findChildren(QTimer) if t.isActive()] == []
