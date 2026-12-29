# 2026-12-23, frames nobody sees

What changed: on the way from a keyframe to a still, `frames.py` no longer decodes frames that nobody sees and no other frame needs. Choosing among the scenes compares far fewer of them in full. Both give the same pictures as before. This was tried and dropped in `2026-12-23-several-places-of-a-video.md`, because the decoder has to know which moments are asked for; `decode_frames` now takes them (`asked`).

- `_needless` decides for each packet. A frame can be left out when another one, already sent to the decoder, is shown after it and not after the next moment asked for: encoders send the frame that others look ahead to first. The decoder itself leaves out only what nothing refers to (`skip_frame = NONREF`). Without a later frame known, everything is decoded, so a video without B-frames takes as long as before.
- Only in MP4, MOV, Matroska, WebM and FLV, where a packet is one whole picture with its time. In MPEG-TS and MPEG-PS it can be half of one, or have no time.
- Frames that an edit list leaves out don't count as the later one. A phone that cuts the end off a video leaves them in the file, and without this the last still was one or two frames early in 4 of 10 such cuts.
- Nothing is left out before the decoder has given its first frame. H.264 without keyframes builds the picture up over several frames (intra refresh), and FFmpeg counts those it has decoded until it gives one. With B-frames 14 to 38 of 116 moments of such a clip, asked for one at a time, had no picture; found in the review, now none is missing.
- `_select`: two scenes more than two slots apart matter only when they look the same. A sixteenth of the rows tells for most pairs that they don't; only the others are compared in full. More scenes than frames never leave a choice in which every gap is too wide, so the distance to a far neighbour was never used.

## Measured

Linux, 4 virtual cores, seconds, medians, before (b9ac2ef) and now in turn:

| Clip | stills before | now |
|---|---|---|
| 1 min, 1080p portrait, moves all the time | 0.90 | 0.69 |
| 27 s | 0.25 | 0.18 |
| 8 s | 0.165 | 0.113 |
| 1 min, no B-frames | as long as before | |

- The choice among 181 scenes takes 0.2 instead of 0.31 s. In 4000 made-up lists of scenes it is the same as before.
- Every picture of clips with even and uneven frame rates, open GOPs, up to 8 B-frames in a row and a B-pyramid comes at its own time, asked for alone and together (`test_an_uneven_frame_rate_shows_every_picture_at_its_time`).

## Tried and dropped

- Leaving out frames others refer to only within their group (`BIDIR`): other pictures.
- Not decoding the frames of a group behind the last moment looked at: 0.1 s.
- The search without the deblocking filter: a tenth of its processor time, 0.2 s in a minute of 1080p, for other pixels.
- A colour-free decoder: FFmpeg has one, but PyAV's wheels are built without it.

## Open

- VP9 and AV1 have no B-frames in this sense, so they take as long as before.
