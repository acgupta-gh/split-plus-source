"""His page fixes that change WHICH pages a file holds, or their order (2.10).

Every plan coordinate (chapter starts, part lines, turns, the page checks' notes) is
a page of the book PDF, and stays so: these fixes are applied only when a file is
written, so nothing else has to be renumbered.

- orders: a set of book pages put in a given order in the places they hold, each
  one he confirmed ("Put in right order", "Move page earlier / later"). They act
  inside one output file only: the export refuses a move whose pages are no longer
  whole pages of one chapter (he moved a start in between since).
- replaced: a book page whose picture comes from another file (his rescan).
- inserted: pages from another file put right after a book page (a missing page);
  before: the same, right before a book page (a chapter's own missing first pages,
  which must open that chapter's file, not end the one before).
- tilt: a book page he straightened by hand ("Straighten by hand"): degrees to turn its
  picture COUNTER-clockwise (positive = anticlockwise: the sign of OpenCV's
  getRotationMatrix2D and of `quality.measure`'s skew_deg), about its middle, on a canvas
  of the same size. It applies to whatever picture stands for the page (the book's page
  or his rescan), after its quarter turn; the page then goes out as a picture.

The book PDF itself is never written to.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

PICTURE_TYPES = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")
SOURCE_TYPES = (".pdf",) + PICTURE_TYPES


@dataclass(frozen=True)
class Source:
    """One page of another file: a PDF page (1-based) or a picture (page 1)."""

    path: str
    page: int = 1
    rotate: int = 0          # his quarter turns, clockwise

    def to_dict(self) -> dict[str, Any]:
        return {"path": self.path, "page": int(self.page), "rotate": int(self.rotate) % 360}

    @classmethod
    def from_dict(cls, d: Any) -> "Source | None":
        try:
            rot = int(d.get("rotate", 0)) % 360
            src = cls(str(d["path"]), int(d.get("page", 1)), rot if rot in (0, 90, 180, 270) else 0)
        except (AttributeError, KeyError, TypeError, ValueError):
            return None
        return src if src.path and src.page >= 1 else None

    @property
    def name(self) -> str:
        n = Path(self.path).name
        return n if self.page == 1 and Path(self.path).suffix.lower() in PICTURE_TYPES else f"{n}, page {self.page}"


@dataclass
class PageEdits:
    orders: list[tuple[int, ...]] = field(default_factory=list)
    replaced: dict[int, Source] = field(default_factory=dict)
    inserted: dict[int, list[Source]] = field(default_factory=dict)
    before: dict[int, list[Source]] = field(default_factory=dict)
    tilt: dict[int, float] = field(default_factory=dict)

    @property
    def empty(self) -> bool:
        return not (self.orders or self.replaced or self.inserted or self.before or self.tilt)

    def added(self) -> list[tuple[int, Source]]:
        """Every inserted page as (book page it goes after or before, source)."""
        return [(p, s) for d in (self.before, self.inserted) for p, ss in sorted(d.items()) for s in ss]

    def copy(self) -> "PageEdits":
        return copy.deepcopy(self)

    def without(self, other: "PageEdits") -> "PageEdits":
        """These edits less the ones `other` holds unchanged (Undo learned: only what the
        last export put back goes; what he did since the book opened stays)."""
        out = self.copy()
        theirs = {tuple(o) for o in other.orders}
        out.orders = [o for o in out.orders if tuple(o) not in theirs]
        for name in ("replaced", "inserted", "before", "tilt"):
            mine, old = getattr(out, name), getattr(other, name)
            for p in [p for p, v in mine.items() if p in old and old[p] == v]:
                del mine[p]
        return out

    # ------------------------------------------------------------ order
    def arrange(self, pages: list[int]) -> list[int]:
        """`pages` (book pages in the order a file would hold them) with every order
        applied whose pages are all there; the others are left (see `unplaced`)."""
        out = list(pages)
        for order in self.orders:
            where = [i for i, p in enumerate(out) if p in order]
            # (the pages, not only as many: a page two parts share whole can stand here twice)
            if len(where) != len(order) or {out[i] for i in where} != set(order):
                continue
            for i, p in zip(where, order):
                out[i] = p
        return out

    def sequence(self, page_count: int) -> list[int]:
        """The whole book's pages in the order his files will hold them."""
        return self.arrange(list(range(1, page_count + 1)))

    def moved_pages(self) -> set[int]:
        moved: set[int] = set()
        seq = list(range(1, 1 + max((max(o) for o in self.orders), default=0)))
        for p, q in zip(seq, self.arrange(seq)):
            if p != q:
                moved.add(q)
        return moved

    def add_order(self, order: Iterable[int]) -> None:
        o = tuple(int(p) for p in order)
        if len(o) >= 2 and len(set(o)) == len(o):
            self.orders.append(o)

    # ------------------------------------------------------------ record
    def to_dict(self) -> dict[str, Any]:
        return {"orders": [list(o) for o in self.orders],
                "replaced": {str(p): s.to_dict() for p, s in sorted(self.replaced.items())},
                "inserted": {str(p): [s.to_dict() for s in ss] for p, ss in sorted(self.inserted.items()) if ss},
                "before": {str(p): [s.to_dict() for s in ss] for p, ss in sorted(self.before.items()) if ss},
                **({"tilt": {str(p): round(float(a), 2) for p, a in sorted(self.tilt.items())}} if self.tilt else {})}

    @classmethod
    def from_dict(cls, d: Any, page_count: int) -> "PageEdits":
        """Read back a record; anything outside the book or not readable is dropped
        (a record is his history, never a reason to fail opening a book)."""
        out = cls()
        if not isinstance(d, dict):
            return out
        ok = range(1, page_count + 1)
        for o in d.get("orders") or []:
            try:
                o = tuple(int(p) for p in o)
            except (TypeError, ValueError):
                continue
            if len(o) >= 2 and len(set(o)) == len(o) and all(p in ok for p in o):
                out.orders.append(o)
        for k, v in (d.get("replaced") or {}).items():
            src = Source.from_dict(v)
            if src is not None and str(k).isdigit() and int(k) in ok:
                out.replaced[int(k)] = src
        for key, into in (("inserted", out.inserted), ("before", out.before)):
            for k, vs in (d.get(key) or {}).items():
                if not (str(k).isdigit() and int(k) in ok):
                    continue
                got = [s for s in (Source.from_dict(v) for v in (vs if isinstance(vs, list) else [])) if s is not None]
                if got:
                    into[int(k)] = got
        for k, v in (d.get("tilt") or {}).items() if isinstance(d.get("tilt"), dict) else ():
            a = tilt_value(v)
            if a and str(k).isdigit() and int(k) in ok:
                out.tilt[int(k)] = a
        return out

    def missing_files(self) -> list[str]:
        """Files his replaced / inserted pages come from that are not there any more."""
        paths = {s.path for s in self.replaced.values()} | {s.path for _p, s in self.added()}
        return sorted(p for p in paths if not Path(p).is_file())

    def without_missing_files(self) -> "PageEdits":
        gone = set(self.missing_files())
        out = self.copy()
        # a hand tilt set for a rescan that is gone was of that picture, not the book's page
        out.tilt = {p: a for p, a in out.tilt.items() if not (p in out.replaced and out.replaced[p].path in gone)}
        out.replaced = {p: s for p, s in out.replaced.items() if s.path not in gone}
        for d in (out.inserted, out.before):
            kept = {p: [s for s in ss if s.path not in gone] for p, ss in d.items()}
            d.clear()
            d.update({p: ss for p, ss in kept.items() if ss})
        return out


MAX_TILT = 45.0


def tilt_value(v: Any) -> float:
    """A hand tilt as stored: degrees rounded to 0.01, 0.0 for nothing / not a number /
    beyond MAX_TILT (a record is read, never trusted)."""
    try:
        a = round(float(v), 2)
    except (TypeError, ValueError):
        return 0.0
    if a != a or abs(a) > MAX_TILT:      # NaN, or too far to be a tilt
        return 0.0
    return a


def open_source(path: str):
    """A PyMuPDF document for a PDF or a picture (a picture becomes a one-page PDF,
    the page the size of the picture at its own resolution)."""
    import pymupdf
    p = Path(path)
    if p.suffix.lower() not in SOURCE_TYPES:
        raise ValueError(f"{p.name}: not a PDF or a picture Split+ can read")
    # read whole into memory (2.10 review #11): no file of his is held open while Split+
    # runs, so he can replace or delete it; a picture viewer's newer copy is read next time
    data = p.read_bytes()
    if p.suffix.lower() == ".pdf":
        return pymupdf.open("pdf", data)
    doc = pymupdf.open(stream=data, filetype=p.suffix.lower().lstrip("."))
    try:
        pdf = doc.convert_to_pdf()
    finally:
        doc.close()
    return pymupdf.open("pdf", pdf)


__all__ = ["Source", "PageEdits", "open_source", "tilt_value", "MAX_TILT", "PICTURE_TYPES", "SOURCE_TYPES"]
