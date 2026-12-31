"""What CI and a release cost and where they failed: the figures for the retrospective after each
release (dev/retrospective.md).

    python scripts/ci_report.py --since v0.4.0 [--until 2026-12-16] [--release v0.5.0] [--logs]
        [--json report.json] [--compare earlier.json] --out report.md

Reads the repository's workflow runs, their jobs and steps from the GitHub REST API through `gh api`
(read-only; GitHub's own runs such as Dependabot and CodeQL are counted, not opened), with --logs
also the logs of failed jobs, and writes a Markdown report: runs per workflow with conclusions and
re-runs, job minutes and queue times per runner, wall-clock time and macOS minutes of a green CI run
and which job finished last, the slowest steps, every failed job on main, on a schedule or for a
tag (each needs a cause; on other branches red is part of the work), jobs that failed and then passed
on the same commit (flake candidates; pull request runs test a merge with the base, which moves, so
they don't count), the tests that failed most, and the phases of the release run; with --logs also the messages
(warnings, notices) GitHub attached to the jobs of the release run and of the newest green CI run on
main. --since and --until take a tag (its commit date, from git) or a date (UTC); --until defaults to
now. --json keeps the main figures, and --compare puts those of an earlier report next to them, for
before and after.

Standard library only; needs `gh` signed in with read access to the repository.
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable

REPO = "selim163/reel-lens-mcp"
MACOS = re.compile(r"^macos-")
FAILED_TEST = re.compile(r"^(?:\S+Z )?FAILED (tests/[^\s\[]+(?:\[[^\n]*?\])?)(?: - |\s*$)", re.M)
ERROR = re.compile(r"^(?:\S+Z )?##\[error\](.*)$", re.M)
STAMP = re.compile(r"^\S+Z ")
# Lines that usually say why a step failed when no test did: uv's error and its last cause, an
# exception, an assertion of pytest, a timeout.
REASON = re.compile(r"^[\s|+]*(error: |cause: |E {3,}\S|[\w.]+(?:Error|Exception|Timeout)\w*: |.*\btimed out\b)")
PROTECTED = re.compile(r"^(main|v\d.*)$")
Api = Callable[[str], object]


def gh_api(path: str) -> object:
    result = subprocess.run(
        ["gh", "api", path], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
    if result.returncode != 0:
        raise RuntimeError(f"gh api {path}: {result.stderr.strip()}")
    return json.loads(result.stdout) if result.stdout.lstrip()[:1] in ("{", "[") else result.stdout


def parse_time(text: str | None) -> datetime.datetime | None:
    return datetime.datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None


def moment(text: str, now: datetime.datetime) -> datetime.datetime:
    """A tag (its commit date, from git), a date or a time (UTC unless it names an offset), in UTC."""
    if text == "now":
        return now
    if text.startswith("v"):
        result = subprocess.run(["git", "log", "-1", "--format=%cI", text], capture_output=True, text=True, check=False)
        if result.returncode != 0 or not result.stdout.strip():
            sys.exit(f"ci_report: no tag {text} here; run `git fetch --tags` first")
        return datetime.datetime.fromisoformat(result.stdout.strip()).astimezone(datetime.timezone.utc)
    value = datetime.datetime.fromisoformat(text)
    if value.tzinfo is None:
        return value.replace(tzinfo=datetime.timezone.utc)
    return value.astimezone(datetime.timezone.utc)  # collect() asks GitHub per UTC day


def quantile(values: list[float], share: float) -> float:
    """The value at `share` of the sorted list (nearest rank), 0 for none."""
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def collect(
    api: Api, repo: str, since: datetime.datetime, until: datetime.datetime
) -> tuple[list[dict], dict[int, list[dict]]]:
    """Runs created in the window (one query per day: GitHub returns at most 1,000 per query) and the
    jobs of every run whose workflow is a file in the repository."""
    days, day = [], since.date()
    while day <= until.date():
        days.append(day.isoformat())
        day += datetime.timedelta(days=1)

    def runs_of(day: str) -> list[dict]:
        found, page = [], 1
        while True:
            answer = api(f"repos/{repo}/actions/runs?per_page=100&page={page}&created={day}")
            found += answer["workflow_runs"]
            if len(answer["workflow_runs"]) < 100:
                return found
            page += 1

    def jobs_of(run: dict) -> tuple[int, list[dict]]:
        found, page = [], 1
        while True:
            answer = api(f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100&page={page}&filter=all")
            found += answer["jobs"]
            if len(answer["jobs"]) < 100:
                return run["id"], found
            page += 1

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        runs = [r for found in pool.map(runs_of, days) for r in found]
        runs = [r for r in runs if since <= parse_time(r["created_at"]) <= until]
        jobs = dict(pool.map(jobs_of, [r for r in runs if not r["path"].startswith("dynamic/")]))
    return runs, jobs


def read_failures(api: Api, repo: str, ids: list[int]) -> dict[int, dict]:
    """The failed tests and error lines in the logs of these jobs; a log GitHub no longer keeps is named."""

    def one(job: int) -> dict:
        try:
            log = api(f"repos/{repo}/actions/jobs/{job}/logs")
        except RuntimeError as error:
            return {"tests": [], "errors": [f"no log: {str(error)[-120:]}"]}
        return failure_of(log if isinstance(log, str) else "")

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        return dict(zip(ids, pool.map(one, ids)))


def release_run(runs: list[dict], tag: str | None) -> dict | None:
    """The newest run of the release workflow for `tag`; a tag set again starts a second one."""
    found = [r for r in runs if tag and r["name"] == "Release" and r["head_branch"] == tag]
    return max(found, key=lambda r: (r["created_at"], r["run_attempt"]), default=None)


def read_annotations(
    api: Api, repo: str, runs: list[dict], rows: list[dict], release: str | None
) -> list[tuple[str, str, int]]:
    """What GitHub attached to the jobs of the release run and the newest green CI run on main:
    level, message and the number of jobs that carry it."""
    newest = release_run(runs, release)
    chosen = [newest] if newest else []
    main = [
        r
        for r in runs
        if r["name"] == "CI"
        and r["event"] == "push"
        and r["head_branch"] == "main"
        and r.get("conclusion") == "success"
    ]
    chosen += sorted(main, key=lambda r: r["created_at"])[-1:]
    attempt = {r["id"]: r.get("run_attempt", 1) for r in chosen}
    ids = [row["id"] for row in rows if row["run"] in attempt and row["attempt"] == attempt[row["run"]]]
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        found = pool.map(lambda i: api(f"repos/{repo}/check-runs/{i}/annotations?per_page=100"), ids)
        counts = collections.Counter(
            (a["annotation_level"], " ".join(a["message"].split())[:200]) for each in found for a in set_of(each)
        )
    return [(level, message, n) for (level, message), n in counts.most_common()]


def set_of(annotations: object) -> list[dict]:
    """The annotations of one job, each message once."""
    seen, unique = set(), []
    for a in annotations if isinstance(annotations, list) else []:
        key = (a.get("annotation_level"), a.get("message"))
        if key not in seen:
            seen.add(key)
            unique.append(a)
    return unique


def failure_of(log: str) -> dict[str, list[str]]:
    """The failed tests of a job's log or, without any, why it failed: GitHub's own error lines other
    than the exit code, else the reason lines in the 40 lines before the first error."""
    tests = sorted(set(FAILED_TEST.findall(log)))
    errors = [e.strip()[:200] for e in ERROR.findall(log) if not e.startswith("Process completed with exit code")]
    if not tests and not errors:
        lines = [STAMP.sub("", line) for line in log.splitlines()]
        end = next((i for i, line in enumerate(lines) if line.startswith("##[error]")), len(lines))
        found = [line.strip(" |+")[:200] for line in lines[max(0, end - 40) : end] if REASON.match(line)]
        causes = [line for line in found if line.startswith("cause: ")]
        found = [line for line in found if not line.startswith("cause: ")][:2] + causes[-1:]
        errors = found or [line.strip()[:200] for line in lines[:end] if line.strip()][-1:]
    return {"tests": tests, "errors": errors[:3]}


def job_rows(runs: list[dict], jobs: dict[int, list[dict]]) -> list[dict]:
    by_id = {r["id"]: r for r in runs}
    rows = []
    for run_id, found in jobs.items():
        run = by_id[int(run_id)]
        for job in found:
            created, started, done = (parse_time(job.get(k)) for k in ("created_at", "started_at", "completed_at"))
            if not (created and started and done) or job.get("conclusion") == "skipped" or done < started:
                continue
            rows.append(
                {
                    "id": job["id"],
                    "run": run["id"],
                    "workflow": run["name"],
                    "event": run["event"],
                    "branch": run["head_branch"],
                    "sha": run["head_sha"],
                    "name": job["name"],
                    "label": (job.get("labels") or ["?"])[0],
                    "conclusion": job.get("conclusion"),
                    "attempt": job.get("run_attempt", 1),
                    "seconds": (done - started).total_seconds(),
                    "queued": max(0.0, (started - created).total_seconds()),
                    "created": job["created_at"],
                    "completed": job["completed_at"],
                    "started": job["started_at"],
                    "steps": job.get("steps") or [],
                }
            )
    return rows


def summarize(
    runs: list[dict],
    jobs: dict[int, list[dict]],
    failures: dict[int, dict] | None = None,
    release: str | None = None,
    annotations: list[tuple[str, str, int]] | None = None,
) -> dict:
    rows = job_rows(runs, jobs)
    summary: dict = {"runs": len(runs), "jobs": len(rows)}
    per_workflow = collections.defaultdict(lambda: collections.Counter())
    for run in runs:
        name = "GitHub's own (Dependabot, CodeQL, ...)" if run["path"].startswith("dynamic/") else run["name"]
        counter = per_workflow[name]
        counter["runs"] += 1
        counter[run.get("conclusion") or "unfinished"] += 1
        counter["re-run"] += run.get("run_attempt", 1) > 1
    summary["workflows"] = {name: dict(c) for name, c in sorted(per_workflow.items(), key=lambda x: -x[1]["runs"])}
    minutes, queues = collections.Counter(), collections.defaultdict(list)
    for row in rows:
        minutes[row["label"]] += row["seconds"] / 60
        queues[row["label"]].append(row["queued"] / 60)
    summary["minutes"] = {label: round(value) for label, value in minutes.most_common()}
    summary["queue"] = {
        label: {
            "jobs": len(v),
            "p50": round(quantile(v, 0.5), 1),
            "p90": round(quantile(v, 0.9), 1),
            "max": round(max(v), 1),
        }
        for label, v in sorted(queues.items())
    }
    summary["ci"] = ci_runs(runs, rows)
    durations = collections.defaultdict(list)
    for row in rows:
        if row["workflow"] == "CI" and row["conclusion"] == "success":
            durations[row["name"]].append(row["seconds"])
    summary["job_p50"] = {name: round(quantile(v, 0.5)) for name, v in sorted(durations.items())}
    summary["slow_steps"] = slow_steps(rows)
    summary["failed_on_main"] = [
        {k: row[k] for k in ("workflow", "event", "branch", "name", "run", "id")}
        | {"sha": row["sha"][:7], **(failures or {}).get(row["id"], {})}
        for row in sorted(rows, key=lambda r: r["created"])
        if row["conclusion"] == "failure"
        and row["event"] != "pull_request"
        and (row["event"] == "schedule" or PROTECTED.match(row["branch"] or ""))
    ]
    passed = {(row["sha"], row["name"]) for row in rows if row["conclusion"] == "success"}
    summary["flaky"] = [
        {
            "name": row["name"],
            "sha": row["sha"][:7],
            "event": row["event"],
            "run": row["run"],
            **(failures or {}).get(row["id"], {}),
        }
        for row in rows
        if row["conclusion"] == "failure" and row["event"] != "pull_request" and (row["sha"], row["name"]) in passed
    ]
    tests = collections.Counter(t for f in (failures or {}).values() for t in f.get("tests", []))
    summary["failed_tests"] = tests.most_common(15)
    summary["failed_jobs"] = sum(row["conclusion"] == "failure" for row in rows)
    summary["release"] = release_phases(runs, rows, release) if release else None
    summary["annotations"] = annotations or []
    return summary


def ci_runs(runs: list[dict], rows: list[dict]) -> dict:
    """CI runs green at the first attempt (a re-run repeats only some jobs, so its times are no
    measure) with the jobs of the newest one: wall-clock minutes, macOS job minutes, the job that
    ended last and how long it queued."""
    by_run = collections.defaultdict(list)
    for row in rows:
        if row["attempt"] == 1:
            by_run[row["run"]].append(row)
    green = [
        r
        for r in runs
        if r["name"] == "CI" and r.get("conclusion") == "success" and r.get("run_attempt", 1) == 1 and r["id"] in by_run
    ]
    # The matrix changes over time: compare only runs with the jobs of the newest green run.
    newest = max(green, key=lambda r: r["created_at"], default=None)
    jobs = {row["name"] for row in by_run[newest["id"]]} if newest else set()
    same = [r for r in green if {row["name"] for row in by_run[r["id"]]} == jobs]
    walls, macos, last_queue, last = [], [], [], collections.Counter()
    for run in same:
        found = by_run[run["id"]]
        start = min(parse_time(row["created"]) for row in found)
        final = max(found, key=lambda row: row["completed"])
        walls.append((parse_time(final["completed"]) - start).total_seconds() / 60)
        macos.append(sum(row["seconds"] for row in found if MACOS.match(row["label"])) / 60)
        last_queue.append(final["queued"] / 60)
        last[final["name"]] += 1
    return {
        "green_runs": len(green),
        "same_jobs": len(same),
        "jobs_per_run": len(jobs),
        "wall_p50": round(quantile(walls, 0.5), 1),
        "wall_p90": round(quantile(walls, 0.9), 1),
        "macos_minutes_p50": round(quantile(macos, 0.5), 1),
        "last_job_queue_p50": round(quantile(last_queue, 0.5), 1),
        "last_job": last.most_common(),
    }


def slow_steps(rows: list[dict], top: int = 12) -> list[tuple[str, str, int]]:
    """The steps of green CI jobs with the highest median duration in seconds."""
    durations = collections.defaultdict(list)
    for row in rows:
        if row["workflow"] != "CI" or row["conclusion"] != "success":
            continue
        for step in row["steps"]:
            started, done = parse_time(step.get("started_at")), parse_time(step.get("completed_at"))
            if started and done and step.get("conclusion") == "success":
                durations[(row["name"], step["name"])].append((done - started).total_seconds())
    medians = [(job, step, round(quantile(v, 0.5))) for (job, step), v in durations.items()]
    return sorted(medians, key=lambda x: -x[2])[:top]


def release_phases(runs: list[dict], rows: list[dict], tag: str) -> dict | None:
    """Tests, approval and publishing of the newest release run for `tag` (its last attempt)."""
    run = release_run(runs, tag)
    if run is None:
        return None
    found = [row for row in rows if row["run"] == run["id"] and row["attempt"] == run["run_attempt"]]
    if not found:
        return {"run": run["id"], "conclusion": run.get("conclusion"), "attempt": run["run_attempt"]}
    start = parse_time(run["created_at"])
    end_of = {row["name"]: parse_time(row["completed"]) for row in found}
    start_of = {row["name"]: parse_time(row["started"]) for row in found}
    minutes = lambda a, b: round((b - a).total_seconds() / 60, 1)  # noqa: E731
    phases = {"run": run["id"], "conclusion": run.get("conclusion"), "attempt": run["run_attempt"]}
    ci = [row for row in found if row["name"].startswith("ci / ")]
    if ci:
        last = max(ci, key=lambda row: row["completed"])
        phases["ci"], phases["last_ci_job"] = minutes(start, parse_time(last["completed"])), last["name"]
    if "pypi" in start_of and "attest" in end_of:
        phases["approval_wait"] = minutes(end_of["attest"], start_of["pypi"])
    phases["total"] = minutes(start, max(end_of.values()))
    return phases


def render(summary: dict, since: datetime.datetime, until: datetime.datetime, earlier: dict | None = None) -> str:
    def was(path: list[str]) -> str:
        value = earlier
        for key in path:
            value = value.get(key) if isinstance(value, dict) else None
        return f" (before: {value})" if earlier is not None and value is not None else ""

    ci = summary["ci"]
    lines = [
        f"# CI and release report, {since:%Y-%m-%d %H:%M} to {until:%Y-%m-%d %H:%M} UTC",
        "",
        f"{summary['runs']} workflow runs, {summary['jobs']} jobs, {summary['failed_jobs']} failed jobs.",
        "",
        "## A CI run green at the first attempt",
        "",
        f"- {ci['same_jobs']} of {ci['green_runs']} green runs had the {ci['jobs_per_run']} jobs of the newest one; "
        f"wall-clock p50 {ci['wall_p50']} min{was(['ci', 'wall_p50'])}, "
        f"p90 {ci['wall_p90']} min{was(['ci', 'wall_p90'])}",
        f"- macOS job minutes per run, p50: {ci['macos_minutes_p50']}{was(['ci', 'macos_minutes_p50'])}",
        f"- The job that ended last waited p50 {ci['last_job_queue_p50']} min for a runner; it was "
        + ", ".join(f"{name} ({n})" for name, n in ci["last_job"]),
        "",
        "## Runs per workflow",
        "",
        "| Workflow | Runs | Conclusions | Re-runs |",
        "|---|---|---|---|",
    ]
    for name, counts in summary["workflows"].items():
        rest = {k: v for k, v in counts.items() if k not in ("runs", "re-run")}
        lines.append(
            f"| {name} | {counts['runs']} | {', '.join(f'{k} {v}' for k, v in rest.items())} | {counts.get('re-run', 0)} |"
        )
    lines += [
        "",
        "## Runners",
        "",
        "| Runner | Job minutes | Jobs | Queue p50 | p90 | max (min) |",
        "|---|---|---|---|---|---|",
    ]
    for label, total in summary["minutes"].items():
        q = summary["queue"].get(label, {})
        lines.append(
            f"| {label} | {total}{was(['minutes', label])} | {q.get('jobs')} | {q.get('p50')} | {q.get('p90')} | {q.get('max')} |"
        )
    lines += ["", "## Slowest steps of green CI jobs (median seconds)", "", "| Job | Step | s |", "|---|---|---|"]
    lines += [f"| {job} | {step} | {seconds} |" for job, step, seconds in summary["slow_steps"]]
    lines += ["", "## CI jobs, median seconds when green", "", "| Job | s |", "|---|---|"]
    lines += [f"| {name} | {s}{was(['job_p50', name])} |" for name, s in summary["job_p50"].items()]
    lines += ["", "## Failed jobs on main, on a schedule or for a tag (each needs a cause)", ""]
    for f in summary["failed_on_main"] or [{"none": True}]:
        if f.get("none"):
            lines.append("None.")
            continue
        detail = "; ".join(f.get("tests") or f.get("errors") or ["(run with --logs for the reason)"])
        lines.append(
            f"- {f['workflow']} / {f['name']} ({f['event']}, {f['branch']} {f['sha']}, run {f['run']}): {detail}"
        )
    lines += ["", "## Failed, then green on the same commit (flake candidates)", ""]
    lines += [
        f"- {f['name']} ({f['event']} {f['sha']}, run {f['run']}): {'; '.join(f.get('tests') or f.get('errors') or ['?'])}"
        for f in summary["flaky"]
    ] or ["None."]
    if summary["failed_tests"]:
        lines += ["", "## Tests that failed most (all failed jobs, pull requests included)", ""]
        lines += [f"- {n} x {test}" for test, n in summary["failed_tests"]]
    if summary["release"]:
        r = summary["release"]
        lines += [
            "",
            "## Release run",
            "",
            f"- Run {r['run']}, attempt {r['attempt']}, {r['conclusion']}: CI {r.get('ci')} min "
            f"(last: {r.get('last_ci_job')}), waiting for the PyPI approval {r.get('approval_wait')} min, "
            f"{r.get('total')} min in all",
        ]
    if summary["annotations"]:
        lines += ["", "## What GitHub noted on the release run and the newest green CI run on main", ""]
        lines += [f"- {level}, {n} job{'s' * (n != 1)}: {message}" for level, message, n in summary["annotations"]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None, api: Api = gh_api) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", required=True, help="tag or date: where the window starts")
    parser.add_argument("--until", default="now", help="tag or date: where it ends (default: now)")
    parser.add_argument("--release", metavar="TAG", help="the release run to break into phases")
    parser.add_argument("--logs", action="store_true", help="read the logs of failed jobs for failed tests and errors")
    parser.add_argument("--json", type=Path, help="also keep the figures as JSON")
    parser.add_argument("--compare", type=Path, help="JSON of an earlier report, shown next to the figures")
    parser.add_argument("--out", type=Path, required=True, help="the Markdown report")
    parser.add_argument("--repo", default=REPO)
    args = parser.parse_args(argv)
    now = datetime.datetime.now(datetime.timezone.utc)
    since, until = moment(args.since, now), moment(args.until, now)
    runs, jobs = collect(api, args.repo, since, until)
    failures, annotations = {}, []
    if args.logs:
        rows = job_rows(runs, jobs)
        failures = read_failures(api, args.repo, [row["id"] for row in rows if row["conclusion"] == "failure"])
        annotations = read_annotations(api, args.repo, runs, rows, args.release)
    summary = summarize(runs, jobs, failures, args.release, annotations)
    earlier = json.loads(args.compare.read_text(encoding="utf-8")) if args.compare else None
    args.out.write_text(render(summary, since, until, earlier), encoding="utf-8")
    if args.json:
        args.json.write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
    print(f"ci_report: {summary['runs']} runs, {summary['jobs']} jobs; report in {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
