# 2026-12-22, oldest versions of urllib3 and brotli

- `urllib3>=2.8.1` and `brotli>=1.2` in `pyproject.toml`. Both come with `yt-dlp[default]`, which accepts older ones. `uv.lock` had urllib3 2.8.0 and brotli 1.2.1.
- urllib3 2.8.1 (2026-12-15) fixed CVE-2026-141413: gzip answers in several parts could come out with parts twice and take more and more memory. yt-dlp loads videos with it. Measured on Linux: a video file packed into 20 parts arrives whole, with 76 MB of memory for the whole process.
- From brotli 1.2 on, urllib3 unpacks it in small steps, as it does gzip. Measured: a packed video far above `REEL_LENS_MAX_FILESIZE_MB` is refused at 72 MB.
- Two tests in `test_download_budget.py`: gzip in several parts (red with urllib3 2.8.0), and the size limit with brotli (red with brotli 1.1.0).
- Checked: `scripts/check_python_support.py` finds the same as before for every Python and system. With the oldest allowed versions of everything else both still install. The Claude Desktop extension gets them in a new installation, and an extension that holds older ones gets them with the update to 0.5.3, because its version of reel-lens asks for them.
