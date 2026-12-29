"""Limits for every program that has to do with a video: ffmpeg, ffprobe, all that yt-dlp starts (`watch_yt_dlp`), and
the processes in which FFmpeg and yt-dlp work for the server (helper.py).

How much memory a file takes shows only while a program reads it, and it depends on the program's version. So all of them
are a `Program`, and the limits hold for what they start as well: what PATH calls ffmpeg may be a small starter for the
real one, and in a virtual environment on Windows python.exe is one too.

- The system refuses them more than `system` bytes. Linux counts each process, Windows all of them together, and macOS
  has no such limit.
- Whoever waits for them looks every LOOK_SECONDS, and ends them all when they hold more than `most` bytes together. On
  macOS this is the only limit. It comes late while another thread keeps Python busy with a single long step, so a
  process of helper.py looks at itself as well. Where macOS hides other processes, only that is left for it.

Where one of the two can't be had, the log says so, and the program runs with the other.
"""

from __future__ import annotations

import ctypes
import functools
import io
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable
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

# What ffmpeg says when the system refuses it memory. It can still end with 0 then, with only a part of the file written.
# Lines that begin with a space tell what the file says about itself, such as its title.
NO_MEMORY = re.compile(rb"^(?!\s).*Cannot allocate memory", re.MULTILINE)


def too_large(why: str = "", or_damaged: bool = False) -> TooMuch:
    why = why or f"reading it takes more than {MOST_BYTES >> 30} GB of memory"
    return TooMuch(
        f"The file is too large for reel-lens: {why}{', or it is damaged' if or_damaged else ''}. "
        "If it plays locally, re-export it as MP4, in a smaller size."
    )


def too_slow(seconds: float) -> TooSlow:
    return TooSlow(
        f"Reading the file took longer than {seconds:g} seconds. Copy it to a faster drive, or try again "
        "when the computer is less busy."
    )


# Whether a program gets a group of processes of its own, by which it is counted and ended with all it started. In a
# process of helper.py they stay in the group of that process: the server counts and ends that one as a whole, and so
# nothing they do gets around its limits or outlives it.
groups = True

# Whether this is a system that sets no limit and may hide from an app what other programs take. Only there is it enough
# that a process of helper.py can look at itself. Elsewhere something is wrong when neither can be had.
hides_others = sys.platform == "darwin"


class Program(subprocess.Popen):
    """A subprocess.Popen within the limits. wait() and communicate() raise TooMuch or TooSlow when one is reached, after
    ending the program and all it started."""

    def __init__(self, command: list[str], *arguments: Any, most: int = 0, system: int = 0, **options: Any):
        self.most, system = most or MOST_BYTES, system or SYSTEM_BYTES
        self.inner = 0  # the number of the real program, where it has told that
        self._ended = False  # whether kill() was called
        self._answer: deque[bytes] = deque(maxlen=ANSWER_BLOCKS)
        self._seen: set[int] = set()  # its processes at the last look
        self._job = _new_job(system)
        self._leads = False  # a process group
        if self._job:
            options["creationflags"] = options.get("creationflags", 0) | 0x4  # CREATE_SUSPENDED
        elif sys.platform != "win32":
            options["start_new_session"] = self._leads = groups
        _here.starting = True
        try:
            super().__init__(command, *arguments, **options)
        finally:
            _here.starting = False
        if self._job and not self._job.take(self):
            self._job = None
        # Whether the system sets a limit.
        self.limited = bool(self._job) or sys.platform == "linux" and _limit(self.pid, system)

    def kill(self, **options: Any) -> None:
        """End the program and all it started."""
        self._ended = True
        if self.returncode is None:
            self.end_all()
        with suppress(OSError):  # Windows can refuse to end what is just ending, and then the reason must stay
            super().kill(**options)

    def end_all(self) -> None:
        """End what it started, also when the program itself has just ended."""
        with suppress(OSError):  # they have ended
            if self._job:
                self._job.end()
            elif self._leads:
                os.killpg(self.pid, signal.SIGKILL)
            elif self.inner not in (0, self.pid):
                os.kill(self.inner, getattr(signal, "SIGKILL", signal.SIGTERM))

    def members(self) -> Iterable[int]:
        """The numbers of the processes that are counted and ended with it."""
        if self._job:
            return self._job.members()
        return _group(self.pid) if self._leads else [self.inner or self.pid]

    def held(self) -> int:
        """The most memory it and all it started have held so far, each of them for itself, together. 0 when they have
        ended or the system doesn't say.

        A process counts from the second look on: until it has become another program, it is a copy of the one that
        starts it."""
        before, self._seen, total = self._seen or {self.pid}, {self.pid}, 0
        numbers = {self.pid}
        with suppress(OSError):  # the system doesn't list them
            numbers.update(self.members())
        for number in numbers:
            with suppress(OSError):  # it has just ended
                most = peak(number)
                self._seen.add(number)
                total += most if number in before else 0
        return total

    def measured(self) -> None:
        """Raise OSError where the system doesn't say what it takes. When it is missing from the list of its own group,
        what it starts would be missing as well, without a word."""
        if (self.inner or self.pid) not in self.members():
            raise OSError(f"it is missing from the list of its own group on {sys.platform}")
        peak(self.inner or self.pid)

    def wait(self, timeout: float | None = None) -> int:
        if timeout is not None or self._ended or self.returncode is not None:
            return super().wait(timeout)
        return self.watch(LONGEST_SECONDS)

    def watch(self, seconds: float) -> int:
        """wait() with another time than LONGEST_SECONDS."""
        until, looks, most = time.monotonic() + seconds, 0, 0
        try:
            while True:
                looks, most = looks + 1, max(most, self.held())
                if most > self.most:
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
            code = self.watch(seconds)
            if _alive(threads, until - time.monotonic()):  # something it started still has a pipe
                self.end_all()
                raise too_slow(seconds)
        except BaseException:
            if _alive(threads, 1.0):  # it got away, and closing the pipe would wait for it
                self.stdin = self.stdout = self.stderr = None
            raise
        if len(self._answer) == ANSWER_BLOCKS:
            raise too_large(ANSWER)
        said = b"".join(words)
        # -9 is what a program ends with that Linux or macOS stopped because the memory ran out.
        if code == -9:
            raise too_large()
        if NO_MEMORY.search(said):
            raise too_large(or_damaged=True)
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
NOT_MEASURED = "WARNING: this system doesn't say how much memory a program takes, so reel-lens may miss that it is too much"


def tell_once(text: str, why: object = "") -> None:
    if text not in _told:
        _told.add(text)
        log(f"{text}: {why}" if why else text)


def _limit(number: int, most: int) -> bool:
    """Have Linux refuse more memory to this process, and to all it starts from now on. A program has the limit of the
    process that starts it until then, less than a thousandth of a second."""
    import resource

    try:
        now, highest = resource.prlimit(number, resource.RLIMIT_DATA)  # what a process maps for itself alone
        if not 0 <= now <= most:  # -1 stands for no limit
            resource.prlimit(number, resource.RLIMIT_DATA, (most, highest))
    except ProcessLookupError:  # it has ended
        pass
    except (OSError, AttributeError) as exc:
        tell_once("WARNING: Linux takes no limit for the memory of a program, so it is only looked at", exc)
        return False
    return True


def _new_job(most: int) -> _Job | None:
    if sys.platform != "win32":
        return None
    try:
        return _Job(most)
    except (OSError, AttributeError) as exc:
        tell_once("WARNING: Windows makes no job for a program, so its memory is only looked at", exc)
        return None


class _Job:
    """A job of Windows: a program and all it starts. They end with it, and it ends with this process. Windows refuses
    them more memory than `most` together."""

    _handle = None

    def __init__(self, most: int) -> None:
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
                ("peaks", ctypes.c_size_t * 2),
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
        given = Limits(LimitFlags=0x2000 | 0x200, JobMemoryLimit=most)
        # 9 is JobObjectExtendedLimitInformation.
        if not self._handle or not system.SetInformationJobObject(self._handle, 9, ctypes.byref(given), ctypes.sizeof(given)):
            raise ctypes.WinError(ctypes.get_last_error())

    def take(self, process: Program) -> bool:
        """Let a program that was started but doesn't run yet begin, in this job. False when it runs outside."""
        handle = int(process._handle)
        taken = self._system.AssignProcessToJobObject(self._handle, handle)
        if not taken:
            why = ctypes.WinError(ctypes.get_last_error())
            tell_once("WARNING: Windows takes a program into no job, so its memory is only looked at", why)
        if self._resume(handle):
            process.kill()
            raise OSError("Windows did not let the program begin")
        return bool(taken)

    def members(self) -> list[int]:
        # JOBOBJECT_BASIC_PROCESS_ID_LIST: two DWORDs, the second one says how many numbers follow. When there are more
        # than fit, the call fails, and still gives these.
        numbers = (ctypes.c_size_t * MEMBERS)()
        self._system.QueryInformationJobObject(self._handle, 3, numbers, ctypes.sizeof(numbers), None)
        return numbers[1 : 1 + (numbers[0] >> 32)]

    def end(self) -> None:
        self._system.TerminateJobObject(self._handle, 1)

    def __del__(self) -> None:
        if self._handle:
            self._system.CloseHandle(self._handle)


MEMBERS = 1000  # the most processes one job or group is asked about


def _group(leader: int) -> list[int]:
    """The numbers of the processes in this group (Linux and macOS)."""
    if sys.platform == "linux":
        numbers = []
        for name in os.listdir("/proc"):
            with suppress(ValueError, OSError):  # not a process, or one that has just ended
                if os.getpgid(int(name)) == leader:
                    numbers.append(int(name))
        return numbers
    numbers = (ctypes.c_int * MEMBERS)()
    ask = getattr(ctypes.CDLL(None), "proc_listpids", None)
    return numbers[: max(0, ask(2, leader, numbers, ctypes.sizeof(numbers))) // 4] if ask else []  # 2: PROC_PGRP_ONLY


def peak(number: int) -> int:
    """The most memory a process of this user has held so far, in bytes. Raises OSError when it has ended, or where the
    system doesn't say."""
    if held := _meter()(number):
        return held
    raise OSError(f"no number for process {number} on {sys.platform}")


@functools.cache
def _meter() -> Callable[[int], int]:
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
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        read = kernel32.K32GetProcessMemoryInfo
        read.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]

        def windows(number: int) -> int:
            process = kernel32.OpenProcess(0x1000, False, number)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not process:
                return 0
            counters = Counters(cb=ctypes.sizeof(Counters))
            try:
                return counters.PeakPagefileUsage if read(process, counters, counters.cb) else 0
            finally:
                kernel32.CloseHandle(process)

        return windows

    if sys.platform == "linux":

        def linux(number: int) -> int:
            # Not getrusage: a new process starts with the peak of the one that started it, here the server.
            with open(f"/proc/{number}/status", encoding="ascii", errors="replace") as status:
                return 1024 * sum(int(line.split()[1]) for line in status if line.startswith(("VmHWM:", "VmSwap:")))

        return linux

    import resource

    # macOS compresses memory when it runs short, and ru_maxrss leaves that out. struct rusage_info_v4 in Apple's
    # sys/resource.h has both together: ri_lifetime_max_phys_footprint, the 31st of its 37 numbers.
    usage = getattr(ctypes.CDLL(None), "proc_pid_rusage", None)

    def others(number: int) -> int:
        numbers = (ctypes.c_uint64 * 37)()
        held = 0 if not usage or usage(number, 4, numbers) else numbers[30]
        if number == os.getpid():
            held = max(held, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024))
        return held

    return others
