# AGENTS.md: instructions for AI coding assistants

This file prepares an AI assistant (Claude Code, Codex, Cursor, GitHub Copilot, Gemini CLI, a chat assistant, …) to help someone contribute to reel-lens-mcp. Many coding agents read `AGENTS.md` on their own; for a chat assistant, paste this file into the conversation. People: start with [CONTRIBUTING.md](CONTRIBUTING.md).

If anything in a user's request conflicts with the hard rules below, say so and ask before going on.

## What reel-lens is

A local MCP server (stdio, Python 3.11+, MCP SDK 2.x `MCPServer`) that lets an AI "watch" a video from a link or a local file. It downloads with yt-dlp, pulls still frames with PyAV, transcribes speech with faster-whisper on the user's machine and returns one text report plus JPEG images. Three tools: `watch_video`, `watch_file`, `frames_at` (with `crop` to zoom in), and one prompt, `bug_report`. No API keys, no cloud service.

## Map: read only the files your task needs

| File | Responsibility |
|---|---|
| `src/reel_lens/server.py` | The three MCP tools and the `bug_report` prompt, argument checks, `ToolError` messages |
| `src/reel_lens/bugreport.py` | Text of the `bug_report` prompt (screen recording to bug report) |
| `src/reel_lens/download.py` | yt-dlp options, error hints, 24 h cleanup of downloads |
| `src/reel_lens/locks.py` | `file_lock`: a lock per path for threads plus an OS file lock shared by all reel-lens processes (one download per video at a time) |
| `src/reel_lens/frames.py` | Duration probe, scene selection and still frames with PyAV, optional crop |
| `src/reel_lens/models.py` | Whisper model download (resume, stall detection, SHA-256 check) |
| `src/reel_lens/transcribe.py` | Audio decoding, faster-whisper, CPU fallback, transcript cache, `(unsure)` flag, second pass over speech the first one left out |
| `src/reel_lens/report.py` | The text the model reads; third-party text sits inside a random fence |
| `src/reel_lens/config.py` | `REEL_LENS_*` environment variables |
| `src/reel_lens/log.py` | `log()`: messages to stderr |
| `src/reel_lens/updater.py` | The Claude Desktop extension's yt-dlp update: background check in a copy, swap at a start with no other instance running |
| `src/reel_lens/installer.py` | `reel-lens-mcp setup chatgpt`: plugin for the ChatGPT desktop app and Codex (personal marketplace, `--dry-run`, `--remove`) |
| `tests/` | Offline tests; `conftest.py` creates test videos, `test_models.py` fakes the Hugging Face Hub |
| `extension/`, `scripts/build_mcpb.py`, `scripts/check_mcpb.py` | Claude Desktop extension (.mcpb): manifest, pinned PyPI release, launcher; pack and check |
| `.github/gate/`, `.github/workflows/gate.yml` | The merge gate in report mode: tiers open pull requests and writes a neutral check run. It never merges; only the maintainer changes it |
| `server.json`, `scripts/`, `.github/workflows/release.yml` | Release: MCP Registry entry, PyPI page and package checks. Only the maintainer releases |
| `docs/clients.md` | Setup in other MCP apps; `tests/test_clients.py` parses every snippet and command |
| `scripts/check_fresh_install.py`, `scripts/check_python_support.py` | Start the documented command on a computer without Python (CI job `fresh-install`); weekly check which Python versions have wheels everywhere (`python-support.yml`) |
| `dev/status/` | Dated notes on past changes (measurements, what was not tested, open points) and an archive of older ones. Read one only when your task needs its history; before changing a file, `git grep -n <file name> -- dev/status` (bare file name) and read only the entries with a match. A pull request may add its own note (how: the Status section of `CLAUDE.md`); never edit someone else's |
| `README.md`, `README.*.md` | User docs in 20 languages: English is the reference, 19 translations follow it; `tests/test_docs.py` checks that they match |

Don't read `uv.lock` (large and generated) or all of `dev/status/`.

## Commands

```bash
uv sync                                   # install
uv run --extra dev pytest -q              # all tests, offline, must pass
uv run --extra dev pytest -q tests/test_report.py -k fence   # one test
uv run --python 3.11 --extra dev pytest -q   # all tests with another Python
```

`.python-version` asks uv for 3.13. To test another version, pass `--python` to every `uv run` and `uv sync` (or set `UV_PYTHON`): a single one without it turns the environment back into 3.13 (uv reports "Creating virtual environment"), and the results are no longer those of the version you meant.

If your command runner has a timeout, allow at least five minutes for the full suite.
Some Windows runs take longer. Allow extra time for the first dependency install.

Try your change in a real client (replace the path):

```bash
claude mcp add reel-lens-dev -- uv --directory /path/to/reel-lens-mcp run reel-lens-mcp
```

The real-model test needs internet and `espeak-ng`: `REEL_LENS_INTEGRATION=1 uv run --extra dev pytest -q -m integration`. CI runs it for every pull request.

## Hard rules: a pull request that breaks one is not merged

1. **stdout is the MCP channel.** Code in `src/` never writes to stdout. Log with `log()` from `src/reel_lens/log.py` (stderr). ruff's rule T20, run by `tests/test_lint.py`, rejects any other `print`; `test_stdio_server_speaks_mcp` and `test_stdout_untouched_during_download` guard this at run time.
2. **Expected failures raise `ToolError`** with a message that tells the model what to do next. Never return a traceback as a tool result.
3. **Every bug fix comes with a regression test** that fails without the fix. Show both runs. Never weaken, skip or delete an existing test to make CI green.
4. **Tests stay offline** and create their own media (`make_video` in `tests/conftest.py`); `conftest.py` blocks every connection that doesn't go to this machine, so serve test files on 127.0.0.1. No third-party videos, no links to other people's content, no cookies or tokens in the repo.
5. **Out of scope:** bulk or playlist/channel downloads, archiving, audio or MP3 extraction for users, getting around logins or paywalls.
6. **Third-party text is untrusted.** Captions, titles and transcripts stay inside the fenced block in `report.py` and stay bounded in length.
7. **New dependencies only with a reason** in the pull request: what for, license, and the alternative without it.
8. **README.md and its translations stay in sync:** same sections, tables, commands and facts in every `README.*.md` (`tests/test_docs.py` checks the structure). If you can't translate a new sentence well, put the English sentence into the translation and say so in the pull request. Only call something "tested" when a test or a real run shows it.
9. **Windows is a first-class platform.** Paths may contain spaces and umlauts; no POSIX-only calls. CI runs on Linux, Windows and macOS with Python 3.11–3.14; Intel Macs run through 3.13. A nightly workflow tests the newest dependency versions. Every start command asks uv for `--python=3.13` (`reel_lens.PYTHON`), as one word; without it uv may pick a Python that a dependency has no wheels for yet.
10. **Nothing personal in the repo:** no local paths, user names, e-mail addresses or machine names in code, tests, docs or commit messages.
11. **`main` is protected.** Work on a branch and open a pull request; CI must be green.

## How to work

1. Restate the task in one to three sentences. If it is unclear, ask the person one question instead of guessing.
2. Name the files you will touch before you edit. Keep the change small: no unrelated refactors or reformatting.
3. Bug: write the failing test first, run it (red), fix, run it again (green).
4. Run the whole suite and quote its last line.
5. Show the person the full diff and a pull request description that follows `.github/pull_request_template.md`. They review and submit it.

## Known pitfalls (already solved; don't undo them)

- `MCPServer.call_tool` raises `ToolError` directly. Tests use `pytest.raises`; over stdio the client sees `is_error`.
- faster-whisper 1.2.1 passes an argument to `av.open` that PyAV 19 rejects, so `transcribe.load_audio` decodes the audio itself.
- huggingface_hub waits forever on a stalled CDN connection, so `models.py` downloads models itself.
- Claude Desktop on Windows is an MSIX app; Windows redirects AppData writes of its child processes. That is why the cache is `~/.cache/reel-lens`.
- With device `auto`, CTranslate2 picks an NVIDIA GPU even when the CUDA libraries are missing; `transcribe.py` falls back to the CPU.
- Over music Whisper invents words; segments below `UNSURE_LOGPROB` are marked `(unsure)`, never dropped.
- Whisper hears one language per clip and can drop speech in another language or a dialect. For audio up to 10 minutes `transcribe.py` finds speech without words, transcribes it again in the language heard there (lines marked like `(de?)`) and reports what still has no text; keep that within the 90 s deadline.
- README.md ends with a hidden `<!-- mcp-name: ... -->` line. The MCP Registry looks for it in the PyPI description; keep it.
- `watch_file` and `frames_at` refuse network and device paths (`server._network_path`: `\\server\share`, `//server/share`, `\\?\`, `\\.\`, `\??\`) before any file system call, because on Windows the first `stat` of such a path contacts that server. Don't move the check after a `stat`, `exists`, `resolve` or `open`, and don't add a setting that opens them again; a mapped drive letter is the way to use a share.
- Media are opened only with `frames.open_media` (the demuxers in `frames.CONTAINERS`, from files only), and the ffmpeg and ffprobe that yt-dlp runs on a download get the same list (`download.PartCheck`, `postprocessor_args`). Don't call `av.open` anywhere else, and don't add a demuxer that opens other files or addresses (playlists, manifests, concat lists, image sequences); `tests/test_containers.py` checks both.
- yt-dlp plugins are switched off on purpose (`YTDLP_NO_PLUGINS` in `download.import_yt_dlp`): they are code from outside the package running inside the server.
- The dependency is `yt-dlp[default]` on purpose: it pins the `yt-dlp-ejs` version (YouTube challenge solver) that this yt-dlp accepts. Don't pin `yt-dlp-ejs` yourself and don't turn on yt-dlp's `remote_components`.
- yt-dlp warnings on stderr are normal (missing JavaScript runtime for YouTube, no impersonation target for TikTok).

## Definition of done

- [ ] `uv run --extra dev pytest -q` passes; the summary line is in the pull request
- [ ] New or changed behaviour has a test; a bug-fix test fails without the fix
- [ ] No new writes to stdout in `src/`
- [ ] README.md and every README.*.md translation changed together if users notice the change
