"""What he does while the part search runs (review of 2.14.2, points 1, 2, 3 and 11; 22 Dec 2026).

The search measures where a chapter that begins part-way down a page starts, and finds the parts.
It takes up to two minutes on a big scan, and he edits meanwhile. Off-screen, made-up books.
"""
import copy
import os
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402

from splitplus.models import BookPlan, Certainty, FixKind, PageFix, Section, SectionKind  # noqa: E402
from splitplus.models import SubKind, SubSection  # noqa: E402
from splitplus.subsections import find_subsections  # noqa: E402
from tests.test_turned_starts import TITLES, make_book  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp, ready, wait_until  # noqa: E402,F401


class Held:
    """The real search, held until the test lets it go; counts its runs."""

    def __init__(self):
        self.gate, self.runs = threading.Event(), 0

    def __call__(self, path, plan, progress, cancel):
        self.runs += 1
        self.gate.wait(30)
        return find_subsections(path, plan, progress, cancel)


@pytest.fixture
def searching(make_backend, tmp_path):  # noqa: F811
    """A book whose chapters are shown and whose part search has begun but not answered."""
    held = Held()
    b = make_backend(part_finder=held)
    (e,) = b.add_paths([make_book(tmp_path / "a.pdf")])
    assert wait_until(lambda: held.runs and e.has_plan)
    assert [s.title for s in e.plan.sections] == TITLES and ch2(e).start_y == 0.0
    yield b, e, held
    held.gate.set()


def ch2(e):
    return next(s for s in e.plan.sections if s.start_page == 4)


def answered(b, e, held):
    held.gate.set()
    assert wait_until(lambda: ready(b, e) and e.parts_done and not e.parts_running and not e.turns_checking)


# ---------------------------------------------------------------- 1: Ctrl+Z

def test_ctrl_z_after_the_answer_keeps_the_measured_start(searching):
    b, e, held = searching
    b.selectSection(2)
    b.renameSection("Coordinate Geometry Basics", "3")
    answered(b, e, held)
    y = ch2(e).start_y
    assert 0.30 < y < 0.42
    b.undoEdit()
    assert e.plan.sections[2].title == TITLES[2]              # the rename is undone ...
    assert ch2(e).start_y == pytest.approx(y)                 # ... and nothing else (2.14.2: 0.0, silently)
    assert (e.plan.sections[0].end_page, e.plan.sections[0].end_y) == (4, pytest.approx(y))
    assert not e.plan.check()
    b.redoEdit()
    assert e.plan.sections[2].title == "Coordinate Geometry Basics" and ch2(e).start_y == pytest.approx(y)


def test_redo_after_the_answer_keeps_the_measured_start(searching):
    b, e, held = searching
    b.selectSection(2)
    b.renameSection("Coordinate Geometry Basics", "3")
    b.undoEdit()
    answered(b, e, held)
    y = ch2(e).start_y
    assert y > 0.3
    b.redoEdit()
    assert e.plan.sections[2].title == "Coordinate Geometry Basics" and ch2(e).start_y == pytest.approx(y)


def test_ctrl_z_back_to_other_chapters_measures_them_again(searching):
    """He joined two chapters while the search ran; back as they were, their shared page was never
    measured with them: it is, by itself, and quickly."""
    b, e, held = searching
    b.selectSection(1)
    b.mergeWithPrevious()
    assert len(e.plan.sections) == 2
    answered(b, e, held)
    b.undoEdit()
    assert [s.title for s in e.plan.sections] == TITLES
    assert wait_until(lambda: e.parts_done and not e.parts_running)
    assert 0.30 < ch2(e).start_y < 0.42 and not e.plan.check()


# ---------------------------------------------------------------- 2: what he typed

def test_a_number_a_name_and_looks_right_given_meanwhile_stay(searching):
    b, e, held = searching
    b.selectSection(0)
    b.renameSection("Sets", "7")
    e.plan.sections[2].certainty, e.plan.sections[2].why = Certainty.SURE, ""
    answered(b, e, held)
    assert (e.plan.sections[0].title, e.plan.sections[0].number) == ("Sets", "7")    # 2.14.2: the number was lost
    assert e.plan.sections[2].certainty == Certainty.SURE
    assert ch2(e).start_y > 0.3
    assert held.runs == 1                                     # 11: and the book was not read again


# ---------------------------------------------------------------- 3: Review's Cancel

def test_review_opened_meanwhile_counts_no_change_he_did_not_make(searching):
    b, e, held = searching
    ed = b.partsVm
    ed.openFor(2)
    assert ed.changeCount == 0
    answered(b, e, held)
    y = ch2(e).start_y
    assert y > 0.3 and ed.changeCount == 0                    # 2.14.2: "1 change"
    ed.renameChapter("Another name", "3")
    ed.throwAway()
    assert e.plan.sections[2].title == TITLES[2]
    assert ch2(e).start_y == pytest.approx(y) and not e.plan.check()


# ---------------------------------------------------------------- 11: pages read once

def _counting(monkeypatch):
    from splitplus.subsections import finder
    read, real = [], finder.read_page

    def one(page, *a, **k):
        read.append(page.number + 1)
        return real(page, *a, **k)
    monkeypatch.setattr(finder, "read_page", one)
    return read


def _plan(path):
    return BookPlan(str(path), "x", 10, sections=[
        Section(1, 3, SectionKind.CHAPTER, TITLES[0], "1", Certainty.SURE),
        Section(4, 7, SectionKind.CHAPTER, TITLES[1], "2", Certainty.SURE),
        Section(8, 10, SectionKind.CHAPTER, TITLES[2], "3", Certainty.SURE)])


def test_pages_read_before_are_not_read_again_and_the_answer_is_the_same(tmp_path, monkeypatch):
    read = _counting(monkeypatch)
    path = make_book(tmp_path / "a.pdf")
    known: dict = {}
    first = find_subsections(str(path), _plan(path), known=known)
    assert len(known) == 10 and sorted(set(read)) == list(range(1, 11))
    fresh = find_subsections(str(path), _plan(path))
    read.clear()
    again = find_subsections(str(path), _plan(path), known=known)
    assert read == [] and again.sections == first.sections == fresh.sections


def test_a_page_turned_since_is_read_again_and_no_other(tmp_path, monkeypatch):
    read = _counting(monkeypatch)
    path = make_book(tmp_path / "a.pdf")
    known: dict = {}
    find_subsections(str(path), _plan(path), known=known)
    read.clear()
    turned = _plan(path)
    turned.fixes.append(PageFix(4, FixKind.ROTATE, 180, "Turned by you", True))
    fresh = find_subsections(str(path), copy.deepcopy(turned))
    read.clear()
    got = find_subsections(str(path), turned, known=known)
    assert read == [4] and got.sections == fresh.sections


def test_in_the_app_a_moved_start_reads_no_page_twice(make_backend, tmp_path, monkeypatch):  # noqa: F811
    """The app's own search: an edit that makes the answer old asks again from the pages it has."""
    from splitplus.ui import models
    read = _counting(monkeypatch)
    gate, runs, real = threading.Event(), [], models._default_part_finder

    def finder(path, plan, progress, cancel, known=None):
        runs.append(len(known))
        out = real(path, plan, progress, cancel, known)
        gate.wait(30)
        return out
    finder.remembers = True
    b = make_backend(part_finder=finder)
    (e,) = b.add_paths([make_book(tmp_path / "a.pdf")])
    assert wait_until(lambda: len(e.part_pages) == 10)
    b.selectSection(2)
    b.moveStartTo(9)
    gate.set()
    assert wait_until(lambda: ready(b, e) and e.parts_done and not e.parts_running)
    assert runs == [0, 10] and len(read) == 10
    assert ch2(e).start_y > 0.3 and e.plan.sections[2].start_page == 9


# ---------------------------------------------------------------- his own line above a measured start

def test_his_line_above_the_measured_start_goes_to_the_chapter_before(searching):
    b, e, held = searching
    ch2(e).subsections = [SubSection(4, 0.2, SubKind.THEORY, "Mine", Certainty.SURE, "", "Mine", by_hand=True),
                          SubSection(5, 0.5, SubKind.THEORY, "Also mine", Certainty.SURE, "", "Also mine", by_hand=True)]
    answered(b, e, held)
    mine = [(i, x.title) for i, s in enumerate(e.plan.sections) for x in s.subsections if x.by_hand]
    assert mine == [(0, "Mine"), (1, "Also mine")] and not e.plan.check()
