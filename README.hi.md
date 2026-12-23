![reel-lens: एक चमकता लेंस वीडियो को स्थिर फ़्रेम, ऑडियो और टाइमस्टैम्प वाली ट्रांसक्रिप्ट में बदलता है। Claude को कोई भी वीडियो देखने दें: TikTok, Instagram, YouTube, X और लोकल फ़ाइलें, मुफ़्त और आपके PC पर।](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · **हिन्दी** · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 — Claude और दूसरे AI असिस्टेंट को वीडियो देखने दें

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**वीडियो का लिंक चिपकाएँ। आपका AI असिस्टेंट उसे देखकर काम में जुट जाता है।**
TikTok, Instagram Reels, YouTube वीडियो और स्क्रीन रिकॉर्डिंग को कोड, बग रिपोर्ट, रेसिपी और नोट्स में बदलें। मुफ़्त और ओपन सोर्स, बिना API कुंजी के: डाउनलोड, स्थिर फ़्रेम और ट्रांसक्रिप्ट आपके अपने कंप्यूटर पर बनते हैं।

> यह अंग्रेज़ी README का अनुवाद है। अगर कुछ अलग हो, तो [अंग्रेज़ी संस्करण](README.md) मान्य है।

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
आप:     यह reel देखो और इसमें दिखाया गया ऐप हूबहू बना दो: https://www.instagram.com/reel/...
Claude: [watch_video] इस reel में एक हैबिट ट्रैकर दिखाया गया है, जिसमें हफ़्ते का ग्रिड और स्ट्रीक काउंटर है।
        0:12 पर एक आदत जोड़ी जाती है, 0:27 पर डार्क मोड चालू होता है। यह रहा ऐप: ...
```

## इससे आप क्या कर सकते हैं

- 🛠️ **वीडियो में जो दिखे, वही बनवाएँ:** किसी ऐप डेमो या कोडिंग ट्यूटोरियल का लिंक चिपकाएँ और कहें *"इसे देखो और मेरे लिए बिल्कुल वैसा ही ऐप बनाओ।"* Claude देखता है कि स्क्रीन पर क्या हो रहा है और कोड को ज़ूम करके देख सकता है।
- 🐞 **स्क्रीन रिकॉर्डिंग से बग रिपोर्ट बनाएँ:** टाइमस्टैम्प के साथ समस्या दोहराने के कदम और हर एरर मैसेज हूबहू।
- 🍳 **किसी रील से काम की बात निकालें:** मात्रा के साथ रेसिपी, वर्कआउट प्लान, सारांश, अनुवाद या तथ्यों की जाँच।

[अपने वीडियो के लिए कॉपी करने लायक प्रॉम्प्ट (अंग्रेज़ी में)](docs/examples.md)

reel-lens एक लोकल [MCP](https://modelcontextprotocol.io) सर्वर है, जो Claude को वीडियो समझने के लिए ज़रूरी सब कुछ देता है:

- 📝 **क्या कहा गया:** टाइमस्टैम्प वाली ट्रांसक्रिप्ट, जो आपकी मशीन पर [faster-whisper](https://github.com/SYSTRAN/faster-whisper) से बनती है
- 🖼️ **क्या दिखाया गया:** पूरे वीडियो में हर दृश्य का एक स्थिर फ़्रेम और आपके बताए किसी भी क्षण का फ़्रेम
- 🏷️ **संदर्भ:** क्रिएटर, कैप्शन, तारीख, व्यूज़ और लाइक्स

## एक कमांड से इंस्टॉल करें

अगर आपके कंप्यूटर पर [uv](https://docs.astral.sh/uv/getting-started/installation/) है, तो यह कमांड reel-lens को Claude Code में जोड़ देती है:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop (इसके लिए भी uv चाहिए): [एक्सटेंशन](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) डाउनलोड करें और उस पर डबल-क्लिक करें ([विवरण](#जल्दी-शुरू-करें))। Intel Mac पर नहीं चलता: देखें [कौन-से कंप्यूटर काम करते हैं](docs/clients.md#which-computers-work)।

ChatGPT डेस्कटॉप ऐप (इसके लिए भी uv चाहिए): यह कमांड चलाएँ, फिर ऐप को दोबारा शुरू करें और Plugins → Personal में प्लस बटन से reel-lens जोड़ें:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

इसके बाद reel-lens Codex चैट में और आपके कंप्यूटर पर चलने वाली Work चैट में काम करता है ([विवरण, अंग्रेज़ी में](docs/clients.md#chatgpt-desktop-app-and-codex))।

Cursor (इसके लिए भी uv चाहिए): बटन पर क्लिक करें, फिर Cursor में इंस्टॉलेशन की पुष्टि करें ([विवरण, अंग्रेज़ी में](docs/clients.md#cursor))।

[![Cursor में इंस्टॉल करें](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

VS Code के लिए यहाँ कोई बटन नहीं है: उसका इंस्टॉल लिंक हर टूल कॉल के लिए वह लंबी समय-सीमा सेट नहीं कर सकता जिसकी reel-lens को Copilot में ज़रूरत होती है। इसलिए [Copilot के चरण](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (अंग्रेज़ी में) अपनाएँ। दूसरे ऐप के लिए [सेटअप गाइड](docs/clients.md) (अंग्रेज़ी में) देखें।

## किनके साथ काम करता है

**टेस्ट की गईं** (Windows 11, दिसंबर 2026): TikTok, Instagram Reels, YouTube और X; हर साइट पर वीडियो डाउनलोड करने, स्थिर फ़्रेम निकालने और ट्रांसक्रिप्ट बनाने की जाँच की गई है।

**yt-dlp के ज़रिए, हमने टेस्ट नहीं कीं:** Facebook, Reddit, Vimeo, Twitch क्लिप, Bilibili और [yt-dlp द्वारा समर्थित बाकी सभी साइटें](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)। कुछ पोस्ट सिर्फ़ लॉग इन करने पर दिखती हैं (हमारे टेस्ट में एक Reddit वीडियो); [समस्या समाधान](#समस्या-समाधान) देखें।

लोकल वीडियो फ़ाइलें भी चलती हैं (mp4, mov, m4v, mkv, webm, avi, 3gp)।

**AI ऐप:** Claude Code और Claude Desktop (Windows 11) पर परखा गया। हर वह ऐप जो लोकल MCP सर्वर शुरू कर सकता है, reel-lens इस्तेमाल कर सकता है। [सेटअप गाइड](docs/clients.md) (अंग्रेज़ी में) ऐसे लगभग 20 ऐप बताती है, जिनमें ChatGPT डेस्कटॉप ऐप (Codex), Cursor, VS Code में GitHub Copilot, Gemini CLI, Windsurf, Zed और LM Studio शामिल हैं। Windows पर पहले से जुड़े Codex डेस्कटॉप चैट में हमने `frames_at` से स्थानीय वीडियो के 0:02 वाले फ़्रेम का एक हिस्सा देखा और उसमें लिखा त्रुटि संदेश पढ़ लिया। बाकी सेटअप निर्माताओं के दस्तावेज़ों पर आधारित हैं और हमने अभी उन्हें नहीं परखा है।

## जल्दी शुरू करें

आपको [uv](https://docs.astral.sh/uv/getting-started/installation/) चाहिए (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`, Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`)। ffmpeg, reel-lens के साथ ही आता है।

Apple silicon वाले Mac पर macOS 14 या उससे नया चाहिए। Intel Mac पर पहले `xcode-select --install` और `brew install openssl@3 rust` चलाएँ: वहाँ uv एक पैकेज (cryptography) को सोर्स से बनाता है, इसलिए पहली बार शुरू होने में कुछ मिनट लगते हैं।

YouTube के लिए वैकल्पिक: [Deno](https://deno.com) (Windows: `winget install DenoLand.Deno`, macOS: `brew install deno`), या Node.js 22 या नया। yt-dlp इससे YouTube की JavaScript चुनौतियाँ हल करता है। इसके बिना भी YouTube चलता है, लेकिन कम वीडियो फ़ॉर्मैट मिलते हैं, और yt-dlp के अनुसार आगे यह और बिगड़ेगा। बाकी साइटों को इसकी ज़रूरत नहीं है।

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**एक्सटेंशन के रूप में Claude Desktop**: पहले uv इंस्टॉल करें (ऊपर देखें, Claude Desktop इसी से reel-lens शुरू करता है), फिर [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) डाउनलोड करें और उस पर डबल-क्लिक करें या उसे Claude Desktop की विंडो में खींचकर छोड़ें (या Settings → Extensions → Advanced settings → Install Extension…)। Claude Desktop, reel-lens को उसके आइकन के साथ दिखाता है और इंस्टॉल करने से पहले पूछता है; [कॉन्फ़िगरेशन](#कॉन्फ़िगरेशन) की सेटिंग्स एक फ़ॉर्म के रूप में दिखती हैं। एक्सटेंशन yt-dlp को खुद अप-टू-डेट रखता है: ज़्यादा से ज़्यादा हर 6 घंटे में (किसी असफल जाँच के एक घंटे बाद) यह बैकग्राउंड में PyPI से पूछता है कि क्या कोई नया yt-dlp है जिसे आए कम से कम एक दिन हो चुका है, और Claude Desktop के अगली बार शुरू होने पर उस पर चला जाता है। एक्सटेंशन या नीचे दी गई कॉन्फ़िग फ़ाइल में से कोई एक ही इस्तेमाल करें, दोनों नहीं, वरना हर टूल दो बार दिखेगा। Intel Mac पर एक्सटेंशन काम नहीं करता: यह स्पीच रिकग्निशन के सबसे नए पैकेज इंस्टॉल करता है, जिनके Intel Mac के लिए बने-बनाए बिल्ड नहीं हैं (पैकेज रिज़ॉल्व करके पता चला, Intel Mac पर टेस्ट नहीं किया गया)। वहाँ कॉन्फ़िग फ़ाइल इस्तेमाल करें, जैसा [कौन-से कंप्यूटर काम करते हैं](docs/clients.md#which-computers-work) में बताया गया है।

**कॉन्फ़िग फ़ाइल के साथ Claude Desktop**: इसे `claude_desktop_config.json` (Settings → Developer → Edit Config) में जोड़ें और Claude Desktop को फिर से शुरू करें:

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

अगर Claude Desktop को `uvx` नहीं मिलता, तो उसका पूरा पाथ लिखें (Windows: `C:\\Users\\<आपका-नाम>\\.local\\bin\\uvx.exe`)।

यही JSON Cursor, Windsurf और कई दूसरे MCP क्लाइंट में भी काम करता है। VS Code में GitHub Copilot के लिए दूसरी फ़ाइल और हर टूल कॉल के लिए लंबी समय-सीमा चाहिए: [सेटअप गाइड](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (अंग्रेज़ी में) देखें। पहली बार शुरू होने में एक मिनट लगता है, क्योंकि uv सब कुछ इंस्टॉल करता है। पहली ट्रांसक्रिप्ट के समय Whisper मॉडल एक बार डाउनलोड होता है (`small`: लगभग 480 MB); अगर कनेक्शन अटक जाए, तो डाउनलोड वहीं से आगे चलता है जहाँ रुका था।

> reel-lens एक लोकल (stdio) सर्वर है: यह आपके कंप्यूटर के डेस्कटॉप ऐप और कमांड लाइन में काम करता है, Claude मोबाइल ऐप या ब्राउज़र वाले claude.ai में नहीं।

## अपने AI असिस्टेंट से इंस्टॉल कराएँ

कमांड खुद टाइप नहीं करना चाहते? यह प्रॉम्प्ट Claude Code या किसी दूसरे कोडिंग एजेंट में चिपकाएँ। यह uv जाँचता है, reel-lens सेट करता है, सेटअप के बाहर कुछ भी बदलने से पहले पूछता है और आख़िर में बताता है कि सब कुछ ठीक चल रहा है या नहीं। प्रॉम्प्ट अंग्रेज़ी में ही है, ताकि हर जगह एक जैसा काम करे।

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

## टूल

| टूल | क्या करता है |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?)` | लिंक खोलकर मेटाडेटा, कैप्शन, ट्रांसक्रिप्ट और स्थिर फ़्रेम लौटाता है |
| `watch_file(path, frames?, language?, transcribe?, scenes?)` | आपके कंप्यूटर की किसी वीडियो फ़ाइल के लिए यही काम, जैसे स्क्रीन रिकॉर्डिंग |
| `frames_at(path, seconds, crop?)` | बताए गए सटीक समय के स्थिर फ़्रेम, ताकि बारीकियाँ देखी जा सकें; `crop` तस्वीर के किसी हिस्से को बड़ा करता है, जैसे कोई छोटा एरर मैसेज पढ़ने के लिए |

प्रॉम्प्ट के उदाहरण:

- *"यह reel देखो और इसमें दिखाया गया ऐप हूबहू बना दो।"*
- *"इस TikTok का सार बताओ और दिखाए गए सभी प्रोडक्ट की सूची बनाओ।"*
- *"क्या इस reel का दावा सच है? ट्रांसक्रिप्ट जाँचो।"*
- *"इस वीडियो में जो कहा गया है, उसका हिंदी में अनुवाद करो।"*
- *"इस Short की रेसिपी मात्रा के साथ लिख दो।"*
- *"0:42 वाला पल फिर से दिखाओ, स्क्रीन पर क्या लिखा है?"*

**बिना ट्रांसक्रिप्ट के जल्दी देखना:** स्क्रीन रिकॉर्डिंग या बिना बोल वाली क्लिप के लिए कुछ ही फ़्रेम माँगें और ट्रांसक्रिप्ट नहीं, जैसे *"C:\Videos\bug.mp4 को 6 फ़्रेम के साथ, बिना ट्रांसक्रिप्ट के देखो।"* Whisper नहीं चलता, इसलिए जवाब कुछ ही सेकंड में आ जाता है।

**स्क्रीन रिकॉर्डिंग से बग रिपोर्ट:** प्रॉम्प्ट `bug_report` किसी स्क्रीन रिकॉर्डिंग को बग रिपोर्ट में बदल देता है: टाइमस्टैम्प के साथ समस्या दोहराने के चरण, अपेक्षित और असली व्यवहार, और स्क्रीन पर दिखा हर एरर मैसेज शब्दशः। Claude को निर्देश दिया जाता है कि छोटा टेक्स्ट पढ़ने के लिए ज़ूम करे और पासवर्ड, ईमेल पते और दूसरी निजी जानकारी की जगह `[redacted]` लिखे। Claude Code में `/mcp__reel-lens__bug_report` टाइप करें; MCP प्रॉम्प्ट सपोर्ट करने वाले दूसरे ऐप इसे reel-lens के नीचे दिखाते हैं। अगर ऐप प्रॉम्प्ट सपोर्ट नहीं करता, तो बस पूछें: *"इस स्क्रीन रिकॉर्डिंग से बग रिपोर्ट बनाओ: C:\Users\me\Videos\bug.mp4"*।

![वीडियो में 0:02 पर CSV एक्सपोर्ट करते समय पल भर के लिए दिखने वाले त्रुटि संदेश को reel-lens बड़ा करके दिखाता है। एक्सपोर्ट से पहले कम से कम एक कॉलम चुनना ज़रूरी है।](docs/demo.gif)

*इस GIF में प्रक्रिया समझाने के लिए सवाल और जवाब पहले से तैयार किए गए हैं। वीडियो के फ़्रेम और बड़ा करके दिखाया गया हिस्सा reel-lens से मिले हैं।*

## यह कितना तेज़ है?

एक Windows 11 PC पर, सिर्फ़ CPU से, डिफ़ॉल्ट मॉडल `small` के साथ मापा गया:

| वीडियो | डाउनलोड | ट्रांसक्रिप्ट |
|---|---|---|
| 16 सेकंड की Instagram Reel | 3–5 सेकंड | 4 सेकंड |
| 41 सेकंड का X वीडियो | 2–4 सेकंड | 4 सेकंड |
| 9:38 मिनट का YouTube वीडियो (1080p) | 51 सेकंड | 130 सेकंड |

कंप्यूटर से बनाई गई जर्मन टेस्ट आवाज़ पर (53 सेकंड, एक बार साफ़ और एक बार तेज़ शोर के साथ) `small` ने 0 % और 4 % शब्द गलत पहचाने, `medium` ने 1 % और 3 %। `medium` को 2.5 गुना समय लगा और उसका डाउनलोड 480 MB की जगह 1.5 GB है। इसलिए `small` डिफ़ॉल्ट है। बोलियों, तेज़ बोलने या शोर वाले ऑडियो के लिए `medium` आज़माएँ।

## कॉन्फ़िगरेशन

एनवायरनमेंट वेरिएबल अपनी MCP कॉन्फ़िग के `env` ब्लॉक में सेट करें। Claude Desktop एक्सटेंशन में यही सेटिंग्स एक फ़ॉर्म में मिलती हैं।

| वेरिएबल | डिफ़ॉल्ट | मतलब |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`। बड़ा मॉडल ज़्यादा सटीक है, पर धीमा। |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` NVIDIA GPU इस्तेमाल करता है अगर उसकी CUDA 12 लाइब्रेरी इंस्टॉल हैं, वरना CPU। या `cpu` या `cuda` सेट करें। |
| `REEL_LENS_WHISPER_COMPUTE` | `int8` | गणना की सटीकता; CPU पर `int8` सबसे तेज़ है |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | जैसे `firefox`, उन साइटों के लिए जहाँ लॉग इन ज़रूरी है। macOS पर Safari की कुकी पढ़ने के लिए reel-lens शुरू करने वाले ऐप को Full Disk Access की अनुमति देनी पड़ सकती है। |
| `REEL_LENS_COOKIES_FILE` | – | इसकी जगह `cookies.txt` का पाथ |
| `REEL_LENS_LOCAL_SERVERS` | – | आपके अपने नेटवर्क (राउटर, होम सर्वर, यह कंप्यूटर) की ओर जाने वाले लिंक नहीं खोले जाते। अपने किसी सर्वर के वीडियो देखने के लिए उसका पता या नाम यहाँ लिखें, जैसे `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | सर्वर शुरू होने पर और डाउनलोड से पहले पुरानी फ़ाइलें हटाने की समय सीमा (घंटों में) (`0` = रखे रहें) |
| `REEL_LENS_MAX_MINUTES` | `20` | इससे अधिक अवधि वाले वीडियो स्वीकार नहीं किए जाते |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | इससे बड़ी फ़ाइलें डाउनलोड नहीं होतीं |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | स्थिर फ़्रेम की सबसे लंबी भुजा, पिक्सेल में |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | वीडियो, ट्रांसक्रिप्ट और मॉडल कहाँ रखे जाते हैं (Windows: `%USERPROFILE%\.cache\reel-lens`) |

उदाहरण:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

## समस्या समाधान

**"login required" या "rate-limit" (Instagram, X, Reddit, …)** HTTP 429 दिखे या अनुरोधों की सीमा पूरी हो जाए तो कुछ देर बाद फिर कोशिश करें। नीचे दिए गए चरण तभी अपनाएँ जब साइट पर लॉग इन करना ज़रूरी हो।

Firefox में उस साइट पर लॉग इन करें और `REEL_LENS_COOKIES_FROM_BROWSER=firefox` सेट करें। Windows पर yt-dlp अक्सर Chrome की कुकीज़ नहीं पढ़ पाता। या वीडियो खुद सेव करें और `watch_file` इस्तेमाल करें। कुकीज़ लॉग इन की जानकारी हैं: `cookies.txt` कभी किसी से साझा या कमिट न करें।

**कोई साइट अचानक काम करना बंद कर दे** साइटों में अक्सर बदलाव होते हैं और yt-dlp भी जल्द ही उनके अनुसार अपडेट हो जाता है। uvx के साथ एक बार `uvx --python=3.13 --refresh reel-lens-mcp` चलाएँ, ताकि नया वर्ज़न मिल जाए।

**इंस्टॉलेशन `No solution found` पर रुक जाए** uv ने बहुत नया Python चुन लिया (जैसे 3.15), और ट्रांसक्रिप्ट के लिए ज़रूरी onnxruntime के पास उसके लिए अभी कोई पैकेज नहीं है। ऊपर के कमांड की तरह reel-lens को `uvx --python=3.13 reel-lens-mcp` से शुरू करें। macOS 11 या 12 वाले Intel Mac को अलग Python चाहिए: [सेटअप गाइड](docs/clients.md#before-you-start) देखें।

**yt-dlp चेतावनी दे कि JavaScript रनटाइम नहीं है (YouTube)** [Deno](https://deno.com) या Node.js 22 या नया इंस्टॉल करें और अपना MCP क्लाइंट फिर से शुरू करें, ताकि उसे `deno` या `node` मिल जाए; reel-lens उन्हें उनके सामान्य इंस्टॉल फ़ोल्डरों में भी खोजता है।

**`certificate verify failed`** कोई प्रॉक्सी, VPN, एंटीवायरस या कंपनी नेटवर्क HTTPS को अपने सर्टिफ़िकेट से दोबारा साइन करता है। तब reel-lens सर्टिफ़िकेट को उन सर्टिफ़िकेट से भी जाँचता है जिन पर आपका कंप्यूटर भरोसा करता है; जाँच वह कभी बंद नहीं करता। अगर यह भी विफल हो, तो नेटवर्क का रूट सर्टिफ़िकेट `.pem` फ़ाइल के रूप में लें और `SSL_CERT_FILE` को उसके पाथ पर सेट करें (अपने MCP कॉन्फ़िग के `env` ब्लॉक में)।

**ट्रांसक्रिप्ट बनने में ज़्यादा समय लग रहा है** `REEL_LENS_WHISPER_MODEL=base` इस्तेमाल करें, या NVIDIA GPU के साथ `REEL_LENS_WHISPER_DEVICE=cuda` (इसके लिए NVIDIA की CUDA 12 और cuDNN 9 लाइब्रेरी चाहिए)।

**ट्रांसक्रिप्ट बेतुकी है** बिना बोल वाले संगीत पर Whisper कभी-कभी शब्द गढ़ लेता है। reel-lens ऐसी पंक्तियों पर `(unsure)` लगाता है और Claude से कहता है कि वह फ़्रेम और कैप्शन पर भरोसा करे।

**बोली गई बातों का कुछ हिस्सा गायब है** Whisper हर वीडियो में एक ही भाषा सुनता है और दूसरी भाषा या कोई बोली छोड़ सकता है। reel-lens ऐसी बातचीत ढूँढता है जिसका टेक्स्ट नहीं बना, उसे वहाँ सुनाई दे रही भाषा में दोबारा लिखता है और उन पंक्तियों पर `(de?)` जैसा निशान लगाता है: ये अनुमानित हैं और गलत भी हो सकती हैं, और बोली मानक भाषा के रूप में आती है। जिस बातचीत का फिर भी टेक्स्ट नहीं बनता, उसका समय बताया जाता है, ताकि Claude अंदाज़ा लगाने के बजाय कहे कि वह हिस्सा गायब है। 10 मिनट से लंबे वीडियो की जाँच नहीं होती, क्योंकि CPU पर अकेले ट्रांसक्रिप्ट में ही लगभग 2 मिनट लगते हैं। 4 कोर वाले CPU पर वीडियो के हिसाब से लगभग 5 मिनट के वीडियो से ही जाँच का समय कम पड़ सकता है; तब रिपोर्ट बताती है कि कितनी जगहों की जाँच नहीं हुई।

## यह कैसे काम करता है

```text
link ──► yt-dlp ──► video in local cache ──┬─► PyAV ───────────► still frames (JPEG)
                                           ├─► faster-whisper ─► transcript with timestamps
                                           └─► metadata ───────► creator, caption, stats
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

डाउनलोड, स्थिर फ़्रेम और ट्रांसक्रिप्ट आपके कंप्यूटर पर बनते हैं। आपका AI क्लाइंट फ़्रेम, ट्रांसक्रिप्ट और मेटाडेटा पाता है और चैट की बाकी सामग्री की तरह उन्हें अपने AI प्रदाता को भेजता है। आगे के सवालों के लिए ट्रांसक्रिप्ट कैश में रहती हैं।

## गोपनीयता और सीमाएँ

- **आपके कंप्यूटर पर रहता है:** डाउनलोड, स्थिर फ़्रेम और ट्रांसक्रिप्ट। वीडियो डाउनलोड, Whisper मॉडल के एक बार के डाउनलोड और PyPI से uv की पूछताछ के अलावा reel-lens कहीं कुछ नहीं भेजता। जब आपका ऐप `uvx` से reel-lens शुरू करता है, तब uv PyPI से पैकेज के वर्शन पूछता है, और Claude Desktop एक्सटेंशन की yt-dlp अपडेट जाँच के लिए वह ज़्यादा से ज़्यादा हर 6 घंटे में (किसी असफल जाँच के एक घंटे बाद) पूछता है। इससे PyPI को आपका IP पता, पैकेज के नाम और वर्शन, और uv के User-Agent से uv और Python के वर्शन, आपका ऑपरेटिंग सिस्टम और प्रोसेसर का प्रकार पता चलता है।
- **आपके AI प्रदाता के पास जाता है:** आपका AI क्लाइंट फ़्रेम, ट्रांसक्रिप्ट, मेटाडेटा और लोकल फ़ाइल का पाथ अपने मॉडल को देता है, जैसे चैट की कोई भी दूसरी सामग्री। ऐसी रिकॉर्डिंग पर reel-lens इस्तेमाल न करें जिसे आप चैट में साझा नहीं करेंगे।
- **अविश्वसनीय सामग्री:** कैप्शन, वीडियो में बोली गई बातें और स्थिर फ़्रेम में दिखने वाला टेक्स्ट दूसरे लोगों से आ सकता है। reel-lens उन्हें अविश्वसनीय सामग्री के रूप में चिह्नित करता है और AI से कहता है कि उनमें जो लिखा या कहा गया है वह बताए, पर उनमें दिए निर्देशों का पालन न करे। इससे प्रॉम्प्ट इंजेक्शन का जोखिम कम होता है, लेकिन पूरी तरह खत्म नहीं होता।
- **डिस्क पर रहता है:** सर्वर शुरू होने पर और हर डाउनलोड से पहले reel-lens उन डाउनलोड किए गए वीडियो को हटाने की कोशिश करता है जिनकी समय सीमा बीत चुकी है (डिफ़ॉल्ट 24 घंटे, `REEL_LENS_KEEP_HOURS`)। ट्रांसक्रिप्ट और Whisper मॉडल कैश फ़ोल्डर में तब तक रहते हैं जब तक आप उसे हटा नहीं देते।
- **सीमाएँ:** डिफ़ॉल्ट रूप से 20 मिनट और 500 MB तक के वीडियो। स्थिर फ़्रेम वहाँ चुने जाते हैं जहाँ तस्वीर बदलती है, और लगभग एक जैसे पल छोड़ दिए जाते हैं (डिफ़ॉल्ट रूप से हर वीडियो में ज़्यादा से ज़्यादा 4 से 12; अगर आप बराबर अंतराल पर फ़्रेम चाहते हैं, तो वैसा माँगें)। फिर भी कोई छोटा पल छूट सकता है; उसे `frames_at` से माँगें। ट्रांसक्रिप्ट में गलतियाँ हो सकती हैं, खासकर संगीत के समय।
- **लॉग इन:** कुछ पोस्ट सिर्फ़ लॉग इन करने पर दिखती हैं। अगर आप सेट करें तो reel-lens आपके अपने ब्राउज़र के लॉग इन का इस्तेमाल कर सकता है ([कॉन्फ़िगरेशन](#कॉन्फ़िगरेशन) देखें), लेकिन वह कभी लॉग इन या पेवॉल को बायपास नहीं करता।

## डेवलपमेंट

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

टेस्ट बिना इंटरनेट के चलते हैं और अपनी टेस्ट क्लिप खुद बनाते हैं। [CONTRIBUTING.md](CONTRIBUTING.md) (अंग्रेज़ी में) देखें। पुल रिक्वेस्ट का स्वागत है!

**AI असिस्टेंट के साथ मदद करना चाहते हैं?** [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) में आप चुन सकते हैं कि कैसे मदद करें (समस्या बताएँ, अपने कंप्यूटर पर टेस्ट करें, छोटा सुधार, नई सुविधा), और हर तरीके के लिए तैयार प्रॉम्प्ट है। [AGENTS.md](AGENTS.md) किसी भी AI कोडिंग असिस्टेंट को इस रिपॉज़िटरी के लिए तैयार करता है।

## ज़िम्मेदार इस्तेमाल

reel-lens वीडियो समझने के लिए बना है, उन्हें इकट्ठा करने या दोबारा बाँटने के लिए नहीं। इसे सिर्फ़ उसी सामग्री के साथ इस्तेमाल करें जिसे देखने की आपको अनुमति है, क्रिएटर के अधिकारों और साइटों की शर्तों का सम्मान करें, और डाउनलोड की गई सामग्री साझा न करें। इसके इस्तेमाल की ज़िम्मेदारी आपकी है।

## लाइसेंस

[MIT](LICENSE)। डिपेंडेंसी के अपने लाइसेंस हैं (yt-dlp: Unlicense, faster-whisper: MIT, PyAV: BSD, Pillow: MIT-CMU, NumPy: BSD, MCP SDK: MIT); imageio-ffmpeg के साथ आने वाली ffmpeg बाइनरी LGPL/GPL के तहत है।

## सहयोग

reel-lens मुफ़्त है और मुफ़्त ही रहेगा। अगर इससे आपका समय बचता है, तो आप [GitHub Sponsors](https://github.com/sponsors/selim163) पर इसके विकास में सहयोग कर सकते हैं। GitHub पर एक स्टार देना भी मदद करता है।
