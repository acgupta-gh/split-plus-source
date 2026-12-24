"""A part of a chapter left out of the export ("Leave this part out", 24 Dec 2026).

It still begins where it did: the parts beside it, and the chapter's own file, stay exactly as they
are, and only its own part file is not written. What must never happen: a page of his leaving the
export without a word, the mark sliding onto another part, a count that is not the number of files.
Exports are real, of made-up books; off-screen."""
import copy
import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.export import MANIFEST_NAME  # noqa: E402
from splitplus.export.exporter import chapter_parts, part_left_out  # noqa: E402
from splitplus.library import corrections, learned  # noqa: E402
from splitplus.models import BookPlan, Certainty, Section, SectionKind, SubKind, SubSection  # noqa: E402
from splitplus.ui import partanswer, partsout, turnedparts  # noqa: E402
from splitplus.ui.partsout import rehome  # noqa: E402
from tests.test_part_screens import _press, screen  # noqa: E402,F401
from tests.test_ui_wiring import (_export, _sure_book, make_backend, make_book, own_appdata, qapp, ready,  # noqa: E402,F401
                                  wait_until)

TOP = -1
MID = (80 + 6 * 20 + 6) / 595          # a white gap part-way down a page of the made-up book
KINDS = {"MCQs": SubKind.OBJECTIVE, "Exercises": SubKind.EXERCISES, "Answers": SubKind.ANSWERS,
         "Theory": SubKind.THEORY, "Case-Based": SubKind.CASE_STUDY}


def G(page, y, name, **kw):
    """A guess of the finder."""
    kw.setdefault("certainty", Certainty.SURE)
    return SubSection(page, y, KINDS[name], name, short=name, **kw)


@pytest.fixture
def book(make_backend, tmp_path):  # noqa: F811
    """Chapter 1 (pages 1-4): a nameless first part (1), MCQs (2 .. part-way down 3), Exercises (.. 3),
    Answers (4). Chapter 2 (5-8): MCQs from 6, Answers from 8."""
    b = make_backend()
    b.setOpenAfterExport(False)
    b.setIfSplit(2)                                   # Replace, no question
    b.settings.subsection_files = True
    e = _sure_book(b, tmp_path / "a.pdf")
    assert wait_until(lambda: not e.parts_running)
    secs = e.plan.sections
    for s in secs:
        s.subsections = []
    secs[0].subsections = [G(2, 0.0, "MCQs"), G(3, MID, "Exercises"), G(4, 0.0, "Answers")]
    secs[1].subsections = [G(6, 0.0, "MCQs"), G(8, 0.0, "Answers")]
    b._refresh_plan()
    b.said = []
    b.message.connect(b.said.append)
    return b, e


def _k(e, si, name):
    return next((k for k, x in enumerate(e.plan.sections[si].subsections) if x.short == name), TOP)


def told(b):
    """The last notice, once the window has had its turn (what became of pages is added to the edit's own)."""
    assert wait_until(lambda: not b._say_timer.isActive())
    return b.said[-1] if b.said else ""


def leave(b, e, si, name):
    b.partView.select(si, _k(e, si, name))
    assert b.partView.name == name
    b.partView.toggleLeftOut()


def out_of(e, si=0):
    """The names of the parts of the chapter that are left out."""
    s = e.plan.sections[si]
    return [x[4].short if x[4] else "" for x in chapter_parts(s) if part_left_out(s, x[4])]


def files(e):
    """{name of the file: the words on its pages, as shown}."""
    folder, out = Path(e.exported_to), {}
    for p in folder.rglob("*.pdf"):
        if "Index" not in p.name:
            with pymupdf.open(p) as d:
                out[p.relative_to(folder).as_posix()] = [pg.get_text("text").split() for pg in d]
    return out


def part_files(e):
    return {n: w for n, w in files(e).items() if "/" in n}


def named(e, word):
    return [n for n in part_files(e) if word in n]


def the_counts_are_the_files(b, e, text=""):
    """Blue button, ribbon and result text say what is really in a fresh folder."""
    n = len(files(e))
    assert b._export_words(True).endswith(f"({n})") and b.exportLabel == f"Export {n} PDFs"
    assert b.partView.partCount == len(part_files(e)) == b._part_files_to_write(e, True)
    if text:
        assert text.startswith(f"{n} files written")


# ------------------------------------------------------------------- the files

@pytest.mark.parametrize("name, word", [("", "Part 1"), ("MCQs", "MCQs"), ("Exercises", "Exercises"), ("Answers", "Answers")])
def test_only_that_parts_own_file_is_not_written(book, tmp_path, name, word):
    """First, middle, last, and two that share a page: everything else is word for word the same."""
    b, e = book
    _export(b)
    whole = files(e)
    b.settings.output_dir = str(tmp_path / "again")
    leave(b, e, 0, name)
    assert out_of(e) == [name]
    text, _ok = _export(b)
    now = files(e)
    gone = set(whole) - set(now)
    assert len(gone) == 1 and word in next(iter(gone)) and "Ch-01" in next(iter(gone))
    assert now == {n: w for n, w in whole.items() if n not in gone}
    assert "1 part left out" in text
    the_counts_are_the_files(b, e, text)
    m = json.loads((Path(e.exported_to) / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert len(m["files"]) == len(now)


@pytest.mark.parametrize("pattern, kept", [("{pnum} {part}", "3 MCQs"), ("{part}", "MCQs (2)")])
def test_the_other_parts_keep_their_numbers_and_names(book, tmp_path, pattern, kept):
    """Two parts named alike, one of them left out: the other is still "... (2)", part 3 is still 3."""
    from splitplus.export import ExportOptions, export_book
    _b, e = book
    s = e.plan.sections[0]
    s.subsections[1] = G(3, MID, "MCQs")
    o = ExportOptions(subsection_files=True, part_pattern=pattern)
    was = [f.name for f in export_book(e.plan, tmp_path / "a.pdf", tmp_path / "one", o).files]
    s.first_left_out = s.subsections[0].left_out = True
    r = export_book(e.plan, tmp_path / "a.pdf", tmp_path / "two", o)
    now = [f.name for f in r.files]
    assert len(was) - len(now) == 2 == r.left_out and [n for n in was if n in now] == now
    assert any(n.endswith(f"{kept}.pdf") and "Ch-01" in n for n in now) and "2 parts left out" in r.message


def test_every_part_left_out_is_not_a_chapter_in_one_piece(book, tmp_path):
    b, e = book
    for name in ("", "MCQs", "Exercises", "Answers"):
        leave(b, e, 0, name)
    assert "Every part of this chapter is left out" in b.said[-1]
    assert "4 parts left out" in b._sections.rows[0]["subtitle"] and b._sections.rows[0]["subCount"] == 4
    text, _ok = _export(b)
    assert not [n for n in part_files(e) if "Ch-01" in n] and len(part_files(e)) == 3      # chapter 2's
    chapter = next(w for n, w in files(e).items() if "Ch-01" in n)
    assert len(chapter) == 4                                                    # its own file is whole
    assert "4 parts left out" in text
    the_counts_are_the_files(b, e, text)
    for name in ("", "MCQs", "Answers"):
        leave(b, e, 1, name)
    assert b._part_files_to_write(e, True) == 0 and "Every part of this book is left out" in b._export_parts_tip()


def test_export_chapters_and_export_all_ready(book, tmp_path):
    b, e = book
    leave(b, e, 0, "MCQs")
    done = []
    b.exportFinished.connect(lambda text, ok: done.append(text))
    b.exportAs(False)
    assert wait_until(lambda: done, timeout=60)
    assert not part_files(e) and len(files(e)) == len(e.plan.sections) and "left out" not in done[-1]
    b.settings.subsection_files, b.settings.output_dir = True, str(tmp_path / "ready")
    b._refresh_plan()
    batch = []
    b.batchFinished.connect(batch.append)
    b.exportAllReady()
    assert wait_until(lambda: batch, timeout=60)
    assert "ready" in e.exported_to and len(part_files(e)) == 6
    assert not [n for n in named(e, "MCQs") if "Ch-01" in n]


def test_a_chapter_file_split_later(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    b.setOpenAfterExport(False)
    b.setIfSplit(2)
    loose = make_book(tmp_path / "Loose.pdf", ["Ledger"], per=5, toc=False)
    b.addChapterFiles([str(loose)])
    e = b._entries[-1]
    assert wait_until(lambda: ready(b, e) and not e.parts_running) and e.whole_file
    e.plan.sections[0].subsections = []
    b._refresh_plan()
    b.partsVm.place(2, 0.0)
    b.partsVm.place(4, 0.0)
    b.partsVm.close()
    said = []
    b.message.connect(said.append)
    b.partView.select(0, TOP)
    b.partView.toggleLeftOut()
    assert "no part file" in said[-1] and b.exportLabel == "Export 2 parts" and "1 part left out" in b.planSummary
    text, _ok = _export(b)
    assert sorted(p.name for p in Path(e.exported_to).glob("*.pdf")) == ["Loose - Part 2.pdf", "Loose - Part 3.pdf"]
    assert "1 part left out" in text
    for k in (0, 1):
        b.partView.select(0, k)
        b.partView.toggleLeftOut()
    assert "nothing to export" in said[-1] and "left out" in b._export_blocker(e)
    from splitplus.export import ExportOptions, export_book
    r = export_book(e.plan, loose, tmp_path / "none", ExportOptions(whole_file=True, preset="lossless"))
    assert not r.ok and "left out" in r.message and not list(tmp_path.glob("none/**/*.pdf"))


# ------------------------------------------------------------------- Replace

def test_replace_keeps_the_old_file_of_a_part_left_out(book):
    """The rule of a chapter left unticked: its file from the last export stays, and stays recorded."""
    b, e = book
    _export(b)
    folder = Path(e.exported_to)
    old = next(folder / n for n in named(e, "Exercises"))
    his = next(folder / n for n in named(e, "Answers") if "Ch-01" in n)
    at = old.stat().st_mtime_ns
    leave(b, e, 0, "Exercises")
    leave(b, e, 0, "Answers")
    his.write_bytes(his.read_bytes() + b"\n% his own note")             # he changed this one
    _over, gone, missing, n, why = b._replace_lists(e)
    assert not gone and not missing and n == len(files(e)) - 2 and not why
    _export(b)
    assert old.is_file() and old.stat().st_mtime_ns == at               # not written over, not removed
    assert his.read_bytes().endswith(b"his own note")
    m = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert old.relative_to(folder).as_posix() in [f["name"].replace("\\", "/") for f in m["files"]]
    b.partView.select(0, _k(e, 0, "Exercises"))                          # joined away, not left out: its file goes
    b.partView.toggleLeftOut()
    b.partView.joinBefore()
    _export(b)
    assert not old.is_file()


def test_which_old_files_replace_takes_away_is_unchanged_without_a_part_left_out():
    """Page 4 is shared: most of the old part lay in a ticked chapter that is one piece now."""
    from splitplus.export.exporter import _of_unticked
    one = Section(1, 4, end_y=0.7, title="A")
    two = Section(4, 8, start_y=0.7, title="B", included=False, subsections=[G(6, 0.0, "MCQs")])
    plan = BookPlan("x.pdf", "1:x", 8, sections=[one, two])
    old = {"kind": "subsection", "source_pages": [[4, 4]], "cut_pages": [[4, 0.2, 0.8]]}
    assert not _of_unticked(plan, old)
    two.subsections[0].left_out = True                       # a part left out somewhere else changes nothing here
    assert not _of_unticked(plan, old)


# ------------------------------------------------------------------- the mark

def test_one_undo_step_each_way_and_redo(book):
    b, e = book
    steps = len(b._undo.get(e.uid, []))
    leave(b, e, 0, "MCQs")
    assert len(b._undo[e.uid]) == steps + 1 and "leaving out the part “MCQs”" in b.undoText
    assert "Ctrl+Z" in b.said[-1] and "chapter's own file" in b.said[-1]
    b.undoEdit()
    assert out_of(e) == [] and b.partView.name == "MCQs" and not b.partView.leftOut
    b.redoEdit()
    assert out_of(e) == ["MCQs"] and b.partView.leftOut
    b.partView.toggleLeftOut()
    assert out_of(e) == [] and "back in the export" in b.said[-1] and "putting back" in b.undoText


def test_refused_during_an_export_and_on_a_bookmark(book):
    b, e = book
    b._export_uid = e.uid
    leave(b, e, 0, "MCQs")
    assert out_of(e) == [] and b.said and "export" in b.said[-1].lower()
    b._export_uid = 0
    e.plan.sections[0].subsections[1].cut = False
    b._refresh_plan()
    leave(b, e, 0, "Exercises")
    assert not e.plan.sections[0].subsections[1].left_out and "bookmark only" in b.said[-1]


def test_a_doubtful_part_left_out_is_no_question(book):
    b, e = book
    e.plan.sections[0].subsections[0].certainty = Certainty.CHECK
    b._refresh_plan()
    assert e.part_doubts() == 1 and any(r["kind"] == "part" for r in b._needs.rows)
    leave(b, e, 0, "MCQs")
    assert e.part_doubts() == 0 and not any(r["kind"] == "part" for r in b._needs.rows)
    assert not b.partView.isCheck and "not sure" not in b._export_parts_tip() and b._is_ready(e)
    b.partView.toggleLeftOut()
    assert e.part_doubts() == 1 and b.partView.isCheck


def test_moving_and_naming_keep_the_mark(book):
    b, e = book
    pv = b.partView
    leave(b, e, 0, "MCQs")
    pv.rename("Quiz")
    assert out_of(e) == ["Quiz"]
    pv.nudgeEnd(-1)                                                      # its end = the next part's start
    assert out_of(e) == ["Quiz"] and pv.endPage == 2
    leave(b, e, 0, "Quiz")
    leave(b, e, 0, "")                                                    # the nameless first part
    pv.rename("Theory")
    assert out_of(e) == ["Theory"] and not e.plan.sections[0].first_left_out
    pv.rename("")
    assert out_of(e) == [""]
    b.partsVm.openFor(0)
    b.partsVm.select(_k(e, 0, "Answers"))
    b.partsVm.move(_k(e, 0, "Answers"), 4, MID)
    assert out_of(e) == [""]
    assert next(r for r in b.partsVm.parts.rows if r["n"] == 1)["rangeText"].endswith("left out")
    b.partsVm.close()


@pytest.mark.parametrize("left, join", [("MCQs", "Exercises"), ("Exercises", "Exercises")])
def test_joined_with_an_exported_part_it_is_exported_and_he_is_told(book, left, join):
    b, e = book
    leave(b, e, 0, left)
    b.partView.select(0, _k(e, 0, join))
    b.partView.joinBefore()
    assert out_of(e) == [] and b.partView.name == "MCQs" and "exported again" in told(b)
    assert "no longer a separate part" in b.said[-1] and "page 3" in b.said[-1]
    b.undoEdit()
    assert out_of(e) == [left]
    b.partsVm.openFor(0)                                                 # the same with Delete in Review
    b.partsVm.select(_k(e, 0, join))
    b.partsVm.remove()
    assert out_of(e) == [] and "exported again" in told(b)
    b.partsVm.close()


def test_two_left_out_parts_joined_stay_left_out(book):
    b, e = book
    leave(b, e, 0, "MCQs")
    leave(b, e, 0, "Exercises")
    b.partView.joinBefore()
    assert out_of(e) == ["MCQs"] and "exported again" not in told(b)


def test_the_parts_plan_keeps_the_mark(book):
    b, e = book
    leave(b, e, 0, "MCQs")
    pp = b.partsPlanVm
    pp.open()
    keys = [r["key"] for r in pp.rows.rows]
    pp.setName(keys.index("MCQs"), "MCQ practice")
    pp.done()
    assert out_of(e, 0) == ["MCQ practice"] and out_of(e, 1) == []
    pp.open()
    keys = [r["key"] for r in pp.rows.rows]
    pp.setCut(keys.index("Exercises"), False)                            # its pages go to the part before: left out
    pp.done()
    assert out_of(e, 0) == [] and "Page 2 and part of page 3 are exported again" in told(b)
    b.undoEdit()
    assert out_of(e, 0) == ["MCQ practice"]


def test_chapters_joined_split_and_moved(book):
    b, e = book
    leave(b, e, 0, "Answers")
    b.selectSection(0)
    b.mergeWithNext()                                  # chapter 2's nameless first page joins chapter 1's last part
    assert out_of(e, 0) == [] and "now one file" in told(b) and "Page 4 is exported again" in b.said[-1]
    b.undoEdit()
    assert out_of(e, 0) == ["Answers"]
    b.selectSection(1)
    leave(b, e, 1, "MCQs")                              # pages 6-7
    b.selectSection(1)
    b.splitSectionAt(7)
    assert out_of(e, 1) == ["MCQs"] and out_of(e, 2) == [""], "page 7 was left out and is so still"
    b.undoEdit()
    leave(b, e, 1, "MCQs")
    leave(b, e, 1, "")                                  # page 5: chapter 2's first part
    b.selectSection(1)
    b.nudgeStart(-1)                                    # chapter 1's part of page 4 goes with the page, its mark too
    assert out_of(e, 1) == ["Answers"] and out_of(e, 0) == []
    b.undoEdit()
    e.plan.sections[0].subsections.pop()                # no part begins on page 4 now: exported with Exercises
    b._refresh_plan()
    b.selectSection(1)
    b.nudgeStart(-1)                                    # chapter 2's first part, left out, takes page 4: exported
    assert e.plan.sections[1].start_page == 4 and out_of(e, 1) == [] and "Pages 4-5 are exported again" in told(b)
    leave(b, e, 1, "")
    b.selectSection(1)
    b.nudgeStart(1)
    b.nudgeStart(1)                                     # chapter 2 begins at MCQs: its first part went to chapter 1
    assert e.plan.sections[1].start_page == 6 and out_of(e, 1) == [] and out_of(e, 0) == []


def _found(e, *subs):
    """The answer of a part search: chapter 1 with these parts, the others as they are."""
    new = copy.deepcopy(e.plan)
    for s in new.sections:
        for x in s.subsections:
            x.left_out = False
        s.first_left_out = False
    new.sections[0].subsections = [copy.copy(x) for x in subs]
    return new


def test_a_part_search_that_lands_later_keeps_the_mark(book):
    b, e = book
    asked = copy.deepcopy(e.plan)
    leave(b, e, 0, "MCQs")
    leave(b, e, 0, "")
    b.renameSection("Other", "1")                       # (Undo's copy has the marks too)
    new = _found(e, G(1, 0.0, "Theory"), G(2, 0.01, "MCQs"), G(4, 0.0, "Answers"))
    b._parts_done(e, e.generation, new, asked, "", {})
    assert out_of(e) == ["Theory"], "Exercises went into MCQs, which is exported then"
    b.undoEdit()
    b.undoEdit()                                        # before the first part was left out
    assert "Theory" not in out_of(e)
    e.plan.sections[0].subsections = [G(1, 0.0, "Theory"), G(2, 0.0, "MCQs"), G(4, 0.0, "Answers")]
    b._refresh_plan()
    s = e.plan.sections[0]
    s.subsections[1].left_out = True
    new = _found(e, G(1, 0.0, "Theory"), G(2, 0.01, "MCQs"), G(4, 0.0, "Answers"))
    b._parts_done(e, e.generation, new, copy.deepcopy(e.plan), "", {})
    assert out_of(e) == ["MCQs"]


def test_a_turned_page_read_again_keeps_the_mark(monkeypatch):
    s = Section(1, 6, title="ABC", subsections=[G(1, 0.0, "Theory"), G(3, 0.3, "MCQs"), G(5, 0.0, "Answers")])
    s.subsections[1].left_out = True
    plan = BookPlan("x.pdf", "1:x", 6, sections=[s])
    monkeypatch.setattr(turnedparts.finder, "_parts_of", lambda sec, read: [G(3, 0.7, "MCQs")])
    how = partsout.How(plan.page_edits)
    was = partsout.State.of(plan.sections, how)
    turnedparts.merge(plan, {3: None})
    now, did = partsout.settle(was, plan.sections, how)
    assert not did["changed"] and partsout.changes(was, now) == ([(3, False)], [])
    assert [(x.short, x.start_y, x.left_out) for x in s.subsections] == [
        ("Theory", 0.0, False), ("MCQs", 0.7, True), ("Answers", 0.0, False)]


def test_a_copy_kept_for_undo_keeps_its_own_marks(book):
    _b, e = book
    live = e.plan.sections
    copied = copy.deepcopy(live)
    live[0].subsections[0].left_out = True
    copied[0].subsections[2].left_out = True
    partanswer.into_copy(copied, live)
    assert [x.left_out for x in copied[0].subsections] == [False, False, True]
    assert [x.left_out for x in live[0].subsections] == [True, False, False]


# ------------------------------------------------------------------- remembered

def _reopened(e):
    """The same book analysed again: the same chapters, no parts yet, and his last export put back."""
    new = copy.deepcopy(e.plan)
    for s in new.sections:
        s.subsections, s.first_left_out, s.left_out_at = [], False, []
        s.start_y = 0.0
    rec = corrections.load(e.plan.fingerprint)
    assert rec["sessions"][-1]["parts"]["parts_left_out"]
    return new, learned.apply_same_book(new, rec)


def test_remembered_when_the_book_is_opened_again(book):
    b, e = book
    b.partView.select(1, _k(e, 1, "Answers"))
    b.partView.rename("Key")                             # a line of his
    for si, name in ((0, "MCQs"), (0, ""), (1, "Key")):
        leave(b, e, si, name)
    _export(b)
    new, said = _reopened(e)
    assert "3 parts left out again" in said
    assert new.sections[1].subsections[0].left_out
    found = _found(e, *[x for x in e.plan.sections[0].subsections])
    for x in found.sections[0].subsections:
        x.left_out = False
    found.sections[1].subsections = [G(6, 0.0, "MCQs")]
    partanswer.take(new.sections, found.sections, copy.deepcopy(new.sections))
    for i, want in enumerate((["", "MCQs"], ["Key"])):
        s = new.sections[i]
        assert [x[4].short if x[4] else "" for x in chapter_parts(s) if part_left_out(s, x[4])] == want
        assert s.left_out_at == []


def test_a_place_waiting_goes_with_its_page_to_the_chapter_before():
    """The start of a chapter part-way down a page is measured after the record is put back."""
    a = Section(1, 5, end_y=0.4, title="A", subsections=[G(3, 0.0, "MCQs"), G(5, 0.1, "Answers")])
    b = Section(5, 9, start_y=0.4, title="B", subsections=[G(7, 0.0, "MCQs")], left_out_at=[[5, 0.1], [5, 0.4]])
    rehome([a, b])
    assert [x.left_out for x in a.subsections] == [False, True] and b.first_left_out and not b.left_out_at


def test_files_saved_before_this_open_as_before(book):
    _b, e = book
    d = json.loads(json.dumps(e.plan.to_dict(), default=str))
    for s in d["sections"]:
        del s["first_left_out"], s["left_out_at"]
        for x in s["subsections"]:
            del x["left_out"]
    old = BookPlan.from_dict(d)
    assert [chapter_parts(s) for s in old.sections] == [chapter_parts(s) for s in e.plan.sections]
    assert not any(part_left_out(s, x[4]) for s in old.sections for x in chapter_parts(s))
    rec = {"sessions": [{"starts": [], "parts": {"rule": 2}}]}
    assert not any("left out again" in t for t in learned._put_back_parts_plan(old, rec["sessions"][0]["parts"]))
    e.plan.sections[0].subsections[0].left_out = e.plan.sections[0].first_left_out = True
    kept = BookPlan.from_dict(json.loads(json.dumps(e.plan.to_dict(), default=str)))
    assert kept.sections[0].subsections[0].left_out and kept.sections[0].first_left_out


def test_review_counts_it_as_a_change(book):
    b, e = book
    b.partsVm.openFor(0)
    was = b.partsVm.changeCount
    b.partView.select(0, _k(e, 0, "MCQs"))
    b.partView.toggleLeftOut()
    assert b.partsVm.changeCount == was + 1
    b.partsVm.close()


def test_marks_never_move_to_another_part_random_edits(book):
    """Any mix of edits: every page of a part he exported before is exported still."""
    import random
    b, e = book
    pv, start = b.partView, copy.deepcopy(e.plan.sections)

    def exported():
        out = set()
        for s in e.plan.sections:
            for p0, y0, p1, y1, sub in (chapter_parts(s) if s.kind == SectionKind.CHAPTER else []):
                if not part_left_out(s, sub):
                    out |= {(p, h) for p in range(p0, p1 + 1) for h in (0.1, 0.9)
                            if (p, h) >= (p0, y0) and (p, h) < (p1, y1)}
        return out
    for seed in range(40):
        rnd = random.Random(seed)
        e.plan.sections = copy.deepcopy(start)
        b._sel = 0
        b._refresh_plan()
        for _ in range(8):
            si = rnd.randrange(len(e.plan.sections))
            rows = [r for r in b._sections.rows[si]["subsections"] if r["cuts"]]
            if not rows:
                continue
            pv.select(si, rnd.choice(rows)["k"])
            before, do = exported(), rnd.choice(["out", "join", "next", "name", "merge", "split"])
            if do == "out":
                pv.toggleLeftOut()
                continue
            if do == "merge":
                b.selectSection(si)
                b.mergeWithNext()
            elif do == "split":
                b.selectSection(si)
                b.splitSectionAt(e.plan.sections[si].end_page)
            else:
                {"join": pv.joinBefore, "next": pv.joinNext, "name": lambda: pv.rename("Theory")}[do]()
            assert before <= exported(), (seed, do, before - exported())


# ------------------------------------------------------------------- the screen

def test_the_menu_the_panel_and_the_greyed_row(screen):  # noqa: F811
    from tests.test_menus import _click, _find
    s = screen()
    b = s.b
    s.open(0)
    row = lambda name, k=1: _find(s.part(k), name)  # noqa: E731
    assert not row("partRowLeftOut").property("visible")
    ink = row("partRowTitle").property("color")
    _click(s.win, s.part(1))                                          # right-click: the part's menu
    item = s.get("partMenuLeaveOut")
    assert item.property("text") == "Leave this part out" and item.property("enabled")
    _press(item)
    s.settle(0)
    assert s.e.plan.sections[0].subsections[1].left_out and b.partView.selectedKey == 1
    assert row("partRowLeftOut").property("visible") and row("partRowLeftOut").property("text") == "left out"
    assert row("partRowTitle").property("color") != ink and not row("partRowBadge").property("visible")
    assert not row("partRowLeftOut", 0).property("visible")
    assert "1 left out" in s.get("partsSeen").property("text")
    button = s.get("partLeaveOut")
    assert button.property("visible") and button.property("text") == "Put it back in the export"
    assert "left out of the export" in s.get("partInfo").property("text")
    _click(s.win, button, Qt.MouseButton.LeftButton)
    s.settle(0)
    assert not s.e.plan.sections[0].subsections[1].left_out and not row("partRowLeftOut").property("visible")
    assert button.property("text") == "Leave this part out"
    s.key(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    s.settle(0)
    assert s.e.plan.sections[0].subsections[1].left_out and row("partRowLeftOut").property("visible")
    _click(s.win, s.part(1))
    assert s.get("partMenuLeaveOut").property("text") == "Put it back in the export"
    s.key(Qt.Key.Key_Escape)
    QTest.qWait(200)
