"""View-model for "By chapter": one chapter gathered from several split books.

He picks split books (from History, or a split folder he points at), Split+
suggests which of their chapters are the same chapter (by title), he
confirms or corrects that once per subject (remembered in chapter_maps.json),
then either copies each confirmed chapter into chapter folders or joins it
into one PDF per chapter.

All matching, copying and joining is splitplus.library.chapters'; this only
runs it off the screen's thread, keeps his unsaved choices and turns them
into rows. Nothing here deletes or replaces a file of his: copies skip an
identical file and give a different one " (2)"; a joined PDF that already
exists is kept and the new one gets " (2)".
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from splitplus.export import MANIFEST_NAME, naming
from splitplus.library import gather
from splitplus.library.chapters import (MADE_FILE, BookReadError, ChapterGroup, ChapterMaps, GroupMember,
                                        MadeFiles, SplitBook, book_subject, chapter_folder_name,
                                        collect_chapter_folders, merge_chapter, read_split_book,
                                        suggest_groups)
from splitplus.log import get_logger
from splitplus.ui.libraryvm import book_group, book_short
from splitplus.ui.listmodel import DictListModel
from splitplus.ui.workers import Lane

if TYPE_CHECKING:
    from splitplus.ui.models import Backend

log = get_logger(__name__)

JOINED_SUFFIX = " - All books"
WHOLE = "Whole chapters"


@dataclass
class _Cand:
    """A split book he can tick."""
    folder: str
    title: str
    group: str
    date: str
    book: SplitBook | None = None
    note: str = ""               # why it cannot be used, or that some chapters are missing
    on: bool = False


@dataclass
class _Row:
    """One suggested chapter group with his unsaved choices."""
    group: ChapterGroup
    name: str                    # as shown (he may have edited it)
    on: list[bool] = field(default_factory=list)   # member ticks
    ticked: bool = False         # "save this one"
    changed: bool = False        # he moved, unticked or renamed something here


def _short_label(ch) -> str:
    """'ABC 2025-26 · Vol 3 · Ch 2 · Goodwill' (the full file-style label is the tooltip)."""
    bits = [book_short(ch.book)]
    if ch.number is not None:
        bits.append(f"Ch {ch.number_text or ch.number}")
    bits.append(ch.title)
    return " · ".join(bits)


def _to_url_path(url) -> str:
    if isinstance(url, QUrl):
        return url.toLocalFile()
    s = str(url or "")
    return QUrl(s).toLocalFile() or s


class ChapterFolders(QObject):
    changed = Signal()
    gatherChanged = Signal()     # what to gather, or the choices for it
    askRoot = Signal()           # the chapter folder root is not chosen yet
    finished = Signal(str, str)  # plain result, folder to offer to open ("" = none)

    def __init__(self, backend: "Backend", maps_path: str | Path | None = None, demo: bool = False):
        super().__init__(backend)
        self._b = backend
        self._demo = demo
        self._maps_path = maps_path
        self._maps: ChapterMaps | None = None
        self._lane = Lane("chapters")
        self._books_model = DictListModel(["index", "title", "group", "detail", "note", "warn", "checked",
                                           "enabled"], self)
        self._groups_model = DictListModel(["index", "name", "place", "kind", "stateText", "members",
                                            "checked", "canJoin", "bookCount", "kindText", "kindCount"], self)
        self._cands: list[_Cand] = []
        self._extra: list[str] = []          # split folders he pointed at this session
        self._rows: list[_Row] = []
        self._subject = ""
        self._subject_typed = False          # he typed it: ticking books no longer changes it
        self._matched_for: tuple = ()        # (subject, folders) the groups were made for
        self._cmap = None                    # the subject's ChapterMap the groups were made from
        self._cmap_next = None
        self._job = ""                       # "" / "reading" / "matching" / "copying" / "joining"
        self._progress = 0.0
        self._text = ""
        self._status = ""                    # one line under the list (last result, or a hint)
        self._cancel = threading.Event()
        self._gen = 0
        self._pending = ""                   # "copy" / "joinall" / "join:<i>" waiting for a root
        self._kind = ""                      # "" = whole chapters; "MCQs" = that kind of part only
        self._kinds: list[str] = []          # the kinds the ticked books have files of

    # ------------------------------------------------------------ properties
    books = Property(QObject, lambda s: s._books_model, constant=True)
    groups = Property(QObject, lambda s: s._groups_model, constant=True)
    bookCount = Property(int, lambda s: len(s._cands), notify=changed)
    chosenCount = Property(int, lambda s: sum(1 for c in s._cands if c.on), notify=changed)
    groupCount = Property(int, lambda s: len(s._rows), notify=changed)
    tickedCount = Property(int, lambda s: sum(1 for r in s._rows if r.ticked), notify=changed)
    savedCount = Property(int, lambda s: sum(1 for i in range(len(s._rows)) if s._can_join(i)), notify=changed)
    subject = Property(str, lambda s: s._subject, notify=changed)
    job = Property(str, lambda s: s._job, notify=changed)
    busyNow = Property(bool, lambda s: bool(s._job), notify=changed)
    progress = Property(float, lambda s: s._progress, notify=changed)
    text = Property(str, lambda s: s._text, notify=changed)
    status = Property(str, lambda s: s._status, notify=changed)
    root = Property(str, lambda s: os.path.normpath(s._b.settings.chapter_root)
                    if s._b.settings.chapter_root else "", notify=changed)
    stale = Property(bool, lambda s: bool(s._rows) and s._matched_for != s._match_key(), notify=changed)
    gatherChoices = Property("QStringList", lambda s: [WHOLE] + s._kinds, notify=gatherChanged)
    gatherIndex = Property(int, lambda s: s._kinds.index(s._kind) + 1 if s._kind in s._kinds else 0,
                           notify=gatherChanged)
    gatherKind = Property(str, lambda s: s._kind, notify=gatherChanged)
    subjectNote = Property(str, lambda s: s._subject_note(), notify=changed)

    @property
    def busy(self) -> bool:
        return bool(self._job)

    @property
    def writing(self) -> str:
        """The files being made now, in words ("" = none): closing the window asks first."""
        return {"copying": "Chapters are being copied into their folders (By chapter).",
                "joining": "Chapters are being joined (By chapter)."}.get(self._job, "")

    def maps(self) -> ChapterMaps:
        if self._maps is None or self._maps.unreadable:      # a busy file: try it again
            self._maps = ChapterMaps.open(self._maps_path)
        return self._maps

    # ------------------------------------------------------------ the books
    @Slot()
    def refresh(self) -> None:
        """Re-read the split books: every History folder still on disk, plus
        the folders he pointed at. Manifests are read on the worker thread."""
        if self._job:
            return
        lib = self._b.library()
        recs = sorted(list(lib.records) if lib is not None else [], key=lambda r: r.date, reverse=True)
        ticked = {os.path.normcase(c.folder) for c in self._cands if c.on}
        seen: set[str] = set()
        cands: list[_Cand] = []
        for folder in self._extra:
            key = os.path.normcase(os.path.normpath(folder))
            if key not in seen:
                seen.add(key)
                cands.append(_Cand(os.path.normpath(folder), Path(folder).name, "", "added by you"))
        for r in recs:
            if not r.output_folder:
                continue
            folder = os.path.normpath(r.output_folder)
            key = os.path.normcase(folder)
            if key in seen or not os.path.isfile(os.path.join(folder, MANIFEST_NAME)):
                continue
            seen.add(key)
            name = Path(r.source_path).name
            cands.append(_Cand(folder, book_short(name), book_group(name), r.date_words))
        for c in cands:
            c.on = os.path.normcase(c.folder) in ticked
        self._gen += 1
        gen = self._gen
        self._cands = cands
        self._set_job("reading", "Reading the split books…")
        self._refresh_books()

        def job():
            out: list[tuple[SplitBook | None, str]] = []
            for c in cands:
                try:
                    b = read_split_book(c.folder)
                    note = ""
                    if not b.chapters:
                        note = "No chapters in this split"
                    elif b.status in ("cancelled", "failed"):
                        note = "This split was stopped part-way: some chapters are missing"
                    out.append((b, note))
                except BookReadError as e:
                    out.append((None, str(e)))
                except Exception as e:  # noqa: BLE001  one bad folder must not stop the list
                    log.exception("split book unreadable", extra={"folder": c.folder})
                    out.append((None, f"Could not be read ({e})"))
            self._b._post(lambda: self._books_read(gen, out))

        self._lane.submit(job)

    def _books_read(self, gen: int, out: list) -> None:
        if gen != self._gen:
            return
        for c, (book, note) in zip(self._cands, out):
            c.book, c.note = book, note
            if book is None or not book.chapters:
                c.on = False
            elif not c.group:
                c.title, c.group = book_short(book.source_name or book.name), book_group(book.source_name or book.name)
        self._set_job("", "")
        self._auto_subject()
        self._refresh_books()
        self.changed.emit()

    def _refresh_books(self) -> None:
        rows = []
        for i, c in enumerate(self._cands):
            n = len(c.book.chapters) if c.book is not None else 0
            bits = [c.date] if c.date else []
            if c.book is not None:
                bits.append(f"{n} chapter" + ("" if n == 1 else "s"))
            rows.append({"index": i, "title": c.title, "group": c.group if c.group != "Other books" else "",
                         "detail": " · ".join(bits), "note": c.note,
                         "warn": bool(c.note) and (c.book is None or not c.book.chapters),
                         "checked": c.on, "enabled": c.book is not None and n > 0})
        self._books_model.set_rows(rows)
        self._refresh_kinds()

    # ------------------------------------------------------------ what to gather
    def _refresh_kinds(self) -> None:
        """The kinds the ticked books have. The one he picked stays listed when no ticked book has
        it: going back to whole chapters by itself would copy what he did not ask for."""
        kinds = gather.kinds_in(self._chosen())
        if self._kind:
            same = next((k for k in kinds if gather.same_kind(k, self._kind)), None)
            if same is None:
                kinds.append(self._kind)
            else:
                self._kind = same
        if kinds != self._kinds:
            self._kinds = kinds
            self.gatherChanged.emit()

    @Slot(int)
    def setGather(self, i: int) -> None:
        """Pick what the copies and joined PDFs hold: 0 = whole chapters, else a kind of part."""
        if self._job or not (0 <= i <= len(self._kinds)):
            self.gatherChanged.emit()        # the box goes back to what is in force
            return
        kind = self._kinds[i - 1] if i else ""
        if kind == self._kind:
            return
        self._kind = kind
        self._refresh_kinds()
        self._refresh_groups()
        self.gatherChanged.emit()
        self.changed.emit()

    @Slot(int)
    def toggleBook(self, i: int) -> None:
        if self._job or not (0 <= i < len(self._cands)):
            return
        c = self._cands[i]
        if c.book is None or not c.book.chapters:
            return
        c.on = not c.on
        self._auto_subject()
        self._refresh_books()
        self.changed.emit()

    @Slot("QVariant")
    def addFolder(self, url) -> None:
        """A split book folder that is not in History (split on another PC, say)."""
        folder = _to_url_path(url)
        if not folder or not os.path.isdir(folder):
            self._b.message.emit("That folder could not be opened.")
            return
        if not os.path.isfile(os.path.join(folder, MANIFEST_NAME)):
            self._b.message.emit("That folder has no split record (split_manifest.json), so it was not "
                                 "split by Split+. Pick the folder that holds one book's chapter files.")
            return
        folder = os.path.normpath(folder)
        if os.path.normcase(folder) not in {os.path.normcase(f) for f in self._extra}:
            self._extra.insert(0, folder)
        self.refresh()
        # tick it once read
        for c in self._cands:
            if os.path.normcase(c.folder) == os.path.normcase(folder):
                c.on = True

    def _chosen(self) -> list[SplitBook]:
        return [c.book for c in self._cands if c.on and c.book is not None and c.book.chapters]

    # ------------------------------------------------------------ subject
    def _auto_subject(self) -> None:
        if self._subject_typed:
            return
        subs = [book_subject(b) for b in self._chosen()]
        subs = [s for s in subs if s]
        self._subject = subs[0] if subs else ""

    def _subject_note(self) -> str:
        subs = sorted({book_subject(b) for b in self._chosen()} - {""})
        if len(subs) > 1:
            return ("These books are from " + ", ".join(subs[:-1]) + " and " + subs[-1]
                    + ". Chapters are matched within one subject, so tick books of one class.")
        if self._chosen() and not self._subject:
            return "Type a subject (for example \"Physics 11\"): chapters are remembered per subject."
        return ""

    @Slot(str)
    def setSubject(self, text: str) -> None:
        text = " ".join(str(text or "").split())
        if text == self._subject:
            return
        self._subject = text
        self._subject_typed = bool(text)
        if not text:
            self._auto_subject()
        self.changed.emit()

    def _match_key(self) -> tuple:
        return (self._subject.casefold(), tuple(sorted(os.path.normcase(c.folder) for c in self._cands if c.on)))

    # ------------------------------------------------------------ matching
    @Slot()
    def match(self) -> None:
        if self._job:
            return
        books = self._chosen()
        if not books:
            self._b.message.emit("Tick at least one split book first.")
            return
        if not self._subject:
            self._b.message.emit("Type a subject first: chapters are remembered per subject.")
            return
        try:
            cmap = self.maps().get(self._subject)
        except ValueError as e:
            self._b.message.emit(str(e))
            return
        self._gen += 1
        gen = self._gen
        key = self._match_key()
        self._set_job("matching", "Matching chapters by title…")
        self._cmap_next = cmap

        def job():
            try:
                groups = suggest_groups(books, cmap)
            except Exception as e:  # noqa: BLE001
                log.exception("chapter matching failed", extra={"subject": self._subject})
                self._b._post(lambda: self._job_failed(gen, f"Chapters could not be matched: {e}"))
                return
            self._b._post(lambda: self._matched(gen, key, groups))

        self._lane.submit(job)

    def _matched(self, gen: int, key: tuple, groups: list[ChapterGroup]) -> None:
        if gen != self._gen:
            return
        self._rows = []
        for g in groups:
            # a sure suggestion arrives ticked; a doubtful one (or a chapter only one
            # book has) waits for him; what he saved before needs nothing
            self._rows.append(_Row(g, g.name, [True] * len(g.members),
                                   ticked=g.needs_review and g.sure and len(g.members) > 1))
        self._matched_for = key
        self._cmap = self._cmap_next
        self._set_job("", "")
        open_ = [r for r in self._rows if r.group.needs_review]
        n_one = sum(1 for r in open_ if len(r.group.members) == 1)
        n_sure = sum(1 for r in open_ if r.group.sure and len(r.group.members) > 1)
        n_check = len(open_) - n_one - n_sure
        n_saved = sum(1 for r in self._rows if not r.group.needs_review)
        bits = []
        if n_saved:
            bits.append(f"{n_saved} saved before")
        if n_sure:
            bits.append(f"{n_sure} sure (ticked)")
        if n_check:
            bits.append(f"{n_check} to check")
        if n_one:
            bits.append(f"{n_one} in one book only")
        self._status = (f"{len(self._rows)} chapters: " + ", ".join(bits) + ".") if self._rows else \
            "No chapters found in these books."
        self._refresh_groups()
        self.changed.emit()

    def _members_of(self, r: _Row) -> list[GroupMember]:
        return [m for m, on in zip(r.group.members, r.on) if on]

    def _can_join(self, i: int) -> bool:
        """Saved with at least one book chapter, and nothing unsaved in it."""
        if not (0 <= i < len(self._rows)):
            return False
        r = self._rows[i]
        g = r.group
        return (self._cmap is not None and not r.changed and g.canonical_id is not None and not g.needs_review
                and any(r.on) and g.canonical_id in {c.id for c in self._cmap.chapters})

    def _refresh_groups(self) -> None:
        rows = []
        cmap = self._cmap
        ids = {c.id for c in cmap.chapters} if cmap else set()
        for i, r in enumerate(self._rows):
            g = r.group
            members = []
            n_have = 0
            for m, on in zip(g.members, r.on):
                have = not self._kind or gather.has(m.chapter, self._kind)
                n_have += on and have
                members.append({"label": _short_label(m.chapter), "full": m.chapter.label, "reason": m.reason,
                                "confirmed": m.confirmed, "on": on,
                                "gap": "" if have else f"no {self._kind} file"})
            n_on = sum(r.on)
            kind_text = f"{self._kind} in {n_have} of {n_on} book" + ("" if n_on == 1 else "s") \
                if self._kind else ""
            if r.changed:
                state, state_text = "check", "Changed, not saved"
            elif not g.needs_review:
                state, state_text = "saved", "Saved"
            elif len(g.members) == 1:
                state, state_text = "check", "Only one book"
            elif g.sure:
                state, state_text = "sure", "Sure match"
            else:
                state, state_text = "check", f"Check ({round(g.confidence * 100)}% alike)"
            place = cmap.position(g.canonical_id) if cmap and g.canonical_id in ids else 0
            rows.append({"index": i, "name": r.name, "place": place, "kind": state, "stateText": state_text,
                         "members": members, "checked": r.ticked, "canJoin": self._can_join(i),
                         "bookCount": sum(r.on), "kindText": kind_text, "kindCount": int(n_have)})
        self._groups_model.set_rows(rows)

    @Slot(int)
    def toggleGroup(self, i: int) -> None:
        if self._job or not (0 <= i < len(self._rows)):
            return
        r = self._rows[i]
        r.ticked = not r.ticked
        self._refresh_groups()
        self.changed.emit()

    @Slot(bool)
    def tickAll(self, on: bool) -> None:
        if self._job:
            return
        for r in self._rows:
            r.ticked = bool(on) and (r.group.needs_review or r.changed)
        self._refresh_groups()
        self.changed.emit()

    @Slot(int, int)
    def toggleMember(self, i: int, j: int) -> None:
        if self._job or not (0 <= i < len(self._rows)) or not (0 <= j < len(self._rows[i].on)):
            return
        r = self._rows[i]
        r.on[j] = not r.on[j]
        r.changed = r.ticked = True
        self._refresh_groups()
        self.changed.emit()

    @Slot(int, str)
    def renameGroup(self, i: int, name: str) -> None:
        name = " ".join(str(name or "").split())
        if self._job or not (0 <= i < len(self._rows)) or not name or name == self._rows[i].name:
            return
        r = self._rows[i]
        r.name = name
        r.changed = r.ticked = True
        self._refresh_groups()
        self.changed.emit()

    @Slot(int, int, int)
    def moveMember(self, i: int, j: int, target: int) -> None:
        """Move one book chapter to another chapter group (target -1: a group of its own)."""
        if self._job or not (0 <= i < len(self._rows)) or not (0 <= j < len(self._rows[i].group.members)):
            return
        if target == i or target >= len(self._rows) or target < -1:
            return
        src = self._rows[i]
        m = src.group.members[j]
        if target >= 0:
            dst = self._rows[target]
            clash = [x for x, on in zip(dst.group.members, dst.on)
                     if on and x.chapter.fingerprint == m.chapter.fingerprint]
            if clash:
                self._b.message.emit(f"'{dst.name}' already has a chapter from {m.chapter.book} "
                                     f"('{clash[0].chapter.title}'). Untick that one first.")
                return
        moved = GroupMember(m.chapter, 1.0, False, "you moved it here")
        del src.group.members[j]
        del src.on[j]
        if target >= 0:
            dst.group.members.append(moved)
            dst.on.append(True)
            dst.changed = dst.ticked = True
        else:
            new = ChapterGroup(m.chapter.title or "Chapter", None, [moved])
            self._rows.insert(i + 1, _Row(new, new.name, [True], ticked=True, changed=True))
        if src.group.members:
            src.changed = src.ticked = True
        elif src.group.canonical_id is None:
            self._rows.remove(src)
        else:
            src.changed = src.ticked = True   # a saved chapter now empty: saving it clears its places
        self._refresh_groups()
        self.changed.emit()

    @Slot()
    def saveTicked(self) -> None:
        """His yes: remember the ticked groups for this subject (chapter_maps.json)."""
        if self._job:
            return
        if not self._rows or not self._subject:
            return
        if self._matched_for != self._match_key():
            self._b.message.emit("The books or the subject changed: press Match chapters again first.")
            return
        ticked = [r for r in self._rows if r.ticked]
        if not ticked:
            self._b.message.emit("Tick the chapters to save first.")
            return
        books = {b.fingerprint: b for b in self._chosen()}
        cmap = self._cmap
        saved = 0
        for r in ticked:
            g = r.group
            # book chapters he unticked lose their saved place
            for m, on in zip(g.members, r.on):
                if not on and m.confirmed:
                    b = books.get(m.chapter.fingerprint)
                    cmap.unassign(m.chapter, b.chapters if b else ())
            keep = self._members_of(r)
            if not keep:
                r.ticked = r.changed = False
                continue
            sub = ChapterGroup(r.name, g.canonical_id, keep)
            name = r.name if (g.canonical_id is None or r.name != g.name) else None
            cmap.confirm_group(sub, name=name)
            saved += 1
        if self._demo:
            self._status = f"{saved} chapter(s) saved (demo: nothing written)."
        else:
            try:
                self.maps().save()
            except OSError as e:
                log.warning("chapter maps not saved", exc_info=True)
                if self._maps is not None and self._maps.unreadable:   # not maps(): that would reopen it
                    self._b.message.emit(f"Your chapter choices were not saved: {e}. Wait a moment, "
                                         "then Match and Save ticked again.")
                else:
                    self._b.message.emit(f"Your chapter choices could not be saved: {e}. They are kept "
                                         "until Split+ closes.")
            self._status = f"{saved} chapter(s) saved for {self._subject}."
        log.info("chapter groups saved", extra={"subject": self._subject, "saved": saved})
        self.match()   # show them as saved, in the subject's order

    # ------------------------------------------------------------ files
    @Slot("QVariant")
    def setRoot(self, url) -> None:
        p = _to_url_path(url)
        if not p:
            self._pending = ""
            return
        self._b.settings.chapter_root = os.path.normpath(p)
        self._b._save_settings()
        self.changed.emit()
        pending, self._pending = self._pending, ""
        if pending == "copy":
            self.copyFolders()
        elif pending == "joinall":
            self.joinAll()
        elif pending.startswith("join:"):
            self.joinOne(int(pending[5:]))

    @Slot()
    def cancelRootChoice(self) -> None:
        self._pending = ""

    def _root_or_ask(self, pending: str) -> Path | None:
        root = self._b.settings.chapter_root
        if root and os.path.isdir(root):
            return Path(root)
        self._pending = pending
        self.askRoot.emit()
        return None

    def _ready_for_files(self) -> bool:
        if self._job:
            return False
        if not self._rows:
            self._b.message.emit("Press Match chapters first.")
            return False
        if self._matched_for != self._match_key():
            self._b.message.emit("The books or the subject changed: press Match chapters again first.")
            return False
        if not any(self._can_join(i) for i in range(len(self._rows))):
            self._b.message.emit("No saved chapters yet: tick the right ones and press Save ticked.")
            return False
        return True

    @Slot()
    def copyFolders(self) -> None:
        if not self._ready_for_files():
            return
        root = self._root_or_ask("copy")
        if root is None:
            return
        cmap = self._cmap
        books = self._chosen()
        kind = self._kind
        cancel, gen = self._start_files("copying", f"Copying {kind or 'chapters'}…")
        subject_dir = root / naming.safe_name(cmap.subject, "Subject")

        def job():
            try:
                res = collect_chapter_folders(cmap, books, root, progress=self._progress_cb(gen),
                                              cancel=cancel.is_set, made=self._made_files(), kind=kind)
            except Exception as e:  # noqa: BLE001
                log.exception("chapter folders failed")
                self._b._post(lambda: self._job_failed(gen, f"The chapter folders could not be made: {e}"))
                return
            text = res.message
            if kind:
                groups = [(c.name, cmap.chapters_in(c.id, books)) for c in cmap.chapters]
                text = "\n\n".join([f"{kind}: {text}", *gather.gaps(kind, groups, books)])
            if res.problems:
                text += "\n\n" + "\n".join(res.problems[:8])
                if len(res.problems) > 8:
                    text += f"\n…and {len(res.problems) - 8} more (see the log)."
            folder = str(subject_dir) if subject_dir.is_dir() else ""
            self._b._post(lambda: self._files_done(gen, text, folder))

        self._lane.submit(job)

    def _join_jobs(self, indices: list[int], root: Path) -> list[tuple[str, list, Path]]:
        """(the chapter's name, its book chapters whole, the PDF to make)."""
        cmap = self._cmap
        books = self._chosen()
        word = f" - {gather.file_word(self._kind)}" if self._kind else ""
        subject_dir = root / naming.safe_name(cmap.subject, "Subject")
        out = []
        for i in indices:
            cid = self._rows[i].group.canonical_id
            chapters = cmap.chapters_in(cid, books)
            if not chapters:
                continue
            fname = chapter_folder_name(cmap, cid)
            out.append((cmap.chapter(cid).name, chapters, subject_dir / fname / f"{fname}{word}{JOINED_SUFFIX}.pdf"))
        return out

    @Slot(int)
    def joinOne(self, i: int) -> None:
        if not self._ready_for_files():
            return
        if not self._can_join(i):
            self._b.message.emit("Save this chapter first (tick it and press Save ticked).")
            return
        root = self._root_or_ask(f"join:{i}")
        if root is not None:
            self._join(self._join_jobs([i], root))

    @Slot()
    def joinAll(self) -> None:
        if not self._ready_for_files():
            return
        root = self._root_or_ask("joinall")
        if root is not None:
            self._join(self._join_jobs([i for i in range(len(self._rows)) if self._can_join(i)], root))

    def _join(self, jobs: list[tuple[str, list, Path]]) -> None:
        if not jobs:
            self._b.message.emit("No saved chapters to join.")
            return
        kind, books = self._kind, self._chosen()
        cancel, gen = self._start_files("joining", f"Joining {kind or 'chapters'}…")

        def job():
            made, problems, last = [], [], ""
            groups = [(title, chapters) for title, chapters, _out in jobs]
            record = self._made_files()      # an "All books" PDF made here before is replaced
            for k, (title, chapters, out) in enumerate(jobs):
                if cancel.is_set():
                    break
                if kind:
                    chapters, gone = gather.to_join(chapters, kind)
                    problems.extend(gone)
                    if not chapters:
                        continue         # said by gaps(), or by its missing file
                cb = self._progress_cb(gen, k, len(jobs), title)
                try:
                    res = merge_chapter(chapters, out, title=title, overwrite=False, progress=cb,
                                        cancel=cancel.is_set, made=record,
                                        owner=f"part:{kind.casefold()}" if kind else "")
                except Exception as e:  # noqa: BLE001  merge_chapter reports its own; this is a last guard
                    log.exception("chapter join failed", extra={"target": str(out)})
                    problems.append(f"'{title}': {e}")
                    continue
                if res.ok and res.path is not None:
                    made.append(res.path)
                    last = str(res.path.parent)
                elif not res.cancelled:
                    problems.append(f"'{title}': {res.message}")
            record.save()
            n = len(made)
            text = (f"{kind}: " if kind else "") + f"{n} chapter PDF" + ("" if n == 1 else "s") + " made"
            text += (" (each book is a bookmark)." if n else ".")
            if kind:
                text = "\n\n".join([text, *gather.gaps(kind, groups, books)])
            if cancel.is_set():
                text = "Cancelled. " + text
            if problems:
                text += "\n\n" + "\n".join(problems[:8])
            folder = last if n == 1 else (str(made[0].parent.parent) if made else "")
            self._b._post(lambda: self._files_done(gen, text, folder))

        self._lane.submit(job)

    def _made_files(self) -> MadeFiles:
        """The record of files Split+ wrote here (beside chapter_maps.json); read off the
        screen's thread, inside the job."""
        return MadeFiles.open(Path(self._maps_path).with_name(MADE_FILE) if self._maps_path else None)

    def _start_files(self, job: str, text: str) -> tuple[threading.Event, int]:
        self._gen += 1
        self._cancel = threading.Event()
        self._set_job(job, text)
        return self._cancel, self._gen

    def _progress_cb(self, gen: int, k: int = 0, n: int = 1, title: str = ""):
        last = [0.0]

        def cb(f: float, text: str) -> None:
            now = time.monotonic()
            if now - last[0] < 0.1 and f < 1.0:
                return
            last[0] = now
            value = (k + float(f)) / max(1, n)
            line = (f"{title} ({k + 1} of {n})" if n > 1 else text) if title else text

            def show():
                if gen == self._gen and self._job:
                    self._progress, self._text = value, str(line)
                    self.changed.emit()
            self._b._post(show)
        return cb

    def _files_done(self, gen: int, text: str, folder: str) -> None:
        if gen != self._gen:
            return
        self._set_job("", "")
        self._status = text.split("\n", 1)[0]
        self.changed.emit()
        self.finished.emit(text, folder)

    def _job_failed(self, gen: int, why: str) -> None:
        if gen != self._gen:
            return
        self._set_job("", "")
        self._b.message.emit(why)

    def _set_job(self, job: str, text: str) -> None:
        self._job, self._text, self._progress = job, text, 0.0
        self.changed.emit()

    @Slot()
    def cancel(self) -> None:
        if self._job in ("copying", "joining"):
            self._cancel.set()
            self._text = "Stopping…"
            self.changed.emit()

    @Slot(str)
    def openFolder(self, folder: str) -> None:
        if folder and os.path.isdir(folder):
            self._b._open_folder(folder)
        else:
            self._b.message.emit("That folder is not there.")

    def shutdown(self) -> None:
        self._cancel.set()
        self._lane.stop()
