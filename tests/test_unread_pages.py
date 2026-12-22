"""A page the text reader fails on is read again; if it still cannot be read, nothing near it is called
sure and he is told. Found 22 Dec 2026: one unread page on a busy PC moved a chapter two pages, still SURE."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import pymupdf
import pytest

from splitplus import ocr
from splitplus.engine import analyze, pages as P, polish
from splitplus.models import Certainty, Section
from splitplus.ocr import windows

try:
    ocr.engine_language()
except ocr.OcrUnavailable as ex:  # pragma: no cover - depends on the PC
    pytest.skip(f"Windows OCR unavailable: {ex}", allow_module_level=True)

from tests.test_engine import H, W, textbook
from tests.test_ui_wiring import make_backend, own_appdata, qapp, ready, wait_until  # noqa: E402,F401


@pytest.fixture(scope="module")
def scan(tmp_path_factory):
    d = tmp_path_factory.mktemp("unread")
    textbook(d / "text.pdf", contents=True)
    out = pymupdf.open()
    with pymupdf.open(d / "text.pdf") as doc:
        for page in doc:
            new = out.new_page(width=W, height=H)
            new.insert_image(new.rect, stream=page.get_pixmap(dpi=110, colorspace=pymupdf.csGRAY).tobytes("png"))
    out.save(d / "scan.pdf")
    return d / "scan.pdf"


@pytest.fixture(scope="module")
def as_read(scan):
    """The plan when every page is read."""
    return _starts(analyze(scan))


def _starts(plan):
    return [(s.start_page, s.certainty, s.title) for s in plan.sections]


class Failing:
    """The text reader, failing `times` times on the given pages."""

    def __init__(self, monkeypatch, pages, times):
        self.left = {p: times for p in pages}
        self.now = threading.local()
        real_strips, real_ocr = P.render_strips, ocr.ocr_image
        self.shapes: dict[int, int] = {}

        def render(pg, whole):
            got = real_strips(pg, whole)
            if got[0] is not None:
                self.shapes[id(got[0])] = pg.number + 1
                self.keep.append(got[0])
            return got

        def read(img, lang=None):
            no = self.shapes.get(id(img))
            if self.left.get(no, 0) > 0:
                self.left[no] -= 1
                raise OSError("the text reader gave up")
            return real_ocr(img, lang)
        self.keep: list = []
        monkeypatch.setattr(P, "render_strips", render)
        monkeypatch.setattr(ocr, "ocr_image", read)
        monkeypatch.setattr(P, "ALLOW_PROCESSES", False)


def _second_chapter(as_read):
    return [p for p, _, _ in as_read if p > 1][1]


def test_windows_is_is_asked_again_when_it_fails(monkeypatch):
    monkeypatch.setattr(windows.time, "sleep", lambda s: None)
    monkeypatch.setattr(windows, "_to_bitmap", lambda img: img)

    class Engine:
        def __init__(self, fails):
            self.fails, self.asked = fails, 0

        def recognize_async(self, img):
            self.asked += 1
            if self.asked <= self.fails:
                raise OSError("busy")
            return type("R", (), {"get": staticmethod(lambda: "text")})
    e = Engine(2)
    assert windows._recognize(e, None) == "text" and e.asked == 3
    e = Engine(3)
    with pytest.raises(OSError):
        windows._recognize(e, None)
    assert e.asked == 3


def test_an_empty_answer_for_a_page_with_print_is_asked_again(monkeypatch):
    answers = [ocr.OcrResult((), 10, 10), "read"]
    monkeypatch.setattr(ocr, "ocr_image", lambda img, lang=None: answers.pop(0))
    assert P.read_strips(None) == "read" and not answers


def test_a_page_that_fails_once_changes_nothing(scan, as_read, monkeypatch):
    at = _second_chapter(as_read)
    f = Failing(monkeypatch, [at - 1, at], times=1)
    plan = analyze(scan)
    assert f.left == {at - 1: 0, at: 0}, "the failure was never made"
    assert _starts(plan) == as_read and plan.unread == []


def test_near_a_page_that_stays_unread_nothing_is_sure(scan, as_read, monkeypatch):
    at = _second_chapter(as_read)
    assert any(c == Certainty.SURE for p, c, _ in as_read if abs(p - at) <= polish.UNREAD_NEAR), as_read
    Failing(monkeypatch, [at - 1], times=99)
    plan = analyze(scan)
    assert plan.unread == [at - 1]
    near = [s for s in plan.sections if abs(s.start_page - (at - 1)) <= polish.UNREAD_NEAR]
    assert near and all(s.certainty == Certainty.CHECK for s in near)
    assert any(f"Page {at - 1} could not be read" in s.why for s in near)
    assert any("could not be read" in n and str(at - 1) in n for n in plan.notes)


def test_a_start_far_from_the_unread_page_stays_as_it_was():
    s = [Section(1, 9, title="A", certainty=Certainty.SURE), Section(10, 30, title="B", certainty=Certainty.SURE)]
    polish.doubt_near_unread(s, [10 + polish.UNREAD_NEAR + 1])
    assert [x.certainty for x in s] == [Certainty.SURE, Certainty.SURE]
    polish.doubt_near_unread(s, [10 + polish.UNREAD_NEAR])
    assert [x.certainty for x in s] == [Certainty.SURE, Certainty.CHECK]


@pytest.mark.parametrize("error", ["OcrUnavailable: could not start", "OSError: gave up"])
def test_a_helper_that_fails_leaves_the_page_to_be_read_here(scan, as_read, monkeypatch, error):
    at = _second_chapter(as_read)
    real, made = P._worker_read, []

    def worker(chunk):
        out = []
        for row in real(chunk):
            if row[0] == at:
                made.append(at)
                row = (at, [], row[2], error, False, -1.0)
            out.append(row)
        return out

    class Pool(ThreadPoolExecutor):          # the helpers' work, in this process
        def __init__(self, max_workers, mp_context, initializer, initargs):
            P._wdoc = pymupdf.open(*initargs)
            super().__init__(1)
    monkeypatch.setattr(P, "_worker_read", worker)
    monkeypatch.setattr(P, "ProcessPoolExecutor", Pool)
    monkeypatch.setattr(P, "ALLOW_PROCESSES", True)
    monkeypatch.setattr(P, "PROCESS_MIN", 1)
    monkeypatch.setattr(P, "SLOW_RENDER", 0)
    plan = analyze(scan)
    assert made, "no helper read the page"
    assert plan.unread == [] and _starts(plan) == as_read
    assert not any("Windows text recognition" in n or "could not be read" in n for n in plan.notes)


def test_he_is_told_which_pages_were_not_read(make_backend, scan, monkeypatch):
    at = 9
    Failing(monkeypatch, [at], times=99)
    b = make_backend()
    said = []
    b.message.connect(said.append)
    (e,) = b.add_paths([scan])
    assert wait_until(lambda: ready(b, e), timeout=90) and e.plan.unread == [at]
    assert any(f"Page {at} of" in m and "could not be read" in m and "under Questions" in m and "“Find chapters again” (F5)" in m for m in said), said
    assert "1 page not read" in b._books.rows[0]["pagesText"]
