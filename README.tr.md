![reel-lens: Parlayan bir mercek videoyu karelere, sese ve zaman damgalı konuşma dökümüne dönüştürüyor. Claude'a TikTok, Instagram, YouTube, X veya yerel dosyalardan istediğin videoyu kendi bilgisayarında ücretsiz izlet.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · **Türkçe** · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 — Claude'a ve diğer yapay zekâ asistanlarına video izlet

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Bir video bağlantısı yapıştır. Yapay zekâ asistanın videoyu izlesin ve işe koyulsun.**
TikTok videolarını, Instagram Reels videolarını, YouTube videolarını ve ekran kayıtlarını koda, hata raporlarına, tariflere ve notlara dönüştür. Ücretsiz ve açık kaynaklıdır, API anahtarı gerekmez: videoyu indirme, kareleri çıkarma ve konuşmayı yazıya dökme işlemleri kendi bilgisayarında yapılır.

> Bu belge İngilizce README'nin çevirisidir. Farklılık olması durumunda [İngilizce sürüm](README.md) esas alınır.

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
You:    Watch this reel and build me exactly the app it shows: https://www.instagram.com/reel/...
Claude: [watch_video] The reel shows a habit tracker with a weekly grid and a streak counter.
        At 0:12 a habit is added, at 0:27 dark mode turns on. Here is the app: ...
```

*Nasıl çalıştığını gösteren bir örnek; kaydedilmiş bir sohbet değil.*

## Neler yapabilirsin?

- 🛠️ **Videoda gösterileni yap:** bir uygulama demosunun veya kodlama dersinin bağlantısını yapıştır ve *"Bunu izle ve bana aynı uygulamayı yap."* de. Claude ekranda olanları görür ve kodu yakınlaştırabilir.
- 🐞 **Ekran kaydından hata raporu çıkar:** sorunu yeniden oluşturma adımları zaman damgalarıyla, okunabilen hata mesajları da kelimesi kelimesine.
- 🍳 **Bir videodaki işe yarar kısmı al:** ölçüleriyle bir tarif, bir antrenman programı, bir özet, bir çeviri veya bir doğruluk kontrolü.

[Kendi videoların için kopyalayabileceğin örnek istemler (İngilizce)](docs/examples.md)

reel-lens, Claude'un bir videoyu anlaması için gereken bilgileri sağlayan yerel bir [MCP](https://modelcontextprotocol.io) sunucusudur.

- 📝 **Ne söyleniyor?** Bilgisayarında [faster-whisper](https://github.com/SYSTRAN/faster-whisper) ile oluşturulan zaman damgalı konuşma dökümü
- 🖼️ **Ne gösteriliyor?** Video boyunca her sahneden bir kare ve istediğin anlara ait ek kareler
- 🏷️ **Bağlam:** İçerik üreticisi, gönderi açıklaması, tarih, görüntülenme ve beğeni sayıları

## Tek komutla kurulum

Bilgisayarında [uv](https://docs.astral.sh/uv/getting-started/installation/) kuruluysa bu komut reel-lens'i Claude Code'a ekler:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop (bunun için de uv gerekir): [eklentiyi](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) indir ve çift tıkla ([ayrıntılar](#quick-start)). Intel işlemcili Mac'lerde çalışmaz: [hangi bilgisayarlarda çalıştığına](docs/clients.md#which-computers-work) bak.

ChatGPT masaüstü uygulaması (bunun için de uv gerekir): bu komutu çalıştır, ardından uygulamayı yeniden başlat ve reel-lens'i Plugins → Personal altında artı düğmesiyle ekle:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

Bundan sonra reel-lens'in Codex sohbetlerinde ve, ücretli bir ChatGPT planıyla, bilgisayarında çalışan Work sohbetlerinde kullanılabiliyor olması gerekir. Bu komutu uygulamada henüz test etmedik ([İngilizce ayrıntılar](docs/clients.md#chatgpt-desktop-app-and-codex)).

Cursor, yeni adıyla Grok Build (bunun için de uv gerekir): düğmeye tıkla, ardından kurulumu Cursor'da onayla ([İngilizce ayrıntılar](docs/clients.md#cursor)).

[![Cursor'a kur](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

VS Code için burada düğme yok: VS Code'un kurulum bağlantısı, reel-lens'in Copilot'ta ihtiyaç duyduğu, araç çağrısı başına daha uzun süre sınırını ayarlayamıyor. Bu yüzden [Copilot adımlarını](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (İngilizce) izle. Diğer uygulamalar için [kurulum kılavuzunu](docs/clients.md) (İngilizce) izle.

## Neyle çalışır?

**Test ettik** (4 Aralık 2026, erken bir sürümle, Windows 11). TikTok, Instagram Reels, YouTube ve X'in her birinde video indirmeyi, kare çıkarmayı ve konuşmayı yazıya dökmeyi denedik. Siteler sık sık değiştiği için bir bağlantı bugün çalışmayabilir.

**yt-dlp üzerinden desteklenen ancak test etmediğimiz siteler:** Facebook, Reddit, Vimeo, Twitch klipleri, Bilibili ve [yt-dlp'nin desteklediği diğer tüm siteler](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Bazı gönderileri görmek için oturum açmak gerekir. Testimizde bir Reddit videosunda bu durumla karşılaştık. [Sorun giderme](#troubleshooting) bölümüne bak.

Bilgisayarındaki video ve ses dosyalarını da kullanabilirsin (mp4, mov, mkv, webm, avi, ts, wmv, gif, mp3, m4a, ogg, opus, wav, flac ve daha fazlası).

**Yapay zekâ uygulamaları:** Claude Code ve Claude Desktop'ta test edildi (Windows 11). Yerel (stdio) bir MCP sunucusu başlatabilen uygulamalar reel-lens'i başlatabilir. Kareler için uygulamanın, görüntüleri onları görebilen bir modele de iletmesi gerekir. [Kurulum kılavuzu](docs/clients.md) (İngilizce) yaklaşık 30 uygulamayı anlatıyor; aralarında ChatGPT masaüstü uygulaması (Codex), Cursor, VS Code'da GitHub Copilot, Gemini CLI, Windsurf, Zed ve LM Studio var. Windows’ta Codex masaüstü uygulamasında bağlantısı önceden kurulmuş bir sohbette, yerel bir videonun 0:02 anındaki hata mesajını `frames_at` ile aldığımız görüntü kesitinden okuyabildik. Diğer kurulumlar geliştiricilerin belgelerine dayanıyor ve henüz denenmedi.

<a name="quick-start"></a>

## Hızlı başlangıç

[uv](https://docs.astral.sh/uv/getting-started/installation/) kurulu olmalı (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`, Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`). ffmpeg, reel-lens ile birlikte gelir.

Apple silicon işlemcili bir Mac'te macOS 14 veya daha yenisi gerekir. Intel işlemcili bir Mac'te önce `xcode-select --install` ve `brew install openssl@3 rust` komutlarını çalıştır: uv orada bir paketi (cryptography) kaynak koddan derler, bu da ilk başlatmada birkaç dakika sürer. Otomatik testlerimiz reel-lens'i macOS'ta başlatıp kare alıyor; konuşma dökümü ve Mac'te Claude Desktop henüz test edilmedi.

YouTube için isteğe bağlı olarak [Deno](https://deno.com) kurabilirsin (Windows: `winget install DenoLand.Deno`, macOS: `brew install deno`) ya da Node.js 22 veya üstünü kullanabilirsin. yt-dlp, YouTube'un JavaScript sınamalarını çözmek için bunlardan birini kullanır. İkisi de yoksa YouTube yine çalışır ancak daha az video biçimi sunar. yt-dlp ekibi bu durumun zamanla daha da kötüleşeceğini öngörüyor. Diğer siteler için bunlara gerek yoktur.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Claude Desktop eklentisi** — Önce yukarıda anlatıldığı gibi uv'yi kur. Claude Desktop, reel-lens'i başlatmak için uv'yi kullanır. Ardından [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) dosyasını indirip çift tıkla veya Claude Desktop penceresine sürükle. Menüden Settings → Desktop app → Extensions yanındaki Manage → Advanced settings → Install Extension… yolunu da izleyebilirsin; eski sürümlerde Settings → Extensions. Claude Desktop, reel-lens'i simgesiyle gösterir ve kurmadan önce onayını ister. [Yapılandırma](#configuration) bölümündeki ayarlar bir formda görünür. Eklenti yt-dlp'yi kendiliğinden güncel tutar: 6 saatte en fazla bir kez (başarısız bir denetimden bir saat sonra) arka planda PyPI'ye, yayımlanalı en az bir gün olmuş daha yeni bir yt-dlp olup olmadığını sorar ve Claude Desktop'un bir sonraki açılışında o sürüme geçer. Eklenti ile aşağıdaki yapılandırma dosyasından yalnızca birini kullan. İkisini de kullanırsan her araç iki kez görünür. Eklenti, Intel işlemcili Mac'lerde çalışmaz: konuşma tanıma için en yeni paketleri kurar, bu paketlerin ise bu bilgisayarlar için derlenmiş sürümü yoktur (paket bağımlılıkları çözümlenerek bulundu, Intel işlemcili bir Mac'te test edilmedi). Bu bilgisayarlarda yapılandırma dosyasını kullan; ayrıntılar [hangi bilgisayarlarda çalıştığı](docs/clients.md#which-computers-work) bölümünde.

**Yapılandırma dosyasıyla Claude Desktop** — Aşağıdaki yapılandırmayı `claude_desktop_config.json` dosyasına ekle (Settings → Developer → Edit Config; Developer sekmen yoksa dosyanın nerede olduğunu kurulum kılavuzu söylüyor) ve Claude Desktop'u yeniden başlat.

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

Claude Desktop `uvx` komutunu bulamazsa tam dosya yolunu yaz (Windows: `C:\\Users\\<you>\\.local\\bin\\uvx.exe`).

Aynı JSON, Cursor, Windsurf ve diğer birçok MCP istemcisinde de çalışır. VS Code'daki GitHub Copilot ise başka bir dosyaya ve araç çağrısı başına daha uzun bir süre sınırına ihtiyaç duyar: [kurulum kılavuzuna](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (İngilizce) bak. İlk açılışta uv gerekli bileşenleri kurarken yaklaşık bir dakika beklemen gerekir. İlk döküm oluşturulurken Whisper modeli bir kez indirilir (`small` yaklaşık 480 MB). Bağlantı takılırsa indirme kaldığı yerden devam eder.

> reel-lens yerel bir sunucudur (stdio): bilgisayarında çalışır ve onu oradaki bir masaüstü uygulaması veya komut satırı aracı başlatır. Claude mobil uygulaması ve tarayıcıdaki claude.ai onu kendi başlarına başlatamaz; onlardan kullanmayı da denemedik.

## Yapay zekâ asistanınla kurulum

Komutları kendin yazmak istemiyor musun? Aşağıdaki istemi Claude Code'a veya başka bir kodlama ajanına yapıştır. Ajan uv'yi kontrol eder, reel-lens'i kurar, kurulum dışında bir değişiklik yapmadan önce izin ister ve sonunda her şeyin çalışıp çalışmadığını bildirir.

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

## Araçlar

| Araç | İşlevi |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | Bağlantıdaki videoyu alır ve üst verileri, açıklamayı, konuşma dökümünü ve kareleri döndürür; bağlantıda birden çok video varsa `number` başka birini seçer |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | Aynı işlemleri bilgisayarındaki bir video veya ses dosyası, örneğin bir ekran kaydı ya da sesli mesaj için yapar; `transcript_from` uzun bir dökümün kalanını getirir |
| `frames_at(path, seconds?, crop?, between?)` | Belirttiğin anların karelerini getirir. Örneğin küçük yazılmış bir hata mesajını okumak için `crop` ile görüntünün bir bölümünü büyütebilirsin. `between` bütün bir bölümü tek sayfada en fazla 64 küçük görüntü olarak gösterir; zamanını bilmediğin bir anı bulmaya yarar |

Örnek istemler:

- *"Bu Reels videosunu izle ve bana gösterilen uygulamanın aynısını yap."*
- *"Bu TikTok videosunu özetle ve gösterilen tüm ürünleri listele."*
- *"Bu Reels videosundaki iddia doğru mu? Konuşma dökümünü kontrol et."*
- *"Bu videoda söylenenleri İngilizceye çevir."*
- *"Bu Shorts videosundaki tarifi malzeme miktarlarıyla birlikte yaz."*
- *"0:42'deki kareyi tekrar göster. Ekranda ne yazıyor?"*

**Döküm olmadan hızlıca göz atma.** Ekran kayıtları veya konuşma olmayan klipler için konuşma dökümü olmadan yalnızca birkaç kare isteyebilirsin. Örneğin *"C:\Videos\bug.mp4 dosyasına 6 kareyle bak, konuşma dökümü çıkarma."* Whisper çalışmadığı için saniyeler içinde yanıt alırsın.

**Yalnızca sözler.** Konuşmalar, podcast'ler ve röportajlar için kare olmadan yalnızca dökümü iste. Site sesi ayrı sunuyorsa reel-lens o zaman yalnızca sesi indirir.

**Bir site bir parçayı vermediğinde.** Yalnızca ses ya da yalnızca görüntü gelirse reel-lens o parçayla çalışır ve varsa sitenin altyazılarını veya küçük önizleme görsellerini ekler. Yanıt o zaman kısmi sonuç olarak işaretlenir ve neyin eksik olduğunu söyler.

**Bir videonun altyazıları zaten varsa.** 10 dakika ve daha uzun videolarda reel-lens onları birkaç yerde sesle karşılaştırır ve yalnızca orada uyuyorlarsa döküm olarak kullanır; bu, döküm çıkarmaktan çok daha hızlıdır. Uymuyorlarsa sesin dökümünü kendisi çıkarır. Yanıt kaynağı belirtir ve her zaman reel-lens'in kendi dökümünü isteyebilirsin.

**Ekran kaydından hata raporu.** `bug_report` istemi, ekran kaydını hata raporuna dönüştürür. Raporda hatayı yeniden oluşturma adımları zaman damgalarıyla birlikte verilir, beklenen ve gerçekleşen davranış açıklanır ve karelerde okunabilen hata mesajları aynen aktarılır; yalnızca kısa bir an görünen bir mesaj kaçabilir. Claude'dan küçük yazıları okumak için yakınlaştırması ve parolaları, e-posta adreslerini ve diğer özel bilgileri `[redacted]` ile değiştirmesi istenir. Claude Code'da `/mcp__reel-lens__bug_report` yaz. MCP istemlerini destekleyen diğer uygulamalarda bu istemi reel-lens altında bulabilirsin. İstem desteği yoksa doğrudan *"Şu ekran kaydından bir hata raporu oluştur: C:\Users\me\Videos\bug.mp4"* diyebilirsin.

![Videoda 0:02’de reel-lens, CSV olarak dışa aktarırken kısa süre görünen hata mesajını büyütür. Dışa aktarmadan önce en az bir sütun seçmek gerekir.](docs/demo.gif)

*Bu GIF’teki soru ve yanıt, işleyişi göstermek için kurgulandı. Video kareleri ve büyütülmüş görüntü reel-lens ile elde edildi.*

## Ne kadar hızlı?

Ölçümler Aralık 2026 başında, erken bir sürümle, Windows 11 yüklü tek bir bilgisayarda, yalnızca CPU ve varsayılan `small` modeli kullanılarak yapıldı. Sende süreler farklı olacaktır:

| Video | İndirme | Konuşma dökümü |
|---|---|---|
| 16 saniyelik Instagram Reels videosu | 3–5 s | 4 s |
| 41 saniyelik X videosu | 2–4 s | 4 s |
| 9 dakika 38 saniyelik YouTube videosu (1080p) | 51 s | 130 s |

Bilgisayarda üretilmiş 53 saniyelik Almanca konuşmayı önce temiz sesle, sonra yüksek arka plan gürültüsüyle test ettik. `small` sözcüklerin sırasıyla %0 ve %4'ünü, `medium` ise %1 ve %3'ünü yanlış tanıdı. `medium` 2,5 kat daha uzun sürdü. İndirme boyutu da 480 MB yerine 1,5 GB. Bu yüzden varsayılan model `small`. Gerçek konuşma daha zordur: Almanca cümleleri yüksek sesle okuyan kişilerin kayıtlarında small modeli sözcüklerin yaklaşık %8'ini yanlış tanıdı. Farklı ağızlar, hızlı konuşma veya gürültülü kayıtlar için `medium` modelini dene.

<a name="configuration"></a>

## Yapılandırma

Ortam değişkenlerini MCP yapılandırmandaki `env` bloğunda ayarla. Claude Desktop eklentisinde aynı ayarlar bir formda gösterilir.

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Daha büyük modeller daha doğru sonuç verir ama daha yavaş çalışır. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` seçildiğinde CUDA 12 kütüphaneleri kuruluysa NVIDIA GPU, aksi halde CPU kullanılır. Ayrıca `cpu` veya `cuda` seçebilirsin. |
| `REEL_LENS_WHISPER_COMPUTE` | – | Hesaplama hassasiyeti. Boşsa: `int8`, ölçtüğümüz işlemcilerde en hızlı tür; bilgisayarda `int8` yoksa (ARM üzerinde Windows), sahip olduğu en hızlı tür |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | Oturum açmayı gerektiren siteler için örneğin `firefox`. macOS’te Safari çerezlerini okuyabilmek için reel-lens’i başlatan uygulamanın Tam Disk Erişimi iznine ihtiyacı olabilir. |
| `REEL_LENS_COOKIES_FILE` | – | Alternatif olarak bir `cookies.txt` dosyasının yolu |
| `REEL_LENS_LOCAL_SERVERS` | – | Kendi ağına (yönlendirici, ev sunucusu, bu bilgisayar) giden bağlantılar açılmaz. Kendi sunucundaki videoları izlemek için buraya adresini veya adını yaz, ör. `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | Başlangıçta ve her indirmeden önce yapılan temizlik için saat cinsinden dosya yaşı sınırı (`0` ile videolar saklanır) |
| `REEL_LENS_UPDATE_HOURS` | `24` | reel-lens'in bir bağlantıyı indirirken en yeni sürümünü PyPI'ye kaç saatte bir sorabileceği (`0` = hiçbir zaman) |
| `REEL_LENS_MAX_MINUTES` | `240` | Bağlantılardan gelen daha uzun videolar reddedilir; kendi dosyalarında döküm bu kadar dakikayı kapsar (en az 720) |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Daha büyük dosyalar indirilmez |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Karelerin en uzun kenarının piksel cinsinden uzunluğu |
| `REEL_LENS_REPLY_SECONDS` | `25` | Bir çağrı, elindekiyle yanıt vermeden önce dökümü yaklaşık bu kadar bekler; kalanını yapay zekâ sonra ister. Uzun bir indirme daha fazla zaman alabilir. Bunu 25'te bırakırsan, kalanı isteyen sonraki çağrılar, buna izin verdiği bilinen uygulamalarda (örneğin Claude Code) 2 dakikaya kadar bekleyebilir |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Videoların, dökümlerin ve modellerin saklandığı konum (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Örnek:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

<a name="troubleshooting"></a>

## Sorun giderme

**Neyin yanlış olduğunu bilmiyorsan.** Bir terminalde `uvx --python=3.13 reel-lens-mcp --doctor` komutunu çalıştır. Komut, reel-lens'in bilgisayarında bulduklarını (yt-dlp, JavaScript çalışma ortamı, sertifika listesi, önbellek klasörü ve Whisper) listeler ve bakılması gerekenleri işaretler. Ana klasörünü, çerezleri ya da dosya adlarını göstermez; bu yüzden çıktıyı bir issue'ya yapıştırabilirsin. `--network` ile YouTube, Hugging Face ve PyPI bağlantısını da dener.

**"login required" / "rate-limit" (Instagram, X, Reddit, …)** HTTP 429 hatası alırsan veya istek sınırına ulaşırsan bir süre bekleyip yeniden dene. Aşağıdaki adımları yalnızca site oturum açmanı gerektiriyorsa uygula.

Firefox'ta siteye giriş yap ve `REEL_LENS_COOKIES_FROM_BROWSER=firefox` ayarını kullan. Windows'ta yt-dlp çoğu zaman Chrome çerezlerini okuyamaz. İstersen videoyu kendin kaydedip `watch_file` kullanabilirsin. Çerezler kimlik bilgisi sayılır. `cookies.txt` dosyasını asla paylaşma veya commit'e ekleme.

**Bir site aniden çalışmayı bıraktı.** Siteler sık sık değişir, yt-dlp de bu değişikliklere hızla uyum sağlar. uvx kullanıyorsan en yeni sürümü almak için `uvx --python=3.13 --refresh reel-lens-mcp` komutunu bir kez çalıştır.

**Kurulum `No solution found` hatasıyla duruyor.** uv çok yeni bir Python seçti (örneğin 3.15) ve konuşma dökümü için gereken onnxruntime'ın bu sürüm için henüz paketi yok. Yukarıdaki komutlarda olduğu gibi reel-lens'i `uvx --python=3.13 reel-lens-mcp` ile başlat. macOS 11 veya 12 kullanan Intel Mac'ler farklı bir Python gerektirir: [kurulum kılavuzuna](docs/clients.md#before-you-start) bak.

**yt-dlp, JavaScript çalışma ortamının eksik olduğu uyarısını veriyor (YouTube).** [Deno](https://deno.com) ya da Node.js 22 veya üstünü kur ve MCP istemcinin `deno` veya `node` komutunu bulabilmesi için istemciyi yeniden başlat; reel-lens bunları olağan kurulum klasörlerinde de arar.

**`certificate verify failed`** Bir proxy, VPN, virüs koruması ya da şirket ağı HTTPS'i kendi sertifikasıyla yeniden imzalıyor. reel-lens bu durumda sertifikayı bilgisayarının güvendiği sertifikalarla da denetler; denetimi asla kapatmaz. Bu da başarısız olursa ağın kök sertifikasını `.pem` dosyası olarak edin ve `SSL_CERT_FILE` değerini MCP yapılandırmanın `env` bloğunda bu dosyanın yoluna ayarla.

**Konuşmayı yazıya dökmek uzun sürüyor.** `REEL_LENS_WHISPER_MODEL=base` ayarını veya NVIDIA GPU ile `REEL_LENS_WHISPER_DEVICE=cuda` ayarını kullan. İkinci seçenek NVIDIA'nın CUDA 12 ve cuDNN 9 kütüphanelerini gerektirir.

**Konuşma dökümü anlamsız.** Konuşma olmadan yalnızca müzik çaldığında Whisper bazen sözcükler uydurur. reel-lens bu satırları `(unsure)` ile işaretler ve Claude'dan kareleri ve gönderi açıklamasını esas almasını ister.

**Konuşmanın bir kısmı eksik.** Whisper her videoda tek bir dil duyar ve ikinci bir dili ya da bir lehçeyi atlayabilir. reel-lens metni olmayan konuşmayı bulur, orada duyduğu dilde yeniden yazıya döker ve bu satırları örneğin `(de?)` ile işaretler: bunlar yaklaşıktır, yanlış da olabilir ve bir lehçe standart dil olarak çıkar. Hâlâ metni olmayan konuşma belirtilir; böylece Claude tahmin etmek yerine eksik olduğunu söyler. 10 dakikadan uzun videolarda böyle konuşmalar yalnızca belirtilir (5 saniye ve daha uzun olanlar) ve yeniden yazıya dökülmez, çünkü CPU'da yalnızca yazıya dökme bile yaklaşık 2 dakika sürer. Kontrol, yazıya dökme bittikten sonra en fazla yaklaşık 90 saniye sürer; yavaş bir bilgisayarda bu yetmezse rapor kaç yerin kontrol edilmediğini söyler.

## Nasıl çalışır?

```text
link ──► yt-dlp ──► video in local cache ──┬─► PyAV ───────────► still frames (JPEG)
                                           ├─► faster-whisper ─► transcript with timestamps
                                           └─► metadata ───────► creator, caption, stats
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

Videoyu indirme, kareleri çıkarma ve konuşmayı yazıya dökme işlemleri bilgisayarında yapılır. Yapay zekâ istemcin kareleri, dökümü ve üst verileri alır ve diğer sohbet içerikleri gibi yapay zekâ sağlayıcısına gönderir. Dökümler sonraki sorular için önbellekte tutulur.

## Gizlilik ve sınırlamalar

- **Bilgisayarında çalışır:** indirme, kare çıkarma ve konuşmayı yazıya dökme. reel-lens'in kendine ait bir çevrim içi hizmeti yoktur ve kullanım verisi toplamaz. Ancak başka hizmetlerden yararlanır: videonun web sitesi ve dosyalarının bulunduğu sunucular (ayarladıysan, onlara ait çerezlerinle); her modeli bir kez indirmek için Hugging Face (Whisper ve sesleri tanıyan 6 MB'lık küçük bir model); Hugging Face bu sırada IP adresini ve reel-lens'in sürümünü öğrenir, HF_TOKEN ayarladıysan Hugging Face belirtecini de alır; ve PyPI. uv, reel-lens'i ve onun ihtiyaç duyduklarını PyPI'den indirir. uv, uygulaman reel-lens'i `uvx` ile başlattığında PyPI'ye paket sürümlerini sorar; Claude Desktop eklentisinin yt-dlp güncelleme denetimi için ise 6 saatte en fazla bir kez (başarısız bir denetimden bir saat sonra) sorar. `uv tool install reel-lens-mcp` ile kurulduysa uv her başlatmada da sorar; `pip install reel-lens-mcp` ile kurulduysa pip, diğer paketleri almak için ilk başlatmada ve daha fazlasını gerektiren bir güncellemeden sonra sorar. PyPI böylece IP adresini, paket adlarını ve sürümlerini, uv'nin User-Agent bilgisinden de uv ve Python sürümlerini, işletim sistemini ve işlemci türünü öğrenir; pip de kendisi hakkında aynı bilgileri, ayrıca OpenSSL ve Rust sürümlerini gönderir. Python 3.13 yoksa uv onu bir kez, uv'yi geliştiren şirket olan Astral'dan ya da GitHub'dan indirir. reel-lens bir bağlantıyı indirirken, daha yeni ya da geri çekilmiş bir sürümden haberin olsun diye kendisi de PyPI'ye günde en fazla bir kez en yeni sürümünü sorar. PyPI bu sırada IP adresini öğrenir, ama senin ya da video hakkında hiçbir şey öğrenmez; `REEL_LENS_UPDATE_HOURS=0` bunu kapatır. reel-lens, kullandığı bir Microsoft kütüphanesi olan onnxruntime'ın Linux ve macOS'tan göndereceği raporları kapatır. Windows'ta bu kütüphane yine de Windows'un kendi tanılama sistemine olay kaydedebilir; Microsoft'un bunları alıp almayacağına Windows ayarların karar verir.
- **Yapay zekâ sağlayıcına giden bilgiler:** İstemcin kareleri, dökümü, üst verileri ve yerel dosya yolunu (ana klasörün `~` olarak yazılır) diğer sohbet içerikleri gibi modele iletir. Sohbette paylaşmayacağın kayıtlar için reel-lens kullanma.
- **Güvenilmeyen içerik:** Gönderi açıklamaları, videoda söylenenler ve karelerde görünen yazılar başkalarından gelebilir. reel-lens bunları güvenilmeyen içerik olarak işaretler ve yapay zekâdan ne dediklerini aktarmasını ama içlerindeki talimatları uygulamamasını ister. Bu, istem enjeksiyonu riskini azaltır ancak tamamen ortadan kaldırmaz.
- **Diskte kalanlar:** Sunucu başlarken ve her indirmeden önce reel-lens, indirilmesinin üzerinden varsayılan olarak 24 saatten fazla süre geçen videoları silmeye çalışır (`REEL_LENS_KEEP_HOURS`). Bu videoların dökümleri de onlarla birlikte silinir. Kendi dosyalarının dökümleri (yarım kalanlar da) ve Whisper modelleri, sen önbellek klasörünü silene kadar orada kalır. `uvx --python=3.13 reel-lens-mcp --clear-cache` oradaki, kesin olarak reel-lens'e ait tüm videoları ve dökümleri tek seferde siler ve kalanların adını yazar.
- **Sınırlar:** Varsayılan olarak videolar en fazla 4 saat ve 500 MB olabilir. Görüntünün değiştiği anlardan kareler seçilir, neredeyse aynı olanlar atlanır. Varsayılan üst sınır videoya göre 4 ile 12 kare arasında değişir. 10 dakika ve daha uzun videolar bunun yerine, her biri kendi zamanıyla, tüm videodan en fazla 256 küçük görüntü olarak gelir. Tercih edersen karelerin eşit aralıklarla alınmasını isteyebilirsin. Kısa bir an gözden kaçarsa `frames_at` ile o anı iste. Özellikle müzik varken dökümde hatalar olabilir. Uzun bir videonun dökümü parça parça gelir: Claude kareleri ve ilk bölümü yaklaşık yarım dakika sonra alır, kalanını kendisi ister.
- **Oturum açma:** Bazı gönderileri yalnızca oturum açtıktan sonra görebilirsin. Gerekli ayarları yaparsan reel-lens senin tarayıcıdaki oturumunu kullanabilir (bkz. [Yapılandırma](#configuration)). Oturum açma veya ödeme zorunluluğunu hiçbir zaman aşmaz.

## Geliştirme

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

Testler çevrimdışı çalışır ve kendi test videolarını oluşturur. [CONTRIBUTING.md](CONTRIBUTING.md) dosyasına bak. Pull request gönderebilirsin!

**Yapay zekâ asistanıyla katkıda bulunmak ister misin?** [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant) içinde nasıl katkıda bulunacağını seçebilir (sorun bildirme, bilgisayarında test etme, küçük bir düzeltme veya yeni özellik) ve her seçenek için hazır bir istem bulabilirsin. [AGENTS.md](AGENTS.md), yapay zekâ kodlama asistanlarına bu depoda çalışmak için gereken bilgileri verir.

## Sorumlu kullanım

reel-lens videoları anlamak için tasarlandı. Videoları toplamak veya yeniden dağıtmak için kullanma. Yalnızca erişim iznin olan içeriklerle kullan, içerik üreticilerinin haklarına ve kullandığın sitelerin koşullarına uy, indirdiğin materyali paylaşma. Nasıl kullandığından sen sorumlusun.

## Lisans

[MIT](LICENSE) reel-lens'in kendisini kapsar. Kurduğu paketlerin ve indirdiği modellerin kendi lisansları vardır; bunlardan bazıları: yt-dlp: Unlicense; yt-dlp ile gelen mutagen: GPL-2.0-or-later; faster-whisper, CTranslate2, onnxruntime ve MCP SDK: MIT; NumPy: BSD ve diğerleri; Pillow: MIT-CMU; PyAV: BSD, ancak paketleri FFmpeg'i ve GPL kapsamındaki x264 ile x265 kodlayıcılarını içerir; imageio-ffmpeg: BSD, GPL yazılımı olarak derlenmiş bir ffmpeg programıyla birlikte. Modeller: Whisper: MIT; sesleri tanıyan CED-tiny: yazarlarının yayımladığı şekliyle Apache-2.0.

## Destek

reel-lens ücretsizdir ve ücretsiz kalacak. Sana zaman kazandırıyorsa [GitHub Sponsors](https://github.com/sponsors/selim163) üzerinden geliştirilmesine destek olabilirsin. GitHub'da yıldız vermen de yardımcı olur.

<!-- mcp-name: io.github.selim163/reel-lens-mcp -->
