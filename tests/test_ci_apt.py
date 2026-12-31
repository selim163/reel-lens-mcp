"""scripts/ci_apt.py: the Whisper jobs download espeak-ng without getting stuck on a slow mirror.

A package mirror that sends a trickle holds apt for minutes (actions/runner-images#14823); from
14:35 UTC on 2026-12-08 that timed out the `whisper` job in 10 of 10 jobs on the runners' AWS
mirrors. These tests check, offline and without apt, that the script gives each command a time
limit while there is another mirror to go to, strikes the mirror apt tries first when a command
fails or runs over, never strikes the last one, and stops a command that runs over together with
its children; and that both workflows install only what it downloaded.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "ci_apt.py"
_spec = importlib.util.spec_from_file_location("ci_apt", SCRIPT)
apt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(apt)

# /etc/apt/apt-mirrors.txt as the runners had it on 2026-12-08 (the job logs show the sizes:
# "Get:1 file:/etc/apt/apt-mirrors.txt Mirrorlist [144 B]" on Azure, "[152 B]" on AWS)
AZURE = (
    "http://azure.archive.ubuntu.com/ubuntu/\tpriority:1\n"
    "https://archive.ubuntu.com/ubuntu/\tpriority:2\n"
    "https://security.ubuntu.com/ubuntu/\tpriority:3\n"
)
AWS = AZURE.replace("azure.archive", "us-west-2.ec2.archive")
UPDATE = ["apt-get", "update"]
DOWNLOAD = ["apt-get", "install", "--download-only", "-y", "--no-install-recommends", "espeak-ng"]


def test_the_runners_lists_are_the_ones_in_the_job_logs():
    assert len(AZURE.encode()) == 144 and len(AWS.encode()) == 152


@pytest.mark.parametrize("listed", [AZURE, AWS])
def test_the_runners_own_mirror_goes_first_then_archive_then_security(listed):
    kept, struck = apt.strike_first(listed)
    assert struck == [listed.splitlines()[0]]
    assert kept == "".join(listed.splitlines(keepends=True)[1:])
    kept, struck = apt.strike_first(kept)
    assert struck == ["https://archive.ubuntu.com/ubuntu/\tpriority:2"]
    assert kept == "https://security.ubuntu.com/ubuntu/\tpriority:3\n"
    assert apt.strike_first(kept) == (kept, [])  # the last mirror stays


def test_priorities_compare_as_numbers_and_a_mirror_without_one_goes_last():
    listed = "http://a/\tpriority:10\nhttp://b/\nhttp://c/\tpriority:9\n"
    assert apt.strike_first(listed) == ("http://a/\tpriority:10\nhttp://b/\n", ["http://c/\tpriority:9"])
    assert apt.strike_first("http://a/\nhttp://b/\tpriority:5 type:deb\n")[1] == ["http://b/\tpriority:5 type:deb"]
    assert apt.mirrors("http://a/\tpriority:1x\n") == [(0, float("inf"))]  # not a priority


def test_mirrors_of_the_same_priority_go_together_or_not_at_all():
    """apt picks at random between mirrors of the same priority, so striking one of them could
    leave the slow one in."""
    listed = "http://a/\tpriority:1\nhttp://b/\tpriority:1\nhttp://c/\tpriority:2\n"
    assert apt.strike_first(listed) == ("http://c/\tpriority:2\n", ["http://a/\tpriority:1", "http://b/\tpriority:1"])
    for same in ("http://a/\tpriority:1\nhttp://b/\tpriority:1\n", "http://a/\nhttp://b/\n", "http://a/\n", ""):
        assert apt.strike_first(same) == (same, [])


def test_comments_and_blank_lines_are_kept_and_are_no_mirror():
    listed = "# runner image\n\nhttp://a/\tpriority:1\n#http://x/\tpriority:0\nhttp://b/\tpriority:2\n"
    assert apt.strike_first(listed) == ("# runner image\n\n#http://x/\tpriority:0\nhttp://b/\tpriority:2\n", ["http://a/\tpriority:1"])
    assert apt.strike_first("# only a comment\nhttp://a/\tpriority:1\n")[1] == []
    indented = "   \n  # http://x/\tpriority:0\nhttp://a/\tpriority:1\n \t\nhttp://b/\tpriority:2\n"
    assert apt.mirrors(indented) == [(2, 1), (4, 2)]
    assert apt.strike_first(indented) == ("   \n  # http://x/\tpriority:0\n \t\nhttp://b/\tpriority:2\n", ["http://a/\tpriority:1"])


class FakeApt:
    """Stands in for run(): answers each command from a script of results and records it with
    its time limit and the mirror list at that moment."""

    def __init__(self, mirrors: Path, results: list[bool]):
        self.mirrors, self.results, self.calls = mirrors, list(results), []

    def __call__(self, command, seconds):
        listed = self.mirrors.read_text(encoding="utf-8") if self.mirrors.exists() else None
        self.calls.append((command, seconds, listed))
        return self.results.pop(0)


@pytest.fixture
def mirror_list(tmp_path, monkeypatch):
    path = tmp_path / "apt-mirrors.txt"
    monkeypatch.setattr(apt, "MIRRORS", path)
    return path


def fake(monkeypatch, mirrors, results):
    runner = FakeApt(mirrors, results)
    monkeypatch.setattr(apt, "run", runner)
    return runner


def test_a_healthy_mirror_downloads_once_with_time_limits(mirror_list, monkeypatch):
    mirror_list.write_text(AWS, encoding="utf-8")
    runner = fake(monkeypatch, mirror_list, [True, True])
    assert apt.main(["espeak-ng"]) == 0
    assert [(c, s) for c, s, _ in runner.calls] == [(UPDATE, 60), (DOWNLOAD, 60)]
    assert mirror_list.read_text(encoding="utf-8") == AWS


def test_a_slow_download_moves_on_to_the_next_mirror(mirror_list, monkeypatch):
    """Three of the ten 2026-12-08 timeouts: the index came down, then the packages trickled."""
    mirror_list.write_text(AWS, encoding="utf-8")
    runner = fake(monkeypatch, mirror_list, [True, False, True, True])
    assert apt.main(["espeak-ng"]) == 0
    assert [c for c, _, _ in runner.calls] == [UPDATE, DOWNLOAD, UPDATE, DOWNLOAD]
    assert runner.calls[2][2] == runner.calls[3][2] == AZURE.split("\n", 1)[1]  # update again on the new mirror
    assert [s for _, s, _ in runner.calls] == [60, 60, 60, 60]


def test_a_slow_update_moves_on_without_downloading_from_that_mirror(mirror_list, monkeypatch):
    """The other seven: the index itself trickled or never came down."""
    mirror_list.write_text(AWS, encoding="utf-8")
    runner = fake(monkeypatch, mirror_list, [False, True, True])
    assert apt.main(["espeak-ng"]) == 0
    assert [c for c, _, _ in runner.calls] == [UPDATE, UPDATE, DOWNLOAD]


def test_the_last_mirror_gets_no_time_limit_and_is_never_struck(mirror_list, monkeypatch):
    """With nothing to change to, a slow mirror is still better than none; the step's
    timeout-minutes ends a hopeless wait."""
    mirror_list.write_text(AWS, encoding="utf-8")
    runner = fake(monkeypatch, mirror_list, [False, False, False, False, False, False])
    assert apt.main(["espeak-ng"]) == 1
    assert [(c, s) for c, s, _ in runner.calls] == [
        (UPDATE, 60), (UPDATE, 60), (UPDATE, None), (UPDATE, None),
    ]
    assert len(runner.calls) == apt.ATTEMPTS
    assert mirror_list.read_text(encoding="utf-8") == "https://security.ubuntu.com/ubuntu/\tpriority:3\n"


def test_without_a_mirror_list_apt_just_tries_again(mirror_list, monkeypatch):
    """Arm runners use ports.ubuntu.com without a list."""
    runner = fake(monkeypatch, mirror_list, [False, True, True])
    assert apt.main(["espeak-ng"]) == 0
    assert [(c, s, m) for c, s, m in runner.calls] == [(UPDATE, None, None), (UPDATE, None, None), (DOWNLOAD, None, None)]
    assert not mirror_list.exists()


def test_every_package_is_downloaded_with_the_options_of_the_install(mirror_list, monkeypatch):
    runner = fake(monkeypatch, mirror_list, [True, True])
    assert apt.main(["espeak-ng", "libsndfile1"]) == 0
    assert runner.calls[1][0] == [*DOWNLOAD, "libsndfile1"]


@pytest.mark.parametrize("argv", [[], ["-y", "espeak-ng"], ["espeak-ng", "--no-download"]])
def test_only_package_names_are_taken(argv, mirror_list, monkeypatch, capsys):
    runner = fake(monkeypatch, mirror_list, [])
    assert apt.main(argv) == 2
    assert runner.calls == [] and "usage" in capsys.readouterr().err


# --- run(): real processes -----------------------------------------------------------------------


def python(code: str) -> list[str]:
    return [sys.executable, "-c", code]


def test_run_reports_success_and_failure(capfd):
    assert apt.run(python("pass"), 30) is True
    assert apt.run(python("raise SystemExit(100)"), None) is False
    out, err = capfd.readouterr()
    assert "exit code 100" in err and out == ""


def test_a_command_that_runs_over_is_stopped_at_its_limit(capfd):
    start = time.monotonic()
    assert apt.run(python("import time; time.sleep(60)"), 1) is False
    assert time.monotonic() - start < 20
    assert "still running after 1 s" in capfd.readouterr().err


@pytest.fixture
def there(monkeypatch):
    """There the command and its child get as far as the test needs before a limit begins: the n-th limit begins once the
    n-th file in `there.files` has something in it. A computer that stood still while they started let the limit pass
    before the child was there. `there.limits` are the limits as apt.run gave them."""
    seen = SimpleNamespace(files=[], limits=[])

    class Started(subprocess.Popen):
        def wait(self, timeout=None):
            seen.limits.append(timeout)
            if seen.files:
                file, until = seen.files.pop(0), time.monotonic() + 20
                while not (file.exists() and file.stat().st_size) and self.poll() is None and time.monotonic() < until:
                    time.sleep(0.01)
            return super().wait(timeout)

    monkeypatch.setattr(apt, "subprocess", SimpleNamespace(Popen=Started, TimeoutExpired=subprocess.TimeoutExpired))
    return seen


@pytest.mark.skipif(os.name != "posix", reason="process groups")
def test_its_children_are_stopped_too(tmp_path, there):
    """apt-get downloads through child processes (/usr/lib/apt/methods/http); left running they
    would keep the slow connection and the lock on the partial files."""
    pid_file = tmp_path / "child"
    code = (
        "import subprocess, sys, time, pathlib\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"pathlib.Path({str(pid_file)!r}).write_text(str(child.pid))\n"
        "time.sleep(60)\n"
    )
    there.files = [pid_file]
    assert apt.run(python(code), 2) is False
    assert there.limits[0] == 2
    child = int(pid_file.read_text())
    for _ in range(100):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)  # an orphan is reaped by init a moment later
    else:
        os.kill(child, 9)
        pytest.fail("the child of the stopped command is still running")


def wait_until_gone(pid: int) -> bool:
    for _ in range(100):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)  # an orphan is reaped by init a moment later
    os.kill(pid, 9)
    return False


@pytest.mark.skipif(os.name != "posix", reason="process groups")
def test_a_child_that_outlives_the_command_is_killed(tmp_path, there):
    """apt-get ends on SIGTERM; a download process that ignores it must not stay behind."""
    pid_file = tmp_path / "child"
    child = (
        "import os, signal, time, pathlib\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))\n"
        "time.sleep(60)\n"
    )
    code = f"import subprocess, sys, time\nsubprocess.Popen([sys.executable, '-c', {child!r}])\ntime.sleep(60)\n"
    there.files = [pid_file]
    start = time.monotonic()
    assert apt.run(python(code), 3) is False
    assert time.monotonic() - start < apt.STOP_S  # apt-get itself ended on SIGTERM
    assert there.limits[:2] == [3, apt.STOP_S]
    assert wait_until_gone(int(pid_file.read_text())), "the child that ignored SIGTERM is still running"


@pytest.mark.skipif(os.name != "posix", reason="signals")
def test_a_command_gets_time_to_stop_before_sigkill(tmp_path, there):
    """A command gets SIGTERM and STOP_S seconds to end on its own; SIGKILL comes only after that."""
    ready, done = tmp_path / "ready", tmp_path / "cleaned up"
    code = (
        "import signal, sys, time, pathlib\n"
        "def stop(*_):\n"
        "    time.sleep(0.5)\n"
        f"    pathlib.Path({str(done)!r}).write_text('yes')\n"
        "    sys.exit(0)\n"
        "signal.signal(signal.SIGTERM, stop)\n"
        f"pathlib.Path({str(ready)!r}).write_text('yes')\n"
        "time.sleep(60)\n"
    )
    there.files = [ready]
    assert apt.run(python(code), 3) is False
    assert done.read_text() == "yes"
    assert there.limits[:2] == [3, apt.STOP_S]


@pytest.mark.skipif(os.name != "posix", reason="process groups")
def test_every_process_of_the_command_gets_sigterm_first(tmp_path, monkeypatch, there):
    """SIGTERM goes to every process of the command, not only to apt-get."""
    monkeypatch.setattr(apt, "STOP_S", 2)
    ready, both, done = tmp_path / "ready", tmp_path / "both are", tmp_path / "child got SIGTERM"
    child = (
        "import signal, sys, time, pathlib\n"
        "def stop(*_):\n"
        f"    pathlib.Path({str(done)!r}).write_text('yes')\n"
        "    sys.exit(0)\n"
        "signal.signal(signal.SIGTERM, stop)\n"
        f"pathlib.Path({str(ready)!r}).write_text('yes')\n"
        "time.sleep(60)\n"
    )
    code = (
        "import signal, subprocess, sys, time, pathlib\n"
        f"subprocess.Popen([sys.executable, '-c', {child!r}])\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        f"while not pathlib.Path({str(ready)!r}).exists(): time.sleep(0.01)\n"
        f"pathlib.Path({str(both)!r}).write_text('yes')\n"
        "time.sleep(60)\n"
    )
    there.files = [both, done]
    assert apt.run(python(code), 3) is False
    assert done.read_text() == "yes"
    assert there.limits[:2] == [3, 2]


@pytest.mark.skipif(os.name != "posix", reason="process groups")
def test_a_group_with_only_zombies_left_is_no_error(monkeypatch):
    """macOS answers killpg with EPERM, not ESRCH, when only zombies are left in the group (seen in
    CI on macOS 26: an orphaned child had ended but was not reaped yet)."""
    killpg = os.killpg

    def only_zombies_left(pid, signum):
        if signum == apt.signal.SIGKILL:
            raise PermissionError(1, "Operation not permitted")
        killpg(pid, signum)

    monkeypatch.setattr(apt.os, "killpg", only_zombies_left)
    assert apt.run(python("import time; time.sleep(60)"), 1) is False


@pytest.mark.skipif(os.name != "posix", reason="signals")
def test_a_command_that_ignores_sigterm_is_killed(monkeypatch):
    monkeypatch.setattr(apt, "STOP_S", 1)
    code = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('ready', flush=True); time.sleep(60)"
    start = time.monotonic()
    assert apt.run(python(code), 1) is False
    assert time.monotonic() - start < 15


def test_the_script_runs_main_when_started():
    result = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, check=False)
    assert result.returncode == 2 and "usage: ci_apt.py PACKAGE..." in result.stderr
    assert result.stdout == ""


# --- the workflows -------------------------------------------------------------------------------


def espeak_step(workflow: str, job: str) -> dict:
    data = yaml.safe_load((ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8"))
    (step,) = [s for s in data["jobs"][job]["steps"] if "espeak-ng" in s.get("run", "")]
    return step


@pytest.mark.parametrize(("workflow", "job"), [("ci.yml", "whisper"), ("nightly.yml", "whisper-newest")])
def test_the_whisper_jobs_install_only_what_the_script_downloaded(workflow, job):
    step = espeak_step(workflow, job)
    assert step["run"].splitlines() == [
        "sudo python3 scripts/ci_apt.py espeak-ng",
        "sudo apt-get install -y --no-install-recommends espeak-ng --no-download",
        "espeak-ng --version",
    ]
    # Two mirrors can be struck, each after at most two commands at their limit and the wait for
    # them to stop; the last one gets at least the old step's 5 minutes (it usually took 8 to 50 s).
    assert step["timeout-minutes"] * 60 >= 2 * 2 * (apt.LIMIT_S + apt.STOP_S) + 5 * 60
