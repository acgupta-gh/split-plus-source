"""Every part of the book in one table, and where a missing part begins (31 Dec 2026, his "Build all, parts first"):
what the squares say, what Enter does next, that a missing part is marked with one press and one Enter, that every
change is one Undo step, and that "not in this chapter" is remembered and touches no file.

The made-up book is that of test_work_parts: front pages 1-2, five chapters of seven pages (Sets 3, Sums 10, Sides 17,
Signs 24, Shares 31), each with MCQs, Short Answer and Exercises. Sides has no Exercises."""
import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402

from splitplus.library import corrections, learned  # noqa: E402
from splitplus.models import BookPlan, Certainty, SubKind  # noqa: E402
from splitplus.subsections import partnames  # noqa: E402
from splitplus.ui import workparts  # noqa: E402
from splitplus.ui.bookstate import files_key  # noqa: E402
from tests.test_redo import _settled  # noqa: E402
from tests.test_still_works_files import book_state  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: E402,F401
from tests.test_work_parts import start  # noqa: E402
from tests.test_work_same_as_before import _part, desk  # noqa: E402,F401


def opened(d):
    d.t = d.b.partsTableVm
    d.t.shown = True
    d.sent = []
    d.t.opening.connect(lambda *a: d.sent.append(a))
    d.t.going.connect(lambda *a: d.sent.append(a))
    return d


@pytest.fixture
def d(desk):  # noqa: F811
    return opened(start(desk))


def squares(t):
    return [[c["text"] for c in r["cells"]] for r in t.rows]


def looks(t):
    return [[c["st"] for c in r["cells"]] for r in t.rows]


def marked(t):
    return t.markR, t.markC


def sec(d, name):
    return next(s for s in d.e.plan.sections if s.title == name)


def undos(d):
    return len(d.b._undo.get(d.e.uid) or [])


# ---- what it shows --------------------------------------------------------------------------------------------------

def test_a_row_for_each_chapter_and_the_page_of_each_part(d):
    t = d.t
    names = [c["text"] for c in t.cols]
    assert names == ["First pages", "MCQs", "Short Answer", "Exercises"]
    assert [r["title"] for r in t.rows] == ["Sets", "Sums", "Sides", "Signs", "Shares"]
    k = names.index("MCQs")
    assert [r[k:] for r in squares(t)] == [["5", "7", "8"], ["12", "14", "15"], ["19", "21", "not found"], ["26", "28", "29"], ["33", "35", "36"]]
    assert looks(t)[2][-1] == "none" and t.todoCount == 1 and t.count == "1 not found."
    assert "1 yellow square needs you" in t.said and "5 chapters to look at" in t.said


def test_looking_and_moving_about_change_nothing(d):
    was = book_state(d.b, d.e)
    for dr, dc in ((1, 0), (0, 1), (0, 1), (-1, 0), (-1, 0), (-1, 0), (0, -1), (5, 5), (-9, -9)):
        d.t.step(dr, dc)
    for r in range(-1, 5):
        for c in range(-1, len(d.t.cols)):
            d.t.menu(r, c)
            d.t.press(r, c)
            d.t.gapBack()
    assert book_state(d.b, d.e) == was and undos(d) == 0


def test_a_doubt_is_yellow_yes_answers_it_and_undo_brings_it_back(desk):  # noqa: F811
    def doubt(s):
        s.subsections[1] = _part(14, 0.0, SubKind.EXERCISES, "Short Answer", sure=False)
    d = opened(start(desk, Sums=doubt))
    t = d.t
    assert t.todoCount == 2 and t.count == "1 not found, 1 in doubt." and t.main["what"] == "next"
    t.go()                                                    # led to the first: the doubt in Sums
    assert t.side["title"] == "Short Answer" and t.side["page"] == 14 and t.side["st"] == "check" and t.main["what"] == "yes"
    was = book_state(d.b, d.e)
    t.go()
    assert sec(d, "Sums").subsections[1].certainty == Certainty.SURE and undos(d) == 1
    assert t.gapView["on"] and "Exercises" in t.gapView["title"]           # ... and the missing one is next, by itself
    t.undo()
    assert book_state(d.b, d.e) == was and t.side["page"] == 14 and not t.gapView["on"]


# ---- where does it begin ------------------------------------------------------------------------------------------------

def test_a_missing_part_is_marked_with_one_press_and_one_enter(d):
    t, was = d.t, book_state(d.b, d.e)
    t.go()                                                    # "Take me to it"
    g = t.gapView
    assert g["on"] and g["title"] == "Where does Exercises begin in chapter 3?"
    assert "after Short Answer (page 21)" in g["text"] and [p["page"] for p in g["pages"]] == [21, 22, 23]
    assert not g["marked"] and g["canNone"]
    t.gapYes()                                                # nothing is pressed yet: nothing is written
    assert undos(d) == 0 and t.gapView["on"]
    t.gapPress(22, 0.0)
    assert t.gapView["marked"] and undos(d) == 0
    t.go()
    x = sec(d, "Sides").subsections[-1]
    assert (x.start_page, x.start_y, partnames.key_of(x), x.kind, x.by_hand) == (22, 0.0, "Exercises", SubKind.EXERCISES, True)
    assert undos(d) == 1 and not t.gapView["on"] and t.todoCount == 0 and squares(t)[2][-1] == "22"
    t.undo()
    assert book_state(d.b, d.e) == was and t.gapView["on"]      # the question is there again
    t.redo()
    assert squares(t)[2][-1] == "22"


def test_in_a_long_chapter_the_pages_open_where_the_other_chapters_have_it(desk):  # noqa: F811
    """Two pages before Exercises in the others: not at the first page it could be on (his 638-page book, 48 pages)."""
    def longer(s):
        s.subsections = [_part(s.start_page + 6, 0.0, SubKind.EXERCISES, "Exercises")]
    def others(s):
        s.subsections = [_part(s.start_page + 4, 0.0, SubKind.OBJECTIVE, "MCQs"), _part(s.start_page + 6, 0.0, SubKind.EXERCISES, "Exercises")]
    t = opened(start(desk, Sums=longer, **{n: others for n in ("Sets", "Sides", "Signs", "Shares")})).t
    t.go()
    g = t.gapView
    assert "MCQs" in g["title"] and "before Exercises (page 16)" in g["text"] and [p["page"] for p in g["pages"]] == [13, 14, 15]


def test_esc_lets_the_place_go(d):
    was = book_state(d.b, d.e)
    d.t.go()
    d.t.gapPress(22, 0.0)
    d.t.gapBack()
    assert not d.t.gapView["on"] and book_state(d.b, d.e) == was and undos(d) == 0
    d.t.go()
    assert d.t.main["what"] == "find" or not d.t.gapView["marked"]


def test_the_pages_before_and_after_stay_inside_the_chapter(d):
    t = d.t
    t.go()
    assert t.gapView["before"] and not t.gapView["after"]
    for _ in range(5):
        t.gapPage(-1)
    assert [p["page"] for p in t.gapView["pages"]] == [17, 18, 19] and not t.gapView["before"] and t.gapView["after"]
    for _ in range(5):
        t.gapPage(1)
    assert [p["page"] for p in t.gapView["pages"]] == [21, 22, 23]


def test_where_another_part_begins_is_refused_with_the_reason(d):
    d.t.go()
    d.b.said.clear()
    d.t.gapPress(21, 0.0)
    assert not d.t.gapView["marked"] and d.b.said == ["Another part begins there already."]


def test_a_press_on_the_heading_puts_the_line_in_the_white_above_it(d):
    """The lines of the made-up page stand at 60, 100, 140 ... of 595 points, 10 points tall."""
    t = d.t
    t.go()
    t.gapPress(22, 179 / 595)                                  # on the foot of the fourth line: the white below is nearer
    y = next(p["y"] for p in t.gapView["pages"] if p["y"] >= 0) * 595
    assert 141 < y < 171
    t.gapYes()
    x = sec(d, "Sides").subsections[-1]
    assert x.start_page == 22 and abs(x.start_y * 595 - y) < 0.5


def test_a_place_where_it_could_not_keep_its_name_is_refused_before_anything_is_written(d, monkeypatch):
    was = book_state(d.b, d.e)
    d.t.go()
    d.t.gapPress(22, 0.0)
    monkeypatch.setattr(d.t.lines, "can_be_named", lambda *a: False)
    d.b.said.clear()
    d.t.go()
    assert book_state(d.b, d.e) == was and undos(d) == 0 and len(d.b.said) == 1 and d.t.gapView["on"]


def test_up_and_down_go_over_the_white_gaps(d):
    t = d.t
    t.go()
    t.gapPress(22, 0.0)
    def at():
        return next((p["page"], p["y"]) for p in t.gapView["pages"] if p["y"] >= 0)
    first = at()
    t.gapStep(1)
    assert at() > first
    t.gapStep(-1)
    assert at() == first
    for _ in range(300):
        t.gapStep(1)
    assert at()[0] == 23                                       # never out of the chapter


def test_a_kind_he_renamed_gives_the_new_part_its_name_and_its_kind(d):
    t = d.t
    t.press(-1, len(t.cols) - 1)
    assert t.side["what"] == "kind" and t.renameKind(t.side["kind"], "Drill") == ""
    assert t.cols[-1]["text"] == "Drill" and t.markC == len(t.cols) - 1 and undos(d) == 1
    n = len(t.cols)
    t.press(2, n - 1)
    assert "Drill" in t.gapView["title"]
    t.gapPress(22, 0.0)
    t.gapYes()
    x = sec(d, "Sides").subsections[-1]
    assert x.short == "Drill" and partnames.key_of(x) == "Exercises" and x.kind == SubKind.EXERCISES
    assert len(t.cols) == n and undos(d) == 2


# ---- "this chapter has none" ----------------------------------------------------------------------------------------------

def test_none_here_is_remembered_and_no_file_changes(d):
    t, key, was = d.t, files_key(d.e.plan), book_state(d.b, d.e)
    t.go()
    t.gapNone()
    assert sec(d, "Sides").none_of == ["Exercises"] and undos(d) == 1 and t.todoCount == 0
    assert squares(t)[2][-1] == "–" and looks(t)[2][-1] == "not" and not t.gapView["on"]
    assert files_key(d.e.plan) == key
    assert workparts.unlike(t, sec(d, "Sides"))[0] == []        # the parts check does not ask about it either
    assert t.side["why"] == "You said this chapter has none." and t.side["missing"]
    t.undo()
    assert book_state(d.b, d.e) == was and t.todoCount == 1 and t.gapView["on"]


def test_none_here_goes_into_the_export_record_and_comes_back(d):
    d.t.go()
    d.t.gapNone()
    parts = corrections.parts_of(d.e.plan.sections)
    assert parts["none_of"] == [[17, "Exercises"]]
    fresh = copy.deepcopy(d.e.plan)
    for s in fresh.sections:
        s.none_of = []
    learned._put_back_parts_plan(fresh, parts)
    assert [s.none_of for s in fresh.sections if s.title == "Sides"] == [["Exercises"]]
    assert "none_of" not in corrections.parts_of([s for s in fresh.sections if s.title != "Sides"])
    learned._put_back_parts_plan(fresh, {"none_of": [["x"], None, [17], [99, "MCQs"]]})      # a record he or another program broke


def test_two_chapters_joined_have_not_a_kind_only_when_he_said_so_of_both(d):
    a, z = sec(d, "Sides"), sec(d, "Signs")
    for both in (False, True):
        a.none_of, z.none_of = ["Exercises"], ["Exercises"] if both else []
        snap = partnames.snapshot([a, z])
        t = copy.deepcopy(a)
        t.end_page, t.end_y = z.end_page, z.end_y
        partnames.carry_over(snap, [t])
        assert t.none_of == (["Exercises"] if both else [])


def test_an_older_book_kept_open_has_the_key_it_was_exported_with():
    from splitplus.library.openbooks import text_of
    from splitplus.models import Section
    plan = BookPlan("a.pdf", "1", 9, sections=[Section(1, 9)])
    assert '"none_of":[]' in text_of([plan.sections])            # (else the next line proves nothing)
    key = files_key(plan)
    for said in (["MCQs"], ["MCQs", 'My "own", ] kind']):
        plan.sections[0].none_of = said
        assert files_key(plan) == key
    plan.sections[0].none_of = []
    plan.sections[0].one_file = ["MCQs"]
    assert files_key(plan) != key


# ---- the marked part ----------------------------------------------------------------------------------------------------

def test_move_shows_its_page_and_one_press_moves_it(d):
    t = d.t
    c = [x["text"] for x in t.cols].index("Short Answer")
    t.press(0, c)
    was = book_state(d.b, d.e)
    t.move()
    assert t.gapView["moving"] and 7 in [p["page"] for p in t.gapView["pages"]] and not t.gapView["marked"]
    t.gapPress(6, 0.0)
    assert undos(d) == 0
    t.go()
    assert squares(t)[0][c] == "6" and undos(d) == 1 and marked(t) == (0, c) and not t.gapView["on"]
    t.undo()
    assert book_state(d.b, d.e) == was and not t.gapView["on"]


def test_not_a_part_leave_out_rename_and_keep_whole_are_one_step_each(d):
    t = d.t
    c = [x["text"] for x in t.cols].index("Short Answer")
    first = book_state(d.b, d.e)
    def back(n=1):
        assert undos(d) == n
        t.undo()
        assert book_state(d.b, d.e) == first
    t.press(0, c)
    t.no()
    assert len(sec(d, "Sets").subsections) == 2
    back()
    t.press(0, c)
    t.leaveOut()
    assert sec(d, "Sets").subsections[1].left_out and looks(t)[0][c] == "off"
    back()
    t.press(0, c)
    t.renamePart(t.side["key"], "Quiz")
    assert sec(d, "Sets").subsections[1].short == "Quiz" and t.side["name"] == "Quiz"
    back()
    t.press(0, -1)
    t.keepWhole()
    assert sec(d, "Sets").whole and t.rows[0]["note"] == "Saved whole, no parts"
    back()
    t.press(0, -1)
    t.leaveOut()
    assert not sec(d, "Sets").included and t.rows[0]["off"]
    back()


def test_a_name_typed_for_one_part_never_lands_on_another(d):
    t = d.t
    t.press(0, 1)
    key = t.side["key"]
    t.press(1, 1)
    t.renamePart(key, "Quiz")
    assert [x.short for x in sec(d, "Sets").subsections].count("Quiz") == 1
    assert "Quiz" not in [x.short for x in sec(d, "Sums").subsections]


def test_a_kind_is_left_out_everywhere_with_one_step(d):
    t, was = d.t, book_state(d.b, d.e)
    t.press(-1, len(t.cols) - 1)
    t.leaveOut()
    assert undos(d) == 1 and all(x.left_out for s in d.e.plan.sections for x in s.subsections if x.short == "Exercises")
    t.undo()
    assert book_state(d.b, d.e) == was and t.side["what"] == "kind"


# ---- the ticks, and what comes next ----------------------------------------------------------------------------------------

def test_the_tick_counts_a_chapter_as_looked_at_and_is_no_change_of_the_book(d):
    t, was = d.t, book_state(d.b, d.e)
    assert [r["tick"] for r in t.rows] == ["new"] * 5
    t.tick(0)
    assert t.rows[0]["tick"] == "seen" and len(workparts.left(t)) == 4 and undos(d) == 0
    t.tick(0)
    assert t.rows[0]["tick"] == "new" and book_state(d.b, d.e) == was


def test_when_nothing_is_yellow_enter_leads_to_the_chapters_not_looked_at_and_then_on(d):
    t = d.t
    t.go()
    t.gapNone()
    t.press(0, 1)
    assert t.main["what"] == "look"
    t.go()
    assert d.sent[-1] == ("parts", 3, 0.0)
    d.w.openPlace(*d.sent[-1])
    assert d.w.front["kind"] == "parts"
    for i in range(5):
        if t.rows[i]["tick"] == "new":
            t.tick(i)
    assert t.main["what"] == "work"


def test_while_the_book_is_written_nothing_can_be_changed_and_it_says_so(d):
    t = d.t
    d.b._export_uid = d.e.uid
    try:
        d.b.stateChanged.emit()
        assert t.locked and t.main["what"] == ""
        d.b.said.clear()
        t.press(0, 1)
        for f in (t.no, t.leaveOut, t.keepWhole, t.move, t.find, t.undo):
            f()
        assert undos(d) == 0 and len(d.b.said) == 6 and set(d.b.said) == {t.locked}
    finally:
        d.b._export_uid = 0


def test_without_parts_as_files_nothing_is_asked(d):
    d.b.setSubsectionFiles(False)
    assert d.t.todoCount == 0 and "not found" not in sum(squares(d.t), []) and "is off" in d.t.said


def test_while_the_parts_are_still_looked_for_nothing_is_asked(d):
    """His open book after an update: its old parts are there, and the search that finds more is running."""
    d.e.parts_running = True
    d.b.stateChanged.emit()
    assert d.t.todoCount == 0 and "not found" not in sum(squares(d.t), []) and "still being looked for" in d.t.said
    assert d.t.main["what"] != "next"
    d.e.parts_running = False
    d.b.stateChanged.emit()
    assert d.t.todoCount == 1


def test_not_shown_it_works_nothing_out(d):
    d.t.shown = False
    d.t._lay_out = None                                        # (called, it would raise)
    d.b.stateChanged.emit()
    was = marked(d.t)
    d.t.press(2, 1)
    d.t.go()
    assert marked(d.t) == was and d.sent == []
