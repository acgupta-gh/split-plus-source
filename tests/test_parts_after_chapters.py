"""All parts (W) counts the chapters only (31 Dec 2026). His book has 7 chapters and the screen said "MCQs 12":
five more stand in the old exam papers after chapter 7. They have rows of their own now, under one switch."""
from __future__ import annotations

import copy

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtTest import QTest

from splitplus import backmatter
from splitplus.library import corrections
from splitplus.models import Certainty, SubKind, SubSection
from splitplus.subsections import partnames
from splitplus.subsections.partnames import AFTER
from splitplus.ui import partanswer
from splitplus.ui.workvm import WorkScreen
from tests.test_ui_wiring import qapp  # noqa: F401
from tests.test_work_kinds import _backend, screen  # noqa: F401
from splitplus.ui.workkinds import WorkKinds

MCQ, AR = AFTER + "MCQs", AFTER + "Assertion-Reason"


def _sub(page, name, y=0.0):
    h = partnames.heading_of(name)
    return SubSection(page, y, h.kind, h.title, Certainty.SURE, f"heading '{h.title}'", h.short, printed=h.title)


def after(b, repeats=2):
    """The demo book: its last chapter is old exam papers, with a kind of its own and MCQs `repeats` times."""
    secs = b._entry().plan.sections
    last = max(i for i, s in enumerate(secs) if s.kind.value == "chapter")
    before = max(i for i in range(last) if secs[i].kind.value == "chapter")
    for s in secs[1:last]:
        if s.kind.value == "chapter" and not any(partnames.key_of(x) == "MCQs" for x in s.subsections):
            s.subsections.append(_sub(s.end_page, "MCQs", 0.5))
    s = secs[last]
    s.subsections = [_sub(s.start_page + n, "MCQs", 0.3) for n in range(repeats)] + [_sub(s.end_page, "Practical Problems", 0.6)]
    backmatter.end_at(secs, before)
    b._refresh_plan()
    return s


@pytest.fixture
def kinds(qapp, tmp_path):  # noqa: F811
    b = _backend(tmp_path)
    k = WorkKinds(b)
    k.back = after(b)
    k.shown = True
    yield k
    k.shutdown()
    b.shutdown()


def rows(k):
    return {r["key"]: r for r in k.rows.rows}


def chapters(k):
    secs = k.b._entry().plan.sections
    out = backmatter.group(secs)
    return [s for i, s in enumerate(secs) if s.kind.value == "chapter" and i not in out]


def test_the_count_is_of_the_chapters_and_the_rest_stands_below(kinds):
    r = rows(kinds)
    want = sum(partnames.key_of(x) == "MCQs" for s in chapters(kinds) for x in s.subsections)
    assert r["MCQs"]["found"] == str(want) and r[MCQ]["found"] == "2"
    assert "Practical Problems" not in r and r[AFTER + "Practical Problems"]["found"] == "1"
    order = [x["after"] for x in kinds.rows.rows]
    assert order == sorted(order) and [x["key"] for x in kinds.rows.rows if x["first"]] == [next(k for k in r if k.startswith(AFTER))]
    kinds.setMark("MCQs")
    assert all(x["page"] < kinds.back.start_page for x in kinds.starts)
    kinds.setMark(MCQ)
    assert all(x["page"] >= kinds.back.start_page for x in kinds.starts) and len(kinds.starts) == 2
    assert kinds.starts[0]["label"] == f"p. {kinds.back.start_page}" and "after the chapters" in kinds.current["title"]


def test_two_in_a_chapter_is_said_where_it_is_so(kinds):
    r = rows(kinds)
    assert r[MCQ]["canOne"] and not r["MCQs"]["canOne"]
    kinds.toggleOne(MCQ)
    r = rows(kinds)
    assert r[MCQ]["one"] == "One file" and r["MCQs"]["one"] == "A file each" and not r["MCQs"]["canOne"]


@pytest.mark.parametrize("key", ["MCQs", MCQ])
def test_a_change_is_of_the_row_it_was_made_on_and_no_other(kinds, key):
    b, other = kinds.b, MCQ if key == "MCQs" else "MCQs"
    mine = [x for s in ([kinds.back] if key == MCQ else chapters(kinds)) for x in s.subsections if partnames.key_of(x) == "MCQs"]
    steps = len(b._undo.get(b._entry().uid, []))
    assert kinds.rename(key, "Objective set") == ""
    r = rows(kinds)
    assert (r[key]["name"], r[other]["name"]) == ("Objective set", "MCQs") and len(b._undo[b._entry().uid]) == steps + 1
    assert (" after the chapters" if key == MCQ else " in the chapters") in b.said[-1]
    kinds.toggleSaved(key)
    r = rows(kinds)
    assert (r[key]["saved"], r[other]["saved"]) == ("Left out", "Yes")
    kinds.undo(), kinds.undo()
    r = rows(kinds)
    assert (r[key]["name"], r[key]["saved"]) == ("MCQs", "Yes") and kinds.current["key"] == key and mine


def test_the_switch_is_the_same_one(kinds):
    b, back = kinds.b, kinds.back
    assert kinds.afterSaves == "all" and back.included
    kinds.saveAfter()
    secs = b._entry().plan.sections
    assert not any(secs[i].included for i in backmatter.group(secs)) and all(s.included for s in chapters(kinds))
    r = rows(kinds)
    assert kinds.afterSaves == "none" and r[MCQ]["saved"] == "No" and not r[MCQ]["canSave"] and r["MCQs"]["saved"] == "Yes"
    assert "switch" in r[MCQ]["saveWhy"]
    kinds.undo()
    assert kinds.afterSaves == "all" and rows(kinds)[MCQ]["saved"] == "Yes"
    w = WorkScreen(b)
    w.shown = True
    try:
        w.refresh()
        heads = lambda: [x["saves"] for x in w.rows.rows if x["title"] == backmatter.TITLE]  # noqa: E731
        assert heads() and set(heads()) == {"all"}
        w.saveAfter()
        assert set(heads()) == {"none"} and kinds.afterSaves == "none"
        w.undo()
        assert set(heads()) == {"all"}
        assert all(x["saves"] == "" for x in w.rows.rows if x["title"] != backmatter.TITLE)
    finally:
        w.shutdown()


def test_a_name_given_to_one_of_them_is_remembered_for_that_one(kinds):
    """Also when what comes after the chapters has more of the kind than the chapters have."""
    b, secs = kinds.b, kinds.b._entry().plan.sections
    kinds.back.subsections += [_sub(kinds.back.start_page, "MCQs", 0.02 * n + 0.01) for n in range(12)]
    kinds.back.subsections.sort(key=lambda x: (x.start_page, x.start_y))
    b._refresh_plan()
    kinds.rename("MCQs", "Objective set")
    rules = corrections.parts_of(secs)["rules"]
    assert rules["MCQs"]["short"] == "Objective set" and rules[MCQ]["short"] == "MCQs"
    assert partnames.rules_for(rules, False)["MCQs"]["short"] == "Objective set"
    assert partnames.rules_for(rules, True)["MCQs"]["short"] == "MCQs"
    assert not any(k.startswith(AFTER) for after_ in (False, True) for k in partnames.rules_for(rules, after_))
    # the book opened again: nothing named yet, the search answers with the list's own names
    fresh, found = copy.deepcopy(secs), copy.deepcopy(secs)
    for s in fresh:
        s.subsections = []
    for s in found:
        for x in s.subsections:
            if partnames.key_of(x) == "MCQs":
                x.title, x.short, x.group, x.kind = "Multiple Choice Questions", "MCQs", "", SubKind.OBJECTIVE
    partanswer.keep_hand_parts(fresh, found, rules)
    there = set(backmatter.group(secs))
    names = {(i in there, x.short) for i, s in enumerate(found) for x in s.subsections if partnames.key_of(x) == "MCQs"}
    assert names == {(False, "Objective set"), (True, "MCQs")}


def test_a_kind_only_there_keeps_its_one_rule():
    from tests.test_after_chapters import S, _plan
    p = _plan(S(25, "Past papers", back=True))
    p.sections[-1].subsections = [_sub(26, "Practical Problems", 0.2)]
    assert set(partnames.rules_of(p.sections)) == {"Practical Problems"}


def test_no_such_group_nothing_is_different(qapp, tmp_path):  # noqa: F811
    b = _backend(tmp_path)
    k = WorkKinds(b)
    k.shown = True
    try:
        assert k.afterSaves == "" and not any(r["after"] or r["first"] for r in k.rows.rows)
        assert not any(x.startswith(AFTER) for x in corrections.parts_of(b._entry().plan.sections)["rules"])
        k.saveAfter()
        assert not b._undo.get(b._entry().uid)
    finally:
        k.shutdown()
        b.shutdown()


def test_on_the_screen(screen):  # noqa: F811
    after(screen.b)
    QTest.qWait(80)
    sw = screen.item("workKindAfterSaves")
    screen.click(sw)
    assert screen.kinds.afterSaves == "none" and screen.steps == 1
    screen.click("workKindAfterSaves")
    assert screen.kinds.afterSaves == "all"
    keys = [r["key"] for r in screen.kinds.rows.rows]
    i = keys.index(next(k for k in keys if k.startswith(AFTER)))
    screen.click(f"workKindName_{i}")                    # the first row below the head line: its box lies over its name
    box, name = screen.item("workKindBox"), screen.item(f"workKindName_{i}")
    at = lambda it: it.mapToScene(QPointF(0, 0))  # noqa: E731
    assert box.property("about") == keys[i] and abs(at(box).y() - at(name).y()) < 1 and abs(at(box).x() - at(name).x()) < 1
