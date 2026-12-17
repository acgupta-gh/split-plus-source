"""His page fixes (2.10): pages put in the right order, replaced by a rescan, inserted.

A made-up 10-page book, two chapters (1-5, 6-10), each page printing "BOOKPAGE n";
rescans print "RESCAN x". The book PDF is never written to.
"""
from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest

from splitplus.export import MANIFEST_NAME, ExportOptions, Preset, export_book
from splitplus.fingerprint import fingerprint, sha256_file
from splitplus.models import BookPlan, Section, SectionKind
from splitplus.pageedits import PageEdits, Source

PAGES = 10


def make_book(path: Path, n: int = PAGES, word: str = "BOOKPAGE") -> Path:
    doc = pymupdf.open()
    for i in range(1, n + 1):
        p = doc.new_page(width=400, height=600)
        p.insert_text((60, 100), f"{word} {i}", fontsize=24)
    doc.save(path)
    doc.close()
    return path


def make_picture(path: Path, word: str) -> Path:
    doc = pymupdf.open()
    p = doc.new_page(width=400, height=600)
    p.insert_text((60, 100), word, fontsize=40)
    pix = p.get_pixmap(dpi=100)
    pix.save(str(path))
    doc.close()
    return path


def plan_of(pdf: Path, edits: PageEdits | None = None) -> BookPlan:
    plan = BookPlan(str(pdf), fingerprint(pdf), PAGES, sections=[
        Section(1, 5, SectionKind.CHAPTER, "One", "1"),
        Section(6, 10, SectionKind.CHAPTER, "Two", "2"),
    ])
    if edits is not None:
        plan.page_edits = edits
    return plan


def words(pdf: Path) -> list[str]:
    with pymupdf.open(pdf) as d:
        return [" ".join(d[i].get_text().split()) for i in range(d.page_count)]


@pytest.fixture
def book(tmp_path):
    return make_book(tmp_path / "Book.pdf")


def export(tmp_path, plan, book, **kw):
    return export_book(plan, book, tmp_path / "o", ExportOptions(preset=Preset.LOSSLESS, **kw))


def ch(tmp_path, n: int, title: str) -> Path:
    return tmp_path / "o" / "Book" / f"Book - Ch-0{n} - {title}.pdf"


def test_no_edits_is_the_book_order(tmp_path, book):
    r = export(tmp_path, plan_of(book), book)
    assert r.ok, r.message
    assert words(ch(tmp_path, 1, "One")) == [f"BOOKPAGE {i}" for i in range(1, 6)]
    assert all(not f.moved_pages and not f.replaced_pages and not f.inserted_pages for f in r.files)


def test_swapped_pages_come_out_in_his_order(tmp_path, book):
    ed = PageEdits()
    ed.add_order((4, 3))          # PDF pages 3-4 were in the wrong order: 4 belongs first
    src = sha256_file(book)
    r = export(tmp_path, plan_of(book, ed), book)
    assert r.ok, r.message
    assert words(ch(tmp_path, 1, "One")) == ["BOOKPAGE 1", "BOOKPAGE 2", "BOOKPAGE 4", "BOOKPAGE 3", "BOOKPAGE 5"]
    assert words(ch(tmp_path, 2, "Two")) == [f"BOOKPAGE {i}" for i in range(6, 11)]
    one = next(f for f in r.files if f.title == "One")
    assert one.moved_pages == [4, 3]
    assert sha256_file(book) == src, "the book PDF is never written to"
    man = json.loads((tmp_path / "o" / "Book" / MANIFEST_NAME).read_text("utf-8"))
    assert any(f.get("moved_pages") == [4, 3] for f in man["files"])


def test_a_run_moved_where_it_belongs(tmp_path, book):
    ed = PageEdits()
    ed.add_order((2, 5, 3, 4))   # page 5 belongs between 2 and 3
    r = export(tmp_path, plan_of(book, ed), book)
    assert r.ok, r.message
    assert words(ch(tmp_path, 1, "One")) == ["BOOKPAGE 1", "BOOKPAGE 2", "BOOKPAGE 5", "BOOKPAGE 3", "BOOKPAGE 4"]


def test_a_move_across_two_chapters_is_refused(tmp_path, book):
    ed = PageEdits()
    ed.add_order((6, 5))          # page 6 now starts chapter Two
    r = export(tmp_path, plan_of(book, ed), book)
    assert not r.ok
    assert "no longer fits" in r.message and "Nothing was written" in r.message
    assert not (tmp_path / "o" / "Book").exists()


def test_a_move_on_a_cut_page_is_refused(tmp_path, book):
    ed = PageEdits()
    ed.add_order((5, 4))
    plan = plan_of(book, ed)
    plan.sections[0].end_y = 0.5           # page 5 is shared by both chapters
    plan.sections[1].start_page, plan.sections[1].start_y = 5, 0.5
    r = export(tmp_path, plan, book)
    assert not r.ok and "no longer fits" in r.message


def test_left_out_chapter_ignores_its_moves(tmp_path, book):
    ed = PageEdits()
    ed.add_order((7, 6))
    plan = plan_of(book, ed)
    plan.sections[1].included = False
    r = export(tmp_path, plan, book)
    assert r.ok, r.message


@pytest.mark.parametrize("kind", ["pdf", "png"])
def test_replaced_page_comes_from_the_rescan(tmp_path, book, kind):
    if kind == "pdf":
        rescan = make_book(tmp_path / "rescan.pdf", n=2, word="RESCAN")
        src = Source(str(rescan), 2)
        want = "RESCAN 2"
    else:
        rescan = make_picture(tmp_path / "rescan.png", "RESCANPIC")
        src = Source(str(rescan), 1)
        want = None                     # a picture has no text: count the pages and look at size
    ed = PageEdits(replaced={3: src})
    r = export(tmp_path, plan_of(book, ed), book)
    assert r.ok, r.message
    got = words(ch(tmp_path, 1, "One"))
    assert len(got) == 5
    assert "BOOKPAGE 3" not in got
    if want:
        assert got[2] == want
    else:
        assert got[2] == ""
    one = next(f for f in r.files if f.title == "One")
    assert [p for p, _ in one.replaced_pages] == [3]


def test_inserted_page_follows_its_page_in_that_chapter(tmp_path, book):
    rescan = make_book(tmp_path / "missing.pdf", n=1, word="MISSING")
    ed = PageEdits(inserted={5: [Source(str(rescan), 1)]})
    r = export(tmp_path, plan_of(book, ed), book)
    assert r.ok, r.message
    assert words(ch(tmp_path, 1, "One"))[-2:] == ["BOOKPAGE 5", "MISSING 1"]
    assert words(ch(tmp_path, 2, "Two"))[0] == "BOOKPAGE 6"
    one = next(f for f in r.files if f.title == "One")
    assert one.page_count == 6 and [p for p, _ in one.inserted_pages] == [5]


def test_turned_rescan_is_turned(tmp_path, book):
    rescan = make_book(tmp_path / "rescan.pdf", n=1, word="RESCAN")
    ed = PageEdits(replaced={2: Source(str(rescan), 1, 90)})
    r = export(tmp_path, plan_of(book, ed), book)
    assert r.ok, r.message
    with pymupdf.open(ch(tmp_path, 1, "One")) as d:
        assert d[1].rotation == 90 or d[1].rect.width > d[1].rect.height


def test_a_rescan_that_is_gone_is_refused_before_writing(tmp_path, book):
    ed = PageEdits(replaced={3: Source(str(tmp_path / "gone.pdf"), 1)})
    r = export(tmp_path, plan_of(book, ed), book)
    assert not r.ok and "not there any more" in r.message
    assert not (tmp_path / "o" / "Book").exists()


def test_a_rescan_page_beyond_its_file_is_refused(tmp_path, book):
    rescan = make_book(tmp_path / "rescan.pdf", n=1, word="RESCAN")
    ed = PageEdits(replaced={3: Source(str(rescan), 4)})
    r = export(tmp_path, plan_of(book, ed), book)
    assert not r.ok and "has 1 page" in r.message


def test_a_replaced_page_with_a_cut_is_refused(tmp_path, book):
    rescan = make_book(tmp_path / "rescan.pdf", n=1, word="RESCAN")
    plan = plan_of(book, PageEdits(replaced={5: Source(str(rescan), 1)}))
    plan.sections[0].end_y = 0.5
    plan.sections[1].start_page, plan.sections[1].start_y = 5, 0.5
    r = export(tmp_path, plan, book)
    assert not r.ok and "cuts it" in r.message


def test_record_round_trip_drops_what_does_not_fit(tmp_path):
    ed = PageEdits(orders=[(4, 3), (11, 2)], replaced={3: Source("a.pdf", 2, 90), 40: Source("b.pdf")},
                   inserted={5: [Source("c.png")]})
    back = PageEdits.from_dict(json.loads(json.dumps(ed.to_dict())), PAGES)
    assert back.orders == [(4, 3)]
    assert back.replaced == {3: Source("a.pdf", 2, 90)}
    assert back.inserted == {5: [Source("c.png")]}
    assert PageEdits.from_dict("junk", PAGES).empty
    assert PageEdits.from_dict({"orders": [["x"]], "replaced": {"3": {"page": 1}}}, PAGES).empty


def test_arrange_and_sequence():
    ed = PageEdits()
    ed.add_order((4, 3))
    ed.add_order((2, 5, 3, 4))   # applied after: works on where the pages are then
    assert ed.sequence(6) == [1, 2, 5, 3, 4, 6]
    assert ed.arrange([1, 3]) == [1, 3], "a move whose pages are not all there is left out"
    ed.add_order((3,))           # one page is not a move
    ed.add_order((3, 3))         # nor a page twice
    assert len(ed.orders) == 2


def test_a_chapters_missing_first_page_opens_that_chapter(tmp_path, book):
    rescan = make_book(tmp_path / "first.pdf", n=1, word="FIRSTPAGE")
    ed = PageEdits(before={6: [Source(str(rescan), 1)]})
    r = export(tmp_path, plan_of(book, ed), book)
    assert r.ok, r.message
    assert words(ch(tmp_path, 2, "Two"))[:2] == ["FIRSTPAGE 1", "BOOKPAGE 6"]
    assert words(ch(tmp_path, 1, "One"))[-1] == "BOOKPAGE 5"
    back = PageEdits.from_dict(json.loads(json.dumps(ed.to_dict())), PAGES)
    assert back.before == ed.before and not back.inserted
