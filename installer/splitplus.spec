# PyInstaller spec for Split+ 2.0: one folder (--onedir), windowed, SplitPlus.exe.
# Run through tools/build.py, which passes --distpath/--workpath. The version
# comes ONLY from splitplus/appinfo.py (lesson 5), read here at build time.
# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent          # noqa: F821  (SPECPATH is set by PyInstaller)
sys.path.insert(0, str(ROOT))
from splitplus import appinfo                    # noqa: E402
from splitplus.update.manifest import release_part  # noqa: E402

VERSION = appinfo.VERSION
_nums = [int(x) for x in release_part(VERSION).split(".")][:4]
FILE_VERSION = tuple(_nums + [0] * (4 - len(_nums)))

# The QML screens: they must land at splitplus/ui/qml inside the bundle,
# because splitplus/ui/app.py finds them next to itself (Path(__file__).parent / "qml").
QML_SRC = ROOT / "splitplus" / "ui" / "qml"
datas = [(str(QML_SRC), "splitplus/ui/qml"),
         (str(ROOT / "splitplus" / "ui" / "assets"), "splitplus/ui/assets")]  # logo for window + panel

# Only the pywinrt modules Split+ uses (requirements.txt); other apps on his PC
# installed more winrt namespaces into the same site-packages.
WINRT = [
    "winrt.runtime", "winrt.system",
    "winrt.windows.foundation", "winrt.windows.foundation.collections",
    "winrt.windows.globalization", "winrt.windows.graphics.imaging",
    "winrt.windows.media.ocr", "winrt.windows.storage.streams",
]

hiddenimports = (
    [m for m in collect_submodules("splitplus") if m != "splitplus.ui.screenshots"]
    + ["splitplus.__main__"]
    + WINRT
    + ["PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickControls2"]
)

excludes = [
    # dev and test only
    "pytest", "_pytest", "pluggy", "IPython", "jupyter", "notebook", "matplotlib",
    "tkinter", "_tkinter", "PySide6.QtTest", "PIL", "splitplus.ui.screenshots",
    "PyInstaller", "setuptools", "pip", "pydoc_data", "lib2to3",
    # other Qt bindings that might be installed
    "PyQt5", "PyQt6", "PySide2",
    # optional imports of other packages (numpy.__config__ tries yaml), present only
    # because other tools are installed on the build PC: not in requirements.txt, so
    # they must not ship (tools/licences.py refuses an unlisted package in the bundle)
    "yaml", "_yaml", "charset_normalizer", "requests",
    # the engine 2.0 dropped (it caused 1.5.3's slowness)
    "onnxruntime", "rapidocr_onnxruntime",
    # winrt namespaces other apps installed; Split+ does not use them
    "winrt.windows.security", "winrt.windows.security.credentials",
    "winrt.windows.security.cryptography",
]

a = Analysis(                                   # noqa: F821
    [str(ROOT / "installer" / "entry.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

# ---- trim what the app never loads ---------------------------------------
# Fusion stays: FluentWinUI3 imports it.
_QML_STYLES_UNUSED = ("Material", "Universal", "Imagine", "designer")


def _drop(dest: str) -> bool:
    d = dest.replace("\\", "/").lower()
    name = d.rsplit("/", 1)[-1]
    # OpenCV: video I/O (ffmpeg) plugins of BOTH installed opencv builds, and the
    # Haar cascade data; Split+ reads no video and runs no cascade detectors.
    if d.startswith("cv2/") and (name.startswith("opencv_videoio_ffmpeg") or d.startswith("cv2/data/")):
        return True
    # Qt: the test module, unused Controls styles, Qt's software OpenGL
    # (Qt Quick on Windows draws with Direct3D 11, which has its own software fallback).
    if "/qml/qttest/" in d or name.startswith("qt6test") or name == "opengl32sw.dll":
        return True
    if name.startswith(("qt6quickcontrols2material", "qt6quickcontrols2universal", "qt6quickcontrols2imagine")):
        return True
    if "/qml/qtquick/controls/" in d:
        part = d.split("/qml/qtquick/controls/", 1)[1].split("/", 1)[0]
        if part.lower() in tuple(s.lower() for s in _QML_STYLES_UNUSED):
            return True
    # Translation files for languages other than English.
    if d.startswith("pyside6/translations/") and not name.endswith("_en.qm"):
        return True
    return False


a.binaries = [x for x in a.binaries if not _drop(x[0])]
a.datas = [x for x in a.datas if not _drop(x[0])]

pyz = PYZ(a.pure)                               # noqa: F821

# Windows file properties (version shown in Explorer); from appinfo only.
from PyInstaller.utils.win32.versioninfo import (  # noqa: E402
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=FILE_VERSION, prodvers=FILE_VERSION),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", appinfo.PUBLISHER),
            StringStruct("FileDescription", appinfo.APP_NAME),
            StringStruct("FileVersion", VERSION),
            StringStruct("InternalName", "SplitPlus"),
            StringStruct("OriginalFilename", "SplitPlus.exe"),
            StringStruct("ProductName", appinfo.APP_NAME),
            StringStruct("ProductVersion", VERSION),
            StringStruct("LegalCopyright", f"(c) {appinfo.PUBLISHER}"),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
    ],
)

exe = EXE(                                      # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SplitPlus",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "installer" / "splitplus.ico"),
    version=version_info,
)

coll = COLLECT(                                 # noqa: F821
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="SplitPlus",
)
