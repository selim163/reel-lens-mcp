# 2026-12-12, edge crops on tiny frames

- `frames._fit` keeps the first pixel of a crop inside the image even when a coordinate rounds to its width or height. Three tests check the JPEG dimensions and colour at the right edge, bottom edge and corner of a 10 by 10 clip.
