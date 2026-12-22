"""Matching a line to the part headings skips the slow comparison when the letters cannot be
there (22 Dec 2026): never a different answer, only sooner."""
import random
from difflib import SequenceMatcher

from splitplus.subsections import headings as H


def _lines():
    rnd = random.Random(7)
    forms = [f for h in H.HEADINGS for f in h.forms]
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    for f in forms:
        yield f
        for _ in range(6):                       # the heading, misread and with letters around it
            x = [rnd.choice(letters) if rnd.random() < 0.15 else c for c in f if rnd.random() > 0.08]
            yield "".join(rnd.choices(letters, k=rnd.randint(0, 6)) + x + rnd.choices(letters, k=rnd.randint(0, 9)))
    for _ in range(300):
        yield "".join(rnd.choices(letters, k=rnd.randint(1, 70)))


def test_the_quick_look_never_refuses_what_the_slow_one_would_take():
    forms = list(dict.fromkeys(f for h in H.HEADINGS for f in h.forms))
    for line in _lines():
        for f in forms[::3]:
            read = sum(b.size for b in SequenceMatcher(None, line, f, autojunk=False).get_matching_blocks())
            assert H._at_most(f, line) >= read


def test_same_headings_with_and_without_the_quick_look(monkeypatch):
    lines = list(_lines())
    with_it = [H._match(x, x) for x in lines]
    monkeypatch.setattr(H, "_at_most", lambda form, line: len(form))
    assert with_it == [H._match(x, x) for x in lines]
    assert sum(m is not None for m in with_it) > 100


def test_an_ordinary_line_is_not_compared_letter_by_letter(monkeypatch):
    slow = []
    real = H.contained
    monkeypatch.setattr(H, "contained", lambda f, x: slow.append(f) or real(f, x))
    for text in ("The partners share profits in the ratio of 3 : 2", "Goods sold for cash to Mohan",
                 "Capital Account of the retiring partner"):
        H._match(H.compact(text), text)
    assert len(slow) < 15, len(slow)      # about 100 headings' wordings would be tried each time


def test_a_garbled_page_is_drawn_once(monkeypatch):
    import pymupdf

    from splitplus.subsections import pagelines as P
    doc = pymupdf.open()
    pg = doc.new_page()
    pg.insert_text((200, 100), "EXERCISES", fontsize=24)
    bad = P.Line(0.09, 0.12, 0.3, 0.6, "WL_")
    bad.big = True
    drawn = []
    real = P.render_gray
    monkeypatch.setattr(P, "render_gray", lambda *a, **k: drawn.append(1) or real(*a, **k))
    monkeypatch.setattr(P, "_ocr_stacked", lambda *a, **k: None)
    P._reread_garbled(pg, P.PageLines(1, "text", [bad]), 0)
    assert len(drawn) == 1
