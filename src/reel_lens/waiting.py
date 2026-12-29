"""How long Whisper's computing threads wait for each other on Linux: long on a free computer, short on a busy one.

Those threads (GNU OpenMP) meet after every small step. One that is early goes round in a loop before it sleeps, because
waking up takes longer than the wait. Next to other programs that is fatal: the ones that go round keep the core from the one
they wait for. Half a minute of speech took 5 s, with one core busy elsewhere 19, and with two 58 or no end within 90 (model
small, 4 cores, December 2026). With SHORT it is 11 s with one or two cores busy, but on a free computer up to a fifth more.

The library reads the number of rounds once, when it is loaded. But it keeps to a second, short one for as long as it has more
threads than the computer has cores. So a few that only sleep switch it over, and their end switches it back.
"""

from __future__ import annotations

import ctypes
import importlib.util
import os
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .log import log

SHORT = 1000  # rounds: what the library takes with OMP_WAIT_POLICY=ACTIVE while it has more threads than there are cores
LONG = 20_000  # a fifth of a millisecond or less; ten times as many are no faster
PRESSURE = Path("/proc/pressure/cpu")  # since Linux 4.20, not everywhere: how long threads had to wait for a core
LOOK_S = 0.1  # between two looks at it
BUSY = 0.1  # share of that time. With one core busy elsewhere it is 0.12 to 0.25, else 0.01, and more only for moments
CALM_LOOKS = 3  # one after the other, before the threads wait long again
MOST_CORES = 16  # with more it stays with SHORT: switching takes a thread for each, and other programs rarely need them all

_lock = threading.Lock()
_transcriptions = 0
_done = threading.Event()


def _library() -> Path | None:
    """GNU OpenMP as it comes with CTranslate2, which is not loaded for this."""
    found = importlib.util.find_spec("ctranslate2")
    if found is None or not found.origin:
        return None
    return next(Path(found.origin).parent.parent.glob("ctranslate2.libs/libgomp*"), None)


def prepare() -> None:
    """Sets how long the threads wait. Before CTranslate2 is loaded, and never against what the user has set.

    Never the first without the second: alone it means 30 billion rounds."""
    if sys.platform != "linux" or {"OMP_WAIT_POLICY", "GOMP_SPINCOUNT"} & os.environ.keys():
        return
    can_switch = _waited() is not None and (os.cpu_count() or 1) <= MOST_CORES and _library()
    can_switch = can_switch and not {"OMP_THREAD_LIMIT", "OMP_DYNAMIC"} & os.environ.keys()  # may keep the threads few
    rounds = LONG if can_switch else SHORT
    os.environ.update(OMP_WAIT_POLICY="ACTIVE", GOMP_SPINCOUNT=str(rounds))


def _waited() -> float | None:
    """The seconds in which some thread on this computer had to wait for a core, since it started."""
    try:
        return int(PRESSURE.read_text().splitlines()[0].rpartition("total=")[2]) / 1e6
    except (OSError, ValueError, IndexError):
        return None


@contextmanager
def _short() -> Iterator[None]:
    """While this is open, there are more threads than cores."""
    run = ctypes.CDLL(str(_library())).GOMP_parallel
    there, over = threading.Event(), threading.Event()
    # Something each of them can do without any harm: to free nothing. After that they sleep until this thread ends.
    nothing = ctypes.cast(ctypes.CDLL(None).free, ctypes.c_void_p)

    def sleep() -> None:
        run(nothing, None, ctypes.c_uint((os.cpu_count() or 1) + 1), ctypes.c_uint(0))
        there.set()
        over.wait()

    sleeper = threading.Thread(target=sleep, name="more threads than cores", daemon=True)
    sleeper.start()
    there.wait()
    try:
        yield
    finally:
        over.set()
        sleeper.join()


def _switch(done: threading.Event) -> None:
    """Short until the computer has been free for a moment, and whenever it is not."""
    before, then = _waited(), time.monotonic()
    while not done.is_set():
        with _short():
            calm = 0
            while calm < CALM_LOOKS:
                if done.wait(LOOK_S):
                    return
                busy, before, then = _busy(before, then)
                calm = 0 if busy else calm + 1
        while not busy:
            if done.wait(LOOK_S):
                return
            busy, before, then = _busy(before, then)


def _busy(before: float | None, then: float) -> tuple[bool, float | None, float]:
    waited, now = _waited(), time.monotonic()
    known = waited is not None and before is not None
    return not known or waited - before > BUSY * (now - then), waited, now


@contextmanager
def as_the_computer_allows() -> Iterator[None]:
    """For the time of a transcription. Several at a time share one watch."""
    global _transcriptions, _done
    if os.environ.get("GOMP_SPINCOUNT") != str(LONG) or os.environ.get("OMP_WAIT_POLICY") != "ACTIVE":
        yield  # there is nothing to switch
        return
    with _lock:
        _transcriptions += 1
        if _transcriptions == 1:
            _done = threading.Event()
            threading.Thread(target=_watch, args=(_done,), name="how busy the computer is", daemon=True).start()
    try:
        yield
    finally:
        with _lock:
            _transcriptions -= 1
            if not _transcriptions:
                _done.set()


def _watch(done: threading.Event) -> None:
    try:
        _switch(done)
    except Exception as exc:  # it only saves time
        log(f"Whisper's threads wait long for each other, whatever else the computer does: {exc!r}")
