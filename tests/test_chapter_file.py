"""2.4 stage 5: a chapter (or part) file split later. The whole file is one chapter, it opens
straight into the parts editor, only HIS lines cut it, the parts go to a new folder beside it,
and the file itself (and the record of the export it came from) is never changed.
Off-screen; nothing on his screen."""
import copy
import hashlib
import json
import os
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from pathlib import Path  # noqa: E402

import pymupdf  # noqa: E402
import pytest  # noqa: E402

from splitplus.export import MANIFEST_NAME, ExportOptions, ExportStatus, export_book  # noqa: E402
from splitplus.export.exporter import whole_file_part_pattern  # noqa: E402
from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.library.splitfile import exported_info  # noqa: E402
from splitplus.models import Certainty, SubKind, SubSection  # noqa: E402
from splitplus.ui.models import _keep_hand_parts, whole_file_plan  # noqa: E402
from tests.test_ui_wiring import (_export, _sure_book, make_backend, make_book, own_appdata, qapp,  # noqa: E402,F401
                                  ready, wait_until)


def _sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _split_book(b, tmp_path):
    """A book split the normal way: returns (its folder, its first chapter file)."""
    _sure_book(b, tmp_path / "a.pdf")
    _export(b)
    folder = tmp_path / "a"
    return folder, folder / "a - Ch-01 - Sets and Functions.pdf"


def _add(b, path, **kw):
    (e,) = b.add_paths([path], **kw)
    assert wait_until(lambda: ready(b, e) and not e.parts_running) and e.has_plan, e.error
    return e


def _words(pdf: Path) -> list[str]:
    with pymupdf.open(pdf) as d:
        return [w for pg in d for w in pg.get_text("text").split()]   # clipped to the page as shown


def test_an_exported_chapter_file_opens_as_one_chapter_and_its_parts_go_beside_it(make_backend, tmp_path):
    b = make_backend()
    folder, chapter = _split_book(b, tmp_path)
    record = folder / MANIFEST_NAME
    before, record_before = _sha(chapter), _sha(record)
    history_before = len(b.library().records)

    e = _add(b, chapter)                                       # added as anything is: Split+ knows its own file
    assert e.whole_file and e.file_info is not None and e.file_info.kind == "chapter"
    (s,) = e.plan.sections
    assert (s.start_page, s.end_page, s.title) == (1, 4, "Sets and Functions")
    assert e.quality_done and not e.quality_running and not e.page_doubts       # no page checks again
    assert b.selectedBook == 1, "the chapter file comes to the front"
    ed = b.partsVm
    assert ed.isOpen and ed.wholeFile and ed.chapterTitle == "Sets and Functions"   # straight into the editor
    assert ed.folderText == chapter.stem and ed.asFiles
    assert "draw a line" in b._export_blocker().lower()          # nothing to write yet

    ed.place(2, 0.30)
    ed.rename("MCQs")
    ed.close()
    assert b.exportLabel == "Export 2 parts"
    _export(b)

    out = folder / chapter.stem
    assert sorted(p.name for p in out.iterdir()) == sorted([
        f"{chapter.stem} - Part 1.pdf", f"{chapter.stem} - Part 2 - MCQs.pdf", MANIFEST_NAME])
    assert _sha(chapter) == before, "the chapter file was changed"
    assert _sha(record) == record_before, "the record of the export it came from was changed"
    assert len(b.library().records) == history_before, "a chapter file is not a book of the history"
    # every word of the chapter is in exactly one part (the cut page's two halves in the two parts)
    w1, w2 = _words(out / f"{chapter.stem} - Part 1.pdf"), _words(out / f"{chapter.stem} - Part 2 - MCQs.pdf")
    assert sorted(w1 + w2) == sorted(_words(chapter))
    m = json.loads((out / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert [f["kind"] for f in m["files"]] == ["subsection", "subsection"] and m["options"]["whole_file"]
    assert m["options"]["preset"] == "lossless"                   # its pages copied as they are

    # a part file opened again is split the same way (its record sits beside it)
    part2 = out / f"{chapter.stem} - Part 2 - MCQs.pdf"
    info = exported_info(part2)
    assert info is not None and info.kind == "subsection"


def test_any_pdf_by_the_command_and_only_his_lines_cut(make_backend, tmp_path):
    b = make_backend()
    loose = make_book(tmp_path / "Loose chapter.pdf", ["Ledger"], per=5, toc=False)
    b.addChapterFiles([str(loose)])
    e = b._entries[-1]
    assert wait_until(lambda: ready(b, e) and not e.parts_running) and e.whole_file
    assert exported_info(loose) is None and e.plan.sections[0].title == "Loose chapter"
    s = e.plan.sections[0]
    # a guess of the finder sits there too: it must not cut (nothing is cut unless he accepts it)
    s.subsections.append(SubSection(4, 0.0, SubKind.EXERCISES, "Exercises", Certainty.SURE))
    b._refresh_plan()
    ed = b.partsVm
    assert ed.isOpen
    # the file-name choices show this file's real names ({book} is the file's own name)
    assert ed.namingOptions == ["Loose chapter - Part 2 - MCQs", "Part 2 - MCQs", "2 MCQs"]
    ed.place(3, 0.0)
    ed.close()
    assert b._hand_parts(e) == 2
    before = _sha(loose)
    _export(b)
    out = tmp_path / "Loose chapter"
    assert sorted(p.name for p in out.glob("*.pdf")) == ["Loose chapter - Part 1.pdf", "Loose chapter - Part 2.pdf"]
    assert _sha(loose) == before
    assert not (tmp_path / "Loose chapter - Index.pdf").exists() and not list(out.glob("*Index*"))


def test_a_book_is_still_a_book(make_backend, tmp_path):
    b = make_backend()
    e = _add(b, make_book(tmp_path / "book.pdf"))
    assert not e.whole_file and len(e.plan.sections) == 3


def test_the_part_search_keeps_the_lines_he_drew_meanwhile(make_backend, tmp_path):
    """The search's answer replaces each chapter's parts; a line he drew while it ran stays (and
    a guess at the very same place gives way to his)."""
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    s = e.plan.sections[0]
    found = copy.deepcopy(e.plan.sections)
    s.subsections = [SubSection(2, 0.3, SubKind.OBJECTIVE, "MCQs", Certainty.SURE, by_hand=True)]
    found[0].subsections = [SubSection(2, 0.3, SubKind.OBJECTIVE, "Objective", Certainty.CHECK),
                            SubSection(3, 0.0, SubKind.EXERCISES, "Exercises", Certainty.SURE)]
    _keep_hand_parts(e.plan.sections, found)
    assert [(x.start_page, x.title, x.by_hand) for x in found[0].subsections] == \
        [(2, "MCQs", True), (3, "Exercises", False)]


def test_the_exporter_refuses_what_could_harm_the_file(tmp_path):
    chapter = make_book(tmp_path / "ch.pdf", ["Ledger"], per=4, toc=False)
    plan = whole_file_plan(str(chapter), fingerprint(chapter), 4)
    o = ExportOptions(whole_file=True, book_name="ch", preset="lossless")
    r = export_book(plan, chapter, tmp_path, o)                    # no line drawn: nothing to write
    assert r.status == ExportStatus.FAILED and "nothing to write" in r.message.lower()
    plan.sections[0].subsections = [SubSection(2, 0.0, SubKind.OBJECTIVE, "MCQs"),     # the finder's guesses
                                    SubSection(3, 0.0, SubKind.EXERCISES, "Exercise")]  # never cut on their own
    r = export_book(plan, chapter, tmp_path, o)
    assert r.status == ExportStatus.FAILED and "nothing to write" in r.message.lower()
    plan.sections[0].subsections = [SubSection(3, 0.0, by_hand=True)]
    r = export_book(plan, chapter, tmp_path, ExportOptions(whole_file=True, book_subfolder=False))
    assert r.status == ExportStatus.FAILED and "new folder" in r.message     # never into its own folder
    assert sorted(p.name for p in tmp_path.iterdir()) == ["ch.pdf"]
    r = export_book(plan, chapter, tmp_path, o)
    assert r.status == ExportStatus.DONE and [f.path.name for f in r.files] == ["ch - Part 1.pdf", "ch - Part 2.pdf"]
    assert [f.source_ranges for f in r.files] == [[[1, 2]], [[3, 4]]]


@pytest.mark.parametrize("pattern, numbered, want", [
    ("{book} - Ch-{num} - Part {pnum} - {part}", True, "{book} - Part {pnum} - {part}"),
    ("Part {pnum} - {part}", False, "Part {pnum} - {part}"),
    ("{num}.{pnum} {part}", True, "{num}.{pnum} {part}"),
    ("{num}.{pnum} {part}", False, "{pnum} {part}"),
])
def test_part_names_for_a_chapter_file(pattern, numbered, want):
    assert whole_file_part_pattern(pattern, numbered) == want


def test_a_record_that_cannot_be_read_means_a_book(tmp_path):
    pdf = make_book(tmp_path / "x.pdf", ["A"], per=1, toc=False)
    (tmp_path / MANIFEST_NAME).write_text("{not json", encoding="utf-8")
    assert exported_info(pdf) is None
    (tmp_path / MANIFEST_NAME).write_text(json.dumps({"files": [{"name": "other.pdf"}]}), encoding="utf-8")
    assert exported_info(pdf) is None


def test_a_line_drawn_while_the_guesses_are_still_coming_stays(make_backend, tmp_path):
    """The editor opens at once; the finder's guesses arrive a moment later and must not wipe
    a line he drew meanwhile (their answer replaces each chapter's parts)."""
    go = threading.Event()

    def slow_finder(path, plan, progress=None, cancel=None):
        assert go.wait(30)
        out = copy.deepcopy(plan)
        out.sections[0].subsections = [SubSection(4, 0.0, SubKind.EXERCISES, "Exercises", Certainty.SURE)]
        return out

    b = make_backend(part_finder=slow_finder)
    chapter = make_book(tmp_path / "ch.pdf", ["Ledger"], per=5, toc=False)
    b.addChapterFiles([str(chapter)])
    e = b._entries[-1]
    assert wait_until(lambda: e.has_plan and b.partsVm.isOpen) and e.parts_running
    b.partsVm.place(3, 0.0)
    go.set()
    assert wait_until(lambda: e.parts_done)
    assert [(x.start_page, x.by_hand) for x in e.plan.sections[0].subsections] == [(3, True), (4, False)]


def test_guesses_far_down_a_chapter_file_are_listed_and_reachable(make_backend, tmp_path):
    """10 Dec 2026, his own 56-page chapter file (publisher DEF): the finder found 8 parts, but the first
    dashed guess was on p. 36 and the parts list showed only "Part 1 Theory pp. 1-56", so he
    saw no guess at all. Every guess is now a row of the list; clicking it goes to its page."""
    def finder(path, plan, progress=None, cancel=None):
        out = copy.deepcopy(plan)
        s = out.sections[0]
        s.subsections = [SubSection(1, 0.0, SubKind.THEORY, "Theory", Certainty.SURE),
                         SubSection(8, 0.0, SubKind.OBJECTIVE, "Multiple Choice Questions", Certainty.SURE),
                         SubSection(9, 0.5, SubKind.EXERCISES, "Practical Problems", Certainty.CHECK)]
        return out

    b = make_backend(part_finder=finder)
    chapter = make_book(tmp_path / "ch.pdf", ["Depreciation"], per=10, toc=False)
    b.addChapterFiles([str(chapter)])
    e = b._entries[-1]
    ed = b.partsVm
    assert wait_until(lambda: e.has_plan and ed.isOpen and e.parts_done)
    rows = [(r["n"], r["name"], r["rangeText"], r["guess"]) for r in ed.parts.rows]
    assert rows == [(1, "Theory", "pp. 1-10", False),
                    (0, "Multiple Choice Questions", "p. 8", True),
                    (0, "Practical Problems", "p. 9", True)], rows
    assert ed.guessesListed == 2                 # the part at the top is Part 1, not a guess
    key = ed.parts.rows[1]["key"]
    ed.select(key)                               # a click on the row
    assert ed.selectedPage == 8 and ed.selectedIsGuess and ed.parts.rows[1]["selected"]
    ed.keep()                                    # Enter: it becomes his line, a part, not a guess row
    assert [(r["n"], r["guess"]) for r in ed.parts.rows] == [(1, False), (2, False), (0, True)]
    assert ed.guessesListed == 1
