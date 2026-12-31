# 2026-12-31, crash at the end of the tests

On 2026-12-30 the job `lowest` on windows-latest (main 3527460) went red with an access violation after every test of `test_sheets.py` had passed. The log had only the exit code, because pytest switches its faulthandler off when the tests are over.

- Changed: `scripts/ci_tests.py` starts pytest with `-X faulthandler`, so the log names the threads and the function. Only the pytest process gets it, not the programs the tests start. It writes text into the log and no memory dump.
- Measured on Linux, Python 3.11 with the oldest and 3.13 with the newest versions, with and without `--coverage`: a crash in a test and one while Python ends stand complete in the log, also when the run is out of time, and the count of tests is right.
- Limit: Python switches the faulthandler off late in its own end. A crash after that, in a library that is unloaded, still leaves only the exit code.
- The crash itself did not come back: 0 of 112 runs of that file with the same versions on two runners, 0 of 90 with the newest.

Open: the cause of the crash; the flag has not run on Windows and macOS yet.
