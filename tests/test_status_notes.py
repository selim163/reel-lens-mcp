"""Status notes in dev/status/: one file per piece of work, so they don't conflict (CLAUDE.md, Status).

CLAUDE.md is read whole at the start of every assistant session, so it holds rules and decisions
only; the entries written before 2026-12-14 sit unchanged in the archive.
"""

from __future__ import annotations

import datetime
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLAUDE = ROOT / "CLAUDE.md"
NOTES = ROOT / "dev" / "status"
ARCHIVE = NOTES / "archive-until-2026-12-14.md"
README = NOTES / "README.md"
# SHA-256 of the archive (UTF-8, LF line ends) as moved from CLAUDE.md of main d2e808d
ARCHIVE_SHA256 = "8edede817f5caa4d9164ab2fb37b560a73f951f5fc0d5650edcbed6c8e0b17bc"

NAME = re.compile(r"\d{4}-\d{2}-\d{2}-[a-z0-9]+(?:-[a-z0-9]+)*\.md")
MAX_NAME = 80  # Windows paths: the folder of a worktree plus this stays far below 260
MAX_NOTES = 900  # GitHub lists at most 1,000 entries of a folder
# Claude Code warns from 40,000 characters (code.claude.com/docs/en/memory, read 2026-12-14);
# after the move (#135) CLAUDE.md had 45,227, Decisions grow by 1 to 3 thousand per decision.
MAX_CLAUDE_MD = 50_000
# [text](target), [text](<target> "title") and reference definitions [label]: target
LINK = re.compile(r"\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'(][^)]*)?\)|(?m:^ {0,3}\[[^\]]+\]:\s*<?([^\s>]+))")
PATH = re.compile(r"`(dev/status/[^`\s]+)`")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _notes() -> list[Path]:
    return sorted(p for p in NOTES.iterdir() if p not in (README, ARCHIVE))


def test_notes_are_named_by_date_and_topic():
    for path in NOTES.iterdir():
        assert path.is_file(), f"dev/status/{path.name}: notes sit in dev/status/ itself, no folders"
    for path in _notes():
        assert NAME.fullmatch(path.name), (
            f"dev/status/{path.name}: name a note YYYY-MM-DD-<topic>.md, lower case, words joined by '-'"
        )
        assert len(path.name) <= MAX_NAME, f"dev/status/{path.name}: at most {MAX_NAME} characters"
        try:
            datetime.date.fromisoformat(path.name[:10])
        except ValueError:
            raise AssertionError(f"dev/status/{path.name}: {path.name[:10]} is no date") from None


def test_each_note_starts_with_its_date_and_topic():
    for path in _notes():
        first = _text(path).split("\n", 1)[0]
        match = re.fullmatch(r"# (\d{4}-\d{2}-\d{2}), \S.*", first)
        assert match, f"dev/status/{path.name}: the first line is '# YYYY-MM-DD, <topic>', not {first!r}"
        assert match.group(1) == path.name[:10], f"dev/status/{path.name}: the date in the name and heading differ"


def _markdown_files() -> list[Path]:
    """The notes and every Markdown file that could link to them: the root, docs/ and .github/."""
    found = [*_notes(), README, ARCHIVE, *sorted(ROOT.glob("*.md"))]
    for folder in ("docs", ".github"):
        found += sorted((ROOT / folder).rglob("*.md"))
    return found


def test_links_and_paths_to_notes_lead_somewhere():
    for source in _markdown_files():
        text = _text(source)
        links = [a or b for a, b in LINK.findall(text)]
        targets = [(source.parent / t.split("#", 1)[0]) for t in links
                   if not re.match(r"[a-z][a-z0-9+.-]*:|#", t)]
        if source.parent != NOTES:  # elsewhere only what points into dev/status/
            targets = [t for t in targets if NOTES in t.resolve().parents]
        targets += [ROOT / p for p in PATH.findall(text) if "<" not in p]
        for target in targets:
            assert target.resolve().exists(), f"{source.relative_to(ROOT)} points to {target}, which doesn't exist"


def test_claude_md_holds_no_status_entries():
    status = _text(CLAUDE).split("\n## Status\n", 1)[1].split("\n## ", 1)[0]
    entries = [line for line in status.splitlines() if re.match(r"\s*(#|[-*+] |\d+[.)] )", line)]
    assert not entries, (
        f"CLAUDE.md has status entries again: {entries}. The Status section is only the rule; put each "
        "entry into a note of its own, dev/status/YYYY-MM-DD-<topic>.md."
    )


def test_notes_are_not_loaded_with_claude_md():
    """Claude Code loads the instruction files at the start (CLAUDE.md, CLAUDE.local.md, .claude/CLAUDE.md,
    AGENTS.md, .claude/rules/ without `paths`) with every @path they import outside code spans and fenced
    blocks, and a folder's CLAUDE.md or AGENTS.md once it works in that folder
    (code.claude.com/docs/en/memory, read 2026-12-14). No note may come in either way."""
    starts = [ROOT / n for n in ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".claude/CLAUDE.md", ".claude/AGENTS.md")]
    rules = ROOT / ".claude" / "rules"  # files there without `paths` load at the start
    for source in [*starts, *(sorted(rules.rglob("*.md")) if rules.is_dir() else [])]:
        if not source.is_file():
            continue
        text = re.sub(r"(?s)```.*?```|`[^`\n]*`", "", _text(source))
        imports = re.findall(r"@\S*?dev[/\\](?:\.[/\\])*status\S*", text, flags=re.IGNORECASE)
        assert not imports, (
            f"{source.relative_to(ROOT)} imports {imports}, which loads it into every session; "
            "name notes in backticks instead"
        )
    for path in NOTES.rglob("*"):
        assert path.name.lower() not in ("claude.md", "claude.local.md", "agents.md"), path


def test_claude_md_stays_small():
    size = len(_text(CLAUDE))
    assert size <= MAX_CLAUDE_MD, (
        f"CLAUDE.md has {size} characters, more than {MAX_CLAUDE_MD}. Assistants read it whole at the start "
        "of every session (Claude Code warns from 40,000). The maintainer moves out or shortens what is no rule."
    )


def test_the_notes_folder_stays_browsable():
    assert len(_notes()) <= MAX_NOTES, (
        f"dev/status/ has more than {MAX_NOTES} notes, and GitHub lists at most 1,000 entries of a folder. "
        "Move older notes into a folder per month and adjust this test."
    )


def test_the_archive_stays_as_it_was_moved():
    digest = hashlib.sha256(_text(ARCHIVE).encode("utf-8")).hexdigest()
    assert digest == ARCHIVE_SHA256, (
        "dev/status/archive-until-2026-12-14.md changed. It keeps CLAUDE.md's old status entries as they "
        "were; put a correction into a new note that names the entry. Only the maintainer changes the "
        "archive (for example to remove private data), says so in a note and updates ARCHIVE_SHA256."
    )
