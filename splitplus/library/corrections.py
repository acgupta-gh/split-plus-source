"""What he changed in the engine's chapter plan, kept per book (Split+ 2.1, part 4).

When a book is exported, the starts the engine proposed are compared with the
starts he exported, and the difference is saved in
%LOCALAPPDATA%\\SplitPlus\\corrections\\<fingerprint>.json. That record is
what later engine work is aimed by (real use, not the test key), and what the
"learned from your earlier fix" suggestions are built from.

Nothing here can fail an export: every error is logged and swallowed by the
caller. The files hold page numbers, kinds, titles and the questions he answered, never
page text.

A chapter file he split into parts is recorded too (24 Dec 2026), its sessions flagged
"chapter_file": they bring his part lines back and are no book for the report or the rules.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable

from splitplus import appinfo
from splitplus.export import safewrite
from splitplus.library import held
from splitplus.log import get_logger

log = get_logger(__name__)

FOLDER = "corrections"
KEEP_SESSIONS = 20          # newest exports kept per book
MOVE_REACH = 3              # a start removed at p and added within 3 pages = "moved"


@dataclass(frozen=True)
class Start:
    """One section start, as the engine proposed it or as he exported it."""
    page: int
    kind: str = "chapter"
    title: str = ""
    y: float = 0.0
    certainty: str = "sure"
    source: str = ""
    number: str | None = None          # its printed number; None = recorded before 2.14.3, not known
    said: bool = False                 # he put it at this very place on its page (31 Dec 2026)

    @classmethod
    def of(cls, section: Any) -> "Start":
        kind = getattr(section.kind, "value", section.kind)
        cert = getattr(section.certainty, "value", section.certainty)
        return cls(int(section.start_page), str(kind), str(section.title or ""),
                   round(float(getattr(section, "start_y", 0.0) or 0.0), 5 if getattr(section, "start_said", False) else 3),
                   str(cert), str(getattr(section, "source", "") or ""), str(getattr(section, "number", "") or "").strip(),
                   bool(getattr(section, "start_said", False)))


def starts_of(sections: Iterable[Any], included_only: bool = False) -> list[Start]:
    return [Start.of(s) for s in sections if not included_only or getattr(s, "included", True)]


@dataclass
class Diff:
    added: list[dict] = field(default_factory=list)      # starts he made that the engine did not
    removed: list[dict] = field(default_factory=list)    # engine starts he took away
    moved: list[dict] = field(default_factory=list)      # {"from": p, "to": q, "kind", "title"}
    retitled: list[dict] = field(default_factory=list)   # {"page", "from", "to"}
    rekinded: list[dict] = field(default_factory=list)   # {"page", "from", "to"}
    renumbered: list[dict] = field(default_factory=list)  # {"page", "from", "to"}: numbers he typed or cleared
    left_out: list[int] = field(default_factory=list)    # start pages he unticked for export

    def empty(self) -> bool:
        return not (self.added or self.removed or self.moved or self.retitled or self.rekinded
                    or self.renumbered or self.left_out)

    def count(self) -> int:
        return (len(self.added) + len(self.removed) + len(self.moved) + len(self.retitled)
                + len(self.rekinded) + len(self.renumbered) + len(self.left_out))


def _number(d: Diff, page: int, was: Start, now: Start) -> None:
    if was.number is not None and now.number is not None and was.number != now.number:
        d.renumbered.append({"page": page, "from": was.number, "to": now.number})


def diff_starts(engine: list[Start], final: list[Start], left_out: Iterable[int] = ()) -> Diff:
    """The engine's starts against his. A start that disappears at page p while a start of the
    same kind appears within MOVE_REACH pages counts as moved, nearest first."""
    eng = {s.page: s for s in engine}
    fin = {s.page: s for s in final}
    gone = sorted(set(eng) - set(fin))
    new = sorted(set(fin) - set(eng))
    d = Diff(left_out=sorted(set(left_out)))
    for p in sorted(set(eng) & set(fin)):
        a, b = eng[p], fin[p]
        if a.title.strip() != b.title.strip():
            d.retitled.append({"page": p, "from": a.title, "to": b.title})
        if a.kind != b.kind:
            d.rekinded.append({"page": p, "from": a.kind, "to": b.kind})
        _number(d, p, a, b)
    pairs = sorted(((abs(g - n), g, n) for g in gone for n in new
                    if abs(g - n) <= MOVE_REACH and eng[g].kind == fin[n].kind))
    used_g, used_n = set(), set()
    for _, g, n in pairs:
        if g in used_g or n in used_n:
            continue
        used_g.add(g)
        used_n.add(n)
        d.moved.append({"from": g, "to": n, "kind": fin[n].kind, "title": fin[n].title,
                        "engine_certainty": eng[g].certainty})
        _number(d, n, eng[g], fin[n])
    d.renumbered.sort(key=lambda m: m["page"])
    d.moved.sort(key=lambda m: m["to"])
    d.removed = [asdict(eng[g]) for g in gone if g not in used_g]
    d.added = [asdict(fin[n]) for n in new if n not in used_n]
    return d


def folder(base: Path | None = None) -> Path:
    return Path(base) if base is not None else appinfo.data_dir() / FOLDER


def _path(fp: str, base: Path | None) -> Path:
    safe = "".join(c for c in str(fp) if c.isalnum() or c in "-_")[:80] or "unknown"
    return folder(base) / f"{safe}.json"


def load(fp: str, base: Path | None = None) -> dict:
    """The saved record for a book, or {} when there is none or it is damaged (then it is set
    aside). Raises held.Busy when another program holds it: there is one, unread."""
    return _load(_path(fp, base))[0]


def _load(p: Path, aside: bool = True, tries: int | None = None) -> tuple[dict, list[Path]]:
    """The record with the exports kept beside it while it was held, and those files."""
    data: dict = {}
    try:
        data = json.loads(held.read_text(p, tries))
        if not isinstance(data, dict):
            raise ValueError("not a corrections record")
    except FileNotFoundError:
        pass
    except ValueError as e:
        data, kept = {}, None
        if aside:                    # kept, never written over
            kept = p.with_name(f"{p.name}.corrupt-{time.strftime('%Y%m%d-%H%M%S')}")
            try:
                os.replace(p, kept)
            except OSError:
                kept = None
        log.warning("corrections record damaged; starting it again",
                    extra={"path": str(p), "kept_as": str(kept or ""), "error": repr(e)})
    used: list[Path] = []
    for w in held.waiting(p):
        try:
            more = json.loads(held.read_text(w, tries))
            sessions = [s for s in more["sessions"] if s not in (data.get("sessions") or [])]
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.warning("an export kept beside a corrections record was not read",
                        extra={"path": str(w), "error": repr(e)})
            continue
        _merge(data, more, sessions)
        used.append(w)
    return data, used


def _merge(data: dict, more: dict, sessions: list[dict]) -> dict:
    """Put the later record `more`, of which `sessions` are new, into `data`."""
    engine = {**(data.get("engine_starts") or {}), **(more.get("engine_starts") or {})}
    data.update({k: v for k, v in more.items() if k not in ("engine_starts", "sessions")})
    data["engine_starts"] = engine
    both = list(data.get("sessions") or []) + sessions
    # the newest of each sort: many exports of a file as a chapter file never push out its record as a book
    keep = {id(s) for flag in (True, False) for s in [x for x in both if is_chapter_file(x) is flag][-KEEP_SESSIONS:]}
    data["sessions"] = [s for s in both if id(s) in keep]
    return data


def is_chapter_file(session: Any) -> bool:
    """This export was of a chapter file cut into parts, not of a book."""
    return bool(isinstance(session, dict) and session.get("chapter_file"))


def record(fp: str, book: str, page_count: int, engine: list[Start], final: list[Start],
           left_out: Iterable[int] = (), suggestions_taken: Iterable[int] = (),
           suggestions_dismissed: Iterable[int] = (), base: Path | None = None,
           when: str | None = None, hand_parts: Iterable[dict] = (),
           turns: dict | None = None, turned_by_you: Iterable[int] = (),
           page_edits: dict | None = None, parts: dict | None = None, left_out_pages: Iterable[int] = (),
           undone_fixes: Iterable[dict] = (), answers: dict | None = None, chapter_file: bool = False) -> Diff:
    """Save this export's corrections for the book (newest last, KEEP_SESSIONS kept) and
    return the difference. The engine's starts are stored once per engine version.

    hand_parts: the part lines he drew (page, y, kind, title, short); turns: page ->
    clockwise degrees in force (2.4), Split+'s own turns included: both are put back when
    he opens the book again. turned_by_you: the pages HE turned (16 Dec 2026: the report
    took the page checks' own turns for his work). page_edits: his moved, replaced and
    inserted pages (2.10, PageEdits.to_dict), put back the same way. parts: the parts plan
    (parts_of: rule, the names / cut of each kind, lines he removed, chapters where only
    his lines cut), put back the same way (18 Dec 2026).

    24 Dec 2026, put back the same way: left_out_pages (single pages he left out),
    undone_fixes (page fixes he undid: page, kind, degrees, reason) and answers (answers_of:
    the questions he answered). Each is written only when there is something in it.
    chapter_file: a chapter file cut into parts; the finder had no say in it, so its starts
    are not kept as the engine's."""
    d = diff_starts(engine, final, left_out)
    session = {"when": when or _dt.datetime.now().isoformat(timespec="seconds"),
               "app_version": appinfo.VERSION, "changes": d.count(), **asdict(d),
               "suggestions_taken": sorted(set(suggestions_taken)),
               "suggestions_dismissed": sorted(set(suggestions_dismissed)),
               "final_starts": [asdict(s) for s in final],
               "hand_parts": [dict(h) for h in hand_parts],
               "turns": {str(int(k)): int(v) % 360 for k, v in (turns or {}).items() if int(v) % 360},
               "turned_by_you": sorted({int(p) for p in turned_by_you})}
    if page_edits:
        session["page_edits"] = page_edits
    if parts:
        session["parts"] = parts
    if pages := sorted({int(p) for p in left_out_pages}):
        session["left_out_pages"] = pages
    if undone := [dict(u) for u in undone_fixes]:
        session["undone_fixes"] = undone
    if answers:
        session["answers"] = answers
    if chapter_file:
        session["chapter_file"] = True
    new = {"fingerprint": fp, "book": book, "page_count": int(page_count), "app_version": appinfo.VERSION,
           "engine_starts": {} if chapter_file else {appinfo.VERSION: [asdict(s) for s in engine]},
           "sessions": [session]}
    p = _path(fp, base)
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        data, used = _load(p)
        _merge(data, new, [session])
        safewrite.atomic_write_bytes(p, json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"),
                                     overwrite=True)
        held.done_waiting(used)
    except OSError as e:             # held by another program: this export is kept beside it
        held.put_waiting(p, new)
        log.warning("corrections record held by another program; this export is kept beside it",
                    extra={"path": str(p), "error": repr(e)})
    log.info("corrections recorded", extra={"book": book, "changes": d.count(), "added": len(d.added),
                                            "removed": len(d.removed), "moved": len(d.moved)})
    return d


def all_records(base: Path | None = None) -> list[dict]:
    """Every book's record (for the engine report and the publisher rules); unreadable files are
    skipped, and so is what was exported from chapter files (books_only)."""
    out = []
    root = folder(base)
    if not root.is_dir():
        return out
    names = {p.name for p in root.glob("*.json")} | {
        p.name.split(held.WAITING)[0] for p in root.glob(f"*.json{held.WAITING}*")}
    for name in sorted(names):
        try:
            data, _ = _load(root / name, aside=False, tries=1)
        except OSError:
            log.warning("corrections record skipped", extra={"path": str(root / name)})
            continue
        if data:
            out.append(data)
    return books_only(out)


def books_only(records: Iterable[dict]) -> list[dict]:
    """The records without the exports of chapter files; one that holds nothing else is left out."""
    out = []
    for r in records:
        sessions = r.get("sessions") or []
        books = [s for s in sessions if not is_chapter_file(s)]
        if len(books) == len(sessions):
            out.append(r)
        elif books:
            out.append({**r, "sessions": books})
    return out


def summary(records: list[dict]) -> dict:
    """Totals across books, for tools/corrections_report.py: how often each kind of fix was needed."""
    records = books_only(records)
    t = {"books": len(records), "books_corrected": 0, "added": 0, "removed": 0, "moved": 0,
         "retitled": 0, "rekinded": 0, "renumbered": 0, "left_out": 0, "suggestions_taken": 0, "suggestions_dismissed": 0,
         "turned_by_you": 0, "turns_unknown": 0}
    for r in records:
        last = (r.get("sessions") or [{}])[-1]
        if last.get("changes") or last.get("turned_by_you"):
            t["books_corrected"] += 1
        for k in ("added", "removed", "moved", "retitled", "rekinded", "renumbered", "left_out",
                  "suggestions_taken", "suggestions_dismissed", "turned_by_you"):
            t[k] += len(last.get(k) or [])
        if "turned_by_you" not in last and last.get("turns"):
            t["turns_unknown"] += 1          # recorded before 2.9.2: whose turns is not known
    return t


__all__ = ["Start", "Diff", "starts_of", "diff_starts", "record", "load", "all_records", "summary", "folder", "hand_parts_of",
           "parts_of", "answers_of", "undone_of", "left_out_of", "books_only", "is_chapter_file"]


def hand_parts_of(sections: Iterable[Any]) -> list[dict]:
    """The part lines he drew in the parts editor, for the record (2.4)."""
    out = []
    for s in sections:
        for sub in getattr(s, "subsections", None) or []:
            if getattr(sub, "by_hand", False):
                kind = getattr(sub.kind, "value", str(sub.kind))
                out.append({"page": int(sub.start_page), "y": round(float(sub.start_y), 5), "kind": kind,
                            "title": str(sub.title or ""), "short": str(sub.short or ""),
                            "group": str(getattr(sub, "group", "") or ""),
                            "printed": str(getattr(sub, "printed", "") or "")})
    return out


def parts_of(sections: list[Any]) -> dict:
    """The parts plan for the record (18 Dec 2026): rule 2 = the finder's guesses keep
    cutting beside his lines (learned.PARTS_RULE)."""
    from ..subsections import partnames
    from ..subsections.finder import FINDER
    from ..backmatter import said_end
    chapters = [s for s in sections if getattr(getattr(s, "kind", None), "value", "") == "chapter"]
    end = said_end(sections)
    return {"rule": 2, "finder": FINDER, **({"chapters_end": end} if end else {}),
            "rules": partnames.rules_of(sections),
            "one_file": sorted({str(k) for s in chapters for k in s.one_file or ()}),
            "dropped": [[int(p), round(float(y), 4)] for s in chapters for p, y in (s.dropped_parts or [])],
            "hand_only": sorted({int(s.start_page) for s in chapters if s.hand_only}),
            **({"none_of": none} if (none := [[int(s.start_page), str(k)] for s in chapters for k in s.none_of or ()]) else {}),
            "parts_left_out": [at for s in chapters for at in partnames.left_out_places(s)],
            # "Keep whole, no parts", only where he said so himself: True and False
            "whole": sorted({int(s.start_page) for s in chapters if s.keep_whole is True}),
            "not_whole": sorted({int(s.start_page) for s in chapters if s.keep_whole is False})}


# ---------------------------------------- pages and questions (24 Dec 2026)

def _fix_key(f: Any) -> tuple[int, str]:
    return int(f.page), str(getattr(f.kind, "value", f.kind))


def left_out_of(fixes: Iterable[Any], checks: Iterable[Any], mine: str) -> list[int]:
    """The single pages HE left out: said to be his (mine = the reason such a fix carries), or
    left out though the page checks (their fixes) did not propose it."""
    own = {_fix_key(f) for f in checks}
    return sorted({int(f.page) for f in fixes if f.applied and _fix_key(f)[1] == "drop_blank"
                   and (f.reason == mine or _fix_key(f) not in own)})


def undone_of(fixes: Iterable[Any], checks: Iterable[Any] | None, his: Iterable[str],
              skip: Iterable[int] = ()) -> list[dict]:
    """The page checks' fixes he undid. his: the reasons his own fixes carry (one he took back is
    nothing to keep undone, unless the checks propose the same); checks None = they had not
    finished, so it is not known; skip: pages he replaced with a rescan."""
    own = None if checks is None else {_fix_key(f) for f in checks}
    fixes, his, skip = list(fixes), set(his), set(skip)
    live = {_fix_key(f) for f in fixes if f.applied}
    return [{"page": int(f.page), "kind": _fix_key(f)[1], "degrees": int(f.rotate_degrees), "reason": str(f.reason or "")}
            for f in fixes if not f.applied and _fix_key(f) not in live and f.page not in skip
            and (f.reason not in his or own is None or _fix_key(f) in own)]


def answers_of(sections: Iterable[Any], pages: Iterable[Any] = (), pages_open: Iterable[Any] = (),
               suggestions: Iterable[Any] = (), suggestions_open: Iterable[Any] = (),
               before: dict | None = None) -> dict:
    """The questions he has answered, for the record: starts and parts he said look right (their
    `answered`), page questions asked (pages) and not open any more, possible starts he said yes
    or no to and that are not offered again. before: the answers put back when the book was
    opened, kept beside them. {} when there are none. Each is written with the words of its
    doubt: only the same question is not asked again (learned.settle)."""
    from ..subsections import partnames
    out: dict[str, list] = {k: list((before or {}).get(k) or []) for k in ("starts", "parts", "pages", "suggestions")}

    def add(k: str, v: dict) -> None:
        if v not in out[k]:
            out[k].append(v)
    for s in sections:
        if getattr(s, "answered", ""):
            add("starts", {"page": int(s.start_page), "y": round(float(s.start_y), 5), "title": str(s.title or ""),
                           "why": s.answered})
        for x in getattr(s, "subsections", None) or []:
            if getattr(x, "answered", "") and not x.by_hand:
                add("parts", {"page": int(x.start_page), "y": round(float(x.start_y), 5),
                              "key": str(partnames.key_of(x)), "why": x.answered})
    for d in pages:
        add("pages", {"page": int(d.page), "why": str(d.why)})
    offered = {suggestion_key(g) for g in suggestions_open}
    for g in suggestions:
        add("suggestions", dict(zip(("page", "kind", "title", "why"), suggestion_key(g))))
    # one that is open (again) is not answered, whatever he said to it before
    out["suggestions"] = [v for v in out["suggestions"] if suggestion_key(v) not in offered]
    still = {(d.page, d.why) for d in pages_open}
    out["pages"] = [v for v in out["pages"] if (v.get("page"), v.get("why")) not in still]
    return {k: v for k, v in out.items() if v}


def suggestion_key(g: Any) -> tuple:
    """Which question a possible start is: its page, kind, name and reason."""
    get = g.get if isinstance(g, dict) else lambda k: getattr(g, k, None)
    return get("page"), str(get("kind") or ""), str(get("title") or ""), str(get("why") or "")
