# 2026-12-24, a benchmark for the still frames

- What: `scripts/bench_scenes.py` makes clips whose events are known, chooses the moments as `watch_file` does and counts an event as shown only when one of the pictures the model gets shows it. With `--baseline` it compares two versions case by case and fails when one got worse. It was written on 2026-12-14 and used for the scene scan with a time budget and the choice of scenes in moving videos (notes of 2026-12-22), but was never in the repository, so nobody else could repeat those figures.
- Changed for today's code:
  - The scan no longer goes by the number of pixels alone. The case `keyframes` is called `large` now: its clip is above `FULL_SCAN_PIXELS`, so the frames no other frame needs are left out, but the scan sees all of it.
  - When the 3 s of the scan (`SCAN_SECONDS`) run out, the rest is looked at by its keyframes. The selection doesn't say so when those are a second apart, as in these clips. So every selection that took 3 s or more counts as one whose time can have run out, and no comparison is made with it.
  - The videos are read through `reader.py`, in a process of its own, as for `watch_file`. The tests read them in their own process (24 s instead of 85 s), and one test compares the two.
- Measured (Linux, 4 cores, PyAV 19.1.0, full profile, seed 7): the same result in all 16 cases as on `bd4c917` on 2026-12-14. Shown are 0, 1, 3 and 6 of 6 white flashes of 1, 2, 5 and 15 frames and 0 of 6 colour flashes of 5; a change to a colour as bright as the one before and a slow drift between two such colours are still missed. 130 s with new clips, 38 s with kept ones.
- Not covered: the part of a video that is looked at by its keyframes only, a cut back to the same shot, real recordings.
- Not tested: Windows and macOS.
