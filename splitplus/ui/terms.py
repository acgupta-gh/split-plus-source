"""Plain words for the app's own terms (outsider audit #5, 10 Dec 2026).

One place, so the welcome card and the hover texts say the same thing. Shown to
strangers: no COC words, no "he/his" (tests/test_audit_fixes.py checks).
"""
from __future__ import annotations

TERMS: dict[str, str] = {
    "needs": "Needs you: the few things Split+ is not sure about. Answer each once; "
             "everything else is already done.",
    "check": "check: Split+ is not sure a chapter starts on this page. Look at its first page once.",
    "fixed": "Fixed for you: page fixes Split+ made by itself (a sideways page turned, a blank page "
             "left out), and what it checked. Each one can be undone.",
    "rescan": "Rescan list: pages that look badly scanned (missing, blurred, cut off), "
              "worth scanning again.",
    "front": "Front matter: the pages before the first chapter (cover, contents). They are not "
             "written unless you tick Front matter too on the Output tab.",
    "join": "Join PDFs: several PDF files (a book scanned in parts, or any PDFs) made into one. "
            "Join sets in a folder does every _P1, _P2 set there in one run.",
    "chapterFile": "Chapter file: a chapter PDF Split+ made before, opened again to cut it into "
                   "parts (theory, MCQs, exercises…).",
    "reanalyse": "Re-analyse: find this book's chapters again from the start. "
                 "Your changes to its plan are dropped.",
}

WORDS: dict[str, str] = {
    # ONE name for each job, used by the ribbon, the bar, the menus and the Needs you screen (audit 2.9, T5)
    "review": "Review",               # the screen that goes through every chapter or paper, page by page
    "needs": "Needs you",             # the list of what Split+ is not sure about
    "next": "Next in Needs you",      # jump to the next thing in that list
}

WELCOME_STEPS: list[str] = [
    "Add a book: drop a PDF on the window, or Home > Add books. Split+ finds the chapters itself.",
    "Look at Needs you: only what Split+ is unsure of. Review (F9) goes through every chapter, its pages large.",
    "Export: one PDF per chapter, or the chapters and their parts, in a folder beside the book. Your book itself is never changed.",
]

# the order the welcome card lists the words in
WELCOME_TERMS: list[str] = ["needs", "check", "fixed", "rescan", "front", "join", "chapterFile"]
