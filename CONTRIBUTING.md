# Contributing

Thanks for helping! Bug reports, fixes for sites that broke, test results from your computer, speed-ups and new ideas are all welcome. You can contribute on your own or together with an AI assistant; both are fine, and this guide covers both.

Everyone who takes part follows the [Code of Conduct](CODE_OF_CONDUCT.md). It also says how to report a violation privately.

## Choose how you want to help

| Way | Good for | Your time | Needs code? |
|---|---|---|---|
| **A. Report a problem** | Something fails or a site stopped working | ~10 min | No |
| **B. Test on your computer** | macOS, Linux, a GPU, sites we haven't tested | ~20 min | No |
| **C. Small fix** | A broken site, a wrong message, a docs error | ~30–60 min | Yes, a few lines |
| **D. New feature or bigger change** | New tool or parameter, new behaviour | hours | Yes, discuss first |

For D, please open an issue first and wait until a maintainer agrees on the plan, so that nobody builds something that can't be merged.

## Setup

Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/) first.
Run `uv --version` in the terminal you will use for the project. If the command is
missing after installation, open a new terminal and try again.

```bash
git clone https://github.com/<you>/reel-lens-mcp
cd reel-lens-mcp
uv sync
uv run --extra dev pytest -q
```

If your terminal or editor imposes a timeout, allow at least five minutes for the
full suite and more on slower machines. The first run may also need time to install
the development dependencies.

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
- User-facing changes update `README.md` and all its translations (`README.*.md`) together; `tests/test_docs.py` checks that they still match. An English sentence in a translation is better than a wrong translation.

## Contributing with an AI assistant

### 1. Prepare your assistant

[AGENTS.md](AGENTS.md) tells an AI everything it needs: what each file does, the commands, the hard rules and the problems that are already solved.

- **Coding agents** (Claude Code, Codex, Cursor, Copilot agent mode, Gemini CLI, …): open the repository folder; most of them read `AGENTS.md` by themselves. If yours doesn't, start with: *"Read AGENTS.md and follow it."*
- **Chat assistants** (claude.ai, ChatGPT, …): paste `AGENTS.md` into the chat first, then the prompt below.

### 2. Use the prompt for your way

Copy the prompt, replace the part in `<angle brackets>`, and paste it.

<details>
<summary><b>A. Report a problem</b></summary>

```text
I want to report a problem with reel-lens-mcp (https://github.com/selim163/reel-lens-mcp).
Help me write a short, precise GitHub issue.
Ask me one question at a time for: what I asked my AI client, which tool ran (watch_video,
watch_file or frames_at), the exact error text, my operating system, how I installed
reel-lens, and whether the link works with plain yt-dlp (`uvx yt-dlp --simulate <link>`).
Never include cookies, tokens, passwords or private links. If the video is not public,
describe it instead of linking it.
Output: a title and a Markdown body with the sections What happened, Steps,
Expected, Environment, Logs.
```

</details>

<details>
<summary><b>B. Test on your computer</b></summary>

```text
Help me test reel-lens-mcp on my computer and report the results. Read AGENTS.md first.
1. Run `uv sync` and `uv run --extra dev pytest -q`. Show me the summary line and any
   failure in full.
2. Help me add the server to my MCP client as README.md describes, then call watch_file on
   a short video I recorded myself.
3. If I want, call watch_video on public links I pick. For each, note the site, the video
   length, how long the call took and whether the transcript makes sense.
4. Write the results as a GitHub issue: operating system, Python version, GPU yes/no,
   MCP client, and a table "check | PASS/FAIL | evidence".
Never paste cookies, tokens or private links.
```

</details>

<details>
<summary><b>C. Small fix</b></summary>

```text
You are helping me contribute a small fix to reel-lens-mcp. Read AGENTS.md and follow it strictly.
Task: <describe the bug or change in one to three sentences>
Work in these steps and wait for my OK after step 1:
1. Explain in three sentences what is wrong and which files you will change (three at most).
2. Write a test that shows the problem and run it; it must fail.
3. Make the smallest fix, run `uv run --extra dev pytest -q` and show me the summary line.
4. Show me the full diff and a pull request description following
   .github/pull_request_template.md.
Don't change unrelated code, don't weaken tests, don't add dependencies.
```

</details>

<details>
<summary><b>D. New feature (plan first)</b></summary>

```text
I want to propose a feature for reel-lens-mcp: <your idea>
Read AGENTS.md first. Don't write code yet.
1. Check whether the idea conflicts with the hard rules (bulk downloads, archiving and
   getting around logins are out of scope).
2. Draft a GitHub issue of at most 300 words: the problem, the proposed tool or parameter
   change, affected files, tests, Windows risks, new dependencies (with license and an
   alternative) and how README.md and its translations would change.
After a maintainer agrees in the issue, I will ask you to build it step by step with the
"small fix" workflow.
```

</details>

### 3. Work efficiently

- **One task per chat.** Start a fresh conversation for each task; long chats get slow, expensive and confused.
- **Point to the files.** Name the file from the map in AGENTS.md instead of letting the AI read the whole repository.
- **Pick the model by risk.** A small, fast model is enough for A, B and docs. For changes in `download.py`, `models.py`, `transcribe.py`, `report.py` or anything security-related, use the strongest model you have.
- **Plan before code** for anything bigger than a few lines, and let the assistant run the tests itself instead of guessing.
- **Keep pull requests small.** One fix or feature per pull request is reviewed and merged much faster.

### 4. Your responsibility

You are the author of what you submit. Read the whole diff before you open a pull request and make sure the tests ran on your computer. Please don't post unchecked AI text in issues or reviews.

## Pull requests

1. Fork, create a branch, make your change.
2. `uv run --extra dev pytest -q` must pass.
3. Fill in the pull request template: what changed and how you tested it (ideally with the site and a short example of the output).
4. If users notice the change, its line for the changelog as a file in `changelog.d/` (the README there says how) is welcome; a maintainer adds one otherwise.
5. A note in `dev/status/` (how to write one: the Status section of `CLAUDE.md`) is welcome for measurements or open points worth keeping, but not required; a maintainer adds one when needed. Never edit someone else's note.

CI runs the test suite on Linux, Windows and macOS with Python 3.11–3.14 (Intel Macs through 3.13), and a real Whisper transcription on Linux. A nightly workflow tests the newest dependency versions. `main` only changes through pull requests with green CI.
