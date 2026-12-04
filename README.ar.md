![reel-lens: عدسة مضيئة تحوّل الفيديو إلى لقطات ثابتة وصوت ونص مفرّغ بطوابع زمنية. دع Claude يشاهد أي فيديو: TikTok وInstagram وYouTube وX والملفات المحلية، مجانًا وعلى جهازك.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · **العربية** · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

# reel-lens 🎬 — دع Claude يشاهد الفيديوهات

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**الصق رابط فيديو من TikTok أو Reel من Instagram أو فيديو من YouTube أو منشور من X، واسأل Claude عنه.**
reel-lens خادم [MCP](https://modelcontextprotocol.io) محلي يمنح Claude ما يحتاجه لفهم الفيديو:

- 📝 **ما يُقال:** نص مفرّغ بطوابع زمنية، يُنشأ على جهازك باستخدام [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **ما يظهر:** لقطات ثابتة من الفيديو كله، ومن أي لحظة تطلبها
- 🏷️ **السياق:** صاحب المحتوى، والوصف، والتاريخ، وعدد المشاهدات والإعجابات

مجاني، بلا مفاتيح API وبلا خدمة سحابية. كل شيء يعمل على حاسوبك.

> هذه ترجمة لملف README الإنجليزي. عند أي اختلاف تُعتمد [النسخة الإنجليزية](README.md).

```text
أنت:    ما الحيلة في هذا الـ reel؟ https://www.instagram.com/reel/...
Claude: [watch_video] يوضّح صاحب الفيديو كيف ... وعند 0:12 يظهر ...
```

## المواقع المدعومة

**جرى اختبارها** (Windows 11، ديسمبر 2026): TikTok وInstagram Reels وYouTube وX، ولكلٍّ منها التنزيل واللقطات الثابتة والنص المفرّغ.

**عبر yt-dlp، ولم نختبرها بأنفسنا:** Facebook وReddit وVimeo ومقاطع Twitch وBilibili و[كل المواقع الأخرى التي يدعمها yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). بعض المنشورات لا تظهر إلا بعد تسجيل الدخول (في اختبارنا كان ذلك فيديو من Reddit)؛ راجع [حل المشكلات](#حل-المشكلات).

ملفات الفيديو المحلية تعمل أيضًا (mp4 وmov وm4v وmkv وwebm وavi و3gp).

## البدء السريع

تحتاج إلى [uv](https://docs.astral.sh/uv/getting-started/installation/) (في Windows: ‏`winget install astral-sh.uv`، وفي macOS: ‏`brew install uv`). يأتي ffmpeg مع reel-lens.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp
```

**Claude Desktop**: أضف ما يلي إلى `claude_desktop_config.json` ‏(Settings → Developer → Edit Config) ثم أعد تشغيل Claude Desktop:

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

إذا لم يعثر Claude Desktop على `uvx`، فاكتب مساره الكامل (في Windows: ‏`C:\\Users\\<اسمك>\\.local\\bin\\uvx.exe`).

يعمل ملف JSON نفسه في Cursor وVS Code وWindsurf وغيرها من عملاء MCP. يستغرق التشغيل الأول دقيقة تقريبًا ريثما يثبّت uv كل شيء. وعند أول تفريغ نصي يُنزَّل نموذج Whisper مرة واحدة (`small`: نحو 480 MB)؛ وإذا تعثّر الاتصال، يُستأنف التنزيل من حيث توقف.

> reel-lens خادم محلي (stdio): يعمل في تطبيقات سطح المكتب وسطر الأوامر على حاسوبك، ولا يعمل في تطبيق Claude للهاتف ولا في claude.ai عبر المتصفح.

## الأدوات

| الأداة | ما تفعله |
|---|---|
| `watch_video(url, frames?, language?, transcribe?)` | تفتح رابطًا وتعيد البيانات الوصفية والوصف والنص المفرّغ واللقطات الثابتة |
| `watch_file(path, frames?, language?, transcribe?)` | الشيء نفسه لملف فيديو على حاسوبك، مثل تسجيل للشاشة |
| `frames_at(path, seconds)` | لقطات ثابتة في لحظات محددة، للنظر في شيء عن قرب |

أفكار لطلبات:

- *«لخّص هذا الفيديو من TikTok واذكر كل المنتجات التي تظهر فيه.»*
- *«هل الادعاء في هذا الـ reel صحيح؟ راجع النص المفرّغ.»*
- *«ترجم إلى العربية ما يُقال في هذا الفيديو.»*
- *«اكتب الوصفة من هذا الـ Short مع المقادير.»*
- *«أرني اللحظة 0:42 مرة أخرى، ماذا مكتوب على الشاشة؟»*

## ما مدى سرعته؟

جرى القياس على حاسوب واحد بنظام Windows 11، باستخدام المعالج فقط، مع النموذج الافتراضي `small`:

| الفيديو | التنزيل | التفريغ النصي |
|---|---|---|
| Reel من Instagram مدته 16 ثانية | 3–5 ثوانٍ | 4 ثوانٍ |
| فيديو من X مدته 41 ثانية | 2–4 ثوانٍ | 4 ثوانٍ |
| فيديو من YouTube مدته 9:38 دقيقة (1080p) | 51 ثانية | 130 ثانية |

على كلام ألماني تجريبي مولَّد بالحاسوب (53 ثانية، مرة نظيفًا ومرة مع ضجيج عالٍ) أخطأ `small` في 0 % و4 % من الكلمات، و`medium` في 1 % و3 %. استغرق `medium` وقتًا أطول بمقدار 2.5 مرة، وحجم تنزيله 1.5 GB بدلًا من 480 MB. لهذا يكون `small` هو الافتراضي. جرّب `medium` مع اللهجات أو الكلام السريع أو الصوت المليء بالضجيج.

## الإعدادات

اضبط متغيرات البيئة في كتلة `env` ضمن إعدادات MCP لديك.

| المتغير | الافتراضي | المعنى |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny` و`base` و`small` و`medium` و`large-v3`. الأكبر أدق لكنه أبطأ. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | يستخدم `auto` بطاقة NVIDIA الرسومية إذا كانت مكتبات CUDA 12 مثبّتة، وإلا فالمعالج. أو اضبطه على `cpu` أو `cuda`. |
| `REEL_LENS_WHISPER_COMPUTE` | `int8` | دقة الحساب؛ `int8` هو الأسرع على المعالج |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | مثلًا `firefox`، للمواقع التي تتطلب تسجيل الدخول |
| `REEL_LENS_COOKIES_FILE` | – | مسار ملف `cookies.txt` بديلًا عن ذلك |
| `REEL_LENS_KEEP_HOURS` | `24` | تُحذف الفيديوهات المنزّلة بعد هذا العدد من الساعات (`0` يُبقيها) |
| `REEL_LENS_MAX_MINUTES` | `20` | تُرفض الفيديوهات الأطول |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | لا تُنزَّل الملفات الأكبر |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | أطول ضلع للقطات الثابتة بالبكسل |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | مكان حفظ الفيديوهات والنصوص المفرّغة والنماذج (في Windows: ‏`%USERPROFILE%\.cache\reel-lens`) |

مثال:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## حل المشكلات

**ظهور «login required» أو «rate-limit» ‏(Instagram وX وReddit وغيرها)** سجّل الدخول إلى الموقع في Firefox واضبط `REEL_LENS_COOKIES_FROM_BROWSER=firefox`. في Windows كثيرًا ما يعجز yt-dlp عن قراءة ملفات تعريف الارتباط من Chrome. أو احفظ الفيديو بنفسك واستخدم `watch_file`. ملفات تعريف الارتباط بيانات دخول: لا تشارك ملف `cookies.txt` ولا ترفعه إلى المستودع أبدًا.

**توقف موقع عن العمل فجأة** تتغير المواقع كثيرًا ويلحق بها yt-dlp بسرعة. مع uvx شغّل مرة واحدة `uvx --refresh --from git+https://github.com/selim163/reel-lens-mcp reel-lens-mcp` للحصول على أحدث إصدار.

**التفريغ النصي بطيء** استخدم `REEL_LENS_WHISPER_MODEL=base`، أو بطاقة NVIDIA رسومية مع `REEL_LENS_WHISPER_DEVICE=cuda` (يتطلب مكتبتي CUDA 12 وcuDNN 9 من NVIDIA).

**النص المفرّغ بلا معنى** مع الموسيقى الخالية من الكلام يخترع Whisper كلمات أحيانًا. يضع reel-lens على هذه الأسطر علامة `(unsure)` ويطلب من Claude الاعتماد على اللقطات والوصف.

## كيف يعمل

```text
link ──► yt-dlp ──► video in local cache ──┬─► PyAV ───────────► still frames (JPEG)
                                           ├─► faster-whisper ─► transcript with timestamps
                                           └─► metadata ───────► creator, caption, stats
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

لا يغادر جهازك شيء سوى عملية التنزيل نفسها. تُحذف الفيديوهات افتراضيًا بعد 24 ساعة، وتبقى النصوص المفرّغة في ذاكرة التخزين المؤقت لتأتي إجابات الأسئلة التالية فورًا.

الأوصاف والنصوص المفرّغة يكتبها غرباء. يسلّمها reel-lens إلى Claude داخل كتلة مميزة بوضوح على أنها بيانات غير موثوقة، حتى يُبلَّغ عن التعليمات المخفية في الفيديو بدلًا من تنفيذها.

## التطوير

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

تعمل الاختبارات دون اتصال بالإنترنت وتنشئ مقاطعها التجريبية بنفسها. راجع [CONTRIBUTING.md](CONTRIBUTING.md) (بالإنجليزية). طلبات الدمج مرحَّب بها!

**تريد المساعدة باستخدام مساعد ذكاء اصطناعي؟** في [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) تختار طريقة المساعدة (الإبلاغ عن مشكلة، أو الاختبار على حاسوبك، أو إصلاح صغير، أو ميزة جديدة)، ولكل طريقة طلب جاهز. ويهيّئ [AGENTS.md](AGENTS.md) أي مساعد برمجة بالذكاء الاصطناعي للعمل على هذا المستودع.

## الاستخدام المسؤول

صُمّم reel-lens لفهم الفيديوهات، لا لجمعها أو إعادة نشرها. استخدمه فقط مع محتوى يحق لك الوصول إليه، واحترم حقوق صانعيه وشروط المواقع التي تستخدمها، ولا تشارك المواد المنزّلة. أنت مسؤول عن طريقة استخدامك له.

## الترخيص

[MIT](LICENSE). للاعتماديات تراخيصها الخاصة (yt-dlp: ‏Unlicense، وfaster-whisper: ‏MIT، وPyAV: ‏BSD، وPillow: ‏MIT-CMU، وNumPy: ‏BSD، وMCP SDK: ‏MIT)؛ أما ملف ffmpeg التنفيذي الذي يأتي مع imageio-ffmpeg فمرخَّص بموجب LGPL/GPL.
