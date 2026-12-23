"""Four points of docs/REVIEW-2.14.md (his pick, 22 Dec 2026), each red on 2.14.3:
18 By chapter: two books of one name never overwrite each other's copy;
19 History / corrections held by another program are busy, not damaged, and lose nothing;
14 a guessed part line on a page he replaced by a rescan does not refuse the whole export;
15 an edit made while the book is exported says why nothing happened.
Made-up books only, all in tmp_path; nothing appears on screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import ctypes  # noqa: E402
import json  # noqa: E402

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QUrl  # noqa: E402

from splitplus.export import ExportOptions, Preset, export_book  # noqa: E402
from splitplus.library import Library, corrections, learned  # noqa: E402
from splitplus.library.chapters import (BookChapter, ChapterMap, MadeFiles, SplitBook,  # noqa: E402
                                        collect_chapter_folders)
from splitplus.models import Certainty, SubKind, SubSection  # noqa: E402
from splitplus.pageedits import PageEdits, Source  # noqa: E402
from splitplus.ui.settings import Settings  # noqa: E402
from tests.test_page_edits import make_book as numbered_book, plan_of, words  # noqa: E402
from tests.test_redo import _edits, _settled, book, whole  # noqa: E402,F401
from tests.test_ui_wiring import (_sure_book, make_backend, own_appdata, qapp, wait_until)  # noqa: E402,F401

windows = pytest.mark.skipif(os.name != "nt", reason="Windows file locks")


# ================================================================ 18

def _split(folder, fp, text, name="Accounts"):
    """A split book of one chapter, 'Accounts - Ch 1 - Ledger', holding `text`."""
    folder.mkdir(parents=True, exist_ok=True)
    pdf = folder / "Ch-01.pdf"
    pdf.write_bytes(text.encode())
    ch = BookChapter(name, fp, "ledger", 1, "Ledger", (pdf,), 1)
    return SplitBook(folder, name, fp, f"{name}.pdf", [ch])


class Shelf:
    """The chapter folders over several runs of Split+ (the record is opened afresh each time)."""

    def __init__(self, tmp):
        self.tmp, self.root = tmp, tmp / "chapters"
        self.map = ChapterMap("11A")
        self.cid = self.map.add_chapter("Ledger").id

    def run(self, *books):
        for b in books:
            for ch in b.chapters:
                self.map.confirm(ch, self.cid, b.chapters)
        res = collect_chapter_folders(self.map, books, self.root, made=MadeFiles.open(self.tmp / "made.json"))
        assert res.ok, res.message
        return res

    def texts(self):
        return {p.name: p.read_bytes().decode() for p in sorted(self.root.rglob("*.pdf"))}


ONE, TWO = "Accounts - Ch 01 - Ledger.pdf", "Accounts - Ch 01 - Ledger (2).pdf"


def test_18_a_second_book_of_that_name_does_not_take_the_first_ones_file(tmp_path):
    s = Shelf(tmp_path)
    s.run(_split(tmp_path / "a", "fpA", "book A"))
    s.run(_split(tmp_path / "b", "fpB", "book B"))
    assert s.texts() == {ONE: "book A", TWO: "book B"}


@pytest.mark.parametrize("changed", ["fpA", "fpB"])
def test_18_a_new_export_of_one_replaces_its_own_copy_only(tmp_path, changed):
    s = Shelf(tmp_path)
    s.run(_split(tmp_path / "a", "fpA", "book A"), _split(tmp_path / "b", "fpB", "book B"))
    assert s.texts() == {ONE: "book A", TWO: "book B"}
    want = {ONE: "book A", TWO: "book B"}
    for n in range(3):                                  # together, then alone, then together again
        folder, name = (tmp_path / "a", ONE) if changed == "fpA" else (tmp_path / "b", TWO)
        new = _split(folder, changed, f"{changed} again {n}")
        want[name] = f"{changed} again {n}"
        other = _split(tmp_path / "b", "fpB", want[TWO]) if changed == "fpA" else \
            _split(tmp_path / "a", "fpA", want[ONE])
        s.run(*([new] if n == 1 else [new, other]))
        assert s.texts() == want, n


def test_18_two_books_with_the_very_same_file_share_it_until_one_changes(tmp_path):
    s = Shelf(tmp_path)
    s.run(_split(tmp_path / "a", "fpA", "same"), _split(tmp_path / "b", "fpB", "same"))
    assert s.texts() == {ONE: "same"}
    s.run(_split(tmp_path / "a", "fpA", "A changed"))   # B still counts on the shared one
    assert sorted(s.texts().values()) == ["A changed", "same"]


def test_18_a_copy_whose_book_is_not_known_is_not_replaced(tmp_path):
    """Records from before this fix do not say which book a copy came from."""
    s = Shelf(tmp_path)
    s.run(_split(tmp_path / "a", "fpA", "book A"))
    rec = json.loads((tmp_path / "made.json").read_text("utf-8"))
    for v in rec["files"].values():
        v.pop("owners", None)
    (tmp_path / "made.json").write_text(json.dumps(rec), encoding="utf-8")
    s.run(_split(tmp_path / "b", "fpB", "book B"))
    assert s.texts() == {ONE: "book A", TWO: "book B"}


# ================================================================ 19

def _hold(path, share=0):
    """The file as another program holds it: share 0 = nobody may read it, 1 = reading only."""
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                              wintypes.DWORD, wintypes.HANDLE]
    handle = k.CreateFileW(str(path), 0x80000000, share, None, 3, 0x80, None)
    assert handle not in (None, wintypes.HANDLE(-1).value)
    open_ = [True]

    def let_go():
        if open_.pop() if open_ else False:
            k.CloseHandle(wintypes.HANDLE(handle))
    return let_go




def _add(lib, n):
    lib.record_split(f"D:/b{n}.pdf", f"D:/out{n}", n, fingerprint=f"fp{n}", signature=_signature())


def _signature():
    class _Sig:
        def to_dict(self):
            return {"pages": 3}
    return _Sig()


def _names(path):
    return [r.fingerprint for r in Library.open(path).records]


@pytest.fixture
def quick(monkeypatch):
    """No waiting for a file that is held for the whole test."""
    try:
        from splitplus.library import held
        monkeypatch.setattr(held, "TRIES", 1)
    except ImportError:
        pass


@windows
@pytest.mark.parametrize("count", [1, 3])
def test_19_history_held_at_the_start_keeps_every_entry(tmp_path, quick, count):
    path = tmp_path / "library.json"
    lib = Library.open(path)
    for n in range(count):
        _add(lib, n)
    let_go = _hold(path)
    try:
        again = Library.open(path)
    finally:
        let_go()
    _add(again, 9)
    want = [f"fp{n}" for n in range(count)] + ["fp9"]
    assert _names(path) == want and [r.fingerprint for r in again.records] == want
    assert not list(tmp_path.glob("*.corrupt-*")), "held is not damaged"


@windows
@pytest.mark.parametrize("share", [0, 1])
def test_19_a_split_recorded_while_history_is_held_is_there_the_next_time(tmp_path, quick, share):
    path = tmp_path / "library.json"
    lib = Library.open(path)
    _add(lib, 1)
    _add(lib, 2)
    let_go = _hold(path, share)
    try:
        _add(lib, 3)                                    # an export ends just now ...
        other = Library.open(path)                      # ... and Split+ is closed and started
        _add(other, 4)
    finally:
        let_go()
    assert _names(path) == ["fp1", "fp2", "fp3", "fp4"]
    lib3 = Library.open(path)
    _add(lib3, 5)
    assert _names(path) == ["fp1", "fp2", "fp3", "fp4", "fp5"], "and only once each"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["library.json", "library.json.bak"]


@windows
def test_19_removing_from_a_held_history_removes_nothing(tmp_path, quick):
    path = tmp_path / "library.json"
    lib = Library.open(path)
    _add(lib, 1)
    _add(lib, 2)
    let_go = _hold(path, 1)
    try:
        with pytest.raises(OSError):
            lib.forget(lib.records[0])
    finally:
        let_go()
    assert [r.fingerprint for r in lib.records] == ["fp1", "fp2"] == _names(path)


@windows
def test_19_the_window_says_so_and_history_comes_back_by_itself(make_backend, tmp_path, quick):  # noqa: F811
    path = tmp_path / "library.json"
    lib = Library.open(path)
    _add(lib, 1)
    _add(lib, 2)
    let_go = _hold(path)
    try:
        b = make_backend(library=Library.open(path))
        b.HISTORY_AGAIN_MS = 100
        said = []
        b.message.connect(said.append)
        assert wait_until(lambda: said, timeout=5), "nothing was said"
        assert "history" in said[0].lower() and "another program" in said[0]
        assert b.historyVm.count == 0
    finally:
        let_go()
    assert wait_until(lambda: b.historyVm.count == 2, timeout=20)
    assert len([s for s in said if "history" in s.lower()]) == 1


@windows
def test_19_a_hold_of_a_moment_is_not_worth_a_word(make_backend, tmp_path, quick):  # noqa: F811
    path = tmp_path / "library.json"
    _add(Library.open(path), 1)
    let_go = _hold(path)
    try:
        b = make_backend(library=Library.open(path))
        said = []
        b.message.connect(said.append)
        assert b.historyVm.count == 0
    finally:
        let_go()
    assert wait_until(lambda: b.historyVm.count == 1, timeout=20) and not said


def S(page):
    return corrections.Start(page)


def _rec(tmp_path, n, when):
    corrections.record("fp1", "Maths.pdf", 50, [S(1), S(10)], [S(1), S(10 + n)], base=tmp_path, when=when)


def _whens(tmp_path):
    return [s["when"] for s in corrections.load("fp1", tmp_path).get("sessions", [])]


@windows
@pytest.mark.parametrize("share", [0, 1])
def test_19_corrections_held_by_another_program_lose_nothing(tmp_path, quick, share):
    _rec(tmp_path, 1, "2026-12-01T10:00:00")
    _rec(tmp_path, 2, "2026-12-02T10:00:00")
    let_go = _hold(tmp_path / "fp1.json", share)
    try:
        _rec(tmp_path, 3, "2026-12-03T10:00:00")
    finally:
        let_go()
    want = ["2026-12-01T10:00:00", "2026-12-02T10:00:00", "2026-12-03T10:00:00"]
    assert _whens(tmp_path) == want
    assert [len(r["sessions"]) for r in corrections.all_records(tmp_path)] == [3]
    _rec(tmp_path, 4, "2026-12-04T10:00:00")
    assert _whens(tmp_path) == [*want, "2026-12-04T10:00:00"]
    assert [p.name for p in tmp_path.iterdir()] == ["fp1.json"]


@windows
def test_19_corrections_read_before_and_let_go_before_the_write(tmp_path, quick, monkeypatch):
    """Held only while it was read (the simulated case of the review): the old exports stay."""
    _rec(tmp_path, 1, "2026-12-01T10:00:00")
    let_go = _hold(tmp_path / "fp1.json")
    real = corrections.safewrite.atomic_write_bytes

    def write(*a, **k):
        let_go()
        return real(*a, **k)
    monkeypatch.setattr(corrections.safewrite, "atomic_write_bytes", write)
    try:
        _rec(tmp_path, 2, "2026-12-02T10:00:00")
    finally:
        let_go()
    assert _whens(tmp_path) == ["2026-12-01T10:00:00", "2026-12-02T10:00:00"]


def test_19_a_damaged_corrections_file_is_kept_aside(tmp_path):
    (tmp_path / "fp1.json").write_text("{cut sho", encoding="utf-8")
    _rec(tmp_path, 1, "2026-12-01T10:00:00")
    assert _whens(tmp_path) == ["2026-12-01T10:00:00"]
    (kept,) = tmp_path.glob("fp1.json.corrupt-*")
    assert kept.read_text("utf-8") == "{cut sho"


@windows
def test_19_his_earlier_fixes_that_cannot_be_read_are_said_not_skipped(tmp_path, quick):
    pdf = numbered_book(tmp_path / "Book.pdf")
    plan = plan_of(pdf)
    base = tmp_path / "c"
    corrections.record(plan.fingerprint, "Book", 10, corrections.starts_of(plan.sections), [S(1), S(4)], base=base)
    (rec,) = base.iterdir()
    let_go = _hold(rec)
    try:
        got = learned.apply_learned(plan, "Book", base=base)
    finally:
        let_go()
    assert [s.start_page for s in plan.sections] == [1, 6] and got.busy
    got = learned.apply_learned(plan, "Book", base=base)
    assert [s.start_page for s in plan.sections] == [1, 4] and not got.busy


# ================================================================ 14

def _parts_plan(pdf, *subs, replaced=3):
    """Chapter One (1-5) with these part lines, page 3 replaced by a rescan."""
    ed = PageEdits()
    rescan = numbered_book(pdf.parent / "rescan.pdf", 1, "RESCAN")
    ed.replaced[replaced] = Source(str(rescan), 1)
    plan = plan_of(pdf, ed)
    plan.sections[0].subsections = [SubSection(1, 0.0, SubKind.THEORY, "Theory"), *subs]
    return plan


def _parts_of(tmp_path):
    return {p.stem.split(" - ")[-1]: words(p) for p in sorted((tmp_path / "o").rglob("*.pdf"))
            if "One" in p.parent.name}


def _export(tmp_path, plan, pdf):
    return export_book(plan, pdf, tmp_path / "o", ExportOptions(preset=Preset.LOSSLESS, subsection_files=True))


def test_14_a_guess_part_way_down_a_rescanned_page_starts_with_the_page(tmp_path):
    pdf = numbered_book(tmp_path / "Book.pdf")
    plan = _parts_plan(pdf, SubSection(3, 0.4, SubKind.OBJECTIVE, "MCQs"))
    r = _export(tmp_path, plan, pdf)
    assert r.ok, r.message
    assert _parts_of(tmp_path) == {"Theory": ["BOOKPAGE 1", "BOOKPAGE 2"],
                                   "MCQs": ["RESCAN 1", "BOOKPAGE 4", "BOOKPAGE 5"]}
    assert any("page 3" in w and "MCQs" in w for w in r.warnings), r.warnings
    assert plan.sections[0].subsections[1].start_y == 0.4, "the plan itself is not changed"


def test_14_two_guesses_on_the_rescanned_page_no_page_lost_or_twice(tmp_path):
    pdf = numbered_book(tmp_path / "Book.pdf")
    plan = _parts_plan(pdf, SubSection(3, 0.3, SubKind.OBJECTIVE, "MCQs"), SubSection(3, 0.7, SubKind.EXERCISES, "Exercises"))
    r = _export(tmp_path, plan, pdf)
    assert r.ok, r.message
    got = _parts_of(tmp_path)
    assert [w for ws in got.values() for w in ws].count("RESCAN 1") == 1
    assert sorted(w for ws in got.values() for w in ws) == sorted(
        ["BOOKPAGE 1", "BOOKPAGE 2", "RESCAN 1", "BOOKPAGE 4", "BOOKPAGE 5"])


def test_14_a_line_he_drew_there_is_still_refused_and_a_guess_never_beats_it(tmp_path):
    pdf = numbered_book(tmp_path / "Book.pdf")
    his = SubSection(3, 0.4, SubKind.OBJECTIVE, "MCQs", by_hand=True)
    r = _export(tmp_path, _parts_plan(pdf, his), pdf)
    assert not r.ok and "replaced by your rescan" in r.message and not (tmp_path / "o" / "Book").exists()
    his.start_y = 0.0
    r = _export(tmp_path, _parts_plan(pdf, his, SubSection(3, 0.7, SubKind.EXERCISES, "Exercises")), pdf)
    assert r.ok, r.message
    assert _parts_of(tmp_path) == {"Theory": ["BOOKPAGE 1", "BOOKPAGE 2"],
                                   "MCQs": ["RESCAN 1", "BOOKPAGE 4", "BOOKPAGE 5"]}


def test_14_the_screen_says_it_when_the_page_is_replaced_and_exports(book):  # noqa: F811
    b, e, tmp_path = book
    e.plan.fixes, e.plan.suggestions, e.page_doubts = [], [], []
    e.plan.sections[0].subsections[1].start_y = 0.4             # the guess "MCQs", page 3
    e.plan.sections[0].subsections[1].certainty = e.plan.sections[3].certainty = Certainty.SURE     # nothing to ask
    b._refresh_plan()
    said, done = [], []
    b.message.connect(said.append)
    b.exportFinished.connect(lambda text, ok: done.append((text, ok)))
    rescan = numbered_book(tmp_path / "rescan.pdf", 1, "RESCAN")
    b.selectPage(3)
    b.replaceCurrentPage(QUrl.fromLocalFile(str(rescan)))
    assert "MCQs" in said[-1] and "top of" in said[-1], said
    assert wait_until(lambda: not e.turns_checking)             # the page's parts are looked for again
    if not any(x.start_page == 3 for x in e.plan.sections[0].subsections):
        e.plan.sections[0].subsections.append(SubSection(3, 0.4, SubKind.OBJECTIVE, "MCQs"))
        b._refresh_plan()
    b.exportAs(True)
    want = b._part_files_to_write(e, True)
    assert wait_until(lambda: done) and done[0][1], done
    assert want == 2 == len([p for p in tmp_path.rglob("*.pdf") if p.parent.name.startswith("Ch-01")])


def test_14_his_own_line_and_the_rescan_are_kept_apart_on_the_screen(book):  # noqa: F811
    b, e, tmp_path = book
    said = []
    b.message.connect(said.append)
    url = QUrl.fromLocalFile(str(numbered_book(tmp_path / "rescan.pdf", 1, "RESCAN")))
    b.partsVm.openFor(1)
    b.partsVm.place(6, 0.30)
    b.partsVm.close()
    assert any(x.by_hand and x.start_page == 6 and x.start_y > 0 for x in e.plan.sections[1].subsections)
    b.selectPage(6)
    b.replaceCurrentPage(url)
    assert not e.plan.page_edits.replaced and "part line" in said[-1], said
    b.selectPage(7)
    b.replaceCurrentPage(url)                                   # no line there: fine
    assert 7 in e.plan.page_edits.replaced
    b.partsVm.openFor(1)
    b.partsVm.place(7, 0.30)                                    # saved whole: the line goes to its top
    b.partsVm.close()
    assert [(x.start_page, x.start_y) for x in e.plan.sections[1].subsections if x.by_hand and x.start_page == 7] \
        == [(7, 0.0)]
    assert any("rescan" in x and "begins at its top" in x for x in said[-2:]), said


def test_14_a_guess_he_keeps_or_names_on_a_rescanned_page_still_exports(book):  # noqa: F811
    b, e, tmp_path = book
    url = QUrl.fromLocalFile(str(numbered_book(tmp_path / "rescan.pdf", 1, "RESCAN")))
    b.selectPage(3)
    b.replaceCurrentPage(url)
    ed, secs = b.partsVm, e.plan.sections
    for do in (ed.keep, lambda: ed.rename("Exercises")):
        g = secs[0].subsections[1]
        g.start_page, g.start_y, g.by_hand = 3, 0.4, False
        ed.openFor(0)
        ed.select(1)
        do()
        ed.close()
        g = e.plan.sections[0].subsections[1]
        assert g.by_hand and (g.start_page, g.start_y) == (3, 0.0)


# ================================================================ 15

def _more_edits(b, e):
    return [
        ("undo", b.undoEdit), ("redo", b.redoEdit),
        ("end later", lambda: (b.selectSection(0), b.nudgeEnd(1))),
        ("join before", lambda: (b.selectSection(1), b.mergeWithPrevious())),
        ("table used", lambda: b.use_chapter_table(e.plan.sections[:1])),
        ("table opened", b.chapterTableVm.open),
        ("parts plan opened", b.partsPlanVm.open),
        ("yes on a card", lambda: b.answerNeed(0, True)),
        ("analyse again, asked before", lambda: b.confirmReanalyse(e.uid)),
        ("review", lambda: b.partsVm.openFor(1)),
    ]


@windows
@pytest.mark.parametrize("save_while_held", [True, False])
def test_19_settings_held_at_the_start_are_never_replaced_by_the_usual_ones(tmp_path, quick, save_while_held):
    path = tmp_path / "settings.json"
    Settings(output_dir="D:/Out", subsection_files=True, welcome_seen=True).save(path)
    before = path.read_bytes()
    let_go = _hold(path)
    try:
        s = Settings.load(path)
        assert s.unread and s.welcome_seen and not s.reset_reason, "held is not new, and not damaged"
        s.dark = True                                           # what he changes meanwhile
        if save_while_held:
            with pytest.raises(OSError):
                s.save(path)
    finally:
        let_go()
    assert path.read_bytes() == before
    s.save(path)
    s = Settings.load(path)
    assert (s.output_dir, s.subsection_files, s.dark) == ("D:/Out", True, True)
    assert [p.name for p in tmp_path.iterdir()] == ["settings.json"]


@windows
def test_19_settings_that_cannot_be_read_when_saving_keep_what_others_wrote(tmp_path, quick):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"output_dir": "D:/Out", "from_a_newer_version": 1}), encoding="utf-8")
    s = Settings.load(path)
    let_go = _hold(path)
    try:
        with pytest.raises(OSError):
            s.save(path)
    finally:
        let_go()
    s.save(path)
    assert json.loads(path.read_text(encoding="utf-8"))["from_a_newer_version"] == 1


@windows
def test_19_the_window_gets_his_settings_back_by_itself(make_backend, tmp_path, quick):  # noqa: F811
    path = tmp_path / "settings.json"
    Settings(output_dir="D:/Out", welcome_seen=True).save(path)
    let_go = _hold(path)
    try:
        b = make_backend()
        b.HISTORY_AGAIN_MS = 100
        said, told = [], []
        b.message.connect(said.append)
        b.settingsChanged.connect(lambda: told.append(b.outputFolder))
        assert wait_until(lambda: said, timeout=5) and "settings" in said[0] and "another program" in said[0]
        b.setIndexFile(False)
        b.setBookmarks(False)
        assert len([x for x in said if "not be saved" in x]) == 1, said
    finally:
        let_go()
    assert wait_until(lambda: told and told[-1] == os.path.normpath("D:/Out"), timeout=20)
    assert wait_until(lambda: not b._settings_waits)
    s = Settings.load(path)
    assert (s.output_dir, s.index_file, s.bookmarks) == ("D:/Out", False, False)


@windows
def test_19_a_setting_changed_just_before_closing_is_saved(make_backend, tmp_path, quick):  # noqa: F811
    path = tmp_path / "settings.json"
    Settings(output_dir="D:/Out", welcome_seen=True).save(path)
    b = make_backend()
    let_go = _hold(path, 1)                                     # it may be read, but not written
    try:
        b.setIndexFile(False)
    finally:
        let_go()
    b.shutdown()
    assert not Settings.load(path).index_file


@windows
def test_19_a_held_record_of_chapter_copies_is_not_written_over(tmp_path, quick):
    path = tmp_path / "made.json"
    first = MadeFiles.open(path)
    first.add(tmp_path / "a.pdf", 1, "x", "book A")
    first.save()
    before = path.read_bytes()
    let_go = _hold(path)
    try:
        made = MadeFiles.open(path)
        made.add(tmp_path / "b.pdf", 2, "y", "book B")
    finally:
        let_go()
    made.save()
    assert path.read_bytes() == before


def test_15_every_edit_during_an_export_says_why_nothing_happened(book):  # noqa: F811
    b, e, tmp_path = book
    b.selectSection(1)
    b.renameSection("Renamed", "2")
    b.renameSection("Renamed twice", "2")
    b.undoEdit()                                                # something to undo and to redo
    said = []
    b.message.connect(said.append)
    b._export_uid = e.uid                                       # as while its files are written
    silent, count = [], 0
    try:
        for name, do in [*_more_edits(b, e), *_edits(b, e, tmp_path)]:      # undo, redo first: others may empty them
            before, said[:] = whole(b, e), []
            do()
            count += 1
            if whole(b, e) == before and not any("being exported" in s for s in said):
                silent.append((name, list(said)))
    finally:
        b._export_uid = 0
    assert count > 25 and not silent, silent


def test_15_a_screen_already_open_when_the_export_starts(book):  # noqa: F811
    b, e, tmp_path = book
    said = []
    b.message.connect(said.append)
    ed, table, plan = b.partsVm, b.chapterTableVm, b.partsPlanVm

    def refused(do):
        before, said[:] = whole(b, e), []
        b._export_uid = e.uid
        try:
            do()
        finally:
            b._export_uid = 0
        assert whole(b, e) == before and any("being exported" in s for s in said), said
    ed.openFor(1)
    refused(lambda: ed.place(6, 0.30))
    ed.place(6, 0.30)
    refused(ed.remove)
    refused(ed.throwAway)
    ed.close()
    table.open()
    refused(table.use)
    assert table.isOpen, "his table is not thrown away"
    table.close()
    plan.open()
    assert plan.isOpen
    refused(lambda: (plan._rows and plan.setCut(0, False), plan.done()))


def test_15_nothing_is_said_when_there_is_nothing_to_change(book):  # noqa: F811
    b, e, tmp_path = book
    said = []
    b.message.connect(said.append)
    b.selectSection(0)
    s = e.plan.sections[0]
    b._export_uid = e.uid
    try:
        b.renameSection(s.title, s.number or "")                # leaving the name box
        b.moveStartTo(s.start_page)
        b.moveEndTo(s.end_page)
        b.undoEdit()
    finally:
        b._export_uid = 0
    assert said == []
