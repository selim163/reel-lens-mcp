"""Release metadata stays consistent: version, PyPI name, MCP Registry entry and PyPI page."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import reel_lens

ROOT = Path(__file__).resolve().parents[1]
SERVER = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
PYPROJECT = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
LINK = re.compile(r"\]\(([^)\s]+)\)")


def project_field(name: str) -> str:
    match = re.search(rf'^{name} = "([^"]+)"$', PYPROJECT, re.M)
    assert match, f"{name} not found in pyproject.toml"
    return match.group(1)


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_pyav_requirement_excludes_versions_without_frame_rotation():
    import tomllib

    import av
    from packaging.requirements import Requirement

    dependencies = tomllib.loads(PYPROJECT)["project"]["dependencies"]
    (pyav,) = [req for req in map(Requirement, dependencies) if req.name == "av"]
    assert "14.0.0" not in pyav.specifier
    assert av.__version__ in pyav.specifier
    assert hasattr(av.VideoFrame, "rotation")


def test_one_version_everywhere():
    version = project_field("version")
    assert reel_lens.__version__ == version
    assert SERVER["version"] == version
    assert [p["version"] for p in SERVER["packages"]] == [version]
    # The Claude Desktop extension: its manifest and the PyPI release it installs.
    manifest = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))
    extension = (ROOT / "extension" / "pyproject.toml").read_text(encoding="utf-8")
    assert manifest["version"] == version
    assert re.search(r'^version = "([^"]+)"$', extension, re.M).group(1) == version
    assert f'"reel-lens-mcp=={version}"' in extension


def test_server_json_points_to_the_pypi_package():
    (package,) = SERVER["packages"]
    assert package["registryType"] == "pypi"
    assert package["identifier"] == project_field("name")
    assert package["transport"] == {"type": "stdio"}
    assert SERVER["name"] == "io.github.selim163/reel-lens-mcp"
    assert re.fullmatch(r"[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+", SERVER["name"])
    assert 1 <= len(SERVER["description"]) <= 100
    assert 1 <= len(SERVER["title"]) <= 100


def test_readme_proves_ownership_for_the_mcp_registry():
    """The registry only accepts the PyPI package if its description names the server."""
    assert re.search(rf"mcp-name: {re.escape(SERVER['name'])}(\s|-->|<|$)", README)


def test_server_json_lists_every_setting():
    config = (ROOT / "src" / "reel_lens" / "config.py").read_text(encoding="utf-8")
    in_code = set(re.findall(r'"(REEL_LENS_\w+)"', config))
    in_readme = set(re.findall(r"^\| `(REEL_LENS_\w+)`", README, re.M))
    in_server = {var["name"] for var in SERVER["packages"][0]["environmentVariables"]}
    assert in_code == in_readme == in_server


def test_pypi_readme_has_only_absolute_links():
    rewrite = load_script("pypi_readme").rewrite
    page = rewrite(README, "v9.9.9")
    targets = LINK.findall(page)
    assert targets and all(t.startswith(("https://", "http://")) for t in targets)
    assert "](https://raw.githubusercontent.com/selim163/reel-lens-mcp/v9.9.9/docs/banner.jpg)" in page
    assert "](https://raw.githubusercontent.com/selim163/reel-lens-mcp/v9.9.9/docs/demo.gif)" in page
    assert "](https://github.com/selim163/reel-lens-mcp/blob/v9.9.9/README.de.md)" in page
    assert "](https://github.com/selim163/reel-lens-mcp/blob/v9.9.9/LICENSE)" in page
    assert "](https://github.com/selim163/reel-lens-mcp/blob/v9.9.9/README.md#troubleshooting)" in page
    assert f"mcp-name: {SERVER['name']}" in page
    # Only link targets change; every word and command stays the same.
    assert LINK.sub("]()", page) == LINK.sub("]()", README)


def test_pypi_readme_keeps_absolute_links():
    rewrite = load_script("pypi_readme").rewrite
    text = "[a](https://example.org/x) [b](./CONTRIBUTING.md#ai) ![c](docs/pic.png)"
    assert rewrite(text, "abc123") == (
        "[a](https://example.org/x) "
        "[b](https://github.com/selim163/reel-lens-mcp/blob/abc123/CONTRIBUTING.md#ai) "
        "![c](https://raw.githubusercontent.com/selim163/reel-lens-mcp/abc123/docs/pic.png)"
    )
