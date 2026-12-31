"""What the table of the whole book shows (28 Dec 2026): its rows, the marked row's boxes and strip, the page beside
it and the menus, as plain rows and maps for QML. Words only: nothing here changes a book. The marks, the cells and
the way back are WorkTable's (worktable.py), which every function here is given as `t`.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from splitplus import backmatter
from splitplus.models import Certainty, SectionKind
from splitplus.subsections import partnames
from splitplus.ui import chapterticks, needs as needwords, startplace
from splitplus.ui.backend_common import SUGGEST_LABEL
from splitplus.ui.partrows import _place, rows_of
from splitplus.ui.workrows import (At, Turned, _left_out, _on_turned_page, _went_by_turning, holder, index_of, k_of, noun, number_of, of_part,
                                   of_section, by_page, part_went, saved)

if TYPE_CHECKING:
    from splitplus.models import Section
    from splitplus.ui.worktable import WorkTable

ROLES = ["key", "kind", "level", "number", "name", "starts", "ends", "pages", "parts", "st", "state", "tail",
         "canOpen", "isOpen", "out", "marked", "isDraft", "saves"]
BLANK = dict.fromkeys(ROLES, "") | {"level": 0, "canOpen": False, "isOpen": False, "out": False, "marked": False, "isDraft": False}
COLS = ("number", "name", "start", "end")
STATE = {"check": "Check this", "unread": "Could not read", "out": "Not saved", "seen": "", "new": ""}
HEAD = {"title": "Chapters 0", "said": "", "canOpenAll": False, "allOpen": False, "papers": False, "empty": "No chapters yet."}
MARK = {"key": "", "kind": "", "number": "", "name": "", "start": "", "end": "", "canNumber": False, "canName": False,
        "canStart": False, "canEnd": False, "startWhy": "", "endWhy": "", "numberWhy": "", "draft": False, "sign": "",
        "strip": "", "no": "", "names": [], "main": {"text": "", "keys": "", "id": ""}}
PAGE = {"page": 0, "y": 0.0, "turn": -1, "line": False, "lineText": "", "lineMoves": False, "caption": "", "note": "", "hint": "",
        "leftOut": False, "marks": [], "near": [{"page": 0, "label": x, "canPress": False, "canShow": False}
                                                for x in ("Before", "Next", "Then")]}
LOOKING = "Left and Right, or a small page, show the pages one by one."
AFTER = "h|after"                     # the head line of "After the chapters"; its `saves`: "all" | "none" | "some"
FIRST_PART = "The first part begins where the chapter does. To move it, move the chapter's start."
LAST_PART = "The last part ends where the chapter does. To move it, move the chapter's end."
BOOKMARK = "This is a bookmark only: it has no end of its own."
FRONT = "The front pages end where the first {what} after them starts. Move that one."
NO_PAGE = "This row has no first or last page to type."
SKIP = "Go to the next one"
LINE = {"id": "", "text": "", "keys": "", "on": False}


def kind_of(at: At) -> str:
    if at.kind == "sec":
        return "front" if at.sec.kind == SectionKind.FRONT_MATTER else "chapter"
    return at.kind


def same(a: At | None, b: At | None) -> bool:
    """Are these one row? (By the thing itself, never by where it stands in the list.)"""
    return a is not None and b is not None and a.kind == b.kind and a.obj is b.obj and a.sec is b.sec \
        and (a.kind != "problem" or a.n == b.n)


def is_top(at: At) -> bool:
    return at.kind == "part" and (at.obj is None or partnames.at_top(at.sec, at.obj))


def _key(at: At) -> str:
    here = _place(at.page, at.y).replace(":", "|")
    return {"sec": f"c|{here}", "part": f"{'t' if is_top(at) else 'p'}|{here}", "page": f"q|{at.page}|{at.n}",
            "missing": f"m|{at.n}|{at.title}", "problem": f"x|{at.n}"}[at.kind]


def subs_of(t: "WorkTable", s: "Section", i: int = -1) -> list[dict[str, Any]]:
    """The rows under a chapter: those the Backend has made for its own list, when they are of this plan."""
    e, have = t.e, t.b._sections.rows
    if noun(e) == "paper" or not s.subsections and not s.first_left_out:
        return []
    if 0 <= i < len(have) == len(e.plan.sections):
        return have[i]["subsections"]
    return rows_of(s, e.whole_file, t.b._whole_pages(e))


def row_of(t: "WorkTable", at: At) -> dict[str, Any] | None:
    """The part's row, as the exporter cuts it."""
    k = k_of(at.sec, at.obj)
    return next((r for r in subs_of(t, at.sec, index_of(t.e.plan, at.sec)) if r["k"] == k), None)


# ---- the rows ------------------------------------------------------------------
def table_rows(t: "WorkTable") -> tuple[list[dict[str, Any]], list[tuple[str, At | None]], dict[str, Any]]:
    """The rows, what each stands for (None = a head line), and the words over the table."""
    b, e = t.b, t.e
    plan, paper = e.plan, noun(e) == "paper"
    out: list[dict[str, Any]] = []
    refs: list[tuple[str, At | None]] = []
    used: set[str] = set()

    def row(kind: str, at: At | None, key: str = "", **kw: Any) -> None:
        key = key or _key(at)
        while key in used:                             # two that begin at one place are two rows all the same
            key += "'"
        used.add(key)
        r = BLANK | {"key": key, "kind": kind} | kw
        if at is not None and same(at, t.now):
            r["marked"] = True
            if t.draft is not None:
                r["isDraft"], r["starts"] = True, str(t.draft[0])
        r["state"] = r["state"] or STATE.get(r["st"], "")
        out.append(r)
        refs.append((key, at))

    kids: dict[int, list[At]] = {}
    end: list[At] = []
    numbered: dict[int, int] = {}
    for q in t.asked:
        if q.kind == "problem":
            row("problem", q, name=q.title, starts=str(q.page or ""), st="check")
        elif q.kind in ("page", "missing"):
            if q.kind == "page":                       # its n = which of the questions about that page
                q.n = numbered[q.page] = numbered.get(q.page, -1) + 1
            si = q.row["sectionIndex"] if q.page else -1
            (kids.setdefault(si, []) if si >= 0 else end).append(q)
    asked_parts = {(id(q.sec), id(q.obj)) for q in t.asked if q.kind == "part"}
    opened, unread, seen = t.opened(), set(e.plan.unread or ()), set(e.chapters_seen)
    after = [] if paper or e.whole_file else backmatter.group(plan.sections)
    has_parts, last, own, n_seen, n_own, foldable = any(s.part for s in plan.sections), "", 0, 0, 0, []
    for i, s in enumerate(plan.sections):
        if after and i == after[0]:
            on = [plan.sections[j].included for j in after]
            row("head", None, AFTER, name=backmatter.TITLE, saves=backmatter.saves(plan.sections),
                state="Saved" if all(on) else "Some saved" if any(on) else "Not saved")
        elif i not in after and has_parts and ((s.part or "") != last or i == 0):
            row("head", None, f"h|{s.part or 'Other pages'}", name=s.part or "Other pages")
        last = s.part or ""
        front, kept = s.kind == SectionKind.FRONT_MATTER, saved(t, s)
        looked = s.certainty == Certainty.SURE and chapterticks.place(s) in seen
        if not front:
            own += i not in after
            n_own += s.included
            n_seen += s.included and looked
        subs = subs_of(t, s, i)
        parts = [(of_part(s, r["k"]), r) for r in subs]
        is_open = i in opened and bool(subs)
        if subs:
            foldable.append(is_open)
        doubts = [kept and (id(s), id(p.obj)) in asked_parts for p, _ in parts]
        st = "out" if not kept else ("unread" if s.start_page in unread else "check") if s.certainty == Certainty.CHECK \
            else "seen" if looked or front else "new"
        n = sum(doubts)
        row("front" if front else "chapter", of_section(s), number=number_of(e, s), name=t.name_of(s), starts=str(s.start_page),
            ends=str(s.end_page), pages=str(s.page_count), parts=str(len(subs) or ""), st=st, canOpen=bool(subs), isOpen=is_open,
            tail=f"{n} part{'' if n == 1 else 's'}" if n and not is_open else "", out=not kept)
        under = [(by_page(p), "part", p, r, d) for (p, r), d in zip(parts, doubts) if is_open or d or same(p, t.now)]
        under += [(by_page(q), q.kind, q, None, True) for q in kids.get(i, ())]
        for _, kind, at, r, doubt in sorted(under, key=lambda x: x[0]):
            if kind == "part":
                gone = r["leftOut"] or not kept
                his = at.obj is not None and (at.obj.by_hand or bool(at.obj.answered))
                row("part", at, level=1, name=r["title"], starts=str(r["page"]), ends=str(r["toPage"]),
                    pages=str(r["toPage"] - r["page"] + 1), out=gone, state="" if gone or doubt or r["cuts"] else "Only a bookmark",
                    st="out" if gone else "check" if doubt else "seen" if his or r["place"] in e.parts_seen else "new")
            else:
                _asked_row(row, at, 1)
    for at in end:
        _asked_row(row, at, 0)
    head = {"title": f"{'Papers' if paper else 'Chapters'} {own}", "said": f"{n_seen} of {n_own} starts looked at",
            "canOpenAll": bool(foldable), "allOpen": bool(foldable) and all(foldable), "papers": paper, "empty": ""}
    return out, refs, head


def _asked_row(row, at: At, level: int) -> None:
    if at.kind == "page":
        turn = needwords.group_of(at.row, False) in ("turn", "way")
        row("page", at, level=level, name=f"Page {at.page} · {'turn it?' if turn else 'all right?'}", starts=str(at.page), st="check")
    else:
        row("missing", at, level=level, name=at.obj.title or "Possible start", starts=str(at.page or ""), st="check")


# ---- which boxes a row has -----------------------------------------------------------
def boxes(t: "WorkTable", at: At) -> dict[str, tuple[str, str]]:
    """Each box of a row -> (what it holds now, "" or why it has none)."""
    e, what = t.e, noun(t.e)
    if at.kind == "part":
        r = row_of(t, at) or {"name": "", "page": at.page, "toPage": at.page, "top": True, "last": True, "cuts": True}
        return {"number": ("", "A part has no number."), "name": (r["name"], ""),
                "start": (str(r["page"]), FIRST_PART if is_top(at) else ""),
                "end": (str(r["toPage"]), BOOKMARK if not r["cuts"] else LAST_PART if r["last"] else "")}
    if at.kind != "sec":
        return {"number": ("", NO_PAGE), "name": ("", "There is nothing to name here."), "start": (str(at.page or ""), NO_PAGE),
                "end": ("", NO_PAGE)}
    s = at.sec
    front = FRONT.format(what=what) if s.kind == SectionKind.FRONT_MATTER else ""
    return {"number": (number_of(e, s), "Papers have no number here." if what == "paper" else "" if s.kind == SectionKind.CHAPTER
                       else "Only a chapter has a number."),
            "name": (t.name_of(s) if front else s.title, "The front pages keep their name." if front else ""),
            "start": (str(s.start_page), front), "end": (str(s.end_page), "")}


def begins(t: "WorkTable", at: At) -> str:
    if at.kind == "part":
        r = row_of(t, at)
        return f"“{r['title'] if r else 'The part'}” begins"
    n = number_of(t.e, at.sec) if at.sec is not None else ""
    return f"Chapter {n} begins" if n else f"“{t.name_of(at.sec) if at.sec is not None else at.title or 'It'}” begins"


def joins(t: "WorkTable", s: "Section") -> bool:
    """Can this one go into the one before it? (As the cards of Needs you have it: not the first, not a pair.)"""
    i = index_of(t.e.plan, s)
    return i > 0 and s.paired_with is None and t.e.plan.sections[i - 1].paired_with is None


def page_group(q: At) -> str:
    """What a page question asks: "turn", "way" (which way is not clear), "fix" (something else can be done), "look"."""
    group = needwords.group_of(q.row, False)
    return "fix" if group == "look" and q.obj.suggested is not None and q.obj.suggested.kind in SUGGEST_LABEL else group


# ---- the marked row ----------------------------------------------------------------------
def mark(t: "WorkTable", key: str) -> dict[str, Any]:
    e, at, q = t.e, t.now, t.question()
    have = boxes(t, at)
    m = MARK | {"key": key, "kind": kind_of(at), **{c: have[c][0] for c in COLS},
                **{"can" + c.capitalize(): not have[c][1] for c in COLS}, **{c + "Why": have[c][1] for c in ("number", "start", "end")}}
    left, drawn = bool(t.todo()), t.draft is not None
    go, text = "yes", "Looks right, next"
    if q is not None:
        m["sign"] = "unread" if at.kind == "sec" and at.page in (e.plan.unread or ()) else "check"
        m["strip"], text, m["no"] = _asked(t, at, q)
    elif at.kind == "sec" and not saved(t, at.sec):
        text = SKIP
    if drawn:
        m["draft"], m["start"], m["no"] = True, str(t.draft[0]), ""
        m["strip"] = f"Moved from page {at.page}. Enter keeps it, Esc puts it back."
        text = "Yes, a part" if at.kind == "part" else "Yes, it starts here"
    elif t.elsewhere():
        text, m["no"] = f"Back to page {at.page}", ""
    elif not left and q is None:
        go, text = "back", "Back to checking"
    if at.kind == "part":
        m["names"] = [{"n": n, "text": x, "on": x == m["name"]} for n, x in enumerate(t.b.settings.names()[:9], 1)]
    if t.bad is not None and same(t.bad.at, at):
        m["strip"], m["no"] = t.bad.why, ""
    m["main"] = {"text": text, "keys": "Enter", "id": go}
    return m


def _asked(t: "WorkTable", at: At, q: At) -> tuple[str, str, str]:
    """A question's (words under the row, main button, No button)."""
    e = t.e
    if at.kind == "sec":
        why = needwords.short_why(at.sec.why)
        why = f"This page could not be read. {why}" if at.page in (e.plan.unread or ()) else why
        return why, "Yes, it starts here", "No, join it to the one before" if joins(t, at.sec) else ""
    if at.kind == "part":
        return needwords.short_why(t.b._part_why(at.obj)), "Yes, a part", "No, same part"
    if at.kind == "missing":
        if at.page:
            return needwords.short_why(at.obj.why), "Yes, add it", "No, nothing starts here"
        return needwords.words("nopage", 1, noun(e))["help"], SKIP, "OK"
    if at.kind == "problem":
        return f"{q.row['why']} {needwords.words('problem', 1, noun(e))['help']}".strip(), SKIP, ""
    why, group = needwords.short_why(at.obj.why), page_group(q)
    if group == "turn":
        return why, "Yes, turn it", "No, leave it"
    if group == "way":
        return f"{why} Turn it with R or Shift+R.", SKIP, "No, leave it"
    if group == "fix":
        return why, SUGGEST_LABEL[at.obj.suggested.kind], "It is all right"
    return why, "It is all right", ""


# ---- the page beside the table -----------------------------------------------------------
def page(t: "WorkTable") -> dict[str, Any]:
    if t.still is not None:                               # the page he turned; its part went, so there is no line on it
        x, last = t.still.page, t.e.plan.page_count
        return {**PAGE, "page": x, "caption": f"Page {x}", "leftOut": _left_out(t.e, x), "note": "turned", "hint": part_went(t.e, t.still),
                "near": [{"page": p if p <= last else 0, "label": word, "canPress": False, "canShow": False}
                         for p, word in ((x - 1, "Before"), (x + 1, "Next"), (x + 2, "Then"))]}
    e, at, q = t.e, t.now, t.question()
    p, y = t.draft or (at.page, at.y)
    ends, moves = t.look_end and at.kind in ("sec", "part") and t.draft is None, movable(t, at)
    if ends:
        r = row_of(t, at) if at.kind == "part" else None
        p, y = (r["toPage"], r["toY"]) if r else (at.sec.end_page, at.sec.end_y)
    out = {**PAGE, "page": p, "y": float(y), "caption": f"Page {p}" if p else ""}
    if not p:
        return out
    out["leftOut"] = _left_out(e, p)
    front, last = kind_of(at) == "front", e.plan.page_count
    if t.look_at:                                         # another page of the row, only looked at
        p = t.look_at
        out |= {"page": p, "y": 0.0, "caption": f"Page {p}", "leftOut": _left_out(e, p), "marks": _marks(t, p), "hint": LOOKING,
                "note": looked_at(t, at, p)}
    elif ends:
        out["note"] = "where it ends"
    elif at.kind == "page":
        if q is not None and q.row["turn"]:
            out |= {"turn": q.row["turn"], "note": "after turning", "hint": "This is how it will look."}
    else:
        out["note"] = "begins part-way down" if y > 0 else "begins at the top"
        out["line"], out["lineMoves"] = not front and at.kind != "problem", line_moves(t, at)
        out["lineText"] = begins(t, at) if out["line"] else ""
        if front:
            out["note"] = looked_at(t, at, p)
        out["hint"] = LOOKING if front else "" if not moves else \
            "Not there? Press the right place, or drag the line." if out["lineMoves"] else "Not there? Press the page where it begins."
        out["marks"] = _marks(t, p)
    low, high = (at.sec.start_page, at.sec.end_page) if at.kind == "part" else (1, last)
    out["near"] = [{"page": x if 1 <= x <= last else 0, "label": word, "canPress": moves and low <= x <= high,
                    "canShow": 1 <= x <= last and not (moves and low <= x <= high)}
                   for x, word in ((p - 1, "Before"), (p + 1, "Next"), (p + 2, "Then"))]
    return out


def looked_at(t: "WorkTable", at: At, p: int) -> str:
    """Which page of the row this is: "front page 3 of 8"."""
    s = at.sec
    if s is None or not s.start_page <= p <= s.end_page:
        return "not of this row" if s is not None else ""
    what = "front page" if s.kind == SectionKind.FRONT_MATTER else "page"
    return f"{what} {p - s.start_page + 1} of {s.page_count}"


def movable(t: "WorkTable", at: At) -> bool:
    """Has it a start he can move here? (A page question, a possible start and a problem have none.)"""
    return at.kind in ("sec", "part") and not boxes(t, at)["start"][1]


def line_moves(t: "WorkTable", at: At) -> bool:
    """Can its line stand part-way down a page?"""
    return movable(t, at) and (at.kind == "part" or startplace.part_way(t.e, at.sec) and index_of(t.e.plan, at.sec) > 0)


def _marks(t: "WorkTable", p: int) -> list[dict[str, Any]]:
    """What else begins part-way down this page."""
    out = []
    for i, s in enumerate(t.e.plan.sections):
        if not s.start_page <= p <= s.end_page:
            continue
        if s.start_page == p and s.start_y > 0 and s is not t.now.obj:
            out.append({"key": t.key_of(of_section(s)), "y": float(s.start_y), "name": t.name_of(s)})
        for r in subs_of(t, s, i):
            at = of_part(s, r["k"])
            if r["cuts"] and at.obj is not None and at.page == p and at.y > 0 and at.obj is not t.now.obj and not is_top(at):
                out.append({"key": t.key_of(at), "y": float(at.y), "name": r["title"]})
    return out


# ---- the menus --------------------------------------------------------------------------------
def entry(what: str, text: str, keys: str = "", on: Any = True) -> dict[str, Any]:
    return {"id": what, "text": text, "keys": keys, "on": bool(on)}


def menu(t: "WorkTable", at: At) -> list[dict[str, Any]]:
    body = {"sec": _chapter_menu, "part": _part_menu, "page": _page_menu}.get(at.kind, _other_menu)(t, at)
    uid = t.e.uid
    return body + [dict(LINE), entry("undo", "Undo", "Ctrl+Z", t.b._undo.get(uid)), entry("redo", "Redo", "Ctrl+Y", t.b._redo.get(uid))]


def book_menu(t: "WorkTable", head: dict[str, Any]) -> list[dict[str, Any]]:
    return after_menu(t, last=False) + [entry("allopen", "Hide all parts" if head["allOpen"] else "Show all parts", on=head["canOpenAll"]),
            entry("contents", "Type the start pages from the contents page…", on=t.e is not None and not t.e.whole_file)]


def end_entry(plan: Any, i: int) -> dict[str, Any]:
    """"Chapters end here", or on a row after them the way back."""
    return entry("endhere", "This is a chapter too" if i in backmatter.group(plan.sections) else "Chapters end here",
                 on=backmatter.can_end(plan, i))


def after_menu(t: "WorkTable", last: bool = True) -> list[dict[str, Any]]:
    """The head line of "After the chapters": its switch in words, and the way back."""
    rows = [t.e.plan.sections[i] for i in backmatter.group(t.e.plan.sections)] if t.e is not None and not t.e.whole_file else []
    if not rows or noun(t.e) == "paper":
        return []
    return [entry("aftersave", "Save nothing after the chapters" if all(s.included for s in rows) else "Save all after the chapters")] \
        + ([entry("allchapters", "These are chapters too")] if last else [dict(LINE)])


OPEN = "Open it with the pages around it"


def _zoom() -> dict[str, Any]:
    return entry("zoom", "Enlarge its page", "Z")


def _chapter_menu(t: "WorkTable", at: At) -> list[dict[str, Any]]:
    e, s, plan = t.e, at.sec, t.e.plan
    i, own, kept, what = index_of(plan, s), s.kind == SectionKind.FRONT_MATTER, saved(t, s), noun(e)
    parts = s.kind == SectionKind.CHAPTER and what == "chapter"
    return [entry("open", OPEN), entry("rename", "Rename", "F2", not own),
            entry("notlooked", "Not looked at yet") if chapterticks.looked(e, s) else entry("right", "Looks right", "Enter", kept and not own),
            dict(LINE), entry("earlier", "Starts a page earlier", on=not own and s.start_page > 1),
            entry("later", "Starts a page later", on=not own and s.start_page < s.end_page),
            entry("before", "Join with the one before", "Del", i > 0 and not own),
            entry("joinnext", "Join with the next one", "J", i + 1 < len(plan.sections)),
            entry("inside", f"A new {what} begins inside it", "C", not own and s.end_page > s.start_page and s.paired_with is None),
            entry("out", "Leave it out of the export" if kept else "Put it back in the export", "L"),
            entry("whole", "Parts allowed in it again" if s.whole else "Keep whole, no parts",
                  on=parts and (s.whole or bool(s.subsections))),
            *([dict(LINE), end_entry(plan, i)] if what == "chapter" and not own and not e.whole_file else []),
            dict(LINE), _zoom(), entry("all", "Show in all pages")]


def _part_menu(t: "WorkTable", at: At) -> list[dict[str, Any]]:
    r = row_of(t, at)
    if r is None:
        return [entry("open", OPEN)]
    name, cuts, named = r["title"], r["cuts"], bool(r["name"])
    return [entry("open", OPEN), entry("rename", "Rename", "F2"), entry("right", "Looks right", "Enter"), dict(LINE),
            entry("before", "Not a part, join it to the one before", "Del", not is_top(at)),
            entry("out", "Put it back" if r["leftOut"] else "Leave this part out", "L", cuts),
            entry("outall", f"{'Put back' if r['leftOut'] else 'Leave out'} every “{name}”", on=named and cuts),
            entry("every", f"Rename “{name}” in every chapter", "W", named), dict(LINE), _zoom(), entry("all", "Show in all pages")]


def _page_menu(t: "WorkTable", at: At) -> list[dict[str, Any]]:
    what, part = noun(t.e), holder(t.e.plan, at.page)
    return [entry("open", OPEN), entry("newhere", f"A new {what} begins here", "", not any(s.start_page == at.page for s in t.e.plan.sections)),
            entry("parthere", "A part begins inside this chapter…", "P", what == "chapter" and part is not None and part.kind == SectionKind.CHAPTER),
            dict(LINE), entry("tr", "Turn right", "R"), entry("tl", "Turn left", "Shift+R"),
            entry("tu", "Turn upside down", "U"),
            entry("pageout", "Keep the page" if _left_out(t.e, at.page) else "Leave the page out", "L"),
            entry("straight", "Straighten by hand…"), entry("rescan", "Use a rescan…"), entry("move", "Move earlier or later…"),
            dict(LINE), _zoom(), entry("all", "Show in all pages", "G")]


def _other_menu(t: "WorkTable", at: At) -> list[dict[str, Any]]:
    return [entry("open", OPEN, on=at.page), dict(LINE), entry("all", "Show in all pages", on=at.page)]


def find(t: "WorkTable", kind: str, pg: int, y: float) -> At | None:
    """The row of this kind at this place; None = there is none."""
    plan = t.e.plan
    if kind in ("page", "missing"):
        return next((q for q in t.asked if q.kind == kind and q.page == pg), None)
    for i, s in enumerate(plan.sections):
        if kind == "part" and s.start_page <= pg <= s.end_page:
            for r in subs_of(t, s, i):
                at = of_part(s, r["k"])
                if at.page == pg and abs(at.y - y) < partnames.TOP_SAME:
                    return at
        elif kind == "chapter" and s.start_page == pg and abs(s.start_y - y) < partnames.TOP_SAME:
            return of_section(s)
    return None


def after_turning(t: "WorkTable", was: At | Turned) -> At | Turned | None:
    """A part Split+ found that went when its page was turned: that page; the part itself once it is back."""
    if isinstance(was, Turned):
        new = _on_turned_page(t, was)
        return new.obj if new is not None and new.kind == "page" else new
    gone = _went_by_turning(t, was) if was.kind == "part" else None
    return gone


def fallback(t: "WorkTable", pg: int, y: float) -> At | None:
    s = holder(t.e.plan, pg, y) if pg else None
    return of_section(s) if s is not None else None

