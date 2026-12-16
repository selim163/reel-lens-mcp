# Changelog entries

Every change that users, contributors or the release notice gets its line for `CHANGELOG.md` as a file
of its own here, instead of a line under "Unreleased" in `CHANGELOG.md`, so pull requests that run
side by side don't collide there.

- Name: `<topic>.<kind>.md`, with a short topic of lower-case letters, digits and `-`, and one of the
  kinds `security`, `added`, `changed`, `deprecated`, `removed`, `fixed`, `documentation` or `release`.
  Example: `cookie-file-read-only.security.md`.
- Content: one or more lines that each start with `- `, written as they will appear in
  `CHANGELOG.md`: what changed for the user, and the pull request number at the end once it is known.
- `python scripts/changelog.py check` (also part of the tests) says what it can't use.

When a version is released, `python scripts/changelog.py release X.Y.Z` moves these lines, and any
lines already under "Unreleased", into the new section of `CHANGELOG.md` and deletes the files here.
