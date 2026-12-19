# 2026-12-12, edge crops on tiny frames

- `frames._fit` keeps the first pixel of a crop inside the image even when a coordinate rounds to its width or height. Three tests check the JPEG dimensions and colour at the right edge, bottom edge and corner of a 10 by 10 clip.

- Measured: The independent review checked 66,360 crops on a fine grid for images from 1 to 64 pixels. Black padding appeared in 7,984 cases before the fix and none afterwards. Images wider and taller than 10 pixels were unchanged.
- Not tested: Real recordings at these tiny sizes.
- Open: None identified.
