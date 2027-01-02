"""File locks held until the descriptor is closed."""
from __future__ import annotations

import errno
import os
import time

try:
    import fcntl
except ImportError:
    import msvcrt

    fcntl = None


def lock(fd: int, *, shared: bool = False, wait: bool = True) -> None:
    if fcntl is not None:
        mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
        fcntl.flock(fd, mode if wait else mode | fcntl.LOCK_NB)
        return

    # Windows enforces byte-range locks even on readers. Keep the locked byte well past
    # the end of our lock files so the data can still be read, written and truncated.
    before = os.lseek(fd, 0, os.SEEK_CUR)
    os.lseek(fd, 1 << 30, os.SEEK_SET)
    try:
        while True:
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                return
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                if not wait:
                    raise BlockingIOError(errno.EAGAIN, "file is locked") from exc
                time.sleep(0.05)
    finally:
        os.lseek(fd, before, os.SEEK_SET)
