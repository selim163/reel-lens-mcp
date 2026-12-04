![reel-lens: светящийся объектив превращает видео в кадры, звук и расшифровку с таймкодами. Пусть Claude смотрит любое видео: TikTok, Instagram, YouTube, X и локальные файлы, бесплатно и на вашем ПК.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · **Русский** · [日本語](README.ja.md) · [한국어](README.ko.md)

# reel-lens 🎬 — пусть Claude смотрит видео

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Вставьте ссылку на TikTok, Reels в Instagram, видео на YouTube или пост в X и спросите Claude.**
reel-lens — это локальный [MCP](https://modelcontextprotocol.io)-сервер, который даёт Claude всё, что нужно, чтобы понять видео:

- 📝 **Что говорят:** расшифровка с таймкодами, созданная на вашем компьютере с помощью [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **Что показывают:** кадры из всего видео и из любого момента по запросу
- 🏷️ **Контекст:** автор, подпись, дата, просмотры и лайки

Бесплатно, без API-ключей и без облачных сервисов. Всё работает на вашем собственном компьютере.

> Это перевод английского README. При расхождениях действует [английская версия](README.md).

```text
Вы:     В чём фишка этого ролика? https://www.instagram.com/reel/...
Claude: [watch_video] Автор показывает, как ... На 0:12 видно ...
```

## Поддерживаемые сайты

**Проверены** (Windows 11, декабрь 2026): TikTok, Reels в Instagram, YouTube и X — для каждого загрузка, кадры и расшифровка.

**Через yt-dlp, нами не проверены:** Facebook, Reddit, Vimeo, клипы Twitch, Bilibili и [все остальные сайты, которые поддерживает yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Некоторые посты видны только после входа в аккаунт (в нашем тесте — видео с Reddit); см. [Решение проблем](#решение-проблем).

Локальные видеофайлы тоже подходят (mp4, mov, m4v, mkv, webm, avi, 3gp).

## Быстрый старт

Нужен [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`). ffmpeg уже входит в reel-lens.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp
```

**Claude Desktop**: добавьте это в `claude_desktop_config.json` (Settings → Developer → Edit Config) и перезапустите Claude Desktop:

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

Если Claude Desktop не находит `uvx`, укажите полный путь (Windows: `C:\\Users\\<вы>\\.local\\bin\\uvx.exe`).

Тот же JSON работает в Cursor, VS Code, Windsurf и других MCP-клиентах. Первый запуск занимает около минуты, пока uv всё устанавливает. При первой расшифровке один раз скачивается модель Whisper (`small`: около 480 МБ); если соединение зависнет, загрузка продолжится с того места, где остановилась.

> reel-lens — локальный (stdio) сервер: он работает в настольных приложениях и в командной строке на вашем компьютере, но не в мобильном приложении Claude и не на claude.ai в браузере.

## Инструменты

| Инструмент | Что делает |
|---|---|
| `watch_video(url, frames?, language?, transcribe?)` | Открывает ссылку и возвращает метаданные, подпись, расшифровку и кадры |
| `watch_file(path, frames?, language?, transcribe?)` | То же для видеофайла на вашем компьютере, например записи экрана |
| `frames_at(path, seconds)` | Кадры в точные моменты, чтобы рассмотреть что-то поближе |

Идеи для запросов:

- *«Кратко перескажи этот TikTok и перечисли все показанные товары.»*
- *«Правда ли то, что утверждается в этом ролике? Проверь расшифровку.»*
- *«Переведи на русский, что говорят в этом видео.»*
- *«Запиши рецепт из этого Short с количествами.»*
- *«Покажи ещё раз момент на 0:42 — что написано на экране?»*

## Насколько это быстро?

Измерено на одном ПК с Windows 11, только на процессоре, с моделью по умолчанию `small`:

| Видео | Загрузка | Расшифровка |
|---|---|---|
| Reels в Instagram, 16 с | 3–5 с | 4 с |
| Видео в X, 41 с | 2–4 с | 4 с |
| Видео на YouTube, 9:38 мин (1080p) | 51 с | 130 с |

На синтезированной компьютером немецкой речи (53 с, один раз чистой и один раз с сильным шумом) `small` ошибся в 0 % и 4 % слов, `medium` — в 1 % и 3 %. `medium` работал в 2,5 раза дольше и весит 1,5 ГБ вместо 480 МБ. Поэтому по умолчанию используется `small`. Для диалектов, быстрой речи или шумного звука попробуйте `medium`.

## Настройка

Переменные окружения задаются в блоке `env` вашей MCP-конфигурации.

| Переменная | По умолчанию | Значение |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Чем больше, тем точнее, но медленнее. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` использует видеокарту NVIDIA, если установлены её библиотеки CUDA 12, иначе процессор. Или укажите `cpu` либо `cuda`. |
| `REEL_LENS_WHISPER_COMPUTE` | `int8` | Точность вычислений; `int8` быстрее всего на процессоре |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | например `firefox`, для сайтов, где нужен вход в аккаунт |
| `REEL_LENS_COOKIES_FILE` | – | Путь к файлу `cookies.txt` как альтернатива |
| `REEL_LENS_KEEP_HOURS` | `24` | Скачанные видео удаляются через столько часов (`0` — хранить) |
| `REEL_LENS_MAX_MINUTES` | `20` | Более длинные видео отклоняются |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Файлы большего размера не скачиваются |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Длинная сторона кадров в пикселях |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Где хранятся видео, расшифровки и модели (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Пример:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## Решение проблем

**«login required» или «rate-limit» (Instagram, X, Reddit, …)** Войдите на сайт в Firefox и задайте `REEL_LENS_COOKIES_FROM_BROWSER=firefox`. В Windows yt-dlp часто не может прочитать cookie из Chrome. Или сохраните видео сами и используйте `watch_file`. Cookie — это данные для входа: никогда не передавайте и не коммитьте `cookies.txt`.

**Сайт внезапно перестал работать** Сайты часто меняются, а yt-dlp быстро успевает за ними. С uvx один раз выполните `uvx --refresh --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp`, чтобы получить самую новую версию.

**Расшифровка идёт медленно** Используйте `REEL_LENS_WHISPER_MODEL=base` или видеокарту NVIDIA с `REEL_LENS_WHISPER_DEVICE=cuda` (нужны библиотеки NVIDIA CUDA 12 и cuDNN 9).

**В расшифровке бессмыслица** На музыке без речи Whisper иногда придумывает слова. reel-lens помечает такие строки как `(unsure)` и подсказывает Claude опираться на кадры и подпись.

## Как это работает

```text
ссылка ──► yt-dlp ──► видео в локальном кэше ──┬─► PyAV ───────────► кадры (JPEG)
                                               ├─► faster-whisper ─► расшифровка с таймкодами
                                               └─► метаданные ─────► автор, подпись, статистика
                                                       │
                                         MCP (stdio) ◄─┘──► Claude
```

С вашего компьютера ничего не уходит, кроме самой загрузки. По умолчанию видео удаляются через 24 часа; расшифровки остаются в кэше, поэтому ответы на следующие вопросы приходят сразу.

Подписи и расшифровки пишут посторонние люди. reel-lens передаёт их Claude внутри чётко обозначенного блока с пометкой «ненадёжные данные», чтобы спрятанные в видео инструкции пересказывались, а не выполнялись.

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
