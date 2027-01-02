"""What All pages and Bad pages show (stage 4 of the redesign): their rows and words, for workpages.py.
Nothing here changes a book. The marks, turns and left-out pages of the grid are those of app.allPages, the pages
to scan again those of app.rescan and the fixes those of app.fixes: read, never worked out a second time.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from splitplus.models import SectionKind
from splitplus.ui.backend_common import BY_YOU
from splitplus.ui.pagesteps import LEFT_OUT_BY_YOU, TURNED_BY_YOU
from splitplus.ui.workrows import _left_out, called, holder, number_of

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry
    from splitplus.ui.models import Backend

CELLS = ["page", "tag", "tagKind", "tagY", "sign", "word", "tip", "leftOut", "picked", "cur"]
BAD = ["key", "head", "list", "st", "page", "text", "sub", "button", "back", "fine", "on", "done"]
FRONT = {"key": "", "page": 0, "head": "", "where": "", "leftOut": False, "hasRescan": False, "button": "", "back": ""}
HEADS = {1: "Better to scan again", 2: "Fixed by Split+", 3: "Changed by you", 4: "Looked at by you, and fine"}
BUTTONS = {"scan": "Use a rescan", "missing": "Put the pages in", "order": "Put in order", "copy": "Leave the copy out"}
FINE = "It's fine"
BY_HIM = (TURNED_BY_YOU, LEFT_OUT_BY_YOU, BY_YOU)
RUNNING_PAGES = "Page checks are still running: more marks may come."
RUNNING_BAD = "Bad pages come here when the checks are done."
NOT_FINISHED = "The page checks did not finish. F5 finds the chapters and checks the pages again."
NO_PLACE = ("Split+ is not sure where these pages go: some printed page numbers could not be read. In All pages, "
            "right-click the page they follow and choose “Put a rescanned page in after it”.")


def _lower(text: str) -> str:
    return text[:1].lower() + text[1:]


# ---- All pages ----------------------------------------------------------------------
def word_of(row: dict[str, Any]) -> str:
    """The small word beside a page's number: one, the one that matters most (the tip has them all)."""
    text = row["markText"]
    if row["leftOut"]:
        return "left out"
    if not text:
        return ""
    for begins, word in (("Rescan", "rescan"), ("Moved", "moved"), ("Straightened", "straight"), ("Turned", "turned"),
                         ("Wide", "wide")):
        if text.startswith(begins):
            return word
    if text.startswith("+"):                                     # "+2 pages after": his pages put in here
        n, _, where = text.split(",")[0].split(" ")
        return f"{n} {where}"
    return "sideways?" if "ideways" in text or text.startswith(("Turn right", "Turn left")) else "turn it?"


def _state_words(row: dict[str, Any] | None) -> list[str]:
    """"turned 90° by you", "left out", "from your rescan"."""
    if row is None:
        return []
    text = row["markText"].replace("? Question", "?").replace("Rescan by you", "from your rescan")
    return ([_lower(text)] if text else []) + (["left out"] if row["leftOut"] else [])


def page_words(e: "BookEntry", row: dict[str, Any] | None, page: int) -> str:
    return ", ".join([f"Page {page}", *_state_words(row)])


def _begins(b: "Backend", e: "BookEntry") -> dict[int, list[tuple[str, float, str]]]:
    """Page -> what begins on it, in book order: (chapter | part, how far down, its name)."""
    out: dict[int, list[tuple[str, float, str]]] = {}
    for s, row in zip(e.plan.sections, b._sections.rows):
        name = s.title or ("Front pages" if s.kind == SectionKind.FRONT_MATTER else
                           "" if number_of(e, s) else s.kind.value.replace("_", " ").capitalize())
        name = "  ".join(x for x in (number_of(e, s), name) if x)
        out.setdefault(s.start_page, []).append(("chapter", float(s.start_y or 0.0), name))
        for r in row["subsections"]:                             # the files its parts make; the first begins with it
            if r["cuts"] and not r["top"]:
                out.setdefault(r["page"], []).append(("part", r["fromY"], r["title"]))
    return out


def cells(b: "Backend", e: "BookEntry") -> list[dict[str, Any]]:
    """One row for each page, without what is picked or in front (workpages.py adds that)."""
    begins = _begins(b, e)
    asked = {r["page"] for r in b._needs.rows if r["page"]}
    unread = {*(e.plan.unread or ()), *(e.plan.parts_unread or ())}
    out = []
    for r in b.allPages.rows:
        p, here = r["page"], begins.get(r["page"], ())
        first = next((x for x in here if x[0] == "chapter"), here[0] if here else None)
        same = sum(1 for x in here if first is not None and x[0] == first[0])
        tip = page_words(e, r, p) + "".join(
            f"\n{name.replace('  ', ' ') or 'A ' + kind} begins {'part-way down' if y > 0 else 'here'}" for kind, y, name in here)
        if p in unread:
            tip += "\nThis page could not be read"
        elif p in asked:
            tip += "\nThere is a question about this page"
        out.append({"page": p, "tag": (first[2] + (f"  +{same - 1}" if same > 1 else "")) if first else "",
                    "tagKind": first[0] if first else "", "tagY": first[1] if first else 0.0,
                    "sign": "unread" if p in unread else "check" if p in asked else "", "word": word_of(r), "tip": tip,
                    "leftOut": r["leftOut"], "picked": False, "cur": False})
    return out


def checks_note(b: "Backend", e: "BookEntry | None", panel: str) -> str:
    if e is None or not panel:
        return ""
    if panel == "pages":
        return RUNNING_PAGES if e.quality_running else ""
    if e.quality_running:
        return RUNNING_BAD
    return "" if e.quality_done or b._demo else NOT_FINISHED       # (nothing to say: WorkBad's "No pages need scanning again.")


# ---- Bad pages and fixes ---------------------------------------------------------------
def split(key: str) -> tuple[str, int]:
    """"again:3" -> ("again", 3); "fix:57:rotate:0" -> ("fix", 57)."""
    what, _, rest = key.partition(":")
    n = rest.split(":")[0]
    return what, int(n) if n.isdigit() else -1


def fix_index(e: "BookEntry | None", key: str) -> int:
    """Where the fix this key names stands in the plan's list now; -1 = it is gone."""
    try:
        _, page, kind, nth = key.split(":")
        same = [i for i, f in enumerate(e.plan.fixes) if (str(f.page), f.kind.value) == (page, kind)]
        return same[int(nth)]
    except (AttributeError, IndexError, ValueError):
        return -1


def item_of(b: "Backend", e: "BookEntry", key: str) -> Any:
    """The page checks' line or the fix behind a row; None = it is gone."""
    what, n = split(key)
    if what == "again":
        return b._rescan_item(n)
    i = fix_index(e, key)
    return e.plan.fixes[i] if i >= 0 else None


def meaning(b: "Backend", e: "BookEntry | None", key: str) -> tuple:
    """What a row stands for, to tell at a press whether its number or key now names something else."""
    it = item_of(b, e, key) if e is not None else None
    if it is None:
        return ()
    if key.startswith("again:"):
        return (int(it.page), kind_of(it), str(it.problem), tuple(getattr(it, "pages", ()) or ()),
                tuple(getattr(it, "order", ()) or ()), getattr(it, "before", 0), getattr(it, "after", 0))
    return it.page, it.kind, it.rotate_degrees, it.applied, it.reason


def kind_of(it: Any) -> str:
    return str(getattr(it, "kind", "") or "scan")


def bad(b: "Backend", e: "BookEntry") -> list[dict[str, Any]]:
    """The lists under each other, each with its head; an empty one is not there."""
    unread = {*(e.plan.unread or ()), *(e.plan.parts_unread or ())}
    lists: dict[int, list[dict[str, Any]]] = {1: [], 2: [], 3: [], 4: []}
    for r in b._rescan.rows:
        it, done, why = b._rescan_item(r["row"]), r["done"], r["why"]
        lost = r["kind"] == "missing" and not (getattr(it, "before", 0) or getattr(it, "after", 0))     # no page to put them at
        where = ", ".join(x for x in (f"printed page {r['printed']}" if r["printed"] else "", r["where"]) if x)
        bad_read = r["page"] in unread and r["kind"] == "scan" or "could not be read" in why or "amaged" in why
        lists[1].append({"key": f"again:{r['row']}", "st": "seen" if done else "unread" if bad_read else "check",
                         "page": r["page"], "text": done or why, "sub": why if done else NO_PLACE if lost else where,
                         "button": "" if done or lost else BUTTONS.get(r["kind"], BUTTONS["scan"]),
                         "back": "Take back" if done else "", "fine": "" if done else FINE, "done": bool(done)})
    for r in b._fine_rows:                                        # what he turned down: the same key, so it stays the same line
        lists[4].append({"key": f"again:{r['row']}", "st": "seen", "page": r["page"], "text": r["why"],
                         "sub": f"printed page {r['printed']}" if r["printed"] else "", "button": "", "back": "Take back", "fine": "", "done": True})
    seen: dict[tuple[int, str], int] = {}
    for r in b._fixes.rows:
        k = (r["page"], r["kind"])
        nth = seen[k] = seen.get(k, -1) + 1
        on = bool(r["applied"])
        his = str(r["reason"]).startswith(BY_HIM)                 # ("Fix" is Split+'s word: he only did it)
        lists[3 if his else 2].append({
            "key": f"fix:{r['page']}:{r['kind']}:{nth}", "st": "seen" if on else "new", "page": r["page"], "text": r["label"],
            "sub": r["reason"], "button": "" if on else "Do it again" if his else "Fix it again", "back": "Take back" if on else "",
            "fine": "", "done": on})
    out = []
    for n, rows in lists.items():
        if rows:
            head = {"key": f"head:{n}", "st": "", "page": 0, "text": f"{HEADS[n]} ({len(rows)})", "sub": "", "button": "",
                    "back": "", "fine": "", "done": False}
            out += [dict(r, list=n, head=r is head, on=False) for r in (head, *rows)]
    return out


# ---- the page in front --------------------------------------------------------------------
def front(e: "BookEntry", page: int, row: dict[str, Any] | None, it: Any) -> dict[str, Any]:
    """The large page's caption (its first half bold) and what its buttons say."""
    if not page:
        return dict(FRONT)
    s = holder(e.plan, page)
    head, where = f"Page {page}", f"in {called(e, s)}" if s is not None else ""
    if row is not None and row["key"].startswith("again:") and kind_of(it) == "missing" and not row["done"]:
        before = int(getattr(it, "before", 0) or 0)
        head, where = f"Something is missing {'before' if before else 'after'} page {page}", ""
    return {"key": row["key"] if row else "", "page": page, "head": head, "where": where, "leftOut": _left_out(e, page),
            "hasRescan": page in e.plan.page_edits.replaced, "button": row["button"] if row else "", "back": row["back"] if row else ""}
