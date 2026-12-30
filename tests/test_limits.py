"""The limits for every program that has to do with a video (limits.py).

The programs here are Python. Most tests run on every system without exception: they are what shows that the limits are
there on Windows and macOS too.
"""

from __future__ import annotations

import ast
import ctypes
import functools
import io
import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import explained

import reel_lens
from reel_lens import addresses, limits
from reel_lens import download as dl
from reel_lens.frames import TooMuch, TooSlow

MB = 1 << 20
PIPES = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
# Like the small programs some package managers put on the PATH, and like python.exe in a virtual environment on Windows.
STARTER = "import subprocess, sys; sys.exit(subprocess.call([sys.executable, '-c', sys.argv[1]]))"
TAKES = """
    try:
        kept = [b"x" * (50 << 20) for _ in range(8)]  # 400 MB
    except MemoryError:
        sys.exit("Cannot allocate memory")
    print("has it", flush=True)
    time.sleep(60)
"""


@pytest.fixture(autouse=True)
def nothing_told(monkeypatch):
    monkeypatch.setattr(limits, "_told", set())


def program(code, starter=False, cls=limits.Program, **options):
    code = "import sys, time\n" + textwrap.dedent(code)
    return cls([sys.executable, "-c", *([STARTER] if starter else []), code], **PIPES | options)


def nobody_holds_its_pipes(run, machine) -> bool:
    """communicate() waits for a second until they are closed, and leaves them alone then."""
    if run.stdout is None:
        return explained(machine, "its pipes were not closed within a second", 0.5)
    return run.stdout.closed


# --- within the limits ---


def test_a_program_within_the_limits_is_left_alone(capfd):
    with program("print(len(sys.stdin.read()), 'x' * 200_000); sys.exit('last words')") as run:
        out, err = run.communicate(b"y" * 300_000)
    assert out.split() == [b"300000", b"x" * 200_000] and err.split() == [b"last", b"words"] and run.returncode == 1
    with program("sys.exit(7)", stdout=None, stderr=subprocess.DEVNULL) as run:
        assert run.communicate() == (None, None) and run.wait() == 7
    assert "WARNING" not in capfd.readouterr().err


def test_memory_that_is_only_reserved_does_not_count():
    """Deno reserves more than 5 GB of addresses at its start, whatever it uses of them later."""
    code = """
        if sys.platform == "win32":
            import ctypes
            reserve = ctypes.windll.kernel32.VirtualAlloc
            reserve.argtypes, reserve.restype = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32], ctypes.c_void_p
            assert reserve(None, 100 << 30, 0x2000, 1)  # MEM_RESERVE, PAGE_NOACCESS
        else:
            import mmap
            kept = mmap.mmap(-1, 100 << 30, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS, prot=0)
        time.sleep(0.2)
        print("has it")
    """
    with program(code) as run:
        assert run.communicate()[0].split() == [b"has", b"it"] and run.returncode == 0


def test_the_end_of_what_ffmpeg_says_is_kept():
    """It can say a line for each picture and still be right."""
    with program("sys.stderr.write('x' * (20 << 20) + 'the reason'); sys.exit(1)") as run:
        said = run.communicate()[1]
    assert said.endswith(b"xthe reason") and len(said) <= MB and run.returncode == 1


@pytest.mark.parametrize("code", [0, 1])
def test_a_program_that_was_refused_memory_counts_as_too_large(code):
    """ffmpeg can end with 0 all the same, with only a part of the file written."""
    said = "Input\n[in#0/mov,mp4 @ 0x1] Error during demuxing: Cannot allocate memory\nframe=1"
    with pytest.raises(TooMuch, match="4 GB of memory, or it is damaged"), program(f"sys.stderr.write({said!r}); sys.exit({code})") as run:
        run.communicate()


def test_a_video_with_these_words_in_its_title_is_as_good_as_any():
    said = "  Metadata:\n    title           : Fix: Cannot allocate memory\nframe=1"
    with program(f"sys.stderr.write({said!r})") as run:
        assert b"title" in run.communicate()[1] and run.returncode == 0


def test_a_program_that_is_missing_is_named_as_before(tmp_path):
    for command in ([str(tmp_path / "no-ffmpeg"), "-version"], ["reel-lens-no-such-program"]):
        with pytest.raises(FileNotFoundError):
            limits.Program(command, **PIPES)


# --- over a limit ---


@pytest.mark.parametrize("starter", [False, True])
@pytest.mark.parametrize(
    ("code", "error", "words"),
    [
        (TAKES, TooMuch, "more than 0 GB of memory"),
        ("sys.stdout.write('x' * (18 << 20)); sys.stdout.flush(); time.sleep(60)", TooMuch, "more than 16 MB"),
        ("time.sleep(60)", TooSlow, "took longer than 3 seconds"),
    ],
    ids=["memory", "answer", "time"],
)
def test_a_program_over_a_limit_is_ended(monkeypatch, machine, code, error, words, starter):
    """With all it started, so nobody holds its pipes any more."""
    monkeypatch.setattr(limits, "MOST_BYTES", 200 * MB)
    monkeypatch.setattr(limits, "SYSTEM_BYTES", 300 * MB)
    began = time.monotonic()
    with pytest.raises(error, match=words), program(code, starter) as run:
        run.communicate(timeout=3 if error is TooSlow else 50)
    assert run.returncode not in (None, 0) and time.monotonic() - began < 40
    assert nobody_holds_its_pipes(run, machine)


@pytest.mark.parametrize("error", [TooMuch, TooSlow])
def test_waiting_has_the_limits_too(monkeypatch, error):
    monkeypatch.setattr(limits, "MOST_BYTES", 200 * MB if error is TooMuch else limits.MOST_BYTES)
    monkeypatch.setattr(limits, "LONGEST_SECONDS", 3 if error is TooSlow else 50)
    began = time.monotonic()
    with pytest.raises(error), program(TAKES, stdout=subprocess.DEVNULL) as run:
        run.wait()
    assert time.monotonic() - began < 40


def test_the_reason_stays_when_the_program_is_just_ending(monkeypatch):
    """Its group or its job has ended it already, and Windows can answer a second try with "access denied"."""

    def refused(self):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(subprocess.Popen, "kill", refused)
    with pytest.raises(TooSlow), program("time.sleep(60)") as run:
        run.communicate(timeout=0.5)
    assert run.returncode not in (None, 0)


def test_a_starter_without_a_group_ends_with_the_real_program(monkeypatch):
    """In a process of helper.py a program has no group of its own. One that works for the server tells its number."""
    monkeypatch.setattr(limits, "groups", False)
    with program("import os; print(os.getpid(), flush=True); time.sleep(60)", starter=True) as run:
        run.inner, began = int(run.stdout.readline()), time.monotonic()
        run.kill()
        assert run.stdout.read() == b"" and time.monotonic() - began < 30, "the pipe closes when both have ended"


@pytest.mark.parametrize("starter", [False, True])
def test_the_system_sets_a_limit_by_itself(monkeypatch, starter):
    """Whether the server looks or not. macOS has no such limit."""
    monkeypatch.setattr(limits, "peak", lambda number: 1)
    monkeypatch.setattr(limits, "SYSTEM_BYTES", 300 * MB)
    with program(TAKES.replace("time.sleep(60)", ""), starter) as run:
        if sys.platform == "darwin":
            assert run.communicate()[0].split() == [b"has", b"it"]
        else:
            with pytest.raises(TooMuch, match="too large for reel-lens"):
                run.communicate()


@pytest.mark.parametrize("leaves", [False, True])
def test_what_the_program_left_behind_does_not_hold_the_call_up(machine, leaves):
    """It is ended, and where it has left the group of processes, nobody waits for it."""
    code = f"import subprocess; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'], start_new_session={leaves})"
    began = time.monotonic()
    with pytest.raises(TooSlow), program(code) as run:
        run.communicate(timeout=3)
    assert time.monotonic() - began < 20
    assert leaves and sys.platform != "win32" or nobody_holds_its_pipes(run, machine)


@pytest.mark.parametrize("closed, lost, fine", [(True, 0, True), (False, 9, False), (None, 0.6, True), (None, 0.4, False)])
def test_only_a_computer_that_stood_still_excuses_pipes_left_alone(excused, closed, lost, fine):
    run = SimpleNamespace(stdout=None if closed is None else SimpleNamespace(closed=closed))
    assert nobody_holds_its_pipes(run, SimpleNamespace(lost=lost, file_waits=[])) is fine
    assert len(excused()) == (closed is None and fine)


def test_an_answer_over_the_limit_counts_after_the_end_too(monkeypatch):
    monkeypatch.setattr(limits, "LOOK_SECONDS", 5)
    with pytest.raises(TooMuch, match="more than 16 MB"), program("sys.stdout.write('x' * (18 << 20))") as run:
        run.communicate()


@pytest.mark.skipif(sys.platform == "win32", reason="there yt-dlp builds the command for the shell itself")
def test_a_command_for_the_shell_runs_as_before():
    with limits.Program("echo said", shell=True, stdout=subprocess.PIPE) as run:
        assert run.communicate() == (b"said\n", None)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows refuses memory, and ends nobody for it")
def test_a_program_the_system_ends_for_its_memory_counts_as_too_large():
    with pytest.raises(TooMuch), program("import os; os.kill(os.getpid(), 9)") as run:
        run.communicate()


@pytest.mark.parametrize("busy", [False, True])
@pytest.mark.parametrize("name", ["SIGTERM", "SIGHUP"] if sys.platform != "win32" else ["SIGTERM"])
def test_what_the_server_has_running_ends_with_it(name, busy):
    """At once, also while one long step in C keeps Python busy, and with the program a starter has started. The program
    holds the pipe the server writes to, so the pipe closes only when both have ended."""
    child = "import sys, time; print('runs', file=sys.stderr, flush=True); time.sleep(60)"
    work = f"""
        import subprocess, sys
        from reel_lens import frames, reader
        frames.probe = lambda path: subprocess.call([sys.executable, "-c", {STARTER!r}, {child!r}])
        reader.main()
    """
    code = f"""
        import re, signal, sys, threading, time
        from reel_lens import limits, reader, server
        signal.signal(signal.{name}, signal.SIG_DFL)  # nohup has the tests ignore one, and what they start too

        class Program(limits.Program):
            def __init__(self, command, **options):
                super().__init__([command[0], "-c", {textwrap.dedent(work)!r}, *command[4:]], **options)

        def run(how):
            threading.Thread(target=reader.probe, args=("a.mp4",), daemon=True).start()
            sys.stdin.readline()
            print("busy", file=sys.stderr, flush=True)
            re.match("(a*)*b", "a" * 60)

        limits.Program, server.server.run = Program, run
        server.main()
    """
    command = [sys.executable, "-c", textwrap.dedent(code)]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE) as server:
        assert server.stderr.readline().split() == [b"runs"]
        if busy:
            server.stdin.write(b"\n")
            server.stdin.flush()
            assert server.stderr.readline().split() == [b"busy"]
            time.sleep(0.5)
        number, began = getattr(signal, name), time.monotonic()
        server.send_signal(number)
        server.wait()
        assert time.monotonic() - began < 5
        assert server.communicate(timeout=20)[1] == b""
        assert server.returncode == (1 if sys.platform == "win32" else -number)


# --- what a system says and does ---


@pytest.mark.parametrize("starter", [False, True])
def test_this_system_says_how_much_memory_a_program_takes(starter):
    assert 10 * MB < limits.peak(os.getpid()) < 4096 * MB
    with program(TAKES, starter) as run:
        assert run.stdout.readline().split() == [b"has", b"it"]
        run.measured()
        run.held()  # what it started counts from the second look on
        assert 400 * MB < run.held() < 900 * MB
        run.kill()
    assert run.returncode not in (None, 0)


def test_a_system_that_does_not_say_it_is_named_in_the_log(monkeypatch, capfd):
    """And everything goes on: there is one more limit, except on macOS."""

    def silent():
        raise OSError("no answer")

    monkeypatch.setattr(limits, "_meter", silent)
    for _ in range(2):
        with program("time.sleep(1.5); print('done')") as run:
            assert run.communicate()[0].split() == [b"done"]
    assert capfd.readouterr().err.count("doesn't say how much memory a program takes") == 1


@pytest.mark.skipif(sys.platform != "linux", reason="how Linux gets the limit")
def test_a_linux_that_takes_no_limit(monkeypatch, capfd):
    import resource

    def refused(*_):
        raise PermissionError("not here")

    for wrong in (refused, None):
        if wrong:
            monkeypatch.setattr(resource, "prlimit", wrong)
        else:  # a Python built without it
            monkeypatch.delattr(resource, "prlimit")
        with program("print('done')") as run:
            assert run.communicate()[0].split() == [b"done"] and not run.limited
    assert capfd.readouterr().err.count("Linux takes no limit for the memory of a program") == 1


@pytest.mark.skipif(sys.platform != "linux", reason="how Linux gets the limit")
@pytest.mark.parametrize("before, after", [(None, 5 << 30), (6 << 30, 5 << 30), (3 << 30, 3 << 30)])
def test_a_lower_limit_of_the_user_stays(before, after):
    import resource

    code = f"""
        import resource, sys
        from reel_lens import limits
        highest = resource.getrlimit(resource.RLIMIT_DATA)[1]
        if {before}:
            resource.setrlimit(resource.RLIMIT_DATA, ({before}, highest))
        with limits.Program([sys.executable, "-c", "input()"], stdin=-1) as run:
            print(run.limited, resource.prlimit(run.pid, resource.RLIMIT_DATA) == ({after}, highest))
    """
    assert resource.RLIM_INFINITY == -1
    run = subprocess.run([sys.executable, "-c", textwrap.dedent(code)], capture_output=True, text=True, timeout=60)
    assert run.stdout.split() == ["True", "True"], run.stderr


@pytest.mark.skipif(sys.platform != "win32", reason="how Windows gets the limit")
@pytest.mark.parametrize("fails", ["to make one", "to take the program"])
def test_windows_without_a_job(monkeypatch, capfd, fails):
    class Job(limits._Job):
        def __init__(self, most):
            if fails == "to make one":
                raise OSError("no job")
            super().__init__(most)
            self._system.CloseHandle(self._handle)
            self._handle = None

    monkeypatch.setattr(limits, "_Job", Job)
    with program("print('done')") as run:
        assert run.communicate()[0].split() == [b"done"]
    assert "its memory is only looked at" in capfd.readouterr().err


# --- each system's own functions, with stand-ins for them, so that every system runs these tests ---


class Library:
    """A library of the system. It notes what it is asked, and answers what `answers` says, or 1."""

    def __init__(self, asked, answers):
        self._asked, self._answers = asked, answers

    def __getattr__(self, name):
        def function(*arguments):
            self._asked.append((name, *(value for value in arguments if isinstance(value, int))))
            answer = self._answers.get(name, 1)
            return answer(*arguments) if callable(answer) else answer

        setattr(self, name, function)  # the same one each time: its types are set on it
        return function


def another_system(monkeypatch, name):
    monkeypatch.setattr(limits, "sys", SimpleNamespace(platform=name))
    monkeypatch.setattr(limits, "_meter", functools.cache(limits._meter.__wrapped__))


@pytest.fixture
def windows(monkeypatch):
    """Process 5 starts 6, and 9 is none of theirs. Each number is also the handle of its process, and 7 is the job."""
    system = SimpleNamespace(asked=[], limits=None, takes={5: 30 * MB, 6: 90 * MB, 9: 500 * MB}, job=[5, 6])

    def set_limits(handle, kind, place, size):
        system.limits = place._obj
        return 1

    def list_job(handle, kind, numbers, size, _):
        assert (handle, kind, size) == (7, 3, ctypes.sizeof(numbers))
        numbers[0] = 5 << 32 | 5 if system.job is None else len(system.job) << 32 | 5
        for place, number in enumerate(system.job or [], 1):
            numbers[place] = number
        return 1

    def of_a_process(handle, counters, size):
        counters.PeakPagefileUsage = system.takes.get(handle, 0)
        return handle in system.takes

    system.answers = {
        "CreateJobObjectW": 7, "SetInformationJobObject": set_limits, "QueryInformationJobObject": list_job,
        "NtResumeProcess": 0, "OpenProcess": lambda access, inherit, number: number if number in system.takes else None,
        "K32GetProcessMemoryInfo": of_a_process,
    }  # fmt: skip
    another_system(monkeypatch, "win32")
    monkeypatch.setattr(ctypes, "WinDLL", lambda name, **_: Library(system.asked, system.answers), raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: 5, raising=False)
    monkeypatch.setattr(ctypes, "WinError", lambda code: OSError(f"error {code}"), raising=False)
    return system


def test_a_program_on_windows_begins_in_its_job(windows):
    job = limits._new_job(700)
    assert windows.limits.JobMemoryLimit == 700
    assert windows.limits.LimitFlags == 0x2200  # the limit for all its memory, and that all end with the job
    windows.asked.clear()
    assert job.take(SimpleNamespace(_handle=5)) is True
    assert windows.asked == [("AssignProcessToJobObject", 7, 5), ("NtResumeProcess", 5)], "it runs only once it is in there"
    windows.asked.clear()
    job.end()
    del job
    assert windows.asked == [("TerminateJobObject", 7, 1), ("CloseHandle", 7)]


@pytest.mark.parametrize("refused", ["CreateJobObjectW", "SetInformationJobObject"])
def test_a_windows_that_makes_no_job(windows, capfd, refused):
    windows.answers[refused] = 0
    assert limits._new_job(1) is None and limits._new_job(1) is None
    assert capfd.readouterr().err.count("Windows makes no job for a program, so its memory is only looked at: error 5") == 1
    assert (("CloseHandle", 7) in windows.asked) == (refused == "SetInformationJobObject")


def test_a_windows_that_takes_a_program_into_no_job(windows, capfd):
    windows.answers["AssignProcessToJobObject"] = 0
    assert limits._new_job(1).take(SimpleNamespace(_handle=5)) is False
    assert ("NtResumeProcess", 5) in windows.asked, "it runs all the same"
    assert "takes a program into no job, so its memory is only looked at: error 5" in capfd.readouterr().err


def test_a_program_windows_does_not_let_begin(windows):
    windows.answers["NtResumeProcess"] = 1
    ended = []
    with pytest.raises(OSError, match="did not let the program begin"):
        limits._new_job(1).take(SimpleNamespace(_handle=5, kill=lambda: ended.append(5)))
    assert ended == [5]


def stands_for(number, job=None, leads=False):
    """A program that has begun, without one."""
    run = limits.Program.__new__(limits.Program)
    run.pid, run.inner, run._job, run._leads, run._seen, run._child_created = number, 0, job, leads, set(), False
    return run


def test_how_much_memory_windows_says_a_program_takes(windows):
    run = stands_for(5, limits._new_job(1))
    assert (run.held(), run.held()) == (30 * MB, 120 * MB), "what it has started counts from the second look on"
    run.measured()
    opened = [asked for asked in windows.asked if asked[0] == "OpenProcess"]
    assert len([asked for asked in windows.asked if asked[0] == "CloseHandle"]) == len(opened) == 5
    del windows.takes[6]  # it has ended
    assert run.held() == 30 * MB
    windows.job = []  # Windows doesn't list them
    with pytest.raises(OSError, match="missing from the list of its own group"):
        run.measured()
    run._job, run.inner = None, 9  # it is a starter that no job takes, and has told the number of the real one
    run.measured()
    assert (run.held(), run.held()) == (30 * MB, 530 * MB)
    windows.takes.clear()
    assert run.held() == 0
    with pytest.raises(OSError, match="no number for process 9"):
        run.measured()


@pytest.mark.parametrize("taken", [True, False])
def test_a_program_is_ended_through_its_job(monkeypatch, taken):
    asked, begin = [], subprocess.Popen.__init__

    class Job:
        def take(self, run):
            asked.append(run.pid)
            return taken

        def end(self):
            asked.append("end")

        def members(self):
            return []

    def started(self, command, *args, creationflags=0, **options):
        asked.append(creationflags)
        begin(self, command, *args, **options)  # without the flag, which only a real job takes back

    monkeypatch.setattr(limits, "_new_job", lambda most: Job())
    monkeypatch.setattr(subprocess.Popen, "__init__", started)
    with program("time.sleep(60)") as run:
        run.kill()
    assert asked == [0x4, run.pid, *(["end"] if taken else [])]  # CREATE_SUSPENDED
    assert run.returncode not in (None, 0)


@pytest.fixture
def macos(monkeypatch):
    """The programs 100 and 101 are a group; this process holds 50 MB, of which the system has compressed 10."""
    system = SimpleNamespace(takes={100: 300 * MB, 101: 20 * MB, os.getpid(): 50 * MB}, group=[100, 101])

    def proc_listpids(kind, group, numbers, size):
        assert kind == 2 and group == 100 and size == ctypes.sizeof(numbers)
        for place, number in enumerate(system.group or []):
            numbers[place] = number
        return -1 if system.group is None else 4 * len(system.group)

    def proc_pid_rusage(number, version, numbers):
        if number not in system.takes:
            return -1
        numbers[30] = system.takes[number]
        return 0

    library = SimpleNamespace(proc_listpids=proc_listpids, proc_pid_rusage=proc_pid_rusage)
    another_system(monkeypatch, "darwin")
    monkeypatch.setattr(ctypes, "CDLL", lambda name: library)
    resource = SimpleNamespace(RUSAGE_SELF=0, getrusage=lambda who: SimpleNamespace(ru_maxrss=system.resident))
    monkeypatch.setitem(sys.modules, "resource", resource)
    system.resident = 40 * MB
    return system


def test_how_much_memory_macos_says_a_program_takes(macos):
    run = stands_for(100, leads=True)
    assert (run.held(), run.held()) == (300 * MB, 320 * MB), "with what it started, from the second look on"
    run.measured()
    for macos.group in ([], None):  # the system doesn't list them
        assert run.held() == 300 * MB
        with pytest.raises(OSError, match="missing from the list of its own group on darwin"):
            run.measured()
    del macos.takes[100]  # it has ended
    assert run.held() == 0
    assert limits.peak(os.getpid()) == 50 * MB
    macos.resident = 60 * MB
    assert limits.peak(os.getpid()) == 60 * MB


def test_how_much_memory_other_systems_say_a_program_takes(macos, monkeypatch):
    another_system(monkeypatch, "freebsd14")
    monkeypatch.setattr(ctypes, "CDLL", lambda name: SimpleNamespace())
    macos.resident = 40 << 10  # in KB there
    assert limits.peak(os.getpid()) == 40 * MB and stands_for(100, leads=True).held() == 0


def test_how_much_memory_linux_says_a_program_takes(monkeypatch):
    files = {
        "/proc/100/status": "Name:\tVmHWM\nVmPeak:\t 900 kB\nVmHWM:\t 100 kB\nVmRSS:\t 70 kB\nVmSwap:\t 20 kB\n",
        "/proc/101/status": "VmHWM:\t 5 kB\n",
        "/proc/102/status": "VmHWM:\t 7000 kB\n",
        "/proc/103/status": "Name:\tsh\nState:\tZ (zombie)\n",
    }

    def group_of(number):
        if number == 104:
            raise ProcessLookupError
        return 100 if number != 102 else 102

    another_system(monkeypatch, "linux")
    monkeypatch.setattr(limits, "open", lambda name, **_: io.StringIO(files[name]), raising=False)
    monkeypatch.setattr(os, "listdir", lambda folder: ["self", "100", "101", "102", "103", "104"])
    monkeypatch.setattr(os, "getpgid", group_of, raising=False)
    assert limits.peak(100) == 120 << 10, "the most so far, and what the system has put on the drive"
    run = stands_for(100, leads=True)
    assert (run.held(), run.held()) == (120 << 10, 125 << 10), "with what is in its group"
    with pytest.raises(OSError, match="no number for process 103"):
        limits.peak(103)
    run._leads = False
    assert run.held() == 120 << 10, "in a process of helper.py the server counts the others"


# --- all programs ---


@pytest.fixture
def of_yt_dlp():
    return dl.import_yt_dlp().utils.Popen


def test_yt_dlp_gets_what_a_program_said_as_before(of_yt_dlp):
    assert issubclass(of_yt_dlp, limits.Program) and of_yt_dlp is dl.import_yt_dlp().utils.Popen
    code = r"sys.stdout.buffer.write(b'a\r\nb\rc\n'); sys.stderr.buffer.write(b'\xc3\xa9\xff'); sys.exit(len(sys.stdin.read()))"
    command = [sys.executable, "-c", "import sys; " + code]
    assert of_yt_dlp.run(command, text=True, input="abc", **PIPES) == ("a\nb\nc\n", "\xe9\ufffd", 3)
    assert of_yt_dlp.run(command, **PIPES) == (b"a\r\nb\rc\n", b"\xc3\xa9\xff", 0)
    assert of_yt_dlp.run([sys.executable, "-c", "print(1)"], text=True, stdout=subprocess.PIPE) == ("1\n", "", 0)


def test_a_program_of_yt_dlp_is_ended_at_a_limit(of_yt_dlp, monkeypatch):
    monkeypatch.setattr(limits, "MOST_BYTES", 200 * MB)
    monkeypatch.setattr(limits, "SYSTEM_BYTES", 300 * MB)
    began = time.monotonic()
    with pytest.raises(TooMuch), program(TAKES, starter=True, cls=of_yt_dlp, text=True) as run:
        run.communicate_or_kill()
    with program("time.sleep(60)", starter=True, cls=of_yt_dlp) as run:
        run.kill(timeout=None)
    assert time.monotonic() - began < 50


def test_a_yt_dlp_built_otherwise_is_named_in_the_log(of_yt_dlp, monkeypatch, capfd):
    """The extension takes a new yt-dlp by itself."""
    monkeypatch.setattr("yt_dlp.utils.Popen", "another one")
    dl.import_yt_dlp()
    assert "can't be limited" in capfd.readouterr().err
    past = "import subprocess, sys; subprocess.run([sys.executable, '-c', '1'], check=True)"
    for _ in range(2):
        exec(past, {"__name__": "yt_dlp.x"})
    assert capfd.readouterr().err.count("yt-dlp started a program without the limits") == 1
    exec("run([executable, '-c', '1'])", {"__name__": "yt_dlp.x", "run": of_yt_dlp.run, "executable": sys.executable})
    exec(past, {"__name__": "x"})
    assert capfd.readouterr().err == ""


STARTS = {"Popen", "run", "call", "check_call", "check_output", "getoutput", "getstatusoutput"}
OTHER_STARTS = ("system", "popen", "startfile", "spawn", "exec", "posix_spawn", "fork", "create_subprocess")


def starts(package):
    """Where a package starts programs: `file:line` for each use of a function that does."""
    found = set()
    for path in Path(package.__file__).parent.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "subprocess" not in text and "os." not in text:
            continue
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                module, name = node.value.id, node.attr
            elif isinstance(node, ast.ImportFrom) and node.module == "subprocess":
                module, name = "subprocess", "Popen"
            else:
                continue
            if module == "subprocess" and name in STARTS or module in ("os", "asyncio") and name.startswith(OTHER_STARTS):
                found.add(f"{path.relative_to(Path(package.__file__).parent).as_posix()}: {ast.get_source_segment(text, node)}")
    return found


def test_no_program_is_started_past_the_limits():
    """updater.py starts only uv, and only standard library modules may be loaded there. helper.py starts the shell that
    ends a process with the server, and doctor.py nothing that reads a video. launch.py starts the server itself, and
    parts.py uv or pip, before there is one."""
    dl.import_yt_dlp()
    assert {place for place in starts(reel_lens) if not place.startswith("updater.py")} == {
        "limits.py: subprocess.Popen",
        "helper.py: subprocess.Popen",
        "doctor.py: subprocess.Popen",
        "doctor.py: subprocess.run",
        "launch.py: subprocess.Popen",
        "launch.py: subprocess.run",
        "parts.py: subprocess.Popen",
        "parts.py: subprocess.run",
    }
    assert starts(sys.modules["yt_dlp"]) == {"utils/_utils.py: subprocess.Popen"}


def test_only_a_process_of_helper_py_starts_a_program():
    """Such a process ends with the server, however that ends, and with all it has started. Nothing else does."""
    places = {}
    for path in Path(reel_lens.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and (called := ast.unparse(node.func)).endswith("Program"):
                places.setdefault(f"{path.name}: {called}", []).append(node.lineno)
    assert {place: len(lines) for place, lines in places.items()} == {
        "helper.py: limits.Program": 1,
        "download.py: limits.Program": 1,  # in check_part, which only yt-dlp's hooks call
    }


def test_the_address_rule_sees_the_program_itself(of_yt_dlp, monkeypatch, capfd):
    """Whatever the limits put around it. And it knows that it has them."""
    seen, command = [], [sys.executable, "-c", "print('ran')"]
    given = {"__name__": "yt_dlp.x", "run": lambda: of_yt_dlp.run(command, stdout=subprocess.PIPE)}
    monkeypatch.setattr(addresses, "_check_program", lambda *args: seen.append(args))
    monkeypatch.setattr(addresses, "_off", lambda: False)
    exec("said = run()", given)
    [(executable, args, *_)] = seen
    asked = args if isinstance(args, str) else subprocess.list2cmdline(args)  # one string on Windows
    assert given["said"][0].split() == [b"ran"] and asked == subprocess.list2cmdline(command)
    assert os.fsdecode(executable or sys.executable) == sys.executable
    assert "without the limits" not in capfd.readouterr().err
