"""What the Export button can be told: quality preset, names, layout, size cap.

Presets keep the meaning they had in 1.5.3. In every preset a page that has
real (selectable) text is copied untouched; the presets only decide what
happens to scanned picture pages.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any


class Preset(str, Enum):
    HIGH_CRISP = "high_crisp"
    LOSSLESS = "lossless"
    BALANCED = "balanced"
    GRAYSCALE = "grayscale"
    MOBILE_COMPACT = "mobile_compact"


@dataclass(frozen=True)
class PresetSpec:
    label: str
    dpi: int          # 0 = never re-save scanned pages
    quality: int      # JPEG quality when re-saving
    grayscale: bool
    meaning: str      # one line, in his terms


PRESETS: dict[Preset, PresetSpec] = {
    Preset.HIGH_CRISP: PresetSpec(
        "High Crisp", 200, 82, False,
        "Scanned pages re-saved at 200 dpi in colour (JPEG 82): sharp print, much smaller files."),
    Preset.LOSSLESS: PresetSpec(
        "Lossless", 0, 100, False,
        "Default. Every page copied exactly as it is in the book; largest files, fastest export."),
    Preset.BALANCED: PresetSpec(
        "Balanced", 150, 78, False,
        "Scanned pages at 150 dpi in colour (JPEG 78): smaller, still easy to read on a screen."),
    Preset.GRAYSCALE: PresetSpec(
        "Grayscale", 150, 72, True,
        "Scanned pages at 150 dpi in shades of grey (JPEG 72): small files; colour is lost."),
    Preset.MOBILE_COMPACT: PresetSpec(
        "Mobile Compact", 120, 65, False,
        "Scanned pages at 120 dpi in colour (JPEG 65): smallest, for phones; fine print may blur."),
}


class Compression(str, Enum):
    """2.4 (his dialogs, 9 Dec 2026): how each written file is made smaller; see export.compress."""
    OFF = "off"
    IDENTICAL = "identical"
    LOOKS_IDENTICAL = "looks_identical"


# label shown on the Output tab, meaning in his terms
COMPRESSIONS: dict[Compression, tuple[str, str]] = {
    Compression.OFF: (
        "Off", "Files are saved as they come out; nothing extra is done."),
    Compression.IDENTICAL: (
        "Smaller (identical)",
        "Default. Only the way each file is stored is tidied. Every page is checked to look and read "
        "exactly the same, or the file is saved as it was."),
    Compression.LOOKS_IDENTICAL: (
        "Much smaller (looks identical)",
        "Also saves scanned pictures again at high quality where that makes them much smaller. Each "
        "page is compared before and after and keeps its own picture if it looks any different. "
        "Text is never touched."),
}


class PaperLayout(str, Enum):
    SEPARATE = "separate"      # paper and its marking scheme as two files side by side
    COMBINED = "combined"      # one file per paper with its marking scheme appended
    SUBFOLDERS = "subfolders"  # papers in "Question Papers\", schemes in "Marking Schemes\"


class MidPage(str, Enum):
    CROP = "crop"        # a page shared by two parts is cut at the line: each file gets its own part
    OVERLAP = "overlap"  # the shared page goes whole into both files


class PartLayout(str, Enum):
    """Where a chapter's part files go (his idea, 28 Dec 2026). Not `part_folders`: that is a book's Part A, Part B."""
    CHAPTER = "chapter"  # a folder for each chapter, holding its parts (as always)
    PART = "part"        # a folder for each part ("MCQs"), holding one file per chapter, named after the chapter
    BOTH = "both"        # the two side by side: every part file is there twice


PAPERS_FOLDER = "Question Papers"
SCHEMES_FOLDER = "Marking Schemes"
UNNAMED_FOLDER = "Other parts"       # by part: the parts that have no name
PICKED_FOLDER = "Picked parts"       # only the parts he picks: a folder of their own inside the book's folder


@dataclass
class ExportOptions:
    """Name patterns use {book}, {num} (two digits, e.g. 03) and {title}."""

    preset: Preset = Preset.LOSSLESS  # 2.4: was HIGH_CRISP (his choice, 9 Dec 2026)
    chapter_pattern: str = "{book} - Ch-{num} - {title}"
    paper_pattern: str = "{book} - Paper {num}"
    scheme_pattern: str = "{book} - Paper {num} - Marking Scheme"
    combined_pattern: str = "{book} - Paper {num} - with Marking Scheme"
    paper_layout: PaperLayout = PaperLayout.SEPARATE
    max_mb: float = 0                 # 0 = no cap; else split into "Part 1", "Part 2"...
    include_front_matter: bool = False
    book_name: str = ""               # "" = the PDF's own file name
    book_subfolder: bool = True       # write into <out_dir>\<book name>\ as 1.5.3 did
    overwrite: bool = False           # False: an existing file is kept, the new one gets " (2)"
    # --- extras (approved features 3, 4, 5, 8)
    mid_page: MidPage = MidPage.CROP  # part-page starts: cut the page (text stays selectable) or "overlap" (whole page in both)
    bookmarks: bool = True            # clickable outline in every file: its sub-sections, or paper + marking scheme
    subsection_files: bool = False    # also write each sub-section of a chapter as its own file ("... - MCQs.pdf")
    drawn_parts: bool = True          # with subsection_files off: chapters he cut by hand still give their parts as files
                                      # (False = "Export chapters": chapters only, his lines stay bookmarks)
    index_file: bool = True           # "<book> - Index.pdf" and ".csv": every file, its title and source pages
    searchable_text: bool = False     # add invisible Windows-OCR text to scanned pages (about 0.1-0.3 s a page)
    # --- book structure (approved 6 Dec 2026): a book with Parts names files "<book> - Part B - Ch-03 - ..."
    part_folders: bool = False        # also put each Part's files in a "Part B" subfolder (front matter stays on top)
    # --- 2.4: every written file made smaller, checked page by page (export.compress)
    compression: Compression = Compression.IDENTICAL
    # --- parts inside a chapter as files (2.4): written to a folder named like the chapter,
    # beside the chapter's own file, which stays exactly as before. {pnum} = 1, 2...; {part} =
    # the part's name ("" when it has none: the " - {part}" then drops out); {book} {num} {title}
    # as in the chapter pattern.
    part_pattern: str = "{book} - Ch-{num} - Part {pnum} - {part}"
    part_layout: PartLayout = PartLayout.CHAPTER
    # --- a chapter (or part) file split later (2.4): the source IS one chapter. Only its
    # parts are written, straight into the book folder (book_name = the file's own name,
    # beside it); the file itself, an index and a chapter copy are never written.
    whole_file: bool = False
    # --- "Only the missing files" (19 Dec 2026): with overwrite, write just the files of this export
    # that are not in the book folder any more; every other file there stays exactly as it is.
    only_missing: bool = False
    # --- "Only the parts I pick" (31 Dec 2026): the parts written, by their keys (export/picked.py), a file
    # each or one PDF for each kind. () = the whole book. Nothing else is written: no record, no index.
    picked: tuple[tuple[int, float, int], ...] = ()
    picked_as: str = "part"           # "part" | "kind"

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        if not d["only_missing"]:         # only said when used: every other record is as before
            del d["only_missing"]
        if not d["picked"]:
            del d["picked"], d["picked_as"]
        if PartLayout(self.part_layout) == PartLayout.CHAPTER:
            del d["part_layout"]
        return {k: (v.value if isinstance(v, Enum) else v) for k, v in d.items()}

    def problems(self) -> list[str]:
        out: list[str] = []
        try:
            Preset(self.preset)
        except ValueError:
            out.append(f"unknown quality preset '{self.preset}'")
        try:
            Compression(self.compression)
        except ValueError:
            out.append(f"unknown compression '{self.compression}'")
        try:
            PaperLayout(self.paper_layout)
        except ValueError:
            out.append(f"unknown sample-paper layout '{self.paper_layout}'")
        try:
            MidPage(self.mid_page)
        except ValueError:
            out.append(f"unknown part-page setting '{self.mid_page}' (use crop or overlap)")
        try:
            PartLayout(self.part_layout)
        except ValueError:
            out.append(f"unknown setting for the part folders '{self.part_layout}' (use chapter, part or both)")
        if self.picked_as not in ("part", "kind"):
            out.append(f"unknown way to save the picked parts '{self.picked_as}' (use part or kind)")
        if self.picked and (self.overwrite or self.only_missing):
            out.append("picked parts are never written over other files")
        if not isinstance(self.max_mb, (int, float)) or self.max_mb < 0:
            out.append("the size cap must be 0 (no cap) or a positive number of MB")
        if "{num}" not in self.chapter_pattern and "{title}" not in self.chapter_pattern:
            out.append("the chapter name pattern needs {num} or {title}, or every chapter gets the same name")
        if "{pnum}" not in self.part_pattern and "{part}" not in self.part_pattern:
            out.append("the part name pattern needs {pnum} or {part}, or every part gets the same name")
        for label, pat in (("paper", self.paper_pattern), ("marking scheme", self.scheme_pattern),
                           ("combined", self.combined_pattern)):
            if "{num}" not in pat:
                out.append(f"the {label} name pattern needs {{num}}")
        return out
