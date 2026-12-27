"""What must go on working while other things change (25 Dec 2026): how a chapter is cut into parts,
the files an export writes, what counts as not exported yet, Undo and Redo, work saved by 2.15.0,
Export all ready. Each test goes through the app's own Backend or the export itself; made-up books,
off-screen. The chapter finder, part finder and page checks are stand-ins, so the answers are known."""
import copy
import csv
import hashlib
import json
import os
import random
import re
import threading
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402

from splitplus.export import MANIFEST_NAME, ExportOptions, ExportStatus, export_book  # noqa: E402
from splitplus.export.exporter import ExportResult, chapter_parts, part_left_out, part_rows  # noqa: E402
from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.library import corrections  # noqa: E402
from splitplus.library.chapters import read_split_book  # noqa: E402
from splitplus.library.openbooks import OpenBooks  # noqa: E402
from splitplus.models import (BookPlan, Certainty, FixKind, PageFix, Section, SectionKind, SubKind,  # noqa: E402
                              SubSection, Suggestion)
from splitplus.pageedits import PageEdits  # noqa: E402
from splitplus.quality.book import NeedsYou, QualityReport  # noqa: E402
from splitplus.ui import backend_export as ui_export  # noqa: E402
from splitplus.ui.books import BookState  # noqa: E402
from splitplus.ui.settings import Settings  # noqa: E402
from tests.test_redo import _settled, whole  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp, wait_until  # noqa: E402,F401

LINES = 12                                       # printed on each page, 40 points apart
TITLES = ["Sets and Functions", "Algebra Basics", "Coordinate Geometry"]       # 4 pages each: 1-4, 5-8, 9-12


def line_y(k):
    return (56 + 40 * k) / 595                   # the middle of printed line k


def gap(k):
    return (76 + 40 * k) / 595                   # the white between lines k and k + 1


def make_pdf(path, word="w", pages=12):
    """A book whose every printed line says which one it is: "w-3-0" is line 0 of page 3."""
    with pymupdf.open() as doc:
        for p in range(1, pages + 1):
            page = doc.new_page(width=420, height=595)
            for k in range(LINES):
                page.insert_text((50, 60 + 40 * k), f"{word}-{p}-{k}", fontsize=10)
        doc.save(str(path))
    return path


def words(path):
    """The printed lines of each page of a file, as shown (a cut page shows only its band)."""
    with pymupdf.open(path) as d:
        return [pg.get_text("text").split() for pg in d]


def pdfs(folder):
    """{name in the folder: its pages' lines}, the index left out."""
    folder = Path(folder)
    return {p.relative_to(folder).as_posix(): words(p) for p in sorted(folder.rglob("*.pdf")) if "Index" not in p.name}


def full(*pages, word="w"):
    return [[f"{word}-{p}-{k}" for k in range(LINES)] for p in pages]


def band(page, a, z, word="w"):
    return [f"{word}-{page}-{k}" for k in range(a, z)]


def P(page, y, name, kind=SubKind.OBJECTIVE, **kw):
    return SubSection(page, y, kind, name, short=name, **kw)


def ch(a, b, title, number="", **kw):
    return Section(a, b, title=title, number=number, **kw)


# ------------------------------------------------------------------- how a chapter is cut

def expected_parts(s, only_hand=False, rescans=()):
    """The rule in its plainest form: each printed line belongs to the last line that cuts above it.
    [(the part line or None, [(page, k)...])...]."""
    start, end = (s.start_page, s.start_y), (s.end_page, s.end_y)
    cuts = []
    for x in sorted(s.subsections, key=lambda x: (x.start_page, x.start_y)):
        if x.by_hand or (x.cut and not only_hand and not s.hand_only):
            at = (x.start_page, x.start_y)
            if not x.by_hand and x.start_page in rescans:
                at = max(start, (x.start_page, 0.0))
                if any(a == at and c.by_hand for a, c in cuts):
                    continue
            cuts.append((at, x))
    if not cuts or cuts[0][0] > start:
        cuts.insert(0, (start, next((x for x in s.subsections if (x.start_page, x.start_y) == start), None)))
    out = [(x, []) for _at, x in cuts]
    for p in range(s.start_page, s.end_page + 1):
        for k in range(LINES):
            at = (p, line_y(k))
            if start <= at < end:
                out[max(i for i, (a, _x) in enumerate(cuts) if a <= at)][1].append((p, k))
    return [(x, got) for x, got in out if got]


def random_chapter(rnd, first=(1, 0.0), last=None, rescans=(), name="N"):
    """Part lines in white gaps, one at most in each; none a hair from the chapter's start."""
    last = last or (first[0] + rnd.randint(1, 4), rnd.choice([1.0, 1.0, gap(rnd.randint(3, 9))]))
    s = ch(first[0], last[0], f"{name} chapter", start_y=first[1], end_y=last[1])
    spots = [(p, y) for p in range(first[0], last[0] + 1) for y in (0.0, gap(1), gap(4), gap(7), gap(10))
             if first < (p, y) < last and abs(p + y - first[0] - first[1]) > 0.05]
    spots = rnd.sample(spots, min(len(spots), rnd.randint(0, 5)))
    if rnd.random() < 0.4:
        spots.append(first)
    for i, (p, y) in enumerate(sorted(spots)):
        s.subsections.append(P(p, y, f"{name}{i}", rnd.choice(list(SubKind)), cut=rnd.random() < 0.8,
                               by_hand=rnd.random() < 0.3 and not (p in rescans and y > 0),
                               left_out=rnd.random() < 0.2))
    s.first_left_out = rnd.random() < 0.1
    return s


def in_part(part):
    p0, y0, p1, y1, _sub = part
    return [(p, k) for p in range(p0, p1 + 1) for k in range(LINES) if (p0, y0) <= (p, line_y(k)) < (p1, y1)]


@pytest.mark.parametrize("which", ["every line", "only his", "rescans"])
def test_the_parts_hold_every_bit_of_the_chapter_once_and_in_order(which):
    rnd, cut = random.Random(11), 0
    for n in range(400):
        first = (rnd.randint(1, 3), rnd.choice([0.0, 0.0, gap(2)]))
        rescans = {rnd.randint(first[0], first[0] + 4) for _ in range(2)} if which == "rescans" else set()
        s = random_chapter(rnd, first, rescans=rescans)
        only = True if which == "only his" and n % 2 else None       # said by the export, or by the chapter itself
        s.hand_only = which == "only his" and not only
        was, parts = copy.deepcopy(s), chapter_parts(s, only_hand=only, rescans=rescans)
        want = expected_parts(s, bool(only), rescans)
        assert [(p[4], in_part(p)) for p in parts] == want, (n, s)
        assert parts[0][:2] == first and parts[-1][2:4] == (s.end_page, s.end_y)
        for a, b in zip(parts, parts[1:]):                         # no crack between two parts either
            assert (a[2], a[3]) == (b[0], b[1]) or (a[2] + 1, a[3], b[1]) == (b[0], 1.0, 0.0), (n, s)
        assert s == was, "cutting changed the chapter"
        assert [part_left_out(s, p[4]) for p in parts] == [x.left_out if x else s.first_left_out for x, _ in want]
        rows = part_rows(s, only_hand=only, ed=PageEdits(replaced={p: None for p in rescans}))
        assert [(sub, [(p, k) for p, a, b in own for k in range(LINES) if a <= line_y(k) < b]) for sub, own in rows] \
            == (want if len(want) > 1 else [])
        s.keep_whole = True
        assert chapter_parts(s, only_hand=only, rescans=rescans) == [(*first, s.end_page, s.end_y, None)]
        cut += len(parts) > 1
    assert cut > 100


# ------------------------------------------------------------------- the files of an export

def go(plan, out, **opts):
    opts.setdefault("subsection_files", True)
    r = export_book(plan, Path(plan.pdf_path), out, ExportOptions(**opts))
    assert r.ok, r.message
    return r


def plan_for(pdf, *secs, pages=12, **kw):
    return BookPlan(str(pdf), fingerprint(pdf), pages, sections=list(secs), **kw)


def test_random_books_every_printed_line_is_in_one_chapter_and_one_part(tmp_path):
    pdf, seen = make_pdf(tmp_path / "Book.pdf"), 0
    for seed in range(4):
        rnd = random.Random(seed)
        edges = sorted((p, rnd.choice([0.0, gap(5)])) for p in rnd.sample(range(3, 12), 2))
        ends = [(p - 1, 1.0) if y == 0.0 else (p, y) for p, y in edges] + [(12, 1.0)]
        secs = [random_chapter(rnd, a, z, name="ABC"[i]) for i, (a, z) in enumerate(zip([(1, 0.0), *edges], ends))]
        r = go(plan_for(pdf, *secs), tmp_path / str(seed), compression="off", index_file=False)
        want = {}
        for i, s in enumerate(secs, 1):
            parts, base = expected_parts(s), f"Ch-{i:02d} - {s.title}"
            want[f"Book - {base}.pdf"] = [x for _s, got in parts for x in got]
            for n, (sub, got) in enumerate(parts, 1):
                if len(parts) > 1 and not part_left_out(s, sub):
                    name = f" - {sub.short}" if sub else ""
                    want[f"{base}/Book - Ch-{i:02d} - Part {n}{name}.pdf"] = got
        have = pdfs(r.out_dir)
        assert {n: [w for pg in pp for w in pg] for n, pp in have.items()} \
            == {n: [f"w-{p}-{k}" for p, k in got] for n, got in want.items()}, seed
        for name, pages in have.items():
            assert len(pages) == len({p for p, _k in want[name]}), (seed, name)      # and no empty page
        assert sorted(f.name for f in r.files) == sorted(want)
        seen += len(want)
    assert seen > 20


def _named_book(pdf):
    """Everything that gives a file its name: numbers, a part without a name, two of one name, a
    character Windows refuses, a bookmark that does not cut, a chapter kept whole, front matter."""
    return plan_for(
        pdf, ch(1, 1, "Contents", kind=SectionKind.FRONT_MATTER),
        ch(2, 6, "Ledger: Part A", "4", end_y=gap(5), subsections=[
            P(3, 0.0, "MCQs"), P(4, gap(3), "Case/Source", SubKind.CASE_STUDY, by_hand=True),
            P(5, 0.0, "Quiz", cut=False), P(6, 0.0, "MCQs")]),
        ch(6, 9, "Journal", start_y=gap(5), subsections=[
            P(6, gap(5), "Theory", SubKind.THEORY, cut=False), P(8, 0.0, "Answers", SubKind.ANSWERS)]),
        ch(10, 11, "Trial Balance", "IX", keep_whole=True, subsections=[P(11, 0.0, "MCQs")]),
        ch(12, 12, "Glossary", kind=SectionKind.APPENDIX))


def test_names_folders_pages_and_bookmarks(tmp_path):
    r = go(_named_book(make_pdf(tmp_path / "Book.pdf")), tmp_path / "o")
    one, two = "Ch-04 - Ledger - Part A", "Ch-02 - Journal"
    p6 = band(6, 0, 6), band(6, 6, LINES)
    assert pdfs(r.out_dir) == {
        f"Book - {one}.pdf": full(2, 3, 4, 5) + [p6[0]],
        f"{one}/Book - Ch-04 - Part 1.pdf": full(2),
        f"{one}/Book - Ch-04 - Part 2 - MCQs.pdf": full(3) + [band(4, 0, 4)],
        f"{one}/Book - Ch-04 - Part 3 - Case - Source.pdf": [band(4, 4, LINES), *full(5)],
        f"{one}/Book - Ch-04 - Part 4 - MCQs.pdf": [p6[0]],
        f"Book - {two}.pdf": [p6[1], *full(7, 8, 9)],
        f"{two}/Book - Ch-02 - Part 1 - Theory.pdf": [p6[1], *full(7)],
        f"{two}/Book - Ch-02 - Part 2 - Answers.pdf": full(8, 9),
        "Book - Ch-09 - Trial Balance.pdf": full(10, 11),
        "Book - Appendix 01 - Glossary.pdf": full(12)}

    def toc(name):
        with pymupdf.open(r.out_dir / name) as d:
            return [(t, p) for _level, t, p in d.get_toc()]
    assert toc(f"Book - {one}.pdf") == [("MCQs", 2), ("Case/Source", 3), ("Quiz", 4), ("MCQs", 5)]
    assert toc(f"Book - {two}.pdf") == [("Theory", 1), ("Answers", 3)]
    assert toc(f"{one}/Book - Ch-04 - Part 2 - MCQs.pdf") == [("MCQs", 1)]
    assert toc("Book - Ch-09 - Trial Balance.pdf") == [("Trial Balance", 1)]
    with open(r.out_dir / "Book - Index.csv", encoding="utf-8-sig", newline="") as f:
        listed = {c for row in csv.reader(f) for c in row}
    record = json.loads((r.out_dir / MANIFEST_NAME).read_text(encoding="utf-8"))
    for name in pdfs(r.out_dir):
        assert name in listed and name in {f["name"] for f in record["files"]}


def test_other_name_patterns_and_shared_pages_whole(tmp_path):
    plan = _named_book(make_pdf(tmp_path / "Book.pdf"))
    r = go(plan, tmp_path / "o", chapter_pattern="{num} {title}", part_pattern="{part}", mid_page="overlap",
           include_front_matter=True, index_file=False, bookmarks=False)
    got = pdfs(r.out_dir)
    assert {n: [pg[0].split("-")[1] for pg in pp] for n, pp in got.items() if "/" in n} == {
        "04 Ledger - Part A/Part 1.pdf": ["2"], "04 Ledger - Part A/MCQs.pdf": ["3", "4"],
        "04 Ledger - Part A/Case - Source.pdf": ["4", "5"], "04 Ledger - Part A/MCQs (2).pdf": ["6"],
        "02 Journal/Theory.pdf": ["6", "7"], "02 Journal/Answers.pdf": ["8", "9"]}
    assert all(len(pg) == LINES for pp in got.values() for pg in pp)              # nothing is cut
    assert "04 Ledger - Part A.pdf" in got and "Book - 00 - Contents.pdf" in got
    assert not list(r.out_dir.glob("*Index*"))
    chapters_only = go(plan, tmp_path / "c", subsection_files=False, drawn_parts=False)
    assert not [n for n in pdfs(chapters_only.out_dir) if "/" in n]


def test_page_fixes_reach_the_part_files_too(tmp_path):
    """Turned, left out, moved, replaced by a rescan: the chapter's file and its parts agree."""
    pdf, scan = make_pdf(tmp_path / "Book.pdf"), make_pdf(tmp_path / "scan.pdf", "new", 1)
    plan = plan_for(pdf, ch(1, 8, "Ledger", "1", subsections=[P(4, gap(3), "MCQs"), P(7, 0.0, "Answers")]),
                    ch(9, 12, "Journal", "2"), fixes=[PageFix(2, FixKind.ROTATE, 90), PageFix(3, FixKind.DROP_BLANK),
                                                      PageFix(8, FixKind.ROTATE, 180, applied=False)])
    plan.page_edits = PageEdits.from_dict({"orders": [[6, 5]], "replaced": {"4": {"path": str(scan), "page": 1}}}, 12)
    r = go(plan, tmp_path / "o")
    got = pdfs(r.out_dir)
    new = full(1, word="new")
    assert got["Book - Ch-01 - Ledger.pdf"] == full(1, 2) + new + full(6, 5, 7, 8)
    assert got["Ch-01 - Ledger/Book - Ch-01 - Part 1.pdf"] == full(1, 2)          # a rescan is saved whole
    assert got["Ch-01 - Ledger/Book - Ch-01 - Part 2 - MCQs.pdf"] == new + full(6, 5)
    assert got["Ch-01 - Ledger/Book - Ch-01 - Part 3 - Answers.pdf"] == full(7, 8)
    for name in ("Book - Ch-01 - Ledger.pdf", "Ch-01 - Ledger/Book - Ch-01 - Part 1.pdf"):
        with pymupdf.open(r.out_dir / name) as d:
            assert [pg.rotation for pg in d] == [0, 90] + [0] * (d.page_count - 2)


# ------------------------------------------------------------------- the app, with known answers

class Finds:
    """What the stand-in finders answer; a test changes it before it adds a book."""

    def __init__(self):
        self.suggestions, self.doubts = [], []
        self.parts = [(2, 0.0, "MCQs"), (3, gap(5), "Exercises"), (4, 0.0, "Answers"), (6, 0.0, "MCQs"), (8, 0.0, "Answers")]

    def chapters(self, path, profile=None, progress=None, cancel=None):
        secs = [Section(1 + 4 * i, 4 + 4 * i, title=t, number=str(i + 1), source="contents")
                for i, t in enumerate(TITLES)]
        return BookPlan(str(path), fingerprint(path), 12, sections=secs, suggestions=list(self.suggestions))

    def find_parts(self, path, plan, progress=None, cancel=None):
        plan = copy.deepcopy(plan)
        for s in plan.sections:
            s.subsections = [x for x in s.subsections if x.by_hand] + [
                P(p, y, n) for p, y, n in self.parts if (s.start_page, s.start_y) <= (p, y) < (s.end_page, s.end_y)]
        return plan

    def checks(self, path, progress=None, cancel=None):
        return QualityReport(str(path), 12, needs_you=list(self.doubts))


@pytest.fixture
def app(make_backend, tmp_path):  # noqa: F811
    """app() = Split+ opened, app.add(b, "Name") = a book in it, ready. Parts as files is on."""
    finds = Finds()

    def start(**kw):
        b = make_backend(analyzer=finds.chapters, part_finder=finds.find_parts, inspector=finds.checks, **kw)
        b.setOpenAfterExport(False)
        b.setSubsectionFiles(True)
        b.settings.compression = "off"                            # (quicker; the files hold the same)
        b.said, b.asked, b.done = [], [], []
        b.message.connect(b.said.append)
        b.askExisting.connect(lambda text, missing: b.asked.append((text, missing)))
        b.exportFinished.connect(lambda text, ok: b.done.append((text, ok)))
        return b

    def add(b, name, **answers):
        for k, v in answers.items():
            setattr(finds, k, v)
        path = tmp_path / f"{name}.pdf"
        (e,) = b.add_paths([path if path.exists() else make_pdf(path, name)])
        assert wait_until(lambda: e.has_plan and e.parts_done and e.quality_done, 30), (e.state, e.error)
        _settled(b, e)
        b.selectBook(b._entries.index(e))
        finds.__init__()
        return e
    start.add, start.finds = add, finds
    return start


def export(b, how="requestExport"):
    n = len(b.done)
    getattr(b, how)()
    assert wait_until(lambda: len(b.done) > n, 60), (b.said, b.asked)
    assert b.done[-1][1], b.done[-1]
    return b.done[-1][0]


def stamps(folder):
    return {p: p.stat().st_mtime_ns for p in Path(folder).rglob("*.pdf") if "Index" not in p.name}


def rename(b, si, title, number="1"):
    b.selectSection(si)
    b.renameSection(title, number)


# ------------------------------------------------------------------- exporting again

def test_keep_both_replace_and_the_missing_file_with_parts(app, tmp_path):
    b = app()
    e = app.add(b, "Book", parts=Finds().parts[:3])
    export(b)
    folder, other = tmp_path / "Book", tmp_path / "Book (2)"
    first = pdfs(folder)
    assert len(first) == 3 + 4
    before = stamps(folder)
    export(b, "exportKeepBoth")
    assert pdfs(other) == first and stamps(folder) == before
    rename(b, 0, "Relations")
    export(b, "exportReplace")                                    # the old name's files go, its parts too
    now, old = pdfs(folder), "Sets and Functions"
    assert now == {n.replace(old, "Relations"): w for n, w in first.items()} and now != first
    assert not (folder / f"Ch-01 - {old}").exists() and pdfs(other) == first
    lost = next(n for n in now if "Part 2 - MCQs" in n)
    (folder / lost).unlink()
    before = stamps(folder)
    b.requestExport()
    assert b.asked[-1][1] == 1 and not b.exporting
    export(b, "exportMissing")
    after = stamps(folder)
    assert pdfs(folder) == now and {p: t for p, t in after.items() if p in before} == before
    assert e.exported_to == str(folder) and not (tmp_path / "Book (3)").exists()


def test_a_part_file_the_user_wrote_on_is_noticed(app, tmp_path):
    b = app()
    app.add(b, "Book")
    export(b)
    mine = next((tmp_path / "Book").rglob("*Part 3 - Exercises.pdf"))
    with pymupdf.open(mine) as d:
        d[0].add_highlight_annot(pymupdf.Rect(50, 250, 150, 270))
        d.saveIncr()
    note = mine.read_bytes()
    b.setIfSplit(2)                                               # "Replace" is no yes to losing it
    b.requestExport()
    assert len(b.asked) == 1 and mine.name in b.asked[0][0] and not b.exporting
    b.exportAllReady()
    assert not b.exporting and mine.read_bytes() == note
    export(b, "exportKeepBoth")
    assert mine.read_bytes() == note and next((tmp_path / "Book (2)").rglob(mine.name)).is_file()
    export(b, "exportReplace")                                    # his own answer
    assert mine.read_bytes() != note


# ------------------------------------------------------------------- what is not exported yet

class Held:
    """Exports that wait until let go (`real`: then really written, else only said to be)."""

    def __init__(self, monkeypatch, tmp_path, real=False, hold=False):
        self.names, self.plans, self.options, self.busy, self.most = [], [], [], 0, 0
        self.gate = threading.Event()
        if not hold:
            self.gate.set()
        write = ui_export.export_book

        def run(plan, src, out, options, progress, cancelled, cleaner):
            self.names.append(Path(src).stem)
            self.plans.append(plan)
            self.options.append(options)
            self.busy += 1
            self.most = max(self.most, self.busy)
            try:
                assert self.gate.wait(30)
                if real:
                    return write(plan, src, out, options, progress, cancelled, cleaner)
                return ExportResult(ExportStatus.DONE, "", out_dir=tmp_path / "said" / Path(src).stem)
            finally:
                self.busy -= 1
        monkeypatch.setattr(ui_export, "export_book", run)


def _edits(b):
    def at(page, do):
        return lambda: (b.selectPage(page), do())

    def on(si, do):
        return lambda: (b.selectSection(si), do())

    def part(si, k, do):
        return lambda: (b.partView.select(si, k), do())
    return {
        "name": lambda: rename(b, 0, "Relations"),
        "start": on(1, lambda: b.nudgeStart(1)),
        "unticked": on(2, b.toggleIncluded),
        "whole": on(2, b.toggleWhole),
        "part left out": part(0, 0, b.partView.toggleLeftOut),
        "part named": part(0, 1, lambda: b.partView.rename("Quiz")),
        "part moved": part(1, 1, lambda: b.partView.nudgeStart(-1)),
        "part line": lambda: (b.partsVm.openFor(1), b.partsVm.place(7, gap(4)), b.partsVm.close()),
        "turn": at(11, lambda: b.turnPage(90)),
        "page left out": at(10, b.leaveOutPage),
        "page moved": at(11, lambda: b.movePageBy(1)),
        "straightened": lambda: b.straightenPage(10, 1.5),
        "split": on(2, lambda: b.splitSectionAt(11)),
        "join": on(1, b.mergeWithNext),
    }


def test_every_kind_of_edit_counts_until_it_is_exported(app, monkeypatch, tmp_path):
    b = app()
    b.setIfSplit(1)
    e = app.add(b, "Book")
    Held(monkeypatch, tmp_path)
    ask = []
    b.removeAsked.connect(lambda uid, text: ask.append(uid))
    assert b.unexportedCount == 0
    for name, do in _edits(b).items():
        was = whole(b, e)
        do()
        _settled(b, e)
        assert whole(b, e) != was, f"{name} changed nothing"
        assert b.unexportedCount == 1 and b.unexportedText and b.exportedCount == 0, name
        b.askRemoveBook(0)
        assert ask == [e.uid] and b._entries == [e], name
        ask.clear()
        export(b, "exportNow")
        assert b.unexportedCount == 0 and b.unexportedText == "" and b.exportedCount == 1, name
    b.askRemoveBook(0)
    assert ask == [] and b._entries == []                         # nothing to lose: it goes at once


def test_an_edit_made_while_the_export_writes_still_counts(app, monkeypatch, tmp_path):
    b = app()
    e = app.add(b, "Book")
    held = Held(monkeypatch, tmp_path, real=True, hold=True)
    rename(b, 0, "Before")
    b.requestExport()
    assert wait_until(lambda: held.names)
    rename(b, 0, "Refused")                                       # said, and nothing changes
    assert e.plan.sections[0].title == "Before" and "being exported" in b.said[-1]
    b.askRemoveBook(0)
    b.removeBook(0)
    assert b._entries == [e]
    monkeypatch.setattr(b, "_exporting_now", lambda _e: False)    # an edit that gets in all the same
    rename(b, 0, "Meanwhile")
    held.gate.set()
    assert wait_until(lambda: b.done, 60) and b.done[0][1]
    assert any("Before" in n for n in pdfs(e.exported_to)) and not any("Meanwhile" in n for n in pdfs(e.exported_to))
    assert b.unexportedCount == 1 and b.exportedCount == 0
    export(b, "exportReplace")
    assert b.unexportedCount == 0 and any("Meanwhile" in n for n in pdfs(e.exported_to))


def test_an_export_that_is_stopped_or_fails_covers_nothing(app, monkeypatch, tmp_path):
    b = app()
    e = app.add(b, "Book")
    rename(b, 0, "Mine")
    held = Held(monkeypatch, tmp_path, real=True, hold=True)
    b.requestExport()
    assert wait_until(lambda: held.names)
    b.cancelExport()
    held.gate.set()
    assert wait_until(lambda: b.done, 60) and not b.done[0][1]
    assert b.unexportedCount == 1 and e.exported_to == "" and b.exportedCount == 0
    make_pdf(tmp_path / "Book.pdf", "changed")                    # another PDF under its name: refused
    b.exportNow()
    assert wait_until(lambda: len(b.done) == 2, 60) and not b.done[1][1]
    assert b.unexportedCount == 1 and e.exported_to == ""


def test_edits_of_two_books_are_kept_apart(app, monkeypatch, tmp_path):
    b = app()
    one, two, three = (app.add(b, n) for n in ("One", "Two", "Three"))
    held = Held(monkeypatch, tmp_path, hold=True)
    for i, e in enumerate((one, two)):
        b.selectBook(i)
        rename(b, 0, f"Name {i}")
    assert b.unexportedCount == 2 and not three.unexported
    b.selectBook(0)
    b.requestExport()
    b.selectBook(1)
    rename(b, 1, "While One is written", "2")                     # another book can be worked on meanwhile
    held.gate.set()
    assert wait_until(lambda: b.done, 60)
    assert [x.unexported for x in b._entries] == [False, True, False] and b.exportedCount == 1
    assert two.plan.sections[1].title == "While One is written" and one.plan.sections[1].title == TITLES[1]
    b.removeExportedBooks()                                       # Three was never exported: it stays
    assert b._entries == [two, three] and b.unexportedCount == 1


# ------------------------------------------------------------------- Undo and Redo

def book_state(b, e):
    w = whole(b, e)
    for s in w["sections"]:
        for x in s["subsections"]:
            x.pop("group")                 # its row in the parts plan: stamped when the plan is put back
    return w


def _random_edit(b, e, rnd):
    si = rnd.randrange(len(e.plan.sections))
    s = e.plan.sections[si]
    k = rnd.randrange(-1, len(s.subsections))
    d, page = rnd.choice((-1, 1)), rnd.randint(1, 12)
    taken = {x.start_page for x in e.plan.sections} | {x.start_page for q in e.plan.sections for x in q.subsections}
    op = rnd.choice(["name", "start", "end", "split", "join", "untick", "whole", "part name", "part start", "part out",
                     "part join", "line", "turn", "out", "keep", "move", "tilt"])
    b.selectSection(si)
    b.selectPage(page)
    if op.startswith("part"):
        b.partView.select(si, k)
        {"part name": lambda: b.partView.rename(rnd.choice(("Quiz", "Theory", "MCQs"))),
         "part start": lambda: b.partView.nudgeStart(d), "part out": b.partView.toggleLeftOut,
         "part join": b.partView.joinBefore}[op]()
    elif op == "line":
        b.partsVm.openFor(si)
        b.partsVm.place(rnd.randint(s.start_page, s.end_page), gap(rnd.randint(1, 9)))
        b.partsVm.close()
    elif op == "turn":
        if page not in taken:              # a turned page's guesses are read again, for Undo's copies too
            b.turnPage(rnd.choice((90, 180, 270)))
    else:
        {"name": lambda: b.renameSection(f"Name {rnd.randint(1, 99)}", str(rnd.randint(1, 9))),
         "start": lambda: b.nudgeStart(d), "end": lambda: b.nudgeEnd(d), "join": b.mergeWithNext,
         "split": lambda: b.splitSectionAt(rnd.randint(s.start_page, s.end_page)), "untick": b.toggleIncluded,
         "whole": b.toggleWhole, "out": b.leaveOutPage, "keep": b.keepPage, "move": lambda: b.movePageBy(d),
         "tilt": lambda: b.straightenPage(page, rnd.choice((-1.5, 2.0)))}[op]()
    return op


@pytest.mark.parametrize("seed", [1, 3])
def test_a_long_mixed_run_goes_back_and_forward_to_exactly_the_same_book_and_files(app, tmp_path, seed):
    b = app()
    b.setIfSplit(2)
    e = app.add(b, "Book")
    rnd, states, at, did = random.Random(seed), [book_state(b, e)], 0, ["opened"]

    def files(name):
        b.settings.output_dir, b.done[:] = str(tmp_path / name), []
        b.exportNow()
        if not b.exporting:                                       # nothing is ticked, or pages in no section
            return None
        assert wait_until(lambda: b.done, 60)
        return pdfs(e.exported_to) if b.done[0][1] else None      # None: a move of his no longer fits
    first = files("first")
    for n in range(45):
        turn = rnd.random()
        if turn < 0.2 and at:
            b.undoEdit()
            at -= 1
        elif turn < 0.3 and at < len(states) - 1:
            b.redoEdit()
            at += 1
        else:
            steps = len(b._undo.get(e.uid, []))
            op = _random_edit(b, e, rnd)
            _settled(b, e)
            now = book_state(b, e)
            if len(b._undo.get(e.uid, [])) == steps:              # refused, or nothing to change
                assert now == states[at], (n, op)
                continue
            states, did, at = states[:at + 1] + [now], did[:at + 1] + [op], at + 1
        _settled(b, e)
        assert book_state(b, e) == states[at], (n, did[:at + 1])
    while at < len(states) - 1:
        b.redoEdit()
        at += 1
    assert len(states) > 12 and len(set(did)) > 7, did
    late, late_files = 0, None                                    # the latest step that can be exported
    for i in range(len(states) - 1, -1, -1):
        if not late_files:
            late, late_files = i, files(f"late {i}")
        if i:
            b.undoEdit()
            _settled(b, e)
            assert book_state(b, e) == states[i - 1], f"Undo of {did[i]} (step {i})"
    assert late > 5 and late_files != first, late
    assert b.undoText == "" and files("again") == first
    for i in range(1, len(states)):
        b.redoEdit()
        _settled(b, e)
        assert book_state(b, e) == states[i], f"Redo of {did[i]} (step {i})"
        if i == late:
            assert files("later") == late_files
    assert b.redoText == ""


# ------------------------------------------------------------------- work saved by 2.15.0

# As 2.15.0 wrote them for one made-up book (25 Dec 2026): @PDF@ is its path, @FP@ its fingerprint.
# The user had named and numbered chapter 1, removed the guess on page 4, drawn "Case-Based" on
# page 7, left out the first part of chapter 2, moved the start of chapter 3 to page 10 and kept it
# whole, turned page 11, put it after page 12, left page 12 out, straightened page 10.
SAVED_OPEN_BOOK = r'''{"v":1,"entry":{"~d":[["name","ABC Maths"],["plan",{"~c":"BookPlan","pdf_path":"@PDF@","fingerprint":"@FP@","page_count":12,"mode":{"~e":"BookMode",
"v":"textbook"},"sections":[{"~c":"Section","start_page":1,"end_page":4,"kind":{"~e":"SectionKind","v":"chapter"},"title":"Sets I","number":"7",
"certainty":{"~e":"Certainty","v":"sure"},"why":"","source":"contents","paired_with":null,"included":true,"start_y":0.0,"end_y":1.0,
"subsections":[{"~c":"SubSection","start_page":2,"start_y":0.0,"kind":{"~e":"SubKind","v":"objective"},"title":"MCQs","certainty":{"~e":"Certainty",
"v":"sure"},"why":"","short":"MCQs","by_hand":false,"cut":true,"group":"","answered":"","left_out":false},{"~c":"SubSection","start_page":3,
"start_y":0.4638655462184874,"kind":{"~e":"SubKind","v":"objective"},"title":"Exercises","certainty":{"~e":"Certainty","v":"sure"},"why":"",
"short":"Exercises","by_hand":false,"cut":true,"group":"","answered":"","left_out":false}],"part":"","hand_only":false,"dropped_parts":[[4,0.0]],
"keep_whole":null,"answered":"","first_left_out":false,"left_out_at":[]},{"~c":"Section","start_page":5,"end_page":9,"kind":{"~e":"SectionKind",
"v":"chapter"},"title":"Algebra Basics","number":"2","certainty":{"~e":"Certainty","v":"sure"},"why":"","source":"contents","paired_with":null,
"included":true,"start_y":0.0,"end_y":1.0,"subsections":[{"~c":"SubSection","start_page":6,"start_y":0.0,"kind":{"~e":"SubKind","v":"objective"},
"title":"MCQs","certainty":{"~e":"Certainty","v":"sure"},"why":"","short":"MCQs","by_hand":false,"cut":true,"group":"","answered":"",
"left_out":false},{"~c":"SubSection","start_page":7,"start_y":0.3978234582829504,"kind":{"~e":"SubKind","v":"case_study"},
"title":"Case Based Questions","certainty":{"~e":"Certainty","v":"sure"},"why":"placed by you","short":"Case-Based","by_hand":true,"cut":true,
"group":"Case-Based","answered":"","left_out":false},{"~c":"SubSection","start_page":8,"start_y":0.0,"kind":{"~e":"SubKind","v":"objective"},
"title":"Answers","certainty":{"~e":"Certainty","v":"sure"},"why":"","short":"Answers","by_hand":false,"cut":true,"group":"","answered":"",
"left_out":false}],"part":"","hand_only":false,"dropped_parts":[],"keep_whole":null,"answered":"","first_left_out":true,"left_out_at":[]},
{"~c":"Section","start_page":10,"end_page":12,"kind":{"~e":"SectionKind","v":"chapter"},"title":"Coordinate Geometry","number":"3",
"certainty":{"~e":"Certainty","v":"sure"},"why":"","source":"manual","paired_with":null,"included":true,"start_y":0.0,"end_y":1.0,"subsections":[],
"part":"","hand_only":false,"dropped_parts":[],"keep_whole":true,"answered":"","first_left_out":false,"left_out_at":[]}],"fixes":[{"~c":"PageFix",
"page":11,"kind":{"~e":"FixKind","v":"rotate"},"rotate_degrees":90,"reason":"Turned by you.","applied":true},{"~c":"PageFix","page":12,
"kind":{"~e":"FixKind","v":"drop_blank"},"rotate_degrees":0,"reason":"Left out by you.","applied":true}],"notes":[],"cancelled":false,
"suggestions":[],"listed":[],"mismatch":"","unread":[],"page_edits":{"~c":"PageEdits","orders":[{"~t":[12,11]}],"replaced":{"~d":[]},
"inserted":{"~d":[]},"before":{"~d":[]},"tilt":{"~d":[[10,1.5]]}},"parts_rules":{"~d":[]}}],["page_doubts",[]],["guess_turns",{"~d":[[11,90]]}],
["parts_done",true],["parts_failed",false],["quality_done",true],["exported_to",""],["suggestions_taken",[]],["suggestions_dismissed",[]],
["learned",null],["learned_seen",true],["join",null],["whole_file",false],["file_info",null],["detect_whole",true],["check_duplicates",true],
["repaired",false],["table_used",false],["learned_turns",{"~d":[]}],["edits",12],["exported_edits",0],["exported_parts",false],["parts_seen",
["3:0.4639","5:0"]],["suggestions_said",[]],["page_asked",[]],["recalled",null],["state","ready"],["sel",0]]},"report":{"~c":"QualityReport",
"pdf_path":"@PDF@","page_count":12,"pages":[],"fixes":[],"needs_you":[],"notes":[],"cancelled":false,"seconds":0.0,"workers":0,"locked":false,
"rescan":[],"page_labels":[]},"engine":{"~t":[[{"~c":"Start","page":1,"kind":"chapter","title":"Sets and Functions","y":0.0,"certainty":"sure",
"source":"contents","number":"1"},{"~c":"Start","page":5,"kind":"chapter","title":"Algebra Basics","y":0.0,"certainty":"sure","source":"contents",
"number":"2"},{"~c":"Start","page":9,"kind":"chapter","title":"Coordinate Geometry","y":0.0,"certainty":"sure","source":"contents","number":"3"}],
{"~t":[[{"~c":"Section","start_page":1,"end_page":4,"kind":{"~e":"SectionKind","v":"chapter"},"title":"Sets and Functions","number":"1",
"certainty":{"~e":"Certainty","v":"sure"},"why":"","source":"contents","paired_with":null,"included":true,"start_y":0.0,"end_y":1.0,
"subsections":[],"part":"","hand_only":false,"dropped_parts":[],"keep_whole":null,"answered":"","first_left_out":false,"left_out_at":[]},
{"~c":"Section","start_page":5,"end_page":8,"kind":{"~e":"SectionKind","v":"chapter"},"title":"Algebra Basics","number":"2",
"certainty":{"~e":"Certainty","v":"sure"},"why":"","source":"contents","paired_with":null,"included":true,"start_y":0.0,"end_y":1.0,
"subsections":[],"part":"","hand_only":false,"dropped_parts":[],"keep_whole":null,"answered":"","first_left_out":false,"left_out_at":[]},
{"~c":"Section","start_page":9,"end_page":12,"kind":{"~e":"SectionKind","v":"chapter"},"title":"Coordinate Geometry","number":"3",
"certainty":{"~e":"Certainty","v":"sure"},"why":"","source":"contents","paired_with":null,"included":true,"start_y":0.0,"end_y":1.0,
"subsections":[],"part":"","hand_only":false,"dropped_parts":[],"keep_whole":null,"answered":"","first_left_out":false,"left_out_at":[]}],[]]}]}}'''
SAVED_CORRECTIONS = r'''{"fingerprint":"@FP@","book":"ABC Maths","page_count":12,"app_version":"2.15.0","engine_starts":{"2.15.0":[{"page":1,"kind":"chapter",
"title":"Sets and Functions","y":0.0,"certainty":"sure","source":"contents","number":"1"},{"page":5,"kind":"chapter","title":"Algebra Basics",
"y":0.0,"certainty":"sure","source":"contents","number":"2"},{"page":9,"kind":"chapter","title":"Coordinate Geometry","y":0.0,"certainty":"sure",
"source":"contents","number":"3"}]},"sessions":[{"when":"2026-12-24T23:40:00","app_version":"2.15.0","changes":3,"added":[],"removed":[],
"moved":[{"from":9,"to":10,"kind":"chapter","title":"Coordinate Geometry","engine_certainty":"sure"}],"retitled":[{"page":1,
"from":"Sets and Functions","to":"Sets I"}],"rekinded":[],"renumbered":[{"page":1,"from":"1","to":"7"}],"left_out":[],"suggestions_taken":[],
"suggestions_dismissed":[],"final_starts":[{"page":1,"kind":"chapter","title":"Sets I","y":0.0,"certainty":"sure","source":"contents","number":"7"},
{"page":5,"kind":"chapter","title":"Algebra Basics","y":0.0,"certainty":"sure","source":"contents","number":"2"},{"page":10,"kind":"chapter",
"title":"Coordinate Geometry","y":0.0,"certainty":"sure","source":"manual","number":"3"}],"hand_parts":[{"page":7,"y":0.39782,"kind":"case_study",
"title":"Case Based Questions","short":"Case-Based","group":"Case-Based"}],"turns":{"11":90},"turned_by_you":[11],"page_edits":{"orders":[[12,11]],
"replaced":{},"inserted":{},"before":{},"tilt":{"10":1.5}},"parts":{"rule":2,"rules":{"MCQs":{"title":"MCQs","short":"MCQs","cut":true},
"Exercises":{"title":"Exercises","short":"Exercises","cut":true},"Answers":{"title":"Answers","short":"Answers","cut":true}},"dropped":[[4,0.0]],
"hand_only":[],"parts_left_out":[[5,0.0]],"whole":[10],"not_whole":[]},"left_out_pages":[12]}]}'''
SAVED_SETTINGS = r'''{"output_dir":"","preset":"lossless","compression":"identical","settings_version":2,"chapter_pattern":"Chapter {num} - {title}",
"paper_layout":"separate","max_mb":0,"include_front_matter":false,"coc_folders":true,"bookmarks":true,"subsection_files":true,"index_file":true,
"searchable_text":false,"mid_page":"crop","part_folders":false,"dark":false,"ribbon_collapsed":false,"sidebar_folded":false,"page_panel":true,
"window_place":"","last_view":0,"welcome_seen":false,"open_after_export":false,"if_split":"replace","last_add_dir":"","chapter_root":"",
"part_names":"Theory\nMCQs\nAssertion-Reason\nCase-Based\nVery Short Answer\nShort Answer\nLong Answer\nExercises\nAnswers",
"part_pattern":"{book} - Ch-{num} - Part {pnum} - {part}"}'''
SAVED_EXPORT_RECORD = r'''{"app":"Split+","version":"2.15.0","created":"2026-12-24T23:40:00","status":"done","book":"ABC Maths","source":{"name":"ABC Maths.pdf",
"fingerprint":"@FP@","pages":12},"options":{"preset":"lossless","chapter_pattern":"Chapter {num} - {title}","paper_pattern":"{book} - Paper {num}",
"scheme_pattern":"{book} - Paper {num} - Marking Scheme","combined_pattern":"{book} - Paper {num} - with Marking Scheme","paper_layout":"separate",
"max_mb":0.0,"include_front_matter":false,"book_name":"","book_subfolder":true,"overwrite":true,"mid_page":"crop","bookmarks":true,
"subsection_files":true,"drawn_parts":true,"index_file":true,"searchable_text":false,"part_folders":false,"compression":"identical",
"part_pattern":"{book} - Ch-{num} - Part {pnum} - {part}","whole_file":false},"files":[{"name":"Chapter 07 - Sets I.pdf","kind":"chapter",
"title":"Sets I","part":null,"book_part":"","number":7,"number_text":"7","source_pages":[[1,4]],"page_count":4,"size_bytes":0,"sha256":"",
"rotated_pages":[],"cleaned_pages":[],"dropped_pages":[],"cut_pages":[],"bookmarks":["MCQs","Exercises"],"searchable_pages":[],
"recipe":"c602d25640f1a4db"},{"name":"Chapter 07 - Sets I/ABC Maths - Ch-07 - Part 1.pdf","kind":"subsection","title":"Sets I - Part 1","part":null,
"book_part":"","number":7,"number_text":"7","source_pages":[[1,1]],"page_count":1,"size_bytes":0,"sha256":"","rotated_pages":[],"cleaned_pages":[],
"dropped_pages":[],"cut_pages":[],"bookmarks":["Sets I - Part 1"],"searchable_pages":[],"recipe":"5939d257ef52daab"},
{"name":"Chapter 07 - Sets I/ABC Maths - Ch-07 - Part 2 - MCQs.pdf","kind":"subsection","title":"Sets I - MCQs","part":null,"book_part":"",
"number":7,"number_text":"7","source_pages":[[2,3]],"page_count":2,"size_bytes":0,"sha256":"","rotated_pages":[],"cleaned_pages":[],
"dropped_pages":[],"cut_pages":[[3,0.0,0.4639]],"bookmarks":["MCQs"],"searchable_pages":[],"recipe":"723f43cde9f18ca7"},
{"name":"Chapter 07 - Sets I/ABC Maths - Ch-07 - Part 3 - Exercises.pdf","kind":"subsection","title":"Sets I - Exercises","part":null,
"book_part":"","number":7,"number_text":"7","source_pages":[[3,4]],"page_count":2,"size_bytes":0,"sha256":"","rotated_pages":[],"cleaned_pages":[],
"dropped_pages":[],"cut_pages":[[3,0.4639,1.0]],"bookmarks":["Exercises"],"searchable_pages":[],"recipe":"31a9b02ecf6ba6aa"},
{"name":"Chapter 02 - Algebra Basics.pdf","kind":"chapter","title":"Algebra Basics","part":null,"book_part":"","number":2,"number_text":"2",
"source_pages":[[5,9]],"page_count":5,"size_bytes":0,"sha256":"","rotated_pages":[],"cleaned_pages":[],"dropped_pages":[],"cut_pages":[],
"bookmarks":["MCQs","Case Based Questions","Answers"],"searchable_pages":[],"recipe":"322084139a3de10a"},
{"name":"Chapter 02 - Algebra Basics/ABC Maths - Ch-02 - Part 2 - MCQs.pdf","kind":"subsection","title":"Algebra Basics - MCQs","part":null,
"book_part":"","number":2,"number_text":"2","source_pages":[[6,7]],"page_count":2,"size_bytes":0,"sha256":"","rotated_pages":[],"cleaned_pages":[],
"dropped_pages":[],"cut_pages":[[7,0.0,0.3978]],"bookmarks":["MCQs"],"searchable_pages":[],"recipe":"eb1837aec21c31ad"},
{"name":"Chapter 02 - Algebra Basics/ABC Maths - Ch-02 - Part 3 - Case-Based.pdf","kind":"subsection",
"title":"Algebra Basics - Case Based Questions","part":null,"book_part":"","number":2,"number_text":"2","source_pages":[[7,7]],"page_count":1,
"size_bytes":0,"sha256":"","rotated_pages":[],"cleaned_pages":[],"dropped_pages":[],"cut_pages":[[7,0.3978,1.0]],
"bookmarks":["Case Based Questions"],"searchable_pages":[],"recipe":"4751f3f1f48202c9"},
{"name":"Chapter 02 - Algebra Basics/ABC Maths - Ch-02 - Part 4 - Answers.pdf","kind":"subsection","title":"Algebra Basics - Answers","part":null,
"book_part":"","number":2,"number_text":"2","source_pages":[[8,9]],"page_count":2,"size_bytes":0,"sha256":"","rotated_pages":[],"cleaned_pages":[],
"dropped_pages":[],"cut_pages":[],"bookmarks":["Answers"],"searchable_pages":[],"recipe":"4774feb6b3dc02ea"},
{"name":"Chapter 03 - Coordinate Geometry.pdf","kind":"chapter","title":"Coordinate Geometry","part":null,"book_part":"","number":3,
"number_text":"3","source_pages":[[10,11]],"page_count":2,"size_bytes":0,"sha256":"","rotated_pages":[11],"cleaned_pages":[],"dropped_pages":[12],
"cut_pages":[],"bookmarks":["Coordinate Geometry"],"searchable_pages":[],"straightened_pages":[[10,1.5]],"recipe":"8651ec71d8542565"}],
"index_files":["ABC Maths - Index.pdf","ABC Maths - Index.csv"],"warnings":[]}'''


def _written(text, path, pdf=None, newer=False):
    """One of the saved files put on disk; `newer`: with fields this version has never heard of."""
    data = json.loads(text)
    if newer:
        def add(o):
            for x in list(o.values()) if isinstance(o, dict) else o if isinstance(o, list) else []:
                add(x)
            if isinstance(o, dict) and not {"~e", "~t", "~s", "~d", "~p"} & set(o) and not all(k.isdigit() for k in o):
                o["from_a_newer_one"] = {"~d": [["a", 1]]} if "~c" in o else "x"
        plain = [data] if "options" not in data else [data, data["source"], *data["files"]]
        if "engine_starts" in data:                    # (names of kinds and versions are not fields)
            s = data["sessions"][0]
            plain = [data, s, s["parts"], s["page_edits"], *s["hand_parts"], *s["final_starts"]]
        for o in ([data["entry"], data["report"], data["engine"]] if "entry" in data else []):
            add(o)
        for o in plain:
            o["from_a_newer_one"] = {"a": [1]}
    text = json.dumps(data)
    if pdf is not None:
        text = text.replace("@PDF@", json.dumps(str(pdf))[1:-1]).replace("@FP@", fingerprint(pdf))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


SEVEN, TWO, THREE = "Chapter 07 - Sets I", "Chapter 02 - Algebra Basics", "Chapter 03 - Coordinate Geometry"


def saved_files(word):
    """What that work exports as: every name, number, part, mark, cut, move and turn shows in it."""
    p7 = band(7, 0, 5, word), band(7, 5, LINES, word)
    p3 = band(3, 0, 6, word), band(3, 6, LINES, word)

    def f(*pages):
        return full(*pages, word=word)
    return {f"{SEVEN}.pdf": f(1, 2, 3, 4), f"{SEVEN}/{word} - Ch-07 - Part 1.pdf": f(1),
            f"{SEVEN}/{word} - Ch-07 - Part 2 - MCQs.pdf": f(2) + [p3[0]],
            f"{SEVEN}/{word} - Ch-07 - Part 3 - Exercises.pdf": [p3[1], *f(4)],
            f"{TWO}.pdf": f(5, 6, 7, 8, 9), f"{TWO}/{word} - Ch-02 - Part 2 - MCQs.pdf": f(6) + [p7[0]],
            f"{TWO}/{word} - Ch-02 - Part 3 - Case-Based.pdf": [p7[1]],
            f"{TWO}/{word} - Ch-02 - Part 4 - Answers.pdf": f(8, 9), f"{THREE}.pdf": [[], *f(11)]}      # (a straightened page is a picture)


def _as_it_was_left(e):
    secs = e.plan.sections
    assert [(s.start_page, s.end_page, s.title, s.number) for s in secs] \
        == [(1, 4, "Sets I", "7"), (5, 9, "Algebra Basics", "2"), (10, 12, "Coordinate Geometry", "3")]
    assert [[(x.start_page, x.short, x.by_hand, x.left_out) for x in s.subsections] for s in secs[:2]] == [
        [(2, "MCQs", False, False), (3, "Exercises", False, False)],
        [(6, "MCQs", False, False), (7, "Case-Based", True, False), (8, "Answers", False, False)]]
    assert secs[1].first_left_out and secs[2].whole and not secs[0].whole
    assert sorted((f.page, f.kind.value, f.rotate_degrees, f.applied) for f in e.plan.fixes) \
        == [(11, "rotate", 90, True), (12, "drop_blank", 0, True)]
    assert e.plan.page_edits.to_dict()["orders"] == [[12, 11]] and e.plan.page_edits.tilt == {10: 1.5}


@pytest.mark.parametrize("newer", [False, True], ids=["as saved", "with unknown fields"])
def test_an_open_book_saved_by_2_15_comes_back(app, tmp_path, newer):
    pdf = make_pdf(tmp_path / "Book.pdf", "Book")
    name = OpenBooks.file_of(str(pdf))
    _written(SAVED_OPEN_BOOK, tmp_path / "open" / name, pdf, newer)
    row = {"file": name, "path": "@PDF@", "name": "Book", "fp": "@FP@", "unfinished": True}
    _written(json.dumps({"v": 1, "front": "@PDF@", "books": [row]}), tmp_path / "open" / "list.json", pdf)
    _written(SAVED_SETTINGS, tmp_path / "settings.json", newer=newer)

    def never(*_a, **_k):
        raise AssertionError("looked for again")
    app.finds.chapters = app.finds.find_parts = app.finds.checks = never
    b = app(open_books_dir=tmp_path / "open")
    b.bring_back_books()
    assert wait_until(lambda: b._entries and b._entries[0].restoring is None, 30)
    (e,) = b._entries
    _settled(b, e)
    _as_it_was_left(e)
    assert b.unexportedCount == 1 and b.selectedSection == 0 and e.parts_seen == ["3:0.4639", "5:0"]
    export(b)
    assert pdfs(tmp_path / "Book") == saved_files("Book")


@pytest.mark.parametrize("newer", [False, True], ids=["as saved", "with unknown fields"])
def test_a_book_exported_by_2_15_opens_with_its_choices(app, tmp_path, newer):
    pdf = make_pdf(tmp_path / "Book.pdf", "Book")
    _written(SAVED_SETTINGS, tmp_path / "settings.json")
    b = app()
    _written(SAVED_CORRECTIONS, corrections.folder() / f"{fingerprint(pdf).replace(':', '')}.json", pdf, newer)
    e = app.add(b, "Book")
    _as_it_was_left(e)
    assert b.unexportedCount == 0
    export(b)
    assert pdfs(tmp_path / "Book") == saved_files("Book")
    b.undoLearned()                                               # and all of it can be taken back
    _settled(b, e)
    assert [s.title for s in e.plan.sections] == TITLES and not e.plan.fixes and e.plan.page_edits.empty


def test_a_folder_exported_by_2_15_is_still_understood(app, tmp_path):
    """Its record says which file was made from what: only the missing file is written, a renamed
    chapter's old files go, By chapter reads it. Fields from a newer Split+ do not matter."""
    pdf = make_pdf(tmp_path / "Book.pdf", "Book")
    _written(SAVED_SETTINGS, tmp_path / "settings.json")
    b = app()
    _written(SAVED_CORRECTIONS, corrections.folder() / f"{fingerprint(pdf).replace(':', '')}.json", pdf)
    app.add(b, "Book")
    export(b)
    folder = tmp_path / "Book"
    record = json.loads(SAVED_EXPORT_RECORD.replace("ABC Maths", "Book"))
    assert [f["name"] for f in record["files"]] == list(saved_files("Book"))
    for f in record["files"]:
        data = (folder / f["name"]).read_bytes()
        f["size_bytes"], f["sha256"] = len(data), hashlib.sha256(data).hexdigest()
    _written(json.dumps(record), folder / MANIFEST_NAME, pdf, newer=True)
    split = read_split_book(folder)
    assert [(c.number_text, c.title) for c in split.chapters] \
        == [("7", "Sets I"), ("2", "Algebra Basics"), ("3", "Coordinate Geometry")]
    lost = folder / TWO / "Book - Ch-02 - Part 3 - Case-Based.pdf"
    lost.unlink()
    before = stamps(folder)
    export(b, "exportMissing")
    after = stamps(folder)
    assert set(after) - set(before) == {lost} and {p: t for p, t in after.items() if p != lost} == before
    _written(json.dumps(record), folder / MANIFEST_NAME, pdf, newer=True)
    rename(b, 0, "Sets II", "7")
    export(b, "exportReplace")
    assert pdfs(folder) == {n.replace("Sets I", "Sets II"): w for n, w in saved_files("Book").items()}


def test_settings_saved_by_2_15_stay(tmp_path):
    path = tmp_path / "settings.json"
    _written(SAVED_SETTINGS, path, newer=True)
    was = json.loads(path.read_text(encoding="utf-8"))
    s = Settings.load(path)
    assert not s.reset_reason and not s.unread
    o = s.export_options()
    assert (o.chapter_pattern, o.subsection_files, s.if_split, s.open_after_export) \
        == ("Chapter {num} - {title}", True, "replace", False)
    assert s.names()[:4] == ["Theory", "MCQs", "Assertion-Reason", "Case-Based"]
    s.save(path)
    assert json.loads(path.read_text(encoding="utf-8")) == was    # what it does not know is kept too


# ------------------------------------------------------------------- Export all ready

def _batch(b):
    out = []
    b.batchFinished.connect(out.append)
    b.exportAllReady()
    assert wait_until(lambda: out, 60), b.said
    assert len(out) == 1 and not b.exporting and b.done == []     # one summary, no dialog per book
    return out[0]


def test_export_all_ready_takes_the_ready_books_one_after_another(app, monkeypatch, tmp_path):
    b = app()
    ready = app.add(b, "Ready")
    unsure = app.add(b, "Unsure")
    unsure.plan.sections[1].certainty = Certainty.CHECK
    app.add(b, "Page", doubts=[NeedsYou(3, "page 3 is faint")])
    app.add(b, "Maybe", suggestions=[Suggestion(6, "A possible start")])
    nothing = app.add(b, "Nothing")
    for s in nothing.plan.sections:
        s.included = False
    part = app.add(b, "Part")
    part.plan.sections[0].subsections[0].certainty = Certainty.CHECK
    gappy = app.add(b, "Gappy")
    gappy.plan.sections[1].start_page = 7                         # pages in no section
    b.selectBook(b._entries.index(part))
    last = app.add(b, "Last")
    copy_of = tmp_path / "copy" / "Ready.pdf"
    copy_of.parent.mkdir()
    copy_of.write_bytes((tmp_path / "Ready.pdf").read_bytes())
    (twin,) = b.add_paths([copy_of])
    assert wait_until(lambda: twin.state == BookState.HELD, 30)
    b.selectBook(0)
    rename(b, 0, "Mine")
    unsure.edits += 1
    b.selectBook(3)
    b._refresh_plan()
    assert b.readyCount == 2
    held = Held(monkeypatch, tmp_path)
    text = _batch(b)
    assert held.names == ["Ready", "Last"] and held.most == 1 and all(o.subsection_files for o in held.options)
    assert held.plans[0].sections[0].title == "Mine" and b._entry() is b._entries[3]
    assert all(n in text for n in ("Unsure", "Page", "Maybe", "Nothing", "Part", "Gappy"))
    assert [e.name for e in b._entries if e.exported_to] == ["Ready", "Last"]
    assert not ready.unexported and not last.unexported and unsure.unexported
    b.setSubsectionFiles(False)                                   # a doubtful part is no question then
    b._refresh_plan()
    _batch(b)
    assert held.names[2:] == ["Ready", "Part", "Last"]


def test_a_book_that_fails_does_not_stop_the_rest(app, tmp_path):
    b = app()
    b.setSubsectionFiles(False)
    one, bad, three = (app.add(b, n) for n in ("One", "Bad", "Three"))
    for i in range(3):
        b.selectBook(i)
        rename(b, 0, "Mine")
    make_pdf(tmp_path / "Bad.pdf", "changed")                     # not the PDF whose chapters were found
    text = _batch(b)
    assert "Bad" in text
    assert [bool(e.exported_to) for e in (one, bad, three)] == [True, False, True]
    assert [e.unexported for e in (one, bad, three)] == [False, True, False]
    assert not pdfs(tmp_path / "Bad") and pdfs(tmp_path / "One") and pdfs(tmp_path / "Three")
    b.selectBook(2)
    export(b, "exportKeepBoth")                                   # and exporting goes on working


def test_books_changed_removed_or_stopped_while_the_others_are_written(app, monkeypatch, tmp_path):
    b = app()
    books = [app.add(b, n) for n in ("One", "Two", "Three", "Four")]
    held = Held(monkeypatch, tmp_path, hold=True)
    out = []
    b.batchFinished.connect(out.append)
    b.exportAllReady()
    assert wait_until(lambda: held.names == ["One"])
    b.exportAllReady()                                            # pressed twice: still one run
    b.selectBook(2)
    rename(b, 0, "Later")                                         # taken as it is when its turn comes
    books[3].plan.sections[0].certainty = Certainty.CHECK         # has a question by then
    b.removeBook(1)
    held.gate.set()
    assert wait_until(lambda: out, 60)
    assert held.names == ["One", "Three"] and held.plans[1].sections[0].title == "Later"
    assert not books[2].unexported and not books[3].exported_to
    books[3].plan.sections[0].certainty = Certainty.SURE
    held.gate.clear()
    b.exportAllReady()
    assert wait_until(lambda: len(held.names) == 3)
    b.cancelExport()                                              # Stop: the ones not begun are left
    held.gate.set()
    assert wait_until(lambda: len(out) == 2, 60)
    assert len(held.names) == 3 and not books[3].exported_to and not b.exporting


@pytest.mark.parametrize("choice, taken", [(0, ["New"]), (2, ["Old", "New"])])
def test_export_all_ready_and_books_split_before(app, monkeypatch, tmp_path, choice, taken):
    """Ask me: left alone. Replace: not where the user wrote on a file."""
    b = app()
    b.setSubsectionFiles(False)
    for name in ("Old", "Noted"):
        app.add(b, name)
        export(b)
    mine = next((tmp_path / "Noted").glob("*Ch-01*.pdf"))
    mine.write_bytes(mine.read_bytes() + b"\n% a note\n")
    note = mine.read_bytes()
    app.add(b, "New")
    b.setIfSplit(choice)
    b.done.clear()
    held = Held(monkeypatch, tmp_path, real=True)
    _batch(b)
    assert held.names == taken and mine.read_bytes() == note and pdfs(tmp_path / "New")
    assert not (tmp_path / "Old (2)").exists() and not (tmp_path / "Noted (2)").exists()
