"""Start reel-lens with the command from docs/clients.md on a computer without a Python of its own.

    python scripts/check_fresh_install.py dist/<wheel> [--python-request <request>]

uv chooses the Python for `uvx` itself. On a computer without one, it downloads the newest Python
it knows. Since Python 3.15 came out, that broke every new installation: onnxruntime, which
faster-whisper needs, has no wheels for 3.15 yet, so `uvx reel-lens-mcp` stopped with "No solution
found" before reel-lens even started. Runners in CI always have a Python, so the other jobs never
saw this.

This script takes the command at the top of docs/clients.md, the one every app setup builds on,
and runs it the way a new user would: uv may only use Pythons it downloads itself into an empty
folder (UV_PYTHON_PREFERENCE=only-managed), with an empty cache and no uv config. `--from <wheel>`
installs this commit's code in place of the PyPI release. It lists the tools over MCP stdio and
reports which Python uv downloaded. `--python-request` replaces the Python the command asks for,
for platforms that need another one.

Needs uv on PATH, the mcp package in the Python that runs this script, and internet.
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "clients.md"
PACKAGE = "reel-lens-mcp"
TOOLS = ["frames_at", "watch_file", "watch_video"]
START_TIMEOUT_S = 900  # the first start downloads Python and about 190 MB of packages


def fail(message: str) -> None:
    sys.exit(f"check_fresh_install: {message}")


def documented_command(guide: Path = GUIDE) -> list[str]:
    """The first command block of the guide: `uvx [options] reel-lens-mcp`."""
    match = re.search(r"^```sh\n(.+?)\n```", guide.read_text(encoding="utf-8"), re.M)
    if match is None:
        fail(f"no sh block in {guide.name}")
    tokens = shlex.split(match.group(1))
    if tokens[0] != "uvx" or tokens[-1] != PACKAGE:
        fail(f"the first command in {guide.name} is {match.group(1)!r}, expected `uvx ... {PACKAGE}`")
    return tokens


def with_python(options: list[str], request: str) -> list[str]:
    """The uvx options with the Python request replaced by `request` (or added)."""
    kept = [o for o in options if not o.startswith("--python=")]
    return [f"--python={request}", *kept]


def fresh_env(home: Path) -> dict[str, str]:
    """The environment of a computer where uv has never run and no Python is installed."""
    env = {k: v for k, v in os.environ.items() if k not in ("UV_PYTHON", "UV_MANAGED_PYTHON")}
    env.update(
        UV_PYTHON_PREFERENCE="only-managed",  # the runner's own Pythons stay invisible
        UV_PYTHON_INSTALL_DIR=str(home / "python"),
        UV_CACHE_DIR=str(home / "cache"),
        UV_TOOL_DIR=str(home / "tools"),
        UV_NO_CONFIG="1",
    )
    return env


def downloaded_pythons(folder: Path) -> list[str]:
    """Pythons uv installed, without the links it adds per minor version."""
    if not folder.is_dir():
        return []
    return sorted(
        p.name for p in folder.iterdir() if re.match(r"cpython-\d+\.\d+\.\d+", p.name)
    )


def start(command: list[str], env: dict[str, str], cwd: Path) -> list[str]:
    import anyio
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    params = StdioServerParameters(command=command[0], args=command[1:], env=env, cwd=str(cwd))

    async def tools() -> list[str]:
        with anyio.fail_after(START_TIMEOUT_S):
            async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
                await session.initialize()
                return sorted(tool.name for tool in (await session.list_tools()).tools)

    return anyio.run(tools)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("wheel", type=Path, help="the wheel to install in place of the PyPI release")
    parser.add_argument("--python-request", help="ask uv for this Python instead of the documented one")
    args = parser.parse_args()

    tokens = documented_command()
    options = tokens[1:-1]
    if args.python_request:
        options = with_python(options, args.python_request)
    uvx = shutil.which("uvx")
    if uvx is None:
        fail("uvx is not on PATH")
    wheel = args.wheel.resolve()
    if not wheel.is_file():
        fail(f"{wheel} does not exist")
    shown = shlex.join(["uvx", *options, PACKAGE])
    print(f"check_fresh_install: {shown} (with --from {wheel.name})", file=sys.stderr)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        home = Path(tmp)
        command = [uvx, *options, "--from", str(wheel), PACKAGE]
        try:
            names = start(command, fresh_env(home), home)
        except Exception as exc:  # uv's own message is in the log above
            fail(f"`{shown}` did not start on a computer without Python: {exc!r}")
        pythons = downloaded_pythons(home / "python")
    print(f"check_fresh_install: uv downloaded {', '.join(pythons) or 'no Python'}", file=sys.stderr)
    if names != TOOLS:
        fail(f"the server lists {names}, expected {TOOLS}")
    requested = next((o.split("=", 1)[1] for o in options if o.startswith("--python=")), None)
    if requested and re.fullmatch(r"\d+\.\d+", requested):
        wrong = [p for p in pythons if not p.startswith(f"cpython-{requested}.")]
        if wrong or not pythons:
            fail(f"asked for Python {requested}, uv downloaded {pythons}")
    print(f"check_fresh_install: started and lists {', '.join(TOOLS)}", file=sys.stderr)


if __name__ == "__main__":
    main()
