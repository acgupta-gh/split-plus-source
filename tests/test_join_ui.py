"""'Join parts' wired to the real join, off-screen: a book scanned as ..._P1 and
..._P2 is suggested, joined into Split+'s working folder, analysed, exported
BESIDE THE PARTS under the name without _P1, recorded in the history under that
name, and its rescan list says which part file to rescan. 'Join only' and 'Save
joined book' write one PDF beside the parts and never overwrite. Every file is in
tmp_path; the part files are checked unchanged."""
import hashlib
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from pathlib import Path  # noqa: E402

from splitplus.library import joinparts  # noqa: E402
from splitplus.models import Certainty  # noqa: E402
from splitplus.ui.joinvm import pages_continue  # noqa: E402
from tests.test_ui_wiring import (_report, make_backend, make_book, own_appdata, qapp,  # noqa: E402,F401
                                  ready, wait_until)

BASE = "11A_WB_TB_ABC_2025-26"


def _sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _parts(tmp_path):
    folder = tmp_path / "COC" / "11A" / "BOOKS" / "TB"
    folder.mkdir(parents=True)
    p1 = make_book(folder / f"{BASE}_P1.pdf", titles=["Introduction to Accounting", "Theory Base"])
    p2 = make_book(folder / f"{BASE}_P2.pdf", titles=["Recording of Transactions", "Ledger"])
    return folder, Path(p1), Path(p2)


def _join(b, paths, split=True):
    vm = b.joinVm
    done = []
    vm.finished.connect(lambda ok: done.append(ok))
    vm.open_paths([str(p) for p in paths])
    assert wait_until(lambda: not vm.busy)
    (vm.joinAndSplit if split else vm.joinOnly)()
    assert wait_until(lambda: done, timeout=60)
    return done[0]


def test_parts_named_p1_p2_are_suggested_and_bare_numbers_are_not(make_backend, tmp_path):
    folder, p1, p2 = _parts(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    a = make_book(other / "11A_WB_QB_PQR_2.pdf")      # _2 / _4 are different books in his library
    c = make_book(other / "11A_WB_QB_PQR_4.pdf")
    b = make_backend()
    b.add_paths([a, c])
    assert b.joinSuggestion == ""
    b.add_paths([p2, p1])
    assert "look like parts of one book" in b.joinSuggestion
    assert p1.name in b.joinSuggestion and p2.name in b.joinSuggestion
    b.dismissJoinSuggestion()                   # "Not parts": not offered again this session
    assert b.joinSuggestion == ""
    b.removeBook(0)
    assert b.joinSuggestion == ""


def test_join_and_split_exports_beside_the_parts_without_p1(make_backend, tmp_path):
    folder, p1, p2 = _parts(tmp_path)
    before = (_sha(p1), _sha(p2))
    b = make_backend(inspector=lambda p, pr, c: _report(p))
    b.add_paths([p1, p2])
    assert b.joinSuggestion
    assert _join(b, [p2, p1]) is True           # picked out of order: P1 first anyway
    joined = [e for e in b._entries if e.join is not None]
    assert len(joined) == 1 and len(b._entries) == 1, "the parts make way for the joined book"
    e = joined[0]
    assert e.name == BASE
    assert [Path(p).name for p in e.join.parts] == [p1.name, p2.name]
    assert Path(e.plan.pdf_path).parent.parent == b.joined_dir(), "worked on in Split+'s own folder"
    assert not (folder / f"{BASE}.pdf").exists(), "nothing written beside his files unasked"
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    assert e.plan.page_count == e.join.total_pages
    # the part search runs on after the page checks; Export asks while it runs (16 Dec 2026:
    # this test raced it and failed 1 run in 3 without waiting)
    assert wait_until(lambda: e.parts_done and not e.parts_running and not e.turns_checking, 60)
    for s in e.plan.sections:
        s.certainty = Certainty.SURE
    e.page_doubts = []
    b._refresh_plan()
    book_dir = folder / BASE
    assert b.exportTarget == str(book_dir)
    finished = []
    b.exportFinished.connect(lambda text, ok: finished.append((text, ok)))
    b.requestExport()
    assert wait_until(lambda: finished, timeout=90) and finished[0][1], finished
    outs = sorted(x.name for x in book_dir.glob("*.pdf"))
    assert outs and all(n.startswith(BASE) and "_P1" not in n and "_P2" not in n for n in outs), outs
    rec = b.library().find_fingerprint(e.plan.fingerprint)
    assert rec is not None and Path(rec.source_path) == folder / f"{BASE}.pdf"
    # the rescan list says which part file to rescan
    rows = b._rescan_rows(e)
    n1 = e.join.page_counts[0]
    assert rows and rows[0]["where"] == "Part 1, page 3"
    assert e.join.label(n1 + 2) == "Part 2, page 2"
    from splitplus.quality import write_rescan_list
    csv = write_rescan_list(e.report, tmp_path / "r.csv", where=e.join.label)
    assert "Part file" in csv.read_text(encoding="utf-8-sig") and "Part 1, page 3" in csv.read_text(encoding="utf-8-sig")
    assert (_sha(p1), _sha(p2)) == before, "his part files are never changed"
    # removing the joined book removes its working copy
    work = Path(e.plan.pdf_path)
    b.removeBook(0)
    assert wait_until(lambda: not work.exists())


def test_join_only_saves_beside_the_parts_and_never_overwrites(make_backend, tmp_path):
    folder, p1, p2 = _parts(tmp_path)
    b = make_backend()
    assert _join(b, [p1, p2], split=False) is True
    first = folder / f"{BASE}.pdf"
    assert first.is_file() and not b._entries, "join only: nothing is split"
    old = _sha(first)
    assert _join(b, [p1, p2], split=False) is True
    assert _sha(first) == old and (folder / f"{BASE} (2).pdf").is_file()
    assert b.opened_folders == [str(folder), str(folder)]


def test_save_joined_book_button(make_backend, tmp_path):
    folder, p1, p2 = _parts(tmp_path)
    (folder / f"{BASE}.pdf").write_bytes(b"his own file")
    b = make_backend()
    assert _join(b, [p1, p2]) is True
    e = b._entries[0]
    assert b.bookJoined and "Joined from:" in b.bookPartsText
    b.saveJoinedBook()
    assert wait_until(lambda: not b.savingJoined and (folder / f"{BASE} (2).pdf").exists())
    assert (folder / f"{BASE}.pdf").read_bytes() == b"his own file"
    assert wait_until(lambda: ready(b, e))


def test_a_failed_join_says_why_and_keeps_the_list(make_backend, tmp_path):
    folder, p1, p2 = _parts(tmp_path)
    bad = folder / f"{BASE}_P3.pdf"
    bad.write_bytes(b"not a pdf at all")
    b = make_backend()
    vm = b.joinVm
    vm.open_paths([str(p1), str(p2), str(bad)])
    assert wait_until(lambda: not vm.busy)
    assert not vm.canJoin and bad.name in vm.problem
    vm.remove(2)
    assert wait_until(lambda: not vm.busy) and vm.canJoin


def test_printed_page_numbers_that_carry_on():
    a = [""] * 3 + [str(n) for n in range(1, 238)]             # ends on printed 237
    b = ["238"] + [str(n) for n in range(239, 300)]
    assert pages_continue(a, b)
    assert pages_continue(a, [""] + [str(n) for n in range(239, 300)])   # blank first page
    assert not pages_continue(a, [str(n) for n in range(1, 60)])         # restarts at 1: a new book
    assert not pages_continue(a, [str(n) for n in range(300, 360)])
    short = [str(n) for n in range(1, 5)]
    assert not pages_continue(short, [str(n) for n in range(5, 9)])     # two short papers


def test_continuing_page_numbers_are_suggested(make_backend, tmp_path):
    folder = tmp_path / "scans"
    folder.mkdir()
    x = make_book(folder / "Scan A.pdf", titles=["Partnership Basics", "Goodwill"])
    y = make_book(folder / "Scan B.pdf", titles=["Admission of a Partner", "Retirement"])   # not a duplicate

    import pymupdf
    with pymupdf.open(x) as d:
        na = d.page_count

    def inspector(path, progress, cancel):
        with pymupdf.open(path) as d:
            n = d.page_count
        r = _report(path, n)
        start = 101 if Path(path).name == "Scan A.pdf" else 101 + na     # B carries on from A
        r.page_labels = [str(i) for i in range(start, start + n)]
        return r
    b = make_backend(inspector=inspector)
    b.add_paths([x, y])
    assert wait_until(lambda: all(ready(b, e) for e in b._entries))
    assert "Scan A.pdf" in b.joinSuggestion and "Scan B.pdf" in b.joinSuggestion


def test_tests_never_use_the_real_working_folder(make_backend):
    b = make_backend()
    assert "splitplus-joined-" in str(b.joined_dir())
    assert joinparts.cache_dir(b.joined_dir()) == b.joined_dir()
