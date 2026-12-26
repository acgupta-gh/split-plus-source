"""Export stage: names, layouts, fixes, size cap and the safety rules.

Every test PDF is generated here inside tmp_path; none of his books are used.
"""
import errno
import hashlib
import json
import os
from pathlib import Path

import cv2
import numpy as np
import pymupdf
import pytest

from splitplus import appinfo
from splitplus.export import (MANIFEST_NAME, ExportOptions, ExportStatus,
                              PaperLayout, Preset, export_book)
from splitplus.export import exporter as exporter_mod
from splitplus.export import naming
from _books import rest_left_out
from splitplus.fingerprint import fingerprint, sha256_file
from splitplus.models import (BookMode, BookPlan, FixKind, PageFix, Section,
                              SectionKind)

# ----------------------------------------------------------------- helpers


def _noise_png(w=850, h=1100, seed=0, smooth=True) -> bytes:
    rng = np.random.default_rng(seed)
    if smooth:  # scan-like: gradient + light grain (JPEG beats PNG on it)
        y, x = np.mgrid[0:h, 0:w]
        img = ((x * 0.1 + y * 0.15) % 255).astype(np.uint8)
        img = np.clip(img.astype(int) + rng.integers(-12, 12, (h, w)), 0, 255).astype(np.uint8)
        img = np.dstack([img, img // 2 + 60, 255 - img])
    else:       # incompressible: for size-cap tests
        img = rng.integers(0, 256, (h, w, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def make_book(path: Path, n: int, scanned=(), noise=(), bilevel=(), seed=0) -> Path:
    """n pages; text pages say 'PAGE <n>'. scanned: smooth picture pages,
    noise: incompressible picture pages, bilevel: tiny black/white scans."""
    doc = pymupdf.open()
    for i in range(1, n + 1):
        page = doc.new_page(width=612, height=792)
        if i in scanned:
            page.insert_image(page.rect, stream=_noise_png(seed=seed + i))
        elif i in noise:
            page.insert_image(page.rect, stream=_noise_png(400, 300, seed=seed + i, smooth=False))
            page.insert_text((72, 72), f"PAGE {i}", fontsize=20)
        elif i in bilevel:  # tiny, low-resolution scan: re-saving at 200 dpi would grow it
            img = np.full((220, 170), 255, np.uint8)
            img[20:24, 20:140] = 0
            ok, buf = cv2.imencode(".png", img)
            page.insert_image(page.rect, stream=buf.tobytes())
        else:
            page.insert_text((72, 72), f"PAGE {i}", fontsize=20)
            page.insert_text((72, 120), "x" * 40, fontsize=8)  # marks top-left area
    doc.save(str(path), garbage=3, deflate=True)  # compressed, like a real book
    doc.close()
    return path


def plan_for(pdf: Path, sections, fixes=(), mode=BookMode.TEXTBOOK) -> BookPlan:
    with pymupdf.open(pdf) as d:
        n = d.page_count
    return BookPlan(str(pdf), fingerprint(pdf), n, mode, list(sections), list(fixes))


def page_numbers(pdf: Path) -> list[int]:
    out = []
    with pymupdf.open(pdf) as d:
        for p in d:
            t = p.get_text()
            out.append(int(t.split("PAGE ")[1].split()[0]) if "PAGE " in t else 0)
    return out


def all_files(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def temps(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.name.startswith("~splitplus-")]


LOSSLESS = ExportOptions(preset=Preset.LOSSLESS)


@pytest.fixture
def book(tmp_path):
    return make_book(tmp_path / "Physics Book.pdf", 30)


def textbook_plan(pdf):
    return plan_for(pdf, [
        Section(1, 2, SectionKind.FRONT_MATTER, "Contents"),
        Section(3, 10, SectionKind.CHAPTER, "Motion", "1"),
        Section(11, 20, SectionKind.CHAPTER, "Force: Laws", "Chapter 2"),
        Section(21, 25, SectionKind.CHAPTER, "Work", ""),
        Section(26, 30, SectionKind.CHAPTER, "Left out", "4", included=False),
    ])

# ----------------------------------------------------------------- chapters


def test_chapters_page_ranges_and_names(tmp_path, book):
    out = tmp_path / "out"
    src_hash = sha256_file(book)
    r = export_book(textbook_plan(book), book, out, ExportOptions())
    assert r.ok, r.message
    bd = out / "Physics Book"
    assert all_files(bd) == sorted([
        "Physics Book - Ch-01 - Motion.pdf",
        "Physics Book - Ch-02 - Force - Laws.pdf",
        "Physics Book - Ch-03 - Work.pdf",
        "Physics Book - Index.csv",   # the per-book index (on by default since sub-sections work)
        "Physics Book - Index.pdf",
        MANIFEST_NAME,
    ])
    assert page_numbers(bd / "Physics Book - Ch-01 - Motion.pdf") == list(range(3, 11))
    assert page_numbers(bd / "Physics Book - Ch-02 - Force - Laws.pdf") == list(range(11, 21))
    assert page_numbers(bd / "Physics Book - Ch-03 - Work.pdf") == list(range(21, 26))
    assert sha256_file(book) == src_hash, "the source PDF must never change"


def test_front_matter_only_when_asked(tmp_path, book):
    r = export_book(textbook_plan(book), book, tmp_path / "o",
                    ExportOptions(include_front_matter=True, book_subfolder=False))
    assert r.ok
    assert (tmp_path / "o" / "Physics Book - 00 - Contents.pdf").exists()
    assert page_numbers(tmp_path / "o" / "Physics Book - 00 - Contents.pdf") == [1, 2]


def test_progress_reaches_one_and_never_goes_back(tmp_path, book):
    seen = []
    r = export_book(textbook_plan(book), book, tmp_path / "o", LOSSLESS, progress=lambda f, t: seen.append(f))
    assert r.ok and seen[-1] == 1.0
    assert all(a <= b for a, b in zip(seen, seen[1:]))

# ----------------------------------------------------------------- sample papers


def paper_plan(pdf):
    return plan_for(pdf, [
        Section(1, 4, SectionKind.SAMPLE_PAPER, "Sample Paper 1", "1", paired_with=1),
        Section(5, 6, SectionKind.MARKING_SCHEME, "Marking Scheme", "", paired_with=0),
        Section(7, 10, SectionKind.SAMPLE_PAPER, "Sample Paper 2", "Paper 2", paired_with=3),
        Section(11, 12, SectionKind.MARKING_SCHEME, "Marking Scheme", "2", paired_with=2),
    ], mode=BookMode.SAMPLE_PAPERS)


@pytest.mark.parametrize("layout, expected", [
    (PaperLayout.SEPARATE, {
        "SP - Paper 01.pdf": [1, 2, 3, 4], "SP - Paper 01 - Marking Scheme.pdf": [5, 6],
        "SP - Paper 02.pdf": [7, 8, 9, 10], "SP - Paper 02 - Marking Scheme.pdf": [11, 12]}),
    (PaperLayout.COMBINED, {
        "SP - Paper 01 - with Marking Scheme.pdf": [1, 2, 3, 4, 5, 6],
        "SP - Paper 02 - with Marking Scheme.pdf": [7, 8, 9, 10, 11, 12]}),
    (PaperLayout.SUBFOLDERS, {
        "Question Papers/SP - Paper 01.pdf": [1, 2, 3, 4],
        "Marking Schemes/SP - Paper 01 - Marking Scheme.pdf": [5, 6],
        "Question Papers/SP - Paper 02.pdf": [7, 8, 9, 10],
        "Marking Schemes/SP - Paper 02 - Marking Scheme.pdf": [11, 12]}),
])
def test_sample_paper_layouts(tmp_path, layout, expected):
    pdf = make_book(tmp_path / "SP.pdf", 12)
    r = export_book(paper_plan(pdf), pdf, tmp_path / "o", ExportOptions(paper_layout=layout))
    assert r.ok, r.message
    bd = tmp_path / "o" / "SP"
    assert all_files(bd) == sorted([*expected, MANIFEST_NAME, "SP - Index.csv", "SP - Index.pdf"])
    for name, pages_ in expected.items():
        assert page_numbers(bd / name) == pages_, name
    kinds = {f.name: f.kind for f in r.files}
    if layout == PaperLayout.COMBINED:
        assert set(kinds.values()) == {"paper_with_scheme"}


def test_combined_with_scheme_left_out_exports_paper_alone(tmp_path):
    pdf = make_book(tmp_path / "SP.pdf", 12)
    plan = paper_plan(pdf)
    plan.sections[1].included = False
    r = export_book(plan, pdf, tmp_path / "o", ExportOptions(paper_layout=PaperLayout.COMBINED))
    assert r.ok
    assert "SP - Paper 01.pdf" in all_files(tmp_path / "o" / "SP")


def test_bad_pairing_refused(tmp_path):
    pdf = make_book(tmp_path / "SP.pdf", 12)
    plan = paper_plan(pdf)
    plan.sections[0].paired_with = 2  # paper paired with a paper
    r = export_book(plan, pdf, tmp_path / "o", ExportOptions())
    assert r.status == ExportStatus.FAILED and "paired" in r.message
    assert not (tmp_path / "o").exists()

# ----------------------------------------------------------------- fixes


def test_rotate_and_drop_blank_lossless(tmp_path, book):
    plan = rest_left_out(plan_for(book, [Section(1, 10, SectionKind.CHAPTER, "One", "1")], fixes=[
        PageFix(3, FixKind.ROTATE, 90),
        PageFix(5, FixKind.DROP_BLANK),
        PageFix(6, FixKind.DROP_BLANK, applied=False),  # undone by him: page stays
    ]))
    r = export_book(plan, book, tmp_path / "o", LOSSLESS)
    assert r.ok
    f = r.files[0]
    assert page_numbers(f.path) == [1, 2, 3, 4, 6, 7, 8, 9, 10]
    with pymupdf.open(f.path) as d:
        assert [p.rotation for p in d] == [0, 0, 90, 0, 0, 0, 0, 0, 0]
        assert "PAGE 3" in d[2].get_text()  # copied, text kept: lossless
    assert f.rotated_pages == [3] and f.dropped_pages == [5]
    assert f.source_ranges == [[1, 4], [6, 10]]


def test_clean_and_rotate_on_scanned_page_uses_cleaner_upright(tmp_path):
    pdf = make_book(tmp_path / "Scan.pdf", 4, scanned={2, 3})
    plan = plan_for(pdf, [Section(1, 4, SectionKind.CHAPTER, "A", "1")], fixes=[
        PageFix(2, FixKind.ROTATE, 90), PageFix(2, FixKind.CLEAN)])
    shapes = []

    def cleaner(img):
        shapes.append(img.shape)
        return 255 - img

    r = export_book(plan, pdf, tmp_path / "o", ExportOptions(), cleaner=cleaner)
    assert r.ok, r.message
    assert len(shapes) == 1 and shapes[0][1] > shapes[0][0], "cleaner must get the page already turned"
    with pymupdf.open(r.files[0].path) as d:
        assert d[1].rect.width > d[1].rect.height and d[1].rotation == 0
        assert len(d) == 4
    assert r.files[0].cleaned_pages == [2] and r.files[0].rotated_pages == [2]


def test_clean_without_cleaner_fails_before_writing(tmp_path, book):
    plan = rest_left_out(plan_for(book, [Section(1, 10, SectionKind.CHAPTER, "A", "1"),
                                         Section(11, 20, SectionKind.CHAPTER, "B", "2")],
                                  fixes=[PageFix(14, FixKind.CLEAN)]))
    r = export_book(plan, book, tmp_path / "o", LOSSLESS)
    assert r.status == ExportStatus.FAILED
    assert "cleaned" in r.message and "14" in r.message and "Nothing was written" in r.message
    assert not (tmp_path / "o").exists()


def test_clean_on_left_out_page_does_not_block(tmp_path, book):
    plan = rest_left_out(plan_for(book, [Section(1, 10, SectionKind.CHAPTER, "A", "1"),
                                         Section(11, 20, SectionKind.CHAPTER, "B", "2", included=False)],
                                  fixes=[PageFix(14, FixKind.CLEAN)]))
    assert export_book(plan, book, tmp_path / "o", LOSSLESS).ok


def test_cleaner_returning_garbage_fails_cleanly(tmp_path):
    pdf = make_book(tmp_path / "Scan.pdf", 4, scanned={2})
    plan = plan_for(pdf, [Section(1, 4, SectionKind.CHAPTER, "A", "1")], fixes=[PageFix(2, FixKind.CLEAN)])
    r = export_book(plan, pdf, tmp_path / "o", ExportOptions(), cleaner=lambda img: None)
    assert r.status == ExportStatus.FAILED and "page 2" in r.message
    assert [p for p in (tmp_path / "o").rglob("*.pdf")] == [] and temps(tmp_path / "o") == []

# ----------------------------------------------------------------- presets


def test_high_crisp_resaves_scans_and_copies_text_pages(tmp_path):
    pdf = make_book(tmp_path / "Mixed.pdf", 6, scanned={2, 3}, bilevel={4})
    plan = plan_for(pdf, [Section(1, 6, SectionKind.CHAPTER, "A", "1")])
    r_hc = export_book(plan, pdf, tmp_path / "hc", ExportOptions(preset=Preset.HIGH_CRISP))  # 2.4: no longer the default
    r_ll = export_book(plan, pdf, tmp_path / "ll", LOSSLESS)
    assert r_hc.ok and r_ll.ok
    assert r_hc.files[0].size_bytes < r_ll.files[0].size_bytes
    with pymupdf.open(r_hc.files[0].path) as d:
        assert "PAGE 1" in d[0].get_text()          # text page copied
        assert d[1].get_images()[0][8] == "DCTDecode"  # scan re-saved as JPEG
        assert d[3].get_images()[0][8] != "DCTDecode"  # tiny bilevel scan kept: JPEG would be bigger


def test_grayscale_preset_makes_grey_pages(tmp_path):
    pdf = make_book(tmp_path / "Scan.pdf", 2, scanned={1})
    plan = plan_for(pdf, [Section(1, 2, SectionKind.CHAPTER, "A", "1")])
    r = export_book(plan, pdf, tmp_path / "o", ExportOptions(preset=Preset.GRAYSCALE))
    assert r.ok
    with pymupdf.open(r.files[0].path) as d:
        assert d.extract_image(d[0].get_images()[0][0])["colorspace"] == 1  # one channel: grey

# ----------------------------------------------------------------- size cap


def test_size_cap_splits_into_parts_at_page_boundaries(tmp_path):
    pdf = make_book(tmp_path / "Big.pdf", 12, noise=set(range(1, 13)))  # ~360 KB per page
    plan = plan_for(pdf, [Section(1, 12, SectionKind.CHAPTER, "Heavy", "1")])
    r = export_book(plan, pdf, tmp_path / "o", ExportOptions(preset=Preset.LOSSLESS, max_mb=1))
    assert r.ok, r.message
    assert len(r.files) > 2
    got = []
    for n, f in enumerate(r.files, start=1):
        assert f.path.name == f"Big - Ch-01 - Heavy - Part {n}.pdf" and f.part == n
        assert f.size_bytes <= 1024 * 1024
        got += page_numbers(f.path)
    assert got == list(range(1, 13))


def test_no_cap_means_one_file(tmp_path):
    pdf = make_book(tmp_path / "Big.pdf", 6, noise=set(range(1, 7)))
    plan = plan_for(pdf, [Section(1, 6, SectionKind.CHAPTER, "Heavy", "1")])
    r = export_book(plan, pdf, tmp_path / "o", LOSSLESS)
    assert len(r.files) == 1 and r.files[0].part is None

# ----------------------------------------------------------------- safety


def test_name_collision_gets_2_and_keeps_old_file(tmp_path, book):
    plan = textbook_plan(book)
    r1 = export_book(plan, book, tmp_path / "o", LOSSLESS)
    first = r1.files[0].path
    before = sha256_file(first)
    os.utime(first, (1, 1))
    r2 = export_book(plan, book, tmp_path / "o", LOSSLESS)
    assert r2.ok
    assert r2.files[0].path.name == "Physics Book - Ch-01 - Motion (2).pdf"
    assert sha256_file(first) == before and first.stat().st_mtime == 1
    assert (tmp_path / "o" / "Physics Book" / "split_manifest (2).json").exists()
    r3 = export_book(plan, book, tmp_path / "o", ExportOptions(preset=Preset.LOSSLESS, overwrite=True))
    assert r3.files[0].path == first and first.stat().st_mtime != 1
    assert not (tmp_path / "o" / "Physics Book" / "Physics Book - Ch-01 - Motion (3).pdf").exists()


def test_source_is_never_overwritten_even_with_overwrite(tmp_path):
    pdf = make_book(tmp_path / "Book.pdf", 4)
    before = sha256_file(pdf)
    plan = plan_for(pdf, [Section(1, 4, SectionKind.CHAPTER, "x", "1")])
    plan.sections[0].title = ""
    # "{book} {title}" with no title renders to "Book": the source's own name
    opts = ExportOptions(preset=Preset.LOSSLESS, chapter_pattern="{book} {title}",
                         book_subfolder=False, overwrite=True)
    r = export_book(plan, pdf, tmp_path, opts)
    assert r.ok
    assert sha256_file(pdf) == before
    assert r.files[0].path.name == "Book (2).pdf"


def test_cancel_half_way_keeps_finished_files_only(tmp_path, book):
    polls = {"n": 0}

    def cancel():
        polls["n"] += 1
        return polls["n"] > 12  # chapter 1 has 8 pages; stop inside chapter 2

    # compression off: its page checks also poll cancel (2.4), which would move the count
    r = export_book(textbook_plan(book), book, tmp_path / "o",
                    ExportOptions(preset=Preset.LOSSLESS, compression="off"), cancel=cancel)
    assert r.status == ExportStatus.CANCELLED and r.cancelled and not r.ok
    bd = tmp_path / "o" / "Physics Book"
    assert all_files(bd) == ["Physics Book - Ch-01 - Motion.pdf", MANIFEST_NAME]
    assert temps(tmp_path) == []
    m = json.loads((bd / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert m["status"] == "cancelled" and [f["name"] for f in m["files"]] == ["Physics Book - Ch-01 - Motion.pdf"]


def test_cancel_between_parts_removes_saved_temp_parts(tmp_path):
    """Part 1 is already saved under a temp name when the cancel arrives."""
    pdf = make_book(tmp_path / "Big.pdf", 12, noise=set(range(1, 13)))
    plan = plan_for(pdf, [Section(1, 12, SectionKind.CHAPTER, "Heavy", "1")])
    polls = {"n": 0}

    def cancel():
        polls["n"] += 1
        return polls["n"] > 13  # 12 page polls, then part 1 is saved, then stop

    r = export_book(plan, pdf, tmp_path / "o", ExportOptions(preset=Preset.LOSSLESS, max_mb=1), cancel=cancel)
    assert r.cancelled and r.files == [] and r.manifest_path is None
    assert all_files(tmp_path / "o") == []
    assert temps(tmp_path) == []


def test_write_failure_leaves_no_partial_file(tmp_path, book, monkeypatch):
    real = exporter_mod._save_pdf
    calls = {"n": 0}

    def failing(doc, f):
        calls["n"] += 1
        if calls["n"] == 2:
            data = doc.tobytes()
            f.write(data[: len(data) // 2])  # half a file, then the disk fills
            raise OSError(errno.ENOSPC, "No space left on device")
        real(doc, f)

    monkeypatch.setattr(exporter_mod, "_save_pdf", failing)
    r = export_book(textbook_plan(book), book, tmp_path / "o", LOSSLESS)
    assert r.status == ExportStatus.FAILED
    assert "Physics Book - Ch-02 - Force - Laws.pdf" in r.message and "disk is full" in r.message
    # the record says what is there, so "Only the missing files" can go on from it (audit 2.16, finding 8)
    assert all_files(tmp_path / "o") == ["Physics Book/Physics Book - Ch-01 - Motion.pdf",
                                         "Physics Book/split_manifest.json"]
    assert temps(tmp_path) == []


def test_fingerprint_mismatch_refused(tmp_path, book):
    plan = textbook_plan(book)
    plan.fingerprint = "1:0000"
    r = export_book(plan, book, tmp_path / "o", ExportOptions())
    assert r.status == ExportStatus.FAILED and "not the file this plan was made for" in r.message
    assert not (tmp_path / "o").exists()


def test_overlapping_plan_refused(tmp_path, book):
    plan = textbook_plan(book)
    plan.sections[2].start_page = 9  # overlaps chapter 1
    r = export_book(plan, book, tmp_path / "o", ExportOptions())
    assert r.status == ExportStatus.FAILED and "inside the section before" in r.message
    assert not (tmp_path / "o").exists()


def test_plan_with_pages_in_no_section_refused(tmp_path, book):
    """Review HIGH, 6 Dec 2026: a gap used to export DONE with those pages in no file."""
    plan = textbook_plan(book)
    plan.sections[1].end_page, plan.sections[1].end_y = 9, 0.4     # rest of 9 and all of 10 in nothing
    r = export_book(plan, book, tmp_path / "o", ExportOptions())
    assert r.status == ExportStatus.FAILED and "part of pages 9-10 is in no section" in r.message
    assert not (tmp_path / "o").exists()


def test_nothing_included_refused(tmp_path, book):
    plan = textbook_plan(book)
    for s in plan.sections:
        s.included = False
    r = export_book(plan, book, tmp_path / "o", ExportOptions())
    assert r.status == ExportStatus.FAILED and "Nothing to export" in r.message


def test_fingerprint_matches_bench_recipe(tmp_path):
    p = tmp_path / "f.bin"
    p.write_bytes(b"a" * (5 * 1024 * 1024))
    expected = f"{5 * 1024 * 1024}:{hashlib.sha256(b'a' * 4 * 1024 * 1024).hexdigest()[:16]}"
    assert fingerprint(p) == expected

# ----------------------------------------------------------------- names


@pytest.mark.parametrize("raw, safe", [
    ('What? <Why>: "a/b" | c*', "What - Why - a - b - c"),
    ("CON", "_CON"), ("nul.txt", "_nul.txt"), ("com1", "_com1"), ("LPT9 ", "_LPT9"),
    ("Console", "Console"), ("Trailing dots...", "Trailing dots"), ("  ", "Untitled"),
    ("Tab\there", "Tab here"),
])
def test_safe_names(raw, safe):
    assert naming.safe_name(raw) == safe


def test_number_parsing():
    assert [naming.parse_number(x) for x in ("3", "Paper 4", "II", "Unit XIV", "", "Intro")] == \
        [3, 4, 2, 14, None, None]


def test_illegal_title_and_reserved_name_end_to_end(tmp_path, book):
    plan = rest_left_out(plan_for(book, [Section(1, 5, SectionKind.CHAPTER, 'Work: "Energy" / Power?', "1"),
                                         Section(6, 10, SectionKind.CHAPTER, "CON", "2")]))
    r = export_book(plan, book, tmp_path / "o",
                    ExportOptions(preset=Preset.LOSSLESS, chapter_pattern="{title}"))
    assert r.ok, r.message
    assert [f.path.name for f in r.files] == ["Work - Energy - Power.pdf", "_CON.pdf"]


def test_long_names_fit_under_240_and_too_deep_folder_refused(tmp_path, book):
    deep = tmp_path / ("d" * 30) / ("e" * 30)
    plan = rest_left_out(plan_for(book, [Section(1, 5, SectionKind.CHAPTER, "T" * 200, "1")]))
    r = export_book(plan, book, deep, ExportOptions(preset=Preset.LOSSLESS, max_mb=0))
    assert r.ok
    assert len(str(r.files[0].path)) < 240 and r.files[0].path.name.startswith("Physics Book - Ch-01 - TTT")
    too_deep = tmp_path / ("x" * 100) / ("y" * 100)
    r2 = export_book(plan, book, too_deep, LOSSLESS)
    assert r2.status == ExportStatus.FAILED and "too long" in r2.message
    assert not too_deep.exists()

# ----------------------------------------------------------------- manifest


def test_manifest_contents_and_hashes(tmp_path, book):
    plan = textbook_plan(book)
    plan.fixes = [PageFix(4, FixKind.DROP_BLANK)]
    r = export_book(plan, book, tmp_path / "o", ExportOptions(preset=Preset.BALANCED))
    assert r.ok and r.manifest_path == tmp_path / "o" / "Physics Book" / MANIFEST_NAME
    m = json.loads(r.manifest_path.read_text(encoding="utf-8"))
    assert m["version"] == appinfo.VERSION and m["status"] == "done"
    assert m["source"] == {"name": "Physics Book.pdf", "fingerprint": fingerprint(book), "pages": 30}
    assert m["options"]["preset"] == "balanced" and m["options"]["max_mb"] == 0
    assert len(m["files"]) == 3
    for entry in m["files"]:
        p = r.manifest_path.parent / entry["name"]
        assert entry["sha256"] == sha256_file(p)
        assert entry["size_bytes"] == p.stat().st_size
        with pymupdf.open(p) as d:
            assert entry["page_count"] == len(d)
    first = m["files"][0]
    assert first["source_pages"] == [[3, 3], [5, 10]] and first["dropped_pages"] == [4]
    assert first["kind"] == "chapter" and first["title"] == "Motion"
    assert temps(tmp_path) == []
