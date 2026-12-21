# 2026-12-09, long download errors

- The download and browser error formatters reserve space for advice within the existing 2,000-character tool limit. They still use the full message to decide which advice applies.

- Measured: Four of the original five checks failed on main in the independent review. Size, speed and time-limit messages outside the helper were at most 242 characters. The 0.5.1 unsupported-format message was 366 characters and the network-path refusal with a long path was 630, both below 2,000. The new tests caught hiding the home folder after cutting and dropping the advice-only guard.
- Not tested: Live website failures.
- Open: Error recognition depends on yt-dlp's wording.
