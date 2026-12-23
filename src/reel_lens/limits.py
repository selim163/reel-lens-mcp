"""Limits for every program that has to do with a video: ffmpeg, ffprobe, the process of reader.py, and all that yt-dlp
starts (`watch_yt_dlp`).

How much memory a file takes shows only while a program reads it, and it depends on the program's version. So all of them
are a `Program`, and the limits hold for what they start as well: what PATH calls ffmpeg may be a small starter for the
real one, and in a virtual environment on Windows python.exe is one too.

- The system refuses them more than SYSTEM_BYTES from their first moment on. Linux counts each process, Windows all of
  them together, and macOS has no such limit.
- wait() and communicate() look every LOOK_SECONDS, and end them above MOST_BYTES. On macOS this is the only limit. It
  comes late while another thread keeps Python busy with a single long step.

Where one of the two can't be had, the log says so, and the program runs with the other.
"""

from __future__ import annotations

import ctypes
import functools
import io
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from contextlib import suppress
from typing import Any

from .frames import TooMuch, TooSlow
from .log import log

MOST_BYTES = 4 << 30  # 8K video takes up to 3 GB; the lists of an MP4 of ten hours at 60 pictures a second 0.2 GB
SYSTEM_BYTES = 5 << 30  # Linux also counts what is set aside and not used, such as 8 MB for each thread
LOOK_SECONDS = 0.02
LONGEST_SECONDS = 600.0

BLOCK_BYTES = 1 << 16
ANSWER_BLOCKS = 256  # of stdout: what ffprobe says is of use only as a whole, and is some kilobytes
ANSWER = "what it says about itself is more than 16 MB"
LAST_BLOCKS = 16  # of stderr, so the last megabyte: there ffmpeg says a line for each odd picture, and at the end why it failed

# $0 is the limit in KB, and what follows the program.
SHELL = ["/bin/sh", "-c", 'ulimit -S -d "$0" 2>/dev/null; exec "$@"']


def too_large(why: str = "") -> TooMuch:
    return TooMuch(
        f"The file is too large for reel-lens: {why or f'reading it takes more than {MOST_BYTES >> 30} GB of memory'}. "
        "If it plays locally, re-export it as MP4, in a smaller size."
    )


def too_slow(seconds: float) -> TooSlow:
    return TooSlow(
        f"Reading the file took longer than {seconds:g} seconds. Copy it to a faster drive, or try again "
        "when the computer is less busy."
    )


class Program(subprocess.Popen):
    """A subprocess.Popen within the limits. wait() and communicate() raise TooMuch or TooSlow when one is reached, after
    ending the program and all it started."""

    def __init__(self, command: list[str], *arguments: Any, **options: Any):
        self._ended = False  # whether kill() was called
        self._answer: deque[bytes] = deque(maxlen=ANSWER_BLOCKS)
        self._job = _new_job()
        if self._job:
            options["creationflags"] = options.get("creationflags", 0) | 0x4  # CREATE_SUSPENDED
        elif sys.platform != "win32":
            options["start_new_session"] = True  # what it starts belongs to its process group
            if not options.get("shell"):  # nothing here has a shell run a command, but yt-dlp has options for that
                command = [*_shell(command[0]), *command]
        _here.starting = True
        try:
            super().__init__(command, *arguments, **options)
        finally:
            _here.starting = False
        if self._job and not self._job.take(self):
            self._job = None

    def kill(self, **options: Any) -> None:
        """End the program and all it started."""
        self._ended = True
        if self.returncode is None:
            self._end_all()
        super().kill(**options)

    def _end_all(self) -> None:
        if self._job:
            self._job.end()
        elif sys.platform != "win32":
            with suppress(OSError):  # they have ended
                os.killpg(self.pid, signal.SIGKILL)

    def wait(self, timeout: float | None = None) -> int:
        if timeout is not None or self._ended or self.returncode is not None:
            return super().wait(timeout)
        return self._watch(LONGEST_SECONDS)

    def _watch(self, seconds: float) -> int:
        until, looks, most = time.monotonic() + seconds, 0, 0
        try:
            while True:
                looks, most = looks + 1, max(most, memory(self))
                if most > MOST_BYTES:
                    raise too_large()
                if len(self._answer) == ANSWER_BLOCKS:
                    raise too_large(ANSWER)
                if time.monotonic() > until:
                    raise too_slow(seconds)
                if looks == 10 and not most:  # not at once: a program that is just ending has no memory left
                    tell_once(NOT_MEASURED)
                with suppress(subprocess.TimeoutExpired):
                    return super().wait(LOOK_SECONDS)
        except BaseException:
            self.kill()
            raise

    def communicate(self, input: Any = None, timeout: float | None = None) -> tuple[Any, Any]:
        """Of stderr only the end."""
        seconds = timeout or LONGEST_SECONDS
        until = time.monotonic() + seconds
        words: deque[bytes] = deque(maxlen=LAST_BLOCKS)
        jobs = ((_say, self.stdin, input), (_listen, self.stdout, self._answer), (_listen, self.stderr, words))
        threads = [threading.Thread(target=job, args=args, daemon=True) for job, *args in jobs if args[0]]
        for thread in threads:
            thread.start()
        try:
            code = self._watch(seconds)
            if _alive(threads, until - time.monotonic()):  # something it started still has a pipe
                self._end_all()
                raise too_slow(seconds)
        except BaseException:
            if _alive(threads, 1.0):  # it got away, and closing the pipe would wait for it
                self.stdin = self.stdout = self.stderr = None
            raise
        if len(self._answer) == ANSWER_BLOCKS:
            raise too_large(ANSWER)
        said = b"".join(words)
        # -9 is what a program ends with that Linux or macOS stopped because the memory ran out.
        if code and (code == -9 or b"Cannot allocate memory" in said):
            raise too_large()
        return _as_asked(self.stdout, b"".join(self._answer)), _as_asked(self.stderr, said)


def _alive(threads: list[threading.Thread], seconds: float) -> bool:
    until = time.monotonic() + seconds
    for thread in threads:
        thread.join(max(0.0, until - time.monotonic()))
    return any(thread.is_alive() for thread in threads)


def _say(pipe: Any, text: Any) -> None:
    with suppress(OSError, ValueError), pipe:  # it has ended
        if text:
            pipe.write(text)


def _listen(pipe: Any, blocks: deque[bytes]) -> None:
    with suppress(OSError, ValueError):  # closed, after the program was ended
        while block := getattr(pipe, "buffer", pipe).read(BLOCK_BYTES):
            blocks.append(block)


def _as_asked(pipe: Any, data: bytes) -> Any:
    if isinstance(pipe, io.TextIOBase):
        return data.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")
    return data if pipe else None


_here = threading.local()


def starting() -> bool:
    """Whether this thread is just starting a Program."""
    return getattr(_here, "starting", False)


def watch_yt_dlp() -> None:
    """Make every program yt-dlp starts a Program. It has a class of its own for that, which it uses everywhere."""
    try:
        from yt_dlp.utils import Popen

        if not issubclass(Popen, Program):
            Popen.__bases__ = (Program,)
    except Exception as exc:  # a yt-dlp built otherwise; addresses.py says so when it starts a program
        log(f"the programs this yt-dlp starts can't be limited: {exc!r}")


_told: set[str] = set()
NOT_MEASURED = (
    f"WARNING: this system doesn't say how much memory a program takes, so reel-lens can't end it above "
    f"{MOST_BYTES >> 30} GB"
)


def tell_once(text: str) -> None:
    if text not in _told:
        _told.add(text)
        log(text)


def _shell(program: str) -> list[str]:
    """What to put before a command, so that the system limits the program."""
    if sys.platform != "linux" or not shutil.which(program):  # Popen says what is wrong with it
        return []
    import resource

    if 0 <= resource.getrlimit(resource.RLIMIT_DATA)[0] <= SYSTEM_BYTES:  # -1 stands for no limit
        return []
    if not os.access(SHELL[0], os.X_OK):  # some containers have no shell
        tell_once("WARNING: without /bin/sh, the memory of a program is only looked at, and the system sets no limit")
        return []
    return [*SHELL, str(SYSTEM_BYTES >> 10)]


def without_shell(executable: Any, command: Any) -> tuple[Any, Any]:
    """The program and the command that were meant."""
    if list(command[: len(SHELL)]) != SHELL:
        return executable, command
    command = command[len(SHELL) + 1 :]
    return command[0], command


def _new_job() -> _Job | None:
    if sys.platform != "win32":
        return None
    try:
        return _Job()
    except (OSError, AttributeError) as exc:
        tell_once(f"WARNING: Windows makes no job for a program, so its memory is only looked at: {exc}")
        return None


class _Job:
    """A job of Windows: a program and all it starts. They end with it, and it ends with this process."""

    _handle = None

    def __init__(self) -> None:
        from ctypes import wintypes

        class Limits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
            _fields_ = [
                ("times", ctypes.c_int64 * 2),
                ("LimitFlags", wintypes.DWORD),
                ("sizes", ctypes.c_size_t * 2),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("classes", wintypes.DWORD * 2),
                ("IoInfo", ctypes.c_uint64 * 6),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        self._system = system = ctypes.WinDLL("kernel32", use_last_error=True)
        self._resume = ctypes.WinDLL("ntdll").NtResumeProcess
        self._resume.argtypes = [wintypes.HANDLE]
        system.CreateJobObjectW.restype = wintypes.HANDLE
        system.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        system.QueryInformationJobObject.argtypes = [*system.SetInformationJobObject.argtypes, ctypes.c_void_p]
        system.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        system.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        system.CloseHandle.argtypes = [wintypes.HANDLE]
        self._handle = system.CreateJobObjectW(None, None)
        # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE and JOB_OBJECT_LIMIT_JOB_MEMORY
        self._limits = Limits(LimitFlags=0x2000 | 0x200, JobMemoryLimit=SYSTEM_BYTES)
        if not self._handle or not system.SetInformationJobObject(self._handle, *self._about()):
            raise ctypes.WinError(ctypes.get_last_error())

    def _about(self) -> tuple[int, Any, int]:
        return 9, ctypes.byref(self._limits), ctypes.sizeof(self._limits)  # JobObjectExtendedLimitInformation

    def take(self, process: Program) -> bool:
        """Let a program that was started but doesn't run yet begin, in this job. False when it runs outside."""
        handle = int(process._handle)
        taken = self._system.AssignProcessToJobObject(self._handle, handle)
        if not taken:
            why = ctypes.WinError(ctypes.get_last_error())
            tell_once(f"WARNING: Windows takes a program into no job, so its memory is only looked at: {why}")
        if self._resume(handle):
            process.kill()
            raise OSError("Windows did not let the program begin")
        return bool(taken)

    def held(self) -> int:
        self._system.QueryInformationJobObject(self._handle, *self._about(), None)
        return self._limits.PeakJobMemoryUsed

    def end(self) -> None:
        self._system.TerminateJobObject(self._handle, 1)

    def __del__(self) -> None:
        if self._handle:
            self._system.CloseHandle(self._handle)


def memory(program: Program | None = None) -> int:
    """The most memory this process has held so far, or a program with all it started, in bytes. 0 when the program has
    ended or the system doesn't say."""
    try:
        return _meter()(program)
    except Exception:  # whatever is missing: wait() says so
        return 0


@functools.cache
def _meter() -> Callable[[Program | None], int]:
    if sys.platform == "win32":
        from ctypes import wintypes

        class Counters(ctypes.Structure):  # PROCESS_MEMORY_COUNTERS
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("sizes", ctypes.c_size_t * 7),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        read = kernel32.K32GetProcessMemoryInfo
        read.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]

        def windows(program: Program | None) -> int:
            if program and program._job and (held := program._job.held()):
                return held
            counters = Counters(cb=ctypes.sizeof(Counters))
            if not read(int(program._handle) if program else kernel32.GetCurrentProcess(), counters, counters.cb):
                raise ctypes.WinError(ctypes.get_last_error())
            return counters.PeakPagefileUsage

        return windows

    if sys.platform == "linux":

        def linux(program: Program | None) -> int:
            # Not getrusage: a new process starts with the peak of the one that started it, here the server.
            # What the program starts isn't counted here: the system limits each process.
            with open(f"/proc/{program.pid if program else 'self'}/status", encoding="ascii", errors="replace") as status:
                return 1024 * sum(int(line.split()[1]) for line in status if line.startswith(("VmHWM:", "VmSwap:")))

        return linux

    import resource

    # macOS compresses memory when it runs short, and ru_maxrss leaves that out. struct rusage_info_v4 in Apple's
    # sys/resource.h has both together: ri_lifetime_max_phys_footprint, the 31st of its 37 numbers.
    system = ctypes.CDLL(None)
    usage = getattr(system, "proc_pid_rusage", None) if sys.platform == "darwin" else None

    def footprint(number: int) -> int:
        numbers = (ctypes.c_uint64 * 37)()
        return numbers[30] if usage and not usage(number, 4, numbers) else 0

    def others(program: Program | None) -> int:
        if program and usage:
            group = (ctypes.c_int * 1000)()
            size = system.proc_listpids(2, program.pid, group, ctypes.sizeof(group))  # 2: PROC_PGRP_ONLY
            return sum(map(footprint, {program.pid, *group[: max(0, size) // 4]}))
        if program:
            return 0
        held = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)
        return max(held, footprint(os.getpid()))

    return others
