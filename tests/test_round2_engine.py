"""The audit of 2.16.1 (docs/AUDIT-2.16.md), Round 2, items 15, 16, 17 and 19: no text recognition on the
PC, a page that ends its worker process, Stop while a page hangs, pages drawn for nothing.
Made-up books only; off-screen; nothing outside tmp_path."""
from __future__ import annotations

import multiprocessing
import os
import random
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402

from splitplus import ocr  # noqa: E402
from splitplus.engine import analyze, pages as P, polish  # noqa: E402
from splitplus.models import Certainty  # noqa: E402
from splitplus.ocr import windows  # noqa: E402
from splitplus.quality import page as quality_page  # noqa: E402
from splitplus.subsections import pagelines as L  # noqa: E402
from tests import _crashing  # noqa: E402
from tests.test_engine import H, W, body, opener, textbook  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp, ready, wait_until  # noqa: E402,F401

try:
    ocr.engine_language()
    HAVE_OCR = True
except ocr.OcrUnavailable:  # pragma: no cover - depends on the PC
    HAVE_OCR = False
needs_ocr = pytest.mark.skipif(not HAVE_OCR, reason="Windows OCR unavailable")
CURE = "Add English in Settings"


def as_pictures(src, dst, pages=None):
    """The book with these pages (all of them when None) as pictures without text."""
    out = pymupdf.open()
    with pymupdf.open(src) as doc:
        for k, page in enumerate(doc, 1):
            if pages is not None and k not in pages:
                out.insert_pdf(doc, from_page=k - 1, to_page=k - 1)
                continue
            new = out.new_page(width=W, height=H)
            new.insert_image(new.rect, stream=page.get_pixmap(dpi=110, colorspace=pymupdf.csGRAY).tobytes("png"))
    out.set_toc([])
    out.save(dst)
    return dst


@pytest.fixture(scope="module")
def text_book(tmp_path_factory):
    path = tmp_path_factory.mktemp("round2") / "text.pdf"
    textbook(path, contents=True)
    return path


@pytest.fixture(scope="module")
def scan(text_book):
    return as_pictures(text_book, text_book.with_name("scan.pdf"))


def starts(plan):
    return [(s.start_page, s.certainty, s.title, s.why) for s in plan.sections]


# ------------------------------------------------------- 15. no text recognition on this PC

@pytest.fixture
def no_language(monkeypatch):
    """Windows without a language pack for reading pictures (through Split+'s own look for one)."""
    class Engine:
        available_recognizer_languages = ()
        max_image_dimension = 10000

        @staticmethod
        def try_create_from_user_profile_languages():
            return None

        @staticmethod
        def is_language_supported(lang):
            return False
    monkeypatch.setattr(windows, "_default_lang", None)
    monkeypatch.setattr(windows, "_api", lambda: (Engine, None, None, str))
    monkeypatch.setitem(quality_page._ocr_state, "ok", False)


def test_a_scan_that_cannot_be_read_says_why_and_what_helps(scan, no_language):
    plan = analyze(scan)
    (s,) = plan.sections
    assert s.certainty == Certainty.CHECK and CURE in s.why, s.why
    assert f"{plan.page_count} of the {plan.page_count} pages are pictures that could not be read" in s.why
    assert plan.unread == list(range(1, plan.page_count + 1)) and CURE in plan.unread_why


def test_the_cure_reaches_the_window(make_backend, scan, no_language):  # noqa: F811
    b = make_backend()
    said = []
    b.message.connect(said.append)
    (e,) = b.add_paths([scan])
    assert wait_until(lambda: ready(b, e) and e.parts_done and not e.parts_running)
    mine = [m for m in said if CURE in m]
    assert len(mine) == 1 and "pages of 'scan' are pictures that could not be read" in mine[0] \
        and "“Find chapters again” (F5) reads them" in mine[0], said
    assert said[-1] == mine[0], "another message took its place"
    assert f"{e.plan.page_count} pages not read" in b._books.rows[0]["pagesText"]
    b.selectSection(0)
    assert CURE in b.sectionWhy


def test_a_book_with_a_text_layer_is_not_affected(text_book, no_language, monkeypatch):
    without = analyze(text_book)
    monkeypatch.undo()
    assert without == analyze(text_book) and without.unread == [] and without.unread_why == ""


def test_a_picture_nothing_hangs_on_is_not_mentioned(text_book, tmp_path, no_language):
    """One full-page picture in the middle of a chapter of a book of text."""
    want = analyze(text_book)
    first = [s.start_page for s in want.sections if s.start_page > 1]
    mid = first[1] + 2
    assert mid + 1 not in first
    plan = analyze(as_pictures(text_book, tmp_path / "some.pdf", {mid}))
    assert starts(plan) == starts(want) and plan.unread == [] and plan.unread_why == ""


@pytest.mark.parametrize("lost, first, says", [
    ([1], [5, 30, 60], []),                                    # the cover
    ([1, 2, 40, 45], [5, 30, 60], []),                         # ... and its back, and drawings inside chapters
    ([1], [1, 30, 60], []),                                    # ... taken into chapter 1 with the front pages
    ([1, 30], [1, 30, 60], [30]),                              # a chapter was put on the page that was not read
    ([1, 29, 45], [5, 30, 60], [29]),                          # the page straight before a chapter
    ([1, 40, 41, 42, 43, 44], [5, 30, 60], [40, 41, 42, 43, 44]),       # long enough to hold a chapter
    ([1, 45], [], [45]),                                       # nothing was found at all
    (list(range(3, 91, 4)), [5, 30, 60], list(range(3, 91, 4))),        # a good part of the book
])
def test_which_pictures_matter(lost, first, says):
    from types import SimpleNamespace

    from splitplus import engine
    book = SimpleNamespace(n=100, page=lambda no: SimpleNamespace(src="none"))
    assert engine._not_looked_at(book, lost, [SimpleNamespace(page=p) for p in first]) == says


@pytest.mark.parametrize("numbers, says", [([1, 3, 4], [20]), ([1, 2, 3], []), ([3, 1, 2], []), ([None, 3, 4], [])])
def test_a_missing_chapter_number_with_a_picture_in_its_place_is_said(numbers, says):
    """Chapters 1, 3, 4 were found and page 20, between 1 and 3, is a picture: chapter 2 may open on it."""
    from types import SimpleNamespace

    from splitplus import engine
    book = SimpleNamespace(n=100, page=lambda no: SimpleNamespace(src="none"))
    starts_ = [SimpleNamespace(page=p, number=k) for p, k in zip([5, 30, 60], numbers)]
    assert engine._not_looked_at(book, [1, 20, 45], starts_) == says


def test_pictures_a_chapter_may_be_lost_in_are_mentioned(text_book, tmp_path, no_language):
    """Text and pictures in one book: the last chapter's pages are scans."""
    want = analyze(text_book)
    last = want.sections[-1].start_page
    lost = list(range(last, want.page_count + 1))
    plan = analyze(as_pictures(text_book, tmp_path / "half.pdf", set(lost)))
    assert plan.unread == lost and CURE in plan.unread_why
    assert not any(s.certainty == Certainty.SURE for s in plan.sections if abs(s.start_page - last) <= 3)
    far = [s for s in want.sections if 1 < s.start_page < last - 3]
    assert far and all((s.start_page, s.certainty) in [(x.start_page, x.certainty) for x in plan.sections] for s in far)


def test_a_chapter_that_opens_with_a_picture_is_mentioned(tmp_path, no_language):
    """One picture in a long book of text, but the page straight before a chapter's heading."""
    doc = pymupdf.open()
    at = {}
    for c in range(1, 5):
        for k in range(8):
            page = doc.new_page(width=W, height=H)
            if k == 0:
                at[c] = doc.page_count
                opener(page, c, ["Sets", "Relations", "Functions", "Matrices"][c - 1])
            else:
                body(page)
    doc.save(tmp_path / "t.pdf")
    before = at[3] - 1
    plan = analyze(as_pictures(tmp_path / "t.pdf", tmp_path / "p.pdf", {before}))
    assert plan.unread == [before]
    (s,) = [s for s in plan.sections if s.start_page == at[3]]
    assert s.certainty == Certainty.CHECK and f"Page {before} could not be read" in s.why


# ------------------------------------------------------- 16. a page that ends its worker process

def in_workers(monkeypatch):
    monkeypatch.setattr(P, "PROCESS_MIN", 1)
    monkeypatch.setattr(P.PageReader, "_slow_to_render", lambda self, pages: True)


@pytest.fixture
def drawn_here(monkeypatch):
    """The pages drawn in the app's own process."""
    seen = []
    real, ink = P.render_strips, P.page_ink
    monkeypatch.setattr(P, "render_strips", lambda pg, whole: seen.append(pg.number + 1) or real(pg, whole))
    monkeypatch.setattr("splitplus.engine.page_ink", lambda pg: seen.append(pg.number + 1) or ink(pg))
    return seen


def reader_of(doc):
    r = P.PageReader(doc, None, lambda: False)
    r.read_text_layer()
    return r


@needs_ocr
@pytest.mark.parametrize("bad", [[9], [1, 14, 15]])
def test_a_page_that_ends_its_worker_is_never_drawn_in_the_app(scan, monkeypatch, drawn_here, bad):
    in_workers(monkeypatch)
    monkeypatch.setenv(_crashing.BAD, ",".join(map(str, bad)))
    monkeypatch.setattr(P, "_worker_read", _crashing.ends_on_bad_pages)
    with pymupdf.open(scan) as doc:
        want = reader_of(doc)
        monkeypatch.setattr(P, "ALLOW_PROCESSES", False)
        want.ocr(list(range(1, len(doc) + 1)), {1, 2}, (0, 1), "")
        monkeypatch.setattr(P, "ALLOW_PROCESSES", True)
        drawn_here.clear()
        got = reader_of(doc)
        got.ocr(list(range(1, len(doc) + 1)), {1, 2}, (0, 1), "")
        assert not set(bad) & set(drawn_here), "drawn in the app's own process"
        assert got.unread == set(bad)
        for a, b in zip(want.pages, got.pages):
            if a.no in bad:
                assert b.src == "none" and not b.rows and not b.blank
            else:
                assert a == b
        # asked for again later (a contents page read whole, a name looked up): still not drawn here
        got.ocr([*bad, 3], {*bad, 3}, (0, 1), "")
        assert set(got.peek([*bad, 4])) == {4}
        assert not set(bad) & set(drawn_here) and got.unread == set(bad)


@needs_ocr
def test_the_book_is_planned_and_the_page_named(scan, monkeypatch, drawn_here):
    want = analyze(scan)
    at = [s.start_page for s in want.sections if s.start_page > 1][1]
    drawn_here.clear()
    in_workers(monkeypatch)
    monkeypatch.setenv(_crashing.BAD, str(at - 1))
    monkeypatch.setattr(P, "_worker_read", _crashing.ends_on_bad_pages)
    told = []
    plan = analyze(scan, progress=lambda f, m: told.append(f))
    assert at - 1 not in drawn_here
    assert plan.unread == [at - 1]
    near = [s for s in plan.sections if abs(s.start_page - (at - 1)) <= polish.UNREAD_NEAR]
    assert near and all(s.certainty == Certainty.CHECK and f"Page {at - 1} could not be read" in s.why for s in near)
    assert [s.start_page for s in plan.sections if s not in near] == \
        [s.start_page for s in want.sections if abs(s.start_page - (at - 1)) > polish.UNREAD_NEAR]
    assert told == sorted(told) and told[-1] == 1.0


@needs_ocr
def test_where_no_worker_can_start_the_book_is_read_here_as_before(scan, monkeypatch):
    want = analyze(scan)
    in_workers(monkeypatch)
    monkeypatch.setattr(P, "_worker_init", _crashing.never_starts)
    plan = analyze(scan)
    assert starts(plan) == starts(want) and plan.unread == []


# ------------------------------------------------------- 17. Stop while a page hangs

@needs_ocr
def test_stop_does_not_wait_for_a_page_that_hangs(scan, tmp_path, monkeypatch):
    in_workers(monkeypatch)
    seen = tmp_path / "seen"
    monkeypatch.setenv(_crashing.SEEN, str(seen))
    monkeypatch.setattr(P, "_worker_read", _crashing.hangs)
    before = set(multiprocessing.active_children())
    stop, got = threading.Event(), []
    job = threading.Thread(target=lambda: got.append(analyze(scan, cancel=stop)), daemon=True)
    job.start()
    end = time.monotonic() + 60
    while not seen.exists() and time.monotonic() < end:
        time.sleep(0.05)
    assert seen.exists(), "no page hung"
    workers = set(multiprocessing.active_children()) - before
    assert workers
    t = time.monotonic()
    stop.set()
    job.join(60)
    took = time.monotonic() - t
    assert took < 3, f"Stop took {took:.1f} s"            # about 0.3 s on a quiet PC
    (plan,) = got
    assert plan.cancelled and plan.sections == [] and plan.unread == []
    for w in workers:
        w.join(5)
    assert not any(w.is_alive() for w in workers), "a worker was left behind"


# ------------------------------------------------------- 19. pages drawn for nothing

def lines_at(tops, height=0.015):
    return [L.Line(y, y + height, 0.1, 0.9, "the partners share the profit equally") for y in tops]


def counted(monkeypatch):
    drawn, read = [], []
    monkeypatch.setattr(L, "render_gray", lambda *a, **k: drawn.append(1) or L.np.full((1754, 1240), 255, L.np.uint8))
    monkeypatch.setattr(L, "_ocr_stacked", lambda img, bands, *a, **k: read.append([(b.y0, b.y1) for b in bands]))
    return drawn, read


def test_a_page_with_only_a_tall_empty_band_is_not_drawn(monkeypatch):
    drawn, read = counted(monkeypatch)
    full = [0.08 + 0.02 * k for k in range(20)]                       # the lower half of the page is empty
    L._reread_garbled(None, L.PageLines(1, "text", lines_at(full)), 0)
    assert drawn == [] and read == []
    L._reread_garbled(None, L.PageLines(1, "text", lines_at([y for y in full if not 0.2 < y < 0.27])), 0)
    assert len(drawn) == 1 and len(read) == 1                         # ... a band a heading fits in still is


def test_what_is_read_on_a_page_does_not_change(monkeypatch):
    """Hundreds of made-up pages: the bands read are the ones read when every band counted."""
    drawn, read = counted(monkeypatch)
    rnd = random.Random(19)
    saved = 0
    for _ in range(600):
        ys = sorted(rnd.uniform(0.02, 0.95) for _ in range(rnd.randint(1, 30)))
        pl = L.PageLines(1, "text", lines_at(ys))
        drawn.clear(), read.clear()
        L._reread_garbled(None, pl, 0)
        got = list(read)
        read.clear()
        L._read_gaps(L.np.zeros((10, 10), L.np.uint8), pl, L._gaps(pl), lambda t: None)      # every band
        assert got == read
        assert bool(drawn) == bool(read)
        saved += bool(L._gaps(pl)) and not drawn
    assert saved > 5
