![reel-lens: een oplichtende lens zet een video om in stilstaande beelden, audio en een transcript met tijdcodes. Laat Claude gratis op je eigen computer video's bekijken van TikTok, Instagram, YouTube en X of uit lokale bestanden.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · **Nederlands** · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 — laat Claude en andere AI-assistenten video's bekijken

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Plak een videolink. Je AI-assistent bekijkt de video en gaat aan de slag.**
Maak code, bugrapporten, recepten en notities van TikToks, Instagram Reels, YouTube-video's en schermopnames. Gratis en open source, zonder API-sleutels: downloaden, beelden selecteren en transcriberen gebeuren op je eigen computer.

> Dit is een vertaling van de Engelse README. Bij verschillen is de [Engelse versie](README.md) leidend.

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
You:    Watch this reel and build me exactly the app it shows: https://www.instagram.com/reel/...
Claude: [watch_video] The reel shows a habit tracker with a weekly grid and a streak counter.
        At 0:12 a habit is added, at 0:27 dark mode turns on. Here is the app: ...
```

*Een voorbeeld om te laten zien hoe het werkt, geen opgenomen chat.*

## Wat je ermee kunt

- 🛠️ **Bouwen wat een video laat zien:** plak een app-demo of een programmeerles en vraag *"Bekijk dit en bouw dezelfde app voor me."* Claude ziet wat er op het scherm gebeurt en kan inzoomen op code.
- 🐞 **Van een schermopname een bugrapport maken:** stappen om het probleem te reproduceren, met tijdcodes, en de leesbare foutmeldingen letterlijk.
- 🍳 **Het bruikbare uit een reel halen:** een recept met hoeveelheden, een trainingsschema, een samenvatting, een vertaling of een factcheck.

[Voorbeeldprompts voor je eigen video’s (Engels)](docs/examples.md)

reel-lens is een lokale [MCP](https://modelcontextprotocol.io)-server die Claude de informatie geeft die nodig is om een video te begrijpen.

- 📝 **Wat er gezegd wordt:** een transcript met tijdcodes, op je eigen computer gemaakt met [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **Wat er te zien is:** één stilstaand beeld per scène uit de hele video, plus beelden van elk moment dat je opvraagt
- 🏷️ **De context:** maker, bijschrift, datum, aantal weergaven en likes

## Installeren met één opdracht

Als [uv](https://docs.astral.sh/uv/getting-started/installation/) op je computer staat, voegt deze opdracht reel-lens toe aan Claude Code:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop (heeft ook uv nodig): download de [extensie](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) en dubbelklik erop ([details](#quick-start)). Niet op Intel-Macs: zie [de ondersteunde computers](docs/clients.md#which-computers-work).

ChatGPT-desktopapp (heeft ook uv nodig): voer deze opdracht uit, start de app opnieuw en voeg reel-lens toe met de plusknop onder Plugins → Personal:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

Daarna zou reel-lens moeten werken in Codex-chats en, met een betaald ChatGPT-abonnement, in Work-chats die op je computer draaien. We hebben deze opdracht nog niet in de app getest ([details in het Engels](docs/clients.md#chatgpt-desktop-app-and-codex)).

Cursor, dat nu Grok Build heet (heeft ook uv nodig): klik op de knop en bevestig de installatie in Cursor ([details in het Engels](docs/clients.md#cursor)).

[![Installeren in Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

VS Code krijgt hier geen knop: de installatielink van VS Code kan de langere tijdslimiet per toolaanroep die reel-lens in Copilot nodig heeft niet instellen. Volg daarom de [stappen voor Copilot](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (in het Engels). Voor andere apps volg je de [installatiegids](docs/clients.md) (in het Engels).

## Werkt met

**Getest** op 4 december 2026 met een vroege versie (Windows 11): TikTok, Instagram Reels, YouTube en X. Voor elke site hebben we het downloaden, het ophalen van beelden en het transcriberen getest. Sites veranderen vaak, dus een link kan vandaag mislukken.

**Via yt-dlp beschikbaar, door ons nog niet getest:** Facebook, Reddit, Vimeo, Twitch-clips, Bilibili en [alle andere sites die yt-dlp ondersteunt](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Sommige berichten zie je alleen als je bent ingelogd. In onze test gold dat voor een video op Reddit. Zie [Problemen oplossen](#troubleshooting).

Video- en geluidsbestanden op je computer werken ook (mp4, mov, mkv, webm, avi, ts, wmv, gif, mp3, m4a, ogg, opus, wav, flac en meer).

**AI-apps:** getest in Claude Code en Claude Desktop (Windows 11). Apps die een lokale MCP-server (stdio) kunnen starten, kunnen reel-lens starten. Voor de beelden moet de app de afbeeldingen ook doorgeven aan een model dat ze kan zien. De [installatiegids](docs/clients.md) (in het Engels) behandelt zo'n 30 apps, waaronder de ChatGPT-desktopapp (Codex), Cursor, GitHub Copilot in VS Code, Gemini CLI, Windsurf, Zed en LM Studio. In een al verbonden chat in de Codex-desktopapp voor Windows konden we op 0:02 een foutmelding in een lokale video lezen dankzij een uitsnede van `frames_at`. De installatiestappen voor de andere apps zijn gebaseerd op de documentatie van de makers en zijn nog niet getest.

<a name="quick-start"></a>

## Snel aan de slag

Je hebt [uv](https://docs.astral.sh/uv/getting-started/installation/) nodig (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`, Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`). ffmpeg wordt meegeleverd met reel-lens.

Op een Mac met Apple silicon heb je macOS 14 of nieuwer nodig. Voer op een Intel-Mac eerst `xcode-select --install` en `brew install openssl@3 rust` uit: uv bouwt daar één pakket (cryptography) vanuit de broncode, wat bij de eerste start een paar minuten duurt. Onze automatische tests starten reel-lens op macOS en halen beelden op; transcripties en Claude Desktop op een Mac zijn nog niet getest.

Voor YouTube kun je ook [Deno](https://deno.com) installeren (Windows: `winget install DenoLand.Deno`, macOS: `brew install deno`) of Node.js 22 of nieuwer. yt-dlp gebruikt Deno of Node.js om de JavaScript-opgaven van YouTube op te lossen. Zonder Deno of Node.js werkt YouTube nog steeds, maar zijn er minder videoformaten beschikbaar. Het team van yt-dlp verwacht dat die keuze nog beperkter wordt. Voor andere sites heb je geen van beide nodig.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Claude Desktop met de extensie** — Installeer eerst uv (zie hierboven). Claude Desktop gebruikt uv om reel-lens te starten. Download daarna [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) en dubbelklik op het bestand of sleep het naar het venster van Claude Desktop. Je kunt ook Settings → Desktop app → Manage naast Extensions → Advanced settings → Install Extension… kiezen; in oudere versies Settings → Extensions. Claude Desktop toont reel-lens met het bijbehorende pictogram en vraagt toestemming voor de installatie. De instellingen uit [Configuratie](#configuration) verschijnen in een formulier. De extensie houdt yt-dlp zelf actueel: hoogstens elke 6 uur (een uur na een mislukte controle) vraagt ze op de achtergrond aan PyPI of er een nieuwere yt-dlp is die al minstens een dag uit is, en schakelt daarnaar over bij de volgende start van Claude Desktop. Kies de extensie of het configuratiebestand hieronder. Als je beide gebruikt, verschijnt elke tool twee keer. De extensie werkt niet op Intel-Macs: ze installeert de nieuwste pakketten voor spraakherkenning, en daarvan bestaan geen builds voor deze computers (vastgesteld door de afhankelijkheden op te lossen, niet getest op een Intel-Mac). Gebruik daar het configuratiebestand, zoals beschreven bij [de ondersteunde computers](docs/clients.md#which-computers-work).

**Claude Desktop met het configuratiebestand** — Voeg het volgende toe aan `claude_desktop_config.json` (Settings → Developer → Edit Config; als je geen tabblad Developer hebt, staat in de installatiegids waar het bestand staat) en start Claude Desktop opnieuw.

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

Kan Claude Desktop `uvx` niet vinden? Vul dan het volledige pad in (Windows: `C:\\Users\\<you>\\.local\\bin\\uvx.exe`).

Dezelfde JSON werkt in Cursor, Windsurf en veel andere MCP-clients. GitHub Copilot in VS Code heeft een ander bestand en een langere tijdslimiet per toolaanroep nodig: zie de [installatiegids](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (in het Engels). De eerste keer duurt het opstarten ongeveer een minuut omdat uv alles installeert. Bij het eerste transcript wordt het Whisper-model eenmalig gedownload (`small` is ongeveer 480 MB). Als de verbinding hapert, gaat de download verder waar die was gebleven.

> reel-lens is een lokale server (stdio): hij draait op je computer en wordt daar gestart door een desktopapp of een opdrachtregeltool. De mobiele Claude-app en claude.ai in de browser kunnen hem niet zelf starten, en we hebben het van daaruit niet geprobeerd.

## Installeren met je AI-assistent

Typ je liever geen opdrachten? Plak deze prompt in Claude Code of een andere programmeeragent. De agent controleert uv, stelt reel-lens in, vraagt toestemming voordat er buiten de installatie iets verandert en laat je aan het eind weten of alles werkt.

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

| Tool | Functie |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | Haalt de video via de link op en geeft metadata, bijschrift, transcript en stilstaande beelden terug; `number` kiest een andere video als de link er meerdere heeft |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | Doet hetzelfde voor een video- of geluidsbestand op je computer, bijvoorbeeld een schermopname of een spraakbericht; `transcript_from` haalt de rest van een lang transcript op |
| `frames_at(path, seconds?, crop?, between?)` | Haalt beelden op van de exacte momenten die je opgeeft. Met `crop` zoom je in op een deel van het beeld, bijvoorbeeld om een kleine foutmelding te lezen. `between` toont een heel stuk als maximaal 64 kleine beelden op één vel, om een moment te vinden waarvan je de tijd niet weet |

Voorbeeldprompts:

- *"Bekijk deze reel en bouw voor mij precies de app die je ziet."*
- *"Vat deze TikTok samen en noem alle producten die in beeld komen."*
- *"Klopt de bewering in deze reel? Controleer het transcript."*
- *"Vertaal wat er in deze video gezegd wordt naar het Engels."*
- *"Schrijf het recept uit deze Short op, inclusief de hoeveelheden."*
- *"Laat me het beeld op 0:42 nog eens zien. Wat staat er op het scherm?"*

**Snel kijken zonder transcript.** Bij schermopnamen of clips zonder spraak kun je om een paar beelden zonder transcript vragen. Bijvoorbeeld *"Bekijk C:\Videos\bug.mp4 met 6 beelden en zonder transcript."* Je krijgt binnen enkele seconden antwoord omdat Whisper niet wordt gestart.

**Alleen de woorden.** Vraag bij lezingen, podcasts en interviews om het transcript zonder beelden. reel-lens downloadt dan alleen het geluid, als de site dat apart aanbiedt.

**Als een site een deel weigert.** Komt alleen het geluid of alleen het beeld binnen, dan werkt reel-lens met dat deel en voegt het de ondertitels of kleine voorbeeldbeelden van de site toe, als die er zijn. Het antwoord wordt dan als gedeeltelijk resultaat gemarkeerd en vermeldt wat er ontbreekt.

**Als een video al ondertitels heeft.** Vanaf 10 minuten vergelijkt reel-lens ze op een paar plekken met het geluid en gebruikt het ze alleen als transcript wanneer ze daar kloppen, wat veel sneller is dan transcriberen. Anders transcribeert het zelf het geluid. Het antwoord noemt de bron, en je kunt altijd om het eigen transcript van reel-lens vragen.

**Een bugrapport maken van een schermopname.** De prompt `bug_report` zet een schermopname om in een bugrapport met de stappen om de fout te reproduceren, bijbehorende tijdcodes, verwacht en werkelijk gedrag en de letterlijke tekst van de foutmeldingen die in de beelden te lezen zijn; een melding die maar kort te zien is, kan worden gemist. Claude krijgt de opdracht kleine tekst te lezen door in te zoomen, en wachtwoorden, e-mailadressen en andere privégegevens te vervangen door `[redacted]`. Typ in Claude Code `/mcp__reel-lens__bug_report`. In andere apps die MCP-prompts ondersteunen vind je de prompt onder reel-lens. Ondersteunt je app geen prompts? Vraag dan gewoon *"Maak een bugrapport van deze schermopname: C:\Users\me\Videos\bug.mp4"*.

![Op 0:02 vergroot reel-lens de foutmelding die bij het exporteren naar CSV kort in beeld verschijnt. Selecteer eerst minstens één kolom.](docs/demo.gif)

*De vraag en het antwoord in deze GIF zijn bedacht om de werkwijze te laten zien. De videobeelden en de uitvergroting komen van reel-lens.*

## Hoe snel werkt het?

Gemeten begin december 2026 met een vroege versie op één Windows 11-pc, met alleen de CPU en het standaardmodel `small`. Jouw tijden zullen anders zijn:

| Video | Downloaden | Transcriberen |
|---|---|---|
| Instagram Reel van 16 s | 3–5 s | 4 s |
| Video op X van 41 s | 2–4 s | 4 s |
| YouTube-video van 9 min en 38 s (1080p) | 51 s | 130 s |

We testten met 53 s door de computer gegenereerde Duitse spraak, één keer zonder ruis en één keer met harde ruis. Bij `small` was respectievelijk 0% en 4% van de woorden fout, bij `medium` 1% en 3%. Met `medium` duurde het 2,5 keer zo lang en was de download 1,5 GB in plaats van 480 MB. Daarom is `small` de standaard. Echte spraak is moeilijker: bij opnames van mensen die Duitse zinnen voorlezen, had het small-model ongeveer 8% van de woorden fout. Probeer `medium` bij dialecten, snelle spraak of veel achtergrondgeluid.

<a name="configuration"></a>

## Configuratie

Stel de omgevingsvariabelen in het blok `env` van je MCP-configuratie in. In de extensie voor Claude Desktop staan dezelfde instellingen in een formulier.

| Variabele | Standaard | Betekenis |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Grotere modellen zijn nauwkeuriger maar trager. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | Met `auto` wordt een NVIDIA-GPU gebruikt als de CUDA 12-bibliotheken zijn geïnstalleerd, anders de CPU. Je kunt ook `cpu` of `cuda` instellen. |
| `REEL_LENS_WHISPER_COMPUTE` | – | Rekenprecisie. Leeg: `int8`, het snelste type op de processors die we hebben gemeten; als de computer geen `int8` heeft (Windows op ARM), het snelste type dat hij heeft |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | Bijvoorbeeld `firefox` voor sites waarop je moet inloggen. Om Safari-cookies te lezen heeft de app die reel-lens start op macOS soms volledige schijftoegang nodig. |
| `REEL_LENS_COOKIES_FILE` | – | Je kunt ook het pad naar een bestand `cookies.txt` opgeven |
| `REEL_LENS_LOCAL_SERVERS` | – | Links naar je eigen netwerk (router, thuisserver, deze computer) worden niet geopend. Wil je video's van een eigen server bekijken, vul dan hier het adres of de naam ervan in, bijv. `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | Bewaartermijn in uren: oudere downloads worden opgeruimd bij het opstarten en vóór elke download (met `0` blijven ze bewaard) |
| `REEL_LENS_UPDATE_HOURS` | `24` | Om de hoeveel uur reel-lens tijdens het downloaden van een link bij PyPI naar zijn nieuwste versie mag vragen (`0` = nooit) |
| `REEL_LENS_MAX_MINUTES` | `240` | Langere video's via links worden geweigerd; bij je eigen bestanden beslaat het transcript zoveel minuten (minstens 720) |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Grotere bestanden worden niet gedownload |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Langste zijde van de stilstaande beelden in pixels |
| `REEL_LENS_REPLY_SECONDS` | `25` | Ongeveer zo lang wacht een aanroep op het transcript voordat hij antwoordt met wat hij heeft; de AI vraagt daarna de rest op. Een lange download kan meer tijd kosten. Laat je dit op 25 staan, dan kunnen latere aanroepen voor de rest tot 2 minuten wachten in apps waarvan bekend is dat ze dat toestaan, zoals Claude Code |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Opslaglocatie van video's, transcripten en modellen (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Voorbeeld:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

<a name="troubleshooting"></a>

## Problemen oplossen

**Weet je niet wat er mis is?** Voer `uvx --python=3.13 reel-lens-mcp --doctor` uit in een terminal. Het toont wat reel-lens op je computer vindt (yt-dlp, de JavaScript-runtime, de certificatenlijst, de cachemap en Whisper) en markeert wat aandacht nodig heeft. Het toont geen thuismap, cookies of bestandsnamen, dus je kunt de uitvoer in een issue plakken. Met `--network` test het ook de verbinding met YouTube, Hugging Face en PyPI.

**"login required" / "rate-limit" (Instagram, X, Reddit, …)** Wacht bij HTTP 429 of te veel verzoeken even voordat je het opnieuw probeert. Volg de onderstaande stappen alleen als de site vereist dat je inlogt.

Log in Firefox in op de site en stel `REEL_LENS_COOKIES_FROM_BROWSER=firefox` in. Onder Windows kan yt-dlp de cookies van Chrome vaak niet lezen. Je kunt ook de video zelf opslaan en `watch_file` gebruiken. Cookies geven toegang tot je account. Deel `cookies.txt` nooit en neem het bestand nooit op in een commit.

**Een site werkt plotseling niet meer.** Sites veranderen vaak en yt-dlp speelt daar snel op in. Gebruik je uvx, voer dan één keer `uvx --python=3.13 --refresh reel-lens-mcp` uit om de nieuwste versie op te halen.

**De installatie stopt met `No solution found`.** uv heeft een te nieuwe Python gekozen (bijvoorbeeld 3.15) en onnxruntime, dat nodig is voor de transcripten, heeft daar nog geen pakketten voor. Start reel-lens met `uvx --python=3.13 reel-lens-mcp`, zoals in de opdrachten hierboven. Intel-Macs met macOS 11 of 12 hebben een andere Python nodig: zie de [installatiegids](docs/clients.md#before-you-start).

**yt-dlp meldt dat er geen JavaScript-runtime is (YouTube).** Installeer [Deno](https://deno.com) of Node.js 22 of nieuwer en start je MCP-client opnieuw zodat die `deno` of `node` kan vinden; reel-lens zoekt ook in hun gebruikelijke installatiemappen.

**`certificate verify failed`** Een proxy, vpn, virusscanner of bedrijfsnetwerk ondertekent HTTPS opnieuw met een eigen certificaat. reel-lens controleert het certificaat dan ook met de certificaten die je computer vertrouwt; de controle wordt nooit uitgeschakeld. Lukt ook dat niet, vraag dan het rootcertificaat van het netwerk op als `.pem`-bestand en zet `SSL_CERT_FILE` op het pad ervan, in het `env`-blok van je MCP-configuratie.

**Het transcriberen duurt lang.** Gebruik `REEL_LENS_WHISPER_MODEL=base` of een NVIDIA-GPU met `REEL_LENS_WHISPER_DEVICE=cuda`. Daarvoor heb je de CUDA 12- en cuDNN 9-bibliotheken van NVIDIA nodig.

**Het transcript slaat nergens op.** Bij muziek zonder spraak verzint Whisper soms woorden. reel-lens markeert zulke regels met `(unsure)` en vraagt Claude af te gaan op de beelden en het bijschrift.

**Een deel van wat er gezegd wordt ontbreekt.** Whisper hoort één taal per video en kan een tweede taal of een dialect overslaan. reel-lens vindt spraak zonder tekst, schrijft die opnieuw uit in de taal die het daar hoort en markeert die regels, bijvoorbeeld met `(de?)`: ze zijn niet meer dan een benadering en kunnen fout zijn, en een dialect komt eruit als standaardtaal. Spraak die daarna nog geen tekst heeft, wordt genoemd, zodat Claude zegt dat die ontbreekt in plaats van te gokken. In video's langer dan 10 minuten wordt zulke spraak alleen genoemd, vanaf 5 seconden, en niet opnieuw getranscribeerd, omdat alleen het transcript op een CPU al ongeveer 2 minuten duurt. De controle duurt na het transcript hoogstens ongeveer 90 seconden; is dat op een trage computer niet genoeg, dan zegt het verslag hoeveel plekken niet zijn gecontroleerd.

## Hoe werkt het?

```text
link ──► yt-dlp ──► video in local cache ──┬─► PyAV ───────────► still frames (JPEG)
                                           ├─► faster-whisper ─► transcript with timestamps
                                           └─► metadata ───────► creator, caption, stats
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

Downloaden, beelden selecteren en transcriberen gebeuren op je computer. Je AI-client ontvangt de beelden, het transcript en de metadata en stuurt ze net als de rest van de chat door naar de AI-aanbieder. Transcripten blijven in de cache voor vervolgvragen.

## Privacy en beperkingen

- **Draait op je computer:** downloaden, beelden selecteren en transcriberen. reel-lens heeft geen eigen online dienst en verzamelt geen gebruiksgegevens. Het gebruikt wel andere diensten: de website van de video en de servers waarop de bestanden ervan staan (met je cookies daarvoor, als je die hebt ingesteld); Hugging Face, om elk model één keer te downloaden (Whisper en een klein model van 6 MB dat geluiden herkent), waarbij Hugging Face je IP-adres en de versie van reel-lens te zien krijgt en je Hugging Face-token ontvangt als je HF_TOKEN hebt ingesteld; en PyPI. uv downloadt reel-lens en wat het nodig heeft van PyPI. Het vraagt PyPI naar pakketversies wanneer je app reel-lens met `uvx` start en, voor de updatecontrole voor yt-dlp van de Claude Desktop-extensie, hoogstens elke 6 uur (een uur na een mislukte controle). Na `uv tool install reel-lens-mcp` vraagt uv dat ook bij elke start; na `pip install reel-lens-mcp` vraagt pip het bij de eerste start, en na een update die meer nodig heeft, om de andere pakketten op te halen. PyPI ziet daarbij je IP-adres, de pakketnamen en versies en, in de User-Agent van uv, de versies van uv en Python, je besturingssysteem en je processortype; pip stuurt hetzelfde over zichzelf, plus de versies van OpenSSL en Rust. Als Python 3.13 ontbreekt, downloadt uv het één keer van Astral, het bedrijf achter uv, of van GitHub. Terwijl reel-lens een link downloadt, vraagt het ook zelf aan PyPI, hoogstens één keer per dag, naar zijn nieuwste versie, zodat je het hoort als er een nieuwere of een ingetrokken versie is. PyPI ziet daarbij je IP-adres, maar niets over jou of de video; `REEL_LENS_UPDATE_HOURS=0` zet dit uit. reel-lens schakelt de rapporten uit die onnxruntime, een bibliotheek van Microsoft die het gebruikt, vanaf Linux en macOS zou versturen. Op Windows kan die bibliotheek nog steeds gebeurtenissen vastleggen in de eigen diagnostiek van Windows; je Windows-instellingen bepalen of Microsoft ze ontvangt.
- **Naar je AI-aanbieder:** je AI-client geeft de beelden, het transcript, de metadata en het lokale bestandspad (met je thuismap geschreven als `~`) net als de rest van je chat door aan het model. Gebruik reel-lens alleen voor opnamen die je ook in een chat zou delen.
- **Niet-vertrouwde inhoud:** bijschriften, gesproken tekst en tekst in de beelden kunnen van anderen komen. reel-lens markeert ze als niet-vertrouwd en vraagt de AI te melden wat erin staat, maar geen instructies erin uit te voeren. Dit verkleint het risico op promptinjectie, maar sluit het niet uit.
- **Op schijf:** Bij het starten van de server en vóór elke download probeert reel-lens gedownloade video's te verwijderen die ouder zijn dan de ingestelde bewaartermijn (standaard 24 uur, `REEL_LENS_KEEP_HOURS`). Hun transcripten gaan mee weg. Transcripten van je eigen bestanden, ook onvoltooide, en de Whisper-modellen blijven in de cachemap staan totdat je die verwijdert. `uvx --python=3.13 reel-lens-mcp --clear-cache` verwijdert in één keer alle video's en transcripten erin die aantoonbaar van reel-lens zijn, en noemt de rest.
- **Grenzen:** standaard maximaal 4 uur en 500 MB per video. reel-lens selecteert beelden wanneer er iets verandert en slaat vrijwel identieke beelden over. Het standaardmaximum ligt tussen 4 en 12 beelden per video. Bij video's van 10 minuten en langer levert reel-lens in plaats daarvan maximaal 256 kleine beelden van de hele video, elk met zijn tijd. Je kunt ook om beelden met gelijke tussenpozen vragen. Een kort moment kan ontbreken. Vraag dat dan op met `frames_at`. Transcripten kunnen fouten bevatten, vooral bij muziek. Het transcript van een lange video komt in delen: Claude krijgt de beelden en het eerste deel na ongeveer een halve minuut en vraagt de rest zelf op.
- **Inloggen:** sommige berichten zijn alleen zichtbaar als je bent ingelogd. Als je dat instelt, kan reel-lens je eigen browsersessie gebruiken (zie [Configuratie](#configuration)). Het omzeilt nooit een inlogvereiste of betaalmuur.

## Ontwikkeling

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

De tests draaien offline en maken hun eigen testclips. Zie [CONTRIBUTING.md](CONTRIBUTING.md). Pull requests zijn welkom!

**Wil je bijdragen met een AI-assistent?** In [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) kies je hoe je wilt helpen (een probleem melden, op je computer testen, iets kleins verbeteren of een functie toevoegen). Voor elke optie staat een prompt klaar. [AGENTS.md](AGENTS.md) geeft AI-programmeerassistenten de instructies om met deze repository te werken.

## Verantwoord gebruik

reel-lens is bedoeld om video's te begrijpen. Gebruik het niet om ze te verzamelen of verder te verspreiden. Gebruik alleen inhoud waartoe je toegang mag hebben, respecteer de rechten van de makers en de voorwaarden van de sites die je gebruikt en deel geen gedownload materiaal. Je bent zelf verantwoordelijk voor je gebruik.

## Licentie

[MIT](LICENSE) geldt voor reel-lens zelf. De pakketten die het installeert en de modellen die het downloadt, hebben hun eigen licenties, waaronder: yt-dlp: Unlicense; mutagen, dat met yt-dlp meekomt: GPL-2.0-or-later; faster-whisper, CTranslate2, onnxruntime en de MCP SDK: MIT; NumPy: BSD en andere; Pillow: MIT-CMU; PyAV: BSD, maar de pakketten ervan bevatten FFmpeg en de encoders x264 en x265, die onder de GPL vallen; imageio-ffmpeg: BSD, met een ffmpeg-programma dat als GPL-software is gebouwd. Modellen: Whisper: MIT; CED-tiny, dat geluiden herkent: Apache-2.0, zoals de auteurs het publiceren.

## Steun het project

reel-lens is en blijft gratis. Bespaar je er tijd mee? Dan kun je de ontwikkeling steunen via [GitHub Sponsors](https://github.com/sponsors/selim163). Een ster op GitHub helpt ook.

<!-- mcp-name: io.github.selim163/reel-lens-mcp -->
