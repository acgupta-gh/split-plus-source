"""What "Export all ready" and a finished export say (25 Dec 2026).

Before, a run with nothing to do always said that each book still had questions or was being
read, also when all were already split; and what an export had to say about its files (its
warnings, a new folder and why, parts left out) was lost in a run, and cut to the first in a
single export.

Plain functions (no Qt).
"""
from __future__ import annotations

from collections.abc import Iterable

# why a book is not in the run: (in brackets behind its name, in the sentence when nothing is left to do)
SPLIT = "split"
CHANGED = "changed"
LEARNED = "learned"
QUESTIONS = "questions"
READING = "reading"
STOPPED = "stopped"
HELD = "held"
BLOCKED = "blocked"
SHORT = {SPLIT: "already split here", CHANGED: "you changed files there: export it by itself",
         LEARNED: "starts learned from other books: open it once to check", QUESTIONS: "still has questions",
         READING: "not ready yet", STOPPED: "not ready yet", HELD: "not ready yet"}
NAMES = 3


def _names(names: list[str]) -> str:
    more = len(names) - NAMES
    return ", ".join(names[:NAMES]) + (f" and {more} more" if more > 0 else "")


def skipped_text(name: str, why: str, detail: str = "") -> str:
    """One skipped book, as the summary of a run lists it."""
    return f"{name} ({detail.rstrip('.') if why == BLOCKED else SHORT[why]})"


def nothing_to_do(skipped: Iterable[tuple[str, str, str]]) -> str:
    """Why no book is exported: (name, why, detail) of every book, grouped by reason."""
    groups: dict[tuple[str, str], list[str]] = {}
    for name, why, detail in skipped:
        groups.setdefault((why, detail if why == BLOCKED else ""), []).append(name)
    if not groups:
        return "There is no book in the list to export."
    said = []
    for key in sorted(groups, key=lambda k: list(SHORT).index(k[0]) if k[0] in SHORT else len(SHORT)):
        why, detail = key
        names, one = groups[key], len(groups[key]) == 1
        who = f"{len(names)} book{'' if one else 's'}"
        text = {
            SPLIT: f"{who} already split ({_names(names)}): export {'it' if one else 'each'} by itself, or set "
                   "“Already split” on the Output tab to Keep both or Replace.",
            CHANGED: f"{who} with files you changed since the last export ({_names(names)}): export "
                     f"{'it' if one else 'each'} by itself.",
            LEARNED: f"{who} with starts learned from other books ({_names(names)}): open {'it' if one else 'each'} "
                     "once to check.",
            QUESTIONS: f"{who} still {'has' if one else 'have'} questions ({_names(names)}).",
            READING: f"{who} still being read or checked ({_names(names)}).",
            STOPPED: f"{who} not read to the end ({_names(names)}): use “Find chapters again”.",
            HELD: f"{who} may be in the list or split already ({_names(names)}): say in the list whether to add "
                  f"{'it' if one else 'each'}.",
            BLOCKED: f"{_names(names)}: {detail}",
        }[why]
        said.append(text)
    return "Nothing to export. " + " ".join(said)


def notes_of(result: object, export_note: str) -> list[str]:
    """Everything a finished export has to say beside its count of files."""
    left = int(getattr(result, "left_out", 0) or 0)
    return ([f"{left} part{'' if left == 1 else 's'} left out."] if left else []) \
        + ([export_note] if export_note else []) + list(getattr(result, "warnings", None) or [])


def with_warnings(text: str, warnings: list[str]) -> str:
    """A single export's words: one warning in the line as before, several each on a line of its own
    (the window then shows a box that stays, not a notice that goes: Main.qml)."""
    if not warnings:
        return text
    if len(warnings) == 1:
        return f"{text} Note: {warnings[0]}"
    return f"{text}\n\n{len(warnings)} notes:\n" + "\n".join(f"• {w}" for w in warnings)


def summary(done: list[str], failed: list[str], skipped: list[str], notes: list[tuple[str, str]]) -> str:
    """The one summary of a run; `notes` = (book, what its export had to say)."""
    lines = [f"{len(done)} book{'' if len(done) == 1 else 's'} exported" + (": " + ", ".join(done) if done else "") + "."]
    if failed:
        lines.append("Did not finish: " + "; ".join(failed) + ".")
    if skipped:
        lines.append("Skipped: " + ", ".join(skipped) + ".")
    text = " ".join(lines)
    return text + "\n\nNotes:\n" + "\n".join(f"• {name}: {what}" for name, what in notes) if notes else text


__all__ = ["SPLIT", "CHANGED", "LEARNED", "QUESTIONS", "READING", "STOPPED", "HELD", "BLOCKED", "skipped_text",
           "nothing_to_do", "notes_of", "with_warnings", "summary"]
