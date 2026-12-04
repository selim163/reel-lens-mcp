"""Messages for people go to stderr, because stdout carries the MCP protocol."""

from __future__ import annotations

import sys


def log(message: str, source: str = "reel-lens") -> None:
    """The only print() in src/: ruff's rule T20 rejects any other (see pyproject.toml)."""
    print(f"[{source}] {message}", file=sys.stderr, flush=True)  # noqa: T201
