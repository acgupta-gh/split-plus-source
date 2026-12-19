"""Fixes from the 2.9 audit (docs/AUDIT-2.9.md), step 1: the serious and medium findings.

Each test is named after its finding (B1, F1, T2...) and fails on the 2.9.0 code.
Off-screen; made-up books in tmp_path; nothing touches his data.
"""
from splitplus.models import BookPlan, Certainty, ListedChapter, Section, SectionKind
from splitplus.ui.chaptertable import Row, problems, rows_of, sections_from
from tests.test_ui_wiring import (PER, _export, _sure_book, make_backend, make_book,  # noqa: F401
                                  own_appdata, qapp, ready, wait_until)


def _sec(a, b, number="", title="", kind=SectionKind.CHAPTER, **kw):
    return Section(a, b, kind, title, number=number, certainty=kw.pop("certainty", Certainty.SURE), **kw)


# ---------------------------------------------------------------- B1

def test_b1_renaming_with_an_empty_number_keeps_the_plan_readable(make_backend, tmp_path):
    b = make_backend()
    e = _sure_book(b, tmp_path / "Book.pdf")
    b.selectSection(1)
    b.renameSection("Algebra, a new name", "")
    s = e.plan.sections[1]
    assert s.title == "Algebra, a new name" and s.number == ""
    assert isinstance(b.mismatchText, str)                    # 2.9.0: AttributeError on None.isdigit
    t = b.chapterTable
    t.open()
    assert t.isOpen and t.use()                               # 2.9.0: AttributeError in sections_from
    assert all(isinstance(x.number, str) for x in e.plan.sections)


# ---------------------------------------------------------------- B2

def _listed_book():
    plan = BookPlan("x.pdf", "fp", 40)
    plan.listed = [ListedChapter("1", "One", "", 3, 8), ListedChapter("2", "Two", "", 11, 8),
                   ListedChapter("3", "Three", "", 19, 8)]
    plan.sections = [_sec(1, 2, kind=SectionKind.FRONT_MATTER), _sec(3, 10, "1", "One"),
                     _sec(11, 14, "2", "Two"), _sec(15, 18, "", "Stray heading"),       # a stray cut inside 2
                     _sec(19, 26, "3", "Three"), _sec(27, 30, "", "Appendix", SectionKind.APPENDIX),
                     _sec(31, 35, "", "Project Work"), _sec(36, 40, "", "Answers")]
    return plan


def test_b2_sections_the_contents_page_does_not_list_keep_their_own_rows():
    plan = _listed_book()
    rows = rows_of(plan)
    assert [(r.title, r.text) for r in rows] == [
        ("One", "3"), ("Two", "11"), ("Three", "19"), ("Appendix", "27"), ("Project Work", "31"), ("Answers", "36")]
    out = sections_from(rows, plan.sections, 40)
    got = [(s.start_page, s.end_page, s.kind, s.title) for s in out]
    assert (19, 26, SectionKind.CHAPTER, "Three") in got                          # 2.9.0: Three ran to page 40
    assert (27, 30, SectionKind.APPENDIX, "Appendix") in got
    assert (31, 35, SectionKind.CHAPTER, "Project Work") in got and (36, 40, SectionKind.CHAPTER, "Answers") in got
    assert (11, 18, SectionKind.CHAPTER, "Two") in got                            # the stray cut joins its chapter


# ---------------------------------------------------------------- B4

def test_b4_an_empty_first_row_must_be_put_right():
    rows = [Row("1", "One", "", 8, ""), Row("2", "Two", "", 8, "11"), Row("3", "Three", "", 8, "19")]
    got = problems(rows, 30)
    assert got[0][1] is True and "remove the row" in got[0][0]             # 2.9.0: "No page yet.", allowed
    assert problems([Row("1", "One", "", 8, ""), Row("2", "Two", "", 8, "")], 30)[0] == ("No page yet.", False)
    assert problems([Row("1", "", "", 8, "3"), Row("2", "", "", 8, "")], 30)[1][1] is False   # joins the row above


# ---------------------------------------------------------------- F1, F2, F3 (Replace)

def _drawn_part(e):
    """A part line he drew in chapter 2, in a white gap of its second page."""
    import pymupdf

    from splitplus.models import SubKind, SubSection
    from splitplus.subsections import cutline
    ch = e.plan.sections[1]
    page = ch.start_page + 1
    with pymupdf.open(e.plan.pdf_path) as d:
        y, _ = cutline.snap(cutline.page_gaps(d[page - 1]), 0.5)
    ch.subsections.append(SubSection(page, y, SubKind.EXERCISES, "Exercise", short="Exercise", by_hand=True))


def _export_as(b, parts):
    finished = []
    b.exportFinished.connect(lambda text, ok: finished.append((text, ok)))
    b.exportAs(parts)
    assert wait_until(lambda: finished, timeout=60)
    assert finished[-1][1], finished
    return finished[-1][0]


def _pdfs(folder):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*.pdf"))


def test_f1_export_chapters_with_replace_keeps_the_parts_made_before(make_backend, tmp_path):
    b = make_backend()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "Book.pdf")
    _drawn_part(e)
    b._refresh_plan()
    b.setIfSplit(2)                                            # Replace, no question
    _export_as(b, True)
    folder = tmp_path / "Book"
    parts = [p for p in _pdfs(folder) if "/" in p]
    assert len(parts) == 2                                     # the chapter's two parts, in its folder
    _export_as(b, False)                                       # "Export chapters", Replace
    assert [p for p in _pdfs(folder) if "/" in p] == parts     # 2.9.0: deleted


def test_f2_replace_takes_away_the_old_file_of_a_renamed_chapter_and_says_so(make_backend, tmp_path):
    b = make_backend()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "Book.pdf")
    _export(b)
    folder = tmp_path / "Book"
    before = _pdfs(folder)
    old = next(p for p in before if "Algebra" in p)
    (folder / "his notes.pdf").write_bytes(b"%PDF-1.4 his own")   # not Split+'s: never touched
    b.selectSection(1)
    b.renameSection("Algebra Two", e.plan.sections[1].number)
    asked = []
    b.askExisting.connect(lambda text, missing: asked.append(text))
    b.requestExport()
    assert asked and "1 old file" in asked[0] and old.split("/")[-1] in asked[0]   # said before
    finished = []
    b.exportFinished.connect(lambda text, ok: finished.append(text))
    b.exportReplace()
    assert wait_until(lambda: finished, timeout=60)
    after = _pdfs(folder)
    assert old not in after                                    # 2.9.0: both names stayed
    assert any("Algebra Two" in p for p in after) and "his notes.pdf" in after
    assert len(after) == len(before) + 1                       # the renamed one replaces the old, plus his notes
    assert "1 old file from the last export removed" in finished[-1]


def test_f2_a_file_he_changed_since_is_not_taken_away(make_backend, tmp_path):
    b = make_backend()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "Book.pdf")
    _export(b)
    folder = tmp_path / "Book"
    old = next(p for p in folder.glob("*.pdf") if "Algebra" in p.name)
    old.write_bytes(old.read_bytes() + b"\n% his note\n")      # changed since that export
    b.selectSection(1)
    b.renameSection("Algebra Two", e.plan.sections[1].number)
    b.setIfSplit(2)
    _export(b)
    assert old.is_file()


def test_f3_another_book_with_the_same_name_is_never_written_over(make_backend, tmp_path):
    out = tmp_path / "out"
    b = make_backend()
    b.setOpenAfterExport(False)
    b.settings.output_dir = str(out)
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    first = _sure_book(b, tmp_path / "a" / "Accounts.pdf")
    _export(b)
    mine = {p: (out / "Accounts" / p).read_bytes() for p in _pdfs(out / "Accounts")}
    second = _sure_book(b, tmp_path / "b" / "Accounts.pdf", ["Partnership", "Goodwill", "Admission"])
    assert first.plan.fingerprint != second.plan.fingerprint
    b.selectBook(b._entries.index(second))
    asked = []
    b.askExisting.connect(lambda text, missing: asked.append(text))
    for choice in (0, 2):                                      # Ask me, then Replace always
        b.setIfSplit(choice)
        text, _ = _export(b)
        assert not asked                                       # 2.9.0: "This book already has files…"
        assert "another PDF" in text
        assert {p: (out / "Accounts" / p).read_bytes() for p in _pdfs(out / "Accounts")} == mine
    assert (out / "Accounts (2)").is_dir() and (out / "Accounts (3)").is_dir()


# ---------------------------------------------------------------- B3, B5, B6 (Undo, part search)

def _parts_of(e, i=1):
    return [(x.start_page, round(x.start_y, 3)) for x in e.plan.sections[i].subsections]


def test_b3_ctrl_z_of_an_edit_made_while_the_parts_were_found_keeps_the_guesses(make_backend, tmp_path):
    import threading

    from tests.test_ui_wiring import _with_parts
    gate, calls = threading.Event(), []

    def finder(path, plan, progress, cancel):
        calls.append(1)
        gate.wait(30)
        return _with_parts(path, plan)

    b = make_backend(part_finder=finder)
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: calls and e.has_plan)
    b.selectSection(1)
    b.renameSection(e.plan.sections[1].title, "7")            # a number: the chapters do not move
    gate.set()
    assert wait_until(lambda: ready(b, e) and e.parts_done)
    found = _parts_of(e)
    assert len(found) == 3 and len(calls) == 1
    b.undoEdit()
    assert e.plan.sections[1].number != "7"
    assert _parts_of(e) == found                               # 2.9.0: [] for good


def test_b3_ctrl_z_does_not_bring_back_a_guess_from_before_a_page_was_turned(make_backend, tmp_path):
    from splitplus.models import FixKind, PageFix
    from tests.test_ui_wiring import _with_parts
    b = make_backend(part_finder=_with_parts)
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: ready(b, e) and e.parts_done)
    mcq = e.plan.sections[1].subsections[1].start_page        # the guessed MCQs line's page
    b.selectSection(0)
    b.renameSection(e.plan.sections[0].title, "9")            # an edit made before the turn
    # the page checks turn that page; read again, its guess goes (a page that cannot be read)
    e.plan.fixes.append(PageFix(mcq, FixKind.ROTATE, 90, "Turned: the text ran sideways."))
    from splitplus.ui.models import _plan_shape
    b._turned_parts_done(e, e.generation, _plan_shape(e.plan), {mcq: 90}, {}, {mcq})
    assert mcq not in [p for p, _ in _parts_of(e)]
    b.undoEdit()
    assert e.plan.sections[0].number != "9"
    assert mcq not in [p for p, _ in _parts_of(e)]             # 2.9.0: the old guess came back, never read again


def test_b5_undo_learned_is_one_undo_step_and_keeps_his_changes(make_backend, tmp_path):
    from splitplus.models import SubKind, SubSection
    from splitplus.ui.books import BookState
    b = make_backend()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "book.pdf")
    ch = e.plan.sections[1]
    ch.subsections.append(SubSection(ch.start_page + 1, 0.0, SubKind.EXERCISES, "Exercise", short="Exercise",
                                     by_hand=True))
    _export(b)
    b.reanalyse()
    assert wait_until(lambda: e.state == BookState.HELD)
    b.addAnyway()
    assert wait_until(lambda: ready(b, e)) and e.learned is not None
    b.selectSection(2)
    b.renameSection("His own name", "")
    b.undoLearned()
    assert not any(x.by_hand for s in e.plan.sections for x in s.subsections)
    assert b.undoText                                          # 2.9.0: the Undo list was emptied
    b.undoEdit()                                               # back: what was learned and his rename
    assert any(x.by_hand for s in e.plan.sections for x in s.subsections)
    assert e.plan.sections[2].title == "His own name"
    b.undoEdit()                                               # and his rename is a step of its own still
    assert e.plan.sections[2].title != "His own name"


def test_b6_parts_asked_again_do_not_wait_for_the_page_checks(make_backend, tmp_path):
    import threading

    from tests.test_ui_wiring import _report, _with_parts
    held, first, calls = threading.Event(), threading.Event(), []

    def inspector(path, progress, cancel):
        held.wait(30)                                          # minutes on a scan
        return _report(path)

    def finder(path, plan, progress, cancel):
        calls.append(1)
        if len(calls) == 1:
            first.wait(30)
        return _with_parts(path, plan)

    b = make_backend(part_finder=finder, inspector=inspector)
    try:
        (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
        assert wait_until(lambda: e.has_plan and calls)
        b.selectSection(2)
        b.nudgeStart(-1)                     # he moves a start while the parts are found: asked again
        first.set()
        assert wait_until(lambda: len(calls) == 2 and e.parts_done, timeout=15)   # 2.9.0: waited for the checks
        assert e.quality_running
    finally:
        held.set()


# ================================================================ step 2: the LOW findings (mine)

def test_f7_closing_in_all_pages_reopens_there(make_backend, tmp_path):
    b = make_backend()
    b.saveWindowState(10, 10, 1200, 680, False, 6)             # All pages is view 6
    assert b.lastView == 6                                     # 2.9.0: 5 (By chapter)


def test_f9_replace_with_a_file_open_elsewhere_writes_nothing(make_backend, tmp_path):
    b = make_backend()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "Book.pdf")
    _export(b)
    folder = tmp_path / "Book"
    before = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    b.selectSection(0)
    b.renameSection(e.plan.sections[0].title, "5")             # the next export differs
    held = next(p for p in folder.glob("*.pdf") if "Algebra" in p.name)
    b.setIfSplit(2)
    finished = []
    b.exportFinished.connect(lambda text, ok: finished.append((text, ok)))
    with open(held, "rb"):                                     # a viewer showing it (no delete sharing)
        b.requestExport()
        assert wait_until(lambda: finished, timeout=60)
    text, ok = finished[-1]
    assert not ok and "open in another program" in text and "Nothing was written" in text
    assert {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()} == before   # 2.9.0: half new


def test_b7_fixed_for_you_undo_is_a_ctrl_z_step(make_backend, tmp_path):
    from splitplus.models import FixKind, PageFix
    b = make_backend()
    e = _sure_book(b, tmp_path / "Book.pdf")
    e.plan.fixes.append(PageFix(6, FixKind.DROP_BLANK, 0, "A blank page."))
    b._refresh_plan()
    b.selectSection(1)
    b.renameSection("Renamed", e.plan.sections[1].number)
    i = next(k for k, f in enumerate(e.plan.fixes) if f.page == 6)
    b.undoFix(i)
    assert not e.plan.fixes[i].applied
    b.undoEdit()                                               # 2.9.0: undid the rename instead
    assert e.plan.fixes[i].applied and e.plan.sections[1].title == "Renamed"
    b.undoEdit()
    assert e.plan.sections[1].title != "Renamed"


def test_b8_the_contents_check_comes_back_after_undo_of_the_table_and_analyse_again(make_backend, tmp_path):
    b = make_backend()
    e = _sure_book(b, tmp_path / "Book.pdf")
    t = b.chapterTable
    t.open()
    assert t.use() and e.table_used
    b.undoEdit()
    assert not e.table_used                                    # 2.9.0: stayed True
    t.open()
    assert t.use() and e.table_used
    b._reanalyse_now(e)
    assert not e.table_used
    assert wait_until(lambda: ready(b, e))


def test_b9_a_book_changed_after_export_is_not_called_exported(make_backend, tmp_path):
    b = make_backend()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "Book.pdf")
    _export(b)
    assert b._books.rows[0]["stateText"] == "Exported"
    b.selectSection(1)
    b.renameSection("Later change", e.plan.sections[1].number)
    assert b._books.rows[0]["stateText"] != "Exported"        # 2.9.0: still "Exported"


def test_b10_a_part_search_that_failed_is_not_no_parts_found(make_backend, tmp_path):
    def finder(path, plan, progress, cancel):
        raise RuntimeError("boom")
    b = make_backend(part_finder=finder)
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: ready(b, e)) and e.has_plan and not e.parts_running
    b.setSubsectionFiles(True)
    assert "could not be looked for" in b.exportPartsTip and "No parts found" not in b.exportPartsTip


def test_b11_looks_right_on_a_sure_chapter_adds_no_undo_step(make_backend, tmp_path):
    b = make_backend()
    _sure_book(b, tmp_path / "Book.pdf")
    b.selectSection(1)
    before = b.undoText
    b.markLooksRight()
    assert b.undoText == before                                # 2.9.0: an empty step


def test_t8_the_table_while_a_book_is_read_says_so(make_backend, tmp_path):
    import threading
    gate = threading.Event()

    def analyzer(pdf_path, mode_hint=None, progress=None, cancel=None):
        gate.wait(30)
        raise RuntimeError("stopped for the test")
    b = make_backend(analyzer=analyzer)
    said = []
    b.message.connect(said.append)
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    try:
        assert wait_until(lambda: b._entry() is e)
        b.chapterTable.open()
        assert said and "still being found" in said[-1]       # 2.9.0: "Add a book first."
    finally:
        gate.set()


def test_t9_front_pages_not_saved_is_said_plainly(make_backend, tmp_path):
    b = make_backend()
    e = _sure_book(b, tmp_path / "Book.pdf")
    first = e.plan.sections[0]
    first.start_page = 2
    e.plan.sections.insert(0, Section(1, 1, SectionKind.FRONT_MATTER, "Front matter"))
    b._refresh_plan()
    assert "front matter" not in b.planSummary and "front pages" in b.planSummary


def test_f5_a_damaged_settings_file_is_said_once_on_the_screen(make_backend, tmp_path):
    (tmp_path / "settings.json").write_text('{"output_dir": "C:/Bo', encoding="utf-8")
    b = make_backend()
    said = []
    b.message.connect(said.append)
    assert wait_until(lambda: any("settings file was damaged" in m for m in said), timeout=10)
    assert list(tmp_path.glob("settings.json.corrupt-*"))
