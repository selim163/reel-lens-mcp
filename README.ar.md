![reel-lens: عدسة مضيئة تحوّل الفيديو إلى لقطات ثابتة وصوت ونص مفرّغ بطوابع زمنية. دع Claude يشاهد أي فيديو: TikTok وInstagram وYouTube وX والملفات المحلية، مجانًا وعلى جهازك.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · **العربية** · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# ‏reel-lens 🎬 — دع Claude ومساعدي الذكاء الاصطناعي الآخرين يشاهدون الفيديوهات

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**ألصق رابط فيديو، وسيشاهده مساعد الذكاء الاصطناعي ويبدأ العمل.**
حوّل مقاطع TikTok ومقاطع Reels من Instagram وفيديوهات YouTube وتسجيلات الشاشة إلى كود وتقارير أخطاء ووصفات وملاحظات. مجاني ومفتوح المصدر وبلا مفاتيح API: التنزيل واستخراج اللقطات والتفريغ النصي تجري كلها على حاسوبك.

> هذه ترجمة لملف README الإنجليزي. عند أي اختلاف تُعتمد [النسخة الإنجليزية](README.md).

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
أنت:    شاهد هذا الـ reel وابنِ لي التطبيق الذي يعرضه تمامًا: https://www.instagram.com/reel/...
Claude: [watch_video] يعرض الـ reel تطبيقًا لتتبّع العادات فيه جدول أسبوعي وعدّاد للأيام المتتالية.
        عند 0:12 تُضاف عادة، وعند 0:27 يُفعَّل الوضع الداكن. إليك التطبيق: ...
```

*مثال يوضّح طريقة العمل، وليس محادثة مسجّلة.*

## ماذا يمكنك أن تفعل به

- 🛠️ **ابنِ ما يعرضه الفيديو:** ألصق عرضًا لتطبيق أو درسًا في البرمجة واطلب *«شاهد هذا وابنِ لي التطبيق نفسه.»* يرى Claude ما يحدث على الشاشة ويمكنه تكبير الكود.
- 🐞 **حوّل تسجيل الشاشة إلى تقرير خطأ:** خطوات إعادة المشكلة مع أوقاتها، ورسائل الخطأ التي يمكن قراءتها بنصها الحرفي.
- 🍳 **استخرج المفيد من المقطع:** وصفة بالمقادير، أو خطة تمارين، أو ملخص، أو ترجمة، أو تحقق من صحة المعلومات.

[أمثلة بالإنجليزية يمكنك نسخها لتحليل مقاطع الفيديو](docs/examples.md)

‏reel-lens خادم [MCP](https://modelcontextprotocol.io) محلي يمنح Claude ما يحتاجه لفهم الفيديو:

- 📝 **ما يُقال:** نص مفرّغ بطوابع زمنية، يُنشأ على جهازك باستخدام [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **ما يظهر:** لقطة ثابتة لكل مشهد من الفيديو كله، ومن أي لحظة تطلبها
- 🏷️ **السياق:** صاحب المحتوى، والوصف، والتاريخ، وعدد المشاهدات والإعجابات

## التثبيت بأمر واحد

إذا كان [uv](https://docs.astral.sh/uv/getting-started/installation/) مثبتًا على حاسوبك، فهذا الأمر يضيف reel-lens إلى Claude Code:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

في Claude Desktop (يلزم uv هنا أيضًا): نزّل [الإضافة](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) وانقر عليها نقرًا مزدوجًا ([التفاصيل](#البدء-السريع)). لا تعمل على أجهزة Mac بمعالج Intel: راجع [الأجهزة التي يعمل عليها](docs/clients.md#which-computers-work).

تطبيق ChatGPT لسطح المكتب (يلزم uv هنا أيضًا): شغّل هذا الأمر، ثم أعد تشغيل التطبيق وأضف reel-lens بزر الإضافة (+) في Plugins → Personal:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

بعد ذلك ينبغي أن يعمل reel-lens في محادثات Codex، وكذلك، مع اشتراك ChatGPT مدفوع، في محادثات Work التي تعمل على حاسوبك. لم نختبر هذا الأمر في التطبيق بعد ([التفاصيل بالإنجليزية](docs/clients.md#chatgpt-desktop-app-and-codex)).

في Cursor، واسمه الآن Grok Build (يلزم uv هنا أيضًا): انقر على الزر، ثم أكّد التثبيت في Cursor ([التفاصيل بالإنجليزية](docs/clients.md#cursor)).

[![التثبيت في Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

لا يوجد زر لـ VS Code هنا: رابط التثبيت الخاص به لا يستطيع ضبط المهلة الأطول لكل استدعاء أداة التي يحتاجها reel-lens في Copilot، لذا اتبع [خطوات Copilot](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (بالإنجليزية). أما في التطبيقات الأخرى، فاتبع [دليل الإعداد](docs/clients.md) (بالإنجليزية).

## يعمل مع

**جرى اختبارها** في 4 ديسمبر 2026 بإصدار مبكر (Windows 11): TikTok وInstagram Reels وYouTube وX، وقد اختبرنا تنزيل الفيديو واستخراج اللقطات الثابتة وتفريغ الصوت نصيًا على كل منصة منها. تتغيّر المواقع كثيرًا، لذا قد يفشل رابط ما اليوم.

**عبر yt-dlp، ولم نختبرها بأنفسنا:** Facebook وReddit وVimeo ومقاطع Twitch وBilibili و[كل المواقع الأخرى التي يدعمها yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). بعض المنشورات لا تظهر إلا بعد تسجيل الدخول (في اختبارنا كان ذلك فيديو من Reddit)؛ راجع [حل المشكلات](#حل-المشكلات).

ملفات الفيديو والصوت على حاسوبك تعمل أيضًا (mp4 وmov وmkv وwebm وavi وts وwmv وgif وmp3 وm4a وogg وopus وwav وflac وغيرها).

**تطبيقات الذكاء الاصطناعي:** مُختبَر في Claude Code وClaude Desktop (Windows 11). التطبيقات القادرة على تشغيل خادم MCP محلي (stdio) يمكنها تشغيل reel-lens. وللحصول على اللقطات الثابتة، يجب أيضًا أن يمرّر التطبيق الصور إلى نموذج قادر على رؤيتها. يغطي [دليل الإعداد](docs/clients.md) (بالإنجليزية) نحو 30 تطبيقًا، من بينها تطبيق ChatGPT لسطح المكتب (Codex) وCursor وGitHub Copilot في VS Code وGemini CLI وWindsurf وZed وLM Studio. في محادثة على تطبيق Codex لسطح المكتب بنظام Windows كانت متصلة بالأداة مسبقًا، قرأنا رسالة خطأ عند 0:02 من فيديو محلي في جزء من الصورة أرجعته أداة `frames_at`. تستند بقية تعليمات الإعداد إلى وثائق المطوّرين ولم نختبرها بعد.

## البدء السريع

تحتاج إلى [uv](https://docs.astral.sh/uv/getting-started/installation/) (في Windows: ‏`winget install astral-sh.uv`، وفي macOS: ‏`brew install uv`، وفي Linux: ‏`curl -LsSf https://astral.sh/uv/install.sh | sh`). يأتي ffmpeg مع reel-lens.

على أجهزة Mac بشريحة Apple تحتاج إلى macOS 14 أو أحدث. على أجهزة Mac بمعالج Intel شغّل أولًا `xcode-select --install` و `brew install openssl@3 rust`: إذ يبني uv هناك حزمة واحدة (cryptography) من الشيفرة المصدرية، ويستغرق التشغيل الأول بضع دقائق. تشغّل اختباراتنا الآلية reel-lens على macOS وتحصل على لقطات ثابتة؛ أما التفريغ النصي وClaude Desktop على Mac فلم يُختبرا بعد.

اختياري لـ YouTube: ‏[Deno](https://deno.com) (في Windows: ‏`winget install DenoLand.Deno`، وفي macOS: ‏`brew install deno`) أو ‏Node.js 22 أو أحدث. يستخدمه yt-dlp لحل تحديات JavaScript في YouTube. بدونه يظل YouTube يعمل، لكن بصيغ فيديو أقل، ويتوقع yt-dlp أن يزداد ذلك سوءًا. المواقع الأخرى لا تحتاج إليه.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**تطبيق Claude Desktop كإضافة**: ثبّت uv أولًا (انظر أعلاه، إذ يشغّل Claude Desktop إضافة reel-lens به)، ثم نزّل [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) ثم انقر عليه نقرًا مزدوجًا أو اسحبه إلى نافذة Claude Desktop، أو ثبّته من ‏Settings → Desktop app، ثم Manage بجانب Extensions، ثم Advanced settings → Install Extension… (وفي الإصدارات الأقدم: Settings → Extensions). يعرض Claude Desktop إضافة reel-lens بأيقونتها ويطلب موافقتك قبل التثبيت، وتظهر خيارات [الإعدادات](#الإعدادات) في نموذج. تُبقي الإضافة yt-dlp محدّثًا بنفسها: مرة واحدة كل 6 ساعات على الأكثر (وبعد ساعة إذا فشل الفحص) تسأل PyPI في الخلفية عن إصدار أحدث من yt-dlp مضى على نشره يوم واحد على الأقل، وتنتقل إليه عند التشغيل التالي لـ Claude Desktop. استخدم الإضافة أو ملف الإعدادات أدناه، لا كليهما، وإلا ظهرت كل أداة مرتين. لا تعمل الإضافة على أجهزة Mac بمعالج Intel: فهي تثبّت أحدث حزم التعرّف على الكلام، ولا توجد منها نسخ مبنية لهذه الأجهزة (تبيّن ذلك من حلّ اعتماديات الحزم، ولم يُختبر على جهاز Mac بمعالج Intel). استخدم هناك ملف الإعدادات كما هو موضّح في [الأجهزة التي يعمل عليها](docs/clients.md#which-computers-work).

**تطبيق Claude Desktop مع ملف الإعدادات**: أضف ما يلي إلى `claude_desktop_config.json` ‏(Settings → Developer → Edit Config؛ وإن لم تكن لديك علامة التبويب Developer، فإن دليل الإعداد يذكر مكان الملف) ثم أعد تشغيل Claude Desktop:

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

إذا لم يعثر Claude Desktop على `uvx`، فاكتب مساره الكامل (في Windows: ‏`C:\\Users\\<username>\\.local\\bin\\uvx.exe`).

يعمل ملف JSON نفسه في Cursor وWindsurf وكثير من عملاء MCP الآخرين. أما GitHub Copilot في VS Code فيحتاج إلى ملف آخر ومهلة أطول لكل استدعاء أداة: راجع [دليل الإعداد](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (بالإنجليزية). يستغرق التشغيل الأول دقيقة تقريبًا ريثما يثبّت uv كل شيء. وعند أول تفريغ نصي يُنزَّل نموذج Whisper مرة واحدة (`small`: نحو 480 MB)؛ وإذا تعثّر الاتصال، يُستأنف التنزيل من حيث توقف.

> ‏reel-lens خادم محلي (stdio): يعمل على حاسوبك، ويشغّله هناك تطبيق لسطح المكتب أو أداة سطر أوامر. لا يستطيع تطبيق Claude للهاتف ولا claude.ai عبر المتصفح تشغيله بمفردهما، ولم نجرّب استخدامه منهما.

## التثبيت بمساعدة مساعد الذكاء الاصطناعي

لا تريد كتابة الأوامر بنفسك؟ ألصق هذا الطلب في Claude Code أو في أي وكيل برمجة آخر. سيتحقق من uv، ويثبّت reel-lens، ويسألك قبل تغيير أي شيء خارج عملية التثبيت، ويخبرك في النهاية إن كان كل شيء يعمل. يبقى الطلب بالإنجليزية ليعمل بالطريقة نفسها في كل مكان.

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

## الأدوات

| الأداة | ما تفعله |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | تفتح رابطًا وتعيد البيانات الوصفية والوصف والنص المفرّغ واللقطات الثابتة؛ ويختار `number` مقطعًا آخر إذا كان الرابط يضم عدة مقاطع |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | الشيء نفسه لملف فيديو أو صوت على حاسوبك، مثل تسجيل للشاشة أو رسالة صوتية؛ ويجلب `transcript_from` بقية النص المفرّغ الطويل |
| `frames_at(path, seconds?, crop?, between?)` | لقطات ثابتة في لحظات محددة، للنظر في شيء عن قرب؛ `crop` يكبّر جزءًا من الصورة، مثلًا لقراءة رسالة خطأ صغيرة؛ `between` يعرض مقطعًا كاملًا في ما يصل إلى 64 صورة صغيرة على ورقة واحدة، للعثور على لحظة لا تعرف وقتها |

أفكار لطلبات:

- *«شاهد هذا الـ reel وابنِ لي التطبيق الذي يعرضه تمامًا.»*
- *«لخّص هذا الفيديو من TikTok واذكر كل المنتجات التي تظهر فيه.»*
- *«هل الادعاء في هذا الـ reel صحيح؟ راجع النص المفرّغ.»*
- *«ترجم إلى العربية ما يُقال في هذا الفيديو.»*
- *«اكتب الوصفة من هذا الـ Short مع المقادير.»*
- *«أرني اللحظة 0:42 مرة أخرى، ما المكتوب على الشاشة؟»*

**نظرة سريعة دون تفريغ نصي:** لتسجيلات الشاشة أو المقاطع الخالية من الكلام، اطلب بضع لقطات دون تفريغ نصي، مثلًا *«شاهد C:\Videos\bug.mp4 بست لقطات ودون تفريغ نصي.»* تأتي الإجابة خلال ثوانٍ لأن Whisper لا يُشغَّل حينها.

**الكلام فقط:** للمحاضرات والبودكاست والمقابلات، اطلب النص المفرّغ دون لقطات. عندها ينزّل reel-lens الصوت وحده إذا كان الموقع يوفّره منفصلًا.

**عندما يرفض الموقع جزءًا:** إذا وصل الصوت وحده أو الصورة وحدها، يعمل reel-lens بهذا الجزء ويضيف ترجمة الموقع المكتوبة أو صور المعاينة الصغيرة إن وُجدت. وعندها تُوسم الإجابة بأنها نتيجة جزئية وتذكر ما ينقص.

**عندما يكون للفيديو ترجمة مكتوبة أصلًا:** إذا كانت مدته 10 دقائق أو أكثر، يقارنها reel-lens بالصوت في بضعة مواضع ولا يستخدمها نصًا مفرّغًا إلا إذا طابقته هناك، وهذا أسرع بكثير من التفريغ. وإلا فإنه يفرّغ الصوت بنفسه. تذكر الإجابة المصدر، ويمكنك دائمًا أن تطلب النص الذي يفرّغه reel-lens بنفسه.

**تقارير أخطاء من تسجيلات الشاشة:** يحوّل الطلب الجاهز (prompt) `bug_report` تسجيلًا للشاشة إلى تقرير خطأ: خطوات إعادة إظهار المشكلة مع الطوابع الزمنية، والسلوك المتوقع والسلوك الفعلي، ورسائل الخطأ التي يمكن قراءتها في اللقطات بنصها الحرفي؛ وقد تفوت رسالة لا تظهر إلا لوقت قصير. يُطلب من Claude تكبير الصورة لقراءة النص الصغير واستبدال كلمات المرور وعناوين البريد الإلكتروني وغيرها من البيانات الخاصة بـ `[redacted]`. في Claude Code اكتب `/mcp__reel-lens__bug_report`؛ والتطبيقات الأخرى التي تدعم طلبات MCP الجاهزة تعرضه تحت reel-lens. وإن لم يكن التطبيق يدعمها، فاطلب ببساطة: *«حوّل تسجيل الشاشة هذا إلى تقرير خطأ: C:\Users\me\Videos\bug.mp4»*.

![بعد ثانيتين من بدء التسجيل، تكبّر أداة reel-lens رسالة خطأ تظهر للحظة عند تصدير ملف CSV. يجب اختيار عمود واحد على الأقل قبل التصدير.](docs/demo.gif)

*أعددنا السؤال والإجابة في هذه الصورة المتحركة لتوضيح طريقة الاستخدام. أما لقطات الفيديو والجزء المكبّر منها فأعادتها أداة reel-lens.*

## ما مدى سرعته؟

جرى القياس في أوائل ديسمبر 2026 بإصدار مبكر على حاسوب واحد بنظام Windows 11، باستخدام المعالج فقط، مع النموذج الافتراضي `small`. ستختلف الأوقات لديك:

| الفيديو | التنزيل | التفريغ النصي |
|---|---|---|
| Reel من Instagram مدته 16 ثانية | من 3 إلى 5 ثوانٍ | 4 ثوانٍ |
| فيديو من X مدته 41 ثانية | من 2 إلى 4 ثوانٍ | 4 ثوانٍ |
| فيديو من YouTube مدته 9:38 دقيقة (1080p) | 51 ثانية | 130 ثانية |

على كلام ألماني تجريبي مولَّد بالحاسوب (53 ثانية، مرة نظيفًا ومرة مع ضجيج عالٍ) أخطأ `small` في 0 % و4 % من الكلمات، و`medium` في 1 % و3 %. استغرق `medium` وقتًا يعادل 2.5 ضعف الوقت الذي استغرقه `small`، وحجم تنزيله 1.5 GB بدلًا من 480 MB. لهذا يكون `small` هو الافتراضي. الكلام الحقيقي أصعب: في تسجيلات لأشخاص يقرؤون جملًا ألمانية بصوت عالٍ، أخطأ نموذج small في نحو 8 % من الكلمات. جرّب `medium` مع اللهجات أو الكلام السريع أو الصوت المليء بالضجيج.

## الإعدادات

اضبط متغيرات البيئة في كتلة `env` ضمن إعدادات MCP لديك. أما في إضافة Claude Desktop فتظهر الإعدادات نفسها في نموذج.

| المتغير | الافتراضي | المعنى |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny` و`base` و`small` و`medium` و`large-v3`. الأكبر أدق لكنه أبطأ. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | يستخدم `auto` بطاقة NVIDIA الرسومية إذا كانت مكتبات CUDA 12 مثبّتة، وإلا فالمعالج. أو اضبطه على `cpu` أو `cuda`. |
| `REEL_LENS_WHISPER_COMPUTE` | – | دقة الحساب. إن تُرك فارغًا: `int8`، وهو الأسرع على المعالجات التي قسناها؛ وإن لم يتوفر `int8` على الحاسوب (Windows على ARM) فأسرع نوع متوفر لديه |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | مثلًا `firefox`، للمواقع التي تتطلب تسجيل الدخول. لقراءة ملفات تعريف الارتباط في Safari، قد يحتاج التطبيق الذي يشغّل reel-lens إلى إذن الوصول الكامل إلى القرص في macOS. |
| `REEL_LENS_COOKIES_FILE` | – | مسار ملف `cookies.txt` بديلًا عن ذلك |
| `REEL_LENS_LOCAL_SERVERS` | – | لا تُفتح الروابط التي تؤدي إلى شبكتك الخاصة (الموجّه، خادم المنزل، هذا الحاسوب). لمشاهدة مقاطع من خادم تملكه، أدخل عنوانه أو اسمه هنا، مثل `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | الحد الزمني بالساعات لتنظيف التنزيلات عند بدء تشغيل الخادم وقبل كل تنزيل (`0` يُبقيها) |
| `REEL_LENS_UPDATE_HOURS` | `24` | كل كم ساعة يجوز لـ reel-lens أن يسأل PyPI عن أحدث إصدار له أثناء تنزيل رابط (`0` = أبدًا) |
| `REEL_LENS_MAX_MINUTES` | `240` | تُرفض الفيديوهات الأطول القادمة من روابط؛ أما ملفاتك الخاصة فيغطي النص المفرّغ منها هذا العدد من الدقائق (720 على الأقل) |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | لا تُنزَّل الملفات الأكبر |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | أطول ضلع للقطات الثابتة بالبكسل |
| `REEL_LENS_REPLY_SECONDS` | `25` | المدة التقريبية التي ينتظر فيها الاستدعاء النص المفرّغ قبل أن يجيب بما لديه؛ ثم يطلب الذكاء الاصطناعي البقية. قد يستغرق التنزيل الطويل وقتًا أطول. إذا تركت القيمة 25، فقد تنتظر الاستدعاءات اللاحقة لطلب البقية حتى دقيقتين في التطبيقات المعروف أنها تسمح بذلك، مثل Claude Code |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | مكان حفظ الفيديوهات والنصوص المفرّغة والنماذج (في Windows: ‏`%USERPROFILE%\.cache\reel-lens`) |

مثال:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## حل المشكلات

**لا تعرف سبب المشكلة** شغّل `uvx --python=3.13 reel-lens-mcp --doctor` في الطرفية. يعرض ما يجده reel-lens على حاسوبك (yt-dlp وبيئة تشغيل JavaScript وقائمة الشهادات ومجلد التخزين المؤقت وWhisper) ويميّز ما يحتاج إلى فحص. لا يعرض مجلدك الرئيسي ولا ملفات تعريف الارتباط ولا أسماء الملفات، لذا يمكنك لصق الناتج في issue. ومع `--network` يجرّب أيضًا الاتصال بـ YouTube وHugging Face وPyPI.

**ظهور «login required» أو «rate-limit» ‏(Instagram وX وReddit وغيرها)** إذا ظهر الخطأ HTTP 429 أو تجاوزت الحد المسموح للطلبات، فانتظر قبل إعادة المحاولة. اتبع الخطوات التالية فقط إذا كان الموقع يتطلب تسجيل الدخول.

سجّل الدخول إلى الموقع في Firefox واضبط `REEL_LENS_COOKIES_FROM_BROWSER=firefox`. في Windows كثيرًا ما يعجز yt-dlp عن قراءة ملفات تعريف الارتباط من Chrome. أو احفظ الفيديو بنفسك واستخدم `watch_file`. ملفات تعريف الارتباط بيانات دخول: لا تشارك ملف `cookies.txt` ولا ترفعه إلى المستودع أبدًا.

**توقف موقع عن العمل فجأة** تتغير المواقع كثيرًا ويلحق بها yt-dlp بسرعة. مع uvx شغّل مرة واحدة `uvx --python=3.13 --refresh reel-lens-mcp` للحصول على أحدث إصدار.

**يتوقف التثبيت عند `No solution found`** اختار uv إصدار Python أحدث من اللازم (مثل 3.15)، ولا تتوفر بعد لهذا الإصدار حزم من onnxruntime الضروري للنص المفرّغ. شغّل reel-lens باستخدام `uvx --python=3.13 reel-lens-mcp` كما في الأوامر أعلاه. تحتاج أجهزة Mac بمعالج Intel التي تعمل بنظام macOS 11 أو 12 إلى إصدار آخر من Python: راجع [دليل الإعداد](docs/clients.md#before-you-start).

**يحذّر yt-dlp من غياب بيئة تشغيل JavaScript ‏(YouTube)** ثبّت [Deno](https://deno.com) أو ‏Node.js 22 أو أحدث، ثم أعد تشغيل عميل MCP لديك حتى يجد ‏`deno` أو ‏`node`؛ ويبحث reel-lens عنهما أيضًا في مجلدات التثبيت المعتادة.

**ظهور ‏`certificate verify failed`** يعيد وكيل (proxy) أو VPN أو برنامج مكافحة فيروسات أو شبكة شركة توقيع HTTPS بشهادته الخاصة. عندها يتحقق reel-lens من الشهادة أيضًا مقابل الشهادات التي يثق بها حاسوبك، ولا يوقف التحقق أبدًا. إذا فشل ذلك أيضًا، فاحصل على شهادة الجذر الخاصة بالشبكة كملف ‏`.pem` واضبط ‏`SSL_CERT_FILE` على مساره داخل كتلة ‏`env` في إعدادات MCP.

**التفريغ النصي بطيء** استخدم `REEL_LENS_WHISPER_MODEL=base`، أو بطاقة NVIDIA رسومية مع `REEL_LENS_WHISPER_DEVICE=cuda` (يتطلب مكتبتي CUDA 12 وcuDNN 9 من NVIDIA).

**النص المفرّغ بلا معنى** مع الموسيقى الخالية من الكلام يخترع Whisper كلمات أحيانًا. يضع reel-lens على هذه الأسطر علامة `(unsure)` ويطلب من Claude الاعتماد على اللقطات والوصف.

**جزء من الكلام مفقود** يسمع Whisper لغة واحدة في كل فيديو، وقد يتجاوز لغة ثانية أو لهجة. يعثر reel-lens على الكلام الذي لا نص له، ويفرّغه مرة أخرى باللغة التي يسمعها هناك، ويضع على هذه الأسطر علامة مثل `(de?)`: هي تقريبية وقد تكون خاطئة، وتظهر اللهجة باللغة القياسية. أما الكلام الذي يبقى بلا نص فيُذكر موضعه، كي يقول Claude إنه مفقود بدل أن يخمّن. وفي الفيديوهات التي تزيد مدتها على 10 دقائق يُذكر موضع هذا الكلام فقط إذا دام 5 ثوانٍ أو أكثر، ولا يُفرَّغ من جديد، لأن التفريغ النصي وحده يستغرق على المعالج نحو دقيقتين. ويستغرق الفحص بعد التفريغ النصي نحو 90 ثانية على الأكثر؛ وإن لم يكفِ ذلك على حاسوب بطيء، يذكر التقرير عدد المواضع التي لم تُفحص.

## كيف يعمل

```text
link ──► yt-dlp ──► video in local cache ──┬─► PyAV ───────────► still frames (JPEG)
                                           ├─► faster-whisper ─► transcript with timestamps
                                           └─► metadata ───────► creator, caption, stats
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

يجري التنزيل واستخراج اللقطات والتفريغ النصي على حاسوبك. يتلقى عميل الذكاء الاصطناعي اللقطات والنص المفرّغ والبيانات الوصفية ويرسلها إلى مزوّد الذكاء الاصطناعي الخاص به، مثل أي محتوى آخر في المحادثة. تبقى النصوص المفرّغة في ذاكرة التخزين المؤقت للأسئلة اللاحقة.

## الخصوصية والحدود

- **يعمل على حاسوبك:** التنزيل واستخراج اللقطات والتفريغ النصي. ليست لـ reel-lens خدمة خاصة به على الإنترنت، ولا يجمع بيانات الاستخدام. لكنه يستخدم خدمات أخرى: موقع الفيديو والخوادم التي توجد عليها ملفاته (مع ملفات تعريف الارتباط الخاصة بك لهذه المواقع إن أعددتها)؛ وHugging Face لتنزيل كل نموذج مرة واحدة (Whisper ونموذج صغير حجمه 6 MB يتعرّف على الأصوات)، فيعرف Hugging Face بذلك عنوان IP الخاص بك وإصدار reel-lens، ويحصل على رمز Hugging Face الخاص بك إن كنت قد ضبطت HF_TOKEN؛ وPyPI. ينزّل uv من PyPI برنامج reel-lens وما يحتاج إليه. يسأل uv خدمة PyPI عن إصدارات الحزم عندما يشغّل تطبيقك reel-lens باستخدام `uvx`، ويسألها من أجل فحص تحديثات yt-dlp في إضافة Claude Desktop مرة واحدة كل 6 ساعات على الأكثر (وبعد ساعة إذا فشل الفحص). وبعد `uv tool install reel-lens-mcp` يسألها uv عند كل تشغيل أيضًا؛ وبعد `pip install reel-lens-mcp` يسألها pip عند أول تشغيل، وكذلك بعد تحديث يحتاج إلى المزيد، ليجلب الحزم الأخرى. فيعرف PyPI بذلك عنوان IP الخاص بك وأسماء الحزم وإصداراتها، ومن ترويسة User-Agent الخاصة بـ uv إصدارَي uv وPython ونظام تشغيلك ونوع معالجك؛ ويرسل pip المعلومات نفسها عن نفسه، ومعها إصدارا OpenSSL وRust. وإذا لم يكن Python 3.13 موجودًا، ينزّله uv مرة واحدة من Astral، الشركة المطوّرة لـ uv، أو من GitHub. وأثناء تنزيل رابط، يسأل reel-lens نفسه ‏PyPI أيضًا، مرة واحدة في اليوم على الأكثر، عن أحدث إصدار له، لتعرف بوجود إصدار أحدث أو إصدار مسحوب. يعرف PyPI بذلك عنوان IP الخاص بك، لكنه لا يعرف شيئًا عنك أو عن الفيديو؛ والإعداد `REEL_LENS_UPDATE_HOURS=0` يوقف ذلك. ويوقف reel-lens التقارير التي كانت سترسلها من Linux وmacOS مكتبة onnxruntime، وهي مكتبة من Microsoft يستخدمها. أما على Windows فقد تظل هذه المكتبة تسجّل أحداثًا في أدوات التشخيص الخاصة بنظام Windows نفسه؛ وإعدادات Windows لديك هي التي تحدد إن كانت Microsoft ستحصل عليها.
- **يذهب إلى مزوّد الذكاء الاصطناعي:** يمرّر عميل الذكاء الاصطناعي اللقطات والنص المفرّغ والبيانات الوصفية ومسار الملف المحلي (يُكتب فيه مجلدك الرئيسي `~`) إلى نموذجه، مثل أي محتوى آخر في المحادثة. لا تستخدم reel-lens مع تسجيلات لن تشاركها في محادثة.
- **محتوى غير موثوق:** قد تأتي الأوصاف والكلام المنطوق والنصوص الظاهرة في اللقطات من أشخاص آخرين. يضع reel-lens عليها علامة محتوى غير موثوق، ويطلب من الذكاء الاصطناعي أن ينقل ما تقوله دون أن ينفّذ التعليمات الواردة فيها. هذا يقلّل خطر حقن الأوامر (prompt injection)، لكنه لا يستبعده تمامًا.
- **يبقى على القرص:** عند بدء تشغيل الخادم وقبل كل تنزيل، يحاول reel-lens حذف الفيديوهات التي مضى على تنزيلها أكثر من 24 ساعة افتراضيًا (`REEL_LENS_KEEP_HOURS`). وتُحذف نصوصها المفرّغة معها. تبقى النصوص المفرّغة لملفاتك أنت، حتى غير المكتملة منها، ونماذج Whisper في مجلد التخزين المؤقت حتى تحذفه. ويحذف الأمر `uvx --python=3.13 reel-lens-mcp --clear-cache` دفعة واحدة كل ما فيه من فيديوهات ونصوص مفرّغة أنشأها reel-lens يقينًا، ويذكر أسماء الباقي.
- **الحدود:** افتراضيًا فيديوهات حتى 4 ساعات و500 MB. تُختار اللقطات الثابتة حيث تتغير الصورة، وتُحذف اللحظات المتطابقة تقريبًا (افتراضيًا من 4 إلى 12 لقطة كحد أقصى لكل فيديو؛ وإن فضّلت لقطات موزعة بالتساوي فاطلب ذلك). أما مقاطع الفيديو التي تبلغ مدتها 10 دقائق أو أكثر فتصل على هيئة صور صغيرة من الفيديو كله، حتى 256 صورة، مع وقت كل منها. ومع ذلك قد تفوت لحظة قصيرة؛ اطلبها باستخدام `frames_at`. قد تحتوي النصوص المفرّغة على أخطاء، خاصة مع الموسيقى. يصل النص المفرّغ للفيديو الطويل على أجزاء: يتلقى Claude اللقطات والجزء الأول بعد نحو نصف دقيقة، ثم يطلب البقية بنفسه.
- **تسجيل الدخول:** بعض المنشورات لا تظهر إلا بعد تسجيل الدخول. يمكن لـ reel-lens استخدام تسجيل دخولك في متصفحك إذا ضبطت ذلك (راجع [الإعدادات](#الإعدادات))، لكنه لا يتجاوز أبدًا تسجيل الدخول أو جدران الدفع.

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

يشمل ترخيص [MIT](LICENSE) برنامج reel-lens نفسه. وللحزم التي يثبّتها والنماذج التي ينزّلها تراخيصها الخاصة، ومنها: yt-dlp: ‏Unlicense؛ وmutagen التي تأتي مع yt-dlp: ‏GPL-2.0-or-later؛ وfaster-whisper وCTranslate2 وonnxruntime وMCP SDK: ‏MIT؛ وNumPy: ‏BSD وغيرها؛ وPillow: ‏MIT-CMU؛ وPyAV: ‏BSD، لكن حزمها تتضمّن FFmpeg ومرمّزَي x264 وx265 الخاضعين لترخيص GPL؛ وimageio-ffmpeg: ‏BSD، مع برنامج ffmpeg مبني بوصفه برنامجًا خاضعًا لترخيص GPL. النماذج: Whisper: ‏MIT؛ وCED-tiny الذي يتعرّف على الأصوات: ‏Apache-2.0، كما ينشره مؤلفوه.

## الدعم

‏reel-lens مجاني وسيبقى مجانيًا. إذا وفّر عليك الوقت، يمكنك دعم تطويره عبر [GitHub Sponsors](https://github.com/sponsors/selim163). ونجمة على GitHub تساعد أيضًا.
