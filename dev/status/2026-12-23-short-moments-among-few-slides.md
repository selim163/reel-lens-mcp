# 2026-12-23, short moments among few slides

What changed: a video of 10 minutes or more whose sheets show no more than 12 different pictures (a talk with a few slides, a quiet screen recording) comes as single frames in full size. Their moments were those of the sheets alone. Now the search for scenes runs too, and the pictures of the sheets that none of its moments shows are added, up to the same 12 (`server._frame_times`, `_with_slides`).

Why: the sheets look at a video of 20 minutes about every 5 seconds, at one of an hour about every 7. An error message that stands for a second falls between two looks, and the report then said "No other picture differed clearly from the one before it". The search for scenes looks twice a second while its time lasts, but less often than the sheets in what is left of a very long video, so both count. The report now says how far apart the pictures were that it compared and that a short moment can be missing.

Measured (Linux, 4 cores): made screen recordings, 1080p, six pages, six messages of a second each, how many of them the AI is shown.

| Recording | Before the sheets | With the sheets | Now |
|---|---|---|---|
| 20 minutes | 4 of 6 (another day 5), 4.2 s | 1 of 6, 3.1 s | 5 of 6, 5.5 s |
| 60 minutes | 0 of 6, 3.8 s | 1 of 6, 4.3 s | 1 of 6, 6.3 s |

In an app that takes 1 MB per answer (three sheets) it is 5 and 0 now, and was 1 and 0.

Six faults planted in the new lines, each with a red test.

## Open

- With more than 12 different pictures the sheets stay as they were: what stands for a shorter time than their pictures are apart can be missing, and the report says so.
- An hour with such a message: still mostly missed, and the report says so.
