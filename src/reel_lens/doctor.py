"""`reel-lens-mcp --doctor [--network]`: what reel-lens finds on this computer, for a person at a terminal.

It answers the questions a failed download leaves open (which yt-dlp, which JavaScript runtime, which
certificate list, which cache folder) without starting the MCP server. Everything goes to stderr, like the
server's own messages. It prints no cookies, tokens, link parameters or personal paths: the home folder
is written as ~, a setting with a secret or a path is only named, and the network check reaches fixed
public hosts only, with nothing of the user's in the request.
"""

from __future__ import annotations

import http.client
import importlib.metadata
import json
import os
import platform
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import PYTHON, __version__, loader
from .config import Settings
from .download import (
    CERT_SETTINGS,
    JS_RUNTIMES,
    NO_WINDOW,
    TRUST_NAMES,
    DownloadError,
    find_ffmpeg,
    find_program,
    hide_home,
    import_yt_dlp,
    trust_stores,
    yt_dlp_age_days,
)
from .proxy import PROXY_UNREADABLE, unreadable_proxy

OK, WARN, FAIL = "ok", "warn", "fail"
# Hosts the network check reaches: YouTube's pages, Hugging Face for the Whisper model, PyPI for updates.
HOSTS = ("www.youtube.com", "huggingface.co", "pypi.org")
NETWORK_TIMEOUT_S = 10.0
YT_DLP_OLD_DAYS = 60  # yt-dlp released every 12 days in 2026 (median); sites change faster than this
# The oldest versions yt-dlp runs (MIN_SUPPORTED_VERSION in yt_dlp/utils/_jsruntime.py, 2026.12): an older
# runtime is skipped as if it were missing.
RUNTIME_MINIMUM = {"deno": (2, 3, 0), "node": (22, 0, 0)}
RUNTIME_NAMES = {"deno": "Deno", "node": "Node.js"}
FREE_SPACE_LOW = 2 * 1024**3  # a 500 MB download, its merge and a Whisper model
MEMORY_LOW = 3 * 1024**3  # Whisper's default model takes about 1.5 GB, the AI app and the system the rest
SERVER_TIMEOUT_S = 60.0  # the first start after an installation can take a while (a virus scan of every file)
LINKS_TIMEOUT_S = 60.0

# Where Linux tells a container's memory limit (cgroup v2, then v1).
CONTAINER_LIMITS = (Path("/sys/fs/cgroup/memory.max"), Path("/sys/fs/cgroup/memory/memory.limit_in_bytes"))

Line = tuple[str, str, str]  # status, what, text


def _run_version(program: str) -> str | None:
    """The first line a program prints for --version, or None when it does not run."""
    try:
        done = subprocess.run(
            [program, "--version"],
            capture_output=True,
            text=True,
            timeout=15,
            stdin=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    lines = (done.stdout or done.stderr or "").strip().splitlines()
    return lines[0].strip()[:80] if done.returncode == 0 and lines else None


def _version_tuple(text: str) -> tuple[int, ...] | None:
    """(2, 5, 6) from "deno 2.5.6 (stable, ...)" or "v22.11.0", None without a version number."""
    match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text)
    return tuple(int(part or 0) for part in match.groups()) if match else None


def _shown(text: str) -> str:
    """A version or a message on one line, without the home folder and at most 160 characters."""
    return hide_home(" ".join(str(text).split()))[:160]


def check_python() -> list[Line]:
    bits = "64-bit" if sys.maxsize > 2**32 else "32-bit"
    text = f"{platform.python_version()} ({bits}) on {platform.system()} {platform.release()} {platform.machine()}"
    status = OK if sys.version_info >= (3, 11) else FAIL
    return [(status, "Python", text if status == OK else f"{text}; reel-lens needs 3.11 or newer ({PYTHON} recommended)")]


def _installed_how(folder: Path) -> str:
    """How reel-lens got here, by the folder it runs from. The folder itself stays out of the report: a
    virtual environment usually lies in a project, whose name is nobody else's business."""
    parts = [part.lower() for part in folder.parts]
    if "pipx" in parts:
        return "installed with pipx"
    if "uv" in parts:
        return "installed with uv tool" if "tools" in parts else "run with uvx, from uv's cache"
    if sys.prefix != sys.base_prefix:
        return "installed in a virtual environment"
    return "installed next to the computer's own Python"


def _program(path: str) -> str:
    """A program's path, or only its name when it lies in reel-lens's own virtual environment (see above)."""
    if sys.prefix != sys.base_prefix and Path(path).is_relative_to(sys.prefix):
        return f"{Path(path).name}, from reel-lens's own environment"
    return hide_home(path)


def check_installation() -> list[Line]:
    return [(OK, "reel-lens", f"{__version__}, {_installed_how(Path(__file__).resolve().parent)}")]


def windows_memory() -> tuple[int, int] | None:
    """What a computer with Windows has and what of it a program can still get, in bytes. That can be less than what is
    free: Windows promises no more than the memory and the page file hold together."""
    import ctypes

    class Status(ctypes.Structure):  # MEMORYSTATUSEX
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
            (name, ctypes.c_uint64) for name in ("total", "free", "page", "page_free", "virtual", "rest", "ext")
        ]

    status = Status(length=ctypes.sizeof(Status))
    try:
        told = ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(status))
    except (AttributeError, OSError):
        return None
    return (int(status.total), int(min(status.free, status.page_free))) if told and status.total else None


def _memory() -> int | None:
    """The memory reel-lens may use in bytes: the computer's, or a container's limit below it."""
    try:
        if sys.platform == "win32":
            has = windows_memory()
            return has and has[0]
        total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, OSError, ValueError):
        return None
    for limit in CONTAINER_LIMITS:
        try:
            total = min(total, int(limit.read_text(encoding="ascii")))
        except (OSError, ValueError):  # not in a container, or "max"
            continue
    return total if total > 0 else None


def check_memory() -> list[Line]:
    total = _memory()
    if total is None:
        return []
    text = f"{total / 1024**3:.1f} GB"
    if total < MEMORY_LOW:
        return [(WARN, "memory", f"{text}; little for transcripts, REEL_LENS_WHISPER_MODEL=base or tiny takes less")]
    return [(OK, "memory", text)]


def check_media() -> list[Line]:
    lines: list[Line] = []
    try:
        yt_dlp = import_yt_dlp()
        version = yt_dlp.version.__version__
    except Exception as exc:
        return [(FAIL, "yt-dlp", f"cannot be loaded: {_shown(exc)}")]
    days = yt_dlp_age_days(version)
    age = f", {days} days old" if days is not None else ""
    if days is not None and days > YT_DLP_OLD_DAYS:
        lines.append((WARN, "yt-dlp", f"{version}{age}. Sites change; a newer yt-dlp fixes most site errors."))
    else:
        lines.append((OK, "yt-dlp", f"{version}{age}"))
    try:
        ejs = importlib.metadata.version("yt-dlp-ejs")
    except importlib.metadata.PackageNotFoundError:
        lines.append((WARN, "yt-dlp-ejs", "missing; YouTube's challenges cannot be solved (install yt-dlp[default])"))
    else:
        lines.append((OK, "yt-dlp-ejs", f"{ejs}, YouTube's challenge solver"))
    try:
        import av

        lines.append((OK, "PyAV", f"{av.__version__} (FFmpeg {av.ffmpeg_version_info}), reads frames and sound"))
    except Exception as exc:
        lines.append((FAIL, "PyAV", f"cannot be loaded: {_shown(exc)}"))
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        lines.append((OK, "ffmpeg for yt-dlp", _program(ffmpeg)))
    else:
        lines.append((WARN, "ffmpeg for yt-dlp", "not found; sites that send picture and sound apart cannot be joined"))
    return lines


def check_runtimes() -> list[Line]:
    """The JavaScript runtimes reel-lens hands to yt-dlp, found where download.find_program looks."""
    found: list[Line] = []
    for name in JS_RUNTIMES:
        path = find_program(name)
        if not path:
            continue
        version = _run_version(path)
        minimum = RUNTIME_MINIMUM[name]
        if version is None:
            found.append((WARN, name, f"{_program(path)} does not run"))
        elif (_version_tuple(version) or (0,)) < minimum:
            needed = ".".join(map(str, minimum))
            found.append((WARN, name, f"{version} at {_program(path)}; yt-dlp needs {needed} or newer"))
        else:
            found.append((OK, name, f"{version} at {_program(path)}"))
    if not any(status == OK for status, _, _ in found):
        found.append(
            (
                WARN,
                "JavaScript runtime",
                "none that works: YouTube may miss formats or refuse. Install Deno (deno.com) or Node.js "
                f"{RUNTIME_MINIMUM['node'][0]} or newer, then restart your AI app.",
            )
        )
    return found


def check_certificates() -> list[Line]:
    order = " first, then ".join(TRUST_NAMES[store] for store in trust_stores())
    named = [name for name in CERT_SETTINGS if os.environ.get(name, "").strip()]
    text = f"checked against {order}"
    if named:
        missing = [name for name in named if not Path(os.environ[name].strip()).exists()]
        text += f"; {' and '.join(named)} set"
        if missing:
            return [(FAIL, "certificates", f"{text}, but {' and '.join(missing)} names nothing that exists")]
    return [(OK, "certificates", text)]


def check_settings() -> tuple[list[Line], Settings | None]:
    try:
        settings = Settings.from_env()
    except ValueError as exc:
        return [(FAIL, "settings", str(exc).partition(", got ")[0])], None  # without the value
    lines: list[Line] = []
    if settings.cookies_from_browser:
        # The browser's name only: the setting can go on with a profile, which may be a folder.
        browser = re.match(r"[A-Za-z]*", settings.cookies_from_browser).group() or "a browser"
        lines.append((OK, "cookies", f"read from {browser} for sites that need a login"))
    if settings.cookies_file:
        there = settings.cookies_file.is_file()
        lines.append((OK if there else FAIL, "cookies", "a cookies file is set" + ("" if there else ", but it is missing")))
    return lines, settings


def _folder(folder: Path) -> str:
    """The folder as ~/..., or the setting that chose it when it is outside the home folder."""
    shown = hide_home(str(folder))
    if shown.startswith("~"):
        return shown
    chosen = next((name for name in ("REEL_LENS_CACHE", "XDG_CACHE_HOME") if os.environ.get(name)), None)
    return f"the folder {chosen} names" if chosen else shown


def check_cache(settings: Settings) -> list[Line]:
    folder = settings.cache_dir
    shown = _folder(folder)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder, prefix=".doctor-"):
            pass
    except OSError as exc:
        return [(FAIL, "cache folder", f"{shown} cannot be written ({exc.strerror or exc}); set REEL_LENS_CACHE")]
    free = shutil.disk_usage(folder).free
    text = f"{shown}, {free / 1024**3:.1f} GB free"
    return [(WARN if free < FREE_SPACE_LOW else OK, "cache folder", text)]


def check_whisper(settings: Settings) -> list[Line]:
    from .models import ModelDownloadError, model_dir, own_model, repo_for

    # Only names from faster-whisper's list are shown: the setting can also hold a folder or a private model.
    model, device = settings.whisper_model, settings.whisper_device
    if device not in ("auto", "cpu", "cuda"):
        return [(FAIL, "Whisper", "REEL_LENS_WHISPER_DEVICE must be auto, cpu or cuda")]
    if own_model(model):
        text = "the model folder REEL_LENS_WHISPER_MODEL names"
    else:
        try:
            repo = repo_for(model)
        except ModelDownloadError as exc:
            return [(FAIL, "Whisper", str(exc).replace(f" {model!r}", ""))]
        there = (model_dir(settings.cache_dir / "models", repo) / "model.bin").is_file()
        text = "the model REEL_LENS_WHISPER_MODEL names" if "/" in model else f"model {model}"
        text += ", downloaded" if there else ", downloads at the first transcript"
    try:
        import ctranslate2
        import faster_whisper
    except Exception as exc:  # a missing system library shows only here, not at the installation
        return [(FAIL, "Whisper", f"cannot be loaded, so there are no transcripts: {_shown(exc)}")]
    try:
        gpus = ctranslate2.get_cuda_device_count()
    except Exception:
        gpus = 0
    text += f"; device {device}, {gpus} CUDA GPU{'' if gpus == 1 else 's'}"
    text += f"; faster-whisper {faster_whisper.__version__}, CTranslate2 {ctranslate2.__version__}"
    return [(OK, "Whisper", text)]


def check_sounds(settings: Settings) -> list[Line]:
    from .models import SOUND_MODEL, model_dir
    from .sounds import MODEL_FILE

    try:
        import onnxruntime
    except Exception as exc:
        return [(WARN, "sounds", f"none are named in the report, because onnxruntime cannot be loaded: {_shown(exc)}")]
    there = (model_dir(settings.cache_dir / "models", SOUND_MODEL) / MODEL_FILE).is_file()
    text = "the model that recognises them, " + ("downloaded" if there else "downloads at the first transcript")
    return [(OK, "sounds", f"{text}; onnxruntime {onnxruntime.__version__}")]


def check_links(settings: Settings) -> list[Line]:
    """Start the process that opens links, within its limits. Where that fails, every link is refused."""
    try:
        most, measured = loader.try_out(settings, LINKS_TIMEOUT_S)
    except DownloadError as exc:
        return [(FAIL, "links", str(exc))]
    except Exception as exc:  # the other lines are needed most when something here is odd
        return [(FAIL, "links", f"{loader.NO_PROCESS}: {_shown(repr(exc))}")]
    text = f"opened in a process of their own, with at most {most / 1024**3:.1f} GB of memory"
    if not measured:
        return [(WARN, "links", f"{text}, but this system doesn't say how much it takes, so that limit has gaps")]
    return [(OK, "links", text)]


def check_server(command: tuple[str, ...] = (sys.executable, "-P", "-m", "reel_lens")) -> list[Line]:
    """Start the MCP server as an AI app does, say hello and ask for its tools.

    -P: with -m alone Python would import modules from the folder the doctor was started in first."""
    hello = {
        "protocolVersion": "2025-11-25",
        "capabilities": {},
        "clientInfo": {"name": "reel-lens-doctor", "version": __version__},
    }
    messages = (
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": hello},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    )
    started = time.monotonic()
    try:
        server = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "REEL_LENS_KEEP_HOURS": "0"},  # looking must not delete old videos
            creationflags=NO_WINDOW,
        )
    except OSError as exc:
        return [(FAIL, "MCP server", f"does not start: {_shown(exc)}")]
    stop = threading.Timer(SERVER_TIMEOUT_S, server.kill)
    stop.start()
    tools: list[str] = []
    try:
        server.stdin.write("".join(json.dumps(message) + "\n" for message in messages).encode())
        server.stdin.flush()
        for line in server.stdout:  # ends when the server ends, at the latest when the timer kills it
            answer = json.loads(line)
            if answer.get("id") == 2:
                tools = [tool["name"] for tool in answer["result"]["tools"]]
                break
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass  # no answer, or one an AI app could not read either
    finally:
        stop.cancel()
        server.kill()
        server.communicate()
    if not tools:
        return [(FAIL, "MCP server", "does not answer; start reel-lens-mcp without arguments to see why")]
    return [(OK, "MCP server", f"answers with {len(tools)} tools after {time.monotonic() - started:.1f} s")]


def _reach(host: str, context: ssl.SSLContext) -> str | None:
    """None when HTTPS to host works with context (any HTTP answer), else why it does not."""
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context))
    request = urllib.request.Request(f"https://{host}/", method="HEAD", headers={"User-Agent": "reel-lens-doctor"})
    try:
        opener.open(request, timeout=NETWORK_TIMEOUT_S).close()
    except urllib.error.HTTPError:
        return None  # the site answered, so the connection and its certificate were fine
    except OSError as exc:  # URLError and certificate errors too
        reason = getattr(exc, "reason", exc)
        return _shown(getattr(reason, "verify_message", None) or reason)
    except (ValueError, http.client.HTTPException) as exc:
        # The address is ours, so it is the proxy's that can't be read, and the error's text can hold its password.
        if isinstance(exc, (ValueError, http.client.InvalidURL)):
            return "the proxy setting holds no valid address"
        return f"no proper answer ({type(exc).__name__})"
    return None


def check_network(hosts: tuple[str, ...] = HOSTS) -> list[Line]:
    try:
        import certifi

        lists = {"certifi": ssl.create_default_context(cafile=certifi.where())}
    except ImportError:
        lists = {}
    lists["system"] = ssl.create_default_context()
    proxies = [name for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy") if os.environ.get(name)]
    lines: list[Line] = []
    if unreadable_proxy():
        lines.append((FAIL, "proxy", PROXY_UNREADABLE))
    elif proxies:
        lines.append((OK, "proxy", f"{proxies[0]} is set; the checks below go through it"))
    for host in hosts:
        failed = {store: _reach(host, context) for store, context in lists.items()}
        if not any(failed.values()):
            lines.append((OK, host, "reachable"))
        elif all(failed.values()):
            why = failed["system"]
            lines.append((FAIL, host, f"not reachable: {why}"))
        else:
            good = next(store for store, why in failed.items() if why is None)
            bad = next(store for store, why in failed.items() if why is not None)
            lines.append(
                (
                    OK,
                    host,
                    f"reachable with {TRUST_NAMES[good]}, not with {TRUST_NAMES[bad]} ({failed[bad]}); "
                    "reel-lens tries both",
                )
            )
    return lines


def report(network: bool = False) -> tuple[list[Line], int]:
    lines = check_installation() + check_python() + check_memory() + check_media() + check_runtimes() + check_certificates()
    setting_lines, settings = check_settings()
    lines += setting_lines
    if settings is not None:
        lines += check_cache(settings) + check_whisper(settings) + check_sounds(settings)
        lines += check_links(settings) + check_server()
    if network:
        lines += check_network()
    return lines, 1 if any(status == FAIL for status, _, _ in lines) else 0


def _write(lines: list[Line], width: int) -> None:
    for status, what, text in lines:
        sys.stderr.write(f"{status:<4}  {what:<{width}}  {hide_home(text)}\n")
    sys.stderr.flush()


def main(args: list[str]) -> int:
    if args not in ([], ["--network"]):
        sys.stderr.write("usage: reel-lens-mcp --doctor [--network]\n")
        return 2
    network = bool(args)
    sys.stderr.write(f"reel-lens-mcp {__version__} doctor\n")
    sys.stderr.flush()
    lines, code = report()
    width = max([len(what) for _, what, _ in lines] + ([len(host) for host in HOSTS] if network else []))
    _write(lines, width)
    if network:
        sys.stderr.write(f"Trying HTTPS to {', '.join(HOSTS)}; each try gives up after {NETWORK_TIMEOUT_S:.0f} s ...\n")
        sys.stderr.flush()
        reached = check_network(HOSTS)
        _write(reached, width)
        lines += reached
        code = 1 if any(status == FAIL for status, _, _ in lines) else 0
    problems = sum(status != OK for status, _, _ in lines)
    if problems:
        sys.stderr.write(f"\n{problems} line{'s' if problems > 1 else ''} above need{'' if problems > 1 else 's'} a look.\n")
    else:
        sys.stderr.write("\nEverything reel-lens needs is in place.\n")
    if not network:
        sys.stderr.write("reel-lens-mcp --doctor --network also checks the connection to YouTube.\n")
    return code
