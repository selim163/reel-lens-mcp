# 2026-12-30, first start on a slow line

`uvx reel-lens-mcp` downloaded about 250 MB before the first word of reel-lens. Claude Code waits 30 s for a server and Claude Desktop 60, so on a slow line the first start failed: with 30 s, 0 of 15 at 10, 25 and 50 Mbit/s.

## Changed

- `pyproject.toml`: reel-lens has no dependencies any more. What it had is the extra `full`, plus `packaging`, which faster-whisper brings anyway. `dev` contains `full`, and the new dependency group `dev` gives `uv run reel-lens-mcp` in a checkout everything, as before. `uv.lock` changes only in reel-lens's own entry.
- `launch.py`, the `reel-lens-mcp` command now, standard library only. Where all parts are installed in the versions reel-lens asks for, the server runs right there. Otherwise it answers what an app asks first (`greeting.py`, from `greeting.json`), fetches the parts, starts the real server and passes on what both say, byte for byte. A call that comes before waits for `REEL_LENS_REPLY_SECONDS` (25), then hears how far the download is.
- `parts.py` fetches: the uv that started reel-lens, with the same settings, runs `uv tool run --from "reel-lens-mcp[full]==<this version>"`. Where pip installed reel-lens (also with pipx), pip adds the parts to the same environment, and uv is not asked when pip fails or is not there, because it doesn't know what the user told pip. One such process at a time, which goes on when the app is closed. What uv says is in `<cache>/setup/uv.log`, for the user alone. With uv's cache switched off, uv keeps the parts in `<cache>/setup/uv`.
- `greeting.json` holds what the real server answers to `initialize`, `server/discover` and the lists. After a change of a tool, its text or the instructions: `uv run --extra dev python scripts/make_greeting.py`. `tests/test_greeting.py` is red until then.
- `terminal.py`: `--help`, `--version` and the hint at a terminal, moved from `server.py`.
- The Claude Desktop extension pins `reel-lens-mcp[full]`, so everything there is as before, the updater too.
- `check_dist.py`, `check_fresh_install.py`, `check_mcpb.py` and `check_python_support.py` know the extra. `check_fresh_install.py` starts the server twice: first where nothing is installed, with a small client of its own from the standard library, then with the MCP client of an environment that has all parts. The CI job `extension` installs `mcp` for its own client instead of the wheel, which no longer brings it. `check_lock.py` doesn't take reel-lens's own `full` for a package of others.
- Tests changed because the place of the dependencies changed: `test_extension.py` and `test_release.py` (the pin, PyAV's floor), `test_lock.py` (all extras), `test_limits.py` (the list of places that start programs), `test_python.py` (the check's client comes from `reel-lens-mcp[full]`), `test_clients.py` (`pip install` in the guide names no Python).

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
- uv's cache switched off, real packages, uv 0.14.0 and 0.10.12: everything is downloaded once, the second start answers a call after about 1 s. With `no-cache` in uv.toml, uv 0.6.17, 0.8.24, 0.10.12 and 0.11.32 make no exception: nothing is downloaded, and the AI hears what to do. 0.13.13 and 0.14.0 do.
- 61 faults of our own, put in by hand, are all caught, among them a missing `-P` for the process that downloads and for the server, and the four of a reviewer's that were not at first (see below). The first 17 end-to-end tests all fail with the code of 0.6.0.
- Whole suite on Linux, together with the packages that land before this: newest versions without ffmpeg on PATH 5674 passed, 20 skipped; oldest versions with Python 3.11 5672 passed, 22 skipped (one of them needs a user without all rights; run as such a user, it passes). No warning from `src/`.
- `check_fresh_install.py`, `check_dist.py`, `check_mcpb.py` (with the update of yt-dlp), `check_python_support.py`, `check_lock.py fresh` and zizmor on Linux with uv 0.14.0: all passed.
- Windows programs under Wine 9 (uv 0.13.13, Python 3.13.18): 16 of the 17 end-to-end tests; for the one with pip Wine lacks a function (`CopyFile2`) that Python's `venv` needs.

## After two reviews

- Security: pip stays with pip (before, uv silently took over, without the user's index or required hashes), the guide, the changelog and the README's privacy paragraph say who needs `[full]` and what is asked of PyPI, a test for each `-P`.
- Behaviour: uv without a cache downloaded everything again without end; during a second attempt the AI heard the error of the first; where pip may not install, the answer now says how to.
- Also: a waiting call gets the next attempt after 5 s instead of 60, `"cursor": null` is answered at once, a checkout is told `pip install -e ".[full]"`, importing `reel_lens.server` without the parts says what to install.
- Second round, security: `uv cache dir` also reads the uv.toml or pyproject.toml of the project the app was started in, which `uv tool run` doesn't. With `no-cache` there, uv 0.11.32 got the parts no more and newer ones downloaded all of them twice. It is asked outside of any project now (`--project` with the root folder). The other calls of uv are not affected: `uv tool run` and `uv --version` don't read such a file (tried with six versions, also with a broken one), and the updater works in the extension's own folder. The test with `no-cache` in a file asks uv itself whether it makes an exception and expects what follows from that.
- Also from that round: a key in the path of an index's address no longer reaches the app's log or the AI in the warnings of pip, which name the path alone.
- Second round, behaviour: whoever installed `[full]` by hand, as the answer asks, while the app was open got the same answer again, because pip refuses there even when nothing is left to do. Now the next attempt first looks whether everything is here. Where the app runs as a user who may not write to pip's folder, as often in Docker, pip downloaded 209 MB before it found that out, at each attempt anew without a cache. Now reel-lens tries to make a file there first (or in the user's own folder, which pip takes instead) and downloads nothing. With real packages, as another user: a virtual environment and a Python of the administrator (0 downloads, clear answer; after an installation by hand the next call answered in 0.7 s), a Python for everybody with a home folder (works as before).
- Where Python belongs to the system, the command in the answer has `--break-system-packages`, without which it would fail too. `--clear-cache` names `<cache>/setup/uv` and its size. New tests: the server ends when the app goes, also while it starts; `REEL_LENS_REPLY_SECONDS` holds before the server is there; all attempts together have one time limit.
- Left as it is: a script that writes everything at once and closes its end gets no answer to a tool call while the parts are missing; pip doesn't put the parts in a folder of their own where it may not install.

## With the setup guide of #183

- The README's privacy paragraph is a new one there. The two additions about uv and pip stand in it at the same places, in all 20 languages.
- The guide said `setup chatgpt` downloads all packages. Since `setup` needs no parts it downloads reel-lens alone, so the guide says that now. Its table of messages has the one for a failed download, and the paragraph on the first start says what holds up to version 0.6.0.
- The table sends people to a terminal for the reason, and there `reel-lens-mcp < /dev/null` ended with code 1 and without a word where the reason was not uv's own (pip not in the environment, no right to write). Without a network, the last line was uv's "No solution found" from the second try without a connection. The last line is the reason now.
- Whole suite again on Linux: newest versions 5782 passed, 20 skipped; oldest with Python 3.11 5780 passed, 22 skipped. Both reviewers looked at what was new.

## Not tested

- Windows and macOS themselves, Claude Desktop and Claude Code themselves (a client of our own with their limits was).
- A company's proxy that asks for a password, and a real package server of a company (a small one of our own was).
- Whether Dependabot follows an extra as it did the dependencies; by its documentation it reads both.

## Open

- Claude Code on Linux at 10 Mbit/s just makes the first start or just misses it; `docs/clients.md` says so.
- Whoever imports `reel_lens` in a program of their own needs `reel-lens-mcp[full]` now.
- pip without a cache downloads everything again after a failure that comes only at the end and has nothing to do with rights, such as a full disk.
- Options typed after `uvx` don't apply to the parts (`docs/clients.md`).
- A call that comes during the download can be answered after 25 s and once more after 25 s by the server.
- "uvx keeps the version it installed first" (`newer.py`, `docs/clients.md`) is no longer so: uv 0.11.32 and 0.13.13 took a newer version once the index's answer was 10 minutes old.
- `CLAUDE.md` and `AGENTS.md` don't name the new files yet.
