# 2026-12-22, release watch lists 0.5.2

- `.github/release-watch/expected.json` lists 0.5.2: release id 493336608, published 2026-12-22 18:33 UTC, a plain tag `v0.5.2` on `85f7a29` (the merge of #158 on `main`), four files (wheel, sdist, `reel-lens.mcpb` and the SBOM). Each SHA-256 is GitHub's `digest` of the file and was computed again from the downloaded file; PyPI lists the same two for wheel and sdist. GitHub marks the release immutable and "Latest". `test_expected_lists_the_releases_as_measured` pins the new entry.
- `tag_rulesets` lists the tag ruleset 30146096 of 2026-12-21 (all tags; create, update, delete and force push only for administrators), so a change to it is an alarm and no longer a note on every run. `test_expected_lists_the_tag_ruleset_as_measured` pins it.
- Found while checking it: GitHub writes a ruleset's `updated_at` in the time zone of the request's `Time-Zone` header, or else of the account (`18:27:13.848Z` and `19:27:13.848+01:00` for one moment). The watch compared the text, so with another time zone, or after a clock change, it would have reported a change nobody made. It now compares the moment (`test_the_time_of_a_tag_ruleset_counts_as_a_moment`, red without the fix).
- A run of `scripts/release_watch.py check` against the live data with both entries: one alarm, `ruleset_bypass`, because this build environment reads GitHub as an administrator, who may bypass the ruleset. The scheduled run uses the workflow's own token.
- Without this entry the watch raises an alarm from 2026-12-25 18:33 UTC on, 72 hours after the release was published.
- Not tested from here: `gh attestation verify` and `gh release verify`; this build environment does not reach Sigstore's servers. The scheduled runs do both for a release that is not listed yet.

- Not tested from here: what GitHub answers the workflow's token on `current_user_can_bypass`. Expected is `never`; no answer gives a note, anything else an alarm.

Open:

- Look at the first scheduled run after the merge for that answer.
