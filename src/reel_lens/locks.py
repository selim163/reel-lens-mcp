"""A lock that every reel-lens process and thread on this computer respects.

Several servers share one cache: Claude Desktop starts every extension twice (one for the chat,
one for Cowork and the Code tab), other apps may run reel-lens at the same time, and the MCP SDK
runs tool calls in parallel threads. When two of them download the same file at once, both write
the same partial file and one fails when the other renames it ("Unable to rename file").

Threads of one process wait for each other on a threading.Lock per path. Processes wait on an
OS lock on a small file next to the work it guards; the OS releases it when the holder exits or
crashes, so a killed server never leaves a stale lock behind. Only the standard library is used:
fcntl.flock on macOS and Linux, msvcrt.locking on Windows. (On a network drive Linux may turn
flock into a lock per process, which is why threads do not rely on it; some network drives have no
file locks at all, see file_lock.)
"""

from __future__ import annotations

import errno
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

    # A byte someone else locked is EACCES. The C runtime turns Windows' "not supported" into EINVAL.
    _NO_LOCKS = {errno.EINVAL}

    def _lock_now(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

    def _still_there(fd: int, path: Path) -> bool:
        return True  # Windows cannot delete or replace a file that is open here

else:
    import fcntl

    # What flock says on a drive without file locks (NFS without a lock service, some SMB and FUSE drives).
    _NO_LOCKS = {errno.ENOLCK, errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS}

    def _lock_now(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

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


class NoFileLocks(OSError):
    """The drive has no file locks, so nobody can hold one there."""


def _try_lock(fd: int) -> bool:
    """True if this call has the lock now, False if someone else has it. Raises NoFileLocks."""
    try:
        _lock_now(fd)
    except OSError as exc:
        if exc.errno in _NO_LOCKS:
            raise NoFileLocks(exc.errno, "this drive has no file locks") from exc
        return False
    return True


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


@contextmanager
def file_lock(path: Path, timeout_s: float, what: str, *, without_file_locks: bool = True) -> Iterator[int]:
    """Hold an exclusive lock on path (created if missing) while the block runs.

    Waits up to timeout_s for another holder, then raises LockTimeout. The file is left in
    place: deleting it could let a third process lock a new file while a waiter still holds the
    old one. Its time is refreshed on every use, so the cache cleanup only removes unused ones.
    The block gets the open file, because Windows lets nothing else read or write it meanwhile.

    On a drive without file locks the block runs with the lock between this process's threads alone:
    a second process may do the same work again, but the work gets done. Where that is not good enough
    (updater.py: an instance must not change what another one runs), without_file_locks=False raises
    LockTimeout there.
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
            locked = held = False
            try:
                while True:
                    try:
                        locked = _try_lock(fd)
                        held = not locked
                    except NoFileLocks as exc:
                        if not without_file_locks:
                            raise busy from exc
                        if not held:  # else someone had it a moment ago: the drive has locks, this is a passing error
                            log(f"{exc.strerror}: another reel-lens process could be busy with {what} too")
                            break
                    if locked:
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
                yield fd
                return
            finally:
                if locked:
                    _unlock(fd)
                os.close(fd)
    finally:
        in_process.release()
