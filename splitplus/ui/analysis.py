"""Which chapter finder the window uses.

The real one is `splitplus.engine.analyze` (being built separately). Until it
can be imported, the window uses STAND_IN below, so the app still runs end to
end: it takes the PDF's top-level bookmarks as chapters, or makes the whole
book one section. The interface is the same, so the real engine drops in with
no change to the screens.

    analyze(pdf_path, mode_hint=None, progress=None, cancel=None) -> BookPlan
    progress(fraction 0-1, text); cancel() -> bool.
    Cancelling returns a partial plan (cancelled=True), never raises.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import pymupdf

from ..fingerprint import fingerprint
from ..log import get_logger
from ..models import BookMode, BookPlan, Certainty, Section, SectionKind

log = get_logger(__name__)

Analyzer = Callable[..., BookPlan]
STAND_IN_NOTE = "Stand-in chapter finder (bookmarks or one section): the real engine is not installed."


def get_analyzer() -> tuple[Analyzer, bool]:
    """(analyze function, True if it is the real engine)."""
    try:
        from splitplus.engine import analyze  # type: ignore[import-not-found]
        return analyze, True
    except ModuleNotFoundError as e:
        if e.name not in ("splitplus.engine",):
            log.exception("the chapter finder could not be loaded; using the stand-in")
        return stand_in_analyze, False
    except Exception:  # a broken engine must not stop the app from opening
        log.exception("the chapter finder could not be loaded; using the stand-in")
        return stand_in_analyze, False


def _is_cancelled(cancel: Any) -> bool:
    if cancel is None:
        return False
    if hasattr(cancel, "is_set"):
        return bool(cancel.is_set())
    return bool(cancel())


def stand_in_analyze(pdf_path: str | Path, mode_hint: str | None = None,
                     progress: Callable[[float, str], None] | None = None,
                     cancel: Any = None) -> BookPlan:
    """STAND-IN, not the real engine: bookmarks as chapters, else one section."""
    def tick(f: float, text: str) -> None:
        if progress:
            progress(f, text)

    path = Path(pdf_path)
    tick(0.05, "Opening the book")
    fp = fingerprint(path)
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise ValueError("the PDF is password-protected")
        n = doc.page_count
        toc = doc.get_toc(simple=True)
    plan = BookPlan(str(path), fp, n, BookMode.TEXTBOOK, notes=[STAND_IN_NOTE])
    if _is_cancelled(cancel):
        plan.cancelled = True  # type: ignore[attr-defined]
        return plan
    tick(0.5, "Reading the bookmarks")
    starts: list[tuple[int, str]] = []
    for level, title, page in toc:
        if level == 1 and 1 <= page <= n and (not starts or page > starts[-1][0]):
            starts.append((page, str(title).strip()))
    if starts:
        if starts[0][0] > 1:
            plan.sections.append(Section(1, starts[0][0] - 1, SectionKind.FRONT_MATTER, "Front matter",
                                         source="bookmarks"))
        for i, (page, title) in enumerate(starts):
            end = starts[i + 1][0] - 1 if i + 1 < len(starts) else n
            plan.sections.append(Section(page, end, SectionKind.CHAPTER, title or f"Chapter {i + 1}",
                                         str(i + 1), source="bookmarks"))
    else:
        plan.sections.append(Section(1, n, SectionKind.CHAPTER, path.stem, "1", Certainty.CHECK,
                                     why="No bookmarks, and the chapter finder is not installed in this "
                                         "build: the whole book is one file for now.",
                                     source="stand-in"))
    tick(1.0, "Done")
    return plan
