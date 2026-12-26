"""The audit of 2.16.1 (docs/AUDIT-2.16.md), Round 1, in the export: findings 5 to 8. Files are held
as another program (a virus scan, OneDrive, a PDF reader) holds them. Made-up books only."""
from __future__ import annotations

import errno
import json
import os
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import pytest  # noqa: E402

from splitplus.export import MANIFEST_NAME, ExportOptions, ExportStatus, Preset, export_book, safewrite  # noqa: E402
from splitplus.export import exporter as ex  # noqa: E402
from splitplus.library import held, splitfile  # noqa: E402
from splitplus.models import Section, SectionKind  # noqa: E402
from tests.test_export import all_files, book, make_book, plan_for, temps, textbook_plan  # noqa: E402,F401
from tests.test_review_four import _hold  # noqa: E402
from tests.test_ui_wiring import (_export, _sure_book, make_backend, own_appdata, qapp,  # noqa: E402,F401
                                  wait_until)

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows file locks")
PLAIN = ExportOptions(preset=Preset.LOSSLESS)
REPLACE = ExportOptions(preset=Preset.LOSSLESS, overwrite=True)
FORCE = "Physics Book/Physics Book - Ch-02 - Force - Laws.pdf"


def record(out):
    return json.loads((out / "Physics Book" / MANIFEST_NAME).read_text("utf-8"))


def later(seconds, let_go):
    t = threading.Timer(seconds, let_go)
    t.start()
    return t


# ------------------------------------------------- 5. a held record is not "no record"
def test_replace_never_writes_over_another_book_whose_record_is_held(tmp_path, book):  # noqa: F811
    out = tmp_path / "o"
    (tmp_path / "x").mkdir()
    other = make_book(tmp_path / "x" / "Physics Book.pdf", 30, noise=[3])
    assert export_book(textbook_plan(other), other, out, PLAIN).status == ExportStatus.DONE
    was = {p: (out / p).read_bytes() for p in all_files(out)}
    let_go = _hold(out / "Physics Book" / MANIFEST_NAME)
    try:
        r = export_book(textbook_plan(book), book, out, REPLACE)
    finally:
        let_go()
    assert r.status == ExportStatus.FAILED and "another program" in r.message and "Nothing was written" in r.message
    assert {p: (out / p).read_bytes() for p in all_files(out)} == was


def test_a_record_held_for_a_moment_is_read(tmp_path, book):  # noqa: F811
    out = tmp_path / "o"
    export_book(textbook_plan(book), book, out, PLAIN)
    plan = textbook_plan(book)
    plan.sections[1].title = "Movement"
    let_go = _hold(out / "Physics Book" / MANIFEST_NAME)
    later(0.4, let_go)
    r = export_book(plan, book, out, REPLACE)
    assert r.status == ExportStatus.DONE and [p.name for p in r.removed] == ["Physics Book - Ch-01 - Motion.pdf"]


def test_a_damaged_record_is_still_no_record(tmp_path, book):  # noqa: F811
    out = tmp_path / "o"
    export_book(textbook_plan(book), book, out, PLAIN)
    (out / "Physics Book" / MANIFEST_NAME).write_bytes(b"{ \xff\xfe not json")
    assert ex._old_record(out / "Physics Book") == [] and not ex.other_book_in(out / "Physics Book", "1:1")
    assert export_book(textbook_plan(book), book, out, REPLACE).status == ExportStatus.DONE


def test_keep_both_goes_on_beside_a_held_record(tmp_path, book):  # noqa: F811
    out = tmp_path / "o"
    export_book(textbook_plan(book), book, out, PLAIN)
    let_go = _hold(out / "Physics Book" / MANIFEST_NAME)
    try:
        r = export_book(textbook_plan(book), book, out, PLAIN)
    finally:
        let_go()
    assert r.status == ExportStatus.DONE


def test_a_chapter_file_is_known_when_its_record_is_held_for_a_moment(tmp_path, book):  # noqa: F811
    out = tmp_path / "o"
    r = export_book(textbook_plan(book), book, out, PLAIN)
    let_go = _hold(r.manifest_path)
    later(0.4, let_go)
    assert splitfile.exported_info(out / FORCE) is not None


def test_the_screen_says_so_and_asks_nothing(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    e = _sure_book(b, tmp_path / "a.pdf")
    _export(b)
    folder = tmp_path / "a"
    asked, said, done = [], [], []
    b.askExisting.connect(lambda *a: asked.append(a))
    b.message.connect(said.append)
    b.exportFinished.connect(lambda *a: done.append(a))
    was = {p: (folder / p).read_bytes() for p in all_files(folder)}
    let_go = _hold(folder / MANIFEST_NAME)
    try:
        for rule in ("ask", "replace"):
            said.clear()
            b.settings.if_split = rule
            b.requestExport()
            assert said and "another program" in said[-1] and not asked and not b.exporting, (rule, said, asked)
        assert "another program" in b._left_out_of_run(e)[1]           # Export all ready books says it too
    finally:
        let_go()
    assert {p: (folder / p).read_bytes() for p in all_files(folder)} == was and not done
    b.settings.if_split = "ask"
    b.requestExport()
    assert asked                                             # free again: the usual question


# ------------------------------------------------- 6. one short lock
def test_a_short_lock_on_the_new_file_does_not_stop_the_export(tmp_path, book, monkeypatch):  # noqa: F811
    real, n = ex._save_pdf, []

    def scanned(doc, f):                       # a virus scan looks at the second new file for a moment
        real(doc, f)
        n.append(1)
    monkeypatch.setattr(ex, "_save_pdf", scanned)
    rename, tries = os.rename, []

    def busy(a, b):
        if str(b).endswith("Force - Laws.pdf") and len(tries) < 3:
            tries.append(b)
            raise PermissionError(errno.EACCES, "The process cannot access the file", str(a), 32, str(b))
        rename(a, b)
    monkeypatch.setattr(safewrite.os, "rename", busy)
    r = export_book(textbook_plan(book), book, tmp_path / "o", PLAIN)
    assert r.status == ExportStatus.DONE and len(tries) == 3 and FORCE in all_files(tmp_path / "o")


def test_a_short_lock_on_a_file_being_replaced(tmp_path):
    final, tmp = tmp_path / "a.pdf", tmp_path / "t.tmp"
    final.write_bytes(b"old")
    tmp.write_bytes(b"new")
    later(0.5, _hold(final))
    assert safewrite.finalize(tmp, final, overwrite=True) == final and final.read_bytes() == b"new"


def test_a_lasting_lock_still_stops_it_and_a_taken_name_waits_for_nothing(tmp_path):
    final, tmp = tmp_path / "a.pdf", tmp_path / "t.tmp"
    final.write_bytes(b"old")
    tmp.write_bytes(b"new")
    t0 = time.perf_counter()
    assert safewrite.finalize(tmp, final).name == "a (2).pdf" and time.perf_counter() - t0 < 1.0
    tmp.write_bytes(b"new")
    let_go = _hold(final)
    try:
        t0 = time.perf_counter()
        with pytest.raises(PermissionError):
            safewrite.finalize(tmp, final, overwrite=True)
        assert 1.5 < time.perf_counter() - t0 < 6.0
    finally:
        let_go()
    assert final.read_bytes() == b"old"


# ------------------------------------------------- 7. an old file open in a PDF reader
def test_an_old_file_that_is_open_is_told_and_goes_next_time(tmp_path, book):  # noqa: F811
    out = tmp_path / "o"
    export_book(textbook_plan(book), book, out, PLAIN)
    old = "Physics Book - Ch-01 - Motion.pdf"
    plan = textbook_plan(book)
    plan.sections[1].title = "Movement"
    let_go = _hold(out / "Physics Book" / old, share=1)          # reading only: a PDF reader
    try:
        r = export_book(plan, book, out, REPLACE)
    finally:
        let_go()
    assert r.status == ExportStatus.DONE and r.removed == [] and (out / "Physics Book" / old).is_file()
    assert any(old in w and "next Replace" in w for w in r.warnings), r.warnings
    # the folder's list of chapters does not hold it (By chapter, the index), but it is not forgotten
    assert old not in [f["name"] for f in record(out)["files"]]
    with_index = [p for p in all_files(out) if p.endswith(".csv")]
    assert with_index == [] or old not in (out / with_index[0]).read_text("utf-8-sig")
    away, why = ex.missing_jobs(*jobs_of(plan, out, book))
    assert away == []
    # an export of one chapter in between does not forget it either
    r = export_book(plan, book, out, REPLACE)
    assert [p.name for p in r.removed] == [old] and not (out / "Physics Book" / old).exists()
    assert r.warnings == [] and "Motion" not in json.dumps(record(out)["files"])
    r = export_book(plan, book, out, REPLACE)
    assert r.removed == [] and "left_behind" not in record(out)


def jobs_of(plan, out, pdf):
    book_dir = out / "Physics Book"
    jobs = ex._plan_jobs(plan, REPLACE, "Physics Book", book_dir)
    ex._set_recipes(plan, jobs)
    return jobs, book_dir, plan, REPLACE


def test_one_he_wrote_in_meanwhile_is_not_taken_away(tmp_path, book):  # noqa: F811
    out = tmp_path / "o"
    export_book(textbook_plan(book), book, out, PLAIN)
    at = out / "Physics Book" / "Physics Book - Ch-01 - Motion.pdf"
    plan = textbook_plan(book)
    plan.sections[1].title = "Movement"
    let_go = _hold(at, share=1)
    try:
        export_book(plan, book, out, REPLACE)
    finally:
        let_go()
    at.write_bytes(at.read_bytes() + b"\n% his note")
    r = export_book(plan, book, out, REPLACE)
    assert r.removed == [] and at.is_file()


# ------------------------------------------------- 8. a first export that stops part-way
def test_a_first_export_that_fails_can_be_finished(tmp_path, book, monkeypatch):  # noqa: F811
    real, n = ex._save_pdf, []

    def full(doc, f):
        n.append(1)
        if len(n) == 2:
            raise OSError(errno.ENOSPC, "No space left on device")
        real(doc, f)
    monkeypatch.setattr(ex, "_save_pdf", full)
    out = tmp_path / "o"
    r = export_book(textbook_plan(book), book, out, PLAIN)
    assert r.status == ExportStatus.FAILED and temps(tmp_path) == []
    rec = record(out)
    assert rec["status"] == "failed" and [f["title"] for f in rec["files"]] == ["Motion"]
    first = (out / "Physics Book" / "Physics Book - Ch-01 - Motion.pdf").read_bytes()
    monkeypatch.setattr(ex, "_save_pdf", real)
    missing = ExportOptions(preset=Preset.LOSSLESS, overwrite=True, only_missing=True)
    r = export_book(textbook_plan(book), book, out, missing)
    assert r.status == ExportStatus.DONE, r.message
    assert [f.title for f in r.files] == ["Force: Laws", "Work"]
    assert (out / "Physics Book" / "Physics Book - Ch-01 - Motion.pdf").read_bytes() == first
    assert [f["title"] for f in record(out)["files"]] == ["Motion", "Force: Laws", "Work"]


def test_a_first_export_that_wrote_nothing_leaves_no_record(tmp_path, book, monkeypatch):  # noqa: F811
    def full(doc, f):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(ex, "_save_pdf", full)
    r = export_book(textbook_plan(book), book, tmp_path / "o", PLAIN)
    assert r.status == ExportStatus.FAILED and all_files(tmp_path / "o") == []
