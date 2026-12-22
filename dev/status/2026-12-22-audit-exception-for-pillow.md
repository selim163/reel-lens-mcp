# 2026-12-22, audit exception for Pillow

- Job `security` leaves out one advisory, CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9, severity low, Pillow up to 13.0.0, published 2026-12-21). Without the exception every pull request fails, `main` has the same Pillow, and the release that repairs it (13.1.0) is not on PyPI yet. The maintainer decided on this one exception; every other advisory still fails the job.
- What it is: `ImageMath`'s integer divide and modulo crash the process when a crafted 32-bit TIFF holds the smallest number and the other side is -1. reel-lens never uses `ImageMath`: nothing in `src/`, `scripts/` and `extension/` names it, among the packages installed from `uv.lock` (Linux, Python 3.13) only Pillow itself does, and after `watch_file` and `frames_at` (with a crop) on a self-made clip, with yt-dlp and faster-whisper imported, neither `PIL.ImageMath` nor its C module was loaded. Users get the newest Pillow at every fresh install, with or without this exception.
- Checked: the job's own command on this `uv.lock` finds exactly this one advisory with Python 3.11 and 3.13, and with the exception none ("1 ignored").
- `tests/test_ci.py` holds the audit command word for word and the list of exceptions, and fails as soon as `uv.lock` has another Pillow or reel-lens names `ImageMath`.

Open:

- With the next Pillow in `uv.lock`: remove the option and its comment from `ci.yml` and the entry in `AUDIT_EXCEPTIONS`. A Dependabot pull request that raises Pillow stays red until that is done in it.
