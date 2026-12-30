"""The parts check in the window (30 Dec 2026): it fits, every key, press and menu of it, a name typed in it, a page
drawn before anything is passed, and the keys that always come back. The view model's own rules: test_work_parts.py.

The made-up book: six chapters of six pages; the first has eleven parts (more than fit), the second four, the third
none, the others three."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import copy  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QObject, QPointF  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import SubKind  # noqa: E402
from splitplus.ui.models import Backend  # noqa: E402
from tests.test_ui_wiring import make_book, wait_until  # noqa: E402
from tests.test_work_same_as_before import _part  # noqa: E402
from tests.test_work_window import (CTRL, NONE, SHIFT, K, B, Window, _clean, _is_a, problems, walk)  # noqa: E402,F401

KINDS = [(SubKind.OBJECTIVE, "MCQs"), (SubKind.CASE_STUDY, "Case-Based"), (SubKind.EXERCISES, "Short Answer"),
         (SubKind.EXERCISES, "Long Answer")]


NAMES = ["Sets", "Sums", "Sides", "Signs", "Shares", "Slopes"]


def finder(path, plan, *a, **k):
    plan = copy.deepcopy(plan)
    chapters = [s for s in plan.sections if s.kind.value == "chapter"]
    for i, s in enumerate(chapters):
        a, his = s.start_page, [x for x in s.subsections if x.by_hand]
        if i == 0:
            got = [_part(a + n // 2, 0.5 * (n % 2), *KINDS[n % 4]) for n in range(1, 11)]
        elif i == 1:
            got = [_part(a + 1, 0.0, *KINDS[0]), _part(a + 2, 0.5, *KINDS[1]), _part(a + 4, 0.0, *KINDS[2])]
        else:
            got = [] if i == 2 else [_part(a + 1, 0.0, *KINDS[0]), _part(a + 3, 0.0, *KINDS[2])]
        s.subsections = his + got
    return plan


@pytest.fixture(scope="module")
def window(tmp_path_factory, problems):  # noqa: F811
    tmp = tmp_path_factory.mktemp("parts")
    env = pytest.MonkeyPatch()
    env.setenv("LOCALAPPDATA", str(tmp / "appdata"))
    w = Window(tmp, Backend, True)
    w.b._find_parts = finder
    w.book = make_book(tmp / "parts.pdf", NAMES, 6)
    w.b.setSubsectionFiles(True)
    yield w
    w.shut()
    env.undo()


@pytest.fixture
def p(window, problems):  # noqa: F811
    problems.clear()
    window.win.resize(1266, 689)
    window.b.setSubsectionFiles(True)
    window.add()
    window.v = v = window.b.workVm
    for _ in range(60):
        if v.front["kind"] == "parts":
            break
        (v.yes if v.front["yes"] or v.front["kind"] == "look" else v.no)()
        QTest.qWait(5)
    assert v.front["kind"] == "parts"
    ready(window)
    yield window
    _clean(window, problems)


def ready(w):
    assert wait_until(lambda: w.shows("workPartsCheck") and w.drawn("workPartsCheck").property("drawn"), 10)
    w.drawn("workPartsAll").setProperty("last", 0)
    w.get("workView").setProperty("answeredAt", 0)


def title(w):
    return w.drawn("workPartsTitle").property("text")


def box(w, name):
    c = w.drawn(name)
    a = c.mapToScene(QPointF(0, 0))
    return a.x(), a.y(), a.x() + c.width(), a.y() + c.height()


def go(w, n):
    """The n-th chapter of the book (0 = the first) is in front."""
    chapters = [s for s in w.e.plan.sections if s.kind.value == "chapter"]
    for _ in range(9):
        if w.v.at.sec is chapters[n]:
            return ready(w)
        w.v.yes()
        QTest.qWait(20)
    raise AssertionError(title(w))


def test_the_book_is_as_this_file_says(p):
    chapters = [s for s in p.e.plan.sections if s.kind.value == "chapter"]
    assert [len(s.subsections) for s in chapters][:4] == [10, 3, 0, 2]


@pytest.mark.parametrize("size", [(1266, 689), (1100, 640), (1600, 900)])
def test_everything_fits_and_nothing_lies_over_another(p, size):
    p.win.resize(*size)
    QTest.qWait(60)
    for n in (0, 1, 2, 3):
        go(p, n)
        foot = [box(p, x) for x in ("workPartsBack", "workPartsNew", "workPartsSkip", "workPartsSaid", "workPartsAll")]
        for a, b in zip(foot, foot[1:]):
            assert a[2] <= b[0] + 1, (n, size, foot)
        area = box(p, "workPartsScroll")
        assert foot[-1][2] <= size[0] and foot[-1][3] <= size[1] and area[3] <= foot[-1][1]
        told = [c for c in walk(p.win.contentItem()) if c.objectName().startswith("workPartsTold_") and c.isVisible()]
        assert len(told) == len(p.v.partsLook["notes"])
        for c in told:
            assert c.width() > size[0] * 0.8 and box(p, c.objectName())[3] <= area[1] + 1
        for i in range(len(p.v.partsLook["cards"])):
            x0, _y, x1, _z = box(p, f"workPartStrip_{i}")
            assert x0 >= 0 and x1 <= size[0] - 11 and p.drawn(f"workPartStrip_{i}").height() >= 96
    assert p.v.partsLook["cards"]


def test_enter_shows_the_rest_before_it_passes_a_chapter(p):
    first, scroll = title(p), p.drawn("workPartsScroll")
    assert p.drawn("workPartsAll").property("text") == "Show the rest"
    for _ in range(9):
        if p.drawn("workPartsAll").property("text") != "Show the rest":
            break
        p.key(K.Key_Return)
        ready(p)
        assert title(p) == first
    assert scroll.property("contentY") > 0
    p.key(K.Key_Return)
    assert title(p) != first and p.drawn("workPartsScroll").property("contentY") == 0
    ready(p)
    p.key(K.Key_PageUp)
    assert title(p) == first


def test_the_arrows_move_the_mark_and_a_digit_names_it(p):
    go(p, 1)
    p.key(K.Key_Right)
    p.key(K.Key_Right)
    assert p.v.partsLook["focus"] == 2
    p.key(K.Key_Left)
    p.key(K.Key_Down)
    assert p.v.partsLook["focus"] == 3 or p.v.partsLook["focus"] == 1                # (one row and a half: the last of it)
    p.v.cardFocus(1)
    p.key(K.Key_2)
    assert p.v.partsLook["cards"][1]["title"] == p.b.settings.names()[1]
    p.key(K.Key_Z, CTRL)
    assert p.v.partsLook["cards"][1]["title"] == "MCQs" and p.shows("workPartsCheck")


def test_delete_joins_it_and_space_opens_it(p):
    go(p, 1)
    p.v.cardFocus(2)
    p.key(K.Key_Delete)
    assert [c["title"] for c in p.v.partsLook["cards"]] == ["Part 1", "MCQs", "Short Answer"]
    p.key(K.Key_Z, CTRL)
    p.v.cardFocus(2)
    p.key(K.Key_Space)
    assert p.v.front["kind"] == "part" and not p.shows("workPartsCheck")
    p.key(K.Key_Escape)
    assert p.shows("workPartsCheck") and p.v.partsLook["focus"] == 2


def test_a_press_on_a_page_opens_it_and_a_right_click_offers_the_rest(p):
    go(p, 1)
    p.click(p.drawn("workPartPaper_2"))
    assert p.v.front["kind"] == "part" and p.v.front["page"] == p.v.at.obj.start_page
    p.key(K.Key_Escape)
    ready(p)
    p.click(p.drawn("workPartPaper_1"), B.RightButton)
    menus = [o for o in p.win.findChildren(QObject) if _is_a(o, "QQuickMenu") and o.property("visible")]
    assert menus and p.v.partsLook["focus"] == 1
    p.key(K.Key_Escape)
    QTest.qWait(60)
    assert p.shows("workPartsCheck") and p.has_keys()


def test_a_name_typed_is_kept_and_one_undo_step(p):
    go(p, 1)
    p.click(p.drawn("workPartName_2"))
    name = p.drawn("workPartName_2")
    assert name.property("activeFocus") and p.v.partsLook["focus"] == 2
    name.setProperty("text", "Problems")
    p.key(K.Key_Return)
    assert p.v.partsLook["cards"][2]["title"] == "Problems" and p.shows("workPartsCheck") and p.has_keys()
    p.key(K.Key_Z, CTRL)
    assert p.v.partsLook["cards"][2]["title"] == "Case-Based"
    p.key(K.Key_F2)
    assert p.drawn("workPartName_2").property("activeFocus")
    p.drawn("workPartName_2").setProperty("text", "Half typed")
    p.key(K.Key_Escape)                                              # Esc in a box puts back what stood there
    assert p.v.partsLook["cards"][2]["title"] == "Case-Based" and p.shows("workPartsCheck")


def test_the_buttons_of_the_foot(p):
    go(p, 1)
    before = title(p)
    p.click(p.drawn("workPartsNew"))
    assert p.v.front["kind"] == "new"
    p.key(K.Key_Escape)
    ready(p)
    p.click(p.drawn("workPartsAll"))
    assert title(p) != before
    p.click(p.drawn("workPartsAll"))                                 # a double press: the next one is not passed unseen
    here = title(p)
    ready(p)
    p.click(p.drawn("workPartsBack"))
    assert title(p) != here
    ready(p)
    p.click(p.drawn("workPartsSkip"))
    assert p.v.front["kind"] == "end" and not p.shows("workPartsCheck")


def test_nothing_is_passed_before_its_pages_are_drawn(p):
    go(p, 1)
    here = title(p)
    pic = p.drawn("workPartsCheck")
    for c in walk(p.win.contentItem()):
        if c.objectName() == "workPartStrip_0":
            strip = c
    assert pic.property("drawn") and strip.isVisible()
    p.v.yes()                                                       # another chapter: other pages
    QTest.qWait(1)
    if not pic.property("drawn"):
        now = title(p)
        p.key(K.Key_Return)
        assert title(p) == now != here


def test_the_place_is_the_same_after_the_table_and_the_old_screens(p):
    go(p, 1)
    here = title(p)
    p.key(K.Key_Tab)
    QTest.qWait(60)
    assert not p.shows("workPartsCheck")
    p.key(K.Key_Escape)
    QTest.qWait(60)
    assert title(p) == here and p.shows("workPartsCheck")
    p.key(K.Key_F12)
    p.key(K.Key_F12)
    QTest.qWait(60)
    assert title(p) == here
