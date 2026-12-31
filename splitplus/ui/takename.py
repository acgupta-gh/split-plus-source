"""A name taken from the page (31 Dec 2026, his pick): he presses T, then the heading; its words go into the
name box, where he reads them and presses Enter. Nothing is named by the press itself.

A page with real text gives its own words. A scanned one is read by Windows text recognition around the
place he pressed, on the lane here: the screen never waits for it. What is not readable is said, never guessed."""
from __future__ import annotations

import re
import statistics
from typing import TYPE_CHECKING

import numpy as np
from PySide6.QtCore import Property, QObject, QSize, Signal, Slot
from PySide6.QtGui import QImage

from splitplus.engine.pages import Row, ocr_rows
from splitplus.engine.text import clean_title, letters
from splitplus.log import get_logger
from splitplus.ui.chapterstart import RE_LEAD, _without_number
from splitplus.ui.workers import Lane

if TYPE_CHECKING:
    from splitplus.ui.models import Backend

log = get_logger(__name__)

NOTHING = "No words can be read there. Press the middle of the heading, or type the name."
DRAWN = 2600             # how high the page is drawn to be read (about 220 dots per inch)
BAND = 0.14              # this much of the page above and below the place is read
NEAR = 0.025             # a press this far beside a line still means it
BIG = 1.2                # a heading: this much bigger than the words around it. Only then its other lines go with it


def pick(rows: list[Row], y: float, high: float) -> list[Row]:
    """The line pressed at `y`, with the lines of the same heading right above and below it. `high` turns a
    row's size into a share of the page's height."""
    rows = sorted((r for r in rows if letters(r.text)), key=lambda r: r.y)
    if not rows:
        return []

    def off(r: Row) -> float:
        end = r.y + r.size * high
        return max(r.y - y, y - end, 0.0)
    k = min(range(len(rows)), key=lambda i: off(rows[i]))
    if off(rows[k]) > NEAR:
        return []
    at = rows[k]
    if at.size < BIG * statistics.median(r.size for r in rows):
        return [at]
    out = [at]
    for way in (-1, 1):
        last, i = at, k + way
        while 0 <= i < len(rows) and len(out) < 4:
            r = rows[i]
            gap = (r.y - last.y - last.size * high) if way > 0 else (last.y - r.y - r.size * high)
            if not (0.85 <= r.size / at.size <= 1.18 and gap < 0.8 * at.size * high and r.x0 < last.x1 and last.x0 < r.x1):
                break
            out.insert(0, r) if way < 0 else out.append(r)
            last, i = r, i + way
    return out


def name_of(rows: list[Row], number: str, chapter: bool) -> str:
    """The heading's words as a name. A chapter's loses "Chapter 4" and its own number, as when Split+ names it."""
    out = []
    for r in rows:
        text = r.text if re.search(r"[A-Za-z]{4}", r.text) else r.readable
        out.append(_without_number(RE_LEAD.sub("", text), number) if chapter else text)
    text = clean_title(" ".join(x for x in out if x.strip()))
    return text if re.search(r"[^\W\d_]{2}", text) else ""


def read_picture(img: np.ndarray, y: float) -> tuple[list[Row], float]:
    """(rows around `y`, what turns their size into a share of the page's height). img = the whole page, BGR."""
    from splitplus.ocr.windows import ocr_image
    h, w = img.shape[:2]
    top, end = max(0, round((y - BAND) * h)), min(h, round((y + BAND) * h))
    part = np.ascontiguousarray(img[top:end])
    return ocr_rows(ocr_image(part), h, w, [(0, end - top, top)]), 1.0 / h


def as_array(img: QImage) -> np.ndarray:
    rgb = img.convertToFormat(QImage.Format.Format_RGB888)
    w, h, line = rgb.width(), rgb.height(), rgb.bytesPerLine()
    return np.frombuffer(rgb.constBits(), np.uint8, count=line * h).reshape(h, line)[:, :w * 3].reshape(h, w, 3)[:, :, ::-1].copy()


class TakeName(QObject):
    changed = Signal()
    got = Signal(str, str)               # (the thing it is for, the words)

    def __init__(self, backend: "Backend"):
        super().__init__(backend)
        self.b, self._on, self._reading, self._ask = backend, False, False, 0
        self._lane: Lane | None = None

    on = Property(bool, lambda s: s._on, notify=changed)               # the next press on the page takes its words
    reading = Property(bool, lambda s: s._reading, notify=changed)

    @Slot(bool)
    def set(self, on: bool) -> None:
        self._put(on, False)

    def _put(self, on: bool, reading: bool) -> None:
        if (on, reading) != (self._on, self._reading):
            if not reading:
                self._ask += 1                       # (what is still being read is not wanted any more)
            self._on, self._reading = on, reading
            self.changed.emit()

    @Slot(str, float)
    def take(self, address: str, y: float) -> None:
        """The place pressed: `address` = the picture of the page as it stands on the screen."""
        w, head = self.b.workVm, address.removeprefix("image://pages/")
        f = w.front
        if self._reading or not head or "/" not in head or not f["boxes"]["show"]:
            return
        self._ask += 1
        ask, key, number, chapter = self._ask, f["key"], str(f["boxes"].get("number") or ""), f["boxes"]["kind"] != "part"
        self._on, self._reading = True, True
        self.changed.emit()
        if self._lane is None:
            self._lane = Lane("take-name")

        def work() -> None:
            try:
                name = self._words(head, y, number, chapter)
            except Exception:  # noqa: BLE001  the page is damaged, no text recognition here: he types it
                log.exception("no name read from the page")
                name = ""
            self.b._post(lambda: self._told(ask, key, name))
        self._lane.submit(work)

    def _told(self, ask: int, key: str, name: str) -> None:
        if ask != self._ask:
            return
        if name and self.b.workVm.front["key"] == key:
            self._put(False, False)
            self.got.emit(key, name)
            return
        self._put(not name, False)                   # nothing there: he can press another place
        if not name:
            self.b.message.emit(NOTHING)

    def _words(self, head: str, y: float, number: str, chapter: bool) -> str:
        place, _, query = head.partition("?")
        uid, page = (int(x) for x in place.split("/"))
        pages, name = self.b.provider, ""
        rows, high, scan = pages.text_of(uid, page) if query in ("", "clean=1") else ([], 1.0, True)
        if rows and not scan:
            name = name_of(pick(rows, y, high), number, chapter)
        if not name:                                 # a scan: its hidden text is often worse than what can be seen
            try:
                img = as_array(pages.requestImage(head, None, QSize(0, DRAWN)))
                name = name_of(pick(*_at(read_picture(img, y), y)), number, chapter)
            except Exception:  # noqa: BLE001
                log.exception("the page's picture could not be read")
        if not name and rows and scan:
            name = name_of(pick(rows, y, high), number, chapter)
        return name

    def shutdown(self) -> None:
        self._ask += 1
        if self._lane is not None:
            self._lane.stop()


def _at(got: tuple[list[Row], float], y: float) -> tuple[list[Row], float, float]:
    return got[0], y, got[1]
