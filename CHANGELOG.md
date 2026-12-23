# Changelog

All notable changes to reel-lens-mcp. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), with two extra kinds of entries (Documentation, Release). Versions are numbered like Python packages ([PEP 440](https://peps.python.org/pep-0440/)): 0.5.0, and 0.5.0rc1 for a pre-release. Numbers like #27 are pull requests on GitHub.

When a version is released, its entries move from "Unreleased" into a section with that version and date. The GitHub release takes its notes from that section (`scripts/release_notes.py`), and `tests/test_release.py` checks that the current version has one.

## [Unreleased]

## [0.5.3] - 2026-12-23

**If you use reel-lens on Linux or on a Mac with Apple silicon, please update.** Until now, onnxruntime reported to Microsoft when reel-lens transcribed a video. onnxruntime is the library from Microsoft that finds the speech in it, and it reports by default since its version 1.29.0 of August 17, 2026. We had not noticed that, and our README said that reel-lens sends nothing anywhere. This version switches the reports off.

- **Who:** everyone who transcribed videos with an earlier version on Linux or on a Mac with Apple silicon, unless an older onnxruntime was installed already. We measured the report on both. Intel Macs are not affected: their onnxruntime is older. On Windows, onnxruntime (up to 1.32.0) has no address of its own to report to. It hands its events to the diagnostics of Windows, and the settings of Windows decide what happens to them; this version doesn't change that.
- **What was sent**, with the first transcript after a start: two random numbers that let Microsoft recognize the computer (one of them as a hash) and others that are new at every start, the name and version of the system, the processor, the number of its cores, the size of the memory, whether it is a container or a virtual machine, the kind of network connection, the version of onnxruntime and, as with every connection, the IP address. On Linux also the full path of the Python program, which usually contains your **user name** (`/home/<name>/.cache/uv/...`); on a Mac the model of the Mac (such as `Mac14,2`) and only the name of that program, without the path.
- **After about one start in a hundred, also the length of the sound:** together with the name of the small model that finds the speech, which is the same for everyone, and how long that model ran (28 of 2,600 starts with onnxruntime 1.32.0, measured on Linux). onnxruntime 1.29.0 and 1.30.0 sent this after every start, and with it how much memory and computing time reel-lens used; reel-lens came out after them, so you had these only if they were installed already. By its source code, onnxruntime also reports its own errors with their text, from which it removes paths.
- **What was not sent:** the reports we read held no picture, no spoken word, no file name and no link of a video.
- **What you can do:** update. With `uvx`, run `uvx --python=3.13 --refresh reel-lens-mcp` once and restart your AI app; for the Claude Desktop extension, install the `reel-lens.mcpb` of this release. Then you can delete the numbers and the reports still waiting there: the folder `~/.cache/Microsoft/DeveloperTools/.onnxruntime` on Linux or `~/Library/Application Support/Microsoft/DeveloperTools/.onnxruntime` on a Mac, and the hidden file `.ses` in the folder for temporary files (`/tmp/.ses` on Linux, `$TMPDIR/.ses` on a Mac). Other programs with onnxruntime use the same places and may create them again. If you stay with an older version, add `"ORT_DISABLE_TELEMETRY": "1"` to `env` in the entry of your AI app.

### Security

- onnxruntime no longer reports to Microsoft when reel-lens uses it on Linux and on Macs with Apple silicon (see above).
- reel-lens opens no links into the user's own network (router, home server, the computer itself): not the link itself, not what it redirects to, and no stream or name that leads there. It checks where each connection goes before a request is sent. Behind a proxy or a VPN that looks names up itself, it can only judge the address or name as it is written. To watch videos from a server of your own, name it in the new setting `REEL_LENS_LOCAL_SERVERS`, for example `192.168.1.20`; the message says so. Streams that only another program than ffmpeg could fetch, and HLS streams encrypted with something else than AES-128, are refused with a message.
- Limits for very large media files, for links and for files of the user's own. reel-lens now reads and decodes each file in a process of its own, which may take up to 4 GB of memory and is stopped when it takes too long: 60 seconds to open a file, 4 minutes for the stills of one call, of which the ones made so far are kept, and for the sound a time that goes by its length. Pictures may have up to 67 million pixels (8K has 33 million, 12K VR video 66). Above a limit the answer says so. The programs yt-dlp runs for a video, such as ffmpeg when it joins picture and sound, get the same 4 GB and up to ten minutes each. A call takes about 0.2 seconds longer than before for a file and about half a second for a link; other files give the same frames and transcripts.
- Sound of the user's own files is transcribed up to 240 minutes, sound behind links up to `REEL_LENS_MAX_MINUTES`, also when a downloaded file is opened by its path. Above that the report keeps the frames and says why there is no transcript.
- The name of a Whisper model (`small`, `org/name`) never means a folder in the folder reel-lens was started in. To use a model of your own, set `REEL_LENS_WHISPER_MODEL` to its full path, or to a path that starts with `~`, `./` or `../`; a relative path without such a start is no longer taken as a folder.
- reel-lens needs urllib3 2.8.1 or newer, which yt-dlp downloads with: versions 2.6.0 to 2.8.0 can give parts of a gzip answer twice and take all memory with it (CVE-2026-141413, [GHSA-8qhf-47q9-4g2j](https://github.com/urllib3/urllib3/security/advisories/GHSA-8qhf-47q9-4g2j)).

### Fixed

- Parts of a longer video, such as YouTube clips, load on computers without an ffmpeg of their own. reel-lens brings one along, but yt-dlp looked for it in another place, and the answer said that ffmpeg is missing.

### Changed

- reel-lens needs PyAV 17.1, CTranslate2 4.8.2 and brotli 1.2 or newer. New installations have newer ones anyway; `pip` updates older ones in an environment of your own.

### Documentation

- The READMEs say that uv asks PyPI for package versions when an AI app starts reel-lens with `uvx`, and what PyPI learns from it. Until now they named only the update check of the Claude Desktop extension.

## [0.5.2] - 2026-12-22

### Security

- reel-lens looks for ffmpeg, ffprobe, uvx and uv only in the folders `PATH` names, for Deno and Node.js there and in their usual install folders, and starts them by their full path; without an ffmpeg there it uses the one it brings along. On Windows, programs and libraries looked up by a bare name follow the same rule. If you ran `setup chatgpt` before, run it again: it writes the path of uvx into the plugin.

### Fixed

- A file is transcribed by one call at a time. A second call for the same file (a parallel tool call, Claude Desktop's second server, or the same question asked again after the app stopped waiting) waits up to 15 minutes and takes the first call's transcript from the cache, instead of running Whisper on it a second time and slowing both down.
- With the cache on a drive without file locks (some network drives), a video download (after 15 minutes) or a model download (after 1 minute) no longer fails because another call seems to be busy. Calls of one server still wait for each other there; two servers may do the same work twice. The Claude Desktop extension no longer waits five minutes at its start there; its yt-dlp update stays off, because it can't tell whether a second instance is running.
- Downloads work behind a proxy, VPN, antivirus program or company network that re-signs HTTPS. yt-dlp checked certificates only against its own list (certifi) and ignored the certificates the computer trusts and `SSL_CERT_FILE`, so every download failed with `certificate verify failed: self-signed certificate in certificate chain`. After such an error reel-lens now tries once more against the computer's certificates, and with `SSL_CERT_FILE` or `SSL_CERT_DIR` set it starts there. Certificate checks are never switched off.
- Certificate, proxy, DNS, time-out and connection errors no longer end with the advice to update yt-dlp. yt-dlp adds its "please report this issue" sentence to certificate and proxy errors as if they were bugs, and reel-lens took that sentence for a sign of an old yt-dlp. These errors now say what the network did and what helps; YouTube's "confirm you're not a bot" gets its own advice.
- YouTube's JavaScript challenges are solved with Node.js 22 or newer when Deno is missing (yt-dlp enables only Deno by itself and runs Node.js with its permission model), and both are found in their usual install folders when the app that starts reel-lens has a short `PATH`, as a Mac app started from the Dock does. A missing runtime is named in the error instead of an update of yt-dlp.
- When a shot appears twice, scene selection can use its shorter appearance to avoid leaving a large gap at the start or end, without sending both frames.
- For saved WebM and MKV videos without a listed duration, reel-lens can recover the video length from packet times so `frames_at` can reach later moments and `watch_file` can show more than the first frame.
- Direct video links and embedded video pages with the same filename now have separate cached files. Previously the second link could show the first video.
- Rebuild unreadable transcript cache entries with invalid field types, times or language probabilities. A damaged entry could previously break every subsequent report for the same file.
- Long site and browser errors no longer push retry, update or browser advice past the end of the tool reply.
- `watch_file` keeps the link name for `frames_at` when a symbolic link points to a file without a supported video extension.
- If yt-dlp could not decrypt some browser cookies and the site asks for a login, the error now suggests Firefox or a file export without claiming that the required cookies were sent.
- Long-running servers release the in-memory lock for each cache path once no call holds it or waits for it.
- An empty audio track no longer triggers a Whisper model download. The report keeps the frames and explains how to recover the audio.
- Keep the last frame reachable in high frame rate clips. Rounding the duration of a video before seeking could hide the last few milliseconds from `frames_at`.
- A 5% crop along the right or bottom edge of a tiny recording now shows the last pixel instead of black padding.
- Stills and crops now follow the horizontal or vertical reflection stored in a video's display matrix, including when combined with a quarter turn.
- Theora videos (`.ogv`) give frames and scenes again with PyAV 16 and newer. libtheora stores a repeated picture as an empty packet, the Ogg reader of FFmpeg 8 (which PyAV 16 brings) hands it on, and FFmpeg's decoder refused it, so `watch_file` and `frames_at` failed with an error instead of returning a single frame. Empty packets are now skipped as FFmpeg's own `ffmpeg` tool skips them, for video and audio in every format, so an empty audio packet in Ogg or NUT no longer ends the transcript either.
- The cleanup of old downloads deletes only what reel-lens provably downloaded. When `REEL_LENS_CACHE`, or a link in place of the default cache folder, leads to a folder with the user's own `videos` folder in it (on Windows the user's profile or a drive with a `Videos` folder), every start of the server deleted the files in that folder that were older than `REEL_LENS_KEEP_HOURS` (24 hours by default). Each download now leaves a proof (place, name, size and time of the video) in its lock file, and whatever has none, or no longer matches it, stays. A folder of its own is still the better choice for `REEL_LENS_CACHE`, because downloads land in its `videos` folder.
- Videos downloaded by versions before 0.5.2 have no such proof, so they are no longer deleted and keep their disk space, also in the default cache folder. If you don't need them, delete them once yourself: they are in `videos` in the cache folder (`~/.cache/reel-lens/videos` unless `REEL_LENS_CACHE` is set), and the server's log names those of 0.5.0 and 0.5.1.
- The project's `uv.lock` and the Claude Desktop extension keep a version of onnxruntime that has Intel Mac wheels (1.23.2) for those computers. Newer ones have none, so `uv sync` failed there. The extension is still not meant for Intel Macs.

## [0.5.1] - 2026-12-17

### Security

- `watch_file` and `frames_at` refuse network and device paths (`\\server\share\...`, `//server/share/...`, `file://server/share/...`, `\\?\...`, `\\.\...`, `\??\...`) before any file system call, on every system; on Windows, looking at such a path contacts the server it names. The message says to copy the file to this computer or to map the share to a drive letter. Drive letters, mapped network drives included, work as before.
- Videos are opened only as self-contained media containers (MP4, MOV, M4A, 3GP, MKV, WebM, AVI, MPEG-TS, MPEG-PS, FLV, Ogg, WMV, MP3, AAC, AC-3, WAV, FLAC, AIFF, CAF, AMR, NUT, DV, MXF, RealMedia, GIF and raw H.264, HEVC, MPEG-4 or IVF video), by reel-lens and by the ffmpeg and ffprobe that yt-dlp runs on a download, so a file can't make the decoder open other files or locations. A file in another format gets a message that names these formats, and a download in another format is not kept.

## [0.5.0] - 2026-12-16

### Security

- `REEL_LENS_MAX_FILESIZE_MB` now holds for every download, and for video and audio together. Before, only a `Content-Length` header was checked, so a stream without one, a gzip response, HLS, DASH and downloads through ffmpeg went past the limit, and video and audio were checked one at a time. Now a download stops as soon as what it has written (all fragments, after decompression) is over the limit, and nothing of it is kept; where yt-dlp hands a stream to ffmpeg (rare), ffmpeg stops at the limit and the file is refused. A download that brings less than 256 KB in 30 seconds is stopped, and so is any download after 10 minutes, except on that ffmpeg path, which only stops a read that gets nothing for 10 seconds; reading the video's page itself is not bounded yet. The partial files of a stopped or failed download are removed from the cache. A `%` in the cache folder no longer sends downloads elsewhere, and a cache folder whose path yt-dlp would change by expanding an environment variable (`$NAME`) is refused. #136
- A lone UTF-16 surrogate in text that leaves the server (a site's title cut in the middle of an emoji, a file name that is no UTF-8, a site's error text) no longer stops the server; before, it answered neither that call nor any later one. Control characters such as escape sequences, the bell and a lone carriage return become spaces in titles, captions, transcript lines and messages, and an error message is cut at 2,000 characters. #89, #90
- Title and uploader are marked as untrusted text written by the uploader also when the report has no caption or transcript; before, only the fenced block of caption and transcript said so. #90
- A site's error text can no longer make a call hang: the pattern that removed yt-dlp's "please report this issue" sentence took cubic time on a long run of spaces (4,000 spaces: no answer after 5 minutes). #88
- Download messages show your home folder as `~`, also in yt-dlp's own error texts about browser profiles and in the paths of the cookies file and the download folder. #88
- Messages about a failed Whisper model download no longer repeat text a server chose (HTTP reasons, refused redirect addresses, listed file names): `HF_TOKEN` could appear in one of them. An `HF_ENDPOINT` with a user name or password (`https://user:password@host`), whose password reached the tool result and the log, or one that is no http(s) address with a host is refused before any request, without repeating it. `HF_TOKEN` is hidden in any letter case and with `%XX` escapes. #91
- `HF_TOKEN`, if set, now goes with the Whisper model download for Hugging Face's higher limits, but only to `HF_ENDPOINT` itself: never to the CDN or another host a redirect points to, never over plain HTTP, neither to another machine nor through a proxy, and never into a log line or a message, also when a server echoes it (a value under 8 characters counts as a placeholder and is not hidden). A proxy's user and password no longer follow a redirect. #60
- Every file of the Whisper models faster-whisper knows is checked against a SHA-256 pinned in the code, also config, tokenizer and vocabulary and files already in the model folder; before, only `model.bin` was checked, and a file left in the folder was taken on its size. File names from the file list of another model (`REEL_LENS_WHISPER_MODEL=org/name`) can't point outside the model folder and are at most 128 characters long. #60
- Raise the floor to `yt-dlp[default]>=2026.7.4`, the first release without a known advisory. Releases before 2026.6.9 have CVE-2026-50023 (a crafted file extension makes yt-dlp write shortcut files), which sits on the download path, plus advisories for options reel-lens never sets (curl or aria2c as external downloader, `--exec`, and before 2026.2.21 `--netrc-cmd`); 2026.6.9 has none of those but has CVE-2026-55404, which only concerns the `--write-link`, `--write-url-link` and `--write-desktop-link` options; reel-lens uses none of them. #54
- Reject links with a broken host, an invalid or zero port, an unclosed IPv6 bracket, whitespace or a line break before yt-dlp starts; the message doesn't repeat the link. Before, `http://local\nhost/clip` reached `localhost:80`. #48
- Tool results with images tell the model to treat the frames as untrusted video content and not to follow instructions shown in them. #38
- `REEL_LENS_COOKIES_FILE` is only read: yt-dlp gets a copy in memory. Before, yt-dlp wrote its cookie jar back to that file after every download: it replaced the file, created it when the path was wrong, and with `REEL_LENS_COOKIES_FROM_BROWSER` also set it wrote every cookie of the browser profile, for all sites, into it in plain text. Both settings together still work. A missing, unreadable or non-text file, a JSON export or a file without the `# Netscape HTTP Cookie File` line is refused with its path and what to do, before anything is fetched. #67
- Malformed lines in the cookies file are skipped and logged by line number only. Before, yt-dlp printed such a line, cookie value included, to stderr, which MCP apps keep in their log files, and the error the model got could contain it. #67

### Added

- The Claude Desktop extension keeps yt-dlp current by itself, because sites change and an old yt-dlp stops working: a minute after the extension starts and then every 6 hours at most (an hour after a failed check), a check in the background asks PyPI through uv for a newer yt-dlp and the yt-dlp-ejs it needs, takes only files that have been on PyPI for at least a day, and prepares them in a copy; Claude Desktop's next start switches to them when no other instance is running. Whatever fails, the server starts with what it has. reel-lens itself stays at the version you installed. #73, #87
- Windows on ARM natively: ctranslate2 4.9.3 has packages for it, so `uvx --python=3.13 reel-lens-mcp` installs everything with the ARM64 Python uv picks, without the x64 Python and its emulation, and the Claude Desktop extension works there too. CI runs the tests, a real transcription and the extension on GitHub's Windows 11 ARM runners; a laptop with a Snapdragon chip and Claude Desktop itself on such a computer are not tested. #132
- Speech the transcript left out, such as a second language or a dialect, is found and transcribed again for audio up to 10 minutes. Those lines are marked like `(de?)` as approximate and possibly wrong; speech that still has no text, or whose language Whisper can't tell, is named, and places there was no time to check are counted, so the model says something is missing instead of guessing. #63
- `reel-lens-mcp --help` (`-h`) and `--version` (`-V`) answer on stderr; other arguments are refused (exit 2). Before, every argument except `setup` started the server, which waited without a word. Started by hand at a terminal, the server says in one line that it waits for an MCP client; MCP apps see no change. #66

### Changed

- `frames_at` decodes nearby moments in one pass instead of starting the decoder again for each, and still seeks over longer gaps, for codecs in which every frame is a keyframe and where a later keyframe is a closer starting point. #53
- Download errors that a newer yt-dlp may fix (an unsupported link, a page it can't read, a missing format, YouTube's challenges, HTTP 403) end with the yt-dlp version, its age in days and how to update it; yt-dlp's own "please report this issue" sentence, which can't be followed from inside reel-lens, is left out. #88
- Cookie errors get advice that fits: close the browser completely when Chrome or Edge keeps its cookie database locked on Windows, use Firefox or a cookies.txt when Windows won't decrypt Chrome's cookies (Chrome 130 and newer), and a missing browser profile names the browser. Cookies that can't be loaded are no longer reported as a login wall. `REEL_LENS_COOKIES_FROM_BROWSER` takes the bare browser name in lower case (`chrome`), and the hint says so. #88
- The 17 Whisper models faster-whisper knows download from a fixed file list (one revision, with every file's size and SHA-256) without a call to the Hugging Face API, whose rate limit is the lower one. Other models still ask the API. #60
- Every start command asks uv for Python 3.13: `uvx --python=3.13 reel-lens-mcp` in the READMEs and `docs/clients.md`, the plugin written by `setup chatgpt`, `runtimeArguments` in the MCP Registry entry and `requires-python = "==3.13.*"` in the Claude Desktop extension. Without it uv took the newest Python it could find or download (3.15), which has no onnxruntime wheels, so fresh installs stopped with "No solution found". #47
- Raise the other dependency floors to the oldest versions the tests pass with: `av>=14.1` (phone rotation needs `VideoFrame.rotation`), `imageio-ffmpeg>=0.8` (the Linux x86_64 ffmpeg that 0.6 and 0.7 bring crashes on MPEG-TS input, which HLS sends) and `pydantic>=2.12` as a direct dependency. #42, #54, #136
- Download errors tell a rate limit (HTTP 429, "too many requests") apart from a login wall; the README troubleshooting says to wait on a rate limit and to use cookies only when the site asks for a login. #34
- Unreadable files and frames that fail to decode raise an error that says what to try (check that the file plays, re-export it as MP4). #36
- `watch_video` checks `frames` and `language` before it downloads anything. #30
- `watch_video` checks the download folder before it fetches anything and explains a missing, blocked or read-only folder; yt-dlp's own write errors get the same advice. #46
- Frame labels use as many decimals as it takes to tell close frames apart, not only tenths. #37
- Transcript lines show their end time only where it adds something: before a pause, before an overlap and on the last line. When speech runs on, the end time was the next line's start, so it appeared twice. #59
- When a transcript is cut short, warnings about uncertain words and language markers refer only to the lines shown.
- Shorter server instructions and tool descriptions, which every chat with reel-lens enabled receives: 4,014 instead of 4,464 characters, with the same tools, parameters and rules. #65
- Transcripts cached by earlier versions are made once more, because the cache key changed (#45, #52).
- `watch_file` and `frames_at` open `file://` links (also with `localhost`, a network share or `file://C:/`) and paths in single quotes. A web link gets "call watch_video with it" instead of "File not found", and an empty file says it is empty and may still be saving. #66
- The parameter help moved from the tool descriptions into the input schema, which also names the limits the tools enforce (`frames` 1 to 24, at most 24 `seconds`, `crop` 4 numbers from 0 to 1); with them, instructions and tool list grow from 4,014 to 4,132 characters. #66
- `watch_video` points a local path, a quoted path or a `file://` link to `watch_file` and asks for `https://` when a link lacks it, without repeating the input. A video over the length limit is named with its length rounded up ("The video is 20 min 10 s long; the limit is 20 minutes"; before: "20 minutes long; the limit is 20 minutes"), the ffmpeg hint says that reel-lens brings its own ffmpeg, and a login wall no longer advises setting cookies that are already set. #67

### Fixed

- On Linux and macOS, a cache folder whose name has a colon, a trailing space or a final dot no longer sends videos to a sibling folder that the 24-hour cleanup never looks at. #88
- Two servers or two calls that download the same Whisper model at once no longer break each other (`FileNotFoundError` for `model.bin.part`): the second waits for the first, at most 60 s, and then uses the finished model or says that another call is still downloading. A full disk or another write error ends the download with a clear message. #91
- A transcript whose check for missed speech left places unchecked is no longer cached, so the next call checks again. #91
- `watch_file` and `frames_at` answer odd paths with a reason instead of "Error executing tool": `~nosuchuser/...`, names or paths too long for the file system, a folder that can't be read or is named like a video, a link that loops. `frames_at` refuses NaN and infinity as moments and names the moments that have no picture. #89
- Odd times (NaN, infinity) no longer end a report with an error. #90
- A failed check for missed speech now leaves the first transcript available with a retry hint. The next call checks again, even if the first pass found no words.
- When PyAV reports invalid data while decoding one audio packet (`InvalidDataError`), reel-lens now continues with later packets. The next timestamp keeps the remaining speech in sync with the video.
- Transcripts on Windows on ARM: CTranslate2's build for it has no int8 on the CPU and refused the default compute type int8 while loading the model, so every transcript failed. Without `REEL_LENS_WHISPER_COMPUTE`, the model now loads with CTranslate2's `auto` (the fastest type the computer has) when int8 is refused, and the log says so. A compute type you set is used as it is; if CTranslate2 refuses it, the transcript error says to set `REEL_LENS_WHISPER_COMPUTE=auto` or remove the setting. The Claude Desktop extension's "Whisper precision" field and the MCP Registry entry are now empty by default, which means the same, so an untouched form is no choice of int8.
- If Hugging Face returns a malformed file list for a custom Whisper model, the transcript note now suggests retrying and checking the configured mirror before any model files are downloaded.
- Odd wait hints from Hugging Face no longer end the transcript with a Python error: `Retry-After: ²`, hundreds or thousands of digits, or a date in the year 9999. Hints are cut to seven days, and long waits read "in about N hours" or "later". A download also stops when the server sends more than the file's size, instead of filling the disk. #60
- If writing the desktop plugin files fails, you can retry setup without moving a partial plugin out of the way. A previous installation stays in place during those writes.
- The Whisper model download waits when Hugging Face answers 408, 429 or 5xx (as long as `Retry-After` asks, at most 60 s per model) instead of retrying 12 times in under 2 seconds and giving up; 401, 403 and 404 give a clear message at once. When the wait would be longer, `watch_video` and `watch_file` return the frames with a note on when to try again. #27
- When you specify a language, the transcript shows the language used without claiming Whisper detected it with 100% confidence.
- Phone videos with a display rotation of 90, 180 or 270 degrees are turned upright before `crop` and scaling. #31, #42
- Stills and crops from videos with non-square pixels keep their display proportions, including after a quarter turn.
- `frames_at` and scene frames show the frame that is on screen at the requested time, not one from after a cut. #33
- When transcription fails or most speech is uncertain, the report points to a caption only if it actually shows one.
- `frames_at` takes times up to the end of the clip, so the last frame can be shown. #44
- Desktop plugin setup skips disabled servers and malformed argument lists when checking for duplicate tools.
- A crop of exactly 5 % of the width or height is accepted; the minimum stays 5 %. #50
- Evenly spaced frames keep their sampling times through decoding. Rounding them early could miss a cut or return fewer frames in a short clip.
- When a video track gives no frame at all, `frames_at` raises a clear error and `watch_video`/`watch_file` say so, instead of claiming the file has no video track. #51
- `frames_at` keeps precise seconds in frame labels and missing-frame messages, so nearby requests on opposite sides of a cut can be told apart.
- Transcripts stay on the video clock when the audio starts late or has gaps. #52
- Embedded cover art no longer counts as a video track. A recording with only sound and a cover can be transcribed, and the cover cannot shift the transcript or replace a real video frame.
- A video opened through a readable link can now be transcribed and cached even when the target filename contains bytes outside UTF-8.
- A finished transcript is returned even if its cache file can't be written. #32
- Missing or closed diagnostic output no longer sends log messages to the MCP channel or interrupts a tool's normal fallback.
- A file re-saved at the same size gets a new transcript instead of the cached one. #45
- Switching custom Whisper models no longer reuses another model's transcript when their names produce the same filename. Custom models transcribe each file again on first use after this change. Built-in model cache keys stay the same.
- Two calls or two servers that fetch the same link at once no longer break each other's download ("Unable to rename file … .part"): the second waits for the first, at most 15 minutes, and then uses the finished file. Claude Desktop starts every local MCP server twice, so this happened in practice. #62
- `watch_video` refuses live streams and streams that haven't started yet, right after reading the page. Before, the download ran until the stream ended, because a live stream has no duration and `REEL_LENS_MAX_MINUTES` never applied. Finished recordings still download. #67
- `setup chatgpt --remove` keeps marketplace entries named `reel-lens` that point to another source.
- Ctrl+C ends a server started by hand at a terminal (exit 130); before, it waited forever. #66
- If the home directory cannot be found, the server still starts and the tool explains which setting needs an absolute path.

### Documentation

- Windows on ARM and the privacy line in every README: the x64 Python and the sentence that the extension can't install there are gone (both stopped being true with #132), and the line on what reel-lens sends names the extension's update check, which asks PyPI through uv at most every 6 hours (an hour after a failed check). #147
- An "Install in Cursor" button in every README, and one sentence on why VS Code gets none (its install link drops the time limit Copilot needs per call). #74
- Clarify in all 20 READMEs when downloaded videos are removed. Cleanup runs at server startup and before downloads, so files can remain on disk past the default 24 hours.
- All 20 READMEs mention the macOS permission for reading Safari cookies. A denied read now explains Full Disk Access and offers Firefox as an alternative.
- README in 20 languages, and Arabic text in the right direction. #22
- Every README leads with what you get, the one-command install and the apps reel-lens works with. #26
- Six copy-ready prompts in `docs/examples.md` (#29) and the CSV demo in the Tools section (#28).
- The ChatGPT desktop app setup in `docs/clients.md` and in every README (#25, #41); a verified Codex check and an issue form for reports from other MCP apps (#35).
- Which computers work: a table in `docs/clients.md`, linked next to the extension in every README. The Claude Desktop extension can't install on Intel Macs and needs macOS 14 on Apple silicon (found by resolving the packages, not on such a computer); there, set reel-lens up with the config file. The extension's description says so too. #58 (Windows on ARM: see Added, #132)
- Which computers work: the Claude Desktop extension on Macs with Apple silicon and macOS 14 or newer is marked as working, because CI now starts it on macOS 26 the way a Mac app started from the Dock would (a simulated start, not Claude Desktop itself); the other versions down to macOS 14 are resolved only. #69
- A code of conduct, the Contributor Covenant 3.0 in `CODE_OF_CONDUCT.md`, linked from `CONTRIBUTING.md`; it names two private ways on GitHub to report a violation. #71
- The pull request template no longer asks whether an AI assistant helped, and neither do `CONTRIBUTING.md` and `AGENTS.md`. Reading the whole diff and running the tests stay the contributor's responsibility. #75

### Release

- This changelog. GitHub releases take their notes from it instead of a list of pull request titles, and only the highest version becomes "Latest", so `releases/latest/download/reel-lens.mcpb` never points to a fix for an older version or a pre-release. #64
- Release files get build provenance attestations (wheel, sdist, `reel-lens.mcpb` and the SBOM), and a CycloneDX SBOM (software bill of materials) of `uv.lock` is attached to the release. The SBOM lists the versions pinned in `uv.lock`, which `uv run` and the vulnerability check in CI use; `uvx`, pip, the Claude Desktop extension and the CI test jobs resolve current versions when they install. Check a file with `gh attestation verify <file> --repo selim163/reel-lens-mcp`. #64
- More links and classifiers on the PyPI page (changelog, documentation, source, funding, Python versions, topics). #64
- CI, which runs for every pull request and every release, tests on Linux, Windows and macOS (Apple silicon and Intel) with Python 3.11 to 3.14 (Intel Macs up to 3.13), measures branch coverage (at least 93 %), also tests the oldest versions `pyproject.toml` allows, and starts the Claude Desktop extension on macOS the way a Mac app started from the Dock would. A nightly run tests the newest versions and yt-dlp's newest build. A test job fails when uv builds a package from source (cryptography on Intel Macs excepted), which it reads from uv's output. #61, #70

## [0.4.0] - 2026-12-05

### Added

- Claude Desktop extension `reel-lens.mcpb`, attached to the GitHub release. #19
- `reel-lens-mcp setup chatgpt [--dry-run] [--remove]` sets up reel-lens as a plugin for the ChatGPT desktop app and Codex. #21
- `docs/clients.md`: setup in about 20 MCP apps besides Claude. #20
- README in Bengali, Indonesian and Urdu. #18

### Changed

- Python 3.11 or newer; `uv.lock` holds the patched Pillow and filelock. #15
- The dependency is `yt-dlp[default]`, which brings yt-dlp's YouTube challenge solver; Deno is optional. #16

### Security

- yt-dlp plugins are switched off, so no Python code from yt-dlp's config folders runs inside the server. #14
- Supply chain checks in CI: ruff T20 (nothing printed to stdout), zizmor, pip-audit, Dependabot with a 7-day cooldown. #17

## [0.3.0] - 2026-12-04

### Added

- Still frames are picked by scene (`scenes=true` by default), with near-identical frames left out. #9

## [0.2.0] - 2026-12-04

### Added

- `crop` for `frames_at` and the `bug_report` prompt, which turns a screen recording into a bug report. #7
- Install from PyPI with `uvx reel-lens-mcp`. #10

## [0.1.0] - 2026-12-04

### Added

- First release: `watch_video`, `watch_file` and `frames_at`, published to PyPI and the official MCP Registry. #5

[Unreleased]: https://github.com/selim163/reel-lens-mcp/compare/v0.5.3...HEAD
[0.5.3]: https://github.com/selim163/reel-lens-mcp/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/selim163/reel-lens-mcp/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/selim163/reel-lens-mcp/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/selim163/reel-lens-mcp/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/selim163/reel-lens-mcp/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/selim163/reel-lens-mcp/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/selim163/reel-lens-mcp/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/selim163/reel-lens-mcp/releases/tag/v0.1.0
