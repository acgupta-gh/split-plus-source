"""What comes after the last chapter is a group of its own with one switch (30 Dec 2026). His book has 7
chapters and the list said 9. Also: every front page can be looked at in the table. Made-up books only."""
from __future__ import annotations

import copy

import pytest

from splitplus import backmatter
from splitplus.library import corrections, learned
from splitplus.models import BookMode, BookPlan, ListedChapter, Section, SectionKind
from splitplus.ui import bookstate
from splitplus.ui.worktablerows import AFTER
from splitplus.ui.workvm import WorkScreen
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: F401
from tests.test_work_same_as_before import the_plan
from tests.test_work_table import desk  # noqa: F401

CH, APP, FRONT = SectionKind.CHAPTER, SectionKind.APPENDIX, SectionKind.FRONT_MATTER


def S(page, title, number="", kind=CH, back=False, n=4):
    return Section(page, page + n - 1, kind, title, number, back=back)


def _plan(*last, mode=BookMode.TEXTBOOK, listed=()):
    secs = [S(1, "Front pages", kind=FRONT), *(S(1 + 4 * i, f"C{i}", str(i)) for i in range(1, 6)), *last]
    return BookPlan("x.pdf", "f" * 64, secs[-1].end_page, sections=secs, mode=mode, listed=list(listed))


def names(plan):
    return [plan.sections[i].title for i in backmatter.group(plan.sections)]


def test_which_rows_are_after_the_chapters():
    assert names(_plan(S(25, "Past papers", back=True), S(29, "Tables", kind=APP))) == ["Past papers", "Tables"]
    assert names(_plan()) == []
    assert names(_plan(S(25, "Past papers"))) == [], "no number alone says nothing"
    assert names(_plan(S(25, "Past papers", back=True), S(29, "Six", "6"))) == [], "a numbered chapter follows"
    assert names(_plan(S(25, "Six", "6", back=True))) == [], "he gave it a number: a chapter"
    only = [S(1, "Front pages", kind=FRONT), S(5, "Tables", kind=APP)]
    assert backmatter.group(only) == [], "a book of nothing but that has no chapters to come after"


def test_chapters_end_here_and_back():
    p = _plan(S(25, "Past papers"), S(29, "Part B"))
    assert [backmatter.can_end(p, i) for i in range(8)] == [False, True, True, True, True, True, True, False]
    assert backmatter.said_end(p.sections) == 0
    backmatter.end_at(p.sections, 5)
    assert names(p) == ["Past papers", "Part B"] and backmatter.said_end(p.sections) == 21
    assert not backmatter.can_end(p, 5) and backmatter.can_end(p, 6) and backmatter.can_end(p, 7)
    backmatter.end_at(p.sections, 6)
    assert names(p) == ["Part B"]
    backmatter.end_at(p.sections, 7)
    assert names(p) == [] and backmatter.said_end(p.sections) == 29
    q = _plan(S(25, "Tables", kind=APP))
    backmatter.end_at(q.sections, 6)
    assert names(q) == [] and q.sections[-1].kind == CH
    assert not any(backmatter.can_end(_plan(S(25, "x"), mode=BookMode.SAMPLE_PAPERS), i) for i in range(7))


LISTED = [ListedChapter(f"C{i}", str(i), page=1 + 4 * i, printed=f"{i}.1") for i in range(1, 6)]


@pytest.mark.parametrize("line, want", [
    (dict(title="Past papers", number="", page=25, printed="E.1"), ["Past papers", "Part B"]),      # lettered pages of its own
    (dict(title="Past papers", number="", page=25, printed="6.1"), []),                             # a chapter whose number was not read
    (dict(title="Past papers", number="6", page=25, printed="E.1"), []),
    (dict(title="Past papers", number="", page=26, printed="E.1"), [])])                            # nothing starts there
def test_a_book_kept_open_by_an_older_split(line, want):
    p = _plan(S(25, "Past papers"), S(29, "Part B"), listed=[*LISTED, ListedChapter(**line)])
    assert backmatter.mark_from_list(p) is bool(want) and names(p) == want
    assert not backmatter.mark_from_list(p) or not want, "once"


def test_a_numbered_chapter_after_it_stops_it():
    p = _plan(S(25, "Past papers"), S(29, "Six", "6"), listed=[*LISTED, ListedChapter("Past papers", "", page=25, printed="E.1")])
    assert not backmatter.mark_from_list(p) and not any(s.back for s in p.sections)


def test_it_is_remembered_for_the_book_and_files_do_not_change_by_it(tmp_path):
    p = _plan(S(25, "Past papers"), S(29, "Part B"))
    key = bookstate.files_key(p)
    said = copy.deepcopy(p)
    backmatter.end_at(said.sections, 7)                       # "all are chapters": said, but nothing is named otherwise
    assert bookstate.files_key(said) == key
    backmatter.end_at(said.sections, 5)
    assert bookstate.files_key(said) != key, "an appendix is named otherwise"
    starts = corrections.starts_of(said.sections)
    corrections.record(p.fingerprint, "Book", p.page_count, corrections.starts_of(p.sections), starts, base=tmp_path,
                       parts=corrections.parts_of(said.sections))
    fresh = copy.deepcopy(p)
    learned.apply_same_book(fresh, corrections.load(p.fingerprint, tmp_path))
    assert names(fresh) == ["Past papers", "Part B"] and backmatter.said_end(fresh.sections) == 21
    assert "chapters_end" not in corrections.parts_of(p.sections), "not said, not recorded"


# ---------------------------------------------------------------- in the table
def his(path):
    """Front pages of 8 pages, chapters, then two rows that are none."""
    p = the_plan(path)
    front, first = p.sections[0], p.sections[1]
    p.sections = [s for s in p.sections if s.start_page > 10]
    p.sections.insert(0, front)
    front.end_page = p.sections[1].start_page - 1             # pages 1-10
    p.sections[-1].kind = CH                                   # "Tables", pages 39-40
    p.suggestions = []
    assert first.title == "Sets"
    return p


def order(d):
    return [(r["kind"], r["name"]) for r in d.rows() if not r["level"]]


def test_one_group_one_switch(desk):  # noqa: F811
    d = desk(plan=his)
    assert d.t.head["title"] == "Chapters 8" and not any(k == "head" for k, _ in order(d))
    d.go("Probability")
    d.t.menu("")
    assert next(x for x in d.t.menu("") if x["id"] == "endhere") == {"id": "endhere", "text": "Chapters end here", "keys": "", "on": True}
    d.t.menuDo("endhere")
    assert order(d)[-3:] == [("head", backmatter.TITLE), ("chapter", "Limits"), ("chapter", "Tables")]
    assert d.t.head["title"] == "Chapters 6" and " of 8 starts" in d.t.head["said"], "their starts are still looked at"
    assert d.marked() == ["Probability"] and d.steps() == 1 and "is the last chapter" in d.said[-1]
    head = d.row(backmatter.TITLE)
    assert (head["saves"], head["state"], head["key"]) == ("all", "Saved", AFTER), "saved at first: nothing goes unnoticed"

    d.t.saveAfter()
    assert not d.sec("Limits").included and not d.sec("Tables").included and d.sec("Probability").included
    assert d.row(backmatter.TITLE)["state"] == "Not saved" and d.steps() == 2 and "not saved" in d.said[-1]
    d.go("Limits")
    d.t.leaveOut()
    assert d.row(backmatter.TITLE)["state"] == "Some saved"
    d.t.saveAfter()
    assert d.sec("Limits").included and d.sec("Tables").included, "some saved: one press saves all"
    for _ in range(4):
        d.t.undo()
    assert d.steps() == 0 and d.t.head["title"] == "Chapters 8" and d.sec("Limits").number == "9" and not d.sec("Limits").back


def test_the_switch_and_the_way_back_are_in_the_menus_too(desk):  # noqa: F811
    d = desk(plan=his)
    assert not any(x["id"] == "aftersave" for x in d.t.menu("book")) and d.t.menu(AFTER) == []
    d.go("Probability")
    d.t.menu("")
    d.t.menuDo("endhere")
    assert [x["text"] for x in d.t.menu(AFTER)] == ["Save nothing after the chapters", "These are chapters too"]
    d.t.menuDo("aftersave")
    assert not d.sec("Limits").included
    assert d.t.menu("book")[0]["text"] == "Save all after the chapters"
    d.t.menuDo("aftersave")
    assert d.sec("Limits").included and d.sec("Tables").included
    d.go("Limits")
    assert next(x for x in d.t.menu("") if x["id"] == "endhere")["text"] == "This is a chapter too"
    d.t.menuDo("endhere")
    assert order(d)[-3:] == [("chapter", "Limits"), ("head", backmatter.TITLE), ("chapter", "Tables")]
    d.t.menu(AFTER)
    d.t.menuDo("allchapters")
    assert not any(k == "head" for k, _ in order(d)) and d.t.head["title"] == "Chapters 8"


def test_a_join_and_a_new_chapter_do_not_lose_where_the_chapters_end(desk):  # noqa: F811
    d = desk(plan=his)
    d.go("Statistics")
    d.t.menu("")
    d.t.menuDo("endhere")
    after = lambda: [d.e.plan.sections[i].title for i in backmatter.group(d.e.plan.sections)]  # noqa: E731
    assert after() == ["Probability", "Limits", "Tables"]
    d.go("Probability")
    d.t.joinNext()
    assert after() == ["Probability", "Tables"] and backmatter.said_end(d.e.plan.sections) == 27
    d.t.undo()
    assert after() == ["Probability", "Limits", "Tables"]
    d.b.selectSection(next(i for i, s in enumerate(d.e.plan.sections) if s.title == "Limits"))
    d.b.splitSectionAt(37)
    assert len(after()) == 4 and backmatter.said_end(d.e.plan.sections) == 27


def test_the_list_beside_the_page_says_it_too(desk):  # noqa: F811
    d = desk(plan=his)
    d.go("Probability")
    d.t.menu("")
    d.t.menuDo("endhere")
    w = WorkScreen(d.b)
    w.shown = True
    try:
        w.refresh()
        rows = [(r["group"], r["title"]) for r in w.rows.rows]
        for group in {g for g, t in rows if t == backmatter.TITLE}:
            mine = [t for g, t in rows if g == group]
            assert mine.index("Probability") < mine.index(backmatter.TITLE) < mine.index("Limits") if "Probability" in mine else True
            assert set(mine[mine.index(backmatter.TITLE) + 1:]) <= {"Limits", "Tables"}
        assert sum(t == backmatter.TITLE for _g, t in rows) == 1
    finally:
        w.shutdown()


def test_nothing_of_it_while_the_book_is_exported(desk):  # noqa: F811
    d = desk(plan=his)
    d.go("Probability")
    d.t.menu("")
    d.t.menuDo("endhere")
    d.b._export_uid = d.e.uid
    n = d.steps()
    try:
        d.t.saveAfter()
        assert d.sec("Limits").included and d.steps() == n
        d.t.menu("")
        d.t.menuDo("endhere")
        assert d.steps() == n
    finally:
        d.b._export_uid = 0


# ---------------------------------------------------------------- the front pages
def test_every_front_page_can_be_looked_at(desk):  # noqa: F811
    d = desk(plan=his)
    d.go("Front pages")
    seen = [d.t.page["page"]]
    assert d.t.page["note"] == "front page 1 of 10"
    for _ in range(9):
        d.t.draftStep(1)
        seen.append(d.t.page["page"])
        assert not d.t.mark["draft"] and not d.t.page["line"]
    assert seen == list(range(1, 11)) and d.t.page["note"] == "front page 10 of 10"
    assert [(x["page"], x["canShow"], x["canPress"]) for x in d.t.page["near"]] == [(9, True, False), (11, True, False), (12, True, False)]
    d.t.showPage(3)                                            # a small page pressed
    assert d.t.page["page"] == 3 and d.t.page["note"] == "front page 3 of 10"
    assert d.steps() == 0 and d.e.plan.sections[0].end_page == 10, "only looked at"
    d.t.escape()
    assert d.t.page["page"] == 1
    d.t.draftStep(-1)
    assert d.t.page["page"] == 1, "there is nothing before page 1"
    d.t.showPage(4)
    d.go("Functions")
    assert d.t.page["page"] == 11
    d.go("Front pages")
    assert d.t.page["page"] == 1, "another row, and back: where it begins"


def test_the_page_shown_is_the_one_turned(desk):  # noqa: F811
    d = desk(plan=his)
    d.go("Front pages")
    d.t.showPage(5)
    d.t.turn(90)
    assert d.b.pageTurns.get("5") == 90 and "1" not in d.b.pageTurns and d.t.page["page"] == 5


def test_a_chapters_pages_move_its_start_as_before_and_the_far_ones_are_shown(desk):  # noqa: F811
    d = desk(plan=his)
    d.go("Algebra")
    d.t.draftStep(1)
    assert d.t.mark["draft"] and d.t.page["page"] == 16
    d.t.showPage(17)                                           # only looked at: the move being tried is given up, and said
    assert not d.t.mark["draft"] and d.t.page["page"] == 17 and d.sec("Algebra").start_page == 15
    d.t.draftPage(16)
    assert d.t.mark["draft"] and d.t.page["page"] == 16


def test_no_answer_about_a_page_that_is_not_on_the_screen(desk):  # noqa: F811
    d = desk(plan=his)
    d.go("Page 12 · turn it?")
    d.t.showPage(13)
    assert d.t.page["page"] == 13 and d.t.mark["main"]["text"] == "Back to page 12" and d.t.mark["no"] == ""
    for answer in (d.t.yes, d.t.no):
        d.t.showPage(13)
        answer()
        assert d.t.page["page"] == 12 and d.steps() == 0 and d.marked() == ["Page 12 · turn it?"], "only back to it"
    d.t.showPage(13)
    d.t.turn(90)                                                # the page seen is the page turned
    assert d.b.pageTurns.get("13") == 90 and "12" not in d.b.pageTurns
    d.t.undo()
    d.go("Page 12 · turn it?")
    d.t.showPage(13)
    d.t.leaveOut()
    assert [f.page for f in d.e.plan.fixes if f.applied and f.kind.value != "rotate"] == [13], d.said
    d.t.undo()
    d.go("Page 12 · turn it?")
    d.t.showPage(13)
    d.t.menu("")                                                # its menu is about the row, so its page is shown again
    assert d.t.page["page"] == 12
    d.t.yes()
    assert d.b.pageTurns.get("12") == 90
    d.go("Algebra")
    d.t.showPage(20)
    d.t.yes()
    assert d.t.page["page"] == 15 and not d.e.chapters_seen or d.sec("Algebra").start_page == 15
