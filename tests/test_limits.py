"""The limits for every program that has to do with a video (limits.py).

The programs here are Python. Most tests run on every system without exception: they are what shows that the limits are
there on Windows and macOS too.
"""

from __future__ import annotations

import ast
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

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
def test_a_program_over_a_limit_is_ended(monkeypatch, code, error, words, starter):
    """With all it started, so nobody holds its pipes any more."""
    monkeypatch.setattr(limits, "MOST_BYTES", 200 * MB)
    monkeypatch.setattr(limits, "SYSTEM_BYTES", 300 * MB)
    began = time.monotonic()
    with pytest.raises(error, match=words), program(code, starter) as run:
        run.communicate(timeout=3 if error is TooSlow else 50)
    assert run.returncode not in (None, 0) and time.monotonic() - began < 40 and run.stdout.closed


@pytest.mark.parametrize("error", [TooMuch, TooSlow])
def test_waiting_has_the_limits_too(monkeypatch, error):
    monkeypatch.setattr(limits, "MOST_BYTES", 200 * MB if error is TooMuch else limits.MOST_BYTES)
    monkeypatch.setattr(limits, "LONGEST_SECONDS", 3 if error is TooSlow else 50)
    began = time.monotonic()
    with pytest.raises(error), program(TAKES, stdout=subprocess.DEVNULL) as run:
        run.wait()
    assert time.monotonic() - began < 40


@pytest.mark.parametrize("starter", [False, True])
def test_the_system_sets_a_limit_by_itself(monkeypatch, starter):
    """Whether the server looks or not. macOS has no such limit."""
    monkeypatch.setattr(limits, "memory", lambda program=None: 1)
    monkeypatch.setattr(limits, "SYSTEM_BYTES", 300 * MB)
    with program(TAKES.replace("time.sleep(60)", ""), starter) as run:
        if sys.platform == "darwin":
            assert run.communicate()[0].split() == [b"has", b"it"]
        else:
            with pytest.raises(TooMuch, match="too large for reel-lens"):
                run.communicate()


@pytest.mark.parametrize("leaves", [False, True])
def test_what_the_program_left_behind_does_not_hold_the_call_up(leaves):
    """It is ended, and where it has left the group of processes, nobody waits for it."""
    code = f"import subprocess; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'], start_new_session={leaves})"
    began = time.monotonic()
    with pytest.raises(TooSlow), program(code) as run:
        run.communicate(timeout=3)
    assert time.monotonic() - began < 20
    assert leaves and sys.platform != "win32" or run.stdout.closed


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


# --- what a system says and does ---


@pytest.mark.parametrize("starter", [False, True])
def test_this_system_says_how_much_memory_a_program_takes(starter):
    if starter and sys.platform == "linux":
        pytest.skip("there the system limits each program by itself, and only the first one is looked at")
    assert 10 * MB < limits.memory() < 4096 * MB
    with program(TAKES, starter) as run:
        assert run.stdout.readline().split() == [b"has", b"it"]
        assert 400 * MB < limits.memory(run) < 900 * MB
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
def test_linux_without_a_shell(monkeypatch, capfd):
    monkeypatch.setattr(limits, "SHELL", ["/no/shell", *limits.SHELL[1:]])
    with program("print('done')") as run:
        assert run.communicate()[0].split() == [b"done"] and run.args[0] == sys.executable
    assert "without /bin/sh" in capfd.readouterr().err


@pytest.mark.skipif(sys.platform != "linux", reason="how Linux gets the limit")
def test_a_lower_limit_of_the_user_stays(monkeypatch):
    import resource

    monkeypatch.setattr(resource, "getrlimit", lambda which: (100 * MB, resource.RLIM_INFINITY))
    assert limits._shell(sys.executable) == []
    monkeypatch.setattr(resource, "getrlimit", lambda which: (limits.SYSTEM_BYTES + 1, resource.RLIM_INFINITY))
    assert limits._shell(sys.executable) == [*limits.SHELL, str(limits.SYSTEM_BYTES >> 10)]


@pytest.mark.skipif(sys.platform != "win32", reason="how Windows gets the limit")
@pytest.mark.parametrize("fails", ["to make one", "to take the program"])
def test_windows_without_a_job(monkeypatch, capfd, fails):
    class Job(limits._Job):
        def __init__(self):
            if fails == "to make one":
                raise OSError("no job")
            super().__init__()
            self._system.CloseHandle(self._handle)
            self._handle = None

    monkeypatch.setattr(limits, "_Job", Job)
    with program("print('done')") as run:
        assert run.communicate()[0].split() == [b"done"]
    assert "its memory is only looked at" in capfd.readouterr().err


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
    """updater.py starts only uv, and only standard library modules may be loaded there."""
    dl.import_yt_dlp()
    assert {place for place in starts(reel_lens) if not place.startswith("updater.py")} == {"limits.py: subprocess.Popen"}
    assert starts(sys.modules["yt_dlp"]) == {"utils/_utils.py: subprocess.Popen"}


def test_the_address_rule_sees_the_program_itself():
    command = ["/usr/bin/ffmpeg", "-i", "http://video.example/a"]
    wrapped = [*limits.SHELL, "1", *command]
    assert limits.without_shell(wrapped[0], wrapped) == (command[0], command)
    for others in (command, "ffmpeg.exe -i http://video.example/a", tuple(command)):
        assert limits.without_shell("x", others) == ("x", others)
    env = {}
    with pytest.raises(addresses.OwnConnections):
        addresses._check_program("/bin/sh", wrapped, None, env)
