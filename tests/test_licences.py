"""The AGPL licence, the third-party licence list, and the build guard that keeps them right."""
from __future__ import annotations

import hashlib
from pathlib import Path

from splitplus import appinfo
from tools import build, licences

ROOT = Path(__file__).resolve().parents[1]
# sha256 of https://www.gnu.org/licenses/agpl-3.0.txt (fetched 7 Dec 2026, 34,523 bytes)
AGPL_SHA256 = "0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0"


def test_license_is_the_unchanged_agpl_text():
    data = (ROOT / "LICENSE").read_bytes().replace(b"\r\n", b"\n")  # a checkout may add CRs
    assert data.lstrip().startswith(b"GNU AFFERO GENERAL PUBLIC LICENSE")
    assert b"Version 3, 19 November 2007" in data
    assert hashlib.sha256(data).hexdigest() == AGPL_SHA256


def test_gnu_texts_for_qt_are_present():
    assert (ROOT / "licences" / "LGPL-3.0.txt").read_text(encoding="utf-8").lstrip().startswith(
        "GNU LESSER GENERAL PUBLIC LICENSE")
    assert (ROOT / "licences" / "GPL-3.0.txt").read_text(encoding="utf-8").lstrip().startswith(
        "GNU GENERAL PUBLIC LICENSE")


def test_third_party_list_is_current_and_names_every_requirement():
    assert licences.check() == []
    text = (ROOT / "THIRD-PARTY-LICENCES.txt").read_text(encoding="utf-8")
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        name, ver = line.split("==")
        if name.startswith("winrt-"):
            name, ver = "winrt-runtime", "3.2.1"      # one entry for all PyWinRT packages
        if name == "PySide6":
            name = "PySide6_Essentials"
        assert f"{name.lower()} {ver}" in text.lower() or f"{name} {ver}" in text, (name, ver)
    assert appinfo.SOURCE_URL in text and "NO WARRANTY" in text


def test_check_notices_a_stale_file(tmp_path, monkeypatch):
    stale = tmp_path / "THIRD-PARTY-LICENCES.txt"
    stale.write_text(licences.render().replace("numpy 2", "numpy 1"), encoding="utf-8")
    monkeypatch.setattr(licences, "OUT", stale)
    assert licences.check() and "out of date" in licences.check()[0]
    stale.unlink()
    assert "missing" in licences.check()[0]


def _fake_app(tmp_path: Path, packages: list[str]) -> Path:
    app = tmp_path / "SplitPlus"
    internal = app / "_internal"
    for p in packages:
        (internal / p).mkdir(parents=True)
    (internal / "python314.dll").write_bytes(b"")
    (internal / "numpy-2.5.2.dist-info").mkdir()
    return app


def test_every_bundled_package_needs_a_licence_entry(tmp_path):
    known = _fake_app(tmp_path / "a", ["splitplus", "PySide6", "shiboken6", "cv2", "numpy",
                                       "numpy.libs", "pymupdf", "winrt"])
    assert licences.uncovered(known) == []
    new = _fake_app(tmp_path / "b", ["splitplus", "requests"])
    assert licences.uncovered(new) == ["requests"]
    # not in requirements.txt: the spec excludes them, and a bundle that has them is refused
    stray = _fake_app(tmp_path / "c", ["splitplus", "yaml", "charset_normalizer"])
    assert licences.uncovered(stray) == ["charset_normalizer", "yaml"]


def test_notices_of_libraries_inside_python_and_mupdf():
    text = (ROOT / "THIRD-PARTY-LICENCES.txt").read_text(encoding="utf-8")
    inc = text.split("----- python-incorporated.txt -----", 1)[1]
    for lib in ("OpenSSL", "expat", "libffi", "zlib", "libmpdec", "mimalloc", "Zstandard bindings"):
        assert f"\n{lib}\n" in inc, lib
    for lib in ("jbig2dec", "mujs", "freetype", "freetype-FTL", "gumbo-parser", "harfbuzz",
                "libjpeg-README", "lcms2", "openjpeg", "zlib", "tesseract", "leptonica",
                "zxing-cpp", "zint", "brotli", "cmark-gfm"):
        assert f"----- mupdf/{lib}.txt -----" in text, lib


def test_spec_keeps_unlisted_packages_out():
    spec = (ROOT / "installer" / "splitplus.spec").read_text(encoding="utf-8")
    for mod in ('"yaml"', '"charset_normalizer"', '"requests"'):
        assert mod in spec, mod


def test_build_refuses_an_unlisted_package(tmp_path):
    app = _fake_app(tmp_path, ["splitplus", "requests"])
    probs = build.licence_problems(app)
    assert any("requests" in p for p in probs)


def test_installer_shows_and_ships_the_licences():
    iss = (ROOT / "installer" / "splitplus.iss").read_text(encoding="utf-8")
    assert "LicenseFile=..\\LICENSE" in iss
    assert 'Source: "..\\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"' in iss
    assert 'Source: "..\\THIRD-PARTY-LICENCES.txt"; DestDir: "{app}"' in iss
