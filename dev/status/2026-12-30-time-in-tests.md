# 2026-12-30, time in tests

Tests went red in CI although nothing was wrong with reel-lens: the computer stood still for a moment or had other work to do (Windows and macOS, December 29 and 30). Only tests and `scripts/ci_tests.py` changed. The four that stopped a release run have a commit and a note of their own (`2026-12-30-four-tight-tests.md`); this is the rest, on top of it. In #178 one more of them went red on an Intel Mac that stood still for 0.56 s (`test_a_call_that_took_too_long_says_where_it_was`); it is among these.

## Which tests went red without a reason

Looked at closely were the 109 tests in 28 files that wait for a clock or hold something to a time. Measured on Linux with 4 cores and Python 3.13, before (9901ea6, the same files as release 0.6.0) and after. How long and how often was fixed before the first run: a standstill of 1 s and one of 4 s, as the red runs on Windows and macOS showed, each at eight points of every test (the process group is frozen, the clock runs on); one core shared with 14 busy programs, three times; every wait 0.07 s longer, as on an Intel Mac, three times. Without any of that no test was red in 1,976 runs.

| Computer | Before | After |
|---|---|---|
| stands still for 1 s | 9 tests, 55 of 1,976 runs | 1 of 2,024 runs, corrected since |
| stands still for 4 s | 17 tests, 107 of 1,976 runs | 0 of 2,024 runs |
| the same in the first 0.02 s of a test | not measured for all | 0 of 1,012 runs |
| busy | 5 tests, 18 of 741 runs | 0 of 759 runs |
| waits 0.07 s longer | 0 of 741 runs | 0 of 759 runs |

After it there are more runs, because tests came with it (114, 253 cases): the counting by luck had missed some. The one red run was `test_a_program_over_a_limit_is_ended`: it asked how long the computer had stood still before the heartbeat had its turn. The eight tests changed last ran again at the end: 1 s 0 of 342 runs, longer waits 0 of 66. The rows "busy" and "waits longer" are from before those last changes. Eight points hardly ever meet the few milliseconds in which a test can be hurt, so five more ways looked for the rest:

- The standstill in the first 0.02 s of a test: four tests of `test_ci_apt.py` were red in 26 of 32 runs, and the length of a video that starts late and the model download that stalls now and then.
- Every limit of the searches in a video set to next to nothing, and the whole suite once: whatever is red then depends on one. Nine tests in `test_frames.py`, `test_reader.py` and `test_sheets.py` had no protection yet.
- The same runs again after every change. With some 2,000 standstills each time one or two tests were red that had been green before, always in the few milliseconds nobody had met: a portrait video whose pace is measured in its first 0.1 s, a server that ends within two seconds, the second in which a program's pipes close, the call that waits for another one's transcript, the list of a stream after an ad.
- The standstill exactly while a request is on its way, once for each request of every test that has any (at most six a test), 4 s and 1 s: 4,410 runs. Five cases of three tests were red that 4,000 standstills at other points had not hit: a photo that has to come within the three seconds the next one never does, the subtitles before a picture that never comes, and the list of a stream whose parts all stall. The same right after every program was started: 4,708 runs, none red.
- Every other test that takes 5 ms or more (1,482 tests, 3,367 cases) once, stopped for 4 s in its middle: 2 red. One is `test_a_drive_without_file_locks_still_gives_a_transcript`. The other is a check of Hypothesis on how fast it makes its examples, which it leaves out itself where the variable `CI` is set, as on GitHub.

## Changed

- Every limit stays what it is. What is found in a video is tested with the real limits, but on a clock that stands still while the computer does (`computers_time`, 28 tests). The heartbeat that already told how long the process stood still keeps the time without it; between two beats the clock is as fine as the real one, so a search that gets no time at all notices. A process that reads a file gets such a clock too. So a test runs once, and one that finds something wrong is red at once, also when a standstill brought it to light. A search that computes uses up its time as before.
- Where the time itself is the point, the bound stays too. `undisturbed` (in `conftest.py`) makes such a try again, at most twice, and only when this process demonstrably was not let run meanwhile; `ends_in_time` did that already for single downloads.
- On a computer that is busy all the time the next try takes as long. There `ends_in_time` and `in_good_time` take off what the call waited for a core, by what a loop of the test's own takes right then. On a computer with room that is nothing, so the bound is what it was. A computer can be busy and stand still: each of the two is taken off now, and of a wait for a file to close only what the standstill doesn't explain (before, either one hid the other, and a call that was in time without both was red).
- Where a time is only shown, not kept to, the clock is one the test moves (the pace of a transcript), or the number shown is held to what the clock says at that moment ("about 10 s more").
- A short limit is only for what has to run into it. The list of a model's files had the half second that a stalled `model.bin` gets, and is asked for only once; it gets a minute now, and the test checks which limit it would have had. In `test_ci_apt.py` the 2 or 3 s of a command begin when it and its child are there, not while Python still starts, and the tests check the limits that `ci_apt.run` gave.
- Where a short limit of reel-lens is the point and the computer can use it up, exactly that outcome is excused and nothing else, and only if the computer stood still for most of the limit (`explained`, `was_asked`): the site that hangs was not even asked within the 3 s, the photo or the subtitles before it didn't come in them either, the list of a stream's parts had 0.3 s, the pipes of an ended program were not closed within a second. No second try there: a race that only a standstill shows stays red.
- The limit of half a second for a silent site holds only for the case with the dropped connection, which has to run into it. With an ad before the video nothing is asked for a second time.
- A server that sends a byte at a time is read on a clock that moves by a second with every look. A long transcript is counted in lines heard, and the pattern for yt-dlp's error text is held to the time it computes, both besides the clock.
- Whatever a test puts down to the computer is a warning in the log (`Excused`) with the reason and the failure, and the last line of `scripts/ci_tests.py` counts them ("3 excused").
- Three gaps the review of the first version found are closed: the test of the clock in the process that reads a file passed without that clock (the computer stood still before it mattered), nothing checked that `quick` refuses what takes too long, and `scripts/video_corpus.py` could stop a program that hangs too early (`test_a_crash_or_a_hang_costs_one_link`).
- `scripts/ci_tests.py --minutes` holds also when nobody takes its output any more: a print then waits for good, and the limit was looked at in the same loop. A thread of its own ends the run two minutes after the limit.
- The test of the time for the pages puts the video of another call into the folder itself: before, one that a busy computer ended early found no folder, and a clean-up that deletes the videos of others was not noticed.

## A small file that closes slowly

The first run of this change in CI had one red test on Windows (run 52845466926, Python 3.13): `test_a_hung_site_is_stopped_long_before_the_deadline` took 4.89 s and not under 3.17 s, with the right message. The computer didn't stand still. When the time was up the call was in `gc.collect()`, where reel-lens deletes the folder of a download that failed: the collector closes the file that yt-dlp had left open. Held back for 3 s, exactly this close gives the same red test with the same place in the log. That Windows was slow to close it is assumed; it had been for a lock file once (run 52750777908), and the test only knew of `os.close`, not of the files that Python closes itself.

So every small file that one of the 109 tests, or a program it starts, closes after writing, closes in its own folder or deletes was held back for 3 s, one per run: 1,211 runs, before and after.

| Who waits for the file | Before | After |
|---|---|---|
| the process of the tests | 107 runs red, 31 cases | 0 runs red |
| another program (ffmpeg, a process of reel-lens) | 20 runs red, 12 cases | 25 runs red, 13 cases |

- `time_files` (now in `conftest.py`) also measures the files that Python opened, whoever closes them: the code itself, the end of the last name, or the collector, and also when an earlier test had left the file open. Taken off is only what the call waited for one small file, never a pipe, a large file, what was computed meanwhile, or an object of reel-lens that waits while it is collected.
- `undisturbed` and `explained` take such a wait for a reason as they do a standstill, the longer of the two. `test_the_waiting_call_returns_soon_after_the_first` takes it off as well.

## What was tried and dropped

Reviews and counter-checks looked for faults that only the old tests see, and each time found some:

- Longer limits (a minute instead of 2, 3 or 4 seconds) hid a search that is slow for one kind of video only, or gets a thousandth of its time there. A pin of the number (`SEARCH_SECONDS == 2.0`) doesn't show that it arrives, counted steps don't show what happens between them, and a helper that forgives one thing more forgives it everywhere.
- Making a red test once more after a standstill hid a race that only a standstill shows: threads that are not waited for until the end turned the old tests red in 4 of 4 runs and those in none. A second try excuses every failure, not only one that ran into a limit.
- A clock that goes on only with every beat of the heartbeat (0.01 s): a search that got no time at all still found everything.
- The first version of the clock read the time before it read how long the computer had stood still. A standstill between the two put the clock back by 4 s, and a limit set right then was already over (1 of 2,024 runs). It has a test of its own now.

So, for the next test that is red without a reason: don't lengthen the limit, don't repeat the test. Take off what the computer took, and only that. And build the fault in that the limit is there for.

## Faults that must be red

- The 58 of the earlier rounds, in the old tests and in these: 58 and 58 red, again after the change for small files. Among them the ones the reviews found: a search that is slow for one kind of video only, or gets a thousandth of its time there.
- 60 for the tests found last, among them no time for the search, a search slow for WMV only, no SIGTERM for the children, a list of files without a limit, subtitles that are never asked for, a photo's limit that is not held: 59 red with the new tests, 54 with the old ones. The 60th gives a sheet 4 ms, and whether that is enough is luck (old 1 to 2 of 7 runs red, new 2 of 7).
- The race: old 4 and new 4 of 4 runs red. A hundredth of the time for `background.within`, and another clock for `scripts/release_watch.py`: red in every run, old and new.
- 36 in the helpers themselves (the clock, what is taken off, what the log tells): all red. 22 more in how the wait for a file is measured and in what it excuses, and 2 in how long `scripts/video_corpus.py` waits: all red.
- 9 in how reel-lens cleans up (an object of its own that sleeps, computes or waits for a program or a pipe while it is collected, a clean-up that waits, a smaller version that starts late): all red, old and new.

## Four files at a time stay

Measured with the tests as they were, on three cores that each also had a busy program, the 28 files alone:

| Way | False alarms | Time |
|---|---|---|
| as many files as cores (today) | 0 | 418 s |
| one core left free | 0 | 605 s |
| the ten files whose tests went red afterwards, one by one | 0 until then | stopped after 505 s, nine files to go |

So the other files are not what turns a test red, a computer that stands still is, and that takes everything with it. Leaving room costs more than the 20 % that were allowed and brought nothing.

## The whole suite

Together with the lock file of #180, newest versions with Python 3.13: 5,554 passed, 19 skipped, 452 s. Oldest versions with Python 3.11: 5,552 passed, 21 skipped, 499 s. One thing was put down to the computer in the two: the clock of the searches stood still for 0.15 s.

## Not tested

- Windows and macOS were seen only in CI, not held up on purpose; every number above is from Linux. In the first run there (52845466926) the clock of the searches stood still with the computer 47 times in 10 jobs, for up to 1.9 s on a Mac, and no test was red for it. The one red test is the one above.
- `ends_in_time` on a busy computer with Windows: there the time that programs such as ffmpeg compute can't be read, so only that of the test's own process is taken off.
- The whole suite next to 14 busy programs; only the 28 files.

## Open

- reel-lens holding the interpreter while it sleeps looks like a computer that stands still: a sheet that a C library holds up for 4.2 s that way is red with the old tests and green now (0 of 5). No code here does that.
- The clock is as exact as the heartbeat is on time. Where the heartbeat itself comes late, a limit of a few milliseconds can pass unseen; the real ones are 2 to 4 s.
- `test_a_download_that_slows_down_later_is_stopped` can still go red where one wait in ten is up to 0.7 s longer (2 of 10 runs); no computer was seen that does so, and a wider bound would let a late stop pass.
- `PYTHONUNBUFFERED=1` with a program that is frozen while it writes 18 MB: Python loses the rest of its output. Nothing here sets it, but a computer that does would see `test_a_program_over_a_limit_is_ended` red.
- What another program waits for a file (ffmpeg, or a process of reel-lens that reads one) can't be seen from the test: those runs above are still red. So is what opening or moving a file takes. None of it was seen in CI.
- `undisturbed` and `ends_in_time` still make a call again after a standstill, where the time is the point. A race in such a call that only a standstill shows is excused once; the log names it.
