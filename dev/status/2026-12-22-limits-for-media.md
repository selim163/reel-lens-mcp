# 2026-12-22, limits for media

Limits for very large media files on top of 0.5.2.

## What changed

- `reader.py` (new): everything FFmpeg does with a file happens in a process of its own (`python -P -m reel_lens.reader <file>`): opening, the search for scenes, stills, sound, and reading a download to its end before another program gets it. The process ends itself above 4 GB of memory. The server ends it when a job takes too long: 60 seconds to open a file, 30 for the scenes, 4 minutes for the stills of a call, 10 for reading a download, and for sound 1 minute and a quarter of the longest sound that is allowed. It ends with the server, also when that is killed. One call uses one process per file.
- Once such a process has begun, only its answers count: a crash, a limit or a time-out refuses the file. Only where none has ever begun (no Python to start, a program that blocks it) the server reads files itself, as 0.5.2 did, and says so in the log.
- `frames.MAX_PIXELS`: a picture may have up to 8192 x 8192 pixels. `frames._prepare`: above 4K the decoder gets fewer threads, because each works on pictures of its own. Up to 4K nothing changes.
- `frames.stills` makes the stills one after the other, so the ones made before a time-out are kept; both tools show them and say that some are missing.
- `download.PartCheck` reads each part through before any ffmpeg of yt-dlp gets it. `download.is_from_link`: a download opened by its path keeps the length limit for links.
- `transcribe.decode_audio` counts the seconds before it converts a block, because the length a file states is only an estimate for MP3 and AAC.

## Checked

- Same times, scenes, pictures and samples as 0.5.2 for 125 files made for this: 74 small clips in most containers and codecs, 36 in 8K (H.264, HEVC, AV1, VP9, ProRes, DNxHR, CineForm and others), files in fragments, and ordinary videos of 15 seconds to 3 hours. Same transcripts of two spoken clips of 40 seconds with the models `tiny` and `small`.
- Memory on Linux with 4 cores: at most 2.9 GB for 8K and at most 3.5 GB for six formats in 8192 x 8192. CineForm in 8192 x 8192 needs 4.8 GB, even with one thread, and is refused now, and so is H.264 of that size with 16 reference frames, more than its standard allows. The server itself stays below 0.05 GB while it refuses a file.
- Time of a whole call without a transcript, on Linux: 0.15 to 0.35 seconds more, whatever the length of the video (15 seconds in 1080p: 0.66 to 0.9 seconds; 1 hour: 1.4 to 1.6 seconds). It is the start of Python and its libraries.
- On a core that five programs share, the limits hold and the server opens nothing itself.
- The tests of `test_reader.py` and `test_media_limits.py` also with Python and PyAV for Windows under Wine, except two: Wine doesn't report the peak of the memory and makes no symbolic links.
- 80 deliberate faults, one at a time. 13 were not noticed at first: 11 have a test now, one line was not needed and is gone, and one makes no difference within the limits (`max(1, …)` in `frames._prepare`).

## Not tested

- Real Windows and macOS (the tests have no exceptions for them, so CI runs them), real 8K cameras.

## Good to know

- The limit is a watch in the process that looks every 20 ms, not a limit of the system: Windows needs a job object for that, and macOS has none for memory. So the process can go over it for a moment (about 0.3 GB measured).
- 3 is what `abort()` ends with on Windows, so the exit code for "too large" is 77.
- On Linux a new process starts with the peak memory of its parent in `getrusage`; `reader._memory` reads `/proc/self/status`. On macOS `getrusage` leaves out what the system compresses when memory runs short, so it asks `proc_pid_rusage` too (read in Apple's header, not run there).
- The process moves its pipes away from stdin and stdout first. A library that writes to stdout can't get into the answers, and on Windows loading a library can wait for a read of stdin in another thread.
- FFmpeg's decoders count the padding of a picture for `max_pixels`, so it is a little above `MAX_PIXELS`.

## Open

- Several calls at the same time have the limit each. ffmpeg, which yt-dlp starts to merge parts, has no limit of its own; it gets only files that were read through.
- The setting tables in the READMEs don't mention the limits for own files; the messages do.
