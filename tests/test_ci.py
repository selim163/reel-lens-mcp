"""The CI safety net: what the workflows run, where, and with which versions.

ci.yml runs on pull requests and pushes to main: the tests with branch coverage on Linux, Windows
and macOS (Apple silicon and Intel) with Python 3.11 to 3.14 and natively on Windows on ARM, in UTC
and in Berlin time, a run with the oldest dependency versions pyproject.toml allows, the real
Whisper transcription with the model kept in the Actions cache on Linux and Windows (x64 and ARM64),
and the Claude Desktop extension on macOS and Windows on ARM too. nightly.yml runs the tests
every night with the newest versions of everything, yt-dlp's nightly build included, in Tokyo
time. These tests keep the workflows from losing any of that unnoticed, and check the scripts they
call (scripts/ci_install.py, scripts/ci_timezone.py) without a network.
"""

from __future__ import annotations

import importlib.util
import itertools
import os
import re
import subprocess
import sys
import tomllib
import urllib.request
from io import BytesIO
from pathlib import Path

import pytest
import yaml  # PyYAML comes with faster-whisper (through huggingface-hub)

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
        (CI, "test", ["python -m coverage run -m pytest -q", "python -m coverage report"]),
        (CI, "lowest", ["python -m pytest -q"]),
        (CI, "whisper", ["python -m pytest -q -m integration -rs"]),
        (CI, "whisper-windows", ["espeak-ng --version", "python -m pytest -q -m integration -rs"]),
        (NIGHTLY, "latest", ["python -m pytest -q"]),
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
    assert "python -m coverage run -m pytest" in script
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


def zone_before_tests(job: dict) -> bool:
    order = [s.get("run", "") for s in steps(job)]
    zone = next(i for i, r in enumerate(order) if "scripts/ci_timezone.py" in r)
    return all(zone < i for i, r in enumerate(order) if "pytest" in r)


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
    assert "python -m pytest -q" in runs(job)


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
    tests = step_running(job, "coverage run")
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
    assert "python -m pytest -q" in script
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
    not collect them; CI job gate-tests runs them on every pull request."""
    assert "python -m pytest -q .github/gate/test_gate.py" in runs(CI["jobs"]["gate-tests"])
    assert "uv run --locked --extra dev" in runs(CI["jobs"]["gate-tests"])
    assert (ROOT / ".github" / "gate" / "test_gate.py").is_file()
    assert "gate-tests" not in REQUIRED
