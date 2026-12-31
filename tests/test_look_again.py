"""An open book is looked at again for parts when Split+ finds more of them than before (30 Dec 2026). His book
went on lacking parts after the update that finds them: an open book kept the old answer. Made-up books only."""
from __future__ import annotations

import ast
import copy
import hashlib
import json
from pathlib import Path

import pytest

import splitplus
from splitplus.export.exporter import chapter_parts
from splitplus.library.openbooks import pack, unpack
from splitplus.models import Certainty, Section, SubKind, SubSection
from splitplus.subsections import partnames
from splitplus.subsections.finder import FINDER
from splitplus.ui import lookagain, partanswer
from splitplus.ui.partrows import _place
from tests.test_open_books import _no_finder, session  # noqa: F401
from tests.test_redo import _settled
from tests.test_ui_wiring import _export, _sure_book, make_backend, own_appdata, qapp, wait_until  # noqa: F401

NAMES = ["Sets", "Algebra", "Geometry", "Trigonometry"]          # four pages each: Algebra is 5-8


def G(page, y, short, kind=SubKind.OBJECTIVE):
    return SubSection(page, y, kind, short, Certainty.SURE, "", short)


def finds(*parts, asked=None):
    def finder(path, plan, progress=None, cancel=None):
        if asked is not None:
            asked.append(str(path))
        out = copy.deepcopy(plan)
        out.sections[1].subsections = [G(*p) for p in parts]
        return out
    return finder


OLD = finds((5, 0.0, "Theory"), (6, 0.40, "MCQs"), (8, 0.0, "Answers"))
MORE = ((5, 0.0, "Theory"), (6, 0.42, "MCQs"), (7, 0.30, "Missing Value"), (8, 0.0, "Answers"))


def by_an_older_split(folder: Path) -> None:
    """The kept books as 2.21.0 wrote them: they do not say which finder answered."""
    n = 0
    for f in folder.glob("*.json"):
        raw = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("entry"), dict):
            kept = unpack(raw["entry"])
            for k in ("parts_by", "parts_new", "old_names"):
                kept.pop(k, None)
            raw["entry"], n = pack(kept), n + 1
            f.write_text(json.dumps(raw), encoding="utf-8")
    assert n


@pytest.fixture
def kept(session, tmp_path):  # noqa: F811
    """kept(change) = a book worked on in 2.21.0 and closed; returns what its chapter 2 was made into then."""
    def make(change=None):
        b = session(part_finder=OLD)
        b.setSubsectionFiles(True)
        e = _sure_book(b, tmp_path / "a.pdf", NAMES)
        _settled(b, e)
        b.selectSection(1)
        if change:
            change(b, e)
            _settled(b, e)
        was = labels(e)
        b.shutdown()
        by_an_older_split(session.folder)
        return was
    return make


def labels(e, i=1):
    return [(p[0], x.short if x else "") for p in chapter_parts(e.plan.sections[i]) for x in [p[4]]]


def again(session, **kw):  # noqa: F811
    b = session(analyzer=_no_finder, inspector=_no_finder, **kw)
    (e,) = b._entries
    assert wait_until(lambda: e.parts_done and not e.parts_running and not e.looking_again)
    _settled(b, e)
    return b, e


def test_what_is_found_now_comes_in_and_is_new_and_his_own_work_stays(session, kept):  # noqa: F811
    def his(b, e):
        s = e.plan.sections[1]
        partnames.set_name(s.subsections[2], "My answers", keep_kind=True)
        s.subsections[2].by_hand = True
        e.plan.sections[2].title = "My geometry"
        e.parts_seen += [_place(6, 0.40), _place(8, 0.0), _place(7, 0.30)]    # (the last: ticked when it was no file)
        e.changed()
        b._refresh_plan()
    was = kept(his)
    assert was == [(5, "Theory"), (6, "MCQs"), (8, "My answers")]
    asked = []
    b, e = again(session, part_finder=finds(*MORE, asked=asked))
    assert len(asked) == 1
    assert labels(e) == [(5, "Theory"), (6, "MCQs"), (7, "Missing Value"), (8, "My answers")]
    assert e.parts_new == [_place(7, 0.30)] and _place(7, 0.30) not in e.parts_seen
    assert _place(6, 0.42) in e.parts_seen and _place(8, 0.0) in e.parts_seen, "a part a hair lower keeps its tick"
    assert e.plan.sections[2].title == "My geometry" and [s.start_page for s in e.plan.sections] == [1, 5, 9, 13]
    told = [x for x in b.said if "finds more parts now" in x]
    assert len(told) == 1 and "1 part in 'a' (chapter 2)" in told[0] and "“new”" in told[0], b.said
    b.shutdown()
    # asked once only; what is new is still marked the next time
    b, e = again(session, part_finder=_no_finder)
    assert e.parts_new == [_place(7, 0.30)] and e.parts_by == FINDER and not any("finds more" in x for x in b.said)


def test_a_chapter_with_a_line_of_his_gets_the_rest_cut_too(session, kept):  # noqa: F811
    """His "Drop the old rule": until 2.21.0 only his own lines cut a chapter like this one."""
    def his(b, e):
        s = e.plan.sections[1]
        s.subsections[1].by_hand = True
        s.hand_only = True
        b._refresh_plan()
    assert kept(his) == [(5, "Theory"), (6, "MCQs")]
    _b, e = again(session, part_finder=finds(*MORE))
    assert labels(e) == [(5, "Theory"), (6, "MCQs"), (7, "Missing Value"), (8, "Answers")]
    s = e.plan.sections[1]
    assert not s.hand_only and [x.by_hand for x in s.subsections if x.short == "MCQs"] == [True]
    assert next(x for x in s.subsections if x.by_hand).start_y == 0.40, "his line stays exactly where he put it"


def test_left_out_and_removed_stay_so(session, kept):  # noqa: F811
    def his(b, e):
        s = e.plan.sections[1]
        s.subsections[2].left_out = True
        s.dropped_parts = [[7, 0.30]]                       # a line there he had taken away
        b._refresh_plan()
    kept(his)
    _b, e = again(session, part_finder=finds(*MORE))
    s = e.plan.sections[1]
    assert [x.short for x in s.subsections if x.left_out] == ["Answers"]
    assert labels(e) == [(5, "Theory"), (6, "MCQs"), (8, "Answers")] and e.parts_new == []


def test_a_search_that_fails_leaves_the_parts_as_they_are_and_is_tried_again(session, kept):  # noqa: F811
    was = kept()

    def broken(*a, **k):
        raise RuntimeError("no")
    b, e = again(session, part_finder=broken)
    assert labels(e) == was and e.parts_done and not e.parts_failed and e.parts_by < FINDER
    b.shutdown()
    _b, e = again(session, part_finder=finds(*MORE))
    assert len(labels(e)) == 4 and e.parts_new == [_place(7, 0.30)]


def test_nothing_is_said_when_nothing_is_new(session, kept):  # noqa: F811
    was = kept()
    b, e = again(session, part_finder=OLD)
    assert labels(e) == was and e.parts_new == [] and e.parts_by == FINDER
    assert not any("finds more" in x for x in b.said)


def test_the_notice_names_the_parts_check_only_where_there_is_one():
    some = [("a", ["2"], False)]
    assert "marked “new”" in lookagain.words(some) and "marked" not in lookagain.words(some, checked=False)
    assert "1 part in 'a' (chapter 2)" in lookagain.words(some, checked=False)


def test_files_exported_before_are_said_to_lack_them(session, kept):  # noqa: F811
    def his(b, e):
        b.setOpenAfterExport(False)
        b.setSubsectionFiles(True)
        _export(b)
        assert b.unexportedCount == 0
    kept(his)
    b, e = again(session, part_finder=finds(*MORE))
    assert e.unexported and b.unexportedCount == 1
    assert any("Files exported before do not have them" in x for x in b.said)


def test_after_two_crashes_no_book_is_read(session, kept):  # noqa: F811
    was = kept()
    (session.folder / "opening").write_text("2", encoding="utf-8")
    b = session(analyzer=_no_finder, inspector=_no_finder, part_finder=_no_finder)
    (e,) = b._entries
    assert labels(e) == was and e.parts_by < FINDER and not e.looking_again


# ---------------------------------------------------------------- "Competency Based Questions" is a part of its own
def _line(short, title, **kw):
    return SubSection(6, 0.4, SubKind.CASE_STUDY, title, Certainty.SURE, f"Heading '{title}'", short, by_hand=True, **kw)


def test_his_old_line_takes_the_better_name_and_a_name_of_his_own_stays():
    a = _line("Case-Based", "Competency Based Questions", printed="Competency Based Questions")
    assert partnames.renew_name(a) and partnames.name_of(a) == "Competency-Based"
    b = _line("Case-Based", "Case Study Based Questions", printed="Case Study Based Questions")
    assert not partnames.renew_name(b) and partnames.name_of(b) == "Case-Based"
    c = _line("My cases", "My cases", printed="Competency Based Questions")
    assert not partnames.renew_name(c) and partnames.name_of(c) == "My cases"


@pytest.mark.parametrize("y", [0.40, 0.42])                    # at the very place of his line, or a hair off it
def test_his_line_without_the_printed_words_gets_the_name_of_what_is_found_there(y):
    """His book: a line brought back from his last export says only "Case Based Questions"."""
    his = SubSection(6, 0.40, SubKind.CASE_STUDY, "Case Based Questions", Certainty.SURE, "learned from your earlier fix of this book",
                     "Case-Based", by_hand=True)
    cur = [Section(5, 8, title="Algebra", number="2", subsections=[his])]
    found = copy.deepcopy(cur)
    found[0].subsections = [SubSection(6, y, SubKind.CASE_STUDY, "Competency Based Questions", Certainty.SURE, "", "Competency-Based",
                                       printed="Competency Based Questions")]
    partanswer.keep_hand_parts(cur, found, {}, old_names=True)
    (x,) = found[0].subsections
    assert x is his and partnames.name_of(x) == "Competency-Based" and x.start_y == 0.40


# ---------------------------------------------------------------- the two rules a later change must not forget
def test_parts_past_a_chapters_end_do_not_come_in():
    was = [Section(1, 4, title="A", number="1"), Section(5, 8, title="B", number="2")]
    found = copy.deepcopy(was)
    found[0].end_page, found[1].start_page = 5, 6                      # the search would move a start: not now
    found[0].subsections = [G(2, 0.0, "MCQs"), G(5, 0.0, "Answers")]
    lookagain.hold_starts(found, was)
    assert (found[0].end_page, found[1].start_page) == (4, 5) and [x.start_page for x in found[0].subsections] == [2]


# {FINDER: what the three files that find the parts hold, comments and layout apart}
FOUND_BY = {2: "bb3b99f9add4a97f"}               # (31 Dec 2026: a start he placed himself is not measured; it finds the same)


def test_a_finder_that_changed_says_so():
    """Red = headings.py, pagelines.py or finder.py was changed. Does it find MORE or OTHER parts now? Then raise
    FINDER in finder.py (open books are asked again after the update) and write the new line here. Does it find
    exactly the same (a faster way, a new name)? Then only write the new value beside the same number."""
    folder = Path(splitplus.__file__).parent / "subsections"
    text = "\n".join(ast.dump(ast.parse((folder / f).read_text(encoding="utf-8")))
                     for f in ("headings.py", "pagelines.py", "finder.py"))
    now = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    assert FOUND_BY.get(FINDER) == now and max(FOUND_BY) == FINDER, now
