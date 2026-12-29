# 2026-12-23, tests four files at a time

CI runs the tests with `scripts/ci_tests.py` instead of one `pytest` for everything (jobs `test` and `lowest` in `ci.yml`, `latest` in `nightly.yml`). The suite has grown to about 4,600 tests, and many of them wait for a clock: one after the other they took 17:22 minutes on a computer with four cores, against 6:05 for 0.5.3 (function review of the joint state, both with coverage).

- Every file of `tests/` gets a pytest process of its own, four at a time, fewer where there are fewer cores (GitHub's Macs with Apple silicon have three), the largest files first. No new dependency, no table of times to keep: a file that ends makes room for the next one.
- No test is left out: `test_every_file_pytest_knows_is_run_once` asks pytest itself for its files and compares. The first full run counted 4,574 passed and 18 skipped, together the 4,592 tests that `pytest --collect-only` lists.
- A file fails the run when pytest does not end with 0, when it holds no test, and also when it ends without a count of tests, as after `os._exit(0)` in the middle. One `pytest` for everything would have come out green there.
- Coverage: each process measures into a file of its own, `coverage combine` joins them, and `coverage report` holds the result to `fail_under` as before. 97.28 % with branches, 97.30 % before.
- Measured here (Linux, 4 cores, with coverage): 323 s. The longest single file, `test_download_budget.py`, takes 160 s.
- Each process has a folder of its own for temporary files, and pytest's cache is off, because it is one file for all.

Time limits of the jobs: `test` 45 minutes (30), `lowest` 30 (20), `nightly.yml` `latest` 45 (20). Calculated from a run of 0.5.3 on GitHub's machines, the suite one file after the other would take about 19 minutes on Windows and Apple silicon, 21 on Windows on ARM and 31 on an Intel Mac, plus 2 to 4 minutes for the setup. The new limits hold even for that, so a slow machine doesn't end a good run; with four files at a time about a third is expected.

## Not tested

- GitHub's own machines: the times there are calculated, and Windows and macOS have not run this script yet.

## Open

- The tests with a deadline have more company on the processor now. Here they passed in every run with four at a time; if one fails on a Mac with three cores, look at that first.
