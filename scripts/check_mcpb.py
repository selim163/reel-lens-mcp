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


def start(mcpb: Path, manifest: dict, version: str, wheel: Path | None) -> None:
    import anyio
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "Claude Extensions" / "reel lens Ä ü"
        folder.mkdir(parents=True)
        with zipfile.ZipFile(mcpb) as zf:
            zf.extractall(folder)
        if wheel is not None:
            use_wheel(folder, wheel, version)
        command, args, env = host_config(manifest, folder)
        executable = shutil.which(command)
        if executable is None:
            fail(f"{command!r} is not on PATH")
        params = StdioServerParameters(
            command=executable, args=args, env={**os.environ, **env}, cwd=tmp
        )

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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mcpb", type=Path)
    parser.add_argument("--wheel", type=Path, help="install this wheel instead of the PyPI release")
    parser.add_argument("--tag", help="release tag, must be v<version>")
    parser.add_argument("--no-start", action="store_true", help="only check the archive")
    args = parser.parse_args()

    version = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))["version"]
    if args.tag is not None and args.tag != f"v{version}":
        fail(f"tag {args.tag} does not match version {version} in server.json")
    manifest = check_contents(args.mcpb, version)
    print(f"check_mcpb: {args.mcpb.name} holds {len(BUNDLE_FILES)} files for {version}", file=sys.stderr)
    if args.no_start:
        return
    start(args.mcpb, manifest, version, args.wheel)
    print(f"check_mcpb: the extension starts and lists {', '.join(TOOLS + PROMPTS)}", file=sys.stderr)


if __name__ == "__main__":
    main()
