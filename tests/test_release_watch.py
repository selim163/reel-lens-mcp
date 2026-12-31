"""The release watch (scripts/release_watch.py, .github/workflows/release-watch.yml).

Every test builds a made-up world that matches .github/release-watch/expected.json, changes one
thing in it and checks that exactly the finding for that change comes back. A fake stands in for
GitHub, PyPI, the MCP Registry and gh; its gh checks an attestation the way gh does: each flag the
watch passes narrows what counts, so a weaker command lets a forged attestation through.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import http.client
import importlib.util
import io
import itertools
import json
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import undisturbed

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release_watch", ROOT / "scripts" / "release_watch.py")
watch = importlib.util.module_from_spec(spec)
sys.modules["release_watch"] = watch
spec.loader.exec_module(watch)

REPO = "selim163/reel-lens-mcp"
LISTED = json.loads(watch.EXPECTED.read_text(encoding="utf-8"))
EXPECTED = {**LISTED, "tag_rulesets": None}  # most tests: no tag ruleset; with_ruleset() adds a made-up one
NOW = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
WORKFLOW = f"{REPO}/.github/workflows/release.yml"
NEW = "99.0.0"  # a number no release has, so the tests hold once the next one is listed
NEW_COMMIT = "a" * 40
RULESET = {
    "id": 4242,
    "name": "Release tags",
    "target": "tag",
    "enforcement": "active",
    "conditions": {"ref_name": {"include": ["~ALL"], "exclude": []}},
    "rules": [{"type": "creation"}, {"type": "update"}, {"type": "deletion"}],
    "updated_at": "2026-12-16T10:00:00Z",
    "current_user_can_bypass": "never",
}
FOREIGN = "@everyone [click](https://evil.example) ` $(id)"


class Frozen(datetime):
    """The watch's clock in every test. main() asks datetime.now(UTC), and the made-up world is dated
    around NOW: with the real clock, the gate's last run in world() was more than five hours old from
    2026-12-16 16:00 UTC on, and a test of main() found the gate stalled."""

    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz) if tz is not None else NOW.replace(tzinfo=None)


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    monkeypatch.setattr(watch, "datetime", Frozen)


def server(version: str) -> dict:
    return {"name": EXPECTED["registry_name"], "version": version,
            "packages": [{"registryType": "pypi", "identifier": "reel-lens-mcp", "version": version}]}


def encoded(data: dict) -> dict:
    return {"content": base64.b64encode(json.dumps(data).encode()).decode()}


def url(version: str, name: str) -> str:
    return f"https://github.com/{REPO}/releases/download/v{version}/{name}"


class FakeWeb:
    """GitHub (by API path), PyPI, the registry, release downloads and gh, all in memory."""

    def __init__(self):
        self.repo, self.token = REPO, "made-up-token"
        self.api: dict[str, object] = {}
        self.pypi_data: dict = {"meta": {"api-version": "1.4"}, "versions": [], "files": []}
        self.registry_entries: list[dict] = []
        self.files: dict[str, bytes] = {}
        self.attestations: list[dict] = []  # what each signed statement says
        self.release_attested: set[str] = set()
        self.gh_calls: list[list[str]] = []
        self.posted: list[dict] = []
        self.post_works = True
        self.gh_runs = True
        self.reads_left: int | None = None  # how many reads and gh calls fit in the budget; None: all

    def tick(self, source):
        if self.reads_left is not None:
            if self.reads_left <= 0:
                raise watch.OutOfTime(source)
            self.reads_left -= 1

    def github(self, path, source):
        self.tick(source)
        if path not in self.api:
            raise LookupError(source)
        value = self.api[path]
        if isinstance(value, Exception):
            raise value
        return copy.deepcopy(value)

    def pypi(self):
        self.tick("pypi")
        if isinstance(self.pypi_data, Exception):
            raise self.pypi_data
        return copy.deepcopy(self.pypi_data)

    def registry(self, name):
        assert name == EXPECTED["registry_name"]
        self.tick("registry")
        if isinstance(self.registry_entries, Exception):
            raise self.registry_entries
        return copy.deepcopy(self.registry_entries)

    def download(self, link, folder, name):
        self.tick("asset")
        if link not in self.files:
            raise watch.ReadError("asset")
        path = folder / name
        path.write_bytes(self.files[link])
        return path

    def post_issue(self, title, body, assignee):
        self.posted.append({"title": title, "body": body, "assignee": assignee})
        return self.post_works

    def run_gh(self, args):
        self.tick("attestations")
        self.gh_calls.append(list(args))
        if not self.gh_runs:
            return -1
        if args[:2] == ["release", "verify"]:
            return 0 if args[2:] == [args[2], "--repo", REPO] and args[2] in self.release_attested else 1
        assert args[:2] == ["attestation", "verify"]
        sha = hashlib.sha256(Path(args[2]).read_bytes()).hexdigest()
        flags, rest = {}, args[3:]
        while rest:
            if rest[0] == "--deny-self-hosted-runners":
                flags[rest.pop(0)] = True
            else:
                flags[rest[0]] = rest[1]
                rest = rest[2:]
        if flags.get("--repo") != REPO:
            return 1
        for statement in self.attestations:
            if (statement["sha256"] == sha and statement["repo"] == REPO
                    and flags.get("--signer-workflow", statement["workflow"]) == statement["workflow"]
                    and flags.get("--source-ref", statement["ref"]) == statement["ref"]
                    and flags.get("--source-digest", statement["commit"]) == statement["commit"]
                    and not (flags.get("--deny-self-hosted-runners") and statement["self_hosted"])):
                return 0
        return 1


def world() -> FakeWeb:
    """Everything as expected.json says, before any tag ruleset exists (setup guide part C)."""
    web = FakeWeb()
    releases, refs = [], []
    for version, want in EXPECTED["releases"].items():
        releases.append({
            "id": want["id"], "tag_name": f"v{version}", "name": f"v{version}", "body": "notes", "draft": False,
            "prerelease": False, "immutable": watch.vkey(version) >= watch.vkey(EXPECTED["immutable_from"]),
            "author": {"login": "github-actions[bot]"}, "published_at": "2026-12-05T12:37:40Z",
            "assets": [{"name": n, "digest": f"sha256:{h}", "browser_download_url": url(version, n)}
                       for n, h in want["files"].items()],
        })
        refs.append({"ref": f"refs/tags/v{version}", "object": {"sha": want["commit"], "type": "commit"}})
        web.api[f"compare/heads/main...{want['commit']}"] = {"status": "behind"}
        web.api[f"contents/server.json?ref={want['commit']}"] = encoded(server(version))
        for name, sha in want["files"].items():
            if name.endswith((".whl", ".tar.gz")):
                web.pypi_data["files"].append({"filename": name, "hashes": {"sha256": sha}, "yanked": False})
        web.pypi_data["versions"].append(version)
        web.registry_entries.append({"server": server(version), "_meta": {
            "io.modelcontextprotocol.registry/official": {"status": "active", "isLatest": False}}})
    web.registry_entries[-1]["_meta"]["io.modelcontextprotocol.registry/official"]["isLatest"] = True
    web.api["releases?per_page=100&page=1"] = list(reversed(releases))
    web.api["releases/latest"] = releases[-1]
    web.api["git/matching-refs/tags"] = refs
    web.api["rulesets?per_page=100"] = []
    web.api["actions/workflows/gate.yml"] = {"state": "active"}
    web.api["actions/workflows/gate.yml/runs?per_page=1&event=schedule&status=completed"] = {
        "workflow_runs": [{"created_at": (NOW - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"), "conclusion": "success"}]}
    return web


def release_of(web, version):
    (release,) = [r for r in web.api["releases?per_page=100&page=1"] if r["tag_name"] == f"v{version}"]
    return release


def add_release(web, version=NEW, commit=NEW_COMMIT, *, prerelease=False) -> dict:
    """A new release exactly as release.yml makes it, with everything that proves its origin."""
    names = sorted(watch.release_files(version))
    assets = []
    for name in names:
        data = f"made-up {name}".encode()
        sha = hashlib.sha256(data).hexdigest()
        web.files[url(version, name)] = data
        assets.append({"name": name, "digest": f"sha256:{sha}", "browser_download_url": url(version, name)})
        web.attestations.append({"sha256": sha, "repo": REPO, "workflow": WORKFLOW, "ref": f"refs/tags/v{version}",
                                 "commit": commit, "self_hosted": False})
        if name in watch.pypi_names(version):
            web.pypi_data["files"].append({"filename": name, "hashes": {"sha256": sha}, "yanked": False})
    release = {"id": 999, "tag_name": f"v{version}", "name": f"v{version}", "body": "notes", "draft": False,
               "prerelease": prerelease, "immutable": True, "author": {"login": "github-actions[bot]"}, "assets": assets,
               "created_at": (NOW - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),  # GitHub: the commit's date
               "published_at": (NOW - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")}
    web.api["releases?per_page=100&page=1"].insert(0, release)
    web.api["git/matching-refs/tags"].append({"ref": f"refs/tags/v{version}", "object": {"sha": commit, "type": "commit"}})
    web.api[f"compare/heads/main...{commit}"] = {"status": "behind"}
    web.api[f"contents/server.json?ref={commit}"] = encoded(server(version))
    web.release_attested.add(f"v{version}")
    web.pypi_data["versions"].append(version)
    for entry in web.registry_entries:
        entry["_meta"]["io.modelcontextprotocol.registry/official"]["isLatest"] = False
    web.registry_entries.append({"server": server(version), "_meta": {
        "io.modelcontextprotocol.registry/official": {"status": "active", "isLatest": True}}})
    if not prerelease:
        web.api["releases/latest"] = release
    return release


def with_ruleset(web, expected=None) -> dict:
    web.api["rulesets?per_page=100"] = [{"id": RULESET["id"], "name": RULESET["name"], "target": "tag"},
                                        {"id": 7, "name": "main", "target": "branch"}]
    web.api[f"rulesets/{RULESET['id']}"] = copy.deepcopy(RULESET)
    expected = copy.deepcopy(expected or EXPECTED)
    expected["tag_rulesets"] = {str(RULESET["id"]): {k: v for k, v in RULESET.items() if k in watch.RULESET_FIELDS}}
    return expected


def run(web, expected=None) -> list[dict]:
    return watch.check(web, expected or EXPECTED, NOW)


def stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def codes(findings) -> list[str]:
    return [f["code"] for f in findings]


def alarms(findings) -> list[str]:
    return [f["code"] for f in findings if f["alarm"]]


# The expected file itself


def test_expected_lists_the_releases_as_measured():
    """Measured through the GitHub API and PyPI (0.1.0 to 0.5.0 on 2026-12-16, 0.5.1 on 2026-12-17,
    0.5.2 on 2026-12-22, 0.5.3 on 2026-12-23, 0.6.0 on 2026-12-30): wheel and sdist each, the extension since
    0.4.0, the SBOM since 0.5.0, every wheel and sdist the same on PyPI, tags pointing to the commits below."""
    releases = EXPECTED["releases"]
    assert list(releases) == ["0.1.0", "0.2.0", "0.3.0", "0.4.0", "0.5.0", "0.5.1", "0.5.2", "0.5.3", "0.6.0"]
    for version, want in releases.items():
        assert watch.VALUE["commit"].fullmatch(want["commit"])
        assert watch.pypi_names(version) <= set(want["files"]) <= watch.release_files(version)
        assert all(watch.VALUE["sha256"].fullmatch(sha) for sha in want["files"].values())
    assert "reel-lens.mcpb" in releases["0.4.0"]["files"]
    assert releases["0.4.0"]["commit"] == "71cd81b123ad80500426afc111b16178a4fff8bd"
    assert releases["0.4.0"]["files"]["reel-lens.mcpb"] == "2c318ce26b5f316858203f60957883f651cb68eef831cb4971d3a6d1cae7980d"
    assert set(releases["0.5.0"]["files"]) == watch.release_files("0.5.0")
    assert releases["0.5.0"]["id"] == 485262542
    assert releases["0.5.0"]["commit"] == "df8640f506f452314e5887af1d3c3a47ae790172"
    assert releases["0.5.0"]["files"]["reel_lens_mcp-0.5.0-py3-none-any.whl"] == (
        "607fd411344f5aaadae43855fe7400a8db8c617b7b399fd06f10385f6d520487")
    assert set(releases["0.5.1"]["files"]) == watch.release_files("0.5.1")
    assert releases["0.5.1"]["id"] == 486911239
    assert releases["0.5.1"]["commit"] == "9788a2355fb1e543824d841f28a43f73ce026ed0"
    assert releases["0.5.1"]["files"]["reel_lens_mcp-0.5.1-py3-none-any.whl"] == (
        "163cb89680a554777cd9dabfdc57ebd72318d7fdfc439d828812495d33aeb0d3")
    assert set(releases["0.5.2"]["files"]) == watch.release_files("0.5.2")
    assert releases["0.5.2"]["id"] == 493336608
    assert releases["0.5.2"]["commit"] == "85f7a29e131180d459d50d7e656afd091d479517"
    assert releases["0.5.2"]["files"]["reel_lens_mcp-0.5.2-py3-none-any.whl"] == (
        "f727a524e8009644650f03f381f28bf14bdf66cbb6356fe97257731a1290440c")
    assert set(releases["0.5.3"]["files"]) == watch.release_files("0.5.3")
    assert releases["0.5.3"]["id"] == 494945339
    assert releases["0.5.3"]["commit"] == "1a13c2c03b35720fc90dd4ab12e5886497c70849"
    assert releases["0.5.3"]["files"]["reel_lens_mcp-0.5.3-py3-none-any.whl"] == (
        "688b3743e1b2cdf517a70c3fbb692284290c038395afedbed7fae6f4e105b838")
    assert set(releases["0.6.0"]["files"]) == watch.release_files("0.6.0")
    assert releases["0.6.0"]["id"] == 504187597
    assert releases["0.6.0"]["commit"] == "c5aa57707c8c0b3f6ab2560f655989a59235104e"
    assert releases["0.6.0"]["files"]["reel_lens_mcp-0.6.0-py3-none-any.whl"] == (
        "7c33e4eb1dbd70b586d9e2a9c98be70868dd75df94856cd92bd5e19b6d3190ba")


def test_expected_names_this_repositorys_registry_entry_and_0_5_0_as_the_first_immutable_release():
    """Release immutability was on before 0.5.0 was tagged, and GitHub marks 0.5.0 immutable
    (measured 2026-12-16), so every release from 0.5.0 on must be."""
    assert EXPECTED["registry_name"] == json.loads((ROOT / "server.json").read_text(encoding="utf-8"))["name"]
    assert EXPECTED["immutable_from"] == "0.5.0"
    assert EXPECTED["immutable_from"] in EXPECTED["releases"]


def test_expected_lists_the_tag_ruleset_as_measured():
    """Measured on 2026-12-22 through the GitHub API: one ruleset for every tag, which only lets
    administrators create, move or delete one."""
    assert LISTED["tag_rulesets"] == {"30146096": {
        "name": "alle Tags",
        "target": "tag",
        "enforcement": "active",
        "conditions": {"ref_name": {"exclude": [], "include": ["refs/tags/**/*"]}},
        "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}, {"type": "creation"}, {"type": "update"}],
        "updated_at": "2026-12-21T18:27:13.848Z",
    }}
    assert tuple(LISTED["tag_rulesets"]["30146096"]) == watch.RULESET_FIELDS


def test_release_files_are_what_release_yml_uploads():
    text = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert 'gh release create "$TAG" dist/* mcpb/reel-lens.mcpb release/*.cdx.json' in text
    assert 'release/reel-lens-mcp-${TAG#v}-sbom.cdx.json' in text
    assert watch.release_files("0.5.0") == {"reel_lens_mcp-0.5.0-py3-none-any.whl", "reel_lens_mcp-0.5.0.tar.gz",
                                            "reel-lens.mcpb", "reel-lens-mcp-0.5.0-sbom.cdx.json"}


# Everything as expected


def test_everything_as_expected_gives_only_the_note_on_the_missing_tag_ruleset():
    assert run(world()) == [watch.finding("ruleset_none")]


def test_with_the_tag_ruleset_listed_everything_as_expected_gives_nothing():
    web = world()
    assert run(web, with_ruleset(web)) == []


# Known releases


def test_a_replaced_file_is_an_alarm():
    web = world()
    release_of(web, "0.4.0")["assets"][0]["digest"] = "sha256:" + "0" * 64
    assert alarms(run(web)) == ["asset_changed"]
    assert run(web)[0]["values"] == {"version": "0.4.0", "file": "reel-lens.mcpb", "sha256": "0" * 64}


def test_a_file_without_a_digest_counts_as_replaced():
    web = world()
    del release_of(web, "0.4.0")["assets"][0]["digest"]
    assert alarms(run(web)) == ["asset_changed"]


def test_a_digest_of_another_kind_counts_as_replaced():
    web = world()
    asset = release_of(web, "0.4.0")["assets"][0]
    asset["digest"] = "md5:" + asset["digest"].removeprefix("sha256:")
    assert alarms(run(web)) == ["asset_changed"]


def test_a_missing_or_added_file_is_an_alarm():
    web = world()
    assets = release_of(web, "0.3.0")["assets"]
    assets.pop()
    assets.append({"name": "reel-lens.mcpb", "digest": "sha256:" + "1" * 64, "browser_download_url": url("0.3.0", "x")})
    findings = run(web)
    assert sorted(alarms(findings)) == ["asset_added", "asset_missing"]
    assert [f["values"] for f in findings if f["code"] == "asset_added"] == [{"version": "0.3.0", "file": "reel-lens.mcpb"}]


def test_an_added_file_whose_name_release_yml_never_uses_is_not_repeated():
    """Its name was chosen by whoever added it; GitHub would turn www.evil.example into a link."""
    web = world()
    release_of(web, "0.4.0")["assets"].append(
        {"name": "www.evil.example", "digest": "sha256:" + "1" * 64, "browser_download_url": url("0.4.0", "x")})
    findings = run(web)
    assert alarms(findings) == ["asset_added"]
    assert findings[0]["values"] == {"version": "0.4.0", "file": "?"}


def test_a_replaced_release_is_an_alarm():
    web = world()
    release_of(web, "0.2.0")["id"] = 1
    assert alarms(run(web)) == ["release_replaced"]


def test_a_deleted_release_is_an_alarm_and_so_are_its_pypi_and_registry_versions():
    web = world()
    web.api["releases?per_page=100&page=1"].remove(release_of(web, "0.1.0"))
    assert alarms(run(web)) == ["release_missing", "pypi_without_release", "registry_without_release"]


def test_a_draft_counts_as_gone():
    web = world()
    release_of(web, "0.1.0")["draft"] = True
    assert alarms(run(web)) == ["release_missing", "pypi_without_release", "registry_without_release"]


def test_a_final_release_marked_as_a_pre_release_is_an_alarm():
    """GitHub's "Latest" skips pre-releases, so marking 0.4.0 moves the README download link."""
    web = world()
    release_of(web, "0.4.0")["prerelease"] = True
    web.api["releases/latest"] = release_of(web, "0.3.0")
    assert "release_flag" in alarms(run(web))


def test_a_moved_or_deleted_tag_is_an_alarm():
    web = world()
    refs = web.api["git/matching-refs/tags"]
    refs[0]["object"]["sha"] = "b" * 40
    refs.pop()
    findings = run(web)
    assert sorted(alarms(findings)) == ["tag_missing", "tag_moved"]
    assert {"version": "0.1.0", "commit": "b" * 40} in [f["values"] for f in findings]


def test_an_annotated_tag_counts_by_the_commit_it_names():
    web = world()
    ref = web.api["git/matching-refs/tags"][3]
    commit = ref["object"]["sha"]
    ref["object"] = {"sha": "c" * 40, "type": "tag"}
    web.api[f"git/tags/{'c' * 40}"] = {"object": {"sha": commit, "type": "commit"}}
    assert alarms(run(web)) == []
    web.api[f"git/tags/{'c' * 40}"] = {"object": {"sha": "d" * 40, "type": "commit"}}
    assert alarms(run(web)) == ["tag_moved"]


def test_a_tag_with_another_name_is_an_alarm():
    web = world()
    web.api["git/matching-refs/tags"].append({"ref": "refs/tags/latest", "object": {"sha": "e" * 40, "type": "commit"}})
    assert alarms(run(web)) == ["tag_unknown"]


@pytest.mark.parametrize("tag", ["v0.4.0x", "v0.4.0.1", "v0.5.0-evil", "v0.5.0rc1x", "V0.5.0", "0.5.0"])
def test_a_tag_that_only_starts_like_a_version_is_an_alarm(tag):
    web = world()
    web.api["git/matching-refs/tags"].append({"ref": f"refs/tags/{tag}", "object": {"sha": "b" * 40, "type": "commit"}})
    assert alarms(run(web)) == ["tag_unknown"]


@pytest.mark.parametrize("tag", ["v0.4.0x", "v0.5.0.1", "v0.5.0-evil", "v0.5.0rc1x"])
def test_a_release_whose_tag_only_starts_like_a_version_is_an_alarm(tag):
    web = world()
    web.api["releases?per_page=100&page=1"].insert(
        0, {"id": 7, "tag_name": tag, "draft": False, "prerelease": False, "author": {"login": "github-actions[bot]"},
            "assets": []})
    assert alarms(run(web)) == ["release_unknown_tag"]


def test_a_new_tag_on_main_without_a_release_is_a_note():
    """release.yml makes the GitHub release after PyPI, which waits for the maintainer's approval."""
    web = world()
    web.api["git/matching-refs/tags"].append({"ref": f"refs/tags/v{NEW}", "object": {"sha": NEW_COMMIT, "type": "commit"}})
    web.api[f"compare/heads/main...{NEW_COMMIT}"] = {"status": "identical"}
    assert codes(run(web)) == ["tag_pending", "ruleset_none"]


def test_a_new_tag_off_main_is_an_alarm():
    web = world()
    web.api["git/matching-refs/tags"].append({"ref": f"refs/tags/v{NEW}", "object": {"sha": NEW_COMMIT, "type": "commit"}})
    web.api[f"compare/heads/main...{NEW_COMMIT}"] = {"status": "diverged"}
    assert alarms(run(web)) == ["unknown_not_on_main"]
    web.api[f"compare/heads/main...{NEW_COMMIT}"] = {"status": "ahead"}
    assert alarms(run(web)) == ["unknown_not_on_main"]


def test_latest_must_be_the_highest_final_release():
    web = world()
    web.api["releases/latest"] = release_of(web, "0.3.0")
    assert alarms(run(web)) == ["latest_wrong"]
    del web.api["releases/latest"]
    assert alarms(run(web)) == ["latest_missing"]


def test_a_release_whose_tag_is_no_version_is_an_alarm():
    web = world()
    web.api["releases?per_page=100&page=1"].append({"id": 5, "tag_name": "nightly", "draft": False, "assets": []})
    assert alarms(run(web)) == ["release_unknown_tag"]


def test_a_listed_release_from_immutable_from_on_must_be_immutable():
    web = world()
    expected = copy.deepcopy(EXPECTED)
    expected["immutable_from"] = "0.4.0"
    assert alarms(run(web, expected)) == ["not_immutable"]
    release_of(web, "0.4.0")["immutable"] = True
    assert alarms(run(web, expected)) == []


def test_releases_are_read_page_by_page():
    web = world()
    page = web.api.pop("releases?per_page=100&page=1")
    filler = [{"id": 10_000 + i, "tag_name": f"v0.0.{i}", "draft": True, "assets": []} for i in range(100)]
    web.api["releases?per_page=100&page=1"] = filler
    web.api["releases?per_page=100&page=2"] = page
    assert alarms(run(web)) == []


# A release expected.json does not list yet


def test_a_new_release_with_full_proof_is_a_note_to_add_it():
    web = world()
    add_release(web)
    assert codes(run(web)) == ["unknown_verified", "ruleset_none"]


def test_a_new_release_with_full_proof_turns_into_an_alarm_72_hours_after_it_was_published():
    """The proof shows where its files came from, not that the maintainer wanted it: any session that
    can use the maintainer's account can approve the PyPI upload, and a green run mails nobody."""
    web = world()
    release = add_release(web)
    release["published_at"] = stamp(NOW - timedelta(hours=72) + timedelta(seconds=1))
    assert codes(run(web)) == ["unknown_verified", "ruleset_none"]
    for hours in (72, 500):
        release["published_at"] = stamp(NOW - timedelta(hours=hours))
        findings = run(web)
        assert alarms(findings) == ["unknown_unlisted"]
        assert findings[0]["values"] == {"version": NEW, "hours": str(hours)}
    assert watch.sentence(findings[0]) == (
        f"New release {NEW} passed every check but is not in .github/release-watch/expected.json 500 hours "
        "after it was published. If the maintainer made it, add it there; if not, yank it on PyPI and find out "
        "who used the account.")


@pytest.mark.parametrize("published", ["missing", None, "", "yesterday", "2026-12-16T11:00:00"])
def test_a_new_release_without_a_publication_time_with_a_zone_is_an_alarm(published):
    web = world()
    release = add_release(web)
    if published == "missing":
        del release["published_at"]
    else:
        release["published_at"] = published
    web.api["git/matching-refs/tags"].append({"ref": "refs/tags/odd", "object": {"sha": "b" * 40, "type": "commit"}})
    findings = run(web)
    assert alarms(findings) == ["read_failed", "tag_unknown"]  # and the rest of the check goes on
    assert findings[0]["values"] == {"source": "releases"}


def test_the_proof_asks_gh_for_release_yml_the_tag_and_its_commit():
    web = world()
    add_release(web)
    run(web)
    verifies = [c for c in web.gh_calls if c[:2] == ["attestation", "verify"]]
    assert len(verifies) == 4
    for call in verifies:
        assert call[3:] == ["--repo", REPO, "--signer-workflow", WORKFLOW, "--source-ref", f"refs/tags/v{NEW}",
                            "--source-digest", NEW_COMMIT, "--deny-self-hosted-runners", "--limit", "100"]
    assert ["release", "verify", f"v{NEW}", "--repo", REPO] in web.gh_calls


@pytest.mark.parametrize("change", [
    {"workflow": f"{REPO}/.github/workflows/evil.yml"},  # any workflow on any branch can sign
    {"ref": "refs/heads/evil"},
    {"ref": "refs/tags/v0.4.0"},
    {"commit": "f" * 40},
    {"self_hosted": True},
    {"repo": "someone/else"},
])
def test_an_attestation_that_does_not_name_release_yml_the_tag_and_its_commit_is_an_alarm(change):
    web = world()
    add_release(web)
    for statement in web.attestations:
        if statement["ref"] == f"refs/tags/v{NEW}":
            statement.update(change)
    findings = run(web)
    assert alarms(findings) == ["unknown_provenance"] * 4


def test_one_file_without_an_attestation_is_an_alarm_for_that_file():
    web = world()
    add_release(web)
    web.attestations.pop(0)
    findings = run(web)
    assert alarms(findings) == ["unknown_provenance"]
    assert findings[0]["values"]["file"] == sorted(watch.release_files(NEW))[0]


def test_when_gh_can_not_run_nothing_counts_as_proven():
    web = world()
    add_release(web)
    web.gh_runs = False
    assert sorted(alarms(run(web))) == ["unknown_provenance"] * 4 + ["unknown_release_attestation"]


def test_a_new_release_off_main_is_an_alarm():
    web = world()
    add_release(web)
    web.api[f"compare/heads/main...{NEW_COMMIT}"] = {"status": "diverged"}
    assert alarms(run(web)) == ["unknown_not_on_main"]


def test_a_new_release_not_made_by_github_actions_is_an_alarm():
    """release.yml signs its files before the PyPI approval, so a session could put signed files
    into a release of its own; it would be created by the maintainer's account."""
    web = world()
    release = add_release(web)
    release["author"] = {"login": "selim163"}
    assert alarms(run(web)) == ["unknown_author"]
    for author in ({}, None):
        release["author"] = author
        assert alarms(run(web)) == ["unknown_author"]
    del release["author"]
    assert alarms(run(web)) == ["unknown_author"]


def test_a_new_release_must_have_exactly_the_four_files():
    web = world()
    release = add_release(web)
    release["assets"] = [a for a in release["assets"] if not a["name"].endswith(".cdx.json")]
    assert alarms(run(web)) == ["unknown_files"]
    release["assets"].append({"name": "extra.exe", "digest": "sha256:" + "2" * 64, "browser_download_url": url(NEW, "extra.exe")})
    assert alarms(run(web)) == ["unknown_files"]


def test_a_new_release_with_one_file_more_is_an_alarm():
    """The four files release.yml makes and an install.sh beside them."""
    web = world()
    release = add_release(web)
    release["assets"].append({"name": "install.sh", "digest": "sha256:" + "2" * 64,
                              "browser_download_url": url(NEW, "install.sh")})
    assert alarms(run(web)) == ["unknown_files"]


def test_a_new_release_whose_tag_is_gone_is_an_alarm():
    web = world()
    add_release(web)
    web.api["git/matching-refs/tags"].pop()
    assert alarms(run(web)) == ["tag_missing"]


def test_a_downloaded_file_must_match_the_digest_github_lists():
    web = world()
    add_release(web)
    link = url(NEW, "reel-lens.mcpb")
    web.files[link] = b"other bytes"
    web.attestations.append({"sha256": hashlib.sha256(b"other bytes").hexdigest(), "repo": REPO, "workflow": WORKFLOW,
                             "ref": f"refs/tags/v{NEW}", "commit": NEW_COMMIT, "self_hosted": False})
    assert alarms(run(web)) == ["unknown_digest"]


def test_a_file_that_can_not_be_downloaded_is_an_alarm():
    web = world()
    add_release(web)
    del web.files[url(NEW, "reel-lens.mcpb")]
    findings = run(web)
    assert alarms(findings) == ["read_failed"]
    assert findings[0]["values"] == {"source": "asset"}


def test_a_new_release_must_be_immutable_with_githubs_release_attestation():
    web = world()
    release = add_release(web)
    release["immutable"] = False
    web.release_attested.clear()
    assert sorted(alarms(run(web))) == ["not_immutable", "unknown_release_attestation"]
    web.release_attested.add(f"v{NEW}")
    for value in ("true", 1, None):
        release["immutable"] = value
        assert alarms(run(web)) == ["not_immutable"]


def test_a_new_release_at_immutable_from_itself_must_be_immutable():
    """The boundary: immutable_from names the first release that must be immutable."""
    web = world()
    expected = copy.deepcopy(EXPECTED)
    expected["immutable_from"] = NEW
    add_release(web)["immutable"] = False
    web.release_attested.clear()
    assert sorted(alarms(run(web, expected))) == ["not_immutable", "unknown_release_attestation"]


def test_before_immutable_from_a_new_release_needs_no_release_attestation():
    web = world()
    expected = copy.deepcopy(EXPECTED)
    expected["immutable_from"] = "99.1.0"
    add_release(web)["immutable"] = False
    web.release_attested.clear()
    assert codes(run(web, expected)) == ["unknown_verified", "ruleset_none"]
    assert not [c for c in web.gh_calls if c[0] == "release"]


@pytest.mark.parametrize("change", ["missing", "other"])
def test_wheel_and_sdist_of_a_new_release_must_be_the_same_on_pypi(change):
    """PyPI takes files only from release.yml in the environment pypi, which waits for the
    maintainer: the same files on PyPI prove that approval."""
    web = world()
    add_release(web)
    (wheel,) = [f for f in web.pypi_data["files"] if f["filename"] == f"reel_lens_mcp-{NEW}-py3-none-any.whl"]
    if change == "missing":
        web.pypi_data["files"].remove(wheel)
    else:
        wheel["hashes"]["sha256"] = "3" * 64
    findings = run(web)
    assert "unknown_pypi" in alarms(findings)
    assert {"version": NEW, "file": f"reel_lens_mcp-{NEW}-py3-none-any.whl"} in [f["values"] for f in findings]


def test_a_new_release_whose_registry_entry_differs_from_server_json_is_an_alarm():
    web = world()
    add_release(web)
    web.registry_entries[-1]["server"]["packages"][0]["identifier"] = "other-package"
    assert alarms(run(web)) == ["unknown_registry"]


@pytest.mark.parametrize("break_it", ["author", "attestation", "pypi", "main"])
def test_a_new_release_that_fails_a_check_gets_no_note_that_every_check_passed(break_it):
    web = world()
    release = add_release(web)
    if break_it == "author":
        release["author"] = {"login": "someone"}
    elif break_it == "attestation":
        web.attestations.clear()
    elif break_it == "pypi":
        web.pypi_data["files"] = [f for f in web.pypi_data["files"] if NEW not in f["filename"]]
    else:
        web.api[f"compare/heads/main...{NEW_COMMIT}"] = {"status": "diverged"}
    assert "unknown_verified" not in codes(run(web))


def test_a_new_pre_release_with_full_proof_is_a_note_and_does_not_move_latest():
    web = world()
    add_release(web, "99.0.0rc1", prerelease=True)
    assert codes(run(web)) == ["unknown_verified", "ruleset_none"]
    release_of(web, "99.0.0rc1")["prerelease"] = False
    assert "release_flag" in alarms(run(web))


# PyPI


def test_a_version_on_pypi_without_a_release_is_an_alarm():
    web = world()
    name = f"reel_lens_mcp-{NEW}.tar.gz"
    web.pypi_data["files"].append({"filename": name, "hashes": {"sha256": "4" * 64}, "yanked": False})
    web.pypi_data["versions"].append(NEW)
    assert sorted(alarms(run(web))) == ["pypi_files", "pypi_without_release"]


def test_a_listed_versions_files_on_pypi_must_stay_as_expected():
    web = world()
    web.pypi_data["files"][0]["hashes"]["sha256"] = "5" * 64
    assert alarms(run(web)) == ["pypi_files"]
    web = world()
    web.pypi_data["files"] = [f for f in web.pypi_data["files"] if "0.2.0" not in f["filename"]]
    assert alarms(run(web)) == ["pypi_files"]
    web = world()
    web.pypi_data["files"].append({"filename": "reel_lens_mcp-0.2.0-cp313-cp313-win_amd64.whl",
                                   "hashes": {"sha256": "6" * 64}, "yanked": False})
    assert "pypi_odd_file" in alarms(run(web))


def test_a_yanked_version_is_a_note():
    web = world()
    for item in web.pypi_data["files"]:
        if "0.1.0" in item["filename"]:
            item["yanked"] = "broken"
    assert codes(run(web)) == ["pypi_yanked", "ruleset_none"]


def test_pypi_that_can_not_be_read_or_understood_is_an_alarm():
    for broken in (watch.ReadError("pypi"), LookupError("pypi")):
        web = world()
        web.pypi_data = broken
        findings = run(web)
        assert alarms(findings) == ["read_failed"] and findings[0]["values"] == {"source": "pypi"}
    web = world()
    del web.pypi_data["files"]
    assert alarms(run(web)) == ["read_failed"]


@pytest.mark.parametrize("name", ["reel_lens_mcp-0.4.0.tar.gz.asc", "reel_lens_mcp-0.4.0-py3-none-any.whl.zip",
                                  "reel_lens_mcp-0.4.0-cp313-cp313-win_amd64.whl"])
def test_a_pypi_file_that_only_starts_like_a_release_file_is_an_alarm(name):
    web = world()
    web.pypi_data["files"].append({"filename": name, "hashes": {"sha256": "5" * 64}, "yanked": False})
    assert alarms(run(web)) == ["pypi_odd_file"]


# MCP Registry


def test_a_registry_version_without_a_release_is_an_alarm():
    web = world()
    web.registry_entries.append({"server": server("9.9.9"), "_meta": {
        "io.modelcontextprotocol.registry/official": {"status": "active", "isLatest": False}}})
    assert alarms(run(web)) == ["registry_without_release"]


def test_a_registry_entry_that_differs_from_server_json_at_its_tag_is_an_alarm():
    web = world()
    web.registry_entries[1]["server"]["packages"][0]["registryType"] = "npm"
    assert alarms(run(web)) == ["registry_differs"]


def test_a_registry_entry_that_is_not_active_is_a_note():
    web = world()
    web.registry_entries[0]["_meta"]["io.modelcontextprotocol.registry/official"]["status"] = "deprecated"
    assert codes(run(web)) == ["registry_status", "ruleset_none"]


def test_the_registry_must_mark_the_highest_release_as_latest():
    web = world()
    for entry in web.registry_entries:
        entry["_meta"]["io.modelcontextprotocol.registry/official"]["isLatest"] = entry["server"]["version"] == "0.3.0"
    assert alarms(run(web)) == ["registry_latest"]
    for entry in web.registry_entries:
        entry["_meta"]["io.modelcontextprotocol.registry/official"]["isLatest"] = False
    assert alarms(run(web)) == ["registry_latest"]


def test_a_registry_that_can_not_be_read_or_understood_is_an_alarm():
    web = world()
    web.registry_entries = watch.ReadError("registry")
    assert alarms(run(web)) == ["read_failed"]
    web = world()
    del web.registry_entries[0]["_meta"]
    assert alarms(run(web)) == ["read_failed"]


# Tag rulesets


def test_before_the_tag_ruleset_is_listed_a_ruleset_is_a_note():
    web = world()
    with_ruleset(web)
    assert codes(run(web)) == ["ruleset_unlisted"]


@pytest.mark.parametrize("field, value", [
    ("enforcement", "disabled"),
    ("enforcement", "evaluate"),
    ("rules", [{"type": "deletion"}]),
    ("conditions", {"ref_name": {"include": ["refs/tags/v*"], "exclude": []}}),
    ("updated_at", "2026-12-17T00:00:00Z"),
    ("name", "Other"),
])
def test_a_changed_tag_ruleset_is_an_alarm(field, value):
    """The workflow's token can't read a ruleset's bypass list; assumed, not measured: any edit of
    the ruleset, its bypass list included, changes updated_at."""
    web = world()
    expected = with_ruleset(web)
    web.api[f"rulesets/{RULESET['id']}"][field] = value
    findings = run(web, expected)
    assert alarms(findings) == ["ruleset_changed"]
    assert findings[0]["values"] == {"id": str(RULESET["id"]), "field": field}


@pytest.mark.parametrize("text, same", [
    ("2026-12-16T11:00:00.000+01:00", True),
    ("2026-12-16T19:00:00+09:00", True),
    ("2026-12-16T10:00:00+01:00", False),
    ("2026-12-16T10:00:00", False),
    ("soon", False),
    (None, False),
])
def test_the_time_of_a_tag_ruleset_counts_as_a_moment(text, same):
    """GitHub writes a ruleset's times in the time zone of the request's Time-Zone header, or else of
    the account (measured 2026-12-22: `18:27:13.848Z` and `19:27:13.848+01:00` for one moment)."""
    web = world()
    expected = with_ruleset(web)
    web.api[f"rulesets/{RULESET['id']}"]["updated_at"] = text
    assert alarms(run(web, expected)) == ([] if same else ["ruleset_changed"])


def test_a_deleted_or_added_tag_ruleset_is_an_alarm_and_branch_rulesets_are_ignored():
    web = world()
    expected = with_ruleset(web)
    web.api["rulesets?per_page=100"] = [{"id": 7, "name": "main", "target": "branch"}]
    assert alarms(run(web, expected)) == ["ruleset_missing"]
    web = world()
    expected = with_ruleset(web)
    web.api["rulesets?per_page=100"].append({"id": 8, "name": "more", "target": "tag"})
    web.api["rulesets/8"] = dict(RULESET, id=8)
    assert alarms(run(web, expected)) == ["ruleset_unexpected"]


def test_a_token_that_may_bypass_the_tag_ruleset_is_an_alarm():
    web = world()
    expected = with_ruleset(web)
    web.api[f"rulesets/{RULESET['id']}"]["current_user_can_bypass"] = "always"
    assert alarms(run(web, expected)) == ["ruleset_bypass"]
    del web.api[f"rulesets/{RULESET['id']}"]["current_user_can_bypass"]
    assert codes(run(web, expected)) == ["ruleset_bypass_unknown"]


def test_rulesets_that_can_not_be_read_are_an_alarm():
    web = world()
    web.api["rulesets?per_page=100"] = watch.ReadError("rulesets")
    assert alarms(run(web)) == ["read_failed"]


# The gate


def test_a_disabled_gate_is_an_alarm():
    web = world()
    web.api["actions/workflows/gate.yml"] = {"state": "disabled_inactivity"}
    findings = run(web)
    assert alarms(findings) == ["gate_disabled"] and findings[-1]["values"] == {"state": "disabled_inactivity"}


def test_a_gate_without_a_recent_successful_run_is_an_alarm():
    web = world()
    runs = web.api["actions/workflows/gate.yml/runs?per_page=1&event=schedule&status=completed"]["workflow_runs"]
    runs[0]["created_at"] = (NOW - timedelta(hours=5, minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    findings = run(web)
    assert alarms(findings) == ["gate_stalled"] and findings[-1]["values"] == {"hours": "5"}
    runs[0]["created_at"] = (NOW - timedelta(hours=4, minutes=59)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert alarms(run(web)) == []
    runs[0]["conclusion"] = "failure"
    assert alarms(run(web)) == ["gate_failed"]
    runs.clear()
    assert alarms(run(web)) == ["gate_never"]


def test_a_gate_that_can_not_be_read_is_an_alarm():
    web = world()
    del web.api["actions/workflows/gate.yml"]
    assert alarms(run(web)) == ["read_failed"]


# What can't be read


@pytest.mark.parametrize("path", ["releases?per_page=100&page=1", "git/matching-refs/tags", "releases/latest",
                                  "contents/server.json?ref=71cd81b123ad80500426afc111b16178a4fff8bd"])
def test_what_can_not_be_read_is_an_alarm(path):
    web = world()
    web.api[path] = watch.ReadError("releases")
    assert "read_failed" in alarms(run(web))


@pytest.mark.parametrize("value", [[], None, "active", 7])
def test_an_answer_of_another_shape_is_an_alarm(value):
    web = world()
    web.api["actions/workflows/gate.yml"] = value
    findings = run(web)
    assert alarms(findings) == ["read_failed"]
    assert findings[-1]["values"] == {"source": "gate"}


def test_a_release_list_that_holds_something_else_is_an_alarm():
    web = world()
    web.api["releases?per_page=100&page=1"].insert(0, "v0.5.0")
    findings = run(web)
    assert alarms(findings) == ["read_failed"]
    assert findings[0]["values"] == {"source": "releases"}


def test_a_time_that_is_no_time_is_an_alarm():
    web = world()
    web.api["actions/workflows/gate.yml/runs?per_page=1&event=schedule&status=completed"] = {
        "workflow_runs": [{"created_at": "soon", "conclusion": "success"}]}
    assert alarms(run(web)) == ["read_failed"]


def test_pages_that_are_no_json_are_an_alarm_for_every_part(monkeypatch):
    monkeypatch.setattr(watch.urllib.request, "urlopen", lambda request, timeout: Answer(b"<html>proxy error</html>"))
    findings = watch.check(watch.Web(REPO, "", "gh"), EXPECTED, NOW)
    assert findings == [watch.finding("read_failed", source=s) for s in ("pypi", "registry", "releases", "rulesets", "gate")]


def full_run_reads() -> int:
    web = world()
    add_release(web)
    web.reads_left = 10**6
    run(web)
    return 10**6 - web.reads_left


@pytest.mark.parametrize("reads", range(full_run_reads()))
def test_wherever_the_time_runs_out_the_run_fails(reads):
    """However far the check got, what is left is unread and the run is red. A note that every check
    of the new release passed comes only when the time ran out after that check."""
    web = world()
    add_release(web)
    web.reads_left = reads
    findings = run(web)
    assert alarms(findings)[0] == "out_of_time"
    assert codes(findings).count("out_of_time") == 1
    assert "read_failed" in codes(findings)
    if "unknown_verified" in codes(findings):
        assert codes(findings).index("unknown_verified") < codes(findings).index("out_of_time")
        assert len(web.gh_calls) == 5


def test_when_the_time_runs_out_at_once_every_part_is_unread(tmp_path, monkeypatch, capsys):
    web = world()
    web.reads_left = 0
    assert run(web) == [watch.finding("out_of_time")] + [
        watch.finding("read_failed", source=s) for s in ("pypi", "registry", "releases", "rulesets", "gate")]
    monkeypatch.setattr(watch, "Web", lambda repo, token, gh: web)
    assert watch.main(["check", "--repo", REPO, "--out", str(tmp_path / "findings.json")]) == 1
    assert "ALARM  The check ran out of time, so what was left was not checked." in capsys.readouterr().out
    web.reads_left = full_run_reads()
    add_release(web)
    assert codes(run(web)) == ["unknown_verified", "ruleset_none"]


def test_a_new_release_whose_origin_can_not_be_read_is_an_alarm():
    web = world()
    add_release(web)
    web.api[f"compare/heads/main...{NEW_COMMIT}"] = watch.ReadError("compare")
    assert alarms(run(web)) == ["read_failed"]


# Text that leaves the watch


def test_findings_keep_only_values_that_match_their_pattern():
    item = watch.finding("asset_added", version="0.4.0", file=FOREIGN)
    assert item["values"] == {"version": "0.4.0", "file": "?"}
    for key, bad in [("version", "1.2"), ("sha256", "A" * 64), ("commit", "a" * 39), ("state", "Bad State"),
                     ("id", "12a"), ("field", "bypass_actors"), ("source", "evil")]:
        assert watch.finding("read_failed", **{key: bad})["values"] == {key: "?"}


def test_text_from_releases_pypi_or_the_registry_never_reaches_the_log_or_the_findings(tmp_path, monkeypatch, capsys):
    web = world()
    release = release_of(web, "0.4.0")
    release["name"] = release["body"] = FOREIGN
    release["assets"].append({"name": FOREIGN, "digest": "sha256:" + "7" * 64, "browser_download_url": FOREIGN})
    web.api["actions/workflows/gate.yml"] = {"state": FOREIGN}
    web.registry_entries[0]["_meta"]["io.modelcontextprotocol.registry/official"]["status"] = FOREIGN
    monkeypatch.setattr(watch, "Web", lambda repo, token, gh: web)
    out = tmp_path / "findings.json"
    assert watch.main(["check", "--repo", REPO, "--out", str(out)]) == 1
    printed = capsys.readouterr()
    for text in (printed.out, printed.err, out.read_text(encoding="utf-8")):
        assert "evil" not in text and "@" not in text and "$(" not in text
    assert "ALARM  Release 0.4.0 has a file it did not have: ?." in printed.out


def test_main_exits_0_without_alarms_and_prints_the_sentences(tmp_path, monkeypatch, capsys):
    web = world()
    ((ruleset_id, fields),) = LISTED["tag_rulesets"].items()  # main() reads the real expected.json
    web.api["rulesets?per_page=100"] = [{"id": int(ruleset_id), "target": "tag"}]
    web.api[f"rulesets/{ruleset_id}"] = {"id": int(ruleset_id), **fields}
    monkeypatch.setattr(watch, "Web", lambda repo, token, gh: web)
    out = tmp_path / "findings.json"
    assert watch.main(["check", "--repo", REPO, "--out", str(out)]) == 0
    assert capsys.readouterr().out == (
        "NOTE   GitHub does not say whether the workflow's token may bypass the tag ruleset 30146096.\n"
        "0 alarm(s), 1 note(s).\n")
    assert json.loads(out.read_text(encoding="utf-8")) == [watch.finding("ruleset_bypass_unknown", id="30146096")]
    web.api["releases/latest"] = release_of(web, "0.1.0")
    assert watch.main(["check", "--repo", REPO, "--out", str(out)]) == 1


def test_main_refuses_a_repository_that_is_no_owner_and_name():
    for repo in ("selim163", "a/b/c", "selim163/reel lens", "https://github.com/selim163/reel-lens-mcp"):
        with pytest.raises(SystemExit):
            watch.main(["check", "--repo", repo, "--out", "x.json"])


# Issues


def test_an_issue_is_marked_as_automated_and_says_only_the_fixed_sentence():
    item = watch.finding("tag_moved", version="0.4.0", commit="b" * 40)
    title, body = watch.issue_text(item, f"https://github.com/{REPO}/actions/runs/123")
    sentence = "The tag of 0.4.0 now points to commit " + "b" * 40 + ", not to the commit it was released from."
    assert title == "[release watch] " + sentence
    assert body == ("Automated message from the release watch (.github/workflows/release-watch.yml).\n\n"
                    f"{sentence}\n\nRun: https://github.com/{REPO}/actions/runs/123")


def test_every_sentence_is_plain_and_names_no_person_or_project():
    for code, (_, template) in watch.MESSAGES.items():
        assert template.endswith("."), code
        assert "@" not in template and "http" not in template and "selim" not in template.lower(), code
        assert len("[release watch] " + template) < 250, code


def test_issues_are_opened_per_alarm_for_the_owner_and_never_twice(tmp_path, monkeypatch):
    web = world()
    web.api["issues?state=open&per_page=100&creator=github-actions%5Bbot%5D"] = [
        {"title": "[release watch] The release of 0.1.0 is gone."}]
    findings = [watch.finding("release_missing", version="0.1.0"), watch.finding("release_missing", version="0.2.0"),
                watch.finding("pypi_yanked", version="0.3.0"), watch.finding("release_missing", version="0.2.0")]
    path = tmp_path / "findings.json"
    path.write_text(json.dumps(findings), encoding="utf-8")
    monkeypatch.setattr(watch, "Web", lambda repo, token, gh: web)
    assert watch.main(["issues", str(path), "--repo", REPO, "--run-id", "42"]) == 0
    assert web.posted == [{"title": "[release watch] The release of 0.2.0 is gone.", "assignee": "selim163",
                           "body": "Automated message from the release watch (.github/workflows/release-watch.yml).\n\n"
                                   f"The release of 0.2.0 is gone.\n\nRun: https://github.com/{REPO}/actions/runs/42"}]


def test_a_tampered_findings_file_still_gives_only_fixed_sentences(tmp_path, monkeypatch):
    web = world()
    web.api["issues?state=open&per_page=100&creator=github-actions%5Bbot%5D"] = []
    findings = [{"code": "pypi_yanked", "alarm": True, "values": {"version": "0.1.0"}},  # a note, whatever the file says
                {"code": "made_up", "alarm": True, "values": {}},
                {"code": "asset_added", "alarm": True, "values": {"version": "0.4.0", "file": FOREIGN}},
                {"code": "release_missing", "alarm": False, "values": {"version": ["0.1.0"]}}]
    path = tmp_path / "findings.json"
    path.write_text(json.dumps(findings), encoding="utf-8")
    monkeypatch.setattr(watch, "Web", lambda repo, token, gh: web)
    assert watch.main(["issues", str(path), "--repo", REPO, "--run-id", "42"]) == 0
    assert [p["title"] for p in web.posted] == ["[release watch] Release 0.4.0 has a file it did not have: ?.",
                                               "[release watch] The release of ? is gone."]


def test_an_issue_that_could_not_be_opened_fails_the_job(tmp_path, monkeypatch):
    web = world()
    web.api["issues?state=open&per_page=100&creator=github-actions%5Bbot%5D"] = []
    web.post_works = False
    path = tmp_path / "findings.json"
    path.write_text(json.dumps([watch.finding("latest_missing")]), encoding="utf-8")
    monkeypatch.setattr(watch, "Web", lambda repo, token, gh: web)
    assert watch.main(["issues", str(path), "--repo", REPO, "--run-id", "42"]) == 1


# The real Web class, without a network


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def test_the_token_goes_to_the_github_api_only(monkeypatch, tmp_path):
    seen = []
    answers = {"api.github.com": b"{}", "pypi.org": b'{"files": [], "versions": []}', "github.com": b"bytes",
               "registry.modelcontextprotocol.io": json.dumps({"servers": [], "metadata": {"count": 0}}).encode()}

    def urlopen(request, timeout):
        seen.append((request.full_url, request.get_header("Authorization")))
        return Answer(answers[urllib.parse.urlsplit(request.full_url).hostname])

    monkeypatch.setattr(watch.urllib.request, "urlopen", urlopen)
    web = watch.Web(REPO, "made-up-token", "gh")
    web.github("releases/latest", "latest")
    web.pypi()
    web.registry(EXPECTED["registry_name"])
    web.download(url(NEW, "reel-lens.mcpb"), tmp_path, "reel-lens.mcpb")
    assert seen[0] == (f"https://api.github.com/repos/{REPO}/releases/latest", "Bearer made-up-token")
    assert [auth for _, auth in seen[1:]] == [None, None, None]
    assert seen[2][0] == "https://registry.modelcontextprotocol.io/v0.1/servers/io.github.selim163%2Freel-lens-mcp/versions"
    assert watch.Web(REPO, "", "gh")._headers(github=True).get("Authorization") is None


def test_downloads_come_only_from_this_repositorys_releases(monkeypatch, tmp_path):
    monkeypatch.setattr(watch.urllib.request, "urlopen", lambda *a, **k: pytest.fail("no request expected"))
    web = watch.Web(REPO, "t", "gh")
    for link in ("https://evil.example/reel-lens.mcpb", f"https://github.com/{REPO}/archive/x.zip",
                 "https://github.com/selim163/other/releases/download/v1/x"):
        with pytest.raises(watch.ReadError):
            web.download(link, tmp_path, "x")


@pytest.mark.parametrize("status, error, attempts", [(404, LookupError, 1), (403, watch.ReadError, 1),
                                                     (401, watch.ReadError, 1), (500, watch.ReadError, 3),
                                                     (429, watch.ReadError, 3)])
def test_reads_retry_only_what_may_pass(monkeypatch, status, error, attempts):
    calls, sleeps = [], []

    def urlopen(request, timeout):
        calls.append(request.full_url)
        raise urllib.error.HTTPError(request.full_url, status, "reason", {}, None)

    monkeypatch.setattr(watch.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(watch.time, "sleep", sleeps.append)
    with pytest.raises(error):
        watch.Web(REPO, "t", "gh").github("releases/latest", "latest")
    assert len(calls) == attempts


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_nothing_starts_once_the_budget_is_spent(monkeypatch, tmp_path):
    monkeypatch.setattr(watch.urllib.request, "urlopen", lambda *a, **k: pytest.fail("no request expected"))
    monkeypatch.setattr(watch.subprocess, "run", lambda *a, **k: pytest.fail("gh must not start"))
    clock = Clock()
    web = watch.Web(REPO, "t", "gh", budget=100, clock=clock)
    clock.now = 100
    for call, source in [(lambda: web.github("releases/latest", "latest"), "latest"), (web.pypi, "pypi"),
                         (lambda: web.registry(EXPECTED["registry_name"]), "registry"),
                         (lambda: web.download(url(NEW, "reel-lens.mcpb"), tmp_path, "x"), "asset"),
                         (lambda: web.run_gh(["release", "verify", "v0.5.0"]), "attestations")]:
        with pytest.raises(watch.OutOfTime) as error:
            call()
        assert error.value.source == source


def test_every_wait_ends_with_the_budget(monkeypatch):
    clock, reads, gh = Clock(), [], []
    monkeypatch.setattr(watch.urllib.request, "urlopen", lambda request, timeout: reads.append(timeout) or Answer(b"{}"))
    monkeypatch.setattr(watch.subprocess, "run",
                        lambda args, **kw: gh.append(kw["timeout"]) or watch.subprocess.CompletedProcess(args, 0))
    web = watch.Web(REPO, "t", "gh", budget=watch.BUDGET_S, clock=clock)
    web.github("releases/latest", "latest")
    assert web.run_gh(["release", "verify", "v0.5.0"]) == 0
    clock.now = watch.BUDGET_S - 30
    web.github("releases/latest", "latest")
    web.run_gh(["release", "verify", "v0.5.0"])
    assert reads == [watch.READ_TIMEOUT_S, 30] and gh == [watch.GH_TIMEOUT_S, 30]
    assert (watch.READ_TIMEOUT_S, watch.GH_TIMEOUT_S) == (60, 120)


def test_a_reply_that_comes_slowly_stops_at_the_end_of_the_budget(monkeypatch):
    clock = Clock()

    class Slow(Answer):
        def __init__(self):
            super().__init__()
            self.pieces = 40  # then the reply ends, so a check that never stops fails here instead of reading on

        def read1(self, size=-1):  # one byte every 50 seconds, so no single read times out
            clock.now += 50
            self.pieces -= 1
            return b" " if self.pieces >= 0 else b""

    monkeypatch.setattr(watch.urllib.request, "urlopen", lambda request, timeout: Slow())
    with pytest.raises(watch.OutOfTime):
        watch.Web(REPO, "t", "gh", budget=600, clock=clock).github("releases/latest", "latest")
    assert 600 <= clock.now < 650


def test_the_budget_runs_on_a_clock_that_goes_on_while_it_waits():
    """The other tests bring a clock of their own."""
    web = watch.Web(REPO, "", "gh", budget=0.2)
    time.sleep(0.3)
    with pytest.raises(watch.OutOfTime):
        web.left("pypi")


@pytest.mark.parametrize("framing", ["length", "chunked"])
def test_a_real_server_that_sends_a_byte_at_a_time_is_stopped_at_the_end_of_the_budget(framing, machine):
    """Each byte comes long before the socket's timeout, so only the budget can stop the read. Every look at the clock
    moves it on by a second, so the budget is used up after 60 of them, however slow the computer is. A wait that has
    nothing to do with a look shows only on a real clock: from one look to the next, and from the last to the end."""
    head = {"length": b"Content-Length: 100000\r\n\r\n", "chunked": b"Transfer-Encoding: chunked\r\n\r\n186a0\r\n"}

    def attempt(_):
        server = socket.create_server(("127.0.0.1", 0))
        stop = threading.Event()

        def serve():
            connection, _ = server.accept()
            with connection:
                connection.recv(65536)
                connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n" + head[framing])
                while not stop.wait(0.01):
                    connection.sendall(b" ")

        threading.Thread(target=serve, daemon=True).start()
        looks, ended = [], []
        web = watch.Web(REPO, "", "gh", budget=60, clock=lambda: looks.append(time.monotonic()) or len(looks))

        def read():
            try:
                web._get(f"http://127.0.0.1:{server.getsockname()[1]}/x", "pypi", {})
            except watch.OutOfTime:
                ended.append(time.monotonic())

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        reader.join(30)
        stop.set()
        server.close()
        reader.join(5)
        assert ended and len(looks) == 61, "it goes on after its time, or waits for more than a look at the clock allows"
        assert max(b - a for a, b in itertools.pairwise(looks + ended)) < 2

    undisturbed(machine, attempt)


@pytest.mark.parametrize("what", ["file", "page"])
@pytest.mark.parametrize("framing", ["length", "chunked", "headers only", "complete"])
def test_a_reply_the_server_cuts_short_is_fetched_again_and_then_a_read_failure(framing, what, tmp_path, monkeypatch):
    """A cut file must not reach the digest check, where it would read as a changed file, and a cut
    page is fetched again like any other reply that broke off."""
    body = b"x" * 1000 if what == "file" else b'{"files": [], "versions": []}'.ljust(1000)
    reply = {"length": b"Content-Length: 1000\r\n\r\n" + body[:500],
             "chunked": b"Transfer-Encoding: chunked\r\n\r\n3e8\r\n" + body[:500],
             "headers only": b"Content-Length: 1000\r\n\r\n",
             "complete": b"Content-Length: 1000\r\n\r\n" + body}[framing]
    server = socket.create_server(("127.0.0.1", 0))
    server.settimeout(0.05)
    stop, requests = threading.Event(), []

    def serve():
        while not stop.is_set():
            try:
                connection, _ = server.accept()
            except TimeoutError:
                continue
            with connection:
                connection.settimeout(5)
                connection.recv(65536)
                requests.append(1)
                connection.sendall(b"HTTP/1.1 200 OK\r\n" + reply)

    serving = threading.Thread(target=serve, daemon=True)
    serving.start()
    real_urlopen = watch.urllib.request.urlopen
    local = f"http://127.0.0.1:{server.getsockname()[1]}/x"
    monkeypatch.setattr(watch.urllib.request, "urlopen",
                        lambda request, timeout: real_urlopen(watch.urllib.request.Request(local), timeout=timeout))
    monkeypatch.setattr(watch.time, "sleep", lambda seconds: None)
    web = watch.Web(REPO, "", "gh", budget=30)
    fetch = {"file": lambda: web.download(url(NEW, "reel-lens.mcpb"), tmp_path, "x").read_bytes(),
             "page": web.pypi}[what]
    try:
        if framing == "complete":
            assert fetch() == (body if what == "file" else {"files": [], "versions": []})
            assert len(requests) == 1
        else:
            with pytest.raises(watch.ReadError) as error:
                fetch()
            assert error.value.source == {"file": "asset", "page": "pypi"}[what] and len(requests) == 3
            assert not (tmp_path / "x").exists()
    finally:
        stop.set()
        serving.join(5)
        server.close()
    assert not serving.is_alive()


def test_the_pauses_between_attempts_end_with_the_budget(monkeypatch):
    clock, sleeps = Clock(), []

    def urlopen(request, timeout):
        clock.now += timeout
        raise TimeoutError

    def sleep(seconds):
        sleeps.append(seconds)
        clock.now += seconds

    monkeypatch.setattr(watch.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(watch.time, "sleep", sleep)
    with pytest.raises(watch.OutOfTime):
        watch.Web(REPO, "t", "gh", budget=100, clock=clock).github("releases/latest", "latest")
    assert clock.now == 100 and sleeps == [5]


def test_a_reply_cut_short_is_read_again(monkeypatch):
    class Cut(Answer):
        def read1(self, size=-1):
            raise http.client.IncompleteRead(b"{")

        read = read1

    answers = [Cut(), Answer(b'{"tag_name": "v0.4.0"}')]
    monkeypatch.setattr(watch.urllib.request, "urlopen", lambda request, timeout: answers.pop(0))
    monkeypatch.setattr(watch.time, "sleep", lambda seconds: None)
    assert watch.Web(REPO, "t", "gh").github("releases/latest", "latest") == {"tag_name": "v0.4.0"}


def test_a_registry_that_never_ends_is_a_read_failure(monkeypatch):
    page = json.dumps({"servers": [], "metadata": {"nextCursor": "more"}}).encode()
    monkeypatch.setattr(watch.urllib.request, "urlopen", lambda request, timeout: Answer(page))
    with pytest.raises(watch.ReadError):
        watch.Web(REPO, "t", "gh").registry(EXPECTED["registry_name"])


def test_gh_gets_only_the_token_and_its_output_goes_nowhere(tmp_path, monkeypatch, capfd):
    record = tmp_path / "env.json"
    fake = tmp_path / "gh"
    fake.write_text("#!" + sys.executable + "\nimport json, os, sys\n"
                    f"json.dump(dict(os.environ), open({str(record)!r}, 'w'))\n"
                    "print('stdout from gh'); print('stderr from gh', file=sys.stderr)\nsys.exit(3)\n",
                    encoding="utf-8")
    fake.chmod(0o755)
    monkeypatch.setenv("GH_HOST", "evil.example")
    monkeypatch.setenv("GH_ENTERPRISE_TOKEN", "other")
    if sys.platform == "win32":
        pytest.skip("the fake gh is a script with a shebang line")
    assert watch.Web(REPO, "made-up-token", str(fake)).run_gh(["version"]) == 3
    env = json.loads(record.read_text(encoding="utf-8"))
    assert env["GH_TOKEN"] == "made-up-token"
    assert "GH_HOST" not in env and "GH_ENTERPRISE_TOKEN" not in env
    assert env["GH_PROMPT_DISABLED"] == "1"
    printed = capfd.readouterr()
    assert "from gh" not in printed.out + printed.err
    assert watch.Web(REPO, "t", str(tmp_path / "missing")).run_gh(["version"]) == -1


def test_main_hands_the_real_time_to_the_check(tmp_path, monkeypatch):
    """Every other test freezes the watch's clock, so this one makes sure main() reads the real one."""
    monkeypatch.setattr(watch, "datetime", datetime)
    seen = []
    monkeypatch.setattr(watch, "Web", lambda repo, token, gh: None)
    monkeypatch.setattr(watch, "check", lambda web, expected, now: seen.append(now) or [])
    before = datetime.now(UTC)
    watch.main(["check", "--repo", REPO, "--out", str(tmp_path / "findings.json")])
    assert len(seen) == 1 and before <= seen[0] <= datetime.now(UTC)
