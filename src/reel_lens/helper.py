"""A process of reel-lens's own that works for the server within limits.

What a file or a site makes FFmpeg and yt-dlp do can't be told beforehand, and nothing in the same process can stop them
on the way. So reader.py and loader.py let another Python process do it, a Program of limits.py. The server looks from
outside at the memory of that process and of every program it started, where no long call into C holds it up, and ends
them all when they take too much or too long. They also end with the server. The server sends a line of JSON for each job
and gets one back for each result, followed by its data, and one at the end.

Nothing here relies on Python alone, in that process or in the server, to end it: one long call into C holds up all
threads. So both look, and the system sets a limit too.
"""

from __future__ import annotations

import errno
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
from typing import Any

from . import limits
from .log import log

EXIT_SECONDS = 5.0
LINE_BYTES = 16 << 20
TEXT_LIMIT = 100_000  # characters of an error; no tool shows that many
# The system refuses memory above this many times the limit. That is for the time without a server that looks.
SYSTEM_LIMIT = 2

# How a process ended without an answer.
NEVER_BEGAN, TOO_LATE, TOO_LARGE, CRASHED = "never began", "too late", "too large", "crashed"
NO_MEMORY = 77  # exit code; Python and the systems have their own meanings for the low ones
# Why none starts just now, although it could: other calls or programs may have taken the memory, the last free process or
# the last open file. Python has an errno for some of what Windows says, and none for the rest: ERROR_OUTOFMEMORY,
# ERROR_NO_SYSTEM_RESOURCES and ERROR_COMMITMENT_LIMIT.
NO_ROOM = (errno.ENOMEM, errno.EAGAIN, errno.EMFILE, errno.ENFILE)
NO_ROOM_ON_WINDOWS = (14, 1450, 1455)
KILLED = -9  # what a process ends with that Linux or macOS stopped because the memory ran out


class Ended(Exception):
    """The process has ended before its answer was complete. `why` is one of the four above, and NEVER_BEGAN means that
    there can be no such process here, or none with a limit for its memory: a file or a site can't bring that about."""

    def __init__(self, why: str, detail: str):
        super().__init__(detail)
        self.why = why


class Failed(Exception):
    """The job raised an exception of this name. The text is that of an expected one, or the repr of any other."""

    def __init__(self, name: str, text: str):
        super().__init__(text)
        self.name = name


# --- in the server ---

_begun: set[str] = set()  # the modules that had a process here


def no_room(exc: OSError) -> bool:
    """Whether Helper only failed because the computer has no room for a process now."""
    return exc.errno in NO_ROOM or getattr(exc, "winerror", 0) in NO_ROOM_ON_WINDOWS


def _python() -> tuple[str, dict[str, str] | None]:
    """The Python for a process, and the environment it gets where that is not the one of this process.

    On Windows python.exe of a virtual environment, such as uvx makes one, is a small program that starts the real Python
    and waits for it. Without it there is one process instead of two. The real one is the program this process runs in, and
    it learns from a variable to which environment it belongs, as the small one would tell it. multiprocessing does it in
    the same way. Where a part is missing, the small one has to say so: the real one alone would look for reel-lens
    elsewhere."""
    real = getattr(sys, "_base_executable", None) or ""
    parts = (real, sys.executable, os.path.join(sys.prefix, "pyvenv.cfg"))
    if sys.platform == "win32" and all(map(os.path.isfile, parts)):
        return real, {**os.environ, "__PYVENV_LAUNCHER__": sys.executable}
    return sys.executable, None


class Helper:
    """A process that runs `module`, which calls serve(). It and what it starts take at most `most` bytes of memory
    together, and the system refuses them more than `system`. Where neither can be had, it runs only if it may be
    `unlimited`, or on macOS if it can look at its own memory. Raises OSError when none starts although one did before, or
    when there is only no room for it now."""

    def __init__(self, module: str, *arguments: str, most: int, system: int = 0, unlimited: bool = False):
        self._module = module
        self.begun = self.ready = False  # for the first job, and for the next one
        self.until = math.inf  # when the job must be done (time.monotonic())
        self._unlimited = unlimited
        self.measured = True  # whether the system says what memory it takes
        self._stopped = ""  # why the server ended it
        self._alive: Any = None
        alive = -1  # the end of a pipe that is closed when this process is gone, see _end_together
        try:
            if not sys.executable:
                raise FileNotFoundError("Python doesn't say where it is")
            if sys.platform != "win32" and limits.groups:  # without a group of its own it ends with that of this process
                alive, ours = os.pipe()
                self._alive = open(ours, "wb")
            python, environment = _python()
            # -P: the working folder must not stand in for a module.
            self._process = limits.Program(
                [python, "-P", "-m", module, str(most), str(alive), *arguments],
                env=environment,
                most=most,
                system=system or SYSTEM_LIMIT * most,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,  # never this process's stdout, which carries the MCP protocol
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                pass_fds=() if alive < 0 else (alive,),
            )
        except OSError as exc:
            if module in _begun or no_room(exc):
                raise
            raise Ended(NEVER_BEGAN, repr(exc)) from exc
        finally:
            if alive >= 0:
                os.close(alive)

    def do(self, job: str, seconds: float, *arguments: Any) -> Iterator[tuple[Any, bytearray]]:
        """The results of a job. Raises Failed when the job did, and Ended when the process is no more."""
        self.ready = False
        self.until = time.monotonic() + seconds  # the one who asks may change it with every result
        over = threading.Event()
        watch = threading.Thread(target=self._watch, args=(over,), daemon=True)
        watch.start()
        try:
            if not self.begun:
                self._begin()
            with suppress(OSError):  # it has ended: there will be no answer
                self._process.stdin.write(json.dumps([job, *arguments]).encode() + b"\n")
                self._process.stdin.flush()
            while "result" in (answer := self._answer()):
                yield answer["result"], self._data(answer["size"])
        finally:
            over.set()
            watch.join()
        self.ready = not self._stopped
        if "error" in answer:
            raise Failed(*answer["error"])

    def _begin(self) -> None:
        told = self._answer()
        self._process.inner = told["process"]
        self.begun = True
        try:
            self._process.measured()
        except OSError as exc:
            # macOS can hide the other processes from an app it has locked in, but never a process from itself. Its own look
            # comes late during a single long step and misses what it starts, but without it no link would open there.
            itself = limits.hides_others and told["looks"]
            if not (self._process.limited or itself or self._unlimited):
                raise Ended(NEVER_BEGAN, f"nothing here limits its memory: {exc}") from exc
            self.measured = False
            limits.tell_once(limits.NOT_MEASURED, exc)
        _begun.add(self._module)

    def _answer(self) -> dict[str, Any]:
        line = self._process.stdout.readline(LINE_BYTES)
        if len(line) == LINE_BYTES:  # no answer is that long
            self._stopped = TOO_LARGE
            self._process.kill()
        if self._stopped or not line.endswith(b"\n"):
            raise self._end()
        return json.loads(line)

    def _data(self, size: int) -> bytearray:
        data = bytearray(size)
        with memoryview(data) as rest:
            while rest:
                count = self._process.stdout.readinto(rest)
                if not count:
                    raise self._end()
                rest = rest[count:]
        return data

    def _watch(self, over: threading.Event) -> None:
        try:
            why = self._look(over)
        except Exception as exc:  # no limit holds without this thread
            log(f"reel-lens can't look at a process any more, so it ends: {exc!r}")
            why = CRASHED
        if why:
            self._stopped = why
            self._process.kill()

    def _look(self, over: threading.Event) -> str:
        """Why the process has to end, or nothing once its job is over."""
        while not over.wait(limits.LOOK_SECONDS):
            if self._process.held() > self._process.most:
                return TOO_LARGE
            if time.monotonic() > self.until:
                return TOO_LATE
        return ""

    def _end(self) -> Ended:
        """Why there is no answer."""
        with suppress(subprocess.TimeoutExpired):
            self._process.wait(EXIT_SECONDS)  # its pipe closes a little before it has an exit code
        self._process.end_all()
        self._process.kill()
        code = self._process.wait()
        if self._stopped:
            return Ended(self._stopped, "")
        why = CRASHED if self._module in _begun else NEVER_BEGAN
        if code == KILLED or code == NO_MEMORY and why == CRASHED:
            why = TOO_LARGE
        return Ended(why, f"exit code {code}")

    def close(self) -> None:
        if self._process.returncode is None:
            self._process.kill()
        with suppress(OSError), self._process:
            pass
        if self._alive:
            self._alive.close()
            # In a container the server can be the first process. Then what its processes started is left to it.
            with suppress(ChildProcessError):
                while os.waitpid(-self._process.pid, 0):
                    pass


_kept: ContextVar[dict[str, Helper] | None] = ContextVar("kept", default=None)


@contextmanager
def one_call() -> Iterator[None]:
    """Let the jobs in this block share the processes that are kept for it. They end with it at the latest."""
    kept: dict[str, Helper] = {}
    before = _kept.set(kept)
    try:
        yield
    finally:
        _kept.reset(before)
        for process in kept.values():
            process.close()


def take(name: str) -> Helper | None:
    """The process that was kept under this name in the same call."""
    return (_kept.get() or {}).pop(name, None)


def keep(name: str, process: Helper) -> None:
    """Keep a process for a later job of the same call, or end it if there is no such call or it can't go on."""
    kept = _kept.get()
    if kept is None or not process.ready:
        process.close()
    else:
        kept[name] = process


# --- in the process ---


def serve(
    work: Callable[..., Iterator[tuple[Any, bytes]]],
    expected: tuple[type[Exception], ...],
    at_the_end: Callable[[], None] = lambda: None,
    every_memory_error: bool = True,
) -> None:
    """Do the jobs the server sends, work(job, *arguments), until it has no more. Helper gives the first two arguments.
    `at_the_end` is called when the server is gone, maybe in the middle of a job. A MemoryError ends the process, if
    `every_memory_error` also one that something in the work has caught."""
    global _answers, _most
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C in a terminal is for the server
    _end_together(int(sys.argv[2]))  # while no other file can have this number
    requests, _answers = _move(0, "rb"), _move(1, "wb")
    limits.groups = False
    _most = int(sys.argv[1])
    if every_memory_error:
        _notice_no_memory()
    jobs: queue.SimpleQueue = queue.SimpleQueue()
    threading.Thread(target=_watch, daemon=True).start()
    threading.Thread(target=_listen, args=(requests, jobs, at_the_end), daemon=True).start()

    _write({"process": os.getpid(), "looks": _held() > 0})
    while True:
        job, *arguments = json.loads(jobs.get())
        try:
            for result, data in work(job, *arguments):
                send(result, data)
            answer: dict[str, Any] = {"end": job}
        except MemoryError:  # also FFmpeg's
            _leave(NO_MEMORY)
        except Exception as exc:
            text = str(exc) if isinstance(exc, expected) else repr(exc)
            answer = {"error": [type(exc).__name__, text[:TEXT_LIMIT]]}
        _write(answer)


_answers: Any = None  # the pipe to the server
_most = 0  # bytes of memory


def send(result: Any, data: Any = b"") -> None:
    """A result of the job at once, for work that can't yield it."""
    _write({"result": result, "size": len(data)}, data)


def _write(answer: dict[str, Any], data: Any = b"") -> None:
    _check()
    _answers.write(json.dumps(answer).encode() + b"\n")
    _answers.write(data)
    _answers.flush()


def _watch() -> None:
    while True:
        _check()
        time.sleep(limits.LOOK_SECONDS)


def _check() -> None:
    """End this process when it has taken too much. The server looks as well, but another call can hold it up."""
    if _held() > _most:
        _leave(NO_MEMORY)


def _held() -> int:
    """The most memory this process has held so far. 0 where the system doesn't say it."""
    with suppress(OSError):
        return limits.peak(os.getpid())
    return 0


def _listen(requests: Any, jobs: queue.SimpleQueue, at_the_end: Callable[[], None]) -> None:
    for line in requests:
        jobs.put(line)
    try:  # the server has closed its end, or is gone
        at_the_end()
    finally:
        _leave(0)


def _notice_no_memory() -> None:
    """End the process at a MemoryError wherever it is raised. yt-dlp takes some for the site's fault, goes on, and says
    that it doesn't know the site. Python 3.11 can't tell: there only one that reaches serve() counts."""
    if sys.version_info >= (3, 12):
        watch = sys.monitoring
        watch.use_tool_id(watch.PROFILER_ID, __name__)
        watch.register_callback(watch.PROFILER_ID, watch.events.RAISE, _raised)
        watch.set_events(watch.PROFILER_ID, watch.events.RAISE)


def _raised(_code: Any, _where: int, exc: BaseException) -> None:
    # Expat, which reads XML, has an error of its own for it: number 1.
    if isinstance(exc, MemoryError) or isinstance(exc, SyntaxError) and getattr(exc, "code", 0) == 1:
        _leave(NO_MEMORY)


def _leave(code: int) -> None:
    """End this process and all it started, also when there is no server any more to do that."""
    if sys.platform != "win32" and os.getpgrp() == os.getpid():
        os.killpg(0, signal.SIGKILL)
    os._exit(code)


def _move(number: int, mode: str) -> Any:
    """The pipe the server has put in the place of stdin or stdout, moved away from there.

    No library then writes into the answers. And on Windows a library that asks for stdin when it is loaded would wait
    until the server sends something, because another thread is reading it.
    """
    pipe = open(os.dup(number), mode)
    nothing = os.open(os.devnull, os.O_RDWR)
    os.dup2(nothing, number)
    os.close(nothing)
    return pipe


def _end_together(alive: int) -> None:
    """Have this process and all it started end when the pipe `alive` is closed, a second later than _listen would do it.
    On Windows their job ends with the server."""
    if alive < 0:
        return
    try:
        subprocess.Popen(["/bin/sh", "-c", "read _; sleep 1; kill -9 0"], stdin=alive, stdout=subprocess.DEVNULL)
        os.close(alive)
    except OSError as exc:  # some containers have no shell
        log(f"if the server is killed, this process goes on until the step it is in is done: {exc}")
