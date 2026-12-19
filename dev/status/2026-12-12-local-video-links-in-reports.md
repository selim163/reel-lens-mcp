# 2026-12-12, local video links in reports

- When a video link resolves to a file with no recognized video suffix, `server.py` uses the absolute link in the report. The regression passes that path from `watch_file` to `frames_at` and checks that opening the target directly still requires a supported suffix.

- Measured: Two link cases failed on main. Always reporting the link also failed the new supported-target case. The full server file passed on Windows with 231 passed and 13 skipped, including the network-path guard and reuse in `frames_at`.
- Not tested: Windows shortcuts or real Windows symlinks on a machine without link privileges. The Windows run used the `Path.resolve` stand-in when link creation was refused.
- Open: A link can be moved or replaced between calls.
