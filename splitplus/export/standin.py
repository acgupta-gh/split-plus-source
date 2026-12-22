"""Light stand-ins for pictures, so that checking a file does not unpack every scan (19 Dec 2026).

Every smaller file is drawn page by page beside the uncompressed one (compress.verify). On a
scanned book nearly all of that time went on unpacking pictures that are the very same bytes in
both files: 408 JPEG 2000 pages took 8 minutes to export, 98% of it here.

A picture both files hold byte for byte, with all it names (its mask, its colours), cannot look
different by itself. So both copies get the same stand-in, made from the picture's own content,
and the pages are drawn with those: a picture that was moved, turned, lost, clipped or put in
another's place still shows, and so does everything that is not a picture.

Two rules keep it as strict as drawing the real thing:
- a stand-in is half see-through everywhere, so it never hides what the real picture would show
  (a scan is often two layers, the print over the paper through a mask);
- it can only say "the same". A page that differs in any way is drawn again with its real
  pictures, and that answer counts (compress.verify).
A stencil (a 1-bit picture painted in the colour of the moment) cannot be see-through: it is
left as it is, and so is every picture that is not the same bytes in both files, and every small
one: drawing it costs less than changing it (a book of 5,000 little pictures took minutes a file).
"""
from __future__ import annotations

import hashlib
import re

import numpy as np
import pymupdf

SIDE = 128                  # the stand-in's pixels a side
WORTH_IT = 250_000          # pixels: a smaller picture is drawn as it is
_REF = re.compile(r"\b(\d+) 0 R\b")
_DEVICE = {"/DeviceGray": 1, "/DeviceRGB": 3, "/DeviceCMYK": 4}


def _digest(doc: pymupdf.Document, xref: int, seen: dict[int, str]) -> str:
    """One object and all it names, by content: the same in two files whatever its number."""
    if xref in seen:
        return seen[xref]
    seen[xref] = "loop"
    h = hashlib.sha256()
    if doc.xref_is_stream(xref):
        for k in sorted(doc.xref_get_keys(xref)):
            if k != "Length":
                kind, value = doc.xref_get_key(xref, k)
                h.update(f"/{k} {kind} {_by_content(doc, value, seen)}\n".encode("utf-8", "surrogatepass"))
        h.update(b"stream\n")
        h.update(doc.xref_stream_raw(xref) or b"")
    else:
        text = doc.xref_object(xref, compressed=True)
        h.update(_by_content(doc, text, seen).encode("utf-8", "surrogatepass"))
    seen[xref] = h.hexdigest()
    return seen[xref]


def _by_content(doc: pymupdf.Document, text: str, seen: dict[int, str]) -> str:
    return _REF.sub(lambda m: "<" + _digest(doc, int(m.group(1)), seen) + ">", text)


def pictures(doc: pymupdf.Document, only=None, seen: dict[int, str] | None = None) -> dict[int, str]:
    """The file's pictures that can have a stand-in: {object number: what it holds}. only: of these
    object numbers. seen: what was worked out before for this file (kept up)."""
    seen = {} if seen is None else seen
    return {x: _digest(doc, x, seen) for x in (range(1, doc.xref_length()) if only is None else sorted(only))
            if doc.xref_is_stream(x) and doc.xref_get_key(x, "Subtype") == ("name", "/Image")
            and doc.xref_get_key(x, "ImageMask")[1] != "true" and _pixels(doc, x) >= WORTH_IT}


def _pixels(doc: pymupdf.Document, xref: int) -> int:
    w, h = (doc.xref_get_key(xref, k) for k in ("Width", "Height"))
    return int(w[1]) * int(h[1]) if w[0] == h[0] == "int" else WORTH_IT


def _put(doc: pymupdf.Document, xref: int, what: str, veil: int) -> None:
    space = doc.xref_get_key(xref, "ColorSpace")[1]
    if space not in _DEVICE:         # the colours it names are part of what was proven equal
        space = "/DeviceGray"
    for k in doc.xref_get_keys(xref):
        if k not in ("Type", "Subtype", "Interpolate", "Length", "OC"):      # OC: the layer it is switched on and off with
            doc.xref_set_key(xref, k, "null")
    for k, v in (("Width", SIDE), ("Height", SIDE), ("BitsPerComponent", 8), ("ColorSpace", space),
                 ("SMask", f"{veil} 0 R")):
        doc.xref_set_key(xref, k, str(v))
    dots = np.random.default_rng(int(what[:16], 16)).integers(0, 256, SIDE * SIDE * _DEVICE[space], dtype=np.uint8)
    doc.update_stream(xref, dots.tobytes(), new=False, compress=False)


def _veil(doc: pymupdf.Document) -> int:
    """The half see-through mask every stand-in of this file wears."""
    x = doc.get_new_xref()
    doc.update_object(x, "<</Type/XObject/Subtype/Image/Width 1/Height 1/BitsPerComponent 8/ColorSpace/DeviceGray>>")
    doc.update_stream(x, b"\x80", new=True, compress=False)
    return x


def put_all(doc: pymupdf.Document, pics: dict[int, str]) -> None:
    """Stand-ins for these pictures of doc ({object number: what it holds}). doc is changed."""
    if pics:
        veil = _veil(doc)
        for x, what in pics.items():
            _put(doc, x, what, veil)


def stand_in(before: pymupdf.Document, after: pymupdf.Document) -> int:
    """Put stand-ins for the pictures both files hold byte for byte. Both must be copies opened
    only to be compared: they are changed. Returns how many different pictures were proven equal."""
    a, b = pictures(before), pictures(after)
    both = set(a.values()) & set(b.values())
    for doc, pics in ((before, a), (after, b)):
        put_all(doc, {x: what for x, what in pics.items() if what in both})
    return len(both)
