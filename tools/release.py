"""Split+ release tool. One command; the version comes ONLY from splitplus/appinfo.py.

    python tools/release.py check
        Version, CHANGELOG and installer script agree (lesson 5: no drift).
    python tools/release.py manifest --installer X.exe --url URL [--notes ...] [--out latest.json]
        Write latest.json (version, url, sha256, size, notes) for a built installer.
    python tools/release.py prune --dry-run [--installed VER|none] [--feed-version VER ...]
        List what a cleanup WOULD remove. Never deletes (a real cleanup only
        happens at the end of a successful release).
    python tools/release.py release --installer X.exe [--url URL] [--notes ...]
                                    [--installed VER|none] [--yes-first-prune] [--dry-run]
        check -> copy the installer into dist/releases/<version>/ -> latest.json
        -> publish -> only after success, prune. --url defaults to the GitHub
        release asset; --notes to the CHANGELOG entry.
    python tools/release.py publish --folder dist/releases/<version> [--dry-run]
        Publish (or finish publishing) one release folder with the gh CLI:
        upload the installer to acgupta-gh/split-plus-releases, verify it
        (size, SHA-256 of a downloaded-back copy, the public link), and only
        then point latest.json on main at it. Safe to re-run: it resumes.
    python tools/release.py init-repo [--dry-run]
        ONE-TIME: create the public releases repo with the files in releases-repo/.

Keep-two rule (his, 26 Nov 2026): keep the newest two versions, plus the one
installed on his PC, plus any version the feed still offers; compare version
numbers as numbers; touch only installer files and versioned release folders
in the releases folder; never data, source or the feed. If the installed
version cannot be proven, delete nothing. The FIRST real cleanup needs
--yes-first-prune and prints the list.

TRUSTED versions (1 Jan 2027) are kept for good, whatever else is cleaned away: the way
back when a later version disappoints. A version is added here, never taken out.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from splitplus import appinfo  # noqa: E402
from splitplus.update.manifest import (Manifest, is_prerelease, parse_manifest,  # noqa: E402
                                       parse_version, release_part)

RELEASES_DIR = ROOT / "dist" / "releases"
PRUNE_STATE = ".prune-state.json"
TRUSTED = ("2.25.0", "2.27.0")          # (2.27.0: his word, 2 Jan 2027)
# Inno Setup names its key "<AppId>_is1"; 1.5.3's own wizard used "SplitPlus". Check both.
UNINSTALL_KEYS = [r"Software\Microsoft\Windows\CurrentVersion\Uninstall\SplitPlus_is1",
                  r"Software\Microsoft\Windows\CurrentVersion\Uninstall\SplitPlus"]
INSTALL_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Programs" / "SplitPlus"
UNKNOWN = "?"          # installed version could not be proven

_VER = r"v?(\d+\.\d+\.\d+(?:\.?(?:dev|a|b|rc)\d+)?)"
_CHANGELOG_HEAD = re.compile(r"^##\s+\[?" + _VER + r"\]?(.*)$", re.M)
_RELEASE_FILE = re.compile(r"^SplitPlus_(?:Setup|Portable)_" + _VER + r"\.(?:exe|zip)(?:\.blockmap)?$", re.I)
# Literal versions in installer scripts (Inno Setup / NSIS). A {#...} reference is fine.
_INSTALLER_LITERALS = [
    re.compile(r'^\s*#define\s+\w*version\w*\s+"([^"]*)"', re.I | re.M),
    re.compile(r'^\s*!define\s+\w*version\w*\s+"?([^"\s]+)"?', re.I | re.M),
    re.compile(r"^\s*AppVersion\s*=\s*([^{\s][^\r\n]*)$", re.I | re.M),
    re.compile(r"^\s*VIProductVersion\s+\"?([^\"\s]+)", re.I | re.M),
]


class ReleaseError(Exception):
    pass


# ---------------------------------------------------------------- drift

def drift_problems(root: Path = ROOT, version: str | None = None) -> list[str]:
    """Everything that disagrees with appinfo.VERSION. [] means no drift."""
    version = version or appinfo.VERSION
    probs: list[str] = []
    target = release_part(version)

    cl = root / "CHANGELOG.md"
    if not cl.exists():
        probs.append("CHANGELOG.md is missing")
    else:
        heads = [(m.group(1), m.group(2)) for m in _CHANGELOG_HEAD.finditer(cl.read_text(encoding="utf-8"))]
        mine = [rest for v, rest in heads if v == (version if not is_prerelease(version) else target)]
        if not mine:
            probs.append(f"CHANGELOG.md has no entry '## [{target}]' for version {version}")
        elif not is_prerelease(version) and "unreleased" in mine[0].lower():
            probs.append(f"CHANGELOG.md still marks {version} as unreleased")
        for v, _ in heads:
            if parse_version(v) > parse_version(target):
                probs.append(f"CHANGELOG.md has an entry for {v}, newer than the app's {version}")

    inst = root / "installer"
    for script in sorted(list(inst.glob("*.iss")) + list(inst.glob("*.nsi"))) if inst.is_dir() else []:
        text = script.read_text(encoding="utf-8", errors="replace")
        for rx in _INSTALLER_LITERALS:
            for m in rx.finditer(text):
                lit = m.group(1).strip()
                if lit != version:
                    probs.append(f"{script.name} hard-codes version {lit!r}, appinfo says {version!r}"
                                 " (pass it from tools/release.py instead)")

    py = root / "pyproject.toml"
    if py.exists():
        proj = re.search(r"^\[project\](.*?)(?=^\[|\Z)", py.read_text(encoding="utf-8"), re.M | re.S)
        if proj and re.search(r'^\s*version\s*=', proj.group(1), re.M):
            probs.append("pyproject.toml defines its own version (it must stay dynamic)")
    return probs


# ---------------------------------------------------------------- manifest

def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(installer: Path, url: str, notes: str = "", version: str | None = None) -> Manifest:
    version = version or appinfo.VERSION
    installer = Path(installer)
    if not installer.is_file():
        raise ReleaseError(f"installer not found: {installer}")
    expected = f"SplitPlus_Setup_{version}.exe"
    if installer.name != expected:
        raise ReleaseError(f"installer must be named {expected} (got {installer.name}): "
                           "a wrong name means a wrong version")
    if not url.strip():
        raise ReleaseError("--url is required (where the installer will be downloaded from)")
    man = Manifest(version=version, url=url.strip(), sha256=sha256_of(installer),
                   size=installer.stat().st_size, notes=notes, app=appinfo.APP_NAME)
    parse_manifest(man.to_dict())           # the app's own reader must accept it
    return man


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------- what is installed

def installed_version() -> str | None:
    """The version on his PC: a version string, None (provably not installed), or UNKNOWN."""
    try:
        import winreg
    except ImportError:
        return UNKNOWN
    found: list[str] = []
    for sub in UNINSTALL_KEYS:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub) as key:
                ver, _ = winreg.QueryValueEx(key, "DisplayVersion")
        except FileNotFoundError:
            continue
        except OSError:
            return UNKNOWN
        ver = str(ver).strip()
        try:
            parse_version(ver)
        except ValueError:
            return UNKNOWN
        found.append(ver)
    if not found:
        return UNKNOWN if (INSTALL_DIR / "SplitPlus.exe").exists() else None
    return found[0] if len(set(found)) == 1 else UNKNOWN


# ---------------------------------------------------------------- prune

def scan_release_outputs(releases_dir: Path) -> dict[str, list[Path]]:
    """Version -> its installer files and versioned folders. Everything else is ignored."""
    out: dict[str, list[Path]] = {}
    if not releases_dir.is_dir():
        return out
    for p in sorted(releases_dir.iterdir()):
        if p.is_symlink() or (hasattr(p, "is_junction") and p.is_junction()):
            continue                                   # never follow or delete links
        ver = None
        if p.is_dir():
            try:
                parse_version(p.name)
                ver = p.name.lstrip("vV")
            except ValueError:
                pass
        elif p.is_file():
            m = _RELEASE_FILE.match(p.name)
            if m:
                ver = m.group(1)
        if ver is not None:
            out.setdefault(ver, []).append(p)
    return out


@dataclass
class PrunePlan:
    keep: list[str] = field(default_factory=list)
    delete: list[Path] = field(default_factory=list)
    reasons: dict[str, str] = field(default_factory=dict)


def plan_prune(releases_dir: Path, installed: str | None, feed_versions: set[str], keep: int = 2) -> PrunePlan:
    outputs = scan_release_outputs(releases_dir)
    order = sorted(outputs, key=parse_version, reverse=True)       # numbers, not text, not dates
    norm = lambda v: parse_version(v)  # noqa: E731
    installed_key = norm(installed) if installed else None
    feed_keys = {norm(v) for v in feed_versions}
    trusted_keys = {norm(v) for v in TRUSTED}
    plan = PrunePlan()
    for i, v in enumerate(order):
        why = ("trusted, kept for good" if norm(v) in trusted_keys else
               "newest two" if i < keep else
               "installed on this PC" if norm(v) == installed_key else
               "offered by the feed" if norm(v) in feed_keys else "")
        if why:
            plan.keep.append(v)
            plan.reasons[v] = why
        else:
            plan.delete.extend(outputs[v])
    return plan


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except (ValueError, OSError):
        return False


def prune(releases_dir: Path, installed: str | None, feed_versions: set[str], *, dry_run: bool,
          yes_first_prune: bool = False, protect: list[Path] | None = None,
          out: Callable[[str], None] = print) -> list[Path]:
    """Returns what was (or, on a dry run, would be) removed."""
    releases_dir = Path(releases_dir)
    if installed == UNKNOWN:
        raise ReleaseError("cannot prove which version is installed on this PC; nothing deleted. "
                           "Pass --installed <version> or --installed none.")
    plan = plan_prune(releases_dir, installed, feed_versions)
    protect = [Path(p) for p in (protect if protect is not None else [INSTALL_DIR])]
    blocked = [p for p in plan.delete if any(_inside(q, p) or _inside(p, q) for q in protect)]
    delete = [p for p in plan.delete if p not in blocked]
    for v in plan.keep:
        out(f"  keep    {v}  ({plan.reasons[v]})")
    for p in blocked:
        out(f"  SKIP    {p}  (a program or shortcut points into it)")
    for p in delete:
        out(f"  {'would remove' if dry_run else 'remove'}  {p}")
    if not delete:
        out("  nothing to remove")
        return []
    if dry_run:
        return delete
    state = releases_dir / PRUNE_STATE
    if not state.exists() and not yes_first_prune:
        raise ReleaseError("this would be the FIRST cleanup: check the list above, then run again "
                           "with --yes-first-prune. Nothing deleted.")
    # Remember his yes BEFORE deleting: a removal that fails half-way must not
    # make the next release ask for --yes-first-prune again (it did, 2.4-2.7).
    if not state.exists():
        write_json(state, {"first_prune_done": time.strftime("%Y-%m-%d %H:%M:%S")})
    left = []
    for p in delete:
        try:
            _remove(p)
        except OSError as e:
            left.append(f"{p} ({e})")
    write_json(state, {**json.loads(state.read_text(encoding="utf-8")), "last_removed": [p.name for p in delete if not p.exists()]})
    if left:
        raise ReleaseError("could not remove: " + "; ".join(left))
    return delete


def _writable(func, path, _exc):
    """rmtree's error hook: OneDrive leaves files and folders READ-ONLY
    (WinError 5, seen on every release 2.4-2.7); clear the flag and retry once."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _remove(p: Path) -> None:
    if p.is_dir():
        os.chmod(p, stat.S_IWRITE)          # rmtree's hook does not cover the top folder's own flag
        shutil.rmtree(p, onexc=_writable)
    else:
        if not os.access(p, os.W_OK):
            os.chmod(p, stat.S_IWRITE)
        p.unlink()


# ---------------------------------------------------------------- publish (gh CLI)
#
# Order is the whole safety story: (1) upload the installer as a Release asset,
# (2) prove it: name, size, SHA-256 of a downloaded-back copy, and a HEAD on the
# exact URL the app will use, (3) ONLY THEN change latest.json on main. If (1)
# or (2) fails, the feed still offers the old version. If (3) fails, the
# installer is up but nobody is offered it; re-running `publish` resumes at (3).

RELEASES_REPO = "acgupta-gh/split-plus-releases"
FEED_BRANCH = "main"
FEED_FILE = "latest.json"
SEED_DIR = ROOT / "releases-repo"
REPO_DESCRIPTION = "Split+ by AC GUPTA: installers and the update feed only (no source code)"


@dataclass
class RunResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""


Runner = Callable[[list[str]], RunResult]


def run_gh(cmd: list[str]) -> RunResult:
    """The only place a real command runs. Tests pass a fake runner instead."""
    import subprocess
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise ReleaseError("the GitHub command line (gh) is not installed or not on PATH")
    return RunResult(p.returncode, p.stdout or "", p.stderr or "")


def http_head(url: str) -> tuple[int, int | None]:
    """(status, Content-Length) after redirects, for the exact URL the app will download."""
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "splitplus-release"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            n = r.headers.get("Content-Length")
            return r.status, int(n) if n and n.isdigit() else None
    except urllib.error.HTTPError as e:
        return e.code, None
    except OSError as e:
        raise ReleaseError(f"could not reach {url}: {e}")


def tag_for(version: str) -> str:
    return f"v{version}"


def asset_name(version: str) -> str:
    return f"SplitPlus_Setup_{version}.exe"


def asset_url(version: str, repo: str = RELEASES_REPO) -> str:
    return f"https://github.com/{repo}/releases/download/{tag_for(version)}/{asset_name(version)}"


def changelog_entry(root: Path, version: str) -> str:
    """The text under '## [version]' in CHANGELOG.md, without the heading."""
    text = (Path(root) / "CHANGELOG.md").read_text(encoding="utf-8")
    heads = list(_CHANGELOG_HEAD.finditer(text))
    for i, m in enumerate(heads):
        if m.group(1) == version:
            stop = heads[i + 1].start() if i + 1 < len(heads) else len(text)
            body = text[m.end():stop].strip()
            if body:
                return body
    raise ReleaseError(f"CHANGELOG.md has no text under '## [{version}]' for the release notes")


# --- the exact gh commands (the dry run prints these same lists)

def _q(arg: str) -> str:
    return f'"{arg}"' if (not arg or any(c in arg for c in ' "&|<>^')) else arg


def show(cmd: list[str]) -> str:
    return " ".join(_q(str(c)) for c in cmd)


def cmd_auth() -> list[str]:
    return ["gh", "auth", "status", "--hostname", "github.com"]


def cmd_repo_view(repo: str) -> list[str]:
    return ["gh", "repo", "view", repo, "--json", "name,visibility,defaultBranchRef"]


def cmd_release_view(repo: str, version: str) -> list[str]:
    return ["gh", "release", "view", tag_for(version), "--repo", repo, "--json", "isDraft,assets"]


def cmd_release_create(repo: str, version: str, installer: Path, notes_file: Path) -> list[str]:
    return ["gh", "release", "create", tag_for(version), str(installer), "--repo", repo,
            "--target", FEED_BRANCH, "--title", f"{appinfo.APP_NAME} {version}", "--notes-file", str(notes_file)]


def cmd_release_download(repo: str, version: str, into: Path | str) -> list[str]:
    return ["gh", "release", "download", tag_for(version), "--repo", repo,
            "--pattern", asset_name(version), "--dir", str(into), "--clobber"]


def cmd_file_get(repo: str, path: str) -> list[str]:
    return ["gh", "api", f"repos/{repo}/contents/{path}?ref={FEED_BRANCH}"]


def cmd_file_put(repo: str, path: str, body_file: Path | str) -> list[str]:
    return ["gh", "api", "--method", "PUT", f"repos/{repo}/contents/{path}", "--input", str(body_file)]


def cmd_repo_create(repo: str) -> list[str]:
    return ["gh", "repo", "create", repo, "--public", "--add-readme", "--description", REPO_DESCRIPTION]


# --- steps

def _gh(runner: Runner, cmd: list[str], what: str) -> RunResult:
    r = runner(cmd)
    if r.returncode != 0:
        raise ReleaseError(f"{what} failed: {show(cmd)}\n  {(r.stderr or r.stdout).strip()[:400]}")
    return r


def _not_found(r: RunResult) -> bool:
    t = (r.stderr + r.stdout).lower()
    return r.returncode != 0 and ("not found" in t or "404" in t or "could not resolve to a repository" in t)


def _get_file(runner: Runner, repo: str, path: str) -> tuple[str, bytes] | None:
    """(blob sha, bytes) of a file on main, or None if it is not there."""
    import base64
    cmd = cmd_file_get(repo, path)
    r = runner(cmd)
    if _not_found(r):
        return None
    if r.returncode != 0:
        raise ReleaseError(f"reading {path} from {repo} failed: {show(cmd)}\n  {r.stderr.strip()[:400]}")
    try:
        data = json.loads(r.stdout)
        return data["sha"], base64.b64decode(data.get("content", ""))
    except (ValueError, KeyError, TypeError) as e:
        raise ReleaseError(f"unexpected answer reading {path} from {repo}: {e}")


def _put_file(runner: Runner, repo: str, path: str, content: bytes, message: str,
              sha: str | None, body_file: Path) -> None:
    import base64
    body = {"message": message, "content": base64.b64encode(content).decode("ascii"), "branch": FEED_BRANCH}
    if sha:
        body["sha"] = sha
    write_json(body_file, body)
    try:
        _gh(runner, cmd_file_put(repo, path, body_file), f"writing {path} to {repo}")
    finally:
        body_file.unlink(missing_ok=True)


def _preflight(runner: Runner, repo: str) -> None:
    _gh(runner, cmd_auth(), "gh sign-in check (run 'gh auth login' first)")
    r = runner(cmd_repo_view(repo))
    if _not_found(r):
        raise ReleaseError(f"the releases repo {repo} does not exist yet: run "
                           "'python tools/release.py init-repo' once first")
    if r.returncode != 0:
        raise ReleaseError(f"could not read {repo}: {r.stderr.strip()[:400]}")
    info = json.loads(r.stdout or "{}")
    if str(info.get("visibility", "")).upper() != "PUBLIC":
        raise ReleaseError(f"{repo} is not public, so the app could not read latest.json without a key")
    if (info.get("defaultBranchRef") or {}).get("name") != FEED_BRANCH:
        raise ReleaseError(f"{repo}'s main branch is not '{FEED_BRANCH}'; the app reads latest.json "
                           f"from '{FEED_BRANCH}'")


def _verify_asset(runner: Runner, repo: str, man: Manifest, head_fn) -> str:
    """Prove the uploaded installer is byte-for-byte ours. Returns the URL the app will use."""
    import tempfile
    name = asset_name(man.version)
    r = _gh(runner, cmd_release_view(repo, man.version), "reading the release back")
    info = json.loads(r.stdout or "{}")
    if info.get("isDraft"):
        raise ReleaseError(f"release {tag_for(man.version)} is still a draft, so nobody can download it")
    assets = [a for a in info.get("assets", []) if a.get("name") == name]
    if len(assets) != 1:
        raise ReleaseError(f"release {tag_for(man.version)} has no asset named {name}")
    a = assets[0]
    if a.get("size") != man.size:
        raise ReleaseError(f"uploaded {name} is {a.get('size')} bytes, ours is {man.size}")
    digest = str(a.get("digest") or "")
    if digest and digest.lower() != f"sha256:{man.sha256}":
        raise ReleaseError(f"GitHub's checksum for {name} ({digest}) is not ours (sha256:{man.sha256})")
    with tempfile.TemporaryDirectory(prefix="splitplus-verify-") as tmp:
        _gh(runner, cmd_release_download(repo, man.version, tmp), "downloading the installer back")
        got = Path(tmp) / name
        if not got.is_file():
            raise ReleaseError(f"downloading {name} back produced no file")
        if got.stat().st_size != man.size or sha256_of(got) != man.sha256:
            raise ReleaseError(f"the downloaded-back {name} does not match ours (size or SHA-256)")
    url = asset_url(man.version, repo)
    status, length = head_fn(url)
    if status != 200 or (length is not None and length != man.size):
        raise ReleaseError(f"the public download link answers {status} ({length} bytes), expected 200 "
                           f"({man.size} bytes): {url}")
    return url


def _update_feed(runner: Runner, repo: str, man: Manifest, body_file: Path, out) -> None:
    want = (json.dumps(man.to_dict(), indent=2) + "\n").encode("utf-8")
    cur = _get_file(runner, repo, FEED_FILE)
    sha = None
    if cur is not None:
        sha, raw = cur
        try:
            live = parse_manifest(json.loads(raw.decode("utf-8")))
        except (ValueError, UnicodeDecodeError):
            live = None                                   # a broken feed may be replaced
        if live is not None and parse_version(live.version) > parse_version(man.version):
            raise ReleaseError(f"the feed already offers {live.version}, newer than {man.version}; "
                               "latest.json left as it is")
        if live is not None and live.to_dict() == man.to_dict():
            out(f"latest.json on {repo} already offers {man.version}; nothing to change")
            return
    _put_file(runner, repo, FEED_FILE, want, f"{appinfo.APP_NAME} {man.version}: update feed", sha, body_file)
    back = _get_file(runner, repo, FEED_FILE)
    try:
        ok = back is not None and parse_manifest(json.loads(back[1].decode("utf-8"))).to_dict() == man.to_dict()
    except (ValueError, UnicodeDecodeError):
        ok = False
    if not ok:
        raise ReleaseError("latest.json was written but reading it back does not match; check it on GitHub")


def publish_plan(man: Manifest, folder: Path, repo: str = RELEASES_REPO) -> list[str]:
    """What a real publish runs, in order, as printable lines (the dry run)."""
    folder = Path(folder)
    v = man.version
    return [
        show(cmd_auth()),
        show(cmd_repo_view(repo)) + "    (must be public, branch main)",
        show(cmd_release_view(repo, v)) + "    (if it exists already: skip the upload, verify it)",
        show(cmd_release_create(repo, v, folder / asset_name(v), folder / "release-notes.md")),
        show(cmd_release_view(repo, v)) + "    (name, size, GitHub's SHA-256)",
        show(cmd_release_download(repo, v, "<temp folder>")) + "    (SHA-256 of the copy)",
        f"HEAD {asset_url(v, repo)}    (expect 200, {man.size} bytes)",
        show(cmd_file_get(repo, FEED_FILE)) + "    (current feed; refuse if it offers a newer version)",
        show(cmd_file_put(repo, FEED_FILE, folder / "feed-put.json")) + "    (ONLY after all checks above)",
        show(cmd_file_get(repo, FEED_FILE)) + "    (read back, must equal ours)",
    ]


def publish(manifest: Manifest, folder: Path, *, runner: Runner = run_gh, repo: str = RELEASES_REPO,
            root: Path = ROOT, head_fn=http_head, dry_run: bool = False,
            out: Callable[[str], None] = print) -> None:
    """Upload the installer, prove it, then point latest.json at it. Safe to re-run (resumes)."""
    folder = Path(folder)
    man = manifest
    expected_url = asset_url(man.version, repo)
    if man.url != expected_url:
        raise ReleaseError(f"latest.json's url must be the release asset {expected_url} (got {man.url}); "
                           "nothing uploaded")
    installer = folder / asset_name(man.version)
    notes = changelog_entry(root, man.version)
    if dry_run:
        out(f"DRY RUN: nothing is run or uploaded. A real publish of {man.version} runs:")
        for line in publish_plan(man, folder, repo):
            out("  " + line)
        out(f"  latest.json would be: {json.dumps(man.to_dict())}")
        return
    if not installer.is_file() or sha256_of(installer) != man.sha256:
        raise ReleaseError(f"{installer} is missing or does not match latest.json; nothing uploaded")
    _preflight(runner, repo)

    existing = runner(cmd_release_view(repo, man.version))
    if existing.returncode == 0:
        out(f"release {tag_for(man.version)} already exists: checking it instead of uploading again")
    elif not _not_found(existing):
        raise ReleaseError(f"could not check for release {tag_for(man.version)}: "
                           f"{existing.stderr.strip()[:400]}; nothing uploaded")
    else:
        notes_file = folder / "release-notes.md"
        notes_file.write_text(notes + "\n", encoding="utf-8")
        cmd = cmd_release_create(repo, man.version, installer, notes_file)
        r = runner(cmd)
        if r.returncode != 0:
            raise ReleaseError(
                f"uploading the installer failed; latest.json NOT changed (the app still offers the old "
                f"version).\n  {show(cmd)}\n  {(r.stderr or r.stdout).strip()[:400]}\n  If a half-made "
                f"release {tag_for(man.version)} now shows on GitHub, delete it there, then run publish again.")
        out(f"uploaded {installer.name} to {repo} release {tag_for(man.version)}")
    try:
        _verify_asset(runner, repo, man, head_fn)
    except ReleaseError as e:
        raise ReleaseError(f"{e}\n  latest.json NOT changed (the app still offers the old version). "
                           f"Delete release {tag_for(man.version)} on GitHub, then run publish again.")
    out(f"verified {asset_name(man.version)}: {man.size} bytes, SHA-256 {man.sha256[:12]}..., link answers")
    try:
        _update_feed(runner, repo, man, folder / "feed-put.json", out)
    except ReleaseError as e:
        raise ReleaseError(
            f"the installer IS published and verified, but latest.json was NOT updated, so nobody is "
            f"offered {man.version} yet.\n  {e}\n  Retry (safe, skips the upload): "
            f"python tools/release.py publish --folder {folder}")
    out(f"latest.json on {repo}@{FEED_BRANCH} now offers {man.version}")


# ---------------------------------------------------------------- one-time: create the releases repo

def init_repo(*, runner: Runner = run_gh, repo: str = RELEASES_REPO, seed_dir: Path = SEED_DIR,
              dry_run: bool = False, out: Callable[[str], None] = print) -> None:
    """Create the PUBLIC releases repo and put the seed files (README) on main.
    latest.json is NOT created here: the first real release writes it."""
    import tempfile
    seed_dir = Path(seed_dir)
    seeds = sorted(p for p in seed_dir.rglob("*") if p.is_file())
    if not seeds:
        raise ReleaseError(f"no seed files in {seed_dir}")
    if any(p.name.lower() == FEED_FILE for p in seeds):
        raise ReleaseError(f"{seed_dir} must not hold {FEED_FILE}: the first release creates it")
    rel_paths = [p.relative_to(seed_dir).as_posix() for p in seeds]
    if dry_run:
        out(f"DRY RUN: nothing is run. Creating {repo} would run:")
        out("  " + show(cmd_auth()))
        out("  " + show(cmd_repo_view(repo)) + "    (must NOT exist yet)")
        out("  " + show(cmd_repo_create(repo)))
        out("  " + show(cmd_repo_view(repo)) + "    (must be public, branch main)")
        for rp in rel_paths:
            out("  " + show(cmd_file_get(repo, rp)))
            out("  " + show(cmd_file_put(repo, rp, "<temp folder>/put.json")))
        return
    _gh(runner, cmd_auth(), "gh sign-in check (run 'gh auth login' first)")
    r = runner(cmd_repo_view(repo))
    if r.returncode == 0:
        raise ReleaseError(f"{repo} already exists; nothing done")
    if not _not_found(r):
        raise ReleaseError(f"could not check whether {repo} exists: {r.stderr.strip()[:400]}; nothing done")
    _gh(runner, cmd_repo_create(repo), f"creating {repo}")
    out(f"created public repo {repo}")
    _preflight(runner, repo)
    with tempfile.TemporaryDirectory(prefix="splitplus-seed-") as tmp:
        for p, rp in zip(seeds, rel_paths):
            cur = _get_file(runner, repo, rp)
            _put_file(runner, repo, rp, p.read_bytes(), f"Seed {rp}", cur[0] if cur else None,
                      Path(tmp) / "put.json")
            out(f"  wrote {rp}")
    out(f"{repo} is ready; the first release writes latest.json")


# ---------------------------------------------------------------- release

def release(installer: Path, url: str | None = None, notes: str = "", *, version: str | None = None,
            releases_dir: Path = RELEASES_DIR, installed: str | None | object = "detect",
            yes_first_prune: bool = False, publish_fn: Callable[[Manifest, Path], None] = publish,
            root: Path = ROOT, protect: list[Path] | None = None, dry_run: bool = False,
            out: Callable[[str], None] = print) -> Manifest:
    version = version or appinfo.VERSION
    if is_prerelease(version):
        raise ReleaseError(f"appinfo.VERSION is {version}, a pre-release; set the release number first")
    probs = drift_problems(root, version)
    if probs:
        raise ReleaseError("version drift:\n  " + "\n  ".join(probs))
    url = url or asset_url(version)
    notes = notes or changelog_entry(root, version)
    man = build_manifest(installer, url, notes, version)
    folder = Path(releases_dir) / version
    if dry_run:                                     # nothing copied, written, uploaded or pruned
        out(f"DRY RUN: would copy {Path(installer).name} and latest.json into {folder}")
        publish(man, folder, root=root, dry_run=True, out=out)
        out("  then cleanup (keep newest two + installed + feed)")
        return man
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / Path(installer).name
    if Path(installer).resolve() != dest.resolve():
        shutil.copy2(installer, dest)
    write_json(folder / "latest.json", man.to_dict())
    out(f"built {folder / 'latest.json'} (sha256 {man.sha256[:12]}..., {man.size} bytes)")
    publish_fn(man, folder)                         # raises on failure: nothing below runs
    out(f"published {version}")
    out("cleanup (keep newest two + installed + feed):")
    try:
        inst = installed_version() if installed == "detect" else installed
        prune(Path(releases_dir), inst, {version}, dry_run=False, yes_first_prune=yes_first_prune,
              protect=protect, out=out)
    except Exception as e:  # the release itself succeeded; a cleanup problem must not report it as refused
        out(f"published {version}; cleanup skipped ({e})")
    return man


# ---------------------------------------------------------------- command line

def _installed_arg(text: str | None):
    if text is None:
        return "detect"
    return None if text.lower() == "none" else text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="release.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    m = sub.add_parser("manifest")
    m.add_argument("--installer", required=True, type=Path)
    m.add_argument("--url", required=True)
    m.add_argument("--notes", default="")
    m.add_argument("--out", type=Path)
    p = sub.add_parser("prune")
    p.add_argument("--dry-run", action="store_true", required=True,
                   help="required: a real cleanup only runs at the end of a successful release")
    p.add_argument("--releases-dir", type=Path, default=RELEASES_DIR)
    p.add_argument("--installed")
    p.add_argument("--feed-version", action="append", default=[])
    r = sub.add_parser("release")
    r.add_argument("--installer", required=True, type=Path)
    r.add_argument("--url", help="default: the GitHub release asset in " + RELEASES_REPO)
    r.add_argument("--notes", default="", help="default: the CHANGELOG entry")
    r.add_argument("--releases-dir", type=Path, default=RELEASES_DIR)
    r.add_argument("--installed")
    r.add_argument("--yes-first-prune", action="store_true")
    r.add_argument("--dry-run", action="store_true", help="print every gh command; change nothing")
    pb = sub.add_parser("publish", help="(re)publish a release folder; resumes safely")
    pb.add_argument("--folder", required=True, type=Path, help="dist/releases/<version>")
    pb.add_argument("--dry-run", action="store_true")
    ir = sub.add_parser("init-repo", help="ONE-TIME: create the public releases repo")
    ir.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "check":
            probs = drift_problems()
            for x in probs:
                print("DRIFT:", x)
            print(f"version {appinfo.VERSION}: " + ("OK" if not probs else f"{len(probs)} problem(s)"))
            return 1 if probs else 0
        if a.cmd == "manifest":
            man = build_manifest(a.installer, a.url, a.notes)
            outp = a.out or a.installer.with_name("latest.json")
            write_json(outp, man.to_dict())
            print(f"wrote {outp}")
            return 0
        if a.cmd == "prune":
            inst = _installed_arg(a.installed)
            inst = installed_version() if inst == "detect" else inst
            prune(a.releases_dir, inst, set(a.feed_version), dry_run=True)
            return 0
        if a.cmd == "release":
            release(a.installer, a.url, a.notes, releases_dir=a.releases_dir,
                    installed=_installed_arg(a.installed), yes_first_prune=a.yes_first_prune,
                    dry_run=a.dry_run)
            return 0
        if a.cmd == "publish":
            mf = a.folder / FEED_FILE
            try:
                man = parse_manifest(json.loads(mf.read_text(encoding="utf-8")))
            except (OSError, ValueError) as e:
                raise ReleaseError(f"cannot read {mf}: {e}")
            publish(man, a.folder, dry_run=a.dry_run)
            return 0
        if a.cmd == "init-repo":
            init_repo(dry_run=a.dry_run)
            return 0
    except ReleaseError as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
