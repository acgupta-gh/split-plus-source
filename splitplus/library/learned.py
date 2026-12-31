"""Learned layouts (Split+ 2.1, part 2): his earlier fixes applied to a new plan.

Two kinds, both built only from his own exported corrections (corrections.py),
never from the test key, so this is not the engine fitting itself:

1. SAME BOOK (same fingerprint, same page count): the starts he exported last
   time are put back exactly: starts he removed are joined to the one before,
   starts he added or moved are cut there, titles and kinds he changed are
   used, sections he left out stay left out.
2. SAME PUBLISHER (his COC names: publisher + book type, other books): a
   start shift he made consistently ("the chapter really begins one page
   before where Split+ put it") becomes a rule when he made that same shift at
   least RULE_MIN times AND for at least RULE_SHARE of that kind of start in
   those books. It is then applied to each start of that kind in the new book
   where the move keeps the plan valid.

With the same book also come the pages he left out, the page fixes he undid and the
questions he answered (24 Dec 2026). An answer counts for the same question only: the
same page (and place, for a part) with the same doubt; another doubt there is asked.
A publisher's rule never carries an answer. A chapter file he split has a record of its
own (chapter_file): only his work on it comes back, never a rule or a chapter start.

Never silent: every changed section gets source "learned", certainty SURE
and a reason line; the caller shows a notice and offers Undo (the plan as the
engine made it is kept by the caller). If applying would leave the plan
invalid (plan.check() not empty), nothing is applied.
"""
from __future__ import annotations

import copy
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from splitplus import backmatter
from splitplus.library import corrections, held
from splitplus.engine.plan import RE_NEXT_PART
from splitplus.library.coc import parse_coc_name
from splitplus.log import get_logger
from splitplus.models import TOP_SAME, BookPlan, Certainty, FixKind, Section, SectionKind, SubKind, SubSection
from splitplus.subsections import partnames

log = get_logger(__name__)

SOURCE = "learned"
WHY_BOOK = "learned from your earlier fix of this book"
# asked once (his answer goes into the export record): a second part of the back material that an
# older Split+ offered him as a chapter (30 Dec 2026)
PART_OF_BACK = ("Your last export began a chapter here, but the book's own contents page has this page inside "
                "“{t}”. Yes keeps it a chapter of its own; no puts the two together again.")
WHY_PUB = "learned from your earlier fixes of {pub} books"
RULE_MIN = 3          # the same shift made at least this many times...
RULE_SHARE = 0.8      # ...and for at least this share of that kind of start
MAX_SHIFT = 3         # corrections.MOVE_REACH: a bigger jump is not a "move"


@dataclass
class ShiftRule:
    kind: str             # SectionKind value
    shift: int            # pages: -1 = one page earlier
    made: int             # times he made it
    of: int               # engine starts of that kind in those books
    books: int


@dataclass
class Learned:
    changes: list[str] = field(default_factory=list)    # plain lines, one per change
    origin: str = ""                                    # "book" / "publisher" / ""
    rules: list[ShiftRule] = field(default_factory=list)
    turns: dict[int, int] = field(default_factory=dict)  # same book: page -> degrees he exported (2.4)
    turns_not_his: set[int] = field(default_factory=set)  # ... of which Split+'s own then (known since 2.9.2)
    page_edits: object = None   # same book: his moved / replaced / inserted pages (2.10), a PageEdits
    busy: bool = False          # his record of this book is held by another program: nothing was applied
    # same book (24 Dec 2026): single pages he left out, the page checks' fixes he undid
    # (corrections.undone_of), the questions he answered (corrections.answers_of), and all of
    # it in plain words
    left_out: list[int] = field(default_factory=list)
    undone: list = field(default_factory=list)
    answers: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    parts_by: int = 0           # same book: which part finder that export's parts are from (finder.FINDER; 0 = not said)

    @property
    def count(self) -> int:
        return len(self.changes) + len(self.notes)

    @property
    def applied(self) -> bool:
        """Something of his is in the plan (not: only a word about what could not be put back)."""
        return bool(self.changes or self.left_out or self.undone or self.answers or self.turns
                    or self.page_edits is not None)

    def message(self, book: str) -> str:
        if not self.count:
            return ""
        n = len(self.changes)
        what = "your fix" if n == 1 else f"{n} of your fixes"
        where = "this book" if self.origin == "book" else "books from this publisher"
        said = ([f"{what} from {where} applied, marked 'learned'"] if n else []) + self.notes
        return (f"'{book}': {'; '.join(said)}."
                + (" Undo learned puts back the plan as Split+ found it." if self.applied else ""))


# ------------------------------------------------------------------ plan edits

def _kind(value: str) -> SectionKind | None:
    try:
        return SectionKind(value)
    except ValueError:
        return None


def _mark(s: Section, why: str, sure: bool = True) -> None:
    """Label a learned change. His own choice for this book is SURE; a rule learned from
    OTHER books (sure=False) keeps the engine's doubt, so a CHECK start still needs him."""
    s.source, s.why = SOURCE, why
    if sure:
        s.certainty = Certainty.SURE


def _mark_changed(s: Section) -> None:
    """His name, number, kind or tick is back on a start Split+ found itself: that is no answer to
    its doubt about where the chapter begins, so the doubt stays and is asked (24 Dec 2026)."""
    s.source = SOURCE
    if s.certainty != Certainty.CHECK:
        s.why = WHY_BOOK


def _pairs_by_object(secs: list[Section]) -> dict[int, Section]:
    return {id(s): secs[s.paired_with] for s in secs
            if s.paired_with is not None and 0 <= s.paired_with < len(secs)}


def _restore_pairs(secs: list[Section], pairs: dict[int, Section]) -> None:
    where = {id(s): i for i, s in enumerate(secs)}
    for s in secs:
        partner = pairs.get(id(s))
        s.paired_with = where.get(id(partner)) if partner is not None else None


def _join_into_previous(secs: list[Section], i: int) -> None:
    prev, s = secs[i - 1], secs[i]
    prev.end_page, prev.end_y = s.end_page, s.end_y
    prev.subsections = prev.subsections + s.subsections
    del secs[i]


def _cut(secs: list[Section], i: int, page: int, y: float, kind: SectionKind, title: str) -> Section:
    """Cut section i so a new section starts at (page, y)."""
    s = secs[i]
    at = (page, y)
    new = Section(start_page=page, end_page=s.end_page, kind=kind, title=title or s.title,
                  included=s.included, start_y=y, end_y=s.end_y, part=s.part, back=s.back,
                  subsections=[x for x in s.subsections if (x.start_page, x.start_y) >= at])
    s.subsections = [x for x in s.subsections if (x.start_page, x.start_y) < at]
    if y > 0.0:
        s.end_page, s.end_y = page, y
    else:
        s.end_page, s.end_y = page - 1, 1.0
    secs.insert(i + 1, new)
    return new


def _carry_over(old: Section, new: Section, pairs: dict[int, Section]) -> None:
    """A moved start is the same chapter or paper, one page off: it keeps its printed number,
    its Part and its paper <-> scheme partner (the move is replayed as a join and a cut)."""
    new.number = new.number or old.number
    new.part = old.part or new.part
    if id(old) in pairs:
        pairs[id(new)] = pairs.pop(id(old))
    for k, partner in pairs.items():
        if partner is old:
            pairs[k] = new


def _index_containing(secs: list[Section], page: int, y: float) -> int | None:
    """The section a new start at (page, y) would cut: after its start, inside its end."""
    at = (page, y)
    for i, s in enumerate(secs):
        inside = at < (s.end_page, s.end_y) if y > 0.0 else page <= s.end_page
        if (s.start_page, s.start_y) < at and inside:
            return i
    return None


# ------------------------------------------------------------------ 1. same book

def _last_session(rec: dict, chapter_file: bool = False) -> dict | None:
    """His last export of it, as a book or (chapter_file) as a chapter file cut into parts."""
    sessions = [s for s in (rec.get("sessions") or []) if isinstance(s, dict) and s.get("final_starts")
                and corrections.is_chapter_file(s) is chapter_file]
    return sessions[-1] if sessions else None


def apply_same_book(plan: BookPlan, rec: dict, chapter_file: bool = False) -> list[str]:
    """Make the plan's starts what he exported last time. Edits plan; returns change lines."""
    last = _last_session(rec, chapter_file)
    if last is None or int(rec.get("page_count") or 0) != plan.page_count:
        return []
    target: dict[int, dict] = {}
    for d in last["final_starts"]:
        try:
            target[int(d["page"])] = d
        except (KeyError, TypeError, ValueError):
            continue
    if not target:
        return []
    left_out = {int(p) for p in (last.get("left_out") or []) if isinstance(p, int)}
    secs = plan.sections
    pairs = _pairs_by_object(secs)
    # what he did, in his terms (a start moved two pages is one fix, not a join and a cut)
    diff = corrections.diff_starts(
        corrections.starts_of(secs),
        [corrections.Start(p, str(d.get("kind") or "chapter"), str(d.get("title") or "")) for p, d in target.items()])
    joined: set[int] = set()
    cut: set[int] = set()
    changes: list[str] = []

    # starts he took away: join them to the section before (whose own start he did not touch,
    # so it keeps its badge)
    removed: dict[int, Section] = {}
    i = 1
    while i < len(secs):
        p = secs[i].start_page
        if p not in target and not any(s.start_page == p for s in secs[:i]):
            removed[p] = secs[i]
            _join_into_previous(secs, i)
            joined.add(p)
            continue
        i += 1
    # starts he made or moved: cut there
    have = {s.start_page for s in secs}
    made: dict[int, Section] = {}
    for p in sorted(set(target) - have):
        d = target[p]
        kind = _kind(str(d.get("kind") or "chapter")) or SectionKind.CHAPTER
        y = float(d.get("y") or 0.0)
        y = y if 0.0 <= y < 1.0 else 0.0
        j = _index_containing(secs, p, y)
        if j is None:
            continue
        made[p] = _cut(secs, j, p, y, kind, str(d.get("title") or ""))
        _mark(made[p], WHY_BOOK)
        made[p].start_said = d.get("said") is True
        if made[p].back and RE_NEXT_PART.match(made[p].title):
            made[p].certainty = Certainty.CHECK
            made[p].why = PART_OF_BACK.format(t=secs[j].title)
        cut.add(p)
    changes += _put_back_places(secs, target)
    for m in diff.moved:
        if m["from"] in joined and m["to"] in cut:
            changes.append(f"p. {m['from']} -> p. {m['to']}: '{m['title']}' moved")
            _carry_over(removed[m["from"]], made[m["to"]], pairs)
    moved_from = {m["from"] for m in diff.moved}
    moved_to = {m["to"] for m in diff.moved}
    changes += [f"p. {r['page']}: '{r['title']}' is not a start" for r in diff.removed
                if r["page"] in joined and r["page"] not in moved_from]
    changes += [f"p. {a['page']}: '{a['title']}' starts here" for a in diff.added
                if a["page"] in cut and a["page"] not in moved_to]
    # numbers: a start he made has the one he exported; elsewhere only one he typed or cleared
    # himself is put back, so a number Split+ reads better now is not made worse
    for p, s in made.items():
        if p not in moved_to and isinstance(target[p].get("number"), str):
            s.number = target[p]["number"].strip()
    his = {r.get("page"): r.get("to") for r in last.get("renumbered") or [] if isinstance(r, dict)}
    for s in secs:
        no = his.get(s.start_page)
        if isinstance(no, str) and no.strip() != (s.number or "").strip():
            changes.append(f"p. {s.start_page}: " + (f"number '{no.strip()}'" if no.strip() else "no number"))
            s.number = no.strip()
            _mark_changed(s)
    # titles, kinds and left-out choices on starts both have
    for s in secs:
        d = target.get(s.start_page)
        if d is None:
            continue
        t = str(d.get("title") or "")
        if t.strip() and t.strip() != (s.title or "").strip():
            changes.append(f"p. {s.start_page}: renamed '{t}'")
            s.title = t
            _mark_changed(s)
        k = _kind(str(d.get("kind") or ""))
        if k is not None and k != s.kind:
            changes.append(f"p. {s.start_page}: '{s.title}' is a {k.value.replace('_', ' ')}")
            s.kind = k
            _mark_changed(s)
        out = s.start_page in left_out
        if out == s.included:
            s.included = not out
            changes.append(f"p. {s.start_page}: '{s.title}' " + ("left out" if out else "exported"))
            _mark_changed(s)
    _restore_pairs(secs, pairs)
    parts = last.get("parts") if isinstance(last.get("parts"), dict) else {}
    old_rule = int(parts.get("rule") or 1) < PARTS_RULE
    changes += _put_back_parts(secs, last.get("hand_parts") or [])
    if not old_rule:
        changes += _put_back_parts_plan(plan, parts)
    end = next((i for i, s in enumerate(secs) if s.start_page == parts.get("chapters_end")
                and s.kind in (SectionKind.CHAPTER, SectionKind.APPENDIX)), None)
    if end is not None:                              # "Chapters end here" (30 Dec 2026)
        backmatter.end_at(secs, end)
        changes.append(f"p. {secs[end].start_page}: '{secs[end].title}' is the last chapter")
    return changes


def _put_back_places(secs: list[Section], target: dict[int, dict]) -> list[str]:
    """Starts he put at a place on their page (part-way down, or at its top against what Split+ measures)."""
    out = []
    for prev, s in zip(secs, secs[1:]):
        d = target.get(s.start_page) or {}
        if d.get("said") is not True or s.start_said:
            continue
        p, y = s.start_page, float(d.get("y") or 0.0)
        joined = prev.end_page == p - 1 and prev.end_y >= 1.0 and s.start_y <= 0.0
        if not 0.0 <= y < 1.0 or not joined or prev.start_page >= p or y > 0.0 and any(
                x is not s and x.start_page == p for x in secs) or (p, y) >= (s.end_page, s.end_y):
            continue
        s.start_said = True
        if y > 0.0:
            s.start_y = y
            prev.end_page, prev.end_y = p, y
            parts = sorted(prev.subsections + s.subsections, key=lambda x: (x.start_page, x.start_y))
            prev.subsections = [x for x in parts if (x.start_page, x.start_y) < (p, y)]
            s.subsections = [x for x in parts if (x.start_page, x.start_y) >= (p, y)]
            out.append(f"p. {p}: '{s.title}' begins part-way down")
        _mark_changed(s)
    return out


# 2: the finder's guesses keep cutting beside his lines, Section.hand_only, dropped lines and
# the parts plan's names (18 Dec 2026). A record without it (2.4-2.12) cut a chapter that had
# a line of his ONLY at his lines, and such a chapter went on that way (Section.hand_only) until
# 30 Dec 2026: his "Drop the old rule", since parts found later never got a file there. Nothing
# sets hand_only any more; his lines stay where they are and what Split+ finds is cut too.
PARTS_RULE = 2


def _put_back_parts_plan(plan: BookPlan, parts: dict) -> list[str]:
    """The parts plan of his last export: the lines he
    removed (a guess found there again stays away) and the names / cut of each kind (given
    to the guesses the part search finds)."""
    secs = plan.sections
    out: list[str] = []
    for key, value in (("whole", True), ("not_whole", False)):     # "Keep whole, no parts" (19 Dec 2026)
        pages = {int(p) for p in parts.get(key) or [] if str(p).lstrip("-").isdigit()}
        for s in secs:
            if s.kind == SectionKind.CHAPTER and s.start_page in pages and s.keep_whole is None:
                s.keep_whole = value
                if value:
                    out.append(f"p. {s.start_page}: '{s.title}' kept whole, no parts")
    for d in parts.get("dropped") or []:
        try:
            page, y = int(d[0]), float(d[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        j = next((i for i, s in enumerate(secs) if s.start_page <= page <= s.end_page
                  and (s.start_page, s.start_y) <= (page, y) <= (s.end_page, s.end_y)), None)
        if j is not None:
            secs[j].dropped_parts = list(secs[j].dropped_parts or []) + [[page, round(y, 4)]]
    n = 0
    for d in parts.get("parts_left_out") or []:      # parts he left out of the export (24 Dec 2026)
        try:
            page, y = int(d[0]), float(d[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        s = next((s for s in secs if s.kind == SectionKind.CHAPTER
                  and (s.start_page, s.start_y) <= (page, y) < (s.end_page, s.end_y)), None)
        if s is None:
            continue
        n += 1
        line = next((x for x in s.subsections if x.by_hand and x.start_page == page and abs(x.start_y - y) < TOP_SAME), None)
        if line is not None:
            line.left_out = True
        elif page == s.start_page and abs(y - s.start_y) < TOP_SAME:
            s.first_left_out = True
        else:                                        # a guess: the part search has not found it yet
            s.left_out_at = list(s.left_out_at or []) + [[page, round(y, 4)]]
    if n:
        out.append(f"{n} part{'' if n == 1 else 's'} left out again")
    for d in parts.get("none_of") or []:             # "Not in this chapter" (31 Dec 2026)
        try:
            page, kind = int(d[0]), str(d[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        s = next((s for s in secs if s.kind == SectionKind.CHAPTER and s.start_page == page), None)
        if s is not None and kind and kind not in s.none_of:
            s.none_of = [*s.none_of, kind]
    ones = sorted({str(k) for k in parts.get("one_file") or [] if isinstance(k, str) and k})
    if ones:                                         # "One file" in the parts plan (27 Dec 2026)
        for s in secs:
            if s.kind == SectionKind.CHAPTER:
                s.one_file = list(ones)
        out.append(f"one file in each chapter again for {', '.join(ones)}")
    rules = parts.get("rules")
    if isinstance(rules, dict) and rules:
        plan.parts_rules = {str(k): dict(v) for k, v in rules.items() if isinstance(v, dict)}
        renamed = {kind for k, v in plan.parts_rules.items() if (kind := k.removeprefix(partnames.AFTER).partition("|")[0])
                   and (v.get("short") and v.get("short") != kind or v.get("cut") is False)}
        if renamed:
            out.append(f"your parts plan put back ({len(renamed)} kind{'s' if len(renamed) != 1 else ''} of part)")
    return out


def _subkind(value: str) -> SubKind:
    try:
        return SubKind(value)
    except ValueError:
        return SubKind.THEORY


def _put_back_parts(secs: list[Section], parts: list) -> list[str]:
    """The part lines he drew last time, each into the chapter that now holds it (2.4).
    A line at a chapter's own start, or one already there, is not added again."""
    changes: list[str] = []
    for d in parts:
        try:
            page, y = int(d["page"]), float(d["y"])
        except (KeyError, TypeError, ValueError):
            continue
        if not 0.0 <= y < 1.0:
            continue
        j = _index_containing(secs, page, y)
        if j is None:
            continue
        s = secs[j]                      # (a line at a chapter's own top finds no chapter: its first part begins there anyway)
        subs = s.subsections
        if any(sub.start_page == page and abs(sub.start_y - y) < TOP_SAME and sub.by_hand for sub in subs):
            continue
        # a guess of the finder at the same place gives way to his line
        subs[:] = [sub for sub in subs if not (sub.start_page == page and abs(sub.start_y - y) < TOP_SAME)]
        title = str(d.get("title") or "")
        subs.append(SubSection(page, y, _subkind(str(d.get("kind") or "")), title,
                               Certainty.SURE, WHY_BOOK, short=str(d.get("short") or ""), by_hand=True,
                               group=str(d.get("group") or ""), printed=str(d.get("printed") or "")))
        subs.sort(key=lambda sub: (sub.start_page, sub.start_y))
        name = str(d.get("short") or title or "a part")
        changes.append(f"p. {page}: your part line '{name}' put back")
    return changes


def page_edits_of(rec: dict, page_count: int, chapter_file: bool = False):
    """His moved, replaced and inserted pages from his last export of this book (2.10)."""
    from ..pageedits import PageEdits
    last = _last_session(rec, chapter_file)
    d = (last or {}).get("page_edits")
    return PageEdits.from_dict(d, page_count) if d else None


def turns_of(rec: dict, chapter_file: bool = False) -> dict[int, int]:
    """The page turns he exported last time (page -> clockwise degrees), same book only."""
    last = _last_session(rec, chapter_file)
    out: dict[int, int] = {}
    for k, v in ((last or {}).get("turns") or {}).items():
        try:
            p, deg = int(k), int(v) % 360
        except (TypeError, ValueError):
            continue
        if deg in (90, 180, 270) and p >= 1:
            out[p] = deg
    return out


# ---- pages and questions (24 Dec 2026) -------------------------------------------

SAME_PLACE = TOP_SAME      # a part line within this much of a page is at the same place


def _is_page(p: Any) -> bool:
    return isinstance(p, int) and not isinstance(p, bool) and p >= 1


def _list(d: Any, key: str) -> list:
    """What a record holds under this key when it is a list; a damaged one is read as nothing."""
    got = d.get(key) if isinstance(d, dict) else None
    return got if isinstance(got, list) else []


def _put_back_pages(out: Learned, last: dict, page_count: int) -> None:
    """The pages he left out and the page fixes he undid; Backend._analysis_done uses them."""
    out.left_out = sorted({p for p in _list(last, "left_out_pages") if _is_page(p) and p <= page_count})
    for u in _list(last, "undone_fixes"):
        try:
            page, kind = int(u["page"]), FixKind(u["kind"])
            deg = int(u.get("degrees") or 0) % 360
        except (KeyError, TypeError, ValueError):
            continue
        if 1 <= page <= page_count and not (kind == FixKind.DROP_BLANK and page in out.left_out):
            out.undone.append({"page": page, "kind": kind.value, "degrees": deg, "reason": str(u.get("reason") or "")})
    n, m = len(out.left_out), len(out.undone)
    if n:
        out.notes.append(f"{n} page{'s' if n > 1 else ''} you left out stay{'' if n > 1 else 's'} out")
    if m:
        out.notes.append(f"{m} page fix{'es' if m > 1 else ''} you undid stay{'' if m > 1 else 's'} undone")


def _pages_only(last: dict | None, page_count: int) -> Learned:
    """His chapters of last time do not fit the plan found today: the pages he left out and the
    fixes he undid still count, or the next export would silently hold pages he had removed."""
    out = Learned()
    if last is None:
        return out
    try:
        _put_back_pages(out, last, page_count)
    except Exception:  # noqa: BLE001
        log.exception("his left-out pages could not be read from the record")
        return Learned()
    lost = _not_put_back(last, page_count)
    if not out.notes and not lost:
        return out                   # no page of his to keep out: the plan as the engine made it
    out.origin = "book"
    out.notes.insert(0, "the chapters you exported last time do not fit what Split+ finds now, so they were not put back"
                     + (f", nor {'was' if len(lost) == 1 and not lost[0][1] else 'were'} "
                        + ", ".join(x for x, _ in lost[:-1]) + (" and " if len(lost) > 1 else "") + lost[-1][0]
                        if lost else ""))
    return out


def _not_put_back(last: dict, page_count: int) -> list[tuple[str, bool]]:
    """His turns, page order, rescans and straightening in this record, in words: (what, several).
    They are not put back when his chapters are not."""
    out = []
    try:
        turns = {p for p in turns_of({"sessions": [last]}, corrections.is_chapter_file(last)) if p <= page_count}
        if "turned_by_you" in last:       # Split+'s own turns are found again
            turns &= {p for p in _list(last, "turned_by_you") if _is_page(p)}
        ed = page_edits_of({"sessions": [last]}, page_count, corrections.is_chapter_file(last))
        for n, one, many in ((len(turns), "the page you turned", "the {n} pages you turned"),
                             (len(ed.orders) if ed else 0, "your page order", "your page order"),
                             (len(ed.replaced) + len(ed.added()) if ed else 0, "your rescanned page",
                              "your {n} rescanned pages"),
                             (len(ed.tilt) if ed else 0, "the page you straightened", "the {n} pages you straightened")):
            if n:
                out.append((one if n == 1 else many.format(n=n), n > 1 and one != many))
    except Exception:  # noqa: BLE001  only words: never a reason to lose the rest
        log.exception("his page turns and order could not be read from the record")
    return out


def _answers_in(last: dict) -> dict:
    """The questions he answered (corrections.answers_of), as far as the record can be read: an
    entry that is not what it should be is dropped, the others count."""
    got = last.get("answers")

    def text(d: dict, *keys: str) -> bool:
        return all(isinstance(d.get(k) or "", str) for k in keys)

    def number(y: Any) -> bool:
        return isinstance(y, (int, float)) and not isinstance(y, bool)
    good = {"starts": lambda d: _is_page(d.get("page")) and text(d, "title", "why") and number(d.get("y", 0.0)),
            "parts": lambda d: _is_page(d.get("page")) and text(d, "key", "why") and number(d.get("y")),
            "pages": lambda d: _is_page(d.get("page")) and text(d, "why"),
            "suggestions": lambda d: (d.get("page") is None or _is_page(d["page"])) and text(d, "kind", "title", "why")}
    return {k: kept for k, ok in good.items() if (kept := [d for d in _list(got, k) if isinstance(d, dict) and ok(d)])}


def _clauses(why: str) -> list[str]:
    """What a doubt says, one by one (finder.mark_start adds to it with "; "), without the label
    of a learned change, which is no doubt."""
    return [c.strip() for c in str(why or "").split("; ") if c.strip() and c.strip() != WHY_BOOK]


def answer(x: Section | SubSection) -> None:
    """He says this start (or part) looks right: it is sure, and which doubts he answered is kept."""
    if x.certainty == Certainty.CHECK:
        x.answered = "; ".join(dict.fromkeys(_clauses(x.answered) + _clauses(x.why)))
    x.certainty = Certainty.SURE


def settle(secs: list[Section], answers: dict) -> int:
    """The starts and parts in doubt whose every doubt he answered in his last export of this
    book, sure again; returns how many. Called again when the part search or a turned page
    raised its own doubts (they are added to a start after the plan was made)."""
    n = 0
    said: dict[int, list[dict]] = {}         # id of a start -> what he answered about it
    for d in answers.get("starts") or []:
        x = _start_meant(secs, d)
        if x is not None:
            said.setdefault(id(x), []).append(d)
    parts: dict[int, list[dict]] = {}
    for d in answers.get("parts") or []:
        if isinstance(d.get("page"), int) and isinstance(d.get("y"), (int, float)):
            parts.setdefault(d["page"], []).append(d)
    for s in secs:
        if s.certainty == Certainty.CHECK:
            asked = _clauses(s.why)
            if asked and set(asked) <= {c for d in said.get(id(s), []) for c in _clauses(d.get("why"))}:
                answer(s)
                _mark(s, WHY_BOOK)
                n += 1
        for x in s.subsections:
            if x.certainty != Certainty.CHECK or x.by_hand:
                continue
            asked = _clauses(x.why)
            if asked and any(abs(d["y"] - x.start_y) < SAME_PLACE and str(d.get("key") or "") == partnames.key_of(x)
                             and set(asked) <= set(_clauses(d.get("why"))) for d in parts.get(x.start_page, [])):
                answer(x)
                n += 1
    return n


def _start_meant(secs: list[Section], d: dict) -> Section | None:
    """The start an answer is about: the one on its page; of several there, the one with its name;
    of several with one name, the nearest (a start part-way down is measured again each time)."""
    here = [s for s in secs if s.start_page == d.get("page")]
    if len(here) > 1:
        here = [s for s in here if (s.title or "").strip() == str(d.get("title") or "").strip()]
    if len(here) > 1:
        if not isinstance(d.get("y"), (int, float)):
            return None                      # it does not say which: asked again
        here.sort(key=lambda s: abs(s.start_y - d["y"]))
    return here[0] if here else None


def page_answered(d: Any, answers: dict) -> bool:
    """He answered this very question about this page."""
    return any(a.get("page") == d.page and a.get("why") == d.why for a in answers.get("pages") or [])


# ------------------------------------------------------------------ 2. same publisher

def publisher_key(book: str) -> tuple[str, str] | None:
    """(publisher, book type) from his COC name, e.g. ('ABC', 'TB'); None for other names."""
    name = str(book or "")
    info = parse_coc_name(name if name.lower().endswith(".pdf") else name + ".pdf")
    return (info.publisher.upper(), info.type.upper()) if info else None


def shift_rules(records: list[dict], key: tuple[str, str], exclude_fp: str = "") -> list[ShiftRule]:
    """The start shifts he made consistently in other books of this publisher and type."""
    moved: Counter = Counter()           # (kind, shift) -> times
    seen: Counter = Counter()            # kind -> engine starts of that kind
    books: dict[tuple[str, int], set] = {}
    for rec in records:
        if not isinstance(rec, dict) or rec.get("fingerprint") == exclude_fp:
            continue
        if publisher_key(str(rec.get("book") or "")) != key:
            continue
        last = _last_session(rec)
        if last is None:
            continue
        engine = (rec.get("engine_starts") or {}).get(str(last.get("app_version") or ""))
        if not isinstance(engine, list):
            continue
        for d in engine:
            if isinstance(d, dict) and int(d.get("page") or 0) > 1:     # page 1 cannot move earlier
                seen[str(d.get("kind") or "chapter")] += 1
        for m in last.get("moved") or []:
            try:
                k, shift = str(m["kind"]), int(m["to"]) - int(m["from"])
            except (KeyError, TypeError, ValueError):
                continue
            if shift and abs(shift) <= MAX_SHIFT:
                moved[(k, shift)] += 1
                books.setdefault((k, shift), set()).add(rec.get("fingerprint"))
    rules = []
    for (k, shift), n in moved.items():
        if n >= RULE_MIN and seen[k] and n / seen[k] >= RULE_SHARE:
            rules.append(ShiftRule(k, shift, n, seen[k], len(books[(k, shift)])))
    # one rule per kind: a kind shifted two ways is not consistent
    by_kind = Counter(r.kind for r in rules)
    return sorted((r for r in rules if by_kind[r.kind] == 1), key=lambda r: r.kind)


def apply_shift_rules(plan: BookPlan, rules: list[ShiftRule], pub: str) -> list[str]:
    """Move each start of a rule's kind by its shift where the plan stays valid. Edits plan."""
    why = WHY_PUB.format(pub=pub)
    changes: list[str] = []
    secs = plan.sections
    for r in rules:
        for i in range(1, len(secs)):
            s, prev = secs[i], secs[i - 1]
            if s.kind.value != r.kind or s.source == SOURCE or s.start_y > 0.0 or prev.end_y < 1.0:
                continue
            if prev.end_page != s.start_page - 1:            # not touching: leave it
                continue
            new = s.start_page + r.shift
            nxt_start = secs[i + 1].start_page if i + 1 < len(secs) else plan.page_count + 1
            if r.shift < 0 and not (prev.start_page < new):          # prev would be empty
                continue
            if r.shift > 0 and not (new <= s.end_page and new < nxt_start):   # s would be empty
                continue
            moved_subs = [x for x in prev.subsections if x.start_page >= new] if r.shift < 0 else []
            stay = [x for x in s.subsections if x.start_page < new] if r.shift > 0 else []
            changes.append(f"p. {s.start_page} -> p. {new}: '{s.title}'")
            s.start_page, prev.end_page = new, new - 1
            if moved_subs:
                prev.subsections = [x for x in prev.subsections if x.start_page < new]
                s.subsections = moved_subs + s.subsections
            if stay:
                s.subsections = [x for x in s.subsections if x.start_page >= new]
                prev.subsections = prev.subsections + stay
            _mark(s, why, sure=False)
    return changes


# ------------------------------------------------------------------ both

def apply_learned(plan: BookPlan, book: str, base: Path | None = None,
                  records: list[dict] | None = None, chapter_file: bool = False) -> Learned:
    """Apply what he taught Split+ before to a fresh plan (edits it in place).

    Same book first; only when this book has no record of its own are the
    publisher's rules used (never for a chapter file). Never raises: a problem is logged and the plan is
    left exactly as the engine made it."""
    before = copy.deepcopy(plan.sections)
    before_sugg = list(plan.suggestions)
    out, last = Learned(), None
    try:
        rec = corrections.load(plan.fingerprint, base) if plan.fingerprint else {}
        last = _last_session(rec, chapter_file) if rec else None
        if last is not None and int(rec.get("page_count") or 0) == plan.page_count:
            out.changes, out.origin = apply_same_book(plan, rec, chapter_file), "book"
            by = (last.get("parts") or {}).get("finder") if isinstance(last.get("parts"), dict) else 0
            out.parts_by = by if isinstance(by, int) else 0
            _put_back_pages(out, last, plan.page_count)
            out.answers = _answers_in(last)
            settle(plan.sections, out.answers)
            n = sum(len(v) for v in out.answers.values())
            if n:
                out.notes.append(f"{n} question{'s' if n > 1 else ''} you answered before "
                                 f"{'are' if n > 1 else 'is'} not asked again")
            out.turns = {p: d for p, d in turns_of(rec, chapter_file).items() if p <= plan.page_count}
            if "turned_by_you" in last:
                out.turns_not_his = set(out.turns) - {p for p in _list(last, "turned_by_you") if _is_page(p)}
            way = {90: "right", 180: "upside down", 270: "left"}
            out.changes += [f"p. {p}: turned {way[d]}, as you turned it" for p, d in sorted(out.turns.items())]
            ed = page_edits_of(rec, plan.page_count, chapter_file)
            if ed is not None and not ed.empty:
                gone = ed.missing_files()
                out.page_edits = ed.without_missing_files()
                if ed.orders:
                    out.changes.append(f"{len(ed.orders)} page move(s) of yours put back")
                n = len(out.page_edits.replaced) + len(out.page_edits.added())
                if n:
                    out.changes.append(f"{n} rescanned page(s) of yours put back")
                if out.page_edits.tilt:
                    out.changes.append(f"{len(out.page_edits.tilt)} page(s) you straightened by hand put back")
                if gone:
                    out.changes.append(f"{len(gone)} rescan file(s) of yours are not there any more: "
                                       "those pages come from the book")
        elif not chapter_file:
            key = publisher_key(book) or publisher_key(Path(plan.pdf_path).name)
            if key is not None:
                recs = records if records is not None else corrections.all_records(base)
                rules = shift_rules(recs, key, exclude_fp=plan.fingerprint)
                if rules:
                    out.rules = rules
                    out.changes, out.origin = apply_shift_rules(plan, rules, key[0]), "publisher"
        if out.count:
            starts = {s.start_page for s in plan.sections}
            said = {corrections.suggestion_key(d) for d in out.answers.get("suggestions") or []}
            plan.suggestions = [g for g in plan.suggestions
                                if g.page not in starts and corrections.suggestion_key(g) not in said]
            problems = plan.check()
            if problems:
                log.warning("learned fixes not applied: the plan would be invalid",
                            extra={"book": book, "problems": problems[:3], "origin": out.origin})
                plan.sections, plan.suggestions = before, before_sugg
                return _pages_only(last, plan.page_count)
            log.info("learned fixes applied", extra={"book": book, "origin": out.origin,
                                                     "changes": out.count})
        elif out.origin == "book":
            out.origin = ""
    except held.Busy:                # there is a record: not the publisher's rules in its place
        log.warning("his earlier fixes could not be read just now", extra={"book": book})
        return Learned(busy=True)
    except Exception:  # noqa: BLE001  learning is a bonus: never cost him the engine's plan
        log.exception("learned fixes failed; the engine's plan is kept", extra={"book": book})
        plan.sections, plan.suggestions = before, before_sugg
        return _pages_only(last, plan.page_count)
    return out


__all__ = ["Learned", "ShiftRule", "SOURCE", "apply_learned", "apply_same_book", "apply_shift_rules",
           "shift_rules", "publisher_key", "turns_of", "answer", "settle", "page_answered"]
