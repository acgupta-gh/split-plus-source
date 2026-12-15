"""Updater tests against a real local feed (http.server on 127.0.0.1 in a thread)."""
import ast
import hashlib
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from splitplus import update
from splitplus.update import client, config
from splitplus.update.manifest import BadManifest, Manifest, is_newer, parse_manifest

PAYLOAD = b"MZ fake installer " + bytes(range(256)) * 2000     # ~512 KB, several chunks


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _manifest(version="2.1.0", url=None, body=PAYLOAD, **over) -> dict:
    d = {"app": "Split+", "version": version, "url": f"SplitPlus_Setup_{version}.exe" if url is None else url,
         "sha256": _sha(body), "size": len(body), "notes": "test"}
    d.update(over)
    return d


class Feed:
    """routes: path -> dict(body=bytes, status=int, length=int|None (Content-Length), send=int|None)"""

    def __init__(self):
        self.routes: dict[str, dict] = {}
        feed = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                r = feed.routes.get(self.path)
                if r is None:
                    self.send_error(404)
                    return
                body = r.get("body", b"")
                self.send_response(r.get("status", 200))
                length = r.get("length", len(body))
                if length is not None:
                    self.send_header("Content-Length", str(length))
                self.end_headers()
                self.wfile.write(body[: r.get("send", len(body))])
                self.wfile.flush()
                self.close_connection = True

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def put_json(self, path, data):
        self.routes[path] = {"body": json.dumps(data).encode()}


@pytest.fixture
def feed():
    f = Feed()
    yield f
    f.server.shutdown()
    f.server.server_close()


def _check(feed, current="2.0.0", **man):
    feed.put_json("/latest.json", _manifest(**man))
    feed.routes["/SplitPlus_Setup_2.1.0.exe"] = {"body": PAYLOAD}
    return update.check(feed.base + "/latest.json", current=current)


# ------------------------------------------------------------------ versions and check

def test_versions_compare_as_numbers():
    assert is_newer("2.0.10", "2.0.9")
    assert not is_newer("2.0.9", "2.0.10")
    assert is_newer("2.0.0", "2.0.0.dev0") and is_newer("2.0.0rc1", "2.0.0b2")
    assert not is_newer("2.0.0", "v2.0.0")


def test_newer_version_found_and_url_resolved(feed):
    r = _check(feed, current="2.0.0")
    assert r.status is update.CheckStatus.NEWER
    assert r.manifest.version == "2.1.0" and r.manifest.size == len(PAYLOAD)
    assert r.installer_url == feed.base + "/SplitPlus_Setup_2.1.0.exe"


@pytest.mark.parametrize("current", ["2.1.0", "2.2.0", "2.1.1", "3.0.0.dev0"])
def test_equal_or_older_feed_is_up_to_date(feed, current):
    assert _check(feed, current=current).status is update.CheckStatus.UP_TO_DATE


def test_missing_feed_is_quiet_no_info(feed, tmp_path):
    r = update.check(feed.base + "/latest.json", current="2.0.0")        # 404: repo not made yet
    assert r.status is update.CheckStatus.NO_INFO and "no update information" in r.why
    port = feed.base.rsplit(":", 1)[1]
    feed.server.shutdown(); feed.server.server_close()
    r = update.check(f"http://127.0.0.1:{port}/latest.json", current="2.0.0", timeout=2)   # offline
    assert r.status is update.CheckStatus.NO_INFO and "could not reach" in r.why
    r = update.check(str(tmp_path / "nofeed"), current="2.0.0")          # local folder, empty
    assert r.status is update.CheckStatus.NO_INFO


def test_unreadable_or_incomplete_manifest_is_no_info(feed):
    feed.routes["/latest.json"] = {"body": b"<html>not json"}
    assert update.check(feed.base + "/latest.json", current="2.0.0").status is update.CheckStatus.NO_INFO
    for bad in ({"sha256": "abc"}, {"size": 0}, {"size": "12"}, {"version": "two"}, {"url": ""}):
        feed.put_json("/latest.json", _manifest(**bad))
        r = update.check(feed.base + "/latest.json", current="2.0.0")
        assert r.status is update.CheckStatus.NO_INFO, bad


def test_plain_http_off_this_pc_is_refused():
    r = update.check("http://example.com/latest.json", current="2.0.0")
    assert r.status is update.CheckStatus.NO_INFO and "non-https" in r.why
    with pytest.raises(BadManifest):
        parse_manifest({"version": "2.0.0", "url": "x.exe", "sha256": "0" * 64})       # no size


def test_feed_url_default_settings_and_env(tmp_path, monkeypatch):
    monkeypatch.delenv(config.ENV_VAR, raising=False)
    s = tmp_path / "settings.json"
    assert update.feed_url(s) == update.DEFAULT_FEED_URL                  # no settings file
    assert "split-plus-releases" in update.DEFAULT_FEED_URL and update.DEFAULT_FEED_URL.startswith("https://")
    s.write_text("{broken", encoding="utf-8")
    assert update.feed_url(s) == update.DEFAULT_FEED_URL                  # garbled: still default
    s.write_text(json.dumps({update.CONFIG_KEY: "https://x.test/feed/latest.json"}), encoding="utf-8")
    assert update.feed_url(s) == update.DEFAULT_FEED_URL                  # not his releases: ignored (audit #7)
    mine = "https://raw.githubusercontent.com/acgupta-gh/split-plus-releases/test/latest.json"
    s.write_text(json.dumps({update.CONFIG_KEY: mine}), encoding="utf-8")
    assert update.feed_url(s) == mine
    monkeypatch.setenv(config.ENV_VAR, "D:\\feed")
    assert update.feed_url(s) == "D:\\feed"


# ------------------------------------------------------------------ download

def _files(d: Path):
    return sorted(p.name for p in d.iterdir()) if d.exists() else []


def test_download_verifies_and_names_the_file(feed, tmp_path):
    r = _check(feed)
    seen = []
    d = update.download(r, tmp_path, progress=lambda a, b: seen.append(a))
    assert d.status is update.DownloadStatus.OK, d.why
    assert d.path.name == "SplitPlus_Setup_2.1.0.exe" and d.path.read_bytes() == PAYLOAD
    assert _files(tmp_path) == ["SplitPlus_Setup_2.1.0.exe"] and seen[-1] == len(PAYLOAD)


def test_bad_hash_refused_and_file_removed(feed, tmp_path):
    r = _check(feed, sha256=_sha(b"something else"))
    d = update.download(r, tmp_path)
    assert d.status is update.DownloadStatus.FAILED and "checksum" in d.why
    assert _files(tmp_path) == []


def test_truncated_download_refused_and_file_removed(feed, tmp_path):
    r = _check(feed)
    # the server promises the full length but the connection drops halfway
    feed.routes["/SplitPlus_Setup_2.1.0.exe"] = {"body": PAYLOAD, "send": len(PAYLOAD) // 2}
    d = update.download(r, tmp_path)
    assert d.status is update.DownloadStatus.FAILED and _files(tmp_path) == []
    # a short file served honestly (its own Content-Length) is still short of the feed's size
    feed.routes["/SplitPlus_Setup_2.1.0.exe"] = {"body": PAYLOAD[:1000]}
    d = update.download(r, tmp_path)
    assert d.status is update.DownloadStatus.FAILED and _files(tmp_path) == []
    # no Content-Length at all and the body stops early
    feed.routes["/SplitPlus_Setup_2.1.0.exe"] = {"body": PAYLOAD[:1000], "length": None}
    d = update.download(r, tmp_path)
    assert d.status is update.DownloadStatus.FAILED and "incomplete" in d.why and _files(tmp_path) == []


def test_bigger_than_promised_refused(feed, tmp_path):
    r = _check(feed)
    feed.routes["/SplitPlus_Setup_2.1.0.exe"] = {"body": PAYLOAD + b"extra", "length": None}
    d = update.download(r, tmp_path)
    assert d.status is update.DownloadStatus.FAILED and "bigger" in d.why and _files(tmp_path) == []


def test_download_is_cancellable_off_the_ui_thread(feed, tmp_path, monkeypatch):
    monkeypatch.setattr(client, "CHUNK", 4096)
    r = _check(feed)
    started = threading.Event()

    def work(cancel):
        def prog(done, total):
            if done >= 4096 * 3:
                cancel.set()
        started.set()
        return update.download(r, tmp_path, cancel=cancel, progress=prog)

    job = update.Job(work)
    assert started.wait(5)
    res = job.wait(10)
    assert res.status is update.DownloadStatus.CANCELLED and _files(tmp_path) == []
    assert job._thread is not threading.current_thread()


def test_download_from_local_folder_feed(tmp_path):
    feed_dir = tmp_path / "feed"
    feed_dir.mkdir()
    (feed_dir / "SplitPlus_Setup_2.1.0.exe").write_bytes(PAYLOAD)
    (feed_dir / "latest.json").write_text(json.dumps(_manifest()), encoding="utf-8")
    r = update.check(str(feed_dir), current="2.0.0")
    assert r.status is update.CheckStatus.NEWER
    d = update.download(r, tmp_path / "dl")
    assert d.status is update.DownloadStatus.OK and d.path.read_bytes() == PAYLOAD


# ------------------------------------------------------------------ install

def _ready(tmp_path, version="2.1.0"):
    exe = tmp_path / f"SplitPlus_Setup_{version}.exe"
    exe.write_bytes(PAYLOAD)
    man = Manifest(version=version, url=exe.name, sha256=_sha(PAYLOAD), size=len(PAYLOAD))
    return exe, man


class Spy:
    def __init__(self):
        self.launched, self.quits = [], 0

    def launch(self, cmd):
        self.launched.append(cmd)

    def quit(self):
        self.quits += 1


def test_busy_refuses_install_and_runs_nothing(tmp_path):
    exe, man = _ready(tmp_path)
    spy = Spy()
    r = update.install(exe, man, is_busy=lambda: True, request_quit=spy.quit, launcher=spy.launch,
                       state_dir=tmp_path, current="2.0.0")
    assert r.status is update.InstallStatus.BUSY and r.why.startswith("Not now")
    # the verified download is kept for the next Update (audit F8, 2.9 audit)
    assert spy.launched == [] and spy.quits == 0 and exe.exists()
    assert not (tmp_path / client.PENDING_FILE).exists()


def test_busy_appearing_after_download_refuses(feed, tmp_path):
    busy = {"now": False}
    r = _check(feed)
    d = update.download(r, tmp_path)                         # not busy while downloading
    assert d.status is update.DownloadStatus.OK
    busy["now"] = True                                        # a job starts before he presses Install
    spy = Spy()
    res = update.install(d.path, r.manifest, is_busy=lambda: busy["now"], request_quit=spy.quit,
                         launcher=spy.launch, state_dir=tmp_path, current="2.0.0")
    assert res.status is update.InstallStatus.BUSY and spy.launched == [] and spy.quits == 0


def test_busy_appearing_right_before_launch_refuses(tmp_path):
    exe, man = _ready(tmp_path)
    answers = iter([False, True])                             # free at first, busy at the last check
    spy = Spy()
    r = update.install(exe, man, is_busy=lambda: next(answers), request_quit=spy.quit,
                       launcher=spy.launch, state_dir=tmp_path, current="2.0.0")
    assert r.status is update.InstallStatus.BUSY and spy.launched == [] and spy.quits == 0
    # the verified download is kept for the next Update (audit F8, 2.9 audit)
    assert not (tmp_path / client.PENDING_FILE).exists() and exe.exists()


def test_busy_check_that_fails_counts_as_busy(tmp_path):
    exe, man = _ready(tmp_path)
    spy = Spy()

    def broken():
        raise RuntimeError("no idea")

    r = update.install(exe, man, is_busy=broken, request_quit=spy.quit, launcher=spy.launch,
                       state_dir=tmp_path, current="2.0.0")
    assert r.status is update.InstallStatus.BUSY and spy.launched == []


def test_installer_changed_after_download_is_not_run(tmp_path):
    exe, man = _ready(tmp_path)
    exe.write_bytes(PAYLOAD[:-1] + b"X")                      # same size, different bytes
    spy = Spy()
    r = update.install(exe, man, is_busy=lambda: False, request_quit=spy.quit, launcher=spy.launch,
                       state_dir=tmp_path, current="2.0.0")
    assert r.status is update.InstallStatus.FAILED and "checksum" in r.why
    assert spy.launched == [] and not exe.exists()


def test_install_hands_over_closes_and_reports_next_launch(tmp_path, caplog):
    # At INFO, as in the app: below it the log call never builds a record, and the
    # KeyError that crashed the first start after the 2.3.0 update stayed hidden.
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.DEBUG, logger=client.log.name)
    exe, man = _ready(tmp_path)
    spy = Spy()
    r = update.install(exe, man, is_busy=lambda: False, request_quit=spy.quit, launcher=spy.launch,
                       state_dir=tmp_path, current="2.0.0")
    assert r.status is update.InstallStatus.LAUNCHED and spy.quits == 1
    cmd = spy.launched[0]
    assert cmd[0] == str(exe) and "/VERYSILENT" in cmd and "/RELAUNCH" in cmd
    assert any(a.startswith("/WAITPID=") for a in cmd)
    assert exe.exists()                                        # kept: it is running / the way back
    assert update.launch_report(tmp_path, current="2.1.0") == "Updated to 2.1.0."
    assert update.launch_report(tmp_path, current="2.1.0") == ""              # said once
    assert any(getattr(r, "report", "") == "Updated to 2.1.0." for r in caplog.records)


def test_unfinished_update_is_reported_with_installer_path(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.DEBUG, logger=client.log.name)
    exe, man = _ready(tmp_path)
    update.install(exe, man, is_busy=lambda: False, request_quit=lambda: None,
                   launcher=lambda c: None, state_dir=tmp_path, current="2.0.0")
    msg = update.launch_report(tmp_path, current="2.0.0")
    assert "did not finish" in msg and str(exe) in msg


def test_launch_failure_keeps_app_open(tmp_path):
    exe, man = _ready(tmp_path)
    quits = []

    def boom(cmd):
        raise OSError("blocked")

    r = update.install(exe, man, is_busy=lambda: False, request_quit=lambda: quits.append(1),
                       launcher=boom, state_dir=tmp_path, current="2.0.0")
    assert r.status is update.InstallStatus.FAILED and quits == []
    assert not (tmp_path / client.PENDING_FILE).exists()


def test_downloaded_installers_keep_two_plus_running(tmp_path):
    for v in ["1.9.0", "2.0.0", "2.0.9", "2.0.10", "2.1.0"]:
        (tmp_path / f"SplitPlus_Setup_{v}.exe").write_bytes(b"x")
    (tmp_path / "SplitPlus_Setup_2.2.0.exe.part").write_bytes(b"x")
    (tmp_path / "notes.txt").write_text("his")
    update.prune_downloads(tmp_path, current="2.0.0")
    assert _files(tmp_path) == ["SplitPlus_Setup_2.0.0.exe", "SplitPlus_Setup_2.0.10.exe",
                                "SplitPlus_Setup_2.1.0.exe", "notes.txt"]


def _extra_keys(call: ast.Call) -> list[str]:
    for kw in call.keywords:
        if kw.arg != "extra":
            continue
        v = kw.value
        if isinstance(v, ast.Dict):
            return [k.value for k in v.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
        if isinstance(v, ast.Call) and getattr(v.func, "id", "") == "dict":
            return [k.arg for k in v.keywords if k.arg]
    return []


def test_no_log_call_reuses_a_logrecord_field():
    """extra={"msg": ...} (or any LogRecord field) raises KeyError when the record is
    made: it crashed Split+ on the first start after the 2.3.0 update. Whole package."""
    reserved = set(vars(logging.LogRecord("n", 0, "p", 0, "m", None, None))) | {"message", "asctime"}
    root = Path(update.__file__).resolve().parents[1]
    bad = []
    for py in sorted(root.rglob("*.py")):
        for node in ast.walk(ast.parse(py.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                bad += [f"{py.relative_to(root)}:{node.lineno} {k}" for k in _extra_keys(node) if k in reserved]
    assert not bad, bad
