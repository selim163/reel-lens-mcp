# 2026-12-22, limits for media

Limits for very large media files on top of 0.5.2.

## What changed

- `reader.py` (new): everything FFmpeg does with a file happens in a process of its own (`python -P -m reel_lens.reader <file>`): opening, the search for scenes, stills, sound, and reading a download to its end before another program gets it. The process ends itself above 4 GB of memory. The server ends it when a job takes too long: 60 seconds to open a file, 30 for the scenes, 4 minutes for the stills of a call, 10 for reading a download, and for sound 1 minute and a quarter of the longest sound that is allowed. It ends with the server, also when that is killed. One call uses one process per file, and another for the sound, whose transcription can outlast the call.
- Once such a process has begun, only its answers count: a crash, a limit or a time-out refuses the file. Only where none has ever begun (no Python to start, a program that blocks it) the server reads files itself, as 0.5.2 did, and says so in the log.
- `limits.py` (new): every program that has to do with a video is a `limits.Program`: the process of `reader.py`, the look at each downloaded part, and all that yt-dlp starts (ffmpeg, ffprobe, Deno or Node.js), through the one class yt-dlp has for that. Two limits hold for a program and what it starts:
  - The system refuses more than 5 GB: on Linux for each process (`RLIMIT_DATA`), on Windows for all of them together (a job object, which also ends them with the server). macOS has no such limit.
  - reel-lens looks every 20 ms and ends them above 4 GB, after ten minutes, or when stdout is more than 16 MB. Of stderr it keeps the last megabyte.

  Where one of the two can't be had, the log says so and the program runs with the other.
- What ffmpeg writes for a download ends just over `REEL_LENS_MAX_FILESIZE_MB`, and the file is refused then.
- `frames.MAX_PIXELS`: a picture may have up to 8192 x 8192 pixels. `frames._prepare`: above 4K the decoder gets fewer threads, because each works on pictures of its own. Up to 4K nothing changes.
- `frames.stills` makes the stills one after the other, so the ones made before a time-out are kept; both tools show them and say that some are missing.
- `download.PartCheck` reads each part through before any ffmpeg of yt-dlp gets it. `download.is_from_link`: a download opened by its path keeps the length limit for links.
- `transcribe.decode_audio` counts the seconds before it converts a block, because the length a file states is only an estimate for MP3 and AAC.

## Checked

- Same times, scenes, pictures and samples as 0.5.2 for 125 files made for this: 74 small clips in most containers and codecs, 36 in 8K (H.264, HEVC, AV1, VP9, ProRes, DNxHR, CineForm and others), files in fragments, and ordinary videos of 15 seconds to 3 hours. Same transcripts of two spoken clips of 40 seconds with the models `tiny` and `small`.
- Memory on Linux with 4 cores: at most 2.9 GB for 8K and at most 3.5 GB for six formats in 8192 x 8192. CineForm in 8192 x 8192 needs 4.8 GB, even with one thread, and is refused now, and so is H.264 of that size with 16 reference frames, more than its standard allows. The server itself stays below 0.05 GB while it refuses a file.
- Time of a whole call without a transcript, on Linux: 0.15 to 0.35 seconds more, whatever the length of the video (15 seconds in 1080p: 0.66 to 0.9 seconds; 1 hour: 1.4 to 1.6 seconds). It is the start of Python and its libraries. With `limits.py`, a clip of 30 seconds in 720p from a server on the same computer (medians of three runs): the file 1.76 seconds as before, a link to it 2.1 instead of 2.05, HLS 2.6 instead of 2.3, HLS with picture and sound apart 2.7 instead of 2.3. Each part is read once more.
- With `limits.py` as before: stills of 8K HEVC and VP9 (6.5 and 5.6 seconds a call, before 6.8 and 5.6), 4 hours of sound (14.4 seconds, before 15.6). Joining picture and sound of a 56 MB download takes 10 to 25 ms longer (medians: 434 and 449 ms, before 409 and 439). Deno 2.9.10, Node.js and Bun run with a system limit of 1 GB too. It has to be `RLIMIT_DATA`: Deno reserves far more addresses than it uses and ends at once under `RLIMIT_AS`.
- While one long step keeps Python busy for 8 seconds, the system's limit ends a program on Linux.
- `test_no_program_is_started_past_the_limits` reads the code of reel-lens and yt-dlp and fails when either starts a program in another way. If a later yt-dlp does, the log says so.
- `scripts/check_fresh_install.py` and `scripts/check_mcpb.py`, which CI runs on Linux, Windows and macOS, fail when the process of `reader.py` doesn't start or the log says that a limit is missing. The tools work without that too, so nobody would notice.
- On a core that five programs share, the limits hold and the server opens nothing itself.
- The tests of `test_reader.py` and `test_media_limits.py` also with Python and PyAV for Windows under Wine, except two: Wine doesn't report the peak of the memory and makes no symbolic links.
- 80 deliberate faults, one at a time. 13 were not noticed at first: 11 have a test now, one line was not needed and is gone, and one makes no difference within the limits (`max(1, …)` in `frames._prepare`).

## Not tested

- Real Windows and macOS (the tests have no exceptions for them, so CI runs them), real 8K cameras. Under Wine a program begins in its job and ends with all it started; Wine has no memory limit for jobs, so that part has not run anywhere yet.

## Good to know

- The 4 GB are a watch that looks every 20 ms, so a program can go over them for a moment (about 0.3 GB measured). On macOS nothing stands behind it: for ffmpeg it comes late there while another call keeps Python busy with a single long step. The process of `reader.py` also watches itself.
- On Linux the watch sees the program itself, not what it starts; the system's limit holds for those. A lower limit the user has set stays.
- On Linux and macOS a program has a process group of its own, so that all it started can be ended with it. When an app ends the server with SIGTERM or SIGHUP, the server ends them first. After SIGKILL it can't: the process of `reader.py` still ends by itself, but an ffmpeg that is just joining parts finishes that, and nobody looks at its ten minutes any more. On Linux the system's limit for its memory still holds. On Windows all of them end with the server in any case. Python handles these signals between two of its own steps, so while a single long one runs the server ends only after it (19.6 seconds measured in the review, at once before).
- An update, or cleaning uv's cache, can take reel-lens away while the server runs. Then no new process starts, and the message says that the file may be fine and the app needs a restart.
- 3 is what `abort()` ends with on Windows, so the exit code for "too large" is 77.
- On Linux a new process starts with the peak memory of its parent in `getrusage`; `limits.memory` reads `/proc/<pid>/status`. On macOS `getrusage` leaves out what the system compresses when memory runs short, so it asks `proc_pid_rusage` too (read in Apple's header, not run there).
- The process moves its pipes away from stdin and stdout first. A library that writes to stdout can't get into the answers, and on Windows loading a library can wait for a read of stdin in another thread.
- ffmpeg can end with 0 after the system refused it memory, with a file that stops early. For MP4, MOV and AVI it says so, and then the file is refused; a damaged MP4 in fragments can have it say the same (8 of 720 in the review), so the message names both reasons; for Matroska and NUT it says nothing (measured with a limit made small for it).
- FFmpeg's decoders count the padding of a picture for `max_pixels`, so it is a little above `MAX_PIXELS`.

## Open

- Several calls at the same time have the limit each, and so does each program.
- The setting tables in the READMEs don't mention the limits for own files; the messages do.
