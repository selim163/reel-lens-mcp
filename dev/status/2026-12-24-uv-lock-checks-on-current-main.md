# 2026-12-24, the checks of uv.lock on current main

- What: the change of 2026-12-15 (uv.lock where Dependabot can't update it) and that of 2026-12-21 (checks that passed without checking), brought to today's main. Dependabot's update runs for uv still ended red on 2026-12-22 and 2026-12-23.
- The audit keeps the exception for CVE-2026-137940 (note of 2026-12-22): it leaves out the one advisory for both lists of versions, now with `--strict`. Without it the audit is red, because no Pillow after 13.0.0 is out.
- `uv.lock` was brought up to date with `python scripts/check_lock.py fresh --update` (uv 0.13.13): 19 packages, among them yt-dlp 2026.11.23 to 2026.12.12, ctranslate2 4.9.3, sse-starlette 3.7.1 to 4.0.1 and the three packages Dependabot proposed on 2026-12-23. Each release was at least seven days old; yt-dlp and yt-dlp-ejs are exempt from that rule.
- Checked: `fresh` calls the lock current, `uv lock --check` passes, pip-audit finds nothing in either list, zizmor nothing in the workflows.
- Not tested: the new job `lock` on GitHub (its command ran here), Windows and macOS with the new versions.
