"""The pages the part search read are kept for next time (audit of 2.16, item 20; 27 Dec 2026).

A book taken out of the list and added again, or opened after a restart, was read from nothing: up
to 4 minutes. What is kept must never change an answer, so most of these ask when it must NOT count.
Off-screen, made-up books, a cache folder of the test's own.
"""
import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
import pymupdf  # noqa: E402
import pytest  # noqa: E402

from splitplus import appinfo  # noqa: E402
from splitplus.fingerprint import FINGERPRINT_BYTES, fingerprint  # noqa: E402
from splitplus.library import readpages  # noqa: E402
from splitplus.library.readpages import KeptPages, ReadPages, pack, unpack  # noqa: E402
from splitplus.subsections import finder  # noqa: E402
from splitplus.subsections.pagelines import Line, PageLines, read_page  # noqa: E402
from splitplus.ui import turnedparts  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp, ready, wait_until  # noqa: E402,F401

TITLES = ["Sets and Functions", "Trigonometric Ratios", "Coordinate Geometry"]


def make_book(path, extra=0):
    """10 pages. Chapter 2 begins part-way down page 4; page 3 and page 6 have parts. extra: bytes of
    an attached file written first, so the text comes after the first 4 MB."""
    doc = pymupdf.open()
    for p in range(1, 11):
        pg = doc.new_page(width=420, height=595)
        c, word = {1: 1, 4: 2, 8: 3}.get(p), "one" if p < 4 else "two" if p < 8 else "three"
        top = 262 if p == 4 else 90
        if p == 4:
            for i in range(6):
                pg.insert_text((50, 80 + i * 20), f"Chapter one text, line {i + 1} of page 4.", fontsize=10)
        if c:
            pg.insert_text((50, top), f"CHAPTER {c}", fontsize=14)
            pg.insert_text((50, top + 35), TITLES[c - 1], fontsize=22)
        if p in (3, 6):
            pg.insert_text((50, 100), "MULTIPLE CHOICE QUESTIONS" if p == 3 else "SHORT ANSWER QUESTIONS", fontsize=13)
        y0 = top + 78 if c else 150 if p in (3, 6) else 80
        for i in range(int((550 - y0) // 20)):
            pg.insert_text((50, y0 + i * 20), f"Chapter {word} text, line {i + 1} of page {p}.", fontsize=10)
        pg.insert_text((200, 575), str(p), fontsize=9)
    doc.set_toc([[1, TITLES[0], 1], [1, TITLES[1], 4], [1, TITLES[2], 8]])
    doc.save(path)
    if extra:                                    # the same book behind a block of bytes that says nothing
        data = Path(path).read_bytes()
        Path(path).write_bytes(data[:9] + b"%" + b"x" * extra + b"\n" + data[9:])
    return str(path)


@pytest.fixture
def read(monkeypatch):
    """The pages really read, one by one."""
    seen, real = [], read_page

    def one(page, no, turn=0):
        seen.append((no, turn))
        return real(page, no, turn)
    monkeypatch.setattr(finder, "read_page", one)
    monkeypatch.setattr(turnedparts, "read_page", one)
    return seen


@pytest.fixture
def session(make_backend, tmp_path):  # noqa: F811
    """start() = Split+ opened again with the same cache folder."""
    return lambda **kw: make_backend(kept_pages_dir=tmp_path / "pages", **kw)


def settled(b, e):
    return ready(b, e) and e.parts_done and not e.parts_running and not e.turns_checking and not b._parts_lane.busy


def add(b, pdf):
    (e,) = b.add_paths([pdf])
    assert wait_until(lambda: settled(b, e)), (e.state, e.error)
    return e


def files(tmp_path):
    return sorted((tmp_path / "pages").glob("*"))


ALL = [(p, 0) for p in range(1, 11)]


# ---------------------------------------------------------------- it saves the reading

def test_a_book_taken_out_and_added_again_reads_no_page(session, tmp_path, read):
    pdf, b = make_book(tmp_path / "ABC.pdf"), session()
    was = add(b, pdf).plan
    assert sorted(read) == ALL
    b.removeBook(0)
    now = add(b, pdf).plan
    assert sorted(read) == ALL                                # not one page more
    assert now == was and repr(now) == repr(was)              # chapters, parts, names, doubts, places
    assert 0.3 < now.sections[1].start_y < 0.42 and [len(s.subsections) for s in now.sections] == [2, 2, 0]


def test_after_a_restart_no_page_is_read(session, tmp_path, read):
    pdf = make_book(tmp_path / "ABC.pdf")
    b = session()
    was = add(b, pdf).plan
    b.shutdown()
    read.clear()
    assert add(session(), pdf).plan == was and read == []


def test_the_same_pdf_under_another_name_counts(session, tmp_path, read):
    b = session()
    pdf = make_book(tmp_path / "ABC.pdf")
    add(b, pdf)
    b.removeBook(0)
    read.clear()
    add(b, os.fspath(Path(pdf).rename(tmp_path / "DEF.pdf")))
    assert read == []


def test_a_page_he_turned_is_kept_too(session, tmp_path, read):
    pdf, b = make_book(tmp_path / "ABC.pdf"), session()
    e = add(b, pdf)
    b.selectPage(5)
    b.turnPage(90)
    assert wait_until(lambda: (5, 90) in read and settled(b, e))
    b.removeBook(0)
    read.clear()
    known = ReadPages()
    b._kept_pages.fill(known, pdf)
    assert set(known) == {*ALL, (5, 90)} and known[5, 90] == e.part_pages[5, 90]


# ---------------------------------------------------------------- when it must not count

def test_a_pdf_that_differs_after_the_first_4_mb_is_read_fresh(session, tmp_path, read):
    """The quick fingerprint (size and first 4 MB) is the same for both."""
    pdf, b = make_book(tmp_path / "ABC.pdf", extra=FINGERPRINT_BYTES), session()
    add(b, pdf)
    b.removeBook(0)
    was, data = fingerprint(pdf), Path(pdf).read_bytes()
    Path(pdf).write_bytes(data[:-1] + (b" " if data[-1:] != b" " else b"\n"))
    assert fingerprint(pdf) == was
    read.clear()
    add(b, pdf)
    assert sorted(read) == ALL


@pytest.mark.parametrize("what", ["version", "language"])
def test_another_version_or_reading_language_reads_fresh(session, tmp_path, read, monkeypatch, what):
    pdf, b = make_book(tmp_path / "ABC.pdf"), session()
    add(b, pdf)
    b.removeBook(0)
    read.clear()
    if what == "version":
        monkeypatch.setattr(appinfo, "VERSION", "99.0.0")
    else:
        monkeypatch.setattr(readpages.ocr, "engine_language", lambda: "xx-XX")
    add(b, pdf)
    assert sorted(read) == ALL


def test_find_chapters_again_reads_afresh_and_that_is_kept(session, tmp_path, read, monkeypatch):
    pdf, b = make_book(tmp_path / "ABC.pdf"), session()
    e = add(b, pdf)
    (file,) = files(tmp_path)
    stale = {at: PageLines(at[0], "empty") for at in ALL}     # as if it had been read badly
    file.write_bytes(pack(file.stem, stale))
    read.clear()
    b.reanalyse()
    assert wait_until(lambda: e.part_pages and settled(b, e))
    assert sorted(read) == ALL and len(e.plan.sections[0].subsections) == 2
    assert unpack(file.stem, file.read_bytes()) == dict(e.part_pages)      # the fresh ones took their place
    b.removeBook(0)
    read.clear()
    assert len(add(b, pdf).plan.sections[0].subsections) == 2 and read == []


def test_f5_stopped_half_way_leaves_nothing_old_behind(session, tmp_path):
    kept, known = KeptPages(tmp_path / "pages"), ReadPages()
    pdf = make_book(tmp_path / "ABC.pdf")
    kept.fill(known, pdf)
    known[1, 0] = PageLines(1, "empty")
    kept.keep(known)
    assert files(tmp_path)
    again = ReadPages()
    again.fresh = True
    kept.fill(again, pdf)                                     # ... and the search never answers
    assert not again and not files(tmp_path)


def test_a_page_that_could_not_be_read_is_not_kept(session, tmp_path, read, monkeypatch):
    counted, bad = finder.read_page, [True]

    def one(page, no, turn=0):
        got = counted(page, no, turn)
        if no == 6 and bad[0]:
            raise RuntimeError("Windows could not read it")
        return got
    monkeypatch.setattr(finder, "read_page", one)
    pdf, b = make_book(tmp_path / "ABC.pdf"), session()
    assert add(b, pdf).plan.parts_unread == [6]
    b.removeBook(0)
    read.clear()
    bad[0] = False
    e = add(b, pdf)
    assert read == [(6, 0)] and e.plan.parts_unread == []     # only that one, and it reads now
    assert len(e.plan.sections[1].subsections) == 2


def test_a_rescanned_page_is_not_kept(tmp_path, session):
    from splitplus.pageedits import Source
    pdf, b = make_book(tmp_path / "ABC.pdf"), session()
    e = add(b, pdf)
    e.plan.page_edits.replaced[3] = Source("rescan.pdf", 1)
    b._keep_read_pages(e)
    assert wait_until(lambda: not b._parts_lane.busy)
    known = ReadPages()
    b._kept_pages.fill(known, pdf)
    assert set(known) == {at for at in ALL if at[0] != 3}


def test_a_pdf_replaced_while_it_was_read_keeps_nothing(tmp_path):
    kept, known = KeptPages(tmp_path / "pages"), ReadPages()
    pdf = make_book(tmp_path / "ABC.pdf")
    kept.fill(known, pdf)
    known[1, 0] = PageLines(1, "empty")
    os.utime(pdf, (1, 1))                                     # another file in its place, saved at another time
    kept.keep(known)
    assert files(tmp_path) == []


# ---------------------------------------------------------------- odd files

@pytest.mark.parametrize("how", ["cut", "one letter", "empty", "words", "a list", "of another book", "other fields"])
def test_a_damaged_or_foreign_file_counts_for_nothing(session, tmp_path, read, how):
    pdf, b = make_book(tmp_path / "ABC.pdf"), session()
    was = add(b, pdf).plan
    said = []
    b.message.connect(said.append)
    b.removeBook(0)
    (file,) = files(tmp_path)
    good = file.read_bytes()
    file.write_bytes({"cut": good[:len(good) // 2], "one letter": good.replace(b"MULTIPLE", b"MULTIPLY"), "empty": b"",
                      "words": b"not ours\nat all\n", "a list": b"[1, 2]\n",
                      "of another book": good.replace(file.stem.encode(), b"0" * 64),
                      "other fields": good.replace(b'"y0", ', b'"y9", ', 1)}[how])
    assert file.read_bytes() != good
    read.clear()
    assert add(b, pdf).plan == was
    assert sorted(read) == ALL and not [m for m in said if "read" in m]
    assert file.read_bytes() == good or unpack(file.stem, file.read_bytes())      # whole again


def test_a_file_held_by_another_program_is_done_without(session, tmp_path, read, monkeypatch):
    pdf, b = make_book(tmp_path / "ABC.pdf"), session()
    was = add(b, pdf).plan
    b.removeBook(0)
    read.clear()

    def held(*a, **k):
        raise PermissionError(13, "in use")
    monkeypatch.setattr(readpages.os, "replace", held)
    real = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda p: held() if p.suffix == ".pages" else real(p))
    assert add(b, pdf).plan == was and sorted(read) == ALL
    assert [f.suffix for f in files(tmp_path)] == [".pages"]  # nothing half-written left behind


def test_what_is_written_reads_back_the_same():
    """Numbers to the last digit, numpy's own, a page without print, letters of every kind."""
    lines = [Line(0.1 + 0.2, 1 / 3, np.float64(0.07), 0.9, "Prakāś – \"½\" हिन्दी \ud800\n", 12.3, True, np.bool_(True)),
             Line(0.5, 0.6, 0.0, 1.0, None), Line(0.7, 0.8, 0.0, 1.0, "")]
    pages = {(2, 90): PageLines(2, "ocr", lines, 1e-17), (2, 0): PageLines(2, "empty"), (11, 0): PageLines(11, "text", lines)}
    assert unpack("k", pack("k", pages)) == pages
    with pytest.raises(ValueError):
        unpack("another", pack("k", pages))


# ---------------------------------------------------------------- room, and where

def _some(folder, n, size=10):
    folder.mkdir(exist_ok=True)
    for i in range(n):
        f = folder / f"{i:064x}.pages"
        f.write_bytes(b"x" * size)
        os.utime(f, (1000 + i, 1000 + i))


def test_only_the_books_used_last_are_kept(tmp_path, monkeypatch):
    folder = tmp_path / "pages"
    _some(folder, 5)
    others = [folder / "his notes.txt", folder / "1.pages", tmp_path / f"{9:064x}.pages"]
    for f in others:
        f.write_text("not ours")
        os.utime(f, (1, 1))
    old, new = folder / "~pages-a.tmp", folder / "~pages-b.tmp"
    old.write_text("half")
    new.write_text("being written")
    os.utime(old, (time.time() - 7200,) * 2)
    monkeypatch.setattr(readpages, "MAX_BOOKS", 3)
    KeptPages(folder).tidy()
    left = lambda: [int(f.stem, 16) for f in sorted(folder.glob("*.pages")) if len(f.stem) == 64]  # noqa: E731
    assert left() == [2, 3, 4] and all(f.exists() for f in others) and new.exists() and not old.exists()
    monkeypatch.setattr(readpages, "MAX_BYTES", 25)
    KeptPages(folder).tidy()
    assert left() == [3, 4]


def test_the_limits_are_looked_at_after_each_book_and_a_used_book_is_new_again(session, tmp_path, monkeypatch):
    monkeypatch.setattr(readpages, "MAX_BOOKS", 2)
    b, names = session(), []
    pdfs = [make_book(tmp_path / f"{n}.pdf", extra=i + 1) for i, n in enumerate(["ABC", "DEF", "GHI"])]
    for i, pdf in enumerate(pdfs[:2]):
        add(b, pdf)
        b.removeBook(0)
        (new,) = [f for f in files(tmp_path) if f not in names]
        os.utime(new, (1000 + i, 1000 + i))
        names.append(new)
    add(b, pdfs[0])                                           # used again: now DEF is the one used longest ago
    b.removeBook(0)
    add(b, pdfs[2])
    assert names[0].exists() and not names[1].exists() and len(files(tmp_path)) == 2


def test_the_real_app_keeps_them_with_its_caches_and_demo_and_preview_keep_none(qapp, tmp_path):  # noqa: F811
    """Uninstall removes the whole `cache` folder (installer/splitplus.iss)."""
    from splitplus.ui.app import preview_backend
    from splitplus.ui.models import Backend
    made = [Backend(check_updates=False), preview_backend(), Backend([], demo=True, check_updates=False),
            Backend(settings_path=tmp_path / "s.json", check_updates=False)]
    try:
        assert made[0]._kept_pages.folder == tmp_path / "appdata" / "SplitPlus" / "cache" / "pages"
        assert [b._kept_pages for b in made[1:]] == [None] * 3
        assert not made[0]._kept_pages.folder.exists()        # nothing is written before a book was read
    finally:
        for b in made:
            b.shutdown()
    iss = (Path(__file__).parents[1] / "installer" / "splitplus.iss").read_text(encoding="utf-8")
    assert r'{localappdata}\SplitPlus\cache"' in iss


def test_nothing_is_read_or_written_on_the_screens_thread(session, tmp_path, monkeypatch):
    import threading
    at = []
    for name in ("fill", "keep", "tidy"):
        real = getattr(KeptPages, name)
        monkeypatch.setattr(KeptPages, name, lambda *a, name=name, real=real: (
            at.append((name, threading.current_thread() is threading.main_thread())), real(*a))[1])
    pdf, b = make_book(tmp_path / "ABC.pdf"), session()
    shown = []
    real_pack = readpages.pack
    monkeypatch.setattr(readpages, "pack", lambda *a: (shown.append(b._entries[0].parts_done), real_pack(*a))[1])
    add(b, pdf)
    assert [n for n, _ in at] == ["fill", "keep", "tidy"] and not any(main for _, main in at)
    assert shown == [True]                                    # written after the answer was in the plan
