# 2026-12-29, threads of small pictures and slow computers

Five jobs of the pull request's first CI run failed: `lowest` on Linux, Windows with Python 3.11 and 3.14, and macOS on Intel with 3.11 and 3.12.

## Changed

- `sheets._small` has FFmpeg scale with one thread. PyAV 17.1.0 to 18.1.0 leaves four threads behind for every small picture, for as long as the frame it came from is kept; 18.1.1 and newer leave none. The reading process had 500 to 600 threads for the sheets of a long video, and on Linux the room each reserves counts for its limit of memory (5 GB). `test_small_pictures_of_kept_frames_leave_no_threads_behind` fails without the change with PyAV 17.1 and more than one core; with newer versions it passes either way.
- Four tests depended on how fast the computer is. None checks less than before; on a fast computer their limits are the same, except for the subtitles.
  - `test_the_text_so_far_has_no_gap_and_the_pace_counts_all_parts` looked at the text once the later parts were heard, before the first line had been taken. It waits for both now, and lets its thread end when it fails: three more tests failed only because of that thread.
  - `test_a_site_that_never_gets_to_the_answer_does_not_hold_the_call` gave the site half a second, which was over before the computer had asked it. It is 3 s now, as in the tests next to it; a call that is held takes 20 s.
  - `test_a_portrait_video_too_large_for_the_line_is_given_up_early` allowed 1.5 s for all but the waiting. On a slow computer that is six plain downloads now (`plain_takes`), and a standstill of the machine counts as in the other tests (`ends_in_time`).
  - `test_a_pause_does_not_make_the_line_slow` is made again, at most twice, when the test's own site fell behind.

## Measured

Linux, 4 cores.

- A video of 15 minutes, `watch_file`, Python 3.11 with PyAV 17.1.0: 583 threads and 5117 of 5120 MB before, 7 threads and 460 MB after. With 16 MB for a thread's stack (`ulimit -s 16384`) the video could not be read before.
- `tests/test_sheets.py` with the oldest versions and `ulimit -s 16384`: 8 failed before, none after.
- Each of the four tests failed here as in CI with a delay or with other programs on the same core, and passes so now. Each still fails with the fault it was written for.

## Not tested

- The four tests on Windows and macOS, before the next CI run.

## Open

- With a delay of 0.3 s before each line, two more tests in `tests/test_streams.py` fail: `test_no_part_begins_after_an_error_or_the_end` and `test_nobody_asking_ends_all_runs_at_once`. They have not failed in CI.
