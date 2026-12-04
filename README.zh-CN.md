![reel-lens：一个发光的镜头把视频变成静态画面、音频和带时间戳的文字稿。让 Claude 看懂任何视频：TikTok、Instagram、YouTube、X 和本地文件，免费，在你的电脑上运行。](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · **简体中文** · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

# reel-lens 🎬 — 让 Claude 看视频

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**粘贴 TikTok、Instagram Reel、YouTube 视频或 X 帖子的链接，然后向 Claude 提问。**
reel-lens 是一个本地 [MCP](https://modelcontextprotocol.io) 服务器，为 Claude 提供理解视频所需的一切：

- 📝 **说了什么：** 带时间戳的文字稿，在你的电脑上用 [faster-whisper](https://github.com/SYSTRAN/faster-whisper) 生成
- 🖼️ **画面内容：** 覆盖整个视频的静态画面，也可以截取你指定的任意时刻
- 🏷️ **背景信息：** 作者、说明文字、日期、播放量和点赞数

免费，无需 API 密钥，不依赖云服务。一切都在你自己的电脑上运行。

> 本文是英文 README 的翻译。如有出入，以[英文版](README.md)为准。

```text
你：     这个 reel 里的诀窍是什么？https://www.instagram.com/reel/...
Claude: [watch_video] 作者演示了如何……在 0:12 可以看到……
```

## 支持的网站

**已测试**（Windows 11，2026 年 12 月）：TikTok、Instagram Reels、YouTube 和 X，均测试了下载、静态画面和文字稿。

**通过 yt-dlp 支持，我们未测试：** Facebook、Reddit、Vimeo、Twitch 剪辑、哔哩哔哩，以及 [yt-dlp 支持的所有其他网站](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)。有些帖子需要登录才能查看（我们测试中的一个 Reddit 视频就是如此）；请参阅[常见问题](#常见问题)。

本地视频文件同样可用（mp4、mov、m4v、mkv、webm、avi、3gp）。

## 快速开始

你需要安装 [uv](https://docs.astral.sh/uv/getting-started/installation/)（Windows：`winget install astral-sh.uv`，macOS：`brew install uv`）。reel-lens 自带 ffmpeg。

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp
```

**Claude Desktop**：把下面的内容加入 `claude_desktop_config.json`（Settings → Developer → Edit Config），然后重启 Claude Desktop：

```json
{
  "mcpServers": {
    "reel-lens": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/selim163/reel-lens-mcp", "reel-lens-mcp"]
    }
  }
}
```

如果 Claude Desktop 找不到 `uvx`，请改写为完整路径（Windows：`C:\\Users\\<你的用户名>\\.local\\bin\\uvx.exe`）。

同样的 JSON 也适用于 Cursor、VS Code、Windsurf 和其他 MCP 客户端。首次启动需要约一分钟，uv 会安装所有依赖。第一次生成文字稿时会下载一次 Whisper 模型（`small`：约 480 MB）；如果网络卡住，下载会从中断处继续。

> reel-lens 是本地（stdio）服务器：它可以在你电脑上的桌面应用和命令行中使用，不能在 Claude 手机应用或浏览器中的 claude.ai 上使用。

## 工具

| 工具 | 作用 |
|---|---|
| `watch_video(url, frames?, language?, transcribe?)` | 打开链接，返回元数据、说明文字、文字稿和静态画面 |
| `watch_file(path, frames?, language?, transcribe?)` | 对你电脑上的视频文件做同样的事，例如屏幕录像 |
| `frames_at(path, seconds)` | 获取指定时刻的静态画面，用来仔细查看细节 |

提问示例：

- *“总结这个 TikTok，并列出出现的所有商品。”*
- *“这个 reel 里的说法是真的吗？查一下文字稿。”*
- *“把这个视频里说的话翻译成中文。”*
- *“把这个 Short 里的菜谱连同用量写下来。”*
- *“再给我看一下 0:42 那一刻，屏幕上写的是什么？”*

## 速度如何？

在一台 Windows 11 电脑上测得，仅使用 CPU，默认模型 `small`：

| 视频 | 下载 | 文字稿 |
|---|---|---|
| 16 秒的 Instagram Reel | 3–5 秒 | 4 秒 |
| 41 秒的 X 视频 | 2–4 秒 | 4 秒 |
| 9 分 38 秒的 YouTube 视频（1080p） | 51 秒 | 130 秒 |

在电脑合成的德语测试语音上（53 秒，一次干净、一次加了强噪声），`small` 识别错了 0 % 和 4 % 的词，`medium` 为 1 % 和 3 %。`medium` 耗时是 2.5 倍，下载大小为 1.5 GB 而不是 480 MB。因此默认使用 `small`。遇到方言、语速快或有噪声的音频时，可以试试 `medium`。

## 配置

在 MCP 配置的 `env` 块中设置环境变量。

| 变量 | 默认值 | 含义 |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`、`base`、`small`、`medium`、`large-v3`。越大越准确，但越慢。 |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` 在安装了 CUDA 12 库时使用 NVIDIA 显卡，否则使用 CPU。也可设为 `cpu` 或 `cuda`。 |
| `REEL_LENS_WHISPER_COMPUTE` | `int8` | 计算精度；在 CPU 上 `int8` 最快 |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | 例如 `firefox`，用于需要登录的网站 |
| `REEL_LENS_COOKIES_FILE` | – | 也可以指定一个 `cookies.txt` 的路径 |
| `REEL_LENS_KEEP_HOURS` | `24` | 下载的视频在这么多小时后删除（`0` 表示保留） |
| `REEL_LENS_MAX_MINUTES` | `20` | 更长的视频会被拒绝 |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | 更大的文件不会下载 |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | 静态画面最长边的像素数 |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | 视频、文字稿和模型的存放位置（Windows：`%USERPROFILE%\.cache\reel-lens`） |

示例：

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## 常见问题

**出现 “login required” 或 “rate-limit”（Instagram、X、Reddit 等）** 在 Firefox 中登录该网站，并设置 `REEL_LENS_COOKIES_FROM_BROWSER=firefox`。在 Windows 上，yt-dlp 经常无法读取 Chrome 的 cookie。也可以自己保存视频，然后使用 `watch_file`。cookie 就是登录凭证：绝不要分享或提交 `cookies.txt`。

**某个网站突然不能用了** 网站经常变化，yt-dlp 会很快跟进。使用 uvx 时，运行一次 `uvx --refresh --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp` 即可获取最新版本。

**生成文字稿很慢** 使用 `REEL_LENS_WHISPER_MODEL=base`，或在 NVIDIA 显卡上设置 `REEL_LENS_WHISPER_DEVICE=cuda`（需要 NVIDIA 的 CUDA 12 和 cuDNN 9 库）。

**文字稿是乱的** 在只有音乐没有人声时，Whisper 有时会编造词语。reel-lens 会把这些行标记为 `(unsure)`，并提示 Claude 以画面和说明文字为准。

## 工作原理

```text
链接 ──► yt-dlp ──► 本地缓存中的视频 ──┬─► PyAV ───────────► 静态画面（JPEG）
                                       ├─► faster-whisper ─► 带时间戳的文字稿
                                       └─► 元数据 ─────────► 作者、说明文字、数据
                                               │
                                 MCP (stdio) ◄─┘──► Claude
```

除了下载本身，没有任何数据离开你的电脑。视频默认在 24 小时后删除；文字稿会被缓存，因此后续提问可以立即回答。

说明文字和文字稿来自陌生人。reel-lens 会把它们放在一个明确标注为“不可信数据”的区块中交给 Claude，这样视频里隐藏的指令只会被转述，而不会被执行。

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

[MIT](LICENSE)。各依赖项有各自的许可证（yt-dlp：Unlicense，faster-whisper：MIT，PyAV：BSD，Pillow：MIT-CMU，NumPy：BSD，MCP SDK：MIT）；imageio-ffmpeg 附带的 ffmpeg 二进制文件采用 LGPL/GPL。
