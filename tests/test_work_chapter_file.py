"""A chapter file cut into its parts on the new working screen (29 Dec 2026): it opens here, not in the old Review;
it stays one chapter; only what he marks or says yes to is cut; and the files are those the old screens write.
The real app, off-screen, made-up files."""
import copy
import hashlib

import pymupdf
import pytest
from PySide6.QtCore import QUrl
from PySide6.QtTest import QTest

from splitplus.models import Certainty, SubKind, SubSection
from tests.test_ui_wiring import make_book, ready, wait_until
from tests.test_work_places import panel, shot
from tests.test_work_window import ALT, CTRL, K, NONE, SHIFT, _clean, _front, _module_window, problems  # noqa: F401
from splitplus.ui.models import Backend


def one_guess(path, plan, progress=None, cancel=None):
    out = copy.deepcopy(plan)
    for s in out.sections:
        s.subsections = [SubSection(6, 0.0, SubKind.EXERCISES, "Exercises", Certainty.SURE)]
    return out


class Finds(Backend):
    def __init__(self, *a, **kw):
        super().__init__(*a, **{**kw, "part_finder": one_guess})


@pytest.fixture(scope="module")
def window(tmp_path_factory, problems):  # noqa: F811
    yield from _module_window(tmp_path_factory, Finds, True)


@pytest.fixture
def c(window, tmp_path, problems):  # noqa: F811
    w = window
    w.add()                                                # a book of three chapters is in front
    w.file = make_book(tmp_path / "Goodwill.pdf", ["Goodwill"], per=8, toc=False)
    w.b.addChapterFiles([QUrl.fromLocalFile(str(w.file))])
    e = w.c = w.b._entries[-1]
    assert wait_until(lambda: ready(w.b, e) and not e.parts_running)
    QTest.qWait(80)
    w.said.clear()
    yield w
    _clean(w, problems)
    w.win.setProperty("newScreen", True)


def lines(w):
    return [(x.start_page, x.title, x.by_hand) for x in w.c.plan.sections[0].subsections]


def test_it_opens_on_the_working_screen_with_its_part(c):
    assert c.b._entry() is c.c and not c.b.partsVm.isOpen and c.win.property("workOn")
    f = _front(c)
    assert f["kind"] == "sec" and f["heading"] == "Goodwill" and "one chapter" in f["why"] and f["yes"] == "Go through its parts"
    rows = c.b.property("work").property("rows").rows
    assert [r["title"] for r in rows if r["head"]] == ["A chapter file"] and [r["title"] for r in rows[1:]] == ["Goodwill", "Exercises"]
    for name in ("workBarTable", "workAllParts", "workBad", "workNoun_chapters", "workStrip"):
        assert not c.shows(name), name
    assert c.shows("workNoun_parts") and c.shows("workNoun_pages")
    shot(c, "chapterfile")


def test_what_would_make_it_another_chapter_is_refused_and_said(c):
    plan = [(s.start_page, s.end_page, s.title, s.included) for s in c.c.plan.sections]
    for key, mod in ((K.Key_Right, NONE), (K.Key_Left, NONE), (K.Key_C, NONE), (K.Key_J, NONE), (K.Key_L, NONE), (K.Key_Left, SHIFT | CTRL),
                     (K.Key_Tab, NONE), (K.Key_T, CTRL), (K.Key_W, NONE), (K.Key_B, NONE), (K.Key_6, CTRL)):
        c.said.clear()
        c.key(key, mod)
        assert c.said and "chapter" in c.said[-1], key
        assert panel(c) == "" and _front(c)["kind"] == "sec" and not _front(c)["draft"], key
    c.fresh_enter()
    c.key(K.Key_Delete)
    assert [(s.start_page, s.end_page, s.title, s.included) for s in c.c.plan.sections] == plan and steps_of(c) == 0


def steps_of(c):
    return len(c.b._undo.get(c.c.uid, []))


def test_his_parts_his_yes_and_the_same_files_as_the_old_screens(c, tmp_path):
    before = hashlib.sha256(c.file.read_bytes()).hexdigest()
    c.key(K.Key_G)
    for _ in range(2):
        c.key(K.Key_Right)
    c.key(K.Key_P)                                         # page 3, from All pages
    assert panel(c) == "" and _front(c)["kind"] == "new" and _front(c)["page"] == 3
    c.key(K.Key_2)                                         # MCQs
    assert lines(c)[0][0] == 3 and lines(c)[0][2] and steps_of(c) == 1
    c.key(K.Key_Down)
    f = _front(c)
    assert f["kind"] == "part" and f["page"] == 6 and f["heading"].startswith("Does the part") and "only when you say yes" in f["why"]
    shot(c, "chapterfile_guess")
    c.fresh_enter()
    c.key(K.Key_Return)
    assert [(p, h) for p, _, h in lines(c)] == [(3, True), (6, True)] and steps_of(c) == 2 and _front(c)["kind"] == "sec"
    assert any(x["id"] == "exportParts" for x in _front(c)["extra"])
    c.key(K.Key_Z, CTRL)
    assert lines(c)[1][2] is False and _front(c)["page"] == 6
    c.key(K.Key_Y, CTRL)
    out = tmp_path / "Goodwill"
    c.key(K.Key_E, CTRL)
    assert panel(c) == "export" and c.b.exportVm.stage == "check"
    shot(c, "chapterfile_export")
    QTest.qWait(400)
    c.key(K.Key_Return)
    assert wait_until(lambda: not c.b.exporting and panel(c) == "done", 60), (panel(c), c.said)
    new = {p.name: [q.get_text() for q in pymupdf.open(p)] for p in sorted(out.glob("*.pdf"))}
    assert [len(v) for v in new.values()] == [2, 3, 3] and hashlib.sha256(c.file.read_bytes()).hexdigest() == before
    # the same three parts, exported by the old buttons
    (tmp_path / "old").mkdir()
    old = make_book(tmp_path / "old" / "Goodwill.pdf", ["Goodwill"], per=8, toc=False)
    o = Finds(settings_path=tmp_path / "o.json", check_updates=False, folder_opener=lambda f: None, chapter_maps_path=tmp_path / "m.json")
    try:
        o.addChapterFiles([str(old)])
        e = o._entries[-1]
        assert wait_until(lambda: ready(o, e) and not e.parts_running and o.partsVm.isOpen)     # (Review, as ever)
        o.partsVm.place(3, 0.0)
        o.partsVm.rename(o.settings.names()[1])
        o.partsVm.select(next(i for i, x in enumerate(e.plan.sections[0].subsections) if not x.by_hand))
        o.partsVm.keep()
        o.partsVm.close()
        ended = []
        o.exportFinished.connect(lambda t, ok: ended.append(ok))
        o.requestExport()
        assert wait_until(lambda: ended, 60) and ended == [True]
    finally:
        o.shutdown()
    assert {p.name: [q.get_text() for q in pymupdf.open(p)] for p in sorted((tmp_path / "old" / "Goodwill").glob("*.pdf"))} == new


def test_a_press_on_the_page_marks_a_part_and_esc_lets_it_go(c):
    c.b.property("work").goPlace(2, 0.0)
    assert _front(c)["kind"] == "new" and _front(c)["page"] == 2 and steps_of(c) == 0
    c.key(K.Key_Escape)
    assert _front(c)["kind"] == "sec" and len(lines(c)) == 1
    c.key(K.Key_P)
    c.key(K.Key_1)
    assert len(lines(c)) == 2 and steps_of(c) == 1
    c.fresh_enter()
    c.key(K.Key_Delete)                                    # not a part after all
    assert len(lines(c)) == 1


def test_f12_shows_the_old_screens_and_alt_up_the_book(c):
    c.key(K.Key_F12)
    assert not c.win.property("workOn") and c.shows("oldScreens") and not c.b.partsVm.isOpen
    c.key(K.Key_F12)
    assert c.win.property("workOn") and _front(c)["heading"] == "Goodwill"
    c.key(K.Key_Up, ALT)
    assert c.b._entry() is c.e and c.shows("workBarTable")


def test_every_guess_is_kept_in_one_go_and_one_undo_takes_it_back(c):
    s = c.c.plan.sections[0]
    s.subsections.insert(0, SubSection(4, 0.0, SubKind.OBJECTIVE, "MCQs", Certainty.SURE))
    c.b._refresh_plan()
    c.b.stateChanged.emit()
    QTest.qWait(60)
    extra = {x["id"]: x["text"] for x in _front(c)["extra"]}
    assert extra == {"keepAll": "Say yes to all 2 parts found"}
    c.b.property("work").extra("keepAll")
    QTest.qWait(40)
    assert [(p, h) for p, _, h in lines(c)] == [(4, True), (6, True)] and steps_of(c) == 1 and _front(c)["kind"] == "sec"
    assert [x["id"] for x in _front(c)["extra"]] == ["exportParts"]
    c.key(K.Key_Z, CTRL)
    assert [(p, h) for p, _, h in lines(c)] == [(4, False), (6, False)] and steps_of(c) == 0
