![reel-lens: Eine leuchtende Linse macht aus einem Video Standbilder, Ton und ein Transkript mit Zeitstempeln. Claude schaut jedes Video: TikTok, Instagram, YouTube, X und lokale Dateien, kostenlos auf deinem PC.](docs/banner.jpg)

🌐 [English](README.md) · **Deutsch** · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

# reel-lens 🎬 – Claude schaut Videos

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![Lizenz: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Link zu einem TikTok, Instagram-Reel, YouTube-Video oder X-Beitrag einfügen und Claude dazu fragen.**
reel-lens ist ein lokaler [MCP](https://modelcontextprotocol.io)-Server. Er gibt Claude alles, was es braucht, um ein Video zu verstehen:

- 📝 **Was gesagt wird:** Transkript mit Zeitstempeln, erstellt auf deinem Rechner mit [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **Was zu sehen ist:** Standbilder aus dem ganzen Video und auf Wunsch zu jeder beliebigen Sekunde
- 🏷️ **Der Zusammenhang:** Account, Bildunterschrift, Datum, Aufrufe und Likes

Kostenlos, ohne API-Schlüssel und ohne Cloud-Dienst. Alles läuft auf deinem eigenen Computer.

> Übersetzung der englischen Anleitung. Wenn etwas abweicht, gilt die [englische Fassung](README.md).

```text
Du:     Was ist der Trick in diesem Reel? https://www.instagram.com/reel/...
Claude: [watch_video] Die Person zeigt, wie man ... Bei 0:12 sieht man ...
```

## Unterstützte Seiten

**Getestet** (Windows 11, Dezember 2026): TikTok, Instagram-Reels, YouTube und X, jeweils mit Download, Standbildern und Transkript.

**Über yt-dlp, von uns nicht getestet:** Facebook, Reddit, Vimeo, Twitch-Clips, Bilibili und [alle anderen Seiten, die yt-dlp kann](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Manche Beiträge sieht man nur angemeldet (in unserem Test ein Reddit-Video), siehe [Wenn etwas nicht klappt](#wenn-etwas-nicht-klappt).

Videodateien auf dem PC gehen auch (mp4, mov, m4v, mkv, webm, avi, 3gp).

## Schnellstart

Du brauchst [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`). ffmpeg bringt reel-lens selbst mit.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp
```

**Claude Desktop**: Unter Einstellungen → Entwickler → Konfiguration bearbeiten folgendes in `claude_desktop_config.json` eintragen und Claude Desktop neu starten:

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

Findet Claude Desktop `uvx` nicht, trag den vollen Pfad ein (Windows: `C:\\Users\\<du>\\.local\\bin\\uvx.exe`).

Dasselbe JSON funktioniert in Cursor, VS Code, Windsurf und anderen MCP-Programmen. Der erste Start dauert etwa eine Minute, weil uv alles installiert. Beim ersten Transkript wird das Whisper-Modell einmalig heruntergeladen (`small`: etwa 480 MB). Hängt die Verbindung, setzt der Download an der Stelle fort, an der er stehen geblieben ist.

> reel-lens läuft lokal über stdio. Es funktioniert deshalb in Desktop-Apps und auf der Kommandozeile am PC, nicht in der Claude-Handy-App und nicht auf claude.ai im Browser.

## Werkzeuge

| Tool | Was es macht |
|---|---|
| `watch_video(url, frames?, language?, transcribe?)` | Link abrufen und Metadaten, Bildunterschrift, Transkript und Standbilder liefern |
| `watch_file(path, frames?, language?, transcribe?)` | Dasselbe für eine Videodatei auf dem PC, z. B. eine Bildschirmaufnahme |
| `frames_at(path, seconds)` | Standbilder zu bestimmten Sekunden, um genauer hinzusehen |

Beispiele für Fragen:

- *„Fass dieses TikTok zusammen und liste alle gezeigten Produkte auf.“*
- *„Stimmt die Behauptung in diesem Reel? Prüf das Transkript.“*
- *„Übersetz, was in diesem Video gesagt wird, ins Deutsche.“*
- *„Schreib das Rezept aus diesem Short mit Mengenangaben auf.“*
- *„Zeig mir die Stelle bei 0:42 nochmal, was steht da auf dem Bildschirm?“*

## Wie schnell ist es?

Gemessen auf einem Windows-11-PC, nur mit der CPU, mit dem Standardmodell `small`:

| Video | Download | Transkript |
|---|---|---|
| 16-s-Instagram-Reel | 3–5 s | 4 s |
| 41-s-X-Video | 2–4 s | 4 s |
| 9:38-min-YouTube-Video (1080p) | 51 s | 130 s |

Bei computererzeugter deutscher Testsprache (53 s, einmal sauber und einmal mit lautem Rauschen) hat `small` 0 % und 4 % der Wörter falsch erkannt, `medium` 1 % und 3 %. `medium` brauchte 2,5-mal so lange und ist ein Download von 1,5 GB statt 480 MB. Deshalb ist `small` der Standard. Für Dialekt, schnelles Sprechen oder verrauschten Ton lohnt sich `medium`.

## Einstellungen

Umgebungsvariablen setzt du im `env`-Block deiner MCP-Konfiguration.

| Variable | Standard | Bedeutung |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Größer ist genauer, aber langsamer. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` nutzt eine NVIDIA-Grafikkarte, wenn deren CUDA-12-Bibliotheken installiert sind, sonst die CPU. Oder `cpu` bzw. `cuda` setzen. |
| `REEL_LENS_WHISPER_COMPUTE` | `int8` | Rechengenauigkeit, `int8` ist auf der CPU am schnellsten |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | z. B. `firefox`, wenn eine Seite eine Anmeldung verlangt |
| `REEL_LENS_COOKIES_FILE` | – | Alternativ Pfad zu einer `cookies.txt` |
| `REEL_LENS_KEEP_HOURS` | `24` | Heruntergeladene Videos werden nach so vielen Stunden gelöscht (`0` = behalten) |
| `REEL_LENS_MAX_MINUTES` | `20` | Längere Videos werden abgelehnt |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Größere Dateien werden nicht geladen |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Längste Bildseite der Standbilder in Pixeln |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Ablage für Videos, Transkripte und Modelle (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Beispiel:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## Wenn etwas nicht klappt

**„login required“ oder „rate-limit“ (Instagram, X, Reddit …)** In Firefox bei der Seite anmelden und `REEL_LENS_COOKIES_FROM_BROWSER=firefox` setzen. Chrome-Cookies kann yt-dlp unter Windows oft nicht lesen. Oder das Video selbst speichern und `watch_file` nutzen. Cookies sind Zugangsdaten: eine `cookies.txt` nie weitergeben oder committen.

**Eine Seite funktioniert plötzlich nicht mehr** Die Seiten ändern sich oft, yt-dlp zieht schnell nach. Mit uvx holst du einmal mit `uvx --refresh --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp` die neueste Version.

**Das Transkript dauert lange** `REEL_LENS_WHISPER_MODEL=base` nehmen, oder mit NVIDIA-Grafikkarte `REEL_LENS_WHISPER_DEVICE=cuda` (braucht NVIDIAs CUDA-12- und cuDNN-9-Bibliotheken).

**Das Transkript ist Unsinn** Bei Musik ohne Sprache erfindet Whisper manchmal Wörter. reel-lens markiert solche Zeilen als `(unsure)` und sagt Claude, sich an Standbilder und Bildunterschrift zu halten.

## So funktioniert es

```text
Link ──► yt-dlp ──► Video im lokalen Cache ──┬─► PyAV ───────────► Standbilder (JPEG)
                                             ├─► faster-whisper ─► Transkript mit Zeitstempeln
                                             └─► Metadaten ──────► Account, Bildunterschrift, Zahlen
                                                     │
                                       MCP (stdio) ◄─┘──► Claude
```

Außer dem Download selbst verlässt nichts deinen Rechner. Videos werden standardmäßig nach 24 Stunden gelöscht. Transkripte bleiben im Cache, deshalb sind Nachfragen sofort beantwortet.

Bildunterschriften und Transkripte stammen von Fremden. reel-lens gibt sie Claude in einem deutlich abgegrenzten Block, der als nicht vertrauenswürdig gekennzeichnet ist. So werden Anweisungen, die in einem Video versteckt sind, wiedergegeben statt befolgt.

## Entwicklung

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

Die Tests laufen offline und erzeugen ihre Testvideos selbst. Mehr dazu in [CONTRIBUTING.md](CONTRIBUTING.md). Pull Requests sind willkommen!

**Mit einer KI mithelfen?** In [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) wählst du, wie du helfen willst (Fehler melden, auf deinem Rechner testen, kleiner Fix, neue Funktion), und findest für jeden Weg einen fertigen Prompt. [AGENTS.md](AGENTS.md) bereitet jeden KI-Assistenten auf dieses Repository vor. Beide Dateien sind englisch.

## Verantwortungsvolle Nutzung

reel-lens ist dafür gemacht, Videos zu verstehen, nicht um sie zu sammeln oder weiterzuverbreiten. Nutze es nur für Inhalte, auf die du zugreifen darfst, achte die Rechte der Urheber und die Nutzungsbedingungen der Seiten und gib heruntergeladenes Material nicht weiter. Für deine Nutzung bist du selbst verantwortlich.

## Lizenz

[MIT](LICENSE). Die Abhängigkeiten haben eigene Lizenzen (yt-dlp: Unlicense, faster-whisper: MIT, PyAV: BSD, Pillow: MIT-CMU, NumPy: BSD, MCP SDK: MIT). Das von imageio-ffmpeg mitgelieferte ffmpeg steht unter LGPL/GPL.
