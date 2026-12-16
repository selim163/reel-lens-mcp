# 2026-12-12, mirrored video frames

- `frames._display_image` checks the display matrix for reflections and applies the matching transpose before cropping. The regression uses four coloured corners and checks the displayed top left for both mirror directions, with and without a quarter turn.
