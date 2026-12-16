"""Changelog entries as files (scripts/changelog.py): their form, and how a release moves them and
the lines already under Unreleased into CHANGELOG.md without losing one."""

from __future__ import annotations

import datetime
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/selim163/reel-lens-mcp"


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


changelog = load_script("changelog")
release_notes = load_script("release_notes")
DAY = datetime.date(2027, 1, 2)

BEFORE = f"""# Changelog

Intro.

## [Unreleased]

### Fixed

- An old fix someone put here. #200
- A second one,
  over two lines. #201

### Notes

- A kind of its own stays.

## [1.1.0] - 2027-01-01

### Added

- Older.

[Unreleased]: {REPO}/compare/v1.1.0...HEAD
[1.1.0]: {REPO}/releases/tag/v1.1.0
"""


def write(folder: Path, name: str, text: str) -> Path:
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def test_entries_in_the_repository_can_be_released():
    assert changelog.check() == []
    for entry in changelog.entries():
        assert entry.kind in changelog.KINDS and entry.lines


def test_release_keeps_every_unreleased_line_and_adds_the_entries(tmp_path):
    folder = tmp_path / "changelog.d"
    write(folder, "README.md", "How to write an entry.\n")
    write(folder, "zebra.fixed.md", "- Zebra fix. #210\n")
    write(folder, "apple.fixed.md", "- Apple fix. #209\n\n")
    write(folder, "tokens.security.md", "- A token no longer reaches the log. #211\n- And not the error. #211\n")
    write(folder, "faster.release.md", "- CI is faster. #212\n")
    found = changelog.entries(folder)
    assert [e.path.name for e in found] == ["apple.fixed.md", "faster.release.md", "tokens.security.md", "zebra.fixed.md"]
    after = changelog.release(BEFORE, found, "1.2.0", DAY)
    assert after == f"""# Changelog

Intro.

## [Unreleased]

## [1.2.0] - 2027-01-02

### Security

- A token no longer reaches the log. #211
- And not the error. #211

### Fixed

- An old fix someone put here. #200
- A second one,
  over two lines. #201
- Apple fix. #209
- Zebra fix. #210

### Release

- CI is faster. #212

### Notes

- A kind of its own stays.

## [1.1.0] - 2027-01-01

### Added

- Older.

[Unreleased]: {REPO}/compare/v1.2.0...HEAD
[1.2.0]: {REPO}/compare/v1.1.0...v1.2.0
[1.1.0]: {REPO}/releases/tag/v1.1.0
"""
    notes = release_notes.section(after, "1.2.0")
    assert notes.startswith("### Security\n\n- A token") and notes.endswith(f"Full changelog: {REPO}/compare/v1.1.0...v1.2.0\n")
    assert release_notes.section(after, "1.1.0").startswith("### Added\n\n- Older.")


def test_the_real_changelog_takes_a_release(tmp_path):
    """CHANGELOG.md itself has the Unreleased section and link the release needs."""
    real = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    previous = changelog.HEADING.findall(real)[1]
    entry = changelog.read_entry(write(tmp_path / "changelog.d", "one.fixed.md", "- One. #1\n"))
    after = changelog.release(real, [entry], "99.0.0", DAY)
    assert release_notes.section(after, "99.0.0") == f"### Fixed\n\n- One. #1\n\nFull changelog: {REPO}/compare/v{previous}...v99.0.0\n"
    assert f"[Unreleased]: {REPO}/compare/v99.0.0...HEAD\n[99.0.0]: {REPO}/compare/v{previous}...v99.0.0\n" in after
    assert after.count("\n## [") == real.count("\n## [") + 1


def test_release_with_only_entries_or_only_unreleased_lines(tmp_path):
    empty = BEFORE.split("### Fixed")[0] + BEFORE[BEFORE.index("## [1.1.0]"):]
    folder = tmp_path / "changelog.d"
    write(folder, "one.added.md", "- One. #1\n")
    only_entries = changelog.release(empty, changelog.entries(folder), "1.2.0", DAY)
    assert "## [Unreleased]\n\n## [1.2.0] - 2027-01-02\n\n### Added\n\n- One. #1\n\n## [1.1.0]" in only_entries
    only_lines = changelog.release(BEFORE, [], "1.2.0", DAY)
    assert "### Fixed\n\n- An old fix someone put here. #200\n- A second one,\n  over two lines. #201\n\n### Notes" in only_lines
    plain = BEFORE.replace("### Fixed\n\n", "").replace("### Notes\n\n", "")
    assert "## [1.2.0] - 2027-01-02\n\n- An old fix someone put here. #200\n" in changelog.release(plain, [], "1.2.0", DAY)


@pytest.mark.parametrize(
    ("text", "version", "message"),
    [
        (BEFORE, "1.1.0", "already has a section for 1.1.0"),
        (BEFORE, "v1.2.0", "is not X.Y.Z"),
        (BEFORE, "1.2", "is not X.Y.Z"),
        (BEFORE, "1.２.0", "is not X.Y.Z"),
        (BEFORE.replace("## [Unreleased]", "## Unreleased"), "1.2.0", "no '## \\[Unreleased\\]' section"),
        (BEFORE.split("### Fixed")[0] + BEFORE[BEFORE.index("## [1.1.0]"):], "1.2.0", "nothing to release"),
        (BEFORE.replace("[Unreleased]: ", "[Unreleased]:  "), "1.2.0", "no '\\[Unreleased\\]: "),
    ],
)
def test_release_refuses(text, version, message):
    with pytest.raises(ValueError, match=message):
        changelog.release(text, [], version, DAY)


def test_a_line_that_looks_like_a_link_definition_is_kept_with_what_follows():
    """Found in review: the parser took `[x]: url` under Unreleased for the link list at the end of
    the file and dropped it and every line after it, without a word."""
    text = BEFORE.replace(
        "- An old fix someone put here. #200\n",
        "- An old fix someone put here. #200\n[note]: https://example.org\n- Two, after a link-like line. #202\n",
    )
    after = changelog.release(text, [], "1.2.0", DAY)
    section = after.split("## [1.2.0]")[1].split("## [1.1.0]")[0]  # release notes leave link definitions out
    for line in ("[note]: https://example.org", "- Two, after a link-like line. #202", "- A kind of its own stays."):
        assert section.count(line) == 1, line
    assert after.endswith(f"[1.2.0]: {REPO}/compare/v1.1.0...v1.2.0\n[1.1.0]: {REPO}/releases/tag/v1.1.0\n")


def test_unreleased_as_the_last_section_leaves_the_link_list_at_the_end():
    text = f"# Changelog\n\n## [Unreleased]\n\n### Fixed\n\n- One. #1\n\n[Unreleased]: {REPO}/compare/v1.0.0...HEAD\n"
    after = changelog.release(text, [], "1.1.0", DAY)
    assert after == (
        "# Changelog\n\n## [Unreleased]\n\n## [1.1.0] - 2027-01-02\n\n### Fixed\n\n- One. #1\n\n"
        f"[Unreleased]: {REPO}/compare/v1.1.0...HEAD\n[1.1.0]: {REPO}/compare/v1.0.0...v1.1.0\n"
    )


def test_a_line_with_a_paragraph_of_its_own_keeps_its_blank_line():
    text = BEFORE.replace("- A kind of its own stays.\n", "- A kind of its own stays.\n\n  With a second paragraph.\n")
    section = release_notes.section(changelog.release(text, [], "1.2.0", DAY), "1.2.0")
    assert "- A kind of its own stays.\n\n  With a second paragraph.\n" in section


def test_check_names_files_that_start_with_a_dot(tmp_path):
    """release and release_notes leave them out, so a misnamed entry would be missing without a word."""
    folder = tmp_path / "changelog.d"
    write(folder, ".faster.release.md", "- Faster.\n")
    (problem,) = changelog.check(folder)
    assert problem.startswith(".faster.release.md") and "starts with a dot" in problem


@pytest.mark.parametrize(
    ("name", "text", "message"),
    [
        ("faster.md", "- Faster.\n", "name it <topic>.<kind>.md"),
        ("faster.improved.md", "- Faster.\n", "name it <topic>.<kind>.md"),
        ("Faster.changed.md", "- Faster.\n", "name it <topic>.<kind>.md"),
        ("faster.changed.txt", "- Faster.\n", "name it <topic>.<kind>.md"),
        ("faster.changed.md", "\n\n", "empty"),
        ("faster.changed.md", "Faster.\n", "line 1: every line is one entry"),
        ("faster.changed.md", "- Faster.\n### Fixed\n", "line 2: every line is one entry"),
        ("faster.changed.md", "- Faster.\n  and more.\n", "line 2: every line is one entry"),
        ("faster.changed.md", "-  \n", "line 1: every line is one entry"),
    ],
)
def test_check_names_what_release_would_not_take(tmp_path, name, text, message):
    folder = tmp_path / "changelog.d"
    write(folder, name, text)
    (problem,) = changelog.check(folder)
    assert problem.startswith(name) and message in problem
    with pytest.raises(ValueError, match=re.escape(message)):
        changelog.read_entry(folder / name)


def test_check_reports_a_file_that_is_no_utf8(tmp_path):
    folder = tmp_path / "changelog.d"
    folder.mkdir()
    (folder / "bytes.fixed.md").write_bytes(b"- caf\xe9\n")
    (problem,) = changelog.check(folder)
    assert problem.startswith("bytes.fixed.md: ")


def test_main_releases_and_deletes_the_entries(tmp_path, capsys):
    folder, text = tmp_path / "changelog.d", tmp_path / "CHANGELOG.md"
    text.write_text(BEFORE, encoding="utf-8")
    readme = write(folder, "README.md", "How to write an entry.\n")
    entry = write(folder, "one.added.md", "- One. #1\n")
    args = ["--changelog", str(text), "--entries", str(folder)]
    assert changelog.main([*args, "check"]) == 0
    assert "1 entries in changelog.d/" in capsys.readouterr().err
    assert changelog.main([*args, "release", "1.2.0", "--date", "2027-01-02"]) == 0
    assert not entry.exists() and readme.exists()
    assert "## [1.2.0] - 2027-01-02\n\n### Added\n\n- One. #1\n" in text.read_text(encoding="utf-8")
    with pytest.raises(SystemExit, match="already has a section for 1.2.0"):
        changelog.main([*args, "release", "1.2.0"])
    write(folder, "bad.md", "- x\n")
    before = text.read_text(encoding="utf-8")
    with pytest.raises(SystemExit, match="1 entry file\\(s\\) in changelog.d/ can't be used"):
        changelog.main([*args, "release", "1.3.0"])
    assert text.read_text(encoding="utf-8") == before


def test_release_date_defaults_to_today_in_utc(tmp_path, monkeypatch):
    folder, text = tmp_path / "changelog.d", tmp_path / "CHANGELOG.md"
    text.write_text(BEFORE, encoding="utf-8")
    write(folder, "one.added.md", "- One. #1\n")
    changelog.main(["--changelog", str(text), "--entries", str(folder), "release", "1.2.0"])
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    assert f"## [1.2.0] - {today}\n" in text.read_text(encoding="utf-8")


def test_script_checks_the_repository_when_started():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "changelog.py"), "check"], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "" and "entries in changelog.d/" in result.stderr
