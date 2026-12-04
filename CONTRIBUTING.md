# Contributing

Thanks for helping! Bug reports, fixes for sites that broke, speed-ups and new ideas are all welcome.

## Setup

```bash
git clone https://github.com/<you>/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

To try your local copy in Claude Code:

```bash
claude mcp add reel-lens-dev -- uv --directory /path/to/reel-lens-mcp run reel-lens-mcp
```

## Ground rules

- **stdout is the MCP channel.** Never `print()` to stdout in `src/`; log to stderr. Two tests guard this.
- **Expected failures raise `ToolError`** with a message that tells the model (and the user) what to do next.
- **Every fix comes with a test** that fails without it. Don't weaken existing tests to make CI green.
- **Tests stay offline.** Generate media in the test (see `tests/conftest.py`). Never commit third-party videos, links to other people's content as fixtures, cookies or tokens.
- Keep dependencies few. A new one needs a clear reason in the pull request.
- reel-lens is for understanding videos. Features aimed at bulk downloading, archiving or circumventing logins or paywalls won't be merged.

## Pull requests

1. Fork, create a branch, make your change.
2. `uv run --extra dev pytest -q` must pass.
3. Describe what changed and how you tested it, ideally with the site and a short example of the output.

CI runs the tests on Linux and Windows and a real Whisper transcription.
