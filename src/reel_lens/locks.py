"""A lock that every reel-lens process and thread on this computer respects.

Several servers share one cache: Claude Desktop starts every extension twice (one for the chat,
one for Cowork and the Code tab), other apps may run reel-lens at the same time, and the MCP SDK
runs tool calls in parallel threads. When two of them download the same file at once, both write
the same partial file and one fails when the other renames it ("Unable to rename file").

The lock is an OS lock on a small file next to the work it guards. The OS releases it when the
holder exits or crashes, so a killed server never leaves a stale lock behind. Only the standard
library is used: fcntl.flock on macOS and Linux, msvcrt.locking on Windows. Both treat two open
handles of the same file as different owners, so threads of one process exclude each other too.
"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .log import log

POLL_S = 0.1

if os.name == "nt":
    import msvcrt

    def _try_lock(fd: int) -> bool:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(fd: int) -> bool:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


class LockTimeout(TimeoutError):
    """Someone else held the lock for longer than the caller wanted to wait."""


@contextmanager
def file_lock(path: Path, timeout_s: float, what: str) -> Iterator[None]:
    """Hold an exclusive lock on path (created if missing) while the block runs.

    Waits up to timeout_s for another holder, then raises LockTimeout. The file is left in
    place: deleting it could let a third process lock a new file while a waiter still holds the
    old one. Its time is refreshed on every use, so the cache cleanup only removes unused ones.
    """
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        deadline = time.monotonic() + timeout_s
        waited = False
        while not _try_lock(fd):
            if time.monotonic() >= deadline:
                raise LockTimeout(f"another reel-lens call is still busy with {what}")
            if not waited:
                log(f"waiting for another reel-lens call that is busy with {what}")
                waited = True
            time.sleep(POLL_S)
        try:
            try:
                os.utime(path)
            except OSError:
                pass
            yield
        finally:
            _unlock(fd)
    finally:
        os.close(fd)
