"""Download Ubuntu packages for a CI job without getting stuck on a slow package mirror.

    sudo python3 scripts/ci_apt.py espeak-ng
    sudo apt-get install -y --no-install-recommends espeak-ng --no-download

GitHub's Ubuntu runners list their package mirrors in /etc/apt/apt-mirrors.txt: the runner's own
(azure.archive.ubuntu.com, or <region>.ec2.archive.ubuntu.com on runners hosted in AWS) with
priority 1, then archive.ubuntu.com and security.ubuntu.com. In the jobs `whisper` (CI) and
`whisper-newest` (nightly) the old step (plain apt-get, 6.4 MB) took 8 to 50 s in 252 of the
276 jobs that ran it from 2026-12-07 17:05 to 2026-12-08 16:40 UTC (275 `whisper`, one
`whisper-newest`), up to 147 s when a mirror trickled (Azure and AWS alike), and from 14:35 UTC on
2026-12-08 it reached its 5-minute limit in 10 of 10 jobs on the AWS mirrors: in 7 of them the
index alone took 2 to 5 minutes or never came down (14.4 MB, in 1 s when healthy), in the other
3 the packages trickled. apt gave up on single files now and then (`Ign:` in the log, 1 to 6 per
job); where the log shows such a file again before the limit, apt had gone back to the same mirror,
except once, when it fetched the package from archive.ubuntu.com (see actions/runner-images#14823).

So this script runs `apt-get update` and then `apt-get install --download-only` for the packages,
each with a time limit (60 s; in every one of those jobs whose download finished within a minute,
the update took at most 41 s and the download 43 s). A command that runs over gets SIGTERM and up
to 10 s to end, then SIGKILL goes to every process it started that is still running. When one of
them fails or runs over, the mirrors apt tries first (those with the lowest priority) are struck
from the list and both run again; packages already downloaded stay in apt's cache. While only one
mirror is left (or there is no list, as on Arm runners), there is nothing to change to, so the
commands run without a time limit of their own and the step's timeout-minutes ends a hopeless wait.
The packages are then in /var/cache/apt/archives, and `apt-get install --no-download` installs them
without waiting on a mirror. Needs root (it changes the mirror list and runs apt-get).
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
from pathlib import Path

MIRRORS = Path("/etc/apt/apt-mirrors.txt")
LIMIT_S = 60  # per command while another mirror is left
STOP_S = 10  # after SIGTERM, before SIGKILL
ATTEMPTS = 4  # the runners list three mirrors; one more for a failure on the last one


def log(message: str) -> None:
    print(f"ci_apt: {message}", file=sys.stderr, flush=True)


def run(command: list[str], seconds: float | None) -> bool:
    """Run a command; False when it fails or is still running after `seconds`.

    A command that runs over is stopped together with its children (apt-get starts one download
    process per protocol), because it runs in a process group of its own."""
    log(f"{' '.join(command)} (time limit: {f'{seconds:g} s' if seconds else 'none'})")
    process = subprocess.Popen(command, start_new_session=True)
    try:
        code = process.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        log(f"{command[0]} {command[1]} still running after {seconds:g} s, stopping it")
        stop(process)
        return False
    if code:
        log(f"{command[0]} {command[1]} failed with exit code {code}")
    return code == 0


def stop(process: subprocess.Popen) -> None:
    if os.name != "posix":
        process.kill()
        process.wait()
        return
    signal_group(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=STOP_S)
    except subprocess.TimeoutExpired:
        pass
    signal_group(process.pid, signal.SIGKILL)  # also a child that outlived apt-get
    process.wait()


def signal_group(pid: int, signum: int) -> None:
    try:
        os.killpg(pid, signum)
    except (ProcessLookupError, PermissionError):
        pass  # the group has ended; macOS answers EPERM when only zombies are left in it


def mirrors(text: str) -> list[tuple[int, float]]:
    """(line index, priority) of each mirror; apt tries the lowest priority first and gives a
    mirror without one the highest possible number (apt-transport-mirror(1))."""
    entries = []
    for index, line in enumerate(text.splitlines()):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        found = re.search(r"(?:^|\s)priority:(\d+)(?:\s|$)", line)
        entries.append((index, int(found.group(1)) if found else float("inf")))
    return entries


def strike_first(text: str) -> tuple[str, list[str]]:
    """The list without the mirrors apt tries first, and the lines struck.

    Nothing is struck when that would leave no mirror, or when all mirrors share one priority:
    then apt picks one at random, and striking another could leave the slow one in."""
    entries = mirrors(text)
    priorities = {priority for _, priority in entries}
    if len(priorities) < 2:  # no mirror, one, or all with the same priority
        return text, []
    first = min(priorities)
    struck = {index for index, priority in entries if priority == first}
    lines = text.splitlines(keepends=True)
    kept = "".join(line for index, line in enumerate(lines) if index not in struck)
    return kept, [lines[index].strip() for index in sorted(struck)]


def can_strike() -> bool:
    return MIRRORS.is_file() and bool(strike_first(MIRRORS.read_text(encoding="utf-8"))[1])


def fetch(packages: list[str]) -> bool:
    limit = LIMIT_S if can_strike() else None
    return run(["apt-get", "update"], limit) and run(
        ["apt-get", "install", "--download-only", "-y", "--no-install-recommends", *packages], limit
    )


def main(argv: list[str]) -> int:
    if not argv or any(arg.startswith("-") for arg in argv):
        log("usage: ci_apt.py PACKAGE...")
        return 2
    for attempt in range(1, ATTEMPTS + 1):
        if fetch(argv):
            log(f"downloaded {' '.join(argv)} (attempt {attempt})")
            return 0
        if MIRRORS.is_file():
            kept, struck = strike_first(MIRRORS.read_text(encoding="utf-8"))
            if struck:
                MIRRORS.write_text(kept, encoding="utf-8")
                log(f"struck from {MIRRORS}: {'; '.join(struck)}")
    log(f"could not download {' '.join(argv)} in {ATTEMPTS} attempts")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
