"""Every sentence of the export check, the "already there" box, Finished and "every ready book" (exportvm.py).

Plain functions, no Qt. The new screen has no ribbon, so nothing here names a place of the old one
(tests/test_export_words.py looks at every sentence).
"""
from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence

from splitplus.ui import batchwords

MOST = 8              # page numbers named in one line
ITEMS = 6             # things named in "Not saved"

BLOCKED = "This book cannot be exported yet."
PARTS_BLOCKED = "The parts cannot be written."
SAMPLES = "Sample pages were compared with the book: all the same"
NO_PART_FILE = "no part has a file of its own"
NOTHING = "Nothing. Every page and every start was checked."
NO_CHAPTERS = "The chapters of this book are not found yet."
ADD_BOOK = "Add another book"
TRY_AGAIN = "Try again"

# what stands in the way of an export, by condition (never by the text of today's blocker)
NO_PLAN, RUNNING, NOTHING_TICKED, FRONT_ONLY, PROBLEM, MOVES, NO_LINES, ALL_OUT, FOLDER, PATH_LONG, REFUSED = (
    "noplan", "running", "nothing", "front", "problem", "moves", "nolines", "allout", "folder", "long", "refused")


def count(n: int, word: str, many: str = "") -> str:
    return f"{n} {word if n == 1 else many or word + 's'}"


def files(n: int) -> str:
    return count(n, "file")


def listed(items: Sequence[object], most: int = MOST) -> str:
    """"3", "3 and 5", "3, 5 and 9", or the first `most` "and n more"."""
    said = [str(x) for x in items]
    if len(said) > most:
        return ", ".join(said[:most]) + f" and {len(said) - most} more"
    return said[0] if len(said) == 1 else ", ".join(said[:-1]) + " and " + said[-1] if said else ""


def pages(numbers: Sequence[int], most: int = MOST) -> str:
    """"page 3", "pages 3, 5 and 9"."""
    return f"page {numbers[0]}" if len(numbers) == 1 else f"pages {listed(numbers, most)}"


def cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def sentence(text: str) -> str:
    """A reason of the program's own as a sentence: a capital first, a full stop last."""
    text = cap(text.strip())
    return text if not text or text[-1] in ".!?" else text + "."


# ---- the check ---------------------------------------------------------------
def head(checked: bool) -> str:
    return "Everything is checked" if checked else "Not everything is checked yet"


def blocker(cond: str, detail: str = "") -> tuple[str, str]:
    """(why the book cannot be exported, the words of the button that helps or ""). `detail` = the
    book being written, the plan's or the exporter's own reason, or the folder."""
    return {
        NO_PLAN: (NO_CHAPTERS, ""),
        RUNNING: (f"“{detail}” is being written. This book can follow when it is done.", ""),
        NOTHING_TICKED: ("Every chapter is left out.", "All chapters"),
        FRONT_ONLY: ("Only front pages are left, and they are not saved.", "Save them too"),
        PROBLEM: (sentence(detail), "Answer them"),
        MOVES: (sentence(detail), "All pages"),
        NO_LINES: ("This file is one chapter. Say where each of its parts begins first (P). The file itself "
                   "is never changed.", ""),
        ALL_OUT: ("Every part of this chapter file is left out, so there is nothing to write.", ""),
        FOLDER: (f"The folder cannot be reached: {detail}", "Another folder"),
        PATH_LONG: ("The path of this folder is too long for the names of these files. Choose a folder with a "
                    "shorter path.", "Another folder"),
        REFUSED: (sentence(detail), ""),
    }[cond]


def kinds(chapters: int = 0, papers: int = 0, schemes: int = 0, others: int = 0, front: int = 0, *,
          combined: bool = False) -> str:
    """"16 chapters", "8 papers, 8 marking schemes", "16 chapters, 2 more at the end"."""
    said = [count(chapters, "chapter")] if chapters else []
    if papers:
        said.append(f"{count(papers, 'paper')}" + ((", each with its marking scheme" if papers > 1 else
                                                    " with its marking scheme") if combined else ""))
    if schemes:
        said.append(count(schemes, "marking scheme"))
    if others:
        said.append(count(others, "appendix", "appendices"))
    if front:
        said.append("the front pages")
    return ", ".join(said)


def tails(chapters: str, parts: int, out: int, *, twice: bool, bookmarks: bool, looking: bool) -> tuple[str, str]:
    """The words behind "Chapters and parts" and "Chapters only"."""
    only = "parts stay as bookmarks inside" if bookmarks else "parts are not marked"
    if looking:
        return "still being found", only
    if not parts:
        return ("every part is left out" if out else "no parts were found in this book"), \
            only if out else chapters
    said = f"{chapters} and {count(parts, 'part')}"
    if twice:
        said += ", each part in two folders"
    if out:
        said += f", {out} left out"
    return said, only


PICK_NOTHING = "Tick a part or a chapter first."
PICK_NONE = "this book has no chapters to pick from"
PICK_OWN = "single parts or chapters, in a folder of their own"


def where_note(cond: str, path: str = "") -> str:
    return {"ask": "Files of this book are already there. You are asked what to do with them.",
            "keep": "Files are already there, so these go to a new folder beside it.",
            "replace": "Files with the same names are written over.",
            "other": "That folder holds another book, so these go to a new folder beside it.",
            "unreachable": f"The folder cannot be reached: {path}"}.get(cond, "")


QUALITY = {"lossless": "same as the book", "high_crisp": "high", "balanced": "balanced",
           "grayscale": "shades of grey", "mobile_compact": "small, for phones"}


def foot(preset: str, bookmarks: bool, index: bool, max_mb: float, much_smaller: bool = False) -> str:
    said = [f"Quality: {QUALITY.get(preset, preset)}.", f"Bookmarks: {'on' if bookmarks else 'off'}."]
    if much_smaller:
        said.append("Pictures are made smaller.")
    if index:
        said.append("Index file: on.")
    if max_mb:
        said.append(f"A file over {max_mb:g} MB is written in pieces.")
    return " ".join(said)


def running(what: str, percent: int = 0) -> str:
    return {"checks": f"Page checks are still running ({percent}%). Their fixes would be left out.",
            "parts": "The parts are still being found. They would be left out.",
            "turns": "Parts on pages just turned are being looked for again. Their cuts may be wrong."}[what]


def failed(what: str) -> str:
    return {"checks": "The page checks did not finish, so bad pages may be unmarked. “Find chapters again” (F5) "
                      "tries once more.",
            "parts": "The parts could not be looked for. “Find chapters again” (F5) tries once more."}[what]


def questions(n: int, after: bool = False) -> str:
    if not n:
        return "No questions are open"
    return f"{count(n, 'question')} {'left' if after else 'still'} open"


def starts(left: int, seen: int, in_question: int) -> str:
    """`left` not looked at, `seen` looked at, `in_question` still a question (counted there)."""
    if left:
        return f"{count(left, 'start')} not looked at"
    if in_question:
        return f"{'The other start is' if seen == 1 else f'The other {seen} starts are'} looked at" if seen else ""
    return "The one start is looked at" if seen == 1 else f"All {seen} starts looked at" if seen else ""


def unread(numbers: Sequence[int], place: str = "", saved: bool = True, after: bool = False) -> tuple[str, str]:
    """(bold, the rest) about pages that could not be read; `place` = "chapter 13" of a single one."""
    if not numbers:
        return "", "Every page could be read"
    one = len(numbers) == 1
    bold = f"{cap(pages(numbers))} could not be read."
    if not saved:
        rest = "It is not saved." if one else "They are not saved."
    elif one:
        rest = "It is saved as it is in the book" + (f", in {place}." if place else ".")
    else:
        rest = "They are saved as they are in the book."
    if after and saved:
        rest += f" Scan {'it' if one else 'them'} again if you need the words."
    return bold, rest


def rescan(numbers: Sequence[int], scans_only: bool) -> str:
    n, more = len(numbers), len(numbers) - MOST
    return (count(n, "page") + " better scanned again" if scans_only else count(n, "bad page")) + ": " \
        + ", ".join(map(str, numbers[:MOST])) + (f" and {more} more" if more > 0 else "")


def span(a: int, b: int) -> str:
    return f"page {a}" if a == b else f"pages {a} to {b}"


def part_out(name: str, chapter: str) -> str:
    return f"the part “{name}” of {chapter}" if name else f"a part of {chapter}"


def not_saved(items: Sequence[str]) -> tuple[str, str]:
    """(the line, everything for its tip when the line does not hold it all)."""
    if not items:
        return "", ""
    more = len(items) - ITEMS
    whole = "Not saved: " + "; ".join(items)
    return ("Not saved: " + "; ".join(items[:ITEMS]) + f" and {more} more", whole) if more > 0 else (whole, "")


def out_pages(by_hand: Sequence[int], blank: Sequence[int]) -> list[str]:
    return ([pages(by_hand)] if by_hand else []) + ([f"blank {pages(blank)}"] if blank else [])


def export_words(n: int) -> str:
    return f"Export {files(n)}" if n else "Export"


# ---- writing -----------------------------------------------------------------
def writing(n: int, total: int) -> str:
    return f"Writing file {n} of {total}" if total else "Writing"


def writing_book(n: int, total: int, name: str) -> str:
    return f"Book {n} of {total}: {name}"


STOPPING = "Stopping…"


# ---- the files are already there ---------------------------------------------
def existing(facts: dict) -> str:
    """The one question today's box asks, letter for letter as in 2.19.0, from the facts
    (Backend._existing_facts): what Replace writes over and takes away, and what is missing."""
    def some(paths: Collection) -> str:
        paths = list(paths)
        shown = "\n".join("• " + f.name for f in paths[:4])
        return shown + (f"\n…and {len(paths) - 4} more" if len(paths) > 4 else "")
    whole = facts["whole"]
    text = [f"{'The parts of this chapter file' if whole else 'This book'} already {'have' if whole else 'has'} "
            f"files in {facts['folder']}.",
            "Keep both: the new files go to a new folder beside it."]
    if not facts["listed"]:
        text.append("Replace: files with the same names as the new ones are overwritten, and the last "
                    "export's files this one does not write again are removed.")
        return "\n\n".join(text)
    over, mine, gone, missing = facts["over"], facts["changed"], facts["gone"], facts["missing"]
    if over:
        text.append(f"Replace: {files(len(over))} {'is' if len(over) == 1 else 'are'} overwritten:\n{some(over)}")
    else:
        text.append("Replace: no file is overwritten.")
    if mine:
        text.append(f"You changed {files(len(mine))} there since the last export (your own notes?). Replace loses "
                    f"those changes; Keep both leaves them:\n{some(mine)}")
    if gone:
        one = len(gone) == 1
        text.append(f"{count(len(gone), 'old file')} from the last export {'is' if one else 'are'} removed (this "
                    f"export does not write {'it' if one else 'them'} again):\n{some(gone)}")
    if missing:
        text.append(f"{files(len(missing))} of this export {'is' if len(missing) == 1 else 'are'} not there:\n"
                    f"{some(missing)}")
        if facts["why"]:
            text[-1] += f"\nThey cannot be written alone: {facts['why']}."
    return "\n\n".join(text)


# ---- after the export ----------------------------------------------------------
def result(status: str, n: int, chapters: str, parts: int, book: str) -> tuple[str, str]:
    """(headline, the quiet line under it); status "done" | "cancelled" | "failed"."""
    if status == "cancelled":
        return "Export stopped", book
    if status != "done":
        return "Export did not finish", book
    said = " and ".join(x for x in (chapters, count(parts, "part") if parts else "") if x)
    return f"{files(n)} written", f"{said} of {book}" if said else book


def result_notes(*, removed: int = 0, kept: int = 0, only_missing: bool = False, note: str = "") -> list[str]:
    out = []
    if removed:
        out.append(f"{count(removed, 'old file')} of the last export {'was' if removed == 1 else 'were'} removed.")
    if kept:
        was = "was" if kept == 1 else "were"
        out.append(f"{files(kept)} {was} there already and {was} kept." if only_missing else
                   f"{count(kept, 'older file')} {'is' if kept == 1 else 'are'} still in the folder.")
    if note:
        out.append(note)
    return out


def stopped_notes(status: str, reason: str, n: int) -> list[str]:
    """Why it did not finish, in full, and what is in the folder now."""
    out = [reason] if status != "cancelled" and reason else []
    if n:
        one = n == 1
        out.append(f"{files(n)} {'was' if one else 'were'} written before it stopped. {'It stays' if one else 'They stay'} "
                   "in the folder.")
    else:
        out.append("No file was written.")
    return out


def last_text(status: str, n: int, book_count: int = 0) -> str:
    if book_count:
        return f"Last export: {count(book_count, 'book')}"
    return f"Last export: {files(n)}" if status == "done" else \
        "Last export: stopped" if status == "cancelled" else "Last export: not finished"


def notice(status: str, n: int, book: str) -> str:
    """An export that ended while another place was on the screen."""
    if status == "done":
        return f"“{book}” is written: {files(n)}."
    return f"The export of “{book}” " + ("was stopped." if status == "cancelled" else "did not finish.")


def notice_all(done: int, bad: int) -> str:
    return f"{count(done, 'book')} written" + (f", {bad} not finished." if bad else ".")


# ---- every book that is ready ----------------------------------------------------
def ready(n: int) -> str:
    return f"{count(n, 'book')} {'is' if n == 1 else 'are'} ready" if n else "No book is ready"


def export_books(n: int) -> str:
    return f"Export {count(n, 'book')}" if n else ""


def books_written(n: int) -> str:
    return f"{count(n, 'book')} written" if n else "No book was written"


LEFT_OUT = {
    batchwords.SPLIT: "Its files are already there. Export it by itself: then you are asked what to do with them.",
    batchwords.CHANGED: "You changed files in its folder since the last export. Export it by itself.",
    batchwords.LEARNED: "Its starts were learned from other books. Open it once to look at them.",
    batchwords.QUESTIONS: "It still has questions.",
    batchwords.READING: "It is still being read or checked.",
    batchwords.STOPPED: "It was not read to the end. “Find chapters again” (F5) reads it once more.",
    batchwords.HELD: "It may be in the list or written already. Say in the list of books whether to add it.",
}
NOT_BEGUN = "Stopped before this book was begun."
CHANGED_MEANWHILE = "It was changed meanwhile and now has questions."


def left_out(code: str, detail: str = "") -> str:
    """Why a book is not among those written; `detail` = the reason itself when it is blocked."""
    return LEFT_OUT[code] if code in LEFT_OUT else sentence(detail) or BLOCKED


def all_sentences() -> Iterable[str]:
    """Every fixed sentence, for the test that no word here is one the new screen cannot use."""
    yield from (BLOCKED, PARTS_BLOCKED, SAMPLES, NO_PART_FILE, NOTHING, NO_CHAPTERS, STOPPING, NOT_BEGUN, CHANGED_MEANWHILE)
    yield from LEFT_OUT.values()
    for cond in (NO_PLAN, RUNNING, NOTHING_TICKED, FRONT_ONLY, PROBLEM, MOVES, NO_LINES, ALL_OUT, FOLDER, PATH_LONG, REFUSED):
        yield from blocker(cond, "ABC")
    for cond in ("ask", "keep", "replace", "other", "unreachable"):
        yield where_note(cond, "D:\\ABC")
    for what in ("checks", "parts", "turns"):
        yield running(what, 62)
    yield from (failed("checks"), failed("parts"))
