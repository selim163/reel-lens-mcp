# 2026-12-23, recordings of twelve hours

What changed:

- What was heard of a long recording also waits in the cache (`<name>.unfinished.json`), piece by piece, until the transcript is finished. It was only in the server's memory, and apps end the server when they are closed, so a transcript began again at zero. Nobody takes that file for a whole transcript: it has a name and fields of its own, and what can't be true in it is refused.
- Recordings of your own get a transcript of their first 12 hours instead of 4. `REEL_LENS_MAX_MINUTES` takes up to 1440 instead of 480. Videos from links stay at 240 minutes without that setting.
- Beyond 4 hours the sound has to fit into the memory on Windows and macOS too. Windows says how much a program can still get; macOS makes room by itself and doesn't say how much, so a quarter of all counts, as in `streams.py`. Up to 4 hours nothing changes there.
- A sound gets memory for 4 hours first and for more only when it is longer, because Windows counts what is asked for, also for a sound of 11 minutes. At that point it looks again: what other long recordings in this server may still fill is theirs, and 1 GB stays free for the second server Claude Desktop runs. Where the rest is not enough, or the system refuses the memory, the transcript ends there, says that the memory is the reason, and goes on later when there is more. The security review found both: three recordings of 12 hours at once took 4 GB where each alone was allowed 1.4, and a refused block cost the 4 hours that were there already.
- Another thread that let go of its recording just while the memory was shared out broke that off (Python 3.11 to 3.13), and with it the transcript of the call that looked. Very rare; the second look of the security review found it, and its patch and test are taken over as they were, after the test turned red without it.
- A transcript from the cache may say nothing in reel-lens's name: languages have to be codes and the source has to be `subtitles`, because the report names them outside the block of untrusted data. The review found the languages, the source came up while fixing them.

Measured with a file of 11:47:02 (720p, 3.2 GB, joined from videos of a public data set, so no real stream), asked about every 70 s through the real server, 4 cores, no graphics card, model small, one run, before the changes from the review:

- First answer after 25.3 s, with three sheets of the whole recording; no later call took longer, and none failed.
- First text after 166 s. The server was killed after 657 s, when 148 minutes were heard. The new one went on behind them, and its first answer had their text again.
- All 11.8 hours heard after about 47 minutes, the sounds after 57 (552 s for them alone).
- Memory of all processes together: 2.7 GB in the middle, below 3.1 GB for 95 % of the time, 3.7 GB for about 30 s.

Tests: the whole suite on Linux, Python 3.13, 4 cores, 370 s: 4872 passed, 18 skipped. 20 faults put into the changes from the review one by one: each turns a test red. On top of the joint state with the sheets and times without brackets (dea6318) again: 5071 passed, 18 skipped.

Not tested: real Windows and macOS (the check of the memory only with made-up numbers), a real stream, the oldest versions, a computer without ffmpeg.

Open:

- `REEL_LENS_MAX_MINUTES` in `extension/manifest.json` goes up to 1440 as well; that file is the maintainer's to merge.
- For nine minutes after the last word the report of such a recording says that the transcription goes on, although only the sounds are missing.
- A playlist of 24 hours in pieces of 2 s with addresses of 2,000 characters has 90 MB and is refused by the limit of 32 MB for a page. One of 240 minutes fits.
- The text of twelve hours has far more words than an AI reads at once. It comes in parts (`transcript_from`), and nothing helps to find a place in it yet.
