![reel-lens: Một thấu kính phát sáng biến video thành ảnh tĩnh, âm thanh và bản chép lời có mốc thời gian. Cho Claude xem mọi video từ TikTok, Instagram, YouTube, X hoặc tệp cục bộ, miễn phí và ngay trên máy tính của bạn.](docs/banner.jpg)

🌐 [English](README.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · [Español](README.es.md) · [हिन्दी](README.hi.md) · [العربية](README.ar.md) · [Português](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [বাংলা](README.bn.md) · [Bahasa Indonesia](README.id.md) · [اردو](README.ur.md) · **Tiếng Việt** · [Filipino](README.fil.md) · [Türkçe](README.tr.md) · [Nederlands](README.nl.md) · [Polski](README.pl.md) · [Italiano](README.it.md)

# reel-lens 🎬 — cho Claude và các trợ lý AI khác xem video

[![CI](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/selim163/reel-lens-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/reel-lens-mcp)](https://pypi.org/project/reel-lens-mcp/)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-black)

**Dán đường dẫn video. Trợ lý AI của bạn sẽ xem rồi bắt tay vào việc.**
Biến video TikTok, Reel trên Instagram, video YouTube và bản quay màn hình thành mã nguồn, báo cáo lỗi, công thức nấu ăn và ghi chú. Miễn phí, mã nguồn mở, không cần khóa API: việc tải video, trích xuất khung hình và chép lời đều diễn ra trên máy tính của bạn.

> Đây là bản dịch README tiếng Anh. Nếu có khác biệt, hãy lấy [bản tiếng Anh](README.md) làm chuẩn.

<!-- Reserved for the real Streaks/TikTok demo. -->

```text
You:    Watch this reel and build me exactly the app it shows: https://www.instagram.com/reel/...
Claude: [watch_video] The reel shows a habit tracker with a weekly grid and a streak counter.
        At 0:12 a habit is added, at 0:27 dark mode turns on. Here is the app: ...
```

*Ví dụ để minh họa cách hoạt động, không phải cuộc trò chuyện được ghi lại.*

## Bạn có thể làm gì với reel-lens

- 🛠️ **Làm ra thứ mà video giới thiệu:** dán video demo ứng dụng hoặc hướng dẫn lập trình rồi yêu cầu *"Xem video này và làm cho tôi một ứng dụng y hệt."* Claude thấy những gì diễn ra trên màn hình và có thể phóng to đoạn mã.
- 🐞 **Biến bản quay màn hình thành báo cáo lỗi:** các bước tái hiện lỗi kèm mốc thời gian và nguyên văn những thông báo lỗi đọc được.
- 🍳 **Lấy phần hữu ích từ một reel:** công thức nấu ăn kèm định lượng, lịch tập luyện, bản tóm tắt, bản dịch hoặc kiểm chứng thông tin.

[Các yêu cầu mẫu có thể sao chép để phân tích video (tiếng Anh)](docs/examples.md)

reel-lens là máy chủ [MCP](https://modelcontextprotocol.io) chạy cục bộ, cung cấp cho Claude những thông tin cần thiết để hiểu video.

- 📝 **Lời nói:** bản chép lời có mốc thời gian, được tạo ngay trên máy của bạn bằng [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
- 🖼️ **Hình ảnh:** một khung hình cho mỗi cảnh trong toàn bộ video và khung hình tại bất kỳ thời điểm nào bạn yêu cầu
- 🏷️ **Thông tin liên quan:** người tạo nội dung, mô tả bài đăng, ngày đăng, lượt xem và lượt thích

## Cài đặt bằng một lệnh

Khi máy tính đã có [uv](https://docs.astral.sh/uv/getting-started/installation/), lệnh này sẽ thêm reel-lens vào Claude Code:

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

Claude Desktop (cũng cần uv): tải [tiện ích mở rộng](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) rồi nhấp đúp vào tệp ([chi tiết](#quick-start)). Không dùng được trên máy Mac Intel: xem [những máy nào dùng được](docs/clients.md#which-computers-work).

Ứng dụng ChatGPT trên máy tính (cũng cần uv): chạy lệnh này, khởi động lại ứng dụng rồi thêm reel-lens bằng nút dấu cộng trong Plugins → Personal:

```bash
uvx --python=3.13 reel-lens-mcp@latest setup chatgpt
```

Sau đó, reel-lens dự kiến sẽ hoạt động trong các cuộc trò chuyện Codex và, nếu bạn dùng gói ChatGPT trả phí, trong các cuộc trò chuyện Work chạy trên máy của bạn. Chúng tôi chưa kiểm thử lệnh này trong ứng dụng ([chi tiết bằng tiếng Anh](docs/clients.md#chatgpt-desktop-app-and-codex)).

Cursor, nay có tên Grok Build (cũng cần uv): nhấp vào nút rồi xác nhận cài đặt trong Cursor ([chi tiết bằng tiếng Anh](docs/clients.md#cursor)).

[![Cài đặt vào Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=reel-lens&config=eyJ0eXBlIjoic3RkaW8iLCJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLXB5dGhvbj0zLjEzIiwicmVlbC1sZW5zLW1jcCJdfQ%3D%3D)

VS Code không có nút ở đây: liên kết cài đặt của VS Code không đặt được giới hạn thời gian dài hơn cho mỗi lần gọi công cụ mà reel-lens cần trong Copilot, vì vậy hãy làm theo [các bước cho Copilot](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (bằng tiếng Anh). Với các ứng dụng khác, hãy làm theo [hướng dẫn thiết lập](docs/clients.md) (bằng tiếng Anh).

## Dùng được với

**Đã kiểm thử** ngày 4 tháng 12 năm 2026 với một phiên bản ban đầu (Windows 11) trên TikTok, Instagram Reels, YouTube và X. Trên mỗi trang, chúng tôi đều đã thử tải video, trích xuất khung hình và chép lời. Các trang thay đổi thường xuyên, nên hôm nay một liên kết có thể không dùng được.

**Được yt-dlp hỗ trợ nhưng chúng tôi chưa kiểm thử:** Facebook, Reddit, Vimeo, clip trên Twitch, Bilibili và [tất cả các trang khác mà yt-dlp hỗ trợ](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). Một số bài đăng chỉ xem được sau khi đăng nhập, chẳng hạn như một video Reddit trong lần thử của chúng tôi. Xem [Khắc phục sự cố](#troubleshooting).

Bạn cũng có thể dùng tệp video và âm thanh trên máy (mp4, mov, mkv, webm, avi, ts, wmv, gif, mp3, m4a, ogg, opus, wav, flac và nhiều loại khác).

**Ứng dụng AI:** đã thử nghiệm trên Claude Code và Claude Desktop (Windows 11). Ứng dụng nào khởi chạy được máy chủ MCP cục bộ (stdio) thì khởi chạy được reel-lens. Để có khung hình tĩnh, ứng dụng còn phải chuyển ảnh đến một mô hình xem được ảnh. [Hướng dẫn thiết lập](docs/clients.md) (bằng tiếng Anh) đề cập khoảng 30 ứng dụng, trong đó có ứng dụng ChatGPT trên máy tính (Codex), Cursor, GitHub Copilot trong VS Code, Gemini CLI, Windsurf, Zed và LM Studio. Trong một cuộc trò chuyện đã kết nối trên ứng dụng Codex dành cho Windows, chúng tôi đọc được thông báo lỗi ở mốc 0:02 của một video cục bộ nhờ phần ảnh do `frames_at` cắt ra. Các cấu hình còn lại dựa trên tài liệu của nhà phát triển và chưa được chúng tôi kiểm thử.

<a name="quick-start"></a>

## Bắt đầu nhanh

Bạn cần cài [uv](https://docs.astral.sh/uv/getting-started/installation/) (Windows: `winget install astral-sh.uv`, macOS: `brew install uv`, Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`). reel-lens đã có sẵn ffmpeg.

Trên máy Mac dùng chip Apple, bạn cần macOS 14 trở lên. Trên máy Mac Intel, hãy chạy trước `xcode-select --install` và `brew install openssl@3 rust`: uv sẽ tự biên dịch một gói (cryptography) từ mã nguồn, nên lần khởi động đầu tiên mất vài phút. Các bài kiểm thử tự động của chúng tôi khởi chạy reel-lens trên macOS và lấy được khung hình tĩnh; phần chép lời và Claude Desktop trên Mac chưa được kiểm thử.

Với YouTube, bạn có thể cài thêm [Deno](https://deno.com) (Windows: `winget install DenoLand.Deno`, macOS: `brew install deno`), hoặc Node.js 22 trở lên. yt-dlp dùng một trong hai công cụ này để giải các thử thách JavaScript của YouTube. Nếu không có công cụ nào, YouTube vẫn hoạt động nhưng có ít định dạng video hơn. Nhóm yt-dlp dự đoán hạn chế này sẽ tăng lên. Các trang khác không cần đến chúng.

**Claude Code**

```bash
claude mcp add reel-lens --scope user -- uvx --python=3.13 reel-lens-mcp
```

**Claude Desktop với tiện ích mở rộng** — Cài uv trước (xem ở trên) vì Claude Desktop dùng uv để khởi chạy reel-lens. Sau đó tải [reel-lens.mcpb](https://github.com/selim163/reel-lens-mcp/releases/latest/download/reel-lens.mcpb) và nhấp đúp vào tệp hoặc kéo tệp vào cửa sổ Claude Desktop. Bạn cũng có thể chọn Settings → Desktop app → Manage bên cạnh Extensions → Advanced settings → Install Extension…; ở phiên bản cũ là Settings → Extensions. Claude Desktop hiển thị reel-lens cùng biểu tượng và hỏi ý kiến bạn trước khi cài đặt. Các tùy chọn trong phần [Cấu hình](#configuration) xuất hiện dưới dạng biểu mẫu. Tiện ích mở rộng tự giữ yt-dlp luôn mới: tối đa một lần mỗi 6 giờ (một giờ sau một lần kiểm tra thất bại), nó hỏi PyPI trong nền xem có bản yt-dlp mới hơn đã phát hành ít nhất một ngày hay không, và chuyển sang bản đó ở lần khởi động Claude Desktop tiếp theo. Chỉ dùng tiện ích mở rộng hoặc tệp cấu hình bên dưới. Nếu dùng cả hai, mỗi công cụ sẽ xuất hiện hai lần. Tiện ích mở rộng không chạy trên máy Mac Intel: nó cài các gói nhận dạng giọng nói mới nhất, nhưng các gói này không có bản dựng sẵn cho những máy đó (phát hiện qua việc phân giải gói, chưa thử trên máy Mac Intel). Trên các máy đó, hãy dùng tệp cấu hình như mô tả ở [những máy nào dùng được](docs/clients.md#which-computers-work).

**Claude Desktop với tệp cấu hình** — thêm phần sau vào `claude_desktop_config.json` (Settings → Developer → Edit Config; nếu bạn không có thẻ Developer, hướng dẫn thiết lập cho biết tệp nằm ở đâu) rồi khởi động lại Claude Desktop.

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

Nếu Claude Desktop không tìm thấy `uvx`, hãy ghi đường dẫn đầy đủ (Windows: `C:\\Users\\<you>\\.local\\bin\\uvx.exe`).

Cấu hình JSON này cũng dùng được trong Cursor, Windsurf và nhiều ứng dụng khách MCP khác. GitHub Copilot trong VS Code cần một tệp khác và giới hạn thời gian dài hơn cho mỗi lần gọi công cụ: xem [hướng dẫn thiết lập](docs/clients.md#github-copilot-in-vs-code-and-copilot-cli) (bằng tiếng Anh). Lần khởi động đầu tiên mất khoảng một phút để uv cài đặt mọi thứ. Khi chép lời lần đầu, reel-lens tải mô hình Whisper một lần (`small` khoảng 480 MB). Nếu kết nối bị gián đoạn, quá trình tải sẽ tiếp tục từ chỗ đã dừng.

> reel-lens là máy chủ cục bộ (stdio): nó chạy trên máy của bạn, do một ứng dụng máy tính hoặc công cụ dòng lệnh trên máy đó khởi chạy. Ứng dụng Claude trên điện thoại và claude.ai trong trình duyệt không thể tự khởi chạy nó, và chúng tôi chưa thử dùng nó từ đó.

## Cài đặt bằng trợ lý AI

Không muốn tự gõ lệnh? Dán yêu cầu sau vào Claude Code hoặc một tác nhân lập trình khác. Tác nhân sẽ kiểm tra uv, thiết lập reel-lens, xin phép trước khi thay đổi bất cứ thứ gì ngoài phạm vi cài đặt và báo cho bạn biết mọi thứ có hoạt động hay không.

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

## Công cụ

| Công cụ | Chức năng |
|---|---|
| `watch_video(url, frames?, language?, transcribe?, scenes?, number?)` | Lấy video từ đường dẫn và trả về siêu dữ liệu, mô tả, bản chép lời và các khung hình; `number` chọn video khác khi đường dẫn có nhiều video |
| `watch_file(path, frames?, language?, transcribe?, scenes?, transcript_from?)` | Thực hiện tương tự với tệp video hoặc âm thanh trên máy của bạn, chẳng hạn như bản quay màn hình hoặc tin nhắn thoại; `transcript_from` lấy phần còn lại của bản chép lời dài |
| `frames_at(path, seconds?, crop?, between?)` | Lấy khung hình tại các thời điểm cụ thể. Dùng `crop` để phóng to một vùng ảnh, chẳng hạn để đọc thông báo lỗi có chữ nhỏ. `between` hiển thị cả một đoạn thành tối đa 64 hình nhỏ ghép trong một ảnh, để tìm khoảnh khắc mà bạn không biết thời điểm |

Một số yêu cầu mẫu:

- *"Xem reel này và làm cho tôi một ứng dụng giống hệt ứng dụng trong video."*
- *"Tóm tắt video TikTok này và liệt kê tất cả sản phẩm xuất hiện trong đó."*
- *"Nhận định trong reel này có đúng không? Hãy kiểm tra bản chép lời."*
- *"Dịch lời nói trong video này sang tiếng Anh."*
- *"Ghi lại công thức nấu ăn trong video Short này, kèm định lượng từng nguyên liệu."*
- *"Cho tôi xem lại cảnh ở 0:42. Trên màn hình viết gì?"*

**Xem nhanh mà không cần chép lời.** Với bản quay màn hình hoặc clip không có lời nói, hãy yêu cầu vài khung hình và bỏ qua bước chép lời, chẳng hạn *"Xem C:\Videos\bug.mp4 với 6 khung hình, không cần chép lời."* Bạn sẽ nhận được câu trả lời sau vài giây vì Whisper không phải chạy.

**Chỉ cần lời nói.** Với bài nói chuyện, podcast và phỏng vấn, hãy yêu cầu bản chép lời mà không cần khung hình. Khi đó, nếu trang web cung cấp âm thanh riêng, reel-lens chỉ tải phần âm thanh.

**Khi trang web từ chối một phần.** Nếu chỉ nhận được âm thanh hoặc chỉ có hình, reel-lens làm việc với phần đó và thêm phụ đề hoặc ảnh xem trước cỡ nhỏ của trang nếu có. Câu trả lời khi đó được ghi rõ là kết quả một phần và nêu phần còn thiếu.

**Khi video đã có phụ đề.** Với video từ 10 phút trở lên, reel-lens so phụ đề với âm thanh ở vài chỗ và chỉ dùng chúng làm bản chép lời nếu khớp ở đó, nhanh hơn nhiều so với tự chép lời. Nếu không, reel-lens tự chép lời từ âm thanh. Câu trả lời nêu rõ nguồn, và bạn luôn có thể yêu cầu bản chép lời của chính reel-lens.

**Tạo báo cáo lỗi từ bản quay màn hình.** Mẫu yêu cầu `bug_report` tạo báo cáo gồm các bước tái hiện lỗi kèm mốc thời gian, kết quả mong đợi, kết quả thực tế và nguyên văn những thông báo lỗi đọc được trên khung hình; thông báo chỉ hiện thoáng qua có thể bị bỏ sót. Claude được yêu cầu phóng to chữ nhỏ và thay mật khẩu, địa chỉ email cùng các dữ liệu riêng tư khác bằng `[redacted]`. Trong Claude Code, gõ `/mcp__reel-lens__bug_report`. Các ứng dụng khác hỗ trợ mẫu yêu cầu MCP sẽ liệt kê mẫu này trong mục reel-lens. Nếu ứng dụng không hỗ trợ, bạn chỉ cần nói *"Tạo báo cáo lỗi từ bản quay màn hình này: C:\Users\me\Videos\bug.mp4"*.

![Ở giây thứ 2, reel-lens phóng to thông báo lỗi thoáng hiện khi xuất tệp CSV. Cần chọn ít nhất một cột trước khi xuất.](docs/demo.gif)

*Câu hỏi và câu trả lời trong ảnh GIF này được dàn dựng để minh họa cách sử dụng. Các khung hình và phần ảnh phóng to đều do reel-lens cung cấp.*

## Mất bao lâu?

Đo vào đầu tháng 12 năm 2026 với một phiên bản ban đầu trên một máy tính Windows 11, chỉ dùng CPU và mô hình mặc định `small`. Thời gian trên máy của bạn sẽ khác:

| Video | Tải xuống | Chép lời |
|---|---|---|
| Reel Instagram dài 16 giây | 3–5 s | 4 s |
| Video trên X dài 41 giây | 2–4 s | 4 s |
| Video YouTube dài 9 phút 38 giây (1080p) | 51 s | 130 s |

Chúng tôi thử một đoạn giọng nói tiếng Đức do máy tính tạo, dài 53 giây, một lần với âm thanh rõ và một lần có tiếng ồn lớn. Tỉ lệ từ nhận dạng sai của `small` lần lượt là 0 % và 4 %, còn của `medium` là 1 % và 3 %. Thời gian xử lý của `medium` gấp 2,5 lần, dung lượng tải về là 1,5 GB thay vì 480 MB. Vì vậy, `small` là lựa chọn mặc định. Giọng nói thật khó hơn: với bản ghi âm người đọc to các câu tiếng Đức, mô hình small nhận dạng sai khoảng 8 % số từ. Hãy thử `medium` với tiếng địa phương, giọng nói nhanh hoặc âm thanh nhiều tạp âm.

<a name="configuration"></a>

## Cấu hình

Đặt các biến môi trường trong khối `env` của cấu hình MCP. Trong tiện ích mở rộng của Claude Desktop, các tùy chọn này xuất hiện dưới dạng biểu mẫu.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `REEL_LENS_WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium`, `large-v3`. Mô hình lớn hơn cho kết quả chính xác hơn nhưng chạy chậm hơn. |
| `REEL_LENS_WHISPER_DEVICE` | `auto` | Với `auto`, chương trình dùng GPU NVIDIA nếu đã cài các thư viện CUDA 12, nếu không sẽ dùng CPU. Bạn cũng có thể đặt `cpu` hoặc `cuda`. |
| `REEL_LENS_WHISPER_COMPUTE` | – | Độ chính xác số học. Để trống: `int8`, loại nhanh nhất trên các bộ xử lý chúng tôi đã đo; nếu máy không có `int8` (Windows trên ARM), dùng loại nhanh nhất mà máy có |
| `REEL_LENS_COOKIES_FROM_BROWSER` | – | Ví dụ `firefox` cho các trang yêu cầu đăng nhập. Để đọc cookie Safari trên macOS, ứng dụng khởi chạy reel-lens có thể cần quyền truy cập toàn bộ ổ đĩa. |
| `REEL_LENS_COOKIES_FILE` | – | Thay vào đó, bạn có thể cung cấp đường dẫn đến tệp `cookies.txt` |
| `REEL_LENS_LOCAL_SERVERS` | – | Các liên kết dẫn vào mạng riêng của bạn (bộ định tuyến, máy chủ tại nhà, chính máy tính này) sẽ không được mở. Để xem video từ máy chủ của riêng bạn, hãy nhập địa chỉ hoặc tên của máy chủ đó vào đây, ví dụ `192.168.1.20` |
| `REEL_LENS_KEEP_HOURS` | `24` | Khi khởi động và trước mỗi lần tải xuống, các tệp đã tải về cũ hơn số giờ này sẽ bị xóa (`0` để giữ lại) |
| `REEL_LENS_UPDATE_HOURS` | `24` | Cứ bao nhiêu giờ thì reel-lens được hỏi PyPI về phiên bản mới nhất của mình khi đang tải một liên kết (`0` = không bao giờ) |
| `REEL_LENS_MAX_MINUTES` | `240` | Từ chối video từ liên kết dài hơn mức này; với tệp của chính bạn, bản chép lời bao gồm chừng này phút (ít nhất 720) |
| `REEL_LENS_MAX_FILESIZE_MB` | `500` | Không tải tệp lớn hơn mức này |
| `REEL_LENS_FRAME_MAX_SIDE` | `1024` | Độ dài cạnh dài nhất của khung hình, tính bằng pixel |
| `REEL_LENS_REPLY_SECONDS` | `25` | Đại khái là thời gian một lệnh gọi chờ bản chép lời trước khi trả về phần đã có; sau đó AI yêu cầu phần còn lại. Tải xuống lâu có thể mất thêm thời gian. Nếu bạn giữ 25, các lệnh gọi sau để lấy phần còn lại có thể chờ tới 2 phút trong những ứng dụng được biết là cho phép điều đó, chẳng hạn Claude Code |
| `REEL_LENS_CACHE` | `~/.cache/reel-lens` | Nơi lưu video, bản chép lời và mô hình (Windows: `%USERPROFILE%\.cache\reel-lens`) |

Ví dụ:

```json
"env": { "REEL_LENS_WHISPER_MODEL": "medium", "REEL_LENS_COOKIES_FROM_BROWSER": "firefox" }
```

<a name="troubleshooting"></a>

## Khắc phục sự cố

**Không rõ lỗi ở đâu.** Chạy `uvx --python=3.13 reel-lens-mcp --doctor` trong terminal. Lệnh này liệt kê những gì reel-lens tìm thấy trên máy tính của bạn (yt-dlp, môi trường chạy JavaScript, danh sách chứng chỉ, thư mục bộ nhớ đệm và Whisper) và đánh dấu những mục cần xem lại. Nó không hiện thư mục người dùng, cookie hay tên tệp, nên bạn có thể dán kết quả vào một issue. Với `--network`, lệnh này còn thử kết nối tới YouTube, Hugging Face và PyPI.

**"login required" / "rate-limit" (Instagram, X, Reddit, …)** Nếu gặp lỗi HTTP 429 hoặc đạt giới hạn số yêu cầu, hãy đợi một lúc rồi thử lại. Chỉ làm theo các bước dưới đây nếu trang web yêu cầu đăng nhập.

Đăng nhập vào trang đó bằng Firefox rồi đặt `REEL_LENS_COOKIES_FROM_BROWSER=firefox`. Trên Windows, yt-dlp thường không đọc được cookie của Chrome. Bạn cũng có thể tự lưu video và dùng `watch_file`. Cookie là thông tin đăng nhập. Tuyệt đối không chia sẻ hoặc commit tệp `cookies.txt`.

**Một trang đột nhiên ngừng hoạt động.** Các trang thường xuyên thay đổi và yt-dlp thường cập nhật rất nhanh. Nếu dùng uvx, chạy `uvx --python=3.13 --refresh reel-lens-mcp` một lần để lấy phiên bản mới nhất.

**Cài đặt dừng lại với `No solution found`.** uv đã chọn một bản Python quá mới (ví dụ 3.15), và onnxruntime (thư viện cần cho việc chép lời) chưa có gói cho bản đó. Hãy chạy reel-lens bằng `uvx --python=3.13 reel-lens-mcp`, như trong các lệnh ở trên. Máy Mac Intel chạy macOS 11 hoặc 12 cần một bản Python khác: xem [hướng dẫn thiết lập](docs/clients.md#before-you-start).

**yt-dlp cảnh báo thiếu môi trường chạy JavaScript (YouTube).** Cài [Deno](https://deno.com) hoặc Node.js 22 trở lên rồi khởi động lại ứng dụng khách MCP để ứng dụng tìm thấy `deno` hoặc `node`; reel-lens cũng tìm chúng trong các thư mục cài đặt thông thường.

**`certificate verify failed`** Một proxy, VPN, phần mềm diệt virus hoặc mạng công ty ký lại HTTPS bằng chứng chỉ riêng. Khi đó reel-lens còn đối chiếu chứng chỉ đó với cả các chứng chỉ mà máy tính của bạn tin cậy; nó không bao giờ tắt việc kiểm tra. Nếu vẫn thất bại, hãy lấy chứng chỉ gốc của mạng dưới dạng tệp `.pem` và đặt `SSL_CERT_FILE` thành đường dẫn của tệp đó, trong khối `env` của cấu hình MCP.

**Chép lời chậm.** Dùng `REEL_LENS_WHISPER_MODEL=base` hoặc GPU NVIDIA với `REEL_LENS_WHISPER_DEVICE=cuda` (cần các thư viện CUDA 12 và cuDNN 9 của NVIDIA).

**Bản chép lời vô nghĩa.** Khi chỉ có nhạc mà không có tiếng nói, đôi khi Whisper tự bịa ra từ. reel-lens đánh dấu các dòng đó bằng `(unsure)` và yêu cầu Claude dựa vào khung hình và mô tả bài đăng.

**Thiếu một phần lời nói.** Whisper chỉ nghe một ngôn ngữ cho mỗi video và có thể bỏ sót ngôn ngữ thứ hai hoặc tiếng địa phương. reel-lens tìm những đoạn có lời nói nhưng chưa được chép, chép lại lần nữa bằng ngôn ngữ nghe thấy ở đó và đánh dấu các dòng ấy, ví dụ `(de?)`: chúng chỉ gần đúng và có thể sai, và tiếng địa phương được chép thành ngôn ngữ chuẩn. Những đoạn vẫn không chép được sẽ được nêu ra, để Claude cho biết là còn thiếu thay vì đoán mò. Trong video dài hơn 10 phút, lời nói như vậy chỉ được nêu ra, từ 5 giây trở lên, chứ không được chép lại, vì trên CPU riêng phần chép lời đã mất khoảng 2 phút. Bước kiểm tra kéo dài tối đa khoảng 90 giây sau phần chép lời; nếu trên máy chậm vẫn chưa đủ, báo cáo cho biết có bao nhiêu chỗ chưa được kiểm tra.

## Cách hoạt động

```text
link ──► yt-dlp ──► video in local cache ──┬─► PyAV ───────────► still frames (JPEG)
                                           ├─► faster-whisper ─► transcript with timestamps
                                           └─► metadata ───────► creator, caption, stats
                                                   │
                                     MCP (stdio) ◄─┘──► Claude
```

Quá trình tải video, trích xuất khung hình và chép lời diễn ra trên máy tính của bạn. Ứng dụng khách AI nhận khung hình, bản chép lời và siêu dữ liệu rồi gửi chúng đến nhà cung cấp AI như các nội dung trò chuyện khác. Bản chép lời được lưu trong bộ nhớ đệm để trả lời các câu hỏi tiếp theo.

## Quyền riêng tư và giới hạn

- **Chạy trên máy của bạn:** tải video, trích xuất khung hình và chép lời. reel-lens không có dịch vụ trực tuyến riêng và không thu thập dữ liệu sử dụng. Tuy vậy, nó có dùng các dịch vụ khác: trang web của video và các máy chủ chứa tệp của video (kèm cookie của bạn cho chúng, nếu bạn đã thiết lập); Hugging Face, để tải mỗi mô hình một lần (Whisper và một mô hình nhỏ 6 MB nhận biết âm thanh), qua đó Hugging Face biết địa chỉ IP của bạn và phiên bản reel-lens, đồng thời nhận token Hugging Face của bạn nếu bạn đã đặt HF_TOKEN; và PyPI. uv tải reel-lens cùng những gì nó cần từ PyPI. uv hỏi PyPI về phiên bản các gói khi ứng dụng của bạn khởi động reel-lens bằng `uvx`, còn để kiểm tra bản cập nhật yt-dlp của tiện ích mở rộng Claude Desktop thì hỏi tối đa một lần mỗi 6 giờ (một giờ sau một lần kiểm tra thất bại). Sau `uv tool install reel-lens-mcp`, uv cũng hỏi mỗi lần khởi động; sau `pip install reel-lens-mcp`, pip hỏi ở lần khởi động đầu tiên, và sau bản cập nhật cần thêm gói, để tải các gói còn lại. Qua đó PyPI biết địa chỉ IP của bạn, tên và phiên bản các gói, cũng như, qua User-Agent của uv, phiên bản uv và Python, hệ điều hành và loại bộ xử lý của bạn; pip cũng gửi thông tin như vậy về chính nó, kèm phiên bản OpenSSL và Rust. Nếu máy thiếu Python 3.13, uv tải nó một lần từ Astral, công ty làm ra uv, hoặc từ GitHub. Trong khi tải một liên kết, reel-lens cũng tự hỏi PyPI, tối đa mỗi ngày một lần, về phiên bản mới nhất của mình, để bạn biết khi có phiên bản mới hơn hoặc phiên bản bị thu hồi. PyPI biết địa chỉ IP của bạn nhưng không biết gì về bạn hay video; `REEL_LENS_UPDATE_HOURS=0` sẽ tắt việc này. reel-lens tắt các báo cáo mà onnxruntime, một thư viện của Microsoft mà nó dùng, sẽ gửi đi từ Linux và macOS. Trên Windows, thư viện đó vẫn có thể ghi lại sự kiện vào hệ thống chẩn đoán của chính Windows; cài đặt Windows của bạn quyết định Microsoft có nhận được chúng hay không.
- **Gửi đến nhà cung cấp AI:** ứng dụng khách AI chuyển khung hình, bản chép lời, siêu dữ liệu và đường dẫn tệp cục bộ (thư mục cá nhân của bạn được viết là `~`) cho mô hình như mọi nội dung trò chuyện khác. Đừng dùng reel-lens với bản ghi mà bạn không muốn chia sẻ trong cuộc trò chuyện.
- **Nội dung không đáng tin cậy:** mô tả, lời nói và chữ xuất hiện trong khung hình có thể đến từ người khác. reel-lens đánh dấu chúng là nội dung không đáng tin cậy và yêu cầu AI thuật lại nội dung nhưng không làm theo các chỉ dẫn bên trong. Cách này giúp giảm nhưng không loại bỏ hoàn toàn nguy cơ tấn công chèn lệnh (prompt injection).
- **Lưu trên ổ đĩa:** Khi máy chủ khởi động và trước mỗi lần tải xuống, reel-lens cố xóa những video đã tải về quá 24 giờ theo mặc định (`REEL_LENS_KEEP_HOURS`). Bản chép lời của chúng cũng bị xóa theo. Bản chép lời của các tệp riêng của bạn, kể cả bản chưa xong, và mô hình Whisper vẫn nằm trong thư mục bộ nhớ đệm cho đến khi bạn xóa thư mục đó. `uvx --python=3.13 reel-lens-mcp --clear-cache` xóa cùng lúc mọi video và bản chép lời trong đó chắc chắn do reel-lens tạo ra, và nêu tên phần còn lại.
- **Giới hạn:** mặc định tối đa 4 giờ và 500 MB mỗi video. Các khung hình được chọn khi hình ảnh thay đổi, bỏ qua những hình gần như trùng nhau. Giới hạn mặc định dao động từ 4 đến 12 hình tùy video. Nếu muốn, bạn có thể yêu cầu lấy hình cách đều nhau theo thời gian. Riêng video từ 10 phút trở lên thì được gửi dưới dạng tối đa 256 hình nhỏ của cả video, mỗi hình kèm thời điểm. Vẫn có thể bỏ sót một khoảnh khắc ngắn; khi đó hãy yêu cầu xem bằng `frames_at`. Bản chép lời có thể sai, nhất là khi có nhạc. Bản chép lời của video dài được gửi theo từng phần: sau khoảng nửa phút, Claude nhận các khung hình và phần đầu, rồi tự yêu cầu phần còn lại.
- **Đăng nhập:** một số bài đăng chỉ xem được khi đã đăng nhập. Nếu bạn thiết lập, reel-lens có thể dùng phiên đăng nhập của chính bạn trong trình duyệt (xem [Cấu hình](#configuration)). Công cụ không bao giờ vượt qua yêu cầu đăng nhập hoặc tường thu phí.

## Phát triển

```bash
git clone https://github.com/selim163/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

Bộ kiểm thử chạy ngoại tuyến và tự tạo các clip dùng để kiểm thử. Xem [CONTRIBUTING.md](CONTRIBUTING.md). Chúng tôi hoan nghênh các pull request!

**Bạn muốn đóng góp cùng trợ lý AI?** Trong [CONTRIBUTING.md](CONTRIBUTING.md#contributing-with-an-ai-assistant), bạn có thể chọn cách đóng góp (báo lỗi, thử trên máy của bạn, sửa lỗi nhỏ, thêm tính năng) và lấy mẫu yêu cầu soạn sẵn cho từng cách. [AGENTS.md](AGENTS.md) cung cấp hướng dẫn cho mọi trợ lý lập trình AI khi làm việc với kho mã này.

## Sử dụng có trách nhiệm

reel-lens được tạo ra để hiểu video. Đừng dùng công cụ này để sưu tập hoặc phân phối lại video. Chỉ sử dụng nội dung bạn có quyền truy cập, tôn trọng quyền của người sáng tạo và điều khoản của các trang bạn dùng, đồng thời không chia sẻ nội dung đã tải xuống. Bạn chịu trách nhiệm về cách sử dụng công cụ.

## Giấy phép

[MIT](LICENSE) áp dụng cho chính reel-lens. Các gói mà nó cài đặt và các mô hình mà nó tải xuống có giấy phép riêng, trong đó có: yt-dlp: Unlicense; mutagen, đi kèm yt-dlp: GPL-2.0-or-later; faster-whisper, CTranslate2, onnxruntime và MCP SDK: MIT; NumPy: BSD và các giấy phép khác; Pillow: MIT-CMU; PyAV: BSD, nhưng các gói của nó có kèm FFmpeg và các bộ mã hóa x264 và x265, vốn theo giấy phép GPL; imageio-ffmpeg: BSD, kèm một chương trình ffmpeg được biên dịch dưới dạng phần mềm GPL. Mô hình: Whisper: MIT; CED-tiny, mô hình nhận biết âm thanh: Apache-2.0, theo như các tác giả công bố.

## Ủng hộ

reel-lens miễn phí và sẽ luôn miễn phí. Nếu công cụ giúp bạn tiết kiệm thời gian, bạn có thể ủng hộ việc phát triển qua [GitHub Sponsors](https://github.com/sponsors/selim163). Tặng một sao trên GitHub cũng giúp ích.

<!-- mcp-name: io.github.selim163/reel-lens-mcp -->
