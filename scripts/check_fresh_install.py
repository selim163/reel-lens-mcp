"""Start reel-lens with the command from docs/clients.md on a computer without a Python of its own.

    python scripts/check_fresh_install.py dist/<wheel> [--python-request <request>] [--may-build <pkg>]
        [--expect-python <platform>]

uv chooses the Python for `uvx` itself. On a computer without one, it downloads the newest Python
it knows. Since Python 3.15 came out, that broke every new installation: onnxruntime, which
faster-whisper needs, has no wheels for 3.15 yet, so `uvx reel-lens-mcp` stopped with "No solution
found" before reel-lens even started. Runners in CI always have a Python, so the other jobs never
saw this.

This script takes the command at the top of docs/clients.md, the one every app setup builds on,
and runs it the way a new user would: uv may only use Pythons it downloads itself into an empty
folder (UV_PYTHON_PREFERENCE=only-managed), with an empty cache and no uv config, and without
building any package from source (UV_NO_BUILD=1), because most users have no compiler; CI runners
do, so a build there would hide what users get. `--from <wheel>`
installs this commit's code in place of the PyPI release. First it starts the server as an app does
(first_start): reel-lens must answer at once, while it downloads the packages it needs, and says how
long both took. Then, in an environment with all these packages, it loads the native
libraries (PyAV, CTranslate2, onnxruntime) and writes a two-second clip, starts the server again,
lists the tools and calls `watch_file` (without transcript) and `frames_at` on the clip over MCP
stdio, with the MCP client of that same environment, so the Python that runs this script needs
nothing but the standard library: on Intel Macs, installing mcp there built cryptography a second
time (about 160 s). It fails when the server's log says that it had to read the clip itself or can't
limit the memory of a program (limits.py): the tools work without that too, so nobody would notice.
It reports which Python uv downloaded. `--python-request` replaces the Python the command
asks for, for platforms that need another one. `--may-build <package>` allows building that
package from source (and no other), for platforms where no wheels exist (Intel Macs:
cryptography); the output then shows what was built. `--expect-python <platform>` fails unless
every Python uv downloaded is a build for that platform, such as `windows-aarch64`: on Windows on
ARM an x64 Python runs under emulation too, so the check would pass without testing ARM64.
Transcription is left out: it would download a Whisper model in every job (the CI jobs `whisper`
and `whisper-windows` cover it).

Needs uv on PATH and internet.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "clients.md"
PACKAGE = "reel-lens-mcp"
TOOLS = ["frames_at", "watch_file", "watch_video"]
SETTING_UP = "make the same call again"  # what reel_lens.launch says to a call while the parts are not there
START_TIMEOUT_S = 900  # the first start downloads Python and about 190 MB of packages
# Runs with the Python of the installed environment: loads the native libraries and writes a
# silent two-second clip, red then blue, to the path in argv[1].
PREPARE = """
import sys
import av, ctranslate2, faster_whisper, onnxruntime
from PIL import Image
with av.open(sys.argv[1], mode="w") as out:
    stream = out.add_stream("mpeg4", rate=10)
    stream.width, stream.height = 64, 64
    stream.pix_fmt = "yuv420p"
    for i in range(20):
        color = (220, 30, 30) if i < 10 else (30, 30, 220)
        for packet in stream.encode(av.VideoFrame.from_image(Image.new("RGB", (64, 64), color))):
            out.mux(packet)
    for packet in stream.encode():
        out.mux(packet)
print(
    f"av {av.__version__}, ctranslate2 {ctranslate2.__version__}, "
    f"onnxruntime {onnxruntime.__version__}, faster-whisper {faster_whisper.__version__}",
    file=sys.stderr,
)
"""

# Runs with the Python of the installed environment as well: reads the server command, its
# environment and the tool calls as JSON on stdin, talks to the server over MCP stdio and prints
# the tool names and, per call, the number of images or the error text as one JSON line.
CLIENT = """
import json, sys
import anyio
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

job = json.load(sys.stdin)
params = StdioServerParameters(command=job["command"][0], args=job["command"][1:], env=job["env"], cwd=job["cwd"])

async def run():
    with anyio.fail_after(job["timeout"]), open(job["log"], "w", encoding="utf-8") as log:
        async with stdio_client(params, errlog=log) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            names = sorted(tool.name for tool in (await session.list_tools()).tools)
            images = {}
            for name, arguments in job["calls"].items():
                result = await session.call_tool(name, arguments)
                if result.is_error:
                    images[name] = " ".join(getattr(c, "text", c.type) for c in result.content)
                else:
                    images[name] = sum(1 for c in result.content if c.type == "image")
            return names, images

names, images = anyio.run(run)
print(json.dumps({"names": names, "images": images}))
"""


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


def fresh_env(home: Path, may_build: bool = False) -> dict[str, str]:
    """The environment of a computer where uv has never run and no Python is installed."""
    hidden = ("UV_PYTHON", "UV_MANAGED_PYTHON", "UV_NO_BUILD")
    env = {k: v for k, v in os.environ.items() if k not in hidden}
    env.update(
        UV_PYTHON_PREFERENCE="only-managed",  # the runner's own Pythons stay invisible
        UV_PYTHON_INSTALL_DIR=str(home / "python"),
        UV_CACHE_DIR=str(home / "cache"),
        UV_TOOL_DIR=str(home / "tools"),
        UV_NO_CONFIG="1",
    )
    if not may_build:
        env["UV_NO_BUILD"] = "1"  # the runner's compilers stay unused
    return env


def built_packages(uv_output: str) -> list[str]:
    """Packages uv built from source, from its `Built <name>==<version>` lines, also in the server's log."""
    return sorted(set(re.findall(r"^(?:\[uv\])?\s*Built (\S+?)==\S+$", uv_output, re.M)))


def downloaded_pythons(folder: Path) -> list[str]:
    """Pythons uv installed, without the links it adds per minor version."""
    if not folder.is_dir():
        return []
    return sorted(
        p.name for p in folder.iterdir() if re.match(r"cpython-\d+\.\d+\.\d+", p.name)
    )


def expect_pythons(pythons: list[str], platform: str) -> None:
    """Fail unless uv downloaded a Python and each one is a build for `platform`."""
    if not pythons or any(f"-{platform}-" not in name for name in pythons):
        fail(f"expected a {platform} Python, uv downloaded {', '.join(pythons) or 'none'}")


def first_start(command: list[str], env: dict[str, str], cwd: Path) -> list[str]:
    """Start the server where nothing is installed yet, and call a tool until its parts are there. With the standard
    library, because no MCP package is there either.

    Returns the packages uv built from source."""
    began, log = time.monotonic(), cwd / "first.log"

    def reached(what: str) -> None:
        print(f"check_fresh_install: {what} after {time.monotonic() - began:.1f} s", file=sys.stderr)

    try:
        with log.open("wb") as err, subprocess.Popen(
            command, env=env, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err, bufsize=0
        ) as server:
            late = threading.Timer(START_TIMEOUT_S, server.stdin.close)  # it then ends, and with it the wait for an answer
            late.daemon = True
            late.start()

            def ask(number: int | None, method: str, **params: object) -> object:
                message = {"jsonrpc": "2.0", "method": method, "params": params, **({} if number is None else {"id": number})}
                try:
                    server.stdin.write(json.dumps(message).encode() + b"\n")
                except OSError:
                    pass  # it has ended, and so has its stdout
                for line in server.stdout if number is not None else ():
                    answer = json.loads(line)
                    if answer.get("id") == number:
                        return answer["result"]
                return None

            hello = ask(1, "initialize", protocolVersion="2025-11-25", capabilities={}, clientInfo={"name": "check", "version": "1"})
            ask(None, "notifications/initialized")
            if not hello or not ask(2, "tools/list"):
                fail("reel-lens ended at its first start before it said a word (its log above)")
            reached("connected")
            number, text = 3, SETTING_UP
            while SETTING_UP in text:  # it answers after REEL_LENS_REPLY_SECONDS
                text = json.dumps(ask(number, "tools/call", name="watch_file", arguments={"path": str(cwd / "no.mp4")}))
                number += 1
            if "File not found" not in text:
                fail(f"at the first start watch_file answered {text}")
            reached("all parts there")
            late.cancel()
    finally:
        said = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        sys.stderr.write(said)
    return built_packages(said)


def prepare(uvx_and_options: list[str], whole: str, clip: Path, env: dict[str, str], cwd: Path) -> list[str]:
    """Install the environment, `whole` being reel-lens with all its parts, load its native libraries and write the
    test clip.

    Returns the packages uv built from source."""
    command = [*uvx_and_options, "--from", whole, "python", "-c", PREPARE, str(clip)]
    result = subprocess.run(
        command, env=env, cwd=cwd, timeout=START_TIMEOUT_S, check=False,
        stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
    )
    sys.stderr.write(result.stderr)
    if result.returncode != 0 or not clip.is_file():
        fail(f"installing on a computer without Python failed (exit {result.returncode}, uv's message above)")
    return built_packages(result.stderr)


def check_log(text: str) -> None:
    """Fail when a limit is missing on this system. The answers don't show it."""
    said = [line for line in text.splitlines() if "no process of its own" in line or "[reel-lens] WARNING" in line]
    if said:
        fail(f"a limit is missing here: {' '.join(said)}")


def start(
    python: list[str], command: list[str], env: dict[str, str], cwd: Path, clip: Path
) -> tuple[list[str], dict[str, object]]:
    """Tool names, and per tool call the number of images, or the error text if it failed.

    `python` starts the Python of the installed environment, which runs the client (CLIENT);
    `command` starts the server."""
    log = cwd / "server.log"
    job = {
        "command": command, "env": env, "cwd": str(cwd), "timeout": START_TIMEOUT_S, "log": str(log),
        "calls": {
            "watch_file": {"path": str(clip), "transcribe": False},
            "frames_at": {"path": str(clip), "seconds": [0.5, 1.5]},
        },
    }
    try:
        result = subprocess.run(
            [*python, "-c", CLIENT], input=json.dumps(job), env=env, cwd=cwd, timeout=START_TIMEOUT_S + 60,
            check=False, stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
        )
    finally:
        said = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
        sys.stderr.write(said)
    check_log(said)
    lines = result.stdout.strip().splitlines()
    if result.returncode != 0 or not lines:
        raise RuntimeError(f"the MCP client ended with exit {result.returncode}, its message above")
    answer = json.loads(lines[-1])
    return answer["names"], answer["images"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("wheel", type=Path, help="the wheel to install in place of the PyPI release")
    parser.add_argument("--python-request", help="ask uv for this Python instead of the documented one")
    parser.add_argument(
        "--may-build", action="append", default=[], metavar="PACKAGE",
        help="allow uv to build this package from source (repeatable); by default nothing is built",
    )
    parser.add_argument(
        "--expect-python", metavar="PLATFORM",
        help="fail unless uv downloads a Python for this platform (such as windows-aarch64)",
    )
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
        env = fresh_env(home, may_build=bool(args.may_build))
        clip = home / "clip.mp4"
        command = [uvx, *options, "--from", str(wheel), PACKAGE]
        whole = f"{PACKAGE}[full] @ {wheel.as_uri()}"
        try:
            built = first_start(command, env, home)
        except (OSError, ValueError, KeyError) as exc:  # its log is above
            fail(f"`{shown}` did not work at its first start: {exc!r}")
        built += prepare([uvx, *options], whole, clip, env, home)
        print(f"check_fresh_install: built from source: {', '.join(built) or 'nothing'}", file=sys.stderr)
        if unexpected := sorted(set(built) - set(args.may_build)):
            fail(f"uv built {unexpected} from source, which users without a compiler can't do")
        pythons = downloaded_pythons(home / "python")
        print(f"check_fresh_install: uv downloaded {', '.join(pythons) or 'no Python'}", file=sys.stderr)
        if args.expect_python:
            expect_pythons(pythons, args.expect_python)
        try:
            names, images = start([uvx, *options, "--from", whole, "python"], command, env, home, clip)
        except Exception as exc:  # uv's own message is in the log above
            fail(f"`{shown}` did not start on a computer without Python: {exc!r}")
    if names != TOOLS:
        fail(f"the server lists {names}, expected {TOOLS}")
    if not (isinstance(images["watch_file"], int) and images["watch_file"] >= 1 and images["frames_at"] == 2):
        fail(f"expected frames from watch_file and 2 from frames_at, got {images}")
    requested = next((o.split("=", 1)[1] for o in options if o.startswith("--python=")), None)
    if requested and re.fullmatch(r"\d+\.\d+", requested):
        wrong = [p for p in pythons if not p.startswith(f"cpython-{requested}.")]
        if wrong or not pythons:
            fail(f"asked for Python {requested}, uv downloaded {pythons}")
    print(
        f"check_fresh_install: started, lists {', '.join(TOOLS)}; watch_file returned "
        f"{images['watch_file']} frames, frames_at {images['frames_at']}",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
