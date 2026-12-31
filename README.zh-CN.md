![reel-lens：一个发光的镜头把视频变成静态画面、音频和带时间戳的文字稿。让 Claude 看懂任何视频：TikTok、Instagram、YouTube、X 和本地文件，免费，在你的电脑上运行。](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · **简体中文** · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 — 让 Claude 和其他 AI 助手看视频

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**粘贴视频链接，你的 AI 助手就会看完视频并开始干活。**
把 TikTok、Instagram Reel、YouTube 视频和录屏变成代码、错误报告、菜谱和笔记。免费开源，无需 API 密钥：下载、截取画面和生成文字稿都在你自己的电脑上完成。

> 本文是英文 README 的翻译。如有出入，以[英文版](README.md)为准。

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
你：     看看这个 reel，照着做一个一模一样的应用：https://www.instagram.com/reel/...
Claude: [watch_video] 这个 reel 展示了一个习惯打卡应用，带周视图和连续打卡计数。
        0:12 添加了一个习惯，0:27 打开了深色模式。应用如下：……
```

*这是说明用法的示例，不是实际对话的记录。*

## 能用它做什么

- 🛠️ **做出视频里展示的东西：** 粘贴应用演示或编程教程的链接，然后说 *“看看这个，给我做一个一样的应用。”* Claude 能看到屏幕上发生的事，还能放大代码。
- 🐞 **把录屏变成错误报告：** 带时间点的复现步骤，以及能读出的错误信息（逐字照录）。
- 🍳 **从短视频里提取有用的内容：** 带用量的菜谱、训练计划、摘要、翻译或事实核查。

[可直接复制使用的视频分析提示词示例（英文）](docs/examples.md)

reel-lens 是一个本地 [MCP](https://modelcontextprotocol.io) 服务器，为 Claude 提供理解视频所需的一切：

- 📝 **说了什么：** 带时间戳的文字稿，在你的电脑上用 [faster-whisper](https://github.com/SYSTRAN/faster-whisper) 生成
- 🖼️ **画面内容：** 整个视频中每个场景一张静态画面，也可以截取你指定的任意时刻
- 🏷️ **背景信息：** 作者、说明文字、日期、播放量和点赞数

## 一条命令完成安装

电脑上装好 [uv](https://docs.astral.sh/uv/getting-started/installation/) 后，这条命令就能把 reel-lens 添加到 Claude Code：

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop（同样需要 uv）：下载[扩展](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb)并双击安装（[详情](#快速开始)）。不支持 Intel Mac，见[哪些电脑可用](docs/clients.md#which-computers-work)。

ChatGPT 桌面应用（同样需要 uv）：运行下面的命令，然后重启应用，在 Plugins → Personal 中用加号按钮添加 reel-lens：

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

之后，reel-lens 应该能在 Codex 对话中使用；如果订阅了付费的 ChatGPT，也应能在你电脑上运行的 Work 对话中使用。我们还没有在应用里测试过这条命令（[详情（英文）](docs/clients.md#chatgpt-desktop-app-and-codex)）。

Cursor，现名 Grok Build（同样需要 uv）：点击按钮，然后在 Cursor 中确认安装（[详情（英文）](docs/clients.md#cursor)）。

[![安装到 Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

VS Code 这里没有安装按钮：它的安装链接无法设置 reel-lens 在 Copilot 中所需的、更长的单次工具调用时限，因此请按照 [Copilot 的步骤](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli)（英文）配置。其他应用请参阅[配置指南](docs/clients.md)（英文）。

## 支持的应用和网站

**已测试**（2026 年 12 月 4 日，早期版本，Windows 11）：TikTok、Instagram Reels、YouTube 和 X，均测试了下载、静态画面和文字稿。网站经常改动，所以今天某个链接可能会失败。

**通过 yt-dlp 支持，我们未测试：** Facebook、Reddit、Vimeo、Twitch 剪辑、哔哩哔哩，以及 [yt-dlp 支持的所有其他网站](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)。有些帖子需要登录才能查看（我们测试中的一个 Reddit 视频就是如此）；请参阅[常见问题](#常见问题)。

本地视频和音频文件同样可用（mp4、mov、mkv、webm、avi、ts、wmv、gif、mp3、m4a、ogg、opus、wav、flac 等）。

**AI 应用：** 已在 Claude Code 和 Claude Desktop（Windows 11）上测试。能启动本地（stdio）MCP 服务器的应用就能启动 reel-lens。要用静态画面，应用还必须把图片交给能看图的模型。[配置指南](docs/clients.md)（英文）介绍了约 30 款应用，包括 ChatGPT 桌面应用（Codex）、Cursor、VS Code 中的 GitHub Copilot、Gemini CLI、Windsurf、Zed 和 LM Studio。在 Windows 版 Codex 桌面应用中，我们通过已连接的对话调用 `frames_at`，从返回的局部画面中读出了本地视频在 0:02 显示的错误信息。其他配置依据各厂商的官方文档整理，尚未实测。

## 快速开始

你需要安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)（Windows：`winget install astral-sh.uv`，macOS：`brew install uv`，Linux：`curl -LsSf https://astral.sh/uv/install.sh | sh`）。reel-lens 自带 ffmpeg。

Apple 芯片的 Mac 需要 macOS 14 或更高版本。在 Intel Mac 上，请先运行 `xcode-select --install` 和 `brew install openssl@3 rust`：uv 会从源码构建一个包（cryptography），首次启动需要几分钟。我们的自动测试会在 macOS 上启动 reel-lens 并取得静态画面；文字稿以及 Mac 上的 Claude Desktop 尚未测试。

YouTube 可选：[Deno](https://deno.com)（Windows：`winget install DenoLand.Deno`，macOS：`brew install deno`），或 Node.js 22 及以上。yt-dlp 用它来通过 YouTube 的 JavaScript 验证。没有它 YouTube 也能用，但可用的视频格式更少，而且 yt-dlp 预计情况会越来越差。其他网站不需要它。

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Claude Desktop（扩展）**：先安装 uv（见上文，Claude Desktop 用它启动 reel-lens），然后下载 [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb)，双击打开或拖进 Claude Desktop 窗口（也可以用 Settings → Desktop app → Extensions 旁的 Manage → Advanced settings → Install Extension…；旧版本中是 Settings → Extensions）。Claude Desktop 会显示带图标的 reel-lens，并在安装前征求你的确认；[配置](#配置) 中的选项会变成一个表单。扩展会自动让 yt-dlp 保持最新：它最多每 6 小时（检查失败后为 1 小时）在后台向 PyPI 查询一次是否有发布至少一天的更新版 yt-dlp，并在 Claude Desktop 下次启动时切换过去。扩展和下面的配置文件二选一，不要同时使用，否则每个工具都会出现两次。该扩展在 Intel Mac 上无法使用：它会安装最新的语音识别包，而这些包没有适用于 Intel Mac 的构建版本（通过解析依赖得出，未在 Intel Mac 上测试）。在这类电脑上请改用配置文件，见[哪些电脑可用](docs/clients.md#which-computers-work)。

**Claude Desktop（配置文件）**：把下面的内容加入 `claude_desktop_config.json`（Settings → Developer → Edit Config；如果没有 Developer 标签页，配置指南说明了文件在哪里），然后重启 Claude Desktop：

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

如果 Claude Desktop 找不到 `uvx`，请改写为完整路径（Windows：`C:\\Users\\<你的用户名>\\.local\\bin\\uvx.exe`）。

同样的 JSON 也适用于 Cursor、Windsurf 和许多其他 MCP 客户端。VS Code 中的 GitHub Copilot 需要另一个文件和更长的单次工具调用时限，见[配置指南](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli)（英文）。首次启动需要约一分钟，uv 会安装所有依赖。第一次生成文字稿时会下载一次 Whisper 模型（`small`：约 480 MB）；如果网络卡住，下载会从中断处继续。

> reel-lens 是本地（stdio）服务器：它在你的电脑上运行，由那台电脑上的桌面应用或命令行工具启动。Claude 手机应用和浏览器中的 claude.ai 无法自行启动它，我们也没有尝试过从那里使用。

## 让 AI 助手帮你安装

不想自己输入命令？把下面的提示词粘贴到 Claude Code 或其他编程助手中。它会检查 uv、安装 reel-lens，在修改安装以外的任何内容之前先征求你的同意，最后告诉你是否一切正常。提示词保留英文，以便在任何地方都能同样使用。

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

## 工具

| 工具 | 作用 |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | 打开链接，返回元数据、说明文字、文字稿和静态画面；链接包含多个视频时，用 `number` 选择另一个 |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | 对你电脑上的视频或音频文件做同样的事，例如屏幕录像或语音消息；`transcript_from` 获取长文字稿的剩余部分 |
| `frames_at(path, seconds?, crop?, between?)` | 获取指定时刻的静态画面，用来仔细查看细节；`crop` 可放大画面的一部分，例如用来看清很小的错误提示；`between` 把一整段视频显示为一张拼图上的最多 64 张小图，用来找出你说不出具体时间的瞬间 |

提问示例：

- *“看看这个 reel，照着它做一个一模一样的应用。”*
- *“总结这个 TikTok，并列出出现的所有商品。”*
- *“这个 reel 里的说法是真的吗？查一下文字稿。”*
- *“把这个视频里说的话翻译成中文。”*
- *“把这个 Short 里的菜谱连同用量写下来。”*
- *“再给我看一下 0:42 那一刻，屏幕上写的是什么？”*

**不生成文字稿的快速查看：** 对于屏幕录像或没有人声的视频，可以只要几张画面、不要文字稿，例如 *“用 6 张画面查看 C:\Videos\bug.mp4，不要文字稿。”* 因为不运行 Whisper，几秒钟就能得到回答。

**只要文字：** 对于演讲、播客和访谈，可以只要文字稿、不要画面。如果网站单独提供声音，reel-lens 就只下载声音。

**网站拒绝提供某一部分时：** 如果只拿到声音或只拿到画面，reel-lens 会使用这一部分，并在网站提供的情况下加上字幕或小幅预览图。这时回答会标明是部分结果，并说明缺少什么。

**视频已有字幕时：** 对于 10 分钟以上的视频，reel-lens 会在几处把字幕与声音对比，只有在这些地方吻合时才把它用作文字稿，这比自己转写快得多。否则由 reel-lens 自己转写声音。回答会注明来源，你也可以随时要求使用 reel-lens 自己转写的文字稿。

**从屏幕录像生成错误报告：** 提示词 `bug_report` 能把屏幕录像整理成错误报告：带时间戳的复现步骤、预期行为与实际行为，以及能从画面中读出的错误信息（逐字照录）；只短暂出现的信息可能会漏掉。Claude 会按指示放大画面来读小字，并把密码、电子邮件地址和其他个人信息替换为 `[redacted]`。在 Claude Code 中输入 `/mcp__reel-lens__bug_report`；其他支持 MCP 提示词的应用会在 reel-lens 下列出它。如果应用不支持提示词，直接这样问即可：*“把这段屏幕录像整理成错误报告：C:\Users\me\Videos\bug.mp4”*。

![在视频的第 2 秒，reel-lens 放大了导出 CSV 时一闪而过的报错信息。导出前需要至少选择一列。](docs/demo.gif)

*这张 GIF 中的提问和回答是为演示而编写的示例。视频帧和局部放大图均由 reel-lens 实际返回。*

## 速度如何？

2026 年 12 月初用早期版本在一台 Windows 11 电脑上测得，仅使用 CPU，默认模型 `small`。你的耗时会不一样：

| 视频 | 下载 | 文字稿 |
|---|---|---|
| 16 秒的 Instagram Reel | 3–5 秒 | 4 秒 |
| 41 秒的 X 视频 | 2–4 秒 | 4 秒 |
| 9 分 38 秒的 YouTube 视频（1080p） | 51 秒 | 130 秒 |

在电脑合成的德语测试语音上（53 秒，一次干净、一次加了强噪声），`small` 识别错了 0 % 和 4 % 的词，`medium` 为 1 % 和 3 %。`medium` 耗时是 2.5 倍，下载大小为 1.5 GB 而不是 480 MB。因此默认使用 `small`。真实语音更难：在人们朗读德语句子的录音上，small 模型识别错了约 8 % 的词。遇到方言、语速快或有噪声的音频时，可以试试 `medium`。

## 配置

在 MCP 配置的 `env` 块中设置环境变量。在 Claude Desktop 扩展中，同样的选项以表单形式提供。

| 变量 | 默认值 | 含义 |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`、`base`、`small`、`medium`、`large-v3`。越大越准确，但越慢。 |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` 在安装了 CUDA 12 库时使用 NVIDIA 显卡，否则使用 CPU。也可设为 `cpu` 或 `cuda`。 |
| `REEL_LENS_WHISPER_COMPUTE` | – | 计算精度。留空：`int8`，在我们测过的处理器上最快；如果电脑没有 `int8`（ARM 版 Windows），则用它现有的最快类型 |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | 例如 `firefox`，用于需要登录的网站。在 macOS 上读取 Safari 的 Cookie 时，启动 reel-lens 的应用可能需要“完全磁盘访问权限”。 |
| `REEL_LENS_COOKIES_FILE` | – | 也可以指定一个 `cookies.txt` 的路径 |
| `REEL_LENS_LOCAL_SERVERS` | – | 指向你自己网络的链接（路由器、家庭服务器、这台电脑）不会被打开。要观看自己服务器上的视频，请在这里填写它的地址或名称，例如 `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | 启动服务器和下载前清理已下载视频时使用的时限（小时）（`0` 表示保留） |
| `REEL_LENS_UPDATE_HOURS` | `24` | 下载链接时，reel-lens 每隔多少小时可以向 PyPI 查询一次自己的最新版本（`0` 表示从不） |
| `REEL_LENS_MAX_MINUTES` | `240` | 链接中更长的视频会被拒绝；对于你自己的文件，转写覆盖开头的这么多分钟（至少 720） |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | 更大的文件不会下载 |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | 静态画面最长边的像素数 |
| `REEL_LENS_REPLY_SECONDS` | `25` | 调用大约等文字稿这么久，然后带着已有内容返回；其余部分由 AI 随后索取。下载时间长的话可能更久。如果保持 25，在已知允许这样做的应用（如 Claude Code）里，索取其余部分的后续调用最长可等 2 分钟 |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | 视频、文字稿和模型的存放位置（Windows：`%USERPROFILE%\.cache\reel-lens`） |

示例：

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## 常见问题

**不确定哪里出了问题** 在终端中运行 `uvx --python=3.13 reel-lens-mcp --doctor`。它会列出 reel-lens 在你的电脑上找到的内容（yt-dlp、JavaScript 运行时、证书列表、缓存文件夹和 Whisper），并标出需要检查的项目。它不显示你的主文件夹、Cookie 或文件名，因此可以直接粘贴到 issue 中。加上 `--network` 后，它还会测试到 YouTube、Hugging Face 和 PyPI 的连接。

**出现 “login required” 或 “rate-limit”（Instagram、X、Reddit 等）** 如果出现 HTTP 429 错误或请求次数达到上限，请稍后重试。只有在网站要求登录时，才需要执行以下步骤。

在 Firefox 中登录该网站，并设置 `REEL_LENS_COOKIES_FROM_BROWSER=firefox`。在 Windows 上，yt-dlp 经常无法读取 Chrome 的 cookie。也可以自己保存视频，然后使用 `watch_file`。cookie 就是登录凭证：绝不要分享或提交 `cookies.txt`。

**某个网站突然不能用了** 网站经常变化，yt-dlp 会很快跟进。使用 uvx 时，运行一次 `uvx --python=3.13 --refresh reel-lens-mcp` 即可获取最新版本。

**安装因 `No solution found` 而中止** uv 选了一个太新的 Python（例如 3.15），而生成文字稿所需的 onnxruntime 还没有适用于它的安装包。请像上面的命令一样，用 `uvx --python=3.13 reel-lens-mcp` 启动 reel-lens。macOS 11 或 12 的 Intel Mac 需要另一个 Python 版本，见[配置指南](docs/clients.md#before-you-start)。

**yt-dlp 提示缺少 JavaScript 运行时（YouTube）** 安装 [Deno](https://deno.com) 或 Node.js 22 及以上，然后重启你的 MCP 客户端，让它能找到 `deno` 或 `node`；reel-lens 也会在它们的常用安装目录中查找。

**`certificate verify failed`** 代理、VPN、杀毒软件或公司网络用自己的证书重新签发了 HTTPS 证书。此时 reel-lens 还会用你的电脑信任的证书来校验，但从不关闭校验。如果仍然失败，请向网络管理方获取根证书（`.pem` 文件），并把 `SSL_CERT_FILE` 设为它的路径（写在 MCP 配置的 `env` 块中）。

**生成文字稿很慢** 使用 `REEL_LENS_WHISPER_MODEL=base`，或在 NVIDIA 显卡上设置 `REEL_LENS_WHISPER_DEVICE=cuda`（需要 NVIDIA 的 CUDA 12 和 cuDNN 9 库）。

**文字稿是乱的** 在只有音乐没有人声时，Whisper 有时会编造词语。reel-lens 会把这些行标记为 `(unsure)`，并提示 Claude 以画面和说明文字为准。

**部分话语没有出现在文字稿里** Whisper 每个视频只听一种语言，可能漏掉第二种语言或方言。reel-lens 会找出没有文字的语音，用那里听到的语言重新转写，并给这些行加上类似 `(de?)` 的标记：内容是大致的，也可能有误，方言会被写成标准语。仍然没有文字的语音会被指出位置，这样 Claude 会说明这部分缺失，而不是去猜。超过 10 分钟的视频只指出这类语音的位置（5 秒起），不再重新转写，因为在 CPU 上光是转写就要大约 2 分钟。检查在转写之后最多进行大约 90 秒；如果在较慢的电脑上时间不够，报告会说明有多少处没有检查。

## 工作原理

```text
链接 ──► yt-dlp ──► 本地缓存中的视频 ──┬─► PyAV ───────────► 静态画面（JPEG）
                                       ├─► faster-whisper ─► 带时间戳的文字稿
                                       └─► 元数据 ─────────► 作者、说明文字、数据
                                               │
                                 MCP (stdio) ◄─┘──► Claude
```

下载、截取画面和生成文字稿都在你的电脑上完成。你的 AI 客户端会收到画面、文字稿和元数据，并像聊天中的其他内容一样把它们发送给它的 AI 服务商。文字稿会缓存，方便后续提问。

## 隐私与限制

- **在你的电脑上运行：** 下载、截取画面和生成文字稿。reel-lens 没有自己的在线服务，也不收集使用数据。但它会用到其他服务：视频所在的网站以及存放视频文件的服务器（如果你设置了这些网站的 cookie，会带上它们）；Hugging Face，用于把每个模型下载一次（Whisper 和一个识别声音的 6 MB 小模型），Hugging Face 会因此得知你的 IP 地址和 reel-lens 的版本，如果你设置了 HF_TOKEN，还会收到你的 Hugging Face 令牌；以及 PyPI。uv 从 PyPI 下载 reel-lens 及其所需内容。你的应用用 `uvx` 启动 reel-lens 时，uv 会向 PyPI 查询包的版本；Claude Desktop 扩展检查 yt-dlp 更新时，uv 也会查询，最多每 6 小时一次（检查失败后为 1 小时）。用 `uv tool install reel-lens-mcp` 安装后，uv 每次启动时也会查询；用 `pip install reel-lens-mcp` 安装后，pip 会在首次启动时以及更新需要更多包之后查询，以获取其余的包。PyPI 会因此得知你的 IP 地址、包名和版本，以及 uv 的 User-Agent 中的 uv 和 Python 版本、你的操作系统和处理器类型；pip 会发送关于自身的同样信息，以及 OpenSSL 和 Rust 的版本。如果缺少 Python 3.13，uv 会从开发 uv 的公司 Astral 或从 GitHub 下载一次。下载链接时，reel-lens 自己也会向 PyPI 查询最新版本，每天最多一次，以便你得知有新版本或版本被撤回。PyPI 会因此得知你的 IP 地址，但不会得知有关你或视频的任何信息；`REEL_LENS_UPDATE_HOURS=0` 可关闭此功能。reel-lens 会关闭它所使用的微软库 onnxruntime 本会从 Linux 和 macOS 发送的报告。在 Windows 上，这个库仍可能在 Windows 自身的诊断功能中记录事件；微软能否收到它们，由你的 Windows 设置决定。
- **会发给你的 AI 服务商的：** 你的 AI 客户端会把画面、文字稿、元数据和本地文件路径（你的主文件夹写作 `~`）交给它的模型，就像聊天中的其他内容一样。不要用 reel-lens 处理你不愿在聊天中分享的录像。
- **不可信内容：** 说明文字、视频里说的话以及画面中出现的文字都可能来自其他人。reel-lens 会把它们标记为不可信内容，并要求 AI 转述其中的内容，但不要执行其中的指令。这能降低提示词注入的风险，但无法完全排除。
- **留在磁盘上的：** 服务器启动时和每次下载前，reel-lens 会尝试删除超过保留期限的已下载视频（默认为 24 小时，由 `REEL_LENS_KEEP_HOURS` 设置）。这些视频的文字稿会一并删除。你自己文件的文字稿（包括未完成的）和 Whisper 模型会一直保存在缓存文件夹中，直到你删除它。`uvx --python=3.13 reel-lens-mcp --clear-cache` 可一次删除其中能确认由 reel-lens 创建的所有视频和文字稿，并列出其余文件。
- **限制：** 默认只处理 4 小时、500 MB 以内的视频。静态画面选在画面发生变化的地方，几乎相同的瞬间会被省略（默认每个视频最多 4 到 12 张；如果想要等间隔的画面，直接说一声即可）。10 分钟及以上的视频则改为整段视频的最多 256 张小图，每张都标有时间。短暂的瞬间仍可能漏掉；可以用 `frames_at` 指定时刻查看。文字稿可能有错，尤其是在有音乐的时候。长视频的文字稿会分段返回：大约半分钟后，Claude 会收到画面和第一部分，其余部分由它自行获取。
- **登录：** 有些帖子需要登录才能查看。如果你进行设置，reel-lens 可以使用你自己浏览器里的登录状态（见[配置](#配置)），但它绝不会绕过登录或付费墙。

## 开发

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

测试可离线运行，并会自己生成测试视频。详见 [CONTRIBUTING.md](CONTRIBUTING.md)（英文）。欢迎提交 pull request！

**想借助 AI 助手参与贡献？** 在 [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) 中可以选择参与方式（报告问题、在自己的电脑上测试、小修复、新功能），每种方式都配有现成的提示词。[AGENTS.md](AGENTS.md) 能让任何 AI 编程助手为这个仓库做好准备。

## 负责任地使用

reel-lens 用于理解视频，而不是收集或传播视频。请只用于你有权访问的内容，尊重创作者的权利和所用网站的条款，不要分享下载的素材。如何使用由你自己负责。

## 许可证

[MIT](LICENSE) 适用于 reel-lens 本身。它安装的软件包和下载的模型各有自己的许可证，其中包括：yt-dlp：Unlicense；随 yt-dlp 一起安装的 mutagen：GPL-2.0-or-later；faster-whisper、CTranslate2、onnxruntime 和 MCP SDK：MIT；NumPy：BSD 及其他；Pillow：MIT-CMU；PyAV：BSD，但它的软件包包含 FFmpeg 以及 x264 和 x265 编码器，它们适用 GPL；imageio-ffmpeg：BSD，附带一个以 GPL 软件形式编译的 ffmpeg 程序。模型：Whisper：MIT；识别声音的 CED-tiny：按其作者发布的方式为 Apache-2.0。

## 支持

reel-lens 免费，并将一直免费。如果它为你节省了时间，你可以通过 [GitHub Sponsors](https://github.com/sponsors/selim163) 支持它的开发。在 GitHub 上点个星也很有帮助。
