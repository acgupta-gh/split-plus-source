"""What the new working screen shows (28 Dec 2026): the left list, the one thing in front with its question,
and the three starts side by side, as plain rows and maps for QML. Words only: nothing here changes a book.
The actions, the draft and the way back are WorkScreen's (workvm.py).
"""
from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any

from splitplus import backmatter
from splitplus.models import BookMode, BookPlan, Certainty, FixKind, Section, SectionKind, SubSection
from splitplus.subsections import partnames
from splitplus.ui import chapterticks, needs as needwords, startplace, turnedparts
from splitplus.ui.backend_common import SUGGEST_LABEL, _unread_text
from splitplus.ui.terms import WORDS
from splitplus.ui.partrows import TOP, _place, rows_of

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry
    from splitplus.ui.workvm import WorkScreen

ROLES = ["key", "head", "group", "st", "num", "title", "tail", "pageText", "on", "quiet", "count", "saves"]
RANK = {"sec": 0, "missing": 1, "part": 2, "page": 3}


class At:
    """One place he can stand at: a chapter's start, a part, a question about a page, the three side by side...
    Held by the object AND by where it begins, since Undo and a part search put copies in its place."""

    __slots__ = ("kind", "obj", "sec", "page", "y", "n", "title", "row", "asked", "back", "batch", "focus", "what", "before")

    def __init__(self, kind: str, obj: Any = None, sec: Section | None = None, page: int = 0, y: float = 0.0, **kw: Any):
        self.kind, self.obj, self.sec, self.page, self.y = kind, obj, sec, page, y
        self.n, self.title, self.row, self.asked, self.back = 0, "", None, False, False
        self.batch: list[At] = []
        self.focus, self.what, self.before = 0, "", None
        for k, v in kw.items():
            setattr(self, k, v)

    def copy(self) -> "At":
        c = copy.copy(self)
        c.batch = [copy.copy(x) for x in self.batch]
        return c


def of_section(s: Section, **kw: Any) -> At:
    return At("sec", s, s, s.start_page, s.start_y, title=s.title, **kw)


def of_part(s: Section, k: int, **kw: Any) -> At:
    """Part k of a chapter (TOP = its first part, which no line names)."""
    x = s.subsections[k] if k >= 0 else None
    return At("part", x, s, x.start_page if x else s.start_page, x.start_y if x else s.start_y, **kw)


class Turned:
    """Stands in for a part Split+ found that went when its page was turned: its heading cannot be read that way.
    The page stays in front, so that turning on turns this page and no other."""

    __slots__ = ("page", "y", "kind", "name")

    def __init__(self, page: int, y: float, kind: Any, name: str):
        self.page, self.y, self.kind, self.name = page, y, kind, name


class Shown(Turned):
    """Any page of the book shown large, only to be read (30 Dec 2026: page 7, the contents list, could not be opened)."""

    __slots__ = ()

    def __init__(self, page: int):
        super().__init__(page, 0.0, None, "")


# ---- finding places ------------------------------------------------------------
def holder(plan: BookPlan, page: int, y: float = 0.0) -> Section | None:
    """The chapter that holds this place (of two sharing a page, the one whose share it is)."""
    out = None
    for s in plan.sections:
        if s.start_page <= page <= s.end_page and (out is None or (s.start_page, s.start_y) <= (page, y + 1e-6)):
            out = s
    return out


def index_of(plan: BookPlan, s: Section | None) -> int:
    return next((i for i, x in enumerate(plan.sections) if x is s), -1)


def section_at(plan: BookPlan, at: At) -> Section | None:
    """The chapter `at` stands for in the plan as it is now: itself, else what begins at its place."""
    if index_of(plan, at.obj) >= 0:
        return at.obj
    return next((s for s in plan.sections if s.start_page == at.page and abs(s.start_y - at.y) < partnames.TOP_SAME), None)


def part_rows(vm: "WorkScreen", s: Section) -> list[dict[str, Any]]:
    e = vm.e
    return rows_of(s, e.whole_file, vm.b._whole_pages(e))


def k_of(s: Section, x: SubSection | None) -> int:
    return next((k for k, y in enumerate(s.subsections) if y is x), TOP)


def _part_again(vm: "WorkScreen", at: At) -> At | None:
    """The same part, or none: never the part that now stands in its row."""
    plan, found = vm.e.plan, None
    for s in plan.sections:
        if at.obj is not None and any(x is at.obj for x in s.subsections):
            found = (s, k_of(s, at.obj))
    if found is None:
        s = holder(plan, at.page, at.y)
        if s is None:
            return None
        k = next((k for k, x in enumerate(s.subsections) if x.start_page == at.page and abs(x.start_y - at.y) < partnames.TOP_SAME), None)
        if k is None and (at.page, round(at.y, 4)) != (s.start_page, round(s.start_y, 4)):
            return None
        found = (s, TOP if k is None else k)
    s, k = found
    return of_part(s, k) if any(r["k"] == k for r in part_rows(vm, s)) else None


def _on_turned_page(vm: "WorkScreen", gone: Turned) -> At | None:
    """The part that went when its page was turned, if one of its kind begins on that page again; else the page itself."""
    s = next((s for s in vm.e.plan.sections if s.start_page <= gone.page <= s.end_page
              and any(x.start_page == gone.page and x.kind == gone.kind for x in s.subsections)), None)
    if s is not None:
        x = min((x for x in s.subsections if x.start_page == gone.page and x.kind == gone.kind), key=lambda x: abs(x.start_y - gone.y))
        k = k_of(s, x)
        if any(r["k"] == k for r in part_rows(vm, s)):
            return of_part(s, k)
    return At("page", gone, holder(vm.e.plan, gone.page, gone.y), gone.page, 0.0) if 1 <= gone.page <= vm.e.plan.page_count else None


def _went_by_turning(vm: "WorkScreen", at: At) -> Turned | None:
    """Did this part (Split+'s own guess) go because its page was turned, or is that page being read again?"""
    x, plan = at.obj, vm.e.plan
    if x is None or x.by_hand or not (vm.e.turns_checking or turnedparts.turns_of(plan).get(at.page)):
        return None
    s = holder(plan, at.page, at.y)
    if s is None or partnames.is_dropped(s, x):
        return None
    return Turned(at.page, at.y, x.kind, partnames.name_of(x) or "A part")


def again(vm: "WorkScreen", at: At | None) -> At | None:
    """Where `at` is in the plan as it stands now; None = it is gone."""
    if at is None:
        return None
    e, new = vm.e, None
    plan = e.plan
    if at.kind in ("sec", "end"):
        s = section_at(plan, at) or holder(plan, at.page, at.y)
        new = of_section(s) if s is not None else None
        if new is not None:
            new.kind = at.kind
    elif at.kind == "part":
        new = _part_again(vm, at)
        gone = _went_by_turning(vm, at) if new is None else None
        if gone is not None:
            new = _on_turned_page(vm, gone)
        if new is None:
            s = holder(plan, at.page, at.y)
            new = of_section(s) if s is not None else None
    elif at.kind == "missing":
        g = next((g for g in plan.suggestions if g is at.obj), None) \
            or next((g for g in plan.suggestions if (g.page or 0) == at.page and g.title == at.title), None)
        new = of_missing(g) if g is not None else None
    elif at.kind == "page" and isinstance(at.obj, Turned):
        new = _on_turned_page(vm, at.obj)
    elif at.kind == "page":
        d = next((d for d in e.page_doubts if d is at.obj), None) \
            or next((d for d in e.page_doubts if (d.page, d.why) == (at.page, at.title)), None)
        new = At("page", d, None, d.page, 0.0, title=d.why) if d is not None else None
    elif at.kind == "problem":
        new = next((q for q in vm.asked if q.kind == "problem" and q.title == at.title and q.n == at.n), None) \
            or next((q for q in vm.asked if q.kind == "problem"), None)
        new = new.copy() if new is not None else None
    elif at.kind == "new":
        s = section_at(plan, of_section(at.sec)) if at.sec is not None else None
        new = at.copy() if s is not None else None
        if new is not None:
            new.sec = s
        return new
    elif at.kind == "look":
        left = []
        for x in at.batch:
            s = section_at(plan, x)
            if s is not None:
                left.append(of_section(s))
        if left:
            new = At("look", batch=left, focus=max(0, min(at.focus, len(left) - 1)))
            new.obj = new.sec = left[new.focus].obj
            new.page, new.y = left[new.focus].page, left[new.focus].y
            return new
    elif at.kind == "parts":
        from splitplus.ui import workparts
        return workparts.again(vm, at, section_at(plan, at))
    if new is not None:
        new.asked, new.back, new.before = at.asked and new.kind == at.kind, at.back, at.before
    return new


def of_missing(g: Any, **kw: Any) -> At:
    return At("missing", g, None, g.page or 0, 0.0, title=g.title, **kw)


def questions(vm: "WorkScreen", key: Any = None) -> list[At]:
    """Everything asked, in the order it is asked (`order`; the table: `by_page`, down its rows)."""
    b, e = vm.b, vm.e
    plan, out, blocks = e.plan, [], len(e.plan_problems())
    for i, r in enumerate(b._needs.rows):
        si, k = r["sectionIndex"], r["itemIndex"]
        try:
            if i < blocks:
                s = plan.sections[si] if 0 <= si < len(plan.sections) else None
                q = At("problem", s, s, s.start_page if s else 0, s.start_y if s else 0.0, n=i, title=r["title"])
            elif r["kind"] == "section":
                q = of_section(plan.sections[si])
            elif r["kind"] == "suggestion":
                q = of_missing(plan.suggestions[k], n=k)
            elif r["kind"] == "part":
                q = of_part(plan.sections[si], k)
            else:
                d = e.page_doubts[k]
                q = At("page", d, None, d.page, 0.0, title=d.why)
        except IndexError:                     # (the rows are of a plan just changed: told again in a moment)
            continue
        q.row, q.asked = r, True
        out.append(q)
    out.sort(key=key or order)
    return out


def by_page(at: At) -> tuple:
    """The book's own order: what blocks the export, then page by page, then what has no page."""
    if at.kind == "problem":
        return 0, at.n, 0.0, 0
    if at.kind == "missing" and not at.page:
        return 2, at.n, 0.0, 0
    return 1, at.page, round(at.y, 4), RANK.get(at.kind, 0)


PLACES = ("chapters", "parts", "pages")                # the order of the work, and of the bar
NONE_LEFT = {"chapters": 0, "parts": -1, "pages": 0}   # (no book in front)


def order(at: At) -> tuple:
    """The order questions are asked in: all about the chapters, then the parts, then the pages (his yes of 31 Dec 2026);
    inside each the book's own order. The page and the height stand where `by_page` has them."""
    p = by_page(at)
    if isinstance(at.obj, Turned):                     # (a page kept in front is no question about pages)
        return (1 if isinstance(at.obj, Shown) else 3, *p[1:])
    return ({"part": 3, "parts": 4, "page": 5}.get(at.kind, p[0]), *p[1:])


def place_at(p: tuple) -> str:
    """In which place of the bar something with this `order` stands."""
    return "chapters" if p[0] < 3 else "parts" if p[0] < 5 else "pages"


def next_asked(asked: list[At], p: tuple | None, place: str) -> At | None:
    """The question after p in that place, then round again; None = that place has none left."""
    those = [q for q in asked if place_at(order(q)) == place]
    return next((q for q in those if p is not None and order(q) > p), those[0] if those else None)


def to_look(e: "BookEntry") -> list[Section]:
    if e.whole_file:                                   # one chapter, from its first page to its last: no start to look at
        return []
    return [s for s in e.plan.sections if s.included and s.certainty == Certainty.SURE
            and s.kind != SectionKind.FRONT_MATTER and not chapterticks.looked(e, s)]


def key_of(e: "BookEntry", at: At) -> str:
    """A name for the row that stays the same while the book does."""
    if at.kind == "part":
        subs = at.sec.subsections if at.sec is not None else []
        here = _place(at.page, at.y)
        twins = [x for x in subs if _place(x.start_page, x.start_y) == here]
        n = next((i for i, x in enumerate(twins) if x is at.obj), 0)
        return f"p:{here}" + (f":{n}" if n else "")
    if at.kind == "missing":
        same = [g for g in e.plan.suggestions if (g.page or 0) == at.page]
        return f"m:{at.page}:{next((i for i, g in enumerate(same) if g is at.obj), 0)}"
    if at.kind == "page" and isinstance(at.obj, Turned):
        return f"t:{at.page}"
    if at.kind == "page":
        same = [d for d in e.page_doubts if d.page == at.page]
        return f"q:{at.page}:{next((i for i, d in enumerate(same) if d is at.obj), 0)}"
    if at.kind == "problem":
        return f"x:{at.n}"
    if at.kind in ("sec", "end"):
        return f"s:{_place(at.page, at.y)}"
    if at.kind == "parts":
        return f"a:{_place(at.page, at.y)}"
    return at.kind


# ---- words ---------------------------------------------------------------------
def noun(e: "BookEntry") -> str:
    return "paper" if e.plan.mode == BookMode.SAMPLE_PAPERS else "chapter"


def number_of(e: "BookEntry", s: Section) -> str:
    return (s.number or "") if s.kind == SectionKind.CHAPTER and noun(e) == "chapter" else ""


def called(e: "BookEntry", s: Section, name: bool = True) -> str:
    """"chapter 4", "the front pages", or the title."""
    if s.kind == SectionKind.FRONT_MATTER:
        return "the front pages"
    n = number_of(e, s)
    return f"chapter {n}" if n else f"“{s.title}”" if s.title and name else f"the {noun(e)}"


def pages_text(a: int, b: int) -> str:
    return f"page {a}" if a == b else f"pages {a} to {b}"


def saved(vm: "WorkScreen", s: Section) -> bool:
    return s.included and (s.kind != SectionKind.FRONT_MATTER or bool(vm.b.settings.include_front_matter))


def _unread(e: "BookEntry", page: int) -> bool:
    return page in (e.plan.unread or ())


def _left_out(e: "BookEntry", page: int) -> bool:
    return any(f.page == page and f.kind == FixKind.DROP_BLANK and f.applied for f in e.plan.fixes)


# ---- the left list -------------------------------------------------------------
def list_rows(vm: "WorkScreen") -> tuple[list[dict[str, Any]], dict[str, At]]:
    b, e, front = vm.b, vm.e, vm.at
    out, refs = [], {}

    def row(group: str, at: At | None = None, **kw: Any) -> None:
        r = dict.fromkeys(ROLES, "") | {"head": False, "on": False, "quiet": False, "count": 0, "group": group} | kw
        if at is not None:
            r["key"] = key_of(e, at)
            while r["key"] in refs:                    # two that begin at one place are two rows all the same
                r["key"] += "'"
            refs[r["key"]] = at
        out.append(r)

    def head(group: str, title: str, n: int, none: str) -> None:
        row(group, head=True, title=title, count=n)
        if not n and none:
            row(group, title=none, quiet=True)

    has_parts, last = any(s.part for s in e.plan.sections), {"look": "", "done": ""}
    after = {id(e.plan.sections[i]) for i in backmatter.group(e.plan.sections)} if noun(e) == "chapter" and not e.whole_file else set()

    def under(group: str, s: Section) -> None:     # a book in Part A and Part B: which of them the next rows are of
        part = backmatter.TITLE if id(s) in after else s.part or "Other pages"
        if (has_parts or id(s) in after) and part != last[group]:
            row(group, title=part, st="part", saves=backmatter.saves(e.plan.sections) if id(s) in after else "")
            last[group] = part

    head("need", WORDS["needs"], len(vm.asked), "No questions left.")
    for q in vm.asked:
        s, r = q.sec, q.row
        if q.kind == "problem":
            row("need", q, st="check", title=r["title"], pageText=str(r["page"] or ""))
        elif q.kind == "sec":
            row("need", q, st="unread" if _unread(e, q.page) else "check", num=number_of(e, s), title=b._name_of(s), pageText=str(q.page))
        elif q.kind == "part":
            row("need", q, st="check", title=partnames.name_of(q.obj) or b._part_name(q.obj), tail="part", pageText=str(q.page))
        elif q.kind == "page":
            turn = needwords.group_of(r, False) in ("turn", "way")
            row("need", q, st="check", title=f"Page {q.page}", tail="turn it?" if turn else "", pageText=str(q.page))
        else:
            row("need", q, st="check", title=q.obj.title or "Possible start", pageText=str(q.page or ""))
    if e.whole_file:
        return _chapter_file_rows(vm, out, refs, row, head)
    look = to_look(e)
    head("look", "Look at", len(look), "You have seen every start.")
    for s in look:
        under("look", s)
        row("look", of_section(s), st="new", num=number_of(e, s), title=b._name_of(s), pageText=str(s.start_page))
    from splitplus.ui import workparts                 # (it is built on this file)
    workparts.list_rows(vm, row, head)
    waiting = {id(s) for s in look}
    done = [s for s in e.plan.sections if id(s) not in waiting and not (s.included and s.certainty == Certainty.CHECK)]
    head("done", "Done", sum(1 for s in done if saved(vm, s)), "")
    for s in done:
        ok = saved(vm, s)
        under("done", s)
        row("done", of_section(s), st="seen" if ok else "out", num=number_of(e, s), title=b._name_of(s),
            tail="" if ok else "not saved", pageText=str(s.start_page))
    if front is not None and front.kind not in ("look", "new"):
        key = key_of(e, front)
        at = next((r for r in out if r["key"] == key), None)
        if at is None and front.sec is not None:       # a part opened by hand has no row: its chapter's is marked
            key = key_of(e, of_section(front.sec))
            at = next((r for r in out if r["key"] == key), None)
        if at is not None:
            at["on"] = True
    return out, refs


def _chapter_file_rows(vm: "WorkScreen", out: list, refs: dict, row: Any, head: Any) -> tuple[list[dict[str, Any]], dict[str, At]]:
    """A chapter file: its one chapter and the parts of it."""
    b, s = vm.b, vm.e.plan.sections[0]
    if not vm.asked:                                   # (nothing is asked about a chapter file's start)
        out.clear()
    head("done", "A chapter file", 1, "")
    row("done", of_section(s), st="seen", title=b._name_of(s), pageText=str(s.start_page))
    for r in part_rows(vm, s):
        p = _part_row(vm, s, r)
        row("done", of_part(s, r["k"]), st=p["st"], title=p["name"], tail=p["tail"] or "part", pageText=p["page"])
    if vm.at is not None and vm.at.kind != "new":
        key = key_of(vm.e, vm.at)
        for r in out:
            r["on"] = r.get("key") == key
    return out, refs


# ---- the one in front ----------------------------------------------------------
BOXES = {"show": False, "kind": "chapter", "title": "Name", "name": "", "canNumber": False, "number": "",
         "startLabel": "Starts on page", "start": 0, "canStart": False, "canOut": False, "out": False, "canSplit": False, "note": ""}
FRONT = {"kind": "", "key": "", "what": "", "sign": "", "left": "", "heading": "", "why": "", "yes": "", "yesKey": "", "no": "",
         "noKey": "", "extra": [], "page": 0, "y": 0.0, "turn": -1, "draft": False, "line": False, "lineMoves": False,
         "lineText": "", "pageText": "", "pageNote": "", "hint": "", "before": {"page": 0, "text": "", "note": ""}, "near": [],
         "marks": [], "leftOut": False, "unreadNote": "", "boxes": BOXES, "names": [], "partsHead": "", "parts": [],
         "canAddPart": False, "partsNote": "", "shown": False, "place": ""}
LOOK = {"cards": [], "focus": 0, "said": "", "yes": "", "canBack": False}
PRESS_PLACE = "Not there? Press the right place, or use Left and Right."
NOT_THERE = "Not there? Press the right place, or drag the line."


def front(vm: "WorkScreen") -> dict[str, Any]:
    e, at = vm.e, vm.at
    f = copy.deepcopy(FRONT)
    if e is None or at is None:
        return f
    f["kind"], f["key"] = at.kind, key_of(e, at)
    if e.plan.unread:
        f["unreadNote"] = _unread_text(e.name, e.plan.unread, e.plan.unread_why)
    f["place"] = "" if at.kind == "end" else "parts" if e.whole_file or at.kind == "new" and at.what == "part" else place_at(order(at))
    q = vm.question()
    if q is not None:
        n = sum(1 for x in vm.asked if place_at(order(x)) == place_at(order(at)))      # (what is left in this place, as the bar says)
        f["sign"], f["left"] = "check", f"{n} questions left" if n > 1 else "the last question" if len(vm.asked) == 1 else "the last one here"
    f["page"], f["y"] = vm.place()
    f["draft"] = vm.draft is not None
    f["dropText"], f["next"] = vm._drop_words(), _drawn_next(vm, at)
    {"look": _look_front, "parts": _look_front, "sec": _sec, "end": _end, "part": _part, "missing": _missing, "page": _page, "problem": _problem,
     "new": _new}[at.kind](vm, at, f, q)
    if at.kind in ("look", "parts"):
        return f
    page, y = f["page"], f["y"]
    if page:
        f["pageText"] = f"Page {page}"
        f["leftOut"] = _left_out(e, page)
        if at.kind != "page":
            f["pageNote"] = "begins part-way down" if y > 0 else "begins at the top"
            _around(vm, at, f)
    if f["leftOut"] and not f["boxes"]["note"]:
        f["boxes"]["note"] = f"Page {page} is left out of its file."
    return f


def _drawn_next(vm: "WorkScreen", at: At) -> dict[str, int] | None:
    """The page an answer leads on to, so that it can be drawn ahead."""
    others = [x for x in vm.asked if x.page and (x.kind, x.page, x.y) != (at.kind, at.page, at.y)]
    if at.kind == "new" or not others:
        return None
    x = next_asked(others, order(at), place_at(order(at))) or others[0]
    return {"page": x.page, "turn": (x.row or {}).get("turn", 0) if x.kind == "page" else 0}


def _around(vm: "WorkScreen", at: At, f: dict[str, Any]) -> None:
    """The page before, the pages round it, and what else begins on the page shown."""
    e, page, y = vm.e, f["page"], f["y"]
    plan, last = e.plan, e.plan.page_count
    if page > 1:
        ends = next((s for s in plan.sections if s.end_page == page - 1 and s is not at.sec), None)
        own = at.sec is not None and at.kind == "part" and at.sec.start_page <= page - 1
        f["before"] = {"page": page - 1, "text": f"Page {page - 1}",
                       "note": f"end of {called(e, ends)}" if ends is not None and not own else "the page before"}
    else:
        f["before"] = {"page": 0, "text": "The book begins here", "note": ""}
    a = max(1, min(vm.window(page) - 3, last - 7))
    starts = {}
    for s in plan.sections:
        n = number_of(e, s)
        starts.setdefault(s.start_page, f"Ch {n}" if n else "Front" if s.kind == SectionKind.FRONT_MATTER else "starts")
    if noun(e) == "paper":
        for n, s in enumerate((s for s in plan.sections if s.kind != SectionKind.FRONT_MATTER), 1):
            starts[s.start_page] = f"No. {n}"
    f["near"] = [{"page": p, "label": starts.get(p, ""), "cur": p == page} for p in range(a, min(last, a + 7) + 1)]
    marks = []
    for s in plan.sections:
        if s.start_page == page and s.start_y > 0 and s is not at.obj:
            marks.append({"key": key_of(e, of_section(s)), "y": s.start_y, "name": vm.b._name_of(s)})
        if not s.start_page <= page <= s.end_page or s.kind != SectionKind.CHAPTER:
            continue
        for r in part_rows(vm, s):
            x = s.subsections[r["k"]] if r["k"] >= 0 else None
            if x is not None and x.start_page == page and x.start_y > 0 and x is not at.obj and r["cuts"]:
                marks.append({"key": key_of(e, of_part(s, r["k"])), "y": x.start_y, "name": r["title"]})
    f["marks"] = marks


def _boxes(vm: "WorkScreen", s: Section, f: dict[str, Any]) -> None:
    e, own = vm.e, s.kind == SectionKind.FRONT_MATTER
    f["boxes"] = BOXES | {"show": not own, "name": s.title, "canNumber": s.kind == SectionKind.CHAPTER and noun(e) == "chapter",
                          "number": s.number or "", "start": f["page"], "canStart": not own, "canOut": not own or bool(vm.b.settings.include_front_matter),
                          "out": not saved(vm, s),
                          "canSplit": not own and s.paired_with is None and s.end_page > s.start_page}
    if e.whole_file:                                   # it stays one chapter: only its name is his to change
        f["boxes"] |= {"canNumber": False, "canStart": False, "canOut": False, "canSplit": False}
    chapter, rows = s.kind == SectionKind.CHAPTER and noun(e) == "chapter", [] if s.whole else part_rows(vm, s)
    if chapter or rows:                                # (front pages a chapter was joined to have its parts)
        f["partsHead"] = f"Parts of chapter {s.number}" if chapter and s.number else "Parts"
        f["parts"] = [_part_row(vm, s, r) for r in rows]
        f["canAddPart"] = chapter
        f["partsNote"] = "" if rows else "No parts yet." if e.whole_file else "No parts: it is saved whole."


def _part_row(vm: "WorkScreen", s: Section, r: dict[str, Any]) -> dict[str, Any]:
    at, x = of_part(s, r["k"]), s.subsections[r["k"]] if r["k"] >= 0 else None
    # one he drew, moved, named or said yes to needs no second look
    seen = r["place"] in vm.e.parts_seen or x is not None and (x.by_hand or bool(x.answered))
    return {"key": key_of(vm.e, at), "st": "out" if r["leftOut"] else "check" if r["check"] else "seen" if seen else "new",
            "name": r["title"], "tail": "not saved" if r["leftOut"] else "" if r["cuts"] else "bookmark only", "page": str(r["page"]),
            "on": vm.at.kind == "part" and vm.at.sec is s and (vm.at.obj is x), "out": r["leftOut"]}


def _begins(e: "BookEntry", s: Section) -> str:
    n = number_of(e, s)
    return f"Chapter {n} begins" if n else f"{s.title or 'It'} begins"


def _sec(vm: "WorkScreen", at: At, f: dict[str, Any], q: At | None) -> None:
    e, s = vm.e, at.sec
    if e.whole_file:
        return _chapter_file(vm, s, f)
    own, name, si = s.kind == SectionKind.FRONT_MATTER, vm.b._name_of(s), index_of(e.plan, s)
    before = e.plan.sections[si - 1] if si > 0 else None
    f["what"], f["line"], f["lineText"] = "chapter", not own, _begins(e, s)
    f["lineMoves"] = moves = startplace.part_way(e, s) and before is not None
    joins = before is not None and not own and s.paired_with is None and before.paired_with is None
    span = pages_text(s.start_page, s.end_page)
    span = span[0].upper() + span[1:] + "."
    if own:
        f["heading"], f["hint"] = "Front pages", f"These pages come before the first {noun(e)}. Press a small page to see it large."
        f["why"] = f"{span}{'' if saved(vm, s) else ' Not saved.'}"
        if q is not None:                              # a long stretch with no chapter found in it: one may have been missed
            f["heading"] = f"Are the first {s.end_page} pages all front pages?"
            f["why"] = f"No {noun(e)} was found in them, and that is long. If one begins there, open All pages, click its first page and press Ctrl+N."
    elif vm.draft is not None:
        f["heading"], f["why"] = f"Start “{name}” on page {f['page']}{', part-way down' if f['y'] > 0 else ''}?", \
            f"Split+ had page {s.start_page}." if f["page"] != s.start_page else "It was at another place on this page."
    elif q is not None:
        unread = _unread(e, s.start_page)
        f["sign"] = "unread" if unread else "check"
        f["heading"] = ("This page could not be read. " if unread else "") + f"Does “{name}” start here?"
        f["why"] = needwords.short_why(s.why)
        other = needwords.other_page(s.why, s.start_page)
        if other:
            f["extra"] = [{"id": "other", "text": f"It starts on page {other}", "keys": ""}]
    else:
        f["heading"] = name
        f["why"] = ("Not saved. " if not saved(vm, s) else "Looked at. " if chapterticks.looked(e, s) else "Not looked at yet. ") + span
    f["yesKey"] = "Enter"
    f["yes"] = "Yes, start it here" if vm.draft is not None else "Yes, it starts here" if q is not None else \
        "Looks right, go on" if saved(vm, s) else "Leave it so, go on"
    if own and q is not None:
        f["yes"] = "Yes, all front pages"
    if joins:
        f["no"] = "No, join it to the one before" if q is not None and vm.draft is None else "Not a start, join it to the one before"
        f["noKey"] = "Del"
    if vm.draft is not None:
        f["extra"] = [{"id": "cancel", "text": f"Leave it on page {s.start_page}" if f["page"] != s.start_page else "Leave it where it was",
                       "keys": "Esc"}]
    if not own:
        f["hint"] = PRESS_PLACE if moves else "Not there? Press the right page, or use Left and Right."
    _boxes(vm, s, f)


def _chapter_file(vm: "WorkScreen", s: Section, f: dict[str, Any]) -> None:
    """The one chapter of a chapter file: he marks where its parts begin."""
    b, e = vm.b, vm.e
    n, rows = b._hand_parts(e), part_rows(vm, s)
    f["what"], f["heading"] = "chapter", b._name_of(s)
    f["why"] = "This is one chapter. Mark where each part begins: press the page, or P."
    f["hint"] = "Only the parts you mark or say yes to are cut."
    if rows:
        f["yes"], f["yesKey"] = "Go through its parts", "Enter"
    if n:
        f["extra"] = [{"id": "exportParts", "text": b._export_words(True), "keys": "Ctrl+E"}]
    guesses = sum(vm.is_guess(of_part(s, r["k"])) for r in rows if r["k"] >= 0)
    if guesses > 1:                                    # Review's "Keep all guesses"
        f["extra"] = [{"id": "keepAll", "text": f"Say yes to all {guesses} parts found", "keys": ""}, *f.get("extra", [])]
    _boxes(vm, s, f)


def _end(vm: "WorkScreen", at: At, f: dict[str, Any], q: At | None) -> None:
    _sec(vm, at, f, None)
    b, e = vm.b, vm.e
    n = vm.counts[1]
    f["heading"] = "Everything is checked"
    f["why"] = f"No questions are open. All {n} starts looked at." if n != 1 else "No questions are open. The one start is looked at."
    parts = b._can_make_parts(e)
    blue = parts and b._parts_chosen(e)
    f["yes"], f["yesKey"], f["no"], f["noKey"], f["hint"] = b._export_words(blue), "Ctrl+E", "", "", ""
    f["extra"] = [{"id": "exportChapters" if blue else "exportParts", "text": b._export_words(not blue), "keys": ""}] if parts else []
    from splitplus.ui import workparts
    if parts and workparts.in_use(vm):
        f["extra"].append({"id": "parts", "text": "Look at the parts", "keys": ""})


def _names(vm: "WorkScreen", name: str) -> list[dict[str, Any]]:
    return [{"n": n, "text": x, "on": x == name} for n, x in enumerate(vm.b.settings.names()[:9], 1)]


def _part(vm: "WorkScreen", at: At, f: dict[str, Any], q: At | None) -> None:
    e, s, x = vm.e, at.sec, at.obj
    k = k_of(s, x)
    rows = part_rows(vm, s)
    r = next((r for r in rows if r["k"] == k), None) or rows[0]
    name, top = r["title"], r["top"] or r["k"] == TOP
    f["what"], f["line"], f["lineMoves"], f["lineText"] = "part", True, not top, f"“{name}” begins"
    f["yesKey"], f["noKey"] = "Enter", "Del"
    if vm.draft is not None:
        f["heading"] = f"Begin “{name}” on page {f['page']}?"
        f["why"] = f"It was on page {at.page}." if f["page"] != at.page else "It was at another place on this page."
        f["yes"], f["no"] = "Yes, begin it here", "Not a part, join it"
        f["extra"] = [{"id": "cancel", "text": "Leave it where it was", "keys": "Esc"}]
    elif q is not None or vm.is_guess(at):
        f["heading"], f["why"] = f"Does the part “{name}” start here?", needwords.short_why(vm.b._part_why(x))
        if q is None:
            f["sign"], f["why"] = "check", f"{f['why']} It is cut only when you say yes.".strip()
        f["yes"], f["no"] = "Yes, a part starts here", "No, not a part"
    else:
        f["heading"] = name
        f["why"] = ("Not saved. " if r["leftOut"] else "") + f"Part of {called(e, s)}, {pages_text(r['page'], r['toPage'])}."
        f["yes"], f["no"] = "Looks right, next part", "" if top else "Not a part, join it"
    if not f["no"]:
        f["noKey"] = ""
    f["hint"] = "" if top else NOT_THERE
    _boxes(vm, s, f)
    f["boxes"] |= {"kind": "part", "title": "Part name", "name": r["name"], "canNumber": False, "number": "", "canSplit": False,
                   "startLabel": "Begins on page", "canStart": not top, "out": r["leftOut"]}
    f["names"] = _names(vm, r["name"])


def _missing(vm: "WorkScreen", at: At, f: dict[str, Any], q: At | None) -> None:
    g, what = at.obj, noun(vm.e)
    name = g.title or "Possible start"
    f["what"], f["yesKey"], f["noKey"], f["lineText"] = "chapter", "Enter", "Del", f"{g.title or 'It'} begins"
    f["boxes"] = BOXES | {"startLabel": "Starts on page", "start": f["page"], "canStart": True}
    f["why"], f["line"] = needwords.short_why(g.why), bool(at.page or vm.draft)
    f["hint"], f["lineMoves"] = PRESS_PLACE, f["line"]
    if vm.draft is not None:
        f["heading"], f["yes"] = f"Start “{name}” on page {f['page']}?", "Yes, start it here"
        f["why"] = f"Split+ had page {at.page}." if at.page else "Split+ did not find its page."
        f["extra"] = [{"id": "cancel", "text": f"Leave it on page {at.page}" if at.page else "Not here", "keys": "Esc"}]
        f["no"] = "No, nothing starts here"
    elif at.page:
        f["heading"], f["yes"], f["no"] = f"Does a {what} “{name}” start here?", "Yes, it starts here", "No, nothing starts here"
    else:                                              # a title of the contents list that no page shows
        f["kind"] = "problem"
        f["heading"], f["no"] = f"“{name}” was not found in the pages", "It is not in this book"
        f["hint"] = "If it is in the book, go to its first page."


TURNS = ({"id": "left", "text": "Turn left", "keys": "Shift+R"}, {"id": "right", "text": "Turn right", "keys": "R"},
         {"id": "over", "text": "Turn upside down", "keys": "U"})


def part_went(e: "BookEntry", gone: Turned) -> str:
    """Why no part begins on the page he turned."""
    if e.turns_checking:
        return "Split+ is reading the page again."
    return f"“{gone.name}” began here. Split+ cannot find its heading on the page as it is now."


def _shown_large(vm: "WorkScreen", at: At, f: dict[str, Any]) -> None:
    """A page he opened to read: nothing is asked and nothing moves."""
    e, s = vm.e, holder(vm.e.plan, at.page)
    f["what"], f["shown"], f["extra"] = "page", True, [dict(t) for t in TURNS]
    f["heading"] = f"Page {at.page}"
    where = "It is in no file." if s is None else f"It is in {called(e, s)}" + (f", {s.title}." if number_of(e, s) and s.title else ".")
    f["why"] = "Only to look at: nothing is changed."
    f["yes"], f["yesKey"] = "Go back", "Enter"
    f["hint"] = "Press another small page, or use Left and Right."
    f["boxes"] = BOXES | {"canOut": True, "out": _left_out(e, at.page), "note": where}
    _around(vm, at, f)


def _turned(vm: "WorkScreen", at: At, f: dict[str, Any]) -> None:
    """A page he turned, whose part went with it: he goes on turning it, or goes on."""
    e, s = vm.e, holder(vm.e.plan, at.page)
    f["what"], f["why"], f["extra"] = "page", part_went(e, at.obj), [dict(t) for t in TURNS]
    f["heading"] = f"Page {at.page} is turned" if turnedparts.turns_of(e.plan).get(at.page) else f"Page {at.page}"
    f["yes"], f["yesKey"] = "Go on", "Enter"
    f["boxes"] = BOXES | {"canOut": True, "out": _left_out(e, at.page), "note": "" if s is None else f"It is in {called(e, s)}."}
    f["before"] = {"page": at.page - 1, "text": f"Page {at.page - 1}" if at.page > 1 else "The book begins here",
                   "note": "the page before" if at.page > 1 else ""}


def _page(vm: "WorkScreen", at: At, f: dict[str, Any], q: At | None) -> None:
    if isinstance(at.obj, Shown):
        return _shown_large(vm, at, f)
    if isinstance(at.obj, Turned):
        return _turned(vm, at, f)
    e, d = vm.e, at.obj
    r = q.row if q is not None else {"kind": "page", "turn": 0, "why": d.why, "page": d.page}
    group, fix = needwords.group_of(r, False), d.suggested
    s = holder(e.plan, d.page)
    f["what"], f["why"], f["turn"] = "page", needwords.short_why(d.why), r["turn"] or -1
    turns = [dict(t) for t in TURNS]
    f["noKey"], f["extra"] = "Del", turns
    if group == "turn":
        f["heading"], f["yes"], f["yesKey"], f["no"] = "Turn this page the right way up?", "Yes, turn it", "Enter", "No, leave it"
        f["pageNote"] = "after turning"
        f["before"] = {"page": d.page, "text": f"Page {d.page}", "note": "as it is now"}
    elif group == "way":
        f["heading"], f["no"] = "Which way should this page turn?", "Leave it as it is"
    elif fix is not None and fix.kind in SUGGEST_LABEL:
        f["heading"], f["yes"], f["yesKey"] = "Is this page all right?", SUGGEST_LABEL[fix.kind], "Enter"
        f["no"] = "It is all right"
    else:
        f["heading"], f["no"], f["noKey"] = "Is this page all right?", "It is all right", "Enter"
    if d.why.startswith("Page is tilted"):
        f["extra"] = [{"id": "straight", "text": "Straighten by hand…", "keys": ""}, *turns]
    where = "" if s is None else f"It is in {called(e, s)}" + (f", {s.title}." if number_of(e, s) and s.title else ".")
    f["boxes"] = BOXES | {"canOut": True, "out": _left_out(e, d.page), "note": where}
    if not f["before"]["page"]:
        f["before"] = {"page": d.page - 1, "text": f"Page {d.page - 1}" if d.page > 1 else "The book begins here",
                       "note": "the page before" if d.page > 1 else ""}


def _problem(vm: "WorkScreen", at: At, f: dict[str, Any], q: At | None) -> None:
    if at.sec is None:
        f["heading"], f["why"] = (q.row["title"], q.row["why"]) if q is not None else ("The plan has a problem", "")
        return
    drawn = vm.draft is not None
    _sec(vm, at, f, None)
    f["kind"], f["sign"] = "problem", "check"
    if not drawn:
        f["heading"], f["why"] = (q.row["title"], q.row["why"]) if q is not None else ("The plan has a problem", "")
        f["yes"] = f["yesKey"] = ""
    f["no"] = f["noKey"] = ""                          # pages in no file are not answered with "no"


def _new(vm: "WorkScreen", at: At, f: dict[str, Any], q: At | None) -> None:
    f["what"], f["line"], f["sign"], f["left"] = at.what, True, "", ""
    f["no"], f["noKey"] = "Cancel", "Esc"
    if at.what == "chapter":
        what = noun(vm.e)
        f["heading"], f["lineText"] = f"Where does the new {what} begin?", f"New {what} begins"
        f["why"] = "Go to the page and press the place where it begins."
        f["yes"], f["yesKey"] = f"It begins on page {f['page']}" + (", part-way down" if f["y"] > 0 else ""), "Enter"
        f["hint"], f["lineMoves"] = "Press the place, a small page, or use Left and Right.", vm.e.plan.mode == BookMode.TEXTBOOK
        f["boxes"] = BOXES | {"startLabel": "Starts on page", "start": f["page"], "canStart": True}
        return
    f["heading"], f["lineText"], f["lineMoves"] = "Where does the new part begin?", "New part begins", True
    f["why"] = "Press the place where it begins, then pick its name."
    f["names"], f["hint"] = _names(vm, ""), NOT_THERE
    f["boxes"] = BOXES | {"kind": "part", "startLabel": "Begins on page", "start": f["page"], "canStart": True}


# ---- three starts side by side ---------------------------------------------------
def _look_front(vm: "WorkScreen", at: At, f: dict[str, Any], q: At | None) -> None:
    f["what"], f["left"] = "chapter", ""


def look(vm: "WorkScreen") -> dict[str, Any]:
    e, at = vm.e, vm.at
    if e is None or at is None or at.kind != "look":
        return dict(LOOK)
    seen, of = vm.counts
    n = len(at.batch)
    mine = {id(x.obj) for x in at.batch}
    more = any(id(s) not in mine for s in to_look(e))
    words = {1: "This one looks right", 2: "Both look right"}.get(n, "All three look right")
    return {"cards": [{"key": key_of(e, x), "num": number_of(e, x.obj), "title": x.obj.title, "page": x.page, "y": x.y,
                       "canNumber": x.obj.kind == SectionKind.CHAPTER and noun(e) == "chapter", "leftOut": not saved(vm, x.obj)}
                      for x in at.batch],
            "focus": at.focus, "said": f"{seen} of {of} starts looked at. Something wrong? Press the page to open it.",
            "yes": words + (", next" if more else ""), "canBack": vm.can_back()}
