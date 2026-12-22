"""Replace: stopped half-way, and over a file he wrote in (review of 2.14.2, points 5 and 6;
22 Dec 2026). Made-up PDFs, off-screen."""
import json
import os
import stat

import pytest

from splitplus.export import MANIFEST_NAME, ExportStatus
from splitplus.export import safewrite
from tests.test_export_review import _ch, _go, _mark_up, _marks, _of, _plan, src  # noqa: F401
from tests.test_split_again import _asks, _answer, split  # noqa: F401
from tests.test_ui_wiring import make_backend, own_appdata, qapp, wait_until  # noqa: F401


def _two(src, cut):  # noqa: F811
    return _plan(src, _ch(1, cut, "Alpha", "1"), _ch(cut + 1, 20, "Beta", "2"))


def _record(folder):
    return json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- 5: stopped half-way

def _stopped_by_a_read_only_file(src, out):  # noqa: F811
    r = _go(_two(src, 10), src, out)
    beta = _of(r, "Beta")
    os.chmod(beta, stat.S_IREAD)                         # chapter 2 cannot be replaced
    try:
        bad = _go(_two(src, 12), src, out)               # he moved chapter 2 to page 13
    finally:
        os.chmod(beta, stat.S_IREAD | stat.S_IWRITE)
    assert bad.status == ExportStatus.FAILED and "Beta" in bad.message
    return r, beta


def test_after_a_stopped_replace_the_missing_files_alone_are_refused(src, tmp_path):  # noqa: F811
    """Chapter 1 is new (pages 1-12), chapter 2 old (11-20). He undoes the edit and deletes nothing,
    or deletes chapter 2: "Only the missing files" must not call that whole."""
    r, beta = _stopped_by_a_read_only_file(src, tmp_path / "o")
    rec = _record(r.out_dir)
    assert rec["status"] == "failed" and len(rec["files"]) == 2
    beta.unlink()
    again = _go(_two(src, 14), src, tmp_path / "o", only_missing=True)
    assert again.status == ExportStatus.FAILED
    again = _go(_two(src, 10), src, tmp_path / "o", only_missing=True)
    assert again.status == ExportStatus.FAILED and "before your latest changes" in again.message   # 2.14.2: Done
    assert _go(_two(src, 10), src, tmp_path / "o").ok    # Replace mends it
    assert _record(r.out_dir)["status"] == "done"


def test_with_the_plan_it_stopped_on_only_the_other_file_is_left_to_write(src, tmp_path):  # noqa: F811
    r, beta = _stopped_by_a_read_only_file(src, tmp_path / "o")
    beta.unlink()
    got = _go(_two(src, 12), src, tmp_path / "o", only_missing=True)
    assert got.ok and [f.title for f in got.files] == ["Beta"] and got.files[0].source_ranges == [[13, 20]]


@pytest.mark.parametrize("disk_full", [False, True])
def test_stopped_where_the_record_cannot_be_written_either(src, tmp_path, monkeypatch, disk_full):  # noqa: F811
    """The disk is full, or the power goes: the record from before must not vouch for the new files."""
    r = _go(_two(src, 10), src, tmp_path / "o")
    real, done = safewrite.finalize, []

    class Off(BaseException):
        """The power goes."""

    def finalize(tmp, final, *a, **k):
        if final.name != MANIFEST_NAME:
            done.append(final.name)
        if len(done) > 1:
            if disk_full:
                raise OSError(28, "No space left on device")
            raise Off()
        return real(tmp, final, *a, **k)
    monkeypatch.setattr(safewrite, "finalize", finalize)
    if disk_full:
        assert _go(_two(src, 12), src, tmp_path / "o").status == ExportStatus.FAILED
    else:
        with pytest.raises(Off):
            _go(_two(src, 12), src, tmp_path / "o")
    monkeypatch.setattr(safewrite, "finalize", real)
    _of(r, "Beta").unlink()
    again = _go(_two(src, 10), src, tmp_path / "o", only_missing=True)
    assert again.status == ExportStatus.FAILED and "before your latest changes" in again.message


def test_a_replace_stopped_before_its_first_file_leaves_the_record_as_it_was(src, tmp_path):  # noqa: F811
    r = _go(_two(src, 10), src, tmp_path / "o")
    before = (r.out_dir / MANIFEST_NAME).read_bytes()
    alpha = _of(r, "Alpha")
    os.chmod(alpha, stat.S_IREAD)
    try:
        assert _go(_two(src, 12), src, tmp_path / "o").status == ExportStatus.FAILED
    finally:
        os.chmod(alpha, stat.S_IREAD | stat.S_IWRITE)
    assert (r.out_dir / MANIFEST_NAME).read_bytes() == before
    _of(r, "Beta").unlink()
    assert _go(_two(src, 10), src, tmp_path / "o", only_missing=True).ok


# ---------------------------------------------------------------- 6: a file he wrote in

def _first(folder):
    return sorted(p for p in folder.glob("*.pdf") if "Index" not in p.name)[0]


def test_the_question_says_which_files_he_changed(split):  # noqa: F811
    b, e, folder = split
    asked = _asks(b)
    b.requestExport()
    assert "You changed" not in asked[-1][0]
    mine = _first(folder)
    _mark_up(mine)
    b.requestExport()
    text = asked[-1][0]
    assert "You changed 1 file there since the last export" in text
    assert text.index("You changed") < text.rindex(mine.name)
    _answer(b, "exportKeepBoth")
    assert _marks(mine) == 1
    b.requestExport()
    _answer(b, "exportReplace")                          # he said so, having read it
    assert _marks(mine) == 0


def test_a_change_that_kept_the_size_is_seen_too(split):  # noqa: F811
    b, e, folder = split
    mine, rec = _first(folder), folder / MANIFEST_NAME
    data = bytearray(mine.read_bytes())
    data[-2] ^= 1
    mine.write_bytes(bytes(data))
    os.utime(mine, (rec.stat().st_mtime + 60,) * 2)
    asked = _asks(b)
    b.requestExport()
    assert "You changed 1 file" in asked[-1][0]


def test_always_replace_still_asks_before_his_notes_go(split):  # noqa: F811
    """"Already split: Replace" (Output tab) writes over without a question, but not over his notes."""
    b, e, folder = split
    b.settings.if_split = "replace"
    asked = _asks(b)
    done = []
    b.exportFinished.connect(lambda text, ok: done.append(ok))
    b.requestExport()
    assert wait_until(lambda: done, 60) and done == [True] and not asked
    mine = _first(folder)
    _mark_up(mine)
    b.requestExport()
    assert len(asked) == 1 and "You changed 1 file" in asked[0][0] and _marks(mine) == 1
    told = []
    b.batchFinished.connect(told.append)
    b.exportAllReady()                                   # a run over all books asks nothing: it leaves this one
    b.message.connect(told.append)
    assert _marks(mine) == 1 and not b.exporting
