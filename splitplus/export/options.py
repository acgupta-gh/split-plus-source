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
        "Default. Scanned pages re-saved at 200 dpi in colour (JPEG 82): sharp print, much smaller files."),
    Preset.LOSSLESS: PresetSpec(
        "Lossless", 0, 100, False,
        "Every page copied exactly as it is in the book; largest files, fastest export."),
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


class PaperLayout(str, Enum):
    SEPARATE = "separate"      # paper and its marking scheme as two files side by side
    COMBINED = "combined"      # one file per paper with its marking scheme appended
    SUBFOLDERS = "subfolders"  # papers in "Question Papers\", schemes in "Marking Schemes\"


class MidPage(str, Enum):
    CROP = "crop"        # a page shared by two parts is cut at the line: each file gets its own part
    OVERLAP = "overlap"  # the shared page goes whole into both files


PAPERS_FOLDER = "Question Papers"
SCHEMES_FOLDER = "Marking Schemes"


@dataclass
class ExportOptions:
    """Name patterns use {book}, {num} (two digits, e.g. 03) and {title}."""

    preset: Preset = Preset.HIGH_CRISP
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
    index_file: bool = True           # "<book> - Index.pdf" and ".csv": every file, its title and source pages
    searchable_text: bool = False     # add invisible Windows-OCR text to scanned pages (about 0.1-0.3 s a page)
    # --- book structure (approved 6 Dec 2026): a book with Parts names files "<book> - Part B - Ch-03 - ..."
    part_folders: bool = False        # also put each Part's files in a "Part B" subfolder (front matter stays on top)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return {k: (v.value if isinstance(v, Enum) else v) for k, v in d.items()}

    def problems(self) -> list[str]:
        out: list[str] = []
        try:
            Preset(self.preset)
        except ValueError:
            out.append(f"unknown quality preset '{self.preset}'")
        try:
            PaperLayout(self.paper_layout)
        except ValueError:
            out.append(f"unknown sample-paper layout '{self.paper_layout}'")
        try:
            MidPage(self.mid_page)
        except ValueError:
            out.append(f"unknown part-page setting '{self.mid_page}' (use crop or overlap)")
        if not isinstance(self.max_mb, (int, float)) or self.max_mb < 0:
            out.append("the size cap must be 0 (no cap) or a positive number of MB")
        if "{num}" not in self.chapter_pattern and "{title}" not in self.chapter_pattern:
            out.append("the chapter name pattern needs {num} or {title}, or every chapter gets the same name")
        for label, pat in (("paper", self.paper_pattern), ("marking scheme", self.scheme_pattern),
                           ("combined", self.combined_pattern)):
            if "{num}" not in pat:
                out.append(f"the {label} name pattern needs {{num}}")
        return out
