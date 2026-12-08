"""Keeps yt-dlp current in the Claude Desktop extension without ever breaking a start.

Claude Desktop starts the extension with `uv run --directory <folder> server/main.py`. On the first
start uv writes <folder>/uv.lock and from then on installs exactly the versions in it, so yt-dlp,
which follows sites that change every few days, would stay at the version of the install day.
This module updates yt-dlp and yt-dlp-ejs (the YouTube solver scripts each yt-dlp release pins) in
two steps, and neither touches what a running server uses:

1. check(), a background process at most every CHECK_EVERY_S: in a fresh copy of the project
   (<folder>/.update/work-*) `uv lock --upgrade-package yt-dlp --refresh-package yt-dlp-ejs`, then
   `uv sync --locked` for the changed packages only, which puts them into uv's cache. Only when both
   work does it store the new lock as .update/next.lock, atomically. The real uv.lock and the
   environment stay as they are, so a check that is killed or loses the network changes nothing.
   Without --refresh-package, uv would read yt-dlp-ejs from its index cache (up to 10 minutes old)
   and miss the solver version a brand-new yt-dlp needs.
2. take, in the launcher before the server imports anything an update can change: when a next.lock
   is waiting and no other instance of the extension is running, swap it in atomically and run
   `uv sync --locked --offline`, which installs from the cache in a fraction of a second. If that
   fails, the old uv.lock comes back. --locked, not --frozen: a next.lock made for an older pin of
   reel-lens (the extension was updated in place since) no longer matches pyproject.toml, so uv
   refuses it instead of installing the old reel-lens again.

Why not swap the lock right away: Claude Desktop runs the extension twice (the chat, and Cowork and
the Code tab), and `uv run` syncs the environment to uv.lock on every start. A new uv.lock would
make the next start of one instance replace yt-dlp under the other while it runs, and a newer
extractor module loaded by an older yt-dlp core fails (measured: 13 of 1746 extractors after a gap
of six months, 141 of 1863 after ten). So each instance holds an OS lock on its own file in
.update/instances/ while it runs, and the swap happens only when every other such file can be
locked, under a start lock that a second, simultaneous start waits for before it imports anything.
A start that is killed halfway through a swap leaves .update/previous.lock behind, and the next
start finishes or undoes the swap under the same rules.

Nothing here writes to stdout (the MCP channel) or lets a child read stdin; on Windows the children
get no console window. Every step is fail-open: whatever goes wrong, the server starts with what it
has. Only the standard library is used, so importing this module loads nothing an update replaces.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path

from .locks import LockTimeout, _try_lock, _unlock, file_lock
from .log import log

PACKAGE = "yt-dlp"
SOLVER = "yt-dlp-ejs"
STATE = ".update"  # inside the extension folder, so it goes when the extension goes

CHECK_EVERY_S = 6 * 3600  # yt-dlp released a stable version every 12 days (median, 2026)
RETRY_AFTER_FAILURE_S = 3600  # offline or PyPI down: try again sooner
FIRST_CHECK_DELAY_S = 60  # let the server answer its first calls before the check uses the network
CHECK_POLL_S = 15 * 60  # how often a running server looks whether a check is due
LOCK_TIMEOUT_S = 300  # `uv lock` in the copy
DOWNLOAD_TIMEOUT_S = 600  # `uv sync` in the copy (downloads the new wheels)
TAKE_TIMEOUT_S = 60  # `uv sync --offline` at start; it installs from the cache
START_WAIT_S = 150  # wait for another start that is taking an update (two syncs at most)
LOG_LIMIT_BYTES = 256_000  # update.log starts afresh when it is bigger
CLOCK_SLACK_S = 60

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
# Variables that would make uv ignore the flags given here or work on the wrong environment.
UV_OVERRIDES = ("VIRTUAL_ENV", "UV_FROZEN", "UV_LOCKED", "UV_NO_SYNC")
URL_USERINFO = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*://)[^/\s]*@")

# Files of this process in .update/instances/, kept open and locked until the process ends.
_registered: dict[str, int] = {}


def _uv() -> str | None:
    """The uv that started us (`uv run` sets UV for its child), else the one on PATH."""
    uv = os.environ.get("UV")
    if uv and os.path.isfile(uv):
        return uv
    return shutil.which("uv")


def _mask(text: str) -> str:
    """Hide user and password in URLs: uv's messages can name an index URL that carries them."""
    return URL_USERINFO.sub(r"\1***@", text)


def _tail(text: str, lines: int = 3, width: int = 300) -> str:
    kept = [line.strip() for line in text.splitlines() if line.strip()][-lines:]
    return " | ".join(_mask(line)[:width] for line in kept) or "no message"


def _child_options(detach: bool = False) -> dict:
    if os.name == "nt":
        return {"creationflags": NO_WINDOW | (NEW_GROUP if detach else 0)}
    return {"start_new_session": True} if detach else {}


def _run(uv: str, args: list[str], env: dict[str, str], timeout_s: float) -> tuple[int | None, str]:
    """Run uv without stdin and stdout; returns its exit code (None if it never finished) and the
    end of its stderr, with URL credentials masked."""
    try:
        done = subprocess.run(
            [uv, *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            env=env,
            timeout=timeout_s,
            text=True,
            encoding="utf-8",
            errors="replace",
            **_child_options(),
        )
    except subprocess.TimeoutExpired:
        return None, f"no answer within {timeout_s:g} s"
    except OSError as exc:
        return None, _mask(str(exc))[:300]
    return done.returncode, _tail(done.stderr or "")


def _env(project_environment: Path | None = None) -> dict[str, str]:
    env = {name: value for name, value in os.environ.items() if name.upper() not in UV_OVERRIDES}
    if project_environment is not None:
        env["UV_PROJECT_ENVIRONMENT"] = str(project_environment)
    return env


def _versions(lock: bytes) -> dict[str, str]:
    """Package name -> version from a uv.lock; ValueError if it is no readable lock."""
    try:
        data = tomllib.loads(lock.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"not a uv.lock: {exc}") from None
    packages = data.get("package")
    if not isinstance(packages, list) or not all(isinstance(p, dict) and isinstance(p.get("name"), str) for p in packages):
        raise ValueError("not a uv.lock: no package list")
    return {p["name"]: str(p.get("version", "")) for p in packages}


def _describe(old: dict[str, str], new: dict[str, str]) -> str:
    changed = [name for name in new if old.get(name) != new[name]]
    parts = [f"{name} {old.get(name) or 'none'} -> {new[name]}" for name in (PACKAGE, SOLVER) if name in changed]
    others = len([name for name in changed if name not in (PACKAGE, SOLVER)]) + len(set(old) - set(new))
    if others:
        parts.append(f"{others} other package{'s' if others > 1 else ''}")
    return ", ".join(parts) or "lock file only"


def _write_atomic(path: Path, data: bytes) -> None:
    """Write data so that path holds either the old or the new bytes, never a part."""
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        with open(tmp, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


# Background check ---------------------------------------------------------------------------


def _read_status(state: Path) -> dict:
    try:
        status = json.loads((state / "check.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return status if isinstance(status, dict) else {}


def _write_status(state: Path, result: str, detail: str) -> None:
    status = {"finished": time.time(), "result": result, "detail": detail}
    _write_atomic(state / "check.json", (json.dumps(status) + "\n").encode("utf-8"))


def check_due(state: Path, now: float) -> bool:
    status = _read_status(state)
    finished = status.get("finished")
    if not isinstance(finished, (int, float)) or finished > now + CLOCK_SLACK_S:
        return True  # never checked, unreadable, or the clock went back
    wait = RETRY_AFTER_FAILURE_S if status.get("result") == "failed" else CHECK_EVERY_S
    return now - finished >= wait


def check(folder: Path) -> str:
    """One background check; returns busy, not due, up to date, ready or failed."""
    state = folder / STATE
    state.mkdir(exist_ok=True)
    try:
        with file_lock(state / "check.lock", 0, "an update check"):
            if not check_due(state, time.time()):
                return "not due"
            try:
                result, detail = _check(folder, state)
            except Exception as exc:  # fail-open: record it and try again later
                result, detail = "failed", _mask(f"{type(exc).__name__}: {exc}")[:300]
            _write_status(state, result, detail)
            log(f"{time.strftime('%Y-%m-%d %H:%M:%S')} update check: {result} ({detail})", "reel-lens update")
            return result
    except LockTimeout:
        return "busy"  # the other instance is checking


def _check(folder: Path, state: Path) -> tuple[str, str]:
    uv = _uv()
    if uv is None:
        return "failed", "uv not found"
    try:
        current = (folder / "uv.lock").read_bytes()
    except FileNotFoundError:
        return "failed", "no uv.lock yet"
    old = _versions(current)
    for stale in state.glob("work-*"):  # left by a check that was killed
        shutil.rmtree(stale, ignore_errors=True)
    work = state / f"work-{secrets.token_hex(3)}"
    work.mkdir()
    try:
        shutil.copyfile(folder / "pyproject.toml", work / "pyproject.toml")
        (work / "uv.lock").write_bytes(current)
        env = _env(project_environment=work / ".venv")
        code, message = _run(
            uv,
            ["lock", "--upgrade-package", PACKAGE, "--refresh-package", SOLVER, "--directory", str(work)],
            env,
            LOCK_TIMEOUT_S,
        )
        if code != 0:
            return "failed", f"uv lock: {message}"
        new = (work / "uv.lock").read_bytes()
        if new == current:
            (state / "next.lock").unlink(missing_ok=True)  # an older one would only go back
            return "up to date", f"{PACKAGE} {old.get(PACKAGE, 'none')}"
        versions = _versions(new)
        keep = [name for name, version in versions.items() if old.get(name) == version]
        args = ["sync", "--locked", "--directory", str(work)]
        for name in keep:
            args += ["--no-install-package", name]
        code, message = _run(uv, args, env, DOWNLOAD_TIMEOUT_S)
        if code != 0:
            return "failed", f"uv sync: {message}"
        _write_atomic(state / "next.lock", new)
        return "ready", _describe(old, versions)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _spawn_check(folder: Path) -> subprocess.Popen:
    """Start check() in its own process, its messages going to .update/update.log."""
    state = folder / STATE
    logfile = state / "update.log"
    try:
        mode = "w" if logfile.stat().st_size > LOG_LIMIT_BYTES else "a"
    except OSError:
        mode = "a"
    with open(logfile, mode, encoding="utf-8") as err:
        return subprocess.Popen(
            [sys.executable, "-I", "-m", "reel_lens.updater", "check", str(folder)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=err,
            close_fds=True,
            **_child_options(detach=True),
        )


def _keep_checking(folder: Path) -> None:
    """Thread in the running server: start a check when one is due, also after days of uptime, so
    that next.lock is ready by the next start."""
    time.sleep(FIRST_CHECK_DELAY_S)
    while True:
        try:
            if check_due(folder / STATE, time.time()):
                _spawn_check(folder).wait()
        except Exception as exc:  # never take the server down
            log(f"update check could not start: {_mask(str(exc))[:300]}")
        time.sleep(CHECK_POLL_S)


# At start -----------------------------------------------------------------------------------


def start(folder: Path, background: bool = True) -> None:
    """Called by the extension's launcher before it imports the server."""
    try:
        _start(folder)
    except Exception as exc:  # fail-open: the server starts with what it has
        log(f"skipped the yt-dlp update step: {_mask(f'{type(exc).__name__}: {exc}')[:300]}")
    if background:
        try:
            threading.Thread(target=_keep_checking, args=(folder,), name="reel-lens-update", daemon=True).start()
        except Exception as exc:
            log(f"update checks are off for this run: {_mask(str(exc))[:300]}")


def _start(folder: Path) -> None:
    state = folder / STATE
    (state / "instances").mkdir(parents=True, exist_ok=True)
    try:
        with file_lock(state / "start.lock", START_WAIT_S, "the start of another extension instance"):
            _register(state)
            if _alone(state):
                _take(folder, state)
    except LockTimeout:
        _register(state)
        log("another start held the start lock too long; no yt-dlp update this time")


def _register(state: Path) -> None:
    name = f"{os.getpid()}-{secrets.token_hex(4)}.lock"
    fd = os.open(state / "instances" / name, os.O_RDWR | os.O_CREAT, 0o644)
    if not _try_lock(fd):  # a fresh name nobody else knows: should never happen
        os.close(fd)
        raise OSError(f"could not lock {name}")
    _registered[name] = fd  # the OS releases the lock when this process ends, however it ends


def _alone(state: Path) -> bool:
    """True if no other instance holds its file in .update/instances/; removes files of ended ones."""
    for path in sorted((state / "instances").iterdir()):
        if path.name in _registered:
            continue
        try:
            fd = os.open(path, os.O_RDWR)
        except FileNotFoundError:
            continue
        except OSError:
            return False  # can't tell, so assume it runs
        try:
            if not _try_lock(fd):
                return False
            _unlock(fd)
        finally:
            os.close(fd)
        try:
            path.unlink()
        except OSError:
            pass
    return True


def _take(folder: Path, state: Path) -> None:
    waiting, previous, lock = state / "next.lock", state / "previous.lock", folder / "uv.lock"
    if not (waiting.exists() or previous.exists()):
        return
    uv = _uv()
    if uv is None:
        log("uv not found; no yt-dlp update this time")
        return
    env = _env()
    sync = ["sync", "--locked", "--offline", "--directory", str(folder)]
    if previous.exists():  # an earlier start was killed during a swap: finish or undo it
        code, message = _run(uv, sync, env, TAKE_TIMEOUT_S)
        if code == 0:
            previous.unlink()
            log("finished a yt-dlp update that an earlier start left halfway")
        else:
            _undo(uv, sync, env, previous, lock, message)
    if not waiting.exists():
        return
    new = waiting.read_bytes()
    current = lock.read_bytes()
    try:
        versions = _versions(new)
    except ValueError as exc:
        waiting.unlink()
        log(f"dropped a prepared update that is {exc}")
        return
    if new == current:
        waiting.unlink()
        return
    _write_atomic(previous, current)
    try:
        os.replace(waiting, lock)
    except OSError:
        previous.unlink(missing_ok=True)  # nothing was swapped
        raise
    code, message = _run(uv, sync, env, TAKE_TIMEOUT_S)
    if code == 0:
        previous.unlink()
        log(f"updated {_describe(_versions(current), versions)}")
        return
    _undo(uv, sync, env, previous, lock, message)


def _undo(uv: str, sync: list[str], env: dict[str, str], previous: Path, lock: Path, why: str) -> None:
    os.replace(previous, lock)
    code, message = _run(uv, sync, env, TAKE_TIMEOUT_S)
    note = "" if code == 0 else f"; going back failed too ({message}), `uv run` repairs it at the next start"
    log(f"kept the installed yt-dlp: the prepared update did not install ({why}){note}")


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0] != "check":
        log("usage: python -m reel_lens.updater check <extension folder>")
        return 2
    check(Path(args[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
