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
