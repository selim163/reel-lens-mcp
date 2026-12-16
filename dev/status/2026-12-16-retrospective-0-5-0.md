# 2026-12-16, retrospective 0.5.0

The first retrospective after a release (`dev/retrospective.md`), over the work from 0.4.0 to 0.5.0, and three changes it led to.

Figures (`python scripts/ci_report.py --since v0.4.0 --until 2026-12-16T18:30 --release v0.5.0 --logs`; from 2026-12-05 12:34 UTC, 1,083 workflow runs, 12,456 jobs, 118 failed jobs):

| Figure | Value |
|---|---|
| CI runs green at the first attempt with the 35 jobs of today's matrix | 22 (of 467 green runs; the matrix grew from 7 to 35 jobs) |
| Their wall-clock time, p50 and p90 | 19.3 and 44.4 min |
| Their macOS job minutes, p50 | 54.9 min |
| The job that ended last | an Intel Mac job in at least 19 of 22 (fresh-install with cryptography 9, the Intel `test` jobs 10); it waited p50 12.9 min for a runner |
| Job minutes per runner | macos-15-intel 9,524, windows-latest 9,087, macos-26 6,866, ubuntu-24.04 6,828, windows-11-arm 1,261, macos-15 256 |
| Queue per job, p50 / p90 / max | macos-15-intel 5.6 / 33.3 / 79.8 min, macos-26 6.0 / 32.6 / 89.4 min, Linux and Windows p50 under 0.5 min |
| Intel Mac `test` jobs, median | 459 to 498 s, of which the install step 157 to 168 s (cryptography built from source in every job) |
| `fresh-install` on Intel Macs, median | 314 and 347 s: `pip install mcp` for the check's client 159 s (cryptography again), the documented command 153 s |
| Release run 49867899596 | green at the first attempt: CI 13.1 min (last: `test (macos-15-intel, 3.12)`), PyPI approval 1.4 min, 15.9 min in all |
| Failed jobs on main, on a schedule or for a tag | 6, each with a known cause: the espeak-ng mirror (fixed by #76), the real Whisper test before #84, a PyPI download timeout, the weekly Python support check reporting new Windows ARM64 wheels (its purpose), the UNC path test on Windows (draft #140), the deadline test of #136 on an Intel Mac (being fixed in tests only) |
| Open pull requests that no longer merged, 2026-12-16 before Codex updated them | 13 of the 15 by Codex (#93 to #123); all conflict in `CHANGELOG.md` and `CLAUDE.md`, 9 only there |

Changed:

- Intel Macs build cryptography once per runner image and Python: `scripts/ci_install.py --keep-built` points uv's cache at a folder the job keeps with `actions/cache` (restore and save at the same pinned SHA as before) and prunes it with `uv cache prune --ci`, which keeps only wheels built from source; a job saves only when uv built something. Checked locally with uv 0.13.13: a wheel built once was kept and the next install built nothing. A branch reads only its own and `main`'s caches, so a pull request can't put a wheel into `main`'s jobs. A tag run reads `main`'s too, so a release run restores no cache at all (see the review below). Estimate, not a measurement: with a cache hit the three Intel `test` jobs save about 130 to 160 s each and `fresh-install` about 154 s, together about 9 to 10.5 of the 54.9 macOS minutes of a run; the wall-clock time depends more on the queue for Intel runners.
- `fresh-install` no longer installs `mcp` into the runner's Python: its MCP client runs with `python -c` in the environment `uvx` installed for the documented command, which already has `mcp`. The command itself still starts from empty folders on a computer without Python.
- Changelog lines are files in `changelog.d/` (`scripts/changelog.py`); a release moves them and the lines under Unreleased into `CHANGELOG.md`, and `release_notes.py` refuses a release while any wait. Lines already under Unreleased stay valid, so pull requests written the old way still work.
- The retrospective is part of releasing (step 4 in `CLAUDE.md`): `dev/retrospective.md` and `scripts/ci_report.py` (standard library, read-only through `gh api`), tested offline with a fake GitHub API.
- Checked: `uv run --extra dev pytest -q` on Linux with Python 3.13; zizmor 1.33.1 offline, no findings.
- Independent review, round 1 on 9389624: PASS with two conditions, both met. B1: `release.yml` runs `ci.yml` for the tag, and a tag run reads `main`'s caches, which pushes to `main`, the nightly run and runs by hand on `main` can write; restoring an entry doesn't check what its archive holds, so code that ran once there could run again in the run that publishes and replace its `dist` artifact (zizmor doesn't follow the reusable workflow). The Whisper model cache of `whisper` and `whisper-windows` had the same path. Now no job of a tag run restores or saves a cache (`test_a_release_run_restores_no_cache`, which failed before): a release run fetches the tiny model from Hugging Face (its files are checked against pinned SHA-256s, 78 MB, three jobs) and builds cryptography three times again. `gate.yml`, which holds the gate app's key, restores none. B2: a line under Unreleased that looked like a link definition (`[x]: url`) dropped itself and every line after it; now only the link list at the end of the file is left out, and only when Unreleased is the last section (regression tests failed before; the reviewer's 3,000 random cases and edge cases pass). From its notes: blank lines inside a line's paragraphs stay (H1), and `check` names entry files whose name starts with a dot (H5). Its H3 stays as it is: the check's client now uses the `mcp` of the installed environment instead of the newest one, so a newer client against the installed server is no longer tried; what a new user runs is.

Not measured yet: the Intel Mac jobs with a cache hit (the first run on a branch misses and saves; the second reads it), and whether every macOS image sets `ImageOS` and `ImageVersion` (without them the key says `unknown`, which still works but shares the cache between images).

Open:

- After the merge, run `ci_report.py` again with `--compare` on the figures above: Intel `test` install step, `fresh-install` on Intel Macs, macOS minutes per run, wall-clock time.
- `.github/gate/gate.py` tiers unknown paths S3, so a pull request with a `changelog.d/` file comes out S3 where the same line in `CHANGELOG.md` is S0.
- `tests/test_updater.py::test_a_check_ends_with_the_server_that_started_it` failed 11 times on Windows (`assert 'busy' == 'ready'`, 2026-12-08 to 2026-12-14), also in pull requests that did not touch the updater. Probable cause, not reproduced: Windows releases the lock of a killed process some time after it ended (LockFileEx, Remarks), so the next check can still find `check.lock` taken.
- `CLAUDE.md` has 49,216 of its 50,000 characters.
- A release run can fail on a Hugging Face rate limit now that it fetches the model (seen once in the 1,156 runs from 2026-12-05 on: a `whisper` job on 2026-12-05 with HTTP 429); then re-run that job, before anything is published.
