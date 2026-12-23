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

from splitplus.library import corrections, held
from splitplus.library.coc import parse_coc_name
from splitplus.log import get_logger
from splitplus.models import BookPlan, Certainty, Section, SectionKind, SubKind, SubSection

log = get_logger(__name__)

SOURCE = "learned"
WHY_BOOK = "learned from your earlier fix of this book"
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
    page_edits: object = None   # same book: his moved / replaced / inserted pages (2.10), a PageEdits
    busy: bool = False          # his record of this book is held by another program: nothing was applied

    @property
    def count(self) -> int:
        return len(self.changes)

    def message(self, book: str) -> str:
        if not self.changes:
            return ""
        n = self.count
        what = "your fix" if n == 1 else f"{n} of your fixes"
        where = "this book" if self.origin == "book" else "books from this publisher"
        return (f"'{book}': {what} from {where} applied, marked 'learned'. "
                "Undo learned puts back the plan as Split+ found it.")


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
                  included=s.included, start_y=y, end_y=s.end_y, part=s.part,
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

def _last_session(rec: dict) -> dict | None:
    sessions = [s for s in (rec.get("sessions") or []) if isinstance(s, dict) and s.get("final_starts")]
    return sessions[-1] if sessions else None


def apply_same_book(plan: BookPlan, rec: dict) -> list[str]:
    """Make the plan's starts what he exported last time. Edits plan; returns change lines."""
    last = _last_session(rec)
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
        cut.add(p)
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
            _mark(s, WHY_BOOK)
    # titles, kinds and left-out choices on starts both have
    for s in secs:
        d = target.get(s.start_page)
        if d is None:
            continue
        t = str(d.get("title") or "")
        if t.strip() and t.strip() != (s.title or "").strip():
            changes.append(f"p. {s.start_page}: renamed '{t}'")
            s.title = t
            _mark(s, WHY_BOOK)
        k = _kind(str(d.get("kind") or ""))
        if k is not None and k != s.kind:
            changes.append(f"p. {s.start_page}: '{s.title}' is a {k.value.replace('_', ' ')}")
            s.kind = k
            _mark(s, WHY_BOOK)
        out = s.start_page in left_out
        if out == s.included:
            s.included = not out
            changes.append(f"p. {s.start_page}: '{s.title}' " + ("left out" if out else "exported"))
            _mark(s, WHY_BOOK)
    _restore_pairs(secs, pairs)
    parts = last.get("parts") if isinstance(last.get("parts"), dict) else {}
    old_rule = int(parts.get("rule") or 1) < PARTS_RULE
    changes += _put_back_parts(secs, last.get("hand_parts") or [], hand_only=old_rule)
    if not old_rule:
        changes += _put_back_parts_plan(plan, parts)
    return changes


# 2: the finder's guesses keep cutting beside his lines, Section.hand_only, dropped lines and
# the parts plan's names (18 Dec 2026). A record without it (2.4-2.12) cut a chapter that had
# a line of his ONLY at his lines: such a chapter reopens with hand_only, so its files stay.
PARTS_RULE = 2


def _put_back_parts_plan(plan: BookPlan, parts: dict) -> list[str]:
    """The parts plan of his last export: chapters where only his lines cut, the lines he
    removed (a guess found there again stays away) and the names / cut of each kind (given
    to the guesses the part search finds)."""
    secs = plan.sections
    out: list[str] = []
    only = {int(p) for p in parts.get("hand_only") or [] if str(p).lstrip("-").isdigit()}
    for s in secs:
        if s.kind == SectionKind.CHAPTER and s.start_page in only and not s.hand_only:
            s.hand_only = True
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
    rules = parts.get("rules")
    if isinstance(rules, dict) and rules:
        plan.parts_rules = {str(k): dict(v) for k, v in rules.items() if isinstance(v, dict)}
        renamed = [k for k, v in plan.parts_rules.items() if v.get("short") and v.get("short") != k
                   or v.get("cut") is False]
        if renamed:
            out.append(f"your parts plan put back ({len(renamed)} kind{'s' if len(renamed) != 1 else ''} of part)")
    return out


def _subkind(value: str) -> SubKind:
    try:
        return SubKind(value)
    except ValueError:
        return SubKind.THEORY


def _put_back_parts(secs: list[Section], parts: list, hand_only: bool = False) -> list[str]:
    """The part lines he drew last time, each into the chapter that now holds it (2.4).
    A line at a chapter's own start, or one already there, is not added again.
    hand_only: the record is from before PARTS_RULE, when only his lines cut a chapter
    that had one: each chapter given a line of his gets Section.hand_only (same files)."""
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
            if hand_only:   # his name on a chapter's top part: then too only his lines cut it
                for s in secs:
                    if s.start_page == page and abs(s.start_y - y) < 0.004:
                        s.hand_only = True
            continue
        s = secs[j]                      # (a line at a chapter's own top finds no chapter: its first part begins there anyway)
        subs = s.subsections
        if hand_only:
            s.hand_only = True
        if any(sub.start_page == page and abs(sub.start_y - y) < 0.004 and sub.by_hand for sub in subs):
            continue
        # a guess of the finder at the same place gives way to his line
        subs[:] = [sub for sub in subs if not (sub.start_page == page and abs(sub.start_y - y) < 0.004)]
        title = str(d.get("title") or "")
        subs.append(SubSection(page, y, _subkind(str(d.get("kind") or "")), title,
                               Certainty.SURE, WHY_BOOK, short=str(d.get("short") or ""), by_hand=True,
                               group=str(d.get("group") or "")))
        subs.sort(key=lambda sub: (sub.start_page, sub.start_y))
        name = str(d.get("short") or title or "a part")
        changes.append(f"p. {page}: your part line '{name}' put back")
    return changes


def page_edits_of(rec: dict, page_count: int):
    """His moved, replaced and inserted pages from his last export of this book (2.10)."""
    from ..pageedits import PageEdits
    last = _last_session(rec)
    d = (last or {}).get("page_edits")
    return PageEdits.from_dict(d, page_count) if d else None


def turns_of(rec: dict) -> dict[int, int]:
    """The page turns he exported last time (page -> clockwise degrees), same book only."""
    last = _last_session(rec)
    out: dict[int, int] = {}
    for k, v in ((last or {}).get("turns") or {}).items():
        try:
            p, deg = int(k), int(v) % 360
        except (TypeError, ValueError):
            continue
        if deg in (90, 180, 270) and p >= 1:
            out[p] = deg
    return out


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
                  records: list[dict] | None = None) -> Learned:
    """Apply what he taught Split+ before to a fresh plan (edits it in place).

    Same book first; only when this book has no record of its own are the
    publisher's rules used. Never raises: a problem is logged and the plan is
    left exactly as the engine made it."""
    before = copy.deepcopy(plan.sections)
    before_sugg = list(plan.suggestions)
    out = Learned()
    try:
        rec = corrections.load(plan.fingerprint, base) if plan.fingerprint else {}
        if rec and _last_session(rec) is not None and int(rec.get("page_count") or 0) == plan.page_count:
            out.changes, out.origin = apply_same_book(plan, rec), "book"
            out.turns = {p: d for p, d in turns_of(rec).items() if p <= plan.page_count}
            way = {90: "right", 180: "upside down", 270: "left"}
            out.changes += [f"p. {p}: turned {way[d]}, as you turned it" for p, d in sorted(out.turns.items())]
            ed = page_edits_of(rec, plan.page_count)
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
        else:
            key = publisher_key(book) or publisher_key(Path(plan.pdf_path).name)
            if key is not None:
                recs = records if records is not None else corrections.all_records(base)
                rules = shift_rules(recs, key, exclude_fp=plan.fingerprint)
                if rules:
                    out.rules = rules
                    out.changes, out.origin = apply_shift_rules(plan, rules, key[0]), "publisher"
        if out.changes:
            starts = {s.start_page for s in plan.sections}
            plan.suggestions = [g for g in plan.suggestions if g.page not in starts]
            problems = plan.check()
            if problems:
                log.warning("learned fixes not applied: the plan would be invalid",
                            extra={"book": book, "problems": problems[:3], "origin": out.origin})
                plan.sections, plan.suggestions = before, before_sugg
                return Learned()
            log.info("learned fixes applied", extra={"book": book, "origin": out.origin,
                                                     "changes": len(out.changes)})
        elif out.origin == "book":
            out.origin = ""
    except held.Busy:                # there is a record: not the publisher's rules in its place
        log.warning("his earlier fixes could not be read just now", extra={"book": book})
        return Learned(busy=True)
    except Exception:  # noqa: BLE001  learning is a bonus: never cost him the engine's plan
        log.exception("learned fixes failed; the engine's plan is kept", extra={"book": book})
        plan.sections, plan.suggestions = before, before_sugg
        return Learned()
    return out


__all__ = ["Learned", "ShiftRule", "SOURCE", "apply_learned", "apply_same_book", "apply_shift_rules",
           "shift_rules", "publisher_key", "turns_of"]
