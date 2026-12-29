"""The script PyInstaller freezes into SplitPlus.exe.

Order matters, so this file is owned by the installer, not by the app:

1. multiprocessing.freeze_support() FIRST. Split+ starts "spawn" worker
   processes (quality checks); in the packaged app each worker is another
   SplitPlus.exe, and without this call it would open a second window
   (lesson 8 of 1.5.3).
2. --version / --selftest are answered here and never open a window.
3. Otherwise hold the named mutex the installer looks for (so uninstall and
   setup can tell Split+ is open) and run the app exactly as
   `python -m splitplus` does.

A windowed exe has no console (sys.stdout is None), so --selftest and
--version write to the file named by --out when one is given.
"""
from __future__ import annotations

import multiprocessing
import sys

APP_MUTEX = "SplitPlus.AppMutex"        # installer/splitplus.iss checks this name

if not getattr(sys, "frozen", False):    # run from source: python installer/entry.py
    import os as _os
    _root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    if _root not in sys.path:
        sys.path.insert(0, _root)


def _hold_app_mutex():
    """Named mutex that lives as long as this process. Best effort."""
    try:
        import ctypes
        handle = ctypes.windll.kernel32.CreateMutexW(None, False, APP_MUTEX)
        return handle or None
    except Exception:        # never stop the app from starting over this
        return None


def _arg_value(argv: list[str], name: str) -> str | None:
    for i, a in enumerate(argv):
        if a == name and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return None


class _Report:
    def __init__(self, out_path: str | None):
        self.out_path = out_path
        self.lines: list[str] = []
        self.failed = 0

    def ok(self, name: str, detail: str = "") -> None:
        self.lines.append(f"OK   {name}: {detail}")

    def fail(self, name: str, err: BaseException | str) -> None:
        self.failed += 1
        self.lines.append(f"FAIL {name}: {err if isinstance(err, str) else type(err).__name__ + ': ' + str(err)}")

    def emit(self) -> None:
        text = "\n".join(self.lines) + "\n"
        if self.out_path:
            with open(self.out_path, "w", encoding="utf-8") as fh:
                fh.write(text)
        if sys.stdout is not None:
            sys.stdout.write(text)
            sys.stdout.flush()


def _inside_bundle(path: str) -> bool:
    base = getattr(sys, "_MEIPASS", None)
    if not base:
        return True                       # running from source: nothing to prove
    import os
    try:
        return os.path.commonpath([os.path.abspath(path), os.path.abspath(base)]) == os.path.abspath(base)
    except ValueError:
        return False


def selftest(out_path: str | None) -> int:
    """Import and exercise every heavy part of the bundle. Exit 0 only if all pass."""
    import os
    import threading
    import time

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")   # never show a window
    windir = os.environ.get("WINDIR", r"C:\Windows")
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(windir, "Fonts"))   # lesson 8
    r = _Report(out_path)
    t_start = time.perf_counter()

    try:
        from splitplus import appinfo
        r.ok("version", f"{appinfo.VERSION} frozen={getattr(sys, 'frozen', False)} python={sys.version.split()[0]}")
    except BaseException as e:
        r.fail("version", e)

    try:
        import importlib.util
        spec = importlib.util.find_spec("splitplus.__main__")
        if spec is None or spec.loader is None or spec.loader.get_code("splitplus.__main__") is None:
            raise RuntimeError("splitplus.__main__ is not in the bundle")
        r.ok("entry", "splitplus.__main__ present")
    except BaseException as e:
        r.fail("entry", e)

    try:
        import numpy as np
        assert int(np.arange(10).sum()) == 45
        r.ok("numpy", np.__version__)
    except BaseException as e:
        r.fail("numpy", e)

    page_img = None
    doc = None
    try:
        import numpy as np
        import pymupdf
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text((60, 80), "Chapter 7 Selftest", fontsize=28)
        pix = page.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY, alpha=False)
        page_img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, : pix.width].copy()
        r.ok("pymupdf", f"{pymupdf.VersionBind} rendered {pix.width}x{pix.height}")
    except BaseException as e:
        r.fail("pymupdf", e)

    try:
        import cv2
        if not _inside_bundle(cv2.__file__):
            raise RuntimeError(f"cv2 loaded from outside the bundle: {cv2.__file__}")
        if page_img is not None:
            _, bw = cv2.threshold(page_img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            assert bw.shape == page_img.shape
        r.ok("cv2", f"{cv2.__version__} from {os.path.dirname(cv2.__file__)}")
    except BaseException as e:
        r.fail("cv2", e)

    # Windows OCR from a worker thread (the OCR module's own rule).
    if doc is not None:
        box: dict = {}

        def _ocr():
            try:
                from splitplus.ocr import engine_language, ocr_page_strip
                res = ocr_page_strip(doc[0], top_fraction=0.2, dpi=150)
                box["text"], box["lang"] = res.text, engine_language()
            except BaseException as e:   # reported below
                box["err"] = e

        th = threading.Thread(target=_ocr, daemon=True)
        th.start()
        th.join(60)
        if th.is_alive():
            r.fail("winrt-ocr", "timed out after 60 s")
        elif "err" in box:
            r.fail("winrt-ocr", box["err"])
        elif "selftest" not in box["text"].lower():
            r.fail("winrt-ocr", f"read {box['text']!r}, expected 'Chapter 7 Selftest'")
        else:
            r.ok("winrt-ocr", f"{box['lang']} read {box['text']!r}")
    else:
        r.fail("winrt-ocr", "skipped: no page to read")

    # A spawn worker that starts one of its own (the part search does): proves freeze_support
    # works in the packaged exe, two levels down.
    try:
        from concurrent.futures import ProcessPoolExecutor

        from splitplus.workerguard import helper_of_a_helper
        with ProcessPoolExecutor(max_workers=1, mp_context=multiprocessing.get_context("spawn")) as ex:
            child, below = ex.submit(helper_of_a_helper).result(timeout=120)
        if len({os.getpid(), child, below}) != 3:
            raise RuntimeError("a worker ran in the process that started it")
        r.ok("worker-process", f"spawn worker pid {child}, its own worker pid {below}")
    except BaseException as e:
        r.fail("worker-process", e)

    # Qt Quick: load the real Main.qml with the FluentWinUI3 style; any QML warning fails.
    try:
        from PySide6.QtCore import QtMsgType, QTimer, qInstallMessageHandler
        from PySide6.QtQuickControls2 import QQuickStyle

        from splitplus.ui import app as ui_app
        warnings: list[str] = []

        def _qt_msg(kind, _ctx, msg):
            if kind in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
                warnings.append(msg)

        qInstallMessageHandler(_qt_msg)
        qapp = ui_app.create_app([sys.argv[0]])
        engine, _backend = ui_app.create_engine(qapp)
        roots = engine.rootObjects()
        QTimer.singleShot(300, qapp.quit)
        qapp.exec()
        if not roots:
            raise RuntimeError("Main.qml did not load (no root object): " + " | ".join(warnings[:5]))
        style = QQuickStyle.name()
        if style != "FluentWinUI3":
            raise RuntimeError(f"style is {style!r}, expected FluentWinUI3")
        if warnings:
            raise RuntimeError("QML warnings: " + " | ".join(warnings[:5]))
        r.ok("qt-quick", f"Main.qml loaded, style {style}, root {roots[0].objectName()!r}")
    except BaseException as e:
        r.fail("qt-quick", e)

    # The new screens (F12), each place of them once, over the made-up books: files or Qt parts left
    # out of the bundle show here, not on his screen.
    try:
        from PySide6.QtCore import Q_ARG, QMetaObject, QObject

        from splitplus.ui.mock import build_mock_books, build_mock_library
        from splitplus.ui.models import Backend
        warnings.clear()
        demo = Backend(build_mock_books(), demo=True, library=build_mock_library())
        demo.new_screens = True              # before the window reads it
        engine2, _ = ui_app.create_engine(qapp, backend=demo)
        win = engine2.rootObjects()[0]

        def turn(ms: int = 150) -> None:
            QTimer.singleShot(ms, qapp.quit)
            qapp.exec()
        win.setProperty("newScreen", True)
        turn(300)
        work = win.findChild(QObject, "workView")
        places = ("table", "kinds", "pages", "bad", "history", "bychapter", "settings")
        if work is None:
            raise RuntimeError("the new screens did not open")
        for name in places:
            QMetaObject.invokeMethod(work, "openPanel", Q_ARG("QVariant", name))
            turn()
            if work.property("panel") != name:
                raise RuntimeError(f"{name} did not open")
            QMetaObject.invokeMethod(work, "closePanel")
            turn(50)
        if warnings:
            raise RuntimeError("QML warnings: " + " | ".join(warnings[:5]))
        r.ok("new-screens", f"{len(places)} places opened")
    except BaseException as e:
        r.fail("new-screens", e)

    r.lines.append(f"{'PASS' if not r.failed else 'FAILED'} ({r.failed} failed) in {time.perf_counter() - t_start:.1f} s")
    r.emit()
    return 0 if not r.failed else 1


def main(argv: list[str]) -> int:
    out = _arg_value(argv, "--out")
    if "--version" in argv:
        from splitplus import appinfo
        rep = _Report(out)
        rep.lines.append(appinfo.VERSION)
        rep.emit()
        return 0
    if "--selftest" in argv:
        return selftest(out)

    mutex = _hold_app_mutex()       # noqa: F841  (kept alive for the whole run)
    import runpy
    sys.argv = [sys.argv[0], *argv]
    try:
        runpy.run_module("splitplus", run_name="__main__", alter_sys=True)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    # tells splitplus.engine.pages that freeze_support() ran, so the chapter
    # finder may use worker processes in the installed app (else threads only)
    import os as _os_env
    _os_env.environ["SPLITPLUS_FREEZE_SUPPORT"] = "1"
    sys.exit(main(sys.argv[1:]))
