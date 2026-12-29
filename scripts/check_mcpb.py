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

Then it checks the yt-dlp update the extension does by itself (reel_lens.updater) with the real uv
and PyPI: it takes the unpacked copy back to the yt-dlp release before the newest, runs the update
check the launcher would start in the background, and starts the extension again, which must
switch to the newest yt-dlp from uv's cache and leave uv.lock and the environment in step.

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
import subprocess
import sys
import math
import tempfile
import time
import tomllib
import zipfile
from datetime import datetime
from pathlib import Path

from build_mcpb import BUNDLE_FILES  # scripts/ is on sys.path when this script runs

ROOT = Path(__file__).resolve().parents[1]

TOOLS = ["frames_at", "watch_file", "watch_video"]
PROMPTS = ["bug_report"]
PLACEHOLDER = re.compile(r"\$\{([^}]+)\}")
START_TIMEOUT_S = 900  # the first start installs every dependency
MIN_AGE_S = 24 * 3600  # reel_lens.updater.MIN_AGE_S; tests/test_check_mcpb.py keeps them equal
WATCH_FLAG = "--until-stdin-closes"  # reel_lens.updater.WATCH_FLAG, kept equal the same way
# launchd's PATH for apps started from the Dock or Finder, and where a Mac app is assumed to look
# for commands: that PATH plus Homebrew's folders on Intel and on Apple silicon.
APP_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
APP_SEARCH = [*APP_PATH.split(":"), "/usr/local/bin", "/opt/homebrew/bin"]
# Where the archive is unpacked, below a temporary folder: Claude Desktop's folders have spaces
# ("Application Support", "Claude Extensions"), and user names often have letters beyond ASCII.
UNPACK_FOLDER = Path("Claude Extensions") / "reel lens Ä ü"

# Run in the extension's environment: do the two processes of its own start there? Without the one that reads media files
# (reel_lens/reader.py) the server reads them itself, without the limits, and says so only in its log. Without the one that
# downloads (reel_lens/loader.py) no link opens at all.
READS = """
import contextlib, sys
from reel_lens import helper, loader, reader
from reel_lens.config import Settings
with contextlib.suppress(Exception):
    reader.probe("missing.mp4")
if not helper._begun:
    sys.exit("the process that reads media files does not start here")
loader.try_out(Settings.from_env(), 60)
"""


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
    from mcp.client.stdio import StdioServerParameters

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
        check_listing(*session_info(params, Path(tmp) / "first-start.log"))
        said = uv_call(executable, ["run", "--directory", str(folder), "python", "-P", "-c", READS], server_env).stderr
        if "[reel-lens] WARNING" in said:  # from limits.py
            fail(f"a limit is missing here: {said.strip()[-500:]}")
        newest_age = age_of_newest(folder)
        older, _newest = take_back_yt_dlp(executable, folder, server_env)
        if not run_update_check(executable, folder, server_env, older, newest_age):
            return
        log = Path(tmp) / "second-start.log"
        check_listing(*session_info(params, log))
        check_updated(executable, folder, server_env, older, log.read_text(encoding="utf-8", errors="replace"))


def session_info(params, errlog: Path) -> tuple[list[str], list[str], int]:
    """Start the server, list its tools and prompts, count its icons; its stderr goes to errlog."""
    import anyio
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client

    async def run() -> tuple[list[str], list[str], int]:
        with anyio.fail_after(START_TIMEOUT_S), open(errlog, "w", encoding="utf-8") as err:
            async with stdio_client(params, errlog=err) as (read, write), ClientSession(read, write) as session:
                init = await session.initialize()
                tools = sorted(t.name for t in (await session.list_tools()).tools)
                prompts = sorted(p.name for p in (await session.list_prompts()).prompts)
                return tools, prompts, len(init.server_info.icons or [])

    try:
        return anyio.run(run)
    finally:
        sys.stderr.write(errlog.read_text(encoding="utf-8", errors="replace") if errlog.exists() else "")


def check_listing(tools: list[str], prompts: list[str], icons: int) -> None:
    if tools != TOOLS:
        fail(f"the extension lists tools {tools}, expected {TOOLS}")
    if prompts != PROMPTS:
        fail(f"the extension lists prompts {prompts}, expected {PROMPTS}")
    if not icons:
        fail("the server sent no icons in serverInfo")


def uv_call(uv: str, args: list[str], env: dict[str, str], stdin: int = subprocess.DEVNULL) -> subprocess.CompletedProcess:
    done = subprocess.run(
        [uv, *args], env=env, stdin=stdin, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=START_TIMEOUT_S, check=False,
    )
    if done.returncode != 0:
        fail(f"`uv {' '.join(args[:2])}` failed (exit {done.returncode}): {done.stderr.strip()[-500:]}")
    return done


def locked(folder: Path, name: str = "yt-dlp") -> str:
    packages = tomllib.loads((folder / "uv.lock").read_text(encoding="utf-8"))["package"]
    return next(p["version"] for p in packages if p["name"] == name)


def take_back_yt_dlp(uv: str, folder: Path, env: dict[str, str]) -> tuple[str, str]:
    """Lock and install the yt-dlp release before the newest, as an install from some time ago has."""
    newest = locked(folder)
    uv_call(uv, ["lock", "--directory", str(folder), "--upgrade-package", f"yt-dlp<{newest}"], env)
    uv_call(uv, ["sync", "--locked", "--directory", str(folder)], env)
    older = locked(folder)
    if older == newest:
        fail(f"could not go back from yt-dlp {newest}")
    print(f"check_mcpb: went back to yt-dlp {older} (newest {newest})", file=sys.stderr)
    return older, newest


def age_of_newest(folder: Path, now: float | None = None) -> float:
    """Seconds since the youngest file of yt-dlp and yt-dlp-ejs in uv.lock was uploaded (infinite
    when the index gives no upload times)."""
    stamps = []
    for package in tomllib.loads((folder / "uv.lock").read_text(encoding="utf-8"))["package"]:
        if package["name"] in ("yt-dlp", "yt-dlp-ejs"):
            for dist in [package.get("sdist") or {}, *package.get("wheels", [])]:
                if dist.get("upload-time"):
                    stamps.append(datetime.fromisoformat(dist["upload-time"].replace("Z", "+00:00")).timestamp())
    return (time.time() if now is None else now) - max(stamps) if stamps else math.inf


def run_update_check(uv: str, folder: Path, env: dict[str, str], older: str, newest_age: float = math.inf) -> bool:
    """The check the launcher starts in the background, run now and waited for. True when it
    prepared the newest yt-dlp; False when that is under a day old and the check rightly waits.
    Started as the server starts it: it stops when its stdin closes, and here that is a pipe kept
    open until the check is done, so a check that took an open pipe for a closed one fails."""
    read_end, write_end = os.pipe()
    try:
        done = uv_call(
            uv, ["run", "--locked", "--directory", str(folder), "python", "-I", "-m", "reel_lens.updater", "check", str(folder), WATCH_FLAG],
            env, stdin=read_end,
        )
    finally:
        os.close(read_end)
        os.close(write_end)
    sys.stderr.write(done.stderr)
    if done.stdout:
        fail(f"the update check wrote to stdout: {done.stdout[:200]!r}")
    if "update check stopped" in done.stderr:
        fail("the update check stopped although its stdin was still open")
    if locked(folder) != older:
        fail("the update check changed uv.lock; only the next start may")
    if newest_age < MIN_AGE_S:
        if "update check: waiting (" not in done.stderr or (folder / ".update" / "next.lock").exists():
            fail(f"the newest yt-dlp is {newest_age / 3600:.0f} h old, but the check did not wait")
        print(f"check_mcpb: the newest yt-dlp is {newest_age / 3600:.0f} h old, so the check waits; the switch is checked once it is a day old", file=sys.stderr)
        return False
    if f"update check: ready (yt-dlp {older} -> " not in done.stderr:
        fail("the update check did not prepare a newer yt-dlp")
    return True


def check_updated(uv: str, folder: Path, env: dict[str, str], older: str, server_log: str) -> None:
    """The second start took the prepared update: newer yt-dlp, lock and environment in step."""
    now = locked(folder)
    if now == older or f"updated yt-dlp {older} -> {now}" not in server_log:
        fail(f"the second start did not switch from yt-dlp {older} (uv.lock has {now})")
    uv_call(uv, ["sync", "--locked", "--offline", "--check", "--directory", str(folder)], env)
    left = sorted(p.name for p in (folder / ".update").iterdir() if p.name in ("next.lock", "previous.lock") or p.name.startswith("work-"))
    if left:
        fail(f"the update left {left} behind")
    print(f"check_mcpb: the extension switched from yt-dlp {older} to {now} at its second start", file=sys.stderr)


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
