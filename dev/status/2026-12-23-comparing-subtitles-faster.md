# 2026-12-23, comparing a site's subtitles with the sound faster

What changed:

- `transcribe._speech` searches a long recording for speech in up to four pieces at a time. They are the same pieces of ten minutes as before, so the result is the same.
- After the first place, `_listen` has Whisper hear two places at a time, with half of the threads each, where the processor and the memory allow it. The first one is heard alone, because most subtitles that do not fit fail there.

Together with hearing short sound once (see the note on that), measured on Linux with 4 cores, both versions in the same hour, the model `small` not loaded yet:

| | Before | Now |
|---|---|---|
| three hours, subtitles fit | 64.4 s | 36.1 s |
| the search for speech in it | 18.6 s | 5.4 s |
| 12:30 minutes, subtitles fit (3 and 2 runs) | 17.5 to 26.2 s | 15.1 to 16.9 s |
| the same, one core busy with something else | 34.5 s | 16.0 s |
| the same, one core only | 55.8 s | 51.3 s |
| 12:30 minutes, other words, so the first place ends it (2 and 3 runs) | 4.9 s | 4.8 s |

The places, words, times and languages are the same, and so are the parts with speech. The peak of the memory was 1,704 instead of 1,346 MB in the three hours; the transcription of such a video without subtitles takes 2.3 GB.

## Tried

- The first two places at a time: 34.6 instead of 36.1 s for the three hours, but where the first did not fit, the transcription waited for the second, 9.5 to 15 instead of 5 s in all when its language was in doubt.
- Four places at a time: 1 s faster than two in the three hours, and the first place 1.3 s later.

## Open

- Not measured on Windows, macOS and with other models.
