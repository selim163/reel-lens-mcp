"""The Claude Desktop extension (.mcpb): manifest, settings, launcher and the packed archive.

The manifest follows MCPB manifest 0.4 with server type "uv": the host runs `uv run` in the
unpacked folder, which installs the pinned reel-lens release from PyPI. CI also validates the
manifest against the official JSON schema and starts the packed extension (scripts/check_mcpb.py).
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import runpy
import sys
import tomllib
import zipfile
from pathlib import Path

import anyio
import pytest
from PIL import Image

import reel_lens.server as srv
from reel_lens import updater
from reel_lens import PYTHON
from reel_lens.config import Settings

ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "extension"
MANIFEST = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))
SERVER = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
CONFIG_SOURCE = (ROOT / "src" / "reel_lens" / "config.py").read_text(encoding="utf-8")
PLACEHOLDER = re.compile(r"^\$\{user_config\.(\w+)\}$")


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


build_mcpb = load_script("build_mcpb")
check_mcpb = load_script("check_mcpb")


def default_env() -> dict[str, str]:
    """The environment Claude Desktop gives the server when nobody changed a setting."""
    _command, _args, env = check_mcpb.host_config(MANIFEST, EXTENSION)
    return env


def test_manifest_runs_the_server_with_uv():
    assert MANIFEST["manifest_version"] == "0.4"  # the first version with server type "uv"
    server = MANIFEST["server"]
    assert server["type"] == "uv"
    assert (EXTENSION / server["entry_point"]).is_file()
    config = server["mcp_config"]
    assert config["command"] == "uv"
    # Claude Desktop starts servers in a fixed folder (System32 on Windows), so uv must be told
    # where the bundle is; the entry point is relative to it.
    assert config["args"] == ["run", "--directory", "${__dirname}", server["entry_point"]]


def test_bundle_pins_this_release_and_carries_no_code():
    pyproject = tomllib.loads((EXTENSION / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["dependencies"] == [f"reel-lens-mcp[full]=={SERVER['version']}"]
    # uv takes the Python from requires-python, however the host calls `uv run`: the tested one,
    # not the newest (Python 3.15 has no onnxruntime wheels). The manifest names the versions
    # reel-lens itself supports.
    assert pyproject["project"]["requires-python"] == f"=={PYTHON}.*"
    assert pyproject["tool"]["uv"]["package"] is False  # nothing to build, only to install
    root = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    # The lock uv writes on the user's computer covers every computer at once; without this list it
    # took onnxruntime 1.32.0, which has no Intel Mac wheels (tests/test_lock.py measures the project's).
    assert pyproject["tool"]["uv"]["required-environments"] == root["tool"]["uv"]["required-environments"]
    package = root["project"]
    assert MANIFEST["compatibility"]["runtimes"]["python"] == package["requires-python"] == ">=3.11"
    assert sorted(p.relative_to(EXTENSION).as_posix() for p in EXTENSION.rglob("*") if p.is_file()) == [
        "manifest.json", "pyproject.toml", "server/main.py",
    ]


def test_launcher_takes_updates_before_it_starts_the_installed_server(monkeypatch):
    calls = []
    monkeypatch.setattr(updater, "start", lambda folder: calls.append(("update step", folder)))
    monkeypatch.setattr(srv, "main", lambda: calls.append("main"))
    runpy.run_path(str(EXTENSION / "server" / "main.py"), run_name="__main__")
    assert calls == [("update step", EXTENSION.resolve()), "main"]


def test_launcher_is_only_the_two_calls():
    """The bundle carries no logic of its own: the update step ships in the reel-lens package, and
    it runs before the server module (and with it yt-dlp) is imported. A reel-lens without the
    updater (an extension packed before its release) still starts."""
    tree = ast.parse((EXTENSION / "server" / "main.py").read_text(encoding="utf-8"))
    body = [ast.unparse(node) for node in tree.body[1:]]  # after the docstring
    assert body == [
        "from pathlib import Path",
        "try:\n    from reel_lens.updater import start\nexcept ImportError:\n    pass\n"
        "else:\n    start(Path(__file__).resolve().parents[1])",
        "from reel_lens.server import main",
        "main()",
    ]


def test_description_says_the_extension_updates_yt_dlp():
    """Users and admins learn that the extension contacts PyPI on its own and changes what runs."""
    hours = updater.CHECK_EVERY_S // 3600
    assert updater.MIN_AGE_S == 24 * 3600
    assert updater.RETRY_AFTER_FAILURE_S == 3600  # "an hour after a failed check"
    assert (
        f"reel-lens keeps yt-dlp current by itself: every {hours} hours at most (an hour after a failed check) "
        "it looks on PyPI in the "
        "background for a newer yt-dlp (and the yt-dlp-ejs it needs) that has been out for at least a day, "
        "and the next time Claude Desktop starts it switches to it."
    ) in MANIFEST["long_description"]


def test_icon_is_the_512px_master():
    assert MANIFEST["icon"] == "icon.png"
    assert MANIFEST["icons"] == [{"src": "icon.png", "size": "512x512"}]
    assert build_mcpb.BUNDLE_FILES["icon.png"] == "docs/icon.png"
    with Image.open(ROOT / "docs" / "icon.png") as icon:
        assert icon.format == "PNG" and icon.size == (512, 512) and icon.mode == "RGBA"


def test_manifest_matches_server_and_registry_entry():
    assert MANIFEST["name"] == MANIFEST["display_name"] == "reel-lens"
    assert MANIFEST["description"] == SERVER["description"]
    assert MANIFEST["repository"]["url"] == SERVER["repository"]["url"]
    assert MANIFEST["license"] == "MIT"
    assert "email" not in MANIFEST["author"]  # nothing personal in the repo


def test_description_says_uv_is_needed():
    """Claude Desktop starts the uv it finds on PATH; it brings none of its own (Windows 11 test)."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    (line,) = [line for line in readme.splitlines() if line.startswith("You need [uv]")]
    commands = re.findall(r"`([^`]+)`", line)
    assert len(commands) == 3  # Windows, macOS, Linux
    for command in commands:
        assert f"`{command}`" in MANIFEST["long_description"]


def test_manifest_lists_the_tools_the_server_has():
    tools = sorted(tool.name for tool in anyio.run(srv.server.list_tools))
    assert sorted(tool["name"] for tool in MANIFEST["tools"]) == tools
    assert all(tool["description"] for tool in MANIFEST["tools"])
    # bug_report builds its text from its arguments, which a manifest prompt can't do; the
    # server announces it at run time instead.
    assert "prompts" not in MANIFEST and MANIFEST["prompts_generated"] is True
    assert [p.name for p in anyio.run(srv.server.list_prompts)] == ["bug_report"]


def test_every_setting_has_a_form_field_with_a_default():
    env = MANIFEST["server"]["mcp_config"]["env"]
    in_code = set(re.findall(r'"(REEL_LENS_\w+)"', CONFIG_SOURCE))
    assert set(env) == in_code
    keys = [PLACEHOLDER.match(value).group(1) for value in env.values()]
    assert sorted(keys) == sorted(MANIFEST["user_config"])
    for key, option in MANIFEST["user_config"].items():
        # Without a default an MCPB host leaves "${user_config.key}" in the variable as it is.
        assert "default" in option, key
        assert option["title"] and option["description"], key
        assert not option.get("required") and not option.get("sensitive"), key


def test_defaults_match_the_registry_entry():
    registry = {var["name"]: var.get("default", "") for var in SERVER["packages"][0]["environmentVariables"]}
    assert default_env() == registry


def test_untouched_form_gives_the_default_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    for name in default_env():
        monkeypatch.delenv(name, raising=False)
    plain = Settings.from_env()
    for name, value in default_env().items():
        monkeypatch.setenv(name, value)
    assert Settings.from_env() == plain


@pytest.mark.parametrize("key", [k for k, o in MANIFEST["user_config"].items() if o["type"] == "number"])
def test_number_limits_match_what_the_server_accepts(key, monkeypatch):
    option = MANIFEST["user_config"][key]
    name = next(n for n, v in MANIFEST["server"]["mcp_config"]["env"].items() if v == f"${{user_config.{key}}}")
    for value in (option["min"], option["max"]):
        monkeypatch.setenv(name, str(value))
        Settings.from_env()
    for value in (option["min"] - 1, option["max"] + 1):
        monkeypatch.setenv(name, str(value))
        with pytest.raises(ValueError):
            Settings.from_env()


def test_host_config_fills_in_folder_and_settings(tmp_path):
    command, args, env = check_mcpb.host_config(MANIFEST, tmp_path / "Claude Extensions" / "reel lens")
    assert command == "uv"
    assert args == ["run", "--directory", str(tmp_path / "Claude Extensions" / "reel lens"), "server/main.py"]
    assert env["REEL_LENS_WHISPER_MODEL"] == "small" and env["REEL_LENS_KEEP_HOURS"] == "24"
    assert not any("${" in value for value in [*args, *env.values()])


def test_archive_holds_exactly_the_bundle_files(tmp_path):
    first = build_mcpb.build(tmp_path / "a" / "reel-lens.mcpb")
    second = build_mcpb.build(tmp_path / "b" / "reel-lens.mcpb")
    assert first.read_bytes() == second.read_bytes()  # reproducible
    with zipfile.ZipFile(first) as zf:
        assert sorted(zf.namelist()) == ["LICENSE", "icon.png", "manifest.json", "pyproject.toml", "server/main.py"]
        # Stored, not deflated: zlib and zlib-ng (Python 3.14 on Windows) deflate to different
        # bytes, so a compressed archive had another SHA-256 on another Python.
        assert {info.compress_type for info in zf.infolist()} == {zipfile.ZIP_STORED}
        # Plain files for everyone to read, nothing executable, no build time inside.
        assert {(info.external_attr >> 16, info.date_time) for info in zf.infolist()} == {(0o644, (1980, 1, 1, 0, 0, 0))}
        for name, source in build_mcpb.BUNDLE_FILES.items():
            assert zf.read(name) == (ROOT / source).read_bytes()
    assert check_mcpb.check_contents(first, SERVER["version"]) == MANIFEST


def test_check_rejects_a_changed_archive(tmp_path):
    good = build_mcpb.build(tmp_path / "reel-lens.mcpb")
    extra = tmp_path / "extra.mcpb"
    with zipfile.ZipFile(good) as src, zipfile.ZipFile(extra, "w") as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item))
        dst.writestr("server/extra.py", "import os\n")
    with pytest.raises(SystemExit, match="archive holds"):
        check_mcpb.check_contents(extra, SERVER["version"])
    changed = tmp_path / "changed.mcpb"
    with zipfile.ZipFile(good) as src, zipfile.ZipFile(changed, "w") as dst:
        for item in src.infolist():
            data = src.read(item)
            dst.writestr(item, data + b"\n" if item.filename == "server/main.py" else data)
    with pytest.raises(SystemExit, match="differs"):
        check_mcpb.check_contents(changed, SERVER["version"])
    with pytest.raises(SystemExit, match="server.json says"):
        check_mcpb.check_contents(good, "9.9.9")


def test_use_wheel_replaces_only_the_pin(tmp_path):
    (tmp_path / "pyproject.toml").write_bytes((EXTENSION / "pyproject.toml").read_bytes())
    wheel = tmp_path / "dist" / f"reel_lens_mcp-{SERVER['version']}-py3-none-any.whl"
    check_mcpb.use_wheel(tmp_path, wheel, SERVER["version"])
    pyproject = tomllib.loads((tmp_path / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["dependencies"] == [f"reel-lens-mcp[full] @ {wheel.resolve().as_uri()}"]
