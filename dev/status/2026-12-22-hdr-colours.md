# 2026-12-22, HDR colours

## What changed

- `hdr.py` (new): a frame tagged PQ or HLG is converted to sRGB after scaling and cropping, with numpy. White (203 nits, ITU-R BT.2408) stays nearly white, what is brighter is squeezed into the top (`KNEE`, `BEND`).
- Scene selection is unchanged: its thumbnails are normalised anyway.

## Measured

- Self-made lossless HEVC, 10 bit, twelve known colours: mean error 46.5 (PQ) and 25.4 (HLG) of 255 before, 4.4 and 3.3 now. White is 240 instead of 255 on purpose, so that two, three and four times that brightness still differ (HLG and PQ, test).
- 109 ms for a frame of 1024 x 576 on 4 CPU cores.

## Tried and dropped

- FFmpeg's `scale` filter with `intent=relative_colorimetric`: 4.0 and 3.8, but everything brighter than white becomes one white area; with `perceptual` 40 and 29.
- A colour table in Pillow (33 to 65 steps): up to 12 levels off for greys between its steps.

## Not tested

- Real phone recordings. Dolby Vision profile 5 has no HDR10 or HLG picture inside and keeps wrong colours; iPhones record profile 8.4, which has one.
