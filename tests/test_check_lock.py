"""scripts/check_lock.py, and how Dependabot, CI and the weekly workflow use it.

Dependabot can't update a package that uv.lock holds at several versions (see the script), so it
ignores exactly those, and the lock's audit and freshness come from the script instead.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_lock", ROOT / "scripts" / "check_lock.py")
check_lock = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_lock)

LOCK = check_lock.load()
DEPENDABOT = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
(UV_UPDATES,) = [u for u in DEPENDABOT["updates"] if u["package-ecosystem"] == "uv"]
NOW = datetime(2026, 12, 15, 12, tzinfo=UTC)


def package(name, version, *, source=None, uploaded="2026-11-01T00:00:00Z", markers=None, wheels=1):
    entry = {
        "name": name,
        "version": version,
        "source": source or {"registry": "https://pypi.org/simple"},
        "sdist": {"url": "s", "hash": f"sha256:{name}{version}s", "upload-time": uploaded},
        "wheels": [{"url": "w", "hash": f"sha256:{name}{version}w{n}", "upload-time": uploaded} for n in range(wheels)],
    }
    if markers:
        entry["resolution-markers"] = markers
    return entry


def made_up_lock(*packages):
    project = {"name": "reel-lens-mcp", "version": "0.4.0", "source": {"editable": "."}}
    return {"version": 1, "package": [project, *packages]}


# Dependabot


def test_dependabot_ignores_exactly_the_packages_uv_lock_holds_twice():
    """A package locked at two versions makes every Dependabot run that touches it fail (on
    2026-12-15 av 19.0.2 and numpy 2.5.5, both Python 3.12+, failed the refresh of #107), and an
    ignored package that is locked once again would never be updated."""
    assert check_lock.forks(LOCK), "nothing is locked twice: remove this test's reason, keep the check"
    ignored = [rule["dependency-name"] for rule in UV_UPDATES.get("ignore", [])]
    assert sorted(ignored) == check_lock.forks(LOCK)
    for rule in UV_UPDATES["ignore"]:
        # Any version Dependabot pins fails or pulls the newer version down: ignore it whole.
        assert set(rule) == {"dependency-name"}, rule


def test_the_script_knows_dependabots_cooldown():
    cooldown = UV_UPDATES["cooldown"]
    assert cooldown["default-days"] == check_lock.COOLDOWN_DAYS
    assert set(cooldown["exclude"]) == check_lock.NO_COOLDOWN


def test_forks_are_the_names_locked_more_than_once():
    lock = made_up_lock(
        package("av", "18.1.1", markers=["python_full_version < '3.12'"]),
        package("av", "19.0.2", markers=["python_full_version >= '3.12'"]),
        package("idna", "3.21"),
        package("onnxruntime", "1.23.2"),
        package("onnxruntime", "1.32.0"),
        package("onnxruntime", "1.33.0"),
    )
    assert check_lock.forks(lock) == ["av", "onnxruntime"]
    assert check_lock.forks(made_up_lock(package("idna", "3.21"))) == []


# audit


def test_audit_covers_every_locked_version_once_and_without_markers():
    layers = check_lock.audit_files(LOCK)
    lines = [line for layer in layers for line in layer]
    expected = sorted(f"{p['name']}=={p['version']}" for p in LOCK["package"] if not check_lock.is_project(p))
    assert sorted(line.split(" ", 1)[0] for line in lines) == expected
    for layer in layers:
        names = [line.split("==", 1)[0] for line in layer]
        assert len(names) == len(set(names)), "pip-audit refuses a name twice in one file"
    for line in lines:
        assert ";" not in line and "--hash=sha256:" in line
    # the packages Linux with Python 3.11 or 3.13 never installs are in, both versions of a fork too
    for name in ("pywin32", "colorama", *check_lock.forks(LOCK)):
        assert any(line.startswith(f"{name}==") for line in lines), name


def test_audit_lists_every_hash_of_a_version():
    lock = made_up_lock(package("idna", "3.21", wheels=2))
    ((line,),) = check_lock.audit_files(lock)
    assert line == "idna==3.21 --hash=sha256:idna3.21w0 --hash=sha256:idna3.21w1 --hash=sha256:idna3.21s"


def test_audit_splits_a_name_over_as_many_files_as_it_has_versions(tmp_path):
    lock = made_up_lock(
        package("a", "1"), package("a", "2"), package("a", "3"), package("b", "1"), package("b", "2")
    )
    (tmp_path / "locked-9.txt").write_text("stale\n", encoding="utf-8")
    paths = check_lock.write_audit_files(lock, tmp_path)
    assert paths == [tmp_path / f"locked-{n}.txt" for n in (1, 2, 3)]
    assert sorted(tmp_path.iterdir()) == paths  # nothing stale left to audit by the glob
    first, second, third = (p.read_text(encoding="utf-8").split() for p in paths)
    assert [w for w in first if "==" in w] == ["a==1", "b==1"]
    assert [w for w in second if "==" in w] == ["a==2", "b==2"]
    assert [w for w in third if "==" in w] == ["a==3"]


@pytest.mark.parametrize(
    "source", [{"git": "https://github.com/x/y?rev=1#abc"}, {"path": "vendor/x"}, {"url": "https://x/y.whl"}]
)
def test_audit_refuses_what_pip_audit_cannot_check(source):
    with pytest.raises(SystemExit, match="pip-audit can't check y"):
        check_lock.audit_files(made_up_lock(package("y", "1", source=source)))


def test_audit_refuses_a_version_without_hashes():
    entry = package("y", "1", wheels=0)
    del entry["sdist"]["hash"]
    with pytest.raises(SystemExit, match="y 1 has no hash"):
        check_lock.audit_files(made_up_lock(entry))


# fresh


@pytest.fixture
def fake_uv(monkeypatch):
    """Replace uv: record each call and answer with the next output."""
    calls, outputs = [], []

    def run(command, **kwargs):
        assert command[:3] == ["/bin/uv", "--color", "never"]
        calls.append(command[3:])
        assert kwargs["cwd"] == check_lock.ROOT
        return subprocess.CompletedProcess(command, 0, "", outputs.pop(0) if outputs else "")

    monkeypatch.setattr(check_lock.shutil, "which", lambda name: "/bin/uv")
    monkeypatch.setattr(check_lock.subprocess, "run", run)
    return calls, outputs


PYPROJECT = {
    "project": {
        "dependencies": ["mcp>=2.3,<3", "yt-dlp[default]>=2026.7.4", "av>=14.1", "pillow>=10"],
        "optional-dependencies": {"dev": ["pytest>=8"]},
    }
}
FORKED = made_up_lock(
    package("av", "18.1.1", uploaded="2026-11-21T05:07:49.472Z"),
    package("av", "19.0.2", uploaded="2026-11-30T10:00:00Z"),
    package("idna", "3.21"),
    package("pillow", "13.0.0"),
    package("yt-dlp", "2026.11.23"),
)
NO_LIMIT = ["--exclude-newer-package", "yt-dlp=false", "--exclude-newer-package", "yt-dlp-ejs=false"]
LIMITS = ["--exclude-newer", "7 days", *NO_LIMIT]
# uv's dry run as uv 0.13.7 and 0.13.13 write it: a line per package that would change, or else
# "Lockfile changes detected" here, because the limits would go into uv.lock
CURRENT = (
    "Using CPython 3.13.18\n"
    "Resolving despite existing lockfile: Global exclude-newer cutoff set: 2026-12-08T12:00:00.425394596Z\n"
    "Resolved 70 packages in 285ms\n"
    "Lockfile changes detected\n"
)
BEHIND = (
    "Using CPython 3.13.18\n"
    "Resolving despite existing lockfile: Global exclude-newer cutoff set: 2026-12-08T12:00:00.540709106Z\n"
    "Resolved 70 packages in 306ms\n"
    "Update av v18.1.1, v19.0.2 -> v18.1.1, v19.1.0\n"
    "Update idna v3.21 -> v3.22\n"
    "Update pillow v13.0.0 -> v13.0.0, v14.0.0\n"
    "Update yt-dlp v2026.11.23 -> v2026.12.12\n"
    "Add newdep v1.0\nRemove olddep v2.0\n"
)
# the same kind of answer as uv 0.13.13 writes it into a pipe when FORCE_COLOR=1 is set
COLOURED = (
    "\x1b[2mResolved \x1b[1m70 packages\x1b[0m \x1b[2min 360ms\x1b[0m\x1b[0m\n"
    "\x1b[1m\x1b[32mUpdate\x1b[39m\x1b[0m yt-dlp v2026.11.23 -> v2026.12.12\n"
)


def test_the_real_pyproject_requires_yt_dlp_with_an_extra():
    """Dependabot's log calls it `yt-dlp[default]`, shows no locked version and never updates it."""
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert check_lock.required_with_extra(pyproject) == {"yt-dlp"}


def test_names_required_with_an_extra_are_found_in_every_group_and_spelling():
    pyproject = {
        "project": {
            "name": "own-name",
            "dependencies": ["a>=1", " B_c.d [x,y] >=2 ; python_version < '3.13'", "e @ https://x/e[1].whl"],
            "optional-dependencies": {"dev": ["f[g]", "own-name[docs]"], "docs": ["h"]},
        }
    }
    assert check_lock.required_with_extra(pyproject) == {"b-c-d", "f"}
    assert check_lock.required_with_extra({"project": {}}) == set()


def test_fresh_asks_uv_for_the_whole_lock_under_the_cooldown_and_writes_nothing(fake_uv):
    calls, outputs = fake_uv
    outputs.append(CURRENT)
    ours, report = check_lock.fresh(FORKED, PYPROJECT, NOW, update=False)
    assert calls == [["lock", "--upgrade", *LIMITS, "--dry-run"]]
    assert ours == [] and report == "uv.lock is current (releases at least 7 days old)."


def test_uv_is_told_not_to_colour_the_lines_the_script_reads(monkeypatch):
    """With FORCE_COLOR=1 or CLICOLOR_FORCE=1 in the environment uv 0.13.13 coloured its dry run
    although it went into a pipe; no line matched, and `fresh` called a lock current that was nine
    packages behind, yt-dlp among them. `--color never` wins over both variables."""
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, "", CURRENT)

    monkeypatch.setattr(check_lock.shutil, "which", lambda name: "/bin/uv")
    monkeypatch.setattr(check_lock.subprocess, "run", run)
    check_lock.fresh(FORKED, PYPROJECT, NOW, update=False)
    assert [command[:4] for command in commands] == [["/bin/uv", "--color", "never", "lock"]]


@pytest.mark.parametrize(
    "answer",
    [
        COLOURED,  # changes the script can't see
        "\x1b[2mResolved \x1b[1m70 packages\x1b[0m\n\x1b[1mLockfile changes detected\x1b[0m\n",  # coloured, no change
        "Using CPython 3.13.18\nResolved 70 packages in 1ms\n",  # no package named, and not said that there is none
        "Resolved 70 packages in 1ms\nNo lockfile changes were detected\n",  # other words
        "",
        BEHIND + "Lockfile changes detected\n",  # both
        "Update idna v3.21 -> v3.22\nUpgrade pillow 13.0.0 -> 14.0.0\n",  # one change read, one in other words
        "Resolved 70 packages in 1ms\nUpdated idna v3.21 -> v3.22\n",  # uv's words when it writes, not a dry run
    ],
)
@pytest.mark.parametrize("update", [False, True])
def test_an_answer_the_script_cannot_read_is_never_taken_for_current(fake_uv, answer, update):
    """uv must name the packages it would change or say there are none. Anything else (colour codes,
    other words in a later uv) stops the check instead of passing it, and nothing is written."""
    calls, outputs = fake_uv
    outputs.append(answer)
    with pytest.raises(SystemExit, match="(?s)can't read:\n" + re.escape(answer)):
        check_lock.fresh(FORKED, PYPROJECT, NOW, update=update)
    assert calls == [["lock", "--upgrade", *LIMITS, "--dry-run"]]


def test_only_a_whole_line_of_uv_names_a_change(fake_uv):
    calls, outputs = fake_uv
    outputs.append("warning: could not Add newdep v1.0\n" + CURRENT)
    assert check_lock.fresh(FORKED, PYPROJECT, NOW, update=False)[0] == []


@pytest.mark.parametrize("sentence", ["Lockfile changes detected", "No lockfile changes detected"])
def test_both_of_uvs_sentences_for_no_changed_package_count_as_current(fake_uv, sentence):
    """uv 0.13.13 says the first when only the lock's options would change (always so with the
    limits `fresh` passes) and the second when uv.lock would stay byte for byte."""
    calls, outputs = fake_uv
    outputs.append(f"Using CPython 3.13.18\nResolved 70 packages in 1ms\n{sentence}\n")
    assert check_lock.fresh(FORKED, PYPROJECT, NOW, update=False)[0] == []
    assert check_lock.UNCHANGED == {"Lockfile changes detected", "No lockfile changes detected"}


def test_fresh_tells_what_dependabot_cannot_bring_from_what_it_can(fake_uv):
    """A fork, a package that would become one and a package required with an extra are ours; an
    update of one version to one version of any other package is not."""
    calls, outputs = fake_uv
    outputs.append(BEHIND)
    ours, report = check_lock.fresh(FORKED, PYPROJECT, NOW, update=False)
    assert [str(change) for change in ours] == [
        "Update av v18.1.1, v19.0.2 -> v18.1.1, v19.1.0",
        "Update pillow v13.0.0 -> v13.0.0, v14.0.0",
        "Update yt-dlp v2026.11.23 -> v2026.12.12",
    ]
    assert report.splitlines() == [
        "Behind, and Dependabot can't bring these (run `python scripts/check_lock.py fresh --update`):",
        "  Update av v18.1.1, v19.0.2 -> v18.1.1, v19.1.0",
        "  Update pillow v13.0.0 -> v13.0.0, v14.0.0",
        "  Update yt-dlp v2026.11.23 -> v2026.12.12",
        "Behind; Dependabot or the next update brings these:",
        "  Update idna v3.21 -> v3.22",
        "  Add newdep v1.0",
        "  Remove olddep v2.0",
        "Locked at several versions then; add to ignore in .github/dependabot.yml: pillow.",
    ]


def test_a_fork_that_ends_is_ours_and_one_that_shrinks_makes_no_new_fork():
    ending = check_lock.Change("Update", "av", "18.1.1, 19.0.2 -> 19.1.0")
    assert check_lock.only_ours(ending, FORKED, PYPROJECT) and not ending.makes_fork()
    assert not check_lock.Change("Update", "x", "1.0, 2.0 -> 1.0, 2.1").makes_fork()
    assert not check_lock.Change("Add", "x", "1.0").makes_fork()
    assert check_lock.Change("Update", "x", "1.0 -> 1.0, 2.0").makes_fork()
    plain = check_lock.Change("Update", "idna", "3.21 -> 3.22")
    assert not check_lock.only_ours(plain, FORKED, PYPROJECT)
    assert not check_lock.only_ours(check_lock.Change("Add", "newdep", "1.0"), FORKED, PYPROJECT)


def test_fresh_update_writes_and_then_drops_the_limits_from_uv_lock(fake_uv):
    """The report of `--update` comes from the dry run, the one answer the script checks, not from
    uv's other words for the same changes when it writes them."""
    calls, outputs = fake_uv
    outputs += [
        "Update av v18.1.1, v19.0.2 -> v18.1.1, v19.1.0\nAdd newdep v1.0\nRemove olddep v2.0\n",
        "Updated av v18.1.1, v19.0.2 -> v18.1.1, v19.1.0\nAdded newdep v1.0\nRemoved olddep v2.0\n",
        "Resolved 70 packages in 1ms\n",
    ]
    ours, report = check_lock.fresh(FORKED, PYPROJECT, NOW, update=True)
    assert calls == [["lock", "--upgrade", *LIMITS, "--dry-run"], ["lock", "--upgrade", *LIMITS], ["lock"]]
    assert [str(change) for change in ours] == ["Update av v18.1.1, v19.0.2 -> v18.1.1, v19.1.0"]
    assert report.splitlines() == [
        "Changed in uv.lock:",
        "  Update av v18.1.1, v19.0.2 -> v18.1.1, v19.1.0",
        "  Add newdep v1.0",
        "  Remove olddep v2.0",
    ]
    del calls[:]
    outputs.append(CURRENT)  # no version to change: uv still writes, it may add files of a locked version
    assert check_lock.fresh(FORKED, PYPROJECT, NOW, update=True) == ([], "No version changed in uv.lock.")
    assert calls == [["lock", "--upgrade", *LIMITS, "--dry-run"], ["lock", "--upgrade", *LIMITS], ["lock"]]


def test_a_package_with_a_young_locked_file_is_frozen_where_it_is(fake_uv):
    """The 7-day limit would take a security fix from two days ago back to an older release, so
    uv may see what is locked and nothing newer. yt-dlp has no limit and needs no freeze."""
    calls, outputs = fake_uv
    lock = made_up_lock(
        package("av", "18.1.1"),
        package("av", "19.0.3", uploaded="2026-12-13T09:00:00.250Z"),
        package("idna", "3.22", uploaded="2026-12-08T12:00:00.001Z"),
        package("pillow", "13.0.0", uploaded="2026-12-08T12:00:00Z"),
        package("yt-dlp", "2026.12.12", uploaded="2026-12-13T00:16:42.807Z"),
    )
    assert check_lock.young(lock, NOW) == {
        "av": datetime(2026, 12, 13, 9, 0, 1, tzinfo=UTC),
        "idna": datetime(2026, 12, 8, 12, 0, 1, tzinfo=UTC),
    }
    outputs.append(CURRENT)
    ours, report = check_lock.fresh(lock, PYPROJECT, NOW, update=False)
    option = "--exclude-newer-package"
    frozen = [option, "av=2026-12-13T09:00:01Z", option, "idna=2026-12-08T12:00:01Z"]
    assert calls == [["lock", "--upgrade", *LIMITS, *frozen, "--dry-run"]]
    assert report.splitlines() == [
        "uv.lock is current (releases at least 7 days old).",
        "Left as locked, a locked file is younger than 7 days: av, idna.",
    ]


def test_the_freeze_time_is_written_in_utc():
    lock = made_up_lock(package("idna", "3.22", uploaded="2026-12-14T01:30:00.5+02:00"))
    assert check_lock.lock_args(lock, NOW)[-1] == "idna=2026-12-13T23:30:01Z"


def test_a_shell_setting_cannot_make_uv_answer_without_the_index(monkeypatch):
    """With UV_FROZEN=1 uv 0.13.13 changes nothing in a dry run, and a lock that was behind read as
    current; with UV_OFFLINE=1 it answers from whatever its cache holds."""
    envs = []

    def run(command, **kwargs):
        envs.append(kwargs.get("env"))
        return subprocess.CompletedProcess(command, 0, "", CURRENT)

    monkeypatch.setenv("UV_FROZEN", "1")
    monkeypatch.setenv("UV_OFFLINE", "1")
    monkeypatch.setenv("UV_INDEX_URL", "https://mirror.example/simple")
    monkeypatch.setattr(check_lock.shutil, "which", lambda name: "/bin/uv")
    monkeypatch.setattr(check_lock.subprocess, "run", run)
    check_lock.run_uv(["lock"])
    (env,) = envs
    assert env is not None and "UV_FROZEN" not in env and "UV_OFFLINE" not in env
    assert env["UV_INDEX_URL"] == "https://mirror.example/simple"  # everything else reaches uv


def test_a_failing_uv_fails_the_check(monkeypatch):
    def refuse(command, **kwargs):
        return subprocess.CompletedProcess(command, 2, "", "No solution found")

    monkeypatch.setattr(check_lock.shutil, "which", lambda name: "/bin/uv")
    monkeypatch.setattr(check_lock.subprocess, "run", refuse)
    with pytest.raises(SystemExit, match="(?s)--dry-run` failed:.*No solution found"):
        check_lock.fresh(FORKED, PYPROJECT, NOW, update=False)
    monkeypatch.setattr(check_lock.shutil, "which", lambda name: None)
    with pytest.raises(SystemExit, match="uv is not on PATH"):
        check_lock.fresh(FORKED, PYPROJECT, NOW, update=False)


def test_main_fails_only_for_what_dependabot_cannot_bring(fake_uv, monkeypatch, tmp_path, capsys):
    calls, outputs = fake_uv
    monkeypatch.setattr(check_lock, "load", lambda: FORKED)
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    outputs.append("Update av v18.1.1, v19.0.2 -> v18.1.1, v19.1.0\n")
    with pytest.raises(SystemExit, match="behind where Dependabot can't update it"):
        check_lock.main(["fresh"])
    assert "Update av" in capsys.readouterr().out and "Update av" in summary.read_text(encoding="utf-8")
    outputs.append("Update yt-dlp v2026.11.23 -> v2026.12.12\n")  # the real pyproject.toml names the extra
    with pytest.raises(SystemExit, match="behind where Dependabot can't update it"):
        check_lock.main(["fresh"])
    outputs.append("Update idna v3.21 -> v3.22\n")
    check_lock.main(["fresh"])  # Dependabot's turn: reported, no failure
    assert "Dependabot or the next update brings these" in capsys.readouterr().out
    outputs += ["Update av v18.1.1, v19.0.2 -> v18.1.1, v19.1.0\n", "Updated av v18.1.1, v19.0.2 -> v18.1.1, v19.1.0\n"]
    check_lock.main(["fresh", "--update"])  # wrote the change: nothing left to fail on
    assert [call[-1] for call in calls] == [*["--dry-run"] * 4, "yt-dlp-ejs=false", "lock"]


def test_the_script_runs_main_when_started(tmp_path):
    forks = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_lock.py"), "forks"], capture_output=True, text=True, check=True
    )
    assert forks.stdout.split() == check_lock.forks(LOCK)
    audit = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_lock.py"), "audit", str(tmp_path / "audit")],
        capture_output=True, text=True, check=True,
    )
    written = [Path(p).name for p in audit.stdout.split()]
    assert written == [f"locked-{n}.txt" for n in range(1, len(check_lock.audit_files(LOCK)) + 1)]


# workflows


def workflow(name):
    return yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))


def test_ci_checks_the_lock_and_audits_every_locked_version():
    steps = workflow("ci.yml")["jobs"]["security"]["steps"]
    (check,) = [s for s in steps if s.get("name") == "Check that uv.lock matches pyproject.toml"]
    assert check["run"] == "uv lock --check" and "if" not in check  # also on tags: the SBOM comes from uv.lock
    (audit,) = [s for s in steps if s.get("name") == "Audit the locked dependencies"]
    script = audit["run"]
    assert 'python scripts/check_lock.py audit "$RUNNER_TEMP/audit"' in script
    assert 'for requirements in "$RUNNER_TEMP"/audit/locked-*.txt; do' in script
    # --strict: pip-audit otherwise skips a version PyPI doesn't have (any more) and exits 0
    assert '-r "$requirements" --require-hashes --disable-pip --progress-spinner off --strict ' in script
    assert "uv export" not in script  # it keeps markers, so pip-audit only sees one platform's packages
    assert steps.index(check) < steps.index(audit)


def test_the_weekly_workflow_checks_the_forks():
    support = workflow("python-support.yml")
    assert support[True]["schedule"] and "workflow_dispatch" in support[True]  # PyYAML reads `on` as True
    # a change to the script, or an update of the lock, shows its own result
    assert {"scripts/check_lock.py", "uv.lock", "pyproject.toml"} <= set(support[True]["pull_request"]["paths"])
    job = support["jobs"]["lock"]
    runs = [s.get("run", "") for s in job["steps"]]
    assert runs[-1] == "python scripts/check_lock.py fresh"
    assert "python -m pip install uv==0.14.0" in runs


SWALLOWS = re.compile(r"\|\||\bset \+e\b|\bexit 0\b|; *(true|:)\s*$", re.M)  # a command that can't fail the step


def test_the_weekly_workflow_can_neither_pass_unseen_nor_write():
    """What would leave the weekly check green without checking, or give it more than it needs: a
    job or step that is switched off or may fail, a token that can write or stays in the checkout,
    a secret, an action that is not pinned."""
    text = (ROOT / ".github" / "workflows" / "python-support.yml").read_text(encoding="utf-8")
    support = workflow("python-support.yml")
    assert set(support) == {"name", True, "permissions", "jobs"}  # no env, no defaults
    assert support["permissions"] == {"contents": "read"}
    assert "secrets" not in text and "${{" not in text
    assert set(support["jobs"]) == {"resolve", "lock"}
    for job_id, job in support["jobs"].items():
        # nothing else: no `if`, no continue-on-error, no permissions or env of its own
        assert set(job) == {"runs-on", "timeout-minutes", "steps"}, job_id
        for step in job["steps"]:
            assert set(step) <= {"name", "uses", "with", "run"}, (job_id, step)
            assert not SWALLOWS.search(step.get("run", "")), (job_id, step)
            if "uses" in step:
                assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", step["uses"]), step["uses"]
        (checkout,) = [s for s in job["steps"] if s.get("uses", "").startswith("actions/checkout@")]
        assert checkout["with"] == {"persist-credentials": False}, job_id
