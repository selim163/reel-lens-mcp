"""Starts the reel-lens MCP server installed from PyPI (see ../pyproject.toml).

First, reel_lens.updater takes a newer yt-dlp that a background check prepared on an earlier start,
but only when no other instance of the extension runs, and starts the next check. It comes first
because it may replace yt-dlp, which the server must not have loaded yet.
"""

from pathlib import Path

from reel_lens.updater import start

start(Path(__file__).resolve().parents[1])

from reel_lens.server import main

main()
