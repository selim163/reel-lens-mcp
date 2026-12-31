# 2026-12-30, setup names the Codex CLI commands

- `setup chatgpt` ends with the finished `codex plugin add reel-lens@<name>` for people who use only the Codex CLI, `--remove` with the matching `codex plugin remove`. The name comes from the marketplace file and can be somebody else's text, so a name Codex refuses (anything but A-Z, a-z, 0-9, `-` and `_`) gets into no command.
- Why: after `setup chatgpt --remove`, Codex CLI 0.180.0 went on starting reel-lens from its own copy, and `codex plugin list` no longer showed it. `codex plugin remove` ends that, also after `--remove`. Tried on Linux without internet and without an account, with seven marketplace names.
- Checked: each of the three new tests turns red when its rule is broken.

Open:

- Not tried on Windows and macOS, and not with a plugin installed in the desktop app.
