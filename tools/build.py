"""Build Split+: one command, from source to dist/SplitPlus_Setup_<version>.exe.

    python tools/build.py                 # everything
    python tools/build.py --skip-pyinstaller   # reuse the last app folder, redo setup only
    python tools/build.py --no-selftest   # not recommended

Steps, each stopping the build with a clear message if it fails:
  1. version from splitplus/appinfo.py (the ONE source) and the drift check;
  2. PyInstaller (installer/splitplus.spec) -> the app folder with SplitPlus.exe;
  3. bundle checks: exactly one cv2, the QML screens present;
  4. self-test: the packaged SplitPlus.exe --selftest (Qt Quick + Main.qml,
     PyMuPDF, OpenCV, Windows OCR, a worker process) must pass;
  5. Inno Setup (installer/splitplus.iss) with the version passed in;
  6. prints the installer's size and SHA-256.

The app folder is built OUTSIDE OneDrive (%LOCALAPPDATA%\\SplitPlus-build), because
thousands of build files in a synced folder are slow and once hung a listing
(lesson 7). Only the finished installer is written into dist/.
Nothing is installed, signed or published here.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from splitplus import appinfo  # noqa: E402
from splitplus.update.manifest import release_part  # noqa: E402
from tools.release import drift_problems, sha256_of  # noqa: E402

SPEC = ROOT / "installer" / "splitplus.spec"
ISS = ROOT / "installer" / "splitplus.iss"
DIST = ROOT / "dist"
EXE_NAME = "SplitPlus.exe"


class BuildError(Exception):
    pass


def default_build_root() -> Path:
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return Path(base) / "SplitPlus-build"


def setup_name(version: str) -> str:
    return f"SplitPlus_Setup_{version}.exe"       # tools/release.py refuses any other name


def file_version(version: str) -> str:
    """Numeric a.b.c.d for Windows file properties (2.0.0.dev0 -> 2.0.0.0)."""
    nums = release_part(version).split(".")
    return ".".join((nums + ["0"] * 4)[:4])


def find_iscc() -> Path:
    cands = []
    if os.environ.get("SPLITPLUS_ISCC"):
        cands.append(Path(os.environ["SPLITPLUS_ISCC"]))
    on_path = shutil.which("ISCC") or shutil.which("iscc")
    if on_path:
        cands.append(Path(on_path))
    for env in ("LOCALAPPDATA", "ProgramFiles(x86)", "ProgramFiles"):
        base = os.environ.get(env)
        if base:
            sub = "Programs/Inno Setup 6" if env == "LOCALAPPDATA" else "Inno Setup 6"
            cands.append(Path(base) / sub / "ISCC.exe")
    for c in cands:
        if c.is_file():
            return c
    raise BuildError("Inno Setup 6 (ISCC.exe) not found. Install Inno Setup 6, or set "
                     "SPLITPLUS_ISCC to the full path of ISCC.exe.")


def _run(cmd: list[str], what: str, cwd: Path = ROOT, env: dict | None = None) -> None:
    print(f"\n== {what}\n   {' '.join(str(c) for c in cmd)}", flush=True)
    rc = subprocess.call([str(c) for c in cmd], cwd=str(cwd), env=env)
    if rc != 0:
        raise BuildError(f"{what} failed (exit code {rc}); see the output above")


def folder_size(p: Path) -> tuple[int, int]:
    total = files = 0
    for f in p.rglob("*"):
        if f.is_file():
            files += 1
            total += f.stat().st_size
    return total, files


def check_bundle(app_dir: Path) -> list[str]:
    """Problems with the built app folder; [] means it looks complete."""
    probs = []
    if not (app_dir / EXE_NAME).is_file():
        probs.append(f"{EXE_NAME} missing from {app_dir}")
    internal = app_dir / "_internal"
    cv2_pyds = [p for p in internal.rglob("cv2*.pyd")] if internal.is_dir() else []
    cv2_dirs = [p for p in internal.rglob("cv2") if p.is_dir()] if internal.is_dir() else []
    if len(cv2_pyds) != 1 or len(cv2_dirs) != 1:
        probs.append(f"expected exactly one OpenCV (cv2) in the bundle, found {len(cv2_pyds)} "
                     f"cv2 module(s) in {len(cv2_dirs)} folder(s)")
    if not (internal / "splitplus" / "ui" / "qml" / "Main.qml").is_file():
        probs.append("the QML screens (splitplus/ui/qml/Main.qml) are not in the bundle")
    if not list(internal.rglob("FluentWinUI3")):
        probs.append("the FluentWinUI3 Qt Quick style is not in the bundle")
    return probs


def licence_problems(app_dir: Path) -> list[str]:
    """The installer ships LICENSE and THIRD-PARTY-LICENCES.txt: both must exist, the list
    must match the installed package versions, and every package in the app folder must
    have an entry (a new dependency gets its licence entry before it ships)."""
    from tools import licences  # noqa: PLC0415
    probs = []
    if not (ROOT / "LICENSE").is_file():
        probs.append("LICENSE (the AGPL-3.0 text) is missing")
    probs += licences.check()
    missing = licences.uncovered(app_dir)
    if missing:
        probs.append("no licence entry in tools/licences.py COMPONENTS for: " + ", ".join(missing))
    return probs


def run_selftest(exe: Path, work: Path) -> str:
    """Run the packaged exe's --selftest with a throw-away LOCALAPPDATA (his data folder untouched)."""
    out = work / "selftest.txt"
    out.unlink(missing_ok=True)
    env = dict(os.environ)
    sandbox = work / "selftest-localappdata"
    shutil.rmtree(sandbox, ignore_errors=True)
    sandbox.mkdir(parents=True)
    env["LOCALAPPDATA"] = str(sandbox)
    env["QT_QPA_PLATFORM"] = "offscreen"
    print(f"\n== self-test\n   {exe} --selftest", flush=True)
    try:
        rc = subprocess.run([str(exe), "--selftest", "--out", str(out)], env=env, timeout=300).returncode
    except subprocess.TimeoutExpired:
        raise BuildError("self-test did not finish in 5 minutes")
    text = out.read_text(encoding="utf-8") if out.exists() else "(no report written)"
    print(text)
    if rc != 0:
        raise BuildError(f"self-test failed (exit code {rc}): the bundle is incomplete")
    return text


def build(*, build_root: Path, skip_pyinstaller: bool = False, selftest: bool = True) -> Path:
    t0 = time.perf_counter()
    version = appinfo.VERSION
    print(f"Split+ {version} (file version {file_version(version)})")

    probs = drift_problems()
    if probs:
        raise BuildError("version drift:\n  " + "\n  ".join(probs))

    pyi_dist = build_root / "app"
    pyi_work = build_root / "work"
    app_dir = pyi_dist / "SplitPlus"
    if not skip_pyinstaller:
        t = time.perf_counter()
        _run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
              "--distpath", pyi_dist, "--workpath", pyi_work, SPEC], "PyInstaller")
        print(f"   PyInstaller took {time.perf_counter() - t:.0f} s")
    elif not app_dir.is_dir():
        raise BuildError(f"--skip-pyinstaller but there is no app folder at {app_dir}")

    probs = check_bundle(app_dir)
    if probs:
        raise BuildError("the app folder is incomplete:\n  " + "\n  ".join(probs))
    probs = licence_problems(app_dir)
    if probs:
        raise BuildError("licences:\n  " + "\n  ".join(probs))
    size, files = folder_size(app_dir)
    print(f"\n   app folder: {app_dir}\n   {size / 1e6:.1f} MB in {files} files")

    if selftest:
        run_selftest(app_dir / EXE_NAME, build_root)

    iscc = find_iscc()
    DIST.mkdir(parents=True, exist_ok=True)
    target = DIST / setup_name(version)
    target.unlink(missing_ok=True)
    _run([iscc, "/Qp", f"/DMyAppVersion={version}", f"/DMyFileVersion={file_version(version)}",
          f"/DAppFolder={app_dir}", f"/O{DIST}", ISS], "Inno Setup")
    if not target.is_file():
        raise BuildError(f"Inno Setup finished but {target} is missing")

    print(f"\nBUILT {target}")
    print(f"   size    {target.stat().st_size / 1e6:.1f} MB ({target.stat().st_size} bytes)")
    print(f"   sha256  {sha256_of(target)}")
    print(f"   total build time {time.perf_counter() - t0:.0f} s")
    return target


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="build.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--build-root", type=Path, default=default_build_root(),
                    help="where the app folder and PyInstaller work files go (default: outside OneDrive)")
    ap.add_argument("--skip-pyinstaller", action="store_true")
    ap.add_argument("--no-selftest", action="store_true")
    a = ap.parse_args(argv)
    try:
        build(build_root=a.build_root, skip_pyinstaller=a.skip_pyinstaller, selftest=not a.no_selftest)
    except BuildError as e:
        print(f"\nBUILD FAILED: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
