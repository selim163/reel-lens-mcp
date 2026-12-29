# 2026-12-23, yt-dlp in its own process

yt-dlp no longer runs in the server, but in a process of its own with limits for its memory and its time.

## What changed

- `helper.py` (new): a process that works for the server within limits. The server looks from outside every 20 ms at the peak memory of that process and of everything it started, all together (process group, or a job on Windows; `/proc`, `K32GetProcessMemoryInfo`, `proc_pid_rusage`), and ends them all. The system refuses more than twice the limit (`RLIMIT_DATA` for each process, `JobMemoryLimit` for all; macOS takes no such limit). Where the system neither limits the memory nor says how much there is, or what belongs to the process, no process works. When the server is gone, Windows ends the job, and on Linux and macOS a shell that waits at a pipe from the server ends the group; before that the process removes what it has downloaded so far. Jobs and answers are lines of JSON over pipes; stdout stays the server's.
- `loader.py` (new): `download()` and `site_reader()` for the tools. Both run those of `download.py` in the process. There is no way back into the server: without the process nothing is downloaded, and the message says so. A video is taken from the answer only when it lies in the cache's `videos` folder. When a call goes on with what is missing or with photos, it uses the process of the download again (`helper.one_call`).
- Limits: 1 GB and three times `REEL_LENS_MAX_FILESIZE_MB` (2.5 GB by default) for the memory, 2 minutes until the site has described the video, for each attempt, and 15 minutes for everything.
- An error for want of memory ends the process wherever it is raised (`sys.monitoring`, Python 3.12 and newer). yt-dlp takes some of them for the site's fault and says that it doesn't know the site.
- `pages.py` (new): reading stops at 32 MB for a page or a list and 128 MB for a link. It sits in `open_checked`, which all of yt-dlp's requests go through.
- `scripts/video_corpus.py` starts yt-dlp's process through itself, so that it still counts repeated attempts.

## Why

- Estimating beforehand what yt-dlp will need was built first and dropped: limits for the process hold for everything it does.
- Everything it started counts, because ffmpeg needs memory too. And the program with its name may be only a starter that runs the real one and waits for it, as with Chocolatey and Scoop on Windows, or with Python in a virtual environment.
- Looking from outside, because one call into C can hold up every thread of a process.
- A shell for the end, because Python in that process may be busy with one long call. A thread alone left yt-dlp running after the server was killed.
- Three times the size of a file: yt-dlp keeps an encrypted piece three times. One of 490 MB took 1.5 GB.
- 1 GB on top of that, because Deno counts as well: with yt-dlp's solver for YouTube it took 288 MB for a self-made player of 3 MB and 449 MB for one of 6 MB (measured in the review). With 512 MB, a `REEL_LENS_MAX_FILESIZE_MB` of 10 left 542 MB for everything.
- Two minutes: a page with 25 MB of JSON takes 8 s here.

## Checked (Linux, 4 cores, Python 3.13)

The numbers up to 2.2 GB are from a limit of 2 GB, before Deno got its room.

- Hostile and ordinary answers of a site, 58 cases: every one ends by itself, the server stays at 34 MB, the process at 2,039 MB at most. The 11 ordinary large ones (240 minutes in pieces of a second, 25 MB of JSON, 3,000 episodes) load; they take 368 MB at most. The slowest hostile ones end after 120 s. Two calls at once: the same. Killing the server in the middle: nothing is left after three seconds.
- The whole suite with yt-dlp 2026.12.12: 4,215 passed, 12 skipped; with the oldest versions `pyproject.toml` allows, on Python 3.11, and once without an ffmpeg on the computer.
- Rules for addresses: 22 ways a link can lead into the own network, through `watch_video`; none got there. The rule, the cookies, the proxy, the budget and the check of parts have their tests in the process as well (`test_loader.py`, `test_containers.py`, `test_proxy.py`).
- Cost of a call: 0.7 to 0.9 s instead of 0.13 s for a small file from this computer, 0.6 to 0.7 s instead of 0.04 s when it is in the cache. Most of it is Python loading yt-dlp and its 1,900 patterns for links. The server stays at 72 MB instead of 107 MB.
- Windows builds of Python under Wine: the memory is read from outside, and the process, its programs and its children end with the server. The memory of a program behind a starter counts, and the limits hold when Windows makes no job. Wine neither applies the memory limit of a job nor keeps the peak of a process.
- A look costs 0.14 ms with 99 processes on the computer and 0.47 ms with 499, so up to 2 % of one core during a download.

## Not tested

- Windows and macOS themselves. CI has to show that the limits hold there; the tests don't depend on the system. Starting a process takes longer there, roughly 1 to 2 s on Windows (estimated).
- Pages of real video sites: this environment can't reach them.

## Good to know

- Where reel-lens itself is process 1 (a container without an init), nobody clears away the shell that waited: one ended entry stays in the list of processes for each call. `docker run --init` avoids that.
- After `pip install -U` with a server still running, that server is older than the process it starts, until the app starts anew. uvx and the extension keep each version apart.
- A process counts from the second look on: right after its start it is still a copy of the one that started it.
- When Windows makes no job, the log says so; then only yt-dlp's own memory counts, and what it started may outlive it.
- Tests that change yt-dlp or `download.py` don't reach the process. `yt_dlp_here` in `conftest.py` lets the tools use it in the process of the test; `media_site` includes it.
- The log line about videos nothing proves to be reel-lens's own now comes with each download, not once per server.
- Subtitles that are fetched in the background, while Whisper listens, have a process of their own.
- `in_time()`, `ends_with_the_deadline()` and `ffmpeg_keeps_the_deadline()` in `download.py` still end a download at its deadline with a better message. The process would end it too, 5 minutes later.
- A page can still keep yt-dlp busy after it has described the video, until the 15 minutes are over.
- `reader.py` (FFmpeg in a process of its own, 0.5.3) can use `helper.py` as well once it is here.
