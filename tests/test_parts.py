"""reel_lens.parts: are the parts of reel-lens here, and who fetches them how. With the real uv: test_first_start.py."""

from __future__ import annotations

import json
import os
import site
import subprocess
import sys
import sysconfig
import time
from importlib.metadata import Distribution, PackageNotFoundError
from pathlib import Path
from types import SimpleNamespace

import pytest

from reel_lens import PYTHON, parts
from reel_lens.locks import file_lock

UV_SAID = """1798648440.5
Using CPython 3.13.14
Downloading imageio-ffmpeg (64.8MiB)
Downloading av (28.3MiB)
Downloading cpython-3.13.14-linux-x86_64-gnu (download) (33.2MiB)
Downloading small (512.0KiB)
 Downloaded av
 Downloaded small
"""


class Installed(Distribution):
    """An installation of reel-lens-mcp with these files of its .dist-info."""

    def __init__(self, files: dict[str, str] | None = None, needs: tuple[str, ...] = (), version: str = "1.2.3"):
        lines = ["Metadata-Version: 2.1", "Name: reel-lens-mcp", f"Version: {version}", *(f"Requires-Dist: {n}" for n in needs)]
        self.files_ = {"METADATA": "\n".join(lines) + "\n", "INSTALLER": "uv\n", **(files or {})}

    def read_text(self, filename):
        return self.files_.get(filename)

    def locate_file(self, path):
        raise NotImplementedError


@pytest.fixture
def installed(monkeypatch):
    def as_(files=None, needs=(), others=None):
        def version(name):
            if name not in (others or {}):
                raise PackageNotFoundError(name)
            return others[name]

        monkeypatch.setattr(parts, "distribution", lambda name: Installed(files, needs))
        monkeypatch.setattr(parts, "version", version)

    return as_


# --- Are they here? ------------------------------------------------------------------------------


def test_in_a_checkout_and_in_the_extension_they_are_here():
    assert parts.here()


@pytest.mark.parametrize("missing", ["mcp", "packaging"])
def test_without_the_first_of_them_nothing_else_is_asked(monkeypatch, missing):
    monkeypatch.setattr(parts, "find_spec", lambda name: None if name == missing else object())
    monkeypatch.setattr(parts, "distribution", lambda name: pytest.fail("asked"))
    assert not parts.here()


@pytest.mark.parametrize(("others", "here"), [
    ({"mcp": "2.3", "av": "19.1"}, True),
    ({"mcp": "2.3", "av": "20.0rc1"}, True),
    ({"mcp": "2.3", "av": "18.0"}, False),  # after `pip install --upgrade`, which leaves the older parts
    ({"mcp": "2.3"}, False),
])
def test_they_are_here_only_in_versions_reel_lens_works_with(installed, others, here):
    needs = ('mcp>=2.3; extra == "full"', 'av>=19.1; extra == "full"', 'pytest>=8; extra == "dev"', 'old; python_version < "3"')
    installed(needs=needs, others=others)
    assert parts.here() is here


def test_whoever_runs_it_from_the_folder_has_the_parts(monkeypatch):
    def nothing(name):
        raise PackageNotFoundError(name)

    monkeypatch.setattr(parts, "distribution", nothing)
    assert parts.here()
    assert parts.source() is None
    assert parts.pip() is None


# --- What to ask for, and whom -------------------------------------------------------------------


@pytest.mark.parametrize(("origin", "source"), [
    (None, "reel-lens-mcp[full]==1.2.3"),
    ({"url": "file:///a/x.whl", "archive_info": {}}, "reel-lens-mcp[full] @ file:///a/x.whl"),
    ({"url": "file:///a/b", "dir_info": {}}, "reel-lens-mcp[full] @ file:///a/b"),
    ({"url": "file:///a/b", "dir_info": {"editable": True}}, None),
    (
        {"url": "https://github.com/a/b", "vcs_info": {"vcs": "git", "commit_id": "c0ffee", "requested_revision": "main"}},
        "reel-lens-mcp[full] @ git+https://github.com/a/b@c0ffee",
    ),
])
def test_it_asks_for_the_same_reel_lens_from_the_same_place(installed, origin, source):
    installed({"direct_url.json": json.dumps(origin)} if origin else {})
    assert parts.source() == source


def test_the_uv_that_started_it_comes_first(monkeypatch, tmp_path):
    monkeypatch.setattr(parts, "find_program", lambda name: f"/found/{name}")
    given = tmp_path / "uv"
    monkeypatch.setenv("UV", str(given))
    assert parts.uv() == "/found/uv", "it has gone"
    given.write_text("")
    assert parts.uv() == str(given)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("UV", "uv")
    assert parts.uv() == "/found/uv", "nothing from the working folder"


@pytest.mark.parametrize(("installer", "there", "used"), [("pip\n", True, True), ("pip", False, []), ("uv", True, None), ("", True, None)])
def test_pip_is_asked_only_where_it_installed_reel_lens(installed, monkeypatch, installer, there, used):
    installed({"INSTALLER": installer})
    monkeypatch.setattr(parts, "find_spec", lambda name: object() if there else None)
    assert parts.pip() == ([sys.executable, "-P", "-m", "pip"] if used else used)


def test_the_python_of_the_guides_is_the_second_choice(monkeypatch):
    base = getattr(sys, "_base_executable", None) or sys.executable
    monkeypatch.setattr(parts, "PYTHON", "%d.%d" % sys.version_info[:2])
    assert parts._pythons() == [base]
    monkeypatch.setattr(parts, "PYTHON", "3.1")
    assert parts._pythons() == [base, "3.1"]
    assert PYTHON.count(".") == 1


# --- Fetching ------------------------------------------------------------------------------------


@pytest.fixture
def runs(monkeypatch, installed, cache_env):
    """Instead of uv and pip: each command with its exit code, its answer and what it says."""
    installed()
    monkeypatch.setattr(parts, "here", lambda: False)
    monkeypatch.setattr(parts, "_locked", lambda: None)
    monkeypatch.setattr(parts, "pip", lambda: None)
    monkeypatch.setattr(parts, "uv", lambda: "/uv")
    monkeypatch.setattr(parts, "_pythons", lambda: ["/base/python", "3.13"])
    asked, answers = [], []

    def run(command, *, timeout, stdout=None, stderr=None, **options):
        # What is left of the time can be rounded up by a hair where the clock hasn't ticked since, as on Windows.
        assert options["stdin"] == subprocess.DEVNULL and 0 < timeout < parts.MOST_S + 1e-6
        if command == ["/uv", "cache", "dir", "--project", Path(sys.prefix).anchor]:
            return subprocess.CompletedProcess(command, 0, run.cache(options["env"]).encode())
        asked.append(command)
        run.envs.append(options["env"])
        run.limits.append(timeout)
        code, path, said = answers.pop(0)
        if isinstance(code, Exception):
            raise code
        stderr.write(said.encode())
        return subprocess.CompletedProcess(command, code, path.encode())

    monkeypatch.setattr(parts.subprocess, "run", run)
    run.asked, run.answers, run.envs, run.limits = asked, answers, [], []
    run.cache = lambda env: "/uv's cache\n"
    return run


def fetched(capfd) -> dict[str, str]:
    parts.load()
    return json.loads(capfd.readouterr().out)


def test_uv_says_which_python_has_them(runs, capfd):
    runs.answers[:] = [(0, sys.executable, "Installed 56 packages\n")]
    assert fetched(capfd) == {"python": sys.executable}
    assert runs.asked == [
        ["/uv", "tool", "run", "--python=/base/python", "--from", "reel-lens-mcp[full]==1.2.3", "python", "-I", "-X", "utf8", "-c",
         "import sys; print(end=sys.executable)"]
    ]
    assert parts.said().split("\n")[1:] == ["Installed 56 packages", ""]


@pytest.mark.parametrize("path", ["", "python", "/not/there"])
def test_a_python_that_is_none_counts_as_a_failure(runs, capfd, path):
    runs.answers[:] = [(0, path, "odd\n"), *[(1, "", "no\n")] * 3]
    assert fetched(capfd) == {"why": "odd"}


def test_a_python_of_the_working_folder_is_not_taken(runs, capfd, monkeypatch, tmp_path):
    (tmp_path / "python").write_text("")
    monkeypatch.chdir(tmp_path)
    runs.answers[:] = [(0, "python", "odd\n"), *[(1, "", "no\n")] * 3]
    assert fetched(capfd) == {"why": "odd"}


@pytest.mark.parametrize(("said", "then"), [("error: dns", "--offline"), ("No solution found when resolving", "--refresh")])
def test_the_second_way_fits_the_failure_and_the_first_failure_is_told(runs, capfd, said, then):
    runs.answers[:] = [(1, "", f"{said}\n"), (1, "", "b\n"), (1, "", "c\n"), (1, "", "d\n")]
    assert fetched(capfd) == {"why": said}
    assert [command[3:5] for command in runs.asked] == [
        ["--python=/base/python", "--from"], [then, "--python=/base/python"], ["--python=3.13", "--from"], ["--offline", "--python=3.13"],
    ]
    assert parts.said().split("\n")[1:] == [said, "b", "c", "d", ""], "the log has them all"


def test_no_part_of_an_address_that_could_hold_a_password_is_told(runs, capfd):
    runs.answers[:] = [(1, "", "failed: https://me:secret@index.example/token/simple/?key=1\n"), *[(1, "", "")] * 3]
    why = fetched(capfd)["why"]
    assert "index.example" in why and not any(word in why for word in ("me", "secret", "token", "key"))


def test_pip_installs_into_this_environment(runs, capfd, monkeypatch):
    monkeypatch.setattr(parts, "pip", lambda: ["/python", "-m", "pip"])
    runs.answers[:] = [(0, "", "")]
    assert fetched(capfd) == {"python": sys.executable}
    assert runs.asked == [["/python", "-m", "pip", "install", "--no-input", "--disable-pip-version-check", "reel-lens-mcp[full]==1.2.3"]]


@pytest.mark.parametrize("said", [
    "ERROR: In --require-hashes mode, all requirements must have their versions pinned with ==. These do not:",
    "ERROR: HTTP error 403 while getting https://index.example/av.whl",
    "error: externally-managed-environment",
])
def test_where_pip_may_not_uv_is_not_asked(runs, capfd, monkeypatch, said):
    """uv knows nothing of pip's settings: it would fetch what the user has forbidden pip."""
    monkeypatch.setattr(parts, "pip", lambda: ["/python", "-m", "pip"])
    runs.answers[:] = [(1, "", f"Collecting av\n{said}\n"), (0, sys.executable, "")]
    why = fetched(capfd)["why"]
    assert why.startswith(said.split("/av")[0])
    system = "--break-system-packages " if "externally" in said else ""  # without it, this way would fail as well
    assert "with the same options" in why and why.endswith(f'pip install {system}"reel-lens-mcp[full]"')
    assert len(runs.asked) == 1


def test_where_pip_is_not_in_the_environment_uv_is_not_asked_either(runs, capfd, monkeypatch):
    """`pip --python <environment> install`, or a Docker image that throws pip away at the end."""
    monkeypatch.setattr(parts, "pip", lambda: [])
    why = fetched(capfd)["why"]
    assert why.endswith('pip install "reel-lens-mcp[full]"') and not runs.asked


def cache(off, heeded):
    """uv's answer to `uv cache dir`: with its cache switched `off`, a new temporary folder each time, unless it takes
    the exception reel-lens asks for as `heeded`."""
    count = iter(range(9))

    def answer(env):
        if heeded and env:
            assert env["UV_NO_CACHE"] == "false"
            return env["UV_CACHE_DIR"]
        return f"/tmp/.tmp{next(count)}" if off else "/uv's cache"

    return answer


@pytest.mark.parametrize("off", [True, False])
def test_uv_keeps_the_parts_where_it_is_told_to_keep_nothing(runs, capfd, off):
    """UV_NO_CACHE is common in Docker. uv then deletes the environment it has just made, and the next attempt
    downloaded all of it again, without end."""
    runs.cache = cache(off, True)
    runs.answers[:] = [(1, "", "error: x"), (0, sys.executable, "")]
    assert fetched(capfd) == {"python": sys.executable}
    own = str(parts._folder() / "uv")
    assert [env and env["UV_CACHE_DIR"] for env in runs.envs] == ([own] * 2 if off else [None] * 2)


def test_where_uv_makes_no_exception_nothing_is_downloaded_in_vain(runs, capfd):
    runs.cache = cache(True, False)
    why = fetched(capfd)["why"]
    assert 'uvx --python=3.13 --from "reel-lens-mcp[full]" reel-lens-mcp' in why and not runs.asked


def test_a_uv_that_cannot_say_where_its_cache_is_gets_its_chance(runs, capfd):
    def broken(env):
        raise OSError

    runs.cache = broken
    runs.answers[:] = [(0, sys.executable, "")]
    assert fetched(capfd) == {"python": sys.executable}


@pytest.mark.parametrize(("said", "why"), [
    ("Resolved\nerror: Failed to download `av`\n  cause: Hash mismatch for `av`\n   Expected:\n     1\n   Computed:\n     2\nhint: x\n",
     "error: Failed to download `av` | cause: Hash mismatch for `av` | Expected: | 1 | Computed: | 2"),
    ("WARNING: Retrying: connection refused\nERROR: No matching distribution found for av\n",
     "WARNING: Retrying: connection refused | ERROR: No matching distribution found for av"),
    ("a\nb\n\nc\nd\n", "b | c | d"),
])
def test_the_reason_begins_with_the_error(runs, capfd, said, why):
    runs.answers[:] = [(1, "", said), *[(1, "", "")] * 3]
    assert fetched(capfd) == {"why": why}


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such rights")
def test_nobody_else_reads_what_uv_said(runs, capfd):
    runs.answers[:] = [(0, sys.executable, "")]
    fetched(capfd)
    assert (parts._folder() / parts.SAID).stat().st_mode & 0o077 == 0


@pytest.mark.parametrize(("said", "left"), [
    ("WARNING: Retrying (Retry(total=4)) after connection broken by 'NewConnectionError(\"x: /y\")': /KEY/simple/av/",
     "WARNING: Retrying (Retry(total=4)) after connection broken by 'NewConnectionError(\"x: /y\")': /..."),
    ("HTTPSConnectionPool(host='h', port=443): Max retries exceeded with url: /KEY/simple/av/ (Caused by SSLError())",
     "HTTPSConnectionPool(host='h', port=443): Max retries exceeded with url: /... (Caused by SSLError())"),
    ("Looking in indexes: https://h/KEY/simple", "Looking in indexes: https://h"),
    ("Downloading av (36.1MiB)", "Downloading av (36.1MiB)"),
])
def test_a_key_in_the_address_of_an_index_gets_neither_to_the_app_nor_to_the_ai(runs, capfd, monkeypatch, said, left):
    """pip names the path of an address without its host."""
    runs.answers[:] = [(1, "", f"{said}\nERROR: none found\n"), *[(1, "", "")] * 3]
    assert "KEY" not in fetched(capfd)["why"]
    log = parts._folder() / parts.SAID
    loader(monkeypatch, f"open({str(log)!r}, 'w').write('2\\n' + {said!r} + '\\n'); sys.stdout.write('{{}}')")
    told = []
    parts.fetch(told.append)
    assert told == [left]


def test_a_checkout_without_its_parts_is_not_replaced_by_a_release(runs, capfd, installed):
    installed({"direct_url.json": json.dumps({"url": "file:///a/b", "dir_info": {"editable": True}})})
    assert fetched(capfd)["why"].endswith('pip install -e ".[full]"') and not runs.asked


def test_without_uv_and_pip_it_says_what_to_do(runs, capfd, monkeypatch):
    monkeypatch.setattr(parts, "uv", lambda: None)
    assert 'pip install "reel-lens-mcp[full]"' in fetched(capfd)["why"]


@pytest.mark.parametrize("problem", [OSError("gone"), subprocess.TimeoutExpired("uv", 1)])
def test_a_program_that_does_not_end_or_start_is_told(runs, capfd, problem):
    runs.answers[:] = [(problem, "", "")] * 4
    assert fetched(capfd) == {"why": f"uv did not finish: {type(problem).__name__}"}


def test_all_attempts_together_have_one_limit(runs, capfd, monkeypatch):
    """An hour for each of them would be four hours in which no other server can begin."""
    clock = [0.0]
    monkeypatch.setattr(parts, "time", SimpleNamespace(time=time.time, monotonic=lambda: clock[0]))

    class Slow(str):
        def encode(self):
            clock[0] += 1500
            return b"error: slow"

    runs.answers[:] = [(1, "", Slow())] * 4
    assert fetched(capfd) == {"why": "error: slow"}
    assert runs.limits == [3600, 2100, 600, 1]


@pytest.mark.parametrize("own", [None, [], ["/python", "-m", "pip"]])
@pytest.mark.parametrize("made_of", ["a release", "its source"])
def test_what_somebody_has_installed_by_hand_meanwhile_is_taken(runs, capfd, monkeypatch, own, made_of):
    """The answer before asked for it. pip would refuse again where it did before, although there is nothing left to do."""
    monkeypatch.setattr(parts, "pip", lambda: own)
    monkeypatch.setattr(parts, "here", lambda: True)
    if made_of == "its source":
        monkeypatch.setattr(parts, "source", lambda: None)
    assert fetched(capfd) == {"python": sys.executable} and not runs.asked


def test_what_pip_may_not_install_it_does_not_download(runs, capfd, monkeypatch):
    """In Docker the app often runs as another user than the one who installed. pip found out after 209 MB, each time."""
    monkeypatch.setattr(parts, "pip", lambda: ["/python", "-m", "pip"])
    monkeypatch.setattr(parts, "_locked", lambda: "/usr/lib/python3/site-packages")
    why = fetched(capfd)["why"]
    assert "may not write to /usr/lib/python3/site-packages" in why and why.endswith('pip install "reel-lens-mcp[full]"')
    assert not runs.asked


@pytest.mark.parametrize(("may", "user", "locked"), [
    ({"/pure", "/plat"}, True, None),
    ({"/pure", "/plat"}, False, None),
    ({"/pure"}, False, "/plat"),
    ({"/plat"}, False, "/pure"),
    ({"/mine"}, True, None),  # a Python for everybody: pip then takes the user's own folder
    ({"/mine"}, False, "/plat"),  # a virtual environment: Python doesn't look there
    ({"/mine"}, None, "/plat"),
    (set(), True, "/plat"),
])
def test_where_pip_would_put_them(monkeypatch, may, user, locked):
    monkeypatch.setattr(parts, "_writable", lambda folder: folder in may)
    monkeypatch.setattr(sysconfig, "get_path", lambda name: {"purelib": "/pure", "platlib": "/plat"}[name])
    monkeypatch.setattr(site, "ENABLE_USER_SITE", user)
    monkeypatch.setattr(site, "getusersitepackages", lambda: "/mine")
    assert parts._locked() == locked


def test_a_folder_is_writable_if_a_file_can_be_made_there(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "file").write_text("")
    assert parts._writable(str(tmp_path)) and parts._writable(str(tmp_path / "not" / "there yet"))
    assert not parts._writable(str(tmp_path / "file" / "x"))
    assert not parts._writable(os.path.join("~", "lib")), "the working folder is nobody's home"
    assert os.listdir(tmp_path) == ["file"], "nothing is left there"
    if os.name == "nt":
        drive = next(f"{letter}:\\" for letter in "ZYXWVUTSRQ" if not os.path.exists(f"{letter}:\\"))
        assert not parts._writable(drive + "lib")


def test_only_one_fetches_at_a_time(runs, capfd, monkeypatch):
    monkeypatch.setattr(parts, "MOST_S", 0.3)
    with file_lock(parts._folder() / parts.BUSY, 1, "test"):
        assert "why" in fetched(capfd)
    assert not runs.asked


def test_a_full_disk_is_told(runs, capfd, monkeypatch):
    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(parts.Path, "write_text", full)
    assert "No space left on device" in fetched(capfd)["why"]


def test_without_a_home_folder_it_still_fetches(runs, capfd, monkeypatch):
    monkeypatch.setattr(parts, "_folder", lambda: None)
    runs.answers[:] = [(0, sys.executable, "")]
    assert fetched(capfd) == {"python": sys.executable}
    assert parts.said() == ""


def test_a_wrong_setting_does_not_keep_the_parts_away(cache_env, monkeypatch):
    monkeypatch.setenv("REEL_LENS_KEEP_HOURS", "many")
    assert parts._folder() == cache_env / parts.FOLDER, "the server says what is wrong with it"


# --- The process that fetches, and what is known of it meanwhile ---------------------------------


def loader(monkeypatch, code: str) -> None:
    monkeypatch.setattr(parts, "LOAD", f"import os, sys, time; from pathlib import Path; F = Path({str(parts._folder() / parts.SAID)!r}); {code}")


def test_what_uv_says_is_told_line_by_line_as_it_comes(cache_env, monkeypatch):
    (parts._folder() / parts.SAID).write_text("1.0\nof the last time\n")
    loader(monkeypatch, (
        "time.sleep(.3); F.write_text('2.0\\none\\ntw'); time.sleep(.3); F.open('a').write('o\\n'); "
        "sys.stdout.write('{\"python\": \"/x\"}')"
    ))
    told = []
    assert parts.fetch(told.append) == ("/x", "")
    assert told == ["one", "two"]


def test_it_keeps_nothing_open_that_belongs_to_the_app(cache_env, monkeypatch, capfd):
    """An app may wait for the end of the server's messages, and the download goes on after the server."""
    loader(monkeypatch, "sys.stderr.write('mine'); sys.stdout.write('{}')")
    assert parts.fetch(lambda line: None) == (None, "")
    assert capfd.readouterr() == ("", "")


def test_a_loader_that_was_ended_is_a_failure(cache_env, monkeypatch):
    loader(monkeypatch, "os._exit(3)")
    assert parts.fetch(lambda line: None) == (None, "the download ended with code 3")


def test_how_far_uv_is():
    now = parts.progress(UV_SAID)
    assert round(now.all_mb) == 133 and round(now.here_mb) == 30
    assert now.seconds == max(0.0, now.seconds)
    assert abs(parts.progress(f"{time.time() - 42}\n").seconds - 42) < 5
    assert parts.progress("").sizes == {} and parts.progress("Downloading").seconds < 5


def test_no_window_opens_for_a_server_an_app_started(monkeypatch):
    class Terminal:
        def isatty(self):
            return True

    monkeypatch.setattr(parts, "NO_WINDOW", 8)
    monkeypatch.setattr(sys, "stderr", None)
    assert parts.flags() == 8
    monkeypatch.setattr(sys, "stderr", Terminal())
    assert parts.flags() == 0
