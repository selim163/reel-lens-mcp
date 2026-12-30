![reel-lens: uma lente brilhante transforma um vídeo em quadros, áudio e uma transcrição com marcação de tempo. Deixe o Claude assistir a qualquer vídeo: TikTok, Instagram, YouTube, X e arquivos locais, de graça e no seu PC.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · **Português** · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 — deixe o Claude e outros assistentes de IA assistirem a vídeos

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Cole o link de um vídeo. Seu assistente de IA assiste e põe a mão na massa.**
Transforme TikToks, Reels do Instagram, vídeos do YouTube e gravações de tela em código, relatórios de bug, receitas e anotações. Grátis e de código aberto, sem chave de API: o download, os quadros e a transcrição acontecem no seu próprio computador.

> Esta é uma tradução do README em inglês. Se algo divergir, vale a [versão em inglês](README.md).

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
Você:   Assista a este reel e crie para mim exatamente o app que ele mostra: https://www.instagram.com/reel/...
Claude: [watch_video] O reel mostra um app de hábitos com uma grade semanal e um contador de sequência.
        Em 0:12 um hábito é adicionado e em 0:27 o modo escuro é ativado. Aqui está o app: ...
```

*Um exemplo para mostrar como funciona, não uma conversa gravada.*

## O que dá para fazer com ele

- 🛠️ **Criar o que um vídeo mostra:** cole a demo de um app ou um tutorial de programação e peça *"Assista a isto e crie o mesmo app para mim."* O Claude vê o que acontece na tela e pode dar zoom no código.
- 🐞 **Transformar uma gravação de tela em relatório de bug:** passos para reproduzir com marcações de tempo e as mensagens de erro que der para ler, ao pé da letra.
- 🍳 **Tirar o que importa de um reel:** uma receita com as quantidades, um plano de treino, um resumo, uma tradução ou uma checagem de fatos.

[Exemplos de prompts para copiar e usar com seus vídeos (em inglês)](docs/examples.md)

O reel-lens é um servidor [MCP](https://modelcontextprotocol.io) local que dá ao Claude o que ele precisa para entender um vídeo:

- 📝 **O que é dito:** uma transcrição com marcação de tempo, feita no seu computador com o [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **O que aparece:** um quadro por cena do vídeo inteiro e de qualquer momento que você pedir
- 🏷️ **O contexto:** autor, legenda, data, visualizações e curtidas

## Instalação com um comando

Com o [uv](https://docs.astral.sh/uv/getting-started/installation/) instalado no computador, este comando adiciona o reel-lens ao Claude Code:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop (também precisa do uv): baixe a [extensão](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) e dê um clique duplo nela ([detalhes](#início-rápido)). Não funciona em Macs Intel: veja [quais computadores funcionam](docs/clients.md#which-computers-work).

App de desktop do ChatGPT (também precisa do uv): rode este comando, reinicie o app e adicione o reel-lens com o botão de mais em Plugins → Personal:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

Depois disso, o reel-lens deve funcionar nos chats do Codex e, em um plano pago do ChatGPT, nos chats do Work que rodam no seu computador. Ainda não testamos este comando no aplicativo ([detalhes em inglês](docs/clients.md#chatgpt-desktop-app-and-codex)).

Cursor, agora chamado Grok Build (também precisa do uv): clique no botão e confirme a instalação no Cursor ([detalhes em inglês](docs/clients.md#cursor)).

[![Instalar no Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

O VS Code não tem botão aqui: o link de instalação dele não consegue definir o limite de tempo maior por chamada de ferramenta de que o reel-lens precisa no Copilot, então siga os [passos para o Copilot](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (em inglês). Para outros apps, siga o [guia de configuração](docs/clients.md) (em inglês).

## Funciona com

**Testados** em 4 de dezembro de 2026 com uma versão inicial (Windows 11): TikTok, Reels do Instagram, YouTube e X, cada um com download, quadros e transcrição. Os sites mudam com frequência, então um link pode falhar hoje.

**Pelo yt-dlp, sem testes nossos:** Facebook, Reddit, Vimeo, clipes da Twitch, Bilibili e [todos os outros sites que o yt-dlp suporta](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Alguns posts só aparecem para quem está logado (no nosso teste, um vídeo do Reddit); veja [Solução de problemas](#solução-de-problemas).

Arquivos de vídeo e áudio no seu computador também funcionam (mp4, mov, mkv, webm, avi, ts, wmv, gif, mp3, m4a, ogg, opus, wav, flac e outros).

**Apps de IA:** testado no Claude Code e no Claude Desktop (Windows 11). Apps que conseguem iniciar um servidor MCP local (stdio) conseguem iniciar o reel-lens. Para os quadros, o app também precisa passar as imagens a um modelo que consiga vê-las. O [guia de configuração](docs/clients.md) (em inglês) cobre cerca de 30 apps, entre eles o app de desktop do ChatGPT (Codex), Cursor, GitHub Copilot no VS Code, Gemini CLI, Windsurf, Zed e LM Studio. Em uma conversa já conectada no aplicativo Codex para Windows, conseguimos ler uma mensagem de erro em 0:02 de um vídeo local usando um recorte gerado por `frames_at`. As demais configurações seguem a documentação dos fabricantes e ainda não foram testadas.

## Início rápido

Você precisa do [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`, Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`). O ffmpeg já vem com o reel-lens.

Em um Mac com Apple silicon, você precisa do macOS 14 ou mais recente. Em um Mac Intel, rode antes `xcode-select --install` e `brew install openssl@3 rust`: o uv compila ali um pacote (cryptography) a partir do código-fonte, o que leva alguns minutos no primeiro início. Nossos testes automáticos iniciam o reel-lens no macOS e obtêm quadros; as transcrições e o Claude Desktop em um Mac ainda não foram testados.

Opcional, para o YouTube: [Deno](https://deno.com) (Windows: `winget install DenoLand.Deno`, macOS: `brew install deno`) ou o Node.js 22 ou mais recente. O yt-dlp usa um deles para resolver os desafios de JavaScript do YouTube. Sem ele o YouTube continua funcionando, mas com menos formatos de vídeo, e o yt-dlp prevê que isso vai piorar. Os outros sites não precisam dele.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Claude Desktop como extensão**: instale o uv antes (veja acima; o Claude Desktop inicia o reel-lens com ele) e depois baixe o [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) e clique duas vezes nele ou arraste-o para a janela do Claude Desktop (ou Settings → Desktop app → Manage ao lado de Extensions → Advanced settings → Install Extension…; em versões antigas, Settings → Extensions). O Claude Desktop mostra o reel-lens com o ícone dele e pergunta antes de instalar; as opções de [Configuração](#configuração) viram um formulário. A extensão mantém o yt-dlp atualizado sozinha: no máximo a cada 6 horas (uma hora depois de uma verificação que falhou), ela pergunta em segundo plano ao PyPI se há um yt-dlp mais novo publicado há pelo menos um dia, e muda para ele na próxima vez que o Claude Desktop iniciar. Use a extensão ou o arquivo de configuração abaixo, não os dois, senão cada ferramenta aparece duas vezes. A extensão não funciona em Macs Intel: ela instala os pacotes de reconhecimento de fala mais recentes, que não têm versões compiladas para esses computadores (verificado resolvendo os pacotes, não testado em um Mac Intel). Nesses casos, use o arquivo de configuração, como descrito em [quais computadores funcionam](docs/clients.md#which-computers-work).

**Claude Desktop com o arquivo de configuração**: adicione isto ao `claude_desktop_config.json` (Settings → Developer → Edit Config; se você não tiver a aba Developer, o guia de configuração diz onde fica o arquivo) e reinicie o Claude Desktop:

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

Se o Claude Desktop não encontrar o `uvx`, escreva o caminho completo (Windows: `C:\\Users\\<você>\\.local\\bin\\uvx.exe`).

O mesmo JSON funciona no Cursor, no Windsurf e em muitos outros clientes MCP. O GitHub Copilot no VS Code precisa de outro arquivo e de um limite de tempo maior por chamada de ferramenta: veja o [guia de configuração](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (em inglês). A primeira inicialização leva um minuto enquanto o uv instala tudo. A primeira transcrição baixa o modelo do Whisper uma única vez (`small`: cerca de 480 MB); se a conexão travar, o download continua de onde parou.

> O reel-lens é um servidor local (stdio): ele roda no seu computador, iniciado ali por um app de desktop ou uma ferramenta de linha de comando. O app do Claude para celular e o claude.ai pelo navegador não conseguem iniciá-lo sozinhos, e não o testamos a partir deles.

## Instale com o seu assistente de IA

Prefere não digitar comandos? Cole este prompt no Claude Code ou em outro agente de programação. Ele verifica o uv, configura o reel-lens, pergunta antes de mudar qualquer coisa fora da instalação e diz no final se tudo funciona. O prompt fica em inglês para funcionar igual em qualquer lugar.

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

## Ferramentas

| Ferramenta | O que faz |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | Abre um link e devolve metadados, legenda, transcrição e quadros; `number` escolhe outro vídeo quando o link tem vários |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | O mesmo para um arquivo de vídeo ou áudio no seu computador, por exemplo uma gravação de tela ou uma mensagem de voz; `transcript_from` traz o restante de uma transcrição longa |
| `frames_at(path, seconds?, crop?, between?)` | Quadros em momentos exatos, para olhar algo mais de perto; `crop` amplia uma parte da imagem, por exemplo para ler uma mensagem de erro pequena; `between` mostra um trecho inteiro em até 64 imagens pequenas em uma só folha, para achar um momento cujo segundo você não sabe |

Ideias de pedidos:

- *"Assista a este reel e crie para mim exatamente o app que ele mostra."*
- *"Resuma este TikTok e liste todos os produtos mostrados."*
- *"A afirmação deste reel é verdadeira? Confira a transcrição."*
- *"Traduza para o português o que é dito neste vídeo."*
- *"Anote a receita deste Short com as quantidades."*
- *"Mostre de novo o momento 0:42, o que está escrito na tela?"*

**Olhada rápida sem transcrição:** para gravações de tela ou clipes sem fala, peça poucos quadros, sem transcrição, por exemplo *"Veja C:\Videos\erro.mp4 com 6 quadros e sem transcrição."* A resposta vem em segundos porque o Whisper não roda.

**Só as palavras:** para palestras, podcasts e entrevistas, peça a transcrição sem quadros. O reel-lens baixa então só o som, quando o site o oferece separadamente.

**Quando um site recusa uma parte:** se chegar só o som ou só a imagem, o reel-lens trabalha com essa parte e acrescenta as legendas ou as pequenas imagens de prévia do site, quando existirem. A resposta é então marcada como resultado parcial e diz o que falta.

**Quando um vídeo já tem legendas:** se ele tiver 10 minutos ou mais, o reel-lens as compara com o som em alguns pontos e só as usa como transcrição se elas combinarem ali, o que é bem mais rápido do que transcrever. Caso contrário, ele mesmo transcreve o som. A resposta informa a fonte, e você sempre pode pedir a transcrição feita pelo próprio reel-lens.

**Relatórios de bug a partir de gravações de tela:** o prompt `bug_report` transforma uma gravação de tela em um relatório de bug: passos para reproduzir com marcações de tempo, comportamento esperado e real, e as mensagens de erro que puderem ser lidas nos quadros, palavra por palavra; uma que apareça só por um instante pode passar despercebida. O Claude é instruído a ampliar a imagem para ler textos pequenos e a substituir senhas, endereços de e-mail e outros dados privados por `[redacted]`. No Claude Code, digite `/mcp__reel-lens__bug_report`; outros apps compatíveis com prompts MCP o mostram em reel-lens. Sem suporte a prompts, basta pedir: *"Transforme esta gravação de tela em um relatório de bug: C:\Users\me\Videos\bug.mp4"*.

![Em 0:02, o reel-lens amplia a mensagem de erro que aparece por um instante ao exportar para CSV. É preciso selecionar pelo menos uma coluna antes de exportar.](docs/demo.gif)

*A pergunta e a resposta deste GIF foram preparadas para ilustrar o uso da ferramenta. Os quadros do vídeo e o detalhe ampliado vieram do reel-lens.*

## Qual é a velocidade?

Medido no início de dezembro de 2026 com uma versão inicial em um PC com Windows 11, só com a CPU, com o modelo padrão `small`. Os seus tempos serão diferentes:

| Vídeo | Download | Transcrição |
|---|---|---|
| Reel do Instagram de 16 s | 3–5 s | 4 s |
| Vídeo do X de 41 s | 2–4 s | 4 s |
| Vídeo do YouTube de 9:38 min (1080p) | 51 s | 130 s |

Com uma fala de teste em alemão gerada por computador (53 s, uma vez limpa e outra com muito ruído), o `small` errou 0 % e 4 % das palavras, o `medium` 1 % e 3 %. O `medium` levou 2,5 vezes o tempo do `small` e exige um download de 1,5 GB em vez de 480 MB. Por isso o `small` é o padrão. A fala real é mais difícil: em gravações de pessoas lendo frases em alemão em voz alta, o modelo small errou cerca de 8 % das palavras. Experimente o `medium` para dialetos, fala rápida ou áudio com ruído.

## Configuração

Defina as variáveis de ambiente no bloco `env` da sua configuração MCP. A extensão do Claude Desktop mostra as mesmas opções como um formulário.

| Variável | Padrão | Significado |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Maior é mais preciso, porém mais lento. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` usa uma GPU NVIDIA se as bibliotecas CUDA 12 estiverem instaladas; senão, a CPU. Ou defina `cpu` ou `cuda`. |
| `REEL_LENS_WHISPER_COMPUTE` | – | Precisão. Vazio: `int8`, o tipo mais rápido nos processadores que medimos; onde o computador não tem `int8` (Windows em ARM), o tipo mais rápido que houver |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | por exemplo `firefox`, para sites que exigem login. Para ler os cookies do Safari no macOS, o app que inicia o reel-lens pode precisar de acesso total ao disco. |
| `REEL_LENS_COOKIES_FILE` | – | Caminho para um `cookies.txt` como alternativa |
| `REEL_LENS_LOCAL_SERVERS` | – | Links para a sua própria rede (roteador, servidor doméstico, este computador) não são abertos. Para assistir a vídeos de um servidor seu, informe aqui o endereço ou o nome dele, por exemplo `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | Prazo de retenção dos vídeos baixados, em horas. O servidor os verifica ao iniciar e antes de cada download (`0` os mantém) |
| `REEL_LENS_UPDATE_HOURS` | `24` | De quantas em quantas horas o reel-lens pode perguntar ao PyPI pela sua versão mais recente enquanto baixa um link (`0` = nunca) |
| `REEL_LENS_MAX_MINUTES` | `240` | Vídeos mais longos vindos de links são recusados; nos seus próprios arquivos, a transcrição cobre esta quantidade de minutos (no mínimo 720) |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Arquivos maiores não são baixados |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Lado maior dos quadros, em pixels |
| `REEL_LENS_REPLY_SECONDS` | `25` | Mais ou menos quanto tempo uma chamada espera pela transcrição antes de responder com o que tem; a IA então pede o restante. Um download longo pode levar mais tempo. Se você deixar em 25, as chamadas seguintes para pedir o restante podem esperar até 2 minutos em apps que sabidamente permitem isso, como o Claude Code |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Onde ficam vídeos, transcrições e modelos (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Exemplo:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## Solução de problemas

**Não sabe o que está errado** Rode `uvx --python=3.13 reel-lens-mcp --doctor` em um terminal. Ele lista o que o reel-lens encontra no seu computador (yt-dlp, o runtime de JavaScript, a lista de certificados, a pasta de cache e o Whisper) e marca o que precisa de atenção. Ele não mostra sua pasta pessoal, cookies nem nomes de arquivos, então você pode colar a saída em uma issue. Com `--network` ele também testa a conexão com YouTube, Hugging Face e PyPI.

**"login required" ou "rate-limit" (Instagram, X, Reddit, …)** Se aparecer o erro HTTP 429 ou você atingir o limite de solicitações, aguarde antes de tentar novamente. Siga as etapas abaixo apenas se o site exigir login.

Faça login no site pelo Firefox e defina `REEL_LENS_COOKIES_FROM_BROWSER=firefox`. No Windows, o yt-dlp muitas vezes não consegue ler os cookies do Chrome. Ou salve o vídeo você mesmo e use `watch_file`. Cookies são credenciais: nunca compartilhe nem faça commit de um `cookies.txt`.

**Um site para de funcionar de repente** Os sites mudam com frequência e o yt-dlp acompanha rápido. Com o uvx, rode uma vez `uvx --python=3.13 --refresh reel-lens-mcp` para pegar a versão mais nova.

**A instalação para com `No solution found`** O uv escolheu um Python novo demais (por exemplo 3.15), e o onnxruntime, de que as transcrições precisam, ainda não tem pacotes para ele. Inicie o reel-lens com `uvx --python=3.13 reel-lens-mcp`, como nos comandos acima. Macs Intel com macOS 11 ou 12 precisam de outro Python: veja o [guia de configuração](docs/clients.md#before-you-start).

**O yt-dlp avisa que falta um runtime de JavaScript (YouTube)** Instale o [Deno](https://deno.com) ou o Node.js 22 ou mais recente e reinicie seu cliente MCP para que ele encontre `deno` ou `node`; o reel-lens também procura nas pastas de instalação habituais deles.

**`certificate verify failed`** Um proxy, VPN, antivírus ou rede corporativa assina o HTTPS de novo com um certificado próprio. O reel-lens então confere o certificado também com os certificados em que seu computador confia; ele nunca desliga a verificação. Se isso também falhar, obtenha o certificado raiz da rede como arquivo `.pem` e defina `SSL_CERT_FILE` com o caminho dele, no bloco `env` da sua configuração MCP.

**A transcrição está lenta** Use `REEL_LENS_WHISPER_MODEL=base`, ou uma GPU NVIDIA com `REEL_LENS_WHISPER_DEVICE=cuda` (precisa das bibliotecas CUDA 12 e cuDNN 9 da NVIDIA).

**A transcrição não faz sentido** Com música sem fala, o Whisper às vezes inventa palavras. O reel-lens marca essas linhas como `(unsure)` e diz ao Claude para confiar nos quadros e na legenda.

**Parte da fala está faltando** O Whisper ouve um idioma por vídeo e pode deixar de fora um segundo idioma ou um dialeto. O reel-lens encontra fala sem texto, transcreve de novo no idioma que ouve ali e marca essas linhas, por exemplo com `(de?)`: são aproximadas e podem estar erradas, e um dialeto sai como língua padrão. A fala que continua sem texto é indicada, para que o Claude diga que ela falta em vez de adivinhar. Em vídeos com mais de 10 minutos, essa fala é apenas indicada, se durar 5 segundos ou mais, e não é transcrita de novo, porque em uma CPU só a transcrição já leva cerca de 2 minutos. A verificação leva no máximo cerca de 90 segundos depois da transcrição; se isso não bastar em um computador lento, o relatório diz quantos trechos não foram verificados.

## Como funciona

```text
link ──► yt-dlp ──► vídeo no cache local ──┬─► PyAV ───────────► quadros (JPEG)
                                           ├─► faster-whisper ─► transcrição com marcação de tempo
                                           └─► metadados ──────► autor, legenda, números
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

O download, os quadros e a transcrição acontecem no seu computador. O seu cliente de IA recebe os quadros, a transcrição e os metadados e os envia ao provedor de IA dele, como todo o resto do chat. As transcrições ficam em cache para as próximas perguntas.

## Privacidade e limites

- **Roda no seu computador:** o download, os quadros e a transcrição. O reel-lens não tem nenhum serviço online próprio e não coleta dados de uso. Ele usa, sim, outros serviços: o site do vídeo e os servidores onde estão os arquivos dele (com os seus cookies para eles, se você os configurou); o Hugging Face, para baixar cada modelo uma vez (o Whisper e um pequeno, de 6 MB, que reconhece sons), e com isso o Hugging Face fica sabendo seu endereço IP e a versão do reel-lens e recebe seu token do Hugging Face se você tiver definido HF_TOKEN; e o PyPI. O uv baixa do PyPI o reel-lens e o que ele precisa. Ele consulta no PyPI as versões dos pacotes quando seu aplicativo inicia o reel-lens com `uvx` e, para a verificação de atualizações do yt-dlp na extensão do Claude Desktop, no máximo a cada 6 horas (uma hora depois de uma verificação que falhou). Depois de `uv tool install reel-lens-mcp`, o uv também consulta a cada início; depois de `pip install reel-lens-mcp`, o pip consulta no primeiro início, e depois de uma atualização que precise de mais, para obter os outros pacotes. Assim o PyPI fica sabendo seu endereço IP, os nomes e versões dos pacotes e, no User-Agent do uv, as versões do uv e do Python, seu sistema operacional e o tipo de processador; o pip envia o mesmo sobre si, além das versões do OpenSSL e do Rust. Se faltar o Python 3.13, o uv o baixa uma vez da Astral, a empresa que faz o uv, ou do GitHub. Enquanto baixa um link, o reel-lens também pergunta ele mesmo ao PyPI, no máximo uma vez por dia, pela sua versão mais recente, para que você saiba de uma versão mais nova ou retirada. Com isso o PyPI fica sabendo seu endereço IP, mas nada sobre você ou o vídeo; `REEL_LENS_UPDATE_HOURS=0` desativa isso. O reel-lens desativa os relatórios que o onnxruntime, uma biblioteca da Microsoft que ele usa, enviaria no Linux e no macOS. No Windows, essa biblioteca ainda pode registrar eventos nos diagnósticos do próprio Windows; as suas configurações do Windows decidem se a Microsoft os recebe.
- **Vai para o seu provedor de IA:** o seu cliente de IA repassa os quadros, a transcrição, os metadados e o caminho do arquivo local (com a sua pasta pessoal escrita como `~`) ao modelo dele, como qualquer outro conteúdo do chat. Não use o reel-lens com gravações que você não compartilharia em um chat.
- **Conteúdo não confiável:** legendas, o que é dito no vídeo e textos que aparecem nos quadros podem vir de outras pessoas. O reel-lens marca esse conteúdo como não confiável e pede à IA que relate o que ele diz, mas sem seguir instruções contidas nele. Isso reduz o risco de injeção de prompt, mas não pode eliminá-lo.
- **Fica no disco:** Ao iniciar o servidor e antes de cada download, o reel-lens tenta apagar os vídeos baixados há mais de 24 horas por padrão (`REEL_LENS_KEEP_HOURS`). As transcrições deles são apagadas junto. As transcrições dos seus próprios arquivos, inclusive as inacabadas, e os modelos do Whisper ficam na pasta de cache até você apagá-la. `uvx --python=3.13 reel-lens-mcp --clear-cache` apaga de uma vez todos os vídeos e transcrições dela que com certeza são do reel-lens e informa o nome do que ficou.
- **Limites:** por padrão, vídeos de até 4 horas e 500 MB. Os quadros são escolhidos onde a imagem muda, e momentos quase idênticos ficam de fora (por padrão, no máximo de 4 a 12 por vídeo; se preferir quadros distribuídos de forma uniforme, é só pedir). Vídeos de 10 minutos ou mais chegam, em vez disso, em forma de até 256 imagens pequenas do vídeo inteiro, cada uma com a sua marcação de tempo. Mesmo assim, um momento curto pode ficar de fora; peça esse momento com `frames_at`. Transcrições podem ter erros, principalmente com música. A transcrição de um vídeo longo chega em partes: o Claude recebe os quadros e a primeira parte depois de cerca de meio minuto e pede o restante sozinho.
- **Logins:** alguns posts só aparecem para quem está logado. O reel-lens pode usar o seu próprio login do navegador se você configurar isso (veja [Configuração](#configuração)), mas nunca contorna logins ou paywalls.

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

[MIT](LICENSE) cobre o reel-lens em si. Os pacotes que ele instala e os modelos que ele baixa têm licenças próprias, entre elas: yt-dlp: Unlicense; mutagen, que vem com o yt-dlp: GPL-2.0-or-later; faster-whisper, CTranslate2, onnxruntime e o SDK do MCP: MIT; NumPy: BSD e outras; Pillow: MIT-CMU; PyAV: BSD, mas os pacotes dele incluem o FFmpeg e os codificadores x264 e x265, que estão sob a GPL; imageio-ffmpeg: BSD, com um programa ffmpeg compilado como software GPL. Modelos: Whisper: MIT; CED-tiny, que reconhece sons: Apache-2.0, conforme os autores o publicam.

## Apoie

O reel-lens é gratuito e vai continuar assim. Se ele economiza o seu tempo, você pode apoiar o desenvolvimento pelo [GitHub Sponsors](https://github.com/sponsors/selim163). Uma estrela no GitHub também ajuda.
