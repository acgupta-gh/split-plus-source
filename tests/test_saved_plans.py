"""The app check may start from answers it kept earlier (tools/savedplans.py), but only where that is
safe. The danger is a check wrongly skipped, so most of these tests are about refusing to reuse.
Small made-up books only.
"""
from __future__ import annotations

import ast
import copy
import dataclasses
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf  # noqa: E402
import pytest  # noqa: E402

from splitplus.export import export_book  # noqa: E402
from splitplus.models import (BookMode, BookPlan, Certainty, FixKind, ListedChapter, PageFix, Section,  # noqa: E402
                              SectionKind, SubKind, SubSection, Suggestion)
from splitplus.pageedits import PageEdits, Source  # noqa: E402
from tools import checks, savedplans, stamps  # noqa: E402
from tools.savedplans import Found, SavedPlans, finder_files, finder_key, same  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("prodcheck_for_saved_plans", ROOT / "tools" / "prodcheck.py")
pc = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = pc
_spec.loader.exec_module(pc)

CHAPTERS = [(3, "Chapter One"), (7, "Chapter Two"), (11, "Chapter Three")]
SHA = "a" * 64


# ------------------------------------------------------------ what the finders can reach

def test_the_export_is_not_among_the_finders_files_and_everything_they_use_is():
    names = {p.relative_to(ROOT).as_posix() for p in finder_files()}
    assert not [n for n in names if n.startswith("splitplus/export/")]
    for folder, used in {"engine": "__init__ evidence pages parts plan polish ranges text", "ocr": "__init__ types windows",
                         "quality": "__init__ audit book clean decide measure numbers page scan",
                         "subsections": "__init__ apart finder headings pagelines"}.items():
        want = {f"splitplus/{folder}/{m}.py" for m in used.split()}
        assert want <= names, f"{folder}: {sorted(want - names)}"
    assert {"splitplus/models.py", "splitplus/pagecopy.py", "splitplus/pageedits.py", "splitplus/fingerprint.py",
            "splitplus/ui/analysis.py", "splitplus/ui/backend_common.py", "splitplus/library/openbooks.py",
            "tools/prodcheck.py", "tools/savedplans.py", "requirements.txt"} <= names


def test_every_file_the_finders_really_load_counts(tmp_path):
    """Not worked out from the imports but seen: the three are run on a book in a fresh Python."""
    src = _text_book(tmp_path / "Book.pdf")
    code = ("import sys\nfrom pathlib import Path\n"
            "def main():\n"
            "    from splitplus.ui.analysis import get_analyzer\n"
            "    from splitplus.quality import inspect_book\n"
            "    from splitplus.subsections import find_subsections\n"
            "    analyze, real = get_analyzer()\n"
            "    assert real\n"
            "    plan = analyze(sys.argv[1], None, None, lambda: False)\n"
            "    inspect_book(sys.argv[1], None, None)\n"
            "    find_subsections(sys.argv[1], plan)\n"
            "    for name, m in list(sys.modules.items()):\n"
            "        if name.split('.')[0] == 'splitplus' and getattr(m, '__file__', None):\n"
            "            print('USED', Path(m.__file__).resolve())\n"
            "if __name__ == '__main__':\n    main()\n")
    script = tmp_path / "run_finders.py"
    script.write_text(code, encoding="utf-8")
    r = subprocess.run([sys.executable, str(script), str(src)], cwd=str(ROOT), capture_output=True, text=True,
                       encoding="utf-8", timeout=240, env={**os.environ, "PYTHONPATH": str(ROOT)})
    assert r.returncode == 0, r.stderr[-2000:]
    used = {Path(line[5:]) for line in r.stdout.splitlines() if line.startswith("USED ")}
    assert len(used) > 15
    # a file of nothing but its description does nothing: it need not count until something is written in it
    lost = [str(p) for p in used - {f.resolve() for f in finder_files()}
            if any(not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))
                   for n in ast.parse(p.read_bytes()).body)]
    assert not lost, sorted(lost)


@pytest.fixture
def root(tmp_path, monkeypatch):
    """A made-up project of the same shape, small enough to edit."""
    class Root(type(Path())):
        write = None
    r = Root(tmp_path / "project")

    def write(name, text):
        p = r / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    for name in ("", "engine/", "quality/", "subsections/", "ui/", "library/", "export/"):
        write(f"splitplus/{name}__init__.py", "")
    write("tools/__init__.py", "")
    write("splitplus/models.py", "A = 1\n")
    write("splitplus/appinfo.py", "VERSION = '1.0.0'\nNAME = 'x'\n")
    write("splitplus/engine/__init__.py", "from .plan import find\n")
    write("splitplus/engine/plan.py", "from ..models import A\nfrom .. import appinfo\ndef find(): return A\n")
    write("splitplus/engine/words.json", "{}")
    write("splitplus/quality/__init__.py", "from .page import look\n")
    write("splitplus/quality/page.py", "def look(): return 1\n")
    write("splitplus/subsections/__init__.py", "def find_subsections(): return 1\n")
    write("splitplus/ui/analysis.py", "def get():\n    from splitplus.engine import find\n    return find\n")
    write("splitplus/ui/backend_common.py", "from ..export import pages\n")
    write("splitplus/library/openbooks.py", "from ..export import pages\n")
    write("splitplus/export/pages.py", "B = 1\n")
    write("tools/prodcheck.py", "from splitplus.export import pages\n")
    write("tools/savedplans.py", "C = 1\n")
    write("requirements.txt", "one==1\n")
    monkeypatch.setattr(stamps, "libraries", lambda: "one 1")
    r.write = write
    return r


@pytest.fixture
def key_after(root):
    before = finder_key(root)

    def change(name, text=None):
        p = root / name
        root.write(name, p.read_text(encoding="utf-8") + "# changed\n" if text is None else text)
        return finder_key(root) != before
    return change


@pytest.mark.parametrize("name", [
    "splitplus/engine/plan.py", "splitplus/models.py", "splitplus/engine/words.json", "splitplus/quality/page.py",
    "splitplus/subsections/__init__.py", "splitplus/ui/analysis.py", "splitplus/ui/backend_common.py",
    "splitplus/library/openbooks.py", "tools/prodcheck.py", "tools/savedplans.py", "requirements.txt"])
def test_a_changed_finder_file_gives_another_key(key_after, name):
    assert key_after(name)


def test_a_changed_export_file_or_release_number_gives_the_same_key(key_after):
    assert not key_after("splitplus/export/pages.py")
    assert not key_after("splitplus/export/new.py", "D = 1\n")
    assert not key_after("splitplus/appinfo.py", "VERSION = '2.0.0'\nNAME = 'x'\n")
    assert key_after("splitplus/appinfo.py", "VERSION = '2.0.0'\nNAME = 'y'\n")


def test_an_export_file_counts_from_the_day_a_finder_uses_it(root):
    root.write("splitplus/engine/plan.py", "def find():\n    from ..export.pages import B\n    return B\n")
    assert root / "splitplus" / "export" / "pages.py" in finder_files(root)
    before = finder_key(root)
    root.write("splitplus/export/pages.py", "B = 2\n")
    assert finder_key(root) != before


def test_another_library_windows_or_reading_language_gives_another_key(root, monkeypatch):
    import winreg

    from splitplus import ocr
    keys = [finder_key(root)]
    assert finder_key(root) == keys[0]
    monkeypatch.setattr(stamps, "libraries", lambda: "one 2")
    keys.append(finder_key(root))
    monkeypatch.setattr(ocr, "engine_language", lambda: "xx-XX")
    keys.append(finder_key(root))

    def none():
        raise ocr.OcrUnavailable("no language")
    monkeypatch.setattr(ocr, "engine_language", none)
    keys.append(finder_key(root))
    monkeypatch.setattr(winreg, "QueryValueEx", lambda k, name: ("12345", 1))
    keys.append(finder_key(root))
    assert len(set(keys)) == len(keys)


# ------------------------------------------------------------ one answer, kept and read back

def _full_plan(path="C:/one/Book.pdf") -> BookPlan:
    """Every field of every record holds something else than it does when nothing is said."""
    sub = SubSection(4, 0.123456789012345, SubKind.OBJECTIVE, "Objective", Certainty.CHECK, "small print", "MCQs", True,
                     False, "MCQs", "x", True, "OBJECTIVE TYPE")
    s = Section(3, 6, SectionKind.APPENDIX, "Café — १", "II", Certainty.CHECK, "in doubt", "contents", 1, False,
                1 / 3, 0.7, [sub], "Part B", True, [[4, 0.25]], False, "y", True, [[5, 0.5]], ["MCQs"], back=True, end_said=True, start_said=True,
                none_of=["Case-Based"])
    edits = PageEdits(orders=[(5, 4)], replaced={6: Source("new.pdf", 2, 90)}, inserted={7: [Source("a.png")]},
                      before={3: [Source("b.png")]}, tilt={8: -1.25})
    return BookPlan(path, "10:ab", 14, BookMode.SAMPLE_PAPERS, [s, Section(7, 14)],
                    [PageFix(9, FixKind.ROTATE, 270, "sideways", False), PageFix(13, FixKind.DROP_BLANK)], ["a note"], True,
                    [Suggestion(None, "Lost", "sample_paper", "no page", "contents")],
                    [ListedChapter("3", "Listed", "3.1 - 3.42", 3, 42)], "two chapters short", [2, 9],
                    "No reading language", [5], edits, {"MCQs": {"name": "Quiz", "cut": False}})


def _found(path="C:/one/Book.pdf") -> Found:
    plan = _full_plan(path)
    parts = copy.deepcopy(plan)
    parts.sections[1].subsections = [SubSection(8, 0.5, SubKind.ANSWERS, "Answers")]
    parts.parts_unread = [5, 12]
    return Found(plan=plan, doubts=[4, 11], quality={"fixes": {"rotate": 1}, "needs_you_pages": 2}, parts=parts)


def _store(tmp_path, key="k", now=None) -> SavedPlans:
    return SavedPlans(tmp_path / "plans", key, now or (lambda: key))


def _files(tmp_path):
    return sorted(p for p in (tmp_path / "plans").rglob("*") if p.is_file()) if (tmp_path / "plans").exists() else []


@pytest.fixture
def kept(tmp_path):
    store, found = _store(tmp_path), _found()
    assert store.save("one", SHA, found) is True
    return store, found


def test_the_full_plan_leaves_no_field_as_it_is_by_default():
    """So that a field added to a record later cannot be forgotten by the test below."""
    def look(o):
        for f in dataclasses.fields(o):
            v = getattr(o, f.name)
            if f.default is not dataclasses.MISSING:
                assert v != f.default, f"{type(o).__name__}.{f.name}"
            elif f.default_factory is not dataclasses.MISSING:
                assert v != f.default_factory(), f"{type(o).__name__}.{f.name}"
    plan = _full_plan()
    for o in (plan, plan.sections[0], plan.sections[0].subsections[0], plan.fixes[0], plan.page_edits,
              plan.page_edits.replaced[6], plan.listed[0]):
        look(o)


def test_every_field_comes_back_and_the_pdf_is_the_one_asked_for(kept):
    store, found = kept
    got = store.load("one", SHA, "D:/two/Copy.pdf")
    assert got.plan.pdf_path == got.parts.pdf_path == str(Path("D:/two/Copy.pdf")) or \
        got.plan.pdf_path == got.parts.pdf_path == "D:/two/Copy.pdf"
    for a, b in ((got.plan, found.plan), (got.parts, found.parts)):
        for f in dataclasses.fields(BookPlan):
            if f.name != "pdf_path":
                assert getattr(a, f.name) == getattr(b, f.name), f.name
    s, sub = got.plan.sections[0], got.plan.sections[0].subsections[0]
    assert (s.start_y, s.end_y, sub.start_y) == (1 / 3, 0.7, 0.123456789012345)
    assert s.certainty is Certainty.CHECK and sub.certainty is Certainty.CHECK and s.kind is SectionKind.APPENDIX
    assert (got.plan.unread, got.plan.unread_why, got.plan.mismatch) == ([2, 9], "No reading language", "two chapters short")
    assert got.plan.listed == [ListedChapter("3", "Listed", "3.1 - 3.42", 3, 42)] and got.parts.parts_unread == [5, 12]
    assert (got.doubts, got.quality) == (found.doubts, found.quality)
    assert same(got, found)


def test_what_is_given_back_is_nobodys_to_spoil(kept):
    store, _ = kept
    store.load("one", SHA, "x.pdf").plan.sections.clear()
    assert store.load("one", SHA, "x.pdf").plan.sections


def test_nothing_kept_is_nothing_found(tmp_path, kept):
    store, _ = kept
    assert store.load("two", SHA, "x.pdf") is None
    assert SavedPlans(tmp_path / "nowhere", "k", lambda: "k").load("one", SHA, "x.pdf") is None


def test_another_code_or_another_pdf_is_refused(tmp_path, kept):
    store, _ = kept
    assert _store(tmp_path, "other").load("one", SHA, "x.pdf") is None
    assert store.load("one", "b" * 64, "x.pdf") is None
    assert store.load("one", "", "x.pdf") is None
    assert store.load("one", SHA, "x.pdf") is not None


def test_too_old_or_from_the_future_is_refused(kept):
    store, _ = kept
    now, limit = time.time(), savedplans.MAX_DAYS * 86400
    assert store.load("one", SHA, "x.pdf", now=now + limit - 3600) is not None
    assert store.load("one", SHA, "x.pdf", now=now + limit + 3600) is None
    assert store.load("one", SHA, "x.pdf", now=now - 3600) is None


@pytest.mark.parametrize("spoil", [
    lambda b: b"", lambda b: b[:len(b) // 2], lambda b: b"[]", lambda b: b"null", lambda b: b"{}", lambda b: b"3",
    lambda b: b"\xff\xfe\x00garbage", lambda b: b"\0" * len(b)],
    ids=["empty", "half", "list", "null", "no fields", "number", "bytes", "zeros"])
def test_a_damaged_file_is_refused_not_raised(tmp_path, kept, spoil):
    store, _ = kept
    (path,) = _files(tmp_path)
    path.write_bytes(spoil(path.read_bytes()))
    assert store.load("one", SHA, "x.pdf") is None


def test_any_piece_taken_out_or_of_another_kind_is_refused(tmp_path, kept):
    store, _ = kept
    (path,) = _files(tmp_path)
    good = json.loads(path.read_text(encoding="utf-8"))
    for name in good:
        for bad in ({k: v for k, v in good.items() if k != name}, {**good, name: None}, {**good, name: "?"}):
            path.write_text(json.dumps(bad), encoding="utf-8")
            assert store.load("one", SHA, "x.pdf") is None, name
    path.write_text(json.dumps(good), encoding="utf-8")
    assert store.load("one", SHA, "x.pdf") is not None


def test_a_folder_in_the_files_place_is_refused(tmp_path, kept):
    store, _ = kept
    (path,) = _files(tmp_path)
    path.unlink()
    path.mkdir()
    assert store.load("one", SHA, "x.pdf") is None


# ------------------------------------------------------------ keeping

def test_nothing_is_kept_when_the_code_was_edited_meanwhile(tmp_path):
    now = ["k"]
    store = SavedPlans(tmp_path / "plans", key_now=lambda: now[0])
    assert store.key == "k"
    now[0] = "edited"
    assert store.save("one", SHA, _found()) is False
    assert store.key == "k" and _files(tmp_path) == []


def test_nothing_is_kept_when_the_code_cannot_be_read_just_then(tmp_path):
    def half_typed():
        raise SyntaxError("a finder file half typed")
    assert _store(tmp_path, "k", half_typed).save("one", SHA, _found()) is False
    assert _files(tmp_path) == []


def test_forgetting_one_answer_or_all_of_them(tmp_path):
    store = _store(tmp_path)
    store.forget()
    store.forget("one")                               # nothing there yet: nothing to do
    for n in ("one", "two", "three"):
        assert store.save(n, SHA, _found())
    store.forget("two")
    assert [store.load(n, SHA, "x.pdf") is None for n in ("one", "two", "three")] == [False, True, False]
    store.forget()
    assert _files(tmp_path) == []


def test_an_answer_that_cannot_be_taken_away_is_said(kept, monkeypatch):
    store, _ = kept

    def held(*a, **k):
        raise PermissionError("held by another program")
    monkeypatch.setattr(Path, "unlink", held)
    for name in ("one", ""):
        with pytest.raises(PermissionError):
            store.forget(name)


def test_an_edit_meanwhile_leaves_the_earlier_answer_alone(tmp_path, kept):
    before = [p.read_bytes() for p in _files(tmp_path)]
    assert _store(tmp_path, "k", lambda: "edited").save("one", SHA, _found()) is False
    assert [p.read_bytes() for p in _files(tmp_path)] == before


@pytest.mark.parametrize("which", ["plan", "parts"])
def test_an_answer_that_does_not_come_back_the_same_is_not_kept(tmp_path, monkeypatch, which):
    """As a record that lost a field would: the pages that could not be read are gone on reading back."""
    real, turn = savedplans.unpack, []

    def forgetful(o):
        got = real(o)
        if isinstance(got, BookPlan):
            turn.append(1)
            if len(turn) % 2 == (1 if which == "plan" else 0):
                got.unread = []
        return got
    monkeypatch.setattr(savedplans, "unpack", forgetful)
    store = _store(tmp_path)
    assert store.save("one", SHA, _found()) is False
    monkeypatch.setattr(savedplans, "unpack", real)
    assert turn and store.load("one", SHA, "x.pdf") is None and _files(tmp_path) == []


def test_what_cannot_be_written_is_not_kept(tmp_path):
    found = _found()
    found.plan.notes.append(object())
    assert _store(tmp_path).save("one", SHA, found) is False
    assert _files(tmp_path) == []


def test_a_write_that_fails_leaves_the_earlier_answer_and_no_scraps(tmp_path, monkeypatch, kept):
    store, found = kept
    before = _files(tmp_path)

    def held(*a, **k):
        raise PermissionError("held by another program")
    other = _found()
    other.plan.notes.append("newer")
    with monkeypatch.context() as m:
        m.setattr(os, "replace", held)
        m.setattr(Path, "replace", held)
        assert store.save("one", SHA, other) is False
    assert _files(tmp_path) == before and same(store.load("one", SHA, "x.pdf"), found)


# ------------------------------------------------------------ the same answer or not

def test_the_same_answer_at_another_place_is_the_same():
    assert same(_found("C:/one/Book.pdf"), _found("D:/two/Copy.pdf"))


def test_how_long_the_reading_took_is_no_difference():
    """28 Dec 2026: "Windows OCR read 344 pages in 45 s." made every witness differ, so nothing was ever reused."""
    a, b, c = _found(), _found(), _found()
    for f, note in ((a, "read 344 pages in 45 s."), (b, "read 344 pages in 32 s."), (c, "read 343 pages in 45 s.")):
        f.plan.notes = [note]
    assert same(a, b)
    assert savedplans.differences(a, c) == ["plan.notes[0]: 'read 344 pages in some s.' -> 'read 343 pages in some s.'"]


def _changes():
    def on(name, do):
        return pytest.param(do, id=name)
    return [
        on("title", lambda f: setattr(f.plan.sections[0], "title", "Cafe")),
        on("start", lambda f: setattr(f.plan.sections[1], "start_page", 8)),
        on("certainty", lambda f: setattr(f.plan.sections[0], "certainty", Certainty.SURE)),
        on("unread", lambda f: f.plan.unread.pop()),
        on("unread_why", lambda f: setattr(f.plan, "unread_why", "")),
        on("mismatch", lambda f: setattr(f.plan, "mismatch", "")),
        on("listed", lambda f: f.plan.listed.clear()),
        on("fix", lambda f: f.plan.fixes.pop()),
        on("doubts", lambda f: f.doubts.pop()),
        on("part cut a hair off", lambda f: setattr(f.parts.sections[1].subsections[0], "start_y", 0.5000001)),
        on("part certainty", lambda f: setattr(f.parts.sections[1].subsections[0], "certainty", Certainty.CHECK)),
        on("parts_unread", lambda f: f.parts.parts_unread.pop()),
        on("page checks' findings", lambda f: f.quality.update(fixes={"rotate": 2})),
    ]


@pytest.mark.parametrize("change", _changes())
def test_any_other_difference_is_a_difference(change):
    other = _found()
    change(other)
    assert not same(_found(), other) and not same(other, _found())


# ------------------------------------------------------------ one whole book

def _text_book(path: Path, pages: int = 14, word: str = "body") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 100), f"Page {i + 1}. " + "Some words on the page to read. " * 3, fontsize=11)
        for k, y in enumerate(range(140, 700, 20)):
            page.insert_text((72, y), f"Line {k} of page {i + 1}: {word}{i}x{k} text{k}y{i}.", fontsize=10)
    doc.set_toc([[1, t, p] for p, t in CHAPTERS])
    doc.save(path)
    doc.close()
    return path


def _key(name="fake", starts=(3, 7, 11)) -> dict:
    return {"id": name, "pages": 14, "confirmed": True, "covers": "textbook, text layer, bookmarks",
            "path": f"{name}.pdf", "starts": [{"page": p, "kind": "chapter", "title": ""} for p in starts]}


class Pipe(dict):
    """The app's calls with quick finders that count who asked. Everything they find must reach the exports:
    a chapter cut in parts part-way down a page, a blank page left out, a page in doubt."""

    def __init__(self, doubts=(5,)):
        from splitplus.quality.book import NeedsYou, QualityReport
        from splitplus.ui.analysis import stand_in_analyze
        from splitplus.ui.models import rgb_cleaner
        from splitplus.ui.settings import Settings
        self.calls: list[tuple[str, str]] = []

        def analyze(path, mode_hint=None, progress=None, cancel=None):
            self.calls.append(("chapters", Path(path).stem))
            plan = stand_in_analyze(path)
            plan.listed, plan.unread = [ListedChapter("1", "Chapter One", "1 - 4", 3, 4)], [2]
            return plan

        def inspect(path, progress=None, cancel=None):
            self.calls.append(("pages", Path(path).stem))
            return QualityReport(str(path), 14, fixes=[PageFix(13, FixKind.DROP_BLANK, reason="blank")],
                                 needs_you=[NeedsYou(p, "in doubt") for p in doubts])

        def parts(path, plan):
            self.calls.append(("parts", Path(path).stem))
            plan = copy.deepcopy(plan)
            one = next(s for s in plan.sections if s.start_page == 3)
            one.subsections = [SubSection(3, 0.0, SubKind.THEORY, "Theory"),
                               SubSection(4, 0.5, SubKind.OBJECTIVE, "MCQs", Certainty.CHECK)]
            return plan
        super().__init__(analyze=analyze, inspect=inspect, parts=parts, real=False, cleaner=rgb_cleaner,
                         default_options=Settings().export_options, export=export_book)

    def without_finders(self) -> "Pipe":
        def never(*a, **k):
            raise AssertionError("a finder was asked though the answer was kept")
        self.update(analyze=never, inspect=never, parts=never)
        return self


def _run(tmp_path, pipe, book=None, work="work", **over):
    src = tmp_path / "Book.pdf"
    if not src.exists():
        _text_book(src)
    return pc.run_book(book or _key(), src, tmp_path / work, pipe, log=lambda s: None, **over)


def _status(row) -> dict[str, str]:
    return {c["name"]: c["status"] for c in row["checks"]}


def _written(row) -> dict[str, list]:
    """Every PDF a kept run wrote: each page's words and its picture."""
    out = {}
    home = Path(row["kept_in"])
    for p in sorted(home.glob("out_*/**/*.pdf")):
        with pymupdf.open(p) as d:
            out[p.relative_to(home).as_posix()] = [(g.get_text(), tuple(g.rect), g.get_pixmap(dpi=40).samples) for g in d]
    return out


def test_a_kept_answer_gives_the_same_files_and_no_finder_is_asked(tmp_path, monkeypatch):
    # the index page prints the minute it was made in: the two runs are given the same one
    monkeypatch.setattr("splitplus.export.index.time", SimpleNamespace(strftime=lambda _how: "01 Jan 2027 00:00"))
    store, pipe = _store(tmp_path), Pipe()
    fresh = _run(tmp_path, pipe, work="w1", keep=True, saved=store)
    assert fresh["errors"] == [] and pc.FAIL not in _status(fresh).values(), fresh["checks"]
    assert [c for c, _ in pipe.calls] == ["chapters", "pages", "parts"] and not fresh.get("reused")
    again = _run(tmp_path, Pipe().without_finders(), work="w2", keep=True, saved=store, reuse=True)
    assert again["errors"] == [] and again["reused"] is True

    a, b = _status(fresh), _status(again)
    assert (a.pop("plan time target"), b.pop("plan time target")) == (pc.PASS, pc.SKIPPED)
    assert a == b and pc.SKIPPED not in b.values()
    assert again["score"] == fresh["score"]
    needs = [next(c["reason"] for c in r["checks"] if c["name"] == "Needs-you count") for r in (fresh, again)]
    assert needs[0] == needs[1] and "1 page" in needs[0]

    x, y = _written(fresh), _written(again)
    assert {n.split("/")[0] for n in x} == {"out_default", "out_capped", "out_parts"}
    assert any("MCQs" in n for n in x) and len(x) > 8
    assert x == y


def test_the_fresh_look_itself_keeps_the_answer_only_when_asked(tmp_path, monkeypatch):
    def never(*a, **k):
        raise AssertionError("nothing may be kept or looked up in a run that did not ask for it")
    for name in ("save", "load", "forget", "__init__"):
        monkeypatch.setattr(SavedPlans, name, never)
    before = sorted(savedplans.FOLDER.glob("*")) if savedplans.FOLDER.exists() else None
    pipe = Pipe()
    row = _run(tmp_path, pipe)
    assert row["errors"] == [] and pc.FAIL not in _status(row).values()
    assert _status(row)["plan time target"] == pc.PASS and len(pipe.calls) == 3
    assert not row.get("reused") and "witness" not in row
    assert (sorted(savedplans.FOLDER.glob("*")) if savedplans.FOLDER.exists() else None) == before
    json.dumps(row)                                   # as before: a plain row, fit for the report


def test_without_reuse_a_kept_answer_is_not_used(tmp_path):
    store = _store(tmp_path)
    _run(tmp_path, Pipe(), saved=store)
    pipe = Pipe()
    row = _run(tmp_path, pipe, saved=store)
    assert len(pipe.calls) == 3 and not row.get("reused") and _status(row)["plan time target"] == pc.PASS


@pytest.mark.parametrize("why", ["nothing kept", "other code", "other pdf"])
def test_reuse_with_no_right_answer_reads_everything_and_keeps_it(tmp_path, why):
    if why != "nothing kept":
        _run(tmp_path, Pipe(), saved=_store(tmp_path, "old" if why == "other code" else "k"))
    if why == "other pdf":
        _text_book(tmp_path / "Book.pdf", word="other")
    store, pipe = _store(tmp_path), Pipe()
    row = _run(tmp_path, pipe, saved=store, reuse=True)
    assert [c for c, _ in pipe.calls] == ["chapters", "pages", "parts"] and not row.get("reused")
    assert _status(row)["plan time target"] == pc.PASS
    assert _run(tmp_path, Pipe().without_finders(), saved=store, reuse=True)["reused"] is True


def _export_that(spoil, only=""):
    """The real export, then a fault in what it wrote."""
    def export(plan, src, out, *rest):
        r = export_book(plan, src, out, *rest)
        if only in Path(out).name:
            spoil(r, Path(src))
        return r
    return export


def _lose_a_file(r, src):
    r.files[0].path.unlink()


def _lose_a_page(r, src):
    p = max((f.path for f in r.files), key=lambda p: p.stat().st_size)
    data = p.read_bytes()
    with pymupdf.open(stream=data, filetype="pdf") as d:
        d.delete_page(0)
        d.save(p)


def _write_on_the_book(r, src):
    with open(src, "ab") as f:
        f.write(b"\n% written on\n")


@pytest.mark.parametrize("spoil,only", [(_lose_a_file, "default"), (_lose_a_page, "default"), (_lose_a_page, "capped"),
                                        (_lose_a_page, "parts"), (_write_on_the_book, "default")])
def test_a_broken_export_still_fails_when_reusing(tmp_path, spoil, only):
    store = _store(tmp_path)
    good = _run(tmp_path, Pipe(), saved=store)
    assert pc.FAIL not in _status(good).values()
    pipe = Pipe().without_finders()
    pipe["export"] = _export_that(spoil, only)
    row = _run(tmp_path, pipe, saved=store, reuse=True)
    assert row["reused"] is True
    assert pc.FAIL in _status(row).values()
    assert not pc.verdict([row], True)[0]


def test_an_export_that_crashes_is_said_when_reusing(tmp_path):
    store = _store(tmp_path)
    _run(tmp_path, Pipe(), saved=store)
    pipe = Pipe().without_finders()

    def boom(*a, **k):
        raise RuntimeError("export fell over")
    pipe["export"] = boom
    row = _run(tmp_path, pipe, saved=store, reuse=True)
    assert row["reused"] is True and any("export fell over" in e for e in row["errors"])


def test_kept_chapters_are_still_held_against_the_answer_key(tmp_path):
    store = _store(tmp_path)
    _run(tmp_path, Pipe(), saved=store)
    row = _run(tmp_path, Pipe().without_finders(), _key(starts=(3, 5, 9, 11)), saved=store, reuse=True)
    assert row["reused"] is True and _status(row)["chapter starts vs key"] == pc.FAIL


# ------------------------------------------------------------ only a book that passes is kept

def _boom(*a, **k):
    raise RuntimeError("fell over")


@pytest.mark.parametrize("over", [{"analyze": _boom}, {"inspect": _boom}, {"parts": _boom}, {"export": _boom},
                                  {"export": _export_that(_lose_a_file, "default")},
                                  {"export": _export_that(_lose_a_page, "parts")},
                                  {"export": _export_that(_write_on_the_book, "parts")}],
                         ids=["chapters", "pages", "parts", "export", "lost file", "lost page", "book changed"])
def test_nothing_is_kept_from_a_book_that_fails(tmp_path, over):
    pipe = Pipe()
    pipe.update(over)
    row = _run(tmp_path, pipe, saved=_store(tmp_path), reuse=True)
    assert row["errors"] or pc.FAIL in _status(row).values()
    assert _files(tmp_path) == []


def test_a_book_that_fails_loses_the_answer_of_its_earlier_pass(tmp_path):
    store, pipe = _store(tmp_path), Pipe()
    _run(tmp_path, Pipe(), saved=store)
    assert _files(tmp_path)
    pipe["analyze"] = _boom
    _run(tmp_path, pipe, saved=store)
    assert _files(tmp_path) == []


def test_nothing_is_kept_when_the_chapters_are_wrong_or_the_page_checks_stopped(tmp_path):
    _run(tmp_path, Pipe(), _key(starts=(3, 5, 9, 11)), saved=_store(tmp_path))
    pipe = Pipe()
    inspect = pipe["inspect"]

    def stopped(*a, **k):
        r = inspect(*a, **k)
        r.cancelled = True
        return r
    pipe["inspect"] = stopped
    _run(tmp_path, pipe, saved=_store(tmp_path))
    assert _files(tmp_path) == []


def test_nothing_is_kept_when_the_code_is_edited_during_the_run(tmp_path):
    now, pipe = ["k"], Pipe()
    store = SavedPlans(tmp_path / "plans", key_now=lambda: now[0])
    find = pipe["parts"]

    def edited(*a):
        now[0] = "edited"
        return find(*a)
    pipe["parts"] = edited
    row = _run(tmp_path, pipe, saved=store)
    assert row["errors"] == [] and _files(tmp_path) == []


def test_a_warning_keeps_the_answer_and_is_given_again(tmp_path):
    store = _store(tmp_path)
    row = _run(tmp_path, Pipe(doubts=(5, 6, 8)), saved=store)
    again = _run(tmp_path, Pipe().without_finders(), saved=store, reuse=True)
    assert _status(row)["Needs-you count"] == _status(again)["Needs-you count"] == pc.WARN
