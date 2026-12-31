"""The parts check of the new working screen (30 Dec 2026, his "check parts per chapter, as the chapters are checked"):
which chapters it shows, that one Enter passes one chapter, that every correction is made from it and comes back to it,
and that nothing of the book is changed by looking.

The made-up book: front pages 1-2, five chapters of seven pages (Sets 3, Sums 10, Sides 17, Signs 24, Shares 31), each
with MCQs, Short Answer and Exercises. Sides has no Exercises."""
import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402

from splitplus.models import BookMode, Certainty, Section, SectionKind, SubKind  # noqa: E402
from splitplus.ui import workparts  # noqa: E402
from tests.test_redo import _settled  # noqa: E402
from tests.test_still_works_files import book_state  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: E402,F401
from tests.test_work_same_as_before import New, _part, desk  # noqa: E402,F401
from tests.test_work_vm import answer_all, no_checks, plain  # noqa: E402

NAMES = ["Sets", "Sums", "Sides", "Signs", "Shares"]


def chapters(**changed):
    out = [Section(1, 2, SectionKind.FRONT_MATTER, "Front pages")]
    for i, name in enumerate(NAMES):
        a = 3 + 7 * i
        s = Section(a, a + 6 if i < 4 else 40, title=name, number=str(i + 1), source="contents")
        s.subsections = [_part(a + 2, 0.0, SubKind.OBJECTIVE, "MCQs"), _part(a + 4, 0.0, SubKind.EXERCISES, "Short Answer"),
                         _part(a + 5, 0.0, SubKind.EXERCISES, "Exercises")]
        if name == "Sides":
            del s.subsections[2]
        changed.get(name, lambda s: None)(s)
        out.append(s)
    return out


def start(desk, **changed):  # noqa: F811
    d = desk(New, "a", plain(*chapters(**changed)), no_checks)
    _settled(d.b, d.e)
    return d


@pytest.fixture
def d(desk):  # noqa: F811
    """The starts are passed: the parts of the first chapter are in front."""
    d = start(desk)
    answer_all(d)
    while d.w.front["kind"] == "look":
        d.w.yes()
    assert d.w.front["kind"] == "parts"
    return d


def shown(w):
    x = w.partsLook
    return x["title"], [c["title"] for c in x["cards"]]


# ---- which chapters, in which order ------------------------------------------------------------------------------

def test_after_the_starts_each_chapter_once_and_then_everything_is_checked(d):
    w, before, seen = d.w, book_state(d.b, d.e), []
    while w.front["kind"] == "parts":
        seen.append(shown(w)[0])
        w.yes()
        assert len(seen) < 9
    assert seen == NAMES and w.front["kind"] == "end"
    assert book_state(d.b, d.e) == before and d.undo_steps() == 0       # looking changes nothing
    assert "parts" in [x["id"] for x in w.front["extra"]]
    w.extra("parts")
    assert w.front["kind"] == "parts" and shown(w)[0] == "Sets"


def test_the_parts_of_a_chapter_with_their_pages(d):
    x = d.w.partsLook
    assert (x["title"], x["num"], x["count"], x["focus"]) == ("Sets", "1", "4 parts, pages 3 to 9", 0)
    assert [(c["title"], c["page"], c["st"]) for c in x["cards"]] == [
        ("Part 1", 3, "new"), ("MCQs", 5, "new"), ("Short Answer", 7, "new"), ("Exercises", 8, "new")]
    assert x["yes"] == "These parts look right, next chapter" and x["said"].startswith("0 of 5 chapters")


def test_the_left_list_names_them_once_no_start_is_left(desk):  # noqa: F811
    d = start(desk)
    heads = lambda: [(r["title"], r["count"]) for r in d.w.rows.rows if r["head"]]  # noqa: E731
    parts = lambda: [r for r in d.w.rows.rows if r["group"] == "parts" and not r["head"]]  # noqa: E731
    assert ("Parts to look at", 5) in heads() and parts() == []
    while d.w.front["kind"] == "look":
        d.w.yes()
    assert [(r["title"], r["tail"], r["on"]) for r in parts()][:2] == [("Sets", "4 parts", True), ("Sums", "4 parts", False)]
    d.w.open(parts()[2]["key"])
    assert shown(d.w)[0] == "Sides"
    for _ in NAMES:
        d.w.yes()
    assert not parts() and "Parts to look at" not in [t for t, _n in heads()]


def test_not_when_only_chapters_are_saved_nor_for_papers_nor_while_parts_are_looked_for(desk):  # noqa: F811
    d = start(desk)
    d.b.setSubsectionFiles(False)
    while d.w.front["kind"] == "look":
        d.w.yes()
    assert d.w.front["kind"] == "end" and "parts" not in [x["id"] for x in d.w.front["extra"]]
    d.b.setSubsectionFiles(True)
    d.w.refresh()
    assert d.w.front["kind"] == "parts"
    d.e.parts_done = False
    assert workparts.left(d.w) == []
    d.e.parts_done = True
    d.e.plan.mode = BookMode.SAMPLE_PAPERS
    assert workparts.left(d.w) == []


def test_a_part_in_doubt_is_asked_first(desk):  # noqa: F811
    def doubt(s):
        s.subsections[1] = _part(s.start_page + 4, 0.0, SubKind.EXERCISES, "Short Answer", sure=False)
    d = start(desk, Sums=doubt)
    while d.w.front["kind"] == "look":                               # (the starts first since 31 Dec 2026)
        d.w.yes()
    assert d.w.front["kind"] == "part"
    d.w.yes()
    assert d.w.front["kind"] == "parts"


def test_a_chapter_kept_whole_or_left_out_is_not_shown(desk):  # noqa: F811
    d = start(desk, Sets=lambda s: setattr(s, "keep_whole", True), Sums=lambda s: setattr(s, "included", False))
    assert [s.title for s in workparts.left(d.w)] == ["Sides", "Signs", "Shares"]


# ---- unlike the other chapters ------------------------------------------------------------------------------------------

def test_a_kind_the_others_have_is_named(d):
    d.w.yes()
    assert d.w.partsLook["notes"] == []
    d.w.yes()
    (note,) = d.w.partsLook["notes"]
    assert shown(d.w)[0] == "Sides" and "“Exercises”" in note and "MCQs" not in note


def test_a_chapter_without_parts_is_shown_when_most_have_them(desk):  # noqa: F811
    d = start(desk, Sums=lambda s: s.subsections.clear())
    assert "Sums" in [s.title for s in workparts.left(d.w)]
    while d.w.front["kind"] == "look":
        d.w.yes()
    d.w.yes()
    x = d.w.partsLook
    assert x["title"] == "Sums" and x["cards"] == [] and "No parts were found" in x["notes"][0] and x["yes"].startswith("Right")
    d.w.no(), d.w.leaveOut(), d.w.cardStep(1), d.w.nameKey(1), d.w.endStep(1)       # nothing is marked: nothing happens
    assert d.undo_steps() == 0
    d.w.yes()
    assert "Sums" not in [s.title for s in workparts.left(d.w)]


def test_a_part_far_longer_than_elsewhere_is_marked(desk):  # noqa: F811
    d = start(desk)
    s = d.sec("Shares")
    s.subsections = s.subsections[:1]                         # MCQs from page 33 to 40: 8 pages, 2 elsewhere
    d.e.plan.page_count, s.end_page = 48, 48
    missing, long = workparts.unlike(d.w, s)
    assert set(missing) == {"Short Answer", "Exercises"} and list(long) == ["MCQs"] and "about 2" in long["MCQs"]
    s.back = True
    assert workparts.unlike(d.w, s) == ([], {})


# ---- corrections, made here ------------------------------------------------------------------------------------------------

def parts_of(d, name="Sets"):
    return [(x.short or x.title, x.start_page) for x in d.sec(name).subsections]


def check(d, what, after, name="Sets"):
    """One correction from this screen: he stays on it, it is one Undo step, and Undo puts the book back."""
    before, n = book_state(d.b, d.e), d.undo_steps()
    what()
    _settled(d.b, d.e)
    assert d.w.front["kind"] == "parts" and shown(d.w)[0] == name and d.undo_steps() == n + 1
    assert parts_of(d, name) == after
    changed = book_state(d.b, d.e)
    d.w.undo()
    _settled(d.b, d.e)
    assert book_state(d.b, d.e) == before and d.w.front["kind"] == "parts" and shown(d.w)[0] == name
    d.w.redo()
    _settled(d.b, d.e)
    assert book_state(d.b, d.e) == changed and d.w.front["kind"] == "parts"


def test_delete_a_number_and_a_page_on_the_marked_part(d):
    w = d.w
    w.cardStep(1)
    assert w.partsLook["focus"] == 1
    check(d, lambda: w.nameKey(1), [(d.b.settings.names()[0], 5), ("Short Answer", 7), ("Exercises", 8)])
    w.cardFocus(2)
    check(d, w.no, [(d.b.settings.names()[0], 5), ("Exercises", 8)])
    w.cardFocus(2)
    check(d, lambda: w.cardNudge(2, 1), [(d.b.settings.names()[0], 5), ("Exercises", 9)])


def test_typing_a_name_and_leaving_one_out(d):
    w = d.w
    check(d, lambda: w.cardRename(3, "Problems"), [("MCQs", 5), ("Short Answer", 7), ("Problems", 8)])
    w.cardFocus(1)
    before = d.undo_steps()
    w.leaveOut()
    assert w.partsLook["cards"][1]["st"] == "out" and w.front["kind"] == "parts" and d.undo_steps() == before + 1


def test_the_first_part_cannot_be_joined_or_moved(d):
    w, before = d.w, book_state(d.b, d.e)
    w.cardFocus(0)
    w.no()
    w.cardNudge(0, 1)
    assert book_state(d.b, d.e) == before and w.front["kind"] == "parts" and "first part" in d.b.said[-1]


@pytest.mark.parametrize("leave", ["yes", "escape", "no"])
def test_a_part_opened_from_here_comes_back_here(d, leave):
    w = d.w
    w.cardOpen(2)
    assert w.front["kind"] == "part" and w.front["page"] == 7
    getattr(w, leave)()
    _settled(d.b, d.e)
    assert w.front["kind"] == "parts" and shown(w)[0] == "Sets"
    assert len(w.partsLook["cards"]) == (3 if leave == "no" else 4)


def test_a_part_moved_on_its_own_page_comes_back_here(d):
    w = d.w
    w.cardOpen(2)
    w.step(1)                                                      # page 8 is Exercises: refused; back to page 6
    w.goPage(6)
    assert w.front["draft"]
    w.yes()
    _settled(d.b, d.e)
    assert w.front["kind"] == "parts" and parts_of(d)[1] == ("Short Answer", 6)


def test_a_new_part_is_marked_from_here_and_comes_back_here(d):
    w = d.w
    w.cardFocus(1)
    w.newPart()
    assert w.front["kind"] == "new" and w.front["page"] == 6
    w.nameKey(4)
    _settled(d.b, d.e)
    assert w.front["kind"] == "parts" and w.partsLook["cards"][w.partsLook["focus"]]["page"] == 6
    w.newPart()
    w.escape()
    assert w.front["kind"] == "parts"


def test_his_own_parts_only_and_the_button_that_cuts_the_others(desk):  # noqa: F811
    def his(s):
        s.subsections[0].by_hand = True
        s.hand_only = True
    d = start(desk, Sets=his)
    while d.w.front["kind"] == "look":
        d.w.yes()
    x = d.w.partsLook
    assert "Short Answer, Exercises" in x["notes"][-1] and x["cutText"] == "Cut these 2 too"
    assert [c["tail"] for c in x["cards"]] == ["", "", "bookmark only", "bookmark only"]
    before = book_state(d.b, d.e)
    d.w.cutFound()
    _settled(d.b, d.e)
    x = d.w.partsLook
    assert not d.sec("Sets").hand_only and x["cutText"] == "" and all(c["tail"] == "" for c in x["cards"]) and d.undo_steps() == 1
    d.w.undo()
    _settled(d.b, d.e)
    assert d.sec("Sets").hand_only and book_state(d.b, d.e) == before


def test_the_right_click_menu_of_a_part_acts_on_that_part_and_stays_here(d):
    w = d.w
    key = w.partsLook["cards"][2]["key"]
    ids = [x["id"] for x in w.menu(key, 0, 0.0)]
    assert {"open", "rename", "before", "out", "undo"} <= set(ids)
    w.menuDo("before")
    _settled(d.b, d.e)
    assert w.front["kind"] == "parts" and parts_of(d) == [("MCQs", 5), ("Exercises", 8)]
    w.menu(w.partsLook["cards"][1]["key"], 0, 0.0)
    w.menuDo("open")
    assert w.front["kind"] == "part" and w.front["page"] == 5


# ---- back, skip, closing ---------------------------------------------------------------------------------------------------------

def test_back_goes_to_the_chapter_before(d):
    d.w.yes()
    assert shown(d.w)[0] == "Sums" and d.w.partsLook["canBack"]
    d.w.lookBack()
    assert shown(d.w)[0] == "Sets"
    d.w.yes()
    assert shown(d.w)[0] == "Sums"                                # (Sets has its tick still)


def test_skipped_for_this_book_and_brought_back(d):
    before = book_state(d.b, d.e)
    d.w.skipParts()
    assert d.w.front["kind"] == "end" and book_state(d.b, d.e) == before
    assert not [r for r in d.w.rows.rows if r["group"] == "parts"]
    d.w.extra("parts")
    assert d.w.front["kind"] == "parts" and shown(d.w)[0] == "Sets"


def test_a_chapter_changed_elsewhere_while_it_is_in_front(d):
    """Kept whole or left out: there is nothing to check in it, so the next one comes."""
    d.b.selectSection(d.si("Sets"))
    d.b.toggleWhole()
    d.w.refresh()
    assert d.w.front["kind"] == "parts" and shown(d.w)[0] == "Sums"


def test_the_ticks_are_kept_with_the_open_book(d):
    from splitplus.ui.keepopen import KEPT
    d.w.yes()
    assert "parts_seen" in KEPT and {"3:0.0", "5:0.0"} <= {p.split(":")[0] + ":0.0" for p in d.e.parts_seen}
    assert copy.deepcopy(d.e.parts_seen) == d.e.parts_seen
    assert Certainty.SURE == d.sec("Sets").certainty
