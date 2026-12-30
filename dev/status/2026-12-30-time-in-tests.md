# 2026-12-30, time in tests

Tests went red in CI although nothing was wrong with reel-lens: the computer stood still for a moment or had other work to do (Windows and macOS, December 29). Looked at were the 109 tests in 28 files that wait for a clock or hold something to a time. Only tests and `scripts/ci_tests.py` changed.

## Which tests went red without a reason

Measured on Linux with 4 cores and Python 3.13, before (9901ea6) and after. How long and how often was fixed before the first run: a standstill of 1 s and one of 4 s, as the red runs on Windows and macOS showed, each at eight points of every test (the process group is frozen, the clock runs on); one core shared with 14 busy programs, three times; every wait 0.07 s longer, as on an Intel Mac, three times. Without any of that no test was red in 1,976 runs. After the change it is the same 1,976 runs without a red one. The numbers after are from the first version of the change (9a029b6), see "What the longer limits had hidden".

| Computer | Runs | Before | After |
|---|---|---|---|
| stands still for 1 s | 1,976 | 9 tests, 55 runs | 0 |
| stands still for 4 s | 1,976 | 17 tests, 107 runs | 0 |
| busy | 741 | 5 tests, 18 runs | 0 |
| waits 0.07 s longer | 741 | 0 | 0 |

Together 24 tests of the 109. Three more (a portrait video too large for the line, a wait the site asks for, a Theora video) and one more case of a loader test were green in the first count by luck and turned up while measuring again; the numbers after are those of a second full round with these repaired.

## Changed

- What is not about time no longer depends on it. A test of what is found in a video has time enough (`time_enough`, now also for the search for the end of a cut file and for the look at keyframes; 20 tests of the scene search got it as well, found by letting the search time run out in a copy). A server that sends a byte at a time is read on a clock that moves by a second with every look. A long transcript is counted in lines heard, and the pattern for yt-dlp's error text is held to the time it computes, both besides the clock (see the next section).
- A limit is short only for what must run into it: the subtitle file that never ends, the program that hangs. Its neighbour, which has to arrive, keeps the real limit.
- Where the time is the point, the bound stays. `undisturbed` (in `conftest.py`) makes such a try again, at most twice, and only when this process demonstrably was not let run meanwhile; `ends_in_time` did that already for single downloads.
- On a computer that is busy all the time the next try takes as long. There `ends_in_time` takes off what the call waited for a core, by what a loop of the test's own takes right then. On a computer with room that is nothing, so the bound is what it was.
- `scripts/ci_tests.py --minutes` holds also when nobody takes its output any more: a print then waits for good, and the limit was looked at in the same loop. A thread of its own ends the run two minutes after the limit.
- For every bound that changed a fault was built in (40 in all, such as a deadline that ends 1.8 s late, or a call that computes 1.8 s longer), and each is red with the old tests and with the new ones. That was not enough, see the next section.

## What the longer limits had hidden

The first version of this change (9a029b6) had made tests blind, and this note said that no test got weaker. A review found two faults that only the old tests saw. So 64 more were built in, all but one of the same two kinds: a limit that arrives too short, and something that takes longer although it has nothing to do with what the test counts. The one is a clean-up that deletes too much, because the helper that looks for left files had become more lenient. Five of the 64 were seen by the old tests only, and reading the changed tests for the same reason showed the last one in the table:

| Fault | Old tests | First version | Now |
|---|---|---|---|
| the first answer comes 6 s late, before Whisper begins (review) | red | green | red |
| a thousandth of the time for the search for the end of a cut file (review) | red | green | red |
| the site's subtitles come 1.5 s late (up to 9.5 s) | red | green | red |
| the error text waits instead of computing | red | green | red |
| a clean-up deletes the folder with every video, not only its own | red | green | red |
| the search for scenes begins 3.2 s late | red | green | red |
| the measurement of a call counts what comes after it | red | green | red |
| a real delay on a computer that also stood still: the second try finds the video in the cache | red | green | red |

Each of the first seven was red in 30 of 30 runs with the tests as they are now. The 23 tests that changed or were added for this, or use the same helpers, went through the same disturbances again (1,080 runs). That showed two of the new checks to be too strict, one on a computer that stands still, the other there and with longer waits; both were repaired and ran again without a red run (132 runs). The old bound is held on a real clock again (`quick` and `in_good_time` in `conftest.py`): tried again only when the process demonstrably was not let run, and without what it waited for a core. The searches in videos have one test each that holds an ordinary search to half of its limit.

So for the next change of a limit: a pin of the number (`SEARCH_SECONDS == 2.0`) doesn't show that it arrives, counted steps don't show what happens between them, and a helper that forgives one thing more (a folder that is missing) forgives it everywhere.

## Four files at a time stay

Measured with the tests as they were, on three cores that each also had a busy program, the 28 files alone:

| Way | False alarms | Time |
|---|---|---|
| as many files as cores (today) | 0 | 418 s |
| one core left free | 0 | 605 s |
| the ten files whose tests went red afterwards, one by one | 0 until then | stopped after 505 s, nine files to go |

So the other files are not what turns a test red, a computer that stands still is, and that takes everything with it. Leaving room costs more than the 20 % that were allowed and brought nothing.

## Not tested

- Windows and macOS. Every number here is from Linux.
- `ends_in_time` on a busy computer with Windows: there the time that programs such as ffmpeg compute can't be read, so only that of the test's own process is taken off.

## Open

- A loader test can go red without any load, rarely (seen once in about 1,500 runs on December 29), because the stand-in `_Here` in `conftest.py` lets several threads share one process. Not about time, not changed.
- `test_a_download_that_slows_down_later_is_stopped` can still go red where one wait in ten is up to 0.7 s longer (2 of 10 runs); no computer was seen that does so, and a wider bound would let a late stop pass.
- `PYTHONUNBUFFERED=1` with a program that is frozen while it writes 18 MB: Python loses the rest of its output. Nothing here sets it, but a computer that does would see `test_a_program_over_a_limit_is_ended` red.
