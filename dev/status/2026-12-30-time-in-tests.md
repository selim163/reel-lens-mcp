# 2026-12-30, time in tests

Tests went red in CI although nothing was wrong with reel-lens: the computer stood still for a moment or had other work to do (Windows and macOS, December 29). Looked at were the 109 tests in 28 files that wait for a clock or hold something to a time. Only tests and `scripts/ci_tests.py` changed.

## Which tests went red without a reason

Measured on Linux with 4 cores and Python 3.13, before (9901ea6) and after. How long and how often was fixed before the first run: a standstill of 1 s and one of 4 s, as the red runs on Windows and macOS showed, each at eight points of every test (the process group is frozen, the clock runs on); one core shared with 14 busy programs, three times; every wait 0.07 s longer, as on an Intel Mac, three times. Without any of that no test was red in 1,976 runs. After the change it is the same 1,976 runs without a red one. The numbers after are from the first version of the change (9a029b6); two sections below say what changed since and what was measured again.

| Computer | Runs | Before | After |
|---|---|---|---|
| stands still for 1 s | 1,976 | 9 tests, 55 runs | 0 |
| stands still for 4 s | 1,976 | 17 tests, 107 runs | 0 |
| busy | 741 | 5 tests, 18 runs | 0 |
| waits 0.07 s longer | 741 | 0 | 0 |

Together 24 tests of the 109. Three more (a portrait video too large for the line, a wait the site asks for, a Theora video) and one more case of a loader test were green in the first count by luck and turned up while measuring again; the numbers after are those of a second full round with these repaired.

## Changed

- What is not about time no longer depends on it. A test of what is found in a video that had the real limits still has them; where one goes red and the computer held it up, it is made once more with time enough (`time_if_held_up`, 18 tests, see "One kind of video"). A server that sends a byte at a time is read on a clock that moves by a second with every look. A long transcript is counted in lines heard, and the pattern for yt-dlp's error text is held to the time it computes, both besides the clock (see the next section).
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

Each of the first seven was red in 30 of 30 runs with the tests as they are now. The 23 tests that changed or were added for this, or use the same helpers, went through the same disturbances again (1,080 runs). That showed two of the new checks to be too strict, one on a computer that stands still, the other there and with longer waits; both were repaired and ran again without a red run (132 runs). The old bound is held on a real clock again (`quick` and `in_good_time` in `conftest.py`): tried again only when the process demonstrably was not let run, and without what it waited for a core. The searches in videos have one test each that holds an ordinary search to half of its limit. For videos that was not enough either, see the next section.

## One kind of video

The second version (69d0061) still gave those tests a minute instead of 2, 3 or 4 seconds, and held one ordinary video per search to its limit. A second look by the reviewer showed what that hides: a search that is slow for one kind of video only (flv, flac, mkv, HDR, MPEG-TS and PS, Theora, or after a crash). All eight such faults were red with the old tests and green with that version. A guard in the fixture, as the reviewer proposed, finds them. Built in here, it still missed what the longer limit itself hides: a limit that arrives too short for one kind (a thousandth for flv, mkv or Theora, a two-hundredth for MPEG-TS and PS), and pictures of short moments that come 4.2 s late, because they have a limit of their own.

So the limits stay as they are. `time_if_held_up` changes nothing in the first run, which sees what the old tests saw. A test that fails is made once more, from the start and with new folders, only when the process stood still meanwhile or waits for a core more than half of the time (`pytest_runtest_protocol` in `conftest.py`; the log names it as a warning). That second run has time enough, and in it the reviewer's guard holds every search in this process to its limit, without what the computer took. `tests/test_held_up.py` checks when that happens and what stays red.

Measured on Linux as before, with 44 tests in 122 cases: the 18, the 22 of the next paragraph, the loader test and the three that hold an ordinary search to half of its limit.

| Computer | Runs | Made once more | Red |
|---|---|---|---|
| stands still for 4 s | 976 | 38 | 0 |
| stands still for 1 s | 976 | 0 | 0 |
| busy | 366 | 0 | 0 |
| waits 0.07 s longer | 366 | 0 | 0 |

With the reviewer's own disturbances the 18, the loader test and two of those three were green as well: a tenth of a core (94 runs), and standstills of 3.2 to 4.5 s at random moments (80 in 282 runs). The eight faults, the late pictures of short moments and the short limit for MPEG-TS and PS are red, as with the old tests. A test that is made once more sees less: not a limit that arrives too short, and no slow search in a process of its own, because the guard measures only this process. The first run sees both.

22 of the 40 tests that had got more time already had twenty times as much (`_scenes` in `test_frames.py`), so they are back to what they were.

The test of the time for the pages puts the video of another call into the folder itself: before, one that a busy computer ended early found no folder, and a clean-up that deletes the videos of others was not noticed.

So for the next change of a limit: a pin of the number (`SEARCH_SECONDS == 2.0`) doesn't show that it arrives, counted steps don't show what happens between them, and a helper that forgives one thing more (a folder that is missing) forgives it everywhere. The safest is not to make it longer at all, and to try again with more time only where the computer was the reason.

## A file that takes long to close

On December 30 a test of a download that has to end with its deadline went red on Windows (run 52750777908, 3.93 s instead of 3.60 s): the download had ended in time, then closing its lock file took about two seconds instead of a fraction of a millisecond. Why is not known. Only the thread that closes waits then, so the heartbeat saw no standstill, and the test was not made again. Held back like that on Linux, it was red in 10 of 10 runs, also with the change described so far.

`files_too` in `conftest.py` now measures how long closing or deleting a file takes (`os.close`, `os.remove`, `os.unlink`, `os.rmdir`) and counts it like a standstill, without what the process computed meanwhile. Closing a pipe doesn't count, because its other end can be reel-lens's own. As before that alone makes no test green: the next try has to be in time, there are three at most, and there is none where the call was late without the file, too. It holds for every test with `machine` or `byte_site`.

| First closing or deleting held back, in the 29 cases with a bound for a download | Held back | Red before | Red after |
|---|---|---|---|
| closing the lock file, 4 s | 25 | 16 | 1 |
| deleting a file, 4 s | 26 | not measured | 0 |
| deleting a folder, 4 s | 26 | not measured | 0 |

The one that stays red closes the lock file as a Python file object, after reading it (see "Open"). The red test itself was green in 30 of 30 runs with the closing held back for 2.2 s once, and red with every closing held back. Six faults at the end of a download (it ends 2.2 s late, always or every second time; 2.2 s of waiting before or after the closing, or before the deleting; a thread that computes while the file closes) are red before and after, with and without a closing held back at the same time. Twelve faults in the measurement and its use are red as well. The 16 tests with such a bound and the three new ones went through a standstill of 4 s, a busy computer and longer waits again: 342 runs, none red.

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

- A file that Python closes itself (`open()`, `Path.read_bytes()`, or the collection of a download's unfinished file) is not measured, nor is listing a folder. Held back for 2.2 s they still turn the test of the section "A file that takes long to close" red.
- A loader test can go red without any load, rarely (seen once in about 1,500 runs on December 29), because the stand-in `_Here` in `conftest.py` lets several threads share one process. Not about time, not changed.
- `test_a_download_that_slows_down_later_is_stopped` can still go red where one wait in ten is up to 0.7 s longer (2 of 10 runs); no computer was seen that does so, and a wider bound would let a late stop pass.
- `PYTHONUNBUFFERED=1` with a program that is frozen while it writes 18 MB: Python loses the rest of its output. Nothing here sets it, but a computer that does would see `test_a_program_over_a_limit_is_ended` red.
