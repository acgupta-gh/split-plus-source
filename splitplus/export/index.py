"""The per-book index: every file written, its title and where it came from
in the book. A small PDF to read, and the same table as CSV (opens in Excel)."""
from __future__ import annotations

import csv
import html
import io
import time
from typing import TYPE_CHECKING

import pymupdf

from .. import appinfo

if TYPE_CHECKING:
    from .exporter import ExportedFile

KIND_NAMES = {
    "chapter": "Chapter", "sample_paper": "Question paper", "marking_scheme": "Marking scheme",
    "paper_with_scheme": "Paper with marking scheme", "front_matter": "Front matter",
    "appendix": "Appendix", "subsection": "Part of a chapter",
}
# "Part" is the book's Part ("Part B: Indian Economic Development"); last, so
# the older columns keep their places. Empty when the book has no Parts.
COLUMNS = ["File", "Kind", "Title", "Source pages", "Pages", "Part-page cuts", "Bookmarks", "Part"]
PART_COL = COLUMNS.index("Part")


def page_text(ranges: list[list[int]]) -> str:
    return ", ".join(f"{a}" if a == b else f"{a}-{b}" for a, b in ranges)


def cut_text(cuts: list[list[float]]) -> str:
    out = []
    for p, y0, y1 in cuts:
        if y0 > 0 and y1 < 1:
            out.append(f"p.{int(p)} from {round(y0 * 100)}% to {round(y1 * 100)}%")
        elif y0 > 0:
            out.append(f"p.{int(p)} from {round(y0 * 100)}% down")
        else:
            out.append(f"p.{int(p)} top {round(y1 * 100)}%")
    return "; ".join(out)


def rows(files: list["ExportedFile"]) -> list[list[str]]:
    return [[f.name, KIND_NAMES.get(f.kind, f.kind), f.title, page_text(f.source_ranges), str(f.page_count),
             cut_text(f.cut_pages), str(len(f.bookmarks)), getattr(f, "book_part", "") or ""] for f in files]


def build(book: str, source_name: str, source_pages: int, files: list["ExportedFile"]) -> tuple[bytes, bytes]:
    """(PDF bytes, CSV bytes) for the index."""
    table = rows(files)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(COLUMNS)
    w.writerows(table)
    csv_bytes = buf.getvalue().encode("utf-8-sig")  # the BOM makes Excel read it as UTF-8
    return _pdf(book, source_name, source_pages, table), csv_bytes


_CSS = """
* {font-family: sans-serif;}
h1 {font-size: 15px; margin: 0 0 4px 0;}
p.sub {font-size: 9px; color: #555; margin: 0 0 10px 0;}
table {border-collapse: collapse; width: 100%;}
th {font-size: 9px; text-align: left; background: #e8e8e8; padding: 3px; border: 0.5px solid #999;}
td {font-size: 8.5px; padding: 3px; border: 0.5px solid #bbb; vertical-align: top;}
td.part {font-size: 10px; font-weight: bold; background: #f3f3f3; padding: 5px 3px;}
"""


def _pdf(book: str, source_name: str, source_pages: int, table: list[list[str]]) -> bytes:
    e = html.escape
    head = "".join(f"<th>{e(c)}</th>" for c in ("File", "Title", "Source pages", "Pages", "Part-page cuts"))
    grouped = any(r[PART_COL] for r in table)
    body, current = [], None
    for r in table:
        # a book with Parts: a heading row each time the Part changes (files are in page order)
        if grouped and r[PART_COL] != current:
            current = r[PART_COL]
            body.append(f"<tr><td class='part' colspan='5'>{e(current or 'Not in a Part')}</td></tr>")
        body.append(f"<tr><td>{e(r[0])}</td><td>{e(r[2])}<br/><i>{e(r[1])}</i></td><td>{e(r[3])}</td>"
                    f"<td>{e(r[4])}</td><td>{e(r[5])}</td></tr>")
    body = "".join(body)
    doc_html = (f"<h1>{e(book)}: index of files</h1>"
                f"<p class='sub'>From {e(source_name)} ({source_pages} pages), split by {e(appinfo.APP_NAME)} "
                f"{e(appinfo.VERSION)} on {time.strftime('%d %b %Y %H:%M')}. {len(table)} file(s).</p>"
                f"<table><tr>{head}</tr>{body}</table>")
    story = pymupdf.Story(html=doc_html, user_css=_CSS)
    out = io.BytesIO()
    writer = pymupdf.DocumentWriter(out)
    box = pymupdf.paper_rect("a4")
    where = box + (36, 36, -36, -36)
    more = True
    while more:
        dev = writer.begin_page(box)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()
    data = out.getvalue()
    with pymupdf.open("pdf", data) as d:  # add a title; save compact
        d.set_metadata({"title": f"{book} - Index", "creator": f"{appinfo.APP_NAME} {appinfo.VERSION}",
                        "producer": f"{appinfo.APP_NAME} {appinfo.VERSION}"})
        return d.tobytes(garbage=3, deflate=True)
