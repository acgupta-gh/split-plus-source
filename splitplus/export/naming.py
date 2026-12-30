"""Windows-safe output names: no illegal characters, no reserved device names,
no trailing dots or spaces, and the full path kept under 240 characters."""
from __future__ import annotations

import os
import re
from pathlib import Path

MAX_PATH = 240
# room kept for " - Part 12" and " (12)" added after the name is chosen
SUFFIX_ROOM = len(" - Part 999 (999)")
MIN_STEM = 12
# the folder of a chapter's parts, made shorter so that its files fit in it: what they get, what it keeps
PART_NAME_ROOM, PART_FOLDER_LEN, MIN_PART_FOLDER = 40, 20, 8

_ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x08\x0b\x0c\x0e-\x1f]+')  # tab/newline become plain spaces
_SPACES = re.compile(r"\s+")
_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{p}{n}" for p in ("COM", "LPT") for n in list("0123456789") + ["¹", "²", "³"]
}
_ROMAN = re.compile(r"^(M{0,3})(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$", re.I)
_ROMAN_VAL = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


class PathTooLong(Exception):
    pass


def _tidy(text: str) -> str:
    """Collapse spaces and empty ' - ' separators (left by an empty title)."""
    text = _SPACES.sub(" ", text)
    parts = re.split(r"(?:\s+-)+\s+", f" {text} ")
    text = " - ".join(p.strip() for p in parts if p.strip())
    return text.strip(" .-")


def clean(text: str) -> str:
    """One name component: illegal characters become ' - ', then tidied.
    May return ''."""
    return _tidy(_ILLEGAL.sub(" - ", str(text or "")))


def safe_name(text: str, fallback: str = "Untitled") -> str:
    """A complete file or folder name (without extension), safe on Windows."""
    s = clean(text) or fallback
    if s.split(".")[0].strip().upper() in _RESERVED:
        s = "_" + s
    return s


def parse_number(text: str) -> int | None:
    """'3' -> 3, 'Paper 4' -> 4, 'II' -> 2; None if there is no number."""
    text = (text or "").strip()
    m = re.search(r"\d+", text)
    if m:
        return int(m.group())
    for word in reversed(text.split()):
        if word and _ROMAN.match(word):
            total, prev = 0, 0
            for ch in reversed(word.upper()):
                v = _ROMAN_VAL[ch]
                total = total - v if v < prev else total + v
                prev = max(prev, v)
            return total or None
    return None


def render(pattern: str, book: str, num: int, title: str) -> str:
    p = pattern[:-4] if pattern.lower().endswith(".pdf") else pattern
    out = p.replace("{book}", clean(book)).replace("{num}", f"{num:02d}").replace("{title}", clean(title))
    return safe_name(out)


def room_in(folder: Path) -> int:
    """How long a file's name (without ending) may be in this folder."""
    return MAX_PATH - len(os.path.abspath(folder)) - 1 - SUFFIX_ROOM - len(".pdf")


def fit_folder(folder: Path, pattern: str, book: str, num: int, title: str) -> str:
    """The name of a folder made in `folder` that part files go into. A long chapter title used to
    take all the room, and the export was refused ("path too long") where the chapters alone fit
    (26 Dec 2026): only then the folder's name is made shorter. Every other name stays as it was."""
    name = fit_stem(folder, pattern, book, num, title)
    room = room_in(folder)
    if room - 1 - len(name) >= MIN_STEM:
        return name
    most = max(room - 1 - PART_NAME_ROOM, min(PART_FOLDER_LEN, room - 1 - MIN_STEM))
    if most < MIN_PART_FOLDER:
        raise PathTooLong(
            f"the output folder path is too long for the folders the parts go into "
            f"({len(os.path.abspath(folder))} characters); choose a folder with a shorter path, or use "
            "Export chapters, which still fits")
    return fit_stem(folder, pattern, book, num, title, most)


def fit_stem(folder: Path, pattern: str, book: str, num: int, title: str, most: int = MAX_PATH) -> str:
    """Render the name, shortening the title first and then the book name so
    that folder + name + any part/copy suffix + '.pdf' stays under MAX_PATH
    (and the name itself no longer than `most`)."""
    budget = room_in(folder)
    if budget < MIN_STEM:
        raise PathTooLong(
            f"the output folder path is too long for Windows ({len(os.path.abspath(folder))} characters); "
            "choose a folder with a shorter path")
    budget = min(budget, most)
    stem = render(pattern, book, num, title)
    if len(stem) <= budget:
        return stem
    title = clean(title)
    over = len(stem) - budget
    title = title[: max(0, len(title) - over)].rstrip(" .-")
    stem = render(pattern, book, num, title)
    if len(stem) > budget:
        book = clean(book)
        over = len(stem) - budget
        book = book[: max(1, len(book) - over)].rstrip(" .-")
        stem = render(pattern, book, num, title)
    return safe_name(stem[:budget])


# --- book parts ("Part B: Indian Economic Development")

PART_LABEL_MAX = 40
_PART_WORDS = {"part": "Part", "section": "Section", "unit": "Unit", "book": "Book", "volume": "Volume"}
_NUM_WORDS = {"one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"}
_PART_HEAD = re.compile(r"^\s*(part|section|unit|book|volume)(?:\s+|\s*[-.]\s*|(?=\d))([A-Za-z0-9]+)\b", re.I)


def part_label(title: str) -> str:
    """A short name for a book Part, for file and folder names.

    'Part B: Indian Economic Development' -> 'Part B'; 'Section II ...' ->
    'Section II'; 'Unit 3 ...' -> 'Unit 3'; anything else ('Practice Papers')
    -> the title itself, made safe and cut at a word to 40 characters.
    '' when there is no title."""
    text = clean(title)
    if not text:
        return ""
    m = _PART_HEAD.match(text)
    if m:
        word, tok = _PART_WORDS[m.group(1).lower()], m.group(2)
        roman = re.fullmatch(r"[IVXL]+", tok, re.I) and _ROMAN.match(tok)
        if tok.isdigit() or (len(tok) == 1 and tok.isalpha()) or roman:
            return f"{word} {tok.upper()}"
        if tok.lower() in _NUM_WORDS:
            return f"{word} {tok.capitalize()}"
    if len(text) > PART_LABEL_MAX:
        cut = text[:PART_LABEL_MAX]
        if " " in cut[PART_LABEL_MAX // 2:]:
            cut = cut[: cut.rfind(" ")]
        text = cut.rstrip(" .-")
    return safe_name(text, "Part")


def as_appendix(pattern: str) -> str:
    """The chapter (or part) name pattern for back material without a chapter number:
    '{book} - Ch-{num} - {title}' -> '{book} - Appendix {num} - {title}', '{num} {title}' ->
    'Appendix {num} {title}'. A pattern without {num} stays."""
    for said in ("Ch-{num}", "Chapter {num}", "Ch {num}", "{num}"):
        if said in pattern:
            return pattern.replace(said, "Appendix {num}", 1)
    return pattern


def with_part(pattern: str, label: str) -> str:
    """The name pattern with the Part label after the book name:
    '{book} - Ch-{num} - {title}' -> '{book} - Part B - Ch-{num} - {title}'.
    A pattern without {book} gets the label in front."""
    if not label:
        return pattern
    lit = label.replace("{", "(").replace("}", ")")
    if "{book}" in pattern:
        return pattern.replace("{book}", "{book} - " + lit, 1)
    return f"{lit} - {pattern}"
