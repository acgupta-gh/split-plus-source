"""Outsider audit fixes (c), 10 Dec 2026: a welcome card, plain words for the app's own
terms, Help > Report a problem (his pick: the releases repo's Issues page). Plus a fault
found on the way: Re-analyse threw away changes not exported yet without asking
("EVERY SCREEN, EVERY TIME" rule 5).

Window tests run off-screen; this file is named to run AFTER test_ui_smoke.py (its
fixture sets the Qt Quick style and Qt warns if any QML was loaded before it).
Nothing opens a browser or touches his data: the URL opener is a stand-in.
"""
import json
import os
import re

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from pathlib import Path  # noqa: E402
from urllib.parse import parse_qs, urlsplit  # noqa: E402

from PySide6.QtCore import QMetaObject, QObject, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus import appinfo  # noqa: E402
from splitplus.ui.app import create_engine  # noqa: E402
from splitplus.ui.books import BookState  # noqa: E402
from splitplus.ui.settings import Settings  # noqa: E402
from splitplus.ui.terms import TERMS, WELCOME_STEPS, WELCOME_TERMS  # noqa: E402
from tests.test_book_menu import FAST, _index, _two_books  # noqa: E402
from tests.test_ui_wiring import make_backend, own_appdata, qapp, ready, wait_until  # noqa: E402,F401

_HIS = re.compile(r"\bCOC\b|\bhis\b|\bhim\b|\bhe\b")


def _click(item):
    assert item is not None and item.property("visible") and item.property("enabled")
    QMetaObject.invokeMethod(item, "clicked")
    QTest.qWait(80)


# ---- the words ---------------------------------------------------------------------

def test_every_term_has_plain_words_for_a_stranger():
    assert set(WELCOME_TERMS) <= set(TERMS) and len(WELCOME_STEPS) == 3
    for key, text in TERMS.items():
        assert len(text) > 30 and not _HIS.search(text), key
    for text in WELCOME_STEPS:
        assert not _HIS.search(text)


# ---- the welcome card -------------------------------------------------------------

def test_welcome_is_due_on_a_fresh_install_only(tmp_path):
    fresh = Settings.load(tmp_path / "none.json")
    assert fresh.welcome_seen is False                    # new user: show it
    old = tmp_path / "old.json"
    old.write_text(json.dumps({"preset": "lossless"}), encoding="utf-8")
    assert Settings.load(old).welcome_seen is True        # someone who already uses Split+: not
    fresh.save(old)
    assert Settings.load(old).welcome_seen is False       # saved before it was closed: still due


def test_welcome_never_opens_by_itself_in_tests(make_backend):
    assert make_backend().welcomeDue is False


def test_welcome_card_opens_once_and_closing_it_is_remembered(qapp, make_backend, tmp_path):
    b = make_backend(inspector=FAST)
    b._real_app = True                                    # as the installed app on a fresh PC
    assert b.welcomeDue
    engine, _ = create_engine(qapp, backend=b)
    try:
        win = engine.rootObjects()[0]
        QTest.qWait(250)
        dlg = win.findChild(QObject, "welcomeDialog")
        assert dlg.property("visible"), "the card opens on the first start"
        assert dlg.property("height") <= 689, "fits his 689 px screen"
        QTest.keyClick(win, Qt.Key_Escape)               # any way of closing counts as seen
        QTest.qWait(250)
        assert not dlg.property("visible")
        assert Settings.load(tmp_path / "settings.json").welcome_seen is True
        again = win.findChild(QObject, "ribbonWelcome")   # Help > Welcome guide: again, any time
        assert again is not None
        QMetaObject.invokeMethod(again, "clicked")         # (its tab is not in front: no _click)
        QTest.qWait(250)
        assert dlg.property("visible")
    finally:
        for o in engine.rootObjects():
            o.close()
        engine.deleteLater()


# ---- Report a problem ----------------------------------------------------------------

def test_report_a_problem_copies_the_details_and_opens_the_issues_page(make_backend):
    opened = []
    b = make_backend(url_opener=opened.append)
    log = appinfo.logs_dir() / "splitplus.log"
    home = str(Path.home())
    log.write_text(json.dumps({"msg": "book could not be opened", "book": home + "\\Books\\Maths.pdf"})
                   + "\n", encoding="utf-8")
    notices = []
    b.message.connect(notices.append)
    b.reportProblem()
    assert len(opened) == 1
    url = urlsplit(opened[0])
    assert f"{url.scheme}://{url.netloc}{url.path}" == appinfo.ISSUES_URL
    q = parse_qs(url.query)
    assert q["title"][0].startswith(f"Split+ {appinfo.VERSION}")
    assert home not in opened[0] and "Maths" not in opened[0]     # nothing of the user's in the address
    copied = QGuiApplication.clipboard().text()
    assert appinfo.VERSION in copied and "book could not be opened" in copied
    assert home not in copied and home.replace("\\", "\\\\") not in copied and "~" in copied
    assert "public" in copied
    assert notices and "Ctrl+V" in notices[-1] and "GitHub" in notices[-1]


def test_report_a_problem_with_no_log_yet_still_opens_the_page(make_backend):
    opened = []
    b = make_backend(url_opener=opened.append)
    log = appinfo.logs_dir() / "splitplus.log"
    if log.exists():
        log.unlink()
    b.reportProblem()
    assert opened and "(no log yet)" in QGuiApplication.clipboard().text()


# ---- Re-analyse asks before dropping changes ----------------------------------------

def test_reanalyse_with_changes_asks_and_keeps_them_until_he_says(make_backend, tmp_path):
    b = make_backend(inspector=FAST)
    _e1, e2 = _two_books(b, tmp_path)
    b.selectBook(_index(b, e2))
    b.selectSection(1)
    b.nudgeStart(1)                                       # one change, not exported
    plan = [(s.start_page, s.end_page) for s in e2.plan.sections]
    asked = []
    b.reanalyseAsked.connect(lambda uid, text: asked.append((uid, text)))
    b.reanalyse()                                         # F5 / ribbon / "Analyse again"
    assert asked and asked[0][0] == e2.uid and "1 change " in asked[0][1]
    assert e2.state == BookState.READY and [(s.start_page, s.end_page) for s in e2.plan.sections] == plan
    b.confirmReanalyse(e2.uid)                            # he said Analyse again
    assert wait_until(lambda: ready(b, e2) and not e2.unexported)


def test_reanalyse_without_changes_goes_at_once(make_backend, tmp_path):
    b = make_backend(inspector=FAST)
    _e1, e2 = _two_books(b, tmp_path)
    asked = []
    b.reanalyseAsked.connect(lambda uid, text: asked.append(uid))
    gen = e2.generation
    b.reanalyseBook(_index(b, e2))                       # the book list's right-click menu
    assert asked == [] and e2.generation > gen            # analysed again, no question
    assert wait_until(lambda: ready(b, e2))


def test_reanalyse_question_in_the_window_has_a_visible_way_out(qapp, make_backend, tmp_path):
    b = make_backend(inspector=FAST)
    engine, _ = create_engine(qapp, backend=b)
    try:
        win = engine.rootObjects()[0]
        _e1, e2 = _two_books(b, tmp_path)
        b.selectBook(_index(b, e2))
        b.selectSection(1)
        b.nudgeStart(1)
        QTest.qWait(150)
        dlg = win.findChild(QObject, "reanalyseDialog")
        QTest.keyClick(win, Qt.Key_F5)
        QTest.qWait(250)
        assert dlg.property("visible") and dlg.property("rejectText") == "Keep my changes"
        QTest.keyClick(win, Qt.Key_Escape)                # Esc = Keep my changes
        QTest.qWait(250)
        assert not dlg.property("visible") and e2.unexported and e2.state == BookState.READY
        assert win.findChild(QObject, "ribbonReportProblem") is not None
    finally:
        for o in engine.rootObjects():
            o.close()
        engine.deleteLater()
