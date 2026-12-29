# 2026-12-22, ffmpeg deadline after its review

The review of `2026-12-22-ffmpeg-keeps-the-deadline.md` passed and named two gaps (E1, E2) and three conditions no test held.

- E1: a yt-dlp whose `Popen` waits in another way ended every download that goes through ffmpeg with a `TypeError`, although it would have worked without the deadline. Now the deadline is only put in where yt-dlp waits with the standard library's own `wait`. Anything else counts as an unknown way: a line in the log, and the download runs as before.
- The reviewer proposed to pass on whatever arguments `wait` gets. Not taken: the call still gave a time to a `wait` that takes none (tried, same `TypeError`), and nobody would have noticed in the log.
- yt-dlp 2026.7.4 (the oldest allowed), 2026.11.23 (locked) and 2026.12.12 (the newest stable one) wait the standard way.
- The four new tests are the reviewer's, with a third changed yt-dlp and the line in the log added: 6 of the cases fail on the code before. 6 of 6 deliberate errors caught, the three the reviewer found unnoticed among them.
- E2, the file: when a wrapper starts the real ffmpeg (Chocolatey on Windows), only the wrapper ends, and the real one keeps its partial file open. The cleanup takes that file since `2026-12-22-work-folders-keep-their-proof.md`.
- Open, E2, the process: the real ffmpeg runs on until the site is done or the size limit is reached. `taskkill /T` could end it on Windows; left out until someone reports it, because it could not be tried here.
- With the ffmpeg reel-lens brings along (9.0.2) four cases of the deadline tests failed, on Linux too; they had only run with a system ffmpeg 6.1.1. The test site's addresses ended in `/0.2`, and newer versions of ffmpeg refuse HLS segments whose address has no known media ending. The name of the file is now at the end. The case for the smaller version passed for that wrong reason and now asks for the message about the time; the test for the trickle no longer counts an ffprobe that never started. Without the deadline all six cases with a trickle fail with that ffmpeg too.
- Three more tests of the same file depended on the computer: fragments of zeros in a file called `.mp4`, which yt-dlp has ffmpeg repair where there is no ffprobe (two tests), and the time yt-dlp takes to load its extractors, counted as time of the download.
- Run with a Windows Python 3.13 and the Windows build of ffmpeg 9.0.2 under Wine: every test of `test_download_budget.py` passes but the five that list open files through `/proc` (skipped on Windows, but Wine shows a `/proc`) and one that needs `CopyFile2`, which Wine lacks.
- Open: when ffmpeg refuses a stream, the message says that ffmpeg is missing or broken and to reinstall reel-lens, although ffmpeg works.
- Not tested: real Windows and macOS, real sites, a real later yt-dlp.
