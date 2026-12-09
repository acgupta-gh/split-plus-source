"""2.4 stage 6: compression of every exported file (export.compress).

His choices (9 Dec 2026): Off, "Smaller (identical)" (storage tidied; every page
must render to the same pixels and give the same text, else the file is written
uncompressed) and "Much smaller (looks identical)" (pictures of picture pages
saved again as high-quality JPEG, page by page under a look check; text never
touched). New default: Lossless + Smaller (identical); an old settings file with
the old default High Crisp moves once.

Every test PDF is made here inside tmp_path; none of his books are used.
"""
import json
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")     # nothing on his screen
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")

import cv2
import numpy as np
import pymupdf
import pytest

from splitplus.export import ExportOptions, Preset, export_book
from splitplus.export import compress, textlayer
from splitplus.export.options import Compression
from splitplus.fingerprint import fingerprint, sha256_file
from splitplus.models import BookMode, BookPlan, Section, SectionKind
from splitplus.ui.settings import SETTINGS_VERSION, Settings

OFF = Compression.OFF
SAME = Compression.IDENTICAL
LOOKS = Compression.LOOKS_IDENTICAL


# ----------------------------------------------------------------- helpers

def _png(w: int, h: int, seed: int, smooth: bool = True) -> bytes:
    rng = np.random.default_rng(seed)
    if smooth:      # scan-like: gradient, printed-looking bars, light soft grain
        y, x = np.mgrid[0:h, 0:w]
        img = ((x * 0.1 + y * 0.15) % 200 + 40).astype(np.int16)
        for k in range(60, h - 60, 40):
            img[k:k + 6, 60:w - 60] = 20               # "lines of print"
        img = np.clip(img + rng.integers(-3, 3, (h, w)), 0, 255).astype(np.uint8)
        img = cv2.GaussianBlur(img, (3, 3), 0.8)
        img = np.dstack([img, img // 2 + 60, 255 - img])
    else:           # incompressible
        img = rng.integers(0, 256, (h, w, 3), dtype=np.uint8)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def plan_for(pdf: Path, sections) -> BookPlan:
    with pymupdf.open(pdf) as d:
        n = d.page_count
    return BookPlan(str(pdf), fingerprint(pdf), n, BookMode.TEXTBOOK, list(sections), [])


def one_chapter(pdf: Path) -> BookPlan:
    with pymupdf.open(pdf) as d:
        n = d.page_count
    return plan_for(pdf, [Section(1, n, SectionKind.CHAPTER, "All", "1")])


def dup_book(path: Path, n: int, smooth: bool = True, size=(500, 650)) -> Path:
    """n text pages, each carrying its OWN copy of the same picture (a book
    joined from single pages does this): the tidy merges the copies."""
    png = _png(size[0], size[1], 1, smooth)
    out = pymupdf.open()
    for i in range(1, n + 1):
        one = pymupdf.open()
        pg = one.new_page(width=612, height=792)
        pg.insert_image(pymupdf.Rect(72, 150, 540, 700), stream=png)
        pg.insert_text((72, 72), f"PAGE {i}", fontsize=20)
        out.insert_pdf(one)
        one.close()
    out.save(str(path), garbage=3, deflate=True)   # garbage 3 does not merge streams
    out.close()
    return path


def mixed_book(path: Path) -> Path:
    """1 text; 2 scan (lossless picture); 3 scan + invisible OCR text, picture
    of another size; 4 picture with VISIBLE text on it; 5 text."""
    d = pymupdf.open()
    p = d.new_page(width=612, height=792)
    p.insert_text((72, 72), "PAGE 1 plain text", fontsize=20)
    p = d.new_page(width=612, height=792)
    p.insert_image(p.rect, stream=_png(850, 1100, 2))
    p = d.new_page(width=612, height=792)
    p.insert_image(p.rect, stream=_png(800, 1040, 3))
    textlayer.add_invisible_text(p, [textlayer.Word("Hidden", 0.1, 0.1, 0.3, 0.14)])
    p = d.new_page(width=612, height=792)
    p.insert_image(p.rect, stream=_png(850, 1100, 4))
    p.insert_text((72, 72), "PAGE 4 printed over a picture", fontsize=20)
    p = d.new_page(width=612, height=792)
    p.insert_text((72, 72), "PAGE 5 plain text", fontsize=20)
    d.save(str(path), garbage=3, deflate=True)
    d.close()
    return path


def opts(compression: Compression, **kw) -> ExportOptions:
    return ExportOptions(preset=Preset.LOSSLESS, compression=compression, index_file=False, **kw)


def renders(pdf: Path, dpi: int = 100) -> list[bytes]:
    with pymupdf.open(pdf) as d:
        return [p.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False).samples for p in d]


def texts(pdf: Path) -> list[str]:
    with pymupdf.open(pdf) as d:
        return [p.get_text() for p in d]


def img_filter(pdf: Path, page: int) -> str:
    with pymupdf.open(pdf) as d:
        return d[page - 1].get_images(full=True)[0][8]


# ----------------------------------------------------------------- (a) identical

def test_identical_shrinks_and_every_page_is_the_same(tmp_path):
    pdf = dup_book(tmp_path / "Dup.pdf", 6)
    plan = one_chapter(pdf)
    r_off = export_book(plan, pdf, tmp_path / "off", opts(OFF))
    r_same = export_book(plan, pdf, tmp_path / "same", opts(SAME))
    assert r_off.ok and r_same.ok, (r_off.message, r_same.message)
    a, b = r_off.files[0], r_same.files[0]
    assert b.size_bytes < 0.5 * a.size_bytes                  # six copies of the picture became one
    assert b"/ObjStm" in b.path.read_bytes() and b"/ObjStm" not in a.path.read_bytes()
    assert renders(b.path) == renders(a.path) and texts(b.path) == texts(a.path)
    assert renders(b.path, 150) == renders(a.path, 150)
    # what the manifest records is what is on disk
    assert b.size_bytes == b.path.stat().st_size and b.sha256 == sha256_file(b.path)


def shared_list_book(path: Path, n: int) -> Path:
    """Every page's resource list names ALL the book's pictures; each page draws
    only its own (some real books are made like this)."""
    d = pymupdf.open()
    xrefs = []
    for i in range(n):
        p = d.new_page(width=612, height=792)
        xrefs.append(p.insert_image(p.rect, stream=_png(600, 780, 20 + i)))
    res = d.get_new_xref()
    d.update_object(res, "<< /XObject << " + " ".join(f"/Im{i} {x} 0 R" for i, x in enumerate(xrefs)) + " >> >>")
    for i in range(n):
        c = d.get_new_xref()
        d.update_object(c, "<<>>")
        d.update_stream(c, f"q 612 0 0 792 0 0 cm /Im{i} Do Q".encode())
        d.xref_set_key(d[i].xref, "Contents", f"{c} 0 R")
        d.xref_set_key(d[i].xref, "Resources", f"{res} 0 R")
    d.save(str(path), garbage=3, deflate=True)
    d.close()
    return path


def test_pictures_a_page_lists_but_never_draws_are_left_out(tmp_path):
    pdf = shared_list_book(tmp_path / "Shared.pdf", 6)
    plan = plan_for(pdf, [Section(1, 3, SectionKind.CHAPTER, "One", "1"),
                          Section(4, 6, SectionKind.CHAPTER, "Two", "2")])
    r_off = export_book(plan, pdf, tmp_path / "off", opts(OFF))
    r_same = export_book(plan, pdf, tmp_path / "same", opts(SAME))
    r_looks = export_book(plan, pdf, tmp_path / "looks", opts(LOOKS))
    assert r_off.ok and r_same.ok and r_looks.ok
    for a, b, c in zip(r_off.files, r_same.files, r_looks.files):
        assert b.size_bytes < 0.6 * a.size_bytes                 # the other chapter's pictures are gone
        assert renders(b.path) == renders(a.path) and texts(b.path) == texts(a.path)
        assert c.size_bytes < 0.6 * b.size_bytes                 # and each drawn picture re-saved
        assert all(img_filter(c.path, k) == "DCTDecode" for k in (1, 2, 3))


def test_tiny_gain_is_not_worth_it_file_kept_as_it_was(tmp_path):
    with pymupdf.open() as d:
        d.new_page().insert_image(pymupdf.Rect(0, 0, 400, 400), stream=_png(400, 400, 9, smooth=False))
        plain = d.tobytes(garbage=4, deflate=True, use_objstms=1)   # already tidy
    out = compress.shrink(plain, SAME)
    assert out.data is None and "less than" in out.reason


# ----------------------------------------------------------------- (b) a difference keeps the plain file

def _tidy_that_draws(doc):
    doc[1].draw_rect(pymupdf.Rect(100, 100, 300, 300), color=(0, 0, 0), fill=(0, 0, 0))
    return doc.tobytes(**compress.TIDY)


def _tidy_that_adds_hidden_text(doc):
    doc[2].insert_text((100, 400), "NOT IN THE BOOK", fontsize=12, render_mode=3)  # invisible
    return doc.tobytes(**compress.TIDY)


@pytest.mark.parametrize("bad_tidy", [_tidy_that_draws, _tidy_that_adds_hidden_text])
def test_a_page_that_differs_makes_the_exporter_keep_the_uncompressed_file(tmp_path, monkeypatch, bad_tidy):
    pdf = dup_book(tmp_path / "Dup.pdf", 4)
    plan = one_chapter(pdf)
    r_off = export_book(plan, pdf, tmp_path / "off", opts(OFF))
    monkeypatch.setattr(compress, "_tidy", bad_tidy)
    r = export_book(plan, pdf, tmp_path / "same", opts(SAME))
    assert r.ok, r.message
    f = r.files[0]
    data = f.path.read_bytes()
    assert b"/ObjStm" not in data                            # the uncompressed file, not the tidied one
    assert renders(f.path) == renders(r_off.files[0].path)
    assert texts(f.path) == texts(r_off.files[0].path)
    assert f.size_bytes == len(data) and f.sha256 == sha256_file(f.path)
    assert not list((tmp_path / "same").rglob("~splitplus-*"))


def test_cancel_during_the_page_check_leaves_nothing_half_written(tmp_path):
    pdf = dup_book(tmp_path / "Dup.pdf", 6)
    polls = {"n": 0}

    def cancel():
        polls["n"] += 1
        return polls["n"] > 9      # 6 page polls, 1 before saving, then inside the check

    r = export_book(one_chapter(pdf), pdf, tmp_path / "o", opts(SAME), cancel=cancel)
    assert r.cancelled and r.files == []
    assert not [p for p in (tmp_path / "o").rglob("*") if p.is_file()]


# ----------------------------------------------------------------- (c) looks identical

def test_looks_identical_resaves_scans_and_never_touches_text_pages(tmp_path):
    pdf = mixed_book(tmp_path / "Mixed.pdf")
    plan = one_chapter(pdf)
    r_off = export_book(plan, pdf, tmp_path / "off", opts(OFF))
    r = export_book(plan, pdf, tmp_path / "looks", opts(LOOKS))
    assert r_off.ok and r.ok, r.message
    a, b = r_off.files[0].path, r.files[0].path
    assert r.files[0].size_bytes < 0.6 * r_off.files[0].size_bytes
    assert img_filter(b, 2) == "DCTDecode" and img_filter(b, 3) == "DCTDecode"
    assert img_filter(b, 4) != "DCTDecode"                   # visible text on it: not a picture page
    assert texts(a) == texts(b) and "Hidden" in texts(b)[2]  # the OCR layer is kept exactly
    # the picture step leaves text pages exactly as they were (the tidy after it may rewrite
    # drawing instructions in standard form; its own check proves the pages unchanged)
    with pymupdf.open(a) as work:
        before = [work[i].read_contents() for i in range(work.page_count)]
        pics = [[work.xref_stream_raw(x[0]) for x in work[i].get_images(full=True)] for i in range(5)]
        changed = compress._resave_pictures(work, None, compress.Outcome(None, ""))
        assert changed == {1, 2}
        for i in (0, 3, 4):
            assert work[i].read_contents() == before[i]
            assert [work.xref_stream_raw(x[0]) for x in work[i].get_images(full=True)] == pics[i]
    with pymupdf.open(a) as da, pymupdf.open(b) as db:
        xa, xb = da[3].get_images(full=True)[0][0], db[3].get_images(full=True)[0][0]
        assert pymupdf.Pixmap(da, xa).samples == pymupdf.Pixmap(db, xb).samples
        for i in (1, 2):                                      # re-saved pictures look the same
            pa = da[i].get_pixmap(dpi=150, colorspace=pymupdf.csRGB, alpha=False)
            pb = db[i].get_pixmap(dpi=150, colorspace=pymupdf.csRGB, alpha=False)
            assert compress.looks_same(pa, pb)
    for i in (0, 3, 4):
        assert renders(a)[i] == renders(b)[i]


def test_a_resaved_picture_that_looks_different_keeps_its_own_picture(tmp_path, monkeypatch):
    pdf = mixed_book(tmp_path / "Mixed.pdf")
    plan = one_chapter(pdf)
    r_off = export_book(plan, pdf, tmp_path / "off", opts(OFF))
    plain = r_off.files[0].path.read_bytes()
    real = compress._encode

    def spoiling(arr):          # page 3's picture (1040 high) loses a block of print
        if arr.shape[0] == 1040:
            arr = arr.copy()
            arr[200:420, 100:500] = 255
        return real(arr)

    monkeypatch.setattr(compress, "_encode", spoiling)
    got = compress.shrink(plain, LOOKS)
    assert got.data is not None, got.reason
    assert (got.pictures_resaved, got.pages_kept) == (1, 1)
    with pymupdf.open(stream=plain, filetype="pdf") as before, \
            pymupdf.open(stream=got.data, filetype="pdf") as after:
        assert after[1].get_images(full=True)[0][8] == "DCTDecode"
        x0, x1 = before[2].get_images(full=True)[0][0], after[2].get_images(full=True)[0][0]
        assert after[2].get_images(full=True)[0][8] != "DCTDecode"
        assert pymupdf.Pixmap(before, x0).samples == pymupdf.Pixmap(after, x1).samples
    # and through the exporter: page 3 as in the book
    r = export_book(plan, pdf, tmp_path / "looks", opts(LOOKS))
    assert r.ok and renders(r.files[0].path)[2] == renders(r_off.files[0].path)[2]


def test_pictures_that_would_not_get_much_smaller_are_left_alone(tmp_path):
    d = pymupdf.open()
    img = np.full((1100, 850), 255, np.uint8)       # black and white
    img[100:900:30, 80:770] = 0
    ok, png = cv2.imencode(".png", img)
    d.new_page(width=612, height=792).insert_image(pymupdf.Rect(0, 0, 612, 792), stream=png.tobytes())
    rgb = cv2.imdecode(np.frombuffer(_png(850, 1100, 5), np.uint8), cv2.IMREAD_COLOR)
    ok, jpg = cv2.imencode(".jpg", rgb, [cv2.IMWRITE_JPEG_QUALITY, 70])   # a JPEG already
    d.new_page(width=612, height=792).insert_image(pymupdf.Rect(0, 0, 612, 792), stream=jpg.tobytes())
    grey = np.full((1100, 850), 250, np.uint8)      # 8-bit grey, flat: packs far better than a JPEG
    grey[100:900:30, 80:770] = 120
    ok, png2 = cv2.imencode(".png", grey)
    d.new_page(width=612, height=792).insert_image(pymupdf.Rect(0, 0, 612, 792), stream=png2.tobytes())
    plain = d.tobytes(garbage=3, deflate=True)
    assert compress.jpeg_quality(jpg.tobytes()) == 70
    with pymupdf.open(stream=plain, filetype="pdf") as doc:
        x = doc[2].get_images(full=True)[0]
        assert x[4] == 8 and compress._resave(doc, x[0]) is None
    out = compress.shrink(plain, LOOKS)
    assert out.pictures_resaved == 0 and out.pages_kept == 0 and out.not_smaller == 3


# ----------------------------------------------------------------- (d) defaults and the one-time move

def test_defaults_are_lossless_and_smaller_identical():
    o = ExportOptions()
    assert (o.preset, o.compression) == (Preset.LOSSLESS, Compression.IDENTICAL)
    assert o.to_dict()["compression"] == "identical" and o.problems() == []
    s = Settings()
    assert (s.preset, s.compression) == ("lossless", "identical")
    e = s.export_options()
    assert (e.preset, e.compression) == (Preset.LOSSLESS, Compression.IDENTICAL)
    assert ExportOptions(compression="squeeze").problems() == ["unknown compression 'squeeze'"]


def test_old_settings_with_high_crisp_move_once_then_his_choice_sticks(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"preset": "high_crisp", "max_mb": 10, "update_feed_url": "x"}),
                    encoding="utf-8")
    s = Settings.load(path)
    assert (s.preset, s.compression, s.max_mb) == ("lossless", "identical", 10.0)
    s.save(path)
    assert json.loads(path.read_text(encoding="utf-8"))["settings_version"] == SETTINGS_VERSION
    s.preset = "high_crisp"                   # he picks High Crisp again after 2.4
    s.save(path)
    assert Settings.load(path).preset == "high_crisp"
    assert Settings.load(path).export_options().preset == Preset.HIGH_CRISP


def test_old_settings_with_his_own_pick_keep_it(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"preset": "balanced"}), encoding="utf-8")
    assert Settings.load(path).preset == "balanced"
    path.write_text(json.dumps({"preset": "lossless", "compression": "nonsense"}), encoding="utf-8")
    assert Settings.load(path).compression == "identical"


def _find(item, name):
    for c in item.childItems():
        if c.objectName() == name:
            return c
        hit = _find(c, name)
        if hit is not None:
            return hit
    return None


def test_output_tab_offers_the_three_compression_choices(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    from PySide6.QtCore import QObject
    from PySide6.QtTest import QTest

    from splitplus.ui.app import create_app, create_engine
    from splitplus.ui.mock import build_mock_books, build_mock_library
    from splitplus.ui.models import Backend

    app = create_app(["test"])
    path = tmp_path / "settings.json"
    b = Backend(build_mock_books(), demo=True, library=build_mock_library(), settings_path=path,
                check_updates=False, folder_opener=lambda folder: None)
    engine, _ = create_engine(app, backend=b)
    try:
        win = engine.rootObjects()[0]
        win.findChild(QObject, "ribbon").setProperty("current", 3)     # the Output tab
        QTest.qWait(50)
        combo = _find(win.contentItem(), "compression")
        assert combo is not None
        assert b.compressionOptions == ["Off", "Smaller (identical)", "Much smaller (looks identical)"]
        assert b.compressionIndex == 1 and combo.property("currentIndex") == 1
        assert b.presetOptions[b.presetIndex] == "Lossless"
        b.setCompression(2)
        QTest.qWait(30)
        assert combo.property("currentIndex") == 2 and "Text is never touched" in b.compressionMeaning
        assert Settings.load(path).export_options().compression == Compression.LOOKS_IDENTICAL
    finally:
        b.shutdown()


# ----------------------------------------------------------------- (e) the size cap with compression on

@pytest.mark.parametrize("mode", [SAME, LOOKS])
def test_size_cap_holds_and_measures_the_written_file(tmp_path, mode):
    # ~360 KB of incompressible picture a page, each page its own copy: the cap
    # packs 2 pages a file, and the tidy then merges each file's two copies
    pdf = dup_book(tmp_path / "Dup.pdf", 10, smooth=False, size=(300, 400))
    plan = one_chapter(pdf)
    r_off = export_book(plan, pdf, tmp_path / "off", opts(OFF, max_mb=1))
    r = export_book(plan, pdf, tmp_path / "o", opts(mode, max_mb=1))
    assert r.ok and r_off.ok, r.message
    assert len(r.files) > 1
    got = []
    for f in r.files:
        assert f.size_bytes == f.path.stat().st_size and f.sha256 == sha256_file(f.path)
        assert f.size_bytes <= 1024 * 1024
        got += [int(t.split("PAGE ")[1].split()[0]) for t in texts(f.path)]
    assert got == list(range(1, 11))
    assert sum(f.size_bytes for f in r.files) < 0.7 * sum(f.size_bytes for f in r_off.files)


def test_a_failure_inside_compression_writes_the_plain_file(tmp_path, monkeypatch):
    """Review 9 Dec (F4): making a file smaller is a bonus. An error inside it (a PyMuPDF
    error, out of memory) writes the uncompressed file; the export does not fail."""
    pdf = dup_book(tmp_path / "Dup.pdf", 4)
    plan = one_chapter(pdf)
    r_off = export_book(plan, pdf, tmp_path / "off", opts(OFF))

    def broken(*a, **k):
        raise MemoryError("no room")
    monkeypatch.setattr(compress, "shrink", broken)
    r = export_book(plan, pdf, tmp_path / "same", opts(SAME))
    assert r.ok, r.message
    a, b = r_off.files[0], r.files[0]
    assert b.size_bytes == a.size_bytes and renders(b.path) == renders(a.path)


# ----------------------------------------------------------------- (f) review: no ink may vanish; speed

PAPER = 235


def _scan(dots=(), touching=(), seed=7, rows=True) -> np.ndarray:
    """A 300 dpi scan-like page picture (1275 x 1650 px = 4.25 x 5.5 in): paper with
    soft grain, rows of short printed strokes (kept clear of the dots), and square
    dots (x, y, size in px). `touching`: a dot (x, y, size) glued to the foot of a
    digit-like bar, as a decimal point printed tight against a figure."""
    rng = np.random.default_rng(seed)
    h, w = 1650, 1275
    img = np.full((h, w), PAPER, np.int16) + rng.integers(-3, 4, (h, w))
    keep_clear = [(d[0], d[1]) for d in (*dots, *touching)]
    if rows:
        for y in range(120, h - 120, 55):
            x = 90
            while x < w - 120:
                n = int(rng.integers(8, 28))
                if all(abs(x - cx) > 60 or abs(y - cy) > 60 for cx, cy in keep_clear):
                    img[y:y + 22, x:x + n] = 30           # a "word"
                x += n + int(rng.integers(10, 20))
    for x, y, s, *v in dots:
        img[y:y + s, x:x + s] = v[0] if v else 25
    for x, y, s in touching:
        img[y - 30:y + s, x - 7:x - 1] = 25               # the digit's stroke, the dot glued to its foot
        img[y:y + s, x - 1:x + s] = 25
    img = cv2.GaussianBlur(np.clip(img, 0, 255).astype(np.uint8), (3, 3), 0.7)
    return np.dstack([img, img, img])


def _scan_pdf(img: np.ndarray) -> bytes:
    ok, png = cv2.imencode(".png", img)
    assert ok
    d = pymupdf.open()
    p = d.new_page(width=306, height=396)
    p.insert_image(p.rect, stream=png.tobytes())
    data = d.tobytes(garbage=3, deflate=True)
    d.close()
    return data


def _erase(img: np.ndarray, x: int, y: int, s: int) -> np.ndarray:
    out = img.copy()
    out[y - 2:y + s + 2, x - 2:x + s + 2] = PAPER
    return out


DOT = (640, 820)


@pytest.mark.parametrize("size,ink", [(3, 25), (4, 25), (4, 160)])   # 4 px at 300 dpi = the reviewer's
def test_a_lost_decimal_point_is_caught_though_the_page_looks_the_same(size, ink):   # 2x2 at 150; 160 = faint
    """Review F3: a lost dot moved the 150 dpi look numbers too little to notice."""
    x, y = DOT
    with_dot = _scan(dots=[(x, y, size, ink)])
    a = _scan_pdf(with_dot)
    b = _scan_pdf(_erase(with_dot, x, y, size))
    with pymupdf.open(stream=a, filetype="pdf") as da, pymupdf.open(stream=b, filetype="pdf") as db:
        assert compress.looks_same(compress._render(da[0], compress.CHECK_DPI),
                                   compress._render(db[0], compress.CHECK_DPI))     # the old check misses it
        assert compress.ink_lost(compress._render(da[0], compress.INK_DPI),
                                 compress._render(db[0], compress.INK_DPI)) == 1
        assert "ink" in (compress.verify(da, db, {0}) or "")                      # and the final check


def test_a_lost_dot_touching_a_figure_is_caught():
    x, y = DOT
    img = _scan(touching=[(x, y, 4)])
    gone = img.copy()
    gone[y:y + 4, x:x + 6] = PAPER                       # only the dot; the figure's stroke stays
    with pymupdf.open(stream=_scan_pdf(img), filetype="pdf") as da, \
            pymupdf.open(stream=_scan_pdf(gone), filetype="pdf") as db:
        assert compress.ink_lost(compress._render(da[0], compress.INK_DPI),
                                 compress._render(db[0], compress.INK_DPI)) == 1


@pytest.mark.parametrize("size", [3, 4])
def test_a_resave_that_drops_a_dot_keeps_the_pages_own_picture(monkeypatch, size):
    x, y = DOT
    plain = _scan_pdf(_scan(dots=[(x, y, size)]))
    real = compress._encode

    def dropping(arr):          # a lossy step that smooths a lone dot away
        return real(_erase(arr, x, y, size))
    monkeypatch.setattr(compress, "_encode", dropping)
    got = compress.shrink(plain, LOOKS)
    assert (got.pictures_resaved, got.pages_kept) == (0, 1), got.reason
    out = got.data or plain
    with pymupdf.open(stream=plain, filetype="pdf") as da, pymupdf.open(stream=out, filetype="pdf") as db:
        assert db[0].get_images(full=True)[0][8] != "DCTDecode"
        assert compress.ink_lost(compress._render(da[0], compress.INK_DPI),
                                 compress._render(db[0], compress.INK_DPI)) == 0


def test_ordinary_jpeg_noise_passes_and_every_dot_survives():
    """The control: dozens of decimal points and rows of print, really re-saved."""
    rng = np.random.default_rng(3)
    dots = [(int(rng.integers(150, 1100)), int(rng.integers(150, 1500)), int(rng.choice([3, 4, 5])))
            for _ in range(40)]
    plain = _scan_pdf(_scan(dots=dots, touching=[(300, 400, 4), (900, 1200, 3)]))
    got = compress.shrink(plain, LOOKS)
    assert got.data is not None, got.reason
    assert (got.pictures_resaved, got.pages_kept) == (1, 0), got.reason
    assert len(got.data) < 0.8 * len(plain)
    with pymupdf.open(stream=plain, filetype="pdf") as da, pymupdf.open(stream=got.data, filetype="pdf") as db:
        assert db[0].get_images(full=True)[0][8] == "DCTDecode"
        assert compress.ink_lost(compress._render(da[0], compress.INK_DPI),
                                 compress._render(db[0], compress.INK_DPI)) == 0


def test_pictures_are_resaved_on_the_tidied_file(tmp_path, monkeypatch):
    """Speed (review, 9 Dec): finding what a page draws reads every picture its list
    names. On a book whose pages name all its pictures that cost ~4 s a page, so
    the re-save works on the tidied file, where each page names only its own."""
    pdf = shared_list_book(tmp_path / "Shared.pdf", 5)
    with pymupdf.open(pdf) as d:
        assert all(len(p.get_images()) == 5 for p in d)
        plain = d.tobytes()
    seen = []
    real = compress._resave_pictures

    def watching(doc, step, out):
        seen.extend(len(p.get_images()) for p in doc)
        return real(doc, step, out)
    monkeypatch.setattr(compress, "_resave_pictures", watching)
    got = compress.shrink(plain, LOOKS)
    assert seen == [1] * 5
    assert got.pictures_resaved == 5 and got.data is not None


@pytest.mark.parametrize("change", ["shift", "soften"])
def test_ink_check_allows_a_pixel_of_shift_and_softened_edges(change):
    """Printed marks that are still there must pass: moved by a pixel, or with
    their pale edges softened (what a re-save does to them)."""
    rng = np.random.default_rng(5)
    dots = [(int(rng.integers(150, 1100)), int(rng.integers(150, 1500)), int(rng.choice([3, 4, 5])))
            for _ in range(40)]
    img = _scan(dots=dots, touching=[(300, 400, 4)])
    moved = np.roll(img, 1, axis=(0, 1)) if change == "shift" else cv2.GaussianBlur(img, (5, 5), 0.8)
    with pymupdf.open(stream=_scan_pdf(img), filetype="pdf") as da, \
            pymupdf.open(stream=_scan_pdf(moved), filetype="pdf") as db:
        assert compress.ink_lost(compress._render(da[0], compress.INK_DPI),
                                 compress._render(db[0], compress.INK_DPI)) == 0


def test_a_resave_that_greys_the_paper_keeps_the_pages_own_picture(monkeypatch):
    """The look check, on its own: no ink is lost, but a patch of paper went grey."""
    plain = _scan_pdf(_scan())
    real = compress._encode

    def greying(arr):
        arr = arr.copy()
        arr[500:900, 300:900] = (arr[500:900, 300:900].astype(np.int16) - 40).clip(0, 255).astype(np.uint8)
        return real(arr)
    monkeypatch.setattr(compress, "_encode", greying)
    got = compress.shrink(plain, LOOKS)
    assert (got.pictures_resaved, got.pages_kept) == (0, 1), got.reason


def _pix(grey: np.ndarray) -> pymupdf.Pixmap:
    rgb = np.ascontiguousarray(np.dstack([grey, grey, grey]))
    return pymupdf.Pixmap(pymupdf.csRGB, grey.shape[1], grey.shape[0], rgb.tobytes(), 0)


def test_a_pale_edge_that_fades_on_a_mark_still_there_is_not_lost_ink():
    """Measured on a real colour scan: a re-save paled two edge pixels of a printed
    word (darkest 223 deep). The word is there; only a dark part going counts."""
    a = np.full((200, 200), PAPER, np.uint8)
    a[100:111, 100:111] = 25                 # a printed stroke
    a[104:106, 111:119] = 180                # its pale tail (55 deep)
    b = a.copy()
    b[104:106, 114:119] = 215                # the tail's tip pales
    assert compress.ink_lost(_pix(a), _pix(b)) == 0
    b[100:111, 100:111] = PAPER              # the stroke itself goes: lost
    assert compress.ink_lost(_pix(a), _pix(b)) == 1
