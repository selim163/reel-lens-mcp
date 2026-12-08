"""reel_lens.updater: the Claude Desktop extension keeps yt-dlp current without breaking a start.

The tests run the real uv (the one that runs the tests: `uv run` sets UV, the CI jobs install it)
against a package index served on 127.0.0.1 with made-up wheels: yt-dlp and yt-dlp-ejs (like the
real ones, a yt-dlp release requires exactly its own yt-dlp-ejs through the `default` extra) and a
reel-lens-mcp whose server only reports what it loaded and whether the yt-dlp files under it
changed while it ran. The extension folder gets the real launcher (extension/server/main.py) with
that server, and a start is what Claude Desktop runs: `uv run --directory <folder> server/main.py`.
reel_lens itself reaches the extension's environment through a .pth file that points at a copy of
the package under test.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import reel_lens
from reel_lens import updater
from reel_lens.locks import file_lock

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = (ROOT / "extension" / "server" / "main.py").read_text(encoding="utf-8")
OLD, NEW, NEWER = "2026.1.1", "2026.2.2", "2026.3.3"
WAIT_S = 120

# The fake reel-lens server: reports versions, and with FAKE_HOLD set it runs until that file exists
# and then says whether the files of the yt-dlp it imported changed meanwhile.
FAKE_SERVER = '''import hashlib, importlib.metadata as m, os, sys, time

def digest(root):
    h = hashlib.sha256()
    for path, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(files):
            h.update(name.encode())
            try:
                with open(os.path.join(path, name), "rb") as f:
                    h.update(f.read())
            except OSError:
                h.update(b"gone")
    return h.hexdigest()

def main():
    import yt_dlp
    sys.stderr.write("SERVER yt-dlp %s ejs %s reel %s\\n" % (
        yt_dlp.__version__, m.version("yt-dlp-ejs"), m.version("reel-lens-mcp")))
    sys.stderr.flush()
    hold = os.environ.get("FAKE_HOLD")
    if hold:
        before = digest(os.path.dirname(yt_dlp.__file__))
        open(hold + "." + str(os.getpid()) + ".up", "w").close()
        while not os.path.exists(hold):
            time.sleep(0.05)
        after = digest(os.path.dirname(yt_dlp.__file__))
        sys.stderr.write("SITE %s\\n" % ("unchanged" if before == after else "CHANGED"))
'''


def wheel(folder: Path, name: str, version: str, requires=(), extras=(), files: dict[str, str] | None = None) -> None:
    dist = name.replace("-", "_")
    info = f"{dist}-{version}.dist-info"
    lines = ["Metadata-Version: 2.1", f"Name: {name}", f"Version: {version}"]
    lines += [f"Provides-Extra: {e}" for e in extras] + [f"Requires-Dist: {r}" for r in requires]
    metadata = ("\n".join(lines) + "\n").encode()
    content = {path: text.encode() for path, text in (files or {f"{dist}/__init__.py": f'__version__ = "{version}"\n'}).items()}
    content[f"{info}/METADATA"] = metadata
    content[f"{info}/WHEEL"] = b"Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    record = [
        f"{path},sha256={base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()},{len(data)}"
        for path, data in content.items()
    ]
    content[f"{info}/RECORD"] = ("\n".join([*record, f"{info}/RECORD,,"]) + "\n").encode()
    filename = f"{dist}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(folder / filename, "w") as zf:
        for path, data in content.items():
            zf.writestr(path, data)
    (folder / f"{filename}.metadata").write_bytes(metadata)  # PEP 658: uv resolves without the wheel


class FakeIndex:
    """A PEP 503 index on 127.0.0.1. hold(text) stops each request whose path contains text until
    release(); drop=True then closes the connection without an answer, as a lost network would."""

    def __init__(self, root: Path):
        self.files = root
        self.files.mkdir(parents=True)
        self.requests: list[str] = []
        self.holds: dict[str, threading.Event] = {}
        self.drop = False
        index = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def send(self, code: int, body: bytes, ctype: str = "text/html", cache: bool = False):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                if cache:  # what PyPI sends for its pages: uv may reuse them for 10 minutes
                    self.send_header("Cache-Control", "max-age=600, public")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path = urllib.parse.urlparse(self.path).path
                index.requests.append(path)
                for text, event in list(index.holds.items()):
                    if text in path:
                        index.requests.append(f"HELD {path}")
                        event.wait(WAIT_S)
                        if index.drop:
                            self.close_connection = True
                            return
                if match := re.fullmatch(r"/simple/([^/]+)/?", path):
                    links = []
                    for file in sorted(index.files.glob("*.whl")):
                        if re.sub(r"[-_.]+", "-", file.name.split("-")[0]).lower() == match.group(1):
                            sha = hashlib.sha256(file.read_bytes()).hexdigest()
                            meta = hashlib.sha256((index.files / f"{file.name}.metadata").read_bytes()).hexdigest()
                            links.append(
                                f'<a href="/files/{file.name}#sha256={sha}" data-core-metadata="sha256={meta}" '
                                f'data-dist-info-metadata="sha256={meta}">{file.name}</a>'
                            )
                    if links:
                        return self.send(200, ("<html><body>" + "\n".join(links) + "</body></html>").encode(), cache=True)
                elif (match := re.fullmatch(r"/files/(.+)", path)) and (index.files / match.group(1)).is_file():
                    return self.send(200, (index.files / match.group(1)).read_bytes(), "application/octet-stream")
                self.send(404, b"not found")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/simple"
        self.running = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def publish(self, version: str) -> None:
        wheel(self.files, "yt-dlp-ejs", version)
        wheel(self.files, "yt-dlp", version, [f'yt-dlp-ejs=={version}; extra == "default"'], ["default"])

    def hold(self, text: str) -> None:
        self.holds[text] = threading.Event()

    def held(self, text: str) -> bool:
        return any(r.startswith("HELD") and text in r for r in self.requests)

    def release(self) -> None:
        for event in self.holds.values():
            event.set()

    def stop(self) -> None:
        if self.running:
            self.running = False
            self.server.shutdown()
            self.server.server_close()
        self.release()


def find_uv() -> str:
    uv = os.environ.get("UV") or shutil.which("uv")
    if not uv:
        if os.environ.get("CI"):
            pytest.fail("the updater tests need uv; the CI jobs install it")
        pytest.skip("uv is not installed (run the tests with `uv run --extra dev pytest`)")
    return uv


class World:
    """An extension folder, its fake index and uv cache, and ways to start and inspect it."""

    def __init__(self, tmp: Path, monkeypatch, uv: str):
        self.tmp, self.uv, self.monkeypatch = tmp, uv, monkeypatch
        self.index = FakeIndex(tmp / "index")
        self.ext = tmp / "Claude Extensions" / "reel lens Ä"
        (self.ext / "server").mkdir(parents=True)
        self.state = self.ext / updater.STATE
        package = tmp / "checkout"
        shutil.copytree(Path(reel_lens.__file__).parent, package / "reel_lens", ignore=shutil.ignore_patterns("__pycache__"))
        self.publish_reel("0.5.0", package)
        self.pin("0.5.0")
        launcher = LAUNCHER.replace("from reel_lens.server import main", "from fake_reel_server import main")
        assert launcher != LAUNCHER
        (self.ext / "server" / "main.py").write_text(launcher, encoding="utf-8")
        self.package = package
        for name in [n for n in os.environ if n.upper().startswith(("UV_", "PIP_")) or n.upper() == "VIRTUAL_ENV"]:
            monkeypatch.delenv(name, raising=False)
        values = {
            "UV": uv,
            "UV_CACHE_DIR": str(tmp / "uv-cache"),
            "UV_DEFAULT_INDEX": self.index.url,
            "UV_NO_CONFIG": "1",
            "UV_PYTHON": sys.executable,
            "UV_PYTHON_DOWNLOADS": "never",
            "UV_NO_PROGRESS": "1",
            "UV_HTTP_RETRIES": "0",  # a dead index fails at once, not after uv's retries
            "NO_PROXY": "127.0.0.1,localhost",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        for name, value in values.items():
            monkeypatch.setenv(name, value)
        monkeypatch.setattr(updater, "_registered", {})

    def publish_reel(self, version: str, package: Path | None = None) -> None:
        package = package or self.package
        wheel(
            self.index.files, "reel-lens-mcp", version, ["yt-dlp[default]>=2026.1.1"],
            files={"fake_reel_server.py": FAKE_SERVER, "reel_lens_under_test.pth": f"{package}\n"},
        )

    def pin(self, version: str) -> None:
        python = f"{sys.version_info.major}.{sys.version_info.minor}"
        (self.ext / "pyproject.toml").write_text(
            "[project]\n"
            'name = "reel-lens-extension"\n'
            f'version = "{version}"\n'
            f'requires-python = "=={python}.*"\n'
            f'dependencies = ["reel-lens-mcp=={version}"]\n\n'
            "[tool.uv]\npackage = false\n",
            encoding="utf-8",
        )

    def reopen_index(self) -> None:
        """A new index with the same files (the old one was stopped)."""
        folder = self.tmp / f"index-{len(list(self.tmp.glob('index*')))}"
        self.index = FakeIndex(folder)
        shutil.copytree(self.tmp / "index", folder, dirs_exist_ok=True)
        self.monkeypatch.setenv("UV_DEFAULT_INDEX", self.index.url)

    def launch(self, hold: Path | None = None) -> subprocess.Popen:
        env = dict(os.environ)
        if hold is not None:
            env["FAKE_HOLD"] = str(hold)
        return subprocess.Popen(
            [self.uv, "run", "--directory", str(self.ext), "server/main.py"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=self.tmp,
        )

    def start(self) -> tuple[int, bytes, str]:
        proc = self.launch()
        out, err = proc.communicate(timeout=WAIT_S)
        return proc.returncode, out, err.decode("utf-8", "replace")

    def install(self) -> None:
        self.index.publish(OLD)
        code, out, err = self.start()
        assert (code, out) == (0, b""), err
        assert f"SERVER yt-dlp {OLD} ejs {OLD} reel 0.5.0" in err

    def locked(self, path: Path | None = None) -> dict[str, str]:
        return updater._versions((path or self.ext / "uv.lock").read_bytes())

    def installed(self, environment: Path | None = None) -> str:
        (info,) = (environment or self.ext / ".venv").glob("**/site-packages/yt_dlp-*.dist-info")
        return info.name.removeprefix("yt_dlp-").removesuffix(".dist-info")

    def in_sync(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            [self.uv, "sync", "--locked", "--offline", "--check", "--directory", str(self.ext)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
        )

    def sync(self) -> None:
        done = subprocess.run(
            [self.uv, "sync", "--locked", "--offline", "--directory", str(self.ext)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True,
        )
        assert done.returncode == 0, done.stderr


@pytest.fixture
def world(tmp_path, monkeypatch):
    uv = find_uv()
    w = World(tmp_path, monkeypatch, uv)
    yield w
    w.index.stop()
    for fd in updater._registered.values():
        os.close(fd)


def until(condition, what: str, timeout_s: float = WAIT_S) -> None:
    deadline = time.monotonic() + timeout_s
    while not condition():
        if time.monotonic() > deadline:
            pytest.fail(f"gave up waiting for {what}")
        time.sleep(0.05)


def kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
    else:
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait(timeout=WAIT_S)


def check_process(world: World) -> subprocess.Popen:
    """The background check in its own process group, as the launcher starts it, so the whole tree
    can be killed."""
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    return subprocess.Popen(
        [sys.executable, "-I", "-m", "reel_lens.updater", "check", str(world.ext)],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options,
    )


# The whole way, as users get it ------------------------------------------------------------------


def test_a_restart_without_internet_runs_the_new_yt_dlp(world):
    world.install()
    world.index.publish(NEW)

    assert updater.check(world.ext) == "ready"
    waiting = world.locked(world.state / "next.lock")
    # The solver came along in the same run, although uv had its index page cached for 10 minutes.
    assert (waiting["yt-dlp"], waiting["yt-dlp-ejs"]) == (NEW, NEW)
    # The check changed nothing the installed extension uses, and left no copy behind.
    assert world.locked()["yt-dlp"] == OLD and world.installed() == OLD
    assert list(world.state.glob("work-*")) == []
    status = json.loads((world.state / "check.json").read_text(encoding="utf-8"))
    assert status["result"] == "ready" and f"yt-dlp {OLD} -> {NEW}" in status["detail"]

    world.index.publish(NEWER)  # a newer release after the check changes nothing at the next start
    world.index.stop()
    code, out, err = world.start()

    assert (code, out) == (0, b""), err
    assert f"SERVER yt-dlp {NEW} ejs {NEW} reel 0.5.0" in err
    assert f"updated yt-dlp {OLD} -> {NEW}, yt-dlp-ejs {OLD} -> {NEW}" in err
    assert not (world.state / "next.lock").exists() and not (world.state / "previous.lock").exists()
    assert world.in_sync().returncode == 0
    code, out, err = world.start()  # and again, nothing left to do
    assert (code, out) == (0, b"") and f"SERVER yt-dlp {NEW}" in err and "updated" not in err


def test_nothing_new_means_up_to_date_and_drops_an_old_prepared_lock(world):
    world.install()
    (world.state / "next.lock").write_bytes((world.ext / "uv.lock").read_bytes().replace(OLD.encode(), b"1999.1.1"))

    assert updater.check(world.ext) == "up to date"

    assert not (world.state / "next.lock").exists()
    assert updater.check(world.ext) == "not due"
    status = json.loads((world.state / "check.json").read_text(encoding="utf-8"))
    assert (status["result"], status["detail"]) == ("up to date", f"yt-dlp {OLD}")


@pytest.mark.parametrize("phase", ["/simple/yt-dlp/", f"yt_dlp-{NEW}-py3-none-any.whl"], ids=["lock", "download"])
@pytest.mark.parametrize("how", ["killed", "network lost"])
def test_an_interrupted_check_changes_nothing(world, phase, how):
    world.install()
    lock_before = (world.ext / "uv.lock").read_bytes()
    world.index.publish(NEW)
    world.index.hold(phase)

    proc = check_process(world)
    until(lambda: world.index.held(phase), f"the check to reach {phase}")
    assert list(world.state.glob("work-*")), "the check works in a copy"
    if how == "killed":
        kill_tree(proc)
    else:
        world.index.drop = True
        world.index.stop()
        out, err = proc.communicate(timeout=WAIT_S)
        assert (proc.returncode, out) == (0, b"")
        assert json.loads((world.state / "check.json").read_text(encoding="utf-8"))["result"] == "failed"

    assert (world.ext / "uv.lock").read_bytes() == lock_before and world.installed() == OLD
    assert not (world.state / "next.lock").exists()
    world.index.stop()
    code, out, err = world.start()  # no internet now
    assert (code, out) == (0, b"") and f"SERVER yt-dlp {OLD}" in err, err
    assert world.in_sync().returncode == 0

    if how == "killed":  # the next check clears the copy the killed one left
        world.reopen_index()
        assert updater.check(world.ext) == "ready"
        assert list(world.state.glob("work-*")) == []


def test_an_environment_the_host_chose_is_not_touched_by_the_check(world, monkeypatch):
    """A host may put the environment elsewhere (UV_PROJECT_ENVIRONMENT); the copy gets its own."""
    host_env = world.tmp / "host env"
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", str(host_env))
    world.install()
    world.index.publish(NEW)

    assert updater.check(world.ext) == "ready"

    assert world.installed(host_env) == OLD and not (world.ext / ".venv").exists()
    world.index.stop()
    code, out, err = world.start()
    assert (code, out) == (0, b"") and f"SERVER yt-dlp {NEW}" in err, err
    assert world.installed(host_env) == NEW


def test_a_start_killed_during_the_swap_is_finished_by_the_next_one(world, capsys):
    world.install()
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"
    # The state a start leaves when it is killed after the swap and before its sync.
    (world.state / "previous.lock").write_bytes((world.ext / "uv.lock").read_bytes())
    os.replace(world.state / "next.lock", world.ext / "uv.lock")
    world.index.stop()

    updater.start(world.ext, background=False)  # what the next launcher does first

    assert "finished a yt-dlp update that an earlier start left halfway" in capsys.readouterr().err
    assert not (world.state / "previous.lock").exists()
    assert world.in_sync().returncode == 0
    code, out, err = world.start()
    assert (code, out) == (0, b"") and f"SERVER yt-dlp {NEW}" in err, err


def test_a_failed_repair_goes_back_to_the_old_lock(world, monkeypatch):
    world.install()
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"
    (world.state / "previous.lock").write_bytes((world.ext / "uv.lock").read_bytes())
    os.replace(world.state / "next.lock", world.ext / "uv.lock")
    real_run = updater._run
    calls = []

    def first_sync_fails(uv, args, env, timeout_s):
        calls.append(args)
        return (2, "error: failed") if len(calls) == 1 else real_run(uv, args, env, timeout_s)

    monkeypatch.setattr(updater, "_run", first_sync_fails)

    updater.start(world.ext, background=False)

    assert world.locked()["yt-dlp"] == OLD and not (world.state / "previous.lock").exists()
    assert world.in_sync().returncode == 0 and world.installed() == OLD


def test_a_running_instance_keeps_its_yt_dlp_when_another_restarts(world):
    """Claude Desktop runs two instances; one restarting must not swap yt-dlp under the other."""
    world.install()
    hold = world.tmp / "release-a"
    a = world.launch(hold)
    until(lambda: list(world.tmp.glob("release-a.*.up")), "instance A to run")
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"  # while A runs

    for _ in range(2):  # the second instance starts, ends and starts again while A runs
        code, out, err = world.start()
        assert (code, out) == (0, b"") and f"SERVER yt-dlp {OLD}" in err and "updated" not in err, err
    assert (world.state / "next.lock").exists()  # kept for a start without company

    hold.touch()
    out, err = a.communicate(timeout=WAIT_S)
    assert (a.returncode, out) == (0, b"")
    assert f"SERVER yt-dlp {OLD}" in err.decode() and "SITE unchanged" in err.decode()

    # Taken at the next start that has no company.
    code, out, err = world.start()
    assert f"SERVER yt-dlp {NEW}" in err and "updated" in err, err

    # The other way round, the test sees the harm: a lock swapped while A runs (what the plan's first
    # wording did) makes the next start of B replace yt-dlp under A.
    world.reopen_index()
    world.index.publish(NEWER)
    hold2 = world.tmp / "release-b"
    a = world.launch(hold2)
    until(lambda: list(world.tmp.glob("release-b.*.up")), "instance A to run again")
    (world.state / "check.json").unlink()
    assert updater.check(world.ext) == "ready"
    os.replace(world.state / "next.lock", world.ext / "uv.lock")
    code, out, err = world.start()
    assert f"SERVER yt-dlp {NEWER}" in err, err
    hold2.touch()
    out, err = a.communicate(timeout=WAIT_S)
    assert "SITE CHANGED" in err.decode()


def test_the_update_step_waits_while_another_instance_runs(world, capsys):
    world.install()
    hold = world.tmp / "release"
    other = world.launch(hold)
    until(lambda: list(world.tmp.glob("release.*.up")), "the other instance to run")
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"

    updater.start(world.ext, background=False)
    assert world.locked()["yt-dlp"] == OLD and (world.state / "next.lock").exists()
    assert len(list((world.state / "instances").iterdir())) == 2

    hold.touch()
    other.communicate(timeout=WAIT_S)
    updater.start(world.ext, background=False)  # the other one ended: its file is stale now
    assert f"updated yt-dlp {OLD} -> {NEW}" in capsys.readouterr().err
    assert world.locked()["yt-dlp"] == NEW and world.installed() == NEW and world.in_sync().returncode == 0
    assert sorted(p.name for p in (world.state / "instances").iterdir()) == sorted(updater._registered)


def test_a_check_that_cannot_lock_or_download_reports_why(world, monkeypatch):
    world.install()
    world.index.publish(NEW)
    real_run = updater._run
    monkeypatch.setattr(updater, "_run", lambda uv, args, env, t: (1, "error: disk full") if args[0] == "sync" else real_run(uv, args, env, t))
    assert updater.check(world.ext) == "failed"
    status = json.loads((world.state / "check.json").read_text(encoding="utf-8"))
    assert status["detail"] == "uv sync: error: disk full" and not (world.state / "next.lock").exists()
    world.index.stop()
    (world.state / "check.json").unlink()
    assert updater.check(world.ext) == "failed"
    assert json.loads((world.state / "check.json").read_text(encoding="utf-8"))["detail"].startswith("uv lock: ")
    assert list(world.state.glob("work-*")) == []


def test_two_starts_at_once_take_the_update_exactly_once(world):
    world.install()
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"
    old_lock = (world.ext / "uv.lock").read_bytes()
    new_lock = (world.state / "next.lock").read_bytes()
    world.index.stop()

    for round_ in range(10):
        (world.ext / "uv.lock").write_bytes(old_lock)
        world.sync()
        assert world.installed() == OLD
        (world.state / "next.lock").write_bytes(new_lock)
        hold = world.tmp / f"release-{round_}"
        both = [world.launch(hold), world.launch(hold)]
        until(lambda: len(list(world.tmp.glob(f"release-{round_}.*.up"))) == 2, "both instances to run")
        hold.touch()
        results = [(p.communicate(timeout=WAIT_S), p.returncode) for p in both]
        errs = [err.decode() for (out, err), code in results]
        assert [(code, out) for (out, err), code in results] == [(0, b""), (0, b"")], errs
        assert all(f"SERVER yt-dlp {NEW}" in err and "SITE unchanged" in err for err in errs), errs
        assert sum(err.count("updated yt-dlp") for err in errs) == 1, errs
        assert world.in_sync().returncode == 0


def test_a_prepared_lock_for_an_older_pin_is_refused(world):
    """An extension updated in place pins a newer reel-lens; --locked refuses the old next.lock
    (with --frozen, uv installed the old reel-lens again)."""
    world.publish_reel("0.5.1")  # already on the index: uv keeps index pages for 10 minutes
    world.install()
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"
    world.pin("0.5.1")
    code, out, err = world.start()  # uv run locks the new pin, then the launcher tries next.lock
    assert (code, out) == (0, b""), err
    assert f"SERVER yt-dlp {OLD} ejs {OLD} reel 0.5.1" in err
    assert "kept the installed yt-dlp: the prepared update did not install" in err
    assert not (world.state / "next.lock").exists() and not (world.state / "previous.lock").exists()
    assert world.locked()["reel-lens-mcp"] == "0.5.1" and world.in_sync().returncode == 0


# Fail-open: whatever goes wrong, the server starts ----------------------------------------------


@pytest.mark.parametrize("where", ["launcher", "in this process"])
def test_a_broken_prepared_lock_is_dropped(world, where, capsys):
    world.install()
    (world.state / "next.lock").write_bytes(b"[[package]\nnot toml")
    if where == "launcher":
        code, out, err = world.start()
        assert (code, out) == (0, b"") and f"SERVER yt-dlp {OLD}" in err, err
    else:
        updater.start(world.ext, background=False)
        err = capsys.readouterr().err
    assert "dropped a prepared update that is not a uv.lock" in err
    assert not (world.state / "next.lock").exists() and world.in_sync().returncode == 0


def test_an_unusable_state_folder_does_not_stop_the_server(world):
    world.install()
    shutil.rmtree(world.state)
    world.state.write_text("a file where the folder should be", encoding="utf-8")
    code, out, err = world.start()
    assert (code, out) == (0, b"") and f"SERVER yt-dlp {OLD}" in err, err
    assert "skipped the yt-dlp update step" in err


def test_without_uv_the_update_waits(world, monkeypatch, capsys):
    world.install()
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"
    monkeypatch.setenv("UV", "")
    monkeypatch.setenv("PATH", str(world.tmp / "empty"))
    updater.start(world.ext, background=False)
    assert "uv not found; no yt-dlp update this time" in capsys.readouterr().err
    assert (world.state / "next.lock").exists() and world.locked()["yt-dlp"] == OLD
    (world.state / "check.json").unlink()
    assert updater.check(world.ext) == "failed"
    assert json.loads((world.state / "check.json").read_text(encoding="utf-8"))["detail"] == "uv not found"


def test_a_swap_the_os_refuses_leaves_everything_as_it_was(world, monkeypatch, capsys):
    world.install()
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"
    real_replace = os.replace

    def refuse(src, dst):
        if Path(src).name == "next.lock":
            raise PermissionError(13, "Access is denied", str(dst))
        return real_replace(src, dst)

    monkeypatch.setattr(updater.os, "replace", refuse)
    updater.start(world.ext, background=False)
    assert "skipped the yt-dlp update step: PermissionError" in capsys.readouterr().err
    assert world.locked()["yt-dlp"] == OLD and not (world.state / "previous.lock").exists()
    assert (world.state / "next.lock").exists() and world.in_sync().returncode == 0


def test_a_sync_that_hangs_is_stopped_and_undone(world, monkeypatch, capsys):
    world.install()
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"
    monkeypatch.setattr(updater, "TAKE_TIMEOUT_S", 0.5)
    real = subprocess.run
    seen = []

    def hang_once(args, **kwargs):
        seen.append(kwargs["timeout"])
        if len(seen) == 1:
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
        return real(args, **{**kwargs, "timeout": WAIT_S})

    monkeypatch.setattr(updater.subprocess, "run", hang_once)
    updater.start(world.ext, background=False)
    monkeypatch.setattr(updater.subprocess, "run", real)
    err = capsys.readouterr().err
    assert "kept the installed yt-dlp: the prepared update did not install (no answer within 0.5 s)" in err
    assert seen == [0.5, 0.5]
    assert world.locked()["yt-dlp"] == OLD and not (world.state / "previous.lock").exists()
    assert world.in_sync().returncode == 0 and world.installed() == OLD


def test_a_start_that_waits_too_long_runs_without_the_update(world, monkeypatch, capsys):
    world.install()
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"
    monkeypatch.setattr(updater, "START_WAIT_S", 0.2)
    holding, done = threading.Event(), threading.Event()

    def other_start():
        with file_lock(world.state / "start.lock", 5, "test"):
            holding.set()
            done.wait(WAIT_S)

    thread = threading.Thread(target=other_start)
    thread.start()
    holding.wait(WAIT_S)
    try:
        updater.start(world.ext, background=False)
    finally:
        done.set()
        thread.join()
    assert "another start held the start lock too long" in capsys.readouterr().err
    assert len(updater._registered) == 1  # it still counts as running
    assert world.locked()["yt-dlp"] == OLD and (world.state / "next.lock").exists()


def test_no_index_password_reaches_the_log(world):
    """uv's messages can name the index URL; a password in it stays out of every file and stream."""
    world.install()
    secret = "GEHEIM-2f9c"
    dead = FakeIndex(world.tmp / "dead")
    dead.stop()
    world.monkeypatch.setenv("UV_DEFAULT_INDEX", dead.url.replace("http://", f"http://reel:{secret}@"))

    proc = check_process(world)
    out, err = proc.communicate(timeout=WAIT_S)
    assert (proc.returncode, out) == (0, b"")
    assert secret not in err.decode() and "update check: failed (uv lock:" in err.decode()
    (world.state / "check.json").unlink()
    updater._spawn_check(world.ext).wait(timeout=WAIT_S)
    for path in world.state.iterdir():
        if path.is_file():
            assert secret not in path.read_text(encoding="utf-8", errors="replace"), path.name
    assert "update check: failed" in (world.state / "update.log").read_text(encoding="utf-8")


# Pieces ---------------------------------------------------------------------------------------


def test_importing_the_updater_loads_nothing_an_update_replaces():
    code = (
        "import sys; before = set(sys.modules); import reel_lens.updater; "
        "print(sorted(m for m in set(sys.modules) - before "
        "if m.split('.')[0] not in sys.stdlib_module_names and m.split('.')[0] != 'reel_lens'))"
    )
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "[]"


def test_check_due(tmp_path):
    now = 1_000_000.0
    assert updater.check_due(tmp_path, now)  # never checked
    (tmp_path / "check.json").write_text("{not json", encoding="utf-8")
    assert updater.check_due(tmp_path, now)

    def status(result, ago):
        (tmp_path / "check.json").write_text(json.dumps({"finished": now - ago, "result": result}), encoding="utf-8")

    status("ready", updater.CHECK_EVERY_S - 1)
    assert not updater.check_due(tmp_path, now)
    status("up to date", updater.CHECK_EVERY_S)
    assert updater.check_due(tmp_path, now)
    status("failed", updater.RETRY_AFTER_FAILURE_S - 1)
    assert not updater.check_due(tmp_path, now)
    status("failed", updater.RETRY_AFTER_FAILURE_S)
    assert updater.check_due(tmp_path, now)
    status("ready", -2 * updater.CLOCK_SLACK_S)  # the clock went back
    assert updater.check_due(tmp_path, now)


def test_one_check_at_a_time(tmp_path):
    (tmp_path / updater.STATE).mkdir()
    with file_lock(tmp_path / updater.STATE / "check.lock", 5, "test"):
        assert updater.check(tmp_path) == "busy"


def test_a_check_without_a_lock_file_fails_softly(tmp_path, monkeypatch):
    monkeypatch.setenv("UV", sys.executable)  # any file: the check stops before it runs uv
    (tmp_path / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    assert updater.check(tmp_path) == "failed"
    assert json.loads((tmp_path / updater.STATE / "check.json").read_text(encoding="utf-8"))["detail"] == "no uv.lock yet"


def test_an_unexpected_error_in_a_check_is_recorded(tmp_path, monkeypatch):
    def broken(folder, state):
        raise RuntimeError("boom at http://user:pw@example.invalid/x")

    monkeypatch.setattr(updater, "_check", broken)
    assert updater.check(tmp_path) == "failed"
    status = json.loads((tmp_path / updater.STATE / "check.json").read_text(encoding="utf-8"))
    assert status["detail"] == "RuntimeError: boom at http://***@example.invalid/x"


def test_uv_runs_without_stdin_stdout_or_window(monkeypatch):
    seen = {}

    def fake_run(args, **kwargs):
        seen.update(kwargs, args=args)
        return subprocess.CompletedProcess(args, 1, None, "line 1\n\nhttp://u:p@h/x failed\n")

    monkeypatch.setattr(updater.subprocess, "run", fake_run)
    assert updater._run("uv", ["sync"], {"A": "1"}, 7) == (1, "line 1 | http://***@h/x failed")
    assert seen["args"] == ["uv", "sync"] and seen["env"] == {"A": "1"} and seen["timeout"] == 7
    assert seen["stdin"] is subprocess.DEVNULL and seen["stdout"] is subprocess.DEVNULL
    if os.name == "nt":
        assert seen["creationflags"] & subprocess.CREATE_NO_WINDOW
    monkeypatch.setattr(updater.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError(2, "No such file", "uv")))
    assert updater._run("uv", ["sync"], {}, 7)[0] is None


def test_the_check_process_is_detached_and_logs_to_a_file(tmp_path, monkeypatch):
    state = tmp_path / updater.STATE
    state.mkdir()
    (state / "update.log").write_text("x" * (updater.LOG_LIMIT_BYTES + 1), encoding="utf-8")
    seen = {}

    class FakePopen:
        def __init__(self, args, **kwargs):
            seen.update(kwargs, args=args, log=kwargs["stderr"].name)

    monkeypatch.setattr(updater.subprocess, "Popen", FakePopen)
    updater._spawn_check(tmp_path)
    assert seen["args"] == [sys.executable, "-I", "-m", "reel_lens.updater", "check", str(tmp_path)]
    assert seen["stdin"] is subprocess.DEVNULL and seen["stdout"] is subprocess.DEVNULL
    assert Path(seen["log"]) == state / "update.log"
    assert (state / "update.log").stat().st_size == 0  # too big: started afresh
    if os.name == "nt":
        assert seen["creationflags"] & subprocess.CREATE_NO_WINDOW and seen["creationflags"] & subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        assert seen["start_new_session"] is True


def test_a_running_server_checks_when_a_check_is_due(tmp_path, monkeypatch):
    class Stop(BaseException):
        pass

    sleeps, spawned, due = [], [], iter([True, False, True])
    monkeypatch.setattr(updater, "check_due", lambda state, now: next(due))

    def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 4:
            raise Stop

    class Proc:
        def wait(self):
            spawned.append("waited")

    calls = []

    def spawn(folder):
        calls.append(folder)
        if len(calls) == 2:
            raise OSError("no room")
        spawned.append(folder)
        return Proc()

    monkeypatch.setattr(updater.time, "sleep", sleep)
    monkeypatch.setattr(updater, "_spawn_check", spawn)
    with pytest.raises(Stop):
        updater._keep_checking(tmp_path)
    assert sleeps == [updater.FIRST_CHECK_DELAY_S, updater.CHECK_POLL_S, updater.CHECK_POLL_S, updater.CHECK_POLL_S]
    assert spawned == [tmp_path, "waited"]  # the second due check failed to start; the server ran on


def test_start_begins_the_checks_in_a_daemon_thread(tmp_path, monkeypatch):
    started = threading.Event()
    monkeypatch.setattr(updater, "_registered", {})
    monkeypatch.setattr(updater, "_keep_checking", lambda folder: started.set())
    updater.start(tmp_path)
    assert started.wait(5)
    for fd in updater._registered.values():
        os.close(fd)


def test_main_runs_a_check_or_explains_itself(tmp_path, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(updater, "check", lambda folder: calls.append(folder) or "up to date")
    assert updater.main(["check", str(tmp_path)]) == 0 and calls == [tmp_path]
    assert updater.main(["nonsense"]) == 2
    assert "usage: python -m reel_lens.updater check <extension folder>" in capsys.readouterr().err


def test_describe_names_yt_dlp_and_counts_the_rest():
    old = {"yt-dlp": "1", "yt-dlp-ejs": "1", "requests": "2", "gone": "1"}
    new = {"yt-dlp": "2", "yt-dlp-ejs": "1", "requests": "3", "added": "1"}
    assert updater._describe(old, new) == "yt-dlp 1 -> 2, 3 other packages"
    assert updater._describe(old, dict(old)) == "lock file only"
    assert updater._describe({}, {"yt-dlp-ejs": "4"}) == "yt-dlp-ejs none -> 4"


def test_versions_refuses_what_is_no_lock():
    for text in (b"\xff\xfe", b"[[package]\n", b"version = 1\n", b'package = "x"\n', b"[[package]]\nversion = '1'\n"):
        with pytest.raises(ValueError, match="not a uv.lock"):
            updater._versions(text)
    assert updater._versions(b'[[package]]\nname = "a"\nversion = "1"\n[[package]]\nname = "b"\n') == {"a": "1", "b": ""}


def test_masking_hides_url_credentials_only():
    assert updater._mask("GET https://user:p@ss@host:1/simple failed") == "GET https://***@host:1/simple failed"
    assert updater._mask("mail me at a@b.c, see https://host/x") == "mail me at a@b.c, see https://host/x"
    assert updater._tail("") == "no message"
