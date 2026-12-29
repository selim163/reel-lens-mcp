# 2026-12-23, what a call does while Whisper works

What changed: the parts of a call that don't need the text no longer wait for it, and the text doesn't wait for them. The answers are the same.

- The process that reads the sound starts together with the one that looks into the file (`background.expected`, `reader.sound_process`), because starting takes 0.1 s. It opens nothing before the look is over: a file that takes too much memory or time is refused there, and two processes at once would take twice as much. Beginning the whole transcription early was built first and dropped for that; it was no faster. No process starts early when the transcript is in the cache or already being made, and one that nobody needs (no sound in the file) ends unused.
- The frames are compressed to what fits into one answer while Whisper writes, for a text of 4000 bytes (`USUAL_TEXT`). When the real text leaves the same step for a frame, the work is already done (`apps.Made`); otherwise that frame is compressed once more, as before.
- The model that recognises sounds is opened while Whisper writes, and listens while Whisper looks for speech it left out (audio up to 10 minutes). In silence it is still neither downloaded nor opened.

## Measured

Whole calls of `watch_file` over the real server, Linux, 4 virtual cores, model `small`, no graphics card, against 0.5.3 in turn, medians, seconds. State f5fa008, which is all of today's work on short clips. These figures replace those of `2026-12-23-short-clips-in-the-joint-state.md` and are in the changelog.

| Clip | Further calls | Further calls, two cores | First call of a server | First call, two cores |
|---|---|---|---|---|
| 8 s, little speech | 3.2, now 2.4 | 5.9, now 4.4 | 6.0, now 4.0 | 8.0, now 6.4 |
| 27 s, German | 5.4, now 4.1 | 11.2, now 9.1 | 11.3, now 6.7 | 13.4, now 10.5 |
| 1 min | 10.6, now 9.9 | 21.5, now 20.6 | 21.1, now 15.3 | 21.0, now 20.5 |
| 5 s, speech, moves all the time | 3.8, now 2.6 | 6.6, now 4.9 |  |  |
| 15 s, the same | 5.4, now 3.6 | 9.3, now 7.0 |  |  |
| 30 s, the same | 7.4, now 7.1 | 13.3, now 13.1 |  |  |
| 1 min, the same | 10.1, now 10.8 | 19.6, now 20.1 |  |  |
| 5 s, no speech, moves all the time | 2.5, now 1.2 | 3.4, now 1.6 |  |  |
| 15 s, the same | 3.5, now 2.1 | 4.5, now 2.6 |  |  |
| 30 s, the same | 2.9, now 2.5 | 3.4, now 3.2 |  |  |
| 1 min, the same | 3.6, now 4.7 | 4.5, now 6.0 |  |  |

- With one core busy elsewhere, further calls: 8 s: 8.4, now 4.0; 27 s: 16.8, now 9.4; 1 min: 36.7, now 20.4.
- Further calls: medians of 7 (first three clips) and 5, with two cores of 5 and 3, with the busy core of 3. First calls: of 3, with two cores of 2.
- Memory of the server and its helpers together, at most: 50 MB more than 0.5.3.
- The clips of a minute that move all the time are the only slower ones. 0.5.3 looks at their keyframes alone. The search now looks at a picture every quarter of a second, finds 181 scenes instead of 20, and so also what stands for a second only. Taking that back would make the answers worse.
- 0.5.3 has to be timed with a pause between two calls. Until the thread that loaded the model ends, which takes 10 s without a call, it needs 9 s for the clip of 27 s instead of 5 to 6. A person asks with such pauses, so the calls here come after two of 13 s.

## Tried and dropped

All measured as whole calls, with the clip of a minute that moves all the time: the frames at low priority (`nice` 19: 0.9 s slower) or only when nothing else runs (`SCHED_IDLE`: 0.9 s slower), listening for sounds from the start beside Whisper (0.6 s slower), fewer decoders beside Whisper (no gain), several threads for compressing (Pillow doesn't let them run together). On four virtual cores a call is bound by the work itself; what helps is less of it, and nothing that waits at the start or at the end.

## Open

- Not measured: more than 4 cores, Windows, macOS, graphics cards.
- Where the system gives a process no further thread (`ulimit -u`, the limit of a container), GNU OpenMP ends the whole server. That was so before, but `waiting.py` needs up to 17 more for a moment when it switches over. Seen in the review only with such a limit set on purpose.
