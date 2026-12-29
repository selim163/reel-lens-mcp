# 2026-12-22, sounds and ffmpeg in one state

Long recordings, page details with photo posts and own files, the address rule, the sounds of the report and the deadline of ffmpeg were built side by side. This note says what had to change where they meet.

## Changed

- In a silent sound track nobody listens for sounds, so the model for them isn't downloaded. The rule for Whisper's model was there already; it now holds for both.
- In recordings over 10 minutes there is no search for missed speech, so once the text is complete only the sounds are missing. The answer now says that the text is done, and that the sounds are worth another call only if they matter, with the time it takes. Before, it asked for more calls in the words of the search for missed speech.
- The line with the sounds is counted when the report works out how much transcript fits next to its pictures.
- Parts of a longer video (YouTube clips and three other sites) load on computers without an ffmpeg of their own. yt-dlp asks whether there is an ffmpeg without looking at our options, and then knows only the one on PATH. Its own command line sets `FFmpegPostProcessor._ffmpeg_location` for that, and so does `tell_where_ffmpeg_is` in `download.py` now. If a later yt-dlp has no such variable, everything else goes on as before, with a line in the log.
- The tests of ffmpeg's deadline use parts of videos. They used a stream with a rare encryption, and since the address rule such streams don't go to ffmpeg any more.
- The report on missing pieces of a stream came in later the same day, without a change. Checked where it meets the rest: a piece whose address leads into the user's own network isn't asked for and counts as missing; the picture, the sound and the transcript keep their times after 12 s without either; the search for the gaps in a file of 4 hours takes 6 s. In `2026-12-22-missing-pieces-of-a-stream.md` the "rare encryptions" that ffmpeg downloads are now the parts of longer videos: streams with rare encryptions are turned down, and pieces missing in such a part still go unnoticed.
- So did the time of older pictures. In `watch_video` the sentence about them comes before the answer is made to fit into what the app takes, so it is counted. A link to a moment inside a gap gets all three: the gap, the moment, and the time of the picture shown for it (`test_a_link_to_a_moment_in_a_gap`).
- A site's subtitles instead of Whisper's transcript came in last, with these changes, because long recordings wait as half-precision numbers and are heard in pieces now:
  - The voice check goes through long sound in pieces of 10 minutes, and Whisper gets each place in full precision. Without that every comparison failed and Whisper transcribed the video.
  - Subtitles are not taken where only a part of the sound fits into the free memory, because nobody could compare the rest, and not in a run that goes on behind pieces Whisper has heard.
  - reel-lens listens for sounds next to subtitles too. The text doesn't wait for it: a call whose time is up gets the subtitles with their note, and the sounds with the next one (`Progress.whole`).
  - While it is open whether the subtitles fit, a call says so instead of naming Whisper's time, from the loading of the sound on: three hours take 30 s to load and 24 s for the voice check.
- `test_ffmpeg_over_https` switches the certificate check off, because ffmpeg 9 checks certificates by itself, ffmpeg 6 doesn't, and the test makes its own certificate.

## Measured

- The recogniser of sounds: 7 s for 10 minutes and 153 s for 4 hours on 4 CPU cores, 53 MB more memory for the 4 hours. `SOUNDS_PACE` comes from this.
- With the real models (Whisper `tiny`, the sound model) and answers after 6 s: a 6 minute video with speech over music came in seven calls, the last with `music 0:00–5:57`.
- Subtitles that fit, with a real recording of 20 minutes (a council meeting, model small, 4 CPU cores): the text after 23 s and the sounds after 34 s, against 141 s with Whisper. For the subtitles its own transcript stood in. Those of another part of the recording were turned down.
- The voice check of 3 hours takes 24 s, the arithmetic of the comparison for 4 hours of talk 4 s.
- Whole suite on Linux: 4109 passed and 12 skipped with a system ffmpeg 6.1.1, 4107 passed and 12 skipped without ffmpeg and ffprobe on PATH (the bundled ffmpeg 9.0.2), 4102 passed and 19 skipped with the oldest versions `pyproject.toml` allows.

## Not tested

- Windows and macOS, and clips from the real YouTube.
- Whether the bundled ffmpeg finds the certificates of real sites on Windows and macOS. On Linux it does.

## Open

- In the council meeting the report names singing and birds that aren't there, some seconds each, about ten times in 20 minutes.
- Run the suite once without ffmpeg on PATH before a push from an environment that has one: 27 tests failed only there.
