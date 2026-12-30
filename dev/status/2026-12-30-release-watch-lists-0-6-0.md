# 2026-12-30, release watch lists 0.6.0

- `.github/release-watch/expected.json` lists 0.6.0: release id 504187597, published 2026-12-30 16:15 UTC, a plain tag `v0.6.0` on `c5aa577` (the merge of #174 on `main`), four files (wheel, sdist, `reel-lens.mcpb` and the SBOM). Each SHA-256 is GitHub's `digest` of the file and was computed again from the downloaded file; PyPI lists the same two for wheel and sdist. GitHub marks the release immutable and "Latest". `test_expected_lists_the_releases_as_measured` pins the new entry (red without it).
- `tests/test_release_watch.py` used 0.6.0 as the made-up "new release" that is not listed yet. With the entry 49 of its tests failed, so the made-up release is now 99.0.0; what the tests check stays the same.
- A run of `scripts/release_watch.py check` against the live data with the entry: one alarm, `ruleset_bypass`, because this build environment reads GitHub as an administrator, who may bypass the ruleset. The scheduled run uses the workflow's own token and gets `never`.
- Without this entry the watch raises an alarm from 2027-01-02 16:15 UTC on, 72 hours after the release was published.
- Checked after the release, on Linux: PyPI, the GitHub release and the MCP Registry name 0.6.0 as the newest; the wheel holds exactly the source of the tag; `uvx --python=3.13 reel-lens-mcp@0.6.0` with an empty cache answers `watch_file` (frames, and with the real `small` model a spoken sentence) and `frames_at` and refuses a link to 127.0.0.1; the published `reel-lens.mcpb` passes `scripts/check_mcpb.py --tag v0.6.0`.
- The release run needed one re-run of two test jobs, both red because a test's own time limit was too tight for a slow machine: `test_whisper_does_not_wait_for_headers_without_end` (oldest versions, Windows; 0.5 s in the test, 10 s in the program) and `test_the_waiting_call_returns_soon_after_the_first` (Intel Mac, Python 3.11; 1.54 s, allowed 1.5 s). Both passed the second time.
- Measured on Linux with four cores and the `small` model, 0.5.3 against 0.6.0: 10 minutes of speech 175 and 80 s; `watch_file` of a 10 minute video with music and no speech 7.0 and 9.4 s, 20 minutes of such sound 5.7 and 18 s. The longer time without speech comes from listening for sounds, which 0.5.3 did not do (with it switched off, 10 minutes took 6.4 s and 20 minutes 10.4 s), and beyond 10 minutes from listening in parts.
- Not tested from here: `gh attestation verify` and `gh release verify`; this build environment does not reach Sigstore's servers. The published package on Windows and macOS: the release run installed the same wheel there before the upload.

## Open

- Give the two tests above a limit that a slow machine keeps, without weakening what they check.
- Say in the changelog that long videos without speech take longer, and listen for sounds beside the parts in long sound too.
