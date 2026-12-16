"""Notes and the "Latest" choice for a GitHub release, from CHANGELOG.md.

    python scripts/release_notes.py --notes notes.md [--existing tags.txt] -- v0.5.0

Writes the CHANGELOG.md section of that version to --notes and fails when there is none, so a
release can't go out without notes. It also fails while changelog.d/ holds entries that are not in
CHANGELOG.md yet (scripts/changelog.py release moves them there), so no change goes out without its
line. Then prints two lines for $GITHUB_OUTPUT:

    prerelease=true|false
    latest=true|false

GitHub marks every new release "Latest" unless told otherwise, and the READMEs link to
releases/latest/download/reel-lens.mcpb. So only a final version higher than every earlier
release (one tag per line in --existing) becomes Latest: a fix for an older version (0.4.1 after
0.5.0) or a pre-release (0.5.0rc1) does not.

Standard library only: release.yml runs it before anything is published.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# ASCII digits only, at most nine each: Python would also read "９" or 5000-digit numbers.
TAG = re.compile(r"v([0-9]{1,9})\.([0-9]{1,9})\.([0-9]{1,9})(?:(a|b|rc)([0-9]{1,9}))?")
PRE_RANK = {"a": 0, "b": 1, "rc": 2, None: 3}
HEADING = re.compile(r"^## \[([^\]]+)\]", re.M)


def parse_tag(tag: str) -> tuple[tuple[int, ...], bool]:
    """Sort key and whether the tag is a pre-release; ValueError for any other form."""
    match = TAG.fullmatch(tag)
    if not match:
        raise ValueError(f"tag {tag!r} is not vX.Y.Z or vX.Y.Z(a|b|rc)N")
    major, minor, patch, pre, number = match.groups()
    return (int(major), int(minor), int(patch), PRE_RANK[pre], int(number or 0)), pre is not None


def is_latest(tag: str, existing: list[str]) -> bool:
    key, pre = parse_tag(tag)
    if pre:
        return False
    finals = [parse_tag(t)[0] for t in existing if t != tag and TAG.fullmatch(t) and not parse_tag(t)[1]]
    return all(key > other for other in finals)


def section(changelog: str, version: str) -> str:
    """The body under '## [version] - date', without the link list at the end of the file."""
    headings = list(HEADING.finditer(changelog))
    for i, heading in enumerate(headings):
        if heading.group(1) == version:
            end = headings[i + 1].start() if i + 1 < len(headings) else len(changelog)
            body = changelog[heading.end():end].split("\n", 1)[-1]
            body = re.sub(r"^\[[^\]]+\]: \S+\s*$", "", body, flags=re.M).strip()
            if not body:
                raise ValueError(f"CHANGELOG.md has an empty section for {version}")
            link = re.search(rf"^\[{re.escape(version)}\]: (\S+)$", changelog, re.M)
            return body + (f"\n\nFull changelog: {link.group(1)}" if link else "") + "\n"
    raise ValueError(f"CHANGELOG.md has no section '## [{version}]'; move the Unreleased entries there")


def waiting_entries(folder: Path) -> list[str]:
    """Entry files in changelog.d/ (scripts/changelog.py), which a release must have moved into CHANGELOG.md."""
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.iterdir() if p.name != "README.md" and not p.name.startswith("."))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("tag")
    parser.add_argument("--notes", type=Path, required=True)
    parser.add_argument("--existing", type=Path, help="tags of earlier releases, one per line")
    parser.add_argument("--changelog", type=Path, default=ROOT / "CHANGELOG.md")
    parser.add_argument("--entries", type=Path, default=ROOT / "changelog.d")
    args = parser.parse_args(argv)
    if waiting := waiting_entries(args.entries):
        sys.exit(
            f"release_notes: changelog.d/ still holds {len(waiting)} entries that are not in CHANGELOG.md "
            f"({', '.join(waiting)}); run `python scripts/changelog.py release X.Y.Z` and tag that commit"
        )
    try:
        _, pre = parse_tag(args.tag)
        notes = section(args.changelog.read_text(encoding="utf-8"), args.tag[1:])
    except ValueError as exc:
        sys.exit(f"release_notes: {exc}")
    existing = args.existing.read_text(encoding="utf-8").split() if args.existing else []
    args.notes.parent.mkdir(parents=True, exist_ok=True)
    args.notes.write_text(notes, encoding="utf-8")
    sys.stdout.write(f"prerelease={str(pre).lower()}\nlatest={str(is_latest(args.tag, existing)).lower()}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
