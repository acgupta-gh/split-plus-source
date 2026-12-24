"""Random work on a made-up book, exported and opened again, round after round (24 Dec 2026): what he
decided comes back, what he was not asked is asked, Undo learned gives the plan as Split+ found it, and
Undo and Redo lead back to exactly where they were, also when the page checks answer half-way.
The seeds are fixed: a failure names its seed and the steps that led to it. Off-screen."""
import collections
import os
import random
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402
from PySide6.QtCore import QUrl  # noqa: E402

from splitplus.library import corrections, learned  # noqa: E402
from splitplus.models import Certainty, FixKind  # noqa: E402
from tests.test_redo import whole  # noqa: E402
from tests.test_remembered import FAINT, TILTED, _asked, _calm, _export_anyway, opened  # noqa: E402,F401
from tests.test_ui_wiring import make_backend, make_book, own_appdata, qapp, wait_until  # noqa: E402,F401

SEEDS = range(int(os.environ.get("SPLITPLUS_SEED", 1)), int(os.environ.get("SPLITPLUS_SEED", 1)) + int(
    os.environ.get("SPLITPLUS_SEEDS", 8)))
PAGES = 12


def _effect(e) -> dict:
    f = e.plan.fixes
    return {"out": sorted(x.page for x in f if x.kind == FixKind.DROP_BLANK and x.applied),
            "turned": sorted((x.page, x.rotate_degrees) for x in f if x.kind == FixKind.ROTATE and x.applied),
            "cleaned": sorted(x.page for x in f if x.kind == FixKind.CLEAN and x.applied),
            "twice": [k for k, n in collections.Counter((x.page, x.kind) for x in f).items() if n > 1],
            "edits": e.plan.page_edits.to_dict(),
            "starts": [(s.start_page, round(s.start_y, 3), s.title, s.number, s.included, s.end_page)
                       for s in e.plan.sections],
            "parts": [(x.start_page, x.short or x.title, x.by_hand) for s in e.plan.sections for x in s.subsections]}


def _book_state(b, e) -> dict:
    w = whole(b, e)
    for k in ("taken", "dismissed", "table"):        # notes about the steps, not the book
        w.pop(k)
    for s in w["sections"]:
        for x in s["subsections"]:
            x.pop("group")          # which row of the parts plan it is in: stamped when the plan is put back
    return w


def _unlike(a, b, at: str = "") -> list:
    """Where two such states differ, in short."""
    if a == b:
        return []
    if isinstance(a, dict) and isinstance(b, dict):
        return [x for k in a for x in _unlike(a[k], b.get(k), f"{at}.{k}")]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and a and isinstance(a[0], dict):
        return [x for i, (p, q) in enumerate(zip(a, b)) for x in _unlike(p, q, f"{at}[{i}]")]
    return [f"{at}: {a!r} not {b!r}"]


class Walk:
    """One seed: random steps, exports and openings of the same book."""

    def __init__(self, seed, opened, rescan):  # noqa: F811
        self.r, self.opened, self.rescan = random.Random(seed), opened, rescan
        self.seed, self.did, self.rounds = seed, [], 0
        self.b = self.e = self.gate = None
        self.seen: set[str] = set()              # every question that was open at some time

    def said(self) -> str:
        return f"seed {self.seed}: {self.did}"

    def open(self, slow: bool = False) -> None:
        found = self.opened.found
        if self.b is not None:
            self.b.shutdown()
        inspect, self.gate = found.inspect, threading.Event() if slow else None
        if slow:
            gate = self.gate
            found.inspect = lambda *a: (gate.wait(60), inspect(*a))[1]
        try:
            self.b, self.e, _ = self.opened(calm=not slow)
        finally:
            found.__dict__.pop("inspect", None)
        self.did.append("opened, checks running" if slow else "opened")
        self.settle()

    def settle(self) -> None:
        e = self.e
        still = self.gate is not None and not self.gate.is_set()
        assert wait_until(lambda: (e.has_plan and e.parts_done and not e.parts_running and not e.turns_checking
                                   if still else _calm(e)), 30), self.said()
        self.seen |= set(_asked(e))

    def land(self) -> None:
        if self.gate is not None and not self.gate.is_set():
            self.gate.set()
            self.did.append("checks done")
        self.settle()

    def step(self) -> None:
        b, e, r = self.b, self.e, self.r
        page, si = r.randint(1, PAGES), r.randrange(len(e.plan.sections))
        do = r.choice(["out", "out", "keep", "turn", "fix", "page", "no", "yes", "right", "part", "undo", "undo", "redo",
                       "unlearn", "rename", "tick", "move", "rescan", "off", "tilt"])
        self.did.append((do, page, si))
        b.selectSection(si)
        b.selectPage(page)
        if do == "out":
            b.leaveOutPage()
        elif do == "keep":
            b.keepPage()
        elif do == "turn" and page not in {10, *(s.start_page for s in e.plan.sections)}:
            # (a turned page is really read again: not where the made-up part or a chapter begins)
            b.turnPage(r.choice([90, 180, 270]))
        elif do == "fix" and e.plan.fixes:
            b.undoFix(r.randrange(len(e.plan.fixes)))
        elif do == "page" and e.page_doubts:
            b.dismissPageDoubt(r.randrange(len(e.page_doubts)))
        elif do == "no" and e.plan.suggestions:
            b.dismissSuggestion(0)
        elif do == "yes" and e.plan.suggestions:
            b.acceptSuggestion(0)
        elif do == "right":
            b.markLooksRight()
        elif do == "part":
            at = [(i, k) for i, s in enumerate(e.plan.sections) for k, x in enumerate(s.subsections)
                  if x.certainty == Certainty.CHECK]
            if at:
                b.partLooksRight(*at[0])
        elif do == "undo":
            b.undoEdit()
        elif do == "redo":
            b.redoEdit()
        elif do == "unlearn":
            b.undoLearned()
        elif do == "rename":
            b.renameSection(r.choice(["Made Up", "Another"]), r.choice(["", "7"]))
        elif do == "tick" and sum(s.included for s in e.plan.sections) > 1:
            b.toggleIncluded()
        elif do == "move":
            b.movePageBy(r.choice([1, -1]))
        elif do == "rescan":
            b.replaceCurrentPage(QUrl.fromLocalFile(str(self.rescan)))
        elif do == "off":
            b.takeRescanOff()
        elif do == "tilt":
            b.straightenPage(page, r.choice([-3.0, 2.0, 0.0]))
        self.settle()

    def there_and_back(self, first: dict | None) -> None:
        """Every step undone gives the book as it was opened; every step redone, as it is now."""
        b, e = self.b, self.e
        now, n = _book_state(b, e), 0
        while b.undoText:
            b.undoEdit()
            self.settle()
            n += 1
        if first is not None:
            assert not _unlike(_book_state(b, e), first), self.said()
        for _ in range(n):
            b.redoEdit()
            self.settle()
        assert not _unlike(_book_state(b, e), now), self.said()

    def round(self) -> None:
        """Export, open again, and compare."""
        b, e = self.b, self.e
        was, asked = _effect(e), collections.Counter(_asked(e))
        _export_anyway(b)
        self.did.append("export")
        self.open()
        self.rounds += 1
        now, again = _effect(self.e), collections.Counter(_asked(self.e))
        assert not _unlike(now, was), self.said()
        assert not asked - again, self.said()                              # open at the export: asked again
        assert not {q for q in again - asked if q in self.seen}, self.said()     # answered: not asked again


@pytest.fixture
def walks(opened, tmp_path):  # noqa: F811
    found = opened.found
    found.pages = [(2, FAINT), (3, FAINT), (3, TILTED), (6, FAINT), (12, TILTED)]
    found.fixes = [(6, FixKind.ROTATE, 90), (8, FixKind.CLEAN, 0), (11, FixKind.DROP_BLANK, 0)]
    rescan = make_book(tmp_path / "rescan.pdf", ["One page"], per=1, toc=False)
    fresh = Walk(0, opened, rescan)
    fresh.open()
    found_first = _book_state(fresh.b, fresh.e)

    def go(seeds) -> int:
        rounds, w = 0, fresh
        for seed in seeds:
            corrections._path(w.e.plan.fingerprint, w.b._corrections_dir).unlink(missing_ok=True)
            w.b.shutdown()
            w = Walk(seed, opened, rescan)
            for _ in range(2):
                slow = w.r.random() < 0.6
                w.open(slow)
                first = None if slow else _book_state(w.b, w.e)
                for _ in range(w.r.randint(2, 7)):
                    if w.r.random() < 0.25:
                        w.land()
                    w.step()
                w.land()
                w.there_and_back(first)
                w.round()
                if w.e.learned is not None:
                    before = _book_state(w.b, w.e)
                    w.b.undoLearned()
                    w.did.append("undo learned")
                    w.settle()
                    assert not _unlike(_book_state(w.b, w.e), found_first), w.said()
                    w.there_and_back(before)
            rounds += w.rounds
        return rounds
    return go


def test_random_work_comes_back_round_after_round(walks):
    assert walks(SEEDS) == 2 * len(SEEDS)


@pytest.mark.parametrize("fault", ["pages forgotten", "any question of the page", "answers forgotten"])
def test_it_catches_a_planted_fault(walks, monkeypatch, fault):
    if fault == "pages forgotten":
        monkeypatch.setattr(learned, "_put_back_pages", lambda *a: None)
    elif fault == "any question of the page":
        monkeypatch.setattr(learned, "page_answered", lambda d, a: d.page in {x.get("page") for x in a.get("pages") or []})
    else:
        monkeypatch.setattr(learned, "page_answered", lambda d, a: False)
    with pytest.raises(AssertionError, match="seed"):
        walks(SEEDS)
