"""The six screen fixes of 2.28.0 (his "Yes, only the six", 2 Jan 2027). None touches how chapters and parts are found, how
PDFs are written or how his books are kept: what is tried here is what he sees, and that the rest stays as it was."""
import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402

from splitplus.quality.book import NeedsYou, RescanItem  # noqa: E402
from splitplus.ui.exportwords import NOTHING  # noqa: E402
from splitplus.ui.pagesfine import PagesFine, key_of  # noqa: E402
from splitplus.ui.pickparts import Picks, Table  # noqa: E402
from tests.test_export_check import book, Desk as ExportDesk, desk as export_desk  # noqa: E402,F401
from tests.test_picked_parts import col, state  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp  # noqa: E402,F401
from tests.test_work_pages_vm import desk, Desk  # noqa: E402,F401


# ---- 1: one column for one kind ------------------------------------------------------------------------------------
def with_two_names():
    """MCQs in two chapters, called "MCQ" in the second."""
    secs = book()
    x = next(x for x in secs[2].subsections if (x.short or x.title) == "MCQs")
    x.title = x.short = "MCQ"
    return secs, "MCQs", (0, 1)


def test_a_kind_called_otherwise_in_one_chapter_is_in_the_same_column(export_desk):  # noqa: F811
    secs, name, where = with_two_names()
    export_desk.add("Book", secs)
    x = export_desk.x
    x.open("")
    x.pick("picked")
    assert [c["text"] for c in x.pickCols if c["text"].startswith("MCQ")] == [name]
    col(x, name)
    rows = x.pickRows
    c = [k["text"] for k in x.pickCols].index(name)
    assert all(rows[i]["cells"][c]["on"] for i in where), "a chapter was left out without a word"


def part(chapter, kind, name, at, after=False, whole=False):
    from types import SimpleNamespace as N
    from splitplus.export.picked import AFTER, Part, WHOLE
    return Part((chapter * 10 + at, 0.0, WHOLE if whole else 0), "whole" if whole else (AFTER if after else "") + name.casefold(), name, after,
                (chapter * 10, 0.0), None, job=N(part_kind=kind))


def test_two_names_of_a_kind_in_one_chapter_keep_their_own_columns():
    a = [part(1, "MCQs", "MCQs", 1), part(1, "MCQs", "MCQs for practice", 2), part(2, "MCQs", "MCQs", 1)]
    t = Table(a)
    assert [t.name(c) for c in range(len(t.cols))] == ["Whole chapter", "MCQs", "MCQs for practice"]
    assert t.at(-1, 1) == [a[0], a[2]] and t.like(a[1]) == [a[1]]


def test_a_part_without_a_kind_goes_by_its_name_and_the_usual_name_wins():
    a = [part(1, "", "Notes", 1), part(1, "Exercises", "Exercise", 2), part(2, "", "Other parts", 1), part(2, "Exercises", "Exercises", 2),
         part(3, "Exercises", "Exercises", 2), part(9, "Exercises", "Exercises", 3, after=True)]
    t = Table(a)
    assert [t.name(c) for c in range(len(t.cols))] == ["Whole chapter", "Notes", "Exercises", "Other parts"]
    assert t.at(-1, 2) == [a[1], *a[3:5]] and t.like(a[1]) == [a[1], *a[3:5]] and t.like(a[5]) == [a[5]]      # after the chapters: apart, as before


# ---- 11: the folder says what is in it --------------------------------------------------------------------------------
def test_the_words_of_the_folder():
    a = [part(1, k, k, n) for n, k in enumerate(("Theory", "MCQs", "Exercises", "Answers"), start=1)] + [part(1, "", "x", 0, whole=True)]
    t = Table(a)
    assert t.folder_words([]) == "" and t.folder_words(a[:1]) == "Theory"
    assert t.folder_words([a[2], a[0]]) == "Theory and Exercises"                     # the order of the table, whatever was ticked first
    assert t.folder_words(a[:3]) == "Theory, MCQs and Exercises" and t.folder_words(a[:4]) == "Mixed"
    assert t.folder_words(a[4:]) == "Whole chapters" and t.folder_words([a[4], a[0]]) == "Whole chapters and Theory"
    assert Table([part(1, "k", "A very long name " * 6, 1)]).folder_words([part(1, "k", "A very long name " * 6, 1)]) == "Mixed"


def test_another_pick_goes_to_another_folder_and_nothing_is_written_over(export_desk):  # noqa: F811
    d, x = export_desk, export_desk.x
    d.add("Book", book())
    x.open("")
    x.pick("picked"), col(x, "MCQs")
    assert x.where["path"].endswith("Picked parts - MCQs")                             # said before anything is written
    assert d.write() == "done"
    mcqs = Path(x.where["path"])
    had = state(mcqs)
    x.open("")
    assert x.where["path"].endswith("Picked parts - MCQs (2)")                         # the same again: beside it, as always
    col(x, "MCQs"), col(x, "Answers")
    assert x.where["path"].endswith("Picked parts - Answers") and d.write() == "done"
    assert state(mcqs) == had and sorted(p.name for p in mcqs.parent.iterdir() if p.is_dir()) == ["Picked parts - Answers", "Picked parts - MCQs"]


def test_no_room_for_the_words_is_no_reason_to_refuse(export_desk, monkeypatch):  # noqa: F811
    from splitplus.export import naming
    d, x = export_desk, export_desk.x
    e = d.add("Book", book())
    x.open("")
    x.pick("picked"), col(x, "MCQs")
    real = type(d.b)._picked_in

    def tight(self, e_, o, there, name):
        if name != "Picked parts":
            raise naming.PathTooLong("no room")
        return real(self, e_, o, there, name)
    monkeypatch.setattr(type(d.b), "_picked_in", tight)
    keys = [p.key for p in d.b._parts_to_pick(e) if not p.whole][:1]
    assert d.b._picked_jobs(e, keys, False)[0].name == "Picked parts"


# ---- 5: "done" only when it is -----------------------------------------------------------------------------------------
def test_the_parts_are_done_only_when_the_search_is(make_backend, tmp_path):  # noqa: F811
    from tests.test_work_pages_vm import _book
    b = make_backend()
    e = _book(b, tmp_path / "book.pdf")
    t = b.partsTable
    t.e = e
    t._locked, t._cols, t._todo, t._left = "", ["x"], [], []
    t.pick.chapter = None
    assert t._main() == {"text": "The parts are done: go back", "what": "work"}
    e.parts_running = True
    assert t._main() == {"text": "Go back", "what": "work"}
    e.parts_running, e.parts_done = False, False
    assert t._main()["text"] == "Go back"


# ---- 8 and 9: a warning he turned down ------------------------------------------------------------------------------------
def test_it_is_fine_takes_the_line_off_the_list_and_take_back_brings_it_again(desk):  # noqa: F811
    d, vm, b = desk, desk.vm, desk.b
    vm.show("bad")
    before, n = d.book(), b.rescanCount
    assert n == 4 and all(d.row(f"again:{i}")["fine"] == "It's fine" for i in range(4))
    vm.rowFine("again:0")
    assert d.row("again:0")["list"] == 4 and d.row("again:0")["back"] == "Take back" and d.row("again:0")["fine"] == ""
    assert vm.againCount == 3 and b.rescanCount == 3 and vm.at == "again:1" and vm.front["page"] == 5     # the next one is in front
    assert d.book() == before and d.steps() == 0 and not d.e.unexported                                   # the book is not touched
    assert [r["text"] for r in vm.bad.rows if r["head"]][-1] == "Looked at by you, and fine (1)"
    vm.rowFine("again:0")                                                                                  # a second press: nothing more
    assert vm.againCount == 3
    vm.rowBack("again:0")
    assert d.row("again:0")["list"] == 1 and vm.againCount == 4 and d.book() == before


def test_the_last_line_and_the_buttons_of_the_others(desk):  # noqa: F811
    d, vm = desk, desk.vm
    vm.show("bad")
    for i in (3, 1, 0, 2):
        vm.rowFine(f"again:{i}")
    assert vm.againCount == 0 and d.b.rescanCount == 0 and vm.at == "again:2"
    assert not [r for r in vm.bad.rows if r["list"] == 1]
    vm.showList(4)
    assert vm.at == "again:0" and vm.nextList(1) is False and vm.nextList(-1)
    vm.rowDo("again:3")                                                       # "Enter" on such a line is Take back: never the copy left out
    assert d.row("again:3")["list"] == 1 and d.steps() == 0


def test_in_the_menu_of_the_line(desk):  # noqa: F811
    d, vm = desk, desk.vm
    vm.show("bad")
    assert d.texts(vm.rowMenu("again:2"))[:2] == ["Put in order", "It's fine"]
    vm.menuDo("pg:fine")
    assert d.row("again:2")["list"] == 4 and d.orders == []
    assert d.texts(vm.rowMenu("again:2"))[0] == "Take back" and "It's fine" not in d.texts(vm.rowMenu("fix:2:rotate:0"))


def test_only_the_same_warning_is_turned_down(desk):  # noqa: F811
    d, vm = desk, desk.vm
    vm.show("bad")
    vm.rowFine("again:0")
    d.e.report.rescan = [RescanItem(3, "3", "A dark shadow covers the top of this page.", "scan", (3,)), *d.e.report.rescan]
    d.b._refresh_plan()
    assert d.row("again:0")["list"] == 1 and "shadow" in d.row("again:0")["text"] and d.row("again:1")["list"] == 4


def test_one_answer_everywhere(desk):  # noqa: F811
    d, vm, b = desk, desk.vm, desk.b
    order = d.e.report.rescan[2]
    asked = NeedsYou(order.page, order.problem)
    d.e.page_doubts, d.e.page_asked = [asked], [asked]
    b._refresh_plan()
    vm.show("bad")
    b.dismissPageDoubt(0)                                                     # "Leave it", where the question is asked
    assert d.row("again:2")["list"] == 4 and b.rescanCount == 3
    b.undoEdit()                                                             # the question is back, and the warning with it
    assert d.e.page_doubts and d.row("again:2")["list"] == 1
    b.redoEdit()
    assert not d.e.page_doubts and d.row("again:2")["list"] == 4
    vm.rowBack("again:2")
    assert d.row("again:2")["list"] == 1 and not d.e.page_doubts
    b.undoEdit()
    n = d.steps()
    vm.rowFine("again:2")                                                     # the other way round: the question is answered too
    assert not d.e.page_doubts and d.row("again:2")["list"] == 4 and d.steps() == n + 1


def test_while_the_book_is_exported_a_question_is_not_answered(desk):  # noqa: F811
    d, vm = desk, desk.vm
    order = d.e.report.rescan[2]
    d.e.page_doubts = [NeedsYou(order.page, order.problem)]
    d.b._refresh_plan()
    vm.show("bad")
    d.b._export_uid = d.e.uid
    try:
        vm.rowFine("again:2")
        assert d.e.page_doubts and d.row("again:2")["list"] == 1 and "exported" in d.said[-1] and vm.at == "again:2"
    finally:
        d.b._export_uid = 0


def test_the_saved_list_and_the_export_leave_it_out(desk, tmp_path):  # noqa: F811
    d, vm, b = desk, desk.vm, desk.b
    vm.show("bad")
    vm.rowFine("again:0")
    saved = Path(b.exportRescanList(str(tmp_path / "list.csv"))).read_text(encoding="utf-8-sig")
    assert "cut off at the bottom" not in saved and "scanned twice" in saved and len(saved.splitlines()) == 4
    assert len(d.e.report.rescan) == 4                                        # the report itself is as it was
    line = b.exportVm._rescan_line(d.e)[0]
    assert line["text"].startswith("3 bad pages: 5, 7, 11")


# ---- kept for next time, in files of its own ------------------------------------------------------------------------------
class E:
    def __init__(self, **kw):
        from types import SimpleNamespace as N
        from splitplus.pageedits import PageEdits
        self.plan = N(fingerprint="123:abc", fixes=[], page_edits=PageEdits())
        self.uid, self.page_doubts, self.page_asked, self.quality_done, self.recalled, self.learned_turns = 1, [], [], True, None, {}
        self.report = N(rescan=[])
        vars(self).update(kw)


CUT = RescanItem(3, "3", "Text is cut off at the bottom of this page.", "scan", (3,))
ORDER = RescanItem(7, "8, 7", "Pages are in the wrong order.", "order", (6, 7), (7, 6))


def test_it_is_remembered(tmp_path):
    f = PagesFine(tmp_path / "open-fine")
    assert not f.is_fine(E(), CUT) and not (tmp_path / "open-fine").exists()   # nothing said: nothing written
    assert f.put(E(), [CUT, ORDER], True)
    again = PagesFine(tmp_path / "open-fine")
    assert again.is_fine(E(), CUT) and again.is_fine(E(), ORDER)
    assert again.put(E(), [CUT], False) and not PagesFine(tmp_path / "open-fine").is_fine(E(), CUT)
    assert [p.name for p in (tmp_path / "open-fine").iterdir()] == ["123-abc.json"]


def test_a_damaged_file_only_shows_the_warnings_again(tmp_path):
    (tmp_path / "123-abc.json").write_text('{"fine": [[3', encoding="utf-8")
    f = PagesFine(tmp_path)
    assert not f.is_fine(E(), CUT) and f.put(E(), [CUT], True) and PagesFine(tmp_path).is_fine(E(), CUT)


def test_a_held_file_is_never_written_over(tmp_path, monkeypatch):
    from splitplus.library import held
    PagesFine(tmp_path).put(E(), [CUT], True)
    was = (tmp_path / "123-abc.json").read_bytes()
    real = held.read_text

    def busy(*a, **k):
        raise held.Busy("held")
    monkeypatch.setattr(held, "read_text", busy)
    f = PagesFine(tmp_path)
    assert not f.is_fine(E(), CUT) and f.put(E(), [ORDER], True) is False and (tmp_path / "123-abc.json").read_bytes() == was
    monkeypatch.setattr(held, "read_text", real)
    f._held.clear()
    assert f.is_fine(E(), CUT)


def test_what_he_answered_before_this_version_counts_once(tmp_path):
    d = NeedsYou(ORDER.page, ORDER.problem)
    from types import SimpleNamespace as N
    e = E(page_asked=[d], report=N(rescan=[CUT, ORDER]))
    assert PagesFine(tmp_path).is_fine(e, ORDER) and not PagesFine(tmp_path).is_fine(e, CUT)
    f = PagesFine(tmp_path)
    assert f.put(e, [ORDER], False) and not f.is_fine(e, ORDER)                # "Take back" holds ...
    assert not PagesFine(tmp_path).is_fine(e, ORDER)                          # ... next time too
    assert json.loads((tmp_path / "123-abc.json").read_text(encoding="utf-8")) == {"fine": []}
    copy = RescanItem(7, "8", ORDER.problem, "copy", (6, 7))
    assert not PagesFine(tmp_path / "x").is_fine(E(page_asked=[d], report=N(rescan=[copy])), copy)
    assert not PagesFine(tmp_path / "x").is_fine(E(page_asked=[d], page_doubts=[d], report=N(rescan=[ORDER])), ORDER)
    assert key_of(ORDER)[0] == 7


def test_the_books_kept_open_know_nothing_of_it():
    """His saved books are as they were: no new field in them, so the version before reads them as it did."""
    from splitplus.ui import keepopen
    from splitplus.ui.books import BookEntry
    assert not any("fine" in k for k in keepopen.KEPT) and not any("fine" in k for k in vars(BookEntry("x", None)))


# ---- 12: no "nothing to know" while bad pages are left ----------------------------------------------------------------------
@pytest.mark.parametrize("fine", [False, True])
def test_the_result_says_what_is_left(export_desk, fine, monkeypatch):  # noqa: F811
    d, x = export_desk, export_desk.x
    e = d.add("Book", book())
    e.report.rescan = [CUT]
    if fine:
        d.b._fine.put(e, [CUT], True)
    d.b._refresh_plan()
    x.open("chapters")
    assert d.write() == "done"
    assert bool([1 for line in x.lines if line["key"] == "rescan"]) != fine
    monkeypatch.setattr(type(x), "_starts", lambda self, e_: (0, 0, 0))       # (all else looked at: only the bad page is left)
    said = [s["text"] for s in x._done_lines({"warnings": [], "not_saved": [], "status": "done", "uid": e.uid}, e)]
    assert (NOTHING in said) == fine and any("3" in s and s != NOTHING for s in said) != fine
    assert Picks().chosen([]) == []
