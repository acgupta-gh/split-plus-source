"""THIRD-PARTY-LICENCES.txt: what the Split+ installer bundles, and under which licences.

Split+ itself is free software under the GNU AGPL-3.0 (file LICENSE), because it uses
PyMuPDF, which is AGPL. MIT, BSD and Apache code must travel with its licence text, and
the Qt libraries (LGPL-3.0) with the LGPL and GPL texts and a pointer to their source. So
the installer copies LICENSE and THIRD-PARTY-LICENCES.txt into the program folder.

    python tools/licences.py            write THIRD-PARTY-LICENCES.txt (commit it)
    python tools/licences.py --check    exit 1 if the committed file is out of date

tools/build.py runs the check, and refuses to build when a package in the app folder is
not listed in COMPONENTS (a new dependency must get its licence entry first).
"""
from __future__ import annotations

import argparse
import importlib.metadata as md
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "THIRD-PARTY-LICENCES.txt"
TEXTS = ROOT / "licences"
SOURCE_URL = "https://github.com/acgupta-gh/split-plus-source"

# Top-level names in the app folder's _internal that are not third-party Python
# packages (Split+ itself, Python's own files, and the Windows runtime DLLs).
_NOT_PACKAGES = {"splitplus", "base_library.zip", "numpy.libs"}

# Each component: what it is, which installed distribution(s) give its version and
# licence files, which top-level _internal names it covers, and extra text.
COMPONENTS: list[dict] = [
    {
        "title": "PyMuPDF (with MuPDF)",
        "dists": ["pymupdf"],
        "covers": ["pymupdf", "fitz"],
        "licence": "GNU Affero General Public License 3.0 (AGPL-3.0)",
        "source": "https://github.com/pymupdf/PyMuPDF",
        "note": "The full AGPL-3.0 text is in LICENSE.txt beside this file. Because of PyMuPDF, "
                "Split+ itself is released under the AGPL-3.0; its source code is at "
                + SOURCE_URL + ". MuPDF 1.28 includes these libraries, each under the "
                "licence that follows: jbig2dec and extract (AGPL-3.0, as above), MuJS (ISC), "
                "FreeType (FreeType License), Gumbo, Tesseract and ZXing-C++ (Apache-2.0), "
                "HarfBuzz (Old MIT), libjpeg (IJG), Little CMS (MIT), OpenJPEG (BSD-2-Clause), "
                "zlib (zlib), Leptonica (BSD-2-Clause style), Zint (BSD-3-Clause), "
                "Brotli (MIT), cmark-gfm (BSD-2-Clause and others). Texts from "
                "https://github.com/ArtifexSoftware (MuPDF's third-party repositories).",
        "files": sorted(f"mupdf/{p.name}" for p in (TEXTS / "mupdf").glob("*.txt")),
        "dist_files": False,
    },
    {
        "title": "Qt 6 and Qt for Python (PySide6, Shiboken6)",
        "dists": ["PySide6_Essentials", "shiboken6"],
        "covers": ["PySide6", "shiboken6"],
        "licence": "GNU Lesser General Public License 3.0 (LGPL-3.0)",
        "source": "https://download.qt.io/official_releases/QtForPython/ (PySide6, Shiboken6) and "
                  "https://download.qt.io/official_releases/qt/ (Qt)",
        "note": "The Qt and PySide6 libraries are separate DLL and .pyd files in the program's "
                "_internal\\PySide6 and _internal\\shiboken6 folders, unmodified; you may replace "
                "them with your own builds of the same version. Qt contains third-party code "
                "listed at https://doc.qt.io/qt-6/licenses-used-in-qt.html. The LGPL-3.0 and "
                "the GPL-3.0 it builds on follow.",
        "files": ["LGPL-3.0.txt", "GPL-3.0.txt"],
        "dist_files": False,
    },
    {
        "title": "OpenCV (opencv-python)",
        "dists": ["opencv-python"],
        "covers": ["cv2"],
        "licence": "Apache License 2.0",
        "source": "https://github.com/opencv/opencv-python",
        "note": "Split+ leaves out OpenCV's video (FFmpeg) plugins and its cascade data files.",
        "files": [],
        "dist_files": True,
    },
    {
        "title": "NumPy",
        "dists": ["numpy"],
        "covers": ["numpy"],
        "licence": "BSD-3-Clause (with parts under 0BSD, MIT, Zlib and CC0-1.0)",
        "source": "https://github.com/numpy/numpy",
        "note": "",
        "files": [],
        "dist_files": True,
    },
    {
        "title": "PyWinRT (winrt-runtime and the winrt-Windows.* packages)",
        "dists": ["winrt-runtime"],
        "covers": ["winrt"],
        "licence": "MIT",
        "source": "https://github.com/pywinrt/pywinrt",
        "note": "",
        "files": ["pywinrt-MIT.txt"],
        "dist_files": False,
    },
    {
        "title": "Hanken Grotesk (font)",
        "dists": [],
        "version": "variable font, Google Fonts",
        "covers": [],
        "licence": "SIL Open Font License 1.1",
        "source": "https://github.com/marcologous/hanken-grotesk",
        "note": "The font of Split+'s screens: splitplus/ui/qml/fonts/HankenGrotesk.ttf, unmodified.",
        "files": ["HankenGrotesk-OFL.txt"],
        "dist_files": False,
    },
]


def _python_component() -> dict:
    return {
        "title": "Python",
        "version": sys.version.split()[0],
        "licence": "Python Software Foundation License (with the licences of the software "
                   "incorporated in Python: OpenSSL, expat, libffi, zlib, libmpdec, bzip2, "
                   "Zstandard, mimalloc and others, in the texts below)",
        "source": "https://www.python.org/downloads/source/",
        "note": "The Microsoft Visual C++ runtime files (vcruntime140*.dll, ucrtbase.dll, "
                "api-ms-win-*.dll) come with Python and are redistributed under Microsoft's "
                "terms for them.",
        "texts": [("Python LICENSE.txt", (Path(sys.base_prefix) / "LICENSE.txt").read_text(encoding="utf-8")),
                  ("python-incorporated.txt", (TEXTS / "python-incorporated.txt").read_text(encoding="utf-8"))],
    }


def _pyinstaller_component() -> dict:
    v = md.version("pyinstaller")
    return {
        "title": "PyInstaller bootloader",
        "version": f"pyinstaller {v}",
        "licence": "GPL-2.0-or-later with the PyInstaller bootloader exception, which allows "
                   "it to be distributed with programs under any licence",
        "source": "https://github.com/pyinstaller/pyinstaller",
        "note": "SplitPlus.exe starts through PyInstaller's bootloader.",
        "texts": [],
    }


def _dist_licence_texts(dist_name: str) -> list[tuple[str, str]]:
    d = md.distribution(dist_name)
    out = []
    for f in sorted(d.files or [], key=lambda p: str(p).lower()):
        low = str(f).replace("\\", "/").lower()
        name = low.rsplit("/", 1)[-1]
        if ".dist-info/" not in low:
            continue
        if any(k in name for k in ("licen", "copying", "notice")):
            out.append((str(f).replace("\\", "/").split(".dist-info/", 1)[1],
                        Path(d.locate_file(f)).read_text(encoding="utf-8", errors="replace")))
    return out


def _resolve(c: dict) -> dict:
    versions = []
    for n in c["dists"]:
        versions.append(f"{n} {md.version(n)}")
    texts = [(f, (TEXTS / f).read_text(encoding="utf-8")) for f in c["files"]]
    if c["dist_files"]:
        for n in c["dists"]:
            texts += _dist_licence_texts(n)
        if not texts:
            raise RuntimeError(f"no licence file found for {c['title']}")
    return {"title": c["title"], "version": ", ".join(versions) or c["version"], "licence": c["licence"],
            "source": c["source"], "note": c["note"], "texts": texts}


def render() -> str:
    """The whole file, the same bytes every time for the same installed packages."""
    sys.path.insert(0, str(ROOT))
    from splitplus import appinfo  # noqa: PLC0415

    comps = [_python_component()] + [_resolve(c) for c in COMPONENTS] + [_pyinstaller_component()]
    bar = "=" * 78
    lines = [
        f"{appinfo.APP_NAME} by {appinfo.PUBLISHER}: third-party software and licences",
        "",
        f"{appinfo.APP_NAME} is free software: you can redistribute it and/or modify it under the",
        "terms of the GNU Affero General Public License, version 3 (LICENSE.txt beside this",
        "file). It comes with NO WARRANTY. Source code: " + SOURCE_URL,
        "",
        "The installer also contains the following software, each under its own licence.",
        "",
    ]
    for c in comps:
        lines.append(f"  - {c['title']} ({c['version']}): {c['licence'].split(' (')[0]}")
    for c in comps:
        lines += ["", bar, c["title"], bar, f"Version: {c['version']}", f"Licence: {c['licence']}",
                  f"Source:  {c['source']}"]
        if c["note"]:
            lines += ["", c["note"]]
        for name, text in c["texts"]:
            lines += ["", f"----- {name} -----", "", text.replace("\r\n", "\n").rstrip()]
    return "\n".join(lines).rstrip() + "\n"


def uncovered(app_dir: Path) -> list[str]:
    """Top-level packages in a built app folder that COMPONENTS does not account for."""
    internal = app_dir / "_internal"
    covered = {n.lower() for c in COMPONENTS for n in c["covers"]} | {n.lower() for n in _NOT_PACKAGES}
    out = []
    for p in sorted(internal.iterdir(), key=lambda x: x.name.lower()):
        name = p.name.lower()
        if p.is_dir() and name.endswith(".dist-info"):
            continue
        if p.is_file():  # Python's own .pyd/.dll files and the runtime DLLs (Python entry)
            continue
        if name not in covered:
            out.append(p.name)
    return out


def check() -> list[str]:
    """Problems with the committed file; [] = up to date."""
    if not OUT.is_file():
        return [f"{OUT.name} is missing: run python tools/licences.py and commit it"]
    if OUT.read_text(encoding="utf-8") != render():
        return [f"{OUT.name} is out of date (a package version changed?): "
                "run python tools/licences.py and commit it"]
    return []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="only check the committed file")
    a = ap.parse_args(argv)
    if a.check:
        probs = check()
        for p in probs:
            print(p)
        return 1 if probs else 0
    OUT.write_text(render(), encoding="utf-8", newline="\n")
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
