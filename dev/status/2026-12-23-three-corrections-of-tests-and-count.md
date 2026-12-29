# 2026-12-23, three corrections of tests and count

Three corrections of 2026-12-16 that never reached `main`, checked against today's state. All three were still needed, the
third only in part.

- **A process that ended on Windows** (`tests/test_updater.py`). `test_a_check_ends_with_the_server_that_started_it` found
  `busy` instead of `ready` in 3 of about 1,100 Windows jobs from 12-08 to 12-16. It asked for the exit code, which is
  there before Windows has given back the file locks of the process. Measured in CI on 2026-12-16 (run 49885285001): the
  exit code came first in 4,800 of 4,800 rounds, 0.3 to 0.5 ms before the lock was free (median; 61 to 97 ms beside eight
  busy processes); a wait on the process returned too early in 0 of 5,100. `alive()` waits now, and
  `test_a_process_that_ended_has_given_back_its_file_lock` holds what it relies on. With four test files at a time a
  runner is busier, so the old way would fail more often, not less.
- **Bytes of a download that starts over** (`download.py`, `Budget`). yt-dlp reports how far a file is, so the first report
  of a new try was taken for bytes known already: four tries of 700,000 bytes counted as 2,775,775, and fragments whose
  tries all bring the same bytes in one read as one try. Every read tells the budget now. Whole, compressed, HLS, DASH and
  resumed downloads count in every report as before, with requests and with urllib. With the old formula 9 of the new
  cases fail.
- **Tests of the deadline** (`tests/test_download_budget.py`). `fitting_deadline` (see the note on deadline tests on a busy
  computer) settled where the time was too short to succeed. Left was the other side: a call that ends too late because the
  machine stood still, as in run 49823547254 (9.3 s instead of 1.6 s). `ends_in_time` makes it again, at most twice, only
  when the process was not let run (`ByteSite.stopped`, without the time it computed) and the call was in time without
  that. Every other one fails at once and shows where it was when its time was up. No limit was raised.

Measured on Linux, 4 cores, 23 timed tests: with all processes of the test stopped for 4 s during the first download
1 passed before and 23 now, 22 of them on the second try; with 4 s of computing that lets no other thread run, and with 4 s of
waiting in the call alone, 22 stay red and name the place (the other has a limit of 10 s); beside eight busy programs
23 passed without a second try. A deadline 3 s late in `download.py` turns the same 13 of 17 tests red as before.

`test_the_pause_before_a_retry_doubles_to_its_cap_and_ends_with_the_deadline` failed once on Windows with
`0.5000000000000568 <= 0.5`; it moves a clock now.

Not tested: Windows and macOS since these were put on today's state.

Open:

- `test_one_read_that_times_out_does_not_stop_a_download_above_the_progress_rule` failed once on macos-26 with less than
  64 KB in a second. Cause unknown; perhaps the time a new connection takes, which nothing in the test measures.
- One red run of the updater's lifetime test on 2026-12-10 ("gave up waiting for uv to run under the check") does not fit
  this cause. It has not come back.
