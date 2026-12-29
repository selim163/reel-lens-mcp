# 2026-12-23, listening for sounds in a third of the time

What changed: `sounds._scores` has up to four runs of the recogniser at a time, a thread each, instead of one on four threads. It listens to what is around the windows (10 s each) only in batches where something is in one of the windows themselves (4 s each): without that the result was zero anyway, and it was five of seven parts of the work. The batches are made up as before, because the model scales its numbers for a whole batch.

`streams.at_once` says how many pieces of such work may go on at a time: one for each core, up to four, and only as many as the free memory allows, with the same 2 GB left for other programs. `streams.in_order` now works without a thread where the count is 1. Before, its thread went on with the next part while the caller still looked at the last one.

Measured on Linux with 4 cores, both versions in the same hour:

| | Before | Now |
|---|---|---|
| meeting of three hours | 95.0 s | 32.8 s |
| 20 minutes of it | 10.6 s | 4.1 s |
| 20 minutes of it, one core busy with something else | 13.7 s | 5.0 s |
| 20 minutes of it, one core only | 15.6 s | 8.0 s |
| 16 minutes of singing | 8.2 s | 5.3 s |

The result is the same in the three hours and in 190 other recordings (92 noises, 96 with singing, one in Khmer, a meeting). The raw scores behind it can differ in their last digit: by 1.2e-7 at most, in 26 of the 259 short recordings of the review. At its peak it needs 80 MB more than before.

The report now says about half as long as before when it tells how long the sounds still take (`report.SOUNDS_PACE`).

## Open

- Not measured on Windows and macOS.
