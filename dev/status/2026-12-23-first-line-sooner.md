# 2026-12-23, the first line sooner

What changed: `transcribe._hears_its_beginning_once` has the Whisper model keep what its encoder made of the last window of half a minute, for each thread, and use it when the same window comes again. faster-whisper (1.1.0 and 1.2.1, read) finds the language with the first half minute, sets `encoder_output = None` and has it encoded once more for the text. Where several parts are heard at a time, each run has one thread, and that took about 3 s before the first line.

- The text is the same, letter for letter: the encoder gives the same for the same window.
- It wraps `WhisperModel.encode` of the loaded model. If a later faster-whisper keeps the output itself or names the method otherwise, nothing is lost but the time.
- The model holds no reference to itself for it, so it still leaves the memory at once when it is idle.

## Measured

Linux, 4 virtual cores, model `small`, int8, nothing else running, this commit and the one before it in turn, three runs each for the first three recordings and two each for the others; averages:

| Recording | First line before | now | Whole call before | now |
|---|---|---|---|---|
| English talk, 5:36 min | 12.4 s | 10.6 s | 52 s | 50 s |
| English talk, 6:21 min | 11.5 s | 9.1 s | 55 s | 52 s |
| German sentences, 10 min | 11.8 s | 9.2 s | 58 s | 57 s |
| English talk, 15:08 min | 10.5 s | 9.2 s | 77 s | 78 s |
| council meeting, 20 min | 9.7 s | 6.8 s | 90 s | 93 s |
| average, or together | 11.2 s | 9.0 s | 332 s | 330 s |

The text was the same in every run, before and now. The whole call is as long as before: the computer's speed varies by more than the seconds saved.

## Tried and dropped, against a rule written down before

The first line came later with several runs (median 13.5 instead of 8.8 s in the review), because the first part has one thread instead of four. Three recordings of 5:36, 6:21 and 10 min, one run each, 159 s together:

- **The beginning (15 to 29 s, up to a pause) alone on all cores, then four runs.** First line 0.4, 1.9 and 7 s sooner, but 166 s together: CTranslate2 fixes the number of threads when it loads a model, so it has to be loaded again, and until then only one run works.
- **Four short parts of 45 s first, then the rest in four.** 157 s, and after 45 s the text of 336 to 571 s of sound instead of 86 to 172. But more wrong words in each: 1.8 -> 2.3, 10.5 -> 10.8 and 5.8 -> 6.9 %. Each cut costs Whisper the words before it.

## Open

- Sound under 30 s is still encoded twice: Whisper gets one frame more of it for the language than for the text. On four threads that is about a second.
