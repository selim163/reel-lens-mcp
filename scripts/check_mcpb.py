"""Check the built Claude Desktop extension and start it the way Claude Desktop does.

    python scripts/check_mcpb.py dist-mcpb/reel-lens.mcpb [--wheel dist/<wheel>] [--tag v0.4.0]

First, offline: the archive holds exactly the files that scripts/build_mcpb.py packs, byte for
byte the same as in the repository, and its manifest and pyproject carry the version from
server.json (and the tag, if given). Then it unpacks the archive into a folder whose name has
spaces and umlauts, fills in ${__dirname} and the default settings as an MCPB host does, runs the
manifest's command (`uv run ...`) from another folder and lists tools and prompts over MCP stdio.

With --wheel, the unpacked copy installs that wheel instead of the PyPI release it pins, so the
start tests this commit's code before it is on PyPI. Needs uv on PATH and the mcp package (use
the Python of an environment with the wheel installed), and internet for the dependencies.

With --like-macos-app, it starts the extension the way a Mac app started from the Dock or Finder
would: such an app doesn't read the shell profile and gets launchd's default PATH (APP_PATH), and
Claude Desktop was reported to look for commands only there and in Homebrew's folders (APP_SEARCH;
not confirmed for extensions). So uv must be in one of those folders, which `brew install uv`
does but uv's own installer (~/.local/bin) doesn't, the server gets only APP_PATH, and it starts
in the root folder, which is read-only on macOS. This shows whether the start works in that
assumed environment, not how the real app behaves.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from build_mcpb import BUNDLE_FILES  # scripts/ is on sys.path when this script runs

ROOT = Path(__file__).resolve().parents[1]

TOOLS = ["frames_at", "watch_file", "watch_video"]
PROMPTS = ["bug_report"]
PLACEHOLDER = re.compile(r"\$\{([^}]+)\}")
START_TIMEOUT_S = 900  # the first start installs every dependency
# launchd's PATH for apps started from the Dock or Finder, and where a Mac app is assumed to look
# for commands: that PATH plus Homebrew's folders on Intel and on Apple silicon.
APP_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
APP_SEARCH = [*APP_PATH.split(":"), "/usr/local/bin", "/opt/homebrew/bin"]
# Where the archive is unpacked, below a temporary folder: Claude Desktop's folders have spaces
# ("Application Support", "Claude Extensions"), and user names often have letters beyond ASCII.
UNPACK_FOLDER = Path("Claude Extensions") / "reel lens Ä ü"


def fail(message: str) -> None:
    sys.exit(f"check_mcpb: {message}")


def check_contents(mcpb: Path, version: str, root: Path = ROOT) -> dict:
    """The archive holds exactly the bundle files, unchanged, for this version."""
    with zipfile.ZipFile(mcpb) as zf:
        names = sorted(zf.namelist())
        if names != sorted(BUNDLE_FILES):
            fail(f"archive holds {names}, expected {sorted(BUNDLE_FILES)}")
        for name, source in BUNDLE_FILES.items():
            if zf.read(name) != (root / source).read_bytes():
                fail(f"{name} in the archive differs from {source}")
        manifest = json.loads(zf.read("manifest.json"))
        pyproject = zf.read("pyproject.toml").decode("utf-8")
    if manifest["version"] != version:
        fail(f"manifest.json says {manifest['version']}, server.json says {version}")
    if f'"reel-lens-mcp=={version}"' not in pyproject:
        fail(f"pyproject.toml does not pin reel-lens-mcp=={version}")
    return manifest


def substitute(value: str, variables: dict[str, str]) -> str:
    def replace(match: re.Match) -> str:
        if match.group(1) not in variables:
            fail(f"{match.group(0)} has no value; give the setting a default in manifest.json")
        return variables[match.group(1)]

    return PLACEHOLDER.sub(replace, value)


def host_config(manifest: dict, dirname: Path) -> tuple[str, list[str], dict[str, str]]:
    """Command, arguments and environment as an MCPB host builds them from mcp_config.

    Like @anthropic-ai/mcpb's getMcpConfigForManifest: ${__dirname} is the unpacked folder,
    ${user_config.<key>} the user's value or the default; booleans become "true"/"false".
    """
    variables = {"__dirname": str(dirname), "/": os.sep, "pathSeparator": os.sep}
    for key, option in manifest.get("user_config", {}).items():
        default = option.get("default")
        if isinstance(default, bool):
            default = "true" if default else "false"
        elif isinstance(default, float) and default.is_integer():
            default = int(default)  # JavaScript writes 24.0 as "24"
        if default is not None:
            variables[f"user_config.{key}"] = str(default)
    config = manifest["server"]["mcp_config"]
    args = [substitute(arg, variables) for arg in config.get("args", [])]
    env = {name: substitute(value, variables) for name, value in config.get("env", {}).items()}
    return substitute(config["command"], variables), args, env


def use_wheel(folder: Path, wheel: Path, version: str) -> None:
    pyproject = folder / "pyproject.toml"
    text = pyproject.read_text(encoding="utf-8")
    pin = f'"reel-lens-mcp=={version}"'
    pyproject.write_text(text.replace(pin, f'"reel-lens-mcp @ {wheel.resolve().as_uri()}"'), encoding="utf-8")


def launch(
    command: str, env: dict[str, str], folder: Path, like_app: bool, search: list[str] = APP_SEARCH
) -> tuple[str, dict[str, str], str]:
    """Executable, server environment and working folder for the start.

    In a shell, the command comes from PATH and the server starts in `folder`. Like a Mac app, the
    command comes only from `search`, the server gets APP_PATH and starts in the root folder."""
    if not like_app:
        executable = shutil.which(command)
        if executable is None:
            fail(f"{command!r} is not on PATH")
        return executable, env, str(folder)
    executable = shutil.which(command, path=os.pathsep.join(search))
    if executable is None:
        fail(
            f"{command!r} is in none of {', '.join(search)}, where a Mac app is assumed to look; "
            "apps started from the Dock don't read the shell profile, so uv's own installer "
            "(~/.local/bin) isn't enough. Install it with `brew install uv` or link it into /usr/local/bin"
        )
    return executable, {**env, "PATH": APP_PATH}, os.path.abspath(os.sep)


def start(mcpb: Path, manifest: dict, version: str, wheel: Path | None, like_app: bool = False) -> None:
    import anyio
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / UNPACK_FOLDER
        folder.mkdir(parents=True)
        with zipfile.ZipFile(mcpb) as zf:
            zf.extractall(folder)
        if wheel is not None:
            use_wheel(folder, wheel, version)
        command, args, env = host_config(manifest, folder)
        executable, server_env, cwd = launch(command, {**os.environ, **env}, Path(tmp), like_app)
        print(f"check_mcpb: starting {executable} in {cwd}", file=sys.stderr)
        params = StdioServerParameters(command=executable, args=args, env=server_env, cwd=cwd)

        async def session_info() -> tuple[list[str], list[str], int]:
            with anyio.fail_after(START_TIMEOUT_S):
                async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
                    init = await session.initialize()
                    tools = sorted(t.name for t in (await session.list_tools()).tools)
                    prompts = sorted(p.name for p in (await session.list_prompts()).prompts)
                    return tools, prompts, len(init.server_info.icons or [])

        tools, prompts, icons = anyio.run(session_info)
    if tools != TOOLS:
        fail(f"the extension lists tools {tools}, expected {TOOLS}")
    if prompts != PROMPTS:
        fail(f"the extension lists prompts {prompts}, expected {PROMPTS}")
    if not icons:
        fail("the server sent no icons in serverInfo")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mcpb", type=Path)
    parser.add_argument("--wheel", type=Path, help="install this wheel instead of the PyPI release")
    parser.add_argument("--tag", help="release tag, must be v<version>")
    parser.add_argument("--no-start", action="store_true", help="only check the archive")
    parser.add_argument(
        "--like-macos-app", action="store_true",
        help="find uv and start the server as a Mac app from the Dock would (see above)",
    )
    args = parser.parse_args(argv)

    version = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))["version"]
    if args.tag is not None and args.tag != f"v{version}":
        fail(f"tag {args.tag} does not match version {version} in server.json")
    manifest = check_contents(args.mcpb, version)
    print(f"check_mcpb: {args.mcpb.name} holds {len(BUNDLE_FILES)} files for {version}", file=sys.stderr)
    if args.no_start:
        return
    start(args.mcpb, manifest, version, args.wheel, like_app=args.like_macos_app)
    print(f"check_mcpb: the extension starts and lists {', '.join(TOOLS + PROMPTS)}", file=sys.stderr)


if __name__ == "__main__":
    main()
