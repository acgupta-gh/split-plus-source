"""2.10, his pick "F": plainer words. "Needs you" is "Questions", "Fixed for you" is "Auto fixes",
"Rescan list" is "Bad pages". The names live in splitplus/ui/terms.py; no screen text may still
use an old one (comments and docstrings may; the saved list's file name keeps its old name)."""
from __future__ import annotations

import ast
import re
from pathlib import Path

UI = Path(__file__).resolve().parent.parent / "splitplus" / "ui"
OLD = re.compile(r"Needs[ -]you|Fixed for you|[Rr]escan list")


def _qml_text(path: Path) -> list[tuple[int, str]]:
    """Lines of a QML file with // comments and /* */ blocks taken out (string text kept)."""
    src = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), path.read_text(encoding="utf-8"), flags=re.S)
    out = []
    for n, line in enumerate(src.splitlines(), 1):
        if line.strip().startswith("//"):
            continue
        out.append((n, line))
    return out


def _py_strings(path: Path):
    """Every string literal in a .py file except docstrings."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docs.add(id(first.value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
            yield node.lineno, node.value


def test_no_screen_text_uses_an_old_name():
    found = []
    for q in sorted(UI.rglob("*.qml")):
        for n, line in _qml_text(q):
            if OLD.search(line):
                found.append(f"{q.name}:{n}: {line.strip()[:90]}")
    for p in sorted(UI.glob("*.py")):
        for n, text in _py_strings(p):
            if OLD.search(text) and not text.strip().endswith(".csv"):    # the saved file keeps its name
                found.append(f"{p.name}:{n}: {text[:90]}")
    assert not found, "old names still on screen:\n" + "\n".join(found)


def test_the_new_names_are_in_terms():
    from splitplus.ui.terms import TERMS, WORDS
    assert (WORDS["needs"], WORDS["fixed"], WORDS["rescan"], WORDS["check"]) == ("Questions", "Auto fixes", "Bad pages", "?")
    assert WORDS["next"] == "Next question" and WORDS["checkTip"] == "Not sure: please look"
    for k in ("needs", "fixed", "rescan", "check"):
        assert TERMS[k].startswith(WORDS[k] + ":"), k


# the places that go with the old screens (29 Dec 2026): the new screens may not send him to one. (Messages the old and
# the new screens share are reworded by placewords.py: test_placewords.)
GONE = re.compile(r"\bribbon\b|\bOutput tab\b|\bChapters tab\b|\bleft panel\b|\bpage panel\b|\bstep bar\b|\bblue bar\b|\bCheck place\b"
                  r"|Review \(F9\)|Questions (screen|panel)|\bdrawer\b", re.I)


def test_the_new_screens_name_no_place_of_the_old_ones():
    found = []
    screens = sorted((UI / "qml").glob("Work*.qml"))
    code = [p for p in sorted(UI.glob("*.py")) if p.name.startswith(("work", "export"))]
    assert len(screens) > 25 and len(code) > 10
    for q in screens:
        for n, line in _qml_text(q):
            for text in re.findall(r'"((?:[^"\\]|\\.)*)"', line.split(" // ")[0]):
                if GONE.search(text):
                    found.append(f"{q.name}:{n}: {text[:90]}")
    for p in code:
        found += [f"{p.name}:{n}: {text[:90]}" for n, text in _py_strings(p) if GONE.search(text)]
    assert not found, "\n".join(found)
