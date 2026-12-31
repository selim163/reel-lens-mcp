![reel-lens: lensa bercahaya mengubah video menjadi gambar diam, audio, dan transkrip dengan penanda waktu. Ajak Claude menonton video apa pun dari TikTok, Instagram, YouTube, X, atau berkas lokal, gratis di komputer Anda.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · **Bahasa Indonesia** · [اردو](README.ur.md) · [Tiếng Việt](README.vi.md) · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 — ajak Claude dan asisten AI lainnya menonton video

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Tempel tautan video. Asisten AI Anda menontonnya dan langsung bekerja.**
Ubah video TikTok, Reel Instagram, video YouTube, dan rekaman layar menjadi kode, laporan bug, resep, dan catatan. Gratis dan open source, tanpa kunci API: pengunduhan, pengambilan gambar, dan transkripsi berjalan di komputer Anda sendiri.

> Ini terjemahan README bahasa Inggris. Jika ada perbedaan, [versi bahasa Inggris](README.md) yang berlaku.

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
You:    Watch this reel and build me exactly the app it shows: https://www.instagram.com/reel/...
Claude: [watch_video] The reel shows a habit tracker with a weekly grid and a streak counter.
        At 0:12 a habit is added, at 0:27 dark mode turns on. Here is the app: ...
```

*Contoh untuk menunjukkan cara kerjanya, bukan obrolan yang direkam.*

## Yang bisa Anda lakukan

- 🛠️ **Membuat apa yang ditunjukkan video:** tempel demo aplikasi atau tutorial pemrograman lalu minta *"Tonton ini dan buatkan saya aplikasi yang sama."* Claude melihat apa yang terjadi di layar dan bisa memperbesar tampilan kode.
- 🐞 **Mengubah rekaman layar menjadi laporan bug:** langkah-langkah untuk mereproduksi masalah lengkap dengan penanda waktu dan pesan kesalahan yang bisa dibaca, kata demi kata.
- 🍳 **Mengambil bagian yang berguna dari sebuah reel:** resep dengan takaran, jadwal latihan, ringkasan, terjemahan, atau pengecekan fakta.

[Contoh prompt yang bisa disalin untuk video Anda (dalam bahasa Inggris)](docs/examples.md)

reel-lens adalah server [MCP](https://modelcontextprotocol.io) lokal yang menyediakan informasi yang dibutuhkan Claude untuk memahami video.

- 📝 **Apa yang diucapkan:** transkrip dengan penanda waktu yang dibuat di komputer Anda menggunakan [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **Apa yang terlihat:** satu gambar per adegan sepanjang video, ditambah gambar dari waktu yang Anda tentukan
- 🏷️ **Konteks:** kreator, deskripsi postingan, tanggal, jumlah tayangan, dan jumlah suka

## Pasang dengan satu perintah

Jika [uv](https://docs.astral.sh/uv/getting-started/installation/) sudah ada di komputer Anda, perintah ini menambahkan reel-lens ke Claude Code:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop (juga butuh uv): unduh [ekstensinya](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) lalu klik dua kali ([detail](#quick-start)). Tidak untuk Mac Intel: lihat [komputer mana yang didukung](docs/clients.md#which-computers-work).

Aplikasi desktop ChatGPT (juga butuh uv): jalankan perintah ini, mulai ulang aplikasinya, lalu tambahkan reel-lens dengan tombol plus di Plugins → Personal:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

Setelah itu, reel-lens seharusnya bisa dipakai di obrolan Codex dan, dengan paket ChatGPT berbayar, di obrolan Work yang berjalan di komputer Anda. Kami belum menguji perintah ini di aplikasinya ([detail dalam bahasa Inggris](docs/clients.md#chatgpt-desktop-app-and-codex)).

Cursor, sekarang bernama Grok Build (juga butuh uv): klik tombolnya, lalu konfirmasi pemasangan di Cursor ([detail dalam bahasa Inggris](docs/clients.md#cursor)).

[![Pasang di Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

VS Code tidak mendapat tombol di sini: tautan pemasangan VS Code tidak bisa mengatur batas waktu per panggilan alat yang lebih panjang, yang dibutuhkan reel-lens di Copilot. Karena itu, ikuti [langkah untuk Copilot](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (dalam bahasa Inggris). Untuk aplikasi lain, ikuti [panduan penyiapan](docs/clients.md) (dalam bahasa Inggris).

## Bisa dipakai dengan

**Sudah diuji** pada 4 Desember 2026 dengan versi awal (Windows 11) pada TikTok, Instagram Reels, YouTube, dan X. Di setiap situs, kami menguji pengunduhan, pengambilan gambar, dan transkripsi. Situs sering berubah, jadi tautan bisa saja gagal hari ini.

**Didukung melalui yt-dlp, belum kami uji:** Facebook, Reddit, Vimeo, klip Twitch, Bilibili, dan [semua situs lain yang didukung yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Beberapa postingan hanya bisa dilihat setelah masuk ke akun, seperti salah satu video Reddit dalam pengujian kami. Lihat [Pemecahan masalah](#troubleshooting).

Berkas video dan audio di komputer juga bisa digunakan (mp4, mov, mkv, webm, avi, ts, wmv, gif, mp3, m4a, ogg, opus, wav, flac, dan lainnya).

**Aplikasi AI:** sudah diuji di Claude Code dan Claude Desktop (Windows 11). Aplikasi yang bisa menjalankan server MCP lokal (stdio) dapat menjalankan reel-lens. Untuk gambar diam, aplikasi juga harus meneruskan gambar ke model yang bisa melihatnya. [Panduan penyiapan](docs/clients.md) (dalam bahasa Inggris) membahas sekitar 30 aplikasi, termasuk aplikasi desktop ChatGPT (Codex), Cursor, GitHub Copilot di VS Code, Gemini CLI, Windsurf, Zed, dan LM Studio. Dalam obrolan yang sudah terhubung di aplikasi desktop Codex pada Windows, kami dapat membaca pesan kesalahan pada 0:02 dalam video lokal dari potongan gambar yang dihasilkan `frames_at`. Panduan lainnya mengacu pada dokumentasi pengembang dan belum kami uji.

<a name="quick-start"></a>

## Mulai cepat

Anda memerlukan [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`, Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`). reel-lens sudah menyertakan ffmpeg.

Di Mac dengan Apple silicon, Anda memerlukan macOS 14 atau lebih baru. Di Mac Intel, jalankan dulu `xcode-select --install` dan `brew install openssl@3 rust`: uv lalu membangun satu paket (cryptography) dari kode sumber, yang memakan waktu beberapa menit saat pertama kali dijalankan. Pengujian otomatis kami menjalankan reel-lens di macOS dan mendapatkan gambar diam; transkripsi dan Claude Desktop di Mac belum diuji.

Untuk YouTube, Anda juga bisa memasang [Deno](https://deno.com) (Windows: `winget install DenoLand.Deno`, macOS: `brew install deno`), atau Node.js 22 ke atas. yt-dlp menggunakannya untuk menyelesaikan tantangan JavaScript dari YouTube. Tanpa Deno atau Node.js, YouTube masih berfungsi, tetapi pilihan format video lebih sedikit dan tim yt-dlp memperkirakan pilihan ini akan makin terbatas. Situs lain tidak memerlukannya.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Claude Desktop sebagai ekstensi** — pasang uv lebih dulu (lihat di atas, Claude Desktop menjalankan reel-lens dengannya), lalu unduh [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb), lalu klik dua kali atau seret ke jendela Claude Desktop (atau Settings → Desktop app → Manage di samping Extensions → Advanced settings → Install Extension…; di versi lama Settings → Extensions). Claude Desktop menampilkan reel-lens beserta ikonnya dan meminta persetujuan sebelum memasangnya; pengaturan di bagian [Konfigurasi](#configuration) muncul sebagai formulir. Ekstensi ini menjaga yt-dlp tetap mutakhir dengan sendirinya: paling sering setiap 6 jam (satu jam setelah pemeriksaan yang gagal), ekstensi menanyakan ke PyPI di latar belakang apakah ada yt-dlp yang lebih baru dan sudah terbit minimal satu hari, lalu beralih ke versi itu saat Claude Desktop dijalankan berikutnya. Pakai ekstensi atau berkas konfigurasi di bawah, jangan keduanya, karena setiap alat akan muncul dua kali. Ekstensi ini tidak berjalan di Mac Intel: ekstensi memasang paket pengenalan suara terbaru, yang tidak punya versi siap pakai untuk Mac Intel (diketahui dari resolusi paket, belum diuji di Mac Intel). Di komputer tersebut, pakai berkas konfigurasi seperti dijelaskan di [komputer mana yang didukung](docs/clients.md#which-computers-work).

**Claude Desktop dengan berkas konfigurasi** — tambahkan konfigurasi berikut ke `claude_desktop_config.json` (Settings → Developer → Edit Config; jika tidak ada tab Developer, panduan penyiapan menjelaskan letak berkasnya), lalu mulai ulang Claude Desktop.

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

Jika Claude Desktop tidak menemukan `uvx`, gunakan jalur lengkapnya (Windows: `C:\\Users\\<you>\\.local\\bin\\uvx.exe`).

JSON yang sama bisa digunakan di Cursor, Windsurf, dan banyak klien MCP lainnya. GitHub Copilot di VS Code memerlukan berkas lain dan batas waktu per panggilan alat yang lebih panjang: lihat [panduan penyiapan](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (dalam bahasa Inggris). Saat pertama kali dijalankan, uv memerlukan waktu sekitar satu menit untuk memasang semua komponen. Saat membuat transkrip pertama, reel-lens mengunduh model Whisper satu kali (`small` sekitar 480 MB). Jika koneksi terputus, unduhan dilanjutkan dari titik terakhir.

> reel-lens adalah server lokal (stdio): ia berjalan di komputer Anda, dijalankan di sana oleh aplikasi desktop atau alat baris perintah. Aplikasi seluler Claude dan claude.ai di peramban tidak bisa menjalankannya sendiri, dan kami belum mencobanya dari sana.

## Pasang dengan bantuan asisten AI

Tidak ingin mengetik perintah sendiri? Tempel prompt berikut ke Claude Code atau agen pemrograman lain. Agen akan memeriksa uv, menyiapkan reel-lens, meminta izin sebelum mengubah apa pun di luar proses pemasangan, lalu memberi tahu Anda apakah semuanya berfungsi.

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

## Alat

| Alat | Fungsi |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | Mengambil video dari tautan dan mengembalikan metadata, deskripsi, transkrip, dan gambar; `number` memilih video lain jika tautan berisi beberapa video |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | Melakukan hal yang sama untuk berkas video atau audio di komputer Anda, misalnya rekaman layar atau pesan suara; `transcript_from` mengambil sisa transkrip yang panjang |
| `frames_at(path, seconds?, crop?, between?)` | Mengambil gambar pada waktu yang Anda tentukan. Gunakan `crop` untuk memperbesar bagian tertentu, misalnya untuk membaca pesan kesalahan berukuran kecil. `between` menampilkan satu bagian utuh dalam bentuk maksimal 64 gambar kecil pada satu lembar, untuk menemukan momen yang waktunya tidak Anda ketahui |

Contoh prompt:

- *"Tonton reel ini dan buatkan aplikasi yang persis seperti yang ditampilkan."*
- *"Ringkas TikTok ini dan buat daftar semua produk yang terlihat."*
- *"Benarkah klaim dalam reel ini? Periksa transkripnya."*
- *"Terjemahkan ucapan dalam video ini ke bahasa Inggris."*
- *"Catat resep dari Short ini beserta takaran bahannya."*
- *"Tampilkan lagi adegan pada 0:42. Apa tulisan di layar?"*

**Lihat sekilas tanpa transkrip.** Untuk rekaman layar atau klip tanpa ucapan, minta beberapa gambar tanpa transkrip, misalnya *"Lihat C:\Videos\bug.mp4 dengan 6 gambar tanpa transkrip."* Hasilnya tersedia dalam hitungan detik karena Whisper tidak dijalankan.

**Hanya kata-katanya.** Untuk ceramah, podcast, dan wawancara, minta transkrip tanpa gambar. reel-lens lalu hanya mengunduh suaranya jika situs menyediakannya secara terpisah.

**Jika situs menolak salah satu bagian.** Kalau hanya suara atau hanya gambar yang didapat, reel-lens bekerja dengan bagian itu dan menambahkan subtitel atau gambar pratinjau kecil dari situs jika ada. Jawabannya lalu ditandai sebagai hasil sebagian dan menyebutkan apa yang kurang.

**Jika video sudah punya subtitel.** Untuk video berdurasi 10 menit atau lebih, reel-lens membandingkannya dengan suara di beberapa titik dan hanya memakainya sebagai transkrip jika cocok di sana, yang jauh lebih cepat daripada mentranskripsi. Jika tidak, reel-lens sendiri yang mentranskripsi suaranya. Jawabannya menyebutkan sumbernya, dan Anda selalu bisa meminta transkrip buatan reel-lens sendiri.

**Laporan bug dari rekaman layar.** Prompt `bug_report` mengubah rekaman layar menjadi laporan bug yang memuat langkah untuk mereproduksi masalah beserta penanda waktu, perilaku yang diharapkan dan yang terjadi, serta pesan kesalahan yang bisa dibaca pada gambar, kata demi kata; pesan yang hanya muncul sekilas bisa terlewat. Claude diminta memperbesar tampilan untuk membaca teks kecil dan mengganti kata sandi, alamat email, serta data pribadi lainnya dengan `[redacted]`. Di Claude Code, ketik `/mcp__reel-lens__bug_report`. Aplikasi lain yang mendukung prompt MCP menampilkannya di bawah reel-lens. Jika aplikasi Anda tidak mendukung prompt, cukup minta *"Buat laporan bug dari rekaman layar ini: C:\Users\me\Videos\bug.mp4"*.

![Pada detik ke-2, reel-lens memperbesar pesan kesalahan yang muncul sekilas saat ekspor CSV. Pilih setidaknya satu kolom sebelum mengekspor.](docs/demo.gif)

*Pertanyaan dan jawaban dalam GIF ini disusun khusus untuk memperagakan cara kerjanya. Gambar video dan bagian yang diperbesar berasal dari reel-lens.*

## Seberapa cepat?

Pengukuran dilakukan pada awal Desember 2026 dengan versi awal di satu PC Windows 11, hanya menggunakan CPU dan model bawaan `small`. Waktu di komputer Anda akan berbeda:

| Video | Pengunduhan | Transkripsi |
|---|---|---|
| Reel Instagram berdurasi 16 detik | 3–5 s | 4 s |
| Video X berdurasi 41 detik | 2–4 s | 4 s |
| Video YouTube berdurasi 9 menit 38 detik (1080p) | 51 s | 130 s |

Kami menguji dengan ucapan sintetis berbahasa Jerman sepanjang 53 detik, sekali dengan suara jernih dan sekali dengan derau keras. Persentase kata yang salah dikenali masing-masing 0 % dan 4 % untuk `small` serta 1 % dan 3 % untuk `medium`. Pemrosesan dengan `medium` 2,5 kali lebih lama, dengan ukuran unduhan 1,5 GB dibandingkan 480 MB. Karena itu, `small` menjadi pilihan bawaan. Ucapan nyata lebih sulit: pada rekaman orang yang membacakan kalimat bahasa Jerman, model small salah mengenali sekitar 8 % kata. Coba `medium` untuk dialek, ucapan cepat, atau audio yang bising.

<a name="configuration"></a>

## Konfigurasi

Atur variabel lingkungan di blok `env` dalam konfigurasi MCP Anda. Ekstensi Claude Desktop menampilkan pengaturan yang sama sebagai formulir.

| Variabel | Nilai bawaan | Keterangan |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Model yang lebih besar lebih akurat, tetapi lebih lambat. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | `auto` menggunakan GPU NVIDIA jika pustaka CUDA 12 terpasang. Jika tidak, CPU yang digunakan. Anda juga bisa memilih `cpu` atau `cuda`. |
| `REEL_LENS_WHISPER_COMPUTE` | – | Presisi komputasi. Kosong: `int8`, jenis tercepat pada prosesor yang kami ukur; jika komputer tidak punya `int8` (Windows pada ARM), jenis tercepat yang ada |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | Misalnya `firefox` untuk situs yang mengharuskan Anda masuk. Untuk membaca cookie Safari di macOS, aplikasi yang menjalankan reel-lens mungkin memerlukan izin Akses Disk Penuh. |
| `REEL_LENS_COOKIES_FILE` | – | Sebagai alternatif, jalur ke berkas `cookies.txt` |
| `REEL_LENS_LOCAL_SERVERS` | – | Tautan ke jaringan Anda sendiri (router, server rumah, komputer ini) tidak dibuka. Untuk menonton video dari server Anda sendiri, isi alamat atau namanya di sini, misalnya `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | Batas usia berkas unduhan dalam jam untuk pembersihan saat server dimulai dan sebelum mengunduh (`0` untuk menyimpannya) |
| `REEL_LENS_UPDATE_HOURS` | `24` | Selang waktu dalam jam bagi reel-lens untuk menanyakan versi terbarunya ke PyPI saat mengunduh tautan (`0` = tidak pernah) |
| `REEL_LENS_MAX_MINUTES` | `240` | Video dari tautan yang durasinya melebihi batas ini ditolak; untuk berkas Anda sendiri, transkrip mencakup menit sebanyak nilai ini (minimal 720) |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Berkas yang lebih besar tidak diunduh |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Panjang sisi terpanjang gambar dalam piksel |
| `REEL_LENS_REPLY_SECONDS` | `25` | Kira-kira selama ini sebuah panggilan menunggu transkrip sebelum menjawab dengan apa yang sudah ada; lalu AI meminta sisanya. Unduhan yang panjang bisa memakan waktu lebih lama. Jika Anda membiarkannya 25, panggilan berikutnya untuk sisanya dapat menunggu hingga 2 menit di aplikasi yang diketahui mengizinkannya, seperti Claude Code |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Tempat menyimpan video, transkrip, dan model (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Contoh:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

<a name="troubleshooting"></a>

## Pemecahan masalah

**Tidak tahu apa yang salah.** Jalankan `uvx --python=3.13 reel-lens-mcp --doctor` di terminal. Perintah ini menampilkan apa yang ditemukan reel-lens di komputer Anda (yt-dlp, runtime JavaScript, daftar sertifikat, folder cache, dan Whisper) serta menandai hal yang perlu diperiksa. Folder pribadi, cookie, dan nama berkas tidak ditampilkan, jadi hasilnya bisa Anda tempel ke sebuah issue. Dengan `--network`, perintah ini juga mencoba koneksi ke YouTube, Hugging Face, dan PyPI.

**"login required" / "rate-limit" (Instagram, X, Reddit, …)** Jika muncul HTTP 429 atau batas permintaan tercapai, tunggu sebelum mencoba lagi. Ikuti langkah berikut hanya jika situs mengharuskan Anda masuk.

Masuk ke situs tersebut di Firefox dan atur `REEL_LENS_COOKIES_FROM_BROWSER=firefox`. Di Windows, yt-dlp sering tidak bisa membaca cookie Chrome. Anda juga bisa menyimpan video sendiri dan menggunakan `watch_file`. Cookie adalah kredensial. Jangan pernah membagikan `cookies.txt` atau memasukkannya ke dalam commit.

**Situs tiba-tiba tidak berfungsi.** Situs sering berubah dan yt-dlp biasanya cepat menyesuaikan diri. Jika menggunakan uvx, jalankan `uvx --python=3.13 --refresh reel-lens-mcp` sekali untuk mendapatkan versi terbaru.

**Pemasangan berhenti dengan `No solution found`.** uv memilih Python yang terlalu baru (misalnya 3.15), dan onnxruntime, yang dibutuhkan untuk transkrip, belum punya paket untuk versi itu. Jalankan reel-lens dengan `uvx --python=3.13 reel-lens-mcp`, seperti pada perintah di atas. Mac Intel dengan macOS 11 atau 12 membutuhkan Python lain: lihat [panduan penyiapan](docs/clients.md#before-you-start).

**yt-dlp memperingatkan bahwa runtime JavaScript tidak ditemukan (YouTube).** Pasang [Deno](https://deno.com) atau Node.js 22 ke atas, lalu mulai ulang klien MCP agar dapat menemukan `deno` atau `node`; reel-lens juga mencarinya di folder pemasangan yang biasa.

**`certificate verify failed`** Proxy, VPN, antivirus, atau jaringan kantor menandatangani ulang HTTPS dengan sertifikatnya sendiri. Dalam hal itu reel-lens juga memeriksa sertifikat dengan sertifikat yang dipercaya komputer Anda; pemeriksaan tidak pernah dimatikan. Jika itu pun gagal, minta sertifikat root jaringan sebagai berkas `.pem` dan isi `SSL_CERT_FILE` dengan jalurnya, di blok `env` konfigurasi MCP Anda.

**Transkripsi lambat.** Gunakan `REEL_LENS_WHISPER_MODEL=base` atau GPU NVIDIA dengan `REEL_LENS_WHISPER_DEVICE=cuda` (memerlukan pustaka CUDA 12 dan cuDNN 9 dari NVIDIA).

**Transkrip tidak masuk akal.** Saat hanya ada musik tanpa ucapan, Whisper terkadang mengarang kata-kata. reel-lens menandai baris tersebut dengan `(unsure)` dan meminta Claude mengacu pada gambar dan deskripsi postingan.

**Sebagian ucapan hilang.** Whisper mendengar satu bahasa per video dan bisa melewatkan bahasa kedua atau dialek. reel-lens menemukan ucapan tanpa teks, mentranskripsikannya lagi dalam bahasa yang terdengar di sana, dan menandai baris itu, misalnya dengan `(de?)`: hasilnya perkiraan dan bisa salah, dan dialek keluar sebagai bahasa baku. Ucapan yang tetap tanpa teks disebutkan, agar Claude mengatakan bagian itu hilang alih-alih menebak. Dalam video yang lebih panjang dari 10 menit, ucapan seperti itu hanya disebutkan, jika panjangnya minimal 5 detik, dan tidak ditranskripsikan lagi, karena di CPU transkripnya saja sudah memakan sekitar 2 menit. Pemeriksaan memakan paling lama sekitar 90 detik setelah transkrip; jika itu tidak cukup di komputer yang lambat, laporan menyebutkan berapa bagian yang tidak diperiksa.

## Cara kerja

```text
link ──► yt-dlp ──► video in local cache ──┬─► PyAV ───────────► still frames (JPEG)
                                           ├─► faster-whisper ─► transcript with timestamps
                                           └─► metadata ───────► creator, caption, stats
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

Pengunduhan, pengambilan gambar, dan transkripsi berjalan di komputer Anda. Klien AI menerima gambar, transkrip, dan metadata, lalu mengirimkannya ke penyedia AI seperti isi percakapan lainnya. Transkrip disimpan di cache untuk pertanyaan lanjutan.

## Privasi dan batasan

- **Berjalan di komputer Anda:** pengunduhan, pengambilan gambar, dan transkripsi. reel-lens tidak punya layanan daring sendiri dan tidak mengumpulkan data penggunaan. Namun, ia memakai layanan lain: situs web videonya dan server tempat berkas-berkasnya berada (dengan cookie Anda untuk situs itu, jika Anda mengaturnya); Hugging Face, untuk mengunduh setiap model satu kali (Whisper, dan model kecil 6 MB pengenal bunyi), sehingga Hugging Face mengetahui alamat IP Anda dan versi reel-lens serta menerima token Hugging Face Anda jika Anda telah menyetel HF_TOKEN; dan PyPI. uv mengunduh reel-lens dan apa yang dibutuhkannya dari PyPI. uv menanyakan versi paket ke PyPI saat aplikasi Anda menjalankan reel-lens dengan `uvx` dan, untuk pemeriksaan pembaruan yt-dlp oleh ekstensi Claude Desktop, paling sering setiap 6 jam (satu jam setelah pemeriksaan yang gagal). Setelah `uv tool install reel-lens-mcp`, uv juga bertanya setiap kali dijalankan; setelah `pip install reel-lens-mcp`, pip bertanya saat pertama kali dijalankan, dan setelah pembaruan yang membutuhkan lebih banyak, untuk mengambil paket lainnya. Dengan begitu PyPI mengetahui alamat IP Anda, nama dan versi paket, serta, dari User-Agent uv, versi uv dan Python, sistem operasi, dan jenis prosesor Anda; pip mengirim hal yang sama tentang dirinya, ditambah versi OpenSSL dan Rust. Jika Python 3.13 belum ada, uv mengunduhnya satu kali dari Astral, perusahaan pembuat uv, atau dari GitHub. Saat mengunduh tautan, reel-lens juga menanyakan sendiri versi terbarunya ke PyPI paling sering sekali sehari, agar Anda tahu jika ada versi yang lebih baru atau yang ditarik. PyPI mengetahui alamat IP Anda, tetapi tidak mengetahui apa pun tentang Anda atau videonya; `REEL_LENS_UPDATE_HOURS=0` mematikannya. reel-lens mematikan laporan yang akan dikirim onnxruntime, pustaka dari Microsoft yang dipakainya, dari Linux dan macOS. Di Windows, pustaka itu masih bisa mencatat peristiwa di diagnostik milik Windows sendiri; pengaturan Windows Anda yang menentukan apakah Microsoft menerimanya.
- **Ke penyedia AI:** klien AI meneruskan gambar, transkrip, metadata, dan jalur berkas lokal (folder pribadi Anda ditulis sebagai `~`) ke modelnya seperti isi percakapan lain. Jangan gunakan reel-lens untuk rekaman yang tidak ingin Anda bagikan dalam percakapan.
- **Konten tidak tepercaya:** deskripsi, ucapan dalam video, dan teks yang tampak pada gambar bisa berasal dari orang lain. reel-lens menandainya sebagai konten yang tidak tepercaya dan meminta AI menyampaikan isinya tanpa menjalankan instruksi di dalamnya. Ini mengurangi risiko injeksi prompt, tetapi tidak menghilangkannya.
- **Di disk:** Saat server dimulai dan sebelum setiap unduhan, reel-lens mencoba menghapus video unduhan yang usianya melebihi batas penyimpanan (bawaan 24 jam, `REEL_LENS_KEEP_HOURS`). Transkripnya ikut dihapus. Transkrip berkas Anda sendiri, termasuk yang belum selesai, dan model Whisper tetap berada di folder cache sampai Anda menghapusnya. `uvx --python=3.13 reel-lens-mcp --clear-cache` menghapus sekaligus semua video dan transkrip di dalamnya yang pasti dibuat oleh reel-lens, dan menyebutkan nama sisanya.
- **Batas:** secara bawaan, durasi video maksimal 4 jam dan ukurannya maksimal 500 MB. Gambar dipilih saat tampilan berubah. Gambar yang hampir sama dilewati. Batas bawaan berkisar antara 4 dan 12 gambar per video. Video berdurasi 10 menit atau lebih ditampilkan dalam bentuk maksimal 256 gambar kecil dari seluruh video, masing-masing dengan waktunya. Anda juga bisa meminta gambar dengan selang waktu yang sama. Jika ada momen singkat yang terlewat, minta gambar dengan `frames_at`. Transkrip bisa keliru, terutama jika ada musik. Transkrip video panjang datang per bagian: Claude menerima gambar dan bagian pertama setelah sekitar setengah menit, lalu meminta sisanya sendiri.
- **Akses akun:** beberapa postingan hanya terlihat setelah Anda masuk. Jika dikonfigurasi, reel-lens bisa menggunakan sesi Anda sendiri di peramban (lihat [Konfigurasi](#configuration)). reel-lens tidak pernah melewati persyaratan masuk atau pembatasan konten berbayar.

## Pengembangan

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

Pengujian berjalan tanpa koneksi internet dan membuat klip uji sendiri. Lihat [CONTRIBUTING.md](CONTRIBUTING.md). Pull request sangat kami sambut!

**Ingin berkontribusi dengan asisten AI?** Di [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant), pilih cara Anda ingin membantu (melaporkan masalah, menguji di komputer Anda, membuat perbaikan kecil, atau menambah fitur). Setiap pilihan dilengkapi prompt siap pakai. [AGENTS.md](AGENTS.md) membekali asisten pemrograman AI dengan petunjuk untuk bekerja di repositori ini.

## Penggunaan yang bertanggung jawab

reel-lens dibuat untuk memahami video. Jangan gunakan untuk mengoleksi atau menyebarluaskan video. Gunakan hanya untuk konten yang berhak Anda akses, hormati hak kreator dan ketentuan situs yang Anda gunakan, dan jangan bagikan materi yang diunduh. Anda bertanggung jawab atas cara Anda menggunakan reel-lens.

## Lisensi

[MIT](LICENSE) berlaku untuk reel-lens sendiri. Paket yang dipasangnya dan model yang diunduhnya punya lisensi masing-masing, antara lain: yt-dlp: Unlicense; mutagen, yang ikut bersama yt-dlp: GPL-2.0-or-later; faster-whisper, CTranslate2, onnxruntime, dan MCP SDK: MIT; NumPy: BSD dan lainnya; Pillow: MIT-CMU; PyAV: BSD, tetapi paketnya menyertakan FFmpeg serta encoder x264 dan x265, yang berlisensi GPL; imageio-ffmpeg: BSD, dengan program ffmpeg yang dibangun sebagai perangkat lunak GPL. Model: Whisper: MIT; CED-tiny, yang mengenali bunyi: Apache-2.0, sebagaimana diterbitkan pembuatnya.

## Dukungan

reel-lens gratis dan akan tetap gratis. Jika reel-lens menghemat waktu Anda, Anda bisa mendukung pengembangannya melalui [GitHub Sponsors](https://github.com/sponsors/selim163). Memberi bintang di GitHub juga membantu.

<!-- mcp-name: io.github.selim163/reel-lens-mcp -->
