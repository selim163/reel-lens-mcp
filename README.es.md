![reel-lens: una lente luminosa convierte un vídeo en fotogramas, audio y una transcripción con marcas de tiempo. Deja que Claude vea cualquier vídeo: TikTok, Instagram, YouTube, X y archivos locales, gratis y en tu PC.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · **Español** · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 — deja que Claude y otros asistentes de IA vean vídeos

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Pega el enlace de un vídeo. Tu asistente de IA lo ve y se pone manos a la obra.**
Convierte TikToks, Reels de Instagram, vídeos de YouTube y grabaciones de pantalla en código, informes de errores, recetas y notas. Gratis y de código abierto, sin claves de API: la descarga, los fotogramas y la transcripción se hacen en tu propio ordenador.

> Esta es una traducción del README en inglés. Si algo no coincide, vale la [versión en inglés](README.md).

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
Tú:     Mira este reel y hazme exactamente la app que muestra: https://www.instagram.com/reel/...
Claude: [watch_video] El reel muestra un registro de hábitos con una cuadrícula semanal y un contador de rachas.
        En 0:12 se añade un hábito y en 0:27 se activa el modo oscuro. Aquí tienes la app: ...
```

*Un ejemplo para mostrar cómo funciona, no un chat grabado.*

## Qué puedes hacer con él

- 🛠️ **Crear lo que muestra un vídeo:** pega la demo de una app o un tutorial de programación y pide *«Mira esto y hazme la misma app».* Claude ve lo que pasa en pantalla y puede ampliar el código.
- 🐞 **Convertir una grabación de pantalla en un informe de error:** los pasos para reproducirlo con marcas de tiempo y los mensajes de error legibles, al pie de la letra.
- 🍳 **Sacar lo útil de un reel:** una receta con cantidades, un plan de entrenamiento, un resumen, una traducción o una verificación de datos.

[Ejemplos de prompts para tus vídeos (en inglés)](docs/examples.md)

reel-lens es un servidor [MCP](https://modelcontextprotocol.io) local que le da a Claude lo que necesita para entender un vídeo:

- 📝 **Lo que se dice:** una transcripción con marcas de tiempo, creada en tu equipo con [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **Lo que se ve:** un fotograma por escena de todo el vídeo y de cualquier momento que pidas
- 🏷️ **El contexto:** autor, descripción, fecha, visualizaciones y «me gusta»

## Instalación con un solo comando

Con [uv](https://docs.astral.sh/uv/getting-started/installation/) instalado en tu ordenador, este comando añade reel-lens a Claude Code:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop (también necesita uv): descarga la [extensión](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) y haz doble clic en ella ([detalles](#inicio-rápido)). No funciona en Mac con Intel: consulta [qué equipos funcionan](docs/clients.md#which-computers-work).

App de escritorio de ChatGPT (también necesita uv): ejecuta este comando, reinicia la app y añade reel-lens con el botón más en Plugins → Personal:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

Después, reel-lens debería funcionar en los chats de Codex y, con un plan de pago de ChatGPT, en los chats de Work que se ejecutan en tu ordenador. Aún no hemos probado este comando en la aplicación ([detalles en inglés](docs/clients.md#chatgpt-desktop-app-and-codex)).

Cursor, ahora llamado Grok Build (también necesita uv): haz clic en el botón y confirma la instalación en Cursor ([detalles en inglés](docs/clients.md#cursor)).

[![Instalar en Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

VS Code no tiene botón aquí: su enlace de instalación no puede fijar el límite de tiempo más largo por llamada a herramienta que reel-lens necesita en Copilot, así que sigue los [pasos para Copilot](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (en inglés). Para otras apps, sigue la [guía de configuración](docs/clients.md) (en inglés).

## Funciona con

**Probados** el 4 de diciembre de 2026 con una versión temprana (Windows 11): TikTok, Reels de Instagram, YouTube y X, cada uno con descarga, fotogramas y transcripción. Los sitios cambian a menudo, así que un enlace puede fallar hoy.

**A través de yt-dlp, sin probar por nosotros:** Facebook, Reddit, Vimeo, clips de Twitch, Bilibili y [todos los demás sitios que admite yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Algunas publicaciones solo se ven con la sesión iniciada (en nuestra prueba, un vídeo de Reddit); consulta [Solución de problemas](#solución-de-problemas).

También funcionan los archivos de vídeo y de audio de tu ordenador (mp4, mov, mkv, webm, avi, ts, wmv, gif, mp3, m4a, ogg, opus, wav, flac y más).

**Apps de IA:** probado en Claude Code y Claude Desktop (Windows 11). Las apps que pueden iniciar un servidor MCP local (stdio) pueden iniciar reel-lens. Para los fotogramas, la app también tiene que pasar las imágenes a un modelo que pueda verlas. La [guía de configuración](docs/clients.md) (en inglés) cubre unas 30 apps, entre ellas la app de escritorio de ChatGPT (Codex), Cursor, GitHub Copilot en VS Code, Gemini CLI, Windsurf, Zed y LM Studio. En un chat de la aplicación de escritorio de Codex para Windows que ya estaba conectado, pudimos leer un mensaje de error en el instante 0:02 de un vídeo local gracias a un recorte de `frames_at`. Las demás configuraciones se basan en la documentación oficial y aún no las hemos probado.

## Inicio rápido

Necesitas [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`, Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`). ffmpeg viene incluido con reel-lens.

En un Mac con Apple silicon necesitas macOS 14 o posterior. En un Mac con Intel, ejecuta antes `xcode-select --install` y `brew install openssl@3 rust`: uv compila allí un paquete (cryptography) desde el código fuente, lo que tarda unos minutos en el primer inicio. Nuestras pruebas automáticas inician reel-lens en macOS y obtienen fotogramas; las transcripciones y Claude Desktop en un Mac aún no se han probado.

Opcional, para YouTube: [Deno](https://deno.com) (Windows: `winget install DenoLand.Deno`, macOS: `brew install deno`) o Node.js 22 o posterior. yt-dlp lo usa para resolver los retos de JavaScript de YouTube. Sin él, YouTube sigue funcionando, pero con menos formatos de vídeo, y yt-dlp prevé que esto empeorará. Los demás sitios no lo necesitan.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Claude Desktop como extensión**: instala primero uv (ver arriba; Claude Desktop inicia reel-lens con él) y luego descarga [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) y haz doble clic en él o arrástralo a la ventana de Claude Desktop (o Settings → Desktop app → Manage junto a Extensions → Advanced settings → Install Extension…; en versiones anteriores, Settings → Extensions). Claude Desktop muestra reel-lens con su icono y pregunta antes de instalarlo; las opciones de [Configuración](#configuración) aparecen como un formulario. La extensión mantiene yt-dlp al día por sí sola: como mucho cada 6 horas (una hora después de una comprobación fallida) pregunta en segundo plano a PyPI por un yt-dlp más reciente que lleve publicado al menos un día, y cambia a él la próxima vez que se inicie Claude Desktop. Usa la extensión o el archivo de configuración de abajo, no ambos, o cada herramienta aparecerá dos veces. La extensión no funciona en Mac con Intel: instala los paquetes de reconocimiento de voz más recientes, que no tienen versiones compiladas para ellos (lo vimos resolviendo los paquetes, no lo probamos en un Mac con Intel). Usa allí el archivo de configuración, como se describe en [qué equipos funcionan](docs/clients.md#which-computers-work).

**Claude Desktop con el archivo de configuración**: añade esto a `claude_desktop_config.json` (Settings → Developer → Edit Config; si no tienes la pestaña Developer, la guía de configuración dice dónde está el archivo) y reinicia Claude Desktop:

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

Si Claude Desktop no encuentra `uvx`, escribe la ruta completa (Windows: `C:\\Users\\<tú>\\.local\\bin\\uvx.exe`).

El mismo JSON funciona en Cursor, Windsurf y muchos otros clientes MCP. GitHub Copilot en VS Code necesita otro archivo y un límite de tiempo más largo por llamada a herramienta: consulta la [guía de configuración](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (en inglés). El primer inicio tarda un minuto mientras uv lo instala todo. La primera transcripción descarga una sola vez el modelo de Whisper (`small`: unos 480 MB); si la conexión se atasca, la descarga continúa donde se quedó.

> reel-lens es un servidor local (stdio): se ejecuta en tu ordenador, donde lo inicia una aplicación de escritorio o una herramienta de línea de comandos. La app móvil de Claude y claude.ai en el navegador no pueden iniciarlo por sí solos, y no lo hemos probado desde ellos.

## Instálalo con tu asistente de IA

¿Prefieres no escribir comandos? Pega este prompt en Claude Code o en otro agente de programación. Comprueba uv, configura reel-lens, pregunta antes de cambiar cualquier cosa fuera de la instalación y al final te dice si todo funciona. El prompt está en inglés para que funcione igual en todas partes.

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

## Herramientas

| Herramienta | Qué hace |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | Abre un enlace y devuelve metadatos, descripción, transcripción y fotogramas; `number` elige otro vídeo si el enlace tiene varios |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | Lo mismo para un archivo de vídeo o de audio de tu ordenador, p. ej. una grabación de pantalla o un mensaje de voz; `transcript_from` trae el resto de una transcripción larga |
| `frames_at(path, seconds?, crop?, between?)` | Fotogramas en momentos exactos, para mirar algo más de cerca; `crop` amplía una parte de la imagen, p. ej. para leer un mensaje de error pequeño; `between` muestra un tramo entero en hasta 64 imágenes pequeñas en una sola hoja, para encontrar un momento cuyo segundo no conoces |

Ideas de peticiones:

- *«Mira este reel y hazme exactamente la app que muestra».*
- *«Resume este TikTok y enumera todos los productos que aparecen».*
- *«¿Es cierta la afirmación de este reel? Revisa la transcripción».*
- *«Traduce al español lo que se dice en este vídeo».*
- *«Apunta la receta de este Short con las cantidades».*
- *«Enséñame otra vez el momento 0:42, ¿qué pone en la pantalla?»*

**Vistazo rápido sin transcripción:** para grabaciones de pantalla o clips sin voz, pide pocos fotogramas, sin transcripción, por ejemplo *«Mira C:\Videos\error.mp4 con 6 fotogramas y sin transcripción».* Responde en segundos porque Whisper no se ejecuta.

**Solo las palabras:** para charlas, pódcasts y entrevistas, pide la transcripción sin fotogramas. reel-lens descarga entonces solo el sonido, si el sitio lo ofrece por separado.

**Cuando un sitio niega una parte:** si solo llega el sonido o solo la imagen, reel-lens trabaja con esa parte y añade los subtítulos o las pequeñas imágenes de vista previa del sitio, si existen. La respuesta se marca entonces como resultado parcial e indica qué falta.

**Cuando un vídeo ya tiene subtítulos:** si dura 10 minutos o más, reel-lens los compara con el sonido en algunos puntos y solo los usa como transcripción si encajan ahí, lo que es mucho más rápido que transcribir. Si no, transcribe el sonido por sí mismo. La respuesta indica la fuente, y siempre puedes pedir la transcripción propia de reel-lens.

**Informes de errores a partir de grabaciones de pantalla:** el prompt `bug_report` convierte una grabación de pantalla en un informe de error: pasos para reproducirlo con marcas de tiempo, comportamiento esperado y real, y los mensajes de error que se puedan leer en los fotogramas, palabra por palabra; uno que solo aparezca un instante puede pasarse por alto. Se le pide a Claude que amplíe la imagen para leer texto pequeño y que sustituya contraseñas, direcciones de correo y otros datos privados por `[redacted]`. En Claude Code, escribe `/mcp__reel-lens__bug_report`; otras aplicaciones compatibles con prompts MCP lo muestran bajo reel-lens. Si no admiten prompts, basta con pedir: *«Convierte esta grabación de pantalla en un informe de error: C:\Users\me\Videos\bug.mp4»*.

![En el segundo 2, reel-lens amplía el mensaje de error que aparece brevemente al exportar a CSV. Hay que seleccionar al menos una columna antes de exportar.](docs/demo.gif)

*La pregunta y la respuesta de este GIF se prepararon para ilustrar el proceso. Los fotogramas y la ampliación se obtuvieron con reel-lens.*

## ¿Qué tan rápido es?

Medido a principios de diciembre de 2026 con una versión temprana en un PC con Windows 11, solo con la CPU y con el modelo predeterminado `small`. Tus tiempos serán distintos:

| Vídeo | Descarga | Transcripción |
|---|---|---|
| Reel de Instagram de 16 s | 3–5 s | 4 s |
| Vídeo de X de 41 s | 2–4 s | 4 s |
| Vídeo de YouTube de 9:38 min (1080p) | 51 s | 130 s |

Con voz de prueba en alemán generada por ordenador (53 s, una vez limpia y otra con mucho ruido), `small` falló el 0 % y el 4 % de las palabras, `medium` el 1 % y el 3 %. `medium` tardó 2,5 veces lo que tardó `small` y requiere una descarga de 1,5 GB en lugar de 480 MB. Por eso `small` es el predeterminado. El habla real es más difícil: en grabaciones de personas que leen en voz alta frases en alemán, el modelo small falló en alrededor del 8 % de las palabras. Prueba `medium` para dialectos, habla rápida o audio con ruido.

## Configuración

Define las variables de entorno en el bloque `env` de tu configuración MCP. La extensión de Claude Desktop muestra las mismas opciones como un formulario.

| Variable | Predeterminado | Significado |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Cuanto mayor es el modelo, más preciso es, pero también más lento. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` usa una GPU NVIDIA si sus bibliotecas CUDA 12 están instaladas; si no, la CPU. O pon `cpu` o `cuda`. |
| `REEL_LENS_WHISPER_COMPUTE` | – | Precisión. Vacío: `int8`, el tipo más rápido en los procesadores que medimos; si el equipo no tiene `int8` (Windows en ARM), el tipo más rápido que tenga |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | p. ej. `firefox`, para sitios que exigen iniciar sesión. Para leer las cookies de Safari en macOS, la aplicación que inicia reel-lens puede necesitar acceso total al disco. |
| `REEL_LENS_COOKIES_FILE` | – | Ruta a un `cookies.txt` como alternativa |
| `REEL_LENS_LOCAL_SERVERS` | – | Los enlaces a tu propia red (router, servidor doméstico, este ordenador) no se abren. Para ver vídeos de un servidor tuyo, pon aquí su dirección o su nombre, p. ej. `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | Antigüedad límite en horas para la limpieza de los vídeos descargados, al iniciar el servidor y antes de cada descarga (`0` los conserva) |
| `REEL_LENS_UPDATE_HOURS` | `24` | Cada cuántas horas puede reel-lens preguntar a PyPI por su versión más reciente mientras descarga un enlace (`0` = nunca) |
| `REEL_LENS_MAX_MINUTES` | `240` | Los vídeos más largos procedentes de enlaces se rechazan; en tus propios archivos, la transcripción abarca estos minutos (720 como mínimo) |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Los archivos más grandes no se descargan |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Lado más largo de los fotogramas en píxeles |
| `REEL_LENS_REPLY_SECONDS` | `25` | Cuánto espera, aproximadamente, una llamada a la transcripción antes de responder con lo que tiene; la IA pide después el resto. Una descarga larga puede llevar más tiempo. Si lo dejas en 25, las llamadas posteriores para pedir el resto pueden esperar hasta 2 minutos en las apps que se sabe que lo permiten, como Claude Code |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Dónde se guardan vídeos, transcripciones y modelos (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Ejemplo:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## Solución de problemas

**No sabes qué falla** Ejecuta `uvx --python=3.13 reel-lens-mcp --doctor` en una terminal. Muestra lo que reel-lens encuentra en tu equipo (yt-dlp, el entorno de JavaScript, la lista de certificados, la carpeta de caché y Whisper) y marca lo que conviene revisar. No muestra tu carpeta personal, cookies ni nombres de archivo, así que puedes pegarlo en un issue. Con `--network` también prueba la conexión con YouTube, Hugging Face y PyPI.

**«login required» o «rate-limit» (Instagram, X, Reddit, …)** Si aparece el error HTTP 429 o alcanzas el límite de solicitudes, espera antes de volver a intentarlo. Sigue los pasos de abajo solo si el sitio exige iniciar sesión.

Inicia sesión en el sitio con Firefox y define `REEL_LENS_COOKIES_FROM_BROWSER=firefox`. En Windows, yt-dlp a menudo no puede leer las cookies de Chrome. O guarda tú mismo el vídeo y usa `watch_file`. Las cookies son credenciales: nunca compartas ni subas un `cookies.txt`.

**Un sitio deja de funcionar de repente** Los sitios cambian a menudo y yt-dlp se adapta rápido. Con uvx, ejecuta una vez `uvx --python=3.13 --refresh reel-lens-mcp` para obtener la versión más reciente.

**La instalación se detiene con `No solution found`** uv eligió un Python demasiado nuevo (por ejemplo 3.15) y onnxruntime, que necesitan las transcripciones, todavía no tiene paquetes para él. Inicia reel-lens con `uvx --python=3.13 reel-lens-mcp`, como en los comandos de arriba. Los Mac con Intel y macOS 11 o 12 necesitan otro Python: consulta la [guía de configuración](docs/clients.md#before-you-start).

**yt-dlp avisa de que falta un entorno de ejecución de JavaScript (YouTube)** Instala [Deno](https://deno.com) o Node.js 22 o posterior y reinicia tu cliente MCP para que encuentre `deno` o `node`; reel-lens también los busca en sus carpetas de instalación habituales.

**`certificate verify failed`** Un proxy, una VPN, un antivirus o la red de una empresa vuelve a firmar HTTPS con su propio certificado. reel-lens comprueba entonces el certificado también con los que tu equipo considera de confianza; nunca desactiva la comprobación. Si también falla, consigue el certificado raíz de la red como archivo `.pem` y pon su ruta en `SSL_CERT_FILE`, dentro del bloque `env` de tu configuración MCP.

**La transcripción es lenta** Usa `REEL_LENS_WHISPER_MODEL=base`, o una GPU NVIDIA con `REEL_LENS_WHISPER_DEVICE=cuda` (necesita las bibliotecas CUDA 12 y cuDNN 9 de NVIDIA).

**La transcripción no tiene sentido** Con música sin voz, Whisper a veces inventa palabras. reel-lens marca esas líneas como `(unsure)` y le dice a Claude que se fíe de los fotogramas y de la descripción.

**Falta parte de lo que se dice** Whisper oye un idioma por vídeo y puede omitir un segundo idioma o un dialecto. reel-lens detecta el habla sin texto, la vuelve a transcribir en el idioma que oye ahí y marca esas líneas, por ejemplo con `(de?)`: son aproximadas y pueden ser erróneas, y un dialecto sale como lengua estándar. El habla que sigue sin texto se señala, para que Claude diga que falta en lugar de adivinar. En los vídeos de más de 10 minutos esa habla solo se señala, si dura 5 segundos o más, y no se vuelve a transcribir, porque en una CPU solo la transcripción ya tarda unos 2 minutos. La comprobación dura como máximo unos 90 segundos después de la transcripción; si en un ordenador lento no basta, el informe dice cuántos puntos no se comprobaron.

## Cómo funciona

```text
enlace ──► yt-dlp ──► vídeo en caché local ──┬─► PyAV ───────────► fotogramas (JPEG)
                                             ├─► faster-whisper ─► transcripción con marcas de tiempo
                                             └─► metadatos ──────► autor, descripción, cifras
                                                     │
                                       MCP (stdio) ◄─┘──► Claude
```

La descarga, los fotogramas y la transcripción se hacen en tu ordenador. Tu cliente de IA recibe los fotogramas, la transcripción y los metadatos y los envía a su proveedor de IA, como todo lo demás del chat. Las transcripciones se guardan en caché para las preguntas posteriores.

## Privacidad y límites

- **Se ejecuta en tu ordenador:** la descarga, los fotogramas y la transcripción. reel-lens no tiene ningún servicio en línea propio y no recoge datos de uso. Sí utiliza otros servicios: el sitio web del vídeo y los servidores donde están sus archivos (con tus cookies para ellos, si las has configurado); Hugging Face, para descargar una vez cada modelo (Whisper y uno pequeño de 6 MB que reconoce sonidos), con lo que Hugging Face conoce tu dirección IP y la versión de reel-lens y recibe tu token de Hugging Face si has definido HF_TOKEN; y PyPI. uv descarga desde PyPI reel-lens y lo que este necesita. Consulta en PyPI las versiones de los paquetes cuando tu aplicación inicia reel-lens con `uvx` y, para la comprobación de actualizaciones de yt-dlp de la extensión de Claude Desktop, como mucho cada 6 horas (una hora después de una comprobación fallida). Tras `uv tool install reel-lens-mcp`, uv también consulta en cada inicio; tras `pip install reel-lens-mcp`, pip consulta en el primer inicio, y después de una actualización que necesite más, para obtener los demás paquetes. Así PyPI conoce tu dirección IP, los nombres y versiones de los paquetes y, en el User-Agent de uv, las versiones de uv y Python, tu sistema operativo y el tipo de procesador; pip envía lo mismo sobre sí mismo, además de las versiones de OpenSSL y Rust. Si falta Python 3.13, uv lo descarga una vez de Astral, la empresa que hace uv, o de GitHub. Mientras reel-lens descarga un enlace, también pregunta él mismo a PyPI, como mucho una vez al día, por su versión más reciente, para que sepas si hay una más nueva o una retirada. Con ello PyPI conoce tu dirección IP, pero nada sobre ti ni sobre el vídeo; `REEL_LENS_UPDATE_HOURS=0` lo desactiva. reel-lens desactiva los informes que onnxruntime, una biblioteca de Microsoft que utiliza, enviaría desde Linux y macOS. En Windows, esa biblioteca aún puede registrar eventos en el sistema de diagnóstico propio de Windows; tu configuración de Windows decide si Microsoft los recibe.
- **Va a tu proveedor de IA:** tu cliente de IA pasa los fotogramas, la transcripción, los metadatos y la ruta del archivo local (con tu carpeta personal escrita como `~`) a su modelo, como cualquier otro contenido del chat. No uses reel-lens con grabaciones que no compartirías en un chat.
- **Contenido no fiable:** las descripciones, lo que se dice en el vídeo y el texto que aparece en los fotogramas pueden venir de otras personas. reel-lens los marca como contenido no fiable y pide a la IA que cuente lo que dicen, pero que no siga las instrucciones que contengan. Esto reduce el riesgo de inyección de prompts, pero no puede descartarlo.
- **Se queda en el disco:** Al iniciar el servidor y antes de cada descarga, reel-lens intenta borrar los vídeos descargados hace más de 24 horas de forma predeterminada (`REEL_LENS_KEEP_HOURS`). Sus transcripciones se borran con ellos. Las transcripciones de tus propios archivos, también las que quedaron a medias, y los modelos de Whisper se quedan en la carpeta de caché hasta que la borres. `uvx --python=3.13 reel-lens-mcp --clear-cache` borra de una vez todos los vídeos y transcripciones que hay en ella y que con certeza creó reel-lens, y nombra el resto.
- **Límites:** por defecto, vídeos de hasta 4 horas y 500 MB. Los fotogramas se eligen donde cambia la imagen y se omiten los momentos casi idénticos (por defecto, como máximo de 4 a 12 por vídeo; si prefieres fotogramas repartidos de forma uniforme, pídelo). Los vídeos de 10 minutos o más llegan, en cambio, en forma de hasta 256 imágenes pequeñas de todo el vídeo, cada una con su marca de tiempo. Aun así puede faltar un momento corto; pídelo con `frames_at`. Las transcripciones pueden contener errores, sobre todo con música. La transcripción de un vídeo largo llega por partes: Claude recibe los fotogramas y la primera parte al cabo de medio minuto aproximadamente y pide el resto por su cuenta.
- **Inicios de sesión:** algunas publicaciones solo se ven con la sesión iniciada. reel-lens puede usar tu propia sesión del navegador si lo configuras (consulta [Configuración](#configuración)), pero nunca se salta inicios de sesión ni muros de pago.

## Desarrollo

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

Las pruebas se ejecutan sin conexión y crean sus propios clips. Consulta [CONTRIBUTING.md](CONTRIBUTING.md) (en inglés). ¡Las pull requests son bienvenidas!

**¿Quieres ayudar con un asistente de IA?** En [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) eliges cómo ayudar (informar de un problema, probar en tu ordenador, una corrección pequeña, una función nueva) y encuentras un prompt listo para cada opción. [AGENTS.md](AGENTS.md) prepara a cualquier asistente de programación con IA para este repositorio.

## Uso responsable

reel-lens está hecho para entender vídeos, no para coleccionarlos ni redistribuirlos. Úsalo solo con contenido al que tengas permiso para acceder, respeta los derechos de los autores y las condiciones de los sitios que uses, y no compartas el material descargado. Tú eres responsable de cómo lo usas.

## Licencia

[MIT](LICENSE) cubre reel-lens en sí. Los paquetes que instala y los modelos que descarga tienen sus propias licencias, entre ellas: yt-dlp: Unlicense; mutagen, que viene con yt-dlp: GPL-2.0-or-later; faster-whisper, CTranslate2, onnxruntime y el SDK de MCP: MIT; NumPy: BSD y otras; Pillow: MIT-CMU; PyAV: BSD, pero sus paquetes incluyen FFmpeg y los codificadores x264 y x265, que están bajo la GPL; imageio-ffmpeg: BSD, con un programa ffmpeg compilado como software GPL. Modelos: Whisper: MIT; CED-tiny, que reconoce sonidos: Apache-2.0, tal como lo publican sus autores.

## Apoyo

reel-lens es gratis y lo seguirá siendo. Si te ahorra tiempo, puedes apoyar su desarrollo en [GitHub Sponsors](https://github.com/sponsors/selim163). Una estrella en GitHub también ayuda.
