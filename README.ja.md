![reel-lens：光るレンズが動画を静止画、音声、タイムスタンプ付きの文字起こしに変える。Claude にどんな動画でも見せよう：TikTok、Instagram、YouTube、X、ローカルファイル。無料で、あなたの PC 上で動作。](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · **日本語** · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 — Claude やほかの AI アシスタントに動画を見せよう

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**動画のリンクを貼るだけ。AI アシスタントが動画を見て、すぐに作業を始めます。**
TikTok、Instagram リール、YouTube 動画、画面録画から、コード、バグレポート、レシピ、メモを作れます。無料のオープンソースで、API キーも不要。ダウンロード、静止画の抽出、文字起こしはすべてあなた自身のコンピューターで行われます。

> これは英語版 README の翻訳です。内容に違いがある場合は[英語版](README.md)が優先されます。

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
あなた: このリールを見て、紹介されているアプリをそっくりそのまま作って。 https://www.instagram.com/reel/...
Claude: [watch_video] このリールでは、週ごとの表と連続記録カウンターがある習慣トラッカーを紹介しています。
        0:12 で習慣を追加し、0:27 でダークモードをオンにしています。アプリはこちらです：……
```

*仕組みを示すための例で、実際のチャットの記録ではありません。*

## できること

- 🛠️ **動画に映っているものを作る：** アプリのデモやプログラミングのチュートリアルを貼って *「これを見て、同じアプリを作って」* と頼むだけ。Claude は画面で何が起きているかを見て、コードを拡大して読むこともできます。
- 🐞 **画面録画をバグレポートにする：** タイムスタンプ付きの再現手順と、読み取れるエラーメッセージは一字一句そのまま。
- 🍳 **リールから役立つ部分だけを取り出す：** 分量入りのレシピ、トレーニングメニュー、要約、翻訳、ファクトチェック。

[コピーして使える動画分析用プロンプトの例（英語）](docs/examples.md)

reel-lens はローカルで動く [MCP](https://modelcontextprotocol.io) サーバーで、Claude が動画を理解するために必要なものを渡します：

- 📝 **話している内容：** タイムスタンプ付きの文字起こし。[faster-whisper](https://github.com/SYSTRAN/faster-whisper) を使ってあなたのマシン上で作成
- 🖼️ **映っている内容：** 動画全体からシーンごとに 1 枚ずつの静止画と、指定した任意の瞬間の静止画
- 🏷️ **周辺情報：** 投稿者、キャプション、日付、再生数、いいね数

## コマンド 1 つでインストール

[uv](https://docs.astral.sh/uv/getting-started/installation/) が入っていれば、このコマンドで reel-lens を Claude Code に追加できます：

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop（こちらも uv が必要）：[拡張機能](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb)をダウンロードしてダブルクリックします（[詳しくはこちら](#クイックスタート)）。Intel Mac では使えません。[動作するコンピューター](docs/clients.md#which-computers-work)を参照してください。

ChatGPT デスクトップアプリ（こちらも uv が必要）：次のコマンドを実行してからアプリを再起動し、Plugins → Personal のプラスボタンで reel-lens を追加します。

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

その後、reel-lens は Codex のチャットと、有料の ChatGPT プランであれば、お使いのコンピューター上で動く Work のチャットで使えるはずです。このコマンドはアプリではまだテストしていません（[詳細（英語）](docs/clients.md#chatgpt-desktop-app-and-codex)）。

Cursor、現在の名称は Grok Build（こちらも uv が必要）：ボタンをクリックし、Cursor でインストールを確定します（[詳細（英語）](docs/clients.md#cursor)）。

[![Cursor にインストール](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

ここには VS Code 用のボタンはありません。VS Code のインストールリンクでは、reel-lens が Copilot で必要とする、ツール呼び出しごとの長めの制限時間を設定できないためです。代わりに[Copilot の手順](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli)（英語）に従ってください。その他のアプリは[セットアップガイド](docs/clients.md)（英語）を参照してください。

## 対応アプリと対応サイト

**テスト済み**（2026 年 12 月 4 日、初期のバージョン、Windows 11）：TikTok、Instagram リール、YouTube、X。いずれもダウンロード、静止画、文字起こしを確認済み。サイトはよく変わるため、今日はリンクが失敗することもあります。

**yt-dlp 経由（こちらでは未テスト）：** Facebook、Reddit、Vimeo、Twitch のクリップ、ビリビリ、そして [yt-dlp が対応するその他すべてのサイト](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)。ログインしないと見られない投稿もあります（テストでは Reddit の動画がそうでした）。[トラブルシューティング](#トラブルシューティング)を参照してください。

コンピューター上の動画や音声のファイルも使えます（mp4、mov、mkv、webm、avi、ts、wmv、gif、mp3、m4a、ogg、opus、wav、flac など）。

**AI アプリ：** Claude Code と Claude Desktop（Windows 11）でテスト済み。ローカル（stdio）の MCP サーバーを起動できるアプリなら、reel-lens を起動できます。静止画を使うには、画像を読めるモデルにアプリが画像を渡すことも必要です。[セットアップガイド](docs/clients.md)（英語）では、ChatGPT デスクトップアプリ（Codex）、Cursor、VS Code の GitHub Copilot、Gemini CLI、Windsurf、Zed、LM Studio など約 30 のアプリを紹介しています。Windows 版 Codex デスクトップアプリの接続済みのチャットで、ローカル動画の 0:02 の画像を `frames_at` で切り出し、エラーメッセージを読み取れました。その他の設定は各社の公式ドキュメントに基づくもので、動作は未確認です。

## クイックスタート

[uv](https://docs.astral.sh/uv/getting-started/installation/) が必要です（Windows：`winget install astral-sh.uv`、macOS：`brew install uv`、Linux：`curl -LsSf https://astral.sh/uv/install.sh | sh`）。ffmpeg は reel-lens に同梱されています。

Apple シリコン搭載の Mac では macOS 14 以降が必要です。Intel Mac では先に `xcode-select --install` と `brew install openssl@3 rust` を実行してください。uv が 1 つのパッケージ (cryptography) をソースからビルドするため、初回起動に数分かかります。自動テストでは macOS で reel-lens を起動して静止画を取得しています。文字起こしと Mac の Claude Desktop はまだテストしていません。

YouTube 用（任意）：[Deno](https://deno.com)（Windows：`winget install DenoLand.Deno`、macOS：`brew install deno`）または Node.js 22 以降。yt-dlp は YouTube の JavaScript チャレンジを解くのにそのどちらかを使います。どちらもなくても YouTube は使えますが、選べる動画形式が少なくなり、yt-dlp によると今後さらに悪化する見込みです。ほかのサイトには不要です。

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Claude Desktop（拡張機能）**：先に uv をインストールしてください（上記参照。Claude Desktop は uv で reel-lens を起動します）。そのうえで [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) をダウンロードしてダブルクリックするか、Claude Desktop のウィンドウにドラッグします（または Settings → Desktop app → Extensions の横の Manage → Advanced settings → Install Extension…。古いバージョンでは Settings → Extensions）。Claude Desktop は reel-lens をアイコン付きで表示し、インストール前に確認を求めます。[設定](#設定) の項目はフォームとして表示されます。拡張機能は yt-dlp を自動で最新に保ちます。最大で 6 時間に 1 回（確認に失敗したときは 1 時間後に）バックグラウンドで PyPI に、公開から 1 日以上たった新しい yt-dlp があるかを問い合わせ、次に Claude Desktop を起動したときにそのバージョンに切り替えます。拡張機能か下の設定ファイルのどちらか一方だけを使ってください。両方使うと各ツールが二重に表示されます。Intel Mac では拡張機能は動作しません。拡張機能は音声認識の最新パッケージをインストールしますが、それらには Intel Mac 向けのビルドがないためです（パッケージの依存関係を解決して確認したもので、実機ではテストしていません）。これらのコンピューターでは、[動作するコンピューター](docs/clients.md#which-computers-work)の説明どおり設定ファイルを使ってください。

**Claude Desktop（設定ファイル）**：次の内容を `claude_desktop_config.json`（Settings → Developer → Edit Config。Developer タブがない場合は、セットアップガイドにファイルの場所が書かれています）に追加し、Claude Desktop を再起動します：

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

Claude Desktop が `uvx` を見つけられない場合は、フルパスを書いてください（Windows：`C:\\Users\\<ユーザー名>\\.local\\bin\\uvx.exe`）。

同じ JSON は Cursor、Windsurf をはじめ多くの MCP クライアントでも使えます。VS Code の GitHub Copilot には別のファイルと、ツール呼び出しごとの長めの制限時間が必要です。[セットアップガイド](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli)（英語）を参照してください。初回起動は uv がすべてをインストールするため 1 分ほどかかります。最初の文字起こしで Whisper モデルを一度だけダウンロードします（`small`：約 480 MB）。接続が止まっても、ダウンロードは止まった所から再開します。

> reel-lens はローカル（stdio）サーバーです。お使いのコンピューター上で動作し、そのコンピューターのデスクトップアプリかコマンドラインツールが起動します。Claude のモバイルアプリとブラウザーの claude.ai は、それだけでは起動できません。そこからの利用は試していません。

## AI アシスタントにインストールしてもらう

コマンドを入力したくない場合は、このプロンプトを Claude Code などのコーディングエージェントに貼り付けてください。uv を確認して reel-lens をセットアップし、セットアップ以外の変更をする前には確認を取り、最後にすべて動作しているかを教えてくれます。どこでも同じように動くよう、プロンプトは英語のままにしています。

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

## ツール

| ツール | 機能 |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | リンクを開き、メタデータ、キャプション、文字起こし、静止画を返す。リンクに複数の動画がある場合は `number` で別の動画を選べる |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | コンピューター上の動画や音声のファイル（画面録画やボイスメッセージなど）に対して同じことを行う。`transcript_from` で長い文字起こしの続きを取得する |
| `frames_at(path, seconds?, crop?, between?)` | 指定した瞬間の静止画を返し、細部をよく見られるようにする。`crop` で画面の一部を拡大でき、小さなエラーメッセージも読める。`between` は区間全体を 1 枚のシートに並べた最大 64 枚の小さな画像で示し、時刻がわからない場面を探せる |

プロンプトの例：

- *「このリールを見て、紹介されているアプリをそっくりそのまま作って。」*
- *「この TikTok を要約して、映っている商品をすべて挙げて。」*
- *「このリールの主張は本当？ 文字起こしを確認して。」*
- *「この動画で話している内容を日本語に訳して。」*
- *「この Short のレシピを分量付きで書き出して。」*
- *「0:42 の場面をもう一度見せて。画面には何と書いてある？」*

**文字起こしなしでさっと確認：** 画面録画や話し声のない動画では、静止画を数枚だけ、文字起こしなしで頼みましょう。例：*「C:\Videos\bug.mp4 を静止画 6 枚、文字起こしなしで見て。」* Whisper が動かないので、数秒で答えが返ってきます。

**言葉だけがほしいとき：** 講演、ポッドキャスト、インタビューでは、静止画なしで文字起こしだけを頼みましょう。サイトが音声を別に提供していれば、reel-lens は音声だけをダウンロードします。

**サイトが一部を拒否したとき：** 音声だけ、または映像だけが届いた場合、reel-lens はその部分を使い、サイトに字幕や小さなプレビュー画像があればそれも加えます。その回答には部分的な結果であることと、何が欠けているかが示されます。

**動画にすでに字幕があるとき：** 10 分以上の動画では、reel-lens は字幕を数か所で音声と比べ、そこで合っている場合だけ文字起こしとして使います。音声から文字起こしするよりずっと速く済みます。合わなければ、reel-lens が音声を文字起こしします。回答には出どころが示され、reel-lens 自身の文字起こしもいつでも頼めます。

**画面録画からバグレポート:** プロンプト `bug_report` は画面録画をバグレポートにまとめます。タイムスタンプ付きの再現手順、期待される動作と実際の動作、画像から読み取れるエラーメッセージ（原文どおり）が含まれます。一瞬だけ表示されるメッセージは見落とすことがあります。Claude には、小さな文字は拡大して読み、パスワードやメールアドレスなどの個人情報を `[redacted]` に置き換えるよう指示されます。Claude Code では `/mcp__reel-lens__bug_report` と入力します。MCP プロンプトに対応した他のアプリでは reel-lens の下に表示されます。プロンプトに対応していない場合は、*「この画面録画からバグレポートを作って: C:\Users\me\Videos\bug.mp4」* と頼むだけで構いません。

![動画の2秒地点で、CSVのエクスポート時に一瞬だけ表示されたエラーメッセージをreel-lensが拡大します。エクスポートするには、列を少なくとも1つ選択する必要があります。](docs/demo.gif)

*このGIFの質問と回答は、使い方を説明するために用意した例です。動画のフレームと拡大画像は、実際にreel-lensで取得したものです。*

## 速さは？

2026 年 12 月初め、初期のバージョンを使い、Windows 11 の PC 1 台で、CPU のみ、デフォルトのモデル `small` で計測しました。お使いの環境では時間が異なります：

| 動画 | ダウンロード | 文字起こし |
|---|---|---|
| 16 秒の Instagram リール | 3–5 秒 | 4 秒 |
| 41 秒の X の動画 | 2–4 秒 | 4 秒 |
| 9 分 38 秒の YouTube 動画（1080p） | 51 秒 | 130 秒 |

コンピューターで合成したドイツ語のテスト音声（53 秒、ノイズなし 1 回と強いノイズあり 1 回）では、`small` の単語の誤りは 0 % と 4 %、`medium` は 1 % と 3 % でした。`medium` は 2.5 倍の時間がかかり、ダウンロードも 480 MB ではなく 1.5 GB です。そのため `small` をデフォルトにしています。実際の話し声はもっと難しく、人がドイツ語の文を読み上げた録音では、small モデルは単語の約 8 % を間違えました。方言、早口、ノイズの多い音声には `medium` を試してください。

## 設定

MCP 設定の `env` ブロックで環境変数を設定します。Claude Desktop の拡張機能では、同じ設定をフォームで変更できます。

| 変数 | デフォルト | 意味 |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`、`base`、`small`、`medium`、`large-v3`。大きいほど正確ですが遅くなります。 |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` は CUDA 12 ライブラリがインストールされていれば NVIDIA の GPU を、なければ CPU を使います。`cpu` または `cuda` も指定可能。 |
| `REEL_LENS_WHISPER_COMPUTE` | – | 計算精度。空の場合：`int8`（測定したプロセッサーでは最速）。コンピューターに `int8` がない場合（ARM 版 Windows）は、使える中で最速の型 |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | 例：`firefox`。ログインが必要なサイト向け。macOS で Safari の Cookie を読み取るには、reel-lens を起動するアプリにフルディスクアクセスの許可が必要な場合があります。 |
| `REEL_LENS_COOKIES_FILE` | – | 代わりに `cookies.txt` へのパスを指定 |
| `REEL_LENS_LOCAL_SERVERS` | – | 自分のネットワーク内（ルーター、自宅サーバー、このコンピューター）へのリンクは開かない。自分のサーバーの動画を見るには、そのアドレスか名前をここに指定（例: `192.168.1.20`） |
| `REEL_LENS_KEEP_HOURS` | `24` | サーバー起動時とダウンロード前に、ダウンロード済みの古い動画を削除する際の基準時間（時間単位）（`0` で保持） |
| `REEL_LENS_UPDATE_HOURS` | `24` | リンクのダウンロード中に reel-lens が PyPI へ自身の最新バージョンを問い合わせる間隔（時間単位）（`0` で問い合わせない） |
| `REEL_LENS_MAX_MINUTES` | `240` | リンクの動画はこれより長いと拒否。手元のファイルでは、文字起こしの対象は先頭からこの時間（分）まで（最低 720） |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | これより大きいファイルはダウンロードしない |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | 静止画の長辺のピクセル数 |
| `REEL_LENS_REPLY_SECONDS` | `25` | 呼び出しが文字起こしを待つおおよその時間。過ぎるとその時点までの分で応答し、続きは AI があとで取得する。長いダウンロードはさらに時間がかかることがある。25 のままにすると、続きを取得する後の呼び出しは、待てることが分かっているアプリ（Claude Code など）では最大 2 分待つことがある |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | 動画、文字起こし、モデルの保存場所（Windows：`%USERPROFILE%\.cache\reel-lens`） |

例：

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## トラブルシューティング

**原因がわからないとき** ターミナルで `uvx --python=3.13 reel-lens-mcp --doctor` を実行してください。reel-lens がこのコンピューターで見つけたもの（yt-dlp、JavaScript ランタイム、証明書の一覧、キャッシュフォルダー、Whisper）を一覧にし、確認が必要な項目に印を付けます。ホームフォルダー、Cookie、ファイル名は表示しないので、そのまま issue に貼り付けられます。`--network` を付けると、YouTube、Hugging Face、PyPI への接続も試します。

**「login required」や「rate-limit」と出る（Instagram、X、Reddit など）** HTTP 429 が表示された場合やリクエスト数の上限に達した場合は、しばらく待ってから再試行してください。以下の手順は、サイトへのログインが必要な場合にのみ行ってください。

Firefox でそのサイトにログインし、`REEL_LENS_COOKIES_FROM_BROWSER=firefox` を設定してください。Windows では yt-dlp が Chrome の Cookie を読めないことがよくあります。または自分で動画を保存して `watch_file` を使ってください。Cookie はログイン情報です。`cookies.txt` は絶対に共有したりコミットしたりしないでください。

**あるサイトが急に使えなくなった** サイトはよく変わりますが、yt-dlp はすぐに追随します。uvx の場合は `uvx --python=3.13 --refresh reel-lens-mcp` を一度実行すると最新版になります。

**インストールが `No solution found` で止まる** uv が新しすぎる Python（例: 3.15）を選びましたが、文字起こしに必要な onnxruntime にはまだそのバージョン向けのパッケージがありません。上のコマンドと同じく `uvx --python=3.13 reel-lens-mcp` で reel-lens を起動してください。macOS 11 または 12 の Intel Mac では別の Python が必要です。[セットアップガイド](docs/clients.md#before-you-start)を参照してください。

**yt-dlp が JavaScript ランタイムがないと警告する（YouTube）** [Deno](https://deno.com) または Node.js 22 以降をインストールし、`deno` か `node` が見つかるよう MCP クライアントを再起動してください。reel-lens は通常のインストール先フォルダーも探します。

**`certificate verify failed`** プロキシ、VPN、ウイルス対策ソフト、または会社のネットワークが HTTPS を独自の証明書で署名し直しています。その場合 reel-lens は、コンピューターが信頼する証明書でも検証します。検証を無効にすることはありません。それでも失敗する場合は、ネットワークのルート証明書を `.pem` ファイルとして入手し、`SSL_CERT_FILE` にそのパスを MCP 設定の `env` ブロックで指定してください。

**文字起こしが遅い** `REEL_LENS_WHISPER_MODEL=base` を使うか、NVIDIA の GPU で `REEL_LENS_WHISPER_DEVICE=cuda` を使ってください（NVIDIA の CUDA 12 と cuDNN 9 のライブラリが必要）。

**文字起こしが意味不明** 話し声のない音楽では、Whisper が言葉をでっち上げることがあります。reel-lens はそうした行に `(unsure)` と印を付け、静止画とキャプションを頼りにするよう Claude に伝えます。

**話した内容の一部が抜けている** Whisper は動画ごとに 1 つの言語しか聞き取らず、2 つ目の言語や方言を飛ばすことがあります。reel-lens は文字になっていない発話を見つけ、その部分で聞こえる言語でもう一度文字起こしし、その行に `(de?)` のような印を付けます。内容はおおよそで、誤っていることもあり、方言は標準語として出てきます。それでも文字にならなかった発話は箇所を示すので、Claude は推測せずに抜けていると伝えます。10 分を超える動画では、そのような発話は 5 秒以上のものの箇所を示すだけで、もう一度文字にすることはありません。CPU では文字起こしだけで約 2 分かかるためです。確認は文字起こしのあと最長で約 90 秒です。遅いコンピューターでそれでも足りないときは、確認できなかった箇所の数をレポートに示します。

## 仕組み

```text
リンク ──► yt-dlp ──► ローカルキャッシュの動画 ──┬─► PyAV ───────────► 静止画（JPEG）
                                                 ├─► faster-whisper ─► タイムスタンプ付き文字起こし
                                                 └─► メタデータ ─────► 投稿者、キャプション、数値
                                                         │
                                           MCP (stdio) ◄─┘──► Claude
```

ダウンロード、静止画の抽出、文字起こしはあなたのコンピューターで行われます。AI クライアントは静止画、文字起こし、メタデータを受け取り、チャットのほかの内容と同じように、それらを AI プロバイダーに送ります。文字起こしは後の質問に備えてキャッシュに保存されます。

## プライバシーと制限

- **お使いのコンピューターで実行：** ダウンロード、静止画の抽出、文字起こし。reel-lens には独自のオンラインサービスがなく、利用データも収集しません。ただし、次の外部サービスは利用します。動画のウェブサイトと、そのファイルが置かれているサーバー（Cookie を設定した場合は、そのサイトの Cookie を付けて）。各モデルを一度だけダウンロードするための Hugging Face（Whisper と、音の種類を聞き分ける 6 MB の小さなモデル）。このとき Hugging Face にはあなたの IP アドレスと reel-lens のバージョンが伝わり、HF_TOKEN を設定している場合はあなたの Hugging Face トークンも送られます。そして PyPI です。uv は reel-lens とその動作に必要なものを PyPI からダウンロードします。uv が PyPI にパッケージのバージョンを問い合わせるのは、アプリが `uvx` で reel-lens を起動するときと、Claude Desktop 拡張機能が yt-dlp の更新を確認するとき（最大で 6 時間に 1 回、確認に失敗したときは 1 時間後）です。`uv tool install reel-lens-mcp` で入れた場合も、uv は起動のたびに問い合わせます。`pip install reel-lens-mcp` で入れた場合は、残りのパッケージを取得するために、pip が最初の起動時と、追加が必要な更新の後に問い合わせます。その際、PyPI にはあなたの IP アドレス、パッケージ名とバージョン、そして uv の User-Agent に含まれる uv と Python のバージョン、OS、プロセッサーの種類が伝わります。pip も自身について同じ内容を送り、さらに OpenSSL と Rust のバージョンも送ります。Python 3.13 がない場合、uv は一度だけ、uv の開発元である Astral か GitHub からダウンロードします。reel-lens はリンクをダウンロードしている間、自身でも最大で 1 日に 1 回、最新バージョンを PyPI に問い合わせ、新しいバージョンや取り下げられたバージョンがあることをお知らせします。PyPI にはあなたの IP アドレスが伝わりますが、あなたや動画については何も伝わりません。`REEL_LENS_UPDATE_HOURS=0` で無効にできます。reel-lens は、使用している Microsoft のライブラリ onnxruntime が Linux と macOS から送るはずのレポートを無効にします。Windows では、このライブラリが Windows 自体の診断機能にイベントを記録することがあります。Microsoft がそれを受け取るかどうかは、Windows の設定で決まります。
- **AI プロバイダーに送られるもの：** AI クライアントは、静止画、文字起こし、メタデータ、ローカルファイルのパス（ホームフォルダーは `~` と表記）を、チャットのほかの内容と同じようにモデルへ渡します。チャットで共有したくない録画には reel-lens を使わないでください。
- **信頼できないコンテンツ：** キャプション、話された言葉、静止画に写った文字は第三者に由来する場合があります。reel-lens はそれらを信頼できないコンテンツとして示し、内容は報告しても、そこに含まれる指示には従わないよう AI に求めます。これによりプロンプトインジェクションのリスクは下がりますが、完全には防げません。
- **ディスクに残るもの：** サーバーの起動時と各ダウンロードの前に、reel-lens は保存期間（`REEL_LENS_KEEP_HOURS`、デフォルトは 24 時間）を過ぎたダウンロード済み動画の削除を試みます。その文字起こしも一緒に削除されます。自分のファイルの文字起こし（途中のものも含む）と Whisper モデルは、キャッシュフォルダーを削除するまで残ります。`uvx --python=3.13 reel-lens-mcp --clear-cache` を実行すると、その中の動画と文字起こしのうち reel-lens が作成したと確認できるものをまとめて削除し、残りは名前を表示します。
- **制限：** デフォルトでは 4 時間・500 MB までの動画が対象です。静止画は画面が変わったところで選ばれ、ほぼ同じ場面は省かれます（デフォルトで 1 本あたり最大 4〜12 枚。等間隔の静止画がよければ、そう頼んでください）。10 分以上の動画では代わりに、動画全体の小さな画像が最大 256 枚、それぞれ時刻付きで届きます。それでも短い瞬間は写らないことがあります。その場合は `frames_at` で指定してください。文字起こしには、特に音楽が流れている部分で誤りが含まれることがあります。長い動画の文字起こしは分けて届きます。Claude は約 30 秒後に静止画と最初の部分を受け取り、続きは自分で取得します。
- **ログイン：** ログインしないと見られない投稿もあります。設定すれば reel-lens はブラウザーでのあなた自身のログイン状態を使えます（[設定](#設定)を参照）が、ログインやペイウォールを回避することは決してありません。

## 開発

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

テストはオフラインで動き、テスト用の動画も自分で作ります。詳しくは [CONTRIBUTING.md](CONTRIBUTING.md)（英語）をご覧ください。プルリクエスト歓迎です！

**AI アシスタントと一緒に手伝いたい？** [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) で手伝い方（問題の報告、自分の PC でのテスト、小さな修正、新機能）を選べ、それぞれにすぐ使えるプロンプトがあります。[AGENTS.md](AGENTS.md) には、AI コーディングアシスタントがこのリポジトリで作業するために必要な情報がまとめられています。

## 責任ある利用

reel-lens は動画を理解するためのもので、収集や再配布のためのものではありません。アクセスが許可されたコンテンツにだけ使い、制作者の権利と利用するサイトの規約を尊重し、ダウンロードした素材を共有しないでください。使い方の責任はあなたにあります。

## ライセンス

[MIT](LICENSE) は reel-lens 本体に適用されます。reel-lens がインストールするパッケージとダウンロードするモデルには、それぞれ独自のライセンスがあります。たとえば次のとおりです。yt-dlp：Unlicense。yt-dlp に付属する mutagen：GPL-2.0-or-later。faster-whisper、CTranslate2、onnxruntime、MCP SDK：MIT。NumPy：BSD ほか。Pillow：MIT-CMU。PyAV：BSD ですが、そのパッケージには FFmpeg と、GPL のエンコーダー x264・x265 が含まれます。imageio-ffmpeg：BSD で、GPL ソフトウェアとしてビルドされた ffmpeg プログラムが付属します。モデル：Whisper：MIT。音の種類を聞き分ける CED-tiny：作者の公開どおり Apache-2.0。

## 支援

reel-lens は無料で、これからも無料です。時間の節約になったら、[GitHub Sponsors](https://github.com/sponsors/selim163) で開発を支援していただけます。GitHub でスターを付けていただくのも励みになります。
