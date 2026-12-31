![reel-lens : une lentille lumineuse transforme une vidéo en images fixes, en audio et en transcription horodatée. Laissez Claude regarder n'importe quelle vidéo : TikTok, Instagram, YouTube, X et fichiers locaux, gratuitement, directement sur votre PC.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · **Français** · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 — laissez Claude et d'autres assistants IA regarder des vidéos

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Collez le lien d'une vidéo. Votre assistant IA la regarde et se met au travail.**
Transformez des TikToks, des Reels Instagram, des vidéos YouTube et des enregistrements d'écran en code, en rapports de bug, en recettes et en notes. Gratuit et open source, sans clé d'API : le téléchargement, les images fixes et la transcription se font sur votre propre ordinateur.

> Ceci est une traduction du README anglais. En cas de différence, la [version anglaise](README.md) fait foi.

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
Vous :  Regarde ce reel et crée-moi exactement l'appli qu'il montre : https://www.instagram.com/reel/...
Claude: [watch_video] Le reel montre un suivi d'habitudes avec une grille hebdomadaire et un compteur de séries.
        À 0:12, une habitude est ajoutée ; à 0:27, le mode sombre s'active. Voici l'appli : ...
```

*Un exemple pour montrer comment cela fonctionne, pas une conversation enregistrée.*

## Ce que vous pouvez en faire

- 🛠️ **Construire ce que montre une vidéo :** collez la démo d'une application ou un tutoriel de code et demandez *« Regarde ça et fais-moi la même application. »* Claude voit ce qui se passe à l'écran et peut zoomer sur le code.
- 🐞 **Transformer un enregistrement d'écran en rapport de bug :** les étapes pour reproduire le problème, avec leur horodatage, et les messages d'erreur lisibles, mot pour mot.
- 🍳 **Tirer l'essentiel d'un reel :** une recette avec les quantités, un programme d'entraînement, un résumé, une traduction ou une vérification des faits.

[Exemples de prompts à copier pour vos vidéos (en anglais)](docs/examples.md)

reel-lens est un serveur [MCP](https://modelcontextprotocol.io) local qui donne à Claude ce dont il a besoin pour comprendre une vidéo :

- 📝 **Ce qui est dit :** une transcription horodatée, créée sur votre machine avec [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **Ce qui est montré :** une image fixe par scène sur toute la vidéo, et n'importe quel moment sur demande
- 🏷️ **Le contexte :** auteur, légende, date, vues et « j'aime »

## Installation en une commande

Si [uv](https://docs.astral.sh/uv/getting-started/installation/) est installé sur votre ordinateur, cette commande ajoute reel-lens à Claude Code :

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop (nécessite aussi uv) : téléchargez l'[extension](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) et double-cliquez dessus ([détails](#démarrage-rapide)). Pas sur les Mac Intel : voir [quels ordinateurs fonctionnent](docs/clients.md#which-computers-work).

Application de bureau ChatGPT (nécessite aussi uv) : lancez cette commande, redémarrez l'application, puis ajoutez reel-lens avec le bouton plus dans Plugins → Personal :

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

Ensuite, reel-lens devrait fonctionner dans les conversations Codex et, avec un abonnement ChatGPT payant, dans les conversations Work exécutées sur votre ordinateur. Nous n'avons pas encore testé cette commande dans l'application ([détails en anglais](docs/clients.md#chatgpt-desktop-app-and-codex)).

Cursor, désormais appelé Grok Build (nécessite aussi uv) : cliquez sur le bouton, puis confirmez l'installation dans Cursor ([détails en anglais](docs/clients.md#cursor)).

[![Installer dans Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

VS Code n'a pas de bouton ici : son lien d'installation ne peut pas fixer le délai plus long par appel d'outil dont reel-lens a besoin dans Copilot ; suivez donc les [étapes pour Copilot](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (en anglais). Pour les autres applications, suivez le [guide d'installation](docs/clients.md) (en anglais).

## Compatible avec

**Testés** le 4 décembre 2026 avec une version précoce (Windows 11) : TikTok, Reels Instagram, YouTube et X, chacun avec téléchargement, images fixes et transcription. Les sites changent souvent : un lien peut donc échouer aujourd'hui.

**Via yt-dlp, non testés par nous :** Facebook, Reddit, Vimeo, clips Twitch, Bilibili et [tous les autres sites pris en charge par yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Certains posts ne sont visibles qu'une fois connecté (dans notre test, une vidéo Reddit) ; voir [Dépannage](#dépannage).

Les fichiers vidéo et audio de votre ordinateur fonctionnent aussi (mp4, mov, mkv, webm, avi, ts, wmv, gif, mp3, m4a, ogg, opus, wav, flac, etc.).

**Applications d'IA :** testé dans Claude Code et Claude Desktop (Windows 11). Les applications capables de lancer un serveur MCP local (stdio) peuvent lancer reel-lens. Pour les images fixes, l'application doit aussi transmettre les images à un modèle capable de les voir. Le [guide d'installation](docs/clients.md) (en anglais) couvre une trentaine d'applications, dont l'application de bureau ChatGPT (Codex), Cursor, GitHub Copilot dans VS Code, Gemini CLI, Windsurf, Zed et LM Studio. Dans une conversation déjà connectée de l’application de bureau Codex sous Windows, nous avons pu lire un message d’erreur à 0:02 dans une vidéo locale grâce à un détail de l’image extrait par `frames_at`. Les autres configurations suivent la documentation des éditeurs et restent à tester.

## Démarrage rapide

Il vous faut [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows : `winget install astral-sh.uv`, macOS : `brew install uv`, Linux : `curl -LsSf https://astral.sh/uv/install.sh | sh`). ffmpeg est fourni avec reel-lens.

Sur un Mac avec puce Apple, il faut macOS 14 ou plus récent. Sur un Mac Intel, lancez d'abord `xcode-select --install` et `brew install openssl@3 rust` : uv y compile un paquet (cryptography) depuis les sources, ce qui prend quelques minutes au premier démarrage. Nos tests automatiques lancent reel-lens sous macOS et obtiennent des images fixes ; la transcription et Claude Desktop sur un Mac ne sont pas encore testés.

Facultatif, pour YouTube : [Deno](https://deno.com) (Windows : `winget install DenoLand.Deno`, macOS : `brew install deno`) ou Node.js 22 ou plus récent. yt-dlp s'en sert pour résoudre les défis JavaScript de YouTube. Sans aucun des deux, YouTube fonctionne encore, mais avec moins de formats vidéo, et yt-dlp s'attend à ce que cela empire. Les autres sites n'en ont pas besoin.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Claude Desktop en extension** : installez d'abord uv (voir plus haut, Claude Desktop s'en sert pour lancer reel-lens), puis téléchargez [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) puis double-cliquez dessus ou faites-le glisser dans la fenêtre de Claude Desktop (ou Settings → Desktop app → Manage à côté de Extensions → Advanced settings → Install Extension… ; dans les anciennes versions, Settings → Extensions). Claude Desktop affiche reel-lens avec son icône et demande votre accord avant l'installation ; les réglages de la section [Configuration](#configuration) deviennent un formulaire. L'extension tient yt-dlp à jour d'elle-même : au plus toutes les 6 heures (une heure après une vérification qui a échoué), elle demande en arrière-plan à PyPI s'il existe un yt-dlp plus récent publié depuis au moins un jour, et passe à cette version au prochain démarrage de Claude Desktop. Utilisez l'extension ou le fichier de configuration ci-dessous, pas les deux, sinon chaque outil apparaît en double. L'extension ne fonctionne pas sur les Mac Intel : elle installe les paquets de reconnaissance vocale les plus récents, qui n'ont pas de version compilée pour eux (constaté en résolvant les paquets, pas testé sur un Mac Intel). Sur ces Mac, utilisez le fichier de configuration, comme décrit dans [quels ordinateurs fonctionnent](docs/clients.md#which-computers-work).

**Claude Desktop avec le fichier de configuration** : ajoutez ceci à `claude_desktop_config.json` (Settings → Developer → Edit Config ; si vous n'avez pas d'onglet Developer, le guide d'installation indique où se trouve le fichier) et redémarrez Claude Desktop :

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

Si Claude Desktop ne trouve pas `uvx`, indiquez son chemin complet (Windows : `C:\\Users\\<vous>\\.local\\bin\\uvx.exe`).

Le même JSON fonctionne dans Cursor, Windsurf et de nombreux autres clients MCP. GitHub Copilot dans VS Code a besoin d'un autre fichier et d'un délai plus long par appel d'outil : voir le [guide d'installation](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (en anglais). Le premier démarrage prend une minute, le temps qu'uv installe tout. La première transcription télécharge une seule fois le modèle Whisper (`small` : environ 480 Mo) ; si la connexion se bloque, le téléchargement reprend là où il s'est arrêté.

> reel-lens est un serveur local (stdio) : il s'exécute sur votre ordinateur, lancé par une application de bureau ou un outil en ligne de commande qui s'y trouve. L'application mobile Claude et claude.ai dans le navigateur ne peuvent pas le lancer eux-mêmes, et nous n'avons pas essayé de nous en servir depuis l'un ou l'autre.

## Installer avec votre assistant IA

Vous préférez ne pas taper de commandes ? Collez ce prompt dans Claude Code ou dans un autre agent de programmation. Il vérifie uv, installe reel-lens, demande avant de modifier quoi que ce soit en dehors de l'installation et vous dit à la fin si tout fonctionne. Le prompt reste en anglais pour fonctionner partout de la même façon.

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

## Outils

| Outil | Ce qu'il fait |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | Ouvre un lien et renvoie métadonnées, légende, transcription et images fixes ; `number` choisit une autre vidéo si le lien en contient plusieurs |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | La même chose pour un fichier vidéo ou audio sur votre ordinateur, p. ex. un enregistrement d'écran ou un message vocal ; `transcript_from` renvoie la suite d'une longue transcription |
| `frames_at(path, seconds?, crop?, between?)` | Images fixes à des moments précis, pour regarder quelque chose de plus près ; `crop` agrandit une partie de l'image, p. ex. pour lire un petit message d'erreur ; `between` montre tout un passage en 64 petites images au plus sur une seule planche, pour trouver un moment dont on ignore le minutage exact |

Idées de demandes :

- *« Regarde ce reel et crée-moi exactement l'appli qu'il montre. »*
- *« Résume ce TikTok et liste tous les produits montrés. »*
- *« L'affirmation de ce reel est-elle vraie ? Vérifie la transcription. »*
- *« Traduis en français ce qui est dit dans cette vidéo. »*
- *« Écris la recette de ce Short avec les quantités. »*
- *« Remontre-moi le moment à 0:42 : qu'est-ce qui est écrit à l'écran ? »*

**Coup d'œil rapide sans transcription :** pour les enregistrements d'écran ou les clips sans parole, demandez quelques images et aucune transcription, par exemple *« Regarde C:\Videos\bug.mp4 avec 6 images et sans transcription. »* La réponse arrive en quelques secondes, car Whisper ne tourne pas.

**Seulement les paroles :** pour les conférences, podcasts et interviews, demandez la transcription sans images. reel-lens ne télécharge alors que le son, si le site le propose séparément.

**Quand un site refuse une partie :** si seul le son ou seule l'image arrive, reel-lens travaille avec cette partie et ajoute les sous-titres ou les petites images d'aperçu du site, s'ils existent. La réponse est alors marquée comme résultat partiel et indique ce qui manque.

**Quand une vidéo a déjà des sous-titres :** si elle dure 10 minutes ou plus, reel-lens les compare au son à quelques endroits et ne les prend comme transcription que s'ils y correspondent, ce qui est bien plus rapide que de transcrire. Sinon, il transcrit lui-même le son. La réponse indique la source, et vous pouvez toujours demander la transcription faite par reel-lens.

**Rapports de bug à partir d'enregistrements d'écran :** le prompt `bug_report` transforme un enregistrement d'écran en rapport de bug : étapes pour reproduire avec horodatage, comportement attendu et comportement réel, et les messages d'erreur lisibles sur les images, mot pour mot ; un message qui ne s'affiche que brièvement peut passer inaperçu. Claude a pour consigne de zoomer pour lire les petits textes et de remplacer les mots de passe, adresses e-mail et autres données privées par `[redacted]`. Dans Claude Code, tapez `/mcp__reel-lens__bug_report` ; les autres applications qui prennent en charge les prompts MCP l'affichent sous reel-lens. Sans prise en charge des prompts, demandez simplement : *« Fais un rapport de bug à partir de cet enregistrement d'écran : C:\Users\me\Videos\bug.mp4 »*.

![À 0:02, reel-lens agrandit le message d’erreur qui s’affiche brièvement lors de l’export CSV. Il faut sélectionner au moins une colonne avant l’export.](docs/demo.gif)

*La question et la réponse de ce GIF sont mises en scène pour illustrer la démarche. Les images de la vidéo et le gros plan proviennent de reel-lens.*

## Quelle est la vitesse ?

Mesuré début décembre 2026 avec une version précoce sur un PC Windows 11, uniquement avec le processeur, avec le modèle par défaut `small`. Vos temps seront différents :

| Vidéo | Téléchargement | Transcription |
|---|---|---|
| Reel Instagram de 16 s | 3–5 s | 4 s |
| Vidéo X de 41 s | 2–4 s | 4 s |
| Vidéo YouTube de 9:38 min (1080p) | 51 s | 130 s |

Sur une voix de test allemande générée par ordinateur (53 s, une fois propre et une fois avec un fort bruit), `small` s'est trompé sur 0 % et 4 % des mots, `medium` sur 1 % et 3 %. `medium` a mis 2,5 fois plus de temps et pèse 1,5 Go au lieu de 480 Mo. C'est pourquoi `small` est le modèle par défaut. La parole réelle est plus difficile : sur des enregistrements de personnes lisant à voix haute des phrases en allemand, le modèle small s'est trompé sur environ 8 % des mots. Essayez `medium` pour les dialectes, les débits de parole rapides ou les enregistrements bruités.

## Configuration

Définissez les variables d'environnement dans le bloc `env` de votre configuration MCP. L'extension Claude Desktop présente les mêmes réglages sous forme de formulaire.

| Variable | Par défaut | Signification |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Plus le modèle est grand, plus il est précis, mais plus il est lent. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` utilise un GPU NVIDIA si ses bibliothèques CUDA 12 sont installées, sinon le processeur. Ou bien `cpu` ou `cuda`. |
| `REEL_LENS_WHISPER_COMPUTE` | – | Précision. Vide : `int8`, le plus rapide sur les processeurs que nous avons mesurés ; quand l'ordinateur n'a pas `int8` (Windows sur ARM), le type le plus rapide qu'il propose |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | p. ex. `firefox`, pour les sites qui exigent d'être connecté. Pour lire les cookies de Safari sous macOS, l’application qui lance reel-lens peut avoir besoin de l’accès complet au disque. |
| `REEL_LENS_COOKIES_FILE` | – | Chemin vers un `cookies.txt` à la place |
| `REEL_LENS_LOCAL_SERVERS` | – | Les liens vers votre propre réseau (routeur, serveur domestique, cet ordinateur) ne sont pas ouverts. Pour regarder des vidéos depuis votre propre serveur, indiquez ici son adresse ou son nom, par exemple `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | Âge limite en heures pour le nettoyage des vidéos téléchargées, au démarrage et avant chaque téléchargement (`0` les conserve) |
| `REEL_LENS_UPDATE_HOURS` | `24` | Intervalle en heures auquel reel-lens peut demander à PyPI sa version la plus récente pendant le téléchargement d'un lien (`0` = jamais) |
| `REEL_LENS_MAX_MINUTES` | `240` | Les vidéos plus longues venant de liens sont refusées ; pour vos propres fichiers, la transcription couvre ce nombre de minutes (au moins 720) |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Les fichiers plus gros ne sont pas téléchargés |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Plus grand côté des images fixes, en pixels |
| `REEL_LENS_REPLY_SECONDS` | `25` | Durée approximative pendant laquelle un appel attend la transcription avant de répondre avec ce qu'il a ; l'IA demande ensuite la suite. Un long téléchargement peut prendre plus de temps. Si vous laissez 25, les appels suivants pour obtenir la suite peuvent attendre jusqu'à 2 minutes dans les applications dont on sait qu'elles le permettent, comme Claude Code |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Emplacement des vidéos, transcriptions et modèles (Windows : `%USERPROFILE%\.cache\reel-lens`) |

Exemple :

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## Dépannage

**Vous ne savez pas ce qui ne va pas** Lancez `uvx --python=3.13 reel-lens-mcp --doctor` dans un terminal. Il liste ce que reel-lens trouve sur votre ordinateur (yt-dlp, l'environnement JavaScript, la liste de certificats, le dossier de cache et Whisper) et signale ce qui mérite un coup d'œil. Il n'affiche ni votre dossier personnel, ni cookies, ni noms de fichiers : vous pouvez donc le coller dans une issue. Avec `--network`, il teste aussi la connexion à YouTube, Hugging Face et PyPI.

**« login required » ou « rate-limit » (Instagram, X, Reddit, …)** En cas d’erreur HTTP 429 ou de dépassement du nombre de requêtes autorisé, attendez avant de réessayer. Suivez les étapes ci-dessous uniquement si le site exige une connexion à votre compte.

Connectez-vous au site dans Firefox et définissez `REEL_LENS_COOKIES_FROM_BROWSER=firefox`. Sous Windows, yt-dlp n'arrive souvent pas à lire les cookies de Chrome. Ou enregistrez la vidéo vous-même et utilisez `watch_file`. Les cookies sont des identifiants : ne partagez jamais votre fichier `cookies.txt` et ne l'ajoutez jamais à un commit Git.

**Un site ne fonctionne soudain plus** Les sites changent souvent et yt-dlp suit rapidement. Avec uvx, lancez une fois `uvx --python=3.13 --refresh reel-lens-mcp` pour obtenir la version la plus récente.

**L'installation s'arrête sur `No solution found`** uv a choisi un Python trop récent (par exemple 3.15), et onnxruntime, dont les transcriptions ont besoin, n'a pas encore de paquets pour cette version. Lancez reel-lens avec `uvx --python=3.13 reel-lens-mcp`, comme dans les commandes ci-dessus. Les Mac Intel sous macOS 11 ou 12 ont besoin d'un autre Python : voir le [guide d'installation](docs/clients.md#before-you-start).

**yt-dlp signale qu'il manque un environnement d'exécution JavaScript (YouTube)** Installez [Deno](https://deno.com) ou Node.js 22 ou plus récent et redémarrez votre client MCP pour qu'il trouve `deno` ou `node` ; reel-lens les cherche aussi dans leurs dossiers d'installation habituels.

**`certificate verify failed`** Un proxy, un VPN, un antivirus ou le réseau d'une entreprise signe à nouveau le HTTPS avec son propre certificat. reel-lens vérifie alors aussi le certificat avec ceux auxquels votre ordinateur fait confiance ; il ne désactive jamais la vérification. Si cela échoue aussi, obtenez le certificat racine du réseau sous forme de fichier `.pem` et indiquez son chemin dans `SSL_CERT_FILE`, dans le bloc `env` de votre configuration MCP.

**La transcription est lente** Utilisez `REEL_LENS_WHISPER_MODEL=base`, ou un GPU NVIDIA avec `REEL_LENS_WHISPER_DEVICE=cuda` (nécessite les bibliothèques CUDA 12 et cuDNN 9 de NVIDIA).

**La transcription n'a aucun sens** Sur de la musique sans paroles, Whisper invente parfois des mots. reel-lens marque ces lignes `(unsure)` et dit à Claude de se fier aux images et à la légende.

**Une partie de la parole manque** Whisper entend une seule langue par vidéo et peut omettre une deuxième langue ou un dialecte. reel-lens repère la parole sans texte, la retranscrit dans la langue qu'il y entend et marque ces lignes, par exemple avec `(de?)` : elles sont approximatives et peuvent être fausses, et un dialecte ressort en langue standard. La parole restée sans texte est signalée, pour que Claude dise qu'elle manque au lieu de deviner. Dans les vidéos de plus de 10 minutes, cette parole est seulement signalée, si elle dure 5 secondes ou plus, et n'est pas transcrite à nouveau, car sur un processeur la transcription seule prend déjà environ 2 minutes. La vérification dure au plus environ 90 secondes après la transcription ; si cela ne suffit pas sur un ordinateur lent, le rapport indique combien d'endroits n'ont pas été vérifiés.

## Fonctionnement

```text
lien ──► yt-dlp ──► vidéo en cache local ──┬─► PyAV ───────────► images fixes (JPEG)
                                           ├─► faster-whisper ─► transcription horodatée
                                           └─► métadonnées ────► auteur, légende, statistiques
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

Le téléchargement, les images fixes et la transcription se font sur votre ordinateur. Votre client IA reçoit les images, la transcription et les métadonnées et les envoie à son fournisseur d'IA, comme tout le reste de la conversation. Les transcriptions restent en cache pour les questions suivantes.

## Confidentialité et limites

- **Fonctionne sur votre ordinateur :** le téléchargement, les images fixes et la transcription. reel-lens n'a pas de service en ligne à lui et ne collecte aucune donnée d'utilisation. Il utilise en revanche d'autres services : le site de la vidéo et les serveurs où se trouvent ses fichiers (avec vos cookies pour ceux-ci, si vous les avez configurés) ; Hugging Face, pour télécharger chaque modèle une fois (Whisper, et un petit de 6 Mo qui reconnaît les sons), Hugging Face apprenant ainsi votre adresse IP et la version de reel-lens et recevant votre jeton Hugging Face si vous avez défini HF_TOKEN ; et PyPI. uv télécharge reel-lens et ce dont il a besoin depuis PyPI. Il demande à PyPI les versions des paquets quand votre application lance reel-lens avec `uvx` et, pour la vérification des mises à jour de yt-dlp par l'extension Claude Desktop, au plus toutes les 6 heures (une heure après une vérification qui a échoué). Après `uv tool install reel-lens-mcp`, uv le fait aussi à chaque démarrage ; après `pip install reel-lens-mcp`, pip le fait au premier démarrage, et après une mise à jour qui demande davantage, pour obtenir les autres paquets. PyPI apprend ainsi votre adresse IP, les noms et versions des paquets et, dans le User-Agent d'uv, les versions d'uv et de Python, votre système d'exploitation et votre type de processeur ; pip envoie la même chose à son sujet, plus les versions d'OpenSSL et de Rust. Si Python 3.13 manque, uv le télécharge une fois depuis Astral, l'entreprise qui développe uv, ou depuis GitHub. Pendant qu'il télécharge un lien, reel-lens demande aussi lui-même à PyPI, au plus une fois par jour, sa version la plus récente, pour que vous soyez averti d'une version plus récente ou retirée. PyPI apprend ainsi votre adresse IP, mais rien sur vous ni sur la vidéo ; `REEL_LENS_UPDATE_HOURS=0` désactive cette demande. reel-lens désactive les rapports qu'onnxruntime, une bibliothèque de Microsoft qu'il utilise, enverrait depuis Linux et macOS. Sous Windows, cette bibliothèque peut toujours enregistrer des événements dans les diagnostics propres à Windows ; ce sont vos réglages Windows qui décident si Microsoft les reçoit.
- **Part chez votre fournisseur d'IA :** votre client IA transmet les images, la transcription, les métadonnées et le chemin du fichier local (votre dossier personnel y est écrit `~`) à son modèle, comme tout autre contenu de la conversation. N'utilisez pas reel-lens avec des enregistrements que vous ne partageriez pas dans une conversation.
- **Contenu non fiable :** les légendes, les paroles et le texte visible sur les images fixes peuvent venir d'autres personnes. reel-lens les marque comme contenu non fiable et demande à l'IA de rapporter ce qu'ils disent sans suivre les instructions qu'ils contiennent. Cela réduit le risque d'injection de prompt, sans pouvoir l'exclure.
- **Reste sur le disque :** Au démarrage du serveur et avant chaque téléchargement, reel-lens tente de supprimer les vidéos téléchargées depuis plus de 24 heures par défaut (`REEL_LENS_KEEP_HOURS`). Leurs transcriptions sont supprimées avec elles. Les transcriptions de vos propres fichiers, même inachevées, et les modèles Whisper restent dans le dossier de cache jusqu'à ce que vous le supprimiez. `uvx --python=3.13 reel-lens-mcp --clear-cache` supprime d'un coup toutes les vidéos et transcriptions qu'il contient et que reel-lens a créées avec certitude, et nomme le reste.
- **Limites :** par défaut, vidéos jusqu'à 4 heures et 500 Mo. Les images fixes sont choisies là où l'image change, et les moments presque identiques sont omis (par défaut 4 à 12 images au maximum par vidéo ; demandez des images réparties uniformément si vous préférez). Les vidéos de 10 minutes et plus arrivent à la place sous forme de 256 petites images au plus de toute la vidéo, chacune avec son horodatage. Un court moment peut tout de même manquer ; demandez-le avec `frames_at`. Les transcriptions peuvent contenir des erreurs, surtout sur de la musique. La transcription d'une longue vidéo arrive par parties : Claude reçoit les images et la première partie au bout d'une demi-minute environ, puis demande la suite de lui-même.
- **Connexions :** certains posts ne sont visibles qu'une fois connecté. reel-lens peut utiliser votre propre connexion du navigateur si vous la configurez (voir [Configuration](#configuration)), mais il ne contourne jamais les connexions ni les paywalls.

## Développement

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

Les tests s'exécutent hors ligne et créent leurs propres clips. Voir [CONTRIBUTING.md](CONTRIBUTING.md) (en anglais). Les pull requests sont les bienvenues !

**Vous voulez aider avec un assistant IA ?** Dans [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant), vous choisissez comment aider (signaler un problème, tester sur votre ordinateur, petite correction, nouvelle fonctionnalité) et trouvez un prompt prêt à l'emploi pour chaque cas. [AGENTS.md](AGENTS.md) fournit à tout assistant de programmation IA les instructions nécessaires pour travailler sur ce dépôt.

## Usage responsable

reel-lens sert à comprendre des vidéos, pas à les collectionner ni à les redistribuer. Utilisez-le uniquement avec des contenus auxquels vous avez le droit d'accéder, respectez les droits des auteurs et les conditions des sites utilisés, et ne partagez pas le contenu téléchargé. Vous êtes responsable de votre utilisation.

## Licence

[MIT](LICENSE) couvre reel-lens lui-même. Les paquets qu'il installe et les modèles qu'il télécharge ont leurs propres licences, parmi lesquelles : yt-dlp : Unlicense ; mutagen, livré avec yt-dlp : GPL-2.0-or-later ; faster-whisper, CTranslate2, onnxruntime et le SDK MCP : MIT ; NumPy : BSD et autres ; Pillow : MIT-CMU ; PyAV : BSD, mais ses paquets contiennent FFmpeg et les encodeurs x264 et x265, qui sont sous GPL ; imageio-ffmpeg : BSD, avec un programme ffmpeg compilé comme logiciel GPL. Modèles : Whisper : MIT ; CED-tiny, qui reconnaît les sons : Apache-2.0, tel que ses auteurs le publient.

## Soutenir

reel-lens est gratuit et le restera. S'il vous fait gagner du temps, vous pouvez soutenir son développement sur [GitHub Sponsors](https://github.com/sponsors/selim163). Une étoile sur GitHub aide aussi.
