"""python -m splitplus [--demo] [book.pdf ...]"""
import multiprocessing
import sys


def run() -> int:
    multiprocessing.freeze_support()  # page checks use worker processes; needed in the packaged app
    from splitplus.ui.app import main
    return main(sys.argv[1:])


if __name__ == "__main__":  # worker processes re-import this module; only the real start runs the app
    raise SystemExit(run())
