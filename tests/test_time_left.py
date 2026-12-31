"""How long an export still needs (31 Dec 2026): said only when there is something to go by, and in steps."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from splitplus.ui.timeleft import TimeLeft, words  # noqa: E402
from tests.test_export_check import book, desk  # noqa: E402,F401
from tests.test_ui_wiring import own_appdata, qapp  # noqa: E402,F401


def run(speed, total=200.0, step=1.0):
    """[(t, what is said)] of an export of `total` seconds; speed(share of the time) = how fast it goes then."""
    now = [0.0]
    c, out, done = TimeLeft(lambda: now[0]), [], 0.0
    whole = sum(speed(i * step / total) for i in range(int(total / step)))
    while now[0] < total:
        out.append((now[0], c.tell(done / whole)))
        done += speed(now[0] / total)
        now[0] += step
    return out


def test_nothing_is_said_too_early_and_then_it_is_about_right():
    said = run(lambda x: 1.0)
    assert all(t < 8 or s for t, s in said) and not any(s for t, s in said if t < 8)
    assert dict(said)[10.0] == "about 3 minutes left" and dict(said)[140.0] == "about 1 minute left"
    assert dict(said)[170.0] == "less than a minute left" and dict(said)[190.0] == "a few seconds left"


def test_the_words_go_down_and_do_not_jump_about():
    said = [s for _, s in run(lambda x: 1.0 + 0.6 * (int(x * 200) % 2), 600.0) if s]
    steps = [s for i, s in enumerate(said) if not i or said[i - 1] != s]
    assert len(steps) == len(set(steps)) <= 13, steps


def test_a_book_that_grows_slower_is_told_longer():
    """The second half takes three times as long: by then the recent speed counts, not only the whole."""
    said = dict(run(lambda x: 3.0 if x < 0.25 else 1.0, 800.0))
    assert said[400.0].startswith("about") and 5 <= int(said[400.0].split()[1]) <= 10


def test_the_words():
    assert [words(s) for s in (5, 30, 55, 95, 540, 760, 3600, 5500)] == [
        "a few seconds left", "less than a minute left", "about 1 minute left", "about 2 minutes left", "about 9 minutes left",
        "about 15 minutes left", "about 1 hour left", "about 1 hour 30 minutes left"]


def test_nothing_left_or_standing_still():
    now = [0.0]
    c = TimeLeft(lambda: now[0])
    c.tell(0.0)
    now[0] = 30.0
    assert c.tell(0.0) == "" and c.tell(1.0) == ""


def test_it_is_on_the_screens_line(desk):  # noqa: F811
    desk.add("Book", book())
    x = desk.x
    x.open("parts")
    x.go()
    now = [0.0]
    x._run.clock = TimeLeft(lambda: now[0])
    desk.b._export_progress = 0.0
    x._on_progress()
    now[0], desk.b._export_progress = 60.0, 0.5
    x._on_progress()
    assert x.progress["left"] == "about 1 minute left" and x.progress["text"].startswith("Writing file")
    x.stop()
    assert x.progress["left"] == "" and x.progress["stopping"]
