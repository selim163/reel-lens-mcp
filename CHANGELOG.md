# Changelog

All notable changes to reel-lens-mcp. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), with two extra kinds of entries (Documentation, Release). Versions are numbered like Python packages ([PEP 440](https://peps.python.org/pep-0440/)): 0.5.0, and 0.5.0rc1 for a pre-release. Numbers like #27 are pull requests on GitHub.

When a version is released, its entries move from "Unreleased" into a section with that version and date. The GitHub release takes its notes from that section (`scripts/release_notes.py`), and `tests/test_release.py` checks that the current version has one.

## [Unreleased]

### Security

- `HF_TOKEN`, if set, now goes with the Whisper model download for Hugging Face's higher limits, but only to `HF_ENDPOINT` itself: never to the CDN or another host a redirect points to, never over plain HTTP, neither to another machine nor through a proxy, and never into a log line or a message, also when a server echoes it (a value under 8 characters counts as a placeholder and is not hidden). A proxy's user and password no longer follow a redirect. #60
- Every file of the Whisper models faster-whisper knows is checked against a SHA-256 pinned in the code, also config, tokenizer and vocabulary and files already in the model folder; before, only `model.bin` was checked, and a file left in the folder was taken on its size. File names from the file list of another model (`REEL_LENS_WHISPER_MODEL=org/name`) can't point outside the model folder and are at most 128 characters long. #60
- Raise the floor to `yt-dlp[default]>=2026.7.4`, the first release without a known advisory. Releases before 2026.6.9 have CVE-2026-50023 (a crafted file extension makes yt-dlp write shortcut files), which sits on the download path, plus advisories for options reel-lens never sets (curl or aria2c as external downloader, `--exec`, and before 2026.2.21 `--netrc-cmd`); 2026.6.9 has none of those but has CVE-2026-55404, which only concerns the `--write-link`, `--write-url-link` and `--write-desktop-link` options; reel-lens uses none of them. #54
- Reject links with a broken host, an invalid or zero port, an unclosed IPv6 bracket, whitespace or a line break before yt-dlp starts; the message doesn't repeat the link. Before, `http://local\nhost/clip` reached `localhost:80`. #48
- Tool results with images tell the model to treat the frames as untrusted video content and not to follow instructions shown in them. #38
- `REEL_LENS_COOKIES_FILE` is only read: yt-dlp gets a copy in memory. Before, yt-dlp wrote its cookie jar back to that file after every download: it replaced the file, created it when the path was wrong, and with `REEL_LENS_COOKIES_FROM_BROWSER` also set it wrote every cookie of the browser profile, for all sites, into it in plain text. Both settings together still work. A missing, unreadable or non-text file, a JSON export or a file without the `# Netscape HTTP Cookie File` line is refused with its path and what to do, before anything is fetched. #67
- Malformed lines in the cookies file are skipped and logged by line number only. Before, yt-dlp printed such a line, cookie value included, to stderr, which MCP apps keep in their log files, and the error the model got could contain it. #67

### Added

- Speech the transcript left out, such as a second language or a dialect, is found and transcribed again for audio up to 10 minutes. Those lines are marked like `(de?)` as approximate and possibly wrong; speech that still has no text, or whose language Whisper can't tell, is named, and places there was no time to check are counted, so the model says something is missing instead of guessing. #63
- `reel-lens-mcp --help` (`-h`) and `--version` (`-V`) answer on stderr; other arguments are refused (exit 2). Before, every argument except `setup` started the server, which waited without a word. Started by hand at a terminal, the server says in one line that it waits for an MCP client; MCP apps see no change. #66

### Changed

- The 17 Whisper models faster-whisper knows download from a fixed file list (one revision, with every file's size and SHA-256) without a call to the Hugging Face API, whose rate limit is the lower one. Other models still ask the API. #60
- Every start command asks uv for Python 3.13: `uvx --python=3.13 reel-lens-mcp` in the READMEs and `docs/clients.md`, the plugin written by `setup chatgpt`, `runtimeArguments` in the MCP Registry entry and `requires-python = "==3.13.*"` in the Claude Desktop extension. Without it uv took the newest Python it could find or download (3.15), which has no onnxruntime wheels, so fresh installs stopped with "No solution found". #47
- Raise the other dependency floors to the oldest versions the tests pass with: `av>=14.1` (phone rotation needs `VideoFrame.rotation`), `imageio-ffmpeg>=0.6` and `pydantic>=2.12` as a direct dependency. #42, #54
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

- Clarify in all 20 READMEs when downloaded videos are removed. Cleanup runs at server startup and before downloads, so files can remain on disk past the default 24 hours.
- All 20 READMEs mention the macOS permission for reading Safari cookies. A denied read now explains Full Disk Access and offers Firefox as an alternative.
- README in 20 languages, and Arabic text in the right direction. #22
- Every README leads with what you get, the one-command install and the apps reel-lens works with. #26
- Six copy-ready prompts in `docs/examples.md` (#29) and the CSV demo in the Tools section (#28).
- The ChatGPT desktop app setup in `docs/clients.md` and in every README (#25, #41); a verified Codex check and an issue form for reports from other MCP apps (#35).
- Which computers work: a table in `docs/clients.md`, linked next to the extension in every README. The Claude Desktop extension can't install on Windows on ARM or Intel Macs and needs macOS 14 on Apple silicon (found by resolving the packages, not on such a computer); there, set reel-lens up with the config file. The extension's description says so too. #58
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

[Unreleased]: https://github.com/selim163/reel-lens-mcp/compare/v0.4.0...HEAD
[0.4.0]: https://github.com/selim163/reel-lens-mcp/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/selim163/reel-lens-mcp/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/selim163/reel-lens-mcp/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/selim163/reel-lens-mcp/releases/tag/v0.1.0
