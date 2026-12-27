"""Pages copied from one PDF into another, looking as they did (22 Dec 2026).

The library's own copy (insert_pdf) leaves three things behind that change how a page looks:
- the page's /Group, which says in what colours its see-through parts are mixed: without it
  tints and watermarks came out paler or darker (20 of his 351 books had such pages);
- the file's list of layers (/OCProperties), which says which are switched off: without it a
  hidden layer shows;
- the book's colour profile (/OutputIntents), which says what its printing inks look like.
And it empties the open book's own list of form fields as it copies the first run of pages
(it means to empty a copy), so buttons and fill-in boxes were in the first file only.
Every place that copies pages (the export, joining PDFs, one PDF per chapter) uses copy_pages.
A page that has none is copied exactly as before, byte for byte.
"""
from __future__ import annotations

from pathlib import Path

import pymupdf

from .log import get_logger

log = get_logger(__name__)
_m = pymupdf.mupdf


class CannotRead(OSError):
    """The open file can no longer be read from the disk. Its text is meant for him."""


def read_failed(doc: pymupdf.Document, said: str = "", before: str = "") -> bool:
    """Whether a read of this open PDF from the disk has failed at any time since it was opened. The
    library only mumbles about it, takes the rest of the picture (or page) for empty, and stays so
    when the disk is back: white pages, and nothing raised (27 Dec 2026).

    The mark it leaves on the open file is also set by a page whose drawings are nested too deep, and
    that harms no other page: what it says at the time tells the two apart. So ask soon after the read;
    said: its words, where the caller has taken them already; before: what it had said before the read
    (it keeps one list for all open files: a fault of one book must not be laid to the next).
    No word of either: the disk, to be safe."""
    if getattr(doc, "_read_failed", False):
        return True
    try:
        file = pymupdf._as_pdf_document(doc).m_internal.file
        if not file.error:
            return False
    except Exception:  # noqa: BLE001  not a PDF, or one made in memory: no disk under it
        return False
    said += pymupdf.TOOLS.mupdf_warnings(reset=0).removeprefix(before)
    if "exception stack overflow" in said and "system error" not in said:
        file.error = 0
        return False
    doc._read_failed = True
    return True


def fresh_warnings(doc: pymupdf.Document) -> None:
    """Forget what the library has said so far, once it is known what of it was about this open PDF.
    (Asked first: what it is still counting, "... repeated 2 times", would swallow the same words about
    the next page.)"""
    read_failed(doc)
    pymupdf.TOOLS.mupdf_warnings()
    pymupdf.TOOLS.reset_mupdf_warnings()


def cannot_read(name: str | Path | None) -> CannotRead:
    return CannotRead(f"'{Path(name or 'The PDF').name}' can no longer be read from the disk")


def system_fault(e: BaseException) -> bool:
    """The PC's fault, not the page's: the file cannot be read any more (its drive is gone, another
    program holds it), or memory ran out. The library has a kind of error of its own for these."""
    return isinstance(e, (OSError, MemoryError, _m.FzErrorSystem)) or str(e).startswith("code=2:")


def copy_pages(out: pymupdf.Document, src: pymupdf.Document, first: int, last: int) -> None:
    """Pages first..last (0-based) of src to the end of out. Raises CannotRead when src could not be read."""
    read_failed(src)
    before = pymupdf.TOOLS.mupdf_warnings(reset=0)      # (left there: a page check may be waiting for them)
    try:
        _copy(out, src, first, last)
    except Exception as e:
        if read_failed(src, before=before):
            raise cannot_read(src.name) from e
        raise
    if read_failed(src, before=before):
        raise cannot_read(src.name)


def _copy(out: pymupdf.Document, src: pymupdf.Document, first: int, last: int) -> None:
    base = out.page_count
    form = _form(src)
    try:
        out.insert_pdf(src, from_page=first, to_page=last, final=0)    # 0: it keeps its map of what it copied
    finally:
        for x, key, value in form:
            if src.xref_get_key(x, key)[1] != value:
                src.xref_set_key(x, key, value)
    try:
        into, book = pymupdf._as_pdf_document(out), pymupdf._as_pdf_document(src)
        copied = out.Graftmaps[src._graft_id].this
        for k in range(last - first + 1):
            group = _m.pdf_dict_gets(_m.pdf_lookup_page_obj(book, first + k), "Group")
            if _m.pdf_is_dict(group):
                _m.pdf_dict_puts(_m.pdf_lookup_page_obj(into, base + k), "Group",
                                 _m.pdf_graft_mapped_object(copied, group))
        _layers(into, book, copied)
        _profile(out, src, into, book, copied, first_pages=base == 0)
    except Exception:  # noqa: BLE001  the pages are there, as the library copies them
        log.warning("the pages' colour mixing or layers could not be carried over", exc_info=True)
    finally:
        out.Graftmaps[src._graft_id] = None


def _form(src: pymupdf.Document) -> list[tuple[int, str, str]]:
    """The book's own form lists, to be put back: (object number, key, value)."""
    kind, value = src.xref_get_key(src.pdf_catalog(), "AcroForm")
    if kind != "xref":           # none, or written in the catalog itself: the library copies that rightly
        return []
    x = int(value.split()[0])
    try:
        return [(x, k, src.xref_get_key(x, k)[1]) for k in ("Fields", "CO")]
    except Exception as e:  # noqa: BLE001  the book names a list that is not there: nothing to put back
        if system_fault(e):
            raise
        log.warning("the book's form list is damaged; its pages are copied without it", exc_info=True)
        return []


def _inks(doc: pymupdf.Document) -> bytes | None:
    """The colour profile the file carries (its bytes), or None."""
    for intent in _items(_get(_m.pdf_trailer(pymupdf._as_pdf_document(doc)), "Root", "OutputIntents")):
        x = _m.pdf_to_num(_get(intent, "DestOutputProfile"))
        if x:
            return doc.xref_stream_raw(x)
    return None


def _profile(out, src, into, book, copied, *, first_pages: bool) -> None:
    """A file holds one profile for all its pages: the book's, or none where two books that
    are joined do not have the same."""
    theirs = _inks(src)
    root = _get(_m.pdf_trailer(into), "Root")
    if first_pages:
        if theirs is not None:
            _m.pdf_dict_puts(root, "OutputIntents", _m.pdf_graft_mapped_object(
                copied, _get(_m.pdf_trailer(book), "Root", "OutputIntents")))
    elif _inks(out) not in (None, theirs):
        _m.pdf_dict_dels(root, "OutputIntents")


def _items(array) -> list:
    return [_m.pdf_array_get(array, i) for i in range(_m.pdf_array_len(array))] if _m.pdf_is_array(array) else []


def _get(d, *keys: str):
    for k in keys:
        d = _m.pdf_dict_gets(d, k)
    return d


def _array(into, d, key: str):
    """The array under key in d, made when it is not there."""
    a = _get(d, key)
    if not _m.pdf_is_array(a):
        a = _m.pdf_new_array(into, 4)
        _m.pdf_dict_puts(d, key, a)
        a = _get(d, key)
    return a


def _layers(into, book, copied) -> None:
    """The layers switched off in the book are switched off in the file. A book with none off is
    left alone: with no list, every layer shows, as it should."""
    props = _get(_m.pdf_trailer(book), "Root", "OCProperties")
    if not _m.pdf_is_dict(props):
        return
    every, d = _items(_get(props, "OCGs")), _get(props, "D")
    state = _get(d, "BaseState")
    if _m.pdf_is_name(state) and _m.pdf_to_name(state) == "OFF":
        on = {_m.pdf_to_num(g) for g in _items(_get(d, "ON"))}
        off = [g for g in every if _m.pdf_to_num(g) not in on]
    else:
        off = _items(_get(d, "OFF"))
    by_itself = _items(_get(d, "AS"))             # switched by the reader: "only when printed"
    if not off and not by_itself:
        return
    root = _get(_m.pdf_trailer(into), "Root")
    if not _m.pdf_is_dict(_get(root, "OCProperties")):
        _m.pdf_dict_puts(root, "OCProperties", _m.pdf_new_dict(into, 2))
    mine = _get(root, "OCProperties")
    if not _m.pdf_is_dict(_get(mine, "D")):
        _m.pdf_dict_puts(mine, "D", _m.pdf_new_dict(into, 4))
    here = _get(mine, "D")
    for d, key, what in ((mine, "OCGs", every), (here, "Order", every), (here, "OFF", off), (here, "AS", by_itself)):
        if what:
            to = _array(into, d, key)
            for g in what:
                _m.pdf_array_push(to, _m.pdf_graft_mapped_object(copied, g))
