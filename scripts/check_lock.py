"""Keeps uv.lock current and audited where Dependabot can't.

    python scripts/check_lock.py fresh            # is uv.lock behind? fails for what Dependabot can't bring
    python scripts/check_lock.py fresh --update   # take the newer releases into uv.lock
    python scripts/check_lock.py audit DIR        # pip-audit input with every locked version
    python scripts/check_lock.py forks            # packages uv.lock holds at several versions

Dependabot updates one package at a time with `uv lock --upgrade-package NAME==VERSION`, and only
packages pyproject.toml names. Three kinds of package never arrive that way:

- A package uv.lock holds at several versions ("fork"). uv locks one version per Python range and
  platform, so when a package's newest release dropped a Python that reel-lens supports (av 19 and
  numpy 2.5 need Python 3.12), uv.lock keeps an older release for Python 3.11 next to it. Dependabot
  reads such a package as one version (av as 18.1.1, the one for Python 3.11) and pins one version
  for every Python: the update fails for Python 3.11, or with a version 3.11 takes it would pull
  the newer one back down (dependabot/dependabot-core#17046, open). It fails since
  `.python-version` asks for 3.13: Dependabot resolves with that Python and proposes releases
  that need 3.12. Before, with Python 3.11, it left them out without a word (its logs of
  2026-12-15 and 2026-12-11). So .github/dependabot.yml ignores every fork, and
  tests/test_check_lock.py keeps the two lists equal.
- A package whose newest release would become a fork: Dependabot's pin fails the same way.
- A package pyproject.toml requires with an extra (`yt-dlp[default]`). Dependabot takes the
  requirement for a package of that name, finds no locked version for it and reports "No update
  possible" (its runs of 2026-12-11 and 2026-12-15); its group and its cooldown exception for
  yt-dlp match nothing either.

`fresh` asks uv what `uv lock --upgrade` would change when every package is limited to releases at
least COOLDOWN_DAYS old, as Dependabot's cooldown does (NO_COOLDOWN excepted), and fails when one
of the three kinds is behind. What else is behind (packages pyproject.toml doesn't name, and what
Dependabot has not proposed yet) is listed and comes with the next `--update`. A package with a
locked file younger than COOLDOWN_DAYS stays as it is, because the limit would take it back to an
older release: that is how a security fix that can't wait stays in, after
`uv lock --upgrade-package NAME` brought it. The answer is read from the lines of uv's dry run,
so uv is told not to colour them, and an answer that neither names a changed package nor holds one
of uv's two sentences for none, or names a change in other words, stops the script: lines it can't
read must not count as "current". `--update` then lets uv write and locks once more without the
limits, because uv records them in uv.lock and `uv lock --check` fails when pyproject.toml doesn't
set the same ones. They are not set there, because Dependabot's uv would then hold its security
updates to them too. .github/workflows/python-support.yml runs `fresh` every week and for pull
requests that change uv.lock. Needs uv on PATH and internet.

`audit` writes every locked version with its hashes and without markers into as few requirement
files as hold each name once (pip-audit refuses a name twice). The CI job `security` runs pip-audit
on each, so both versions of a fork and the packages only Windows, macOS, PyPy or another Python
install are audited too, not only what one Python on Linux would install.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "uv.lock"
PYPROJECT = ROOT / "pyproject.toml"
COOLDOWN_DAYS = 7  # cooldown default-days in .github/dependabot.yml
NO_COOLDOWN = {"yt-dlp", "yt-dlp-ejs"}  # its cooldown exclude: sites change often
# uv's dry run (0.13.7 and 0.13.13) writes a line per package it would change, or else one of the
# UNCHANGED lines: the second when only the lock's options would change, as with `fresh`'s limits
CHANGE = re.compile(r"^(Update|Add|Remove) (\S+) v(.+)$", re.M)
UNCHANGED = {"No lockfile changes detected", "Lockfile changes detected"}
# With one of these set in a shell, uv answers without asking the index, and a lock that is behind
# can read as current. run_uv drops them.
NO_ANSWER = {"UV_FROZEN", "UV_OFFLINE"}
UPDATE = "python scripts/check_lock.py fresh --update"
NO_VERSION = "No version changed in uv.lock."  # uv may still have added files of a locked version


class Change(NamedTuple):
    verb: str  # Update, Add or Remove
    name: str
    versions: str  # "1.0 -> 1.0, 2.0" for an update, else the version

    def __str__(self) -> str:
        return f"{self.verb} {self.name} v{self.versions}"

    def makes_fork(self) -> bool:
        before, arrow, after = self.versions.partition(" -> ")
        return bool(arrow) and "," in after and "," not in before


def load(path: Path = LOCK) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def is_project(package: dict) -> bool:
    return package["source"] in ({"editable": "."}, {"virtual": "."})


def forks(lock: dict) -> list[str]:
    """Names uv.lock holds at more than one version."""
    locked = [p["name"] for p in lock["package"]]
    return sorted(name for name in set(locked) if locked.count(name) > 1)


def required_with_extra(pyproject: dict) -> set[str]:
    """Names of other packages pyproject.toml requires as `name[extra]`; `dev` also names reel-lens's own `full`."""
    project = pyproject["project"]
    requirements = [*project.get("dependencies", [])]
    for group in project.get("optional-dependencies", {}).values():
        requirements += group
    found = (re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*\[", requirement) for requirement in requirements)
    return {re.sub(r"[-_.]+", "-", match.group(1)).lower() for match in found if match} - {project.get("name")}


def files(package: dict) -> list[dict]:
    return [*package.get("wheels", []), *([package["sdist"]] if "sdist" in package else [])]


def newest_upload(lock: dict, name: str) -> datetime | None:
    times = [
        datetime.fromisoformat(f["upload-time"])
        for package in lock["package"]
        if package["name"] == name
        for f in files(package)
        if "upload-time" in f
    ]
    return max(times, default=None)


# audit


def audit_files(lock: dict) -> list[list[str]]:
    """Requirement lines for every locked version, split so that no file names a package twice."""
    layers: list[dict[str, str]] = []
    for package in lock["package"]:
        if is_project(package):
            continue
        if "registry" not in package["source"]:
            sys.exit(f"check_lock: pip-audit can't check {package['name']} from {package['source']}")
        hashes = [f["hash"] for f in files(package) if "hash" in f]
        if not hashes:
            sys.exit(f"check_lock: {package['name']} {package['version']} has no hash in uv.lock")
        line = f"{package['name']}=={package['version']} " + " ".join(f"--hash={h}" for h in hashes)
        layer = next((layer for layer in layers if package["name"] not in layer), None)
        if layer is None:
            layer = {}
            layers.append(layer)
        layer[package["name"]] = line
    return [list(layer.values()) for layer in layers]


def write_audit_files(lock: dict, folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("locked-*.txt"):
        old.unlink()
    paths = []
    for number, lines in enumerate(audit_files(lock), start=1):
        path = folder / f"locked-{number}.txt"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        paths.append(path)
    return paths


# fresh


def young(lock: dict, now: datetime) -> dict[str, datetime]:
    """Packages with a locked file younger than the cooldown, and when to freeze each: the first
    whole second after its newest locked file, so uv sees what is locked and nothing newer."""
    cutoff = now - timedelta(days=COOLDOWN_DAYS)
    frozen = {}
    for name in sorted({package["name"] for package in lock["package"]}):
        newest = newest_upload(lock, name)
        if name not in NO_COOLDOWN and newest is not None and newest > cutoff:
            frozen[name] = newest.replace(microsecond=0) + timedelta(seconds=1)
    return frozen


def lock_args(lock: dict, now: datetime) -> list[str]:
    args = ["lock", "--upgrade", "--exclude-newer", f"{COOLDOWN_DAYS} days"]
    for name in sorted(NO_COOLDOWN):
        args += ["--exclude-newer-package", f"{name}=false"]
    for name, moment in young(lock, now).items():
        args += ["--exclude-newer-package", f"{name}={moment.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}"]
    return args


def run_uv(args: list[str]) -> str:
    uv = shutil.which("uv")
    if uv is None:
        sys.exit("check_lock: uv is not on PATH")
    # Never coloured: with FORCE_COLOR or CLICOLOR_FORCE set uv colours its lines even into a pipe,
    # and CHANGE then finds nothing in them.
    command = [uv, "--color", "never", *args]
    env = {name: value for name, value in os.environ.items() if name not in NO_ANSWER}
    done = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8")
    output = done.stdout + done.stderr
    if done.returncode != 0:
        sys.exit(f"check_lock: `uv {' '.join(args)}` failed:\n{output}")
    return output


def behind(args: list[str]) -> list[Change]:
    """The packages this `uv lock` would change in uv.lock, read from its dry run."""
    output = run_uv([*args, "--dry-run"])
    lines = output.splitlines()
    found = [Change(*match) for match in CHANGE.findall(output)]
    unchanged = any(line in UNCHANGED for line in lines)
    unread = [line for line in lines if " -> " in line and not CHANGE.fullmatch(line)]  # a change in other words
    if unread or bool(found) == unchanged:
        sys.exit(f"check_lock: uv must name the packages it would change or say there are none; can't read:\n{output}")
    return found


def only_ours(change: Change, lock: dict, pyproject: dict) -> bool:
    """Whether Dependabot can't bring this change (see the top of this file)."""
    return change.name in forks(lock) or change.name in required_with_extra(pyproject) or change.makes_fork()


def fresh(lock: dict, pyproject: dict, now: datetime, update: bool) -> tuple[list[Change], str]:
    """Ask uv what is behind (or take it); returns what only this script brings and a report."""
    args = lock_args(lock, now)
    found = behind(args)
    if update:
        run_uv(args)
        run_uv(["lock"])  # takes the limits out of uv.lock again, keeps the versions
    ours = [change for change in found if only_ours(change, lock, pyproject)]
    rest = [change for change in found if change not in ours]
    report = []
    if update:
        report += ["Changed in uv.lock:", *(f"  {change}" for change in found)] if found else [NO_VERSION]
    else:
        if ours:
            report += [f"Behind, and Dependabot can't bring these (run `{UPDATE}`):"]
            report += [f"  {change}" for change in ours]
        if rest:
            report += ["Behind; Dependabot or the next update brings these:", *(f"  {change}" for change in rest)]
        if not found:
            report.append(f"uv.lock is current (releases at least {COOLDOWN_DAYS} days old).")
    frozen = sorted(young(lock, now))
    if frozen:
        report.append(f"Left as locked, a locked file is younger than {COOLDOWN_DAYS} days: {', '.join(frozen)}.")
    made = [change.name for change in found if change.makes_fork()]
    if made:
        report.append(f"Locked at several versions then; add to ignore in .github/dependabot.yml: {', '.join(made)}.")
    return ours, "\n".join(report)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("forks")
    check = commands.add_parser("fresh")
    check.add_argument("--update", action="store_true")
    audit = commands.add_parser("audit")
    audit.add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    lock = load()
    if args.command == "forks":
        print("\n".join(forks(lock)))
    elif args.command == "audit":
        for path in write_audit_files(lock, args.folder):
            print(path)
    else:
        pyproject = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
        ours, report = fresh(lock, pyproject, datetime.now(UTC), args.update)
        print(report)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
                fh.write("## uv.lock\n\n```\n" + report + "\n```\n")
        if ours and not args.update:
            sys.exit(f"check_lock: uv.lock is behind where Dependabot can't update it; run `{UPDATE}`.")


if __name__ == "__main__":
    main()
