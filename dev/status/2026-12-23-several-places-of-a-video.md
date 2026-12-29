# 2026-12-23, several places of a video

What changed: `frames.py` decodes up to four places of a video at a time, for the search for scenes and for the stills. Before, one decoder went through it with as many threads as FFmpeg likes, which wait for each other: measured on 4 cores, they kept 1.8 to 2.5 of them busy.

- `_scan`: the video in pieces that begin at keyframes (`_pieces`), each at the first multiple of the step after one, so the samples are the same as in one go. `streams.in_order` puts them together. Videos with one keyframe, gradual refresh (no picture right after a "keyframe"), MPEG-TS, MPEG-PS, Ogg (wrong times after a seek), one core and 4K go through one decoder as before.
- `stills`: groups of moments over half a second apart, each where the decoder of the group finds it.
- When the 3 seconds run out, the part looked at closely ends where the first decoder was. What the others saw behind that counts like the keyframes there (`_Samples.ahead`).
- `_changed`: the comparison of the samples in fixed memory of four pictures, a quarter of the time.

## Measured

Linux, 4 virtual cores, before (55153dd) and now in turn, medians of 3 to 5, seconds for the search and the stills together:

| Video | before | now | 2 cores before | 2 cores now |
|---|---|---|---|---|
| 8 s, 360p | 0.18 | 0.16 | 0.25 | 0.22 |
| 27 s, 360p | 0.54 | 0.39 | 0.69 | 0.48 |
| 1 min, 1080p | 1.78 | 1.0 | 2.09 | 1.54 |
| 30 s, 1080p portrait | 1.99 | 1.1 | 2.36 | 1.72 |
| 1 min, 720p | 2.13 | 0.9 | | |
| 30 s, 1080p portrait, AV1 | 2.49 | 1.1 | | |

On one core as long as before. Memory in 1080p up to 106 MB more (163 -> 269 MB). In 4K four decoders took up to 560 MB more for 14 % less time, so 4K keeps one; in 1440p it is two.

The same selection, samples and stills, bit for bit, in 29 formats and codecs (H.264 also with open GOPs, in fragments and cut between keyframes, HEVC, HDR, VP8, VP9, AV1, MPEG-2, MPEG-4, ProRes, MJPEG, WMV, both kinds of FLV, variable frame rate) and in eight longer clips. 24 damaged files: as many pictures as before and the same errors. What a decoder paints over a damaged place differs, as it did before between computers with one and four cores.

With gradual refresh the try costs 0.1 to 0.15 s.

## Tried and dropped

- Leaving out frames no other frame needs for the stills as well: 0 to 0.1 s. It would need a word from the search to the stills on which moments allow it.
- No deblocking (`skip_loop_filter`): under 10 %, and other pixels.
- More threads for one decoder (8 to 16): 10 to 25 %.
- Four pieces instead of eight in a minute: 5 % less in even videos, up to 60 % more where a part is much harder to decode than the rest.

## Open

- Not measured: more than 4 cores, Windows, macOS.
- On a computer five times slower than this one, or in VP9 with few keyframes, the closely looked at part from the start can be shorter than before (3 instead of 7 s of a VP9 clip with a fifth of the time), although all decoders together see more.
