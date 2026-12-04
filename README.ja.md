![reel-lens：光るレンズが動画を静止画、音声、タイムスタンプ付きの文字起こしに変える。Claude にどんな動画でも見せよう：TikTok、Instagram、YouTube、X、ローカルファイル。無料で、あなたの PC 上で動作。](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · **日本語** · [한국어](README.ko.md)

# reel-lens 🎬 — Claude に動画を見せよう

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**TikTok、Instagram リール、YouTube 動画、X の投稿のリンクを貼って、Claude に質問するだけ。**
reel-lens はローカルで動く [MCP](https://modelcontextprotocol.io) サーバーで、Claude が動画を理解するために必要なものを渡します：

- 📝 **話している内容：** タイムスタンプ付きの文字起こし。[faster-whisper](https://github.com/SYSTRAN/faster-whisper) を使ってあなたのマシン上で作成
- 🖼️ **映っている内容：** 動画全体からの静止画と、指定した任意の瞬間の静止画
- 🏷️ **文脈：** 投稿者、キャプション、日付、再生数、いいね数

無料で、API キーもクラウドサービスも不要。すべてあなた自身のコンピューターで動きます。

> これは英語版 README の翻訳です。内容に違いがある場合は[英語版](README.md)が優先されます。

```text
あなた: このリールのコツは何？ https://www.instagram.com/reel/...
Claude: [watch_video] 投稿者は……のやり方を見せています。0:12 では……が見えます。
```

## 対応サイト

**テスト済み**（Windows 11、2026 年 12 月）：TikTok、Instagram リール、YouTube、X。いずれもダウンロード、静止画、文字起こしを確認済み。

**yt-dlp 経由（こちらでは未テスト）：** Facebook、Reddit、Vimeo、Twitch のクリップ、ビリビリ、そして [yt-dlp が対応するその他すべてのサイト](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)。ログインしないと見られない投稿もあります（テストでは Reddit の動画がそうでした）。[トラブルシューティング](#トラブルシューティング)を参照してください。

ローカルの動画ファイルも使えます（mp4、mov、m4v、mkv、webm、avi、3gp）。

## クイックスタート

[uv](https://docs.astral.sh/uv/getting-started/installation/) が必要です（Windows：`winget install astral-sh.uv`、macOS：`brew install uv`）。ffmpeg は reel-lens に同梱されています。

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp
```

**Claude Desktop**：次の内容を `claude_desktop_config.json`（Settings → Developer → Edit Config）に追加し、Claude Desktop を再起動します：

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

Claude Desktop が `uvx` を見つけられない場合は、フルパスを書いてください（Windows：`C:\\Users\\<ユーザー名>\\.local\\bin\\uvx.exe`）。

同じ JSON は Cursor、VS Code、Windsurf などの MCP クライアントでも使えます。初回起動は uv がすべてをインストールするため 1 分ほどかかります。最初の文字起こしで Whisper モデルを一度だけダウンロードします（`small`：約 480 MB）。接続が止まっても、ダウンロードは止まった所から再開します。

> reel-lens はローカル（stdio）サーバーです。お使いのコンピューター上のデスクトップアプリやコマンドラインで動作し、Claude のモバイルアプリやブラウザーの claude.ai では動作しません。

## ツール

| ツール | 機能 |
|---|---|
| `watch_video(url, frames?, language?, transcribe?)` | リンクを開き、メタデータ、キャプション、文字起こし、静止画を返す |
| `watch_file(path, frames?, language?, transcribe?)` | コンピューター上の動画ファイル（画面録画など）に対して同じことを行う |
| `frames_at(path, seconds)` | 指定した瞬間の静止画を返し、細部をよく見られるようにする |

質問の例：

- *「この TikTok を要約して、映っている商品をすべて挙げて。」*
- *「このリールの主張は本当？ 文字起こしを確認して。」*
- *「この動画で話している内容を日本語に訳して。」*
- *「この Short のレシピを分量付きで書き出して。」*
- *「0:42 の場面をもう一度見せて。画面には何と書いてある？」*

## 速さは？

Windows 11 の PC 1 台で、CPU のみ、デフォルトのモデル `small` で計測：

| 動画 | ダウンロード | 文字起こし |
|---|---|---|
| 16 秒の Instagram リール | 3–5 秒 | 4 秒 |
| 41 秒の X の動画 | 2–4 秒 | 4 秒 |
| 9 分 38 秒の YouTube 動画（1080p） | 51 秒 | 130 秒 |

コンピューターで合成したドイツ語のテスト音声（53 秒、ノイズなし 1 回と強いノイズあり 1 回）では、`small` の単語の誤りは 0 % と 4 %、`medium` は 1 % と 3 % でした。`medium` は 2.5 倍の時間がかかり、ダウンロードも 480 MB ではなく 1.5 GB です。そのため `small` をデフォルトにしています。方言、早口、ノイズの多い音声には `medium` を試してください。

## 設定

MCP 設定の `env` ブロックで環境変数を設定します。

| 変数 | デフォルト | 意味 |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`、`base`、`small`、`medium`、`large-v3`。大きいほど正確ですが遅くなります。 |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` は CUDA 12 ライブラリがインストールされていれば NVIDIA の GPU を、なければ CPU を使います。`cpu` または `cuda` も指定可能。 |
| `REEL_LENS_WHISPER_COMPUTE` | `int8` | 計算精度。CPU では `int8` が最速 |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | 例：`firefox`。ログインが必要なサイト向け |
| `REEL_LENS_COOKIES_FILE` | – | 代わりに `cookies.txt` へのパスを指定 |
| `REEL_LENS_KEEP_HOURS` | `24` | ダウンロードした動画をこの時間後に削除（`0` で保持） |
| `REEL_LENS_MAX_MINUTES` | `20` | これより長い動画は拒否 |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | これより大きいファイルはダウンロードしない |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | 静止画の長辺のピクセル数 |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | 動画、文字起こし、モデルの保存場所（Windows：`%USERPROFILE%\.cache\reel-lens`） |

例：

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## トラブルシューティング

**「login required」や「rate-limit」と出る（Instagram、X、Reddit など）** Firefox でそのサイトにログインし、`REEL_LENS_COOKIES_FROM_BROWSER=firefox` を設定してください。Windows では yt-dlp が Chrome の Cookie を読めないことがよくあります。または自分で動画を保存して `watch_file` を使ってください。Cookie はログイン情報です。`cookies.txt` は絶対に共有したりコミットしたりしないでください。

**あるサイトが急に使えなくなった** サイトはよく変わりますが、yt-dlp はすぐに追随します。uvx の場合は `uvx --refresh --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp` を一度実行すると最新版になります。

**文字起こしが遅い** `REEL_LENS_WHISPER_MODEL=base` を使うか、NVIDIA の GPU で `REEL_LENS_WHISPER_DEVICE=cuda` を使ってください（NVIDIA の CUDA 12 と cuDNN 9 のライブラリが必要）。

**文字起こしが意味不明** 話し声のない音楽では、Whisper が言葉をでっち上げることがあります。reel-lens はそうした行に `(unsure)` と印を付け、静止画とキャプションを頼りにするよう Claude に伝えます。

## 仕組み

```text
リンク ──► yt-dlp ──► ローカルキャッシュの動画 ──┬─► PyAV ───────────► 静止画（JPEG）
                                                 ├─► faster-whisper ─► タイムスタンプ付き文字起こし
                                                 └─► メタデータ ─────► 投稿者、キャプション、数値
                                                         │
                                           MCP (stdio) ◄─┘──► Claude
```

ダウンロードそのもの以外、あなたのマシンから外に出るものはありません。動画はデフォルトで 24 時間後に削除され、文字起こしはキャッシュされるので、続けての質問にもすぐ答えられます。

キャプションや文字起こしは見知らぬ人が書いたものです。reel-lens はそれらを「信頼できないデータ」とはっきり示したブロックに入れて Claude に渡すので、動画に隠された指示は実行されず、内容として報告されます。

## 開発

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

テストはオフラインで動き、テスト用の動画も自分で作ります。詳しくは [CONTRIBUTING.md](CONTRIBUTING.md)（英語）をご覧ください。プルリクエスト歓迎です！

**AI アシスタントと一緒に手伝いたい？** [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) で手伝い方（問題の報告、自分の PC でのテスト、小さな修正、新機能）を選べ、それぞれにすぐ使えるプロンプトがあります。[AGENTS.md](AGENTS.md) は、どんな AI コーディングアシスタントでもこのリポジトリに対応できるよう準備します。

## 責任ある利用

reel-lens は動画を理解するためのもので、収集や再配布のためのものではありません。アクセスが許可されたコンテンツにだけ使い、制作者の権利と利用するサイトの規約を尊重し、ダウンロードした素材を共有しないでください。使い方の責任はあなたにあります。

## ライセンス

[MIT](LICENSE)。依存関係にはそれぞれ独自のライセンスがあります（yt-dlp：Unlicense、faster-whisper：MIT、PyAV：BSD、Pillow：MIT-CMU、NumPy：BSD、MCP SDK：MIT）。imageio-ffmpeg に同梱される ffmpeg バイナリは LGPL/GPL です。
