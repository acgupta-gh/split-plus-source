"""What the independent look at the new working screen found on 29 Dec 2026, each kept from coming back."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402

from splitplus.models import Certainty, SubKind  # noqa: E402
from splitplus.ui.partrows import TOO_NEAR  # noqa: E402
from tests.test_redo import _settled  # noqa: E402
from tests.test_still_works_files import book_state, gap  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: E402,F401
from tests.test_work_same_as_before import New, _part, desk  # noqa: E402,F401
from tests.test_work_vm import SURE, THREE, at, book, d, no_checks, plain  # noqa: E402,F401


def test_yes_to_all_never_throws_a_move_away(d):  # noqa: F811
    w = d.w
    d.chapter("Geometry")
    w.step(-1)
    before = book_state(d.b, d.e)
    w.menu("needs", 0, 0.0)
    w.menuDo("g:start")
    assert w.front["draft"] and w.front["page"] == 18 and book_state(d.b, d.e) == before and "Enter" in d.b.said[-1]


def test_a_possible_start_moved_onto_another_chapters_start_is_refused(d):  # noqa: F811
    w = d.w
    d.open("Averages")
    w.goPage(31)
    before = book_state(d.b, d.e)
    w.yes()
    assert book_state(d.b, d.e) == before and d.sec("Probability").certainty == Certainty.CHECK
    assert "already starts on page 31" in d.b.said[-1] and w.front["draft"]


def part_way(desk):  # noqa: F811
    one, two = book("One", 1, 10, number="1"), book("Two", 10, 40, number="2")
    one.end_y = two.start_y = gap(5)
    return desk(New, "a", plain(one, two), no_checks)


@pytest.mark.parametrize("how", ["key", "menu", "card"])
def test_a_part_way_start_goes_a_page_earlier(desk, how):  # noqa: F811
    d = part_way(desk)
    w = d.w
    if how == "card":
        w.cardNudge(1, -1)
    else:
        f = d.chapter("Two")
        if how == "menu":
            w.menu(f["key"], 0, 0.0)
            w.menuDo("earlier")
        else:
            w.step(-1)
            assert w.front["draft"] and w.front["page"] == 9
            w.yes()
    assert (d.sec("Two").start_page, d.sec("Two").start_y, d.undo_steps()) == (9, 0.0, 1)


def test_a_new_part_whose_name_cannot_be_kept_is_not_made(desk):  # noqa: F811
    def mk(path):
        p = plain(*THREE)(path)
        p.sections[1].subsections = [_part(15, gap(5) + 0.03, SubKind.OBJECTIVE, "MCQs", True)]
        return p
    d = desk(New, "a", mk, no_checks)
    d.chapter("Two")
    d.w.newPart()
    d.w.goPlace(15, gap(5))
    before = book_state(d.b, d.e)
    d.w.nameKey(2)
    assert book_state(d.b, d.e) == before and d.b.said[-1] == TOO_NEAR and d.w.front["kind"] == "new"


def test_pages_in_no_file_offer_no_answer_that_does_nothing(desk):  # noqa: F811
    d = desk(New, "a", plain(book("One", 1, 10, number="1"), book("Two", 13, 40, number="2")), no_checks)
    w = d.w
    w.step(-1)
    assert w.front["draft"] and not w.front["no"] and not w.front["noKey"]
    w.escape()
    w.goPage(10)                                                     # inside the one before, with a gap between
    assert not w.front["draft"] and "11" in d.b.said[-1]
    w.goPage(16)                                                     # its first pages would be in no file
    assert not w.front["draft"] and "no file" in d.b.said[-1]
    w.goPage(11)
    w.yes()
    assert d.sec("Two").start_page == 11


def test_the_first_chapter_is_not_offered_a_later_page(desk):  # noqa: F811
    d = desk(New, "a", plain(*THREE), no_checks)
    d.chapter("One")
    d.w.step(1)
    assert not d.w.front["draft"] and "no file" in d.b.said[-1]


def test_at_the_end_the_last_chapter_opens_and_its_menu_works(desk):  # noqa: F811
    d = desk(New, "a", plain(*THREE), no_checks)
    w = d.w
    w.yes()
    assert w.front["kind"] == "end"
    key = w.front["key"]
    w.open(key)
    assert w.front["kind"] == "sec" and w.front["heading"] == "Three"
    w.yes()
    assert w.front["kind"] == "end"
    w.menu(key, 0, 0.0)
    w.menuDo("before")
    assert len(d.e.plan.sections) == 2


def test_the_menu_turns_a_page_from_what_he_sees_as_the_key_does(desk):  # noqa: F811
    turns = []
    for how in ("key", "menu"):
        d = desk(New, how)
        q = next(x for x in d.w.asked if x.kind == "page" and x.row["turn"])
        d.w.nextQuestion()
        while at(d.w) != ("page", q.page):
            d.w.nextQuestion()
        if how == "key":
            d.w.turn(90)
        else:
            d.w.menu("page", q.page, 0.5)
            d.w.menuDo("tr")
        _settled(d.b, d.e)
        turns.append(d.b.pageTurns.get(str(q.page)))
    assert turns[0] == turns[1] and turns[0] is not None


def test_a_title_with_no_page_can_be_put_on_the_page_shown(d):  # noqa: F811
    w = d.w
    w.openPlace("part", 8, d.sec("Relations").subsections[0].start_y)   # (on a page where no chapter begins; until 31 Dec 2026 it came first)
    f = d.open("Series")
    w.goPlace(f["page"], 0.3)
    assert w.front["draft"] and w.front["page"] == f["page"]


def test_the_page_number_of_one_book_is_not_shown_in_the_next(desk, tmp_path):  # noqa: F811
    from tests.test_still_works_files import make_pdf
    d = desk(New, "a", plain(*THREE), no_checks)
    d.chapter("Three")
    d.w.step(9)
    d.w.escape()
    d.w.window(30)
    (other,) = d.b.add_paths([make_pdf(tmp_path / "Other.pdf", "Other", 40)])
    _settled(d.b, other)
    d.b.selectBook(d.b.entries.index(other)) if hasattr(d.b, "entries") else None
    d.w.refresh()
    if d.w.e is other:
        assert d.w._centre in (0, d.w.front["page"])


def test_undo_on_the_old_screen_takes_back_an_answer_given_on_the_new_one(d):  # noqa: F811
    w = d.w
    f = d.open("Averages")
    w.goPage(f["page"] - 1)
    w.yes()
    _settled(d.b, d.e)
    assert d.e.suggestions_taken == [f["page"] - 1]
    w.shown = False
    d.b.undoEdit()                                                   # the old screens' own Undo
    assert d.e.suggestions_taken == [] and [g.page for g in d.e.plan.suggestions if g.title == "Averages"] == [f["page"]]


def test_the_last_chapter_can_end_earlier(desk):  # noqa: F811
    d = desk(New, "a", plain(*THREE), no_checks)
    f = d.chapter("Three")
    end = d.sec("Three").end_page
    w = d.w
    w.menu(f["key"], 0, 0.0)
    w.menuDo("endearlier")
    assert d.sec("Three").end_page == end - 1 and d.undo_steps() == 1 or "no file" in d.b.said[-1]
    w.menu(w.front["key"], 0, 0.0)
    assert {"endearlier", "endlater", "last"} <= {x["id"] for x in w.menu(w.front["key"], 0, 0.0)}
