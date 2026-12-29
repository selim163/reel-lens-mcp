# 2026-12-22, free the idle model

What changed: `transcribe.py` drops the loaded Whisper models `MODEL_IDLE_S` (300 s) after the last transcription
ended, and never while one runs. On Linux it then asks glibc to give the freed memory back (`malloc_trim`), because
most of it stayed with the process otherwise. The next transcription loads the model again.

Measured on Linux (4 cores, no GPU, model `small`, int8, Python 3.13), resident memory:

| | Without the change | With it |
|---|---|---|
| Whole server after the start | 66 MB | 66 MB |
| After a 30 s reel with transcript | 1023 MB | 1023 MB |
| When idle after that | 1023 MB | 274 MB |
| Idle after a second reel | | 261 MB |

- In a bare process: 928 MB after a transcript, 651 MB with the model unloaded, 151 MB after `malloc_trim`.
- Loading `small` again took 1.0 s from the disk cache; the second reel took 8.7 s, the first 9.0 s.
- Five minutes is a choice, not a measurement: long enough for the questions after a video, and what Ollama uses.
- Each planted fault in the counting (no guard, clock not stopped, clock during a run, nothing freed) turns a test red.

Not tested: Windows, macOS and a GPU. There the memory of a freed model goes back by the allocator's own rules; the
change relies on that and does no harm where it does not happen.

Open: the same measurement on Windows and macOS. If less than 400 MB come back there, a process of its own for
Whisper would be the next step.
