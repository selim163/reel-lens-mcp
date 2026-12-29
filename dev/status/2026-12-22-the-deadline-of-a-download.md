# 2026-12-22, the deadline of a download

Starting point: the open point of `2026-12-22-sites-that-never-get-to-the-answer.md`. A download may take 600 seconds (`DOWNLOAD_DEADLINE_S`). yt-dlp's hooks looked at that between two blocks of a file, and `Budget.request()` before every request.

- **Now it is also looked at** while a request waits for its answer (`in_time()`, a thread of its own) and before everything that is received of an answer (`ends_with_the_deadline()`), for the page, a page that comes with an HTTP error, a file, a playlist and a fragment. A call ends at the deadline plus the wait for one receive (`SOCKET_TIMEOUT_S`) at most, with the message it had before. The video's lock is free then, so the same link can be asked for again.
- **Measured with a server on 127.0.0.1**, the deadline set to 5 s, 28 ways of being slow (seven kinds; page, error page, file and fragment): all of them end after 5.1 to 6.3 s, with yt-dlp's client for the package requests and with the one for urllib, nothing but the lock file left behind. Over HTTPS (page and file, three kinds) after 5.1 to 5.2 s.
- **Slow downloads are not stopped earlier than before**: the deadline is the same one, and so is the rule for slow sites (256 KB in 30 s).
- **Speed**, three runs each before and after: 300 MB in one answer 0.7 to 0.9 s and 0.7 to 1.1 s, 300 MB in chunks of 16 KB 6.0 to 7.0 s and 6.0 to 7.6 s, 1000 fragments of 64 KB 3.1 to 3.4 s and 3.6 to 4.3 s. That is about 0.6 ms more for each request, for its thread.
- Rejected: a thread for every read. It took 16 to 17 s for the 300 MB in chunks, one helper thread for all of them 9 to 11 s.
- The reads are caught where Python's `socket` module hands them on (`SocketIO.readinto`), found through urllib3's `_fp`. Should a later version be built otherwise, the reads stay as they were and the download still works; the tests would show it, and `nightly.yml` runs them with the newest versions.
- A request given up while it waits keeps its thread until the site lets go of the connection, or until the server ends (it is a daemon). At most one is left for each attempt.
- Checked: without the change 12 of the 15 new tests fail (two hold on to slow answers, which worked before, one is about a library built otherwise). 13 deliberate faults, all caught. Suite: 2816 passed, 11 skipped (Linux, Python 3.13).
- Not covered: what ffmpeg downloads itself, messages over a WebSocket (yt-dlp uses one for a few live sites), and the client curl_cffi, which reel-lens does not install.
- Not tested: real sites (this environment can't reach them), Windows and macOS (CI runs with the pull request).
