# 2026-12-30, release preparation for 0.6.0

- Version 0.6.0 in `pyproject.toml`, `src/reel_lens/__init__.py`, `server.json` (twice), `extension/manifest.json`, `extension/pyproject.toml` (version and pin) and `uv.lock` (only the project's own version line), and the changelog section `## [0.6.0] - 2026-12-30` with its compare link below an empty Unreleased section.
- Checked: compared line by line with the state before, on which the full test runs were made. Nothing but these lines and this note differs.
- Not tested: a release run itself (only the tag starts it).

Open:

- After the release: the 0.6.0 entry in `.github/release-watch/expected.json` within 72 hours.
