"""Needs you in plain words (12 Dec 2026): look-alike questions are asked once, as one group
("Does a chapter start on each of these pages?"), each page shown with Yes and No, and one
button answers the whole group. Words only: the answers themselves are the Backend's."""
from __future__ import annotations

import re
from typing import Any

# the groups in the order they are shown; "problem" first (it blocks the export)
GROUPS = ("problem", "start", "missing", "part", "turn", "way", "look", "nopage")

SHORT: list[tuple[re.Pattern[str], str]] = [(re.compile(p), t) for p, t in (
    # a part unlike the rest of its book (finder.ask_unlike)
    (r"this chapter has '(.+)' already, on page (\d+); check", r"This chapter has “\1” already, on page \2."),
    (r"no other chapter has '(.+)'; check", r"No other chapter has “\1”."),
    (r"in the other chapters '(.+)' comes before '(.+)'; check", r"In the other chapters “\1” comes before “\2”."),
    (r"^Only the contents list \(", "The contents list says so, but the page shows no clear heading."),
    (r"^Only the contents list points", "The contents list says so, but the page shows no heading."),
    (r"^Only a heading printed", "It has a heading, but the contents list does not name it here."),
    (r"^Only the book's own bookmark", "A bookmark points here, but the page shows no clear heading."),
    (r"^Only the numbering", "It looks like the papers around it, but nothing else names it."),
    (r"^The bookmark and the contents list point", "The contents list says so, but the page shows no heading."),
    (r"^This section is only (\d+) pages? long", r"It would be only \1 p. long."),
    (r"^The section before it \(page (\d+)\) is only", r"The one before it (p. \1) is very short, so this may be part of it."),
    (r"^It is one of several very short", "Several very short ones in a row: they may be one."),
    (r"^Page (\d+) (?:before|after) it may be", r"It may really start on p. \1."),
    (r"^The section is started on page \d+, a page with no readable words, before its heading on page (\d+)",
     r"This page has no words; the heading is on p. \1."),
    (r"^A large title and a change", "A large title, but no chapter number or name."),
    (r"^A heading suggests", "It has a heading, but nothing else says so."),
    (r"^Page \d+ is named '", "Its heading looks like a part of a chapter."),
    (r"^Its Part comes from very few", "Not sure which Part of the book it belongs to."),
    (r"^starts part-way down page", "It starts part-way down, at the blue line."),
    (r"^An answers heading", "An answers heading straight after a paper."),
    (r"^(?:The page headers change|Some signs of)", "Only weak signs of a new start here."),
    # a possible start the plan does not have
    (r"^The contents list names it \(printed page .*could not be matched to a page of this PDF\.$",
     "The contents list names it, but its page was not found."),
    (r"^The contents list (?:names|gives)", "The contents list names it, but the page does not look like a start."),
    (r"^A (?:paper )?heading \('", "The heading at the top looks like a new start."),
    (r"^The book's bookmark '", "The book has a bookmark here."),
    # a part inside a chapter
    (r"^Split\+ is not sure a new part starts here", "The heading was hard to read."),
    # a page
    (r"^Page is sideways; it probably", "It looks sideways."),
    (r"^Page is sideways, but", "It looks sideways; which way to turn it is not clear."),
    (r"^Page is tilted about (\d+)", r"Tilted about \1°: too much to straighten by itself."),
    (r"^Very faint page", "Very faint: blank, or too light to read."),
    (r"^The page's hidden text and its picture", "Not clear which way up it is."),
    (r"^This page could not be read", "This page could not be read; the file may be damaged."),
)]
OTHER_PAGE = re.compile(r"^Page (\d+) (?:before|after) it may be|^The section is started on page \d+, a page with no "
                        r"readable words, before its heading on page (\d+)")


def short_why(why: str) -> str:
    """The reason in a few plain words; a reason not listed here is shown as it is."""
    for rx, text in SHORT:
        m = rx.search(why or "")
        if m:
            return m.expand(text)
    return why or ""


def other_page(why: str, page: int) -> int:
    """The page next to this one where the chapter may really start (0 = none named)."""
    m = OTHER_PAGE.search(why or "")
    q = int(m.group(1) or m.group(2)) if m else 0
    return q if q and q != page and abs(q - page) <= 3 else 0


def group_of(row: dict[str, Any], problem: bool) -> str:
    if problem:
        return "problem"
    if row["kind"] == "page":
        return "turn" if row["turn"] else "way" if row["why"].startswith("Page is sideways") else "look"
    if row["kind"] == "suggestion" and not row["page"]:
        return "nopage"
    return {"section": "start", "suggestion": "missing", "part": "part"}[row["kind"]]


def words(key: str, n: int, noun: str) -> dict[str, str]:
    """The group's question, what each answer does, and its buttons. `noun`: chapter / paper.
    all_yes: the one button says Yes for every page (else it says No)."""
    one = n == 1
    if key == "start":
        return {"question": f"Does a new {noun} start on this page?" if one
                else f"Does a new {noun} start on each of these pages?",
                "help": "Yes: it gets its own file. No: it joins the one before it.",
                "yes": "Yes", "no": "No", "all": f"Yes to all {n}", "allYes": "1"}
    if key == "missing":
        return {"question": f"Is a {noun} missing here?" if one else f"Are these {noun}s missing from the list?",
                "help": f"Yes: a new {noun} starts on that page. No: nothing changes.",
                "yes": "Yes, add it", "no": "No", "all": f"No to all {n}", "allYes": ""}
    if key == "part":
        return {"question": "Does a new part start on this page?" if one
                else "Does a new part start on each of these pages?",
                "help": "Yes: the part gets its own file. No: its pages stay with the part before.",
                "yes": "Yes", "no": "No", "all": f"Yes to all {n}", "allYes": "1"}
    if key == "turn":
        return {"question": "Is this page the right way up now?" if one else "Are these pages the right way up now?",
                "help": "Shown turned, the way Split+ would save them." if not one
                else "Shown turned, the way Split+ would save it.",
                "yes": "Yes, turn it", "no": "No, leave it", "all": f"Yes, turn all {n}", "allYes": "1"}
    if key == "nopage":
        return {"question": f"The contents list names a {noun} that was not found in the pages",
                "help": "If it is in the book: Chapters > Split in two, at its first page. If not, press OK.",
                "yes": "", "no": "OK", "all": f"OK, all {n}", "allYes": ""}
    if key == "way":
        return {"question": "Which way should this page turn?" if one else "Which way should these pages turn?",
                "help": "The lines run up the page instead of across it.",
                "yes": "", "no": "Leave it", "all": f"Leave all {n}", "allYes": ""}
    if key == "look":
        return {"question": "Is this page all right?" if one else "Are these pages all right?",
                "help": "Nothing is changed. A bad page is under Bad pages too.",
                "yes": "", "no": "OK", "all": f"OK, all {n}", "allYes": ""}
    return {"question": "Some pages are in no file" if not one else "Something stops the export",
            "help": "Move the first or last page of a chapter to take them in.",
            "yes": "", "no": "", "all": "", "allYes": ""}
