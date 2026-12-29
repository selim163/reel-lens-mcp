# 2026-12-23, a test that hangs in CI

From the first review of `scripts/ci_tests.py` (see `2026-12-23-tests-four-files-at-a-time.md`).

- The script takes `--minutes N`. After that time it ends what still runs, prints what those files had written, names them and the files that had no turn, and fails. Files that were done keep their results in the log. CI uses 35 minutes in the jobs `test` and `latest` (the job's own limit is 45) and 20 in `lowest` (30); `test_the_tests_end_themselves_before_the_job_is_ended` holds ten minutes between the two for the setup, which takes 2 to 4.
- Why: a job that is out of time is ended by GitHub through the shell around the script. On Linux and macOS the signal does not reach the script, so what a hanging file had written was missing in the log. The job was red before as well.
- Not chosen: `exec python scripts/ci_tests.py` in the workflow, which hands the signal on. It needs bash on Windows too, and there the result of the tests would depend on how that bash passes on an exit code. The time limit is the same on every system and can be tested here.
- Two cases that were right but held by no test have one now: a file whose process is killed fails the run, and so does a file that leaves no coverage data.

From the second review:

- The options for pytest used to stand in the workflow, where a test held the whole line. In the script nothing noticed one that leaves tests out. Now a file with a deselected test fails the run, wherever the option comes from, and a test holds the command.
- `-rfEs` names what was skipped and why, and every failed test in a line that starts with FAILED, as pytest does by itself. Some tests of the memory limits run on Windows or on macOS alone, and only the log there can show that they did.
- Six tests of `tests/test_streams.py` took the number of threads from the computer they ran on and were red with fewer than four cores, as on GitHub's Macs with Apple silicon. They set it themselves now. The file passes with one and with three cores (`PYTHON_CPU_COUNT=3 taskset -c 0-2`).

## Not tested

- GitHub's own machines, as in the note named above.
