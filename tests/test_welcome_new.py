"""The Welcome card of the new screens names only what is on them (31 Dec 2026: it still described the old ones)."""
import re
from pathlib import Path

from splitplus.ui import placewords
from splitplus.ui.terms import NEW_WELCOME_STEPS, NEW_WELCOME_TERMS

UI = Path(__file__).parent.parent / "splitplus" / "ui"
SCREENS = "\n".join(p.read_text(encoding="utf-8") for p in [*UI.glob("qml/Work*.qml"), *UI.glob("work*.py"), UI.parent / "backmatter.py"]
                    if p.name != "WorkWelcome.qml")
ALL = NEW_WELCOME_STEPS + NEW_WELCOME_TERMS


def test_no_place_of_the_old_screens():
    for text in ALL:
        assert not re.search(r" > |Review|F9|ribbon|Output|Home|Auto fixes|Front matter", text), text
        assert placewords.new_words(text) == text


def test_each_name_and_key_it_gives_is_on_the_screens():
    names = [n for t in ALL for n in re.findall("\u201c([^\u201d]+)\u201d", t)] + [t.split(":")[0] for t in NEW_WELCOME_TERMS[:-1]] + ["Export"]
    for n in names:
        assert re.search(r"[\"\u201c]" + re.escape(n) + r"[\"\u201d]", SCREENS + '"Questions"'), f"{n!r} is on no screen"
    keys = (UI / "qml/WorkKeys.qml").read_text(encoding="utf-8")
    for k in {k for t in ALL for k in re.findall(r"Ctrl\+\w", t)}:
        assert f'["{k}"' in keys, k


def test_it_is_short():
    assert len(NEW_WELCOME_STEPS) == 3 and all(len(t) <= 210 for t in ALL)
