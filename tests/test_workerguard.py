"""Worker processes must not outlive a killed app.

Seen on his PC: six spawn workers from a run the day before were still alive
(~70 MB each, the PDF held open) after their app had gone. A small "app" is
started here that builds a pool exactly as Split+ does (spawn context, the
real worker initializer), then it is hard-killed the way Task Manager would,
and every one of its workers must be gone within a few seconds.
"""
import os
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pymupdf
import pytest

ROOT = Path(__file__).resolve().parents[1]
DEADLINE = 5.0          # seconds after the kill; the guard normally takes well under 1

APP = textwrap.dedent('''
    import sys
    import time
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context


    def main():
        which, pdf = sys.argv[1], sys.argv[2]
        if which == "pages":
            from splitplus.engine import pages as M
            init, args = M._worker_init, (pdf,)
        else:
            from splitplus.quality import book as M
            init, args = M._init_worker, (pdf, False, False)
        ex = ProcessPoolExecutor(max_workers=2, mp_context=get_context("spawn"),
                                 initializer=init, initargs=args)
        for f in [ex.submit(time.sleep, 0.5) for _ in range(2)]:   # both workers busy: both start
            f.result()
        print("PIDS", *sorted(ex._processes), flush=True)
        time.sleep(120)                                            # idle pool, like the app between jobs


    if __name__ == "__main__":
        main()
''')


def _kernel32():
    import ctypes
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.WaitForSingleObject.restype = wintypes.DWORD
    k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    k.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    return k


@pytest.mark.skipif(sys.platform != "win32", reason="Windows spawn workers; the app ships for Windows only")
@pytest.mark.parametrize("which", ["pages", "book"])
def test_workers_exit_when_the_app_is_killed(tmp_path, which):
    SYNCHRONIZE, PROCESS_TERMINATE, WAIT_OBJECT_0 = 0x00100000, 0x0001, 0
    k = _kernel32()

    pdf = tmp_path / "book.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Chapter 1")
    doc.save(str(pdf))
    doc.close()
    script = tmp_path / "app.py"
    script.write_text(APP, encoding="utf-8")
    err = tmp_path / "app.err"

    env = dict(os.environ, PYTHONPATH=str(ROOT))
    with open(err, "w", encoding="utf-8") as errf:
        proc = subprocess.Popen([sys.executable, str(script), which, str(pdf)], cwd=str(ROOT), env=env,
                                stdout=subprocess.PIPE, stderr=errf, text=True)
    watchdog = threading.Timer(60, proc.kill)      # never hang the suite
    watchdog.start()
    handles = {}
    try:
        line = proc.stdout.readline()
        assert line.startswith("PIDS"), f"the test app did not start its pool: {err.read_text()!r}"
        pids = [int(p) for p in line.split()[1:]]
        assert len(pids) == 2 and os.getpid() not in pids
        for pid in pids:                           # hold a handle now, so a reused PID cannot fool the check
            h = k.OpenProcess(SYNCHRONIZE | PROCESS_TERMINATE, False, pid)
            assert h, f"worker {pid} not found before the kill"
            handles[pid] = h

        proc.kill()                                # Task Manager's "End task"
        proc.wait(10)
        t0 = time.monotonic()
        survivors = []
        for pid, h in handles.items():
            left = max(0.0, DEADLINE - (time.monotonic() - t0))
            if k.WaitForSingleObject(h, int(left * 1000)) != WAIT_OBJECT_0:
                survivors.append(pid)
        assert not survivors, f"workers {survivors} outlived the killed app by {DEADLINE} s"
    finally:
        watchdog.cancel()
        if proc.poll() is None:
            proc.kill()
        proc.stdout.close()
        for h in handles.values():                 # never leave a worker behind, pass or fail
            k.TerminateProcess(h, 1)
            k.CloseHandle(h)
