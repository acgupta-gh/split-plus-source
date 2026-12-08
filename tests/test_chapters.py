"""Chapter folders: the same chapter gathered from several split books.

Every test works in tmp_path with small generated PDFs; the chapter map file
is never the real one."""
import json
import logging
from pathlib import Path

import pymupdf
import pytest

from splitplus.export import MANIFEST_NAME, ExportOptions, export_book
from splitplus.export import safewrite
from splitplus.fingerprint import fingerprint, sha256_file
from splitplus.library import (BookReadError, ChapterMap, ChapterMaps, book_subject,
                               collect_chapter_folders, merge_chapter, normalise_title,
                               read_split_book, suggest_groups, title_similarity)
from splitplus.library import chapters as chmod
from splitplus.models import BookPlan, Section, SectionKind


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))


# ------------------------------------------------------------------ makers

def make_pdf(path: Path, pages: int, label: str, toc=None) -> Path:
    doc = pymupdf.open()
    for i in range(1, pages + 1):
        doc.new_page(width=300, height=400).insert_text((30, 50), f"{label} p{i}", fontsize=12)
    if toc:
        doc.set_toc(toc)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    doc.close()
    return path


def fake_book(root: Path, name: str, chapters, fp: str | None = None, source: str | None = None,
              old: bool = False, extra=()) -> Path:
    """A split book folder with a manifest. chapters: (number, title) or
    (number, title, parts). old=True writes a manifest as 2.0 did (no book
    name, no chapter number)."""
    folder = root / name
    files = []
    for k, ch in enumerate(chapters):
        number, title = ch[0], ch[1]
        parts = ch[2] if len(ch) > 2 else 1
        for n in range(1, parts + 1):
            stem = f"{name} - Ch-{number:02d} - {title}" + (f" - Part {n}" if parts > 1 else "")
            make_pdf(folder / f"{stem}.pdf", 2, f"{name} {title} {n}",
                     toc=[[1, f"{title} start", 1], [2, "Exercises", 2]])
            e = {"name": f"{stem}.pdf", "kind": "chapter",
                 "title": title + (f" (Part {n})" if parts > 1 else ""),
                 "part": n if parts > 1 else None, "book_part": "",
                 "source_pages": [[10 * k + 1 + n, 10 * k + 2 + n]]}
            if not old:
                e["number"], e["number_text"] = number, str(number)
            files.append(e)
    for kind, title, fname in extra:
        make_pdf(folder / fname, 1, title)
        files.append({"name": fname, "kind": kind, "title": title, "part": None, "source_pages": [[1, 1]]})
    manifest = {"app": "Split+", "status": "done",
                "source": {"name": source or f"{name}.pdf", "fingerprint": fp or f"100:{name}", "pages": 99},
                "options": {"book_name": ""}, "files": files}
    if not old:
        manifest["book"] = name
    (folder / MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    return folder


def temps(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.name.startswith(safewrite.TEMP_PREFIX)]


# ------------------------------------------------------------------ reading split books

def test_real_export_manifest_feeds_read_split_book(tmp_path):
    src = make_pdf(tmp_path / "11A_WB_TB_ABC_2025-26.pdf", 9, "book")
    plan = BookPlan(str(src), fingerprint(src), 9, sections=[
        Section(1, 1, SectionKind.FRONT_MATTER, "Contents"),
        Section(2, 4, SectionKind.CHAPTER, "Partnership", "15"),
        Section(5, 7, SectionKind.CHAPTER, "Goodwill", "V"),
        Section(8, 9, SectionKind.APPENDIX, "Tables", "1")])
    res = export_book(plan, src, tmp_path / "out", ExportOptions(include_front_matter=True))
    assert res.ok, res.message
    m = json.loads(res.manifest_path.read_text(encoding="utf-8"))
    assert m["book"] == "11A_WB_TB_ABC_2025-26"
    chap = [f for f in m["files"] if f["kind"] == "chapter"]
    assert [(f["number"], f["number_text"]) for f in chap] == [(15, "15"), (5, "V")]

    book = read_split_book(res.out_dir)
    assert book.name == "11A_WB_TB_ABC_2025-26" and book.fingerprint == plan.fingerprint
    assert [(c.number, c.title, c.start_page) for c in book.chapters] == [(15, "Partnership", 2), (5, "Goodwill", 5)]
    assert all(c.path.is_file() for c in book.chapters)   # front matter, appendix, index left out
    assert book_subject(book) == "11A"


def test_old_manifest_still_loads_and_number_comes_from_file_name(tmp_path):
    folder = fake_book(tmp_path, "Old Book", [(3, "Partnership"), (12, "Cash Flow")], old=True,
                       extra=[("front_matter", "Contents", "Old Book - 00 - Contents.pdf"),
                              ("subsection", "Partnership - MCQ", "Old Book - Ch-03 - Partnership - MCQ.pdf")])
    book = read_split_book(folder)
    assert book.name == "Old Book"
    assert [(c.number, c.title) for c in book.chapters] == [(3, "Partnership"), (12, "Cash Flow")]


def test_size_capped_chapter_parts_are_one_chapter(tmp_path):
    book = read_split_book(fake_book(tmp_path, "B", [(1, "Big", 3), (2, "Small")]))
    assert [(c.title, len(c.paths)) for c in book.chapters] == [("Big", 3), ("Small", 1)]


def test_unreadable_book_folders_say_why(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(BookReadError, match="no split_manifest.json"):
        read_split_book(tmp_path / "empty")
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / MANIFEST_NAME).write_text("{not json", encoding="utf-8")
    with pytest.raises(BookReadError, match="could not be read"):
        read_split_book(bad)


def test_subject_from_coc_name_or_given(tmp_path):
    coc = read_split_book(fake_book(tmp_path, "12E_WB_QB_PQR_2", [(1, "Money")]))
    plain = read_split_book(fake_book(tmp_path, "Economics Notes", [(1, "Money")]))
    assert book_subject(coc, "ignored") == "12E"
    assert book_subject(plain, "  Class 12   Economics ") == "Class 12 Economics"
    assert book_subject(plain) == ""


# ------------------------------------------------------------------ matching

@pytest.mark.parametrize("a, b", [
    ("Chapter 5: Partnership", "Ch-5 Partnership"),
    ("Unit V - Goodwill: Nature & Valuation", "Goodwill - Nature and Valuation"),
    ("12. Cash Flow Statements", "CASH FLOW STATEMENT"),
    ("Financial Statements of Not-for-Profit Organisations", "Financial Statement of Not for Profit Organizations"),
    ("Recording of Transactions - II", "Recording of Transactions 2"),
    ("Analysis of Financial Statements", "Financial Statements: Analysis"),
    ("Chapter 3 Unit IV: Money & Banking", "Money and Banking"),
])
def test_same_chapter_in_other_words_matches(a, b):
    assert title_similarity(a, b) >= chmod.SURE, (normalise_title(a), normalise_title(b))


@pytest.mark.parametrize("a, b", [
    ("Issue of Shares", "Issue of Debentures"),
    ("Recording of Transactions - I", "Recording of Transactions - II"),
    ("Admission of a Partner", "Retirement of a Partner"),
    ("Introduction to Accounting", "Introduction to Macroeconomics"),
    ("Accounting for Share Capital", "Accounting for Debentures"),
])
def test_different_chapters_do_not_match(a, b):
    assert title_similarity(a, b) < chmod.MATCH


def test_normalise_keeps_words_that_look_like_numbers():
    assert normalise_title("Mix of Products") == "mix product"
    assert normalise_title("Introduction") == "introduction"
    assert normalise_title("Chapter 5") == "chapter 5"     # nothing but a number: kept


def _three_books(tmp_path):
    a = fake_book(tmp_path, "Alpha", [(1, "Partnership: Fundamentals"), (2, "Goodwill"),
                                      (3, "Issue of Shares"), (4, "Cash Flow Statement")], fp="1:a")
    b = fake_book(tmp_path, "Beta", [(5, "Partnership Fundamentals"), (6, "Goodwill: Nature & Valuation"),
                                     (7, "Issue of Debentures"), (8, "Cash Flow Statements")], fp="1:b")
    c = fake_book(tmp_path, "Gamma", [(1, "Ch-1 Partnership - Fundamentals"), (2, "Unit II: Goodwill"),
                                      (9, "Ratio Analysis")], fp="1:c")
    return [read_split_book(x) for x in (a, b, c)]


def _by_titles(groups):
    return [sorted((m.chapter.book, m.chapter.title) for m in g.members) for g in groups]


def test_suggest_groups_matches_by_title_and_never_forces(tmp_path):
    books = _three_books(tmp_path)
    groups = suggest_groups(books)
    got = _by_titles(groups)
    assert [("Alpha", "Partnership: Fundamentals"), ("Beta", "Partnership Fundamentals"),
            ("Gamma", "Ch-1 Partnership - Fundamentals")] in got
    assert [("Alpha", "Goodwill"), ("Gamma", "Unit II: Goodwill")] in got
    assert [("Alpha", "Cash Flow Statement"), ("Beta", "Cash Flow Statements")] in got
    # unsure or different: each stays on its own
    assert [("Alpha", "Issue of Shares")] in got and [("Beta", "Issue of Debentures")] in got
    assert [("Gamma", "Ratio Analysis")] in got
    assert [("Beta", "Goodwill: Nature & Valuation")] in got     # only 'goodwill' in common: not forced
    for g in groups:
        books_in = [m.chapter.fingerprint for m in g.members]
        assert len(books_in) == len(set(books_in))               # one chapter per book
        assert all(not m.confirmed for m in g.members)
    part = next(g for g in groups if len(g.members) == 3)
    assert part.sure and part.confidence >= chmod.SURE and part.needs_review
    assert part.name == "Partnership: Fundamentals"


def test_chapter_number_only_breaks_ties(tmp_path):
    a = read_split_book(fake_book(tmp_path, "A", [(2, "Cash Flow"), (6, "Ratios")], fp="1:a"))
    b = read_split_book(fake_book(tmp_path, "B", [(5, "Cash Flow"), (2, "Cash Flow"), (9, "Ratios")], fp="1:b"))
    groups = suggest_groups([a, b])
    cash = next(g for g in groups if any(m.chapter.book == "A" and m.chapter.title == "Cash Flow" for m in g.members))
    assert sorted(m.chapter.number for m in cash.members) == [2, 2]
    # numbers differ but the title is the same: still one group
    ratios = next(g for g in groups if g.name == "Ratios")
    assert sorted(m.chapter.number for m in ratios.members) == [6, 9]


def test_a_group_never_takes_two_chapters_of_one_book(tmp_path):
    books = [read_split_book(fake_book(tmp_path, n, chs, fp=f"1:{n}")) for n, chs in (
        ("A", [(1, "Cash Flow")]), ("B", [(1, "Cash Flow"), (2, "Cash Flow")]),
        ("C", [(1, "Cash Flow")]), ("D", [(1, "Cash Flow")]))]
    groups = suggest_groups(books)
    assert sorted(len(g.members) for g in groups) == [1, 4]
    for g in groups:
        assert len({m.chapter.fingerprint for m in g.members}) == len(g.members)


def test_confirmed_places_win_and_survive_a_resplit(tmp_path):
    books = _three_books(tmp_path)
    cmap = ChapterMap("11A")
    shares = next(ch for ch in books[0].chapters if ch.title == "Issue of Shares")
    deb = next(ch for ch in books[1].chapters if ch.title == "Issue of Debentures")
    cid = cmap.add_chapter("Company Accounts").id
    cmap.confirm(shares, cid)
    cmap.confirm(deb, cid)        # he says they belong together, though titles differ

    again = [read_split_book(b.folder) for b in books]     # the same books read afresh
    groups = suggest_groups(again, cmap)
    first = groups[0]
    assert first.canonical_id == cid and first.name == "Company Accounts"
    assert sorted(m.chapter.title for m in first.members) == ["Issue of Debentures", "Issue of Shares"]
    assert all(m.confirmed and m.confidence == 1.0 for m in first.members)
    assert not first.needs_review

    # re-split with a corrected title: same book, same first page
    manifest = books[0].folder / MANIFEST_NAME
    m = json.loads(manifest.read_text(encoding="utf-8"))
    for f in m["files"]:
        if f["title"] == "Issue of Shares":
            f["title"] = "Issue of Equity Shares"
    manifest.write_text(json.dumps(m), encoding="utf-8")
    resplit = read_split_book(books[0].folder)
    renamed = next(ch for ch in resplit.chapters if ch.title == "Issue of Equity Shares")
    assert renamed.key != shares.key
    assert cmap.assigned(renamed, resplit.chapters) == cid
    # a different book with the same chapter key is NOT placed
    other = read_split_book(fake_book(tmp_path, "Delta", [(3, "Issue of Shares")], fp="1:d"))
    assert cmap.assigned(other.chapters[0], other.chapters) is None


def test_confirmed_canonical_name_attracts_new_books(tmp_path):
    books = _three_books(tmp_path)
    cmap = ChapterMap("11A")
    groups = suggest_groups(books[:2], cmap)
    cash = next(g for g in groups if g.name == "Cash Flow Statement")
    cid = cmap.confirm_group(cash)
    assert cash.canonical_id == cid and all(m.confirmed for m in cash.members)
    new = read_split_book(fake_book(tmp_path, "Epsilon", [(14, "Chapter 14: Cash-Flow Statement")], fp="1:e"))
    groups = suggest_groups([*books[:2], new], cmap)
    g = next(g for g in groups if g.canonical_id == cid)
    newcomer = next(m for m in g.members if m.chapter.book == "Epsilon")
    assert not newcomer.confirmed and newcomer.confidence >= chmod.SURE
    assert len(g.members) == 3


# ------------------------------------------------------------------ memory

def test_chapter_maps_round_trip_and_edits(tmp_path):
    books = _three_books(tmp_path)
    store = ChapterMaps.open()
    assert store.path == tmp_path / "localappdata" / "SplitPlus" / "chapter_maps.json"
    cmap = store.get("11A")
    assert store.get(" 11a ") is cmap
    p = cmap.add_chapter("Partnership")
    g = cmap.add_chapter("Goodwill")
    c = cmap.add_chapter("Cash flow", index=0)
    assert [x.name for x in cmap.chapters] == ["Cash flow", "Partnership", "Goodwill"]
    cmap.reorder([p.id, g.id, c.id])
    cmap.move_chapter(c.id, 1)
    cmap.rename_chapter(c.id, "  Cash   Flow ")
    assert [x.name for x in cmap.chapters] == ["Partnership", "Cash Flow", "Goodwill"]
    with pytest.raises(ValueError):
        cmap.rename_chapter(c.id, "  ")
    with pytest.raises(ValueError):
        cmap.reorder([p.id])
    alpha = books[0].chapters
    cmap.confirm(alpha[0], p.id)
    cmap.confirm(alpha[1], c.id)
    cmap.move(alpha[1], g.id)                       # moved, not duplicated
    cmap.confirm(alpha[3], c.id)
    assert cmap.unassign(alpha[3]) and not cmap.unassign(alpha[3])
    store.save()
    assert temps(store.path.parent) == []

    again = ChapterMaps.open()
    m2 = again.get("11A")
    assert [x.name for x in m2.chapters] == ["Partnership", "Cash Flow", "Goodwill"]
    assert m2.assigned(alpha[0]) == p.id and m2.assigned(alpha[1]) == g.id and m2.assigned(alpha[3]) is None
    assert len(m2.assignments) == 2
    m2.remove_chapter(g.id)
    assert m2.assigned(alpha[1]) is None and len(m2.assignments) == 1
    assert again.subjects() == ["11A"]


def test_missing_or_damaged_map_file_starts_empty(tmp_path, caplog):
    path = tmp_path / "maps.json"
    assert ChapterMaps.open(path).maps == {}
    path.write_text('{"schema": 1, "subjects": [', encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="splitplus"):
        store = ChapterMaps.open(path)
    assert store.maps == {}
    assert any("damaged" in r.getMessage() for r in caplog.records)
    kept = list(tmp_path.glob("maps.json.corrupt-*"))
    assert len(kept) == 1 and kept[0].read_text(encoding="utf-8").startswith('{"schema"')
    store.get("X").add_chapter("One")
    store.save()
    assert ChapterMaps.open(path).get("X").chapters[0].name == "One"


def test_a_map_file_that_cannot_be_read_is_never_overwritten(tmp_path, monkeypatch):
    """Review finding 5: a file held a moment by a virus scanner was taken for a damaged
    one; when it could not be moved aside either, the next save replaced every place."""
    path = tmp_path / "maps.json"
    good = ChapterMaps.open(path)
    good.get("11A").add_chapter("Partnership")
    good.save()
    before = path.read_bytes()
    real_read = Path.read_text

    def locked(self, *a, **k):
        if self == path:
            raise PermissionError(13, "The process cannot access the file")
        return real_read(self, *a, **k)
    monkeypatch.setattr(Path, "read_text", locked)
    store = ChapterMaps.open(path)
    assert store.maps == {} and store.unreadable
    assert list(tmp_path.glob("maps.json.corrupt-*")) == []        # not mistaken for damage
    store.get("12A").add_chapter("Vectors")
    with pytest.raises(OSError):
        store.save()
    assert path.read_bytes() == before
    monkeypatch.undo()
    assert ChapterMaps.open(path).get("11A").chapters[0].name == "Partnership"

    # damaged AND it cannot be moved aside: also never overwritten
    path.write_text('{"schema": 1, "subjects": [', encoding="utf-8")
    monkeypatch.setattr(chmod.os, "replace", lambda *a, **k: (_ for _ in ()).throw(PermissionError(13, "busy")))
    store = ChapterMaps.open(path)
    assert store.unreadable
    with pytest.raises(OSError):
        store.save()
    assert path.read_text(encoding="utf-8") == '{"schema": 1, "subjects": ['


def test_bad_entries_are_left_out_not_fatal(tmp_path):
    path = tmp_path / "maps.json"
    path.write_text(json.dumps({"schema": 1, "subjects": [
        {"subject": "A", "chapters": [{"id": "k1", "name": "One"}, {"name": "no id"}],
         "assignments": [{"fingerprint": "1:a", "key": "|x", "chapter": "k1"},
                         {"fingerprint": "1:a"}, {"fingerprint": "1:a", "key": "|y", "chapter": "gone"}]},
        {"no subject": True}]}), encoding="utf-8")
    store = ChapterMaps.open(path)
    m = store.get("A")
    assert [c.name for c in m.chapters] == ["One"] and len(m.assignments) == 1
    assert store.subjects() == ["A"]


# ------------------------------------------------------------------ chapter folders

def _placed(tmp_path):
    books = _three_books(tmp_path / "books")
    cmap = ChapterMap("11A")
    groups = suggest_groups(books, cmap)
    for g in groups:
        if len(g.members) > 1:
            cmap.confirm_group(g)
    return books, cmap


def test_collect_copies_placed_chapters_only(tmp_path):
    books, cmap = _placed(tmp_path)
    root = tmp_path / "Chapters"
    seen = []
    res = collect_chapter_folders(cmap, books, root, progress=lambda f, t: seen.append(f))
    assert res.ok and res.problems == [] and len(res.written) == 7 and res.skipped == []
    names = sorted(p.relative_to(root).as_posix() for p in res.written)
    assert "11A/01 Partnership - Fundamentals/Gamma - Ch 01 - Ch-1 Partnership - Fundamentals.pdf" in names
    assert "11A/02 Goodwill/Alpha - Ch 02 - Goodwill.pdf" in names
    assert "11A/03 Cash Flow Statement/Beta - Ch 08 - Cash Flow Statements.pdf" in names
    assert not any("Ratio" in n or "Shares" in n for n in names)   # not placed: not copied
    sources = {sha256_file(c.path) for b in books for c in b.chapters}
    assert {sha256_file(p) for p in res.written} <= sources and len({sha256_file(p) for p in res.written}) == 7
    assert seen[-1] == 1.0 and temps(root) == []


def test_collect_skips_identical_and_never_replaces_a_different_file(tmp_path):
    books, cmap = _placed(tmp_path)
    root = tmp_path / "Chapters"
    first = collect_chapter_folders(cmap, books, root)
    target = next(p for p in first.written if p.name == "Alpha - Ch 02 - Goodwill.pdf")
    other = next(p for p in first.written if p.name.startswith("Beta - Ch 08"))
    mine = b"his own notes, not a chapter"
    other.write_bytes(mine)                          # he replaced one file with his own

    again = collect_chapter_folders(cmap, books, root)
    assert target in again.skipped and len(again.skipped) == 6
    assert [p.name for p in again.written] == ["Beta - Ch 08 - Cash Flow Statements (2).pdf"]
    assert other.read_bytes() == mine                # never overwritten
    third = collect_chapter_folders(cmap, books, root)
    assert third.written == [] and len(third.skipped) == 7   # the ' (2)' copy is recognised too


def test_collect_reports_a_missing_source_and_carries_on(tmp_path):
    books, cmap = _placed(tmp_path)
    gone = books[1].chapters[0].path
    gone.unlink()
    res = collect_chapter_folders(cmap, books, tmp_path / "Chapters")
    assert len(res.written) == 6 and len(res.problems) == 1 and not res.ok
    assert "no longer in" in res.problems[0] and gone.name in res.problems[0]
    assert "1 problem" in res.message


def test_collect_too_long_path_is_a_problem_not_a_crash(tmp_path):
    books, cmap = _placed(tmp_path)
    deep = tmp_path / ("x" * 120) / ("y" * 100)
    res = collect_chapter_folders(cmap, books, deep)
    assert res.written == [] and res.problems and "too long" in res.problems[0]


def test_collect_cancel_stops_cleanly(tmp_path):
    books, cmap = _placed(tmp_path)
    root = tmp_path / "Chapters"
    calls = {"n": 0}

    def cancel():
        calls["n"] += 1
        return calls["n"] > 3

    res = collect_chapter_folders(cmap, books, root, cancel=cancel)
    assert res.cancelled and not res.ok and res.message.startswith("Cancelled.")
    assert 0 < len(res.written) < 7 and temps(root) == []


# ------------------------------------------------------------------ one PDF per chapter

def test_merge_nests_each_books_bookmarks(tmp_path):
    books, cmap = _placed(tmp_path)
    cid = cmap.chapters[0].id
    chs = cmap.chapters_in(cid, books)
    assert [c.book for c in chs] == ["Alpha", "Beta", "Gamma"]
    out = tmp_path / "merged" / "Partnership.pdf"
    res = merge_chapter(chs, out, title="Partnership")
    assert res.ok and res.path == out and res.page_count == 6
    with pymupdf.open(out) as d:
        toc = d.get_toc()
        assert d.metadata["title"] == "Partnership"
    assert [e for e in toc if e[0] == 1] == [
        [1, "Alpha - Ch 1 - Partnership: Fundamentals", 1],
        [1, "Beta - Ch 5 - Partnership Fundamentals", 3],
        [1, "Gamma - Ch 1 - Ch-1 Partnership - Fundamentals", 5]]
    assert toc[1] == [2, "Partnership: Fundamentals start", 1] and toc[2] == [3, "Exercises", 2]
    assert toc[4:6] == [[2, "Partnership Fundamentals start", 3], [3, "Exercises", 4]]
    again = merge_chapter(chs, out)
    assert again.ok and again.path.name == "Partnership (2).pdf"     # never replaced
    assert temps(tmp_path / "merged") == []


def test_merge_keeps_where_a_bookmark_points_on_its_page(tmp_path):
    a = read_split_book(fake_book(tmp_path, "A", [(1, "One")], fp="1:a"))
    src = a.chapters[0].path
    with pymupdf.open(src) as d:
        d.set_toc([[1, "Half way", 2, {"kind": pymupdf.LINK_GOTO, "to": pymupdf.Point(0, 180)}]])
        d.save(str(tmp_path / "x.pdf"))
    (tmp_path / "x.pdf").replace(src)
    with pymupdf.open(src) as d:
        want = d.get_toc(simple=False)[0][3]["to"]
    res = merge_chapter(a.chapters, tmp_path / "m.pdf")
    with pymupdf.open(res.path) as d:
        got = d.get_toc(simple=False)[1]
    assert got[:3] == [2, "Half way", 2] and abs(got[3]["to"].y - want.y) < 1


def test_merge_joins_all_parts_of_a_capped_chapter(tmp_path):
    a = read_split_book(fake_book(tmp_path, "A", [(1, "Big", 2)], fp="1:a"))
    b = read_split_book(fake_book(tmp_path, "B", [(4, "Big")], fp="1:b"))
    res = merge_chapter([a.chapters[0], b.chapters[0]], tmp_path / "Big.pdf")
    assert res.ok and res.page_count == 6
    with pymupdf.open(res.path) as d:
        top = [e for e in d.get_toc() if e[0] == 1]
    assert top == [[1, "A - Ch 1 - Big", 1], [1, "B - Ch 4 - Big", 5]]


def test_merge_refuses_missing_or_encrypted_and_writes_nothing(tmp_path):
    a = read_split_book(fake_book(tmp_path, "A", [(1, "One")], fp="1:a"))
    b = read_split_book(fake_book(tmp_path, "B", [(1, "One")], fp="1:b"))
    b.chapters[0].path.unlink()
    out = tmp_path / "out" / "One.pdf"
    res = merge_chapter([a.chapters[0], b.chapters[0]], out)
    assert not res.ok and "was not found" in res.message and "Nothing was written" in res.message
    assert not out.parent.exists() or list(out.parent.iterdir()) == []

    locked = tmp_path / "locked.pdf"
    with pymupdf.open(a.chapters[0].path) as d:
        d.save(str(locked), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o")
    c = read_split_book(fake_book(tmp_path, "C", [(1, "One")], fp="1:c"))
    locked.replace(c.chapters[0].path)
    res = merge_chapter([a.chapters[0], c.chapters[0]], out)
    assert not res.ok and "password-protected" in res.message
    assert not out.parent.exists() or list(out.parent.iterdir()) == []


def test_merge_cancel_writes_nothing(tmp_path):
    books, cmap = _placed(tmp_path)
    chs = cmap.chapters_in(cmap.chapters[0].id, books)
    out = tmp_path / "merged" / "P.pdf"
    res = merge_chapter(chs, out, cancel=lambda: True)
    assert res.cancelled and not res.ok and not out.exists()
    assert not out.parent.exists() or list(out.parent.iterdir()) == []
