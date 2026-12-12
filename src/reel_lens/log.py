"""Messages for people go to stderr, because stdout carries the MCP protocol."""

from __future__ import annotations

import sys


def log(message: str, source: str = "reel-lens") -> None:
    """The only print() in src/: ruff's rule T20 rejects any other (see pyproject.toml)."""
    stream = sys.stderr
    if stream is None or stream is sys.stdout:
        return  # print(file=None) would write to the MCP channel.
    try:
        print(f"[{source}] {message}", file=stream, flush=True)  # noqa: T201
    except (OSError, ValueError):
        pass  # The host closed its log stream. Keep serving requests.
