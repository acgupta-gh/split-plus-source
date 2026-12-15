"""Split+ 2.2 look (his list, 7 Dec 2026): the logo in the taskbar (window icon,
bundled assets, shortcuts with the same AppUserModelID as the running app), the
"Split+ by AC GUPTA" title, the narrower left panel with the logo, the look
switch at the top right, the page panel that hides fully (F6), and the window
that comes back where it was, on the place that was open. Off-screen; settings
in tmp_path."""
import os
import re

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
os.environ.setdefault("QT_QUICK_BACKEND", "software")

from pathlib import Path  # noqa: E402

from PySide6.QtCore import QObject, QSize  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from splitplus.ui import app as uiapp  # noqa: E402
from splitplus.ui.settings import Settings  # noqa: E402
from tests.test_ui_wiring import make_backend, make_book, own_appdata, qapp, ready, wait_until  # noqa: E402,F401

ROOT = Path(__file__).resolve().parents[1]


def _window(backend):
    engine, b = uiapp.create_engine(QGuiApplication.instance(), backend=backend)
    roots = engine.rootObjects()
    assert roots
    QTest.qWait(100)
    return engine, roots[0]


def test_window_icon_is_the_logo_at_every_size(qapp):
    icon = uiapp.app_icon()
    assert not icon.isNull()
    sizes = {(s.width(), s.height()) for s in icon.availableSizes()}
    assert {(32, 32), (64, 64), (128, 128), (256, 256)} <= sizes
    assert not QGuiApplication.windowIcon().isNull()        # create_app set it (the taskbar's icon)
    assert not icon.pixmap(QSize(24, 24)).isNull()


def test_logo_assets_are_bundled_and_shortcuts_match_the_running_app(qapp):
    spec = (ROOT / "installer" / "splitplus.spec").read_text(encoding="utf-8")
    assert '"splitplus/ui/assets"' in spec                  # else the built app has no icon
    src = (ROOT / "splitplus" / "ui" / "app.py").read_text(encoding="utf-8")
    (aumid,) = re.findall(r'SetCurrentProcessExplicitAppUserModelID\("([^"]+)"\)', src)
    iss = (ROOT / "installer" / "splitplus.iss").read_text(encoding="utf-8")
    icons = [ln for ln in iss.splitlines() if ln.startswith("Name:") and "{#MyAppExeName}" in ln]
    assert len(icons) == 2
    for ln in icons:   # a pinned shortcut and the open window group as ONE taskbar button
        assert f'AppUserModelID: "{aumid}"' in ln, ln
    ico = ROOT / "installer" / "splitplus.ico"
    assert ico.stat().st_size > 20_000                      # 10 sizes, not a single 16 px frame


def test_title_brand_logo_and_narrow_panel(make_backend):
    b = make_backend()
    engine, win = _window(b)
    assert win.property("title") == "Split+ by AC GUPTA"
    logo = win.findChild(QObject, "sideLogo")
    assert logo is not None and logo.property("paintedWidth") > 0  # the file was found and drawn
    side = win.findChild(QObject, "sidebar")
    assert side.property("width") <= 210                          # Tax+'s width, not 236
    win.close()


def test_look_switch_at_the_top_right(make_backend, tmp_path):
    b = make_backend()
    engine, win = _window(b)
    switch = win.findChild(QObject, "themeSwitch")
    assert switch is not None and not b.darkLook
    switch.clicked.emit()
    assert b.darkLook and Settings.load(tmp_path / "settings.json").dark
    switch.clicked.emit()
    assert not b.darkLook
    win.close()


def test_page_panel_hides_fully_and_comes_back(make_backend, tmp_path):
    b = make_backend()
    (e,) = b.add_paths([make_book(tmp_path / "book.pdf")])
    assert wait_until(lambda: ready(b, e)) and e.has_plan
    engine, win = _window(b)
    detail = win.findChild(QObject, "sectionDetail")
    strip = win.findChild(QObject, "showPagePanel")
    assert b.pagePanelOpen and detail.property("visible") is not False
    assert not strip.property("visible")
    win.findChild(QObject, "hidePagePanel").clicked.emit()
    QTest.qWait(50)
    assert not b.pagePanelOpen and not Settings.load(tmp_path / "settings.json").page_panel
    assert not detail.property("visible")
    b.setPagePanelOpen(True)
    QTest.qWait(50)
    assert detail.property("visible") is not False and not strip.property("visible")
    win.close()


def test_window_state_saved_and_read_back(make_backend, tmp_path):
    b = make_backend()
    b.saveWindowState(10, 20, 1200, 700, False, 4)
    s = Settings.load(tmp_path / "settings.json")
    assert s.window_place == "10,20,1200,700,0" and int(s.last_view) == 4
    assert b.windowPlace == [10, 20, 1200, 700, False] and b.lastView == 4
    for bad in ("", "1,2", "a,b,c,d,0", "0,0,100,80,0"):           # unreadable or too small: ignored
        b.settings.window_place = bad
        assert b.windowPlace == []
    b.saveWindowState(0, 0, 1200, 700, False, 99)                  # a place that does not exist
    assert b.lastView == 6                                        # All pages is the last place (2.9 F7)


def test_window_opens_where_it_closed_on_the_same_place(make_backend, tmp_path):
    b = make_backend()
    b.saveWindowState(30, 40, 1150, 660, False, 4)
    engine, win = _window(b)
    QTest.qWait(50)
    scr = QGuiApplication.primaryScreen().geometry()     # off-screen tests: 800x800
    assert win.property("width") == min(1150, scr.width())
    assert win.property("height") == min(660, scr.height() - 40)
    assert win.property("view") == 4                               # History, as he left it
    win.setProperty("view", 2)
    win.close()                                                    # onClosing saves again
    QTest.qWait(50)
    assert int(Settings.load(tmp_path / "settings.json").last_view) == 2


def test_closed_maximised_keeps_the_size_he_last_chose(make_backend, tmp_path):
    b = make_backend()
    engine, win = _window(b)
    win.setProperty("width", 1150)
    win.setProperty("height", 660)
    QTest.qWait(50)
    win.setProperty("visibility", 4)                 # Window.Maximized
    QTest.qWait(100)
    win.close()
    QTest.qWait(50)
    place = Settings.load(tmp_path / "settings.json").window_place.split(",")
    assert place[2:] == ["1150", "660", "1"]          # not the old size, not 1366x768


def test_a_place_on_a_gone_monitor_opens_on_a_screen_and_fits(make_backend):
    b = make_backend()
    b.saveWindowState(9000, 9000, 4000, 3000, False, 0)     # an external monitor that is gone
    engine, win = _window(b)
    QTest.qWait(50)
    scr = QGuiApplication.primaryScreen().geometry()
    w, h = win.property("width"), win.property("height")
    x, y = win.property("x"), win.property("y")
    assert w <= scr.width() and h <= scr.height()
    slack = 8                                              # the platform may nudge by a frame
    assert scr.left() - slack <= x <= scr.right() - w + 1 + slack
    assert scr.top() - slack <= y <= scr.bottom()
    win.close()
