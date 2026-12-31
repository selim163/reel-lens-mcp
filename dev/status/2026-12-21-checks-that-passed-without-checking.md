# 2026-12-21, checks that passed without checking

- Found by the second review of the lock check and reproduced: pip-audit skips a version PyPI doesn't have, lists it under "Skip Reason" and exits 0 with "No known vulnerabilities found" (`six==99.99.99`). A release PyPI removed because it was harmful would look like that. The audit in the CI job `security` now runs with `--strict`, which exits 1 on the same file.
- `UV_FROZEN=1` in the shell made `scripts/check_lock.py fresh` report "current" on a lock that was behind for av and yt-dlp. The script no longer passes `UV_FROZEN` or `UV_OFFLINE` to uv. With `UV_OFFLINE=1` uv answers from whatever its cache holds (with a fresh cache it still found both; with an empty one it failed). CI sets neither.
- Not tested: a version PyPI actually removed.
