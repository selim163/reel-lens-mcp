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
   and miss the solver version a brand-new yt-dlp needs. A file the new lock brings must have been
   on the index for MIN_AGE_S (its upload time, as uv records it); until then the check waits.
   The check ends with the server that started it (its stdin is a pipe from that server).
2. take, in the launcher before the server imports anything an update can change: when a next.lock
   is waiting and no other instance of the extension is running, swap it in atomically and run
   `uv sync --locked --offline`, which installs from the cache in a fraction of a second (and
   removes nothing in an environment that UV_PROJECT_ENVIRONMENT puts elsewhere, as `uv run`
   does there). If that fails, the old uv.lock comes back. --locked, not --frozen: a next.lock
   made for an older pin of reel-lens (the extension was updated in place since) no longer
   matches pyproject.toml, so uv refuses it instead of installing the old reel-lens again.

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
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import tomllib
from datetime import datetime, timezone
from pathlib import Path

from .locks import LockTimeout, _try_lock, _unlock, file_lock
from .log import log
from .programs import on_path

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
# A second start waits longer than a first one can hold the start lock: four syncs (finish or undo
# a swap an earlier start left halfway, then the swap and its undo), each up to TAKE_TIMEOUT_S.
START_WAIT_S = 4 * TAKE_TIMEOUT_S + 60
# An update takes only files that have been on the index for a day. A compromised release is
# usually found and removed within hours (PyPI's incident report on LiteLLM and Telnyx: 3 h 42 min
# of exposure), and nobody looks at an update before it runs. yt-dlp's stable releases came 12
# days apart (median, 2026), so a day rarely delays one.
MIN_AGE_S = 24 * 3600
LOG_LIMIT_BYTES = 256_000  # update.log starts afresh when it is bigger
LEFTOVER_AGE_S = 600  # .update/.*.tmp older than this was left by a killed write
CLOCK_SLACK_S = 60
WATCH_FLAG = "--until-stdin-closes"

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
# Variables that would make uv ignore the flags given here or work on the wrong environment or
# project (UV_PROJECT wins over --directory: the check would rewrite another project's lock).
# UV_PROJECT_ENVIRONMENT is not one of them: `uv run` puts the environment there as well, so the
# swap at start has to use it too (the check sets its own for its copy).
UV_OVERRIDES = ("VIRTUAL_ENV", "UV_FROZEN", "UV_LOCKED", "UV_NO_SYNC", "UV_PROJECT")
URL = re.compile(r"\b([A-Za-z][A-Za-z0-9+.-]*)://(\S+)")
URL_END = ")]}>'\"`.,;:!?"

# Files of this process in .update/instances/, kept open and locked until the process ends.
_registered: dict[str, int] = {}
# uv processes of this check, so that the check can end them when its server ends.
_children: set[subprocess.Popen] = set()
_children_lock = threading.Lock()
_stopping = False


def _uv() -> str | None:
    """The uv that started us (`uv run` sets UV for its child), else the one on PATH."""
    uv = os.environ.get("UV")
    if uv and os.path.isfile(uv):
        return uv
    return on_path("uv")


def _mask(text: str) -> str:
    """Shorten every URL to scheme and host. uv's messages name the index URL, and an index can
    carry a token as user or password, in the path (Cloudsmith: dl.cloudsmith.io/<token>/...) or
    in the query; the log is meant for bug reports."""

    def short(match: re.Match) -> str:
        rest = match.group(2)
        url = rest.rstrip(URL_END)
        host = re.split(r"[/?#\\]", url.rpartition("@")[2], maxsplit=1)[0]  # the last @: a password may hold a /
        return f"{match.group(1)}://{host}{rest[len(url):]}"

    return URL.sub(short, text)


def _tail(text: str, lines: int = 3, width: int = 300) -> str:
    kept = [line.strip() for line in text.splitlines() if line.strip()][-lines:]
    return " | ".join(_mask(line)[:width] for line in kept) or "no message"


def _child_options(detach: bool = False) -> dict:
    if os.name == "nt":
        return {"creationflags": NO_WINDOW | (NEW_GROUP if detach else 0)}
    return {"start_new_session": True} if detach else {}


def _run(uv: str, args: list[str], env: dict[str, str], timeout_s: float) -> tuple[int | None, str]:
    """Run uv without stdin and stdout; returns its exit code (None if it never finished) and the
    end of its stderr, with URLs cut to scheme and host."""
    with _children_lock:
        if _stopping:
            return None, "stopped"
        try:
            proc = subprocess.Popen(
                [uv, *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                env=env,
                text=True,
                encoding="utf-8",
                errors="replace",
                **_child_options(),
            )
        except OSError as exc:
            return None, _mask(str(exc))[:300]
        _children.add(proc)
    try:
        try:
            _, err = proc.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            proc.kill()
            # wait(), not communicate(): a process uv started may keep stderr open, and reading to
            # its end would wait for that one too. On Windows a reader thread of communicate() may
            # still use the pipe (it ends with it), so only POSIX closes it here.
            proc.wait()
            if os.name != "nt":
                proc.stderr.close()
            return None, f"no answer within {timeout_s:g} s"
    finally:
        with _children_lock:
            _children.discard(proc)
    return proc.returncode, _tail(err or "")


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


def _files(lock: bytes) -> dict[str, tuple[str, object]]:
    """File -> ("name version", its upload-time entry or None) for every file a uv.lock names; a
    file is known by its hash, or by its URL where the index gave no hash."""
    try:
        packages = tomllib.loads(lock.decode("utf-8")).get("package", [])
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        return {}
    files = {}
    for package in packages if isinstance(packages, list) else []:
        if not isinstance(package, dict):
            continue
        name = f"{package.get('name')} {package.get('version', '')}".strip()
        wheels = package.get("wheels")
        for dist in [package.get("sdist"), *(wheels if isinstance(wheels, list) else [])]:
            if isinstance(dist, dict):
                key = next((dist[k] for k in ("hash", "url", "path") if isinstance(dist.get(k), str)), None)
                if key is not None:
                    files[key] = (name, dist.get("upload-time"))
    return files


def _upload_time(value: object) -> datetime | None:
    """The time in an upload-time entry, or None. uv writes it as a string; written without quotes
    it is a TOML date-time, which tomllib already turns into a datetime (a date alone is no time)."""
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _young_files(current: bytes, new: bytes, now: float) -> tuple[dict[str, float | None], set[str]]:
    """The packages whose files the new lock adds: those younger than MIN_AGE_S (with the age of
    their youngest file, in seconds; an upload time in the future counts as young, and one that is
    there but no time as young of unknown age, None) and those with a file that has no upload time
    (an index without PEP 700, as some mirrors are)."""
    known = _files(current)
    young: dict[str, float | None] = {}
    unknown: set[str] = set()
    for key, (name, uploaded) in _files(new).items():
        if key in known:
            continue
        if uploaded is None:
            unknown.add(name)
            continue
        when = _upload_time(uploaded)
        if when is None:  # there, but not a time we can read: not taken
            young[name] = None
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        age = now - when.timestamp()
        if age < MIN_AGE_S and young.get(name, math.inf) is not None:
            young[name] = min(age, young.get(name, math.inf))
    return young, unknown


def _wait_note(young: dict[str, float | None]) -> str:
    def age(seconds: float | None) -> str:
        if seconds is None:
            return "upload time unreadable"
        if seconds < 0:
            return "upload time in the future"
        return f"{int(seconds // 3600)} h old"  # whole hours passed: 23.9 h is 23, never the 24 it waits for

    ages = ", ".join(f"{name} ({age(seconds)})" for name, seconds in sorted(young.items()))
    return f"{ages}; an update takes only files at least {MIN_AGE_S // 3600} h old"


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
    """One background check; returns busy, not due, up to date, waiting, ready or failed."""
    state = folder / STATE
    state.mkdir(exist_ok=True)
    try:
        with file_lock(state / "check.lock", 0, "an update check", without_file_locks=False):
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


def _clear_leftovers(state: Path) -> None:
    """Remove what killed processes left in .update/, before anything else can stop the check."""
    for stale in state.glob("work-*"):  # left by a check that was killed (this one holds check.lock)
        shutil.rmtree(stale, ignore_errors=True)
    for part in state.glob(".*.tmp"):  # left by a write that was killed; a fresh one may be in use
        try:
            if time.time() - part.stat().st_mtime > LEFTOVER_AGE_S:
                part.unlink()
        except OSError:
            pass


def _check(folder: Path, state: Path) -> tuple[str, str]:
    _clear_leftovers(state)
    uv = _uv()
    if uv is None:
        return "failed", "uv not found"
    try:
        current = (folder / "uv.lock").read_bytes()
    except FileNotFoundError:
        return "failed", "no uv.lock yet"
    old = _versions(current)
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
        young, unknown = _young_files(current, new, time.time())
        if young:  # a next.lock an earlier check prepared stays
            return "waiting", _wait_note(young)
        keep = [name for name, version in versions.items() if old.get(name) == version]
        args = ["sync", "--locked", "--directory", str(work)]
        for name in keep:
            args += ["--no-install-package", name]
        code, message = _run(uv, args, env, DOWNLOAD_TIMEOUT_S)
        if code != 0:
            return "failed", f"uv sync: {message}"
        _write_atomic(state / "next.lock", new)
        note = f"; no upload time for {', '.join(sorted(unknown))}" if unknown else ""
        return "ready", _describe(old, versions) + note
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _spawn_check(folder: Path) -> subprocess.Popen:
    """Start check() in its own process, its messages going to .update/update.log. Its stdin is a
    pipe from this process that nothing writes to: the OS closes it when this process ends,
    however it ends, and the check then stops (see _stop_with_server)."""
    state = folder / STATE
    logfile = state / "update.log"
    try:
        mode = "w" if logfile.stat().st_size > LOG_LIMIT_BYTES else "a"
    except OSError:
        mode = "a"
    with open(logfile, mode, encoding="utf-8") as err:
        return subprocess.Popen(
            [sys.executable, "-I", "-m", "reel_lens.updater", "check", str(folder), WATCH_FLAG],
            stdin=subprocess.PIPE,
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
                with _spawn_check(folder) as proc:  # closes the pipe when the check is done
                    code = proc.wait()
                if code:
                    log(f"update check ended with exit code {code}; see {folder / STATE / 'update.log'}")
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
        what = "the start of another extension instance"
        with file_lock(state / "start.lock", START_WAIT_S, what, without_file_locks=False):
            _register(state)
            if _alone(state):
                _take(folder, state)
    except LockTimeout:
        _register(state)
        log("another start held the start lock too long; no yt-dlp update this time")


def _register(state: Path) -> None:
    name = f"{os.getpid()}-{secrets.token_hex(4)}.lock"
    fd = os.open(state / "instances" / name, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        if not _try_lock(fd):  # a fresh name nobody else knows: should never happen
            raise OSError(f"could not lock {name}")
    except OSError:  # also on a drive without file locks: then no update, as nobody can tell who else runs
        os.close(fd)
        raise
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
    if env.get("UV_PROJECT_ENVIRONMENT"):
        # uv uses that environment for `uv run` too (the variable is passed on for that reason),
        # and it may be shared with other work. `uv run` never removes packages, `uv sync` does
        # unless told otherwise, so the swap only adds and changes there. In the extension's own
        # .venv it stays exact, so that going back also removes what a failed update added.
        sync.append("--inexact")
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


def _stop_with_server() -> None:
    """Thread in a check process that a server started: when the server ends, its end of the stdin
    pipe closes, and this ends uv and the check at once, so no process of the extension outlives
    the server. The copy it leaves is cleared by the next check."""
    global _stopping
    try:
        stdin = sys.stdin.fileno()
        # os.read, not sys.stdin.buffer: a buffered read holds a lock that the interpreter takes
        # when it exits, so every check that finished would end with a fatal error (an abort).
        while os.read(stdin, 4096):
            pass
    except (OSError, ValueError, AttributeError):
        pass
    with _children_lock:
        _stopping = True
        for child in _children:
            try:
                child.kill()
            except OSError:
                pass
        log(f"{time.strftime('%Y-%m-%d %H:%M:%S')} update check stopped: the server ended", "reel-lens update")
        os._exit(0)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) not in (2, 3) or args[0] != "check" or args[2:] not in ([], [WATCH_FLAG]):
        log(f"usage: python -m reel_lens.updater check <extension folder> [{WATCH_FLAG}]")
        return 2
    if args[2:]:
        threading.Thread(target=_stop_with_server, name="reel-lens-update-watch", daemon=True).start()
    check(Path(args[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
