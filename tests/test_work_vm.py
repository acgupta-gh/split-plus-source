"""app.work, the new working screen without its picture (28 Dec 2026): the order of the questions and what comes
after each answer, the move tried and kept or dropped, one Undo step each, and that nothing he typed or moved is
lost or lands on another chapter.

The made-up book of test_work_same_as_before: front pages 1-2, nine chapters of four pages (Sets 3, Relations 7,
Functions 11?, Algebra 15, Geometry 19?, Vectors 23, Statistics 27, Probability 31?, Limits 35), Tables 39.
? = Split+ is in doubt."""
import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402

from splitplus.models import (BookMode, BookPlan, Certainty, FixKind, PageFix, Section, SectionKind,  # noqa: E402
                              SubKind)
from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.quality.book import NeedsYou, QualityReport  # noqa: E402
from splitplus.ui import chapterticks  # noqa: E402
from tests.test_redo import _settled  # noqa: E402
from tests.test_still_works_files import book_state, gap  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: E402,F401
from tests.test_work_same_as_before import PAGES, New, _part, desk  # noqa: E402,F401

SURE, CHECK = Certainty.SURE, Certainty.CHECK
# by place since 31 Dec 2026 (his yes to the simple version); until then all of them mixed, page by page
FIRST = [("sec", 11), ("sec", 19), ("missing", 29), ("sec", 31), ("missing", 37), ("problem", 0),
         ("part", 8), ("part", 9), ("page", 12), ("page", 16), ("page", 21), ("page", 32)]


@pytest.fixture
def d(desk):  # noqa: F811
    return desk(New, "a")


def at(w):
    f = w.front
    return f["kind"], f["page"]


def no_checks(path, progress=None, cancel=None):
    return QualityReport(str(path), PAGES)


def plain(*secs, mode=BookMode.TEXTBOOK):
    """A book with these chapters and nothing asked but what they are in doubt about."""
    return lambda path: BookPlan(str(path), fingerprint(path), PAGES, mode, copy.deepcopy(list(secs)))


def book(title, a, b, *parts, **kw):
    s = Section(a, b, title=title, source="contents", **kw)
    s.subsections = list(parts)
    return s


THREE = (book("One", 1, 10, number="1"), book("Two", 11, 20, number="2"), book("Three", 21, 40, number="3"))


def answer_all(d):
    for _ in range(40):
        f = d.w.front
        if f["kind"] == "look" or f["kind"] == "end":
            return
        (d.w.yes if f["yes"] else d.w.no)()
        _settled(d.b, d.e)
    raise AssertionError(d.w.front)


# ------------------------------------------------------------------- the queue

def test_the_questions_come_by_place_in_the_books_order_and_the_chapter_with_no_page_last_of_its_place(d):
    w, seen = d.w, []
    for _ in FIRST:
        f = w.front
        seen.append((f["kind"], f["page"] if f["kind"] != "problem" else 0))
        # (31 Dec 2026: the number is of the place he is in, as in the bar; before, of the whole book)
        n = w.places[f["place"]] - (w.lookCount if f["place"] == "chapters" else len(w_parts(d)) if f["place"] == "parts" else 0)
        assert f["sign"] and f["left"] == f"{n} questions left" and n in (2, 4, 6)
        w.nextQuestion()
    assert seen == FIRST and at(w) == ("sec", 11)                    # (and round again)
    assert w.needCount == len(d.b._needs.rows) == len(FIRST)
    assert (w.lookCount, w.seenCount, w.allCount) == (7, 0, 10)


def test_after_an_answer_the_next_question_after_that_place_and_round_again(d):
    w = d.w
    d.chapter("Geometry")
    w.yes()
    assert at(w) == ("missing", 29)                                  # not the first one, page 11
    d.open("Series")
    w.no()                                                           # the last about the chapters: round again
    assert at(w) == ("sec", 11)


def test_he_stays_in_the_place_he_is_in_until_nothing_is_left_there(d):
    """He went to the pages by himself while chapters are still asked about: an answer leads to the next page."""
    w = d.w
    assert {k: v for k, v in w.places.items() if not k.endswith("Text")} == {"chapters": 6 + w.lookCount, "parts": 2 + len(w_parts(d)), "pages": 4}
    d.open("Page 16")
    w.no()
    assert at(w) == ("page", 21) and w.places["pages"] == 3
    d.open("Page 32")
    w.no()
    assert at(w) == ("page", 12)                                     # round again among the pages
    for _ in range(2):
        d.w.yes() if d.w.front["yes"] else d.w.no()
        _settled(d.b, d.e)
    assert w.places["pages"] == 0 and at(w) == ("sec", 11)           # none left: the first place that has something


def w_parts(d):
    from splitplus.ui import workparts
    return workparts.left(d.w)


def test_a_no_goes_on_from_the_place_that_was_asked_about(d):
    d.chapter("Probability")
    d.w.no()                                                         # joined to Statistics, which begins at 27
    assert [s.title for s in d.e.plan.sections][-3:] == ["Statistics", "Limits", "Tables"]
    assert at(d.w) == ("missing", 37)


def test_every_question_answered_then_three_at_a_time_then_the_end(d):
    w = d.w
    answer_all(d)
    assert w.needCount == 6 and w.front["kind"] == "look" and len(w.look["cards"]) == 3    # (the parts and pages come after)
    assert w.look["yes"] == "All three look right, next"
    first = [c["page"] for c in w.look["cards"]]
    steps = d.undo_steps()
    w.yes()
    assert d.undo_steps() == steps                                   # looking is no change to the book
    assert [c["page"] for c in w.look["cards"]] > first and w.look["canBack"]
    seen = w.seenCount
    w.lookBack()
    assert [c["page"] for c in w.look["cards"]] == first and w.seenCount == seen
    w.yes()                                                          # on to the first not seen
    order = []
    while w.front["kind"] != "end":                                  # the starts, the parts asked about, each chapter's parts, the pages
        order += [w.front["kind"]] if order[-1:] != [w.front["kind"]] else []
        (w.yes if w.front["yes"] or w.front["kind"] in ("look", "parts") else w.no)()
        _settled(d.b, d.e)
    assert order == ["look", "part", "parts", "page"]
    f = w.front
    assert f["kind"] == "end" and w.needCount == w.lookCount == 0 and w.seenCount == w.allCount
    assert f["why"] == f"No questions are open. All {w.allCount} starts looked at."
    assert f["yesKey"] == "Ctrl+E" and [x["id"] for x in f["extra"]] == ["exportChapters", "parts"]


def test_yes_at_the_end_is_the_blue_button_and_the_other_one_is_beside_it(d, monkeypatch):
    asked = []
    monkeypatch.setattr(d.b.exportVm, "open", asked.append)          # (the export check, with that card)
    for s in d.e.plan.sections:
        s.certainty, s.why = SURE, ""
        chapterticks.tick(d.e, s)
    d.e.plan.suggestions, d.e.page_doubts = [], []
    for s in d.e.plan.sections:
        for x in s.subsections:
            x.certainty = SURE
    d.b._refresh_plan()
    d.w.openLook()
    while d.w.front["kind"] == "parts":
        d.w.yes()
    assert d.w.front["kind"] == "end"
    d.w.yes()
    d.w.extra(d.w.front["extra"][0]["id"])
    assert asked == ["parts", "chapters"]                                    # with parts (that setting is on), then without


def test_f8_and_the_ends_of_the_walk_say_so(desk):  # noqa: F811
    d = desk(New, "a", plain(*THREE), no_checks)
    d.w.nextQuestion()
    assert d.b.said[-1] == "No questions are open."
    d.chapter("One")
    d.w.walk(-1)
    assert d.b.said[-1] == "That was the first one." and at(d.w) == ("sec", 1)
    d.chapter("Three")
    d.w.walk(1)
    assert d.b.said[-1] == "That was the last one."
    d.w.undo()
    assert d.b.said[-1] == "Nothing to undo"
    d.w.redo()
    assert d.b.said[-1] == "Nothing to redo"


# ------------------------------------------------------------------- yes and no

@pytest.mark.parametrize("name, yes, look", [
    ("Functions", True, lambda e: (e.plan.sections[3].certainty, e.plan.sections[3].start_page)),
    ("Functions", False, lambda e: (e.plan.sections[2].title, e.plan.sections[2].end_page)),
    ("Averages", True, lambda e: [s.title for s in e.plan.sections if s.start_page == 29]),
    ("Averages", False, lambda e: [g.title for g in e.plan.suggestions]),
    ("Page 12", True, lambda e: [f.rotate_degrees for f in e.plan.fixes if f.page == 12 and f.applied]),
    ("Page 12", False, lambda e: [f.rotate_degrees for f in e.plan.fixes if f.page == 12 and f.applied]),
])
def test_yes_and_no_do_what_they_say(d, name, yes, look):
    want = {("Functions", True): (SURE, 11), ("Functions", False): ("Relations", 14), ("Averages", True): ["Averages"],
            ("Averages", False): ["Slopes", "Series"], ("Page 12", True): [90], ("Page 12", False): []}[(name, yes)]
    n, steps = d.w.needCount, d.undo_steps()
    before = book_state(d.b, d.e)
    d.open(name)
    (d.w.yes if yes else d.w.no)()
    _settled(d.b, d.e)
    assert look(d.e) == want and d.w.needCount == n - 1 and d.undo_steps() == steps + 1
    d.w.undo()
    _settled(d.b, d.e)
    assert book_state(d.b, d.e) == before


def test_a_part_question_yes_and_no(d):
    w = d.w
    d.answer("part", 8, True)
    assert d.sec("Relations").subsections[0].certainty == SURE and at(w) == ("part", 9)
    w.no()
    assert len(d.sec("Relations").subsections) == 1 and w.front["kind"] == "parts"
    w.undo()
    assert len(d.sec("Relations").subsections) == 2 and at(w) == ("part", 9)
    assert w.front["heading"] == "Does the part “Answers” start here?"


def test_a_sideways_page_which_way_is_not_clear(d):
    w = d.w
    d.open("Page 21")
    assert not w.front["yes"] and [x["id"] for x in w.front["extra"]] == ["left", "right", "over"]
    n = w.needCount
    w.yes()                                                          # Enter: there is no yes here, and it says so
    assert w.needCount == n and "left or right" in d.b.said[-1]
    w.extra("left")
    assert [f.rotate_degrees % 360 for f in d.e.plan.fixes if f.page == 21] == [270] and w.needCount == n - 1
    assert at(w) == ("page", 32)


def test_a_chapter_that_starts_on_another_page_split_plus_names(d):
    d.chapter("Geometry")
    assert [(x["id"], x["text"]) for x in d.w.front["extra"]] == [("other", "It starts on page 18")]
    d.w.extra("other")
    assert d.sec("Geometry").start_page == 18 and d.sec("Algebra").end_page == 17


# ------------------------------------------------------------------- a move tried, kept, dropped

def test_a_move_kept_is_one_undo_step_with_the_yes_and_the_tick(d):
    w, e = d.w, d.e
    before, steps = book_state(d.b, e), d.undo_steps()
    d.chapter("Geometry")
    w.step(-1)
    w.step(-1)
    f = w.front
    assert f["draft"] and f["page"] == 17 and f["heading"] == "Start “Geometry” on page 17?" and f["why"] == "Split+ had page 19."
    assert book_state(d.b, e) == before                              # nothing is changed yet
    w.yes()
    s = d.sec("Geometry")
    assert (s.start_page, s.certainty, s.why) == (17, SURE, "") and chapterticks.looked(e, s)
    assert d.sec("Algebra").end_page == 16 and d.undo_steps() == steps + 1
    assert at(w) == ("missing", 29)
    w.undo()
    _settled(d.b, e)
    assert book_state(d.b, e) == before and at(w) == ("sec", 19) and not w.front["draft"]
    w.redo()
    s = d.sec("Geometry")
    assert (s.start_page, s.certainty) == (17, SURE) and chapterticks.looked(e, s) and at(w) == ("sec", 17)


def test_esc_and_ctrl_z_drop_the_move_and_nothing_else(d):
    w = d.w
    d.chapter("Sets")
    w.rename("Sets and more")
    before, steps = book_state(d.b, d.e), d.undo_steps()
    for drop in (w.escape, w.undo):
        w.goPage(4)
        assert w.front["draft"]
        said = len(d.b.said)
        drop()
        assert at(w) == ("sec", 3) and not w.front["draft"]
        assert book_state(d.b, d.e) == before and d.undo_steps() == steps and len(d.b.said) == said


def test_back_on_the_old_place_there_is_no_move(d):
    d.chapter("Geometry")
    d.w.step(-1)
    d.w.step(1)
    assert not d.w.front["draft"] and d.w.front["heading"] == "Does “Geometry” start here?"


def test_going_elsewhere_drops_the_move_and_says_so(d):
    w = d.w
    for go in (lambda: d.open("Limits"), w.nextQuestion, lambda: w.walk(1), w.openNeed, w.openLook, w.newChapter):
        d.chapter("Geometry")
        w.step(-1)
        go()
        assert d.b.said[-1] == "The start of “Geometry” was not moved. Press Enter to keep a move."
        assert d.sec("Geometry").start_page == 19 and not w.front["draft"]
        w.escape()


def test_del_on_a_move_joins_and_forgets_the_move(d):
    d.chapter("Geometry")
    d.w.step(-1)
    d.w.no()
    assert "Geometry" not in [s.title for s in d.e.plan.sections] and d.sec("Algebra").end_page == 22


def test_a_page_that_cannot_be_the_start_is_refused_at_once_and_he_stays(d):
    w = d.w
    d.chapter("Geometry")
    for typed, word in (("23", "ends on page 22"), ("15", "Page 15 is where “Algebra” starts"), ("999", "from 1 to 40"),
                        ("x", "from 1 to 40"), ("", "from 1 to 40")):
        w.typePage(typed)
        assert word in d.b.said[-1] and at(w) == ("sec", 19) and not w.front["draft"]
    n = len(d.b.said)
    w.typePage("18")
    assert w.front["draft"] and len(d.b.said) == n


def test_a_chapter_begins_where_the_page_is_pressed(d):         # (until 31 Dec 2026: always at the page's top)
    d.chapter("Geometry")
    d.w.goPlace(18, 0.7)
    assert d.w.front["page"] == 18 and abs(d.w.front["y"] - 0.7) < 0.05 and d.w.front["draft"]
    d.w.goPage(18)
    assert (d.w.front["page"], d.w.front["y"]) == (18, 0.0)      # a small page pressed: its top


# ------------------------------------------------------------------- three at a time

def test_a_chapter_opened_from_the_three_goes_back_to_them(desk):  # noqa: F811
    d = desk(New, "a", plain(*THREE, ), no_checks)
    w = d.w
    assert [c["title"] for c in w.look["cards"]] == ["One", "Two", "Three"] and w.look["yes"] == "All three look right"
    w.cardOpen(1)
    assert at(w) == ("sec", 11) and w.front["heading"] == "Two"
    w.escape()
    assert w.front["kind"] == "look" and w.look["focus"] == 1 and w.seenCount == 0
    w.cardOpen(1)
    w.yes()
    assert w.front["kind"] == "look" and w.seenCount == 1 and w.look["focus"] == 0
    w.cardOpen(2)
    w.no()                                                           # joined: the others are still there
    assert [c["title"] for c in w.look["cards"]] == ["One", "Two"] and w.look["yes"] == "Both look right"
    w.cardOpen(1)
    w.walk(-1)                                                       # he walked on: no way back any more
    w.escape()
    assert at(w) == ("sec", 1)


def test_a_card_is_changed_in_place(desk):  # noqa: F811
    d = desk(New, "a", plain(*THREE), no_checks)
    w = d.w
    w.cardRename(0, "The first")
    w.cardNumber(1, "7")
    w.cardPage(2, "23")
    w.cardNudge(2, -1)
    assert [s.title for s in d.e.plan.sections] == ["The first", "Two", "Three"] and d.sec("Two").number == "7"
    assert d.sec("Three").start_page == 22 and d.sec("Two").end_page == 21 and d.undo_steps() == 4
    assert w.front["kind"] == "look" and w.look["focus"] == 2 and [c["page"] for c in w.look["cards"]] == [1, 11, 22]
    w.cardPage(2, "11")
    assert "is where “Two” starts" in d.b.said[-1] and d.sec("Three").start_page == 22
    for _ in range(4):
        w.undo()
    assert [(s.title, s.start_page, s.number) for s in d.e.plan.sections] == [("One", 1, "1"), ("Two", 11, "2"), ("Three", 21, "3")]
    assert w.front["kind"] == "look"


def test_back_at_the_first_three_says_so(desk):  # noqa: F811
    d = desk(New, "a", plain(*THREE), no_checks)
    d.w.lookBack()
    assert d.b.said[-1] == "These are the first ones." and d.w.front["kind"] == "look"


# ------------------------------------------------------------------- parts

def test_parts_one_after_the_other_then_the_chapters_own_start(d):
    w = d.w
    d.chapter("Vectors")
    w.open(w.front["parts"][0]["key"])
    seen = []
    while w.front["kind"] == "part":
        seen.append(w.front["boxes"]["name"])
        assert w.front["yes"] == "Looks right, next part"
        w.yes()
    assert seen[-3:] == ["MCQs", "Exercises", "Answers"] and at(w) == ("sec", 23)
    assert d.undo_steps() == 0


def test_the_line_goes_from_gap_to_gap_and_is_one_undo_step(d):
    w = d.w
    d.part("Sets", "Exercises")
    w.lineStep(1)
    w.lineStep(1)
    assert w.front["draft"] and w.front["heading"] == "Begin “Exercises” on page 5?" and w.front["y"] > gap(5)
    assert d.sec("Sets").subsections[1].start_y == gap(5)
    w.yes()
    x = d.sec("Sets").subsections[1]
    assert x.by_hand and x.start_y > gap(5) and d.undo_steps() == 1
    w.undo()
    x = d.sec("Sets").subsections[1]
    assert not x.by_hand and x.start_y == gap(5) and (w.front["kind"], w.front["boxes"]["name"]) == ("part", "Exercises")


def test_a_press_in_the_print_goes_to_the_white_gap(d):
    d.part("Sets", "Exercises")
    d.w.goPlace(5, gap(7) + 0.012)
    assert d.w.front["draft"] and abs(d.w.front["y"] - gap(7)) < 0.03
    d.w.goPlace(8, 0.5)
    assert "its parts begin on those" in d.b.said[-1] and d.w.front["page"] == 5


def test_not_a_part_name_keys_and_leave_out(d):
    w = d.w
    d.part("Vectors", "Exercises")
    w.nameKey(4)
    name = d.b.settings.names()[3]
    assert w.front["boxes"]["name"] == name and [n["on"] for n in w.front["names"]].index(True) == 3
    w.leaveOut()
    assert w.front["boxes"]["out"] and d.sec("Vectors").subsections[1].left_out
    w.leaveOut()
    assert not d.sec("Vectors").subsections[1].left_out and w.front["kind"] == "part"
    w.no()                                                           # opened by hand: the part before is in front
    assert len(d.sec("Vectors").subsections) == 2 and w.front["boxes"]["name"] == "MCQs"
    w.undo()
    assert w.front["boxes"]["name"] == name


def test_the_first_part_begins_where_the_chapter_does(d):
    w = d.w
    d.chapter("Vectors")
    w.open(w.front["parts"][0]["key"])
    before = book_state(d.b, d.e)
    assert not w.front["no"] and not w.front["lineMoves"]
    for move in (lambda: w.lineStep(1), lambda: w.goPlace(24, 0.5), lambda: w.step(1), w.no):
        move()
        assert not w.front["draft"] and w.front["kind"] == "part"
    assert book_state(d.b, d.e) == before


def test_a_new_part_by_a_name_key_is_one_step(d):
    w = d.w
    d.chapter("Limits")
    w.newPart()
    assert w.front["kind"] == "new" and w.front["page"] == 36 and len(w.front["names"]) == 9
    w.yes()
    assert d.b.said[-1] == "Name it with 1 to 9." and d.undo_steps() == 0
    w.goPlace(37, gap(3))
    w.nameKey(2)
    (x,) = d.sec("Limits").subsections
    assert (x.start_page, x.kind, x.by_hand) == (37, SubKind.OBJECTIVE, True) and d.undo_steps() == 1
    assert w.front["kind"] == "part" and w.front["boxes"]["name"] == "MCQs"
    w.undo()
    assert not d.sec("Limits").subsections and at(w) == ("sec", 35)
    w.redo()
    assert w.front["boxes"]["name"] == "MCQs"


def test_a_new_part_where_one_is_already_is_refused(d):
    d.chapter("Algebra")
    d.w.newPart()
    before = at(d.w)
    d.w.goPlace(16, gap(5))
    assert d.b.said[-1] == "A part already begins there." and d.w.front["kind"] == "new" and at(d.w) == before


# ------------------------------------------------------------------- chapters

def test_a_new_chapter_is_made_at_the_page_and_its_name_box_opens(d):
    w, boxes = d.w, []
    w.editBox.connect(boxes.append)
    d.chapter("Limits")
    w.newChapter()
    assert w.front["heading"] == "Where does the new chapter begin?" and at(w) == ("new", 36)
    w.goPage(37)
    w.yes()
    assert at(w) == ("sec", 37) and boxes == ["name"] and d.undo_steps() == 1
    assert chapterticks.looked(d.e, d.e.plan.sections[-2]) and d.sec("Limits").end_page == 36
    w.undo()
    assert at(w) == ("sec", 35) and d.sec("Limits").end_page == 38


def test_a_new_chapter_where_one_starts_is_refused_and_esc_gets_out(d):
    w = d.w
    d.chapter("Limits")
    w.newChapter()
    w.goPage(35)
    w.yes()
    assert d.b.said[-1] == "A chapter already starts there." and w.front["kind"] == "new"
    for key in (w.leaveOut, w.newPart, w.newChapter, w.nextQuestion, w.joinNext, w.leavePage, lambda: w.turn(90)):
        key()
        assert w.front["kind"] == "new" and d.undo_steps() == 0
    w.escape()
    assert at(w) == ("sec", 35)


def test_leave_out_join_and_whole_stay_where_he_is(d):
    w = d.w
    d.chapter("Algebra")
    w.leaveOut()
    assert not d.sec("Algebra").included and at(w) == ("sec", 15) and w.front["why"].startswith("Not saved.")
    assert next(r["tail"] for r in w.rows.rows if r["title"] == "Algebra") == "not saved"
    w.leaveOut()
    w.keepWhole()
    assert d.sec("Algebra").whole and w.front["partsNote"] == "No parts: it is saved whole."
    w.joinNext()
    assert at(w) == ("sec", 15) and d.sec("Algebra").end_page == 22


def test_a_joined_first_chapter_is_refused_in_the_apps_own_words_once(desk):  # noqa: F811
    d = desk(New, "a", plain(*THREE), no_checks)
    d.chapter("One")
    n = len(d.b.said)
    d.w.no()
    assert len(d.b.said) == n + 1 and "nothing before it" in d.b.said[-1] and at(d.w) == ("sec", 1)


def test_a_page_turned_and_left_out_from_a_chapter(d):
    w = d.w
    d.chapter("Limits")
    n = len(d.b.said)
    w.turn(90)
    assert d.b.said[n:] == ["Page 35 is turned. Ctrl+Z puts it back."] and at(w) == ("sec", 35)
    w.leavePage()
    assert w.front["leftOut"] and w.front["boxes"]["note"] == "Page 35 is left out of its file."
    w.leavePage()
    assert not w.front["leftOut"] and d.b.said[-1] == "Page 35 is kept."


# ------------------------------------------------------------------- the odd ones

def test_papers_have_no_parts_and_no_numbers(desk):  # noqa: F811
    secs = [Section(a, a + 9, SectionKind.SAMPLE_PAPER if i % 2 == 0 else SectionKind.MARKING_SCHEME,
                    f"{'Paper' if i % 2 == 0 else 'Scheme'} {i // 2 + 1}") for i, a in enumerate((1, 11, 21, 31))]
    for i, s in enumerate(secs):
        s.paired_with = i ^ 1
    d = desk(New, "a", plain(*secs, mode=BookMode.SAMPLE_PAPERS), no_checks)
    w = d.w
    f = d.chapter("Paper 2")
    assert not f["parts"] and not f["canAddPart"] and not f["partsHead"] and not f["boxes"]["canNumber"] and not f["no"]
    w.newPart()
    assert d.b.said[-1] == "Parts are for chapters." and w.front["kind"] == "sec"
    w.newChapter()
    assert "stay in pairs" in d.b.said[-1] and w.front["kind"] == "sec"
    w.no()
    assert len(d.e.plan.sections) == 4 and at(w) == ("sec", 21)


def test_front_pages_can_only_be_saved_or_left_out(d):
    w = d.w
    f = d.open("Front pages")
    assert f["heading"] == "Front pages" and not f["no"] and not f["boxes"]["show"] and not f["boxes"]["canOut"]
    before = book_state(d.b, d.e)
    for key in (w.no, lambda: w.step(1), lambda: w.rename("x"), lambda: w.goPage(2)):
        key()
        assert not w.front["draft"] and book_state(d.b, d.e) == before
    assert w.front["shown"] and w.front["page"] == 2                 # (a small page pressed: that page, large. 30 Dec 2026)
    w.escape()
    w.leaveOut()                                                     # a setting for every book: said, not changed
    assert "Output settings" in d.b.said[-1] and not d.b.settings.include_front_matter and book_state(d.b, d.e) == before
    d.b.setIncludeFrontMatter(True)
    assert w.front["boxes"]["canOut"] and not w.front["boxes"]["out"]
    w.leaveOut()
    assert w.front["boxes"]["out"] and d.undo_steps() == 1
    w.undo()
    assert not w.front["boxes"]["out"]


def test_a_title_with_no_page_is_put_on_the_page_he_finds(d):
    w = d.w
    f = d.open("Series")
    assert f["kind"] == "problem" and "not found" in f["heading"] and f["no"]
    w.goPage(33)
    assert w.front["heading"] == "Start “Series” on page 33?"
    w.yes()
    assert [s.title for s in d.e.plan.sections if s.start_page == 33] == ["Series"] and d.undo_steps() == 1
    w.undo()
    assert d.e.suggestions_taken == [] and [g.page for g in d.e.plan.suggestions if g.title == "Series"] == [None]
    assert w.front["kind"] == "problem"


def test_a_plan_problem_comes_first_and_the_start_can_be_moved(desk):  # noqa: F811
    secs = [book("One", 1, 10, number="1"), book("Two", 13, 40, number="2")]
    d = desk(New, "a", plain(*secs), no_checks)
    f = d.w.front
    assert f["kind"] == "problem" and f["heading"] == "Pages in no file" and not f["yes"] and d.w.needCount == len(d.b._needs.rows)


def test_a_chapter_part_way_down_a_page_is_shown_there(desk):  # noqa: F811
    one, two = book("One", 1, 10, number="1"), book("Two", 10, 40, number="2")
    one.end_y = two.start_y = gap(5)
    d = desk(New, "a", plain(one, two), no_checks)
    f = d.chapter("Two")
    assert (f["page"], f["y"], f["pageNote"], f["lineMoves"]) == (10, gap(5), "begins part-way down", True)     # (its line moves, since 31 Dec 2026)


# ------------------------------------------------------------------- while he works

def test_what_the_searches_find_meanwhile_does_not_move_him_or_his_move(d):
    b, e, w = d.b, d.e, d.w
    d.chapter("Geometry")
    w.step(-1)
    e.plan.sections = copy.deepcopy(e.plan.sections)                 # a part search puts copies in its place
    d.sec("Geometry").subsections.append(_part(21, 0.0, SubKind.EXERCISES, "Exercises"))
    e.page_doubts.insert(0, NeedsYou(5, "Very faint page: blank, or too light to read."))
    b._refresh_plan()
    assert w.front["draft"] and w.front["page"] == 18 and w.needCount == len(FIRST) + 1
    w.yes()
    assert d.sec("Geometry").start_page == 18
    d.chapter("Sets")
    e.page_doubts.append(NeedsYou(6, "Very faint page: blank, or too light to read."))
    b._refresh_plan()
    assert at(w) == ("sec", 3)


def test_nothing_changes_while_the_book_is_exported_and_he_is_told(d, monkeypatch):
    d.chapter("Geometry")
    d.w.step(-1)
    d.b._export_uid = d.e.uid                                        # (being exported)
    before = book_state(d.b, d.e)
    for key in (d.w.yes, d.w.leaveOut, d.w.leavePage, lambda: d.w.rename("x"), d.w.no):
        n = len(d.b.said)
        key()
        assert book_state(d.b, d.e) == before and len(d.b.said) > n


def test_another_book_and_back_again(d, tmp_path):
    from tests.test_still_works_files import make_pdf
    b, w = d.b, d.w
    d.chapter("Vectors")
    w.step(1)
    (other,) = b.add_paths([make_pdf(tmp_path / "Other.pdf", "Other", PAGES)])
    _settled(b, other)
    b.selectBook(b._entries.index(other))
    assert b._entry() is other and "“Vectors” was not moved" in " ".join(b.said) and at(w) != ("sec", 24)
    b.selectBook(b._entries.index(d.e))
    assert at(w) == ("sec", 23) and not w.front["draft"] and d.sec("Vectors").start_page == 23


def test_a_name_typed_lands_on_the_chapter_it_was_typed_for(d):
    w = d.w
    d.chapter("Sets")
    key = w.front["key"]
    d.chapter("Vectors")
    w.keepOn(key, "name", "Sets and more")
    w.keepOn(key, "number", "12")
    assert (d.e.plan.sections[1].title, d.e.plan.sections[1].number) == ("Sets and more", "12")
    assert w.front["boxes"]["name"] == "Vectors" and d.sec("Vectors").number == "6"
    d.part("Vectors", "MCQs")
    key = w.front["key"]
    d.chapter("Limits")
    w.keepOn(key, "name", "Quick ones")
    assert d.sec("Vectors").subsections[0].short == "Quick ones" and w.front["boxes"]["name"] == "Limits"


def test_while_it_is_not_shown_nothing_happens(d):
    b, w = d.b, d.w
    d.chapter("Vectors")
    w.shown = False
    told, said, sel = [], len(b.said), b._sel
    w.told.connect(lambda: told.append(1))
    b.selectSection(1)
    b.renameSection("Other", "1")                                    # (on an old screen)
    b.selectPage(9)
    b.stateChanged.emit()
    assert told == [] and len(b.said) == said + 1 and (b._sel, b._page) == (1, 9) and sel != 1 and not w.busy
    assert any(r["title"] == "Other" for r in w.rows.rows)           # read: built then, and nothing picked
    assert w.front["boxes"]["name"] == "Vectors" and (b._sel, b._page) == (1, 9)


def test_the_old_screens_pick_is_the_chapter_in_front(d):
    d.chapter("Vectors")
    d.w.goPage(24)
    assert d.e.plan.sections[d.b._sel].title == "Vectors" and d.b._page == 24


# ------------------------------------------------------------------- throw away everything I changed

def as_it_is(state):
    """The book without the ticks (looked at stays looked at) and the fixes that are not in force."""
    return {k: [f for f in v if f[3]] if k == "fixes" else v for k, v in state.items() if k not in ("ticks", "seen", "parts_seen")}


def test_throw_away_puts_the_whole_book_back_in_one_step(d):
    b, e, w = d.b, d.e, d.w
    first = book_state(b, e)
    assert not w.canThrowAway
    for what, args in [("rename", ("Sets", "Other")), ("answer", ("section", 11, True)), ("answer", ("suggestion", 29, True)),
                       ("answer", ("page", 12, True)), ("page_out", ("Limits",)), ("join_next", ("Algebra",)),
                       ("new_part", ("Limits", 37, gap(4), 2)), ("answer", ("page", 32, False))]:
        d.do(what, *args)
    assert w.canThrowAway
    changed, steps = book_state(b, e), d.undo_steps()
    w.throwAway()
    _settled(b, e)
    now = book_state(b, e)
    assert as_it_is(now) == as_it_is(first) and d.undo_steps() == steps + 1 and not w.canThrowAway
    w.undo()
    _settled(b, e)
    assert book_state(b, e) == changed and w.canThrowAway
    w.redo()
    _settled(b, e)
    assert as_it_is(book_state(b, e)) == as_it_is(first)


def test_what_split_plus_found_meanwhile_is_not_thrown_away(d):
    b, e, w = d.b, d.e, d.w
    e.page_doubts.append(NeedsYou(6, "Very faint page: blank, or too light to read."))
    e.plan.fixes.append(PageFix(7, FixKind.ROTATE, 180, "upside down"))
    b._refresh_plan()
    assert not w.canThrowAway                                        # none of it is his
    d.do("rename", "Sets", "Other")
    w.throwAway()
    assert d.e.plan.sections[1].title == "Sets" and any(q.page == 6 for q in e.page_doubts)
    assert any(f.page == 7 and f.applied for f in e.plan.fixes)


def test_nothing_is_thrown_away_during_an_export(d):
    d.do("rename", "Sets", "Other")
    d.b._export_uid = d.e.uid                                        # (being exported)
    d.w.throwAway()
    assert d.e.plan.sections[1].title == "Other"


# ------------------------------------------------------------------- menus

def test_the_menus_do_what_they_say(d):
    w, b = d.w, d.b
    key = next(r["key"] for r in w.rows.rows if r["title"] == "Vectors")
    ids = [m["id"] for m in w.menu(key, 0, 0.0)]
    assert ids[:3] == ["open", "rename", "right"] and ids[-2:] == ["undo", "redo"] and {"earlier", "later", "before", "out"} <= set(ids)
    w.menuDo("later")                                                # kept at once
    assert d.sec("Vectors").start_page == 24 and d.undo_steps() == 1 and at(w) == ("sec", 24)
    assert {m["id"]: m["on"] for m in w.menu(w.front["key"], 0, 0.0)}["undo"]
    w.menuDo("undo")
    assert d.sec("Vectors").start_page == 23
    w.menu("page", 25, 0.4)
    w.menuDo("newhere")
    assert at(w) == ("sec", 25) and d.sec("Vectors").end_page == 24
    w.undo()
    d.chapter("Vectors")
    w.menu("page", 24, 0.4)
    w.menuDo("here")
    assert w.front["draft"] and w.front["page"] == 24
    w.escape()
    menu = {m["id"]: m["text"] for m in w.menu("needs", 0, 0.0)}
    assert menu["g:start"] == "Yes to all 3 questions about where a chapter starts", menu
    w.menuDo("g:start")
    assert d.sec("Functions").certainty == d.sec("Probability").certainty == SURE


def test_a_menu_on_a_card_leaves_the_three_there(desk):  # noqa: F811
    d = desk(New, "a", plain(*THREE), no_checks)
    w = d.w
    w.menu(w.look["cards"][1]["key"], 0, 0.0)
    w.menuDo("later")
    assert d.sec("Two").start_page == 12 and w.front["kind"] == "look" and w.look["focus"] == 1
    w.menu(w.look["cards"][1]["key"], 0, 0.0)
    w.menuDo("right")
    assert w.seenCount == 1 and w.front["kind"] == "look"


def test_what_arrives_while_a_book_is_read_is_nobodys_change(make_backend, tmp_path):  # noqa: F811
    """The plan comes first, the parts and the page checks after it, with the screen in front all the time."""
    from splitplus.library import Library
    from tests.test_still_works_files import make_pdf
    from tests.test_ui_wiring import wait_until
    from tests.test_work_same_as_before import the_checks, the_plan

    def bare(path, *a, **k):
        plan = the_plan(path)
        for s in plan.sections:
            s.subsections = []
        return plan

    def parts(path, p, *a, **k):
        p = copy.deepcopy(p)
        for s, full in zip(p.sections, the_plan(path).sections):
            s.subsections = full.subsections
        return p
    b = make_backend(analyzer=bare, part_finder=parts, inspector=the_checks, settings_path=tmp_path / "settings.json",
                     library=Library.open(tmp_path / "library.json"))
    b._corrections_dir = tmp_path / "corrections"
    b.setSubsectionFiles(True)
    b.preview = b.workVm.shown = True
    (e,) = b.add_paths([make_pdf(tmp_path / "Book.pdf", "Book", PAGES)])
    assert wait_until(lambda: e.has_plan and e.parts_done and e.quality_done, 30)
    _settled(b, e)
    w = b.workVm
    assert w.needCount == len(FIRST) and not w.canThrowAway
    w.openLook()
    w.cardRename(0, "Other")
    w.throwAway()
    assert [s.title for s in e.plan.sections][1] == "Sets" and [len(s.subsections) for s in e.plan.sections][1] == 2
    assert w.needCount == len(FIRST) and not w.canThrowAway
