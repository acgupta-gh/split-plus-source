"""The table of all parts in the window (31 Dec 2026): W opens it, it fits at both sizes, a missing part is marked with
the mouse and Enter, every key of it, the menus, the name box, and that Esc always leads back. Its rules:
test_parts_table.py. The made-up book is that of test_work_parts_window (six chapters of six pages)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import copy  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtCore import QPoint, QPointF  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.models import SubKind  # noqa: E402
from splitplus.ui.models import Backend  # noqa: E402
from tests.test_ui_wiring import make_book, wait_until  # noqa: E402
from tests.test_work_parts_window import NAMES  # noqa: E402
from tests.test_work_same_as_before import _part  # noqa: E402
from tests.test_work_window import CTRL, K, B, Window, _clean, _is_a, problems, walk  # noqa: E402,F401

KINDS = [(SubKind.THEORY, "Theory"), (SubKind.OBJECTIVE, "MCQs"), (SubKind.CASE_STUDY, "Case-Based"), (SubKind.EXERCISES, "Short Answer"),
         (SubKind.ANSWERS, "Answers")]


def finder(path, plan, *a, **k):
    """Each chapter has all five, but the second no Case-Based, and the fourth is not sure of its Short Answer."""
    plan = copy.deepcopy(plan)
    for i, s in enumerate(x for x in plan.sections if x.kind.value == "chapter"):
        s.subsections = [x for x in s.subsections if x.by_hand] + [
            _part(s.start_page + n, 0.0, *KINDS[n], sure=(i, n) != (3, 3)) for n in range(5) if (i, n) != (1, 2)]
    return plan


@pytest.fixture(scope="module")
def window(tmp_path_factory, problems):  # noqa: F811
    tmp = tmp_path_factory.mktemp("allparts")
    env = pytest.MonkeyPatch()
    env.setenv("LOCALAPPDATA", str(tmp / "appdata"))
    w = Window(tmp, Backend, True)
    w.b._find_parts = finder
    w.book = make_book(tmp / "parts.pdf", NAMES, 6)
    yield w
    w.shut()
    env.undo()


@pytest.fixture
def p(window, problems):  # noqa: F811
    problems.clear()
    window.win.resize(1266, 689)
    window.b.setSubsectionFiles(True)
    window.add()
    window.t = window.b.partsTableVm
    window.key(K.Key_W)
    assert panel(window) == "allparts" and window.shows("workPartsTable")
    yield window
    _clean(window, problems)


def panel(w):
    return w.get("workView").property("panel")


def fresh(w):
    """Long enough after the last press for the next one to count, with its page drawn."""
    QTest.qWait(30)
    assert wait_until(lambda: not w.shows("workPartsStrip") or w.drawn("workPartsStrip").property("seen"), 10)
    w.drawn("workPartsTable").setProperty("answeredAt", 0)


def enter(w):
    fresh(w)
    w.key(K.Key_Return)


def press_page(w, i, y):
    paper = w.drawn(f"workPartsPress_{i}")
    assert wait_until(lambda: paper.property("pressable"), 10)
    w.drawn("workPartsTable").setProperty("answeredAt", 0)
    at = paper.mapToScene(QPointF(paper.width() / 2, paper.height() * y))
    QTest.mouseClick(w.win, B.LeftButton, pos=QPoint(int(at.x()), int(at.y())))
    QTest.qWait(30)


def plan_of(w):
    return [(s.start_page, s.none_of, s.keep_whole, [(x.start_page, round(x.start_y, 3), x.short, x.certainty.value, x.left_out) for x in s.subsections])
            for s in w.e.plan.sections]


def box(c):
    a = c.mapToScene(QPointF(0, 0))
    return a.x(), a.y(), a.x() + c.width(), a.y() + c.height()


def test_the_whole_way_with_enter_and_one_press(p):
    """Take me through the 2: a missing part is one press and Enter, a doubt is Enter; then nothing is yellow."""
    t, was = p.t, plan_of(p)
    assert t.todoCount == 2 and p.drawn("workPartsMain").property("text") == "Take me through the 2"
    enter(p)
    assert p.shows("workPartsFinding") and "Case-Based" in p.drawn("workPartsFindTitle").property("text")
    assert not p.drawn("workPartsMain").property("enabled")
    enter(p)                                                        # nothing pressed: nothing done
    assert plan_of(p) == was
    press_page(p, 1, 0.0)
    assert p.shows("workPartsLine_1") and p.drawn("workPartsMain").property("enabled") and plan_of(p) == was
    enter(p)
    assert not p.shows("workPartsFinding") and t.side["st"] == "check"       # the doubt came by itself
    enter(p)
    assert t.todoCount == 0
    p.key(K.Key_Z, CTRL)
    p.key(K.Key_Z, CTRL)
    assert plan_of(p) == was


def test_enter_held_or_pressed_twice_answers_once(p):
    p.t.press(3, 3)
    fresh(p)
    p.key(K.Key_Return)
    p.key(K.Key_Return)
    assert len(p.b._undo.get(p.e.uid) or []) == 1 and p.shows("workPartsFinding")


@pytest.mark.parametrize("size", [(1266, 689), (1100, 640), (1600, 900)])
def test_everything_fits_and_nothing_lies_over_another(p, size):
    p.win.resize(*size)
    QTest.qWait(60)
    def foot():
        names = ("workPartsBackToBook", "workPartsBefore", "workPartsAfterPages", "workPartsFoot", "workPartsNotHere", "workPartsMain")
        seen = [box(p.drawn(n)) for n in names if p.shows(n)]
        assert len(seen) > 2
        for a, b in zip(seen, seen[1:]):
            assert a[2] <= b[0] + 1, (size, seen)
        assert seen[-1][2] <= size[0] and max(x[3] for x in seen) <= size[1]
    side = p.drawn("workPartsSide")
    for r, c in ((0, 0), (1, 2), (3, 3), (2, 1), (2, -1), (-1, 1), (-1, 3)):
        p.t.press(r, c)
        p.t.gapBack()
        QTest.qWait(40)
        foot()
        cells = [x for x in walk(p.win.contentItem()) if x.objectName().startswith("workPartsCell_") and x.isVisible()]
        assert len(cells) == 30 and all(box(x)[2] <= box(side)[0] + 1 for x in cells), size
        for x in walk(side):
            if x.isVisible() and x.objectName().startswith("workParts") and x.width() > 0:
                assert box(x)[0] >= box(side)[0] - 1 and box(x)[2] <= size[0] + 1, (size, x.objectName())
        inside = [x for x in walk(side) if _is_a(x, "QQuickFlickable")][0]
        assert inside.property("contentHeight") <= inside.height() + 1 or size[1] < 700, (r, c, size)
    p.t.press(1, 2)
    QTest.qWait(60)
    foot()
    sheets = [box(p.drawn(f"workPartsPage_{i}")) for i in range(3)]
    assert all(a[2] <= b[0] for a, b in zip(sheets, sheets[1:])) and sheets[-1][2] <= size[0]
    p.win.resize(1266, 689)


def test_the_keys_of_the_table(p):
    t, was = p.t, plan_of(p)
    t.press(0, 1)
    for key, at in ((K.Key_Right, (0, 2)), (K.Key_Down, (1, 2)), (K.Key_End, (5, 2)), (K.Key_Home, (0, 2)), (K.Key_Up, (-1, 2)), (K.Key_Down, (0, 2)),
                    (K.Key_Left, (0, 1)), (K.Key_Left, (0, 0)), (K.Key_Left, (0, -1)), (K.Key_Right, (0, 0))):
        p.key(key)
        assert (t.markR, t.markC) == at, key
    p.key(K.Key_Right)
    for key in (K.Key_L, K.Key_Delete):
        fresh(p)
        p.key(key)
        assert plan_of(p) != was, key
        p.key(K.Key_Z, CTRL)
        assert plan_of(p) == was and (t.markR, t.markC) == (0, 1), key
    p.key(K.Key_M)
    assert t.gapView["moving"]
    p.key(K.Key_Left)
    p.key(K.Key_Right)
    p.key(K.Key_Down)
    assert t.gapView["marked"] and plan_of(p) == was
    p.key(K.Key_Escape)
    assert not t.gapView["on"] and panel(p) == "allparts" and plan_of(p) == was
    p.key(K.Key_Space)                                              # open it: the working screen, at that part
    f = p.b.workVm.front
    assert panel(p) == "" and (f["kind"], f["page"]) == ("part", 2)
    p.key(K.Key_W)
    assert (t.markR, t.markC) == (0, 1)
    p.key(K.Key_P)
    assert panel(p) == "" and p.b.workVm.front["kind"] == "new"
    p.key(K.Key_Escape)


def test_w_and_esc_lead_back_and_from_the_table_of_chapters_to_it(p):
    p.key(K.Key_W)
    assert panel(p) == "" and p.has_keys()
    p.key(K.Key_Tab)
    p.key(K.Key_W)
    assert panel(p) == "allparts"
    p.key(K.Key_Escape)
    assert panel(p) == "table"
    p.key(K.Key_Escape)
    assert panel(p) == ""


def test_the_pages_of_a_kind_and_back_to_the_table(p):
    p.t.press(-1, 1)
    QTest.qWait(30)
    p.click(p.drawn("workPartsPages"))
    assert panel(p) == "kinds" and p.b.workKinds.current["name"] == "MCQs" and p.shows("workKinds")
    p.key(K.Key_Escape)
    assert panel(p) == "allparts" and (p.t.markR, p.t.markC) == (-1, 1)
    p.key(K.Key_Escape)
    assert panel(p) == ""


def test_the_name_box_keeps_what_he_typed_on_what_he_typed_it(p):
    t = p.t
    t.press(0, 1)
    p.key(K.Key_F2)
    name = p.drawn("workPartsName")
    assert name.hasActiveFocus()
    name.setProperty("text", "Quiz")
    p.click(p.drawn("workPartsCell_2_1"))                           # a press elsewhere keeps it, there
    chapters = [s for s in p.e.plan.sections if s.kind.value == "chapter"]
    assert not name.hasActiveFocus()
    assert "Quiz" in [x.short for x in chapters[0].subsections] and "Quiz" not in [x.short for x in chapters[2].subsections]
    p.key(K.Key_F2)
    name.setProperty("text", "Nonsense")
    p.key(K.Key_Escape)
    assert "Nonsense" not in [x.short for x in chapters[2].subsections] and panel(p) == "allparts" and p.has_keys()
    t.press(-1, [c["text"] for c in t.cols].index("MCQs"))
    p.key(K.Key_F2)
    name.setProperty("text", "Objective Drill")
    p.key(K.Key_Return)
    assert "Objective Drill" in [c["text"] for c in t.cols] and p.has_keys() and not name.hasActiveFocus()


def test_every_square_name_and_kind_has_a_menu_and_it_gives_the_keys_back(p):
    menu = p.get("workMenu")
    for name in ("workPartsCell_0_1", "workPartsCell_1_2", "workPartsChapter_2", "workPartsKind_1"):
        p.click(p.drawn(name), B.RightButton)
        assert menu.property("visible"), name
        p.key(K.Key_Escape)
        assert wait_until(lambda: not menu.property("visible"), 5) and panel(p) == "allparts", name
    p.t.press(0, 1)
    p.key(K.Key_Menu)
    was = plan_of(p)
    p.click(p.drawn("workEntry_out", menu.property("contentItem")))
    assert plan_of(p) != was
    QTest.qWait(200)
    p.key(K.Key_Z, CTRL)
    assert plan_of(p) == was


def test_the_tick_and_the_buttons_by_mouse(p):
    p.click(p.drawn("workPartsRight_0"))
    assert p.t.rows[0]["tick"] == "seen"
    p.click(p.drawn("workPartsChapter_2"))
    p.click(p.drawn("workPartsWhole"))
    assert p.t.rows[2]["note"] == "Saved whole, no parts"
    p.key(K.Key_Z, CTRL)
    p.click(p.drawn("workPartsLookAt"))
    assert panel(p) == "" and p.b.workVm.front["kind"] == "parts"


def test_a_notice_covers_no_button(p):
    p.b.message.emit("A short notice, said over the table.")
    QTest.qWait(40)
    note = box(p.drawn("workNotice"))
    for n in ("workPartsBackToBook", "workPartsMain", "workPartsSide"):
        b = box(p.drawn(n))
        assert note[2] <= b[0] or note[0] >= b[2] or note[3] <= b[1] or note[1] >= b[3], n
