"""Installer sources: no hard-coded version, the screens are bundled, the update hand-over is wired.

These read the build files only; they never build, install or run an installer.
"""
import re
from pathlib import Path

from splitplus import appinfo
from tools import build
from tools import release as rel

ROOT = Path(__file__).resolve().parents[1]
ISS = ROOT / "installer" / "splitplus.iss"
SPEC = ROOT / "installer" / "splitplus.spec"
ENTRY = ROOT / "installer" / "entry.py"


def _iss() -> str:
    return ISS.read_text(encoding="utf-8")


def _code_lines(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith(";")]


def test_iss_has_no_hard_coded_version():
    text = _iss()
    assert rel.drift_problems() == []
    # no literal version anywhere in the script's code (comments may mention examples)
    for ln in _code_lines(text):
        assert not re.search(r"\b\d+\.\d+\.\d+", ln), f"literal version in: {ln}"
    assert re.search(r"^AppVersion=\{#MyAppVersion\}$", text, re.M)
    assert "#ifndef MyAppVersion" in text and "#error" in text     # will not compile without it
    assert re.search(r"^OutputBaseFilename=SplitPlus_Setup_\{#MyAppVersion\}$", text, re.M)


def test_iss_install_place_and_uninstall_contract():
    text = _iss()
    assert re.search(r"^AppId=SplitPlus$", text, re.M)          # -> ...\Uninstall\SplitPlus_is1
    assert rel.UNINSTALL_KEYS[0].endswith("SplitPlus_is1")
    assert re.search(r"^PrivilegesRequired=lowest$", text, re.M)
    assert re.search(r"^DefaultDirName=\{localappdata\}\\Programs\\SplitPlus$", text, re.M)
    # caches go; his work files stay (his decision, 7 Dec 2026)
    for sub in ("cache", "joined", "updates", "logs"):
        assert f'Type: filesandordirs; Name: "{{localappdata}}\\SplitPlus\\{sub}"' in text, sub
    assert 'Type: filesandordirs; Name: "{localappdata}\\SplitPlus"\n' not in text   # never the whole folder
    section = text.split("[UninstallDelete]", 1)[1].split("[Code]", 1)[0]
    for keep in ("settings.json", "library.json", "chapter_maps.json", "corrections"):
        assert f"SplitPlus\\{keep}" not in section.replace("; work files", ""), keep
    assert 'Type: filesandordirs; Name: "{%TEMP}\\SplitPlus"' in text


def test_iss_update_hand_over():
    text = _iss()
    assert "{param:WAITPID|0}" in text and "WaitForSingleObject" in text
    run = text.split("[Run]", 1)[1].split("[", 1)[0]
    relaunch = [ln for ln in _code_lines(run) if "Check: WantsRelaunch" in ln]
    assert len(relaunch) == 1 and "skipifsilent" not in relaunch[0]
    assert "HasSwitch('RELAUNCH')" in text
    assert "CompareVersions(Installed, '{#MyAppVersion}') > 0" in text    # refuses a downgrade


def test_mutex_name_matches_between_app_and_installer():
    m = re.search(r'#define MyAppMutex "([^"]+)"', _iss())
    assert m and f'APP_MUTEX = "{m.group(1)}"' in ENTRY.read_text(encoding="utf-8")


def test_spec_bundles_the_qml_folder_and_entry():
    spec = SPEC.read_text(encoding="utf-8")
    assert re.search(r'ROOT / "splitplus" / "ui" / "qml"', spec)
    assert '"splitplus/ui/qml"' in spec                     # where app.py looks for it
    assert (ROOT / "splitplus" / "ui" / "qml" / "Main.qml").is_file()
    assert '"installer" / "entry.py"' in spec
    assert "PySide6.QtQuickControls2" in spec and "winrt.windows.media.ocr" in spec
    assert "console=False" in spec
    code = "\n".join(ln.split("#", 1)[0] for ln in spec.splitlines())
    assert not re.search(r"\b\d+\.\d+\.\d+", code), "the spec must read the version from appinfo"


def test_entry_calls_freeze_support_first():
    src = ENTRY.read_text(encoding="utf-8")
    tail = src.split('if __name__ == "__main__":', 1)[1]
    assert tail.index("multiprocessing.freeze_support()") < tail.index("main(")


def test_build_names_and_versions():
    assert build.setup_name(appinfo.VERSION) == f"SplitPlus_Setup_{appinfo.VERSION}.exe"
    assert build.file_version("2.0.0.dev0") == "2.0.0.0"
    assert build.file_version("2.1.3") == "2.1.3.0"
    # the build area stays out of OneDrive (lesson 7)
    assert "onedrive" not in str(build.default_build_root()).lower()


def test_check_bundle_spots_missing_parts(tmp_path):
    app = tmp_path / "SplitPlus"
    internal = app / "_internal"
    (internal / "splitplus" / "ui" / "qml").mkdir(parents=True)
    probs = build.check_bundle(app)
    assert any("SplitPlus.exe" in p for p in probs)
    assert any("OpenCV" in p for p in probs)
    assert any("QML" in p for p in probs)
    (app / "SplitPlus.exe").write_bytes(b"x")
    (internal / "cv2").mkdir()
    (internal / "cv2" / "cv2.pyd").write_bytes(b"x")
    (internal / "splitplus" / "ui" / "qml" / "Main.qml").write_text("x")
    (internal / "PySide6" / "qml" / "QtQuick" / "Controls" / "FluentWinUI3").mkdir(parents=True)
    assert build.check_bundle(app) == []
    (internal / "other").mkdir()
    (internal / "other" / "cv2").mkdir()
    (internal / "other" / "cv2" / "cv2.cp314-win_amd64.pyd").write_bytes(b"x")
    assert any("exactly one OpenCV" in p for p in build.check_bundle(app))
