![reel-lens: 빛나는 렌즈가 동영상을 정지 이미지, 오디오, 타임스탬프가 있는 자막으로 바꿉니다. Claude가 어떤 동영상이든 보게 하세요: TikTok, Instagram, YouTube, X, 로컬 파일, 무료이며 내 PC에서 실행됩니다.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · **한국어**

# reel-lens 🎬 — Claude가 동영상을 보게 하세요

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**TikTok, Instagram 릴스, YouTube 동영상, X 게시물 링크를 붙여 넣고 Claude에게 물어보세요.**
reel-lens는 Claude가 동영상을 이해하는 데 필요한 것을 제공하는 로컬 [MCP](https://modelcontextprotocol.io) 서버입니다:

- 📝 **말하는 내용:** 타임스탬프가 있는 자막. 내 컴퓨터에서 [faster-whisper](https://github.com/SYSTRAN/faster-whisper)로 만듭니다
- 🖼️ **보이는 내용:** 동영상 전체에서 뽑은 정지 이미지, 그리고 원하는 어느 순간이든
- 🏷️ **맥락:** 작성자, 캡션, 날짜, 조회수, 좋아요 수

무료이고, API 키도 클라우드 서비스도 필요 없습니다. 모든 것이 내 컴퓨터에서 실행됩니다.

> 이 문서는 영어 README의 번역입니다. 내용이 다를 경우 [영어 원문](README.md)이 우선합니다.

```text
나:     이 릴스의 비법이 뭐야? https://www.instagram.com/reel/...
Claude: [watch_video] 작성자는 ... 방법을 보여 줍니다. 0:12에서 ...을 볼 수 있습니다.
```

## 지원 사이트

**테스트 완료** (Windows 11, 2026년 12월): TikTok, Instagram 릴스, YouTube, X. 각각 다운로드, 정지 이미지, 자막을 확인했습니다.

**yt-dlp를 통해 지원, 직접 테스트하지 않음:** Facebook, Reddit, Vimeo, Twitch 클립, Bilibili, 그리고 [yt-dlp가 지원하는 다른 모든 사이트](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). 일부 게시물은 로그인해야 볼 수 있습니다(테스트에서는 Reddit 동영상이 그랬습니다). [문제 해결](#문제-해결)을 참고하세요.

로컬 동영상 파일도 사용할 수 있습니다(mp4, mov, m4v, mkv, webm, avi, 3gp).

## 빠른 시작

[uv](https://docs.astral.sh/uv/getting-started/installation/)가 필요합니다(Windows: `winget install astral-sh.uv`, macOS: `brew install uv`). ffmpeg는 reel-lens에 포함되어 있습니다.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp
```

**Claude Desktop**: 아래 내용을 `claude_desktop_config.json`(Settings → Developer → Edit Config)에 추가하고 Claude Desktop을 다시 시작하세요:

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

Claude Desktop이 `uvx`를 찾지 못하면 전체 경로를 적으세요(Windows: `C:\\Users\\<사용자 이름>\\.local\\bin\\uvx.exe`).

같은 JSON이 Cursor, VS Code, Windsurf 및 다른 MCP 클라이언트에서도 작동합니다. 처음 시작할 때는 uv가 모든 것을 설치하느라 1분 정도 걸립니다. 첫 자막을 만들 때 Whisper 모델을 한 번 내려받습니다(`small`: 약 480 MB). 연결이 멈추면 멈춘 지점부터 다시 내려받습니다.

> reel-lens는 로컬(stdio) 서버입니다. 내 컴퓨터의 데스크톱 앱과 명령줄에서 작동하며, Claude 모바일 앱이나 브라우저의 claude.ai에서는 작동하지 않습니다.

## 도구

| 도구 | 하는 일 |
|---|---|
| `watch_video(url, frames?, language?, transcribe?)` | 링크를 열어 메타데이터, 캡션, 자막, 정지 이미지를 반환 |
| `watch_file(path, frames?, language?, transcribe?)` | 내 컴퓨터의 동영상 파일(예: 화면 녹화)에 대해 같은 일을 수행 |
| `frames_at(path, seconds)` | 정확한 순간의 정지 이미지로 무언가를 자세히 보기 |

질문 예시:

- *"이 TikTok을 요약하고 나온 제품을 모두 나열해 줘."*
- *"이 릴스의 주장이 사실이야? 자막을 확인해 줘."*
- *"이 동영상에서 하는 말을 한국어로 번역해 줘."*
- *"이 Short에 나온 레시피를 분량과 함께 적어 줘."*
- *"0:42 장면을 다시 보여 줘. 화면에 뭐라고 쓰여 있어?"*

## 얼마나 빠른가요?

Windows 11 PC 한 대에서, CPU만 사용하고 기본 모델 `small`로 측정했습니다:

| 동영상 | 다운로드 | 자막 |
|---|---|---|
| 16초짜리 Instagram 릴스 | 3–5초 | 4초 |
| 41초짜리 X 동영상 | 2–4초 | 4초 |
| 9분 38초짜리 YouTube 동영상(1080p) | 51초 | 130초 |

컴퓨터로 합성한 독일어 테스트 음성(53초, 깨끗한 버전과 강한 잡음을 넣은 버전 각 1회)에서 `small`은 단어의 0 %와 4 %를, `medium`은 1 %와 3 %를 틀렸습니다. `medium`은 2.5배 오래 걸렸고 다운로드도 480 MB가 아니라 1.5 GB입니다. 그래서 기본값은 `small`입니다. 사투리, 빠른 말, 잡음이 많은 오디오에는 `medium`을 써 보세요.

## 설정

MCP 설정의 `env` 블록에서 환경 변수를 설정합니다.

| 변수 | 기본값 | 의미 |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. 클수록 정확하지만 느립니다. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto`는 CUDA 12 라이브러리가 설치되어 있으면 NVIDIA GPU를, 아니면 CPU를 사용합니다. `cpu` 또는 `cuda`로 지정할 수도 있습니다. |
| `REEL_LENS_WHISPER_COMPUTE` | `int8` | 계산 정밀도. CPU에서는 `int8`이 가장 빠름 |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | 예: `firefox`. 로그인이 필요한 사이트용 |
| `REEL_LENS_COOKIES_FILE` | – | 대신 `cookies.txt` 파일 경로 지정 |
| `REEL_LENS_KEEP_HOURS` | `24` | 내려받은 동영상을 이 시간이 지나면 삭제(`0`이면 보관) |
| `REEL_LENS_MAX_MINUTES` | `20` | 이보다 긴 동영상은 거부 |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | 이보다 큰 파일은 내려받지 않음 |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | 정지 이미지 긴 변의 픽셀 수 |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | 동영상, 자막, 모델을 저장하는 위치(Windows: `%USERPROFILE%\.cache\reel-lens`) |

예시:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## 문제 해결

**"login required" 또는 "rate-limit"가 나올 때(Instagram, X, Reddit 등)** Firefox에서 해당 사이트에 로그인하고 `REEL_LENS_COOKIES_FROM_BROWSER=firefox`를 설정하세요. Windows에서는 yt-dlp가 Chrome의 쿠키를 읽지 못하는 경우가 많습니다. 아니면 동영상을 직접 저장한 뒤 `watch_file`을 사용하세요. 쿠키는 로그인 정보입니다. `cookies.txt`를 절대 공유하거나 커밋하지 마세요.

**사이트가 갑자기 작동하지 않을 때** 사이트는 자주 바뀌지만 yt-dlp가 빠르게 따라갑니다. uvx를 쓴다면 `uvx --refresh --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp`를 한 번 실행해 최신 버전을 받으세요.

**자막 생성이 느릴 때** `REEL_LENS_WHISPER_MODEL=base`를 쓰거나, NVIDIA GPU에서 `REEL_LENS_WHISPER_DEVICE=cuda`를 쓰세요(NVIDIA의 CUDA 12와 cuDNN 9 라이브러리 필요).

**자막이 엉터리일 때** 말소리 없이 음악만 있으면 Whisper가 가끔 없는 말을 지어냅니다. reel-lens는 그런 줄에 `(unsure)` 표시를 하고, 정지 이미지와 캡션을 믿으라고 Claude에게 알려 줍니다.

## 작동 방식

```text
링크 ──► yt-dlp ──► 로컬 캐시의 동영상 ──┬─► PyAV ───────────► 정지 이미지(JPEG)
                                         ├─► faster-whisper ─► 타임스탬프가 있는 자막
                                         └─► 메타데이터 ─────► 작성자, 캡션, 통계
                                                 │
                                   MCP (stdio) ◄─┘──► Claude
```

다운로드 자체를 빼면 내 컴퓨터 밖으로 나가는 것은 없습니다. 동영상은 기본적으로 24시간 뒤 삭제되고, 자막은 캐시에 남아 이어지는 질문에 바로 답할 수 있습니다.

캡션과 자막은 낯선 사람이 쓴 것입니다. reel-lens는 이를 "신뢰할 수 없는 데이터"로 분명히 표시한 블록에 넣어 Claude에게 전달하므로, 동영상에 숨겨진 지시는 실행되지 않고 내용으로만 전달됩니다.

## 개발

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

테스트는 오프라인으로 실행되며 테스트용 영상도 스스로 만듭니다. 자세한 내용은 [CONTRIBUTING.md](CONTRIBUTING.md)(영어)를 보세요. 풀 리퀘스트를 환영합니다!

**AI 어시스턴트와 함께 돕고 싶나요?** [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant)에서 돕는 방법(문제 보고, 내 컴퓨터에서 테스트, 작은 수정, 새 기능)을 고를 수 있고, 방법마다 바로 쓸 수 있는 프롬프트가 있습니다. [AGENTS.md](AGENTS.md)는 어떤 AI 코딩 어시스턴트든 이 저장소에 맞게 준비시켜 줍니다.

## 책임 있는 사용

reel-lens는 동영상을 이해하기 위한 도구이지, 수집하거나 재배포하기 위한 도구가 아닙니다. 접근이 허용된 콘텐츠에만 사용하고, 창작자의 권리와 이용하는 사이트의 약관을 존중하며, 내려받은 자료를 공유하지 마세요. 사용에 대한 책임은 본인에게 있습니다.

## 라이선스

[MIT](LICENSE). 의존성마다 고유한 라이선스가 있습니다(yt-dlp: Unlicense, faster-whisper: MIT, PyAV: BSD, Pillow: MIT-CMU, NumPy: BSD, MCP SDK: MIT). imageio-ffmpeg에 포함된 ffmpeg 바이너리는 LGPL/GPL입니다.
