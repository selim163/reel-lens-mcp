# 2026-12-30, first start on a slow line

`uvx reel-lens-mcp` downloaded about 250 MB before the first word of reel-lens. Claude Code waits 30 s for a server and Claude Desktop 60, so on a slow line the first start failed: with 30 s, 0 of 15 at 10, 25 and 50 Mbit/s.

## Changed

- `pyproject.toml`: reel-lens has no dependencies any more. What it had is the extra `full`, plus `packaging`, which faster-whisper brings anyway. `dev` contains `full`, and the new dependency group `dev` gives `uv run reel-lens-mcp` in a checkout everything, as before. `uv.lock` changes only in reel-lens's own entry.
- `launch.py`, the `reel-lens-mcp` command now, standard library only. Where all parts are installed in the versions reel-lens asks for, the server runs right there. Otherwise it answers what an app asks first (`greeting.py`, from `greeting.json`), fetches the parts, starts the real server and passes on what both say, byte for byte. A call that comes before waits for `REEL_LENS_REPLY_SECONDS` (25), then hears how far the download is.
- `parts.py` fetches: the uv that started reel-lens, with the same settings, runs `uv tool run --from "reel-lens-mcp[full]==<this version>"`. Where pip installed reel-lens (also with pipx), pip adds the parts to the same environment. One such process at a time, which goes on when the app is closed. What uv says is in `<cache>/setup/uv.log`.
- `greeting.json` holds what the real server answers to `initialize`, `server/discover` and the lists. After a change of a tool, its text or the instructions: `uv run --extra dev python scripts/make_greeting.py`. `tests/test_greeting.py` is red until then.
- `terminal.py`: `--help`, `--version` and the hint at a terminal, moved from `server.py`.
- The Claude Desktop extension pins `reel-lens-mcp[full]`, so everything there is as before, the updater too.
- `check_dist.py`, `check_fresh_install.py`, `check_mcpb.py` and `check_python_support.py` know the extra. The CI job `extension` installs `mcp` for its own client instead of the wheel, which no longer brings it.
- Tests changed because the place of the dependencies changed: `test_extension.py` and `test_release.py` (the pin, PyAV's floor), `test_lock.py` (all extras), `test_limits.py` (the list of places that start programs).

## Measured

Linux, 4 cores, uv 0.13.13 unless said, empty folders, line limited by a proxy of our own:

| | before (0.6.0) | now |
|---|---|---|
| 50 Mbit/s, connected | after 43.1 and 43.3 s | after 6.5 to 6.8 s (5 runs) |
| 25 Mbit/s | after 83.8 s (2 runs) | after 12.0 to 12.6 s (5 runs) |
| 10 Mbit/s | after 205 s (1 run) | after 29.3 to 29.8 s (6 runs) |
| 9.45 Mbit/s, about what arrives over a line of 10 (calculated) | not measured | after 31.0 to 31.3 s (5 runs) |
| 10 Mbit/s, Python 3.13 there already | not measured | 5 of 5, after 0.2 s |
| first clip answered, 50 Mbit/s | 43.5 and 43.8 s | 44.6 and 45.3 s |
| 25 Mbit/s | 84.2 s (2 runs) | 84.8 and 85.2 s |
| 10 Mbit/s | 206 s (1 run) | 206 s (1 run) |
| everything there, connected (median) | 0.53 s | 0.05 s |
| everything there, first clip answered (median of 15) | 0.70 s | 0.82 s |
| the same, more than 10 minutes later (uv asks PyPI again) | 0.89 and 1.08 s | 0.15 and 1.25 s |
| memory of all processes | 140 MB | 129 MB |

- Before that, an app of our own that gives up after 30 s was connected in 0 of 15 first starts with 0.6.0 and in 10 of 15 now (none at 10 Mbit/s). The line of that measurement let through only 9.1, 21 and 40 of the 10, 25 and 50 Mbit/s, before and after alike. The table is from the repaired one.
- The limit at 10 Mbit/s is Python itself: 35.7 MB on Linux take about 29 s. Of the rest, reel-lens has about half a second, and at 9.45 Mbit/s 1.0 to 1.3 s are missing. Only Python 3.11 would be small enough (30.8 MB), but PyAV has only an older FFmpeg for it. With as many bytes as Python has for Windows it was 19.0 s (1 run).
- Where the computer has Python 3.12 or 3.13, `uvx "--python=>=3.12,<3.14" reel-lens-mcp` is connected after 0.2 to 0.3 s at 10 Mbit/s (tried with 3.12, first clip too). Not in the guide: the signs `<` and `>` mean something else at a terminal, above all on Windows, and downloading everything first helps everybody.
- Both ways install the same 55 other packages in the same versions.
- With the real packages: no network at the first start, the line cut in the middle, a full disk, everything killed in the middle, two apps at once: each time the AI hears what is wrong, and the next call or start works. After a killed download uv begins only the unfinished files again.
- 0.6.0, then this, then back: 0 MB more each time, exit code 0. `setup chatgpt --dry-run` and `--version` need no download; `--doctor` and `--clear-cache` fetch the parts first.
- uv 0.6.17, 0.8.24, 0.10.12, 0.11.32, 0.13.13 and 0.14.0 work. Started with Python 3.14 or 3.15 it works too: for 3.15 onnxruntime has no wheels, so the parts come with 3.13. pip and pipx work.
- Hashes: uv 0.13.13 refuses a file that differs from the hash in the index, uv 0.11.32 takes it, before and now alike. `uv.lock` never applied to users of `uvx`.
- pip-audit and the SBOM of `uv.lock` still see all parts (`tests/test_light_package.py`).
- 25 faults put in by hand are all caught. The end-to-end tests fail with the code of 0.6.0, 17 of 17.
- Whole suite on Linux: newest versions without ffmpeg on PATH 5494 passed, 19 skipped; oldest versions with Python 3.11 5492 passed, 21 skipped (three of the new test files changed after that, nothing else).
- Windows programs under Wine 9 (uv 0.13.13, Python 3.13.18): 16 of the 17 end-to-end tests; for the one with pip Wine lacks a function (`CopyFile2`) that Python's `venv` needs.

## Not tested

- Windows and macOS themselves, Claude Desktop and Claude Code themselves (a client of our own with their limits was).
- A company's proxy that asks for a password, and a real package server of a company (a small one of our own was).
- Whether Dependabot follows an extra as it did the dependencies; by its documentation it reads both.

## Open

- Claude Code on Linux at 10 Mbit/s just makes the first start or just misses it; `docs/clients.md` says so.
- Whoever imports `reel_lens` in a program of their own needs `reel-lens-mcp[full]` now.
- Options typed after `uvx` don't apply to the parts (`docs/clients.md`).
- A call that comes during the download can be answered after 25 s and once more after 25 s by the server.
- "uvx keeps the version it installed first" (`newer.py`, `docs/clients.md`) is no longer so: uv 0.11.32 and 0.13.13 took a newer version once the index's answer was 10 minutes old.
- `CLAUDE.md` and `AGENTS.md` don't name the new files yet.
