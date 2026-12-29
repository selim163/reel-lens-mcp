# 2026-12-23, speech without a line in long recordings

What changed: in recordings over 10 minutes the report names the places where someone speaks for 5 s or longer and the transcript has no line (`transcribe._left_without_text`). Until now nobody looked there. That mattered more after the note on one sign over and over: a long talk in Khmer would have been "no speech detected".

- Only the places between the lines are listened to, by the voice check that comes with faster-whisper, after the sound was levelled, so that a quiet voice counts too. The voice in a place is added up, and its pauses do not count. A pause of less than 15 s belongs to the place.
- They are named, not transcribed again. That would need word times, which cost 10 % in long recordings (see Decisions, 2026-12-08), and the time for a second pass.
- An answer that comes while reel-lens still listens for other sounds has the places too, because it calls the text done.

## Measured

Model `small`, Linux. The voice check takes 0.3 s for a meeting of three hours, 1.3 s for eleven minutes without a line and 7 s for an hour of noise. Silence is skipped.

- A real meeting of three hours: 13 places of 5 to 46 s without a line. The voice check heard at most 0.6 s of speech in one. Nothing is named.
- 92 noises that Whisper takes for speech: 5 s of voice in none.
- Eleven minutes of Khmer, before: 26 lines nobody can read ("ḍ ḍ ḍ", "forge a feeling, indicating") and no word that speech is missing. Now: one such line and "no text for speech at 0:01–8:50, 8:58–10:56". Named one by one they were 32 places, so those less than 15 s apart are named as one.
- A meeting of 12:40 min with 60 s of Khmer put in: "5:01–5:37". For the rest of the minute Whisper has two invented lines, marked (unsure).
- 96 pieces with singing in a row (16 min): six places of 8 to 40 s. The note says that it may be singing.

The first version asked for 5 s without a pause of 2 s before it named anything. A review put 31 passages in 23 languages into two English videos: of the 18 that had at least 8 s of voice without a line, the report named 16, and only 4 with their right beginning and end; 21 s of voice in Breton were "5.7 s". Counted as now, on the same voice check, all 18 are named, to 2 s. The numbers above are from the present version. With pauses of 5 or 8 s they are the same, but for more and shorter places in the Khmer and the singing.

## Open

- A place of less than 5 s is not named, and none where a line runs over it: the times of lines are not as exact as those of words.
- CLAUDE.md (Decisions, 2026-12-08) and AGENTS.md still say that longer audio is not checked. Both are the maintainer's.
