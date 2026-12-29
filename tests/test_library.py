"""Book library: COC names, split history, duplicate warning, folder scan.

Every test works in tmp_path; the history file is never the real one."""
import json
import os
import random
import shutil
import threading
import time
from pathlib import Path

import pymupdf
import pytest

from splitplus.export import export_book, naming
from splitplus.fingerprint import fingerprint
from splitplus.library import (DupKind, Library, check_book, coc_export_target,
                               coc_output_dir, parse_coc_name, scan_folder)
from splitplus.library import history, identity, scan
from splitplus.models import BookPlan, Section, SectionKind

CLOUD = "11A_WB_QB_LMN_2025.pdf"   # faked as a OneDrive cloud-only placeholder
WORDS = ("partnership capital goodwill revaluation retirement admission dissolution ledger "
         "journal balance sheet profit loss ratio interest drawings fixed fluctuating "
         "account debit credit cash bank share debenture issue forfeiture").split()


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    monkeypatch.setattr(history, "_default", None)
    identity.clear_cache()
    yield
    identity.clear_cache()


# ------------------------------------------------------------------ PDF makers

def _text_page(doc, rnd: random.Random, cover: bool):
    page = doc.new_page(width=420, height=595)
    if cover:  # every volume of a series shares this cover
        page.draw_rect(pymupdf.Rect(30, 40, 390, 300), color=(0.1, 0.2, 0.6), fill=(0.1, 0.2, 0.6))
        page.insert_text((60, 360), "ABC Accountancy Class 11", fontsize=22)
        return
    y = 50
    while y < 560:
        if rnd.random() < 0.12:  # a figure / table block of random size
            h = rnd.randint(40, 120)
            x0 = rnd.randint(30, 150)
            page.draw_rect(pymupdf.Rect(x0, y, rnd.randint(x0 + 80, 390), y + h),
                           color=(0.3, 0.3, 0.3), fill=(0.75, 0.75, 0.75))
            y += h + 14
            continue
        n = rnd.randint(2, 11)
        indent = 30 + (rnd.random() < 0.2) * 40
        page.insert_text((indent, y), " ".join(rnd.choice(WORDS) for _ in range(n)), fontsize=rnd.choice((9, 10, 14)))
        y += rnd.choice((12, 14, 22))


def make_book(path: Path, pages: int, seed: int) -> Path:
    doc = pymupdf.open()
    for i in range(pages):
        _text_page(doc, random.Random(seed * 10_000 + i), cover=(i == 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    return path


def make_scan(path: Path, text_pdf: Path, jpeg_quality: int | None = None, dpi: int = 60) -> Path:
    """A picture-only copy of a text book (like a scan). jpeg_quality re-encodes
    the pictures, which is what a re-saved near-duplicate looks like."""
    src, out = pymupdf.open(text_pdf), pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=dpi)
        img = pix.tobytes("jpeg", jpg_quality=jpeg_quality) if jpeg_quality else pix.tobytes("png")
        new = out.new_page(width=page.rect.width, height=page.rect.height)
        new.insert_image(new.rect, stream=img)
    path.parent.mkdir(parents=True, exist_ok=True)
    out.save(path)
    return path


def resave(src: Path, dst: Path) -> Path:
    """Same pages and text, different bytes (as when a PDF is re-saved)."""
    doc = pymupdf.open(src)
    doc.set_metadata({"title": "re-saved", "producer": "another tool"})
    dst.parent.mkdir(parents=True, exist_ok=True)
    doc.save(dst, garbage=4, deflate=True, clean=True)
    return dst


@pytest.fixture
def lib(tmp_path):
    return Library.open(tmp_path / "state" / "library.json")


# ------------------------------------------------------------------ COC names

@pytest.mark.parametrize("name, want", [
    ("11A_WB_TB_ABC_2025-26_3.pdf", ("11A", "TB", "ABC", "2025-26", 3, None)),
    ("12E_WB_SP_PQR.pdf", ("12E", "SP", "PQR", "", None, None)),
    ("11A_WB_QB_PQR_2.pdf", ("11A", "QB", "PQR", "", 2, None)),
    ("BST_WB_TN_SUA_1.pdf", ("BST", "TN", "SUA", "", 1, None)),
    ("12E_WB_QB_OTH_2025.pdf", ("12E", "QB", "OTH", "2025", None, None)),
    ("12E_WB_SP_UVW_2019-20_copy1.pdf", ("12E", "SP", "UVW", "2019-20", None, 1)),
    ("12E_WB_SP_PQR_copy4.pdf", ("12E", "SP", "PQR", "", None, 4)),
    ("12E_WB_SP_RST_2023_3.pdf", ("12E", "SP", "RST", "2023", 3, None)),
    ("11a_wb_sm_lmn_2024-25.PDF", ("11A", "SM", "LMN", "2024-25", None, None)),
    ("12E_WB_CM_DEF_2 (2).pdf", ("12E", "CM", "DEF", "", 2, 2)),
])
def test_parse_coc_name(name, want):
    info = parse_coc_name(name)
    assert info is not None, name
    assert (info.klass, info.type, info.publisher, info.year, info.volume, info.copy) == want
    assert info.stem == name[:-4]


def test_parse_coc_name_takes_paths_and_rejects_other_names():
    info = parse_coc_name(r"C:\x\COC\11A\BOOKS\TB\11A_WB_TB_ABC_2025-26_3.pdf")
    assert info.klass == "11A" and info.type_name == "Textbook" and not info.is_papers
    assert parse_coc_name("12E_WB_SP_PQR.pdf").is_papers
    for bad in ("Accountancy class 11.pdf", "11A_TB_ABC.pdf", "11A_WB_TB.pdf", "11A_WB_TB_ABC_x.pdf", ""):
        assert parse_coc_name(bad) is None, bad


def test_output_names_follow_his_scheme(tmp_path):
    src = "11A_WB_TB_ABC_2025-26_3.pdf"
    out_dir, opts = coc_export_target(tmp_path / src, tmp_path / "out", mirror_tree=True)
    assert out_dir == tmp_path / "out" / "11A" / "TB" and opts.book_subfolder
    book = Path(src).stem
    assert naming.fit_stem(out_dir / book, opts.chapter_pattern, book, 15, "Partnership") \
        == "11A_WB_TB_ABC_2025-26_3 - Ch-15 - Partnership"
    assert naming.fit_stem(out_dir, opts.paper_pattern, "12E_WB_SP_PQR", 4, "") == "12E_WB_SP_PQR - Paper 04"
    assert naming.fit_stem(out_dir, opts.scheme_pattern, "12E_WB_SP_PQR", 4, "") \
        == "12E_WB_SP_PQR - Paper 04 - Marking Scheme"
    assert coc_output_dir(tmp_path / "out", src, mirror_tree=False) == tmp_path / "out"
    assert coc_output_dir(tmp_path / "out", "Some book.pdf") == tmp_path / "out"


def test_export_end_to_end_mirrors_his_tree(tmp_path):
    src = make_book(tmp_path / "in" / "11A_WB_TB_ABC_2025-26_3.pdf", 6, seed=1)
    plan = BookPlan(str(src), fingerprint(src), 6, sections=[
        Section(1, 3, SectionKind.CHAPTER, "Partnership", "15"),
        Section(4, 6, SectionKind.CHAPTER, "Goodwill", "16")])
    out_dir, opts = coc_export_target(src, tmp_path / "out")
    res = export_book(plan, src, out_dir, opts)
    assert res.ok, res.message
    names = sorted(f.path.relative_to(tmp_path / "out").as_posix() for f in res.files)
    assert names == ["11A/TB/11A_WB_TB_ABC_2025-26_3/11A_WB_TB_ABC_2025-26_3 - Ch-15 - Partnership.pdf",
                     "11A/TB/11A_WB_TB_ABC_2025-26_3/11A_WB_TB_ABC_2025-26_3 - Ch-16 - Goodwill.pdf"]


# ------------------------------------------------------------------ signature

def test_signature_skips_the_cover_and_is_small(tmp_path):
    assert identity.sample_pages(100) == [30, 50, 70]
    assert identity.sample_pages(3) == [1, 2, 3]
    assert 1 not in identity.sample_pages(4)
    p = make_book(tmp_path / "a.pdf", 20, seed=3)
    t = time.perf_counter()
    sig = identity.identify(p).signature()
    assert time.perf_counter() - t < 5
    assert sig.pages == 20 and len(sig.hashes) == 3 and all(sig.texts)
    back = identity.Signature.from_dict(json.loads(json.dumps(sig.to_dict())))
    assert identity.same_content(sig, back)


def test_mostly_white_pages_still_hash_their_content():
    """Regression: with a median threshold a mostly white page hashed to all
    zeros, so two different sparse pages looked identical."""
    doc = pymupdf.open()
    for y in (60, 400):
        page = doc.new_page(width=420, height=595)
        page.insert_text((40, y), "Chapter heading only", fontsize=16)
    h1, h2 = identity._grid_hash(doc[0]), identity._grid_hash(doc[1])
    assert h1 != identity.FLAT and int(h1, 16) != 0
    assert not identity.page_match(h1, h2)
    assert identity.page_match(h1, h1)


def test_blank_pages_never_prove_a_match():
    flat = identity.FLAT
    a = identity.Signature(10, [3, 5, 7], [flat, flat, flat], ["", "", ""])
    b = identity.Signature(10, [3, 5, 7], [flat, flat, flat], ["", "", ""])
    assert not identity.same_content(a, b)
    one = "f" * (identity.GRID * identity.GRID // 4)
    c = identity.Signature(10, [3, 5, 7], [one, flat, flat], ["", "", ""])
    assert not identity.same_content(c, c)       # only one page with content
    d = identity.Signature(10, [3, 5, 7], [one, one, flat], ["", "", ""])
    assert identity.same_content(d, d)


# ------------------------------------------------------------------ check_book

def test_check_book_in_list_and_byte_identical(tmp_path, lib):
    a = make_book(tmp_path / "11A_WB_TB_ABC_2025-26_1.pdf", 24, seed=11)
    b = tmp_path / "_Duplicates" / "11A_WB_TB_ABC_2025-26_1_copy1.pdf"
    b.parent.mkdir()
    shutil.copyfile(a, b)
    info = check_book(a, [str(a)], library=lib)
    assert info.kind == DupKind.IN_LIST and info.message == "already in the list"
    info = check_book(b, [a], library=lib)
    assert info.kind == DupKind.IDENTICAL
    assert info.message == "same book as 11A_WB_TB_ABC_2025-26_1.pdf (byte-identical)"
    assert check_book(a, [], library=lib) is None


def test_same_fingerprint_but_different_tail_is_not_byte_identical(tmp_path, lib):
    a = tmp_path / "a.pdf"
    b = tmp_path / "b.pdf"
    a.write_bytes(b"%PDF" + b"x" * (5 * 1024 * 1024))
    b.write_bytes(b"%PDF" + b"x" * (5 * 1024 * 1024 - 1) + b"y")
    ia, ib = identity.identify(a), identity.identify(b)
    assert ia.fingerprint == ib.fingerprint
    from splitplus.library.duplicates import identical
    assert not identical(ia, ib)


def test_check_book_resaved_near_duplicate(tmp_path, lib):
    a = make_book(tmp_path / "11A_WB_QB_PQR_2.pdf", 30, seed=21)
    b = resave(a, tmp_path / "_Year unknown" / "11A_WB_QB_PQR.pdf")
    assert a.read_bytes() != b.read_bytes()
    info = check_book(b, [a], library=lib)
    assert info.kind == DupKind.LOOKS_SAME
    assert info.message == "looks like the same book as 11A_WB_QB_PQR_2.pdf (same pages, different file)"


def test_check_book_rescanned_picture_copy(tmp_path, lib):
    text = make_book(tmp_path / "src" / "t.pdf", 30, seed=31)
    a = make_scan(tmp_path / "12E_WB_SP_UVW_2019-20.pdf", text)
    b = make_scan(tmp_path / "12E_WB_SP_UVW.pdf", text, jpeg_quality=45)
    assert a.stat().st_size != b.stat().st_size
    info = check_book(b, [a], library=lib)
    assert info is not None and info.kind == DupKind.LOOKS_SAME


@pytest.mark.parametrize("pictures", [False, True])
def test_volumes_of_one_series_never_alarm(tmp_path, lib, pictures):
    """ABC _1, _2, _3 share the cover; even with the SAME page count they must
    not be called the same book."""
    vols = []
    for v in (1, 2, 3):
        p = make_book(tmp_path / "src" / f"v{v}.pdf", 40, seed=100 + v)
        if pictures:
            p = make_scan(tmp_path / f"11A_WB_TB_ABC_2025-26_{v}.pdf", p)
        vols.append(p)
    for v in vols:
        assert check_book(v, [o for o in vols if o != v], library=lib) is None, v.name


def test_split_history_answers_already_split(tmp_path, lib):
    a = make_book(tmp_path / "11A_WB_TB_ABC_2025-26_3.pdf", 26, seed=41)
    out = tmp_path / "out" / "11A_WB_TB_ABC_2025-26_3"
    out.mkdir(parents=True)
    (out / "Ch-01.pdf").write_bytes(b"%PDF")            # that split's files are still there
    rec = lib.record_split(a, out, files=14)
    assert rec.app_version and rec.signature and rec.files == 14
    rec.date = "2026-12-03T10:00:00"
    lib.save()
    lib2 = Library.open(lib.path)
    info = check_book(a, [], library=lib2)
    assert info.kind == DupKind.SPLIT_BEFORE
    assert info.message == f"already split on 3 Dec 2026 to {out}"
    near = resave(a, tmp_path / "other" / "copy.pdf")
    info = check_book(near, [], library=lib2)
    assert info.kind == DupKind.LOOKS_SPLIT_BEFORE and "3 Dec 2026" in info.message
    # a list match comes first but the history is still told
    info = check_book(near, [a], library=lib2)
    assert info.kind == DupKind.LOOKS_SAME and "already split on 3 Dec 2026" in info.also
    assert check_book(a, [], library=lib2, use_history=False) is None


def test_corrupt_library_is_kept_aside_and_starts_fresh(tmp_path, caplog):
    path = tmp_path / "state" / "library.json"
    path.parent.mkdir(parents=True)
    path.write_text("{ this is not json", encoding="utf-8")
    with caplog.at_level("WARNING", logger="splitplus"):
        lib = Library.open(path)
    assert lib.records == []
    kept = list(path.parent.glob("library.json.corrupt-*"))
    assert len(kept) == 1 and kept[0].read_text(encoding="utf-8") == "{ this is not json"
    assert any("damaged" in r.getMessage() for r in caplog.records)
    book = make_book(tmp_path / "b.pdf", 5, seed=5)
    lib.record_split(book, tmp_path / "out", 3)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["schema"] == 1 and len(data["splits"]) == 1
    assert not list(path.parent.glob("~*.tmp")), "temp file left behind"


def test_damaged_library_recovers_from_backup(tmp_path):
    path = tmp_path / "library.json"
    lib = Library.open(path)
    book = make_book(tmp_path / "b.pdf", 5, seed=6)
    lib.record_split(book, tmp_path / "out1", 3)
    lib.record_split(book, tmp_path / "out2", 3)      # first good file becomes .bak
    assert (tmp_path / "library.json.bak").exists()
    path.write_text('{"splits": "nonsense"}', encoding="utf-8")
    again = Library.open(path)
    assert len(again.records) == 1 and again.records[0].output_folder == str(tmp_path / "out1")


# ------------------------------------------------------------------ scan_folder

def _coc_tree(tmp_path) -> Path:
    root = tmp_path / "COC" / "11A" / "BOOKS"
    tb, qb = root / "TB", root / "QB"
    v1 = make_book(tb / "11A_WB_TB_ABC_2025-26_1.pdf", 30, seed=201)
    make_book(tb / "11A_WB_TB_ABC_2025-26_2.pdf", 30, seed=202)        # same page count, other volume
    make_book(tb / "11A_WB_TB_ABC_2025-26_3.pdf", 34, seed=203)
    (tb / "_Duplicates").mkdir()
    shutil.copyfile(v1, tb / "_Duplicates" / "11A_WB_TB_ABC_2025-26_1_copy1.pdf")
    q = make_book(qb / "11A_WB_QB_PQR_2.pdf", 22, seed=301)
    resave(q, qb / "_Year unknown" / "11A_WB_QB_PQR.pdf")
    make_book(qb / "_Unidentified" / "notes from class.pdf", 4, seed=302)
    (qb / "11A_WB_QB_LMN_2025.pdf").write_bytes(b"not really here")   # cloud placeholder
    (qb / "readme.txt").write_text("x")
    return root


def _fake_cloud(monkeypatch):
    real = identity.file_attributes

    def fake(path, st=None):
        if os.path.basename(str(path)) == CLOUD:
            return identity.FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS | 0x400
        return real(path, st)
    monkeypatch.setattr(identity, "file_attributes", fake)


def test_scan_folder_default_skips_duplicates_folder(tmp_path, lib, monkeypatch):
    root = _coc_tree(tmp_path)
    _fake_cloud(monkeypatch)
    opened = []
    real_identify = scan.identify
    monkeypatch.setattr(scan, "identify", lambda p, *a: opened.append(str(p)) or real_identify(p, *a))
    seen = []
    res = scan_folder(root, library=lib, progress=lambda f, t: seen.append(f))
    names = [e.name for e in res]
    assert names == [
        "11A_WB_QB_LMN_2025.pdf", "11A_WB_QB_PQR.pdf", "11A_WB_QB_PQR_2.pdf",
        "11A_WB_TB_ABC_2025-26_1.pdf", "11A_WB_TB_ABC_2025-26_2.pdf", "11A_WB_TB_ABC_2025-26_3.pdf",
        "notes from class.pdf"]
    assert any(s.endswith("_Duplicates") for s in res.skipped_folders)
    by = {e.name: e for e in res}
    cloud = by[CLOUD]
    assert cloud.cloud_only and cloud.status == "not downloaded" and cloud.duplicate is None
    assert not any(p.endswith(CLOUD) for p in opened), "a cloud-only file was opened"
    assert by["11A_WB_QB_PQR.pdf"].duplicate.kind == DupKind.LOOKS_SAME       # parked copy, not the original
    assert by["11A_WB_QB_PQR.pdf"].duplicate.other_path.endswith("11A_WB_QB_PQR_2.pdf")
    assert by["11A_WB_QB_PQR_2.pdf"].duplicate is None
    for v in ("1", "2", "3"):
        assert by[f"11A_WB_TB_ABC_2025-26_{v}.pdf"].duplicate is None
    assert by["notes from class.pdf"].coc is None and by["notes from class.pdf"].page_count == 4
    assert by["11A_WB_TB_ABC_2025-26_3.pdf"].page_count == 34
    assert [e.name for e in res.duplicates()] == ["11A_WB_QB_PQR.pdf"]
    assert [e.name for e in res.not_downloaded()] == ["11A_WB_QB_LMN_2025.pdf"]
    assert seen and all(0 <= f < 1 for f in seen)
    assert not res.timed_out and not res.cancelled


def test_scan_folder_including_duplicates_folder(tmp_path, lib, monkeypatch):
    root = _coc_tree(tmp_path)
    _fake_cloud(monkeypatch)
    res = scan_folder(root, skip_duplicates_folders=False, library=lib)
    by = {e.name: e for e in res}
    copy = by["11A_WB_TB_ABC_2025-26_1_copy1.pdf"]
    assert copy.in_duplicates_folder
    assert copy.duplicate.kind == DupKind.IDENTICAL
    assert copy.duplicate.other_path.endswith(os.path.join("TB", "11A_WB_TB_ABC_2025-26_1.pdf"))
    assert by["11A_WB_TB_ABC_2025-26_1.pdf"].duplicate is None
    assert not res.skipped_folders


def test_scan_folder_not_recursive_history_and_list(tmp_path, lib):
    root = _coc_tree(tmp_path)
    tb = root / "TB"
    lib.record_split(tb / "11A_WB_TB_ABC_2025-26_3.pdf", tmp_path / "out", 9)
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "Ch-01.pdf").write_bytes(b"%PDF")
    res = scan_folder(tb, recursive=False, library=lib, current_list=[tb / "11A_WB_TB_ABC_2025-26_2.pdf"])
    by = {e.name: e for e in res}
    assert set(by) == {"11A_WB_TB_ABC_2025-26_1.pdf", "11A_WB_TB_ABC_2025-26_2.pdf", "11A_WB_TB_ABC_2025-26_3.pdf"}
    assert by["11A_WB_TB_ABC_2025-26_2.pdf"].duplicate.kind == DupKind.IN_LIST
    assert by["11A_WB_TB_ABC_2025-26_3.pdf"].duplicate.kind == DupKind.SPLIT_BEFORE
    assert not by["11A_WB_TB_ABC_2025-26_3.pdf"].is_duplicate           # split before is a note, not a copy
    assert by["11A_WB_TB_ABC_2025-26_1.pdf"].duplicate is None


def test_scan_folder_cancel_and_time_limit_return_quickly(tmp_path, lib):
    root = _coc_tree(tmp_path)
    t = time.perf_counter()
    res = scan_folder(root, library=lib, cancel=lambda: True)
    assert res.cancelled and time.perf_counter() - t < 2
    res = scan_folder(root, library=lib, time_limit=0)
    assert res.timed_out and time.perf_counter() - t < 4


def test_scan_folder_survives_a_stalled_listing(tmp_path, lib, monkeypatch):
    """A directory call that hangs inside Windows must not hang the scan."""
    release = threading.Event()

    def stalled(folder):
        release.wait(20)
        raise OSError(5, "stalled")
    monkeypatch.setattr(scan, "_scandir", stalled)
    t = time.perf_counter()
    try:
        res = scan_folder(tmp_path, library=lib, time_limit=0.5)
        assert res.timed_out and res.books == [] and time.perf_counter() - t < 3
    finally:
        release.set()


def test_scan_folder_reports_a_damaged_pdf(tmp_path, lib):
    (tmp_path / "12E_WB_SP_PQR.pdf").write_bytes(b"%PDF-1.7 broken")
    res = scan_folder(tmp_path, library=lib)
    assert res.books[0].status == "could not open it as a PDF" and res.books[0].duplicate is None


def test_scan_never_writes_into_the_scanned_folder(tmp_path, lib, monkeypatch):
    root = _coc_tree(tmp_path)
    _fake_cloud(monkeypatch)
    before = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    scan_folder(root, skip_duplicates_folders=False, library=lib)
    after = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    assert before == after


def test_a_copys_message_reads_as_a_sentence():
    from splitplus.library.duplicates import said
    assert said("looks like the same book as b.pdf (same pages, different file)").startswith("looks like the same")      # was "is looks like"
    assert said("same book as b.pdf (byte-identical)") == "is the same book as b.pdf (byte-identical)"
    assert said("already in the list") == "is already in the list"
