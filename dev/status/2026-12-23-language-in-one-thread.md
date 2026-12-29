# 2026-12-23, trying the languages in one thread

What changed: where Whisper is loaded for one run, `transcribe._language_by_text` tries the languages in one thread, one after the other. The model takes only one at a time there anyway, and in one thread the encoder hears the 30 s once instead of once per language (`_hears_its_beginning_once` keeps the last window of each thread). Found by the review of the note on the language by the text.

Measured with the model `small`, int8, Linux, nothing else running, on speakers with an accent whose language Whisper doubts; the languages chosen are the same:

| | Before | Now |
|---|---|---|
| one core, 3 speakers | 14.6 s on average | 11.0 s |
| four cores, one run, 5 speakers | 4.4 s | 3.6 s |

Where the model is loaded for several runs, the languages are tried at the same time as before.

## Open

- There every trial still has the encoder hear the sound for itself. The review measured no difference on four cores when it was shared.
