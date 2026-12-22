"""Release watch: compare what users download with what this repository expects.

    python scripts/release_watch.py check --repo selim163/reel-lens-mcp --gh <path to gh> --out findings.json
    python scripts/release_watch.py issues findings.json --repo selim163/reel-lens-mcp --run-id <id>

`check` reads the GitHub releases and tags, the files on PyPI, the entries in the MCP Registry, the
tag rulesets and the state of the gate workflow, and compares them with
.github/release-watch/expected.json. Every difference is a finding. It exits 1 when any finding
is an alarm, so the scheduled run fails and GitHub mails the maintainer, and 0 otherwise. What it
can't read is an alarm too.

A release that expected.json does not list yet must prove where it came from: every file signed
by release.yml for exactly its tag and the tag's commit (`gh attestation verify`), each file the
SHA-256 GitHub lists for it, that commit on main, wheel and sdist the same on PyPI, the release
created by GitHub Actions, the registry entry the same as server.json at the tag, and from the
version in "immutable_from" on an immutable release with GitHub's release attestation
(`gh release verify`). An uploader or an attestation alone proves nothing: any workflow on any
branch can create a release as github-actions[bot], and release.yml signs its files before the
PyPI upload waits for approval. With that proof the files came from release.yml and a commit on
main, and GitHub and PyPI serve the same bytes. It does not prove that the maintainer wanted the
release: that rests on settings the watch can't read (who may approve the environment pypi, how
PyPI takes uploads), and any session that can use the maintainer's account can give that
approval. So a release with full proof is a note for UNLISTED_HOURS after it was published, and
from then on an alarm until it is in expected.json.

The whole check has BUDGET_S seconds. A read or a gh call that would start later, or a download
still running then, stops; what is left unchecked is an alarm, so a slow GitHub, PyPI or Sigstore
fails the run instead of running into the job's time limit (users report that GitHub calls a job
that ran out of time cancelled, not failed).

`issues` opens one issue per alarm, assigned to the repository's owner, unless an open issue of
GitHub Actions already has its title. The workflow runs it only when the repository variable
RELEASE_WATCH_ISSUES is 1. Its text is made of the fixed sentences in MESSAGES and of values that
pass the patterns in VALUE: nothing a release, PyPI or the registry wrote reaches it, nor the log.

It only reads, apart from the findings file and those issues. Standard library only, plus gh
for the two verify commands (release-watch.yml installs a pinned gh).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = ROOT / ".github" / "release-watch" / "expected.json"
API = "https://api.github.com"
PYPI = "https://pypi.org/simple/reel-lens-mcp/"  # PEP 691 JSON
REGISTRY = "https://registry.modelcontextprotocol.io/v0.1/servers/{name}/versions"
USER_AGENT = "reel-lens-release-watch"
GATE_WORKFLOW = "gate.yml"
GATE_MAX_HOURS = 5  # scheduled every 2 hours, starts up to about 15 minutes late
UNLISTED_HOURS = 72  # a release with full proof that expected.json does not list: a note until then
BUDGET_S = 10 * 60  # the whole check; release-watch.yml gives the job 20 minutes
READ_TIMEOUT_S = 60  # each connection and each read of a reply
GH_TIMEOUT_S = 120  # each gh call (measured: 2 to 3 s)
GH_LIMIT = "100"  # attestations gh fetches per file (its default is 30, and any workflow can add more)
RELEASE_WORKFLOW = ".github/workflows/release.yml"
RELEASE_AUTHOR = "github-actions[bot]"
REPO = re.compile(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}")
RULESET_FIELDS = ("name", "target", "enforcement", "conditions", "rules", "updated_at")

# As scripts/release_notes.py: 0.5.0, or 0.5.0a1, 0.5.0b1, 0.5.0rc1 for a pre-release.
VERSION = r"[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}(?:(?:a|b|rc)[0-9]{1,9})?"
TAG = re.compile(rf"v({VERSION})")
PARTS = re.compile(r"([0-9]+)\.([0-9]+)\.([0-9]+)(?:(a|b|rc)([0-9]+))?")
PRE_RANK = {"a": 0, "b": 1, "rc": 2, None: 3}
PYPI_FILE = re.compile(rf"reel_lens_mcp-({VERSION})(?:-py3-none-any\.whl|\.tar\.gz)")

# Values that may appear in a finding, and so in an issue. Anything else becomes "?".
VALUE = {
    "version": re.compile(VERSION),
    "file": re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}"),
    "sha256": re.compile(r"[0-9a-f]{64}"),
    "commit": re.compile(r"[0-9a-f]{40}"),
    "id": re.compile(r"[0-9]{1,15}"),
    "hours": re.compile(r"[0-9]{1,6}"),
    "field": re.compile("|".join(RULESET_FIELDS)),
    "state": re.compile(r"[a-z_]{1,40}"),
    "source": re.compile(r"releases|tags|latest|pypi|registry|rulesets|gate|compare|server\.json|asset|attestations"),
}

# code: (alarm?, sentence). The sentences are all an issue says besides the link to the run.
MESSAGES = {
    "read_failed": (True, "Could not read {source}, so what depends on it was not checked."),
    "out_of_time": (True, "The check ran out of time, so what was left was not checked."),
    "release_missing": (True, "The release of {version} is gone."),
    "release_replaced": (True, "The release of {version} was replaced: its id is now {id}."),
    "release_flag": (True, "The pre-release mark of release {version} does not fit its version number."),
    "asset_missing": (True, "Release {version} no longer has the file {file}."),
    "asset_added": (True, "Release {version} has a file it did not have: {file}."),
    "asset_changed": (True, "The file {file} of release {version} was replaced: its SHA-256 is now {sha256}."),
    "not_immutable": (True, "Release {version} is not immutable, but every release from this version on must be."),
    "tag_missing": (True, "The tag of {version} is gone."),
    "tag_moved": (True, "The tag of {version} now points to commit {commit}, not to the commit it was released from."),
    "tag_unknown": (True, "There is a tag whose name is no version number."),
    "tag_pending": (False, "The tag of {version} has no release yet; release.yml may still wait for the approval of the PyPI upload."),
    "latest_wrong": (True, "\"Latest\" is not the highest final release, so the README download link serves another file."),
    "latest_missing": (True, "No release is marked \"Latest\", so the README download link fails."),
    "release_unknown_tag": (True, "There is a release whose tag is no version number."),
    "unknown_not_on_main": (True, "The tag of {version} points to commit {commit}, which is not on main."),
    "unknown_files": (True, "The new release {version} does not have exactly the files release.yml uploads."),
    "unknown_digest": (True, "The file {file} of the new release {version} does not match the SHA-256 GitHub lists for it."),
    "unknown_provenance": (True, "The file {file} of the new release {version} has no valid attestation from release.yml for its tag and commit."),
    "unknown_release_attestation": (True, "The new release {version} has no valid release attestation from GitHub."),
    "unknown_pypi": (True, "The file {file} of the new release {version} is not the same on PyPI."),
    "unknown_author": (True, "The new release {version} was not created by GitHub Actions."),
    "unknown_registry": (True, "The MCP Registry entry of the new release {version} differs from server.json at its tag."),
    "unknown_verified": (False, "New release {version}: every check passed. Add it to .github/release-watch/expected.json."),
    "unknown_unlisted": (True, "New release {version} passed every check but is not in .github/release-watch/expected.json "
                               "{hours} hours after it was published. If the maintainer made it, add it there; "
                               "if not, yank it on PyPI and find out who used the account."),
    "pypi_without_release": (True, "PyPI has version {version}, which has no GitHub release."),
    "pypi_files": (True, "The files of {version} on PyPI differ from the files of its release."),
    "pypi_odd_file": (True, "PyPI has a file of reel-lens-mcp that release.yml does not make."),
    "pypi_yanked": (False, "Version {version} is yanked on PyPI."),
    "registry_without_release": (True, "The MCP Registry has version {version}, which has no GitHub release."),
    "registry_differs": (True, "The MCP Registry entry of {version} differs from server.json at its tag."),
    "registry_latest": (True, "The MCP Registry marks another version than the highest release as latest."),
    "registry_status": (False, "The MCP Registry entry of {version} has the status {state}."),
    "ruleset_missing": (True, "The tag ruleset {id} is gone."),
    "ruleset_unexpected": (True, "There is a tag ruleset that is not expected: {id}."),
    "ruleset_changed": (True, "The tag ruleset {id} was changed ({field})."),
    "ruleset_bypass": (True, "The workflow's token may bypass the tag ruleset {id} ({state})."),
    "ruleset_bypass_unknown": (False, "GitHub does not say whether the workflow's token may bypass the tag ruleset {id}."),
    "ruleset_unlisted": (False, "Tag ruleset {id} exists; expected.json lists no tag rulesets yet."),
    "ruleset_none": (False, "There is no tag ruleset yet."),
    "gate_disabled": (True, "The gate workflow is not active ({state})."),
    "gate_stalled": (True, "The gate has had no finished scheduled run for {hours} hours."),
    "gate_never": (True, "The gate has no finished scheduled run."),
    "gate_failed": (True, "The gate's last scheduled run did not succeed ({state})."),
}


def finding(code: str, **values: object) -> dict:
    """A finding with only values that match their pattern; others become "?"."""
    clean = {key: (str(value) if VALUE[key].fullmatch(str(value)) else "?") for key, value in values.items()}
    alarm, _ = MESSAGES[code]
    return {"code": code, "alarm": alarm, "values": clean}


def sentence(item: dict) -> str:
    """The fixed sentence of a finding; a value read back from a file is checked again."""
    _, template = MESSAGES[item["code"]]
    values = {key: (text if key in VALUE and isinstance(text, str) and VALUE[key].fullmatch(text) else "?")
              for key, text in item["values"].items()}
    return template.format_map(values)


def vkey(version: str) -> tuple[int, ...]:
    major, minor, patch, pre, number = PARTS.fullmatch(version).groups()
    return int(major), int(minor), int(patch), PRE_RANK[pre], int(number or 0)


def is_final(version: str) -> bool:
    return PARTS.fullmatch(version).group(4) is None


class ReadError(Exception):
    def __init__(self, source: str):
        super().__init__(source)
        self.source = source


class OutOfTime(ReadError):
    """BUDGET_S has passed: the read of this source did not start or did not finish."""


class Web:
    """Reads GitHub, PyPI and the MCP Registry, opens issues, and runs gh. Tests replace it."""

    def __init__(self, repo: str, token: str, gh: str, budget: float = BUDGET_S, clock=time.monotonic):
        self.repo, self.token, self.gh = repo, token, gh
        self.clock = clock
        self.deadline = clock() + budget

    def left(self, source: str) -> float:
        """Seconds left of the budget; none left stops the read of this source."""
        left = self.deadline - self.clock()
        if left <= 0:
            raise OutOfTime(source)
        return left

    def _headers(self, github: bool) -> dict:
        """The token goes to api.github.com only; without one, GitHub's public reads still work (60 an hour)."""
        if not github:
            return {"User-Agent": USER_AGENT, "Accept": "application/json"}
        headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _get(self, url: str, source: str, headers: dict) -> bytes:
        for attempt in range(3):
            if attempt:
                time.sleep(min(5 * attempt, self.left(source)))
            timeout = min(READ_TIMEOUT_S, self.left(source))
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as response:
                    return self._read(response, source)
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    raise LookupError(source) from None
                if error.code < 500 and error.code != 429:
                    raise ReadError(source) from None
            except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException):
                pass
        raise ReadError(source)

    def _read(self, response, source: str) -> bytes:
        """The reply in pieces, so a server that sends it slowly stops at the end of the budget. read1
        returns what one read of the socket brings; read(n) would wait for all n bytes, a byte at a
        time, each well within the socket's timeout. A reply with Content-Length that ends early comes
        back from read1 as a plain end, without IncompleteRead (http.client raises it for chunked
        replies only), so the bytes still due count here."""
        chunks = []
        while True:
            self.left(source)
            chunk = response.read1(1 << 16)
            if not chunk:
                if getattr(response, "length", None):
                    raise http.client.IncompleteRead(b"".join(chunks), response.length)
                return b"".join(chunks)
            chunks.append(chunk)

    def github(self, path: str, source: str):
        return json.loads(self._get(f"{API}/repos/{self.repo}/{path}", source, self._headers(github=True)))

    def pypi(self):
        headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.pypi.simple.v1+json"}
        return json.loads(self._get(PYPI, "pypi", headers))

    def registry(self, name: str) -> list[dict]:
        entries, cursor = [], None
        for _ in range(20):
            url = REGISTRY.format(name=urllib.parse.quote(name, safe=""))
            if cursor:
                url += "?cursor=" + urllib.parse.quote(str(cursor), safe="")
            page = json.loads(self._get(url, "registry", self._headers(github=False)))
            entries += page["servers"]
            cursor = (page.get("metadata") or {}).get("nextCursor")
            if not cursor:
                return entries
        raise ReadError("registry")

    def download(self, url: str, folder: Path, name: str) -> Path:
        if not url.startswith(f"https://github.com/{self.repo}/releases/download/"):
            raise ReadError("asset")
        path = folder / name
        path.write_bytes(self._get(url, "asset", {"User-Agent": USER_AGENT}))
        return path

    def post_issue(self, title: str, body: str, assignee: str) -> bool:
        data = json.dumps({"title": title, "body": body, "assignees": [assignee]}).encode()
        headers = {**self._headers(github=True), "Content-Type": "application/json"}
        request = urllib.request.Request(f"{API}/repos/{self.repo}/issues", data=data, method="POST", headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=60):
                return True
        except (urllib.error.URLError, TimeoutError, OSError):
            return False

    def run_gh(self, args: list[str]) -> int:
        """gh's exit code (-1 when it could not run or took too long); its output goes nowhere, so nothing
        it read reaches the log."""
        timeout = min(GH_TIMEOUT_S, self.left("attestations"))
        with tempfile.TemporaryDirectory() as config:
            env = {key: value for key, value in os.environ.items() if not key.startswith("GH_")}
            env.update(GH_TOKEN=self.token, GH_CONFIG_DIR=config, GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1")
            try:
                return subprocess.run([self.gh, *args], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL, timeout=timeout, check=False).returncode
            except (OSError, subprocess.TimeoutExpired):
                return -1


def release_files(version: str) -> set[str]:
    """What release.yml uploads: dist/* (wheel, sdist), mcpb/reel-lens.mcpb and release/*.cdx.json."""
    return {f"reel_lens_mcp-{version}-py3-none-any.whl", f"reel_lens_mcp-{version}.tar.gz", "reel-lens.mcpb",
            f"reel-lens-mcp-{version}-sbom.cdx.json"}


def pypi_names(version: str) -> set[str]:
    return {f"reel_lens_mcp-{version}-py3-none-any.whl", f"reel_lens_mcp-{version}.tar.gz"}


def digest(asset: dict) -> str:
    value = str(asset.get("digest") or "")
    return value.removeprefix("sha256:") if value.startswith("sha256:") else ""


def server_json(web, commit: str) -> dict:
    data = web.github(f"contents/server.json?ref={commit}", "server.json")
    return json.loads(base64.b64decode(data["content"]))


def all_releases(web) -> list[dict]:
    releases = []
    for page in range(1, 11):
        batch = web.github(f"releases?per_page=100&page={page}", "releases")
        if not isinstance(batch, list):
            raise ReadError("releases")
        releases += batch
        if len(batch) < 100:
            return releases
    raise ReadError("releases")


def tag_commits(web) -> tuple[dict[str, str], int]:
    """version -> commit of every version tag, and how many tags have other names."""
    tags, others = {}, 0
    for ref in web.github("git/matching-refs/tags", "tags"):
        name = str(ref["ref"]).removeprefix("refs/tags/")
        sha, kind = ref["object"]["sha"], ref["object"]["type"]
        if kind == "tag":  # an annotated tag: the commit it names
            sha = web.github(f"git/tags/{sha}", "tags")["object"]["sha"]
        match = TAG.fullmatch(name)
        if match:
            tags[match.group(1)] = sha
        else:
            others += 1
    return tags, others


def on_main(web, commit: str) -> bool:
    """main contains the commit: comparing main with it, the commit is behind main or the same.
    heads/main, because a tag named main would win over the branch."""
    return web.github(f"compare/heads/main...{commit}", "compare")["status"] in ("behind", "identical")


def read_pypi(web) -> dict[str, dict[str, tuple[str, bool]]] | None:
    """version -> {file name: (sha256, yanked)}; files whose names release.yml never makes under ""."""
    data = web.pypi()
    versions: dict[str, dict[str, tuple[str, bool]]] = {}
    for item in data["files"]:
        name = str(item["filename"])
        match = PYPI_FILE.fullmatch(name)
        key = match.group(1) if match else ""
        versions.setdefault(key, {})[name] = (str(item["hashes"]["sha256"]), bool(item.get("yanked")))
    for version in data["versions"]:
        versions.setdefault(str(version), {})
    return versions


def read_registry(web, name: str) -> tuple[dict, dict, str | None]:
    """version -> server object, version -> status, and the version marked latest."""
    servers, statuses, latest = {}, {}, None
    for entry in web.registry(name):
        server = entry["server"]
        meta = entry["_meta"]["io.modelcontextprotocol.registry/official"]
        version = str(server["version"])
        servers[version] = server
        statuses[version] = str(meta.get("status", ""))
        if meta.get("isLatest") is True:
            latest = version
    return servers, statuses, latest


def check_releases(web, expected: dict, out: list, folder: Path, pypi, registry, now: datetime) -> set[str]:
    """Releases, their files, tags and "Latest". Returns the versions that have a release."""
    releases = all_releases(web)
    tags, others = tag_commits(web)
    known = expected["releases"]
    seen: dict[str, dict] = {}
    for release in releases:
        if release.get("draft"):
            continue
        match = TAG.fullmatch(str(release.get("tag_name", "")))
        if not match:
            out.append(finding("release_unknown_tag"))
            continue
        version = match.group(1)
        seen[version] = release
        pre_release = not is_final(version)
        if release.get("prerelease") is not pre_release:
            out.append(finding("release_flag", version=version))
    for version, want in known.items():
        release = seen.get(version)
        if release is None:
            out.append(finding("release_missing", version=version))
        else:
            if release["id"] != want["id"]:
                out.append(finding("release_replaced", version=version, id=release["id"]))
            have = {asset["name"]: digest(asset) for asset in release["assets"]}
            for name in sorted(set(want["files"]) - set(have)):
                out.append(finding("asset_missing", version=version, file=name))
            for name in sorted(set(have) - set(want["files"])):  # a name nobody chose for us is not repeated
                out.append(finding("asset_added", version=version, file=name if name in release_files(version) else "?"))
            for name in sorted(set(want["files"]) & set(have)):
                if have[name] != want["files"][name]:
                    out.append(finding("asset_changed", version=version, file=name, sha256=have[name]))
            if vkey(version) >= vkey(expected["immutable_from"]) and release.get("immutable") is not True:
                out.append(finding("not_immutable", version=version))
        if version not in tags:
            out.append(finding("tag_missing", version=version))
        elif tags[version] != want["commit"]:
            out.append(finding("tag_moved", version=version, commit=tags[version]))
    for version in sorted(set(seen) - set(known), key=vkey):
        check_unknown(web, expected, version, seen[version], tags.get(version), out, folder, pypi, registry, now)
    if others:
        out.append(finding("tag_unknown"))
    for version in sorted(set(tags) - set(seen) - set(known), key=vkey):
        if on_main(web, tags[version]):
            out.append(finding("tag_pending", version=version))
        else:
            out.append(finding("unknown_not_on_main", version=version, commit=tags[version]))
    finals = [v for v in seen if is_final(v)]
    if finals:
        try:
            latest = web.github("releases/latest", "latest")
        except LookupError:
            out.append(finding("latest_missing"))
        else:
            if latest.get("tag_name") != f"v{max(finals, key=vkey)}":
                out.append(finding("latest_wrong"))
    return set(seen)


def check_unknown(web, expected, version, release, commit, out, folder, pypi, registry, now) -> None:
    """A release expected.json does not list: no alarm only with full proof of where it came from."""
    before = len(out)
    if commit is None:
        out.append(finding("tag_missing", version=version))
        return
    if not on_main(web, commit):
        out.append(finding("unknown_not_on_main", version=version, commit=commit))
    assets = {asset["name"]: asset for asset in release["assets"]}
    if set(assets) != release_files(version):
        out.append(finding("unknown_files", version=version))
    if (release.get("author") or {}).get("login") != RELEASE_AUTHOR:
        out.append(finding("unknown_author", version=version))
    for name in sorted(set(assets) & release_files(version)):
        try:
            path = web.download(assets[name]["browser_download_url"], folder, name)
        except OutOfTime:
            raise
        except (ReadError, LookupError, OSError):
            out.append(finding("read_failed", source="asset"))
            continue
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest(assets[name]):
            out.append(finding("unknown_digest", version=version, file=name))
        rc = web.run_gh(["attestation", "verify", str(path), "--repo", web.repo,
                         "--signer-workflow", f"{web.repo}/{RELEASE_WORKFLOW}", "--source-ref", f"refs/tags/v{version}",
                         "--source-digest", commit, "--deny-self-hosted-runners", "--limit", GH_LIMIT])
        if rc != 0:
            out.append(finding("unknown_provenance", version=version, file=name))
    if vkey(version) >= vkey(expected["immutable_from"]):
        if release.get("immutable") is not True:
            out.append(finding("not_immutable", version=version))
        if web.run_gh(["release", "verify", f"v{version}", "--repo", web.repo]) != 0:
            out.append(finding("unknown_release_attestation", version=version))
    on_pypi = (pypi or {}).get(version, {})
    for name in sorted(pypi_names(version)):
        if pypi is None or name not in assets or on_pypi.get(name, ("",))[0] != digest(assets[name]):
            out.append(finding("unknown_pypi", version=version, file=name))
    if registry is not None and version in registry:
        if registry[version] != server_json(web, commit):
            out.append(finding("unknown_registry", version=version))
    if len(out) == before:
        hours = hours_since(release.get("published_at"), now)
        if hours is None:
            out.append(finding("read_failed", source="releases"))
        elif hours >= UNLISTED_HOURS:
            out.append(finding("unknown_unlisted", version=version, hours=hours))
        else:
            out.append(finding("unknown_verified", version=version))


def moment(text) -> datetime | None:
    """A GitHub time as a moment; None when it is no time with a zone."""
    try:
        when = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo is not None else None


def hours_since(text, now: datetime) -> int | None:
    """Whole hours from a GitHub time to now; None when it is no time with a zone."""
    when = moment(text)
    return None if when is None else int((now - when).total_seconds() // 3600)


def check_pypi(pypi, expected: dict, releases: set[str], out: list) -> None:
    """Every version on PyPI has a release and exactly a wheel and an sdist; the listed ones as expected."""
    if pypi.get(""):
        out.append(finding("pypi_odd_file"))
    for version, files in sorted((v, f) for v, f in pypi.items() if v):
        if not VALUE["version"].fullmatch(version):
            out.append(finding("pypi_odd_file"))
            continue
        if files and version not in releases:
            out.append(finding("pypi_without_release", version=version))
        if files and set(files) != pypi_names(version):
            out.append(finding("pypi_files", version=version))
        if any(yanked for _, yanked in files.values()):
            out.append(finding("pypi_yanked", version=version))
    for version, want in sorted(expected["releases"].items()):
        have = {name: sha for name, (sha, _) in pypi.get(version, {}).items()}
        if have != {name: sha for name, sha in want["files"].items() if name in pypi_names(version)}:
            out.append(finding("pypi_files", version=version))


def check_registry(web, registry: dict, statuses: dict, latest: str | None, expected: dict, releases: set[str],
                   out: list) -> None:
    for version in sorted(registry, key=lambda v: vkey(v) if VALUE["version"].fullmatch(v) else (0,)):
        if version not in releases:
            out.append(finding("registry_without_release", version=version))
            continue
        if statuses.get(version) != "active":
            out.append(finding("registry_status", version=version, state=statuses.get(version)))
        want = expected["releases"].get(version)
        if want and registry[version] != server_json(web, want["commit"]):
            out.append(finding("registry_differs", version=version))
    # The registry's own rule for pre-releases is not documented: accept the highest final
    # release or the highest release of all.
    ordered = sorted(releases, key=vkey)
    finals = [v for v in ordered if is_final(v)]
    allowed = {ordered[-1], finals[-1]} if finals else set(ordered[-1:])
    if ordered and latest not in allowed:
        out.append(finding("registry_latest"))


def check_rulesets(web, expected: dict, out: list) -> None:
    listed = [r for r in web.github("rulesets?per_page=100", "rulesets") if r["target"] == "tag"]
    rulesets = {str(r["id"]): web.github(f"rulesets/{r['id']}", "rulesets") for r in listed}
    want = expected["tag_rulesets"]
    if want is None:  # not set up yet (part C of the setup guide)
        for ruleset_id in sorted(rulesets):
            out.append(finding("ruleset_unlisted", id=ruleset_id))
        if not rulesets:
            out.append(finding("ruleset_none"))
        return
    for ruleset_id in sorted(set(want) - set(rulesets)):
        out.append(finding("ruleset_missing", id=ruleset_id))
    for ruleset_id in sorted(set(rulesets) - set(want)):
        out.append(finding("ruleset_unexpected", id=ruleset_id))
    for ruleset_id in sorted(set(rulesets) & set(want)):
        have = rulesets[ruleset_id]
        for field in RULESET_FIELDS:
            now_is, was = have.get(field), want[ruleset_id].get(field)
            if field == "updated_at":  # GitHub writes one moment in the time zone of the request or the account
                now_is, was = moment(now_is) or now_is, moment(was) or was
            if now_is != was:
                out.append(finding("ruleset_changed", id=ruleset_id, field=field))
        bypass = have.get("current_user_can_bypass")
        if bypass is None:
            out.append(finding("ruleset_bypass_unknown", id=ruleset_id))
        elif bypass != "never":
            out.append(finding("ruleset_bypass", id=ruleset_id, state=bypass))


def check_gate(web, out: list, now: datetime) -> None:
    state = web.github(f"actions/workflows/{GATE_WORKFLOW}", "gate")["state"]
    runs = web.github(f"actions/workflows/{GATE_WORKFLOW}/runs?per_page=1&event=schedule&status=completed",
                      "gate")["workflow_runs"]
    if state != "active":
        out.append(finding("gate_disabled", state=state))
    if not runs:
        out.append(finding("gate_never"))
        return
    started = datetime.fromisoformat(str(runs[0]["created_at"]).replace("Z", "+00:00"))
    age = (now - started).total_seconds()
    if age > GATE_MAX_HOURS * 3600:
        out.append(finding("gate_stalled", hours=int(age // 3600)))
    if runs[0].get("conclusion") != "success":
        out.append(finding("gate_failed", state=runs[0].get("conclusion")))


def guarded(out: list, source: str, step, *args):
    """Run one part of the check; what it can't read or understand is an alarm, and the rest goes on."""
    try:
        return step(*args)
    except OutOfTime as error:
        if finding("out_of_time") not in out:
            out.append(finding("out_of_time"))
        out.append(finding("read_failed", source=error.source))
    except ReadError as error:
        out.append(finding("read_failed", source=error.source))
    except (LookupError, TypeError, ValueError, AttributeError):
        out.append(finding("read_failed", source=source))
    return None


def check(web, expected: dict, now: datetime) -> list[dict]:
    out: list[dict] = []
    pypi = guarded(out, "pypi", read_pypi, web)
    registry = guarded(out, "registry", read_registry, web, expected["registry_name"])
    servers, statuses, latest = registry if registry else (None, {}, None)
    with tempfile.TemporaryDirectory() as folder:
        releases = guarded(out, "releases", check_releases, web, expected, out, Path(folder), pypi, servers, now)
    if releases is not None:
        if pypi is not None:
            guarded(out, "pypi", check_pypi, pypi, expected, releases, out)
        if servers is not None:
            guarded(out, "registry", check_registry, web, servers, statuses, latest, expected, releases, out)
    guarded(out, "rulesets", check_rulesets, web, expected, out)
    guarded(out, "gate", check_gate, web, out, now)
    return out


def issue_text(item: dict, run_url: str) -> tuple[str, str]:
    text = sentence(item)
    body = "\n\n".join([
        "Automated message from the release watch (.github/workflows/release-watch.yml).",
        text,
        f"Run: {run_url}",
    ])
    return ("[release watch] " + text)[:250], body


def open_issues(web, findings: list[dict], run_url: str, owner: str) -> int:
    """Open an issue per alarm whose title no open issue of GitHub Actions has yet. Returns the failures."""
    query = "issues?state=open&per_page=100&creator=" + urllib.parse.quote(RELEASE_AUTHOR, safe="")
    open_titles = {str(issue.get("title")) for issue in web.github(query, "issues")}
    failed = 0
    for item in findings:
        if item.get("code") not in MESSAGES or not MESSAGES[item["code"]][0]:  # our flag, not the file's
            continue
        title, body = issue_text(item, run_url)
        if title in open_titles:
            continue
        if web.post_issue(title, body, owner):
            open_titles.add(title)
        else:
            failed += 1
    return failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare releases, PyPI, the MCP Registry, tag rules and the gate with expected.json.")
    sub = parser.add_subparsers(dest="mode", required=True)
    one = sub.add_parser("check")
    one.add_argument("--repo", required=True)
    one.add_argument("--gh", default="gh")
    one.add_argument("--expected", type=Path, default=EXPECTED)
    one.add_argument("--out", type=Path, required=True)
    two = sub.add_parser("issues")
    two.add_argument("findings", type=Path)
    two.add_argument("--repo", required=True)
    two.add_argument("--run-id", type=int, required=True)
    args = parser.parse_args(argv)
    if not REPO.fullmatch(args.repo):
        parser.error("--repo must be owner/name")
    token = os.environ.get("GH_TOKEN", "")
    if args.mode == "issues":
        findings = json.loads(args.findings.read_text(encoding="utf-8"))
        run_url = f"https://github.com/{args.repo}/actions/runs/{args.run_id}"
        failed = open_issues(Web(args.repo, token, "gh"), findings, run_url, args.repo.split("/")[0])
        return 1 if failed else 0
    expected = json.loads(args.expected.read_text(encoding="utf-8"))
    findings = check(Web(args.repo, token, args.gh), expected, datetime.now(UTC))
    args.out.write_text(json.dumps(findings, indent=1) + "\n", encoding="utf-8")
    for item in findings:
        print(("ALARM  " if item["alarm"] else "NOTE   ") + sentence(item))
    alarms = sum(item["alarm"] for item in findings)
    print(f"{alarms} alarm(s), {len(findings) - alarms} note(s)." if findings else "Everything as expected.")
    return 1 if alarms else 0


if __name__ == "__main__":
    sys.exit(main())
