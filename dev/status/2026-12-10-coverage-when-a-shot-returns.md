# 2026-12-10, coverage when a shot returns

- Repeat removal now checks the same two-slot gap as the frame budget. Prefer the longer appearance. If dropping the shorter one opens a gap above two slots, drop the one that leaves a smaller local gap. Compare the completed selection with the original rule and take the new one only when its longest gap is shorter. Two generated clips exercise opposite ends of the timeline.

Correction to the archived entry "2026-12-04, scene selection"

- Repeats are still compared in normalised grey, so two moments that differ only in colour can count as the same. The gap check now applies to repeats too, but a sequence of local choices can still leave a gap.

- Measured: Both generated clip tests failed on 0.5.1. The independent review found no corresponding repeats in the scene benchmark. In 20,000 synthetic timelines (Python random seed 149, 3 to 16 shots, 2 to 8 possible motifs, no adjacent repeats, lengths uniform from 0.3 to 6 s, budgets 1 to 12) the previous patch shortened 3,342 maximum gaps but lengthened 314 versus 0.5.1. The revised patch shortened 7,399, tied 12,601 and lengthened none. Mean longest gap in frame slots (seconds times budget divided by duration) was 2.757, 2.592 and 2.295 for 0.5.1, the previous patch and this revision. The corresponding 95th percentiles were 6.111, 5.827 and 4.524. On the two generated 12 s clips, median pick_scenes time in 21 rotating runs per version on Windows was 59.88/60.52/60.98 ms in forward order and 39.26/40.96/38.78 ms in reverse order. Other tests ran concurrently. These timings do not establish a speedup.
- Not tested: Real footage, other machines or a controlled throughput benchmark.
- Open: These are local choices with a final comparison to the old selection. This bounds the longest gap relative to the old rule, but does not find the globally best selection or guarantee a two-slot maximum.
