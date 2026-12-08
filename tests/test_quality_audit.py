"""Scan audit: printed page numbers (missing / duplicate / wrong-order pages),
bad-scan flags and the rescan list, on generated picture-only books.

Each page is real text rendered by PyMuPDF to a 150-dpi picture, so the
page numbers are read by Windows OCR exactly as on a scanned book. Every page
gets different text (duplicates must be found from the picture, not from
the generator). Also the three faults found by review: a short line of real
content is never dropped as blank, a password-protected PDF gives one note,
and a page that crashes its checker is never retried in the app's process.
"""
import json
import random

import cv2
import numpy as np
import pymupdf
import pytest

from splitplus.models import FixKind
from splitplus.quality import inspect_book, write_rescan_list
from splitplus.quality import numbers as N
from splitplus.quality.page import ocr_available
from splitplus.quality.scan import number_token, roman_value

A4 = pymupdf.paper_rect("a4")
DPI = 150

needs_ocr = pytest.mark.skipif(not ocr_available(), reason="Windows OCR not available on this PC")

WORDS = ("ledger journal capital asset liability debit credit balance account cash bank trial "
         "profit loss depreciation machinery goods purchase sale return discount interest drawing "
         "expense revenue income statement creditor debtor partner firm closing opening stock "
         "entry voucher posting record business transaction amount payment receipt rent wages").split()


def page_text(seed: int, n_words: int = 330) -> str:
    rng = random.Random(seed)
    out = []
    for i in range(n_words):
        w = rng.choice(WORDS)
        out.append(w.capitalize() if i % 11 == 0 else w)
        if i % 11 == 10:
            out[-1] += "."
    return " ".join(out)


def picture(seed: int, number: str | None = None, where: str = "top", heading: str | None = None,
            body: bool = True) -> np.ndarray:
    doc = pymupdf.open()
    page = doc.new_page(width=A4.width, height=A4.height)
    if number:
        y = 42 if where == "top" else A4.height - 32
        page.insert_text((A4.width / 2 - 14, y), number, fontsize=12, fontname="tiro")
    top = 70
    if heading:
        page.insert_text((80, 160), heading, fontsize=26, fontname="tibo")
        top = 220
    if body:
        page.insert_textbox(pymupdf.Rect(60, top, A4.width - 60, A4.height - 60), page_text(seed),
                            fontsize=11, fontname="tiro", lineheight=1.3)
    pix = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).copy()


def rescanned(img: np.ndarray) -> np.ndarray:
    """The same page scanned again: sits a little differently, a little darker."""
    out = np.roll(np.roll(img, 6, axis=0), -4, axis=1)
    return np.clip(out.astype(np.int16) - 8, 0, 255).astype(np.uint8)


def picture_pdf(path, pictures) -> str:
    doc = pymupdf.open()
    for img in pictures:
        h, w = img.shape[:2]
        page = doc.new_page(width=w / DPI * 72, height=h / DPI * 72)
        ok, png = cv2.imencode(".png", img)
        page.insert_image(page.rect, stream=png.tobytes())
    doc.save(str(path))
    return str(path)


# ------------------------------------------------------------- pure parts

@pytest.mark.parametrize("raw,want", [
    ("( 68)", ("a", 68)), ("(68)", ("a", 68)), ("- 68 -", ("a", 68)), ("68.", ("a", 68)),
    ("15.30", ("c15", 30)), ("xii", ("r", 12)), ("IV", ("r", 4)),
    ("Q.18", None), ("2025-26", None), ("Ans.", None), ("iiii", None), ("0", None),
])
def test_number_token(raw, want):
    assert number_token(raw) == want


def test_roman_values():
    assert [roman_value(t) for t in ("i", "iv", "ix", "xiv", "xl", "lxxx", "vv", "")] == [1, 4, 9, 14, 40, 80, 0, 0]


def test_fit_outvotes_misreads_and_finds_the_jump():
    reads = {p: [["a", p + 10, "TC"]] for p in range(1, 41)}
    reads[7] = [["a", 87, "TC"]]                     # misread: ignored
    reads[12] = [["a", 2, "TL"], ["a", 22, "TC"]]   # a question number on the left: ignored
    for p in range(25, 41):                           # two printed pages missing after PDF 24
        reads[p] = [["a", p + 12, "TC"]]
    del reads[30]                                     # an unnumbered page: costs nothing
    num = N.fit(reads)
    assert num.keys == ["TC"]
    assert num.labels[7] == "17" and num.labels[30] == "42"
    f = N.findings(num, lambda p, q: False)
    assert [(x.what, x.printed) for x in f] == [("missing", "35-36")]
    assert "between PDF pages 24 and 25" in f[0].text


def test_fit_chapter_page_numbers_restart_without_alarm():
    reads = {}
    for p in range(1, 21):
        reads[p] = [["c3", p, "TL" if p % 2 == 0 else "TR"]]
    for p in range(21, 41):
        reads[p] = [["c4", p - 20, "TL" if p % 2 == 0 else "TR"]]
    num = N.fit(reads)
    assert num.labels[5] == "3.5" and num.labels[21] == "4.1"
    assert N.findings(num, lambda p, q: False) == []


# ------------------------------------------------------------- generated books

@pytest.fixture(scope="module")
def numbered_book(tmp_path_factory):
    """PDF 1-4 roman front matter (vii)-(x) in the footer; 5 unnumbered chapter opener (printed 1);
    then printed 2-10, [11-12 MISSING], 13-16, 16 again (a second scan of the
    same page), 17-22, 24, 23 (SWAPPED), 25-30."""
    pics, truth = [], []
    for i, r in enumerate(("vii", "viii", "ix", "x")):
        pics.append(picture(100 + i, f"({r})", where="bottom"))
    pics.append(picture(200, None, heading="Chapter 1  Accounting"))
    printed = list(range(2, 11)) + list(range(13, 17)) + ["dup"] + list(range(17, 23)) + [24, 23] + list(range(25, 31))
    for v in printed:
        if v == "dup":
            pics.append(rescanned(pics[-1]))
        else:
            pics.append(picture(v, f"( {v} )"))
        truth.append(v)
    path = picture_pdf(tmp_path_factory.mktemp("num") / "numbered.pdf", pics)
    return path, truth


@needs_ocr
def test_missing_duplicate_and_swapped_pages_found(numbered_book):
    path, _ = numbered_book
    r = inspect_book(path, workers=2)
    found = {x.problem for x in r.rescan}
    kinds = sorted(x.problem.split(" ")[0] for x in r.rescan)
    # PDF 14 = printed 10, PDF 15 = printed 13
    assert any("11-12" in x.printed and "between PDF pages 14 and 15" in x.problem for x in r.rescan), found
    # printed 16 is PDF 18; its second copy is PDF 19
    assert any(x.page == 19 and "second copy of PDF page 18" in x.problem for x in r.rescan), found
    # printed 24 and 23 sit at PDF 26 and 27
    assert any(x.page == 26 and "PDF pages 26-27 are in the wrong order" in x.problem for x in r.rescan), found
    assert len(r.rescan) == 3, kinds
    # roman front matter is labelled; the opener is not an alarm
    assert r.page_labels[:4] == ["vii", "viii", "ix", "x"]
    assert r.label_of(6) == "2" and r.label_of(26) == "24" and r.label_of(27) == "23"
    assert r.pdf_page_of("25") == 28
    assert {n.page for n in r.needs_you} == {15, 19, 26}
    assert not any(n.page == 5 for n in r.needs_you)


@needs_ocr
def test_clean_numbered_book_has_no_alarms(tmp_path):
    pics = [picture(300 + v, f"( {v} )") for v in range(41, 61)]
    pics.insert(8, picture(999, None, heading="Chapter 7  Partnership"))   # unnumbered opener
    pics.insert(14, np.full_like(pics[0], 250))                            # a blank page
    r = inspect_book(picture_pdf(tmp_path / "clean.pdf", pics), workers=2)
    assert r.rescan == [] and r.needs_you == [], [x.problem for x in r.rescan]
    assert r.label_of(1) == "41" and r.label_of(22) == "60"
    assert (15, FixKind.DROP_BLANK) in {(f.page, f.kind) for f in r.fixes}


@needs_ocr
def test_duplicate_scan_without_page_numbers(tmp_path):
    pics = [picture(500 + i) for i in range(14)]
    pics.insert(8, rescanned(pics[7]))
    r = inspect_book(picture_pdf(tmp_path / "dup.pdf", pics), workers=2)
    assert [(x.page, "second copy of PDF page 8" in x.problem) for x in r.rescan] == [(9, True)]


def _lookalike_text_book(path, pages=8, copy_of=None):
    """Answer-table pages: the same ruled grid on every page with different small
    text in the cells. The pictures match at 0.96-0.99 (measured, 6 Dec 2026),
    above DUP_NEAR, so only the text can tell them apart. Optionally page
    copy_of+1 repeats page copy_of exactly."""
    pool = ("motion force energy power vector scalar matrix theorem integral limit series graph "
            "angle triangle circle function value answer question reason atom bond acid base salt metal").split()
    seeds = list(range(pages))
    if copy_of is not None:
        seeds.insert(copy_of, seeds[copy_of - 1])
    doc = pymupdf.open()
    for seed in seeds:
        rnd = random.Random(1000 + seed)
        pg = doc.new_page()
        for r in range(26):
            y = 80 + 26 * r
            pg.draw_line((60, y), (550, y), width=1.2)
            for c in range(4):
                pg.insert_text((64 + 122.5 * c, y + 16),
                               f"{rnd.choice(pool)} {rnd.choice(pool)}{rnd.randint(100, 999)}", fontsize=6)
        for c in range(5):
            pg.draw_line((60 + 122.5 * c, 80), (60 + 122.5 * c, 730), width=1.2)
    doc.save(path)
    return path


def test_lookalike_text_pages_are_not_duplicates(tmp_path):
    # pages that LOOK alike but carry different text are different pages
    r = inspect_book(str(_lookalike_text_book(tmp_path / "look.pdf")), workers=2)
    assert [x for x in r.rescan if "second copy" in x.problem] == []


def test_same_text_page_twice_is_still_a_duplicate(tmp_path):
    r = inspect_book(str(_lookalike_text_book(tmp_path / "dup.pdf", copy_of=5)), workers=2)
    assert [(x.page, "second copy of PDF page 5" in x.problem) for x in r.rescan
            if "second copy" in x.problem] == [(6, True)]


# ------------------------------------------------------------- bad scans

def cut_left(img):
    """The sheet sat too far left: the start of every line is off the scan."""
    out = np.full_like(img, 250)
    out[:, : img.shape[1] - 160] = img[:, 160:]
    return out


def blurred(img):
    return cv2.GaussianBlur(img, (0, 0), 2.2)


def faint(img):
    return (img.astype(np.float32) * 0.28 + 180).astype(np.uint8)


def half_scanned(img):
    """Feeding stopped part-way: the bottom of the sheet is plain white, and
    the line it stopped on is cut through the middle."""
    out = img.copy()
    rows = np.nonzero((img < 128).sum(axis=1) > 20)[0]
    starts = rows[np.r_[True, np.diff(rows) > 1]]   # top row of each text line
    ends = rows[np.r_[np.diff(rows) > 1, True]]
    keep = ends - starts >= 6                       # not the thin descender rows
    starts, ends = starts[keep], ends[keep]
    i = int(0.6 * len(starts))                      # a line 60 % down the text
    dens = (img[starts[i]:ends[i] + 1] < 128).sum(axis=1)
    core = np.nonzero(dens >= 0.5 * dens.max())[0]    # the x-height band
    out[starts[i] + int(core.mean()):, :] = 250       # through the letters' middle
    return out


def scanner_lid(img):
    out = img.copy()
    out[int(0.72 * img.shape[0]):, :] = 12
    return out


def spine_shadow(img):
    h, w = img.shape
    ramp = np.ones(w, np.float32)
    k = int(0.22 * w)
    ramp[:k] = 0.35 + 0.65 * (np.arange(k) / k) ** 1.5
    return (img.astype(np.float32) * ramp[None, :]).astype(np.uint8)


@pytest.fixture(scope="module")
def bad_book(tmp_path_factory):
    pics = [picture(700 + i) for i in range(20)]
    defects = {3: cut_left, 6: blurred, 9: faint, 12: half_scanned, 15: scanner_lid, 18: spine_shadow}
    for page, f in defects.items():
        pics[page - 1] = f(pics[page - 1])
    return picture_pdf(tmp_path_factory.mktemp("bad") / "bad.pdf", pics), defects


@pytest.mark.parametrize("ocr", [False])
def test_bad_scans_flagged_and_clean_pages_left_alone(bad_book, ocr):
    path, defects = bad_book
    r = inspect_book(path, workers=2, ocr=ocr)
    why = {x.page: x.problem for x in r.rescan}
    assert "cut off at the left edge" in why.get(3, ""), why
    assert "blurrier" in why.get(6, ""), why
    assert "fainter" in why.get(9, ""), why
    assert "stop part-way" in why.get(12, ""), why
    assert "large black area" in why.get(15, ""), why
    assert "shadow covers the left edge" in why.get(18, ""), why
    assert set(why) == set(defects), why                     # no false alarms
    # a bad scan is on the rescan list only: Split+ cannot mend it and there is nothing to decide
    # (8 Dec 2026); a defect page may still be asked about for something else (which way to turn it)
    assert not [n for n in r.needs_you if n.page in why and why[n.page] in n.why], r.needs_you


def test_whole_book_slightly_soft_is_not_flagged(tmp_path):
    pics = [cv2.GaussianBlur(picture(800 + i), (0, 0), 1.2) for i in range(12)]
    pics += [picture(820)]           # one sharper page is not a problem either
    r = inspect_book(picture_pdf(tmp_path / "soft.pdf", pics), workers=2, ocr=False)
    assert not any("blurr" in x.problem for x in r.rescan), [x.problem for x in r.rescan]


# ------------------------------------------------------------- rescan list file

def test_write_rescan_list_text_and_csv(bad_book, tmp_path):
    path, defects = bad_book
    r = inspect_book(path, workers=2, ocr=False)
    txt = write_rescan_list(r, tmp_path / "out" / "rescan.txt")
    body = txt.read_text(encoding="utf-8")
    assert body.startswith("Rescan list for bad.pdf") and "PDF page 3" in body
    csv_path = write_rescan_list(r, tmp_path / "rescan.csv")
    rows = csv_path.read_text(encoding="utf-8-sig").splitlines()
    assert rows[0] == "PDF page,Printed page,Problem" and len(rows) == 1 + len(r.rescan)
    assert not list(tmp_path.glob("~splitplus-*"))           # no temp file left behind
    json.dumps(r.to_dict())                                  # report stays plain JSON


# ------------------------------------------------------------- review faults

def test_short_line_of_real_content_is_not_dropped_as_blank(tmp_path):
    """Fault 1: '< 15 letters + one short mark near the top' was dropped as a
    blank page even when the mark is real content (an answer spilling over)."""
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((70, 60), "Ans. (b)", fontsize=12)          # text layer, near the top
    p = doc.new_page()
    p.insert_text((70, 60), "= 42.5 J", fontsize=12)
    p = doc.new_page()
    p.insert_text((290, 815), "24", fontsize=10)               # a real lone page number
    path = tmp_path / "spill.pdf"
    doc.save(str(path))
    r = inspect_book(path, workers=1, ocr=False)
    dropped = {f.page for f in r.fixes if f.kind == FixKind.DROP_BLANK}
    assert dropped == {3}


@needs_ocr
def test_short_line_on_a_picture_page_is_kept(tmp_path):
    def mark(text):
        img = np.full((int(A4.height / 72 * DPI), int(A4.width / 72 * DPI)), 250, np.uint8)
        cv2.putText(img, text, (150, 110), cv2.FONT_HERSHEY_SIMPLEX, 0.9, 20, 2)
        return img
    path = picture_pdf(tmp_path / "pic.pdf", [mark("Ans. (b)"), mark("24")])
    r = inspect_book(path, workers=1)
    assert {f.page for f in r.fixes if f.kind == FixKind.DROP_BLANK} == {2}


def test_password_protected_pdf_gives_one_note(tmp_path):
    """Fault 2: every page went to Needs you as 'damaged'."""
    doc = pymupdf.open()
    for _ in range(3):
        doc.new_page().insert_text((72, 72), "secret page", fontsize=12)
    path = tmp_path / "locked.pdf"
    doc.save(str(path), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o")
    r = inspect_book(path, workers=2)
    assert r.locked and r.needs_you == [] and r.pages == []
    assert len(r.notes) == 1 and "password-protected" in r.notes[0]


def test_page_that_kills_its_worker_is_not_retried_in_this_process(tmp_path, monkeypatch):
    """Fault 3: a dead worker's pages were re-checked in the app's own
    process, where a page that crashes MuPDF would take the app down. The
    test hook makes PDF page 5 kill whatever process reads it: before the
    fix this test run itself died."""
    pics = [picture(900 + i) for i in range(16)]
    path = picture_pdf(tmp_path / "crash.pdf", pics)
    monkeypatch.setenv("SPLITPLUS_TEST_CRASH_PAGE", "5")
    r = inspect_book(path, workers=2, audit=False)
    assert len(r.pages) == 16 and not r.cancelled
    assert r.pages[4].error and all(not m.error for i, m in enumerate(r.pages) if i != 4)
    assert [n.page for n in r.needs_you] == [5]


def test_one_crashing_page_does_not_send_the_book_through_the_slow_helper(tmp_path, monkeypatch):
    """A page that kills its worker broke the pool twice and then nearly every
    page left was re-checked one at a time in a single helper process: a 354-page book
    (354 pages) took 249 s instead of 41 s with one such page. Only the pages
    being read when a pool died may go to the one-at-a-time helper."""
    from splitplus.quality import book as B

    def sheet(i):
        img = np.full((900, 640), 250, np.uint8)
        for k in range(12):
            cv2.putText(img, f"line {k} of sheet {i} ledger cash", (40, 80 + 60 * k),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, 20, 2)
        return img

    path = picture_pdf(tmp_path / "crash60.pdf", [sheet(i) for i in range(60)])
    alone: list[int] = []
    real = B._retry_isolated

    def spy(path_, pages, *a, **k):
        alone.extend(pages)
        return real(path_, pages, *a, **k)

    monkeypatch.setattr(B, "_retry_isolated", spy)
    monkeypatch.setenv("SPLITPLUS_TEST_CRASH_PAGE", "5")
    r = inspect_book(path, workers=2, audit=False)
    assert len(r.pages) == 60 and r.pages[4].error
    assert all(not m.error for i, m in enumerate(r.pages) if i != 4)
    assert 4 in alone and len(alone) <= 3, alone


# ------------------------------------------------------------- false alarms (6 Dec 2026)

def _text_book(path, pages=40, banner_on=(), notes_pages=(), numbered=True):
    """A born-digital (text-layer) book: body text on every page, the printed
    page number in the footer. `banner_on`: chapter openers with a solid black
    full-width 110 pt banner touching the top edge, white title inside.
    `notes_pages`: unnumbered ruled "NOTES" pages, all exactly alike."""
    doc = pymupdf.open()
    for i in range(1, pages + 1):
        pg = doc.new_page(width=A4.width, height=A4.height)
        if i in notes_pages:
            pg.insert_text((A4.width / 2 - 25, 70), "NOTES", fontsize=16, fontname="tibo")
            for r in range(30):
                y = 110 + 22 * r
                pg.draw_line((60, y), (A4.width - 60, y), width=0.6, color=(0.4, 0.4, 0.4))
            continue
        top = 70
        if i in banner_on:
            pg.draw_rect(pymupdf.Rect(0, 0, A4.width, 110), color=None, fill=(0, 0, 0))
            pg.insert_text((60, 70), f"CHAPTER {i}  Accounts", fontsize=26, fontname="tibo",
                           color=(1, 1, 1))
            top = 140
        pg.insert_textbox(pymupdf.Rect(60, top, A4.width - 60, A4.height - 60), page_text(4000 + i),
                          fontsize=11, fontname="tiro", lineheight=1.3)
        if numbered:
            pg.insert_text((A4.width / 2 - 8, A4.height - 30), str(i), fontsize=10, fontname="tiro")
    doc.save(str(path))
    return str(path)


def test_black_chapter_banner_on_a_text_page_is_not_a_missing_area(tmp_path):
    """A black banner printed across the top of a chapter opener in a
    born-digital book was 'Part of this page seems missing from the scan'
    (5 of 5 openers went to Needs you). Nothing on such a page was scanned."""
    openers = (1, 9, 17, 25, 33)
    r = inspect_book(_text_book(tmp_path / "banner.pdf", banner_on=openers), workers=2, ocr=False)
    assert not [x for x in r.rescan if "black area" in x.problem or "stop part-way" in x.problem
                or "shadow" in x.problem], [(x.page, x.problem) for x in r.rescan]
    assert r.needs_you == [], [(n.page, n.why) for n in r.needs_you]


def banner_picture(seed: int) -> np.ndarray:
    """A scanned chapter opener: a solid black banner across the top edge with
    a white title in it, then body text."""
    img = picture(seed, None, heading=None)
    h, w = img.shape
    img[: int(0.13 * h)] = 10
    cv2.putText(img, "CHAPTER 4  PARTNERSHIP ACCOUNTS", (90, int(0.08 * h)), cv2.FONT_HERSHEY_DUPLEX,
                1.6, 250, 3)
    return img


def test_printed_banner_on_a_scan_is_not_a_scanner_lid(tmp_path):
    """On a scanned page a printed banner (even, square, with a title inside)
    is not the scanner lid; a lid has nothing printed in it and still counts."""
    pics = [picture(1100 + i) for i in range(14)]
    pics[3] = banner_picture(1200)
    pics[9] = scanner_lid(pics[9])
    r = inspect_book(picture_pdf(tmp_path / "scanned_banner.pdf", pics), workers=2, ocr=False)
    why = {x.page: x.problem for x in r.rescan}
    assert 4 not in why, why
    assert "large black area" in why.get(10, ""), why


def test_repeated_ruled_notes_pages_are_not_duplicate_scans(tmp_path):
    """Two or three alike ruled NOTES pages in a row are book layout, not a
    page scanned twice."""
    r = inspect_book(_text_book(tmp_path / "notes.pdf", pages=24, notes_pages=(11, 12, 13, 20, 21)),
                     workers=2, ocr=False)
    assert not [x for x in r.rescan if "second copy" in x.problem], [(x.page, x.problem) for x in r.rescan]
    assert r.needs_you == [], [(n.page, n.why) for n in r.needs_you]


# A scanned economics book (12E Economics, 159 picture-only pages made from the print files, not
# scanned): 39 pages went to Needs you, none of them a real problem.

def varied_picture(seed: int) -> np.ndarray:
    """A text page with its own paragraph breaks and a ruled box somewhere,
    as real pages differ (picture() pages are one even block of text)."""
    rng = random.Random(seed)
    doc = pymupdf.open()
    page = doc.new_page(width=A4.width, height=A4.height)
    y = 70.0
    while y < A4.height - 140:
        if rng.random() < 0.25:
            bh = rng.randint(60, 160)
            page.draw_rect(pymupdf.Rect(70, y, A4.width - 70, y + bh), width=1.2)
            y += bh + 14
            continue
        n = rng.randint(25, 110)
        r = pymupdf.Rect(60 + rng.choice((0, 0, 30)), y, A4.width - 60, A4.height - 60)
        used = page.insert_textbox(r, page_text(seed * 7 + int(y), n), fontsize=11, fontname="tiro",
                                   lineheight=1.3)
        y = A4.height - 60 - used + 10 if used > 0 else A4.height
    pix = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).copy()


def _template(img: np.ndarray, page_no: int) -> np.ndarray:
    """That book's layout on every page: a solid header bar across the top with the
    running title in white, and a big light watermark across the middle."""
    out = img.copy()
    h, w = out.shape
    out[: int(0.07 * h)] = 30
    x = 60 if page_no % 2 else w - 900
    cv2.putText(out, "Macroeconomics XII", (x, int(0.045 * h)), cv2.FONT_HERSHEY_DUPLEX, 1.1, 250, 2)
    wm = np.full_like(out, 255)
    cv2.putText(wm, "Radhey Publications", (80, int(0.55 * h)), cv2.FONT_HERSHEY_TRIPLEX, 4.5, 215, 12)
    return np.minimum(out, wm)


def test_shared_header_bar_and_watermark_do_not_make_pages_duplicates(tmp_path):
    """Every page carried the same header bar and watermark, so any two pages
    of one side matched at ~0.94 and 24 different pages (a second part whose
    printed numbers restart) were 'a second copy'. A real second scan must look
    more like its twin than like the pages around it, and still does."""
    pics = [_template(varied_picture(1300 + i), i + 1) for i in range(16)]
    pics.insert(11, rescanned(pics[10]))                 # PDF 12 is a real second scan of PDF 11
    r = inspect_book(picture_pdf(tmp_path / "template.pdf", pics), workers=2, ocr=False)
    dups = [(x.page, x.problem) for x in r.rescan if "second copy" in x.problem]
    assert dups == [(12, "PDF page 12 looks like a second copy of PDF page 11.")], dups


def _soft_header_band(img: np.ndarray) -> np.ndarray:
    """A printed dark header band whose lower edge fades out (that book's two-tone
    band read as a soft gradient), with the running title in white."""
    out = img.copy()
    h, w = out.shape
    band, fade = int(0.07 * h), int(0.10 * h)
    out[:band] = 40
    ramp = np.linspace(40, 250, fade).astype(np.uint8)[:, None]
    out[band:band + fade] = np.minimum(out[band:band + fade], ramp)
    cv2.putText(out, "Indian Economy  XII", (60, int(0.045 * h)), cv2.FONT_HERSHEY_DUPLEX, 1.0, 250, 2)
    return out


def _opener_with_bars(img: np.ndarray) -> np.ndarray:
    """A chapter opener's design: a solid black bar along the foot of the
    page and two dark tabs at the side edges, nothing printed in them."""
    out = img.copy()
    h, w = out.shape
    out[int(0.92 * h):] = 30
    out[int(0.42 * h):int(0.58 * h), : int(0.12 * w)] = 30
    out[int(0.42 * h):int(0.58 * h), w - int(0.12 * w):] = 30
    return out


def _cover(_img: np.ndarray) -> np.ndarray:
    """A cover: a picture in the top half, lettering on light ground running
    off the right edge below it."""
    h, w = _img.shape
    out = np.full((h, w), 245, np.uint8)
    rng = np.random.default_rng(7)
    out[: h // 2] = cv2.GaussianBlur(rng.integers(60, 200, (h // 2, w)).astype(np.uint8), (0, 0), 6)
    for k, word in enumerate(("INDIAN ECONOMIC DEVELOPMENT", "A Textbook for Economics XII",
                              "Edition 2022-23 Subhash Dey", "Shree Radhey Publications")):
        cv2.putText(out, word, (w // 2, int((0.6 + 0.08 * k) * h)), cv2.FONT_HERSHEY_DUPLEX, 1.6, 20, 3)
    return out


def test_printed_bars_header_bands_and_covers_are_not_bad_scans(tmp_path):
    pics = [picture(1400 + i) for i in range(16)]
    pics[0] = _cover(pics[0])
    pics[3] = _opener_with_bars(pics[3])
    for p in (6, 8, 10):
        pics[p - 1] = _soft_header_band(pics[p - 1])
    pics[13] = scanner_lid(pics[13])                      # a real lid still counts
    r = inspect_book(picture_pdf(tmp_path / "design.pdf", pics), workers=2, ocr=False)
    why = {x.page: x.problem for x in r.rescan}
    assert set(why) == {14}, why
    assert "large black area" in why[14]
