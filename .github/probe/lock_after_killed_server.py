"""Probe (temporary): the red order of events of
tests/test_updater.py::test_a_check_ends_with_the_server_that_started_it, looked for directly.

PROBE_ROUNDS times, in one extension folder, the steps of that test up to the kill of the server
(real uv, held index page, the check started by a server), and then, without the test's 50 ms
pause between looks, one poll after the other asks in this order:

  alive         the test's own condition: alive() is false for every process of the check's tree
  reopened      the same with a wait in place of the exit code: each process is opened by its ID
                again and counts as ended when that fails or a wait on it returns
  code          every such process has an exit code other than STILL_ACTIVE (through a handle
                opened while it ran)
  waited        a wait on every such process returns
  check code, check waited: the same for the check process alone
  free          the check's lock (.update/check.lock) can be taken, with the call the next
                check would make first (reel_lens.locks._try_lock)

"alive, and the lock was not free" in one poll is what made the test red: its next statement but
three is `updater.check(...)`, which answers "busy" when that call fails. Each round also times
the statements the test runs between its last look and that call.

    python -m pytest -q .github/probe/lock_after_killed_server.py   (PROBE_ROUNDS, PROBE_OUT)
"""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))

import test_updater as tu  # noqa: E402

from reel_lens import updater  # noqa: E402
from reel_lens.locks import _try_lock, _unlock  # noqa: E402

LIMIT_S = 20.0
NAMES = ("alive", "reopened", "code", "waited", "check code", "check waited")

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    def open_process(pid: int):
        return kernel32.OpenProcess(0x00100000 | 0x1000, False, pid)  # SYNCHRONIZE, QUERY_LIMITED_INFORMATION

    def has_code(handle) -> bool:
        code = wintypes.DWORD()
        assert kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        return code.value != 259  # STILL_ACTIVE

    def wait_returns(handle) -> bool:
        return kernel32.WaitForSingleObject(handle, 0) == 0  # WAIT_OBJECT_0

    def close(handle) -> None:
        kernel32.CloseHandle(handle)

    def runs(pid: int) -> bool:
        handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(handle)

else:  # only so that the probe can be tried where it was written: no handles, one answer for both

    def open_process(pid: int):
        return pid

    def has_code(pid) -> bool:
        try:
            return Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0] == "Z"
        except OSError:
            return True

    wait_returns = has_code

    def close(pid) -> None:
        pass

    runs = tu.alive


def one(world, n: int) -> dict:
    pidfile = world.tmp / f"check-{n}.pid"
    world.index.requests.clear()
    world.index.hold("/simple/yt-dlp/")
    server = subprocess.Popen(
        [sys.executable, "-I", "-c", tu.SERVER_WITH_CHECKS, str(world.ext), str(pidfile)],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, "UV_HTTP_TIMEOUT": str(10 * tu.WAIT_S)},
    )
    log = world.state / "update.log"
    handles: dict[int, object] = {}
    try:
        tu.until(lambda: world.index.held("/simple/yt-dlp/") and pidfile.exists(), "uv to ask the index")
        check = int(pidfile.read_text())
        tu.until(lambda: len(tu.process_tree(check)) > 1, "uv to run under the check")
        tree = tu.process_tree(check)
        handles = {pid: handle for pid in tree if (handle := open_process(pid))}
        assert check in handles, "the check process can be opened"
        assert all(tu.alive(pid) for pid in tree)
        checks = (
            ("alive", lambda: not any(tu.alive(pid) for pid in tree)),
            ("reopened", lambda: not any(runs(pid) for pid in tree)),
            ("code", lambda: all(has_code(handle) for handle in handles.values())),
            ("waited", lambda: all(wait_returns(handle) for handle in handles.values())),
            ("check code", lambda: has_code(handles[check])),
            ("check waited", lambda: wait_returns(handles[check])),
        )
        fd = os.open(world.state / "check.lock", os.O_RDWR)
        try:
            assert not _try_lock(fd), "the check holds its lock"
            at: dict[str, float] = {}
            early = dict.fromkeys(NAMES, 0)
            polls = odd = 0
            start = time.perf_counter()
            server.kill()  # not its children
            while time.perf_counter() - start < LIMIT_S:
                polls += 1
                seen = {}
                for name, ended in checks:
                    seen[name] = ended()
                    if seen[name]:
                        at.setdefault(name, time.perf_counter() - start)
                odd += seen["alive"] and not seen["code"]  # alive() said ended, the handles did not
                if "free" not in at:
                    if _try_lock(fd):
                        at["free"] = time.perf_counter() - start
                        _unlock(fd)
                    else:
                        for name in NAMES:
                            early[name] += seen[name]
                if "free" in at and all(seen.values()):
                    break
            loop = time.perf_counter() - start
        finally:
            os.close(fd)
        out, _ = server.communicate(timeout=tu.WAIT_S)
        assert out == b""
        # what the test runs between its last look at the processes and the next check's lock call
        before = time.perf_counter()
        server.poll()
        world.index.release()
        text = log.read_text(encoding="utf-8")
        world.locked()
        world.state.mkdir(exist_ok=True)
        os.close(os.open(world.state / "check.lock", os.O_RDWR | os.O_CREAT, 0o644))
        between = time.perf_counter() - before
    finally:
        if server.poll() is None:
            server.kill()
            server.communicate()
        world.index.release()
        for handle in handles.values():
            close(handle)
    return {
        "n": n, "tree": len(tree), "opened": len(handles), "polls": polls, "loop": loop, "at": at, "early": early,
        "between": between, "stopped": text.count("update check stopped: the server ended"), "odd": odd,
    }


def summary(rows: list[dict]) -> str:
    lines = [f"{len(rows)} rounds; processes in the check's tree: {sorted({row['tree'] for row in rows})}, "
             f"not opened: {sum(row['tree'] - row['opened'] for row in rows)}; "
             f"rounds without a free lock after {LIMIT_S:g} s: {sum('free' not in row['at'] for row in rows)}; "
             f"rounds in which not every process ended: {sum('alive' not in row['at'] for row in rows)}; "
             f"polls in which alive() said ended and a handle still had no exit code: {sum(row['odd'] for row in rows)}"]
    between = sorted(row["between"] * 1000 for row in rows)
    lines.append(f"the test's statements between its last look and the lock call take {statistics.median(between):.2f} ms "
                 f"(median), {between[0]:.2f} ms (shortest), {between[-1]:.2f} ms (longest)")
    polls = sorted(row["loop"] / row["polls"] * 1000 for row in rows)
    lines.append(f"one poll takes {statistics.median(polls):.3f} ms (median over the rounds), {polls[-1]:.3f} ms (slowest round)")
    for name in NAMES:
        late = sorted((row["at"]["free"] - row["at"][name]) * 1000 for row in rows if row["early"][name] and "free" in row["at"])
        line = f"{name:<12} and the lock was not free: {len(late)} of {len(rows)} rounds"
        if late:
            line += (f"; it came free after another {statistics.median(late):.3f} ms (median), "
                     f"{late[int(len(late) * 0.9)]:.3f} ms (90 %), {late[-1]:.3f} ms (longest); "
                     + ", ".join(f"over {ms} ms: {sum(x > ms for x in late)}" for ms in (1, 2, 5, 10, 50)))
        lines.append(line)
    # The test looks every 50 ms. It is red when a look falls between "alive is false for all" and
    # `gap` before the lock comes free.
    late = [(row["at"]["free"] - row["at"]["alive"]) * 1000 if row["early"]["alive"] and "free" in row["at"] else 0.0 for row in rows]
    for gap in (statistics.median(between), between[0]):
        share = statistics.fmean(max(0.0, ms - gap) / 50 for ms in late)
        lines.append(f"with a look every 50 ms and the lock call {gap:.2f} ms after the look, that is a red test in "
                     f"{share * 100:.3f} % of the runs (3 of about 1,100 Windows jobs were red: 0.27 %)")
    return "\n".join(lines)


def test_the_order_in_which_a_killed_check_ends_and_its_lock_comes_free(tmp_path, monkeypatch):
    world = tu.World(tmp_path, monkeypatch, tu.find_uv())
    rows = []
    try:
        world.install()
        world.index.publish(tu.NEW)
        for n in range(int(os.environ.get("PROBE_ROUNDS", "3"))):
            rows.append(one(world, n))
        # as the test ends: the next check clears the copy and works
        world.index.holds.clear()
        results: list[str] = []
        tu.until(lambda: results.append(updater.check(world.ext)) or results[-1] != "busy", "the lock after the last round", 10)
        assert results[-1] == "ready", results
        assert list(world.state.glob("work-*")) == []
    finally:
        world.index.stop()
        for fd in updater._registered.values():
            os.close(fd)
        out = Path(os.environ.get("PROBE_OUT", str(tmp_path / "rounds.jsonl")))
        out.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        if rows:
            out.with_suffix(".txt").write_text(summary(rows) + "\n", encoding="utf-8")
