"""Plain result shapes for OCR, independent of the engine that produced them.

All boxes are in pixels of the image that was passed in (x, y = top-left).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OcrWord:
    text: str
    x: float
    y: float
    w: float
    h: float


@dataclass(frozen=True)
class OcrLine:
    text: str
    words: tuple[OcrWord, ...]
    x: float
    y: float
    w: float
    h: float

    @property
    def height(self) -> float:
        """Typical letter height of the line: the median word-box height.

        The median keeps one tall word (a bracket, a capital-only word) from
        making body text look like a heading.
        """
        hs = sorted(wd.h for wd in self.words)
        if not hs:
            return 0.0
        mid = len(hs) // 2
        return hs[mid] if len(hs) % 2 else (hs[mid - 1] + hs[mid]) / 2


@dataclass(frozen=True)
class OcrResult:
    lines: tuple[OcrLine, ...] = ()
    width: int = 0               # size of the image that was passed in
    height: int = 0
    angle: float | None = None   # text skew the engine detected, degrees
    language: str = ""
    dpi: float | None = None     # set by ocr_page_strip: pixels / (dpi/72) = PDF points

    @property
    def text(self) -> str:
        return "\n".join(ln.text for ln in self.lines)

    @property
    def words(self) -> list[OcrWord]:
        return [wd for ln in self.lines for wd in ln.words]

    def __bool__(self) -> bool:
        return bool(self.lines)
