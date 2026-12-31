"""A name taken from the page (31 Dec 2026): T, a press on the heading, its words in the name box, Enter keeps them."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.engine.pages import Row  # noqa: E402
from splitplus.ui import takename  # noqa: E402
from splitplus.ui.takename import name_of, pick  # noqa: E402
from tests.test_ui_wiring import own_appdata, qapp, wait_until  # noqa: E402,F401
from tests.test_work_rest import chosen, steps  # noqa: E402
from tests.test_work_window import B, K, NONE, TITLES, problems, r, real_window  # noqa: E402,F401
from tests.test_work_window_review import opened  # noqa: E402


def row(text, y, size, x0=0.2, x1=0.8):
    return Row(text=text, readable=text, dense=text.replace(" ", ""), size=size, y=y, x0=x0, x1=x1)


PAGE = [row("Chapter 4", 0.05, 18), row("Retirement and", 0.10, 24), row("Death of a Partner", 0.135, 24), row("Meaning of it", 0.30, 11),
        *(row(f"words of the page {i}", 0.35 + i * 0.02, 10) for i in range(20))]
H = 1 / 842


# ---------------------------------------------------------------- which words a press means

def test_a_heading_on_two_lines_goes_whole_from_either():
    for y in (0.11, 0.145):
        assert name_of(pick(PAGE, y, H), "4", True) == "Retirement and Death of a Partner"


def test_a_line_of_the_text_goes_alone_and_an_empty_place_gives_nothing():
    assert name_of(pick(PAGE, 0.415, H), "", False) == "words of the page 3"
    assert pick(PAGE, 0.95, H) == [] and pick([], 0.2, H) == []


def test_the_next_smaller_heading_is_not_joined():
    rows = [row("Practical Problems", 0.10, 24), row("Closing Entries", 0.135, 19), *PAGE[4:]]
    assert name_of(pick(rows, 0.11, H), "", False) == "Practical Problems"
    far = [row("Practical Problems", 0.10, 24), row("Closing Entries", 0.17, 24), *PAGE[4:]]
    assert name_of(pick(far, 0.11, H), "", False) == "Practical Problems"


def test_a_chapter_loses_its_number_and_a_part_keeps_its_words():
    one = [row("4. Goodwill", 0.1, 24), *PAGE[4:]]
    assert name_of(pick(one, 0.11, H), "4", True) == "Goodwill"
    assert name_of([row("Chapter 4", 0.1, 24)], "4", True) == "" and name_of([row("- 12 -", 0.1, 24)], "", False) == ""
    assert name_of([row("10 Marks Questions", 0.1, 24)], "", False) == "10 Marks Questions"


# ---------------------------------------------------------------- on the screen

def press(w, fy, name="workLarge"):
    at = w.drawn(name)
    paper = at.property("paper") if name == "workLarge" else at
    p = paper.mapToScene(QPointF(paper.width() * 0.3, paper.height() * fy)).toPoint()
    QTest.mouseClick(w.win, B.LeftButton, NONE, p)
    QTest.qWait(30)


def title_at(w):
    """How far down its page the chapter in front prints its name."""
    with pymupdf.open(w.book) as doc:
        pg = doc[w.b.workVm.front["page"] - 1]
        rows = takename_rows(pg)
        name = w.b.workVm.front["boxes"]["name"]
        r = next(x for x in rows if name.lower() in x.text.lower())
        return r.y + r.size / pg.rect.height / 2


def takename_rows(pg):
    from splitplus.engine.pages import text_rows
    return text_rows(pg)


def begin(w):
    opened(w, TITLES[1])
    y = title_at(w)
    w.b.workVm.rename("Wrong name")
    assert wait_until(lambda: w.b.workVm.front["boxes"]["name"] == "Wrong name", 3)
    return y


def take(w, y):
    w.key(K.Key_T)
    assert w.b.takeNameVm.on
    press(w, y)
    assert wait_until(lambda: not w.b.takeNameVm.reading, 20)
    QTest.qWait(60)


def test_t_and_a_press_put_the_words_in_the_box_and_enter_keeps_them(r):  # noqa: F811
    y, n = begin(r), steps(r)
    front = dict(r.b.workVm.front)
    take(r, y)
    box = r.get("workName")
    assert box.property("text") == TITLES[1] and box.property("activeFocus") and not r.b.takeNameVm.on
    assert r.b.workVm.front["boxes"]["name"] == "Wrong name" and steps(r) == n          # nothing is named by the press
    assert r.b.workVm.front["page"] == front["page"] and not r.b.workVm.front["draft"]  # ... and no line was moved
    r.key(K.Key_Return)
    assert r.b.workVm.front["boxes"]["name"] == TITLES[1] and steps(r) == n + 1
    r.b.workVm.undo()
    assert r.b.workVm.front["boxes"]["name"] == "Wrong name"


def test_esc_in_the_box_leaves_the_old_name_and_esc_before_the_press_lets_it_go(r):  # noqa: F811
    y = begin(r)
    take(r, y)
    r.key(K.Key_Escape)
    assert r.get("workName").property("text") == "Wrong name" == r.b.workVm.front["boxes"]["name"]
    r.key(K.Key_T)
    key = r.b.workVm.front["key"]
    r.key(K.Key_Escape)
    assert not r.b.takeNameVm.on and r.b.workVm.front["key"] == key


def test_a_scan_is_read_from_its_picture(r, monkeypatch):  # noqa: F811
    y, asked = begin(r), []
    monkeypatch.setattr(r.b.provider, "text_of", lambda uid, page: ([], 1.0, True))
    monkeypatch.setattr(takename, "read_picture", lambda img, at: (asked.append(img.shape), ([row("Read off the scan", at - 0.01, 30)], 1 / 2600))[1])
    take(r, y)
    assert asked and asked[0][0] >= 2000 and r.get("workName").property("text") == "Read off the scan"
    r.key(K.Key_Escape)


def test_nothing_there_is_said_and_he_can_press_again(r, monkeypatch):  # noqa: F811
    y = begin(r)
    r.said.clear()
    real = takename.read_picture
    monkeypatch.setattr(takename, "read_picture", lambda img, at: ([], 1.0))
    take(r, 0.96)
    assert r.said == [takename.NOTHING] and r.b.takeNameVm.on and r.get("workName").property("text") == "Wrong name"
    monkeypatch.setattr(takename, "read_picture", real)
    press(r, y)
    assert wait_until(lambda: r.get("workName").property("text") == TITLES[1], 20)
    r.key(K.Key_Escape)


def test_words_that_come_for_another_place_are_dropped(r):  # noqa: F811
    y = begin(r)
    vm, w = r.b.takeNameVm, r.b.workVm
    got = []
    vm.got.connect(lambda k, t: got.append(t))
    vm.set(True)
    vm.take(r.get("workLarge").property("address"), y)
    opened(r, TITLES[2])
    QTest.qWait(1200)
    assert got == [] and not vm.on and w.front["boxes"]["name"] == TITLES[2]


def test_going_elsewhere_or_esc_lets_it_go(r, monkeypatch):  # noqa: F811
    y = begin(r)
    r.key(K.Key_T)
    opened(r, TITLES[2])
    assert not r.b.takeNameVm.on                                     # armed for the chapter before, not for this one
    opened(r, TITLES[0])
    got, gate = [], __import__("threading").Event()
    real = r.b.takeNameVm._words
    monkeypatch.setattr(r.b.takeNameVm, "_words", lambda *a: (gate.wait(10), real(*a))[1])
    r.b.takeNameVm.got.connect(lambda k, t: got.append(t))
    r.key(K.Key_T)
    press(r, y)
    assert r.b.takeNameVm.reading
    r.key(K.Key_Escape)                                              # not wanted any more, while it is being read
    gate.set()
    QTest.qWait(1200)
    assert got == [] and not r.b.takeNameVm.on


def test_the_button_the_menu_and_the_enlarged_page(r):  # noqa: F811
    y = begin(r)
    r.click(r.drawn("workTakeName"))
    assert r.b.takeNameVm.on
    r.click(r.drawn("workTakeName"))
    assert not r.b.takeNameVm.on
    r.key(K.Key_Z)
    r.key(K.Key_T)
    paper = r.drawn("workZoomPaper")
    r.key(K.Key_0)
    p = paper.mapToScene(QPointF(paper.width() * 0.3, paper.height() * y)).toPoint()
    QTest.mouseClick(r.win, B.LeftButton, NONE, p)
    assert wait_until(lambda: not r.get("workZoom").property("visible"), 20)
    QTest.qWait(60)
    assert r.get("workName").property("text") == TITLES[1]
    r.key(K.Key_Escape)
    big = r.drawn("workLarge").property("paper")
    p = big.mapToScene(QPointF(big.width() * 0.3, big.height() * y)).toPoint()
    QTest.mouseClick(r.win, B.RightButton, NONE, p)
    QTest.qWait(60)
    chosen(r, "takename")
    assert wait_until(lambda: r.get("workName").property("text") == TITLES[1], 20), (r.said, r.b.takeNameVm.on, r.b.takeNameVm.reading, y)
    r.key(K.Key_Escape)


def test_windows_reads_a_real_picture_of_a_page(tmp_path):
    pytest.importorskip("winrt.windows.media.ocr")
    import numpy as np
    doc = pymupdf.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_text((90, 110), "Dissolution of a Firm", fontsize=26)
    for i in range(20):
        pg.insert_text((60, 180 + i * 20), "The words of the page go on here and are smaller than that.", fontsize=11)
    pix = pg.get_pixmap(dpi=220, alpha=False)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3)[:, :, ::-1].copy()
    rows, high = takename.read_picture(img, 100 / 842)
    assert name_of(pick(rows, 100 / 842, high), "", False) == "Dissolution of a Firm"
