# 2026-12-22, long sound in pieces

After the review of the changes for long sound. It replaces the first half of `2026-12-22-long-and-damaged-sound.md`: the steps that `long_audio.py` put into faster-whisper are gone.

## What changed

- `long_audio.pieces` cuts sound over ten minutes (`LONGEST_S`) in the longest pause near every tenth minute, or at the quietest moment where nobody pauses. `transcribe._run_in_pieces` hears them one by one with faster-whisper as it is, so nothing depends on its inner workings any more (an equivalent change there had cost 9 of 657 words in the review), and versions 1.1.0 to 1.2.1 behave alike.
- A piece is heard without Whisper's own last lines in view (`condition_on_previous_text=False`). With them, six of the ten pieces of the comparison below slipped into short lines and stayed there, two of them with many wrong words. Sound up to ten minutes is heard as before.
- The language of a recording comes from the first piece with at least 30 s of speech, else from the one with the most.
- `Progress` keeps the pieces heard to their end. When a run ends early (nobody asked for ten minutes, an error), the next call goes on behind them (`background._goes_on`), for up to a day and while the server runs.
- `long_audio.free_memory` reads what Linux has left, with the limits of containers (control groups 1 and 2). If the model does not fit, there is no transcript, with the reason; if it fits only for a part, the transcript goes up to there (`Transcript.stopped`) and is not kept in the cache. Once at least twice as much fits, the next call goes on from there (`transcribe.more_fits`).
- `load_audio` stops at `Settings.longest_sound_s`: 240 minutes, or `REEL_LENS_MAX_MINUTES` if that is more. A packet of more than a minute of sound is resampled a minute at a time.
- After the sound is read and after every piece, memory that is no longer used goes back to the system (`long_audio.give_back`, glibc only). Without it, 0.4 GB stayed taken after a piece, and a server with 2 GB was killed in its second one.
- Sound over ten minutes waits as half-precision numbers, 115 MB per hour.
- Calls that wait for the rest of a transcript take 110 s in Claude Code instead of 240, because it moves longer ones to the background.
- One more step between 0.7 and 0.55 for pictures that must get smaller.

## Measured

On the build container (4 cores, no graphics card, Python 3.13, faster-whisper 1.2.1) with the default model `small`, unless noted.

Memory at most and time to the first words, faster-whisper as it is against the steps that are gone now (from the review, other recordings):

| Sound | In one go | With the steps | First words, in one go | With the steps |
|---|---|---|---|---|
| 20 min | 1541 MB | 861 MB | 18.3 s | 15.6 s |
| 60 min | 3597 MB | 1289 MB | 32.9 s | 19.5 s |
| 120 min | 6496 MB | 1978 MB | 38.1 s | 25.5 s |
| 180 min | 9717 MB | 2441 MB | 50.3 s | 33.6 s |

In pieces:

| Case | Before the review | Now |
|---|---|---|
| 40 minutes of a real recording, memory at most | | 1.3 GB, first words after 9 s (without reading the file) |
| Film of 4 h, computer limited to 2 GB | ended by the system after 21 s | runs: nine calls, 23 min heard, 1.8 GB at most |
| The same with 1.5 GB | not measured, 2 GB were too few | the first five minutes, with the reason in the report; 1.2 GB at most |
| The same with 1 GB | not measured, 2 GB were too few | frames, and at once a clear message instead of the transcript |
| Reading an audiobook of 20 h | over 9 GB | 0.65 GB (its first 240 min) |
| Reading a sound file of 200 KB with 1 Hz | over 9 GB | 0.5 GB |

The text against the captions of the recording (council meeting in English, many speakers; differing words by edit distance, so the captions' own mistakes count too):

| Stretch | In one go | In pieces, own last lines in view | In pieces as built |
|---|---|---|---|
| Minutes 60 to 100 (5588 words) | 15.0 % | 16.9 % | 15.6 % |
| Minutes 100 to 140 (5236 words) | 15.4 % | 17.9 % | 16.8 % |
| Minutes 140 to 180 (6053 words) | 21.1 % | not measured | 18.1 % |
| All three | 17.3 % | | 16.9 % |

So over two hours the pieces are as exact as one go. It differs by stretch: in the first two one go is up to 1.4 points better, in the third it slips into short lines itself (636 of them instead of 550) and is 2.9 points worse. By five minutes the pieces are between 3.8 points worse and 9.9 points better.

Without the last lines in view Whisper also needs less time: two stretches of ten minutes, one thread each, took 195 against 247 s and 212 against 273 s, and the third stretch above, two threads each, 512 against 812 s.

Why it slips was only narrowed down. Whisper's input is measured against the loudest moment of what it gets. With the last lines in view and the first ten minutes of the first two stretches, the piece's own loudest moment gave the bad text both times (24 and 17 % wrong words). Three other references, among them the one of the whole stretch, gave 20 % for the first and 9, 9 and 13 % for the second.

## Tests

- Whole suite: 2998 passed, 11 skipped.
- Whole suite with the oldest versions `pyproject.toml` allows (Python 3.11, faster-whisper 1.1.0, PyAV 14.1): 2991 passed, 18 skipped. The first version of this note named only the five files for sound, and seven tests in `test_transcript_later.py` were red there, because PyAV 14.1 finds 32 ms more in the clip and that made three pieces of two.
- Seven test files for sound and later text with faster-whisper 1.1.0, 1.1.1 and 1.2.0 and with PyAV 19.1.0: all passed.
- `test_the_first_sound_track_that_can_be_decoded_is_used` was red with PyAV 19.1.0 only because of the test: FFmpeg 9.1 trims the last packet of the clip it compares with. It now compares with the undamaged copy in the same container.
- 56 faults planted in the new code, one at a time: six went unnoticed at first, and each of those has a test now or showed code that was not needed.

## After the second review

The review (4b4f282) compared more recordings: 49,643 words, English and German, 14.8 % differ from the reference both in one go and in pieces, and at 59 cuts nothing was doubled and no content lost (a "Sure." and a "like" were). It passed with two conditions, the red tests above and this:

- Whisper's computing threads wait for each other by spinning (GNU OpenMP, Linux). Since every transcript runs in a thread of its own, the second and later ones in a server came almost to a stop when other programs were busy. Now the threads spin 1000 times and then sleep (`OMP_WAIT_POLICY`, `GOMP_SPINCOUNT`, set in `transcribe.py` before the library loads; values of the user stay). Half a minute of speech, model `small`, 4 cores, four transcripts one after the other in one server, seconds:

| Other programs, one core each | Before | 300 spins | 1000 spins (as built) | 2000 spins |
|---|---|---|---|---|
| none | 5.9, 5.1, 5.4, 3.8 and 6.1, 5.5, 5.4, 4.1 | 5.6, 6.4, 6.5, 5.2 | 4.5, 5.3, 5.3, 3.8 and 5.4, 5.7, 5.7, 3.9 | 4.4, 5.2, 5.5, 3.9 |
| one | 8.6, 18.8, 19.4, 16.6 | 8.5, 9.9, 10.1, 7.8 | 8.6, 10.8, 10.7, 9.1 | 8.4, 11.3, 11.9, 10.0 |
| two | 10.0, 58.2, not done after 90 | 8.0, 10.1, 10.4, 7.8 | 8.6, 10.8, 10.8, 8.7 | not measured |

On a free computer this run shows nothing beyond noise. The second review measured a quarter more time for the later ones, the third a sixth more for them and a quarter less for the first. Windows and macOS use other libraries and were not measured.

- The last line of a piece ends with the piece. Whisper had given one 3.3 s too much, and the next answer began behind it.
- Found while building this in: when a run went on after a break and less memory was free than before, the report named an end before the end of the text, and with room for less than ten minutes the pieces heard before were dropped from the result.

The third review (f13f47f) passed with one condition, built in as it proposed:

- Pieces of a transcript cut short for want of memory wait a day for the next call, as those of a run that ended early do, not ten minutes (`background._has_pieces`).
- A line that begins behind the end of its piece begins at that end. It had ended before it began, which made the whole transcript invalid for the cache. Seen with a stand-in for Whisper only, never at 457 real ends of pieces.

## Not tested

- Windows and macOS: `free_memory` knows only Linux and says nothing elsewhere, so there the whole recording is tried, as before.
- A graphics card, real recordings in languages other than English and German, more than four cores, and a film of four hours to its end.

## Open

- Whether short sound is better off without its last lines in view too. It was left as it is, because nothing was measured there. Worth a try: the third stretch shows that one go can slip as well.
- The check for missed speech still ends at ten minutes. Pieces have that length, so it could now run on each of them.
