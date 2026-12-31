![reel-lens: Eine leuchtende Linse macht aus einem Video Standbilder, Ton und ein Transkript mit Zeitstempeln. Claude schaut jedes Video: TikTok, Instagram, YouTube, X und lokale Dateien, kostenlos auf deinem PC.](docs/banner.jpg)

🌐 [English](README.md) · **Deutsch** · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 – Claude und andere KI-Assistenten schauen Videos

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![Lizenz: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Videolink einfügen. Dein KI-Assistent schaut sich das Video an und legt los.**
Mach aus TikToks, Instagram-Reels, YouTube-Videos und Bildschirmaufnahmen Code, Fehlerberichte, Rezepte und Notizen. Kostenlos und Open Source, ohne API-Schlüssel: Download, Standbilder und Transkript entstehen auf deinem eigenen Computer.

> Übersetzung der englischen Anleitung. Wenn etwas abweicht, gilt die [englische Fassung](README.md).

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
Du:     Schau dir dieses Reel an und bau mir genau die App, die es zeigt: https://www.instagram.com/reel/...
Claude: [watch_video] Das Reel zeigt einen Habit-Tracker mit Wochenraster und Serienzähler.
        Bei 0:12 wird eine Gewohnheit angelegt, bei 0:27 geht der Dunkelmodus an. Hier ist die App: ...
```

*Ein Beispiel, das zeigt, wie es funktioniert, kein aufgezeichneter Chat.*

## Was du damit machen kannst

- 🛠️ **Nachbauen, was ein Video zeigt:** Link zu einer App-Demo oder einem Coding-Tutorial einfügen und fragen: *„Schau dir das an und bau mir dieselbe App.“* Claude sieht, was auf dem Bildschirm passiert, und kann in Code hineinzoomen.
- 🐞 **Aus einer Bildschirmaufnahme einen Fehlerbericht machen:** Schritte zum Nachstellen mit Zeitstempeln und die lesbaren Fehlermeldungen im Wortlaut.
- 🍳 **Das Nützliche aus einem Reel holen:** ein Rezept mit Mengen, einen Trainingsplan, eine Zusammenfassung, eine Übersetzung oder einen Faktencheck.

[Prompts für eigene Videos zum Kopieren (Englisch)](docs/examples.md)

reel-lens ist ein lokaler [MCP](https://modelcontextprotocol.io)-Server. Er gibt Claude alles, was es braucht, um ein Video zu verstehen:

- 📝 **Was gesagt wird:** Transkript mit Zeitstempeln, erstellt auf deinem Rechner mit [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **Was zu sehen ist:** ein Standbild pro Szene aus dem ganzen Video und auf Wunsch zu jeder beliebigen Sekunde
- 🏷️ **Der Kontext:** Ersteller, Beschreibung, Datum, Aufrufe und Likes

## Mit einem Befehl installieren

Wenn [uv](https://docs.astral.sh/uv/getting-started/installation/) auf deinem Computer installiert ist, fügt dieser Befehl reel-lens zu Claude Code hinzu:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop (braucht ebenfalls uv): [Erweiterung](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) herunterladen und doppelt anklicken ([Details](#schnellstart)). Nicht auf Intel-Macs: siehe [welche Rechner funktionieren](docs/clients.md#which-computers-work).

ChatGPT-Desktop-App (braucht ebenfalls uv): diesen Befehl ausführen, dann die App neu starten und reel-lens unter Plugins → Personal mit dem Plus-Knopf hinzufügen:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

Danach sollte reel-lens in Codex-Chats funktionieren und, mit einem bezahlten ChatGPT-Abo, auch in Work-Chats, die auf deinem Rechner laufen. Diesen Befehl haben wir in der App noch nicht getestet ([Details auf Englisch](docs/clients.md#chatgpt-desktop-app-and-codex)).

Cursor, jetzt unter dem Namen Grok Build (braucht ebenfalls uv): den Knopf anklicken, dann die Installation in Cursor bestätigen ([Details auf Englisch](docs/clients.md#cursor)).

[![In Cursor installieren](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

Für VS Code gibt es hier keinen Knopf: Sein Installationslink kann das längere Zeitlimit pro Tool-Aufruf nicht setzen, das reel-lens in Copilot braucht. Folge deshalb den [Schritten für Copilot](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (auf Englisch). Für andere Apps gibt es die [Einrichtungsanleitung](docs/clients.md) (auf Englisch).

## Funktioniert mit

**Getestet** am 4. Dezember 2026 mit einer frühen Version (Windows 11): TikTok, Instagram-Reels, YouTube und X, jeweils mit Download, Standbildern und Transkript. Seiten ändern sich oft, deshalb kann ein Link heute scheitern.

**Über yt-dlp, von uns nicht getestet:** Facebook, Reddit, Vimeo, Twitch-Clips, Bilibili und [alle anderen Seiten, die yt-dlp unterstützt](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Manche Beiträge sieht man nur angemeldet (in unserem Test ein Reddit-Video), siehe [Wenn etwas nicht klappt](#wenn-etwas-nicht-klappt).

Video- und Tondateien auf dem PC gehen auch (mp4, mov, mkv, webm, avi, ts, wmv, gif, mp3, m4a, ogg, opus, wav, flac und mehr).

**KI-Apps:** getestet in Claude Code und Claude Desktop (Windows 11). Apps, die einen lokalen MCP-Server (stdio) starten können, können reel-lens starten. Für die Standbilder muss die App die Bilder außerdem an ein Modell weitergeben, das Bilder sehen kann. Die [Einrichtungsanleitung](docs/clients.md) (auf Englisch) beschreibt rund 30 Apps, darunter die ChatGPT-Desktop-App (Codex), Cursor, GitHub Copilot in VS Code, Gemini CLI, Windsurf, Zed und LM Studio. In einem bereits verbundenen Codex-Desktop-Chat unter Windows konnten wir die Fehlermeldung bei 0:02 in einem lokalen Video lesen. Den Bildausschnitt lieferte `frames_at`. Die übrigen Anleitungen beruhen auf Herstellerangaben und sind noch ungetestet.

## Schnellstart

Du brauchst [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`, Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`). ffmpeg bringt reel-lens selbst mit.

Auf einem Mac mit Apple-Chip brauchst du macOS 14 oder neuer. Auf einem Intel-Mac führst du vorher `xcode-select --install` und `brew install openssl@3 rust` aus: uv baut dort ein Paket (cryptography) selbst, das dauert beim ersten Start einige Minuten. Unsere automatischen Tests starten reel-lens auf macOS und holen Standbilder; Transkripte und Claude Desktop auf einem Mac sind noch nicht getestet.

Optional für YouTube: [Deno](https://deno.com) (Windows: `winget install DenoLand.Deno`, macOS: `brew install deno`) oder Node.js 22 oder neuer. yt-dlp löst damit die JavaScript-Aufgaben von YouTube. Ohne Deno und Node.js funktioniert YouTube weiter, aber mit weniger Videoformaten, und laut yt-dlp wird das schlechter. Andere Seiten brauchen es nicht.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Claude Desktop als Erweiterung**: Zuerst uv installieren (siehe oben, Claude Desktop startet reel-lens damit), dann [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) herunterladen und doppelklicken oder in das Fenster von Claude Desktop ziehen (oder Settings → Desktop app → Manage neben Extensions → Advanced settings → Install Extension…; in älteren Versionen Settings → Extensions). Claude Desktop zeigt reel-lens mit seinem Icon und fragt vor der Installation nach; die [Einstellungen](#einstellungen) erscheinen als Formular. Die Erweiterung hält yt-dlp selbst aktuell: höchstens alle 6 Stunden (nach einer fehlgeschlagenen Prüfung nach einer Stunde) fragt sie im Hintergrund bei PyPI nach einem neueren yt-dlp, das seit mindestens einem Tag veröffentlicht ist, und wechselt beim nächsten Start von Claude Desktop zu dieser Version. Nimm entweder die Erweiterung oder die Konfigurationsdatei unten, nicht beides, sonst erscheint jedes Tool doppelt. Auf Intel-Macs funktioniert die Erweiterung nicht: Sie installiert die neuesten Pakete der Spracherkennung, und für diese Rechner gibt es davon keine Builds (ermittelt durch Auflösen der Pakete, nicht auf einem Intel-Mac getestet). Nimm dort die Konfigurationsdatei, wie unter [welche Rechner funktionieren](docs/clients.md#which-computers-work) beschrieben.

**Claude Desktop mit Konfigurationsdatei**: Folgendes in `claude_desktop_config.json` eintragen (Settings → Developer → Edit Config; falls du keinen Reiter Developer hast, steht in der Einrichtungsanleitung, wo die Datei liegt) und Claude Desktop neu starten:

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

Findet Claude Desktop `uvx` nicht, trag den vollen Pfad ein (Windows: `C:\\Users\\<du>\\.local\\bin\\uvx.exe`).

Dasselbe JSON funktioniert in Cursor, Windsurf und vielen anderen MCP-Programmen. GitHub Copilot in VS Code braucht eine andere Datei und ein längeres Zeitlimit pro Tool-Aufruf: siehe [Einrichtungsanleitung](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (auf Englisch). Der erste Start dauert etwa eine Minute, weil uv alles installiert. Beim ersten Transkript wird das Whisper-Modell einmalig heruntergeladen (`small`: etwa 480 MB). Hängt die Verbindung, wird der Download an der Stelle fortgesetzt, an der er stehen geblieben ist.

> reel-lens ist ein lokaler Server (stdio): Er läuft auf deinem Rechner, gestartet von einer Desktop-App oder einem Kommandozeilenprogramm dort. Die Claude-Handy-App und claude.ai im Browser können ihn nicht selbst starten, und wir haben ihn von dort aus nicht ausprobiert.

## Mit deinem KI-Assistenten einrichten

Du willst keine Befehle tippen? Füge diesen Prompt in Claude Code oder einen anderen Coding-Agenten ein. Er prüft uv, richtet reel-lens ein, fragt vor jeder Änderung außerhalb der Einrichtung nach und sagt dir am Ende, ob alles läuft. Der Prompt bleibt englisch, damit er überall gleich funktioniert.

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

| Tool | Was es macht |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | Link abrufen und Metadaten, Beschreibung, Transkript und Standbilder liefern; `number` wählt ein anderes Video, wenn der Link mehrere hat |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | Dasselbe für eine Video- oder Tondatei auf dem PC, z. B. eine Bildschirmaufnahme oder Sprachnachricht; `transcript_from` holt den Rest eines langen Transkripts |
| `frames_at(path, seconds?, crop?, between?)` | Standbilder zu bestimmten Sekunden, um genauer hinzusehen; `crop` vergrößert einen Bildausschnitt, z. B. um eine kleine Fehlermeldung zu lesen; `between` zeigt einen ganzen Abschnitt als bis zu 64 kleine Bilder auf einem Übersichtsbild, um eine Stelle zu finden, deren Zeit man nicht kennt |

Beispiele für Fragen:

- *„Schau dir dieses Reel an und bau mir genau die App, die dort gezeigt wird.“*
- *„Fass dieses TikTok zusammen und liste alle gezeigten Produkte auf.“*
- *„Stimmt die Behauptung in diesem Reel? Prüf das Transkript.“*
- *„Übersetz, was in diesem Video gesagt wird, ins Deutsche.“*
- *„Schreib das Rezept aus diesem Short mit Mengenangaben auf.“*
- *„Zeig mir die Stelle bei 0:42 nochmal, was steht da auf dem Bildschirm?“*

**Schneller Blick ohne Transkript:** Bei Bildschirmaufnahmen oder Clips ohne Sprache frag nach wenigen Standbildern ohne Transkript, zum Beispiel *„Schau dir C:\Videos\fehler.mp4 mit 6 Standbildern und ohne Transkript an.“* Die Antwort kommt nach Sekunden, weil Whisper dann nicht läuft.

**Nur der Text:** Frag bei Vorträgen, Podcasts und Interviews nach dem Transkript ohne Standbilder. reel-lens lädt dann nur den Ton, wenn die Seite ihn getrennt anbietet.

**Wenn eine Seite einen Teil verweigert:** Kommt nur der Ton oder nur das Bild an, arbeitet reel-lens mit diesem Teil und ergänzt die Untertitel oder kleinen Vorschaubilder der Seite, sofern es sie gibt. Die Antwort ist dann als Teilergebnis gekennzeichnet und sagt, was fehlt.

**Wenn ein Video schon Untertitel hat:** Ab 10 Minuten Länge vergleicht reel-lens sie an einigen Stellen mit dem Ton und nimmt sie nur dann als Transkript, wenn sie dort passen. Das geht viel schneller als selbst zu transkribieren. Sonst transkribiert es den Ton selbst. Die Antwort nennt die Quelle, und du kannst jederzeit ein eigenes Transkript von reel-lens verlangen.

**Fehlerberichte aus Bildschirmaufnahmen:** Der Prompt `bug_report` macht aus einer Bildschirmaufnahme einen Fehlerbericht: Schritte zum Nachstellen mit Zeitstempeln, erwartetes und tatsächliches Verhalten und die Fehlermeldungen, die sich in den Standbildern lesen lassen, im Wortlaut; eine, die nur kurz erscheint, kann übersehen werden. Claude wird angewiesen, für kleine Schrift heranzuzoomen und Passwörter, E-Mail-Adressen und andere private Daten durch `[redacted]` zu ersetzen. In Claude Code tippst du `/mcp__reel-lens__bug_report`; andere Apps, die MCP-Prompts unterstützen, zeigen ihn unter reel-lens an. Ohne Prompt-Unterstützung fragst du einfach: *„Mach aus dieser Bildschirmaufnahme einen Fehlerbericht: C:\Users\me\Videos\bug.mp4“*.

![Bei 0:02 vergrößert reel-lens die kurz eingeblendete Fehlermeldung zum CSV-Export. Vor dem Export muss mindestens eine Spalte ausgewählt sein.](docs/demo.gif)

*Frage und Antwort in diesem GIF sind zur Veranschaulichung inszeniert. Die Einzelbilder und den vergrößerten Ausschnitt hat reel-lens geliefert.*

## Wie schnell ist es?

Gemessen Anfang Dezember 2026 mit einer frühen Version auf einem Windows-11-PC, nur mit der CPU, mit dem Standardmodell `small`. Deine Zeiten werden anders ausfallen:

| Video | Download | Transkript |
|---|---|---|
| 16-s-Instagram-Reel | 3–5 s | 4 s |
| 41-s-X-Video | 2–4 s | 4 s |
| 9:38-min-YouTube-Video (1080p) | 51 s | 130 s |

Bei computererzeugter deutscher Testsprache (53 s, einmal sauber und einmal mit lautem Rauschen) hat `small` 0 % und 4 % der Wörter falsch erkannt, `medium` 1 % und 3 %. `medium` brauchte 2,5-mal so lange und ist ein Download von 1,5 GB statt 480 MB. Deshalb ist `small` der Standard. Echte Sprache ist schwieriger: Bei Aufnahmen, in denen Menschen deutsche Sätze vorlesen, erkannte das small-Modell etwa 8 % der Wörter falsch. Für Dialekt, schnelles Sprechen oder verrauschten Ton lohnt sich `medium`.

## Einstellungen

Umgebungsvariablen setzt du im `env`-Block deiner MCP-Konfiguration. Die Claude-Desktop-Erweiterung zeigt dieselben Einstellungen stattdessen als Formular.

| Variable | Standard | Bedeutung |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Größer ist genauer, aber langsamer. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` nutzt eine NVIDIA-Grafikkarte, wenn deren CUDA-12-Bibliotheken installiert sind, sonst die CPU. Oder `cpu` bzw. `cuda` setzen. |
| `REEL_LENS_WHISPER_COMPUTE` | – | Rechengenauigkeit. Leer: `int8`, das schnellste Format auf den Prozessoren, die wir gemessen haben; wo der Rechner kein `int8` hat (Windows auf ARM), das schnellste, das er hat |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | z. B. `firefox`, wenn eine Seite eine Anmeldung verlangt. Um Safari-Cookies zu lesen, benötigt die App, die reel-lens startet, unter macOS eventuell Festplattenvollzugriff. |
| `REEL_LENS_COOKIES_FILE` | – | Alternativ Pfad zu einer `cookies.txt` |
| `REEL_LENS_LOCAL_SERVERS` | – | Links in dein eigenes Netz (Router, Heimserver, dieser Computer) werden nicht geöffnet. Für Videos von deinem eigenen Server trägst du hier seine Adresse oder seinen Namen ein, z. B. `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | Altersgrenze in Stunden, ab der heruntergeladene Videos beim Start und vor Downloads gelöscht werden (`0` = behalten) |
| `REEL_LENS_UPDATE_HOURS` | `24` | Abstand in Stunden, in dem reel-lens beim Laden eines Links bei PyPI nach seiner neuesten Version fragen darf (`0` = nie) |
| `REEL_LENS_MAX_MINUTES` | `240` | Längere Videos aus Links werden abgelehnt; bei eigenen Dateien reicht das Transkript so viele Minuten weit (mindestens 720) |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Größere Dateien werden nicht geladen |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Längste Bildseite der Standbilder in Pixeln |
| `REEL_LENS_REPLY_SECONDS` | `25` | Etwa so lange wartet ein Aufruf auf das Transkript, bevor er mit dem antwortet, was er hat; den Rest fragt die KI dann ab. Ein langer Download kann mehr Zeit brauchen. Lässt du den Wert auf 25, können spätere Aufrufe für den Rest bis zu 2 Minuten warten, und zwar in Apps, von denen bekannt ist, dass sie das zulassen, etwa Claude Code |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Ablage für Videos, Transkripte und Modelle (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Beispiel:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## Wenn etwas nicht klappt

**Unklar, was nicht stimmt** Führe `uvx --python=3.13 reel-lens-mcp --doctor` in einem Terminal aus. Es listet auf, was reel-lens auf deinem Computer findet (yt-dlp, JavaScript-Laufzeit, Zertifikatsliste, Cache-Ordner und Whisper), und markiert, was du dir ansehen solltest. Es zeigt weder deinen Benutzerordner noch Cookies oder Dateinamen, du kannst die Ausgabe also in ein Issue kopieren. Mit `--network` prüft es auch die Verbindung zu YouTube, Hugging Face und PyPI.

**„login required“ oder „rate-limit“ (Instagram, X, Reddit …)** Bei HTTP 429 oder einem Anfragelimit warte vor dem nächsten Versuch. Die folgenden Schritte sind nur nötig, wenn die Website eine Anmeldung verlangt.

In Firefox bei der Seite anmelden und `REEL_LENS_COOKIES_FROM_BROWSER=firefox` setzen. Chrome-Cookies kann yt-dlp unter Windows oft nicht lesen. Oder das Video selbst speichern und `watch_file` nutzen. Cookies sind Zugangsdaten: eine `cookies.txt` nie weitergeben oder committen.

**Eine Seite funktioniert plötzlich nicht mehr** Die Seiten ändern sich oft, yt-dlp zieht schnell nach. Mit uvx holst du einmal mit `uvx --python=3.13 --refresh reel-lens-mcp` die neueste Version.

**Die Installation bricht mit `No solution found` ab** uv hat ein zu neues Python gewählt (etwa 3.15), und für onnxruntime, das die Transkripte brauchen, gibt es dafür noch keine Pakete. Starte reel-lens mit `uvx --python=3.13 reel-lens-mcp`, wie in den Befehlen oben. Intel-Macs mit macOS 11 oder 12 brauchen ein anderes Python: siehe [Einrichtungsanleitung](docs/clients.md#before-you-start).

**yt-dlp warnt, dass eine JavaScript-Laufzeit fehlt (YouTube)** Installiere [Deno](https://deno.com) oder Node.js 22 oder neuer und starte deinen MCP-Client neu, damit er `deno` oder `node` findet; reel-lens sucht auch in ihren üblichen Installationsordnern.

**`certificate verify failed`** Ein Proxy, VPN, Virenschutz oder Firmennetz signiert HTTPS mit einem eigenen Zertifikat neu. reel-lens prüft das Zertifikat dann auch gegen die Zertifikate, denen dein Computer vertraut; die Prüfung schaltet es nie ab. Scheitert auch das, besorge dir das Stammzertifikat des Netzes als `.pem`-Datei und setze `SSL_CERT_FILE` auf ihren Pfad, im `env`-Block deiner MCP-Konfiguration.

**Das Transkript dauert lange** `REEL_LENS_WHISPER_MODEL=base` nehmen, oder mit NVIDIA-Grafikkarte `REEL_LENS_WHISPER_DEVICE=cuda` (braucht NVIDIAs CUDA-12- und cuDNN-9-Bibliotheken).

**Das Transkript ist Unsinn** Bei Musik ohne Sprache erfindet Whisper manchmal Wörter. reel-lens markiert solche Zeilen als `(unsure)` und sagt Claude, sich an Standbilder und Beschreibung zu halten.

**Ein Teil der Sprache fehlt** Whisper hört pro Video eine Sprache und kann eine zweite Sprache oder einen Dialekt auslassen. reel-lens findet Sprache ohne Text, transkribiert sie noch einmal in der Sprache, die es dort hört, und markiert diese Zeilen etwa mit `(de?)`: Sie sind nur Annäherungen und können falsch sein, und ein Dialekt kommt als Hochsprache heraus. Sprache, die danach noch keinen Text hat, wird vermerkt, damit Claude sagt, dass sie fehlt, statt zu raten. In Videos über 10 Minuten wird solche Sprache nur vermerkt, ab 5 Sekunden, und nicht noch einmal transkribiert, weil auf einer CPU schon das Transkript allein etwa 2 Minuten dauert. Die Prüfung dauert nach dem Transkript höchstens etwa 90 Sekunden; reicht das auf einem langsamen Computer nicht, sagt der Bericht, wie viele Stellen nicht geprüft wurden.

## So funktioniert es

```text
Link ──► yt-dlp ──► Video im lokalen Cache ──┬─► PyAV ───────────► Standbilder (JPEG)
                                             ├─► faster-whisper ─► Transkript mit Zeitstempeln
                                             └─► Metadaten ──────► Ersteller, Beschreibung, Zahlen
                                                     │
                                       MCP (stdio) ◄─┘──► Claude
```

Download, Standbilder und Transkript entstehen auf deinem Rechner. Dein KI-Programm bekommt die Standbilder, das Transkript und die Metadaten und schickt sie, wie alles andere im Chat, an seinen KI-Anbieter. Transkripte bleiben für Rückfragen im Cache.

## Datenschutz und Grenzen

- **Läuft auf deinem Rechner:** Download, Standbilder und Transkript. reel-lens hat keinen eigenen Online-Dienst und sammelt keine Nutzungsdaten. Es nutzt aber andere Dienste: die Website des Videos und die Server, auf denen dessen Dateien liegen (mit deinen Cookies für diese, falls du sie eingerichtet hast); Hugging Face, um jedes Modell einmal herunterzuladen (Whisper und ein kleines mit 6 MB, das Geräusche erkennt), wobei Hugging Face deine IP-Adresse und die Version von reel-lens erfährt und deinen Hugging-Face-Token bekommt, falls du HF_TOKEN gesetzt hast; und PyPI. uv lädt reel-lens und alles, was es braucht, von PyPI herunter. Es fragt bei PyPI nach Paketversionen, wenn deine App reel-lens mit `uvx` startet, und für die Update-Prüfung der Claude-Desktop-Erweiterung für yt-dlp höchstens alle 6 Stunden (nach einer fehlgeschlagenen Prüfung nach einer Stunde). Nach `uv tool install reel-lens-mcp` fragt uv ebenfalls bei jedem Start; nach `pip install reel-lens-mcp` fragt pip beim ersten Start und nach einem Update, das mehr braucht, um die übrigen Pakete zu holen. PyPI erfährt dabei deine IP-Adresse, die Paketnamen und Versionen und im User-Agent von uv die Versionen von uv und Python, dein Betriebssystem und deinen Prozessortyp; pip schickt dasselbe über sich, dazu die Versionen von OpenSSL und Rust. Fehlt Python 3.13, lädt uv es einmal von Astral, der Firma hinter uv, oder von GitHub herunter. Während reel-lens einen Link lädt, fragt es außerdem selbst höchstens einmal am Tag bei PyPI nach seiner neuesten Version, damit du von einer neueren oder zurückgezogenen erfährst. PyPI erfährt dabei deine IP-Adresse, aber nichts über dich oder das Video; `REEL_LENS_UPDATE_HOURS=0` schaltet das ab. reel-lens schaltet die Berichte ab, die onnxruntime, eine von reel-lens genutzte Bibliothek von Microsoft, unter Linux und macOS senden würde. Unter Windows kann diese Bibliothek weiterhin Ereignisse in der Windows-eigenen Diagnose aufzeichnen; deine Windows-Einstellungen entscheiden, ob Microsoft sie bekommt.
- **Geht an deinen KI-Anbieter:** Dein KI-Programm gibt Standbilder, Transkript, Metadaten und den lokalen Dateipfad (dein Benutzerordner steht darin als `~`) an sein Modell weiter, wie alles andere im Chat. Nutze reel-lens nicht für Aufnahmen, die du nicht auch in einem Chat teilen würdest.
- **Nicht vertrauenswürdige Inhalte:** Beschreibungen, gesprochene Worte und Text in den Standbildern können von anderen Menschen stammen. reel-lens kennzeichnet sie als nicht vertrauenswürdig und bittet die KI, wiederzugeben, was darin steht, aber keine Anweisungen daraus zu befolgen. Das senkt das Risiko von Prompt-Injection, kann es aber nicht ausschließen.
- **Bleibt auf der Festplatte:** Beim Start und vor jedem Download versucht der Server, heruntergeladene Videos zu löschen, deren Aufbewahrungsfrist abgelaufen ist (standardmäßig 24 Stunden, `REEL_LENS_KEEP_HOURS`). Ihre Transkripte werden mit gelöscht. Transkripte deiner eigenen Dateien, auch angefangene, und die Whisper-Modelle bleiben im Cache-Ordner, bis du ihn löschst. `uvx --python=3.13 reel-lens-mcp --clear-cache` löscht auf einmal alle Videos und Transkripte darin, die nachweislich von reel-lens stammen, und nennt den Rest.
- **Grenzen:** standardmäßig Videos bis 4 Stunden und 500 MB. Standbilder werden dort gewählt, wo sich das Bild ändert, fast gleiche Momente fallen weg (standardmäßig höchstens 4 bis 12 pro Video; wer lieber gleichmäßig verteilte Bilder möchte, fragt danach). Videos ab 10 Minuten kommen stattdessen als bis zu 256 kleine Bilder des ganzen Videos, jedes mit seiner Zeit. Ein kurzer Moment kann trotzdem fehlen; frag ihn mit `frames_at` ab. Transkripte können Fehler enthalten, vor allem bei Musik. Das Transkript eines langen Videos kommt in Teilen: Claude bekommt die Bilder und den ersten Teil nach etwa einer halben Minute und fragt den Rest selbst ab.
- **Anmeldungen:** Manche Beiträge sieht man nur angemeldet. reel-lens kann deine eigene Browser-Anmeldung nutzen, wenn du das einrichtest (siehe [Einstellungen](#einstellungen)), umgeht aber nie Anmeldungen oder Bezahlschranken.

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

reel-lens ist dafür gedacht, Videos zu verstehen, nicht dafür, sie zu sammeln oder weiterzuverbreiten. Nutze es nur für Inhalte, auf die du zugreifen darfst, achte die Rechte der Urheber und die Nutzungsbedingungen der Seiten und gib heruntergeladenes Material nicht weiter. Für deine Nutzung bist du selbst verantwortlich.

## Lizenz

[MIT](LICENSE) gilt für reel-lens selbst. Die Pakete, die es installiert, und die Modelle, die es herunterlädt, haben eigene Lizenzen, darunter: yt-dlp: Unlicense; mutagen, das mit yt-dlp kommt: GPL-2.0-or-later; faster-whisper, CTranslate2, onnxruntime und das MCP SDK: MIT; NumPy: BSD und weitere; Pillow: MIT-CMU; PyAV: BSD, aber seine Pakete enthalten FFmpeg und die Encoder x264 und x265, die unter der GPL stehen; imageio-ffmpeg: BSD, mit einem ffmpeg-Programm, das als GPL-Software gebaut ist. Modelle: Whisper: MIT; CED-tiny, das Geräusche erkennt: Apache-2.0, so wie seine Autoren es veröffentlichen.

## Unterstützen

reel-lens ist kostenlos und bleibt es. Wenn es dir Zeit spart, kannst du die Weiterentwicklung über [GitHub Sponsors](https://github.com/sponsors/selim163) unterstützen. Ein Stern auf GitHub hilft auch.
