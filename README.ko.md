![reel-lens: 빛나는 렌즈가 동영상을 정지 이미지, 오디오, 타임스탬프가 포함된 전사문으로 바꿉니다. Claude가 어떤 동영상이든 보게 하세요: TikTok, Instagram, YouTube, X, 로컬 파일, 무료이며 내 PC에서 실행됩니다.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · **한국어** · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 — Claude와 다른 AI 어시스턴트가 동영상을 보게 하세요

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**동영상 링크를 붙여 넣으세요. AI 어시스턴트가 영상을 보고 바로 작업을 시작합니다.**
TikTok, Instagram 릴스, YouTube 동영상, 화면 녹화를 코드, 버그 리포트, 레시피, 메모로 바꿔 보세요. 무료 오픈 소스이고 API 키도 필요 없습니다. 다운로드, 정지 이미지 추출, 전사가 모두 내 컴퓨터에서 이루어집니다.

> 이 문서는 영어 README의 번역입니다. 내용이 다를 경우 [영어 원문](README.md)이 우선합니다.

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
나:     이 릴스를 보고 소개된 앱을 똑같이 만들어 줘: https://www.instagram.com/reel/...
Claude: [watch_video] 이 릴스는 주간 표와 연속 기록 카운터가 있는 습관 트래커를 보여 줍니다.
        0:12에 습관을 추가하고, 0:27에 다크 모드를 켭니다. 앱은 다음과 같습니다: ...
```

*작동 방식을 보여 주는 예시이며, 녹화한 실제 채팅이 아닙니다.*

## 이런 걸 할 수 있어요

- 🛠️ **영상에 나온 걸 그대로 만들기:** 앱 데모나 코딩 튜토리얼 링크를 붙여 넣고 *"이걸 보고 똑같은 앱을 만들어 줘."* 라고 하세요. Claude는 화면에서 무슨 일이 일어나는지 보고, 코드를 확대해서 볼 수도 있습니다.
- 🐞 **화면 녹화를 버그 리포트로 만들기:** 타임스탬프가 붙은 재현 단계와 읽을 수 있는 오류 메시지를 원문 그대로.
- 🍳 **릴스에서 쓸모 있는 부분만 뽑기:** 분량이 적힌 레시피, 운동 계획, 요약, 번역, 팩트 체크.

[복사해서 쓸 수 있는 동영상 분석 프롬프트 예시(영어)](docs/examples.md)

reel-lens는 Claude가 동영상을 이해하는 데 필요한 것을 제공하는 로컬 [MCP](https://modelcontextprotocol.io) 서버입니다:

- 📝 **말하는 내용:** 타임스탬프가 포함된 전사문. 내 컴퓨터에서 [faster-whisper](https://github.com/SYSTRAN/faster-whisper)로 만듭니다
- 🖼️ **보이는 내용:** 동영상 전체에서 장면마다 한 장씩 뽑은 정지 이미지와 원하는 시점의 정지 이미지
- 🏷️ **맥락:** 작성자, 캡션, 날짜, 조회수, 좋아요 수

## 명령어 하나로 설치

컴퓨터에 [uv](https://docs.astral.sh/uv/getting-started/installation/)가 있으면 이 명령어로 reel-lens를 Claude Code에 추가할 수 있습니다:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop(마찬가지로 uv 필요): [확장 프로그램](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb)을 내려받아 더블클릭하세요([자세히](#빠른-시작)). Intel Mac에서는 쓸 수 없습니다. [지원되는 컴퓨터](docs/clients.md#which-computers-work)를 참고하세요.

ChatGPT 데스크톱 앱(마찬가지로 uv 필요): 이 명령을 실행한 다음 앱을 다시 시작하고 Plugins → Personal에서 더하기 버튼으로 reel-lens를 추가하세요.

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

그러면 Codex 채팅에서, 그리고 유료 ChatGPT 요금제를 쓴다면 내 컴퓨터에서 실행되는 Work 채팅에서도 reel-lens를 쓸 수 있을 것입니다. 이 명령은 아직 앱에서 테스트하지 않았습니다([자세히(영어)](docs/clients.md#chatgpt-desktop-app-and-codex)).

Cursor, 지금 이름은 Grok Build(마찬가지로 uv 필요): 버튼을 클릭한 다음 Cursor에서 설치를 확인하세요([자세히(영어)](docs/clients.md#cursor)).

[![Cursor에 설치](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

여기에는 VS Code용 버튼이 없습니다. VS Code의 설치 링크로는 reel-lens가 Copilot에서 필요로 하는, 도구 호출당 더 긴 제한 시간을 설정할 수 없기 때문입니다. 대신 [Copilot 설정 단계](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli)(영어)를 따르세요. 다른 앱은 [설정 가이드](docs/clients.md)(영어)를 따르세요.

## 지원 앱과 사이트

**테스트 완료** (2026년 12월 4일, 초기 버전, Windows 11): TikTok, Instagram 릴스, YouTube, X. 각각 다운로드, 정지 이미지, 전사문을 확인했습니다. 사이트는 자주 바뀌므로 오늘은 링크가 실패할 수도 있습니다.

**yt-dlp를 통해 지원, 직접 테스트하지 않음:** Facebook, Reddit, Vimeo, Twitch 클립, Bilibili, 그리고 [yt-dlp가 지원하는 다른 모든 사이트](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). 일부 게시물은 로그인해야 볼 수 있습니다(테스트에서는 Reddit 동영상이 그랬습니다). [문제 해결](#문제-해결)을 참고하세요.

내 컴퓨터의 동영상과 음성 파일도 사용할 수 있습니다(mp4, mov, mkv, webm, avi, ts, wmv, gif, mp3, m4a, ogg, opus, wav, flac 등).

**AI 앱:** Claude Code와 Claude Desktop(Windows 11)에서 테스트했습니다. 로컬(stdio) MCP 서버를 실행할 수 있는 앱은 reel-lens를 실행할 수 있습니다. 정지 이미지를 쓰려면 앱이 이미지를 볼 수 있는 모델에 그 이미지를 전달할 수도 있어야 합니다. [설정 가이드](docs/clients.md)(영어)는 ChatGPT 데스크톱 앱(Codex), Cursor, VS Code의 GitHub Copilot, Gemini CLI, Windsurf, Zed, LM Studio 등 약 30개 앱을 다룹니다. Windows용 Codex 데스크톱 앱에서 이미 연결된 채팅으로 로컬 동영상의 0:02 지점을 확인했습니다. `frames_at`으로 잘라 낸 화면에서 오류 메시지를 읽을 수 있었습니다. 나머지 설정은 각 개발사의 공식 문서를 참고했으며 아직 직접 테스트하지 않았습니다.

## 빠른 시작

[uv](https://docs.astral.sh/uv/getting-started/installation/)가 필요합니다(Windows: `winget install astral-sh.uv`, macOS: `brew install uv`, Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`). ffmpeg는 reel-lens에 포함되어 있습니다.

Apple 실리콘 Mac에는 macOS 14 이상이 필요합니다. Intel Mac에서는 먼저 `xcode-select --install`과 `brew install openssl@3 rust`를 실행하세요. uv가 패키지 하나(cryptography)를 소스에서 빌드하므로 첫 실행에 몇 분이 걸립니다. 자동 테스트는 macOS에서 reel-lens를 실행해 정지 이미지를 받아 봅니다. 전사문과 Mac의 Claude Desktop은 아직 테스트하지 않았습니다.

YouTube용(선택): [Deno](https://deno.com) (Windows: `winget install DenoLand.Deno`, macOS: `brew install deno`) 또는 Node.js 22 이상. yt-dlp는 YouTube의 JavaScript 챌린지를 풀 때 둘 중 하나를 사용합니다. 둘 다 없어도 YouTube는 작동하지만 받을 수 있는 동영상 형식이 줄어들고, yt-dlp는 앞으로 더 나빠질 것으로 봅니다. 다른 사이트에는 필요하지 않습니다.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Claude Desktop(확장 프로그램)**: 먼저 uv를 설치하세요(위 참고, Claude Desktop이 uv로 reel-lens를 실행합니다). 그다음 [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb)를 내려받아 더블클릭하거나 Claude Desktop 창으로 끌어 놓으세요(또는 Settings → Desktop app → Extensions 옆의 Manage → Advanced settings → Install Extension…, 이전 버전에서는 Settings → Extensions). Claude Desktop은 reel-lens를 아이콘과 함께 보여 주고 설치 전에 확인을 요청합니다. [설정](#설정)의 항목은 입력 양식으로 나타납니다. 확장 프로그램은 yt-dlp를 스스로 최신 상태로 유지합니다. 6시간에 최대 한 번(확인에 실패하면 1시간 뒤에) 백그라운드에서 PyPI에 공개된 지 하루 이상 지난 새 yt-dlp가 있는지 확인하고, 다음에 Claude Desktop을 시작할 때 그 버전으로 바꿉니다. 확장 프로그램과 아래 설정 파일 중 하나만 사용하세요. 둘 다 사용하면 모든 도구가 두 번 나타납니다. Intel Mac에서는 확장 프로그램이 작동하지 않습니다. 확장 프로그램은 음성 인식용 최신 패키지를 설치하는데, 이 패키지에는 Intel Mac용 빌드가 없기 때문입니다(패키지 의존성을 해석해 확인했으며, 실제 Intel Mac에서는 테스트하지 않았습니다). 이런 컴퓨터에서는 [지원되는 컴퓨터](docs/clients.md#which-computers-work)에 설명된 대로 설정 파일을 사용하세요.

**Claude Desktop(설정 파일)**: 아래 내용을 `claude_desktop_config.json`(Settings → Developer → Edit Config, Developer 탭이 없으면 설정 가이드에 파일 위치가 나와 있습니다)에 추가하고 Claude Desktop을 다시 시작하세요:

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

Claude Desktop이 `uvx`를 찾지 못하면 전체 경로를 적으세요(Windows: `C:\\Users\\<사용자 이름>\\.local\\bin\\uvx.exe`).

같은 JSON이 Cursor, Windsurf 및 다른 많은 MCP 클라이언트에서도 작동합니다. VS Code의 GitHub Copilot에는 다른 파일과 도구 호출당 더 긴 제한 시간이 필요합니다. [설정 가이드](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli)(영어)를 참고하세요. 처음 시작할 때는 uv가 모든 것을 설치하느라 1분 정도 걸립니다. 처음 전사할 때 Whisper 모델을 한 번 내려받습니다(`small`: 약 480 MB). 연결이 멈추면 멈춘 지점부터 다시 내려받습니다.

> reel-lens는 로컬(stdio) 서버입니다. 내 컴퓨터에서 실행되며, 그 컴퓨터의 데스크톱 앱이나 명령줄 도구가 시작합니다. Claude 모바일 앱과 브라우저의 claude.ai는 스스로 이 서버를 시작할 수 없고, 거기에서 쓰는 방법은 시험해 보지 않았습니다.

## AI 어시스턴트로 설치하기

명령어를 직접 입력하고 싶지 않나요? 이 프롬프트를 Claude Code나 다른 코딩 에이전트에 붙여 넣으세요. uv를 확인하고 reel-lens를 설정하며, 설치 외의 변경을 하기 전에는 먼저 묻고, 마지막에 모두 잘 작동하는지 알려 줍니다. 어디서나 똑같이 작동하도록 프롬프트는 영어로 두었습니다.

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

## 도구

| 도구 | 하는 일 |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | 링크를 열어 메타데이터, 캡션, 전사문, 정지 이미지를 반환; 링크에 동영상이 여러 개면 `number`로 다른 동영상을 선택 |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | 내 컴퓨터의 동영상이나 음성 파일(예: 화면 녹화, 음성 메시지)에 대해 같은 일을 수행; `transcript_from`은 긴 전사문의 나머지를 가져옴 |
| `frames_at(path, seconds?, crop?, between?)` | 정확한 순간의 정지 이미지로 무언가를 자세히 보기. `crop`으로 화면 일부를 확대해 작은 오류 메시지도 읽을 수 있음. `between`은 한 구간 전체를 시트 한 장에 최대 64개의 작은 이미지로 보여 주어, 시각을 모르는 순간을 찾을 수 있음 |

프롬프트 예시:

- *"이 릴스를 보고 소개된 앱을 똑같이 만들어 줘."*
- *"이 TikTok을 요약하고 나온 제품을 모두 나열해 줘."*
- *"이 릴스의 주장이 사실이야? 전사문을 확인해 줘."*
- *"이 동영상에서 하는 말을 한국어로 번역해 줘."*
- *"이 Short에 나온 레시피를 분량과 함께 적어 줘."*
- *"0:42 장면을 다시 보여 줘. 화면에 뭐라고 쓰여 있어?"*

**전사 없이 빠르게 보기:** 화면 녹화나 말소리가 없는 영상은 정지 이미지 몇 장만, 전사 없이 요청하세요. 예: *"C:\Videos\bug.mp4를 정지 이미지 6장으로, 전사 없이 봐 줘."* Whisper가 실행되지 않으므로 몇 초 만에 답이 옵니다.

**말만 필요할 때:** 강연, 팟캐스트, 인터뷰는 정지 이미지 없이 전사문만 요청하세요. 사이트가 소리를 따로 제공하면 reel-lens는 소리만 내려받습니다.

**사이트가 일부를 거부할 때:** 소리만 또는 화면만 받아지면 reel-lens는 그 부분으로 작업하고, 사이트에 자막이나 작은 미리보기 이미지가 있으면 함께 씁니다. 이때 답변에는 부분 결과라는 표시와 무엇이 빠졌는지가 나옵니다.

**동영상에 이미 자막이 있을 때:** 10분 이상이면 reel-lens는 자막을 몇 군데에서 소리와 비교하고, 그곳에서 맞을 때만 전사문으로 씁니다. 직접 전사하는 것보다 훨씬 빠릅니다. 맞지 않으면 reel-lens가 소리를 직접 전사합니다. 답변에는 출처가 나오며, reel-lens가 직접 만든 전사문을 언제든지 요청할 수 있습니다.

**화면 녹화로 버그 리포트 만들기:** 프롬프트 `bug_report`는 화면 녹화를 버그 리포트로 바꿉니다. 타임스탬프가 붙은 재현 단계, 예상 동작과 실제 동작, 프레임에서 읽을 수 있는 오류 메시지(원문 그대로)가 들어갑니다. 잠깐만 나타나는 메시지는 놓칠 수 있습니다. Claude는 작은 글자를 확대해서 읽고 비밀번호, 이메일 주소 및 기타 개인 정보를 `[redacted]`로 바꾸도록 지시받습니다. Claude Code에서는 `/mcp__reel-lens__bug_report`를 입력하세요. MCP 프롬프트를 지원하는 다른 앱에서는 reel-lens 아래에 표시됩니다. 프롬프트를 지원하지 않는 앱에서는 이렇게 요청하면 됩니다: *"이 화면 녹화로 버그 리포트를 만들어 줘: C:\Users\me\Videos\bug.mp4"*.

![영상의 2초 지점에서 reel-lens가 CSV를 내보낼 때 잠깐 나타난 오류 메시지를 확대합니다. 내보내려면 열을 하나 이상 선택해야 합니다.](docs/demo.gif)

*이 GIF의 질문과 답변은 사용 방법을 보여 주기 위해 연출한 예시입니다. 동영상 프레임과 확대 이미지는 실제로 reel-lens에서 가져왔습니다.*

## 얼마나 빠른가요?

2026년 12월 초, 초기 버전으로 Windows 11 PC 한 대에서 CPU만 사용하고 기본 모델 `small`로 측정했습니다. 컴퓨터에 따라 시간은 다릅니다:

| 동영상 | 다운로드 | 전사 |
|---|---|---|
| 16초짜리 Instagram 릴스 | 3–5초 | 4초 |
| 41초짜리 X 동영상 | 2–4초 | 4초 |
| 9분 38초짜리 YouTube 동영상(1080p) | 51초 | 130초 |

컴퓨터로 합성한 독일어 테스트 음성(53초, 깨끗한 버전과 강한 잡음을 넣은 버전 각 1회)에서 `small`은 단어의 0 %와 4 %를, `medium`은 1 %와 3 %를 틀렸습니다. `medium`은 2.5배 오래 걸렸고 다운로드도 480 MB가 아니라 1.5 GB입니다. 그래서 기본값은 `small`입니다. 실제 말소리는 더 어렵습니다. 사람들이 독일어 문장을 소리 내어 읽은 녹음에서 small 모델은 단어의 약 8 %를 틀렸습니다. 사투리, 빠른 말, 잡음이 많은 오디오에는 `medium`을 써 보세요.

## 설정

MCP 설정의 `env` 블록에서 환경 변수를 설정합니다. Claude Desktop 확장 프로그램에서는 같은 설정을 입력 양식에서 바꿀 수 있습니다.

| 변수 | 기본값 | 의미 |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. 클수록 정확하지만 느립니다. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto`는 CUDA 12 라이브러리가 설치되어 있으면 NVIDIA GPU를, 아니면 CPU를 사용합니다. `cpu` 또는 `cuda`로 지정할 수도 있습니다. |
| `REEL_LENS_WHISPER_COMPUTE` | – | 계산 정밀도. 비어 있으면: `int8`(측정한 프로세서에서 가장 빠름). 컴퓨터에 `int8`이 없으면(ARM의 Windows) 그 컴퓨터에서 가장 빠른 방식 |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | 예: `firefox`. 로그인이 필요한 사이트용. macOS에서 Safari 쿠키를 읽으려면 reel-lens를 실행하는 앱에 전체 디스크 접근 권한이 필요할 수 있습니다. |
| `REEL_LENS_COOKIES_FILE` | – | 대신 `cookies.txt` 파일 경로 지정 |
| `REEL_LENS_LOCAL_SERVERS` | – | 내 네트워크(공유기, 홈 서버, 이 컴퓨터)로 향하는 링크는 열지 않음. 내 서버의 영상을 보려면 여기에 그 주소나 이름을 입력. 예: `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | 서버 시작 시와 다운로드 전에 내려받은 오래된 동영상을 정리하는 기준 시간(시간 단위) (`0`이면 보관) |
| `REEL_LENS_UPDATE_HOURS` | `24` | 링크를 다운로드하는 동안 reel-lens가 PyPI에 자신의 최신 버전을 물어볼 수 있는 간격(시간 단위) (`0`이면 묻지 않음) |
| `REEL_LENS_MAX_MINUTES` | `240` | 링크의 동영상은 이보다 길면 거부. 내 파일은 처음부터 이 시간(분)까지 전사(최소 720) |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | 이보다 큰 파일은 내려받지 않음 |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | 정지 이미지 긴 변의 픽셀 수 |
| `REEL_LENS_REPLY_SECONDS` | `25` | 호출이 전사문을 기다리는 대략의 시간. 이 시간이 지나면 그때까지의 내용으로 응답하고, 나머지는 AI가 이어서 요청함. 다운로드가 길면 시간이 더 걸릴 수 있음. 25로 두면, 나머지를 요청하는 이후 호출은 허용하는 것으로 알려진 앱(Claude Code 등)에서는 최대 2분까지 기다릴 수 있음 |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | 동영상, 전사문, 모델을 저장하는 위치(Windows: `%USERPROFILE%\.cache\reel-lens`) |

예시:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## 문제 해결

**무엇이 문제인지 모를 때** 터미널에서 `uvx --python=3.13 reel-lens-mcp --doctor`를 실행하세요. reel-lens가 컴퓨터에서 찾은 것(yt-dlp, JavaScript 런타임, 인증서 목록, 캐시 폴더, Whisper)을 보여 주고 확인이 필요한 항목을 표시합니다. 홈 폴더, 쿠키, 파일 이름은 표시하지 않으므로 결과를 이슈에 그대로 붙여 넣을 수 있습니다. `--network`를 붙이면 YouTube, Hugging Face, PyPI 연결도 확인합니다.

**"login required" 또는 "rate-limit"이 나올 때(Instagram, X, Reddit 등)** HTTP 429 오류가 발생하거나 요청 횟수 제한에 도달하면 잠시 기다렸다가 다시 시도하세요. 사이트에 로그인이 필요한 경우에만 아래 단계를 따르세요.

Firefox에서 해당 사이트에 로그인하고 `REEL_LENS_COOKIES_FROM_BROWSER=firefox`를 설정하세요. Windows에서는 yt-dlp가 Chrome의 쿠키를 읽지 못하는 경우가 많습니다. 아니면 동영상을 직접 저장한 뒤 `watch_file`을 사용하세요. 쿠키는 로그인 정보입니다. `cookies.txt`를 절대 공유하거나 커밋하지 마세요.

**사이트가 갑자기 작동하지 않을 때** 사이트는 자주 바뀌지만 yt-dlp가 빠르게 따라갑니다. uvx를 쓴다면 `uvx --python=3.13 --refresh reel-lens-mcp`를 한 번 실행해 최신 버전을 받으세요.

**설치가 `No solution found`로 멈출 때** uv가 너무 새로운 Python(예: 3.15)을 골랐는데, 전사문에 필요한 onnxruntime에는 아직 그 버전용 패키지가 없습니다. 위 명령처럼 `uvx --python=3.13 reel-lens-mcp`로 reel-lens를 시작하세요. macOS 11 또는 12의 Intel Mac에는 다른 Python이 필요합니다. [설정 가이드](docs/clients.md#before-you-start)를 참고하세요.

**yt-dlp가 JavaScript 런타임이 없다고 경고할 때(YouTube)** [Deno](https://deno.com) 또는 Node.js 22 이상을 설치하고, MCP 클라이언트가 `deno` 또는 `node`를 찾을 수 있도록 다시 시작하세요. reel-lens는 일반적인 설치 폴더도 찾아봅니다.

**`certificate verify failed`** 프록시, VPN, 백신 프로그램 또는 회사 네트워크가 자체 인증서로 HTTPS에 다시 서명하고 있습니다. 이때 reel-lens는 컴퓨터가 신뢰하는 인증서로도 인증서를 확인하며, 확인을 끄는 일은 없습니다. 그래도 실패하면 네트워크의 루트 인증서를 `.pem` 파일로 받아 `SSL_CERT_FILE`에 그 경로를 MCP 설정의 `env` 블록에서 지정하세요.

**전사가 느릴 때** `REEL_LENS_WHISPER_MODEL=base`를 쓰거나, NVIDIA GPU에서 `REEL_LENS_WHISPER_DEVICE=cuda`를 쓰세요(NVIDIA의 CUDA 12와 cuDNN 9 라이브러리 필요).

**전사문이 엉터리일 때** 말소리 없이 음악만 있으면 Whisper가 가끔 없는 말을 지어냅니다. reel-lens는 그런 줄에 `(unsure)` 표시를 하고, 정지 이미지와 캡션을 믿으라고 Claude에게 알려 줍니다.

**말한 내용 일부가 빠졌을 때** Whisper는 영상마다 한 가지 언어만 듣기 때문에 두 번째 언어나 방언을 건너뛸 수 있습니다. reel-lens는 글로 옮겨지지 않은 말을 찾아 그 부분에서 들리는 언어로 다시 전사하고, 그 줄에 `(de?)` 같은 표시를 붙입니다. 대략적인 내용이며 틀릴 수도 있고, 방언은 표준어로 나옵니다. 그래도 글이 없는 말은 위치를 알려 주므로 Claude가 추측하지 않고 빠졌다고 말합니다. 10분이 넘는 영상에서는 이런 말이 5초 이상일 때 위치만 알려 주고 다시 전사하지 않습니다. CPU에서는 전사만으로도 약 2분이 걸리기 때문입니다. 확인은 전사가 끝난 뒤 길어야 약 90초가 걸리며, 느린 컴퓨터에서 그 시간이 모자라면 확인하지 못한 곳이 몇 군데인지 보고서에 표시됩니다.

## 작동 방식

```text
링크 ──► yt-dlp ──► 로컬 캐시의 동영상 ──┬─► PyAV ───────────► 정지 이미지(JPEG)
                                         ├─► faster-whisper ─► 타임스탬프가 포함된 전사문
                                         └─► 메타데이터 ─────► 작성자, 캡션, 통계
                                                 │
                                   MCP (stdio) ◄─┘──► Claude
```

다운로드, 정지 이미지 추출, 전사는 내 컴퓨터에서 이루어집니다. AI 클라이언트는 정지 이미지, 전사문, 메타데이터를 받아 채팅의 다른 내용과 마찬가지로 AI 제공업체에 보냅니다. 후속 질문에 사용할 수 있도록 전사문은 캐시에 저장됩니다.

## 개인정보와 제한 사항

- **내 컴퓨터에서 실행:** 다운로드, 정지 이미지 추출, 전사. reel-lens는 자체 온라인 서비스가 없고 사용 데이터를 수집하지 않습니다. 다만 다음과 같은 다른 서비스를 사용합니다. 동영상의 웹사이트와 그 파일이 있는 서버(쿠키를 설정했다면 해당 쿠키와 함께), 모델을 각각 한 번씩 내려받기 위한 Hugging Face(Whisper와 소리를 인식하는 6 MB짜리 작은 모델), 그리고 PyPI입니다. 이때 Hugging Face는 사용자의 IP 주소와 reel-lens 버전을 알게 되고, HF_TOKEN을 설정했다면 Hugging Face 토큰도 받습니다. uv는 reel-lens와 필요한 것들을 PyPI에서 내려받습니다. uv는 앱이 `uvx`로 reel-lens를 시작할 때, 그리고 Claude Desktop 확장 프로그램이 yt-dlp 업데이트를 확인할 때(6시간에 최대 한 번, 확인에 실패하면 1시간 뒤에) PyPI에 패키지 버전을 묻습니다. `uv tool install reel-lens-mcp`로 설치한 경우에도 uv는 시작할 때마다 묻습니다. `pip install reel-lens-mcp`로 설치한 경우에는 나머지 패키지를 받기 위해 pip이 처음 시작할 때, 그리고 패키지가 더 필요한 업데이트 뒤에 묻습니다. 이때 PyPI는 사용자의 IP 주소, 패키지 이름과 버전, 그리고 uv의 User-Agent에 담긴 uv와 Python 버전, 운영 체제, 프로세서 종류를 알게 됩니다. pip도 자신에 대해 같은 정보를 보내며, OpenSSL과 Rust 버전도 함께 보냅니다. Python 3.13이 없으면 uv는 uv를 만든 회사인 Astral이나 GitHub에서 한 번 내려받습니다. reel-lens는 링크를 다운로드하는 동안 직접 PyPI에도 하루에 최대 한 번 자신의 최신 버전을 물어, 새 버전이나 철회된 버전이 있으면 알려 줍니다. 이때 PyPI는 사용자의 IP 주소를 알게 되지만 사용자나 동영상에 대해서는 아무것도 알 수 없습니다. `REEL_LENS_UPDATE_HOURS=0`으로 끌 수 있습니다. reel-lens는 사용 중인 Microsoft 라이브러리 onnxruntime이 Linux와 macOS에서 보냈을 보고를 끕니다. Windows에서는 이 라이브러리가 여전히 Windows 자체 진단 기능에 이벤트를 기록할 수 있으며, Microsoft가 이를 받을지는 Windows 설정에 달려 있습니다.
- **AI 제공업체로 가는 것:** AI 클라이언트는 정지 이미지, 전사문, 메타데이터, 로컬 파일 경로(홈 폴더는 `~`로 표시)를 채팅의 다른 내용과 마찬가지로 모델에 전달합니다. 채팅에서 공유하지 않을 녹화물에는 reel-lens를 쓰지 마세요.
- **신뢰할 수 없는 콘텐츠:** 캡션, 말한 내용, 정지 이미지에 보이는 글자는 제3자에게서 비롯될 수 있습니다. reel-lens는 이를 신뢰할 수 없는 콘텐츠로 표시하고, 내용은 보고하되 그 안의 지시는 따르지 말라고 AI에게 요청합니다. 이렇게 하면 프롬프트 인젝션 위험이 줄어들지만 완전히 막을 수는 없습니다.
- **디스크에 남는 것:** 서버를 시작할 때와 다운로드하기 전에 reel-lens는 보관 기간(`REEL_LENS_KEEP_HOURS`, 기본값 24시간)이 지난 내려받은 동영상을 삭제하려고 시도합니다. 해당 동영상의 전사문도 함께 삭제됩니다. 직접 가진 파일의 전사문(끝나지 않은 것도 포함)과 Whisper 모델은 캐시 폴더를 지울 때까지 남아 있습니다. `uvx --python=3.13 reel-lens-mcp --clear-cache`를 실행하면 그 안의 동영상과 전사문 가운데 reel-lens가 만든 것이 확실한 것을 한 번에 모두 삭제하고, 나머지는 이름을 알려 줍니다.
- **제한:** 기본적으로 4시간, 500 MB 이하의 동영상만 처리합니다. 정지 이미지는 화면이 바뀌는 곳에서 고르고, 거의 같은 순간은 뺍니다(기본적으로 동영상당 최대 4~12장. 일정한 간격의 이미지를 원하면 그렇게 요청하세요). 10분 이상인 동영상은 그 대신 동영상 전체를 담은 작은 이미지 최대 256장(각각 시각 표시)으로 전달됩니다. 그래도 짧은 순간은 빠질 수 있습니다. 그럴 때는 `frames_at`으로 요청하세요. 전사문에는 특히 음악이 나올 때 오류가 있을 수 있습니다. 긴 동영상의 전사문은 나누어 도착합니다. Claude는 약 30초 뒤에 이미지와 첫 부분을 받고, 나머지는 스스로 요청합니다.
- **로그인:** 일부 게시물은 로그인해야 볼 수 있습니다. 설정하면 reel-lens는 브라우저에 로그인된 내 계정을 사용할 수 있지만([설정](#설정) 참고), 로그인이나 유료 장벽을 우회하지는 않습니다.

## 개발

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

테스트는 오프라인으로 실행되며 테스트용 영상도 스스로 만듭니다. 자세한 내용은 [CONTRIBUTING.md](CONTRIBUTING.md)(영어)를 보세요. 풀 리퀘스트를 환영합니다!

**AI 어시스턴트와 함께 돕고 싶나요?** [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant)에서 돕는 방법(문제 보고, 내 컴퓨터에서 테스트, 작은 수정, 새 기능)을 고를 수 있고, 방법마다 바로 쓸 수 있는 프롬프트가 있습니다. [AGENTS.md](AGENTS.md)에는 AI 코딩 어시스턴트가 이 저장소에서 작업하는 데 필요한 지침이 담겨 있습니다.

## 책임 있는 사용

reel-lens는 동영상을 이해하기 위한 도구이지, 수집하거나 재배포하기 위한 도구가 아닙니다. 접근이 허용된 콘텐츠에만 사용하고, 창작자의 권리와 이용하는 사이트의 약관을 존중하며, 내려받은 자료를 공유하지 마세요. 사용에 대한 책임은 본인에게 있습니다.

## 라이선스

[MIT](LICENSE)는 reel-lens 자체에 적용됩니다. reel-lens가 설치하는 패키지와 내려받는 모델에는 각각 고유한 라이선스가 있으며, 그중에는 다음이 있습니다. yt-dlp: Unlicense. yt-dlp와 함께 오는 mutagen: GPL-2.0-or-later. faster-whisper, CTranslate2, onnxruntime, MCP SDK: MIT. NumPy: BSD 등. Pillow: MIT-CMU. PyAV: BSD이지만, 그 패키지에는 FFmpeg와, GPL이 적용되는 x264, x265 인코더가 들어 있습니다. imageio-ffmpeg: BSD이며, GPL 소프트웨어로 빌드한 ffmpeg 프로그램이 함께 들어 있습니다. 모델: Whisper: MIT. 소리를 인식하는 CED-tiny: 제작자가 배포한 대로 Apache-2.0.

## 후원

reel-lens는 무료이며 앞으로도 무료입니다. 시간을 아껴 주었다면 [GitHub Sponsors](https://github.com/sponsors/selim163)에서 개발을 후원할 수 있습니다. GitHub에서 별을 눌러 주는 것도 큰 도움이 됩니다.
