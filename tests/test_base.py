"""Tests for the shared base: version source, plan round trip, plan checks, log."""
import json
import re
from pathlib import Path

from splitplus import appinfo
from splitplus.log import JsonLines, get_logger
from splitplus.models import (BookMode, BookPlan, Certainty, FixKind, PageFix,
                              Section, SectionKind, SubKind, SubSection)

ROOT = Path(__file__).resolve().parents[1]


def test_version_has_one_source():
    assert re.fullmatch(r"\d+\.\d+\.\d+(\.dev\d+|[ab]\d+|rc\d+)?", appinfo.VERSION)
    # no other file in the 2.0 code may hard-code a version string
    for py in (ROOT / "splitplus").rglob("*.py"):
        if py.name == "appinfo.py":
            continue
        text = py.read_text(encoding="utf-8")
        assert not re.search(r"""(VERSION|__version__)\s*=\s*['"]\d""", text), f"version defined in {py}"


def _plan():
    return BookPlan(
        pdf_path="x.pdf", fingerprint="1:ab", page_count=20, mode=BookMode.SAMPLE_PAPERS,
        sections=[
            Section(1, 2, SectionKind.FRONT_MATTER, included=False),
            Section(3, 10, SectionKind.SAMPLE_PAPER, "Paper 1", "1", paired_with=2),
            Section(11, 20, SectionKind.MARKING_SCHEME, "Scheme 1", "1",
                    certainty=Certainty.CHECK, why="heading unclear", paired_with=1),
        ],
        fixes=[PageFix(4, FixKind.ROTATE, 180, "upside down")],
    )


def test_plan_round_trip_is_plain_json():
    p = _plan()
    d = json.loads(json.dumps(p.to_dict()))
    assert d["sections"][1]["kind"] == "sample_paper"
    q = BookPlan.from_dict(d)
    assert q == p
    assert q.sections[2].page_count == 10
    assert [s.title for s in q.needs_you()] == ["Scheme 1"]


def test_plan_check_catches_overlap_and_range():
    p = _plan()
    assert p.check() == []
    p.sections[2].start_page = 9
    p.sections.append(Section(19, 25))
    probs = p.check()
    assert any("inside the section before" in x for x in probs)
    assert any("outside 1-20" in x for x in probs)


def test_log_lines_are_json(tmp_path):
    import logging
    rec = logging.makeLogRecord({"name": "splitplus.t", "levelname": "ERROR", "msg": "boom", "book": "b.pdf"})
    line = json.loads(JsonLines().format(rec))
    assert line["msg"] == "boom" and line["book"] == "b.pdf" and line["level"] == "ERROR"
    assert get_logger("x").name == "splitplus.x"


def _plan_with_parts():
    return BookPlan(
        pdf_path="x.pdf", fingerprint="1:ab", page_count=20,
        sections=[
            Section(1, 9, SectionKind.CHAPTER, "One", "1", end_y=0.4, subsections=[
                SubSection(1, 0.0, SubKind.THEORY, "Theory"),
                SubSection(5, 0.55, SubKind.OBJECTIVE, "Multiple Choice Questions",
                           Certainty.CHECK, "heading half read", "MCQs")]),
            Section(9, 20, SectionKind.CHAPTER, "Two", "2", start_y=0.4),
        ])


def test_subsections_and_cuts_round_trip():
    p = _plan_with_parts()
    d = json.loads(json.dumps(p.to_dict()))
    assert d["sections"][0]["subsections"][1]["kind"] == "objective"
    assert d["sections"][1]["start_y"] == 0.4
    q = BookPlan.from_dict(d)
    assert q == p
    assert q.sections[0].subsections[1].label == "MCQs"
    assert [s.title for _, s in q.doubtful_subsections()] == ["Multiple Choice Questions"]
    # an old plan without the new fields still loads, with whole pages
    old = json.loads(json.dumps(_plan().to_dict()))
    for s in old["sections"]:
        for k in ("start_y", "end_y", "subsections"):
            s.pop(k)
    r = BookPlan.from_dict(old)
    assert r.sections[1].start_y == 0.0 and r.sections[1].end_y == 1.0 and r.sections[1].subsections == []


def test_section_part_round_trips_and_old_plans_load():
    p = _plan()
    p.sections[1].part = "Part B: Indian Economic Development"
    d = json.loads(json.dumps(p.to_dict()))
    assert d["sections"][1]["part"] == "Part B: Indian Economic Development"
    assert BookPlan.from_dict(d) == p
    for s in d["sections"]:
        s.pop("part")            # a plan saved before Parts existed
    assert all(s.part == "" for s in BookPlan.from_dict(d).sections)


def test_plan_check_with_mid_page_cuts():
    p = _plan_with_parts()
    assert p.check() == []
    p.sections[1].start_y = 0.3          # starts above where the first one ends
    assert any("inside the section before" in x for x in p.check())
    p.sections[1].start_y = 0.4
    p.sections[0].end_y = 1.0            # first one keeps the whole shared page
    assert any("inside the section before" in x for x in p.check())
    p = _plan_with_parts()
    p.sections[0].subsections.append(SubSection(9, 0.5, SubKind.ANSWERS, "Answers"))  # below the cut
    assert any("lies outside" in x for x in p.check())
    p = _plan_with_parts()
    p.sections[1].end_page, p.sections[1].start_page, p.sections[1].end_y = 9, 9, 0.2
    assert any("above where it starts" in x for x in p.check())


def test_plan_check_reports_gaps_whole_and_part_pages():
    """Review HIGH, 6 Dec 2026: check() caught overlaps but not gaps, so a plan that left
    part of the book in no file passed and exported. Every page region must be covered."""
    p = _plan_with_parts()
    assert p.check() == []
    p.sections[0].end_page, p.sections[0].end_y = 8, 0.4     # pages 8 (below 0.4) and 9 (above 0.4) lost
    probs = p.check()
    assert any("part of pages 8-9 is in no section" in x for x in probs), probs
    p = _plan_with_parts()
    p.sections[1].start_y = 0.6                              # a band of page 9 between the cuts
    assert any("part of page 9 is in no section" in x for x in p.check())
    p = _plan()
    p.sections[2].start_page = 13                            # pages 11-12 in nothing
    assert any("pages 11-12 are in no section" in x for x in p.check())
    p = _plan()
    p.sections[2].end_page = 19                              # the last page
    assert any("page 20 is in no section" in x for x in p.check())
    p = _plan()
    p.sections[0].start_page = 2                             # the first page
    assert any("page 1 is in no section" in x for x in p.check())
    p = _plan()
    p.sections[2].end_y = 0.5                                # the foot of the last page
    assert any("part of page 20 is in no section" in x for x in p.check())
    p = _plan()
    for s in p.sections:
        s.included = False                                   # left out on purpose is not lost
    assert p.check() == []
    assert BookPlan("x.pdf", "1:ab", 20).check() == []       # nothing planned yet: no gap to report
