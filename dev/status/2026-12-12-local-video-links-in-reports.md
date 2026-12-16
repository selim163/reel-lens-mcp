# 2026-12-12, local video links in reports

- When a video link resolves to a file with no recognized video suffix, `server.py` uses the absolute link in the report. The regression passes that path from `watch_file` to `frames_at` and checks that opening the target directly still requires a supported suffix.
