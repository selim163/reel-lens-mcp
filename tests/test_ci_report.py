"""The figures for the retrospective after a release (scripts/ci_report.py), from a fake GitHub API:
what each figure counts, what it leaves out, and that the script asks GitHub only for what it needs."""

from __future__ import annotations

import datetime
import importlib.util
import json
import re
import sys
import urllib.parse
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASE = datetime.datetime(2026, 12, 1, 10, tzinfo=datetime.timezone.utc)
NOTICE = "Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times."


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ci_report = load_script("ci_report")


def at(minutes: float) -> str:
    return (BASE + datetime.timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(id, name, event, branch, sha, created, conclusion="success", attempt=1, path=None):
    path = path or f".github/workflows/{name.lower()}.yml"
    return {
        "id": id, "name": name, "path": path, "event": event, "head_branch": branch, "head_sha": sha * 40,
        "created_at": at(created), "conclusion": conclusion, "run_attempt": attempt,
    }


def job(id, name, label, created, started, done, conclusion="success", attempt=1, steps=()):
    return {
        "id": id, "name": name, "labels": [label], "created_at": at(created),
        "started_at": at(started) if started is not None else None, "completed_at": at(done) if done is not None else None,
        "conclusion": conclusion, "run_attempt": attempt,
        "steps": [
            {"name": step, "conclusion": "success", "started_at": at(start), "completed_at": at(end)}
            for step, start, end in steps
        ],
    }


UBUNTU, INTEL, ARM = "test (ubuntu-latest, 3.13)", "test (macos-15-intel, 3.13)", "test (macos-26, 3.13)"
RUNS = [
    run(1, "CI", "pull_request", "feature", "a", 0),
    run(2, "CI", "push", "main", "b", 60, attempt=2),
    run(3, "Release", "push", "v9.9.9", "d", 200),
    run(4, "Dependabot Updates", "dynamic", "main", "c", 30, path="dynamic/dependabot/dependabot-updates"),
    run(5, "CI", "push", "main", "c", 120),
    run(6, "Nightly", "schedule", "main", "e", 300, conclusion="failure"),
    run(7, "CI", "push", "main", "f", 2250),  # 2026-12-02 23:30, after the window
    run(8, "CI", "pull_request", "feature", "g", 400, attempt=2),
    run(9, "CI", "pull_request", "other", "h", 500),
    run(10, "CI", "push", "fix/x", "i", 600, conclusion="failure"),
]
JOBS = {
    1: [
        job(11, UBUNTU, "ubuntu-latest", 0, 0.1, 6, steps=[("Install", 0.1, 2), ("Tests", 2, 6)]),
        job(12, INTEL, "macos-15-intel", 0, 10, 20, steps=[("Install", 10, 13), ("Tests", 13, 20)]),
        job(13, "lint", "ubuntu-latest", 0, 0, 0, conclusion="skipped"),
    ],
    2: [
        job(21, UBUNTU, "ubuntu-latest", 60, 60, 65),
        job(22, ARM, "macos-26", 60, 65, 75, conclusion="failure"),
        job(23, ARM, "macos-26", 80, 82, 92, attempt=2),
    ],
    3: [
        job(31, "ci / test (ubuntu-latest, 3.13)", "ubuntu-latest", 200, 200, 206),
        job(32, "ci / test (macos-15-intel, 3.13)", "macos-15-intel", 200, 204, 215),
        job(33, "attest", "ubuntu-latest", 215, 215.5, 216),
        job(34, "pypi", "ubuntu-latest", 216, 219, 220),
        job(35, "github-release", "ubuntu-latest", 220, 220, 221),
    ],
    5: [
        job(51, UBUNTU, "ubuntu-latest", 120, 120, 124),
        job(52, ARM, "macos-26", 120, 121, 131),
        job(53, INTEL, "macos-15-intel", 120, 125, 145),
        job(54, "queued forever", "macos-26", 120, None, None, conclusion=None),
    ],
    6: [job(61, "newest (ubuntu-latest)", "ubuntu-latest", 300, 300, 303, conclusion="failure")],
    7: [job(71, UBUNTU, "ubuntu-latest", 2250, 2250, 2255)],
    8: [
        job(81, UBUNTU, "ubuntu-latest", 400, 400, 402, conclusion="failure"),
        job(82, UBUNTU, "ubuntu-latest", 410, 410, 414, attempt=2),
    ],
    9: [
        job(91, UBUNTU, "ubuntu-latest", 500, 500, 503),
        job(92, ARM, "macos-26", 500, 500.5, 510),
        job(93, INTEL, "macos-15-intel", 500, 502, 522),
    ],
    10: [job(101, UBUNTU, "ubuntu-latest", 600, 600, 601, conclusion="failure")],
}
LOGS = {
    22: "2026-12-01T11:14:00.1234567Z FAILED tests/test_x.py::test_slow[a] - AssertionError: took 3.2 s\n"
    "2026-12-01T11:14:01.0000000Z ##[error]Process completed with exit code 1.\n",
    61: RuntimeError("gh api repos/o/r/actions/jobs/61/logs: HTTP 410: Gone"),
    81: "2026-12-01T16:41:00.0000000Z FAILED tests/test_y.py::test_new - assert False\n",
    101: "error: Failed to download `x==1`\n  cause: Request failed after 3 retries\n  cause: operation timed out\n"
    "##[error]Process completed with exit code 1.\n",
}
ANNOTATIONS = {
    31: [{"annotation_level": "warning", "message": "Node.js 20 actions\nare deprecated."}],
    32: [{"annotation_level": "notice", "message": NOTICE}],
    52: [{"annotation_level": "notice", "message": NOTICE}],
    53: [{"annotation_level": "notice", "message": NOTICE}, {"annotation_level": "notice", "message": NOTICE}],
}


class FakeGitHub:
    """Answers the REST paths the script uses from the tables above and records every call."""

    def __init__(self, runs=RUNS, jobs=JOBS, logs=LOGS, annotations=ANNOTATIONS):
        self.runs, self.jobs, self.logs, self.annotations = runs, jobs, logs, annotations
        self.calls: list[str] = []

    def __call__(self, path: str) -> object:
        self.calls.append(path)
        url = urllib.parse.urlsplit(path)
        query = dict(urllib.parse.parse_qsl(url.query))
        page = slice((int(query.get("page", 1)) - 1) * 100, int(query.get("page", 1)) * 100)
        if url.path == "repos/o/r/actions/runs":
            return {"workflow_runs": [r for r in self.runs if r["created_at"].startswith(query["created"])][page]}
        if found := re.fullmatch(r"repos/o/r/actions/runs/(\d+)/jobs", url.path):
            assert query["filter"] == "all"
            return {"jobs": self.jobs[int(found[1])][page]}
        if found := re.fullmatch(r"repos/o/r/actions/jobs/(\d+)/logs", url.path):
            log = self.logs[int(found[1])]
            if isinstance(log, Exception):
                raise log
            return log
        if found := re.fullmatch(r"repos/o/r/check-runs/(\d+)/annotations", url.path):
            return self.annotations.get(int(found[1]), [])
        raise AssertionError(f"unexpected call {path}")


def report(tmp_path: Path, *extra: str, api=None) -> tuple[dict, str, FakeGitHub]:
    api = api or FakeGitHub()
    out, figures = tmp_path / "report.md", tmp_path / "report.json"
    argv = ["--since", "2026-12-01", "--until", "2026-12-02T23:00", "--repo", "o/r", "--out", str(out)]
    assert ci_report.main([*argv, "--json", str(figures), *extra], api=api) == 0
    return json.loads(figures.read_text(encoding="utf-8")), out.read_text(encoding="utf-8"), api


def test_report_counts_runs_runners_and_green_runs(tmp_path):
    summary, text, api = report(tmp_path)
    assert summary["runs"] == 9  # run 7 started after the window
    assert summary["jobs"] == 20  # skipped and never started jobs have no duration
    assert summary["failed_jobs"] == 4
    assert summary["workflows"] == {
        "CI": {"runs": 6, "success": 5, "re-run": 2, "failure": 1},
        "Release": {"runs": 1, "success": 1, "re-run": 0},
        "GitHub's own (Dependabot, CodeQL, ...)": {"runs": 1, "success": 1, "re-run": 0},
        "Nightly": {"runs": 1, "failure": 1, "re-run": 0},
    }
    assert summary["minutes"] == {"macos-15-intel": 61, "macos-26": 40, "ubuntu-latest": 36}
    assert summary["queue"]["macos-15-intel"] == {"jobs": 4, "p50": 5.0, "p90": 10.0, "max": 10.0}
    # Runs 1, 5 and 9 were green at the first attempt (runs 2 and 8 needed a re-run and are no
    # measure), and only 5 and 9 ran the jobs of the newest green run: run 1 had no macOS 26 job.
    assert summary["ci"] == {
        "green_runs": 3, "same_jobs": 2, "jobs_per_run": 3, "wall_p50": 25.0, "wall_p90": 25.0,
        "macos_minutes_p50": 30.0, "last_job_queue_p50": 5.0, "last_job": [[INTEL, 2]],
    }
    assert summary["job_p50"] == {ARM: 600, INTEL: 1200, UBUNTU: 240}
    assert summary["slow_steps"][:2] == [[INTEL, "Tests", 420], [UBUNTU, "Tests", 240]]
    assert "- 2 of 3 green runs had the 3 jobs of the newest one; wall-clock p50 25.0 min, p90 25.0 min" in text
    assert "| macos-15-intel | 61 | 4 | 5.0 | 10.0 | 10.0 |" in text
    # The script never opens GitHub's own runs, never asks for a day outside the window and, without
    # --logs, reads no logs.
    days = {dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(c).query)).get("created") for c in api.calls}
    assert days == {None, "2026-12-01", "2026-12-02"}
    assert not [c for c in api.calls if "/runs/4/" in c or "/runs/7/" in c or "/logs" in c or "annotations" in c]


def test_failures_on_main_and_flakes_carry_their_reason(tmp_path):
    summary, text, api = report(tmp_path, "--logs")
    # On a branch of its own (run 10) or in a pull request (run 8) red is part of the work.
    reasons = {f["id"]: (f["event"], f.get("tests"), f.get("errors")) for f in summary["failed_on_main"]}
    assert reasons == {
        22: ("push", ["tests/test_x.py::test_slow[a]"], []),
        61: ("schedule", [], ["no log: gh api repos/o/r/actions/jobs/61/logs: HTTP 410: Gone"]),
    }
    # Job 22 passed on the same commit at the re-run; the nightly failure never did. Job 81 did too,
    # but a pull request run tests a merge with main that changes as main moves on.
    assert [(f["name"], f["sha"]) for f in summary["flaky"]] == [(ARM, "bbbbbbb")]
    assert sorted(summary["failed_tests"]) == [["tests/test_x.py::test_slow[a]", 1], ["tests/test_y.py::test_new", 1]]
    assert f"- {ARM} (push bbbbbbb, run 2): tests/test_x.py::test_slow[a]" in text
    assert sorted(int(c.split("/")[-2]) for c in api.calls if c.endswith("/logs")) == [22, 61, 81, 101]
    assert "- Nightly / newest (ubuntu-latest) (schedule, main eeeeeee, run 6): no log: gh api" in text


def test_release_run_is_split_into_tests_approval_and_publishing(tmp_path):
    summary, text, _ = report(tmp_path, "--release", "v9.9.9")
    assert summary["release"] == {
        "run": 3, "conclusion": "success", "attempt": 1, "ci": 15.0,
        "last_ci_job": "ci / test (macos-15-intel, 3.13)", "approval_wait": 3.0, "total": 21.0,
    }
    assert "waiting for the PyPI approval 3.0 min, 21.0 min in all" in text
    summary, _, _ = report(tmp_path, "--release", "v1.0.0")
    assert summary["release"] is None


def test_the_newest_release_run_of_a_tag_counts_even_when_an_older_one_was_re_run():
    """A tag set again starts a second run whose attempt is 1 while the first may have been re-run."""
    older = run(1, "Release", "push", "v9.9.9", "d", 0, conclusion="failure", attempt=2)
    newer = run(2, "Release", "push", "v9.9.9", "e", 60)
    for runs in ([older, newer], [newer, older]):
        assert ci_report.release_phases(runs, [], "v9.9.9") == {"run": 2, "conclusion": "success", "attempt": 1}
        rows = [{"id": 11, "run": 1, "attempt": 2}, {"id": 21, "run": 2, "attempt": 1}]
        api = FakeGitHub(annotations={n: [{"annotation_level": "warning", "message": f"job {n}"}] for n in (11, 21)})
        assert ci_report.read_annotations(api, "o/r", runs, rows, "v9.9.9") == [("warning", "job 21", 1)]


def test_notes_github_attached_come_from_the_release_and_the_newest_green_main_run(tmp_path):
    summary, text, api = report(tmp_path, "--logs", "--release", "v9.9.9")
    # Each job counts a message once; line breaks in a message are folded.
    assert summary["annotations"] == [["notice", NOTICE, 3], ["warning", "Node.js 20 actions are deprecated.", 1]]
    assert f"- notice, 3 jobs: {NOTICE}" in text
    asked = sorted(int(c.split("/")[-2]) for c in api.calls if "annotations" in c)
    assert asked == [31, 32, 33, 34, 35, 51, 52, 53]  # run 2 is older than run 5, runs 1, 8 and 9 are pull requests
    assert "- warning, 1 job: Node.js 20 actions are deprecated." in text


def test_compare_puts_the_earlier_figures_next_to_the_new_ones(tmp_path):
    earlier, _, _ = report(tmp_path)
    earlier["ci"]["wall_p50"], earlier["minutes"]["macos-15-intel"] = 40.7, 90
    (tmp_path / "before.json").write_text(json.dumps(earlier), encoding="utf-8")
    _, text, _ = report(tmp_path, "--compare", str(tmp_path / "before.json"))
    assert "wall-clock p50 25.0 min (before: 40.7)" in text
    assert "| macos-15-intel | 61 (before: 90) |" in text
    assert "| macos-26 | 40 (before: 40) |" in text


def test_collect_reads_every_page(tmp_path):
    runs = [run(1000 + i, "CI", "push", "main", "a", i) for i in range(150)]
    jobs = {r["id"]: [] for r in runs}
    jobs[1000] = [job(i, f"job {i}", "ubuntu-latest", 0, 0, 1) for i in range(130)]
    api = FakeGitHub(runs=runs, jobs=jobs)
    found, found_jobs = ci_report.collect(api, "o/r", BASE, BASE + datetime.timedelta(hours=5))
    assert len(found) == 150 and len(found_jobs[1000]) == 130
    assert any("page=2&created=2026-12-01" in c for c in api.calls)
    assert any(c.startswith("repos/o/r/actions/runs/1000/jobs?per_page=100&page=2") for c in api.calls)


@pytest.mark.parametrize(
    ("log", "tests", "errors"),
    [
        (  # a parametrized test whose id holds spaces and brackets
            "2026-12-14T09:00:00.1Z FAILED tests/test_server.py::test_paths[//[draft/clip.mp4-File not found] - "
            "AssertionError: Regex pattern did not match.\n2026-12-14T09:00:01.2Z ##[error]Process completed with exit code 1.\n",
            ["tests/test_server.py::test_paths[//[draft/clip.mp4-File not found]"],
            [],
        ),
        (  # uv could not download: its error and the last cause
            "Downloading ruff (9.8MiB)\nerror: Failed to download `typing-inspection==0.4.5`\n"
            "  cause: Request failed after 3 retries in 53.3s\n  cause: client error (Connect)\n  cause: operation timed out\n\n"
            "hint: `typing-inspection` was included because ...\nci_install: uv failed (exit 2, its message above)\n"
            "##[error]Process completed with exit code 1.\n",
            [],
            ["error: Failed to download `typing-inspection==0.4.5`", "cause: operation timed out"],
        ),
        (  # an exception in a traceback, inside an exception group
            "  |   File \"session.py\", line 586, in send_request\n  | mcp.shared.exceptions.MCPError: Connection closed\n"
            "  +------------------------------------\n##[error]Process completed with exit code 1.\n",
            [],
            ["mcp.shared.exceptions.MCPError: Connection closed"],
        ),
        (  # GitHub says why itself
            "##[error]The action 'Install espeak-ng for test speech' has timed out after 5 minutes.\n",
            [],
            ["The action 'Install espeak-ng for test speech' has timed out after 5 minutes."],
        ),
        (  # nothing that looks like a reason: the last line before the error
            "| 3.14 | yes | no |\n\n- Python 3.14 on Windows ARM64: yes (was no).\n\n##[error]Process completed with exit code 1.\n",
            [],
            ["- Python 3.14 on Windows ARM64: yes (was no)."],
        ),
    ],
)
def test_a_failed_job_log_gives_its_tests_or_its_reason(log, tests, errors):
    assert ci_report.failure_of(log) == {"tests": tests, "errors": errors}


@pytest.mark.parametrize(
    ("values", "share", "expected"),
    [([], 0.5, 0.0), ([3.0], 0.9, 3.0), ([4.0, 1.0, 3.0, 2.0], 0.5, 3.0), ([float(i) for i in range(1, 11)], 0.9, 10.0)],
)
def test_quantile_is_the_nearest_rank(values, share, expected):
    assert ci_report.quantile(values, share) == expected


def test_window_takes_dates_times_and_refuses_a_tag_git_does_not_know():
    now = datetime.datetime(2026, 12, 16, 18, 21, tzinfo=datetime.timezone.utc)
    assert ci_report.moment("now", now) == now
    assert ci_report.moment("2026-12-05", now) == datetime.datetime(2026, 12, 5, tzinfo=datetime.timezone.utc)
    assert ci_report.moment("2026-12-05T08:00+01:00", now).astimezone(datetime.timezone.utc).hour == 7
    with pytest.raises(SystemExit, match="no tag v0.0.0-none here"):
        ci_report.moment("v0.0.0-none", now)


def test_a_window_with_an_offset_covers_the_utc_days_it_touches():
    """GitHub is asked per UTC day: 00:30 at +02:00 is still the day before, 23:00 at -02:00 the day after."""
    now = datetime.datetime(2026, 12, 16, tzinfo=datetime.timezone.utc)
    since, until = ci_report.moment("2026-12-01T00:30+02:00", now), ci_report.moment("2026-12-01T23:00-02:00", now)
    assert f"{since:%Y-%m-%d %H:%M} {until:%Y-%m-%d %H:%M}" == "2026-11-30 22:30 2026-12-02 01:00"
    early, late = run(1, "CI", "push", "main", "a", -11 * 60), run(2, "CI", "push", "main", "b", 14.5 * 60)
    api = FakeGitHub(runs=[early, late], jobs={1: [], 2: []})
    runs, _ = ci_report.collect(api, "o/r", since, until)
    assert [r["id"] for r in runs] == [1, 2]
