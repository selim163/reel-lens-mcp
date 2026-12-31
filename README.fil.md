![reel-lens: Isang kumikinang na lente ang kumukuha ng mga larawan, audio at transkripsiyong may mga timestamp mula sa video. Ipanood kay Claude ang anumang video mula sa TikTok, Instagram, YouTube, X o lokal na file, nang libre sa computer mo.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · **Filipino** · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 — ipanood kay Claude at sa iba pang AI assistant ang mga video

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**I-paste ang link ng video. Panonoorin ito ng AI assistant mo at sisimulan ang trabaho.**
Gawing code, bug report, resipe at notes ang mga TikTok, Instagram Reel, video sa YouTube at screen recording. Libre at open source, walang kailangang API key: sa sarili mong computer ginagawa ang pag-download, pagkuha ng mga frame at transkripsiyon.

> Salin ito ng README sa Ingles. Kung may pagkakaiba, sundin ang [bersiyon sa Ingles](README.md).

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
You:    Watch this reel and build me exactly the app it shows: https://www.instagram.com/reel/...
Claude: [watch_video] The reel shows a habit tracker with a weekly grid and a streak counter.
        At 0:12 a habit is added, at 0:27 dark mode turns on. Here is the app: ...
```

*Halimbawa para ipakita kung paano ito gumagana, hindi isang nai-record na chat.*

## Ano ang magagawa mo rito

- 🛠️ **Gawin ang ipinapakita ng video:** i-paste ang demo ng app o tutorial sa pagko-code at sabihing *"Panoorin mo ito at gawan mo ako ng kaparehong app."* Nakikita ni Claude ang nangyayari sa screen at kaya niyang i-zoom in ang code.
- 🐞 **Gawing bug report ang screen recording:** mga hakbang para maulit ang problema, may mga timestamp, at ang mga error message na nababasa nito, nang eksakto.
- 🍳 **Kunin ang kapaki-pakinabang na bahagi ng isang reel:** resipe na may sukat, plano sa pag-eehersisyo, buod, salin o pagsusuri kung totoo ang sinasabi.

[Mga prompt na puwedeng kopyahin para sa sarili mong video (sa Ingles)](docs/examples.md)

Ang reel-lens ay isang lokal na [MCP](https://modelcontextprotocol.io) server na nagbibigay kay Claude ng kailangan niya para maunawaan ang video.

- 📝 **Ang sinasabi:** transkripsiyong may mga timestamp, na ginagawa sa computer mo gamit ang [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **Ang ipinapakita:** tig-isang frame mula sa bawat eksena sa buong video, pati mga frame sa anumang oras na hilingin mo
- 🏷️ **Ang konteksto:** gumawa ng video, caption, petsa, bilang ng mga panonood at like

## I-install gamit ang isang command

Kapag may [uv](https://docs.astral.sh/uv/getting-started/installation/) na sa computer mo, idinadagdag ng command na ito ang reel-lens sa Claude Code:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop (kailangan din ng uv): i-download ang [extension](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) at i-double-click ito ([detalye](#quick-start)). Hindi gagana sa Intel Mac: tingnan [kung saang mga computer ito gumagana](docs/clients.md#which-computers-work).

ChatGPT desktop app (kailangan din ng uv): patakbuhin ang command na ito, i-restart ang app, at idagdag ang reel-lens gamit ang plus button sa Plugins → Personal:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

Pagkatapos nito, dapat gumana ang reel-lens sa mga Codex chat at, sa may bayad na ChatGPT plan, sa mga Work chat na tumatakbo sa computer mo. Hindi pa namin nasusubukan ang command na ito sa app ([detalye sa Ingles](docs/clients.md#chatgpt-desktop-app-and-codex)).

Cursor, na tinatawag na ngayong Grok Build (kailangan din ng uv): i-click ang button, saka kumpirmahin ang pag-install sa Cursor ([detalye sa Ingles](docs/clients.md#cursor)).

[![I-install sa Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

Walang button dito para sa VS Code: hindi kayang itakda ng install link nito ang mas mahabang time limit bawat tool call na kailangan ng reel-lens sa Copilot, kaya sundin ang [mga hakbang para sa Copilot](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (nasa Ingles). Para sa iba pang app, sundin ang [gabay sa pag-set up](docs/clients.md) (nasa Ingles).

## Gumagana sa

**Nasubukan na** noong 4 Disyembre 2026, gamit ang isang maagang bersiyon (Windows 11), ang TikTok, Instagram Reels, YouTube at X. Sinubukan namin sa bawat isa ang pag-download, pagkuha ng mga frame at paggawa ng transkripsiyon. Madalas magbago ang mga site, kaya puwedeng pumalya ang isang link ngayon.

**Suportado ng yt-dlp pero hindi pa namin nasusubukan:** Facebook, Reddit, Vimeo, mga clip sa Twitch, Bilibili at [lahat ng iba pang site na suportado ng yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). May mga post na makikita lang kapag naka-log in ka, gaya ng isang video sa Reddit na sinubukan namin. Tingnan ang [Paglutas ng mga problema](#troubleshooting).

Puwede rin ang mga video at audio file sa computer mo (mp4, mov, mkv, webm, avi, ts, wmv, gif, mp3, m4a, ogg, opus, wav, flac at iba pa).

**Mga AI app:** nasubukan sa Claude Code at Claude Desktop (Windows 11). Kayang patakbuhin ang reel-lens ng mga app na kayang magpatakbo ng lokal (stdio) na MCP server. Para sa mga still frame, dapat ding maipasa ng app ang mga larawan sa modelong nakakakita ng mga ito. Saklaw ng [gabay sa pag-set up](docs/clients.md) (nasa Ingles) ang mga 30 app, kabilang ang ChatGPT desktop app (Codex), Cursor, GitHub Copilot sa VS Code, Gemini CLI, Windsurf, Zed at LM Studio. Sa isang nakakonekta nang chat sa Codex desktop app sa Windows, nabasa namin ang mensahe ng error sa 0:02 ng isang lokal na video gamit ang bahagi ng frame na ibinalik ng `frames_at`. Batay sa dokumentasyon ng mga gumawa ang iba pang setup at hindi pa namin nasusubukan ang mga ito.

<a name="quick-start"></a>

## Pagsisimula

Kailangan mo ng [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`, Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`). Kasama na sa reel-lens ang ffmpeg.

Sa Mac na may Apple silicon, kailangan ang macOS 14 o mas bago. Sa Intel Mac, patakbuhin muna ang `xcode-select --install` at `brew install openssl@3 rust`: doon ay bubuuin ng uv ang isang package (cryptography) mula sa source code, na tumatagal nang ilang minuto sa unang pagbukas. Pinapatakbo ng mga awtomatikong test namin ang reel-lens sa macOS at nakakakuha ang mga ito ng mga still frame; hindi pa nasusubukan ang mga transkripsiyon at ang Claude Desktop sa Mac.

Para sa YouTube, puwede ka ring mag-install ng [Deno](https://deno.com) (Windows: `winget install DenoLand.Deno`, macOS: `brew install deno`), o ng Node.js 22 o mas bago. Ginagamit ito ng yt-dlp para lutasin ang mga JavaScript challenge ng YouTube. Kung wala ito, gumagana pa rin ang YouTube pero mas kaunti ang mapagpipiliang format ng video. Inaasahan ng mga developer ng yt-dlp na lalo pa itong malilimitahan. Hindi ito kailangan sa ibang site.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Extension para sa Claude Desktop** — I-install muna ang uv (tingnan sa itaas) dahil ginagamit ito ng Claude Desktop para simulan ang reel-lens. I-download ang [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) at i-double-click ito o i-drag papunta sa window ng Claude Desktop. Puwede mo ring piliin ang Settings → Desktop app → Manage sa tabi ng Extensions → Advanced settings → Install Extension…; sa mas lumang mga bersiyon, Settings → Extensions. Ipapakita ng Claude Desktop ang reel-lens kasama ang icon nito at hihingi ng pahintulot bago mag-install. Makikita sa isang form ang mga opsiyon sa [Mga setting](#configuration). Kusang pinananatiling bago ng extension ang yt-dlp: hindi hihigit sa isang beses bawat 6 na oras (isang oras matapos ang pagsusuring nabigo), nagtatanong ito sa PyPI sa background kung may mas bagong yt-dlp na hindi bababa sa isang araw nang nailabas, at lilipat ito roon sa susunod na pagbukas ng Claude Desktop. Pumili lang ng isa sa extension at sa config file sa ibaba. Kung pareho ang gagamitin, dalawang beses lalabas ang bawat tool. Hindi gumagana ang extension sa Intel Mac: ini-install nito ang pinakabagong mga package para sa speech recognition, na walang build para sa Intel Mac (nalaman sa pag-resolve ng mga package, hindi pa nasusubukan sa Intel Mac). Sa mga computer na iyon, gamitin ang config file gaya ng nakasaad sa [bahagi kung saang mga computer ito gumagana](docs/clients.md#which-computers-work).

**Claude Desktop gamit ang config file** — idagdag ang sumusunod sa `claude_desktop_config.json` (Settings → Developer → Edit Config; kung wala kang Developer tab, sinasabi ng gabay sa pag-set up kung nasaan ang file), pagkatapos ay i-restart ang Claude Desktop.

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

Kung hindi makita ng Claude Desktop ang `uvx`, ilagay ang buong path nito (Windows: `C:\\Users\\<you>\\.local\\bin\\uvx.exe`).

Gumagana rin ang parehong JSON sa Cursor, Windsurf at marami pang ibang MCP client. Ang GitHub Copilot sa VS Code ay nangangailangan ng ibang file at mas mahabang time limit bawat tool call: tingnan ang [gabay sa pag-set up](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (nasa Ingles). Sa unang pagbukas, aabutin nang mga isang minuto habang ini-install ng uv ang lahat ng kailangan. Sa unang transkripsiyon, isang beses na ida-download ang modelo ng Whisper (mga 480 MB para sa `small`). Kung maputol ang koneksiyon, magpapatuloy ang download kung saan ito tumigil.

> Lokal na server (stdio) ang reel-lens: tumatakbo ito sa computer mo at pinapatakbo roon ng isang desktop app o command line tool. Hindi ito kayang patakbuhin nang mag-isa ng mobile app ng Claude o ng claude.ai sa browser, at hindi pa namin ito nasusubukan mula sa mga iyon.

## Mag-install sa tulong ng AI assistant mo

Ayaw mo bang mag-type ng mga command? I-paste ang prompt na ito sa Claude Code o sa ibang coding agent. Susuriin nito ang uv, ise-set up ang reel-lens, hihingi ng pahintulot bago magbago ng anuman sa labas ng setup at sasabihin sa dulo kung gumagana ang lahat.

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

## Mga tool

| Tool | Gamit |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | Kinukuha ang video mula sa link at ibinabalik ang metadata, caption, transkripsiyon at mga frame; pinipili ng `number` ang ibang video kapag marami ang nasa link |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | Ginagawa rin ito para sa video o audio file sa computer mo, gaya ng screen recording o voice message; kinukuha ng `transcript_from` ang natitirang bahagi ng mahabang transkripsiyon |
| `frames_at(path, seconds?, crop?, between?)` | Kinukuha ang mga frame sa eksaktong oras na tinukoy mo. Gamitin ang `crop` para palakihin ang bahagi ng larawan, halimbawa para mabasa ang maliit na mensahe ng error. Ipinapakita ng `between` ang isang buong bahagi bilang hanggang 64 na maliliit na larawan sa isang pahina, para mahanap ang sandaling hindi mo alam ang oras |

Mga halimbawang prompt:

- *"Panoorin mo ang reel na ito at gawan mo ako ng app na katulad na katulad ng ipinapakita rito."*
- *"Ibuod mo ang TikTok na ito at ilista ang lahat ng produktong ipinakita."*
- *"Totoo ba ang sinasabi sa reel na ito? Suriin mo ang transkripsiyon."*
- *"Isalin mo sa Ingles ang sinasabi sa video na ito."*
- *"Isulat mo ang resipe mula sa Short na ito, kasama ang sukat ng bawat sangkap."*
- *"Ipakita mo ulit ang eksena sa 0:42. Ano ang nakasulat sa screen?"*

**Mabilisang pagtingin nang walang transkripsiyon.** Para sa screen recording o clip na walang nagsasalita, humiling ng ilang frame at walang transkripsiyon. Halimbawa, *"Tingnan mo ang C:\Videos\bug.mp4 gamit ang 6 na frame lang, walang transkripsiyon."* Ilang segundo lang ang hihintayin mo dahil hindi na pinapatakbo ang Whisper.

**Mga salita lang.** Para sa mga talumpati, podcast, at panayam, humiling ng transkripsiyon na walang frame. Tunog lang ang ida-download ng reel-lens kung hiwalay itong ibinibigay ng site.

**Kapag may bahaging tinanggihan ng site.** Kung tunog lang o larawan lang ang nakuha, iyon ang gagamitin ng reel-lens at idaragdag nito ang mga subtitle o maliliit na preview image ng site kung mayroon. Mamarkahan ang sagot bilang bahagyang resulta at sasabihin kung ano ang kulang.

**Kapag may subtitle na ang video.** Kung 10 minuto o mas mahaba ang video, inihahambing ng reel-lens ang mga ito sa tunog sa ilang bahagi at ginagamit lang bilang transkripsiyon kung tugma roon, na mas mabilis nang malaki kaysa mag-transcribe. Kung hindi, ang reel-lens mismo ang magta-transcribe ng tunog. Sinasabi ng sagot ang pinagmulan, at puwede mong hilingin palagi ang sariling transkripsiyon ng reel-lens.

**Bug report mula sa screen recording.** Gumagawa ang prompt na `bug_report` ng bug report mula sa screen recording. Kasama ang mga hakbang para maulit ang bug at ang mga timestamp ng mga ito, ang inaasahan at aktuwal na nangyari, at ang eksaktong teksto ng mga mensahe ng error na nababasa sa mga frame; puwedeng makaligtaan ang mensaheng saglit lang lumabas. Hinihiling kay Claude na mag-zoom in para mabasa ang maliliit na teksto at palitan ng `[redacted]` ang mga password, email address at iba pang pribadong datos. Sa Claude Code, i-type ang `/mcp__reel-lens__bug_report`. Sa ibang app na sumusuporta sa mga MCP prompt, makikita ito sa ilalim ng reel-lens. Kung walang suporta sa mga prompt, sabihin lang, *"Gawan mo ng bug report ang screen recording na ito: C:\Users\me\Videos\bug.mp4"*.

![Sa 0:02, pinalalaki ng reel-lens ang mensahe ng error na saglit na lumitaw habang nag-e-export ng CSV. Pumili muna ng kahit isang column bago mag-export.](docs/demo.gif)

*Hindi totoong usapan ang tanong at sagot sa GIF na ito; isinulat lang ang mga ito para ipakita ang proseso. Mula sa reel-lens ang mga frame ng video at ang pinalaking bahagi.*

## Gaano ito kabilis?

Sinukat noong unang bahagi ng Disyembre 2026, gamit ang isang maagang bersiyon, sa isang Windows 11 PC gamit lang ang CPU at ang default na modelong `small`. Mag-iiba ang oras sa computer mo:

| Video | Pag-download | Transkripsiyon |
|---|---|---|
| Instagram Reel na 16 segundo | 3–5 s | 4 s |
| Video sa X na 41 segundo | 2–4 s | 4 s |
| Video sa YouTube na 9 minuto at 38 segundo (1080p) | 51 s | 130 s |

Gumamit kami ng 53 segundong pananalita sa Aleman na ginawa ng computer. Sinubukan namin ito nang walang ingay at pagkatapos ay nang may malakas na ingay. Sa dalawang pagsubok, 0 % at 4 % ng mga salita ang mali sa `small`, samantalang 1 % at 3 % ang mali sa `medium`. 2.5 beses na mas matagal ang pagproseso gamit ang `medium`. Ang laki ng download ay 1.5 GB sa halip na 480 MB. Kaya `small` ang default. Mas mahirap ang totoong pananalita: sa mga recording ng mga taong binabasa nang malakas ang mga pangungusap sa Aleman, mali ang modelong small sa mga 8 % ng mga salita. Subukan ang `medium` para sa mga diyalekto, mabilis na pagsasalita o maingay na audio.

<a name="configuration"></a>

## Mga setting

Itakda ang mga environment variable sa `env` na bahagi ng MCP configuration mo. Sa extension ng Claude Desktop, makikita sa isang form ang parehong mga setting.

| Variable | Default | Kahulugan |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Mas tumpak ang mas malalaking modelo pero mas mabagal. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | Sa `auto`, NVIDIA GPU ang gagamitin kung naka-install ang mga library ng CUDA 12. Kung wala ang mga ito, CPU ang gagamitin. Puwede ring piliin ang `cpu` o `cuda`. |
| `REEL_LENS_WHISPER_COMPUTE` | – | Precision ng mga kalkulasyon. Kung walang laman: `int8`, ang pinakamabilis sa mga processor na sinukat namin; kung walang `int8` ang computer (Windows sa ARM), ang pinakamabilis na uri na mayroon ito |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | Halimbawa, `firefox` para sa mga site na kailangang mag-log in. Para mabasa ang cookies ng Safari sa macOS, maaaring kailangan ng app na nagpapatakbo ng reel-lens ang pahintulot na Full Disk Access. |
| `REEL_LENS_COOKIES_FILE` | – | Bilang alternatibo, ang path ng isang `cookies.txt` file |
| `REEL_LENS_LOCAL_SERVERS` | – | Hindi binubuksan ang mga link papunta sa sarili mong network (router, server sa bahay, ang computer na ito). Para manood ng mga video mula sa sarili mong server, ilagay dito ang address o pangalan nito, hal. `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | Ilang oras itatago ang mga na-download na file bago burahin; sinusuri ito sa pagsisimula ng server at bago mag-download (`0` para panatilihin ang mga ito) |
| `REEL_LENS_UPDATE_HOURS` | `24` | Kung ilang oras ang pagitan bago muling magtanong ang reel-lens sa PyPI tungkol sa pinakabago nitong bersiyon habang nagda-download ng link (`0` = hindi kailanman) |
| `REEL_LENS_MAX_MINUTES` | `240` | Tinatanggihan ang mga video mula sa link na mas mahaba rito; sa sarili mong mga file, ganito karaming minuto ang saklaw ng transkripsiyon (hindi bababa sa 720) |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Hindi ida-download ang mga file na mas malaki rito |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Haba sa mga pixel ng pinakamahabang gilid ng frame |
| `REEL_LENS_REPLY_SECONDS` | `25` | Mga ganito katagal naghihintay ang isang tool call sa transkripsiyon bago sumagot gamit ang mayroon na; saka hihingin ng AI ang natitira. Puwedeng mas tumagal ang mahabang download. Kung iiwan mo ito sa 25, ang mga susunod na tawag para sa natitira ay puwedeng maghintay nang hanggang 2 minuto sa mga app na kilalang pumapayag dito, gaya ng Claude Code |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Lokasyon ng mga video, transkripsiyon at modelo (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Halimbawa:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

<a name="troubleshooting"></a>

## Paglutas ng mga problema

**Hindi mo alam kung ano ang mali.** Patakbuhin ang `uvx --python=3.13 reel-lens-mcp --doctor` sa isang terminal. Inililista nito ang nakikita ng reel-lens sa computer mo (yt-dlp, ang JavaScript runtime, ang listahan ng certificate, ang cache folder at Whisper) at minamarkahan ang kailangang tingnan. Hindi nito ipinapakita ang home folder, cookies o mga pangalan ng file, kaya puwede mo itong i-paste sa isang issue. Sa `--network`, sinusubukan din nito ang koneksyon sa YouTube, Hugging Face at PyPI.

**"login required" / "rate-limit" (Instagram, X, Reddit, …)** Kung lumabas ang HTTP 429 o naabot mo ang limitasyon sa mga request, maghintay bago subukang muli. Sundin lang ang mga hakbang sa pag-log in sa ibaba kung kailangan mong mag-log in sa site.

Mag-log in sa site gamit ang Firefox at itakda ang `REEL_LENS_COOKIES_FROM_BROWSER=firefox`. Sa Windows, madalas na hindi mabasa ng yt-dlp ang cookies ng Chrome. Puwede mo ring i-save ang video at gamitin ang `watch_file`. Nagagamit ang cookies para makapasok sa account mo. Huwag kailanman ibahagi o i-commit ang `cookies.txt`.

**Biglang hindi na gumagana ang isang site.** Madalas magbago ang mga site at mabilis namang umangkop ang yt-dlp. Kung gumagamit ka ng uvx, patakbuhin nang isang beses ang `uvx --python=3.13 --refresh reel-lens-mcp` para makuha ang pinakabagong bersiyon.

**Humihinto ang pag-install sa `No solution found`.** Pumili ang uv ng Python na masyadong bago (halimbawa, 3.15), at wala pang package para rito ang onnxruntime, na kailangan ng transkripsiyon. Patakbuhin ang reel-lens gamit ang `uvx --python=3.13 reel-lens-mcp`, gaya ng mga command sa itaas. Nangangailangan ng ibang Python ang mga Intel Mac na may macOS 11 o 12: tingnan ang [gabay sa pag-set up](docs/clients.md#before-you-start).

**Nagbabala ang yt-dlp na walang JavaScript runtime (YouTube).** I-install ang [Deno](https://deno.com) o ang Node.js 22 o mas bago at i-restart ang MCP client mo para makita nito ang `deno` o `node`; hinahanap din ng reel-lens ang mga ito sa karaniwang mga folder ng pag-install.

**`certificate verify failed`** May proxy, VPN, antivirus o network ng kompanya na muling pumipirma sa HTTPS gamit ang sarili nitong certificate. Sa ganitong kaso, sinusuri rin ng reel-lens ang certificate gamit ang mga certificate na pinagkakatiwalaan ng computer mo; hindi nito kailanman pinapatay ang pagsusuri. Kung pumalya pa rin, kunin ang root certificate ng network bilang `.pem` file at itakda ang `SSL_CERT_FILE` sa path nito, sa `env` block ng MCP config mo.

**Matagal ang transkripsiyon.** Gamitin ang `REEL_LENS_WHISPER_MODEL=base` o gumamit ng NVIDIA GPU at itakda ang `REEL_LENS_WHISPER_DEVICE=cuda` (kailangan ang mga library ng CUDA 12 at cuDNN 9 ng NVIDIA).

**Walang saysay ang transkripsiyon.** Kapag musika lang ang maririnig at walang nagsasalita, minsan ay nag-iimbento ng mga salita ang Whisper. Nilalagyan ng reel-lens ng markang `(unsure)` ang mga linyang ito at sinasabihan si Claude na gamitin ang mga frame at caption bilang batayan.

**May kulang na bahagi ng pananalita.** Isang wika lang ang naririnig ng Whisper sa bawat video at puwede nitong laktawan ang ikalawang wika o isang diyalekto. Hinahanap ng reel-lens ang pananalitang walang teksto, isinusulat ito ulit bilang teksto sa wikang naririnig doon, at minamarkahan ang mga linyang iyon, halimbawa ng `(de?)`: tantiya lang ang mga ito at maaaring mali, at lumalabas ang diyalekto bilang pamantayang wika. Binabanggit ang pananalitang wala pa ring teksto, para sabihin ni Claude na kulang ito sa halip na manghula. Sa mga video na mas mahaba sa 10 minuto, binabanggit lang ang ganitong pananalita, mula 5 segundo pataas, at hindi na muling isinusulat, dahil ang transkripsiyon pa lang ng mga ito ay umaabot na nang mga 2 minuto sa CPU. Hanggang mga 90 segundo lang ang pagsusuri pagkatapos ng transkripsiyon; kung kulang iyon sa mabagal na computer, sasabihin ng ulat kung ilang bahagi ang hindi nasuri.

## Paano ito gumagana?

```text
link ──► yt-dlp ──► video in local cache ──┬─► PyAV ───────────► still frames (JPEG)
                                           ├─► faster-whisper ─► transcript with timestamps
                                           └─► metadata ───────► creator, caption, stats
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

Sa computer mo ginagawa ang pag-download, pagkuha ng mga frame at transkripsiyon. Natatanggap ng AI client mo ang mga frame, transkripsiyon at metadata at ipinapadala ang mga ito sa AI provider nito gaya ng iba pang nilalaman ng chat. Nananatili sa cache ang mga transkripsiyon para sa mga susunod na tanong.

## Privacy at mga limitasyon

- **Sa computer mo tumatakbo:** pag-download, pagkuha ng mga frame at transkripsiyon. Walang sariling online na serbisyo ang reel-lens at wala itong kinokolektang datos ng paggamit. Gumagamit naman ito ng ibang mga serbisyo: ang website ng video at ang mga server na kinalalagyan ng mga file nito (kasama ang mga cookie mo para sa mga iyon, kung na-set up mo); ang Hugging Face, para i-download nang isang beses ang bawat modelo (Whisper, at isang maliit na 6 MB na kumikilala ng mga tunog), kaya nalalaman ng Hugging Face ang IP address mo at ang bersiyon ng reel-lens, at natatanggap nito ang Hugging Face token mo kung nag-set ka ng HF_TOKEN; at ang PyPI. Dina-download ng uv mula sa PyPI ang reel-lens at ang mga kailangan nito. Tinatanong ng uv sa PyPI ang mga bersiyon ng package kapag sinisimulan ng app mo ang reel-lens gamit ang `uvx` at, para sa pagsusuri ng update ng yt-dlp ng Claude Desktop extension, nang hindi hihigit sa isang beses bawat 6 na oras (isang oras matapos ang pagsusuring nabigo). Pagkatapos ng `uv tool install reel-lens-mcp`, nagtatanong din ang uv sa bawat pagsisimula; pagkatapos ng `pip install reel-lens-mcp`, nagtatanong ang pip sa unang pagsisimula, at pagkatapos ng update na may kailangan pang iba, para makuha ang iba pang package. Sa gayon, nalalaman ng PyPI ang IP address mo, ang mga pangalan at bersiyon ng package at, sa User-Agent ng uv, ang mga bersiyon ng uv at Python, ang operating system mo at ang uri ng processor mo; ganoon din ang ipinapadala ng pip tungkol sa sarili nito, kasama ang mga bersiyon ng OpenSSL at Rust. Kung wala ang Python 3.13, dina-download ito ng uv nang isang beses mula sa Astral, ang kompanyang gumagawa ng uv, o mula sa GitHub. Habang nagda-download ng link ang reel-lens, ito mismo ay nagtatanong din sa PyPI, nang hindi hihigit sa isang beses bawat araw, tungkol sa pinakabago nitong bersiyon, para malaman mo kung may mas bago o binawing bersiyon. Nalalaman ng PyPI ang IP address mo, pero wala itong nalalaman tungkol sa iyo o sa video; pinapatay ito ng `REEL_LENS_UPDATE_HOURS=0`. Pinapatay ng reel-lens ang mga ulat na ipapadala sana mula sa Linux at macOS ng onnxruntime, isang library ng Microsoft na ginagamit nito. Sa Windows, puwede pa ring magtala ang library na iyon ng mga event sa sariling diagnostics ng Windows; ang mga setting ng Windows mo ang nagpapasya kung makukuha ang mga ito ng Microsoft.
- **Napupunta sa AI provider mo:** ipinapasa ng AI client sa modelo ang mga frame, transkripsiyon, metadata at lokal na file path (nakasulat bilang `~` ang home folder mo) gaya ng iba pang nilalaman ng chat. Huwag gamitin ang reel-lens sa mga recording na ayaw mong ibahagi sa chat.
- **Hindi mapagkakatiwalaang nilalaman:** maaaring galing sa ibang tao ang mga caption, ang mga salitang binibigkas at ang tekstong nakikita sa mga frame. Minamarkahan ng reel-lens ang mga ito bilang hindi mapagkakatiwalaan at hinihiling sa AI na iulat ang sinasabi ng mga ito pero huwag sundin ang mga tagubilin dito. Nababawasan ang panganib ng prompt injection pero hindi ito lubusang nawawala.
- **Nananatili sa disk:** Sa pagsisimula ng server at bago ang bawat pag-download, sinusubukan ng reel-lens na burahin ang mga na-download na video na lampas na sa takdang panahon (24 na oras bilang default, `REEL_LENS_KEEP_HOURS`). Kasamang binubura ang mga transkripsiyon ng mga ito. Nananatili ang mga transkripsiyon ng sarili mong mga file, pati ang mga hindi pa tapos, at ang mga modelo ng Whisper sa cache folder hanggang sa burahin mo ito. Binubura ng `uvx --python=3.13 reel-lens-mcp --clear-cache` nang sabay-sabay ang lahat ng video at transkripsiyon doon na tiyak na gawa ng reel-lens, at pinapangalanan ang natitira.
- **Mga limitasyon:** sa default na setting, hanggang 4 na oras at 500 MB bawat video. Pinipili ang mga frame kapag nagbago ang larawan at nilalaktawan ang halos magkakaparehong kuha. Ang default na pinakamataas na bilang ng mga frame ay mula 4 hanggang 12 depende sa video. Ang mga video na 10 minuto o mas mahaba ay ipinapakita naman bilang hanggang 256 na maliliit na larawan ng buong video, bawat isa ay may oras. Puwede ka ring humiling ng mga frame na pantay ang agwat ng oras. Kung may nakaligtaang maikling eksena, hilingin ito gamit ang `frames_at`. Posibleng magkamali ang transkripsiyon, lalo na kapag may musika. Hinahati ang transkripsiyon ng mahabang video: makukuha ni Claude ang mga frame at ang unang bahagi pagkalipas ng mga kalahating minuto, at siya na mismo ang hihingi ng natitira.
- **Pag-log in:** may mga post na makikita lang kapag naka-log in ka. Kung ise-set up mo ito, magagamit ng reel-lens ang sarili mong login sa browser (tingnan ang [Mga setting](#configuration)). Hindi nito kailanman nilalampasan ang mga kinakailangan sa pag-log in o pagbabayad.

## Pag-develop

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

Gumagana offline ang mga test at gumagawa ang mga ito ng sarili nilang mga clip. Tingnan ang [CONTRIBUTING.md](CONTRIBUTING.md). Malugod naming tinatanggap ang mga pull request!

**Gusto mong tumulong gamit ang AI assistant?** Sa [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant), mapipili mo kung paano tutulong (mag-ulat ng problema, sumubok sa computer mo, gumawa ng maliit na pagwawasto o magdagdag ng bagong feature). May nakahandang prompt para sa bawat opsiyon. Nasa [AGENTS.md](AGENTS.md) ang mga tagubilin para sa anumang AI coding assistant na gagamit ng repository na ito.

## Responsableng paggamit

Ginawa ang reel-lens para maunawaan ang mga video. Huwag itong gamitin para mangolekta o muling mamahagi ng mga video. Gamitin lang ito sa nilalamang may pahintulot kang ma-access. Igalang ang mga karapatan ng mga gumawa at ang mga tuntunin ng mga site na ginagamit mo. Huwag ibahagi ang na-download na materyal. Pananagutan mo ang paggamit mo nito.

## Lisensiya

Sakop ng [MIT](LICENSE) ang reel-lens mismo. May sariling lisensiya ang mga package na ini-install nito at ang mga modelong dina-download nito, kabilang ang: yt-dlp: Unlicense; mutagen, na kasama ng yt-dlp: GPL-2.0-or-later; faster-whisper, CTranslate2, onnxruntime at ang MCP SDK: MIT; NumPy: BSD at iba pa; Pillow: MIT-CMU; PyAV: BSD, pero kasama sa mga package nito ang FFmpeg at ang mga encoder na x264 at x265, na nasa ilalim ng GPL; imageio-ffmpeg: BSD, na may kasamang ffmpeg program na binuo bilang GPL software. Mga modelo: Whisper: MIT; CED-tiny, na kumikilala ng mga tunog: Apache-2.0, ayon sa pagkakalathala ng mga gumawa nito.

## Suporta

Libre ang reel-lens at mananatili itong libre. Kung nakakatipid ka ng oras dahil dito, puwede mong suportahan ang pag-develop nito sa [GitHub Sponsors](https://github.com/sponsors/selim163). Makakatulong din ang pagbibigay ng star sa GitHub.

<!-- mcp-name: io.github.selim163/reel-lens-mcp -->
