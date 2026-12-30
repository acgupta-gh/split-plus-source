"""The part search reads a short book with several threads inside the app, each with the PDF open. Opening a
damaged PDF from two of them at the same instant ended Split+ (30 Dec 2026, about one run in three)."""
from __future__ import annotations

import threading
import time

import pymupdf
import pytest

from splitplus.models import BookMode, BookPlan, Certainty, Section, SectionKind
from splitplus.subsections import finder


@pytest.fixture
def opened(monkeypatch):
    """How many threads were opening the PDF at once, at most, and how often it was opened."""
    real, lock, seen = pymupdf.open, threading.Lock(), {"now": 0, "most": 0, "times": 0}

    def slow(*a, **k):
        with lock:
            seen["now"] += 1
            seen["times"] += 1
            seen["most"] = max(seen["most"], seen["now"])
        try:
            time.sleep(0.03)
            return real(*a, **k)
        finally:
            with lock:
                seen["now"] -= 1
    monkeypatch.setattr(finder.pymupdf, "open", slow)
    return seen


@pytest.fixture
def damaged(tmp_path):
    with pymupdf.open() as d:
        for i in range(12):
            d.new_page().insert_text((72, 72), f"page {i + 1}")
        raw = d.tobytes()
    path = tmp_path / "Cut short.pdf"
    path.write_bytes(raw[: int(len(raw) * 0.85)])
    with pymupdf.open(path) as d:
        assert d.is_repaired and d.page_count >= 8
        return path, d.page_count


def test_the_threads_of_the_part_search_open_the_pdf_one_at_a_time(damaged, opened):
    path, n = damaged
    plan = BookPlan(str(path), "x", n, BookMode.TEXTBOOK, [Section(1, n, SectionKind.CHAPTER, "A", "1", Certainty.SURE)])
    got = finder.scan_subsections(path, plan, threads=4)
    assert len(got.read) == n                       # every page was read all the same
    assert opened["times"] >= 2                     # by more than one thread, or this proves nothing
    assert opened["most"] == 1


def test_so_do_the_threads_of_a_helper(damaged, opened):
    path, n = damaged
    got = finder._read_chunk(str(path), [(p, 0) for p in range(1, n + 1)])
    assert [p for p, page in got if page is not None] == list(range(1, n + 1))
    assert opened["times"] == 2 and opened["most"] == 1
