![reel-lens: a glowing lens turns a video into still frames, audio and a timestamped transcript. Let Claude watch any video: TikTok, Instagram, YouTube, X and local files, free and on your PC.](docs/banner.jpg)

🌐 **English** · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 — let Claude and other AI assistants watch videos

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Paste a video link. Your AI assistant watches it and gets to work.**
Turn TikToks, Instagram Reels, YouTube videos and screen recordings into code, bug reports, recipes and notes. Free and open source, no API keys: download, still frames and transcript run on your own computer.

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
You:    Watch this reel and build me exactly the app it shows: https://www.instagram.com/reel/...
Claude: [watch_video] The reel shows a habit tracker with a weekly grid and a streak counter.
        At 0:12 a habit is added, at 0:27 dark mode turns on. Here is the app: ...
```

*An example to show how it works, not a recorded chat.*

## What you can do with it

- 🛠️ **Build what a video shows:** paste an app demo or a coding tutorial and ask *"Watch this and build me the same app."* Claude sees what happens on screen and can zoom in on code.
- 🐞 **Turn a screen recording into a bug report:** steps to reproduce with timestamps, and the error messages it can read, word for word.
- 🍳 **Get the useful part out of a reel:** a recipe with amounts, a workout plan, a summary, a translation or a fact check.

[Copy a prompt for your own video](docs/examples.md)

reel-lens is a local [MCP](https://modelcontextprotocol.io) server that gives Claude what it needs to understand a video:

- 📝 **What is said:** a timestamped transcript, made on your machine with [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **What is shown:** one still frame per scene across the whole video, plus any moment you ask for
- 🏷️ **The context:** creator, caption, date, views and likes

## Install in one command

With [uv](https://docs.astral.sh/uv/getting-started/installation/) on your computer, this command adds reel-lens to Claude Code:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop (needs uv too): download the [extension](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) and double-click it ([details](#quick-start)). Not on Intel Macs: see [which computers work](docs/clients.md#which-computers-work).

ChatGPT desktop app (needs uv too): run this command, then restart the app and add reel-lens with the plus button under Plugins → Personal:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

After that, reel-lens should work in Codex chats and, on a paid ChatGPT plan, in Work chats that run on your computer. We have not tested this command in the app yet ([details](docs/clients.md#chatgpt-desktop-app-and-codex)).

Cursor, now called Grok Build (needs uv too): click the button, then confirm the installation in Cursor ([details](docs/clients.md#cursor)).

[![Install in Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

VS Code gets no button here: its install link can't set the longer time limit per tool call that reel-lens needs in Copilot, so follow the [Copilot steps](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli). For other apps, follow the [setup guide](docs/clients.md).

## Works with

**Tested** on 4 December 2026 with an early version (Windows 11): TikTok, Instagram Reels, YouTube and X, each with download, still frames and transcript. Sites change often, so a link can fail today.

**Through yt-dlp, not tested by us:** Facebook, Reddit, Vimeo, Twitch clips, Bilibili and [every other site yt-dlp supports](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Some posts can only be seen when logged in (in our test a Reddit video); see [Troubleshooting](#troubleshooting).

Video and sound files on your computer work too (mp4, mov, mkv, webm, avi, ts, wmv, gif, mp3, m4a, ogg, opus, wav, flac and more).

**AI apps:** tested in Claude Code and Claude Desktop (Windows 11). Apps that can start a local (stdio) MCP server can start reel-lens. For the still frames, the app must also pass images to a model that can see them. The [setup guide](docs/clients.md) covers about 30 apps, including the ChatGPT desktop app (Codex), Cursor, GitHub Copilot in VS Code, Gemini CLI, Windsurf, Zed and LM Studio. In an already connected Codex desktop chat on Windows, we read an error message at 0:02 in a local video using a crop from `frames_at`. The other setups follow vendor documentation and remain untested.

## Quick start

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`, Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`). ffmpeg ships with reel-lens.

On a Mac with Apple silicon you need macOS 14 or newer. On an Intel Mac, first run `xcode-select --install` and `brew install openssl@3 rust`: uv then builds one package (cryptography) from source, which takes a few minutes on the first start. Our automatic tests start reel-lens on macOS and get still frames; transcripts and Claude Desktop on a Mac are not tested yet.

Optional, for YouTube: [Deno](https://deno.com) (Windows: `winget install DenoLand.Deno`, macOS: `brew install deno`) or Node.js 22 or newer. yt-dlp uses it to solve YouTube's JavaScript challenges. Without it YouTube still works, but with fewer video formats, and yt-dlp expects that to get worse. Other sites don't need it.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Claude Desktop as an extension**: install uv first (see above, Claude Desktop starts reel-lens with it), then download [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) and double-click it or drag it into the Claude Desktop window (or Settings → Desktop app → Manage next to Extensions → Advanced settings → Install Extension…; in older versions Settings → Extensions). Claude Desktop shows reel-lens with its icon and asks before it installs; the settings from [Configuration](#configuration) become a form. The extension keeps yt-dlp current by itself: at most every 6 hours (an hour after a check that failed) it asks PyPI in the background for a newer yt-dlp that has been out for at least a day, and switches to it the next time Claude Desktop starts. Use either the extension or the config file below, not both, or every tool shows up twice. The extension doesn't work on Intel Macs: it installs the newest speech recognition packages, which have no builds for them (found by resolving the packages, not tested on an Intel Mac). Use the config file there, as described in [which computers work](docs/clients.md#which-computers-work).

**Claude Desktop with the config file**: add this to `claude_desktop_config.json` (Settings → Developer → Edit Config; if you have no Developer tab, the setup guide says where the file is) and restart Claude Desktop:

```json
{
  "mcpServers": {
    "reel-lens": {
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"]
    }
  }
}
```

If Claude Desktop can't find `uvx`, write its full path instead (Windows: `C:\\Users\\<you>\\.local\\bin\\uvx.exe`).

The same JSON works in Cursor, Windsurf and many other MCP clients. GitHub Copilot in VS Code needs another file and a longer time limit per tool call: see the [setup guide](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli). The first start takes a minute while uv installs everything. The first transcript downloads the Whisper model once (`small`: about 480 MB); if the connection stalls, the download resumes where it stopped.

> reel-lens is a local (stdio) server: it runs on your computer, started by a desktop app or a CLI there. The Claude mobile app and claude.ai in the browser can't start it by themselves, and we have not tried it from them.

## Install with your AI assistant

Prefer not to type commands? Paste this prompt into Claude Code or another coding agent. It checks uv, sets up reel-lens, asks before it changes anything outside the setup and tells you at the end whether everything works.

```md
Install the reel-lens MCP server for me: https://github.com/selim163/reel-lens-mcp
It lets you watch videos from links or local files: still frames plus a local Whisper transcript.

Work step by step and tell me in plain words what you are doing:
1. Check my operating system and whether uv is installed (`uv --version`). If it is missing, show me the
   official install command for my system (Windows: `winget install astral-sh.uv`, macOS:
   `brew install uv`, otherwise https://docs.astral.sh/uv/getting-started/installation/) and run it
   only after I say yes.
2. If you are Claude Code, run:
   claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
   Then run `claude mcp list` and confirm that reel-lens is connected. Tell me that the tools appear
   in new sessions.
3. If I use Claude Desktop instead: find claude_desktop_config.json (Claude Desktop: Settings ->
   Developer -> Edit Config), make a backup copy, show me the exact change as a diff and change the
   file only after I say yes. If Claude Desktop cannot find a plain "uvx", use its full path.
   Then tell me to restart Claude Desktop.
4. Never ask me for passwords, tokens or cookies. Change nothing outside this setup without asking.
5. At the end, tell me whether everything works and give me one example to try, like
   "Summarize this video: <link>".
```

## Tools

| Tool | What it does |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | Fetch a link and return metadata, caption, transcript and still frames; `number` picks another video when the link has several |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | The same for a video or sound file on your computer, e.g. a screen recording or a voice message; `transcript_from` brings the rest of a long transcript |
| `frames_at(path, seconds?, crop?, between?)` | Still frames at exact moments, to look closer at something; `crop` zooms into part of the picture, e.g. to read a small error message; `between` shows a whole part as up to 64 small pictures on one sheet, to find a moment you can't name |

Ideas for prompts:

- *"Watch this reel and build me exactly the app it shows."*
- *"Summarize this TikTok and list every product shown."*
- *"Is the claim in this reel true? Check the transcript."*
- *"Translate what is said in this video into English."*
- *"Write down the recipe from this Short with amounts."*
- *"Show me the moment at 0:42 again, what does the screen say?"*

**Quick look without transcript:** for screen recordings or clips without speech, ask for a few frames and no transcript, for example *"Look at C:\Videos\bug.mp4 with 6 frames and no transcript."* It answers in seconds because Whisper does not run.

**Only the words:** for talks, podcasts and interviews, ask for the transcript without frames. reel-lens then downloads only the sound where the site offers it separately.

**When a site refuses a part:** if only the sound or only the picture arrives, reel-lens works with that part and, where the site has them, adds its subtitles or small preview images. The answer is then marked as a partial result and says what is missing.

**When a video already has subtitles:** from 10 minutes on, reel-lens compares them with the sound in a few places and takes them as the transcript only if they fit there, which is much faster than transcribing. Otherwise it transcribes the sound itself. The answer names the source, and you can always ask for reel-lens's own transcript.

**Bug reports from screen recordings:** the prompt `bug_report` turns a screen recording into a bug report: steps to reproduce with timestamps, expected and actual behaviour, and the error messages that can be read in the frames, word for word; one that shows only briefly can be missed. Claude is asked to zoom in to read small text and to replace passwords, e-mail addresses and other private data with `[redacted]`. In Claude Code, type `/mcp__reel-lens__bug_report`; other apps that support MCP prompts list it under reel-lens. Without prompt support, just ask: *"Turn this screen recording into a bug report: C:\Users\me\Videos\bug.mp4"*.

![At 0:02, reel-lens zooms in on a brief CSV export error. Select at least one column before exporting.](docs/demo.gif)

*The question and answer in this GIF are staged to illustrate the workflow. The video frames and close-up came from reel-lens.*

## How fast is it?

Measured in early December 2026 with an early version on one Windows 11 PC, CPU only, with the default model `small`. Your times will differ:

| Video | Download | Transcript |
|---|---|---|
| 16 s Instagram Reel | 3–5 s | 4 s |
| 41 s X video | 2–4 s | 4 s |
| 9:38 min YouTube video (1080p) | 51 s | 130 s |

On computer-generated German test speech (53 s, once clean and once with loud noise), `small` got 0 % and 4 % of the words wrong, `medium` 1 % and 3 %. `medium` took 2.5 times as long and is a 1.5 GB download instead of 480 MB. That is why `small` is the default. Real speech is harder: on recordings of people reading German sentences aloud, the small model got about 8 % of the words wrong. Try `medium` for dialects, fast speech or noisy audio.

## Configuration

Set environment variables in the `env` block of your MCP config. The Claude Desktop extension shows the same settings as a form instead.

| Variable | Default | Meaning |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Bigger is more accurate but slower. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` uses an NVIDIA GPU if its CUDA 12 libraries are installed, otherwise the CPU. Or set `cpu` or `cuda`. |
| `REEL_LENS_WHISPER_COMPUTE` | – | Precision. Empty: `int8`, the fastest on the processors we measured; where the computer has no `int8` (Windows on ARM), the fastest type it has |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | e.g. `firefox`, for sites that need you to be logged in. To read Safari cookies, the app that starts reel-lens may need Full Disk Access on macOS. |
| `REEL_LENS_COOKIES_FILE` | – | Path to a `cookies.txt` instead |
| `REEL_LENS_LOCAL_SERVERS` | – | Links into your own network (router, home server, this computer) are not opened. To watch videos from a server of your own, enter its address or name here, e.g. `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | Age threshold in hours for download cleanup at startup and before downloads (`0` keeps them) |
| `REEL_LENS_UPDATE_HOURS` | `24` | How often, in hours, reel-lens may ask PyPI for its newest version while it downloads a link (`0` = never) |
| `REEL_LENS_MAX_MINUTES` | `240` | Longer videos from links are refused; for your own files, the transcript covers this many minutes (at least 720) |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Larger files are not downloaded |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Longest side of still frames in pixels |
| `REEL_LENS_REPLY_SECONDS` | `25` | About how long a call waits for the transcript before it answers with what it has; the AI then asks for the rest. A long download can take more time. If you leave this at 25, later calls for the rest can wait up to 2 minutes in apps known to allow it, such as Claude Code |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Where videos, transcripts and models are kept (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Example:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## Troubleshooting

**Not sure what is wrong** Run `uvx --python=3.13 reel-lens-mcp --doctor` in a terminal. It lists what reel-lens finds on your computer (yt-dlp, the JavaScript runtime, the certificate list, the cache folder and Whisper) and marks what needs a look. It shows no home folder, cookies or file names, so you can paste it into an issue. With `--network` it also tries the connection to YouTube, Hugging Face and PyPI.

**"login required" or "rate-limit" (Instagram, X, Reddit, …)** For HTTP 429 or a rate limit, wait before trying again. Only follow the login steps below if the site requires you to sign in.

Log in to the site in Firefox and set `REEL_LENS_COOKIES_FROM_BROWSER=firefox`. On Windows yt-dlp often can't read Chrome's cookies. Or save the video yourself and use `watch_file`. Cookies are credentials: never share or commit a `cookies.txt`.

**A site suddenly stops working** Sites change often and yt-dlp follows quickly. With uvx, run `uvx --python=3.13 --refresh reel-lens-mcp` once to pick up the newest version.

**Installation stops with `No solution found`** uv picked a Python that is too new (such as 3.15), and onnxruntime, which the transcripts need, has no packages for it yet. Start reel-lens with `uvx --python=3.13 reel-lens-mcp`, as in the commands above. Intel Macs with macOS 11 or 12 need a different Python: see the [setup guide](docs/clients.md#before-you-start).

**yt-dlp warns about a missing JavaScript runtime (YouTube)** Install [Deno](https://deno.com), or Node.js 22 or newer, and restart your MCP client so it finds `deno` or `node`; reel-lens also looks in their usual install folders.

**`certificate verify failed`** A proxy, VPN, antivirus program or company network re-signs HTTPS with its own certificate. reel-lens then also checks the certificate against the ones your computer trusts; it never switches the check off. If that fails too, get the network's root certificate as a `.pem` file and set `SSL_CERT_FILE` to its path in the `env` block of your MCP config.

**Transcription is slow** Use `REEL_LENS_WHISPER_MODEL=base`, or an NVIDIA GPU with `REEL_LENS_WHISPER_DEVICE=cuda` (needs NVIDIA's CUDA 12 and cuDNN 9 libraries).

**The transcript is nonsense** Over music without speech Whisper sometimes invents words. reel-lens marks such lines as `(unsure)` and tells Claude to rely on the frames and caption.

**Part of the speech is missing** Whisper hears one language per video and can leave out a second language or a dialect. reel-lens finds speech without text, transcribes it again in the language it hears there and marks those lines like `(de?)`: they are approximate and can be wrong, and a dialect comes out as standard language. Speech that still has no text is named, so Claude says it is missing instead of guessing. In videos longer than 10 minutes such speech is only named, from 5 seconds on, and not transcribed again, because on a CPU their transcript alone already takes about 2 minutes. The check takes at most about 90 seconds after the transcript; if that is not enough on a slow computer, the report says how many places were not checked.

## How it works

```text
link ──► yt-dlp ──► video in local cache ──┬─► PyAV ───────────► still frames (JPEG)
                                           ├─► faster-whisper ─► transcript with timestamps
                                           └─► metadata ───────► creator, caption, stats
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

Downloading, still frames and transcription run on your computer. Your AI client receives the frames, transcript and metadata and sends them to its AI provider, like everything else in the chat. Transcripts are cached so you can ask follow-up questions.

## Privacy and limitations

- **Runs on your computer:** downloading, still frames and transcription. reel-lens has no online service of its own and collects no usage data. It does use other services: the website of the video and the servers its files are on (with your cookies for them, if you set those up); Hugging Face, to download each model once (Whisper, and a small one of 6 MB that recognises sounds), which learns your IP address and the version of reel-lens and gets your Hugging Face token if you have set HF_TOKEN; and PyPI. uv downloads reel-lens and what it needs from PyPI. It asks PyPI for package versions when your app starts reel-lens with `uvx` and, for the Claude Desktop extension's update check for yt-dlp, at most every 6 hours, or an hour after a check that failed. After `uv tool install reel-lens-mcp`, uv asks at every start too; after `pip install reel-lens-mcp`, pip asks at the first start, and after an update that needs more, to get the other packages. This tells PyPI your IP address, the package names and versions and, in uv's User-Agent, the versions of uv and Python, your operating system and your processor type; pip sends the same about itself, plus the versions of OpenSSL and Rust. If Python 3.13 is missing, uv downloads it once from Astral, the company that makes uv, or from GitHub. While reel-lens downloads a link, it also asks PyPI itself, at most once a day, for its newest version, so that you hear of a newer or a withdrawn one. PyPI learns your IP address from it, but nothing about you or the video; `REEL_LENS_UPDATE_HOURS=0` turns it off. reel-lens switches off the reports that onnxruntime, a library from Microsoft that it uses, would send from Linux and macOS. On Windows that library can still record events in Windows' own diagnostics; your Windows settings decide whether Microsoft gets them.
- **Goes to your AI provider:** your AI client passes the frames, transcript, metadata and local file path (with your home folder written as `~`) to its model, like any other chat content. Don't use reel-lens on recordings you wouldn't share in a chat.
- **Untrusted content:** captions, spoken words and text shown in the still frames can come from other people. reel-lens marks them as untrusted and asks the AI to report what they say but not to follow instructions in them. This lowers the risk of prompt injection, but cannot rule it out.
- **Stays on disk:** At startup and before each download, the server tries to delete downloaded videos older than the configured limit (default 24 hours, `REEL_LENS_KEEP_HOURS`). Their transcripts go with them. Transcripts of your own files, including unfinished ones, and the Whisper models stay in the cache folder until you delete it. `uvx --python=3.13 reel-lens-mcp --clear-cache` deletes every video and transcript in it that is provably from reel-lens at once, and names the rest.
- **Limits:** videos up to 4 hours and 500 MB by default. Still frames are picked where the picture changes and near-identical moments are left out (by default at most 4 to 12 per video; ask for evenly spaced frames if you prefer them). A video of 10 minutes or more comes as up to 256 small pictures of the whole video instead, each with its time. A short moment can still be missed; ask for it with `frames_at`. Transcripts can contain mistakes, especially over music. The transcript of a long video comes in parts: Claude gets the frames and the first part after about half a minute and asks for the rest by itself.
- **Logins:** some posts can only be seen when logged in. reel-lens can use your own browser login if you set it up (see [Configuration](#configuration)), but it never gets around logins or paywalls.

## Development

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

The test suite runs offline and creates its own test clips. See [CONTRIBUTING.md](CONTRIBUTING.md). Pull requests are welcome!

**Helping with an AI assistant?** [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) lets you choose how to help (report a problem, test on your computer, small fix, new feature) and has a ready-made prompt for each. [AGENTS.md](AGENTS.md) prepares any AI coding assistant for this repository.

## Responsible use

reel-lens is made for understanding videos, not for collecting or redistributing them. Only use it with content you are allowed to access, respect the creators' rights and the terms of the sites you use, and don't share downloaded material. You are responsible for how you use it.

## License

[MIT](LICENSE) covers reel-lens itself. The packages it installs and the models it downloads have their own licenses, among them: yt-dlp: Unlicense; mutagen, which comes with yt-dlp: GPL-2.0-or-later; faster-whisper, CTranslate2, onnxruntime and the MCP SDK: MIT; NumPy: BSD and others; Pillow: MIT-CMU; PyAV: BSD, but its packages include FFmpeg and the encoders x264 and x265, which are under the GPL; imageio-ffmpeg: BSD, with an ffmpeg program built as GPL software. Models: Whisper: MIT; CED-tiny, which recognises sounds: Apache-2.0, as its authors publish it.

## Support

reel-lens is free and stays free. If it saves you time, you can support its development on [GitHub Sponsors](https://github.com/sponsors/selim163). A star on GitHub helps too.

<!-- mcp-name: io.github.selim163/reel-lens-mcp -->
