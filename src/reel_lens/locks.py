"""A lock that every reel-lens process and thread on this computer respects.

Several servers share one cache: Claude Desktop starts every extension twice (one for the chat,
one for Cowork and the Code tab), other apps may run reel-lens at the same time, and the MCP SDK
runs tool calls in parallel threads. When two of them download the same file at once, both write
the same partial file and one fails when the other renames it ("Unable to rename file").

Threads of one process wait for each other on a threading.Lock per path. Processes wait on an
OS lock on a small file next to the work it guards; the OS releases it when the holder exits or
crashes, so a killed server never leaves a stale lock behind. Only the standard library is used:
fcntl.flock on macOS and Linux, msvcrt.locking on Windows. (On a network drive Linux may turn
flock into a lock per process, which is why threads do not rely on it.)
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from weakref import WeakValueDictionary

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

    def _still_there(fd: int, path: Path) -> bool:
        return True  # Windows cannot delete or replace a file that is open here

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

    def _still_there(fd: int, path: Path) -> bool:
        """False if the cache cleanup deleted or replaced the file between open and lock."""
        try:
            now = os.stat(path)
        except FileNotFoundError:
            return False
        mine = os.fstat(fd)
        return (mine.st_dev, mine.st_ino) == (now.st_dev, now.st_ino)


class LockTimeout(TimeoutError):
    """Someone else held the lock for longer than the caller wanted to wait."""


# Holders and waiters keep a strong reference in file_lock. Once they are all
# done, a long-running server need not remember the path or its thread lock.
_thread_locks: WeakValueDictionary[str, threading.Lock] = WeakValueDictionary()
# WeakValueDictionary.setdefault can switch threads between looking up a key and inserting it.
_thread_locks_guard = threading.Lock()


def _thread_lock(path: Path) -> threading.Lock:
    key = os.path.normcase(os.path.abspath(path))
    with _thread_locks_guard:
        return _thread_locks.setdefault(key, threading.Lock())


def _wait_note(what: str) -> None:
    log(f"waiting for another reel-lens call that is busy with {what}")


_held: set[int] = set()  # descriptors that file_lock holds an OS lock on in this process
_held_guard = threading.Lock()


def release_all() -> None:
    """Unlock every OS lock that file_lock holds in this process, for a thread that is about to
    end it with os._exit, which skips the unlock at the end of the with block. The OS frees the
    locks of a process that has ended, but Windows not at once ("the time it takes for the
    operating system to unlock these locks depends upon available system resources", LockFileEx),
    so another process could still find the lock taken after this one had ended."""
    with _held_guard:
        for fd in _held:
            try:
                _unlock(fd)
            except OSError:
                pass
        _held.clear()


@contextmanager
def file_lock(path: Path, timeout_s: float, what: str) -> Iterator[None]:
    """Hold an exclusive lock on path (created if missing) while the block runs.

    Waits up to timeout_s for another holder, then raises LockTimeout. The file is left in
    place: deleting it could let a third process lock a new file while a waiter still holds the
    old one. Its time is refreshed on every use, so the cache cleanup only removes unused ones.
    """
    deadline = time.monotonic() + timeout_s
    busy = LockTimeout(f"another reel-lens call is still busy with {what}")
    in_process = _thread_lock(path)
    waited = False
    if not in_process.acquire(blocking=False):
        _wait_note(what)
        waited = True
        if not in_process.acquire(timeout=max(0.0, deadline - time.monotonic())):
            raise busy
    try:
        while True:
            fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
            try:
                while True:
                    with _held_guard:  # so release_all never misses a lock just taken
                        if _try_lock(fd):
                            _held.add(fd)
                            break
                    if time.monotonic() >= deadline:
                        raise busy
                    if not waited:
                        _wait_note(what)
                        waited = True
                    time.sleep(POLL_S)
                if not _still_there(fd, path):
                    continue  # the file went away while we waited: lock the one at path now
                try:
                    os.utime(path)
                except OSError:
                    pass
                yield
                return
            finally:
                with _held_guard:
                    locked = fd in _held  # not when release_all has unlocked it already
                    _held.discard(fd)
                if locked:
                    _unlock(fd)
                os.close(fd)
    finally:
        in_process.release()
