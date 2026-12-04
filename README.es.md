![reel-lens: una lente luminosa convierte un vídeo en fotogramas, audio y una transcripción con marcas de tiempo. Deja que Claude vea cualquier vídeo: TikTok, Instagram, YouTube, X y archivos locales, gratis y en tu PC.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · **Español** · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

# reel-lens 🎬 — deja que Claude vea vídeos

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Pega el enlace de un TikTok, un Reel de Instagram, un vídeo de YouTube o una publicación de X y pregúntale a Claude.**
reel-lens es un servidor [MCP](https://modelcontextprotocol.io) local que le da a Claude lo que necesita para entender un vídeo:

- 📝 **Lo que se dice:** una transcripción con marcas de tiempo, creada en tu equipo con [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **Lo que se ve:** fotogramas de todo el vídeo y de cualquier momento que pidas
- 🏷️ **El contexto:** autor, descripción, fecha, visualizaciones y «me gusta»

Gratis, sin claves de API y sin servicio en la nube. Todo se ejecuta en tu propio ordenador.

> Esta es una traducción del README en inglés. Si algo no coincide, vale la [versión en inglés](README.md).

```text
Tú:     ¿Cuál es el truco de este reel? https://www.instagram.com/reel/...
Claude: [watch_video] El creador muestra cómo ... En 0:12 se ve ...
```

## Sitios compatibles

**Probados** (Windows 11, diciembre de 2026): TikTok, Reels de Instagram, YouTube y X, cada uno con descarga, fotogramas y transcripción.

**A través de yt-dlp, sin probar por nosotros:** Facebook, Reddit, Vimeo, clips de Twitch, Bilibili y [todos los demás sitios que admite yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Algunas publicaciones solo se ven con la sesión iniciada (en nuestra prueba, un vídeo de Reddit); consulta [Solución de problemas](#solución-de-problemas).

También funcionan los archivos de vídeo locales (mp4, mov, m4v, mkv, webm, avi, 3gp).

## Inicio rápido

Necesitas [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`). ffmpeg viene incluido con reel-lens.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp
```

**Claude Desktop**: añade esto a `claude_desktop_config.json` (Settings → Developer → Edit Config) y reinicia Claude Desktop:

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

Si Claude Desktop no encuentra `uvx`, escribe la ruta completa (Windows: `C:\\Users\\<tú>\\.local\\bin\\uvx.exe`).

El mismo JSON funciona en Cursor, VS Code, Windsurf y otros clientes MCP. El primer inicio tarda un minuto mientras uv lo instala todo. La primera transcripción descarga una sola vez el modelo de Whisper (`small`: unos 480 MB); si la conexión se atasca, la descarga continúa donde se quedó.

> reel-lens es un servidor local (stdio): funciona en aplicaciones de escritorio y en la línea de comandos de tu ordenador, no en la app móvil de Claude ni en claude.ai en el navegador.

## Herramientas

| Herramienta | Qué hace |
|---|---|
| `watch_video(url, frames?, language?, transcribe?)` | Abre un enlace y devuelve metadatos, descripción, transcripción y fotogramas |
| `watch_file(path, frames?, language?, transcribe?)` | Lo mismo para un archivo de vídeo de tu ordenador, p. ej. una grabación de pantalla |
| `frames_at(path, seconds)` | Fotogramas en momentos exactos, para mirar algo más de cerca |

Ideas de peticiones:

- *«Resume este TikTok y enumera todos los productos que aparecen.»*
- *«¿Es cierta la afirmación de este reel? Revisa la transcripción.»*
- *«Traduce al español lo que se dice en este vídeo.»*
- *«Apunta la receta de este Short con las cantidades.»*
- *«Enséñame otra vez el momento 0:42, ¿qué pone en la pantalla?»*

## ¿Qué tan rápido es?

Medido en un PC con Windows 11, solo con la CPU y con el modelo predeterminado `small`:

| Vídeo | Descarga | Transcripción |
|---|---|---|
| Reel de Instagram de 16 s | 3–5 s | 4 s |
| Vídeo de X de 41 s | 2–4 s | 4 s |
| Vídeo de YouTube de 9:38 min (1080p) | 51 s | 130 s |

Con voz de prueba en alemán generada por ordenador (53 s, una vez limpia y otra con mucho ruido), `small` falló el 0 % y el 4 % de las palabras, `medium` el 1 % y el 3 %. `medium` tardó 2,5 veces más y es una descarga de 1,5 GB en lugar de 480 MB. Por eso `small` es el predeterminado. Prueba `medium` para dialectos, habla rápida o audio con ruido.

## Configuración

Define las variables de entorno en el bloque `env` de tu configuración MCP.

| Variable | Predeterminado | Significado |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Más grande es más preciso, pero más lento. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` usa una GPU NVIDIA si sus bibliotecas CUDA 12 están instaladas; si no, la CPU. O pon `cpu` o `cuda`. |
| `REEL_LENS_WHISPER_COMPUTE` | `int8` | Precisión; `int8` es lo más rápido en CPU |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | p. ej. `firefox`, para sitios que exigen iniciar sesión |
| `REEL_LENS_COOKIES_FILE` | – | Ruta a un `cookies.txt` como alternativa |
| `REEL_LENS_KEEP_HOURS` | `24` | Los vídeos descargados se borran tras estas horas (`0` los conserva) |
| `REEL_LENS_MAX_MINUTES` | `20` | Los vídeos más largos se rechazan |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Los archivos más grandes no se descargan |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Lado más largo de los fotogramas en píxeles |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Dónde se guardan vídeos, transcripciones y modelos (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Ejemplo:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## Solución de problemas

**«login required» o «rate-limit» (Instagram, X, Reddit, …)** Inicia sesión en el sitio con Firefox y define `REEL_LENS_COOKIES_FROM_BROWSER=firefox`. En Windows, yt-dlp a menudo no puede leer las cookies de Chrome. O guarda tú mismo el vídeo y usa `watch_file`. Las cookies son credenciales: nunca compartas ni subas un `cookies.txt`.

**Un sitio deja de funcionar de repente** Los sitios cambian a menudo y yt-dlp se adapta rápido. Con uvx, ejecuta una vez `uvx --refresh --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp` para obtener la versión más reciente.

**La transcripción es lenta** Usa `REEL_LENS_WHISPER_MODEL=base`, o una GPU NVIDIA con `REEL_LENS_WHISPER_DEVICE=cuda` (necesita las bibliotecas CUDA 12 y cuDNN 9 de NVIDIA).

**La transcripción no tiene sentido** Con música sin voz, Whisper a veces inventa palabras. reel-lens marca esas líneas como `(unsure)` y le dice a Claude que se fíe de los fotogramas y de la descripción.

## Cómo funciona

```text
enlace ──► yt-dlp ──► vídeo en caché local ──┬─► PyAV ───────────► fotogramas (JPEG)
                                             ├─► faster-whisper ─► transcripción con marcas de tiempo
                                             └─► metadatos ──────► autor, descripción, cifras
                                                     │
                                       MCP (stdio) ◄─┘──► Claude
```

Nada sale de tu equipo salvo la propia descarga. Por defecto, los vídeos se borran a las 24 horas; las transcripciones se guardan en caché para que las preguntas siguientes sean instantáneas.

Las descripciones y transcripciones vienen de desconocidos. reel-lens se las entrega a Claude dentro de un bloque claramente marcado como datos no fiables, para que las instrucciones escondidas en un vídeo se comuniquen en lugar de seguirse.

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

[MIT](LICENSE). Las dependencias tienen sus propias licencias (yt-dlp: Unlicense, faster-whisper: MIT, PyAV: BSD, Pillow: MIT-CMU, NumPy: BSD, MCP SDK: MIT); el binario de ffmpeg que incluye imageio-ffmpeg es LGPL/GPL.
