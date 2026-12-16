"""Probe (temporary): test_a_process_that_ended_has_given_back_its_file_lock must fail on Windows with
the alive() that tests/test_updater.py had before (the exit code) and pass with the one it has now
(a wait on the process).

    python with_the_old_alive.py ROUNDS
"""

from __future__ import annotations

import collections
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))

import test_updater as tu  # noqa: E402


def by_exit_code(pid: int) -> bool:
    """alive() as it was on main df8640f."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = wintypes.DWORD()
        ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel32.CloseHandle(handle)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    stat = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(stat) and not stat.startswith("Z")


def outcomes(rounds: int) -> dict[str, int]:
    seen: collections.Counter[str] = collections.Counter()
    for _ in range(rounds):
        with tempfile.TemporaryDirectory() as folder:
            try:
                tu.test_a_process_that_ended_has_given_back_its_file_lock(Path(folder))
                seen["passed"] += 1
            except AssertionError as exc:
                seen[str(exc).splitlines()[0][:90]] += 1
    return dict(seen)


def main() -> None:
    rounds = int(sys.argv[1])
    with_the_wait = outcomes(rounds)
    new, tu.alive = tu.alive, by_exit_code
    try:
        with_the_exit_code = outcomes(rounds)
    finally:
        tu.alive = new
    sys.stdout.write(f"{rounds} runs of the test with the wait: {with_the_wait}\n")
    sys.stdout.write(f"{rounds} runs of the test with the exit code: {with_the_exit_code}\n")
    as_expected = with_the_wait == {"passed": rounds} and (os.name != "nt" or "passed" not in with_the_exit_code)
    sys.exit(0 if as_expected else 1)


if __name__ == "__main__":
    main()
