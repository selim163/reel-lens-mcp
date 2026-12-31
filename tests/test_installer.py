"""`reel-lens-mcp setup chatgpt`: the plugin for the ChatGPT desktop app and Codex.

Everything runs in a temporary home folder; the real ~/.codex and ~/.agents are never touched.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import anyio
import pytest
from PIL import Image

from reel_lens import PYTHON, __version__, installer
from reel_lens import server as srv


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / "home"
    folder.mkdir()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(folder))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    return folder


@pytest.fixture
def no_uvx(tmp_path, monkeypatch):
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))


def marketplace(home: Path) -> Path:
    return home / ".agents" / "plugins" / "marketplace.json"


def plugin(home: Path) -> Path:
    return home / ".codex" / "plugins" / "reel-lens"


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def all_files(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def setup(*args: str) -> int:
    return installer.main(["chatgpt", *args])


def test_setup_writes_plugin_and_personal_marketplace(home, capsys):
    assert setup() == 0
    catalog = read_json(marketplace(home))
    assert catalog["name"] == "personal-plugins"
    assert catalog["plugins"] == [
        {
            "name": "reel-lens",
            "source": {"source": "local", "path": "./.codex/plugins/reel-lens"},
            "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
            "category": "Productivity",
        }
    ]
    # Codex resolves the path against the marketplace root, the home folder.
    assert (home / catalog["plugins"][0]["source"]["path"]).resolve() == plugin(home).resolve()

    manifest = read_json(plugin(home) / ".codex-plugin" / "plugin.json")
    assert manifest["name"] == "reel-lens"
    assert manifest["version"] == __version__
    assert manifest["mcpServers"] == "./.mcp.json"
    assert manifest["interface"]["capabilities"] == ["Read"]
    for key in ("composerIcon", "logo"):
        assert (plugin(home) / manifest["interface"][key]).is_file()
    prompts = manifest["interface"]["defaultPrompt"]
    assert 1 <= len(prompts) <= 3 and all(0 < len(p) <= 512 and p == p.strip() for p in prompts)

    server = read_json(plugin(home) / ".mcp.json")["mcpServers"]["reel-lens"]
    assert server["type"] == "stdio"
    assert server["args"] == [f"--python={PYTHON}", "reel-lens-mcp"]
    assert Path(server["command"]).name.lower().startswith("uvx") or server["command"] == "uvx"
    assert server["startup_timeout_sec"] == 120 and server["tool_timeout_sec"] == 600

    icon = Image.open(io.BytesIO((plugin(home) / "assets" / "icon.png").read_bytes()))
    assert icon.format == "PNG" and icon.size == (64, 64)
    err = capsys.readouterr().err
    assert "restart the ChatGPT desktop app" in err and "Work or Codex chat" in err


def test_setup_keeps_everything_else_in_the_marketplace(home):
    marketplace(home).parent.mkdir(parents=True)
    old = {
        "name": "my-plugins",
        "interface": {"displayName": "Mine"},
        "plugins": [
            {"name": "other", "source": {"source": "local", "path": "./plugins/other"}, "extra": 1},
            {"name": "reel-lens", "source": {"source": "local", "path": "./somewhere/else"}},
        ],
        "unknown": ["kept"],
    }
    original = json.dumps(old, indent=4).encode()
    marketplace(home).write_bytes(original)

    assert setup() == 0
    catalog = read_json(marketplace(home))
    assert catalog["name"] == "my-plugins" and catalog["interface"] == {"displayName": "Mine"}
    assert catalog["unknown"] == ["kept"]
    assert catalog["plugins"][0] == old["plugins"][0]
    assert [p["name"] for p in catalog["plugins"]] == ["other", "reel-lens"]
    assert catalog["plugins"][1]["source"]["path"] == "./.codex/plugins/reel-lens"
    backup = marketplace(home).with_name("marketplace.json.reel-lens-backup")
    assert backup.read_bytes() == original


@pytest.mark.parametrize("refresh", [False, True])
def test_retry_after_plugin_write_failure(home, monkeypatch, refresh):
    if refresh:
        assert setup() == 0
        (plugin(home) / "assets/icon.png").write_bytes(b"previous version")
    before = all_files(home)
    write = installer._write_atomic

    def fail_config(path, data):
        if path.name == ".mcp.json":
            raise OSError("no space for the server configuration")
        write(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(installer, "_write_atomic", fail_config)
        assert setup() == 1
    assert all_files(home) == before
    assert setup() == 0
    assert (plugin(home) / "assets/icon.png").read_bytes() == installer.plugin_files()["assets/icon.png"]
    assert read_json(marketplace(home))["plugins"] == [installer.marketplace_entry()]


@pytest.mark.parametrize("restore_failed", [False, True])
def test_refresh_keeps_the_old_plugin_if_rename_fails(home, monkeypatch, capsys, restore_failed):
    assert setup() == 0
    folder = plugin(home)
    (folder / "previous.txt").write_text("keep this")
    previous = all_files(folder)
    rename = Path.rename
    attempts = []

    def blocked(path, dest):
        if dest == folder:
            attempts.append(path)
            if len(attempts) == 1 or restore_failed:
                raise PermissionError("plugin in use")
        return rename(path, dest)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", blocked)
        assert setup() == 1
    assert len(attempts) == 2
    if restore_failed:
        backup = attempts[-1]
        assert all_files(backup) == previous
        assert str(backup) in capsys.readouterr().err
    else:
        assert all_files(folder) == previous
        assert setup() == 0
        assert not (folder / "previous.txt").exists()


def test_interrupted_refresh_never_discards_the_previous_plugin(home, monkeypatch):
    assert setup() == 0
    folder = plugin(home)
    (folder / "previous.txt").write_text("keep this")
    previous = all_files(folder)
    rename = Path.rename

    def interrupt(path, dest):
        result = rename(path, dest)
        if path == folder:
            raise KeyboardInterrupt
        return result

    monkeypatch.setattr(Path, "rename", interrupt)
    with pytest.raises(KeyboardInterrupt):
        setup()
    assert all_files(folder) == previous


def test_setup_reports_the_new_or_existing_marketplace_name(home, capsys):
    path = marketplace(home)

    def marketplace_line():
        assert setup() == 0
        lines = (line.removeprefix("[reel-lens] ") for line in capsys.readouterr().err.splitlines())
        (message,) = [line for line in lines if line.startswith("Marketplace:")]
        return message

    assert marketplace_line().endswith('("personal-plugins")')
    path.write_text('{"name": "custom-plugins", "plugins": []}', encoding="utf-8")
    assert marketplace_line().endswith('("custom-plugins")')


def test_running_setup_again_refreshes_without_duplicates(home):
    assert setup() == 0
    first = all_files(plugin(home))
    (plugin(home) / "left-over.txt").write_text("from an older version")
    assert setup() == 0
    assert all_files(plugin(home)) == first
    assert [p["name"] for p in read_json(marketplace(home))["plugins"]] == ["reel-lens"]


def test_backup_keeps_the_file_from_before_the_first_run(home):
    marketplace(home).parent.mkdir(parents=True)
    original = json.dumps({"name": "mine", "plugins": []}).encode()
    marketplace(home).write_bytes(original)
    assert setup() == 0
    assert setup() == 0
    assert setup("--remove") == 0
    assert marketplace(home).with_name("marketplace.json.reel-lens-backup").read_bytes() == original
    # The user's own catalog stays, even with no plugins left in it.
    assert read_json(marketplace(home)) == {"name": "mine", "plugins": []}


def symlink_or_skip(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("this system can't create symlinks")


@pytest.mark.parametrize("content", [{"name": "mine", "plugins": [{"name": "other"}]}, None])
def test_linked_marketplace_stays_a_link(home, tmp_path, content):
    """A marketplace kept in a dotfiles folder and linked into place must stay linked."""
    dotfiles = tmp_path / "dotfiles" / "marketplace.json"
    dotfiles.parent.mkdir()
    before = content if content is not None else {**installer.PERSONAL_MARKETPLACE, "plugins": []}
    dotfiles.write_text(json.dumps(before), encoding="utf-8")
    marketplace(home).parent.mkdir(parents=True)
    symlink_or_skip(marketplace(home), dotfiles)

    assert setup() == 0
    assert marketplace(home).is_symlink()
    assert [p["name"] for p in read_json(dotfiles)["plugins"]][-1] == "reel-lens"
    assert read_json(marketplace(home).with_name("marketplace.json.reel-lens-backup")) == before

    assert setup("--remove") == 0
    assert marketplace(home).is_symlink() and read_json(dotfiles) == before


# Listed here, not taken from the installer, so a file dropped there fails its case here.
@pytest.mark.parametrize(
    "other",
    [".agents/plugins/api_marketplace.json", ".claude-plugin/marketplace.json", ".cursor-plugin/marketplace.json"],
)
def test_warns_when_another_marketplace_in_home_gets_hidden(home, capsys, other):
    """Codex reads only the first marketplace file it finds in the home folder."""
    claude = home / other
    claude.parent.mkdir(parents=True)
    claude.write_text('{"name": "mine", "plugins": []}', encoding="utf-8")
    assert setup() == 0
    notes = [line for line in capsys.readouterr().err.splitlines() if "will be hidden" in line]
    assert len(notes) == 1 and str(claude) in notes[0]

    assert setup() == 0
    assert "will be hidden" not in capsys.readouterr().err  # nothing new gets hidden now

    assert setup("--remove") == 0
    assert not marketplace(home).exists()  # so Codex finds the other one again
    assert claude.read_text(encoding="utf-8") == '{"name": "mine", "plugins": []}'


@pytest.mark.parametrize("content", ["{not json", "[]", '{"plugins": {}}', "\udcff"])
def test_broken_marketplace_is_left_alone(home, capsys, content):
    marketplace(home).parent.mkdir(parents=True)
    data = content.encode("utf-8", "surrogateescape")
    marketplace(home).write_bytes(data)
    assert setup() == 1
    assert marketplace(home).read_bytes() == data
    assert not plugin(home).exists()
    assert not marketplace(home).with_name("marketplace.json.reel-lens-backup").exists()
    assert "marketplace.json" in capsys.readouterr().err


def test_folder_not_made_by_setup_is_never_replaced(home, capsys):
    plugin(home).mkdir(parents=True)
    (plugin(home) / "mine.txt").write_text("keep me")
    assert setup() == 1
    assert (plugin(home) / "mine.txt").read_text() == "keep me"
    assert not marketplace(home).exists()
    assert "not made by this command" in capsys.readouterr().err


def test_dry_run_writes_nothing(home, capsys):
    assert setup("--dry-run") == 0
    assert list(home.iterdir()) == []
    assert "Dry run" in capsys.readouterr().err


def test_remove_takes_out_only_what_setup_added(home):
    marketplace(home).parent.mkdir(parents=True)
    other = {"name": "other", "source": {"source": "local", "path": "./plugins/other"}}
    marketplace(home).write_text(json.dumps({"name": "mine", "plugins": [other]}), encoding="utf-8")
    assert setup() == 0

    assert setup("--remove", "--dry-run") == 0
    assert plugin(home).exists() and len(read_json(marketplace(home))["plugins"]) == 2

    assert setup("--remove") == 0
    assert read_json(marketplace(home)) == {"name": "mine", "plugins": [other]}
    assert not plugin(home).exists()


@pytest.mark.parametrize("installed", [False, True])
def test_remove_keeps_other_sources_with_the_same_name(home, capsys, installed):
    if installed:
        assert setup() == 0
    path = marketplace(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    others = [
        {"name": "reel-lens", "source": {"source": "local", "path": "./plugins/custom"}},
        {"name": "reel-lens", "source": None},
        {"name": "other", "source": installer.marketplace_entry()["source"]},
    ]
    plugins = read_json(path)["plugins"] if installed else []
    path.write_text(json.dumps({"name": "mine", "plugins": others + plugins}), encoding="utf-8")
    before = all_files(home)
    assert setup("--remove", "--dry-run") == 0
    assert f"would remove the marketplace entry: {installed}" in capsys.readouterr().err
    assert all_files(home) == before

    assert setup("--remove") == 0
    assert read_json(path) == {"name": "mine", "plugins": others}
    assert not plugin(home).exists()
    if not installed:
        assert all_files(home) == before


def test_remove_deletes_the_marketplace_setup_created(home):
    assert setup() == 0
    assert setup("--remove") == 0
    assert not marketplace(home).exists() and not plugin(home).exists()


def test_remove_leaves_a_foreign_folder_alone(home, capsys):
    plugin(home).mkdir(parents=True)
    (plugin(home) / "mine.txt").write_text("keep me")
    assert setup("--remove") == 0
    assert (plugin(home) / "mine.txt").exists()
    assert "not made by this command" in capsys.readouterr().err


def test_remove_without_setup_changes_nothing(home, capsys):
    assert setup("--remove") == 0
    assert list(home.iterdir()) == []
    assert "Nothing to remove" in capsys.readouterr().err


def test_plugin_starts_uvx_by_full_path_without_resolving_links(home, tmp_path, monkeypatch):
    """GUI apps often lack the terminal's PATH. Homebrew and winget link uvx into a folder per
    uv version, so the link itself must be written, not where it points today."""
    name = "uvx.exe" if os.name == "nt" else "uvx"
    real = tmp_path / "uv-0.13.10" / name
    real.parent.mkdir()
    real.write_bytes(b"")
    real.chmod(0o755)
    links = tmp_path / "bin"
    links.mkdir()
    try:
        (links / name).symlink_to(real)
    except OSError:
        pytest.skip("this system can't create symlinks")
    monkeypatch.setenv("PATH", str(links))
    assert setup() == 0
    command = read_json(plugin(home) / ".mcp.json")["mcpServers"]["reel-lens"]["command"]
    assert Path(command).is_absolute()
    assert os.path.normcase(command) == os.path.normcase(str(links / name))


def codex_commands(err: str) -> list[str]:
    return [line.partition("codex plugin ")[2] for line in err.splitlines() if "codex plugin " in line]


@pytest.mark.parametrize("name", [None, "Team_1-x"])
def test_setup_names_the_command_for_the_codex_cli(home, capsys, name):
    if name:
        marketplace(home).parent.mkdir(parents=True)
        marketplace(home).write_text(json.dumps({"name": name, "plugins": [{"name": "other"}]}), encoding="utf-8")
    where = name or "personal-plugins"
    assert setup() == 0
    assert codex_commands(capsys.readouterr().err) == [f"add reel-lens@{where}"]
    assert setup("--remove") == 0
    assert codex_commands(capsys.readouterr().err) == [f"remove reel-lens@{where}"]


@pytest.mark.parametrize("name", ["", "my plugins", "läden", "a.b", "x; echo hello", "x\n", 7, None])
def test_a_name_codex_refuses_gets_into_no_command(home, capsys, name):
    marketplace(home).parent.mkdir(parents=True)
    marketplace(home).write_text(json.dumps({"name": name, "plugins": []}), encoding="utf-8")
    assert setup() == 0
    err = capsys.readouterr().err
    assert codex_commands(err) == [] and "Codex CLI can't install" in err
    assert setup("--remove") == 0
    assert codex_commands(capsys.readouterr().err) == []


def test_no_codex_command_when_nothing_changed(home, capsys):
    assert setup("--dry-run") == 0
    assert setup("--remove") == 0
    assert codex_commands(capsys.readouterr().err) == []
    assert setup() == 0
    capsys.readouterr()
    assert setup("--remove", "--dry-run") == 0
    assert codex_commands(capsys.readouterr().err) == []
    marketplace(home).write_text('{"name": "mine", "plugins": []}', encoding="utf-8")  # only the folder is left
    assert setup("--remove") == 0
    assert codex_commands(capsys.readouterr().err) == [] and not plugin(home).exists()


def test_missing_uvx_falls_back_and_warns(home, no_uvx, capsys):
    assert setup() == 0
    assert read_json(plugin(home) / ".mcp.json")["mcpServers"]["reel-lens"]["command"] == "uvx"
    assert "uvx was not found" in capsys.readouterr().err


@pytest.mark.parametrize("found", [None, "deno", "node"])
def test_the_deno_note_comes_only_when_youtube_has_no_runtime(home, monkeypatch, capsys, found):
    monkeypatch.setattr(installer, "find_program", lambda name: "/somewhere" if name == found else None)
    assert setup() == 0
    assert ("YouTube needs Deno" in capsys.readouterr().err) == (found is None)


def test_warns_when_config_toml_starts_reel_lens_too(home, tmp_path, monkeypatch, capsys):
    codex = tmp_path / "codex-home"
    codex.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(codex))
    (codex / "config.toml").write_text(
        '[mcp_servers.videos]\ncommand = "uvx"\nargs = ["reel-lens-mcp"]\n\n'
        '[mcp_servers.files]\ncommand = "npx"\nargs = ["files-mcp"]\n',
        encoding="utf-8",
    )
    assert setup() == 0
    notes = [line for line in capsys.readouterr().err.splitlines() if "show up twice" in line]
    assert len(notes) == 1 and "(videos)" in notes[0] and "files" not in notes[0]
    # The plugin still goes to ~/.codex: the marketplace path is relative to the home folder.
    assert plugin(home).is_dir()


@pytest.mark.parametrize(
    "unrelated",
    [
        'enabled = false\ncommand = "uvx"\nargs = ["reel-lens-mcp"]',
        'command = "other"\nargs = 7',
        'command = "uvx"\nargs = [1, "reel-lens-mcp"]',
        'args = ["reel-lens-mcp"]',
    ],
    ids=["disabled", "number", "mixed list", "no command"],
)
def test_setup_warns_only_about_active_duplicates(home, capsys, unrelated):
    config = home / ".codex" / "config.toml"
    config.parent.mkdir()
    original = (
        f"[mcp_servers.unrelated]\n{unrelated}\n"
        '[mcp_servers.active]\ncommand = "uvx"\nargs = ["reel-lens-mcp"]\n'
    )
    config.write_text(original, encoding="utf-8")
    assert setup() == 0
    notes = [line for line in capsys.readouterr().err.splitlines() if "show up twice" in line]
    assert len(notes) == 1 and "(active)" in notes[0]
    assert config.read_text(encoding="utf-8") == original


def test_no_duplicate_warning_without_config(home, capsys):
    assert setup() == 0
    assert "show up twice" not in capsys.readouterr().err


def test_home_follows_codex(tmp_path, monkeypatch):
    """Codex takes HOME, then USERPROFILE (if absolute), then the system's home folder."""
    a, b = tmp_path / "a", tmp_path / "b"
    monkeypatch.setenv("HOME", str(a))
    monkeypatch.setenv("USERPROFILE", str(b))
    assert installer.home_dir() == a
    monkeypatch.setenv("HOME", "")
    assert installer.home_dir() == b
    monkeypatch.setenv("HOME", "relative")
    assert installer.home_dir() == b


def run_cli(home: Path, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home))
    env.pop("CODEX_HOME", None)
    return subprocess.run(
        [sys.executable, "-m", "reel_lens", *args],
        env=env,
        stdin=subprocess.DEVNULL,  # a server started by mistake ends at once instead of waiting
        capture_output=True,
        timeout=60,
    )


def test_setup_command_does_not_start_the_server_and_keeps_stdout_empty(home):
    done = run_cli(home, "setup", "chatgpt", "--dry-run")
    assert done.returncode == 0 and done.stdout == b""
    assert b"Dry run" in done.stderr

    helped = run_cli(home, "setup", "--help")
    assert helped.returncode == 0 and helped.stdout == b""
    assert b"--remove" in helped.stderr

    wrong = run_cli(home, "setup", "notepad")
    assert wrong.returncode == 2 and wrong.stdout == b""
    assert b"chatgpt" in wrong.stderr
    assert list(home.iterdir()) == []


def test_all_tools_are_read_only():
    """The ChatGPT desktop app asks before every call of a tool that isn't marked read-only."""
    tools = {tool.name: tool for tool in anyio.run(srv.server.list_tools)}
    assert all(tool.annotations.read_only_hint is True for tool in tools.values())
    assert tools["watch_video"].annotations.open_world_hint is True
