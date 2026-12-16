# 2026-12-11, audio tracks without samples

- A video can have an audio track that yields no samples. Stop before loading Whisper in that case and let the existing transcript failure note explain what to check. A track with silent samples still follows the normal transcription path.
