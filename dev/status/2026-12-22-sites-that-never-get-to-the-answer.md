# 2026-12-22, sites that never get to the answer

Starting point: the open point of `2026-12-22-every-repetition-of-a-download-ends.md`. When a site refuses a stream and its subtitles or preview images stand in for it, `site_reader()` gives them 30 seconds together (`EXTRAS_DEADLINE_S`). It looked at the clock before a request and between two blocks of the file, and the limit of a single read (10 s) begins anew with every byte.

- **Measured before, with a server on 127.0.0.1 that sends one byte a second** (time a single read took, stopped by the measurement after 100 s): the first line of the answer, the lines before the answer, the size of a chunk (chunked encoding) and the lines after the last chunk held it for as long as measured. So did redirects that take 8 s each: 13 of them in 100 s, and yt-dlp follows more. Only a file whose own bytes drip ended in time, after 30.5 s, and a site that says nothing at all after 11.4 s.
- **Now** each of them ends after 30.1 s. `in_time()` runs the request and the reading in a thread of its own and stops waiting at the deadline. What arrived before stays in the answer: the subtitles when a preview sheet gets stuck.
- The thread left behind ends with the connection, or with the server (it is a daemon). It can't be stopped from outside: yt-dlp gives the connection away only once the answer has begun. After the deadline no other request of the same call starts, so at most one is left for each call.
- Checked: without the change the new tests fail once the test's server lets go after 20 s. Nine deliberate faults, all caught. Suite with exactly this code installed: 2801 passed, 11 skipped (Linux, Python 3.13).
- No entry in the changelog: subtitles and preview images in place of a refused stream are not released yet.
- Open: the same for `download()` itself, see `2026-12-22-the-deadline-of-a-download.md`.
- Not tested: real sites (this environment can't reach them), Windows and macOS (CI runs with the pull request).
