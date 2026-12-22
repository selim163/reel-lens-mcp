# 2026-12-22, release preparation for 0.5.2

- Version 0.5.2 in `pyproject.toml`, `src/reel_lens/__init__.py`, `server.json` (twice), `extension/manifest.json`, `extension/pyproject.toml` (version and pin), the changelog section `## [0.5.2] - 2026-12-22` with its compare link and an empty Unreleased section, and `uv.lock` (only the project's own version line; `uv lock --check` passes).
- The section holds everything since 0.5.1, with the program search and the cleanup of downloads from this pull request, except #151, which only listed 0.5.1 in the release watch. The entry on the program search stands under Security. #141 (Intel Macs) had come without an entry and gets one here, because it changes `extension/pyproject.toml`, which ships in the extension.
- Checked: `scripts/release_notes.py v0.5.2` with the six existing tags gives `latest=true`, `prerelease=false` and notes ending in the compare link.
- Not tested: a release run itself (only the tag starts it).

Open:

- The date in the changelog section is the planned release day; if the tag comes later, it changes before the merge.
- After the release: the 0.5.2 entry in `.github/release-watch/expected.json` within 72 hours (its release id, the commit of its tag and the SHA-256 of each file).
