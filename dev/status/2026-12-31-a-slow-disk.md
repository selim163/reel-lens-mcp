# 2026-12-31, a slow disk

In CI for #182 `test_a_trickle_under_one_block_stops_at_the_deadline[5 bytes/s]` was red on Windows with the oldest versions (job 163708193865): 3.28 s and not under 3.10 s. The download had been stopped in time and with the right message. When the time was up the call was closing the unfinished file, and Python writes what it still holds before it closes one. `time_files` (#179) took off only the closing itself. That the disk was slow is concluded, not measured; made again on Linux, a write of 1.8 s gave the same numbers in the same line.

## Measured

A library loaded before the others held back one step at a small file or folder for 3 s, chosen among those of the test's own process: to open, make, write, cut or rename a file, or to make a folder. One per run, for each test the last and one from the middle of each kind.

| Tests | Before | After |
|---|---|---|
| `test_download_budget.py`, 40 tests with a time | 169 of 386 runs red | 2 of 386 runs red |
| 23 other files, 160 tests with a time | not measured | 1 of 720 runs red |

Every kind of step was among the red ones, not only the write seen in CI. In the other files two tests had to be fixed for it, `test_a_photo_that_never_comes_does_not_hold_the_call` and `test_the_waiting_call_returns_soon_after_the_first`; the second was red in 3 of its 16 runs in this series, was fixed after it and then in none of the 16. The three that are left are under Open.

At the ordinary speed all tests pass, 5,582 with the newest versions (386 s; five of them in a second run, because they still expected `ends_in_time` to make no call again) and 5,580 with the oldest (413 s). On the computer eight times slower the four files changed most pass too, 532 tests.

## Changed

- `time_files` in `conftest.py` measures all of these steps and not only closing and deleting, also one that fails because nothing is there. The rules stay: only what one step took beyond what the process computed meanwhile, only where that is long, only a small file or a folder, no pipe. A file that the step itself makes large isn't small, and `os.fsync` is left out, because who calls it wants to wait for the disk.
- `goes_through` makes a download again that the progress rule stopped while a small file held up the reading, as it did when the site was late. `test_a_large_replacement_too_slow_for_the_line_gives_way_to_a_smaller_one` is made again after such a wait, instead of only the bytes the site sent being excused.
- `ends_in_time` makes a call again that was in time only without its wait for a small file, at most twice, and takes the third as it is. A deadline of reel-lens runs on during such a wait, so the wait could hide that reel-lens itself is late afterwards: with the cleaning 2.2 s late, 30 of 41 runs with a step held back stayed green. Now all 50 are red.
- The photo test counts small files too. The test of the waiting call is made again when a small file held one of its three calls up, because the others work meanwhile and the two times can't be told apart.
- No limit of reel-lens and no bound of a test is another one.

## Faults that must be red

Built in one at a time, at the ordinary speed: red in the same tests with the tests from before and with these.

- The cleaning of the work folder begins 2.5 s late, computes for 2.5 s, or writes small files into the folder for 2.5 s. With 2 s the slowest bounds are only just missed, and some of the fourteen tests are red or green by chance, with the tests from before too.
- The proof in the lock file is written 2 s late, in 40 steps of 0.05 s, again and again for 2.5 s, with 4 MB behind it, or while the file is open a second time. The lock file is opened again and again for 2 s.
- The large version is never given up, or looked at twelve times as long. The progress rule is three times as strict.
- Photos are asked for ten times as long, or given up at once.

In the helpers, red with these tests: 57, among them each of the fourteen steps not measured, the size of what is written or cut ignored, a file made with an opener counted twice, `os.fsync` counted, a slow disk being reason enough at once, never, or for every call.

## Open

- What another program waits for a file (ffmpeg, or a process of reel-lens that reads one) can't be seen from the test, as before. Two tests of portrait videos are red when the process that looks at the first part takes 3 s to open it.
- FFmpeg opens a video in the test's own process, and that can't be seen either. `test_theora_keeps_the_pictures_it_repeats` is red when this alone takes 3 s, all the time a scan has.
- To read a small file, to list a folder and to look at a file's times are not measured. None of that was seen in CI.
- Windows and macOS were not slowed down on purpose.
