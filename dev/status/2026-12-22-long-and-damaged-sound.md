# 2026-12-22, long and damaged sound

Found with a search for faults nobody had reported: about 30,000 videos in 24 formats, damaged on purpose (bytes, lengths, boxes, cuts, doubled parts), went through `watch_file`, `frames_at` and `load_audio`. No crash and no endless call; six faults in the sound, fixed here.

## What changed

- `long_audio.py` (new): three steps of faster-whisper 1.2.1 work through the sound in parts instead of all at once: the spectrogram, the joining of speech (`collect_chunks`) and the Silero voice check. `transcribe._model` puts them in once. Each one falls back to faster-whisper's own code when that fails or looks different, except when memory runs out, because the original needs more.
- `transcribe.load_audio`: every FFmpeg error of a packet skips that packet (the AAC decoder answers EPERM for some), samples beyond 8 times full volume and NaN become silence (`LOUDEST`), a change of sample rate or channels gets a new resampler, a frame of no possible sound is skipped, and the first track FFmpeg has a decoder for is used.

## Measured (4 CPU cores, Linux, model tiny with 2 threads, real English speech with pauses)

| Sound | Before | Now |
|---|---|---|
| 20 min, peak memory of the process | 1218 MB | 512 MB |
| 60 min, peak memory | 3219 MB | 824 MB |
| 60 min, until the first words | 24.5 s | 13.9 s |
| 180 min, peak memory | 11.7 GB (another measurement, version 0.5.1, model small) | 1861 MB |
| 180 min, until the first words | not measured with this sound | 41.5 s |

- The transcript of the 20 min sound is the same to the last digit: times, words and log probabilities of 249 segments.
- The numbers of the spectrogram differ from the original by at most 6e-8 in about 1 of 200,000 values: the matrix product rounds the last bit differently for blocks of another width. The voice check and the joined speech are equal.
- A limit at full volume instead of 8 times: 73 LibriSpeech clips at 2.5 times full volume had 13.8 % wrong words instead of 12.3 %, at 1.3 times 11.7 % instead of 12.0 %. So only damage is cut.
- Damaged AAC packets gave samples up to 846,673 times full volume; about a third of the AAC files with some damaged packets held one beyond 1000 times.
- 18 faults planted in the new code: every one is caught by a test.

## Not tested

- Windows and macOS (nothing here depends on the system), a graphics card, faster-whisper before 1.2.1 (there the signatures decide whether the steps go in).

## Open

- A read error in the middle of a file still ends the transcript, and a file that ends early gives no hint that a part is missing.
- Four changed bytes in an MP4 (track number 0xffffffff) make FFmpeg take 3.5 s for every time it opens the file; a call has no time limit for FFmpeg's work.
