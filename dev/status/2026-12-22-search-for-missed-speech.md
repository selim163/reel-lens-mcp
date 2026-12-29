# 2026-12-22, the time of the search for missed speech

What changed: `RETRY_DEADLINE_S` (90 s) counts from the end of the first pass, not from the start of the
transcription. This replaces one point of the decision of 2026-12-08 in CLAUDE.md ("no language check or decode
starts later than 90 s after the transcription began, so a call fits Claude Desktop's 180 s"). Its only reason was
that a call must not outlast the app. Since `background.py` a call answers after `REEL_LENS_REPLY_SECONDS` with the
text so far, and the search goes on behind it. The rest of that decision stands: audio up to 10 minutes, at most
120 s of speech, a language per part, the filters for invented text.

Measured in a Linux container (small model, int8), on self-made clips of real sentences (FLEURS) in English or
French with whole sentences in other languages in between. "Found" are the sentences in another language that the
search brought back; the first pass had covered 3 to 19 of them per clip with text of its own language, which no
search sees.

| Clip | Cores | First pass | Found before | Found now | The search took |
|---|---|---|---|---|---|
| 5 min | 4 | 47 s | 2 of 6 | 2 of 6 | 15 s |
| 7:30 min | 4 | 97 s | 0 of 9 | 4 of 9 | 18 s |
| 9:42 min | 4 | 106 s | 0 of 13 | 5 of 13 | 23 s |
| 9:48 min, a change every few seconds | 4 | 191 s | 0 of 26 | 3 of 26 | 45 s |
| 9:42 min | 2 | 160 s | not measured | 5 of 13 | 28 s |
| 9:48 min, a change every few seconds | 2 | 234 s | not measured | 9 of 26 | 90.5 s |

- No line came in a wrong language. With 600 s instead of 90 s nothing more was found on any clip, so the 90 s stay.
- Without unchecked places the transcript goes into the cache. Before, every later call for such a clip ran Whisper
  again.
- `test_a_long_first_pass_leaves_the_search_its_time` was red before. It takes the place of
  `test_loading_the_audio_counts_towards_the_deadline`, which asked for the opposite; the tests that end the search
  at its deadline are unchanged but for their comments.
- The README said that the check can run out of time from about 5 minutes on. That sentence is new in all 20
  languages; the translations have had no review by native speakers.

Open:

- The last clip on 2 cores had more missed speech than the 120 s limit, so one place stays unchecked and the
  transcript is not kept.
- The limit of 10 minutes had the same reason as the old deadline (word times cost 10 % on a 20 minute clip). It
  could be raised now; not measured.
- One core, Windows, macOS and a graphics card were not measured.
- `AGENTS.md` (the paragraph on missed speech) and the decision in CLAUDE.md still describe the old deadline. Both
  are the maintainer's.
