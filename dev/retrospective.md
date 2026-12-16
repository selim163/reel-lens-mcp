# Retrospective after a release

After every release, look back at how the work since the previous one went: CI, tests, the release
run and the way changes reached `main`. The aim is improvements that are measured, never a cheaper
CI that checks less.

## 1. Figures

```
git fetch --tags
python scripts/ci_report.py --since v<previous> --release v<new> --logs --json new.json --out new.md
```

It needs `gh` signed in with read access and takes about two minutes for a thousand runs. To compare,
run it once more for the window before (`--since v<before previous> --until v<previous>` into
`old.json`) and add `--compare old.json`: GitHub keeps the run and job data, only logs expire (90 days
by default). A tag's window starts at its commit, not at the tag push.

## 2. What to look at

- The release run: green at the first attempt, how long its CI part took and which job ended last,
  how long the PyPI approval waited.
- Every failed job outside pull requests (main, schedules, the release) needs a known cause: a network
  timeout, a flake with an owner, or a bug with an issue or a fix. A failure nobody explains is a
  finding.
- Every flake candidate (failed, then green on the same commit): its owner and fix or an explanation.
  Never make it pass by retrying until it is green or by loosening a bound.
- The critical path of a green run: which job ended last, how long it waited for a runner, macOS
  minutes per run (GitHub's free plan runs 5 macOS jobs at a time for the whole account,
  docs.github.com/en/actions/reference/limits, read 2026-12-16).
- The slowest steps: source builds, downloads, caches that missed.
- What GitHub noted on the release run and the newest green run on `main` (deprecations, capacity).
- Outside the report: Dependabot and code scanning alerts, the `security` job, the weekly
  `python-support` and Monday `lock` runs, the nightly run, open pull requests that no longer merge
  (`git merge-tree --write-tree origin/main origin/<branch>`) and how long they have waited.
- The process: what needed the maintainer, what waited on whom, what went wrong during the release,
  and what earlier decisions cost.

## 3. Improvements

- One change per improvement, measured before and after the same way (the report with `--compare`,
  or a measurement in the change itself), with a regression test where code changes, and an
  independent review.
- Never trade test coverage, platforms, security checks or the strictness of a test for time.
- No paid services.

## 4. The note

Write `dev/status/<date>-retrospective-<version>.md` (`retrospective-0-5-0`, for example) with the
figures the next retrospective compares (wall-clock p50 and p90 of a green run, macOS minutes per
run, job minutes and queue per runner, failed jobs outside pull requests with their causes, flake
candidates, the release run's phases), what changed, what was not measured, and what is open.
