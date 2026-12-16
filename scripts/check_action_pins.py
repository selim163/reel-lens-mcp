"""Check that every action the workflows pin is the release its comment names.

    python scripts/check_action_pins.py

The workflows pin each action by commit and name the release in a comment:

    - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1

Nothing tied the two together. A commit ID says nothing to a reader, so a review goes by the
comment, and the comment can be wrong: zizmor runs offline here (no GitHub API token) and then
compares neither (measured with zizmor 1.33.1: a wrong comment, a missing one and a commit that
does not exist all pass). GitHub also serves the commits of a fork under the name of the repository
it was forked from, so a pin can even point at code that was never in the action's own repository.

This script asks each action's repository for the tag in the comment (`git ls-remote`: read-only,
no token, no API) and fails unless the pinned commit is exactly the commit that tag points to. A
pin that is no full commit ID, a missing comment and a release that does not exist fail too. The
comment has to be a full version such as `v1.2.3`, because `v1` moves with every release by
design. Actions of this repository (`./...`) are skipped: they are the code under review itself.

The files are read as text, because YAML parsers drop comments. A line that starts like a `uses:`
key and is spelt in a way this cannot read fails here, and tests/test_action_pins.py checks
offline, with a YAML parser, that this finds every `uses:` the workflows have, so no spelling goes
unchecked.

What a failure means. A new or changed line fails because the pin or the comment is wrong: correct
it. A line that passed before and was not touched fails because the tag was moved or deleted in the
action's repository, which is how compromised actions have been spread. This check knows no
history and would pass as soon as the pin follows the tag, so that is exactly what must not happen
by reflex: keep the pinned commit (it still runs), and take the tag's new commit only if the
action's own history explains the move. The way on is a later release, old enough for the 7-day
rule, in a pull request of its own.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GITHUB = "https://github.com"  # the tests put a folder of local repositories here
TRIES = 3
PAUSE_S = 3.0
TIMEOUT_S = 30.0
BUDGET_S = 300.0  # for all lookups together: the list of problems has to appear before the job's time is up

USES = re.compile(r"""^\s*(?:-\s+)?uses:\s*(?P<quote>["']?)(?P<value>[^\s"'#]+)(?P=quote)(?:\s+#\s*(?P<comment>.*?))?\s*$""")
# What else YAML reads as a `uses` key, or what is meant as one: quoted, with a space before the
# colon, in other letter case, inside `{...}`, or with a value USES does not take.
LOOKS_LIKE_USES = re.compile(r"""(?i)(?:^\s*(?:-\s+)?|\{(?:[^{}#]*,)?\s*)["']?uses["']?\s*:(?:\s|$)""")
ACTION = re.compile(r"(?P<repo>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)(?:/[^@\s]*)?@(?P<ref>\S+)")
COMMIT = re.compile(r"[0-9a-f]{40}")
VERSION = re.compile(r"v?[0-9]+\.[0-9]+\.[0-9]+")  # not \d, which also takes digits of other scripts

MOVED_TAG = (
    "A pin that is not its tag: if that line passed before and this change did not touch it, the tag was moved or deleted in "
    "the action's repository. Treat that as a possible compromise of the action. Keep the pinned commit and do not take the "
    "tag's new commit unless the action's own history explains the move; the way on is a later release that is at least "
    "7 days old, in a pull request of its own."
)


@dataclass(frozen=True)
class Pin:
    file: str
    line: int
    value: str
    comment: str
    readable: bool = True  # False: a `uses` key in a spelling this check can't read; value is the whole line

    @property
    def where(self) -> str:
        return f"{self.file}:{self.line}: {self.value}"


class LookupFailed(Exception):
    pass


def workflow_files(root: Path) -> list[Path]:
    """Every YAML file under .github: workflows, and actions should the repository get its own."""
    folder = root / ".github"
    return sorted(p for p in folder.rglob("*") if p.suffix in (".yml", ".yaml") and p.is_file())


def read_pins(root: Path) -> list[Pin]:
    pins = []
    for path in workflow_files(root):
        for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if found := USES.match(text):
                pins.append(Pin(path.relative_to(root).as_posix(), number, found["value"], found["comment"] or ""))
            elif LOOKS_LIKE_USES.search(text) and not text.lstrip().startswith("#"):
                pins.append(Pin(path.relative_to(root).as_posix(), number, text.strip(), "", readable=False))
    return pins


def is_local(pin: Pin) -> bool:
    return pin.readable and pin.value.startswith("./")


def wanted(pin: Pin) -> tuple[str, str, str] | str:
    """(repository, tag, commit) to compare, or what is wrong with the line itself."""
    if not pin.readable:
        return "is a `uses` line this check can't read; write it on one line as `uses: owner/name@commit # v1.2.3`"
    found = ACTION.fullmatch(pin.value)
    if not found:
        return "is no action in a repository (owner/name@commit); this check can't vouch for it"
    if not COMMIT.fullmatch(found["ref"]):
        return "is not pinned by a full commit ID (40 lower-case hex digits)"
    words = pin.comment.split()
    if not words or not VERSION.fullmatch(words[0]):
        return "needs its release as a comment after the commit, a full version like `# v1.2.3`"
    return found["repo"], words[0], found["ref"]


def ls_remote(url: str, refs: list[str], deadline: float = float("inf")) -> str:
    """`git ls-remote` for exactly these refs, without credentials and outside this checkout (so
    the token a checkout may have left in the repository's git settings is not sent along). No
    try starts after `deadline` (a time.monotonic() value), and none runs past it."""
    command = ["git", "-c", "credential.helper=", "ls-remote", url, *refs]
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    reason = ""
    for attempt in range(TRIES):
        if attempt:
            time.sleep(PAUSE_S)
        left = deadline - time.monotonic()
        if left <= 0:
            raise LookupFailed(f"{reason + ', and ' if reason else ''}the {BUDGET_S:.0f} s for all lookups together are used up")
        limit = min(TIMEOUT_S, left)
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=limit, env=env, cwd=tempfile.gettempdir())
        except subprocess.TimeoutExpired:
            reason = f"no answer within {limit:.0f} s"
            continue
        except OSError as error:
            raise LookupFailed(f"git could not be started ({error.strerror or type(error).__name__})") from error
        if done.returncode == 0:
            return done.stdout
        reason = f"git ls-remote ended with exit code {done.returncode}"
    raise LookupFailed(f"{reason}, tried {TRIES} times")


def tag_commits(repo: str, tags: set[str], deadline: float = float("inf")) -> dict[str, str]:
    """The commit each of these tags of the repository points to; a tag it lacks is left out. An
    annotated tag is an object of its own, and git lists the commit behind it as `<tag>^{}`. git
    matches a pattern at the end of a name, so it also lists a branch called `refs/tags/v1.2.3`
    (as `refs/heads/refs/tags/v1.2.3`); only the exact tag names count."""
    direct = {f"refs/tags/{tag}": tag for tag in tags}
    peeled = {f"refs/tags/{tag}^{{}}": tag for tag in tags}
    commits, behind = {}, {}
    for line in ls_remote(f"{GITHUB}/{repo}", sorted([*direct, *peeled]), deadline).splitlines():
        sha, tab, ref = line.partition("\t")
        if not tab or not COMMIT.fullmatch(sha):
            raise LookupFailed("git ls-remote answered with a line this check can't read")
        if ref in direct:
            commits[direct[ref]] = sha
        elif ref in peeled:
            behind[peeled[ref]] = sha
    return {tag: behind.get(tag, sha) for tag, sha in commits.items()}


def check(pins: list[Pin]) -> tuple[list[str], int, int]:
    """The problems found, how many pins were compared with their tag, and how many of those are
    not the commit of their tag (so the tag may have been moved or deleted)."""
    problems, lookups = [], {}
    for pin in pins:
        if is_local(pin):
            continue
        target = wanted(pin)
        if isinstance(target, str):
            problems.append(f"{pin.where} {target}")
        else:
            lookups.setdefault(target[0], []).append((pin, target[1], target[2]))
    compared = differ = 0
    deadline = time.monotonic() + BUDGET_S
    for repo, entries in sorted(lookups.items()):
        try:
            commits = tag_commits(repo, {tag for _, tag, _ in entries}, deadline)
        except LookupFailed as error:
            problems += [f"{pin.where} could not be compared with {repo}'s tag {tag}: {error}" for pin, tag, _ in entries]
            continue
        for pin, tag, commit in entries:
            compared += 1
            if tag not in commits:
                differ += 1
                problems.append(f"{pin.where} names {tag}, but {repo} has no tag {tag}")
            elif commits[tag] != commit:
                differ += 1
                problems.append(f"{pin.where} is not {tag}: {repo}'s tag {tag} is commit {commits[tag]}")
    return sorted(problems), compared, differ


def main(arguments: list[str], root: Path = ROOT) -> None:
    if arguments:
        print("usage: check_action_pins.py (takes no arguments)", file=sys.stderr)
        sys.exit(2)
    pins = read_pins(root)
    if not any(not is_local(pin) for pin in pins):
        sys.exit("check_action_pins: found no pinned action under .github; has the layout changed?")
    problems, compared, differ = check(pins)
    if problems:
        note = [MOVED_TAG] if differ else []
        sys.exit("check_action_pins: " + "\n  ".join([f"{len(problems)} of {len(pins)} `uses:` lines failed", *problems, *note]))
    print(f"check_action_pins: all {compared} pinned `uses:` lines are the release their comment names")


if __name__ == "__main__":
    main(sys.argv[1:])
