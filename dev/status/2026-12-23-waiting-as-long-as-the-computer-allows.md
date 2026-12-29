# 2026-12-23, Whisper's threads wait as long as the computer allows

What changed: on Linux, Whisper's computing threads (GNU OpenMP) wait for each other long while the computer is free and briefly while other programs need the cores (`waiting.py`). Since `2026-12-22-long-sound-in-pieces.md` they always waited briefly, which made every transcript after the first slower on a free computer (`2026-12-23-short-clips-in-the-joint-state.md`: about 1 s of 6.6).

- The library reads the number of rounds once, when it is loaded (`GOMP_SPINCOUNT`). It keeps to a second one, 1000 with `OMP_WAIT_POLICY=ACTIVE`, for as long as it has more threads than there are cores. So a thread that opens a team of cores + 1 threads, each of which frees nothing and then sleeps, switches it over, and the end of that thread switches it back. This is read in libgomp's source (`gomp_managed_threads`, `config/linux/wait.h`) and measured below.
- How busy the computer is comes from `/proc/pressure/cpu`, ten times a second and only during a transcription: the share of time in which some thread waited for a core. Whisper alone gives 0.01 or less, with one core busy elsewhere it is 0.12 to 0.25. A transcription begins with brief waits; three calm looks in a row allow the long ones, one busy look ends them.
- It stays with brief waits where that file is missing, with more than 16 cores, or with `OMP_THREAD_LIMIT` or `OMP_DYNAMIC` set. What the user sets for `OMP_WAIT_POLICY` or `GOMP_SPINCOUNT` stays as it is.

## Measured

Model `small`, loaded, 4 virtual cores, Linux, medians in seconds, the transcription alone; "busy" is a program that keeps that many cores at work.

| Clip | Other programs | 1000 rounds, as before | 20,000 rounds, not switched | Now |
|---|---|---|---|---|
| 27 s | none | 2.34 | | 2.23 |
| 1 min | none | 4.12 | | 3.82 |
| 27 s | 1 core | 5.50 | | 5.49 |
| 1 min | 1 core | 9.42 | 18.9 | 9.52 |
| 27 s | 2 cores | | 27.9 | 5.4 |

The texts are the same. On another computer of the same kind but slower, long waits were worth 1 s of 6.6 at 27 s.

## Not measured

More than 4 cores, ARM (its wheel brings the same library), old kernels. Windows and macOS builds of CTranslate2 use other libraries and are left alone.
