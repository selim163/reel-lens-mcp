# 2026-12-30, six more apps in the setup guide

Written by Gemini (Google Antigravity) and Codex (OpenAI) on tasks from Claude, read line by line and joined by Claude. Closes #165 and #168 to #172.

- `docs/clients.md`: new sections for Antigravity, Kilo Code, Factory Droid, Amp, TRAE and Cherry Studio; a section "When reel-lens doesn't connect" (where nine apps show the reason, and what the messages mean); Windsurf, Zed, Goose, Kiro and OpenCode 1 brought up to date; how to install the plugin with only the Codex CLI. Two sentences on long videos corrected for 0.6.0, which answers after about 25 seconds: only a long download can still run into an app's limit.
- `tests/test_clients.py` holds the new sections to their apps' schemas, and the two Codex commands to the names the installer writes.
- Six more tests by Codex: a gap of exactly two frame slots, a transcript exactly at its limit, the extension's update changes only yt-dlp, `setup chatgpt` prints the marketplace's name, and two for `scripts/check_python_support.py` (the weekly check stops when uv fails, and turns red only when the table changed). Each fails when the line it guards is changed.
- Tried without an account and without internet, on Linux: the commands and the error messages in Claude Code 2.1.357, Gemini CLI 0.74.1, Qwen Code 0.31.0, OpenCode 1.19.6, Kilo CLI 7.11.3 and Droid 1.40.0, and `codex plugin add` in Codex CLI 0.180.0.
- Read on the vendors' pages only, 23 and 24 December: Antigravity, Amp beyond its entry in the file, TRAE, Cherry Studio, Windsurf, Zed, Goose, Kiro, Cursor, VS Code and Claude Desktop.
- After an independent review: the guide says to add only the entry to a file that already exists, because some of these files hold all of the app's settings, and that Droid 1.40.0 replaces a file with a typo on the next `droid mcp add` (measured by the reviewer). `tests/test_clients.py` now also holds the start limit and the scope of the Kiro command.

Open:

- Nobody has watched a video in the six new apps yet, and none of it was tried on Windows or macOS.
- `setup chatgpt` could print the command for the Codex CLI itself.
