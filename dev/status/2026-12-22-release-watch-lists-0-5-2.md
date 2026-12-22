# 2026-12-22, release watch lists 0.5.2

- `.github/release-watch/expected.json` lists 0.5.2: release id 493336608, published 2026-12-22 18:33 UTC, a plain tag `v0.5.2` on `85f7a29` (the merge of #158 on `main`), four files (wheel, sdist, `reel-lens.mcpb` and the SBOM). Each SHA-256 is GitHub's `digest` of the file and was computed again from the downloaded file; PyPI lists the same two for wheel and sdist. GitHub marks the release immutable and "Latest". `test_expected_lists_the_releases_as_measured` pins the new entry.
- A run of `scripts/release_watch.py check` against the live data with this entry: no alarm and one note, `ruleset_unlisted` (tag ruleset 30146096 exists since 2026-12-21 and `tag_rulesets` is still empty).
- Without this entry the watch raises an alarm from 2026-12-25 18:33 UTC on, 72 hours after the release was published.
- Not tested from here: `gh attestation verify` and `gh release verify`; this build environment does not reach Sigstore's servers. The scheduled runs do both for a release that is not listed yet.

Open:

- Put tag ruleset 30146096 with its fields into `tag_rulesets`, so that a change to it is an alarm and not only a note.
