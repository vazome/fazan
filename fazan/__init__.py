from __future__ import annotations

import errno
import os
import stat
import sys
from typing import Callable

short_receipts = False  # of saved files on the screen: in a command that somebody typed, without --json


def run_cli(fn: Callable[[], None]) -> None:
    """Run a CLI entry point, exiting quietly without a traceback when stdout is closed (e.g. piped to `head`)."""
    global short_receipts
    from fazan import receipt

    if sys.platform == "win32":
        for stream in (sys.stdin, sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")

    before, short_receipts = short_receipts, "--json" not in sys.argv
    receipt.said.clear()
    try:
        try:
            fn()
        finally:
            short_receipts = before
            sys.stdout.flush()
    except OSError as exc:
        # The Windows C runtime can report EINVAL when a pipe reader closes.
        if not isinstance(exc, BrokenPipeError) and not (
            sys.platform == "win32" and exc.errno == errno.EINVAL
            and stat.S_ISFIFO(os.fstat(sys.stdout.fileno()).st_mode)
        ):
            raise
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
            os.close(devnull)
        except (OSError, ValueError, AttributeError):
            pass
        raise SystemExit(0)
