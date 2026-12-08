"""Static checks that run with the tests, configured in pyproject.toml ([tool.ruff.lint]).

Rule T20 rejects print() and pprint() in src/: stdout carries the MCP protocol, so code there
logs through reel_lens.log.log(), which writes to stderr.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_ruff():
    result = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--no-cache", "--output-format", "concise", "."],
        cwd=ROOT, capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_shared_claude_code_settings_only_forbid():
    """.claude/settings.json applies to everyone who opens the repo in Claude Code. It may only
    deny (token and credential reads, deleting the repo); allow rules belong in personal settings."""
    import json

    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert set(settings) <= {"$schema", "permissions"}
    assert set(settings["permissions"]) == {"deny"}
    deny = settings["permissions"]["deny"]
    for command in ("gh auth token *", "* --show-token", "* --show-token *", "git credential fill *", "gh repo delete *"):
        assert f"Bash({command})" in deny and f"PowerShell({command})" in deny, command


def test_personal_claude_code_settings_stay_out_of_the_sdist():
    """Claude Code keeps personal settings in .claude/settings.local.json. hatchling packs every
    file of the project into the sdist unless .gitignore names it, so a local `uv build` took that
    file along until it was listed there; the shared .claude/settings.json must still ship."""
    from fnmatch import fnmatch

    # Only trailing blanks are dropped: git and hatchling read leading ones as part of the pattern.
    lines = [line.rstrip() for line in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()]
    patterns = [line for line in lines if line and not line.startswith("#")]
    assert ".claude/settings.local.json" in patterns
    for pattern in patterns:
        if pattern.startswith("!"):
            # A negation would put the personal file back into the sdist.
            negated = pattern[1:].strip("/")
            assert not any(fnmatch(p, negated) for p in (".claude/settings.local.json", "/.claude/settings.local.json")), pattern
            assert "settings.local" not in pattern, pattern
            continue
        # fnmatch's * also crosses "/", so this errs on the side of flagging a pattern; the paths
        # with a leading "/" let "**/" match at the top as in gitignore. Escapes are not modelled.
        bare = pattern.strip("/")
        for path in (".claude", ".claude/settings.json", "settings.json"):
            assert not (fnmatch(path, bare) or fnmatch("/" + path, bare)), f"{pattern} drops the shared .claude/settings.json"
