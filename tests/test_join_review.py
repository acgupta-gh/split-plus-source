"""Faults found by the fresh review of 2.2 (7 Dec 2026), each with a test that
failed on the old code: a join whose part vanished after the check said nothing
(the button looked dead); a failed seam check read as "no page is repeated"; a
suggestion found from the printed page numbers was re-sorted by file name, so
one click joined the book back to front."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from pathlib import Path  # noqa: E402

from splitplus.library import joinparts  # noqa: E402
from tests.test_join_ui import _parts  # noqa: E402
from tests.test_ui_wiring import make_backend, make_book, own_appdata, qapp, wait_until  # noqa: E402,F401


def test_a_part_gone_after_the_check_is_reported_not_silent(make_backend, tmp_path):
    folder, p1, p2 = _parts(tmp_path)
    b = make_backend()
    said = []
    b.message.connect(said.append)
    vm = b.joinVm
    done = []
    vm.finished.connect(done.append)
    vm.open_paths([str(p1), str(p2)])
    assert wait_until(lambda: not vm.busy)
    p2.rename(p2.with_name("moved.pdf"))            # renamed after the check
    vm.joinAndSplit()                               # must not raise out of the slot
    assert wait_until(lambda: done, timeout=30)
    assert done == [False] and said and "could not be joined" in said[-1]
    assert not vm.busy


def test_a_failed_seam_check_is_not_shown_as_clean(make_backend, tmp_path, monkeypatch):
    folder, p1, p2 = _parts(tmp_path)

    def broken(*a, **k):
        raise RuntimeError("render failed")
    monkeypatch.setattr(joinparts, "check_seams", broken)
    b = make_backend()
    vm = b.joinVm
    vm.open_paths([str(p1), str(p2)])
    assert wait_until(lambda: not vm.busy)
    text = vm.property("seamText")
    assert "could not be checked" in text and "no page is repeated" not in text
    assert vm.canJoin                                # a failed check never blocks the join


def test_suggested_order_from_page_numbers_is_kept(make_backend, tmp_path):
    folder = tmp_path / "books"
    folder.mkdir()
    later = Path(make_book(folder / "A later half.pdf", titles=["Ledger"]))
    earlier = Path(make_book(folder / "B first half.pdf", titles=["Theory Base"]))
    b = make_backend()
    b._join_suggest = [str(earlier), str(later)]     # found from printed page numbers: B then A
    b.acceptJoinSuggestion()
    assert [Path(p).name for p in b.joinVm._paths] == [earlier.name, later.name]
    b.joinVm.open_paths([str(earlier), str(later)])  # picked by hand: sorted as before
    assert [Path(p).name for p in b.joinVm._paths] == [later.name, earlier.name]


def test_a_queued_clean_up_never_takes_a_join_made_after_it(tmp_path):
    import time
    root = joinparts.cache_dir(tmp_path)
    old = root / "aaaa"
    old.mkdir(parents=True)
    (old / "book.pdf").write_bytes(b"%PDF old")
    past = time.time() - 600
    os.utime(old / "book.pdf", (past, past))
    os.utime(old, (past, past))
    queued = time.time()                       # he removed a joined book; clean-up waits in the queue
    time.sleep(1.1)
    new = root / "bbbb"                        # meanwhile he joins another book
    new.mkdir()
    (new / "book.pdf").write_bytes(b"%PDF new")
    assert joinparts.clear_cache(base=tmp_path, keep=[], older_than=queued) == 1
    assert not old.exists() and (new / "book.pdf").exists()
