![reel-lens: ایک روشن عدسہ ویڈیو کو ساکن تصاویر، آواز اور وقت کے نشانات والی تحریری نقل میں بدلتا ہے۔ اپنے کمپیوٹر پر Claude کو TikTok، Instagram، YouTube، X یا مقامی فائل سے کوئی بھی ویڈیو مفت دکھائیں۔](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · **اردو** · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# ‏reel-lens 🎬 — Claude اور دوسرے AI اسسٹنٹس کو ویڈیوز دکھائیں

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**ویڈیو کا لنک پیسٹ کریں۔ آپ کا AI اسسٹنٹ اسے دیکھ کر کام شروع کر دے گا۔**
کسی بھی TikTok، Instagram Reel، YouTube ویڈیو یا اسکرین ریکارڈنگ سے کوڈ، بگ رپورٹ، کھانے کی ترکیب یا نوٹس بنائیں۔ یہ مفت اور اوپن سورس ہے اور کسی API کلید کی ضرورت نہیں: ویڈیو ڈاؤن لوڈ کرنے، تصاویر نکالنے اور گفتگو کو تحریر میں منتقل کرنے کا کام آپ کے اپنے کمپیوٹر پر ہوتا ہے۔

> یہ انگریزی README کا ترجمہ ہے۔ کسی اختلاف کی صورت میں [انگریزی نسخے](README.md) کو ترجیح دیں۔

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
You:    Watch this reel and build me exactly the app it shows: https://www.instagram.com/reel/...
Claude: [watch_video] The reel shows a habit tracker with a weekly grid and a streak counter.
        At 0:12 a habit is added, at 0:27 dark mode turns on. Here is the app: ...
```

## آپ اس سے کیا کر سکتے ہیں

- 🛠️ **ویڈیو میں دکھائی گئی چیز بنوائیں:** کسی ایپ ڈیمو یا پروگرامنگ کے سبق کا لنک پیسٹ کریں اور کہیں *"اسے دیکھو اور میرے لیے بالکل ویسی ہی ایپ بنا دو۔"* Claude دیکھتا ہے کہ اسکرین پر کیا ہو رہا ہے اور کوڈ کو بڑا کر کے دیکھ سکتا ہے۔
- 🐞 **اسکرین ریکارڈنگ سے بگ رپورٹ بنائیں:** وقت کے نشانات کے ساتھ مسئلہ دہرانے کے مراحل اور ہر ایرر میسج لفظ بہ لفظ۔
- 🍳 **کسی ریل سے کام کی بات نکالیں:** مقدار کے ساتھ ترکیب، ورزش کا منصوبہ، خلاصہ، ترجمہ یا حقائق کی جانچ۔

[اپنی ویڈیوز کے تجزیے کے لیے تیار پرامپٹس (انگریزی میں)](docs/examples.md)

‏reel-lens ایک مقامی [MCP](https://modelcontextprotocol.io) سرور ہے جو Claude کو ویڈیو سمجھنے کے لیے ضروری معلومات فراہم کرتا ہے۔

- 📝 **کیا کہا گیا:** وقت کے نشانات کے ساتھ گفتگو کی تحریری نقل، جو آپ کے کمپیوٹر پر [faster-whisper](https://github.com/SYSTRAN/faster-whisper) سے تیار ہوتی ہے
- 🖼️ **کیا دکھایا گیا:** پوری ویڈیو کے ہر منظر سے ایک ساکن تصویر اور آپ کے بتائے ہوئے کسی بھی لمحے کی تصویر
- 🏷️ **پس منظر:** تخلیق کار، پوسٹ کی تفصیل، تاریخ، ویوز اور لائکس کی تعداد

## ایک کمانڈ سے انسٹال کریں

اگر آپ کے کمپیوٹر پر [uv](https://docs.astral.sh/uv/getting-started/installation/) موجود ہے تو یہ کمانڈ reel-lens کو Claude Code میں شامل کر دیتی ہے:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

اگر آپ Claude Desktop استعمال کرتے ہیں تو اس کے لیے بھی uv ضروری ہے۔ [ایکسٹینشن](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) ڈاؤن لوڈ کر کے اس پر ڈبل کلک کریں ([تفصیل](#quick-start))۔ یہ Intel والے Mac پر نہیں چلتی: [کون سے کمپیوٹر چلتے ہیں](docs/clients.md#which-computers-work) دیکھیں۔

اگر آپ ChatGPT کی ڈیسک ٹاپ ایپ استعمال کرتے ہیں تو اس کے لیے بھی uv ضروری ہے۔ یہ کمانڈ چلائیں، پھر ایپ دوبارہ شروع کریں اور Plugins → Personal میں پلس بٹن سے reel-lens شامل کریں:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

اس کے بعد reel-lens، Codex کی چیٹس میں اور آپ کے کمپیوٹر پر چلنے والی Work چیٹس میں کام کرتا ہے ([تفصیل، انگریزی میں](docs/clients.md#chatgpt-desktop-app-and-codex))۔

اگر آپ Cursor استعمال کرتے ہیں تو اس کے لیے بھی uv ضروری ہے۔ بٹن پر کلک کریں، پھر Cursor میں انسٹالیشن کی تصدیق کریں ([تفصیل، انگریزی میں](docs/clients.md#cursor))۔

[![‏Cursor میں انسٹال کریں](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

یہاں VS Code کے لیے کوئی بٹن نہیں ہے: اس کا انسٹال لنک ہر ٹول کال کے لیے وہ لمبی وقت کی حد مقرر نہیں کر سکتا جس کی reel-lens کو Copilot میں ضرورت ہوتی ہے، اس لیے [Copilot کے مراحل](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (انگریزی میں) پر عمل کریں۔ دوسری ایپس کے لیے [سیٹ اپ گائیڈ](docs/clients.md) (انگریزی میں) دیکھیں۔

## کن ایپس اور ویب سائٹس کے ساتھ کام کرتا ہے؟

**ہم نے آزمایا ہے** (Windows 11، دسمبر 2026)۔ ہم نے TikTok، Instagram Reels، YouTube اور X میں سے ہر ایک پر ویڈیو ڈاؤن لوڈ کرنے، تصاویر نکالنے اور گفتگو کی نقل بنانے کی جانچ کی ہے۔

**‏yt-dlp کے ذریعے دستیاب ہیں، لیکن ہم نے خود نہیں آزمائیں:** Facebook، Reddit، Vimeo، Twitch کے کلپس، Bilibili اور [باقی تمام سائٹس جنہیں yt-dlp سپورٹ کرتا ہے](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)۔ کچھ پوسٹس صرف لاگ اِن کرنے کے بعد دیکھی جا سکتی ہیں۔ ہماری جانچ میں Reddit کی ایک ویڈیو ایسی تھی۔ [مسائل کا حل](#troubleshooting) دیکھیں۔

آپ اپنے کمپیوٹر پر موجود ویڈیو فائلیں بھی استعمال کر سکتے ہیں (mp4, mov, m4v, mkv, webm, avi, 3gp)۔

**مصنوعی ذہانت والی ایپس:** Claude Code اور Claude Desktop (Windows 11) پر آزمایا گیا۔ ہر وہ ایپ جو مقامی MCP سرور چلا سکتی ہے، reel-lens استعمال کر سکتی ہے۔ [سیٹ اپ گائیڈ](docs/clients.md) (انگریزی میں) ایسی تقریباً 20 ایپس کا احاطہ کرتی ہے، جن میں ChatGPT ڈیسک ٹاپ ایپ (Codex)، Cursor، VS Code میں GitHub Copilot، Gemini CLI، Windsurf، Zed اور LM Studio شامل ہیں۔ Windows پر Codex ڈیسک ٹاپ ایپ کی ایک چیٹ میں، جہاں کنکشن پہلے سے قائم تھا، ہم نے `frames_at` سے مقامی ویڈیو کے 0:02 والے فریم کا ایک حصہ دیکھا اور اس میں دکھائی دینے والا خرابی کا پیغام پڑھ لیا۔ باقی ہدایات متعلقہ کمپنیوں کی دستاویزات پر مبنی ہیں اور ہم نے ابھی انہیں نہیں آزمایا۔

<a name="quick-start"></a>

## فوری آغاز

آپ کو [uv](https://docs.astral.sh/uv/getting-started/installation/) کی ضرورت ہے (Windows پر `winget install astral-sh.uv`، macOS پر `brew install uv` اور Linux پر `curl -LsSf https://astral.sh/uv/install.sh | sh`)۔ ffmpeg پہلے ہی reel-lens کے ساتھ شامل ہے۔

جن Mac میں Apple silicon ہو، ان پر macOS 14 یا اس سے نیا ورژن چاہیے۔ Intel والے Mac پر پہلے `xcode-select --install` اور `brew install openssl@3 rust` چلائیں: وہاں uv ایک پیکج (cryptography) سورس سے بناتا ہے، اس لیے پہلی بار شروع ہونے میں چند منٹ لگتے ہیں۔

‏YouTube کے لیے آپ چاہیں تو [Deno](https://deno.com) بھی انسٹال کر سکتے ہیں (Windows پر `winget install DenoLand.Deno` اور macOS پر `brew install deno`)، یا Node.js 22 یا اس سے نیا ورژن۔ yt-dlp اسے YouTube کے JavaScript چیلنج حل کرنے کے لیے استعمال کرتا ہے۔ اس کے بغیر بھی YouTube کام کرتا ہے مگر ویڈیو کے کم فارمیٹ دستیاب ہوتے ہیں۔ yt-dlp کی ٹیم کے مطابق یہ پابندی مزید بڑھ سکتی ہے۔ دوسری سائٹس کو اس کی ضرورت نہیں۔

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**ایکسٹینشن کے طور پر Claude Desktop:** پہلے uv انسٹال کریں (اوپر دیکھیں، Claude Desktop اسی سے reel-lens چلاتا ہے)، پھر [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) ڈاؤن لوڈ کریں اور اس پر ڈبل کلک کریں یا اسے Claude Desktop کی ونڈو میں گھسیٹ کر چھوڑ دیں (یا ‏Settings → Extensions → Advanced settings → Install Extension…)۔ Claude Desktop آئیکن کے ساتھ reel-lens دکھاتا ہے اور انسٹال کرنے سے پہلے اجازت مانگتا ہے؛ [ترتیب](#configuration) والی سیٹنگز ایک فارم کی صورت میں آ جاتی ہیں۔ ایکسٹینشن yt-dlp کو خود تازہ رکھتی ہے: زیادہ سے زیادہ ہر 6 گھنٹے میں (کسی ناکام جانچ کے ایک گھنٹے بعد) یہ پس منظر میں PyPI سے پوچھتی ہے کہ کیا کوئی نیا yt-dlp موجود ہے جسے جاری ہوئے کم از کم ایک دن ہو چکا ہو، اور Claude Desktop کے اگلی بار شروع ہونے پر اسی پر منتقل ہو جاتی ہے۔ ایکسٹینشن یا نیچے والی کنفیگ فائل میں سے صرف ایک استعمال کریں، دونوں نہیں، ورنہ ہر ٹول دو بار نظر آئے گا۔ Intel والے Mac پر ایکسٹینشن کام نہیں کرتی: یہ اسپیچ ریکگنیشن کے سب سے نئے پیکج انسٹال کرتی ہے، جن کے Intel والے Mac کے لیے تیار بلڈ موجود نہیں (پیکجز ریزالو کر کے معلوم ہوا، Intel والے Mac پر ٹیسٹ نہیں کیا گیا)۔ وہاں کنفیگ فائل استعمال کریں، جیسا کہ [کون سے کمپیوٹر چلتے ہیں](docs/clients.md#which-computers-work) میں بتایا گیا ہے۔

**کنفیگ فائل کے ساتھ Claude Desktop:** مندرجہ ذیل کنفیگریشن `claude_desktop_config.json` میں شامل کریں (Settings → Developer → Edit Config) اور Claude Desktop دوبارہ شروع کریں۔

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

اگر Claude Desktop کو `uvx` نہ ملے تو اس کا مکمل پاتھ لکھیں (Windows پر `C:\\Users\\<you>\\.local\\bin\\uvx.exe`)۔

یہی JSON، Cursor، Windsurf اور بہت سے دوسرے MCP کلائنٹس میں بھی کام کرتا ہے۔ VS Code میں GitHub Copilot کو ایک الگ فائل اور ہر ٹول کال کے لیے لمبی وقت کی حد درکار ہے: [سیٹ اپ گائیڈ](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (انگریزی میں) دیکھیں۔ پہلی بار شروع ہونے میں تقریباً ایک منٹ لگتا ہے کیونکہ uv تمام ضروری پیکیج انسٹال کرتا ہے۔ پہلی بار نقل بناتے وقت Whisper کا ماڈل ایک بار ڈاؤن لوڈ ہوتا ہے (`small` تقریباً 480 MB ہے)۔ اگر کنکشن رک جائے تو ڈاؤن لوڈ وہیں سے دوبارہ شروع ہوتا ہے جہاں رکا تھا۔

> ‏reel-lens ایک مقامی سرور (stdio) ہے۔ یہ آپ کے کمپیوٹر پر ڈیسک ٹاپ ایپس اور کمانڈ لائن میں کام کرتا ہے۔ آپ اسے Claude کی موبائل ایپ یا براؤزر میں claude.ai پر استعمال نہیں کر سکتے۔

## اپنے AI اسسٹنٹ کی مدد سے انسٹال کریں

خود کمانڈز نہیں لکھنا چاہتے؟ یہ پرامپٹ Claude Code یا کسی دوسرے کوڈنگ ایجنٹ میں پیسٹ کریں۔ ایجنٹ uv کی جانچ کرے گا اور reel-lens کو ترتیب دے گا۔ سیٹ اپ کے علاوہ کوئی بھی تبدیلی کرنے سے پہلے وہ آپ سے اجازت لے گا اور آخر میں بتائے گا کہ سب کچھ کام کر رہا ہے یا نہیں۔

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

## ٹولز

| ٹول | کام |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?)` | لنک سے ویڈیو حاصل کر کے میٹا ڈیٹا، پوسٹ کی تفصیل، گفتگو کی نقل اور ساکن تصاویر فراہم کرتا ہے |
| `watch_file(path, frames?, language?, transcribe?, scenes?)` | یہی کام آپ کے کمپیوٹر پر موجود ویڈیو فائل کے لیے کرتا ہے، مثلاً اسکرین ریکارڈنگ |
| `frames_at(path, seconds, crop?)` | آپ کے بتائے ہوئے عین وقت کی تصاویر دکھاتا ہے۔ `crop` سے تصویر کا کوئی حصہ بڑا کر سکتے ہیں، مثلاً باریک حروف میں لکھا ہوا خرابی کا پیغام پڑھنے کے لیے |

پرامپٹس کی مثالیں:

- *"یہ ریل دیکھو اور مجھے بالکل ویسی ہی ایپ بنا دو جیسی اس میں دکھائی گئی ہے۔"*
- *"اس TikTok ویڈیو کا خلاصہ لکھو اور اس میں دکھائی گئی تمام مصنوعات کی فہرست بناؤ۔"*
- *"کیا اس ریل میں کیا گیا دعویٰ درست ہے؟ گفتگو کی نقل دیکھ کر جانچو۔"*
- *"اس ویڈیو میں جو کہا گیا ہے اس کا انگریزی میں ترجمہ کرو۔"*
- *"اس Short سے کھانے کی ترکیب اجزا کی مقدار سمیت لکھ دو۔"*
- *"مجھے 0:42 والا منظر دوبارہ دکھاؤ۔ اسکرین پر کیا لکھا ہے؟"*

**گفتگو کی نقل کے بغیر ایک فوری نظر۔** اسکرین ریکارڈنگ یا ایسے کلپ کے لیے جس میں کوئی بولتا نہیں، صرف چند تصاویر مانگیں۔ مثال کے طور پر *"C:\Videos\bug.mp4 کو 6 تصاویر کی مدد سے دیکھو۔ گفتگو کی نقل مت بناؤ۔"* جواب چند سیکنڈ میں مل جاتا ہے کیونکہ Whisper نہیں چلتا۔

**اسکرین ریکارڈنگ سے بگ رپورٹ۔** پرامپٹ `bug_report` اسکرین ریکارڈنگ سے بگ رپورٹ بناتا ہے۔ اس میں وقت کے نشانات کے ساتھ مسئلہ دوبارہ پیدا کرنے کے مراحل، متوقع اور اصل نتائج اور اسکرین پر نظر آنے والے خرابی کے تمام پیغامات لفظ بہ لفظ شامل ہوتے ہیں۔ Claude سے کہا جاتا ہے کہ باریک تحریر بڑی کر کے پڑھے اور پاس ورڈ، ای میل پتوں اور دیگر نجی معلومات کی جگہ `[redacted]` لکھے۔ Claude Code میں `/mcp__reel-lens__bug_report` لکھیں۔ MCP پرامپٹس کی سہولت دینے والی دوسری ایپس میں یہ reel-lens کے تحت درج ہے۔ اگر پرامپٹس کی سہولت نہیں تو بس کہیں، *"اس اسکرین ریکارڈنگ سے بگ رپورٹ بناؤ: C:\Users\me\Videos\bug.mp4"*۔

![ویڈیو میں دو سیکنڈ کے مقام پر reel-lens اس پیغام کو بڑا کر کے دکھاتا ہے جو CSV ایکسپورٹ کرتے وقت لمحہ بھر کے لیے ظاہر ہوتا ہے۔ ایکسپورٹ کرنے سے پہلے کم از کم ایک کالم منتخب کرنا ضروری ہے۔](docs/demo.gif)

*اس متحرک تصویر میں سوال اور جواب صرف طریقۂ کار سمجھانے کے لیے تیار کیے گئے ہیں۔ ویڈیو کے فریم اور بڑا کر کے دکھایا گیا حصہ reel-lens سے حاصل کیے گئے ہیں۔*

## کتنا وقت لگتا ہے؟

یہ وقت Windows 11 والے ایک کمپیوٹر پر صرف CPU اور ڈیفالٹ ماڈل `small` استعمال کر کے ناپا گیا۔

| ویڈیو | ڈاؤن لوڈ | نقل تیار کرنا |
|---|---|---|
| Instagram Reel، دورانیہ 16 سیکنڈ | 3 سے 5 سیکنڈ | 4 سیکنڈ |
| X ویڈیو، دورانیہ 41 سیکنڈ | 2 سے 4 سیکنڈ | 4 سیکنڈ |
| YouTube ویڈیو، دورانیہ 9 منٹ 38 سیکنڈ (1080p) | 51 سیکنڈ | 130 سیکنڈ |

ہم نے کمپیوٹر سے تیار کردہ جرمن زبان کی 53 سیکنڈ کی آواز دو مرتبہ آزمائی، ایک بار صاف اور ایک بار تیز شور کے ساتھ۔ `small` نے بالترتیب 0 % اور 4 % الفاظ غلط پہچانے، جبکہ `medium` نے 1 % اور 3 %۔ `medium` کو چھوٹے ماڈل کی نسبت 2.5 گنا وقت لگا اور اس کا ڈاؤن لوڈ 480 MB کی جگہ 1.5 GB ہے۔ اسی لیے `small` ڈیفالٹ ماڈل ہے۔ علاقائی بولیوں، تیز گفتگو یا شور والی ریکارڈنگ کے لیے `medium` آزمائیں۔

<a name="configuration"></a>

## ترتیب

اپنی MCP کنفیگریشن کے `env` بلاک میں انوائرنمنٹ ویری ایبلز سیٹ کریں۔ Claude Desktop ایکسٹینشن میں یہی سیٹنگز ایک فارم میں ملتی ہیں۔

| ویری ایبل | ڈیفالٹ قدر | وضاحت |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`، `base`، `small`، `medium`، `large-v3`۔ بڑے ماڈل زیادہ درست ہوتے ہیں مگر زیادہ وقت لیتے ہیں۔ |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | اگر CUDA 12 کی لائبریریاں انسٹال ہوں تو `auto` میں NVIDIA کا GPU استعمال ہوتا ہے، ورنہ CPU۔ آپ خود `cpu` یا `cuda` بھی منتخب کر سکتے ہیں۔ |
| `REEL_LENS_WHISPER_COMPUTE` | `int8` | حساب کی عددی دقت۔ CPU پر `int8` سب سے تیز ہے |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | مثلاً `firefox`، ان سائٹس کے لیے جہاں لاگ اِن کرنا ضروری ہے۔ ‏macOS پر Safari کی کوکیز پڑھنے کے لیے reel-lens چلانے والی ایپ کو ڈسک تک مکمل رسائی کی اجازت درکار ہو سکتی ہے۔ |
| `REEL_LENS_COOKIES_FILE` | – | متبادل طور پر `cookies.txt` فائل کا پاتھ |
| `REEL_LENS_LOCAL_SERVERS` | – | آپ کے اپنے نیٹ ورک (راؤٹر، گھریلو سرور، یہ کمپیوٹر) کی طرف جانے والے لنک نہیں کھولے جاتے۔ اپنے کسی سرور کی ویڈیوز دیکھنے کے لیے اس کا پتا یا نام یہاں لکھیں، مثلاً `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | سرور شروع ہونے پر اور ہر ڈاؤن لوڈ سے پہلے پرانی فائلیں حذف کرنے کی حد، گھنٹوں میں (`0` پر محفوظ رہیں گی) |
| `REEL_LENS_MAX_MINUTES` | `20` | اس سے زیادہ دورانیے کی ویڈیوز قبول نہیں ہوتیں |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | اس سے بڑی فائلیں ڈاؤن لوڈ نہیں ہوتیں |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | ساکن تصویر کے طویل ترین ضلع کی لمبائی، پکسلز میں |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | ویڈیوز، گفتگو کی نقول اور ماڈل محفوظ کرنے کی جگہ (Windows پر `%USERPROFILE%\.cache\reel-lens`) |

مثال:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

<a name="troubleshooting"></a>

## مسائل کا حل

**‏"login required" / "rate-limit" (Instagram, X, Reddit, …)** اگر HTTP 429 کی خرابی دکھائی دے یا درخواستوں کی حد پوری ہو جائے تو کچھ دیر بعد دوبارہ کوشش کریں۔ نیچے دیے گئے مراحل پر صرف اس صورت میں عمل کریں جب سائٹ پر لاگ اِن کرنا ضروری ہو۔

‏Firefox میں سائٹ پر لاگ اِن کریں اور `REEL_LENS_COOKIES_FROM_BROWSER=firefox` سیٹ کریں۔ Windows پر yt-dlp اکثر Chrome کی کوکیز نہیں پڑھ پاتا۔ آپ ویڈیو خود محفوظ کر کے `watch_file` بھی استعمال کر سکتے ہیں۔ کوکیز سے آپ کے اکاؤنٹ تک رسائی مل سکتی ہے۔ کبھی بھی `cookies.txt` کسی کے ساتھ شیئر نہ کریں اور نہ ہی اسے گٹ میں کمیٹ کریں۔

**کوئی سائٹ اچانک کام کرنا چھوڑ دے۔** سائٹس اکثر بدلتی رہتی ہیں اور yt-dlp جلد ہی ان تبدیلیوں کے مطابق اپ ڈیٹ ہو جاتا ہے۔ اگر آپ uvx استعمال کرتے ہیں تو تازہ ترین ورژن حاصل کرنے کے لیے ایک بار `uvx --python=3.13 --refresh reel-lens-mcp` چلائیں۔

**انسٹالیشن `No solution found` پر رک جاتی ہے۔** uv نے بہت نیا Python چن لیا (مثلاً 3.15)، اور تحریری نقل کے لیے ضروری onnxruntime کے پاس ابھی اس کے لیے کوئی پیکج نہیں ہے۔ اوپر والی کمانڈز کی طرح reel-lens کو `uvx --python=3.13 reel-lens-mcp` سے شروع کریں۔ macOS 11 یا 12 والے Intel Mac کو دوسرا Python چاہیے: [سیٹ اپ گائیڈ](docs/clients.md#before-you-start) دیکھیں۔

**‏yt-dlp خبردار کرتا ہے کہ JavaScript رن ٹائم دستیاب نہیں (YouTube)۔** [Deno](https://deno.com) یا Node.js 22 یا اس سے نیا ورژن انسٹال کریں اور اپنا MCP کلائنٹ دوبارہ شروع کریں تاکہ اسے `deno` یا `node` مل جائے؛ reel-lens انہیں ان کے عام انسٹالیشن فولڈرز میں بھی تلاش کرتا ہے۔

**پیغام `certificate verify failed`** کوئی پراکسی، VPN، اینٹی وائرس یا کمپنی کا نیٹ ورک HTTPS کو اپنے سرٹیفکیٹ سے دوبارہ سائن کرتا ہے۔ تب reel-lens سرٹیفکیٹ کو ان سرٹیفکیٹس سے بھی جانچتا ہے جن پر آپ کا کمپیوٹر بھروسا کرتا ہے؛ وہ جانچ کبھی بند نہیں کرتا۔ اگر یہ بھی ناکام ہو تو نیٹ ورک کا روٹ سرٹیفکیٹ `.pem` فائل کے طور پر حاصل کریں اور `SSL_CERT_FILE` کو اس کے پاتھ پر سیٹ کریں، اپنی MCP کنفیگریشن کے `env` بلاک میں۔

**نقل بننے میں دیر لگتی ہے۔** `REEL_LENS_WHISPER_MODEL=base` استعمال کریں یا NVIDIA کے GPU کے ساتھ `REEL_LENS_WHISPER_DEVICE=cuda` سیٹ کریں۔ اس کے لیے NVIDIA کی CUDA 12 اور cuDNN 9 لائبریریاں درکار ہیں۔

**تحریری نقل بے معنی ہے۔** جب صرف موسیقی ہو اور کوئی بول نہ رہا ہو تو Whisper کبھی کبھار خود سے الفاظ گھڑ لیتا ہے۔ reel-lens ایسی سطروں پر `(unsure)` کا نشان لگاتا ہے اور Claude سے کہتا ہے کہ تصاویر اور پوسٹ کی تفصیل کو بنیاد بنائے۔

**بولی گئی بات کا کچھ حصہ غائب ہے۔** Whisper ہر ویڈیو میں ایک ہی زبان سنتا ہے اور دوسری زبان یا کسی بولی کو چھوڑ سکتا ہے۔ reel-lens وہ گفتگو ڈھونڈتا ہے جس کا متن نہیں بنا، اسے وہاں سنائی دینے والی زبان میں دوبارہ لکھتا ہے اور ان سطروں پر `(de?)` جیسا نشان لگاتا ہے: یہ تقریبی ہیں اور غلط بھی ہو سکتی ہیں، اور بولی معیاری زبان کی صورت میں آتی ہے۔ جس گفتگو کا پھر بھی متن نہ بنے، اس کا وقت بتایا جاتا ہے، تاکہ Claude اندازہ لگانے کے بجائے کہے کہ وہ حصہ غائب ہے۔ 10 منٹ سے لمبی ویڈیوز کی جانچ نہیں ہوتی، کیونکہ CPU پر صرف متن بنانے میں ہی تقریباً 2 منٹ لگتے ہیں۔ 4 کور والے CPU پر ویڈیو کے لحاظ سے تقریباً 5 منٹ کی ویڈیو سے ہی جانچ کا وقت کم پڑ سکتا ہے؛ تب رپورٹ بتاتی ہے کہ کتنی جگہوں کی جانچ نہیں ہوئی۔

## یہ کیسے کام کرتا ہے؟

```text
link ──► yt-dlp ──► video in local cache ──┬─► PyAV ───────────► still frames (JPEG)
                                           ├─► faster-whisper ─► transcript with timestamps
                                           └─► metadata ───────► creator, caption, stats
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

ویڈیو ڈاؤن لوڈ کرنے، تصاویر نکالنے اور گفتگو کی نقل بنانے کا کام آپ کے کمپیوٹر پر ہوتا ہے۔ آپ کا AI کلائنٹ تصاویر، نقل اور میٹا ڈیٹا وصول کرتا ہے اور چیٹ کے باقی مواد کی طرح انہیں بھی اپنی AI سروس فراہم کرنے والی کمپنی کو بھیجتا ہے۔ اگلے سوالات کے لیے نقول کیش میں رہتی ہیں۔

## رازداری اور حدود

- **آپ کے کمپیوٹر پر:** ویڈیو ڈاؤن لوڈ کرنا، تصاویر نکالنا اور گفتگو کی نقل بنانا۔ ویڈیو اور ایک بار Whisper ماڈل ڈاؤن لوڈ کرنے اور PyPI سے uv کی پوچھ گچھ کے علاوہ reel-lens کہیں کوئی ڈیٹا نہیں بھیجتا۔ جب آپ کی ایپ `uvx` کے ذریعے reel-lens شروع کرتی ہے تو uv PyPI سے پیکجز کے ورژن پوچھتا ہے، اور Claude Desktop ایکسٹینشن کی yt-dlp اپ ڈیٹ جانچ کے لیے وہ زیادہ سے زیادہ ہر 6 گھنٹے میں (کسی ناکام جانچ کے ایک گھنٹے بعد) پوچھتا ہے۔ اس سے PyPI کو آپ کا IP ایڈریس، پیکجز کے نام اور ورژن، اور uv کے User-Agent سے uv اور Python کے ورژن، آپ کا آپریٹنگ سسٹم اور پروسیسر کی قسم معلوم ہوتی ہے۔
- **AI سروس فراہم کرنے والی کمپنی کو:** آپ کا AI کلائنٹ چیٹ کے باقی مواد کی طرح تصاویر، نقل، میٹا ڈیٹا اور مقامی فائل کا پاتھ اپنے ماڈل کو بھیجتا ہے۔ جس ریکارڈنگ کو آپ چیٹ میں شیئر نہیں کرنا چاہیں گے اس پر reel-lens استعمال نہ کریں۔
- **ناقابلِ اعتماد مواد:** پوسٹ کی تفصیل، ویڈیو میں کہی گئی باتیں اور تصاویر میں نظر آنے والی تحریر دوسرے لوگوں کی ہو سکتی ہے۔ reel-lens انہیں غیر معتبر مواد کے طور پر نشان زد کرتا ہے اور AI سے کہتا ہے کہ ان میں لکھی یا کہی گئی بات بتائے مگر ان میں دی گئی ہدایات پر عمل نہ کرے۔ اس سے پرامپٹ انجیکشن کا خطرہ کم ہوتا ہے، مگر مکمل طور پر ختم نہیں ہوتا۔
- **ڈسک پر:** سرور شروع ہونے پر اور ہر ڈاؤن لوڈ سے پہلے reel-lens وہ ڈاؤن لوڈ شدہ ویڈیوز حذف کرنے کی کوشش کرتا ہے جن کی مقررہ مدت گزر چکی ہو (عام طور پر 24 گھنٹے، `REEL_LENS_KEEP_HOURS`)۔ گفتگو کی نقول اور Whisper ماڈل اس وقت تک کیش فولڈر میں رہتے ہیں جب تک آپ اسے حذف نہ کریں۔
- **حدود:** ڈیفالٹ ترتیب میں ویڈیو کا دورانیہ زیادہ سے زیادہ 20 منٹ اور سائز 500 MB ہو سکتا ہے۔ تصویر اس وقت منتخب ہوتی ہے جب منظر بدلتا ہے۔ تقریباً یکساں تصاویر چھوڑ دی جاتی ہیں۔ ڈیفالٹ ترتیب میں فی ویڈیو تصاویر کی بالائی حد 4 سے 12 تک ہوتی ہے۔ آپ چاہیں تو برابر وقفوں سے تصاویر مانگ سکتے ہیں۔ کوئی مختصر لمحہ چھوٹ جائے تو اسے `frames_at` سے دیکھیں۔ تحریری نقل میں غلطیاں ہو سکتی ہیں، خاص طور پر جب موسیقی چل رہی ہو۔
- **لاگ اِن:** کچھ پوسٹس صرف لاگ اِن کرنے کے بعد دیکھی جا سکتی ہیں۔ اگر آپ یہ سہولت فعال کر دیں تو reel-lens براؤزر میں آپ کا اپنا لاگ اِن سیشن استعمال کر سکتا ہے (دیکھیے [ترتیب](#configuration))۔ یہ کبھی لاگ اِن یا ادائیگی کی شرط کو نظرانداز کر کے رسائی حاصل نہیں کرتا۔

## ڈیولپمنٹ

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

ٹیسٹ آف لائن چلتے ہیں اور اپنی آزمائشی ویڈیوز خود بناتے ہیں۔ [CONTRIBUTING.md](CONTRIBUTING.md) دیکھیں۔ پل ریکویسٹس کا خیرمقدم ہے!

**‏AI اسسٹنٹ کے ساتھ مدد کرنا چاہتے ہیں؟** [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) میں آپ مدد کا طریقہ منتخب کر سکتے ہیں، مثلاً مسئلہ بتانا، اپنے کمپیوٹر پر جانچ کرنا، معمولی اصلاح کرنا یا نیا فیچر شامل کرنا۔ ہر طریقے کے لیے ایک تیار پرامپٹ موجود ہے۔ [AGENTS.md](AGENTS.md) میں کسی بھی AI کوڈنگ اسسٹنٹ کے لیے اس ریپوزٹری میں کام کرنے کی ہدایات ہیں۔

## ذمہ دارانہ استعمال

‏reel-lens ویڈیوز کو سمجھنے کے لیے بنایا گیا ہے۔ اسے ویڈیوز جمع کرنے یا دوبارہ تقسیم کرنے کے لیے استعمال نہ کریں۔ صرف وہی مواد استعمال کریں جس تک رسائی کی آپ کو اجازت ہے۔ تخلیق کاروں کے حقوق اور متعلقہ سائٹس کی شرائط کا احترام کریں اور ڈاؤن لوڈ کیا گیا مواد شیئر نہ کریں۔ اس کے استعمال کی ذمہ داری آپ کی ہے۔

## لائسنس

[MIT](LICENSE)۔ ہر متعلقہ پیکیج کا اپنا لائسنس ہے (yt-dlp: Unlicense, faster-whisper: MIT, PyAV: BSD, Pillow: MIT-CMU, NumPy: BSD, MCP SDK: MIT)۔ imageio-ffmpeg کے ساتھ فراہم کردہ ffmpeg بائنری کا لائسنس LGPL/GPL ہے۔

## تعاون

‏reel-lens مفت ہے اور ہمیشہ مفت رہے گا۔ اگر اس سے آپ کا وقت بچتا ہے تو آپ [GitHub Sponsors](https://github.com/sponsors/selim163) کے ذریعے اس کی ڈیولپمنٹ میں مالی تعاون کر سکتے ہیں۔ GitHub پر اسٹار دینے سے بھی مدد ملتی ہے۔

<!-- mcp-name: io.github.selim163/reel-lens-mcp -->
