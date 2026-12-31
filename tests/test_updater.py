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
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import reel_lens
from reel_lens import locks, updater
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


def wheel(folder: Path, name: str, version: str, requires=(), extras=(), files: dict[str, str] | None = None) -> str:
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
    return filename


class FakeIndex:
    """A PEP 503 index on 127.0.0.1. hold(text) stops each request whose path contains text until
    release(); drop=True then closes the connection without an answer, as a lost network would.
    Once a file has an upload time (publish with age_s), the pages are PEP 691 JSON with PEP 700
    upload times, as PyPI serves them; before that, HTML without upload times, as some mirrors do."""

    def __init__(self, root: Path):
        self.files = root
        self.files.mkdir(parents=True, exist_ok=True)
        self.uploaded: dict[str, float] = {}  # file name -> upload time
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
                    links, entries = [], []
                    for file in sorted(index.files.glob("*.whl")):
                        if re.sub(r"[-_.]+", "-", file.name.split("-")[0]).lower() == match.group(1):
                            sha = hashlib.sha256(file.read_bytes()).hexdigest()
                            meta = hashlib.sha256((index.files / f"{file.name}.metadata").read_bytes()).hexdigest()
                            links.append(
                                f'<a href="/files/{file.name}#sha256={sha}" data-core-metadata="sha256={meta}" '
                                f'data-dist-info-metadata="sha256={meta}">{file.name}</a>'
                            )
                            entry = {"filename": file.name, "url": f"/files/{file.name}", "hashes": {"sha256": sha}}
                            entry["core-metadata"] = {"sha256": meta}
                            if file.name in index.uploaded:
                                when = time.gmtime(index.uploaded[file.name])
                                entry["upload-time"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", when)
                            entries.append(entry)
                    if links and index.uploaded:
                        page = {"meta": {"api-version": "1.1"}, "name": match.group(1), "files": entries}
                        return self.send(200, json.dumps(page).encode(), "application/vnd.pypi.simple.v1+json", True)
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

    def publish(self, version: str, age_s: float | None = None, requires=()) -> None:
        names = [
            wheel(self.files, "yt-dlp-ejs", version),
            wheel(self.files, "yt-dlp", version, [f'yt-dlp-ejs=={version}; extra == "default"', *requires], ["default"]),
        ]
        if age_s is not None:
            self.age(names, age_s)

    def age(self, names: list[str], age_s: float) -> None:
        """Give these files an upload time age_s seconds ago."""
        self.uploaded.update(dict.fromkeys(names, time.time() - age_s))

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

    def publish_reel(self, version: str, package: Path | None = None, requires=()) -> None:
        package = package or self.package
        wheel(
            self.index.files, "reel-lens-mcp", version, ["yt-dlp[default]>=2026.1.1", *requires],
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
        uploaded = self.index.uploaded
        self.index = FakeIndex(folder)
        shutil.copytree(self.tmp / "index", folder, dirs_exist_ok=True)
        self.index.uploaded.update(uploaded)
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


def until(condition, what: str, timeout_s: float = WAIT_S, detail=lambda: "") -> None:
    deadline = time.monotonic() + timeout_s
    while not condition():
        if time.monotonic() > deadline:
            pytest.fail(f"gave up waiting for {what} {detail()}")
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


@pytest.mark.parametrize("kind", ["absolute", "relative"])
def test_start_and_swap_use_the_environment_the_host_chose(world, monkeypatch, kind):
    """uv puts a relative UV_PROJECT_ENVIRONMENT into the project folder, for `uv run` and for the
    swap alike; neither may end up in another environment than the other."""
    chosen = world.tmp / "host env" if kind == "absolute" else world.ext / ".venv-win"
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", str(chosen) if kind == "absolute" else ".venv-win")
    world.install()
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"
    world.index.stop()
    code, out, err = world.start()
    assert (code, out) == (0, b"") and f"SERVER yt-dlp {NEW}" in err, err
    assert world.installed(chosen) == NEW and not (world.ext / ".venv").exists()
    assert not (world.state / "next.lock").exists()


def test_a_project_named_elsewhere_is_never_locked_or_synced(world, monkeypatch):
    """UV_PROJECT points `uv lock` and `uv sync` at another project even with --directory: the check
    would rewrite that project's lock and leave the extension's alone. Check and swap work on the
    extension's folder only."""
    world.install()
    other = world.tmp / "other project"
    other.mkdir()
    python = f"{sys.version_info.major}.{sys.version_info.minor}"
    (other / "pyproject.toml").write_text(
        '[project]\nname = "other"\nversion = "1"\n'
        f'requires-python = "=={python}.*"\ndependencies = ["yt-dlp"]\n\n[tool.uv]\npackage = false\n',
        encoding="utf-8",
    )
    done = subprocess.run([world.uv, "lock", "--directory", str(other)], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    before = (other / "uv.lock").read_bytes()
    assert world.locked(other / "uv.lock")["yt-dlp"] == OLD
    world.index.publish(NEW)
    monkeypatch.setenv("UV_PROJECT", str(other))

    assert updater.check(world.ext) == "ready"
    assert world.locked(world.state / "next.lock")["yt-dlp"] == NEW
    world.index.stop()
    updater.start(world.ext, background=False)  # the swap, as the launcher does it
    assert world.locked()["yt-dlp"] == NEW and world.installed() == NEW

    assert (other / "uv.lock").read_bytes() == before and not (other / ".venv").exists()
    monkeypatch.delenv("UV_PROJECT")
    code, out, err = world.start()
    assert (code, out) == (0, b"") and f"SERVER yt-dlp {NEW}" in err, err


def bystander(world: World, environment: Path) -> Path:
    """Install a package the extension does not use into environment; returns its dist-info."""
    other = wheel(world.tmp, "bystander", "1.0")
    done = subprocess.run(
        [world.uv, "pip", "install", "--offline", "--python", str(environment), str(world.tmp / other)],
        stdin=subprocess.DEVNULL, capture_output=True, text=True,
    )
    assert done.returncode == 0, done.stderr
    (info,) = environment.glob("**/site-packages/bystander-1.0.dist-info")
    return info


def test_a_shared_environment_keeps_the_packages_of_other_work(world, monkeypatch):
    """With UV_PROJECT_ENVIRONMENT pointing elsewhere the environment may be shared. `uv run` leaves
    packages it does not need where they are; the swap must not remove them either."""
    shared = world.tmp / "shared env"
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", str(shared))
    world.install()
    other = bystander(world, shared)
    code, out, err = world.start()  # a plain start keeps it
    assert (code, out) == (0, b"") and other.exists(), err
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"
    world.index.stop()
    code, out, err = world.start()
    assert (code, out) == (0, b"") and f"SERVER yt-dlp {NEW}" in err, err
    assert other.exists(), "the swap removed a package of other work"
    assert world.installed(shared) == NEW


@pytest.mark.parametrize("setting", [None, ""], ids=["unset", "empty"])
def test_the_extension_s_own_environment_loses_what_an_update_drops(world, monkeypatch, setting):
    """In the .venv uv made for the extension alone the swap stays exact: a package the new lock no
    longer names goes, so the environment is exactly the lock. uv takes an empty
    UV_PROJECT_ENVIRONMENT as not set."""
    if setting is not None:
        monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", setting)
    wheel(world.index.files, "yt-dlp-helper", "1.0")
    world.index.publish(OLD, requires=["yt-dlp-helper==1.0"])
    code, out, err = world.start()
    assert (code, out) == (0, b"") and world.locked()["yt-dlp-helper"] == "1.0", err
    assert list((world.ext / ".venv").glob("**/site-packages/yt_dlp_helper-1.0.dist-info"))
    world.index.publish(NEW)  # no longer needs the helper
    assert updater.check(world.ext) == "ready"
    world.index.stop()
    code, out, err = world.start()
    assert (code, out) == (0, b"") and f"SERVER yt-dlp {NEW}" in err, err
    assert "yt-dlp-helper" not in world.locked()
    assert not list((world.ext / ".venv").glob("**/site-packages/yt_dlp_helper-*.dist-info"))
    assert world.in_sync().returncode == 0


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


def test_no_update_on_a_drive_without_file_locks(tmp_path, monkeypatch, capsys):
    """There nobody can tell whether another instance runs, so yt-dlp stays as it is."""
    def no_locks(_fd):
        raise OSError(min(locks._NO_LOCKS), "no locks")

    done = []
    monkeypatch.setattr(locks, "_lock_now", no_locks)
    monkeypatch.setattr(updater, "START_WAIT_S", 1)
    monkeypatch.setattr(updater, "_registered", {})
    monkeypatch.setattr(updater, "_take", lambda *_args: done.append("took the new lock"))
    monkeypatch.setattr(updater, "_check", lambda *_args: done.append("checked") or ("ready", ""))
    updater.start(tmp_path, background=False)
    assert updater.check(tmp_path) == "busy"
    assert done == []
    assert "skipped the yt-dlp update step" in capsys.readouterr().err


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
    real = subprocess.Popen
    started = []

    def hang_once(args, **kwargs):  # the first uv call is a process that never answers
        started.append(real([sys.executable, "-c", "import time; time.sleep(60)"], **kwargs) if not started else real(args, **kwargs))
        return started[-1]

    monkeypatch.setattr(updater.subprocess, "Popen", hang_once)
    updater.start(world.ext, background=False)
    monkeypatch.setattr(updater.subprocess, "Popen", real)
    err = capsys.readouterr().err
    assert "kept the installed yt-dlp: the prepared update did not install (no answer within 0.5 s)" in err
    assert len(started) == 2 and started[0].returncode is not None  # the hung one was ended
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


@pytest.mark.parametrize("status", [401, 500])
@pytest.mark.parametrize("where", ["path", "query"])
def test_no_index_token_reaches_the_log(world, capsys, where, status):
    """Some indexes take a token in the path (Cloudsmith: dl.cloudsmith.io/<token>/...) or in the
    query. uv names the index URL when the index refuses or fails; only scheme and host are logged."""
    world.install()
    secret = "GEHEIM-7f1d"

    class Refuse(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Refuse)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host = f"http://127.0.0.1:{server.server_address[1]}"
    url = f"{host}/{secret}/simple" if where == "path" else f"{host}/simple?token={secret}"
    world.monkeypatch.setenv("UV_DEFAULT_INDEX", url)
    try:
        capsys.readouterr()
        assert updater.check(world.ext) == "failed"
        err = capsys.readouterr().err
        (world.state / "check.json").unlink()
        with updater._spawn_check(world.ext) as proc:
            proc.wait(timeout=WAIT_S)
    finally:
        server.shutdown()
        server.server_close()
    assert secret not in err and host in err, err  # the message still says which index failed
    for path in world.state.iterdir():
        if path.is_file():
            assert secret not in path.read_text(encoding="utf-8", errors="replace"), path.name


def test_a_check_moves_only_yt_dlp_and_what_it_needs(world):
    """The vote was for yt-dlp and yt-dlp-ejs; other packages stay as installed, even when newer
    ones exist (they change with a new release of the extension)."""
    wheel(world.index.files, "helperlib", "1.0")
    world.publish_reel("0.5.0", requires=["helperlib>=1.0"])
    world.install()
    wheel(world.index.files, "helperlib", "1.1")
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"
    waiting = world.locked(world.state / "next.lock")
    assert (waiting["yt-dlp"], waiting["yt-dlp-ejs"], waiting["helperlib"]) == (NEW, NEW, "1.0")


def test_a_check_keeps_the_installed_helperlib_when_uv_knows_a_newer_version(world):
    wheel(world.index.files, "helperlib", "1.0")
    wheel(world.index.files, "helperlib", "1.1")
    world.publish_reel("0.5.0", requires=["helperlib>=1.0"])
    world.install()
    assert world.locked()["helperlib"] == "1.1"

    # Install the older release without hiding the newer one from a fresh resolution.
    done = subprocess.run(
        [world.uv, "sync", "--upgrade-package", "helperlib==1.0", "--directory", str(world.ext)],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=WAIT_S,
    )
    assert done.returncode == 0, done.stderr
    installed = world.locked()
    assert (installed["yt-dlp"], installed["helperlib"]) == (OLD, "1.0")

    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"
    waiting = world.locked(world.state / "next.lock")
    assert (waiting["yt-dlp"], waiting["yt-dlp-ejs"], waiting["helperlib"]) == (NEW, NEW, "1.0")


def test_the_swap_at_start_never_uses_the_network(world):
    """The swap installs from uv's cache only; when the prepared files are gone from it, the start
    keeps the installed yt-dlp at once instead of downloading while Claude Desktop waits."""
    world.install()
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"
    shutil.rmtree(world.tmp / "uv-cache")
    asked = len(world.index.requests)
    code, out, err = world.start()
    assert (code, out) == (0, b"") and f"SERVER yt-dlp {OLD}" in err, err
    assert "kept the installed yt-dlp: the prepared update did not install" in err
    assert world.index.requests[asked:] == []
    assert world.locked()["yt-dlp"] == OLD and world.in_sync().returncode == 0


def test_a_check_installs_only_the_changed_packages_in_its_copy(world, monkeypatch):
    world.install()
    world.index.publish(NEW)
    real, calls = updater._run, []
    monkeypatch.setattr(updater, "_run", lambda uv, args, env, timeout_s: calls.append(args) or real(uv, args, env, timeout_s))
    assert updater.check(world.ext) == "ready"
    (sync,) = [args for args in calls if args[0] == "sync"]
    skipped = {sync[i + 1] for i, arg in enumerate(sync) if arg == "--no-install-package"}
    assert skipped == {"reel-lens-mcp", "reel-lens-extension"} and "--locked" in sync  # the project itself too


def test_leftovers_of_a_killed_write_are_cleared(world):
    """A kill between writing a temporary file and moving it into place leaves .update/.*.tmp; the
    next check removes those that are older than a few minutes (a fresh one may be in use)."""
    world.install()
    old, fresh = world.state / ".next.lock.0123abcd.tmp", world.state / ".previous.lock.4567cdef.tmp"
    for path in (old, fresh):
        path.write_bytes(b"part of a lock")
    hour_ago = time.time() - 3600
    os.utime(old, (hour_ago, hour_ago))
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"
    assert not old.exists() and fresh.exists()


@pytest.mark.parametrize("why", ["no uv", "no uv.lock"])
def test_leftovers_are_cleared_also_when_the_check_stops_early(tmp_path, monkeypatch, why):
    """A check that fails before it gets to work (uv gone, no uv.lock yet) still removes what killed
    writes and checks left behind, so they never pile up."""
    state = tmp_path / updater.STATE
    state.mkdir()
    old, fresh = state / ".previous.lock.0123abcd.tmp", state / ".next.lock.4567cdef.tmp"
    for path in (old, fresh):
        path.write_bytes(b"part of a lock")
    hour_ago = time.time() - 3600
    os.utime(old, (hour_ago, hour_ago))
    (state / "work-abc123" / ".venv").mkdir(parents=True)
    if why == "no uv":
        (tmp_path / "uv.lock").write_bytes(b"")
        monkeypatch.setattr(updater, "_uv", lambda: None)
    else:
        monkeypatch.setattr(updater, "_uv", lambda: "uv")
    assert updater.check(tmp_path) == "failed"
    assert not old.exists() and fresh.exists() and not list(state.glob("work-*"))


def test_settings_that_would_redirect_uv_are_not_passed_on(monkeypatch):
    monkeypatch.delenv("UV_PROJECT_ENVIRONMENT", raising=False)  # whatever the shell running the tests has
    for name in ("VIRTUAL_ENV", "UV_FROZEN", "UV_LOCKED", "UV_NO_SYNC", "UV_PROJECT"):
        monkeypatch.setenv(name, "1")
    monkeypatch.setenv("UV_CACHE_DIR", "kept")
    env = updater._env()
    assert not {"VIRTUAL_ENV", "UV_FROZEN", "UV_LOCKED", "UV_NO_SYNC", "UV_PROJECT"} & {name.upper() for name in env}
    assert env["UV_CACHE_DIR"] == "kept" and "UV_PROJECT_ENVIRONMENT" not in env
    assert updater._env(Path("copy"))["UV_PROJECT_ENVIRONMENT"] == "copy"
    # `uv run` puts the environment where this says, so the swap at start must use the same one
    monkeypatch.setenv("UV_PROJECT_ENVIRONMENT", "host env")
    assert updater._env()["UV_PROJECT_ENVIRONMENT"] == "host env"
    assert updater._env(Path("copy"))["UV_PROJECT_ENVIRONMENT"] == "copy"


def test_an_instance_file_that_cannot_be_opened_counts_as_running(tmp_path, monkeypatch):
    (tmp_path / "instances").mkdir()
    (tmp_path / "instances" / "99-ab.lock").write_bytes(b"")
    real_open = os.open

    def refuse(path, *args, **kwargs):
        if Path(path).name == "99-ab.lock":
            raise PermissionError(13, "Access is denied", str(path))
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(updater.os, "open", refuse)
    assert updater._alone(tmp_path) is False
    assert (tmp_path / "instances" / "99-ab.lock").exists()


# Minimum age ----------------------------------------------------------------------------------


def test_an_update_waits_until_its_files_are_a_day_old(world):
    """A compromised release is usually found and removed within hours; the unattended update takes
    only files that have been on the index for a day, and keeps what an earlier check prepared."""
    world.install()
    world.index.publish(NEW, age_s=2 * 3600)
    assert updater.check(world.ext) == "waiting"
    status = json.loads((world.state / "check.json").read_text(encoding="utf-8"))
    assert status["detail"] == (
        f"yt-dlp {NEW} (2 h old), yt-dlp-ejs {NEW} (2 h old); an update takes only files at least 24 h old"
    )
    assert not (world.state / "next.lock").exists() and world.locked()["yt-dlp"] == OLD
    assert not updater.check_due(world.state, time.time() + updater.CHECK_EVERY_S - 60)  # the usual 6 hours

    world.index.age([f"yt_dlp-{NEW}-py3-none-any.whl", f"yt_dlp_ejs-{NEW}-py3-none-any.whl"], 24 * 3600 + 60)
    (world.state / "check.json").unlink()
    assert updater.check(world.ext) == "ready"
    detail = json.loads((world.state / "check.json").read_text(encoding="utf-8"))["detail"]
    assert detail == f"yt-dlp {OLD} -> {NEW}, yt-dlp-ejs {OLD} -> {NEW}"  # upload times known: no note

    world.index.publish(NEWER, age_s=3600)  # a newer release that is too young keeps the prepared one
    (world.state / "check.json").unlink()
    assert updater.check(world.ext) == "waiting"
    assert world.locked(world.state / "next.lock")["yt-dlp"] == NEW
    world.index.stop()
    code, out, err = world.start()
    assert (code, out) == (0, b"") and f"SERVER yt-dlp {NEW}" in err, err


def test_a_new_dependency_of_an_update_must_be_a_day_old_too(world):
    world.install()
    young = wheel(world.index.files, "yt-dlp-helper", "1.0")
    world.index.age([young], 2 * 3600)
    world.index.publish(NEW, age_s=3 * 86400, requires=["yt-dlp-helper==1.0"])
    assert updater.check(world.ext) == "waiting"
    status = json.loads((world.state / "check.json").read_text(encoding="utf-8"))
    assert status["detail"].startswith("yt-dlp-helper 1.0 (2 h old);"), status
    world.index.age([young], 2 * 86400)
    (world.state / "check.json").unlink()
    for pages in (world.tmp / "uv-cache").glob("simple-v*"):  # 6 hours on, uv's 10-minute page cache is stale
        shutil.rmtree(pages)
    assert updater.check(world.ext) == "ready"
    assert world.locked(world.state / "next.lock")["yt-dlp-helper"] == "1.0"


def test_files_without_an_upload_time_are_taken_with_a_note(world):
    """An index without PEP 700 upload times (some company mirrors) still gets updates."""
    world.install()
    world.index.publish(NEW)
    assert updater.check(world.ext) == "ready"
    status = json.loads((world.state / "check.json").read_text(encoding="utf-8"))
    assert status["detail"] == (
        f"yt-dlp {OLD} -> {NEW}, yt-dlp-ejs {OLD} -> {NEW}; no upload time for yt-dlp {NEW}, yt-dlp-ejs {NEW}"
    )


@pytest.fixture
def far_from_utc():
    """Local time 9 hours off UTC, so that a time without a zone read as local time shows (POSIX;
    on Windows the CI jobs from Python 3.12 run in Berlin time)."""
    if not hasattr(time, "tzset"):
        yield
        return
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("TZ", "Asia/Tokyo")
        time.tzset()
        try:
            yield
        finally:
            mp.undo()
            time.tzset()


def lock_with_files(*files: tuple[str, str, str | None, str | None]) -> bytes:
    """A uv.lock with one package per (name, version, hash, upload time) and that file as its wheel
    (no hash: as from an index that gives none)."""
    lines = []
    for name, version, digest, uploaded in files:
        extra = f', upload-time = "{uploaded}"' if uploaded else ""
        sdist_hash = f', hash = "sha256:s{digest}"' if digest else ""
        wheel_hash = f', hash = "sha256:{digest}"' if digest else ""
        lines += [
            "[[package]]", f'name = "{name}"', f'version = "{version}"',
            f'sdist = {{ url = "https://x/{name}-{version}.tar.gz"{sdist_hash}, size = 1{extra} }}',
            f'wheels = [{{ url = "https://x/{name}-{version}.whl"{wheel_hash}, size = 1{extra} }}]', "",
        ]
    return "\n".join(lines).encode()


def test_the_age_rule(far_from_utc):
    now = 2_000_000_000.0
    day = updater.MIN_AGE_S

    def stamp(ago: float) -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now - ago)) + ".000Z"

    old = lock_with_files(("yt-dlp", "1", "a", stamp(30 * day)))
    assert updater._young_files(old, old, now) == ({}, set())  # nothing new
    new = lock_with_files(("yt-dlp", "2", "b", stamp(day)))
    assert updater._young_files(old, new, now) == ({}, set())  # exactly a day: old enough
    new = lock_with_files(("yt-dlp", "2", "b", stamp(day - 1)))
    assert updater._young_files(old, new, now) == ({"yt-dlp 2": day - 1}, set())
    new = lock_with_files(("yt-dlp", "2", "b", stamp(day - 1).removesuffix(".000Z")))  # no zone: UTC, not local time
    assert updater._young_files(old, new, now) == ({"yt-dlp 2": day - 1}, set())
    new = lock_with_files(("yt-dlp", "2", "b", stamp(-3600)))  # in the future: too young
    assert updater._young_files(old, new, now) == ({"yt-dlp 2": -3600}, set())
    new = lock_with_files(("yt-dlp", "1", "a", stamp(30 * day)), ("helper", "1", "c", None))
    assert updater._young_files(old, new, now) == ({}, {"helper 1"})
    new = lock_with_files(("helper", "1", "c", "yesterday"))  # there, but unreadable: not taken
    assert updater._young_files(old, new, now) == ({"helper 1": None}, set())
    new = lock_with_files(("helper", "1", "c", "yesterday"), ("helper", "1", "f", stamp(10)))
    assert updater._young_files(old, new, now) == ({"helper 1": None}, set())  # stays unreadable
    new = lock_with_files(("helper", "1", "c", stamp(10)), ("helper", "1", "f", "yesterday"))
    assert updater._young_files(old, new, now) == ({"helper 1": None}, set())
    plain = lock_with_files(("yt-dlp", "1", None, stamp(30 * day)))  # an index without hashes
    assert updater._young_files(plain, plain, now) == ({}, set())  # same files, known by URL
    assert updater._young_files(plain, lock_with_files(("yt-dlp", "2", None, stamp(10))), now) == ({"yt-dlp 2": 10}, set())
    assert updater._young_files(plain, lock_with_files(("yt-dlp", "2", None, None)), now) == ({}, {"yt-dlp 2"})
    young, unknown = updater._young_files(b"", lock_with_files(("a", "1", "d", stamp(10)), ("b", "1", "e", stamp(20))), now)
    assert young == {"a 1": 10, "b 1": 20} and unknown == set()
    assert updater._wait_note({"a 1": 7199, "b 1": -5}) == (
        "a 1 (1 h old), b 1 (upload time in the future); an update takes only files at least 24 h old"
    )
    assert updater._wait_note({"c 1": None}) == "c 1 (upload time unreadable); an update takes only files at least 24 h old"


@settings(max_examples=500, deadline=None)
@given(st.floats(min_value=0, max_value=updater.MIN_AGE_S, exclude_max=True))
def test_the_wait_note_shows_the_hours_that_have_passed(seconds):
    """A file 23.9 h old is shown as 23 h, never as the 24 h the rule waits for."""
    shown = re.fullmatch(r"x 1 \((\d+) h old\); .*", updater._wait_note({"x 1": seconds}))
    assert shown, updater._wait_note({"x 1": seconds})
    hours = int(shown.group(1))
    assert hours * 3600 <= seconds < (hours + 1) * 3600 and hours < updater.MIN_AGE_S // 3600


def test_the_wait_note_for_a_file_just_under_a_day():
    assert updater._wait_note({"yt-dlp 2": updater.MIN_AGE_S - 360}).startswith("yt-dlp 2 (23 h old);")


def toml_lock(uploaded: str) -> bytes:
    """A uv.lock whose yt-dlp 2 wheel has this upload-time entry, written as it is (no quotes)."""
    return (
        '[[package]]\nname = "yt-dlp"\nversion = "2"\n'
        f'wheels = [{{ url = "https://x/yt_dlp-2.whl", hash = "sha256:b", size = 1, upload-time = {uploaded} }}]\n'
    ).encode()


def test_upload_times_written_as_toml_dates_are_read(far_from_utc):
    """uv writes upload-time as a string; written without quotes it is a TOML date-time, which tomllib
    already hands over as a datetime. That is a time too (a date alone is not)."""
    now = datetime(2026, 12, 8, 12, tzinfo=timezone.utc).timestamp()
    old = lock_with_files(("yt-dlp", "1", "a", "2026-11-01T00:00:00Z"))
    assert updater._young_files(old, toml_lock("2026-12-01T00:00:00Z"), now) == ({}, set())
    assert updater._young_files(old, toml_lock("2026-12-08T10:00:00Z"), now) == ({"yt-dlp 2": 7200}, set())
    assert updater._young_files(old, toml_lock("2026-12-08T12:00:00+02:00"), now) == ({"yt-dlp 2": 7200}, set())
    assert updater._young_files(old, toml_lock("2026-12-08T10:00:00"), now) == ({"yt-dlp 2": 7200}, set())  # no zone: UTC
    for unreadable in ("2026-12-01", "10:00:00", "1765000000", "true", "[]"):
        assert updater._young_files(old, toml_lock(unreadable), now) == ({"yt-dlp 2": None}, set()), unreadable


def test_a_check_with_a_toml_date_upload_time_waits(tmp_path, monkeypatch):
    """Such a lock makes the check wait for the day, as with a string; it does not fail."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "1"\n', encoding="utf-8")
    (tmp_path / "uv.lock").write_bytes(lock_with_files(("yt-dlp", "1", "a", "2026-11-01T00:00:00Z")))
    young = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 2 * 3600))

    def fake_uv(uv, args, env, timeout_s):
        assert args[0] == "lock", args  # the check stops before it syncs
        (Path(args[args.index("--directory") + 1]) / "uv.lock").write_bytes(toml_lock(young))
        return 0, ""

    monkeypatch.setattr(updater, "_uv", lambda: "uv")
    monkeypatch.setattr(updater, "_run", fake_uv)
    assert updater.check(tmp_path) == "waiting"
    status = json.loads((tmp_path / updater.STATE / "check.json").read_text(encoding="utf-8"))
    assert status["detail"].startswith("yt-dlp 2 (2 h old);"), status


# Lifetime -------------------------------------------------------------------------------------


# A server that runs the update checks as the launcher does, at once, and writes each check's PID.
SERVER_WITH_CHECKS = """import sys, threading, time
from pathlib import Path
from reel_lens import updater

spawn = updater._spawn_check

class Recorded:  # the check process; the server's wait() also writes its exit code next to the PID

    def __init__(self, proc):
        self.proc = proc

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return self.proc.__exit__(*exc)

    def wait(self):
        code = self.proc.wait()
        Path(sys.argv[2] + ".code").write_text(str(code))
        return code

def recorded(folder):
    proc = spawn(folder)
    Path(sys.argv[2]).write_text(str(proc.pid))
    return Recorded(proc)

updater._spawn_check = recorded
updater.FIRST_CHECK_DELAY_S = 0
threading.Thread(target=updater._keep_checking, args=(Path(sys.argv[1]),), daemon=True).start()
time.sleep(600)
"""


def processes() -> list[tuple[int, int, int]]:
    """(pid, parent pid, creation time) of every process, from one listing (one PowerShell call on
    Windows, which takes seconds). Creation times are only compared with each other; on Linux and
    macOS they are all 0, because there a process whose parent ends gets a living parent."""
    if os.name == "nt":
        script = (
            "Get-CimInstance Win32_Process | ForEach-Object "
            '{ "$($_.ProcessId) $($_.ParentProcessId) $($_.CreationDate.ToFileTimeUtc())" }'
        )
        out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True).stdout
    else:
        out = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True).stdout
    rows = []
    for line in out.splitlines():
        fields = line.split()
        if len(fields) in (2, 3) and all(field.isdigit() for field in fields):
            rows.append((int(fields[0]), int(fields[1]), int(fields[2]) if len(fields) == 3 else 0))
    return rows


def descendants(rows: list[tuple[int, int, int]], pid: int) -> list[int]:
    """pid and every process below it. A process counts as a child only if it started no earlier
    than its listed parent: Windows keeps the ID of a parent that ended, and a new process can get
    that ID (a CI run listed csrss.exe and winlogon.exe from the boot under the check's conhost.exe,
    which had got the ID of their parent)."""
    started = {child: created for child, _, created in rows}
    below: dict[int, list[int]] = {}
    for child, parent, created in rows:
        if parent in started and created >= started[parent]:
            below.setdefault(parent, []).append(child)
    tree, todo = [], [pid]
    while todo:
        tree.append(todo.pop())
        todo += [child for child in below.get(tree[-1], []) if child not in tree]
    return tree


def process_tree(pid: int) -> list[int]:
    return descendants(processes(), pid)


def alive(pid: int) -> bool:
    """True while the process runs (a zombie that waits for its parent to reap it has ended).

    On Windows a process has ended when a wait on it returns. Its exit code is there earlier, while the system still
    closes its files, and its file locks hold until then: 0.3 to 0.5 ms longer on GitHub's Windows machines, 61 to 97 ms
    beside eight busy processes and 329 ms at most. A wait never returned before the lock was free (5,100 rounds).
    """
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(handle, 0) != 0  # WAIT_OBJECT_0: it has ended
        finally:
            kernel32.CloseHandle(handle)
    stat = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(stat) and not stat.startswith("Z")


# Holds a file lock as reel_lens.locks does, until it is killed.
LOCK_HOLDER = """import os, sys, time
from reel_lens.locks import _try_lock

assert _try_lock(os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o644))
print(os.getpid(), flush=True)  # in a Windows venv python.exe only starts the real one
time.sleep(600)
"""


def test_a_process_that_ended_has_given_back_its_file_lock(tmp_path):
    """The lifetime test below needs that: once every process of a killed check has ended, the next check must get its lock
    at the first try. alive() took the exit code for the end on Windows, and that test failed there in 3 of about 1,100
    CI jobs with `assert 'busy' == 'ready'`. Without a pause between two looks, as here, it was wrong in 4,800 of 4,800
    rounds."""
    for n in range(5):
        path = tmp_path / f"{n}.lock"
        with subprocess.Popen([sys.executable, "-I", "-c", LOCK_HOLDER, str(path)], stdout=subprocess.PIPE) as holder:
            try:
                pid = int(holder.stdout.readline())
                fd = os.open(path, os.O_RDWR)
                try:
                    assert not locks._try_lock(fd), "the holder has the lock"
                    os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))  # on Windows any signal ends it like a kill
                    deadline = time.monotonic() + WAIT_S
                    while alive(pid):
                        assert time.monotonic() < deadline, "the killed holder still runs"
                    assert locks._try_lock(fd), f"round {n + 1}: the holder has ended, and its lock still holds"
                    locks._unlock(fd)
                finally:
                    os.close(fd)
            finally:
                holder.kill()


def test_the_process_tree_leaves_out_processes_older_than_their_listed_parent():
    """The listing of a Windows CI run (probe of 2026-12-09, Python 3.13): the check's conhost.exe
    had the ID of the process that started csrss.exe and winlogon.exe at boot, so the tree held
    them and winlogon's children, which never end, and the lifetime test failed in 1 of 200 runs."""
    check, conhost, uv, uv_conhost = 8340, 8068, 8896, 3552
    rows = [
        (1160, 900, 134412548320000000),  # the server
        (check, 1160, 134412548329271370),
        (conhost, check, 134412548329295300),
        (uv, check, 134412548329936640),
        (uv_conhost, uv, 134412548329963440),
        (8084, conhost, 134412546627880260),  # csrss.exe, from the boot
        (8132, conhost, 134412546627965790),  # winlogon.exe, from the boot
        (7220, 8132, 134412546628408420),  # dwm.exe, a real child of winlogon.exe
        (8180, 8132, 134412546628280100),  # fontdrvhost.exe, as well
    ]
    assert sorted(descendants(rows, check)) == sorted([check, conhost, uv, uv_conhost])
    assert sorted(descendants(rows, 8132)) == [7220, 8132, 8180]
    # a child that started in the same tick as its parent is its child
    assert descendants([(1, 0, 5), (2, 1, 5)], 1) == [1, 2]
    # without creation times (Linux, macOS) every listed child counts
    assert sorted(descendants([(1, 0, 0), (2, 1, 0), (3, 2, 0)], 1)) == [1, 2, 3]
    # a parent missing from the listing has ended: nothing counts as its child
    assert descendants([(2, 1, 9)], 1) == [1]
    # IDs that name each other, started in the same tick, are listed once
    assert descendants([(1, 2, 5), (2, 1, 5)], 1) == [1, 2]


def test_a_check_ends_with_the_server_that_started_it(world):
    """However the server ends (Claude Desktop quit, a crash, a kill), no process of the extension
    stays behind: the check notices its stdin pipe close and stops uv too."""
    world.install()
    world.index.publish(NEW)
    world.index.hold("/simple/yt-dlp/")
    pidfile = world.tmp / "check.pid"
    server = subprocess.Popen(
        [sys.executable, "-I", "-c", SERVER_WITH_CHECKS, str(world.ext), str(pidfile)],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, "UV_HTTP_TIMEOUT": str(10 * WAIT_S)},  # uv keeps waiting on the held page
    )
    log = world.state / "update.log"
    try:
        def seen() -> str:
            return log.read_text(encoding="utf-8") if log.exists() else "(no update.log)"

        until(lambda: world.index.held("/simple/yt-dlp/") and pidfile.exists(), "uv to ask the index", detail=seen)
        check = int(pidfile.read_text())
        until(lambda: len(process_tree(check)) > 1, "uv to run under the check", detail=seen)
        tree = process_tree(check)
        assert all(alive(pid) for pid in tree), log.read_text(encoding="utf-8")
        server.kill()  # not its children
        out, _ = server.communicate(timeout=WAIT_S)
        assert out == b""
        until(lambda: not any(alive(pid) for pid in tree), "the check and uv to end", 10, lambda: f"{tree} {seen()}")
    finally:
        if server.poll() is None:
            server.kill()
        world.index.release()
    assert "update check stopped: the server ended" in log.read_text(encoding="utf-8")
    assert world.locked()["yt-dlp"] == OLD and not (world.state / "next.lock").exists()
    world.index.holds.clear()
    assert updater.check(world.ext) == "ready"  # the next check clears the copy and works
    assert list(world.state.glob("work-*")) == []


def test_a_check_the_server_started_finishes_while_the_server_runs(world):
    """The check as the server starts it (--until-stdin-closes, its stdin a pipe the server holds)
    runs to the end while the server lives, on every OS: it must not take a pipe that is still
    open for a server that ended."""
    world.install()
    world.index.publish(NEW)
    pidfile = world.tmp / "check.pid"
    server = subprocess.Popen(
        [sys.executable, "-I", "-c", SERVER_WITH_CHECKS, str(world.ext), str(pidfile)],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    log = world.state / "update.log"

    def seen() -> str:
        return log.read_text(encoding="utf-8") if log.exists() else "(no update.log)"

    code = pidfile.with_name(pidfile.name + ".code")
    try:
        # the server's own wait() for the check, not only the check's end: killed earlier, the server
        # could never say that the check failed
        until(code.exists, "the server to see the check end", detail=seen)
        assert server.poll() is None, "the server runs"
    finally:
        server.kill()
        out, err = server.communicate(timeout=WAIT_S)
    assert out == b""
    status = json.loads((world.state / "check.json").read_text(encoding="utf-8"))
    assert status["result"] == "ready", seen()
    assert "stopped" not in seen() and (world.state / "next.lock").exists()
    assert code.read_text() == "0", f"exit code {code.read_text()}: {seen()}"  # it ended cleanly
    assert "Fatal Python error" not in seen() and b"exit code" not in err, seen()
    assert world.locked()["yt-dlp"] == OLD  # only the next start takes it


def test_a_uv_that_hangs_is_given_up_on_even_when_its_child_keeps_stderr_open(tmp_path):
    """The time limit holds although a process uv started (a build backend, a wrapper script as UV)
    keeps uv's stderr open after uv was killed."""
    pidfile = tmp_path / "child.pid"
    fake_uv = (
        "import subprocess, sys, time; "
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], stderr=sys.stderr); "
        "open(sys.argv[1], 'w').write(str(child.pid)); time.sleep(60)"
    )
    started = time.monotonic()
    try:
        result = updater._run(sys.executable, ["-c", fake_uv, str(pidfile)], dict(os.environ), 5)
        took = time.monotonic() - started
        assert pidfile.exists(), "the child of uv started"
    finally:
        if pidfile.exists() and pidfile.read_text():
            os.kill(int(pidfile.read_text()), signal.SIGTERM)
    assert result == (None, "no answer within 5 s")
    assert took < 20  # it was 60 s, the life of the child


def test_a_start_holds_the_start_lock_shorter_than_another_start_waits(tmp_path, monkeypatch, capsys):
    """Worst case: an earlier swap was killed halfway and every sync hangs until its timeout. The
    second instance must still be waiting when the first one lets go, or it would import the
    server while yt-dlp changes under it."""
    state = tmp_path / updater.STATE
    state.mkdir()
    lock = b'[[package]]\nname = "yt-dlp"\nversion = "1"\n'
    (tmp_path / "uv.lock").write_bytes(lock)
    (state / "previous.lock").write_bytes(lock)
    (state / "next.lock").write_bytes(lock.replace(b'"1"', b'"2"'))
    timeouts = []
    monkeypatch.setenv("UV", sys.executable)
    monkeypatch.setattr(updater, "_run", lambda uv, args, env, timeout_s: timeouts.append(timeout_s) or (None, "no answer"))
    updater._take(tmp_path, state)
    assert len(timeouts) == 4 and sum(timeouts) < updater.START_WAIT_S
    assert (tmp_path / "uv.lock").read_bytes() == lock and not (state / "previous.lock").exists()
    assert capsys.readouterr().err.count("going back failed too") == 2


def test_the_launcher_starts_a_reel_lens_without_the_updater(world):
    """An extension packed from main before the release that brings the updater pins the previous
    reel-lens, which has no updater; the server starts anyway."""
    world.install()
    (world.package / "reel_lens" / "updater.py").unlink()
    code, out, err = world.start()
    assert (code, out) == (0, b"") and f"SERVER yt-dlp {OLD}" in err, err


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
    assert status["detail"] == "RuntimeError: boom at http://example.invalid"


def test_uv_runs_without_stdin_stdout_or_window(monkeypatch):
    seen = {}

    class FakePopen:
        returncode = 1

        def __init__(self, args, **kwargs):
            seen.update(kwargs, args=args)

        def communicate(self, timeout=None):
            seen["timeout"] = timeout
            return None, "line 1\n\nhttp://u:p@h/x failed\n"

    monkeypatch.setattr(updater.subprocess, "Popen", FakePopen)
    assert updater._run("uv", ["sync"], {"A": "1"}, 7) == (1, "line 1 | http://h failed")
    assert seen["args"] == ["uv", "sync"] and seen["env"] == {"A": "1"} and seen["timeout"] == 7
    assert seen["stdin"] is subprocess.DEVNULL and seen["stdout"] is subprocess.DEVNULL
    if os.name == "nt":
        assert seen["creationflags"] & subprocess.CREATE_NO_WINDOW
    assert updater._children == set()
    monkeypatch.setattr(updater.subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError(2, "No such file", "uv")))
    assert updater._run("uv", ["sync"], {}, 7)[0] is None
    monkeypatch.setattr(updater, "_stopping", True)  # the check is ending: start nothing new
    assert updater._run("uv", ["sync"], {}, 7) == (None, "stopped")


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
    assert seen["args"] == [sys.executable, "-I", "-m", "reel_lens.updater", "check", str(tmp_path), "--until-stdin-closes"]
    assert seen["stdin"] is subprocess.PIPE and seen["stdout"] is subprocess.DEVNULL
    assert Path(seen["log"]) == state / "update.log"
    assert (state / "update.log").stat().st_size == 0  # too big: started afresh
    if os.name == "nt":
        assert seen["creationflags"] & subprocess.CREATE_NO_WINDOW and seen["creationflags"] & subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        assert seen["start_new_session"] is True


def test_a_running_server_checks_when_a_check_is_due(tmp_path, monkeypatch, capsys):
    class Stop(BaseException):
        pass

    sleeps, spawned, due = [], [], iter([True, False, True, True])
    monkeypatch.setattr(updater, "check_due", lambda state, now: next(due))

    def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 5:
            raise Stop

    class Proc:
        def __init__(self, code):
            self.code = code

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            spawned.append("pipe closed")

        def wait(self):
            spawned.append("waited")
            return self.code

    calls = []

    def spawn(folder):
        calls.append(folder)
        if len(calls) == 2:
            raise OSError("no room")
        spawned.append(folder)
        return Proc(0 if len(calls) == 1 else 3)

    monkeypatch.setattr(updater.time, "sleep", sleep)
    monkeypatch.setattr(updater, "_spawn_check", spawn)
    with pytest.raises(Stop):
        updater._keep_checking(tmp_path)
    assert sleeps == [updater.FIRST_CHECK_DELAY_S] + 4 * [updater.CHECK_POLL_S]
    # the second due check failed to start, the third ended badly; the server ran on
    assert spawned == [tmp_path, "waited", "pipe closed", tmp_path, "waited", "pipe closed"]
    err = capsys.readouterr().err
    assert "update check could not start: no room" in err
    assert err.count("exit code") == 1 and "update check ended with exit code 3; see " in err


def test_start_begins_the_checks_in_a_daemon_thread(tmp_path, monkeypatch):
    started = threading.Event()
    monkeypatch.setattr(updater, "_registered", {})
    monkeypatch.setattr(updater, "_keep_checking", lambda folder: started.set())
    updater.start(tmp_path)
    assert started.wait(5)
    for fd in updater._registered.values():
        os.close(fd)


def test_main_runs_a_check_or_explains_itself(tmp_path, monkeypatch, capsys):
    calls, watching = [], []
    monkeypatch.setattr(updater, "check", lambda folder: calls.append(folder) or "up to date")
    monkeypatch.setattr(updater, "_stop_with_server", lambda: watching.append(True))
    assert updater.main(["check", str(tmp_path)]) == 0 and calls == [tmp_path] and watching == []
    assert updater.main(["check", str(tmp_path), "--until-stdin-closes"]) == 0 and len(calls) == 2
    time.sleep(0.2)
    assert watching == [True]
    for wrong in (["nonsense"], ["check", str(tmp_path), "--other"], ["check"]):
        assert updater.main(wrong) == 2
    assert "usage: python -m reel_lens.updater check <extension folder> [--until-stdin-closes]" in capsys.readouterr().err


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


def test_masking_keeps_only_scheme_and_host_of_urls():
    assert updater._mask("GET https://user:p@ss@host:1/simple failed") == "GET https://host:1 failed"
    assert updater._mask("An index URL (http://127.0.0.1:8/GEHEIM/simple) could") == "An index URL (http://127.0.0.1:8) could"
    assert updater._mask("for url (`https://h/simple/x/?token=GEHEIM`).") == "for url (`https://h`)."
    assert updater._mask("bad http://reel:pa/GEHEIM@h/x and git+https://t@g/r#f") == "bad http://h and git+https://g"
    assert updater._mask("C:\\Users\\x and file:///home/x/y") == "C:\\Users\\x and file://"
    assert updater._mask("mail me at a@b.c, see https://host/x") == "mail me at a@b.c, see https://host"
    assert updater._tail("") == "no message"
