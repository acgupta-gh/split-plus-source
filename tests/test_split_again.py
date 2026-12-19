"""Splitting a book again (19 Dec 2026, his picks): a book whose split files he deleted opens by
itself with his earlier choices; only the files that are missing can be made again; Replace leaves
the files of chapters he left unticked; and all of it is asked in one question.
Off-screen; nothing on his screen."""
import hashlib
import json
import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import QMetaObject, QObject
from PySide6.QtTest import QTest

from splitplus.export.exporter import MANIFEST_NAME
from splitplus.library import Library
from splitplus.library.duplicates import split_files
from splitplus.ui.models import BookState
from tests.test_ui_wiring import (_export, _sure_book, make_backend, make_book, own_appdata,  # noqa: F401
                                  qapp, ready, wait_until)


def _state(folder):
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob("*.pdf") if "Index" not in p.name}


def _listed(folder):
    return [f["name"] for f in json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))["files"]]


def _asks(b):
    asked = []
    b.askExisting.connect(lambda text, missing: asked.append((text, missing)))
    return asked


def _answer(b, how):
    done = []
    b.exportFinished.connect(lambda text, ok: done.append((text, ok)))
    getattr(b, how)()
    assert wait_until(lambda: done, timeout=60)
    assert done[-1][1], done
    return done[-1][0]


@pytest.fixture
def split(make_backend, tmp_path):  # noqa: F811
    b = make_backend()
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "Book.pdf")
    _export(b)
    return b, e, tmp_path / "Book"


# ------------------------------------------------------------------ Replace

def test_replace_leaves_the_files_of_chapters_he_left_unticked(split):
    b, e, folder = split
    before = _state(folder)
    assert len(before) >= 3
    for s in e.plan.sections:
        s.included = s is e.plan.sections[1]                    # only the second chapter again
    b._refresh_plan()
    asked = _asks(b)
    b.requestExport()
    assert "removed" not in asked[0][0] and "1 file is overwritten" in asked[0][0]
    _answer(b, "exportReplace")
    after = _state(folder)
    assert set(after) == set(before)                            # 2.13: the others were deleted
    assert sorted(_listed(folder)) == sorted(before)            # and the folder's record still lists them all
    assert _listed(folder) == sorted(_listed(folder))           # in the book's order
    index = next(p for p in folder.glob("*Index*.csv")).read_text(encoding="utf-8-sig")
    assert all(name in index for name in before)


def test_replace_still_takes_away_a_joined_chapters_old_file(split):
    b, e, folder = split
    before = _state(folder)
    b.selectSection(0)
    b.mergeWithNext()                                           # both old chapters are in one ticked chapter now
    _answer(b, "exportReplace")
    after = _state(folder)
    assert len(after) == len(before) - 1 and sorted(_listed(folder)) == sorted(after)


# ------------------------------------------------------------------ only the missing files

def test_only_the_missing_files_are_made_again(split):
    b, e, folder = split
    before = _state(folder)
    lost = sorted(before)[1]
    (folder / lost).unlink()
    mine = folder / sorted(before)[0]
    mine.write_bytes(mine.read_bytes() + b"\n% his note\n")     # he wrote on another one
    kept = _state(folder)
    asked = _asks(b)
    b.requestExport()
    assert asked[0][1] == 1 and "1 file of this export is not there" in asked[0][0] and lost in asked[0][0]
    stamps = {p: (folder / p).stat().st_mtime_ns for p in kept}
    text = _answer(b, "exportMissing")
    assert text.startswith("1 file written")
    after = _state(folder)
    assert set(after) == set(before) and all(after[p] == kept[p] for p in kept)
    assert {p: (folder / p).stat().st_mtime_ns for p in kept} == stamps       # not even written again
    assert lost in _listed(folder) and not (folder.parent / "Book (2)").exists()
    b.requestExport()
    assert asked[1][1] == 0                                      # nothing is missing now: not offered


def test_a_missing_part_file_is_made_again_alone(make_backend, tmp_path):  # noqa: F811
    from tests.test_audit29 import _drawn_part, _export_as, _pdfs
    b = make_backend()
    b.setOpenAfterExport(False)
    _drawn_part(_sure_book(b, tmp_path / "Book.pdf"))
    b._refresh_plan()
    _export_as(b, True)
    folder = tmp_path / "Book"
    parts = [p for p in _pdfs(folder) if "/" in p]
    (folder / parts[1]).unlink()
    asked = _asks(b)
    b.requestExport()
    assert asked[0][1] == 1
    assert _answer(b, "exportMissing").startswith("1 file written")
    assert [p for p in _pdfs(folder) if "/" in p] == parts


# ------------------------------------------------------------------ a book split before

def test_what_is_left_of_a_split(split, tmp_path):
    b, e, folder = split
    n = len(_listed(folder))
    assert split_files(folder) == (n, n)
    (folder / _listed(folder)[0]).unlink()
    assert split_files(folder) == (n - 1, n)
    (folder / MANIFEST_NAME).unlink()
    assert split_files(folder) is None                           # files, but no record: cannot tell
    shutil.rmtree(folder)
    assert split_files(folder) == (0, 0)
    assert split_files("Q:\\not a drive\\Book") is None          # a drive that is away is not "deleted"


def _again(make_backend, tmp_path, change):  # noqa: F811
    """Split a book, change its folder, add it in a fresh Split+ with the same history."""
    lib = Library.open(tmp_path / "library.json")
    b = make_backend(library=lib)
    b.setOpenAfterExport(False)
    e = _sure_book(b, tmp_path / "Book.pdf")
    b.selectSection(1)
    b.renameSection("His own name", e.plan.sections[1].number)
    _export(b)
    change(tmp_path / "Book")
    b.shutdown()
    b2 = make_backend(library=lib)
    said = []
    b2.message.connect(said.append)
    (e2,) = b2.add_paths([tmp_path / "Book.pdf"])
    assert wait_until(lambda: ready(b2, e2) or e2.state == BookState.HELD)
    return b2, e2, said


def test_all_files_deleted_the_book_opens_with_his_choices(make_backend, tmp_path):  # noqa: F811
    b, e, said = _again(make_backend, tmp_path, shutil.rmtree)
    assert e.state != BookState.HELD and e.has_plan              # 2.13: held, "already split on ..."
    assert any("not there any more" in t and "earlier choices" in t for t in said)
    assert e.plan.sections[1].title == "His own name"


def test_some_files_deleted_it_says_how_many(make_backend, tmp_path):  # noqa: F811
    b, e, said = _again(make_backend, tmp_path, lambda d: (d / _listed(d)[0]).unlink())
    assert e.state == BookState.HELD and "1 of its" in e.duplicate.message


def test_nothing_deleted_it_is_held_as_before(make_backend, tmp_path):  # noqa: F811
    b, e, said = _again(make_backend, tmp_path, lambda d: None)
    assert e.state == BookState.HELD and "not there any more" not in e.duplicate.message


def test_a_split_still_there_wins_over_a_later_deleted_one(tmp_path):
    from splitplus.library.duplicates import check_book
    lib = Library.open(tmp_path / "library.json")
    book = make_book(tmp_path / "Book.pdf")
    here = tmp_path / "here"
    here.mkdir()
    (here / "Ch-01.pdf").write_bytes(b"%PDF")
    lib.record_split(book, here, 3).date = "2026-12-01T10:00:00"
    lib.record_split(book, tmp_path / "deleted", 3).date = "2026-12-05T10:00:00"
    info = check_book(book, [], library=lib)
    assert not info.gone and info.output_folder == str(here)


# ------------------------------------------------------------------ the one question, in the window

def test_the_one_question_fits_and_its_buttons_work(qapp, make_backend, tmp_path):  # noqa: F811
    from splitplus.ui.app import create_engine
    b = make_backend()
    b.setOpenAfterExport(False)
    engine, _ = create_engine(qapp, backend=b)
    win = engine.rootObjects()[0]
    try:
        win.setProperty("width", 1266)
        win.setProperty("height", 689)
        _sure_book(b, tmp_path / "Book.pdf")
        _export(b)
        folder = tmp_path / "Book"
        dlg = win.findChild(QObject, "existingDialog")
        b.requestExport()
        QTest.qWait(250)
        assert dlg.property("visible") and dlg.property("secondText") == ""    # nothing missing: not offered
        QMetaObject.invokeMethod(dlg, "reject")
        QTest.qWait(250)
        assert not b.exporting
        lost = folder / _listed(folder)[0]
        lost.unlink()
        b.requestExport()
        QTest.qWait(250)
        assert dlg.property("secondText") == "Only the missing file"
        assert dlg.property("height") <= 689 and "overwritten" in dlg.property("text")
        done = []
        b.exportFinished.connect(lambda text, ok: done.append(ok))
        dlg.second.emit()
        assert wait_until(lambda: done, timeout=60) and lost.is_file()
        dlg.close() if hasattr(dlg, "close") else None
    finally:
        engine.deleteLater()


def test_the_record_is_unchanged_when_nothing_was_kept(split):
    b, e, folder = split
    data = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert "only_missing" not in data["options"] and Path(folder).is_dir()
