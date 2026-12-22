"""Everything FFmpeg does with a media file, in a process of its own.

    python -P -m reel_lens.reader <file>

How much memory a file takes shows only while FFmpeg reads and decodes it, and nothing in the server can stop it
there. So another process does it. It ends itself when it takes more memory than MOST_BYTES, the server ends it when a
job takes too long, and it ends with the server. The server sends a line of JSON for each job and gets one back for each
result, followed by the picture or the sound, and one at the end. Where such a process doesn't start, the server reads
files itself, as it did before there was one. Once one has begun, only its answers count.
"""

from __future__ import annotations

import functools
import json
import math
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .config import OWN_FILE_S
from .frames import Crop, Frame, MediaInfo, SceneSelection, TooMuch, TooSlow, UnsupportedFormat
from .log import log

MOST_BYTES = 4 << 30  # 8K video takes up to 3 GB; the lists of an MP4 of ten hours at 60 pictures a second 0.2 GB
# How long the server waits, by the clock. Each is far more than the job takes on a slow computer or drive.
OPEN_SECONDS = 60.0
SCENES_SECONDS = 30.0  # the search ends itself after frames.SCAN_SECONDS, but not in the middle of a picture
STILLS_SECONDS = 240.0  # most apps have given up on the call by then
READ_SECONDS = 600.0

BEGUN = b"begun\n"  # what the process says first, once everything it needs is there
TOO_LARGE = 77  # exit code; Python and the systems have their own meanings for the low ones
KILLED = -9  # what a process ends with that Linux or macOS stopped because the memory ran out


# --- in the server ---


def read_through(path: Path | str) -> None:
    """Like frames.read_through: once, before another program reads the file."""
    list(_ask(path, "read_through", READ_SECONDS))


def probe(path: Path | str) -> MediaInfo:
    """Like frames.probe."""
    [(info, _)] = _ask(path, "probe", OPEN_SECONDS)
    return MediaInfo(**info)


def pick_scenes(path: Path | str, duration: float, count: int) -> SceneSelection | None:
    """Like frames.pick_scenes."""
    [(found, _)] = _ask(path, "pick_scenes", SCENES_SECONDS, duration, count)
    return SceneSelection(**found) if found else None


def extract_frames(path: Path | str, seconds: list[float], max_side: int, crop: Crop | None = None) -> list[Frame]:
    """Like frames.extract_frames. Raises TooSlow with the stills made so far."""
    made: list[Frame] = []
    try:
        for facts, jpeg in _ask(path, "extract_frames", STILLS_SECONDS, seconds, max_side, crop):
            made.append(Frame(jpeg=bytes(jpeg), **facts))
    except TooSlow:
        raise TooSlow(
            f"Decoding was stopped after {STILLS_SECONDS / 60:g} minutes, before all frames were ready. "
            "Ask for fewer frames at once.",
            made,
        ) from None
    return made


def load_audio(path: Path | str, limit_s: float = math.inf):
    """Like transcribe.decode_audio."""
    import numpy as np

    [(_, samples)] = _ask(path, "load_audio", OPEN_SECONDS + min(limit_s, OWN_FILE_S) / 4, limit_s)
    return np.frombuffer(samples, dtype=np.float32)


_kept: ContextVar[dict[str, _Reader] | None] = ContextVar("kept", default=None)


@contextmanager
def one_process():
    """Let the jobs for a file in this block share a process, which ends with the block at the latest."""
    kept: dict[str, _Reader] = {}
    before = _kept.set(kept)
    try:
        yield
    finally:
        _kept.reset(before)
        for reader in kept.values():
            reader.close()


def _ask(path: Path | str, job: str, seconds: float, *arguments) -> Iterator[tuple[Any, bytes | bytearray]]:
    """The results of a job. Raises what the job raised, PyAV's errors as ValueError, and TooMuch."""
    name, kept = str(path), _kept.get()
    reader = kept.pop(name, None) if kept else None
    try:
        reader = reader or _Reader(name)
        yield from reader.do(job, seconds, arguments)
    except _NoProcess as exc:
        log(f"no process of its own for reading a file, so the server reads it: {exc}")
        yield from _do(name, job, *arguments)
    finally:
        # After read_through and load_audio comes another file or a long time without one.
        if reader and reader.ready and kept is not None and job not in ("read_through", "load_audio"):
            kept[name] = reader
        elif reader:
            reader.close()


class _NoProcess(Exception):
    """No such process has ever begun here."""


_works = False  # whether one has


class _Reader:
    """The process that reads one file."""

    def __init__(self, path: str):
        self.ready = self._begun = self._late = False
        try:
            if not sys.executable:
                raise FileNotFoundError("Python doesn't say where it is")
            # -P: the working folder must not stand in for a module.
            self._process = subprocess.Popen(
                [sys.executable, "-P", "-m", "reel_lens.reader", path],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,  # never this process's stdout, which carries the MCP protocol
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as exc:
            if _works:
                raise
            raise _NoProcess(repr(exc)) from exc

    def do(self, job: str, seconds: float, arguments: tuple) -> Iterator[tuple[Any, bytearray]]:
        self.ready = False
        timer = threading.Timer(seconds, self._stop)
        timer.daemon = True
        timer.start()
        try:
            self._send(json.dumps([job, *arguments]).encode() + b"\n")
            while True:
                answer = self._answer()
                if answer is None:
                    raise self._end(seconds)
                if "result" not in answer:
                    break
                yield answer["result"], answer["data"]
        finally:
            timer.cancel()
        self.ready = not self._late
        if "error" in answer:
            name, text = answer["error"]
            raise {"TimeoutError": TimeoutError, "TooMuch": TooMuch, "UnsupportedFormat": UnsupportedFormat}.get(
                name, ValueError
            )(text)

    def _send(self, data: bytes) -> None:
        with suppress(OSError):  # it has ended: there will be no answer
            self._process.stdin.write(data)
            self._process.stdin.flush()

    def _answer(self) -> dict[str, Any] | None:
        """What the process says next, with the data that follow, or None when it has ended."""
        global _works
        pipe = self._process.stdout
        if not self._begun:
            self._begun = pipe.readline() == BEGUN
            _works = _works or self._begun
        line = pipe.readline()
        if not line.endswith(b"\n"):
            return None
        answer = json.loads(line)
        answer["data"] = bytearray(answer.get("size", 0))
        with memoryview(answer["data"]) as rest:
            while rest:
                count = pipe.readinto(rest)
                if not count:
                    return None
                rest = rest[count:]
        return answer

    def _stop(self) -> None:
        self._late = True
        with suppress(OSError):
            self._process.stdin.close()  # in a virtual environment on Windows, Python is a process below this one
        self._process.kill()

    def _end(self, seconds: float) -> Exception:
        code = self._process.wait()
        if self._late:
            return TooSlow(
                f"Reading the file took longer than {seconds:g} seconds. Copy it to a faster drive, or try again "
                "when the computer is less busy."
            )
        if code in (TOO_LARGE, KILLED):
            return TooMuch(
                f"The file is too large for reel-lens: reading it takes more than {MOST_BYTES >> 30} GB of memory. "
                "If it plays locally, re-export it as MP4, in a smaller size."
            )
        if not _works:
            return _NoProcess(f"exit code {code}")
        log(f"the process that read a file ended with exit code {code}")
        return TooMuch("FFmpeg can't read this file. If it plays locally, re-export it as MP4.")

    def close(self) -> None:
        with suppress(OSError), self._process:
            self._process.kill()


# --- in the process ---


def _do(path: str, job: str, *arguments) -> Iterator[tuple[Any, bytes]]:
    """Do a job: each result in a form JSON has, and the picture or sound that belongs to it."""
    from . import frames

    if job == "read_through":
        frames.read_through(path)
    elif job == "probe":
        yield asdict(frames.probe(path)), b""
    elif job == "pick_scenes":
        found = frames.pick_scenes(path, *arguments)
        yield found and asdict(found), b""
    elif job == "extract_frames":
        for frame in frames.stills(path, *arguments):
            yield {"seconds": frame.seconds, "width": frame.width, "height": frame.height}, frame.jpeg
    elif job == "load_audio":
        from .transcribe import decode_audio

        yield None, decode_audio(path, *arguments).view("uint8")


def _memory() -> int:
    """The most memory this process has held so far, in bytes."""
    return _meter()()


@functools.cache
def _meter() -> Callable[[], int]:
    import ctypes

    if sys.platform == "win32":
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (name, ctypes.c_size_t)
                for name in (
                    "PeakWorkingSetSize",
                    "WorkingSetSize",
                    "QuotaPeakPagedPoolUsage",
                    "QuotaPagedPoolUsage",
                    "QuotaPeakNonPagedPoolUsage",
                    "QuotaNonPagedPoolUsage",
                    "PagefileUsage",
                    "PeakPagefileUsage",
                )
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        read = kernel32.K32GetProcessMemoryInfo
        read.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]

        def windows() -> int:
            counters = Counters(cb=ctypes.sizeof(Counters))
            if not read(kernel32.GetCurrentProcess(), counters, counters.cb):
                raise ctypes.WinError(ctypes.get_last_error())
            return counters.PeakPagefileUsage

        return windows

    if sys.platform == "linux":

        def linux() -> int:
            # Not getrusage: a new process starts with the peak of the one that started it, here the server.
            with open("/proc/self/status", encoding="ascii", errors="replace") as status:
                return 1024 * sum(int(line.split()[1]) for line in status if line.startswith(("VmHWM:", "VmSwap:")))

        return linux

    import resource

    # macOS compresses memory when it runs short, and ru_maxrss leaves that out. struct rusage_info_v4 in Apple's
    # sys/resource.h has both together: ri_lifetime_max_phys_footprint, the 31st of its 37 numbers.
    usage = getattr(ctypes.CDLL(None), "proc_pid_rusage", None) if sys.platform == "darwin" else None

    def others() -> int:
        numbers = (ctypes.c_uint64 * 37)()
        if usage and usage(os.getpid(), 4, numbers):
            numbers[30] = 0
        held = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
        return max(held, numbers[30])

    return others


def _watch(start: int) -> None:
    while True:
        _check(start)
        time.sleep(0.02)


def _check(start: int) -> None:
    """End this process when it has taken more than MOST_BYTES since the start."""
    if _memory() - start > MOST_BYTES:
        os._exit(TOO_LARGE)


def _listen(requests, lines: queue.SimpleQueue) -> None:
    for line in requests:
        lines.put(line)
    os._exit(0)  # the server has closed its end, or is gone


def _move(number: int, mode: str):
    """The pipe the server has put in the place of stdin or stdout, moved away from there.

    No library then writes into the answers. And on Windows a library that asks for stdin when it is loaded would wait
    until the server sends something, because another thread is reading it.
    """
    pipe = open(os.dup(number), mode)
    nothing = os.open(os.devnull, os.O_RDWR)
    os.dup2(nothing, number)
    os.close(nothing)
    return pipe


def main(path: str) -> None:
    requests, answers = _move(0, "rb"), _move(1, "wb")
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C in a terminal is for the server
    import av

    start = _memory()
    lines: queue.SimpleQueue = queue.SimpleQueue()
    threading.Thread(target=_watch, args=(start,), daemon=True).start()
    threading.Thread(target=_listen, args=(requests, lines), daemon=True).start()
    answers.write(BEGUN)
    answers.flush()

    def send(answer: dict[str, Any], data=b"") -> None:
        _check(start)
        answers.write(json.dumps(answer).encode() + b"\n")
        answers.write(data)
        answers.flush()

    while True:
        job, *arguments = json.loads(lines.get())
        try:
            for result, data in _do(path, job, *arguments):
                send({"result": result, "size": len(data)}, data)
            send({"end": job})
        except MemoryError:  # also FFmpeg's
            os._exit(TOO_LARGE)
        except Exception as exc:
            expected = isinstance(exc, (av.FFmpegError, OSError, ValueError))
            send({"error": [type(exc).__name__, str(exc) if expected else repr(exc)]})


if __name__ == "__main__":
    from reel_lens import reader as this  # not the copy named __main__, whose classes are others

    this.main(sys.argv[1])
