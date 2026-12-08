# reel-lens-mcp

Local MCP server (Python, MCP SDK 2.x `MCPServer`) that lets Claude watch videos from TikTok, Instagram, YouTube, X and every other site yt-dlp supports, or local files: yt-dlp download, PyAV still frames, faster-whisper transcript. README.md (English) is the main page and the reference; 19 translations (de, zh-CN, es, hi, ar, pt-BR, fr, ru, ja, ko, bn, id, ur, vi, fil, tr, nl, pl, it) bring the total to 20 languages. `tests/test_docs.py` keeps their sections, tables, commands and links in line.

Goal: a public, popular open-source repo under github.com/selim163/reel-lens-mcp.

## Layout

- `src/reel_lens/server.py`: the three tools (`watch_video`, `watch_file`, `frames_at` with optional `crop`) and the `bug_report` prompt, `ToolError` for expected failures
- `bugreport.py`: text of the `bug_report` prompt (screen recording to bug report)
- `download.py`: yt-dlp wrapper, cache in `<cache>/videos`, `cleanup_videos` deletes downloads older than `REEL_LENS_KEEP_HOURS` (default 24)
- `frames.py`: probe, scene selection (`pick_scenes`) and frame extraction with PyAV (no external ffmpeg); `crop` cuts a part of the picture before scaling
- `models.py`: downloads Whisper models from the Hugging Face Hub itself (resume with HTTP Range, stall detection, SHA-256 check) into `<cache>/models/<org>--<repo>`
- `transcribe.py`: decodes audio with PyAV, runs faster-whisper, falls back to the CPU when CUDA libraries are missing, caches transcripts as JSON
- `report.py`: the text block the model reads; caption and transcript sit inside a random fence marked as untrusted data
- `log.py`: `log()`, the one way to write messages (to stderr)
- `installer.py`: `reel-lens-mcp setup chatgpt [--dry-run] [--remove]` writes the plugin for the ChatGPT desktop app and Codex; `server.main` hands over when the first argument is `setup`, otherwise it starts the MCP server as before
- `tests/`: offline, generate their own clips and a fake Hugging Face Hub; `test_integration.py` needs a real model (runs in CI)
- `server.json`: the entry for the official MCP Registry; `scripts/pypi_readme.py` and `scripts/check_dist.py` prepare and check the PyPI package; `.github/workflows/release.yml` publishes (see Releasing)
- `extension/`: the Claude Desktop extension (MCPB manifest 0.4, server type `uv`); `pyproject.toml` pins the PyPI release, `server/main.py` starts it. `scripts/build_mcpb.py` packs `reel-lens.mcpb` (plus `docs/icon.png` and `LICENSE`), `scripts/check_mcpb.py` checks and starts it (on macOS as a Mac app from the Dock would: launchd's PATH, uv only from Homebrew's folders, root folder; `--like-macos-app`); CI job `extension`
- `docs/clients.md`: setup in about 20 MCP apps besides Claude (ChatGPT/Codex, Cursor, Copilot, Gemini CLI, Zed, LM Studio, …), each with its vendor source; Claude Code and Claude Desktop configurations checked, local image calls verified in a Codex desktop chat on Windows. `tests/test_clients.py` parses every snippet, checks it starts `uvx --python=3.13 reel-lens-mcp` as `reel-lens` and holds it to its app's schema (where the entry sits, required keys, timeout units and ranges, the `mcp add` form)
- `scripts/check_fresh_install.py`: starts the documented command with a built wheel on a computer without Python (uv-managed Python only, empty folders) and calls `watch_file` and `frames_at`; CI job `fresh-install` on Linux, Windows, Windows on ARM and macOS (Apple silicon and Intel). `scripts/check_python_support.py`: resolves the dependencies for Python 3.11 to 3.16 on seven platforms and fails when the result differs from its `SUPPORT` table; `.github/workflows/python-support.yml` runs it every Monday
- `.github/workflows/ci.yml` (on pull requests, pushes to `main`, by hand and from `release.yml`; a new commit cancels the pull request's older run): job `test` with branch coverage on Linux, Windows and macOS (Apple silicon and Intel) with Python 3.11 to 3.14 (Intel Macs up to 3.13), in UTC (3.11) and Berlin time (`scripts/ci_timezone.py`), newest versions resolved by uv as for users and no source builds except cryptography on Intel Macs (`scripts/ci_install.py`); job `lowest` with the oldest versions `pyproject.toml` allows; `whisper` keeps the model in the Actions cache (`REEL_LENS_TEST_CACHE`). `nightly.yml` runs the tests every night with the newest versions and yt-dlp's newest build (usually a nightly), in Tokyo time. `tests/test_ci.py` keeps the workflows and these scripts in line
- `docs/examples.md`: six copy-ready prompts, linked from every README; `docs/demo.gif`: the CSV demo in the README's Tools section (question and answer staged, frames real); `.github/ISSUE_TEMPLATE/client_check.yml`: form for reports from other MCP apps
- `AGENTS.md`: rules and map for contributors' AI assistants; `CONTRIBUTING.md` has four ways to help with ready-made prompts. Keep AGENTS.md in line with the Rules and Decisions here.

The cache lives in `~/.cache/reel-lens` on every OS (`REEL_LENS_CACHE` overrides it).

## Rules

- stdout belongs to the MCP stdio protocol. Never print to stdout; log with `reel_lens.log.log()`, which writes to stderr. ruff's rule T20 rejects any other `print` in `src/` (`tests/test_lint.py` runs ruff with the tests); `test_stdout_untouched_during_download` and `test_stdio_server_speaks_mcp` guard it at run time.
- Expected failures raise `ToolError` with a message the model can act on.
- Every bug fix gets a regression test that fails without the fix. Never weaken tests.
- No cookies, tokens, third-party videos or links to other people's content in the repo.
- This file is public: nothing personal in it or anywhere in the repo except the GitHub name selim163 (no machine names, local paths or e-mail addresses). Commits use GitHub's noreply address, set per repo.
- Run `uv run --extra dev pytest -q` before every commit.
- Tests can't reach the internet: an autouse fixture in `tests/conftest.py` removes proxy settings, lets them connect only to this machine (tests marked `integration` excepted) and fails a test that tried, even if it swallowed the error. It sees Python sockets in this process only. Serve what a test needs on 127.0.0.1, as `test_download.py` and `test_models.py` do.
- Squash-merge with `gh pr merge <n> --squash --author-email 234211765+selim163@users.noreply.github.com`, then check `git log -1 --format=%ae origin/main`: it must be the noreply address.

## Tooling

Every tool the project runs, one row each; the server's own dependencies are in `pyproject.toml` and `uv.lock`. Python tools used with `uv run` are locked in `uv.lock`, CI tools are pinned in the workflow, actions by commit SHA. Take a new release only after it is 7 days old, as Dependabot's cooldown does (yt-dlp excepted). A floor in `pyproject.toml` is the oldest version the tests pass with, not a security boundary: `uvx`, the Claude Desktop extension and a fresh `pip install` resolve current versions, `uv.lock` holds patched ones and pip-audit checks it in CI; only an install into an environment that already has an older package keeps it, so a floor is raised past an advisory when the server's own code path is affected (yt-dlp, see Decisions).

| Tool | Version | Purpose | License | Network / data sent | Vetted (date, by) |
|---|---|---|---|---|---|
| uv | 0.13.13 in CI | `uv.lock` with hashes, `uv run`, export for pip-audit, extension check, installs in the CI test jobs (`scripts/ci_install.py`) | MIT OR Apache-2.0 | downloads from PyPI (and Python builds when missing): package names, versions, IP address | 2026-12-04, tool review; CI pin since #17 |
| pytest | >=8, locked 9.2.0 | test runner | MIT | none (tests are offline, see Rules) | 2026-12-04, initial commit and tool review |
| ruff | >=0.17, locked 0.17.6 | lint; rule T20 keeps `print` out of `src/` | MIT | none | 2026-12-04, review of #17 |
| hypothesis | >=6.170, locked 6.170.27 | property-based tests (not used by a test yet) | MPL-2.0; needs sortedcontainers 2.4.0 (Apache-2.0) | none; keeps examples in `.hypothesis/` | 2026-12-07, tool review in a throwaway container and the dependency vote (see Decisions) |
| coverage | >=7.18, locked 7.18.0 | branch coverage, `fail_under = 93`, in every CI `test` job | Apache-2.0 | none | 2026-12-07, as hypothesis |
| pip-audit | 2.10.1 in CI (`uvx`) | known vulnerabilities in the Python 3.11 and 3.13 branches of `uv.lock` | Apache-2.0 | package names and versions to PyPI's vulnerability API | 2026-12-04, review of #17 |
| zizmor | 1.33.1 in CI | audits the workflows and the Dependabot config | MIT | none (`--offline`) | 2026-12-04, review of #17 |
| hatchling | >=1.27, newest at build time | build backend | MIT | none | 2026-12-04, initial commit |
| build | 1.6.1 in CI | builds wheel and sdist | MIT | fetches hatchling from PyPI | 2026-12-04, #5 |
| twine | 7.0.0 in CI | `twine check --strict` on the built files | Apache-2.0 | none | 2026-12-04, #5 |
| check-jsonschema | 0.40.0 in CI | validates `server.json` (#5) and `extension/manifest.json` (#19) against their schemas | Apache-2.0 | downloads the two schemas | 2026-12-04, #5 |
| actions/checkout, setup-python, upload-artifact, download-artifact | v7.0.1, v7.1.0, v7.0.2, v8.0.2 by SHA | CI steps | MIT | run on GitHub | SHA-pinned; zizmor checks the workflows (#17) |
| actions/cache | v6.1.0 by SHA | keeps the tiny Whisper model of the `whisper` jobs between runs | MIT | GitHub's cache service; a branch reads caches of `main`, never another branch's | 2026-12-08, W1-c (release from 2026-06-23, node24) |
| pypa/gh-action-pypi-publish | v1.14.3 by SHA | trusted publishing to PyPI with attestations | BSD-3-Clause | uploads the release to PyPI | 2026-12-04, #5 |
| sigstore/cosign-installer and its default cosign | v4.1.4 by SHA | verifies the signature of mcp-publisher | Apache-2.0 | downloads cosign | 2026-12-04, #5 |
| mcp-publisher | v1.8.21 (`MCP_PUBLISHER_VERSION`) | publishes `server.json` to the MCP Registry | MIT and Apache-2.0 (the MCP project is moving to Apache-2.0) | GitHub OIDC login, upload to the registry | 2026-12-04, #5 |
| espeak-ng | Ubuntu package, only in the jobs `whisper` (`ci.yml`) and `whisper-newest` (`nightly.yml`) | speaks the sentence the real Whisper test transcribes | GPL-3.0 or later; installed in CI, never shipped | Ubuntu package mirrors | 2026-12-04, initial commit |
| Dependabot, CodeQL, secret scanning with push protection | GitHub services | update pull requests with the 7-day cooldown, code scanning, blocked secret pushes | GitHub service | run on GitHub | 2026-12-04, turned on by the maintainer |

## Decisions

- 2026-12-04: Name stays `reel-lens-mcp`. `videolens-mcp` and `watch-video-mcp` already exist on PyPI for similar tools, so `video-lens-mcp` would be confused with them.
- 2026-12-04: Cache in `~/.cache/reel-lens`, not `%LOCALAPPDATA%`. Claude Desktop on Windows is an MSIX app and Windows redirects AppData writes of its child processes into the app's private package folder, so the cache would be hidden and models downloaded twice.
- 2026-12-04: Whisper models are downloaded by `models.py`, not by huggingface_hub, which waited forever on stalled CDN connections (seen with Xet and plain HTTP).
- 2026-12-04: Audio is decoded by reel-lens (`load_audio`), because faster-whisper 1.2.1 calls `av.open(..., metadata_errors=...)`, which PyAV 19 rejects.
- 2026-12-04: With `REEL_LENS_WHISPER_DEVICE=auto`, a GPU without CUDA 12/cuDNN 9 libraries falls back to the CPU instead of failing.
- 2026-12-04: Default Whisper model stays `small`. On computer-generated German speech (53 s, clean and with noise at 5 dB SNR) `small` had 0 % and 3.7 % word error rate, `medium` 0.9 % and 2.8 %, but `medium` took 2.5x as long on the CPU (19 s vs 8 s) and is a 1.5 GB download instead of 0.46 GB.
- 2026-12-04: Over music Whisper invents text. Segments with avg_logprob below -0.4 are marked `(unsure)` (measured: real speech -0.10 to -0.18, invented text -0.49 to -0.67); they are never dropped.
- 2026-12-04: The server sends title, description, website and icons (32 and 64 px PNG as data: URIs) in serverInfo, as MCP 2025-11-25 allows. Whether Claude Desktop shows icons for servers from claude_desktop_config.json is unconfirmed (reports say only .mcpb extensions get icons); `docs/icon.png` (512 px) is the master for listings and a future .mcpb.
- 2026-12-04: `watch_video` and `watch_file` pick still frames by scene by default (`scenes=true`), because it shows more of busy videos and fewer images of static ones at the same budget (4-12 by default, so never more images than evenly spaced frames). Method in `frames.py`: grey thumbnails (240 px), normalised for brightness and contrast so fades do not count; a pixel counts as changed above 24 grey levels; moments with under 0.1 % changed pixels are the same. Repeats and blank frames are left out. Over budget the shortest scenes most like a nearby one go first, but no gap of more than two frame slots while there is another choice (a continuous pan otherwise clustered: 31.5 s gap in 60 s), and the opening stays. Measured on self-made clips: a changed line in a dialog 0.12-0.36 %, a moving mouse pointer 0.02-0.05 %. Every frame is decoded up to about 20 s of 1080p30; longer videos decode keyframe packets only (at most 120), because FFmpeg's VP9 decoder ignores `skip_frame` (a 9:38 min 1080p VP9 video took 25 s instead of 1.5 s); a self-made 3 min 1080p VP9 clip now scans in 0.5 s. Fewer than two keyframes per frame wanted, a scan over 3 s or any error: evenly spaced frames. The `bug_report` prompt asks for `scenes=false`, because steps to reproduce need the mouse pointer between screen changes. No new dependency.
- 2026-12-04: Releases go to PyPI from GitHub Actions with trusted publishing (no token anywhere, PEP 740 attestations) and to the official MCP Registry as `io.github.selim163/reel-lens-mcp` (GitHub OIDC login). The registry only accepts the package if its PyPI description contains `mcp-name: io.github.selim163/reel-lens-mcp`, so README.md ends with that line as a hidden HTML comment; never remove it. PyPI can't follow relative links, so the release build points them to the tag on GitHub (`scripts/pypi_readme.py`); the README in the repo keeps relative links.
- 2026-12-04: Bug reports from screen recordings are a prompt (`bug_report`) plus `crop` on `frames_at`, not a new tool and no OCR dependency: the model reads text from the frames itself. Checked on self-made H.264 screen recordings with 12–13 px text: in the full frame scaled to 1024 px the error text was just readable at 1080p and hard to read at 1440p; the crop at native resolution was sharp in both. The essentials are also in the server instructions, for clients without prompt support. GIF recordings stay unsupported: PyAV seeks GIFs wrongly (a frame at 0.5 s came back as the last frame).
- 2026-12-04: Python 3.11 or newer. Python 3.10 reached its end of life in October 2026, and the security fixes in Pillow 13.0.0 (42 advisories) and filelock 4.2.1+ (17) need 3.11, so `uv.lock` pinned the vulnerable versions for 3.10 (`pip-audit`: none left on 3.11, 3.13 and 3.14). CI tests 3.11 and 3.13; the onnxruntime constraint for 3.10 is gone. Older reel-lens releases stay installable on 3.10.
- 2026-12-04: yt-dlp plugins are switched off (`YTDLP_NO_PLUGINS=1` in `download.import_yt_dlp`). Otherwise yt-dlp runs Python code from its config folders and from every folder on `sys.path` inside the server, and a plugin can change what a site returns. `test_yt_dlp_plugins_are_never_loaded` uses a probe plugin and first checks that plain yt-dlp still loads it.
- 2026-12-04: The dependency is `yt-dlp[default]`, not plain `yt-dlp`. YouTube needs a JavaScript runtime (Deno, optional for users, enabled in yt-dlp by default) plus the solver scripts from `yt-dlp-ejs`, and yt-dlp accepts only the exact scripts it pins (SHA3 check), so a separate `yt-dlp-ejs` pin would break with the next yt-dlp. The extra also brings yt-dlp's recommended `requests`, `urllib3`, `certifi`, `brotli`, `websockets`, `mutagen` (GPL-2.0+) and `pycryptodomex`; with certifi installed yt-dlp uses Mozilla's CA bundle instead of the system store. `remote_components` stays off, so yt-dlp never downloads solver code at runtime; Deno runs the scripts without file or network permissions.
- 2026-12-04: Supply chain checks. CI job `security`: zizmor (`--offline`) on the workflows and the Dependabot config, and pip-audit on the Python 3.11 and 3.13 branches of `uv.lock` (skipped on release tags: the lock is not part of the package, and a new advisory must not block a release). Dependabot waits 7 days before proposing a new release (`cooldown`), except for yt-dlp and yt-dlp-ejs, which follow sites that change often; security updates never wait. `.claude/settings.json` only denies (reading GitHub tokens or git credentials, deleting the repo), for Bash and PowerShell; such rules stop the usual command form, not every way to run a program. The pins of zizmor, uv and pip-audit in `ci.yml` are updated by hand.
- 2026-12-05: The first 14 README languages cover the ten most spoken languages worldwide (first- and second-language speakers combined, [Ethnologue 2026](https://www.ethnologue.com/insights/ethnologue200/)) plus the main languages of the ten countries with the most GitHub developers ([Octoverse 2026](https://github.blog/news-insights/octoverse/octoverse-commits-pushes-reach-new-highs-in-2026-as-developers-build-with-agents/), September totals). This added Bengali (`README.bn.md`), Indonesian (`README.id.md`) and Urdu (`README.ur.md`). Native-speaker review is still outstanding, especially for Bengali and Urdu.
- 2026-12-05: To reach 20 languages, keep the original 14 and walk down the country ranking by total GitHub developers, adding the first six missing languages. Octoverse 2026 stops at ten, so use one consistent ranking from [GitHub Innovation Graph, developers.csv](https://github.com/github/innovationgraph/blob/8d31adc0dd85e8580c2e4659a3c5ddc888abdc44/data/developers.csv). Filter to 2026 Q2, exclude the EU aggregate, keep individual economies and sort by developers descending. Use one main written language per economy, counting script variants together. This gives Vietnamese (14), Filipino (16), Turkish (19), Dutch (22), Polish (23) and Italian (24). Country is only a proxy for language preference.
- Each translation gives English precedence. Keep sections, tables, commands and configuration aligned with English (`tests/test_docs.py`). Older translations localize some text blocks. Translations added since the first ten preserve all fenced blocks, including the diagram and dialogue. Keep the leading U+200F marks in Arabic and Urdu blocks that start with Latin text so GitHub displays them right to left.

- 2026-12-05: Claude Desktop extension (`.mcpb`), because Claude Desktop shows icons only for extensions and directory connectors, not for servers from `claude_desktop_config.json`. MCPB manifest 0.4 with server type `uv`: the bundle holds only the manifest, a pyproject that pins `reel-lens-mcp==<version>` from PyPI, a two-line launcher, the icon and the license, and the host runs `uv run --directory ${__dirname} server/main.py`, which installs everything on the first start like `uvx`. Claude Desktop runs that `uv` from PATH and brings none of its own (Windows 11 test), so users install uv first; MCPB has no field to require it (`compatibility.runtimes` knows only `python` and `node`), so the long description and the README say so. So the bundle ships no third-party code (no ffmpeg, mutagen or certifi files and no license duties for them), and every reinstall resolves the dependencies afresh. No `uv.lock` in the bundle, so yt-dlp is as new as the install. Every `REEL_LENS_*` setting is a form field with the same default as `server.json` (an MCPB host leaves `${user_config.x}` in place when there is no default; config.py treats empty values as unset). The `bug_report` prompt is not listed in the manifest (a manifest prompt needs fixed text) but announced with `prompts_generated`. Packed by `scripts/build_mcpb.py` with Python's zipfile, reproducible and uncompressed (`ZIP_STORED`: with deflate, Python 3.14's zlib-ng on Windows gave other bytes than zlib on 3.12/3.13 for the same files); not with `@anthropic-ai/mcpb` 2.1.2 (MIT, published by Anthropic, a year old), because its locked dependency tree has three high advisories (tmp, zod without a fix in zod 3) that would show up as Dependabot alerts here; its official JSON schema, pinned to the commit of v2.1.2, validates the manifest in CI, and the CLI's `validate`, `info` and `pack` gave the same result in a one-off check.
- 2026-12-05: ChatGPT gets reel-lens through a plugin for the ChatGPT desktop app (which includes Codex), written by `uvx reel-lens-mcp@latest setup chatgpt`, not through OpenAI's Secure MCP Tunnel (a Platform tunnel, a runtime key and a running tunnel client, 120 s per request), ngrok (account), Cloudflare quick tunnels or third-party relays. The command writes `~/.codex/plugins/reel-lens` (`.codex-plugin/plugin.json`, `.mcp.json`, icon, marker file) and one entry in the personal marketplace `~/.agents/plugins/marketplace.json`, in the format of `codex-rs/core-plugins`. The plugin's `.mcp.json` raises Codex's limits (10 s to start, 60 s per call) to 120 s and 600 s; the newer root `plugin.json` + `mcp.json` (Agent Plugins schema) has no field for them. `uvx` goes in by full path, links kept (Homebrew and winget link into a folder per uv version). Codex reads only the first marketplace file in the home folder, so setup warns when it would hide another one, writes through a link, backs up the first file once, and `--remove` deletes only what it wrote. The plugin version is the package version; Codex refreshes its installed copy when that changes. `watch_video` is `readOnlyHint` like the other tools, because Codex asks before every call of a tool that is open-world and not read-only. Local plugins run only in chats on the computer (Codex, local Work), not in Chat, on the web or on the phone; the tunnel way for those is deferred by the maintainer. `@latest` in the docs, because an older reel-lens in uv's cache doesn't know `setup` and would start the server instead.
- 2026-12-07: Dependency floors are the oldest versions the whole test suite passes with, checked by installing exactly those (`uv sync --resolution lowest-direct --python 3.11`; on 3.13 numpy 1.24.0 and Pillow 10.0.0 have no wheels). So `imageio-ffmpeg>=0.6` (0.5 ships ffmpeg 4.2.2, which has no `-display_rotation`, and the phone rotation tests fail), `pydantic>=2.12` as a direct dependency (server.py imports it; mcp 2.3 requires the same) and `yt-dlp[default]>=2026.7.4`: earlier releases have CVE-2026-50023 (a crafted file extension makes yt-dlp write shortcut files), which sits on the download path itself, and 2026.7.4 is the first release without a known advisory. The dev extra adds hypothesis and coverage (branch coverage, `fail_under = 93` with `precision = 2`, so 92.51 % does not round up to a pass). mutmut follows in its own change once 3.10 is past the 7-day wait (2026-12-09), the version the planned weekly run was measured with. Votes: builder, coordinator and an independent reviewer, 3 of 3 yes; the reviewer's conditions (precision, the yt-dlp advisory, this wording) are in.
- 2026-12-07: Every start command asks uv for Python 3.13: `uvx --python=3.13 reel-lens-mcp` in the READMEs and `docs/clients.md`, the ChatGPT plugin's `.mcp.json`, `runtimeArguments` in `server.json`, and `requires-python = "==3.13.*"` in the extension's pyproject (one constant, `reel_lens.PYTHON`). Votes: coordinator, builder and an independent reviewer, 3:0. Reason: without a pin uv takes the newest Python it can find or download, which was 3.15, and onnxruntime (needed by faster-whisper) has no wheels for it, so every fresh install stopped with "No solution found"; `>=3.11,<3.15` was rejected because it picks 3.14, which has no onnxruntime for Intel Macs and macOS 13, and an upper bound in the package's own `requires-python` does not change what `uvx` picks. It is written as one word, because Gemini CLI and Qwen Code turn a lone `3.13` into a number (`3.20` would become `3.2`). Windows on ARM still needs x64 Python (`ctranslate2` has no win_arm64 wheels). Macs with Apple silicon need macOS 14 (older ones would build PyAV from source), and Intel Macs need Xcode's command line tools, Rust and OpenSSL, because cryptography (through mcp and pyjwt) has shipped no Intel Mac wheels since 49.0.0; pinning 48.0.1 was rejected (three advisories, never fixed for Intel), so nothing in `pyproject.toml` changes. Intel Macs on macOS 12 need 3.12. The READMEs and `docs/clients.md` say all this in the same words. When the weekly `python-support` check reports new wheels, raise the pin.

## Status

### 2026-12-04, Windows acceptance

- Test suite on Windows 11 with Python 3.14 (uv-managed venv): green (only the integration test is skipped without espeak-ng).
- Real links: Instagram Reel, TikTok, YouTube video and X video downloaded, merged (video and audio in one MP4, also with the imageio-ffmpeg binary alone), frames and transcripts checked. A Reddit video asked for a login and was not tested further.
- Registered in Claude Code (`claude mcp list`: connected) and in Claude Desktop; both commands were started with a real MCP stdio client and answered tool calls. A call from inside the Claude apps themselves is not yet tested.
- Found and fixed five problems (see Decisions), each with a regression test that fails without the fix.

Open:

- YouTube with Deno: on Windows, Deno 2.9.8 without yt-dlp-ejs gave "n challenge solving failed"; `yt-dlp[default]` now brings yt-dlp-ejs. Re-test on Windows after the merge.
- TikTok: yt-dlp warns that no impersonation target is available (curl_cffi not installed). Downloads worked anyway.

### 2026-12-04, publication

- Public repo created, first commit pushed; CI green on all five jobs (Windows and Linux with Python 3.10 and 3.13, real Whisper transcription).
- The README install command (`uvx --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp`) was started from the public repo with an MCP client and answered a tool call.
- Added AGENTS.md, an AI section in CONTRIBUTING.md and a pull request template.
- README translated into nine more languages with a language bar in every README; `tests/test_docs.py` checks them.
- Banner `docs/banner.jpg` (1280x640, made by the maintainer with an image AI) at the top of both READMEs; the same file is the GitHub social preview, which only the maintainer can upload (Settings > General > Social preview).

### 2026-12-04, review fixes

- README in all languages available at the time: honest privacy wording (processing is local, the AI client sends frames, transcript and metadata to its provider), prompt-injection wording without a guarantee, new sections "Privacy and limitations", "Install with your AI assistant" (one English prompt, byte-identical in every language, checked by `tests/test_docs.py`) and "Support"; translation fixes from an external review. The example "translate into <language>" stays localized on purpose.
- `.github/FUNDING.yml` points to GitHub Sponsors; the Sponsors profile was not live yet.
- More topics on GitHub (15 in total).

### 2026-12-04, PyPI and MCP Registry

- Version 0.1.0 released from tag `v0.1.0`: on PyPI as `reel-lens-mcp` (wheel and sdist with attestations from `release.yml`, environment `pypi`), as a GitHub release, and in the official MCP Registry as `io.github.selim163/reel-lens-mcp` (status active).
- `uvx reel-lens-mcp`, `uvx --refresh reel-lens-mcp` and `uvx --isolated --refresh reel-lens-mcp` started 0.1.0 straight from PyPI on Linux, listed the three tools and returned two frames of a self-made clip over MCP stdio. Not yet tried from PyPI on Windows or inside the Claude apps.
- Version 0.2.0 released from tag `v0.2.0` (PyPI serves it), because 0.1.0 was tagged before `crop` and the `bug_report` prompt (#7) were merged and the README describes them.
- Version 0.3.0 released from tag `v0.3.0`, because the README describes `scenes` (#9) and 0.2.0 doesn't have it.
- The README install commands in every language use `uvx reel-lens-mcp`; a PyPI badge was added. `main` also requires the `package` check, and the `pypi` environment only accepts tags `v*`.
- `uv.lock` kept onnxruntime below 1.24 on Python 3.10 (1.24.1 to 1.24.3 have no cp310 wheels) until 3.10 was dropped; `tests/test_lock.py` checks wheel-only packages against the oldest Python of their range.

### 2026-12-04, bug reports from screen recordings

- `frames_at` takes `crop` ([left, top, right, bottom] fractions); the cropped part keeps its full resolution up to `REEL_LENS_FRAME_MAX_SIDE`.
- MCP prompt `bug_report(path?, expected?)`: summary, environment, steps to reproduce with times, expected and actual behaviour, error messages verbatim, notes; private data replaced with `[redacted]`. Without a path it asks for one, so a path with spaces can also be given in a normal message.
- Tested: offline tests incl. a real stdio client; self-made 1080p and 1440p recordings driven through the prompt, `watch_file` and `frames_at` with crop over stdio (also by an independent review, PR #7). Not yet tested: the prompt inside Claude Code and Claude Desktop themselves, and whether the model really redacts and zooms in there.

### 2026-12-04, scene selection

- Still frames are picked by scene (see Decisions). 27 new offline tests on self-made clips (static, cut back to the same shot, dialog box and a changed line in it, moving pointer, fade from black, slow fade-in, budget and opening, which scenes the budget keeps, continuous pan and long-video coverage, VP9 keyframe decoding, keyframe path, time budget, start offset, fallbacks); all 20 deliberate code mutations tried by the builder were caught by them. The independent review tried 14 more and 4 secondary heuristics were not caught (the "far" rule, time neighbours counted as near, the keyframe step size, merging weight into a far scene).
- Frame labels show tenths of a second when whole seconds would repeat ("0:00.1, 0:00.3" instead of "0:00, 0:00"), and one frame reads "1 still frame follows".
- Review round 1 (Windows with real videos, and code): screen recording clearly better (error dialog caught, 4 frames instead of 8), Instagram Reel equal, 9:38 min YouTube VP9 video 13-17x slower and frames clustered. Fixed in round 2.
- Review round 2: PASS on Windows with real videos (the 9:38 min YouTube VP9 video scans in 1.6 s and is covered from start to end, screen recording shows all 4 states, Instagram Reel equal, `scenes=false` gives the same moments as before) and PASS in an independent code review (tests with PyAV 19.0.2, 17.1.0 and 14.0.0, a real MCP run with a clean wheel, every measured gap within the limit). Merged as #9.
- Not tested: scene selection inside Claude Code and Claude Desktop themselves.

Open (not blocking, from the reviews):

- Dark cards with only text (subscribe banners, end cards) are not caught by the blank-frame rule: 3 of 12 frames of the YouTube video were such cards.
- Repeats are removed regardless of time and compared in normalised grey, so two moments that differ only in colour count as the same; the gap rule only applies in the budget step, so this can leave a gap (60 s self-made clip, 8 frames: nothing after 32 s). Applying the gap rule to repeats too would cost no extra frames.
- Reels longer than about 20 s take the keyframe path; with keyframes every 2 s or more that falls back to evenly spaced frames, so the gain there is small. The clear wins are static and slow videos and screen recordings.

### 2026-12-04, privacy check

- Every file in the whole history, all branches and tags, the images (no EXIF, XMP or text chunks), the PyPI packages 0.1.0 and 0.2.0 and the registry entries were checked for personal data (e-mail addresses, real local paths, machine names, tokens, cookies): none in the repo files. Pull request texts no longer name a machine.

### 2026-12-05, Claude Desktop extension

- `extension/` and `reel-lens.mcpb` (see Decisions). 17 offline tests (`tests/test_extension.py`): manifest, version pin, launcher, icon, tools against the server, every setting a form field whose default gives the default settings, number limits equal to what the server accepts, reproducible archive, tampered archives rejected.
- Checked in the cloud: manifest valid against the official MCPB 0.4 schema and with the official CLI 2.1.2 (`validate`, `info`, `unpack`; its own `pack` gives the same files byte for byte); the packed extension, unpacked into a folder with spaces and umlauts and started from another folder like Claude Desktop does, installed reel-lens 0.3.0 from PyPI with a cold uv cache and answered over MCP stdio with the three tools and `bug_report`.
- Windows 11 PC, Claude Desktop (interim): the icon shows in the install dialog and in the connectors menu; the extension starts in 2.8 s; Claude Desktop starts the `uv.exe` from PATH (no own uv); `.venv` and `uv.lock` land in the extension folder under `%LOCALAPPDATA%`; Claude Desktop starts the extension twice in parallel (uv locks the environment). README and manifest now say that uv is needed, with a Linux one-liner next to Windows and macOS.
- Not yet tested: the settings form and whether its values reach the server, tool calls from the chat, macOS (apps started from the Dock may not see `~/.local/bin`).
- The README links to `releases/latest/download/reel-lens.mcpb`; it resolves since release 0.4.0.

### 2026-12-05, release 0.4.0

- Released from tag `v0.4.0` (#23): the Claude Desktop extension (#19), `reel-lens-mcp setup chatgpt` (#21) and the guide for other MCP apps (#20). `release.yml` passed every job: PyPI with attestations for wheel and sdist, the GitHub release with `reel-lens.mcpb` attached, the MCP Registry entry 0.4.0 (latest).
- Checked in the cloud after the release: `releases/latest/download/reel-lens.mcpb` redirects to the v0.4.0 file; that file, started like Claude Desktop does with a cold uv cache (`scripts/check_mcpb.py` without `--wheel`), installed reel-lens 0.4.0 from PyPI and listed the three tools and `bug_report`; `uvx reel-lens-mcp==0.4.0 setup chatgpt --dry-run` printed its plan and wrote nothing.
- Not yet tested: installing the released extension in Claude Desktop itself, and `setup chatgpt` in the ChatGPT desktop app.

Fixed since (merged 2026-12-07, not yet released):

- `models.py` retried an HTTP 429 from Hugging Face right away, 12 times in under 2 s, then gave up (seen in the CI `whisper` job). Since #27 and #39 it waits on 408, 429 and 5xx: as long as `Retry-After` (seconds or an HTTP date) or the `RateLimit` header asks, at least 1, 2, 4 … s (own pauses at most 30 s), and at most 60 s in total per model, so download, frames and transcript fit in Claude Desktop's 180 s tool-call limit. A longer wait ends the download at once and `watch_video`/`watch_file` return the frames with a note on when to try again; 401, 403 and 404 give a clear message at once. Measured in the review over MCP stdio with a local fake hub: a 200 s rate limit gave frames and the note after 0.2 s, the longest wait was 59.5 s; the tests pass in UTC, Berlin, Tokyo and New York time.

### 2026-12-05, ChatGPT desktop app setup

- `reel-lens-mcp setup chatgpt` (#21, in 0.4.0) and its guide in `docs/clients.md` (#25). 26 offline tests in `tests/test_installer.py` (fresh setup, other entries and unknown keys kept, refresh, broken or foreign files left alone, dry run, remove, links, first backup kept, hidden marketplaces, full uvx path, stdout empty, CLI hand-over, read-only tools); `tests/test_clients.py` runs every documented setup line through the real parser with `--dry-run`. 18 builder mutations and 23 + 11 review mutations: all relevant ones caught after three review rounds.
- Checked against the Codex source and OpenAI's plugin docs (marketplace and manifest format, `.mcp.json` fields, home folder lookup, approval rule); `uvx reel-lens-mcp@latest setup chatgpt` from PyPI 0.4.0 on Linux with a cold uv cache: setup, `--remove` and `--dry-run` exit 0, nothing on stdout.
- On 2026-12-07 an already connected Codex desktop chat on Windows called `watch_file` and `frames_at` on a new silent local clip. The returned crops showed the correct error code at 2.00 and 2.90 seconds only. See PR #35 for the calls. This did not test installation, the ChatGPT interface, raised limits, links, transcription or the Remote tab.
- 2026-12-07: "Install in one command" in all 20 READMEs shows `uvx reel-lens-mcp@latest setup chatgpt` in its own code block, with the steps in the app (restart, Plugins → Personal, plus button) and a link to the ChatGPT section of `docs/clients.md` (#41). "Privacy and limitations" has an "Untrusted content" item that names text shown in the still frames too (#38); it replaces the paragraph above the section that named only captions and speech. Still not tested in the ChatGPT desktop app itself.

### 2026-12-05, README first impression

- The top of every README now leads with what people get, in this order: banner, language bar, title naming Claude and other AI assistants, a two-line slogan, the place for the demo GIF, the example dialogue, "What you can do with it" (build what a video shows, screen recording to bug report, the useful part of a reel), "Install in one command" (`claude mcp add`, the Claude Desktop extension, both needing uv, and a link to `docs/clients.md`) and "Works with" (the former "Supported sites" plus the AI apps: tested in Claude Code and Claude Desktop, about 20 more set up from vendor docs only). The rest of the README is unchanged.
- All 19 translations got the same sections, written by Claude; native-speaker review is still outstanding. Newer translations link `#quick-start` through an `<a name="quick-start"></a>` alias, older ones through their own heading. Arabic and Urdu paragraphs that start with Latin text got a leading U+200F.

### 2026-12-07, pull requests #27 to #39

- Merged one by one after an independent review: tests run with the code before and after each change (every new regression test fails with the old code), code mutations, self-made clips and real MCP stdio calls; CI green on every merged head. Not yet released: PyPI still has 0.4.0.
- #27, #39: the Whisper download waits when Hugging Face says "not now" (see release 0.4.0 above).
- #30: `watch_video` checks `frames` and `language` before it downloads anything.
- #31: phone videos with a display rotation of 90, 180 or 270 degrees are turned upright before `crop` and scaling. This needs PyAV 14.1 or newer (`VideoFrame.rotation`); with PyAV 14.0, which `av>=14` still allows, frames stay as stored.
- #32: a finished transcript is returned even if its cache file can't be written; the cache file is written to a temporary file first and then moved into place.
- #33: `frames_at` and scene frames show the frame that is on screen at the requested time, not one from after a cut; scene times are no longer rounded down.
- #34: download errors tell a rate limit (HTTP 429, "too many requests") apart from a login wall; the README troubleshooting says to wait on a rate limit and to use cookies only when the site asks for a login.
- #36: unreadable files and frames that fail to decode raise `ToolError` with what to try (check that the file plays, re-export as MP4).
- #37: frame labels use as many decimals as it takes to tell close frames apart, not only tenths.
- #38: tool results with images tell the model to treat the frames as untrusted video content and not to follow instructions shown in them.
- #29, #35, #28: the prompt collection, the Codex check above with its issue form and README sentence, and the CSV demo in the Tools section (see Layout).

### 2026-12-07, follow-ups #41 to #46

- Merged one by one after an independent review, each with green CI on its final head; not yet released (PyPI still has 0.4.0). The two open points of the entry above are done by #42 and #43.
- #42: `av>=14.1`, so phone videos are always turned upright (#31; PyAV 14.0 has no `VideoFrame.rotation`). `uv.lock` only records the new floor: re-locking with uv 0.13.10 and 0.13.13 gives the same file, no package version changed.
- #43: a test clip with frames at uneven times and a cut on a non-keyframe. It catches look-ahead mutations that #33's tests missed (`>= wanted` with or without a small margin).
- #44: `frames_at` takes times up to the end of the clip, not 50 ms before it, so the last frame (often a final message or error) can be shown. Measured on ten self-made clips whose last frame alone is blue (MP4 with H.264 and B-frames, fragmented MP4, MPEG-4, MOV, MKV without cues, WebM VP8 and VP9, AVI, 3GP, audio 1 s longer than the video): before, 9 of 10 never showed it; now all 10 do, one image per call, also with PyAV 14.1.
- #45: the transcript cache key adds the modification time in nanoseconds and the first and last 64 KiB of the file, so a file re-saved at the same size gets a new transcript. Transcripts cached by earlier versions are made once more.
- #46: `watch_video` checks the download folder before it fetches anything and explains a missing, blocked or read-only folder (the folder, the OS error, what to do); yt-dlp's own write errors get the same advice. Measured over MCP stdio with a local test server: before, a file in place of the folder gave "Error executing tool watch_video" with no reason, and a read-only folder fetched the page twice before failing.
- #41: see the ChatGPT desktop app entry above; a test now ties the README's setup command to the one in `docs/clients.md`.

### 2026-12-07, dependency floors (#54)

- Floors raised as in Decisions (`imageio-ffmpeg>=0.6`, `pydantic>=2.12` direct, `yt-dlp[default]>=2026.7.4`), hypothesis and coverage in the dev extra, coverage settings, the Tooling section. `uv.lock` only gains coverage, hypothesis and sortedcontainers; no locked version changed.
- Measured on Linux: with the oldest allowed versions (`uv sync --resolution lowest-direct --python 3.11 --extra dev`) 548 passed, 3 skipped; the same run on the previous `main` failed 3 rotation tests. Locked versions on 3.13: 549 passed. Branch coverage 93.49 %.
- Not tested: Windows and macOS with the oldest versions, real transcription with faster-whisper 1.1.0. Coverage is not run in CI yet, and the CI test jobs install the newest dev tools with pip rather than from the lock.
- Next: mutmut (`>=3.10`, with its settings) after 2026-12-09; a separate change checks Intel Macs and macOS 13, where cryptography and PyAV are reported to build from source.

### 2026-12-07, Python 3.13 for every start command (#47)

- Found: on a computer without a suitable Python, `uvx reel-lens-mcp` and the Claude Desktop extension downloaded Python 3.15 and stopped with "No solution found" (onnxruntime has no cp315 wheels); with only Python 3.10 installed, `uvx` quietly installed 0.3.0. Reproduced first: the new CI job `fresh-install` and the extension job with uv-managed Python only were red on all six checks before the fix.
- Fixed as in Decisions: the READMEs (all 20 languages, plus a troubleshooting entry for "No solution found" and what Macs need in Quick start), `docs/clients.md` (every snippet, the one-word form for Gemini CLI, Qwen Code, Jan and Kiro, notes for Windows on ARM and macOS 12), `setup chatgpt`, `server.json` and the extension. `tests/test_python.py`, `tests/test_clients.py`, `tests/test_installer.py` and `tests/test_extension.py` fail if a start command loses the pin.
- CI on the pull request: `fresh-install` starts the documented command from the built wheel with uv-managed Python only and gets still frames from `watch_file` and `frames_at` on Linux, Windows, Windows 11 on ARM (x64 Python), macOS 15 on Apple silicon and macOS 15 on Intel (onnxruntime 1.23.2, the last with Intel Mac wheels); the extension starts with Python 3.13 on Linux and Windows. The check forbids source builds (`UV_NO_BUILD`), because the runners have compilers that most users lack; only the Intel Mac job may build cryptography, and its log says so. The weekly `python-support` workflow tells wheels from source builds and fails when either changes for any Python from 3.11 to 3.16, so the pin gets raised in time.
- Not yet released: the commands in the READMEs and `docs/clients.md` work with 0.4.0 from PyPI right away, but 0.4.0's `setup chatgpt` and its extension still start without the pin, and the registry's `runtimeArguments` arrive with the next release. Not tested: Macs with Apple silicon before macOS 14 and Intel Macs on macOS 12 (packages resolved only), an Intel Mac without Rust, transcripts on Windows on ARM, the uv that Claude Desktop itself runs, how registry clients use `runtimeArguments`, and Gemini CLI, Qwen Code, Jan and Kiro themselves (checked against their argument parsers' source only).

### 2026-12-07, pull requests #48 and #50 to #52

- Merged one by one after an independent review (every new regression test fails with the old code, code mutations, self-made clips, MCP stdio calls), each with all 31 checks green on its final head; not yet released (PyPI still has 0.4.0).
- #52: transcripts stay on the video clock when the audio starts late or has gaps: `load_audio` pads gaps over 2 ms with silence, at most 20 minutes in total, and a larger jump gives "Audio timestamp gaps are too large" while the frames still arrive. Measured on self-made files: a sound 1 s after a 1 s audio gap came at 1.997 s before and at 3.000 s now; 14 files without offset or gap give the same samples as before. Cached transcripts use the prefix `timeline2-`, so they are made once more.
- #48: links with a broken host, an invalid or zero port, an unclosed IPv6 bracket, whitespace or a line break are rejected before yt-dlp starts, with a message that doesn't repeat the link. Before, `http://local\nhost/clip` reached `localhost:80`.
- #50: a crop of exactly 5 % of the width or height is accepted (floating-point rounding rejected some); the minimum stays 5 %.
- #51: when a video track gives no frame at all, `frames_at` raises a clear `ToolError` and `watch_video`/`watch_file` say so in the report (or raise it when there is no caption or transcript either), instead of claiming the file has no video track. Whisper's "unsure" warning only says "Rely on the frames" when frames came back.
- Not tested: real speech through Whisper with delayed audio (the samples Whisper gets were checked, and the CI `whisper` job passed), macOS beyond the CI start check, calls from inside the Claude apps.
- Open: #53 (reuse the decoder for nearby `frames_at` times) is in its second review round.

### 2026-12-07, sponsor button

- The maintainer's GitHub Sponsors profile is live (https://github.com/sponsors/selim163). `.github/FUNDING.yml` (`github: selim163`, unchanged since 2026-12-04; GitHub's docs accept one name or a list) already pointed to it, but the repository page showed no Sponsor button until the maintainer turned on Settings > General > Features > Sponsorships. The REST API has no field for that setting; GraphQL has it as `hasSponsorshipsEnabled` (GraphQL changelog, 2024-02-07).
- Checked on the public repository page while logged out: its page data had `showSponsorButton: false` before the switch and `true` after it.
- Not tested: the sponsor dialog itself and the button's look for signed-in visitors.

### 2026-12-08, CI safety net (W1-c, #61)

- `ci.yml` runs on pull requests, pushes to `main`, by hand and from `release.yml`; a new commit cancels the pull request's older run, pushes to `main` are never cancelled. Job `test`: Linux, Windows, macOS 26 (Apple silicon) and macOS 15 (Intel) with Python 3.11 to 3.14 (Intel Macs up to 3.13: onnxruntime has no Intel Mac wheels for 3.14), branch coverage against `fail_under = 93`, 3.11 in UTC and the others in Berlin time. uv 0.13.13 installs the newest versions, as users get them; a source build fails the job, except cryptography on Intel Macs. Job `lowest` installs the oldest versions `pyproject.toml` allows on Linux, Windows and macOS. `whisper` keeps the tiny model in the Actions cache. `extension` also runs on macOS 26 and starts the extension as a Mac app from the Dock would (`check_mcpb.py --like-macos-app`: launchd's PATH, uv only from Homebrew's folders, started in `/`, spaces and umlauts in the folder name).
- `nightly.yml` (daily at 03:43 UTC and by hand) runs the tests with the newest versions and yt-dlp's newest upload on PyPI (usually a nightly build), in Tokyo time, on the four systems with Python 3.13 and 3.14, plus real transcription in job `whisper-newest`. It opens no issues.
- Measured in CI (first run, 53 checks green): coverage 93.61 % on every system; the time zone step showed +0000 for UTC and +0100 for Berlin, also on Windows (`tzutil`); only the Intel Mac built a package (cryptography 51.0.1); `lowest` installed exactly the floors (numpy 1.24.0, Pillow 10.0.0, av 14.1.0, yt-dlp 2026.7.4, faster-whisper 1.1.0, mcp 2.3.0); the macOS extension check started `/opt/homebrew/bin/uv` in `/`; `whisper` saved the model to the cache. Locally on Linux: `ci_install.py --yt-dlp-nightly` installed 2026.12.7.232651.dev0 and the suite passed in Tokyo time.
- `tests/test_ci.py` and `tests/test_check_mcpb.py` (35 tests) hold the workflows and scripts in place: required check names and that no other workflow reuses them, the matrix, triggers and cancelling, no swallowed failures, one uv pin, coverage, build rules, time zones, the floors, the cache and the Mac app start. After the first review round all 73 mutations tried on the workflows and scripts are caught (the review's own and the builder's).
- The required checks are unchanged. Making the new ones required (macOS, Python 3.12 and 3.14, `lowest`, `extension` on macOS) waits for the maintainer's OK after green runs.
- Not tested: the nightly run (it can only start once merged), a cache hit (the first run on `main` fills the cache), Windows and macOS outside CI, a real Mac app start (simulated on Linux and in CI).
- Open: AGENTS.md and CONTRIBUTING.md still name only Linux and Windows with 3.11 and 3.13. `uv.lock` can't be installed on Intel Macs (onnxruntime 1.32.0 has no Intel Mac wheel), so the CI test jobs resolve afresh instead of using the lock, and `extension` skips Intel Macs.

## Releasing

Only with the maintainer's explicit OK, because a version on PyPI can never be replaced.

1. Raise the version in `pyproject.toml`, `src/reel_lens/__init__.py`, `server.json` (twice), `extension/manifest.json` and `extension/pyproject.toml` (twice: version and pin); `tests/test_release.py` checks they agree. Run `uv lock`, because `uv.lock` records the project's own version. Merge that through a pull request.
2. Tag the merged commit on `main` as `vX.Y.Z` and push the tag.
3. `release.yml` runs all of CI (tests, Whisper, package build and checks, the extension), uploads the `dist` files to PyPI, creates the GitHub release with `reel-lens.mcpb` attached (the README links to `releases/latest/download/reel-lens.mcpb`) and publishes `server.json` to the MCP Registry.

If a step fails after the PyPI upload, re-run only the failed job. If the package itself is broken, release the next patch version.

Dependabot doesn't follow `MCP_PUBLISHER_VERSION` in `release.yml`; update it by hand (the cosign check uses the same tag).

One-time setup (done by the maintainer on pypi.org): trusted publisher for project `reel-lens-mcp`, owner `selim163`, repository `reel-lens-mcp`, workflow `release.yml`, environment `pypi`.

## After the first release (for reach)

- Done 2026-12-04: GitHub description, topics (mcp, mcp-server, claude, tiktok, instagram, youtube, whisper, yt-dlp), `main` protected (PR + all five CI checks, admins included), private vulnerability reporting on
- Reserve the top of every README for the real Streaks/TikTok demo; its place is marked with `<!-- Reserved for the real Streaks/TikTok demo. -->` in every README, replace that comment in all 20 files at once. The CSV example (docs/demo.gif) belongs in the Tools section after the bug report example. All 20 READMEs have translated alt text and a visible caption explaining that the question and answer are staged. The still and close-up came from watch_file and frames_at on a self-made silent clip.
- Done 2026-12-04: PyPI with trusted publishing (`uvx reel-lens-mcp`), README commands updated, official MCP Registry entry
- List the server on MCP directories (mcp.so, glama.ai, Smithery); many read the official registry on their own. Glama already lists `selim163/reel-lens-mcp` from GitHub on its own (checked 2026-12-05). Every submission, account or claim only with the maintainer's explicit OK
- Done 2026-12-05: one-click Claude Desktop extension (.mcpb), attached to every release since 0.4.0
