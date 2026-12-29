"""No message shown on the new screens names a place that only the old ones have (29 Dec 2026)."""
import ast
from pathlib import Path

from splitplus.ui.placewords import new_words

UI = Path(__file__).resolve().parent.parent / "splitplus" / "ui"
OLD = ("Review (F9)", "Output > More", "in Chapters")
# what only the old screens say themselves (their own labels, never sent as a message)
OLD_ONLY = {"terms.py", "placewords.py"}


def texts(path):
    """Every piece of text in a file, neighbours joined, what is filled in as "7"."""
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.JoinedStr):
            yield "".join(v.value if isinstance(v, ast.Constant) else "7" for v in n.values)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            yield n.value


def test_every_message_that_names_an_old_place_is_put_in_new_words():
    found = {t for p in UI.glob("*.py") if p.name not in OLD_ONLY for t in texts(p)
             if any(o in t for o in OLD) and not t.lstrip().startswith(('"', "Where ")) and "\n" not in t}
    assert len(found) > 8
    for t in found:
        new = new_words(t)
        assert not any(o in new for o in OLD), (t, new)


def test_other_messages_stay_as_they_are():
    for t in ("Page 4 is turned. Ctrl+Z puts it back.", "Pick a chapter first.", ""):
        assert new_words(t) == t


def test_a_path_is_shown_as_he_knows_it():
    from splitplus.ui.workhome import plain_path
    assert plain_path("no such file: 'C:\\\\Books\\\\a.pdf'") == "no such file: 'C:\\Books\\a.pdf'"
    assert plain_path("C:\\Books\\a.pdf") == "C:\\Books\\a.pdf"
