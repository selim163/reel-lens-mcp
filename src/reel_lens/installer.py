"""`reel-lens-mcp setup chatgpt`: add reel-lens as a plugin to the ChatGPT desktop app and Codex.

The ChatGPT desktop app (which includes Codex) installs plugins from "marketplaces", JSON
catalogs it reads at start. The personal one lives at ~/.agents/plugins/marketplace.json, and its
entries point to plugin folders relative to the home folder. This command writes a plugin folder
to ~/.codex/plugins/reel-lens and adds one entry for it, keeping everything else in the file.

The plugin starts reel-lens with uvx and the tested Python (`uvx --python=3.13 reel-lens-mcp`), like
every other client, and raises the app's time limits (10 s to start, 60 s per tool call by
default), which a first start or a long video would exceed.

Output goes to stderr like everything else in this package: stdout belongs to the MCP protocol.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path

from . import PYTHON, __version__
from .log import log
from .programs import find_program, on_path

PLUGIN_NAME = "reel-lens"
SERVER_NAME = "reel-lens"
PACKAGE = "reel-lens-mcp"
# One word, not "--python 3.13": some apps' command lines turn a lone 3.13 into a number.
UVX_ARGS = [f"--python={PYTHON}", PACKAGE]
REPO_URL = "https://github.com/selim163/reel-lens-mcp"
STARTUP_TIMEOUT_SEC = 120  # first start downloads about 190 MB of packages
TOOL_TIMEOUT_SEC = 600  # a 9:38 min YouTube video took about 3 minutes on a laptop CPU
MARKER = ".reel-lens-setup"  # marks a plugin folder this command wrote, so --remove deletes only that
PERSONAL_MARKETPLACE = {"name": "personal-plugins", "interface": {"displayName": "Personal plugins"}}
PLUGIN_SOURCE_PATH = "./.codex/plugins/reel-lens"  # relative to the home folder, the marketplace root
MARKETPLACE = ".agents/plugins/marketplace.json"
# Codex reads only the first of these that exists in the home folder (MARKETPLACE_MANIFEST_RELATIVE_PATHS
# in codex-rs/core-plugins/src/marketplace.rs), so creating MARKETPLACE hides the others.
OTHER_HOME_MARKETPLACES = (
    ".agents/plugins/api_marketplace.json",
    ".claude-plugin/marketplace.json",
    ".cursor-plugin/marketplace.json",
)


class SetupError(Exception):
    """Something the user has to fix; nothing was changed."""


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def plugin_files(command: str = "uvx") -> dict[str, bytes]:
    """The plugin folder: relative path -> file content (Codex plugin layout)."""
    manifest = {
        "name": PLUGIN_NAME,
        "version": __version__,
        "description": (
            "Watch videos from a link or a local file: still frames and a transcript, "
            "made on your own computer."
        ),
        "author": {"name": "selim163", "url": "https://github.com/selim163"},
        "homepage": REPO_URL,
        "repository": REPO_URL,
        "license": "MIT",
        "keywords": ["video", "transcript", "tiktok", "instagram", "youtube", "screen recording"],
        "mcpServers": "./.mcp.json",
        "interface": {
            "displayName": "reel-lens",
            "shortDescription": "Watch videos: still frames and a transcript, made locally",
            "longDescription": (
                "Share a video link (Instagram Reel, TikTok, YouTube, X and every other site "
                "yt-dlp supports) or a video file on your computer, and ChatGPT sees still frames "
                "and a timestamped transcript. Downloading, frames and speech recognition run on "
                "your own computer; ChatGPT receives the frames, the transcript and the video "
                "details. Needs uv. Works in Work and Codex chats that run on this computer."
            ),
            "developerName": "selim163",
            "category": "Productivity",
            "capabilities": ["Read"],
            "websiteURL": REPO_URL,
            "defaultPrompt": [
                "Watch this video and tell me what happens in it:",
                "Turn my screen recording into a bug report:",
            ],
            "composerIcon": "./assets/icon.png",
            "logo": "./assets/icon.png",
        },
    }
    mcp = {
        "mcpServers": {
            SERVER_NAME: {
                "type": "stdio",
                "command": command,
                "args": list(UVX_ARGS),
                "startup_timeout_sec": STARTUP_TIMEOUT_SEC,
                "tool_timeout_sec": TOOL_TIMEOUT_SEC,
            }
        }
    }
    icon = (Path(__file__).parent / "icon.png").read_bytes()
    return {
        ".codex-plugin/plugin.json": _json_bytes(manifest),
        ".mcp.json": _json_bytes(mcp),
        "assets/icon.png": icon,
    }


def marketplace_entry() -> dict[str, object]:
    return {
        "name": PLUGIN_NAME,
        "source": {"source": "local", "path": PLUGIN_SOURCE_PATH},
        "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
        "category": "Productivity",
    }


def home_dir() -> Path:
    """The home folder as Codex finds it: HOME, then USERPROFILE, then the system's answer.

    Python ignores HOME on Windows, Codex does not, so a HOME set on Windows must win here too.
    """
    for name in ("HOME", "USERPROFILE"):
        value = os.environ.get(name, "")
        if value and Path(value).is_absolute():
            return Path(value)
    return Path.home()


def codex_home(home: Path) -> Path:
    value = os.environ.get("CODEX_HOME", "")
    return Path(value) if value else home / ".codex"


def _codex_cli(action: str, catalog: dict) -> str | None:
    """The Codex CLI's own command for the plugin; None if Codex refuses the marketplace's name.

    The name can come from a file somebody else wrote and the command is made to be pasted into a
    terminal, so only what Codex itself accepts gets into it."""
    name = catalog.get("name")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        return None
    return f"codex plugin {action} {PLUGIN_NAME}@{name}"


def _load_marketplace(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SetupError(f"{path} is not valid JSON ({exc}). Fix or move it, then run this again.") from exc
    if not isinstance(data, dict) or not isinstance(data.get("plugins", []), list):
        raise SetupError(f"{path} is not a plugin marketplace (expected an object with a \"plugins\" list).")
    return data


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _write_marketplace(path: Path, old: dict | None, new: dict) -> None:
    """Write the marketplace in place. A link (dotfiles) stays a link: the file it points to is
    written. The first file found is backed up once and never overwritten by a later run."""
    target = path.resolve() if path.is_symlink() else path
    backup = path.with_name(path.name + ".reel-lens-backup")
    if old is not None and not backup.exists():
        shutil.copy2(target, backup)
    _write_atomic(target, _json_bytes(new))


def _hidden_marketplaces(home: Path) -> list[Path]:
    """Marketplaces Codex stops reading once MARKETPLACE exists in the home folder."""
    if (home / MARKETPLACE).exists():
        return []
    return [home / name for name in OTHER_HOME_MARKETPLACES if (home / name).is_file()]


def _ours(folder: Path) -> bool:
    return (folder / MARKER).is_file()


def _uvx_command() -> str:
    """Full path to uvx when it can be found: apps started from the Dock or Start menu often
    don't see the PATH of a terminal. Plain "uvx" otherwise.

    Links are kept, not resolved: Homebrew and winget link to a folder per uv version, which
    an update of uv deletes.
    """
    return on_path("uvx") or "uvx"


def _config_duplicates(config: Path) -> list[str]:
    """Servers in config.toml that also start reel-lens: they would show the tools twice."""
    try:
        data = tomllib.loads(config.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return []
    servers = data.get("mcp_servers", {})
    if not isinstance(servers, dict):
        return []
    found = []
    for name, entry in servers.items():
        if not isinstance(entry, dict) or entry.get("enabled") is False:
            continue
        command = entry.get("command")
        args = entry.get("args", [])
        if not isinstance(command, str) or not command.strip():
            continue
        if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
            continue
        if name == SERVER_NAME or PACKAGE in command or any(PACKAGE in arg for arg in args):
            found.append(name)
    return found


def install(home: Path, *, dry_run: bool = False) -> None:
    marketplace = home / MARKETPLACE
    folder = home / ".codex" / "plugins" / PLUGIN_NAME
    old = _load_marketplace(marketplace)
    if folder.exists() and any(folder.iterdir()) and not _ours(folder):
        raise SetupError(
            f"{folder} already exists and was not made by this command. Move it away, then run this again."
        )

    new = json.loads(json.dumps(old)) if old is not None else dict(PERSONAL_MARKETPLACE, plugins=[])
    plugins = new.setdefault("plugins", [])
    entry = marketplace_entry()
    for index, item in enumerate(plugins):
        if isinstance(item, dict) and item.get("name") == PLUGIN_NAME:
            plugins[index] = entry
            break
    else:
        plugins.append(entry)

    command = _uvx_command()
    files = plugin_files(command)
    log(f"Plugin folder: {folder}")
    log(f"Marketplace:   {marketplace} (\"{new.get('name', '?')}\")")
    log(f"Starts with:   {command} {' '.join(UVX_ARGS)}")
    hidden = _hidden_marketplaces(home)
    for path in hidden:
        log(
            f"Note: the app reads only one marketplace file in your home folder, so {path} will be "
            "hidden. `reel-lens-mcp setup chatgpt --remove` shows it again."
        )
    if dry_run:
        log("Dry run: nothing was written.")
        return

    # A partial plugin without its marker would block every retry as a foreign folder.
    # Finish writing on the same filesystem before replacing a working installation.
    folder.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(dir=folder.parent))
    staged = work / PLUGIN_NAME
    previous = work / "previous"
    published = False
    try:
        for relative, data in files.items():
            _write_atomic(staged / relative, data)
        (staged / MARKER).write_text("Written by `reel-lens-mcp setup chatgpt`.\n", encoding="utf-8")
        try:
            if folder.exists():
                if folder.is_symlink() or (any(folder.iterdir()) and not _ours(folder)):
                    raise SetupError(f"Cannot replace {folder}. Move it away, then run this again.")
                folder.rename(previous)
            staged.rename(folder)
            published = True
        except (OSError, KeyboardInterrupt):
            if previous.exists():
                try:
                    previous.rename(folder)
                except OSError as exc:
                    raise SetupError(f"Could not restore {folder}. Your previous plugin is at {previous}.") from exc
            raise
    finally:
        # An interrupt can land between a successful rename and the next Python statement.
        if published or not previous.exists():
            shutil.rmtree(work, ignore_errors=True)
    _write_marketplace(marketplace, old, new)
    log("Done: reel-lens is ready to install in the ChatGPT desktop app.")

    if command == "uvx":
        log("Warning: uvx was not found. Install uv first: https://docs.astral.sh/uv/")
    if not any(find_program(name) for name in ("deno", "node")):
        log(
            "Note: YouTube needs Deno (Windows: winget install DenoLand.Deno, macOS: brew install deno) "
            "or Node.js 22 or newer."
        )
    duplicates = _config_duplicates(codex_home(home) / "config.toml")
    if duplicates:
        names = ", ".join(duplicates)
        log(
            f"Note: {codex_home(home) / 'config.toml'} also starts reel-lens ({names}), so its tools "
            "would show up twice. Remove that server in the app under Settings > MCP servers."
        )
    log("Next: restart the ChatGPT desktop app, open Plugins > Personal, select reel-lens and the plus button.")
    log("Then start a new Work or Codex chat and paste a video link.")
    if cli := _codex_cli("add", new):
        log(f"Only the Codex CLI, without the app? Run this now and after every setup: {cli}")
    else:
        log(
            "Note: the Codex CLI can't install from this marketplace, because its name may only have "
            "letters without accents, digits, - and _."
        )


def remove(home: Path, *, dry_run: bool = False) -> None:
    marketplace = home / MARKETPLACE
    folder = home / ".codex" / "plugins" / PLUGIN_NAME
    old = _load_marketplace(marketplace)
    changed = False
    new: dict = {}
    if old is not None:
        new = json.loads(json.dumps(old))
        source = marketplace_entry()["source"]
        kept = [
            p for p in new.get("plugins", [])
            if not (isinstance(p, dict) and p.get("name") == PLUGIN_NAME and p.get("source") == source)
        ]
        changed = len(kept) != len(new.get("plugins", []))
        new["plugins"] = kept
    # Left empty exactly as setup creates it: delete it, so marketplaces it hid come back.
    # A link (dotfiles) is never deleted.
    delete_marketplace = (
        changed and not marketplace.is_symlink() and new == dict(PERSONAL_MARKETPLACE, plugins=[])
    )
    delete_folder = folder.exists() and _ours(folder)
    if folder.exists() and not delete_folder:
        log(f"Left {folder} alone: it was not made by this command.")
    if dry_run:
        log(
            f"Dry run: would remove the marketplace entry: {changed} (delete the empty file: "
            f"{delete_marketplace}), the plugin folder: {delete_folder}."
        )
        return
    if not changed and not delete_folder:
        log("Nothing to remove: reel-lens was not set up for the ChatGPT desktop app.")
        return
    if delete_marketplace:
        marketplace.unlink()
    elif changed:
        _write_marketplace(marketplace, old, new)
    if delete_folder:
        shutil.rmtree(folder)
    log(
        "Removed. If you installed reel-lens in the app, uninstall it there too "
        "(Plugins > Installed > reel-lens > Uninstall plugin)."
    )
    if changed and (cli := _codex_cli("remove", new)):
        log(f"The Codex CLI keeps a copy of its own. If you installed reel-lens there, run this too: {cli}")


class _Parser(argparse.ArgumentParser):
    def _print_message(self, message: str, file: object = None) -> None:
        if message:
            sys.stderr.write(message)  # help and errors to stderr too: stdout stays clean


def main(argv: list[str]) -> int:
    parser = _Parser(
        prog="reel-lens-mcp setup",
        description="Add reel-lens to an app. Run it again after an update to refresh the plugin.",
    )
    parser.add_argument("app", choices=["chatgpt"], help="chatgpt: the ChatGPT desktop app and Codex")
    parser.add_argument("--remove", action="store_true", help="take reel-lens out again")
    parser.add_argument("--dry-run", action="store_true", help="show what would change, write nothing")
    args = parser.parse_args(argv)
    try:
        if args.remove:
            remove(home_dir(), dry_run=args.dry_run)
        else:
            install(home_dir(), dry_run=args.dry_run)
    except (SetupError, OSError) as exc:
        log(f"Error: {exc}")
        return 1
    return 0
