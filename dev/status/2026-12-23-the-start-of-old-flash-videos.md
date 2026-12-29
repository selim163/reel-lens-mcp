# 2026-12-23, the start of old Flash videos

What changed: `frames._seek` goes to the first keyframe where a video has none up to the moment asked for. Found in the test of the whole joint state (f305ebd) against 0.5.3; the first draft of the fix came from there.

- Reproduced: FLV with the Sorenson codec and a picture that begins 0.12 s after the sound. `frames_at` at 0 ended with "Operation not permitted", and in a call with several moments the early ones were missing without a word. FFmpeg's reader of FLV files answers -1 when no keyframe comes before the moment, and FFmpeg's errors read that as EPERM. H.264 in FLV, AVI and WMV were not affected.
- The draft went to the start time of the video track. This goes to the next keyframe instead, so it also works in a file that was cut in the middle, whose first keyframe comes later than its first packet.
- 0.5.3 refused `.flv` by its name, and gave the picture when the same file was named `.mp4`.
