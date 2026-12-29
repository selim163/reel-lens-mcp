# 2026-12-23, one block for the limits

`limits.py` and `helper.py` each knew how to limit, count and end a program with all it starts (see 2026-12-23, the limits in the joint state). Now only `limits.py` does, and the process for media files is one of `helper.py`, like the one of yt-dlp.

## What changed

- **`limits.Program` is what everything stands on.** It limits a program through the system, says what it and all it started hold (`held()`), and ends them (`kill()`, `end_all()`). `helper.Helper` is a Program that answers jobs: it adds the lines of JSON, the thread that looks, the time of a job and the end with the server. The second job of Windows, the second way to read the memory and the second list of a group are gone.
- **`reader.py` keeps the jobs only.** Starting, pipes, watching and time come from `helper.py`. The two kinds of kept processes are one (`helper.one_call`).
- **The server has no signal handler any more** (`limits.end_with_server`). It was there for the process for media files alone, and a handler waits until Python can run it. Everything the server starts for a video is a process of `helper.py` now: the system ends it when the server is gone, however that ended. `test_only_a_process_of_helper_py_starts_a_program` keeps it that way.
- **Linux gets its limit through `prlimit`**, right after the start, instead of `ulimit` in a shell in front of each program. So it works in containers without a shell too, and the rule for addresses sees the program itself. Until then, 0.2 ms at most here, a program has the limit of the process that starts it: for one of yt-dlp's twice the limit of that process, 5 GB by default, the same number.
- **Both sides look.** The process for media files looked at itself, the one of yt-dlp was looked at from the server. Now every process of `helper.py` has both: a long step in C holds up one of them at most. On macOS, where the system sets no limit, nothing else would be left while the server is busy.
- **A container where reel-lens is process 1** keeps no ended shell for each call: `Helper.close()` clears it away. This corrects one point of the note on yt-dlp in its own process.

## No limit got weaker

| | before | now |
|---|---|---|
| process for media files, its memory | 4 GB above what it had at its start, seen by itself | 4 GB in all, seen by itself and by the server, with all it starts |
| the same, by the system | 5 GB | 5 GB |
| process of yt-dlp with all it starts | 1 GB and 3 times the size of a file, seen by the server; twice that by the system | the same, and seen by itself too |
| each program of yt-dlp | 4 GB and 10 minutes; 5 GB by the system | the same |
| process for media files inside the one of yt-dlp | counts there, 4 and 5 GB for itself | the same |
| time of each job | 30 seconds to 10 minutes, for sound by its length | the same |
| where the system tells and limits nothing | media: goes on with a line in the log; yt-dlp: no process | the same (`unlimited`) |

- A MemoryError that the code has caught ends the process of yt-dlp only. FFmpeg says for some damaged parts of a file that it has no memory, and the jobs go on without them, as before (`every_memory_error`).
- A process the system stopped before it could say a word counts as too large, not as missing, as `reader.py` had it: the server must not read that file itself.
- On Windows the memory of a program is the sum of what each process in its job has held at most, as `helper.py` had it. The job's own number (`PeakJobMemoryUsed`) is no longer asked for: Wine doesn't give it, so nothing here could check it.

## Checked

- Linux, whole suite: 4517 passed and 15 skipped with ffmpeg on the PATH. Without it 4507 and 15, with the oldest versions `pyproject.toml` allows 4508 and 17, both before the last eight tests came in; those passed without ffmpeg too. None red. Branch coverage 97.28 %.
- The server ended while a step of 20 seconds in C kept Python busy: gone at once after SIGTERM and SIGHUP, before after 16.1 and 16.2 seconds.
- The server ended in 21 ways (SIGKILL to it or to its whole group, SIGTERM, SIGHUP; busy or not; with a file, with a link whose stream ffmpeg fetches, and the same behind a starter): the server and everything it had started gone after 0.02 seconds at most, nothing left.
- A small MP4 whose three tracks state far more pictures than it has: ended at 4.1 GB with the usual message, also when only the server looked and when only the process did. The server stayed at 19 MB.
- A call that opens a file takes 0.127 seconds (0.128 before), the sound of 3 minutes 0.65 (0.68).
- 63 deliberate faults in the three files, one at a time: 56 noticed at once. The other seven have a new or stricter test now. Among them: a starter without a group of its own, the end of a process where there is no shell, and a process that closes its pipe and goes on.
- The rule for the user's own network: none of 22 ways got through, with ffmpeg on the PATH and without, and the three good ones still load.
- Hostile and ordinary answers of a site, 58 cases: every one ends by itself, the server stays at 36 MB, the process and what it started at 2,567 MB at most. When the server was killed after two seconds, no process was left in any of them.

## Good to know

- `helper._begun` tells which modules had a process here. `scripts/check_mcpb.py` asks it, instead of `reader._works`.
- `limits.groups` stays: a process of `helper.py` counts and ends as one group, so nothing in it may have a group of its own. The process for media files that yt-dlp's process starts to read a download through is in that group as well, and needs no shell for its end.
- Tests that change what a process does replace `limits.Program`, not `subprocess.Popen`.

## Open

- Not run on Windows and macOS yet, like the rest of the joint state. Windows' part ran under Wine only: 100 tests of `test_limits.py` and `test_helper.py` passed, five failed because Wine neither limits the memory of a job nor remembers what a process has held at most. FFmpeg read a file in its process there, in a job from its first moment, and ended with the call. Wine showed two tests that would have been red on Windows, and they are changed: one gave the server only a second to start a program, and one dropped a `limits.Program` that still ran, which ends it on Windows, because the job closes with the last handle to it.
- When the time of a program is over inside a process of `helper.py`, only the program itself ends at once, as before. What a starter has started goes on until that process ends, at the latest with the call.
