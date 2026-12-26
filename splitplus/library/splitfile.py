"""Is this PDF a file Split+ wrote (a chapter, a paper, a part of a chapter)? (2.4)

A chapter file opened again is split as ONE chapter: no chapter finding, straight
into the parts editor, its parts written to a folder beside it, the file itself
only read. Split+ knows its own files from the record it writes with them,
split_manifest.json: in the file's own folder (a chapter, or a part file of a
chapter split later), or one up (a part file in its chapter's folder).

Only reads. A record that cannot be read is no answer ("not one of ours"): the
file is then added as a book, as before.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from ..export.exporter import MANIFEST_NAME
from ..log import get_logger
from . import held

log = get_logger("splitplus.library")


@dataclass(frozen=True)
class SplitFileInfo:
    book: str          # the book it came from, as named in the files
    title: str         # its title in the record ("Ledger", "Ledger - MCQs")
    number: str        # the chapter number as printed ("2", "II"); "" when unknown
    kind: str          # chapter / subsection / sample_paper / ...


def _same(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def exported_info(pdf: str | Path) -> SplitFileInfo | None:
    """What Split+'s record says about this file, or None when no record lists it."""
    pdf = Path(pdf)
    for folder in (pdf.parent, pdf.parent.parent):
        record = folder / MANIFEST_NAME
        try:
            if not record.is_file():
                continue
            data = json.loads(held.read_text(record))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            log.warning("split record unreadable", extra={"path": str(record), "error": repr(e)})
            continue
        files = data.get("files") if isinstance(data, dict) else None
        if not isinstance(files, list):
            continue
        for f in files:
            if not isinstance(f, dict) or not isinstance(f.get("name"), str):
                continue
            if _same(folder / f["name"], pdf):
                num = str(f.get("number_text") or "").strip()
                if not num and isinstance(f.get("number"), int) and f["number"] > 0:
                    num = str(f["number"])
                return SplitFileInfo(str(data.get("book") or ""), str(f.get("title") or "").strip(),
                                     num, str(f.get("kind") or ""))
    return None
