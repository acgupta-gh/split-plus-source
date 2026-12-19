"""The window stays quick while a book is read (19 Dec 2026): on a 638-page book it froze for up to
53 s, because each progress step redrew everything and queued up behind the part search's threads.
Off-screen; nothing on his screen."""
import copy
import ctypes
import os
import sys
import threading
import time

import pymupdf
import pytest
from PySide6.QtCore import QObject

from splitplus import workerguard
from splitplus.engine import pages as engine_pages
from splitplus.export import pages as export_pages
from splitplus.fingerprint import fingerprint
from splitplus.models import BookPlan, Section
from splitplus.subsections import apart, find_subsections, finder
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.workers import Latest
from tests.test_parts_plan import _plan, demo  # noqa: F401
from tests.test_ui_wiring import _sure_book, make_backend, make_book, own_appdata, qapp, ready, wait_until  # noqa: F401


def test_only_the_newest_progress_waits_for_the_window():
    queue, shown = [], []
    tell = Latest(queue.append, lambda f, t: shown.append((f, t)))
    for i in range(50):
        tell(i / 50, f"page {i}")
    assert len(queue) == 1                             # not 50 updates queued behind a busy window
    queue.pop()()
    assert shown == [(0.98, "page 49")]
    tell(1.0, "done")
    assert len(queue) == 1                             # the next one is told again
    queue.pop()()
    assert shown[-1] == (1.0, "done")


def test_progress_does_not_redraw_the_whole_window(make_backend, tmp_path):  # noqa: F811
    go = threading.Event()

    def slow_check(path, progress, cancel):
        from splitplus.quality import inspect_book
        for i in range(1, 8):
            progress(i, 100)
            time.sleep(0.15)
        go.wait(20)
        return inspect_book(path, progress=progress, cancel=cancel)
    b = make_backend(inspector=slow_check)
    (e,) = b.add_paths([make_book(tmp_path / "a.pdf")])
    assert wait_until(lambda: e.has_plan and e.parts_done and not e.parts_running and e.quality_progress > 0)
    whole, small = [], []
    b.stateChanged.connect(lambda: whole.append(1))
    b.progressChanged.connect(lambda: small.append(1))
    before = e.quality_progress
    wait_until(lambda: e.quality_progress > before and small, timeout=10)
    assert small and not whole
    go.set()
    assert wait_until(lambda: ready(b, e))


def test_a_list_tells_only_the_rows_and_roles_that_changed(qapp):  # noqa: F811
    owner = QObject()
    m = DictListModel(["a", "b"], owner)
    m.set_rows([{"a": i, "b": 0} for i in range(5)])
    seen = []
    m.dataChanged.connect(lambda x, y, roles: seen.append((x.row(), y.row(), len(roles))))
    m.set_rows([{"a": i, "b": int(i == 3)} for i in range(5)])
    assert seen == [(3, 3, 1)]
    m.set_rows([{"a": i, "b": int(i == 3)} for i in range(5)])
    assert len(seen) == 1


def _plan_of(b, tmp_path):
    e = _sure_book(b, tmp_path / "a.pdf")
    return copy.deepcopy(e.plan)


def _book_with_parts(tmp_path):
    """Two chapters of 8 pages, each with two part headings part-way down a page."""
    doc = pymupdf.open()
    for i in range(16):
        page = doc.new_page()
        at = i % 8
        if at == 0:
            page.insert_text((72, 90), f"Chapter {i // 8 + 1} Gypsum and Lime", fontsize=24, fontname="hebo")
        for k in range(26):
            y = 130 + k * 24
            if (at, k) in ((3, 12), (6, 8)):
                page.insert_text((72, y), "MULTIPLE CHOICE QUESTIONS" if at == 3 else "ASSERTION AND REASON QUESTIONS",
                                 fontsize=17, fontname="hebo")
            else:
                page.insert_text((72, y), f"{k + 1} plain words of the text run along this line {i} {k}", fontsize=11)
    path = tmp_path / "parts.pdf"
    doc.save(path)
    secs = [Section(1, 8, title="Gypsum", number="1"), Section(9, 16, title="Lime", number="2")]
    return BookPlan(str(path), fingerprint(path), 16, sections=secs)


def test_the_helper_finds_the_same_parts(tmp_path, monkeypatch):
    plan = _book_with_parts(tmp_path)
    monkeypatch.setattr(apart, "SMALL", 0)
    here = find_subsections(plan.pdf_path, plan)
    there = apart.find_subsections_apart(plan.pdf_path, plan)
    assert all(len(s.subsections) >= 3 for s in here.sections)
    assert [s.to_dict() if hasattr(s, "to_dict") else s for s in there.sections] == \
        [s.to_dict() if hasattr(s, "to_dict") else s for s in here.sections]


def test_the_helper_is_not_this_process_and_stops_when_cancelled(make_backend, tmp_path, monkeypatch):  # noqa: F811
    plan = _plan_of(make_backend(), tmp_path)
    monkeypatch.setattr(apart, "SMALL", 0)
    ran_here = []
    monkeypatch.setattr(apart, "find_subsections", lambda *a, **k: ran_here.append(1))
    t = time.perf_counter()
    out = apart.find_subsections_apart(plan.pdf_path, plan, cancel=lambda: True)
    assert not ran_here and time.perf_counter() - t < 15
    assert apart.CANCEL_NOTE in out.notes and [s.title for s in out.sections] == [s.title for s in plan.sections]


def test_the_installed_app_without_worker_support_reads_here(make_backend, tmp_path, monkeypatch):  # noqa: F811
    plan = _plan_of(make_backend(), tmp_path)
    monkeypatch.setattr(apart, "SMALL", 0)
    monkeypatch.setattr(engine_pages, "ALLOW_PROCESSES", False)
    ran = []
    monkeypatch.setattr(apart, "find_subsections", lambda p, pl, *a: ran.append(1) or pl)
    assert apart.find_subsections_apart(plan.pdf_path, plan) is plan and ran


def test_an_error_in_the_helper_is_raised_here(make_backend, tmp_path, monkeypatch):  # noqa: F811
    plan = _plan_of(make_backend(), tmp_path)
    monkeypatch.setattr(apart, "SMALL", 0)
    plan.sections.append(None)                         # the search itself breaks on it
    with pytest.raises(AttributeError):
        apart.find_subsections_apart(plan.pdf_path, plan)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows priorities")
def test_helpers_run_below_the_window():
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context
    with ProcessPoolExecutor(1, mp_context=get_context("spawn"), initializer=workerguard.exit_with_parent) as ex:
        assert ex.submit(os.getpid).result() != os.getpid()
        assert ex.submit(_class_of_me).result() == 0x00004000


def _class_of_me() -> int:
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    k.GetPriorityClass.argtypes = (ctypes.c_void_p,)
    return k.GetPriorityClass(k.GetCurrentProcess())


def test_several_helpers_read_the_same_parts(tmp_path, monkeypatch):
    plan = _book_with_parts(tmp_path)
    monkeypatch.setattr(finder, "CHUNK", 3)
    alone = finder.scan_subsections(plan.pdf_path, plan)
    shared = finder.scan_subsections(plan.pdf_path, plan, helpers=2)
    assert all(s.subsections for s in alone.plan.sections)
    assert shared.plan.sections == alone.plan.sections and shared.failed_pages == 0


def _die(path, todo):
    os._exit(3)                                        # a page that crashes the PDF library


def test_pages_of_a_helper_that_died_are_read_here(tmp_path, monkeypatch):
    plan = _book_with_parts(tmp_path)
    alone = finder.scan_subsections(plan.pdf_path, plan)
    monkeypatch.setattr(finder, "_read_chunk", _die)
    assert finder.scan_subsections(plan.pdf_path, plan, helpers=2).plan.sections == alone.plan.sections


def test_a_small_pc_gets_no_reading_helpers():
    assert [apart.reading_helpers(n) for n in (1, 2, 4, 8, 16, 22, 64)] == [0, 0, 1, 2, 4, 4, 4]


def test_a_helper_can_start_a_helper_of_its_own():
    """What the packaged app's self-test asks (installer\\entry.py)."""
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context
    with ProcessPoolExecutor(1, mp_context=get_context("spawn"), initializer=workerguard.exit_with_parent) as ex:
        child, below = ex.submit(workerguard.helper_of_a_helper).result(timeout=90)
    assert len({os.getpid(), child, below}) == 3


@pytest.mark.parametrize("turned", [0, 90, 180, 270])
def test_the_quick_cut_takes_the_same_words_as_the_librarys_own(tmp_path, monkeypatch, turned):
    def cut(quick):
        doc = pymupdf.open()
        page = doc.new_page()
        for k in range(40):
            page.insert_text((50 + 7 * (k % 5), 40 + k * 19), f"line {k} of the page, gypsum {k * 37} and lime run on to the far edge of it {k * 53}")
        page.set_rotation(turned)
        if not quick:
            monkeypatch.setattr(export_pages, "_mark_for_removal",
                                lambda pg, strips: [pg.add_redact_annot(r) for r in strips])
        export_pages.crop_page(page, 0.3, 0.62)
        monkeypatch.undo()
        words = [w[4] for w in page.get_text("words", clip=pymupdf.INFINITE_RECT())]
        return words, page.get_pixmap(dpi=60).samples, len(list(page.annots()))
    quick, slow = cut(True), cut(False)
    assert quick == slow and quick[2] == 0 and 20 < len(quick[0]) < 500


@pytest.mark.parametrize("turned", [0, 90, 180, 270])
@pytest.mark.parametrize("box", [(0, -0.01, 529.2, 761.04), (0, 0.01, 520.3, 687.85), (-0.01, -0.02, 523.69, 690.23),
                                 (10, 100.03, 605.27, 941.92)])
def test_a_page_whose_size_is_off_by_a_hair_can_be_cut(box, turned):
    """Found by walking real books (19 Dec 2026, in 2.13 too): the export failed on them."""
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=1000)
    for k in range(100):                               # all over the part of the page every box shows
        page.insert_text((60 + 45 * (k % 10), 330 + 50 * (k // 10)), f"w{k}", fontsize=7)
    doc.xref_set_key(page.xref, "MediaBox", "[%g %g %g %g]" % box)
    page = doc.reload_page(page)
    page.set_rotation(turned)
    tall = page.rect.height
    top, bottom = pymupdf.open(), pymupdf.open()
    for part, band in ((top, (0.0, 0.4)), (bottom, (0.4, 1.0))):
        part.insert_pdf(doc)
        export_pages.crop_page(part[0], *band)
        assert abs(part[0].rect.height - tall * (band[1] - band[0])) < 0.1
    a, b = ({w[4] for w in d[0].get_text("words")} for d in (top, bottom))
    assert a and b and (turned in (90, 270) or a | b == {w[4] for w in page.get_text("words")})
