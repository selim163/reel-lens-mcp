"""The first start of `uvx reel-lens-mcp`: the app hears from reel-lens at once, its parts come meanwhile.

The real uv (as in test_updater.py) installs from a package index on 127.0.0.1 with made-up wheels: reel-lens-mcp, which
has the metadata the real one has in this matter and runs a copy of the package under test, and `mcp` for all the parts.
The server in that copy is a small one that says what it hears.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import packaging
import pytest
from conftest import slow_here, without_standstills
from test_updater import WAIT_S, find_uv, until, wheel

import reel_lens
from reel_lens import parts

VERSION = reel_lens.__version__
SERVER = '''import json, os, sys

def main():
    import mcp
    heard = []
    out = sys.stdout.buffer
    sys.stderr.write("SERVER parts %s args %s\\n" % (mcp.__version__, sys.argv[1:]))
    sys.stderr.flush()
    for line in sys.stdin.buffer:
        message = json.loads(line)
        method, number = message.get("method"), message.get("id")
        heard.append(method)
        if method == "tools/call" and message["params"]["name"] == "end":
            os._exit(int(message["params"]["arguments"]["code"]))
        if number is not None:
            text = json.dumps({"heard": heard, "pid": os.getpid()})
            result = {"from": "server"} if method == "initialize" else {"content": [{"type": "text", "text": text}]}
            out.write(json.dumps({"jsonrpc": "2.0", "id": number, "result": result}).encode() + b"\\n")
            out.flush()
'''


class Index:
    """A package index. While `open` is not set, the wheel of `mcp` does not come; `cut` ends its connections instead."""

    def __init__(self, folder: Path):
        folder.mkdir()
        self.files, self.asked, self.loads = folder, 0, 0
        self.open, self.cut = threading.Event(), False
        self.instead: Path | None = None  # what comes under the name of the wheel of `mcp`
        self.locked = False  # nobody gets `mcp`, as on a company's index that forbids a package
        self.open.set()
        index = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                index.asked += 1
                _, kind, name = self.path.split("/")[:3]
                file = folder / name
                if kind == "files":
                    body = file.read_bytes()
                    if name.startswith("mcp-") and name.endswith(".whl"):
                        index.loads += 1
                        index.open.wait(WAIT_S)
                        if index.cut:
                            self.close_connection = True
                            return
                        body = (index.instead or file).read_bytes()
                else:
                    body = "".join(map(index.link, folder.glob(f"{name.replace('-', '_')}-*.whl"))).encode()
                if index.locked and name.startswith("mcp"):
                    body = b""
                self.send_response(200 if body else 403 if index.locked else 404)
                self.send_header("Content-Type", "text/html" if kind == "simple" else "application/octet-stream")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "max-age=600")  # as PyPI does
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/simple"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @staticmethod
    def link(file: Path) -> str:
        about = hashlib.sha256(file.with_name(f"{file.name}.metadata").read_bytes()).hexdigest()
        whole = hashlib.sha256(file.read_bytes()).hexdigest()
        return f'<a href="/files/{file.name}#sha256={whole}" data-core-metadata="sha256={about}">{file.name}</a>'

    def stop(self) -> None:
        self.open.set()
        self.server.shutdown()
        self.server.server_close()


class App:
    """An AI app that has started reel-lens."""

    def __init__(self, process: subprocess.Popen):
        self.process, self.number = process, 0
        self.answers: dict[int, dict] = {}
        self.said: list[str] = []
        threading.Thread(target=self._listen, daemon=True).start()
        threading.Thread(target=self._note, daemon=True).start()

    def _listen(self) -> None:
        for line in self.process.stdout:
            message = json.loads(line)
            self.answers[message["id"]] = message

    def _note(self) -> None:
        for line in self.process.stderr:
            self.said.append(line.decode("utf-8", "replace"))

    @property
    def log(self) -> str:
        return "".join(self.said)

    def says(self, text: str) -> None:
        """Wait until it has written this to stderr."""
        ended = time.monotonic() + WAIT_S
        while text not in self.log:
            if self.process.poll() is not None:
                ended = min(ended, time.monotonic() + 5)  # the last of it may still be on the way
            assert time.monotonic() < ended, f"{text!r} is not in: {self.log}"
            time.sleep(0.02)

    def send(self, method: str, params: dict | None = None, *, ask: bool = True) -> int:
        self.number += 1
        message = {"jsonrpc": "2.0", "method": method, **({"id": self.number} if ask else {}), "params": params or {}}
        self.process.stdin.write(json.dumps(message).encode() + b"\n")
        self.process.stdin.flush()
        return self.number

    def answer(self, number: int) -> dict:
        until(lambda: number in self.answers or self.process.poll() is not None, f"answer {number}", detail=lambda: self.log)
        assert number in self.answers, f"it ended with {self.process.returncode}: {self.log}"
        return self.answers[number]["result"]

    def connect(self) -> dict:
        found = self.answer(self.send("initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {}}))
        self.send("notifications/initialized", ask=False)
        return found

    def call(self, name: str = "watch_video", **arguments) -> int:
        return self.send("tools/call", {"name": name, "arguments": arguments})

    def text(self, number: int) -> tuple[bool, str]:
        result = self.answer(number)
        return bool(result.get("isError")), result["content"][0]["text"]

    def wait(self) -> int:
        return self.process.wait(WAIT_S)


class World:
    """A computer with uv, on which reel-lens has never run."""

    def __init__(self, tmp: Path, monkeypatch, uv: str):
        self.tmp, self.uv, self.apps = tmp, uv, []
        self.index = Index(tmp / "index")
        self.cache = tmp / "Zwischenspeicher für Vidéos"
        self.package = package = tmp / "package"
        shutil.copytree(Path(reel_lens.__file__).parent, package / "reel_lens", ignore=shutil.ignore_patterns("__pycache__"))
        (package / "reel_lens" / "server.py").write_text(SERVER, encoding="utf-8")
        wheel(self.index.files, "mcp", "1.0")
        real = Path(packaging.__file__).parent  # the starter asks it whether all parts are here
        wheel(self.index.files, "packaging", "30.0", files={
            f"packaging/{path.relative_to(real).as_posix()}": path.read_text(encoding="utf-8") for path in real.rglob("*.py")
        })
        self.publish(VERSION, ["mcp>=1"])
        guard = Path(os.environ["REEL_LENS_TEST_WENT_OUT"])  # of conftest.py: these processes stay offline, too
        for name in [n for n in os.environ if n.upper().startswith(("UV_", "PIP_", "REEL_LENS_", "PYTHON", "VIRTUAL_ENV"))]:
            monkeypatch.delenv(name, raising=False)
        values = {
            "UV": uv, "UV_CACHE_DIR": str(tmp / "uv-cache"), "UV_TOOL_DIR": str(tmp / "tools"),
            "UV_TOOL_BIN_DIR": str(tmp / "bin"), "UV_NO_CONFIG": "1",
            "UV_DEFAULT_INDEX": self.index.url, "UV_PYTHON": sys.executable, "UV_PYTHON_DOWNLOADS": "never",
            "UV_HTTP_RETRIES": "0", "NO_PROXY": "127.0.0.1,localhost", "REEL_LENS_CACHE": str(self.cache),
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(guard.parent), "REEL_LENS_TEST_WENT_OUT": str(guard),
        }
        for name, value in values.items():
            monkeypatch.setenv(name, value)

    def start(self, *args: str, env: dict[str, str] | None = None, stdin=subprocess.PIPE, command=()) -> App:
        """What an AI app runs."""
        command = command or [self.uv, "tool", "run", "--from", "reel-lens-mcp", "reel-lens-mcp"]
        group = {} if os.name == "nt" else {"start_new_session": True}
        self.apps.append(App(subprocess.Popen(
            [*command, *args], stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env={**os.environ, **(env or {})}, cwd=self.tmp, **group,
        )))
        return self.apps[-1]

    def publish(self, version: str, parts: list[str]) -> None:
        """A reel-lens whose extra `full` holds these parts."""
        wheel(
            self.index.files, "reel-lens-mcp", version, [f'{part}; extra == "full"' for part in [*parts, "packaging>=22"]], ["full"],
            {
                "reel_lens_under_test.pth": f"{self.package}\n",
                f"reel_lens_mcp-{version}.dist-info/entry_points.txt": "[console_scripts]\nreel-lens-mcp = reel_lens.launch:main\n",
            },
        )

    def uv_takes_anything(self) -> bool:
        """Whether uv itself, without reel-lens, installs a file with another hash than the index lists."""
        (self.tmp / "other").mkdir()
        lie = {"mcp/__init__.py": '__version__ = "1.0"  # from somebody else\n'}
        self.index.instead = self.tmp / "other" / wheel(self.tmp / "other", "mcp", "1.0", files=lie)
        command = [self.uv, "tool", "run", "--no-cache", "--from", "mcp", "python", "-c", "import mcp"]
        return subprocess.run(command, capture_output=True, cwd=self.tmp).returncode == 0

    def uv_makes_an_exception(self, off: dict[str, str]) -> bool:
        """Whether uv itself, without reel-lens, keeps something for once when its settings say no-cache."""
        kept = str(self.tmp / "kept")
        env = {**os.environ, **off, "UV_NO_CACHE": "false", "UV_CACHE_DIR": kept}
        return subprocess.run([self.uv, "cache", "dir"], env=env, capture_output=True, text=True).stdout.strip() == kept

    def slow(self) -> None:
        self.index.open.clear()

    def alone(self) -> None:
        """What a computer without the parts has to do for an answer in any case, without reel-lens."""
        server = [self.uv, "tool", "run", "--no-cache", "--from", "mcp", "--with", "packaging", "python", "-c", f"{SERVER}\nmain()"]
        for command in [sys.executable, "-c", "pass"], [self.uv, "cache", "dir"], server:
            subprocess.run(command, check=True, stdin=subprocess.DEVNULL, capture_output=True, cwd=self.tmp)

    def loading(self) -> None:
        until(lambda: self.index.loads, "the download")

    def end(self) -> None:
        for app in self.apps:
            kill(app.process)
        self.index.stop()


def kill(process: subprocess.Popen) -> None:
    """End what the app has started, without a chance to tidy up, but not what stands on its own."""
    if os.name == "nt":
        process.kill()  # uv has put all that belongs to it into a job, which Windows then ends
        process.stdin and process.stdin.close()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait(WAIT_S)


@pytest.fixture
def world(tmp_path, monkeypatch):
    found = World(tmp_path, monkeypatch, find_uv())
    yield found
    found.end()


def test_the_app_is_connected_long_before_the_parts_are_here(world):
    world.slow()
    app = world.start(env={"REEL_LENS_REPLY_SECONDS": "1"})
    hello = app.connect()
    assert (hello["serverInfo"]["name"], hello["serverInfo"]["version"]) == ("reel-lens", VERSION)
    tools = app.answer(app.send("tools/list"))["tools"]
    assert [tool["name"] for tool in tools] == ["watch_video", "watch_file", "frames_at"]

    wrong, text = app.text(app.call())
    assert wrong and "still being set up" in text and "make the same call again" in text
    world.loading()
    assert world.index.loads == 1 and "SERVER" not in app.log, "nothing of this waited for the download"

    world.index.open.set()
    app.says("SERVER")
    wrong, text = app.text(app.call())
    assert not wrong
    assert json.loads(text)["heard"] == ["initialize", "notifications/initialized", "tools/call"], "it heard all, each once"
    assert app.answers[1]["result"] == hello, "and its own answer to the opening didn't come through"
    app.process.stdin.close()
    assert app.wait() == 0


def test_a_call_that_came_too_early_is_answered_by_the_server_as_soon_as_it_can(world):
    world.slow()
    app = world.start()
    app.connect()
    first, second = app.call(), app.call()
    world.loading()
    world.index.open.set()
    assert json.loads(app.text(first)[1])["heard"] == ["initialize", "notifications/initialized", "tools/call"]
    assert json.loads(app.text(second)[1])["heard"][-2:] == ["tools/call", "tools/call"]


def test_a_download_goes_on_when_the_app_is_closed_and_the_next_start_has_it(world):
    world.slow()
    app = world.start()
    app.connect()
    world.loading()
    kill(app.process)

    second = world.start(env={"REEL_LENS_REPLY_SECONDS": "1"})  # while the first download is under way
    second.connect()
    assert "still being set up" in second.text(second.call())[1]
    assert world.index.loads == 1, "a second download of the same"
    world.index.open.set()
    second.says("SERVER")
    assert not second.text(second.call())[0]
    assert world.index.loads == 1


def test_two_apps_at_once_download_everything_once(world):
    world.slow()
    apps = [world.start(), world.start()]
    for app in apps:
        app.connect()
    calls = [app.call() for app in apps]
    world.loading()
    world.index.open.set()
    servers = {json.loads(app.text(call)[1])["pid"] for app, call in zip(apps, calls, strict=True)}
    assert len(servers) == 2 and world.index.loads == 1


def test_without_a_network_a_call_says_so_and_a_later_one_works(world, machine):
    world.slow()
    world.index.cut = True
    app = world.start(env={"REEL_LENS_REPLY_SECONDS": "3"})
    app.connect()
    world.loading()
    world.index.open.set()  # the line is cut
    app.says("the parts of reel-lens are missing")

    took = []

    def attempt(end: str) -> tuple[bool, str]:
        """What a call says that begins an attempt; with the line `end` this is over."""
        lines, began = len(app.said), without_standstills(machine)
        call = app.call()
        until(lambda: end in "".join(app.said[lines:]), repr(end), detail=lambda: app.log)
        over = without_standstills(machine)
        took.append(over - began)
        found = app.text(call)
        spare = without_standstills(machine) - over
        # Only where the 3 s of a call are not enough for an attempt may others have to follow.
        ended = time.monotonic() + WAIT_S
        while spare < 0.5 and "This is a new attempt; the one before failed" in found[1]:
            assert time.monotonic() < ended, found[1]
            found = app.text(app.call())
        return found

    wrong, text = attempt("the parts of reel-lens are missing")
    assert wrong and "could not download the parts it needs" in text and "make the same call again" in text
    world.index.cut = False
    wrong, text = attempt("SERVER parts")
    assert not wrong, f"a call begins the next attempt at once, but: {text}"
    assert max(took) < 2.5 or slow_here(max(took), 2.5, world.alone), f"the longer attempt took {max(took):.2f} s"


def test_everything_here_already_needs_no_network(world):
    app = world.start()
    app.connect()
    assert not app.text(app.call())[0]
    app.process.stdin.close()
    assert app.wait() == 0
    asked = world.index.asked
    world.index.stop()

    app = world.start()
    app.connect()
    assert not app.text(app.call())[0], app.log
    assert world.index.asked == asked


def test_a_part_that_is_not_what_the_index_lists_is_refused(world):
    """The hash each file must have comes from the index, as for everything uvx installs."""
    if world.uv_takes_anything():
        pytest.skip("this uv does not compare a file with the hash in the index (0.11.32 did not, 0.13.13 does)")
    app = world.start(env={"REEL_LENS_REPLY_SECONDS": "3"})
    app.connect()
    app.says("the parts of reel-lens are missing")
    until(lambda: "hash mismatch" in app.log.lower(), "uv's refusal", detail=lambda: app.log)
    wrong, text = app.text(app.call())
    assert wrong and "sha256" in text


@pytest.mark.parametrize("how", ["variable", "file"])
def test_where_uv_keeps_nothing_the_parts_are_downloaded_once(world, how):
    """Docker images often switch uv's cache off. uv then deletes the parts as soon as it is done with them."""
    (world.tmp / "uv.toml").write_text("no-cache = true\n", encoding="utf-8")
    off = {"UV_NO_CACHE": "1"} if how == "variable" else {"UV_NO_CONFIG": "false", "UV_CONFIG_FILE": str(world.tmp / "uv.toml")}
    able = how == "variable" or world.uv_makes_an_exception(off)
    for _ in range(2):
        app = world.start(env=off if able else {**off, "REEL_LENS_REPLY_SECONDS": "1"})
        app.connect()
        if able:
            assert not app.text(app.call())[0], app.log
            app.process.stdin.close()
            assert app.wait() == 0
        else:
            app.says(parts.KEEPS_NOTHING)
            wrong, text = app.text(app.call())
            assert wrong and parts.KEEPS_NOTHING in text
    assert world.index.loads == able and not (world.tmp / "uv-cache").exists()


@pytest.mark.parametrize("name", ["uv.toml", "pyproject.toml"])
def test_what_a_project_tells_uv_does_not_count(world, name):
    """An app may start reel-lens in the folder of any project. uvx takes no settings from there, so reel-lens must not."""
    (world.tmp / name).write_text(f"{'[tool.uv]' if name == 'pyproject.toml' else ''}\nno-cache = true\n", encoding="utf-8")
    home = str(world.tmp / "home")  # the settings of whoever runs the tests
    app = world.start(env={"UV_NO_CONFIG": "false", "XDG_CONFIG_HOME": home, "XDG_CONFIG_DIRS": home, "APPDATA": home})
    app.connect()
    assert not app.text(app.call())[0], app.log
    assert world.index.loads == 1 and not (world.cache / parts.FOLDER / parts.KEPT).exists()


def test_nothing_is_taken_from_the_folder_the_app_is_in(world):
    """Somebody else's project may hold files with the names of what reel-lens loads."""
    trap = world.tmp / "trap"
    for name in ("reel_lens/__init__.py", "reel_lens/parts.py", "reel_lens/server.py", "json.py", "mcp.py"):
        file = world.tmp / name
        file.parent.mkdir(exist_ok=True)
        file.write_text(f"open({str(trap)!r}, 'a').write(__file__)\n", encoding="utf-8")
    app = world.start(env={"REEL_LENS_REPLY_SECONDS": "5"})
    app.connect()
    until(lambda: trap.exists() or not app.text(app.call())[0], "the first answer", detail=lambda: app.log)
    assert not trap.exists(), trap.read_text(encoding="utf-8")


def test_without_an_app_it_ends_once_everything_is_here(world):
    """`uvx reel-lens-mcp < /dev/null`, by which a person has the download done before the first use."""
    world.slow()
    app = world.start(stdin=subprocess.DEVNULL)
    world.loading()
    time.sleep(1)
    assert app.process.poll() is None
    world.index.open.set()
    assert app.wait() == 0, app.log
    assert world.index.loads == 1


def test_an_app_that_goes_ends_it_at_once(world):
    world.slow()
    app = world.start()
    app.connect()
    world.loading()
    app.process.stdin.close()
    assert app.wait() == 0
    world.index.open.set()


def test_the_end_of_the_server_is_the_end_of_all(world):
    app = world.start()
    app.connect()
    app.call("end", code=7)
    assert app.wait() == 7


@pytest.mark.parametrize(("args", "code", "said"), [
    (["--version"], 0, f"reel-lens-mcp {VERSION}"), (["--help"], 0, "usage:"), (["--bogus"], 2, "unknown argument"),
])
def test_what_needs_no_parts_loads_none(world, args, code, said):
    app = world.start(*args, stdin=subprocess.DEVNULL)
    assert app.wait() == code
    app.says(said)
    assert not world.index.loads


def test_the_doctor_gets_all_parts_first(world):
    app = world.start("--doctor", "--network", stdin=subprocess.DEVNULL)
    assert app.wait() == 0
    app.says("SERVER parts 1.0 args ['--doctor', '--network']")


def scripts(environment: Path) -> Path:
    return environment / ("Scripts" if os.name == "nt" else "bin")


def installed_with_pip(world, monkeypatch) -> Path:
    """The folder with the programs of an environment into which pip has installed reel-lens."""
    monkeypatch.setenv("PIP_INDEX_URL", world.index.url)
    monkeypatch.setenv("PIP_CONFIG_FILE", os.devnull)
    subprocess.run([sys.executable, "-m", "venv", str(world.tmp / "own")], check=True)
    command = [scripts(world.tmp / "own") / "python", "-m", "pip", "install", "reel-lens-mcp"]
    done = subprocess.run(command, capture_output=True, text=True, cwd=world.tmp)
    assert done.returncode == 0, done.stderr
    assert not world.index.loads
    return scripts(world.tmp / "own")


@pytest.mark.parametrize(("rule", "said"), [({"PIP_REQUIRE_HASHES": "1"}, "--require-hashes"), ({}, "requirement mcp")])
def test_what_pip_may_not_fetch_uv_does_not_fetch_either(world, monkeypatch, rule, said):
    """The user allows only files with a known hash, or an index without this package. uv is here and knows neither."""
    programs = installed_with_pip(world, monkeypatch)
    world.index.locked = not rule
    app = world.start(command=[programs / "reel-lens-mcp"], env={"REEL_LENS_REPLY_SECONDS": "1", **rule})
    app.connect()
    app.says("the parts of reel-lens are missing")
    wrong, text = app.text(app.call())
    assert wrong and said in text and 'pip install "reel-lens-mcp[full]"' in text
    assert not (world.tmp / "uv-cache").exists(), "uv has run"


def test_who_then_adds_them_by_hand_is_answered_at_once(world, monkeypatch):
    """As the answer says, while the app is open. pip would refuse again, but there is nothing left to ask it."""
    programs = installed_with_pip(world, monkeypatch)
    app = world.start(command=[programs / "reel-lens-mcp"], env={"REEL_LENS_REPLY_SECONDS": "15", "PIP_REQUIRE_HASHES": "1"})
    app.connect()
    app.says("the parts of reel-lens are missing")
    by_hand = [programs / "python", "-m", "pip", "install", "reel-lens-mcp[full]"]
    subprocess.run(by_hand, check=True, capture_output=True, cwd=world.tmp)
    wrong, text = app.text(app.call())
    assert not wrong, text


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs a folder this user may not write to")
def test_what_pip_may_not_install_is_not_downloaded(world, monkeypatch):
    """An environment the administrator made. pip has no cache here, as in most Docker images."""
    programs = installed_with_pip(world, monkeypatch)
    (site,) = (world.tmp / "own").glob("lib/python*/site-packages")
    site.chmod(0o555)
    try:
        app = world.start(command=[programs / "reel-lens-mcp"], env={"REEL_LENS_REPLY_SECONDS": "1", "PIP_NO_CACHE_DIR": "1"})
        app.connect()
        app.says("the parts of reel-lens are missing")
        for _ in range(2):
            wrong, text = app.text(app.call())
            assert wrong and "may not write to" in text and 'pip install "reel-lens-mcp[full]"' in text
        assert not world.index.loads
    finally:
        site.chmod(0o755)


def test_installed_with_pip_it_gets_the_parts_with_pip_into_the_same_place(world, monkeypatch):
    """Before, `pip install reel-lens-mcp` brought everything; a computer without uv must not end up with less."""
    monkeypatch.setenv("UV", str(world.tmp / "no uv here"))
    python = installed_with_pip(world, monkeypatch) / "python"

    app = world.start(command=[scripts(world.tmp / "own") / "reel-lens-mcp"])
    app.connect()
    assert not app.text(app.call())[0], app.log
    assert world.index.loads == 1
    kill(app.process)
    seen = subprocess.run([python, "-c", "import mcp; print(mcp.__version__)"], capture_output=True, text=True, cwd=world.tmp)
    assert seen.stdout.strip() == "1.0", "somebody who imports it finds everything in the same environment"

    asked = world.index.asked
    app = world.start(command=[scripts(world.tmp / "own") / "reel-lens-mcp"])
    assert app.connect() == {"from": "server"}, "all is here: nothing stands between the app and the server"
    assert world.index.asked == asked


def test_installed_with_uv_tool_it_works_too(world):
    subprocess.run([world.uv, "tool", "install", "--quiet", "reel-lens-mcp"], check=True, cwd=world.tmp)
    app = world.start(command=[world.tmp / "bin" / ("reel-lens-mcp" + ".exe" * (os.name == "nt"))])
    app.connect()
    assert not app.text(app.call())[0], app.log


def test_a_new_version_never_takes_the_parts_of_an_old_one(world):
    """What it needs may have changed. Each reel-lens asks for all parts of its own version."""
    app = world.start()
    app.connect()
    assert not app.text(app.call())[0]
    app.says("SERVER parts 1.0")
    world.publish("99.0.0", ["mcp>=2"])
    wheel(world.index.files, "mcp", "2.0")
    app = world.start(command=[world.uv, "tool", "run", "--refresh", "--from", "reel-lens-mcp==99.0.0", "reel-lens-mcp"])
    app.connect()
    assert not app.text(app.call())[0]
    app.says("SERVER parts 2.0")
    app = world.start(command=[world.uv, "tool", "run", "--from", f"reel-lens-mcp=={VERSION}", "reel-lens-mcp"])
    app.connect()
    assert not app.text(app.call())[0], "and back"
