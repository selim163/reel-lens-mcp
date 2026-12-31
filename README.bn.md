![reel-lens: একটি উজ্জ্বল লেন্স ভিডিও থেকে স্থিরচিত্র, অডিও ও সময়চিহ্নসহ কথার প্রতিলিপি তৈরি করছে। আপনার কম্পিউটারে বিনা খরচে Claude-কে যেকোনো ভিডিও দেখান, তা TikTok, Instagram, YouTube, X বা স্থানীয় ফাইলের ভিডিও হোক।](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · **বাংলা** · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 — Claude ও অন্যান্য AI সহকারীকে ভিডিও দেখান

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**ভিডিওর লিংক পেস্ট করুন। আপনার AI সহকারী সেটি দেখে কাজে লেগে যাবে।**
TikTok, Instagram Reel, YouTube ভিডিও আর স্ক্রিন রেকর্ডিংকে কোড, বাগ রিপোর্ট, রেসিপি ও নোটে পরিণত করুন। ফ্রি ও ওপেন সোর্স, কোনো API কী লাগে না: ভিডিও ডাউনলোড, স্থিরচিত্র সংগ্রহ ও প্রতিলিপি তৈরি হয় আপনার নিজের কম্পিউটারেই।

> এটি ইংরেজি README-এর অনুবাদ। কোনো অমিল থাকলে [ইংরেজি সংস্করণ](README.md) অনুসরণ করুন।

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
You:    Watch this reel and build me exactly the app it shows: https://www.instagram.com/reel/...
Claude: [watch_video] The reel shows a habit tracker with a weekly grid and a streak counter.
        At 0:12 a habit is added, at 0:27 dark mode turns on. Here is the app: ...
```

## এটি দিয়ে যা করতে পারেন

- 🛠️ **ভিডিওতে যা দেখানো হয়েছে, তা বানিয়ে নিন:** কোনো অ্যাপের ডেমো বা কোডিং টিউটোরিয়ালের লিংক পেস্ট করে বলুন *"এটা দেখে আমাকে হুবহু একই অ্যাপ বানিয়ে দাও।"* স্ক্রিনে কী ঘটছে Claude তা দেখে এবং কোড বড় করে দেখতে পারে।
- 🐞 **স্ক্রিন রেকর্ডিং থেকে বাগ রিপোর্ট তৈরি করুন:** সময়সহ সমস্যা আবার ঘটানোর ধাপ আর প্রতিটি ত্রুটির বার্তা হুবহু।
- 🍳 **রিল থেকে কাজের অংশটুকু বের করুন:** পরিমাণসহ রেসিপি, ব্যায়ামের পরিকল্পনা, সারাংশ, অনুবাদ বা তথ্য যাচাই।

[নিজের ভিডিওর জন্য কপি করে ব্যবহার করার মতো প্রম্পট (ইংরেজিতে)](docs/examples.md)

reel-lens একটি স্থানীয় [MCP](https://modelcontextprotocol.io) সার্ভার। ভিডিও বুঝতে Claude-এর যা দরকার, তা এই সার্ভার সরবরাহ করে।

- 📝 **কী বলা হয়েছে:** সময়চিহ্নসহ কথার প্রতিলিপি, যা আপনার কম্পিউটারে [faster-whisper](https://github.com/SYSTRAN/faster-whisper) দিয়ে তৈরি হয়
- 🖼️ **কী দেখা যাচ্ছে:** পুরো ভিডিওর প্রতিটি দৃশ্য থেকে একটি করে স্থিরচিত্র এবং আপনার চাওয়া যেকোনো মুহূর্তের ছবি
- 🏷️ **প্রাসঙ্গিক তথ্য:** নির্মাতা, পোস্টের ক্যাপশন, তারিখ, ভিউ ও লাইকের সংখ্যা

## একটি কমান্ডেই ইনস্টল

আপনার কম্পিউটারে [uv](https://docs.astral.sh/uv/getting-started/installation/) থাকলে এই কমান্ড reel-lens-কে Claude Code-এ যোগ করে:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop (এর জন্যও uv লাগবে): [এক্সটেনশন](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) ডাউনলোড করে তাতে ডাবল-ক্লিক করুন ([বিস্তারিত](#quick-start))। Intel Mac-এ চলে না: দেখুন [কোন কম্পিউটারে চলে](docs/clients.md#which-computers-work)।

ChatGPT ডেস্কটপ অ্যাপ (এর জন্যও uv লাগবে): এই কমান্ডটি চালান, তারপর অ্যাপটি আবার চালু করে Plugins → Personal-এ প্লাস বোতাম দিয়ে reel-lens যোগ করুন:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

এরপর reel-lens Codex চ্যাটে এবং আপনার কম্পিউটারে চলা Work চ্যাটে কাজ করবে ([বিস্তারিত, ইংরেজিতে](docs/clients.md#chatgpt-desktop-app-and-codex))।

Cursor (এর জন্যও uv লাগবে): বোতামে ক্লিক করুন, তারপর Cursor-এ ইনস্টলেশন নিশ্চিত করুন ([বিস্তারিত, ইংরেজিতে](docs/clients.md#cursor))।

[![Cursor-এ ইনস্টল করুন](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

VS Code-এর জন্য এখানে কোনো বোতাম নেই: এর ইনস্টল লিংক প্রতিটি টুল কলের জন্য সেই দীর্ঘ সময়সীমা সেট করতে পারে না, যা Copilot-এ reel-lens-এর দরকার। তাই [Copilot-এর ধাপগুলো](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (ইংরেজিতে) অনুসরণ করুন। অন্যান্য অ্যাপের জন্য [সেটআপ নির্দেশিকা](docs/clients.md) (ইংরেজিতে) অনুসরণ করুন।

## যেগুলোর সঙ্গে কাজ করে

**পরীক্ষা করা হয়েছে** (Windows 11, ডিসেম্বর 2026) TikTok, Instagram Reels, YouTube ও X-এ। প্রতিটি সাইটেই ভিডিও ডাউনলোড, স্থিরচিত্র সংগ্রহ ও প্রতিলিপি তৈরির সুবিধা পরীক্ষা করেছি।

**yt-dlp সমর্থন করে, তবে আমরা পরীক্ষা করিনি:** Facebook, Reddit, Vimeo, Twitch ক্লিপ, Bilibili এবং [yt-dlp সমর্থিত অন্য সব সাইট](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)। কিছু পোস্ট দেখতে লগইন করতে হয়। আমাদের পরীক্ষায় Reddit-এর একটি ভিডিওতে এমনটি হয়েছিল। দেখুন [সমস্যার সমাধান](#troubleshooting)।

কম্পিউটারে রাখা ভিডিও ও অডিও ফাইলও ব্যবহার করা যায় (mp4, mov, mkv, webm, avi, ts, wmv, gif, mp3, m4a, ogg, opus, wav, flac ইত্যাদি)।

**AI অ্যাপ:** Claude Code ও Claude Desktop-এ (Windows 11) পরীক্ষিত। স্থানীয় MCP সার্ভার চালু করতে পারে এমন যেকোনো অ্যাপ reel-lens ব্যবহার করতে পারে। [সেটআপ নির্দেশিকায়](docs/clients.md) (ইংরেজিতে) এমন প্রায় 20টি অ্যাপের কথা আছে, যেমন ChatGPT ডেস্কটপ অ্যাপ (Codex), Cursor, VS Code-এ GitHub Copilot, Gemini CLI, Windsurf, Zed ও LM Studio। Windows-এ আগে থেকেই সংযুক্ত Codex ডেস্কটপ চ্যাটে `frames_at` দিয়ে স্থানীয় ভিডিওর 0:02 সময়ের ফ্রেমের একটি অংশ দেখে ত্রুটির বার্তাটি পড়তে পেরেছি। বাকি নির্দেশনা নির্মাতাদের ডকুমেন্টেশন থেকে নেওয়া এবং এখনো পরীক্ষা করা হয়নি।

<a name="quick-start"></a>

## দ্রুত শুরু করুন

আপনার [uv](https://docs.astral.sh/uv/getting-started/installation/) লাগবে (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`, Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`)। reel-lens-এর সঙ্গেই ffmpeg দেওয়া আছে।

Apple silicon-যুক্ত Mac-এ macOS 14 বা তার চেয়ে নতুন সংস্করণ লাগবে। Intel Mac-এ আগে `xcode-select --install` এবং `brew install openssl@3 rust` চালান: সেখানে uv একটি প্যাকেজ (cryptography) সোর্স থেকে তৈরি করে, তাই প্রথমবার চালু হতে কয়েক মিনিট লাগে।

YouTube-এর জন্য চাইলে [Deno](https://deno.com) ইনস্টল করতে পারেন (Windows: `winget install DenoLand.Deno`, macOS: `brew install deno`), অথবা Node.js 22 বা নতুনতর সংস্করণ ব্যবহার করতে পারেন। YouTube-এর JavaScript চ্যালেঞ্জ সমাধান করতে yt-dlp এটি ব্যবহার করে। এ দুটির কোনোটি না থাকলেও YouTube কাজ করে, তবে কম ভিডিও ফরম্যাট পাওয়া যায়। yt-dlp দলের ধারণা, ভবিষ্যতে এই সীমাবদ্ধতা আরও বাড়বে। অন্য সাইটের জন্য এটি লাগে না।

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Claude Desktop-এ এক্সটেনশন হিসেবে** — আগে uv ইনস্টল করুন (উপরে দেখুন, Claude Desktop এটি দিয়েই reel-lens চালায়), তারপর [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) ডাউনলোড করে ডাবল-ক্লিক করুন, অথবা Claude Desktop-এর উইন্ডোতে টেনে আনুন (অথবা Settings → Extensions → Advanced settings → Install Extension…)। Claude Desktop আইকনসহ reel-lens দেখায় এবং ইনস্টল করার আগে অনুমতি চায়; [কনফিগারেশন](#configuration) অংশের সেটিংস একটি ফর্ম হিসেবে দেখা যায়। এক্সটেনশন নিজেই yt-dlp হালনাগাদ রাখে: সর্বোচ্চ প্রতি 6 ঘণ্টায় একবার (কোনো যাচাই ব্যর্থ হলে এক ঘণ্টা পরে) এটি ব্যাকগ্রাউন্ডে PyPI-তে খোঁজে এমন নতুন yt-dlp আছে কি না, যা অন্তত এক দিন আগে প্রকাশিত হয়েছে, এবং Claude Desktop পরেরবার চালু হলে সেটি ব্যবহার করা শুরু করে। এক্সটেনশন অথবা নিচের কনফিগ ফাইল, যেকোনো একটি ব্যবহার করুন, দুটো একসঙ্গে নয়; না হলে প্রতিটি টুল দুবার দেখা যাবে। Intel Mac-এ এক্সটেনশন কাজ করে না: এটি স্পিচ রিকগনিশনের সবচেয়ে নতুন প্যাকেজগুলো ইনস্টল করে, আর Intel Mac-এর জন্য সেগুলোর কোনো তৈরি বিল্ড নেই (প্যাকেজ রিজলভ করে জানা গেছে, Intel Mac-এ পরীক্ষা করা হয়নি)। সেখানে কনফিগ ফাইল ব্যবহার করুন, যেমনটা [কোন কম্পিউটারে চলে](docs/clients.md#which-computers-work) অংশে বলা আছে।

**কনফিগ ফাইল দিয়ে Claude Desktop** — নিচের অংশটি `claude_desktop_config.json` ফাইলে যোগ করুন (Settings → Developer → Edit Config)। তারপর Claude Desktop আবার চালু করুন।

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

Claude Desktop যদি `uvx` খুঁজে না পায়, তাহলে পুরো পাথ লিখুন (Windows: `C:\\Users\\<you>\\.local\\bin\\uvx.exe`)।

একই JSON Cursor, Windsurf এবং আরও অনেক MCP ক্লায়েন্টে কাজ করে। VS Code-এ GitHub Copilot-এর জন্য অন্য একটি ফাইল এবং প্রতিটি টুল কলের জন্য দীর্ঘতর সময়সীমা লাগে: [সেটআপ নির্দেশিকা](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (ইংরেজিতে) দেখুন। প্রথমবার চালু হতে প্রায় এক মিনিট লাগে। এ সময় uv প্রয়োজনীয় সবকিছু ইনস্টল করে। প্রথম প্রতিলিপি তৈরির সময় একবার Whisper মডেলটি ডাউনলোড হয় (`small` প্রায় 480 MB)। সংযোগ আটকে গেলে ডাউনলোড যেখানে থেমেছিল সেখান থেকেই আবার শুরু হয়।

> reel-lens একটি স্থানীয় সার্ভার (stdio)। এটি আপনার কম্পিউটারের ডেস্কটপ অ্যাপ ও কমান্ড লাইনে চলে। Claude-এর মোবাইল অ্যাপে বা ব্রাউজারে claude.ai-এ এটি চলে না।

## AI সহকারী দিয়ে ইনস্টল করুন

নিজে কমান্ড লিখতে চান না? নিচের প্রম্পটটি Claude Code বা অন্য কোনো কোডিং এজেন্টে পেস্ট করুন। এজেন্ট uv পরীক্ষা করে reel-lens সেট আপ করবে। সেটআপের বাইরে কিছু বদলানোর আগে আপনার অনুমতি চাইবে এবং শেষে সবকিছু কাজ করছে কি না জানাবে।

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

## টুল

| টুল | কী করে |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | লিংক থেকে ভিডিও এনে মেটাডেটা, ক্যাপশন, প্রতিলিপি ও স্থিরচিত্র ফেরত দেয়; লিংকে একাধিক ভিডিও থাকলে `number` দিয়ে অন্যটি বেছে নেওয়া যায় |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | আপনার কম্পিউটারে থাকা ভিডিও বা অডিও ফাইলের জন্য একই কাজ করে, যেমন স্ক্রিন রেকর্ডিং বা ভয়েস মেসেজ; `transcript_from` দীর্ঘ প্রতিলিপির বাকি অংশ এনে দেয় |
| `frames_at(path, seconds?, crop?, between?)` | নির্দিষ্ট মুহূর্তের স্থিরচিত্র দেখায়। `crop` দিয়ে ছবির অংশবিশেষ বড় করে দেখা যায়, যেমন ছোট অক্ষরে লেখা ত্রুটির বার্তা পড়ার জন্য। `between` ভিডিওর একটি পুরো অংশকে একটি শিটে সর্বোচ্চ 64টি ছোট ছবি হিসেবে দেখায়, যাতে সময় জানা নেই এমন মুহূর্ত খুঁজে পাওয়া যায় |

প্রম্পটের উদাহরণ:

- *"এই রিলটা দেখে ঠিক এতে দেখানো অ্যাপটির মতো একটা অ্যাপ বানিয়ে দাও।"*
- *"এই TikTok ভিডিওর সারাংশ দাও আর এতে দেখানো সব পণ্যের তালিকা তৈরি করো।"*
- *"এই রিলে যে দাবি করা হয়েছে তা কি সত্যি? প্রতিলিপি দেখে যাচাই করো।"*
- *"এই ভিডিওতে যা বলা হয়েছে তা ইংরেজিতে অনুবাদ করো।"*
- *"এই Short থেকে উপকরণের পরিমাণসহ রেসিপিটা লিখে দাও।"*
- *"0:42-এর দৃশ্যটা আবার দেখাও। পর্দায় কী লেখা আছে?"*

**প্রতিলিপি ছাড়া দ্রুত দেখে নিন।** স্ক্রিন রেকর্ডিং বা কথাবার্তাহীন ক্লিপের ক্ষেত্রে প্রতিলিপি ছাড়া শুধু কয়েকটি ছবি চাইতে পারেন। যেমন *"C:\Videos\bug.mp4 থেকে 6টি ছবি নিয়ে ভিডিওটা দেখো। প্রতিলিপি লাগবে না।"* Whisper চলে না বলে কয়েক সেকেন্ডেই উত্তর পাওয়া যায়।

**শুধু কথাগুলো।** বক্তৃতা, পডকাস্ট ও সাক্ষাৎকারের ক্ষেত্রে ছবি ছাড়া শুধু প্রতিলিপি চাইতে পারেন। সাইট অডিও আলাদাভাবে দিলে reel-lens তখন শুধু অডিও ডাউনলোড করে।

**সাইট কোনো অংশ না দিলে।** শুধু শব্দ বা শুধু ছবি পাওয়া গেলে reel-lens সেই অংশ দিয়েই কাজ করে এবং সাইটে থাকলে তার সাবটাইটেল বা ছোট প্রিভিউ ছবি যোগ করে। উত্তরে তখন লেখা থাকে যে এটি আংশিক ফলাফল এবং কী পাওয়া যায়নি।

**ভিডিওতে আগে থেকেই সাবটাইটেল থাকলে।** 10 মিনিট বা তার বেশি দৈর্ঘ্যের ভিডিওতে reel-lens কয়েকটি জায়গায় সেগুলো অডিওর সঙ্গে মিলিয়ে দেখে এবং সেখানে মিললে তবেই প্রতিলিপি হিসেবে নেয়, যা নিজে প্রতিলিপি তৈরির চেয়ে অনেক দ্রুত। না মিললে reel-lens নিজেই অডিও থেকে প্রতিলিপি তৈরি করে। উত্তরে উৎস লেখা থাকে, আর আপনি যেকোনো সময় reel-lens-এর নিজের তৈরি প্রতিলিপি চাইতে পারেন।

**স্ক্রিন রেকর্ডিং থেকে বাগ রিপোর্ট।** `bug_report` প্রম্পটটি স্ক্রিন রেকর্ডিং থেকে বাগ রিপোর্ট তৈরি করে। এতে থাকে সময়চিহ্নসহ সমস্যাটি আবার ঘটানোর ধাপ, প্রত্যাশিত ও প্রকৃত আচরণ এবং পর্দায় দেখা প্রতিটি ত্রুটির বার্তা হুবহু। Claude-কে ছোট লেখা বড় করে পড়তে এবং পাসওয়ার্ড, ইমেল ঠিকানা ও অন্যান্য ব্যক্তিগত তথ্যের জায়গায় `[redacted]` বসাতে বলা হয়। Claude Code-এ `/mcp__reel-lens__bug_report` লিখুন। MCP প্রম্পট সমর্থন করে এমন অন্য অ্যাপে এটি reel-lens-এর অধীনে পাবেন। প্রম্পটের সুবিধা না থাকলে সরাসরি বলুন, *"এই স্ক্রিন রেকর্ডিং থেকে বাগ রিপোর্ট তৈরি করো: C:\Users\me\Videos\bug.mp4"*।

![ভিডিওর 0:02 সময়ে CSV এক্সপোর্টের সময় ক্ষণিকের জন্য দেখা দেওয়া ত্রুটির বার্তাটি বড় করে দেখায় reel-lens। এক্সপোর্টের আগে অন্তত একটি কলাম বেছে নিতে হবে।](docs/demo.gif)

*এই GIF-এ কাজের ধাপ বোঝাতে প্রশ্ন ও উত্তর সাজিয়ে দেখানো হয়েছে। ভিডিওর ফ্রেম ও বড় করে দেখানো অংশটি এসেছে reel-lens থেকে।*

## কত দ্রুত কাজ করে?

Windows 11 চালিত একটি কম্পিউটারে শুধু CPU ও ডিফল্ট মডেল `small` ব্যবহার করে সময় মাপা হয়েছে।

| ভিডিও | ডাউনলোড | প্রতিলিপি তৈরি |
|---|---|---|
| 16 সেকেন্ডের Instagram Reel | 3–5 s | 4 s |
| 41 সেকেন্ডের X ভিডিও | 2–4 s | 4 s |
| 9 মিনিট 38 সেকেন্ডের YouTube ভিডিও (1080p) | 51 s | 130 s |

পরীক্ষায় কম্পিউটারে তৈরি 53 সেকেন্ডের জার্মান কথার অডিও ব্যবহার করা হয়েছে। একবার শব্দ ছিল পরিষ্কার, আরেকবার পেছনে জোরে গোলমাল ছিল। দুই ক্ষেত্রে `small` যথাক্রমে 0 % ও 4 % শব্দ ভুল শনাক্ত করেছে। `medium`-এর ক্ষেত্রে হার ছিল 1 % ও 3 %। `medium` মডেলটির সময় লেগেছে 2.5 গুণ। ডাউনলোডও 480 MB-এর বদলে 1.5 GB। এ কারণেই `small` ডিফল্ট। উপভাষা, দ্রুত বলা কথা বা কোলাহলপূর্ণ অডিওর জন্য `medium` ব্যবহার করে দেখুন।

<a name="configuration"></a>

## কনফিগারেশন

আপনার MCP কনফিগারেশনের `env` ব্লকে এনভায়রনমেন্ট ভেরিয়েবলগুলো সেট করুন। Claude Desktop এক্সটেনশনে একই সেটিংস একটি ফর্মে পাওয়া যায়।

| ভেরিয়েবল | ডিফল্ট | অর্থ |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`। বড় মডেল বেশি নির্ভুল হলেও সময় বেশি নেয়। |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` বেছে নিলে CUDA 12 লাইব্রেরি ইনস্টল করা থাকলে NVIDIA GPU ব্যবহৃত হয়, অন্যথায় CPU। চাইলে `cpu` বা `cuda` সেট করতে পারেন। |
| `REEL_LENS_WHISPER_COMPUTE` | `int8` | গণনার প্রিসিশন। CPU-তে `int8` সবচেয়ে দ্রুত |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | যেমন `firefox`, যেসব সাইটে লগইন করা দরকার সেগুলোর জন্য। Safari-এর কুকি পড়তে macOS-এ যে অ্যাপটি reel-lens চালু করে, সেটির Full Disk Access অনুমতি লাগতে পারে। |
| `REEL_LENS_COOKIES_FILE` | – | বিকল্প হিসেবে `cookies.txt` ফাইলের পাথ |
| `REEL_LENS_LOCAL_SERVERS` | – | আপনার নিজের নেটওয়ার্কের (রাউটার, হোম সার্ভার, এই কম্পিউটার) লিংক খোলা হয় না। নিজের সার্ভারের ভিডিও দেখতে এখানে তার ঠিকানা বা নাম লিখুন, যেমন `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | সার্ভার চালুর সময় ও ডাউনলোডের আগে পুরোনো ডাউনলোড মুছতে যে সময়সীমা ব্যবহার করা হয় (ঘণ্টায়) (`0` দিলে রেখে দেওয়া হয়) |
| `REEL_LENS_UPDATE_HOURS` | `24` | লিংক ডাউনলোডের সময় reel-lens কত ঘণ্টা পরপর PyPI-কে নিজের সর্বশেষ সংস্করণ জিজ্ঞেস করতে পারে (`0` = কখনো নয়) |
| `REEL_LENS_MAX_MINUTES` | `240` | লিংক থেকে আনা ভিডিও এর চেয়ে দীর্ঘ হলে নেওয়া হয় না; আপনার নিজের ফাইলের ক্ষেত্রে প্রতিলিপি এত মিনিট পর্যন্ত হয় (কমপক্ষে 720) |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | এর চেয়ে বড় ফাইল ডাউনলোড করা হয় না |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | স্থিরচিত্রের দীর্ঘতম বাহুর দৈর্ঘ্য, পিক্সেলে |
| `REEL_LENS_REPLY_SECONDS` | `25` | এত সেকেন্ড পরে কল তখন পর্যন্ত তৈরি প্রতিলিপি নিয়ে উত্তর দেয়; বাকিটা Claude পরে চেয়ে নেয় |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | ভিডিও, প্রতিলিপি ও মডেল রাখার স্থান (Windows: `%USERPROFILE%\.cache\reel-lens`) |

উদাহরণ:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

<a name="troubleshooting"></a>

## সমস্যার সমাধান

**কী সমস্যা বুঝতে পারছেন না।** টার্মিনালে `uvx --python=3.13 reel-lens-mcp --doctor` চালান। reel-lens আপনার কম্পিউটারে যা খুঁজে পায় (yt-dlp, JavaScript রানটাইম, সার্টিফিকেটের তালিকা, ক্যাশ ফোল্ডার ও Whisper) তা দেখায় এবং যেগুলো দেখা দরকার সেগুলো চিহ্নিত করে। এটি আপনার হোম ফোল্ডার, কুকি বা ফাইলের নাম দেখায় না, তাই ফলাফলটি কোনো issue-তে পেস্ট করতে পারেন। `--network` দিলে এটি YouTube, Hugging Face ও PyPI-এর সংযোগও পরীক্ষা করে।

**"login required" / "rate-limit" (Instagram, X, Reddit, …)** HTTP 429 দেখালে বা অনুরোধের সীমা পেরিয়ে গেলে কিছুক্ষণ অপেক্ষা করে আবার চেষ্টা করুন। সাইটে লগইন করা বাধ্যতামূলক হলেই নিচের ধাপগুলো অনুসরণ করুন।

Firefox-এ সাইটটিতে লগইন করে `REEL_LENS_COOKIES_FROM_BROWSER=firefox` সেট করুন। Windows-এ yt-dlp প্রায়ই Chrome-এর কুকি পড়তে পারে না। চাইলে নিজে ভিডিও সেভ করে `watch_file` ব্যবহার করুন। কুকি দিয়ে আপনার অ্যাকাউন্টে প্রবেশ করা যায়। কখনো `cookies.txt` অন্যকে দেবেন না বা গিটে কমিট করবেন না।

**কোনো সাইট হঠাৎ কাজ করা বন্ধ করেছে।** সাইটগুলো প্রায়ই বদলায়। yt-dlp-ও দ্রুত সেই অনুযায়ী আপডেট হয়। uvx ব্যবহার করলে সর্বশেষ সংস্করণ পেতে একবার `uvx --python=3.13 --refresh reel-lens-mcp` চালান।

**ইনস্টলেশন `No solution found` দেখিয়ে থেমে যায়।** uv খুব নতুন একটি Python বেছে নিয়েছে (যেমন 3.15), আর প্রতিলিপির জন্য দরকারি onnxruntime-এর এখনও সেই সংস্করণের জন্য কোনো প্যাকেজ নেই। ওপরের কমান্ডগুলোর মতো `uvx --python=3.13 reel-lens-mcp` দিয়ে reel-lens চালু করুন। macOS 11 বা 12 সংস্করণের Intel Mac-এর জন্য অন্য Python লাগে: [সেটআপ নির্দেশিকা](docs/clients.md#before-you-start) দেখুন।

**yt-dlp জানাচ্ছে যে JavaScript রানটাইম পাওয়া যায়নি (YouTube)।** [Deno](https://deno.com) বা Node.js 22 অথবা নতুনতর সংস্করণ ইনস্টল করে MCP ক্লায়েন্ট আবার চালু করুন, যাতে সেটি `deno` বা `node` খুঁজে পায়; reel-lens এগুলো সাধারণ ইনস্টল ফোল্ডারেও খোঁজে।

**`certificate verify failed`** কোনো প্রক্সি, VPN, অ্যান্টিভাইরাস বা কোম্পানির নেটওয়ার্ক নিজের সার্টিফিকেট দিয়ে HTTPS আবার সই করে। তখন reel-lens আপনার কম্পিউটার যেসব সার্টিফিকেটে আস্থা রাখে সেগুলো দিয়েও সার্টিফিকেট যাচাই করে; যাচাই কখনো বন্ধ করে না। তাতেও ব্যর্থ হলে নেটওয়ার্কের রুট সার্টিফিকেট `.pem` ফাইল হিসেবে নিন এবং `SSL_CERT_FILE`-এ তার পাথ দিন, MCP কনফিগারেশনের `env` ব্লকে।

**প্রতিলিপি তৈরি হতে অনেক সময় লাগছে।** `REEL_LENS_WHISPER_MODEL=base` ব্যবহার করুন অথবা NVIDIA GPU থাকলে `REEL_LENS_WHISPER_DEVICE=cuda` সেট করুন। এর জন্য NVIDIA-এর CUDA 12 ও cuDNN 9 লাইব্রেরি লাগবে।

**প্রতিলিপির কোনো মানে হচ্ছে না।** কথা ছাড়া শুধু সংগীত থাকলে Whisper কখনো কখনো শব্দ বানিয়ে লেখে। reel-lens এমন লাইনে `(unsure)` চিহ্ন দেয় এবং Claude-কে স্থিরচিত্র ও ক্যাপশনের ওপর নির্ভর করতে বলে।

**কথার একটা অংশ প্রতিলিপিতে নেই।** Whisper প্রতিটি ভিডিওতে একটাই ভাষা শোনে, তাই দ্বিতীয় কোনো ভাষা বা উপভাষা বাদ পড়তে পারে। reel-lens প্রতিলিপি না হওয়া কথা খুঁজে বের করে, সেখানে যে ভাষা শোনে সেই ভাষায় আবার প্রতিলিপি করে, আর সেই লাইনগুলোতে `(de?)`-এর মতো চিহ্ন দেয়: এগুলো আনুমানিক এবং ভুলও হতে পারে, আর উপভাষা আসে প্রমিত ভাষা হিসেবে। এর পরেও যে কথা লেখা হয় না, তার সময় জানানো হয়, যাতে Claude আন্দাজ না করে বলে যে অংশটা নেই। 10 মিনিটের বেশি লম্বা ভিডিওতে এমন কথার শুধু সময় জানানো হয়, 5 সেকেন্ড বা তার বেশি হলে, আর তা আবার প্রতিলিপি করা হয় না, কারণ CPU-তে শুধু প্রতিলিপি করতেই প্রায় 2 মিনিট লাগে। প্রতিলিপির পর যাচাইয়ে সর্বোচ্চ প্রায় 90 সেকেন্ড লাগে; ধীর কম্পিউটারে তা যথেষ্ট না হলে রিপোর্টে বলা থাকে কতগুলো জায়গা যাচাই হয়নি।

## যেভাবে কাজ করে

```text
link ──► yt-dlp ──► video in local cache ──┬─► PyAV ───────────► still frames (JPEG)
                                           ├─► faster-whisper ─► transcript with timestamps
                                           └─► metadata ───────► creator, caption, stats
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

ভিডিও ডাউনলোড, স্থিরচিত্র সংগ্রহ ও প্রতিলিপি তৈরি আপনার কম্পিউটারেই হয়। আপনার AI ক্লায়েন্ট ছবি, প্রতিলিপি ও মেটাডেটা গ্রহণ করে এবং চ্যাটের অন্যান্য বিষয়বস্তুর মতো সেগুলোও AI সেবাদাতার কাছে পাঠায়। পরবর্তী প্রশ্নের জন্য প্রতিলিপি ক্যাশে থাকে।

## গোপনীয়তা ও সীমাবদ্ধতা

- **আপনার কম্পিউটারে যা হয়:** ভিডিও ডাউনলোড, স্থিরচিত্র সংগ্রহ ও প্রতিলিপি তৈরি। ভিডিও ডাউনলোড, একবার Whisper মডেল ও আওয়াজ চেনার একটি ছোট মডেল (6 MB) ডাউনলোড এবং PyPI-এর কাছে uv-এর অনুরোধ ছাড়া reel-lens কোথাও কিছু পাঠায় না। আপনার অ্যাপ `uvx` দিয়ে reel-lens চালু করলে uv PyPI-কে প্যাকেজের সংস্করণ জিজ্ঞেস করে, আর Claude Desktop এক্সটেনশনের yt-dlp হালনাগাদ যাচাইয়ের জন্য সর্বোচ্চ প্রতি 6 ঘণ্টায় একবার (কোনো যাচাই ব্যর্থ হলে এক ঘণ্টা পরে) জিজ্ঞেস করে। এতে PyPI আপনার IP ঠিকানা, প্যাকেজের নাম ও সংস্করণ, আর uv-এর User-Agent থেকে uv ও Python-এর সংস্করণ, আপনার অপারেটিং সিস্টেম ও প্রসেসরের ধরন জানতে পারে। আরও একটি ব্যতিক্রম আছে: লিংক ডাউনলোডের সময় reel-lens দিনে সর্বোচ্চ একবার PyPI-কে নিজের সর্বশেষ সংস্করণ জিজ্ঞেস করে, যাতে নতুন বা প্রত্যাহার করা সংস্করণের কথা আপনি জানতে পারেন। এতে PyPI আপনার IP ঠিকানা জানতে পারে, কিন্তু আপনার বা ভিডিও সম্পর্কে কিছুই জানতে পারে না; `REEL_LENS_UPDATE_HOURS=0` এটি বন্ধ করে।
- **AI সেবাদাতার কাছে যা যায়:** চ্যাটের অন্যান্য বিষয়বস্তুর মতো আপনার AI ক্লায়েন্ট ছবি, প্রতিলিপি, মেটাডেটা ও স্থানীয় ফাইলের পাথ (আপনার হোম ফোল্ডার সেখানে `~` হিসেবে লেখা থাকে) মডেলের কাছে পাঠায়। যে রেকর্ডিং চ্যাটে শেয়ার করতে চান না, সেটির জন্য reel-lens ব্যবহার করবেন না।
- **অবিশ্বস্ত বিষয়বস্তু:** ক্যাপশন, ভিডিওতে বলা কথা এবং স্থিরচিত্রে দেখা যাওয়া লেখা অন্যদের কাছ থেকে আসতে পারে। reel-lens এগুলোকে অবিশ্বস্ত হিসেবে চিহ্নিত করে এবং AI-কে বলে এগুলোতে কী আছে তা জানাতে, কিন্তু এর ভেতরের নির্দেশ পালন না করতে। এতে প্রম্পট ইনজেকশনের ঝুঁকি কমে, তবে পুরোপুরি দূর হয় না।
- **ডিস্কে যা থাকে:** সার্ভার চালুর সময় এবং প্রতিবার ডাউনলোডের আগে reel-lens নির্ধারিত সময়সীমা পেরিয়ে যাওয়া ডাউনলোড করা ভিডিওগুলো মুছে ফেলার চেষ্টা করে (ডিফল্ট 24 ঘণ্টা, `REEL_LENS_KEEP_HOURS`)। সেগুলোর প্রতিলিপিও একসঙ্গে মুছে যায়। আপনি ক্যাশ ফোল্ডারটি না মোছা পর্যন্ত আপনার নিজের ফাইলের প্রতিলিপি (অসমাপ্তগুলোও) ও Whisper মডেল সেখানে থাকে। `uvx --python=3.13 reel-lens-mcp --clear-cache` সেখানকার যেসব ভিডিও ও প্রতিলিপি নিশ্চিতভাবে reel-lens তৈরি করেছে, সেগুলো একবারে মুছে ফেলে এবং বাকিগুলোর নাম জানায়।
- **সীমা:** ডিফল্টভাবে ভিডিও সর্বোচ্চ 4 ঘণ্টার এবং 500 MB পর্যন্ত হতে পারে। দৃশ্য বদলালে ছবি নেওয়া হয়। প্রায় একই রকম ছবি বাদ দেওয়া হয়। ডিফল্টভাবে ভিডিওভেদে ছবির সর্বোচ্চ সংখ্যা 4 থেকে 12। 10 মিনিট বা তার বেশি লম্বা ভিডিও এর বদলে পুরো ভিডিওর সর্বোচ্চ 256টি ছোট ছবি হিসেবে আসে, প্রতিটির সঙ্গে তার সময় থাকে। চাইলে সমান সময়ের ব্যবধানে ছবি চাইতে পারেন। ক্ষণিকের কোনো দৃশ্য বাদ পড়লে `frames_at` দিয়ে সেটি চেয়ে নিন। প্রতিলিপিতে ভুল থাকতে পারে, বিশেষ করে সংগীত থাকলে। দীর্ঘ ভিডিওর প্রতিলিপি ভাগে ভাগে আসে। প্রায় আধ মিনিট পরে Claude ছবি ও প্রথম অংশ পায় এবং বাকিটা নিজেই চেয়ে নেয়।
- **লগইন:** কিছু পোস্ট দেখতে লগইন করতে হয়। সেটিংসে অনুমতি দিলে reel-lens ব্রাউজারে আপনার নিজের লগইন সেশন ব্যবহার করতে পারে (দেখুন [কনফিগারেশন](#configuration))। এটি কখনো লগইনের শর্ত বা পেওয়াল এড়িয়ে যায় না।

## ডেভেলপমেন্ট

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

টেস্টগুলো অফলাইনে চলে এবং প্রয়োজনীয় ভিডিও ক্লিপ নিজেরাই তৈরি করে। দেখুন [CONTRIBUTING.md](CONTRIBUTING.md)। পুল রিকোয়েস্ট স্বাগত!

**AI সহকারীর সাহায্যে অবদান রাখতে চান?** [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) থেকে বেছে নিন কীভাবে সাহায্য করবেন। সমস্যা জানানো, নিজের কম্পিউটারে পরীক্ষা করা, ছোটখাটো সংশোধন বা নতুন ফিচার যোগ করার জন্য আলাদা প্রম্পট তৈরি আছে। [AGENTS.md](AGENTS.md) ফাইলে যেকোনো AI কোডিং সহকারীর জন্য এই রিপোজিটরিতে কাজ করার নির্দেশনা রয়েছে।

## দায়িত্বশীল ব্যবহার

reel-lens ভিডিও বোঝার জন্য তৈরি। ভিডিও সংগ্রহ বা পুনর্বিতরণের জন্য এটি ব্যবহার করবেন না। শুধু সেই বিষয়বস্তু ব্যবহার করুন যা দেখার অনুমতি আপনার আছে। নির্মাতাদের অধিকার ও সংশ্লিষ্ট সাইটের শর্ত মেনে চলুন। ডাউনলোড করা উপকরণ অন্যদের সঙ্গে শেয়ার করবেন না। আপনি যেভাবে এটি ব্যবহার করেন তার দায়িত্ব আপনার।

## লাইসেন্স

[MIT](LICENSE)। reel-lens যেসব প্যাকেজের ওপর নির্ভর করে সেগুলোর নিজস্ব লাইসেন্স আছে (yt-dlp: Unlicense, faster-whisper: MIT, PyAV: BSD, Pillow: MIT-CMU, NumPy: BSD, MCP SDK: MIT)। imageio-ffmpeg-এর সঙ্গে দেওয়া ffmpeg বাইনারির লাইসেন্স LGPL/GPL।

## সহায়তা

reel-lens বিনামূল্যে ব্যবহার করা যায় এবং সবসময় তা-ই থাকবে। এটি আপনার সময় বাঁচালে [GitHub Sponsors](https://github.com/sponsors/selim163)-এর মাধ্যমে এর উন্নয়নে সহায়তা করতে পারেন। GitHub-এ স্টার দিলেও উপকার হয়।

<!-- mcp-name: io.github.selim163/reel-lens-mcp -->
