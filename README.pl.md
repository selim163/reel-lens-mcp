![reel-lens: Świecąca soczewka zamienia film w kadry, dźwięk i transkrypcję ze znacznikami czasu. Pokaż Claude'owi dowolny film z TikToka, Instagrama, YouTube, serwisu X lub z pliku lokalnego, bezpłatnie na własnym komputerze.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · **Polski** · [Italiano](README.it.md)

# reel-lens 🎬 — pozwól Claude'owi i innym asystentom AI oglądać filmy

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Wklej link do filmu. Twój asystent AI go obejrzy i weźmie się do pracy.**
Zamień filmy z TikToka, rolki z Instagrama, filmy z YouTube i nagrania ekranu w kod, zgłoszenia błędów, przepisy i notatki. Bezpłatnie i open source, bez kluczy API: pobieranie, wyodrębnianie kadrów i transkrypcja odbywają się na Twoim komputerze.

> To tłumaczenie angielskiego pliku README. W razie rozbieżności obowiązuje [wersja angielska](README.md).

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
You:    Watch this reel and build me exactly the app it shows: https://www.instagram.com/reel/...
Claude: [watch_video] The reel shows a habit tracker with a weekly grid and a streak counter.
        At 0:12 a habit is added, at 0:27 dark mode turns on. Here is the app: ...
```

*Przykład pokazujący, jak to działa, a nie zapis prawdziwego czatu.*

## Co możesz z tym zrobić

- 🛠️ **Zbudować to, co pokazuje film:** wklej prezentację aplikacji lub poradnik programistyczny i poproś *„Obejrzyj to i zbuduj mi taką samą aplikację”.* Claude widzi, co dzieje się na ekranie, i może powiększyć kod.
- 🐞 **Zamienić nagranie ekranu w zgłoszenie błędu:** kroki do odtworzenia problemu ze znacznikami czasu i komunikaty o błędach, które da się odczytać, słowo w słowo.
- 🍳 **Wyciągnąć z rolki to, co przydatne:** przepis z ilościami, plan treningowy, podsumowanie, tłumaczenie albo sprawdzenie faktów.

[Przykładowe prompty do skopiowania (po angielsku)](docs/examples.md)

reel-lens to lokalny serwer [MCP](https://modelcontextprotocol.io), który dostarcza Claude'owi informacji potrzebnych do zrozumienia filmu.

- 📝 **Co słychać:** transkrypcja ze znacznikami czasu, tworzona na Twoim komputerze za pomocą [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **Co widać:** po jednym kadrze z każdej sceny w całym filmie oraz kadry z dowolnie wybranych chwil
- 🏷️ **Kontekst:** autor, opis wpisu, data, liczba wyświetleń i polubień

## Instalacja jednym poleceniem

Jeśli masz na komputerze [uv](https://docs.astral.sh/uv/getting-started/installation/), to polecenie doda reel-lens do Claude Code:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop (również wymaga uv): pobierz [rozszerzenie](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) i kliknij je dwukrotnie ([szczegóły](#quick-start)). Nie działa na Makach z procesorem Intel: zobacz, [na których komputerach działa](docs/clients.md#which-computers-work).

Aplikacja ChatGPT na komputer (również wymaga uv): wykonaj to polecenie, uruchom ponownie aplikację i dodaj reel-lens przyciskiem z plusem w Plugins → Personal:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

Potem reel-lens powinien działać w czatach Codex oraz, przy płatnym planie ChatGPT, w czatach Work uruchomionych na Twoim komputerze. Nie przetestowaliśmy jeszcze tego polecenia w aplikacji ([szczegóły po angielsku](docs/clients.md#chatgpt-desktop-app-and-codex)).

Cursor, teraz pod nazwą Grok Build (również wymaga uv): kliknij przycisk, a potem potwierdź instalację w Cursorze ([szczegóły po angielsku](docs/clients.md#cursor)).

[![Zainstaluj w Cursorze](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

Dla VS Code nie ma tu przycisku: jego link instalacyjny nie potrafi ustawić dłuższego limitu czasu na wywołanie narzędzia, a takiego limitu reel-lens potrzebuje w Copilocie. Skorzystaj więc z [kroków dla Copilota](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (po angielsku). Inne aplikacje skonfigurujesz według [instrukcji konfiguracji](docs/clients.md) (po angielsku).

## Z czym działa

**Przetestowaliśmy** 4 grudnia 2026 r., z wczesną wersją (Windows 11), TikToka, rolki na Instagramie, YouTube i X. W każdym serwisie sprawdziliśmy pobieranie, wyodrębnianie kadrów i transkrypcję. Serwisy często się zmieniają, więc dziś link może nie zadziałać.

**Obsługiwane przez yt-dlp, ale przez nas nieprzetestowane:** Facebook, Reddit, Vimeo, klipy z Twitcha, Bilibili i [wszystkie pozostałe serwisy obsługiwane przez yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Niektóre wpisy są widoczne dopiero po zalogowaniu. W naszym teście dotyczyło to jednego filmu z Reddita. Zobacz [Rozwiązywanie problemów](#troubleshooting).

Możesz też korzystać z plików wideo i dźwiękowych na komputerze (mp4, mov, mkv, webm, avi, ts, wmv, gif, mp3, m4a, ogg, opus, wav, flac i innych).

**Aplikacje AI:** przetestowano w Claude Code i Claude Desktop (Windows 11). Aplikacje, które potrafią uruchomić lokalny serwer MCP (stdio), potrafią uruchomić reel-lens. Aby korzystać z kadrów, aplikacja musi też przekazywać obrazy modelowi, który potrafi je zobaczyć. [Instrukcja konfiguracji](docs/clients.md) (po angielsku) opisuje około 30 aplikacji, w tym aplikację ChatGPT na komputer (Codex), Cursor, GitHub Copilot w VS Code, Gemini CLI, Windsurf, Zed i LM Studio. W już połączonym czacie aplikacji Codex na komputerze z systemem Windows odczytaliśmy komunikat o błędzie widoczny w lokalnym nagraniu w chwili 0:02. Fragment obrazu uzyskaliśmy za pomocą `frames_at`. Pozostałe konfiguracje opierają się na dokumentacji producentów i pozostają nieprzetestowane.

<a name="quick-start"></a>

## Szybki start

Potrzebujesz [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`, Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`). ffmpeg jest dołączony do reel-lens.

Na Macu z procesorem Apple potrzebujesz macOS 14 lub nowszego. Na Macu z procesorem Intel najpierw uruchom `xcode-select --install` i `brew install openssl@3 rust`: uv buduje tam jeden pakiet (cryptography) ze źródeł, co przy pierwszym uruchomieniu trwa kilka minut. Nasze testy automatyczne uruchamiają reel-lens na macOS i pobierają kadry; transkrypcje oraz Claude Desktop na Macu nie są jeszcze przetestowane.

Do obsługi YouTube możesz dodatkowo zainstalować [Deno](https://deno.com) (Windows: `winget install DenoLand.Deno`, macOS: `brew install deno`) albo Node.js 22 lub nowszy. yt-dlp używa go do rozwiązywania zadań JavaScript stawianych przez YouTube. Bez Deno i Node.js YouTube nadal działa, ale dostępnych jest mniej formatów wideo. Zespół yt-dlp spodziewa się dalszych ograniczeń. Inne serwisy nie wymagają ani Deno, ani Node.js.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Rozszerzenie do Claude Desktop** — najpierw zainstaluj uv (patrz wyżej). Claude Desktop używa go do uruchamiania reel-lens. Następnie pobierz [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) i kliknij plik dwukrotnie lub przeciągnij go do okna Claude Desktop. Możesz też wybrać Settings → Desktop app → Manage obok Extensions → Advanced settings → Install Extension…; w starszych wersjach Settings → Extensions. Claude Desktop wyświetli reel-lens wraz z ikoną i poprosi o zgodę na instalację. Ustawienia z sekcji [Konfiguracja](#configuration) pojawią się w formularzu. Rozszerzenie samo dba o aktualność yt-dlp: najwyżej co 6 godzin (godzinę po nieudanym sprawdzeniu) pyta w tle PyPI o nowszą wersję yt-dlp, opublikowaną co najmniej dzień wcześniej, i przechodzi na nią przy następnym uruchomieniu Claude Desktop. Wybierz albo rozszerzenie, albo opisany poniżej plik konfiguracyjny. Jeśli użyjesz obu, każde narzędzie pojawi się dwukrotnie. Rozszerzenie nie działa na Makach z procesorem Intel: instaluje najnowsze pakiety rozpoznawania mowy, a te nie mają gotowych wersji dla tych komputerów (ustaliliśmy to, rozwiązując zależności pakietów; nie testowaliśmy tego na Macu z procesorem Intel). Tam użyj pliku konfiguracyjnego, jak opisano w sekcji [na których komputerach działa](docs/clients.md#which-computers-work).

**Claude Desktop z plikiem konfiguracyjnym** — dodaj poniższą konfigurację do pliku `claude_desktop_config.json` (Settings → Developer → Edit Config; jeśli nie masz karty Developer, instrukcja konfiguracji podaje, gdzie jest ten plik) i uruchom ponownie Claude Desktop.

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

Jeśli Claude Desktop nie znajduje `uvx`, podaj pełną ścieżkę (Windows: `C:\\Users\\<you>\\.local\\bin\\uvx.exe`).

Ten sam JSON działa w Cursorze, Windsurfie i wielu innych klientach MCP. GitHub Copilot w VS Code potrzebuje innego pliku i dłuższego limitu czasu na wywołanie narzędzia: zobacz [instrukcję konfiguracji](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (po angielsku). Pierwsze uruchomienie trwa około minuty, ponieważ uv instaluje wszystkie potrzebne składniki. Przy pierwszej transkrypcji pobierany jest jednorazowo model Whisper (`small` zajmuje około 480 MB). Jeśli połączenie się zawiesi, pobieranie zostanie wznowione od miejsca przerwania.

> reel-lens to lokalny serwer (stdio): działa na Twoim komputerze, uruchamiany tam przez aplikację komputerową lub narzędzie wiersza poleceń. Aplikacja mobilna Claude i claude.ai w przeglądarce nie mogą same go uruchomić i nie próbowaliśmy korzystać z niego z ich poziomu.

## Instalacja z pomocą asystenta AI

Wolisz nie wpisywać poleceń ręcznie? Wklej poniższy prompt do Claude Code lub innego agenta programistycznego. Agent sprawdzi uv, skonfiguruje reel-lens, poprosi o zgodę przed wprowadzeniem zmian wykraczających poza konfigurację, a na koniec poinformuje, czy wszystko działa.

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

## Narzędzia

| Narzędzie | Działanie |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | Pobiera film z podanego linku i zwraca metadane, opis, transkrypcję i kadry; `number` wybiera inny film, gdy link prowadzi do kilku |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | Robi to samo dla pliku wideo lub dźwiękowego na komputerze, np. nagrania ekranu lub wiadomości głosowej; `transcript_from` zwraca resztę długiej transkrypcji |
| `frames_at(path, seconds?, crop?, between?)` | Zwraca kadry z dokładnie wskazanych chwil. Parametr `crop` powiększa fragment obrazu, np. mały komunikat o błędzie. Parametr `between` pokazuje cały wybrany fragment jako maksymalnie 64 małe obrazki na jednym arkuszu, aby znaleźć chwilę, której czasu nie znasz |

Przykładowe prompty:

- *"Obejrzyj tę rolkę i zbuduj dla mnie dokładnie taką aplikację, jaką w niej pokazano."*
- *"Streść ten film z TikToka i wymień wszystkie pokazane produkty."*
- *"Czy stwierdzenie z tej rolki jest prawdziwe? Sprawdź transkrypcję."*
- *"Przetłumacz na angielski to, co powiedziano w tym filmie."*
- *"Spisz przepis z tego Shorta i podaj ilości składników."*
- *"Pokaż jeszcze raz kadr z 0:42. Co jest napisane na ekranie?"*

**Szybki podgląd bez transkrypcji.** W przypadku nagrań ekranu lub klipów bez mowy poproś o kilka kadrów bez transkrypcji, np. *„Obejrzyj C:\Videos\bug.mp4 w 6 kadrach, bez transkrypcji”.* Odpowiedź otrzymasz w kilka sekund, bo Whisper się nie uruchamia.

**Tylko słowa.** W przypadku wykładów, podcastów i wywiadów poproś o transkrypcję bez kadrów. reel-lens pobiera wtedy sam dźwięk, jeśli strona udostępnia go osobno.

**Gdy serwis nie udostępnia części materiału.** Jeśli dotrze tylko dźwięk albo tylko obraz, reel-lens pracuje z tą częścią i dodaje napisy lub małe obrazy podglądu ze strony, o ile są dostępne. Odpowiedź jest wtedy oznaczona jako wynik częściowy i podaje, czego brakuje.

**Gdy film ma już napisy.** W filmach trwających co najmniej 10 minut reel-lens porównuje je w kilku miejscach z dźwiękiem i używa ich jako transkrypcji tylko wtedy, gdy tam pasują, co trwa znacznie krócej niż transkrypcja. W przeciwnym razie sam transkrybuje dźwięk. Odpowiedź podaje źródło, a o własną transkrypcję reel-lens możesz zawsze poprosić.

**Zgłoszenie błędu na podstawie nagrania ekranu.** Prompt `bug_report` tworzy zgłoszenie zawierające kroki potrzebne do odtworzenia błędu wraz ze znacznikami czasu, oczekiwane i rzeczywiste zachowanie oraz dokładną treść komunikatów o błędach, które da się odczytać z kadrów; taki, który pojawia się tylko na chwilę, może zostać pominięty. Claude otrzymuje polecenie powiększenia drobnego tekstu oraz zastąpienia haseł, adresów e-mail i innych prywatnych danych znacznikiem `[redacted]`. W Claude Code wpisz `/mcp__reel-lens__bug_report`. W innych aplikacjach obsługujących prompty MCP znajdziesz go w sekcji reel-lens. Jeśli aplikacja nie obsługuje promptów, po prostu poproś: *„Przygotuj zgłoszenie błędu na podstawie tego nagrania ekranu: C:\Users\me\Videos\bug.mp4”*.

![W chwili 0:02 reel-lens powiększa komunikat o błędzie, który na chwilę pojawia się podczas eksportu do CSV. Przed eksportem trzeba wybrać co najmniej jedną kolumnę.](docs/demo.gif)

*Pytanie i odpowiedź w tej animacji przygotowano na potrzeby demonstracji. Klatki nagrania i powiększony fragment pochodzą z reel-lens.*

## Jak szybko to działa?

Pomiary wykonano na początku grudnia 2026 r. z wczesną wersją na jednym komputerze z Windows 11, wyłącznie na CPU, z domyślnym modelem `small`. U Ciebie czasy będą inne:

| Film | Pobieranie | Transkrypcja |
|---|---|---|
| Rolka z Instagrama, 16 s | 3–5 s | 4 s |
| Film z serwisu X, 41 s | 2–4 s | 4 s |
| Film z YouTube, 9 min 38 s (1080p) | 51 s | 130 s |

W teście użyliśmy 53 s syntetycznej mowy w języku niemieckim, najpierw bez zakłóceń, a następnie z głośnym szumem. Model `small` błędnie rozpoznał odpowiednio 0% i 4% słów, a `medium` 1% i 3%. Przetwarzanie z użyciem modelu `medium` trwało 2,5 raza dłużej niż w przypadku mniejszego modelu. Do pobrania jest 1,5 GB zamiast 480 MB. Dlatego domyślnie używamy `small`. Prawdziwa mowa jest trudniejsza: na nagraniach osób czytających na głos niemieckie zdania model small błędnie rozpoznał około 8% słów. W przypadku dialektów, szybkiej mowy lub zaszumionych nagrań wypróbuj `medium`.

<a name="configuration"></a>

## Konfiguracja

Ustaw zmienne środowiskowe w bloku `env` konfiguracji MCP. W rozszerzeniu do Claude Desktop te same ustawienia są dostępne w formularzu.

| Zmienna | Wartość domyślna | Znaczenie |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Większe modele są dokładniejsze, ale wolniejsze. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | Przy ustawieniu `auto` program używa karty NVIDIA, jeśli zainstalowano biblioteki CUDA 12. W przeciwnym razie używa CPU. Możesz też ustawić `cpu` lub `cuda`. |
| `REEL_LENS_WHISPER_COMPUTE` | – | Precyzja obliczeń. Puste: `int8`, najszybszy typ na zmierzonych przez nas procesorach; jeśli komputer nie ma `int8` (Windows na ARM), najszybszy typ, jaki ma |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | Np. `firefox` dla serwisów wymagających logowania. Aby odczytać pliki cookie Safari w systemie macOS, aplikacja uruchamiająca reel-lens może potrzebować pełnego dostępu do dysku. |
| `REEL_LENS_COOKIES_FILE` | – | Zamiast tego możesz podać ścieżkę do pliku `cookies.txt` |
| `REEL_LENS_LOCAL_SERVERS` | – | Linki do Twojej własnej sieci (router, serwer domowy, ten komputer) nie są otwierane. Aby oglądać filmy z własnego serwera, wpisz tutaj jego adres lub nazwę, np. `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | Po ilu godzinach pobrane pliki są usuwane. Serwer sprawdza to przy uruchamianiu i przed każdym pobraniem (`0` zachowuje je bezterminowo) |
| `REEL_LENS_UPDATE_HOURS` | `24` | Co ile godzin reel-lens może podczas pobierania linku pytać PyPI o swoją najnowszą wersję (`0` = nigdy) |
| `REEL_LENS_MAX_MINUTES` | `240` | Dłuższe filmy z linków są odrzucane; w przypadku własnych plików transkrypcja obejmuje tyle minut (co najmniej 720) |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Większe pliki nie są pobierane |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Długość dłuższego boku kadru w pikselach |
| `REEL_LENS_REPLY_SECONDS` | `25` | Mniej więcej tyle wywołanie czeka na transkrypcję, zanim odpowie tym, co ma; o resztę AI prosi później. Długie pobieranie może zająć więcej czasu. Jeśli zostawisz 25, kolejne wywołania po resztę mogą czekać do 2 minut w aplikacjach, o których wiadomo, że na to pozwalają, takich jak Claude Code |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Miejsce przechowywania filmów, transkrypcji i modeli (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Przykład:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

<a name="troubleshooting"></a>

## Rozwiązywanie problemów

**Nie wiesz, co jest nie tak.** Uruchom `uvx --python=3.13 reel-lens-mcp --doctor` w terminalu. Polecenie pokazuje, co reel-lens znajduje na komputerze (yt-dlp, środowisko JavaScript, listę certyfikatów, folder pamięci podręcznej i Whisper), i oznacza to, co wymaga uwagi. Nie pokazuje folderu domowego, plików cookie ani nazw plików, więc wynik możesz wkleić do zgłoszenia (issue). Z `--network` sprawdza też połączenie z YouTube, Hugging Face i PyPI.

**"login required" / "rate-limit" (Instagram, X, Reddit, …)** Jeśli pojawi się błąd HTTP 429 lub przekroczysz limit żądań, odczekaj chwilę przed kolejną próbą. Wykonaj poniższe kroki tylko wtedy, gdy serwis wymaga zalogowania.

Zaloguj się w serwisie w Firefoksie i ustaw `REEL_LENS_COOKIES_FROM_BROWSER=firefox`. W systemie Windows yt-dlp często nie może odczytać plików cookie Chrome. Możesz też samodzielnie zapisać film i użyć `watch_file`. Pliki cookie umożliwiają dostęp do konta. Nigdy nie udostępniaj pliku `cookies.txt` ani nie dodawaj go do commitu.

**Serwis nagle przestał działać.** Serwisy często się zmieniają, a yt-dlp szybko się do nich dostosowuje. Jeśli używasz uvx, uruchom raz `uvx --python=3.13 --refresh reel-lens-mcp`, aby pobrać najnowszą wersję.

**Instalacja kończy się komunikatem `No solution found`.** uv wybrał zbyt nowego Pythona (np. 3.15), a onnxruntime, potrzebny do transkrypcji, nie ma jeszcze dla niego pakietów. Uruchom reel-lens poleceniem `uvx --python=3.13 reel-lens-mcp`, tak jak w poleceniach powyżej. Maki z procesorem Intel z macOS 11 lub 12 potrzebują innej wersji Pythona: zobacz [instrukcję konfiguracji](docs/clients.md#before-you-start).

**yt-dlp ostrzega o braku środowiska uruchomieniowego JavaScript (YouTube).** Zainstaluj [Deno](https://deno.com) albo Node.js 22 lub nowszy i uruchom ponownie klienta MCP, aby mógł znaleźć `deno` lub `node`; reel-lens szuka ich też w typowych folderach instalacji.

**`certificate verify failed`** Serwer proxy, VPN, program antywirusowy lub sieć firmowa ponownie podpisuje HTTPS własnym certyfikatem. reel-lens sprawdza wtedy certyfikat także względem certyfikatów, którym ufa komputer; nigdy nie wyłącza tej kontroli. Jeśli i to zawiedzie, zdobądź certyfikat główny sieci jako plik `.pem` i ustaw `SSL_CERT_FILE` na jego ścieżkę, w bloku `env` konfiguracji MCP.

**Transkrypcja trwa długo.** Ustaw `REEL_LENS_WHISPER_MODEL=base` lub użyj karty NVIDIA z ustawieniem `REEL_LENS_WHISPER_DEVICE=cuda` (wymaga bibliotek CUDA 12 i cuDNN 9 firmy NVIDIA).

**Transkrypcja nie ma sensu.** Gdy słychać tylko muzykę, Whisper czasami wymyśla słowa. reel-lens oznacza takie wiersze jako `(unsure)` i prosi Claude'a, by opierał się na kadrach i opisie wpisu.

**Brakuje części wypowiedzi.** Whisper słyszy jeden język na film i może pominąć drugi język albo dialekt. reel-lens znajduje mowę bez tekstu, transkrybuje ją ponownie w języku, który tam słyszy, i oznacza te wiersze, na przykład `(de?)`: są przybliżone i mogą być błędne, a dialekt wychodzi jako język standardowy. Mowa, która nadal nie ma tekstu, zostaje odnotowana w raporcie, żeby Claude powiedział, że jej brakuje, zamiast zgadywać. W filmach dłuższych niż 10 minut taka mowa jest tylko odnotowywana, o ile trwa co najmniej 5 sekund, i nie jest ponownie transkrybowana, bo na procesorze sama transkrypcja trwa już około 2 minut. Sprawdzanie trwa po transkrypcji najwyżej około 90 sekund; jeśli na wolnym komputerze to nie wystarczy, raport podaje, ilu miejsc nie sprawdzono.

## Jak to działa?

```text
link ──► yt-dlp ──► video in local cache ──┬─► PyAV ───────────► still frames (JPEG)
                                           ├─► faster-whisper ─► transcript with timestamps
                                           └─► metadata ───────► creator, caption, stats
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

Pobieranie, wyodrębnianie kadrów i transkrypcja odbywają się na Twoim komputerze. Klient AI otrzymuje kadry, transkrypcję i metadane, po czym wysyła je do dostawcy AI tak jak pozostałą treść rozmowy. Transkrypcje pozostają w pamięci podręcznej na potrzeby kolejnych pytań.

## Prywatność i ograniczenia

- **Działa na Twoim komputerze:** pobieranie, wyodrębnianie kadrów i transkrypcja. reel-lens nie ma własnej usługi internetowej i nie zbiera danych o użytkowaniu. Korzysta jednak z innych usług: ze strony z filmem i serwerów, na których są jego pliki (z Twoimi ciasteczkami dla nich, jeśli je skonfigurujesz); z Hugging Face, żeby raz pobrać każdy model (Whisper i mały, 6 MB, rozpoznający dźwięki), przy czym Hugging Face poznaje Twój adres IP i wersję reel-lens oraz otrzymuje Twój token Hugging Face, jeśli ustawisz HF_TOKEN; oraz z PyPI. uv pobiera z PyPI reel-lens i to, czego on potrzebuje. Pyta PyPI o wersje pakietów, gdy Twoja aplikacja uruchamia reel-lens przez `uvx`, a na potrzeby sprawdzania aktualizacji yt-dlp przez rozszerzenie Claude Desktop najwyżej co 6 godzin (godzinę po nieudanym sprawdzeniu). Po `uv tool install reel-lens-mcp` uv pyta też przy każdym uruchomieniu; po `pip install reel-lens-mcp` pip pyta przy pierwszym uruchomieniu oraz po aktualizacji, która wymaga czegoś więcej, aby pobrać pozostałe pakiety. PyPI poznaje przy tym Twój adres IP, nazwy i wersje pakietów oraz, z nagłówka User-Agent uv, wersje uv i Pythona, Twój system operacyjny i typ procesora; pip wysyła to samo o sobie, a także wersje OpenSSL i Rusta. Jeśli brakuje Pythona 3.13, uv pobiera go raz od Astral, firmy, która tworzy uv, albo z GitHuba. Podczas pobierania linku reel-lens także sam pyta PyPI, najwyżej raz dziennie, o swoją najnowszą wersję, żebyś wiedział o nowszej lub wycofanej. PyPI poznaje przy tym Twój adres IP, ale nic o Tobie ani o filmie; `REEL_LENS_UPDATE_HOURS=0` to wyłącza. reel-lens wyłącza raporty, które onnxruntime, używana przez niego biblioteka Microsoftu, wysyłałaby z systemów Linux i macOS. W systemie Windows ta biblioteka nadal może zapisywać zdarzenia we własnej diagnostyce Windows; to ustawienia Windows decydują, czy Microsoft je otrzyma.
- **Do dostawcy AI:** klient AI przekazuje modelowi kadry, transkrypcję, metadane i lokalną ścieżkę pliku (z folderem domowym zapisanym jako `~`) tak jak pozostałą treść rozmowy. Nie używaj reel-lens do nagrań, których nie chcesz udostępniać na czacie.
- **Niezaufane treści:** opisy, wypowiedzi i tekst widoczny na kadrach mogą pochodzić od innych osób. reel-lens oznacza je jako niezaufane i prosi AI o zrelacjonowanie ich treści bez wykonywania zawartych w nich instrukcji. Zmniejsza to ryzyko ataku typu prompt injection, ale go nie wyklucza.
- **Na dysku:** Przy uruchamianiu serwera i przed każdym pobraniem reel-lens próbuje usunąć pobrane filmy starsze niż ustawiony limit (domyślnie 24 godziny, `REEL_LENS_KEEP_HOURS`). Ich transkrypcje są usuwane razem z nimi. Transkrypcje Twoich własnych plików, także niedokończone, i modele Whisper pozostają w folderze pamięci podręcznej, dopóki go nie usuniesz. `uvx --python=3.13 reel-lens-mcp --clear-cache` usuwa z niego naraz wszystkie filmy i transkrypcje, które na pewno pochodzą z reel-lens, a pozostałe wypisuje.
- **Limity:** domyślnie do 4 godzin i 500 MB na film. Kadry są wybierane przy zmianach obrazu, a niemal identyczne ujęcia są pomijane. Domyślny limit wynosi od 4 do 12 kadrów zależnie od filmu. Filmy trwające co najmniej 10 minut są zamiast tego pokazywane jako maksymalnie 256 małych obrazków z całego filmu, każdy ze swoim czasem. Możesz też poprosić o kadry w równych odstępach czasu. Krótki fragment może zostać pominięty. Poproś o niego za pomocą `frames_at`. Transkrypcje mogą zawierać błędy, zwłaszcza gdy słychać muzykę. Transkrypcja długiego filmu przychodzi w częściach: po około pół minuty Claude dostaje kadry i pierwszą część, a o resztę prosi sam.
- **Logowanie:** niektóre wpisy widać tylko po zalogowaniu. Po odpowiednim skonfigurowaniu reel-lens może użyć Twojej sesji w przeglądarce (zobacz [Konfiguracja](#configuration)). Nigdy nie omija wymogu logowania ani opłat za dostęp.

## Rozwój projektu

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

Testy działają offline i same tworzą klipy testowe. Zobacz [CONTRIBUTING.md](CONTRIBUTING.md). Zachęcamy do przesyłania pull requestów!

**Chcesz pomóc, korzystając z asystenta AI?** W [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) możesz wybrać formę pomocy (zgłoszenie problemu, test na swoim komputerze, drobna poprawka lub nowa funkcja). Dla każdej znajdziesz gotowy prompt. [AGENTS.md](AGENTS.md) zawiera instrukcje dla dowolnego asystenta programistycznego AI pracującego z tym repozytorium.

## Odpowiedzialne korzystanie

reel-lens służy do rozumienia filmów. Nie używaj go do ich gromadzenia ani rozpowszechniania. Korzystaj wyłącznie z treści, do których masz prawo dostępu. Szanuj prawa twórców i regulaminy serwisów. Nie udostępniaj pobranych materiałów. Odpowiadasz za sposób korzystania z narzędzia.

## Licencja

[MIT](LICENSE) obejmuje sam reel-lens. Pakiety, które instaluje, i modele, które pobiera, mają własne licencje, między innymi: yt-dlp: Unlicense; mutagen, dostarczany z yt-dlp: GPL-2.0-or-later; faster-whisper, CTranslate2, onnxruntime i MCP SDK: MIT; NumPy: BSD i inne; Pillow: MIT-CMU; PyAV: BSD, ale jego pakiety zawierają FFmpeg oraz kodery x264 i x265, które są na licencji GPL; imageio-ffmpeg: BSD, z programem ffmpeg zbudowanym jako oprogramowanie GPL. Modele: Whisper: MIT; CED-tiny, który rozpoznaje dźwięki: Apache-2.0, tak jak publikują go jego autorzy.

## Wsparcie

reel-lens jest i pozostanie bezpłatny. Jeśli oszczędza Ci czas, możesz wesprzeć jego rozwój przez [GitHub Sponsors](https://github.com/sponsors/selim163). Pomaga też gwiazdka na GitHubie.

<!-- mcp-name: io.github.selim163/reel-lens-mcp -->
