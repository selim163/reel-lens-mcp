# Release watch

`scripts/release_watch.py`, run by `.github/workflows/release-watch.yml` every six hours on `main`,
compares what is published with `expected.json` in this folder. It only reads: it never changes a
release, a tag, a setting or a file.

## What it compares

- The GitHub releases: each file by SHA-256, the tags and "Latest".
- The files on PyPI.
- The MCP Registry entries, each the same as `server.json` at its tag.
- The tag rulesets and the gate workflow.

Any difference, and anything it can't read, fails the run, and GitHub mails the maintainer. The
whole check has 10 minutes; what is left then counts as unread.

## A release `expected.json` does not list yet

It must prove that `release.yml` made it from a commit on `main`: `gh attestation verify` for
`release.yml`, its tag and that commit, the files GitHub lists, the same wheel and sdist on PyPI,
created by GitHub Actions, and from 0.5.0 an immutable release with GitHub's release attestation.
Then it is a note to add it to `expected.json`, and 72 hours after it was published an alarm until
it is there. The proof shows where the files came from, not that the maintainer wanted the release.

To add a release, a pull request puts it under `releases` as the others are: its release id, the
commit of its tag and the SHA-256 of each file. `tag_rulesets` holds each tag
ruleset by its id, with its fields as GitHub's API gives them (`null` while there is none). After
the maintainer changes a ruleset, a pull request puts the new fields there; until then every run
raises an alarm.

## Issues

Job `alarm-issue` opens an issue per alarm, with fixed sentences only, when the repository variable
`RELEASE_WATCH_ISSUES` is 1. It is not set.

## Tests

`tests/test_release_watch.py` runs the watch offline against a made-up GitHub, PyPI, registry and
gh; `tests/test_ci.py` holds the workflow's trigger, rights and time limits in place. What was
measured and what is not tested is in the status notes `dev/status/2026-12-16-release-watch.md`
and `dev/status/2026-12-16-review-of-146.md`.
