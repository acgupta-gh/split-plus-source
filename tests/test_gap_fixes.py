"""Faults found by the gap hunt of 24 Dec 2026: pages that left or entered the export without a
word, and a change Review's Cancel kept. Off-screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from splitplus.models import Certainty, SectionKind, SubKind, SubSection  # noqa: E402
from tests.test_ui_wiring import _sure_book, make_backend, own_appdata, qapp  # noqa: E402,F401


def _said(b):
    out = []
    b.message.connect(out.append)
    return out


def test_a_chapter_started_inside_the_front_pages_is_a_chapter(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    front = e.plan.sections[0]
    front.kind, front.title, front.number = SectionKind.FRONT_MATTER, "Front matter", ""
    assert front.page_count > 1
    b._refresh_plan()
    b.selectSection(0)
    files = b._files_to_write(e)[0]
    b.splitSectionAt(front.start_page + 1)
    new = e.plan.sections[1]
    assert new.kind == SectionKind.CHAPTER and new.included and "matter" not in new.title
    assert e.plan.sections[0].kind == SectionKind.FRONT_MATTER
    assert b._files_to_write(e)[0] == files + 1          # it is exported
    b.selectSection(1)
    b.renameSection("Ledger", "1")                       # and takes a chapter number
    assert (new.title, new.number) == ("Ledger", "1")
    b.undoEdit()
    b.undoEdit()
    assert e.plan.sections[0].kind == SectionKind.FRONT_MATTER and b._files_to_write(e)[0] == files


@pytest.mark.parametrize("out", [0, 1])
def test_joining_with_a_left_out_chapter_never_drops_the_other_silently(make_backend, tmp_path, out):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    first, last = e.plan.sections[0].start_page, e.plan.sections[1].end_page
    e.plan.sections[out].included = False
    b._refresh_plan()
    said = _said(b)
    b.selectSection(1)
    b.mergeWithPrevious()
    s = e.plan.sections[0]
    assert (s.start_page, s.end_page) == (first, last) and s.included
    assert "left out" in said[-1]
    b.undoEdit()
    assert [x.included for x in e.plan.sections[:2]] == [out != 0, out != 1]


def test_joining_two_left_out_chapters_stays_left_out(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    for s in e.plan.sections[:2]:
        s.included = False
    b._refresh_plan()
    said = _said(b)
    b.selectSection(0)
    b.mergeWithNext()
    assert not e.plan.sections[0].included and "left out" not in said[-1]


def test_joining_a_chapter_to_the_front_pages_says_they_are_not_saved(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    e.plan.sections[0].kind = SectionKind.FRONT_MATTER
    b._refresh_plan()
    said = _said(b)
    b.selectSection(1)
    b.mergeWithPrevious()
    assert "not saved" in said[-1]


def test_cancel_in_review_counts_a_kind_set_to_not_cut(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    s = e.plan.sections[0]
    s.subsections = [SubSection(s.start_page + 1, 0.0, SubKind.OBJECTIVE, "Multiple Choice Questions", Certainty.SURE,
                                "", "MCQs")]
    b._refresh_plan()
    r = b.partsVm
    r.openFor(0)
    assert r.changeCount == 0
    e.plan.sections[0].subsections[0].cut = False        # what the parts plan's Done does
    b._refresh_plan()
    asked = []
    r.askFirst.connect(lambda kind, text: asked.append(kind))
    r.cancel()
    assert asked == ["cancel"] and r.isOpen
    r.throwAway()
    assert e.plan.sections[0].subsections[0].cut
