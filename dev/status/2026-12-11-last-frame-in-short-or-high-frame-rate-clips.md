# 2026-12-11, last frame in short or high frame rate clips

- Keep the duration PyAV reports until display. A 242-frame MP4 at 480 fps ends at 0.504167 s. Clamping to 0.50 s lost the blue last frame at 0.503 s and at the end. The offline test checks the JPEG colours in the tool result.

- Measured: With 242 frames at 480 fps, the independent review measured 0.504167 s instead of 0.5 s. `frames_at` reached the last frame and the 30 fps clips were unchanged.
- Not tested: Durations from damaged container metadata.
- Open: None identified.
