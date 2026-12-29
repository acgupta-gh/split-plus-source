"""The Output tab's values (and the window's look), kept in %LOCALAPPDATA%\\SplitPlus\\settings.json.

The same file holds the updater's `update_feed_url` (splitplus.update.config
reads it), so saving keeps every key this module does not know about.
Writes are atomic: a temp file in the same folder, then os.replace, so a
crash mid-save never leaves a half-written settings file. A file another program
holds (library/held.py) is not damaged and not missing: the usual settings stand in
until it can be read, and they are never written over his.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any, ClassVar

from ..export import ExportOptions, PaperLayout, Preset
from ..export.options import COMPRESSIONS, Compression, MidPage, PartLayout
from ..library import held
from ..log import get_logger
from ..subsections import partnames
from ..update.config import CONFIG_KEY as FEED_KEY

log = get_logger(__name__)

# (label shown on the Output tab, chapter name pattern). The example uses chapter 6.
# The first is his COC scheme: <book> is the PDF's own name, e.g. 11A_WB_TB_ABC_2025-26_3.
NAMING_CHOICES: list[tuple[str, str]] = [
    ("Book name - Ch-06 - Partnership Accounts", "{book} - Ch-{num} - {title}"),
    ("06 Partnership Accounts", "{num} {title}"),
    ("Chapter 06 - Partnership Accounts", "Chapter {num} - {title}"),
]
MID_PAGE_CHOICES: list[tuple[str, MidPage]] = [
    ("Shared page: cut at the line", MidPage.CROP),
    ("Shared page: whole in both", MidPage.OVERLAP),
]
PART_LAYOUT_CHOICES: list[tuple[str, PartLayout]] = [
    ("A folder for each chapter, with its parts", PartLayout.CHAPTER),
    ("A folder for each part (MCQs…), a file per chapter", PartLayout.PART),
    ("Both (every part file is saved twice)", PartLayout.BOTH),
]
LAYOUT_CHOICES: list[tuple[str, PaperLayout]] = [
    ("Paper and marking scheme as two files", PaperLayout.SEPARATE),
    ("One file: paper followed by its marking scheme", PaperLayout.COMBINED),
    ("Two folders: Question Papers, Marking Schemes", PaperLayout.SUBFOLDERS),
]
IF_SPLIT_CHOICES: list[tuple[str, str]] = [     # the book's folder already exists
    ("Ask me each time", "ask"),
    ("Keep both (new folder \" (2)\")", "keep"),
    ("Replace files with the same name", "replace"),
]
# 2.4: how part files are named (in the folder named like the chapter), and his part names
PART_NAMING_CHOICES: list[tuple[str, str]] = [
    ("Book - Ch-06 - Part 2 - MCQs", "{book} - Ch-{num} - Part {pnum} - {part}"),
    ("Part 2 - MCQs", "Part {pnum} - {part}"),
    ("06.2 MCQs", "{num}.{pnum} {part}"),
]
# the finder's own short names (one list since 18 Dec 2026: partnames.FIRST)
DEFAULT_PART_NAMES = partnames.FIRST
SIZE_CAP_CHOICES: list[tuple[str, float]] = [
    ("No limit", 0), ("10 MB (split bigger files into parts)", 10),
    ("25 MB (split bigger files into parts)", 25), ("50 MB (split bigger files into parts)", 50),
]
# 2.4: how each file is made smaller (label, value); meanings in export.options.COMPRESSIONS
COMPRESSION_CHOICES: list[tuple[str, Compression]] = [(COMPRESSIONS[c][0], c) for c in Compression]
# 2.4 changed the default quality from High Crisp to Lossless + Smaller (identical), his
# choice (9 Dec 2026). A settings file older than this still holding the old default is
# moved to the new one ONCE; after that his own choice sticks.
SETTINGS_VERSION = 2


def set_aside(path: Path) -> Path | None:
    """Move a damaged settings file to <name>.corrupt-<time> (a free name: an earlier copy is
    never written over), or copy it there when it cannot be moved. None if neither worked."""
    path = Path(path)
    if not path.is_file():
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    kept = path.with_name(f"{path.name}.corrupt-{stamp}")
    n = 2
    while kept.exists():
        kept = path.with_name(f"{path.name}.corrupt-{stamp}-{n}")
        n += 1
    try:
        os.rename(path, kept)          # never replaces: fails if the name was taken meanwhile
        return kept
    except OSError:
        pass
    try:
        with open(path, "rb") as src, open(kept, "xb") as dst:
            shutil.copyfileobj(src, dst)
        return kept
    except OSError:
        log.warning("damaged settings file could not be kept aside", extra={"path": str(path)})
        return None


@dataclass
class Settings:
    output_dir: str = ""                 # "" = beside each book: <book folder>\<book name>\
    preset: str = Preset.LOSSLESS.value
    compression: str = Compression.IDENTICAL.value
    settings_version: int = SETTINGS_VERSION   # a file without it was written before 2.4
    chapter_pattern: str = NAMING_CHOICES[0][1]
    paper_layout: str = PaperLayout.SEPARATE.value
    max_mb: float = 0
    include_front_matter: bool = False
    coc_folders: bool = True             # COC-named books go to <out>\<class>\<type>\<book>\
    bookmarks: bool = True               # clickable outline in every file
    subsection_files: bool = False       # each part of a chapter (MCQs...) also as its own file
    index_file: bool = True              # "<book> - Index.pdf" and ".csv"
    searchable_text: bool = False        # invisible text on scanned pages (Windows OCR)
    mid_page: str = MidPage.CROP.value   # a page shared by two parts: cut it, or whole in both
    part_folders: bool = False           # a book with Parts (A, B...): one folder per Part
    part_layout: str = PartLayout.CHAPTER.value      # part files: a folder for each chapter, for each part, or both
    dark: bool = False                   # the window's dark look
    ribbon_collapsed: bool = False       # Ctrl+F1: tab names only
    sidebar_folded: bool = False         # the left panel folded to icons
    page_panel: bool = True              # F6: the page panel on the right of the chapter plan
    window_place: str = ""               # "x,y,w,h,maximized" when the window last closed
    new_screens: bool = False            # he changed to the new screens (F12) and closed Split+ on them
    last_view: int = 0                   # the place (Chapters, History...) open when it closed
    update_feed_url: str = ""            # "" = the built-in feed (only his releases repo is used)
    welcome_seen: bool = False           # the first-run welcome card was closed (audit #5)
    open_after_export: bool = True       # open the book's folder when an export finishes
    if_split: str = "ask"                # book folder already there: ask / keep / replace
    last_add_dir: str = ""               # where Add books / Add folder open next time
    chapter_root: str = ""               # "By chapter": <root>\<Subject>\<NN Chapter>\; "" = ask first
    part_names: str = "\n".join(DEFAULT_PART_NAMES)   # his part names, one a line: keys 1-9 in the parts editor
    part_pattern: str = PART_NAMING_CHOICES[0][1]       # part file names (2.4)
    # Not saved (a ClassVar is not a field): set by load() when the file was damaged and set
    # aside, so the screen can tell him ONCE that his settings went back to the defaults.
    reset_reason: ClassVar[str] = ""
    # Not saved: his file is there but another program held it, so these are the usual settings
    # standing in for his (`_base`: as they were then). save() never writes them over his.
    unread: ClassVar[bool] = False
    _base: ClassVar[dict] = {}

    # ---- file -----------------------------------------------------------
    @classmethod
    def load(cls, path: Path | None, tries: int | None = None) -> "Settings":
        s = cls()
        if path is None:
            return s
        try:
            data = json.loads(held.read_text(Path(path), tries))
        except FileNotFoundError:
            return s
        except ValueError:            # cut short or garbled (e.g. the PC switched off mid-save)
            return cls._damaged(Path(path))
        except OSError as e:          # held by another program, or no access: not damaged, leave it alone
            log.warning("settings held by another program; the usual ones for now",
                        extra={"path": str(path), "error": repr(e)})
            s.welcome_seen = True     # someone with a settings file is not new
            s.unread, s._base = True, asdict(s)
            return s
        if not isinstance(data, dict):
            return cls._damaged(Path(path))
        if data and "welcome_seen" not in data:
            s.welcome_seen = True     # settings from before 2.6: someone who already uses Split+
        for f in fields(cls):
            key = FEED_KEY if f.name == "update_feed_url" else f.name
            if key not in data:
                continue
            val = data[key]
            default = getattr(s, f.name)
            try:
                if isinstance(default, bool):
                    val = bool(val)
                elif isinstance(default, (int, float)):
                    val = float(val)
                else:
                    val = str(val)
            except (TypeError, ValueError):
                continue
            setattr(s, f.name, val)
        try:
            version = int(data.get("settings_version", 0))
        except (TypeError, ValueError):
            version = 0
        if version < 2 and s.preset == Preset.HIGH_CRISP.value:   # the old default: moved once
            s.preset = Preset.LOSSLESS.value
            log.info("quality setting moved to the 2.4 default", extra={"was": Preset.HIGH_CRISP.value})
        s.settings_version = max(version, SETTINGS_VERSION)
        s._repair()
        return s

    @classmethod
    def _damaged(cls, path: Path) -> "Settings":
        """A damaged file: set it aside (never deleted, never written over), start from the
        defaults and say so once. Someone with a settings file is not new: no welcome card."""
        s = cls()
        s.welcome_seen = True
        kept = set_aside(path)
        s.reset_reason = ("Your settings file was damaged, so Split+ went back to the usual "
                          "settings. Please check the Output tab.")
        if kept is not None:
            s.reset_reason += f" The damaged file was kept as {kept.name}."
        log.warning("settings file was damaged; kept aside and using defaults",
                    extra={"path": str(path), "kept_as": str(kept) if kept else ""})
        return s

    def catch_up(self, path: Path, tries: int | None = None) -> bool:
        """His file was held when Split+ started: read it now, keeping what he changed since.
        False = still held."""
        his = Settings.load(path, tries)
        if his.unread:
            return False
        for name, now in asdict(self).items():
            if now == self._base.get(name):
                setattr(self, name, getattr(his, name))
        self.unread, self.reset_reason = False, his.reset_reason
        log.info("settings read after they were held")
        return True

    def save(self, path: Path | None) -> None:
        """Atomic write; keeps keys written by other parts (and newer versions). Raises OSError
        when another program holds the file; nothing is written then."""
        if path is None:
            return
        path = Path(path)
        if self.unread and not self.catch_up(path, 1):
            raise held.Busy("the settings file is held by another program")
        try:
            data = json.loads(held.read_text(path, 1))
            if not isinstance(data, dict):
                raise ValueError("not a settings object")
        except FileNotFoundError:
            data = {}
        except ValueError:            # damaged: keep a copy before it is written over
            set_aside(path)
            data = {}
        mine = asdict(self)
        feed = mine.pop("update_feed_url")
        data.update(mine)
        if self.part_layout == PartLayout.CHAPTER.value:       # as always: the file says nothing new
            data.pop("part_layout", None)
        if not self.new_screens:
            data.pop("new_screens", None)
        if feed:
            data[FEED_KEY] = feed
        else:
            data.pop(FEED_KEY, None)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix="settings.", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def _repair(self) -> None:
        """Unknown values (hand-edited file, older version) fall back to the default."""
        if self.preset not in {p.value for p in Preset}:
            self.preset = Preset.LOSSLESS.value
        if self.compression not in {c.value for c in Compression}:
            self.compression = Compression.IDENTICAL.value
        if self.paper_layout not in {p.value for p in PaperLayout}:
            self.paper_layout = PaperLayout.SEPARATE.value
        if self.mid_page not in {m.value for m in MidPage}:
            self.mid_page = MidPage.CROP.value
        if self.part_layout not in {p.value for p in PartLayout}:
            self.part_layout = PartLayout.CHAPTER.value
        if self.if_split not in {v for _, v in IF_SPLIT_CHOICES}:
            self.if_split = "ask"
        if self.max_mb < 0:
            self.max_mb = 0
        if "{num}" not in self.chapter_pattern and "{title}" not in self.chapter_pattern:
            self.chapter_pattern = NAMING_CHOICES[0][1]
        if "{pnum}" not in self.part_pattern and "{part}" not in self.part_pattern:
            self.part_pattern = PART_NAMING_CHOICES[0][1]

    # ---- for the exporter --------------------------------------------------
    def export_options(self) -> ExportOptions:
        kw: dict[str, Any] = {}
        if part_folders_supported():          # the exporter's `part_folders` option is added separately
            kw["part_folders"] = bool(self.part_folders)
        return ExportOptions(preset=Preset(self.preset), chapter_pattern=self.chapter_pattern,
                             paper_layout=PaperLayout(self.paper_layout), max_mb=float(self.max_mb),
                             include_front_matter=bool(self.include_front_matter),
                             mid_page=MidPage(self.mid_page), bookmarks=bool(self.bookmarks),
                             subsection_files=bool(self.subsection_files), index_file=bool(self.index_file),
                             searchable_text=bool(self.searchable_text), part_pattern=self.part_pattern,
                             part_layout=PartLayout(self.part_layout),
                             compression=Compression(self.compression), **kw)

    def names(self) -> list[str]:
        """His part names, in order, blanks and repeats left out (at most 30). Each is written
        as the one list has it ("Exercise" -> "Exercises"); the old default list he never
        changed is the new one (18 Dec 2026)."""
        lines = [" ".join(x.split()) for x in str(self.part_names or "").splitlines() if x.strip()]
        if tuple(lines) == partnames.OLD_DEFAULT:
            lines = list(partnames.FIRST)
        out: list[str] = []
        for line in lines:
            n = partnames.typed(line)[:60]
            if n and n.lower() not in {x.lower() for x in out}:
                out.append(n)
        return out[:30]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def bookmarks_supported() -> bool:
    """The exporter has had a `bookmarks` option since the extras landed; kept for the Output tab."""
    return "bookmarks" in {f.name for f in fields(ExportOptions)}


def part_folders_supported() -> bool:
    """True once the exporter has a `part_folders` option (being added elsewhere); until then the box is greyed."""
    return "part_folders" in {f.name for f in fields(ExportOptions)}
