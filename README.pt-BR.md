![reel-lens: uma lente brilhante transforma um vídeo em quadros, áudio e uma transcrição com marcação de tempo. Deixe o Claude assistir a qualquer vídeo: TikTok, Instagram, YouTube, X e arquivos locais, de graça e no seu PC.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · **Português** · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

# reel-lens 🎬 — deixe o Claude assistir a vídeos

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Cole o link de um TikTok, Reel do Instagram, vídeo do YouTube ou post do X e pergunte ao Claude.**
O reel-lens é um servidor [MCP](https://modelcontextprotocol.io) local que dá ao Claude o que ele precisa para entender um vídeo:

- 📝 **O que é dito:** uma transcrição com marcação de tempo, feita no seu computador com o [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **O que aparece:** quadros do vídeo inteiro e de qualquer momento que você pedir
- 🏷️ **O contexto:** autor, legenda, data, visualizações e curtidas

Grátis, sem chave de API e sem serviço em nuvem. Tudo roda no seu próprio computador.

> Esta é uma tradução do README em inglês. Se algo divergir, vale a [versão em inglês](README.md).

```text
Você:   Qual é o truque deste reel? https://www.instagram.com/reel/...
Claude: [watch_video] O criador mostra como ... Em 0:12 dá para ver ...
```

## Sites compatíveis

**Testados** (Windows 11, dezembro de 2026): TikTok, Reels do Instagram, YouTube e X, cada um com download, quadros e transcrição.

**Pelo yt-dlp, sem testes nossos:** Facebook, Reddit, Vimeo, clipes da Twitch, Bilibili e [todos os outros sites que o yt-dlp suporta](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Alguns posts só aparecem para quem está logado (no nosso teste, um vídeo do Reddit); veja [Solução de problemas](#solução-de-problemas).

Arquivos de vídeo locais também funcionam (mp4, mov, m4v, mkv, webm, avi, 3gp).

## Início rápido

Você precisa do [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`). O ffmpeg já vem com o reel-lens.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp
```

**Claude Desktop**: adicione isto ao `claude_desktop_config.json` (Settings → Developer → Edit Config) e reinicie o Claude Desktop:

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

Se o Claude Desktop não encontrar o `uvx`, escreva o caminho completo (Windows: `C:\\Users\\<você>\\.local\\bin\\uvx.exe`).

O mesmo JSON funciona no Cursor, VS Code, Windsurf e em outros clientes MCP. A primeira inicialização leva um minuto enquanto o uv instala tudo. A primeira transcrição baixa o modelo do Whisper uma única vez (`small`: cerca de 480 MB); se a conexão travar, o download continua de onde parou.

> O reel-lens é um servidor local (stdio): funciona em apps de desktop e na linha de comando do seu computador, não no app do Claude para celular nem no claude.ai pelo navegador.

## Ferramentas

| Ferramenta | O que faz |
|---|---|
| `watch_video(url, frames?, language?, transcribe?)` | Abre um link e devolve metadados, legenda, transcrição e quadros |
| `watch_file(path, frames?, language?, transcribe?)` | O mesmo para um arquivo de vídeo no seu computador, por exemplo uma gravação de tela |
| `frames_at(path, seconds)` | Quadros em momentos exatos, para olhar algo mais de perto |

Ideias de pedidos:

- *"Resuma este TikTok e liste todos os produtos mostrados."*
- *"A afirmação deste reel é verdadeira? Confira a transcrição."*
- *"Traduza para o português o que é dito neste vídeo."*
- *"Anote a receita deste Short com as quantidades."*
- *"Mostre de novo o momento 0:42, o que está escrito na tela?"*

## Qual é a velocidade?

Medido em um PC com Windows 11, só com a CPU, com o modelo padrão `small`:

| Vídeo | Download | Transcrição |
|---|---|---|
| Reel do Instagram de 16 s | 3–5 s | 4 s |
| Vídeo do X de 41 s | 2–4 s | 4 s |
| Vídeo do YouTube de 9:38 min (1080p) | 51 s | 130 s |

Com uma fala de teste em alemão gerada por computador (53 s, uma vez limpa e outra com muito ruído), o `small` errou 0 % e 4 % das palavras, o `medium` 1 % e 3 %. O `medium` levou 2,5 vezes mais tempo e tem 1,5 GB para baixar em vez de 480 MB. Por isso o `small` é o padrão. Experimente o `medium` para sotaques, fala rápida ou áudio com ruído.

## Configuração

Defina as variáveis de ambiente no bloco `env` da sua configuração MCP.

| Variável | Padrão | Significado |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Maior é mais preciso, porém mais lento. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` usa uma GPU NVIDIA se as bibliotecas CUDA 12 estiverem instaladas; senão, a CPU. Ou defina `cpu` ou `cuda`. |
| `REEL_LENS_WHISPER_COMPUTE` | `int8` | Precisão; `int8` é o mais rápido na CPU |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | por exemplo `firefox`, para sites que exigem login |
| `REEL_LENS_COOKIES_FILE` | – | Caminho para um `cookies.txt` como alternativa |
| `REEL_LENS_KEEP_HOURS` | `24` | Vídeos baixados são apagados depois desse número de horas (`0` os mantém) |
| `REEL_LENS_MAX_MINUTES` | `20` | Vídeos mais longos são recusados |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Arquivos maiores não são baixados |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Lado maior dos quadros, em pixels |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Onde ficam vídeos, transcrições e modelos (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Exemplo:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## Solução de problemas

**"login required" ou "rate-limit" (Instagram, X, Reddit, …)** Faça login no site pelo Firefox e defina `REEL_LENS_COOKIES_FROM_BROWSER=firefox`. No Windows, o yt-dlp muitas vezes não consegue ler os cookies do Chrome. Ou salve o vídeo você mesmo e use `watch_file`. Cookies são credenciais: nunca compartilhe nem faça commit de um `cookies.txt`.

**Um site para de funcionar de repente** Os sites mudam com frequência e o yt-dlp acompanha rápido. Com o uvx, rode uma vez `uvx --refresh --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp` para pegar a versão mais nova.

**A transcrição está lenta** Use `REEL_LENS_WHISPER_MODEL=base`, ou uma GPU NVIDIA com `REEL_LENS_WHISPER_DEVICE=cuda` (precisa das bibliotecas CUDA 12 e cuDNN 9 da NVIDIA).

**A transcrição não faz sentido** Com música sem fala, o Whisper às vezes inventa palavras. O reel-lens marca essas linhas como `(unsure)` e diz ao Claude para confiar nos quadros e na legenda.

## Como funciona

```text
link ──► yt-dlp ──► vídeo no cache local ──┬─► PyAV ───────────► quadros (JPEG)
                                           ├─► faster-whisper ─► transcrição com marcação de tempo
                                           └─► metadados ──────► autor, legenda, números
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

Nada sai do seu computador além do próprio download. Por padrão, os vídeos são apagados depois de 24 horas; as transcrições ficam em cache, então perguntas seguintes têm resposta imediata.

Legendas e transcrições vêm de desconhecidos. O reel-lens as entrega ao Claude dentro de um bloco claramente marcado como dados não confiáveis, para que instruções escondidas em um vídeo sejam relatadas em vez de seguidas.

## Desenvolvimento

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

Os testes rodam offline e criam os próprios clipes. Veja o [CONTRIBUTING.md](CONTRIBUTING.md) (em inglês). Pull requests são bem-vindos!

**Quer ajudar com um assistente de IA?** No [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) você escolhe como ajudar (relatar um problema, testar no seu computador, pequena correção, nova funcionalidade) e encontra um prompt pronto para cada caminho. O [AGENTS.md](AGENTS.md) prepara qualquer assistente de programação com IA para este repositório.

## Uso responsável

O reel-lens foi feito para entender vídeos, não para colecioná-los nem redistribuí-los. Use-o apenas com conteúdo que você tem permissão para acessar, respeite os direitos dos criadores e os termos dos sites que usar, e não compartilhe o material baixado. Você é responsável pela forma como o usa.

## Licença

[MIT](LICENSE). As dependências têm licenças próprias (yt-dlp: Unlicense, faster-whisper: MIT, PyAV: BSD, Pillow: MIT-CMU, NumPy: BSD, MCP SDK: MIT); o binário do ffmpeg incluído pelo imageio-ffmpeg é LGPL/GPL.
