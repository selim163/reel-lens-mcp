# 2026-12-29, threads of small pictures and slow computers

The pull request's first CI run had six red jobs, the second three (the third: `2026-12-29-one-decoder-where-memory-is-short.md`). One cause was in reel-lens (the threads), all others were in the tests.

## Changed

- `sheets._small` has FFmpeg scale with one thread. PyAV 17.1.0 to 18.1.0 leaves four threads behind for every small picture, for as long as the frame it came from is kept; 18.1.1 and newer leave none. The reading process had 500 to 600 threads for the sheets of a long video, and on Linux the room each reserves counts for its limit of memory (5 GB). `test_small_pictures_of_kept_frames_leave_no_threads_behind` fails without the change with PyAV 17.1 and more than one core; with newer versions it passes either way.
- `lowest` on Windows never came to its end. pytest 8.0.0 writes a parameter into the name of its test as a whole, and seven names had 100,000 to 3,000,000 characters. Windows takes 32,767 where pytest puts the name (`PYTEST_CURRENT_TEST`), so the test ends in an error whose lines are as long as the name. GitHub's runner looks for secrets in every line, and that takes 20 minutes for a million characters and grows with the square of the length (actions/runner#4798).
  - `tests/conftest.py` names every text or bytes over 100 characters after its argument, as pytest 9 does by itself. The longest name has 233 characters now.
  - `scripts/ci_tests.py` prints 5,000 characters of a line and says how many more there were. It still counts in the whole text, so what fails and passes is the same.
- A test that hangs says where: `scripts/ci_tests.py` has pytest write down what each thread does once a test has taken five minutes (`faulthandler_timeout`). It doesn't end the test.
- `test_a_call_that_waits_keeps_the_work_going` hung for 30 minutes on macOS (Intel, 3.11). Its second call had to come within half a second of the first; otherwise reel-lens ends the work, as it should, and the stand-in for Whisper waited for good. That test and `test_every_question_keeps_the_work_going` put the clock of `background.py` forward instead of having to be quick, and the stand-in gives up after 30 s.
- More tests depended on how fast the computer is. None checks less than before.
  - `test_the_text_so_far_has_no_gap_and_the_pace_counts_all_parts` looked at the text once the later parts were heard, before the first line had been taken. It waits for both now, and lets its thread end when it fails: three more tests failed only because of that thread.
  - `test_a_site_that_never_gets_to_the_answer_does_not_hold_the_call` gave the site half a second, which was over before the computer had asked it. It is 3 s now, as in the tests next to it; a call that is held takes 20 s.
  - `test_a_portrait_video_too_large_for_the_line_is_given_up_early` allowed 1.5 s for all but the waiting. On a slow computer that is six plain downloads now (`plain_takes`), and a standstill of the machine counts as in the other tests (`ends_in_time`).
  - `test_a_pause_does_not_make_the_line_slow` is made again, at most twice, when the test's own site fell behind.
  - `test_never_more_at_a_time_than_asked_for` gave the parts 0.02 s to overlap. The first ones wait for each other now.
  - `test_no_part_begins_after_an_error_or_the_end` and `test_nobody_asking_ends_all_runs_at_once` have the other parts wait until the end was asked for.
  - `test_the_heartbeat_runs_beside_the_site` counts the time its own process computes, not the time other programs took.
  - `test_a_site_that_drips_does_not_hold_the_call` allowed 4 s for all but the waiting, for nine calls at once. On a slow computer that is as long as nine plain downloads now. Its site may be silent for 20 s, not 3: next to twenty busy programs its thread once got no turn for that long, and the message was that of a silent site.
  - `_scenes` in `tests/test_frames.py` and three tests in `tests/test_sheets.py` give the search for scenes more time than the 3 s it has. The tests of that limit keep it.
  - `test_the_results_are_those_of_the_same_work_in_the_server` compared two searches of 3 s each. On macOS (Intel, 3.12) one of them had seen four pictures when its time was over. It has 60 s now, and so do 34 more tests of what the search or the looks for the sheets find (`time_enough`, moved to `tests/conftest.py`).
  - `test_the_site_notices_when_reel_lens_asks_late_for_the_rest` left 0.04 s for a pause of the test's site that took 0.07 s too long on macOS (Intel, 3.11). The site notes the moment it sent the last piece, before the pause, and the test runs on a clock of its own.

## Measured

Linux, 4 cores, unless it says otherwise.

- A video of 15 minutes, `watch_file`, Python 3.11 with PyAV 17.1.0: 583 threads and 5117 of 5120 MB before, 7 threads and 460 MB after. With 16 MB for a thread's stack (`ulimit -s 16384`) the video could not be read before.
- `tests/test_sheets.py` with the oldest versions and `ulimit -s 16384`: 8 failed before, none after.
- Each of the tests failed here as in CI with a delay or next to other programs, and passes so now. Each still fails with the fault it was written for.
- The hang on macOS: with a delay of 1.5 s before the second call the old test hangs here at the same place, the new one passes.
- The second CI run: `lowest` on Linux passed, and so did the first four tests on Windows and macOS.

- The third CI run: `lowest` on Windows came to its end, green after 9:42 minutes.
- The fourth: 37 of 39 checks passed, all of them on Windows and Linux; the two last tests above were red. Then with 0.02 s instead of 3 s for the search and 0.05 s instead of 4 s for the looks: the old test fails with the same times as on macOS, and of the whole suite only six tests fail, and these are about the limits: five put the clock forward themselves, one asks for a full HD video in time.
- With every wait of Python (`time.sleep`, the limits of locks and events) 0.07 s longer, as that pause on macOS, and with one in ten: `test_download_budget.py`, `test_reader.py`, `test_streams.py` and `test_transcript_later.py` pass.

## Open

- The time limit of `scripts/ci_tests.py` is checked in the loop that also prints. When nobody takes the output any more, the limit doesn't end the run either. Nor does the wait after `kill()` have a limit of its own.
