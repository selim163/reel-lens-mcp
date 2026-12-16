"""Release metadata stays consistent: version, PyPI name, MCP Registry entry, PyPI page, changelog
and the release workflow."""

from __future__ import annotations

import datetime
import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml  # PyYAML comes with faster-whisper (through huggingface-hub)

import reel_lens

ROOT = Path(__file__).resolve().parents[1]
SERVER = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
PYPROJECT = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
CHANGELOG = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
RELEASE = yaml.safe_load((ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8"))
CI = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
REPO = "https://github.com/selim163/reel-lens-mcp"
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


def test_changelog_has_a_dated_section_for_this_version():
    """Raising the version without moving the Unreleased entries under it fails here."""
    headings = re.findall(r"^## \[([^\]]+)\](.*)$", CHANGELOG, re.M)
    names = [name for name, _ in headings]
    versions = [name for name in names if name != "Unreleased"]
    assert names[: names.index(versions[0])] in ([], ["Unreleased"])
    for name, rest in headings:
        if name != "Unreleased":
            assert re.fullmatch(r" - \d{4}-\d{2}-\d{2}", rest), f"## [{name}] needs ' - YYYY-MM-DD'"
            datetime.date.fromisoformat(rest[3:])  # a real date
    release_notes = load_script("release_notes")
    keys = [release_notes.parse_tag(f"v{v}")[0] for v in versions]
    assert keys == sorted(keys, reverse=True) and len(set(keys)) == len(keys), "newest version first"
    assert project_field("version") in versions
    assert release_notes.section(CHANGELOG, project_field("version")).strip()
    # Every heading links to its own changes; the release notes use the first link for a name.
    expected = {versions[-1]: f"{REPO}/releases/tag/v{versions[-1]}"}
    expected |= {new: f"{REPO}/compare/v{old}...v{new}" for new, old in zip(versions, versions[1:])}
    if "Unreleased" in names:
        expected["Unreleased"] = f"{REPO}/compare/v{versions[0]}...HEAD"
    links = dict(reversed(re.findall(r"^\[([^\]]+)\]: (\S+)$", CHANGELOG, re.M)))
    assert links == expected


def test_release_notes_come_from_the_changelog(tmp_path):
    release_notes = load_script("release_notes")
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(
        "# Changelog\n\n## [Unreleased]\n\n## [1.2.0] - 2027-01-02\n\n### Fixed\n\n- A thing. #7\n\n"
        "## [1.1.0] - 2027-01-01\n\n- Older.\n\n## [1.0.0] - 2026-12-31\n\n"
        f"[Unreleased]: {REPO}/compare/v1.2.0...HEAD\n[1.2.0]: {REPO}/compare/v1.1.0...v1.2.0\n"
        f"[1.1.0]: {REPO}/releases/tag/v1.1.0\n",
        encoding="utf-8",
    )
    tags = tmp_path / "tags.txt"
    tags.write_text("v1.1.0\nv0.9.0\n", encoding="utf-8")
    notes = tmp_path / "out" / "notes.md"
    none = tmp_path / "changelog.d"  # entries waiting in the checkout don't belong to this changelog
    args = ["--notes", str(notes), "--changelog", str(changelog), "--existing", str(tags), "--entries", str(none)]
    assert release_notes.main(["v1.2.0", *args]) == 0
    assert notes.read_text(encoding="utf-8") == (
        f"### Fixed\n\n- A thing. #7\n\nFull changelog: {REPO}/compare/v1.1.0...v1.2.0\n"
    )
    assert release_notes.main(["v1.1.0", *args]) == 0
    assert notes.read_text(encoding="utf-8") == f"- Older.\n\nFull changelog: {REPO}/releases/tag/v1.1.0\n"
    for tag in ("1.2.0", "v1.2", "v１.2.0", "v1.2.0.post1", "v1.2.0-rc1", f"v1.2.{'9' * 10}"):
        with pytest.raises(ValueError, match="is not vX.Y.Z"):
            release_notes.parse_tag(tag)
    # No section, an empty one, no "v", not three numbers: no notes, so no release.
    for tag in ("v1.3.0", "v1.0.0", "1.2.0", "v1.2", "v１.2.0", "v1.2.0.post1", f"v1.2.{'9' * 5000}"):
        with pytest.raises(SystemExit, match="release_notes: "):
            release_notes.main([tag, *args])


def test_release_notes_print_the_latest_choice(tmp_path, capsys):
    release_notes = load_script("release_notes")
    notes = tmp_path / "notes.md"
    none = tmp_path / "changelog.d"
    assert release_notes.main([f"v{project_field('version')}", "--notes", str(notes), "--entries", str(none)]) == 0
    assert capsys.readouterr().out == "prerelease=false\nlatest=true\n"
    assert notes.read_text(encoding="utf-8").strip()


def test_release_notes_refuse_while_changelog_entries_wait(tmp_path, capsys):
    """A change whose line still sits in changelog.d/ would go out without it (scripts/changelog.py)."""
    release_notes = load_script("release_notes")
    entries, notes = tmp_path / "changelog.d", tmp_path / "notes.md"
    entries.mkdir()
    (entries / "README.md").write_text("How to write an entry.\n", encoding="utf-8")
    (entries / ".gitkeep").write_text("", encoding="utf-8")
    args = [f"v{project_field('version')}", "--notes", str(notes), "--entries", str(entries)]
    assert release_notes.main(args) == 0  # the folder's own files are no entries
    (entries / "faster-frames.changed.md").write_text("- Faster.\n", encoding="utf-8")
    notes.unlink()
    with pytest.raises(SystemExit, match=r"changelog.d/ still holds 1 entries .*\(faster-frames.changed.md\)"):
        release_notes.main(args)
    assert not notes.exists()


@pytest.mark.parametrize(
    ("tag", "existing", "latest", "prerelease"),
    [
        ("v0.5.0", ["v0.4.0", "v0.3.0", "v0.2.0", "v0.1.0"], True, False),
        ("v0.5.0", [], True, False),
        ("v0.10.0", ["v0.9.0"], True, False),  # numbers, not text: 10 > 9
        ("v0.4.1", ["v0.5.0", "v0.4.0"], False, False),  # a fix for an older version
        ("v0.5.0", ["v0.5.0", "v0.4.0"], True, False),  # a re-run sees its own release
        ("v0.5.0rc1", ["v0.4.0"], False, True),
        ("v0.5.0", ["v0.5.0rc1", "v0.4.0"], True, False),
        ("v0.5.0", ["v0.6.0b1", "v0.4.0"], True, False),  # pre-releases never hold Latest
        ("v0.5.0", ["nightly", "v0.4.0"], True, False),  # other tag names are ignored
        ("v0.5.0", ["v９.0.0", "v0.4.0"], True, False),  # so are non-ASCII digits
        ("v0.5.0", [f"v{'9' * 5000}.0.0", "v0.4.0"], True, False),  # and numbers no version has
    ],
)
def test_only_the_highest_final_version_becomes_latest(tag, existing, latest, prerelease):
    release_notes = load_script("release_notes")
    assert release_notes.is_latest(tag, existing) is latest
    assert release_notes.parse_tag(tag)[1] is prerelease


def test_release_workflow_prepares_everything_before_it_publishes():
    assert RELEASE[True] == {"push": {"tags": ["v*"]}}  # PyYAML reads the key `on` as True
    jobs = RELEASE["jobs"]
    # ci -> prepare (notes, SBOM) -> attest -> pypi -> github-release and mcp-registry. A job runs
    # only when every job it needs succeeded, unless `if:` or `continue-on-error` say otherwise.
    assert jobs["prepare"]["needs"] == "ci" and jobs["attest"]["needs"] == "prepare"
    assert jobs["pypi"]["needs"] == "attest" and jobs["mcp-registry"]["needs"] == "pypi"
    assert set(jobs["github-release"]["needs"]) == {"prepare", "pypi"}
    for job in jobs.values():
        assert "if" not in job and "continue-on-error" not in job
        assert not any("if" in step or "continue-on-error" in step for step in job.get("steps", []))

    prepare = jobs["prepare"]
    assert prepare["permissions"] == {"contents": "read"}  # it installs uv from PyPI: no signing rights
    assert prepare["outputs"] == {
        "latest": "${{ steps.notes.outputs.latest }}",
        "prerelease": "${{ steps.notes.outputs.prerelease }}",
    }
    (notes,) = [step for step in prepare["steps"] if step.get("id") == "notes"]
    assert '--existing "$RUNNER_TEMP/tags.txt" -- "$TAG" >> "$GITHUB_OUTPUT"' in notes["run"]
    (sbom,) = [step for step in prepare["steps"] if "uv export" in step.get("run", "")]
    # The server's dependencies as locked: no extras, groups or dev tools (`--only-dev` gave 0).
    assert sbom["run"].splitlines()[-1].strip() == (
        "uv export --quiet --frozen --preview-features sbom-export --format cyclonedx1.5"
        ' --output-file "release/reel-lens-mcp-${TAG#v}-sbom.cdx.json"'
    )

    # OIDC tokens only where they are needed, and where signing happens, only GitHub's own two actions.
    signers = {name for name, job in jobs.items() if job.get("permissions", {}).get("id-token") == "write"}
    assert signers == {"attest", "pypi", "mcp-registry"} and "id-token" not in RELEASE.get("permissions", {})
    attest = jobs["attest"]
    assert attest["permissions"] == {"contents": "read", "id-token": "write", "attestations": "write"}
    for step in attest["steps"]:
        assert set(step) <= {"name", "uses", "with"}
        assert step["uses"].split("@")[0] in {"actions/download-artifact", "actions/attest"}

    # actions/attest fails only when no pattern matches, so a missing download would ship a file
    # unattested: both jobs fetch the same artifacts into the same folders.
    def downloads(job):
        return {s["with"]["name"]: s["with"]["path"] for s in job["steps"] if "download-artifact@" in s.get("uses", "")}

    assert downloads(attest) == downloads(jobs["github-release"]) == {"dist": "dist/", "mcpb": "mcpb/", "release": "release/"}
    (sign,) = [step for step in attest["steps"] if step["uses"].startswith("actions/attest@")]
    attested = set(sign["with"]["subject-path"].split())
    assert attested == {"dist/*", "mcpb/reel-lens.mcpb", "release/*.cdx.json"}

    (create,) = [step for step in jobs["github-release"]["steps"] if "gh release create" in step.get("run", "")]
    args = create["run"].split()
    assert args[:4] == ["gh", "release", "create", '"$TAG"']
    assert set(args[4 : args.index("--repo")]) == attested  # every file of the release is attested
    assert "--notes-file" in args and args[args.index("--notes-file") + 1] == "release/notes.md"
    assert "--generate-notes" not in args
    assert '--latest="$LATEST"' in args and '--prerelease="$PRERELEASE"' in args
    assert create["env"]["LATEST"] == "${{ needs.prepare.outputs.latest }}"
    assert create["env"]["PRERELEASE"] == "${{ needs.prepare.outputs.prerelease }}"


def test_pypi_page_links():
    import tomllib

    urls = tomllib.loads(PYPROJECT)["project"]["urls"]
    assert set(urls) == {"Homepage", "Documentation", "Changelog", "Source", "Issues", "Funding"}
    assert urls["Changelog"] == f"{REPO}/blob/main/CHANGELOG.md"
    funding = yaml.safe_load((ROOT / ".github" / "FUNDING.yml").read_text(encoding="utf-8"))
    assert urls["Funding"] == f"https://github.com/sponsors/{funding['github']}"
    assert all(url.startswith(REPO) for name, url in urls.items() if name != "Funding")


def test_python_classifiers_name_only_versions_ci_tests():
    import tomllib

    classifiers = tomllib.loads(PYPROJECT)["project"]["classifiers"]
    named = {c.rsplit(" :: ", 1)[1] for c in classifiers if re.fullmatch(r"Programming Language :: Python :: 3\.\d+", c)}
    tested = set(CI["jobs"]["test"]["strategy"]["matrix"]["python"])
    assert named and named <= tested
