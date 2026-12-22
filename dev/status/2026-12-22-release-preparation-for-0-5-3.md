# 2026-12-22, release preparation for 0.5.3

- Version 0.5.3 in `pyproject.toml`, `src/reel_lens/__init__.py`, `server.json` (twice), `extension/manifest.json`, `extension/pyproject.toml` (version and pin), the changelog section `## [0.5.3] - 2026-12-23` with its compare link and an empty Unreleased section, and `uv.lock` (only the project's own version line; `uv lock --check` passes with uv 0.13.13).
- The section holds everything since 0.5.2 except #155 (review of pull requests) and #159 (release watch), which change nothing in the package.
- Checked: `scripts/release_notes.py v0.5.3` with the seven tags so far gives `latest=true`, `prerelease=false` and notes ending in the compare link.
- Not tested: a release run itself (only the tag starts it).

Open:

- The date in the changelog section is the planned release day; if the tag comes later, it changes before the merge.
- After the release: the 0.5.3 entry in `.github/release-watch/expected.json` within 72 hours.
