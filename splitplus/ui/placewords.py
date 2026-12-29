"""Messages that name a place of the old screens, in the words of the new ones (29 Dec 2026).

The messages are made in many files and read by the old screens too, so they stay as they are; the new working
screen passes each through here before it shows it. tests/test_place_words.py reads every message in the sources
and fails when one still names an old place."""
from __future__ import annotations

# (longest first: a line may contain a shorter one)
_WORDS = (
    ("To cut it into parts, use Review (F9).", "Press P where a part begins."),
    ("In Review (F9) you can click where", "Press P where"),
    ("in Review (F9) you can click where", "press P where"),
    ("check it in Review (F9)", "open it to check it"),
    ("check them in Review (F9)", "open them to check them"),
    ("to fix its place, move it in Review (F9)", "to fix its place, open the part and move it"),
    ("Move that line to a white gap in Review (F9) first", "Open the part and move that line to a white gap first"),
    ("or take it out, in Review (F9) first", "or take the part out first"),
    ("in Review (F9)", "on its page"),
    ("(tick Front matter too under Output > More)", "(tick “Front pages too” in the settings)"),
    ("unless you tick Front matter too under Output > More", "unless you tick “Front pages too” in the settings"),
    ("(Output > More)", "(in the settings)"),
    ("under Output > More", "in the settings"),
    ("Output > More", "the settings"),
    ("Pick the one to join in Chapters.", "Pick the one to join in the list."),
    ("in Chapters (F2)", "with F2"),
)


def new_words(text: str) -> str:
    for old, new in _WORDS:
        text = text.replace(old, new)
    return text
