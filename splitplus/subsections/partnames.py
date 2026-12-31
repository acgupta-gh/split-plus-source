"""One list of part names, and the whole-book parts plan (18 Dec 2026).

Until 2.12 there were three vocabularies: the finder's titles ("Multiple Choice
Questions", headings.HEADINGS), his keys 1-9 ("MCQs", "Case Study", "Exercise")
and whatever he typed (a typo went into file names). Now the finder's short names
ARE the list: STANDARD, the first nine on keys 1-9.

A part's KIND in the plan (key_of) is the standard short name of the heading it
was read as ("MCQs"), kept in SubSection.group once he renames it, so renaming
"MCQs" to "MCQ" for the whole book keeps those parts one row of the plan.

Nothing here reads pages: it only names and groups parts that exist.
"""
from __future__ import annotations

import copy
import re
from collections import Counter
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Iterable, Sequence

from ..models import TOP_SAME, Section, SectionKind, SubKind, SubSection, at_top, top_line
from .headings import HEADINGS, SAID, Heading, compact, match_heading

# keys 1-9 first (his most used), then every other kind the finder knows
FIRST: tuple[str, ...] = ("Theory", "MCQs", "Assertion-Reason", "Case-Based", "Very Short Answer",
                          "Short Answer", "Long Answer", "Exercises", "Answers")
STANDARD: tuple[str, ...] = FIRST + tuple(dict.fromkeys(h.short for h in HEADINGS if h.short not in FIRST))
# the 1-9 list of 2.4-2.12: a saved list still equal to it was never changed by him
OLD_DEFAULT: tuple[str, ...] = ("Theory", "Examples", "MCQs", "Exercise", "Very Short Answer", "Short Answer",
                                "Long Answer", "Case Study", "Answers")

# what he typed in 2.4-2.12 for a kind the finder names otherwise
_ALIASES = {"casestudy": "Case-Based", "casestudies": "Case-Based", "competency": "Competency-Based",
            "competencies": "Competency-Based", "exercise": "Exercises", "mcq": "MCQs",
            "assertionreasoning": "Assertion-Reason", "assertionreasoningquestions": "Assertion-Reason",
            "missingvalues": "Missing Value", "missingvalue": "Missing Value"}

_BY_SHORT: dict[str, Heading] = {}
for _h in HEADINGS:
    _BY_SHORT.setdefault(_h.short, _h)


@lru_cache(maxsize=4096)                 # (every heading's names are cleaned again on each call)
def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def heading_of(name: str) -> Heading | None:
    """The finder's heading this name IS (its short name, its title, one of its spellings,
    or an old name of his list), or None for a name of his own."""
    n = _norm(name)
    if not n:
        return None
    for h in HEADINGS:
        if _norm(h.short) == n or _norm(h.title) == n:
            return h
    if n in _ALIASES:
        return _BY_SHORT[_ALIASES[n]]
    c = compact(name)
    return next((h for h in HEADINGS if c in h.forms), None)


def standard(name: str) -> str:
    """The list's own spelling of a name ("exercise" -> "Exercises"); a name of his own as typed."""
    h = heading_of(name)
    return h.short if h is not None else " ".join(str(name or "").split())


# words that say nothing about WHICH kind of part it is
_PLAIN = {"question", "type", "based", "and", "the", "of", "for", "in", "or", "a"}


def _words(text: str) -> set[str]:
    """The words that carry the meaning, without their plural s."""
    out = {w.rstrip("s") or w for w in re.findall(r"[a-z0-9]+", re.sub(r"['’]", "", (text or "").lower()))}
    return {"study" if w == "studie" else w for w in out} - _PLAIN


def _own_words(name: str, h: Heading, near: bool = False) -> bool:
    """Is `name` this list name in other letters ("exercise", "Case Study"), with no word of its
    own? "Source Based Questions" is read as "Case-Based" too, but it is another name.
    near: a misspelt word counts as the word it is close to."""
    known = _words(h.short) | _words(h.title) | ({"study"} if h.kind is SubKind.CASE_STUDY else set())
    for w in _words(name) - known:
        if not near or max((SequenceMatcher(None, w, k, autojunk=False).ratio() for k in known), default=0.0) < 0.75:
            return False
    return True


def typed(name: str) -> str:
    """A name as he typed or picked it: a spelling of a list name is written as the list has it; one
    with a word of its own stays as he typed it (audit 2.16: "Source Based Questions" became
    "Case-Based" without a word). heading_of still says which kind it is."""
    text = " ".join(str(name or "").split())
    h = heading_of(text)
    if h is None or not (_own_words(text, h) or _norm(text).startswith("assertionreason")):
        return text
    return h.short


def hint(name: str) -> str:
    """The list name the box picks for him while he types (Enter takes it), or "": what he typed is
    a spelling of it or a misspelling, not a name with a word of its own."""
    text = " ".join(str(name or "").split())
    near = closest(text)
    if not near or near == text:
        return ""
    if heading_of(text) is not None:
        return near if typed(text) == near else ""
    return near if len(text.split()) == 1 or _own_words(text, _BY_SHORT[near], near=True) else ""


def closest(name: str) -> str:
    """The list name a typed name most likely means ("Asserson Reasoning Question" ->
    "Assertion-Reason"), or "" when it is not close to any: the box offers it as he types."""
    text = " ".join(str(name or "").split())
    if len(_norm(text)) < 3:
        return ""
    h = heading_of(text)
    if h is not None:
        return h.short
    m = match_heading(text)
    if m is not None and m.score >= 0.85 and m.extra <= 4:
        return m.heading.short
    n, best, at = _norm(text), "", 0.0
    for h in HEADINGS:
        for cand in (h.short, h.title):
            r = SequenceMatcher(None, n, _norm(cand), autojunk=False).ratio()
            if r > at:
                best, at = h.short, r
    return best if at >= 0.8 else ""


def names_offered(his: Iterable[str]) -> list[str]:
    """His list first (keys 1-9), then the rest of the standard list; each name once."""
    out: list[str] = []
    seen: set[str] = set()
    for x in list(his) + list(STANDARD):
        k = _norm(typed(x))
        if k and k not in seen:
            seen.add(k)
            out.append(typed(x))
    return out


def matching(text: str, offered: Iterable[str], limit: int = 6) -> list[str]:
    """The offered names that fit what he has typed so far (starts first, then contains,
    then the closest one): the list under the name box."""
    n = _norm(text)
    names = list(offered)
    if not n:
        return names[:limit]
    starts = [x for x in names if _norm(x).startswith(n)]
    inside = [x for x in names if n in _norm(x) and x not in starts]
    out = starts + inside
    near = closest(text)
    if near and near not in out:
        out.append(near)
    return out[:limit]


def name_of(sub: SubSection) -> str:
    """The name its file gets ("MCQs"), "" for none."""
    return sub.short or sub.title or ""


def key_of(sub: SubSection) -> str:
    """Its kind in the parts plan: the standard short name of what it was read as, or the
    name it has. "" = a part with no name (it is not in the plan)."""
    if sub.group:
        return sub.group
    for t in (sub.title, sub.short):
        h = heading_of(t)
        if h is not None:
            return h.short
    return standard(name_of(sub))


# ---- two parts of one kind in a chapter (audit 2.16, 22) -----------------------------------
# "Source Based Questions" and "Case Study Based Multiple Choice Questions" are both the kind
# "Case-Based": the heading printed in the book tells them apart, on the screens and in the plan.
# ("Competency Based Questions" was one of them until 30 Dec 2026; it is a kind of its own now.)

_WHY = re.compile(r"heading (?:read as )?'(.+?)' on page \d")      # books kept open since before `printed`


@lru_cache(maxsize=4096)
def _wording(text: str) -> str:
    m = match_heading(text)
    return m.wording if m is not None else ""


def wording_of(sub: SubSection) -> str:
    """The wording of the heading it was found by, letters only, whatever OCR made of it; "" = a line
    he drew himself, or a part no heading names."""
    text = _heading_text(sub)
    return _wording(text) if text else ""


def _heading_text(sub: SubSection) -> str:
    if sub.printed:
        return sub.printed
    m = _WHY.search(sub.why or "") or _WHY.search(sub.answered or "")
    return m.group(1) if m else ""


def said(sub: SubSection) -> str:
    """The heading as the book prints it: "Source Based Questions", or ""."""
    return SAID.get(wording_of(sub), "")


def told_apart(subs: Iterable[SubSection | None]) -> list[str]:
    """For each part of a chapter: the printed heading, only where another part beside it has the same
    name and another heading; "" otherwise."""
    subs = list(subs)
    words: dict[str, set[str]] = {}
    for x in subs:
        if x is not None:
            words.setdefault(name_of(x).casefold(), set()).add(wording_of(x))
    return [said(x) if x is not None and len(words[name_of(x).casefold()]) > 1 else "" for x in subs]


def alike(sections: Iterable[Section]) -> dict[str, set[str]]:
    """The kinds that stand twice in some chapter under different headings, and those headings: each
    is a row of its own in the parts plan. Headings that never meet in one chapter are the same part
    in other words, and stay one row."""
    out: dict[str, set[str]] = {}
    for s in chapters_of(sections):
        if s.whole:
            continue
        here: dict[str, set[str]] = {}
        for x in s.subsections:
            k = key_of(x)
            if k:
                here.setdefault(k, set()).add(wording_of(x))
        for k, words in here.items():
            if len(words) > 1:
                out.setdefault(k, set()).update(words - {""})
    return out


def row_key(sub: SubSection, split: dict[str, set[str]]) -> str:
    """Its row of the parts plan: its kind, and its heading where the kind has more than one."""
    k = key_of(sub)
    w = wording_of(sub) if k in split else ""
    return f"{k}|{w}" if w and w in split[k] else k


def kind_of_row(key: str) -> str:
    return key.partition("|")[0]


def file_groups(s: Section, subs: Sequence[SubSection | None]) -> list[list[int]]:
    """Which of a chapter's parts share a file: places in `subs`, a list for each file, the files
    in the order their first parts come. Alone in its file, unless its kind is ticked "One file"
    (Section.one_file): then every part of that kind and name goes with the first one. Two headings
    of one kind go together too; two names he gave them stay two files."""
    ones, out, at = set(s.one_file or ()), [], {}
    for i, x in enumerate(subs):
        kind = key_of(x) if x is not None and ones else ""
        key = (kind, name_of(x).casefold()) if kind and kind in ones else None
        if key is not None and key in at:
            out[at[key]].append(i)
            continue
        if key is not None:
            at[key] = len(out)
        out.append([i])
    return out


def one_file_everywhere(sections: Iterable[Section]) -> None:
    """The "One file" ticks are the book's: a chapter made since (split, or a new start) has them too."""
    chapters = chapters_of(sections)
    kinds = sorted({str(k) for s in chapters for k in s.one_file or ()})
    for s in chapters:
        if list(s.one_file or ()) != kinds:
            s.one_file = list(kinds)


def set_name(sub: SubSection, name: str, keep_kind: bool = False) -> None:
    """Name a part. A list name gives it that name's bookmark title, short file name and kind
    (a line he placed is "Theory" until named; "MCQs" makes it an objective part). A name of
    his own keeps the kind it was read as. keep_kind: its row in the parts plan stays (the
    plan renames a kind, it does not move its parts to another)."""
    name = " ".join(str(name or "").split())[:80]
    was = key_of(sub)
    h = heading_of(name)
    if h is not None:
        his = typed(name) != h.short         # that kind, in words of his own
        sub.title, sub.short = (name, name) if his else (h.title, h.short)
        if not keep_kind:
            sub.kind, sub.group = h.kind, h.short
        else:
            sub.group = was
    else:
        sub.title = sub.short = name
        sub.group = was if name else ""


def chapters_of(sections: Iterable[Section]) -> list[Section]:
    """Every chapter, those left out of the export too (put back later, they follow the plan)."""
    return [s for s in sections if s.kind == SectionKind.CHAPTER]


def guesses(s: Section) -> list[SubSection]:
    return [x for x in s.subsections if not x.by_hand]


AFTER = "after:"       # a rule's key, when it is only for what comes after the last chapter


def after_of(sections: Sequence[Section]) -> set[int]:
    """The places of what comes after the last chapter: All parts (W) has rows of their own for it."""
    from splitplus import backmatter                   # (it is built on export.naming, and the export on this file)
    return set(backmatter.group(list(sections)))


def rules_for(rules: dict, after: bool) -> dict:
    """The rules as they count for a chapter, or for what comes after the chapters."""
    out = {k: v for k, v in rules.items() if not k.startswith(AFTER)}
    if after:
        out.update({k[len(AFTER):]: v for k, v in rules.items() if k.startswith(AFTER)})
    return out


def rules_of(sections: Iterable[Section]) -> dict[str, dict]:
    """What each kind of guess carries now: {key: {"title", "short", "cut"}}, the way most of
    that kind are (chapters where only his lines cut are not counted). Given to guesses found
    later, and kept in the export record so the book reopens the same. A kind that stands in the chapters
    and after them has a rule for each (AFTER): five "MCQs" in the old exam papers never name the chapters'."""
    seen: dict[str, Counter] = {}
    sections = list(sections)
    after = {id(sections[i]) for i in after_of(sections)}
    split = alike(sections)                # a kind under two headings: a rule for each, beside the kind's own
    for s in chapters_of(sections):
        if s.hand_only or s.whole:
            continue
        for x in guesses(s):
            k = key_of(x)
            if k:
                for key in {k, row_key(x, split)}:
                    seen.setdefault(AFTER + key if id(s) in after else key, Counter())[(x.title, x.short, bool(x.cut))] += 1
    out = {}
    for k in [k for k in seen if k.startswith(AFTER) and k[len(AFTER):] not in seen]:
        seen[k[len(AFTER):]] = seen.pop(k)             # only there: the kind's one rule, as before
    for k, c in seen.items():
        (title, short, cut), _n = c.most_common(1)[0]
        out[k] = {"title": title, "short": short, "cut": cut}
    return out


OLD_CASE, COMPETENCY = "Case-Based", "Competency-Based"      # until 30 Dec 2026 the second was the first


def _older_rule(kind: str, rules: dict) -> dict | None:
    """What he decided about "Competency Based Questions" while they were the kind "Case-Based": the
    name he gave them and their "cut". (The old kind's own name is not his: they have a better one.)"""
    if kind != COMPETENCY:
        return None
    r = rules.get(f"{OLD_CASE}|{compact(COMPETENCY + ' Questions')}") or rules.get(OLD_CASE)
    if not isinstance(r, dict):
        return None
    return {"cut": r.get("cut", True)} if str(r.get("short") or OLD_CASE) == OLD_CASE else r


def renew_name(sub: SubSection) -> bool:
    """A part line kept from before 30 Dec 2026 that stands at "Competency Based Questions" and still has
    the list's name of then: it takes the list's name of now. A name of his own stays."""
    if name_of(sub) != OLD_CASE or (h := match_heading(_heading_text(sub))) is None or h.heading.short != COMPETENCY:
        return False
    set_name(sub, COMPETENCY)
    return True


def apply_rules(subs: Iterable[SubSection], rules: dict) -> None:
    """Fresh guesses take the names and cut of their kind as the book has them now."""
    for x in subs:
        if x.by_hand:
            continue
        k = key_of(x)
        r = (rules.get(f"{k}|{wording_of(x)}") or rules.get(k) or _older_rule(k, rules)) if k else None
        if not isinstance(r, dict):
            continue
        x.group = k
        short = str(r.get("short") or "")
        if short and short != x.short:        # a name he chose: the finder's own title stays otherwise
            x.title, x.short = str(r.get("title") or short), short
        x.cut = bool(r.get("cut", True))


def chapter_rules(s: Section) -> dict[str, dict]:
    """The same, for one chapter's own guesses: a part found again in a chapter goes the way that
    chapter's parts of its kind go (a kind he left uncut there stays uncut), before the book's way."""
    seen: dict[str, Counter] = {}
    for x in guesses(s):
        k, w = key_of(x), wording_of(x)
        if k:
            for key in [k] + ([f"{k}|{w}"] if w else []):
                seen.setdefault(key, Counter())[(x.title, x.short, bool(x.cut))] += 1
    return {k: dict(zip(("title", "short", "cut"), c.most_common(1)[0][0])) for k, c in seen.items()}


DROP_NEAR = 0.02     # a guess found again this close to a line he removed is that line


def is_dropped(s: Section, sub: SubSection) -> bool:
    return any(int(p) == sub.start_page and abs(float(y) - sub.start_y) <= DROP_NEAR
               for p, y in (s.dropped_parts or []))


def drop(s: Section, sub: SubSection) -> None:
    """He removed this line: remember its place, so the finder does not bring it back."""
    if not is_dropped(s, sub):
        s.dropped_parts = list(s.dropped_parts or []) + [[int(sub.start_page), round(float(sub.start_y), 4)]]


SAME_PART = 0.10     # his line and a guess of the same kind this close are one part


def settle_left_out(s: Section) -> None:
    """The parts he left out that had to be looked for again (Section.left_out_at): the guess found
    at that place is left out as before; the chapter's own start is its first part. A place where
    nothing is found yet waits. Never a line of his: those carry their own mark."""
    top = top_line(s)
    waits = []
    for p, y in s.left_out_at or []:
        p, y = int(p), float(y)
        if any(x.by_hand and x.start_page == p and abs(x.start_y - y) <= DROP_NEAR for x in s.subsections):
            continue
        if at_top(s, SubSection(p, y)):
            s.first_left_out = True
            continue
        near = min((x for x in s.subsections if x is not top and not x.by_hand and x.start_page == p
                    and abs(x.start_y - y) <= DROP_NEAR), key=lambda x: abs(x.start_y - y), default=None)
        if near is not None:
            near.left_out = True
        elif p == s.start_page and abs(y - s.start_y) <= DROP_NEAR:
            s.first_left_out = True
        else:
            waits.append([p, round(y, 4)])
    s.left_out_at = waits
    if top is not None and s.first_left_out:      # a line names the first part now: the mark is the line's
        top.left_out, s.first_left_out = True, False


def left_out_places(s: Section) -> list[list]:
    """[page, y] of every part of the chapter he left out, those still being looked for too (not
    where a line of his stands since: that part is as its own mark says)."""
    return ([[int(s.start_page), round(float(s.start_y), 4)]] if s.first_left_out else []) \
        + [[int(x.start_page), round(float(x.start_y), 4)] for x in s.subsections if x.left_out] \
        + [[int(p), round(float(y), 4)] for p, y in s.left_out_at or [] if not any(
            x.by_hand and x.start_page == int(p) and abs(x.start_y - float(y)) <= DROP_NEAR for x in s.subsections)]


def twin_of(guess: SubSection, his: list[SubSection]) -> SubSection | None:
    """The line of his that is the same part as this guess. A heading is read where its print
    is, his line sits in the white space near it, so the two places are seldom equal: within
    DROP_NEAR they are one line whatever their names; within SAME_PART when they are the same
    kind of part and no other line of his is between them."""
    def pos(x: SubSection) -> float:
        return x.start_page + x.start_y

    g = pos(guess)
    near = sorted((x for x in his if abs(pos(x) - g) <= SAME_PART), key=lambda x: abs(pos(x) - g))
    for x in near:
        if abs(pos(x) - g) <= DROP_NEAR:
            return x
        if key_of(x) and key_of(x) == key_of(guess) and not any(
                min(pos(x), g) < pos(o) < max(pos(x), g) for o in his if o is not x):
            return x
    return None


def taken_by(s: Section, k: int, cutting: Iterable[int], at: tuple[int, float] | None = None,
             name: str | None = None) -> list[int]:
    """The guesses that make files now (`cutting`: places in the chapter's list) and that give_way
    would take for the same part as line `k`, once that is his, at `at` and named `name`. He saw
    them as parts of their own: naming or moving one must not take the one beside it away."""
    subs = copy.deepcopy(s.subsections)
    x, on = subs[k], set(cutting)
    if at is not None:
        x.start_page, x.start_y = at
    if name is not None:
        set_name(x, name)
    x.by_hand = True
    his = [h for h in subs if h.by_hand]
    return [i for i, g in enumerate(subs) if i in on and not g.by_hand and not at_top(s, g)
            and twin_of(g, his) is not None]


def parts_stay(s: Section, was_whole: bool) -> None:
    """He removed a part line. A chapter kept whole by its title had parts only because of a line of
    his (Section.whole): the parts he did not remove stay."""
    if not was_whole and s.whole and any(x.cut and not at_top(s, x) for x in s.subsections):
        s.keep_whole = False


def stands_at(line: SubSection, guess: SubSection) -> None:
    """His line and what is found there are one part: the line takes the heading as the book prints it."""
    if not line.printed and (key_of(line) == key_of(guess) or {key_of(line), key_of(guess)} == {OLD_CASE, COMPETENCY}):
        line.printed = guess.printed


def give_way(s: Section) -> int:
    """A guess that is the same part as a line of his goes (19 Dec 2026: a book opened again
    listed each part twice, and the second line cut a file of one heading). Where it was is
    kept as a removed place when it is not the place of his line, so that deleting his line
    later removes the part and not only his half of it. Returns how many went."""
    his = [x for x in s.subsections if x.by_hand]
    if not his:
        return 0
    gone = [x for x in s.subsections if not x.by_hand and not at_top(s, x) and twin_of(x, his) is not None]
    if gone:
        s.subsections = [x for x in s.subsections if not any(x is g for g in gone)]
        for g in gone:
            x = twin_of(g, his)
            if x is not None:
                stands_at(x, g)
            drop(s, g)
    return len(gone)


def moved_away(s: Section, sub: SubSection, old: tuple[int, float]) -> None:
    """A guess he kept or moved now begins at a place of his: the finder must not bring it back
    at the old one."""
    if old[0] != sub.start_page or abs(old[1] - sub.start_y) > DROP_NEAR:
        drop(s, SubSection(old[0], old[1]))


def let_go(s: Section, sub: SubSection) -> None:
    """His line becomes one of the finder's again ("do not cut"): the heading it stood for may
    be found again, or the part would lose its bookmark when the book is opened next."""
    at = sub.start_page + sub.start_y
    s.dropped_parts = [d for d in s.dropped_parts or [] if abs(int(d[0]) + float(d[1]) - at) > SAME_PART]


def _end(s: Section) -> tuple:
    return (s.end_page, float(getattr(s, "end_y", 1.0)))


def snapshot(sections: Iterable[Section]) -> dict:
    """What carry_over needs, taken BEFORE chapters are joined, split or re-made."""
    chs = chapters_of(sections)
    return {"spans": [((s.start_page, s.start_y), _end(s), bool(s.hand_only)) for s in chs],
            "whole": [((s.start_page, s.start_y), _end(s), s.keep_whole) for s in chs],
            "none": [((s.start_page, s.start_y), _end(s), list(s.none_of or ())) for s in chs],
            "places": [(int(p), float(y)) for s in chs for p, y in (s.dropped_parts or [])],
            "left": [(int(p), float(y)) for s in chs for p, y in (s.left_out_at or [])]}


def carry_over(snap: dict, targets: Iterable[Section], flags: bool = True) -> None:
    """Chapters joined, split or re-made (the chapter table, a moved boundary): the places of
    lines he removed go with the pages they are on, and "only his lines cut" with the chapter it
    came from. A chapter made of one that had it and one that had not: no longer only his lines,
    but the guesses that came from the first stay uncut (each half exports as before)."""
    spans = snap["spans"]
    for t in chapters_of(targets):
        a, b = (t.start_page, t.start_y), _end(t)
        t.dropped_parts = [[p, round(y, 4)] for p, y in snap["places"] if a <= (p, y) <= b]
        t.left_out_at = [[p, round(y, 4)] for p, y in snap.get("left", ()) if a <= (p, y) < b]
        if not flags:
            continue
        # a kind he said a chapter has not: of two joined, only when he said it of both
        none = [set(k) for s0, e0, k in snap.get("none", ()) if s0 < b and a < e0]
        t.none_of = sorted(set.intersection(*none)) if none else []
        # "Keep whole" goes with the chapter most of these pages came from
        came = max(((min(b, e0)[0] - max(a, s0)[0], w) for s0, e0, w in snap.get("whole", ()) if s0 < b and a < e0),
                   key=lambda x: x[0], default=None)
        if came is not None:
            t.keep_whole = came[1]
        over = [h for s0, e0, h in spans if s0 < b and a < e0]
        if not over:
            continue
        if all(over) or not any(over):
            t.hand_only = all(over)
            continue
        t.hand_only = False
        for x in guesses(t):
            pos = (x.start_page, x.start_y)
            if any(h and s0 <= pos < e0 for s0, e0, h in spans):
                x.cut = False


def kind_word(kind: SubKind) -> str:
    return kind.value.replace("_", " ")


__all__ = ["FIRST", "STANDARD", "OLD_DEFAULT", "heading_of", "standard", "closest", "names_offered", "matching",
           "name_of", "key_of", "set_name", "chapters_of", "at_top", "top_line", "TOP_SAME", "guesses",
           "rules_of", "rules_for", "after_of", "AFTER", "apply_rules",
           "file_groups", "one_file_everywhere",
           "is_dropped", "drop", "DROP_NEAR", "SAME_PART", "twin_of", "taken_by", "parts_stay", "settle_left_out",
           "left_out_places", "give_way", "moved_away", "let_go", "chapter_rules", "snapshot",
           "carry_over"]
