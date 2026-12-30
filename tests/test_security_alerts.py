"""scripts/security_alerts.py: open security alerts are counted, and what can't be read is never 0.

A server on 127.0.0.1 stands in for GitHub's API, with answers cut down to the fields of the
examples in GitHub's REST reference. The workflow itself is held in place in tests/test_ci.py.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "security_alerts.py"
_spec = importlib.util.spec_from_file_location("security_alerts", SCRIPT)
security = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(security)

REPO = "selim163/reel-lens-mcp"
COMMIT, BEFORE = "c" * 40, "b" * 40
ANALYSES, CODE, DEPENDABOT = "code-scanning/analyses", "code-scanning/alerts", "dependabot/alerts"
SECRET_LINE = "Secret scanning: NOT CHECKED (a workflow has no right to read this list, look at the page)"


def analysis(language: str, commit: str = COMMIT, error: str = "") -> dict:
    return {"ref": "refs/heads/main", "commit_sha": commit, "category": f"/language:{language}", "error": error}


def code_alert(**changes) -> dict:
    return {"number": 6, "state": "open", "rule": {"id": "py/made-up-rule"},
            "most_recent_instance": {"location": {"path": "src/reel_lens/made_up.py"}}} | changes


def package_alert(advisory="GHSA-rr9w-vmjp-9cg9", package="pillow", manifest="uv.lock", repaired=None) -> dict:
    return {
        "number": 66, "state": "open",
        "dependency": {"package": {"ecosystem": "pip", "name": package}, "manifest_path": manifest},
        "security_advisory": {"ghsa_id": advisory, "summary": "made-up summary"},
        "security_vulnerability": {"first_patched_version": repaired and {"identifier": repaired}},
    }


class GitHub:
    """What each list answers: entries, or (status, headers, body). A list of several answers in
    `turns` is given one after the other, the last one again and again."""

    def __init__(self):
        self.turns = {ANALYSES: [[analysis("python"), analysis("actions")]], CODE: [[]], DEPENDABOT: [[package_alert()]]}
        self.asked = []

    def answer(self, path: str) -> tuple[int, dict, bytes]:
        turns = self.turns[path]
        turn = turns.pop(0) if len(turns) > 1 else turns[0]
        return turn if isinstance(turn, tuple) else (200, {}, json.dumps(turn).encode())


@pytest.fixture
def github(monkeypatch):
    fake = GitHub()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            path = url.path.removeprefix(f"/repos/{REPO}/")
            fake.asked.append((path, parse_qs(url.query), self.headers["Authorization"]))
            status, headers, body = fake.answer(path)
            self.send_response(status)
            for name, value in {"Content-Length": str(len(body)), **headers}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
    thread.start()
    monkeypatch.setattr(security, "API", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(security.time, "sleep", lambda seconds: None)
    monkeypatch.setenv("GH_TOKEN", "made-up-token")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(sys, "argv", ["security_alerts.py", "--repo", REPO, "--commit", COMMIT])
    yield fake
    server.shutdown()
    server.server_close()
    thread.join()


def run(capsys) -> tuple[int, list[str]]:
    code = security.main()
    printed = capsys.readouterr()
    assert printed.err == ""
    for secret in ("made", "GHSA", "CVE", "pillow", "token"):
        assert secret not in printed.out, "the log is public: numbers only"
    lines = printed.out.splitlines()
    assert lines[2:] == [SECRET_LINE, f"The alerts themselves: https://github.com/{REPO}/security"]
    return code, lines[:2]


def test_only_judged_alerts_pass(github, capsys, tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    code, lines = run(capsys)
    assert (code, lines) == (0, ["Code scanning: 0 open, 0 judged before, 0 new", "Dependabot: 1 open, 1 judged before, 0 new"])
    assert (tmp_path / "summary.md").read_text(encoding="utf-8").splitlines()[:3] == [f"- {line}" for line in [*lines, SECRET_LINE]]
    main = {"ref": ["refs/heads/main"], "per_page": ["100"]}
    assert github.asked == [
        (ANALYSES, main, "Bearer made-up-token"),
        (CODE, main | {"state": ["open"]}, "Bearer made-up-token"),
        (DEPENDABOT, {"state": ["open"], "per_page": ["100"]}, "Bearer made-up-token"),
    ]


def test_an_open_code_scanning_alert_fails(github, capsys):
    github.turns[CODE] = [[code_alert()]]
    code, lines = run(capsys)
    assert (code, lines[0]) == (1, "Code scanning: 1 open, 0 judged before, 1 new")


@pytest.mark.parametrize("new", [
    package_alert(advisory="GHSA-aaaa-bbbb-cccc"),
    package_alert(package="made-up"),
    package_alert(manifest="extension/pyproject.toml"),
    package_alert(repaired="13.1.0"),
], ids=["another advisory", "another package", "another file", "a repaired version exists"])
def test_a_dependabot_alert_nobody_judged_fails(github, capsys, new):
    github.turns[DEPENDABOT] = [[package_alert(), new]]
    code, lines = run(capsys)
    assert (code, lines[1]) == (1, "Dependabot: 2 open, 1 judged before, 1 new")


UNREADABLE = {
    "no right": ((403, {}, b'{"message": "made-up answer"}'), "HTTP 403"),
    "switched off": ((404, {}, b""), "HTTP 404"),
    "moved": ((301, {"Location": f"/repos/{REPO}/{CODE}"}, b""), "HTTP 301"),
    "down": ((503, {}, b""), "HTTP 503"),
    "no JSON": ((200, {}, b"<html>made-up"), "no usable answer"),
    "cut short": ((200, {"Content-Length": "99"}, b"[]"), "no usable answer"),
    "no list": ({"message": "made-up answer"}, "unexpected answer"),
    "empty, but no list": ({}, "unexpected answer"),
    "no objects": (["made-up"], "unexpected answer"),
    "other fields": ([{"made-up": 1}], "unexpected answer"),
    "not open": ([code_alert(state="fixed")], "unexpected answer"),
    "more than a page": ((200, {"Link": '<https://api.github.com/made-up>; rel="next"'}, b"[]"), "more than 100 are open"),
}


@pytest.mark.parametrize("path, name, place", [(CODE, "Code scanning", 0), (DEPENDABOT, "Dependabot", 1)])
@pytest.mark.parametrize("answer, why", UNREADABLE.values(), ids=UNREADABLE)
def test_a_list_that_cannot_be_read_is_not_checked_and_never_zero(github, capsys, path, name, place, answer, why):
    github.turns[path] = [answer]
    code, lines = run(capsys)
    assert (code, lines[place]) == (1, f"{name}: NOT CHECKED ({why})")
    assert lines[1 - place].endswith(", 0 new"), "the other list is still counted"
    assert [asked[0] for asked in github.asked if asked[0] != ANALYSES].count(path) == (3 if why in ("HTTP 503", "no usable answer") else 1)


@pytest.mark.parametrize("trouble", [(502, {}, b""), (429, {}, b""), (200, {}, b"")])
def test_a_short_trouble_is_tried_again(github, capsys, trouble):
    github.turns[CODE] = [trouble, trouble, [code_alert()]]
    assert run(capsys) == (1, ["Code scanning: 1 open, 0 judged before, 1 new", "Dependabot: 1 open, 1 judged before, 0 new"])


def test_alerts_are_counted_only_once_codeql_is_done_with_the_commit(github, capsys):
    """Right after a push the list still shows the commit before, so a new alert would be missed."""
    before = [analysis("python", BEFORE), analysis("actions", BEFORE)]
    github.turns[ANALYSES] = [before, [analysis("python"), *before], [analysis("actions"), analysis("python"), *before]]
    github.turns[CODE] = [[code_alert()]]
    code, lines = run(capsys)
    assert (code, lines[0]) == (1, "Code scanning: 1 open, 0 judged before, 1 new")
    assert [path for path, _, _ in github.asked] == [ANALYSES] * 3 + [CODE, DEPENDABOT]


def test_codeql_that_never_finishes_is_not_checked(github, capsys, monkeypatch):
    clock = iter(range(0, 10**6, 300))
    monkeypatch.setattr(security.time, "monotonic", lambda: next(clock))
    github.turns[ANALYSES] = [[analysis("python"), analysis("actions", BEFORE)]]
    code, lines = run(capsys)
    assert (code, lines[0]) == (1, "Code scanning: NOT CHECKED (CodeQL has not finished with this commit)")
    assert [path for path, _, _ in github.asked] == [ANALYSES] * 4 + [DEPENDABOT]


@pytest.mark.parametrize("newest, expected", [("", "0 open, 0 judged before, 0 new"), ("made-up error", "NOT CHECKED (CodeQL reports an error)")])
def test_the_newest_result_of_codeql_counts(github, capsys, newest, expected):
    other = "" if newest else "made-up error"
    github.turns[ANALYSES] = [[analysis("python", error=newest), analysis("actions"), analysis("python", error=other)]]
    code, lines = run(capsys)
    assert (code, lines[0]) == (int(bool(newest)), f"Code scanning: {expected}")
