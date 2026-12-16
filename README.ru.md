![reel-lens: светящийся объектив превращает видео в кадры, звук и расшифровку с таймкодами. Пусть Claude смотрит любое видео: TikTok, Instagram, YouTube, X и локальные файлы, бесплатно и на вашем ПК.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · **Русский** · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 — пусть Claude и другие ИИ-ассистенты смотрят видео

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Вставьте ссылку на видео. Ваш ИИ-ассистент посмотрит его и возьмётся за дело.**
Превращайте ролики TikTok, Reels в Instagram, видео на YouTube и записи экрана в код, отчёты об ошибках, рецепты и заметки. Бесплатно и с открытым исходным кодом, без API-ключей: загрузка, кадры и расшифровка делаются на вашем собственном компьютере.

> Это перевод английского README. При расхождениях действует [английская версия](README.md).

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
Вы:     Посмотри этот ролик и сделай мне точно такое же приложение: https://www.instagram.com/reel/...
Claude: [watch_video] В ролике показан трекер привычек с недельной сеткой и счётчиком серий.
        На 0:12 добавляется привычка, на 0:27 включается тёмная тема. Вот приложение: ...
```

## Что с ним можно делать

- 🛠️ **Сделать то, что показано в видео:** вставьте демо приложения или урок по программированию и попросите *«Посмотри это и сделай мне такое же приложение».* Claude видит, что происходит на экране, и может приблизить код.
- 🐞 **Превратить запись экрана в отчёт об ошибке:** шаги воспроизведения с отметками времени и каждое сообщение об ошибке дословно.
- 🍳 **Достать из ролика самое полезное:** рецепт с количеством ингредиентов, план тренировок, краткое содержание, перевод или проверку фактов.

[Готовые запросы для анализа видео (на английском)](docs/examples.md)

reel-lens — это локальный [MCP](https://modelcontextprotocol.io)-сервер, который даёт Claude всё, что нужно, чтобы понять видео:

- 📝 **Что говорят:** расшифровка с таймкодами, созданная на вашем компьютере с помощью [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **Что показывают:** по кадру на каждую сцену из всего видео и из любого момента по запросу
- 🏷️ **Контекст:** автор, подпись, дата, просмотры и лайки

## Установка одной командой

Если на компьютере установлен [uv](https://docs.astral.sh/uv/getting-started/installation/), эта команда добавит reel-lens в Claude Code:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop (тоже нужен uv): скачайте [расширение](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) и дважды щёлкните по нему ([подробнее](#быстрый-старт)). Не работает на Mac с процессором Intel: см. [какие компьютеры поддерживаются](docs/clients.md#which-computers-work).

Настольное приложение ChatGPT (тоже нужен uv): выполните эту команду, перезапустите приложение и добавьте reel-lens кнопкой с плюсом в разделе Plugins → Personal:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

После этого reel-lens работает в чатах Codex и в чатах Work, которые выполняются на вашем компьютере ([подробнее на английском](docs/clients.md#chatgpt-desktop-app-and-codex)).

Cursor (тоже нужен uv): нажмите кнопку, затем подтвердите установку в Cursor ([подробнее на английском](docs/clients.md#cursor)).

[![Установить в Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

Для VS Code кнопки здесь нет: его ссылка установки не может задать более длинный лимит времени на вызов инструмента, который нужен reel-lens в Copilot. Поэтому следуйте [шагам для Copilot](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (на английском). Для других приложений есть [руководство по настройке](docs/clients.md) (на английском).

## С чем работает

**Проверены** (Windows 11, декабрь 2026): TikTok, Reels в Instagram, YouTube и X — для каждого загрузка, кадры и расшифровка.

**Через yt-dlp, нами не проверены:** Facebook, Reddit, Vimeo, клипы Twitch, Bilibili и [все остальные сайты, которые поддерживает yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Некоторые посты видны только после входа в аккаунт (в нашем тесте — видео с Reddit); см. [Решение проблем](#решение-проблем).

Локальные видеофайлы тоже подходят (mp4, mov, m4v, mkv, webm, avi, 3gp).

**ИИ-приложения:** проверено в Claude Code и Claude Desktop (Windows 11). Любое приложение, которое умеет запускать локальный MCP-сервер, может работать с reel-lens. [Руководство по настройке](docs/clients.md) (на английском) описывает около 20 таких приложений, в том числе настольное приложение ChatGPT (Codex), Cursor, GitHub Copilot в VS Code, Gemini CLI, Windsurf, Zed и LM Studio. В уже подключённом чате настольного приложения Codex для Windows мы прочитали сообщение об ошибке на отметке 0:02 локального видео. Нужный фрагмент кадра получили с помощью `frames_at`. Остальные настройки взяты из документации разработчиков и пока не проверены.

## Быстрый старт

Нужен [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`, Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`). ffmpeg уже входит в reel-lens.

На Mac с процессором Apple нужна macOS 14 или новее. На Mac с процессором Intel сначала выполните `xcode-select --install` и `brew install openssl@3 rust`: там uv собирает один пакет (cryptography) из исходников, и первый запуск занимает несколько минут.

Необязательно, для YouTube: [Deno](https://deno.com) (Windows: `winget install DenoLand.Deno`, macOS: `brew install deno`). С его помощью yt-dlp решает JavaScript-задачи YouTube. Без Deno YouTube работает, но с меньшим числом видеоформатов, и, по оценке yt-dlp, со временем станет хуже. Другим сайтам он не нужен.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Claude Desktop как расширение**: сначала установите uv (см. выше, Claude Desktop запускает reel-lens через него), затем скачайте [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) и откройте его двойным щелчком или перетащите в окно Claude Desktop (или Settings → Extensions → Advanced settings → Install Extension…). Claude Desktop покажет reel-lens с его значком и спросит перед установкой; параметры из раздела [Настройка](#настройка) станут формой. Расширение само поддерживает yt-dlp в актуальном состоянии: не чаще раза в 6 часов (через час после неудачной проверки) оно в фоне спрашивает PyPI, нет ли более новой версии yt-dlp, опубликованной не меньше суток назад, и переходит на неё при следующем запуске Claude Desktop. Используйте либо расширение, либо файл конфигурации ниже, но не оба сразу, иначе каждый инструмент появится дважды. Расширение не работает на Mac с процессором Intel: оно устанавливает новейшие пакеты распознавания речи, а для этих компьютеров у них нет готовых сборок (установлено разрешением зависимостей пакетов, на Mac с процессором Intel не проверялось). Используйте там файл конфигурации, как описано в разделе [какие компьютеры поддерживаются](docs/clients.md#which-computers-work).

**Claude Desktop через файл конфигурации**: добавьте это в `claude_desktop_config.json` (Settings → Developer → Edit Config) и перезапустите Claude Desktop:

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

Если Claude Desktop не находит `uvx`, укажите полный путь (Windows: `C:\\Users\\<вы>\\.local\\bin\\uvx.exe`).

Тот же JSON работает в Cursor, Windsurf и многих других MCP-клиентах. Для GitHub Copilot в VS Code нужен другой файл и более длинный лимит времени на вызов инструмента: см. [руководство по настройке](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (на английском). Первый запуск занимает около минуты, пока uv всё устанавливает. При первой расшифровке один раз скачивается модель Whisper (`small`: около 480 МБ); если соединение зависнет, загрузка продолжится с того места, где остановилась.

> reel-lens — локальный (stdio) сервер: он работает в настольных приложениях и в командной строке на вашем компьютере, но не в мобильном приложении Claude и не на claude.ai в браузере.

## Установка с помощью ИИ-ассистента

Не хотите вводить команды? Вставьте этот промпт в Claude Code или другой агент для программирования. Он проверит uv, установит reel-lens, спросит перед любыми изменениями за пределами установки и в конце скажет, всё ли работает. Промпт остаётся на английском, чтобы везде работать одинаково.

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

## Инструменты

| Инструмент | Что делает |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?)` | Открывает ссылку и возвращает метаданные, подпись, расшифровку и кадры |
| `watch_file(path, frames?, language?, transcribe?, scenes?)` | То же для видеофайла на вашем компьютере, например записи экрана |
| `frames_at(path, seconds, crop?)` | Кадры в указанные моменты времени, чтобы рассмотреть детали; `crop` увеличивает часть кадра, например чтобы прочитать мелкое сообщение об ошибке |

Идеи для запросов:

- *«Посмотри этот ролик и сделай мне точно такое же приложение».*
- *«Кратко перескажи этот TikTok и перечисли все показанные товары».*
- *«Правда ли то, что утверждается в этом ролике? Проверь расшифровку».*
- *«Переведи на русский то, что говорят в этом видео».*
- *«Запиши рецепт из этого Short и укажи количество каждого ингредиента».*
- *«Покажи ещё раз момент на 0:42 — что написано на экране?»*

**Быстрый просмотр без расшифровки:** для записей экрана или роликов без речи попросите несколько кадров и без расшифровки, например *«Посмотри C:\Videos\bug.mp4: 6 кадров, без расшифровки».* Ответ приходит за секунды, потому что Whisper не запускается.

**Отчёты об ошибках из записей экрана:** промпт `bug_report` превращает запись экрана в отчёт об ошибке: шаги для воспроизведения с отметками времени, ожидаемое и фактическое поведение и дословно каждое видимое сообщение об ошибке. Claude получает указание увеличивать мелкий текст, чтобы его прочитать, и заменять пароли, адреса электронной почты и другие личные данные на `[redacted]`. В Claude Code введите `/mcp__reel-lens__bug_report`; другие приложения с поддержкой MCP-промптов показывают его в разделе reel-lens. Без поддержки промптов просто попросите: *«Сделай отчёт об ошибке по этой записи экрана: C:\Users\me\Videos\bug.mp4»*.

![На отметке 0:02 reel-lens увеличивает сообщение об ошибке, которое на мгновение появляется при экспорте в CSV. Перед экспортом нужно выбрать хотя бы один столбец.](docs/demo.gif)

*Вопрос и ответ в этой анимации придуманы для наглядности. Кадры видео и увеличенный фрагмент получены с помощью reel-lens.*

## Насколько это быстро?

Измерено на одном ПК с Windows 11, только на процессоре, с моделью по умолчанию `small`:

| Видео | Загрузка | Расшифровка |
|---|---|---|
| Reels в Instagram, 16 с | 3–5 с | 4 с |
| Видео в X, 41 с | 2–4 с | 4 с |
| Видео на YouTube, 9:38 мин (1080p) | 51 с | 130 с |

На синтезированной компьютером немецкой речи (53 с, один раз чистой и один раз с сильным шумом) `small` ошибся в 0 % и 4 % слов, `medium` — в 1 % и 3 %. `medium` работал в 2,5 раза дольше и весит 1,5 ГБ вместо 480 МБ. Поэтому по умолчанию используется `small`. Для диалектов, быстрой речи или шумного звука попробуйте `medium`.

## Настройка

Переменные окружения задаются в блоке `env` вашей MCP-конфигурации. В расширении Claude Desktop те же параметры задаются через форму.

| Переменная | По умолчанию | Значение |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Чем больше, тем точнее, но медленнее. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` использует видеокарту NVIDIA, если установлены её библиотеки CUDA 12, иначе процессор. Или укажите `cpu` либо `cuda`. |
| `REEL_LENS_WHISPER_COMPUTE` | `int8` | Точность вычислений; `int8` быстрее всего на процессоре |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | например `firefox`, для сайтов, где нужен вход в аккаунт. Чтобы читать файлы cookie Safari в macOS, приложению, которое запускает reel-lens, может потребоваться полный доступ к диску. |
| `REEL_LENS_COOKIES_FILE` | – | Путь к файлу `cookies.txt` как альтернатива |
| `REEL_LENS_KEEP_HOURS` | `24` | Возраст файлов в часах для очистки при запуске сервера и перед каждой загрузкой (`0` — хранить) |
| `REEL_LENS_MAX_MINUTES` | `20` | Более длинные видео отклоняются |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Файлы большего размера не скачиваются |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Длинная сторона кадров в пикселях |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Где хранятся видео, расшифровки и модели (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Пример:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## Решение проблем

**«login required» или «rate-limit» (Instagram, X, Reddit, …)** Если появился код HTTP 429 или превышен лимит запросов, подождите и повторите попытку. Следующие шаги нужны только в том случае, если сайт требует входа в аккаунт.

Войдите на сайт в Firefox и задайте `REEL_LENS_COOKIES_FROM_BROWSER=firefox`. В Windows yt-dlp часто не может прочитать cookie из Chrome. Или сохраните видео сами и используйте `watch_file`. Cookie — это данные для входа: никогда не передавайте и не коммитьте `cookies.txt`.

**Сайт внезапно перестал работать** Сайты часто меняются, а yt-dlp быстро успевает за ними. С uvx один раз выполните `uvx --python=3.13 --refresh reel-lens-mcp`, чтобы получить самую новую версию.

**Установка останавливается с `No solution found`** uv выбрал слишком новый Python (например, 3.15), а для onnxruntime, который нужен для расшифровки, пакетов под него ещё нет. Запускайте reel-lens командой `uvx --python=3.13 reel-lens-mcp`, как в командах выше. Mac с процессором Intel на macOS 11 или 12 нужен другой Python: см. [руководство по настройке](docs/clients.md#before-you-start).

**yt-dlp предупреждает, что нет среды выполнения JavaScript (YouTube)** Установите [Deno](https://deno.com) и перезапустите MCP-клиент, чтобы он нашёл `deno`.

**Расшифровка идёт медленно** Используйте `REEL_LENS_WHISPER_MODEL=base` или видеокарту NVIDIA с `REEL_LENS_WHISPER_DEVICE=cuda` (нужны библиотеки NVIDIA CUDA 12 и cuDNN 9).

**В расшифровке бессмыслица** На музыке без речи Whisper иногда придумывает слова. reel-lens помечает такие строки как `(unsure)` и подсказывает Claude опираться на кадры и подпись.

**В расшифровке не хватает части речи** Whisper слышит один язык на видео и может пропустить второй язык или диалект. reel-lens находит речь без текста, расшифровывает её заново на языке, который слышит в этом месте, и помечает такие строки, например `(de?)`: они приблизительны и могут быть ошибочными, а диалект выходит как литературный язык. Речь, которая так и осталась без текста, указывается, чтобы Claude сказал, что её нет, а не угадывал. Видео длиннее 10 минут не проверяются, потому что на процессоре одна только расшифровка уже занимает около 2 минут. На процессоре с 4 ядрами проверке может не хватить времени уже примерно с 5 минут, в зависимости от видео; тогда в отчёте сказано, сколько мест не проверено.

## Как это работает

```text
ссылка ──► yt-dlp ──► видео в локальном кэше ──┬─► PyAV ───────────► кадры (JPEG)
                                               ├─► faster-whisper ─► расшифровка с таймкодами
                                               └─► метаданные ─────► автор, подпись, статистика
                                                       │
                                         MCP (stdio) ◄─┘──► Claude
```

Загрузка, кадры и расшифровка делаются на вашем компьютере. Ваш ИИ-клиент получает кадры, расшифровку и метаданные и, как и всё остальное в чате, отправляет их своему поставщику ИИ. Расшифровки остаются в кэше для последующих вопросов.

## Конфиденциальность и ограничения

- **Остаётся на вашем компьютере:** загрузка, кадры и расшифровка. Кроме загрузки самого видео, однократной загрузки модели Whisper и проверки обновлений yt-dlp в расширении Claude Desktop, reel-lens никуда ничего не отправляет. Эта проверка обращается к PyPI через uv не чаще раза в 6 часов (через час после неудачной проверки), и PyPI узнаёт ваш IP-адрес, имена и версии пакетов, а из заголовка User-Agent программы uv ещё и версии uv и Python, вашу операционную систему и тип процессора.
- **Уходит поставщику ИИ:** ваш ИИ-клиент передаёт своей модели кадры, расшифровку, метаданные и путь к локальному файлу, как и любой другой контент чата. Не используйте reel-lens для записей, которыми вы не поделились бы в чате.
- **Ненадёжные данные:** подписи, произнесённые слова и текст на кадрах могут исходить от других людей. reel-lens помечает их как ненадёжные данные и просит ИИ пересказывать их содержание, но не выполнять инструкции из них. Это снижает риск prompt injection, но не исключает его полностью.
- **Остаётся на диске:** При запуске сервера и перед каждой загрузкой reel-lens пытается удалить скачанные видео старше заданного срока (по умолчанию 24 часа, `REEL_LENS_KEEP_HOURS`). Расшифровки и модели Whisper хранятся в папке кэша, пока вы её не удалите.
- **Ограничения:** по умолчанию видео до 20 минут и 500 МБ. Кадры выбираются там, где меняется изображение, а почти одинаковые моменты пропускаются (по умолчанию не больше 4–12 кадров на видео; если нужны кадры через равные промежутки, попросите об этом). Короткий момент всё равно можно пропустить; запросите его через `frames_at`. В расшифровках бывают ошибки, особенно на музыке.
- **Вход в аккаунт:** некоторые посты видны только после входа. reel-lens может использовать ваш собственный вход в браузере, если вы это настроите (см. [Настройка](#настройка)), но никогда не обходит вход в аккаунт и платный доступ.

## Разработка

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

Тесты работают без интернета и сами создают тестовые ролики. Подробнее в [CONTRIBUTING.md](CONTRIBUTING.md) (на английском). Pull request’ы приветствуются!

**Хотите помочь вместе с ИИ-ассистентом?** В [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) можно выбрать, как помочь (сообщить о проблеме, проверить на своём компьютере, небольшое исправление, новая функция), и для каждого варианта есть готовый промпт. [AGENTS.md](AGENTS.md) готовит любого ИИ-ассистента для программирования к работе с этим репозиторием.

## Ответственное использование

reel-lens создан, чтобы понимать видео, а не собирать или распространять их. Используйте его только с контентом, к которому у вас есть законный доступ, уважайте права авторов и правила сайтов и не передавайте скачанные материалы другим. Вы сами отвечаете за то, как его используете.

## Лицензия

[MIT](LICENSE). У зависимостей свои лицензии (yt-dlp: Unlicense, faster-whisper: MIT, PyAV: BSD, Pillow: MIT-CMU, NumPy: BSD, MCP SDK: MIT); бинарный файл ffmpeg из imageio-ffmpeg распространяется под LGPL/GPL.

## Поддержка

reel-lens бесплатен и останется бесплатным. Если он экономит вам время, вы можете поддержать разработку через [GitHub Sponsors](https://github.com/sponsors/selim163). Звезда на GitHub тоже помогает.
