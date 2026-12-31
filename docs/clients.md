# Set up reel-lens in your AI app

reel-lens is a local MCP server that talks over stdio. AI apps that can start a local MCP server can start it, not only Claude; for the still frames, the app must also pass images to a model that can see them. The command is the same everywhere:

```sh
uvx --python=3.13 reel-lens-mcp
```

This page shows where to enter it in each app. Every section links the vendor documentation it is based on, checked between 5 and 30 December 2026. Apps move their menus often: if a step looks different, the linked page is the reference.

**What we checked on Windows.** We checked the Claude Code and Claude Desktop configurations. In an already connected Codex desktop chat, `watch_file` returned a still at 0:02 from a five-second silent test video. In the crops returned by `frames_at`, we could read the error code at 2.00 and 2.90 seconds. It was absent at 1.90 and 3.00 seconds. This check covered local images only. We did not test a fresh installation, the ChatGPT interface, links or transcription in that check. The other setups below follow vendor documentation and still need testing.

**Try your app.** Make a short recording with a made-up word visible in the top-left quarter throughout. Keep private details off screen. Replace the placeholder below with the full path and leave the word out of your question.

> Use reel-lens to watch `<FILE>` without transcription. Then use frames_at at one second with crop [0, 0, 0.5, 0.5]. What word is visible? Tell me if you received only text.

Check whether both tools ran and whether the word matches. If the app gets metadata but misses the word, check that your model accepts images. [Report a working or partial setup](https://github.com/selim163/reel-lens-mcp/issues/new?template=client_check.yml) or [report a bug](https://github.com/selim163/reel-lens-mcp/issues/new?template=bug_report.yml).

- [Before you start](#before-you-start)
- [Which computers work](#which-computers-work)
- [When reel-lens doesn't connect](#when-reel-lens-doesnt-connect)
- [Overview](#overview)
- Apps: [Claude Code](#claude-code) · [Claude Desktop](#claude-desktop) · [ChatGPT desktop app and Codex](#chatgpt-desktop-app-and-codex) · [ChatGPT in the browser](#chatgpt-in-the-browser-and-on-the-phone) · [Cursor / Grok Build](#cursor) · [GitHub Copilot in VS Code and Copilot CLI](#github-copilot-in-vs-code-and-copilot-cli) · [Visual Studio](#visual-studio) · [Windsurf](#windsurf-devin-desktop) · [TRAE](#trae) · [Gemini CLI](#gemini-cli) · [Antigravity](#antigravity) · [Qwen Code](#qwen-code) · [JetBrains IDEs](#jetbrains-ides-air-ai-assistant-and-junie) · [Zed](#zed) · [Cline and Roo Code](#cline-and-roo-code) · [Continue](#continue) · [LM Studio](#lm-studio) · [Jan](#jan) · [AnythingLLM](#anythingllm) · [Cherry Studio](#cherry-studio) · [Goose](#goose) · [OpenCode](#opencode) · [Kilo Code](#kilo-code) · [Kiro](#kiro-and-amazon-q-developer) · [Warp](#warp) · [Factory Droid](#factory-droid) · [Amp](#amp) · [Mistral Vibe](#mistral-vibe) · [Raycast](#raycast)

## Before you start

**Install uv.** reel-lens runs through `uvx`, which comes with [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`). See [Quick start](../README.md#quick-start) for Deno, which YouTube needs.

**Why `--python=3.13`.** uvx picks a Python by itself. On a computer without one it downloads the newest, and since Python 3.15 came out (October 2026) that broke reel-lens: onnxruntime, which the speech recognition needs, has no packages for 3.15 yet. `--python=3.13` makes uv use Python 3.13, the version reel-lens is tested with, and download it once if it is missing (22 to 36 MB). Write it as one word, so no app's command line takes `3.13` for a number or `--python` for one of its own options. If you added reel-lens without it and it doesn't start, add it.

**Windows on ARM and Macs.** On Windows on ARM (for example laptops with a Snapdragon chip), reel-lens 0.5.0 and newer need nothing extra: uv takes an ARM64 Python, and the speech recognition (CTranslate2 4.9.3 and newer) has ARM packages. Our CI runs the tests, a real transcription and the Claude Desktop extension on Windows 11 on ARM. reel-lens 0.4.0 makes no transcripts there with the ARM64 Python; it needs the x64 Python, which Windows runs through its emulation (`--python=cpython-3.13-windows-x86_64-none` instead of `--python=3.13`). Macs with Apple silicon need macOS 14 or newer: for macOS 13 and older the newest PyAV has no packages, so uv would have to build it from source with FFmpeg's development files, which we haven't tested. Intel Macs need build tools before the first start: run `xcode-select --install` and `brew install openssl@3 rust`. cryptography, which the MCP SDK uses, has published no packages for Intel Macs since version 49, so uv builds it from source ([cryptography's instructions](https://cryptography.io/en/latest/installation/#building-cryptography-on-macos)), which takes a few minutes: do the first start in a terminal as shown below. Our CI starts reel-lens this way on macOS 15 on Intel with Python 3.13. On an Intel Mac with macOS 11 or 12, onnxruntime has no packages for Python 3.13: write `--python=3.12` instead (checked only by resolving the packages, not run). The Claude Desktop extension doesn't work on Intel Macs, even with these steps: see [Which computers work](#which-computers-work).

**The first start takes longer.** On its first start, `uvx` downloads Python 3.13 if it is missing (22 to 36 MB) and reel-lens itself (0.3 MB). Then the app is connected, and reel-lens downloads everything else in the background: 56 packages, about 215 MB on Linux (170 MB on Windows, 110 MB on a Mac) and about 600 MB in uv's cache on disk. If the AI uses reel-lens before that is done, it hears how far the download is and asks again. The download usually goes on when you close the app; where an app ends everything it has started, the next start keeps the packages that were complete. Measured on Linux with a limited connection and without Python (December 2026):

| Connection | Connected after | First video watched after |
|---|---|---|
| 50 Mbit/s | 7 seconds | 45 seconds |
| 25 Mbit/s | 12 seconds | 85 seconds |
| 10 Mbit/s | 29 to 31 seconds | 3 minutes 26 seconds |

Up to version 0.6.0, `uvx` downloads all of this before the app is connected. On a slow connection that takes a few minutes, so download everything once in a terminal first, as shown below.

Some apps give up on a server after 10 to 30 seconds. With 10 Mbit/s, the download of Python alone takes about 29 seconds on Linux: Claude Code, which waits 30 seconds, just makes the start or just misses it. On Windows and on a Mac Python is smaller, and by our estimate they need about 19 seconds (not measured there). If your app gives up, raise its start timeout where this page shows how, or download everything once in a terminal before you add reel-lens to the app. On macOS and Linux:

```sh
uvx --python=3.13 reel-lens-mcp < /dev/null
```

On Windows, in Command Prompt (in PowerShell, wrap it as `cmd /c "uvx --python=3.13 reel-lens-mcp < NUL"`):

```bat
uvx --python=3.13 reel-lens-mcp < NUL
```

The command ends on its own once everything is downloaded. After that, the app is connected in less than a second.

**Your own package index, fixed versions, Docker, no internet.** reel-lens starts uv a second time for the download in the background. uv takes its settings for that from the environment (such as `UV_DEFAULT_INDEX`) and from its [configuration file](https://docs.astral.sh/uv/concepts/configuration-files/), as always. Everything else you ask for when you install reel-lens applies to reel-lens alone and not to the other packages: options typed after `uvx` (`--default-index`, `--exclude-newer`, `--with`), versions and hashes from a requirements file, a check with pip-audit. If you need one of these, build a Docker image or install reel-lens on a computer without internet, ask for reel-lens with the extra `full`. That installs everything at once, as it was without the extra up to version 0.6.0, and nothing is added later. With pip everything is there before the first start; uvx downloads it all at the first start, before the app is connected:

- with uvx: `uvx --python=3.13 --default-index https://packages.example/simple --from "reel-lens-mcp[full]" reel-lens-mcp`
- with pip: `pip install "reel-lens-mcp[full]"`

After `pip install reel-lens-mcp`, pip adds the other packages at the first start. Where it may not do that (an environment only the administrator can change, `--break-system-packages`, required hashes), reel-lens says why; install it there with the extra `full` and the options you used before. The app can stay open: the next call goes on with what you installed. Where uv is told to keep nothing (`UV_NO_CACHE`, `no-cache`), reel-lens keeps the packages in its own cache folder, `~/.cache/reel-lens/setup/uv` (about 600 MB, more after updates), or every start would download all of them again. To free the space, quit the app and delete that folder; the next start downloads what it needs. If you set `REEL_LENS_CACHE`, choose a folder that nobody else can write to, because programs can lie there now.

**Long videos need time.** A 9:38 min YouTube video took about 3 minutes (download and transcript) on a Windows 11 PC without a GPU, see [How fast is it?](../README.md#how-fast-is-it). The first transcript also downloads the Whisper model once (about 480 MB). Some apps stop a tool call after 30 or 60 seconds. So reel-lens answers after about 25 seconds with the frames and the transcript so far, says that the rest is missing, and the AI asks for it in further calls; reel-lens keeps working in between. For an app that waits for minutes, a higher `REEL_LENS_REPLY_SECONDS` (default 25) means fewer calls. Only a download that takes longer than the app waits still ends in a time-out (asking again helps: a finished download is kept). Where an app lets you change the limit, this page sets it to 10 minutes.

**If your app's file already exists,** save a copy of it, then add only the `reel-lens` entry under the key the block shows (in JSON: `"reel-lens": { … }`) and keep everything else. Some of these files hold all of the app's settings.

**Windows: "uvx not found".** An app started from the Start menu doesn't always see the same `PATH` as your terminal. Find the full path of `uvx` with:

```bat
where.exe uvx
```

and use that path instead of `uvx`. With uv's standalone installer it is usually `C:\Users\<you>\.local\bin\uvx.exe`. In JSON, write every backslash twice: `"C:\\Users\\<you>\\.local\\bin\\uvx.exe"`. In TOML and YAML, put the path in single quotes: `'C:\Users\<you>\.local\bin\uvx.exe'`. `uvx.exe` is a normal program, so the `cmd /c` wrapper that some guides use for `npx` is not needed.

**macOS: same problem, same fix.** Apps started from the Dock don't read your shell profile. `which uvx` in Terminal shows the full path, for example `/Users/<you>/.local/bin/uvx` or `/opt/homebrew/bin/uvx`.

**Updates.** `uvx` keeps using the version it downloaded first. When a site stops working (sites change, and yt-dlp follows quickly), fetch the newest version once and restart your app:

```sh
uvx --python=3.13 --refresh reel-lens-mcp < /dev/null
```

(Windows: `uvx --python=3.13 --refresh reel-lens-mcp < NUL` in Command Prompt.)

**Your model has to see images.** reel-lens sends still frames as images. With a model that only reads text, which is common for small local models in LM Studio, Jan or AnythingLLM, only the transcript and the video details help.

**Where it runs.** reel-lens runs on your computer, so it needs an app on your computer that starts it. claude.ai in the browser and the Claude mobile app can't start it by themselves, and we have not tried it from them. ChatGPT on the web (Business, Enterprise and Edu plans) can reach it only through a tunnel, with tight limits, and its mobile app can't (see [below](#chatgpt-in-the-browser-and-on-the-phone)).

### Which computers work

reel-lens runs on Windows x64, Windows on ARM (from version 0.5.0), Linux x64 and Macs with Apple silicon and macOS 14 or newer. Intel Macs need the extra steps from [Before you start](#before-you-start) and can't use the Claude Desktop extension: set them up with `uvx` in your app's config file, as the section for your app shows (for Claude Desktop, see [Claude Desktop](#claude-desktop)). As of 16 December 2026:

| Computer | `uvx` (command line, config files) | Claude Desktop extension | How we know |
|---|---|---|---|
| Windows x64 | yes | yes | CI starts `uvx` and gets still frames, starts the extension the way Claude Desktop does and runs the tests; set up by hand in Claude Code and Claude Desktop (also the extension) on Windows 11 |
| Windows on ARM | yes, from reel-lens 0.5.0 | yes, from reel-lens 0.5.0 | CI on GitHub's Windows 11 ARM runners starts `uvx` with an ARM64 Python and gets still frames, runs the tests and a real transcription, and starts the extension the way Claude Desktop does; a laptop with a Snapdragon chip and Claude Desktop itself not tested |
| Mac with Apple silicon, macOS 14 or newer | yes | yes | CI starts `uvx` on macOS 15 and gets still frames, and starts the extension on macOS 26 with the setup we expect for a Mac app started from the Dock (launchd's PATH, uv from Homebrew); the other versions down to macOS 14 resolved only; transcripts and Claude Desktop on a Mac not tested |
| Mac with Apple silicon, macOS 13 or older | no | no | uv would build PyAV from source, and on macOS 12 and older there is no onnxruntime for Python 3.13 either; the extension's onnxruntime has none for these Macs (resolved) |
| Intel Mac, macOS 13 or newer | yes, with build tools and the first start in a terminal | no | CI starts `uvx` on macOS 15 on Intel and gets still frames (macOS 13 and 14 resolved only); transcripts not tested. The extension stops at onnxruntime, build tools or not (resolved) |
| Intel Mac, macOS 11 or 12 | should work with build tools and `--python=3.12` | no | resolved only; the extension needs Python 3.13 |
| Intel Mac, macOS 10.15 or older | no | no | uv would build PyAV from source or finds no onnxruntime (resolved) |
| Linux x64, glibc 2.28 or newer | yes | yes | CI starts `uvx` and gets still frames, starts the extension the way Claude Desktop does, runs the tests and a real transcription |
| Linux ARM64, glibc 2.28 or newer | should work | should work | resolved only |

"Should work" and "resolved only" mean that uv 0.13.13 found packages for that computer, but reel-lens wasn't run there. "(resolved)" after a reason means that uv's resolution showed it, also without running reel-lens there. Resolving means `uv pip compile` for `uvx`, and for the extension its own lock followed by `uv sync --dry-run`. With glibc 2.17, uv finds no onnxruntime for Python 3.13; glibc versions between 2.17 and 2.28 weren't checked. The extension picks one version of each package for every computer, the newest, while `uvx` picks, for each package, the newest version that can be installed on your computer. That is why Intel Macs get onnxruntime through `uvx` but not through the extension. Python 3.14 doesn't work on Intel Macs or on macOS 13 and older (onnxruntime has no packages for it there), and Python 3.15 doesn't work anywhere yet, which is why every command here asks for 3.13.

## When reel-lens doesn't connect

First check in your app whether reel-lens is connected and why it stopped.

| App | Where it shows whether reel-lens is connected | Where it shows the reason |
|---|---|---|
| Claude Code | `claude mcp list` | `claude mcp get reel-lens` (in the `Issue:` line) |
| Claude Desktop | Settings → Desktop app → Manage next to Extensions → Local MCP servers (older layout: Settings → Developer → This computer) | Logs in that same place (`mcp.log` for connections, `mcp-server-reel-lens.log` for errors) |
| Cursor (Grok Build) | Customize → MCPs (and the tools list at the top of the chat panel) | Output panel → MCP Logs |
| VS Code | Open Customizations in the Chat title bar (or Chat: Open Customizations from the Command Palette) → MCP Servers, or MCP: List Servers | In MCP Servers, open the server's ... menu → Show Output (or MCP: List Servers → select reel-lens → Show Output) |
| Gemini CLI | `gemini mcp list` | Not shown |
| Qwen Code | `qwen mcp list` | `qwen mcp list` |
| OpenCode | `opencode mcp list` | `opencode mcp list` |
| Kilo Code (CLI) | `kilo mcp list` | `kilo mcp list` |
| Factory Droid | `droid mcp list` | `droid mcp list`, under "Issues" |

Then look up the message:

| Message | What it means | What helps |
|---|---|---|
| `spawn uvx ENOENT`, `Executable not found in $PATH: "uvx"` or `MCP server executable not found` | The app can't find `uvx`. | Use the full path to `uvx`, see [Before you start](#before-you-start). If your terminal doesn't find `uvx` either, uv is not installed. |
| `Connection closed`, `CONNECTION_CLOSED`, `MCP error -32000` or `Failed to connect to MCP server` | `uvx` started and stopped again, and most apps don't pass on why. | Run the download command from [Before you start](#before-you-start) in a terminal; its last lines show the reason. |
| `timed out after 30000ms` (or another number) | The app gave up waiting, usually during the first download. | Run the download command from [Before you start](#before-you-start) once, wait until it ends, then start the app again. |
| `reel-lens could not download the parts it needs` (in the AI's answer or under the tool call) | The app is connected, but the download in the background failed. The reason follows in the same message. | Check your internet connection, then ask again: reel-lens also tries again by itself. On a Mac, see also [Which computers work](#which-computers-work). If your company has its own package index, see [Before you start](#before-you-start). |
| `Not checked (folder not trusted; run claude here)` (Claude Code) or `Disabled` (Gemini CLI) | You haven't trusted this folder yet, so the app starts no servers in it. | Start `claude` or `gemini` in that folder and confirm that you trust it. |

We caused these errors on purpose and read the messages in Claude Code 2.1.357, Gemini CLI 0.74.1, Qwen Code 0.31.0, OpenCode 1.19.6, Kilo CLI 7.11.3 and Droid 1.40.0 on Linux. The message about the parts comes from reel-lens itself; we caused it on Linux without an AI app, by cutting the connection. The rows for Claude Desktop, Cursor and VS Code follow the vendors' pages.

Sources: [Getting Started with Local MCP Servers on Claude Desktop](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop), [MCP integrations](https://docs.grok.com/build/agents-window/help/customization/mcp), [Manage and troubleshoot MCP servers](https://code.visualstudio.com/docs/agents/run/manage-mcp-servers)

## Overview

| App | Where reel-lens goes | Format |
|---|---|---|
| Claude Code | `claude mcp add` | command |
| Claude Desktop | `claude_desktop_config.json` | JSON, `mcpServers` |
| ChatGPT desktop app (Codex, local Work), Codex CLI and IDE extension | `uvx --python=3.13 reel-lens-mcp@latest setup chatgpt`, or Settings → MCP servers, `codex mcp add` or `~/.codex/config.toml` | plugin, or TOML `[mcp_servers.reel-lens]` |
| Cursor (now Grok Build) | `~/.cursor/mcp.json` | JSON, `mcpServers` |
| GitHub Copilot (VS Code, Copilot CLI) | `~/.copilot/mcp-config.json` or `copilot mcp add` | JSON, `mcpServers` |
| Visual Studio | `%USERPROFILE%\.mcp.json` | JSON, `servers` |
| Windsurf (Devin Desktop) | `mcp_config.json` | JSON, `mcpServers` |
| TRAE | Settings → MCP or `.trae/mcp.json` | JSON, `mcpServers` |
| Gemini CLI | `gemini mcp add` or `~/.gemini/settings.json` | JSON, `mcpServers` |
| Antigravity | `~/.gemini/config/mcp_config.json` or `agy mcp add` | JSON, `mcpServers` |
| Qwen Code | `qwen mcp add` or `~/.qwen/settings.json` | JSON, `mcpServers` |
| JetBrains Air, AI Assistant, Junie | Settings dialog, `~/.junie/mcp/mcp.json` | JSON, `mcpServers` |
| Zed | `settings.json` | JSON, `context_servers` |
| Cline, Roo Code | `cline_mcp_settings.json`, `mcp_settings.json` | JSON, `mcpServers` |
| Continue | `.continue/mcpServers/` or `~/.continue/config.yaml` | YAML, `mcpServers` list |
| LM Studio | `~/.lmstudio/mcp.json` | JSON, `mcpServers` |
| Jan | Settings → MCP Servers | form |
| AnythingLLM | `anythingllm_mcp_servers.json` | JSON, `mcpServers` |
| Cherry Studio | Settings → MCP → MCP Servers | JSON, `mcpServers` |
| Goose | `goose configure` or `config.yaml` | YAML, `extensions` |
| OpenCode | `opencode mcp add` or `opencode.json` | JSON, `mcp.servers` |
| Kilo Code | `kilo mcp add` or `kilo.jsonc` | JSON, `mcp` |
| Kiro | `~/.kiro/settings/mcp.json` | JSON, `mcpServers` |
| Warp | Settings → Agents → MCP servers | JSON, `mcpServers` |
| Factory Droid | `droid mcp add` or `~/.factory/mcp.json` | JSON, `mcpServers` |
| Amp | `amp mcp add` or `~/.config/amp/settings.json` | JSON, `amp.mcpServers` |
| Mistral Vibe | `vibe mcp add` or `~/.vibe/config.toml` | TOML, `mcp_servers` |
| Raycast | Install MCP Server command | form |

## Claude Code

```sh
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Code itself needs a paid Claude plan (Pro, Max, Ultra, Team or Enterprise), a Claude Console account or a supported cloud provider. `--scope user` makes reel-lens available in all your projects. Check it with `claude mcp list` (reel-lens should be connected) or with `/mcp` inside a session.

Claude Code waits 30 seconds for a server to start. The first start can be slower where uv has to download Python over about 10 Mbit/s or less; up to version 0.6.0 it is slower with 50 Mbit/s too. Then download everything first (see [Before you start](#before-you-start)) or start Claude Code once with a longer limit: `MCP_TIMEOUT=120000 claude` on macOS and Linux, `$env:MCP_TIMEOUT=120000; claude` in PowerShell. Tool calls have no short limit.

Sources: [Connect Claude Code to tools via MCP](https://code.claude.com/docs/en/mcp), [Environment variables](https://code.claude.com/docs/en/env-vars), [Quickstart](https://code.claude.com/docs/en/quickstart)

## Claude Desktop

The quickest way is the one-click extension with the reel-lens icon: see [Quick start](../README.md#quick-start) (it needs uv too). It doesn't work on Intel Macs ([Which computers work](#which-computers-work)): use the config file there, with the changes from [Before you start](#before-you-start). Use either the extension or the config file below, not both, or every tool shows up twice.

With the config file: open Settings → Developer → Edit Config. That opens `claude_desktop_config.json` and creates it if it doesn't exist. Newer versions of Claude Desktop list local servers under Settings → Desktop app → Manage next to Extensions → Local MCP servers; if your Settings have no Developer tab, open the file at the path below. Add reel-lens under `mcpServers` and keep everything else that is already in the file:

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

Save the file, quit Claude Desktop completely (Windows: right-click the Claude icon in the system tray → Quit; macOS: Cmd+Q) and open it again. Closing the window is not enough.

The file is `~/Library/Application Support/Claude/claude_desktop_config.json` on macOS, `%APPDATA%\Claude\claude_desktop_config.json` on Windows and `~/.config/Claude/claude_desktop_config.json` on Linux (where Claude Desktop is in beta). On Windows, open it with Edit Config rather than by typing the path: Claude Desktop is a packaged (MSIX) app there, and Windows can redirect its AppData folder.

If Claude Desktop can't find `uvx`, use the full path:

```json
{
  "mcpServers": {
    "reel-lens": {
      "command": "C:\\Users\\<you>\\.local\\bin\\uvx.exe",
      "args": ["--python=3.13", "reel-lens-mcp"]
    }
  }
}
```

Sources: [Connect to local MCP servers](https://modelcontextprotocol.io/docs/develop/connect-local-servers), [Getting Started with Local MCP Servers on Claude Desktop](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop), [Install Claude Desktop](https://support.claude.com/en/articles/10065433-installing-claude-desktop)

## ChatGPT desktop app and Codex

Since 9 July 2026 the Codex app is part of the new ChatGPT desktop app for Windows and macOS (for Linux there is a preview, which we haven't tried with reel-lens), with Chat, Work and Codex. Codex comes with every plan, including Free; Work needs a paid plan. The previous desktop app, now called ChatGPT Classic, doesn't include Codex, and OpenAI plans to retire it on 30 January 2027, so use the new one. On Intel Macs the new app is officially supported until 15 January 2027.

reel-lens can only run in the chats that run on your computer: Codex, and Work chats that run locally. Chat, and Work chats that run in the cloud, can't start it.

**The quick way: one command.** In a terminal (on Windows: PowerShell or Command Prompt), run:

```sh
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

It adds reel-lens to your personal plugins: a plugin folder `~/.codex/plugins/reel-lens` and one entry in `~/.agents/plugins/marketplace.json` (Windows: both under `%USERPROFILE%`). Other entries in that file stay as they are, and the file from before the first run is kept as `marketplace.json.reel-lens-backup`. The plugin starts `uvx` by its full path, so "uvx not found" doesn't apply, and gives reel-lens 2 minutes to start and 10 minutes per tool call. The command downloads reel-lens itself and Python 3.13 if it is missing, so the app is connected quickly at the first start. The other packages follow in the background then, and the Whisper model with the first transcript; to have the packages before that, run the download command from [Before you start](#before-you-start).

Then restart the ChatGPT desktop app, open Plugins → Personal, select reel-lens and the plus button to install it, and start a new Codex chat or a Work chat that runs locally. `--dry-run` shows what would change and writes nothing; `--remove` takes reel-lens out again (uninstall it in the app too: Plugins → Installed → reel-lens → Uninstall plugin). After an update of reel-lens, run the command again and restart the app. Plugins work in the desktop app and in the Codex CLI (`/plugins`), not in the Codex IDE extension: there, add reel-lens by hand. The command is not tested in the app by us yet.

**Using only the Codex CLI?** Run `uvx --python=3.13 reel-lens-mcp@latest setup chatgpt`, then `codex plugin add reel-lens@personal-plugins` to install the plugin. You don't need to edit `config.toml`.

The part after `@` names your personal marketplace. Setup uses `personal-plugins` for a new marketplace file and keeps the name in an existing file. Check the `Marketplace:` line in the setup output. If it shows a different name, Codex won't find `reel-lens@personal-plugins`. Put the name shown there after `@` in both the add and remove commands. Versions after 0.6.0 print the finished commands themselves, at the end of setup and of `--remove`.

In tests with Codex CLI 0.180.0 on Linux, `codex plugin list` showed reel-lens as `installed, enabled` after installation. `codex mcp get reel-lens` showed `startup_timeout_sec` of 120 and `tool_timeout_sec` of 600. We didn't try watching a video this way or running these commands on Windows or macOS.

After a reel-lens update, run setup again, then repeat the install command. Codex keeps its old copy of the plugin until you run both. To uninstall, run `codex plugin remove reel-lens@personal-plugins` to remove the plugin from Codex, then rerun setup with `--remove` to delete the files.

If you also add reel-lens by hand, its tools show up twice; the command warns when it finds such an entry in `config.toml`.

**By hand.** The desktop app, the Codex CLI and the Codex IDE extension share one configuration file, `~/.codex/config.toml` (Windows: `%USERPROFILE%\.codex\config.toml`). Add reel-lens once and it is there in all of them.

**In the app:** Settings → MCP servers → Add server (some versions show it under Plugins → MCPs → Add → Add MCP server). Name: `reel-lens`, type: STDIO, command: `uvx`, arguments: `--python=3.13` and `reel-lens-mcp`. Save, then select Restart.

**In the terminal:**

```sh
codex mcp add reel-lens -- uvx --python=3.13 reel-lens-mcp
```

**Then raise the timeouts.** Codex waits 10 seconds for a server to start and 60 seconds for a tool call. Open `config.toml` (in the IDE extension: the gear icon in the Codex sidebar → Codex Settings → Open config.toml; older versions: MCP settings → Open config.toml) and make the reel-lens table look like this:

```toml
[mcp_servers.reel-lens]
command = "uvx"
args = ["--python=3.13", "reel-lens-mcp"]
startup_timeout_sec = 120
tool_timeout_sec = 600
```

If the app wrote `enabled = true` into the table, keep it. When Codex builds the tool list of a new chat, it waits only about a second for servers that are still starting (`mcp_optional_startup_grace_ms`), so download everything first (see [Before you start](#before-you-start)), or reel-lens may be missing from the first chat. Check the result with `codex mcp list`, or type `/mcp` in the app or in the Codex terminal UI. With a full path on Windows, use single quotes: `command = 'C:\Users\<you>\.local\bin\uvx.exe'`.

**From your phone:** the Remote tab of the ChatGPT mobile app opens Codex chats that run in the desktop app, so reel-lens still runs on your computer. Not tested with reel-lens yet.

Sources: [Package your plugin](https://developers.openai.com/plugins/build/plugins), [Plugins](https://developers.openai.com/codex/plugins), [Model Context Protocol (Codex)](https://developers.openai.com/codex/mcp), [Model Context Protocol (ChatGPT desktop app)](https://learn.chatgpt.com/docs/extend/mcp), [Configuration reference](https://developers.openai.com/codex/config-reference), [ChatGPT Work and Codex](https://help.openai.com/en/articles/20001275-chatgpt-work-and-codex), [Moving to the new ChatGPT desktop app](https://help.openai.com/en/articles/20001276-moving-to-the-new-chatgpt-desktop-app), [Desktop-only plugins](https://developers.openai.com/plugins/deploy/desktop-only), [launch post, 9 July 2026](https://openai.com/index/chatgpt-for-your-most-ambitious-work), [Codex and your ChatGPT plan](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan), [Linux app](https://learn.chatgpt.com/docs/linux/linux-app), [IDE extension settings](https://learn.chatgpt.com/docs/ide/settings)

## ChatGPT in the browser and on the phone

A custom MCP server such as reel-lens needs ChatGPT Business, Enterprise or Edu, and ChatGPT on the web: the mobile app can't connect one. Even there it is complicated, limited and not tested with reel-lens. Use the [desktop app](#chatgpt-desktop-app-and-codex) if you can; on the phone, its Remote tab reaches Codex chats on your computer.

ChatGPT on the web only talks to MCP servers over the internet, not directly to a program on your computer. reel-lens speaks only stdio, so the way in is OpenAI's Secure MCP Tunnel:

1. On the OpenAI Platform (platform.openai.com), create a tunnel under the organization's tunnel settings and a runtime API key for it.
2. On your computer, install `tunnel-client`, set it up for that tunnel with `uvx --python=3.13 reel-lens-mcp` as its MCP command, and keep it running. It starts reel-lens and passes ChatGPT's requests to it.
3. In ChatGPT: Plugins → + → Add custom MCP server, Connection: Tunnel, select the tunnel. On Business, only admins and owners can add one.

The tunnel gives every request 120 seconds from start to answer, so a video whose download takes longer fails at first (asking again helps, see [Before you start](#before-you-start)), and each answer may be at most 10 MiB. The other way, a public HTTPS address, would need a bridge from HTTP to stdio, which reel-lens doesn't include.

Sources: [Connecting custom MCP servers in ChatGPT](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) ("Can I connect to a local MCP server?"), [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)

## Cursor

Cursor is now called **Grok Build** (since November 2026). The file names, the menus and the button below are the same as before.

**One click:** [Install in Cursor](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D) opens Cursor's install prompt with the same entry as the file below. Check the command and confirm. If Cursor doesn't open, the page shows the entry to add by hand. If Cursor opens but shows no prompt, update Cursor ([a fault of some versions before 3.15.12](https://forum.cursor.com/t/mcp-installation-deeplink-broken/167870)) or edit the file.

**Or edit the file:** add reel-lens to `~/.cursor/mcp.json` for all projects (Windows: `%USERPROFILE%\.cursor\mcp.json`), or to `.cursor/mcp.json` in one project:

```json
{
  "mcpServers": {
    "reel-lens": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"]
    }
  }
}
```

Save the file and restart the app. You can switch the server on and off under Customize.

Sources: [Cursor is now Grok Build](https://grok.com/news/cursor-is-now-grok-build), [Model Context Protocol (MCP)](https://docs.grok.com/build/agents-window/mcp), [MCP integrations](https://docs.grok.com/build/agents-window/help/customization/mcp), [MCP install links](https://docs.grok.com/build/agents-window/mcp/install-links)

## GitHub Copilot in VS Code and Copilot CLI

Copilot in VS Code and the Copilot CLI read your personal MCP servers from the same file, `~/.copilot/mcp-config.json` (Windows: `%USERPROFILE%\.copilot\mcp-config.json`). Copilot stops a tool call after 30 seconds unless the entry sets `timeout` (in milliseconds), so whichever way you add reel-lens, make sure its entry ends up like the file below, with `"timeout": 600000` (10 minutes).

**VS Code:** with Copilot selected in the chat, run Chat: Open Customizations from the Command Palette, select MCP Servers, then Add Server (+). Choose Command (stdio), enter `uvx --python=3.13 reel-lens-mcp`, use `reel-lens` as the server ID and pick Global → Copilot Global. MCP: Add Server in the Command Palette starts the same steps.

**Copilot CLI:**

```sh
copilot mcp add reel-lens --timeout 600000 -- uvx --python=3.13 reel-lens-mcp
```

**Or edit the file** yourself:

```json
{
  "mcpServers": {
    "reel-lens": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"],
      "tools": ["*"],
      "timeout": 600000
    }
  }
}
```

Older VS Code setups (the Local harness, which VS Code removes in February 2027) use `mcp.json` with a `servers` key instead; that format has no documented timeout setting. MCP: Open User Configuration opens it:

```json
{
  "servers": {
    "reel-lens": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"]
    }
  }
}
```

**Why there is no install button for VS Code.** VS Code's install links (`vscode:mcp/install?…`) write to that older `mcp.json` (or, with Install in Workspace, to the workspace's file) and drop any `timeout`, and when VS Code hands a server from that file to a Copilot session, it doesn't pass a `timeout` on either. Copilot would then stop reel-lens's longer calls early, so use one of the ways above. Checked in VS Code's source on 8 December 2026: `sanitizeMcpServerConfiguration` in `src/vs/workbench/contrib/mcp/browser/mcpWorkbenchService.ts` and `toCopilotMcpServerConfiguration` in `src/vs/platform/mcp/common/mcpCopilotConfiguration.ts` ([commit 1804324](https://github.com/microsoft/vscode/tree/18043245b7a94260ed9d185a2b0c2cb515804fd3)); see also [microsoft/vscode#343135](https://github.com/microsoft/vscode/issues/343135).

Sources: [Add and use MCP servers in VS Code](https://code.visualstudio.com/docs/agent-customization/mcp-servers), [MCP configuration reference](https://code.visualstudio.com/docs/copilot/reference/mcp-configuration), [Integrate MCP servers with Copilot](https://code.visualstudio.com/api/extension-guides/ai/mcp), [Adding MCP servers for GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-mcp-servers), [Copilot CLI command reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference)

## Visual Studio

GitHub Copilot in Visual Studio (Visual Studio 2026, or 2022 version 17.14 or newer) reads `%USERPROFILE%\.mcp.json` for all solutions, or `.mcp.json` in a solution folder. Edit the file in Visual Studio so it checks the format:

```json
{
  "servers": {
    "reel-lens": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"]
    }
  }
}
```

When you save it, the Copilot agent reloads its servers. reel-lens's tools appear in agent mode, switched off at first: turn them on in the tool picker (Tools at the bottom of the chat pane).

Source: [Use MCP servers in Visual Studio](https://learn.microsoft.com/en-us/visualstudio/ide/mcp-servers)

## Windsurf (Devin Desktop)

Windsurf is now called Devin Desktop. Open Customize in the Agents window, select MCPs, pick This computer under Install MCPs for, and open the config file. In the older Cascade panel, open the … menu and select Open MCP config file in the MCPs section.

Either way opens `mcp_config.json` (by default `~/.config/devin/mcp_config.json` on macOS and Linux, `%APPDATA%\devin\mcp_config.json` on Windows). Use the file the app opens: `~/.codeium/windsurf/mcp_config.json` is a separate file that only the editor's MCP discovery reads. Add:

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

Save, then refresh the list under Customize → MCPs (or press the refresh button in Cascade's MCP list). By default, the agent asks for approval before calling an MCP tool.

Sources: [Devin Local Customizations](https://docs.windsurf.com/windsurf/cascade/mcp), [Cascade MCP configuration (also for the JetBrains plugin)](https://docs.devin.ai/windsurf/plugins/cascade/mcp)

## TRAE

In the IDE or Agent window, go to Settings → MCP. In the Agent window, select Local as the runtime environment: reel-lens runs on your computer, so it works in local and worktree tasks, not cloud tasks. Click Add → Create Manually, paste the block below and click Confirm:

```json
{
  "mcpServers": {
    "reel-lens": {
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"],
      "env": {
        "START_MCP_TIMEOUT_MS": "120000",
        "RUN_MCP_TIMEOUT_MS": "600000"
      }
    }
  }
}
```

Both timeout values in `env` are in milliseconds as strings (2 minutes to start, 10 minutes per tool call). If you replace `uvx` with its full path, `command` must not contain spaces, or parsing errors occur.

For a single project only, go to Settings → MCP in the IDE window, switch on Enable Project MCP, confirm in the popup, and save the same block in `.trae/mcp.json` under the project root.

Source: [Add MCP servers](https://docs.trae.ai/ide/add-mcp-servers)

## Gemini CLI

Since 18 June 2026, users of Google's free tier and Google One no longer get Gemini CLI: Antigravity CLI replaced it. If that is you, use [Antigravity](#antigravity).

```sh
gemini mcp add --scope user --timeout 600000 reel-lens uvx -- --python=3.13 reel-lens-mcp
```

Without `--scope user` the server goes into the current project only (`.gemini/settings.json`). Or add it to `~/.gemini/settings.json` yourself:

```json
{
  "mcpServers": {
    "reel-lens": {
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"],
      "timeout": 600000
    }
  }
}
```

`timeout` (milliseconds) covers three limits: connecting (default 60 seconds), listing the tools (10 seconds) and each tool call (10 minutes); the command above writes it. `/mcp` inside Gemini CLI shows whether reel-lens is connected.

Sources: [MCP servers with Gemini CLI](https://geminicli.com/docs/tools/mcp-server), [CLI cheatsheet](https://geminicli.com/docs/cli/cli-reference)

## Antigravity

Antigravity App, Antigravity CLI and Antigravity IDE read `~/.gemini/config/mcp_config.json` for all projects (or `.agents/mcp_config.json` for one workspace; the Antigravity SDK does not load these files automatically). Antigravity stops a tool call after 3 minutes by default (and waits up to 5 minutes to connect), so set `timeoutSeconds` to `600` (10 minutes for both):

```json
{
  "mcpServers": {
    "reel-lens": {
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"],
      "timeoutSeconds": 600
    }
  }
}
```

Or add reel-lens from the terminal with Antigravity CLI:

```sh
agy mcp add reel-lens -- uvx --python=3.13 reel-lens-mcp
```

`agy mcp add` writes to `~/.gemini/config/mcp_config.json`, but it does not set `timeoutSeconds`: add `"timeoutSeconds": 600` to the entry in that file, because downloading a long video can take more than 3 minutes.

`agy mcp list` or `/mcp` in Antigravity CLI shows whether reel-lens is connected. In the Antigravity App, manage servers under Plugins → Installed → MCP Servers (switch Settings → General → Interface Layout to Software Engineering if you use the Knowledge Work layout, which hides that section); in Antigravity IDE, open `…` at the top of the agent side panel → MCP Servers → Manage MCP Servers (View raw config opens `mcp_config.json`).

Source: [Model Context Protocol (MCP)](https://antigravity.google/docs/mcp)

## Qwen Code

```sh
qwen mcp add reel-lens uvx -- --python=3.13 reel-lens-mcp
```

This writes to `~/.qwen/settings.json` (user scope is the default). The file uses the same `mcpServers` block as [Gemini CLI](#gemini-cli). Current versions pick up changes to `settings.json` without a restart; if yours doesn't, restart it. Check with `/mcp`. In a folder you haven't trusted, Qwen Code connects no MCP server. `qwen mcp list` waits only 10 seconds for a server, so during the first download it can show reel-lens as disconnected: download everything first (see [Before you start](#before-you-start)). If reel-lens needs more than 30 seconds to start in a session, add `"discoveryTimeoutMs": 120000` to its entry.

Sources: [Connect Qwen Code to tools via MCP](https://qwenlm.github.io/qwen-code-docs/en/users/features/mcp), [the same page in the repository](https://github.com/QwenLM/qwen-code/blob/main/docs/users/features/mcp.md)

## JetBrains IDEs (Air, AI Assistant and Junie)

JetBrains is moving to **JetBrains Air**. AI Assistant gets no support or updates after 8 January 2027, and the Junie plugin inside the IDE is being retired (JetBrains' pages name different dates, the earliest 3 December 2026).

**JetBrains Air in IDEs** (IDE 2026.2 or newer; not in Android Studio): it is part of the IDE from 2026.3; in 2026.2, install the Air in IDEs plugin from the JetBrains Marketplace first. Then Settings (Ctrl+Alt+S) → AI → Air → MCP Servers → Edit MCPs opens `~/.jetbrains/mcp/mcp.json` (Windows: `%USERPROFILE%\.jetbrains\mcp\mcp.json`). Add the block below, save, reload the list, leave reel-lens switched on and click OK. It applies from the next session. Air's pages describe no time limit setting, so download everything first (see [Before you start](#before-you-start)).

**AI Assistant** (until it ends): Settings → Tools → AI Assistant → Model Context Protocol (MCP) → Add. Choose STDIO, paste the same block and set the server level to Global. If reel-lens is already in Claude Desktop, Import from Claude copies it.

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

**Junie CLI**, and Junie inside Air, read `~/.junie/mcp/mcp.json` for all projects (or `.junie/mcp/mcp.json` in one project; the old IDE plugin opens it with Settings → Tools → Junie → MCP Settings). Junie waits 60 seconds per request, including the start, so give reel-lens 10 minutes (`timeout` is in milliseconds, from 1000 to 3600000):

```json
{
  "mcpServers": {
    "reel-lens": {
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"],
      "timeout": 600000
    }
  }
}
```

Sources: [JetBrains Air in IDEs](https://www.jetbrains.com/help/air/air-in-ides-overview.html), [Air: MCP servers](https://www.jetbrains.com/help/air/air-in-ides-extend-agent-capabilities.html), [AI Assistant: Model Context Protocol](https://www.jetbrains.com/help/ai-assistant/mcp.html), [Junie](https://www.jetbrains.com/junie), [Junie: Add and configure MCP servers](https://junie.jetbrains.com/docs/junie-cli-mcp-configuration.html)

## Zed

Settings → AI → MCP Servers → Add Server → Add Local Server, or add it to your `settings.json` yourself (`zed: open settings file`). Zed calls MCP servers context servers. `timeout` sets the limit in seconds for MCP requests, including tool calls, for this server only (default 60, capped at 600):

```json
{
  "context_servers": {
    "reel-lens": {
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"],
      "env": {},
      "timeout": 600
    }
  }
}
```

Merge `context_servers` into the settings you already have. A green dot next to reel-lens under Settings → AI → MCP Servers means it is running.

Sources: [Model Context Protocol in Zed](https://zed.dev/docs/ai/mcp), [All settings: context servers](https://zed.dev/docs/reference/all-settings)

## Cline and Roo Code

**VS Code or JetBrains extension:** click the MCP Servers icon at the top of the Cline panel, open the Configure tab and click Configure MCP Servers. That opens `cline_mcp_settings.json`. Add:

```json
{
  "mcpServers": {
    "reel-lens": {
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"],
      "disabled": false,
      "autoApprove": []
    }
  }
}
```

**Cline CLI:**

```sh
cline mcp add reel-lens --yes -- uvx --python=3.13 reel-lens-mcp
```

If long videos time out, raise the request timeout for reel-lens in the MCP Servers view.

**Roo Code** uses the same `mcpServers` block in its global `mcp_settings.json` (MCP view → Edit Global MCP). It waits 60 seconds per tool call by default; `timeout` is in seconds, at most 3600:

```json
{
  "mcpServers": {
    "reel-lens": {
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"],
      "timeout": 600
    }
  }
}
```

Sources: [MCP in Cline](https://docs.cline.bot/mcp/configuring-mcp-servers), [Using MCP in Roo Code](https://docs.roocode.com/features/mcp/using-mcp-in-roo)

## Continue

MCP servers work in Continue's agent mode only. For one workspace, create `.continue/mcpServers/reel-lens.yaml`:

```yaml
name: reel-lens
version: 0.0.1
schema: v1
mcpServers:
  - name: reel-lens
    type: stdio
    command: uvx
    args:
      - "--python=3.13"
      - reel-lens-mcp
    connectionTimeout: 600000
```

Continue gives up on a server that hasn't connected within 20 seconds (read in its source code), so `connectionTimeout` (milliseconds) is set to 10 minutes; the same number also limits each tool call. Continue doesn't pass images from MCP tools on to the model (also read in its source code): expect the transcript and the video details but no still frames, and an "unsupported item" error line for each picture.

For all workspaces, add the `mcpServers` entry (without the first three lines) to `~/.continue/config.yaml` (Windows: `%USERPROFILE%\.continue\config.yaml`). The JSON block from [Claude Desktop](#claude-desktop) also works as a file in `.continue/mcpServers/`, but then with the 20-second limit.

Sources: [MCP in Continue](https://docs.continue.dev/customize/deep-dives/mcp), [config.yaml reference](https://docs.continue.dev/reference), [MCP connection code](https://github.com/continuedev/continue/blob/main/core/context/mcp/MCPConnection.ts), [tool call code](https://github.com/continuedev/continue/blob/main/core/tools/callTool.ts)

## LM Studio

Open the Program tab in the right sidebar, then Install → Edit mcp.json. The file is `~/.lmstudio/mcp.json` (Windows: `%USERPROFILE%\.lmstudio\mcp.json`). Add:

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

LM Studio starts the server when you save. Choose a model that supports tool calls and images. LM Studio asks before each tool call.

Sources: [Use MCP servers](https://lmstudio.ai/docs/app/mcp), [MCP in LM Studio](https://lmstudio.ai/blog/lmstudio-v0.3.17)

## Jan

Settings → MCP Servers → + Add MCP Server. Transport: STDIO, command: `uvx`, arguments: `--python=3.13` and `reel-lens-mcp`. Switch the server on; a green dot shows it is running. Jan waits 30 seconds for a tool call by default: set Tool call timeout on the same page to 600.

Jan Agent (a separate preview install) can add it from the command line too (`--active` switches it on; without it the server is added switched off):

```sh
jan cli mcp add reel-lens --command uvx --arg --python=3.13 --arg reel-lens-mcp --active
```

Sources: [MCP servers in Jan](https://docs.jan.ai/desktop/integrations/mcp-servers), [Jan Agent: MCP](https://docs.jan.ai/agent/mcp), [Jan CLI reference](https://docs.jan.ai/agent/cli), [Jan Agent: install](https://docs.jan.ai/agent/quickstart)

## AnythingLLM

Open the Agent Skills page once, so AnythingLLM creates `plugins/anythingllm_mcp_servers.json` in its storage folder: `~/Library/Application Support/anythingllm-desktop/storage` on macOS, `%APPDATA%\anythingllm-desktop\storage` on Windows, `~/.config/anythingllm-desktop/storage` on Linux (or click the version number at the top right, then Open storage). Add:

```json
{
  "mcpServers": {
    "reel-lens": {
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"],
      "anythingllm": { "timeout": 600 }
    }
  }
}
```

Then click Refresh on the Agent Skills page. AnythingLLM uses MCP tools in agent chats. Since version 1.20.0 it stops a tool call after 60 seconds unless `anythingllm.timeout` (in seconds) says otherwise.

Sources: [MCP compatibility](https://docs.anythingllm.com/mcp-compatibility/overview), [MCP on AnythingLLM Desktop](https://docs.anythingllm.com/mcp-compatibility/desktop), [Version 1.20.0](https://docs.anythingllm.com/changelog/v1.20.0), [Storage folder](https://docs.anythingllm.com/installation-desktop/storage)

## Cherry Studio

Settings → MCP → MCP Servers → Add → Import from JSON. Paste the block below and confirm:

```json
{
  "mcpServers": {
    "reel-lens": {
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"],
      "timeout": 600
    }
  }
}
```

`timeout` is in seconds; without it, a tool call stops after 60 seconds. For starting the server, Cherry Studio always waits at least 3 minutes.

Then enable the server and wait until its status is healthy; if the connection fails, its log shows why. Cherry Studio gives a server to no Agent on its own: open Work → the Agent's menu → Edit → MCP and enable reel-lens there.

Source: [MCP and External Tools](https://www.cherryai.com/docs/en/advanced-basic/extensions/mcp)

## Goose

Run `goose configure`, choose Add Extension → Command-line Extension, name it `reel-lens`, enter `uvx --python=3.13 reel-lens-mcp` as the command and 600 as the timeout. In goose Desktop, open the sidebar, click Extensions, then Add custom extension, choose the type Standard IO, enter the same command and set Timeout to 600.

Or edit `~/.config/goose/config.yaml` (Windows: `%APPDATA%\Block\goose\config\config.yaml`):

```yaml
extensions:
  reel-lens:
    type: stdio
    name: reel-lens
    enabled: true
    cmd: uvx
    args: ["--python=3.13", "reel-lens-mcp"]
    envs: {}
    env_keys: []
    timeout: 600
```

Restart goose after you have edited the file by hand.

Sources: [Using extensions](https://goose-docs.ai/docs/getting-started/using-extensions), [Configuration files](https://goose-docs.ai/docs/guides/config-files)

## OpenCode

```sh
opencode mcp add reel-lens --global -- uvx --python=3.13 reel-lens-mcp
```

Without `--global` it goes into the current project only. `opencode mcp list` shows whether it is connected. OpenCode waits 30 seconds for a server to start; to wait longer, edit `~/.config/opencode/opencode.json`:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "reel-lens": {
        "type": "local",
        "command": ["uvx", "--python=3.13", "reel-lens-mcp"],
        "timeout": { "startup": 120000 }
      }
    }
  }
}
```

This is the current format. Older versions put the server directly under `mcp`, without `servers`.

Before it sends your message, OpenCode waits at most 2 seconds for a server that is still starting. If reel-lens isn't ready by then, its tools come with a later message, so ask again; `timeout.startup` does not change that.

The npm package `opencode-ai` still installs OpenCode 1 (tried with 1.19.6), where `opencode mcp add` has no `--global` option, so the command above only prints its help and adds nothing. Without `--global`, OpenCode 1 writes the entry to your global configuration.

Sources: [MCP servers](https://opencode.ai/docs/mcp-servers/), [the same page in the repository](https://github.com/anomalyco/opencode/blob/dev/services/site/src/docs/content/mcp-servers.mdx)

## Kilo Code

The VS Code extension and the CLI read `~/.config/kilo/kilo.jsonc` (or `~/.config/kilo/kilo.json`) for all projects, and `kilo.jsonc` (or `kilo.json`) in your project root or `.kilo/kilo.jsonc` (or `.kilo/kilo.json`) for one project. Project settings take precedence over global ones. Kilo Code puts MCP servers under `mcp` instead of `mcpServers`:

```json
{
  "mcp": {
    "reel-lens": {
      "type": "local",
      "command": ["uvx", "--python=3.13", "reel-lens-mcp"],
      "enabled": true,
      "timeout": 600000
    }
  }
}
```

Without `timeout`, Kilo Code stops waiting after 30 seconds. The value is in milliseconds: 600000 is 10 minutes.

In the terminal, you can also run (not on the documentation page; tried with Kilo CLI 7.11.3):

```sh
kilo mcp add reel-lens -- uvx --python=3.13 reel-lens-mcp
```

This writes the entry to the global file without a `timeout`, so add `"timeout": 600000` to that file afterwards.

Check whether reel-lens is connected with `kilo mcp list` in the terminal (tried with Kilo CLI 7.11.3). In VS Code, review the server status under Settings → Agent Behaviour → MCP Servers.

Source: [Using MCP in Kilo Code](https://kilo.ai/docs/automate/mcp/using-in-kilo-code)

## Kiro and Amazon Q Developer

Run Kiro: Open user MCP config (JSON) from the Command Palette. That opens `~/.kiro/settings/mcp.json`, which applies to all workspaces (`.kiro/settings/mcp.json` applies to one). Add:

```json
{
  "mcpServers": {
    "reel-lens": {
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"],
      "disabled": false
    }
  }
}
```

Kiro reconnects when you save. Kiro CLI, the successor of the Amazon Q Developer CLI, reads the same file and can add it for you. Sign in first with `kiro-cli login`; Kiro's setup page expects that before you use the CLI.

```sh
kiro-cli mcp add --name reel-lens --command uvx --args --python=3.13 --args reel-lens-mcp --timeout 120000 --scope global
```

`--timeout 120000` sets the launch timeout in milliseconds (two minutes), giving the first start time to download reel-lens.

Sources: [MCP configuration](https://kiro.dev/docs/mcp/configuration/), [CLI commands](https://kiro.dev/docs/reference/cli-commands), [Setup and first run](https://kiro.dev/docs/cli/setup/)

## Warp

Settings → Agents → MCP servers → + Add. Paste:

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

Warp starts the server and lists it as running. You can also put the same block into `~/.warp/.mcp.json`; Warp starts servers from that file on its own.

Source: [Model Context Protocol (MCP) in Warp](https://docs.warp.dev/agents/capabilities/mcp)

## Factory Droid

```sh
droid mcp add reel-lens -- uvx --python=3.13 reel-lens-mcp
```

This writes to `~/.factory/mcp.json` for all projects; `.factory/mcp.json` in a project root is for a single project. Droid waits 30 seconds for a local server to start when nothing is set. To give reel-lens 2 minutes to start and 10 minutes per tool call, set `connectTimeout` and `timeout` (in milliseconds) in the file:

```json
{
  "mcpServers": {
    "reel-lens": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"],
      "connectTimeout": 120000,
      "timeout": 600000
    }
  }
}
```

Droid reloads automatically when `mcp.json` changes. Check whether reel-lens is connected with `droid mcp list` in the terminal or `/mcp` inside Droid. If `droid mcp list` says `No MCP servers configured.` although the file has some, the file has a typo: correct it before you run `droid mcp add`, which would replace the whole file.

Source: [Model Context Protocol (MCP)](https://docs.factory.ai/cli/configuration/mcp)

## Amp

```sh
amp mcp add reel-lens -- uvx --python=3.13 reel-lens-mcp
```

This writes to `~/.config/amp/settings.json` under `amp.mcpServers`:

```json
{
  "amp.mcpServers": {
    "reel-lens": {
      "command": "uvx",
      "args": ["--python=3.13", "reel-lens-mcp"]
    }
  }
}
```

An orb runs on a separate machine and does not read `~/.config/amp/settings.json` on your computer. A server in a project's `.amp/settings.json` requires approval before it runs, at the CLI prompt or with `amp mcp approve reel-lens`; servers in `~/.config/amp/settings.json` do not. Check the server's state with `amp mcp doctor`.

Source: [MCP](https://ampcode.com/docs/customize/mcp)

## Mistral Vibe

```sh
vibe mcp add reel-lens --transport stdio --command uvx --arg=--python=3.13 --arg reel-lens-mcp --startup-timeout-sec 120 --tool-timeout-sec 600
```

Keep the `=` in `--arg=--python=3.13`: with a space instead, Vibe 3.2.8 refused the command (tried on Linux without signing in; we did not try whether Vibe then starts reel-lens). Keep the last two options too: without them, Vibe waits only 10 seconds for a server to start and 60 seconds for a tool call. The command writes to `~/.vibe/config.toml` (Windows: `%USERPROFILE%\.vibe\config.toml`). You can also add the entry there by hand:

```toml
[[mcp_servers]]
name = "reel-lens"
transport = "stdio"
command = "uvx"
args = ["--python=3.13", "reel-lens-mcp"]
startup_timeout_sec = 120
tool_timeout_sec = 600
```

`/mcp` inside a Vibe session shows your servers.

Sources: [MCP servers](https://docs.mistral.ai/vibe/code/cli/mcp-servers), [Configuration](https://docs.mistral.ai/vibe/code/cli/configuration)

## Raycast

MCP in Raycast needs Raycast Pro, a paid plan. Run the Install MCP Server command (or Install New Server in Manage MCP Servers) and fill in the form: name `reel-lens`, transport Standard Input/Output, command `uvx`, arguments `--python=3.13` and `reel-lens-mcp` (separated by a space). Then press Install MCP Server; Raycast saves it and starts it. If Raycast can't find `uvx`, restart Raycast after you installed uv, or enter the full path (see [Before you start](#before-you-start)). Raycast's page describes no time limit setting. We have not tried it.

Source: [Model Context Protocol](https://manual.raycast.com/ai/model-context-protocol)

## Your app is missing?

Most other apps that can start a local MCP server take the same entry: a server named `reel-lens` with the command `uvx` and the arguments `--python=3.13` and `reel-lens-mcp`. If you got reel-lens running in another app, a pull request that adds it here is welcome.
