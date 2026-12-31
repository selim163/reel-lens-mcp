![reel-lens: una lente luminosa trasforma un video in fotogrammi, audio e una trascrizione con riferimenti temporali. Fai vedere a Claude qualsiasi video da TikTok, Instagram, YouTube, X o da un file locale, gratis sul tuo computer.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · **Italiano**

# reel-lens 🎬 — fai vedere i video a Claude e ad altri assistenti IA

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Incolla il link di un video. Il tuo assistente IA lo guarda e si mette al lavoro.**
Trasforma TikTok, Reel di Instagram, video di YouTube e registrazioni dello schermo in codice, segnalazioni di bug, ricette e appunti. Gratuito e open source, senza chiavi API: il download, l'estrazione dei fotogrammi e la trascrizione avvengono sul tuo computer.

> Questa è una traduzione del README in inglese. In caso di discrepanze fa fede la [versione inglese](README.md).

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
You:    Watch this reel and build me exactly the app it shows: https://www.instagram.com/reel/...
Claude: [watch_video] The reel shows a habit tracker with a weekly grid and a streak counter.
        At 0:12 a habit is added, at 0:27 dark mode turns on. Here is the app: ...
```

*Un esempio per mostrare come funziona, non una chat registrata.*

## Cosa puoi farci

- 🛠️ **Realizzare ciò che mostra un video:** incolla la demo di un'app o un tutorial di programmazione e chiedi *"Guarda questo video e creami la stessa app."* Claude vede cosa succede sullo schermo e può ingrandire il codice.
- 🐞 **Trasformare una registrazione dello schermo in una segnalazione di bug:** i passaggi per riprodurre il problema con i riferimenti temporali e i messaggi di errore leggibili, parola per parola.
- 🍳 **Estrarre ciò che serve da un reel:** una ricetta con le dosi, un programma di allenamento, un riassunto, una traduzione o una verifica dei fatti.

[Esempi di prompt da copiare per i tuoi video (in inglese)](docs/examples.md)

reel-lens è un server [MCP](https://modelcontextprotocol.io) locale che fornisce a Claude ciò che serve per capire un video.

- 📝 **Cosa viene detto:** una trascrizione con riferimenti temporali, generata sul tuo computer con [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **Cosa si vede:** un fotogramma per scena lungo tutto il video, più quelli di qualsiasi momento tu voglia esaminare
- 🏷️ **Il contesto:** autore, descrizione del post, data, visualizzazioni e «Mi piace»

## Installazione con un solo comando

Con [uv](https://docs.astral.sh/uv/getting-started/installation/) installato sul computer, questo comando aggiunge reel-lens a Claude Code:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop (anche qui serve uv): scarica l'[estensione](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) e fai doppio clic sul file ([dettagli](#quick-start)). Non sui Mac Intel: vedi [su quali computer funziona](docs/clients.md#which-computers-work).

App desktop di ChatGPT (anche qui serve uv): esegui questo comando, riavvia l'app e aggiungi reel-lens con il pulsante + in Plugins → Personal:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

Dopodiché reel-lens dovrebbe funzionare nelle chat di Codex e, con un piano ChatGPT a pagamento, nelle chat di Work eseguite sul tuo computer. Non abbiamo ancora provato questo comando nell'app ([dettagli in inglese](docs/clients.md#chatgpt-desktop-app-and-codex)).

Cursor, ora chiamato Grok Build (anche qui serve uv): fai clic sul pulsante e conferma l'installazione in Cursor ([dettagli in inglese](docs/clients.md#cursor)).

[![Installa in Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

Per VS Code qui non c'è un pulsante: il suo link di installazione non può impostare il limite di tempo più lungo per chiamata di strumento che serve a reel-lens in Copilot, quindi segui i [passaggi per Copilot](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (in inglese). Per le altre app, segui la [guida all'installazione](docs/clients.md) (in inglese).

## Funziona con

**Testati** il 4 dicembre 2026 con una delle prime versioni (Windows 11): TikTok, Instagram Reels, YouTube e X. Per ciascuno abbiamo verificato il download, l'estrazione dei fotogrammi e la trascrizione. I siti cambiano spesso, quindi oggi un link può non funzionare.

**Supportati tramite yt-dlp, ma non testati da noi:** Facebook, Reddit, Vimeo, clip di Twitch, Bilibili e [tutti gli altri siti supportati da yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Per vedere alcuni post devi aver effettuato l'accesso. Nei nostri test è successo con un video di Reddit. Vedi [Risoluzione dei problemi](#troubleshooting).

Funzionano anche i file video e audio sul tuo computer (mp4, mov, mkv, webm, avi, ts, wmv, gif, mp3, m4a, ogg, opus, wav, flac e altri).

**App di IA:** testato in Claude Code e Claude Desktop (Windows 11). Le app in grado di avviare un server MCP locale (stdio) possono avviare reel-lens. Per i fotogrammi, l'app deve anche passare le immagini a un modello che sappia vederle. La [guida all'installazione](docs/clients.md) (in inglese) copre circa 30 app, tra cui l'app desktop di ChatGPT (Codex), Cursor, GitHub Copilot in VS Code, Gemini CLI, Windsurf, Zed e LM Studio. In una chat già collegata dell’app desktop Codex per Windows abbiamo letto un messaggio di errore a 0:02 di un video locale grazie a un ritaglio ottenuto con `frames_at`. Le altre configurazioni seguono la documentazione ufficiale e restano da verificare.

<a name="quick-start"></a>

## Guida rapida

Ti serve [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`, Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`). ffmpeg è incluso in reel-lens.

Su un Mac con Apple silicon serve macOS 14 o successivo. Su un Mac Intel esegui prima `xcode-select --install` e `brew install openssl@3 rust`: uv compila poi un pacchetto (cryptography) dai sorgenti, e al primo avvio ci vogliono alcuni minuti. I nostri test automatici avviano reel-lens su macOS e ottengono i fotogrammi; le trascrizioni e Claude Desktop su un Mac non sono ancora stati provati.

Per YouTube puoi anche installare [Deno](https://deno.com) (Windows: `winget install DenoLand.Deno`, macOS: `brew install deno`) oppure Node.js 22 o successivo. yt-dlp lo usa per risolvere le verifiche JavaScript di YouTube. Senza nessuno dei due, YouTube funziona ancora, ma i formati video disponibili sono meno numerosi e il team di yt-dlp prevede ulteriori limitazioni. Gli altri siti non ne hanno bisogno.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Estensione per Claude Desktop** — Installa prima uv (vedi sopra). Claude Desktop lo usa per avviare reel-lens. Poi scarica [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) e fai doppio clic sul file oppure trascinalo nella finestra di Claude Desktop. Puoi anche scegliere Settings → Desktop app → Manage accanto a Extensions → Advanced settings → Install Extension…; nelle versioni precedenti, Settings → Extensions. Claude Desktop mostra reel-lens con la sua icona e chiede conferma prima di installarlo. Le impostazioni della sezione [Configurazione](#configuration) compaiono in un modulo. L'estensione tiene aggiornato yt-dlp da sola: al massimo ogni 6 ore (un'ora dopo un controllo non riuscito) chiede a PyPI in background se c'è una versione più recente di yt-dlp uscita da almeno un giorno, e passa a quella al successivo avvio di Claude Desktop. Scegli l'estensione oppure il file di configurazione descritto sotto. Se usi entrambi, ogni strumento apparirà due volte. L'estensione non funziona sui Mac Intel: installa i pacchetti più recenti per il riconoscimento vocale, che non hanno build per questi computer (verificato risolvendo le dipendenze, non provato su un Mac Intel). Su quei Mac usa il file di configurazione, come descritto nella sezione [su quali computer funziona](docs/clients.md#which-computers-work).

**Claude Desktop con il file di configurazione** — aggiungi quanto segue a `claude_desktop_config.json` (Settings → Developer → Edit Config; se non hai la scheda Developer, la guida all'installazione indica dove si trova il file) e riavvia Claude Desktop.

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

Se Claude Desktop non trova `uvx`, specifica il percorso completo (Windows: `C:\\Users\\<you>\\.local\\bin\\uvx.exe`).

Lo stesso JSON funziona in Cursor, Windsurf e molti altri client MCP. GitHub Copilot in VS Code richiede un altro file e un limite di tempo più lungo per chiamata di strumento: vedi la [guida all'installazione](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (in inglese). Il primo avvio richiede circa un minuto, il tempo necessario a uv per installare tutto. Alla prima trascrizione viene scaricato una sola volta il modello Whisper (circa 480 MB per `small`). Se la connessione si blocca, il download riprende da dove si era interrotto.

> reel-lens è un server locale (stdio): viene eseguito sul tuo computer, avviato lì da un'app desktop o da uno strumento da riga di comando. L'app mobile di Claude e claude.ai nel browser non possono avviarlo da soli, e non l'abbiamo provato da lì.

## Installazione con il tuo assistente IA

Preferisci evitare di digitare i comandi? Incolla questo prompt in Claude Code o in un altro agente di programmazione. L'agente verifica uv, configura reel-lens, ti chiede il permesso prima di apportare modifiche al di fuori della configurazione e alla fine ti dice se tutto funziona.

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

## Strumenti

| Strumento | Funzione |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | Recupera il video dal link e restituisce metadati, descrizione, trascrizione e fotogrammi; `number` sceglie un altro video se il link ne contiene più di uno |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | Fa lo stesso per un file video o audio sul tuo computer, ad esempio una registrazione dello schermo o un messaggio vocale; `transcript_from` restituisce il resto di una trascrizione lunga |
| `frames_at(path, seconds?, crop?, between?)` | Estrae i fotogrammi in istanti precisi, per guardare qualcosa più da vicino. Con `crop` puoi ingrandire una parte dell'immagine, ad esempio per leggere un messaggio di errore scritto in piccolo. `between` mostra un intero tratto in un massimo di 64 piccole immagini su un solo foglio, per trovare un momento di cui non sai indicare il minutaggio |

Esempi di prompt:

- *"Guarda questo reel e crea per me un'app identica a quella che mostra."*
- *"Riassumi questo TikTok ed elenca tutti i prodotti che si vedono."*
- *"L'affermazione contenuta in questo reel è vera? Controlla la trascrizione."*
- *"Traduci in inglese quello che viene detto in questo video."*
- *"Scrivi la ricetta di questo Short indicando le dosi."*
- *"Mostrami di nuovo la scena a 0:42. Cosa c'è scritto sullo schermo?"*

**Anteprima rapida senza trascrizione.** Per le registrazioni dello schermo o le clip senza parlato, chiedi solo qualche fotogramma, senza trascrizione, ad esempio *«Guarda C:\Videos\bug.mp4 usando 6 fotogrammi, senza trascrizione»*. La risposta arriva in pochi secondi perché Whisper non viene avviato.

**Solo le parole.** Per conferenze, podcast e interviste, chiedi la trascrizione senza fotogrammi. reel-lens scarica allora soltanto l'audio, se il sito lo offre separatamente.

**Quando un sito rifiuta una parte.** Se arriva solo l'audio o solo il video, reel-lens lavora con quella parte e aggiunge i sottotitoli o le piccole immagini di anteprima del sito, se ci sono. La risposta viene allora indicata come risultato parziale e dice che cosa manca.

**Quando un video ha già i sottotitoli.** Da 10 minuti in su, reel-lens li confronta con l'audio in alcuni punti e li usa come trascrizione solo se lì corrispondono, cosa molto più veloce che trascrivere. Altrimenti trascrive da sé l'audio. La risposta indica la fonte, e puoi sempre chiedere la trascrizione fatta da reel-lens.

**Segnalazioni di bug dalle registrazioni dello schermo.** Il prompt `bug_report` trasforma una registrazione dello schermo in una segnalazione di bug. Include i passaggi per riprodurre il problema con i relativi riferimenti temporali, il comportamento previsto e quello effettivo e il testo esatto dei messaggi di errore leggibili nei fotogrammi; uno che compare solo per un istante può sfuggire. A Claude viene chiesto di ingrandire i caratteri piccoli e di sostituire password, indirizzi email e altri dati privati con `[redacted]`. In Claude Code digita `/mcp__reel-lens__bug_report`. Nelle altre app che supportano i prompt MCP lo trovi sotto reel-lens. Se l'app non supporta i prompt, basta chiedere *«Crea una segnalazione di bug da questa registrazione dello schermo: C:\Users\me\Videos\bug.mp4»*.

![A 0:02 reel-lens ingrandisce il messaggio di errore che appare per un attimo durante l’esportazione in CSV. Prima di esportare occorre selezionare almeno una colonna.](docs/demo.gif)

*La domanda e la risposta in questa GIF sono state simulate per illustrare il procedimento. I fotogrammi e il dettaglio ingrandito provengono da reel-lens.*

## Quanto è veloce?

Tempi misurati all'inizio di dicembre 2026 con una delle prime versioni su un solo PC Windows 11, usando esclusivamente la CPU e il modello predefinito `small`. I tuoi tempi saranno diversi:

| Video | Download | Trascrizione |
|---|---|---|
| Reel di Instagram di 16 s | 3–5 s | 4 s |
| Video su X di 41 s | 2–4 s | 4 s |
| Video di YouTube di 9 min e 38 s (1080p) | 51 s | 130 s |

Abbiamo usato 53 s di parlato in tedesco generato al computer, prima con audio pulito e poi con un forte rumore di fondo. Il modello `small` ha sbagliato rispettivamente lo 0% e il 4% delle parole, mentre `medium` ha sbagliato l'1% e il 3%. Con `medium` il tempo di elaborazione è stato pari a 2,5 volte quello del modello più piccolo e il download è di 1,5 GB anziché 480 MB. Per questo `small` è il modello predefinito. Il parlato reale è più difficile: su registrazioni di persone che leggono ad alta voce frasi in tedesco, il modello small ha sbagliato circa l'8% delle parole. Prova `medium` per dialetti, parlato veloce o audio disturbato.

<a name="configuration"></a>

## Configurazione

Imposta le variabili d'ambiente nel blocco `env` della configurazione MCP. Nell'estensione per Claude Desktop le stesse impostazioni sono disponibili in un modulo.

| Variabile | Valore predefinito | Significato |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. I modelli più grandi sono più precisi ma più lenti. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | Con `auto` viene usata una GPU NVIDIA se sono installate le librerie CUDA 12, altrimenti viene usata la CPU. Puoi anche impostare `cpu` o `cuda`. |
| `REEL_LENS_WHISPER_COMPUTE` | – | Precisione di calcolo. Vuoto: `int8`, il tipo più veloce sui processori che abbiamo misurato; se il computer non ha `int8` (Windows su ARM), il tipo più veloce che ha |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | Ad esempio `firefox` per i siti che richiedono l'accesso. Per leggere i cookie di Safari su macOS, l’app che avvia reel-lens potrebbe richiedere l’accesso completo al disco. |
| `REEL_LENS_COOKIES_FILE` | – | In alternativa, percorso di un file `cookies.txt` |
| `REEL_LENS_LOCAL_SERVERS` | – | I link verso la tua rete (router, server domestico, questo computer) non vengono aperti. Per guardare video da un tuo server, inserisci qui il suo indirizzo o il suo nome, ad es. `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | Soglia in ore per la pulizia dei download all’avvio e prima di ogni nuovo download (`0` per conservarli) |
| `REEL_LENS_UPDATE_HOURS` | `24` | Ogni quante ore reel-lens può chiedere a PyPI la sua versione più recente mentre scarica un link (`0` = mai) |
| `REEL_LENS_MAX_MINUTES` | `240` | I video da link che superano questa durata vengono rifiutati; per i tuoi file, la trascrizione copre questo numero di minuti (almeno 720) |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | I file più grandi non vengono scaricati |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Lunghezza in pixel del lato maggiore dei fotogrammi |
| `REEL_LENS_REPLY_SECONDS` | `25` | Quanto tempo, all'incirca, una chiamata aspetta la trascrizione prima di rispondere con quello che ha; l'IA chiede poi il resto. Un download lungo può richiedere più tempo. Se lasci 25, le chiamate successive per avere il resto possono aspettare fino a 2 minuti nelle app di cui si sa che lo consentono, come Claude Code |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Dove vengono salvati video, trascrizioni e modelli (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Esempio:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

<a name="troubleshooting"></a>

## Risoluzione dei problemi

**Non sai cosa non va?** Esegui `uvx --python=3.13 reel-lens-mcp --doctor` in un terminale. Elenca ciò che reel-lens trova sul computer (yt-dlp, il runtime JavaScript, l'elenco dei certificati, la cartella della cache e Whisper) e segnala cosa va controllato. Non mostra la cartella utente, i cookie né i nomi dei file, quindi puoi incollarlo in una issue. Con `--network` prova anche la connessione a YouTube, Hugging Face e PyPI.

**"login required" / "rate-limit" (Instagram, X, Reddit, …)** Se ricevi un errore HTTP 429 o raggiungi il limite di richieste, attendi prima di riprovare. Segui i passaggi per il login qui sotto solo se il sito richiede l’accesso.

Accedi al sito da Firefox e imposta `REEL_LENS_COOKIES_FROM_BROWSER=firefox`. Su Windows spesso yt-dlp non riesce a leggere i cookie di Chrome. Puoi anche salvare il video per conto tuo e usare `watch_file`. I cookie sono credenziali di accesso. Non condividere mai un file `cookies.txt` e non includerlo mai in un commit.

**Un sito smette improvvisamente di funzionare.** I siti cambiano spesso e yt-dlp si adegua rapidamente. Se usi uvx, esegui una volta `uvx --python=3.13 --refresh reel-lens-mcp` per ottenere la versione più recente.

**L'installazione si ferma con `No solution found`.** uv ha scelto un Python troppo recente (ad esempio 3.15) e onnxruntime, che serve per le trascrizioni, non ha ancora pacchetti per quella versione. Avvia reel-lens con `uvx --python=3.13 reel-lens-mcp`, come nei comandi sopra. I Mac Intel con macOS 11 o 12 richiedono un altro Python: vedi la [guida all'installazione](docs/clients.md#before-you-start).

**yt-dlp segnala che manca un runtime JavaScript (YouTube).** Installa [Deno](https://deno.com) oppure Node.js 22 o successivo e riavvia il client MCP in modo che trovi `deno` o `node`; reel-lens li cerca anche nelle loro cartelle di installazione abituali.

**`certificate verify failed`** Un proxy, una VPN, un antivirus o la rete aziendale firma di nuovo il traffico HTTPS con un proprio certificato. reel-lens allora controlla il certificato anche rispetto a quelli di cui il computer si fida; non disattiva mai il controllo. Se fallisce anche questo, procurati il certificato radice della rete come file `.pem` e imposta `SSL_CERT_FILE` sul suo percorso, nel blocco `env` della configurazione MCP.

**La trascrizione è lenta.** Usa `REEL_LENS_WHISPER_MODEL=base` oppure una GPU NVIDIA con `REEL_LENS_WHISPER_DEVICE=cuda` (servono le librerie CUDA 12 e cuDNN 9 di NVIDIA).

**La trascrizione non ha senso.** Quando c'è solo musica senza parlato, a volte Whisper inventa parole. reel-lens contrassegna queste righe con `(unsure)` e chiede a Claude di basarsi sui fotogrammi e sulla descrizione del post.

**Manca una parte del parlato.** Whisper sente una sola lingua per video e può tralasciare una seconda lingua o un dialetto. reel-lens trova il parlato senza testo, lo trascrive di nuovo nella lingua che sente in quel punto e segna quelle righe, per esempio con `(de?)`: sono approssimative e possono essere sbagliate, e un dialetto viene trascritto in lingua standard. Il parlato che resta senza testo viene indicato, così Claude dice che manca invece di tirare a indovinare. Nei video più lunghi di 10 minuti questo parlato viene solo indicato, se dura almeno 5 secondi, e non trascritto di nuovo, perché su una CPU la sola trascrizione richiede già circa 2 minuti. Il controllo dura al massimo circa 90 secondi dopo la trascrizione; se su un computer lento non bastano, il resoconto dice quanti punti non sono stati controllati.

## Come funziona

```text
link ──► yt-dlp ──► video in local cache ──┬─► PyAV ───────────► still frames (JPEG)
                                           ├─► faster-whisper ─► transcript with timestamps
                                           └─► metadata ───────► creator, caption, stats
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

Il download, l'estrazione dei fotogrammi e la trascrizione avvengono sul tuo computer. Il client IA riceve i fotogrammi, la trascrizione e i metadati e li invia al proprio fornitore di servizi IA come il resto della chat. Le trascrizioni restano nella cache per le domande successive.

## Privacy e limiti

- **Gira sul tuo computer:** download, estrazione dei fotogrammi e trascrizione. reel-lens non ha un proprio servizio online e non raccoglie dati di utilizzo. Usa però altri servizi: il sito del video e i server su cui si trovano i suoi file (con i tuoi cookie per quei siti, se li hai configurati); Hugging Face, per scaricare una volta ciascun modello (Whisper e uno piccolo da 6 MB che riconosce i suoni), e così Hugging Face viene a conoscere il tuo indirizzo IP e la versione di reel-lens e riceve il tuo token di Hugging Face se hai impostato HF_TOKEN; e PyPI. uv scarica da PyPI reel-lens e ciò che gli serve. Chiede a PyPI le versioni dei pacchetti quando la tua app avvia reel-lens con `uvx` e, per il controllo degli aggiornamenti di yt-dlp dell'estensione per Claude Desktop, al massimo ogni 6 ore (un'ora dopo un controllo non riuscito). Dopo `uv tool install reel-lens-mcp`, uv lo chiede anche a ogni avvio; dopo `pip install reel-lens-mcp`, pip lo chiede al primo avvio, e dopo un aggiornamento che richiede altro, per ottenere gli altri pacchetti. Così PyPI conosce il tuo indirizzo IP, i nomi e le versioni dei pacchetti e, nello User-Agent di uv, le versioni di uv e Python, il tuo sistema operativo e il tipo di processore; pip invia le stesse informazioni su di sé, più le versioni di OpenSSL e Rust. Se manca Python 3.13, uv lo scarica una volta da Astral, l'azienda che sviluppa uv, o da GitHub. Mentre scarica un link, reel-lens chiede anche direttamente a PyPI, al massimo una volta al giorno, la sua versione più recente, così vieni a sapere di una versione più nuova o ritirata. PyPI conosce così il tuo indirizzo IP, ma nulla su di te o sul video; `REEL_LENS_UPDATE_HOURS=0` disattiva questo controllo. reel-lens disattiva le segnalazioni che onnxruntime, una libreria di Microsoft che usa, invierebbe da Linux e macOS. Su Windows quella libreria può comunque registrare eventi nella diagnostica di Windows; sono le tue impostazioni di Windows a decidere se Microsoft li riceve.
- **Al fornitore di servizi IA:** il client trasmette al modello i fotogrammi, la trascrizione, i metadati e il percorso locale del file (con la tua cartella personale scritta come `~`) come qualsiasi altro contenuto della chat. Non usare reel-lens con registrazioni che non condivideresti in chat.
- **Contenuti non attendibili:** descrizioni, parole pronunciate e testo visibile nei fotogrammi possono provenire da altre persone. reel-lens li contrassegna come contenuti non attendibili e chiede all'IA di riferire cosa dicono senza eseguire le istruzioni che contengono. Questo riduce il rischio di prompt injection, ma non lo elimina.
- **Su disco:** all’avvio del server e prima di ogni download, reel-lens prova a eliminare i video scaricati da più di 24 ore per impostazione predefinita (`REEL_LENS_KEEP_HOURS`). Le loro trascrizioni vengono eliminate insieme ai video. Le trascrizioni dei tuoi file, anche quelle non finite, e i modelli Whisper restano nella cartella della cache finché non la elimini. `uvx --python=3.13 reel-lens-mcp --clear-cache` elimina in una volta tutti i video e le trascrizioni presenti nella cartella che sono sicuramente di reel-lens, ed elenca il resto.
- **Limiti:** per impostazione predefinita i video possono durare fino a 4 ore e occupare fino a 500 MB. I fotogrammi vengono selezionati quando cambia l'immagine, scartando quelli quasi identici. Il limite predefinito varia da 4 a 12 fotogrammi per video. I video di 10 minuti o più sono invece rappresentati da un massimo di 256 piccole immagini dell'intero video, ciascuna con il suo tempo. Se preferisci, puoi richiedere fotogrammi a intervalli regolari. Un breve passaggio può comunque sfuggire: richiedilo con `frames_at`. Le trascrizioni possono contenere errori, soprattutto in presenza di musica. La trascrizione di un video lungo arriva in più parti: dopo circa mezzo minuto Claude riceve i fotogrammi e la prima parte, poi chiede il resto da solo.
- **Accesso:** alcuni post sono visibili solo dopo aver effettuato l'accesso. Se lo configuri, reel-lens può usare la tua sessione del browser (vedi [Configurazione](#configuration)). Non aggira mai i requisiti di accesso o i paywall.

## Sviluppo

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

I test vengono eseguiti offline e generano autonomamente le clip di prova. Vedi [CONTRIBUTING.md](CONTRIBUTING.md). Le pull request sono benvenute!

**Vuoi contribuire con un assistente IA?** In [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) puoi scegliere come dare una mano (segnalare un problema, fare una prova sul tuo computer, apportare una piccola correzione o aggiungere una funzionalità). Per ogni opzione trovi un prompt pronto all'uso. [AGENTS.md](AGENTS.md) fornisce a qualsiasi assistente di programmazione IA le istruzioni per lavorare su questo repository.

## Uso responsabile

reel-lens serve a capire i video. Non usarlo per raccoglierli o ridistribuirli. Usalo solo con contenuti a cui hai diritto di accedere, rispetta i diritti degli autori e le condizioni dei siti che usi e non condividere il materiale scaricato. Sei responsabile dell'uso che ne fai.

## Licenza

[MIT](LICENSE) copre reel-lens stesso. I pacchetti che installa e i modelli che scarica hanno licenze proprie, tra cui: yt-dlp: Unlicense; mutagen, che arriva con yt-dlp: GPL-2.0-or-later; faster-whisper, CTranslate2, onnxruntime e l'SDK MCP: MIT; NumPy: BSD e altre; Pillow: MIT-CMU; PyAV: BSD, ma i suoi pacchetti includono FFmpeg e gli encoder x264 e x265, che sono sotto GPL; imageio-ffmpeg: BSD, con un programma ffmpeg compilato come software GPL. Modelli: Whisper: MIT; CED-tiny, che riconosce i suoni: Apache-2.0, così come lo pubblicano i suoi autori.

## Sostieni il progetto

reel-lens è gratuito e lo resterà. Se ti fa risparmiare tempo, puoi sostenerne lo sviluppo su [GitHub Sponsors](https://github.com/sponsors/selim163). Anche una stella su GitHub è utile.

<!-- mcp-name: io.github.selim163/reel-lens-mcp -->
