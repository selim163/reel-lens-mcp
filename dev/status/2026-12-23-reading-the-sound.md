# 2026-12-23, reading the sound faster

What changed: `transcribe.load_audio` collects the resampled sound in FFmpeg's own buffer (`av.AudioFifo`) and hands it to NumPy a second at a time. Before, each packet went through Python and NumPy on its own (`to_ndarray`, the check for damaged samples, the store in half precision, a `Fraction` for its time): 465,000 packets in three hours, which took longer than all the decoding.

- The times are looked at packet by packet as before, now with whole numbers instead of a `Fraction`. At a gap the buffer is emptied first, then the silence follows.
- Sound that needs no conversion (16 kHz, mono, float) comes out of the resampler with the clock of its file, and `AudioFifo` refuses a second clock. So every frame gets the same one, and no time.
- A file can begin with sound that needs no conversion and then change its form (seen by the reviewer in a CAF file made for it, never in a real one). PyAV's resampler then hands on everything that follows as it is, `AudioFifo` refuses it, and the whole transcript was missing; before, the rest was noise. Now such a change is handled as any other.
- Tried first: the resampler's `frame_size`, as fast. It hides a gap within a second, so each gap needs a fresh resampler, about 5 ms, and a file full of small gaps would take minutes.

## Measured

Linux, 4 virtual cores, the meeting of 3:00:09 h (`mp4`, AAC), nothing else running:

| | Before | Now |
|---|---|---|
| reading the sound | 38.5 s | 13.8 s |
| first line of the transcript | 42.5 s | 27.5 s |

The reviewer read three hours of other sound (AAC, 48 kHz, stereo) in 24 s before and 13 to 16 s now, and found no difference in 4,640 comparisons of 180 kinds of files, whole, cut off and damaged.

30 minutes of it: 4.3 to 4.4 s before, 2.4 to 3.5 s now; decoding and resampling alone take 1.6 s.

The sound is the same, bit by bit: the meeting, and 13 files made for it (AAC in `mp4`, `mkv` and `ts`, Opus and Vorbis, MP3, FLAC, 16 and 8 kHz WAV, two with gaps, one that begins late), with PyAV 19.0.2 and 14.1.

18 faults planted one at a time: 15 noticed. For one more there is a test now (a read error within the first second). Two are left: cutting the position off instead of rounding it moves a gap by one sample at most, and the check for a frame with a time but without a clock, which was there before.

## Open

- Of the 27.5 s to the first line, 14 are still the reading. Hearing could begin while it goes on; that needs a sound that grows, and cuts that don't depend on the whole length.
- Whisper's encoder hears the first half minute twice, once to find the language (about 3 s on one thread).
