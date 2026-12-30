# 2026-12-30, four tight tests

Four tests went red on slow computers in CI although nothing was wrong with reel-lens. None of them is made again for it now, and none got a longer limit for what reel-lens does itself. Only tests changed. This commit stands alone, so that it can go into a release by itself.

| Test | Red in CI | Why | Now |
|---|---|---|---|
| `test_whisper_does_not_wait_for_headers_without_end` | Windows, twice (runs 52628497682 and 52763940683) | the short limit of half a second also held for the file that has to arrive; reel-lens gives each file ten | only the file that never ends has the short limit |
| `test_the_waiting_call_returns_soon_after_the_first` | Intel Mac (run 52763940683): 1.54 s, limit 1.5 s | the limit held for loading the sound and running the model too, which is nearly all of the time | those two are taken off, and the rest has half a second (before: what was left of 1.5 s) |
| `test_a_stalled_hls_stream_ends_within_the_deadline` | Windows (run 52750777908) | closing the lock file took two seconds, while the rest of the process ran on | such a wait is measured (`time_files`) and taken off, and so is the wait for a core on a busy computer |
| `test_a_file_that_fills_the_memory_of_ffmpeg` | Mac (#175) | ffmpeg holds the memory for about a tenth of a second, and macOS has no limit of its own that would catch it | ffmpeg stays for 20 s |

## What the old limits saw besides

A limit that no longer holds for something can hide a fault there, so each has a test of its own:

- `test_a_file_of_subtitles_is_there_at_once`: the quickest of five fetches takes less than the old half a second. A slow computer holds up one or the other, a wait in reel-lens holds up all. The same for a file after one that never ends: reel-lens gave up on that fetch, but it still runs, and the next must not wait for it.
- `test_the_sound_of_a_short_clip_is_there_at_once`: loading the sound, which the test of the waiting call takes off, stays under a second in the quickest of five.
- The time each file gets is held to ten seconds, and `test_a_wait_gives_the_work_all_of_its_time` holds `background.within` to giving all of it.
- `test_the_server_looks_fifty_times_a_second`: the server looks every 0.02 s, two hundred times in a row, and the quickest of these looks takes less than 0.2 s. The old memory test was red when it looked every half second.
- `test_an_ordinary_download_waits_for_no_file`: taking off the wait for a file must stay the exception. Only closing or deleting a file under 1 MB counts, only in the thread of the call, not what the process computed meanwhile, and nothing while the whole process stood still. The log of a run names each case as a warning.

## Found on the way

- The memory test never reached ffmpeg (measured on Linux): reel-lens's own reader, which reads the file before it, was already over the limit. A program behind a starter could have gone uncounted unseen. The reader and ffprobe stay out of that test now.
- `_Here` in `conftest.py`, which does the work of a process inside the test's own, let all of them share one reader. On a busy computer a fetch that had hardly begun spoiled the next one ("generator already executing"), and that turned the first test of the table red too. Each has its own now, as real processes do (`test_a_fetch_that_has_hardly_begun_does_not_spoil_the_next`).

- The tests of the helpers counted every warning of Python. When it threw away a socket that an earlier test had left open right then, one of them went red (seen once in a whole run). They count only what is put down to the computer now (`excused`): with a socket thrown away in the middle of each test 19 of 21 were red before, 0 of 23 are now.

## Measured

Linux with 4 cores, before (main) and after. Newest versions and Python 3.13 unless it says otherwise.

| The slow computer, made again | Before | After |
|---|---|---|
| the file that has to arrive comes 0.6 s late | 5 of 5 red | 0 of 5 |
| loading the sound takes 0.8 s longer in the test of the waiting call | 5 of 5 red | 0 of 5 |
| closing the lock file takes 2.2 s, once | 5 of 5 red | 0 of 5 |
| the server gets to look only every half second, with and without a limit by the system | 10 of 10 red | 0 of 10 |
| stands still for 4 s, at 16 points of each test | 13 of 96 red | 0 of 176 |
| stands still for 1 s, the same | 13 of 96 red | 0 of 176 |
| one core shared with 14 busy programs | 6 of 36 red | 0 of 66 |
| every wait 0.07 s longer | 0 of 36 | 0 of 66 |

The numbers after are higher because the tests named above that came with the change are in them.

24 faults were built into reel-lens, three runs each. The 20 that the old tests saw are red with the new ones in every run: among them no limit for a file without an end, one limit for all files, a fetch 0.7 s late, a waiting call 0.8 s late or one that transcribes again, a download that ends 2.2 s late, 2.2 s of waiting just before or after the lock file closes, a server that never looks at the memory or only every half second. Four are red only now: a tenth of the time for a fetch, one second instead of ten, ffmpeg in a process group of its own, and a program behind a starter that isn't counted.

An independent review built in faults of its own and found three places where a first version of this change saw less than the old tests: a fetch that waits for the one given up on (or is late only as the second file, in the other language or after one that hung), loading the sound 1.2 s longer, and a server that pauses for a second after a while of looking. The second file, the sound and the 201 looks came in for them, and all of these faults are red now.

19 faults in the helpers themselves (what `time_files`, `ends_in_time`, `crowded_out` and `_Here` do) are red too, one of them only since a case was added for it.

The tests that came with the review: 0 of 144 runs red with the computer standing still for 4 s or 1 s at points all over each test, 0 of 15 on one core shared with 14 busy programs.

The whole suite: newest versions 5,396 passed, 19 skipped (383 s); oldest versions with Python 3.11 5,394 passed, 21 skipped (398 s).

## Not tested

- Windows and macOS. Every number here is from Linux; the Mac was only imitated (no limit by the system).

## Open

- The wait for a file is seen only where Python's `os` module closes or deletes it, as for the lock file. One that a Python file object closes, or a folder that is slow to list, is not taken off: `test_waiting_for_another_call_ends_with_the_deadline` can still go red that way.
- `ends_in_time` still makes a call again after the whole computer stood still, as before.
- `test_the_sound_of_a_short_clip_is_there_at_once` goes red on a computer that needs a second for a short clip five times in a row. The old test went red there the first time it took that long.
