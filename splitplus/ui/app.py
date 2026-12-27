"""Starts the Split+ 2.0 main window.

    python -m splitplus                 the app
    python -m splitplus book.pdf ...    the app, with these books added
    python -m splitplus --demo          made-up books, nothing written (screenshots)

One copy only: a second launch hands its PDFs (if any) to the running window,
brings that window forward, and exits.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING


def _preload() -> None:
    """Start-up speed (7 Dec 2026): the big page libraries load (mostly DLL loading, which
    runs beside Python) while Qt's own modules load below. Only third-party leaf libraries,
    never Split+'s own modules; a failure here is ignored (the normal import reports it)."""
    for name in ("numpy", "pymupdf", "cv2"):
        try:
            __import__(name)
        except Exception:  # noqa: BLE001
            return


_preloading = threading.Thread(target=_preload, name="preload", daemon=True)
_preloading.start()

from PySide6.QtCore import QEventLoop, QMetaObject, QObject, QSize, QTimer, QUrl, Qt, Slot  # noqa: E402
from PySide6.QtGui import QFontDatabase, QGuiApplication, QIcon, QWindow  # noqa: E402
from PySide6.QtNetwork import QLocalServer, QLocalSocket  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent  # noqa: E402
from PySide6.QtQuickControls2 import QQuickStyle  # noqa: E402

_preloading.join()   # Split+'s own imports below run on this thread only

from splitplus import appinfo  # noqa: E402
from splitplus import log as splog  # noqa: E402
from splitplus.ui.heldbook import HeldBook  # noqa: E402
from splitplus.ui.keytips import KeyTips  # noqa: E402
from splitplus.ui.terms import WORDS  # noqa: E402

if TYPE_CHECKING:   # the real import is in create_engine, while Qt compiles the window
    from splitplus.ui.models import Backend

QML_DIR = Path(__file__).parent / "qml"
log = splog.get_logger(__name__)


_channel = ""   # "-preview" for the Preview: it never hands over to the installed app


def _instance_name() -> str:
    user = os.environ.get("USERNAME") or os.environ.get("USER") or "user"
    return f"SplitPlus2-{user}{_channel}"


ASSETS_DIR = Path(__file__).parent / "assets"


def app_icon() -> QIcon:
    """The Split+ logo at every size the assets hold (empty if they are missing)."""
    icon = QIcon()
    for size in (32, 64, 128, 256):
        png = ASSETS_DIR / f"logo-{size}.png"
        if png.exists():
            icon.addFile(str(png), QSize(size, size))
    return icon


def create_app(argv: list[str] | None = None) -> QGuiApplication:
    """One QGuiApplication, Fluent (Windows 11) style, forced light theme, sharp on any DPI."""
    app = QGuiApplication.instance()
    if app is None:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
        app = QGuiApplication(argv or sys.argv[:1])
        app.setApplicationName(appinfo.APP_NAME)
        app.setOrganizationName(appinfo.PUBLISHER)
        app.setApplicationVersion(appinfo.VERSION)
    # The window's (and so the taskbar's) icon. Without it Windows shows a blank
    # one: the exe's own icon is not used for a Qt window (his report, 7 Dec 2026).
    icon = app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    if QQuickStyle.name() != "FluentWinUI3":   # once per process: Qt refuses a style set after QML loaded
        QQuickStyle.setStyle("FluentWinUI3")
    font = app.font()  # off-screen runs (tests, screenshots) default to a stand-in family
    if font.family() != "Segoe UI" and "Segoe UI" in QFontDatabase.families():
        font.setFamilies(["Segoe UI"])
        app.setFont(font)
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    return app


def create_engine(app: QGuiApplication, demo: bool = False, backend: Backend | None = None,
                  lazy: bool = False, open_books_dir: Path | None = None) -> tuple[QQmlApplicationEngine, Backend]:
    """Load Main.qml with a Backend: the given one, the demo (mock books), or the real app's.

    lazy=False (tests, screenshots): every place and dialog is built before this returns.
    lazy=True (the real start): the places other than Chapters, the review and the big
    dialogs are built after the window's first frame (see build_after_first_frame)."""
    engine = QQmlApplicationEngine()
    url = QUrl.fromLocalFile(str(QML_DIR / "Main.qml"))
    # Start-up speed: Qt reads and compiles Main.qml (and loads the style's plugins) while a
    # helper thread imports the backend (this thread keeps Qt's events turning for the
    # compile meanwhile); load() below then reuses the compiled window.
    warm = QQmlComponent(engine, url, QQmlComponent.CompilationMode.Asynchronous)
    _import_backend_beside_qt(app)
    from splitplus.ui.models import Backend, PageProvider
    if backend is None:
        if demo:
            from splitplus.ui.mock import build_mock_books, build_mock_library
            backend = Backend(build_mock_books(), demo=True, library=build_mock_library())
        else:
            backend = Backend(open_books_dir=open_books_dir)
    backend.provider = PageProvider(backend)  # the engine does not keep Python alive for it
    backend.key_tips = KeyTips(backend)       # Alt key tips for the ribbon
    backend.apply_look()
    engine.addImageProvider("pages", backend.provider)
    engine.rootContext().setContextProperty("app", backend)
    engine.rootContext().setContextProperty("keyTips", backend.key_tips)
    backend.held_book = HeldBook(backend)
    engine.rootContext().setContextProperty("heldBook", backend.held_book)
    engine.rootContext().setContextProperty("words", WORDS)   # the one name for each job (terms.py)
    engine.load(url)
    del warm
    for root in engine.rootObjects():
        if isinstance(root, QWindow):
            root.installEventFilter(backend.key_tips)
            if not lazy:
                QMetaObject.invokeMethod(root, "buildNow")
    return engine, backend


def _import_backend_beside_qt(app: QGuiApplication) -> None:
    """Import the backend on a helper thread while this thread keeps Qt's event loop
    turning, so Qt's compile of Main.qml (started just before) can finish meanwhile."""
    if "splitplus.ui.models" in sys.modules:
        return
    failed: list[BaseException] = []

    def work() -> None:
        try:
            import splitplus.ui.models  # noqa: F401
        except BaseException as e:  # noqa: BLE001  re-raised below, on this thread
            failed.append(e)

    th = threading.Thread(target=work, name="import-backend", daemon=True)
    th.start()
    while th.is_alive():
        app.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 5)
        th.join(0.002)
    if failed:
        raise failed[0]


class _AfterFirstFrame(QObject):
    """Sets the window's `built` once its first frame is on screen (Main.qml then builds
    the rest in the background). frameSwapped comes from the render thread, so it is
    delivered here queued, on the window's own thread."""

    def __init__(self, window: QWindow):
        super().__init__(window)
        self._window = window

    @Slot()
    def fire(self) -> None:
        if not self._window.property("built"):
            self._window.setProperty("built", True)


def build_after_first_frame(window: QWindow) -> None:
    helper = _AfterFirstFrame(window)
    window.frameSwapped.connect(helper.fire, Qt.ConnectionType.QueuedConnection)
    QTimer.singleShot(3000, helper.fire)   # no frame (e.g. started minimised): build anyway


# ---------------------------------------------------------------- one copy only

def hand_over_to_running_copy(paths: list[str]) -> bool:
    """True if another Split+ is running; it has been given `paths` and asked to come forward."""
    sock = QLocalSocket()
    sock.connectToServer(_instance_name())
    if not sock.waitForConnected(400):
        return False
    try:  # let the running copy take the foreground (Windows only allows this from the active app)
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    except Exception:  # noqa: BLE001
        pass
    sock.write(json.dumps({"paths": paths}).encode("utf-8"))
    sock.flush()
    sock.waitForBytesWritten(1000)
    sock.disconnectFromServer()
    return True


def listen_for_second_copies(backend: Backend, window: QWindow | None) -> QLocalServer | None:
    server = QLocalServer()
    QLocalServer.removeServer(_instance_name())
    if not server.listen(_instance_name()):
        log.warning("single-instance listener not started", extra={"why": server.errorString()})
        return None

    def on_connection():
        sock = server.nextPendingConnection()
        buf = bytearray()

        def read():
            buf.extend(bytes(sock.readAll()))

        def done():
            read()
            try:
                paths = json.loads(buf.decode("utf-8") or "{}").get("paths", [])
            except ValueError:
                paths = []
            if window is not None:
                if window.visibility() == QWindow.Visibility.Minimized:
                    window.showNormal()
                window.show()
                window.raise_()
                window.requestActivate()
            backend.raiseWindow.emit()
            if paths:
                backend.add_paths(paths)
            sock.deleteLater()

        sock.readyRead.connect(read)
        sock.disconnected.connect(done)

    server.newConnection.connect(on_connection)
    return server


# ---------------------------------------------------------------- errors

def _message_box(text: str) -> None:
    """A plain Windows message box, for when the window itself could not start."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, appinfo.APP_NAME, 0x10)
    except Exception:  # noqa: BLE001
        print(text, file=sys.stderr)


def install_error_hooks(backend: Backend, log_path: Path | None) -> None:
    """Unexpected errors anywhere: logged with the traceback, then shown in plain words."""
    where = f" The details are in the log: {log_path}" if log_path else ""

    def report(exc_type, exc, tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            return
        log.critical("unhandled error", exc_info=(exc_type, exc, tb))
        text = f"Something went wrong: {exc}. Split+ is still running.{where}"
        try:
            backend._bridge.post(lambda: backend.show_error(text))
        except Exception:  # noqa: BLE001
            _message_box(text)

    sys.excepthook = report
    threading.excepthook = lambda a: report(a.exc_type, a.exc_value, a.exc_traceback)


# ---------------------------------------------------------------- start-up timing

def _startup_probe(app: QGuiApplication, window: QWindow) -> None:
    """SPLITPLUS_STARTUP_PROBE=1 (tools/startup_time.py only): print the seconds from
    SPLITPLUS_STARTUP_T0 (the launcher's clock just before it started this process) to
    the window's first frame on screen, then quit one second later. Writes nothing."""
    t0 = float(os.environ.get("SPLITPLUS_STARTUP_T0") or 0) or time.time()
    print(f"STARTUP_PROBE loaded={time.time() - t0:.3f}", flush=True)
    seen = threading.Event()

    def on_frame() -> None:   # runs on the render thread: note the time, nothing else
        if not seen.is_set():
            seen.set()
            print(f"STARTUP_PROBE first_frame={time.time() - t0:.3f}", flush=True)

    window.frameSwapped.connect(on_frame, Qt.ConnectionType.DirectConnection)
    poll = QTimer(app)
    poll.setInterval(20)

    def check() -> None:
        if seen.is_set():
            poll.stop()
            QTimer.singleShot(1000, app.quit)

    poll.timeout.connect(check)
    poll.start()
    QTimer.singleShot(60000, app.quit)   # never left running if no frame comes
    app._probe = poll


# ---------------------------------------------------------------- main

def preview_backend(**kw) -> Backend:
    """His settings and History, but no updates, and its own folder for joined books
    (the installed app clears its folder at start-up, and must not lose it to us)."""
    import tempfile
    from splitplus.ui.models import Backend
    kw.setdefault("open_books_dir", appinfo.data_dir() / "open-preview")      # never the installed app's own list
    kw.setdefault("joined_dir", tempfile.mkdtemp(prefix="splitplus-preview-joined-"))
    kw.setdefault("kept_pages_dir", None)       # newer code under the same version number: it reads pages itself
    backend = Backend(check_updates=False, **kw)
    backend.preview = True
    return backend


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(prog="splitplus", add_help=True)
    parser.add_argument("--demo", action="store_true", help="made-up books; nothing is written")
    parser.add_argument("--preview", action="store_true",
                        help="run the newest code beside the installed app (no updates)")
    parser.add_argument("pdfs", nargs="*", help="PDF books to add")
    args, _qt_args = parser.parse_known_args(argv)
    global _channel
    _channel = "-preview" if args.preview else ""
    try:
        log_path = splog.setup()
    except OSError:
        log_path = None
    log.info("start", extra={"version": appinfo.VERSION, "demo": args.demo})
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ACGUPTA.SplitPlus.2")
    except Exception:  # noqa: BLE001
        pass

    app = create_app([sys.argv[0]])
    pdfs = [os.path.abspath(p) for p in args.pdfs]
    if not args.demo and hand_over_to_running_copy(pdfs):
        log.info("another copy is running; handed over", extra={"pdfs": len(pdfs)})
        return 0

    try:
        backend = preview_backend() if args.preview and not args.demo else None
        engine, backend = create_engine(app, demo=args.demo, backend=backend, lazy=True,
                                        open_books_dir=None if args.demo else appinfo.data_dir() / "open")
    except Exception as e:  # noqa: BLE001
        log.exception("window could not start")
        _message_box(f"Split+ could not start: {e}")
        return 1
    if not engine.rootObjects():
        log.error("Main.qml did not load")
        _message_box("Split+ could not open its window. The details are in the log"
                     + (f": {log_path}" if log_path else "."))
        return 1
    window = engine.rootObjects()[0]
    build_after_first_frame(window)
    install_error_hooks(backend, log_path)
    backend.quitRequested.connect(app.quit)
    app.aboutToQuit.connect(backend.shutdown)
    server = None if args.demo else listen_for_second_copies(backend, window)
    if not args.demo and not args.preview:
        from splitplus import update
        note = update.launch_report()
        if note:
            backend.message.emit(note)
    backend.bring_back_books()          # the open books of last time, with his unfinished changes
    if pdfs:
        backend.add_paths(pdfs)
    app._keep = (engine, backend, server)  # keep alive for the whole run
    if os.environ.get("SPLITPLUS_STARTUP_PROBE") == "1":
        _startup_probe(app, window)
    code = app.exec()
    log.info("exit", extra={"code": code})
    return code
