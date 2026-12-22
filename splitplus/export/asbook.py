"""Does a page in the finished file look as it does in the book? (22 Dec 2026)

The check of the smaller file (compress.verify) compares it with the file before it was made
smaller, never with the book: so pages whose colours changed as they were copied (pagecopy.py)
went unseen for months. Here the finished file is drawn beside the book itself, small, with
light stand-ins for the pictures both hold (standin.py), so it costs little. A page that differs
is drawn again with its real pictures, and that answer counts.

Drawn: of each file, one page of every kind it holds (pages with their own colour mixing, with
buttons, boxes or notes, in a book with layers, and plain ones), and no more than MOST of a kind in
a whole book: what a copy loses it loses on all pages of a kind, in the first files or from the
second on. A page already looked at (a chapter's, when its parts are written) is not drawn again. Left out: pages that are meant to look different (made into a new picture, cleaned,
straightened, from his rescan) and pages a chapter or part line cuts.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import pymupdf

from . import compress, standin

DPI = 40
MOST = 12


class AsBook:
    def __init__(self, source: Path):
        self._source = str(source)
        self._doc: pymupdf.Document | None = None       # with stand-ins; changed in memory, never saved
        self._real: pymupdf.Document | None = None      # with its real pictures
        self._what: dict[int, str] = {}                 # the book's pictures looked at: what each holds
        self._digests: dict[int, str] = {}
        self._light: set[int] = set()                   # those that wear a stand-in in self._doc
        self._layers = False
        self._done: set[tuple[int, int]] = set()
        self._drawn: Counter = Counter()                # pages looked at, by kind

    def _open(self) -> pymupdf.Document:
        if self._doc is None:
            self._doc = pymupdf.open(self._source)
            self._layers = self._doc.xref_get_key(self._doc.pdf_catalog(), "OCProperties")[0] != "null"
        return self._doc

    def close(self) -> None:
        for d in (self._doc, self._real):
            if d is not None:
                d.close()
        self._doc = self._real = None

    def _kind(self, page: int) -> tuple[bool, ...]:
        x = self._doc.page_xref(page - 1)
        return tuple(self._doc.xref_get_key(x, k)[0] != "null" for k in ("Group", "Annots")) + (self._layers,)

    def _to_look_at(self, pages: list[tuple[int, int, int]]) -> list[tuple[int, int, int]]:
        look: dict[tuple[bool, ...], tuple[int, int, int]] = {}
        for x in pages:
            if x[1:] not in self._done:
                look.setdefault(self._kind(x[1]), x)
        look = {k: x for k, x in look.items() if self._drawn[k] < MOST}
        self._drawn.update(look.keys())
        return sorted(look.values())

    def _stand_ins(self, book: pymupdf.Document, f: pymupdf.Document, look: list[tuple[int, int, int]]) -> None:
        mine = standin.pictures(f, {i[0] for x in look for i in f.get_page_images(x[0])})
        new = {i[0] for x in look for i in book.get_page_images(x[1] - 1)} - set(self._what)
        self._what.update(standin.pictures(book, new, self._digests))
        both = set(mine.values()) & set(self._what.values())
        standin.put_all(f, {x: w for x, w in mine.items() if w in both})
        put = {x: w for x, w in self._what.items() if w in both and x not in self._light}
        standin.put_all(book, put)
        self._light |= set(put)

    def differ(self, data: bytes, pages: list[tuple[int, int, int]], cancel=None) -> list[int]:
        """The book pages looked at that are not the same in the file. pages: (place in the file from
        0, page of the book from 1, clockwise turn it was given)."""
        book = self._open()
        look = self._to_look_at(pages)
        if not look:
            return []
        out: list[tuple[int, int, int]] = []
        with pymupdf.open(stream=data, filetype="pdf") as f:
            self._stand_ins(book, f, look)
            for x in look:
                if cancel:
                    cancel()
                if not _same(book, f, x):
                    out.append(x)
        if out:
            if self._real is None:
                self._real = pymupdf.open(self._source)
            with pymupdf.open(stream=data, filetype="pdf") as f:
                out = [x for x in out if not _same(self._real, f, x)]
        self._done |= {x[1:] for x in look}
        return [page for _at, page, _turn in out]


def _same(book: pymupdf.Document, f: pymupdf.Document, x: tuple[int, int, int]) -> bool:
    at, page, turn = x
    a, b = book[page - 1], f[at]
    own = a.rotation
    if turn:
        a.set_rotation((own + turn) % 360)
    try:
        return compress.looks_same(*(p.get_pixmap(dpi=DPI, colorspace=pymupdf.csRGB, alpha=False) for p in (a, b)))
    finally:
        if turn:
            a.set_rotation(own)
