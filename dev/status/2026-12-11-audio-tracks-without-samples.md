# 2026-12-11, audio tracks without samples

- A video can have an audio track that yields no samples. Stop before loading Whisper in that case and let the existing transcript failure note explain what to check. A track with silent samples still follows the normal transcription path.

- Measured: The regression reached the model loader on main. The independent review found that an empty PCM track could trigger a 464 MB download of the default small model and cache a guessed language and a no-speech result. With the fix the review took 0.2 s, loaded no model and wrote no transcript.
- Not tested: Real recordings with an empty track or a second audio track.
- Open: None identified.
