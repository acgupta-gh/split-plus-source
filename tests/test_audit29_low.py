"""Five LOW findings of the 2.9 audit (docs/AUDIT-2.9.md), each with a test that failed on
the old code: F4 a second join of a set whose joined book is open, F5 a damaged settings
file, F6 By chapter's growing "(2)", "(3)" files, F8 an update refused as busy throwing
the download away, L2 a missing FIRST page of a chapter numbered 4.1, 4.2...
Made-up PDFs only, all in tmp_path; nothing appears on screen."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import json  # noqa: E402
import time  # noqa: E402

import pymupdf  # noqa: E402
import pytest  # noqa: E402

from splitplus import update  # noqa: E402
from splitplus.library import joinparts  # noqa: E402
from splitplus.quality import inspect_book  # noqa: E402
from splitplus.quality import numbers as N  # noqa: E402
from splitplus.ui.settings import Settings  # noqa: E402
from tests.test_chapters import make_pdf  # noqa: E402
from tests.test_chapters_ui import ABC, by_name, idle, matched, setup  # noqa: E402,F401
from tests.test_join_only import _count, _library, _open, _sha  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp, wait_until  # noqa: E402,F401
from tests.test_update import PAYLOAD, Spy, _check, feed  # noqa: E402,F401


# ---------------------------------------------------------------- F4

def test_f4_join_again_while_the_joined_book_is_open_reuses_it(make_backend, tmp_path):
    """The joined book is in the list and its pages are open (Windows then refuses to
    replace the working copy): Join only on the same files must still save it."""
    top, a, b, e = _library(tmp_path)
    bk = make_backend()
    paths = [str(p) for p in a]
    out = joinparts.cache_path_for(paths, [], base=bk.joined_dir())
    joinparts.join_parts(paths, out)                     # "Join and find chapters" made it
    sha = _sha(out)
    bk.joined_in_use = lambda: [str(out)]                # ...and the book is in the list
    held = pymupdf.open(str(out))                        # its pages are on screen
    try:
        vm = bk.joinVm
        said, done = [], []
        bk.message.connect(said.append)
        vm.finished.connect(done.append)
        _open(vm, a)
        dest = tmp_path / "saved"
        vm.setSaveFolder(str(dest))
        vm.joinOnly()
        assert wait_until(lambda: done, timeout=60)
        assert done == [True], said
        saved = dest / f"{vm.saveName}.pdf"
        assert saved.is_file() and _count(saved) == 5 and _sha(saved) == sha
        assert said[-1].startswith("Joined PDF saved"), said
    finally:
        held.close()
    assert out.is_file() and _sha(out) == sha, "the open working copy is kept as it was"


# ---------------------------------------------------------------- F5

def test_f5_damaged_settings_are_kept_aside_and_reported_once(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    good = Settings(output_dir="D:/Out", chapter_root="D:/Chapters", welcome_seen=True)
    good.save(path)
    damaged = path.read_bytes()[:40]                     # the PC switched off mid-save
    path.write_bytes(damaged)
    monkeypatch.setattr(time, "strftime", lambda fmt, *a: "20261216-101010")

    s = Settings.load(path)
    s.save(path)                                         # the first save after loading
    kept = tmp_path / "settings.json.corrupt-20261216-101010"
    assert kept.is_file() and kept.read_bytes() == damaged, "the damaged file is kept aside"
    assert s.welcome_seen, "he is not a new user: no welcome card"
    assert s.output_dir == "" and s.reset_reason and "Output tab" in s.reset_reason
    assert kept.name in s.reset_reason
    assert Settings.load(path).reset_reason == "", "said once: the new file is fine"

    path.write_text("[1, 2]", encoding="utf-8")         # damaged again, same second
    s2 = Settings.load(path)
    assert kept.read_bytes() == damaged, "an earlier kept copy is never written over"
    second = tmp_path / "settings.json.corrupt-20261216-101010-2"
    assert second.read_text(encoding="utf-8") == "[1, 2]" and s2.reset_reason


def test_f5_save_over_a_damaged_file_keeps_a_copy_first(tmp_path):
    path = tmp_path / "settings.json"
    s = Settings.load(path)                              # no file yet: nothing to say
    path.write_text('{"output_dir": "D:/Out", ', encoding="utf-8")   # damaged after loading
    s.save(path)
    assert [p.read_text(encoding="utf-8") for p in tmp_path.glob("settings.json.corrupt-*")] == \
        ['{"output_dir": "D:/Out", ']
    assert json.loads(path.read_text(encoding="utf-8"))["output_dir"] == ""
    assert s.reset_reason == "" and not s.welcome_seen


# ---------------------------------------------------------------- F6

def _saved_and_rooted(b, vm, tmp):
    matched(vm)
    vm.saveTicked()
    assert idle(vm)
    out = tmp / "chapters"
    out.mkdir()
    vm.setRoot(str(out))
    assert b.settings.chapter_root == str(out)
    return out / "12A" / "01 Accounting for Partnership Firms"


def _join_accounting(vm):
    vm.joinOne(next(r["index"] for r in vm._groups_model.rows if r["name"].startswith("Accounting")))
    assert idle(vm)


def test_f6_one_pdf_per_chapter_replaces_its_own_earlier_file(setup):
    b, vm, tmp = setup
    acc_dir = _saved_and_rooted(b, vm, tmp)
    _join_accounting(vm)
    joined = acc_dir / "01 Accounting for Partnership Firms - All books.pdf"
    assert joined.is_file()
    _join_accounting(vm)
    _join_accounting(vm)
    assert sorted(p.name for p in acc_dir.glob("*All books*")) == [joined.name], \
        "no (2), (3): the file Split+ made is replaced"
    with pymupdf.open(joined) as d:
        assert d.page_count == 4

    # a file he changed is never replaced: the new one gets " (2)"
    with pymupdf.open(joined) as d:
        d.set_metadata({"title": "my notes"})
        d.save(str(tmp / "edited.pdf"))
    os.replace(tmp / "edited.pdf", joined)
    his = _sha(joined)
    _join_accounting(vm)
    assert _sha(joined) == his
    assert (acc_dir / "01 Accounting for Partnership Firms - All books (2).pdf").is_file()


def test_f6_a_file_split_plus_did_not_make_is_never_replaced(setup):
    b, vm, tmp = setup
    acc_dir = _saved_and_rooted(b, vm, tmp)
    joined = acc_dir / "01 Accounting for Partnership Firms - All books.pdf"
    make_pdf(joined, 1, "his own file")
    his = _sha(joined)
    _join_accounting(vm)
    _join_accounting(vm)
    assert _sha(joined) == his
    assert {p.name for p in acc_dir.glob("*All books*")} == {
        joined.name, "01 Accounting for Partnership Firms - All books (2).pdf"}, \
        "the (2) Split+ made is replaced, not (3)"


def test_f6_copy_after_a_new_export_replaces_the_stale_copy(setup):
    b, vm, tmp = setup
    acc_dir = _saved_and_rooted(b, vm, tmp)
    vm.copyFolders()
    assert idle(vm) and "4 file(s) copied" in vm.done_list[-1][0], vm.done_list[-1][0]
    name = f"{ABC} - Ch 01 - Accounting for Partnership Firms.pdf"
    src = tmp / "books" / ABC / f"{ABC} - Ch-01 - Accounting for Partnership Firms.pdf"
    make_pdf(src, 3, "exported again")                   # the book was exported again
    vm.copyFolders()
    assert idle(vm)
    assert _sha(acc_dir / name) == _sha(src), "the clean name holds the new copy"
    assert not list(acc_dir.glob("* (2).pdf")), "no stale copy kept beside a (2)"

    # a file at that name he changed himself stays; the new copy goes to (2)
    make_pdf(acc_dir / name, 1, "his own version")
    his = _sha(acc_dir / name)
    make_pdf(src, 4, "exported a third time")
    vm.copyFolders()
    assert idle(vm)
    assert _sha(acc_dir / name) == his
    assert _sha(acc_dir / name.replace(".pdf", " (2).pdf")) == _sha(src)


# ---------------------------------------------------------------- F8

def test_f8_busy_keeps_the_download_and_the_next_update_reuses_it(feed, tmp_path):
    r = _check(feed)
    d = update.download(r, tmp_path)
    assert d.status is update.DownloadStatus.OK
    spy = Spy()
    res = update.install(d.path, r.manifest, is_busy=lambda: True, request_quit=spy.quit,
                         launcher=spy.launch, state_dir=tmp_path, current="2.0.0")
    assert res.status is update.InstallStatus.BUSY and spy.launched == []
    assert d.path.is_file() and d.path.read_bytes() == PAYLOAD, "the verified download is kept"

    del feed.routes["/SplitPlus_Setup_2.1.0.exe"]        # a second download would now fail
    again = update.download(r, tmp_path)
    assert again.status is update.DownloadStatus.OK, again.why
    assert again.path == d.path and again.path.read_bytes() == PAYLOAD


def test_f8_a_damaged_earlier_download_is_fetched_again(feed, tmp_path):
    r = _check(feed)
    (tmp_path / "SplitPlus_Setup_2.1.0.exe").write_bytes(b"MZ not the real one")
    d = update.download(r, tmp_path)
    assert d.status is update.DownloadStatus.OK and d.path.read_bytes() == PAYLOAD


# ---------------------------------------------------------------- L2

def _chapters(first_of_4: int, opener_unread: bool = False) -> dict:
    """Chapter 3 = PDF 1-20 printed 3.1-3.20; chapter 4 printed 4.<first_of_4>-4.20."""
    reads = {p: [["c3", p, "TL" if p % 2 == 0 else "TR"]] for p in range(1, 21)}
    p = 21
    if opener_unread:
        p += 1                                           # 4.1: an opener with no number on it
    for v in range(first_of_4, 21):
        reads[p] = [["c4", v, "TL" if p % 2 == 0 else "TR"]]
        p += 1
    return reads


def test_l2_missing_first_page_of_a_chapter_is_found():
    f = N.findings(N.fit(_chapters(2)), lambda p, q: False)
    assert [(x.what, x.printed, x.page) for x in f] == [("missing", "4.1", 21)], [x.text for x in f]
    assert "4.1 is missing" in f[0].text

    f = N.findings(N.fit(_chapters(3)), lambda p, q: False)
    assert [(x.what, x.printed) for x in f] == [("missing", "4.1-4.2")]


def test_l2_an_unnumbered_opener_is_not_a_missing_page():
    assert N.findings(N.fit(_chapters(2, opener_unread=True)), lambda p, q: False) == []
    assert N.findings(N.fit(_chapters(1)), lambda p, q: False) == []


def test_l2_made_up_book_puts_the_missing_first_page_on_the_rescan_list(tmp_path):
    """A text-layer book numbered 3.1-3.12, then 4.2-4.12: 4.1 was never scanned."""
    A4 = pymupdf.paper_rect("a4")
    doc = pymupdf.open()
    labels = [f"3.{v}" for v in range(1, 13)] + [f"4.{v}" for v in range(2, 13)]
    for i, lab in enumerate(labels):
        pg = doc.new_page(width=A4.width, height=A4.height)
        pg.insert_textbox(pymupdf.Rect(60, 70, A4.width - 60, A4.height - 60),
                          f"Page {i} of a made-up book. " + " ".join(f"word{i}x{k}" for k in range(200)),
                          fontsize=11, fontname="tiro")
        pg.insert_text((A4.width / 2 - 8, A4.height - 30), lab, fontsize=10, fontname="tiro")
    path = tmp_path / "dotted.pdf"
    doc.save(str(path))
    doc.close()
    r = inspect_book(str(path), workers=2, ocr=False)
    assert r.label_of(13) == "4.2"
    assert [(x.page, x.printed) for x in r.rescan] == [(13, "4.1")], [(x.page, x.problem) for x in r.rescan]
