# 2026-12-22, word on a newer or withdrawn version

## Why

A faulty release can be withdrawn on PyPI ("yank") in a minute, but that reached new installations only. Rehearsed with uv 0.11.32 and a toy package on a local index:

| Case, after 0.5.2 was withdrawn | What runs |
|---|---|
| `uvx pkg`, 0.5.2 installed before | 0.5.2, without a word, for good |
| `uvx --refresh pkg` or `pkg@latest` | 0.5.1 |
| `uvx pkg` on a new computer | 0.5.1 |
| `pkg==0.5.2`, as the Claude Desktop extension pins it | 0.5.2, with a warning on stderr only |
| `uvx pkg` without a network | starts from the cache |
| `pkg@latest` without a network | does not start |

So `@latest` in the start command was no way out: it would stop reel-lens on a computer without a network, own files included.

## What changed

- `newer.py` (new): `ask` reads PyPI's list of files in the background while a link is downloaded, at most every `REEL_LENS_UPDATE_HOURS` (24, 0 = never), also after a failure. `note` turns it into one sentence at the end of the answer of `watch_video` or of its error.
- Only version numbers of three plain numbers get from the answer into a report.
- The setting is in the extension's form, `server.json` and all READMEs, and the privacy section names the question. The User-Agent is `reel-lens-mcp` without the version.
- `tests/conftest.py` switches it off for all other tests.

## Not tested

- The real withdrawal of a release, since that would be public.

## Open

- Installing the new version by itself, as the extension already does for yt-dlp, is a decision for the maintainer: it would reach everyone in a day, and so would a stolen release.
- People who only open their own files are told nothing.
