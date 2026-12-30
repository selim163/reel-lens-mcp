"""The CI safety net: what the workflows run, where, and with which versions.

ci.yml runs on pull requests and pushes to main: the tests with branch coverage on Linux, Windows
and macOS (Apple silicon and Intel) with Python 3.11 to 3.14 and natively on Windows on ARM, in UTC
and in Berlin time, a run with the oldest dependency versions pyproject.toml allows, the real
Whisper transcription with the model kept in the Actions cache on Linux and Windows (x64 and ARM64),
and the Claude Desktop extension on macOS and Windows on ARM too. nightly.yml runs the tests
every night with the newest versions of everything, yt-dlp's nightly build included, in Tokyo
time. These tests keep the workflows from losing any of that unnoticed, and check the scripts they
call (scripts/ci_install.py, scripts/ci_timezone.py, scripts/ci_tests.py) without a network.
"""

from __future__ import annotations

import importlib.util
import itertools
import os
import re
import subprocess
import sys
import threading
import time
import tomllib
import urllib.request
from io import BytesIO
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace

import pytest
import yaml  # PyYAML comes with faster-whisper (through huggingface-hub)
from conftest import undisturbed

from reel_lens import PYTHON

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def load_workflow(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


CI = load_workflow("ci.yml")
NIGHTLY = load_workflow("nightly.yml")
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
fresh = load_script("check_fresh_install")  # ci_install imports built_packages from it
support = load_script("check_python_support")
install = load_script("ci_install")
timezone = load_script("ci_timezone")
ci_tests = load_script("ci_tests")

# The checks main requires (branch protection). Renaming a job or adding a matrix key to these
# combinations renames the check, and main would wait for a check that never comes.
REQUIRED = {
    "test (ubuntu-24.04, 3.11)",
    "test (ubuntu-24.04, 3.13)",
    "test (windows-latest, 3.11)",
    "test (windows-latest, 3.13)",
    "whisper",
    "package",
    "security",
}
INTEL_MAC = "macos-15-intel"
ARM_WINDOWS = "windows-11-arm"


def combinations(job: dict) -> list[dict]:
    """The matrix entries of a job, after exclude and include, as GitHub expands them: an include
    entry extends every original combination whose original values it keeps, and only when it fits
    none becomes a combination of its own, which later include entries never extend ("Expanding or
    adding matrix configurations")."""
    matrix = job["strategy"]["matrix"]
    keys = [k for k in matrix if k not in ("include", "exclude")]
    entries = [dict(zip(keys, values)) for values in itertools.product(*(matrix[k] for k in keys))] if keys else []
    for rule in matrix.get("exclude", []):
        entries = [e for e in entries if any(e.get(k) != v for k, v in rule.items())]
    added = []
    for extra in matrix.get("include", []):
        matching = [e for e in entries if all(e.get(k) == v for k, v in extra.items() if k in keys)]
        if matching:
            for e in matching:
                e.update(extra)
        else:
            added.append(dict(extra))
    return entries + added


def check_names(workflow: dict) -> set[str]:
    """Check names as GitHub shows them: the job's name (its ID without one), and for a matrix job
    the matrix values in brackets after it."""
    names = set()
    for job_id, job in workflow["jobs"].items():
        name = job.get("name", job_id)
        if "strategy" not in job:
            names.add(name)
            continue
        for entry in combinations(job):
            names.add(f"{name} ({', '.join(str(v) for v in entry.values())})")
    return names


def workflow_files() -> list[Path]:
    return sorted([*WORKFLOWS.glob("*.yml"), *WORKFLOWS.glob("*.yaml")])


def steps(job: dict) -> list[dict]:
    return job["steps"]


def runs(job: dict) -> str:
    return "\n".join(s.get("run", "") for s in steps(job))


def step_running(job: dict, text: str) -> dict:
    (step,) = [s for s in steps(job) if text in s.get("run", "")]
    return step


def cache_step(job: dict) -> dict:
    (step,) = [s for s in steps(job) if s.get("uses", "").startswith("actions/cache@")]
    return step


def test_matrix_expansion_follows_github():
    """GitHub's own example ("Expanding or adding matrix configurations"), plus one entry: an
    include entry that fits no original combination becomes a combination of its own, and later
    include entries never extend it. The helper used to merge them, which would have turned the
    two Windows on ARM jobs of fresh-install into one."""
    job = {"strategy": {"matrix": {
        "fruit": ["apple", "pear"],
        "animal": ["cat", "dog"],
        "include": [
            {"color": "green"},
            {"color": "pink", "animal": "cat"},
            {"fruit": "apple", "shape": "circle"},
            {"fruit": "banana"},
            {"fruit": "banana", "animal": "cat"},
            {"fruit": "banana", "shape": "square"},
        ],
    }}}
    assert combinations(job) == [
        {"fruit": "apple", "animal": "cat", "color": "pink", "shape": "circle"},
        {"fruit": "apple", "animal": "dog", "color": "green", "shape": "circle"},
        {"fruit": "pear", "animal": "cat", "color": "pink"},
        {"fruit": "pear", "animal": "dog", "color": "green"},
        {"fruit": "banana"},
        {"fruit": "banana", "animal": "cat"},
        {"fruit": "banana", "shape": "square"},
    ]
    # A matrix of include entries only: each one is a job
    assert combinations({"strategy": {"matrix": {"include": [{"os": "a"}, {"os": "a", "x": 1}]}}}) == [
        {"os": "a"}, {"os": "a", "x": 1},
    ]


# --- ci.yml -------------------------------------------------------------------------------------


def test_main_still_gets_every_required_check():
    assert REQUIRED <= check_names(CI)


def test_main_still_gets_no_check_of_the_same_name_from_another_workflow():
    """GitHub: "Using the same job name in multiple workflows can cause ambiguous status check
    results and block pull requests from being merged" (About protected branches)."""
    assert {p.name for p in workflow_files()} >= {"ci.yml", "nightly.yml"}
    for path in workflow_files():
        if path.name != "ci.yml":
            assert not REQUIRED & check_names(load_workflow(path.name)), path.name


def test_tests_run_on_every_os_and_python_that_users_have():
    entries = {(e["os"], e["python"]) for e in combinations(CI["jobs"]["test"])}
    for os_name in ("ubuntu-24.04", "windows-latest", "macos-26"):
        assert {(os_name, v) for v in ("3.11", "3.12", PYTHON, "3.14")} <= entries
    # Intel Macs up to the last Python onnxruntime has Intel Mac wheels for; 3.12 is what the docs
    # give Intel Macs on macOS 12
    assert {(INTEL_MAC, "3.11"), (INTEL_MAC, "3.12"), (INTEL_MAC, PYTHON)} <= entries
    assert (INTEL_MAC, "3.14") not in entries
    assert support.SUPPORT["3.14"]["macOS Intel"] == "no"


def test_ci_runs_once_per_commit():
    """Pushes to every branch plus pull requests ran each pull request commit twice."""
    triggers = CI[True]  # PyYAML reads the key `on` as True
    assert triggers["push"] == {"branches": ["main"]}
    assert {"pull_request", "workflow_dispatch", "workflow_call"} <= set(triggers)


def test_only_a_pull_requests_older_run_is_cancelled():
    """GitHub cancels a run that waits in a concurrency group when the next one arrives, even
    without cancel-in-progress ("Control the concurrency of workflows and jobs"). So only pull
    requests share a group (per pull request); every other run, on main, by hand or for a release,
    gets its own through the run ID and always finishes."""
    assert CI["concurrency"] == {
        "group": "ci-${{ github.workflow }}-${{ github.event.pull_request.number || github.run_id }}",
        "cancel-in-progress": "${{ github.event_name == 'pull_request' }}",
    }


def test_failures_are_never_swallowed():
    """A step that can't fail checks nothing: no `||` fallback, no continue-on-error."""
    for workflow in (CI, NIGHTLY):
        for job_id, job in workflow["jobs"].items():
            assert "continue-on-error" not in job, job_id
            for step in job.get("steps", []):
                assert "continue-on-error" not in step, (job_id, step)
                assert not re.search(r"\|\||\bset \+e\b|\bexit 0\b|; *(true|:)\s*$", step.get("run", ""), re.M), (job_id, step)
    exact = [
        (CI, "test", ["python scripts/ci_tests.py --coverage --minutes 35", "python -m coverage report"]),
        (CI, "lowest", ["python scripts/ci_tests.py --minutes 30"]),
        (CI, "whisper", ["python -m pytest -q -m integration -rs"]),
        (CI, "whisper-windows", ["espeak-ng --version", "python -m pytest -q -m integration -rs"]),
        (NIGHTLY, "latest", ["python scripts/ci_tests.py --minutes 35"]),
        (NIGHTLY, "whisper-newest", ["python -m pytest -q -m integration -rs"]),
    ]
    for workflow, job_id, lines in exact:
        assert set(lines) <= {s.get("run", "") for s in steps(workflow["jobs"][job_id])}, job_id


def test_no_job_or_step_is_switched_off():
    """`if: false` on a job or step skips it and the run stays green. Only these may depend on where
    they run; the install and the tests themselves never do."""
    conditions = set()
    for file, workflow in (("ci.yml", CI), ("nightly.yml", NIGHTLY)):
        for job_id, job in workflow["jobs"].items():
            if "if" in job:
                conditions.add((file, job_id, None, job["if"]))
            for step in job.get("steps", []):
                if "if" in step:
                    conditions.add((file, job_id, step.get("name") or step["uses"].split("@")[0], step["if"]))
    assert conditions == {
        ("ci.yml", "extension", "Put uv where `brew install uv` would", "runner.os == 'macOS'"),
        ("ci.yml", "extension", "actions/upload-artifact", "runner.os == 'Linux'"),
        ("ci.yml", "security", "Audit the locked dependencies", "github.ref_type != 'tag'"),
        ("ci.yml", "security", "Check that each pinned action is the release its comment names", "github.ref_type != 'tag'"),
        # the wheels Intel Macs build (test_intel_macs_build_each_wheel_once_per_runner_image)
        ("ci.yml", "test", "Runner image", f"matrix.os == '{INTEL_MAC}'"),
        (
            "ci.yml", "test", "Wheels built from source in an earlier run on this image",
            f"matrix.os == '{INTEL_MAC}' && github.ref_type != 'tag'",
        ),
        (
            "ci.yml", "test", "Keep the wheels uv built for the next run",
            f"matrix.os == '{INTEL_MAC}' && github.ref_type != 'tag' && steps.install.outputs.built != ''",
        ),
        # no cache in a release run (test_a_release_run_restores_no_cache)
        ("ci.yml", "whisper", "Keep the Whisper model between runs", "github.ref_type != 'tag'"),
        ("ci.yml", "whisper-windows", "Keep the Whisper model between runs", "github.ref_type != 'tag'"),
    }


def test_test_steps_run_in_bash_on_every_os():
    """The steps use bash syntax ("$ZONE", ${MAY_BUILD:+...}); Windows' default shell is pwsh."""
    for job in (CI["jobs"]["test"], CI["jobs"]["whisper-windows"], NIGHTLY["jobs"]["latest"]):
        assert job["defaults"]["run"]["shell"] == "bash"


def test_actions_are_pinned_by_commit():
    """A tag can be moved to other code; a commit SHA can't (zizmor checks this in CI too)."""
    for workflow in (CI, NIGHTLY):
        for job_id, job in workflow["jobs"].items():
            for step in job.get("steps", []):
                if "uses" in step:
                    assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", step["uses"]), (job_id, step["uses"])


def test_security_job_compares_action_pins_with_their_tags():
    """zizmor runs offline and compares no pin with its tag (tests/test_action_pins.py has the
    script's own tests). The step runs the checked-out script, after zizmor has looked at the
    workflows, and in a job that holds no secret and no write right."""
    job = CI["jobs"]["security"]
    lines = [s.get("run", "") for s in steps(job)]
    assert lines.index("python scripts/check_action_pins.py") > lines.index("zizmor --offline --strict-collection --format plain .")
    assert steps(job)[0]["uses"].startswith("actions/checkout@") and steps(job)[0]["with"] == {"persist-credentials": False}
    assert step_running(job, "check_action_pins.py").keys() == {"name", "if", "run"}
    assert CI["permissions"] == {"contents": "read"} and "permissions" not in job and "environment" not in job
    # no secret and no token of the run: the job runs a script and tools from the pull request
    assert "env" not in job and all("env" not in step for step in steps(job))
    assert not re.search(r"secrets\.|github\.token|GITHUB_TOKEN|GH_TOKEN", yaml.safe_dump(job))


# Advisories the audit leaves out, each with the locked version it was judged for.
AUDIT_EXCEPTIONS = {"CVE-2026-137940": ("pillow", "13.0.0")}


def test_the_audit_leaves_out_only_judged_advisories():
    """An exception hides one advisory for good, so each one is listed here and ends with the
    version it was judged for: when uv.lock moves on, take it out of ci.yml and of this list, and
    add it again only if the audit still needs it."""
    left_out = "".join(f" --ignore-vuln {advisory}" for advisory in AUDIT_EXCEPTIONS)
    assert [line.strip() for line in runs(CI["jobs"]["security"]).splitlines() if "pip-audit" in line] == [
        'uvx --python 3.13 pip-audit==2.10.1 -r "$requirements" --require-hashes --disable-pip'
        f" --progress-spinner off --strict{left_out}"
    ]
    assert [f.name for f in workflow_files() if "--ignore-vuln" in f.read_text(encoding="utf-8")] == ["ci.yml"]
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    for advisory, (name, version) in AUDIT_EXCEPTIONS.items():
        locked = {p["version"] for p in lock["package"] if p["name"] == name}
        assert locked == {version}, f"{advisory} was judged for {name} {version}: remove the exception"


def test_the_audit_and_the_alert_count_leave_out_the_same_advisories():
    """An exception in only one of them outlives its reason there."""
    judged = load_script("security_alerts").JUDGED
    assert {entry["cve"]: entry["package"] for entry in judged.values()} == {cve: name for cve, (name, _) in AUDIT_EXCEPTIONS.items()}
    assert {entry["manifest"] for entry in judged.values()} == {"uv.lock"}


def test_reel_lens_does_not_use_pillows_imagemath():
    """The reason for leaving out CVE-2026-137940: only ImageMath's divide and modulo can crash."""
    files = [f for folder in ("src", "scripts", "extension") for f in (ROOT / folder).rglob("*.py")]
    assert any(f.name == "frames.py" for f in files)
    assert [f for f in files if "imagemath" in f.read_text(encoding="utf-8").lower()] == []


def test_zizmor_fails_on_a_workflow_it_cannot_read():
    """By default zizmor only warns about a workflow that does not fit GitHub's schema, leaves it
    out and still exits 0 when the others are clean (measured with 1.33.1). Such a file would go
    unaudited; with --strict-collection it fails the job."""
    (command,) = [s["run"] for s in steps(CI["jobs"]["security"]) if s.get("run", "").startswith("zizmor ")]
    assert command.split() == ["zizmor", "--offline", "--strict-collection", "--format", "plain", "."]


def test_whisper_jobs_make_the_test_speech():
    """Without espeak-ng the real transcription test is skipped and the job stays green."""
    for job in (CI["jobs"]["whisper"], NIGHTLY["jobs"]["whisper-newest"]):
        assert "sudo apt-get install -y --no-install-recommends espeak-ng" in runs(job)
    # Windows: espeak-ng's own installer, run only once its SHA-256 matches the pinned one, and the
    # tests' shell must find the program before they start
    job = CI["jobs"]["whisper-windows"]
    (setup,) = [s for s in steps(job) if "msiexec" in s.get("run", "")]
    assert setup["shell"] == "pwsh" and setup["timeout-minutes"] <= 10
    assert re.fullmatch(
        r"https://github\.com/espeak-ng/espeak-ng/releases/download/[\d.]+/espeak-ng-X64\.msi", setup["env"]["ESPEAK_URL"]
    )
    assert re.fullmatch(r"[0-9A-F]{64}", setup["env"]["ESPEAK_SHA256"])
    script = setup["run"]
    assert "Get-FileHash -Algorithm SHA256" in script
    assert "-ne $env:ESPEAK_SHA256) { throw" in script
    assert script.index("Get-FileHash") < script.index("msiexec")
    assert "$install.ExitCode -ne 0) { throw" in script and "GITHUB_PATH" in script
    order = steps(job)
    found = step_running(job, "espeak-ng --version")
    assert order.index(setup) < order.index(found) < order.index(step_running(job, "-m integration"))


def test_every_job_uses_the_same_uv():
    """The version in CLAUDE.md's Tooling table; W1-e's updater tests need uv in the test jobs."""
    texts = [(WORKFLOWS / name).read_text(encoding="utf-8") for name in ("ci.yml", "nightly.yml")]
    pins = set(re.findall(r"\buv==([\d.]+)", "\n".join(texts)))
    assert len(pins) == 1, pins
    (pin,) = pins
    assert f"| uv | {pin} in CI |" in (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    for workflow, job_id in [
        (CI, "test"), (CI, "lowest"), (CI, "whisper"), (CI, "whisper-windows"), (NIGHTLY, "latest"), (NIGHTLY, "whisper-newest"),
    ]:
        assert f"uv=={pin}" in runs(workflow["jobs"][job_id]), job_id


def test_tests_measure_branch_coverage_against_the_floor_in_pyproject():
    script = runs(CI["jobs"]["test"])
    assert "python scripts/ci_tests.py --coverage" in script
    assert "python -m coverage report" in script
    assert "fail-under" not in script and "fail_under" not in script  # pyproject.toml decides
    assert PYPROJECT["tool"]["coverage"]["run"]["branch"] is True
    assert PYPROJECT["tool"]["coverage"]["report"]["fail_under"] >= 93


def test_ci_builds_nothing_from_source_except_cryptography_on_intel_macs():
    """Runners have compilers that most users lack, so a source build there would hide a missing
    wheel. Only Intel Macs build cryptography, which has no Intel Mac wheels (SUPPORT)."""
    known = support.SUPPORT[PYTHON]["macOS Intel"].removeprefix("builds ")
    for workflow, job_id in [(CI, "test"), (NIGHTLY, "latest")]:
        job = workflow["jobs"][job_id]
        step = step_running(job, "scripts/ci_install.py")
        assert "${MAY_BUILD:+--may-build \"$MAY_BUILD\"}" in step["run"]
        assert step["env"]["MAY_BUILD"] == f"${{{{ matrix.os == '{INTEL_MAC}' && '{known}' || '' }}}}"
    for workflow, job_id in [(CI, "lowest"), (CI, "whisper"), (CI, "whisper-windows"), (NIGHTLY, "whisper-newest")]:
        assert "--may-build" not in runs(workflow["jobs"][job_id]), job_id
    start = step_running(CI["jobs"]["extension"], "scripts/check_mcpb.py")
    assert start["env"]["UV_NO_BUILD"] == "1"


@pytest.mark.parametrize("workflow, job_id", [(CI, "test"), (CI, "lowest"), (NIGHTLY, "latest")])
def test_the_tests_end_themselves_before_the_job_is_ended(workflow, job_id):
    """GitHub stops only the shell around the script, so the log would not show where a test hangs.
    Ten minutes are left for what comes before the tests."""
    job = workflow["jobs"][job_id]
    (minutes,) = re.findall(r"scripts/ci_tests\.py .*--minutes (\d+)$", runs(job), re.MULTILINE)
    assert 20 <= int(minutes) <= job["timeout-minutes"] - 10


def zone_before_tests(job: dict) -> bool:
    order = [s.get("run", "") for s in steps(job)]
    zone = next(i for i, r in enumerate(order) if "scripts/ci_timezone.py" in r)
    tests = [i for i, r in enumerate(order) if "scripts/ci_tests.py" in r or "pytest" in r]
    return bool(tests) and zone < min(tests)


def test_tests_run_in_utc_and_in_berlin_time():
    """A time zone bug (Retry-After dates, #27) showed only outside UTC; Berlin has daylight
    saving time, so the offset changes over the year."""
    step = step_running(CI["jobs"]["test"], "scripts/ci_timezone.py")
    assert step["env"]["ZONE"] == "${{ matrix.python == '3.11' && 'UTC' || 'Europe/Berlin' }}"
    assert zone_before_tests(CI["jobs"]["test"])


def test_lowest_versions_run_on_every_os():
    job = CI["jobs"]["lowest"]
    assert {e["os"] for e in combinations(job)} == {"ubuntu-24.04", "windows-latest", "macos-26"}
    setup = [s for s in steps(job) if s.get("uses", "").startswith("actions/setup-python@")]
    # numpy 1.24.0 and Pillow 10.0.0, the floors, have no wheels for newer Pythons
    assert [s["with"]["python-version"] for s in setup] == ["3.11"]
    assert "python scripts/ci_install.py --lowest" in runs(job)
    assert "python scripts/ci_tests.py" in runs(job)


def test_whisper_keeps_the_model_in_the_actions_cache():
    """Hugging Face rate-limits shared runner addresses, so the model is fetched only on a cache
    miss, and again whenever the download code (models.py) changes."""
    for job in (CI["jobs"]["whisper"], CI["jobs"]["whisper-windows"], NIGHTLY["jobs"]["whisper-newest"]):
        cache = cache_step(job)
        test = step_running(job, "-m integration")
        folder = test["env"]["REEL_LENS_TEST_CACHE"]
        assert folder.startswith("${{ runner.temp }}/")
        assert cache["with"]["path"] == f"{folder}/models"
        assert cache["with"]["key"] == "whisper-tiny-${{ hashFiles('src/reel_lens/models.py') }}"
        assert "restore-keys" not in cache["with"]  # an older model would hide a broken download
        assert test["env"]["REEL_LENS_INTEGRATION"] == "1"
    source = (ROOT / "tests" / "test_integration.py").read_text(encoding="utf-8")
    assert 'os.environ.get("REEL_LENS_TEST_CACHE")' in source


def test_intel_macs_build_each_wheel_once_per_runner_image():
    """cryptography has no Intel Mac wheels, so each Intel test job built it, about 160 s of the
    scarcest runners (median of the install step, 2026-12-14 to 12-16). The same version on the
    same runner image and Python gives the same wheel, so the job keeps what uv built itself
    (ci_install.py --keep-built: `uv cache prune --ci`, never a downloaded wheel), restores the
    newest entry for its image and Python, and saves only after uv built something. A new user's
    first install is still checked from scratch: the other jobs keep no such cache."""
    job = CI["jobs"]["test"]
    intel = f"matrix.os == '{INTEL_MAC}' && github.ref_type != 'tag'"  # test_a_release_run_restores_no_cache
    (image,) = [s for s in steps(job) if s.get("id") == "image"]
    (restore,) = [s for s in steps(job) if s.get("uses", "").startswith("actions/cache/restore@")]
    (save,) = [s for s in steps(job) if s.get("uses", "").startswith("actions/cache/save@")]
    setup = step_running(job, "scripts/ci_install.py")
    assert image["if"] == f"matrix.os == '{INTEL_MAC}'" and restore["if"] == intel and "${ImageVersion" in image["run"]
    assert setup["id"] == "install" and save["if"] == f"{intel} && steps.install.outputs.built != ''"
    assert '${KEEP_BUILT:+--keep-built "$KEEP_BUILT"}' in setup["run"]
    assert setup["env"]["KEEP_BUILT"] == f"${{{{ {intel} && format('{{0}}/uv-built', runner.temp) || '' }}}}"
    prefix = "built-${{ steps.image.outputs.version }}-py${{ matrix.python }}-"
    assert restore["with"] == {
        "path": "${{ runner.temp }}/uv-built",
        "key": f"{prefix}${{{{ github.run_id }}}}-${{{{ github.run_attempt }}}}",
        "restore-keys": prefix,
    }
    assert save["with"] == {"path": restore["with"]["path"], "key": restore["with"]["key"]}
    order = steps(job)
    tests = step_running(job, "scripts/ci_tests.py")
    assert order.index(image) < order.index(restore) < order.index(setup) < order.index(save) < order.index(tests)
    for workflow, job_id in [(CI, "lowest"), (CI, "fresh-install"), (CI, "extension"), (NIGHTLY, "latest")]:
        assert not [s for s in steps(workflow["jobs"][job_id]) if "actions/cache" in s.get("uses", "")], job_id
        assert "--keep-built" not in runs(workflow["jobs"][job_id]), job_id


def test_a_release_run_restores_no_cache():
    """release.yml runs ci.yml for the tag before it publishes, and a tag run reads `main`'s
    caches, which every push to `main`, the nightly run and a run by hand on `main` can write.
    Restoring an entry doesn't check what its archive holds, and files in it can land outside the
    cached path, so code that ran once in one of those runs could run again in the run that
    publishes, and replace the `dist` artifact there. In a tag run no job restores or saves a
    cache: the Whisper model comes from Hugging Face (its files are checked against pinned SHA-256s)
    and Intel Macs build cryptography again. gate.yml, which holds the gate app's key, has none."""
    no_tag = "github.ref_type != 'tag'"
    cached = []
    for job_id, job in CI["jobs"].items():
        for step in steps(job):
            if step.get("uses", "").startswith("actions/cache"):
                cached.append(job_id)
                assert no_tag in step.get("if", ""), (job_id, step.get("name"))
    assert sorted(cached) == ["test", "test", "whisper", "whisper-windows"]
    assert no_tag in step_running(CI["jobs"]["test"], "scripts/ci_install.py")["env"]["KEEP_BUILT"]
    release = load_workflow("release.yml")
    assert release["jobs"]["ci"]["uses"].startswith("./.github/workflows/ci.yml")
    for name, workflow in (("release.yml", release), ("gate.yml", load_workflow("gate.yml"))):
        for job_id, job in workflow["jobs"].items():
            assert not [s for s in job.get("steps", []) if "actions/cache" in s.get("uses", "")], (name, job_id)
    # An action can bring a cache of its own, as setup-python does with `cache`. So these runs use
    # only the actions named here; look for a cache in a new one before it joins them.
    known = {"cache", "cache/restore", "cache/save", "checkout", "setup-python", "upload-artifact", "download-artifact"}
    known = {f"actions/{name}" for name in (*known, "attest", "create-github-app-token")}
    known |= {"pypa/gh-action-pypi-publish", "sigstore/cosign-installer"}
    for name, workflow in (("ci.yml", CI), ("release.yml", release), ("gate.yml", load_workflow("gate.yml"))):
        for job_id, job in workflow["jobs"].items():
            for step in job.get("steps", []):
                action = step.get("uses", "").partition("@")[0]
                assert not action or action in known, (name, job_id, action)
                assert action != "actions/setup-python" or "cache" not in step.get("with", {}), (name, job_id)


def test_source_builds_retry_a_failed_crate_download_for_about_a_minute():
    """cryptography's build fetches its Rust crates from crates.io; cargo retries a failed fetch 3
    times within about 11 s, and a failed name lookup of index.crates.io stopped `main`'s run
    49886961526. With 10 retries it waits about 80 s in all (cargo's retry.rs: 0.5 to 1.5 s, then
    3 s more per retry up to 10 s). Every step that may build sets it, and only the count."""
    building = [
        (name, job_id, step)
        for name, workflow in [("ci.yml", CI), ("nightly.yml", NIGHTLY)]
        for job_id, job in workflow["jobs"].items()
        for step in steps(job)
        if "--may-build" in step.get("run", "")
    ]
    assert [(name, job_id) for name, job_id, _ in building] == [
        ("ci.yml", "test"),
        ("ci.yml", "fresh-install"),
        ("nightly.yml", "latest"),
    ]
    for name, job_id, step in building:
        assert step["env"].get("CARGO_NET_RETRY") == "10", (name, job_id)
    for path in workflow_files():
        assert len(re.findall(r"CARGO_[A-Z_]+", path.read_text(encoding="utf-8"))) == (
            2 if path.name == "ci.yml" else 1 if path.name == "nightly.yml" else 0
        ), path.name


def test_fresh_install_needs_only_uv_in_the_runners_python():
    """The check's MCP client runs in the environment it installs (check_fresh_install.CLIENT): on
    Intel Macs, mcp in the runner's Python built cryptography a second time, about 160 s."""
    (setup,) = [s for s in steps(CI["jobs"]["fresh-install"]) if "pip install" in s.get("run", "")]
    assert re.fullmatch(r"python -m pip install uv==[\d.]+", setup["run"].split("#")[0].strip())


def test_extension_starts_like_a_mac_app_on_macos():
    job = CI["jobs"]["extension"]
    assert {"ubuntu-24.04", "windows-latest", ARM_WINDOWS, "macos-26"} == {e["os"] for e in combinations(job)}
    start = step_running(job, "scripts/check_mcpb.py")
    assert "${LIKE_APP:+--like-macos-app}" in start["run"]
    assert start["env"]["LIKE_APP"] == "${{ runner.os == 'macOS' && '1' || '' }}"
    # uv where `brew install uv` (the README's command for macOS) puts it on Apple silicon
    link = step_running(job, "/opt/homebrew/bin/uv")
    assert link["if"] == "runner.os == 'macOS'"


def test_windows_on_arm_runs_natively():
    """ctranslate2 4.9.3 (2026-12-12) has win_arm64 wheels, so everything installs on Windows on
    ARM with an ARM64 Python (SUPPORT): tests, real transcription, the extension and the
    documented command run there. An x64 Python under Windows' emulation would pass the same
    tests, so each job checks which Python it got (setup-python and uv take the runner's own
    architecture unless asked for another)."""
    assert support.SUPPORT[PYTHON]["Windows ARM64"] == support.YES
    test = CI["jobs"]["test"]
    assert {"os": ARM_WINDOWS, "python": PYTHON} in combinations(test)
    step = step_running(test, "scripts/ci_install.py")
    assert '${EXPECT_PLATFORM:+--expect-platform "$EXPECT_PLATFORM"}' in step["run"]
    assert step["env"]["EXPECT_PLATFORM"] == f"${{{{ matrix.os == '{ARM_WINDOWS}' && 'win-arm64' || '' }}}}"
    whisper = CI["jobs"]["whisper-windows"]
    assert [e["os"] for e in combinations(whisper)] == ["windows-latest", ARM_WINDOWS]
    step = step_running(whisper, "scripts/ci_install.py")
    assert step["run"] == 'python scripts/ci_install.py --expect-platform "$EXPECT_PLATFORM"'
    assert step["env"]["EXPECT_PLATFORM"] == f"${{{{ matrix.os == '{ARM_WINDOWS}' && 'win-arm64' || 'win-amd64' }}}}"
    fresh_install = CI["jobs"]["fresh-install"]
    assert {"os": ARM_WINDOWS, "expect-python": "windows-aarch64"} in combinations(fresh_install)
    step = step_running(fresh_install, "scripts/check_fresh_install.py")
    assert '${EXPECT_PYTHON:+--expect-python "$EXPECT_PYTHON"}' in step["run"]
    assert step["env"]["EXPECT_PYTHON"] == "${{ matrix.expect-python }}"


# --- nightly.yml --------------------------------------------------------------------------------


def test_nightly_runs_every_night_and_on_demand():
    triggers = NIGHTLY[True]  # PyYAML reads the key `on` as True
    assert set(triggers) == {"schedule", "workflow_dispatch"}
    (schedule,) = triggers["schedule"]
    minute, hour, day, month, weekday = schedule["cron"].split()
    assert (day, month, weekday) == ("*", "*", "*")
    assert NIGHTLY["permissions"] == {"contents": "read"}


def test_nightly_tests_the_newest_versions_with_yt_dlp_nightly():
    job = NIGHTLY["jobs"]["latest"]
    entries = {(e["os"], e["python"]) for e in combinations(job)}
    for os_name in ("ubuntu-24.04", "windows-latest", "macos-26"):
        assert {(os_name, PYTHON), (os_name, "3.14")} <= entries
    assert (INTEL_MAC, PYTHON) in entries and (INTEL_MAC, "3.14") not in entries
    script = runs(job)
    assert "--yt-dlp-nightly" in step_running(job, "scripts/ci_install.py")["run"]
    assert "python scripts/ci_timezone.py Asia/Tokyo" in script
    assert zone_before_tests(job)
    assert "python scripts/ci_tests.py" in script
    assert "integration" not in script  # offline tests only; the whisper job does the real model
    assert "--yt-dlp-nightly" in runs(NIGHTLY["jobs"]["whisper-newest"])


# --- scripts/ci_install.py ----------------------------------------------------------------------


def test_install_command_per_mode():
    python = "/opt/py/bin/python"
    newest = install.command(python)
    assert newest == ["uv", "pip", "install", "--python", python, "--editable", ".[dev]"]
    lowest = install.command(python, lowest=True)
    assert lowest == [*newest, "--resolution", "lowest-direct"]
    nightly = install.command(python, extra=["yt-dlp[default]==2026.12.7.232651.dev0"])
    assert nightly == [*newest, "yt-dlp[default]==2026.12.7.232651.dev0"]


def test_install_resolves_as_users_do_and_reads_builds_from_uvs_output(monkeypatch):
    """With --no-build uv quietly picks other versions that have wheels (uv 0.13.13, --lowest on
    Python 3.13: numpy 2.1.0 and Pillow 10.4.0 instead of the floors 1.24.0 and 10.0.0), so the jobs
    would test what users don't get. `uv pip install` ignores UV_NO_BUILD (it started to build a
    package that has only a source archive), so a value of it in the job must not suggest
    otherwise, and UV_PYTHON must not override --python. unexpected_builds() fails the job."""
    for args in ({}, {"lowest": True}, {"extra": ["yt-dlp[default]==2026.12.7.232651.dev0"]}):
        assert not {"--no-build", "--only-binary"} & set(install.command("/opt/py/bin/python", **args))
    monkeypatch.setenv("UV_NO_BUILD", "1")
    monkeypatch.setenv("UV_PYTHON", "3.15")
    env = install.install_env()
    assert "UV_NO_BUILD" not in env and "UV_PYTHON" not in env


def test_install_fails_on_a_build_nobody_allowed():
    output = (
        "Resolved 70 packages in 1.1s\n"
        "   Building cryptography==51.0.1\n"
        "      Built cryptography==51.0.1\n"
        "      Built reel-lens-mcp @ file:///home/runner/work/reel-lens-mcp\n"
        "Installed 70 packages in 80ms\n"
    )
    assert install.unexpected_builds(output, may_build=["cryptography"]) == []
    assert install.unexpected_builds(output, may_build=[]) == ["cryptography"]
    output += "      Built av==19.0.2\n"
    assert install.unexpected_builds(output, may_build=["cryptography"]) == ["av"]


def releases(**uploads: str | tuple[str, bool]) -> dict:
    """PyPI JSON `releases` with one file per version: upload time, or (time, yanked)."""
    result = {}
    for version, upload in uploads.items():
        when, yanked = upload if isinstance(upload, tuple) else (upload, False)
        result[version.replace("_", ".")] = [{"upload_time_iso_8601": when, "yanked": yanked}]
    return result


def test_nightly_is_the_newest_upload_not_the_highest_number():
    """yt-dlp's nightly 2026.12.6.3813.dev0 sorts above the stable 2026.12.6 (PEP 440), although
    the stable release came out after it and holds the same fixes or more."""
    data = releases(**{
        "2026_12_4_232701_dev0": "2026-12-04T23:31:56Z",
        "2026_12_6_3813_dev0": "2026-12-06T00:43:25Z",
        "2026_12_6": "2026-12-06T01:09:19Z",
    })
    assert install.newest_release(data) == "2026.12.6"
    data |= releases(**{"2026_12_7_232651_dev0": "2026-12-07T23:32:27Z"})
    assert install.newest_release(data) == "2026.12.7.232651.dev0"
    data |= releases(**{"2026_12_8_1_dev0": ("2026-12-08T00:00:01Z", True)})
    assert install.newest_release(data) == "2026.12.7.232651.dev0"  # yanked
    data["2026.12.9"] = []  # a version without files
    assert install.newest_release(data) == "2026.12.7.232651.dev0"


def test_nightly_asks_pypi_for_the_newest_upload(monkeypatch):
    """PyPI's `info.version` names the highest stable release, never a nightly build."""
    answer = {
        "info": {"version": "2026.12.6"},
        "releases": releases(**{"2026_12_6": "2026-12-06T01:09:19Z", "2026_12_7_232651_dev0": "2026-12-07T23:32:27Z"}),
    }
    asked = []

    def urlopen(url, timeout):
        asked.append(url)
        return BytesIO(install.json.dumps(answer).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert install.nightly_requirement() == "yt-dlp[default]==2026.12.7.232651.dev0"
    assert asked == ["https://pypi.org/pypi/yt-dlp/json"]


def test_nightly_check_compares_versions_like_pip():
    assert install.same_version("2026.12.06", "2026.12.6")
    assert install.same_version("2026.12.07.232651dev", "2026.12.7.232651.dev0")
    assert not install.same_version("2026.12.6", "2026.12.7.232651.dev0")


class FakeUv:
    """Stands in for subprocess in ci_install: records the uv call and answers with `output`."""

    PIPE = subprocess.PIPE

    def __init__(self, output: str = "Installed 70 packages in 80ms\n", returncode: int = 0):
        self.output, self.returncode, self.calls = output, returncode, []

    def run(self, args, **kwargs):
        self.calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, self.returncode, stderr=self.output)


@pytest.fixture
def fake_uv(monkeypatch):
    uv = FakeUv()
    monkeypatch.setattr(install, "subprocess", uv)
    monkeypatch.setattr(install, "installed", lambda name: "2026.12.06" if name == "yt-dlp" else "1.0")
    monkeypatch.setattr(install, "nightly_requirement", lambda: "yt-dlp[default]==2026.12.7.232651.dev0")
    return uv


def test_install_main_passes_each_mode_to_uv(fake_uv, monkeypatch):
    monkeypatch.setenv("UV_NO_BUILD", "1")  # set in a job, they must not reach uv
    monkeypatch.setenv("UV_PYTHON", "3.15")
    install.main([])
    install.main(["--lowest"])
    monkeypatch.setattr(install, "installed", lambda name: "2026.12.07.232651dev")
    install.main(["--yt-dlp-nightly"])
    (newest, plain), (lowest, _), (nightly, _) = fake_uv.calls
    assert newest == install.command(sys.executable)
    assert lowest == install.command(sys.executable, lowest=True)
    assert nightly == install.command(sys.executable, extra=["yt-dlp[default]==2026.12.7.232651.dev0"])
    assert not {"UV_NO_BUILD", "UV_PYTHON"} & set(plain["env"]) and Path(plain["cwd"]) == ROOT
    assert plain["env"] == install.install_env()


def test_install_main_fails_when_uv_fails_or_builds_or_misses_the_nightly(fake_uv, monkeypatch):
    with pytest.raises(SystemExit, match="asked for yt-dlp"):
        install.main(["--yt-dlp-nightly"])  # yt-dlp 2026.12.06 is installed, not the nightly
    fake_uv.output = "      Built cryptography==51.0.1\n      Built av==19.0.2\n"
    with pytest.raises(SystemExit, match=r"built \['av'\] from source"):
        install.main(["--may-build", "cryptography"])
    assert fake_uv.calls[-1][0] == install.command(sys.executable)
    fake_uv.output, fake_uv.returncode = "error: No solution found\n", 1
    with pytest.raises(SystemExit, match="uv failed"):
        install.main([])


def test_install_keeps_only_what_uv_built_and_says_so(fake_uv, monkeypatch, tmp_path):
    """--keep-built: uv's cache goes to that folder, `uv cache prune --ci` leaves the wheels uv built
    from source, and $GITHUB_OUTPUT gets `built=<names>`, empty when uv took them from the cache."""
    monkeypatch.delenv("UV_CACHE_DIR", raising=False)
    output, folder = tmp_path / "github_output", tmp_path / "built"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    fake_uv.output = "      Built cryptography==51.0.1\n      Built reel-lens-mcp @ file:///w/reel-lens-mcp\n"
    install.main(["--may-build", "cryptography", "--keep-built", str(folder)])
    (uv_install, kwargs), (prune, prune_kwargs) = fake_uv.calls
    assert uv_install == install.command(sys.executable)
    assert kwargs["env"]["UV_CACHE_DIR"] == prune_kwargs["env"]["UV_CACHE_DIR"] == str(folder)
    assert prune == ["uv", "cache", "prune", "--ci"]
    assert output.read_text(encoding="utf-8") == "built=cryptography\n"
    fake_uv.output = "Installed 70 packages in 80ms\n"
    install.main(["--may-build", "cryptography", "--keep-built", str(folder)])
    assert output.read_text(encoding="utf-8") == "built=cryptography\nbuilt=\n"
    fake_uv.calls.clear()
    install.main([])  # without the option: uv's own cache, no prune, no output
    ((_, plain),) = fake_uv.calls
    assert "UV_CACHE_DIR" not in plain["env"]
    assert output.read_text(encoding="utf-8") == "built=cryptography\nbuilt=\n"


def test_install_fails_when_the_prune_fails(monkeypatch, tmp_path):
    class PruneFails(FakeUv):
        def run(self, args, **kwargs):
            self.calls.append((args, kwargs))
            return subprocess.CompletedProcess(args, 2 if args[:3] == ["uv", "cache", "prune"] else 0, stderr="")

    monkeypatch.setattr(install, "subprocess", PruneFails())
    monkeypatch.setattr(install, "installed", lambda name: "1.0")
    with pytest.raises(SystemExit, match="uv cache prune failed"):
        install.main(["--keep-built", str(tmp_path / "built")])


def test_install_main_checks_the_platform_before_it_installs(fake_uv, monkeypatch, capsys):
    """setup-python on a Windows on ARM runner could just as well give an x64 Python, which runs
    there under emulation and takes the x64 wheels: the job would pass without testing ARM64."""
    monkeypatch.setattr(install, "python_platform", lambda: "win-amd64")
    with pytest.raises(SystemExit, match="Python runs on win-amd64, expected win-arm64"):
        install.main(["--expect-platform", "win-arm64"])
    assert fake_uv.calls == []
    monkeypatch.setattr(install, "python_platform", lambda: "win-arm64")
    install.main(["--expect-platform", "win-arm64"])
    install.main([])
    assert len(fake_uv.calls) == 2
    assert capsys.readouterr().err.count(f"ci_install: Python {sys.version.split()[0]} on win-arm64\n") == 2


def test_install_names_the_platform_as_sysconfig_does():
    import sysconfig

    assert install.python_platform() == sysconfig.get_platform()


def test_install_script_runs_main_when_started():
    """Started as a script, it parses its options (the two modes exclude each other) before any
    install."""
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "ci_install.py"), "--lowest", "--yt-dlp-nightly"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 2 and "not allowed with argument" in result.stderr
    assert result.stdout == ""


def test_main_dependencies_are_reported():
    assert {"reel-lens-mcp", "yt-dlp", "yt-dlp-ejs", "av", "mcp", "faster-whisper", "ctranslate2", "onnxruntime"} <= set(
        install.REPORTED
    )
    lines = install.versions(["pytest", "surely-not-installed-anywhere"])
    assert lines[0].startswith("pytest ") and lines[1] == "surely-not-installed-anywhere (not installed)"


# --- scripts/ci_timezone.py ---------------------------------------------------------------------


def test_time_zone_goes_to_tz_on_linux_and_macos(tmp_path, monkeypatch):
    env_file = tmp_path / "github_env"
    env_file.write_text("EARLIER=1\n", encoding="utf-8")
    monkeypatch.setenv("GITHUB_ENV", str(env_file))
    assert timezone.apply("Europe/Berlin", system="Linux", run=None) == {"TZ": "Europe/Berlin"}
    assert env_file.read_text(encoding="utf-8") == "EARLIER=1\nTZ=Europe/Berlin\n"


def test_time_zone_is_set_with_tzutil_on_windows():
    """Windows' C runtime ignores IANA names in TZ (it reads only forms like CET-1CEST, with US
    daylight saving rules), so the runner's system time zone changes instead."""
    calls = []
    assert timezone.apply("Asia/Tokyo", system="Windows", run=calls.append) == {}
    assert calls == [["tzutil", "/s", "Tokyo Standard Time"]]
    # Windows IDs (`tzutil /l`); "GMT Standard Time" would be London, which is UTC only in winter
    assert timezone.WINDOWS == {
        "UTC": "UTC",
        "Europe/Berlin": "W. Europe Standard Time",
        "Asia/Tokyo": "Tokyo Standard Time",
    }
    with pytest.raises(SystemExit, match="no Windows name"):
        timezone.apply("America/Caracas", system="Windows", run=calls.append)


def test_time_zone_check_reads_the_offset_a_new_python_sees():
    env = {**os.environ, "TZ": "UTC"}
    if sys.platform != "win32":
        assert timezone.offset_seconds(env) == 0
        assert timezone.offset_seconds({**env, "TZ": "Asia/Tokyo"}) == 9 * 3600
    timezone.check("UTC", 0)
    timezone.check("Europe/Berlin", 3600)
    timezone.check("Europe/Berlin", 7200)
    with pytest.raises(SystemExit, match="still sees UTC"):
        timezone.check("Europe/Berlin", 0)
    with pytest.raises(SystemExit, match="not UTC"):
        timezone.check("UTC", 3600)


def test_time_zone_check_compares_with_the_zone_database():
    timezone.check("Asia/Tokyo", 9 * 3600, expected=9 * 3600)
    with pytest.raises(SystemExit, match="Asia/Tokyo"):
        timezone.check("Asia/Tokyo", 3600, expected=9 * 3600)  # some zone, but not this one
    if sys.platform != "win32":  # Windows has no time zone database (zoneinfo docs)
        assert timezone.expected_offset("Asia/Tokyo") == 9 * 3600
        assert timezone.expected_offset("UTC") == 0
    assert timezone.expected_offset("Mars/Base") is None


def test_time_zone_script_checks_the_offset_of_the_zone_it_set(monkeypatch):
    """A zone that took, but not the one asked for, fails too."""
    monkeypatch.setattr(timezone.platform, "system", lambda: "Linux")
    monkeypatch.setattr(timezone, "apply", lambda zone, system, run: {"TZ": zone})
    monkeypatch.setattr(timezone, "expected_offset", lambda zone: 9 * 3600)
    monkeypatch.setattr(timezone, "offset_seconds", lambda env: 3600)
    monkeypatch.setattr(sys, "argv", ["ci_timezone.py", "Asia/Tokyo"])
    with pytest.raises(SystemExit, match=r"Asia/Tokyo \(\+0900 now\), a new Python sees \+0100"):
        timezone.main()
    monkeypatch.setattr(timezone, "offset_seconds", lambda env: 9 * 3600)
    timezone.main()


def test_time_zone_script_checks_the_zone_windows_reports(monkeypatch):
    """Without a time zone database on Windows, the offset check only knows "not UTC"; Windows
    itself says which zone it has."""
    monkeypatch.setattr(timezone.platform, "system", lambda: "Windows")
    monkeypatch.setattr(timezone, "apply", lambda zone, system, run: {})
    monkeypatch.setattr(timezone, "expected_offset", lambda zone: None)
    monkeypatch.setattr(timezone, "offset_seconds", lambda env: 3600)
    monkeypatch.setattr(timezone, "windows_zone", lambda: "W. Europe Standard Time")
    monkeypatch.setattr(sys, "argv", ["ci_timezone.py", "Asia/Tokyo"])
    with pytest.raises(SystemExit, match="Windows reports W. Europe Standard Time"):
        timezone.main()
    monkeypatch.setattr(timezone, "windows_zone", lambda: "Tokyo Standard Time")
    timezone.main()


def test_time_zone_check_sees_the_windows_system_zone_not_tz():
    environ = {"TZ": "UTC", "OTHER": "1"}
    assert timezone.check_env({}, "Windows", environ) == {"OTHER": "1"}
    assert timezone.check_env({"TZ": "Asia/Tokyo"}, "Linux", environ) == {"TZ": "Asia/Tokyo", "OTHER": "1"}


def test_time_zone_script_fails_when_the_zone_does_not_take(tmp_path):
    """An unknown zone: Linux and macOS fall back to UTC (caught by the offset check), Windows has
    no name for it (caught before tzutil changes anything)."""
    env = {**os.environ, "GITHUB_ENV": str(tmp_path / "github_env")}
    env.pop("TZ", None)
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "ci_timezone.py"), "Mars/Base"],
        env=env, capture_output=True, text=True, check=False,
    )
    assert result.returncode != 0
    assert "Mars/Base" in result.stderr


def test_time_zone_script_runs_end_to_end(tmp_path):
    if sys.platform == "win32":
        pytest.skip("would change this computer's time zone")
    env_file = tmp_path / "github_env"
    env = {**os.environ, "GITHUB_ENV": str(env_file)}
    env.pop("TZ", None)
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "ci_timezone.py"), "Asia/Tokyo"],
        env=env, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert "Asia/Tokyo" in result.stderr and "+0900" in result.stderr
    assert env_file.read_text(encoding="utf-8") == "TZ=Asia/Tokyo\n"


# --- scripts/ci_tests.py ------------------------------------------------------------------------

# Asks pytest which files it takes tests from, without importing any of them.
PYTESTS_OWN_LIST = """
import pytest

class Empty(pytest.Module):
    def collect(self):
        return []

class Files:
    def pytest_pycollect_makemodule(self, module_path, parent):
        found.append(module_path.relative_to(parent.config.rootpath).as_posix())
        return Empty.from_parent(parent, path=module_path)

found = []
pytest.main(["--collect-only", "-q", "-p", "no:cacheprovider"], plugins=[Files()])
print("files:", *found)
"""


def test_every_file_pytest_knows_is_run_once():
    """CI names each file to pytest, so a file missing from the list would never run."""
    result = subprocess.run([sys.executable, "-c", PYTESTS_OWN_LIST], cwd=ROOT, capture_output=True, text=True, check=True)
    label, *files = result.stdout.splitlines()[-1].split()
    assert label == "files:" and "tests/test_ci.py" in files
    assert sorted(ci_tests.test_files()) == sorted(files)


def project(root: Path, **files: str) -> Path:
    """A small project with its own copy of the script, which runs the tests it lies next to."""
    for folder in ("scripts", "tests"):
        (root / folder).mkdir()
    (root / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n'
        '[tool.coverage.run]\nbranch = true\ninclude = ["halves.py"]\n[tool.coverage.report]\nfail_under = 100\n',
        encoding="utf-8",
    )
    for name, text in files.items():
        (root / "tests" / f"{name}.py").write_text(text, encoding="utf-8")
    script = root / "scripts" / "ci_tests.py"
    script.write_bytes((ROOT / "scripts" / "ci_tests.py").read_bytes())
    return script


def python(*args: str | Path, cwd: Path, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *map(str, args)], cwd=cwd, env={**os.environ, **env},
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )


def test_one_bad_file_fails_the_run(tmp_path):
    """A failed test, a file that can't be imported, one that ends its own process, one that crashes
    and one without a test: each fails the run, is named at the end, and doesn't keep the others
    from running."""
    script = project(
        tmp_path,
        test_good="def test_one(): pass\ndef test_two(): pass\n",
        test_fails="def test_one(): pass\ndef test_two(): assert 'this' == 'that'\n",
        test_import="import no_such_module\n",
        test_dies="import os\ndef test_one(): os._exit(0)\ndef test_two(): pass\n",
        test_crashes="import os\ndef test_one(): os.kill(os.getpid(), 9)\n",
        test_empty="def helper(): pass\n",
        helper="def test_not_a_test_file(): assert False\n",
    )
    result = python(script, cwd=tmp_path)
    assert result.returncode == 1
    *_, last = result.stderr.splitlines()
    assert last.startswith("ci_tests: failed: ")
    named = {name: why for name, why in re.findall(r"tests/(\w+)\.py \(([^)]*)\)", last)}
    assert named == {"test_fails": "exit 1", "test_import": "exit 2", "test_dies": "exit 0, no result", "test_empty": "exit 5",
                     "test_crashes": "exit 9" if sys.platform == "win32" else "exit -9"}
    assert "assert 'this' == 'that'" in result.stdout and "no_such_module" in result.stdout
    assert re.search(r"^FAILED tests/test_fails\.py::test_two", result.stdout, re.MULTILINE)  # a line to look for
    assert re.search(r"^ERROR tests/test_import\.py", result.stdout, re.MULTILINE)
    assert "ci_tests: 1 failed, 1 error, 3 passed in 6 files" in result.stdout


def test_a_good_run_passes_and_counts_every_test(tmp_path):
    script = project(
        tmp_path,
        test_one="def test_one(): pass\n",
        test_two="import pytest\ndef test_one(): pass\n@pytest.mark.skip\ndef test_two(): pass\n",
    )
    result = python(script, cwd=tmp_path)
    assert (result.returncode, result.stderr) == (0, "")
    assert "ci_tests: 2 passed, 1 skipped in 2 files" in result.stdout
    assert not list(tmp_path.rglob(".coverage*")) and not list(tmp_path.rglob(".pytest_cache"))


def test_letters_the_log_cannot_show_dont_end_the_run(tmp_path):
    """On Windows a log is written in the code page 1252, which has no Japanese."""
    script = project(tmp_path, test_text="def test_one(): assert 'ä' == '日本'\n", test_good="def test_one(): pass\n")
    result = python(script, cwd=tmp_path, PYTHONIOENCODING="cp1252")
    assert result.returncode == 1 and "UnicodeEncodeError" not in result.stderr
    assert "ci_tests: 1 failed, 1 passed in 2 files" in result.stdout


def test_a_crash_while_python_ends_says_where(tmp_path):
    """All tests have passed then, and pytest no longer watches. On 2026-12-30 a log had nothing but the exit code."""
    crashes = "import atexit, faulthandler\ndef at_the_end(): faulthandler._read_null()\natexit.register(at_the_end)\n"
    script = project(tmp_path, test_a=crashes + "def test_one(): pass\n")
    result = python(script, cwd=tmp_path)
    assert result.returncode == 1 and "ci_tests: failed: tests/test_a.py (exit " in result.stderr
    assert "1 passed" in result.stdout and re.search(r"test_a\.py.*, line 2 in at_the_end", result.stdout)


def test_a_test_left_out_by_an_option_fails_the_run(tmp_path):
    """The workflows name no option of pytest any more, so one that leaves tests out would show nowhere else."""
    script = project(tmp_path, test_names="def test_one(): pass\ndef test_two(): pass\n", test_good="def test_one(): pass\n")
    result = python(script, cwd=tmp_path, PYTEST_ADDOPTS="-k one")
    assert result.returncode == 1 and "ci_tests: failed: tests/test_names.py (1 deselected)" in result.stderr
    options = ["-q", "-rfEs", "-p", "no:cacheprovider", "-o", "faulthandler_timeout=300", "--basetemp", "7"]
    python_itself = [sys.executable, "-u", "-X", "faulthandler"]
    for data, measured in ((None, []), (Path("8"), ["-m", "coverage", "run", "--data-file", "8"])):
        assert ci_tests.command("tests/test_a.py", Path("7"), data) == [*python_itself, *measured, "-m", "pytest", *options, "tests/test_a.py"]


def test_the_log_names_what_was_skipped_and_why(tmp_path):
    """Some tests of the limits for memory run on Windows or macOS alone. Whether they did shows only here."""
    script = project(tmp_path, test_a="import pytest\ndef test_one(): pass\ndef test_two(): pytest.skip('not on this system')\n")
    result = python(script, cwd=tmp_path)
    assert result.returncode == 0 and re.search(r"SKIPPED \[1\] tests.test_a\.py:3: not on this system", result.stdout)


def test_a_run_without_test_files_fails(tmp_path):
    result = python(project(tmp_path), cwd=tmp_path)
    assert result.returncode == 1 and "no test files" in result.stderr


def test_coverage_counts_over_all_files_together(tmp_path):
    """Each of the two files reaches one half of the module; only together they reach all of it."""
    half = "import sys; sys.path.insert(0, '.')\nimport halves\ndef test_half(): assert halves.half({}) == {}\n"
    script = project(tmp_path, test_first=half.format(True, 1), test_second=half.format(False, 2))
    (tmp_path / "halves.py").write_text("def half(first):\n    if first:\n        return 1\n    return 2\n", encoding="utf-8")
    result = python(script, "--coverage", cwd=tmp_path)
    assert (result.returncode, result.stderr) == (0, "")
    report = python("-m", "coverage", "report", cwd=tmp_path)
    assert report.returncode == 0 and "100%" in report.stdout.splitlines()[-1], report.stdout

    (tmp_path / "tests" / "test_second.py").write_text("def test_nothing(): pass\n", encoding="utf-8")
    assert python(script, "--coverage", cwd=tmp_path).returncode == 0
    report = python("-m", "coverage", "report", cwd=tmp_path)  # nothing is left of the first run
    assert report.returncode == 2 and "100%" not in report.stdout.splitlines()[-1], report.stdout


def test_a_file_without_its_coverage_fails_the_run(tmp_path):
    """Otherwise the report would count what the other files reached and nobody would know."""
    script = project(
        tmp_path,
        test_good="def test_one(): pass\n",
        test_saves_nothing="import coverage\ncoverage.Coverage.save = lambda self: None\ndef test_one(): pass\n",
    )
    result = python(script, "--coverage", cwd=tmp_path)
    assert result.returncode == 1 and "2 passed" not in result.stdout, result.stdout
    assert python(script, cwd=tmp_path).returncode == 0  # nothing else is wrong with it


def test_a_test_that_hangs_ends_the_run_and_the_log_shows_where(tmp_path, monkeypatch, capsys):
    hangs = """
        import pathlib, time
        pathlib.Path("begun").touch()
        def test_one(): time.sleep(0.5)
        def test_two(): pathlib.Path("hangs").touch(); time.sleep(60)
    """
    project(tmp_path, test_hangs=dedent(hangs))

    def minutes():
        return 36 if (tmp_path / "hangs").exists() else 34 if (tmp_path / "begun").exists() else 0

    monkeypatch.setattr(ci_tests, "time", SimpleNamespace(monotonic=lambda: minutes() * 60, sleep=time.sleep))
    monkeypatch.setattr(ci_tests, "ROOT", tmp_path)
    monkeypatch.setattr(ci_tests, "test_files", lambda: ["tests/test_hangs.py"])
    with pytest.raises(SystemExit) as ended:
        ci_tests.main(["--minutes", "35"])
    assert str(ended.value) == "ci_tests: failed: tests/test_hangs.py (still running)"
    assert re.search(r"tests/test_hangs\.py: stopped after -?\d+ s\n\.\n", capsys.readouterr().out)  # the first one had passed


def test_the_log_says_where_a_test_is_that_takes_very_long(tmp_path, monkeypatch, capsys, machine):
    """Without it a test that hung on one Mac left only the name of its file. It doesn't count as failed for that."""
    project(tmp_path, test_slow="import time\ndef wait(): time.sleep(5)\ndef test_one(): wait()\n")
    monkeypatch.setattr(ci_tests, "HANGS_S", 2)  # counted from before the test: a slow computer must be in wait() by then
    monkeypatch.setattr(ci_tests, "ROOT", tmp_path)
    monkeypatch.setattr(ci_tests, "test_files", lambda: ["tests/test_slow.py"])

    def attempt(n):
        ci_tests.main([])
        said = capsys.readouterr().out
        assert re.search(r'test_slow\.py", line 2 in wait\n.*test_slow\.py", line 3 in test_one\n', said), said
        assert "ci_tests: 1 passed" in said

    undisturbed(machine, attempt)


class Process:
    """A pytest process that ends when the test says so."""

    def __init__(self, args, stdout, **kwargs):
        self.file, self.returncode = args[-1], None
        stdout.write(b"....")

    def poll(self):
        return self.returncode

    def kill(self):
        self.returncode = -9

    def wait(self, timeout=None):
        assert self.returncode is not None


@pytest.fixture
def processes(monkeypatch) -> list[Process]:
    started = []
    monkeypatch.setattr(ci_tests.subprocess, "Popen", lambda *a, **k: started.append(Process(*a, **k)) or started[-1])
    return started


def test_four_files_run_at_a_time_and_the_next_one_as_soon_as_one_ends(processes, tmp_path, monkeypatch):
    files, seen = [f"tests/test_{number}.py" for number in range(6)], []

    def look(_seconds):
        running = [p for p in processes if p.returncode is None]
        seen.append(len(running))
        if running:
            running[-1].returncode = 0  # the one started last ends first

    monkeypatch.setattr(ci_tests.time, "sleep", look)
    ci_tests.run_all(files, 4, tmp_path)
    assert seen == [4, 4, 4, 3, 2, 1, 0]
    assert [p.file for p in processes] == files
    assert ci_tests.AT_ONCE == 4


def test_files_that_had_no_turn_yet_are_named_when_the_time_is_over(processes, tmp_path, capsys):
    total, failed = ci_tests.run_all([f"tests/test_{number}.py" for number in range(3)], 2, tmp_path, seconds=0)
    assert not total and [p.returncode for p in processes] == [-9, -9]
    assert failed == ["tests/test_0.py (still running)", "tests/test_1.py (still running)", "tests/test_2.py (not started)"]
    assert capsys.readouterr().out.count("stopped after 0 s\n....") == 2


def test_the_time_limit_holds_when_nobody_takes_the_output(tmp_path):
    """Regression: the limit was looked at in the loop that also prints. With a runner that takes nothing any more, a print
    waits for good, and so did the run."""
    script = project(tmp_path, test_good="def test_one(): pass\n", test_hangs="import time\ndef test_one(): time.sleep(60)\n")
    code = """
        import sys
        sys.path.insert(0, "scripts")
        import ci_tests
        ci_tests.LAST_S = 0.5
        ci_tests.for_the_log = lambda said: "x" * 10_000_000  # more than any pipe holds
        ci_tests.main(["--minutes", "0.01"])
    """
    args = [sys.executable, "-c", dedent(code)]
    here = os.environ | dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(tmp_path))  # nobody removes the folder of such a run
    with subprocess.Popen(args, cwd=script.parents[1], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=here) as run:
        try:
            assert run.wait(60) == 1
        finally:
            run.kill()


@pytest.mark.parametrize("refused", [False, True], ids=["", "one can't be ended"])
def test_the_end_of_a_run_nobody_listens_to_takes_the_running_files_with_it(processes, tmp_path, monkeypatch, refused):
    """Windows refuses to end a process that is ending already and can't. The run and the others end all the same."""
    running, ended = [], []

    def kill(self):
        self.returncode = -9
        if refused and self is processes[0]:
            raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(Process, "kill", kill)
    monkeypatch.setattr(ci_tests.os, "_exit", lambda code: ended.append((code, [process.returncode for process in processes])))

    def too_late(_seconds):
        ci_tests.give_up(running)
        raise KeyboardInterrupt

    monkeypatch.setattr(ci_tests.time, "sleep", too_late)
    with pytest.raises(KeyboardInterrupt):
        ci_tests.run_all(["tests/test_a.py", "tests/test_b.py"], 4, tmp_path, running=running)
    assert ended == [(1, [-9, -9])]


def test_a_run_that_ends_by_itself_is_not_ended_later(tmp_path, monkeypatch):
    """The thread that would end it goes with it: main() also runs in this process."""
    monkeypatch.setattr(ci_tests, "test_files", list)
    before = threading.enumerate()
    with pytest.raises(SystemExit, match="no test files"):
        ci_tests.main(["--minutes", "35"])
    for thread in set(threading.enumerate()) - set(before):
        thread.join(10)
        assert not thread.is_alive()


def test_a_process_the_system_does_not_end_holds_nobody_up(processes, tmp_path, monkeypatch, capsys):
    """Regression: the wait after kill() had no limit."""

    def never_gone(self, timeout=None):
        assert timeout is not None and timeout <= 10
        raise subprocess.TimeoutExpired(self.file, timeout)

    monkeypatch.setattr(Process, "wait", never_gone)
    _, failed = ci_tests.run_all(["tests/test_a.py", "tests/test_b.py"], 2, tmp_path, seconds=0)
    assert failed == ["tests/test_a.py (still running)", "tests/test_b.py (still running)"]
    assert capsys.readouterr().out.count("stopped after 0 s\n....") == 2


def test_a_stopped_run_says_where_it_was(processes, tmp_path, monkeypatch, capsys):
    """Stopped by hand with Ctrl+C."""
    monkeypatch.setattr(ci_tests.Run, "said", lambda _run: "....\n" + "x" * 6000)
    monkeypatch.setattr(ci_tests, "NEWS_S", -1.0)
    monkeypatch.setattr(ci_tests.time, "sleep", lambda _seconds: (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        ci_tests.run_all(["tests/test_hangs.py"], 4, tmp_path)
    assert processes[0].returncode == -9
    said = capsys.readouterr().out
    assert "still running: tests/test_hangs.py" in said
    assert "tests/test_hangs.py: stopped after 0 s\n....\n" + "x" * 5000 + " ... (1000 more characters)\n" in said


def test_a_very_long_line_does_not_stop_the_log(tmp_path):
    """Regression: a line of three million characters kept GitHub's runner busy until the job was given up, without a log.
    The run still fails and passes as before."""
    long = "print('x' * 3_000_000); print('its end')"
    script = project(tmp_path, test_bad=f"def test_one(): {long}; assert False\n", test_good="def test_one(): pass\n")
    result = python(script, cwd=tmp_path)
    assert result.returncode == 1 and "ci_tests: 1 failed, 1 passed in 2 files" in result.stdout
    assert "\n" + "x" * 5000 + " ... (2995000 more characters)\nits end\n" in result.stdout
    assert max(map(len, result.stdout.splitlines())) < 5100


def test_what_is_cut_off_for_the_log_still_counts(processes, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ci_tests.Run, "said", lambda _run: f"{'x' * 6000}\n1 passed, {'9 warnings, ' * 500} in 0.01s")
    monkeypatch.setattr(ci_tests.time, "sleep", lambda _seconds: setattr(processes[0], "returncode", 0))
    assert ci_tests.run_all(["tests/test_a.py"], 4, tmp_path) == ({"passed": 1}, [])
    said = capsys.readouterr().out
    assert "x" * 5000 + " ... (1000 more characters)\n" in said and "x" * 5001 not in said


@pytest.mark.parametrize("value", ["a" * 3_000_000, b"\xff" * 3_000_000])
def test_a_long_value_makes_no_long_name(request, value):
    """Regression: pytest 8 wrote all of it into the name, and on Windows the test could not begin (tests/conftest.py)."""
    assert len(request.node.nodeid) < 100 and "value" in request.node.name


def test_the_sum_tells_what_was_put_down_to_the_computer(tmp_path):
    """And the log says why, though the test is green. Class and words as conftest.py has them."""
    excused = """
import warnings
from conftest import Excused
def test_one(): warnings.warn("try 1 is made again", Excused)
def test_two(): warnings.warn("something else: Excused: no")
"""
    script = project(tmp_path, test_a=excused, test_b="def test_one(): pass\n")
    (tmp_path / "tests" / "conftest.py").write_text("class Excused(UserWarning): pass\n")
    result = python(script, cwd=tmp_path)
    assert result.returncode == 0 and "\nci_tests: 3 passed, 1 excused in 2 files" in result.stdout
    assert ": Excused: try 1 is made again\n" in result.stdout


def test_an_excuse_hides_no_failure(tmp_path):
    """A failure beside it still fails the run, and so does a process that ends without a result."""
    excused = "import warnings\nfrom conftest import Excused\ndef test_one(): warnings.warn('try 1 is made again', Excused)\n"
    ends = "import os\ndef test_one(): print('begun\\n  a.py:1: Excused: as in the list of warnings', flush=True); os._exit(0)\n"
    script = project(tmp_path, test_beside=excused + "def test_two(): assert False\n", test_ends=ends, test_good=excused)
    (tmp_path / "tests" / "conftest.py").write_text("class Excused(UserWarning): pass\n")
    result = python(script, cwd=tmp_path, PYTEST_ADDOPTS="-s")
    assert result.returncode == 1 and "\nci_tests: 1 failed, 2 passed, 3 excused in 3 files" in result.stdout
    named = dict(re.findall(r"tests/(\w+)\.py \(([^)]*)\)", result.stderr))
    assert named == {"test_beside": "exit 1", "test_ends": "exit 0, no result"}


def test_counts_are_read_from_pytests_last_line():
    said = "...\n5 passed in the text\n12 failed, 1 error, 45 passed, 2 warnings in 61.20s (0:01:01)\nCoverageWarning: x"
    assert ci_tests.counts(said) == {"failed": 12, "error": 1, "passed": 45}
    assert ci_tests.counts("no tests ran in 0.01s") == {} == ci_tests.counts("")


GATE = load_workflow("gate.yml")


def test_the_gate_only_reports_from_main_with_the_rights_it_needs():
    """gate.yml (stage 1 of the merge gate) runs on a schedule and by hand, never on pull request
    events, so no pull request code runs with its rights. Job `decide` reads with the workflow's
    token; only job `report` gets the gate app's key (environment `gate`, which only main may use)
    and mints a token that can write check runs and nothing else. Both jobs stop when the
    repository variable GATE_HALT is 1, and neither runs from another branch."""
    assert set(GATE[True]) == {"schedule", "workflow_dispatch"}
    assert GATE["permissions"] == {}
    assert GATE["concurrency"] == {"group": "gate", "cancel-in-progress": False}
    assert set(GATE["jobs"]) == {"decide", "report"}
    decide, report = GATE["jobs"]["decide"], GATE["jobs"]["report"]
    for job in (decide, report):
        assert job["if"] == "vars.GATE_HALT != '1' && github.ref == 'refs/heads/main'"
        for step in steps(job):
            if "uses" in step:
                assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", step["uses"]), step["uses"]
            if step.get("uses", "").startswith("actions/checkout@"):
                assert step["with"]["persist-credentials"] is False
            assert "${{" not in step.get("run", ""), step
    assert decide["permissions"] == dict.fromkeys(["actions", "checks", "contents", "issues", "pull-requests"], "read")
    assert "environment" not in decide
    assert report["needs"] == "decide"
    assert report["permissions"] == {"contents": "read"}
    assert report["environment"] == {"name": "gate", "deployment": False}
    (token,) = [s for s in steps(report) if s.get("uses", "").startswith("actions/create-github-app-token@")]
    assert token["with"] == {"client-id": "${{ vars.GATE_CLIENT_ID }}", "private-key": "${{ secrets.GATE_APP_KEY }}",
                             "permission-checks": "write"}
    text = (WORKFLOWS / "gate.yml").read_text(encoding="utf-8")
    assert re.findall(r"secrets\.\w+", text) == ["secrets.GATE_APP_KEY"]
    assert "github.token" not in yaml.safe_dump(report)
    assert "--all --stage 1 " in runs(decide)
    (write,) = [s for s in steps(report) if "gate.py report" in s.get("run", "")]
    assert write["env"]["GH_TOKEN"] == "${{ steps.app.outputs.token }}"


def test_the_gate_tests_run_in_ci():
    """The gate's tests live next to it in .github/gate/, outside tests/, so the main suite does
    not collect them; CI job gate-tests runs them on every pull request, and the Gemini review's
    tests from .github/gemini-review/ with them (no new required check)."""
    assert ("python -m pytest -q .github/gate/test_gate.py .github/gemini-review/test_review.py"
            in runs(CI["jobs"]["gate-tests"]))
    assert "uv run --locked --extra dev" in runs(CI["jobs"]["gate-tests"])
    assert (ROOT / ".github" / "gate" / "test_gate.py").is_file()
    assert (ROOT / ".github" / "gemini-review" / "test_review.py").is_file()
    assert "gate-tests" not in REQUIRED


GEMINI_REVIEW = load_workflow("gemini-review.yml")
ON_MAIN = "vars.GATE_HALT != '1' && github.ref == 'refs/heads/main'"


def load_gemini_review():
    spec = importlib.util.spec_from_file_location("gemini_review", ROOT / ".github" / "gemini-review" / "review.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_gemini_review_runs_from_main_only_and_never_on_pull_request_events():
    """gemini-review.yml runs on a schedule and by hand without inputs, never on pull request,
    comment or workflow_run events, so no pull request code runs with its rights and nobody picks
    its input. Every job stops with GATE_HALT and off main, has a time limit and checks out main
    without keeping the token, and every action is pinned to the gate's reviewed commits."""
    workflow = GEMINI_REVIEW
    assert workflow[True] == {"schedule": [{"cron": "41 */4 * * *"}], "workflow_dispatch": None}
    minutes = {GATE[True]["schedule"][0]["cron"].split()[0], WATCH[True]["schedule"][0]["cron"].split()[0]}
    assert workflow[True]["schedule"][0]["cron"].split()[0] not in minutes
    assert workflow["permissions"] == {}
    assert workflow["concurrency"] == {"group": "gemini-review", "cancel-in-progress": False}
    assert set(workflow["jobs"]) == {"collect", "review", "report"}
    gate_pins = {s["uses"] for job in GATE["jobs"].values() for s in steps(job) if "uses" in s}
    for job in workflow["jobs"].values():
        assert ON_MAIN in job["if"]
        assert 0 < job["timeout-minutes"] <= 15
        for step in steps(job):
            if "uses" in step:
                assert step["uses"] in gate_pins, step["uses"]
            if step.get("uses", "").startswith("actions/checkout@"):
                assert step["with"] == {"persist-credentials": False}  # no ref: always main
            assert "${{" not in step.get("run", ""), step
            assert "continue-on-error" not in step
    text = (WORKFLOWS / "gemini-review.yml").read_text(encoding="utf-8")
    for event in ("pull_request", "pull_request_target", "issue_comment", "workflow_run", "inputs:"):
        assert event not in text, event


def test_the_gemini_review_keeps_its_two_keys_apart():
    """Job `collect` reads with the workflow's token and holds no secret. Job `review` alone gets
    the Gemini key (environment gemini-review, which only main may use), in the env of one step
    without a GitHub token. Job `report` alone gets the reel-lens-gate app's key (environment
    gate) and mints a token that can write check runs and nothing else. No job holds both."""
    jobs = GEMINI_REVIEW["jobs"]
    collect, review, report = jobs["collect"], jobs["review"], jobs["report"]
    text = (WORKFLOWS / "gemini-review.yml").read_text(encoding="utf-8")
    assert re.findall(r"secrets\.\w+", text) == ["secrets.GEMINI_API_KEY", "secrets.GATE_APP_KEY"]

    assert "environment" not in collect and "secrets." not in yaml.safe_dump(collect)
    assert collect["permissions"] == dict.fromkeys(["actions", "checks", "contents", "pull-requests"], "read")
    assert collect["outputs"] == {"count": "${{ steps.collect.outputs.count }}"}
    assert "python -I .github/gemini-review/review.py collect " in runs(collect)

    assert review["needs"] == "collect"
    assert review["if"] == f"{ON_MAIN} && needs.collect.outputs.count != '0'"
    assert review["environment"] == {"name": "gemini-review", "deployment": False}
    assert review["permissions"] == {"contents": "read"}
    (ask,) = [s for s in steps(review) if "secrets." in yaml.safe_dump(s)]
    assert ask["env"] == {"GEMINI_API_KEY": "${{ secrets.GEMINI_API_KEY }}"}
    assert ask["run"].startswith("python -I .github/gemini-review/review.py ask ")
    dumped = yaml.safe_dump(review)
    for token in ("github.token", "GITHUB_TOKEN", "GH_TOKEN", "GATE_APP_KEY", "create-github-app-token"):
        assert token not in dumped, token

    assert report["needs"] == ["collect", "review"]
    assert report["if"] == (f"!cancelled() && {ON_MAIN} && needs.collect.result == 'success' "
                            "&& needs.collect.outputs.count != '0'")
    assert report["environment"] == {"name": "gate", "deployment": False}
    assert report["permissions"] == {"contents": "read"}
    (token,) = [s for s in steps(report) if s.get("uses", "").startswith("actions/create-github-app-token@")]
    assert token["with"] == {"client-id": "${{ vars.GATE_CLIENT_ID }}", "private-key": "${{ secrets.GATE_APP_KEY }}",
                             "permission-checks": "write"}
    (write,) = [s for s in steps(report) if "review.py report" in s.get("run", "")]
    assert write["env"]["GH_TOKEN"] == "${{ steps.app.outputs.token }}"
    assert write["env"]["REVIEW_RESULT"] == "${{ needs.review.result }}"
    assert "GEMINI" not in yaml.safe_dump(report)
    (answers,) = [s for s in steps(report) if (s.get("with") or {}).get("name") == "verdicts"]
    assert answers["if"] == "needs.review.result == 'success'"


def test_the_gemini_review_writes_its_own_check_name_within_its_time():
    """The gate counts a check run named reel-lens-review as a review signal; the Gemini verdict is
    never that. The script's budget for calls fits job `review`'s time limit with room to spare."""
    review = load_gemini_review()
    assert review.CHECK_NAME == "reel-lens-gemini-review"
    assert f'REVIEW_CHECK = "{review.CHECK_NAME}"' not in (ROOT / ".github" / "gate" / "gate.py").read_text(encoding="utf-8")
    assert "reel-lens-review" not in (WORKFLOWS / "gemini-review.yml").read_text(encoding="utf-8")
    limit = GEMINI_REVIEW["jobs"]["review"]["timeout-minutes"] * 60
    assert review.BUDGET_S + review.TIMEOUT_S <= limit - 120
    assert (review.LABEL, review.ENVIRONMENT, review.WORKFLOW) == ("review:gemini", "gemini-review", "gemini-review.yml")


WATCH = load_workflow("release-watch.yml")


def test_the_release_watch_only_reads_on_a_schedule_from_main():
    """release-watch.yml runs scripts/release_watch.py every six hours (no trigger by hand, none on
    pull requests), with read rights only; an alarm fails job `watch`, so GitHub mails the
    maintainer. Job `alarm-issue` may open issues, and runs only after a failed `watch` when the
    repository variable RELEASE_WATCH_ISSUES is 1, which nobody but the maintainer sets."""
    assert WATCH[True] == {"schedule": [{"cron": "47 */6 * * *"}]}
    assert WATCH[True]["schedule"][0]["cron"].split()[0] != GATE[True]["schedule"][0]["cron"].split()[0]
    assert WATCH["permissions"] == {}
    assert WATCH["concurrency"] == {"group": "release-watch", "cancel-in-progress": False}
    assert set(WATCH["jobs"]) == {"watch", "alarm-issue"}
    check, issue = WATCH["jobs"]["watch"], WATCH["jobs"]["alarm-issue"]
    assert check["if"] == "github.ref == 'refs/heads/main'"
    assert check["permissions"] == {"actions": "read", "attestations": "read", "contents": "read"}
    assert issue["needs"] == "watch"
    assert issue["if"] == "failure() && vars.RELEASE_WATCH_ISSUES == '1' && github.ref == 'refs/heads/main'"
    assert issue["permissions"] == {"contents": "read", "issues": "write"}
    text = (WORKFLOWS / "release-watch.yml").read_text(encoding="utf-8")
    assert "secrets." not in text and "environment" not in text and "continue-on-error" not in text
    gate_pins = {s["uses"] for job in GATE["jobs"].values() for s in steps(job) if "uses" in s}
    for job in (check, issue):
        for step in steps(job):
            assert "if" not in step or (step["if"] == "failure()" and step["uses"].startswith("actions/upload-artifact@"))
            if "uses" in step:
                assert step["uses"] in gate_pins, step["uses"]  # the same reviewed pins as the gate
            if step.get("uses", "").startswith("actions/checkout@"):
                assert step["with"]["persist-credentials"] is False
            assert "${{" not in step.get("run", ""), step
            assert not re.search(r"\|\||\bset \+e\b|\bexit 0\b|; *(true|:)\s*$", step.get("run", ""), re.M), step
    assert "python -I scripts/release_watch.py check --repo \"$REPO\"" in runs(check)
    assert "python -I scripts/release_watch.py issues " in runs(issue)
    assert "--run-id \"$RUN_ID\"" in runs(issue)


def test_the_release_watch_checks_its_pinned_gh_before_it_runs_it():
    """gh does the two verify commands; it comes from cli/cli's release by version and SHA-256,
    and the archive is unpacked only after the hash matched."""
    check = WATCH["jobs"]["watch"]
    assert check["env"]["CLI_VERSION"] == "2.106.1"
    assert re.fullmatch(r"[0-9a-f]{64}", check["env"]["CLI_SHA256"])
    install = step_running(check, "sha256sum --check --strict")
    lines = install["run"].splitlines()
    (fetch,) = [i for i, line in enumerate(lines) if line.startswith("curl ")]
    (verify,) = [i for i, line in enumerate(lines) if "sha256sum --check --strict" in line]
    (unpack,) = [i for i, line in enumerate(lines) if line.startswith("tar ")]
    assert fetch < verify < unpack
    assert "https://github.com/cli/cli/releases/download/v$CLI_VERSION/gh_${CLI_VERSION}_linux_amd64.tar.gz" in install["run"]
    assert '--gh "$RUNNER_TEMP/gh_${CLI_VERSION}_linux_amd64/bin/gh"' in runs(check)
    assert "| gh | 2.106.1 in `release-watch.yml` " in (ROOT / "CLAUDE.md").read_text(encoding="utf-8")


def test_the_release_watch_stops_before_its_job_runs_out_of_time():
    """A job that reaches timeout-minutes is reported as cancelled (users report), so neither the
    upload nor the issue job runs and no failure mail may go out. The script's own budget, one read
    that started just before its end, gh's download with three tries and two minutes for checkout
    and Python fit well inside the job's limit."""
    release_watch = load_script("release_watch")
    check = WATCH["jobs"]["watch"]
    install = step_running(check, "sha256sum --check --strict")
    assert "--max-time 60 --retry 2 " in install["run"]
    curl = 3 * 60 + 1 + 2  # three tries of 60 s, and curl's pauses of 1 and 2 s
    worst = release_watch.BUDGET_S + release_watch.READ_TIMEOUT_S + curl + 120
    assert worst <= check["timeout-minutes"] * 60 - 180
    assert release_watch.GH_TIMEOUT_S < release_watch.BUDGET_S


ALERTS = load_workflow("security-alerts.yml")


def test_security_alerts_are_read_by_one_job_on_main_only():
    """The rights to read the alerts sit in this one job, both read only, and it never runs for a pull
    request, by hand on another branch or in a fork."""
    assert ALERTS[True] == {"push": {"branches": ["main"]}, "schedule": [{"cron": "23 5 * * *"}]}
    assert ALERTS["permissions"] == {}
    ((job_id, job),) = ALERTS["jobs"].items()
    assert job["if"] == "github.repository == 'selim163/reel-lens-mcp' && github.ref == 'refs/heads/main'"
    assert job["permissions"] == {"contents": "read", "security-events": "read", "vulnerability-alerts": "read"}
    for path in workflow_files():
        workflow = load_workflow(path.name)
        for name, rights in [(None, workflow.get("permissions")), *((n, j.get("permissions")) for n, j in workflow["jobs"].items())]:
            if (path.name, name) != ("security-alerts.yml", job_id):
                assert not isinstance(rights, str), (path.name, name)  # read-all holds them too
                assert not {"security-events", "vulnerability-alerts"} & set(rights or {}), (path.name, name)


def test_the_count_of_security_alerts_can_fail_and_runs_the_code_of_main():
    text = (WORKFLOWS / "security-alerts.yml").read_text(encoding="utf-8")
    assert "secrets." not in text and "environment" not in text and "continue-on-error" not in text
    (job,) = ALERTS["jobs"].values()
    checkout, python, count = steps(job)
    gate_pins = {s["uses"] for j in GATE["jobs"].values() for s in steps(j) if "uses" in s}
    assert {checkout["uses"], python["uses"]} <= gate_pins  # the same reviewed pins as the gate
    assert checkout["with"] == {"persist-credentials": False}
    assert count["run"] == 'python -I scripts/security_alerts.py --repo "$REPO" --commit "$COMMIT"'
    assert count["env"] == {
        "GH_TOKEN": "${{ github.token }}", "REPO": "${{ github.repository }}", "COMMIT": "${{ github.sha }}",
    }
    # its own wait ends well before the job is ended, which GitHub would call cancelled, not failed
    script = load_script("security_alerts")
    longest_read = script.TRIES * script.TIMEOUT_S + 60
    assert script.WAIT_S + 4 * longest_read + script.PAUSE_S + 120 <= job["timeout-minutes"] * 60
