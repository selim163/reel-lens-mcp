# 2026-12-22, sounds and voices in the report

What changed, one commit each:

1. `sounds.py` listens to the whole sound after Whisper is done, and one line of the report names what it heard, such
   as `Sounds heard (automatic, can be wrong): music 0:04–0:22; laughter 0:50–0:58.` No line when it heard nothing.
2. When Whisper was unsure about most of a transcript, the report said that the video probably has music and little or
   no speech. With a voice in at least half of the unsure time it now says that somebody is there but hard to make
   out. Without a voice, and without the recogniser, the old note stays. The first part of a long video's transcript,
   which is shown before anybody listened for a voice, no longer judges the whole video.

The plan was to mark text invented over music. That was not needed: on 31 pieces of 45 s without singing Whisper
wrote 3 lines, all "You" and all marked `(unsure)` already. The opposite was the problem, hence the second change.

The recogniser is CED-tiny, as an ONNX file with 8 bit numbers from the sherpa-onnx project
(k2-fsa/sherpa-onnx-ced-tiny-audio-tagging-2024-04-19 on Hugging Face). `models.py` pins its revision, size and SHA-256,
downloads it with the first transcript and checks the file again before each use; reel-lens does not ship it.
onnxruntime runs it, which is no direct dependency: faster-whisper requires it.

Its licence: the card of that repo names none, only its source, github.com/RicherMans/CED, whose code is under GPL-3.0.
reel-lens uses none of that code. The authors publish the same weights themselves as mispeech/ced-tiny with Apache-2.0
on the card. The independent review compared them with the ONNX version the pinned file was made from: 153 of 154 large
arrays are the same bit by bit, and the last one, the positions in time, has another length.

Measured in a Linux container with 4 cores. The clips were real videos with labels made by people (AudioSet, not in
the repo), the speech real sentences (FLEURS), the music from MUSAN. Hypotheses and limits were written down first.

| What | Before | Now |
|---|---|---|
| Questions about sounds an AI answered right (10 videos of a minute) | 5 % | 58 % |
| Content an AI got right from speech over music (7 videos) | 37 % | 53 % |
| The same, answers that nobody speaks | 20 to 21 of 21 | 0 to 1 of 21 |
| Content of clear speech (4 videos) | 90 % | 90 % |
| Videos without a voice where the AI believed invented text | 0 of 18 answers | 0 of 18 answers |

- That test had 162 answers of Sonnet 5.6 to 27 videos, in two blind versions, and two blind graders. It was made with
  the prototype of this code. Since then the times got tighter (`NEAR_SHARE`), bells were dropped, and the note goes by
  half of the unsure time instead of any of it, which gave the same note on all 101 videos tried. On the videos of the
  test the line names the same kinds as then, but for one real cough and one singer. The test was not repeated.
- 970 fresh clips of 10 s: 86 % of the named sounds were there, 58 % of the sounds were found. Bells were dropped
  after these clips had shown them wrong in 8 of 17 cases, which is worth 0.7 points of the 86.
- The old note stood on 26 of 27 clips with text but without a voice (right) and on 35 of 57 with one (wrong). The
  recogniser takes 2 of the 26 for a voice ("Oh", "Mm-hmm") and all of the 35.
- 0.6 s per minute of sound, 110 MB while it listens, nothing kept in memory afterwards. The line costs about 6 tokens
  per minute of video with sounds.
- Hugging Face refuses the connection: the report is the same as before, letter by letter (3 videos). It takes the
  connection and never answers: 20 s more, once in 10 minutes. A slow connection, or another process that is
  downloading the file, can take up to a minute (review). The words are there by then.

Not tested: Windows, macOS, Windows on ARM and a graphics card (the recogniser always uses the CPU); videos with
frames in the answer test; whether AIs other than Sonnet use the line; the 19 translated README sentences have had no
review by native speakers.

Open:

- A transcript made without the recogniser stays in the cache as it is, so the line is missing there until the
  transcript is deleted (a day for downloads, for good with the user's own files).
- The transcript is written to the cache after the sounds. If the server ends in between (94 s for 3 hours of sound in
  the review), it is lost.
- For videos over 10 minutes the answer in that time says that the search for speech it left out is still running,
  although only the sounds are.
- Weak kinds: of the tools and machines only 20 % are found, of laughter 41 %.
- `AGENTS.md` and `CLAUDE.md` list the source files; the line for `sounds.py` is the maintainer's. The long text in
  `extension/manifest.json` names the download of the Whisper model, not this one.
- Two people who speak in turn are not told apart yet.
