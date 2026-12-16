"""Changelog entries as files of their own, so pull requests that run side by side don't collide.

    python scripts/changelog.py check
    python scripts/changelog.py release X.Y.Z [--date YYYY-MM-DD]

A change brings its CHANGELOG.md line as a file `changelog.d/<topic>.<kind>.md`: one or more lines
that start with "- ", written as they will appear in CHANGELOG.md, where <kind> is one of security,
added, changed, deprecated, removed, fixed, documentation and release. Before, every pull request
added its line under "## [Unreleased]" in CHANGELOG.md, at the same place as the others: on
2026-12-16, 13 of 15 waiting pull requests had merge conflicts, all of them in CHANGELOG.md and
CLAUDE.md, 9 only there, and lines were left to later "changelog catch-up" pull requests. GitHub's
merge button ignores `merge=union` in .gitattributes, so that is no way out. Lines that are
already under Unreleased stay valid and are kept.

`check` (tests/test_changelog.py runs it) fails on a file name or a line `release` would not take.
`release` moves the lines under Unreleased and the entries of changelog.d/ into a new section
`## [X.Y.Z] - <date>` (today in UTC unless --date), kinds in the order of KINDS, the Unreleased
lines of a kind first and then the files by name, adds the section's compare link, leaves
Unreleased empty and deletes the entry files. scripts/release_notes.py refuses to make release
notes while changelog.d/ holds entries, so no change goes out without its line.

Standard library only.
"""

from __future__ import annotations

import argparse
import datetime
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGELOG = ROOT / "CHANGELOG.md"
ENTRIES = ROOT / "changelog.d"
README = "README.md"  # explains the folder; not an entry
KINDS = {
    "security": "Security", "added": "Added", "changed": "Changed", "deprecated": "Deprecated",
    "removed": "Removed", "fixed": "Fixed", "documentation": "Documentation", "release": "Release",
}
NAME = re.compile(rf"[a-z0-9][a-z0-9-]*\.({'|'.join(KINDS)})\.md")
# ASCII digits only, as scripts/release_notes.py reads tags
VERSION = re.compile(r"[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}(?:(?:a|b|rc)[0-9]{1,9})?")
HEADING = re.compile(r"^## \[([^\]]+)\]", re.M)
LINK = re.compile(r"^\[Unreleased\]: (?P<base>\S+)/compare/v(?P<previous>\S+)\.\.\.HEAD$", re.M)
LINK_DEFINITION = re.compile(r"\[[^\]]+\]: \S+\s*$")


@dataclass
class Entry:
    path: Path
    kind: str  # a key of KINDS
    lines: list[str]


def read_entry(path: Path) -> Entry:
    """One entry file; ValueError with the reason when its name or a line is not what `release` takes."""
    match = NAME.fullmatch(path.name)
    if not match:
        raise ValueError(
            f"{path.name}: name it <topic>.<kind>.md, with a topic of a-z, 0-9 and -, and a kind of "
            f"{', '.join(KINDS)}"
        )
    lines = [line.rstrip() for line in path.read_text(encoding="utf-8").strip().splitlines()]
    if not lines:
        raise ValueError(f"{path.name}: empty")
    for number, line in enumerate(lines, 1):
        if not (line.startswith("- ") and line[2:].strip()):
            raise ValueError(f"{path.name}, line {number}: every line is one entry that starts with '- '")
    return Entry(path, match.group(1), lines)


def entries(folder: Path = ENTRIES) -> list[Entry]:
    if not folder.is_dir():
        return []
    paths = sorted(p for p in folder.iterdir() if p.name != README and not p.name.startswith("."))
    return [read_entry(path) for path in paths]


def check(folder: Path = ENTRIES) -> list[str]:
    """Every problem with the entry files, one line each."""
    problems = []
    for path in sorted(folder.iterdir()) if folder.is_dir() else []:
        if path.name == README:
            continue
        if path.name.startswith("."):
            problems.append(f"{path.name}: its name starts with a dot, so `release` would leave it out")
            continue
        try:
            read_entry(path)
        except (UnicodeDecodeError, IsADirectoryError) as exc:  # the first is a ValueError too
            problems.append(f"{path.name}: {exc}")
        except ValueError as exc:
            problems.append(str(exc))
    return problems


def unreleased(changelog: str) -> tuple[int, int, dict[str | None, list[str]]]:
    """Start and end of the Unreleased section's body and its lines per kind heading (None: before
    any heading). A kind heading the KINDS don't name is kept under its own name."""
    headings = list(HEADING.finditer(changelog))
    names = [h.group(1) for h in headings]
    if "Unreleased" not in names:
        raise ValueError("CHANGELOG.md has no '## [Unreleased]' section")
    index = names.index("Unreleased")
    start = changelog.index("\n", headings[index].end()) + 1
    end = headings[index + 1].start() if index + 1 < len(headings) else len(changelog)
    body = changelog[start:end].splitlines(keepends=True)
    if index + 1 == len(headings):  # the link list at the end of the file is not part of it
        cut = len(body)
        for number in range(len(body) - 1, -1, -1):
            if LINK_DEFINITION.match(body[number]):
                cut = number
            elif body[number].strip():
                break
        body = body[:cut]
        end = start + sum(map(len, body))
    kinds: dict[str | None, list[str]] = {}
    kind: str | None = None
    for line in body:
        if line.startswith("### "):
            kind = line[4:].strip()
            kinds.setdefault(kind, [])
        else:  # blank lines too: a line may hold a paragraph of its own
            kinds.setdefault(kind, []).append(line.rstrip())
    for kind, lines in kinds.items():
        text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")
        kinds[kind] = text.split("\n") if text else []
    return start, end, kinds


def release(changelog: str, found: list[Entry], version: str, date: datetime.date) -> str:
    """CHANGELOG.md with a new section for `version` that holds the Unreleased lines and the entries."""
    if not VERSION.fullmatch(version):
        raise ValueError(f"version {version!r} is not X.Y.Z or X.Y.Z(a|b|rc)N")
    if version in HEADING.findall(changelog):
        raise ValueError(f"CHANGELOG.md already has a section for {version}")
    start, end, kinds = unreleased(changelog)
    by_title: dict[str | None, list[str]] = {title: list(lines) for title, lines in kinds.items()}
    for entry in found:
        by_title.setdefault(KINDS[entry.kind], []).extend(entry.lines)
    order = [None, *KINDS.values(), *(t for t in by_title if t is not None and t not in KINDS.values())]
    parts = []
    for title in order:
        lines = by_title.get(title)
        if lines:
            parts.append("\n".join(lines) if title is None else f"### {title}\n\n" + "\n".join(lines))
    if not parts:
        raise ValueError("nothing to release: no lines under Unreleased and no entries in changelog.d/")
    link = LINK.search(changelog)
    if link is None:
        raise ValueError("CHANGELOG.md has no '[Unreleased]: <repository>/compare/v<version>...HEAD' link")
    section = f"## [{version}] - {date.isoformat()}\n\n" + "\n\n".join(parts) + "\n\n"
    text = changelog[:start] + "\n" + section + changelog[end:]
    base, previous = link.group("base"), link.group("previous")
    links = f"[Unreleased]: {base}/compare/v{version}...HEAD\n[{version}]: {base}/compare/v{previous}...v{version}"
    return LINK.sub(lambda _: links, text, count=1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="fail on an entry file `release` would not take")
    make = commands.add_parser("release", help="move Unreleased and changelog.d/ into a new version section")
    make.add_argument("version")
    make.add_argument("--date", type=datetime.date.fromisoformat, help="the release day (default: today in UTC)")
    parser.add_argument("--changelog", type=Path, default=CHANGELOG, help=argparse.SUPPRESS)
    parser.add_argument("--entries", type=Path, default=ENTRIES, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if problems := check(args.entries):
        sys.exit("changelog: " + "\n  ".join([f"{len(problems)} entry file(s) in changelog.d/ can't be used", *problems]))
    found = entries(args.entries)
    if args.command == "check":
        print(f"changelog: {len(found)} entries in changelog.d/", file=sys.stderr)
        return 0
    date = args.date or datetime.datetime.now(datetime.timezone.utc).date()
    try:
        text = release(args.changelog.read_text(encoding="utf-8"), found, args.version, date)
    except ValueError as exc:
        sys.exit(f"changelog: {exc}")
    args.changelog.write_text(text, encoding="utf-8")
    for entry in found:
        entry.path.unlink()
    print(f"changelog: [{args.version}] - {date.isoformat()} with {len(found)} entries from changelog.d/", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
