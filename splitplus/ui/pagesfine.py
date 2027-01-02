"""Page warnings he has looked at and found false: "It's fine" in Bad pages (his "Yes, only the six", 2 Jan 2027).

The page checks are not changed and their report is not touched: this only remembers which of its warnings he has
turned down. A warning is known by all it says (page, kind, words, pages), so another problem on the same page is
still shown, and so is the same page after a new check that finds something else. While the same matter is an open
question the warning stays too: Undo of his answer brings both back.

Kept in small files of its own, one for a book (by its fingerprint), beside the kept open books and never in them:
a book is saved exactly as before, and an older Split+ reads it without knowing of this.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from splitplus.export.safewrite import atomic_write_bytes
from splitplus.library import held
from splitplus.log import get_logger
from splitplus.ui import pagesteps

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry

log = get_logger(__name__)
HELD_S = 5.0
NOT_KEPT = "Split+ could not save that this page is fine, so it may ask again next time."


def key_of(it: Any) -> tuple:
    """All a warning says: the same words about the same pages are the same warning."""
    return (int(it.page), str(getattr(it, "kind", "") or "scan"), str(it.problem), tuple(int(p) for p in getattr(it, "pages", ()) or ()),
            tuple(int(p) for p in getattr(it, "order", ()) or ()))


def question_of(e: "BookEntry", it: Any) -> int:
    """Where the open question about this very warning stands in e.page_doubts, or -1."""
    return next((i for i, d in enumerate(e.page_doubts) if d.page == it.page and str(it.problem) in d.why), -1)


class PagesFine:
    def __init__(self, folder: Path | str | None):
        self.folder = Path(folder) if folder else None          # None: remembered until Split+ closes (tests, demo)
        self._books: dict[str, set[tuple]] = {}
        self._held: dict[str, float] = {}                       # books whose file another program has: when it was last tried

    def _file(self, book: str) -> Path | None:
        return self.folder / (re.sub(r"[^0-9A-Za-z]+", "-", book) + ".json") if self.folder and book else None

    def _of(self, e: "BookEntry") -> set[tuple]:
        book = str(getattr(e.plan, "fingerprint", "") or f"book {e.uid}")
        if book in self._books:
            return self._books[book]
        found, path = None, self._file(book)
        if path is not None:
            if time.monotonic() - self._held.get(book, -HELD_S) < HELD_S:
                return set()
            try:
                found = {(int(a), str(b), str(c), tuple(d), tuple(f)) for a, b, c, d, f in json.loads(held.read_text(path, 2))["fine"]}
            except FileNotFoundError:
                pass
            except held.Busy:                                   # another program has it: nothing is taken for "none"
                self._held[book] = time.monotonic()
                return set()
            except (ValueError, TypeError, KeyError) as ex:     # damaged: the warnings are simply shown again
                log.warning("fine pages not read", extra={"error": str(ex)})
        if found is None:
            if path is not None and not e.quality_done:
                return set()                                    # (the checks have still to answer: looked at again then)
            found = self._answered(e)
        self._books[book] = found
        return found

    @staticmethod
    def _answered(e: "BookEntry") -> set[tuple]:
        """What he answered "Leave it" to before there was an "It's fine": counted once, where nothing is kept yet.
        Only an answer about order or missing pages is clear: for a second copy "yes" and "no" both close it."""
        state = pagesteps.state_of(e)           # (a page he turned, left out or scanned again closes its question too)
        asked = [d for d in e.page_asked if not pagesteps.decided(state, d, answers=False)
                 and not any((d.page, d.why) == (x.page, x.why) for x in e.page_doubts)]
        return {key_of(it) for it in getattr(e.report, "rescan", None) or [] if getattr(it, "kind", "") in ("order", "missing")
                and any(d.page == it.page and str(it.problem) in d.why for d in asked)}

    def is_fine(self, e: "BookEntry", it: Any) -> bool:
        return key_of(it) in self._of(e) and question_of(e, it) < 0

    def put(self, e: "BookEntry", items: list[Any], fine: bool) -> bool:
        """He says these are fine, or takes it back. False: it counts now but could not be saved."""
        book = str(getattr(e.plan, "fingerprint", "") or f"book {e.uid}")
        have = self._of(e)
        keys = {key_of(it) for it in items}
        now = have | keys if fine else have - keys
        known = book in self._books
        self._books[book] = now
        path = self._file(book)
        if path is None:
            return True
        if not known and path.exists():                         # it was held: never written over from what was not read
            self._books.pop(book)
            return False
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(path, json.dumps({"fine": sorted(now)}, ensure_ascii=False, indent=1).encode("utf-8"), overwrite=True)
            return True
        except OSError as ex:
            log.warning("fine pages not saved", extra={"error": str(ex)})
            return False
