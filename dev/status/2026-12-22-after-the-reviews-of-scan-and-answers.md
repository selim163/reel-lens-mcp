# 2026-12-22, after the reviews of the scene scan, portrait videos and frames first

Two independent reviews of the local commits behind the notes `2026-12-22-scene-scan-with-a-time-budget.md`,
`2026-12-22-portrait-videos-in-full-resolution.md` and `2026-12-22-frames-first-transcript-later.md` asked for the
changes below. Each has a test that was red before. The rule for choosing scenes has its own note.

Scene scan:

- Time that ran out among the last frames of a file ended the call's scene selection with `EOFError`: the decoder was
  flushed twice. The keyframe part takes that as its end (as proposed).
- A recorder with a variable frame rate stores a message as one long frame, between two samples or as the last frame of
  the file. The sample before it was taken as standing until the next one, so the message was missing. The scan now
  holds the frame before each sample time as well (the first case was the reviewer's, the second is a finding of the
  repair).
- A page with a few words in small type counted as blank. `FAINT_TEXT` and a third of the usual pixel difference find
  it: of 60 pages from a real browser 58 are shown instead of 18, of 22 blank ones 2 are shown, as before.
- The report names every part in which a short moment can be missing, also the part before the time ran out in videos over
  16 minutes, and it says so when there were more scenes than frames.

Portrait videos:

- On a slow line it took up to 5 minutes to give up the large version. After 3 seconds in which data came, the
  download now decides whether that version can be there by the time the call answers. Measured with a local HLS
  site: at 2000 KB/s the large version in 6.2 s, at 500 KB/s the small one in 6.3 s, at 100 KB/s in 17.4 s. Both
  tries share one size limit and one deadline. The report says that the version is small and why.
- The review of that rule found that a wait counted as a slow line. YouTube has yt-dlp wait for the length of an ad
  before a download: after 5 s of it the small version came in 9 s instead of the large one in 6 s, after 15 s in 30 s
  instead of 16 s. As proposed, the time before the first bytes no longer counts, and the large version is given up
  only if its rest takes longer than reading the page and waiting once more. Beyond the proposal, a retry with its
  pause and the time between two files don't count either. In a simulation of lines that lose the connection for 10 s
  now and then, 301 of 600 large versions would have been there in 25 s. The first rule gave up 72 of them, the
  proposal 68, this one none; calls that took longer than 25 s: 123, 127 and 160 of 600.
- A wait of more than 30 s ended every download, large or small ("sent less than 256 KB in 30 seconds"), also in
  released versions. That window now begins with the first bytes of a file.

Frames first, transcript later:

- A run that failed or was given up kept the sound of the video in memory through the frames of its error (110 MB for 20
  minutes) until a later call asked for a transcript. The frames go with the run, as proposed, and the log names the error.
- A call for the rest that names the language Whisper had found started a second run. It now follows the first one, as
  proposed; beyond the proposal it also does when that run is over and only the cache has its transcript, and a run asked
  for in that language keeps its own answer.
- Three promises had no test: two files of one name keep their own text, one deadline for both versions of a portrait
  video, no second try when the site stalls. The tests follow the reviewer's.
- Full suite on Linux, Python 3.13: 2297 passed, 5 skipped.
- Oldest allowed versions, Python 3.11: 995 tests of the touched files passed, 3 skipped. One failed at first, now and then:
  a run that had only just begun when its test ended listened to the next test's stand-in for Whisper and took its lines.
  Tests now wait for their runs. With the sound loading 0.35 s slower, the old tests hung and the new ones pass.

Open:

- In a video over 16 minutes with too few keyframes whose scan runs out of time, the note says of the whole video that its
  frames were not compared. That is not so for the first part: too careful, not too confident.
- A call for the rest that names the language can follow a new run although the cache has the whole transcript in that
  language. The text is right, it only comes later.
- If the search for missed speech leaves places unchecked (one core, long videos), nothing is cached for good, and after
  10 minutes without a question the next call starts anew.
- `AGENTS.md` and the decision of 2026-12-08 in `CLAUDE.md` still let the 90 seconds of that search begin with the
  transcription. They begin with the end of the first pass now.
- A second call for a portrait video that came in its small version finds it in the cache and has no note on that.
- With two servers, one gives up a run after 10 minutes without a question even if the other one waits for it.
- Nothing ends a run in which Whisper itself hangs; the report asks to call again every time.
- Not tested: Windows and macOS (the pull request's CI does that), real sites, real apps.
