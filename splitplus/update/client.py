"""Check, download, verify and hand over to the installer. No Qt here.

Every function is blocking and meant to run OFF the screen's thread (see
`Job`). Every failure comes back as a plain result with a reason; nothing here
raises to the caller and nothing here shows a dialog.

The house standard (he never closes an app by hand):
  1. Update = download, verify checksum AND size, then the app closes itself,
     the installer runs silently and reopens the app.
  2. Refuse while a job is running ("Not now", with the reason). Checked when
     Install is pressed and AGAIN right before the installer starts
     (1.5.3's updater had no busy check at all).
  3. On the next launch say what happened (`launch_report`), and keep the
     previous installer as the way back.

The hand-over to the installer (what the installer build must honour) is in
installer\\UNINSTALL.md, section "Update hand-over".
"""
from __future__ import annotations

import enum
import hashlib
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import urljoin, urlparse

from .. import appinfo
from ..log import get_logger
from . import config
from .manifest import BadManifest, Manifest, is_newer, parse_manifest, parse_version

log = get_logger("update")

USER_AGENT = "SplitPlus-Updater/2"
MANIFEST_MAX_BYTES = 64 * 1024
CHUNK = 256 * 1024
_LOOPBACK = {"127.0.0.1", "localhost", "::1"}
INSTALLER_PREFIX = "SplitPlus_Setup_"
PENDING_FILE = "update_pending.json"


def installer_args(pid: int | None = None) -> list[str]:
    """Silent install, wait for THIS process to exit, then reopen the app."""
    return ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
            f"/WAITPID={pid if pid is not None else os.getpid()}", "/RELAUNCH"]


# ---------------------------------------------------------------- results

class CheckStatus(enum.Enum):
    NEWER = "newer"
    UP_TO_DATE = "up_to_date"
    NO_INFO = "no_info"          # feed missing, offline, unreadable: QUIET, never an error dialog


@dataclass(frozen=True)
class CheckResult:
    status: CheckStatus
    current: str
    manifest: Manifest | None = None
    installer_url: str = ""      # resolved absolute URL or local path
    why: str = ""


class DownloadStatus(enum.Enum):
    OK = "ok"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class DownloadResult:
    status: DownloadStatus
    path: Path | None = None
    why: str = ""


class InstallStatus(enum.Enum):
    LAUNCHED = "launched"        # installer started; the app has been asked to close
    BUSY = "busy"                # "Not now": a job is running
    FAILED = "failed"


@dataclass(frozen=True)
class InstallResult:
    status: InstallStatus
    why: str = ""


class _Cancelled(Exception):
    pass


# ---------------------------------------------------------------- where things are

def _is_remote(text: str) -> bool:
    return urlparse(text).scheme.lower() in ("http", "https", "ftp", "ftps", "file")


def _check_remote(url: str) -> None:
    """https anywhere; plain http only to this PC. Raises ValueError otherwise."""
    p = urlparse(url)
    scheme = p.scheme.lower()
    if scheme == "https":
        return
    if scheme == "http" and (p.hostname or "").lower() in _LOOPBACK:
        return
    raise ValueError(f"refusing a non-https address: {url}")


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects (GitHub release downloads redirect) but never to plain http."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_remote(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SafeRedirect)


def _open(url: str, timeout: float):
    _check_remote(url)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"})
    return _opener.open(req, timeout=timeout)


def _manifest_location(feed: str) -> str:
    if _is_remote(feed):
        return feed if feed.lower().endswith(".json") else feed.rstrip("/") + "/latest.json"
    p = Path(feed)
    return str(p if p.suffix.lower() == ".json" else p / "latest.json")


def _resolve_installer(manifest_loc: str, url: str) -> str:
    if _is_remote(manifest_loc):
        full = urljoin(manifest_loc, url)          # relative names sit beside latest.json
        _check_remote(full)                         # a web feed may not point at local files
        return full
    if _is_remote(url):
        _check_remote(url)
        return url
    p = Path(url)
    return str(p if p.is_absolute() else Path(manifest_loc).parent / p)


# ---------------------------------------------------------------- check

def check(feed: str | None = None, current: str = appinfo.VERSION, timeout: float = 10.0) -> CheckResult:
    """Ask the feed whether a newer version exists. Never raises."""
    feed = (feed or config.feed_url()).strip()
    try:
        loc = _manifest_location(feed)
        if _is_remote(loc):
            with _open(loc, timeout) as resp:
                raw = resp.read(MANIFEST_MAX_BYTES + 1)
        else:
            raw = Path(loc).read_bytes()
        if len(raw) > MANIFEST_MAX_BYTES:
            raise BadManifest("latest.json is too large")
        man = parse_manifest(json.loads(raw.decode("utf-8")))
        installer = _resolve_installer(loc, man.url)
    except urllib.error.HTTPError as e:
        why = ("no update information published yet" if e.code == 404
               else f"the update feed answered {e.code}")
        return _no_info(current, why, feed)
    except FileNotFoundError:
        return _no_info(current, "no update information published yet", feed)
    except (BadManifest, ValueError, UnicodeDecodeError) as e:
        return _no_info(current, f"update information unreadable: {e}", feed)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return _no_info(current, f"could not reach the update feed: {getattr(e, 'reason', e)}", feed)
    try:
        newer = is_newer(man.version, current)
    except ValueError:
        return _no_info(current, f"this copy's version {current!r} is not a version number", feed)
    status = CheckStatus.NEWER if newer else CheckStatus.UP_TO_DATE
    log.info("update check", extra={"feed": feed, "current": current, "offered": man.version, "status": status.value})
    return CheckResult(status, current, man, installer)


def _no_info(current: str, why: str, feed: str) -> CheckResult:
    log.info("update check: no info", extra={"feed": feed, "why": why})
    return CheckResult(CheckStatus.NO_INFO, current, why=why)


# ---------------------------------------------------------------- download

def downloads_dir() -> Path:
    p = appinfo.data_dir() / "updates"
    p.mkdir(parents=True, exist_ok=True)
    return p


def download(found: CheckResult, dest_dir: Path | None = None, cancel=None,
             progress: Callable[[int, int], None] | None = None, timeout: float = 30.0) -> DownloadResult:
    """Download to a .part file, check size and SHA-256, and only then give it its
    real name. On any failure the .part file is removed and nothing is run."""
    man = found.manifest
    if found.status is not CheckStatus.NEWER or man is None:
        return DownloadResult(DownloadStatus.FAILED, why="no newer version to download")
    dest_dir = Path(dest_dir) if dest_dir is not None else downloads_dir()
    dest_dir.mkdir(parents=True, exist_ok=True)
    final = dest_dir / f"{INSTALLER_PREFIX}{man.version}.exe"     # our name, not the server's
    if final.is_file() and not verify_file(final, man.sha256, man.size):
        # downloaded and verified before (e.g. the install was refused as busy): reuse it
        log.info("update already downloaded and verified", extra={"version": man.version,
                                                                   "path": str(final)})
        if progress:
            progress(man.size, man.size)
        return DownloadResult(DownloadStatus.OK, final)
    part = final.with_name(final.name + ".part")
    h = hashlib.sha256()
    done = 0

    def take(chunk: bytes, out) -> None:
        nonlocal done
        if cancel is not None and cancel.is_set():
            raise _Cancelled()
        done += len(chunk)
        if done > man.size:
            raise ValueError("the download is bigger than the feed promised")
        h.update(chunk)
        out.write(chunk)
        if progress:
            progress(done, man.size)

    try:
        with part.open("wb") as out:
            src = found.installer_url
            if _is_remote(src):
                with _open(src, timeout) as resp:
                    length = resp.headers.get("Content-Length")
                    if length is not None and length.isdigit() and int(length) != man.size:
                        raise ValueError(f"the server's file is {length} bytes, the feed says {man.size}")
                    while chunk := resp.read(CHUNK):
                        take(chunk, out)
            else:
                with open(src, "rb") as fh:
                    while chunk := fh.read(CHUNK):
                        take(chunk, out)
        if cancel is not None and cancel.is_set():
            raise _Cancelled()
        if done != man.size:
            raise ValueError(f"download incomplete: {done} of {man.size} bytes")
        if h.hexdigest() != man.sha256:
            raise ValueError("the downloaded file's checksum does not match the feed")
        os.replace(part, final)
    except _Cancelled:
        _remove(part)
        log.info("update download cancelled", extra={"version": man.version})
        return DownloadResult(DownloadStatus.CANCELLED, why="cancelled")
    except Exception as e:  # network, disk, size, checksum: all end the same safe way
        _remove(part)
        why = str(getattr(e, "reason", "") or e) or type(e).__name__
        log.warning("update download refused", extra={"version": man.version, "why": why})
        return DownloadResult(DownloadStatus.FAILED, why=why)
    log.info("update downloaded and verified", extra={"version": man.version, "path": str(final)})
    return DownloadResult(DownloadStatus.OK, final)


def verify_file(path: Path, sha256: str, size: int) -> str:
    """'' when the file is exactly what the feed promised, else the reason."""
    try:
        if path.stat().st_size != size:
            return "the installer's size changed since it was checked"
        h = hashlib.sha256()
        with path.open("rb") as fh:
            while chunk := fh.read(CHUNK):
                h.update(chunk)
    except OSError as e:
        return f"the installer cannot be read: {e}"
    return "" if h.hexdigest() == sha256 else "the installer's checksum changed since it was checked"


def _remove(p: Path) -> None:
    try:
        p.unlink(missing_ok=True)
    except OSError:
        log.warning("could not remove update file", extra={"path": str(p)})


# ---------------------------------------------------------------- install

def _launch_detached(cmd: list[str]) -> None:
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(cmd, creationflags=flags, close_fds=True)


def install(installer: Path, manifest: Manifest, is_busy: Callable[[], bool],
            request_quit: Callable[[], None], *, launcher: Callable[[list[str]], None] | None = None,
            state_dir: Path | None = None, current: str = appinfo.VERSION) -> InstallResult:
    """Hand over to the installer and ask the app to close itself.

    `is_busy` is the app's own "is a job running?" (analysis, export...). It is
    asked twice: now, and again immediately before the installer starts. Busy
    (or a busy check that fails) means "Not now"; the verified download is KEPT, so
    the next Update does not fetch it again (audit F8; old ones are pruned at launch).
    """
    installer = Path(installer)

    def busy() -> bool:
        try:
            return bool(is_busy())
        except Exception:
            log.exception("busy check failed; treating as busy")
            return True

    not_now = "Not now: a job is running. Update when it has finished."
    if busy():
        return InstallResult(InstallStatus.BUSY, not_now)
    problem = verify_file(installer, manifest.sha256, manifest.size)
    if problem:
        _remove(installer)
        log.warning("update install refused", extra={"why": problem})
        return InstallResult(InstallStatus.FAILED, problem)
    state_dir = Path(state_dir) if state_dir is not None else appinfo.data_dir()
    pending = state_dir / PENDING_FILE
    pending.write_text(json.dumps({"from": current, "to": manifest.version, "installer": str(installer),
                                   "time": time.strftime("%Y-%m-%d %H:%M:%S")}), encoding="utf-8")
    if busy():                                     # a job may have started while we verified
        _remove(pending)
        return InstallResult(InstallStatus.BUSY, not_now)
    try:
        (launcher or _launch_detached)([str(installer), *installer_args()])
    except Exception as e:
        _remove(pending)
        log.exception("could not start the installer")
        return InstallResult(InstallStatus.FAILED, f"could not start the installer: {e}")
    log.info("installer started; asking the app to close", extra={"to": manifest.version})
    try:
        request_quit()
    except Exception:
        log.exception("request_quit failed")
    return InstallResult(InstallStatus.LAUNCHED)


# ---------------------------------------------------------------- next launch

def launch_report(state_dir: Path | None = None, current: str = appinfo.VERSION,
                  downloads: Path | None = None) -> str:
    """Call once at start-up. Returns the line to show ("" when there was no update)."""
    state_dir = Path(state_dir) if state_dir is not None else appinfo.data_dir()
    pending = state_dir / PENDING_FILE
    if not pending.exists():
        return ""
    try:
        rec = json.loads(pending.read_text(encoding="utf-8"))
        target = str(rec.get("to", ""))
        ok = parse_version(current) == parse_version(target)
    except (OSError, ValueError, AttributeError):
        rec, target, ok = {}, "", False
    _remove(pending)
    if ok:
        msg = f"Updated to {target}."
    else:
        where = rec.get("installer", "") if isinstance(rec, dict) else ""
        msg = (f"The update to {target or 'the new version'} did not finish; still on {current}."
               + (f" The installer is at {where}." if where else ""))
    # "msg" is a LogRecord field: extra={"msg": ...} raised KeyError and crashed
    # the first start after the 2.3.0 update (8 Dec 2026); tests ran below INFO.
    log.info("launch report", extra={"report": msg})
    prune_downloads(downloads if downloads is not None else (state_dir / "updates"), current)
    return msg


def prune_downloads(folder: Path, current: str, keep: int = 2) -> list[Path]:
    """Keep the newest `keep` downloaded installers (plus the running version's, the
    way back); remove older ones and any leftover .part files. Only our own
    SplitPlus_Setup_<version>.exe names in our own folder are touched."""
    removed: list[Path] = []
    if not folder.is_dir():
        return removed
    found: list[tuple[tuple, Path, str]] = []
    for p in folder.iterdir():
        if not p.is_file() or not p.name.startswith(INSTALLER_PREFIX):
            continue
        if p.name.endswith(".exe.part"):
            _remove(p)
            removed.append(p)
            continue
        ver = p.name[len(INSTALLER_PREFIX):-len(".exe")] if p.name.endswith(".exe") else ""
        try:
            found.append((parse_version(ver), p, ver))
        except ValueError:
            continue
    found.sort(reverse=True)
    for i, (key, p, ver) in enumerate(found):
        if i < keep or ver == current:
            continue
        _remove(p)
        removed.append(p)
    return removed


# ---------------------------------------------------------------- off the UI thread

class Job:
    """Run `work(cancel_event)` on a worker thread.

        job = Job(lambda cancel: download(found, cancel=cancel), on_done=show)
        job.cancel()            # e.g. the Cancel button

    `on_done` runs on the WORKER thread. Never touch Qt objects in it directly:
    hand the result to the UI thread (a queued signal / the window's post()).
    """

    def __init__(self, work: Callable[[threading.Event], object],
                 on_done: Callable[[object], None] | None = None):
        self._cancel = threading.Event()
        self.result: object = None
        self._done = threading.Event()

        def run() -> None:
            try:
                self.result = work(self._cancel)
            except Exception as e:  # functions here do not raise; belt and braces
                log.exception("update job failed")
                self.result = e
            finally:
                self._done.set()
            if on_done:
                on_done(self.result)

        self._thread = threading.Thread(target=run, name="splitplus-update", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        self._cancel.set()

    def wait(self, timeout: float | None = None) -> object:
        self._done.wait(timeout)
        return self.result
