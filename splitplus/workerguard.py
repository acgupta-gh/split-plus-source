"""Worker processes end themselves when the app is gone.

Every process pool in Split+ uses Windows "spawn" workers. When the app exits
normally the pool shuts them down, but when the app is killed (Task Manager)
or crashes natively (MuPDF), nothing tells them: each worker waits forever for
its next job, holds the PDF open and keeps ~70 MB (seen on his PC: six
workers alive a day after their app had gone).

So every worker initializer calls exit_with_parent() first. It starts one
daemon thread that waits on the parent's process handle (the sentinel
multiprocessing already opened for this child, so a reused PID cannot fool it)
and ends the worker at once when the parent is gone. Polling with a timeout is
only a safety net; the wait itself wakes on the parent's death.
"""
from __future__ import annotations

import multiprocessing
import os
import threading

POLL_SECONDS = 0.5

_started = False


def step_back() -> None:
    """In a worker process: run below the window's priority, so a click is answered first even
    when every core is busy reading pages (19 Dec 2026: a page picture that takes 0.02 s waited
    3 s). Nothing is lost on a quiet PC. Best effort: never stops a worker."""
    try:
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
        k.SetPriorityClass(k.GetCurrentProcess(), 0x00004000)      # BELOW_NORMAL_PRIORITY_CLASS
    except Exception:  # noqa: BLE001
        pass


def exit_with_parent(poll: float = POLL_SECONDS) -> None:
    """In a worker process: end this process soon after its parent dies, and step_back().

    Safe to call more than once and in the app's own process (no parent
    process there, so it does nothing)."""
    global _started
    if _started:
        return
    parent = multiprocessing.parent_process()
    if parent is None:
        return
    _started = True
    step_back()

    def watch() -> None:
        try:
            while parent.is_alive():
                parent.join(poll)   # returns as soon as the parent's handle is signalled
        except Exception:  # noqa: BLE001 - cannot tell: never kill a worker on a guess
            return
        os._exit(0)                 # no clean-up to run: nobody is waiting for this worker

    threading.Thread(target=watch, name="splitplus-parent-watch", daemon=True).start()


def stop_workers(executor) -> None:
    """End a process pool's workers NOW, for a job that is being abandoned
    (cancelled, or an error left it unfinished), so they do not keep reading
    pages nobody will use. Python 3.14+ (ProcessPoolExecutor.terminate_workers);
    on older Pythons the normal shutdown still ends them after their current
    task. The pool cannot be used afterwards."""
    fn = getattr(executor, "terminate_workers", None)
    if fn is None:
        return
    try:
        fn()
    except Exception:  # noqa: BLE001 - best effort: shutdown() still follows
        pass


def helper_of_a_helper() -> tuple[int, int]:
    """(this worker's process id, the id of a worker it started itself), as the part search does
    (subsections\\apart.py). The packaged app's self-test calls it in a worker."""
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context
    with ProcessPoolExecutor(max_workers=1, mp_context=get_context("spawn"), initializer=exit_with_parent) as ex:
        return os.getpid(), ex.submit(os.getpid).result(timeout=60)
