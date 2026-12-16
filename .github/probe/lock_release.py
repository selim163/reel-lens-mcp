"""Probe (temporary): when does the OS give back the file lock of a process that ended?

tests/test_updater.py::test_a_check_ends_with_the_server_that_started_it was red on Windows three
times with `assert 'busy' == 'ready'`: the test saw every process of the check as ended (its
alive(): an exit code other than STILL_ACTIVE) and then could not take the check's lock. This
measures, with the calls of the product (reel_lens.locks._try_lock) and of the test (alive), in
which order three things happen after a process that holds such a lock ends:

  code    the exit code is no longer STILL_ACTIVE (what the test's alive() looks at)
  waited  a wait on the process handle returns (what Microsoft's documentation of
          TerminateProcess names as the way to be sure)
  reopened  the process, opened again by its ID, cannot be opened or a wait on it returns
  free    another process can take the lock

One poll asks in exactly that order, so "code, and the lock was not free" in one poll is the
order of events of the red test, and the same for "waited".

    python lock_release.py ROUNDS OUT.jsonl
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

from test_updater import alive  # noqa: E402  (the test's own check)

from reel_lens.locks import _try_lock, _unlock  # noqa: E402

# Holds the lock as reel_lens.locks does and ends as the update check does when its server ends
# (a thread sees stdin close and calls os._exit), or is killed from outside.
CHILD = """import os, sys, threading, time
from reel_lens.locks import _try_lock

fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o644)
assert _try_lock(fd)

def watch():
    while os.read(0, 4096):
        pass
    os._exit(0)

if sys.argv[2] == "exits":
    threading.Thread(target=watch, daemon=True).start()
sys.stdout.write("locked\\n")
sys.stdout.flush()
time.sleep(600)
"""
SPIN = "while True: pass"
LIMIT_S = 10.0

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD

    def has_code(child: subprocess.Popen) -> bool:
        code = wintypes.DWORD()
        assert kernel32.GetExitCodeProcess(int(child._handle), ctypes.byref(code))
        return code.value != 259  # STILL_ACTIVE

    def wait_returns(child: subprocess.Popen) -> bool:
        return kernel32.WaitForSingleObject(int(child._handle), 0) == 0  # WAIT_OBJECT_0

    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    def runs(pid: int) -> bool:
        handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(handle)

else:  # only so that the script can be tried where it was written

    def has_code(child: subprocess.Popen) -> bool:
        return Path(f"/proc/{child.pid}/stat").read_text().rpartition(")")[2].split()[0] == "Z"

    def wait_returns(child: subprocess.Popen) -> bool:
        return os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None

    runs = alive


def one(how: str, lockfile: Path) -> dict:
    child = subprocess.Popen(
        [sys.executable, "-I", "-c", CHILD, str(lockfile), how], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    )
    try:
        assert child.stdout.readline().strip() == b"locked"
        fd = os.open(lockfile, os.O_RDWR)
        try:
            assert not _try_lock(fd), "the child holds the lock"
            checks = (
                ("alive", lambda: not alive(child.pid)),
                ("code", lambda: has_code(child)),
                ("waited", lambda: wait_returns(child)),
                ("reopened", lambda: not runs(child.pid)),
            )
            at: dict[str, float] = {}
            early = dict.fromkeys(("alive", "code", "waited", "reopened"), 0)
            polls = 0
            start = time.perf_counter()
            if how == "exits":
                child.stdin.close()
            else:
                child.kill()
            while "free" not in at and time.perf_counter() - start < LIMIT_S:
                polls += 1
                seen = {}
                for name, ended in checks:
                    seen[name] = ended()
                    if seen[name]:
                        at.setdefault(name, time.perf_counter() - start)
                if _try_lock(fd):
                    at["free"] = time.perf_counter() - start
                    _unlock(fd)
                else:
                    for name in early:
                        early[name] += seen[name]
            for name, ended in checks:  # the lock was free before this was seen
                while name not in at and time.perf_counter() - start < 2 * LIMIT_S:
                    if ended():
                        at[name] = time.perf_counter() - start
        finally:
            os.close(fd)
    finally:
        if child.poll() is None:
            child.kill()
        child.wait()
        child.stdout.close()
        if not child.stdin.closed:
            child.stdin.close()
    return {"how": how, "polls": polls, "at": at, "early": early}


def summary(rows: list[dict]) -> str:
    lines = []
    for load in sorted({row["load"] for row in rows}):
        for how in sorted({row["how"] for row in rows}):
            part = [row for row in rows if (row["load"], row["how"]) == (load, how)]
            lines.append(f"{how}, {load} busy processes beside it: {len(part)} rounds, "
                         f"{sum('free' not in row['at'] for row in part)} without a free lock after {LIMIT_S:g} s")
            for name in ("alive", "code", "waited", "reopened"):
                late = sorted(
                    (row["at"]["free"] - row["at"][name]) * 1000
                    for row in part
                    if row["early"][name] and "free" in row["at"]
                )
                line = f"  {name:<8} and the lock was not free: {len(late)} rounds"
                if late:
                    line += (f"; the lock came free after another {statistics.median(late):.3f} ms (median), "
                             f"{late[int(len(late) * 0.99)]:.3f} ms (99 %), {late[-1]:.3f} ms (longest); "
                             f"over 1 ms: {sum(ms > 1 for ms in late)}, over 10 ms: {sum(ms > 10 for ms in late)}")
                lines.append(line)
            polls = sorted(row["polls"] for row in part)
            ended = sorted(row["at"].get("free", LIMIT_S) * 1000 for row in part)
            lines.append(f"  polls until the lock was free: median {statistics.median(polls):g}; "
                         f"that was {statistics.median(ended):.2f} ms after the end began (median), {ended[-1]:.2f} ms (longest)")
    return "\n".join(lines)


def main() -> None:
    rounds, out = int(sys.argv[1]), Path(sys.argv[2])
    folder = out.resolve().parent / "probe-locks"
    folder.mkdir(exist_ok=True)
    rows = []
    for load in (0, 2 * (os.cpu_count() or 4)):
        busy = [subprocess.Popen([sys.executable, "-I", "-c", SPIN]) for _ in range(load)]
        try:
            for n in range(rounds):
                for how in ("exits", "killed"):
                    rows.append({"load": load, "n": n, **one(how, folder / f"{how}-{load}-{n % 50}.lock")})
        finally:
            for proc in busy:
                proc.kill()
                proc.wait()
    out.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    sys.stdout.write(summary(rows) + "\n")


if __name__ == "__main__":
    main()
