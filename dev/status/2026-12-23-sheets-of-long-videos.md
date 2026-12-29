# 2026-12-23, sheets of long videos

What changed: a video of 10 minutes or more is shown as up to 256 small pictures of all of it, on up to four sheets of 64 with the time above each (`sheets.py`), instead of 12 single frames. Three sheets in apps that take 1 MB per answer. `frames_at` has `between=[start, end]`: the same for a part. Single frames as before with `frames` or `scenes=false`, and when a sheet would leave out more than a twelfth of the video.

Why: the words of a long video were complete, its pictures were not. In five videos of 89 to 140 minutes never used while building this (61 questions from a public data set about something on screen, each with its moment), the 12 frames showed 4 of the 61 moments, the four sheets 35, three sheets 29.

Measured (4 cores, no graphics card):

- Time for the pictures of those five videos: 2.1 s each instead of 4.8 s. A video of 11.8 hours (720p, 3.2 GB): 2.3 s, 313 MB of memory.
- Tokens in Claude (28-pixel patches, checked in the vision docs on this day): about 8,000 for four sheets, 9,300 for 12 frames before.
- An AI (Sonnet 5.6, one reader per video and version, answers graded against the data set) answered random questions about whole videos, the conditions written down before:

| 4 videos, 67 questions | right | wrong | tokens | calls of `frames_at` | what they showed | reader's time |
|---|---|---|---|---|---|---|
| 12 frames | 57 | 8 | 537,301 | 29 | 418 single frames | 471 s |
| sheets | 57 | 7 | 349,941 | 33 | 92 single frames, 18 sheets | 323 s |

  So the answers were not better, which had been the condition (10 points more right ones, also with at most three calls of `frames_at` in the second half): a diligent AI makes up for 12 frames with up to 170 single ones, and many of these questions name their moment. What the sheets save is the work: 35 % of the tokens for the same answers, and 92 single frames and 18 sheets to look at instead of 418 single frames.
- A detailed report on the 102-minute show had 37.5 of 40 facts chosen before. A ready-made prompt for such reports brought 38.5 for the same tokens, so it was not built.
- VP9, AV1, HEVC, MPEG-4, WMV2, MJPEG and GIF: times and pictures right.

How it decides: two looks per small picture, the one that differs more from the picture before is taken; what looks the same is left out. With 12 or fewer different pictures (a talk with a few slides) they come in full size. A part without a readable picture is named in the report.

Whole suite on Linux, Python 3.13, 4 cores: 4806 passed, 18 skipped.

Not tested: the oldest versions, a computer without ffmpeg, Windows and macOS, other AIs than Sonnet 5.6, whether other apps shrink the sheets before the AI sees them.

Open:

- In a video of two hours the four sheets show a picture every 28 seconds, so what lasts a few seconds is still missed; the report says how far apart the pictures are. `between` with a few minutes finds it.
- CLAUDE.md's layout list doesn't name `sheets.py` yet.
- Recordings longer than 8 hours (`REEL_LENS_MAX_MINUTES` ends at 480): links are refused, files are heard only up to the limit. Measured with the limit lifted on a file of 11.8 hours, nothing built: the sound is read in 95 s, the transcript would take about 65 minutes (extrapolated from 332 minutes heard in 30) with 3.05 GB of memory at most in its first minute, and be about 300,000 tokens (estimate), so an AI has to read it hour by hour. An unfinished transcript is only in memory: closing the app starts it again.
- Cutting by the transcript's times works for a rough cut: 16 of 16 random parts of a talk, cut from the time of the first line to that of the next line plus one second, had their first words, and 15 their last three as in the transcript (the other one was heard in different words).
