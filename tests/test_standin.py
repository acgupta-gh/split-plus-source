"""Checking a smaller file without unpacking every scan (export.standin, 19 Dec 2026).

A 408-page scan took 8 minutes to export, 98% of it drawing every page of every file twice.
Pictures that are the same bytes in both files are now drawn as light stand-ins. What matters
here: every fault the full drawing caught is still caught, also under a second layer (the first
draft hid the paper layer behind the print layer), and the files are the same as before."""
import pymupdf
import pytest

from splitplus.export import compress, standin
from splitplus.export.options import Compression
from tests.test_compress import _png


@pytest.fixture(autouse=True)
def _small_pictures_too(monkeypatch):
    """The made-up pictures here are small; a real scan is 20 times this limit."""
    monkeypatch.setattr(standin, "WORTH_IT", 1)


def test_little_pictures_are_drawn_as_they_are():
    """Two books of thousands of little pictures: changing them took minutes a file, drawing them
    seconds (22 Dec 2026)."""
    standin.WORTH_IT = 250_000          # put back by the fixture
    doc = pymupdf.open()
    pg = doc.new_page()
    for k, side in enumerate((60, 400, 600)):
        pix = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, side, side), False)
        pix.clear_with(40 + 60 * k)
        pg.insert_image((20, 20 + 200 * k, 200, 200 + 200 * k), pixmap=pix)
    data = doc.tobytes(garbage=3, deflate=True)
    a, b = (pymupdf.open(stream=data) for _ in range(2))
    assert standin.stand_in(a, b) == 1



def _scan(pages=3) -> bytes:
    """Pages as scanners save them: paper, and the print over it through a mask; page 3 also
    has text and a stencil."""
    d = pymupdf.open()
    for n in range(pages):
        p = d.new_page(width=420, height=595)
        p.insert_image(p.rect, stream=_png(210, 297, 10 + n))
        mask = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 210, 297), False)
        mask.clear_with(0)
        mask.set_rect(pymupdf.IRect(40, 40 + 10 * n, 170, 120), (255,))      # the print shows only here
        p.insert_image(p.rect, stream=_png(210, 297, 50 + n), mask=mask.tobytes("png"))
    d.set_oc(_layers(d, 1)[0] if pages > 1 else _layers(d, 0)[0], d.add_ocg("Paper", on=True))
    d[-1].insert_text((60, 400), "Printed words")
    return d.tobytes(garbage=3, deflate=True)           # as the exporter saves


def _open(data):
    return pymupdf.open(stream=data, filetype="pdf")


def _content(d, page, change):
    x = d[page].get_contents()[0]
    d.update_stream(x, change(d.xref_stream(x)))


def _layers(d, page):
    """(paper, print) picture numbers of the page."""
    got = d[page].get_images(full=True)
    return next(i[0] for i in got if not i[1]), next(i[0] for i in got if i[1])


def _moved(d):
    _content(d, 1, lambda s: b"1 0 0 1 2 0 cm\n" + s)


def _upside_down(d):
    _content(d, 1, lambda s: b"-1 0 0 -1 420 595 cm\n" + s)


def _clipped(d):
    _content(d, 1, lambda s: b"0 0 420 500 re W n\n" + s)


def _gone(d):
    _content(d, 1, lambda s: b" ")


def _another_pages_paper(d):
    d.xref_copy(_layers(d, 2)[0], _layers(d, 1)[0])


def _another_pages_print(d):
    d.xref_copy(_layers(d, 2)[1], _layers(d, 1)[1])


def _other_mask(d):
    a, b = (d.xref_get_key(_layers(d, n)[1], "SMask")[1] for n in (2, 1))
    d.xref_copy(int(a.split()[0]), int(b.split()[0]))


def _other_colours(d):
    d.xref_set_key(_layers(d, 1)[0], "Decode", "[1 0 1 0 1 0]")


def _ink_under_the_print(d):
    """A mark on the paper layer, below where the print layer is."""
    got = d[1].get_contents()
    assert len(got) == 2                                # the paper is drawn, then the print
    d.update_stream(got[1], b"q 0 g 20 20 8 8 re f Q\n" + d.xref_stream(got[1]))


def _layer_switched_off(d):
    d.set_layer(-1, off=[int(d.xref_get_key(_layers(d, 1)[0], "OC")[1].split()[0])])


FAULTS = [_moved, _upside_down, _clipped, _gone, _another_pages_paper, _another_pages_print, _other_mask,
          _other_colours, _ink_under_the_print, _layer_switched_off]


@pytest.mark.parametrize("fault", FAULTS, ids=lambda f: f.__name__.strip("_"))
def test_every_fault_is_still_caught(fault):
    plain = _scan()
    bad = _open(plain)
    fault(bad)
    bad = bad.tobytes()
    assert "page 2" in (compress.verify(_open(plain), _open(bad), set()) or ""), "the fault does not show at all"
    light = _open(plain), _open(bad)
    assert standin.stand_in(*light) >= 6                # of the 9 pictures
    a, b = (compress._render(d[1], compress.VERIFY_DPI).samples for d in light)
    assert a != b, "the stand-ins hid it"
    assert "page 2" in (compress.verify(_open(plain), _open(bad), set(), None, light) or "")


def test_the_same_file_is_proved_without_drawing_one_real_picture(monkeypatch):
    plain, drawn = _scan(), []
    real = compress._render
    monkeypatch.setattr(compress, "_render", lambda page, dpi: (drawn.append(page.parent), real(page, dpi))[1])
    given = []
    put = standin.stand_in
    monkeypatch.setattr(standin, "stand_in", lambda a, b: (given.extend([a, b]), put(a, b))[1])
    monkeypatch.setattr(compress, "MIN_GAIN", -1.0)
    got = compress.shrink(plain, Compression.IDENTICAL)
    assert got.data is not None, got.reason
    assert len(drawn) == 6 and {d._graft_id for d in drawn} <= {g._graft_id for g in given}
    assert [i[2:4] for p in _open(got.data) for i in p.get_images()] == [i[2:4] for p in _open(plain)
                                                                       for i in p.get_images()]   # the file has the real ones


def test_a_page_the_stand_ins_cannot_settle_is_drawn_in_full(monkeypatch):
    """They may only say "the same": a difference is judged on the real pictures."""
    plain = _scan()
    light = _open(plain), _open(plain)
    assert standin.stand_in(*light) == 9
    _moved(light[1])                                    # the light copy differs, the file does not
    assert compress.verify(_open(plain), _open(plain), set(), None, light) is None


def test_when_there_can_be_no_stand_ins_the_old_check_runs(monkeypatch):
    def broken(a, b):
        raise RuntimeError("unreadable object")
    monkeypatch.setattr(standin, "stand_in", broken)
    monkeypatch.setattr(compress, "MIN_GAIN", -1.0)
    assert compress.shrink(_scan(), Compression.IDENTICAL).data is not None
    real = compress._tidy

    def spoiled(doc):
        _moved(doc)
        return real(doc)
    monkeypatch.setattr(compress, "_tidy", spoiled)
    assert "page 2" in compress.shrink(_scan(), Compression.IDENTICAL).reason


def test_a_stencil_keeps_its_own_picture():
    d = _open(_scan(1))
    x = d.get_new_xref()
    d.update_object(x, "<</Type/XObject/Subtype/Image/Width 8/Height 8/BitsPerComponent 1/ImageMask true>>")
    d.update_stream(x, b"\xaa\x55" * 4, new=True)
    data = d.tobytes()
    a, b = _open(data), _open(data)
    assert standin.stand_in(a, b)
    assert [a.xref_stream(k) for k in range(1, a.xref_length())
            if a.xref_is_stream(k) and a.xref_get_key(k, "ImageMask")[1] == "true"] == [b"\xaa\x55" * 4]
