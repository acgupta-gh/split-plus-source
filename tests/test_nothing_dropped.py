"""No old test may go with its screen unseen (the redesign, stage 5, step W2).

The old screens leave the app in one commit. docs/redesign/TEST-FATE.md has a line for every test of
2.19.0 that loads one of them: what it guards, and which new test guards it afterwards, or the words
"his yes 28 Dec" for what goes on purpose, or OPEN while the new test is not written yet. The list of
such tests is worked out here from the tests of the tag, never kept by hand. This file goes red when

* a test of 2.19.0 is gone and has no line, or its line is still OPEN;
* a line names a new test that does not exist;
* a test that loads an old screen has no line, or a line says nothing.

    python tests/test_nothing_dropped.py          what is open, and the tests that have no line yet
"""
from __future__ import annotations

import ast
import io
import re
import subprocess
import sys
import tarfile
from functools import lru_cache
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FATE = ROOT / "docs" / "redesign" / "TEST-FATE.md"
TAG = "v2.19.0"
YES = "his yes 28 Dec"
OPEN = "OPEN"
STAYS = "STAYS"                              # nothing of an old screen in it once its helper reads the new window
KINDS = (YES, OPEN, STAYS)
# the old window's own pieces that stay (PLAN5, 5.1): naming them is no reason to be in the list
KEPT = {"AppMenu", "Theme", "Press"}


# ---------------------------------------------------------------- the tests of the tag
@lru_cache(None)
def at_tag() -> dict[str, str]:
    """{path: text} of the tests and the screens as they were released in 2.19.0."""
    r = subprocess.run(["git", "archive", "--format=tar", TAG, "tests", "splitplus/ui/qml"], cwd=ROOT,
                       capture_output=True, timeout=100)
    if r.returncode:
        raise RuntimeError(f"the tag {TAG} cannot be read: {r.stderr.decode(errors='replace').strip()}")
    out = {}
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tar:
        for m in tar:
            if m.isfile() and m.name.endswith((".py", ".qml")):
                out[m.name] = tar.extractfile(m).read().decode("utf-8-sig")
    return out


def _defs(tree: ast.Module):
    """Every test of a file: (name, node), those inside a class as Class::name."""
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            yield node.name, node
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for sub in node.body:
                if isinstance(sub, ast.FunctionDef) and sub.name.startswith("test_"):
                    yield f"{node.name}::{sub.name}", sub


class Module:
    """One test file: what its names stand for, here or in the test file they come from."""

    def __init__(self, name: str, text: str):
        self.name, self.tree = name, ast.parse(text)
        self.own: dict[str, ast.AST] = {}
        self.other: dict[str, tuple[str, str]] = {}      # name here -> (file, name there); "" = the file itself
        self.auto: list[str] = []
        for node in self.tree.body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                self.own[node.name] = node
                if any("autouse=True" in ast.unparse(d) for d in node.decorator_list):
                    self.auto.append(node.name)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                for t in node.targets if isinstance(node, ast.Assign) else [node.target]:
                    for n in ast.walk(t):
                        if isinstance(n, ast.Name):
                            self.own[n.id] = node
        for node in ast.walk(self.tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                mod = node.module.split(".")[-1]
                for a in node.names:
                    self.other[a.asname or a.name] = (a.name, "") if node.module == "tests" else (mod, a.name)
            elif isinstance(node, ast.Import):
                for a in node.names:
                    self.other[a.asname or a.name.split(".")[0]] = (a.name.split(".")[-1], "")


def _reads(node: ast.AST) -> tuple[set[str], str]:
    """The names a piece of a test uses, and its text without comments and its own first words."""
    names: set[str] = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            names.add(n.id)
        elif isinstance(n, ast.arg):
            names.add(n.arg)
        elif isinstance(n, ast.Attribute):
            names.add(n.attr)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.isidentifier():
            names.add(n.value)               # usefixtures("window"), getfixturevalue("window")
    text = ast.unparse(node)
    if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(node, clean=False):
        text = text.replace(ast.unparse(node.body[0]), "", 1)
    return names, text


def _object_names(texts) -> set[str]:
    return {n for t in texts for n in re.findall(r'objectName:[^\n]*?"([A-Za-z][A-Za-z0-9]+_?)"', t)}


@lru_cache(None)
def on_old_screens() -> dict[str, tuple[str, ...]]:
    """{file::test: the old screens and named things it reaches}, by itself or through a helper or fixture."""
    files = at_tag()
    qml = {Path(p).stem: t for p, t in files.items() if p.endswith(".qml")}
    old = {k for k in qml if k not in KEPT}
    names = _object_names(qml.values())
    # a name must look like one ("chapterMenu"): "title" or "list" in a test means something else
    names = {n for n in names if any(c.isupper() for c in n) or n.endswith("_")}
    mods = {Path(p).stem: Module(Path(p).stem, t) for p, t in files.items() if p.startswith("tests/") and p.endswith(".py")}
    known: dict[int, tuple[set[str], str]] = {}

    def closure(mod: Module, start: ast.AST) -> set[str]:
        found: set[str] = set()
        todo, seen = [(mod, start)] + [(mod, mod.own[a]) for a in mod.auto], set()
        while todo:
            m, node = todo.pop()
            if id(node) in seen:
                continue
            seen.add(id(node))
            if id(node) not in known:
                known[id(node)] = _reads(node)
            used, text = known[id(node)]
            if re.search(r"\bcreate_engine\(", text):
                found.add("Main.qml")
            found |= {q + ".qml" for q in re.findall(r"\b([A-Z][A-Za-z]+)\.qml\b", text) if q in old}
            found |= {n for n in re.findall(r"""['"]([A-Za-z][A-Za-z0-9]+_?)""", text) if n in names}
            for n in used:
                if n in m.own:
                    todo.append((m, m.own[n]))
                elif n in m.other:
                    there, what = m.other[n]
                    if there in mods:
                        if what and what in mods[there].own:
                            todo.append((mods[there], mods[there].own[what]))
                        elif not what:       # the file as a whole: its names are met as attributes
                            todo += [(mods[there], mods[there].own[u]) for u in used if u in mods[there].own]
        return found

    out = {}
    for mod in mods.values():
        if not mod.name.startswith("test_"):
            continue
        for name, node in _defs(mod.tree):
            got = closure(mod, node)
            if any(g.endswith(".qml") for g in got):
                out[f"{mod.name}.py::{name}"] = tuple(sorted(got))
    return out


def all_at_tag() -> set[str]:
    return {f"{Path(p).name}::{n}" for p, t in at_tag().items() if Path(p).name.startswith("test_") and p.endswith(".py")
            for n, _ in _defs(ast.parse(t))}


@lru_cache(None)
def all_now() -> set[str]:
    out = set()
    for f in sorted((ROOT / "tests").glob("test_*.py")):
        out |= {f"{f.name}::{n}" for n, _ in _defs(ast.parse(f.read_text(encoding="utf-8-sig")))}
    return out


# ---------------------------------------------------------------- the list
def read_fate(text: str) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """({old test: (what it guards, what guards it afterwards)}, the lines that cannot be read)."""
    lines, bad = {}, []
    for raw in text.splitlines():
        if not raw.startswith("| test_"):
            continue
        cells = [c.strip() for c in raw.strip().strip("|").split(" | ")]
        if len(cells) != 3 or not all(cells) or "::" not in cells[0] or cells[0] in lines:
            bad.append(raw)
        else:
            lines[cells[0]] = (cells[1], cells[2])
    return lines, bad


def named(after: str) -> list[str]:
    return re.findall(r"\btest_\w+\.py::(?:Test\w+::)?test_\w+", after)


def faults(fate: dict, old: set[str], now: set[str], must: set[str]) -> list[str]:
    """Everything that is wrong, in words. old: tests of the tag, now: tests today, must: those on old screens."""
    out = []
    for t in sorted(old - now):
        if t not in fate:
            out.append(f"{t} is gone and nothing says what guards its job now")
        elif OPEN in fate[t][1]:
            out.append(f"{t} is gone, and its line is still {OPEN}")
        elif not named(fate[t][1]) and YES not in fate[t][1]:
            out.append(f"{t} is gone, and its line names no new test")
    for t in sorted(must - set(fate)):
        out.append(f"{t} uses an old screen and has no line")
    for t, (what, after) in fate.items():
        if t not in old:
            out.append(f"{t}: there was no such test in {TAG}")
        gone = [n for n in named(after) if n not in now]
        if gone:
            out.append(f"{t}: its new test does not exist: {', '.join(gone)}")
        if not named(after) and not any(k in after for k in KINDS):
            out.append(f"{t}: its line names no test, and is neither “{YES}”, {OPEN} nor {STAYS}")
        if re.search(r"not needed|no longer needed|obsolete", after, re.I):
            out.append(f"{t}: “not needed” is no answer: name the test, or his yes")
        if any(n in must for n in named(after)):
            out.append(f"{t}: it names a test that is on an old screen itself")
    return out


# ---------------------------------------------------------------- the tests
def _need_git():
    if not (ROOT / ".git").exists():
        pytest.skip("no git here (a copy of the source): the tests of the tag cannot be read")


def test_no_test_of_2_19_goes_without_a_word():
    _need_git()
    fate, bad = read_fate(FATE.read_text(encoding="utf-8"))
    wrong = [f"cannot be read: {b}" for b in bad] + faults(fate, all_at_tag(), all_now(), set(on_old_screens()))
    assert not wrong, f"{len(wrong)} wrong:\n" + "\n".join(wrong[:60])


def test_the_tests_on_old_screens_are_found():
    """The search itself: through a fixture, a helper of another file, a piece loaded by itself; not the rest."""
    _need_git()
    found = on_old_screens()
    for t in ("test_ui_smoke.py::test_loads_without_qml_warnings",
              "test_notice_bar.py::test_one_at_a_time_in_order_of_importance_and_the_arrows_reach_each"):
        assert t in all_at_tag(), t
        assert t in found, t
    files = {t.split("::")[0] for t in found}
    # every file the plan of the switch names with a window in it
    for f in ("test_ribbon_tidy.py", "test_step_bar.py", "test_still_works_screens.py", "test_review_screen.py", "test_part_screens.py",
              "test_history_ui.py", "test_gap_gather_parts.py", "test_workflows_26.py", "test_workflows_27.py", "test_look_ui.py",
              "test_startup_lazy.py", "test_straighten.py", "test_chapter_table.py", "test_round2_screen.py"):
        assert f in files, f
    for f in ("test_engine.py", "test_export.py", "test_library.py", "test_joinparts.py", "test_update.py"):
        assert f not in files, f
    assert 100 < len(found) < 400


OLD = {"test_a.py::test_one", "test_a.py::test_two", "test_a.py::test_three"}
NOW = {"test_new.py::test_x", "test_a.py::test_two"}


@pytest.mark.parametrize("line, says", [
    (None, "nothing says"),
    ("OPEN, stage 4", "still OPEN"),
    ("STAYS", "names no new test"),
    ("test_new.py::test_gone", "does not exist"),
    ("not needed", "no answer"),
    ("the new screen has it", "names no test"),
])
def test_a_dropped_test_is_noticed(line, says):
    fate = {} if line is None else {"test_a.py::test_one": ("a thing", line)}
    fate["test_a.py::test_three"] = ("a thing", YES + ": the ribbon goes")
    assert any(says in f and "test_one" in f for f in faults(fate, OLD, NOW, set()))


def test_a_good_list_is_quiet():
    fate = {"test_a.py::test_one": ("a thing", "test_new.py::test_x"), "test_a.py::test_two": ("b", OPEN + ": stage 4"),
            "test_a.py::test_three": ("c", YES + ": key tips")}
    assert faults(fate, OLD, NOW, set(fate)) == []
    assert any("no line" in f for f in faults({k: fate[k] for k in list(fate)[:2]} | {"test_a.py::test_three": fate["test_a.py::test_three"]},
                                              OLD | {"test_a.py::test_four"}, NOW | {"test_a.py::test_four"}, {"test_a.py::test_four"}))
    old_for_old = {"test_a.py::test_one": ("a", "test_a.py::test_two"), "test_a.py::test_three": ("c", YES)}
    assert any("old screen itself" in f for f in faults(old_for_old, OLD, NOW, {"test_a.py::test_two"}))


def test_a_line_that_cannot_be_read_is_said():
    good, bad = read_fate("| test_a.py::test_one | a | test_new.py::test_x |\n| test_a.py::test_two | only two |\n"
                          "| test_a.py::test_one | twice | test_new.py::test_x |\ntext\n")
    assert list(good) == ["test_a.py::test_one"] and len(bad) == 2


if __name__ == "__main__":
    lines, unread = read_fate(FATE.read_text(encoding="utf-8")) if FATE.exists() else ({}, [])
    missing = sorted(set(on_old_screens()) - set(lines))
    still = sorted(t for t, (_, a) in lines.items() if OPEN in a)
    print(f"{len(on_old_screens())} tests use an old screen, {len(lines)} lines, {len(still)} open, {len(missing)} without a line")
    for t in missing:
        print("no line:", t, "|", ", ".join(on_old_screens()[t])[:200])
    for t in still:
        print("open:", t, "|", lines[t][1])
    for f in unread + faults(lines, all_at_tag(), all_now(), set(on_old_screens())):
        print("wrong:", f) if "--all" in sys.argv else None
