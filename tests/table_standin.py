"""A small stand-in for app.workTable: the names of CONTRACT2 with just enough sense behind them for
the screen's own tests (test_work_table_view.py). The real one is splitplus/ui/worktable.py."""
from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot

from splitplus.ui.listmodel import DictListModel

ROLES = ["key", "kind", "level", "number", "name", "starts", "ends", "pages", "parts", "st", "state", "tail",
         "canOpen", "isOpen", "out", "marked", "isDraft", "saves"]
KINDS = ["Theory", "MCQs", "Assertion-Reason", "Case-Based", "Very Short Answer", "Short Answer", "Long Answer",
         "Exercises", "Answers"]
NAMES = ["Accounting for Partnership Firms", "Goodwill: Nature and Valuation", "Change in Profit Sharing Ratio",
         "Admission of a Partner", "Retirement of a Partner", "Death of a Partner", "Dissolution of a Firm",
         "Issue of Shares", "Forfeiture of Shares", "Issue of Debentures"]
NOTHING = {"key": "", "box": "", "text": "", "why": ""}


class Row:
    def __init__(self, kind, name, start, number="", level=0, **kw):
        self.kind, self.name, self.start, self.number, self.level = kind, name, start, number, level
        self.st, self.why, self.no, self.parts, self.out, self.y = "new", "", "", [], False, 0.0
        self.key = f"{kind[0]}|{start}|{name}"
        self.__dict__.update(kw)


def book(chapters=30, long=20):
    rows = [Row("front", "Front pages", 1, st="out", out=True)]
    for i in range(chapters):
        s = Row("chapter", NAMES[i % 10], 13 + i * long, str(i + 1))
        s.parts = [Row("part", KINDS[k], s.start + k * 3, level=1, y=0.4 if k else 0.0) for k in range(4)]
        rows.append(s)
    if chapters < 6:
        return rows
    rows[4].parts[1].__dict__.update(st="check", why="Heading read as “MULTIPLE CHOCE QUESTIONS”.", no="No, not a part")
    rows[6].__dict__.update(st="check", why="No heading was found on this page.", no="No, join it to the one before")
    return rows


def _note(name):
    def said(self):
        self.did.append((name,))
    said.__name__ = name
    return Slot()(said)


class Table(QObject):
    told, shownChanged, refusedChanged = Signal(), Signal(), Signal()
    editBox, typeInto, scrollTo = Signal(str), Signal(str, str), Signal(int)
    leaving, newOne = Signal(str, int, float), Signal(str)

    def __init__(self, chapters=30, last=900):
        super().__init__()
        self.did = []
        self._model = DictListModel(ROLES, self)
        self._refused = dict(NOTHING)
        self.fill(book(chapters), last)

    def fill(self, rows, last=900, papers=False, main=None):
        self.rows_, self.open_, self.last_, self.papers, self.main = rows, set(), last, papers, main
        real = [r for r in rows if r.kind != "head"]
        self.marked, self.draft, self.words, self._refused = real[1].key if len(real) > 1 else "", 0, {}, dict(NOTHING)
        self.did.clear()
        self.refresh()
        self.refusedChanged.emit()

    nextQuestion, newChapter, newPart = _note("nextQuestion"), _note("newChapter"), _note("newPart")
    joinNext, leaveOut, undo, redo = _note("joinNext"), _note("leaveOut"), _note("undo"), _note("redo")
    saveAfter = _note("saveAfter")

    # ---- what is shown
    def flat(self):
        got = []
        for s in self.rows_:
            got.append(s)
            got += [p for p in s.parts if s.key in self.open_ or p.st == "check" or p.key == self.marked]
        return got

    def row(self, key=None):
        key = key or self.marked
        return next((r for r in self.flat() if r.key == key), None)

    def end_of(self, r):
        same = [x for x in self.flat() if x.level == r.level and x.kind != "head"]
        after = same[same.index(r) + 1:]
        return after[0].start - 1 if after and r.level == 0 else r.start + 2 if r.level else self.last_

    def refresh(self):
        flat = self.flat()
        rows = []
        for r in flat:
            doubts = 0 if r.key in self.open_ else sum(p.st == "check" and p not in flat for p in r.parts)
            end = self.end_of(r) if r.kind != "head" else 0
            words = {"check": "Check this", "unread": "Could not read", "out": "Not saved"}
            rows.append({"key": r.key, "kind": r.kind, "level": r.level, "number": r.number, "name": r.name,
                         "starts": str(r.start or ""), "ends": str(end or ""), "pages": str(end - r.start + 1) if end else "",
                         "parts": str(len(r.parts) or ""), "st": r.st if r.kind != "head" else "",
                         "state": words.get(r.st, "") if r.kind != "head" else getattr(r, "said", ""), "saves": getattr(r, "saves", ""), "tail": f"{doubts} parts" if doubts else "",
                         "canOpen": bool(r.parts), "isOpen": r.key in self.open_, "out": r.out, "marked": r.key == self.marked,
                         "isDraft": r.key == self.marked and bool(self.draft)})
        self._model.update_rows(rows, "key") if len(rows) != len(self._model.rows) else self._model.set_rows(rows)
        self.told.emit()

    def _mark(self):
        r = self.row()
        base = {k: "" for k in ("key", "kind", "number", "name", "start", "end", "startWhy", "endWhy", "numberWhy", "sign", "strip", "no")}
        base |= {k: False for k in ("canNumber", "canName", "canStart", "canEnd", "draft")} | {"names": []}
        base["main"] = {"text": "Looks right, next", "keys": "Enter", "id": "yes"}
        if r is None:
            return base | {"main": {"text": "Back to checking", "keys": "Enter", "id": "back"}}
        chapter, part = r.kind == "chapter", r.kind == "part"
        first = part and r.y == 0.0
        base |= {"key": r.key, "kind": r.kind, "number": r.number, "name": r.name, "start": str(self.draft or r.start),
                 "end": str(self.end_of(r)), "canNumber": chapter, "canName": chapter or part, "canStart": chapter or (part and not first),
                 "canEnd": chapter or part, "startWhy": "The first part begins where the chapter does." if first else "",
                 "draft": bool(self.draft), "sign": r.st if r.st in ("check", "unread") else "", "no": "" if self.draft else r.no,
                 "strip": f"Moved from page {r.start}. Enter keeps it, Esc puts it back." if self.draft else r.why,
                 "names": [{"n": i + 1, "text": k, "on": r.name == k} for i, k in enumerate(KINDS)] if part else []}
        if self.draft or r.st == "check":
            base["main"]["text"] = "Yes, a part" if part else "Yes, it starts here"
        if self.main:
            base["main"] = dict(self.main)
        return base

    def _page(self):
        r = self.row()
        p = (self.draft or r.start) if r else 0
        y = r.y if r and not self.draft else 0.0
        around = [("Before", p - 1), ("Next", p + 1), ("Then", p + 2)]
        return {"page": p, "y": y, "turn": -1, "line": bool(r) and r.kind in ("chapter", "part"), "lineMoves": bool(r) and r.kind == "part" and y > 0,
                "lineText": "" if not r else f"“{r.name}” begins" if r.level else f"Chapter {r.number} begins",
                "caption": f"Page {p}" if p else "", "note": "begins part-way down" if y else "begins at the top",
                "hint": "Not there? Press the right place, or drag the line.", "leftOut": bool(r) and r.out, "marks": [],
                "near": [{"page": n if p and 0 < n <= self.last_ else 0, "label": t, "canPress": bool(r) and r.kind != "front",
                          "canShow": bool(r) and r.kind == "front"} for t, n in around]}

    def _head(self):
        n = sum(r.kind == "chapter" for r in self.rows_)
        return {"title": f"{'Papers' if self.papers else 'Chapters'} {n}", "said": f"5 of {n} starts looked at", "canOpenAll": any(r.parts for r in self.rows_),
                "allOpen": len(self.open_) == sum(bool(r.parts) for r in self.rows_), "papers": self.papers, "empty": "" if self.rows_ else "No chapters yet."}

    rows = Property(QObject, lambda s: s._model, constant=True)
    count = Property(int, lambda s: len(s._model.rows), notify=told)
    at = Property(int, lambda s: next((i for i, r in enumerate(s.flat()) if r.key == s.marked), -1), notify=told)
    mark = Property("QVariantMap", _mark, notify=told)
    page = Property("QVariantMap", _page, notify=told)
    head = Property("QVariantMap", _head, notify=told)
    refused = Property("QVariantMap", lambda s: s._refused, notify=refusedChanged)

    # ---- what the screen may call
    @Slot(str)
    def setMark(self, key):
        self.did.append(("setMark", key))
        if self.row(key) is None or key == self.marked:
            return
        self.marked, self.draft = key, 0
        self.refresh()
        self.scrollTo.emit(self.at)

    def go(self, i):
        flat = [r for r in self.flat() if r.kind != "head"]
        now = next((n for n, r in enumerate(flat) if r.key == self.marked), 0)
        i = i if i is not None else now
        self.setMark(flat[max(0, min(len(flat) - 1, i))].key)

    def _now(self):
        return next((n for n, r in enumerate([r for r in self.flat() if r.kind != "head"]) if r.key == self.marked), 0)

    @Slot(int)
    def step(self, by): self.go(self._now() + by)

    @Slot()
    def first(self): self.go(0)

    @Slot()
    def last(self): self.go(9999)

    @Slot(int)
    def walk(self, by): self.did.append(("walk", by))

    @Slot(str)
    def toggleOpen(self, key):
        key = key or self.marked
        self.did.append(("toggleOpen", key))
        self.open_ ^= {key}
        self.refresh()

    @Slot()
    def toggleAllOpen(self):
        every = {r.key for r in self.rows_ if r.parts}
        self.open_ = set() if self.open_ == every else every
        self.refresh()

    @Slot(str, str, str, result=str)
    def keep(self, key, box, text):
        self.did.append(("keep", key, box, text))
        r, why = self.row(key), ""
        text = text.strip()
        if box in ("start", "end"):
            why = "Type a page number." if not text.isdigit() else f"The book has {self.last_} pages." if int(text) > self.last_ else ""
        elif box == "name" and not text:
            why = "A chapter needs a name."
        if why:
            self._refused = {"key": key, "box": box, "text": text, "why": why}
            self.refusedChanged.emit()
            return why
        if box == "start":
            r.start = int(text)
        elif box == "end":
            flat = [x for x in self.rows_ if x.kind == "chapter"]
            if r in flat[:-1]:
                n = flat[flat.index(r) + 1]
                n.start, n.key = int(text) + 1, f"c|{int(text) + 1}|{n.name}"
        else:
            setattr(r, box, text)
        self.words = {}
        if self._refused["why"]:
            self._refused = dict(NOTHING)
            self.refusedChanged.emit()
        self.refresh()
        return ""

    @Slot(str, str)
    def drop(self, key, box):
        self.did.append(("drop", key, box))
        self._refused = dict(NOTHING)
        self.refusedChanged.emit()

    @Slot(str, str, int, result="QVariantMap")
    def nextBox(self, key, box, by):
        order = ["number", "name", "start", "end"]
        cans = lambda: [b for b in order if self._mark()["can" + b.capitalize()]]  # noqa: E731
        i = order.index(box) + by
        while 0 <= i < 4:
            if order[i] in cans():
                return {"key": self.marked, "box": order[i]}
            i += by
        self.step(by)
        got = cans()
        return {"key": self.marked, "box": (got[0] if by > 0 else got[-1]) if got else ""}

    @Slot(int, str, result=str)
    def boxInRow(self, by, box):
        self.step(by)
        return box if self._mark()["can" + box.capitalize()] else ""

    @Slot(str)
    def digit(self, d):
        self.did.append(("digit", d))
        self.typeInto.emit("start", d)

    @Slot(str)
    def edit(self, box): self.editBox.emit(box)

    @Slot()
    def yes(self): self.did.append(("yes", self.marked))

    @Slot()
    def no(self): self.did.append(("no", self.marked))

    @Slot(result=bool)
    def escape(self):
        self.did.append(("escape",))
        had, self.draft = bool(self.draft), 0
        self.refresh()
        return had

    @Slot(int)
    def draftStep(self, by):
        self.did.append(("draftStep", by))
        self.draft = (self.draft or self.row().start) + by
        self.refresh()

    @Slot(int)
    def draftPage(self, page): self.did.append(("draftPage", page))

    @Slot(int)
    def showPage(self, page): self.did.append(("showPage", page))

    @Slot(float)
    def draftPlace(self, y): self.did.append(("draftPlace", round(y, 2)))

    @Slot(int)
    def lineStep(self, by): self.did.append(("lineStep", by))

    @Slot(int)
    def nameKey(self, n): self.did.append(("nameKey", n))

    @Slot(int)
    def turn(self, d): self.did.append(("turn", d))

    @Slot(str, result=str)
    def nameHint(self, t): return "Assertion-Reason" if t.lower().startswith("asser") else ""

    @Slot(str, result="QVariantList")
    def nameChoices(self, t): return [k for k in KINDS if t.lower()[:2] in k.lower()]
