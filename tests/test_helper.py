"""The limits of a process that works for the server (helper.py): its memory, its time, and what it started.

Nothing here depends on the system, so the same tests run on Linux, Windows and macOS.
"""

from __future__ import annotations

import errno
import itertools
import json
import os
import signal
import socket
import subprocess
import sys
import textwrap
import threading
import time
import venv

import pytest
from conftest import with_pythonpath

from reel_lens import helper, limits
from reel_lens.helper import CRASHED, NEVER_BEGAN, TOO_LARGE, TOO_LATE, Ended, Failed, Helper

MB = 1 << 20


@pytest.fixture(autouse=True)
def nothing_known(monkeypatch):
    monkeypatch.setattr(helper, "_begun", set())
    monkeypatch.setattr(limits, "_told", set())


@pytest.fixture
def start(tmp_path, monkeypatch):
    """Start a process whose work() is given as code, with `helper`, `limits`, `os`, `subprocess`, `sys` and `time` at
    hand."""
    started = []

    def begin(code: str, most: int = 300 * MB, arguments: tuple = (), **options) -> Helper:
        name = f"work_{len(started)}"
        head = "import os, subprocess, sys, time\nfrom reel_lens import helper, limits\n"
        tail = "\nif __name__ == '__main__': helper.serve(work, expected=(ValueError,))\n"
        (tmp_path / f"{name}.py").write_text(head + textwrap.dedent(code) + tail, encoding="utf-8")
        monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(tmp_path), *filter(None, [os.environ.get("PYTHONPATH")])]))
        started.append(Helper(name, *arguments, most=most, **options))
        return started[-1]

    yield begin
    for one in started:
        one.close()


@pytest.fixture
def line():
    """A place other processes connect to: its port, and a function that waits until the next one has ended."""
    with socket.create_server(("127.0.0.1", 0)) as place:
        place.settimeout(60)

        def ended() -> bool:
            connection, _ = place.accept()
            with connection:
                connection.settimeout(60)
                try:
                    return connection.recv(1) == b""
                except ConnectionError:  # how Windows says it
                    return True

        yield place.getsockname()[1], ended


def why(process: Helper, *job, seconds: float = 60) -> str:
    with pytest.raises(Ended) as end:
        list(process.do("job", seconds, *job))
    assert process._process.returncode is not None and not process.ready
    return end.value.why


# --- jobs ---


def test_results_come_one_by_one_with_their_data(start):
    process = start("""
        def work(job, *arguments):
            yield [job, *arguments, sys.argv[3:]], b""
            helper.send("at once", b"\\n" * 5)
            yield None, memoryview(bytes(3 << 20))
    """, arguments=("ä b", "\udcff"))
    for text in ("one", "two \ud83d\n"):
        results = [(result, bytes(data)) for result, data in process.do("job", 60, text, None, 1.5)]
        assert results == [(["job", text, None, 1.5, ["ä b", "\udcff"]], b""), ("at once", b"\n" * 5), (None, bytes(3 << 20))]
        assert process.ready


@pytest.mark.parametrize("error, name, text", [
    ("ValueError('wrong')", "ValueError", "wrong"),
    ("KeyError('wrong')", "KeyError", "KeyError('wrong')"),
    ("ValueError('a' * 10**7)", "ValueError", "a" * helper.TEXT_LIMIT),
])
def test_an_error_of_the_job_leaves_the_process_ready(start, error, name, text):
    process = start(f"def work(job): raise {error}\n")
    for _ in range(2):
        with pytest.raises(Failed) as failure:
            list(process.do("job", 60))
        assert (failure.value.name, str(failure.value)) == (name, text) and process.ready


def test_what_others_print_does_not_get_into_the_answers(start):
    process = start("""
        def work(job):
            os.write(1, b"noise")
            print("noise", flush=True)
            subprocess.run([sys.executable, "-c", "import sys; print(sys.stdin.read() + 'noise')"], check=True)
            yield os.read(0, 10).decode(), b""
    """)
    assert list(process.do("job", 60)) == [("", b"")]


# --- memory ---


@pytest.fixture(params=["the server", "the process"])
def only_one_looks(request, monkeypatch):
    """The code for the process. Each of the two finds what is too much, when something keeps the other from looking."""
    if request.param == "the server":
        return "helper._check = lambda: None"
    monkeypatch.setattr(limits, "LOOK_SECONDS", 3600)
    return ""


def test_memory_over_the_limit_ends_it(start, only_one_looks):
    process = start(only_one_looks + textwrap.dedent("""
        def work(job, kept=[]):
            while True:
                if len(kept) < 100:
                    kept.append(b"x" * (10 << 20))
                time.sleep(0.01)
            yield
    """))
    assert why(process) == TOO_LARGE


def test_a_long_call_into_c_does_not_hold_up_the_look(start):
    """While Python builds this list, which has no end, no other thread of the process runs."""
    process = start("def work(job): return list(iter(int, 1))")
    began = time.monotonic()
    assert why(process) == TOO_LARGE and time.monotonic() - began < 30


def test_the_server_looks_fifty_times_a_second(start):
    """A program that is done with its memory soon ends unseen when nobody looks for half a second. How long a look takes
    itself is the quickest of two hundred: a busy computer holds up one or the other."""
    process = start("def work(job): yield 0, b''")
    assert len(list(process.do("job", 60))) == 1
    waits, looks = [], []

    class Over:
        def wait(self, seconds: float) -> bool:
            waits.append(seconds)
            looks.append(time.monotonic())
            return len(waits) > 200

    assert process._look(Over()) == "" and waits == [0.02] * 201, "after four seconds as well"
    assert min(after - before for before, after in itertools.pairwise(looks)) < 0.2


def test_memory_given_back_between_two_looks_counts(start, monkeypatch):
    monkeypatch.setattr(limits, "LOOK_SECONDS", 3)
    process = start("""
        helper._check = lambda: None
        def work(job):
            b"x" * (400 << 20)
            time.sleep(120)
            yield
    """)
    assert why(process) == TOO_LARGE


def test_an_answer_that_took_too_much_is_none(start, monkeypatch):
    """However short that was, and whoever did not look then."""
    monkeypatch.setattr(limits, "LOOK_SECONDS", 3600)
    process = start("""
        limits.LOOK_SECONDS = 3600
        def work(job):
            yield len(b"x" * (400 << 20)), b""
    """)
    assert why(process) == TOO_LARGE


def test_an_answer_longer_than_any_is_none(start, monkeypatch):
    monkeypatch.setattr(helper, "LINE_BYTES", MB)
    monkeypatch.setattr(helper, "EXIT_SECONDS", 30)
    process, began = start("def work(job): yield 'x' * (2 << 20), b''"), time.monotonic()
    assert why(process) == TOO_LARGE and time.monotonic() - began < 20, "at once"


def test_the_system_refuses_twice_the_limit_when_nobody_looks(start, monkeypatch):
    """A server that is gone does not look any more. Then the process has to notice that itself, and a long call into C
    would keep it from that until the computer's memory is full."""
    if sys.platform == "darwin":
        pytest.skip("macOS takes no such limit")
    monkeypatch.setattr(limits, "LOOK_SECONDS", 3600)
    process = start("""
        helper._check = lambda: None
        def work(job, size):
            code = "print(len(b'x' * int(__import__('sys').argv[1])))"
            yield subprocess.run([sys.executable, "-c", code, str(size)], capture_output=True).stdout.decode().strip(), b""
            yield len(b"x" * size), b""
    """)
    assert [result for result, _ in process.do("job", 60, 400 * MB)] == [str(400 * MB), 400 * MB]
    results = process.do("job", 60, 700 * MB)
    assert next(results)[0] == ""  # what it starts has the limit too
    with pytest.raises(Ended) as end:
        next(results)
    assert end.value.why == TOO_LARGE


# How a program is often started on Windows: the one with its name only starts the real one and waits for it. Chocolatey
# and Scoop do so with ffmpeg, and Python in a virtual environment.
STARTER = "import subprocess, sys; sys.exit(subprocess.call([sys.executable, '-c', *sys.argv[1:]]))"
TAKES = "import sys, time; kept = b'x' * int(sys.argv[1]); print(flush=True); time.sleep(300)"
# What starts the programs that deal with a video has limits of its own. They count and end here like any other.
BOTH = pytest.mark.parametrize("popen", ["subprocess.Popen", "limits.Program"])


@BOTH
@pytest.mark.parametrize("code, programs", [([TAKES], [400]), ([STARTER, TAKES], [400]), ([TAKES], [160, 160])], ids=[
    "one", "one behind a starter", "two together"])
def test_the_memory_of_what_it_starts_counts(start, code, programs, popen):
    process = start("""
        def work(job, code, sizes, programs=[]):
            for size in sizes:  # kept, because on Windows a limits.Program nobody has any more ends
                programs.append(POPEN([sys.executable, "-c", *code, str(size)], stdout=subprocess.PIPE))
                programs[-1].stdout.readline()
            time.sleep(300)
            yield
    """.replace("POPEN", popen))
    assert why(process, code, [size * MB for size in programs], seconds=20) == TOO_LARGE


def test_a_program_that_is_only_beginning_does_not_count_twice(start, monkeypatch):
    """Until it has become another program, it is a copy of the one that starts it."""
    if sys.platform == "win32":
        pytest.skip("Windows makes no copies")
    monkeypatch.setattr(limits, "LOOK_SECONDS", 0.3)
    process = start("""
        def work(job, kept=[]):
            kept.append(b"x" * (200 << 20))
            for _ in range(6):
                subprocess.run([sys.executable, "-c", ""], preexec_fn=lambda: time.sleep(0.25), check=True)
            yield 1, b""
    """)
    assert list(process.do("job", 60)) == [(1, b"")]


def test_the_memory_of_another_process_is_known(start):
    process = start("""
        def work(job, kept=[]):
            kept.append(b"x" * (200 << 20))
            yield os.getpid(), b""
    """)
    [(number, _)] = process.do("job", 60)
    process._process.held()
    assert 200 * MB < limits.peak(number) <= process._process.held() < 300 * MB


def test_the_process_behind_a_starter_is_known_by_its_number(start):
    """Where Windows takes a program into no job, it is measured and ended by the number it tells: sys.executable may be only
    a starter."""
    process = start("def work(job): yield os.getpid(), b''")
    [(number, _)] = process.do("job", 60)
    assert process._process.inner == number


def test_a_process_nobody_knows_has_no_number():
    with pytest.raises(OSError):
        limits.peak(0x7FFFFFF0)


def not_here(*_):
    raise PermissionError("not here")


LOOKS_NOT = """
def not_here(number): raise PermissionError("not here")
limits.peak = not_here
"""


@pytest.fixture(params=[("memory", "not here"), ("programs", "missing from the list of its own group")], ids=lambda one: one[0])
def hidden(monkeypatch, request):
    """A system that hides from the server what other processes take, or which ones there are. An empty list is how macOS
    says that it can't tell which programs belong together."""
    hides, reason = request.param
    monkeypatch.setattr(limits, "peak", not_here if hides == "memory" else lambda number: 1)
    if hides == "programs":
        monkeypatch.setattr(limits.Program, "members", lambda self: [])
    monkeypatch.setattr(limits, "hides_others", True)
    return reason


@pytest.mark.parametrize("limited, code", [(True, LOOKS_NOT), (False, "")], ids=["a limit of its own", "a look at itself"])
def test_where_the_system_hides_a_process_one_limit_is_enough(start, hidden, capfd, limited, code):
    if limited and sys.platform == "darwin":
        pytest.skip("macOS takes no such limit")
    process = start(code + "def work(job): yield 1, b''")
    process._process.limited = limited
    assert list(process.do("job", 60)) == [(1, b"")]
    said = capfd.readouterr().err
    assert "WARNING: this system doesn't say how much memory" in said and hidden in said
    assert process._module in helper._begun, "from now on the server does none of this itself"


def test_only_macos_hides_other_processes():
    assert limits.hides_others == (sys.platform == "darwin")


def test_elsewhere_a_look_at_itself_is_not_enough(start, hidden, monkeypatch):
    monkeypatch.setattr(limits, "hides_others", False)
    process = start("def work(job): yield 1, b''")
    process._process.limited = False
    with pytest.raises(Ended, match=f"nothing here limits its memory: .*{hidden}") as end:
        list(process.do("job", 60))
    assert end.value.why == NEVER_BEGAN


def test_a_hidden_process_ends_itself(start, hidden, monkeypatch):
    """The server doesn't see it here, and no system limits it, as on a Mac."""
    monkeypatch.setattr(limits, "_limit", lambda number, most: False)
    process = start("""
        def work(job):
            held = []
            for _ in range(60):
                held.append(b'x' * (10 << 20))
                time.sleep(0.01)
            time.sleep(300)  # it must not take an answer to notice it
            yield 1, b''
    """, system=1 << 40)
    assert process._process.limited == (sys.platform == "win32")
    assert why(process, seconds=30) == TOO_LARGE


def test_a_process_nothing_limits_does_no_work(start, hidden, capfd):
    process = start(LOOKS_NOT + "def work(job): yield 1, b''")
    process._process.limited = False
    with pytest.raises(Ended, match=f"nothing here limits its memory: .*{hidden}") as end:
        list(process.do("job", 60))
    assert end.value.why == NEVER_BEGAN
    process.close()
    process = start(LOOKS_NOT + "def work(job): yield 1, b''", unlimited=True)
    process._process.limited = False
    assert list(process.do("job", 60)) == [(1, b"")]
    assert hidden in capfd.readouterr().err


@pytest.mark.skipif(sys.platform != "darwin", reason="only macOS can lock an app in like this")
@pytest.mark.parametrize("hidden", ["process-info-listpids", "process-info*"])
def test_a_process_works_for_an_app_that_macos_locks_in(tmp_path, hidden):
    """As apps from the App Store are, and what they start."""
    work = "from reel_lens import helper\ndef work(job): yield 1, b''\nif __name__ == '__main__': helper.serve(work, ())\n"
    (tmp_path / "work.py").write_text(work)
    server = "from reel_lens import helper; print(next(helper.Helper('work', most=300 << 20).do('job', 60))[0])"
    locked = ["/usr/bin/sandbox-exec", "-p", f"(version 1)(allow default)(deny {hidden})"]
    env = {**os.environ, "PYTHONPATH": with_pythonpath(tmp_path)}
    run = subprocess.run([*locked, sys.executable, "-c", server], env=env, capture_output=True, text=True, timeout=120)
    assert run.stdout == "1\n" and "WARNING: this system doesn't say how much memory" in run.stderr, run.stderr


def test_without_a_job_of_windows_its_limits_hold(start, monkeypatch, capfd):
    monkeypatch.setattr(limits, "_Job", not_here)
    assert why(start("def work(job): return [time.sleep(20)]"), seconds=1) == TOO_LATE
    assert why(start("def work(job): return [b'x' * (400 << 20), time.sleep(20)]"), seconds=10) == TOO_LARGE
    assert ("Windows makes no job" in capfd.readouterr().err) == (sys.platform == "win32")


def test_a_look_that_fails_ends_it(start, monkeypatch, capfd):
    """Otherwise it would go on without any limit."""
    monkeypatch.setattr(limits.Program, "held", lambda self: [].pop())
    assert why(start("def work(job): return [time.sleep(20)]"), seconds=10) == CRASHED
    assert "can't look at a process any more, so it ends: IndexError" in capfd.readouterr().err


def test_an_answer_without_an_end_is_too_large(start, monkeypatch):
    monkeypatch.setattr(helper, "LINE_BYTES", 1000)
    assert why(start("def work(job): yield 'x' * 2000, b''")) == TOO_LARGE


# --- time, and the end ---

NO_SHELL = """
class Popen(subprocess.Popen):
    def __init__(self, command, **options):
        super().__init__(["/no" + command[0] if command[0] == "/bin/sh" else command[0], *command[1:]], **options)
subprocess.Popen = Popen
"""
HOLDS = """
    def work(job, port):
        code = "import socket, sys, time; s = socket.create_connection(('127.0.0.1', int(sys.argv[1]))); print(flush=True); time.sleep(300)"
        child = {popen}([sys.executable, "-c", code, str(port)], stdout=subprocess.PIPE)
        child.stdout.readline()
        yield "started", b""
        {then}
"""


@BOTH
def test_over_its_time_it_ends_with_all_it_started(start, line, popen):
    port, ended = line
    process = start(HOLDS.format(popen=popen, then="time.sleep(300)"))
    results = process.do("job", 120, port)
    assert next(results)[0] == "started"
    process.until = time.monotonic() + 0.2  # whoever asks may change it
    with pytest.raises(Ended) as end:
        next(results)
    assert end.value.why == TOO_LATE and ended()


@BOTH
@pytest.mark.parametrize("then", ["os._exit(5)", "os.abort()", "return"], ids=["exit", "crash", "closed after its job"])
def test_what_it_started_never_outlives_it(start, line, then, popen):
    port, ended = line
    process = start(HOLDS.format(popen=popen, then=then))
    if then == "return":
        assert [result for result, _ in process.do("job", 60, port)] == ["started"]
        process.close()
    else:
        assert why(process, port) == CRASHED
    assert ended()


def test_what_a_starter_left_ends_with_it(start, line):
    """The time of a program is over for the starter alone, and nobody waits for the real one."""
    port, ended = line
    process = start("""
        def work(job, starter, port):
            code = "import socket, sys, time; s = socket.create_connection(('127.0.0.1', int(sys.argv[1]))); time.sleep(300)"
            with limits.Program([sys.executable, "-c", starter, code, str(port)], stdout=subprocess.PIPE) as program:
                try:
                    program.communicate(timeout=5)
                except limits.TooSlow as exc:
                    yield str(exc), b""
    """)
    began = time.monotonic()
    [(said, _)] = process.do("job", 60, STARTER, port)
    assert "took longer than 5 seconds" in said and time.monotonic() - began < 30 and process.ready
    process.close()
    assert ended()


@BOTH
@pytest.mark.parametrize("before, then", [
    ("", "time.sleep(300)"),
    ("", "__import__('re').match('(a*)*b', 'a' * 60)"),
    ("", "list(iter(int, 1))"),
    (NO_SHELL, "time.sleep(300)"),
], ids=["waits", "in a search without end", "in a call that takes memory", "waits without a shell"])
def test_it_ends_with_the_server(tmp_path, monkeypatch, line, before, then, popen):
    port, ended = line
    work = "import os, subprocess, sys, time\nfrom reel_lens import helper, limits\n" + before
    work += textwrap.dedent(HOLDS.format(popen=popen, then=then))
    (tmp_path / "work.py").write_text(work + "\nhelper.serve(work, ())\n")
    server = """
        import sys, time
        from reel_lens import helper
        results = helper.Helper("work", most=300 << 20).do("job", 300, int(sys.argv[1]))
        print(next(results), flush=True)
        helper.limits.LOOK_SECONDS = 3600
        time.sleep(300)
    """
    command = [sys.executable, "-c", textwrap.dedent(server), str(port)]
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(tmp_path), *filter(None, [os.environ.get("PYTHONPATH")])]))
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as process:
        assert b"started" in process.stdout.readline()
        process.kill()
    assert ended()


@pytest.mark.skipif(sys.platform != "linux", reason="how a Linux container gives its first process what others left")
def test_nothing_is_left_where_the_server_is_the_first_process():
    """There an ended process stays in the list until its parent asks for it. A container allows some thousands."""
    code = """
        import ctypes, os
        from reel_lens import helper, reader
        assert ctypes.CDLL(None).prctl(36, 1, 0, 0, 0) == 0  # PR_SET_CHILD_SUBREAPER: like the first process
        try:
            reader.probe(os.devnull)
        except ValueError:
            pass
        try:
            print(helper._begun, os.waitpid(-1, os.WNOHANG))
        except ChildProcessError:
            print("nothing")
    """
    run = subprocess.run([sys.executable, "-c", textwrap.dedent(code)], capture_output=True, text=True, timeout=60)
    assert run.stdout == "nothing\n", run.stderr


@pytest.mark.parametrize("code", [1, 3, 139, 0xC0000005])
def test_a_crash_is_named(start, code):
    code = code if sys.platform == "win32" else code & 255
    process = start(f"def work(job): os._exit({code - (code >> 31 << 32)})")
    with pytest.raises(Ended, match=f"^exit code {code}$") as end:
        list(process.do("job", 60))
    assert end.value.why == CRASHED


@pytest.mark.parametrize("groups", [True, False])
def test_a_process_that_says_no_more_is_ended(start, monkeypatch, groups):
    """Also in a process of helper.py, where it has no group of its own."""
    monkeypatch.setattr(limits, "groups", groups)
    monkeypatch.setattr(helper, "EXIT_SECONDS", 0.2)
    monkeypatch.setattr(limits, "LONGEST_SECONDS", 20)
    process = start("def work(job): helper._answers.close(); time.sleep(300)")
    began = time.monotonic()
    assert why(process) == (CRASHED if sys.platform == "win32" else TOO_LARGE)  # -9, as if the system had stopped it
    assert time.monotonic() - began < 30


def test_a_process_the_system_stops_counts_as_too_large(start):
    if sys.platform == "win32":
        pytest.skip("Windows does not stop programs when memory runs out")
    assert why(start("def work(job): os.kill(os.getpid(), 9)")) == TOO_LARGE


def test_without_memory_it_counts_as_too_large(start):
    assert why(start("def work(job): raise MemoryError")) == TOO_LARGE


@pytest.mark.skipif(sys.version_info < (3, 12), reason="Python 3.11 can't tell")
@pytest.mark.parametrize("what", ["bytearray(10**15)", "raise expat"], ids=["Python", "expat"])
def test_a_library_that_goes_on_without_memory_is_stopped(start, what):
    """yt-dlp then says that it doesn't know the site."""
    assert why(start(f"""
        from xml.etree.ElementTree import ParseError
        expat = ParseError("out of memory: line 1, column 0")
        expat.code = 1

        def work(job):
            try:
                {what}
            except Exception:
                yield 1, b""
    """)) == TOO_LARGE


def test_ctrl_c_is_for_the_server(start):
    if sys.platform == "win32":
        pytest.skip("Windows sends it to a whole console, and this process has none")
    process = start("def work(job): yield 1, b''")
    list(process.do("job", 60))
    process._process.send_signal(signal.SIGINT)
    assert list(process.do("job", 60)) == [(1, b"")]


@pytest.mark.skipif(sys.platform == "win32", reason="there a job ends it with the server")
def test_a_missing_shell_is_named_in_the_log(start, capfd):
    process = start(NO_SHELL + "\nhelper.subprocess = subprocess\ndef work(job): yield 1, b''")
    assert list(process.do("job", 60)) == [(1, b"")]
    assert "if the server is killed, this process goes on" in capfd.readouterr().err


def test_no_thread_is_left(start):
    before = threading.active_count()
    process = start("def work(job): yield 1, b''")
    list(process.do("job", 60))
    assert threading.active_count() == before
    process.close()
    assert process._process.stdin.closed and process._process.stdout.closed
    assert sys.platform == "win32" or process._alive.closed


# --- where none starts ---


@pytest.mark.parametrize("code", [0, 1, helper.NO_MEMORY])
def test_a_process_that_never_begins_is_told_apart(start, code):
    assert why(start(f"os._exit({code})")) == NEVER_BEGAN
    assert list(start("def work(job): yield 1, b''").do("job", 60))
    helper._begun.update({"work_2", "work_3"})  # as if there had been one for these before
    assert why(start("os._exit(1)")) == CRASHED


@pytest.mark.parametrize("number, of_windows", [
    (errno.ENOMEM, 0), (errno.EAGAIN, 0), (errno.EMFILE, 0), (errno.ENFILE, 0), (errno.EINVAL, 14), (errno.EINVAL, 1450),
    (errno.EINVAL, 1455)])
def test_no_room_for_a_process_now_does_not_mean_there_can_be_none(start, monkeypatch, number, of_windows):
    """Otherwise the server would read a file itself, without the limits, because another call has taken the memory."""

    def no_room(*_, **__):
        error = OSError(number, "no room")
        if of_windows:
            error.winerror = of_windows
        raise error

    monkeypatch.setattr(limits, "Program", no_room)
    with pytest.raises(OSError, match="no room"):
        start("def work(job): yield 1, b''")


def test_a_process_that_is_slow_to_begin_is_late_and_not_missing(start):
    assert why(start("time.sleep(300)"), seconds=0.5) == TOO_LATE


def test_in_a_virtual_environment_one_process_starts_and_not_two(tmp_path):
    """On Windows python.exe is only a starter there. The process still has to be in the environment of the server."""
    venv.EnvBuilder(symlinks=sys.platform != "win32").create(tmp_path / "venv")
    [python] = (tmp_path / "venv").glob("*/python.exe" if sys.platform == "win32" else "bin/python")
    where = "[sys.executable, sys.prefix, sys.base_prefix, sys.path, sys.flags.safe_path, dict(os.environ)]"
    (tmp_path / "work.py").write_text(textwrap.dedent(f"""
        import os, sys
        from reel_lens import helper
        def work(job): yield {where}, b""
        if __name__ == "__main__": helper.serve(work, ())
    """))
    code = f"""
        import json, os, sys
        from reel_lens import helper
        process = helper.Helper("work", most=300 << 20)
        [(there, _)] = process.do("job", 60)
        program = process._process
        held = program.limited, program.pid in program.members()
        print(json.dumps([there, {where}, program.pid == program.inner, held]))
    """
    paths = [str(tmp_path), *filter(None, sys.path)]
    env = {**os.environ, "PYTHONPATH": with_pythonpath(*paths)}
    run = subprocess.run([python, "-P", "-c", textwrap.dedent(code)], env=env, capture_output=True, text=True, timeout=120)
    there, here, one, (limited, counted) = json.loads(run.stdout)
    assert there == here and one
    assert counted and limited is (sys.platform != "darwin"), "the real Python itself is in the job with the limits"
    assert os.path.samefile(there[0], python) and os.path.samefile(there[1], tmp_path / "venv")


@pytest.fixture
def on_windows(tmp_path, monkeypatch):
    """The parts of a virtual environment there."""
    for name in ("real.exe", "python.exe", "pyvenv.cfg"):
        (tmp_path / name).write_text("")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "_base_executable", str(tmp_path / "real.exe"), raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    return tmp_path


def test_windows_starts_the_real_python_of_a_virtual_environment(on_windows, monkeypatch):
    started = []

    def program(command, env, **_):
        started.append((command[0], env))
        raise OSError("not in this test")

    monkeypatch.setattr(limits, "Program", program)
    with pytest.raises(Ended):
        Helper("work", most=MB)
    env = {**os.environ, "__PYVENV_LAUNCHER__": str(on_windows / "python.exe")}
    assert started == [(str(on_windows / "real.exe"), env)]


@pytest.mark.parametrize("missing", ["real.exe", "python.exe", "pyvenv.cfg"])
def test_an_incomplete_virtual_environment_is_not_passed_over(on_windows, missing):
    """The real Python alone could find another reel-lens. The starter ends with an error, or there is none to start."""
    (on_windows / missing).unlink()
    assert helper._python() == (str(on_windows / "python.exe"), None)


def test_only_windows_starts_another_python(on_windows, monkeypatch):
    monkeypatch.delattr(sys, "_base_executable")
    assert helper._python() == (sys.executable, None)
    monkeypatch.setattr(sys, "_base_executable", str(on_windows / "real.exe"), raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    assert helper._python() == (sys.executable, None)


@pytest.mark.parametrize("missing", ["no such python", "", None])
def test_without_python_none_begins(monkeypatch, missing):
    monkeypatch.setattr(sys, "executable", missing)
    with pytest.raises(Ended) as end:
        Helper("work", most=MB)
    assert end.value.why == NEVER_BEGAN
    helper._begun.add("work")
    with pytest.raises(OSError):
        Helper("work", most=MB)
