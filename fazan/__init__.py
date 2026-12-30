from __future__ import annotations

import os
import sys
from typing import Callable

if sys.platform == "win32":  # the file locks that pace the requests do not exist there
    sys.exit("Fazan does not run on Windows itself: install and run it in WSL")


short_receipts = False  # of saved files on the screen: in a command that somebody typed, without --json


def run_cli(fn: Callable[[], None]) -> None:
    """Run a CLI entry point, exiting quietly without a traceback when stdout is closed (e.g. piped to `head`)."""
    global short_receipts
    from fazan import receipt

    before, short_receipts = short_receipts, "--json" not in sys.argv
    receipt.said.clear()
    try:
        try:
            fn()
        finally:
            short_receipts = before
            sys.stdout.flush()
    except BrokenPipeError:
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
            os.close(devnull)
        except (OSError, ValueError, AttributeError):
            pass
        raise SystemExit(0)
