# 2026-12-23, the transcript begins beside the frames

What changed: a call starts its transcription before it picks the still frames, not after them (`background.begun`, used in `server._analyse`). Whisper is what a call waits for, so the time for the frames is no longer added to it in full.

- `begun` starts the same background job that `follow` waits for afterwards. A call that fails over its frames leaves no work behind: the job ends before Whisper loads (or is downloaded), or at its next line, unless another call has asked for the same file.
- An error of the transcription is told once and costs no frames, as before. If the job can't start early, the call goes on, and `follow` tells why.
- Decoding takes 1.3 to 1.5 times as long beside Whisper on four cores and up to 1.75 times on two. The search for scenes looks closely for 3 seconds only, so in videos of two to five minutes it would have seen less than alone. It gets 1.75 times as long while Whisper listens (`BESIDE_WHISPER`), and as long as before when the transcript is in the cache.

## Measured

Through the server, model `small` loaded, Linux, virtual cores, medians in seconds. "0.5.3" is the release that is being prepared, "before" 55153dd. "Now" includes the frames of the note on several places of a video. "With the sound" adds the changes of the same day that make Whisper and the search for sounds listen once and at the same time; they are a branch of their own.

| Clip | cores | 0.5.3 | before | now | with the sound |
|---|---|---|---|---|---|
| 8 s | 4 | 1.91 | 2.21 | 2.00 | 1.42 |
| 27 s | 4 | 3.08 | 3.65 | 3.17 | 2.46 |
| 1 min, 1080p | 4 | 5.91 | 6.89 | 5.91 | 5.64 |
| 8 s | 2 | 3.56 | 3.75 | | 2.59 |
| 27 s | 2 | 6.35 | 6.92 | | 5.24 |
| 1 min, 1080p | 2 | 12.49 | 13.36 | | 11.66 |

- The first call of a fresh server on two cores, 1 min: 15.3, 15.7 and 14.2 s ("with the sound"); most memory of all processes 948, 1032 and 986 MB.
- The answers of "before" and "now" are the same, text and frames, also for 4K, HDR, HEVC, VP9, AV1, MPEG-2, WMV and FLV (12 clips). 0.5.3 has no search for sounds and took evenly spaced frames in the clip of one minute, because its search ran out of time.
- The scenes of a 2 and a 3 minute talk on two cores beside Whisper are those of the search alone; without `BESIDE_WHISPER` they were not. In 4 minutes it looks closely up to 183 to 201 s instead of 112 to 114 (alone: 230).

## Open

- A model that has to be downloaded first is downloaded to its end when the call fails over its frames after that began.
- Not measured: more than 4 cores, Windows, macOS, graphics cards.
