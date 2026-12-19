"""Plain words for the app's own terms (outsider audit #5, 10 Dec 2026).

One place, so the welcome card and the hover texts say the same thing. Shown to
strangers: no COC words, no "he/his" (tests/test_audit_fixes.py checks).
"""
from __future__ import annotations

TERMS: dict[str, str] = {
    "needs": "Questions: the few things Split+ is not sure about. Answer each once; "
             "everything else is already done.",
    "check": "?: Split+ is not sure a chapter starts on this page. Look at its first page once.",
    "fixed": "Auto fixes: page fixes Split+ made by itself (a sideways page turned, a blank page "
             "left out), and what it checked. Each one can be undone.",
    "rescan": "Bad pages: pages that look badly scanned (missing, blurred, cut off), "
              "worth scanning again.",
    "front": "Front matter: the pages before the first chapter (cover, contents). They are not "
             "written unless you tick Front matter too under Output > More.",
    "join": "Join PDFs: several PDF files (a book scanned in parts, or any PDFs) made into one. "
            "Join sets in a folder does every _P1, _P2 set there in one run.",
    "chapterFile": "Cut a chapter file: a chapter PDF Split+ made before, opened again to cut it into "
                   "parts (theory, MCQs, exercises…).",
    "reanalyse": "Find chapters again: look for this book's chapters again from the start. "
                 "Your changes to its plan are dropped.",
}

WORDS: dict[str, str] = {
    # ONE name for each job, used by the ribbon, the bar, the menus and the Questions screen (audit 2.9, T5;
    # renamed in 2.10, his pick "F": plainer words)
    "review": "Review",               # the screen that goes through every chapter or paper, page by page
    "needs": "Questions",             # the list of what Split+ is not sure about
    "next": "Next question",          # jump to the next thing in that list
    "fixed": "Auto fixes",            # what Split+ fixed by itself (undoable)
    "rescan": "Bad pages",            # pages worth scanning again (the saved list keeps its old file name)
    "check": "?",                     # the small amber pill on a chapter row
    "checkTip": "Not sure: please look",
}

WELCOME_STEPS: list[str] = [
    "Add a book: drop a PDF on the window, or Home > Add books. Split+ finds the chapters itself.",
    "Look at Questions: only what Split+ is unsure of. Review (F9) goes through every chapter, its pages large.",
    "Export: one PDF per chapter, or the chapters and their parts, in a folder beside the book. Your book itself is never changed.",
]

# the order the welcome card lists the words in
WELCOME_TERMS: list[str] = ["needs", "check", "fixed", "rescan", "front", "join", "chapterFile"]
