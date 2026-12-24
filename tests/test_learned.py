"""Learned layouts (2.1 part 2): his earlier fixes put back on a new plan.

Records are written by corrections.record, as an export writes them, into
tmp_path; the real corrections folder is never touched."""
import copy

import pytest

from splitplus.library import corrections, learned
from splitplus.models import BookMode, BookPlan, Certainty, Section, SectionKind, Suggestion


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))


def plan_of(starts, pages, fp="1:book", path="C:/books/12A_WB_TB_ABC_2025-26_3.pdf", kinds=None, titles=None):
    secs = []
    for i, p in enumerate(starts):
        end = (starts[i + 1] - 1) if i + 1 < len(starts) else pages
        kind = (kinds or {}).get(p, SectionKind.FRONT_MATTER if p == 1 else SectionKind.CHAPTER)
        secs.append(Section(start_page=p, end_page=end, kind=kind,
                            title=(titles or {}).get(p, f"Chapter at {p}"),
                            certainty=Certainty.CHECK if p % 2 else Certainty.SURE, source="heading"))
    plan = BookPlan(pdf_path=path, fingerprint=fp, page_count=pages, sections=secs)
    assert plan.check() == []
    return plan


def export(plan, base, book, left_out=()):
    """What an export records: the engine's starts against his final plan."""
    return corrections.record(plan.fingerprint, book, plan.page_count, engine_starts[plan.fingerprint],
                              corrections.starts_of(plan.sections), left_out=left_out, base=base)


engine_starts: dict = {}


def engine(plan):
    engine_starts[plan.fingerprint] = corrections.starts_of(plan.sections)
    return plan


# ------------------------------------------------------------------ same book

def test_same_book_gets_his_last_export_back(tmp_path):
    base = tmp_path / "corr"
    first = engine(plan_of([1, 5, 10, 15, 20], 25))
    # his fixes: 5 -> 4, 15 is not a start, a start at 18, chapter at 10 renamed, 20 left out
    mine = plan_of([1, 4, 10, 18, 20], 25, titles={10: "Real title"})
    export(BookPlan(first.pdf_path, first.fingerprint, 25, sections=mine.sections), base, "ABC", left_out=[20])

    again = plan_of([1, 5, 10, 15, 20], 25)
    again.suggestions = [Suggestion(page=18, title="maybe"), Suggestion(page=7, title="other")]
    got = learned.apply_learned(again, "12A_WB_TB_ABC_2025-26_3", base=base, records=[])
    assert got.origin == "book" and got.count >= 4
    assert [s.start_page for s in again.sections] == [1, 4, 10, 18, 20]
    assert again.sections[2].title == "Real title"
    assert [s.included for s in again.sections] == [True, True, True, True, False]
    assert again.check() == []
    changed = [s for s in again.sections if s.source == learned.SOURCE]
    assert changed and all(s.certainty == Certainty.SURE and "earlier fix" in s.why for s in changed)
    assert [g.page for g in again.suggestions] == [7]       # 18 is a start now
    assert "applied" in got.message("ABC") and "Undo learned" in got.message("ABC")


def test_same_book_with_another_page_count_is_left_alone(tmp_path):
    base = tmp_path / "corr"
    first = engine(plan_of([1, 5, 10], 20))
    export(BookPlan(first.pdf_path, first.fingerprint, 20, sections=plan_of([1, 6, 10], 20).sections), base, "X")
    other = plan_of([1, 5, 10], 21)          # same fingerprint cannot really differ; guard anyway
    before = copy.deepcopy(other.sections)
    got = learned.apply_learned(other, "X", base=base, records=[])
    assert got.count == 0 and other.sections == before


def test_nothing_changed_means_nothing_learned(tmp_path):
    base = tmp_path / "corr"
    first = engine(plan_of([1, 5, 10], 20))
    export(first, base, "X")
    again = plan_of([1, 5, 10], 20)
    before = copy.deepcopy(again.sections)
    got = learned.apply_learned(again, "X", base=base, records=[])
    assert got.count == 0 and got.origin == "" and again.sections == before


def test_an_invalid_result_is_undone(tmp_path, monkeypatch):
    base = tmp_path / "corr"
    first = engine(plan_of([1, 5, 10], 20))
    export(BookPlan(first.pdf_path, first.fingerprint, 20, sections=plan_of([1, 6, 10], 20).sections), base, "X")

    def breaks(plan, rec, chapter_file=False):
        plan.sections[1].end_page = 3                  # leaves pages in no section
        return ["broken"]
    monkeypatch.setattr(learned, "apply_same_book", breaks)
    again = plan_of([1, 5, 10], 20)
    before = copy.deepcopy(again.sections)
    got = learned.apply_learned(again, "X", base=base, records=[])
    assert got.count == 0 and again.sections == before


def test_pairs_survive_a_removed_start(tmp_path):
    base = tmp_path / "corr"
    kinds = {1: SectionKind.FRONT_MATTER, 3: SectionKind.CHAPTER, 6: SectionKind.SAMPLE_PAPER,
             10: SectionKind.MARKING_SCHEME}
    first = plan_of([1, 3, 6, 10], 14, kinds=kinds)
    first.mode = BookMode.SAMPLE_PAPERS
    first.sections[2].paired_with, first.sections[3].paired_with = 3, 2
    engine(first)
    mine = copy.deepcopy(first)
    del mine.sections[1]                              # 3 was not a start
    mine.sections[0].end_page = 5
    mine.sections[1].paired_with, mine.sections[2].paired_with = 2, 1
    export(mine, base, "SP")
    again = copy.deepcopy(first)
    learned.apply_learned(again, "SP", base=base, records=[])
    assert [s.start_page for s in again.sections] == [1, 6, 10]
    assert again.sections[1].paired_with == 2 and again.sections[2].paired_with == 1


# ------------------------------------------------------------------ same publisher

def corrected_book(base, name, fp, moved, pages=40, starts=(1, 6, 12, 20, 30)):
    """A book of publisher ABC (or the name's) where he moved the starts in `moved` one page earlier."""
    p = engine(plan_of(list(starts), pages, fp=fp, path=f"C:/b/{name}.pdf"))
    mine = [s - 1 if s in moved else s for s in starts]
    export(BookPlan(p.pdf_path, fp, pages, sections=plan_of(mine, pages).sections), base, name)


def test_a_shift_he_always_makes_becomes_a_publisher_rule(tmp_path):
    base = tmp_path / "corr"
    corrected_book(base, "12A_WB_TB_ABC_2025-26_1", "1:a", moved={6, 12, 20, 30})
    corrected_book(base, "12A_WB_TB_ABC_2025-26_2", "1:b", moved={6, 12, 20})       # 7 of 8 = 0.875
    corrected_book(base, "12A_WB_TB_PQR_2", "1:c", moved=set())                       # another publisher
    new = plan_of([1, 8, 15, 22], 30, fp="1:new", path="C:/b/12A_WB_TB_ABC_2025-26_3.pdf")
    got = learned.apply_learned(new, "12A_WB_TB_ABC_2025-26_3", base=base)
    assert got.origin == "publisher"
    assert [(r.kind, r.shift, r.made, r.of) for r in got.rules] == [("chapter", -1, 7, 8)]
    assert [s.start_page for s in new.sections] == [1, 7, 14, 21]
    assert new.sections[0].source != learned.SOURCE                 # front matter only lost its end
    assert all(s.source == learned.SOURCE and "ABC books" in s.why for s in new.sections[1:])
    assert new.check() == []


def test_no_rule_without_enough_or_consistent_evidence(tmp_path):
    base = tmp_path / "corr"
    corrected_book(base, "12A_WB_TB_ABC_2025-26_1", "1:a", moved={6, 12})              # 2 of 4: too few
    assert learned.shift_rules(corrections.all_records(base), ("ABC", "TB")) == []
    corrected_book(base, "12A_WB_TB_ABC_2025-26_2", "1:b", moved={6, 12, 20})          # 5 of 8 < 0.8
    assert learned.shift_rules(corrections.all_records(base), ("ABC", "TB")) == []
    # another publisher's rule never reaches ABC, and a plain name gets none
    assert learned.publisher_key("My own notes") is None
    new = plan_of([1, 8, 15], 30, fp="1:new", path="C:/b/My own notes.pdf")
    before = copy.deepcopy(new.sections)
    assert learned.apply_learned(new, "My own notes", base=base).count == 0 and new.sections == before


def test_the_book_itself_is_not_its_own_evidence(tmp_path):
    base = tmp_path / "corr"
    corrected_book(base, "12A_WB_TB_ABC_2025-26_1", "1:a", moved={6, 12, 20, 30})
    rules = learned.shift_rules(corrections.all_records(base), ("ABC", "TB"), exclude_fp="1:a")
    assert rules == []


def test_a_move_is_one_fix_and_the_section_before_keeps_its_badge(tmp_path):
    base = tmp_path / "corr"
    first = engine(plan_of([1, 5, 10], 20))
    export(BookPlan(first.pdf_path, first.fingerprint, 20, sections=plan_of([1, 6, 10], 20).sections), base, "X")
    again = plan_of([1, 5, 10], 20)
    again.sections[0].certainty = Certainty.CHECK
    got = learned.apply_learned(again, "X", base=base, records=[])
    assert got.changes == ["p. 5 -> p. 6: 'Chapter at 6' moved"]     # his title for it
    assert again.sections[0].certainty == Certainty.CHECK and again.sections[0].source != learned.SOURCE
    assert again.sections[1].source == learned.SOURCE


# ------------------------------------------------------------------ fresh review, 7 Dec (2.1)

def test_a_moved_start_keeps_its_printed_number_part_and_pair(tmp_path):
    """Review finding 2: a replayed move used to make a new section with no number and no
    partner, so the file was named by counting and the marking scheme lost its paper."""
    base = tmp_path / "corr"
    kinds = {1: SectionKind.FRONT_MATTER, 3: SectionKind.CHAPTER, 6: SectionKind.SAMPLE_PAPER,
             10: SectionKind.MARKING_SCHEME}
    first = plan_of([1, 3, 6, 10], 14, kinds=kinds)
    first.mode = BookMode.SAMPLE_PAPERS
    first.sections[1].number, first.sections[1].part = "18", "Part B"
    first.sections[2].number, first.sections[3].number = "Paper 4", "Paper 4"
    first.sections[2].paired_with, first.sections[3].paired_with = 3, 2
    engine(first)
    mine = copy.deepcopy(first)                      # he moved the chapter 3 -> 2 and the paper 6 -> 5
    mine.sections[0].end_page, mine.sections[1].start_page = 1, 2
    mine.sections[1].end_page, mine.sections[2].start_page = 4, 5
    export(mine, base, "SP")
    again = copy.deepcopy(first)
    got = learned.apply_learned(again, "SP", base=base, records=[])
    assert [s.start_page for s in again.sections] == [1, 2, 5, 10]
    ch, paper, scheme = again.sections[1], again.sections[2], again.sections[3]
    assert (ch.number, ch.part) == ("18", "Part B")
    assert paper.number == "Paper 4" and paper.kind == SectionKind.SAMPLE_PAPER
    assert paper.paired_with == 3 and scheme.paired_with == 2
    assert got.count == 2 and again.check() == []


def test_a_publisher_rule_does_not_clear_the_engines_doubt(tmp_path):
    """Review finding 3: a shift learned from OTHER books is a guess for this one; a start
    the engine was unsure of stays in Needs you."""
    base = tmp_path / "corr"
    corrected_book(base, "12A_WB_TB_ABC_2025-26_1", "1:a", moved={6, 12, 20, 30})
    corrected_book(base, "12A_WB_TB_ABC_2025-26_2", "1:b", moved={6, 12, 20})
    new = plan_of([1, 8, 15, 22], 30, fp="1:new", path="C:/b/12A_WB_TB_ABC_2025-26_3.pdf")
    was = {s.start_page - 1: s.certainty for s in new.sections}
    learned.apply_learned(new, "12A_WB_TB_ABC_2025-26_3", base=base)
    moved = new.sections[1:]
    assert [s.start_page for s in moved] == [7, 14, 21]
    assert [s.certainty for s in moved] == [was[7], was[14], was[21]]
    assert Certainty.CHECK in [s.certainty for s in moved]          # 15 was CHECK in plan_of
    assert all(s.source == learned.SOURCE for s in moved)


def test_a_number_he_typed_comes_back_with_the_book(tmp_path):
    """Review of 2.14.2, point 7: the record had no number, so the file names lost it."""
    base = tmp_path / "corr"

    def numbered(starts, numbers):
        plan = plan_of(starts, 25)
        for s, n in zip(plan.sections, numbers):
            s.number = n
        return plan
    first = engine(numbered([1, 5, 10, 15], ["", "1", "2", "8"]))
    # 3 typed for a misread 8; chapter 1 moved a page and numbered 11; a new start with a number; 2 kept
    mine = numbered([1, 4, 10, 15, 20], ["", "11", "2", "3", "4"])
    d = export(BookPlan(first.pdf_path, first.fingerprint, 25, sections=mine.sections), base, "ABC")
    assert d.renumbered == [{"page": 4, "from": "1", "to": "11"}, {"page": 15, "from": "8", "to": "3"}]
    again = numbered([1, 5, 10, 15], ["", "1", "II", "8"])          # Split+ reads chapter 2's another way now
    got = learned.apply_learned(again, "ABC", base=base, records=[])
    assert [(s.start_page, s.number) for s in again.sections] == [
        (1, ""), (4, "11"), (10, "II"), (15, "3"), (20, "4")]
    assert any("number '3'" in c for c in got.changes)


def test_a_number_he_cleared_stays_cleared_and_an_old_record_changes_none(tmp_path):
    import json
    base = tmp_path / "corr"
    first = engine(plan_of([1, 5, 10], 20))
    first.sections[1].number, first.sections[2].number = "1", "2"
    engine(first)
    mine = copy.deepcopy(first)
    mine.sections[2].number = ""
    export(mine, base, "ABC")
    again = copy.deepcopy(first)
    learned.apply_learned(again, "ABC", base=base, records=[])
    assert [s.number for s in again.sections] == ["", "1", ""]
    # recorded before 2.14.3: no numbers in it at all
    (path,) = base.glob("*.json")
    rec = json.loads(path.read_text(encoding="utf-8"))
    for group in [*rec["engine_starts"].values(), *(x["final_starts"] for x in rec["sessions"])]:
        for start in group:
            del start["number"]
    for x in rec["sessions"]:
        del x["renumbered"]
    path.write_text(json.dumps(rec), encoding="utf-8")
    old = copy.deepcopy(first)
    assert learned.apply_learned(old, "ABC", base=base, records=[]).count == 0
    assert [s.number for s in old.sections] == ["", "1", "2"]
