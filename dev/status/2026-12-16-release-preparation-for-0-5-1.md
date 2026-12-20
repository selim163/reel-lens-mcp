# 2026-12-16, release preparation for 0.5.1

- Version 0.5.1 in `pyproject.toml`, `src/reel_lens/__init__.py`, `server.json` (twice), `extension/manifest.json`, `extension/pyproject.toml` (version and pin), the changelog section `## [0.5.1] - 2026-12-17` with its compare link and an empty Unreleased section, and `uv.lock` (only the project's own version line; `uv lock --check` with uv 0.13.13, as in CI, passes, and fails on the old lock).
- The section holds the two Security entries of this pull request. Nothing else changed for users since 0.5.0: #145 and #146 change CI and the repository only.
- Checked: `uv run --extra dev pytest -q` 2003 passed, 5 skipped on Linux with Python 3.13; `scripts/release_notes.py v0.5.1` with the five existing tags gives `latest=true`, `prerelease=false` and notes of 1,025 bytes ending in the compare link.
- Not tested: a release run itself (only the tag starts it).

Open:

- The date in the changelog section is the planned release day; if the tag comes later, it changes before the merge.
- After the release: the 0.5.1 entry in `.github/release-watch/expected.json` within 72 hours (its release id, the commit of its tag and the SHA-256 of each file).
