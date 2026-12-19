# 2026-12-12, mirrored video frames

- `frames._display_image` checks the display matrix for reflections and applies the matching transpose before cropping. The regression uses four coloured corners and checks the displayed top left for both mirror directions, with and without a quarter turn.

- Measured: In the independent review, all 16 combinations of quarter turns and reflections matched FFmpeg's autorotation. The earlier implementation differed in eight cases.
- Not tested: Real phone recordings and angles other than multiples of 90 degrees. Those angles retain their previous handling.
- Open: None identified.
