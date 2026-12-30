"""Run the tests several files at a time, for a CI job.

    python scripts/ci_tests.py [--coverage] [--minutes N]

Many tests wait for a clock (a stalled download, a program that must end), so one after the other
they take three times as long as four files at a time. Every file of tests/ gets a pytest process
of its own: four at a time, fewer on a computer with fewer cores, the largest files first. A file
that ends makes room for the next one, so a slow runner needs no table of times. What pytest wrote
is printed when its file is done, and every minute the files still running.

The run fails unless pytest ended with 0 and its count of tests for every single file: a file
without a test (pytest's code 5) or one that ends its own process is a failure as well, and so is
one of which an option (-k, -m, --deselect, also from PYTEST_ADDOPTS or pyproject.toml) leaves a
test out. What a file skipped stands in the log with its reason. At the end it prints the sum over
all files and names those that failed. "2 excused" there: so often a test put something down to the
computer instead of failing. The log of the file says what, at "Excused:" (tests/conftest.py).
With --minutes the run ends itself after that time, fails and prints what the files still running
had written: GitHub's own limit stops only the shell around this script, and all of that is lost.
When nobody takes the output any more, a print waits for good, and the time limit with it. So a thread
of its own ends the run LAST_S after the limit, without another word.
With --coverage each file is measured into data of its own, and all of it is combined into
.coverage, as `coverage run -m pytest` writes it, for `coverage report`; a file without data fails.

Locally: uv run --extra dev python scripts/ci_tests.py
"""

from __future__ import annotations

import argparse
import collections
import contextlib
import math
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AT_ONCE = 4
NEWS_S = 60.0  # how often the files still running are named
HANGS_S = 300  # a test that takes so long goes on, but the log says where each of its threads is
LAST_S = 120.0  # what the end of a run that is out of time may take, the log of every file still running included
STOP_S = 10.0  # for a process to be gone after kill(): the system can keep one that waits for a disk
LINE = 5000  # characters: what a line of pytest has more is not printed, only counted
COUNTED = ("failed", "error", "passed", "skipped", "deselected", "xfailed", "xpassed")
EXCUSED = re.compile(r"^  \S.*:\d+: Excused: ", re.MULTILINE)  # in pytest's list of warnings


@dataclass
class Run:
    """One test file and the pytest process that runs it."""

    file: str
    process: subprocess.Popen
    output: Path
    started: float = field(default_factory=time.monotonic)

    def seconds(self) -> float:
        return time.monotonic() - self.started

    def kill(self) -> None:
        with contextlib.suppress(OSError):  # Windows refuses it where the process is ending and can't: the others must go
            self.process.kill()

    def said(self) -> str:
        return self.output.read_text(errors="replace").strip()  # pytest writes as this Python would


def test_files(root: Path = ROOT) -> list[str]:
    """Every file pytest takes tests from, the largest first (tests/test_ci.py asks pytest)."""
    files = [p for p in (root / "tests").rglob("*.py") if re.fullmatch(r"test_.*|.*_test", p.stem)]
    files.sort(key=lambda p: (-p.stat().st_size, p))
    return [p.relative_to(root).as_posix() for p in files]


def command(file: str, folder: Path, data: Path | None = None) -> list[str]:
    """pytest for one file. -u, so that what it has written so far can be read while it runs. -X faulthandler, so that a crash
    while Python ends says where, too: pytest watches only until its tests are over, and then puts back what was before."""
    measured = ["-m", "coverage", "run", "--data-file", str(data)] if data else []
    # The cache of failed tests is one file for all; the folder for temporary files must be its own.
    options = ["-q", "-rfEs", "-p", "no:cacheprovider", "-o", f"faulthandler_timeout={HANGS_S}", "--basetemp", str(folder)]
    return [sys.executable, "-u", "-X", "faulthandler", *measured, "-m", "pytest", *options, file]


def for_the_log(said: str) -> str:
    """Without the ends of very long lines: GitHub's runner looks for secrets in each, and needs 11 s for one of 100,000
    characters and 20 minutes for one of a million (actions/runner#4798). When a job ends before that, its log is lost."""
    lines = said.split("\n")
    return "\n".join(x if len(x) <= LINE else f"{x[:LINE]} ... ({len(x) - LINE} more characters)" for x in lines)


def counts(said: str) -> collections.Counter[str]:
    """What pytest counts at its end: "2 failed, 45 passed, 1 skipped in 3.21s"."""
    ends = re.findall(r"^\d+ .* in [\d.]+s\b.*$", said, re.MULTILINE)
    found = re.findall(rf"(\d+) ({'|'.join(COUNTED)})s?\b", ends[-1]) if ends else []
    return collections.Counter({word: int(number) for number, word in found})


def summary(total: collections.Counter[str]) -> str:
    return ", ".join(f"{total[word]} {word}" for word in (*COUNTED, "excused") if total[word]) or "no tests"


def give_up(running: list[Run]) -> None:
    """The end of a run that is out of time and can't say so, because nobody takes its output any more."""
    for run in list(running):
        run.kill()
    os._exit(1)  # sys.exit() would wait for the print that hangs


def run_all(
    files: list[str], at_once: int, work: Path, coverage: bool = False, seconds: float = math.inf, running: list[Run] | None = None
) -> tuple[collections.Counter[str], list[str]]:
    """Run every file, for `seconds` at most; the sum of what pytest counted and the files that failed. In `running` are
    those that run at any moment."""
    waiting, running = collections.deque(enumerate(files)), [] if running is None else running
    total, failed = collections.Counter(), []
    news, end = time.monotonic() + NEWS_S, time.monotonic() + seconds
    try:
        while waiting or running:
            for run in [r for r in running if r.process.poll() is not None]:
                running.remove(run)
                said, code = run.said(), run.process.returncode
                found = counts(said)
                total += found + collections.Counter(EXCUSED.sub("excused", x) for x in EXCUSED.findall(said))
                wrong = f"exit {code}" if code else "" if found else "exit 0, no result"
                if not wrong and found["deselected"]:
                    wrong = f"{found['deselected']} deselected"
                if wrong:
                    failed.append(f"{run.file} ({wrong})")
                print(f"\n=== {run.file}: {wrong or 'passed'}, {run.seconds():.0f} s\n{for_the_log(said)}", flush=True)
            while waiting and len(running) < at_once:
                number, file = waiting.popleft()
                output = work / f"{number}.txt"
                args = command(file, work / str(number), work / f"{number}.coverage" if coverage else None)
                with output.open("wb") as out:
                    process = subprocess.Popen(args, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out, stderr=out)
                running.append(Run(file, process, output))
            if time.monotonic() > end:
                failed += [f"{run.file} (still running)" for run in running] + [f"{file} (not started)" for _, file in waiting]
                break
            if time.monotonic() > news:
                news += NEWS_S
                print("\n... still running: " + ", ".join(f"{r.file} ({r.seconds():.0f} s)" for r in running), flush=True)
            time.sleep(0.05)
    finally:  # out of time or stopped by hand: say where it was
        for run in running:  # all of them before the first print, which can wait for good
            run.kill()
        for run in running:
            with contextlib.suppress(subprocess.TimeoutExpired):
                run.process.wait(STOP_S)
            print(f"\n=== {run.file}: stopped after {run.seconds():.0f} s\n{for_the_log(run.said())}", flush=True)
    return total, failed


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--coverage", action="store_true", help="measure the coverage of all files together into .coverage")
    parser.add_argument("--minutes", type=float, default=math.inf, help="end the run after this time, as a failure")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(errors="backslashreplace")  # Windows writes logs in a code page without most letters

    files, started = test_files(), time.monotonic()
    at_once = min(AT_ONCE, os.cpu_count() or 1)
    running: list[Run] = []
    last = threading.Timer(min(args.minutes * 60 + LAST_S, threading.TIMEOUT_MAX), give_up, [running])
    last.daemon = True
    last.start()
    try:
        print(f"ci_tests: {len(files)} files, {at_once} at a time", flush=True)
        with tempfile.TemporaryDirectory(prefix="reel-lens-tests-", ignore_cleanup_errors=True) as work:
            total, failed = run_all(files, at_once, Path(work), args.coverage, args.minutes * 60, running)
            if args.coverage and not failed:
                data = [str(Path(work) / f"{number}.coverage") for number in range(len(files))]
                subprocess.run([sys.executable, "-m", "coverage", "combine", "--quiet", *data], cwd=ROOT, check=True)
        print(f"\nci_tests: {summary(total)} in {len(files)} files, {time.monotonic() - started:.0f} s", flush=True)
    finally:
        last.cancel()
    if failed or not files:
        sys.exit("ci_tests: failed: " + (", ".join(failed) or "no test files"))


if __name__ == "__main__":
    main()
