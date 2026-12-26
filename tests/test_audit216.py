"""The audit of 2.16.1 (docs/AUDIT-2.16.md), Round 1: work lost, a wrong file, or something not said.
Made-up books only; off-screen; nothing outside tmp_path."""
from __future__ import annotations

import io
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pymupdf  # noqa: E402
import pytest  # noqa: E402

from splitplus.models import BookPlan, Certainty, FixKind, PageFix, Section, SectionKind, SubKind, SubSection  # noqa: E402
from splitplus.quality import inspect_book  # noqa: E402
from splitplus.subsections import apart, find_subsections, finder  # noqa: E402
from splitplus.ui import partanswer, turnedparts  # noqa: E402
from tests.test_turned_starts import TITLES, _plan, make_book  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp, ready, wait_until  # noqa: E402,F401

real_read = finder.read_page


def failing(monkeypatch, pages, times=99):
    """The page reader of the part search fails `times` times on these pages."""
    left = {p: times for p in pages}

    def read(page, no, rot=0):
        if left.get(no, 0) > 0:
            left[no] -= 1
            raise OSError("the text reader gave up")
        return real_read(page, no, rot)
    monkeypatch.setattr(finder, "read_page", read)
    monkeypatch.setattr(turnedparts, "read_page", read)
    return left


# ------------------------------------------------------- 1. a page the part search could not read
def test_a_page_that_fails_once_is_read_again(tmp_path, monkeypatch):
    path = make_book(tmp_path / "b.pdf")
    want = _plan(path)
    failing(monkeypatch, [4], 1)
    got = _plan(path)
    assert got.sections == want.sections and got.parts_unread == []
    assert got.sections[1].start_y > 0.3


def test_the_pages_not_read_come_back_from_the_helper_process(tmp_path, monkeypatch):
    path = make_book(tmp_path / "b.pdf")
    failing(monkeypatch, [4, 6])
    assert _plan(path).parts_unread == [4, 6]
    plan = BookPlan(str(path), "x", 10, sections=_plan(path).sections)
    monkeypatch.setattr(apart, "reading_helpers", lambda: 2)
    monkeypatch.setattr(finder, "_read_in_helpers", lambda path, todo, n: {p: None for p, _ in todo if p in (4, 6)})
    out, _ = apart._work(str(path), plan)                   # the helpers fail on both, and so does the second try
    assert out.parts_unread == [4, 6]
    failing(monkeypatch, [])                                # ... which here reads them
    assert apart._work(str(path), plan)[0].parts_unread == []


def test_a_reader_that_does_not_work_at_all_is_not_tried_twice_on_every_page(tmp_path, monkeypatch):
    doc = pymupdf.open()
    for _ in range(40):
        doc.new_page()
    doc.save(tmp_path / "w.pdf")
    tries = []

    def read(page, no, rot=0):
        tries.append(no)
        raise OSError("no reader")
    monkeypatch.setattr(finder, "read_page", read)
    out = find_subsections(str(tmp_path / "w.pdf"), BookPlan(str(tmp_path / "w.pdf"), "x", 40, sections=[
        Section(1, 40, SectionKind.CHAPTER, "Sets", "1", Certainty.SURE)]))
    assert out.parts_unread == list(range(1, 41)) and 40 < len(tries) <= 40 + finder.GIVE_UP


def rowtext(b, e):
    return b._book_row(e)["pagesText"]


def test_an_unread_first_page_is_asked_about_and_named(make_backend, tmp_path, monkeypatch):  # noqa: F811
    failing(monkeypatch, [4])
    b = make_backend()
    said = []
    b.message.connect(said.append)
    (e,) = b.add_paths([make_book(tmp_path / "a.pdf")])
    assert wait_until(lambda: ready(b, e) and e.parts_done and not e.parts_running)
    s = e.plan.sections[1]
    assert s.start_page == 4 and s.certainty == Certainty.CHECK and "Page 4 could not be read" in s.why
    assert any("Page 4 of" in m and "could not be read" in m for m in said), said
    assert "1 page not read" in rowtext(b, e)
    # answered once, it is not asked again by the next search
    b.selectSection(1)
    b.markLooksRight()
    assert s.certainty == Certainty.SURE
    n = len(said)
    b._look_for_parts(e)
    assert wait_until(lambda: e.parts_done and not e.parts_running)
    assert e.plan.sections[1].certainty == Certainty.SURE and len(said) == n


def test_the_copies_undo_goes_back_to_ask_too(make_backend, tmp_path, monkeypatch):  # noqa: F811
    from tests.test_search_meanwhile import Held
    failing(monkeypatch, [4])
    held = Held()
    b = make_backend(part_finder=held)
    (e,) = b.add_paths([make_book(tmp_path / "a.pdf")])
    assert wait_until(lambda: held.runs and e.has_plan)
    b.selectSection(2)
    b.renameSection("Coordinate Geometry Basics", "3")
    held.gate.set()
    assert wait_until(lambda: ready(b, e) and e.parts_done and not e.parts_running)
    b.undoEdit()
    assert e.plan.sections[2].title == TITLES[2]
    assert e.plan.sections[1].certainty == Certainty.CHECK and "Page 4" in e.plan.sections[1].why


def parts_book(path):
    doc = pymupdf.open()
    for p in range(1, 9):
        pg = doc.new_page(width=420, height=595)
        head = {1: "CHAPTER 1", 3: "MULTIPLE CHOICE QUESTIONS", 5: "SHORT ANSWER QUESTIONS", 7: "LONG ANSWER QUESTIONS"}.get(p)
        if head:
            pg.insert_text((90, 90), head, fontsize=18)
        for i in range(20):
            pg.insert_text((50, 130 + i * 20), f"Ordinary text, line {i + 1} of page {p}.", fontsize=10)
    doc.save(path)
    return BookPlan(str(path), "x", 8, sections=[Section(1, 8, SectionKind.CHAPTER, "Sets", "1", Certainty.SURE)])


def test_an_unread_page_inside_a_chapter_puts_its_part_in_doubt(tmp_path, monkeypatch):
    plan = parts_book(tmp_path / "p.pdf")
    whole = find_subsections(plan.pdf_path, plan)
    assert [x.start_page for x in whole.sections[0].subsections] == [1, 3, 5, 7]
    failing(monkeypatch, [5])
    out = find_subsections(plan.pdf_path, plan)
    partanswer.doubt_unread(out.sections, out.parts_unread)
    parts = out.sections[0].subsections
    assert [x.start_page for x in parts] == [1, 3, 7] and out.sections[0].certainty == Certainty.SURE
    assert [x.certainty for x in parts] == [Certainty.SURE, Certainty.CHECK, Certainty.SURE]
    assert "Page 5 could not be read" in parts[1].why


def test_a_chapter_with_no_parts_found_is_asked_about(tmp_path, monkeypatch):
    plan = parts_book(tmp_path / "p.pdf")
    failing(monkeypatch, [3, 5, 7])
    out = find_subsections(plan.pdf_path, plan)
    partanswer.doubt_unread(out.sections, out.parts_unread)
    (s,) = out.sections
    assert not s.subsections and s.certainty == Certainty.CHECK and "Pages 3, 5, 7 could not be read" in s.why
    why = s.why
    partanswer.doubt_unread(out.sections, out.parts_unread)
    assert s.why == why


def test_a_turned_page_that_cannot_be_read_again_is_asked_about(make_backend, tmp_path, monkeypatch):  # noqa: F811
    left = failing(monkeypatch, [])
    b = make_backend()
    (e,) = b.add_paths([make_book(tmp_path / "a.pdf")])
    assert wait_until(lambda: ready(b, e) and e.parts_done and not e.parts_running)
    left[6] = 99
    e.plan.fixes.append(PageFix(6, FixKind.ROTATE, 180, "Turned by you", True))
    b._refresh_plan()
    b._check_turned_parts(e)
    assert wait_until(lambda: e.guess_turns.get(6) == 180 and not e.turns_checking)
    assert e.plan.parts_unread == [6]
    s = e.plan.sections[1]
    assert s.certainty == Certainty.CHECK and "Page 6 could not be read" in s.why


# ------------------------------------------------------- 2. a damaged picture is not a blank page
def scan_of(path, damaged: dict[int, str], pages=8):
    rng = np.random.default_rng(3)
    doc = pymupdf.open()
    for p in range(1, pages + 1):
        img = np.full((800, 560), 255, np.uint8)
        if damaged.get(p) != "white":
            for y in range(80, 700, 24):
                img[y:y + 8, 60:480] = rng.integers(0, 255, (8, 420))
        pg = doc.new_page(width=420, height=600)
        pg.insert_image(pg.rect, stream=cv2.imencode(".jp2", img)[1].tobytes())
    doc = pymupdf.open("pdf", io.BytesIO(doc.tobytes()).getvalue())
    for p, how in damaged.items():
        if how == "white":
            continue
        x = doc[p - 1].get_images()[0][0]
        raw, filt = doc.xref_stream_raw(x), doc.xref_get_key(x, "Filter")[1]
        doc.update_stream(x, raw[:len(raw) // 2] if how == "cut" else b"\0" * len(raw), compress=False)
        doc.xref_set_key(x, "Filter", filt)
    doc.save(path)
    return path


@pytest.mark.parametrize("how", ["cut", "zero"])
def test_a_damaged_picture_is_not_left_out_as_blank(tmp_path, how):
    r = inspect_book(scan_of(tmp_path / "s.pdf", {3: how, 6: "white"}), workers=1)
    assert [f.page for f in r.fixes if f.kind == FixKind.DROP_BLANK] == [6]     # the page that IS blank still goes
    assert [n.page for n in r.needs_you] == [3] and "damaged" in r.needs_you[0].why
    assert r.pages[2].error and not r.pages[5].error
