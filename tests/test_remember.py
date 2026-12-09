"""His part lines and page turns come back when he opens the same book again (2.4,
his pick 9 Dec 2026). They are saved with the export record (corrections.py), as his
chapter starts already were, and put back by learned.apply_learned."""
from __future__ import annotations

import pytest

from splitplus.library import corrections, learned
from splitplus.models import BookPlan, Certainty, Section, SectionKind, SubKind, SubSection


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))


def plan_of(pages=40, fp="1:book"):
    secs = [Section(1, 3, SectionKind.FRONT_MATTER, "Contents", certainty=Certainty.SURE),
            Section(4, 20, SectionKind.CHAPTER, "Motion", "1", certainty=Certainty.SURE),
            Section(21, pages, SectionKind.CHAPTER, "Force", "2", certainty=Certainty.SURE)]
    plan = BookPlan(pdf_path="C:/books/12A_WB_TB_ABC_2025-26_3.pdf", fingerprint=fp, page_count=pages,
                    sections=secs)
    assert plan.check() == []
    return plan


def _export(plan, base, turns=None):
    starts = corrections.starts_of(plan.sections)
    corrections.record(plan.fingerprint, "Book", plan.page_count, starts, starts, base=base,
                       hand_parts=corrections.hand_parts_of(plan.sections), turns=turns or {})


def _his(plan):
    ch1, ch2 = plan.sections[1], plan.sections[2]
    ch1.subsections.append(SubSection(9, 0.42, SubKind.OBJECTIVE, "MCQs", short="MCQs", by_hand=True))
    ch1.subsections.append(SubSection(15, 0.0, SubKind.EXERCISES, "Exercise", short="Exercise", by_hand=True))
    ch2.subsections.append(SubSection(30, 0.6, SubKind.THEORY, "", by_hand=True))
    ch2.subsections.append(SubSection(33, 0.0, SubKind.ANSWERS, "Answers", certainty=Certainty.CHECK))  # a guess
    return plan


def test_his_part_lines_and_turns_come_back(tmp_path):
    _export(_his(plan_of()), tmp_path, turns={5: 90, 12: 270, 13: 0})
    fresh = plan_of()
    got = learned.apply_learned(fresh, "Book", base=tmp_path)
    assert got.origin == "book"
    hand = [(s.start_page, s.start_y, s.short, s.by_hand) for sec in fresh.sections for s in sec.subsections]
    assert hand == [(9, 0.42, "MCQs", True), (15, 0.0, "Exercise", True), (30, 0.6, "", True)]
    assert fresh.sections[1].subsections[0].kind == SubKind.OBJECTIVE
    assert got.turns == {5: 90, 12: 270}                  # a page not turned is not recorded
    assert sum("part line" in c for c in got.changes) == 3
    # the chapters themselves are untouched: still his, not re-marked
    assert [s.source for s in fresh.sections] == [s.source for s in plan_of().sections]


def test_only_his_lines_are_recorded_not_the_finders_guesses(tmp_path):
    plan = _his(plan_of())
    assert [d["page"] for d in corrections.hand_parts_of(plan.sections)] == [9, 15, 30]


def test_a_line_where_the_finder_guessed_replaces_the_guess(tmp_path):
    _export(_his(plan_of()), tmp_path)
    fresh = plan_of()
    fresh.sections[1].subsections.append(SubSection(9, 0.42, SubKind.THEORY, "Examples", certainty=Certainty.CHECK))
    learned.apply_learned(fresh, "Book", base=tmp_path)
    at9 = [s for s in fresh.sections[1].subsections if s.start_page == 9]
    assert len(at9) == 1 and at9[0].by_hand and at9[0].short == "MCQs"


def test_a_line_at_a_chapters_own_top_is_not_added(tmp_path):
    plan = plan_of()
    plan.sections[2].subsections.append(SubSection(21, 0.0, SubKind.THEORY, "Theory", by_hand=True))
    _export(plan, tmp_path)
    fresh = plan_of()
    learned.apply_learned(fresh, "Book", base=tmp_path)
    assert fresh.sections[2].subsections == []


def test_another_page_count_puts_nothing_back(tmp_path):
    _export(_his(plan_of()), tmp_path, turns={5: 90})
    fresh = plan_of(pages=41)
    got = learned.apply_learned(fresh, "Book", base=tmp_path)
    assert got.turns == {} and all(not s.subsections for s in fresh.sections)


def test_an_old_record_without_parts_or_turns_still_loads(tmp_path):
    plan = plan_of()
    starts = corrections.starts_of(plan.sections)
    corrections.record(plan.fingerprint, "Book", plan.page_count, starts, starts, base=tmp_path)
    rec = corrections.load(plan.fingerprint, tmp_path)
    for s in rec["sessions"]:                             # as a 2.3 record: neither field
        s.pop("hand_parts", None)
        s.pop("turns", None)
    got = learned.apply_same_book(plan_of(), rec)
    assert got == [] and learned.turns_of(rec) == {}
