"""The sentences of the new screen's export (splitplus/ui/exportwords.py): one, two and many of everything,
"and n more", and no word there that only the old screen, or only its first user, would understand."""
import re
from pathlib import Path

import pytest

from splitplus.ui import batchwords, exportwords as W


def facts(**kw):
    return {"uid": 1, "folder": "D:\\ABC", "whole": False, "listed": True, "over": [], "changed": [], "gone": [],
            "missing": [], "why": "", **kw}


@pytest.mark.parametrize("n, bold, rest", [
    (1, "Page 1 could not be read.", "It is saved as it is in the book, in chapter 13."),
    (2, "Pages 1 and 2 could not be read.", "They are saved as they are in the book."),
    (9, "Pages 1, 2, 3, 4, 5, 6, 7, 8 and 1 more could not be read.", "They are saved as they are in the book.")])
def test_unread_pages(n, bold, rest):
    pages = list(range(1, n + 1))
    assert W.unread(pages, "chapter 13" if n == 1 else "") == (bold, rest)
    after = W.unread(pages, "", after=True)[1]
    assert after.endswith(f"Scan {'it' if n == 1 else 'them'} again if you need the words.")
    assert "saved as" not in W.unread(pages, "", saved=False)[1]


def test_nothing_unread():
    assert W.unread([]) == ("", "Every page could be read")


def test_counts():
    assert (W.questions(0), W.questions(1), W.questions(8)) == \
        ("No questions are open", "1 question still open", "8 questions still open")
    assert W.questions(1, after=True) == "1 question left open"
    assert W.starts(11, 5, 0) == "11 starts not looked at" and W.starts(1, 0, 3) == "1 start not looked at"
    assert W.starts(0, 16, 0) == "All 16 starts looked at" and W.starts(0, 1, 0) == "The one start is looked at"
    assert W.starts(0, 13, 3) == "The other 13 starts are looked at" and W.starts(0, 1, 3) == "The other start is looked at"
    assert W.starts(0, 0, 3) == "" and W.starts(0, 0, 0) == ""
    assert W.rescan([88, 150], True) == "2 pages better scanned again: 88, 150"
    assert W.rescan([88], True) == "1 page better scanned again: 88" and W.rescan([3, 4], False) == "2 bad pages: 3, 4"
    assert W.rescan(list(range(1, 12)), True).endswith("1, 2, 3, 4, 5, 6, 7, 8 and 3 more")
    assert W.export_words(1) == "Export 1 file" and W.export_words(101) == "Export 101 files"
    assert W.ready(0) == "No book is ready" and W.ready(1) == "1 book is ready" and W.ready(3) == "3 books are ready"


def test_the_cards():
    both, only = W.tails("16 chapters", 85, 0, twice=False, bookmarks=True, looking=False)
    assert (both, only) == ("16 chapters and 85 parts", "parts stay as bookmarks inside")
    assert W.tails("16 chapters", 85, 2, twice=True, bookmarks=False, looking=False) == \
        ("16 chapters and 85 parts, each part in two folders, 2 left out", "parts are not marked")
    assert W.tails("2 chapters", 0, 0, twice=False, bookmarks=True, looking=False)[0] == "no parts were found in this book"
    assert W.tails("2 chapters", 0, 3, twice=False, bookmarks=True, looking=False)[0] == "every part is left out"
    assert W.tails("2 chapters", 0, 0, twice=False, bookmarks=True, looking=True)[0] == "still being found"
    assert W.kinds(papers=8, schemes=8) == "8 papers, 8 marking schemes"
    assert W.kinds(papers=8, combined=True) == "8 papers, each with its marking scheme"
    assert W.kinds(papers=1, combined=True) == "1 paper with its marking scheme"
    assert W.kinds(chapters=1, others=2, front=1) == "1 chapter, 2 appendices, the front pages"


def test_not_saved():
    assert W.not_saved([]) == ("", "")
    items = ["front pages 1 to 12", "“Index”", W.part_out("Answers", "chapter 3"), *W.out_pages([40], [4, 12])]
    assert W.not_saved(items) == ("Not saved: front pages 1 to 12; “Index”; the part “Answers” of chapter 3; page 40; "
                                  "blank pages 4 and 12", "")
    text, tip = W.not_saved([f"“{i}”" for i in range(9)])
    assert text.endswith("“5” and 3 more") and "“8”" not in text and tip.endswith("“7”; “8”")
    assert W.span(4, 4) == "page 4"


def test_the_foot():
    assert W.foot("lossless", True, False, 0) == "Quality: same as the book. Bookmarks: on."
    assert W.foot("balanced", False, True, 25.0, True) == ("Quality: balanced. Bookmarks: off. Pictures are made smaller. "
                                                           "Index file: on. A file over 25 MB is written in pieces.")
    from splitplus.export import Preset
    assert set(W.QUALITY) == {p.value for p in Preset}          # a new quality gets its word


def test_after_the_export():
    assert W.result("done", 101, "16 chapters", 85, "ABC") == ("101 files written", "16 chapters and 85 parts of ABC")
    assert W.result("done", 1, "", 1, "ABC") == ("1 file written", "1 part of ABC")
    assert W.result("cancelled", 3, "", 0, "ABC")[0] == "Export stopped"
    assert W.result("failed", 3, "", 0, "ABC")[0] == "Export did not finish"
    assert W.result_notes(removed=3, kept=97, only_missing=True, note="They went elsewhere.") == [
        "3 old files of the last export were removed.", "97 files were there already and were kept.", "They went elsewhere."]
    assert W.stopped_notes("failed", "The disk is full.", 17) == [
        "The disk is full.", "17 files were written before it stopped. They stay in the folder."]
    assert W.stopped_notes("cancelled", "Export cancelled. 0 finished", 0) == ["No file was written."]
    assert W.stopped_notes("cancelled", "", 1) == ["1 file was written before it stopped. It stays in the folder."]


def test_why_a_book_is_left_out():
    for code in (*batchwords.SHORT, batchwords.BLOCKED):
        assert W.left_out(code, "something is wrong").endswith("."), code
    assert W.left_out(batchwords.BLOCKED, "something is wrong") == "Something is wrong."


def test_the_question_of_today():
    p = [Path(f"{i}.pdf") for i in range(6)]
    text = W.existing(facts(over=p, changed=p[:1], gone=p[:2], missing=p[:1], why="reason"))
    assert text.split("\n\n") == [
        "This book already has files in D:\\ABC.", "Keep both: the new files go to a new folder beside it.",
        "Replace: 6 files are overwritten:\n• 0.pdf\n• 1.pdf\n• 2.pdf\n• 3.pdf\n…and 2 more",
        "You changed 1 file there since the last export (your own notes?). Replace loses those changes; Keep both leaves "
        "them:\n• 0.pdf",
        "2 old files from the last export are removed (this export does not write them again):\n• 0.pdf\n• 1.pdf",
        "1 file of this export is not there:\n• 0.pdf\nThey cannot be written alone: reason."]
    assert "Replace: no file is overwritten." in W.existing(facts())
    assert W.existing(facts(whole=True, listed=False)).startswith("The parts of this chapter file already have files in")


def test_no_word_a_stranger_or_the_new_screen_does_not_know():
    said = [x for x in W.all_sentences() if x]           # (a blocker without a button has no words for one)
    assert len(said) > 30
    source = Path(W.__file__).read_text(encoding="utf-8")
    code = re.sub(r'""".*?"""|#[^\n]*', "", source, flags=re.S)           # the words, not the notes about them
    for text in [*said, code]:
        assert not re.search(r"\b(his|him|COC|he|she)\b", text), text
        assert not re.search(r"Output tab|Output >|> More|\bMore menu\b|\bF9\b|ribbon|Questions screen", text), text
    for text in said:
        assert "—" not in text and "  " not in text, text


def test_every_blocker_says_something_whole():
    for cond in (W.NO_PLAN, W.RUNNING, W.NOTHING_TICKED, W.FRONT_ONLY, W.PROBLEM, W.MOVES, W.NO_LINES, W.ALL_OUT, W.PATH_LONG, W.REFUSED):
        why, _button = W.blocker(cond, "a reason")
        assert why[0].isupper() or why[0] == "“", why
        assert why.endswith("."), why
