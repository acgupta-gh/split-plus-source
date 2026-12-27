"""The parts he left out of the export ("Leave this part out", 24 Dec 2026) while the plan changes.

A part left out still begins where it does: the files beside it stay exactly as they are, the
chapter's own file still holds its pages, and only its own part file is not written. The mark is
SubSection.left_out, or Section.first_left_out for a first part no line names.

One check for every change (Backend._keep_left_out, called whenever the screen is brought up to
date): where does each stretch of the book's pages go NOW (State, with the exporter's own steps, so
moved and rescanned pages count where they land), and where did it go before? From that:
 - a part left out that has taken in pages of an exported one is exported from then on, unless he
   moved that very part's edge, or moved a page into it (settle);
 - a line that is new inside a part left out is left out too;
 - whatever the marks do, pages that went from one side to the other are told to him, unless he did
   it with "Leave this part out" / "Put it back" (changes, words).
An edit that is not known here gets the careful answer: nothing of his leaves the export silently.

Pure functions (no Qt), called on the screen's thread.
"""
from __future__ import annotations

import copy
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field

from splitplus.export.exporter import chapter_parts, part_left_out, part_rows
from splitplus.models import PageEdits, Section, SectionKind, SubSection
from splitplus.subsections import partnames

HAIR = partnames.TOP_SAME             # of a page: the same place
Rows = list[tuple[int, float, float]]


def files_left(s: Section, only_hand: bool | None = None, rescans: Collection[int] = ()) -> tuple[int, int]:
    """(the part files the chapter makes and the parts he left out, together; how many parts he left
    out): the difference is what the export writes. (0, 0) = one piece."""
    parts = chapter_parts(s, only_hand=only_hand, rescans=rescans) if s.kind == SectionKind.CHAPTER else []
    if len(parts) < 2:
        return 0, 0
    out = [part_left_out(s, x[4]) for x in parts]
    files = sum(1 for g in partnames.file_groups(s, [x[4] for x in parts]) if not all(out[i] for i in g))
    return files + sum(out), sum(out)


def shared_files(s: Section, subs: list[SubSection | None]) -> dict[int, tuple[int, str]]:
    """In a chapter where parts of one kind go into one file ("One file" in the parts plan): for each
    part (its place in `subs`), the number in its file's name and a word on it. {} = each its own."""
    groups = partnames.file_groups(s, subs)
    if len(groups) == len(subs):
        return {}
    return {i: (n, f"file {n}, with {len(g) - 1} more" if len(g) > 1 else f"file {n}")
            for n, g in enumerate(groups, start=1) for i in g}


def files_of(s: Section, rescans: Collection[int] = ()) -> list[SubSection | None]:
    """The parts of a chapter that get a file of their own now (None = a first part no line names)."""
    parts = chapter_parts(s, rescans=rescans) if s.kind == SectionKind.CHAPTER and not s.whole else []
    return [x[4] for x in parts] if len(parts) > 1 else []


def leave(s: Section, sub: SubSection | None, out: bool) -> bool:
    """Leave one part of files_of out of the export, or put it back. False = it was so already."""
    if part_left_out(s, sub) == out:
        return False
    if sub is not None:
        sub.left_out = out
    else:
        s.first_left_out = out
    return True


def any_mark(sections: Iterable[Section]) -> bool:
    """Is any part of these chapters left out, or waiting to be? (Asked after every change.)"""
    for s in sections:
        if s.first_left_out or s.left_out_at:
            return True
        for x in s.subsections:
            if x.left_out:
                return True
    return False


def places(sections: Iterable[Section]) -> list[tuple[int, float]]:
    """Where the parts left out by a line (or as a chapter's first part) begin."""
    return [(s.start_page, s.start_y) for s in sections if s.first_left_out] \
        + [(x.start_page, x.start_y) for s in sections for x in s.subsections if x.left_out]


@dataclass(frozen=True)
class How:
    """How this book's parts become files. whole: a chapter file split later (only his lines cut);
    crop: shared pages are cut; front: the front pages are saved."""
    edits: PageEdits
    whole: bool = False
    crop: bool = True
    front: bool = False


@dataclass
class _Part:
    section: Section
    sub: SubSection | None
    after: SubSection | None      # the line that ends it (None = the chapter's end)
    rows: Rows
    left: bool


@dataclass
class State:
    """Where the pages go, as far as parts he left out are concerned. `near`: also look at the parts of
    chapters that hold pages which were left out before."""
    parts: list[_Part] = field(default_factory=list)
    marked: dict[int, Rows] = field(default_factory=dict)     # page -> its stretches in a part left out
    out: dict[int, Rows] = field(default_factory=dict)        # ... that really go in no part file (chapter not kept whole)
    no_file: list[tuple] = field(default_factory=list)        # (from, to) of sections not saved at all
    waits: list[tuple] = field(default_factory=list)          # (section, page, y, is its first part) not found yet
    orders: list[tuple] = field(default_factory=list)
    plan: object = None                                       # the plan it is of, and
    step: object = None                                       # the last Undo step then (Backend)
    first_look: bool = False                                  # the parts had never been looked for

    @classmethod
    def of(cls, sections: list[Section], how: How, near: State | None = None) -> State:
        st = cls(orders=[tuple(o) for o in how.edits.orders])
        pages = near.marked.keys() if near is not None else ()
        for s in sections:
            if s.kind != SectionKind.CHAPTER:
                if s.kind == SectionKind.FRONT_MATTER and not how.front or not s.included:
                    st.no_file.append(((s.start_page, s.start_y), (s.end_page, s.end_y)))
                continue
            if not s.included:
                st.no_file.append(((s.start_page, s.start_y), (s.end_page, s.end_y)))
            if not any_mark((s,)) and not any(s.start_page <= p <= s.end_page for p in pages):
                continue
            # kept whole: its lines and marks wait, and are looked at as if it were not
            cut = s
            if s.whole:
                cut = copy.copy(s)
                cut.keep_whole = False
            rows = part_rows(cut, True if how.whole else None, how.edits, how.crop)
            for i, (sub, rr) in enumerate(rows):
                part = _Part(s, sub, rows[i + 1][0] if i + 1 < len(rows) else None, rr, part_left_out(s, sub))
                st.parts.append(part)
                if part.left:
                    st._add(part)
            if s.first_left_out and not rows:
                st.waits.append((s, int(s.start_page), float(s.start_y), True))
            st.waits += [(s, int(p), float(y), False) for p, y in s.left_out_at or []]
        return st

    def _add(self, part: _Part) -> None:
        for p, a, b in part.rows:
            self.marked.setdefault(p, []).append((p, a, b))
            if not part.section.whole:
                self.out.setdefault(p, []).append((p, a, b))

    @property
    def any(self) -> bool:
        return bool(self.marked or self.waits)


def _outside(row: tuple[int, float, float], spans: Rows) -> bool:
    """Does more than a hair of this stretch lie outside these?"""
    p, a, b = row
    for _p, ya, yb in sorted(spans):
        if ya - a > HAIR:
            return True
        a = max(a, yb)
        if b - a <= HAIR:
            return False
    return b - a > HAIR


def settle(was: State, sections: list[Section], how: How, moved: object = None, searching: bool = False,
           given: Collection[tuple[int, float]] = ()) -> tuple[State, dict]:
    """Put the marks right after a change. was: the pages before it; moved: the part line he moved
    himself (or the chapter whose lines he did), the only case where a part left out may take in
    pages; searching: the parts are still being looked for, so places from his last export wait;
    given: where the parts his last export left out begin, before the first search is answered.

    Returns where the pages go now, and what happened: {"changed": a mark was altered, "taken": parts
    exported now because they took in others, "quiet": stretches to say nothing of, "gone": pages
    where a part he left out was not found}."""
    did: dict = {"changed": False, "taken": 0, "quiet": [], "gone": []}
    chapters = partnames.chapters_of(sections)
    for s in chapters:                           # a line of his stands where a part waits: it is not that part
        stay = [w for w in s.left_out_at or [] if not any(
            x.by_hand and x.start_page == int(w[0]) and abs(x.start_y - float(w[1])) <= partnames.DROP_NEAR
            for x in s.subsections)]
        if not searching:                        # looked for and not found: he is told so, once and for all
            stay = []
        if len(stay) != len(s.left_out_at or []):
            s.left_out_at, did["changed"] = stay, True
    now = State.of(sections, how, was)
    turned = now.orders != was.orders            # pages moved: he sees where they go, the marks stay
    were = [p.sub for p in was.parts if p.sub is not None]
    landed: list[_Part] = []
    for i, part in enumerate(now.parts):
        first = i == 0 or now.parts[i - 1].section is not part.section
        if part.left:
            if not any(_outside(r, was.marked.get(r[0], [])) for r in part.rows):
                continue
            if any(_waited(w, part, first) for w in was.waits):
                landed.append(part)
                did["quiet"] += part.rows        # he left it out in his last export, and was told then
                continue
            if turned or moved is not None and (
                    part.section is moved or part.sub is moved or part.after is moved):
                continue
            did["taken"] += not part.section.whole
            _put(part.section, part.sub, False)
        elif not any(part.sub is x for x in were) \
                and not any(_outside(r, was.marked.get(r[0], [])) for r in part.rows):
            if was.first_look and any(_in(g, _holder(was, part)) for g in given):
                did["quiet"] += part.rows        # his last export had this part's file
                continue
            _put(part.section, part.sub, True)
        else:
            continue
        did["changed"] = True
    # a mark on what makes no part any more means nothing: his pages there are told of below
    for s in chapters:
        if not any_mark((s,)):
            continue
        cutting = [p.sub for p in now.parts if p.section is s]
        for x in s.subsections:
            if x.left_out and not any(x is c for c in cutting):
                x.left_out, did["changed"] = False, True
        if s.first_left_out and (cutting[0] is not None if cutting else not searching):
            s.first_left_out, did["changed"] = False, True
    if did["changed"]:
        now = State.of(sections, how, was)
    did["gone"] = [w[1] for w in was.waits if not any(_waited(w, p, True) for p in landed) and not any(
        w[3] and v[3] and w[0] is v[0] or w[1] == v[1] and abs(w[2] - v[2]) <= partnames.DROP_NEAR for v in now.waits)
        and not any(p == w[1] for p, _a, _b in did["quiet"]) and not _covered(now, w)]
    return now, did


def _covered(st: State, w: tuple) -> bool:
    return any(a - partnames.DROP_NEAR <= w[2] < b for _p, a, b in st.marked.get(w[1], []))


def _waited(w: tuple, part: _Part, first: bool) -> bool:
    """Is this the part his last export left out, found now at (or beside) its place?"""
    s, page, y, is_first = w
    if is_first and first and part.section is s:
        return True
    p, a, _b = part.rows[0]
    return p == page and abs(a - y) <= partnames.DROP_NEAR


def _holder(was: State, part: _Part) -> _Part | None:
    p, a, b = part.rows[0]
    mid = (a + b) / 2
    return next((w for w in was.parts if w.left and any(q == p and ya <= mid <= yb for q, ya, yb in w.rows)), None)


def _in(place: tuple[int, float], part: _Part | None) -> bool:
    if part is None:
        return False
    p, a, _b = part.rows[0]
    return p == place[0] and abs(a - place[1]) <= HAIR


# --------------------------------------------------------------------- what he is told

def changes(was: State, now: State, quiet: Rows = ()) -> tuple[list[tuple[int, bool]], list[tuple[int, bool]]]:
    """The pages that were left out and are exported now, and those the other way round: (page, the
    whole page). A page of a section that is not saved at all is neither."""
    back: list[tuple[int, bool]] = []
    gone: list[tuple[int, bool]] = []
    hush: dict[int, Rows] = {}
    for r in quiet:
        hush.setdefault(r[0], []).append(r)

    def held(rows: dict[int, Rows], p: int, y: float) -> bool:
        return any(a <= y <= b for _p, a, b in rows.get(p, ()))

    def unsaved(st: State, p: int, y: float) -> bool:
        return any(a <= (p, y) <= b for a, b in st.no_file)
    for p in sorted(was.marked.keys() | now.marked.keys()):
        edges = sorted({0.0, 1.0, *(y for st in (was, now) for r in st.marked.get(p, ()) for y in r[1:]),
                        *(y for r in hush.get(p, ()) for y in r[1:])})
        sums = [0.0, 0.0]
        for a, b in zip(edges, edges[1:]):
            y = (a + b) / 2
            if b - a <= HAIR or held(hush, p, y):
                continue
            real = held(was.out, p, y), held(now.out, p, y)
            mark = held(was.marked, p, y), held(now.marked, p, y)
            if unsaved(was, p, y) or unsaved(now, p, y):
                continue
            if real[0] != real[1]:
                sums[real[1]] += b - a
            elif mark[0] != mark[1]:             # kept whole now: it counts when parts are allowed again
                sums[mark[1]] += b - a
        for total, into in zip(sums, (back, gone)):
            if total > 0:
                into.append((p, total >= 1 - 2 * HAIR))
    return back, gone


def _pages(pp: list[tuple[int, bool]]) -> tuple[str, bool]:
    """("page 4", False) / ("pages 4-6 and part of page 7", True): the words, and whether more than one."""
    runs: list[list] = []
    for p, full in pp:
        if full and runs and runs[-1][2] and runs[-1][1] == p - 1:
            runs[-1][1] = p
        else:
            runs.append([p, p, full])
    bits = [f"part of page {a}" if not full else f"page {a}" if a == b else f"pages {a}-{b}" for a, b, full in runs]
    text = bits[0] if len(bits) == 1 else ", ".join(bits[:-1]) + f" and {bits[-1]}"
    return text, len(pp) > 1


def words(back: list[tuple[int, bool]], gone: list[tuple[int, bool]], lost: Iterable[int] = (), taken: int = 0) -> str:
    """One plain sentence about the pages that went from one side to the other; "" when none did."""
    said = []
    if back:
        text, many = _pages(back)
        said.append(f"{text} {'are' if many else 'is'} exported again"
                    + (", because the part you left out now holds other pages too" if taken else ""))
    if gone:
        text, many = _pages(gone)
        said.append(f"{text} {'are' if many else 'is'} now left out, with a part you left out")
    pp = sorted(set(lost) - {p for p, _full in back})
    if pp:
        text, many = _pages([(p, True) for p in pp])
        said.append(f"the part you left out on {text} was not found there again, so its pages are exported" if not many
                    else f"the parts you left out on {text} were not found there again, so their pages are exported")
    out = "; ".join(said)
    return out[:1].upper() + out[1:] + "." if out else ""


def _put(s: Section, sub: SubSection | None, left: bool) -> None:
    if sub is None:
        s.first_left_out = left
    else:
        sub.left_out = left


def carry(s: Section, old: Iterable[SubSection]) -> None:
    """The guesses of `s` were found again (old: those of before): a part left out stays so where it
    is found now. One not found again waits (Section.left_out_at): found later, it is left out."""
    waits = list(s.left_out_at or [])
    for g in old:
        if not g.left_out or g.by_hand or any(x is g for x in s.subsections):
            continue
        if partnames.at_top(s, g):
            s.first_left_out = True
            continue
        same = [x for x in s.subsections if not x.by_hand and not partnames.at_top(s, x) and x.start_page == g.start_page]
        near = min((x for x in same if abs(x.start_y - g.start_y) <= partnames.DROP_NEAR),
                   key=lambda x: abs(x.start_y - g.start_y), default=None)
        if near is None:                         # its page was turned: the same kind of part on that page
            kind = [x for x in same if partnames.key_of(x) and partnames.key_of(x) == partnames.key_of(g)]
            near = kind[0] if len(kind) == 1 else None
        if near is not None:
            near.left_out = True
        else:
            waits.append([int(g.start_page), round(float(g.start_y), 4)])
    s.left_out_at = waits
    partnames.settle_left_out(s)


def rehome(sections: list[Section]) -> None:
    """Where chapters begin was measured: a place still waiting goes to the chapter that holds it now."""
    chapters = partnames.chapters_of(sections)

    def holds(s: Section, at: tuple[int, float]) -> bool:
        return (s.start_page, s.start_y - HAIR) <= at < (s.end_page, s.end_y - HAIR)
    for s in chapters:
        stay, go = [], []
        for p, y in s.left_out_at or []:
            (stay if holds(s, (int(p), float(y))) else go).append([p, y])
        s.left_out_at = stay
        for p, y in go:
            to = next((t for t in chapters if t is not s and holds(t, (int(p), float(y)))), None)
            if to is not None:
                to.left_out_at = list(to.left_out_at or []) + [[p, y]]
    for s in chapters:
        partnames.settle_left_out(s)


__all__ = ["How", "State", "any_mark", "carry", "changes", "files_left", "shared_files", "places", "rehome", "settle", "words"]
