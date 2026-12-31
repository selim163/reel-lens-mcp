"""The large parts of reel-lens (yt-dlp, PyAV, Whisper, ffmpeg, the MCP package): whether they are here, and fetching them.

`uvx reel-lens-mcp` installs reel-lens alone, which needs nothing but Python. All the rest, about 215 MB, belongs to the
extra `full`, and the first start asks the uv that started reel-lens for it. So it comes the way everything came before:
the same uv with the same settings (UV_* variables, uv.toml) picks the versions and takes them from the same index. Only
options typed after `uvx` don't hold for the second time. The version of reel-lens itself is always that of the one that
asks. After `pip install reel-lens-mcp`, which brought everything before, pip adds the parts where it put reel-lens, and
only pip: uv doesn't know what the user told pip, such as another index or that every file needs a known hash.

uv runs in a process of its own (load) that outlives the server: apps give up on a server, or are closed, before a slow
line is done, and uv begins again with every file that was not complete. Only one such process works at a time, because
Claude Desktop starts every server twice and uv would download everything twice as well. What uv says goes to a file, in
which every server can read how far it is. Where uv is told to keep nothing, it keeps the parts in reel-lens's folder.

Standard library only.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable
from contextlib import nullcontext, suppress
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError, distribution, version
from importlib.util import find_spec
from pathlib import Path

from . import PYTHON
from .locks import LockTimeout, file_lock
from .programs import find_program

PACKAGE = "reel-lens-mcp"
EXTRA = "full"
BY_HAND = (
    f'Install "{PACKAGE}[{EXTRA}]" instead, the way reel-lens was installed and with the same options, for example: '
    f'pip install "{PACKAGE}[{EXTRA}]"'
)
FROM_SOURCE = f'this reel-lens runs from its source code. Install its parts in that folder: pip install -e ".[{EXTRA}]"'
KEEPS_NOTHING = (
    "uv is told to keep nothing it downloads (no-cache in its settings), and this uv can't make an exception. Update uv, "
    f'or start reel-lens with all its parts: uvx --python={PYTHON} --from "{PACKAGE}[{EXTRA}]" {PACKAGE}'
)
FOLDER = "setup"  # in the cache
KEPT = "uv"  # in that folder, where uv has no cache of its own
SAID = "uv.log"  # when uv began the last time, and what it said
BUSY = "busy.lock"
MOST_S = 3600.0  # 215 MB take half an hour at 1 Mbit/s
LOOK_S = 0.1
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
# Runs in the environment uv has made: which Python that is. -I: nothing from the working folder.
WHERE = ["python", "-I", "-X", "utf8", "-c", "import sys; print(end=sys.executable)"]
LOAD = "from reel_lens.parts import load; load()"
_BEGUN = re.compile(r"^Downloading (\S+) .*?\(([\d.]+)([KMG])iB\)$", re.M)
_DONE = re.compile(r"^ ?Downloaded (\S+)", re.M)
# Where pip names an address without its host, which `_mask` of the updater needs.
_PATH = re.compile(r"((?:after connection broken by .*|with url): )/\S*")
_MB = {"K": 1024 / 1e6, "M": 1024**2 / 1e6, "G": 1024**3 / 1e6}


def here() -> bool:
    """Whether everything the server needs is installed next to this file, in versions it works with: with
    `reel-lens-mcp[full]`, in the Claude Desktop extension and in a checkout."""
    if find_spec("mcp") is None or find_spec("packaging") is None:
        return False
    from packaging.requirements import Requirement

    try:
        needs = [Requirement(text) for text in distribution(PACKAGE).requires or []]
        for need in needs:
            if need.marker is None or need.marker.evaluate({"extra": EXTRA}):
                if not need.specifier.contains(version(need.name), prereleases=True):
                    return False
    except PackageNotFoundError as exc:
        return exc.name == PACKAGE  # only the folder src/ is on the path: whoever does that has taken care of the rest
    return True


def source() -> str | None:
    """This very reel-lens with all its parts, as a requirement for uv. None where uv can't fetch it again."""
    try:
        installed = distribution(PACKAGE)
    except PackageNotFoundError:
        return None
    name = f"{PACKAGE}[{EXTRA}]"
    origin = json.loads(installed.read_text("direct_url.json") or "{}")  # PEP 610: not from an index
    if not origin:
        return f"{name}=={installed.version}"
    if vcs := origin.get("vcs_info"):
        return f"{name} @ {vcs['vcs']}+{origin['url']}@{vcs['commit_id']}"
    return None if origin.get("dir_info", {}).get("editable") else f"{name} @ {origin['url']}"


def uv() -> str | None:
    """The uv that started this process (it says so since 0.6.0), or the one on this computer."""
    given = os.environ.get("UV", "")
    return given if os.path.isabs(given) and os.path.isfile(given) else find_program("uv")


def pip() -> list[str] | None:
    """The pip that installed this reel-lens, also with pipx. Empty where it is not in this environment (any more), None
    where another program installed it."""
    with suppress(PackageNotFoundError):
        if (distribution(PACKAGE).read_text("INSTALLER") or "").strip() == "pip":
            return [sys.executable, "-P", "-m", "pip"] if find_spec("pip") else []  # -P: nothing from the working folder
    return None


def _writable(folder: str) -> bool:
    """Whether this user can put files there, found out by doing it: on Windows the rights of a folder don't tell."""
    if not os.path.isabs(folder):  # "~/..." of a user without a home
        return False
    while not os.path.exists(folder) and folder != os.path.dirname(folder):
        folder = os.path.dirname(folder)
    trial = Path(folder, f"reel-lens-{os.urandom(8).hex()}")
    try:
        trial.touch(exist_ok=False)
        trial.unlink()
    except OSError:
        return False
    return True


def _locked() -> str | None:
    """The folder pip would add the parts to and may not. pip itself finds that out only after it has downloaded all of
    them, each time anew where it has no cache. Like pip, this takes the user's own folder for the second choice."""
    import site
    import sysconfig

    folders = sorted({sysconfig.get_path("purelib"), sysconfig.get_path("platlib")})
    locked = next((folder for folder in folders if not _writable(folder)), None)
    return None if locked and site.ENABLE_USER_SITE and _writable(site.getusersitepackages()) else locked


def flags() -> int:
    """No console window for a server an app started; at a terminal its own window stays in use."""
    return 0 if sys.stderr is not None and sys.stderr.isatty() else NO_WINDOW


def _pythons() -> list[str]:
    """The Python this runs in, so that uv needs no other, and the one the guides name: what uvx takes by itself where
    nobody names one can be too new for some part."""
    base = getattr(sys, "_base_executable", None) or sys.executable
    return [base] if sys.version_info[:2] == tuple(map(int, PYTHON.split("."))) else [base, PYTHON]


def _keeps(uv: str, env: dict[str, str] | None = None) -> bool:
    """Whether what uv downloads is still there for the server. With UV_NO_CACHE (common in Docker) or `no-cache` in
    uv.toml it is not: uv then works in a new temporary folder each time and deletes it at the end.

    `uv cache` also reads the uv.toml of the project it is started in, `uv tool run` doesn't. The app may have started us in
    a project of anybody, so `uv cache` gets a folder that is none. Not as its working folder: UV_CONFIG_FILE can be relative."""

    def cache() -> str:
        command = [uv, "cache", "dir", "--project", Path(sys.prefix).anchor]
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, env=env, creationflags=NO_WINDOW, timeout=60)
        return done.stdout.decode("utf-8", "replace").strip()

    try:
        return os.path.isdir(where := cache()) or where == cache()
    except (OSError, subprocess.TimeoutExpired):
        return True  # what is wrong with it, the download will say


def _folder() -> Path | None:
    """Where uv's messages and the lock are. None without a home folder; the server then says what to set."""
    from .config import Settings, _default_cache_dir, cache_folder

    try:
        return cache_folder(Settings(cache_dir=_default_cache_dir()), FOLDER)
    except (OSError, ValueError):
        return None


def load() -> None:
    """The process that fetches the parts. It writes as JSON where the Python with all of them is, or why there is none."""
    folder = _folder()
    try:
        with nullcontext() if folder is None else file_lock(folder / BUSY, MOST_S, "the first download"):
            found = _fetch(Path(os.devnull) if folder is None else folder / SAID)
    except (LockTimeout, OSError) as exc:
        found = {"why": str(exc)}
    with suppress(OSError):  # the server that waits for it may have ended; the next one finds everything here
        sys.stdout.write(json.dumps(found))
        sys.stdout.flush()


def _safe(text: str) -> str:
    """The same with every address cut to its host: that of an index can hold a key."""
    from .updater import _mask

    return _mask(_PATH.sub(r"\1/...", text))


def _reason(text: str) -> str:
    """What went wrong, for the user: from the first error on, where uv and pip name it, and its causes below it."""
    from .updater import _tail

    text = _safe(text)
    lines = [line for line in text.splitlines() if line.strip()]
    first = next((number for number, line in enumerate(lines) if line.lower().startswith("error")), None)
    if first is None:
        return _tail(text)
    if first and lines[first - 1].startswith("WARNING"):
        first -= 1  # pip says there that it got no connection, and then only that it found nothing
    return _tail("\n".join(lines[first:first + 6]), 6)


def _fetch(said: Path) -> dict[str, str]:
    """Let pip or uv fetch the parts and say which Python has them."""
    if here():  # by now: somebody has done by hand what the last answer asked for
        return {"python": sys.executable}
    if not said.exists():
        said.touch(0o600)  # the address of an index can hold a key
    said.write_text(f"{time.time()}\n", encoding="utf-8")
    until, why = time.monotonic() + MOST_S, []

    def run(command: list[str], python: str | None = None, env: dict[str, str] | None = None) -> str | None:
        """The Python the command names, or `python`, once it has done its work. Else `why` gets its last words."""
        with said.open("ab") as out:
            before = out.tell()
            try:
                done = subprocess.run(
                    command, stdin=subprocess.DEVNULL, stdout=out if python else subprocess.PIPE, stderr=out, env=env,
                    creationflags=NO_WINDOW, timeout=max(1.0, until - time.monotonic()),
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                why.append(f"{Path(command[0]).name} did not finish: {type(exc).__name__}")
                return None
        path = python or done.stdout.decode("utf-8", "surrogateescape")
        if done.returncode == 0 and os.path.isabs(path) and os.path.isfile(path):  # nothing from the working folder
            return path
        why.append(said.read_bytes()[before:].decode("utf-8", "replace"))
        return None

    wanted, env = source(), None
    if wanted is None:
        return {"why": FROM_SOURCE}
    own = pip()
    if own == []:
        return {"why": f"pip installed reel-lens but is not in the same environment, so it can't add them there. {BY_HAND}"}
    if own:
        if folder := _locked():
            return {"why": f"the user this app runs as may not write to {folder}, so pip can't add them there. {BY_HAND}"}
        if run([*own, "install", "--no-input", "--disable-pip-version-check", wanted], sys.executable):
            return {"python": sys.executable}
        by_hand = BY_HAND
        if "externally-managed-environment" in why[0]:  # as it was for reel-lens itself
            by_hand = BY_HAND.replace("pip install", "pip install --break-system-packages")
        return {"why": f"{_reason(why[0])}\npip could not add them to reel-lens by itself. {by_hand}"}
    if program := uv():
        if not _keeps(program):
            env = {**os.environ, "UV_NO_CACHE": "false", "UV_CACHE_DIR": str(said.with_name(KEPT))}
            if said == Path(os.devnull) or not _keeps(program, env):  # uv 0.11 makes none from uv.toml
                return {"why": KEEPS_NOTHING}
        for python in _pythons():
            command = [program, "tool", "run", f"--python={python}", "--from", wanted, *WHERE]
            if path := run(command, env=env):
                return {"python": path}
            # uv believes for 10 minutes that a package has no newer version than the last time it asked, which a new
            # reel-lens may need. And without a network, what was here the last time does.
            again = "--refresh" if "No solution found" in why[-1] else "--offline"
            if path := run([*command[:3], again, *command[3:]], env=env):
                return {"python": path}
    return {"why": _reason(why[0]) if why else f"neither uv nor pip can be used here. {BY_HAND}"}


@dataclass
class Progress:
    """How far uv is, by what it has said."""

    seconds: float = 0.0
    sizes: dict[str, float] = field(default_factory=dict)  # MB of each file it named; small ones it doesn't
    done: set[str] = field(default_factory=set)

    @property
    def all_mb(self) -> float:
        return sum(self.sizes.values())

    @property
    def here_mb(self) -> float:
        return sum(size for name, size in self.sizes.items() if name in self.done)


def progress(text: str) -> Progress:
    first, _, rest = text.partition("\n")
    try:
        began = float(first)
    except ValueError:
        began = time.time()
    sizes = {name: float(size) * _MB[unit] for name, size, unit in _BEGUN.findall(rest)}
    return Progress(max(0.0, time.time() - began), sizes, set(_DONE.findall(rest)))


def said() -> str:
    """What uv has said so far."""
    folder = _folder()
    try:
        return "" if folder is None else (folder / SAID).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def fetch(tell: Callable[[str], None]) -> tuple[str | None, str]:
    """The Python that has all parts, once they are here, or None and why they are not. `tell` gets what uv says."""
    detached = {"creationflags": NO_WINDOW | NEW_GROUP} if sys.platform == "win32" else {"start_new_session": True}
    began, begun, told = said().partition("\n")[0], False, 0
    # Without the app's stderr, which would stay open as long as this process.
    loader = subprocess.Popen(
        [sys.executable, "-P", "-c", LOAD],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **detached,
    )
    running = True
    while running:
        try:
            loader.wait(LOOK_S)
            running = False
        except subprocess.TimeoutExpired:
            pass
        first, *lines = said().split("\n")
        if first != began:  # uv has begun, or begun again
            began, begun, told = first, True, 0
        if not begun:
            continue  # what it said the last time
        for line in lines[told:-1]:
            if line.strip():
                tell(_safe(line.rstrip()))
        told = max(told, len(lines) - 1)
    try:
        found = json.loads(loader.stdout.read())
    except ValueError:
        found = {"why": f"the download ended with code {loader.returncode}"}
    finally:
        loader.stdout.close()
    return found.get("python"), found.get("why", "")
