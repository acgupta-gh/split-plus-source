"""The window's Backend is built from part classes (backend_*.py, 27 Dec 2026). What that could break
without a word: two parts with a method of one name (the second is never called), a method that reads
a name its new file does not have (only seen when he presses that button), a slot QML cannot find."""
from __future__ import annotations

import builtins
import dis
import importlib
import inspect
import os
import re
import types
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Property, QObject, Signal  # noqa: E402

import splitplus.ui  # noqa: E402
from splitplus.ui.models import Backend  # noqa: E402

FILES = sorted(p.stem for p in Path(splitplus.ui.__file__).parent.glob("backend_*.py"))
PARTS = [c for c in Backend.__mro__ if c.__module__.startswith("splitplus.ui.backend_")]
SKIP = {"__module__", "__doc__", "__dict__", "__weakref__", "__qualname__", "__firstlineno__", "__static_attributes__",
        "staticMetaObject"}


def _own(cls) -> dict:
    return {k: v for k, v in vars(cls).items() if k not in SKIP}


def _functions(cls):
    for k, v in _own(cls).items():
        f = v.__func__ if isinstance(v, (staticmethod, classmethod)) else v
        if isinstance(f, types.FunctionType):
            yield k, f


def _globals_read(code) -> set[str]:
    out = {i.argval for i in dis.get_instructions(code) if i.opname == "LOAD_GLOBAL"}
    for c in code.co_consts:
        if isinstance(c, types.CodeType):
            out |= _globals_read(c)
    return out


def test_every_part_file_is_in_the_backend():
    assert PARTS and {c.__module__.rsplit(".", 1)[1] for c in PARTS} == set(FILES) - {"backend_common"}


def test_no_two_parts_have_a_method_of_one_name():
    seen: dict[str, str] = {}
    for c in [Backend, *PARTS]:
        for k in _own(c):
            assert k not in seen, f"{k} is in {seen[k]} and in {c.__name__}: only one of them would ever run"
            seen[k] = c.__name__


def test_no_part_hides_something_of_qt():
    for c in PARTS:
        assert not [k for k in _own(c) if hasattr(QObject, k)], c.__name__


@pytest.mark.parametrize("name", [*FILES, "models"])
def test_a_method_finds_every_name_it_reads(name):
    mod = importlib.import_module("splitplus.ui." + name)
    classes = [c for c in vars(mod).values() if inspect.isclass(c) and c.__module__ == mod.__name__]
    functions = [(k, f) for c in classes for k, f in _functions(c)]
    functions += [(k, f) for k, f in vars(mod).items() if isinstance(f, types.FunctionType) and f.__module__ == mod.__name__]
    assert functions
    for k, f in functions:
        gone = [n for n in _globals_read(f.__code__) if not hasattr(mod, n) and not hasattr(builtins, n)]
        assert not gone, f"{name}.{k} reads {gone}, which that file does not have"


def test_signals_and_properties_stay_in_the_backend_itself():
    for c in PARTS:
        assert not [k for k, v in _own(c).items() if isinstance(v, (Signal, Property))], c.__name__


def test_qml_sees_every_slot_of_every_part():
    mo = Backend.staticMetaObject
    qt = {bytes(mo.method(i).name()).decode() for i in range(mo.methodOffset(), mo.methodCount())}
    slots = {k for c in PARTS for k, f in _functions(c) if hasattr(f, "_slots")}
    assert slots and slots <= qt, slots - qt


def test_the_code_map_names_every_part_file_and_no_file_that_is_gone():
    root = Path(splitplus.ui.__file__).parents[2]
    page = root / "docs" / "CODE-MAP.md"
    if not page.is_file():
        pytest.skip("the notes are not in the public source")
    text = page.read_text(encoding="utf-8")
    assert not [f for f in FILES if f"{f}.py" not in text]
    gone = [m for m in re.findall(r"`((?:ui|engine|export|library|subsections|ocr)\\\w+\.py)`", text)
            if not (root / "splitplus" / m.replace("\\", "/")).is_file()]
    assert not gone
