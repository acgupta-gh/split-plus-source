"""app.exportCheck (splitplus/ui/exportvm.py): what the check lists is what is then written, every line of it, the
files already there, the end of an export, and every book that is ready. Off-screen, made-up books; the chapter
finder, part finder and page checks are stand-ins, so the answers are known."""
import copy
import dataclasses
import os
import shutil
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

import pytest  # noqa: E402

from splitplus.export import naming  # noqa: E402
from splitplus.fingerprint import fingerprint  # noqa: E402
from splitplus.library import held, Library  # noqa: E402
from splitplus.models import BookMode, BookPlan, Certainty, FixKind, PageFix, Section, SectionKind, SubSection, Suggestion  # noqa: E402
from splitplus.pageedits import PageEdits  # noqa: E402
from splitplus.quality.book import QualityReport, RescanItem  # noqa: E402
from splitplus.ui import exportwords  # noqa: E402
from splitplus.ui.exportvm import ExportCheck, file_rows  # noqa: E402
from splitplus.ui.models import Backend  # noqa: E402
from splitplus.ui.pagesteps import LEFT_OUT_BY_YOU  # noqa: E402
from tests.test_redo import _settled  # noqa: E402
from tests.test_still_works_files import ch, gap, make_pdf, P  # noqa: E402
from tests.test_ui_wiring import own_appdata, qapp, wait_until  # noqa: E402,F401


# ---- today's Backend with stage 3's edits (WIRING3, "A logic"), until they are in it ------------------------------
class _Wired(Backend):
    def __init__(self, **kw):
        super().__init__(**kw)
        self._existing = self._last_result = None
        self.exportVm = ExportCheck(self)

    def shutdown(self):
        self.exportVm.shutdown()
        super().shutdown()

    def _options(self, e, parts=None):
        o = super()._options(e)
        if parts is not None:
            o = self.settings.export_options()
            o.subsection_files, o.drawn_parts = parts, o.drawn_parts and parts
        return o

    def exportChecked(self, parts):
        why = self._export_blocker()
        if why:
            self.message.emit(why)
            return
        if self._demo:
            self.message.emit("Demo mode: nothing is written. Start Split+ without --demo to export.")
            return
        if self._can_make_parts(self._entry()) and parts != bool(self.settings.subsection_files):
            self.setSubsectionFiles(parts)
        self._chapters_only = not parts
        self.exportNow()

    def _jobs(self, e, choice, parts=None):
        from splitplus.export.exporter import _plan_jobs
        out_dir, o = self._resolve_existing(e.plan.pdf_path, self._options(e, parts), choice)
        book = naming.safe_name(o.book_name or Path(e.plan.pdf_path).stem, "Book")
        book_dir = Path(out_dir) / book if o.book_subfolder else Path(out_dir)
        return book_dir, _plan_jobs(copy.deepcopy(e.plan), o, book, book_dir), o

    def _ask_existing(self, e, book_dir):
        self._existing = facts = self._existing_facts(e, book_dir)
        self.askExisting.emit(exportwords.existing(facts), 0 if facts["why"] else len(facts["missing"]))

    def _existing_facts(self, e, book_dir):
        out = {"uid": e.uid, "folder": os.path.normpath(str(book_dir)), "whole": e.whole_file, "listed": False,
               "over": [], "changed": [], "gone": [], "missing": [], "why": ""}
        try:
            over, gone, missing, total, why = self._replace_lists(e)
        except held.Busy:
            raise
        except Exception:  # noqa: BLE001
            return out
        if len(missing) == total:
            missing = []
        out.update(listed=True, over=over, gone=gone, missing=missing, why=why if missing else "",
                   changed=self._changed_by_him(e))
        return out

    def _export_done(self, uid, result):
        self._last_result = (uid, result, self._export_note, self._export_parts)
        super()._export_done(uid, result)


Wired = Backend if hasattr(Backend, "exportChecked") else _Wired


def text_of_2_19(b, e, book_dir):
    """The question as Backend._ask_existing of 2.19.0 put it together (its own lines), and its count."""
    def listed(paths):
        shown = "\n".join("• " + f.name for f in paths[:4])
        return shown + (f"\n…and {len(paths) - 4} more" if len(paths) > 4 else "")

    def _plural(n, word):
        return f"{n} {word}" + ("" if n == 1 else "s")
    what = "The parts of this chapter file" if e.whole_file else "This book"
    text = [f"{what} already {'have' if e.whole_file else 'has'} files in {os.path.normpath(str(book_dir))}.",
            "Keep both: the new files go to a new folder beside it."]
    missing = []
    try:
        over, gone, missing, total, why = b._replace_lists(e)
    except Exception:  # noqa: BLE001
        text.append("Replace: files with the same names as the new ones are overwritten, and the last "
                    "export's files this one does not write again are removed.")
    else:
        if len(missing) == total:
            missing = []
        if over:
            text.append(f"Replace: {_plural(len(over), 'file')} {'is' if len(over) == 1 else 'are'} "
                        f"overwritten:\n{listed(over)}")
        else:
            text.append("Replace: no file is overwritten.")
        mine = b._changed_by_him(e)
        if mine:
            text.append(f"You changed {_plural(len(mine), 'file')} there since the last export (your own "
                        f"notes?). Replace loses those changes; Keep both leaves them:\n{listed(mine)}")
        if gone:
            text.append(f"{_plural(len(gone), 'old file')} from the last export "
                        f"{'is' if len(gone) == 1 else 'are'} removed (this export does not write "
                        f"{'it' if len(gone) == 1 else 'them'} again):\n{listed(gone)}")
        if missing:
            text.append(f"{_plural(len(missing), 'file')} of this export {'is' if len(missing) == 1 else 'are'} "
                        f"not there:\n{listed(missing)}")
            if why:
                text[-1] += f"\nThey cannot be written alone: {why}."
                missing = []
    return "\n\n".join(text), len(missing)


# ---- a desk with books on it ---------------------------------------------------------------------------------------
class Desk:
    def __init__(self, tmp_path):
        self.tmp, self.books, self.made = tmp_path, {}, []

    def start(self, **kw):
        def chapters(path, profile=None, progress=None, cancel=None):
            k = self.books[Path(path).stem]
            secs = [dataclasses.replace(s, subsections=[]) for s in copy.deepcopy(k["secs"])]
            return BookPlan(str(path), fingerprint(path), 12, sections=secs, mode=k.get("mode", BookMode.TEXTBOOK),
                            unread=list(k.get("unread", ())), suggestions=list(k.get("suggestions", ())))

        def parts(path, plan, progress=None, cancel=None):
            k = self.books[Path(path).stem]
            if "hold_parts" in k:
                k["hold_parts"].wait(30)
            plan = copy.deepcopy(plan)
            for s, was in zip(plan.sections, k["secs"]):
                s.subsections, s.first_left_out = copy.deepcopy(was.subsections), was.first_left_out
            return plan

        def checks(path, progress=None, cancel=None):
            k = self.books[Path(path).stem]
            if "hold_checks" in k:
                k["hold_checks"].wait(30)
            if k.get("checks_fail"):
                raise RuntimeError("no")
            return QualityReport(str(path), 12, needs_you=[], fixes=list(k.get("fixes", ())), rescan=list(k.get("rescan", ())))
        b = Wired(settings_path=self.tmp / "settings.json", check_updates=False, library=Library.open(self.tmp / "library.json"),
                  folder_opener=lambda p: self.opened.append(p), analyzer=chapters, part_finder=parts, inspector=checks, **kw)
        self.opened = []
        b.setOpenAfterExport(False)
        b.settings.compression, b.settings.subsection_files = "off", True
        b.said, b.asked = [], []
        b.message.connect(b.said.append)
        b.askExisting.connect(lambda text, n: b.asked.append((text, n)))
        b.workVm.shown = True
        self.b, self.x = b, b.exportVm
        self.places, self.boxes = [], []
        self.x.goPlace.connect(self.places.append)
        self.x.asked.connect(lambda: self.boxes.append(self.x.again))
        self.made.append(b)
        return self

    def add(self, name, secs, wait=True, **k):
        self.books[name] = {"secs": secs, **k}
        path = self.tmp / f"{name}.pdf"
        (e,) = self.b.add_paths([path if path.exists() else make_pdf(path, name[:3])])
        if wait:
            assert wait_until(lambda: e.has_plan and e.parts_done and (e.quality_done or k.get("checks_fail")) and not e.quality_running,
                              30), (e.state, e.error)
            _settled(self.b, e)
            for s, was in zip(e.plan.sections, secs):       # what only he can say, never the part search
                s.first_left_out, s.one_file = was.first_left_out, list(was.one_file)
                for x, y in zip(s.subsections, was.subsections):
                    x.left_out = y.left_out
            self.b.left_out_as_is(e)
            self.b._refresh_plan()
        else:
            assert wait_until(lambda: e.has_plan, 30)
        self.b.selectBook(self.b._entries.index(e))
        return e

    # what the check says
    def listed(self):
        """The names on the screen, each with the folder it stands under."""
        out, folder = [], ""                         # (not read off the paths: from what the eye sees)
        for r in self.x._files_model.rows:
            if r["folder"]:
                folder = r["name"].replace("\\", "/") + "/"
            else:
                out.append((folder if r["inset"] else "") + r["name"])
        return sorted(out)

    def line(self, key):
        got = [x for x in self.x.lines if x["key"] == key]
        assert len(got) < 2, key
        return got[0] if got else None

    def said(self, key):
        x = self.line(key)
        return f"{x['strong']} {x['text']}".strip() if x else None

    def write(self, answer=""):
        """The big button, or an answer in the box, and the wait for the end."""
        self.x.answer(answer) if answer else self.x.go()
        assert self.x.stage in ("writing", "allWriting"), (self.x.stage, self.b.said, self.boxes)
        assert wait_until(lambda: self.x.stage not in ("writing", "allWriting"), 90), self.x.progress
        return self.x.stage


@pytest.fixture
def desk(qapp, tmp_path):  # noqa: F811
    d = Desk(tmp_path)
    yield d.start()
    for b in d.made:
        b.shutdown()


def there(folder):
    return sorted(p.relative_to(folder).as_posix() for p in Path(folder).rglob("*.pdf") if "Index" not in p.name)


def book():
    return [ch(1, 1, "Contents", kind=SectionKind.FRONT_MATTER),
            ch(2, 6, "Goodwill: Nature", "1", end_y=gap(5), subsections=[P(3, 0.0, "MCQs"), P(4, gap(3), "Case-Based"), P(5, 0.0, "MCQs")]),
            ch(6, 10, "Admission", "2", start_y=gap(5), subsections=[P(8, 0.0, "MCQs"), P(9, 0.0, "Answers")]),
            ch(11, 11, "Retirement", "3"), ch(12, 12, "Tables", "4", kind=SectionKind.APPENDIX)]


def papers():
    out = []
    for i in range(3):
        out += [Section(1 + 4 * i, 2 + 4 * i, SectionKind.SAMPLE_PAPER, f"Paper {i + 1}", str(i + 1), paired_with=2 * i + 1),
                Section(3 + 4 * i, 4 + 4 * i, SectionKind.MARKING_SCHEME, f"Scheme {i + 1}", str(i + 1), paired_with=2 * i)]
    return out


def one_file(secs):
    for s in secs:
        s.one_file = ["MCQs"]
    return secs


def left_out(secs):
    secs[1].subsections[1].left_out = secs[2].first_left_out = True
    return secs


def in_parts(secs):
    for s, p in zip(secs, ("", "Part A: Partnership", "Part A: Partnership", "Part B: Companies", "Part B: Companies")):
        s.part = p
    return secs


LONG = "A very long chapter title about the nature and the valuation of goodwill in partnership firms " * 2
CASES = {
    "by chapter": (book, {}, "both"), "by part": (book, {"part_layout": "part"}, "both"), "both ways": (book, {"part_layout": "both"}, "both"),
    "chapters only": (book, {}, "chapters"), "front pages too": (book, {"include_front_matter": True}, "both"),
    "whole in both": (book, {"mid_page": "overlap"}, "both"), "other names": (book, {"chapter_pattern": "{num} {title}", "part_pattern": "{part}"}, "both"),
    "one file a kind": (lambda: one_file(book()), {}, "both"), "one file, by part": (lambda: one_file(book()), {"part_layout": "part"}, "both"),
    "parts left out": (lambda: left_out(book()), {}, "both"), "parts left out, both ways": (lambda: left_out(book()), {"part_layout": "both"}, "both"),
    "Part A and B": (lambda: in_parts(book()), {}, "both"), "a folder for each Part": (lambda: in_parts(book()), {"part_folders": True}, "both"),
    "Part folders, by part": (lambda: in_parts(book()), {"part_folders": True, "part_layout": "part"}, "both"),
    "long names": (lambda: [ch(1, 12, LONG, "1", subsections=[P(5, 0.0, "MCQs"), P(9, 0.0, LONG)])], {}, "both"),
    "papers": (papers, {}, "papers"), "papers in one file": (papers, {"paper_layout": "combined"}, "papers"),
    "papers in two folders": (papers, {"paper_layout": "subfolders"}, "papers")}


@pytest.mark.parametrize("name", CASES)
def test_the_names_on_the_check_are_the_files_written(desk, name):
    """THE test: no name, folder or number on the check that the export does not then make."""
    make, settings, card = CASES[name]
    for k, v in settings.items():
        assert hasattr(desk.b.settings, k), k
        setattr(desk.b.settings, k, v)
    e = desk.add("Book", make(), mode=BookMode.SAMPLE_PAPERS if "papers" in name else BookMode.TEXTBOOK)
    x = desk.x
    x.open("chapters" if card == "chapters" else "")
    assert x.stage == "check" and [c["id"] for c in x.choices if c["on"]] == [card], x.choices
    listed, n, where, sub = desk.listed(), x.fileCount, x.where["path"], next(c for c in x.choices if c["on"])
    assert sum(getattr(s_, "first_left_out") + sum(y.left_out for y in s_.subsections) for s_ in e.plan.sections) == 2 * ("left out" in name)
    assert n == len(listed) and x.main == {"text": f"Export {n} files", "keys": "Enter", "on": True, "why": ""}
    assert sub["count"] == f"{n} files"
    assert not there(where)
    assert desk.write() == "done"
    assert there(where) == listed and len(listed) > 1
    assert x.head["title"] == f"{n} files written" and desk.listed() == listed and x.where["path"] == where
    assert x.fileCount == n and all(os.path.exists(r["path"]) for r in x._files_model.rows)
    assert e.exported_to and not e.unexported


def test_that_test_sees_a_wrong_name(desk, monkeypatch):
    was = Wired._jobs

    def wrong(self, *a, **k):
        d, jobs, o = was(self, *a, **k)
        jobs[-1].stem += " x"
        return d, jobs, o
    monkeypatch.setattr(Wired, "_jobs", wrong)
    desk.add("Book", book())
    desk.x.open("")
    listed, where = desk.listed(), desk.x.where["path"]
    assert desk.write() == "done"
    assert there(where) != listed


def test_the_words_of_the_cards_and_the_foot(desk):
    b, x = desk.b, desk.x
    desk.add("Book", left_out(book()))
    x.open("")
    both, only, _picked = x.choices
    assert both == {"id": "both", "text": "Chapters and parts", "tail": "3 chapters, 1 appendix and 5 parts, 2 left out", "count": "9 files",
                    "on": True, "can": True}
    assert only["tail"] == "parts stay as bookmarks inside" and only["count"] == "4 files" and not only["on"]
    assert [x_["id"] for x_ in x.layouts if x_["on"]] == ["chapter"] and x.foot == "Quality: same as the book. Bookmarks: on. Index file: on."
    x.layout("both")
    assert x.choices[0]["count"] == "14 files" and x.choices[0]["tail"] == "3 chapters, 1 appendix and 5 parts, each part in two folders, 2 left out"
    assert b.settings.part_layout == "both"
    b.setBookmarks(False)
    b.setIndexFile(False)
    b.settings.max_mb = 25
    b.setPreset(2)
    assert x.choices[1]["tail"] == "parts are not marked"
    assert x.foot == "Quality: balanced. Bookmarks: off. A file over 25 MB is written in pieces."
    x.pick("chapters")
    assert x.layouts == [] and x.fileCount == 4 and b.settings.subsection_files is False
    assert desk.listed() == ["Book - Appendix 04 - Tables.pdf", "Book - Ch-01 - Goodwill - Nature.pdf", "Book - Ch-02 - Admission.pdf",
                             "Book - Ch-03 - Retirement.pdf"]


def test_a_book_without_parts_and_papers(desk):
    desk.add("Book", [ch(1, 6, "One", "1"), ch(7, 12, "Two", "2")])
    x = desk.x
    x.open("")
    both, only, _picked = x.choices
    assert not both["can"] and not both["on"] and only["on"] and both["tail"] == "no parts were found in this book"
    assert only["tail"] == "2 chapters" and x.layouts == []
    x.pick("both")
    assert not x.choices[0]["on"]
    assert desk.write() == "done" and desk.b.settings.subsection_files is True         # his setting is not this book's
    desk.b.settings.paper_layout = "combined"
    desk.add("Papers", papers(), mode=BookMode.SAMPLE_PAPERS)
    x.open("")
    assert x.choices == [{"id": "papers", "text": "Papers and marking schemes", "tail": "3 papers, each with its marking scheme",
                          "count": "3 files", "on": True, "can": True}]


# ---- the lines ------------------------------------------------------------------------------------------------------
def all_looked(b, e):
    from splitplus.ui import chapterticks
    for s in e.plan.sections:
        chapterticks.tick(e, s)
    b.ticksChanged.emit()


def test_the_headline_has_four_conditions(desk):
    b, x, e = desk.b, desk.x, desk.add("Book", book())
    x.open("")
    assert x.head["title"] == "Not everything is checked yet" and desk.said("starts") == "4 starts not looked at"
    all_looked(b, e)
    assert x.head["title"] == "Everything is checked" and desk.line("starts") == {
        "key": "starts", "sign": "seen", "strong": "", "text": "All 4 starts looked at", "button": "", "page": 0, "tip": ""}
    assert desk.line("questions")["sign"] == "seen" and desk.said("unread") == "Every page could be read"
    e.plan.suggestions.append(Suggestion(None, "Index"))                     # a question
    b._refresh_plan()
    assert x.head["title"] == "Not everything is checked yet" and desk.said("questions") == "1 question still open"
    e.plan.suggestions.clear()
    e.quality_running, e.quality_progress = True, 0.62                             # still running
    b.progressChanged.emit()
    assert x.head["title"] == "Not everything is checked yet"
    assert desk.said("running") == "Page checks are still running (62%). Their fixes would be left out."
    e.quality_running = False
    b.progressChanged.emit()
    assert x.head["title"] == "Everything is checked" and desk.line("running") is None
    b.selectSection(1)                                                            # a blocker
    for i in range(5):
        b.selectSection(i)
        b.toggleIncluded()
    assert x.head["title"] == "Not everything is checked yet" and desk.line("block")["strong"] == exportwords.BLOCKED


def test_each_line_comes_and_goes(desk):
    b, x = desk.b, desk.x
    secs = book()
    e = desk.add("Book", secs, unread=[9], rescan=[RescanItem(8, "", "blurred"), RescanItem(11, "", "cut off")],
                 fixes=[PageFix(5, FixKind.DROP_BLANK), PageFix(1, FixKind.DROP_BLANK)])
    x.open("")
    assert desk.line("unread") == {"key": "unread", "sign": "unread", "strong": "Page 9 could not be read.", "button": "Show it", "page": 9,
                                   "text": "It is saved as it is in the book, in chapter 2.", "tip": ""}
    assert desk.said("rescan") == "2 pages better scanned again: 8, 11" and desk.line("rescan")["page"] == 8
    assert desk.said("notsaved") == "Not saved: front page 1; blank page 5"
    assert [k["key"] for k in x.lines] == ["questions", "starts", "unread", "rescan", "notsaved"]
    e.plan.unread = list(range(2, 12))
    e.plan.fixes.append(PageFix(7, FixKind.DROP_BLANK, reason=LEFT_OUT_BY_YOU))
    e.plan.sections[3].included = False
    e.plan.sections[1].subsections[1].left_out = True
    b._refresh_plan()
    # (page 5 is blank and 7 left out: not saved, so not "could not be read"; 11 is in the chapter left out)
    assert desk.said("unread") == "Pages 2, 3, 4, 6, 8, 9 and 10 could not be read. They are saved as they are in the book."
    assert desk.line("unread")["button"] == "Show the first"
    assert desk.said("notsaved") == "Not saved: front page 1; “Retirement”; the part “Case-Based” of chapter 1; page 7; blank page 5"
    x.pick("chapters")                                                             # its pages are in the chapter's file
    assert "Case-Based" not in desk.said("notsaved")
    b.setIncludeFrontMatter(True)
    assert "front" not in desk.said("notsaved")
    e.plan.unread, e.plan.fixes, e.plan.sections[3].included, e.report.rescan = [], [], True, []
    b._refresh_plan()
    assert desk.said("unread") == "Every page could be read" and desk.line("notsaved") is None and desk.line("rescan") is None


def test_while_the_searches_run_and_when_they_fail(desk):
    b, x = desk.b, desk.x
    parts, checks = threading.Event(), threading.Event()
    e = desk.add("Book", book(), wait=False, hold_parts=parts, hold_checks=checks)
    try:
        assert wait_until(lambda: e.parts_running and e.quality_running)
        x.open("")
        assert desk.said("running_parts") == "The parts are still being found. They would be left out."
        both = x.choices[0]
        assert both["on"] and both["count"] == "" and both["tail"] == "still being found" and x.fileCount == 4
        assert desk.line("unread") is None                                         # not known yet
    finally:
        parts.set()
        checks.set()
    assert wait_until(lambda: e.parts_done and e.quality_done)
    _settled(b, e)
    assert desk.line("running") is None and desk.line("running_parts") is None and x.choices[0]["count"] == "11 files"
    e2 = desk.add("Other", book(), checks_fail=True)
    assert x.stage == "" and not e2.quality_done                                   # another book: the check of the old one is gone
    x.open("")
    assert desk.said("failed").startswith("The page checks did not finish") and x.head["title"].startswith("Not everything")


# ---- what stands in the way ----------------------------------------------------------------------------------------
def test_every_blocker_of_today_is_said_in_own_words_and_writes_nothing(desk):
    b, x, e = desk.b, desk.x, desk.add("Book", book())
    x.open("")
    settings = desk.tmp / "settings.json"
    b.setIndexFile(False)
    was = settings.read_bytes()

    def blocked(words, button):
        assert b._export_blocker(e) and x.main["on"] is False and x.main["why"] == words, x.main
        assert desk.line("block") == {"key": "block", "sign": "unread", "strong": exportwords.BLOCKED, "text": words, "button": button,
                                      "page": 0, "tip": ""}
        n = len(b.said)
        x.go()
        assert b.said[n:] == [words] and x.stage == "check"
        b.exportChecked(False)                                                     # the slot itself refuses too
        assert not b._export_uid and settings.read_bytes() == was and not (desk.tmp / "Book").exists()
    for s in e.plan.sections:
        s.included = False
    b._refresh_plan()
    blocked("Every chapter is left out.", "All chapters")
    assert x.choices[0]["tail"] == exportwords.NO_PART_FILE and x.choices[1]["count"] == "0 files"
    x.line("block")
    assert desk.line("block") is None and x.main["on"] and [s.included for s in e.plan.sections] == [False, True, True, True, True]
    b.undoEdit()
    assert not any(s.included for s in e.plan.sections)
    e.plan.sections[0].included = True
    b._refresh_plan()
    blocked("Only front pages are left, and they are not saved.", "Save them too")
    x.line("block")
    assert b.settings.include_front_matter and x.main["text"] == "Export 1 file" and x.main["on"]
    b.setIncludeFrontMatter(False)
    for s in e.plan.sections:
        s.included = True
    was = settings.read_bytes()
    e.plan.sections[3].start_page = 10
    b._refresh_plan()
    blocked(exportwords.sentence(e.plan.check()[0]), "Answer them")
    x.line("block")
    assert x.stage == ""


def test_a_page_move_blocks_the_parts_or_the_whole_book(desk):
    b, x, e = desk.b, desk.x, desk.add("Book", book())
    e.plan.page_edits = PageEdits.from_dict({"orders": [[10, 9]]}, 12)
    b._refresh_plan()
    x.open("")
    assert x.main["on"]                                                            # 9 and 10 are one part
    e.plan.sections[2].subsections.append(P(10, gap(3), "Theory", by_hand=True))
    b._refresh_plan()
    assert e.moves_off[0] and not e.moves_off[1]
    assert not x.main["on"] and desk.line("block") is None and x.head["title"].startswith("Not")
    line = desk.line("parts_block")
    assert line["strong"] == exportwords.PARTS_BLOCKED and line["button"] == "Chapters only" and "9" in line["text"]
    x.line("parts_block")                                                          # the button picks the other card
    assert x.main["on"] and desk.line("parts_block") is None and x.fileCount == 4
    x.pick("both")
    assert not x.main["on"]
    x.pick("chapters")
    assert desk.write() == "done" and len(there(x.where["path"])) == 4
    e.plan.page_edits = PageEdits.from_dict({"orders": [[11, 10]]}, 12)            # two chapters: neither can be written
    b._refresh_plan()
    x.open("chapters")
    assert e.moves_off[1] and desk.line("block")["button"] == "All pages" and not x.main["on"]
    x.line("block")
    assert desk.places == ["allPages"] and x.stage == ""


def test_a_folder_that_is_not_there_and_one_too_long(desk):
    b, x, e = desk.b, desk.x, desk.add("Book", book())
    free = next(d for d in "QXYZWVUBA" if not os.path.exists(f"{d}:\\"))
    b.settings.output_dir = f"{free}:\\Books"
    x.open("")
    assert x.where["reachable"] is False and x.where["chosen"] and x.where["note"] == f"The folder cannot be reached: {free}:\\Books\\Book"
    assert not x.main["on"] and desk.line("block")["button"] == "Another folder" and x.fileCount == 11
    x.go()
    assert b.said[-1].startswith("The folder cannot be reached") and x.stage == "check"
    x.line("block")
    assert desk.places == ["folder"] and x.stage == "check"
    x.besideBook()
    assert x.main["on"] and not x.where["chosen"] and Path(x.where["path"]) == desk.tmp / "Book"
    deep = desk.tmp / ("d" * 100) / ("e" * 100)
    b.settings.output_dir = str(deep)
    b.settingsChanged.emit()
    assert not x.main["on"] and "too long" in x.main["why"] and "Export chapters" not in x.main["why"]
    assert e.has_plan


# ---- the card he picks --------------------------------------------------------------------------------------------------
def test_chapters_only_with_lines_of_his_own_writes_no_parts_and_stays_picked(desk):
    b, x = desk.b, desk.x
    secs = book()
    secs[1].subsections[0].by_hand = True
    e = desk.add("Book", secs)
    b.setSubsectionFiles(False)
    x.open("")
    assert x.choices[0]["on"]                                                      # his line means parts, as today
    x.pick("chapters")
    assert x.choices[1]["on"] and x.fileCount == 4
    b.selectSection(3)
    b.toggleIncluded()
    assert x.fileCount == 3 and x.choices[1]["on"]
    b.undoEdit()
    assert x.stage == "check" and x.fileCount == 4 and x.choices[1]["on"]          # Undo does not take his choice away
    x.close()
    x.open("")
    assert x.choices[1]["on"]
    listed = desk.listed()
    assert desk.write() == "done" and there(x.where["path"]) == listed and not any("/" in n for n in listed)
    assert not e.exported_parts
    x.open("parts")
    assert x.choices[0]["on"] and x.fileCount == 11


def test_chapters_only_holds_through_the_question_too(desk):
    """Lines of his own, the setting off, "Chapters only", files there already: Replace writes no parts either."""
    b, x = desk.b, desk.x
    secs = book()
    secs[1].subsections[0].by_hand = True
    desk.add("Book", secs)
    b.setSubsectionFiles(False)
    x.open("chapters")
    assert desk.write() == "done"
    folder = Path(x.where["path"])
    x.open("")
    assert x.choices[1]["on"]                                                      # still what he picked
    x.go()
    assert (x.again["over"], x.again["gone"]) == (4, 0)
    assert desk.write("replace") == "done"
    assert len(there(folder)) == 4 and not any("/" in n for n in there(folder))
    b.requestExport()                                                              # the old button means what it did
    assert wait_until(lambda: b._export_uid or len(b.asked) == 2)
    assert "MCQs" in b.asked[-1][0]


def test_a_chapter_file_cut_into_parts(desk):
    b, x = desk.b, desk.x
    desk.add("Book", [ch(1, 12, "One", "1")])
    x.open("")
    assert desk.write() == "done"
    folder = Path(x.where["path"])
    was = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    (e,) = b.add_paths([folder / "Book - Ch-01 - One.pdf"])
    assert wait_until(lambda: e.has_plan) and e.whole_file
    b.selectBook(b._entries.index(e))
    x.open("")
    assert [c["id"] for c in x.choices] == ["file"] and not x.main["on"] and desk.line("block")["button"] == ""
    assert x.main["why"] == exportwords.blocker(exportwords.NO_LINES)[0] and desk.line("starts") is None
    e.plan.sections[0].subsections += [P(4, gap(3), "MCQs", by_hand=True), P(9, 0.0, "Answers", by_hand=True)]
    b._refresh_plan()
    assert x.main["on"] and x.fileCount == 3 and x.choices[0]["count"] == "3 files" and "Index" not in x.foot
    listed, where = desk.listed(), Path(x.where["path"])
    assert where != folder and desk.write() == "done"
    assert there(where) == listed
    assert {p: p.read_bytes() for p in was} == was                                 # the book's own folder is as it was


@pytest.mark.parametrize("card, setting, n", [("parts", False, 11), ("chapters", True, 4)])
def test_opened_with_a_card_changes_no_setting_until_it_is_exported(desk, card, setting, n):
    b, x = desk.b, desk.x
    desk.add("Book", book())
    b.setSubsectionFiles(setting)
    x.open(card)
    listed = desk.listed()
    assert x.fileCount == n == len(listed) and b.settings.subsection_files is setting
    assert desk.write() == "done" and there(x.where["path"]) == listed
    assert b.settings.subsection_files is not setting                              # as today's two buttons


def test_only_the_missing_files_are_listed_while_they_are_written(desk, slow):
    slow.go.set()
    _e, folder = exported(desk)
    gone = sorted(folder.rglob("*MCQs.pdf"))
    for p in gone:
        p.unlink()
    slow.go.clear()
    slow.at.clear()
    x = desk.x
    x.open("")
    x.go()
    x.answer("missing")
    assert wait_until(lambda: x.progress["text"].endswith("of 3")) and x.stage == "writing"
    assert [n.rpartition("/")[2] for n in desk.listed()] == [p.name for p in gone] and x.fileCount == 3
    slow.go.set()
    assert wait_until(lambda: x.stage == "done") and x.fileCount == 3


# ---- files are there already ---------------------------------------------------------------------------------------------
def exported(desk, **kw):
    e = desk.add("Book", book(), **kw)
    desk.x.open("")
    assert desk.write() == "done"
    return e, Path(desk.x.where["path"])


def six_folders(b, e, folder):
    """Six states of the folder, one after another."""
    yield "all there"
    first = sorted(folder.glob("*.pdf"))[0]
    first.write_bytes(first.read_bytes() + b"\n% a note of his")
    yield "one changed"
    b.selectSection(1)
    b.renameSection("Another name", "1")
    yield "old names"
    b.undoEdit()
    for p in list(folder.rglob("*MCQs.pdf")):
        p.unlink()
    yield "some missing"
    (folder / "splitplus_manifest.json").exists()
    b.selectSection(3)
    b.toggleIncluded()
    yield "missing and changed"
    b.undoEdit()
    for p in list(folder.rglob("*.pdf")):
        p.unlink()
    (folder / "his notes.txt").write_text("x")
    yield "none of them there"


def test_the_question_of_today_is_the_same_letter_for_letter(desk):
    b, x = desk.b, desk.x
    e, folder = exported(desk)
    texts = set()
    for state in six_folders(b, e, folder):
        n = len(b.asked)
        b._chapters_only = False
        b.exportNow()
        assert b.asked[n:] == [text_of_2_19(b, e, folder)], state
        texts.add(b.asked[-1])
    assert len(texts) == 6
    x.open("")


def test_the_box_says_what_there_is_and_cancel_writes_nothing(desk):
    b, x = desk.b, desk.x
    _e, folder = exported(desk)
    gone = sorted(folder.rglob("*MCQs.pdf"))
    for p in gone:
        p.unlink()
    changed = next(folder.glob("*Admission.pdf"))
    changed.write_bytes(changed.read_bytes() + b"\n% a note")
    was = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    x.open("")
    assert x.where["note"] == "Files of this book are already there. You are asked what to do with them."
    x.go()
    assert desk.boxes == [x.again] and x.stage == "check" and len(b.asked) == 1
    a = x.again
    assert a["on"] and Path(a["folder"]) == folder and a["keepName"] == "Book (2)" and a["why"] == ""
    assert (a["over"], a["changed"], a["gone"], a["missing"]) == (8, 1, 0, 3)
    assert len(a["overNames"]) == 4 and a["changedNames"] == [changed.name] and sorted(a["missingNames"]) == [p.name for p in gone]
    x.answer("cancel")
    assert not x.again["on"] and x.stage == "check" and not b._export_uid
    assert {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()} == was
    x.answer("replace")                                                            # nothing was asked now
    assert not b._export_uid


@pytest.mark.parametrize("answer", ["keep", "replace", "missing"])
def test_each_answer_writes_what_the_button_of_today_wrote(desk, answer):
    b, x = desk.b, desk.x
    e, folder = exported(desk)
    for p in list(folder.rglob("*MCQs.pdf")):
        p.unlink()
    stamps = {p: p.stat().st_mtime_ns for p in folder.rglob("*.pdf")}
    x.open("")
    x.go()
    assert desk.write(answer) == "done" and not x.again["on"]
    now = {p: p.stat().st_mtime_ns for p in folder.rglob("*.pdf") if p in stamps and "Index" not in p.name}
    if answer == "keep":
        assert Path(x.where["path"]) == desk.tmp / "Book (2)" and len(there(desk.tmp / "Book (2)")) == 11
        assert there(desk.tmp / "Book (2)") == desk.listed() and len(there(folder)) == 8
        assert all(now[p] == stamps[p] for p in now)
    elif answer == "replace":
        assert len(there(folder)) == 11 and all(now[p] != stamps[p] for p in now) and x.head["title"] == "11 files written"
    else:
        assert len(there(folder)) == 11 and all(now[p] == stamps[p] for p in now) and x.head["title"] == "3 files written"
        assert x.head["notes"] == ["8 files were there already and were kept."] and len(desk.listed()) == 3
    assert e.exported_to == x.where["path"]


def test_keep_and_replace_by_the_setting(desk):
    b, x = desk.b, desk.x
    e, folder = exported(desk)
    b.settings.if_split = "keep"
    x.open("")
    assert x.where["note"] == "Files are already there, so these go to a new folder beside it."
    assert Path(x.where["path"]) == desk.tmp / "Book (2)"
    listed = desk.listed()
    assert desk.write() == "done" and there(desk.tmp / "Book (2)") == listed and not desk.boxes
    b.settings.if_split = "replace"
    b.selectSection(1)
    b.renameSection("Another name", "1")
    x.open("")
    assert x.where["note"] == "Files with the same names are written over." and Path(x.where["path"]) == folder
    assert desk.write() == "done" and any("old file" in n and "removed" in n for n in x.head["notes"]), x.head
    assert not [n for n in there(folder) if "Goodwill" in n] and e.exported_to


def test_another_books_folder_is_never_written_into(desk):
    b, x = desk.b, desk.x
    _e, folder = exported(desk)
    was = there(folder)
    other = desk.tmp / "other"
    other.mkdir()
    desk.books["Book"] = {"secs": [ch(1, 12, "Mine", "1")]}
    b.setOutputFolder(str(desk.tmp))
    (e2,) = b.add_paths([make_pdf(other / "Book.pdf", "zzz")])
    assert wait_until(lambda: e2.has_plan and e2.parts_done and e2.quality_done)
    _settled(b, e2)
    b.selectBook(b._entries.index(e2))
    x.open("")
    assert x.where["note"] == "That folder holds another book, so these go to a new folder beside it."
    assert Path(x.where["path"]) == desk.tmp / "Book (2)"
    assert desk.write() == "done" and there(folder) == was and there(desk.tmp / "Book (2)") == ["Book - Ch-01 - Mine.pdf"]
    assert any("another PDF" in n for n in x.head["notes"])


def test_a_record_held_by_another_program_writes_nothing(desk, monkeypatch):
    from splitplus.export.exporter import RECORD_BUSY
    b, x = desk.b, desk.x
    _e, folder = exported(desk)
    was = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    x.open("")

    def busy(*_a, **_k):
        raise held.Busy("held")
    monkeypatch.setattr("splitplus.ui.backend_export.other_book_in", busy)
    x.go()
    assert b.said[-1] == RECORD_BUSY and x.stage == "check" and not x.again["on"] and not desk.boxes
    assert {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()} == was


# ---- writing, and how it ends -------------------------------------------------------------------------------------------
@pytest.fixture
def slow(monkeypatch):
    """An export that waits at each file until it is told to go on."""
    from splitplus.export import exporter

    class Gate:
        def __init__(self):
            self.go, self.at, self.stop_after, self.fail = threading.Event(), [], 0, None
    gate, was = Gate(), exporter._Run.write_job

    def write(run, job):
        gate.at.append(job.stem)
        if gate.fail and gate.fail in job.stem:
            raise OSError(28, "No space left on device")
        time.sleep(0.12)                             # (the app tells at most ten times a second)
        run._tick(f"{job.stem}: page 1")
        if len(gate.at) > gate.stop_after:
            assert gate.go.wait(60)
        return was(run, job)
    monkeypatch.setattr(exporter._Run, "write_job", write)
    yield gate
    gate.go.set()


def test_writing_says_which_file_and_esc_leaves_it_going(desk, slow):
    b, x, e = desk.b, desk.x, desk.add("Book", book())
    slow.stop_after = 4
    moves = []
    x.moved.connect(lambda: moves.append(dict(x.progress)))
    x.open("")
    x.go()
    assert x.stage == "writing" and wait_until(lambda: len(slow.at) == 5)
    assert wait_until(lambda: x.progress["text"] == "Writing file 5 of 11"), (x.progress, slow.at)
    now = [r["name"] for r in x._files_model.rows if r["now"]]
    assert now == [f"{slow.at[4]}.pdf"] == [x.progress["tip"]] and x._files_model.rows[x.progress["row"]]["now"]
    x.close()
    assert x.stage == "" and b._export_uid == e.uid
    x.open("")
    assert x.stage == "writing" and x.fileCount == 11
    x.close()
    slow.go.set()
    assert wait_until(lambda: not b._export_uid)
    assert x.stage == "" and x.lastUnseen and x.lastText == "Last export: 11 files" and b.said[-1] == "“Book” is written: 11 files."
    numbers = [int(m["text"].split()[2]) for m in moves if m["text"].startswith("Writing file")]
    assert numbers == sorted(numbers)
    x.showLast()
    assert x.stage == "done" and not x.lastUnseen and x.head["title"] == "11 files written" and x.lastText


def test_stop(desk, slow):
    x, _e = desk.x, desk.add("Book", book())
    slow.stop_after = 2
    x.open("")
    x.go()
    assert wait_until(lambda: len(slow.at) == 3)
    x.stop()
    assert x.progress["text"] == "Stopping…" and x.progress["stopping"] and x.stage == "writing"
    slow.go.set()
    assert wait_until(lambda: x.stage == "done")
    assert x.head["title"] == "Export stopped" and x.head["notes"] == ["2 files were written before it stopped. They stay in the folder."]
    assert len(desk.listed()) == 2 == len(there(x.where["path"])) and x.main["text"] == "Try again" and x.next["name"] == ""
    assert not x.where["other"] and desk.line("samples") is None
    x.go()
    assert x.stage == "check"                                                      # the check again, not a blind write


def test_a_full_disk(desk, slow):
    x, _e = desk.x, desk.add("Book", book())
    slow.stop_after, slow.fail = 99, "Admission"
    x.open("")
    assert desk.write() == "done"
    assert x.head["title"] == "Export did not finish" and x.head["notes"][0].startswith("Could not write") and x.where["other"]
    assert x.head["notes"][1].startswith("5 files were written before it stopped") and x.lastText == "Last export: not finished"


def test_a_part_line_on_print_is_refused_with_its_reason(desk):
    secs = book()
    secs[1].subsections[1] = P(4, (56 + 40 * 3) / 595, "Case-Based", by_hand=True)
    desk.add("Book", secs)
    desk.x.open("")
    assert desk.write() == "done"
    assert desk.x.head["title"] == "Export did not finish" and "page 4" in desk.x.head["notes"][0].lower()
    assert desk.x.head["notes"][1] == "No file was written." and not there(desk.tmp / "Book")


def test_it_ends_while_another_book_is_in_front(desk, slow):
    b, x = desk.b, desk.x
    e2 = desk.add("Other", [ch(1, 12, "Mine", "1")])
    e = desk.add("Book", book())
    slow.stop_after = 1
    x.open("")
    x.go()
    assert wait_until(lambda: len(slow.at) == 2)
    b.selectBook(b._entries.index(e2))
    assert x.stage == ""
    x.open("")
    assert x.stage == "check" and x.main["why"] == "“Book” is being written. This book can follow when it is done." and not x.main["on"]
    assert desk.listed() == ["Other - Ch-01 - Mine.pdf"]
    slow.go.set()
    assert wait_until(lambda: not b._export_uid)
    assert x.stage == "check" and x.main["on"] and x.lastUnseen                    # the screen he is at is not taken
    assert desk.listed() == ["Other - Ch-01 - Mine.pdf"]
    x.showLast()
    assert x.stage == "done" and b._entry() is e and x.next == {"uid": e2.uid, "name": "Other"} and x.main["text"] == "Other"
    x.go()
    assert b._entry() is e2 and x.stage == ""


def test_what_finished_says(desk):
    b, x = desk.b, desk.x
    e = desk.add("Book", book(), unread=[9])
    x.open("")
    assert desk.write() == "done"
    assert x.head == {"title": "11 files written", "sub": "3 chapters, 1 appendix and 7 parts of Book", "notes": []}
    assert [k["key"] for k in x.lines] == ["unread", "starts", "notsaved", "samples"]
    assert desk.said("unread").endswith("Scan it again if you need the words.") and x.main["text"] == exportwords.ADD_BOOK
    e.plan.unread = []
    all_looked(b, e)
    assert [k["key"] for k in x.lines] == ["notsaved", "samples"]
    x.line("notsaved")
    assert x.stage == "" and desk.places == ["allPages"]
    x.openFolder("")
    assert desk.opened == [str(desk.tmp / "Book")]


def test_nothing_to_know_is_said_only_when_so(desk):
    b, x = desk.b, desk.x
    e = desk.add("Book", [ch(1, 12, "One", "1")])
    x.open("")
    assert desk.write() == "done" and desk.line("nothing") is None
    all_looked(b, e)
    assert [k["key"] for k in x.lines] == ["nothing", "samples"]
    e.quality_done = False
    b.stateChanged.emit()
    assert desk.line("nothing") is None


def test_the_buttons_of_the_lines(desk):
    b, x = desk.b, desk.x
    desk.add("Book", book(), unread=[9], rescan=[RescanItem(8, "", "blurred")], suggestions=[Suggestion(None, "Index")])
    went = []
    b.workVm.openNeed, b.workVm.openLook = (lambda: went.append("need")), (lambda: went.append("look"))
    b.workVm.showPage = went.append                    # (30 Dec 2026: the page itself, large; it was its chapter)
    for key, does in (("questions", "need"), ("starts", "look"), ("unread", 9)):
        x.open("")
        x.line(key)
        assert went[-1] == does and x.stage == ""
    x.open("")
    x.line("rescan")
    assert desk.places == ["badPages"] and x.stage == ""
    x.open("")
    for i, line in enumerate(x.lines):
        got = x.menu("line", i)
        assert got[0]["text"] == line["button"] if line["button"] else got[0]["id"] == "go"
    texts = {w: [m["text"] for m in x.menu(w, -1)] for w in ("where", "")}
    assert texts["where"] == ["Open the folder", "Another folder", "Beside the book", "", "Output settings"]
    assert texts[""] == ["Export 11 files", "Back to checking", "", "Output settings", "Open the folder"]
    assert x.menu("files", 0)[0]["on"] is False                                    # it is not there yet
    x.menuDo("settings")
    x.menuDo("choose")
    assert desk.places[1:] == ["settings", "folder"] and x.stage == "check"
    x.menuDo("close")
    assert x.stage == ""


# ---- every book that is ready ------------------------------------------------------------------------------------------------
def test_a_run_of_books(desk, slow):
    b, x = desk.b, desk.x
    one = [ch(1, 6, "One", "1"), ch(7, 12, "Two", "2")]
    desk.add("Asks", book(), suggestions=[Suggestion(None, "Index")])
    desk.add("Bad", [ch(1, 12, "Broken", "1")])
    desk.add("Good", copy.deepcopy(one))
    desk.add("Split", copy.deepcopy(one))
    (desk.tmp / "Split").mkdir()
    (desk.tmp / "Split" / "x.txt").write_text("x")
    desk.add("Empty", copy.deepcopy(one))
    for i in range(2):
        b.selectSection(i)
        b.toggleIncluded()
    slow.stop_after, slow.fail = 99, "Broken"
    x.openAll()
    rows = {r["name"]: r for r in x._books_model.rows}
    assert x.stage == "all" and x.head["title"] == "2 books are ready" and x.main["text"] == "Export 2 books"
    assert rows["Good"]["count"] == "2 files" and Path(rows["Good"]["where"]) == desk.tmp / "Good" and rows["Good"]["ok"]
    assert rows["Asks"]["why"] == "It still has questions." and rows["Empty"]["why"] == "Every chapter is left out."
    assert rows["Split"]["why"].startswith("Its files are already there") and not rows["Split"]["ok"]
    assert desk.write() == "allDone"
    rows = x._books_model.rows
    assert [r["name"] for r in rows][:2] == ["Bad", "Good"] and not rows[0]["ok"] and rows[0]["why"].startswith("Could not write")
    assert x.head["title"] == "1 book written" and {r["name"] for r in rows[2:]} == {"Asks", "Split", "Empty"}
    assert there(desk.tmp / "Good") == ["Good - Ch-01 - One.pdf", "Good - Ch-02 - Two.pdf"] and x.lastText == "Last export: 1 book"
    assert x.next["name"] == "Asks"


def test_a_run_stopped(desk, slow):
    b, x = desk.b, desk.x
    for n in ("Aa", "Bb", "Cc"):
        desk.add(n, [ch(1, 6, "One", "1"), ch(7, 12, "Two", "2")])
    x.openAll()
    x.go()
    assert x.stage == "allWriting" and wait_until(lambda: len(slow.at) == 1)
    assert x.progress["text"] == "Book 1 of 3: Aa"
    x.stop()
    assert x.progress["stopping"]
    slow.go.set()
    assert wait_until(lambda: x.stage == "allDone")
    rows = x._books_model.rows
    assert [r["ok"] for r in rows] == [False] * 3 and rows[1]["why"] == rows[2]["why"] == exportwords.NOT_BEGUN
    assert x.head["title"] == "No book was written" and not b._batch_running


def test_no_book_is_ready(desk):
    desk.x.openAll()
    assert desk.x.head["title"] == "No book is ready" and desk.x.main["text"] == "" and not desk.x.main["on"]


# ---- when it is quiet ------------------------------------------------------------------------------------------------------------
def test_nothing_is_worked_out_while_it_is_not_shown(desk, monkeypatch):
    b, x, e = desk.b, desk.x, desk.add("Book", book())
    told = []
    x.told.connect(lambda: told.append(x.stage))
    asked = []
    was = Wired._jobs
    monkeypatch.setattr(Wired, "_jobs", lambda self, *a, **k: asked.append(1) or was(self, *a, **k))
    b.stateChanged.emit()
    b.settingsChanged.emit()
    assert not told and not asked
    x.open("")
    n, m = len(asked), len(told)
    for _ in range(3):
        b.stateChanged.emit()
        b.progressChanged.emit()
    assert len(asked) == n and len(told) == m                                      # nothing differs: nothing is asked or said
    b.workVm.shown = False                                                         # F12
    assert x.stage == "" and x.takes is False
    b.requestExport()
    assert wait_until(lambda: e.exported_to and not b._export_uid)
    assert x.stage == "" and not x.lastUnseen and x.lastText == "Last export: 11 files"      # the old screen says it itself


def test_after_the_end_nothing_is_sent(desk, slow):
    x, _e = desk.x, desk.add("Book", book())
    x.open("")
    x.go()
    assert wait_until(lambda: len(slow.at) == 1)
    told = []
    x.told.connect(lambda: told.append(1))
    x.moved.connect(lambda: told.append(2))
    slow.go.set()
    desk.b.shutdown()
    desk.b.stateChanged.emit()
    desk.b.exportChanged.emit()
    desk.b.exportProgressed.emit()
    wait_until(lambda: False, 0.5)
    assert told == []


def test_the_list_of_names():
    rows, at = file_rows([("a.pdf", "D:/x/a.pdf"), ("MCQs/a.pdf", "D:/x/MCQs/a.pdf"), ("a/p.pdf", "D:/x/a/p.pdf"), ("b.pdf", "D:/x/b.pdf"),
                          ("MCQs/b.pdf", "D:/x/MCQs/b.pdf")], ["MCQs"])
    assert [(r["name"], r["folder"], r["inset"]) for r in rows] == [
        ("a.pdf", False, False), ("a", True, False), ("p.pdf", False, True), ("b.pdf", False, False),
        ("MCQs", True, False), ("a.pdf", False, True), ("b.pdf", False, True)]
    assert at == [0, 5, 2, 3, 6] and rows[4]["path"] == "D:/x/MCQs"


def test_sixty_chapters_are_quick(desk):
    secs = [ch(1, 12, "C0", "1")]
    e = desk.add("Book", secs)
    e.plan.page_count = 600
    e.plan.sections = [ch(1 + 10 * i, 10 + 10 * i, f"Chapter about topic {i}", str(i + 1),
                          subsections=[P(3 + 10 * i + k, 0.0, n) for k, n in enumerate(("MCQs", "Case-Based", "Answers", "Theory"))])
                       for i in range(60)]
    desk.b._refresh_plan()
    t = time.perf_counter()
    desk.x.open("")
    took = time.perf_counter() - t
    assert desk.x.fileCount == 60 + 60 * 5 and took < 2.0, took
    t = time.perf_counter()
    for _ in range(10):
        desk.x._follow()
    assert (time.perf_counter() - t) / 10 < 0.25                                   # (0.05 s when the PC is idle)
