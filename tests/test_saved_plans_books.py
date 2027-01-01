"""Many books in one app check with kept answers: one is always read afresh, and a book that failed
never passes by asking again. The helpers are in test_saved_plans.py.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from tests.test_saved_plans import Pipe, _files, _key, _status, _store, _text_book, pc
from tools import checks, savedplans, stamps

# ------------------------------------------------------------ many books: one is always read afresh

IDS = ("first", "second", "third")


@pytest.fixture
def books(tmp_path):
    for n in IDS:
        _text_book(tmp_path / "books" / f"{n}.pdf", word=n)

    def run(pipe, ids=IDS, reuse=True, saved=True, **over):
        return pc.run_books([_key(n) for n in ids], tmp_path / "books", tmp_path / "work", pipe,
                            saved=_store(tmp_path) if saved else None, reuse=reuse, log=lambda s: None, **over)
    return run


def _read(pipe) -> list[str]:
    return [n for what, n in pipe.calls if what == "chapters"]


def test_the_same_witness_lets_the_others_start_from_theirs(books):
    seen = []
    rows = books(Pipe(), each=lambda so_far: seen.append(len(so_far)))
    assert seen == [1, 2, 3] and not any("witness" in r or r.get("reused") for r in rows)
    pipe = Pipe()
    rows = books(pipe)
    assert [n for _, n in pipe.calls] == ["first"] * 3        # chapters, pages and parts of one book
    assert [r.get("witness") for r in rows] == ["same", None, None]
    assert [bool(r.get("reused")) for r in rows] == [False, True, True]
    assert pc.verdict(rows, True) == (True, [])
    json.dumps(rows)


def test_one_book_alone_is_always_read_afresh(books):
    books(Pipe())
    pipe = Pipe()
    rows = books(pipe, ids=("second",))
    assert _read(pipe) == ["second"] and rows[0]["witness"] == "same" and not rows[0].get("reused")


def test_the_witness_is_the_first_book_with_a_kept_answer(books):
    books(Pipe(), ids=("second", "third"))
    pipe = Pipe()
    rows = books(pipe)
    assert _read(pipe) == ["first", "second"]
    assert [r.get("witness") for r in rows] == [None, "same", None] and rows[2]["reused"] is True


def _other_title(pipe):
    find = pipe["analyze"]

    def analyze(*a, **k):
        plan = find(*a, **k)
        plan.sections[1].title += "?"
        return plan
    pipe["analyze"] = analyze


def _other_part(pipe):
    find = pipe["parts"]

    def parts(*a):
        plan = find(*a)
        next(s for s in plan.sections if s.subsections).subsections[1].start_y = 0.501
        return plan
    pipe["parts"] = parts


def _other_doubt(pipe):
    pipe["inspect"] = Pipe(doubts=(6,))["inspect"]


@pytest.mark.parametrize("change", [_other_title, _other_part, _other_doubt])
def test_a_witness_that_differs_makes_every_book_read_afresh(books, change):
    books(Pipe())
    pipe = Pipe()
    change(pipe)
    rows = books(pipe)
    assert _read(pipe) == list(IDS)
    assert rows[0]["witness"] == "different" and not any(r.get("reused") for r in rows)
    assert pc.SKIPPED not in {_status(r)["plan time target"] for r in rows}


@pytest.mark.parametrize("what", ["analyze", "inspect", "parts"])
def test_a_witness_that_gives_no_answer_makes_every_book_read_afresh(books, what):
    books(Pipe())
    pipe = Pipe()
    real = pipe[what]

    def crash(*a, **k):
        if Path(a[0]).stem == "first":
            raise RuntimeError("fell over")
        return real(*a, **k)
    pipe[what] = crash
    rows = books(pipe)
    assert rows[0]["errors"] or pc.FAIL in _status(rows[0]).values()
    assert not any(r.get("reused") for r in rows), [r.get("witness") for r in rows]
    assert _read(pipe)[-2:] == ["second", "third"]


def test_a_witness_whose_export_fails_still_makes_the_run_fail(books, tmp_path):
    """Its chapters, pages and parts were found as before, so the others may start from theirs; but the run
    is not READY, and the witness itself is not kept."""
    books(Pipe())
    pipe = Pipe()

    def export(plan, src, *a):
        if Path(src).stem == "first":
            raise RuntimeError("fell over")
        return export_book(plan, src, *a)
    pipe["export"] = export
    rows = books(pipe)
    assert rows[0]["errors"] and not pc.verdict(rows, True)[0]
    assert [p.stem for p in _files(tmp_path)] == ["second", "third"]


# the finders drift though the key stays the same (Windows reads otherwise, say)

def _drift(pipe, first=True) -> Pipe:
    """The first book's title is read otherwise (it still passes); the second's chapter is found on a wrong page."""
    find = pipe["analyze"]

    def analyze(path, *a, **k):
        plan = find(path, *a, **k)
        if first and Path(path).stem == "first":
            plan.sections[1].title += "?"
        if Path(path).stem == "second":
            plan.sections[1].end_page, plan.sections[2].start_page = 7, 8
        return plan
    pipe["analyze"] = analyze
    return pipe


def _second_fails(rows) -> bool:
    row = next(r for r in rows if r["id"] == "second")
    return _status(row)["chapter starts vs key"] == pc.FAIL and not pc.verdict(rows, True)[0]


def test_the_same_command_again_does_not_pass_a_book_that_failed(books):
    assert pc.verdict(books(Pipe()), True)[0]
    rows = books(_drift(Pipe()))
    assert rows[0]["witness"] == "different" and pc.FAIL not in _status(rows[0]).values() and _second_fails(rows)
    for _ in range(2):
        pipe = _drift(Pipe())
        rows = books(pipe)
        assert "second" in _read(pipe) and _second_fails(rows)


def test_a_book_that_failed_without_reuse_is_read_afresh_with_it(books):
    assert pc.verdict(books(Pipe()), True)[0]
    assert _second_fails(books(_drift(Pipe(), first=False), reuse=False))
    pipe = _drift(Pipe(), first=False)
    rows = books(pipe)
    assert rows[0]["witness"] == "same"
    assert "second" in _read(pipe) and _second_fails(rows)


def test_a_witness_that_differs_ends_the_answers_of_books_not_in_that_run_too(books, tmp_path):
    books(Pipe())
    assert books(_drift(Pipe()), ids=("first",))[0]["witness"] == "different"
    assert _files(tmp_path) == []
    pipe = _drift(Pipe())
    assert _second_fails(books(pipe)) and _read(pipe) == list(IDS)


def test_a_check_that_itself_falls_over_as_witness_is_no_witness(books, monkeypatch):
    books(Pipe())
    real = pc.run_book

    def run_book(book, *a, **k):
        if book["id"] == "first":
            raise MemoryError("out of memory")
        return real(book, *a, **k)
    monkeypatch.setattr(pc, "run_book", run_book)
    pipe = Pipe()
    rows = books(pipe)
    assert "out of memory" in rows[0]["errors"][0]
    assert _read(pipe) == ["second", "third"] and not any(r.get("reused") for r in rows)


def test_a_missing_book_is_no_witness(books, tmp_path):
    books(Pipe())
    (tmp_path / "books" / "first.pdf").unlink()
    pipe = Pipe()
    rows = books(pipe)
    assert "not found" in rows[0]["errors"][0]
    assert _read(pipe) == ["second"] and rows[1]["witness"] == "same" and rows[2]["reused"] is True


def test_without_reuse_or_a_store_every_book_is_read(books):
    books(Pipe())
    for over in ({"reuse": False}, {"saved": False}):
        pipe = Pipe()
        rows = books(pipe, **over)
        assert _read(pipe) == list(IDS) and not any("witness" in r or r.get("reused") for r in rows)


# ------------------------------------------------------------ the two commands

@pytest.mark.parametrize("args,want", [([], False), (["--reuse"], True)])
def test_the_app_check_reuses_only_when_told_to(tmp_path, monkeypatch, args, want):
    got = {}

    def run_books(books, root, work, pipe, saved=None, reuse=False, *a, **k):
        got.update(saved=saved, reuse=reuse)
        return []
    monkeypatch.setattr(pc, "run_books", run_books)
    monkeypatch.setattr(pc, "app_pipeline", lambda: {"real": True})
    monkeypatch.setattr(pc, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(pc.bench, "load_key", lambda: {"books": [_key()]})
    monkeypatch.setattr(pc.bench, "books_root", lambda: tmp_path)
    monkeypatch.setattr(savedplans, "SavedPlans", lambda *a, **k: "the store")
    assert pc.main(["--out", str(tmp_path / "out"), *args]) == 0
    assert got == {"saved": "the store", "reuse": want}


@pytest.mark.parametrize("args,want", [([], True), (["--all"], True), (["--fresh"], False), (["--fresh", "--all"], False)])
def test_the_checks_ask_for_reuse_unless_told_to_run_afresh(monkeypatch, args, want):
    ran = []

    def run(cmd, **k):
        ran.append([str(c) for c in cmd])
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(checks.subprocess, "run", run)
    monkeypatch.setattr(checks, "accuracy", lambda: True)
    monkeypatch.setattr(checks, "key", lambda *a: "k")
    monkeypatch.setattr(stamps, "passed_before", lambda *a, **k: None)
    monkeypatch.setattr(stamps, "record_pass", lambda *a, **k: None)
    assert checks.main(args) == 0
    (cmd,) = [c for c in ran if "tools.partbench" not in c]         # the app check; the parts check is the other
    assert "prodcheck.py" in " ".join(cmd) and ("--reuse" in cmd) is want
