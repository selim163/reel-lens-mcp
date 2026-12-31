# 2026-12-31, a slow computer

In CI for #179 `test_a_file_of_subtitles_is_there_at_once` was red on Windows (run 52861574682, Python 3.12): the quickest of five fetches took 0.61 s and not under 0.5 s. Nothing was wrong with reel-lens, and the computer didn't stand still. Each fetch computed for 0.42 to 0.48 s, nearly all of it in yt-dlp; on Linux here it is 0.05 s. The job was slow as a whole: its 75 test files took 3,390 s together, those of three other Windows jobs of the same run 1,674 to 2,215 s. The test came with #177 and was not changed by #179.

`2026-12-30-time-in-tests.md` made computers again that stand still, are busy with something else, wait longer or close a file slowly. A computer that computes slowly was missing: there the wait for a core is nothing, so nothing was taken off.

## Measured

A computer that is slower in everything was made on Linux with a library loaded before the others: every clock that measures runs that many times faster, and everything that waits for a time waits that many times shorter. Programs that a test starts get it too. The whole suite with the newest versions, Python 3.13, four files at a time:

| Times slower | Before | After |
|---|---|---|
| 8 | 12 of 5,554 tests red | 0 of 5,568 |

Eight, because the slowest file of a job in CI took up to eight times as long as here (`test_connection.py` on an Intel Mac); the middle file of the slowest job took 2.4 times as long. `test_its_children_are_stopped_too` and `test_a_child_that_outlives_the_command_is_killed` are left out of the numbers, before and after: they wait for the system to clear away an ended process, and the first process of this container, which does that here, is not slowed down.

At the ordinary speed: 5,570 passed with the newest versions (383 s) and 5,568 with the oldest, Python 3.11 (428 s); nothing red, nothing excused.

The red ones: the subtitles above; the two calls that have to be over before the site that hangs gives up after 20 s; the sound of a short clip; the clock of the process that reads a file; ordinary sheets; the end of the server; and six of `test_bench_scenes.py`, where the scan of the largest clip ran out of its 3 s.

## Changed

- No limit of reel-lens and no bound for an ordinary computer is another one. Only where a bound is not kept does the test look how long the same work takes right now without reel-lens (`slow_here` in `conftest.py`): yt-dlp alone for the subtitles, in a process of its own because the address rule of reel-lens looks at every connection in this one, PyAV alone for the sound (and half as much again, because the process of reel-lens computes that much besides) and the sheets, another server of the same SDK for the end of the server. That is taken off, and the rest has to be done in what was left of the bound. The log names it (`Excused`).
- `test_whisper_does_not_wait_for_headers_without_end` holds what is waited for to 20 s, not what is computed.
- The process that stands still for longer than its limit gets a limit that a slow computer can keep, and stands still for twice that.
- The SDK's client kills a server that hasn't ended after 2 s. In the test it waits longer, so that a server that never ends is told from a slow one.
- `test_bench_scenes.py` gives the scan a minute, and a test of its own holds the largest clip to the 3 s. The benchmark itself says that a run in which the scan ran out of time can't be compared, and that is right.
- An answer of the long video may hold a line more for each 0.3 s that PyAV alone needs beyond 0.2 s to look at the clip, because Whisper goes on meanwhile.
- `test_the_waiting_call_returns_soon_after_the_first` took a file that closed slowly while the sound was read off twice, once with the sound and once by itself. Now once, and a case with such a file holds it to that (from the review of #179).
- `test_an_excuse_hides_no_failure`, from the review of #179: a test that was excused must not hide one that failed beside it.

## Faults that must be red

Built in one at a time, on this computer at its ordinary speed: red with the tests from before and with these.

- Subtitles: a fetch half a second late, one that computes for half a second more, a wait that looks only every half second (from before it was green once in several runs), one that waits for the fetch given up on, an address rule or a connection that takes half a second more.
- Headers without end: waited for until they end, and for 25 s.
- Sound: 0.8 s late, and 0.8 s more to compute. Sheets: 2 s late. Scan: 3 s late for clips over 20 s, and a limit of 0.2 s.
- The process that reads a file goes by the real clock.
- The server ends 1.9 s late, or is kept alive by the transcription; an answer comes 1.8 s late, every call 1.5 to 3.5 s late, or computes for 1.8 s.
- The waiting call: late by 0.8 and 1.2 s, every call begins 1.2 s late, every call transcribes, nothing is kept.

In the helpers, red with these tests: ten in `slow_here` and `quick` (always or never excused, the slowest try or only one, the seconds told are ignored, nothing is measured, nothing is said, asked every time, not asked at all, the whole bound as the rest); a file taken off twice in the waiting call; files added to a longer standstill in `held_back`. The tests from before did not notice the last two.

## Not tested

- Windows and macOS were not slowed down on purpose.
- Why a fetch computes about ten times as long on Windows as here. Assumed: the certificates, or the folder it makes and deletes.

## Open

- What a computer takes without reel-lens is measured after the call. One that is slow during the call and fast right after it still turns the test red.
- `test_a_smaller_version_handed_to_ffmpeg_ends_with_the_deadline_too` is still red now and then on the computer eight times slower (2 of 5 runs): what is computed after the deadline counts there. Not seen in CI, and left as it is.
- To `2026-12-30-time-in-tests.md`: `undisturbed` makes a call again after a wait for a small file too, not only after a standstill, so a race that only such a moment shows is excused once as well.
