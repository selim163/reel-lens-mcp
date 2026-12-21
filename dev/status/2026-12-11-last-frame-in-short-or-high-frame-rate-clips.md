# 2026-12-11, last frame in short or high frame rate clips

- Keep the unrounded duration until display. Use the longest track when all tracks start at zero, have known lengths and agree with the total to within half a microsecond. A 242-frame MP4 at 480 fps ends at 0.504167 s. Clamping to 0.50 s lost the blue last frame at 0.503 s and at the end. The offline test checks the JPEG colours in the tool result.

- Measured: With 242 frames at 480 fps, the independent review measured 0.504167 s instead of 0.5 s. `frames_at` reached the last frame and the 30 fps clips were unchanged. At 30000/1001 fps, the fourth of four uniform samples in a 56-frame MP4 landed 0.292 microseconds before the cut at frame 49. With and without a shorter audio track, the last sample was red before the correction and blue afterwards.
- Not tested: Durations from damaged container metadata.
- Open: Files with offset tracks or incomplete timing still use the container duration when available, including its microsecond rounding.
