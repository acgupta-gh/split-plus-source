"""The book list's right-click menu, off-screen: Show in folder selects the book's PDF
(a joined book: its first part, never Split+'s working copy) and says so plainly when
the file is gone; Re-analyse acts on the book that was right-clicked, not the selected
one; Remove takes off that book only. No Explorer window opens: `reveal_file` is a
stand-in. Every file is in tmp_path. The real window: test_ui_window_book_menu.py."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from pathlib import Path  # noqa: E402

from splitplus.ui.books import BookState  # noqa: E402
from tests.test_join_ui import _join, _parts  # noqa: E402
from tests.test_ui_wiring import (_report, make_backend, make_book, own_appdata, qapp,  # noqa: E402,F401
                                  ready, wait_until)


def FAST(p, pr, c):
    return _report(p)


def _two_books(b, tmp_path):
    a = make_book(tmp_path / "11A_WB_QB_PQR_2.pdf", titles=["Sets and Functions", "Algebra Basics"])
    c = make_book(tmp_path / "12A_WB_TB_ABC_2025-26_1.pdf", titles=["Partnership Basics", "Goodwill"])
    es = b.add_paths([a, c])
    assert wait_until(lambda: all(ready(b, e) for e in es))
    return es


def _revealer(b):
    shown = []
    b.reveal_file = shown.append
    return shown


def _index(b, e) -> int:
    return next(i for i, x in enumerate(b._entries) if x is e)


def test_show_in_folder_selects_the_book(make_backend, tmp_path):
    b = make_backend(inspector=FAST)
    shown = _revealer(b)
    e1, e2 = _two_books(b, tmp_path)
    b.showBookInFolder(_index(b, e2))
    assert shown == [e2.plan.pdf_path]
    assert b.opened_folders == []


def test_show_in_folder_when_the_file_is_gone_says_so(make_backend, tmp_path):
    b = make_backend(inspector=FAST)
    shown = _revealer(b)
    msgs = []
    b.message.connect(msgs.append)
    e1, e2 = _two_books(b, tmp_path)
    Path(e1.plan.pdf_path).unlink()
    b.showBookInFolder(_index(b, e1))
    assert shown == [], "nothing is opened for a file that is not there"
    assert msgs and "moved, renamed or deleted" in msgs[-1] and e1.name in msgs[-1]


def test_show_in_folder_for_a_joined_book_shows_its_parts(make_backend, tmp_path):
    folder, p1, p2 = _parts(tmp_path)
    b = make_backend(inspector=lambda p, pr, c: _report(p))
    shown = _revealer(b)
    b.add_paths([p1, p2])
    assert _join(b, [p1, p2]) is True
    (e,) = [x for x in b._entries if x.join is not None]
    b.showBookInFolder(_index(b, e))
    assert len(shown) == 1 and Path(shown[0]) == p1, "the first part, in his folder"
    assert Path(shown[0]).parent == folder
    assert Path(e.plan.pdf_path).parent.parent == b.joined_dir()   # never the working copy


def test_reanalyse_acts_on_the_right_clicked_book(make_backend, tmp_path):
    b = make_backend(inspector=FAST)
    e1, e2 = _two_books(b, tmp_path)
    b.selectBook(_index(b, e1))
    g1, g2 = e1.generation, e2.generation
    assert b.bookActions(_index(b, e2))["reanalyse"] is True
    b.reanalyseBook(_index(b, e2))
    assert e2.generation > g2, "the right-clicked book is analysed again"
    assert e1.generation == g1, "the selected one is left alone"
    assert b._entry() is e2, "and it is selected first"
    assert wait_until(lambda: ready(b, e2)) and e2.has_plan


def test_menu_follows_the_ribbon_during_an_export_and_for_a_held_book(make_backend, tmp_path):
    b = make_backend(inspector=FAST)
    msgs = []
    b.message.connect(msgs.append)
    e1, e2 = _two_books(b, tmp_path)
    b._export_uid = e1.uid                       # as if e1 were being exported
    try:
        assert b.bookActions(_index(b, e1)) == {"show": True, "reanalyse": False, "remove": False}
        assert b.bookActions(_index(b, e2)) == {"show": True, "reanalyse": False, "remove": True}
        g = e2.generation
        b.reanalyseBook(_index(b, e2))
        assert e2.generation == g and msgs and "exported" in msgs[-1]
    finally:
        b._export_uid = 0
    e2.state = BookState.HELD
    assert b.bookActions(_index(b, e2))["reanalyse"] is False
    g = e2.generation
    b.reanalyseBook(_index(b, e2))
    assert e2.generation == g and "copy" in msgs[-1]
    assert b.bookActions(99) == {"show": False, "reanalyse": False, "remove": False}


def test_remove_takes_off_that_book_only(make_backend, tmp_path):
    b = make_backend(inspector=FAST)
    e1, e2 = _two_books(b, tmp_path)
    b.selectBook(_index(b, e1))
    b.removeBook(_index(b, e2))
    assert b._entries == [e1]

