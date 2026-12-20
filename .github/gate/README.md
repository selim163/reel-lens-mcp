# Merge gate (report mode)

`gate.py` decides, for every open pull request against `main`, what a merge would still need,
and `.github/workflows/gate.yml` writes the answer as a neutral check run named
`reel-lens-gate-shadow` on the pull request's head. It is stage 1 of the maintainer's approval
policy: the gate only reports. It never merges, approves, comments, labels or writes a required
check, and it never runs code from a pull request. Every merge stays with the maintainer.

## What it looks at

- **Tier**, from the changed paths: an allowlist, and anything not listed is S3. A tier is only
  ever raised.
  - S0: prose in README files, `docs/*.md`, `CHANGELOG.md` and status notes in `dev/status/`, outside code
    blocks and HTML. A line that names a setting, an environment variable or a home path,
    addresses assistants, agents or the next session, or holds a command makes it S2.
  - S1: test files whose change passes a strict AST rule. S1 never merges automatically.
  - S2: the server, scripts, images, `CONTRIBUTING.md`, `docs/examples.md`, and the tests that
    guard CI, packaging and docs.
  - S3: `.github/` (workflows and this gate), the extension, project and packaging files
    (`pyproject.toml`, `uv.lock`, `LICENSE`, `SECURITY.md`, ...), `tests/conftest.py`, agent
    instruction files anywhere, and everything unknown.
- **CI**: every `ci.yml` run on the head, whatever pull request started it, must be complete and
  green, and one must belong to this pull request with base `main`.
- **Review signals**: only identities agents can't write as count, one each: a `reel-lens-review`
  check run of the gate app, bound to this pull request and commit, and the Codex bot.
  Comments, reviews, labels or approvals from the maintainer's account never count, because
  automated sessions act under it too.
- **Binding**: the head's tree must equal the reviewed commit merged onto `main`, nothing more.

The check shows the verdict for stage 1 (always "needs the maintainer" or "blocked") and what
stage 2 would say. Stage 2, where an S0 change with a trusted signal, green CI, a 24 hour
objection window and a daily cap could merge by itself, is not set up and needs the
maintainer's separate approval.

## Rights

- Job `decide` reads with the workflow's own token (`actions`, `checks`, `contents`, `issues`,
  `pull-requests`: read).
- Job `report` takes the key of the reel-lens-gate GitHub App from the environment `gate`, which
  only `main` may use, and mints a token limited to `checks: write`.

## Stop

- Set the repository variable `GATE_HALT` to `1`: both jobs are skipped.
- Disable the workflow "Gate" in the Actions tab.
- Suspend the app's installation: no token can be minted.

## Run it locally

```
python -I .github/gate/gate.py --pr 136          # JSON on stdout; needs gh and a clone
python -m pytest -q .github/gate/test_gate.py    # offline tests, Linux or macOS
```

CI job `gate-tests` runs these tests; `tests/test_ci.py` holds `gate.yml`'s triggers and rights in place.
