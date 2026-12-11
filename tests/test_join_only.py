"""Join only as a tool of its own (2.7): his own name and folder for the joined PDF, and
several sets joined in one run ("Join sets in a folder…"). Every file is in tmp_path;
his files are checked unchanged by hash; nothing is ever written over a file."""
import hashlib
import os
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from pathlib import Path  # noqa: E402

import pymupdf  # noqa: E402
import pytest  # noqa: E402

from splitplus.library import joinparts, joinsets  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp, wait_until  # noqa: E402,F401


def _pdf(path: Path, texts: list[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    for t in texts:
        page = doc.new_page(width=420, height=595)
        page.insert_text((60, 100), t, fontsize=14)
        page.insert_text((60, 140), "Some words so the page is not blank, and long enough to be "
                                    "trusted as the page's own text: " + t, fontsize=8)
    doc.save(str(path))
    doc.close()
    return path


def _pages(name: str, n: int, start: int = 1) -> list[str]:
    return [f"{name} page {i}" for i in range(start, start + n)]


def _sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _count(p) -> int:
    with pymupdf.open(str(p)) as d:
        return d.page_count


# ---------------------------------------------------------------- names

@pytest.mark.parametrize("typed, name", [
    ("Accounts Book", "Accounts Book"),
    ("  Accounts Book.pdf ", "Accounts Book"),
    ("Book (Part 1 and 2)", "Book (Part 1 and 2)"),
    ("Économie - Ch 1", "Économie - Ch 1"),
])
def test_good_names_are_kept_as_typed(typed, name):
    assert joinsets.clean_name(typed) == (name, "")


@pytest.mark.parametrize("typed, words", [
    ("", "Type a name"),
    ("   ", "Type a name"),
    ("a/b", "cannot hold /"),
    ("..\\up", "cannot hold \\"),
    ("what?", "cannot hold ?"),
    ("C:book", "cannot hold :"),
    ("ends.", "end with a dot"),
    ("CON", "Windows keeps"),
    ("lpt1.backup", "Windows keeps"),
    ("x" * 151, "too long"),
])
def test_bad_names_are_refused_in_plain_words(typed, words):
    name, problem = joinsets.clean_name(typed)
    assert name == "" and words in problem


# ---------------------------------------------------------------- finding sets

def _library(tmp_path):
    top = tmp_path / "books"
    a1 = _pdf(top / "Accounts_P1.pdf", _pages("A1", 3))
    a2 = _pdf(top / "Accounts_P2.pdf", _pages("A2", 2))
    b1 = _pdf(top / "Economics Part 1.pdf", _pages("B1", 2))
    b2 = _pdf(top / "Economics Part 2.pdf", _pages("B2", 2))
    _pdf(top / "Maths_2.pdf", _pages("M2", 1))          # bare _2 / _4: different books, never a set
    _pdf(top / "Maths_4.pdf", _pages("M4", 1))
    _pdf(top / "Lonely_P1.pdf", _pages("L", 1))         # one part alone: not a set
    e1 = _pdf(top / "inner" / "English_P1.pdf", _pages("E1", 1))
    e2 = _pdf(top / "inner" / "English_P2.pdf", _pages("E2", 1))
    out = top / "Accounts - split"                       # a folder Split+ wrote chapter files into
    _pdf(out / "Chapter_P1.pdf", _pages("X", 1))
    _pdf(out / "Chapter_P2.pdf", _pages("Y", 1))
    (out / joinsets.MANIFEST).write_text("{}", encoding="utf-8")
    return top, (a1, a2), (b1, b2), (e1, e2)


def test_sets_in_a_folder_are_found_by_their_names_only(tmp_path):
    top, a, b, e = _library(tmp_path)
    found = joinsets.find_sets(top)
    assert [(s.name, [Path(p).name for p in s.paths]) for s in found] == [
        ("Accounts", [a[0].name, a[1].name]),
        ("Economics", [b[0].name, b[1].name]),
    ]
    assert not any(s.exists for s in found)
    deep = joinsets.find_sets(top, subfolders=True)
    names = [s.name for s in deep]
    assert names == ["Accounts", "Economics", "English"], "inner folder found; Split+'s output folder skipped"


def test_a_set_joined_before_is_marked(tmp_path):
    top, a, b, e = _library(tmp_path)
    _pdf(top / "Accounts.pdf", _pages("joined", 5))
    found = {s.name: s for s in joinsets.find_sets(top)}
    assert found["Accounts"].exists and not found["Economics"].exists


# ---------------------------------------------------------------- joining sets

def test_sets_are_joined_one_after_another_and_one_failure_stops_none(tmp_path):
    top, a, b, e = _library(tmp_path)
    broken1 = top / "Broken_P1.pdf"
    broken1.write_bytes(b"this is not a PDF")
    broken2 = _pdf(top / "Broken_P2.pdf", _pages("Z", 1))
    before = {p: _sha(p) for p in [*a, *b, broken1, broken2]}
    base = tmp_path / "work"
    jobs = [joinsets.SetJob([str(p) for p in a], "Accounts", str(top)),
            joinsets.SetJob([str(broken1), str(broken2)], "Broken", str(top)),
            joinsets.SetJob([str(p) for p in b], "Economics joined", str(top))]
    res = joinsets.run_sets(jobs, base)
    assert [r.status for r in res] == ["saved", "failed", "saved"]
    assert Path(res[0].saved) == top / "Accounts.pdf" and _count(res[0].saved) == 5
    assert Path(res[2].saved) == top / "Economics joined.pdf" and _count(res[2].saved) == 4
    assert "Broken_P1.pdf" in res[1].reason
    assert {p: _sha(p) for p in before} == before, "his files are only read"
    assert not base.exists() or not any(base.iterdir()), "no working copy left behind"
    text = joinsets.summary(res)
    assert text.startswith("2 of 3 joined PDFs saved.") and "Not joined: Broken" in text


def test_nothing_is_written_over_an_existing_file(tmp_path):
    top, a, b, e = _library(tmp_path)
    old = _pdf(top / "Accounts.pdf", _pages("his own", 1))
    sha = _sha(old)
    res = joinsets.run_sets([joinsets.SetJob([str(p) for p in a], "Accounts", str(top))], tmp_path / "w")
    assert res[0].status == "saved" and Path(res[0].saved).name == "Accounts (2).pdf"
    assert _sha(old) == sha
    assert "'Accounts.pdf' was there already" in joinsets.summary(res)


def test_a_page_scanned_twice_is_left_out_and_listed(tmp_path):
    top = tmp_path / "b"
    p1 = _pdf(top / "Book_P1.pdf", _pages("Book", 3))
    p2 = _pdf(top / "Book_P2.pdf", _pages("Book", 3, start=3))      # page 3 scanned again
    job = [joinsets.SetJob([str(p1), str(p2)], "Book", str(tmp_path / "out"))]
    res = joinsets.run_sets(job, tmp_path / "w", drop_repeats=True)
    assert res[0].left_out == ["file 2, page 1"] and _count(res[0].saved) == 5
    assert "left out: file 2, page 1" in joinsets.summary(res)
    res = joinsets.run_sets(job, tmp_path / "w", drop_repeats=False)
    assert res[0].left_out == [] and _count(res[0].saved) == 6


def test_stop_saves_nothing_half_made_and_keeps_what_was_saved(tmp_path, monkeypatch):
    top, a, b, e = _library(tmp_path)
    stop = threading.Event()
    real = joinparts.join_parts
    calls = []

    def join_then_stop(paths, out, **k):
        calls.append(out)
        if len(calls) == 2:          # Stop pressed while the second set is being joined
            stop.set()
        return real(paths, out, **k)

    monkeypatch.setattr(joinparts, "join_parts", join_then_stop)
    dest = tmp_path / "out"
    jobs = [joinsets.SetJob([str(p) for p in a], "Accounts", str(dest)),
            joinsets.SetJob([str(p) for p in b], "Economics", str(dest)),
            joinsets.SetJob([str(p) for p in e], "English", str(dest))]
    res = joinsets.run_sets(jobs, tmp_path / "w", cancel=stop.is_set)
    assert [r.status for r in res] == ["saved", "stopped", "stopped"]
    assert sorted(x.name for x in dest.iterdir()) == ["Accounts.pdf"], "nothing half-made under any name"
    assert not any((tmp_path / "w").iterdir()), "the stopped set's working copy is removed"
    assert "Stopped" in joinsets.summary(res)


def test_a_working_copy_a_listed_book_uses_is_kept(tmp_path):
    top, a, b, e = _library(tmp_path)
    base = tmp_path / "w"
    out = joinparts.cache_path_for([str(p) for p in a], [], base=base)
    joinparts.join_parts([str(p) for p in a], out)          # a joined book in his list uses this copy
    sha = _sha(out)
    res = joinsets.run_sets([joinsets.SetJob([str(p) for p in a], "Accounts", str(top))], base,
                            keep=[str(out)])
    assert res[0].status == "saved" and out.exists() and _sha(out) == sha
    assert _sha(res[0].saved) == sha, "the same files give the same joined PDF"


# ---------------------------------------------------------------- one set: name and folder

def _open(vm, paths):
    vm.open_paths([str(p) for p in paths])
    assert wait_until(lambda: not vm.busy)


def test_join_only_saves_under_his_name_in_his_folder(make_backend, tmp_path):
    top, a, b, e = _library(tmp_path)
    before = {p: _sha(p) for p in a}
    bk = make_backend()
    vm = bk.joinVm
    said, done = [], []
    bk.message.connect(said.append)
    vm.finished.connect(done.append)
    _open(vm, a)
    assert vm.saveName == "Accounts" and vm.saveFolderText.startswith("Beside the first file")
    vm.setSaveName("Accounts complete")
    dest = tmp_path / "elsewhere"
    vm.setSaveFolder(str(dest))
    assert vm.saveFolderText == str(dest) and vm.canSave
    vm.joinOnly()
    assert wait_until(lambda: done, timeout=60) and done == [True]
    assert (dest / "Accounts complete.pdf").is_file() and _count(dest / "Accounts complete.pdf") == 5
    assert not (top / "Accounts.pdf").exists(), "not beside the files when he chose a folder"
    assert said[-1] == f"Joined PDF saved: {dest / 'Accounts complete.pdf'}"
    assert {p: _sha(p) for p in a} == before


def test_a_bad_name_cannot_be_saved(make_backend, tmp_path):
    top, a, b, e = _library(tmp_path)
    bk = make_backend()
    vm = bk.joinVm
    _open(vm, a)
    vm.setSaveName("Accounts: full")
    assert not vm.canSave and "cannot hold :" in vm.nameProblem
    assert vm.canJoin, "Join and find chapters does not use the name"
    said = []
    bk.message.connect(said.append)
    vm.joinOnly()
    assert said and "cannot hold :" in said[-1] and not vm.busy
    assert sorted(x.name for x in top.glob("Accounts*.pdf")) == [a[0].name, a[1].name]
    vm.setSaveName("")
    assert not vm.canSave and "Type a name" in vm.nameProblem


def test_cancel_and_open_again_starts_from_the_suggestion(make_backend, tmp_path):
    top, a, b, e = _library(tmp_path)
    vm = make_backend().joinVm
    _open(vm, a)
    vm.setSaveName("Something else")
    vm.setSaveFolder(str(tmp_path / "x"))
    vm.close()                                       # Cancel
    _open(vm, a)
    assert vm.saveName == "Accounts" and vm.saveFolder == ""
    vm.setSaveFolder(str(tmp_path / "x"))
    vm.saveBeside()
    assert vm.saveFolder == "" and vm.saveFolderText.startswith("Beside the first file")


def test_the_suggested_name_follows_the_order_until_he_types(make_backend, tmp_path):
    top = tmp_path / "t"
    x = _pdf(top / "Notes one.pdf", _pages("X", 1))
    y = _pdf(top / "Other stuff.pdf", _pages("Y", 1))
    vm = make_backend().joinVm
    _open(vm, [x, y])
    assert vm.saveName == "Notes one (joined)"
    vm.move(0, 1)
    assert wait_until(lambda: not vm.busy) and vm.saveName == "Other stuff (joined)"
    vm.setSaveName("Mine")
    vm.move(0, 1)
    assert wait_until(lambda: not vm.busy) and vm.saveName == "Mine"


# ---------------------------------------------------------------- several sets: the screen's side

def _sets(bk, folder, sub=False):
    js = bk.joinSetsVm
    js.openFolder(str(folder))
    if sub:
        js.setSubfolders(True)
    assert wait_until(lambda: not js.busy)
    return js


def test_sets_window_lists_ticks_joins_and_sums_up(make_backend, tmp_path):
    top, a, b, e = _library(tmp_path)
    _pdf(top / "Economics.pdf", _pages("joined before", 4))
    bk = make_backend()
    opened = []
    bk._open_folder = opened.append
    js = _sets(bk, top)
    rows = js.sets.rows
    assert [r["name"] for r in rows] == ["Accounts", "Economics"]
    assert [r["ticked"] for r in rows] == [True, False], "a set joined before comes unticked"
    assert "is there already" in rows[1]["note"]
    assert js.tickedCount == 1 and js.canJoin
    js.setName(0, "Accounts full")
    done = []
    js.finished.connect(lambda: done.append(True))
    js.join()
    assert js.busy and bk.is_busy()
    assert wait_until(lambda: done, timeout=60)
    assert (top / "Accounts full.pdf").is_file()
    assert sorted(x.name for x in top.glob("Economics*")) == ["Economics Part 1.pdf", "Economics Part 2.pdf",
                                                              "Economics.pdf"], "unticked set not joined"
    rows = js.sets.rows
    assert rows[0]["status"] == "saved" and not rows[0]["ticked"], "done: a second Join makes no copy"
    assert js.summaryText.startswith("1 of 1 joined PDF saved.")
    assert not js.canJoin and opened == [str(top)]


def test_two_sets_with_one_name_into_one_folder_are_refused(make_backend, tmp_path):
    top, a, b, e = _library(tmp_path)
    js = _sets(make_backend(), top)
    js.setName(1, "Accounts")
    assert js.canJoin, "beside each set: different folders, no clash"
    js.setSaveFolder(str(tmp_path / "all"))
    assert not js.canJoin and "same name" in js.problem
    js.setName(1, "Economics")
    js.setName(0, "bad|name")
    assert not js.canJoin and js.problem.startswith("Set 1:")


def test_no_sets_says_what_a_set_is(make_backend, tmp_path):
    folder = tmp_path / "empty"
    _pdf(folder / "One.pdf", _pages("O", 1))
    js = _sets(make_backend(), folder)
    assert js.setCount == 0 and "_P1, _P2" in js.emptyText and not js.canJoin


def test_one_join_at_a_time(make_backend, tmp_path, monkeypatch):
    """Both kinds of join use Split+'s working folder; a clean-up of one must never take the
    other's working copy, so they never run together."""
    top, a, b, e = _library(tmp_path)
    bk = make_backend()
    gate, started = threading.Event(), threading.Event()
    real = joinparts.join_parts

    def held(*a_, **k):
        started.set()
        gate.wait(10)
        return real(*a_, **k)

    monkeypatch.setattr(joinparts, "join_parts", held)
    js = _sets(bk, top)
    _open(bk.joinVm, b)
    done = []
    js.finished.connect(lambda: done.append(True))
    js.join()
    assert wait_until(started.is_set)
    said = []
    bk.message.connect(said.append)
    bk.joinVm.joinOnly()
    assert said and "being joined" in said[-1] and not bk.joinVm.busy
    assert bk.joined_in_use() and bk.joined_in_use()[-1] == js.working_path, "its working copy is kept"
    gate.set()
    assert wait_until(lambda: done, timeout=60)
    assert js.working_path == ""


def test_stop_in_the_sets_window(make_backend, tmp_path, monkeypatch):
    top, a, b, e = _library(tmp_path)
    bk = make_backend()
    gate, started = threading.Event(), threading.Event()
    real = joinparts.join_parts

    def held(*a_, **k):
        started.set()
        gate.wait(10)
        return real(*a_, **k)

    monkeypatch.setattr(joinparts, "join_parts", held)
    js = _sets(bk, top)
    js.tickAll(True)
    done = []
    js.finished.connect(lambda: done.append(True))
    js.join()
    assert wait_until(started.is_set) and js.canStop
    js.stop()
    assert not js.canStop
    gate.set()
    assert wait_until(lambda: done, timeout=60)
    assert not list(top.glob("Accounts.pdf")) and not list(top.glob("Economics.pdf"))
    assert [r["status"] for r in js.sets.rows] == ["not joined (stopped)"] * 2
    assert "Stopped" in js.summaryText and not js.busy
