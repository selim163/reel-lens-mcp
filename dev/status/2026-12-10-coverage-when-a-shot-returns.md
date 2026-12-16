# 2026-12-10, coverage when a shot returns

- Repeat removal now checks the same two-slot gap as the frame budget. When only one occurrence can be dropped without opening such a gap, drop that one. Otherwise keep the longer appearance as before. Two generated clips exercise opposite ends of the timeline.

Correction to the archived entry "2026-12-04, scene selection"

- Repeats are still compared in normalised grey, so two moments that differ only in colour can count as the same. The gap check now applies to repeats too, but a sequence of local choices can still leave a gap.
