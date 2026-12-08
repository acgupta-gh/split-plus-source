"""His COC file-naming scheme: read it from a file name, and lay out outputs by it.

His books are named  <class>_WB_<type>_<pub>[_<year>][_<n>][_copy<k>].pdf
e.g. 11A_WB_TB_ABC_2025-26_3.pdf, 12E_WB_SP_PQR.pdf, 11A_WB_QB_PQR_2.pdf,
and live under  %OneDrive%\\COC\\<class>\\BOOKS\\<type>\\...

Output names need no code of their own: the export's default patterns already
give "<book> - Ch-15 - Title" and "<book> - Paper 04", and <book> is the PDF's
own file name (ExportOptions.book_name = ""), so the stem is kept as it is.
coc_export_target() only chooses the output FOLDER (optionally mirroring his
tree) and hands back ExportOptions for the exporter.
"""
from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass
from pathlib import Path

from ..export import naming
from ..export.options import ExportOptions

TYPE_NAMES = {
    "TB": "Textbook",
    "QB": "Question bank",
    "SP": "Sample papers",
    "SM": "Support material",
    "CM": "CM",
    "TN": "TN",
}

DUPLICATES_FOLDER = "_Duplicates"
SPECIAL_FOLDERS = {"_duplicates", "_year unknown", "_unidentified"}

_NAME = re.compile(
    r"""^(?P<cls>[A-Za-z0-9]{2,6})
        _WB_(?P<type>[A-Za-z]{2})
        _(?P<pub>[A-Za-z]{2,5})
        (?:_(?P<year>\d{4}(?:-\d{2}(?:\d{2})?)?))?
        (?:_(?P<vol>\d{1,3}))?
        (?:_copy(?P<copy>\d+))?
        (?:\s*\((?P<wincopy>\d+)\))?$""",
    re.I | re.X)


@dataclass(frozen=True)
class CocInfo:
    klass: str            # "11A", "12E", "BST"
    type: str             # "TB", "QB", "SP", ...
    publisher: str        # "ABC", "PQR", ...
    year: str = ""        # "2025-26", "2025" or ""
    volume: int | None = None
    copy: int | None = None   # _copy1 / " (2)" marks a duplicate copy
    stem: str = ""        # the file name without .pdf, exactly as it is

    @property
    def type_name(self) -> str:
        return TYPE_NAMES.get(self.type, self.type)

    @property
    def is_papers(self) -> bool:
        return self.type == "SP"

    def sort_key(self) -> tuple:
        return (self.klass, self.type, self.publisher, self.year or "~",
                self.volume if self.volume is not None else 0, self.copy or 0, self.stem.lower())


def parse_coc_name(filename: str | Path) -> CocInfo | None:
    """Read class / type / publisher / year / volume from one of his file
    names; None when the name does not follow the scheme."""
    name = Path(str(filename)).name.strip()
    stem = name[:-4] if name.lower().endswith(".pdf") else name
    m = _NAME.match(stem.strip())
    if not m:
        return None
    copy = m.group("copy") or m.group("wincopy")
    return CocInfo(
        klass=m.group("cls").upper(),
        type=m.group("type").upper(),
        publisher=m.group("pub").upper(),
        year=m.group("year") or "",
        volume=int(m.group("vol")) if m.group("vol") else None,
        copy=int(copy) if copy else None,
        stem=stem,
    )


def sort_key(path: str | Path) -> tuple:
    """Class, type, publisher, year, volume; names outside the scheme last."""
    info = parse_coc_name(path)
    if info:
        return (0, *info.sort_key())
    return (1, Path(str(path)).name.lower())


def coc_output_dir(out_root: str | Path, source_pdf: str | Path, mirror_tree: bool = True) -> Path:
    """The folder the exporter should write into. With mirror_tree it is
    <root>\\<class>\\<type>; the exporter itself adds the <stem> subfolder
    (ExportOptions.book_subfolder). Names outside the scheme go to <root>."""
    root = Path(out_root)
    info = parse_coc_name(source_pdf) if mirror_tree else None
    if info is None:
        return root
    return root / naming.safe_name(info.klass) / naming.safe_name(info.type)


def coc_export_target(source_pdf: str | Path, out_root: str | Path, mirror_tree: bool = True,
                      options: ExportOptions | None = None) -> tuple[Path, ExportOptions]:
    """(out_dir, options) to pass to export_book so the files come out as
    <out_dir>\\<stem>\\<stem> - Ch-15 - Title.pdf (or - Paper 04.pdf).
    The stem is the PDF's own name, kept as it is."""
    base = options or ExportOptions()
    opts = dataclasses.replace(base, book_subfolder=True)
    return coc_output_dir(out_root, source_pdf, mirror_tree), opts
