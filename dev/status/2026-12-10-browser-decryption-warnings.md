# 2026-12-10, browser decryption warnings

- When yt-dlp reports skipped browser cookies during loading, a later login error explains what happened. Only a yes or no is kept for the current download. A successful download needs no warning.

- Measured: Both browser-warning cases failed on main. The independent review checked the exact text against yt-dlp 2026.11.23 (`yt_dlp/cookies.py`, line 353).
- Not tested: Real Chromium browsers or Windows App-Bound Encryption.
- Open: The warning depends on the wording of yt-dlp's summary. The offline test pins that wording.
